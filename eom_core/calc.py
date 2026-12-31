"""Полный расчёт проекта: нагрузки снизу вверх, сечения и токи КЗ сверху вниз."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from . import catalog, fault, guard, loads, selection, voltage
from .fault import Pair
from .guard import Guard
from .loads import Demand
from .model import Board, Kind, Line, Load, Mode, Phase, Project, Settings
from .selection import Choice, Device, Duty
from .tables import table
from .tree import Leaf, Tree, fixed_as_load

MAX_PASSES = 8
MOTORS = frozenset({Kind.MOTOR, Kind.LIFT, Kind.FIRE})
RISER_SHARE = 0.6  # остальное — линии от этажного щита до квартиры
FLAT_SWITCH_A = 63  # до счётчика квартиры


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
    meter: str = ""

    @property
    def worst(self) -> Demand:
        return max(self.demands.values(), key=lambda d: d.current_a)


@dataclass(frozen=True, slots=True)
class InputResult:
    """Ввод ВРУ: секционный аппарат и переключатель вводов."""

    section: int
    demand: Demand
    device: Device
    switch_a: int
    transformer: str

    @property
    def breaker_a(self) -> int:
        return self.device.rated_a

    @property
    def breaker(self) -> str:
        return f"{self.device.series} 3P {self.device.rated_a} А"


@dataclass(slots=True)
class Result:
    project: Project
    tree: Tree
    boards: dict[str, BoardResult] = field(default_factory=dict)
    lines: dict[str, LineResult] = field(default_factory=dict)
    inputs: list[InputResult] = field(default_factory=list)
    duties: dict[str, Duty] = field(default_factory=dict)
    guards: dict[str, Guard] = field(default_factory=dict)


def calculate(project: Project) -> Result:
    tree = Tree(project)
    result = Result(project, tree)
    demands = {b.id: _demands(project, tree, b) for b in (*tree.ordered, *tree.panels)}
    origin = fault.source(project.source, project.settings)
    chosen: dict[str, Choice] = {}
    # Номинал питающей линии зависит от номиналов ниже, а они — от токов КЗ, то есть от сечений выше.
    for _ in range(MAX_PASSES):
        previous = {key: c.device for key, c in chosen.items()}
        chosen = _pass(project, tree, demands, origin, previous, result)
        if previous == {key: c.device for key, c in chosen.items()}:
            break
    for panel in tree.panels:
        _panel(project, tree, demands, panel, result)
    result.inputs = _inputs(project, tree, result)
    result.guards = guard.build(result)
    return result


def _demands(project: Project, tree: Tree, board: Board) -> dict[Mode, Demand]:
    house = board is tree.root
    if board.role == "flat":  # нагрузка квартиры — по табл. 7.1, а не сумма её групп
        flats = [Leaf(line, line.load.model_copy(update={"qty": 1}), tree.board_phase(board)) for _, line in tree.users(board)[:1] if line.load]
        return {Mode.NORMAL: loads.demand(project, flats or tree.leaves(board), Mode.NORMAL, house=False, phase=tree.board_phase(board))}
    leaves = tree.leaves(board)
    phase = tree.board_phase(board)
    modes = (Mode.ONE_INPUT, Mode.FIRE) if house else (Mode.NORMAL, Mode.FIRE)
    return {m: loads.demand(project, leaves, m, house=house, phase=phase) for m in modes}


def _pass(
    project: Project,
    tree: Tree,
    demands: dict[str, dict[Mode, Demand]],
    origin: Pair,
    placed: dict[str, Device],
    result: Result,
) -> dict[str, Choice]:
    volts = project.settings.u_fault
    chosen: dict[str, Choice] = {}
    upstream: dict[str, tuple[Pair, float, float]] = {tree.root.id: (origin, 0.0, 0.0)}
    for board in tree.ordered:
        pair, drop, path_m = upstream[board.id]
        for number, line in enumerate(board.lines, 1):
            duty = _duty(project, tree, demands, board, line, pair, drop, path_m, placed)
            # Повторный проход меняет условия лишь у части линий: остальным подбор уже сделан.
            choice = result.lines[line.id].choice if result.duties.get(line.id) == duty else selection.choose(duty, project)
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
            switch(project, chosen[feeder[1].id].device.rated_a) if feeder else "",
            _meter(board, demands[board.id], tree.board_phase(board)),
        )
    return chosen


def _panel(project: Project, tree: Tree, demands: dict[str, dict[Mode, Demand]], panel: Board, result: Result) -> None:
    """Типовой квартирный щит считается для худшей из квартир: и по потере напряжения, и по токам КЗ."""
    users = [result.lines[line.id] for _, line in tree.users(panel)]
    volts = project.settings.u_fault
    if users:
        ends = [x.choice.impedance for x in users]
        pair = Pair(min((e.high for e in ends), key=lambda z: abs(z.z1)), max((e.low for e in ends), key=lambda z: abs(2 * z.z1 + z.z0)))
        drop, path_m = max(x.drop_total for x in users), max(x.path_m for x in users)
        rated = max(x.choice.device.rated_a for x in users)
        protected = all(x.choice.device.arc for x in users)
    else:  # щит ещё никому не назначен: считается сразу за ВРУ, об этом скажет проверка
        pair, drop, path_m, rated, protected = fault.source(project.source, project.settings), 0.0, 0.0, 0, False
    for number, line in enumerate(panel.lines, 1):
        if line.load is None:
            continue
        duty = _final_duty(project, tree, panel, line, line.load, tree.phase(panel, line), pair, drop, path_m)
        if protected:  # один УЗДП на все цепи квартиры уже стоит в этажном щите, п. 10.14.2
            duty = replace(duty, arc_protection=False)
        choice = selection.choose(duty, project)
        result.duties[line.id] = duty
        s = math.hypot(duty.p_kw, duty.q_kvar)
        cos = duty.p_kw / s if s else 1.0
        length, total = path_m + line.length_m, drop + choice.drop
        result.lines[line.id] = LineResult(line, panel.id, number, duty.phase, duty.p_kw, duty.q_kvar, cos, duty.current_a, total, length, choice)
    low = pair.low.plus_resistance(project.settings.arc_mohm)
    phase = tree.board_phase(panel)
    result.boards[panel.id] = BoardResult(
        panel, phase, 0, demands[panel.id], pair.high.three_phase_ka(volts), low.single_phase_ka(volts), drop, switch(project, rated or FLAT_SWITCH_A)
    )


def _duty(
    project: Project,
    tree: Tree,
    demands: dict[str, dict[Mode, Demand]],
    board: Board,
    line: Line,
    pair: Pair,
    drop: float,
    path_m: float,
    placed: dict[str, Device],
) -> Duty:
    phase = tree.phase(board, line)
    if line.load is not None:
        return _final_duty(project, tree, board, line, line.load, phase, pair, drop, path_m)
    child = tree.boards[line.board_id or ""]
    worst = _feeder_demand(project, tree, demands, line, child, phase)
    leaves = tree.leaves(child)
    flats = [x for x in leaves if x.load.kind is Kind.FLATS]
    lower = [placed[x.id] for x in child.lines if x.id in placed]
    below = max((d.rated_a for d in lower), default=0)
    steps = tree.depth(child) + tree.height(child)
    last = child.floors[-1].offset_m if child.floors else 0.0
    mean = sum(f.offset_m for f in child.floors) / len(child.floors) if child.floors else 0.0
    build = line.build if phase is Phase.ABC else "multi"
    fire = line.reserved or (bool(leaves) and all(x.load.is_fire_safety for x in leaves))
    return Duty(
        line=line,
        phase=phase,
        kind=None,
        p_kw=worst.p_kw,
        q_kvar=worst.q_kvar,
        current_a=worst.current_a,
        start_a=_start_through(leaves, worst.current_a, project.settings),
        below_a=math.ceil(below * project.settings.step - 1e-9),
        fire=fire,
        electric_stove=any(x.load.stove == "electric" for x in flats),
        is_riser=bool(flats),
        drop_limit=_riser_limit(project) - drop if child.floors else project.settings.feeder_du / steps,
        drop_before=drop,
        upstream=pair,
        fault_v=project.settings.u_fault,
        arc_protection=False,
        brands=_brands(project, line, fire=fire, final=False, build=build),
        build=build,
        series=_series(project, tree, board),
        catalog=catalog.of(project),
        rcbo=_rcbo(project),
        grouped=neighbours(board, line),
        trip_need_a=max((d.trip_high_a for d in lower), default=0.0) if project.settings.selective else 0.0,
        near_m=max(0.0, line.length_m - last) if child.floors else None,
        moment_m=max(0.0, line.length_m - last + mean) if child.floors else None,
    )


def _start_through(leaves: Sequence[Leaf], current: float, settings: Settings) -> float:
    """Ток питающей линии при пуске самого тяжёлого двигателя, когда остальное уже работает."""
    rise = 0.0
    for leaf in leaves:
        load = leaf.load
        if load.kind not in MOTORS or load.reserve or not load.unit_kw:
            continue
        one = loads.single_current(loads.power_kw(load) / load.qty, loads.power_factor(load), leaf.phase, settings)
        rise = max(rise, one * (load.start_ratio - 1))
    return current + rise if rise else 0.0


def _feeder_demand(project: Project, tree: Tree, demands: dict[str, dict[Mode, Demand]], line: Line, child: Board, phase: Phase) -> Demand:
    if line.fixed is None:
        return max(demands[child.id].values(), key=lambda d: d.current_a)
    leaf = Leaf(line, fixed_as_load(line), phase)
    return loads.demand(project, [leaf], Mode.FIRE, house=False, phase=phase)


def _riser_limit(project: Project) -> float:
    """Стояк и линия к квартире вместе укладываются в предел за вычетом сетей квартиры."""
    return (voltage.limit_percent(Kind.FLATS, 0) - project.settings.flat_du) * RISER_SHARE


def _brands(project: Project, line: Line, *, fire: bool, final: bool, build: str = "multi") -> tuple[str, ...]:
    if build == "busbar":
        return (table("busbars")["series"],)
    if line.brand:
        return (line.brand,)
    cables = project.settings.cables
    return tuple(cables.fire if fire else cables.final if final else cables.feeder)


def _series(project: Project, tree: Tree, board: Board) -> tuple[str, ...]:
    settings = project.settings
    return tuple(settings.root_breakers if board is tree.root else settings.breakers)


def neighbours(board: Board, line: Line) -> int:
    """Сколько кабелей лежит рядом: решение по линии, по щиту, иначе — все линии щита, идущие в лотке или коробе."""
    return line.grouped or board.grouped or max(1, shared_lines(board))


def shared_lines(board: Board) -> int:
    return sum(1 for x in board.lines if x.build != "busbar" and any(s.way in selection.SHARED_WAYS for s in x.route))


def _final_duty(project: Project, tree: Tree, board: Board, line: Line, load: Load, phase: Phase, pair: Pair, drop: float, path_m: float) -> Duty:
    cos = line.fixed.cos if line.fixed else loads.power_factor(load)
    factor = 1.0 if load.demand is None else load.demand
    p_kw = line.fixed.p_kw if line.fixed else loads.power_kw(load) * factor
    current = loads.single_current(p_kw, cos, phase, project.settings)
    motor = load.kind in MOTORS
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
        series=_series(project, tree, board),
        catalog=catalog.of(project),
        rcbo=_rcbo(project),
        grouped=neighbours(board, line),
        lowest_mm2=_lowest_mm2(project.settings, load.kind),
        magnetic=load.kind is Kind.FIRE and not load.overload_known,
    )


def _lowest_mm2(settings: Settings, kind: Kind) -> float:
    if kind in (Kind.LIGHT, Kind.EMERGENCY):
        return settings.light_mm2
    return settings.socket_mm2 if kind in (Kind.SOCKET, Kind.CLEANING) else 0.0


def _rcbo(project: Project) -> catalog.Series:
    return next(s for s in catalog.of(project) if s.kind == "rcbo" and project.settings.rcbo in ("", s.name))


def switch(project: Project, rated: int) -> str:
    chosen = [s for s in catalog.of(project) if s.kind == "switch" and s.name == project.settings.switch]
    for series in (*chosen, *(s for s in catalog.main() if s.kind == "switch")):
        for amps in series.rated:
            if amps >= rated:
                return f"{series.name} {amps} А"
    return f"выключатель нагрузки {rated} А"


def _meter(board: Board, demands: dict[Mode, Demand], phase: Phase) -> str:
    """Счётчик на вводе щита. В сетях СПЗ прямое включение запрещено (СП 6.13130.2025, п. 5.25)."""
    if not board.meter:
        return ""
    amps = max(d.current_a for d in demands.values())
    direct = table("devices")["ct"]["direct_max_a"]
    if board.role != "fire" and amps <= direct:
        return f"3×230/400 В, 5({direct}) А" if phase is Phase.ABC else "230 В, 5(80) А"
    return f"3×230/400 В, 5(10) А, {_transformer(amps)}"


def meter_model(project: Project, meter: str) -> str:
    """Обозначение счётчика выбранного изготовителя; пусто — тип по техническим условиям."""
    if not project.settings.meters or not meter:
        return ""
    if meter == "прямого включения":
        meter = f"3×230/400 В, 5({table('devices')['ct']['direct_max_a']}) А"
    elif meter.startswith("ТТ "):
        meter = "3×230/400 В, 5(10) А"
    model: str = table("devices")["meters"]["models"][meter.split(", ТТ ")[0]]
    return model


def meter_text(project: Project, meter: str) -> str:
    """Подпись на схеме: модель и параметры."""
    model = meter_model(project, meter)
    return f"{model.split()[0]}, {meter}" if model else meter


def _transformer(amps: float) -> str:
    primary = table("devices")["ct"]["primary"]
    return f"ТТ {next((a for a in primary if a >= amps), primary[-1])}/5"


def _inputs(project: Project, tree: Tree, result: Result) -> list[InputResult]:
    root = tree.root
    lines = [x for x in root.lines if not x.reserved]
    sections = sorted({x.section for x in lines}) or [1]
    whole = result.boards[root.id].worst
    moulded = [s for s in catalog.of(project) if s.moulded and s.name in project.settings.root_breakers]
    makers = {s.maker for s in moulded if not s.own} or {catalog.MAIN}
    moulded += [s for s in catalog.builtin() if s.moulded and s.maker in makers and s not in moulded]
    spare = [s for s in catalog.main() if s.moulded]
    found = []
    for section in sections:
        demand = loads.demand(project, tree.leaves(root, section), Mode.NORMAL, house=True)
        devices = [result.lines[x.id].choice.device for x in lines if x.section == section]
        need = max(demand.current_a, max((d.rated_a for d in devices), default=0) * project.settings.step)
        if project.settings.selective:
            need = max(need, max((d.trip_high_a for d in devices), default=0) / table("devices")["trip"]["moulded"][0])
        device = _input_device((moulded, spare), need, result.boards[root.id].ik3_ka)
        amps = device.rated_a
        # Переключатель вводов в послеаварийном режиме несёт весь дом.
        switch = next((a for a in (100, 250, 400, 630, 1000, 1600) if a >= max(whole.current_a, amps) - 1e-9), 1600)
        meter = _transformer(demand.current_a) if amps > table("devices")["ct"]["direct_max_a"] else "прямого включения"
        found.append(InputResult(section, demand, device, switch, meter))
    return found


def _input_device(pools: tuple[list[catalog.Series], ...], need: float, ik3_ka: float) -> Device:
    """Наименьший номинал из отмеченных серий ВРУ и серий тех же изготовителей, а если их не хватает — из основного каталога."""
    for series in pools:
        options = [(a, s.icu_ka < ik3_ka, i, s) for i, s in enumerate(series) for a in s.rated if a >= need - 1e-9]
        if options:
            amps, _, _, best = min([x for x in options if x[3].own] or options, key=lambda x: x[:3])
            break
    else:
        best = max(pools[-1], key=lambda s: s.rated[-1])
        amps = best.rated[-1]
    return Device(best.name, amps, "", 3, best.icu_ka, True, trip=best.trip, maker=best.maker, code=best.code)
