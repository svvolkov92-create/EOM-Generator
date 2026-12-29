"""Раскладка однофазных линий по фазам."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import loads
from .loads import power_factor, power_kw, works
from .model import Board, Line, Mode, Phase, Project
from .tables import table
from .tree import Tree

SINGLE = (Phase.A, Phase.B, Phase.C)
ROUNDS = 40
OVER_LIMIT = 100.0  # превышение нормы в любом щите важнее любого улучшения внутри нормы


@dataclass(slots=True)
class _Node:
    """Загрузка фаз щита, кВА: трёхфазные нагрузки лежат на всех фазах поровну."""

    limit: float
    phases: dict[Phase, float] = field(default_factory=lambda: dict.fromkeys(SINGLE, 0.0))

    def penalty(self) -> float:
        top = max(self.phases.values())
        skew = (top - min(self.phases.values())) / top * 100 if top > 0 else 0.0
        return skew + max(0.0, skew - self.limit) * OVER_LIMIT


@dataclass(frozen=True, slots=True)
class _Movable:
    line: Line
    weight: float
    nodes: tuple[_Node, ...]  # свой щит и все щиты выше


def balance_phases(project: Project, board_id: str) -> Project:
    """Новый проект, где щит и всё под ним разложено ровнее.

    Сначала крупные линии ложатся на самую свободную фазу, затем линии переставляются и меняются местами,
    пока от этого есть толк. Учитываются все щиты ветки до ВРУ: выравнивание внизу не портит верх.
    """
    copy = project.model_copy(deep=True)
    tree = Tree(copy)
    top = tree.boards[board_id]
    if top.role == "flat" or tree.board_phase(top) is not Phase.ABC:
        return copy
    movable = _collect(copy, tree, _below(tree, top))
    movable.sort(key=lambda m: -m.weight)
    for item in movable:
        _place(item, _freest(item))
    for _ in range(ROUNDS):
        if not (_move(movable) | _swap(movable)):
            break
    return copy


def _collect(project: Project, tree: Tree, branch: list[Board]) -> list[_Movable]:
    limits = table("loads_sp256")["skew"]
    nodes = {b.id: _Node(limits["feeder" if b is tree.root else "board"]) for b in tree.ordered if tree.board_phase(b) is Phase.ABC}
    movable = []
    for board in tree.ordered:
        if board.id not in nodes:
            continue
        above = tuple(nodes[b.id] for b in tree.path(board))
        for line in board.lines:
            child = tree.boards[line.board_id] if line.board_id else None
            if child is not None and tree.phase(board, line) is Phase.ABC and not child.floors:
                continue  # линии этого щита учтутся сами
            weight = _weight(project, tree, line)
            if line.phase is Phase.ABC or board.floors:
                for node in above:
                    for phase in SINGLE:
                        node.phases[phase] += weight / 3
            elif board in branch:
                movable.append(_Movable(line, weight, above))
            else:
                for node in above:
                    node.phases[line.phase] += weight
    return movable


def _freest(item: _Movable) -> Phase:
    def share(phase: Phase) -> float:
        return sum(n.phases[phase] / (sum(n.phases.values()) + item.weight or 1.0) for n in item.nodes)

    return min(SINGLE, key=share)


def _place(item: _Movable, phase: Phase) -> None:
    item.line.phase = phase
    for node in item.nodes:
        node.phases[phase] += item.weight


def _shift(item: _Movable, phase: Phase) -> None:
    for node in item.nodes:
        node.phases[item.line.phase] -= item.weight
    _place(item, phase)


def _cost(*items: _Movable) -> float:
    return sum(n.penalty() for n in {id(n): n for item in items for n in item.nodes}.values())


def _move(movable: list[_Movable]) -> bool:
    better = False
    for item in movable:
        for phase in SINGLE:
            old, before = item.line.phase, _cost(item)
            if phase is old:
                continue
            _shift(item, phase)
            if _cost(item) < before - 1e-6:
                better = True
            else:
                _shift(item, old)
    return better


def _swap(movable: list[_Movable]) -> bool:
    """Обмен фазами двух линий одного щита: выводит оттуда, где одиночные перестановки уже не помогают."""
    better = False
    for i, first in enumerate(movable):
        for second in movable[i + 1 :]:
            a, b = first.line.phase, second.line.phase
            if a is b or first.nodes[-1] is not second.nodes[-1]:
                continue
            before = _cost(first, second)
            _shift(first, b)
            _shift(second, a)
            if _cost(first, second) < before - 1e-6:
                better = True
            else:
                _shift(first, a)
                _shift(second, b)
    return better


def _below(tree: Tree, top: Board) -> list[Board]:
    return [b for b in tree.ordered if top in tree.path(b)]


def _weight(project: Project, tree: Tree, line: Line) -> float:
    if line.fixed is not None:
        return line.fixed.p_kw / line.fixed.cos
    if line.load is not None:
        return power_kw(line.load) / power_factor(line.load) if works(line.load, Mode.NORMAL) else 0.0
    child = tree.boards[line.board_id or ""]
    return loads.demand(project, tree.leaves(child), Mode.NORMAL, house=False, phase=tree.board_phase(child)).s_kva
