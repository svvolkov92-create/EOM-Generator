"""Марки, способы прокладки, заданные нагрузки и варианты для выбора на схеме."""

import pytest
from builders import feed, load, project
from pydantic import ValidationError

from eom_core.calc import calculate
from eom_core.checks import Level, check
from eom_core.migrate import migrate
from eom_core.model import Project
from eom_core.selection import offers
from eom_docs.tables import route_text

LS, AL, HF, FR = "ВВГнг(А)-LS", "АВВГнг(А)-LS", "ППГнг(А)-HF", "ВВГнг(А)-FRLS"


def cables(**lists):
    return {"feeder": [LS], "final": [LS], "fire": [FR], **lists}


def brand_of(kw, **lists):
    p = project({"vru": [feed("b", 40)], "b": [load("Печь", "heat", kw)]}, cables=cables(**lists))
    return calculate(p).lines["f_b"].choice.cable.brand


def test_only_chosen_brands_are_considered():
    p = project({"vru": [feed("b")], "b": [load("Свет", "light", 1, phase="A")]}, cables=cables(feeder=[HF], final=[HF]))
    assert {x.choice.cable.brand for x in calculate(p).lines.values()} == {HF}


def test_aluminium_is_taken_only_for_large_feeders():
    assert brand_of(5, feeder=[LS, AL]) == LS
    assert brand_of(60, feeder=[LS, AL]) == AL
    assert brand_of(60, feeder=[LS]) == LS


def test_fire_lines_accept_only_fire_resistant_brands():
    with pytest.raises(ValidationError, match="огнестойкие"):
        project({"vru": []}, cables=cables(fire=[LS]))
    p = project({"vru": [feed("p", reserved=True)], "p": [load("ВД", "fire", 5, brand=LS)]})
    assert "fire" in {i.code for i in check(calculate(p)) if i.level is Level.ERROR}


def test_only_chosen_breakers_are_used():
    p = project({"vru": [load("Насос", "motor", 4), load("Свет", "light", 1, phase="A")]}, breakers=["ВА47-100"], root_breakers=["ВА47-100"])
    assert {x.choice.device.series for x in calculate(p).lines.values()} == {"ВА47-100"}


@pytest.mark.parametrize("field", [{"brand": "Кабель"}, {"route": []}, {"route": [{"way": "воздух"}]}, {"fixed": {"p_kw": 5}}])
def test_unknown_choices_are_rejected(field):
    with pytest.raises(ValidationError):
        project({"vru": [{**load("Свет", "light", 1), **field}]})


def test_worst_part_of_the_route_limits_the_cable():
    tray = {"way": "tray", "length_m": 90}
    pipe = {"way": "pvc", "length_m": 10, "diameter_mm": 25}
    line = load("Печь", "heat", 6, route=[tray, pipe])
    result = calculate(project({"vru": [line, load("Печь 2", "heat", 6, route=[{**tray, "length_m": 100}])]}))
    mixed, simple = result.lines.values()
    assert mixed.line.length_m == simple.line.length_m == 100
    assert mixed.choice.ampacity_a / mixed.choice.cable.mm2 < simple.choice.ampacity_a / simple.choice.cable.mm2
    assert route_text(mixed.line) == "лоток — 90 м; труба гофр. ПВХ Ø25 — 10 м"


def test_fixed_load_replaces_the_calculated_one_up_the_tree():
    fixed = {"p_kw": 77.44, "cos": 0.85, "reason": "задание на зарядные станции"}
    p = project({"vru": [feed("b", fixed=fixed), load("Печь", "heat", 10)], "b": [load("Станция", "other", 11, 11)]})
    result = calculate(p)
    assert result.lines["f_b"].p_kw == pytest.approx(77.44)
    assert result.lines["f_b"].current_a == pytest.approx(138.4, abs=0.1)
    assert result.boards["vru"].worst.p_kw == pytest.approx(87.44)
    assert "fixed" in {i.code for i in check(result)}


def test_offers_explain_refusals():
    p = project({"vru": [load("Кондиционер", "motor", 2.6, phase="A", length=40)]})
    result = calculate(p)
    ((key, item),) = result.lines.items()
    devices, options = offers(result.duties[key], p, item.choice)
    assert [o.device.rated_a for o in devices if o.current] == [item.choice.device.rated_a]
    assert [o.cable for o in options if o.current] == [item.choice.cable]
    assert any("Расчётный ток не больше номинала" in o.problems for o in devices)
    smaller = [o for o in options if o.cable.mm2 < item.choice.cable.mm2]
    assert smaller
    assert all(o.problems for o in smaller)


def test_offered_cable_is_accepted_when_chosen():
    p = project({"vru": [load("Насос", "motor", 4, length=30)]})
    result = calculate(p)
    ((key, item),) = result.lines.items()
    offer = next(o for o in offers(result.duties[key], p, item.choice)[1] if not o.problems and not o.current)
    line = p.boards[0].lines[0].model_copy(update={"cable_mm2": offer.cable.mm2, "brand": offer.cable.brand, "override_reason": "выбор"})
    p.boards[0].lines[0] = line
    assert calculate(p).lines[key].choice.cable == offer.cable


def test_projects_of_the_first_version_open():
    old = {
        "schema_version": 1,
        "source": {"kind": "known", "ik3_ka": 6, "ik1_ka": 3.5, "origin": "ТУ"},
        "boards": [
            {
                "id": "v",
                "name": "ВРУ",
                "lines": [{"id": "a", "name": "Стояк", "length_m": 45, "laying": "B2", "metal": "al", "load": {"kind": "flats", "qty": 16}}],
            }
        ],
    }
    line = Project.model_validate(migrate(old)).boards[0].lines[0]
    assert (line.length_m, line.route[0].way, line.brand) == (45, "pvc", AL)
    assert old["schema_version"] == 1
    assert migrate("мусор") == "мусор"
