"""Этажные щиты: анкета, стояк, чередование фаз, количества."""

from collections import Counter

import pytest
from builders import feed, load, project
from pydantic import ValidationError

from eom_core.calc import calculate
from eom_core.checks import Level, check
from eom_core.floors import FloorForm, flat_number, generate
from eom_core.model import Phase, Way
from eom_core.tree import Tree
from eom_docs import floor_sheet, tables
from eom_docs.sheet import Circle, Segment


def house(**form):
    base = project({"vru": [load("Свет", "light", 1, phase="A")]})
    return generate(base, FloorForm(parent_id="vru", **form))


def test_form_makes_risers_boards_and_flats():
    made = house(first_floor=2, last_floor=23, boards_per_floor=2, flats_per_board=4, floors_per_riser=6)
    floor_boards = [b for b in made.boards if b.floors]
    assert [len(b.floors) for b in floor_boards] == [6, 6, 6, 4] * 2
    assert floor_boards[0].floors[0].name == "ЩЭ2.1"
    assert floor_boards[-1].floors[-1].name == "ЩЭ23.2"
    numbers = [flat_number(b, i, j) for b in floor_boards for i in range(len(b.floors)) for j in range(4)]
    assert sorted(numbers) == list(range(1, 22 * 8 + 1))


def test_riser_load_matches_the_reference_project():
    """24 квартиры на стояке: 52,8 кВт и 81,9 А, как в выпущенном комплекте."""
    made = house(first_floor=2, last_floor=7, flats_per_board=4, floors_per_riser=6)
    riser = next(x for x in calculate(made).lines.values() if x.line.board_id)
    assert riser.p_kw == pytest.approx(52.8, rel=0.005)
    assert riser.current_a == pytest.approx(81.9, rel=0.005)


def test_flat_feeder_like_the_reference_project():
    made = house(first_floor=2, last_floor=3, flat_line_m=8)
    choice = next(x for x in calculate(made).lines.values() if x.line.load and x.line.load.kind == "flats").choice
    assert (choice.device.poles, choice.device.rated_a, choice.device.arc, choice.cable.size) == (2, 50, True, "3×10")


def test_phases_alternate_from_floor_to_floor():
    made = house(first_floor=2, last_floor=4, flats_per_board=4)
    tree = Tree(made)
    board = next(b for b in made.boards if b.floors)
    phases = [tree.floor_phase(board, line, i) for i in range(3) for line in board.lines]
    assert Counter(phases) == {Phase.A: 4, Phase.B: 4, Phase.C: 4}


def test_drop_uses_mean_distance_and_faults_use_both_ends():
    made = house(first_floor=2, last_floor=7, base_m=70, floor_height_m=3)
    result = calculate(made)
    line = next(x for x in result.lines.values() if x.line.board_id)
    duty = result.duties[line.line.id]
    assert (line.line.length_m, duty.near_m, duty.moment_m) == (85, 70, 77.5)


def test_quantities_count_every_floor():
    result = calculate(house(first_floor=2, last_floor=7, flats_per_board=4, flat_line_m=10))
    built = {t.id: t for t in tables.build(result)}
    spec = {(r[1], r[2]): r[6] for r in built["spec"].rows}
    assert next(v for k, v in spec.items() if k[0].startswith("Щит этажный")) == 6
    assert next(v for k, v in spec.items() if k[0].startswith("Счётчик однофазный")) == 24
    assert next(v for k, v in spec.items() if k[0].startswith("Труба гофр. ПВХ Ø32")) == 264
    assert next(v for k, v in spec.items() if k[0].startswith("Крепление трубы")) == 24 * 10 / 0.3
    rows = [r for r in built["journal"].rows if r[1].startswith("ЩЭ")]
    assert [r[2] for r in rows][:2] == ["ЩК квартир 1–4", "ЩК квартир 5–8"]
    assert [(r[7], r[8], r[9]) for r in rows] == [(4, 10, 44)] * 6


def test_old_flat_lines_can_be_replaced():
    base = project({"vru": [load("Стояк", "flats", qty=16)]})
    first = generate(base, FloorForm(parent_id="vru", last_floor=5, replace_flats=True))
    again = generate(first, FloorForm(parent_id="vru", last_floor=7, replace_flats=True))
    assert len([b for b in again.boards if b.floors]) == 1
    assert sum(len(b.floors) for b in again.boards) == 6


def test_short_riser_is_an_error():
    made = house(first_floor=2, last_floor=9, floors_per_riser=8)
    riser = next(x for x in made.boards[0].lines if x.board_id)
    riser.route[0].length_m = 5
    assert "riser" in {i.code for i in check(calculate(made)) if i.level is Level.ERROR}


@pytest.mark.parametrize("form", [{"first_floor": 5, "last_floor": 2}, {"boards_per_floor": 2, "mask": "ЩЭ{этаж}"}, {"mask": "ЩЭ"}, {"flats_per_board": 0}])
def test_wrong_answers_are_refused(form):
    with pytest.raises(ValidationError):
        FloorForm(parent_id="vru", **form)


def test_only_flats_live_in_a_floor_board():
    data = house().model_dump(mode="json")
    board = next(b for b in data["boards"] if b["floors"])
    board["lines"].append(load("Свет", "light", 1, phase="A"))
    with pytest.raises(ValidationError, match="этажном щите"):
        type(house()).model_validate(data)


def test_floor_board_moves_with_its_floors():
    made = house(first_floor=2, last_floor=3)
    data = made.model_dump(mode="json")
    data["boards"].append({"id": "p", "name": "ПР1", "lines": [data["boards"][0]["lines"].pop(0)]})
    data["boards"][0]["lines"].append(feed("p"))
    result = calculate(type(made).model_validate(data))
    assert result.boards["p"].worst.p_kw == pytest.approx(result.boards["floor1"].worst.p_kw)


def test_flat_way_is_kept():
    made = house(flat_way=Way.HOSE, flat_diameter_mm=26)
    board = next(b for b in made.boards if b.floors)
    assert board.lines[0].route[0].title == "металлорукав Ø26"


@pytest.mark.parametrize("flats", range(1, 13))
@pytest.mark.parametrize("first", ["A", "C", "ABC"])
def test_sheet_never_joins_two_phases(flats, first):
    """Линия однофазной квартиры касается одной фазы, трёхфазной — всех трёх."""
    made = house(first_floor=2, last_floor=3, flats_per_board=flats)
    board = next(b for b in made.boards if b.floors)
    board.lines[0].phase = Phase(first)
    result = calculate(made)
    sheet = floor_sheet.draw(result, result.boards[board.id])[0]
    wires = {round(floor_sheet._wire_x(name), 2) for name in ("L1", "L2", "L3")}
    dots: dict[float, set[float]] = {}
    for item in sheet.items:
        if isinstance(item, Circle) and round(item.x, 2) in wires:
            dots.setdefault(round(item.y, 2), set()).add(round(item.x, 2))
    counts = sorted(len(x) for x in dots.values())
    assert counts == sorted([1] * (flats - 1) + [3 if first == "ABC" else 1])
    for y, points in dots.items():
        spans = [
            s
            for s in sheet.items
            if isinstance(s, Segment) and s.y1 == s.y2 == pytest.approx(y) and min(s.x1, s.x2) <= min(points) and max(s.x1, s.x2) >= max(points)
        ]
        assert len(spans) == 1  # одна линия, и она проходит через каждую свою точку
