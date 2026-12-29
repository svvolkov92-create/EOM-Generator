"""Совместный подбор аппарата и кабеля.

Номинал и сечение перебираются от меньших к большим, пока не выполнены все условия.
Каждое условие хранит факт, предел и источник: по ним строятся отчёт, проверки и подсказки.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass, replace

from . import fault, voltage
from .fault import Pair
from .model import Kind, Line, Phase, Project
from .tables import interpolate, table

FINAL_MAX_A = 32  # групповая цепь: до 32 А, время отключения 0,4 с
FINAL_TIME_S = 0.4
FEEDER_TIME_S = 5.0
MAX_PARALLEL = 4
PARALLEL_FROM_MM2 = 70
ARC_MAX_A = 63  # УЗДП выпускаются однофазными
OPTIONS = 3
CURVES = {Kind.LIGHT: "B", Kind.EMERGENCY: "B", Kind.MOTOR: "D", Kind.LIFT: "D", Kind.FIRE: "D"}
MIN_RATED = {Kind.SOCKET: 16, Kind.CLEANING: 16, Kind.LIGHT: 10, Kind.EMERGENCY: 10, Kind.HEAT: 10, Kind.OTHER: 10}
RCD_KINDS = frozenset({Kind.SOCKET, Kind.CLEANING})
ARC_KINDS = frozenset({Kind.SOCKET, Kind.CLEANING, Kind.LIGHT, Kind.HEAT, Kind.OTHER})


@dataclass(frozen=True, slots=True)
class Device:
    series: str
    rated_a: int
    curve: str
    poles: int
    icu_ka: float
    moulded: bool
    rcd_ma: int = 0
    rcd_series: str = ""
    arc: bool = False

    @property
    def label(self) -> str:
        return f"{self.poles}P {self.curve}{self.rated_a}"

    @property
    def trip_low_a(self) -> float:
        """До этого тока расцепитель мгновенно не сработает."""
        return self._trip(0)

    @property
    def trip_high_a(self) -> float:
        """С этого тока мгновенное отключение гарантировано."""
        return self._trip(1)

    def _trip(self, edge: int) -> float:
        data = table("devices")["trip"]
        if not self.moulded:
            return float(data[self.curve][edge] * self.rated_a)
        ratio = data["moulded"][edge]
        return float(max(ratio * self.rated_a, data["moulded_small_a"] * ratio / 10))


@dataclass(frozen=True, slots=True)
class Cable:
    metal: str
    fire_resistant: bool
    cores: int
    mm2: float
    parallel: int

    @property
    def brand(self) -> str:
        return ("А" if self.metal == "al" else "") + ("ВВГнг(А)-FRLS" if self.fire_resistant else "ВВГнг(А)-LS")

    @property
    def size(self) -> str:
        size = f"{self.cores}×{self.mm2:g}".replace(".", ",")
        return f"{self.parallel}×({size})" if self.parallel > 1 else size


@dataclass(frozen=True, slots=True)
class Condition:
    key: str
    title: str
    value: float
    limit: float
    unit: str
    at_most: bool
    source: str

    @property
    def ok(self) -> bool:
        tolerance = 1e-9 * max(1.0, abs(self.limit))
        return self.value <= self.limit + tolerance if self.at_most else self.value >= self.limit - tolerance

    @property
    def margin_percent(self) -> float:
        if not self.limit or math.isinf(self.value):
            return 100.0
        gap = self.limit - self.value if self.at_most else self.value - self.limit
        return gap / self.limit * 100


@dataclass(frozen=True, slots=True)
class Duty:
    """Что должна выдержать линия. Не зависит от выбранных аппарата и кабеля."""

    line: Line
    phase: Phase
    kind: Kind | None  # None — линия питает щит
    p_kw: float
    q_kvar: float
    current_a: float
    start_a: float
    below_a: int  # наибольший номинал ниже по дереву
    fire: bool
    electric_stove: bool
    is_riser: bool
    drop_limit: float
    drop_before: float
    upstream: Pair
    fault_v: float
    arc_protection: bool


@dataclass(frozen=True, slots=True)
class Choice:
    device: Device
    cable: Cable
    conditions: tuple[Condition, ...]
    drop: float
    ampacity_a: float
    ik3_start_ka: float
    ik1_end_a: float
    ik1_end_max_a: float
    impedance: Pair
    decided_by: str
    options: tuple[str, ...] = ()
    manual: bool = False

    @property
    def failed(self) -> list[Condition]:
        return [c for c in self.conditions if not c.ok]


def choose(duty: Duty, project: Project) -> Choice:
    if duty.line.device_a or duty.line.cable_mm2:
        return _manual(duty, project)
    found: list[Choice] = []
    first: Choice | None = None
    for device in _devices(duty):
        previous: Choice | None = None
        for cable in _cables(duty):
            option = _evaluate(duty, device, cable, project)
            first = first or option
            if not option.failed:
                found.append(_explained(option, previous))
                break
            previous = option
        if len(found) == OPTIONS:
            break
    if not found:
        return _least_bad(duty, project, first)
    best = found[0]
    texts = tuple(f"{c.device.label}, {c.cable.brand} {c.cable.size}" for c in found)
    return replace(best, options=texts)


def _explained(option: Choice, previous: Choice | None) -> Choice:
    if previous is None or previous.cable.mm2 == option.cable.mm2:
        return replace(option, decided_by="наименьшее допустимое сечение")
    return replace(option, decided_by=f"меньшее сечение не проходит: {_lower_first(previous.failed[0].title)}")


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def _least_bad(duty: Duty, project: Project, first: Choice | None) -> Choice:
    """Решения нет: показать ближайший вариант, проверки назовут причину."""
    if first is None:
        first = _evaluate(duty, _rated_device(duty, table("devices")["breakers"][-1]["rated"][-1]), next(_cables(duty)), project)
    variants = [_evaluate(duty, first.device, cable, project) for cable in _cables(duty)]
    best = min(variants, key=lambda c: (len(c.failed), c.cable.parallel, c.cable.mm2), default=first)
    return replace(best, decided_by="подходящего варианта нет")


def _manual(duty: Duty, project: Project) -> Choice:
    line = duty.line
    devices = [_rated_device(duty, line.device_a)] if line.device_a else list(_devices(duty))
    cables = [c for c in _cables(duty, forced=line.cable_mm2) if not line.cable_mm2 or c.mm2 == line.cable_mm2]
    options = [_evaluate(duty, d, c, project) for d in devices for c in cables]
    good = next((o for o in options if not o.failed), None)
    chosen = good or min(options, key=lambda c: len(c.failed))
    return replace(chosen, decided_by=f"задано инженером: {line.override_reason}", manual=True)


# --- перебор --------------------------------------------------------------------------------------------------------


def _devices(duty: Duty) -> Iterator[Device]:
    need = _needed_rating(duty)
    ratings = sorted({a for b in table("devices")["breakers"] for a in b["rated"]})
    for rated in ratings:
        if rated >= need - 1e-9:
            yield _rated_device(duty, rated)


def _needed_rating(duty: Duty) -> float:
    need = max(duty.current_a, float(duty.below_a))
    if duty.kind is None:
        return need
    if duty.kind is Kind.EMERGENCY:
        need = max(need, duty.current_a / table("loads_sp256")["emergency"]["share"])
    return max(need, float(MIN_RATED.get(duty.kind, 0)))


def _rated_device(duty: Duty, rated: int) -> Device:
    """Самая простая серия с этим номиналом, которая отключает ток КЗ в месте установки."""
    ik_ka = _start_ka(duty)
    three = duty.phase is Phase.ABC
    curve = CURVES.get(duty.kind, "C") if duty.kind else "C"
    data = table("devices")
    arc = duty.arc_protection and duty.kind in ARC_KINDS and rated <= ARC_MAX_A and not duty.fire and not three
    rcd = duty.kind in RCD_KINDS and rated <= FINAL_MAX_A and not duty.fire
    rcbo = data["rcbo"]
    if rcd and not three and rated in rcbo["rated"] and rcbo["icu_ka"] >= ik_ka:
        return Device(rcbo["series"], rated, "C", 2, rcbo["icu_ka"], False, 30, arc=arc)
    fitting = [b for b in data["breakers"] if rated in b["rated"]]
    if not fitting:  # номинал инженера вне каталога: ближайшая серия, проверку покажет отчёт
        fitting = [min(data["breakers"], key=lambda b: min(abs(rated - a) for a in b["rated"]))]
    series = next((b for b in fitting if b["icu_ka"] >= ik_ka * (1 - 1e-9)), fitting[-1])
    moulded = series["type"] == "moulded"
    if not moulded and curve not in series["curves"]:
        curve = "C"
    poles = 3 if three or moulded else 1
    rcd_series = data["rcd"]["series"] if rcd else ""
    return Device(series["series"], rated, "" if moulded else curve, poles, series["icu_ka"], moulded, 30 if rcd else 0, rcd_series, arc)


def _start_ka(duty: Duty) -> float:
    high = duty.upstream.high
    return high.three_phase_ka(duty.fault_v) if duty.phase is Phase.ABC else high.single_phase_ka(duty.fault_v)


def _cables(duty: Duty, forced: float | None = None) -> Iterator[Cable]:
    metal = duty.line.metal
    lowest = 0.0 if forced else min_section(duty)
    cores = 3 if duty.phase is not Phase.ABC else 4 if duty.kind in (Kind.MOTOR, Kind.FIRE) else 5
    data = table("cables_50571")
    sizes = [s for s, amps in zip(data["sections"], data["three_loaded"][metal]["E"], strict=True) if amps is not None]
    for size in sizes:
        if size >= lowest:
            yield Cable(metal, duty.fire, cores, size, 1)
    for parallel in range(2, MAX_PARALLEL + 1):
        for size in sizes:
            if size >= PARALLEL_FROM_MM2:
                yield Cable(metal, duty.fire, cores, size, parallel)


def min_section(duty: Duty) -> float:
    """Наименьшее сечение, табл. 15.3 СП 256."""
    data = table("loads_sp256")["min_section"]
    if duty.kind is Kind.FLATS or duty.is_riser:
        lowest = data["riser_electric" if duty.electric_stove else "riser_gas"]
    elif duty.kind in (Kind.LIGHT, Kind.EMERGENCY):
        lowest = data["light"]
    elif duty.kind is None or duty.kind in (Kind.SOCKET, Kind.CLEANING, Kind.HEAT):
        lowest = data["socket"]
    else:
        lowest = data["light"]
    return float(max(lowest, data["al"])) if duty.line.metal == "al" else float(lowest)


# --- условия --------------------------------------------------------------------------------------------------------


def ampacity(line: Line, cable: Cable, phase: Phase) -> float:
    data = table("cables_50571")
    index = data["sections"].index(cable.mm2)
    single = data["two_loaded"][cable.metal].get(line.laying) if phase is not Phase.ABC else None
    base = (single or data["three_loaded"][cable.metal][line.laying])[index]
    if base is None:
        return 0.0
    temperature = data["ground_temperature" if line.laying == "D1" else "air_temperature"]
    grouping = data["grouping"]
    # Параллельные кабели греют друг друга, поэтому входят в число цепей группы.
    count = max(line.grouped, cable.parallel)
    k_group = interpolate(grouping["n"], grouping["tray" if line.laying == "E" else "bunched"], count)
    return float(base * interpolate(temperature["c"], temperature["k"], line.ambient_c) * k_group * cable.parallel)


def _evaluate(duty: Duty, device: Device, cable: Cable, project: Project) -> Choice:
    settings = project.settings
    line = duty.line
    volts = duty.fault_v
    own = fault.cable(cable.mm2, cable.metal, line.length_m, cable.parallel, settings)
    end = duty.upstream + own
    ik3 = duty.upstream.high.three_phase_ka(volts)
    ik_start = _start_ka(duty)
    with_arc = end.low.plus_resistance(settings.arc_mohm)
    ik1_end = with_arc.single_phase_ka(volts) * 1000
    r, x = fault.cable_ohm_per_km(cable.mm2, cable.metal, settings.hot_c)
    moment = line.length_m if line.moment_length_m is None else line.moment_length_m
    drop = voltage.drop_percent(duty.p_kw, duty.q_kvar, r / cable.parallel, x / cable.parallel, moment, duty.phase, settings)
    amps = ampacity(line, cable, duty.phase)
    conditions = [
        Condition("rated", "Расчётный ток не больше номинала", duty.current_a, device.rated_a, "А", True, "ГОСТ Р 50571.4.43, п. 433.1"),
        Condition("overload", "Номинал не больше допустимого тока кабеля", device.rated_a, amps, "А", True, "ГОСТ Р 50571.4.43, п. 433.1"),
        Condition("section", "Наименьшее сечение", cable.mm2, min_section(duty), "мм²", False, "СП 256, табл. 15.3"),
        Condition("breaking", "Отключающая способность", device.icu_ka, ik_start, "кА", False, "ГОСТ Р 50571.4.43, п. 434.5.1"),
        _thermal(device, cable, ik_start),
        _shutdown(device, ik1_end),
        Condition("drop", "Потеря напряжения", drop if duty.kind is None else duty.drop_before + drop, duty.drop_limit, "%", True, "СП 256, п. 8.23"),
    ]
    if duty.kind is not None and duty.kind is not Kind.FLATS:
        ratio = table("loads_sp256")["far_fault"]["ratio"]
        conditions.append(Condition("far_fault", "Ток КЗ в конце линии не меньше 10·Iн", ik1_end, ratio * device.rated_a, "А", False, "СП 256, п. 10.15"))
    if duty.start_a:
        conditions.append(Condition("start", "Пуск двигателя не отключает аппарат", duty.start_a, device.trip_low_a, "А", True, "характеристика аппарата"))
    if duty.kind is Kind.EMERGENCY:
        share = table("loads_sp256")["emergency"]["share"]
        conditions.append(
            Condition("emergency", "Нагрузка аварийного освещения до 60 % номинала", duty.current_a, share * device.rated_a, "А", True, "СП 256, п. 10.10")
        )
    ik1_max = end.high.single_phase_ka(volts) * 1000
    return Choice(device, cable, tuple(conditions), drop, amps, ik3, ik1_end, ik1_max, end, "")


def _shutdown(device: Device, ik1_end_a: float) -> Condition:
    """Без кривой изготовителя время доказано только в зоне мгновенного расцепителя."""
    limit = FINAL_TIME_S if device.rated_a <= FINAL_MAX_A else FEEDER_TIME_S
    text = f"Отключение КЗ в конце линии не дольше {limit:g} с".replace(".", ",")
    return Condition("shutdown", text, ik1_end_a, device.trip_high_a, "А", False, "ПУЭ, п. 1.7.79")


def _thermal(device: Device, cable: Cable, ik_ka: float) -> Condition:
    k_data = table("cables_50571")["heat_k"]
    k = k_data[cable.metal + ("_large" if cable.mm2 > k_data["large_from"] else "")]
    withstand = (k * cable.mm2 * cable.parallel) ** 2 / 1000
    return Condition("thermal", "Термическая стойкость кабеля", _let_through(device, ik_ka), withstand, "кА²·мс", True, "ГОСТ Р 50571.4.43, п. 434.5.2")


def _let_through(device: Device, ik_ka: float) -> float:
    """Энергия I²t, тыс. А²·с. Для модульных до 32 А — предел класса токоограничения 3."""
    data = table("devices")
    limits = data["let_through"]
    if not device.moulded and device.rated_a <= FINAL_MAX_A and ik_ka <= limits["ka"][-1]:
        # Для характеристики D стандарт предела не задаёт, берётся ряд C.
        row = limits["16" if device.rated_a <= 16 else "32"]["B" if device.curve == "B" else "C"]
        return float(next(value for ka, value in zip(limits["ka"], row, strict=True) if ik_ka <= ka)) / 1000
    seconds = data["time_s"]["moulded" if device.moulded else "modular"]
    return float((ik_ka * 1000) ** 2 * seconds / 1000)
