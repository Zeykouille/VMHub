"""Opérations sur les VM versionnées d'un nœud, renvoyées sous forme de dictionnaires JSON.

`LocalNode` agit sur les dépôts `.vmgit/` de la machine où il tourne. Il est utilisé :
- par **VMHub Agent**, sur chaque hyperviseur, qui l'expose au Server en TLS mutuel ;
- par **VMHub Server**, pour les dépôts de sa propre machine (démonstration).

`vmhub.server.agent_client.AgentNode` offre exactement les mêmes méthodes en interrogeant un Agent :
l'API du Server ne fait pas la différence entre un nœud local et un nœud distant.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from . import disks
from .errors import CorruptObjectError, InvalidRefNameError, OperationRefusedError, RefNotFoundError, VMHubError
from .hypervisor import SimulatedHypervisor
from .repository import VMGIT_DIR, Repository
from .versioned_vm import VersionedVM, link_or_copy

VM_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
OBJECT_NAME = re.compile(r"^[0-9a-f]{32}\.qcow2$")


def check_vm_name(name: str) -> str:
    if not VM_NAME.match(name):
        raise InvalidRefNameError(f"nom de VM invalide : « {name} » (lettres, chiffres, . _ -)")
    return name


class LocalNode:
    kind = "local"

    def __init__(self, name: str, repos_dir: Path, hypervisor: str | None = None):
        self.name = name
        self.repos_dir = Path(repos_dir)
        # hyperviseur des VM reçues (push) ou créées ici ; « simulation » pour la démonstration et les tests
        self.hypervisor = hypervisor or os.environ.get("VMHUB_HYPERVISOR", "libvirt")

    # ------------------------------------------------------------------ accès

    def vm_names(self) -> list[str]:
        if not self.repos_dir.is_dir():
            return []
        return sorted(p.name for p in self.repos_dir.iterdir() if (p / VMGIT_DIR / "HEAD").is_file())

    def _root(self, name: str) -> Path:
        return self.repos_dir / name

    def vm(self, name: str) -> VersionedVM:
        if name not in self.vm_names():
            raise RefNotFoundError(f"VM inconnue sur {self.name} : « {name} »")
        return VersionedVM(Repository(self._root(name)))

    def summary(self, name: str) -> dict:
        vmv = self.vm(name)
        st = vmv.status()
        return {
            "name": name,
            "node": self.name,
            "hypervisor": vmv.repo.hypervisor_kind,
            "running": st.running,
            "branch": st.branch,
            "head": st.head,
            "dirty": st.dirty,
            "account": vmv.repo.account,
        }

    # ------------------------------------------------------------------ lecture

    def list_vms(self) -> list[dict]:
        return [self.summary(n) for n in self.vm_names()]

    def vm_detail(self, name: str) -> dict:
        vmv = self.vm(name)
        repo = vmv.repo
        commits = repo.log("HEAD") if repo.head_commit() else []
        seen = {c.id for c in commits}
        for cid in repo.branches().values():  # commits des autres branches
            for c in repo.log(cid):
                if c.id not in seen:
                    seen.add(c.id)
                    commits.append(c)
        # un commit passe toujours avant ses parents, même créés dans la même seconde
        depth: dict[str, int] = {}
        by_id = {c.id: c for c in commits}
        for c in commits:
            stack = [c.id]
            while stack:
                top = stack[-1]
                todo = [p for p in by_id[top].parents if p in by_id and p not in depth]
                if todo:
                    stack.extend(todo)
                    continue
                stack.pop()
                depth[top] = 1 + max((depth[p] for p in by_id[top].parents if p in by_id), default=0)
        commits.sort(key=lambda c: (c.timestamp, depth[c.id]), reverse=True)
        return {
            **self.summary(name),
            "branches": repo.branches(),
            "tags": repo.tags(),
            "commits": [
                {
                    "id": c.id,
                    "message": c.message,
                    "author": c.author,
                    "timestamp": c.timestamp,
                    "parents": list(c.parents),
                }
                for c in commits
            ],
        }

    def layers(self, name: str, commit: str) -> dict:
        vmv = self.vm(name)
        cid = vmv.repo.resolve(commit)
        out, cur = [], cid
        while cur:
            c = vmv.repo.read_commit(cur)
            path = vmv.object_path(cur)
            out.append(
                {"id": c.id, "message": c.message, "size": disks.info(path).actual_size if path.exists() else None}
            )
            cur = c.parents[0] if c.parents else None
        return {"commit": cid, "layers": out}

    def diff(self, name: str, rev_from: str, rev_to: str | None = None) -> dict:
        """`rev_to` absent : jusqu'à la copie de travail (changements non commités)."""
        vmv = self.vm(name)
        result = vmv.diff(rev_from, rev_to).to_json()
        return {"from": vmv.repo.resolve(rev_from), "to": vmv.repo.resolve(rev_to) if rev_to else None, **result}

    def audit(self, name: str, limit: int = 50) -> dict:
        return {"entries": self.vm(name).audit.tail(limit)}

    # ------------------------------------------------------------------ écriture

    def start(self, name: str, author: str) -> dict:
        self.vm(name).start(author)
        return self.summary(name)

    def stop(self, name: str, author: str, force: bool = False) -> dict:
        self.vm(name).stop(author, force=force)
        return self.summary(name)

    def commit(self, name: str, message: str, author: str, live: bool = False) -> dict:
        c = self.vm(name).commit(message, author, live=live)
        return {"commit": c.id, "message": c.message}

    def checkout(self, name: str, rev: str, author: str, force: bool = False) -> dict:
        seconds = self.vm(name).checkout(rev, author, force=force)
        return {**self.summary(name), "duration_ms": round(seconds * 1000)}

    def create_branch(self, name: str, branch: str, start: str, author: str) -> dict:
        return {"branch": branch, "commit": self.vm(name).create_branch(branch, author, start)}

    def delete_branch(self, name: str, branch: str, author: str) -> dict:
        self.vm(name).delete_branch(branch, author)
        return {"deleted": branch}

    def create_tag(self, name: str, tag: str, rev: str, author: str) -> dict:
        vmv = self.vm(name)
        cid = vmv.repo.create_tag(tag, rev)
        vmv.audit.write("tag.create", "ok", user=author, vm=name, tag=tag, commit=cid[:8])
        return {"tag": tag, "commit": cid}

    def simulate_write(self, name: str, author: str) -> dict:
        """Hyperviseur simulé uniquement : écrit 1 Mo dans le disque, comme le ferait la VM."""
        vmv = self.vm(name)
        if not isinstance(vmv.hv, SimulatedHypervisor):
            raise OperationRefusedError("disponible uniquement avec l'hyperviseur simulé")
        disk = vmv.active_disk()
        offset = (len(vmv.repo.all_commit_ids()) * 7 % 60) * 1024 * 1024
        proc = subprocess.run(
            ["qemu-io", "-c", f"write -P 0x5a {offset} 1M", str(disk)], capture_output=True, text=True
        )
        if proc.returncode != 0:
            raise VMHubError("écriture simulée impossible (qemu-io)")
        vmv.audit.write("simulation.ecriture", "ok", user=author, vm=name, disk=disk.name)
        return self.summary(name)

    # ------------------------------------------------------------------ échange entre nœuds (push / pull)

    def sync_manifest(self, name: str, ref: str) -> dict:
        """Tout ce qu'il faut pour reproduire la branche `ref` ailleurs : commits (racine d'abord) et définition."""
        vmv = self.vm(name)
        repo = vmv.repo
        tip = repo.resolve(ref)
        commits = []
        for c in reversed(repo.log(tip)):
            commits.append({"id": c.id, **c.payload(), "size": vmv.object_path(c.id).stat().st_size})
        return {
            "vm": name,
            "branch": ref if ref in repo.branches() else None,
            "tip": tip,
            "commits": commits,
            "definition": vmv.hv.export_definition(name) if vmv.hv.exists(name) else None,
        }

    def sync_have(self, name: str, ids: list[str]) -> list[str]:
        """Parmi `ids`, les commits déjà présents ici (rien à transférer pour eux)."""
        if name not in self.vm_names():
            return []
        repo = Repository(self._root(name))
        return [i for i in ids if repo.has_commit(i)]

    def download_object(self, name: str, commit_id: str, dest: Path) -> None:
        shutil.copyfile(self.vm(name).object_path(commit_id), dest)

    def upload_commit(self, name: str, commit: dict, src: Path, author: str) -> dict:
        """Reçoit un commit et son disque figé ; le parent doit déjà être présent."""
        check_vm_name(name)
        root = self._root(name)
        if not (root / ".vmgit" / "HEAD").is_file():
            Repository.init(root, name, hypervisor=self.hypervisor)
        repo = Repository(root)
        if repo.has_commit(commit["id"]):
            return {"commit": commit["id"], "imported": False}
        disk = commit.get("disk") or ""
        if not OBJECT_NAME.match(disk):
            raise CorruptObjectError("nom de disque reçu invalide")
        if Path(src).stat().st_size != commit.get("size"):
            raise CorruptObjectError(f"disque reçu incomplet pour le commit {commit['id'][:8]}")
        obj = repo.git_dir / "objects" / disk
        part = obj.with_suffix(".part")
        shutil.move(str(src), part)
        try:
            if commit["parents"]:
                # l'en-tête pointe encore sur le chemin du nœud d'origine : on le rattache à l'objet local
                parent = repo.read_commit(commit["parents"][0])
                disks.set_backing(part, repo.git_dir / "objects" / parent.disk)
            disks.check(part)
            os.replace(part, obj)
            disks.freeze(obj)
            repo.store_commit({k: v for k, v in commit.items() if k != "size"})
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        return {"commit": commit["id"], "imported": True}

    def sync_finish(
        self, name: str, branch: str, tip: str, author: str, force: bool = False, definition: str | None = None
    ) -> dict:
        """Fait pointer la branche sur `tip` et prépare la VM (créée ici si elle n'existait pas)."""
        vmv = self.vm(name)
        repo = vmv.repo
        with vmv._audited("reception", author, branch=branch, commit=tip[:8], force=force or None):
            current = repo.branches().get(branch)
            if current and current != tip and not repo.is_ancestor(current, tip) and not force:
                raise OperationRefusedError(
                    f"la branche « {branch} » a évolué sur {self.name} depuis : elle ne peut pas être écrasée "
                    "sans forcer (réservé aux admins)"
                )
            exists = vmv.hv.exists(name)
            is_current = repo.current_branch() == branch
            worktree = repo.git_dir / "worktree" / f"{branch}.qcow2"
            if exists and is_current:
                if vmv.hv.is_running(name):
                    raise OperationRefusedError(
                        f"arrêtez la VM « {name} » sur {self.name} avant de recevoir la branche"
                    )
                vmv._normalize()
                worktree = vmv.active_disk()
            if worktree.exists() and disks.has_changes(worktree) and not force:
                raise OperationRefusedError(
                    f"la VM « {name} » a des changements non commités sur la branche « {branch} » de {self.name}"
                )
            repo.update_branch(branch, tip)
            worktree.unlink(missing_ok=True)
            disks.create_overlay(worktree, vmv.object_path(tip))
            if not exists:
                if repo.current_branch() != branch:
                    repo.set_head(branch)
                # migration : la VM garde sa MAC, donc son réseau (#63)
                vmv.hv.import_definition(name, definition, worktree, keep_mac=True)
            elif is_current:
                vmv.hv.set_disk(name, worktree)
        return self.summary(name)

    # ------------------------------------------------------------------ fork

    def fork(self, name: str, new_name: str, rev: str, author: str) -> dict:
        """Copie instantanée : la nouvelle VM partage les disques figés (liens physiques, aucune copie)."""
        check_vm_name(new_name)
        if new_name in self.vm_names():
            raise OperationRefusedError(f"une VM « {new_name} » existe déjà sur {self.name}")
        src = self.vm(name)
        with src._audited("fork", author, target=new_name):
            if src.hv.exists(new_name):
                raise OperationRefusedError(f"une VM « {new_name} » existe déjà sur {self.name}")
            tip = src.repo.resolve(rev)
            root = self.repos_dir / new_name
            repo = Repository.init(root, new_name, hypervisor=src.repo.hypervisor_kind)
            try:
                for c in reversed(src.repo.log(tip)):
                    obj = repo.git_dir / "objects" / c.disk
                    if not link_or_copy(src.object_path(c.id), obj):  # lien refusé (disque à libvirt-qemu)
                        disks.freeze(obj)
                    repo.store_commit({"id": c.id, **c.payload()})
                repo.update_branch("main", tip)
                worktree = repo.git_dir / "worktree" / "main.qcow2"
                disks.create_overlay(worktree, repo.git_dir / "objects" / src.repo.read_commit(tip).disk)
                dst = VersionedVM(repo)
                dst.hv.import_definition(new_name, src.hv.export_definition(name), worktree)
                dst.audit.write("fork", "ok", user=author, vm=new_name, source=name, commit=tip[:8])
            except BaseException:
                shutil.rmtree(root, ignore_errors=True)
                raise
        return self.summary(new_name)

    # ------------------------------------------------------------------ stockage et réseaux

    @property
    def resources(self):
        """Pools et réseaux libvirt du nœud (simulés quand l'hyperviseur l'est)."""
        if getattr(self, "_resources", None) is None:
            from .resources import open_resources

            self._resources = open_resources(self.hypervisor, self.repos_dir.parent / "ressources-simulees.json")
        return self._resources

    def list_networks(self) -> list[dict]:
        return [{"node": self.name, **n} for n in self.resources.list_networks()]

    def create_network(self, name: str, mode: str, cidr: str) -> dict:
        return {"node": self.name, **self.resources.create_network(name, mode, cidr)}

    def set_network_active(self, name: str, active: bool) -> dict:
        return {"node": self.name, **self.resources.set_network_active(name, active)}

    def delete_network(self, name: str) -> dict:
        # avec libvirt, la suppression est refusée tant qu'une VM (même arrêtée) est branchée sur ce réseau
        return {"node": self.name, **self.resources.delete_network(name)}

    def list_pools(self) -> list[dict]:
        return [{"node": self.name, **p} for p in self.resources.list_pools()]

    def create_pool(self, name: str) -> dict:
        return {"node": self.name, **self.resources.create_pool(name)}

    def list_volumes(self, pool: str) -> list[dict]:
        return self.resources.list_volumes(pool)

    # ------------------------------------------------------------------ console

    def console_port(self, name: str) -> int:
        """Port VNC local de la VM, pour le relais de la console (Agent → 127.0.0.1)."""
        vmv = self.vm(name)
        if not hasattr(vmv.hv, "vnc_port"):
            raise OperationRefusedError("pas de console avec l'hyperviseur simulé")
        return vmv.hv.vnc_port(name)

    # ------------------------------------------------------------------ supervision

    def stats(self) -> dict:
        from .monitoring import collect

        names = self.vm_names()
        data = collect(self.repos_dir.parent, self.hypervisor, names)
        if self.hypervisor != "libvirt":  # hyperviseur simulé : état des VM versionnées, sans mesures
            data["vms"] = [
                {"name": v["name"], "running": v["running"], "versioned": True, "cpu_percent": None, "ip": None}
                for v in self.list_vms()
            ]
        return {"node": self.name, **data}

    # ------------------------------------------------------------------ modèles, création et suppression de VM

    def list_templates(self) -> list[dict]:
        from .templates import list_templates, templates_dir

        return [{"node": self.name, **t} for t in list_templates(templates_dir(self.repos_dir.parent))]

    def create_vm(self, name: str, template: str, author: str, **options) -> dict:
        from .provision import create_vm

        return create_vm(self, name, template, author, **options)

    def delete_vm(self, name: str, author: str, force: bool = False) -> dict:
        from .provision import delete_vm

        return delete_vm(self, name, author, force=force)

    def set_password(self, name: str, password_hash: str, author: str, user: str | None = None) -> dict:
        from .provision import set_vm_password

        return set_vm_password(self, name, password_hash, author, user=user)


class SingleRepoNode(LocalNode):
    """Un seul dépôt, où qu'il soit sur le disque : utilisé par la commande vmgit (push / pull)."""

    def __init__(self, repo: Repository):
        super().__init__("local", repo.root.parent, hypervisor=repo.hypervisor_kind)
        self.repo_root = repo.root
        self.vm_name = repo.vm_name

    def _root(self, name: str) -> Path:
        if name != self.vm_name:
            raise RefNotFoundError(f"ce dépôt versionne « {self.vm_name} », pas « {name} »")
        return self.repo_root

    def vm_names(self) -> list[str]:
        return [self.vm_name]
