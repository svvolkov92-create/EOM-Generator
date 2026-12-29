"""Однолинейная схема щита в стиле мастерской: шины внизу, линии вверх, таблица над ними."""

from __future__ import annotations

import math
from collections.abc import Sequence

from eom_core.calc import BoardResult, LineResult, Result
from eom_core.loads import Demand, power_kw
from eom_core.model import Kind, Mode, Phase
from eom_core.protocol import num

from .sheet import NORMAL, THICK, Hit, Sheet, wrap

HEAD, COLUMN = 30.0, 26.0
LEFT, TOP = 20.0, 292.0
BUS_Y = 78.0
SYMBOL_Y = 200.0
PER_SHEET = 14
NAME_LIMIT = 14
ROWS = (
    ("Номер", 7.0),
    ("Потребитель", 30.0),
    ("Ру, кВт", 6.0),
    ("Рр, кВт", 6.0),
    ("cos φ", 6.0),
    ("Iр, А", 6.0),
    ("Длина, м", 6.0),
    ("ΔU, %", 6.0),
    ("Iк1, А", 6.0),
)
SYMBOLS = {
    Kind.FLATS: "FLATS",
    Kind.LIFT: "MOTOR",
    Kind.MOTOR: "MOTOR",
    Kind.FIRE: "MOTOR",
    Kind.LIGHT: "LAMP",
    Kind.EMERGENCY: "LAMP",
    Kind.SOCKET: "SOCKET",
    Kind.CLEANING: "SOCKET",
    Kind.HEAT: "HEATER",
}


def draw(result: Result, item: BoardResult) -> list[Sheet]:
    """Листы щита. Длинный щит продолжается на следующем листе, секции ВРУ — на разных."""
    lines = [result.lines[x.id] for x in item.board.lines]
    sections = sorted({x.line.section for x in lines}) if item.depth == 0 else []
    if len(sections) < 2:
        return _pages(result, item, lines, item.board.name, 0)
    pages: list[Sheet] = []
    for section in sections:
        part = [x for x in lines if x.line.section == section]
        pages += _pages(result, item, part, f"{item.board.name}, секция {section}", section)
    return pages


def _pages(result: Result, item: BoardResult, lines: list[LineResult], name: str, section: int) -> list[Sheet]:
    spare = math.ceil(len(lines) * result.project.settings.spare_slots / 100)
    cells: list[LineResult | None] = [*lines, *[None] * spare]
    chunks = [cells[i : i + PER_SHEET] for i in range(0, len(cells), PER_SHEET)] or [[]]
    sheets = []
    for index, chunk in enumerate(chunks):
        part = _part(index, len(chunks))
        sheet = Sheet(f"{item.board.id}-{section}-{index}", f"Принципиальная схема {'' if item.depth == 0 else 'щита '}{name}{part}", "А3")
        _table(sheet, result, chunk)
        _bus(sheet, item, len(chunk), index > 0, index < len(chunks) - 1)
        for i, cell in enumerate(chunk):
            x = LEFT + HEAD + COLUMN * (i + 0.5)
            if cell is None:
                sheet.line(x, BUS_Y, x, BUS_Y + 14, 0.18, True)
                sheet.text("Резерв", x + 1, BUS_Y + 18, 3, "left", True)
            else:
                _line(sheet, result, cell, x)
        if index == 0:
            _input(sheet, result, item, section)
        sheets.append(sheet)
    return sheets


def _part(index: int, total: int) -> str:
    if total == 1:
        return ""
    return " (начало)" if index == 0 else " (окончание)" if index == total - 1 else " (продолжение)"


def _table(sheet: Sheet, result: Result, cells: Sequence[LineResult | None]) -> None:
    right = LEFT + HEAD + COLUMN * max(len(cells), 1)
    y = TOP
    for title, height in ROWS:
        sheet.line(LEFT, y, right, y)
        y -= height
        sheet.text(title, LEFT + 2, y + height / 2 - 1.2, 2.8)
    sheet.line(LEFT, y, right, y, NORMAL)
    for i in range(len(cells) + 1):
        x = LEFT + HEAD + COLUMN * i
        sheet.line(x, y, x, TOP, NORMAL if i == 0 else 0.18)
    for i, cell in enumerate(cells):
        if cell is not None:
            _column(sheet, result, cell, LEFT + HEAD + COLUMN * (i + 0.5))


def _column(sheet: Sheet, result: Result, item: LineResult, x: float) -> None:
    load = item.line.load
    installed = power_kw(load) if load is not None else result.boards[item.line.board_id or ""].worst.installed_kw
    names = wrap(item.line.name, NAME_LIMIT, 7)
    values = (
        f"QF{item.number}",
        "",
        num(installed),
        num(item.p_kw),
        num(item.cos),
        num(item.current_a, 1),
        num(item.line.length_m, 1),
        num(item.drop_total),
        num(item.choice.ik1_end_a, 0),
    )
    y = TOP
    for (_, height), value in zip(ROWS, values, strict=True):
        y -= height
        sheet.text(value, x, y + height / 2 - 1.2, 2.8, "middle")
    middle = TOP - ROWS[0][1] - ROWS[1][1] / 2
    for i, row in enumerate(names):
        sheet.text(row, x, middle + ((len(names) - 1) / 2 - i) * 3.8 - 1.2, 2.5, "middle")


def _bus(sheet: Sheet, item: BoardResult, count: int, continued: bool, continues: bool) -> None:
    left, right = LEFT + HEAD - 4, LEFT + HEAD + COLUMN * max(count, 3)
    sheet.line(left, BUS_Y, right, BUS_Y, THICK)
    label = "3L" if item.phase is Phase.ABC else f"L{'ABC'.index(item.phase.value) + 1}"
    for offset, name in ((0.0, label), (-3.0, "N"), (-6.0, "PE")):
        if offset:
            sheet.line(left, BUS_Y + offset, right, BUS_Y + offset, 0.25, name == "PE")
        sheet.text(name, left - 1, BUS_Y + offset - 1, 2.5, "right")
    if continued:
        sheet.text("от предыдущего листа", left, BUS_Y - 11, 2.5)
    if continues:
        sheet.text("на следующий лист", right, BUS_Y - 11, 2.5, "right")


def _line(sheet: Sheet, result: Result, item: LineResult, x: float) -> None:
    choice, line = item.choice, item.line
    device, cable = choice.device, choice.cable
    sheet.dot(x, BUS_Y)
    sheet.insert("BREAKER", x, BUS_Y, line.id, TYPE=device.series, RATING=device.label, CABLE=f"{cable.brand} {cable.size}")
    top = BUS_Y + 14
    _phases(sheet, x, BUS_Y + 2, 3 if item.phase is Phase.ABC else 1)
    notes = [device.series, device.label, f"{num(device.icu_ka)} кА"]
    if device.rcd_ma:
        sheet.insert("RCD", x, top + 3)
        notes.append(f"{device.rcd_ma} мА, тип А")
    if device.arc:
        notes.append("УЗДП")
    for i, note in enumerate(notes):
        sheet.text(note, x + (4.2 if device.rcd_ma else 2.2), BUS_Y + 2.2 + 3.5 * (len(notes) - 1 - i), 2.5)
    sheet.line(x, top, x, SYMBOL_Y, NORMAL)
    laying = {"E": "лоток", "C": "по стене", "B2": "в трубе", "A2": "скрыто", "D1": "в земле"}[line.laying]
    sheet.text(f"{cable.brand} {cable.size}", x - 1.2, top + 10, 2.8, "left", True)
    text = f"{num(line.length_m, 1)} м, {laying}" + (f"; фаза {item.phase.value}" if item.phase is not Phase.ABC else "")
    sheet.text(text, x + 4, top + 10, 2.5, "left", True)
    if line.board_id:
        sheet.insert("BOARD", x, SYMBOL_Y, line.board_id)
        sheet.text(wrap(result.tree.boards[line.board_id].name, 14, 1)[0], x, SYMBOL_Y + 7, 2.8, "middle")
    elif line.load is not None:
        sheet.insert(SYMBOLS.get(line.load.kind, "LOAD"), x, SYMBOL_Y, line.id)
        mark = "резерв" if line.load.reserve else f"{line.load.qty} шт." if line.load.qty > 1 and line.load.kind is not Kind.FLATS else ""
        if line.load.kind is Kind.FLATS:
            mark = f"{line.load.qty} кв."
        sheet.text(mark, x + 5.5, SYMBOL_Y + 1, 2.5)
    sheet.hits.append(Hit("line", line.id, x - COLUMN / 2, BUS_Y - 2, COLUMN, TOP - BUS_Y + 2))


def _phases(sheet: Sheet, x: float, y: float, count: int) -> None:
    for i in range(count):
        sheet.line(x - 1.3, y + i * 0.9 - 0.9, x + 1.3, y + i * 0.9 + 0.9)


def _input(sheet: Sheet, result: Result, item: BoardResult, section: int) -> None:
    x = LEFT + HEAD + 4
    if item.depth == 0:
        demand = _root_input(sheet, result, x, section)
    else:
        demand = item.worst
        _board_input(sheet, result, item, x)
    _summary(sheet, demand, item, 122, 44)


def _root_input(sheet: Sheet, result: Result, x: float, section: int) -> Demand:
    entry = next((e for e in result.inputs if e.section == section), result.inputs[0])
    sheet.line(x, BUS_Y, x, 66, NORMAL)
    sheet.insert("BREAKER", x, 52)
    sheet.text(f"QF ввода {entry.section}: {entry.breaker}", x + 5, 58, 2.8)
    sheet.insert("METER", x, 42)
    sheet.line(x, 50, x, 52, NORMAL)
    sheet.text(f"Учёт: {entry.transformer}", x + 6, 45, 2.8)
    sheet.line(x, 38, x, 42, NORMAL)
    sheet.insert("SWITCH", x, 24)
    sheet.text(f"Переключатель вводов {entry.switch_a} А", x + 5, 30, 2.8)
    sheet.line(x, 12, x, 24, NORMAL)
    sheet.text("Ввод, см. наружные сети", x + 3, 14, 2.8)
    return entry.demand


def _board_input(sheet: Sheet, result: Result, item: BoardResult, x: float) -> None:
    parent, feeder = result.tree.feeder[item.board.id]
    line = result.lines[feeder.id]
    sheet.line(x, BUS_Y, x, 66, NORMAL)
    sheet.insert("SWITCH", x, 52)
    sheet.text(f"QS {item.switch}", x + 5, 58, 2.8)
    cable = f"{line.choice.cable.brand} {line.choice.cable.size}, {num(feeder.length_m, 1)} м"
    if feeder.reserved:
        sheet.line(x, 44, x, 52, NORMAL)
        sheet.insert("ATS", x, 38)
        for shift, name in ((-4.0, "ввод 1"), (4.0, "ввод 2")):
            sheet.line(x + shift, 26, x + shift, 38, NORMAL)
            sheet.text(name, x + shift - 0.8, 27, 2.2, "left", True)
        sheet.text(f"от {parent.name}, QF{line.number}, до переключателей", x + 8, 31, 2.8)
        sheet.text(f"2×{cable}", x + 8, 26, 2.8)
        return
    sheet.line(x, 26, x, 52, NORMAL)
    sheet.text(f"от {parent.name}, QF{line.number}", x + 3, 33, 2.8)
    sheet.text(cable, x + 3, 28, 2.8)


def _summary(sheet: Sheet, demand: Demand, item: BoardResult, x: float, y: float) -> None:
    cells = (
        ("Ру, кВт", num(demand.installed_kw)),
        ("Рр, кВт", num(demand.p_kw)),
        ("cos φ", num(demand.cos)),
        ("Iр, А", num(demand.current_a, 1)),
        ("Iк3, кА", num(item.ik3_ka)),
        ("ΔU, %", num(item.drop)),
    )
    sheet.box(x, y, 16 * len(cells), 14, NORMAL)
    sheet.line(x, y + 7, x + 16 * len(cells), y + 7)
    for i, (title, value) in enumerate(cells):
        if i:
            sheet.line(x + 16 * i, y, x + 16 * i, y + 14)
        sheet.text(title, x + 16 * i + 8, y + 9.2, 2.5, "middle")
        sheet.text(value, x + 16 * i + 8, y + 2.2, 2.8, "middle")
    fire = item.demands.get(Mode.FIRE)
    if fire and fire.p_kw > demand.p_kw + 0.005:
        sheet.text(f"{'Весь дом, режим' if item.depth == 0 else 'Режим'} «пожар»: Рр = {num(fire.p_kw)} кВт, Iр = {num(fire.current_a, 1)} А", x, y - 5, 2.8)
