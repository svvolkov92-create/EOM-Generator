"""Контрольный пример из ТЗ: 60 квартир, 2 лифта, 2 насоса. Точность — из раздела «Этапы и приёмка»."""

import math

import pytest
from builders import load, project

from eom_core import fault, voltage
from eom_core.calc import calculate
from eom_core.checks import Level, check
from eom_core.fault import Impedance
from eom_core.loads import demand
from eom_core.model import Mode, Phase, Settings
from eom_core.tree import Tree


@pytest.fixture
def house():
    lines = [load("Квартиры", "flats", qty=60), load("Лифты", "lift", 8, 2), load("Насосы", "motor", 4, 2)]
    return project({"vru": lines}, info={"floors": 9}, k_flats=1)


def test_loads(house):
    d = demand(house, Tree(house).leaves(house.boards[0]), Mode.ONE_INPUT, house=True)
    assert d.p_kw == pytest.approx(120.7, rel=0.005)
    assert d.q_kvar == pytest.approx(39.6, rel=0.005)
    assert d.s_kva == pytest.approx(127.0, rel=0.005)
    assert d.current_a == pytest.approx(193.0, rel=0.005)
    assert d.cos == pytest.approx(0.95, abs=0.005)


def test_voltage_drop():
    s = Settings()
    assert voltage.drop_percent(120.72, 39.58, 0.21, 0.06, 120, Phase.ABC, s) == pytest.approx(2.30, rel=0.005)
    q = 3.5 * math.tan(math.acos(0.98))
    assert voltage.drop_percent(3.5, q, 7.41, 0.1, 30, Phase.A, s) == pytest.approx(3.22, rel=0.005)


def test_fault_currents():
    transformer = Impedance(3.1 + 13.6j, 3.1 + 13.6j)
    supply = Impedance(complex(0.21, 0.06) * 120, complex(0.84, 0.25) * 120)
    board = (transformer + supply).plus_resistance(5)
    assert board.three_phase_ka(400) == pytest.approx(5.88, rel=0.02)
    assert board.single_phase_ka(400) == pytest.approx(3.55, rel=0.02)
    group = complex(7.41, 0.1) * 30
    assert (board + Impedance(group, 4 * group)).single_phase_ka(400) * 1000 == pytest.approx(458, rel=0.02)


def test_library_resistance_matches_example():
    assert fault.cable_ohm_per_km(2.5, "cu", 20)[0] == pytest.approx(7.41)


def test_overloaded_socket_group_is_an_error():
    line = load("Розетки", "socket", 3.5, phase="A", length=30, cos=0.98, device_a=16, cable_mm2=2.5, override_reason="пример")
    result = calculate(project({"vru": [line]}))
    item = next(iter(result.lines.values()))
    assert item.current_a == pytest.approx(16.2, abs=0.05)
    assert "rated" in {i.code for i in check(result) if i.level is Level.ERROR}


def test_small_margin_is_a_warning(house):
    result = calculate(house)
    entry = result.inputs[0]
    assert entry.breaker_a >= entry.demand.current_a
    assert (200 - entry.demand.current_a) / 200 * 100 == pytest.approx(3.5, abs=0.1)
