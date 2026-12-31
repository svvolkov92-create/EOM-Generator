"""Сверка с независимым расчётом: pandapower считает токи КЗ по МЭК 60909 и режим сети методом Ньютона.

Сопротивления берутся те же, а сложение, симметричные составляющие и потери напряжения считает чужая программа.
"""

import math

import pandapower as pp
import pandapower.shortcircuit as sc
import pytest

from eom_core import fault, voltage
from eom_core.calc import calculate
from eom_core.model import Phase, Project
from eom_engine.core import Engine

C_MAX = 1.05  # коэффициент напряжения МЭК 60909 для сетей до 1 кВ с допуском +6 %: в ГОСТ 28249 его нет


def _projects():
    known = Engine().example()
    transformer = {**known, "source": {"kind": "transformer", "power_kva": 630, "uk_percent": 5.5, "loss_kw": 7.6, "cable_m": 80, "cable_mm2": 185}}
    for data in (known, transformer):
        yield Project.model_validate(data)


@pytest.fixture(scope="module", params=[0, 1], ids=["токи КЗ заданы", "трансформатор"])
def solved(request):
    project = list(_projects())[request.param]
    return project, calculate(project)


def _network(project, result):
    """Дерево линий: каждая линия — ветвь, в конце каждой — узел."""
    net = pp.create_empty_network(sn_mva=1)
    volts = project.settings.u_fault / 1000
    source = fault.source(project.source, project.settings).high
    grid = pp.create_bus(net, vn_kv=volts)
    x0 = source.z0.imag / source.z1.imag
    pp.create_ext_grid(
        net,
        grid,
        s_sc_max_mva=C_MAX * volts**2 / (abs(source.z1) / 1000),
        rx_max=source.z1.real / source.z1.imag,
        x0x_max=x0,
        r0x0_max=source.z0.real / source.z0.imag if source.z0.imag else 0,
    )
    nodes, ends = {result.tree.root.id: grid}, {}
    for board in result.tree.ordered:
        for line in board.lines:
            if board.floors or (line.board_id and result.tree.boards[line.board_id].floors) or not line.length_m:
                continue  # у стояка токи берутся в ближнем и дальнем концах, это проверяет test_floors
            cable = result.lines[line.id].choice.cable
            r, x = fault.cable_ohm_per_km(cable.mm2, cable.metal, 20, cable.build)
            bus = pp.create_bus(net, vn_kv=volts)
            pp.create_line_from_parameters(
                net,
                nodes[board.id],
                bus,
                line.length_m / 1000,
                r,
                x,
                0,
                10,
                r0_ohm_per_km=4 * r,
                x0_ohm_per_km=4 * x,
                c0_nf_per_km=0,
                parallel=cable.parallel,
            )
            ends[line.id] = bus
            if line.board_id:
                nodes[line.board_id] = bus
    return net, ends


@pytest.mark.parametrize("kind", ["3ph", "1ph"])
def test_fault_currents(solved, kind):
    project, result = solved
    net, ends = _network(project, result)
    sc.calc_sc(net, fault=kind, case="max", lv_tol_percent=6)
    assert len(ends) > 30
    for line_id, bus in ends.items():
        own = result.lines[line_id].choice.impedance.high
        ours = own.three_phase_ka(400) if kind == "3ph" else own.single_phase_ka(400)
        assert ours == pytest.approx(net.res_bus_sc.ikss_ka[bus] / C_MAX, rel=0.002), result.lines[line_id].line.name


def test_voltage_drop(solved):
    """Наша формула линейная, у pandapower — точный режим: расходятся на квадрат самой потери."""
    project, result = solved
    settings = project.settings
    for item in result.lines.values():
        cable, line = item.choice.cable, item.line
        if not item.p_kw or (line.board_id and result.tree.boards[line.board_id].floors):
            continue
        r, x = fault.cable_ohm_per_km(cable.mm2, cable.metal, settings.hot_c, cable.build)
        three = item.phase is Phase.ABC
        volts, loop = (settings.u_line, 1) if three else (settings.u_phase, 2)
        net = pp.create_empty_network()
        start, end = pp.create_bus(net, volts / 1000), pp.create_bus(net, volts / 1000)
        pp.create_ext_grid(net, start)
        pp.create_line_from_parameters(net, start, end, line.length_m / 1000, loop * r / cable.parallel, loop * x / cable.parallel, 0, 10)
        pp.create_load(net, end, item.p_kw / 1000, item.q_kvar / 1000)
        pp.runpp(net)
        theirs = (1 - net.res_bus.vm_pu[end]) * 100
        ours = voltage.drop_percent(item.p_kw, item.q_kvar, r / cable.parallel, x / cable.parallel, line.length_m, item.phase, settings)
        assert ours == pytest.approx(theirs, abs=0.01 + theirs**2 / 50), line.name


def test_line_current(solved):
    _, result = solved
    for item in result.lines.values():
        volts = math.sqrt(3) * 380 if item.phase is Phase.ABC else 220
        s_va = math.hypot(item.p_kw, item.q_kvar) * 1000
        if not (item.line.board_id and item.phase is Phase.ABC):  # ток питающей линии берётся по самой нагруженной фазе
            assert item.current_a == pytest.approx(s_va / volts, rel=0.001)
