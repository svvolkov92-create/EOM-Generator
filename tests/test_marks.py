"""Элементы, вставленные вручную, и уравнивание потенциалов."""

from datetime import date

import ezdxf
import pytest
from builders import feed, load, project
from pydantic import ValidationError

from eom_core import bonding
from eom_core.calc import calculate
from eom_core.migrate import migrate
from eom_core.model import Project
from eom_core.tables import table
from eom_docs import album, dxf, svg, tables
from eom_docs.symbols import SYMBOLS
from eom_engine.core import Engine


def example(**patch):
    return {**Engine().example(), **patch}


def mark(**fields):
    return {"id": "m1", "sheet": "vru-0-0", "kind": "symbol", "symbol": "CT", "x": 100, "y": 100, **fields}


def hit(data, sheet="vru-0-0"):
    drawn = {s.id: s for s in album.drawn(calculate(Project.model_validate(data)))}
    return next((h for h in drawn[sheet].hits if h.kind == "mark"), None) if sheet in drawn else None


def test_every_symbol_of_the_palette_can_be_drawn_and_written(tmp_path):
    titles = table("symbols")["titles"]
    assert set(titles) == set(SYMBOLS)
    marks = [mark(id=f"m{i}", symbol=s, x=30 + 15 * i, turn=90 * (i % 4)) for i, s in enumerate(titles)]
    marks += [mark(id="t", kind="text", text="<b>&\"'", turn=90), mark(id="b", kind="box", x2=140, y2=150, dashed=True), mark(id="n", kind="line", x2=1, y2=1)]
    sheets = album.build(calculate(Project.model_validate(example(marks=marks))), date(2026, 1, 1), draft=False)
    sheet = next(s for s in sheets if s.id == "vru-0-0")
    assert len([h for h in sheet.hits if h.kind == "mark"]) == len(marks)
    assert "&lt;b&gt;&amp;" in svg.render(sheet)
    dxf.write(sheets, tmp_path / "a.dxf")
    assert not ezdxf.readfile(tmp_path / "a.dxf").audit().errors
    assert all(x["svg"].startswith("<svg") for x in Engine().catalog()["symbols"])


def test_mark_follows_its_line():
    data = example()
    root = data["boards"][0]
    data["marks"] = [mark(line_id=root["lines"][-1]["id"], x=5, y=-30)]
    before = hit(data)
    root["lines"].insert(0, {**root["lines"][0], "id": "fresh", "board_id": None, "load": {"kind": "light", "unit_kw": 1}})
    after = hit(data)
    assert before.x != after.x
    assert before.y == after.y


def test_mark_follows_its_line_to_another_board():
    boards = {"root": [feed("a"), load("Свет", "light", 1, phase="A")], "a": [load("Свет", "light", 1, phase="A")]}
    data = project(boards).model_dump(mode="json")
    line = data["boards"][0]["lines"][1]
    data["marks"] = [mark(sheet="root-0-0", line_id=line["id"], x=5, y=-30)]
    assert hit(data, "root-0-0")
    data["boards"][1]["lines"].append(data["boards"][0]["lines"].pop())
    assert hit(data, "root-0-0") is None
    assert hit(data, "a-0-0")


def test_lost_and_outside_marks_are_reported():
    data = example(marks=[mark(line_id="gone"), mark(id="m2", sheet="нет".encode().hex()), mark(id="m3", x=1100)])
    answer = Engine().calculate(data)
    assert sorted(answer["stray"]) == ["m1", "m2", "m3"]
    titles = [i["title"] for i in answer["issues"]]
    assert "Вставленные элементы потеряли место" in titles
    assert "Вставленные элементы за краем листа" in titles


def test_mark_goes_to_the_specification_once():
    data = example(marks=[mark(spec="Трансформатор тока 50/5", spec_mark="ТТИ"), mark(id="m2")])
    spec = next(t for t in tables.build(calculate(Project.model_validate(data))) if t.id == "spec")
    assert [r[6] for r in spec.rows if r[1] == "Трансформатор тока 50/5"] == [1]


@pytest.mark.parametrize("bad", [{"symbol": "НЕТ"}, {"kind": "text"}, {"x": 5000}, {"turn": 45}, {"sheet": "../x"}, {"x": float("nan")}])
def test_bad_mark_is_refused(bad):
    with pytest.raises(ValidationError):
        Project.model_validate(example(marks=[mark(**bad)]))
    with pytest.raises(ValidationError):
        Project.model_validate(example(marks=[mark(), mark()]))


@pytest.mark.parametrize(("supply", "wanted"), [(4, 6), (10, 6), (16, 10), (25, 16), (35, 25), (240, 25)])
def test_main_bonding_is_half_of_the_largest_pe_within_limits(supply, wanted):
    data = example(supply_pe_mm2=supply)
    found = bonding.calculate(calculate(Project.model_validate(data)))
    assert (found.pe_mm2, found.main_mm2, found.assumed) == (supply, wanted, False)


def test_bonding_sheets_appear_only_when_asked():
    ids = [s["id"] for s in Engine().calculate(example())["sheets"]]
    assert {"bonds-main", "bonds-local"} <= set(ids)
    answer = Engine().calculate(example(bonds=[]))
    assert not [s for s in answer["sheets"] if s["id"].startswith("bonds")]


def test_own_conductor_wins_but_the_calculated_one_is_shown():
    data = example(bonds=[{"name": "Труба", "conductor": "ПуГВ 1×16", "length_m": 5}])
    answer = Engine().calculate(data)
    assert "1×25" in answer["bonds"]["conductors"][0]
    spec = next(t for t in answer["tables"] if t["id"] == "spec")
    assert any("ПуГВ 1×16" in str(r) for r in spec["rows"])


def test_third_version_opens():
    data = example()
    for name in ("catalog", "marks", "bonds", "supply_pe_mm2"):
        del data[name]
    data["schema_version"] = 3
    assert Project.model_validate(migrate(data)).bonds == []
