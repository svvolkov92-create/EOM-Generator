"""Поведение ядра: дерево, подбор, проверки, отказ от плохих данных."""

import math
import time
from itertools import pairwise

import pytest
from builders import KNOWN, feed, load, project
from pydantic import ValidationError

from eom_core import fault
from eom_core.calc import calculate
from eom_core.checks import Level, check
from eom_core.loads import lift_factor, motor_factor
from eom_core.model import Project, Settings, Transformer
from eom_core.tables import unverified


def codes(result, level=Level.ERROR):
    return {i.code for i in check(result) if i.level is level}


def only(result):
    return next(iter(result.lines.values()))


def nested():
    return project(
        {
            "vru": [feed("floor", 24), load("Лифт", "lift", 9)],
            "floor": [feed("room", 12), load("Свет", "light", 0.86, phase="A", length=30)],
            "room": [feed("rack", 6, phase="B"), load("Розетки", "socket", 1.6, phase="C", length=12)],
            "rack": [load("Стойка", "other", 1, phase="A", length=5)],
        }
    )


def test_single_phase_board_forces_phase_below():
    result = calculate(nested())
    stand = next(x for x in result.lines.values() if x.line.name == "Стойка")
    assert stand.phase == "B"
    assert result.boards["rack"].phase == "B"


def test_drop_and_fault_accumulate_down_the_chain():
    result = calculate(nested())
    drops = [result.boards[key].drop for key in ("vru", "floor", "room", "rack")]
    faults = [result.boards[key].ik1_ka for key in ("vru", "floor", "room", "rack")]
    assert drops == sorted(drops)
    assert faults == sorted(faults, reverse=True)


def test_ratings_step_up_the_chain():
    result = calculate(nested())
    chain = [result.lines[f"f_{key}"].choice.device.rated_a for key in ("rack", "room", "floor")]
    assert all(upper >= lower * 1.25 for lower, upper in pairwise(chain))


def test_automatic_choice_has_no_safety_errors():
    result = calculate(nested())
    assert not codes(result)
    assert all(not x.choice.failed for x in result.lines.values())


@pytest.mark.parametrize(
    ("boards", "message"),
    [
        ({"vru": [], "lost": []}, "без питания"),
        ({"vru": [feed("a")], "a": [feed("vru")]}, "петля"),
        ({"vru": [feed("a"), {**feed("a"), "id": "x"}], "a": []}, "по двум линиям"),
        ({"vru": [feed("nowhere")]}, "несуществующий"),
    ],
)
def test_broken_trees_are_rejected(boards, message):
    with pytest.raises(ValidationError, match=message):
        project(boards)


@pytest.mark.parametrize("value", [math.nan, math.inf, -1, 1e9, "много"])
def test_bad_numbers_are_rejected(value):
    with pytest.raises(ValidationError):
        project({"vru": [load("Свет", "light", value)]})


@pytest.mark.parametrize("extra", [{"unknown": 1}, {"name": "a\x00b"}, {"id": "../../x"}, {"cable_mm2": 3, "override_reason": "x"}, {"device_a": 16}])
def test_bad_line_fields_are_rejected(extra):
    line = {**load("Свет", "light", 1), **extra}
    with pytest.raises(ValidationError):
        Project.model_validate({"source": KNOWN, "boards": [{"id": "v", "name": "v", "lines": [line]}]})


def test_fire_load_counts_only_in_fire_mode_and_needs_backup():
    result = calculate(project({"vru": [load("Дымоудаление", "fire", 11), load("Свет", "light", 1)]}))
    demands = {m.value: d.p_kw for m, d in result.boards["vru"].demands.items()}
    assert demands["one_input"] == pytest.approx(1)
    assert demands["fire"] == pytest.approx(12)
    assert "backup" in codes(result)


def test_fire_panel_gets_fire_resistant_cable_without_rcd():
    result = calculate(
        project({"vru": [feed("pespz", reserved=True)], "pespz": [load("Дымоудаление", "fire", 11, length=80), load("Табло", "emergency", 0.2, 10, phase="A")]})
    )
    assert all(x.choice.cable.brand == "ВВГнг(А)-FRLS" for x in result.lines.values())
    assert all(not x.choice.device.rcd_ma for x in result.lines.values())
    assert "backup" not in codes(result)


def test_reserve_pump_is_idle_but_its_own_line_is_sized():
    result = calculate(project({"vru": [load("Рабочий", "motor", 4), load("Резервный", "motor", 4, reserve=True)]}))
    assert result.boards["vru"].worst.p_kw == pytest.approx(4)
    working, reserve = result.lines.values()
    assert working.choice.device == reserve.choice.device


def test_socket_line_has_rcd():
    choice = only(calculate(project({"vru": [load("Розетки", "socket", 1, phase="A")]}))).choice
    assert choice.device.rcd_ma == 30
    assert choice.cable.mm2 >= 2.5


def test_strong_network_needs_stronger_breaker():
    source = {**KNOWN, "ik3_ka": 9, "ik1_ka": 8}
    device = only(calculate(project({"vru": [load("Свет", "light", 0.5, phase="A")]}, source=source))).choice.device
    assert device.icu_ka >= 8


def test_long_line_explains_its_section():
    choice = only(calculate(project({"vru": [load("Насос", "motor", 7.5, length=180)]}))).choice
    assert not choice.failed
    assert choice.decided_by.startswith("меньшее сечение не проходит")
    assert len(choice.options) > 1


def test_thin_manual_cable_is_an_error_not_silently_fixed():
    line = load("Кондиционер", "motor", 2.6, phase="A", length=95, cable_mm2=1.5, override_reason="наличие")
    result = calculate(project({"vru": [line]}))
    assert only(result).choice.cable.mm2 == 1.5
    assert {"drop", "far_fault"} <= codes(result)


def test_limit_from_technical_conditions():
    result = calculate(project({"vru": [load("Печь", "heat", 60)]}, info={"allowed_kw": 50}))
    assert "allowed" in codes(result)


def test_unverified_tables_are_reported():
    assert unverified()
    assert "tables" in codes(calculate(nested()), Level.WARNING)


def test_factors_from_tables():
    assert (lift_factor(1, 9), lift_factor(2, 9), lift_factor(4, 9), lift_factor(3, 23)) == (1, 0.8, 0.7, 0.9)
    assert motor_factor(2, 33) == 1
    assert motor_factor(8, 100) == 0.75
    assert motor_factor(4, 30) == pytest.approx(0.775)


def test_transformer_impedance():
    src = Transformer(power_kva=1000, uk_percent=5.5, loss_kw=10.8)
    pair = fault.source(src, Settings(contact_mohm=0))
    assert abs(pair.high.z1) == pytest.approx(8.8)
    assert pair.high.three_phase_ka(400) == pytest.approx(26.2, abs=0.1)


def test_known_fault_is_reproduced_at_the_input():
    pair = fault.source(Project.model_validate({"source": KNOWN, "boards": [{"id": "v", "name": "v"}]}).source, Settings(contact_mohm=0))
    for side in (pair.high, pair.low):
        assert side.three_phase_ka(400) == pytest.approx(6)
        assert side.single_phase_ka(400) == pytest.approx(3.5)


def test_three_hundred_lines_are_fast():
    boards = {"vru": [feed(f"b{i}", 10 + i) for i in range(15)]}
    for i in range(15):
        boards[f"b{i}"] = [load(f"Группа {j}", "light", 0.5, phase="ABC"[j % 3], length=10 + j * 3) for j in range(20)]
    big = project(boards)
    start = time.perf_counter()
    result = calculate(big)
    assert len(result.lines) == 315
    assert time.perf_counter() - start < 10
