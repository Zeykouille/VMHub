"""Stockage (pools, volumes) et réseaux virtuels : version simulée, API du Server (rôles, audit) et Agent.

La version libvirt réelle est testée dans `tests/test_resources_libvirt.py` (job CI « libvirt »).
"""

import pytest
from fastapi.testclient import TestClient

from tests.test_api import ORIGIN, client_as, server_audit, settings  # noqa: F401  (fixture)
from vmhub.agent.app import create_agent_app
from vmhub.errors import InvalidRefNameError, OperationRefusedError, RefNotFoundError
from vmhub.nodes import LocalNode
from vmhub.resources import SimulatedResources, parse_subnet
from vmhub.server.agent_client import AgentNode


@pytest.fixture(autouse=True)
def simulation(monkeypatch):
    """Jamais de vrai libvirt ici : le nœud local du Server suit VMHUB_HYPERVISOR (libvirt par défaut)."""
    monkeypatch.setenv("VMHUB_HYPERVISOR", "simulation")


@pytest.fixture
def res(tmp_path, monkeypatch):
    monkeypatch.setenv("VMHUB_POOLS_DIR", "/srv/pools")
    return SimulatedResources(tmp_path / "ressources.json")


# ------------------------------------------------------------------ réseaux


def test_reseau_par_defaut(res):
    [default] = res.list_networks()
    assert default["name"] == "default" and default["mode"] == "NAT" and default["active"] is True
    assert default["cidr"] == "192.168.122.0/24" and default["gateway"] == "192.168.122.1"
    assert default["dhcp"] == ["192.168.122.2", "192.168.122.254"]


def test_creation_reseau_nat_et_isole(res):
    tp = res.create_network("tp", "nat", "192.168.150.0/24")
    assert tp["mode"] == "NAT" and tp["active"] is True and tp["gateway"] == "192.168.150.1"
    labo = res.create_network("labo-isole", "isole", "10.99.0.0/28")
    assert labo["mode"] == "isolé" and labo["dhcp"] == ["10.99.0.2", "10.99.0.14"]
    assert [n["name"] for n in res.list_networks()] == ["default", "labo-isole", "tp"]


@pytest.mark.parametrize(
    "name, mode, cidr",
    [
        ("Majuscule", "nat", "192.168.150.0/24"),  # nom invalide
        ("tp", "pont", "192.168.150.0/24"),  # mode inconnu
        ("tp", "nat", "192.168.150.1/24"),  # adresse d'hôte, pas de réseau
        ("tp", "nat", "8.8.8.0/24"),  # adresses publiques
        ("tp", "nat", "10.0.0.0/8"),  # trop grand
        ("tp", "nat", "pas-un-reseau"),
    ],
)
def test_creation_reseau_refusee(res, name, mode, cidr):
    with pytest.raises(InvalidRefNameError):
        res.create_network(name, mode, cidr)


def test_reseau_en_double_ou_qui_chevauche(res):
    with pytest.raises(OperationRefusedError, match="existe déjà"):
        res.create_network("default", "nat", "192.168.150.0/24")
    with pytest.raises(OperationRefusedError, match="chevauche"):
        res.create_network("autre", "nat", "192.168.122.128/25")


def test_arret_et_demarrage_reseau(res):
    assert res.set_network_active("default", False)["active"] is False
    with pytest.raises(OperationRefusedError, match="déjà arrêté"):
        res.set_network_active("default", False)
    assert res.set_network_active("default", True)["active"] is True
    with pytest.raises(RefNotFoundError):
        res.set_network_active("inconnu", True)


def test_parse_subnet():
    assert str(parse_subnet("172.16.5.0/24")) == "172.16.5.0/24"


# ------------------------------------------------------------------ stockage


def test_pools_et_volumes(res):
    [default] = res.list_pools()
    assert default["type"] == "dossier" and default["available"] == default["capacity"] - default["allocation"]
    pool = res.create_pool("images-tp")
    assert pool["path"] == "/srv/pools/images-tp" and pool["volumes"] == 0
    assert res.list_volumes("images-tp") == []
    with pytest.raises(OperationRefusedError):
        res.create_pool("images-tp")
    with pytest.raises(InvalidRefNameError):
        res.create_pool("../etc")
    with pytest.raises(RefNotFoundError):
        res.list_volumes("inconnu")


# ------------------------------------------------------------------ API du Server


def test_api_lecture_pour_tous(settings):  # noqa: F811
    c = client_as(settings, "lecteur")
    nets = c.get("/api/networks").json()
    assert nets["errors"] == [] and [(n["node"], n["name"]) for n in nets["networks"]] == [("srv-test", "default")]
    pools = c.get("/api/storage").json()["pools"]
    assert [(p["node"], p["name"]) for p in pools] == [("srv-test", "default")]
    assert c.get("/api/nodes/srv-test/pools/default/volumes").json()["volumes"] == []
    assert c.get("/api/nodes/srv-test/pools/inconnu/volumes").status_code == 404


def test_api_creation_reservee_aux_admins(settings):  # noqa: F811
    for role in ("lecteur", "dev"):
        c = client_as(settings, role, username=f"u-{role}")
        body = {"name": "tp", "mode": "nat", "cidr": "192.168.150.0/24"}
        assert c.post("/api/nodes/srv-test/networks", json=body, headers=ORIGIN).status_code == 403
        assert c.post("/api/nodes/srv-test/pools", json={"name": "x"}, headers=ORIGIN).status_code == 403
        assert c.post("/api/nodes/srv-test/networks/default/stop", headers=ORIGIN).status_code == 403
    refused = [e for e in server_audit(settings) if e["result"] == "refusé"]
    assert {e["action"] for e in refused} == {"reseau.creation", "pool.creation", "reseau.arret"}


def test_api_admin_journalise(settings):  # noqa: F811
    c = client_as(settings, "admin")
    body = {"name": "tp", "mode": "isole", "cidr": "10.50.0.0/24"}
    r = c.post("/api/nodes/srv-test/networks", json=body, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["node"] == "srv-test" and r.json()["mode"] == "isolé"
    assert c.post("/api/nodes/srv-test/networks/tp/stop", headers=ORIGIN).json()["active"] is False
    assert c.post("/api/nodes/srv-test/pools", json={"name": "images"}, headers=ORIGIN).status_code == 200
    # erreur claire, elle aussi journalisée
    r = c.post("/api/nodes/srv-test/networks", json={"name": "bis", "cidr": "10.50.0.0/25"}, headers=ORIGIN)
    assert r.status_code == 409 and "chevauche" in r.json()["error"]["message"]
    assert c.post("/api/nodes/inconnu/pools", json={"name": "x"}, headers=ORIGIN).status_code == 404
    entries = [(e["action"], e["result"], e.get("target")) for e in server_audit(settings) if e.get("user") == "admin"]
    assert ("reseau.creation", "ok", "tp") in entries
    assert ("reseau.arret", "ok", "tp") in entries
    assert ("pool.creation", "ok", "images") in entries
    assert ("reseau.creation", "erreur", "bis") in entries


# ------------------------------------------------------------------ Agent : mêmes méthodes à travers le réseau


def test_agent_et_client(tmp_path):
    node = LocalNode("node-01", tmp_path / "repos", hypervisor="simulation")
    remote = AgentNode.__new__(AgentNode)
    remote.name, remote.address = "node-01", "test"
    remote._client = TestClient(create_agent_app(node), base_url="http://agent/agent/v1")
    assert [n["name"] for n in remote.list_networks()] == ["default"]
    assert remote.create_network("tp", "nat", "192.168.150.0/24")["node"] == "node-01"
    assert remote.set_network_active("tp", False)["active"] is False
    assert remote.create_pool("images")["name"] == "images"
    assert {p["name"] for p in remote.list_pools()} == {"default", "images"}
    assert remote.list_volumes("images") == []
    with pytest.raises(Exception, match="existe déjà"):
        remote.create_pool("images")


# ------------------------------------------------------------------ suppression d'un réseau


def test_suppression_reseau(res):
    res.create_network("tp", "nat", "192.168.150.0/24")
    assert res.delete_network("tp") == {"name": "tp", "deleted": True}
    assert [n["name"] for n in res.list_networks()] == ["default"]
    with pytest.raises(RefNotFoundError):
        res.delete_network("tp")
    with pytest.raises(OperationRefusedError, match="default"):
        res.delete_network("default")
    res.create_network("labo", "isole", "10.60.0.0/24")
    with pytest.raises(OperationRefusedError, match="utilisé par des VM .web."):
        res.delete_network("labo", users=["web"])
    # le sous-réseau d'un réseau supprimé est de nouveau libre
    res.create_network("tp", "nat", "192.168.150.0/24")


def test_api_suppression_reseau(settings):  # noqa: F811
    admin = client_as(settings, "admin")
    admin.post("/api/nodes/srv-test/networks", json={"name": "tp", "cidr": "10.70.0.0/24"}, headers=ORIGIN)
    dev = client_as(settings, "dev", username="u-dev")
    assert dev.delete("/api/nodes/srv-test/networks/tp", headers=ORIGIN).status_code == 403
    assert admin.delete("/api/nodes/srv-test/networks/default", headers=ORIGIN).status_code == 409
    assert admin.delete("/api/nodes/srv-test/networks/tp", headers=ORIGIN).json()["deleted"] is True
    assert admin.delete("/api/nodes/srv-test/networks/tp", headers=ORIGIN).status_code == 404
    entries = [(e["action"], e["result"], e.get("target")) for e in server_audit(settings)]
    assert ("reseau.suppression", "ok", "tp") in entries and ("reseau.suppression", "refusé", None) in entries


def test_agent_suppression_reseau(tmp_path):
    node = LocalNode("node-01", tmp_path / "repos", hypervisor="simulation")
    remote = AgentNode.__new__(AgentNode)
    remote.name, remote.address = "node-01", "test"
    remote._client = TestClient(create_agent_app(node), base_url="http://agent/agent/v1")
    remote.create_network("tp", "nat", "192.168.150.0/24")
    assert remote.delete_network("tp")["deleted"] is True
    assert [n["name"] for n in remote.list_networks()] == ["default"]
