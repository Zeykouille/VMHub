"""push / pull / fork entre deux nœuds locaux (hyperviseur simulé, vrais disques qcow2)."""

import shutil
import subprocess

import pytest

from vmhub import disks
from vmhub.errors import InvalidRefNameError, OperationRefusedError
from vmhub.nodes import LocalNode
from vmhub.transfer import clone, transfer
from vmhub.versioned_vm import VersionedVM

pytestmark = pytest.mark.skipif(not shutil.which("qemu-io"), reason="qemu-img et qemu-io sont nécessaires")


def write(disk, pattern, offset=0):
    subprocess.run(["qemu-io", "-c", f"write -P {pattern} {offset} 64k", str(disk)], check=True, capture_output=True)


def contains(disk, pattern, offset=0):
    r = subprocess.run(
        ["qemu-io", "-r", "-c", f"read -P {pattern} {offset} 64k", str(disk)], capture_output=True, text=True
    )
    return r.returncode == 0 and "Pattern verification failed" not in (r.stdout + r.stderr)


@pytest.fixture
def nodes(tmp_path):
    a = LocalNode("node-01", tmp_path / "a", hypervisor="simulation")
    b = LocalNode("node-02", tmp_path / "b", hypervisor="simulation")
    base = tmp_path / "web.qcow2"
    disks.create_base(base, "64M")
    vmv, _ = VersionedVM.init(a.repos_dir / "web", "web", "alice", hypervisor="simulation", disk=base)
    write(vmv.active_disk(), 0x11)
    vmv.commit("nginx", "alice")
    write(vmv.active_disk(), 0x22, 1 << 20)
    vmv.commit("site", "alice")
    return a, b, vmv


def test_push_complet_puis_incremental(nodes, tmp_path):
    a, b, src = nodes
    r = transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    assert (r["layers_total"], r["layers_sent"]) == (3, 3) and r["bytes_sent"] > 0
    dst = b.vm("web")
    assert dst.hv.exists("web") and not dst.hv.is_running("web")
    assert dst.repo.branches()["main"] == src.repo.branches()["main"]
    assert contains(dst.active_disk(), 0x11) and contains(dst.active_disk(), 0x22, 1 << 20)
    assert dst.fsck() == []
    # les disques reçus pointent sur les objets du nœud de destination, pas sur ceux d'origine
    for layer in disks.chain(dst.active_disk())[1:]:
        assert str(b.repos_dir) in str(layer.path)

    # un nouveau commit : seule la nouvelle couche est envoyée
    write(src.active_disk(), 0x33, 2 << 20)
    src.commit("correctif", "alice")
    r = transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    assert (r["layers_total"], r["layers_sent"]) == (4, 1)
    assert contains(b.vm("web").active_disk(), 0x33, 2 << 20)

    # rien de nouveau : rien n'est envoyé
    assert transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)["layers_sent"] == 0


def test_pull_dans_l_autre_sens(nodes, tmp_path):
    a, b, _ = nodes
    transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    dst = b.vm("web")
    write(dst.active_disk(), 0x44, 3 << 20)
    dst.commit("modifié sur node-02", "bob")
    r = transfer(b, a, "web", "main", "bob", tmp_dir=tmp_path)  # pull depuis node-02
    assert r["layers_sent"] == 1
    assert contains(a.vm("web").active_disk(), 0x44, 3 << 20)


def test_refus_si_divergence_sauf_force(nodes, tmp_path):
    a, b, src = nodes
    transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    dst = b.vm("web")
    write(dst.active_disk(), 0x55, 4 << 20)
    dst.commit("divergence sur node-02", "bob")
    write(src.active_disk(), 0x66, 5 << 20)
    src.commit("divergence sur node-01", "alice")
    with pytest.raises(OperationRefusedError, match="sans forcer"):
        transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    transfer(a, b, "web", "main", "admin", force=True, tmp_dir=tmp_path)
    assert b.vm("web").repo.branches()["main"] == src.repo.branches()["main"]


def test_refus_si_vm_en_marche_ou_changements(nodes, tmp_path):
    a, b, src = nodes
    transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    write(src.active_disk(), 0x77, 6 << 20)
    src.commit("nouveau", "alice")
    dst = b.vm("web")
    dst.start("bob")
    with pytest.raises(OperationRefusedError, match="arrêtez la VM"):
        transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    dst.stop("bob")
    write(dst.active_disk(), 0x88, 7 << 20)
    with pytest.raises(OperationRefusedError, match="non commités"):
        transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)


def test_push_d_une_autre_branche(nodes, tmp_path):
    a, b, src = nodes
    src.create_branch("test", "alice")
    src.checkout("test", "alice")
    write(src.active_disk(), 0x99, 8 << 20)
    src.commit("essai", "alice")
    transfer(a, b, "web", "test", "alice", tmp_dir=tmp_path)
    dst = b.vm("web")
    assert dst.repo.current_branch() == "test" and contains(dst.active_disk(), 0x99, 8 << 20)
    with pytest.raises(OperationRefusedError, match="branche"):
        transfer(a, b, "web", dst.repo.branches()["test"][:8], "alice", tmp_dir=tmp_path)


def test_fork_instantane(nodes):
    a, _, src = nodes
    head = src.repo.head_commit()
    r = a.fork("web", "web-etudiant-1", "main", "alice")
    assert r["name"] == "web-etudiant-1" and r["branch"] == "main" and r["head"] == head
    fork = a.vm("web-etudiant-1")
    assert contains(fork.active_disk(), 0x22, 1 << 20)
    # mêmes fichiers (liens physiques) : aucune copie
    obj = fork.object_path(head)
    assert obj.stat().st_ino == src.object_path(head).stat().st_ino
    # les deux VM évoluent ensuite séparément
    write(fork.active_disk(), 0xAA, 9 << 20)
    fork.commit("travail de l'étudiant", "etudiant")
    assert not contains(src.active_disk(), 0xAA, 9 << 20)
    assert src.fsck() == [] and fork.fsck() == []
    with pytest.raises(OperationRefusedError, match="existe déjà"):
        a.fork("web", "web-etudiant-1", "main", "alice")
    with pytest.raises(InvalidRefNameError):
        a.fork("web", "../evil", "main", "alice")


def test_fork_lien_refuse_copie_les_disques(nodes, monkeypatch):
    # disques figés laissés à libvirt-qemu après un démarrage : le noyau refuse le lien à l'Agent
    import vmhub.versioned_vm as vv

    def refuse(src, dst):
        raise PermissionError(1, "Operation not permitted")

    a, _, src = nodes
    monkeypatch.setattr(vv.os, "link", refuse)
    head = src.repo.head_commit()
    a.fork("web", "web-copie", "main", "alice")
    fork = a.vm("web-copie")
    obj = fork.object_path(head)
    assert obj.stat().st_ino != src.object_path(head).stat().st_ino and not obj.stat().st_mode & 0o222
    assert contains(fork.active_disk(), 0x22, 1 << 20) and fork.fsck() == []


# --------------------------------------------------------------------------- définition importée (#63)

DOMAIN_WITH_MAC = """<domain type='kvm'><name>demo-web</name><uuid>0b9d1c1e-1111-2222-3333-444455556666</uuid>
<memory unit='MiB'>1024</memory><vcpu>1</vcpu><os><type arch='x86_64'>hvm</type></os><devices>
<disk type='file' device='disk'><driver name='qemu' type='qcow2'/><source file='/autre/noeud/main.qcow2'/>
<backingStore type='file'><source file='/autre/noeud/objet.qcow2'/></backingStore>
<target dev='vda' bus='virtio'/></disk>
<interface type='network'><mac address='52:54:00:60:6c:4f'/><source network='default'/></interface>
</devices></domain>"""


def _macs(xml: str) -> list[str]:
    import xml.etree.ElementTree as ET

    return [m.get("address") for m in ET.fromstring(xml).findall("./devices/interface/mac")]


def test_definition_migration_garde_la_mac(tmp_path):
    from vmhub.hypervisor import prepare_definition

    xml = prepare_definition(DOMAIN_WITH_MAC, "demo-web", tmp_path / "main.qcow2", keep_mac=True)
    assert _macs(xml) == ["52:54:00:60:6c:4f"]
    assert "<uuid>" not in xml and "backingStore" not in xml
    assert str((tmp_path / "main.qcow2").resolve()) in xml


def test_definition_fork_renouvelle_la_mac(tmp_path):
    from vmhub.hypervisor import prepare_definition

    xml = prepare_definition(DOMAIN_WITH_MAC, "demo-web-2", tmp_path / "main.qcow2")
    assert _macs(xml) == []  # libvirt en génère une nouvelle
    assert "<name>demo-web-2</name>" in xml


def test_definition_migration_mac_deja_prise_renouvelee(tmp_path):
    from vmhub.hypervisor import prepare_definition

    xml = prepare_definition(
        DOMAIN_WITH_MAC, "demo-web", tmp_path / "main.qcow2", keep_mac=True, used_macs={"52:54:00:60:6C:4F"}
    )
    assert _macs(xml) == []


def test_reception_garde_la_mac_fork_non(nodes, tmp_path, monkeypatch):
    """push / pull demande de garder la MAC, fork non."""
    from vmhub.hypervisor import SimulatedHypervisor

    calls = []
    original = SimulatedHypervisor.import_definition

    def spy(self, vm, definition, disk, keep_mac=False):
        calls.append((vm, keep_mac))
        return original(self, vm, definition, disk, keep_mac=keep_mac)

    monkeypatch.setattr(SimulatedHypervisor, "import_definition", spy)
    a, b, _ = nodes
    transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path)
    a.fork("web", "web-copie", "main", "alice")
    assert calls == [("web", True), ("web-copie", False)]


# --------------------------------------------------------------------------- clone (#26)


def test_clone_copie_branches_et_tags(nodes, tmp_path):
    a, b, src = nodes
    src.repo.create_tag("v1", "HEAD")
    src.create_branch("test", "alice")
    src.checkout("test", "alice")
    write(src.active_disk(), 0x44, 3 << 20)
    src.commit("essai", "alice")

    r = clone(a, b, "web", "bob", tmp_dir=tmp_path)
    assert r["branch"] == "test" and r["branches"] == ["test", "main"] and r["tags"] == ["v1"]
    assert r["layers_sent"] == 4  # chaque couche ne voyage qu'une fois
    dst = b.vm("web")
    assert dst.repo.branches() == src.repo.branches() and dst.repo.tags() == src.repo.tags()
    assert dst.repo.current_branch() == "test" and dst.hv.exists("web")
    assert contains(dst.active_disk(), 0x44, 3 << 20)
    assert dst.fsck() == []

    with pytest.raises(OperationRefusedError, match="existe déjà"):
        clone(a, b, "web", "bob", tmp_dir=tmp_path)


def test_progression_tenue_a_jour(nodes, tmp_path):
    a, b, _ = nodes
    vues = []

    class Suivi(dict):
        def update(self, *args, **kw):
            super().update(*args, **kw)
            vues.append(dict(self))

    p = Suivi()
    r = transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path, progress=p)
    phases = [v["phase"] for v in vues]
    assert phases[0] == "préparation" and phases[-1] == "finalisation"
    assert "réception" in phases and "envoi" in phases
    assert p["layers_total"] == 3 and p["layer_index"] == 3
    assert p["bytes_done"] == p["bytes_total"] == r["bytes_sent"]
    # pendant la réception, le fichier de la couche en cours est indiqué (l'API en lit la taille)
    assert all(v["layer_file"] for v in vues if v["phase"] == "réception")
    # déjà à jour : aucune couche à envoyer
    p = {}
    transfer(a, b, "web", "main", "alice", tmp_dir=tmp_path, progress=p)
    assert p["layers_total"] == 0 and p["bytes_total"] == 0
