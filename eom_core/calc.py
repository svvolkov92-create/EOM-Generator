"""Полный расчёт проекта: нагрузки снизу вверх, сечения и токи КЗ сверху вниз."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import fault, loads, selection, voltage
from .fault import Pair
from .loads import Demand
from .model import Board, Kind, Line, Load, Mode, Phase, Project
from .selection import Choice, Duty
from .tables import table
from .tree import Leaf, Tree, fixed_as_load

MAX_PASSES = 8
RISER_SHARE = 0.6  # остальное — линии от этажного щита до квартиры


@dataclass(frozen=True, slots=True)
class LineResult:
    line: Line
    board_id: str
    number: int
    phase: Phase
    p_kw: float
    q_kvar: float
    cos: float
    current_a: float
    drop_total: float
    path_m: float
    choice: Choice


@dataclass(frozen=True, slots=True)
class BoardResult:
    board: Board
    phase: Phase
    depth: int
    demands: dict[Mode, Demand]
    ik3_ka: float
    ik1_ka: float
    drop: float
    switch: str

    @property
    def worst(self) -> Demand:
        return max(self.demands.values(), key=lambda d: d.current_a)


@dataclass(frozen=True, slots=True)
class InputResult:
    """Ввод ВРУ: секционный аппарат и переключатель вводов."""

    section: int
    demand: Demand
    breaker_a: int
    breaker: str
    switch_a: int
    transformer: str


@dataclass(slots=True)
class Result:
    project: Project
    tree: Tree
    boards: dict[str, BoardResult] = field(default_factory=dict)
    lines: dict[str, LineResult] = field(default_factory=dict)
    inputs: list[InputResult] = field(default_factory=list)
    duties: dict[str, Duty] = field(default_factory=dict)


def calculate(project: Project) -> Result:
    tree = Tree(project)
    result = Result(project, tree)
    demands = {b.id: _demands(project, tree, b) for b in tree.ordered}
    origin = fault.source(project.source, project.settings)
    chosen: dict[str, Choice] = {}
    # Номинал питающей линии зависит от номиналов ниже, а они — от токов КЗ, то есть от сечений выше.
    for _ in range(MAX_PASSES):
        previous = {key: c.device.rated_a for key, c in chosen.items()}
        chosen = _pass(project, tree, demands, origin, previous, result)
        if previous == {key: c.device.rated_a for key, c in chosen.items()}:
            break
    result.inputs = _inputs(project, tree, result)
    return result


def _demands(project: Project, tree: Tree, board: Board) -> dict[Mode, Demand]:
    house = board is tree.root
    leaves = tree.leaves(board)
    phase = tree.board_phase(board)
    modes = (Mode.ONE_INPUT, Mode.FIRE) if house else (Mode.NORMAL, Mode.FIRE)
    return {m: loads.demand(project, leaves, m, house=house, phase=phase) for m in modes}


def _pass(
    project: Project,
    tree: Tree,
    demands: dict[str, dict[Mode, Demand]],
    origin: Pair,
    rated: dict[str, int],
    result: Result,
) -> dict[str, Choice]:
    volts = project.settings.u_fault
    chosen: dict[str, Choice] = {}
    upstream: dict[str, tuple[Pair, float, float]] = {tree.root.id: (origin, 0.0, 0.0)}
    for board in tree.ordered:
        pair, drop, path_m = upstream[board.id]
        for number, line in enumerate(board.lines, 1):
            duty = _duty(project, tree, demands, board, line, pair, drop, path_m, rated)
            choice = selection.choose(duty, project)
            chosen[line.id] = choice
            result.duties[line.id] = duty
            total = drop + choice.drop
            length = path_m + line.length_m
            if line.board_id:
                upstream[line.board_id] = (choice.impedance, total, length)
            s = math.hypot(duty.p_kw, duty.q_kvar)
            cos = duty.p_kw / s if s else 1.0
            result.lines[line.id] = LineResult(line, board.id, number, duty.phase, duty.p_kw, duty.q_kvar, cos, duty.current_a, total, length, choice)
        feeder = tree.feeder.get(board.id)
        result.boards[board.id] = BoardResult(
            board,
            tree.board_phase(board),
            tree.depth(board),
            demands[board.id],
            pair.high.three_phase_ka(volts),
            pair.low.plus_resistance(project.settings.arc_mohm).single_phase_ka(volts),
            drop,
            _switch(chosen[feeder[1].id].device.rated_a) if feeder else "",
        )
    return chosen


def _duty(
    project: Project,
    tree: Tree,
    demands: dict[str, dict[Mode, Demand]],
    board: Board,
    line: Line,
    pair: Pair,
    drop: float,
    path_m: float,
    rated: dict[str, int],
) -> Duty:
    phase = tree.phase(board, line)
    if line.load is not None:
        return _final_duty(project, line, line.load, phase, pair, drop, path_m)
    child = tree.boards[line.board_id or ""]
    worst = _feeder_demand(project, tree, demands, line, child, phase)
    leaves = tree.leaves(child)
    flats = [x for x in leaves if x.load.kind is Kind.FLATS]
    below = max((rated.get(x.id, 0) for x in child.lines), default=0)
    steps = tree.depth(child) + tree.height(child)
    last = child.floors[-1].offset_m if child.floors else 0.0
    mean = sum(f.offset_m for f in child.floors) / len(child.floors) if child.floors else 0.0
    fire = line.reserved or (bool(leaves) and all(x.load.is_fire_safety for x in leaves))
    return Duty(
        line=line,
        phase=phase,
        kind=None,
        p_kw=worst.p_kw,
        q_kvar=worst.q_kvar,
        current_a=worst.current_a,
        start_a=0.0,
        below_a=math.ceil(below * project.settings.step - 1e-9),
        fire=fire,
        electric_stove=any(x.load.stove == "electric" for x in flats),
        is_riser=bool(flats),
        drop_limit=_riser_limit(project) - drop if child.floors else project.settings.feeder_du / steps,
        drop_before=drop,
        upstream=pair,
        fault_v=project.settings.u_fault,
        arc_protection=False,
        brands=_brands(project, line, fire=fire, final=False),
        series=tuple(project.settings.breakers),
        near_m=max(0.0, line.length_m - last) if child.floors else None,
        moment_m=max(0.0, line.length_m - last + mean) if child.floors else None,
    )


def _feeder_demand(project: Project, tree: Tree, demands: dict[str, dict[Mode, Demand]], line: Line, child: Board, phase: Phase) -> Demand:
    if line.fixed is None:
        return max(demands[child.id].values(), key=lambda d: d.current_a)
    leaf = Leaf(line, fixed_as_load(line), phase)
    return loads.demand(project, [leaf], Mode.FIRE, house=False, phase=phase)


def _riser_limit(project: Project) -> float:
    """Стояк и линия к квартире вместе укладываются в предел за вычетом сетей квартиры."""
    return (voltage.limit_percent(Kind.FLATS, 0) - project.settings.flat_du) * RISER_SHARE


def _brands(project: Project, line: Line, *, fire: bool, final: bool) -> tuple[str, ...]:
    if line.brand:
        return (line.brand,)
    cables = project.settings.cables
    return tuple(cables.fire if fire else cables.final if final else cables.feeder)


def _final_duty(project: Project, line: Line, load: Load, phase: Phase, pair: Pair, drop: float, path_m: float) -> Duty:
    cos = line.fixed.cos if line.fixed else loads.power_factor(load)
    factor = 1.0 if load.demand is None else load.demand
    p_kw = line.fixed.p_kw if line.fixed else loads.power_kw(load) * factor
    current = loads.single_current(p_kw, cos, phase, project.settings)
    motor = load.kind in (Kind.MOTOR, Kind.LIFT, Kind.FIRE)
    # На общей линии нескольких двигателей пускается один, остальные уже работают.
    start = current * (load.start_ratio + load.qty - 1) / load.qty if motor else 0.0
    return Duty(
        line=line,
        phase=phase,
        kind=load.kind,
        p_kw=p_kw,
        q_kvar=p_kw * math.tan(math.acos(cos)),
        current_a=current,
        start_a=start,
        below_a=0,
        fire=load.is_fire_safety,
        electric_stove=load.stove == "electric",
        is_riser=load.kind is Kind.FLATS,
        drop_limit=voltage.limit_percent(load.kind, path_m + line.length_m) - (project.settings.flat_du if load.kind is Kind.FLATS else 0),
        drop_before=drop,
        upstream=pair,
        fault_v=project.settings.u_fault,
        arc_protection=project.settings.arc_protection,
        brands=_brands(project, line, fire=load.is_fire_safety, final=load.kind is not Kind.FLATS or load.qty == 1),
        series=tuple(project.settings.breakers),
    )


def _switch(rated: int) -> str:
    for series in table("devices")["switches"]:
        for amps in series["rated"]:
            if amps >= rated:
                return f"{series['series']} {amps} А"
    return f"выключатель нагрузки {rated} А"


def _inputs(project: Project, tree: Tree, result: Result) -> list[InputResult]:
    root = tree.root
    sections = sorted({line.section for line in root.lines}) or [1]
    whole = result.boards[root.id].worst
    ratings = sorted({a for b in table("devices")["breakers"] for a in b["rated"] if b["type"] == "moulded"})
    found = []
    for section in sections:
        demand = loads.demand(project, tree.leaves(root, section), Mode.NORMAL, house=True)
        if len(sections) == 1:
            demand = whole
        below = max((result.lines[x.id].choice.device.rated_a for x in root.lines if x.section == section), default=0)
        need = max(demand.current_a, below * project.settings.step)
        amps = next((a for a in ratings if a >= need - 1e-9), ratings[-1])
        series = next(b["series"] for b in table("devices")["breakers"] if amps in b["rated"] and b["type"] == "moulded")
        # Переключатель вводов в послеаварийном режиме несёт весь дом.
        switch = next((a for a in (100, 250, 400, 630, 1000, 1600) if a >= max(whole.current_a, amps) - 1e-9), 1600)
        ratio = next((a for a in (100, 150, 200, 250, 300, 400, 500, 600, 800, 1000, 1500) if a >= demand.current_a), 1500)
        meter = f"ТТ {ratio}/5" if amps > 100 else "прямого включения"
        found.append(InputResult(section, demand, amps, f"{series} 3P {amps} А", switch, meter))
    return found
