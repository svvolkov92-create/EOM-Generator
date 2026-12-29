"""Чертежи, таблицы и отчёт: одна модель, никаких формул из названий, данные в блоках."""

from datetime import date

import ezdxf
import pytest
from builders import feed, load, project
from docx import Document
from openpyxl import load_workbook

from eom_core.calc import calculate
from eom_core.checks import check
from eom_docs import album, dxf, pdf, report, svg, tables, xlsx
from eom_docs.sheet import wrap

TODAY = date(2026, 12, 29)


@pytest.fixture
def result():
    evil = "=A1<script>"
    return calculate(
        project(
            {"vru": [feed("b", length=30), load(evil, "light", 1, phase="A")], "b": [load(f"Линия {i}", "socket", 1, phase="ABC"[i % 3]) for i in range(45)]}
        )
    )


def test_long_board_continues_on_next_sheet(result):
    titles = [s.title for s in album.build(result, TODAY, draft=False)]
    assert [t for t in titles if "щита b" in t] == ["Принципиальная схема щита b (начало)", "Принципиальная схема щита b (окончание)"]


def test_everything_stays_inside_the_paper(result):
    for sheet in album.build(result, TODAY, draft=True):
        width, height = sheet.size
        for hit in sheet.hits:
            assert hit.x >= 0
            assert hit.x + hit.width <= width
            assert hit.y >= 0
            assert hit.y + hit.height <= height


def test_svg_escapes_project_text(result):
    text = "".join(svg.render(s) for s in album.build(result, TODAY, draft=False))
    assert "<script>" not in text
    assert "&lt;script&gt;" in text


def test_dxf_blocks_carry_model_ids(result, tmp_path):
    path = tmp_path / "a.dxf"
    dxf.write(album.build(result, TODAY, draft=False), path)
    doc = ezdxf.readfile(path)
    assert not doc.audit().errors
    ids = {a.dxf.text for i in doc.modelspace().query("INSERT") for a in i.attribs if a.dxf.tag == "ID"}
    assert set(result.lines) <= ids
    assert doc.styles.get("EOM").dxf.font == "isocpeur.ttf"


def test_spreadsheet_never_turns_names_into_formulas(result, tmp_path):
    path = tmp_path / "a.xlsx"
    xlsx.write(tables.build(result), path, "=1+1")
    cells = [c for sheet in load_workbook(path) for row in sheet.iter_rows() for c in row]
    assert not [c for c in cells if c.data_type == "f"]
    assert any(str(c.value).startswith("=A1") for c in cells)


def test_specification_matches_model(result):
    spec = next(t for t in tables.build(result) if t.id == "spec")
    metres = sum(float(r[8].split()[2].replace(",", ".")) for r in spec.rows if r[5] == "м" and r[2].startswith(("ВВГ", "АсВВГ")))
    assert metres == pytest.approx(sum(x.line.length_m * x.choice.cable.parallel for x in result.lines.values()))
    rcbo = sum(r[6] for r in spec.rows if r[2] == "АВДТ32")
    assert rcbo == 45


def test_reserved_line_is_counted_twice():
    r = calculate(project({"vru": [feed("p", length=10, reserved=True)], "p": [load("ВД", "fire", 5)]}))
    journal = next(t for t in tables.build(r) if t.id == "journal")
    assert [row[0] for row in journal.rows][:2] == ["vru-1.1", "vru-1.2"]


def test_report_lists_overrides_and_formulas(tmp_path):
    line = load("Печь", "heat", 5, device_a=40, override_reason="по паспорту печи")
    r = calculate(project({"vru": [line]}))
    path = tmp_path / "a.docx"
    report.write(r, check(r), path, TODAY)
    doc = Document(str(path))
    text = "\n".join(p.text for p in doc.paragraphs) + "\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert "по паспорту печи" in text
    assert "Sр = √(Рр² + Qр²)" in text
    assert "не проверена" in text


def test_wrap_never_exceeds_limits():
    rows = wrap("Электроводонагреватель накопительный комнаты приёма пищи второго этажа", 14, 3)
    assert len(rows) == 3
    assert all(len(r) <= 14 for r in rows)
    assert rows[-1].endswith("…")


def test_pdf_has_all_sheets_with_searchable_text(result, tmp_path):
    path = tmp_path / "a.pdf"
    sheets = album.build(result, TODAY, draft=False)
    pdf.write(sheets, path, "Дом (1) \\ <b>")
    data = path.read_bytes()
    assert data.startswith(b"%PDF-1.7")
    assert data.count(b"/Type/Page/") == len(sheets)
    start = int(data.split(b"startxref\n")[1].split()[0])
    offsets = [int(x[:10]) for x in data[start:].split(b"\n")[3:] if x.endswith(b" n ")]
    assert all(data[o:].startswith(f"{i} 0 obj".encode()) for i, o in enumerate(offsets, 1))
    assert b"<script>" not in data
