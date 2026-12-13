"""Tests de l'API des versions : vrais dépôts .vmgit/, vrais disques qcow2, rôles et refus."""

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from tests.test_server import activate
from vmhub import disks
from vmhub.server.app import Settings, create_app
from vmhub.versioned_vm import VersionedVM

pytestmark = pytest.mark.skipif(not shutil.which("qemu-io"), reason="qemu-img et qemu-io sont nécessaires")

ORIGIN = {"origin": "https://testserver"}


@pytest.fixture
def settings(tmp_path):
    s = Settings(data_dir=tmp_path / "data", public_url="https://testserver", cookie_secure=True, node_name="srv-test")
    base = tmp_path / "base.qcow2"
    disks.create_base(base, "64M")
    VersionedVM.init(s.repos_dir / "demo", "demo", "init", hypervisor="simulation", disk=base)
    return s


def client_as(settings, role, username=None):
    client = TestClient(create_app(settings), base_url="https://testserver", follow_redirects=False)
    activate(client, settings, username=username or role, role=role)
    return client


def server_audit(settings):
    return [json.loads(line) for line in settings.audit_path.read_text().splitlines()]


def test_sans_session_401(settings):
    client = TestClient(create_app(settings), base_url="https://testserver")
    assert client.get("/api/vms").status_code == 401
    assert client.post("/api/nodes/srv-test/vms/demo/commit", json={"message": "x"}, headers=ORIGIN).status_code == 401


def test_liste_et_detail(settings):
    c = client_as(settings, "lecteur")
    vms = c.get("/api/vms").json()
    assert vms["nodes"] == [{"name": "srv-test", "kind": "local", "status": "en ligne", "vms": 1}]
    assert [v["name"] for v in vms["vms"]] == ["demo"]
    d = c.get("/api/nodes/srv-test/vms/demo").json()
    assert d["branch"] == "main" and d["dirty"] is False and d["hypervisor"] == "simulation"
    assert [x["message"] for x in d["commits"]] == ["Commit initial"]
    assert c.get("/api/nodes/srv-test/vms/inconnue").status_code == 404
    assert c.get("/api/nodes/inconnu/vms/demo").status_code == 404


def test_parcours_dev(settings):
    c = client_as(settings, "dev")
    assert c.post("/api/nodes/srv-test/vms/demo/commit", json={"message": "vide"}, headers=ORIGIN).status_code == 409
    assert c.post("/api/nodes/srv-test/vms/demo/simulate-write", headers=ORIGIN).json()["dirty"] is True

    r = c.post("/api/nodes/srv-test/vms/demo/commit", json={"message": "Installation de nginx"}, headers=ORIGIN)
    assert r.status_code == 200
    commit_id = r.json()["commit"]

    assert c.post("/api/nodes/srv-test/vms/demo/branches", json={"name": "test-maj"}, headers=ORIGIN).status_code == 200
    r = c.post("/api/nodes/srv-test/vms/demo/checkout", json={"rev": "test-maj"}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["branch"] == "test-maj"

    d = c.get("/api/nodes/srv-test/vms/demo").json()
    assert d["branches"] == {"main": commit_id, "test-maj": commit_id}
    layers = c.get(f"/api/nodes/srv-test/vms/demo/commits/{commit_id[:8]}/layers").json()["layers"]
    assert [x["message"] for x in layers] == ["Installation de nginx", "Commit initial"]
    assert all(x["size"] for x in layers)

    entries = c.get("/api/nodes/srv-test/vms/demo/audit").json()["entries"]
    assert entries[0]["action"] == "checkout" and entries[0]["user"] == "dev"


def test_checkout_refuse_puis_force_reserve_admin(settings):
    dev = client_as(settings, "dev")
    dev.post("/api/nodes/srv-test/vms/demo/branches", json={"name": "test"}, headers=ORIGIN)
    dev.post("/api/nodes/srv-test/vms/demo/simulate-write", headers=ORIGIN)

    r = dev.post("/api/nodes/srv-test/vms/demo/checkout", json={"rev": "test"}, headers=ORIGIN)
    assert r.status_code == 409 and "non commités" in r.json()["error"]["message"]

    r = dev.post("/api/nodes/srv-test/vms/demo/checkout", json={"rev": "test", "force": True}, headers=ORIGIN)
    assert r.status_code == 403
    assert server_audit(settings)[-1]["action"] == "checkout --force"
    assert server_audit(settings)[-1]["result"] == "refusé"

    admin = client_as(settings, "admin")
    r = admin.post("/api/nodes/srv-test/vms/demo/checkout", json={"rev": "test", "force": True}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["branch"] == "test" and r.json()["dirty"] is False


def test_lecteur_ne_peut_rien_modifier(settings):
    c = client_as(settings, "lecteur")
    for path, body in [
        ("commit", {"message": "x"}),
        ("checkout", {"rev": "main"}),
        ("branches", {"name": "b"}),
        ("tags", {"name": "t"}),
    ]:
        r = c.post(f"/api/nodes/srv-test/vms/demo/{path}", json=body, headers=ORIGIN)
        assert r.status_code == 403, path
        assert "Lecteur" in r.json()["error"]["message"]
    assert c.post("/api/nodes/srv-test/vms/demo/simulate-write", headers=ORIGIN).status_code == 403


def test_suppression_branche_admin(settings):
    dev = client_as(settings, "dev")
    dev.post("/api/nodes/srv-test/vms/demo/branches", json={"name": "essai"}, headers=ORIGIN)
    assert dev.delete("/api/nodes/srv-test/vms/demo/branches/essai", headers=ORIGIN).status_code == 403
    admin = client_as(settings, "admin")
    assert admin.delete("/api/nodes/srv-test/vms/demo/branches/essai", headers=ORIGIN).status_code == 200
    assert "essai" not in admin.get("/api/nodes/srv-test/vms/demo").json()["branches"]


def test_nom_de_branche_invalide(settings):
    c = client_as(settings, "dev")
    r = c.post("/api/nodes/srv-test/vms/demo/branches", json={"name": "../evil"}, headers=ORIGIN)
    assert r.status_code == 400


def test_origine_etrangere_refusee(settings):
    c = client_as(settings, "dev")
    r = c.post("/api/nodes/srv-test/vms/demo/simulate-write", headers={"origin": "https://malveillant.example"})
    assert r.status_code == 403
    assert c.get("/api/nodes/srv-test/vms/demo").json()["dirty"] is False


def test_interface_recoit_la_session(settings):
    c = client_as(settings, "dev")
    html = c.get("/").text
    assert "loadReal()" in html and '"role": "dev"' in html


def test_demarrer_arreter_par_api(settings):
    lecteur = client_as(settings, "lecteur")
    assert lecteur.post("/api/nodes/srv-test/vms/demo/start", headers=ORIGIN).status_code == 403
    c = client_as(settings, "dev")
    r = c.post("/api/nodes/srv-test/vms/demo/start", headers=ORIGIN)
    assert r.status_code == 200 and r.json()["running"] is True
    assert c.post("/api/nodes/srv-test/vms/demo/start", headers=ORIGIN).status_code == 409
    c.post("/api/nodes/srv-test/vms/demo/simulate-write", headers=ORIGIN)
    r = c.post("/api/nodes/srv-test/vms/demo/commit", json={"message": "x"}, headers=ORIGIN)
    assert r.status_code == 409 and "arrêtez la VM" in r.json()["error"]["message"]
    r = c.post("/api/nodes/srv-test/vms/demo/stop", json={}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["running"] is False


def test_progression_transfert_au_repos(settings):
    c = client_as(settings, "lecteur")
    assert c.get("/api/nodes/srv-test/vms/demo/transfer").json() == {"active": False}
    anonyme = TestClient(create_app(settings), base_url="https://testserver")
    assert anonyme.get("/api/nodes/srv-test/vms/demo/transfer").status_code == 401
