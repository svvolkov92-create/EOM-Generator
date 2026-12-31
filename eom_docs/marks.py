"""Элементы, которые инженер вставил на листы сам."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise

from eom_core.checks import Issue, Level
from eom_core.model import Mark, Project

from .sheet import NORMAL, THIN, Hit, Insert, Label, Segment, Sheet, extent
from .symbols import placed

TREE = "tree"
GRAB = 2.0  # запас вокруг элемента, чтобы в него было легко попасть


def base(mark: Mark, sheets: Sequence[Sheet]) -> tuple[Sheet, float, float] | None:
    """Лист и точка отсчёта. У привязанного элемента — левый верхний угол места его линии."""
    if mark.line_id is None:
        sheet = next((s for s in sheets if s.id == mark.sheet), None)
        return (sheet, 0.0, 0.0) if sheet else None
    # Линия могла уйти на другой лист или в другой щит: элемент следует за ней, но структурная схема — отдельно.
    own = sorted((s for s in sheets if (s.id == TREE) == (mark.sheet == TREE)), key=lambda s: s.id != mark.sheet)
    for sheet in own:
        for hit in sheet.hits:
            if hit.kind == "line" and hit.element_id == mark.line_id:
                return sheet, hit.x, hit.y + hit.height
    return None


def apply(project: Project, sheets: Sequence[Sheet]) -> None:
    for mark in project.marks:
        if (place := base(mark, sheets)) is None:
            continue
        sheet, dx, dy = place
        items = _items(mark, dx, dy)
        sheet.items += items
        x1, y1, x2, y2 = extent([part for item in items for part in (placed(item) if isinstance(item, Insert) else [item])])
        sheet.hits.append(Hit("mark", mark.id, x1 - GRAB, y1 - GRAB, x2 - x1 + 2 * GRAB, y2 - y1 + 2 * GRAB))


def stray(project: Project, sheets: Sequence[Sheet]) -> tuple[list[Mark], list[Mark]]:
    """Элементы, оставшиеся без листа, и элементы за его краем."""
    lost, out = [], []
    for mark in project.marks:
        if (place := base(mark, sheets)) is None:
            lost.append(mark)
            continue
        sheet, dx, dy = place
        width, height = sheet.size
        if not (0 <= mark.x + dx <= width and 0 <= mark.y + dy <= height):
            out.append(mark)
    return lost, out


def issues(project: Project, sheets: Sequence[Sheet]) -> list[Issue]:
    """Элемент, чья линия удалена, на чертёж не попадёт: об этом надо сказать."""
    lost, out = stray(project, sheets)
    found = []
    if lost:
        text = f"Элементов: {len(lost)}. Их линия или лист удалены, на чертёж они не попадут."
        found.append(Issue(Level.WARNING, "marks", "Вставленные элементы потеряли место", text))
    if out:
        text = f"Элементов: {len(out)}. Верните их на лист или удалите."
        found.append(Issue(Level.WARNING, "marks", "Вставленные элементы за краем листа", text))
    return found


def _items(mark: Mark, dx: float, dy: float) -> list[Segment | Label | Insert]:
    x, y = mark.x + dx, mark.y + dy
    if mark.kind == "symbol":
        items: list[Segment | Label | Insert] = [Insert(mark.symbol, x, y, mark.id, turn=mark.turn)]
        if mark.text:
            items.append(Label(mark.text, x + 6, y + 4, mark.height))
        return items
    if mark.kind == "text":
        return [Label(mark.text, x, y, mark.height, "left", mark.turn in (90, 270))]
    x2, y2 = mark.x2 + dx, mark.y2 + dy
    if mark.kind == "line":
        return [Segment(x, y, x2, y2, NORMAL, mark.dashed)]
    corners = [(x, y), (x2, y), (x2, y2), (x, y2), (x, y)]
    return [Segment(*a, *b, THIN if mark.dashed else NORMAL, mark.dashed) for a, b in pairwise(corners)]
