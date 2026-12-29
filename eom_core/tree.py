"""Дерево сети: кто кого питает. Связность и отсутствие петель проверяет модель."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property

from .model import Board, Line, Load, Phase, Project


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
        """Фаза однофазного щита; ABC — щит трёхфазный."""
        for step in self.path(board)[1:]:
            phase = self.feeder[step.id][1].phase
            if phase is not Phase.ABC:
                return phase
        return Phase.ABC

    def phase(self, board: Board, line: Line) -> Phase:
        inherited = self.board_phase(board)
        return line.phase if inherited is Phase.ABC else inherited

    def leaves(self, board: Board, section: int | None = None) -> list[Leaf]:
        """Все электроприёмники ниже щита на любой глубине."""
        found: list[Leaf] = []
        for line in board.lines:
            if section is not None and line.section != section:
                continue
            if line.load is not None:
                found.append(Leaf(line, line.load, self.phase(board, line)))
            elif line.board_id is not None:
                found.extend(self.leaves(self.boards[line.board_id]))
        return found
