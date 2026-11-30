"""VMHub Server : interface web, API, utilisateurs, rôles et journal d'audit.

Il tourne sur le serveur public (Oracle Cloud, ARM64) et pilotera les Agents des hyperviseurs.

Commandes d'administration :

    vmhub-server init                          crée la base de données
    vmhub-server create-user <nom> --role ...  crée un compte et affiche son lien d'activation
    vmhub-server reset-user <nom>              nouveau lien d'activation (mot de passe + MFA à refaire)
    vmhub-server disable-user <nom>            désactive un compte et ferme ses sessions
    vmhub-server users                         liste les comptes
    vmhub-server enroll-token <nœud>           jeton d'enrôlement d'un hyperviseur (Agent)
    vmhub-server nodes / remove-node <nœud>    hyperviseurs enrôlés
    vmhub-server run                           lance le serveur web
"""

from __future__ import annotations

import re
import sys
from typing import Annotated

import typer

app = typer.Typer(help="Administration de VMHub Server.", no_args_is_help=True, add_completion=False)

_USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")


def _context():
    from .app import Settings
    from .db import Database

    settings = Settings()
    db = Database(settings.db_path)
    db.init()
    return settings, db


def _new_setup_link(settings, db, user_id: int) -> str:
    from . import security as sec
    from .app import SETUP_TTL, setup_link

    token = sec.new_token()
    db.add_setup_token(user_id, sec.token_hash(token), SETUP_TTL)
    return setup_link(settings, token)


def _audit(settings, action: str, user: str) -> None:
    from ..audit import AuditLog

    AuditLog(settings.audit_path).write(action, "ok", user="admin-cli", target=user)


@app.command()
def init() -> None:
    """Crée la base de données (sans effet si elle existe déjà)."""
    settings, _ = _context()
    typer.echo(f"Base prête : {settings.db_path}")


@app.command("create-user")
def create_user(
    username: Annotated[str, typer.Argument(help="Nom d'utilisateur (minuscules).")],
    role: Annotated[str, typer.Option("--role", help="lecteur, dev ou admin")] = "dev",
) -> None:
    """Crée un compte et affiche un lien d'activation à usage unique (30 min)."""
    username = username.lower()
    if not _USERNAME.match(username):
        typer.echo("erreur : nom invalide (2 à 32 caractères : minuscules, chiffres, . _ -)", err=True)
        raise typer.Exit(1)
    settings, db = _context()
    if db.user_by_name(username):
        typer.echo(f"erreur : le compte « {username} » existe déjà (utilisez reset-user)", err=True)
        raise typer.Exit(1)
    try:
        user_id = db.create_user(username, role)
    except ValueError as exc:
        typer.echo(f"erreur : {exc}", err=True)
        raise typer.Exit(1) from exc
    _audit(settings, "compte.creation", username)
    typer.echo(f"Compte « {username} » créé (rôle {role}).")
    typer.echo("Lien d'activation (usage unique, valable 30 minutes) :")
    typer.echo(_new_setup_link(settings, db, user_id))


@app.command("reset-user")
def reset_user(username: Annotated[str, typer.Argument()]) -> None:
    """Invalide mot de passe, MFA et sessions, puis affiche un nouveau lien d'activation."""
    settings, db = _context()
    user = db.user_by_name(username.lower())
    if user is None:
        typer.echo("erreur : compte inconnu", err=True)
        raise typer.Exit(1)
    db.update_user(user["id"], password_hash=None, totp_secret=None, totp_enabled=0, totp_last_step=None, disabled=0)
    db.set_recovery_codes(user["id"], [])
    db.delete_user_sessions(user["id"])
    _audit(settings, "compte.reinitialisation", user["username"])
    typer.echo(f"Compte « {user['username']} » réinitialisé. Nouveau lien d'activation (30 minutes) :")
    typer.echo(_new_setup_link(settings, db, user["id"]))


@app.command("disable-user")
def disable_user(username: Annotated[str, typer.Argument()]) -> None:
    """Désactive un compte et ferme toutes ses sessions."""
    settings, db = _context()
    user = db.user_by_name(username.lower())
    if user is None:
        typer.echo("erreur : compte inconnu", err=True)
        raise typer.Exit(1)
    db.update_user(user["id"], disabled=1)
    db.delete_user_sessions(user["id"])
    _audit(settings, "compte.desactivation", user["username"])
    typer.echo(f"Compte « {user['username']} » désactivé.")


@app.command()
def users() -> None:
    """Liste les comptes."""
    _, db = _context()
    for u in db.list_users():
        state = "désactivé" if u["disabled"] else ("MFA active" if u["totp_enabled"] else "activation en attente")
        typer.echo(f"{u['username']:<20} {u['role']:<8} {state}")


@app.command()
def run(
    host: Annotated[str, typer.Option(help="Adresse d'écoute.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port d'écoute.")] = 8100,
) -> None:
    """Lance le serveur web (derrière Caddy, qui gère le HTTPS)."""
    import uvicorn

    from .app import create_app

    uvicorn.run(
        create_app(),
        host=host,
        port=port,
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        server_header=False,
        access_log=False,
    )


@app.command("enroll-token")
def enroll_token(node: Annotated[str, typer.Argument(help="Nom du nœud à enrôler, par exemple node-01.")]) -> None:
    """Crée un jeton d'enrôlement à usage unique (30 min) pour un hyperviseur."""
    from . import security as sec
    from .api import ENROLL_TTL, NODE_NAME

    if not NODE_NAME.match(node):
        typer.echo("erreur : nom de nœud invalide (minuscules, chiffres, tirets)", err=True)
        raise typer.Exit(1)
    settings, db = _context()
    token = sec.new_token()
    db.add_enrollment_token(node, sec.token_hash(token), ENROLL_TTL)
    _audit(settings, "agent.jeton", node)
    typer.echo(f"Jeton d'enrôlement pour « {node} » (usage unique, 30 minutes). Sur l'hyperviseur :")
    typer.echo(f"  vmhub-agent enroll --server {settings.public_url} --token {token} \\")
    typer.echo(f"    --name {node} --address <ip-wireguard>:8443")


@app.command()
def nodes() -> None:
    """Liste les hyperviseurs enrôlés."""
    _, db = _context()
    rows = db.list_nodes()
    if not rows:
        typer.echo("Aucun hyperviseur enrôlé.")
    for row in rows:
        typer.echo(f"{row['name']:<16} {row['address']:<24} certificat {row['fingerprint'][:16]}…")


@app.command("remove-node")
def remove_node(node: Annotated[str, typer.Argument()]) -> None:
    """Retire un hyperviseur : le Server ne lui envoie plus aucun ordre."""
    settings, db = _context()
    if not db.remove_node(node):
        typer.echo("erreur : nœud inconnu", err=True)
        raise typer.Exit(1)
    _audit(settings, "agent.retrait", node)
    typer.echo(f"Nœud « {node} » retiré. Pour le réenrôler, créez un nouveau jeton.")


def main() -> None:
    try:
        app()
    except ModuleNotFoundError as exc:  # dépendances serveur absentes
        print(
            f"vmhub-server : dépendance manquante ({exc.name}). Installez : pip install -e '.[server]'", file=sys.stderr
        )
        sys.exit(1)
