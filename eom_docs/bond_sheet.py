"""Схемы основной и дополнительной систем уравнивания потенциалов."""

from __future__ import annotations

from collections.abc import Sequence

from eom_core import bonding
from eom_core.calc import Result
from eom_core.model import Bond
from eom_core.protocol import num
from eom_core.tables import table

from .sheet import FRAME, NORMAL, THICK, THIN, Sheet, smallest_format, wrap

STEP, WIDEST, LEFT = 25.0, 38.0, 40.0
BAR_Y, BOX_TOP, BOX_HEIGHT = 200.0, 122.0, 30.0
FORMATS = ("А3", "А4×3", "А4×4", "А4×5")


def draw(result: Result) -> list[Sheet]:
    found = bonding.calculate(result)
    root = result.tree.root.name
    main = [b for b in result.project.bonds if b.kind != "local"]
    local = [b for b in result.project.bonds if b.kind == "local"]
    sheets = []
    if main:
        size = f"не менее {num(found.pe_mm2)} мм² меди"
        data = table("bonding")
        notes = [
            f"Сечение ГЗШ — не менее PE (PEN) питающей линии: {data['bar_clause']}.",
            f"Проводники основной системы — не менее половины наибольшего PE ({num(found.pe_mm2)} мм²), от 6 до 25 мм² меди: {data['main']['clause']}.",
            "Присоединения к ГЗШ — болтовые, разборные. Проводники жёлто-зелёные.",
        ]
        sheets.append(_scheme("bonds-main", "Основная система уравнивания потенциалов", (root, "Шина PE"), f"ГЗШ, {size}", main, found, notes))
    if local:
        notes = [
            f"Проводники без механической защиты — не менее 4 мм² меди: {table('bonding')['local']['clause']}.",
            "Коробка уравнивания потенциалов ставится в каждой ванной и душевой.",
        ]
        source = ("Квартирный щит", "Шина PE")
        sheets.append(_scheme("bonds-local", "Дополнительная система уравнивания потенциалов ванной", source, "Шина КУП", local, found, notes))
    return sheets


def _scheme(key: str, title: str, source: tuple[str, str], bar: str, bonds: Sequence[Bond], found: bonding.Bonding, notes: Sequence[str]) -> Sheet:
    width = LEFT + STEP * (len(bonds) + 1) + 20
    sheet = Sheet(key, title, smallest_format(width, 0, FORMATS) or FORMATS[-1])
    step = min(WIDEST, (sheet.size[0] - FRAME[2] - LEFT - 10) / len(bonds))
    right = LEFT + step * len(bonds)
    sheet.text(title, sheet.size[0] / 2 + 7, 270, 5, "middle")
    sheet.box(LEFT, BAR_Y + 26, 60, 18, NORMAL)
    sheet.text(source[0], LEFT + 30, BAR_Y + 36, 3.5, "middle")
    sheet.text(source[1], LEFT + 30, BAR_Y + 29.5, 2.8, "middle")
    sheet.line(LEFT + 12, BAR_Y, LEFT + 12, BAR_Y + 26, NORMAL, True)
    sheet.line(LEFT, BAR_Y, right, BAR_Y, 1.4)
    sheet.text(bar, LEFT + 16, BAR_Y + 3, 3.5)
    for index, bond in enumerate(bonds):
        x = LEFT + step * (index + 0.5)
        sheet.dot(x, BAR_Y)
        sheet.line(x, BAR_Y, x, BOX_TOP, NORMAL)
        length = f", {num(bond.length_m, 1)} м" if bond.length_m else ""
        sheet.text(wrap(f"{bonding.conductor(bond, found)}{length}", 42, 1)[0], x - 1.5, BOX_TOP + 4, 2.8, "left", True)
        sheet.text(str(index + 1), x + 2, BAR_Y - 5, 2.5)
        if bond.kind == "ground":
            for i, half in enumerate((6.0, 4.0, 2.0)):
                sheet.line(x - half, BOX_TOP - 2.0 * i, x + half, BOX_TOP - 2.0 * i, THICK)
            top = BOX_TOP - 8
        else:
            sheet.box(x - step / 2 + 1.5, BOX_TOP - BOX_HEIGHT, step - 3, BOX_HEIGHT, THIN)
            top = BOX_TOP - 1
        rows = wrap(bond.name, max(6, int((step - 4) / 1.75)), 6)
        for i, row in enumerate(rows):
            sheet.text(row, x, top - 4 - 3.9 * i, 2.5, "middle")
    for i, note in enumerate(notes):
        sheet.text(f"{i + 1}. {note}", LEFT, 80 - 5.5 * i, 2.8)
    return sheet
