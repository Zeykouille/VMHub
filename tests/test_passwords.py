"""Mots de passe des comptes dans les VM : hachage SHA-512 crypt, /etc/shadow, cloud-init, API."""

import shutil
import subprocess

import pytest

from tests.test_api import ORIGIN, client_as, server_audit, settings  # noqa: F401  (fixture)
from tests.test_provision import add_template
from vmhub.errors import InvalidRefNameError
from vmhub.passwords import hash_password, login_account, set_shadow_password, sha512_crypt
from vmhub.provision import seed_files

PASSWD = """root:x:0:0:root:/root:/bin/bash
daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin
nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin
systemd-network:x:998:998::/:/usr/sbin/nologin
ubuntu:x:1000:1000:Ubuntu:/home/ubuntu:/bin/bash
alice:x:1001:1001::/home/alice:/bin/bash
"""
SHADOW = """root:*:19000:0:99999:7:::
ubuntu:!:19000:0:99999:7:::
alice:$6$x$y:19000:0:99999:7:::
"""


def test_vecteur_de_reference():
    # vecteur de la spécification SHA-crypt (Ulrich Drepper)
    assert sha512_crypt("Hello world!", "saltstring") == (
        "$6$saltstring$svn8UoSVapNtMuq1ukKS4tPQd8iKwSMHWjl/O817G3uBnIFNjnQJuesI68u4OTLiBFdcbYEdFCoEOfaS35inz1"
    )


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl absent")
@pytest.mark.parametrize("password", ["Motdepasse é 42", "x" * 70, "court123"])
def test_identique_a_openssl(password):
    ref = subprocess.run(
        ["openssl", "passwd", "-6", "-salt", "abcdefgh", "-stdin"], input=password, capture_output=True, text=True
    )
    assert sha512_crypt(password, "abcdefgh") == ref.stdout.strip()


def test_hachage_et_regles():
    h1, h2 = hash_password("bonjour123"), hash_password("bonjour123")
    assert h1.startswith("$6$") and h1 != h2  # sel aléatoire
    assert hash_password("a").startswith("$6$")  # pas de longueur minimale
    for bad in ("", "a" * 129, "avec\nretour"):
        with pytest.raises(InvalidRefNameError):
            hash_password(bad)


def test_compte_choisi():
    assert login_account(PASSWD) == "ubuntu"  # premier compte humain
    assert login_account(PASSWD, "root") == "root"
    with pytest.raises(InvalidRefNameError, match="n'existe pas"):
        login_account(PASSWD, "bob")
    with pytest.raises(InvalidRefNameError, match="aucun compte"):
        login_account("root:x:0:0:root:/root:/bin/bash\n")


def test_shadow_modifie_seulement_le_compte():
    h = sha512_crypt("bonjour123", "sel")
    out = set_shadow_password(SHADOW, "ubuntu", h, 20435).splitlines()
    assert out[1] == f"ubuntu:{h}:20435:0:99999:7:::"  # déverrouillé, date du jour
    assert out[0] == SHADOW.splitlines()[0] and out[2] == SHADOW.splitlines()[2]
    with pytest.raises(InvalidRefNameError):
        set_shadow_password(SHADOW, "bob", h, 1)
    with pytest.raises(InvalidRefNameError):
        set_shadow_password(SHADOW, "ubuntu", "en clair", 1)


def test_cloud_init_avec_mot_de_passe():
    h = sha512_crypt("bonjour123", "sel")
    user_data = seed_files("web-1", [], "ubuntu", h)["user-data"]
    assert f"- {{name: ubuntu, password: '{h}', type: hash}}" in user_data
    assert "ssh_pwauth: false" in user_data and "bonjour123" not in user_data
    assert "chpasswd" not in seed_files("web-1", [])["user-data"]


@pytest.mark.skipif(not shutil.which("qemu-img"), reason="qemu-img est nécessaire")
def test_api_mot_de_passe(settings, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VMHUB_HYPERVISOR", "simulation")
    add_template(settings.data_dir)
    admin = client_as(settings, "admin")
    body = {"name": "web-1", "template": "mini", "disk_gb": 2, "password": "secret-console-42"}
    r = admin.post("/api/nodes/srv-test/vms", json=body, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["password"] is True
    trop_long = {**body, "name": "web-2", "password": "a" * 129}
    assert admin.post("/api/nodes/srv-test/vms", json=trop_long, headers=ORIGIN).status_code == 400

    url = "/api/nodes/srv-test/vms/web-1/password"
    lecteur = client_as(settings, "lecteur", username="lea")
    assert lecteur.post(url, json={"password": "secret-console-42"}, headers=ORIGIN).status_code == 403
    dev = client_as(settings, "dev", username="dan")
    r = dev.post(url, json={"password": "secret-console-42"}, headers=ORIGIN)
    assert r.status_code == 409 and "KVM" in r.json()["error"]["message"]  # hyperviseur simulé
    assert dev.post(url, json={"password": ""}, headers=ORIGIN).status_code == 400

    entries = [(e["action"], e["result"], e.get("user")) for e in server_audit(settings)]
    assert ("vm.mot-de-passe", "refusé", "lea") in entries and ("vm.mot-de-passe", "erreur", "dan") in entries
    journaux = "".join(p.read_text() for p in settings.data_dir.rglob("*.log*") if p.is_file())
    journaux += settings.audit_path.read_text()
    assert "secret-console-42" not in journaux
