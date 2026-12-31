"""Совместная работа защит: селективность соседних аппаратов, токи утечки, невозгорание кабеля.

Считается после подбора: каждому аппарату нужен уже выбранный аппарат выше.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from . import fault
from .model import Board, Phase
from .selection import Condition, Device, let_through
from .tables import table

if TYPE_CHECKING:
    from .calc import InputResult, LineResult, Result

FAR_M = 20.0  # точка КЗ для проверки на невозгорание, Ц-02-98(Э)


class Verdict(StrEnum):
    FULL = "full"
    PARTIAL = "partial"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Guard:
    """Линия и аппарат выше неё."""

    line_id: str
    upper: Device
    upper_name: str
    limit_a: float  # до этого тока верхний аппарат мгновенно не сработает
    fault_a: float  # наибольший ток КЗ сразу за аппаратом линии
    verdict: Verdict
    conditions: tuple[Condition, ...] = ()


def compare(upper: Device, lower: Device, fault_a: float) -> Verdict:
    """Токовая селективность: как в калькуляторе IEK, предел — нижний порог верхнего расцепителя."""
    if upper.trip_low_a > fault_a:
        return Verdict.FULL
    return Verdict.PARTIAL if upper.trip_low_a >= lower.trip_high_a - 1e-9 else Verdict.NONE


def build(result: Result) -> dict[str, Guard]:
    found = {}
    for board in (*result.tree.ordered, *result.tree.panels):
        for line in board.lines:
            item = result.lines.get(line.id)
            above = _above(result, board, item) if item else None
            if item is None or above is None:
                continue
            upper, name = above
            fault_a = _fault_a(item)
            verdict = compare(upper, item.choice.device, fault_a)
            conditions = (*_leakage(item), *_burn(result, item, upper))
            found[line.id] = Guard(line.id, upper, name, upper.trip_low_a, fault_a, verdict, conditions)
    return found


def lower_lines(result: Result, item: LineResult) -> list[LineResult]:
    """Линии сразу под этой: щита, который она питает, или квартирного щита."""
    child = item.line.board_id or item.line.panel_id
    return [result.lines[x.id] for x in result.tree.boards[child].lines if x.id in result.lines] if child else []


def worst_below(result: Result, item: LineResult) -> LineResult | None:
    """Нижний аппарат, с которым селективность хуже всего."""
    return max(lower_lines(result, item), key=lambda x: (x.choice.device.trip_high_a, x.choice.device.rated_a), default=None)


def input_device(entry: InputResult) -> Device:
    return Device(entry.breaker.split()[0], entry.breaker_a, "", 3, 0, True)


def _above(result: Result, board: Board, item: LineResult) -> tuple[Device, str] | None:
    tree = result.tree
    if board is tree.root:
        # Линия через АВР подключена до аппаратов секций: выше неё — защита питающей сети, она вне проекта.
        entry = next((x for x in result.inputs if x.section == item.line.section), None)
        return (input_device(entry), f"{board.name}, ввод {entry.section}") if entry and not item.line.reserved else None
    if board.role == "flat":
        users = [result.lines[x.id] for _, x in tree.users(board)]
        if not users:
            return None
        weakest = min(users, key=lambda x: x.choice.device.trip_low_a)
        return weakest.choice.device, "автомат квартиры в этажном щите"
    parent, feeder = tree.feeder[board.id]
    line = result.lines[feeder.id]
    return line.choice.device, f"{parent.name}, QF{line.number}"


def _fault_a(item: LineResult) -> float:
    return next(c.limit for c in item.choice.conditions if c.key == "breaking") * 1000


def _leakage(item: LineResult) -> Iterator[Condition]:
    device = item.choice.device
    if not device.rcd_ma:
        return
    data = table("devices")["leakage"]
    leak = data["ma_per_a"] * item.current_a + data["ma_per_m"] * item.line.length_m
    yield Condition("leakage", "Ток утечки не больше трети тока УЗО", leak, device.rcd_ma * data["share"], "мА", True, data["clause"])


# --- невозгорание ---------------------------------------------------------------------------------------------------


def _burn(result: Result, item: LineResult, upper: Device) -> Iterator[Condition]:
    """Температура жилы к концу КЗ. По резервной защите — точка КЗ в 20 м от начала, время верхнего аппарата."""
    cable, settings = item.choice.cable, result.project.settings
    if cable.build == "busbar":
        return
    data = table("cables_50571")["burn"]
    if settings.burn_by == "own":
        heat = let_through(item.choice.device, _fault_a(item) / 1000)
        yield _temperature(item, heat, settings.hot_c, "Температура жилы при КЗ")
        return
    duty = result.duties[item.line.id]
    part = fault.cable(cable.mm2, cable.metal, min(FAR_M, item.line.length_m), cable.parallel, settings, None, cable.build)
    near = (duty.upstream + part).high
    amps = (near.three_phase_ka(duty.fault_v) if item.phase is Phase.ABC else near.single_phase_ka(duty.fault_v)) * 1000
    instant = Condition("backup_trip", "Резервная защита отключит КЗ сразу", amps, upper.trip_high_a, "А", False, data["clause"])
    yield instant
    if instant.ok:
        yield _temperature(item, let_through(upper, amps / 1000), settings.hot_c, "Температура жилы, пока отключает резервная защита")


def _temperature(item: LineResult, heat: float, start: float, title: str) -> Condition:
    """Формула Ц-02-98(Э): жила нагревается без отдачи тепла. heat — тыс. А²·с."""
    data = table("cables_50571")["burn"]
    cable = item.choice.cable
    exponent = data["b"][cable.metal] * heat / 1000 / (cable.mm2 * cable.parallel) ** 2
    final = min(9999.0, start * math.exp(min(exponent, 20)) + data["alpha"] * (math.exp(min(exponent, 20)) - 1))
    return Condition("burn", title, final, data["limit_c"], "°C", True, data["clause"])
