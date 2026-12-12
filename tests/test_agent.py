"""Test de bout en bout : enrôlement d'un Agent, puis pilotage par le Server en TLS mutuel réel."""

import shutil
import socket
import ssl
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from tests.test_server import activate
from vmhub import disks
from vmhub.agent import enroll, ssl_options
from vmhub.agent.app import create_agent_app
from vmhub.nodes import LocalNode
from vmhub.server import security as sec
from vmhub.server.api import ENROLL_TTL
from vmhub.server.app import Settings, create_app
from vmhub.server.db import Database
from vmhub.versioned_vm import VersionedVM

pytestmark = pytest.mark.skipif(not shutil.which("qemu-io"), reason="qemu-img et qemu-io sont nécessaires")
ORIGIN = {"origin": "https://testserver"}


def tls(ca, cert=None, key=None):
    context = ssl.create_default_context(cafile=str(ca))
    if cert:
        context.load_cert_chain(str(cert), str(key))
    return context


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def new_token(settings, node):
    token = sec.new_token()
    Database(settings.db_path).add_enrollment_token(node, sec.token_hash(token), ENROLL_TTL)
    return token


class AgentThread:
    def __init__(self, base, port, name="node-01"):
        node = LocalNode(name, base / "repos", hypervisor="simulation")
        config = uvicorn.Config(
            create_agent_app(node), host="127.0.0.1", port=port, log_level="error", **ssl_options(base)
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("l'Agent n'a pas démarré")

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=5)


@pytest.fixture
def env(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "server", public_url="https://testserver", cookie_secure=True, node_name="srv-test"
    )
    app = create_app(settings)
    anonymous = TestClient(app, base_url="https://testserver")
    admin = TestClient(app, base_url="https://testserver", follow_redirects=False)
    activate(admin, settings, username="admin", role="admin")

    base, port = tmp_path / "agent", free_port()
    enroll("https://testserver", new_token(settings, "node-01"), "node-01", f"127.0.0.1:{port}", base, http=anonymous)
    disk = tmp_path / "vm.qcow2"
    disks.create_base(disk, "64M")
    VersionedVM.init(base / "repos" / "web-01", "web-01", "init", hypervisor="simulation", disk=disk)
    return settings, anonymous, admin, base, port


def test_enrolement_et_pilotage_en_tls_mutuel(env):
    settings, _, admin, base, port = env
    assert (base / "pki" / "agent.key").stat().st_mode & 0o077 == 0  # clé privée lisible par l'Agent seul
    with AgentThread(base, port):
        data = admin.get("/api/vms").json()
        assert {"name": "node-01", "kind": "agent", "status": "en ligne", "vms": 1} in data["nodes"]
        assert [v["name"] for v in data["vms"]] == ["web-01"]

        url = "/api/nodes/node-01/vms/web-01"
        assert admin.post(f"{url}/simulate-write", headers=ORIGIN).json()["dirty"] is True
        r = admin.post(f"{url}/commit", json={"message": "Commit via l'Agent"}, headers=ORIGIN)
        assert r.status_code == 200, r.text
        assert admin.get(url).json()["commits"][0]["message"] == "Commit via l'Agent"
        entry = admin.get(f"{url}/audit").json()["entries"][0]
        assert entry["action"] == "commit" and entry["user"] == "admin"  # l'auteur réel, transmis par le Server

        # erreurs métier de l'Agent relayées avec leur statut
        r = admin.post(f"{url}/checkout", json={"rev": "main"}, headers=ORIGIN)
        assert r.status_code == 409 and "déjà sur la branche" in r.json()["error"]["message"]


def test_agent_refuse_les_clients_sans_certificat_du_server(env):
    settings, _, _, base, port = env
    ca = base / "pki" / "ca.crt"
    with AgentThread(base, port):
        with pytest.raises(httpx.HTTPError):
            httpx.get(f"https://127.0.0.1:{port}/agent/v1/health", verify=tls(ca))
        # le certificat d'un Agent ne permet pas de se faire passer pour le Server
        agent_ctx = tls(ca, base / "pki" / "agent.crt", base / "pki" / "agent.key")
        with pytest.raises(httpx.HTTPError):
            httpx.get(f"https://127.0.0.1:{port}/agent/v1/health", verify=agent_ctx)
        pki = settings.pki_dir
        ok = httpx.get(
            f"https://127.0.0.1:{port}/agent/v1/health",
            verify=tls(ca, pki / "server-client.crt", pki / "server-client.key"),
        )
        assert ok.status_code == 200 and ok.json()["node"] == "node-01"


def test_jeton_usage_unique_et_lie_au_noeud(env, tmp_path):
    settings, anonymous, *_ = env
    token = new_token(settings, "node-02")
    with pytest.raises(RuntimeError, match="refusé"):
        enroll("https://testserver", token, "node-03", "127.0.0.1:9443", tmp_path / "a3", http=anonymous)
    with pytest.raises(RuntimeError, match="refusé"):  # déjà consommé par la tentative précédente
        enroll("https://testserver", token, "node-02", "127.0.0.1:9443", tmp_path / "a2", http=anonymous)
    with pytest.raises(RuntimeError, match="refusé"):
        enroll("https://testserver", "jeton-invente", "node-02", "127.0.0.1:9443", tmp_path / "a4", http=anonymous)


def test_noeud_injoignable(env):
    _, _, admin, _, _ = env  # l'Agent n'est pas démarré
    data = admin.get("/api/vms").json()
    assert data["nodes"][0]["name"] == "node-01" and data["nodes"][0]["status"] == "injoignable"
    r = admin.get("/api/nodes/node-01/vms/web-01")
    assert r.status_code == 503 and "injoignable" in r.json()["error"]["message"]


def test_push_et_fork_entre_deux_agents(env, tmp_path):
    settings, anonymous, admin, base1, port1 = env
    base2, port2 = tmp_path / "agent2", free_port()
    enroll("https://testserver", new_token(settings, "node-02"), "node-02", f"127.0.0.1:{port2}", base2, http=anonymous)
    with AgentThread(base1, port1, "node-01"), AgentThread(base2, port2, "node-02"):
        url = "/api/nodes/node-01/vms/web-01"
        admin.post(f"{url}/simulate-write", headers=ORIGIN)
        admin.post(f"{url}/commit", json={"message": "avant l'envoi"}, headers=ORIGIN)

        r = admin.post(f"{url}/push", json={"destination": "node-02", "branch": "main"}, headers=ORIGIN)
        assert r.status_code == 200, r.text
        assert (r.json()["layers_total"], r.json()["layers_sent"]) == (2, 2) and r.json()["bytes_sent"] > 0
        data = admin.get("/api/vms").json()
        assert {(v["node"], v["name"]) for v in data["vms"]} == {("node-01", "web-01"), ("node-02", "web-01")}
        remote = admin.get("/api/nodes/node-02/vms/web-01").json()
        assert remote["commits"][0]["message"] == "avant l'envoi" and remote["dirty"] is False

        # rien de nouveau : aucune couche ne voyage
        r = admin.post(f"{url}/push", json={"destination": "node-02", "branch": "main"}, headers=ORIGIN)
        assert r.json()["layers_sent"] == 0

        # clone : refusé là où la VM existe déjà, accepté vers un nœud vide
        bad = admin.post(f"{url}/clone", json={"destination": "node-02"}, headers=ORIGIN)
        assert bad.status_code == 409 and "existe déjà" in bad.json()["error"]["message"]
        admin.post(f"{url}/fork", json={"name": "web-02"}, headers=ORIGIN)
        r = admin.post("/api/nodes/node-01/vms/web-02/clone", json={"destination": "node-02"}, headers=ORIGIN)
        assert r.status_code == 200, r.text
        assert r.json()["branches"] == ["main"] and r.json()["destination"]["name"] == "web-02"
        assert admin.get("/api/nodes/node-02/vms/web-02").json()["commits"][0]["message"] == "avant l'envoi"

        # fork instantané sur node-01
        r = admin.post(f"{url}/fork", json={"name": "web-01-copie"}, headers=ORIGIN)
        assert r.status_code == 200 and r.json()["name"] == "web-01-copie"
        assert admin.get("/api/nodes/node-01/vms/web-01-copie").json()["commits"][0]["message"] == "avant l'envoi"

        # erreurs claires
        bad = admin.post(f"{url}/push", json={"destination": "node-01", "branch": "main"}, headers=ORIGIN)
        assert bad.status_code == 409
        bad = admin.post(f"{url}/push", json={"destination": "inconnu", "branch": "main"}, headers=ORIGIN)
        assert bad.status_code == 404
