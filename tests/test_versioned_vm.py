"""Tests de la couche disques avec de vrais fichiers qcow2 (qemu-img) et l'hyperviseur simulé."""

import fcntl
import json
import os
import shutil
import subprocess

import pytest

from vmhub import disks
from vmhub.errors import OperationRefusedError, VMHubError
from vmhub.versioned_vm import VersionedVM

pytestmark = pytest.mark.skipif(
    not (shutil.which("qemu-img") and shutil.which("qemu-io")), reason="qemu-img et qemu-io sont nécessaires"
)


def write(disk, pattern=0xAB, offset=0):
    """Écrit 64 Kio dans un disque, comme le ferait la VM."""
    subprocess.run(["qemu-io", "-c", f"write -P {pattern} {offset} 64k", str(disk)], check=True, capture_output=True)


def contains(disk, pattern=0xAB, offset=0):
    r = subprocess.run(
        ["qemu-io", "-r", "-c", f"read -P {pattern} {offset} 64k", str(disk)], capture_output=True, text=True
    )
    return r.returncode == 0 and "Pattern verification failed" not in (r.stdout + r.stderr)


@pytest.fixture
def vmv(tmp_path):
    base = tmp_path / "images" / "debian-lab.qcow2"
    disks.create_base(base, "64M")
    vmv, _ = VersionedVM.init(tmp_path / "repo", "debian-lab", "alice", hypervisor="simulation", disk=base)
    return vmv


def audit(vmv):
    return [json.loads(line) for line in (vmv.repo.git_dir / "logs" / "audit.jsonl").read_text().splitlines()]


# ---------------------------------------------------------------- init


def test_init_importe_le_disque(vmv, tmp_path):
    assert not (tmp_path / "images" / "debian-lab.qcow2").exists()  # déplacé dans le dépôt
    (first,) = vmv.repo.log()
    obj = vmv.object_path(first.id)
    assert obj.is_file() and not obj.stat().st_mode & 0o222  # lecture seule
    active = vmv.active_disk()
    assert active.name == "main.qcow2"
    assert disks.info(active).backing.resolve() == obj.resolve()
    assert vmv.hv.get_disk("debian-lab") == active.resolve()
    assert audit(vmv)[-1]["action"] == "init"


def test_init_disque_introuvable_nettoie(tmp_path):
    with pytest.raises(VMHubError):
        VersionedVM.init(tmp_path / "repo", "vm", "alice", hypervisor="simulation", disk=tmp_path / "absent.qcow2")
    assert not (tmp_path / "repo" / ".vmgit").exists()


def test_init_hyperviseur_inconnu(tmp_path):
    with pytest.raises(VMHubError):
        VersionedVM.init(tmp_path / "repo", "vm", "alice", hypervisor="hyperv")


# ---------------------------------------------------------------- commit


def test_commit_sans_changement_refuse(vmv):
    with pytest.raises(OperationRefusedError, match="rien à commiter"):
        vmv.commit("vide", "alice")
    assert audit(vmv)[-1]["result"] == "refusé"


def test_commit(vmv):
    write(vmv.active_disk())
    assert vmv.status().dirty
    c = vmv.commit("Installation de nginx", "alice")
    obj = vmv.object_path(c.id)
    assert not obj.stat().st_mode & 0o222
    assert contains(obj)
    assert disks.info(vmv.active_disk()).backing.resolve() == obj.resolve()
    assert not vmv.status().dirty
    assert [x.message for x in vmv.repo.log()] == ["Installation de nginx", "Commit initial"]
    assert audit(vmv)[-1] | {"ts": None} == {
        "ts": None,
        "user": "alice",
        "action": "commit",
        "result": "ok",
        "vm": "debian-lab",
        "commit": c.id[:8],
    }


def test_commit_vm_allumee_refuse(vmv):
    write(vmv.active_disk())
    vmv.hv.set_running("debian-lab", True)
    with pytest.raises(OperationRefusedError, match="arrêtez la VM"):
        vmv.commit("x", "alice")
    assert vmv.status().dirty  # rien n'a bougé


def test_commit_message_vide(vmv):
    with pytest.raises(OperationRefusedError):
        vmv.commit("  ", "alice")


# ---------------------------------------------------------------- branches et checkout


def test_branches_isolees(vmv):
    vmv.create_branch("test-maj", "alice")
    assert (vmv.worktree / "test-maj.qcow2").is_file()

    vmv.checkout("test-maj", "alice")
    assert vmv.hv.get_disk("debian-lab").name == "test-maj.qcow2"
    write(vmv.active_disk(), pattern=0xCD)
    vmv.commit("Mise à jour risquée", "bob")

    vmv.checkout("main", "alice")
    assert vmv.hv.get_disk("debian-lab").name == "main.qcow2"
    assert not contains(vmv.active_disk(), 0xCD)  # main ne voit pas les changements de test-maj

    vmv.checkout("test-maj", "alice")
    assert contains(vmv.active_disk(), 0xCD)


def test_checkout_refuse_changements_non_commites(vmv):
    vmv.create_branch("test", "alice")
    write(vmv.active_disk())
    with pytest.raises(OperationRefusedError, match="changements non commités"):
        vmv.checkout("test", "bob")
    assert vmv.repo.current_branch() == "main"
    entry = audit(vmv)[-1]
    assert entry["action"] == "checkout" and entry["result"] == "refusé" and entry["user"] == "bob"


def test_checkout_force_abandonne_les_changements(vmv):
    vmv.create_branch("test", "alice")
    write(vmv.active_disk())
    vmv.checkout("test", "alice", force=True)
    assert vmv.repo.current_branch() == "test"
    assert not disks.has_changes(vmv.worktree / "main.qcow2")  # changements abandonnés


def test_checkout_meme_branche_refuse(vmv):
    with pytest.raises(OperationRefusedError, match="déjà sur la branche"):
        vmv.checkout("main", "alice")


def test_checkout_force_meme_branche_abandonne_les_changements(vmv):
    head = vmv.repo.head_commit()
    write(vmv.active_disk())
    assert vmv.status().dirty
    vmv.checkout("main", "bob", force=True)
    assert vmv.repo.current_branch() == "main" and vmv.repo.head_commit() == head
    assert not vmv.status().dirty
    assert vmv.hv.get_disk("debian-lab") == vmv.active_disk().resolve()
    entry = audit(vmv)[-1]
    assert entry["action"] == "checkout" and entry["result"] == "ok" and entry["reset"] is True
    assert vmv.fsck() == []


def test_checkout_force_meme_branche_vm_allumee_refuse(vmv):
    write(vmv.active_disk())
    vmv.hv.set_running("debian-lab", True)
    with pytest.raises(OperationRefusedError, match="arrêtez la VM"):
        vmv.checkout("main", "alice", force=True)
    assert vmv.status().dirty


def test_checkout_vm_allumee_refuse(vmv):
    vmv.create_branch("test", "alice")
    vmv.hv.set_running("debian-lab", True)
    with pytest.raises(OperationRefusedError, match="arrêtez la VM"):
        vmv.checkout("test", "alice")


def test_checkout_commit_detache(vmv):
    first = vmv.repo.head_commit()
    write(vmv.active_disk())
    vmv.commit("deux", "alice")
    vmv.checkout(first[:8], "alice")
    assert vmv.repo.current_branch() is None
    assert vmv.active_disk().name == "HEAD.qcow2"
    assert not contains(vmv.active_disk())
    vmv.checkout("main", "alice")
    assert not (vmv.worktree / "HEAD.qcow2").exists()
    assert contains(vmv.active_disk())


def test_suppression_branche(vmv):
    vmv.create_branch("essai", "alice")
    vmv.delete_branch("essai", "alice")
    assert not (vmv.worktree / "essai.qcow2").exists()


def test_verrou(vmv):
    write(vmv.active_disk())
    fd = os.open(vmv.repo.git_dir / "lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        with pytest.raises(OperationRefusedError, match="autre opération"):
            vmv.commit("x", "alice")
    finally:
        os.close(fd)
    vmv.commit("x", "alice")


# ---------------------------------------------------------------- fsck


def test_fsck_sain(vmv):
    write(vmv.active_disk())
    vmv.commit("deux", "alice")
    vmv.create_branch("test", "alice")
    assert vmv.fsck() == []


def test_fsck_detecte_les_problemes(vmv):
    write(vmv.active_disk())
    c = vmv.commit("deux", "alice")
    obj = vmv.object_path(c.id)
    obj.chmod(0o644)
    problems = vmv.fsck()
    assert any("modifiable" in p for p in problems)

    obj.unlink()
    problems = vmv.fsck()
    assert any("disque manquant" in p for p in problems)
    assert any("branche main" in p for p in problems)


# ---------------------------------------------------------------- cycle de vie


def test_demarrer_arreter(vmv):
    write(vmv.active_disk())
    vmv.start("alice")
    assert vmv.status().running
    with pytest.raises(OperationRefusedError, match="déjà en marche"):
        vmv.start("alice")
    with pytest.raises(OperationRefusedError, match="arrêtez la VM"):
        vmv.commit("pendant que la VM tourne", "alice")
    vmv.stop("alice")
    with pytest.raises(OperationRefusedError, match="déjà arrêtée"):
        vmv.stop("alice")
    vmv.commit("VM arrêtée", "alice")
    actions = [(e["action"], e["result"]) for e in audit(vmv)]
    assert ("start", "ok") in actions and ("start", "refusé") in actions and ("stop", "ok") in actions


# ---------------------------------------------------------------- commit à chaud


def test_commit_a_chaud(vmv):
    vmv.start("alice")
    write(vmv.active_disk(), 0x11)
    with pytest.raises(OperationRefusedError, match="--live"):
        vmv.commit("sans --live", "alice")

    c1 = vmv.commit("à chaud 1", "alice", live=True)
    assert vmv.status().running  # la VM n'a pas été arrêtée
    assert vmv.active_disk().name.startswith("main.") and vmv.active_disk().name != "main.qcow2"
    assert vmv.hv.get_disk("debian-lab") == vmv.active_disk().resolve()
    assert not vmv.status().dirty
    assert contains(vmv.object_path(c1.id), 0x11)

    write(vmv.active_disk(), 0x22, offset=1 << 20)
    vmv.commit("à chaud 2", "alice", live=True)
    with pytest.raises(OperationRefusedError, match="rien à commiter"):
        vmv.commit("vide", "alice", live=True)

    # à l'arrêt, la chaîne est remise en forme : disque actif au nom normal, parents = objets figés
    vmv.stop("alice")
    assert vmv.active_disk().name == "main.qcow2"
    assert vmv.hv.get_disk("debian-lab").name == "main.qcow2"
    assert sorted(p.name for p in vmv.worktree.glob("main*")) == ["main.qcow2"]
    for layer in disks.chain(vmv.active_disk())[1:]:
        assert layer.path.parent == vmv.objects.resolve() or layer.path.parent == vmv.objects
    assert vmv.fsck() == []
    assert [x.message for x in vmv.repo.log()] == ["à chaud 2", "à chaud 1", "Commit initial"]
    assert contains(vmv.active_disk(), 0x11) and contains(vmv.active_disk(), 0x22, offset=1 << 20)

    # et tout continue normalement ensuite
    vmv.create_branch("apres", "alice")
    vmv.checkout("apres", "alice")
    assert contains(vmv.active_disk(), 0x22, offset=1 << 20)


def test_commit_a_chaud_lien_refuse_copie_le_disque(vmv, monkeypatch):
    # disque de la VM en marche au nom de libvirt-qemu : le noyau refuse le lien physique à l'Agent
    import vmhub.versioned_vm as vv

    def refuse(src, dst):
        raise PermissionError(1, "Operation not permitted")

    vmv.start("alice")
    write(vmv.active_disk(), 0x33)
    monkeypatch.setattr(vv.os, "link", refuse)
    c = vmv.commit("à chaud sans lien", "alice", live=True)
    obj = vmv.object_path(c.id)
    assert contains(obj, 0x33) and not list(vmv.objects.glob("*.part"))
    vmv.stop("alice")
    assert vmv.fsck() == [] and contains(vmv.active_disk(), 0x33)
    assert not list(vmv.worktree.glob("*.objet"))  # repère de copie retiré à la remise en forme


def test_commit_a_chaud_vm_arretee_fait_un_commit_normal(vmv):
    write(vmv.active_disk())
    c = vmv.commit("normal", "alice", live=True)
    assert vmv.active_disk().name == "main.qcow2"
    assert contains(vmv.object_path(c.id))


def test_diff_sans_libguestfs_erreur_claire(vmv):
    pytest.importorskip("pytest")
    try:
        import guestfs  # noqa: F401
    except ImportError:
        from vmhub.diffing import DiffUnavailableError

        with pytest.raises(DiffUnavailableError, match="libguestfs"):
            vmv.diff()
    else:
        pytest.skip("libguestfs présent : couvert par tests/test_diff.py")
