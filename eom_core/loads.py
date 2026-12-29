"""Расчётные нагрузки по СП 256.1325800.2016, раздел 7."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from .model import Kind, Load, Mode, Phase, Project, Settings
from .protocol import Step, num
from .tables import interpolate, table
from .tree import Leaf

POWER_KINDS = frozenset({Kind.LIFT, Kind.MOTOR, Kind.HEAT, Kind.COOKER, Kind.OTHER, Kind.FIRE})
LIGHT_KINDS = frozenset({Kind.LIGHT, Kind.EMERGENCY})
TITLES = {
    Kind.FLATS: "Квартиры",
    Kind.LIFT: "Лифты",
    Kind.MOTOR: "Насосы, вентиляторы",
    Kind.LIGHT: "Освещение",
    Kind.EMERGENCY: "Аварийное освещение",
    Kind.SOCKET: "Розетки",
    Kind.HEAT: "Электронагрев",
    Kind.COOKER: "Электроплиты",
    Kind.CLEANING: "Уборочные механизмы",
    Kind.FIRE: "Противопожарные устройства",
    Kind.BUILTIN: "Встроенные помещения",
    Kind.OTHER: "Прочее",
}


@dataclass(frozen=True, slots=True)
class Row:
    title: str
    qty: int
    installed_kw: float
    k: float
    p_kw: float
    q_kvar: float
    source: str


@dataclass(frozen=True, slots=True)
class Demand:
    rows: tuple[Row, ...] = ()
    p_kw: float = 0
    q_kvar: float = 0
    current_a: float = 0
    phases_kva: dict[str, float] = field(default_factory=dict)
    skew_percent: float = 0
    idle_kw: float = 0
    steps: tuple[Step, ...] = ()

    @property
    def installed_kw(self) -> float:
        return sum(r.installed_kw for r in self.rows)

    @property
    def s_kva(self) -> float:
        return math.hypot(self.p_kw, self.q_kvar)

    @property
    def cos(self) -> float:
        return self.p_kw / self.s_kva if self.s_kva else 1.0


def power_kw(load: Load) -> float:
    """Мощность, потребляемая из сети."""
    if load.kind is Kind.FLATS:
        return flat_kw(load.stove, load.qty) * load.qty
    total = load.unit_kw * load.qty
    return total / load.efficiency if load.on_shaft else total


def power_factor(load: Load) -> float:
    if load.cos is not None:
        return load.cos
    cos = table("loads_sp256")["cos"]
    if load.kind is Kind.FLATS:
        return float(cos["flats_electric" if load.stove == "electric" else "flats_other"])
    names = {
        Kind.LIFT: "lift",
        Kind.MOTOR: "motor",
        Kind.FIRE: "motor",
        Kind.LIGHT: "light",
        Kind.EMERGENCY: "light",
        Kind.SOCKET: "socket",
        Kind.CLEANING: "socket",
        Kind.HEAT: "heat",
        Kind.COOKER: "heat",
    }
    return float(cos[names.get(load.kind, "other")])


def flat_kw(stove: str, count: int) -> float:
    """Удельная нагрузка квартиры, кВт."""
    data = table("loads_sp256")["flats"]
    return interpolate(data["counts"], data[stove], count)


def lift_factor(count: int, floors: int) -> float:
    if count <= 1:
        return 1.0
    data = table("loads_sp256")["lifts"]
    return interpolate(data["counts"], data["up_to_12" if floors < 12 else "above_12"], count)


def motor_factor(count: int, share_percent: float) -> float:
    if count <= 1:
        return 1.0
    data = table("loads_sp256")["motors"]
    row = next(r["k"] for r in data["rows"] if share_percent >= r["share"])
    if count <= data["counts"][0]:
        return 1.0 if row[0] is None else float(row[0])
    # При доле меньше 85 % для двух и трёх приёмников в таблице прочерк — берём первую строку.
    filled = [k if k is not None else data["rows"][0]["k"][i] for i, k in enumerate(row)]
    return interpolate(data["counts"], filled, count)


def works(load: Load, mode: Mode) -> bool:
    """Входит ли приёмник в расчёт питающей линии (п. 7.1.9)."""
    if load.reserve or load.kind is Kind.CLEANING:
        return False
    if load.kind is Kind.FIRE:
        return mode is Mode.FIRE
    return not (mode is Mode.FIRE and load.off_in_fire)


def single_current(load_kw: float, cos: float, phase: Phase, settings: Settings) -> float:
    volts = math.sqrt(3) * settings.u_line if phase is Phase.ABC else settings.u_phase
    return load_kw * 1000 / (volts * cos)


class _Sum:
    """Накапливает строки таблицы нагрузок и загрузку фаз."""

    def __init__(self, project: Project, leaves: Sequence[Leaf]) -> None:
        self.project = project
        self.leaves = leaves
        self.rows: list[Row] = []
        self.steps: list[Step] = []
        self.phases = {"A": 0.0, "B": 0.0, "C": 0.0}

    def of(self, *kinds: Kind) -> list[Leaf]:
        return [x for x in self.leaves if x.load.kind in kinds]

    def add(self, title: str, leaves: Sequence[Leaf], factor: Callable[[Leaf], float], source: str) -> float:
        """Добавить группу; factor — итоговый множитель к мощности приёмника."""
        if not leaves:
            return 0.0
        installed = p = q = 0.0
        for leaf in leaves:
            raw = power_kw(leaf.load)
            part = raw * factor(leaf)
            cos = power_factor(leaf.load)
            installed += raw
            p += part
            q += part * math.tan(math.acos(cos))
            self._spread(leaf.phase, part / cos)
        qty = sum(x.load.qty for x in leaves)
        self.rows.append(Row(title, qty, installed, p / installed if installed else 0.0, p, q, source))
        return p

    def _spread(self, phase: Phase, kva: float) -> None:
        if phase is Phase.ABC:
            for name in self.phases:
                self.phases[name] += kva / 3
        else:
            self.phases[phase.value] += kva


def _own(leaf: Leaf, default: float) -> float:
    return default if leaf.load.demand is None else leaf.load.demand


def demand(project: Project, leaves: Sequence[Leaf], mode: Mode, *, house: bool, phase: Phase = Phase.ABC) -> Demand:
    """Расчётная нагрузка узла. house=True — ввод дома: формула (6) с kп.к и 0,9."""
    settings = project.settings
    active = [x for x in leaves if works(x.load, mode)]
    total = _Sum(project, active)
    _add_flats(total, house)
    k_power = settings.k_power if house and any(x.load.kind is Kind.FLATS for x in active) else 1.0
    _add_power(total, k_power)
    for kind in (Kind.LIGHT, Kind.EMERGENCY, Kind.SOCKET):
        total.add(TITLES[kind], total.of(kind), lambda x: _own(x, 1.0), "Кс = 1, п. 7.1.1")
    total.add(
        TITLES[Kind.BUILTIN],
        total.of(Kind.BUILTIN),
        lambda x: _own(x, 1.0) * x.load.coincidence,
        "задание раздела, участие в максимуме — табл. 7.13",
    )
    p = sum(r.p_kw for r in total.rows)
    q = sum(r.q_kvar for r in total.rows)
    s = math.hypot(p, q)
    current, skew, step = _node_current(s, total.phases, phase, settings)
    steps = (
        *total.steps,
        Step("Расчётная мощность", "Рр = ΣРр.i", " + ".join(num(r.p_kw) for r in total.rows) or "0", p, "кВт"),
        Step("Полная мощность", "Sр = √(Рр² + Qр²)", f"√({num(p)}² + {num(q)}²)", s, "кВА", "п. 7.1.12"),
        step,
    )
    idle = sum(power_kw(x.load) for x in leaves if not works(x.load, mode))
    return Demand(tuple(total.rows), p, q, current, total.phases, skew, idle, steps)


def _add_flats(total: _Sum, house: bool) -> None:
    settings = total.project.settings
    for stove in ("electric", "gas", "lpg", "cottage"):
        flats = [x for x in total.of(Kind.FLATS) if x.load.stove == stove]
        count = sum(x.load.qty for x in flats)
        if not count:
            continue
        specific = flat_kw(stove, count)
        # Удельная нагрузка уже усреднена по квартирам; остаток от деления на три фазы неравномерностью не считается.
        even = count >= 3 and len({x.phase for x in flats}) == 3
        k = settings.k_flats if house and count >= 6 else 1.0
        # Удельная нагрузка берётся по всем квартирам узла, а не по каждой линии отдельно.
        total.rows.append(
            Row(
                TITLES[Kind.FLATS],
                count,
                specific * count,
                k,
                specific * count * k,
                sum(_flat_part(total, x, specific * k, even) for x in flats),
                f"{num(specific, 3)} кВт/кв., табл. 7.1" + (f", kп.к = {num(k)}" if k != 1 else ""),
            )
        )
        total.steps.append(
            Step(
                "Нагрузка квартир",
                "Ркв = kп.к · Ркв.уд · n" if k != 1 else "Ркв = Ркв.уд · n",
                (f"{num(k)} · " if k != 1 else "") + f"{num(specific, 3)} · {count}",
                specific * count * k,
                "кВт",
                "СП 256, формула (1), табл. 7.1",
            )
        )


def _flat_part(total: _Sum, leaf: Leaf, specific: float, even: bool) -> float:
    p = specific * leaf.load.qty
    cos = power_factor(leaf.load)
    total._spread(Phase.ABC if even else leaf.phase, p / cos)
    return p * math.tan(math.acos(cos))


def _add_power(total: _Sum, k_power: float) -> None:
    lifts = total.of(Kind.LIFT)
    n_lifts = sum(x.load.qty for x in lifts)
    k_lift = lift_factor(n_lifts, total.project.info.floors)
    motors = total.of(Kind.MOTOR)
    n_motors = sum(x.load.qty for x in motors)
    all_power = sum(power_kw(x.load) for x in total.leaves if x.load.kind in POWER_KINDS)
    share = sum(power_kw(x.load) for x in motors) / all_power * 100 if all_power else 0.0
    k_motor = motor_factor(n_motors, share)
    note = f" × {num(k_power)} по формуле (6)" if k_power != 1 else ""
    before = len(total.rows)
    total.add(TITLES[Kind.LIFT], lifts, lambda x: _own(x, k_lift) * k_power, f"Кс = {num(k_lift)}, табл. 7.4{note}")
    total.add(
        TITLES[Kind.MOTOR],
        motors,
        lambda x: _own(x, k_motor) * k_power,
        f"Кс = {num(k_motor)}, табл. 7.5, доля {num(share, 0)} %{note}",
    )
    for kind in (Kind.HEAT, Kind.COOKER, Kind.OTHER, Kind.FIRE):
        total.add(TITLES[kind], total.of(kind), lambda x: _own(x, 1.0) * k_power, f"Кс = 1 или задан инженером{note}")
    rows = total.rows[before:]
    if rows and k_power != 1:
        parts = " + ".join(num(r.p_kw / k_power) for r in rows)
        value = sum(r.p_kw for r in rows)
        total.steps.append(Step("Силовые приёмники", "0,9 · Рс", f"{num(k_power)} · ({parts})", value, "кВт", "СП 256, формула (6)"))


def _node_current(s_kva: float, phases: dict[str, float], phase: Phase, settings: Settings) -> tuple[float, float, Step]:
    if phase is not Phase.ABC:
        current = s_kva * 1000 / settings.u_phase
        return current, 0.0, Step("Расчётный ток", "Iр = Sр / Uф", f"{num(s_kva)} / {num(settings.u_phase / 1000, 3)}", current, "А")
    top, low = max(phases.values()), min(phases.values())
    skew = (top - low) / top * 100 if top else 0.0
    balanced = s_kva * 1000 / (math.sqrt(3) * settings.u_line)
    if skew > table("loads_sp256")["skew"]["feeder"]:
        worst = top * 1000 / settings.u_phase
        if worst > balanced:
            text = f"{num(top)} / {num(settings.u_phase / 1000, 3)}"
            return worst, skew, Step("Расчётный ток", "Iр = Sф.max / Uф (неравномерная нагрузка)", text, worst, "А", "СП 256, п. 10.5")
    text = f"{num(s_kva)} / (√3 · {num(settings.u_line / 1000, 3)})"
    return balanced, skew, Step("Расчётный ток", "Iр = Sр / (√3 · Uл)", text, balanced, "А")
