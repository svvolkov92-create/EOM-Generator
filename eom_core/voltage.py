"""Потеря напряжения и её пределы (СП 256, п. 8.23)."""

from __future__ import annotations

from .model import Kind, Phase, Settings
from .tables import table


def drop_percent(p_kw: float, q_kvar: float, r: float, x: float, length_m: float, phase: Phase, settings: Settings) -> float:
    """r и x — Ом/км на фазу. Для однофазной линии ток идёт туда и обратно, поэтому множитель 2."""
    km = length_m / 1000
    volts, wires = (settings.u_line, 1) if phase is Phase.ABC else (settings.u_phase, 2)
    return wires * (p_kw * r + q_kvar * x) * km * 1000 / volts**2 * 100


def limit_percent(kind: Kind, path_m: float) -> float:
    """Предел потерь от ВРУ с надбавкой для линий длиннее 100 м."""
    data = table("loads_sp256")["voltage"]
    base = data["light"] if kind in (Kind.LIGHT, Kind.EMERGENCY) else data["other"]
    extra = max(0.0, path_m - data["long_from_m"]) * data["long_per_m"]
    return float(base + min(extra, data["long_max"]))
