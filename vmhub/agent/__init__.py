"""VMHub Agent : service installé sur chaque hyperviseur (node-01, node-02...).

    vmhub-agent enroll --server URL --token JETON --name node-01 --address 10.10.0.11:8443
    vmhub-agent run
    vmhub-agent status

L'Agent génère sa clé privée localement, la fait certifier par le Server lors de l'enrôlement
(jeton à usage unique), puis n'accepte que les requêtes du Server en TLS mutuel.
Données : `$VMHUB_AGENT_DIR` (par défaut /var/lib/vmhub-agent) — `agent.json`, `pki/`, `repos/`.
"""

from __future__ import annotations

import json
import os
import ssl
import sys
from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(help="VMHub Agent (hyperviseur).", no_args_is_help=True, add_completion=False)


def agent_dir() -> Path:
    return Path(os.environ.get("VMHUB_AGENT_DIR", "/var/lib/vmhub-agent"))


def load_config(base: Path) -> dict:
    path = base / "agent.json"
    if not path.is_file():
        raise typer.BadParameter(f"Agent non enrôlé : {path} introuvable (lancez « vmhub-agent enroll »)")
    return json.loads(path.read_text(encoding="utf-8"))


def split_address(address: str) -> tuple[str, int]:
    host, _, port = address.rpartition(":")
    if not host or not port.isdigit():
        raise ValueError(f"adresse invalide : « {address} » (attendu : hôte:port, par exemple 10.10.0.11:8443)")
    return host.strip("[]"), int(port)


def enroll(server: str, token: str, name: str, address: str, base: Path, http=None) -> dict:
    """Enrôle l'Agent auprès du Server. `http` permet d'injecter un client (tests)."""
    import httpx

    from ..pki import new_agent_csr, write_private

    split_address(address)
    key, csr = new_agent_csr(name)
    client = http or httpx.Client(timeout=30)
    resp = client.post(
        f"{server.rstrip('/')}/api/agents/enroll",
        json={"token": token, "name": name, "address": address, "csr": csr.decode()},
    )
    if resp.status_code != 200:
        try:
            message = resp.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = f"réponse {resp.status_code}"
        raise RuntimeError(f"enrôlement refusé : {message}")
    data = resp.json()
    pki = base / "pki"
    write_private(pki / "agent.key", key)
    (pki / "agent.crt").write_text(data["certificate"])
    (pki / "ca.crt").write_text(data["ca"])
    (base / "repos").mkdir(parents=True, exist_ok=True)
    config = {"name": name, "server": server, "address": address}
    (base / "agent.json").write_text(json.dumps(config, indent=2) + "\n")
    return config


@app.command("enroll")
def enroll_cmd(
    server: Annotated[str, typer.Option(help="URL du Server, par exemple https://vmhub.example.org")],
    token: Annotated[str, typer.Option(help="Jeton d'enrôlement à usage unique (vmhub-server enroll-token)")],
    name: Annotated[str, typer.Option(help="Nom du nœud, par exemple node-01")],
    address: Annotated[str, typer.Option(help="Adresse joignable par le Server (WireGuard), hôte:port")],
) -> None:
    """Enrôle cet hyperviseur auprès du Server (clé privée générée localement)."""
    base = agent_dir()
    try:
        enroll(server, token, name, address, base)
    except (RuntimeError, ValueError) as exc:
        typer.echo(f"erreur : {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Nœud « {name} » enrôlé. Certificat dans {base / 'pki'}. Lancez : vmhub-agent run")


@app.command()
def status() -> None:
    """Affiche la configuration de l'Agent."""
    base = agent_dir()
    config = load_config(base)
    from ..nodes import LocalNode

    vms = LocalNode(config["name"], base / "repos").vm_names()
    typer.echo(f"Nœud {config['name']} · écoute {config['address']} · Server {config['server']}")
    typer.echo(f"{len(vms)} VM versionnée(s) : {', '.join(vms) or 'aucune'}")


@app.command("template-fetch")
def template_fetch(
    name: Annotated[str, typer.Argument(help="Modèle du catalogue : ubuntu-24.04, debian-12, debian-13.")],
) -> None:
    """Télécharge un modèle officiel, vérifie son empreinte et l'ajoute au catalogue du nœud."""
    from ..errors import VMHubError
    from ..templates import fetch_template, templates_dir

    try:
        meta = fetch_template(templates_dir(agent_dir()), name, log=typer.echo)
    except VMHubError as exc:
        typer.echo(f"erreur : {exc.message}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Modèle « {name} » prêt ({meta['label']}, {meta['checksum']}).")


@app.command("templates")
def templates_cmd() -> None:
    """Liste les modèles disponibles sur ce nœud."""
    from ..templates import CATALOG, list_templates, templates_dir

    present = list_templates(templates_dir(agent_dir()))
    for t in present:
        typer.echo(f"{t['name']:<16} {t['label']:<32} {t['size'] >> 30} Go")
    missing = sorted(set(CATALOG) - {t["name"] for t in present})
    if missing:
        typer.echo(f"Disponibles au téléchargement : {', '.join(missing)} (vmhub-agent template-fetch <nom>)")


def ssl_options(base: Path) -> dict:
    pki = base / "pki"
    return {
        "ssl_keyfile": str(pki / "agent.key"),
        "ssl_certfile": str(pki / "agent.crt"),
        "ssl_ca_certs": str(pki / "ca.crt"),
        "ssl_cert_reqs": ssl.CERT_REQUIRED,  # TLS mutuel : certificat client obligatoire
    }


@app.command()
def run() -> None:
    """Lance l'API interne de l'Agent (TLS mutuel), sur l'adresse donnée à l'enrôlement."""
    import uvicorn

    from ..nodes import LocalNode
    from .app import create_agent_app

    base = agent_dir()
    config = load_config(base)
    host, port = split_address(config["address"])
    uvicorn.run(
        create_agent_app(LocalNode(config["name"], base / "repos")),
        host=host,
        port=port,
        server_header=False,
        access_log=False,
        **ssl_options(base),
    )


def main() -> None:
    try:
        app()
    except ModuleNotFoundError as exc:
        print(
            f"vmhub-agent : dépendance manquante ({exc.name}). Installez : pip install -e '.[agent]'", file=sys.stderr
        )
        sys.exit(1)
