"""Комплект чертежей: порядок листов, рамки и основные надписи."""

from __future__ import annotations

import hashlib
from datetime import date

from eom_core.calc import Result

from . import board_sheet, bond_sheet, floor_sheet, frame, index_sheet, marks, tree_sheet
from .sheet import Sheet


def build(result: Result, today: date, *, draft: bool) -> list[Sheet]:
    return framed(result, drawn(result), today, draft=draft)


def drawn(result: Result) -> list[Sheet]:
    """Листы без рамок: с вставленными элементами, но без номеров и дат. По ним сравниваются версии проекта."""
    sheets = tree_sheet.draw(result)
    for board in (*result.tree.ordered, *result.tree.panels):
        sheets += (floor_sheet if board.floors else board_sheet).draw(result, result.boards[board.id])
    sheets += bond_sheet.draw(result)
    sheets = [*index_sheet.draw(result, sheets), *sheets]
    marks.apply(result.project, sheets)
    return sheets


def prints(sheets: list[Sheet]) -> dict[str, str]:
    """Отпечаток содержания каждого листа без рамки: по нему видно, какие листы изменились."""
    return {s.id: hashlib.sha256(repr((s.title, s.format, s.items)).encode()).hexdigest()[:12] for s in sheets}


def framed(result: Result, sheets: list[Sheet], today: date, *, draft: bool) -> list[Sheet]:
    for number, sheet in enumerate(sheets, 1):
        frame.draw(sheet, result.project.info, number, len(sheets), today, draft)
    return sheets
