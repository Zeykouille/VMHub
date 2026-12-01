"""API interne de VMHub Agent, appelée uniquement par le Server en TLS mutuel.

Les droits des utilisateurs sont vérifiés par le Server (rôles) ; l'Agent fait confiance au Server
authentifié par son certificat client, et reçoit le nom de l'utilisateur pour le journal d'audit.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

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

    @app.get(f"{p}/vms/{{vm}}")
    def detail(vm: str):
        return run(lambda: node.vm_detail(vm))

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

    @app.post(f"{p}/vms/{{vm}}/simulate-write")
    def simulate_write(vm: str, body: AuthorIn):
        return run(lambda: node.simulate_write(vm, body.author))

    return app
