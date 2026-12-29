"""Совместный подбор аппарата и кабеля.

Номинал и сечение перебираются от меньших к большим, пока не выполнены все условия.
Каждое условие хранит факт, предел и источник: по ним строятся отчёт, проверки и подсказки.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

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
ALUMINIUM_FROM_MM2 = 10  # до этого сечения меди алюминий не рассматривается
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
    brand: str
    metal: str
    fire_resistant: bool
    cores: int
    mm2: float
    parallel: int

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
    brands: tuple[str, ...]  # марки, которые можно рассматривать, по порядку
    series: tuple[str, ...]  # серии автоматов
    near_m: float | None = None  # ближнее ответвление стояка
    moment_m: float | None = None  # приведённая длина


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


@dataclass(frozen=True, slots=True)
class Offer:
    """Вариант для выбора на схеме: подходит или почему нет."""

    device: Device
    cable: Cable
    problems: tuple[str, ...]
    current: bool


def choose(duty: Duty, project: Project) -> Choice:
    if duty.line.device_a or duty.line.cable_mm2:
        return _manual(duty, project)
    found: list[Choice] = []
    first: Choice | None = None
    for device in _devices(duty):
        best, tried = _best_cable(duty, device, project)
        first = first or tried
        if best is not None:
            found.append(best)
        if len(found) == OPTIONS:
            break
    if not found:
        return _least_bad(duty, project, first)
    texts = tuple(f"{c.device.label}, {c.cable.brand} {c.cable.size}" for c in found)
    return replace(found[0], options=texts)


def _best_cable(duty: Duty, device: Device, project: Project) -> tuple[Choice | None, Choice | None]:
    """Наименьшее подходящее сечение по каждой марке, затем выбор марки. Второе значение — первый проверенный вариант."""
    fitting: list[Choice] = []
    first: Choice | None = None
    for brand in duty.brands:
        previous: Choice | None = None
        for cable in _cables(duty, brand):
            option = _evaluate(duty, device, cable, project)
            first = first or option
            if not option.failed:
                fitting.append(_explained(option, previous))
                break
            previous = option
    if not fitting:
        return None, first
    copper = next((c for c in fitting if c.cable.metal == "cu"), None)
    aluminium = next((c for c in fitting if c.cable.metal == "al"), None)
    if copper is None or (aluminium is not None and copper.cable.mm2 * copper.cable.parallel >= ALUMINIUM_FROM_MM2):
        return aluminium or copper, first
    return copper, first


def offers(duty: Duty, project: Project, current: Choice) -> tuple[list[Offer], list[Offer]]:
    """Автоматы и кабели для выбора: соседние номиналы и сечения, у каждого — причина отказа."""

    def offer(option: Choice) -> Offer:
        same = option.device == current.device and option.cable == current.cable
        return Offer(option.device, option.cable, tuple(c.title for c in option.failed), same)

    def with_device(device: Device) -> Choice:
        """Если сечение не задано инженером, вместе с автоматом меняется и кабель."""
        best = None if duty.line.cable_mm2 else _best_cable(duty, device, project)[0]
        return best or _evaluate(duty, device, current.cable, project)

    near = (_rated_device(duty, a) for a in _ratings(duty.series) if current.device.rated_a / 4 <= a <= current.device.rated_a * 4)
    devices = [offer(with_device(d)) for d in near if d.poles <= max(current.device.poles, 3 if duty.phase is Phase.ABC else 2)]
    cables = [
        offer(_evaluate(duty, current.device, cable, project))
        for brand in dict.fromkeys((current.cable.brand, *duty.brands))
        for cable in _cables(duty, brand, forced=True)
        if cable.parallel == 1 or cable == current.cable
    ]
    return devices, cables


def _explained(option: Choice, previous: Choice | None) -> Choice:
    if previous is None or previous.cable.mm2 == option.cable.mm2:
        return replace(option, decided_by="наименьшее допустимое сечение")
    return replace(option, decided_by=f"меньшее сечение не проходит: {_lower_first(previous.failed[0].title)}")


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def _least_bad(duty: Duty, project: Project, first: Choice | None) -> Choice:
    """Решения нет: показать ближайший вариант, проверки назовут причину."""
    if first is None:
        first = _evaluate(duty, _rated_device(duty, table("devices")["breakers"][-1]["rated"][-1]), next(_cables(duty, duty.brands[0])), project)
    variants = [_evaluate(duty, first.device, cable, project) for brand in duty.brands for cable in _cables(duty, brand)]
    best = min(variants, key=lambda c: (len(c.failed), c.cable.parallel, c.cable.mm2), default=first)
    return replace(best, decided_by="подходящего варианта нет")


def _manual(duty: Duty, project: Project) -> Choice:
    line = duty.line
    devices = [_rated_device(duty, line.device_a)] if line.device_a else list(_devices(duty))
    wanted = line.cable_mm2
    cables = [c for brand in duty.brands for c in _cables(duty, brand, forced=bool(wanted)) if not wanted or c.mm2 == wanted]
    if not cables:  # у алюминия нет самых малых сечений
        cables = [next(_cables(duty, duty.brands[0]))]
    options = [_evaluate(duty, d, c, project) for d in devices for c in cables]
    good = next((o for o in options if not o.failed), None)
    chosen = good or min(options, key=lambda c: len(c.failed))
    return replace(chosen, decided_by=f"задано инженером: {line.override_reason}", manual=True)


# --- перебор --------------------------------------------------------------------------------------------------------


def _devices(duty: Duty) -> Iterator[Device]:
    need = _needed_rating(duty)
    for rated in _ratings(duty.series):
        if rated >= need - 1e-9:
            yield _rated_device(duty, rated)


def _ratings(series: tuple[str, ...]) -> list[int]:
    return sorted({a for b in table("devices")["breakers"] if b["series"] in series for a in b["rated"]})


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
    wanted = duty.line.arc if duty.line.arc is not None else duty.arc_protection and duty.kind in ARC_KINDS
    arc = wanted and rated <= ARC_MAX_A and not duty.fire and not three
    rcd = duty.kind in RCD_KINDS and rated <= FINAL_MAX_A and not duty.fire
    rcbo = data["rcbo"]
    if rcd and not three and rated in rcbo["rated"] and rcbo["icu_ka"] >= ik_ka:
        return Device(rcbo["series"], rated, "C", 2, rcbo["icu_ka"], False, 30, arc=arc)
    allowed = [b for b in data["breakers"] if b["series"] in duty.series]
    fitting = [b for b in allowed if rated in b["rated"]] or [b for b in data["breakers"] if rated in b["rated"]]
    if not fitting:  # номинал инженера вне каталога: ближайшая серия, проверку покажет отчёт
        fitting = [min(data["breakers"], key=lambda b: min(abs(rated - a) for a in b["rated"]))]
    series = next((b for b in fitting if b["icu_ka"] >= ik_ka * (1 - 1e-9)), fitting[-1])
    moulded = series["type"] == "moulded"
    if not moulded and curve not in series["curves"]:
        curve = "C"
    poles = 3 if three or moulded else 2 if duty.kind is Kind.FLATS else 1  # ввод квартиры — двухполюсный
    rcd_series = data["rcd"]["series"] if rcd else ""
    return Device(series["series"], rated, "" if moulded else curve, poles, series["icu_ka"], moulded, 30 if rcd else 0, rcd_series, arc)


def _start_ka(duty: Duty) -> float:
    high = duty.upstream.high
    return high.three_phase_ka(duty.fault_v) if duty.phase is Phase.ABC else high.single_phase_ka(duty.fault_v)


def brand_data(name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(b for b in table("cables_22483")["brands"] if b["name"] == name)
    return found


def _cables(duty: Duty, brand: str, *, forced: bool = False) -> Iterator[Cable]:
    """Сечения марки по возрастанию. forced — вместе с теми, что меньше наименьшего по норме."""
    info = brand_data(brand)
    metal, fire = info["metal"], info["fire"]
    lowest = 0.0 if forced else min_section(duty, metal)
    cores = 3 if duty.phase is not Phase.ABC else 4 if duty.kind in (Kind.MOTOR, Kind.FIRE) else 5
    data = table("cables_50571")
    sizes = [s for s, amps in zip(data["sections"], data["three_loaded"][metal]["E"], strict=True) if amps is not None]
    for size in sizes:
        if size >= lowest:
            yield Cable(brand, metal, fire, cores, size, 1)
    for parallel in range(2, MAX_PARALLEL + 1):
        for size in sizes:
            if size >= PARALLEL_FROM_MM2:
                yield Cable(brand, metal, fire, cores, size, parallel)


def min_section(duty: Duty, metal: str) -> float:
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
    return float(max(lowest, data["al"])) if metal == "al" else float(lowest)


# --- условия --------------------------------------------------------------------------------------------------------


def ampacity(line: Line, cable: Cable, phase: Phase) -> float:
    """Допустимый ток по самому тяжёлому участку трассы."""
    methods = {s.method for s in line.route if s.length_m} or {s.method for s in line.route}
    return min(_method_ampacity(method, line, cable, phase) for method in methods)


def _method_ampacity(method: str, line: Line, cable: Cable, phase: Phase) -> float:
    data = table("cables_50571")
    index = data["sections"].index(cable.mm2)
    base = data["three_loaded" if phase is Phase.ABC else "two_loaded"][cable.metal][method][index]
    if base is None:
        return 0.0
    temperature = data["ground_temperature" if method == "D1" else "air_temperature"]
    grouping = data["grouping"]
    # Параллельные кабели греют друг друга, поэтому входят в число цепей группы.
    count = max(line.grouped, cable.parallel)
    k_group = interpolate(grouping["n"], grouping["tray" if method == "E" else "bunched"], count)
    return float(base * interpolate(temperature["c"], temperature["k"], line.ambient_c) * k_group * cable.parallel)


def _evaluate(duty: Duty, device: Device, cable: Cable, project: Project) -> Choice:
    settings = project.settings
    line = duty.line
    volts = duty.fault_v
    own = fault.cable(cable.mm2, cable.metal, line.length_m, cable.parallel, settings, duty.near_m)
    end = duty.upstream + own
    ik3 = duty.upstream.high.three_phase_ka(volts)
    ik_start = _start_ka(duty)
    with_arc = end.low.plus_resistance(settings.arc_mohm)
    ik1_end = with_arc.single_phase_ka(volts) * 1000
    r, x = fault.cable_ohm_per_km(cable.mm2, cable.metal, settings.hot_c)
    moment = next(m for m in (line.moment_length_m, duty.moment_m, line.length_m) if m is not None)
    drop = voltage.drop_percent(duty.p_kw, duty.q_kvar, r / cable.parallel, x / cable.parallel, moment, duty.phase, settings)
    amps = ampacity(line, cable, duty.phase)
    conditions = [
        Condition("rated", "Расчётный ток не больше номинала", duty.current_a, device.rated_a, "А", True, "ГОСТ Р 50571.4.43, п. 433.1"),
        Condition("overload", "Номинал не больше допустимого тока кабеля", device.rated_a, amps, "А", True, "ГОСТ Р 50571.4.43, п. 433.1"),
        Condition("section", "Наименьшее сечение", cable.mm2, min_section(duty, cable.metal), "мм²", False, "СП 256, табл. 15.3"),
        Condition("breaking", "Отключающая способность", device.icu_ka, ik_start, "кА", False, "ГОСТ Р 50571.4.43, п. 434.5.1"),
        _thermal(device, cable, ik_start),
        _shutdown(device, ik1_end),
        Condition("drop", "Потеря напряжения", drop if duty.kind is None else duty.drop_before + drop, duty.drop_limit, "%", True, "СП 256, п. 8.23"),
    ]
    if duty.kind is not None and duty.kind is not Kind.FLATS:
        ratio = table("loads_sp256")["far_fault"]["ratio"]
        conditions.append(Condition("far_fault", "Ток КЗ в конце линии не меньше 10·Iн", ik1_end, ratio * device.rated_a, "А", False, "СП 256, п. 10.15"))
    if duty.fire:
        conditions.append(Condition("fire", "Огнестойкая линия СПЗ", float(cable.fire_resistant), 1, "", False, "СП 6.13130.2025"))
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
