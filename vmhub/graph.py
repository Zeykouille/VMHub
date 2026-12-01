"""Dessin de l'historique en mode texte, comme `git log --graph`.

Les commits doivent arriver du plus récent au plus ancien, chaque commit avant ses parents.
Chaque colonne suit une ligne de développement ; quand deux colonnes attendent le même parent
(deux branches nées du même commit), elles se rejoignent avec « |/ ».
"""

from __future__ import annotations

from collections.abc import Callable

from .repository import Commit


def render_graph(commits: list[Commit], label: Callable[[Commit], str]) -> list[str]:
    columns: list[str] = []  # identifiant du commit attendu dans chaque colonne
    lines: list[str] = []
    for commit in commits:
        if commit.id in columns:
            col = columns.index(commit.id)
        else:
            columns.append(commit.id)
            col = len(columns) - 1
        cells = ["*" if i == col else "|" for i in range(len(columns))]
        lines.append(" ".join(cells) + "  " + label(commit))

        parent = commit.parents[0] if commit.parents else None
        if parent is None:
            columns.pop(col)
            continue
        columns[col] = parent
        # une autre colonne attend déjà ce parent : les deux lignes se rejoignent
        while columns.count(parent) > 1:
            first = columns.index(parent)
            last = len(columns) - 1 - columns[::-1].index(parent)
            join = ["|"] * len(columns)
            join[last] = "/"
            lines.append(" ".join(join[:last]) + ("/" if last == first + 1 else " /"))
            columns.pop(last)
    return lines
