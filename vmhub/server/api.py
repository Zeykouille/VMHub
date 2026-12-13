"""API JSON du Server : nœuds, VM versionnées, historique, commit, checkout, branches, tags ; enrôlement des Agents.

Toutes les routes `/api/...` (sauf l'enrôlement) exigent une session complète (mot de passe + MFA).
Les rôles sont vérifiés ici, côté Server : chaque refus est journalisé dans l'audit du Server.
Les opérations sur une VM sont exécutées par son nœud (local, ou Agent distant en TLS mutuel) et
journalisées dans l'audit de la VM avec le nom de l'utilisateur.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import WebSocketException

from ..audit import AuditLog
from ..console import (
    CLOSE_FORBIDDEN,
    CLOSE_NOT_FOUND,
    CLOSE_REFUSED,
    CLOSE_UNAUTHENTICATED,
    CLOSE_UNAVAILABLE,
    close_reason,
    first_done,
)
from ..errors import InvalidRefNameError, OperationRefusedError, RefNotFoundError, VMHubError, http_status
from ..passwords import hash_password
from ..pki import CertificateAuthority, fingerprint
from ..transfer import clone, transfer
from . import security as sec
from .db import Database
from .monitor import Monitor

ROLE_LEVEL = {"lecteur": 0, "dev": 1, "admin": 2}
ROLE_NAME = {"lecteur": "Lecteur", "dev": "Développeur", "admin": "Admin"}
NODE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
ADDRESS = re.compile(r"^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+):[0-9]{2,5}$")
ENROLL_TTL = 30 * 60


class CommitIn(BaseModel):
    message: str
    live: bool = False


class CheckoutIn(BaseModel):
    rev: str
    force: bool = False


class RefIn(BaseModel):
    name: str
    start: str = "HEAD"


class PushIn(BaseModel):
    destination: str
    branch: str
    force: bool = False


class CloneIn(BaseModel):
    destination: str


class ForkIn(BaseModel):
    name: str
    rev: str = "HEAD"


class StopIn(BaseModel):
    force: bool = False


class NetworkIn(BaseModel):
    name: str
    mode: str = "nat"
    cidr: str


class PoolIn(BaseModel):
    name: str


class CreateVmIn(BaseModel):
    name: str
    template: str
    vcpus: int = 1
    memory_mb: int = 1024
    disk_gb: int = 10
    network: str = "default"
    ssh_key: str | None = None
    password: str | None = None  # obligatoire (vérifié à la création) ; haché ici, seul le haché part vers le nœud
    start: bool = False


class PasswordIn(BaseModel):
    password: str
    user: str | None = None


class EnrollIn(BaseModel):
    token: str
    name: str
    address: str
    csr: str


VM_PATH = re.compile(r"^/api/nodes/([^/]+)/vms(?:/([^/]+))?(?:/(.*))?$")
HEARTBEAT = 15.0  # secondes : garde la connexion ouverte à travers les proxys


class EventBus:
    """Diffuse les changements de VM aux navigateurs abonnés (graphe des branches en direct, #21).

    Les routes de l'API tournent dans des threads : la publication passe par la boucle de chaque abonné.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()

    def subscribe(self) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue]:
        sub = (asyncio.get_running_loop(), asyncio.Queue(maxsize=100))
        with self._lock:
            self._subscribers.add(sub)
        return sub

    def unsubscribe(self, sub) -> None:
        with self._lock:
            self._subscribers.discard(sub)

    def publish(self, event: dict) -> None:
        with self._lock:
            subs = list(self._subscribers)
        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(_offer, queue, event)
            except RuntimeError:  # boucle fermée : l'abonné est parti
                self.unsubscribe((loop, queue))

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._subscribers)


def _offer(queue: asyncio.Queue, event: dict) -> None:
    if queue.full():  # navigateur trop lent : on oublie le plus ancien, il rechargera de toute façon
        queue.get_nowait()
    queue.put_nowait(event)


def vm_event(method: str, path: str, status: int, user: str | None) -> dict | None:
    """L'événement à diffuser après une requête de l'API, ou None si elle n'a rien changé."""
    if method not in ("POST", "DELETE") or status >= 400:
        return None
    m = VM_PATH.match(path)
    if not m:
        return None
    node, vm, rest = m.groups()
    action = rest or ("delete" if method == "DELETE" else "create")
    if action == "console":
        return None
    return {"node": node, "vm": vm, "action": action, "user": user}


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def install_api(
    app: FastAPI,
    nodes: Callable[[], dict],
    db: Database,
    ca: CertificateAuthority,
    audit: AuditLog,
    current: Callable,
    client_ip: Callable,
    tmp_dir: Path | None = None,
    public_url: str | None = None,
) -> None:
    def auth(request: Request, minimum: str, action: str, vm: str | None = None, node: str | None = None):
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
                node=node,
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
            return _error(http_status(exc), exc.code, exc.message)

    def node_of(name: str):
        found = nodes().get(name)
        if found is None:
            raise RefNotFoundError(f"nœud inconnu : « {name} »")
        return found

    # ------------------------------------------------------------------ événements en direct (#21)

    bus = EventBus()
    app.state.events = bus

    @app.middleware("http")
    async def publish_changes(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/nodes/") and request.method in ("POST", "DELETE"):
            s = current(request)
            event = vm_event(request.method, request.url.path, response.status_code, s and s["username"])
            if event:
                bus.publish(event)
        return response

    @app.get("/api/events")
    async def events(request: Request):
        """Flux SSE : un message par changement fait à travers le Server (commit, checkout, push…)."""
        _, err = await asyncio.to_thread(auth, request, "lecteur", "api.events")
        if err:
            return err
        sub = bus.subscribe()

        async def stream():
            try:
                yield "retry: 3000\n\n"
                while not await request.is_disconnected():
                    try:
                        event = await asyncio.wait_for(sub[1].get(), timeout=HEARTBEAT)
                    except TimeoutError:
                        yield ": rien de nouveau\n\n"
                        continue
                    yield f"event: vm\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
            finally:
                bus.unsubscribe(sub)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        )

    # ------------------------------------------------------------------ lecture

    @app.get("/api/me")
    def me(request: Request):
        s, err = auth(request, "lecteur", "api.me")
        return err or {"user": s["username"], "role": s["role"]}

    @app.get("/api/vms")
    def list_vms(request: Request):
        """Toutes les VM de tous les nœuds. Un nœud injoignable est signalé sans bloquer les autres."""
        _, err = auth(request, "lecteur", "api.vms")
        if err:
            return err
        out_nodes, out_vms = [], []
        for name, node in nodes().items():
            try:
                vms = node.list_vms()
                out_nodes.append({"name": name, "kind": node.kind, "status": "en ligne", "vms": len(vms)})
                out_vms.extend(vms)
            except VMHubError as exc:
                out_nodes.append({"name": name, "kind": node.kind, "status": "injoignable", "error": exc.message})
        return {"nodes": out_nodes, "vms": out_vms}

    base = "/api/nodes/{node}/vms/{vm}"

    @app.get(base)
    def vm_detail(request: Request, node: str, vm: str):
        _, err = auth(request, "lecteur", "api.vm", vm, node)
        return err or run(lambda: node_of(node).vm_detail(vm))

    @app.get(base + "/commits/{commit_id}/layers")
    def layers(request: Request, node: str, vm: str, commit_id: str):
        _, err = auth(request, "lecteur", "api.layers", vm, node)
        return err or run(lambda: node_of(node).layers(vm, commit_id))

    @app.get(base + "/diff")
    def vm_diff(request: Request, node: str, vm: str, rev_from: str = "HEAD", rev_to: str | None = None):
        """Fichiers ajoutés / modifiés / supprimés dans la VM entre deux commits (libguestfs, sur le nœud)."""
        _, err = auth(request, "lecteur", "api.diff", vm, node)
        return err or run(lambda: node_of(node).diff(vm, rev_from, rev_to))

    @app.get(base + "/audit")
    def vm_audit(request: Request, node: str, vm: str):
        _, err = auth(request, "lecteur", "api.audit", vm, node)
        return err or run(lambda: node_of(node).audit(vm))

    # ------------------------------------------------------------------ écriture

    @app.post(base + "/start")
    def start(request: Request, node: str, vm: str):
        s, err = auth(request, "dev", "start", vm, node)
        return err or run(lambda: node_of(node).start(vm, s["username"]))

    @app.post(base + "/stop")
    def stop(request: Request, node: str, vm: str, body: StopIn):
        s, err = auth(request, "dev", "stop --force" if body.force else "stop", vm, node)
        return err or run(lambda: node_of(node).stop(vm, s["username"], force=body.force))

    @app.post(base + "/commit")
    def commit(request: Request, node: str, vm: str, body: CommitIn):
        s, err = auth(request, "dev", "commit", vm, node)
        return err or run(lambda: node_of(node).commit(vm, body.message, s["username"], live=body.live))

    @app.post(base + "/checkout")
    def checkout(request: Request, node: str, vm: str, body: CheckoutIn):
        s, err = auth(
            request, "admin" if body.force else "dev", "checkout --force" if body.force else "checkout", vm, node
        )
        return err or run(lambda: node_of(node).checkout(vm, body.rev, s["username"], force=body.force))

    @app.post(base + "/branches")
    def create_branch(request: Request, node: str, vm: str, body: RefIn):
        s, err = auth(request, "dev", "branch.create", vm, node)
        return err or run(lambda: node_of(node).create_branch(vm, body.name, body.start, s["username"]))

    @app.delete(base + "/branches/{name:path}")
    def delete_branch(request: Request, node: str, vm: str, name: str):
        s, err = auth(request, "admin", "branch.delete", vm, node)
        return err or run(lambda: node_of(node).delete_branch(vm, name, s["username"]))

    @app.post(base + "/tags")
    def create_tag(request: Request, node: str, vm: str, body: RefIn):
        s, err = auth(request, "dev", "tag.create", vm, node)
        return err or run(lambda: node_of(node).create_tag(vm, body.name, body.start, s["username"]))

    # ------------------------------------------------------------------ progression des push / clone
    # Un transfert en cours par VM source : l'interface interroge GET …/transfer pendant que POST …/push
    # (ou …/clone) relaie les couches. L'état est en mémoire : il disparaît à la fin du transfert.
    transfers: dict[tuple[str, str], dict] = {}

    def tracked(kind: str, node: str, vm: str, destination: str, fn: Callable):
        key = (node, vm)
        if key in transfers:
            raise OperationRefusedError(f"un transfert de « {vm} » est déjà en cours")
        state = {"kind": kind, "destination": destination, "started": time.time(), "phase": "préparation"}
        transfers[key] = state
        try:
            return fn(state)
        finally:
            transfers.pop(key, None)

    @app.get(base + "/transfer")
    def transfer_progress(request: Request, node: str, vm: str):
        _, err = auth(request, "lecteur", "api.transfer", vm, node)
        if err:
            return err
        state = transfers.get((node, vm))
        if state is None:
            return {"active": False}
        out = {k: v for k, v in state.items() if k != "layer_file"}
        done = state.get("bytes_done", 0)
        layer_file = state.get("layer_file")
        if layer_file:  # octets de la couche en cours déjà arrivés sur le Server
            try:
                got = Path(layer_file).stat().st_size
            except OSError:
                got = 0
            out["layer_received"] = got
        out["elapsed_s"] = round(time.time() - state["started"], 1)
        out["active"] = True
        out["bytes_done"] = done
        return out

    @app.post(base + "/push")
    def push(request: Request, node: str, vm: str, body: PushIn):
        """Envoie une branche de la VM vers un autre nœud : seules les couches manquantes voyagent."""
        s, err = auth(request, "admin" if body.force else "dev", "push --force" if body.force else "push", vm, node)
        if err:
            return err

        def do():
            if body.destination == node:
                raise OperationRefusedError("choisissez un autre nœud comme destination")
            if tmp_dir:
                tmp_dir.mkdir(parents=True, exist_ok=True)
            result = tracked(
                "push",
                node,
                vm,
                body.destination,
                lambda state: transfer(
                    node_of(node),
                    node_of(body.destination),
                    vm,
                    body.branch,
                    s["username"],
                    force=body.force,
                    tmp_dir=tmp_dir,
                    progress=state,
                ),
            )
            audit.write(
                "push",
                "ok",
                user=s["username"],
                ip=client_ip(request),
                node=node,
                vm=vm,
                destination=body.destination,
                branch=body.branch,
                layers_sent=result["layers_sent"],
                bytes_sent=result["bytes_sent"],
            )
            return result

        return run(do)

    @app.post(base + "/clone")
    def clone_vm(request: Request, node: str, vm: str, body: CloneIn):
        """Copie la VM entière (toutes ses branches et ses tags) sur un nœud où elle n'existe pas."""
        s, err = auth(request, "dev", "clone", vm, node)
        if err:
            return err

        def do():
            if body.destination == node:
                raise OperationRefusedError("choisissez un autre nœud comme destination (ou faites un fork)")
            if tmp_dir:
                tmp_dir.mkdir(parents=True, exist_ok=True)
            result = tracked(
                "clone",
                node,
                vm,
                body.destination,
                lambda state: clone(
                    node_of(node), node_of(body.destination), vm, s["username"], tmp_dir=tmp_dir, progress=state
                ),
            )
            audit.write(
                "clone",
                "ok",
                user=s["username"],
                ip=client_ip(request),
                node=node,
                vm=vm,
                destination=body.destination,
                branches=len(result["branches"]),
                layers_sent=result["layers_sent"],
                bytes_sent=result["bytes_sent"],
            )
            return result

        return run(do)

    @app.post(base + "/fork")
    def fork(request: Request, node: str, vm: str, body: ForkIn):
        s, err = auth(request, "dev", "fork", vm, node)
        return err or run(lambda: node_of(node).fork(vm, body.name, body.rev, s["username"]))

    @app.post(base + "/simulate-write")
    def simulate_write(request: Request, node: str, vm: str):
        s, err = auth(request, "dev", "simulation.ecriture", vm, node)
        return err or run(lambda: node_of(node).simulate_write(vm, s["username"]))

    # ------------------------------------------------------------------ stockage et réseaux

    def gather(method: str, key: str) -> dict:
        """Ressources de tous les nœuds ; un nœud injoignable est signalé sans bloquer les autres."""
        items, errors = [], []
        for name, node in nodes().items():
            try:
                items.extend(getattr(node, method)())
            except VMHubError as exc:
                errors.append({"node": name, "error": exc.message})
        return {key: items, "errors": errors}

    def admin_action(request: Request, action: str, node: str, target: str, fn: Callable, **details):
        """Action d'admin sur un nœud, journalisée dans l'audit du Server (réussite comme échec)."""
        s, err = auth(request, "admin", action, node=node)
        if err:
            return err
        ip = client_ip(request)
        try:
            result = fn(node_of(node))
        except VMHubError as exc:
            audit.write(action, "erreur", user=s["username"], ip=ip, node=node, target=target, error=exc.message)
            return _error(http_status(exc), exc.code, exc.message)
        audit.write(action, "ok", user=s["username"], ip=ip, node=node, target=target, **details)
        return result

    # ------------------------------------------------------------------ console (noVNC)

    @app.websocket(base + "/console")
    async def console(ws: WebSocket, node: str, vm: str):
        """Écran de la VM : flux VNC relayé jusqu'à l'Agent du nœud, en TLS mutuel (rôle Développeur)."""
        wanted = ws.scope.get("subprotocols") or []
        await ws.accept(subprotocol="binary" if "binary" in wanted else None)
        ip = client_ip(ws)
        origin = ws.headers.get("origin") or ""
        if public_url and origin.rstrip("/") != public_url.rstrip("/"):
            audit.write("console", "refusé", ip=ip, node=node, vm=vm, reason="origine refusée", origin=origin or None)
            await ws.close(code=CLOSE_FORBIDDEN, reason="origine refusée")
            return
        s = current(ws)
        if s is None or s["stage"] != "full":
            await ws.close(code=CLOSE_UNAUTHENTICATED, reason="connexion requise")
            return
        if ROLE_LEVEL[s["role"]] < ROLE_LEVEL["dev"]:
            reason = f"rôle {s['role']} insuffisant (minimum : dev)"
            audit.write("console", "refusé", user=s["username"], ip=ip, node=node, vm=vm, reason=reason)
            message = f"Le rôle {ROLE_NAME[s['role']]} ne permet pas la console."
            await ws.close(code=CLOSE_FORBIDDEN, reason=close_reason(message))
            return
        target = nodes().get(node)
        if target is None:
            await ws.close(code=CLOSE_NOT_FOUND, reason=close_reason(f"nœud inconnu : {node}"))
            return
        if not hasattr(target, "console_url"):
            await ws.close(code=CLOSE_REFUSED, reason="console disponible uniquement sur les nœuds KVM")
            return
        audit.write("console", "ok", user=s["username"], ip=ip, node=node, vm=vm)
        try:
            async with ws_connect(
                target.console_url(vm), ssl=target.ssl_context, max_size=None, open_timeout=5, compression=None
            ) as up:

                async def to_agent() -> None:
                    try:
                        while True:
                            await up.send(await ws.receive_bytes())
                    except (WebSocketDisconnect, RuntimeError, WebSocketException):
                        pass

                async def to_browser() -> None:
                    try:
                        async for message in up:
                            await ws.send_bytes(message if isinstance(message, bytes) else message.encode())
                    except (WebSocketDisconnect, RuntimeError, WebSocketException):
                        pass

                await first_done(asyncio.create_task(to_agent()), asyncio.create_task(to_browser()))
                code, reason = up.close_code, up.close_reason
        except (OSError, TimeoutError, WebSocketException):
            code, reason = CLOSE_UNAVAILABLE, f"le nœud {node} est injoignable"
        try:
            if code and code >= 4000:
                await ws.close(code=code, reason=close_reason(reason or ""))
            else:
                await ws.close()
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ supervision

    monitor = Monitor(audit)

    @app.get("/api/stats")
    def stats(request: Request):
        """Mesures en direct de tous les nœuds et de leurs VM, avec un historique court (graphiques)."""
        _, err = auth(request, "lecteur", "api.stats")
        if err:
            return err
        return {
            "nodes": monitor.sample(nodes()),
            "interval": monitor.interval,
            "disk_threshold": monitor.disk_threshold,
        }

    # ------------------------------------------------------------------ modèles, création et suppression de VM

    @app.get("/api/templates")
    def list_templates(request: Request):
        _, err = auth(request, "lecteur", "api.templates")
        return err or gather("list_templates", "templates")

    @app.post("/api/nodes/{node}/vms")
    def create_vm(request: Request, node: str, body: CreateVmIn):
        """Crée une VM depuis un modèle, versionnée dès sa création (vmgit init)."""
        options = body.model_dump(exclude={"name", "template", "password"})

        def do(n):
            # obligatoire : les images cloud n'ont pas de mot de passe, sans lui pas de connexion par la console
            if not body.password:
                raise InvalidRefNameError("mot de passe du compte de la VM obligatoire (connexion par la console)")
            password_hash = hash_password(body.password)
            return n.create_vm(body.name, body.template, s_user(request), password_hash=password_hash, **options)

        return admin_action(
            request,
            "vm.creation",
            node,
            body.name,
            do,
            template=body.template,
            vcpus=body.vcpus,
            memory_mb=body.memory_mb,
            disk_gb=body.disk_gb,
            network=body.network,
            password=bool(body.password) or None,
        )

    @app.post(base + "/password")
    def set_password(request: Request, node: str, vm: str, body: PasswordIn):
        """Mot de passe d'un compte de la VM, pour se connecter par la console (VM arrêtée)."""
        s, err = auth(request, "dev", "vm.mot-de-passe", vm, node)
        if err:
            return err
        ip = client_ip(request)
        try:
            result = node_of(node).set_password(vm, hash_password(body.password), s["username"], user=body.user)
        except VMHubError as exc:
            audit.write("vm.mot-de-passe", "erreur", user=s["username"], ip=ip, node=node, vm=vm, error=exc.message)
            return _error(http_status(exc), exc.code, exc.message)
        audit.write("vm.mot-de-passe", "ok", user=s["username"], ip=ip, node=node, vm=vm, account=result.get("account"))
        return result

    @app.delete(base)
    def delete_vm(request: Request, node: str, vm: str, force: bool = False):
        """Supprime la VM et tous ses disques (admin) ; refusé si elle tourne, sauf avec force."""
        return admin_action(
            request,
            "vm.suppression --force" if force else "vm.suppression",
            node,
            vm,
            lambda n: n.delete_vm(vm, s_user(request), force=force),
        )

    def s_user(request: Request) -> str:
        s = current(request)
        return s["username"] if s else "inconnu"

    @app.get("/api/networks")
    def list_networks(request: Request):
        _, err = auth(request, "lecteur", "api.networks")
        return err or gather("list_networks", "networks")

    @app.post("/api/nodes/{node}/networks")
    def create_network(request: Request, node: str, body: NetworkIn):
        return admin_action(
            request,
            "reseau.creation",
            node,
            body.name,
            lambda n: n.create_network(body.name, body.mode, body.cidr),
            mode=body.mode,
            cidr=body.cidr,
        )

    @app.post("/api/nodes/{node}/networks/{name}/start")
    def start_network(request: Request, node: str, name: str):
        return admin_action(request, "reseau.demarrage", node, name, lambda n: n.set_network_active(name, True))

    @app.post("/api/nodes/{node}/networks/{name}/stop")
    def stop_network(request: Request, node: str, name: str):
        return admin_action(request, "reseau.arret", node, name, lambda n: n.set_network_active(name, False))

    @app.delete("/api/nodes/{node}/networks/{name}")
    def delete_network(request: Request, node: str, name: str):
        return admin_action(request, "reseau.suppression", node, name, lambda n: n.delete_network(name))

    @app.get("/api/storage")
    def list_pools(request: Request):
        _, err = auth(request, "lecteur", "api.storage")
        return err or gather("list_pools", "pools")

    @app.post("/api/nodes/{node}/pools")
    def create_pool(request: Request, node: str, body: PoolIn):
        return admin_action(request, "pool.creation", node, body.name, lambda n: n.create_pool(body.name))

    @app.get("/api/nodes/{node}/pools/{pool}/volumes")
    def list_volumes(request: Request, node: str, pool: str):
        _, err = auth(request, "lecteur", "api.volumes", node=node)
        return err or run(lambda: {"node": node, "pool": pool, "volumes": node_of(node).list_volumes(pool)})

    # ------------------------------------------------------------------ enrôlement des Agents

    @app.post("/api/agents/enroll")
    def enroll(request: Request, body: EnrollIn):
        """Sans session : protégé par un jeton à usage unique créé par un admin (vmhub-server enroll-token)."""
        ip = client_ip(request)
        if db.failures(f"enroll:{ip}", 15 * 60) >= 10:
            audit.write("agent.enrolement", "bloqué", ip=ip, node=body.name, reason="trop_de_tentatives")
            return _error(429, "too_many_attempts", "Trop de tentatives. Réessayez dans 15 minutes.")
        expected = db.consume_enrollment_token(sec.token_hash(body.token))
        if expected is None or expected != body.name:
            db.add_failure(f"enroll:{ip}")
            audit.write("agent.enrolement", "refusé", ip=ip, node=body.name, reason="jeton_invalide")
            return _error(
                403, "invalid_token", "Jeton d'enrôlement invalide, expiré, déjà utilisé ou prévu pour un autre nœud."
            )
        if not NODE_NAME.match(body.name) or not ADDRESS.match(body.address):
            return _error(400, "invalid", "Nom de nœud ou adresse invalide.")
        host = body.address.rsplit(":", 1)[0].strip("[]")
        try:
            cert = ca.sign_agent(body.csr.encode(), body.name, host)
        except ValueError as exc:
            audit.write("agent.enrolement", "refusé", ip=ip, node=body.name, reason="csr_invalide")
            return _error(400, "invalid_csr", str(exc))
        db.register_node(body.name, body.address, fingerprint(cert))
        audit.write("agent.enrolement", "ok", ip=ip, node=body.name, address=body.address)
        return {"certificate": cert.decode(), "ca": ca.ca_pem().decode()}
