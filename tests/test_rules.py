"""Правила, которые проверяет опытный инженер: ПЭСПЗ, лифты, светильники, соседние кабели, учёт, шинопровод."""

import pytest
from builders import feed, load, project
from pydantic import ValidationError

from eom_core.balance import balance_phases
from eom_core.calc import calculate
from eom_core.checks import Level, check
from eom_core.floors import FloorForm, generate
from eom_core.migrate import migrate
from eom_core.model import Project
from eom_docs import tables

FIRE = {"p": {"role": "fire"}}


def codes(p, level=None):
    return {i.code for i in check(calculate(p)) if level is None or i.level is level}


def only(p):
    return next(iter(calculate(p).lines.values()))


def spec(result):
    rows = next(t for t in tables.build(result) if t.id == "spec").rows
    return {r[1]: r[6] for r in rows if r[6] != ""}


def test_fire_panel_refuses_other_loads():
    lines = [load("ВД", "fire", 5), load("Касса", "other", 1)]
    assert "foreign" in codes(project({"vru": [feed("p", reserved=True)], "p": lines}, extra=FIRE), Level.ERROR)
    lines[1]["load"]["safety_system"] = True
    assert "foreign" not in codes(project({"vru": [feed("p", reserved=True)], "p": lines}, extra=FIRE))


def test_fire_panel_needs_two_inputs():
    p = project({"vru": [feed("p")], "p": [load("ВД", "fire", 5), load("ПД", "fire", 5)]}, extra=FIRE)
    assert [i.code for i in check(calculate(p)) if i.code == "backup"] == ["backup"]


def test_fire_panel_is_taken_before_the_section_breaker():
    """Панель подключена до аппарата секции: её нагрузки в токе секции нет, а переключатель вводов несёт весь дом."""
    lines = [load("Печь", "heat", 20, section=1), load("Печь", "heat", 10, section=2)]
    plain = calculate(project({"vru": lines}))
    with_fire = calculate(
        project({"vru": [*lines, feed("p", section=2, reserved=True)], "p": [load("Сигнализация", "other", 30, fire_safety=True)]}, extra=FIRE)
    )
    assert [i.demand.p_kw for i in with_fire.inputs] == [i.demand.p_kw for i in plain.inputs] == [20, 10]
    assert with_fire.boards["vru"].worst.p_kw == 60


def test_neighbours_in_the_tray_reduce_the_current():
    line = load("Печь", "heat", 20)
    alone, among = (only(project({"vru": [line]}, extra={"vru": {"grouped": n}})).choice for n in (1, 6))
    assert among.ampacity_a / alone.ampacity_a < 1 or among.cable.mm2 > alone.cable.mm2
    pipe = load("Печь", "heat", 20, route=[{"way": "pvc", "length_m": 20}])
    one, many = (only(project({"vru": [pipe]}, extra={"vru": {"grouped": n}})).choice for n in (1, 6))
    assert one.ampacity_a == many.ampacity_a


def test_unknown_neighbours_are_an_open_assumption():
    lines = [load(f"Печь {i}", "heat", 3) for i in range(5)]
    guessed, told = project({"vru": lines}), project({"vru": lines}, extra={"vru": {"grouped": 5}})
    texts = [i.detail for i in check(calculate(guessed)) if "соседние" in i.title]
    assert "принято 5" in texts[0]
    assert not [i for i in check(calculate(told)) if "соседние" in i.title]
    assert [x.choice.cable for x in calculate(guessed).lines.values()] == [x.choice.cable for x in calculate(told).lines.values()]


@pytest.mark.parametrize(("qty", "fire", "level"), [(1, False, None), (2, False, Level.WARNING), (5, False, Level.ERROR), (2, True, Level.ERROR)])
def test_lifts_on_one_line(qty, fire, level):
    found = [i.level for i in check(calculate(project({"vru": [load("Лифт", "lift", 7, qty, fire_safety=fire)]}))) if i.code == "lifts"]
    assert found == ([level] if level else [])


@pytest.mark.parametrize(
    ("qty", "kw", "phase", "many"), [(100, 0.012, "A", False), (101, 0.012, "A", True), (76, 0.036, "A", True), (200, 0.012, "ABC", False)]
)
def test_lamps_per_phase(qty, kw, phase, many):
    assert ("many_lamps" in codes(project({"vru": [load("Коридоры", "light", kw, qty, phase)]}))) is many


def test_smoke_fans_have_no_thermal_release():
    fan = load("ВД", "fire", 5.5)
    device = only(project({"vru": [fan]})).choice.device
    assert (device.series, device.curve, device.magnetic) == ("ВА47-60МА", "D", True)
    assert only(project({"vru": [load("ВД", "fire", 5.5, overload_known=True)]})).choice.device.series != "ВА47-60МА"
    assert "magnetic" in codes(project({"vru": [load("ВД", "fire", 45)]}))
    assert "ВА47-60МА" not in {x.choice.device.series for x in calculate(project({"vru": [load("Насос", "motor", 5)]})).lines.values()}


def test_plain_aluminium_is_questioned():
    assert "alloy" in codes(project({"vru": [load("Печь", "heat", 40, brand="АВВГнг(А)-LS")]}))
    assert "alloy" not in codes(project({"vru": [load("Печь", "heat", 40, brand="АсВВГнг(А)-LS")]}))


def test_metering():
    boards = {"vru": [load("Квартиры", "flats", qty=20), feed("shop"), feed("odn")], "shop": [load("Касса", "other", 1)], "odn": [load("Свет", "light", 1)]}
    p = project(boards, extra={"shop": {"tenant": True}})
    found = {i.level: i.detail for i in check(calculate(p)) if i.code == "meter"}
    assert set(found) == {Level.ERROR, Level.WARNING}
    assert "odn" in found[Level.WARNING]
    assert "shop" not in found[Level.WARNING]
    fixed = project(boards, extra={"shop": {"tenant": True, "meter": True}, "odn": {"meter": True}})
    assert "meter" not in codes(fixed)
    assert "ТТ" not in calculate(fixed).boards["odn"].meter


def test_fire_panel_meter_is_never_direct():
    p = project({"vru": [feed("p", reserved=True)], "p": [load("ВД", "fire", 2)]}, extra={"p": {"role": "fire", "meter": True}})
    assert calculate(p).boards["p"].meter.endswith("ТТ 50/5")


def test_fire_trip_is_one_for_the_whole_board():
    fan = {"off_in_fire": True}
    whole = project({"vru": [feed("v")], "v": [load("В1", "motor", 1, **fan), load("В2", "motor", 1, **fan)]})
    assert calculate(whole).tree.fire_trips == {"f_v"}
    mixed = project({"vru": [feed("v")], "v": [load("В1", "motor", 1, **fan), load("Обогрев", "heat", 1)]})
    r = calculate(mixed)
    assert r.tree.fire_trips == {r.tree.boards["v"].lines[0].id}
    assert sum(v for k, v in spec(r).items() if k.startswith("Расцепитель независимый")) == 1


def test_feeder_survives_the_start_of_the_largest_motor():
    p = project({"vru": [feed("n")], "n": [load("Насос", "motor", 11, start_ratio=8)]})
    choice = calculate(p).lines["f_n"].choice
    start = next(c for c in choice.conditions if c.key == "start")
    assert start.ok
    assert start.value == pytest.approx(calculate(p).lines["f_n"].current_a * 8, rel=0.01)


def test_office_minimum_sections():
    lines = [load("Свет", "light", 0.5, phase="A"), load("Розетки", "socket", 0.5, phase="B")]
    sizes = [x.choice.cable.mm2 for x in calculate(project({"vru": lines}, light_mm2=2.5, socket_mm2=4)).lines.values()]
    assert sizes == [2.5, 4]


def test_board_series_differ_from_the_main_board():
    p = project({"vru": [feed("b")], "b": [load("Печь", "heat", 5)]}, root_breakers=["ВА88-32", "ВА88-35"])
    r = calculate(p)
    assert r.lines["f_b"].choice.device.series == "ВА88-32"
    assert next(x for k, x in r.lines.items() if k != "f_b").choice.device.series == "ВА47-29"


# --- стояки ---------------------------------------------------------------------------------------------------------


def house(**form):
    return generate(project({"vru": [load("Свет", "light", 1, phase="A")]}), FloorForm(parent_id="vru", **form))


def riser(result):
    return next(x for x in result.lines.values() if x.line.board_id)


def test_single_core_riser():
    r = calculate(house(last_floor=7, riser_build="single", riser_brand="АсВВГнг(А)-LS"))
    cable = riser(r).choice.cable
    assert cable.size == f"5×(1×{cable.mm2:g})"
    name = f"Кабель силовой одножильный 1×{cable.mm2:g} мм², 0,66/1 кВ"
    assert spec(r)[name] == pytest.approx(45 * 5 * 1.1, abs=1)


def test_busbar_riser():
    r = calculate(house(last_floor=9, floors_per_riser=8, riser_build="busbar"))
    line = riser(r)
    assert (line.choice.cable.brand, line.choice.cable.size) == ("ШМА 5", "250 А")
    assert line.choice.device.rated_a <= 250
    assert not line.choice.failed
    assert {"busbar", "drop", "shutdown"} <= {c.key for c in line.choice.conditions}
    found = spec(r)
    assert next(v for k, v in found.items() if k.startswith("Коробка ответвительная")) == 8
    assert next(v for k, v in found.items() if k.startswith("Шинопровод")) == 57  # 51 м с запасом 10 %
    assert not [k for k in found if k.startswith("Сжим")]
    assert "assumption" in codes(house(riser_build="busbar"))


def test_busbar_drop_by_hand():
    """52,8 кВт, cos 0,98, приведённая длина 37,5 м: ΔU = (P·r + Q·x)·L / U²."""
    r = calculate(house(last_floor=7, riser_build="busbar"))
    item = riser(r)
    expected = (item.p_kw * 0.205 + item.q_kvar * 0.095) * 37.5 / 380**2 * 100
    assert item.choice.drop == pytest.approx(expected, rel=1e-6)


def test_weak_busbar_is_refused():
    strong = {"kind": "known", "ik3_ka": 20, "ik1_ka": 18, "origin": "тест"}
    p = house(riser_build="busbar")
    p = Project.model_validate({**p.model_dump(mode="json"), "source": strong})
    assert riser(calculate(p)).choice.cable.size == "400 А"  # 250 А держит 15 кА


def test_single_core_and_busbar_only_feed_boards():
    with pytest.raises(ValidationError, match="к щитам"):
        project({"vru": [load("Печь", "heat", 5, build="busbar")]})


# --- квартирный щит -------------------------------------------------------------------------------------------------


def test_flat_panel_is_typical_and_counted_for_every_flat():
    r = calculate(house(last_floor=7, panel="full"))
    panel = r.tree.panels[0]
    assert r.tree.copies(panel) == 24
    names = [x.name for x in panel.lines]
    assert "Электроплита" in names
    cooker = r.lines[panel.lines[names.index("Электроплита")].id].choice
    assert cooker.cable.size == "3×6"
    assert not [x for x in panel.lines if r.lines[x.id].choice.failed]
    assert not [x for x in panel.lines if r.lines[x.id].choice.device.arc]  # один УЗДП уже стоит в этажном щите
    found = spec(r)
    assert next(v for k, v in found.items() if k.startswith("Щит квартирный")) == 24
    assert found["Автоматический выключатель дифференциального тока 2P C16, 30 мА, тип А, 4,5 кА"] == 72
    assert r.boards["vru"].worst.p_kw == pytest.approx(calculate(house(last_floor=7)).boards["vru"].worst.p_kw)


def test_flat_panel_continues_the_drop_of_the_farthest_flat():
    r = calculate(house(last_floor=13, panel="full"))
    panel = r.boards[r.tree.panels[0].id]
    assert panel.drop == max(x.drop_total for x in r.lines.values() if x.line.panel_id)


def test_flat_panel_is_not_fed_by_a_line():
    with pytest.raises(ValidationError, match="типовой"):
        project({"vru": [feed("k")], "k": [load("Свет", "light", 1)]}, extra={"k": {"role": "flat"}})
    with pytest.raises(ValidationError, match="которого нет"):
        project({"vru": [load("Квартира", "flats", panel_id="k")]})


def test_second_form_reuses_the_panel():
    first = house(last_floor=7, panel="full")
    second = generate(first, FloorForm(parent_id="vru", last_floor=9, panel="full", replace_flats=True))
    assert len([b for b in second.boards if b.role == "flat"]) == 1


def test_levels_are_put_in_order():
    base = project({"vru": []}, info={"levels": ["Подвал", "1 этаж", "Технический этаж"]})
    made = generate(base, FloorForm(parent_id="vru", last_floor=13))
    assert made.info.levels == ["Подвал", "1 этаж", "2–7 этаж", "8–13 этаж", "Технический этаж"]


# --- прежние проекты ------------------------------------------------------------------------------------------------


def test_second_version_is_migrated():
    old = {
        "schema_version": 2,
        "source": {"kind": "known", "ik3_ka": 6, "ik1_ka": 3.5, "origin": "ТУ"},
        "boards": [
            {"id": "v", "name": "ВРУ", "lines": [{"id": "f", "name": "Питание", "board_id": "p", "reserved": True, "grouped": 1, "route": [{"length_m": 5}]}]},
            {
                "id": "p",
                "name": "ПЭСПЗ",
                "lines": [{"id": "a", "name": "ВД", "grouped": 3, "route": [{"length_m": 5}], "load": {"kind": "fire", "unit_kw": 4}}],
            },
        ],
    }
    made = Project.model_validate(migrate(old))
    assert [b.role for b in made.boards] == ["board", "fire"]
    assert [made.boards[0].lines[0].grouped, made.boards[1].lines[0].grouped] == [None, 3]
    assert migrate(made.model_dump(mode="json"))["schema_version"] == 6


def test_balance_keeps_every_board_inside_the_limit():
    """Перекос верхнего щита не должен исправляться за счёт нижнего."""
    lights = [load(f"Свет {i}", "light", kw, phase="A") for i, kw in enumerate((0.5, 0.5, 0.3, 0.24))]
    p = project({"vru": [feed("b"), load("Кондиционер", "motor", 2.5, phase="A"), load("Розетки", "socket", 2, phase="A")], "b": lights})
    result = calculate(balance_phases(p, "vru"))
    assert next(iter(result.boards["b"].demands.values())).skew_percent < 30
    assert {x.phase for x in p.boards[1].lines} == {"A"}  # прежний проект не тронут


def test_balance_of_one_board_leaves_others():
    p = project({"vru": [feed("b"), load("Печь", "heat", 2, phase="A")], "b": [load(f"Свет {i}", "light", 1, phase="B") for i in range(3)]})
    made = balance_phases(p, "b")
    assert made.boards[0].lines[1].phase == "A"
    assert sorted(x.phase for x in made.boards[1].lines) == ["A", "B", "C"]
