"""Дерево сети: кто кого питает. Связность и отсутствие петель проверяет модель."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property

from .model import Board, Kind, Line, Load, Phase, Project

SINGLE = (Phase.A, Phase.B, Phase.C)


@dataclass(frozen=True, slots=True)
class Leaf:
    """Электроприёмник вместе с линией и действительной фазой."""

    line: Line
    load: Load
    phase: Phase


class Tree:
    def __init__(self, project: Project) -> None:
        self.project = project
        self.boards = {b.id: b for b in project.boards}
        self.root = project.boards[0]
        self.feeder: dict[str, tuple[Board, Line]] = {line.board_id: (b, line) for b in project.boards for line in b.lines if line.board_id}

    @cached_property
    def panels(self) -> list[Board]:
        """Типовые квартирные щиты: не питаются отдельной линией, а назначаются квартирам."""
        return [b for b in self.project.boards if b.role == "flat"]

    def users(self, panel: Board) -> list[tuple[Board, Line]]:
        """Линии к квартирам, где стоит этот щит."""
        return [(b, line) for b in self.ordered for line in b.lines if line.panel_id == panel.id]

    @cached_property
    def ordered(self) -> list[Board]:
        """Щиты сверху вниз, в порядке линий на схеме."""
        return list(self._walk(self.root))

    def _walk(self, board: Board) -> Iterator[Board]:
        yield board
        for line in board.lines:
            if line.board_id:
                yield from self._walk(self.boards[line.board_id])

    def path(self, board: Board) -> list[Board]:
        chain = [board]
        while chain[0].id in self.feeder:
            chain.insert(0, self.feeder[chain[0].id][0])
        return chain

    def depth(self, board: Board) -> int:
        return len(self.path(board)) - 1

    def height(self, board: Board) -> int:
        """Сколько ступеней щитов ниже."""
        children = [self.boards[line.board_id] for line in board.lines if line.board_id]
        return max((1 + self.height(child) for child in children), default=0)

    def board_phase(self, board: Board) -> Phase:
        """Фаза однофазного щита; ABC — щит трёхфазный. У квартирного щита фаза условная: квартиры стоят на разных."""
        if board.role == "flat":
            users = self.users(board)
            return Phase.ABC if any(self.phase(b, x) is Phase.ABC for b, x in users) else Phase.A
        for step in self.path(board)[1:]:
            phase = self.feeder[step.id][1].phase
            if phase is not Phase.ABC:
                return phase
        return Phase.ABC

    def phase(self, board: Board, line: Line) -> Phase:
        inherited = self.board_phase(board)
        return line.phase if inherited is Phase.ABC else inherited

    def floor_phase(self, board: Board, line: Line, index: int) -> Phase:
        """Фаза квартиры на этаже: чередование продолжается с этажа на этаж."""
        phase = self.phase(board, line)
        if phase is Phase.ABC or self.board_phase(board) is not Phase.ABC:
            return phase
        return SINGLE[(SINGLE.index(phase) + index * len(board.lines)) % 3]

    @cached_property
    def fire_trips(self) -> set[str]:
        """Линии, которые отключает независимый расцепитель по сигналу о пожаре.

        Если при пожаре отключается всё, что ниже щита, расцепитель ставится один — на его питающую линию.
        """
        found: set[str] = set()

        def visit(board: Board) -> None:
            for line in board.lines:
                if line.load is not None:
                    if line.load.off_in_fire:
                        found.add(line.id)
                    continue
                child = self.boards[line.board_id or ""]
                leaves = self.leaves(child)
                if leaves and all(x.load.off_in_fire for x in leaves):
                    found.add(line.id)
                else:
                    visit(child)

        visit(self.root)
        return found

    def copies(self, board: Board) -> int:
        """Сколько одинаковых щитов описывает эта запись."""
        if board.role == "flat":
            return sum(self.copies(b) * (x.load.qty if x.load else 1) for b, x in self.users(board))
        return max(1, len(board.floors))

    def leaves(self, board: Board, section: int | None = None) -> list[Leaf]:
        """Все электроприёмники ниже щита на любой глубине.

        section — только эта секция ВРУ и только то, что подключено после её аппарата защиты:
        линии через АВР (панель ПЭСПЗ) берут питание до него.
        """
        if board.floors:
            return [Leaf(line, line.load, self.floor_phase(board, line, i)) for i in range(len(board.floors)) for line in board.lines if line.load is not None]
        found: list[Leaf] = []
        for line in board.lines:
            if section is not None and (line.section != section or line.reserved):
                continue
            if line.fixed is not None:
                found.append(Leaf(line, fixed_as_load(line), self.phase(board, line)))
            elif line.load is not None:
                found.append(Leaf(line, line.load, self.phase(board, line)))
            elif line.board_id is not None:
                found.extend(self.leaves(self.boards[line.board_id]))
        return found


def fixed_as_load(line: Line) -> Load:
    """Заданная инженером нагрузка входит в суммы как готовое задание, без своих коэффициентов."""
    assert line.fixed is not None  # noqa: S101  вызывается только для таких линий
    base = line.load
    return Load(
        kind=Kind.BUILTIN,
        unit_kw=line.fixed.p_kw,
        cos=line.fixed.cos,
        reserve=bool(base and base.reserve),
        fire_safety=bool(base and base.is_fire_safety),
        off_in_fire=bool(base and base.off_in_fire),
    )
