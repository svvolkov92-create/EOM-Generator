"""Команды версии 0.6: принятые замечания, выпуск по листам, прежние копии, заготовки, новый объект по вопросам."""

import json
import re
from pathlib import Path

import pytest

from eom_core.migrate import migrate
from eom_core.model import TYPICAL, Project
from eom_engine import copies, starter
from eom_engine.core import Engine, _ranges


@pytest.fixture
def engine():
    return Engine()


@pytest.fixture
def example(engine):
    return engine.example()


@pytest.fixture(autouse=True)
def own_folder(tmp_path_factory, monkeypatch):
    folder = str(tmp_path_factory.mktemp("data"))
    for name in ("XDG_DATA_HOME", "LOCALAPPDATA"):
        monkeypatch.setenv(name, folder)


def refused(engine, cmd, **args):
    answer = engine.handle({"id": 1, "cmd": cmd, "args": args})
    assert not answer["ok"]
    return answer["error"]


# --- принятые замечания -----------------------------------------------------------------------------------------------


def accepted(issue, reason="согласовано"):
    return {k: issue[k] for k in ("code", "title", "detail")} | {"board": issue["board"] or None, "line": issue["line"] or None, "reason": reason}


def test_accepted_warning_stays_until_its_content_changes(engine, example):
    skew = next(i for i in engine.calculate(example)["issues"] if i["code"] == "skew")
    example["accepted"] = [accepted(skew)]
    issues = engine.calculate(example)["issues"]
    assert issues[-1]["accepted"] == "согласовано"
    assert issues[-1]["board"] == skew["board"]
    shop = next(b for b in example["boards"] if b["id"] == skew["board"])
    shop["lines"][-1]["load"]["unit_kw"] = 0.9
    again = next(i for i in engine.calculate(example)["issues"] if i["code"] == "skew" and i["board"] == skew["board"])
    assert (again["accepted"], again["before"]) == ("", "согласовано")


def test_error_cannot_be_accepted(engine, example, tmp_path):
    example["info"]["allowed_kw"] = 10
    error = next(i for i in engine.calculate(example)["issues"] if i["level"] == "error")
    example["accepted"] = [accepted(error)]
    assert next(i for i in engine.calculate(example)["issues"] if i["level"] == "error")["accepted"] == ""
    assert "Выпуск закрыт" in refused(engine, "export", project=example, folder=str(tmp_path), kinds=["dxf"])


def test_reason_reaches_the_report(engine, example, tmp_path):
    from docx import Document

    skew = next(i for i in engine.calculate(example)["issues"] if i["code"] == "skew")
    example["accepted"] = [accepted(skew, "арендатор разложит сам")]
    path = engine.export(example, str(tmp_path), ["docx"])["files"][0]
    assert any("Принято: арендатор разложит сам." in p.text for p in Document(path).paragraphs)


# --- выпуск по листам -------------------------------------------------------------------------------------------------


def test_chosen_sheets_keep_their_numbers_and_do_not_replace_the_set(engine, example, tmp_path):
    def pages(path):
        return len(re.findall(rb"/Type\s*/Page\b", Path(path).read_bytes()))

    sheets = engine.calculate(example)["sheets"]
    whole = engine.export(example, str(tmp_path), ["pdf"])
    part = engine.export(example, str(tmp_path), ["pdf"], sheets=[sheets[2]["id"], sheets[4]["id"], sheets[5]["id"]])
    assert part["files"][0].endswith("Схемы, листы 3, 5-6.pdf")
    assert pages(part["files"][0]) == 3
    assert pages(whole["files"][0]) == len(sheets) == len(whole["prints"])
    assert part["prints"] == {s["id"]: s["print"] for i, s in enumerate(sheets) if i in (2, 4, 5)}


def test_prints_show_only_changed_sheets(engine, example):
    before = {s["id"]: s["print"] for s in engine.calculate(example)["sheets"]}
    assert before == {s["id"]: s["print"] for s in engine.calculate(example)["sheets"]}
    light = next(b for b in example["boards"] if b["id"] == "light")
    light["lines"][0]["name"] = "Зал"
    after = engine.calculate(example)["sheets"]
    assert [s["title"] for s in after if s["print"] != before[s["id"]]] == ["Принципиальная схема щита ЩО"]


def test_unknown_or_empty_choice_of_sheets_is_refused(engine, example, tmp_path):
    assert "Листы изменились" in refused(engine, "export", project=example, folder=str(tmp_path), kinds=["pdf"], sheets=["чужой"])
    assert "ни один лист" in refused(engine, "export", project=example, folder=str(tmp_path), kinds=["pdf"], sheets=[])
    assert engine.export(example, str(tmp_path), ["xlsx"], sheets=[])["prints"] == {}


@pytest.mark.parametrize(("numbers", "text"), [([3], "лист 3"), ([1, 2, 3, 7], "листы 1-3, 7"), ([1, 3, 5, 7, 9, 11, 13], "листов 7"), ([4, 5], "листы 4-5")])
def test_sheet_numbers_in_the_file_name(numbers, text):
    assert _ranges(numbers) == text


def test_trial_calculation_keeps_the_sheets_on_screen(engine, example):
    engine.calculate(example)
    shown = engine.sheet("tree")["svg"]
    example["boards"][0]["name"] = "ВРУ-7"
    trial = engine.calculate(example, keep=False)
    assert trial["boards"]
    assert engine.sheet("tree")["svg"] == shown


# --- прежние копии ----------------------------------------------------------------------------------------------------


def test_previous_versions_are_kept_and_opened(engine, example, tmp_path):
    path = str(tmp_path / "Дом.eom")
    engine.save(example, path)
    assert engine.copies(path) == []
    changed = json.loads(json.dumps(example))
    changed["info"]["name"] = "Другой"
    engine.save(changed, path)
    found = engine.copies(path)
    assert len(found) == 1
    assert engine.open_copy(path, found[0]["name"]) == example
    assert engine.open(path) == changed
    assert [p.name for p in tmp_path.iterdir()] == ["Дом.eom"]  # рядом с проектом ничего лишнего


def test_only_recent_copies_are_kept(engine, example, tmp_path):
    import os

    path = tmp_path / "Дом.eom"
    for n in range(copies.KEEP + 4):
        engine.save(example, str(path))
        os.utime(path, (1_700_000_000 + n * 60,) * 2)
    assert len(engine.copies(str(path))) == copies.KEEP


@pytest.mark.parametrize("name", ["../../etc/passwd", "2026-01-01 10-00-00/../x", "", "C:\\x"])
def test_copy_name_is_not_a_path(engine, example, tmp_path, name):
    path = str(tmp_path / "Дом.eom")
    engine.save(example, path)
    assert "Такой копии нет" in refused(engine, "open_copy", path=path, name=name)


def test_save_works_without_a_place_for_copies(engine, example, tmp_path, monkeypatch):
    blocked = tmp_path / "файл"
    blocked.write_text("")
    for name in ("XDG_DATA_HOME", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(blocked))
    path = str(tmp_path / "Дом.eom")
    engine.save(example, path)
    engine.save(example, path)
    assert engine.copies(path) == []


# --- заготовки и новый объект -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("template", starter.templates(), ids=lambda t: t["id"])
def test_template_fits_into_a_project(engine, example, template):
    example["boards"] += template["boards"]
    if template["line"]:
        example["boards"][0]["lines"].append(template["line"])
    answer = engine.calculate(example)
    assert not [i for i in answer["issues"] if i["level"] == "error" and i["board"] in {b["id"] for b in template["boards"]}]
    assert any(i["code"] == "typical" for i in answer["issues"])


FORMS = [
    {},
    {"floors": 1, "itp": False, "lifts": 0},
    {"floors": 16, "boards_per_floor": 2, "lifts": 2, "shop": True, "pumps": True, "fire_pumps": True, "smoke": True},
    {"floors": 25, "flats_per_board": 6, "stove": "gas", "lifts": 3, "smoke": True},
]


@pytest.mark.parametrize("form", FORMS)
def test_object_by_questions_is_calculated_without_errors(engine, example, form):
    made = engine.starter(example, form)
    answer = engine.calculate(made["project"])
    assert not [i for i in answer["issues"] if i["level"] == "error"]
    asked = starter.StarterForm.model_validate(form)
    floors = asked.floors - (1 if asked.shop else 0)
    assert made["flats"] == floors * asked.boards_per_floor * asked.flats_per_board
    lifts = [x for b in made["project"]["boards"] for x in b["lines"] if x["load"] and x["load"]["kind"] == "lift"]
    assert len(lifts) == asked.lifts


def test_typical_values_are_reported_until_replaced(engine, example):
    project = engine.starter(example, {"lifts": 0})["project"]
    first = next(b for b in project["boards"] if any(x["origin"] == TYPICAL for x in b["lines"]))
    for line in first["lines"]:
        line["origin"] = ""
    left = [i["board"] for i in engine.calculate(project)["issues"] if i["code"] == "typical"]
    assert left
    assert first["id"] not in left


def test_office_settings_go_into_the_new_object(engine, example):
    example["settings"]["light_mm2"] = 2.5
    example["info"]["company"] = "Отдел"
    made = engine.starter(example, {"name": "Дом"})["project"]
    assert (made["settings"]["light_mm2"], made["info"]["company"], made["info"]["name"]) == (2.5, "Отдел", "Дом")


# --- поля -------------------------------------------------------------------------------------------------------------


def test_limits_follow_the_model(engine):
    limits = engine.catalog()["limits"]
    assert limits["line/load.qty"] == {"min": 1, "max": 5000, "whole": True}
    assert limits["line/route.*.length_m"] == {"min": 0, "max": 5000}
    assert limits["settings.k_flats"] == {"above": 0, "max": 1}
    assert limits["source.ik3_ka"] == {"above": 0, "max": 100}
    assert limits["board/grouped"] == {"min": 1, "max": 40, "whole": True}


def test_every_condition_has_a_key_and_the_tight_one_is_not_a_formality(engine, example):
    for line in engine.calculate(example)["lines"].values():
        assert all(c["key"] for c in line["conditions"])
        assert line["tight"]["title"] not in ("Наименьшее сечение", "Огнестойкая линия СПЗ")


def test_fourth_version_opens(example):
    for name in ("accepted", "released"):
        del example[name]
    example["schema_version"] = 4
    assert Project.model_validate(migrate(example)).released is None


def test_long_names_in_the_general_data_are_whole(engine, example):
    from eom_docs.index_sheet import OTHER_NORMS

    engine.calculate(example)
    text = " ".join(x.text for x in engine._sheets["index-0"].items if hasattr(x, "text"))
    for _, name in OTHER_NORMS:
        assert all(word in text for word in name.split())
    assert "…" not in text
