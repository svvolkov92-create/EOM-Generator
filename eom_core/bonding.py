"""Сечения проводников системы уравнивания потенциалов."""

from __future__ import annotations

from dataclasses import dataclass

from .calc import Result
from .model import SECTIONS, Bond, Transformer
from .protocol import num
from .tables import table


@dataclass(frozen=True, slots=True)
class Bonding:
    pe_mm2: float  # наибольший защитный проводник установки
    assumed: bool  # вводной кабель не задан: взят наибольший отходящий
    main_mm2: float


def calculate(result: Result) -> Bonding:
    project = result.project
    rule = table("bonding")["main"]
    own = [x.choice.cable.mm2 for x in result.lines.values() if x.choice.cable.build != "busbar"]
    largest = project.supply_pe_mm2 or (project.source.cable_mm2 if isinstance(project.source, Transformer) else None)
    pe = largest or max(own, default=rule["lowest_mm2"])
    wanted = min(max(pe * rule["share"], rule["lowest_mm2"]), rule["highest_mm2"])
    return Bonding(pe, largest is None, next(s for s in SECTIONS if s >= wanted))


def conductor(bond: Bond, found: Bonding) -> str:
    data = table("bonding")
    if bond.conductor:
        return bond.conductor
    if bond.kind == "ground":
        return str(data["ground_conductor"])
    return f"{data['brand']} 1×{num(found.main_mm2 if bond.kind == 'main' else data['local']['mm2'])}"
