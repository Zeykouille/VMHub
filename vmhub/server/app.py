"""Application web de VMHub Server : connexion avec MFA obligatoire, puis interface.

Parcours d'un utilisateur :
1. l'administrateur crée le compte (`vmhub-server create-user`) : un lien d'activation à usage unique est affiché ;
2. l'utilisateur ouvre ce lien et choisit son mot de passe ;
3. il active la double authentification en scannant un QR code (application d'authentification) ;
4. il reçoit 8 codes de secours, à usage unique ;
5. ensuite, chaque connexion demande le mot de passe **et** un code à 6 chiffres (ou un code de secours).
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import segno
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ..audit import AuditLog
from ..nodes import LocalNode
from ..pki import CertificateAuthority
from . import security as sec
from .admin import install_admin
from .agent_client import AgentNode
from .api import install_api
from .db import Database

HERE = Path(__file__).parent
COOKIE = "vmhub_session"
MFA_PENDING_TTL = 5 * 60
SESSION_TTL = 8 * 60 * 60
SETUP_TTL = 30 * 60
MAX_FAILURES_USER = 5
MAX_FAILURES_IP = 20
FAILURE_WINDOW = 15 * 60


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("VMHUB_DATA_DIR", "/var/lib/vmhub")))
    public_url: str = field(default_factory=lambda: os.environ.get("VMHUB_PUBLIC_URL", "http://127.0.0.1:8100"))
    cookie_secure: bool = field(default_factory=lambda: os.environ.get("VMHUB_COOKIE_SECURE", "1") != "0")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "vmhub.sqlite"

    node_name: str = field(default_factory=lambda: os.environ.get("VMHUB_NODE_NAME", "local"))

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "audit.jsonl"

    @property
    def pki_dir(self) -> Path:
        return self.data_dir / "pki"

    @property
    def repos_dir(self) -> Path:
        """Dépôts .vmgit/ lus directement par le Server (en attendant les Agents, issue #41)."""
        return self.data_dir / "repos"


SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # same-origin (et non no-referrer) : avec no-referrer, les navigateurs envoient « Origin: null »
    # sur les formulaires, ce qui ferait échouer la vérification d'origine.
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.db_path)
    db.init()
    audit = AuditLog(settings.audit_path)
    ca = CertificateAuthority(settings.pki_dir)
    ca.ensure()
    templates = Jinja2Templates(directory=str(HERE / "templates"))
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db, app.state.audit, app.state.settings = db, audit, settings

    # ------------------------------------------------------------------ utilitaires

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "inconnue"

    def page(request: Request, name: str, status: int = 200, **ctx: object) -> HTMLResponse:
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    def redirect(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    def set_cookie(resp: Response, token: str, ttl: int) -> None:
        resp.set_cookie(
            COOKIE, token, max_age=ttl, httponly=True, secure=settings.cookie_secure, samesite="strict", path="/"
        )

    def current(request: Request):
        token = request.cookies.get(COOKIE)
        if not token:
            return None
        row = db.get_session(sec.token_hash(token))
        if row is None or row["disabled"]:
            return None
        return row

    def start_session(resp: Response, user_id: int, stage: str, ip: str) -> None:
        token = sec.new_token()
        ttl = SESSION_TTL if stage == "full" else MFA_PENDING_TTL
        db.create_session(sec.token_hash(token), user_id, stage, ttl, ip)
        if stage == "full":  # connexion complète (mot de passe + MFA)
            db.update_user(user_id, last_login_at=int(time.time()), last_login_ip=ip)
        set_cookie(resp, token, ttl)

    def end_session(request: Request, resp: Response) -> None:
        token = request.cookies.get(COOKIE)
        if token:
            db.delete_session(sec.token_hash(token))
        resp.delete_cookie(COOKIE, path="/")

    def blocked(username: str, ip: str) -> bool:
        return (
            db.failures(f"user:{username.lower()}", FAILURE_WINDOW) >= MAX_FAILURES_USER
            or db.failures(f"ip:{ip}", FAILURE_WINDOW) >= MAX_FAILURES_IP
        )

    @app.middleware("http")
    async def headers_and_origin(request: Request, call_next):
        # Protection CSRF en plus des cookies SameSite=Strict : un POST doit venir de notre site.
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("origin")
            if origin and origin.rstrip("/") != settings.public_url.rstrip("/"):
                audit.write("csrf", "refusé", ip=client_ip(request), origin=origin, path=request.url.path)
                return Response("Origine refusée.", status_code=403, media_type="text/plain; charset=utf-8")
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response

    # ------------------------------------------------------------------ pages

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        s = current(request)
        if s is None:
            return redirect("/login")
        if s["stage"] != "full":
            return redirect("/mfa")
        html = (HERE / "static" / "maquette.html").read_text(encoding="utf-8")
        session = json.dumps({"user": s["username"], "role": s["role"]}).replace("<", "\\u003c")
        inject = f"<script>window.VMHUB_SESSION = {session};</script>\n</head>"
        return HTMLResponse(html.replace("</head>", inject, 1))

    @app.get("/console/{node}/{vm}", response_class=HTMLResponse)
    def console_page(request: Request, node: str, vm: str):
        # Console d'une VM en pleine page (nouvel onglet). Les droits sont vérifiés par le WebSocket.
        s = current(request)
        if s is None:
            return redirect("/login")
        if s["stage"] != "full":
            return redirect("/mfa")
        return HTMLResponse((HERE / "static" / "console.html").read_text(encoding="utf-8"))

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request):
        s = current(request)
        if s is not None and s["stage"] == "full":
            return redirect("/")
        return page(request, "login.html")

    @app.post("/login", response_class=HTMLResponse)
    def login(request: Request, username: str = Form(""), password: str = Form("")):
        ip, username = client_ip(request), username.strip()[:64]
        if blocked(username, ip):
            audit.write("login", "bloqué", user=username or None, ip=ip, reason="trop_de_tentatives")
            return page(
                request, "login.html", 429, error="Trop de tentatives. Réessayez dans 15 minutes.", username=username
            )
        user = db.user_by_name(username) if username else None
        ok = sec.verify_password(password, user["password_hash"] if user else None)
        if not ok or user["disabled"]:
            db.add_failure(f"user:{username.lower()}", f"ip:{ip}")
            audit.write("login", "refusé", user=username or None, ip=ip, reason="identifiants_invalides")
            return page(request, "login.html", 401, error="Identifiant ou mot de passe incorrect.", username=username)
        db.clear_failures(f"user:{username.lower()}")
        audit.write("login.mot_de_passe", "ok", user=user["username"], ip=ip)
        resp = redirect("/mfa" if user["totp_enabled"] else "/mfa/setup")
        start_session(resp, user["id"], "mfa", ip)
        return resp

    @app.get("/setup/{token}", response_class=HTMLResponse)
    def setup_form(request: Request, token: str):
        row = db.valid_setup_token(sec.token_hash(token))
        if row is None:
            return page(
                request,
                "message.html",
                404,
                title="Lien invalide",
                message="Ce lien d'activation est invalide, déjà utilisé ou expiré. Demandez-en un nouveau.",
            )
        user = db.user_by_id(row["user_id"])
        return page(request, "setup.html", token=token, username=user["username"])

    @app.post("/setup/{token}", response_class=HTMLResponse)
    def setup(request: Request, token: str, password: str = Form(""), confirm: str = Form("")):
        ip, th = client_ip(request), sec.token_hash(token)
        row = db.valid_setup_token(th)
        if row is None:
            return page(
                request,
                "message.html",
                404,
                title="Lien invalide",
                message="Ce lien d'activation est invalide, déjà utilisé ou expiré.",
            )
        user = db.user_by_id(row["user_id"])
        problem = sec.password_problem(password, confirm, user["username"])
        if problem:
            return page(request, "setup.html", 400, token=token, username=user["username"], error=problem)
        db.use_setup_token(th)
        db.update_user(
            user["id"], password_hash=sec.hash_password(password), totp_enabled=0, totp_secret=None, totp_last_step=None
        )
        db.delete_user_sessions(user["id"])
        audit.write("compte.activation", "ok", user=user["username"], ip=ip)
        resp = redirect("/mfa/setup")
        start_session(resp, user["id"], "mfa", ip)
        return resp

    @app.get("/mfa/setup", response_class=HTMLResponse)
    def mfa_setup_form(request: Request):
        s = current(request)
        if s is None:
            return redirect("/login")
        user = db.user_by_id(s["user_id"])
        if user["totp_enabled"]:
            return redirect("/mfa" if s["stage"] != "full" else "/")
        secret = user["totp_secret"] or sec.new_totp_secret()
        if not user["totp_secret"]:
            db.update_user(user["id"], totp_secret=secret)
        uri = sec.totp_uri(secret, user["username"])
        qr = segno.make(uri, error="m").svg_inline(scale=5, dark="#0d1117", light="#ffffff", border=3)
        grouped = " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))
        return page(request, "mfa_setup.html", qr=qr, secret=grouped, username=user["username"])

    @app.post("/mfa/setup", response_class=HTMLResponse)
    def mfa_setup(request: Request, code: str = Form("")):
        s, ip = current(request), client_ip(request)
        if s is None:
            return redirect("/login")
        user = db.user_by_id(s["user_id"])
        if user["totp_enabled"] or not user["totp_secret"]:
            return redirect("/mfa/setup")
        step = sec.verify_totp(user["totp_secret"], code, None)
        if step is None:
            audit.write("mfa.activation", "refusé", user=user["username"], ip=ip, reason="code_invalide")
            uri = sec.totp_uri(user["totp_secret"], user["username"])
            qr = segno.make(uri, error="m").svg_inline(scale=5, dark="#0d1117", light="#ffffff", border=3)
            secret = user["totp_secret"]
            grouped = " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))
            return page(
                request,
                "mfa_setup.html",
                400,
                qr=qr,
                secret=grouped,
                username=user["username"],
                error="Code incorrect. Vérifiez l'heure de votre téléphone et réessayez.",
            )
        codes = sec.new_recovery_codes()
        db.update_user(user["id"], totp_enabled=1, totp_last_step=step)
        db.set_recovery_codes(user["id"], [sec.token_hash(c) for c in codes])
        db.delete_user_sessions(user["id"])
        audit.write("mfa.activation", "ok", user=user["username"], ip=ip)
        resp = page(request, "recovery.html", codes=codes)
        start_session(resp, user["id"], "full", ip)
        return resp

    @app.get("/mfa", response_class=HTMLResponse)
    def mfa_form(request: Request):
        s = current(request)
        if s is None:
            return redirect("/login")
        if s["stage"] == "full":
            return redirect("/")
        if not s["totp_enabled"]:
            return redirect("/mfa/setup")
        return page(request, "mfa.html", username=s["username"])

    @app.post("/mfa", response_class=HTMLResponse)
    def mfa(request: Request, code: str = Form("")):
        s, ip = current(request), client_ip(request)
        if s is None:
            return redirect("/login")
        if s["stage"] == "full":
            return redirect("/")
        user = db.user_by_id(s["user_id"])
        if blocked(user["username"], ip):
            audit.write("login.mfa", "bloqué", user=user["username"], ip=ip, reason="trop_de_tentatives")
            resp = page(request, "login.html", 429, error="Trop de tentatives. Réessayez dans 15 minutes.")
            end_session(request, resp)
            return resp
        method, ok = "totp", False
        step = sec.verify_totp(user["totp_secret"], code, user["totp_last_step"])
        if step is not None:
            db.update_user(user["id"], totp_last_step=step)
            ok = True
        elif len("".join(ch for ch in code if ch.isalnum())) == 8:
            method = "code_de_secours"
            ok = db.use_recovery_code(user["id"], sec.token_hash(sec.normalize_recovery_code(code)))
        if not ok:
            db.add_failure(f"user:{user['username'].lower()}", f"ip:{ip}")
            audit.write("login.mfa", "refusé", user=user["username"], ip=ip, method=method, reason="code_invalide")
            return page(request, "mfa.html", 401, username=user["username"], error="Code incorrect ou déjà utilisé.")
        db.clear_failures(f"user:{user['username'].lower()}")
        db.delete_session(sec.token_hash(request.cookies.get(COOKIE, "")))
        audit.write(
            "login",
            "ok",
            user=user["username"],
            ip=ip,
            method=method,
            recovery_codes_left=db.remaining_recovery_codes(user["id"]) if method != "totp" else None,
        )
        resp = redirect("/")
        start_session(resp, user["id"], "full", ip)
        return resp

    @app.post("/logout")
    def logout(request: Request):
        s = current(request)
        resp = redirect("/login")
        if s is not None:
            audit.write("logout", "ok", user=s["username"], ip=client_ip(request))
        end_session(request, resp)
        return resp

    local = LocalNode(settings.node_name, settings.repos_dir)
    agents: dict[str, AgentNode] = {}

    def nodes() -> dict:
        """Nœud local (s'il a des VM) + un client par Agent enrôlé, relu à chaque requête."""
        out: dict = {local.name: local} if local.vm_names() else {}
        registered = {row["name"]: row for row in db.list_nodes()}
        for name in list(agents):
            if name not in registered or agents[name].address != registered[name]["address"]:
                agents.pop(name).close()
        for name, row in registered.items():
            if name not in agents:
                agents[name] = AgentNode(name, row["address"], ca.ca_cert_path, ca.client_cert_path, ca.client_key_path)
            out[name] = agents[name]
        return out

    install_api(
        app, nodes, db, ca, audit, current, client_ip, tmp_dir=settings.data_dir / "tmp", public_url=settings.public_url
    )
    # noVNC (console des VM) : bibliothèque servie depuis le Server, la CSP n'autorisant que la même origine
    app.mount("/static/novnc", StaticFiles(directory=HERE / "static" / "novnc"), name="novnc")

    @app.get("/static/clavier.js")
    def keyboard_module():
        # saisie de texte dans la console, indépendante du clavier de l'utilisateur (voir le fichier)
        return Response((HERE / "static" / "clavier.js").read_bytes(), media_type="text/javascript")

    install_admin(app, db, audit, current, client_ip, settings.public_url, SETUP_TTL, nodes)
    return app


def setup_link(settings: Settings, token: str) -> str:
    return f"{settings.public_url.rstrip('/')}/setup/{token}"
