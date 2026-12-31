"""Сравнение версий проекта."""

import json

from openpyxl import load_workbook

from eom_core.model import Project
from eom_engine import compare
from eom_engine.core import Engine


def example():
    return Engine().example()


def changes(edit):
    old, new = example(), example()
    edit(new)
    return compare.compare(Project.model_validate(old), Project.model_validate(new))


def board(data, name):
    return next(b for b in data["boards"] if b["name"] == name)


def test_same_project_has_no_changes():
    found = changes(lambda p: None)
    assert (found.rows, found.sheets) == ([], [])


def test_changed_length_is_told_with_its_consequences():
    def edit(p):
        board(p, "ЩО")["lines"][0]["route"][0]["length_m"] = 77

    found = changes(edit)
    line = [r for r in found.rows if r.place.startswith("ЩО, QF1.")]
    assert [(r.what, r.now) for r in line if r.what == "Длина, м"] == [("Длина, м", "77")]
    titles = [s["title"] for s in found.sheets]
    assert any("ЩО" in t for t in titles)
    assert not any("ЩС-ИТП" in t for t in titles)


def test_added_and_removed_lines_and_settings():
    def edit(p):
        lines = board(p, "ЩО")["lines"]
        extra = json.loads(json.dumps(lines[0]))
        extra.update(id="fresh", name="Новая группа")
        lines[0] = extra
        p["settings"]["u_line"] = 400
        p["settings"]["burn_by"] = "own"
        p["bonds"].pop()
        p["supply_pe_mm2"] = 95

    rows = changes(edit).rows
    kinds = {(r.kind, r.place.split(",")[0]) for r in rows}
    assert {("добавлено", "ЩО"), ("удалено", "ЩО"), ("удалено", "Уравнивание потенциалов")} <= kinds
    said = {(r.what, r.was, r.now) for r in rows}
    assert ("Линейное напряжение", "380", "400") in said
    assert ("Проверка на невозгорание", "по питающему автомату", "по своему автомату") in said
    assert ("PE вводного кабеля, мм²", "—", "95") in said


def test_every_setting_has_a_russian_title():
    data = Project.model_validate(example())
    for part in (data.info, data.settings, data.source):
        for name in type(part).model_fields:
            assert not compare._title(name).isascii(), name


def test_comparison_is_written_to_excel(tmp_path):
    engine = Engine()
    old, new = example(), example()
    path = engine.save(old, str(tmp_path / "Прежний.eom"))["path"]
    new["boards"][0]["name"] = "=ВРУ-1"
    shown = engine.compare(new, path)
    assert shown["rows"]
    assert shown["sheets"]
    book = load_workbook(engine.compare_export(new, path, str(tmp_path))["path"])
    assert book.sheetnames == ["Изменения", "Листы"]
    assert all(c.data_type != "f" for s in book for row in s.iter_rows() for c in row)
