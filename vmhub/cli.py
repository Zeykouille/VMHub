"""Commande `vmgit` : la ligne de commande de VMHub, façon `git`.

Fonctionnent : init, status, commit, branch, checkout, log, tag, fsck (VM arrêtée).
Les autres sous-commandes sont déclarées et renvoient un message clair tant qu'elles
ne sont pas implémentées.

Sous-commandes externes : si `vmgit-<nom>` existe dans le PATH, `vmgit <nom>` le lance.
"""

from __future__ import annotations

import getpass
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Annotated

import typer

from . import __version__
from .errors import VMHubError
from .graph import render_graph
from .repository import Repository
from .versioned_vm import VersionedVM

app = typer.Typer(
    name="vmgit",
    help="Gestion de versions des machines virtuelles KVM, façon Git.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
)

EXIT_ERROR = 1
EXIT_NOT_IMPLEMENTED = 3

_state: dict[str, Path | None] = {"directory": None}

RevArg = Annotated[str, typer.Argument(help="Branche, tag ou identifiant de commit.")]


# --------------------------------------------------------------------------- outils


def _repo() -> Repository:
    return Repository.discover(_state["directory"])


def _author() -> str:
    return os.environ.get("VMHUB_AUTHOR") or getpass.getuser()


def _fail(message: str, code: int = EXIT_ERROR) -> None:
    typer.echo(f"erreur : {message}", err=True)
    raise typer.Exit(code)


def _not_implemented(command: str, issue: int) -> None:
    _fail(
        f"« vmgit {command} » n'est pas encore implémenté (issue #{issue}).",
        EXIT_NOT_IMPLEMENTED,
    )


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"vmgit {__version__}")
        raise typer.Exit()


@app.callback()
def _global(
    directory: Annotated[
        Path | None,
        typer.Option("-C", help="Travailler comme si vmgit était lancé depuis ce dossier."),
    ] = None,
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Affiche la version."),
    ] = False,
) -> None:
    _state["directory"] = directory


# --------------------------------------------------------------------------- commandes de base


def _vm() -> VersionedVM:
    return VersionedVM(_repo())


@app.command(rich_help_panel="Commandes de base")
def init(
    vm: Annotated[str, typer.Argument(help="Nom de la VM à versionner.")],
    path: Annotated[Path, typer.Argument(help="Dossier du dépôt.")] = Path("."),
    branch: Annotated[str, typer.Option("--branch", "-b", help="Nom de la branche initiale.")] = "main",
    hypervisor: Annotated[
        str, typer.Option("--hypervisor", help="libvirt (nœud KVM) ou simulation (développement sans KVM).")
    ] = "libvirt",
    disk: Annotated[
        Path | None, typer.Option("--disk", help="Disque de la VM (obligatoire avec l'hyperviseur simulé).")
    ] = None,
) -> None:
    """Met une VM sous contrôle de version : son disque devient le commit initial."""
    base = (_state["directory"] or Path(".")) / path
    vmv, first = VersionedVM.init(base, vm, _author(), hypervisor=hypervisor, disk=disk, default_branch=branch)
    typer.echo(f"VM « {vm} » versionnée dans {vmv.repo.git_dir} (hyperviseur : {hypervisor}).")
    typer.echo(f"Commit initial {first.short_id} sur la branche {branch}.")


@app.command(rich_help_panel="Commandes de base")
def status() -> None:
    """Affiche la branche courante et les changements non commités."""
    st = _vm().status()
    where = f"sur la branche {st.branch}" if st.branch else f"HEAD détaché sur {st.head[:8] if st.head else '?'}"
    typer.echo(f"VM {st.vm} : {'en marche' if st.running else 'arrêtée'}, {where}")
    typer.echo("Changements non commités." if st.dirty else "Aucun changement depuis le dernier commit.")


@app.command(rich_help_panel="Commandes de base")
def start() -> None:
    """Démarre la VM."""
    vmv = _vm()
    vmv.start(_author())
    typer.echo(f"VM {vmv.repo.vm_name} démarrée.")


@app.command(rich_help_panel="Commandes de base")
def stop(
    force: Annotated[bool, typer.Option("--force", "-f", help="Coupure immédiate (sans arrêt propre).")] = False,
) -> None:
    """Arrête la VM (arrêt propre, ou immédiat avec --force)."""
    vmv = _vm()
    vmv.stop(_author(), force=force)
    typer.echo(f"VM {vmv.repo.vm_name} arrêtée.")


@app.command(rich_help_panel="Commandes de base")
def commit(
    message: Annotated[str, typer.Option("--message", "-m", help="Message du commit.")],
    live: Annotated[bool, typer.Option("--live", help="Commit à chaud, VM allumée.")] = False,
) -> None:
    """Enregistre l'état de la VM (arrêtée, ou en marche avec --live)."""
    vmv = _vm()
    c = vmv.commit(message, _author(), live=live)
    typer.echo(f"[{vmv.repo.current_branch() or 'HEAD détaché'} {c.short_id}] {c.message.splitlines()[0]}")


@app.command(rich_help_panel="Commandes de base")
def branch(
    name: Annotated[str | None, typer.Argument(help="Nom de la branche à créer.")] = None,
    start: Annotated[str, typer.Argument(help="Point de départ de la branche.")] = "HEAD",
    delete: Annotated[bool, typer.Option("--delete", "-d", help="Supprime la branche.")] = False,
) -> None:
    """Liste, crée ou supprime des branches."""
    repo = _repo()
    if name is None:
        current = repo.current_branch()
        branches = repo.branches()
        if current and current not in branches:
            typer.echo(f"* {current} (aucun commit)")
        for bname, cid in branches.items():
            mark = "*" if bname == current else " "
            typer.echo(f"{mark} {bname:<24} {cid[:8]}")
        return
    vmv = VersionedVM(repo)
    if delete:
        vmv.delete_branch(name, _author())
        typer.echo(f"Branche « {name} » supprimée.")
        return
    cid = vmv.create_branch(name, _author(), start)
    typer.echo(f"Branche « {name} » créée sur {cid[:8]}.")


@app.command(rich_help_panel="Commandes de base")
def checkout(
    rev: RevArg,
    force: Annotated[bool, typer.Option("--force", "-f", help="Abandonne les changements non commités.")] = False,
) -> None:
    """Bascule la VM sur une branche ou un commit (VM arrêtée)."""
    vmv = _vm()
    seconds = vmv.checkout(rev, _author(), force=force)
    where = f"la branche {rev}" if vmv.repo.current_branch() == rev else f"{vmv.repo.head_commit()[:8]} (HEAD détaché)"
    duree = f"{seconds:.2f}".replace(".", ",")
    typer.echo(f"La VM {vmv.repo.vm_name} est maintenant sur {where} ({duree} s).")


@app.command(rich_help_panel="Commandes de base")
def fsck() -> None:
    """Vérifie l'intégrité des disques et des branches."""
    problems = _vm().fsck()
    if not problems:
        typer.echo("Dépôt sain : tous les disques et toutes les branches sont cohérents.")
        return
    for problem in problems:
        typer.echo(f"problème : {problem}", err=True)
    raise typer.Exit(EXIT_ERROR)


@app.command(rich_help_panel="Commandes de base")
def log(
    rev: Annotated[str, typer.Argument(help="Point de départ de l'historique.")] = "HEAD",
    oneline: Annotated[bool, typer.Option("--oneline", help="Une ligne par commit.")] = False,
    graph: Annotated[
        bool, typer.Option("--graph", help="Dessine l'arbre des branches (une ligne par commit).")
    ] = False,
    all_refs: Annotated[
        bool, typer.Option("--all", help="Toutes les branches et tous les tags, pas seulement HEAD.")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Sortie JSON (pour l'API).")] = False,
    limit: Annotated[int | None, typer.Option("-n", help="Nombre maximum de commits.")] = None,
) -> None:
    """Affiche l'historique (--graph --all : arbre de toutes les branches)."""
    repo = _repo()
    commits = repo.log(repo.all_refs_revs() if all_refs else rev, limit=limit)
    if as_json:
        typer.echo(json.dumps([{"id": c.id, **c.payload()} for c in commits], indent=2, ensure_ascii=False))
        return
    deco = repo.decorations()
    head = repo.head_commit()
    current = repo.current_branch()

    def decorations(c) -> str:
        labels = [f"HEAD -> {x}" if x == current and c.id == head else x for x in deco.get(c.id, [])]
        if c.id == head and current is None:
            labels.insert(0, "HEAD")
        return f" ({', '.join(labels)})" if labels else ""

    if graph:
        for line in render_graph(commits, lambda c: f"{c.short_id}{decorations(c)} {c.message.splitlines()[0]}"):
            typer.echo(line)
        return
    for c in commits:
        suffix = decorations(c)
        if oneline:
            typer.echo(f"{c.short_id}{suffix} {c.message.splitlines()[0]}")
        else:
            typer.echo(f"commit {c.id}{suffix}")
            typer.echo(f"Auteur : {c.author}")
            typer.echo(f"Date   : {c.timestamp}")
            typer.echo("")
            for line in c.message.splitlines():
                typer.echo(f"    {line}")
            typer.echo("")


@app.command(rich_help_panel="Commandes de base")
def diff(
    rev_a: Annotated[str | None, typer.Argument(help="Commit de départ (défaut : HEAD).")] = None,
    rev_b: Annotated[str | None, typer.Argument(help="Commit d'arrivée (défaut : copie de travail).")] = None,
    stat_only: Annotated[bool, typer.Option("--stat", help="Liste des fichiers seulement, sans le détail.")] = False,
) -> None:
    """Fichiers ajoutés, modifiés et supprimés DANS la VM (sans argument : changements non commités)."""
    result = _vm().diff(rev_a, rev_b, with_patch=not stat_only)
    marks = {"ajouté": "+", "supprimé": "-", "modifié": "~"}
    for change in result.changes:
        detail = ""
        if change.added_lines is not None:
            detail = f"  (+{change.added_lines} -{change.removed_lines})"
        elif change.kind == "modifié":
            detail = f"  ({change.size_before} → {change.size_after} octets)"
        if change.sensitive:
            detail += "  (contenu masqué : fichier sensible)"
        typer.echo(f" {marks[change.kind]} {change.path}{detail}")
        if not stat_only:
            for line in change.patch:
                typer.echo(f"     {line}")
    s = result.summary()
    typer.echo(
        f"{len(result.changes)} fichier(s) : {s['ajouté']} ajouté(s), {s['modifié']} modifié(s), "
        f"{s['supprimé']} supprimé(s)."
    )


@app.command(rich_help_panel="Commandes de base")
def tag(
    name: Annotated[str | None, typer.Argument(help="Nom du tag à créer.")] = None,
    rev: Annotated[str, typer.Argument(help="Commit à marquer.")] = "HEAD",
    delete: Annotated[bool, typer.Option("--delete", "-d", help="Supprime le tag.")] = False,
) -> None:
    """Pose un nom sur un commit."""
    repo = _repo()
    if name is None:
        for tname, cid in repo.tags().items():
            typer.echo(f"{tname:<24} {cid[:8]}")
        return
    if delete:
        repo.delete_tag(name)
        typer.echo(f"Tag « {name} » supprimé.")
        return
    cid = repo.create_tag(name, rev)
    typer.echo(f"Tag « {name} » posé sur {cid[:8]}.")


# --------------------------------------------------------------------------- collaboration


def _remote_node(name: str):
    from .nodes import LocalNode

    remotes = _repo().remotes()
    if name not in remotes:
        _fail(f"remote inconnu : « {name} » (vmgit remote add {name} <dossier des dépôts>)")
    return LocalNode(name, Path(remotes[name]), hypervisor=_repo().hypervisor_kind)


def _print_transfer(r: dict) -> None:
    taille = f"{r['bytes_sent'] / 1e6:.1f}".replace(".", ",")
    typer.echo(
        f"{r['from']} → {r['to']} : branche {r['branch']} ({r['tip'][:8]}), "
        f"{r['layers_sent']} couche(s) envoyée(s) sur {r['layers_total']} ({taille} Mo)."
    )


@app.command(rich_help_panel="Collaboration")
def remote(
    action: Annotated[str | None, typer.Argument(help="add ou remove (sans argument : liste).")] = None,
    name: Annotated[str | None, typer.Argument(help="Nom du remote, par exemple node-02.")] = None,
    path: Annotated[str | None, typer.Argument(help="Dossier des dépôts de l'autre nœud.")] = None,
) -> None:
    """Gère les nœuds distants (dossiers de dépôts) pour push / pull."""
    repo = _repo()
    if action is None:
        for rname, rpath in repo.remotes().items():
            typer.echo(f"{rname:<16} {rpath}")
        return
    if action == "add" and name and path:
        repo.set_remote(name, str(Path(path).resolve()))
        typer.echo(f"Remote « {name} » ajouté : {Path(path).resolve()}")
    elif action == "remove" and name:
        repo.set_remote(name, None)
        typer.echo(f"Remote « {name} » supprimé.")
    else:
        _fail("usage : vmgit remote [add <nom> <dossier> | remove <nom>]")


@app.command(rich_help_panel="Collaboration")
def push(
    remote_name: Annotated[str, typer.Argument(help="Nœud distant (voir vmgit remote).")],
    branch_name: Annotated[str | None, typer.Argument(help="Branche (défaut : branche courante).")] = None,
    force: Annotated[bool, typer.Option("--force", "-f", help="Écrase une branche qui a divergé.")] = False,
) -> None:
    """Envoie une branche vers un autre nœud (seules les couches manquantes)."""
    from .nodes import SingleRepoNode
    from .transfer import transfer

    repo = _repo()
    branch = branch_name or repo.current_branch() or _fail("HEAD détaché : indiquez une branche")
    _print_transfer(transfer(SingleRepoNode(repo), _remote_node(remote_name), repo.vm_name, branch, _author(), force))


@app.command(rich_help_panel="Collaboration")
def pull(
    remote_name: Annotated[str, typer.Argument(help="Nœud distant (voir vmgit remote).")],
    branch_name: Annotated[str | None, typer.Argument(help="Branche (défaut : branche courante).")] = None,
    force: Annotated[bool, typer.Option("--force", "-f", help="Écrase une branche qui a divergé.")] = False,
) -> None:
    """Récupère une branche depuis un autre nœud (seules les couches manquantes)."""
    from .nodes import SingleRepoNode
    from .transfer import transfer

    repo = _repo()
    branch = branch_name or repo.current_branch() or _fail("HEAD détaché : indiquez une branche")
    _print_transfer(transfer(_remote_node(remote_name), SingleRepoNode(repo), repo.vm_name, branch, _author(), force))


@app.command(rich_help_panel="Collaboration")
def clone(
    source: Annotated[str, typer.Argument(help="Dépôt de la VM source (par exemple /srv/vmhub/node-02/web).")],
    directory: Annotated[str, typer.Argument(help="Dossier où créer le dépôt (défaut : dossier courant).")] = ".",
) -> None:
    """Copie une VM versionnée (toutes ses branches et ses tags) ; la source devient le remote « origin »."""
    from .nodes import LocalNode, SingleRepoNode
    from .transfer import clone as do_clone

    try:
        src_repo = Repository(Path(source).resolve())
    except VMHubError:
        _fail(f"pas de dépôt vmgit dans « {source} »")
    dest_dir = Path(directory).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dst = LocalNode("local", dest_dir, hypervisor=src_repo.hypervisor_kind)
    r = do_clone(SingleRepoNode(src_repo), dst, src_repo.vm_name, _author())
    Repository(dest_dir / src_repo.vm_name).set_remote("origin", str(src_repo.root.parent))
    taille = f"{r['bytes_sent'] / 1e6:.1f}".replace(".", ",")
    typer.echo(
        f"VM « {r['vm']} » clonée dans {dest_dir / r['vm']} : {len(r['branches'])} branche(s), "
        f"{len(r['tags'])} tag(s), {r['layers_sent']} couche(s) ({taille} Mo), sur la branche {r['branch']}."
    )


@app.command(rich_help_panel="Collaboration")
def fork(
    new_vm: Annotated[str, typer.Argument(help="Nom de la nouvelle VM.")],
    rev: Annotated[str, typer.Option("--rev", help="Commit de départ (défaut : HEAD).")] = "HEAD",
) -> None:
    """Crée une copie instantanée d'une VM (disques partagés, aucune copie), à côté de ce dépôt."""
    from .nodes import LocalNode

    repo = _repo()
    node = LocalNode("local", repo.root.parent, hypervisor=repo.hypervisor_kind)
    if repo.root.name != repo.vm_name:
        _fail("le dossier du dépôt doit porter le nom de la VM pour créer un fork à côté")
    r = node.fork(repo.vm_name, new_vm, rev, _author())
    typer.echo(f"VM « {new_vm} » créée depuis {repo.vm_name} ({r['head'][:8]}), sans copie de disque.")


# --------------------------------------------------------------------------- qualité et temps


@app.command(rich_help_panel="Qualité et temps")
def ci() -> None:
    """Lance les tests de la VM."""
    _not_implemented("ci", 28)


@app.command(rich_help_panel="Qualité et temps")
def bisect() -> None:
    """Trouve le commit qui a cassé la CI."""
    _not_implemented("bisect", 30)


@app.command(rich_help_panel="Qualité et temps")
def rewind() -> None:
    """Revient à un instant passé."""
    _not_implemented("rewind", 29)


@app.command(rich_help_panel="Qualité et temps")
def run(
    rev: RevArg,
    ephemeral: Annotated[bool, typer.Option("--ephemeral", help="VM détruite à l'arrêt.")] = False,
) -> None:
    """Lance une VM éphémère depuis un commit."""
    _not_implemented("run", 35)


# --------------------------------------------------------------------------- point d'entrée


def _known_commands() -> set[str]:
    return {(cmd.name or cmd.callback.__name__).replace("_", "-") for cmd in app.registered_commands}


def _external_command(argv: list[str]) -> str | None:
    """Renvoie le chemin de `vmgit-<nom>` si argv désigne une sous-commande externe."""
    if not argv:
        return None
    # options globales qui prennent une valeur : on les saute pour trouver la commande
    index = 0
    while index < len(argv) and argv[index].startswith("-"):
        index += 2 if argv[index] == "-C" else 1
    if index >= len(argv) or argv[index] in _known_commands():
        return None
    return shutil.which(f"vmgit-{argv[index]}")


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    external = _external_command(argv)
    if external:
        index = next(i for i, a in enumerate(argv) if Path(external).name == f"vmgit-{a}")
        os.execv(external, [external, *argv[index + 1 :]])
    try:
        # mode autonome : Typer gère l'aide, les erreurs de syntaxe et quitte lui-même
        app(args=argv, prog_name="vmgit")
    except VMHubError as exc:
        typer.echo(f"erreur : {exc.message}", err=True)
        sys.exit(EXIT_ERROR)


if __name__ == "__main__":
    main()
