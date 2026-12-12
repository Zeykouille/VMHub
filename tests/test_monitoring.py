"""Supervision : mesures d'un nœud, historique court et alertes du Server, API et Agent."""

import pytest
from fastapi.testclient import TestClient

from tests.test_api import client_as, server_audit, settings  # noqa: F401  (fixture)
from vmhub.agent.app import create_agent_app
from vmhub.errors import NodeUnavailableError
from vmhub.nodes import LocalNode
from vmhub.server.agent_client import AgentNode
from vmhub.server.app import create_app
from vmhub.server.monitor import Monitor


@pytest.fixture(autouse=True)
def simulation(monkeypatch):
    monkeypatch.setenv("VMHUB_HYPERVISOR", "simulation")
    monkeypatch.setattr("vmhub.monitoring.SAMPLE_SECONDS", 0.01)


class FakeAudit:
    def __init__(self):
        self.entries = []

    def write(self, action, result, **fields):
        self.entries.append((action, result, fields.get("node")))


class FakeNode:
    kind = "agent"

    def __init__(self):
        self.t, self.rx, self.disk, self.down = 1000.0, 0, 50, False

    def stats(self):
        if self.down:
            raise NodeUnavailableError("le nœud node-01 (10.10.0.11:8443) est injoignable")
        self.t += 10
        self.rx += 10_000
        return {
            "time": self.t,
            "cpu_percent": 12.5,
            "memory_used": 1,
            "memory_total": 4,
            "disk_used": self.disk,
            "disk_total": 100,
            "net_rx": self.rx,
            "net_tx": 0,
            "vms": [],
        }


def test_mesures_du_noeud(tmp_path):
    s = LocalNode("node-01", tmp_path / "repos", hypervisor="simulation").stats()
    assert s["node"] == "node-01" and s["vms"] == [] and s["disk_total"] > 0 and s["cores"] >= 1
    for key in ("cpu_percent", "memory_total", "memory_used", "net_rx", "uptime", "hostname"):
        assert key in s


def test_historique_et_debit():
    mon, node = Monitor(FakeAudit()), FakeNode()
    mon.sample({"node-01": node}, force=True)
    [entry] = mon.sample({"node-01": node}, force=True)
    assert entry["status"] == "en ligne" and len(entry["history"]) == 2
    last = entry["history"][-1]
    assert last["cpu"] == 12.5 and last["memory"] == 25.0 and last["disk"] == 50.0 and last["rx_rate"] == 1000
    assert mon.sample({"node-01": node}) is mon.sample({"node-01": node})  # pas de relevé avant l'intervalle


def test_historique_court():
    mon, node = Monitor(FakeAudit(), history=3), FakeNode()
    for _ in range(5):
        [entry] = mon.sample({"node-01": node}, force=True)
    assert len(entry["history"]) == 3


def test_alertes_une_seule_fois_par_changement():
    audit, node = FakeAudit(), FakeNode()
    mon = Monitor(audit, disk_threshold=90)
    mon.sample({"node-01": node}, force=True)
    node.down = True
    [entry] = mon.sample({"node-01": node}, force=True)
    assert entry["status"] == "injoignable" and "injoignable" in entry["error"]
    mon.sample({"node-01": node}, force=True)
    node.down, node.disk = False, 95
    mon.sample({"node-01": node}, force=True)
    mon.sample({"node-01": node}, force=True)
    node.disk = 60
    mon.sample({"node-01": node}, force=True)
    assert audit.entries == [
        ("alerte.noeud", "injoignable", "node-01"),
        ("alerte.noeud", "rétabli", "node-01"),
        ("alerte.disque", "seuil dépassé", "node-01"),
        ("alerte.disque", "rétabli", "node-01"),
    ]


def test_api_stats(settings):  # noqa: F811
    c = client_as(settings, "lecteur")
    d = c.get("/api/stats").json()
    [node] = d["nodes"]
    assert node["name"] == "srv-test" and node["status"] == "en ligne" and len(node["history"]) == 1
    assert [v["name"] for v in node["stats"]["vms"]] == ["demo"] and d["interval"] == 10


def test_api_stats_sans_session(settings):  # noqa: F811
    client = TestClient(create_app(settings), base_url="https://testserver")
    assert client.get("/api/stats").status_code == 401


def test_agent_stats(tmp_path):
    node = LocalNode("node-01", tmp_path / "repos", hypervisor="simulation")
    remote = AgentNode.__new__(AgentNode)
    remote.name, remote.address = "node-01", "test"
    remote._client = TestClient(create_agent_app(node), base_url="http://agent/agent/v1")
    s = remote.stats()
    assert s["node"] == "node-01" and "cpu_percent" in s
