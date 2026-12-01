"""Test d'intégration avec un vrai libvirt et une vraie VM KVM.

Lancé par le job CI « libvirt » (VMHUB_TEST_LIBVIRT=1), en root, sur un runner Linux qui expose
/dev/kvm. La VM n'a pas de système d'exploitation : elle démarre son BIOS et attend, ce qui suffit
pour vérifier que libvirt accepte nos chaînes de disques qcow2 et que commit / checkout modifient
réellement la définition de la VM.
"""

import os
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from vmhub import disks
from vmhub.errors import OperationRefusedError
from vmhub.repository import Repository
from vmhub.versioned_vm import VersionedVM

pytestmark = pytest.mark.skipif(os.environ.get("VMHUB_TEST_LIBVIRT") != "1", reason="nécessite libvirt (job CI dédié)")

WORKDIR = Path(os.environ.get("VMHUB_TEST_LIBVIRT_DIR", "/var/lib/libvirt/images/vmhub-test"))


def domain_xml(name: str, disk: Path, kvm: bool) -> str:
    return f"""
<domain type='{"kvm" if kvm else "qemu"}'>
  <name>{name}</name>
  <memory unit='MiB'>64</memory>
  <vcpu>1</vcpu>
  <os><type arch='x86_64'>hvm</type></os>
  <devices>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2'/>
      <source file='{disk}'/>
      <target dev='vda' bus='virtio'/>
    </disk>
    <serial type='pty'/>
    <graphics type='vnc' listen='127.0.0.1' autoport='yes'/>
  </devices>
</domain>"""


def disk_in_definition(conn, name: str) -> Path:
    import libvirt

    xml = conn.lookupByName(name).XMLDesc(libvirt.VIR_DOMAIN_XML_INACTIVE)
    return Path(ET.fromstring(xml).find("./devices/disk/source").get("file"))


def write(disk: Path, pattern: int) -> None:
    subprocess.run(["qemu-io", "-c", f"write -P {pattern} 0 64k", str(disk)], check=True, capture_output=True)


def contains(disk: Path, pattern: int) -> bool:
    r = subprocess.run(
        ["qemu-io", "-r", "-U", "-c", f"read -P {pattern} 0 64k", str(disk)], capture_output=True, text=True
    )
    return r.returncode == 0 and "Pattern verification failed" not in (r.stdout + r.stderr)


@pytest.fixture
def vm():
    import libvirt

    conn = libvirt.open(os.environ.get("VMHUB_LIBVIRT_URI", "qemu:///system"))
    name = f"vmhub-test-{uuid.uuid4().hex[:6]}"
    root = WORKDIR / name
    root.mkdir(parents=True)
    base = root / "base.qcow2"
    disks.create_base(base, "64M")
    conn.defineXML(domain_xml(name, base, Path("/dev/kvm").exists()))
    yield conn, name, root
    dom = conn.lookupByName(name)
    if dom.isActive():
        dom.destroy()
    dom.undefine()
    shutil.rmtree(root, ignore_errors=True)
    conn.close()


def test_versioning_avec_libvirt(vm):
    conn, name, root = vm
    repo = root / "repo"

    # init : le disque de la vraie VM devient le commit initial, la définition libvirt est modifiée
    vmv, first = VersionedVM.init(repo, name, "ci", hypervisor="libvirt")
    assert disk_in_definition(conn, name) == (repo / ".vmgit" / "worktree" / "main.qcow2").resolve()
    assert not (root / "base.qcow2").exists()

    # la VM démarre réellement sur la chaîne qcow2 ; un commit est alors refusé
    vmv.start("ci")
    assert conn.lookupByName(name).isActive()
    with pytest.raises(OperationRefusedError, match="arrêtez la VM"):
        vmv.commit("pendant le fonctionnement", "ci")
    vmv.stop("ci", force=True)
    assert not conn.lookupByName(name).isActive()

    # commit, branche, checkout : la définition de la VM suit la branche
    write(vmv.active_disk(), 0xAB)
    c = vmv.commit("Installation", "ci")
    vmv.create_branch("test", "ci")
    vmv.checkout("test", "ci")
    assert disk_in_definition(conn, name).name == "test.qcow2"
    write(vmv.active_disk(), 0xCD)
    vmv.commit("Essai sur la branche", "ci")

    # la VM démarre aussi sur la branche (chaîne de 3 disques), puis on revient sur main
    vmv.start("ci")
    assert conn.lookupByName(name).isActive()
    vmv.stop("ci", force=True)
    vmv.checkout("main", "ci")
    assert disk_in_definition(conn, name).name == "main.qcow2"
    assert contains(vmv.active_disk(), 0xAB) and not contains(vmv.active_disk(), 0xCD)

    # changements non commités : checkout refusé, puis forcé
    write(vmv.active_disk(), 0xEF)
    with pytest.raises(OperationRefusedError, match="non commités"):
        vmv.checkout("test", "ci")
    vmv.checkout("test", "ci", force=True)
    assert disk_in_definition(conn, name).name == "test.qcow2"

    # retour sur le commit initial (HEAD détaché), puis vérification complète
    vmv.checkout(first.id[:8], "ci")
    assert disk_in_definition(conn, name).name == "HEAD.qcow2"
    vmv.checkout("main", "ci")
    assert vmv.fsck() == []
    assert [x.message for x in vmv.repo.log()] == ["Installation", "Commit initial"]
    assert c.id in vmv.repo.branches().values()


def live_disk(conn, name: str) -> Path:
    xml = conn.lookupByName(name).XMLDesc(0)
    return Path(ET.fromstring(xml).find("./devices/disk/source").get("file"))


def test_commit_a_chaud_avec_libvirt(vm):
    conn, name, root = vm
    vmv, _ = VersionedVM.init(root / "repo", name, "ci", hypervisor="libvirt")
    write(vmv.active_disk(), 0xAB)  # écrit VM arrêtée : QEMU verrouille le disque pendant qu'elle tourne
    vmv.start("ci")

    # snapshot externe : la VM continue de tourner, sur un nouveau disque
    c = vmv.commit("Commit à chaud", "ci", live=True)
    assert conn.lookupByName(name).isActive()
    assert live_disk(conn, name) == vmv.active_disk().resolve()
    assert vmv.active_disk().name != "main.qcow2"
    assert contains(vmv.object_path(c.id), 0xAB)

    # à l'arrêt, la chaîne est remise en forme et la définition retrouve le disque normal
    vmv.stop("ci", force=True)
    assert disk_in_definition(conn, name).name == "main.qcow2"
    assert vmv.fsck() == []
    vmv.start("ci")  # la VM redémarre sur la chaîne remise en forme
    assert conn.lookupByName(name).isActive()
    vmv.stop("ci", force=True)
    assert [x.message for x in vmv.repo.log()] == ["Commit à chaud", "Commit initial"]


def test_fork_avec_libvirt(vm):
    from vmhub.nodes import LocalNode

    conn, name, root = vm
    repos = root / "repos"
    vmv, _ = VersionedVM.init(repos / name, name, "ci", hypervisor="libvirt")
    write(vmv.active_disk(), 0xAB)
    vmv.commit("Installation", "ci")
    copie = f"{name}-copie"
    try:
        LocalNode("ci", repos, hypervisor="libvirt").fork(name, copie, "HEAD", "ci")
        # une vraie VM libvirt a été créée, avec son propre UUID, sur son propre disque de travail
        assert conn.lookupByName(copie).UUIDString() != conn.lookupByName(name).UUIDString()
        assert disk_in_definition(conn, copie) == (repos / copie / ".vmgit" / "worktree" / "main.qcow2").resolve()
        fork = VersionedVM(Repository(repos / copie))
        assert contains(fork.active_disk(), 0xAB)
        fork.start("ci")  # elle démarre réellement, sur les disques partagés avec la VM d'origine
        assert conn.lookupByName(copie).isActive()
        fork.stop("ci", force=True)
        assert fork.fsck() == []
    finally:
        try:
            dom = conn.lookupByName(copie)
            if dom.isActive():
                dom.destroy()
            dom.undefine()
        except Exception:  # noqa: BLE001 - nettoyage
            pass
