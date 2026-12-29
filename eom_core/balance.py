"""Раскладка однофазных линий по фазам."""

from __future__ import annotations

from . import loads
from .loads import power_factor, power_kw, works
from .model import Board, Line, Mode, Phase, Project
from .tree import Tree

SINGLE = (Phase.A, Phase.B, Phase.C)


def balance_phases(project: Project, board_id: str) -> Project:
    """Новый проект, где щит и всё под ним разложено ровнее. Крупные линии — первыми.

    Фаза выбирается по загрузке своего щита и всех щитов выше в этой ветке, поэтому
    выравнивание внизу не портит верх.
    """
    copy = project.model_copy(deep=True)
    tree = Tree(copy)
    top = tree.boards[board_id]
    if tree.board_phase(top) is not Phase.ABC:
        return copy
    branch = [b for b in _below(tree, top) if tree.board_phase(b) is Phase.ABC and not b.floors]
    sums = {b.id: dict.fromkeys(SINGLE, 0.0) for b in branch}
    totals = {b.id: sum(_weight(copy, tree, line) for line in b.lines) or 1.0 for b in branch}
    movable = [(b, line, _weight(copy, tree, line)) for b in branch for line in b.lines if line.phase is not Phase.ABC]
    for board, line, weight in sorted(movable, key=lambda x: -x[2]):
        above = [b.id for b in tree.path(board) if b.id in sums]

        def cost(phase: Phase, above: list[str] = above) -> float:
            return sum(sums[key][phase] / totals[key] for key in above)

        line.phase = min(SINGLE, key=cost)
        for key in above:
            sums[key][line.phase] += weight
    return copy


def _below(tree: Tree, top: Board) -> list[Board]:
    return [b for b in tree.ordered if top in tree.path(b)]


def _weight(project: Project, tree: Tree, line: Line) -> float:
    if line.load is not None:
        return power_kw(line.load) / power_factor(line.load) if works(line.load, Mode.NORMAL) else 0.0
    child = tree.boards[line.board_id or ""]
    return loads.demand(project, tree.leaves(child), Mode.NORMAL, house=False, phase=tree.board_phase(child)).s_kva
