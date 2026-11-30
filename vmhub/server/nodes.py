"""Accès du Server aux VM versionnées.

Pour l'instant, le Server lit les dépôts `.vmgit/` présents sur sa propre machine (`LocalNode`).
Quand les Agents seront en place (issue #41), un `AgentNode` exposera la même interface en
interrogeant l'Agent d'un hyperviseur à travers WireGuard : l'API et l'interface ne changeront pas.
"""

from __future__ import annotations

from pathlib import Path

from ..errors import RefNotFoundError
from ..repository import VMGIT_DIR, Repository
from ..versioned_vm import VersionedVM


class LocalNode:
    def __init__(self, name: str, repos_dir: Path):
        self.name = name
        self.repos_dir = Path(repos_dir)

    def vm_names(self) -> list[str]:
        if not self.repos_dir.is_dir():
            return []
        return sorted(p.name for p in self.repos_dir.iterdir() if (p / VMGIT_DIR / "HEAD").is_file())

    def vm(self, name: str) -> VersionedVM:
        if name not in self.vm_names():
            raise RefNotFoundError(f"VM inconnue : « {name} »")
        return VersionedVM(Repository(self.repos_dir / name))
