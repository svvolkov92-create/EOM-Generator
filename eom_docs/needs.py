"""Таблицы «Потребность кабелей» и «Потребность труб» на листе щита."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence

from eom_core.calc import LineResult, Result
from eom_core.protocol import num
from eom_core.tables import table

from .sheet import NORMAL, Sheet

ROW = 4.6
SIZE = 2.4
FIRST, OTHER = 24.0, 31.0
TITLE = 6.0


def draw_needs(sheet: Sheet, result: Result, lines: Sequence[LineResult], x: float, y: float, right: float) -> None:
    """Слева внизу, до основной надписи. Что не помещается, остаётся в спецификации — об этом строка в конце."""
    spare = 1 + result.project.settings.cable_spare / 100
    cables: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    pipes: dict[str, float] = defaultdict(float)
    for item in lines:
        cable, line = item.choice.cable, item.line
        copies = (2 if line.reserved else 1) * cable.parallel
        if cable.build != "busbar":
            size = f"1×{num(cable.mm2, 1)}" if cable.build == "single" else f"{cable.cores}×{num(cable.mm2, 1)}"
            cables[size][cable.brand] += line.length_m * copies * (cable.cores if cable.build == "single" else 1)
        for part in line.route:
            if table("cables_50571")["ways"][part.way.value]["pipe"] and part.length_m:
                pipes[part.title.split(",")[0]] += part.length_m * copies
    brands = sorted({b for sizes in cables.values() for b in sizes})
    rows = [[size, *(_metres(cables[size].get(b), spare) for b in brands)] for size in sorted(cables, key=_order)]
    if rows:
        x = _grid(sheet, f"Потребность кабелей, м (запас {num(result.project.settings.cable_spare)} %)", ["Сечение", *brands], rows, x, y, right)
    if pipes:
        _grid(sheet, "Потребность труб, м", ["Труба", "Длина"], [[k, _metres(v, spare)] for k, v in sorted(pipes.items())], x, y, right, (42.0, 16.0))


def _metres(value: float | None, spare: float) -> str:
    return "" if not value else str(math.ceil(value * spare - 1e-9))


def _order(size: str) -> tuple[float, float]:
    cores, mm2 = size.replace(",", ".").split("×")
    return -float(mm2), -float(cores)


def _grid(
    sheet: Sheet,
    title: str,
    head: list[str],
    rows: list[list[str]],
    x: float,
    y: float,
    right: float,
    widths: tuple[float, ...] | None = None,
) -> float:
    """Возвращает место для следующей таблицы."""
    columns = widths or (FIRST, *[OTHER] * (len(head) - 1))
    if x + sum(columns) > right:
        return x
    room = max(1, int((y - TITLE - 7) // ROW) - 1)
    if len(rows) > room:
        rows = [*rows[: room - 1], ["остальное", *["см. СО"] * (len(head) - 1)]]
    sheet.text(title, x, y - 3.4, 2.5)
    top = y - TITLE + 1.4
    for i, row in enumerate([head, *rows]):
        base = top - ROW * (i + 1)
        left = x
        for text, width in zip(row, columns, strict=True):
            sheet.box(left, base, width, ROW, NORMAL if i == 0 else 0.18)
            sheet.text(text, left + 1.2, base + 1.2, SIZE)
            left += width
    return x + max(sum(columns), len(title) * 1.75) + 5
