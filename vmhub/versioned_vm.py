"""Une VM sous contrôle de version : réunit le dépôt `.vmgit/`, les disques qcow2 et l'hyperviseur.

Organisation des disques ::

    .vmgit/objects/<objet>.qcow2     disque figé d'un commit (lecture seule)
    .vmgit/worktree/<branche>.qcow2  disque actif de la branche, posé sur le disque de son dernier commit
    .vmgit/worktree/HEAD.qcow2       disque actif quand HEAD est détaché (checkout d'un commit)

Chaque opération qui modifie la VM prend un verrou, vérifie l'état de la VM, et écrit son
résultat (réussite ou refus) dans le journal d'audit `.vmgit/logs/audit.jsonl`.
"""

from __future__ import annotations

import fcntl
import os
import shutil
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import disks
from .audit import AuditLog
from .errors import OperationRefusedError, RefNotFoundError, VMHubError
from .hypervisor import Hypervisor, SimulatedHypervisor, open_hypervisor
from .repository import Commit, Repository

HYPERVISORS = ("libvirt", "simulation")


@dataclass(frozen=True)
class Status:
    vm: str
    branch: str | None
    head: str | None
    running: bool
    dirty: bool
    active_disk: Path


class VersionedVM:
    def __init__(self, repo: Repository, hypervisor: Hypervisor | None = None):
        self.repo = repo
        self.hv = hypervisor or open_hypervisor(repo.hypervisor_kind, repo.git_dir)
        self.audit = AuditLog(repo.git_dir / "logs" / "audit.jsonl")
        self.objects = repo.git_dir / "objects"
        self.worktree = repo.git_dir / "worktree"

    # ------------------------------------------------------------------ création

    @classmethod
    def init(
        cls,
        root: Path,
        vm: str,
        author: str,
        hypervisor: str = "libvirt",
        disk: Path | None = None,
        default_branch: str = "main",
    ) -> tuple[VersionedVM, Commit]:
        """Met une VM sous contrôle de version : son disque devient le commit initial."""
        if hypervisor not in HYPERVISORS:
            raise VMHubError(f"hyperviseur inconnu : « {hypervisor} » (attendu : {', '.join(HYPERVISORS)})")
        repo = Repository.init(root, vm, default_branch=default_branch, hypervisor=hypervisor)
        try:
            hv = open_hypervisor(hypervisor, repo.git_dir)
            if isinstance(hv, SimulatedHypervisor) and not hv.exists(vm):
                if disk is None:
                    raise VMHubError("avec l'hyperviseur simulé, indiquez le disque de la VM avec --disk")
                hv.define(vm, disk)
            elif not hv.exists(vm):
                raise VMHubError(f"VM inconnue de l'hyperviseur : « {vm} »")
            self = cls(repo, hv)
            commit = self._import_disk(Path(disk) if disk else hv.get_disk(vm), author)
        except BaseException:
            shutil.rmtree(repo.git_dir, ignore_errors=True)
            raise
        self.audit.write("init", "ok", user=author, vm=vm, commit=commit.id[:8])
        return self, commit

    def _import_disk(self, source: Path, author: str) -> Commit:
        vm = self.repo.vm_name
        if self.hv.is_running(vm):
            raise OperationRefusedError(f"arrêtez la VM « {vm} » avant de la mettre sous contrôle de version")
        source = Path(source).resolve()
        if not source.is_file():
            raise VMHubError(f"disque introuvable : {source}")
        disks.check(source)
        if disks.info(source).backing is not None:
            raise OperationRefusedError("le disque de la VM a déjà une image parente : fusionnez-la d'abord")
        obj = self.objects / f"{uuid.uuid4().hex}.qcow2"
        shutil.move(str(source), obj)
        try:
            disks.freeze(obj)
            branch = self.repo.current_branch()
            active = self.worktree / f"{branch}.qcow2"
            disks.create_overlay(active, obj)
            self.hv.set_disk(vm, active)
        except BaseException:
            obj.chmod(0o644)
            shutil.move(str(obj), source)
            raise
        return self.repo.create_commit("Commit initial", author=author, disk=obj.name)

    # ------------------------------------------------------------------ outils

    @contextmanager
    def _lock(self) -> Iterator[None]:
        path = self.repo.git_dir / "lock"
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise OperationRefusedError("une autre opération vmgit est en cours sur cette VM, réessayez") from exc
            yield
        finally:
            os.close(fd)

    @contextmanager
    def _audited(self, action: str, author: str, **fields: object) -> Iterator[dict]:
        """Exécute une opération sous verrou et journalise son résultat, réussite ou refus."""
        extra: dict = {}
        try:
            with self._lock():
                yield extra
        except VMHubError as exc:
            result = "refusé" if isinstance(exc, OperationRefusedError) else "erreur"
            self.audit.write(action, result, user=author, vm=self.repo.vm_name, reason=exc.message, **fields)
            raise
        self.audit.write(action, "ok", user=author, vm=self.repo.vm_name, **fields, **extra)

    def object_path(self, commit_id: str) -> Path:
        commit = self.repo.read_commit(commit_id)
        if not commit.disk:
            raise RefNotFoundError(f"le commit {commit_id[:8]} n'a pas de disque associé")
        return self.objects / commit.disk

    def _label(self) -> str:
        return self.repo.current_branch() or "HEAD"

    def _pointer(self) -> Path:
        """Après un commit à chaud, le disque actif a un nom temporaire, noté dans ce fichier."""
        return self.worktree / f"{self._label()}.active"

    def active_disk(self) -> Path:
        pointer = self._pointer()
        if pointer.is_file():
            return self.worktree / pointer.read_text(encoding="utf-8").strip()
        return self.worktree / f"{self._label()}.qcow2"

    def _object_for(self, path: Path) -> Path | None:
        """L'objet figé qui est le même fichier (lien physique) que `path`, s'il existe."""
        for obj in self.objects.glob("*.qcow2"):
            if os.path.samefile(obj, path):
                return obj
        marker = _copy_marker(path)  # commit à chaud fait par copie (lien physique refusé)
        if marker.is_file():
            obj = self.objects / marker.read_text(encoding="utf-8").strip()
            return obj if obj.is_file() else None
        return None

    def _normalize(self) -> None:
        """VM arrêtée : remet en forme la chaîne laissée par des commits à chaud.

        Pendant un commit à chaud, l'ancien disque actif devient un commit sans changer de nom
        (il est seulement lié dans objects/). Une fois la VM arrêtée, on fait pointer chaque disque
        sur les objets, on supprime les anciens noms, et le disque actif reprend son nom normal.
        """
        pointer = self._pointer()
        if not pointer.is_file() or self.hv.is_running(self.repo.vm_name):
            return
        active = self.active_disk()
        changed = True
        while changed:
            changed = False
            for layer in disks.chain(active):
                backing = layer.backing
                if backing is not None and backing.parent.resolve() == self.worktree.resolve():
                    obj = self._object_for(backing)
                    if obj is None:
                        raise VMHubError(
                            f"chaîne incohérente : {backing.name} n'est pas un commit connu (« vmgit fsck »)"
                        )
                    disks.set_backing(layer.path, obj)
                    changed = True
                    break
        for alias in self.worktree.glob(f"{self._label()}*.qcow2"):
            if alias != active and self._object_for(alias) is not None:
                alias.unlink()
                _copy_marker(alias).unlink(missing_ok=True)
        canonical = self.worktree / f"{self._label()}.qcow2"
        os.replace(active, canonical)
        pointer.unlink()
        self.hv.set_disk(self.repo.vm_name, canonical)

    def _ensure_stopped(self, what: str) -> None:
        if self.hv.is_running(self.repo.vm_name):
            raise OperationRefusedError(f"arrêtez la VM « {self.repo.vm_name} » avant de faire un {what}")

    def status(self) -> Status:
        active = self.active_disk()
        return Status(
            vm=self.repo.vm_name,
            branch=self.repo.current_branch(),
            head=self.repo.head_commit(),
            running=self.hv.is_running(self.repo.vm_name),
            dirty=active.exists() and disks.has_changes(active),
            active_disk=active,
        )

    # ------------------------------------------------------------------ cycle de vie

    def start(self, author: str) -> None:
        with self._audited("start", author):
            self.hv.start(self.repo.vm_name)

    def stop(self, author: str, force: bool = False) -> None:
        with self._audited("stop", author, force=force or None):
            self.hv.stop(self.repo.vm_name, force=force)
            self._normalize()

    # ------------------------------------------------------------------ commit

    def commit(self, message: str, author: str, live: bool = False) -> Commit:
        if not message.strip():
            raise OperationRefusedError("le message de commit ne peut pas être vide")
        running = self.hv.is_running(self.repo.vm_name)
        if running and live:
            return self._commit_live(message, author)
        with self._audited("commit", author) as extra:
            if running:
                raise OperationRefusedError(
                    f"arrêtez la VM « {self.repo.vm_name} » avant de faire un commit, "
                    "ou utilisez le commit à chaud (--live)"
                )
            self._normalize()
            active = self.active_disk()
            if not active.exists():
                raise VMHubError(f"disque actif introuvable : {active.name} (lancez « vmgit fsck »)")
            if not disks.has_changes(active):
                raise OperationRefusedError("rien à commiter : le disque n'a pas changé depuis le dernier commit")
            obj = self.objects / f"{uuid.uuid4().hex}.qcow2"
            os.replace(active, obj)
            try:
                disks.freeze(obj)
                disks.create_overlay(active, obj)
                commit = self.repo.create_commit(message, author=author, disk=obj.name)
            except BaseException:
                active.unlink(missing_ok=True)
                obj.chmod(0o644)
                os.replace(obj, active)
                raise
            extra["commit"] = commit.id[:8]
        return commit

    def _commit_live(self, message: str, author: str) -> Commit:
        """Commit à chaud : snapshot externe, la VM continue sur un nouveau disque sans s'arrêter."""
        with self._audited("commit", author, live=True) as extra:
            active = self.active_disk()
            if not disks.has_changes(active):
                raise OperationRefusedError("rien à commiter : le disque n'a pas changé depuis le dernier commit")
            new = self.worktree / f"{self._label()}.{uuid.uuid4().hex[:8]}.qcow2"
            start = time.monotonic()
            self.hv.snapshot_external(self.repo.vm_name, new)
            # À partir d'ici, la VM écrit dans `new` : l'ancien disque actif ne bouge plus.
            _atomic_pointer(self._pointer(), new.name)
            obj = self.objects / f"{uuid.uuid4().hex}.qcow2"
            if not _link_or_copy(active, obj):  # même fichier, sans copie : il devient le disque figé du commit
                _atomic_pointer(_copy_marker(active), obj.name)  # copie : _normalize retrouvera l'objet ainsi
            disks.freeze(obj)
            commit = self.repo.create_commit(message, author=author, disk=obj.name)
            extra["commit"] = commit.id[:8]
            extra["duration_ms"] = round((time.monotonic() - start) * 1000)
        return commit

    # ------------------------------------------------------------------ branches

    def create_branch(self, name: str, author: str, start: str = "HEAD") -> str:
        with self._audited("branch.create", author, branch=name):
            commit_id = self.repo.create_branch(name, start)
            try:
                disks.create_overlay(self.worktree / f"{name}.qcow2", self.object_path(commit_id))
            except BaseException:
                self.repo._delete_ref("heads", name)
                raise
        return commit_id

    def delete_branch(self, name: str, author: str) -> None:
        with self._audited("branch.delete", author, branch=name):
            self.repo.delete_branch(name)
            (self.worktree / f"{name}.qcow2").unlink(missing_ok=True)

    # ------------------------------------------------------------------ checkout

    def checkout(self, rev: str, author: str, force: bool = False) -> float:
        """Bascule la VM sur une branche ou un commit. Renvoie la durée en secondes."""
        start = time.monotonic()
        with self._audited("checkout", author, target=rev, force=force or None) as extra:
            self._ensure_stopped("checkout")
            self._normalize()
            current_branch = self.repo.current_branch()
            if rev == current_branch:
                if not force:
                    raise OperationRefusedError(
                        f"la VM est déjà sur la branche « {rev} » "
                        "(--force pour abandonner ses changements non commités)"
                    )
                # comme « git checkout -f » : on repart du dernier commit de la branche (#64)
                commit_id = self.repo.branches()[rev]
                active = self.active_disk()
                active.unlink(missing_ok=True)
                disks.create_overlay(active, self.object_path(commit_id))
                self.hv.set_disk(self.repo.vm_name, active)
                extra["commit"] = commit_id[:8]
                extra["reset"] = True
                extra["duration_ms"] = round((time.monotonic() - start) * 1000)
                return time.monotonic() - start
            old_active = self.active_disk()
            dirty = old_active.exists() and disks.has_changes(old_active)
            if dirty and not force:
                raise OperationRefusedError(
                    "la VM a des changements non commités : faites un commit, ou utilisez --force pour les abandonner"
                )
            is_branch = rev in self.repo.branches()
            commit_id = self.repo.resolve(rev)
            target = self.worktree / (f"{rev}.qcow2" if is_branch else "HEAD.qcow2")
            if not is_branch:
                target.unlink(missing_ok=True)
            if not target.exists():
                disks.create_overlay(target, self.object_path(commit_id))
            self.repo.set_head(rev)
            self.hv.set_disk(self.repo.vm_name, target)
            if old_active != target and (dirty or current_branch is None):
                # --force : les changements non commités sont abandonnés (on repart du dernier commit).
                old_head = self.repo.branches().get(current_branch) if current_branch else None
                old_active.unlink(missing_ok=True)
                if old_head:
                    disks.create_overlay(old_active, self.object_path(old_head))
            extra["commit"] = commit_id[:8]
            extra["duration_ms"] = round((time.monotonic() - start) * 1000)
        return time.monotonic() - start

    # ------------------------------------------------------------------ diff

    def diff(self, rev_a: str | None = None, rev_b: str | None = None, with_patch: bool = True):
        """Compare deux commits, ou un commit et la copie de travail (disque actif) si `rev_b` est absent.

        Sans argument : changements non commités (HEAD → copie de travail).
        """
        from .diffing import diff_disks

        before = self.object_path(self.repo.resolve(rev_a or "HEAD"))
        after = self.object_path(self.repo.resolve(rev_b)) if rev_b else self.active_disk()
        return diff_disks(before, after, with_patch=with_patch)

    # ------------------------------------------------------------------ vérification

    def fsck(self) -> list[str]:
        """Vérifie toute la chaîne : objets présents, en lecture seule, sains, et branches cohérentes."""
        problems: list[str] = []
        self._normalize()
        for cid in self.repo.all_commit_ids():
            try:
                obj = self.object_path(cid)
                if not obj.is_file():
                    problems.append(f"commit {cid[:8]} : disque manquant ({obj.name})")
                    continue
                if obj.stat().st_mode & 0o222:
                    problems.append(f"commit {cid[:8]} : disque modifiable (il devrait être en lecture seule)")
                disks.check(obj)
            except VMHubError as exc:
                problems.append(f"commit {cid[:8]} : {exc.message}")
        refs = dict(self.repo.branches())
        for name, cid in refs.items():
            active = self.active_disk() if name == self.repo.current_branch() else self.worktree / f"{name}.qcow2"
            try:
                if not active.exists():
                    problems.append(f"branche {name} : disque actif manquant")
                    continue
                backing = disks.info(active).backing
                expected = self.object_path(cid)
                if backing is None or not backing.exists() or not os.path.samefile(backing, expected):
                    problems.append(f"branche {name} : le disque actif ne s'appuie pas sur le commit {cid[:8]}")
                disks.chain(active)
            except VMHubError as exc:
                problems.append(f"branche {name} : {exc.message}")
        self.audit.write(
            "fsck", "ok" if not problems else "problèmes", user=None, vm=self.repo.vm_name, problems=len(problems)
        )
        return problems


def _copy_marker(disk: Path) -> Path:
    return disk.with_name(disk.name + ".objet")


def _link_or_copy(src: Path, dst: Path) -> bool:
    """Lien physique (aucune copie) ; à défaut, copie. Renvoie True si c'est un lien.

    Pendant qu'une VM tourne, libvirt donne son disque à l'utilisateur de QEMU (libvirt-qemu) : le
    noyau refuse alors un lien physique à l'Agent (`fs.protected_hardlinks`), sauf s'il a la
    capacité CAP_FOWNER (donnée par deploy/vmhub-agent.service). Sans elle, le disque, qui ne
    change plus (QEMU écrit désormais dans le nouveau), est copié.
    """
    try:
        os.link(src, dst)
        return True
    except PermissionError:
        tmp = dst.with_suffix(".part")
        try:
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
        finally:
            tmp.unlink(missing_ok=True)
        return False


def _atomic_pointer(path: Path, value: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    os.replace(tmp, path)
