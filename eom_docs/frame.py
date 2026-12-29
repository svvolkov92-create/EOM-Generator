"""Рамка, боковые графы и основная надпись по форме 3 ГОСТ Р 21.101."""

from __future__ import annotations

from datetime import date

from eom_core.model import Info

from .sheet import FRAME, STAMP, THICK, Sheet, wrap

COLUMNS = (0.0, 10.0, 20.0, 30.0, 40.0, 55.0, 65.0)
HEADERS = ("Изм.", "Кол.уч", "Лист", "№ док.", "Подп.", "Дата")


def draw(sheet: Sheet, info: Info, number: int, total: int, today: date, draft: bool) -> None:
    width, height = sheet.size
    left, bottom, right, top = FRAME
    sheet.box(0, 0, width, height)
    sheet.box(left, bottom, width - left - right, height - bottom - top, THICK)
    _side(sheet, left, bottom)
    x, y = width - right - STAMP[0], bottom
    _stamp(sheet, info, x, y, number, total, today)
    if draft:
        sheet.text("ЧЕРНОВИК. Есть ошибки проверки, выпускать нельзя", left + 4, height - top - 6, 3.5)


def _side(sheet: Sheet, left: float, bottom: float) -> None:
    for y, h, title in ((bottom, 25, "Инв. № подл."), (bottom + 25, 35, "Подп. и дата"), (bottom + 60, 25, "Взам. инв. №")):
        sheet.box(left - 12, y, 5, h, 0.35)
        sheet.box(left - 7, y, 7, h, 0.35)
        sheet.text(title, left - 8.5, y + 2, 2.5, "left", True)


def _stamp(sheet: Sheet, info: Info, x: float, y: float, number: int, total: int, today: date) -> None:
    w, h = STAMP
    sheet.box(x, y, w, h, THICK)
    for i in range(1, 11):
        sheet.line(x, y + 5 * i, x + COLUMNS[-1], y + 5 * i, 0.7 if i in (5, 6) else 0.18)
    for column in COLUMNS[1:]:
        low = 30 if column in (10.0, 30.0) else 0
        sheet.line(x + column, y + low, x + column, y + h, THICK)
    for offset in (15, 30, 45):
        sheet.line(x + 65, y + offset, x + w, y + offset, THICK)
    sheet.line(x + 135, y, x + 135, y + 30, THICK)
    sheet.line(x + 135, y + 25, x + w, y + 25, THICK)
    for offset in (150, 165):
        sheet.line(x + offset, y + 15, x + offset, y + 30, THICK)
    for title, a, b in zip(HEADERS, COLUMNS, COLUMNS[1:], strict=False):
        sheet.text(title, x + (a + b) / 2, y + 31.5, 2, "middle")
    people = ((25, "Разраб.", info.author), (20, "Пров.", info.checker), (0, "ГИП", info.chief))
    for offset, role, name in people:
        sheet.text(role, x + 1, y + offset + 1.4, 2.5)
        sheet.text(wrap(name, 12, 1)[0], x + 21, y + offset + 1.4, 2.5)
        if name:
            sheet.text(today.strftime("%m.%y"), x + 60, y + offset + 1.4, 2.5, "middle")
    sheet.text(info.code, x + 125, y + 48, 5, "middle")
    _centered(sheet, info.name, x + 125, y + 37.5, 52, 3.5)
    _centered(sheet, "Силовое электрооборудование, электрическое освещение", x + 100, y + 22.5, 30, 3)
    _centered(sheet, sheet.title, x + 100, y + 7.5, 32, 3)
    for shift, title, value in ((142.5, "Стадия", info.stage), (157.5, "Лист", str(number)), (175.0, "Листов", str(total))):
        sheet.text(title, x + shift, y + 26.4, 2.5, "middle")
        sheet.text(value, x + shift, y + 18, 3.5, "middle")
    _centered(sheet, info.company, x + 160, y + 7.5, 22, 3.5)


def _centered(sheet: Sheet, text: str, x: float, y: float, limit: int, size: float) -> None:
    rows = wrap(text, limit, 3)
    step = size * 1.45
    for i, row in enumerate(rows):
        sheet.text(row, x, y + ((len(rows) - 1) / 2 - i) * step - size / 2, size, "middle")
