"""Сверка с двумя выпущенными комплектами мастерской. Числа обезличены: ни объектов, ни адресов здесь нет."""

import math

import pytest
from builders import load, project

from eom_core.calc import calculate
from eom_core.loads import demand, flat_kw, single_current
from eom_core.model import Mode, Phase, Settings
from eom_core.tree import Tree


@pytest.mark.parametrize(("count", "kw"), [(6, 5.1), (7, 4.66), (20, 2.47), (24, 2.2), (88, 1.56)])
def test_specific_flat_load(count, kw):
    assert flat_kw("electric", count) == pytest.approx(kw, abs=0.01)


@pytest.mark.parametrize(
    ("kw", "cos", "phase", "amps"),
    [
        (52.8, 0.98, Phase.ABC, 81.9),
        (49.4, 0.98, Phase.ABC, 76.6),
        (30.6, 0.98, Phase.ABC, 47.4),
        (26.05, 0.9, Phase.ABC, 44.0),
        (77.44, 0.85, Phase.ABC, 138.6),
        (3.27 * 0.22 * 0.95, 0.95, Phase.A, 3.27),
        (0.5, 0.98, Phase.A, 2.3),
    ],
)
def test_currents(kw, cos, phase, amps):
    assert single_current(kw, cos, phase, Settings()) == pytest.approx(amps, abs=0.05, rel=0.0015)


def test_section_sum():
    """Секция высотного дома: в комплекте мощности щитов сложены без kп.к и 0,9."""
    boards = [("ИТП", 10), ("ОДН", 26.05), ("Связь", 1), ("Зарядные станции", 77.44)]
    lines = [load(f"Стояк {i}", "flats", qty=q) for i, q in enumerate((24, 24, 20, 20))]
    lines += [load(name, "builtin", kw) for name, kw in boards]
    p = project({"vru": lines}, k_flats=1, k_power=1)
    d = demand(p, Tree(p).leaves(p.boards[0]), Mode.ONE_INPUT, house=True)
    assert d.p_kw == pytest.approx(251.77, rel=0.005)


@pytest.mark.parametrize(
    ("kw", "metres", "mm2", "metal", "percent"),
    [(52.8, 68, 50, "al", 1.63), (52.8, 98, 70, "al", 1.68), (26.05, 25, 16, "cu", 0.57), (10, 30, 4, "cu", 1.04)],
)
def test_voltage_drop_close_to_moment_method(kw, metres, mm2, metal, percent):
    """В комплектах потери посчитаны по моментам: C = 72 и 44. Отличие до 6 %: у нас сопротивления жил из ГОСТ 22483."""
    line = load(
        "Линия", "builtin", kw, length=metres, brand={"cu": "ВВГнг(А)-LS", "al": "АВВГнг(А)-LS"}[metal], cable_mm2=mm2, override_reason="сверка", cos=0.9999
    )
    ours = next(iter(calculate(project({"vru": [line]}, hot_c=40)).lines.values())).choice.drop
    assert ours == pytest.approx(percent, rel=0.06)


def test_floor_board_feeds_flats_like_the_reference():
    """Этажный щит: квартира 10 кВт — автомат C50 и ВВГнг(А)-LS 3×10."""
    line = load("ЩК", "flats", qty=1, phase="A", length=15)
    choice = next(iter(calculate(project({"vru": [line]})).lines.values())).choice
    assert (choice.device.curve, choice.device.rated_a, choice.cable.size) == ("C", 50, "3×10")


def test_power_triangle_is_not_averaged():
    lines = [load("Квартиры", "flats", qty=88), load("Лифты", "lift", 9, 3)]
    p = project({"vru": lines}, k_flats=1)
    d = demand(p, Tree(p).leaves(p.boards[0]), Mode.ONE_INPUT, house=True)
    assert d.s_kva == pytest.approx(math.hypot(d.p_kw, d.q_kvar))
