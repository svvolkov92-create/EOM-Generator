"""Структурная схема электроснабжения: все щиты объекта деревом."""

from __future__ import annotations

from eom_core.calc import Result
from eom_core.model import Board, Line, Phase
from eom_core.protocol import num

from .sheet import FORMATS, NORMAL, STAMP, THICK, Hit, Sheet, wrap

SLOT, LEVEL, BOX_W, BOX_H = 46.0, 48.0, 40.0, 18.0
MARGIN_X, MARGIN_TOP = 25.0, 22.0
SECTION_GAP = 9.0  # место под подписи секций ВРУ


def draw(result: Result) -> list[Sheet]:
    places = _layout(result)
    slots = max(x for x, _ in places.values()) + 1
    depth = max(level for _, level in places.values())
    two = len({_group(line) for line in result.tree.root.lines if line.board_id}) > 1
    gap = SECTION_GAP if two else 0.0
    need_w = slots * SLOT + MARGIN_X + 10
    need_h = MARGIN_TOP + gap + depth * LEVEL + BOX_H + STAMP[1] + 15
    name = next((n for n in ("А3", "А2", "А3×3", "А1") if FORMATS[n][0] >= need_w and FORMATS[n][1] >= need_h), "А1")
    width, height = FORMATS[name]
    # Объект больше А1 ужимается: формат не растёт, схема остаётся на одном листе.
    scale = min(1.0, (width - MARGIN_X - 10) / (slots * SLOT), (height - need_h + depth * LEVEL) / (depth * LEVEL) if depth else 1.0)
    sheet = Sheet("tree", "Структурная схема электроснабжения", name)
    shift = MARGIN_X + (width - MARGIN_X - 10 - slots * SLOT * scale) / 2

    def at(board: Board) -> tuple[float, float]:
        slot, level = places[board.id]
        return shift + (slot + 0.5) * SLOT * scale, height - MARGIN_TOP - (level * LEVEL + (gap if level else 0)) * scale

    root_x, root_y = at(result.tree.root)
    sheet.line(root_x, root_y, root_x, root_y + 9, NORMAL)
    sheet.text(f"Ввод, Iр = {num(result.boards[result.tree.root.id].worst.current_a, 1)} А", root_x + 3, root_y + 5, 2.8)
    for board in result.tree.ordered:
        _box(sheet, result, board, *at(board), scale)
        children = [(line, result.tree.boards[line.board_id]) for line in _in_order(result, board) if line.board_id]
        if not children:
            continue
        x, y = at(board)
        bus = y - (BOX_H + 4) * scale
        xs = [at(child)[0] for _, child in children]
        sheet.line(x, y - BOX_H * scale, x, bus, NORMAL)
        if two and board is result.tree.root:
            bus = _sections(sheet, [_group(line) for line, _ in children], xs, (x, bus), scale)
        else:
            sheet.line(min(x, *xs), bus, max(x, *xs), bus, THICK)
        for (line, child), child_x in zip(children, xs, strict=True):
            _feeder(sheet, result, line.id, child_x, bus, at(child)[1], scale)
    return [sheet]


def _layout(result: Result) -> dict[str, tuple[float, int]]:
    places: dict[str, tuple[float, int]] = {}
    free = 0

    def place(board: Board, level: int) -> float:
        nonlocal free
        children = [place(result.tree.boards[x.board_id], level + 1) for x in _in_order(result, board) if x.board_id]
        if children:
            slot = (children[0] + children[-1]) / 2
        else:
            slot = float(free)
            free += 1
        places[board.id] = (slot, level)
        return slot

    place(result.tree.root, 0)
    return places


def _in_order(result: Result, board: Board) -> list[Line]:
    """Линии ВРУ сгруппированы по секциям, остальные — как в щите."""
    return sorted(board.lines, key=_group) if board is result.tree.root else board.lines


def _group(line: Line) -> int:
    """Секция шин; 3 — через АВР от обоих вводов."""
    return 3 if line.reserved else line.section


def _sections(sheet: Sheet, numbers: list[int], xs: list[float], top: tuple[float, float], k: float) -> float:
    """Секции шин ВРУ: отдельные шины, подписи и области, куда можно перетащить щит. Возвращает уровень шин."""
    x, y = top
    bus = y - SECTION_GAP * k
    middles = []
    for number in sorted(set(numbers)):
        own = [a for a, n in zip(xs, numbers, strict=True) if n == number]
        left, right = min(own) - 4 * k, max(own) + 4 * k
        middles.append((left + right) / 2)
        sheet.line(left, bus, right, bus, THICK)
        sheet.line(middles[-1], bus, middles[-1], y, NORMAL)
        if number == 3:  # у таких линий уже есть подпись «АВР»
            continue
        sheet.text(f"Секция {number}", left, bus + 1.6 * k, 3 * k)
        wide = SLOT * k / 2
        sheet.hits.append(Hit("section", str(number), min(own) - wide, bus - 1.5 * k, max(own) - min(own) + 2 * wide, 8 * k))
    sheet.line(min(x, *middles), y, max(x, *middles), y, NORMAL)
    return bus


def _box(sheet: Sheet, result: Result, board: Board, x: float, y: float, k: float) -> None:
    item = result.boards[board.id]
    w, h = BOX_W * k, BOX_H * k
    sheet.box(x - w / 2, y - h, w, h, THICK if item.depth == 0 else NORMAL)
    own = sum(1 for line in board.lines if line.load is not None)
    if board.floors:
        detail = f"ЩЭ: {len(board.floors)}, квартир: {len(board.floors) * own}"
    else:
        phase = f"фаза {item.phase.value}, " if item.phase is not Phase.ABC else ""
        detail = phase + (f"своих линий: {own}" if own else "только щиты")
    rows = [
        (wrap(board.name, 24, 1)[0], 4.0 if len(board.name) <= 14 else 2.8, 6.0),
        (f"Рр {num(item.worst.p_kw, 1)} кВт, Iр {num(item.worst.current_a, 1)} А", 2.5, 11.0),
        (detail, 2.5, 15.5),
    ]
    for text, size, down in rows:
        sheet.text(text, x, y - down * k, size * k, "middle")
    sheet.hits.append(Hit("board", board.id, x - w / 2, y - h, w, h))


def _feeder(sheet: Sheet, result: Result, line_id: str, x: float, top: float, bottom: float, k: float) -> None:
    item = result.lines[line_id]
    choice = item.choice
    sheet.line(x, top, x, bottom, NORMAL)
    for sign in (1, -1):
        sheet.line(x - 1.2 * k, top - (5 + 1.2 * sign) * k, x + 1.2 * k, top - (5 - 1.2 * sign) * k, NORMAL)
    rows = (
        f"QF{item.number} {choice.device.label}",
        choice.cable.brand,
        f"{choice.cable.size}, {num(item.line.length_m, 0)} м",
        f"ΔU {num(item.drop_total)} %",
        f"Iк1 {num(choice.ik1_end_a, 0)} А",
    )
    for i, row in enumerate(rows):
        sheet.text(row, x + 2 * k, top - (6 + 4.2 * i) * k, 2.5 * k)
    for i, name in ((0, "device"), (1, "cable"), (2, "length")):
        sheet.hits.append(Hit("cell", line_id, x + 1.5 * k, top - (7.2 + 4.2 * i) * k, (SLOT / 2 - 2) * k, 4.2 * k, name))
    if item.line.reserved:
        sheet.text("АВР", x - 2 * k, top - 14 * k, 2.8 * k, "right")
