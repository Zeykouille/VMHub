import json
import os
import shutil
import stat
import subprocess
import sys

import pytest

from vmhub.repository import Repository


def vmgit(*args, cwd=None, env=None):
    """Lance la vraie commande, dans un processus séparé, pour tester les codes de sortie."""
    full_env = {**os.environ, "VMHUB_AUTHOR": "alice", "COLUMNS": "120", **(env or {})}
    return subprocess.run(
        [sys.executable, "-m", "vmhub.cli", *args],
        cwd=cwd,
        env=full_env,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def repo_with_history(tmp_path):
    repo = Repository.init(tmp_path, "debian-lab")
    repo.create_commit("Installation propre", author="alice", timestamp="2026-12-01T10:00:00Z")
    repo.create_branch("test-nginx")
    repo.create_commit("Mise à jour", author="bob", timestamp="2026-12-01T11:00:00Z")
    return repo


def test_aide_liste_les_sous_commandes():
    result = vmgit("--help")
    assert result.returncode == 0
    for command in ("init", "commit", "branch", "checkout", "log", "diff", "tag", "push", "fork", "bisect"):
        assert command in result.stdout


def test_version():
    result = vmgit("--version")
    assert result.returncode == 0
    assert result.stdout.startswith("vmgit ")


needs_qemu = pytest.mark.skipif(not shutil.which("qemu-img"), reason="qemu-img nécessaire")


def make_disk(path):
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(path), "64M"], check=True)
    return path


@needs_qemu
def test_init_puis_branch(tmp_path):
    disk = make_disk(tmp_path / "vm.qcow2")
    result = vmgit("init", "debian-lab", "repo", "--hypervisor", "simulation", "--disk", str(disk), cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Commit initial" in result.stdout
    repo = tmp_path / "repo"
    assert vmgit("branch", "essai", cwd=repo).returncode == 0
    listing = vmgit("branch", cwd=repo).stdout
    assert "* main" in listing and "essai" in listing
    assert "Aucun changement" in vmgit("status", cwd=repo).stdout
    refused = vmgit("commit", "-m", "vide", cwd=repo)
    assert refused.returncode == 1 and "rien à commiter" in refused.stderr
    assert vmgit("checkout", "essai", cwd=repo).returncode == 0
    assert "branche essai" in vmgit("status", cwd=repo).stdout
    assert vmgit("fsck", cwd=repo).returncode == 0
    assert vmgit("branch", "-d", "essai", cwd=repo).returncode == 1  # branche courante


@needs_qemu
def test_init_deux_fois_erreur_claire(tmp_path):
    disk = make_disk(tmp_path / "vm.qcow2")
    vmgit("init", "debian-lab", "--hypervisor", "simulation", "--disk", str(disk), cwd=tmp_path)
    result = vmgit("init", "debian-lab", "--hypervisor", "simulation", "--disk", str(disk), cwd=tmp_path)
    assert result.returncode == 1
    assert "existe déjà" in result.stderr
    assert "Traceback" not in result.stderr


def test_init_libvirt_absent_erreur_claire(tmp_path):
    result = vmgit("init", "debian-lab", "--hypervisor", "inconnu", cwd=tmp_path)
    assert result.returncode == 1
    assert "hyperviseur inconnu" in result.stderr
    assert not (tmp_path / ".vmgit").exists()


def test_hors_depot_erreur_claire(tmp_path):
    result = vmgit("log", cwd=tmp_path)
    assert result.returncode == 1
    assert "aucun dépôt vmgit" in result.stderr


def test_option_C(repo_with_history, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("ailleurs")
    result = vmgit("-C", str(repo_with_history.root), "branch", cwd=elsewhere)
    assert result.returncode == 0
    assert "test-nginx" in result.stdout


def test_log(repo_with_history):
    result = vmgit("log", "--oneline", cwd=repo_with_history.root)
    assert result.returncode == 0
    lines = result.stdout.strip().splitlines()
    assert "(HEAD -> main)" in lines[0]
    assert "Mise à jour" in lines[0]
    assert "test-nginx" in lines[1]

    data = json.loads(vmgit("log", "--json", cwd=repo_with_history.root).stdout)
    assert [c["message"] for c in data] == ["Mise à jour", "Installation propre"]


def test_tag(repo_with_history):
    root = repo_with_history.root
    assert vmgit("tag", "demo-propre", cwd=root).returncode == 0
    assert "demo-propre" in vmgit("tag", cwd=root).stdout
    assert "tag: demo-propre" in vmgit("log", "--oneline", cwd=root).stdout


@pytest.mark.parametrize(
    "args, issue",
    [
        (["bisect"], "#30"),
        (["rewind"], "#29"),
        (["ci"], "#28"),
    ],
)
def test_commandes_pas_encore_implementees(repo_with_history, args, issue):
    result = vmgit(*args, cwd=repo_with_history.root)
    assert result.returncode == 3
    assert issue in result.stderr


def test_sous_commande_externe(tmp_path):
    script = tmp_path / "vmgit-bonjour"
    script.write_text('#!/bin/sh\necho "bonjour $*"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    result = vmgit("bonjour", "le", "monde", env=env)
    assert result.returncode == 0
    assert result.stdout.strip() == "bonjour le monde"


def test_commande_inconnue(tmp_path):
    result = vmgit("nexistepas", cwd=tmp_path)
    assert result.returncode == 2


@needs_qemu
def test_remote_push_pull_fork(tmp_path):
    disk = make_disk(tmp_path / "vm.qcow2")
    assert (
        vmgit("init", "web", "a/web", "--hypervisor", "simulation", "--disk", str(disk), cwd=tmp_path).returncode == 0
    )
    repo = tmp_path / "a" / "web"
    subprocess.run(
        ["qemu-io", "-c", "write -P 0x11 0 64k", str(repo / ".vmgit/worktree/main.qcow2")],
        check=True,
        capture_output=True,
    )
    assert vmgit("commit", "-m", "nginx", cwd=repo).returncode == 0

    (tmp_path / "b").mkdir()
    assert vmgit("remote", "add", "node-02", str(tmp_path / "b"), cwd=repo).returncode == 0
    assert "node-02" in vmgit("remote", cwd=repo).stdout
    r = vmgit("push", "node-02", cwd=repo)
    assert r.returncode == 0, r.stderr
    assert "2 couche(s) envoyée(s) sur 2" in r.stdout
    assert "1 couche" not in vmgit("push", "node-02", cwd=repo).stdout  # rien de nouveau
    assert "0 couche(s) envoyée(s)" in vmgit("push", "node-02", cwd=repo).stdout
    assert (tmp_path / "b" / "web" / ".vmgit" / "HEAD").is_file()

    r = vmgit("clone", str(repo), str(tmp_path / "c"), cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert "1 branche(s)" in r.stdout and "2 couche(s)" in r.stdout
    cloned = tmp_path / "c" / "web"
    assert vmgit("log", "--oneline", cwd=cloned).stdout.count("\n") == 2
    assert str(tmp_path / "a") in vmgit("remote", cwd=cloned).stdout  # la source devient « origin »
    assert vmgit("clone", str(repo), str(tmp_path / "c"), cwd=tmp_path).returncode != 0  # déjà cloné
    assert vmgit("clone", str(tmp_path / "rien"), cwd=tmp_path).returncode != 0

    r = vmgit("fork", "web-copie", cwd=repo)
    assert r.returncode == 0 and "sans copie" in r.stdout
    assert vmgit("log", "--oneline", cwd=tmp_path / "a" / "web-copie").stdout.count("\n") == 2
