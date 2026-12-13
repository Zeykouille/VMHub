"""Diff du contenu de la VM avec un vrai système de fichiers ext4 (libguestfs).

Lancé dans le job CI « libvirt » (Linux, libguestfs installé). Le disque contient un vrai système
de fichiers : on y fait des changements comme le ferait la VM, puis on vérifie ce que voit `diff`.
"""

import os

import pytest

guestfs = pytest.importorskip("guestfs", reason="libguestfs nécessaire (job CI « libvirt »)")

from vmhub import disks  # noqa: E402
from vmhub.versioned_vm import VersionedVM  # noqa: E402

pytestmark = pytest.mark.skipif(os.environ.get("VMHUB_TEST_LIBVIRT") != "1", reason="job CI « libvirt »")

NGINX = "\n".join(
    [
        "user www-data;",
        "worker_processes auto;",
        "events {}",
        "http {",
        "    server {",
        "        listen 80;",
        "        root /var/www/html;",
        "    }",
        "}",
        "",
    ]
)


def edit(disk, fn, create_fs=False):
    """Ouvre le disque en écriture (VM arrêtée) et applique `fn(g)`."""
    g = guestfs.GuestFS(python_return_dict=True)
    g.add_drive_opts(str(disk), format="qcow2", readonly=0)
    g.launch()
    if create_fs:
        g.mkfs("ext4", "/dev/sda")
    g.mount("/dev/sda", "/")
    fn(g)
    g.umount_all()
    g.shutdown()
    g.close()


def base_content(g):
    for d in ("/etc/nginx", "/var/www/html", "/usr/bin", "/tmp"):
        g.mkdir_p(d)
    g.write("/etc/hostname", b"debian-lab\n")
    g.write("/etc/nginx/nginx.conf", NGINX.encode())
    g.write("/var/www/html/index.html", b"<h1>Bonjour</h1>\n")
    g.write("/usr/bin/outil", bytes(range(256)) * 16)
    g.write("/tmp/ignore", b"volatil\n")


def changes(g):
    g.write("/etc/nginx/nginx.conf", NGINX.replace("listen 80;", "listen 8O;").encode())  # faute de frappe
    g.write("/etc/site.conf", b"server_name demo;\n")
    g.rm("/var/www/html/index.html")
    g.write("/usr/bin/outil", bytes(reversed(range(256))) * 16)  # même taille, contenu différent
    g.touch("/etc/hostname")  # date changée, contenu identique : ne doit pas apparaître
    g.write("/tmp/ignore", b"autre chose\n")  # dossier exclu


@pytest.fixture
def vmv(tmp_path):
    base = tmp_path / "vm.qcow2"
    disks.create_base(base, "128M")
    edit(base, base_content, create_fs=True)
    vmv, _ = VersionedVM.init(tmp_path / "repo", "debian-lab", "ci", hypervisor="simulation", disk=base)
    return vmv


def by_path(result):
    return {c.path: c for c in result.changes}


def test_diff_copie_de_travail_puis_commit(vmv):
    assert vmv.diff().changes == []  # rien ne change juste après init

    edit(vmv.active_disk(), changes)
    result = vmv.diff()
    found = by_path(result)
    assert set(found) == {"/etc/nginx/nginx.conf", "/etc/site.conf", "/var/www/html/index.html", "/usr/bin/outil"}
    assert found["/etc/site.conf"].kind == "ajouté"
    assert found["/var/www/html/index.html"].kind == "supprimé"
    assert found["/usr/bin/outil"].kind == "modifié" and found["/usr/bin/outil"].patch == []  # binaire
    nginx = found["/etc/nginx/nginx.conf"]
    assert nginx.kind == "modifié" and nginx.added_lines == 1 and nginx.removed_lines == 1
    assert "-        listen 80;" in nginx.patch and "+        listen 8O;" in nginx.patch
    assert result.summary() | {"files_before": 0, "files_after": 0} == {
        "files_before": 0,
        "files_after": 0,
        "ajouté": 1,
        "modifié": 2,
        "supprimé": 1,
    }

    first = vmv.repo.head_commit()
    c = vmv.commit("Configuration cassée", "ci")
    assert vmv.diff().changes == []  # plus de changements non commités
    assert set(by_path(vmv.diff(first, c.id))) == set(found)  # même diff entre les deux commits
    assert by_path(vmv.diff(c.id, first))["/etc/site.conf"].kind == "supprimé"  # sens inverse


def test_diff_masque_les_fichiers_sensibles(vmv):
    edit(vmv.active_disk(), lambda g: g.write("/etc/shadow", b"root:$6$sel$hacheSecret:20000:0:99999:7:::\n"))
    first = vmv.repo.head_commit()
    c = vmv.commit("mot de passe", "ci")
    edit(vmv.active_disk(), lambda g: g.write("/etc/shadow", b"root:$6$sel$autreHache:20001:0:99999:7:::\n"))
    shadow = by_path(vmv.diff())["/etc/shadow"]
    assert shadow.kind == "modifié" and shadow.sensitive and shadow.patch == [] and shadow.added_lines is None
    assert by_path(vmv.diff(first, c.id))["/etc/shadow"].sensitive  # ajouté : signalé, jamais lu


def test_diff_sans_detail(vmv):
    edit(vmv.active_disk(), changes)
    nginx = by_path(vmv.diff(with_patch=False))["/etc/nginx/nginx.conf"]
    assert nginx.patch == [] and nginx.added_lines is None


def test_diff_meme_taille_meme_seconde(vmv):
    """Réécriture de même taille dans la même seconde : seule la date à la nanoseconde la révèle."""

    def same_second(g):
        st = g.statns("/etc/nginx/nginx.conf")
        g.write("/etc/nginx/nginx.conf", NGINX.replace("listen 80;", "listen 81;").encode())
        nsec = st["st_mtime_nsec"] + 1 if st["st_mtime_nsec"] < 999_999_999 else st["st_mtime_nsec"] - 1
        g.utimens("/etc/nginx/nginx.conf", st["st_atime_sec"], st["st_atime_nsec"], st["st_mtime_sec"], nsec)

    edit(vmv.active_disk(), same_second)
    nginx = by_path(vmv.diff())["/etc/nginx/nginx.conf"]
    assert nginx.kind == "modifié" and "+        listen 81;" in nginx.patch
