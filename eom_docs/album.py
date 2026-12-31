"""Комплект чертежей: порядок листов, рамки и основные надписи."""

from __future__ import annotations

from datetime import date

from eom_core.calc import Result

from . import board_sheet, floor_sheet, frame, index_sheet, tree_sheet
from .sheet import Sheet


def build(result: Result, today: date, *, draft: bool) -> list[Sheet]:
    sheets = tree_sheet.draw(result)
    for board in (*result.tree.ordered, *result.tree.panels):
        sheets += (floor_sheet if board.floors else board_sheet).draw(result, result.boards[board.id])
    sheets = [*index_sheet.draw(result, sheets), *sheets]
    return framed(result, sheets, today, draft=draft)


def framed(result: Result, sheets: list[Sheet], today: date, *, draft: bool) -> list[Sheet]:
    for number, sheet in enumerate(sheets, 1):
        frame.draw(sheet, result.project.info, number, len(sheets), today, draft)
    return sheets
