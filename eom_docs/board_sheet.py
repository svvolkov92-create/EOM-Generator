"""Однолинейная схема щита: ввод и шины сверху, линии вниз по этажам, таблица под ними."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from eom_core.calc import BoardResult, InputResult, LineResult, Result, meter_text
from eom_core.loads import Demand, power_kw
from eom_core.model import Kind, Load, Mode, Phase
from eom_core.protocol import num

from .needs import draw_needs
from .sheet import FORMATS, NORMAL, STAMP, THICK, Hit, Sheet, smallest_format, wrap
from .tables import route_text, short_name

HEAD, COLUMN = 30.0, 26.0
LEFT, RIGHT = 20.0, 5.0
TABLE_TOP = 148.0
GROUP_GAP = 10.0  # между секциями шин на общем листе ВРУ
DEVICE = 14.0
CABLE = 51.0  # место под подпись кабеля
INPUT = 73.0  # от шин до верхней рамки
LEVEL = 14.0
MIN_LEVEL = 9.0
NAME_LIMIT = 14
LOW_FORMATS = ("А3", "А4×3", "А4×4", "А4×5")
HIGH_FORMATS = ("А2", "А3×3", "А3×4")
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
    Kind.COOKER: "HEATER",
}
CONTROL = {"photo": "фотореле", "sensor": "датчик движ.", "contactor": "контактор"}


@dataclass(frozen=True, slots=True)
class Group:
    """Линии на одних шинах. section 0 — обычный щит, 3 — линии через АВР, подключённые до аппаратов секций."""

    section: int
    cells: tuple[LineResult | None, ...]


@dataclass(frozen=True, slots=True)
class Layout:
    """Высоты листа зависят от числа этажей на схеме."""

    levels: tuple[str, ...]  # сверху вниз
    row: float

    @property
    def area(self) -> float:
        return max(11.0, self.row * len(self.levels))

    @property
    def bus(self) -> float:
        return TABLE_TOP + self.area + CABLE + DEVICE

    @property
    def height(self) -> float:
        return self.bus + INPUT

    def symbol_y(self, level: str) -> float:
        if not self.levels:
            return TABLE_TOP + 11.0
        return TABLE_TOP + self.row * (len(self.levels) - self.levels.index(level)) - 1.0


def draw(result: Result, item: BoardResult) -> list[Sheet]:
    """Листы щита. ВРУ с секциями — на одном листе, если помещается; длинный щит продолжается на следующем."""
    lines = [result.lines[x.id] for x in item.board.lines]
    layout = _layout(result, lines)
    if item.depth == 0 and item.board is result.tree.root:
        groups = _groups(result, lines)
        if len(groups) > 1:
            width = _width(groups)
            name = smallest_format(width, layout.height, LOW_FORMATS if not layout.levels else (*LOW_FORMATS, *HIGH_FORMATS))
            if name:
                return [_whole(result, item, groups, layout, name)]
            pages: list[Sheet] = []
            for group in groups:
                title = "линии через АВР" if group.section == 3 else f"секция {group.section}"
                pages += _pages(result, item, [x for x in group.cells if x], f"{item.board.name}, {title}", group.section, layout)
            return pages
    return _pages(result, item, lines, item.board.name, 0, layout)


def _layout(result: Result, lines: Sequence[LineResult]) -> Layout:
    """Этажи — в порядке проекта, незнакомые выше всех. Если этажей слишком много, строк нет: отметка остаётся в журнале."""
    used = {x.line.level for x in lines}
    if not used - {""}:
        return Layout((), LEVEL)
    known = [x for x in result.project.info.levels if x in used]
    order = [*([""] if "" in used else []), *known, *sorted(used - set(known) - {""})]
    room = FORMATS["А2"][1] - 5 - INPUT - DEVICE - CABLE - TABLE_TOP
    row = min(LEVEL, room / len(order))
    return Layout(tuple(reversed(order)), row) if row >= MIN_LEVEL else Layout((), LEVEL)


def _groups(result: Result, lines: list[LineResult]) -> list[Group]:
    spare = result.project.settings.spare_slots / 100
    found = []
    for section in sorted({x.line.section for x in lines if not x.line.reserved}):
        own = [x for x in lines if x.line.section == section and not x.line.reserved]
        found.append(Group(section, (*own, *[None] * math.ceil(len(own) * spare))))
    if reserved := [x for x in lines if x.line.reserved]:
        found.append(Group(3, tuple(reserved)))
    return found


def _width(groups: Sequence[Group]) -> float:
    count = sum(max(1, len(g.cells)) for g in groups)
    return LEFT + HEAD + COLUMN * count + GROUP_GAP * (len(groups) - 1) + RIGHT + 5


def _whole(result: Result, item: BoardResult, groups: list[Group], layout: Layout, name: str) -> Sheet:
    """ВРУ целиком: оба ввода, секции шин и линии через АВР."""
    sheet = Sheet(f"{item.board.id}-0-0", f"Принципиальная схема {item.board.name}", name)
    x = LEFT + HEAD
    starts = []
    for index, group in enumerate(groups):
        starts.append(x)
        _titles(sheet, layout, LEFT if index == 0 else x, x + COLUMN * max(1, len(group.cells)), index == 0)
        _columns(sheet, result, group, x, layout)
        _table(sheet, result, group.cells, x)  # после линий: щелчок по ячейке важнее щелчка по колонке
        x += COLUMN * max(1, len(group.cells)) + GROUP_GAP
    for group, left in zip(groups, starts, strict=True):
        if group.section != 3:
            _bus(sheet, item, left, max(1, len(group.cells)), layout, first=left == starts[0], title=f"Секция {group.section}")
    _inputs(sheet, result, groups, starts, layout)
    top = FORMATS[name][1]
    _modes(sheet, item, max(FORMATS[name][0] - 5 - 82, 0), top - 12)
    draw_needs(sheet, result, [c for g in groups for c in g.cells if c], LEFT + 2, 58, FORMATS[name][0] - STAMP[0] - 12)
    _footnotes(sheet, result, [c for g in groups for c in g.cells if c])
    return sheet


def _pages(result: Result, item: BoardResult, lines: list[LineResult], name: str, section: int, layout: Layout) -> list[Sheet]:
    spare = math.ceil(len(lines) * result.project.settings.spare_slots / 100)
    cells: list[LineResult | None] = [*lines, *[None] * spare]
    formats = HIGH_FORMATS if layout.levels and layout.height > FORMATS["А3"][1] else LOW_FORMATS
    need = LEFT + HEAD + COLUMN * max(len(cells), 1) + RIGHT
    page_format = smallest_format(need, layout.height, formats) or formats[-1]
    per_sheet = int((FORMATS[page_format][0] - LEFT - HEAD - RIGHT) // COLUMN)
    chunks = [cells[i : i + per_sheet] for i in range(0, len(cells), per_sheet)] or [[]]
    sheets = []
    kind = "" if item.depth == 0 and item.board.role != "flat" else "квартирного щита " if item.board.role == "flat" else "щита "
    for index, chunk in enumerate(chunks):
        sheet = Sheet(f"{item.board.id}-{section}-{index}", f"Принципиальная схема {kind}{name}{_part(index, len(chunks))}", page_format)
        left = LEFT + HEAD
        _titles(sheet, layout, LEFT, left + COLUMN * max(1, len(chunk)), True)
        _bus(sheet, item, left, max(3, len(chunk)), layout, first=True)
        if index > 0:
            sheet.text("от предыдущего листа", left, layout.bus + 9, 2.5)
        if index < len(chunks) - 1:
            sheet.text("на следующий лист", left + COLUMN * len(chunk), layout.bus + 9, 2.5, "right")
        _columns(sheet, result, Group(section, tuple(chunk)), left, layout)
        _table(sheet, result, chunk, left)
        if index == 0:
            _input(sheet, result, item, section, layout)
            draw_needs(sheet, result, lines, LEFT + 2, 58, FORMATS[page_format][0] - STAMP[0] - 12)
            _footnotes(sheet, result, lines)
        sheets.append(sheet)
    return sheets


def _part(index: int, total: int) -> str:
    if total == 1:
        return ""
    return " (начало)" if index == 0 else " (окончание)" if index == total - 1 else " (продолжение)"


# --- таблица под схемой ---------------------------------------------------------------------------------------------


def _titles(sheet: Sheet, layout: Layout, left: float, right: float, first: bool) -> None:
    """Строки таблицы и этажи над ней."""
    y = TABLE_TOP
    for title, height, _ in ROWS:
        sheet.line(left, y, right, y, NORMAL if y == TABLE_TOP else 0.18)
        y -= height
        if first:
            sheet.text(title, LEFT + 2, y + height / 2 - 1.2, 2.8)
    sheet.line(left, y, right, y, NORMAL)
    for i, level in enumerate(layout.levels):
        top = TABLE_TOP + layout.row * (len(layout.levels) - i)
        sheet.line(left, top, right, top, 0.18, True)
        if first:
            rows = wrap(level or "не указан", 15, 2)
            for j, row in enumerate(rows):
                sheet.text(row, LEFT + 2, top - layout.row / 2 + (len(rows) / 2 - 1 - j) * 3.6 + 0.6, 2.5)


def _table(sheet: Sheet, result: Result, cells: Sequence[LineResult | None], left: float) -> None:
    bottom = _table_bottom()
    for i in range(max(1, len(cells)) + 1):
        x = left + COLUMN * i
        sheet.line(x, bottom, x, TABLE_TOP, NORMAL if i == 0 else 0.18)
    for i, cell in enumerate(cells):
        if cell is not None:
            _column(sheet, result, cell, left + COLUMN * i)


def _column(sheet: Sheet, result: Result, item: LineResult, left: float) -> None:
    line, load = item.line, item.line.load
    installed = power_kw(load) if load is not None else result.boards[line.board_id or ""].worst.installed_kw
    values: dict[str, list[str]] = {
        "Номер": [f"QF{item.number}"],
        "Потребитель": wrap(line.name + (f", поз. {line.position}" if line.position else ""), NAME_LIMIT, 6),
        "Фаза": [_phase_text(result, item)],
        "Ру, кВт": [num(installed)],
        "Рр, кВт": [num(item.p_kw) + ("*" if line.fixed else "")],
        "cos φ": [num(item.cos)],
        "Iр, А": [num(item.current_a, 1)],
        "Длина, м": [num(line.length_m, 1)],
        "Прокладка": wrap(route_text(line), 17, 3),
        "ΔU, %": [num(item.drop_total)],
        "Iк1, А": [num(item.choice.ik1_end_a, 0)],
    }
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


def _phase_text(result: Result, item: LineResult) -> str:
    if item.phase is Phase.ABC:
        return "A, B, C"
    return "L" if result.tree.boards[item.board_id].role == "flat" else item.phase.value


def _table_bottom() -> float:
    return TABLE_TOP - sum(height for _, height, _ in ROWS)


# --- линии ----------------------------------------------------------------------------------------------------------


def _bus(sheet: Sheet, item: BoardResult, left: float, count: int, layout: Layout, *, first: bool, title: str = "") -> None:
    start, right = left - (4 if first else 0), left + COLUMN * count
    sheet.line(start, layout.bus, right, layout.bus, THICK)
    label = "3L" if item.phase is Phase.ABC else "L" if item.board.role == "flat" else f"L{'ABC'.index(item.phase.value) + 1}"
    for offset, name in ((0.0, label), (3.0, "N"), (6.0, "PE")):
        if offset:
            sheet.line(start, layout.bus + offset, right, layout.bus + offset, 0.25, name == "PE")
        if first:
            sheet.text(name, start - 1, layout.bus + offset - 1, 2.5, "right")
    if title:
        sheet.text(title, right, layout.bus + 8, 3, "right")


def _columns(sheet: Sheet, result: Result, group: Group, left: float, layout: Layout) -> None:
    for i, cell in enumerate(group.cells):
        x = left + COLUMN * (i + 0.5)
        if cell is None:
            sheet.line(x, layout.bus, x, layout.bus - DEVICE, 0.18, True)
            sheet.text("Резерв", x + 1, layout.bus - DEVICE - 16, 3, "left", True)
        else:
            _line(sheet, result, cell, x, layout, twin=group.section == 3)


def _line(sheet: Sheet, result: Result, item: LineResult, x: float, layout: Layout, *, twin: bool) -> None:
    choice, line = item.choice, item.line
    device, cable = choice.device, choice.cable
    bus, low = layout.bus, layout.bus - DEVICE
    symbol = layout.symbol_y(line.level)
    text = f"{cable.brand} {cable.size}"
    data = {"TYPE": device.series, "RATING": device.label, "CABLE": text}
    # Сначала вся колонка, потом её части: щелчок достаётся верхней области.
    sheet.hits.append(Hit("line", line.id, x - COLUMN / 2, _table_bottom(), COLUMN, bus + 2 - _table_bottom()))
    if twin:  # от обоих вводов, до аппаратов секций
        for shift in (-4.0, 4.0):
            sheet.insert("BREAKER", x + shift, low, line.id, **data)
            sheet.line(x + shift, low, x + shift, low - 4, NORMAL)
        sheet.line(x - 4, low - 4, x + 4, low - 4, NORMAL)
        text = f"2×{text}"
    else:
        sheet.dot(x, bus)
        sheet.insert("BREAKER", x, low, line.id, **data)
    _phases(sheet, x, low - 6 if twin else low + 1.5, 3 if item.phase is Phase.ABC else 1)
    _notes(sheet, result, item, x + (4 if twin else 0), bus, low)
    end = low - (4 if twin else 0)
    if line.control:
        sheet.insert("CONTACTOR", x, low - 9, line.id)
        sheet.line(x, low, x, low - 1, NORMAL)
        end = low - 9
    sheet.line(x, end, x, symbol, NORMAL)
    label = TABLE_TOP + layout.area + 3
    sheet.text(text, x - 1.2, label, 2.8, "left", True)
    sheet.hits.append(Hit("cell", line.id, x - COLUMN / 2, low - 6, COLUMN, DEVICE + 6, "device"))
    sheet.hits.append(Hit("cell", line.id, x - COLUMN / 2, label - 2, COLUMN, low - 7 - label + 2, "cable"))
    _target(sheet, result, item, x, symbol)


def _notes(sheet: Sheet, result: Result, item: LineResult, x: float, bus: float, low: float) -> None:
    device, line = item.choice.device, item.line
    notes = [device.series, device.label, f"{num(device.icu_ka)} кА"]
    if device.rcd_ma:
        sheet.insert("RCD", x, low - 2)
        notes.append(f"{device.rcd_ma} мА, тип А")
    notes += ["УЗДП"] if device.arc else []
    notes += ["РН"] if line.id in result.tree.fire_trips else []
    notes += [f"КМ, {CONTROL[line.control]}" if line.control != "contactor" else "КМ"] if line.control else []
    for i, note in enumerate(notes):
        sheet.text(note, x + (4.2 if i > 2 and device.rcd_ma else 2.2), bus - 4 - 3.5 * i, 2.5 if len(note) < 13 else 2.0)


def _target(sheet: Sheet, result: Result, item: LineResult, x: float, y: float) -> None:
    line = item.line
    if line.board_id:
        sheet.insert("BOARD", x, y, line.board_id)
        sheet.text(wrap(short_name(result.tree.boards[line.board_id]), 15, 1)[0], x, y - 8.6, 2.5, "middle")
        sheet.hits.append(Hit("board", line.board_id, x - COLUMN / 2, y - 9.5, COLUMN, 10))
        return
    if line.load is None:
        return
    sheet.insert(SYMBOLS.get(line.load.kind, "LOAD"), x, y, line.id)
    sheet.text(_mark(line.load), x + 5.2, y - 5, 2.5)


def _mark(load: Load) -> str:
    if load.kind is Kind.FLATS:
        return f"{load.qty} кв."
    if load.reserve:
        return "резерв"
    return f"{load.qty} шт." if load.qty > 1 else ""


def _phases(sheet: Sheet, x: float, y: float, count: int) -> None:
    for i in range(count):
        sheet.line(x - 1.3, y + i * 0.9 - 0.9, x + 1.3, y + i * 0.9 + 0.9)


def _footnotes(sheet: Sheet, result: Result, lines: Sequence[LineResult]) -> None:
    notes = []
    if any(x.line.id in result.tree.fire_trips for x in lines):
        notes.append("РН — независимый расцепитель: отключение по сигналу пожарной сигнализации.")
    if any(x.line.reserved for x in lines):
        notes.append("Взаиморезервируемые кабели прокладываются по разным трассам (СП 6.13130.2025, п. 5.1).")
    if any(x.line.fixed for x in lines):
        notes.append("* — нагрузка задана инженером.")
    for i, note in enumerate(notes):
        sheet.text(note, LEFT + 2, _table_bottom() - 4.2 - 3.6 * i, 2.5)


# --- вводы ----------------------------------------------------------------------------------------------------------


def _inputs(sheet: Sheet, result: Result, groups: list[Group], starts: list[float], layout: Layout) -> None:
    """Два ввода проходят над секциями; каждая секция берёт любой из них своим переключателем."""
    bus = layout.bus
    entries = {e.section: e for e in result.inputs}
    sections = [(g, x) for g, x in zip(groups, starts, strict=True) if g.section != 3]
    two = len(sections) > 1
    first, second = bus + 66, bus + 62
    right = max(x for _, x in sections) + 21
    left = LEFT + HEAD - 6
    if two:
        for y, name in ((first, "Ввод 1"), (second, "Ввод 2")):
            sheet.line(left, y, right + 8, y, NORMAL)
            sheet.text(name, left - 1, y - 1, 2.5, "right")
    nodes = []
    for number, (group, x0) in enumerate(sections):
        entry = entries.get(group.section) or result.inputs[0]
        x = x0 + 15
        nodes.append((x, bus + 41 - 4 * number))
        _section_input(
            sheet,
            entry,
            meter_text(result.project, entry.transformer),
            x,
            bus,
            (first, second) if two and number == 0 else (second, first) if two else (first, None),
        )
    reserved = next(((g, x) for g, x in zip(groups, starts, strict=True) if g.section == 3), None)
    if reserved:
        _taps(sheet, reserved[0], reserved[1], nodes, layout)


def _section_input(sheet: Sheet, entry: InputResult, meter: str, x: float, bus: float, feeds: tuple[float, float | None]) -> None:
    own, other = feeds
    if other is None:
        sheet.insert("SWITCH", x, bus + 44)
        sheet.line(x, bus + 58, x, own, NORMAL)
        sheet.text("Ввод, см. наружные сети", x + 3, own - 2, 2.5)
        title = f"QS {entry.switch_a} А"
    else:
        sheet.insert("CHANGEOVER", x, bus + 44)
        for shift, y in ((-4.0, own), (4.0, other)):
            sheet.line(x + shift, bus + 58, x + shift, y, NORMAL)
            sheet.dot(x + shift, y)
        title = f"Переключатель вводов {entry.switch_a} А"
    sheet.text(title, x + 7, bus + 51, 2.5)
    sheet.line(x, bus + 44, x, bus + 34, NORMAL)
    sheet.insert("METER", x, bus + 26)
    sheet.text(f"Учёт: {meter}", x + 6, bus + 29, 2.5)
    sheet.line(x, bus + 26, x, bus + 23, NORMAL)
    sheet.insert("BREAKER", x, bus + 9)
    sheet.text(f"QF ввода {entry.section}: {entry.breaker}", x + 5, bus + 15, 2.5)
    sheet.line(x, bus + 9, x, bus, NORMAL)
    sheet.dot(x, bus)
    # УЗИП до аппарата секции: предохранитель и ограничитель на шину PE
    spd = x - 11
    sheet.line(x, bus + 36, spd, bus + 36, NORMAL)
    sheet.dot(x, bus + 36)
    sheet.insert("SPD", spd, bus + 36)
    sheet.line(spd, bus + 12, spd, bus + 6, NORMAL)
    sheet.dot(spd, bus + 6)
    sheet.text("УЗИП I+II", spd - 3.6, bus + 13, 2.2, "left", True)
    d = entry.demand
    sheet.text(f"Рр = {num(d.p_kw)} кВт, Iр = {num(d.current_a, 1)} А, cos φ = {num(d.cos)}", x + 5, bus + 20, 2.5)


def _taps(sheet: Sheet, group: Group, left: float, nodes: list[tuple[float, float]], layout: Layout) -> None:
    """Отвод к АВР: после переключателей, до аппаратов защиты секций (СП 6.13130.2025, п. 5.1)."""
    last = left + COLUMN * (len(group.cells) - 0.5)
    for index, (x, y) in enumerate(nodes[:2] if len(nodes) > 1 else [nodes[0], nodes[0]]):
        shift = -4.0 if index == 0 else 4.0
        level = y if len(nodes) > 1 else y - 4 * index
        sheet.dot(x, level)
        sheet.line(x, level, last + shift, level, NORMAL)
        for i in range(len(group.cells)):
            column = left + COLUMN * (i + 0.5) + shift
            sheet.line(column, level, column, layout.bus, NORMAL)
            if len(group.cells) > 1 and i < len(group.cells) - 1:
                sheet.dot(column, level)
    sheet.text("к АВР", last + 5, nodes[-1][1] - 5, 2.5)


def _input(sheet: Sheet, result: Result, item: BoardResult, section: int, layout: Layout) -> None:
    x = LEFT + HEAD + 4
    if item.board.role == "flat":
        demand = item.worst
        _panel_input(sheet, result, item, x, layout.bus)
    elif item.depth == 0:
        entry = next((e for e in result.inputs if e.section == section), result.inputs[0])
        demand = entry.demand
        _section_input(sheet, entry, meter_text(result.project, entry.transformer), x + 6, layout.bus, (layout.bus + 66, None))
    else:
        demand = item.worst
        _board_input(sheet, result, item, x, layout.bus)
    _summary(sheet, demand, item, 180, layout.bus + 34)


def _panel_input(sheet: Sheet, result: Result, item: BoardResult, x: float, bus: float) -> None:
    sheet.insert("SWITCH", x, bus + 18)
    sheet.text(f"QS {item.switch}", x + 5, bus + 24, 2.8)
    sheet.line(x, bus + 18, x, bus, NORMAL)
    sheet.line(x, bus + 32, x, bus + 58, NORMAL)
    users = result.tree.users(item.board)
    sheet.text("от этажного щита", x + 3, bus + 53, 2.8)
    if users:
        cable = result.lines[users[0][1].id].choice.cable
        sheet.text(f"{cable.brand} {cable.size}", x + 3, bus + 48, 2.8)
    sheet.text(f"Квартир: {result.tree.copies(item.board) if users else 0}. Расчёт — для самой удалённой.", x + 3, bus + 43, 2.8)


def _board_input(sheet: Sheet, result: Result, item: BoardResult, x: float, bus: float) -> None:
    parent, feeder = result.tree.feeder[item.board.id]
    line = result.lines[feeder.id]
    cable = f"{line.choice.cable.brand} {line.choice.cable.size}"
    sheet.insert("SWITCH", x, bus + 21)
    sheet.text(f"QS {item.switch}", x + 5, bus + 27, 2.8)
    if item.meter:
        sheet.line(x, bus + 21, x, bus + 18.5, NORMAL)
        sheet.insert("METER", x, bus + 10.5)
        sheet.line(x, bus + 10.5, x, bus, NORMAL)
        sheet.text(f"Учёт: {meter_text(result.project, item.meter)}", x + 6, bus + 13.5, 2.5)
    else:
        sheet.line(x, bus + 21, x, bus, NORMAL)
    text = x + 3
    if feeder.reserved:
        text = x + 8
        sheet.insert("ATS", x, bus + 38)
        sheet.line(x, bus + 35, x, bus + 38, NORMAL)
        for shift, name in ((-4.0, "ввод 1"), (4.0, "ввод 2")):
            sheet.line(x + shift, bus + 44, x + shift, bus + 58, NORMAL)
            sheet.text(name, x + shift - 0.8, bus + 46, 2.2, "left", True)
        cable = f"2×{cable}"
    else:
        sheet.line(x, bus + 35, x, bus + 58, NORMAL)
    sheet.text(f"от {parent.name}, QF{line.number}" + (", до аппаратов секций" if feeder.reserved else ""), text, bus + 55, 2.8)
    sheet.text(cable, text, bus + 50, 2.8)
    sheet.text(f"{num(feeder.length_m, 1)} м, {route_text(feeder)}", text, bus + 45, 2.8)
    for i, field in enumerate(("device", "cable", "length")):
        sheet.hits.append(Hit("cell", feeder.id, text - 1, bus + 53.5 - 5 * i, 90, 5, field))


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
    if item.board.enclosure:
        sheet.text(item.board.enclosure, x, y + 15.4, 2.5)
    sheet.box(x, y, 18 * len(cells), 14, NORMAL)
    sheet.line(x, y + 7, x + 18 * len(cells), y + 7)
    for i, (title, value) in enumerate(cells):
        if i:
            sheet.line(x + 18 * i, y, x + 18 * i, y + 14)
        sheet.text(title, x + 18 * i + 9, y + 9.2, 2.5, "middle")
        sheet.text(value, x + 18 * i + 9, y + 2.2, 2.8, "middle")
    fire = item.demands.get(Mode.FIRE)
    if fire and item.depth and fire.p_kw > demand.p_kw + 0.005:
        sheet.text(f"Режим «пожар»: Рр = {num(fire.p_kw)} кВт, Iр = {num(fire.current_a, 1)} А", x, y - 5, 2.8)
    if item.board.role == "fire":
        sheet.text("Фасад красный. Табличка «Не отключать! Питание систем противопожарной защиты!»", x, y - 10, 2.5)


def _modes(sheet: Sheet, item: BoardResult, x: float, y: float) -> None:
    """Нагрузка всего дома по режимам."""
    sheet.text("Нагрузка ВРУ", x, y, 3.5)
    names = {Mode.ONE_INPUT: "Один ввод", Mode.FIRE: "Пожар"}
    rows = [("Режим", "Рр, кВт", "Iр, А", "cos φ")]
    rows += [(names[m], num(d.p_kw), num(d.current_a, 1), num(d.cos)) for m, d in item.demands.items() if m in names]
    widths = (26.0, 19.0, 19.0, 14.0)
    for i, row in enumerate(rows):
        base = y - 9 - 5.5 * i
        sheet.box(x, base, sum(widths), 5.5, 0.18)
        left = x
        for text, width in zip(row, widths, strict=True):
            sheet.text(text, left + 1.5, base + 1.6, 2.5)
            left += width
