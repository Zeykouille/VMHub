"""Console des VM : relais WebSocket navigateur → Server → Agent (TLS mutuel réel) → VNC, droits et refus."""

import json
import socket
import socketserver
import threading

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.test_agent import ORIGIN, AgentThread, env  # noqa: F401  (fixture)
from tests.test_server import activate
from vmhub.agent.app import create_agent_app
from vmhub.console import CLOSE_FORBIDDEN, CLOSE_REFUSED, CLOSE_UNAUTHENTICATED, close_reason
from vmhub.nodes import LocalNode

URL = "wss://testserver/api/nodes/node-01/vms/web-01/console"  # wss : le cookie de session est « Secure »


class Echo(socketserver.BaseRequestHandler):
    """Faux écran VNC : renvoie chaque octet reçu, précédé d'une salutation comme un vrai serveur RFB."""

    def handle(self):
        self.request.sendall(b"RFB 003.008\n")
        while data := self.request.recv(65536):
            self.request.sendall(data)


@pytest.fixture
def fake_vnc(monkeypatch):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Echo)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    monkeypatch.setattr(LocalNode, "console_port", lambda self, name: port)
    yield port
    server.shutdown()
    server.server_close()


def closed_with(client, url, headers=ORIGIN):
    with client.websocket_connect(url, headers=headers, subprotocols=["binary"]) as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_bytes()
    return exc.value.code


def test_relais_de_bout_en_bout(env, fake_vnc):  # noqa: F811
    settings, _, admin, base, port = env
    with AgentThread(base, port):
        with admin.websocket_connect(URL, headers=ORIGIN, subprotocols=["binary"]) as ws:
            assert ws.receive_bytes() == b"RFB 003.008\n"
            ws.send_bytes(b"\x01\x02octets du clavier")
            assert ws.receive_bytes() == b"\x01\x02octets du clavier"
    entries = [json.loads(line) for line in settings.audit_path.read_text().splitlines()]
    assert any(e["action"] == "console" and e["result"] == "ok" and e["user"] == "admin" for e in entries)


def test_refus(env, fake_vnc):  # noqa: F811
    settings, anonymous, admin, base, port = env
    lecteur = TestClient(anonymous.app, base_url="https://testserver", follow_redirects=False)
    activate(lecteur, settings, username="lea", role="lecteur")
    with AgentThread(base, port):
        assert closed_with(anonymous, URL) == CLOSE_UNAUTHENTICATED
        assert closed_with(lecteur, URL) == CLOSE_FORBIDDEN
        assert closed_with(admin, URL, headers={"origin": "https://autre-site.example"}) == CLOSE_FORBIDDEN
    log = settings.audit_path.read_text()
    assert "lea" in log and "origine refusée" in log


def test_agent_refuse_sans_hyperviseur_reel(tmp_path):
    node = LocalNode("node-01", tmp_path / "repos", hypervisor="simulation")
    client = TestClient(create_agent_app(node), base_url="http://agent")
    with client.websocket_connect("/agent/v1/vms/inconnue/console") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_bytes()
    assert exc.value.code == 4404


def test_vnc_injoignable(tmp_path, monkeypatch):
    with socket.socket() as s:  # port libre, rien n'écoute dessus
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(LocalNode, "console_port", lambda self, name: port)
    client = TestClient(create_agent_app(LocalNode("n", tmp_path / "repos")), base_url="http://agent")
    with client.websocket_connect("/agent/v1/vms/x/console") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_bytes()
    assert exc.value.code == 4503


def test_raison_de_fermeture_tronquee():
    reason = close_reason("é" * 200)
    assert len(reason.encode()) <= 123 and set(reason) == {"é"}
    assert CLOSE_REFUSED == 4409
