"""Каталог аппаратов отдела из Excel."""

import pytest
from builders import load, project
from openpyxl import Workbook, load_workbook

from eom_core import catalog
from eom_core.calc import calculate
from eom_core.checks import check
from eom_core.model import Project
from eom_docs import tables
from eom_engine import shelf
from eom_engine.core import Engine

HEAD = [c[1] for c in shelf.COLUMNS]
OWN = ["АВ-Т", "Завод Т", "Модульный автомат", "6; 10, 16 25;40", "В; С", 10, None, None, "T-{полюса}{хар}{номинал3}", "каталог 2026, с. 3"]


def book(path, *rows, head=HEAD):
    made = Workbook()
    made.active.title = shelf.SHEET
    for row in (head, *rows):
        made.active.append(row)
    made.save(path)
    return str(path)


def sample():
    return project({"root": [load("Свет", "light", 1, phase="A")]})


def test_series_is_loaded_chosen_and_written_to_the_specification(tmp_path):
    made, rows = shelf.load(sample(), book(tmp_path / "a.xlsx", OWN))
    assert [r["status"] for r in rows] == ["new"]
    own = made.catalog[0]
    assert (own.rated, own.curves, own.kind) == ([6, 10, 16, 25, 40], ["B", "C"], "modular")  # кириллические В и С поняты
    settings = made.settings.model_copy(update={"breakers": ["АВ-Т"], "root_breakers": ["АВ-Т"]})
    result = calculate(Project.model_validate(made.model_copy(update={"settings": settings}).model_dump()))
    device = next(iter(result.lines.values())).choice.device
    assert (device.series, device.maker) == ("АВ-Т", "Завод Т")
    spec = next(t for t in tables.build(result) if t.id == "spec")
    row = next(r for r in spec.rows if "АВ-Т" in r)
    assert row[3] == f"T-1{device.curve}{device.rated_a:03d}"
    assert "Завод Т" in row


def test_second_loading_updates_and_does_not_duplicate(tmp_path):
    first, _ = shelf.load(sample(), book(tmp_path / "a.xlsx", OWN))
    same, rows = shelf.load(first, str(tmp_path / "a.xlsx"))
    assert rows[0]["status"] == "same"
    assert same == first
    changed, rows = shelf.load(first, book(tmp_path / "b.xlsx", [*OWN[:5], 15, *OWN[6:]]))
    assert rows[0]["status"] == "changed"
    assert [s.icu_ka for s in changed.catalog] == [15]


@pytest.mark.parametrize(
    ("column", "value", "said"),
    [
        (0, None, "не заполнено"),
        (0, "ва47-60м", "уже есть в программе"),
        (2, "Рубильник", "нет в списке"),
        (3, "16; много", "целые числа"),
        (3, "16; 16", "повторяются"),
        (4, None, "характеристика"),
        (4, "Z", "недопустимое"),
        (5, "десять", "не число"),
        (5, None, "отключающая"),
        (6, 8, "парой"),
    ],
)
def test_bad_row_is_explained_and_not_loaded(tmp_path, column, value, said):
    row = [*OWN]
    row[column] = value
    made, rows = shelf.load(sample(), book(tmp_path / "a.xlsx", row, ["Другая", *OWN[1:]]))
    assert rows[0]["status"] == "error"
    assert said in "; ".join(rows[0]["problems"])
    assert [s.name for s in made.catalog] == ["Другая"]


def test_repeated_series_in_file_is_an_error(tmp_path):
    _, rows = shelf.load(sample(), book(tmp_path / "a.xlsx", OWN, OWN))
    assert [r["status"] for r in rows] == ["new", "error"]


def test_series_without_source_is_reported(tmp_path):
    made, _ = shelf.load(sample(), book(tmp_path / "a.xlsx", [*OWN[:-1], None]))
    settings = made.settings.model_copy(update={"root_breakers": ["АВ-Т"]})
    result = calculate(Project.model_validate(made.model_copy(update={"settings": settings}).model_dump()))
    assert any("источник" in i.title for i in check(result))


def test_template_is_accepted_back_and_not_overwritten(tmp_path):
    engine = Engine()
    path = engine.catalog_template(str(tmp_path))["path"]
    data = engine.example()
    assert engine.catalog_load(data, path)["rows"] == []
    sheet = load_workbook(path)[shelf.SHEET]
    assert [c.value.rstrip(" *") for c in sheet[1]] == HEAD
    assert not engine.handle({"id": 1, "cmd": "catalog_template", "args": {"folder": str(tmp_path)}})["ok"]


def test_file_without_heading_is_refused(tmp_path):
    answer = Engine().handle({"id": 1, "cmd": "catalog_load", "args": {"project": Engine().example(), "path": book(tmp_path / "a.xlsx", head=["Что-то"])}})
    assert not answer["ok"]
    assert "Не найдена строка заголовков" in answer["error"]


def test_order_code_is_plain_substitution():
    assert catalog.order_code("{полюса}-{номинал}-{номинал3}-{хар}-{0.__class__}", 3, 16, "C") == "3-16-016-C-{0.__class__}"
