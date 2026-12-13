"""API interne de VMHub Agent, appelée uniquement par le Server en TLS mutuel.

Les droits des utilisateurs sont vérifiés par le Server (rôles) ; l'Agent fait confiance au Server
authentifié par son certificat client, et reçoit le nom de l'utilisateur pour le journal d'audit.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from ..console import CLOSE_NOT_FOUND, CLOSE_REFUSED, close_reason, relay_tcp
from ..errors import VMHubError, http_status
from ..nodes import LocalNode


class AuthorIn(BaseModel):
    author: str


class StopIn(AuthorIn):
    force: bool = False


class CommitIn(AuthorIn):
    message: str
    live: bool = False


class CheckoutIn(AuthorIn):
    rev: str
    force: bool = False


class RefIn(AuthorIn):
    name: str
    start: str = "HEAD"


class HaveIn(BaseModel):
    ids: list[str]


class FinishIn(AuthorIn):
    branch: str
    tip: str
    force: bool = False
    definition: str | None = None


class ForkIn(AuthorIn):
    name: str
    rev: str = "HEAD"


class NetworkIn(BaseModel):
    name: str
    mode: str = "nat"
    cidr: str


class PoolIn(BaseModel):
    name: str


class CreateVmIn(AuthorIn):
    name: str
    template: str
    vcpus: int = 1
    memory_mb: int = 1024
    disk_gb: int = 10
    network: str = "default"
    ssh_key: str | None = None
    password_hash: str | None = None
    start: bool = False


class PasswordIn(AuthorIn):
    password_hash: str
    user: str | None = None


def create_agent_app(node: LocalNode) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def run(fn: Callable):
        try:
            return fn()
        except VMHubError as exc:
            return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=http_status(exc))

    p = "/agent/v1"

    @app.get(f"{p}/health")
    def health():
        return {"node": node.name, "status": "ok", "vms": len(node.vm_names())}

    @app.get(f"{p}/vms")
    def vms():
        return run(lambda: {"vms": node.list_vms()})

    @app.post(f"{p}/vms")
    def create_vm(body: CreateVmIn):
        options = body.model_dump(exclude={"name", "template", "author"})
        return run(lambda: node.create_vm(body.name, body.template, body.author, **options))

    @app.websocket(f"{p}/vms/{{vm}}/console")
    async def console(ws: WebSocket, vm: str):
        """Flux VNC de la VM, pour le Server (TLS mutuel) : relayé vers 127.0.0.1 du nœud."""
        await ws.accept()
        try:
            port = node.console_port(vm)
        except VMHubError as exc:
            code = CLOSE_NOT_FOUND if http_status(exc) == 404 else CLOSE_REFUSED
            await ws.close(code=code, reason=close_reason(exc.message))
            return
        await relay_tcp(ws, "127.0.0.1", port)

    @app.get(f"{p}/stats")
    def stats():
        return run(node.stats)

    @app.get(f"{p}/templates")
    def templates():
        return run(lambda: {"templates": node.list_templates()})

    @app.get(f"{p}/vms/{{vm}}")
    def detail(vm: str):
        return run(lambda: node.vm_detail(vm))

    @app.delete(f"{p}/vms/{{vm}}")
    def delete_vm(vm: str, author: str, force: bool = False):
        return run(lambda: node.delete_vm(vm, author, force=force))

    @app.post(f"{p}/vms/{{vm}}/password")
    def set_password(vm: str, body: PasswordIn):
        return run(lambda: node.set_password(vm, body.password_hash, body.author, user=body.user))

    @app.get(f"{p}/vms/{{vm}}/commits/{{commit}}/layers")
    def layers(vm: str, commit: str):
        return run(lambda: node.layers(vm, commit))

    @app.get(f"{p}/vms/{{vm}}/diff")
    def diff(vm: str, rev_from: str = "HEAD", rev_to: str | None = None):
        return run(lambda: node.diff(vm, rev_from, rev_to))

    @app.get(f"{p}/vms/{{vm}}/audit")
    def audit(vm: str):
        return run(lambda: node.audit(vm))

    @app.post(f"{p}/vms/{{vm}}/start")
    def start(vm: str, body: AuthorIn):
        return run(lambda: node.start(vm, body.author))

    @app.post(f"{p}/vms/{{vm}}/stop")
    def stop(vm: str, body: StopIn):
        return run(lambda: node.stop(vm, body.author, force=body.force))

    @app.post(f"{p}/vms/{{vm}}/commit")
    def commit(vm: str, body: CommitIn):
        return run(lambda: node.commit(vm, body.message, body.author, live=body.live))

    @app.post(f"{p}/vms/{{vm}}/checkout")
    def checkout(vm: str, body: CheckoutIn):
        return run(lambda: node.checkout(vm, body.rev, body.author, force=body.force))

    @app.post(f"{p}/vms/{{vm}}/branches")
    def create_branch(vm: str, body: RefIn):
        return run(lambda: node.create_branch(vm, body.name, body.start, body.author))

    @app.delete(f"{p}/vms/{{vm}}/branches/{{branch:path}}")
    def delete_branch(vm: str, branch: str, author: str):
        return run(lambda: node.delete_branch(vm, branch, author))

    @app.post(f"{p}/vms/{{vm}}/tags")
    def create_tag(vm: str, body: RefIn):
        return run(lambda: node.create_tag(vm, body.name, body.start, body.author))

    # ---- échange de couches (push / pull orchestrés par le Server)

    @app.get(f"{p}/vms/{{vm}}/sync/manifest")
    def manifest(vm: str, ref: str):
        return run(lambda: node.sync_manifest(vm, ref))

    @app.post(f"{p}/vms/{{vm}}/sync/have")
    def have(vm: str, body: HaveIn):
        return run(lambda: {"ids": node.sync_have(vm, body.ids)})

    @app.get(f"{p}/vms/{{vm}}/sync/objects/{{commit}}")
    def get_object(vm: str, commit: str):
        return run(
            lambda: FileResponse(
                node.vm(vm).object_path(node.vm(vm).repo.resolve(commit)), media_type="application/octet-stream"
            )
        )

    @app.put(f"{p}/vms/{{vm}}/sync/objects/{{commit}}")
    async def put_object(vm: str, commit: str, request: Request):
        """Reçoit une couche en flux, dans un fichier temporaire du même disque que les dépôts."""
        try:
            meta = json.loads(base64.b64decode(request.headers.get("x-vmhub-commit", "")))
            author = request.headers.get("x-vmhub-author", "inconnu")
        except ValueError:
            return JSONResponse(
                {"error": {"code": "invalid", "message": "métadonnées du commit illisibles"}}, status_code=400
            )
        if meta.get("id") != commit:
            return JSONResponse({"error": {"code": "invalid", "message": "commit incohérent"}}, status_code=400)
        tmp_dir = node.repos_dir.parent / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=tmp_dir, prefix="couche-")
        try:
            with os.fdopen(fd, "wb") as fh:
                async for chunk in request.stream():
                    fh.write(chunk)
            return run(lambda: node.upload_commit(vm, meta, Path(tmp), author))
        finally:
            Path(tmp).unlink(missing_ok=True)

    @app.post(f"{p}/vms/{{vm}}/sync/finish")
    def finish(vm: str, body: FinishIn):
        return run(
            lambda: node.sync_finish(
                vm, body.branch, body.tip, body.author, force=body.force, definition=body.definition
            )
        )

    @app.post(f"{p}/vms/{{vm}}/fork")
    def fork(vm: str, body: ForkIn):
        return run(lambda: node.fork(vm, body.name, body.rev, body.author))

    @app.post(f"{p}/vms/{{vm}}/simulate-write")
    def simulate_write(vm: str, body: AuthorIn):
        return run(lambda: node.simulate_write(vm, body.author))

    # ---- stockage et réseaux

    @app.get(f"{p}/networks")
    def networks():
        return run(lambda: {"networks": node.list_networks()})

    @app.post(f"{p}/networks")
    def create_network(body: NetworkIn):
        return run(lambda: node.create_network(body.name, body.mode, body.cidr))

    @app.post(f"{p}/networks/{{name}}/start")
    def start_network(name: str):
        return run(lambda: node.set_network_active(name, True))

    @app.post(f"{p}/networks/{{name}}/stop")
    def stop_network(name: str):
        return run(lambda: node.set_network_active(name, False))

    @app.delete(f"{p}/networks/{{name}}")
    def delete_network(name: str):
        return run(lambda: node.delete_network(name))

    @app.get(f"{p}/pools")
    def pools():
        return run(lambda: {"pools": node.list_pools()})

    @app.post(f"{p}/pools")
    def create_pool(body: PoolIn):
        return run(lambda: node.create_pool(body.name))

    @app.get(f"{p}/pools/{{pool}}/volumes")
    def volumes(pool: str):
        return run(lambda: {"volumes": node.list_volumes(pool)})

    return app
