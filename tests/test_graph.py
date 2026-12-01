from vmhub.graph import render_graph
from vmhub.repository import Repository


def make(tmp_path):
    repo = Repository.init(tmp_path, "vm")

    def c(msg, ts):
        return repo.create_commit(msg, author="a", timestamp=f"2026-12-01T10:{ts:02d}:00Z")

    base = c("base", 0)
    c("nginx", 1)
    repo.create_branch("test")
    c("site", 4)
    repo.set_head("test")
    c("essai", 2)
    c("cassé", 5)
    repo.set_head("main")
    return repo, base


def test_graphe_deux_branches(tmp_path):
    repo, _ = make(tmp_path)
    lines = render_graph(repo.log(repo.all_refs_revs()), lambda c: c.message)
    assert lines == [
        "*  cassé",
        "| *  site",
        "* |  essai",
        "|/",
        "*  nginx",
        "*  base",
    ]


def test_graphe_lineaire(tmp_path):
    repo, _ = make(tmp_path)
    assert render_graph(repo.log("main"), lambda c: c.message) == ["*  site", "*  nginx", "*  base"]


def test_trois_branches_depuis_le_meme_commit(tmp_path):
    repo, base = make(tmp_path)
    repo.create_branch("autre", base.id)
    repo.set_head("autre")
    repo.create_commit("autre", author="a", timestamp="2026-12-01T10:06:00Z")
    lines = render_graph(repo.log(repo.all_refs_revs()), lambda c: c.message)
    assert lines[0] == "*  autre" and lines[-1] == "*  base"
    assert sum(1 for line in lines if "*" in line) == 6  # un commit par ligne marquée
