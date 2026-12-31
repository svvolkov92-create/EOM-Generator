"""Расчётный отчёт DOCX: формулы, подстановки, источники, допущения и замены инженера."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.shared import Mm, Pt

from eom_core import __version__
from eom_core.calc import LineResult, Result
from eom_core.checks import Issue, Level
from eom_core.guard import Guard
from eom_core.protocol import num
from eom_core.tables import NAMES, table

from .tables import MODES, selectivity


def write(result: Result, issues: Sequence[Issue], path: Path, today: date) -> None:
    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Mm(297), Mm(210)
    section.left_margin = section.right_margin = Mm(15)
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(10)
    info = result.project.info
    doc.add_heading("Расчёт электрических нагрузок и сетей 0,4 кВ", 0)
    doc.add_paragraph(f"{info.name}. {info.code}".strip(". ") + f". Стадия {info.stage}. {today:%d.%m.%Y}. Ядро {__version__}.")
    doc.add_paragraph("Проект решения. Проверяет и подписывает ответственный специалист.")
    _assumptions(doc, result, issues)
    doc.add_heading("Нагрузки", 1)
    for board in result.tree.ordered:
        for mode, demand in result.boards[board.id].demands.items():
            doc.add_heading(f"{board.name}. Режим: {MODES[mode].lower()}", 2)
            _grid(
                doc,
                ("Величина", "Формула", "Подстановка", "Результат", "Источник"),
                [(s.title, s.formula, s.substitution, f"{num(s.value)} {s.unit}", s.source) for s in demand.steps],
            )
    doc.add_heading("Линии", 1)
    for board in (*result.tree.ordered, *result.tree.panels):
        for line in board.lines:
            _line(doc, result, result.lines[line.id], result.guards.get(line.id))
    _selectivity(doc, result)
    _norms(doc)
    doc.save(str(path))


def _assumptions(doc, result: Result, issues: Sequence[Issue]) -> None:  # type: ignore[no-untyped-def]
    doc.add_heading("Ошибки, предупреждения и допущения", 1)
    if not issues:
        doc.add_paragraph("Нет.")
    for issue in issues:
        board = result.tree.boards[issue.board_id].name if issue.board_id else ""
        line = result.lines[issue.line_id].line.name if issue.line_id else ""
        where = ", ".join(x for x in (board, line) if x)
        level = "Ошибка" if issue.level is Level.ERROR else "Предупреждение"
        text = f"{level}. {issue.title}{f' ({where})' if where else ''}. {issue.detail}"
        text += f" {issue.norm}." if issue.norm else ""
        doc.add_paragraph(text + (f" Принято: {issue.accepted}." if issue.accepted else ""), style="List Bullet")
    manual = [x for x in result.lines.values() if x.choice.manual]
    doc.add_heading("Замены инженера", 1)
    if not manual:
        doc.add_paragraph("Нет.")
    for item in manual:
        c = item.choice
        doc.add_paragraph(f"{item.line.name}: {c.device.series} {c.device.label}, {c.cable.brand} {c.cable.size}; {c.decided_by}.", style="List Bullet")


def _line(doc, result: Result, item: LineResult, own: Guard | None) -> None:  # type: ignore[no-untyped-def]
    c = item.choice
    doc.add_heading(f"{result.tree.boards[item.board_id].name}, QF{item.number}. {item.line.name}", 2)
    doc.add_paragraph(
        f"Принято: {c.device.series} {c.device.label}, {c.cable.brand} {c.cable.size}, {num(item.line.length_m, 1)} м. "
        f"Рр = {num(item.p_kw)} кВт, cos φ = {num(item.cos)}, Iр = {num(item.current_a, 1)} А. Выбор: {c.decided_by}."
    )
    rows = [
        (x.title, f"{num(x.value)} {x.unit}", f"{'не больше' if x.at_most else 'не меньше'} {num(x.limit)} {x.unit}", f"{num(x.margin_percent, 1)} %", x.source)
        for x in (*c.conditions, *(own.conditions if own else ()))
    ]
    _grid(doc, ("Условие", "Факт", "Предел", "Запас", "Источник"), rows)


def _selectivity(doc, result: Result) -> None:  # type: ignore[no-untyped-def]
    found = selectivity(result)
    doc.add_heading(found.title, 1)
    doc.add_paragraph(found.note)
    _grid(doc, found.columns, [[num(x, 0) if isinstance(x, float) else x for x in row] for row in found.rows])


def _norms(doc) -> None:  # type: ignore[no-untyped-def]
    doc.add_heading("Нормативные таблицы и каталоги", 1)
    metas = [table(name)["meta"] for name in NAMES]
    rows = [(m["document"], m["edition"], m["effective"] or "—", m["source"], m["verified_by"] or "не проверена") for m in metas]
    _grid(doc, ("Документ", "Редакция", "Действует с", "Откуда взято", "Кто сверил"), rows)


def _grid(doc, header: Sequence[str], rows: Sequence[Sequence[str]]) -> None:  # type: ignore[no-untyped-def]
    grid = doc.add_table(rows=1, cols=len(header))
    grid.style = "Table Grid"
    for cell, text in zip(grid.rows[0].cells, header, strict=True):
        cell.text = text
        cell.paragraphs[0].runs[0].bold = True
    for row in rows:
        for cell, text in zip(grid.add_row().cells, row, strict=True):
            cell.text = text
