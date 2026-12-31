"""Совместный подбор аппарата и кабеля.

Номинал и сечение перебираются от меньших к большим, пока не выполнены все условия.
Каждое условие хранит факт, предел и источник: по ним строятся отчёт, проверки и подсказки.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

from . import catalog, fault, voltage
from .catalog import Series
from .fault import Pair
from .model import Kind, Line, Phase, Project, Segment, Way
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
MIN_RATED = {Kind.SOCKET: 16, Kind.CLEANING: 16, Kind.LIGHT: 10, Kind.EMERGENCY: 10, Kind.HEAT: 10, Kind.COOKER: 32, Kind.OTHER: 10}
SHARED_WAYS = frozenset({Way.TRAY, Way.BOX})  # здесь кабели лежат вместе
RCD_KINDS = frozenset({Kind.SOCKET, Kind.CLEANING})
ARC_KINDS = frozenset({Kind.SOCKET, Kind.CLEANING, Kind.LIGHT, Kind.HEAT, Kind.COOKER, Kind.OTHER})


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
    magnetic: bool = False  # только электромагнитный расцепитель
    trip: tuple[float, float] | None = None  # из каталога отдела, ×Iн
    maker: str = ""
    code: str = ""  # правило кода заказа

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
        if self.trip:
            return self.trip[edge] * self.rated_a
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
    build: str = "multi"

    @property
    def size(self) -> str:
        if self.build == "busbar":
            return f"{busbar_rated(self.mm2)} А"
        size = f"{self.cores}×{self.mm2:g}".replace(".", ",")
        if self.build == "single":
            size = f"{self.cores}×(1×{self.mm2:g})"
            return f"{self.parallel}×{size}" if self.parallel > 1 else size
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
    def exact(self) -> bool:
        """Наименьшее сечение и огнестойкость либо выполнены, либо нет: запас у них не считается."""
        return self.key in ("section", "fire")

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
    catalog: tuple[Series, ...]  # все серии проекта
    rcbo: Series
    build: str = "multi"  # у однофазной линии всегда многожильный кабель
    grouped: int = 1  # кабелей рядом в лотке или коробе
    lowest_mm2: float = 0.0  # наименьшее сечение, принятое в отделе
    magnetic: bool = False  # нужен автомат без теплового расцепителя
    trip_need_a: float = 0.0  # с этого тока автоматы ниже отключаются сразу: верхний должен дождаться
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

    @property
    def tight(self) -> Condition:
        """Условие с наименьшим запасом; невыполненное — первым."""
        return min((c for c in self.conditions if not (c.exact and c.ok)), key=lambda c: (c.ok, c.margin_percent))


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
        elif _hopeless(duty, device, project):
            break
        if len(found) == OPTIONS:
            break
    if not found:
        return _least_bad(duty, project, first)
    texts = tuple(f"{c.device.label}, {c.cable.brand} {c.cable.size}" for c in found)
    return replace(found[0], options=texts)


def _hopeless(duty: Duty, device: Device, project: Project) -> bool:
    """Потери напряжения от автомата не зависят: если их не проходит самый толстый кабель, номинал не поможет."""
    thickest = max((c for brand in duty.brands for c in _cables(duty, brand)), key=lambda c: (c.mm2 * c.parallel, c.metal == "cu"))
    return any(c.key == "drop" for c in _evaluate(duty, device, thickest, project).failed)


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

    near = (_rated_device(duty, a) for a in _ratings(duty) if current.device.rated_a / 4 <= a <= current.device.rated_a * 4)
    devices = [offer(with_device(d)) for d in near if d.poles <= max(current.device.poles, 3 if duty.phase is Phase.ABC else 2)]
    cables = [
        offer(_evaluate(duty, current.device, cable, project))
        for brand in dict.fromkeys((current.cable.brand, *duty.brands))
        for cable in _cables(duty, brand, forced=True)
        if (cable.parallel == 1 and cable.mm2 >= 1.5) or cable == current.cable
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
        first = _evaluate(duty, _largest(duty), next(_cables(duty, duty.brands[0])), project)
    variants = [_evaluate(duty, first.device, cable, project) for brand in duty.brands for cable in _cables(duty, brand)]
    best = min(variants, key=lambda c: (len(c.failed), c.cable.parallel, c.cable.mm2), default=first)
    return replace(best, decided_by="подходящего варианта нет")


def _manual(duty: Duty, project: Project) -> Choice:
    line = duty.line
    devices = [_rated_device(duty, line.device_a)] if line.device_a else list(_devices(duty)) or [_largest(duty)]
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
    for rated in _ratings(duty):
        if rated >= need - 1e-9:
            yield _rated_device(duty, rated)


def _largest(duty: Duty) -> Device:
    """Отмеченные серии не тянут такой ток: берётся самый крупный из них, а проверка назовёт нехватку."""
    return _rated_device(duty, _ratings(duty)[-1])


def _catalog(duty: Duty) -> list[Series]:
    """Серии, из которых можно выбирать для этой линии.

    Без теплового расцепителя — своя серия IEK; крупнее неё есть только ВА88, об этом скажет проверка.
    """
    breakers = [s for s in duty.catalog if s.kind in catalog.BREAKERS]
    if duty.magnetic:
        return [s for s in breakers if s.magnetic or (s.moulded and s.maker == catalog.MAIN and not s.own)]
    return [s for s in breakers if s.name in duty.series]


def _ratings(duty: Duty) -> list[int]:
    return sorted({a for b in _catalog(duty) for a in _rated(b, duty)})


def _rated(series: Series, duty: Duty) -> tuple[int, ...]:
    return series.single_rated if duty.phase is not Phase.ABC and series.single_rated else series.rated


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
    wanted = duty.line.arc if duty.line.arc is not None else duty.arc_protection and duty.kind in ARC_KINDS
    arc = wanted and rated <= ARC_MAX_A and not duty.fire and not three
    rcd = duty.kind in RCD_KINDS and rated <= FINAL_MAX_A and not duty.fire
    rcbo = duty.rcbo
    if rcd and not three and rated in rcbo.rated and rcbo.icu_ka >= ik_ka:
        curve = "C" if "C" in rcbo.curves else rcbo.curves[0]
        return Device(rcbo.name, rated, curve, 2, rcbo.icu_ka, False, 30, arc=arc, trip=rcbo.trip, maker=rcbo.maker, code=rcbo.code)
    everything = [s for s in catalog.main() if s.kind in catalog.BREAKERS and not s.magnetic]
    fitting = [s for s in _catalog(duty) if rated in _rated(s, duty)] or [s for s in everything if rated in s.rated]
    if not fitting:  # номинал инженера вне каталога: ближайшая серия, проверку покажет отчёт
        fitting = [min(everything, key=lambda s: min(abs(rated - a) for a in s.rated))]
    strong = [s for s in fitting if s.icu_ka >= ik_ka * (1 - 1e-9)] or fitting[-1:]
    # Простая серия без нужной характеристики уступает следующей модульной, у которой она есть.
    series = next((s for s in strong if not s.moulded and curve in s.curves), strong[0])
    moulded = series.moulded
    if not moulded and curve not in series.curves:
        curve = "C" if "C" in series.curves else series.curves[0]
    poles = 3 if three or moulded else 2 if duty.kind is Kind.FLATS else 1  # ввод квартиры — двухполюсный
    rcd_series = catalog.kit(series.maker)["rcd"]["series"] if rcd else ""
    return Device(
        series.name,
        rated,
        "" if moulded else curve,
        poles,
        series.icu_ka,
        moulded,
        30 if rcd else 0,
        rcd_series,
        arc,
        magnetic=series.magnetic,
        trip=series.trip,
        maker=series.maker,
        code=series.code,
    )


def _start_ka(duty: Duty) -> float:
    high = duty.upstream.high
    return high.three_phase_ka(duty.fault_v) if duty.phase is Phase.ABC else high.single_phase_ka(duty.fault_v)


def brand_data(name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(b for b in table("cables_22483")["brands"] if b["name"] == name)
    return found


def _cables(duty: Duty, brand: str, *, forced: bool = False) -> Iterator[Cable]:
    """Сечения марки по возрастанию. forced — вместе с теми, что меньше наименьшего по норме."""
    build = duty.build
    if build == "busbar":
        bus = table("busbars")
        yield from (Cable(bus["series"], "al", False, 5, mm2, 1, build) for mm2 in bus["section_mm2"])
        return
    info = brand_data(brand)
    metal, fire = info["metal"], info["fire"]
    lowest = 0.0 if forced else max(min_section(duty, metal), duty.lowest_mm2 if metal == "cu" else 0.0)
    cores = 3 if duty.phase is not Phase.ABC else 4 if duty.kind in (Kind.MOTOR, Kind.FIRE) else 5
    data = table("cables_50571")
    column = "F" if build == "single" else "E"
    sizes = [s for s, amps in zip(data["sections"], data["three_loaded"][metal][column], strict=True) if amps is not None]
    for size in sizes:
        if size >= lowest:
            yield Cable(brand, metal, fire, cores, size, 1, build)
    for parallel in range(2, MAX_PARALLEL + 1):
        for size in sizes:
            if size >= PARALLEL_FROM_MM2:
                yield Cable(brand, metal, fire, cores, size, parallel, build)


def busbar_rated(mm2: float) -> int:
    bus = table("busbars")
    return int(bus["rated"][bus["section_mm2"].index(mm2)])


def min_section(duty: Duty, metal: str) -> float:
    """Наименьшее сечение, табл. 15.3 СП 256."""
    data = table("loads_sp256")["min_section"]
    if duty.kind is Kind.FLATS or duty.is_riser:
        lowest = data["riser_electric" if duty.electric_stove else "riser_gas"]
    elif duty.kind in (Kind.LIGHT, Kind.EMERGENCY):
        lowest = data["light"]
    elif duty.kind is Kind.COOKER and duty.phase is not Phase.ABC:
        lowest = data["cooker"]
    elif duty.kind is None or duty.kind in (Kind.SOCKET, Kind.CLEANING, Kind.HEAT, Kind.COOKER):
        lowest = data["socket"]
    else:
        lowest = data["light"]
    return float(max(lowest, data["al"])) if metal == "al" else float(lowest)


# --- условия --------------------------------------------------------------------------------------------------------


def ampacity(duty: Duty, cable: Cable) -> float:
    """Допустимый ток по самому тяжёлому участку трассы."""
    if cable.build == "busbar":
        return float(busbar_rated(cable.mm2))
    route = [s for s in duty.line.route if s.length_m] or duty.line.route
    return min(_method_ampacity(s, duty, cable) for s in route)


def _method_ampacity(segment: Segment, duty: Duty, cable: Cable) -> float:
    line, phase = duty.line, duty.phase
    method = segment.method
    if cable.build == "single" and method == "E":
        method = "F"
    data = table("cables_50571")
    index = data["sections"].index(cable.mm2)
    base = data["three_loaded" if phase is Phase.ABC else "two_loaded"][cable.metal][method][index]
    if base is None:
        return 0.0
    temperature = data["ground_temperature" if method == "D1" else "air_temperature"]
    grouping = data["grouping"]
    # Параллельные кабели греют друг друга, поэтому входят в число цепей группы.
    # В лотке и коробе рядом лежат кабели щита, в трубе и по стене — только то, что указано у самой линии.
    neighbours = duty.grouped if segment.way in SHARED_WAYS else line.grouped or 1
    count = max(neighbours, cable.parallel)
    k_group = interpolate(grouping["n"], grouping["tray" if method in ("E", "F") else "bunched"], count)
    return float(base * interpolate(temperature["c"], temperature["k"], line.ambient_c) * k_group * cable.parallel)


def _evaluate(duty: Duty, device: Device, cable: Cable, project: Project) -> Choice:
    settings = project.settings
    line = duty.line
    volts = duty.fault_v
    own = fault.cable(cable.mm2, cable.metal, line.length_m, cable.parallel, settings, duty.near_m, cable.build)
    end = duty.upstream + own
    ik3 = duty.upstream.high.three_phase_ka(volts)
    ik_start = _start_ka(duty)
    with_arc = end.low.plus_resistance(settings.arc_mohm)
    ik1_end = with_arc.single_phase_ka(volts) * 1000
    r, x = fault.cable_ohm_per_km(cable.mm2, cable.metal, settings.hot_c, cable.build)
    moment = next(m for m in (line.moment_length_m, duty.moment_m, line.length_m) if m is not None)
    drop = voltage.drop_percent(duty.p_kw, duty.q_kvar, r / cable.parallel, x / cable.parallel, moment, duty.phase, settings)
    amps = ampacity(duty, cable)
    conditions = [
        Condition("rated", "Расчётный ток не больше номинала", duty.current_a, device.rated_a, "А", True, "ГОСТ Р 50571.4.43, п. 433.1"),
        Condition("overload", "Номинал не больше допустимого тока кабеля", device.rated_a, amps, "А", True, "ГОСТ Р 50571.4.43, п. 433.1"),
        Condition("breaking", "Отключающая способность", device.icu_ka, ik_start, "кА", False, "ГОСТ Р 50571.4.43, п. 434.5.1"),
        *_strength(duty, device, cable, ik_start),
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
    if duty.trip_need_a:
        source = "токовая селективность, методика IEK"
        conditions.append(Condition("selective", "Селективность с автоматами ниже", device.trip_low_a, duty.trip_need_a, "А", False, source))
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


def _strength(duty: Duty, device: Device, cable: Cable, ik_ka: float) -> list[Condition]:
    if cable.build == "busbar":
        bus = table("busbars")
        limit = bus["ik_ka"][bus["section_mm2"].index(cable.mm2)]
        return [Condition("busbar", "Стойкость шинопровода к току КЗ", ik_ka, limit, "кА", True, bus["meta"]["document"])]
    lowest = min_section(duty, cable.metal)
    return [Condition("section", "Наименьшее сечение", cable.mm2, lowest, "мм²", False, "СП 256, табл. 15.3 и п. 10.2"), _thermal(device, cable, ik_ka)]


def _thermal(device: Device, cable: Cable, ik_ka: float) -> Condition:
    k_data = table("cables_50571")["heat_k"]
    k = k_data[cable.metal + ("_large" if cable.mm2 > k_data["large_from"] else "")]
    withstand = (k * cable.mm2 * cable.parallel) ** 2 / 1000
    return Condition("thermal", "Термическая стойкость кабеля", let_through(device, ik_ka), withstand, "кА²·мс", True, "ГОСТ Р 50571.4.43, п. 434.5.2")


def let_through(device: Device, ik_ka: float) -> float:
    """Энергия I²t, тыс. А²·с. Для модульных до 32 А — предел класса токоограничения 3."""
    data = table("devices")
    if not math.isfinite(ik_ka):
        return math.inf
    limits = data["let_through"]
    if not device.moulded and device.rated_a <= FINAL_MAX_A and ik_ka <= limits["ka"][-1]:
        # Для характеристики D стандарт предела не задаёт, берётся ряд C.
        row = limits["16" if device.rated_a <= 16 else "32"]["B" if device.curve == "B" else "C"]
        return float(next(value for ka, value in zip(limits["ka"], row, strict=True) if ik_ka <= ka)) / 1000
    seconds = data["time_s"]["moulded" if device.moulded else "modular"]
    return float((ik_ka * 1000) ** 2 * seconds / 1000)
