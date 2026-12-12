"""Couche disques : manipulation des images qcow2 avec `qemu-img`.

Un commit est un disque qcow2 figé (lecture seule) dans `.vmgit/objects/`. Le disque actif de
chaque branche est une petite image qcow2 dans `.vmgit/worktree/` qui s'appuie (backing file)
sur le disque du dernier commit : elle ne contient que les modifications depuis ce commit.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .errors import CorruptObjectError, VMHubError


class DiskToolError(VMHubError):
    code = "disk_tool"


def _qemu_img(*args: str) -> str:
    exe = shutil.which("qemu-img")
    if exe is None:
        raise DiskToolError("qemu-img est introuvable : installez qemu-utils (Linux) ou qemu (macOS).")
    proc = subprocess.run([exe, *args], capture_output=True, text=True)
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout).strip().splitlines()
        raise DiskToolError(f"qemu-img {args[0]} a échoué : {message[-1] if message else 'erreur inconnue'}")
    return proc.stdout


@dataclass(frozen=True)
class DiskInfo:
    path: Path
    format: str
    virtual_size: int
    actual_size: int
    backing: Path | None


def info(path: Path) -> DiskInfo:
    data = json.loads(_qemu_img("info", "--output=json", "-U", str(path)))
    backing = data.get("full-backing-filename") or data.get("backing-filename")
    return DiskInfo(
        path=Path(path),
        format=data["format"],
        virtual_size=int(data["virtual-size"]),
        actual_size=int(data.get("actual-size", 0)),
        backing=Path(backing) if backing else None,
    )


def chain(path: Path) -> list[DiskInfo]:
    """Chaîne complète, du disque donné jusqu'au disque de base."""
    result: list[DiskInfo] = []
    current: Path | None = Path(path)
    seen: set[Path] = set()
    while current is not None:
        if current in seen:
            raise CorruptObjectError(f"chaîne de disques en boucle autour de {current.name}")
        seen.add(current)
        if not current.exists():
            raise CorruptObjectError(f"disque manquant dans la chaîne : {current}")
        disk = info(current)
        result.append(disk)
        current = disk.backing
    return result


def create_overlay(path: Path, backing: Path) -> None:
    """Crée une image qcow2 vide qui s'appuie sur `backing`."""
    backing = Path(backing).resolve()
    fmt = info(backing).format
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    _qemu_img("create", "-q", "-f", "qcow2", "-b", str(backing), "-F", fmt, str(path))


def create_base(path: Path, size: str) -> None:
    """Crée un disque qcow2 vide (pour les tests et les démonstrations)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    _qemu_img("create", "-q", "-f", "qcow2", str(path), size)


def copy_standalone(src: Path, dest: Path, size_bytes: int | None = None) -> None:
    """Copie `src` en qcow2 autonome (sans image parente), agrandie à `size_bytes` si besoin."""
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    _qemu_img("convert", "-q", "-O", "qcow2", str(src), str(dest))
    if size_bytes and size_bytes > info(dest).virtual_size:
        _qemu_img("resize", "-q", str(dest), str(size_bytes))


def has_changes(path: Path) -> bool:
    """Vrai si l'image contient des données écrites depuis sa création (changements non commités)."""
    extents = json.loads(_qemu_img("map", "--output=json", "-U", str(path)))
    return any(e.get("depth") == 0 and e.get("present") for e in extents)


def check(path: Path) -> None:
    """Vérifie l'intégrité interne d'une image qcow2 (tables, clusters)."""
    exe = shutil.which("qemu-img")
    if exe is None:
        raise DiskToolError("qemu-img est introuvable.")
    proc = subprocess.run([exe, "check", "--output=json", "-U", str(path)], capture_output=True, text=True)
    try:
        data = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except ValueError:
        data = {}
    errors = int(data.get("corruptions", 0)) + int(data.get("check-errors", 0))
    if proc.returncode not in (0,) or errors:
        raise CorruptObjectError(f"disque corrompu : {Path(path).name} ({errors or 'erreur'} problème(s) détecté(s))")


def set_backing(path: Path, backing: Path) -> None:
    """Change seulement le parent inscrit dans l'en-tête (le contenu des deux disques est identique).

    À n'utiliser que VM arrêtée : sert à remplacer un chemin de travail par celui d'un objet figé.
    """
    path = Path(path)
    mode = path.stat().st_mode & 0o777
    path.chmod(mode | 0o200)
    try:
        _qemu_img("rebase", "-u", "-F", info(backing).format, "-b", str(Path(backing).resolve()), str(path))
    finally:
        path.chmod(mode)


def freeze(path: Path) -> None:
    """Passe un disque en lecture seule : un commit ne doit plus jamais être modifié."""
    Path(path).chmod(0o444)
