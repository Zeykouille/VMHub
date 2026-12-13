"""Création d'une VM depuis un modèle, suppression, catalogue de modèles (hyperviseur simulé, vrais qcow2)."""

import io
import json
import shutil
import xml.etree.ElementTree as ET

import pytest

from tests.test_api import ORIGIN, client_as, server_audit, settings  # noqa: F401  (fixture)
from vmhub import disks, templates
from vmhub.errors import CorruptObjectError, InvalidRefNameError, OperationRefusedError, RefNotFoundError
from vmhub.nodes import LocalNode
from vmhub.provision import authorized_keys, domain_xml, seed_files

pytestmark = pytest.mark.skipif(not shutil.which("qemu-img"), reason="qemu-img est nécessaire")

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExempleDeCleSSHPubliquePourLesTests vous@poste"


@pytest.fixture(autouse=True)
def simulation(monkeypatch):
    monkeypatch.setenv("VMHUB_HYPERVISOR", "simulation")


def add_template(agent_dir, name="mini"):
    tdir = agent_dir / "templates"
    disks.create_base(tdir / f"{name}.qcow2", "64M")
    (tdir / f"{name}.json").write_text(json.dumps({"label": "Mini", "user": "ubuntu", "checksum": "sha256:abc"}))


@pytest.fixture
def node(tmp_path):
    add_template(tmp_path)
    return LocalNode("node-01", tmp_path / "repos", hypervisor="simulation")


# ------------------------------------------------------------------ création


def test_creation_versionnee(node, tmp_path):
    r = node.create_vm("web-1", "mini", "alice", vcpus=2, memory_mb=2048, disk_gb=3)
    assert r["name"] == "web-1" and r["branch"] == "main" and r["dirty"] is False and r["running"] is False
    assert r["template"] == "mini" and r["user"] == "ubuntu" and len(r["commit"]) == 64
    assert node.vm_names() == ["web-1"]
    # compte de connexion du modèle, retenu dans le dépôt et renvoyé avec l'état de la VM
    assert node.summary("web-1")["account"] == "ubuntu"
    vmv = node.vm("web-1")
    assert disks.info(vmv.object_path(r["commit"])).virtual_size == 3 << 30  # disque agrandi
    assert disks.info(vmv.active_disk()).backing is not None  # disque actif posé sur le commit initial
    actions = [e["action"] for e in vmv.audit.tail(10)]
    assert "init" in actions and "creation" in actions
    assert not list((tmp_path / "tmp").glob("*"))  # aucun reste dans le dossier temporaire


def test_creation_et_demarrage(node):
    assert node.create_vm("web-2", "mini", "alice", disk_gb=2, start=True)["running"] is True


@pytest.mark.parametrize(
    "kwargs, error, message",
    [
        ({"name": "Mauvais nom!", "template": "mini"}, InvalidRefNameError, "nom de VM"),
        ({"name": "vm", "template": "inconnu"}, RefNotFoundError, "modèle absent"),
        ({"name": "vm", "template": "../mini"}, RefNotFoundError, "modèle absent"),
        ({"name": "vm", "template": "mini", "network": "autre"}, RefNotFoundError, "réseau inconnu"),
        ({"name": "vm", "template": "mini", "vcpus": 64}, InvalidRefNameError, "vCPU"),
        ({"name": "vm", "template": "mini", "memory_mb": 64}, InvalidRefNameError, "mémoire"),
        ({"name": "vm", "template": "mini", "disk_gb": 999}, InvalidRefNameError, "disque"),
        ({"name": "vm", "template": "mini", "ssh_key": "pas une clé"}, InvalidRefNameError, "clé SSH"),
    ],
)
def test_creation_refusee(node, kwargs, error, message):
    with pytest.raises(error, match=message):
        node.create_vm(author="alice", **{"disk_gb": 2, **kwargs})
    assert node.vm_names() == []


def test_creation_doublon_et_reseau_arrete(node):
    node.create_vm("web-1", "mini", "alice", disk_gb=2)
    with pytest.raises(OperationRefusedError, match="existe déjà"):
        node.create_vm("web-1", "mini", "alice", disk_gb=2)
    node.set_network_active("default", False)
    with pytest.raises(OperationRefusedError, match="arrêté"):
        node.create_vm("web-2", "mini", "alice", disk_gb=2)


# ------------------------------------------------------------------ suppression


def test_suppression(node):
    node.create_vm("web-1", "mini", "alice", disk_gb=2, start=True)
    with pytest.raises(OperationRefusedError, match="en marche"):
        node.delete_vm("web-1", "alice")
    assert node.delete_vm("web-1", "alice", force=True) == {"deleted": "web-1", "node": "node-01"}
    assert node.vm_names() == [] and not (node.repos_dir / "web-1").exists()
    with pytest.raises(RefNotFoundError):
        node.delete_vm("web-1", "alice")


# ------------------------------------------------------------------ cloud-init, définition libvirt


def test_cles_ssh_et_cloud_init(tmp_path):
    (tmp_path / "authorized_keys").write_text(KEY + "\n# commentaire\npas une clé\n")
    keys = authorized_keys(tmp_path, KEY.replace("vous@poste", "autre@poste"))
    assert len(keys) == 2
    files = seed_files("web-1", keys)
    assert files["meta-data"].startswith("instance-id: web-1-") and "local-hostname: web-1" in files["meta-data"]
    assert files["user-data"].startswith("#cloud-config\nhostname: web-1\n") and KEY in files["user-data"]
    assert 'name: "en*"' in files["network-config"] and "macaddress" not in files["network-config"]


def test_definition_libvirt(tmp_path):
    root = ET.fromstring(domain_xml("web-1", 2, 2048, tmp_path / "d.qcow2", "tp"))
    assert root.findtext("name") == "web-1" and root.findtext("vcpu") == "2"
    assert root.find("features/pmu").get("state") == "off"
    assert root.find("devices/graphics").get("listen") == "127.0.0.1"
    assert root.find("devices/interface/source").get("network") == "tp"
    assert root.find("devices/disk/target").get("bus") == "virtio"


# ------------------------------------------------------------------ catalogue de modèles


def test_liste_des_modeles(node):
    [t] = node.list_templates()
    assert t["node"] == "node-01" and t["name"] == "mini" and t["label"] == "Mini" and t["size"] == 64 << 20


def test_empreinte_publiee():
    sums = "aaa  autre.img\nBBB *ubuntu.img\n"
    assert templates.expected_checksum(sums, "ubuntu.img") == "bbb"
    with pytest.raises(CorruptObjectError):
        templates.expected_checksum(sums, "absent.img")


def test_modele_rejete_si_empreinte_differente(tmp_path, monkeypatch):
    class Reponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def faux_urlopen(req, timeout=None):
        url = req.full_url
        if url.endswith("SHA256SUMS"):
            return Reponse(b"0000  ubuntu-24.04-minimal-cloudimg-amd64.img\n")
        return Reponse(b"image modifiee")

    monkeypatch.setattr(templates.urllib.request, "urlopen", faux_urlopen)
    with pytest.raises(CorruptObjectError, match="empreinte"):
        templates.fetch_template(tmp_path, "ubuntu-24.04", log=lambda *_: None)
    assert list(tmp_path.iterdir()) == []  # rien n'est gardé
    with pytest.raises(RefNotFoundError):
        templates.fetch_template(tmp_path, "inconnu")


# ------------------------------------------------------------------ API du Server


def test_api_creation_et_suppression(settings):  # noqa: F811
    add_template(settings.data_dir)
    lecteur = client_as(settings, "lecteur", username="lea")
    assert [(t["name"], t["user"]) for t in lecteur.get("/api/templates").json()["templates"]] == [("mini", "ubuntu")]
    body = {"name": "web-1", "template": "mini", "disk_gb": 2, "password": "Azerty-12!"}
    assert lecteur.post("/api/nodes/srv-test/vms", json=body, headers=ORIGIN).status_code == 403
    dev = client_as(settings, "dev", username="dan")
    assert dev.post("/api/nodes/srv-test/vms", json=body, headers=ORIGIN).status_code == 403
    admin = client_as(settings, "admin")
    # mot de passe obligatoire : sans lui, pas de connexion possible par la console
    for missing in ({k: v for k, v in body.items() if k != "password"}, {**body, "password": ""}):
        r = admin.post("/api/nodes/srv-test/vms", json=missing, headers=ORIGIN)
        assert r.status_code == 400 and "obligatoire" in r.json()["error"]["message"]
    r = admin.post("/api/nodes/srv-test/vms", json=body, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["name"] == "web-1" and r.json()["password"] is True
    assert r.json()["account"] == "ubuntu"
    assert "web-1" in [v["name"] for v in admin.get("/api/vms").json()["vms"]]
    assert admin.post("/api/nodes/srv-test/vms", json=body, headers=ORIGIN).status_code == 409
    assert dev.delete("/api/nodes/srv-test/vms/web-1", headers=ORIGIN).status_code == 403
    assert admin.delete("/api/nodes/srv-test/vms/web-1", headers=ORIGIN).json() == {
        "deleted": "web-1",
        "node": "srv-test",
    }
    entries = [(e["action"], e["result"], e.get("user")) for e in server_audit(settings)]
    assert ("vm.creation", "refusé", "lea") in entries and ("vm.creation", "refusé", "dan") in entries
    assert ("vm.creation", "ok", "admin") in entries and ("vm.creation", "erreur", "admin") in entries
    assert ("vm.suppression", "refusé", "dan") in entries and ("vm.suppression", "ok", "admin") in entries
