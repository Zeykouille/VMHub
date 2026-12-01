"""Opérations sur les VM versionnées d'un nœud, renvoyées sous forme de dictionnaires JSON.

`LocalNode` agit sur les dépôts `.vmgit/` de la machine où il tourne. Il est utilisé :
- par **VMHub Agent**, sur chaque hyperviseur, qui l'expose au Server en TLS mutuel ;
- par **VMHub Server**, pour les dépôts de sa propre machine (démonstration).

`vmhub.server.agent_client.AgentNode` offre exactement les mêmes méthodes en interrogeant un Agent :
l'API du Server ne fait pas la différence entre un nœud local et un nœud distant.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from . import disks
from .errors import OperationRefusedError, RefNotFoundError, VMHubError
from .hypervisor import SimulatedHypervisor
from .repository import VMGIT_DIR, Repository
from .versioned_vm import VersionedVM


class LocalNode:
    kind = "local"

    def __init__(self, name: str, repos_dir: Path):
        self.name = name
        self.repos_dir = Path(repos_dir)

    # ------------------------------------------------------------------ accès

    def vm_names(self) -> list[str]:
        if not self.repos_dir.is_dir():
            return []
        return sorted(p.name for p in self.repos_dir.iterdir() if (p / VMGIT_DIR / "HEAD").is_file())

    def vm(self, name: str) -> VersionedVM:
        if name not in self.vm_names():
            raise RefNotFoundError(f"VM inconnue sur {self.name} : « {name} »")
        return VersionedVM(Repository(self.repos_dir / name))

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
