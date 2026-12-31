"""Селективность, токи утечки, невозгорание и карта селективности."""

import pytest
from builders import feed, load, project

from eom_core import guard
from eom_core.calc import calculate
from eom_core.checks import check
from eom_core.guard import Verdict
from eom_core.selection import Device
from eom_docs import curves, tables
from eom_docs.sheet import Segment


def device(rated, curve="C", moulded=False):
    return Device("ВА88-35" if moulded else "ВА47-29", rated, "" if moulded else curve, 3, 6, moulded)


def codes(result):
    return [i.code for i in check(result)]


def by_name(result, name):
    return next(x for x in result.lines.values() if x.line.name == name)


@pytest.mark.parametrize(
    ("upper", "lower", "fault_a", "verdict"),
    [
        (device(20), device(16), 900, Verdict.NONE),  # 100 А против 160 А
        (device(32), device(16), 900, Verdict.PARTIAL),  # 160 А: зоны только касаются
        (device(32), device(16), 150, Verdict.FULL),  # такого тока верхнему мало
        (device(160, moulded=True), device(50), 1200, Verdict.FULL),
        (device(160, moulded=True), device(50), 6000, Verdict.PARTIAL),
    ],
)
def test_current_selectivity(upper, lower, fault_a, verdict):
    assert guard.compare(upper, lower, fault_a) is verdict


def house(**settings):
    return project(
        {
            "vru": [feed("odn", 25)],
            "odn": [load("Розетки", "socket", 0.2, 4, phase="A", length=40), load("Свет", "light", 0.5, phase="B", length=30)],
        },
        **settings,
    )


def test_sockets_can_switch_off_the_whole_board():
    """Случай из примера: C16 под C20. По номиналу порядок есть, а при КЗ отключатся оба."""
    result = calculate(house())
    own = result.guards[by_name(result, "Розетки").line.id]
    assert (own.upper.rated_a, own.verdict) == (20, Verdict.NONE)
    issue = next(i for i in check(result) if i.code == "together")
    assert issue.board_id == "vru"
    assert "QF1 (3P C20)" in issue.detail
    assert "C16" in issue.detail


def test_feeder_is_picked_with_selectivity_on_request():
    result = calculate(house(selective=True))
    own = result.guards[by_name(result, "Розетки").line.id]
    assert own.upper.trip_low_a >= 160
    assert own.verdict is not Verdict.NONE
    assert "together" not in codes(result)
    feeder = by_name(result, "Питание odn").choice
    assert feeder.ampacity_a >= feeder.device.rated_a  # кабель вырос вместе с автоматом
    assert not feeder.failed


def test_leakage_by_sp256():
    result = calculate(house())
    item = by_name(result, "Розетки")
    leak = next(c for c in result.guards[item.line.id].conditions if c.key == "leakage")
    assert leak.value == pytest.approx(0.4 * item.current_a + 0.01 * 40)
    assert leak.limit == pytest.approx(10)
    assert not [c for c in result.guards[by_name(result, "Свет").line.id].conditions if c.key == "leakage"]  # УЗО нет


def test_long_socket_line_leaks_too_much():
    lines = [load("Розетки", "socket", 0.5, phase="A", length=950, cable_mm2=35, override_reason="проба")]
    assert "leakage" in codes(calculate(project({"vru": lines})))


def test_core_temperature_by_circular():
    """Формула Ц-02-98(Э) для меди при 115² А²·с/мм⁴ даёт те же 160 °C, что и ГОСТ Р 50571.4.43."""
    result = calculate(house())
    item = by_name(result, "Розетки")
    heat = (115 * item.choice.cable.mm2) ** 2 / 1000
    assert guard._temperature(item, heat, 70, "").value == pytest.approx(160, abs=3)


def test_backup_protection_may_be_too_slow():
    """За 20 м тонкого кабеля ток мал: автомат C100 его сразу не отключит."""
    lines = [feed("odn", 5, device_a=100, override_reason="проба"), load("Насос", "motor", 45)]
    boards = {"vru": lines, "odn": [load("Свет", "light", 0.5, phase="B", length=30)]}
    assert "burn" in codes(calculate(project(boards)))
    assert "burn" not in codes(calculate(project(boards, burn_by="own")))


def test_emergency_lighting_needs_selectivity():
    lamps = [load(f"Эвакуационное {x}", "emergency", 0.02, 8, phase=x, length=30, device_a=16, override_reason="проба") for x in "AB"]
    result = calculate(project({"vru": [feed("em", 20, reserved=True)], "em": lamps}, extra={"em": {"role": "fire"}}))
    lower = result.guards[lamps[0]["id"]]
    expected = lower.verdict is Verdict.NONE
    assert any(i.norm.endswith("10.11") for i in check(result)) is expected


@pytest.mark.parametrize(
    "item", [device(16, "B"), device(63), device(40, "D"), device(16, moulded=True), device(160, moulded=True), device(1600, moulded=True)]
)
def test_curve_is_monotonous(item):
    for points in curves.bounds(item):
        amps, seconds = zip(*points, strict=True)
        assert list(amps) == sorted(amps)
        assert list(seconds) == sorted(seconds, reverse=True)
    lower, upper = curves.bounds(item)
    assert lower[-1][0] == item.trip_low_a
    assert upper[-1][0] == item.trip_high_a


def test_map_stays_inside_the_sheet_and_goes_up_to_the_input():
    from eom_core.model import Project
    from eom_engine.core import Engine

    result = calculate(Project.model_validate(Engine().example()))
    for item in result.lines.values():
        sheet = curves.draw(result, item)
        for part in sheet.items:
            if isinstance(part, Segment):
                assert 20 <= min(part.x1, part.x2) <= max(part.x1, part.x2) <= 205
                assert 60 <= min(part.y1, part.y2) <= max(part.y1, part.y2) <= 292
    steps = curves.chain(result, by_name(result, "Контроллер и датчики"))
    assert [s.device.label.split()[-1] for s in steps] == ["C10", "C16", "C20", "160"]
    names = [s.title for s in curves.all_sheets(result)]
    assert len(names) == len(set(names))


def test_table_has_a_row_for_every_pair():
    result = calculate(house())
    rows = next(t for t in tables.build(result) if t.id == "selectivity").rows
    assert [r[-1] for r in rows if r[0].endswith("QF1")] == ["нет", "частичная"]
