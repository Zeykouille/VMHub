import json
import time

import pyotp
import pytest
from fastapi.testclient import TestClient

from vmhub.server import security as sec
from vmhub.server.app import COOKIE, SETUP_TTL, Settings, create_app
from vmhub.server.db import Database

PASSWORD = "un-mot-de-passe-solide"


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, public_url="https://testserver", cookie_secure=True)


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings), base_url="https://testserver", follow_redirects=False)


def new_user(settings, username="alice", role="dev"):
    db = Database(settings.db_path)
    db.init()
    uid = db.create_user(username, role)
    token = sec.new_token()
    db.add_setup_token(uid, sec.token_hash(token), SETUP_TTL)
    return db, uid, token


def activate(client, settings, username="alice", role="dev"):
    """Parcours complet : lien d'activation, mot de passe, QR code, codes de secours."""
    db, uid, token = new_user(settings, username, role)
    r = client.post(f"/setup/{token}", data={"password": PASSWORD, "confirm": PASSWORD})
    assert r.status_code == 303 and r.headers["location"] == "/mfa/setup"
    assert client.get("/mfa/setup").status_code == 200
    secret = db.user_by_id(uid)["totp_secret"]
    r = client.post("/mfa/setup", data={"code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200
    codes = [c.split("<")[0] for c in r.text.split("<code>")[1:]]
    assert len(codes) == 8
    return db, uid, secret, codes


def audit(settings):
    return [json.loads(line) for line in settings.audit_path.read_text().splitlines()]


def login(client, username="alice", password=PASSWORD):
    return client.post("/login", data={"username": username, "password": password})


def next_code(secret):
    """Code de la période suivante, pour ne pas réutiliser le code déjà accepté."""
    return pyotp.TOTP(secret).at(time.time() + 30)


# ---------------------------------------------------------------- accès


def test_page_protegee(client):
    r = client.get("/")
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_en_tetes_de_securite(client):
    r = client.get("/login")
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["referrer-policy"] == "same-origin"  # no-referrer ferait envoyer « Origin: null »


def test_healthz(client):
    assert client.get("/healthz").json() == {"status": "ok"}


# ---------------------------------------------------------------- activation


def test_parcours_activation_complet(client, settings):
    db, uid, secret, codes = activate(client, settings)
    r = client.get("/")
    assert r.status_code == 200
    assert 'window.VMHUB_SESSION = {"user": "alice", "role": "dev"}' in r.text
    cookie = r.request.headers.get("cookie", "")
    assert COOKIE in cookie
    user = db.user_by_id(uid)
    assert user["totp_enabled"] == 1 and user["password_hash"].startswith("scrypt$")
    assert PASSWORD not in settings.audit_path.read_text()


def test_page_console_plein_ecran(client, settings):
    r = client.get("/console/node-01/vm-1")
    assert r.status_code == 303 and r.headers["location"] == "/login"
    activate(client, settings)
    r = client.get("/console/node-01/vm-1")
    assert r.status_code == 200 and "/static/novnc/core/rfb.js" in r.text
    assert "/static/clavier.js" in r.text and 'id="text"' in r.text


def test_module_clavier_de_la_console(client):
    # module JavaScript de saisie de texte (indépendante du clavier) : servi par le Server, même origine
    r = client.get("/static/clavier.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert "export function typeText" in r.text and "XK_SHIFT_L" in r.text


def test_lien_activation_usage_unique(client, settings):
    _, _, token = new_user(settings)
    assert client.post(f"/setup/{token}", data={"password": PASSWORD, "confirm": PASSWORD}).status_code == 303
    assert client.get(f"/setup/{token}").status_code == 404
    assert client.get("/setup/nimporte-quoi").status_code == 404


@pytest.mark.parametrize(
    "password, confirm, message",
    [
        ("court", "court", "12 caractères"),
        (PASSWORD, "autre-chose-long", "ne correspondent pas"),
        ("alice-alice-alice", "alice-alice-alice", "contenir le nom"),
    ],
)
def test_mot_de_passe_refuse(client, settings, password, confirm, message):
    _, _, token = new_user(settings)
    r = client.post(f"/setup/{token}", data={"password": password, "confirm": confirm})
    assert r.status_code == 400 and message in r.text


def test_activation_mfa_code_faux(client, settings):
    _, _, token = new_user(settings)
    client.post(f"/setup/{token}", data={"password": PASSWORD, "confirm": PASSWORD})
    client.get("/mfa/setup")
    r = client.post("/mfa/setup", data={"code": "000000"})
    assert r.status_code == 400
    assert client.get("/").headers["location"] == "/mfa"


# ---------------------------------------------------------------- connexion


def test_connexion_avec_mfa(client, settings):
    _, _, secret, _ = activate(client, settings)
    client.post("/logout")
    assert client.get("/").status_code == 303

    r = login(client)
    assert r.headers["location"] == "/mfa"
    assert client.get("/").headers["location"] == "/mfa"  # mot de passe seul : pas d'accès
    r = client.post("/mfa", data={"code": next_code(secret)})
    assert r.headers["location"] == "/"
    assert client.get("/").status_code == 200
    assert [e["action"] for e in audit(settings)][-1] == "login"


def test_code_totp_non_reutilisable(client, settings):
    _, _, secret, _ = activate(client, settings)
    client.post("/logout")
    code = next_code(secret)
    login(client)
    assert client.post("/mfa", data={"code": code}).status_code == 303
    client.post("/logout")
    login(client)
    assert client.post("/mfa", data={"code": code}).status_code == 401


def test_code_de_secours_usage_unique(client, settings):
    _, _, _, codes = activate(client, settings)
    client.post("/logout")
    login(client)
    assert client.post("/mfa", data={"code": codes[0].upper()}).headers["location"] == "/"
    client.post("/logout")
    login(client)
    assert client.post("/mfa", data={"code": codes[0]}).status_code == 401


def test_mauvais_mot_de_passe(client, settings):
    activate(client, settings)
    client.post("/logout")
    r = login(client, password="faux-mot-de-passe")
    assert r.status_code == 401 and "incorrect" in r.text
    r = login(client, username="inconnu")
    assert r.status_code == 401
    refus = [e for e in audit(settings) if e["result"] == "refusé"]
    assert len(refus) == 2


def test_blocage_apres_5_echecs(client, settings):
    activate(client, settings)
    client.post("/logout")
    for _ in range(5):
        assert login(client, password="faux-mot-de-passe").status_code == 401
    r = login(client)  # même avec le bon mot de passe
    assert r.status_code == 429
    assert audit(settings)[-1]["result"] == "bloqué"


def test_deconnexion(client, settings):
    activate(client, settings)
    assert client.get("/").status_code == 200
    client.post("/logout")
    assert client.get("/").status_code == 303


def test_compte_desactive(client, settings):
    db, uid, _, _ = activate(client, settings)
    db.update_user(uid, disabled=1)
    assert client.get("/").status_code == 303


def test_origine_etrangere_refusee(client, settings):
    activate(client, settings)
    r = client.post("/logout", headers={"origin": "https://site-malveillant.example"})
    assert r.status_code == 403
    assert client.get("/").status_code == 200  # toujours connecté


# ---------------------------------------------------------------- primitives


def test_hash_mot_de_passe():
    h = sec.hash_password("abc")
    assert sec.verify_password("abc", h)
    assert not sec.verify_password("abd", h)
    assert not sec.verify_password("abc", None)
    assert h != sec.hash_password("abc")  # sel aléatoire


def test_totp_derive_et_rejeu():
    secret = sec.new_totp_secret()
    now = time.time()
    totp = pyotp.TOTP(secret)
    step = sec.verify_totp(secret, totp.at(now - 30), None, now=now)
    assert step is not None
    assert sec.verify_totp(secret, totp.at(now - 30), step, now=now) is None
    assert sec.verify_totp(secret, "12345", None) is None
