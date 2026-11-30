import json

import pytest

from vmhub.errors import (
    AmbiguousRefError,
    CorruptObjectError,
    InvalidRefNameError,
    NotARepositoryError,
    OperationRefusedError,
    RefExistsError,
    RefNotFoundError,
    RepositoryExistsError,
)
from vmhub.repository import Repository, validate_ref_name


@pytest.fixture
def repo(tmp_path):
    return Repository.init(tmp_path, "debian-lab")


def commit(repo, message, ts):
    return repo.create_commit(message, author="alice", timestamp=ts)


# ---------------------------------------------------------------- init / ouverture


def test_init_cree_la_structure(tmp_path):
    repo = Repository.init(tmp_path, "debian-lab")
    git_dir = tmp_path / ".vmgit"
    for sub in ("refs/heads", "refs/tags", "commits", "objects", "worktree"):
        assert (git_dir / sub).is_dir()
    assert (git_dir / "HEAD").read_text() == "ref: refs/heads/main\n"
    assert repo.vm_name == "debian-lab"
    assert repo.current_branch() == "main"
    assert repo.head_commit() is None


def test_init_refuse_un_depot_existant(repo):
    with pytest.raises(RepositoryExistsError):
        Repository.init(repo.root, "autre")


def test_init_refuse_un_nom_de_vm_invalide(tmp_path):
    with pytest.raises(InvalidRefNameError):
        Repository.init(tmp_path, "../evil")


def test_ouverture_hors_depot(tmp_path):
    with pytest.raises(NotARepositoryError):
        Repository(tmp_path)
    with pytest.raises(NotARepositoryError):
        Repository.discover(tmp_path)


def test_discover_remonte_les_dossiers(repo):
    sub = repo.root / "a" / "b"
    sub.mkdir(parents=True)
    assert Repository.discover(sub).root == repo.root


# ---------------------------------------------------------------- commits


def test_premier_commit_sans_parent(repo):
    c = commit(repo, "Installation propre", "2026-12-01T10:00:00Z")
    assert c.parents == ()
    assert len(c.id) == 64
    assert repo.head_commit() == c.id
    assert repo.branches() == {"main": c.id}


def test_commits_chaines(repo):
    c1 = commit(repo, "un", "2026-12-01T10:00:00Z")
    c2 = commit(repo, "deux", "2026-12-01T11:00:00Z")
    assert c2.parents == (c1.id,)
    assert [c.message for c in repo.log()] == ["deux", "un"]


def test_identifiant_deterministe(repo, tmp_path_factory):
    other = Repository.init(tmp_path_factory.mktemp("autre"), "debian-lab")
    a = commit(repo, "même contenu", "2026-12-01T10:00:00Z")
    b = commit(other, "même contenu", "2026-12-01T10:00:00Z")
    assert a.id == b.id


def test_message_vide_refuse(repo):
    with pytest.raises(OperationRefusedError):
        repo.create_commit("   ", author="alice")


def test_lecture_commit_verifie_l_integrite(repo):
    c = commit(repo, "original", "2026-12-01T10:00:00Z")
    path = repo.git_dir / "commits" / f"{c.id}.json"
    data = json.loads(path.read_text())
    data["message"] = "modifié en douce"
    path.write_text(json.dumps(data))
    with pytest.raises(CorruptObjectError):
        repo.read_commit(c.id)


def test_commit_illisible(repo):
    c = commit(repo, "x", "2026-12-01T10:00:00Z")
    (repo.git_dir / "commits" / f"{c.id}.json").write_text("{pas du json")
    with pytest.raises(CorruptObjectError):
        repo.read_commit(c.id)


def test_reference_corrompue(repo):
    commit(repo, "x", "2026-12-01T10:00:00Z")
    (repo.git_dir / "refs" / "heads" / "main").write_text("n'importe quoi\n")
    with pytest.raises(CorruptObjectError):
        repo.head_commit()


# ---------------------------------------------------------------- résolution


def test_resolve(repo):
    c = commit(repo, "x", "2026-12-01T10:00:00Z")
    repo.create_tag("v1")
    assert repo.resolve("HEAD") == c.id
    assert repo.resolve("main") == c.id
    assert repo.resolve("v1") == c.id
    assert repo.resolve(c.id) == c.id
    assert repo.resolve(c.id[:6]) == c.id


def test_resolve_inconnu(repo):
    with pytest.raises(RefNotFoundError):
        repo.resolve("HEAD")  # branche sans commit
    commit(repo, "x", "2026-12-01T10:00:00Z")
    with pytest.raises(RefNotFoundError):
        repo.resolve("nexiste-pas")
    with pytest.raises(RefNotFoundError):
        repo.resolve("abc")  # préfixe trop court


def test_resolve_prefixe_ambigu(repo, monkeypatch):
    import re

    import vmhub.repository as module

    # On abaisse la longueur minimale des préfixes pour provoquer une collision sans créer
    # des centaines de commits.
    monkeypatch.setattr(module, "MIN_PREFIX", 1)
    monkeypatch.setattr(module, "_HEX_PREFIX", re.compile(r"^[0-9a-f]{1,64}$"))
    ids = [commit(repo, f"c{i}", f"2026-12-01T10:{i:02d}:00Z").id for i in range(20)]
    groups = {}
    for cid in ids:
        groups.setdefault(cid[0], []).append(cid)
    shared = next(k for k, v in groups.items() if len(v) > 1)
    with pytest.raises(AmbiguousRefError):
        repo.resolve(shared)


# ---------------------------------------------------------------- branches


def test_branches(repo):
    c1 = commit(repo, "un", "2026-12-01T10:00:00Z")
    assert repo.create_branch("test-nginx") == c1.id
    assert set(repo.branches()) == {"main", "test-nginx"}
    with pytest.raises(RefExistsError):
        repo.create_branch("test-nginx")


def test_branche_avec_sous_dossier(repo):
    commit(repo, "un", "2026-12-01T10:00:00Z")
    repo.create_branch("feature/nginx")
    assert "feature/nginx" in repo.branches()
    repo.delete_branch("feature/nginx")
    assert "feature/nginx" not in repo.branches()
    assert not (repo.git_dir / "refs" / "heads" / "feature").exists()


def test_suppression_branche_courante_refusee(repo):
    commit(repo, "un", "2026-12-01T10:00:00Z")
    with pytest.raises(OperationRefusedError):
        repo.delete_branch("main")
    with pytest.raises(RefNotFoundError):
        repo.delete_branch("inconnue")


@pytest.mark.parametrize(
    "name",
    ["", "HEAD", "-x", ".cache", "a..b", "a//b", "fin/", "fin.", "x.lock", "a b", "a/.b", "abcd1234", "é"],
)
def test_noms_invalides(name):
    with pytest.raises(InvalidRefNameError):
        validate_ref_name(name)


@pytest.mark.parametrize("name", ["main", "test-nginx", "feature/nginx", "v1.2", "Etudiant_3"])
def test_noms_valides(name):
    assert validate_ref_name(name) == name


# ---------------------------------------------------------------- HEAD et historique


def test_set_head_branche_et_detache(repo):
    c1 = commit(repo, "un", "2026-12-01T10:00:00Z")
    repo.create_branch("test")
    c2 = commit(repo, "deux", "2026-12-01T11:00:00Z")

    repo.set_head("test")
    assert repo.current_branch() == "test"
    assert repo.head_commit() == c1.id

    repo.set_head(c2.id[:8])
    assert repo.current_branch() is None
    assert repo.head_commit() == c2.id

    c3 = commit(repo, "trois en détaché", "2026-12-01T12:00:00Z")
    assert repo.head_commit() == c3.id
    assert repo.branches()["main"] == c2.id  # main n'a pas bougé


def test_log_avec_branches(repo):
    commit(repo, "base", "2026-12-01T10:00:00Z")
    repo.create_branch("test")
    commit(repo, "sur main", "2026-12-01T11:00:00Z")
    repo.set_head("test")
    commit(repo, "sur test", "2026-12-01T12:00:00Z")
    assert [c.message for c in repo.log("test")] == ["sur test", "base"]
    assert [c.message for c in repo.log("main")] == ["sur main", "base"]
    assert len(repo.log("main", limit=1)) == 1


def test_tags(repo):
    c = commit(repo, "x", "2026-12-01T10:00:00Z")
    repo.create_tag("demo-propre")
    assert repo.tags() == {"demo-propre": c.id}
    assert repo.decorations()[c.id] == ["main", "tag: demo-propre"]
    with pytest.raises(RefExistsError):
        repo.create_tag("demo-propre")
    repo.delete_tag("demo-propre")
    assert repo.tags() == {}
    with pytest.raises(RefNotFoundError):
        repo.delete_tag("demo-propre")


def test_log_commits_dans_la_meme_seconde(repo):
    ids = [commit(repo, f"c{i}", "2026-12-01T10:00:00Z").id for i in range(6)]
    assert [c.id for c in repo.log()] == list(reversed(ids))


def test_log_long_historique(repo):
    for i in range(1500):
        repo.create_commit(f"c{i}", author="alice", timestamp="2026-12-01T10:00:00Z")
    commits = repo.log()
    assert len(commits) == 1500 and commits[0].message == "c1499" and commits[-1].message == "c0"
