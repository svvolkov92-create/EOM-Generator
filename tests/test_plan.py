"""Длины линий с плана DXF."""

import ezdxf
import pytest

from eom_core.model import Project
from eom_engine import plan
from eom_engine.core import Engine


def example():
    return Engine().example()


def layer(data, board, number):
    return plan.layer(next(b for b in Project.model_validate(data).boards if b.name == board), number)


def drawing(path, unit, *shapes):
    doc = ezdxf.new("R2013")
    doc.units = unit
    for name, draw in shapes:
        draw(doc.modelspace(), {"layer": name})
    doc.saveas(path)
    return str(path)


def test_pieces_of_one_layer_are_summed_and_units_are_read_from_the_file(tmp_path):
    data = example()
    name = layer(data, "ЩО", 1)
    path = drawing(
        tmp_path / "a.dxf",
        ezdxf.units.MM,
        (name.upper(), lambda m, a: m.add_lwpolyline([(0, 0), (3000, 0), (3000, 4000)], dxfattribs=a)),
        (name, lambda m, a: m.add_line((0, 0), (0, 5000), dxfattribs=a)),
        (name, lambda m, a: m.add_text("не длина", dxfattribs=a)),
        ("СТЕНЫ", lambda m, a: m.add_line((0, 0), (0, 99000), dxfattribs=a)),
        ("ЭОМ ЩНЕТ-1", lambda m, a: m.add_line((0, 0), (0, 1000), dxfattribs=a)),
    )
    found = Engine().plan_read(data, path, extra_m=2.5)
    assert [(r["layer"].upper(), r["now"], r["problem"]) for r in found["rows"]] == [(name.upper(), 14.5, "")]
    assert found["unknown"] == ["ЭОМ ЩНЕТ-1"]
    assert found["unit"] == "mm"
    assert len(found["missing"]) == sum(len(b["lines"]) for b in data["boards"]) - 1


@pytest.mark.parametrize(
    ("draw", "metres"),
    [
        (lambda m, a: m.add_arc((0, 0), 10, 350, 80, dxfattribs=a), 15.7),
        (lambda m, a: m.add_polyline2d([(0, 0), (10, 0), (10, 10)], close=True, dxfattribs=a), 34.1),
        (lambda m, a: m.add_lwpolyline([(0, 0, 1), (10, 0, 0)], format="xyb", dxfattribs=a), 15.7),
        (lambda m, a: m.add_polyline3d([(0, 0, 0), (0, 0, 3), (4, 0, 3)], dxfattribs=a), 7.0),
        (lambda m, a: m.add_spline([(0, 0), (5, 0), (10, 0)], dxfattribs=a), 10.0),
    ],
)
def test_every_kind_of_curve_is_measured(tmp_path, draw, metres):
    data = example()
    path = drawing(tmp_path / "a.dxf", ezdxf.units.M, (layer(data, "ЩО", 1), draw))
    assert Engine().plan_read(data, path)["rows"][0]["now"] == pytest.approx(metres, abs=0.06)


def test_template_layers_cover_all_lines_and_come_back(tmp_path):
    engine = Engine()
    data = example()
    path = engine.plan_template(data, str(tmp_path))["path"]
    doc = ezdxf.readfile(path)
    assert not doc.audit().errors
    names = {x.dxf.name for x in doc.layers}
    assert {plan.layer(b, i) for b in Project.model_validate(data).boards for i in range(1, len(b.lines) + 1)} <= names
    answer = engine.handle({"id": 1, "cmd": "plan_read", "args": {"project": data, "path": path}})
    assert "нет линий на слоях" in answer["error"]


def test_several_routes_and_wrong_units_are_not_loaded_silently(tmp_path):
    data = example()
    board = next(b for b in data["boards"] if b["name"] == "ЩО")
    board["lines"][0]["route"] = [{"way": "tray", "length_m": 5}, {"way": "pvc", "length_m": 5}]
    path = drawing(
        tmp_path / "a.dxf",
        ezdxf.units.MM,
        (layer(data, "ЩО", 1), lambda m, a: m.add_line((0, 0), (9000, 0), dxfattribs=a)),
        (layer(data, "ЩО", 2), lambda m, a: m.add_line((0, 0), (9000, 0), dxfattribs=a)),
    )
    rows = Engine().plan_read(data, path, unit="m")["rows"]
    assert all(r["problem"] for r in rows)


@pytest.mark.parametrize("content", [b"", b"not a dxf", b"0\nSECTION\n2\nENTITIES\n0\nLINE\n", bytes(range(256)) * 40])
def test_broken_file_is_refused(tmp_path, content):
    path = tmp_path / "a.dxf"
    path.write_bytes(content)
    answer = Engine().handle({"id": 1, "cmd": "plan_read", "args": {"project": example(), "path": str(path)}})
    assert answer["kind"] == "refusal", answer
    assert not Engine().handle({"id": 1, "cmd": "plan_read", "args": {"project": example(), "path": "/etc/passwd"}})["ok"]
