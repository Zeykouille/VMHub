"""API d'administration (rôle Admin uniquement) : comptes, sessions actives, journal d'audit, nœuds.

Garde-fous :
- un admin ne peut ni se désactiver, ni se retirer le rôle admin, ni réinitialiser son propre compte ;
- on ne peut jamais retirer le dernier admin actif ;
- les liens d'activation et les jetons d'enrôlement ne sont affichés qu'une fois ;
- chaque action (réussie ou refusée) est journalisée.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..audit import AuditLog
from ..errors import VMHubError
from . import security as sec
from .api import ENROLL_TTL, NODE_NAME
from .db import ROLES, Database

USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")
MAX_FAILURES_USER = 5
FAILURE_WINDOW = 15 * 60


class NewUserIn(BaseModel):
    username: str
    role: str = "dev"


class RoleIn(BaseModel):
    role: str


class TokenIn(BaseModel):
    node: str


def _error(status: int, message: str, code: str = "refused") -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def install_admin(
    app: FastAPI,
    db: Database,
    audit: AuditLog,
    current: Callable,
    client_ip: Callable,
    public_url: str,
    setup_ttl: int,
    nodes: Callable[[], dict],
) -> None:
    def admin(request: Request, action: str):
        s = current(request)
        if s is None or s["stage"] != "full":
            return None, _error(401, "Connexion requise.", "unauthenticated")
        if s["role"] != "admin":
            audit.write(action, "refusé", user=s["username"], ip=client_ip(request), reason="rôle admin requis")
            return None, _error(403, "Réservé aux administrateurs.", "forbidden")
        return s, None

    def log(s, request: Request, action: str, result: str = "ok", **fields):
        audit.write(action, result, user=s["username"], ip=client_ip(request), **fields)

    def refuse(s, request: Request, action: str, target: str, message: str, status: int = 409):
        log(s, request, action, "refusé", target=target, reason=message)
        return _error(status, message)

    def setup_link(user_id: int) -> str:
        token = sec.new_token()
        db.add_setup_token(user_id, sec.token_hash(token), setup_ttl)
        return f"{public_url.rstrip('/')}/setup/{token}"

    def get_user(name: str):
        return db.user_by_name(name.lower())

    def is_last_admin(user) -> bool:
        return user["role"] == "admin" and not user["disabled"] and db.count_active_admins() <= 1

    # ------------------------------------------------------------------ comptes

    @app.get("/api/admin/users")
    def users(request: Request):
        s, err = admin(request, "admin.comptes")
        if err:
            return err
        out = []
        for u in db.list_users():
            failures = db.failures(f"user:{u['username'].lower()}", FAILURE_WINDOW)
            if u["disabled"]:
                state = "désactivé"
            elif u["totp_enabled"]:
                state = "actif"
            elif u["password_hash"]:
                state = "MFA à configurer"
            else:
                state = "activation en attente"
            out.append(
                {
                    "username": u["username"],
                    "role": u["role"],
                    "state": state,
                    "mfa": bool(u["totp_enabled"]),
                    "recovery_codes_left": db.remaining_recovery_codes(u["id"]) if u["totp_enabled"] else None,
                    "created_at": u["created_at"],
                    "last_login_at": u["last_login_at"],
                    "last_login_ip": u["last_login_ip"],
                    "recent_failures": failures,
                    "blocked": failures >= MAX_FAILURES_USER,
                    "is_me": u["username"] == s["username"],
                }
            )
        return {"users": out}

    @app.post("/api/admin/users")
    def create_user(request: Request, body: NewUserIn):
        s, err = admin(request, "admin.compte.creation")
        if err:
            return err
        name = body.username.strip().lower()
        if not USERNAME.match(name):
            return refuse(
                s,
                request,
                "admin.compte.creation",
                name,
                "Nom invalide : 2 à 32 caractères (minuscules, chiffres, . _ -).",
                400,
            )
        if body.role not in ROLES:
            return refuse(s, request, "admin.compte.creation", name, "Rôle inconnu.", 400)
        if get_user(name):
            return refuse(s, request, "admin.compte.creation", name, f"Le compte « {name} » existe déjà.")
        uid = db.create_user(name, body.role)
        log(s, request, "admin.compte.creation", target=name, role=body.role)
        return {
            "username": name,
            "role": body.role,
            "setup_link": setup_link(uid),
            "expires_in_minutes": setup_ttl // 60,
        }

    @app.patch("/api/admin/users/{name}")
    def change_role(request: Request, name: str, body: RoleIn):
        s, err = admin(request, "admin.compte.role")
        if err:
            return err
        user = get_user(name)
        if user is None:
            return _error(404, "Compte inconnu.", "not_found")
        if body.role not in ROLES:
            return refuse(s, request, "admin.compte.role", name, "Rôle inconnu.", 400)
        if user["username"] == s["username"] and body.role != "admin":
            return refuse(s, request, "admin.compte.role", name, "Vous ne pouvez pas retirer votre propre rôle admin.")
        if body.role != "admin" and is_last_admin(user):
            return refuse(s, request, "admin.compte.role", name, "Impossible : c'est le dernier admin actif.")
        db.update_user(user["id"], role=body.role)
        db.delete_user_sessions(user["id"])  # les droits changent : nouvelle connexion obligatoire
        log(s, request, "admin.compte.role", target=user["username"], role=body.role, previous=user["role"])
        return {"username": user["username"], "role": body.role}

    @app.post("/api/admin/users/{name}/reset")
    def reset(request: Request, name: str):
        s, err = admin(request, "admin.compte.reinitialisation")
        if err:
            return err
        user = get_user(name)
        if user is None:
            return _error(404, "Compte inconnu.", "not_found")
        if user["username"] == s["username"]:
            return refuse(
                s,
                request,
                "admin.compte.reinitialisation",
                name,
                "Vous ne pouvez pas réinitialiser votre propre compte depuis l'interface.",
            )
        db.update_user(user["id"], password_hash=None, totp_secret=None, totp_enabled=0, totp_last_step=None)
        db.set_recovery_codes(user["id"], [])
        db.delete_user_sessions(user["id"])
        log(s, request, "admin.compte.reinitialisation", target=user["username"])
        return {
            "username": user["username"],
            "setup_link": setup_link(user["id"]),
            "expires_in_minutes": setup_ttl // 60,
        }

    @app.post("/api/admin/users/{name}/disable")
    def disable(request: Request, name: str):
        s, err = admin(request, "admin.compte.desactivation")
        if err:
            return err
        user = get_user(name)
        if user is None:
            return _error(404, "Compte inconnu.", "not_found")
        if user["username"] == s["username"]:
            return refuse(
                s, request, "admin.compte.desactivation", name, "Vous ne pouvez pas désactiver votre propre compte."
            )
        if is_last_admin(user):
            return refuse(s, request, "admin.compte.desactivation", name, "Impossible : c'est le dernier admin actif.")
        db.update_user(user["id"], disabled=1)
        db.delete_user_sessions(user["id"])
        log(s, request, "admin.compte.desactivation", target=user["username"])
        return {"username": user["username"], "disabled": True}

    @app.post("/api/admin/users/{name}/enable")
    def enable(request: Request, name: str):
        s, err = admin(request, "admin.compte.reactivation")
        if err:
            return err
        user = get_user(name)
        if user is None:
            return _error(404, "Compte inconnu.", "not_found")
        db.update_user(user["id"], disabled=0)
        log(s, request, "admin.compte.reactivation", target=user["username"])
        return {"username": user["username"], "disabled": False}

    @app.delete("/api/admin/users/{name}")
    def delete_user(request: Request, name: str):
        s, err = admin(request, "admin.compte.suppression")
        if err:
            return err
        user = get_user(name)
        if user is None:
            return _error(404, "Compte inconnu.", "not_found")
        if user["username"] == s["username"]:
            return refuse(
                s, request, "admin.compte.suppression", name, "Vous ne pouvez pas supprimer votre propre compte."
            )
        if is_last_admin(user):
            return refuse(s, request, "admin.compte.suppression", name, "Impossible : c'est le dernier admin actif.")
        db.delete_user(user["id"])  # ses sessions sont fermées par la même occasion
        db.clear_failures(f"user:{user['username'].lower()}")
        log(s, request, "admin.compte.suppression", target=user["username"], role=user["role"])
        return {"username": user["username"], "deleted": True}

    @app.post("/api/admin/users/{name}/unblock")
    def unblock(request: Request, name: str):
        s, err = admin(request, "admin.compte.deblocage")
        if err:
            return err
        user = get_user(name)
        if user is None:
            return _error(404, "Compte inconnu.", "not_found")
        db.clear_failures(f"user:{user['username'].lower()}")
        log(s, request, "admin.compte.deblocage", target=user["username"])
        return {"username": user["username"], "blocked": False}

    # ------------------------------------------------------------------ sessions

    @app.get("/api/admin/sessions")
    def sessions(request: Request):
        s, err = admin(request, "admin.sessions")
        if err:
            return err
        mine = s["token_hash"]
        return {
            "sessions": [
                {
                    "id": r["token_hash"][:16],
                    "username": r["username"],
                    "role": r["role"],
                    "stage": "connectée" if r["stage"] == "full" else "en attente du code MFA",
                    "ip": r["ip"],
                    "created_at": r["created_at"],
                    "expires_at": r["expires_at"],
                    "is_current": r["token_hash"] == mine,
                }
                for r in db.list_sessions()
            ]
        }

    @app.delete("/api/admin/sessions/{session_id}")
    def kill_session(request: Request, session_id: str):
        s, err = admin(request, "admin.session.fermeture")
        if err:
            return err
        if s["token_hash"].startswith(session_id) and len(session_id) >= 16:
            return refuse(
                s,
                request,
                "admin.session.fermeture",
                session_id,
                "C'est votre session en cours : utilisez « Se déconnecter ».",
            )
        row = db.delete_session_by_prefix(session_id)
        if row is None:
            return _error(404, "Session inconnue ou déjà terminée.", "not_found")
        log(s, request, "admin.session.fermeture", target=row["username"], session_ip=row["ip"])
        return {"closed": session_id}

    @app.delete("/api/admin/users/{name}/sessions")
    def kill_user_sessions(request: Request, name: str):
        s, err = admin(request, "admin.sessions.fermeture")
        if err:
            return err
        user = get_user(name)
        if user is None:
            return _error(404, "Compte inconnu.", "not_found")
        if user["username"] == s["username"]:
            return refuse(
                s, request, "admin.sessions.fermeture", name, "Utilisez « Se déconnecter » pour vos propres sessions."
            )
        db.delete_user_sessions(user["id"])
        log(s, request, "admin.sessions.fermeture", target=user["username"])
        return {"username": user["username"], "closed": True}

    # ------------------------------------------------------------------ journal d'audit

    @app.get("/api/admin/audit")
    def audit_log(
        request: Request, user: str | None = None, result: str | None = None, q: str | None = None, limit: int = 200
    ):
        _, err = admin(request, "admin.journal")
        if err:
            return err
        entries = audit.tail(2000)
        if user:
            entries = [e for e in entries if e.get("user") == user or e.get("target") == user]
        if result:
            entries = [e for e in entries if e.get("result") == result]
        if q:
            entries = [e for e in entries if q.lower() in str(e.get("action", "")).lower()]
        return {"entries": entries[: max(1, min(limit, 500))]}

    # ------------------------------------------------------------------ nœuds

    @app.get("/api/admin/nodes")
    def admin_nodes(request: Request):
        _, err = admin(request, "admin.noeuds")
        if err:
            return err
        registered = {r["name"]: r for r in db.list_nodes()}
        out = []
        for name, node in nodes().items():
            entry = {
                "name": name,
                "kind": node.kind,
                "status": "en ligne",
                "address": None,
                "enrolled_at": None,
                "fingerprint": None,
            }
            if name in registered:
                r = registered[name]
                entry.update(address=r["address"], enrolled_at=r["enrolled_at"], fingerprint=r["fingerprint"][:16])
            try:
                entry["vms"] = len(node.list_vms())
            except VMHubError as exc:
                entry.update(status="injoignable", error=exc.message)
            out.append(entry)
        return {"nodes": out}

    @app.post("/api/admin/nodes/tokens")
    def node_token(request: Request, body: TokenIn):
        s, err = admin(request, "admin.noeud.jeton")
        if err:
            return err
        if not NODE_NAME.match(body.node):
            return refuse(
                s, request, "admin.noeud.jeton", body.node, "Nom de nœud invalide (minuscules, chiffres, tirets).", 400
            )
        token = sec.new_token()
        db.add_enrollment_token(body.node, sec.token_hash(token), ENROLL_TTL)
        log(s, request, "admin.noeud.jeton", target=body.node)
        return {
            "node": body.node,
            "token": token,
            "expires_in_minutes": ENROLL_TTL // 60,
            "command": f"vmhub-agent enroll --server {public_url.rstrip('/')} --token {token} --name {body.node} "
            f"--address <ip-wireguard>:8443",
        }

    @app.delete("/api/admin/nodes/{name}")
    def remove_node(request: Request, name: str):
        s, err = admin(request, "admin.noeud.retrait")
        if err:
            return err
        if not db.remove_node(name):
            return _error(404, "Nœud inconnu (seuls les Agents enrôlés peuvent être retirés).", "not_found")
        log(s, request, "admin.noeud.retrait", target=name)
        return {"removed": name}
