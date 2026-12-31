"""Обмен с программой: команды, отказы, файлы."""

import json
import subprocess
import sys

import pytest
from builders import load, project

from eom_engine import files
from eom_engine.core import Engine


@pytest.fixture
def engine():
    return Engine()


def call(engine, cmd, **args):
    return engine.handle({"id": 1, "cmd": cmd, "args": args})


@pytest.fixture
def example(engine):
    return call(engine, "example")["result"]


def test_example_is_clean_and_serializable(engine, example):
    answer = call(engine, "calculate", project=example)
    assert answer["ok"], answer
    json.dumps(answer, allow_nan=False)
    assert not [i for i in answer["result"]["issues"] if i["level"] == "error"]
    for sheet in answer["result"]["sheets"]:
        assert call(engine, "sheet", sheet_id=sheet["id"])["result"]["svg"].startswith("<svg")


@pytest.mark.parametrize("request_", [None, [], {}, {"cmd": "__class__"}, {"cmd": "handle"}, {"cmd": "ping", "args": []}])
def test_junk_requests_are_refused(engine, request_):
    assert engine.handle(request_)["kind"] == "protocol"


def test_wrong_arguments_do_not_leak_internals(engine):
    answer = call(engine, "calculate", nonsense=1)
    assert not answer["ok"]
    assert "Traceback" not in answer["error"]


def test_bad_project_names_the_field(engine, example):
    example["boards"][0]["lines"][0]["route"][0]["length_m"] = -5
    answer = call(engine, "calculate", project=example)
    assert answer["kind"] == "data"
    assert answer["error"] == "ВРУ, Питающая линия квартир, стояк 1, этажи 2–5, длина: не меньше 0"


def test_save_and_open_round_trip(engine, example, tmp_path):
    path = tmp_path / "Дом.eom"
    assert call(engine, "save", project=example, path=str(path))["ok"]
    assert call(engine, "open", path=str(path))["result"] == example
    assert [p.name for p in tmp_path.iterdir()] == ["Дом.eom"]


@pytest.mark.parametrize("path", ["дом.eom", "/tmp/../etc/x.eom", "/tmp/x.exe", "/tmp/CON.eom", "/нет/папки/x.eom"])
def test_dangerous_paths_are_refused(engine, example, path):
    assert call(engine, "save", project=example, path=path)["kind"] == "refusal"


def test_foreign_file_is_refused(engine, tmp_path):
    path = tmp_path / "x.eom"
    path.write_text('{"schema_version": 99}', encoding="utf-8")
    assert call(engine, "open", path=str(path))["kind"] == "refusal"


def test_failed_write_keeps_previous_file(tmp_path):
    target = tmp_path / "a.xlsx"
    target.write_text("прежний", encoding="utf-8")

    def broken(path):
        path.write_text("половина", encoding="utf-8")
        raise OSError(28, "нет места")

    with pytest.raises(files.FileProblem):
        files.replace(target, broken)
    assert target.read_text(encoding="utf-8") == "прежний"
    assert len(list(tmp_path.iterdir())) == 1


def test_export_is_closed_while_there_are_errors(engine, tmp_path):
    bad = project({"vru": [load("Свет", "light", 1, phase="A", length=0)]}).model_dump(mode="json")
    closed = call(engine, "export", project=bad, folder=str(tmp_path), kinds=["xlsx"])
    assert closed["kind"] == "refusal"
    draft = call(engine, "export", project=bad, folder=str(tmp_path), kinds=["xlsx"], draft=True)
    assert "ЧЕРНОВИК" in draft["result"]["files"][0]


def test_export_writes_whole_set(engine, example, tmp_path):
    answer = call(engine, "export", project=example, folder=str(tmp_path), kinds=["dxf", "xlsx", "docx"])
    assert answer["ok"], answer
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".docx", ".dxf", ".xlsx"]


def test_balance_lowers_skew(engine, example):
    def skew(p):
        boards = call(engine, "calculate", project=p)["result"]["boards"]
        return max(b["worst"]["skew"] for b in (boards["shop"], boards["vru"]))

    balanced = call(engine, "balance", project=example, board_id="vru")["result"]
    assert skew(balanced) <= skew(example)
    assert call(engine, "balance", project=example, board_id="нет")["kind"] == "refusal"


@pytest.mark.parametrize(("name", "expected"), [("00-00-ЭОМ", "00-00-ЭОМ"), ("a/b:c*", "a_b_c_"), ("con", "Проект"), ("...", "Проект")])
def test_safe_names(name, expected):
    assert files.safe_name(name) == expected


def test_stdio_survives_garbage():
    lines = b'garbage\n{"id": 7, "cmd": "ping"}\n'
    done = subprocess.run([sys.executable, "-m", "eom_engine"], input=lines, capture_output=True, timeout=60, check=True)
    first, second = (json.loads(x) for x in done.stdout.splitlines())
    assert first["kind"] == "protocol"
    assert second["id"] == 7
    assert second["ok"]


OLD = {
    "schema_version": 1,
    "source": {"kind": "known", "ik3_ka": 6, "ik1_ka": 3.5, "origin": "ТУ"},
    "boards": [
        {"id": "v", "name": "ВРУ", "lines": [{"id": "a", "name": "Печь", "length_m": 45, "laying": "C", "metal": "cu", "load": {"kind": "heat", "unit_kw": 6}}]}
    ],
}


def test_first_version_file_and_recovery_copy_open(engine, tmp_path):
    path = tmp_path / "старый.eom"
    path.write_text(json.dumps(OLD), encoding="utf-8")
    opened = call(engine, "open", path=str(path))["result"]
    assert opened["schema_version"] == 4
    assert opened["boards"][0]["lines"][0]["route"][0]["way"] == "wall"
    assert call(engine, "restore", project=OLD)["result"] == opened


def test_offers_and_floors_do_not_change_the_project(engine, example):
    before = json.dumps(example)
    offered = call(engine, "offers", project=example, line_id="f_shop")["result"]
    assert sum(x["current"] for x in offered["cables"]) == 1
    made = call(engine, "floors", project=example, form={"parent_id": "vru", "last_floor": 25, "replace_flats": True})["result"]
    assert (made["risers"], len(made["names"]), made["flats"]) == (4, 24, 96)
    assert json.dumps(example) == before


def test_refusals_are_explained(engine, example):
    answer = engine.handle({"id": 1, "cmd": "offers", "args": {"project": example, "line_id": "нет"}})
    assert (answer["ok"], answer["kind"]) == (False, "refusal")
    answer = engine.handle({"id": 1, "cmd": "floors", "args": {"project": example, "form": {"parent_id": "vru", "first_floor": 9, "last_floor": 2}}})
    assert "последний этаж ниже первого" in answer["error"]
