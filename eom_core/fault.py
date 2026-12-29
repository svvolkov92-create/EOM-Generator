"""Токи КЗ до 1 кВ по ГОСТ 28249-93, метод симметричных составляющих. Сопротивления в мОм."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .model import KnownFault, Settings, Transformer
from .tables import table

COPPER_SLOPE = 0.004  # температурный коэффициент сопротивления меди и алюминия, 1/°C


@dataclass(frozen=True, slots=True)
class Impedance:
    """Прямая и нулевая последовательности от источника до точки."""

    z1: complex = 0j
    z0: complex = 0j

    def __add__(self, other: Impedance) -> Impedance:
        return Impedance(self.z1 + other.z1, self.z0 + other.z0)

    def plus_resistance(self, mohm: float) -> Impedance:
        """Переходные контакты или дуга: одинаково в обеих последовательностях."""
        return Impedance(self.z1 + mohm, self.z0 + mohm)

    def three_phase_ka(self, volts: float) -> float:
        return volts / (math.sqrt(3) * abs(self.z1)) if self.z1 else math.inf

    def single_phase_ka(self, volts: float) -> float:
        loop = 2 * self.z1 + self.z0
        return math.sqrt(3) * volts / abs(loop) if loop else math.inf


@dataclass(frozen=True, slots=True)
class Pair:
    """Наибольший режим — холодные жилы без дуги, наименьший — нагретые жилы с контактами и дугой."""

    high: Impedance
    low: Impedance

    def __add__(self, other: Pair) -> Pair:
        return Pair(self.high + other.high, self.low + other.low)


def cable_ohm_per_km(mm2: float, metal: str, celsius: float, build: str = "multi") -> tuple[float, float]:
    """Активное и реактивное сопротивления жилы, Ом/км (они же мОм/м)."""
    if build == "busbar":
        bus = table("busbars")
        index = bus["section_mm2"].index(mm2)
        return bus["r20" if celsius <= 20 else "r_hot"][index], bus["x"][index]
    data = table("cables_22483")
    index = data["sections"].index(mm2)
    r20 = data["r20"][metal][index]
    if r20 is None:
        raise ValueError(f"нет сопротивления для сечения {mm2} мм² ({metal})")
    return r20 * (1 + COPPER_SLOPE * (celsius - 20)), data["single_x"]["ohm_per_km"] if build == "single" else data["x"][index]


def cable(mm2: float, metal: str, length_m: float, parallel: int, settings: Settings, near_m: float | None = None, build: str = "multi") -> Pair:
    """Петля «фаза — защитный проводник»: z0 = zф + 3·zPE. У кабеля PE того же сечения, у шинопровода — по каталогу.

    near_m — ближнее ответвление стояка: наибольший ток берётся там, наименьший — в дальнем конце.
    """

    protective = table("busbars")["pe_ratio"] if build == "busbar" else 1

    def at(celsius: float, metres: float) -> Impedance:
        r, x = cable_ohm_per_km(mm2, metal, celsius, build)
        z = complex(r, x) * metres / parallel
        return Impedance(z, (1 + 3 * protective) * z)

    return Pair(at(20, length_m if near_m is None else near_m), at(settings.hot_c, length_m))


def source(src: Transformer | KnownFault, settings: Settings) -> Pair:
    pair = _known(src, settings) if isinstance(src, KnownFault) else _transformer(src, settings)
    return Pair(pair.high, pair.low.plus_resistance(settings.contact_mohm))


def _transformer(src: Transformer, settings: Settings) -> Pair:
    # Uср.нн² / S: вольты и кВА дают мОм
    base = settings.u_fault**2 / src.power_kva
    z = src.uk_percent / 100 * base
    r = src.loss_kw / src.power_kva * base
    if r >= z:
        raise ValueError("потери КЗ трансформатора не согласуются с uк")
    z1 = complex(r, math.sqrt(z * z - r * r))
    explicit = src.r0_mohm is not None and src.x0_mohm is not None
    z0 = complex(src.r0_mohm or 0, src.x0_mohm or 0) if explicit else z1
    own = Impedance(z1, z0)
    line = cable(src.cable_mm2, src.cable_metal, src.cable_m, src.cable_parallel, settings)
    return Pair(own + line.high, own + line.low)


def _known(src: KnownFault, settings: Settings) -> Pair:
    """Угол сопротивления сети неизвестен, поэтому берутся крайние случаи.

    Для наибольших токов сеть чисто индуктивная (сумма с активным кабелем меньше),
    для наименьших — чисто активная (сумма больше). Обе оценки в запас.
    """
    z1 = settings.u_fault / (math.sqrt(3) * src.ik3_ka)
    z0 = max(math.sqrt(3) * settings.u_fault / src.ik1_ka - 2 * z1, 0.0)
    return Pair(Impedance(complex(0, z1), complex(0, z0)), Impedance(complex(z1), complex(z0)))
