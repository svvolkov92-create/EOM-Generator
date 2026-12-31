"""Схема этажного щита: стояк посередине, ответвления к квартирам в обе стороны, рядом — таблица фаз."""

from __future__ import annotations

from eom_core.calc import FLAT_SWITCH_A, BoardResult, LineResult, Result, switch
from eom_core.floors import flat_number
from eom_core.model import Phase
from eom_core.protocol import num

from .sheet import NORMAL, Hit, Sheet
from .tables import floor_tap, route_text

CENTER_X, TOP_Y = 132.0, 262.0
WIRES = ("L1", "L2", "L3", "N", "PE")
WIRE_STEP = 5.0
BRANCH_STEP = 25.0
RIGHT_SHIFT = BRANCH_STEP / 2  # правые ответвления между левыми: на одной высоте линии разных фаз сливались бы в одну
REACH = 92.0
TABLE_X, TABLE_TOP = 262.0, 262.0
MIN_COLUMN, MAX_COLUMN = 9.5, 18.0


def draw(result: Result, item: BoardResult) -> list[Sheet]:
    board = item.board
    sheet = Sheet(f"{board.id}-0-0", f"Принципиальная схема этажного щита. {board.name}", "А3")
    rows = (len(board.lines) + 1) // 2
    bottom = TOP_Y - 20 - max(rows, 1) * BRANCH_STEP - (RIGHT_SHIFT if len(board.lines) > 1 else 0)
    _riser(sheet, result, item, bottom)
    first = switch(result.project, FLAT_SWITCH_A).split()[0]
    for index, line in enumerate(board.lines):
        side = -1 if index < rows else 1
        _branch(sheet, first, result.lines[line.id], index, side, TOP_Y - 20 - (index % rows) * BRANCH_STEP - (RIGHT_SHIFT if side > 0 else 0))
    _names(sheet, result, item, bottom)
    _phase_table(sheet, result, item)
    return [sheet]


def _wire_x(name: str) -> float:
    return CENTER_X + (WIRES.index(name) - 2) * WIRE_STEP


def _wire(phase: Phase) -> str:
    return "L1, L2, L3" if phase is Phase.ABC else WIRES["ABC".index(phase.value)]


def _riser(sheet: Sheet, result: Result, item: BoardResult, bottom: float) -> None:
    for name in WIRES:
        x = _wire_x(name)
        sheet.line(x, bottom - 8, x, TOP_Y + 8, 0.25, name == "PE")
        sheet.text(name, x, TOP_Y + 9.5, 2.5, "middle")
    sheet.box(CENTER_X - REACH + 14, bottom + 4, 2 * REACH - 28, TOP_Y - bottom - 6, NORMAL, True)
    parent, feeder = result.tree.feeder[item.board.id]
    line = result.lines[feeder.id]
    cable = f"{line.choice.cable.brand} {line.choice.cable.size}"
    sheet.text(f"Стояк от {parent.name}, QF{line.number}: {line.choice.device.series} {line.choice.device.label}", CENTER_X + 14, bottom - 3, 2.8)
    sheet.text(cable, CENTER_X + 14, bottom - 8, 2.8)
    if line.choice.cable.build == "busbar":
        sheet.text(f"Ответвительные коробки: 3P {floor_tap(result, item.board)} А на каждый щит", CENTER_X + 14, bottom - 18, 2.8)
    sheet.text(f"{num(feeder.length_m, 1)} м до верхнего щита, {route_text(feeder)}", CENTER_X + 14, bottom - 13, 2.8)
    for i, field in enumerate(("device", "cable", "length")):
        sheet.hits.append(Hit("cell", feeder.id, CENTER_X + 13, bottom - 4.5 - 5 * i, 100, 5, field))


def _branch(sheet: Sheet, first: str, item: LineResult, index: int, side: int, y: float) -> None:
    line, device, cable = item.line, item.choice.device, item.choice.cable
    phase = _wire(item.phase)
    taps = ("L1", "L2", "L3") if item.phase is Phase.ABC else (phase,)

    def at(distance: float) -> float:
        return CENTER_X + side * distance

    for name in taps:
        sheet.dot(_wire_x(name), y)
    inner = _wire_x(taps[0] if side > 0 else taps[-1])  # линия проходит через все свои точки
    sheet.line(inner, y, at(22), y, NORMAL)
    sheet.dot(_wire_x("N"), y - 4)
    sheet.line(_wire_x("N"), y - 4, at(22), y - 4)
    for d1, d2, title in ((22, 31, first), (52, 61, device.series)):
        for wire in (0.0, -4.0):
            width = NORMAL if not wire else 0.18
            sheet.line(at(d1), y + wire, at(d2 - 1.5), y + wire + 3.2, width)
            sheet.line(at(d2), y + wire, at(d2 + (3 if d2 == 31 else 9)), y + wire, width)
        sheet.text(title, at((d1 + d2) / 2), y + 8.5, 2.5, "middle")
    sheet.text("3P 63 А" if item.phase is Phase.ABC else "2P 63 А", at(26.5), y + 5, 2.5, "middle")
    sheet.text(device.label + (" + УЗДП" if device.arc else ""), at(56.5), y + 5, 2.5, "middle")
    left = min(at(34), at(48))
    sheet.box(left, y - 6, 14, 8, NORMAL)
    sheet.text("Wh", left + 7, y - 3.4, 3, "middle")
    for wire in (0.0, -4.0):
        sheet.line(at(48), y + wire, at(52), y + wire, NORMAL if not wire else 0.18)
    sheet.line(at(70), y - 4, at(74), y)
    sheet.line(at(70), y, at(84), y, NORMAL)
    sheet.dot(_wire_x("PE"), y - 9)
    sheet.line(_wire_x("PE"), y - 9, at(66), y - 9, 0.18, True)
    sheet.line(at(66), y - 9, at(74), y, 0.18, True)
    for tip in (1.4, -1.4):
        sheet.line(at(84), y + tip, at(89), y, NORMAL)
    anchor_x = at(91)
    sheet.text(f"ЩК-{index + 1}", anchor_x, y + 3, 3, "right" if side < 0 else "left")
    for i, text in enumerate((cable.brand, f"{cable.size}, {num(line.length_m, 1)} м", route_text(line), f"фаза {phase}")):
        sheet.text(text, at(79.5), y - 5 - 3.3 * i, 2.2, "right" if side < 0 else "left")
    x0 = min(at(20), at(92))
    sheet.hits.append(Hit("line", line.id, x0, y - 18, 72, 30))
    sheet.hits.append(Hit("cell", line.id, min(at(51), at(68)), y - 6, 17, 17, "device"))
    outside = min(at(79), at(106))
    for i, field in enumerate(("cable", "length", "route", "phase")):
        sheet.hits.append(Hit("cell", line.id, outside, y - 5.8 - 3.3 * i, 27, 3.3, field))


def _names(sheet: Sheet, result: Result, item: BoardResult, bottom: float) -> None:
    board = item.board
    names = ", ".join(f.name for f in board.floors)
    y = min(bottom - 24, 60.0)
    rows = (
        f"Щиты: {names[:92]}{'…' if len(names) > 92 else ''}",
        f"Одинаковых щитов: {len(board.floors)}. Квартир на стояке: {len(board.floors) * len(board.lines)}.",
        f"Рр = {num(item.worst.p_kw)} кВт, Iр = {num(item.worst.current_a, 1)} А, ΔU до верхнего щита {num(item.drop)} %.",
        "Фазы показаны для нижнего этажа, для остальных — по таблице.",
    )
    for i, row in enumerate(rows):
        sheet.text(row, 26, y - 6 * i, 2.8)


def _phase_table(sheet: Sheet, result: Result, item: BoardResult) -> None:
    """Таблица фазировки: этажи сверху вниз, как в здании."""
    board = item.board
    floors = list(enumerate(board.floors))[::-1]
    count = max(1, len(board.lines))
    width = max(MIN_COLUMN, min(MAX_COLUMN, 118 / count))
    height = min(7.0, (TABLE_TOP - 86) / (len(floors) + 1))
    size = min(2.8, height * 0.45)
    right = TABLE_X + 30 + width * count
    sheet.text("Таблица фазировки квартир", TABLE_X, TABLE_TOP + 4, 3.5)
    y = TABLE_TOP
    for level in range(len(floors) + 2):
        sheet.line(TABLE_X, y - level * height, right, y - level * height, NORMAL if level < 2 else 0.18)
    last = y - (len(floors) + 1) * height
    for x in (TABLE_X, *(TABLE_X + 30 + width * i for i in range(count + 1))):
        sheet.line(x, last, x, y)
    sheet.text("Этаж, щит", TABLE_X + 2, y - height / 2 - size / 2, size)
    for i in range(count):
        sheet.text(f"ЩК-{i + 1}", TABLE_X + 30 + width * (i + 0.5), y - height / 2 - size / 2, min(size, width / 5), "middle")
    for row, (index, floor) in enumerate(floors, 1):
        base = y - (row + 0.5) * height - size / 2
        sheet.text(f"{floor.number}, {floor.name}", TABLE_X + 2, base, size)
        for i, line in enumerate(board.lines):
            phase = result.tree.floor_phase(board, line, index)
            text = f"кв. {flat_number(board, index, i)}: {_wire(phase)}"
            sheet.text(text, TABLE_X + 30 + width * (i + 0.5), base, min(size, width / (9 if phase is Phase.ABC else 7)), "middle")
