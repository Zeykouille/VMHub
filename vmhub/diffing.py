"""Diff du contenu de deux disques de VM, sans démarrer la VM (libguestfs).

Chaque disque est ouvert **en lecture seule** dans une petite machine d'inspection libguestfs, ses
systèmes de fichiers sont montés, puis on compare les arborescences : fichiers ajoutés, supprimés,
modifiés (taille, puis empreinte SHA-256 si besoin), avec un diff ligne à ligne pour les petits
fichiers texte.

libguestfs est un paquet système (python3-guestfs, Linux uniquement) : sans lui, `vmgit diff`
renvoie une erreur claire.
"""

from __future__ import annotations

import difflib
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .errors import VMHubError

# Dossiers sans intérêt ou volatils : jamais comparés
EXCLUDED = (
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/tmp",
    "/var/tmp",
    "/var/cache",
    "/var/log/journal",
    "/lost+found",
    "/snap",
)
TEXT_MAX = 256 * 1024
MAX_TEXT_DIFFS = 50

# Fichiers dont le diff ne montre jamais le contenu (seulement qu'ils ont changé) : mots de passe hachés,
# clés privées, configuration cloud-init (qui contient le haché du mot de passe donné à la création).
SENSITIVE = re.compile(
    r"^(/etc/(g?shadow-?|security/opasswd|ssl/private/.*|ssh/ssh_host_[^/]*_key)"
    r"|/var/lib/cloud/(seed/nocloud/user-data|instances?/(.*/)?user-data\.txt(\.i)?)"
    r"|.*/\.ssh/id_[^/.]+)$"
)


def is_sensitive(path: str) -> bool:
    return bool(SENSITIVE.match(path))


class DiffUnavailableError(VMHubError):
    code = "diff_unavailable"


@dataclass
class FileChange:
    path: str
    kind: str  # "ajouté", "supprimé", "modifié"
    size_before: int | None = None
    size_after: int | None = None
    added_lines: int | None = None
    removed_lines: int | None = None
    patch: list[str] = field(default_factory=list)
    sensitive: bool = False  # contenu jamais montré (mots de passe hachés, clés privées)


@dataclass
class DiffResult:
    changes: list[FileChange]
    files_before: int
    files_after: int

    def summary(self) -> dict:
        count = {k: sum(1 for c in self.changes if c.kind == k) for k in ("ajouté", "modifié", "supprimé")}
        return {"files_before": self.files_before, "files_after": self.files_after, **count}

    def to_json(self) -> dict:
        return {
            "summary": self.summary(),
            "changes": [c.__dict__ for c in self.changes],
        }


def _guestfs():
    try:
        import guestfs  # type: ignore[import-not-found]
    except ImportError as exc:
        raise DiffUnavailableError(
            "libguestfs est introuvable sur ce nœud : installez python3-guestfs (Linux). "
            "Le diff s'exécute sur les hyperviseurs, là où sont les disques."
        ) from exc
    return guestfs


class _Snapshot:
    """Un disque ouvert en lecture seule : liste des fichiers et lecture de leur contenu."""

    def __init__(self, disk: Path):
        guestfs = _guestfs()
        # Lancé avec « sudo -u vmhub », l'environnement garde le dossier temporaire de l'utilisateur
        # d'origine (XDG_RUNTIME_DIR), où libguestfs ne peut pas écrire : on l'ignore alors.
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if runtime and not os.access(runtime, os.W_OK):
            os.environ.pop("XDG_RUNTIME_DIR")
        self.g = guestfs.GuestFS(python_return_dict=True)
        self.g.add_drive_opts(str(disk), readonly=1, format="qcow2")
        try:
            self.g.launch()
        except RuntimeError as exc:
            raise DiffUnavailableError(f"libguestfs n'a pas pu démarrer : {exc}") from exc
        self._mount()

    def _mount(self) -> None:
        g = self.g
        roots = g.inspect_os()
        if roots:  # système d'exploitation reconnu : on monte comme il le ferait lui-même
            mounts = g.inspect_get_mountpoints(roots[0])
            for mountpoint in sorted(mounts, key=len):
                try:
                    g.mount_ro(mounts[mountpoint], mountpoint)
                except RuntimeError:
                    pass
            return
        filesystems = [dev for dev, fs in g.list_filesystems().items() if fs not in ("swap", "unknown", "")]
        if not filesystems:
            raise DiffUnavailableError("aucun système de fichiers lisible dans ce disque")
        g.mount_ro(filesystems[0], "/")

    def files(self) -> dict[str, tuple[int, int, bool]]:
        """chemin -> (taille, mtime en nanosecondes, fichier ordinaire ?) pour toute l'arborescence hors exclusions."""
        g = self.g
        out: dict[str, tuple[int, int, bool]] = {}
        paths = ["/" + p for p in g.find("/")]
        paths = [p for p in paths if not any(p == e or p.startswith(e + "/") for e in EXCLUDED)]
        # lstatnslist attend des noms d'un même dossier : on regroupe par dossier
        by_dir: dict[str, list[str]] = {}
        for p in paths:
            parent, _, name = p.rpartition("/")
            by_dir.setdefault(parent or "/", []).append(name)
        for parent, names in by_dir.items():
            for i in range(0, len(names), 500):
                chunk = names[i : i + 500]
                for name, st in zip(chunk, g.lstatnslist(parent, chunk), strict=True):
                    mode = st["st_mode"]
                    if stat.S_ISDIR(mode):
                        continue
                    path = (parent.rstrip("/") + "/" + name) if parent != "/" else "/" + name
                    # date à la nanoseconde : une réécriture de même taille dans la même seconde
                    # doit être vue (ext4 garde les nanosecondes)
                    mtime_ns = st["st_mtime_sec"] * 1_000_000_000 + st["st_mtime_nsec"]
                    out[path] = (st["st_size"], mtime_ns, stat.S_ISREG(mode))
        return out

    def checksum(self, path: str) -> str:
        return self.g.checksum("sha256", path)

    def read_text(self, path: str) -> list[str] | None:
        data = self.g.read_file(path)
        if b"\x00" in data[:8192]:
            return None
        try:
            return data.decode("utf-8").splitlines()
        except UnicodeDecodeError:
            return None

    def close(self) -> None:
        try:
            self.g.umount_all()
            self.g.shutdown()
        finally:
            self.g.close()


def diff_disks(before: Path, after: Path, with_patch: bool = True) -> DiffResult:
    a, b = _Snapshot(before), None
    try:
        b = _Snapshot(after)
        files_a, files_b = a.files(), b.files()
        changes: list[FileChange] = []
        for path in sorted(files_b.keys() - files_a.keys()):
            changes.append(FileChange(path, "ajouté", size_after=files_b[path][0], sensitive=is_sensitive(path)))
        for path in sorted(files_a.keys() - files_b.keys()):
            changes.append(FileChange(path, "supprimé", size_before=files_a[path][0], sensitive=is_sensitive(path)))
        text_diffs = 0
        for path in sorted(files_a.keys() & files_b.keys()):
            (size_a, mtime_a, reg_a), (size_b, mtime_b, reg_b) = files_a[path], files_b[path]
            if (size_a, mtime_a) == (size_b, mtime_b):
                continue  # inchangé (même taille, même date)
            if reg_a and reg_b and size_a == size_b and a.checksum(path) == b.checksum(path):
                continue  # date différente mais contenu identique
            change = FileChange(path, "modifié", size_before=size_a, size_after=size_b, sensitive=is_sensitive(path))
            readable = reg_a and reg_b and max(size_a, size_b) <= TEXT_MAX and text_diffs < MAX_TEXT_DIFFS
            if with_patch and readable and not change.sensitive:
                old, new = a.read_text(path), b.read_text(path)
                if old is not None and new is not None:
                    patch = list(difflib.unified_diff(old, new, lineterm="", n=2))[2:]
                    change.patch = patch
                    change.added_lines = sum(1 for line in patch if line.startswith("+"))
                    change.removed_lines = sum(1 for line in patch if line.startswith("-"))
                    text_diffs += 1
            changes.append(change)
        changes.sort(key=lambda c: c.path)
        return DiffResult(changes, len(files_a), len(files_b))
    finally:
        a.close()
        if b is not None:
            b.close()
