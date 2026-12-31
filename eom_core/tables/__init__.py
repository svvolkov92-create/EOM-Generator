"""Нормативные таблицы и каталоги. Числа лежат в JSON, рядом — документ, редакция и кто сверил."""

from __future__ import annotations

import json
from bisect import bisect_left
from collections.abc import Sequence
from functools import cache
from importlib.resources import files
from typing import Any

NAMES = ("loads_sp256", "cables_50571", "cables_22483", "devices", "busbars", "bonding")
LISTS = ("symbols",)  # не нормы: сверять с документом нечего


@cache
def table(name: str) -> dict[str, Any]:
    if name not in (*NAMES, *LISTS):
        raise KeyError(name)
    data: dict[str, Any] = json.loads(files(__package__).joinpath(f"{name}.json").read_text(encoding="utf-8"))
    return data


def unverified() -> list[str]:
    """Таблицы, которые ещё не сверил второй инженер."""
    metas = (table(name)["meta"] for name in NAMES)
    return [f"{m['document']} ({m['edition']})" for m in metas if not m["verified_by"]]


def interpolate(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Линейно между точками, за краями — крайнее значение."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_left(xs, x)
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1])
