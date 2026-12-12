"""Transfert d'une branche de VM entre deux nœuds (push / pull), comme Git : seuls les commits
absents de la destination sont envoyés, chacun avec son disque figé (une couche qcow2).

Les nœuds peuvent être locaux (`LocalNode`) ou distants (`AgentNode`) : le Server orchestre le transfert
en relayant les couches à travers le tunnel WireGuard, sans que les Agents aient à se parler.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from .errors import OperationRefusedError


def clone(src, dst, vm: str, author: str, tmp_dir: Path | None = None) -> dict:
    """Copie complète d'une VM versionnée vers un nœud où elle n'existe pas : toutes ses branches et ses tags.

    La branche courante de la source part en premier : c'est elle que la VM utilise à l'arrivée.
    """
    if vm in {v["name"] for v in dst.list_vms()}:
        raise OperationRefusedError(f"une VM « {vm} » existe déjà sur {dst.name} : utilisez push ou pull")
    start = time.monotonic()
    detail = src.vm_detail(vm)
    branches = list(detail["branches"])
    if not branches:
        raise OperationRefusedError(f"la VM « {vm} » n'a aucune branche à cloner")
    first = detail["branch"] if detail["branch"] in branches else ("main" if "main" in branches else branches[0])
    order = [first] + sorted(b for b in branches if b != first)
    sent, sent_bytes = 0, 0
    for branch in order:
        r = transfer(src, dst, vm, branch, author, tmp_dir=tmp_dir)
        sent += r["layers_sent"]
        sent_bytes += r["bytes_sent"]
    for tag, commit in sorted(detail["tags"].items()):
        dst.create_tag(vm, tag, commit, author)
    return {
        "vm": vm,
        "from": src.name,
        "to": dst.name,
        "branch": first,
        "branches": order,
        "tags": sorted(detail["tags"]),
        "layers_sent": sent,
        "bytes_sent": sent_bytes,
        "duration_ms": round((time.monotonic() - start) * 1000),
        "destination": next((v for v in dst.list_vms() if v["name"] == vm), None),
    }


def transfer(src, dst, vm: str, ref: str, author: str, force: bool = False, tmp_dir: Path | None = None) -> dict:
    start = time.monotonic()
    manifest = src.sync_manifest(vm, ref)
    branch = manifest["branch"]
    if not branch:
        raise OperationRefusedError("on envoie une branche, pas un commit isolé : indiquez un nom de branche")
    ids = [c["id"] for c in manifest["commits"]]
    present = set(dst.sync_have(vm, ids))
    sent, sent_bytes = 0, 0
    for commit in manifest["commits"]:  # racine d'abord : le parent arrive toujours avant l'enfant
        if commit["id"] in present:
            continue
        with tempfile.TemporaryDirectory(dir=tmp_dir, prefix="vmhub-transfert-") as d:
            layer = Path(d) / "couche.qcow2"
            src.download_object(vm, commit["id"], layer)
            dst.upload_commit(vm, commit, layer, author)
        sent += 1
        sent_bytes += commit["size"]
    result = dst.sync_finish(vm, branch, manifest["tip"], author, force=force, definition=manifest["definition"])
    return {
        "vm": vm,
        "branch": branch,
        "tip": manifest["tip"],
        "from": src.name,
        "to": dst.name,
        "layers_total": len(ids),
        "layers_sent": sent,
        "bytes_sent": sent_bytes,
        "duration_ms": round((time.monotonic() - start) * 1000),
        "destination": result,
    }
