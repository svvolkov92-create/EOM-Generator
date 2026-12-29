"""Загрузка нагрузок из Excel."""

from datetime import date

import pytest
from builders import feed, load, project
from openpyxl import Workbook

from eom_core.calc import calculate
from eom_engine import intake
from eom_engine.core import Engine
from eom_engine.files import FileProblem

HEAD = [
    "Поз.",
    "Наименование",
    "Щит",
    "Вид нагрузки",
    "Кол.",
    "Мощность одного, кВт",
    "Фаз",
    "cos φ",
    "Кратность пуска",
    "СПЗ",
    "Отключать при пожаре",
    "Резерв",
    "Длина, м",
]
TODAY = date(2026, 12, 29)


def book(tmp_path, *rows, head=HEAD, before=0):
    work = Workbook()
    for _ in range(before):
        work.active.append(["Задание ОВ"])
    work.active.append(head)
    for row in rows:
        work.active.append(list(row))
    path = tmp_path / "ОВ.xlsx"
    work.save(path)
    return str(path)


def plan(model, path, **options):
    return intake.plan(model, intake.read(path), "ОВ", "ОВ.xlsx", TODAY, **{"create_boards": False, "drop_missing": False, **options})


FAN = ("В1", "Вентилятор В1", "b", "Насос, вентилятор", 1, "2,2", 3, "0,8", 7, "", "да", "", 20)


@pytest.fixture
def model():
    made = project({"vru": [feed("b")], "b": [load("Свет", "light", 1, phase="A")]})
    made.boards[0].name = "ВРУ"
    return made


def test_rows_become_lines(model, tmp_path):
    made = plan(model, book(tmp_path, FAN, ("", "Сауна", "b", "Электронагрев", "", 6), before=3))
    assert [r["status"] for r in made.rows] == ["new", "new"]
    fan, sauna = made.project.boards[1].lines[1:]
    assert (fan.load.unit_kw, fan.load.off_in_fire, fan.phase, fan.length_m, fan.position) == (2.2, True, "ABC", 20, "В1")
    assert (sauna.phase, sauna.load.qty) == ("ABC", 1)
    assert fan.origin == "ОВ: ОВ.xlsx, 29.12.2026"
    assert len(model.boards[1].lines) == 1
    calculate(made.project)


def test_second_upload_shows_changes_and_keeps_decisions(model, tmp_path):
    first = plan(model, book(tmp_path, FAN, ("В2", *FAN[1:]))).project
    line = first.boards[1].lines[1]
    first.boards[1].lines[1] = line.model_copy(update={"device_a": 25, "override_reason": "по наладке"})
    changed = ("В1", "Вентилятор В1", "ВРУ", "Насос, вентилятор", 1, 3, 3, "0,8", 7, "", "да", "", 20)
    made = plan(first, book(tmp_path, changed, ("В3", *FAN[1:])), drop_missing=True)
    assert [r["status"] for r in made.rows] == ["changed", "new"]
    assert made.rows[0]["changes"] == ["щит b → ВРУ", "мощность 2,2 → 3 кВт"]
    assert made.removed == ["В2 (b)"]
    moved = made.project.boards[0].lines[-1]
    assert (moved.device_a, moved.load.unit_kw) == (25, 3)
    assert [x.position for x in made.project.boards[1].lines] == ["", "В3"]
    same = plan(made.project, book(tmp_path, changed))
    assert (same.rows[0]["status"], same.removed) == ("same", ["В3 (b)"])


def test_every_error_names_the_field(model, tmp_path):
    path = book(tmp_path, ("В9", "", "нет такого", "трактор", "два", "", 2), FAN, FAN, ("", "Насос", "b", "Насос", 1.5, 1))
    rows = plan(model, path).rows
    text = " | ".join(rows[0]["problems"])
    for part in (
        "Наименование: не заполнено",
        "«трактор» нет в списке",
        "«два» — не число",
        "Мощность одного, кВт: не заполнено",
        "Фаз: должно быть 1 или 3",
        "«нет такого» нет в проекте",
    ):
        assert part in text
    assert [r["status"] for r in rows] == ["error", "new", "error", "error"]


def test_missing_boards_are_created_on_request(model, tmp_path):
    made = plan(model, book(tmp_path, ("П1", "Приток", "ЩВ-7", "Насос, вентилятор", 1, 4)), create_boards=True)
    assert made.boards == ["ЩВ-7"]
    assert made.project.boards[0].lines[-1].board_id == made.project.boards[-1].id


def test_too_long_board_name_is_a_row_error(model, tmp_path):
    made = plan(model, book(tmp_path, ("П1", "Приток", "Щ" * 115, "Насос", 1, 4), FAN), create_boards=True)
    assert [r["status"] for r in made.rows] == ["error", "new"]
    assert len(made.project.boards) == 2


def test_watts_in_the_header_are_converted(model, tmp_path):
    head = [*HEAD[:5], "Мощность, Вт"]
    made = plan(model, book(tmp_path, ("Н1", "Насос", "b", "Насос", 2, 750), head=head))
    assert made.project.boards[1].lines[-1].load.unit_kw == pytest.approx(0.75)


def test_foreign_files_are_refused(tmp_path):
    path = tmp_path / "x.xlsx"
    path.write_bytes(b"MZ not excel")
    with pytest.raises(FileProblem, match="не похож"):
        intake.read(str(path))
    with pytest.raises(FileProblem, match="строка заголовков"):
        intake.read(book(tmp_path, ("1",), head=["А", "Б"]))
    with pytest.raises(FileProblem):
        intake.read(str(tmp_path / "нет.xlsx"))


def test_template_is_accepted_back(tmp_path):
    engine = Engine()
    example = engine.example()
    path = engine.import_template(example, str(tmp_path))["path"]
    from openpyxl import load_workbook

    work = load_workbook(path)
    work["Нагрузки"].append(["К1", "Кондиционер", "ЩСКП", "Насос, вентилятор", 1, 2.5])
    work.save(path)
    made = engine.import_loads(example, path, "ОВ")
    assert [r["status"] for r in made["rows"]] == ["new"]
    assert engine.handle({"id": 1, "cmd": "import_template", "args": {"project": example, "folder": str(tmp_path)}})["kind"] == "refusal"
    assert engine.handle({"id": 1, "cmd": "import_loads", "args": {"project": example, "path": path, "source": "a:b"}})["kind"] == "refusal"


def test_formulas_are_not_executed(model, tmp_path):
    made = plan(model, book(tmp_path, ("Н1", '=HYPERLINK("http://x")', "b", "Насос", 1, 1)))
    assert made.rows[0]["status"] == "error"  # у формулы без посчитанного значения нет текста
