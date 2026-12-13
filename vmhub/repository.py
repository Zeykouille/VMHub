"""Dépôt `.vmgit/` : le modèle de données de Git appliqué aux VM.

Organisation sur disque (voir README, section 4) ::

    <racine>/.vmgit/
    ├── HEAD                  "ref: refs/heads/main" ou un identifiant de commit (HEAD détaché)
    ├── config                format INI : nom de la VM, branche par défaut, remotes
    ├── refs/heads/<branche>  identifiant du commit pointé par la branche
    ├── refs/tags/<tag>       identifiant du commit pointé par le tag
    ├── commits/<id>.json     métadonnées d'un commit (parents, auteur, date, message, disque)
    ├── objects/              disques qcow2 figés (un par commit)
    └── worktree/             disque actif de la branche courante

Ce module ne touche ni à libvirt ni aux disques : il gère uniquement les métadonnées.
Les opérations sur les disques et les VM s'appuient dessus.
"""

from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .errors import (
    AmbiguousRefError,
    CorruptObjectError,
    InvalidRefNameError,
    NotARepositoryError,
    OperationRefusedError,
    RefExistsError,
    RefNotFoundError,
    RepositoryExistsError,
)

VMGIT_DIR = ".vmgit"
FORMAT_VERSION = "1"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX_PREFIX = re.compile(r"^[0-9a-f]{4,64}$")
_REF_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
MIN_PREFIX = 4


# --------------------------------------------------------------------------- utilitaires


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _atomic_write(path: Path, content: str) -> None:
    """Écrit un fichier sans jamais laisser de version à moitié écrite."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def validate_ref_name(name: str) -> str:
    """Vérifie un nom de branche ou de tag (règles proches de celles de Git)."""
    problems = (
        not name
        or len(name) > 100
        or not _REF_NAME.match(name)
        or ".." in name
        or "//" in name
        or name.endswith(("/", ".", ".lock"))
        or any(part.startswith(".") for part in name.split("/"))
        or name == "HEAD"
        or _HEX_PREFIX.match(name) is not None  # éviterait la confusion avec un identifiant
    )
    if problems:
        raise InvalidRefNameError(
            f"nom invalide : « {name} ». Utilisez des lettres, chiffres, « . », « _ », « - » ou « / »."
        )
    return name


# --------------------------------------------------------------------------- commits


@dataclass(frozen=True)
class Commit:
    """Un commit : un état figé du disque d'une VM, avec ses métadonnées."""

    vm: str
    parents: tuple[str, ...]
    author: str
    timestamp: str
    message: str
    disk: str | None = None  # fichier du disque figé dans objects/ (None tant que non rattaché)
    id: str = field(default="", compare=False)

    def payload(self) -> dict:
        data = asdict(self)
        data.pop("id")
        data["parents"] = list(self.parents)
        return data

    def compute_id(self) -> str:
        canonical = json.dumps(self.payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @property
    def short_id(self) -> str:
        return self.id[:8]


# --------------------------------------------------------------------------- dépôt


class Repository:
    """Accès en lecture / écriture à un dépôt `.vmgit/`."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.git_dir = self.root / VMGIT_DIR
        if not (self.git_dir / "HEAD").is_file():
            raise NotARepositoryError(f"aucun dépôt vmgit dans {self.root} (lancez « vmgit init »)")
        self._config = configparser.ConfigParser()
        self._config.read(self.git_dir / "config", encoding="utf-8")

    # ---- création / ouverture

    @classmethod
    def init(cls, root: Path, vm_name: str, default_branch: str = "main", hypervisor: str = "libvirt") -> Repository:
        root = Path(root).resolve()
        git_dir = root / VMGIT_DIR
        if git_dir.exists():
            raise RepositoryExistsError(f"un dépôt vmgit existe déjà dans {root}")
        if not vm_name or not _REF_NAME.match(vm_name):
            raise InvalidRefNameError(f"nom de VM invalide : « {vm_name} »")
        validate_ref_name(default_branch)

        for sub in ("refs/heads", "refs/tags", "commits", "objects", "worktree", "logs"):
            (git_dir / sub).mkdir(parents=True, exist_ok=True)

        config = configparser.ConfigParser()
        config["core"] = {
            "format": FORMAT_VERSION,
            "vm": vm_name,
            "default_branch": default_branch,
            "hypervisor": hypervisor,
        }
        lines: list[str] = []
        for section in config.sections():
            lines.append(f"[{section}]")
            lines.extend(f"{key} = {value}" for key, value in config[section].items())
        _atomic_write(git_dir / "config", "\n".join(lines) + "\n")
        _atomic_write(git_dir / "HEAD", f"ref: refs/heads/{default_branch}\n")
        return cls(root)

    @classmethod
    def discover(cls, start: Path | None = None) -> Repository:
        """Cherche un dépôt en remontant depuis `start`, comme Git."""
        current = Path(start or Path.cwd()).resolve()
        for candidate in (current, *current.parents):
            if (candidate / VMGIT_DIR / "HEAD").is_file():
                return cls(candidate)
        raise NotARepositoryError(f"aucun dépôt vmgit dans {current} ni dans ses parents")

    # ---- configuration

    @property
    def vm_name(self) -> str:
        return self._config.get("core", "vm")

    @property
    def hypervisor_kind(self) -> str:
        return self._config.get("core", "hypervisor", fallback="libvirt")

    @property
    def account(self) -> str | None:
        """Compte de connexion de la VM (celui du modèle), s'il est connu."""
        return self._config.get("vm", "account", fallback=None)

    def set_account(self, account: str) -> None:
        if not self._config.has_section("vm"):
            self._config["vm"] = {}
        self._config["vm"]["account"] = account
        self._write_config()

    @property
    def default_branch(self) -> str:
        return self._config.get("core", "default_branch", fallback="main")

    # ---- HEAD

    def _read_head(self) -> str:
        return (self.git_dir / "HEAD").read_text(encoding="utf-8").strip()

    def current_branch(self) -> str | None:
        """Branche courante, ou None si HEAD est détaché."""
        head = self._read_head()
        if head.startswith("ref: refs/heads/"):
            return head.removeprefix("ref: refs/heads/")
        return None

    def head_commit(self) -> str | None:
        """Commit pointé par HEAD, ou None si la branche courante n'a encore aucun commit."""
        branch = self.current_branch()
        if branch is None:
            return self._read_head()
        return self._read_ref("heads", branch)

    def set_head(self, rev: str) -> None:
        """Déplace HEAD vers une branche (attaché) ou vers un commit (détaché).

        Ne modifie que les métadonnées : le changement de disque de la VM est fait par la couche VM.
        """
        if self._ref_path("heads", rev).is_file():
            _atomic_write(self.git_dir / "HEAD", f"ref: refs/heads/{rev}\n")
            return
        commit_id = self.resolve(rev)
        _atomic_write(self.git_dir / "HEAD", f"{commit_id}\n")

    # ---- références

    def _ref_path(self, kind: str, name: str) -> Path:
        return self.git_dir / "refs" / kind / name

    def _read_ref(self, kind: str, name: str) -> str | None:
        path = self._ref_path(kind, name)
        if not path.is_file():
            return None
        value = path.read_text(encoding="utf-8").strip()
        if not _HEX64.match(value):
            raise CorruptObjectError(f"référence corrompue : refs/{kind}/{name}")
        return value

    def _write_ref(self, kind: str, name: str, commit_id: str) -> None:
        _atomic_write(self._ref_path(kind, name), f"{commit_id}\n")

    def _list_refs(self, kind: str) -> dict[str, str]:
        base = self.git_dir / "refs" / kind
        refs: dict[str, str] = {}
        for path in sorted(p for p in base.rglob("*") if p.is_file() and not p.name.startswith(".")):
            name = path.relative_to(base).as_posix()
            value = self._read_ref(kind, name)
            if value:
                refs[name] = value
        return refs

    def _delete_ref(self, kind: str, name: str) -> None:
        path = self._ref_path(kind, name)
        path.unlink()
        base = self.git_dir / "refs" / kind
        parent = path.parent
        while parent != base and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent

    # ---- branches

    def branches(self) -> dict[str, str]:
        return self._list_refs("heads")

    def create_branch(self, name: str, start: str = "HEAD") -> str:
        validate_ref_name(name)
        if self._ref_path("heads", name).exists():
            raise RefExistsError(f"la branche « {name} » existe déjà")
        commit_id = self.resolve(start)
        self._write_ref("heads", name, commit_id)
        return commit_id

    def delete_branch(self, name: str) -> None:
        if not self._ref_path("heads", name).is_file():
            raise RefNotFoundError(f"branche inconnue : « {name} »")
        if name == self.current_branch():
            raise OperationRefusedError(
                f"impossible de supprimer la branche courante « {name} » : faites d'abord un checkout"
            )
        self._delete_ref("heads", name)

    # ---- tags

    def tags(self) -> dict[str, str]:
        return self._list_refs("tags")

    def create_tag(self, name: str, rev: str = "HEAD") -> str:
        validate_ref_name(name)
        if self._ref_path("tags", name).exists():
            raise RefExistsError(f"le tag « {name} » existe déjà")
        commit_id = self.resolve(rev)
        self._write_ref("tags", name, commit_id)
        return commit_id

    def delete_tag(self, name: str) -> None:
        if not self._ref_path("tags", name).is_file():
            raise RefNotFoundError(f"tag inconnu : « {name} »")
        self._delete_ref("tags", name)

    # ---- commits

    def _commit_path(self, commit_id: str) -> Path:
        return self.git_dir / "commits" / f"{commit_id}.json"

    def create_commit(
        self,
        message: str,
        author: str,
        disk: str | None = None,
        parents: list[str] | None = None,
        timestamp: str | None = None,
    ) -> Commit:
        """Enregistre un commit et fait avancer la branche courante (ou HEAD s'il est détaché)."""
        if not message.strip():
            raise OperationRefusedError("le message de commit ne peut pas être vide")
        if parents is None:
            head = self.head_commit()
            parents = [head] if head else []
        for parent in parents:
            if not self._commit_path(parent).is_file():
                raise RefNotFoundError(f"commit parent inconnu : {parent[:8]}")

        draft = Commit(
            vm=self.vm_name,
            parents=tuple(parents),
            author=author,
            timestamp=timestamp or _now_iso(),
            message=message.strip(),
            disk=disk,
        )
        commit = Commit(**{**draft.payload(), "parents": draft.parents}, id=draft.compute_id())
        content = json.dumps(commit.payload(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        _atomic_write(self._commit_path(commit.id), content)

        branch = self.current_branch()
        if branch is None:
            _atomic_write(self.git_dir / "HEAD", f"{commit.id}\n")
        else:
            self._write_ref("heads", branch, commit.id)
        return commit

    def read_commit(self, commit_id: str) -> Commit:
        path = self._commit_path(commit_id)
        if not path.is_file():
            raise RefNotFoundError(f"commit inconnu : {commit_id[:8]}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            commit = Commit(
                vm=data["vm"],
                parents=tuple(data["parents"]),
                author=data["author"],
                timestamp=data["timestamp"],
                message=data["message"],
                disk=data.get("disk"),
                id=commit_id,
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise CorruptObjectError(f"commit illisible : {commit_id[:8]}") from exc
        if commit.compute_id() != commit_id:
            raise CorruptObjectError(
                f"commit {commit_id[:8]} corrompu : son contenu ne correspond plus à son identifiant"
            )
        return commit

    def all_commit_ids(self) -> list[str]:
        return sorted(p.stem for p in (self.git_dir / "commits").glob("*.json"))

    # ---- résolution d'une révision

    def resolve(self, rev: str) -> str:
        """Transforme une révision en identifiant de commit.

        Accepte : HEAD, un nom de branche, un nom de tag, un identifiant complet ou un préfixe
        d'au moins 4 caractères.
        """
        if rev == "HEAD":
            head = self.head_commit()
            if head is None:
                raise RefNotFoundError(f"la branche « {self.current_branch()} » n'a encore aucun commit")
            return head
        for kind in ("heads", "tags"):
            if self._ref_path(kind, rev).is_file():
                return self._read_ref(kind, rev)  # type: ignore[return-value]
        if _HEX64.match(rev) and self._commit_path(rev).is_file():
            return rev
        if _HEX_PREFIX.match(rev) and len(rev) >= MIN_PREFIX:
            matches = [cid for cid in self.all_commit_ids() if cid.startswith(rev)]
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise AmbiguousRefError(f"identifiant ambigu : « {rev} » correspond à {len(matches)} commits")
        raise RefNotFoundError(f"révision inconnue : « {rev} »")

    # ---- historique

    def log(self, rev: str | list[str] = "HEAD", limit: int | None = None) -> list[Commit]:
        """Commits accessibles depuis `rev` (une révision ou une liste), du plus récent au plus ancien."""
        revs = [rev] if isinstance(rev, str) else rev
        seen: set[str] = set()
        stack = [self.resolve(r) for r in revs]
        commits: list[Commit] = []
        while stack:
            cid = stack.pop()
            if cid in seen:
                continue
            seen.add(cid)
            commit = self.read_commit(cid)
            commits.append(commit)
            stack.extend(commit.parents)
        # Tri par date, puis par « génération » (distance à la racine) : un commit passe toujours
        # avant ses parents, même quand plusieurs commits ont été créés dans la même seconde.
        by_id = {c.id: c for c in commits}
        generation: dict[str, int] = {}

        def gen(cid: str) -> int:
            # version itérative : pas de limite de récursion sur les longs historiques
            stack = [cid]
            while stack:
                top = stack[-1]
                parents = [p for p in by_id[top].parents if p in by_id and p not in generation]
                if parents:
                    stack.extend(parents)
                    continue
                stack.pop()
                if top not in generation:
                    known = [generation[p] for p in by_id[top].parents if p in generation]
                    generation[top] = 1 + max(known, default=0)
            return generation[cid]

        commits.sort(key=lambda c: (c.timestamp, gen(c.id), c.id), reverse=True)
        return commits[:limit] if limit else commits

    def decorations(self) -> dict[str, list[str]]:
        """Pour chaque commit, la liste des branches et tags qui pointent dessus."""
        deco: dict[str, list[str]] = {}
        for name, cid in self.branches().items():
            deco.setdefault(cid, []).append(name)
        for name, cid in self.tags().items():
            deco.setdefault(cid, []).append(f"tag: {name}")
        return deco

    def all_refs_revs(self) -> list[str]:
        """HEAD (s'il a un commit), toutes les branches et tous les tags : pour `log --all`."""
        revs = ["HEAD"] if self.head_commit() else []
        return revs + list(self.branches().values()) + list(self.tags().values())

    # ---- échange entre dépôts (push / pull / fork)

    def has_commit(self, commit_id: str) -> bool:
        return _HEX64.match(commit_id) is not None and self._commit_path(commit_id).is_file()

    def store_commit(self, data: dict) -> Commit:
        """Enregistre un commit reçu d'un autre dépôt, après vérification de son identifiant."""
        try:
            commit = Commit(
                vm=data["vm"],
                parents=tuple(data["parents"]),
                author=data["author"],
                timestamp=data["timestamp"],
                message=data["message"],
                disk=data.get("disk"),
                id=data["id"],
            )
        except (KeyError, TypeError) as exc:
            raise CorruptObjectError("commit reçu incomplet") from exc
        if not _HEX64.match(commit.id) or commit.compute_id() != commit.id:
            raise CorruptObjectError(f"commit reçu corrompu : {str(data.get('id'))[:8]}")
        for parent in commit.parents:
            if not self.has_commit(parent):
                raise RefNotFoundError(f"parent manquant pour le commit reçu {commit.id[:8]}")
        if not self.has_commit(commit.id):
            content = json.dumps(commit.payload(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
            _atomic_write(self._commit_path(commit.id), content)
        return commit

    def update_branch(self, name: str, commit_id: str) -> None:
        validate_ref_name(name)
        if not self.has_commit(commit_id):
            raise RefNotFoundError(f"commit inconnu : {commit_id[:8]}")
        self._write_ref("heads", name, commit_id)

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return any(c.id == ancestor for c in self.log(descendant))

    # ---- remotes (dossiers de dépôts d'un autre nœud, pour vmgit push / pull)

    def remotes(self) -> dict[str, str]:
        return {
            sec.removeprefix("remote "): self._config.get(sec, "path")
            for sec in self._config.sections()
            if sec.startswith("remote ")
        }

    def set_remote(self, name: str, path: str | None) -> None:
        validate_ref_name(name)
        section = f"remote {name}"
        if path is None:
            if not self._config.has_section(section):
                raise RefNotFoundError(f"remote inconnu : « {name} »")
            self._config.remove_section(section)
        else:
            if self._config.has_section(section):
                raise RefExistsError(f"le remote « {name} » existe déjà")
            self._config[section] = {"path": path}
        self._write_config()

    def _write_config(self) -> None:
        lines: list[str] = []
        for sec in self._config.sections():
            lines.append(f"[{sec}]")
            lines.extend(f"{key} = {value}" for key, value in self._config[sec].items())
        _atomic_write(self.git_dir / "config", "\n".join(lines) + "\n")
