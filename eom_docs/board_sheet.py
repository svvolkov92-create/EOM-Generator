"""Однолинейная схема щита: ввод и шины сверху, линии вниз, таблица под ними."""

from __future__ import annotations

import math
from collections.abc import Sequence

from eom_core.calc import BoardResult, LineResult, Result
from eom_core.loads import Demand, power_kw
from eom_core.model import Kind, Load, Mode, Phase
from eom_core.protocol import num

from .sheet import NORMAL, THICK, Hit, Sheet, wrap
from .tables import route_text

HEAD, COLUMN = 30.0, 26.0
LEFT, TOP = 20.0, 292.0
BUS_Y = 224.0
SYMBOL_Y = 159.0
TABLE_TOP = 148.0
PER_SHEET = 14
NAME_LIMIT = 14
DEVICE = 14.0
# Название строки, высота, поле для правки щелчком (пусто — считается программой)
ROWS = (
    ("Номер", 6.0, ""),
    ("Потребитель", 23.0, "name"),
    ("Фаза", 5.5, "phase"),
    ("Ру, кВт", 5.5, "load"),
    ("Рр, кВт", 5.5, "load"),
    ("cos φ", 5.5, "load"),
    ("Iр, А", 5.5, ""),
    ("Длина, м", 5.5, "length"),
    ("Прокладка", 9.0, "route"),
    ("ΔU, %", 5.5, ""),
    ("Iк1, А", 5.5, ""),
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
                sheet.line(x, BUS_Y, x, BUS_Y - DEVICE, 0.18, True)
                sheet.text("Резерв", x + 1, BUS_Y - DEVICE - 16, 3, "left", True)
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
    y = TABLE_TOP
    for title, height, _ in ROWS:
        sheet.line(LEFT, y, right, y, NORMAL if y == TABLE_TOP else 0.18)
        y -= height
        sheet.text(title, LEFT + 2, y + height / 2 - 1.2, 2.8)
    sheet.line(LEFT, y, right, y, NORMAL)
    for i in range(len(cells) + 1):
        x = LEFT + HEAD + COLUMN * i
        sheet.line(x, y, x, TABLE_TOP, NORMAL if i == 0 else 0.18)
    for i, cell in enumerate(cells):
        if cell is not None:
            _column(sheet, result, cell, LEFT + HEAD + COLUMN * i)


def _column(sheet: Sheet, result: Result, item: LineResult, left: float) -> None:
    line, load = item.line, item.line.load
    installed = power_kw(load) if load is not None else result.boards[line.board_id or ""].worst.installed_kw
    values: dict[str, list[str]] = {
        "Номер": [f"QF{item.number}"],
        "Потребитель": wrap(line.name, NAME_LIMIT, 6),
        "Фаза": ["A, B, C" if item.phase is Phase.ABC else item.phase.value],
        "Ру, кВт": [num(installed)],
        "Рр, кВт": [num(item.p_kw) + ("*" if line.fixed else "")],
        "cos φ": [num(item.cos)],
        "Iр, А": [num(item.current_a, 1)],
        "Длина, м": [num(line.length_m, 1)],
        "Прокладка": wrap(route_text(line), 17, 3),
        "ΔU, %": [num(item.drop_total)],
        "Iк1, А": [num(item.choice.ik1_end_a, 0)],
    }
    sheet.hits.append(Hit("line", line.id, left, _table_bottom(), COLUMN, BUS_Y + 2 - _table_bottom()))
    y = TABLE_TOP
    for title, height, field in ROWS:
        y -= height
        rows = values[title]
        size = 2.8 if len(rows) == 1 and title != "Прокладка" else 2.4 if title == "Потребитель" else 2.1
        step = size * 1.42
        for i, row in enumerate(rows):
            sheet.text(row, left + COLUMN / 2, y + height / 2 + ((len(rows) - 1) / 2 - i) * step - size * 0.43, size, "middle")
        if field:
            sheet.hits.append(Hit("cell", line.id, left, y, COLUMN, height, field))


def _table_bottom() -> float:
    return TABLE_TOP - sum(height for _, height, _ in ROWS)


def _bus(sheet: Sheet, item: BoardResult, count: int, continued: bool, continues: bool) -> None:
    left, right = LEFT + HEAD - 4, LEFT + HEAD + COLUMN * max(count, 3)
    sheet.line(left, BUS_Y, right, BUS_Y, THICK)
    label = "3L" if item.phase is Phase.ABC else f"L{'ABC'.index(item.phase.value) + 1}"
    for offset, name in ((0.0, label), (3.0, "N"), (6.0, "PE")):
        if offset:
            sheet.line(left, BUS_Y + offset, right, BUS_Y + offset, 0.25, name == "PE")
        sheet.text(name, left - 1, BUS_Y + offset - 1, 2.5, "right")
    if continued:
        sheet.text("от предыдущего листа", left, BUS_Y + 9, 2.5)
    if continues:
        sheet.text("на следующий лист", right, BUS_Y + 9, 2.5, "right")


def _line(sheet: Sheet, result: Result, item: LineResult, x: float) -> None:
    choice, line = item.choice, item.line
    device, cable = choice.device, choice.cable
    low = BUS_Y - DEVICE
    sheet.dot(x, BUS_Y)
    sheet.insert("BREAKER", x, low, line.id, TYPE=device.series, RATING=device.label, CABLE=f"{cable.brand} {cable.size}")
    _phases(sheet, x, low + 1.5, 3 if item.phase is Phase.ABC else 1)
    notes = [device.series, device.label, f"{num(device.icu_ka)} кА"]
    if device.rcd_ma:
        sheet.insert("RCD", x, low - 2)
        notes.append(f"{device.rcd_ma} мА, тип А")
    if device.arc:
        notes.append("УЗДП")
    for i, note in enumerate(notes):
        sheet.text(note, x + (4.2 if i > 2 and device.rcd_ma else 2.2), BUS_Y - 4 - 3.5 * i, 2.5)
    sheet.line(x, low, x, SYMBOL_Y, NORMAL)
    sheet.text(f"{cable.brand} {cable.size}", x - 1.2, SYMBOL_Y + 3, 2.8, "left", True)
    sheet.hits.append(Hit("cell", line.id, x - COLUMN / 2, low - 6, COLUMN, DEVICE + 6, "device"))
    sheet.hits.append(Hit("cell", line.id, x - COLUMN / 2, SYMBOL_Y + 1, COLUMN, low - 7 - SYMBOL_Y, "cable"))
    _target(sheet, result, item, x)


def _target(sheet: Sheet, result: Result, item: LineResult, x: float) -> None:
    line = item.line
    if line.board_id:
        sheet.insert("BOARD", x, SYMBOL_Y, line.board_id)
        sheet.text(wrap(result.tree.boards[line.board_id].name, 14, 1)[0], x, SYMBOL_Y - 9, 2.8, "middle")
        sheet.hits.append(Hit("board", line.board_id, x - COLUMN / 2, SYMBOL_Y - 10, COLUMN, 10.5))
        return
    if line.load is None:
        return
    sheet.insert(SYMBOLS.get(line.load.kind, "LOAD"), x, SYMBOL_Y, line.id)
    sheet.text(_mark(line.load), x + 5.2, SYMBOL_Y - 5, 2.5)


def _mark(load: Load) -> str:
    if load.kind is Kind.FLATS:
        return f"{load.qty} кв."
    if load.reserve:
        return "резерв"
    return f"{load.qty} шт." if load.qty > 1 else ""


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
    _summary(sheet, demand, item, 160, 258)


def _root_input(sheet: Sheet, result: Result, x: float, section: int) -> Demand:
    entry = next((e for e in result.inputs if e.section == section), result.inputs[0])
    sheet.text("Ввод, см. наружные сети", x + 3, 286, 2.8)
    sheet.line(x, 288, x, 282, NORMAL)
    sheet.insert("SWITCH", x, 268)
    sheet.text(f"Переключатель вводов {entry.switch_a} А", x + 5, 274, 2.8)
    sheet.line(x, 268, x, 264, NORMAL)
    sheet.insert("METER", x, 256)
    sheet.text(f"Учёт: {entry.transformer}", x + 6, 259, 2.8)
    sheet.line(x, 256, x, 252, NORMAL)
    sheet.insert("BREAKER", x, 238)
    sheet.text(f"QF ввода {entry.section}: {entry.breaker}", x + 5, 244, 2.8)
    sheet.line(x, 238, x, BUS_Y, NORMAL)
    return entry.demand


def _board_input(sheet: Sheet, result: Result, item: BoardResult, x: float) -> None:
    parent, feeder = result.tree.feeder[item.board.id]
    line = result.lines[feeder.id]
    cable = f"{line.choice.cable.brand} {line.choice.cable.size}"
    sheet.insert("SWITCH", x, 242)
    sheet.text(f"QS {item.switch}", x + 5, 248, 2.8)
    sheet.line(x, 242, x, BUS_Y, NORMAL)
    text = x + 3
    if feeder.reserved:
        text = x + 8
        sheet.insert("ATS", x, 260)
        sheet.line(x, 256, x, 260, NORMAL)
        for shift, name in ((-4.0, "ввод 1"), (4.0, "ввод 2")):
            sheet.line(x + shift, 266, x + shift, 280, NORMAL)
            sheet.text(name, x + shift - 0.8, 268, 2.2, "left", True)
        cable = f"2×{cable}"
    else:
        sheet.line(x, 256, x, 280, NORMAL)
    sheet.text(f"от {parent.name}, QF{line.number}" + (", до переключателей" if feeder.reserved else ""), text, 277, 2.8)
    sheet.text(cable, text, 272, 2.8)
    sheet.text(f"{num(feeder.length_m, 1)} м, {route_text(feeder)}", text, 267, 2.8)
    for i, field in enumerate(("device", "cable", "length")):
        sheet.hits.append(Hit("cell", feeder.id, text - 1, 275.5 - 5 * i, 90, 5, field))


def _summary(sheet: Sheet, demand: Demand, item: BoardResult, x: float, y: float) -> None:
    cells = (
        ("Ру, кВт", num(demand.installed_kw)),
        ("Рр, кВт", num(demand.p_kw)),
        ("cos φ", num(demand.cos)),
        ("Iр, А", num(demand.current_a, 1)),
        ("Iк3, кА", num(item.ik3_ka)),
        ("ΔU, %", num(item.drop)),
    )
    sheet.text(item.board.name, x, y + 20, 5)
    sheet.box(x, y, 18 * len(cells), 14, NORMAL)
    sheet.line(x, y + 7, x + 18 * len(cells), y + 7)
    for i, (title, value) in enumerate(cells):
        if i:
            sheet.line(x + 18 * i, y, x + 18 * i, y + 14)
        sheet.text(title, x + 18 * i + 9, y + 9.2, 2.5, "middle")
        sheet.text(value, x + 18 * i + 9, y + 2.2, 2.8, "middle")
    fire = item.demands.get(Mode.FIRE)
    if fire and fire.p_kw > demand.p_kw + 0.005:
        whose = "Весь дом, режим" if item.depth == 0 else "Режим"
        sheet.text(f"{whose} «пожар»: Рр = {num(fire.p_kw)} кВт, Iр = {num(fire.current_a, 1)} А", x, y - 5, 2.8)
    if any(line.fixed for line in item.board.lines):
        sheet.text("* нагрузка задана инженером", x, y - 10, 2.5)
