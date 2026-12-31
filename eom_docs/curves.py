"""Карта селективности: характеристики соседних аппаратов на одной сетке «ток — время»."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from eom_core import guard
from eom_core.calc import LineResult, Result
from eom_core.guard import Verdict
from eom_core.protocol import num
from eom_core.selection import Device
from eom_core.tables import table

from .sheet import NORMAL, THIN, Circle, Sheet, wrap
from .tables import VERDICTS

LEFT, BOTTOM, WIDTH, HEIGHT = 38.0, 128.0, 158.0, 134.0
SHORTEST, LONGEST = 0.01, 10000.0  # с
Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Step:
    name: str
    device: Device


def chain(result: Result, item: LineResult) -> list[Step]:
    """Аппараты от ввода до линии, а для питающей линии — ещё и самый неудобный аппарат под ней."""
    tree = result.tree
    board = tree.boards[item.board_id]
    steps = []
    below = guard.worst_below(result, item)
    if below is not None:
        steps.append(_step(result, below))
    current: LineResult | None = item
    while current is not None:
        steps.append(_step(result, current))
        board = tree.boards[current.board_id]
        if board.role == "flat":
            users = [result.lines[x.id] for _, x in tree.users(board)]
            current = min(users, key=lambda x: x.choice.device.trip_low_a, default=None)
        else:
            feeder = tree.feeder.get(board.id)
            current = result.lines[feeder[1].id] if feeder else None
    top = next(x for x in (item, *_ancestors(result, item)) if x.board_id == tree.root.id) if board is tree.root else None
    entry = next((x for x in result.inputs if top and x.section == top.line.section and not top.line.reserved), None)
    if entry:
        steps.append(Step(f"{tree.root.name}, ввод {entry.section}", guard.input_device(entry)))
    return steps


def _ancestors(result: Result, item: LineResult) -> list[LineResult]:
    tree, found = result.tree, []
    board = tree.boards[item.board_id]
    if board.role == "flat" and (users := tree.users(board)):
        found.append(result.lines[min(users, key=lambda u: result.lines[u[1].id].choice.device.trip_low_a)[1].id])
        board = tree.boards[found[-1].board_id]
    for step in reversed(tree.path(board)[1:]):
        found.append(result.lines[tree.feeder[step.id][1].id])
    return found


def _step(result: Result, item: LineResult) -> Step:
    return Step(f"{result.tree.boards[item.board_id].name}, QF{item.number}", item.choice.device)


def draw(result: Result, item: LineResult) -> Sheet:
    steps = chain(result, item)
    sheet = Sheet(f"curves-{item.line.id}", f"Карта селективности. {steps[0].name}", "А4")
    below = guard.worst_below(result, item)
    lowest = below or item
    fault_max = next(c.limit for c in lowest.choice.conditions if c.key == "breaking") * 1000
    low = 10 ** math.floor(math.log10(min(s.device.rated_a for s in steps)))
    high = 10 ** math.ceil(math.log10(max(fault_max, *(s.device.trip_high_a for s in steps)) * 1.01))
    grid = _Grid(sheet, low, high)
    grid.draw()
    for number, step in enumerate(steps, 1):
        grid.band(step.device, number)
    grid.fault(lowest.choice.ik1_end_a, f"Iк min {num(lowest.choice.ik1_end_a, 0)} А")
    grid.fault(fault_max, f"Iк max {num(fault_max, 0)} А")
    _legend(sheet, steps, fault_max)
    return sheet


def all_sheets(result: Result) -> list[Sheet]:
    """По карте на каждую питающую линию; одинаковые сочетания аппаратов не повторяются."""
    seen, sheets = set(), []
    for board in result.tree.ordered:
        for line in board.lines:
            item = result.lines[line.id]
            if guard.worst_below(result, item) is None:
                continue
            key = tuple((s.device.series, s.device.label) for s in chain(result, item))
            if key not in seen:
                seen.add(key)
                sheets.append(draw(result, item))
    return sheets


def bounds(device: Device) -> tuple[list[Point], list[Point]]:
    """Две границы зоны срабатывания: (ток, А; время, с)."""
    low, high, amps = device.trip_low_a, device.trip_high_a, device.rated_a
    if device.magnetic:
        return [(low, LONGEST), (low, SHORTEST)], [(high, LONGEST), (high, SHORTEST)]
    data = table("devices")["thermal"]["moulded" if device.moulded else "modular"]
    long = data["long_s"][amps >= 63 if device.moulded else amps > 63]
    if device.moulded:
        # Между 1,3 Iн и мгновенной зоной каталог ВА88 даёт только график: верхняя граница условная.
        at3 = next(s for limit, s in data["at3_s"] if amps <= limit)
        near = min(low / amps, 3) * amps
        lower = [(data["hold"] * amps, LONGEST), (data["hold"] * amps, long), (near, at3 * (3 * amps / near) ** 2)]
        upper = [(data["trip"] * amps, LONGEST), (data["trip"] * amps, long), (high, 10 * at3 * (3 * amps / high) ** 2)]
        return [*lower, (low, at3 * (3 * amps / low) ** 2), (low, SHORTEST)], [*upper, (high, SHORTEST)]
    slow = data["check_s"][1 if amps <= 32 else 2]
    at_low = data["at_low_s"][device.curve][amps > 32]
    lower = [(data["hold"] * amps, LONGEST), (data["hold"] * amps, long), (data["check"] * amps, data["check_s"][0]), (low, 0.1), (low, SHORTEST)]
    upper = [(data["trip"] * amps, LONGEST), (data["trip"] * amps, long), (data["check"] * amps, slow), (low, at_low), (high, 0.1), (high, SHORTEST)]
    return lower, upper


class _Grid:
    """Двойная логарифмическая сетка."""

    def __init__(self, sheet: Sheet, low: float, high: float) -> None:
        self._sheet, self._low, self._high = sheet, math.log10(low), math.log10(high)

    def x(self, amps: float) -> float:
        return LEFT + WIDTH * (math.log10(amps) - self._low) / (self._high - self._low)

    def y(self, seconds: float) -> float:
        top, bottom = math.log10(LONGEST), math.log10(SHORTEST)
        return BOTTOM + HEIGHT * (math.log10(seconds) - bottom) / (top - bottom)

    def draw(self) -> None:
        sheet = self._sheet
        for power in range(round(self._low), round(self._high)):
            for part in range(1, 10):
                x = self.x(part * 10**power)
                sheet.line(x, BOTTOM, x, BOTTOM + HEIGHT, THIN if part == 1 else 0.05)
                if part in (1, 2, 5):
                    sheet.text(str(part * 10**power), x, BOTTOM - 5, 2.5, "middle")
        for power in range(-2, 4):
            for part in range(1, 10):
                y = self.y(part * 10.0**power)
                sheet.line(LEFT, y, LEFT + WIDTH, y, THIN if part == 1 else 0.05)
            sheet.text(num(10.0**power), LEFT - 2, self.y(10.0**power) - 1.2, 2.5, "right")
        sheet.box(LEFT, BOTTOM, WIDTH, HEIGHT, NORMAL)
        sheet.text("Ток, А", LEFT + WIDTH, BOTTOM - 10, 3, "right")
        sheet.text("Время, с", LEFT - 12, BOTTOM + HEIGHT - 16, 3, "left", True)

    def band(self, device: Device, number: int) -> None:
        dashed = number > 2
        lower, upper = bounds(device)
        for points in (lower, upper):
            for (a1, t1), (a2, t2) in pairwise(points):
                self._sheet.line(self.x(a1), self.y(t1), self.x(a2), self.y(t2), 0.7 if number == 1 else NORMAL, dashed)
        x = (self.x(lower[0][0]) + self.x(upper[0][0])) / 2
        # Номера стоят лесенкой: у соседних номиналов зоны вверху почти сливаются.
        y = BOTTOM + HEIGHT + 4 + 7 * ((number - 1) % 2)
        self._sheet.line(x, BOTTOM + HEIGHT - 4, x, y - 2.6)
        self._sheet.items.append(Circle(x, y, 2.6, NORMAL))
        self._sheet.text(str(number), x, y - 1.3, 2.8, "middle")

    def fault(self, amps: float, title: str) -> None:
        if not 10**self._low < amps < 10**self._high:
            return
        x = self.x(amps)
        self._sheet.line(x, BOTTOM, x, BOTTOM + HEIGHT, 0.5, True)
        self._sheet.text(title, x - 1.2, BOTTOM + HEIGHT * 0.45, 2.8, "left", True)


def _legend(sheet: Sheet, steps: Sequence[Step], fault_a: float) -> None:
    y = BOTTOM - 17
    widths = (8.0, 50.0, 48.0, 28.0, 42.0)
    heads = ("№", "Аппарат", "Где", "Мгновенно, А", "С нижним")
    rows = [heads]
    for number, step in enumerate(steps, 1):
        d = step.device
        verdict = ""
        if number > 1:
            lower = steps[number - 2].device
            found = guard.compare(d, lower, fault_a)
            verdict = VERDICTS[found] + (f", до {num(d.trip_low_a, 0)} А" if found is Verdict.PARTIAL else "")
        rows.append((str(number), f"{d.series} {d.label}" + (" А" if d.moulded else ""), step.name, f"{num(d.trip_low_a, 0)}–{num(d.trip_high_a, 0)}", verdict))
    row = min(6.0, 46 / len(rows))
    for i, cells in enumerate(rows):
        x = 22.0
        for text, width in zip(cells, widths, strict=True):
            sheet.box(x, y - row * (i + 1), width, row, NORMAL if i == 0 else THIN)
            sheet.text(wrap(text, max(3, int(width / 1.75)), 1)[0] if text else "", x + 1.5, y - row * (i + 1) + row / 2 - 1.2, 2.5)
            x += width
