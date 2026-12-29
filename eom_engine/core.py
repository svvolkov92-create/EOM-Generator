"""Команды модуля. Каждая принимает и возвращает обычный JSON."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from datetime import date
from importlib.resources import files as resources
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from eom_core import __version__
from eom_core.balance import balance_phases
from eom_core.calc import BoardResult, LineResult, Result, calculate
from eom_core.checks import Issue, Level, check
from eom_core.loads import Demand
from eom_core.model import Project
from eom_core.protocol import Step
from eom_docs import album, dxf, report, svg, tables, xlsx
from eom_docs.sheet import Sheet

from . import files

DOCUMENTS = {"dxf": "Схемы", "xlsx": "Таблицы", "docx": "Расчёт"}


class Refusal(Exception):
    """Ожидаемый отказ: текст показывается пользователю."""


class Engine:
    def __init__(self) -> None:
        self._commands: dict[str, Callable[..., Any]] = {
            "ping": self.ping,
            "example": self.example,
            "calculate": self.calculate,
            "balance": self.balance,
            "sheet": self.sheet,
            "open": self.open,
            "save": self.save,
            "export": self.export,
        }
        self._sheets: dict[str, Sheet] = {}

    def handle(self, request: object) -> dict[str, Any]:
        if not isinstance(request, dict) or not isinstance(request.get("args", {}), dict):
            return _failure(None, "protocol", "Неверный запрос.")
        number = request.get("id")
        command = self._commands.get(str(request.get("cmd")))
        if command is None:
            return _failure(number, "protocol", "Неизвестная команда.")
        try:
            return {"id": number, "ok": True, "result": command(**request.get("args", {}))}
        except ValidationError as exc:
            return _failure(number, "data", files.describe(exc))
        except (Refusal, files.FileProblem) as exc:
            return _failure(number, "refusal", str(exc))
        except Exception:
            # Подробности — в журнал рядом с программой, на экран без внутренностей.
            traceback.print_exc(file=sys.stderr)
            return _failure(number, "internal", "Внутренняя ошибка расчёта. Проект не изменён, сохраните его и сообщите разработчику.")

    # --- команды ---------------------------------------------------------------------------------------------------

    def ping(self) -> dict[str, Any]:
        return {"version": __version__}

    def example(self) -> dict[str, Any]:
        text = resources(__package__).joinpath("example.json").read_text(encoding="utf-8")
        return _dump(Project.model_validate_json(text))

    def calculate(self, project: dict[str, Any]) -> dict[str, Any]:
        model = Project.model_validate(project)
        result = calculate(model)
        issues = check(result)
        draft = any(i.level is Level.ERROR for i in issues)
        sheets = album.build(result, date.today(), draft=draft)
        self._sheets = {s.id: s for s in sheets}
        return {
            "boards": {key: _board(x) for key, x in result.boards.items()},
            "lines": {key: _line(x) for key, x in result.lines.items()},
            "inputs": [{"section": x.section, "breaker": x.breaker, "switch_a": x.switch_a, "meter": x.transformer} | _demand(x.demand) for x in result.inputs],
            "order": [b.id for b in result.tree.ordered],
            "issues": [_issue(i) for i in issues],
            "sheets": [{"id": s.id, "title": s.title, "format": s.format} for s in sheets],
            "tables": [{"id": t.id, "title": t.title, "columns": t.columns, "rows": t.rows, "note": t.note} for t in tables.build(result)],
        }

    def balance(self, project: dict[str, Any], board_id: str) -> dict[str, Any]:
        model = Project.model_validate(project)
        if board_id not in {b.id for b in model.boards}:
            raise Refusal("Такого щита нет.")
        return _dump(balance_phases(model, board_id))

    def sheet(self, sheet_id: str) -> dict[str, Any]:
        found = self._sheets.get(sheet_id)
        if found is None:
            raise Refusal("Такого листа нет, пересчитайте проект.")
        return {"svg": svg.render(found), "size": found.size}

    def open(self, path: str) -> dict[str, Any]:
        return _dump(files.load_project(path))

    def save(self, project: dict[str, Any], path: str) -> dict[str, Any]:
        return {"path": str(files.save_project(Project.model_validate(project), path))}

    def export(self, project: dict[str, Any], folder: str, kinds: list[str], draft: bool = False) -> dict[str, Any]:
        model = Project.model_validate(project)
        target = files.folder(folder)
        if not kinds or set(kinds) - DOCUMENTS.keys():
            raise Refusal("Не выбраны документы.")
        result = calculate(model)
        issues = check(result)
        errors = sum(1 for i in issues if i.level is Level.ERROR)
        if errors and not draft:
            raise Refusal(f"Выпуск закрыт: ошибок проверки — {errors}. Исправьте их или выпустите черновик.")
        name = files.safe_name(model.info.code or model.info.name) + (" ЧЕРНОВИК" if errors else "")
        written = [str(self._write(kind, result, issues, target / f"{name} {DOCUMENTS[kind]}.{kind}", bool(errors))) for kind in DOCUMENTS if kind in kinds]
        return {"files": written, "draft": bool(errors)}

    def _write(self, kind: str, result: Result, issues: list[Issue], path: Path, draft: bool) -> Path:
        today = date.today()
        info = result.project.info
        writers: dict[str, Callable[[Path], None]] = {
            "dxf": lambda p: dxf.write(album.build(result, today, draft=draft), p),
            "xlsx": lambda p: xlsx.write(tables.build(result), p, ("ЧЕРНОВИК. " if draft else "") + (info.code or info.name)),
            "docx": lambda p: report.write(result, issues, p, today),
        }
        return files.replace(path, writers[kind])


# --- представление для экрана ---------------------------------------------------------------------------------------


def _failure(number: object, kind: str, error: str) -> dict[str, Any]:
    return {"id": number, "ok": False, "kind": kind, "error": error}


def _dump(project: Project) -> dict[str, Any]:
    return project.model_dump(mode="json")


def _step(step: Step) -> dict[str, Any]:
    return {"title": step.title, "formula": step.formula, "substitution": step.substitution, "value": step.value, "unit": step.unit, "source": step.source}


def _demand(d: Demand) -> dict[str, Any]:
    return {
        "installed": d.installed_kw,
        "p": d.p_kw,
        "q": d.q_kvar,
        "s": d.s_kva,
        "cos": d.cos,
        "current": d.current_a,
        "phases": d.phases_kva,
        "skew": d.skew_percent,
        "idle": d.idle_kw,
        "rows": [{"title": r.title, "qty": r.qty, "installed": r.installed_kw, "k": r.k, "p": r.p_kw, "q": r.q_kvar, "source": r.source} for r in d.rows],
        "steps": [_step(s) for s in d.steps],
    }


def _board(item: BoardResult) -> dict[str, Any]:
    return {
        "phase": item.phase,
        "depth": item.depth,
        "ik3_ka": item.ik3_ka,
        "ik1_ka": item.ik1_ka,
        "drop": item.drop,
        "switch": item.switch,
        "worst": _demand(item.worst),
        "demands": {mode.value: _demand(d) for mode, d in item.demands.items()},
    }


def _line(item: LineResult) -> dict[str, Any]:
    c, d = item.choice, item.choice.device
    extras = [f"{d.rcd_ma} мА"] if d.rcd_ma else []
    extras += ["УЗДП"] if d.arc else []
    return {
        "board": item.board_id,
        "number": item.number,
        "phase": item.phase,
        "p": item.p_kw,
        "cos": item.cos,
        "current": item.current_a,
        "drop": item.drop_total,
        "ik1": c.ik1_end_a,
        "device": f"{d.series} {d.label}",
        "extras": ", ".join(extras),
        "rated": d.rated_a,
        "cable": f"{c.cable.brand} {c.cable.size}",
        "mm2": c.cable.mm2,
        "decided_by": c.decided_by,
        "manual": c.manual,
        "options": c.options,
        "conditions": [
            {
                "title": x.title,
                "value": x.value,
                "limit": x.limit,
                "unit": x.unit,
                "at_most": x.at_most,
                "ok": x.ok,
                "margin": x.margin_percent,
                "source": x.source,
            }
            for x in c.conditions
        ],
    }


def _issue(issue: Issue) -> dict[str, Any]:
    return {
        "level": issue.level,
        "title": issue.title,
        "detail": issue.detail,
        "norm": issue.norm,
        "board": issue.board_id,
        "line": issue.line_id,
    }
