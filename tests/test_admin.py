"""Tests de l'API d'administration : comptes, sessions, journal, nœuds et garde-fous."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.test_server import PASSWORD, activate, next_code
from vmhub.server.app import Settings, create_app

ORIGIN = {"origin": "https://testserver"}


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, public_url="https://testserver", cookie_secure=True)


@pytest.fixture
def app(settings):
    return create_app(settings)


def client(app):
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


@pytest.fixture
def admin(app, settings):
    c = client(app)
    activate(c, settings, username="chef", role="admin")
    return c


def audit(settings):
    return [json.loads(line) for line in settings.audit_path.read_text().splitlines()]


def test_reserve_aux_admins(app, settings):
    dev = client(app)
    activate(dev, settings, username="bob", role="dev")
    for method, path in [
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/sessions"),
        ("GET", "/api/admin/audit"),
        ("POST", "/api/admin/users/chef/disable"),
    ]:
        assert dev.request(method, path, headers=ORIGIN).status_code == 403, path
    assert audit(settings)[-1]["result"] == "refusé"
    assert client(app).get("/api/admin/users").status_code == 401


def test_liste_des_comptes(admin):
    users = admin.get("/api/admin/users").json()["users"]
    (me,) = users
    assert me["username"] == "chef" and me["is_me"] and me["mfa"] and me["state"] == "actif"
    assert me["recovery_codes_left"] == 8 and me["last_login_at"] and me["last_login_ip"]
    assert "password_hash" not in me and "totp_secret" not in me


def test_creation_compte_et_activation(admin, app, settings):
    r = admin.post("/api/admin/users", json={"username": "Alice", "role": "lecteur"}, headers=ORIGIN)
    assert r.status_code == 200
    link = r.json()["setup_link"]
    assert link.startswith("https://testserver/setup/")
    assert admin.post("/api/admin/users", json={"username": "alice"}, headers=ORIGIN).status_code == 409
    assert admin.post("/api/admin/users", json={"username": "../x"}, headers=ORIGIN).status_code == 400
    # le lien fonctionne pour la nouvelle personne
    new = client(app)
    token = link.rsplit("/", 1)[1]
    assert new.post(f"/setup/{token}", data={"password": PASSWORD, "confirm": PASSWORD}).status_code == 303
    alice = next(u for u in admin.get("/api/admin/users").json()["users"] if u["username"] == "alice")
    assert alice["state"] == "MFA à configurer" and alice["role"] == "lecteur"


def test_garde_fous_sur_soi_meme(admin):
    r = admin.patch("/api/admin/users/chef", json={"role": "dev"}, headers=ORIGIN)
    assert r.status_code == 409 and "propre rôle" in r.json()["error"]["message"]
    assert admin.post("/api/admin/users/chef/disable", headers=ORIGIN).status_code == 409
    assert admin.post("/api/admin/users/chef/reset", headers=ORIGIN).status_code == 409


def test_dernier_admin_protege(admin, app, settings):
    second = client(app)
    activate(second, settings, username="adjoint", role="admin")
    # chef peut rétrograder adjoint (il reste un admin : chef)
    assert admin.patch("/api/admin/users/adjoint", json={"role": "dev"}, headers=ORIGIN).status_code == 200
    # adjoint, désormais dev, a été déconnecté (droits changés)
    assert second.get("/api/admin/users").status_code == 401


def test_changement_de_role_ferme_les_sessions(admin, app, settings):
    bob = client(app)
    activate(bob, settings, username="bob", role="dev")
    assert bob.get("/api/vms").status_code == 200
    assert admin.patch("/api/admin/users/bob", json={"role": "lecteur"}, headers=ORIGIN).status_code == 200
    assert bob.get("/api/vms").status_code == 401


def test_desactivation_et_reactivation(admin, app, settings):
    bob = client(app)
    activate(bob, settings, username="bob", role="dev")
    assert admin.post("/api/admin/users/bob/disable", headers=ORIGIN).status_code == 200
    assert bob.get("/").status_code == 303
    assert bob.post("/login", data={"username": "bob", "password": PASSWORD}).status_code == 401
    assert admin.post("/api/admin/users/bob/enable", headers=ORIGIN).status_code == 200
    assert bob.post("/login", data={"username": "bob", "password": PASSWORD}).status_code == 303


def test_reinitialisation(admin, app, settings):
    bob = client(app)
    activate(bob, settings, username="bob", role="dev")
    r = admin.post("/api/admin/users/bob/reset", headers=ORIGIN)
    assert r.status_code == 200 and "/setup/" in r.json()["setup_link"]
    assert bob.get("/").status_code == 303  # sessions fermées
    users = {u["username"]: u for u in admin.get("/api/admin/users").json()["users"]}
    assert users["bob"]["state"] == "activation en attente" and not users["bob"]["mfa"]


def test_blocage_visible_et_deblocage(admin, app):
    anon = client(app)
    for _ in range(5):
        anon.post("/login", data={"username": "chef", "password": "faux-mot-de-passe"})
    me = admin.get("/api/admin/users").json()["users"][0]
    assert me["blocked"] and me["recent_failures"] == 5
    assert admin.post("/api/admin/users/chef/unblock", headers=ORIGIN).status_code == 200
    assert not admin.get("/api/admin/users").json()["users"][0]["blocked"]


def test_sessions_actives(admin, app, settings):
    bob = client(app)
    secret = activate(bob, settings, username="bob", role="dev")[2]
    bob.post("/logout")
    bob.post("/login", data={"username": "bob", "password": PASSWORD})
    bob.post("/mfa", data={"code": next_code(secret)})
    sessions = admin.get("/api/admin/sessions").json()["sessions"]
    mine = [x for x in sessions if x["is_current"]]
    bobs = [x for x in sessions if x["username"] == "bob"]
    assert len(mine) == 1 and mine[0]["username"] == "chef" and len(bobs) == 1
    assert admin.delete(f"/api/admin/sessions/{mine[0]['id']}", headers=ORIGIN).status_code == 409
    assert admin.delete(f"/api/admin/sessions/{bobs[0]['id']}", headers=ORIGIN).status_code == 200
    assert bob.get("/api/vms").status_code == 401
    assert admin.delete("/api/admin/sessions/0000000000000000", headers=ORIGIN).status_code == 404


def test_journal_filtre(admin, app):
    client(app).post("/login", data={"username": "inconnu", "password": "x"})
    entries = admin.get("/api/admin/audit", params={"result": "refusé"}).json()["entries"]
    assert entries and all(e["result"] == "refusé" for e in entries)
    entries = admin.get("/api/admin/audit", params={"user": "chef", "q": "mfa"}).json()["entries"]
    assert entries and all("mfa" in e["action"] for e in entries)


def test_jeton_enrolement_et_noeuds(admin):
    r = admin.post("/api/admin/nodes/tokens", json={"node": "node-01"}, headers=ORIGIN)
    assert r.status_code == 200 and "vmhub-agent enroll" in r.json()["command"]
    assert admin.post("/api/admin/nodes/tokens", json={"node": "Node 01"}, headers=ORIGIN).status_code == 400
    assert admin.get("/api/admin/nodes").json() == {"nodes": []}
    assert admin.delete("/api/admin/nodes/inconnu", headers=ORIGIN).status_code == 404


def test_actions_journalisees(admin, settings):
    admin.post("/api/admin/users", json={"username": "carol", "role": "dev"}, headers=ORIGIN)
    admin.post("/api/admin/users/carol/disable", headers=ORIGIN)
    actions = [(e["action"], e.get("target")) for e in audit(settings)]
    assert ("admin.compte.creation", "carol") in actions and ("admin.compte.desactivation", "carol") in actions
    assert "/setup/" not in settings.audit_path.read_text()  # le lien d'activation n'est jamais journalisé


def test_suppression_de_compte(admin, app, settings):
    bob = client(app)
    activate(bob, settings, username="bob", role="dev")
    assert admin.delete("/api/admin/users/bob", headers=ORIGIN).status_code == 200
    assert bob.get("/api/vms").status_code == 401  # ses sessions disparaissent avec le compte
    assert bob.post("/login", data={"username": "bob", "password": PASSWORD}).status_code == 401
    assert "bob" not in [u["username"] for u in admin.get("/api/admin/users").json()["users"]]
    assert admin.delete("/api/admin/users/bob", headers=ORIGIN).status_code == 404
    assert any(e["action"] == "admin.compte.suppression" and e["target"] == "bob" for e in audit(settings))
    # le nom est de nouveau libre
    r = admin.post("/api/admin/users", json={"username": "bob", "role": "lecteur"}, headers=ORIGIN)
    assert r.status_code == 200


def test_suppression_garde_fous(admin, app, settings):
    assert admin.delete("/api/admin/users/chef", headers=ORIGIN).status_code == 409  # soi-même
    dev = client(app)
    activate(dev, settings, username="dev", role="dev")
    assert dev.delete("/api/admin/users/chef", headers=ORIGIN).status_code == 403  # réservé aux admins
