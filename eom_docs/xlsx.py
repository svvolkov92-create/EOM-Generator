"""Таблицы в XLSX."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

from .tables import Cell, Table

SIDE = Side(style="thin", color="808080")
BORDER = Border(left=SIDE, right=SIDE, top=SIDE, bottom=SIDE)
MAX_WIDTH = 60
NAMES = {
    "loads": "Нагрузки",
    "faults": "Токи КЗ",
    "selectivity": "Селективность",
    "journal": "Кабельный журнал",
    "spec": "Спецификация",
    "changes": "Изменения",
    "sheets": "Листы",
}


def write(tables: Sequence[Table], path: Path, heading: str) -> None:
    book = Workbook()
    book.remove(book.active)
    for table in tables:
        sheet = book.create_sheet(NAMES.get(table.id, table.title[:31]))
        _put(sheet.cell(1, 1), f"{heading}. {table.title}")
        sheet.cell(1, 1).font = Font(bold=True, size=12)
        for column, title in enumerate(table.columns, 1):
            cell = sheet.cell(3, column)
            _put(cell, title)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            cell.border = BORDER
        for number, row in enumerate(table.rows, 4):
            for column, value in enumerate(row, 1):
                cell = sheet.cell(number, column)
                _put(cell, value)
                cell.border = BORDER
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if isinstance(value, float):
                    cell.number_format = "0.00"
        for column, title in enumerate(table.columns, 1):
            longest = max((len(str(r[column - 1])) for r in table.rows if isinstance(r[column - 1], str)), default=0)
            sheet.column_dimensions[get_column_letter(column)].width = min(MAX_WIDTH, max(9, len(title) * 0.7, longest * 0.95))
        sheet.freeze_panes = "A4"
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.print_title_rows = "3:3"
        if table.note:
            _put(sheet.cell(len(table.rows) + 5, 1), table.note)
    book.save(path)


def _put(cell, value: Cell) -> None:  # type: ignore[no-untyped-def]
    """Текст проекта всегда остаётся текстом: «=…» из названия не должно стать формулой."""
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"
