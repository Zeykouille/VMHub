"""API JSON des versions : historique, branches, tags, commit et checkout, avec contrôle des rôles.

Toutes les routes exigent une session complète (mot de passe + MFA). Chaque refus de droits est
journalisé dans l'audit du Server ; chaque opération sur une VM l'est aussi dans l'audit de la VM.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .. import disks
from ..audit import AuditLog
from ..errors import (
    AmbiguousRefError,
    InvalidRefNameError,
    NotARepositoryError,
    OperationRefusedError,
    RefExistsError,
    RefNotFoundError,
    VMHubError,
)
from ..hypervisor import SimulatedHypervisor
from .nodes import LocalNode

ROLE_LEVEL = {"lecteur": 0, "dev": 1, "admin": 2}
ROLE_NAME = {"lecteur": "Lecteur", "dev": "Développeur", "admin": "Admin"}


class CommitIn(BaseModel):
    message: str


class CheckoutIn(BaseModel):
    rev: str
    force: bool = False


class RefIn(BaseModel):
    name: str
    start: str = "HEAD"


def _status_for(exc: VMHubError) -> int:
    if isinstance(exc, RefNotFoundError | NotARepositoryError):
        return 404
    if isinstance(exc, OperationRefusedError | RefExistsError):
        return 409
    if isinstance(exc, InvalidRefNameError | AmbiguousRefError):
        return 400
    return 500


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def install_api(app: FastAPI, node: LocalNode, audit: AuditLog, current: Callable, client_ip: Callable) -> None:
    def auth(request: Request, minimum: str, action: str, vm: str | None = None):
        """Renvoie (session, None) ou (None, réponse d'erreur)."""
        s = current(request)
        if s is None or s["stage"] != "full":
            return None, _error(401, "unauthenticated", "Connexion requise.")
        if ROLE_LEVEL[s["role"]] < ROLE_LEVEL[minimum]:
            audit.write(
                action,
                "refusé",
                user=s["username"],
                ip=client_ip(request),
                vm=vm,
                reason=f"rôle {s['role']} insuffisant (minimum : {minimum})",
            )
            return None, _error(
                403,
                "forbidden",
                f"Le rôle {ROLE_NAME[s['role']]} ne permet pas cette action ({ROLE_NAME[minimum]} requis).",
            )
        return s, None

    def run(fn: Callable):
        try:
            return fn()
        except VMHubError as exc:
            return _error(_status_for(exc), exc.code, exc.message)

    def summary(name: str) -> dict:
        vmv = node.vm(name)
        st = vmv.status()
        return {
            "name": name,
            "node": node.name,
            "hypervisor": vmv.repo.hypervisor_kind,
            "running": st.running,
            "branch": st.branch,
            "head": st.head,
            "dirty": st.dirty,
        }

    @app.get("/api/me")
    def me(request: Request):
        s, err = auth(request, "lecteur", "api.me")
        return err or {"user": s["username"], "role": s["role"]}

    @app.get("/api/vms")
    def list_vms(request: Request):
        _, err = auth(request, "lecteur", "api.vms")
        return err or run(lambda: {"node": node.name, "vms": [summary(n) for n in node.vm_names()]})

    @app.get("/api/vms/{vm}")
    def vm_detail(request: Request, vm: str):
        _, err = auth(request, "lecteur", "api.vm", vm)
        if err:
            return err

        def build():
            vmv = node.vm(vm)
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
                **summary(vm),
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

        return run(build)

    @app.get("/api/vms/{vm}/commits/{commit_id}/layers")
    def layers(request: Request, vm: str, commit_id: str):
        _, err = auth(request, "lecteur", "api.layers", vm)
        if err:
            return err

        def build():
            vmv = node.vm(vm)
            cid = vmv.repo.resolve(commit_id)
            out, cur = [], cid
            while cur:
                c = vmv.repo.read_commit(cur)
                path = vmv.object_path(cur)
                size = disks.info(path).actual_size if path.exists() else None
                out.append({"id": c.id, "message": c.message, "size": size})
                cur = c.parents[0] if c.parents else None
            return {"commit": cid, "layers": out}

        return run(build)

    @app.get("/api/vms/{vm}/audit")
    def vm_audit(request: Request, vm: str):
        _, err = auth(request, "lecteur", "api.audit", vm)
        return err or run(lambda: {"entries": node.vm(vm).audit.tail(50)})

    @app.post("/api/vms/{vm}/commit")
    def commit(request: Request, vm: str, body: CommitIn):
        s, err = auth(request, "dev", "commit", vm)
        if err:
            return err

        def do():
            c = node.vm(vm).commit(body.message, s["username"])
            return {"commit": c.id, "message": c.message}

        return run(do)

    @app.post("/api/vms/{vm}/checkout")
    def checkout(request: Request, vm: str, body: CheckoutIn):
        s, err = auth(request, "admin" if body.force else "dev", "checkout --force" if body.force else "checkout", vm)
        if err:
            return err

        def do():
            seconds = node.vm(vm).checkout(body.rev, s["username"], force=body.force)
            return {**summary(vm), "duration_ms": round(seconds * 1000)}

        return run(do)

    @app.post("/api/vms/{vm}/branches")
    def create_branch(request: Request, vm: str, body: RefIn):
        s, err = auth(request, "dev", "branch.create", vm)
        if err:
            return err
        return run(
            lambda: {"branch": body.name, "commit": node.vm(vm).create_branch(body.name, s["username"], body.start)}
        )

    @app.delete("/api/vms/{vm}/branches/{name:path}")
    def delete_branch(request: Request, vm: str, name: str):
        s, err = auth(request, "admin", "branch.delete", vm)
        if err:
            return err

        def do():
            node.vm(vm).delete_branch(name, s["username"])
            return {"deleted": name}

        return run(do)

    @app.post("/api/vms/{vm}/tags")
    def create_tag(request: Request, vm: str, body: RefIn):
        s, err = auth(request, "dev", "tag.create", vm)
        if err:
            return err

        def do():
            vmv = node.vm(vm)
            cid = vmv.repo.create_tag(body.name, body.start)
            vmv.audit.write("tag.create", "ok", user=s["username"], vm=vm, tag=body.name, commit=cid[:8])
            return {"tag": body.name, "commit": cid}

        return run(do)

    @app.post("/api/vms/{vm}/simulate-write")
    def simulate_write(request: Request, vm: str):
        """Hyperviseur simulé uniquement : écrit dans le disque comme le ferait la VM."""
        s, err = auth(request, "dev", "simulation.ecriture", vm)
        if err:
            return err

        def do():
            vmv = node.vm(vm)
            if not isinstance(vmv.hv, SimulatedHypervisor):
                raise OperationRefusedError("disponible uniquement avec l'hyperviseur simulé")
            disk = vmv.active_disk()
            offset = (abs(hash((disk.name, len(vmv.repo.all_commit_ids())))) % 60) * 1024 * 1024
            proc = subprocess.run(
                ["qemu-io", "-c", f"write -P 0x5a {offset} 1M", str(disk)], capture_output=True, text=True
            )
            if proc.returncode != 0:
                raise VMHubError("écriture simulée impossible (qemu-io)")
            vmv.audit.write("simulation.ecriture", "ok", user=s["username"], vm=vm, disk=disk.name)
            return summary(vm)

        return run(do)
