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

from eom_core import __version__, bonding, guard
from eom_core import catalog as series
from eom_core.balance import balance_phases
from eom_core.calc import BoardResult, LineResult, Result, calculate
from eom_core.checks import Issue, Level, accept, check
from eom_core.floors import FloorForm, generate
from eom_core.loads import Demand
from eom_core.migrate import migrate
from eom_core.model import SECTIONS, TYPICAL, Project
from eom_core.protocol import Step
from eom_core.selection import Condition, Device, Offer, offers
from eom_core.tables import table
from eom_docs import album, curves, dxf, marks, pdf, report, svg, tables, xlsx
from eom_docs.sheet import Insert, Sheet, extent
from eom_docs.symbols import placed

from . import compare, copies, files, intake, limits, plan, shelf, starter

DOCUMENTS = {
    "dxf": "Схемы.dxf",
    "pdf": "Схемы.pdf",
    "xlsx": "Таблицы.xlsx",
    "docx": "Расчёт.docx",
    "curves": "Карты селективности.pdf",
}
MAX_RANGES = 6


class Refusal(Exception):
    """Ожидаемый отказ: текст показывается пользователю."""


class Engine:
    def __init__(self) -> None:
        self._commands: dict[str, Callable[..., Any]] = {
            "ping": self.ping,
            "example": self.example,
            "calculate": self.calculate,
            "catalog": self.catalog,
            "balance": self.balance,
            "restore": self.restore,
            "offers": self.offers,
            "floors": self.floors,
            "sheet": self.sheet,
            "curves": self.curves,
            "open": self.open,
            "save": self.save,
            "export": self.export,
            "import_template": self.import_template,
            "import_loads": self.import_loads,
            "catalog_template": self.catalog_template,
            "catalog_load": self.catalog_load,
            "compare": self.compare,
            "compare_export": self.compare_export,
            "plan_template": self.plan_template,
            "plan_read": self.plan_read,
            "templates": self.templates,
            "starter": self.starter,
            "copies": self.copies,
            "open_copy": self.open_copy,
        }
        self._sheets: dict[str, Sheet] = {}
        self._result: Result | None = None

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
            return _failure(number, "data", files.describe(exc, request.get("args", {}).get("project")))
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

    def calculate(self, project: dict[str, Any], keep: bool = True) -> dict[str, Any]:
        """keep=False — примерка: на экране остаются листы прежнего расчёта."""
        model = _model(project)
        result = calculate(model)
        sheets = album.drawn(result)
        issues = _issues(result, sheets)
        stray = marks.stray(model, sheets)
        prints = album.prints(sheets)
        sheets = album.framed(result, sheets, date.today(), draft=any(i.level is Level.ERROR for i in issues))
        if keep:
            self._sheets, self._result = {s.id: s for s in sheets}, result
        return {
            "boards": {key: _board(x) for key, x in result.boards.items()},
            "lines": {key: _line(x) | _guard(result, x) for key, x in result.lines.items()},
            "inputs": [
                {"section": x.section, "breaker": x.breaker, "switch_a": x.switch_a, "meter": x.transformer, "rated": x.device.rated_a} | _demand(x.demand)
                for x in result.inputs
            ],
            "order": [b.id for b in result.tree.ordered],
            "issues": [_issue(i) for i in issues],
            "sheets": [{"id": s.id, "title": s.title, "format": s.format, "print": prints[s.id]} for s in sheets],
            "tables": [_table(t) for t in tables.build(result)],
            "bonds": _bonds(result),
            "stray": [m.id for group in stray for m in group],
        }

    def catalog(self) -> dict[str, Any]:
        ways = {k: v for k, v in table("cables_50571")["ways"].items() if isinstance(v, dict)}
        return {
            "brands": table("cables_22483")["brands"],
            "breakers": [
                {"series": s.name, "maker": s.maker, "icu_ka": s.icu_ka, "rated": s.rated}
                for s in series.builtin()
                if s.kind in series.BREAKERS and not s.magnetic
            ],
            "single": [{"name": s.name, "maker": s.maker, "kind": s.kind} for s in series.builtin() if s.kind in ("rcbo", "switch") and s.maker != series.MAIN],
            "makers": list(dict.fromkeys(s.maker for s in series.builtin())),
            "meters": [table("devices")["meters"]["maker"]],
            "sections": list(SECTIONS),
            "ways": [{"id": key, "title": way["title"], "pipe": way["pipe"]} for key, way in ways.items()],
            "symbols": [{"id": key, "title": title, "svg": _picture(key, title)} for key, title in table("symbols")["titles"].items()],
            "usual_bonds": table("bonding")["usual"],
            "limits": limits.of_project(),
            "typical": TYPICAL,
            "skew": {k: v for k, v in table("loads_sp256")["skew"].items() if k in ("board", "feeder")},
        }

    def restore(self, project: dict[str, Any]) -> dict[str, Any]:
        """Аварийная копия могла остаться от прошлой версии программы."""
        return _dump(_model(project))

    def offers(self, project: dict[str, Any], line_id: str) -> dict[str, Any]:
        """Что можно поставить на линию вместо принятого и почему остальное не подходит."""
        model = _model(project)
        result = calculate(model)
        if line_id not in result.lines:
            raise Refusal("Такой линии нет.")
        devices, cables = offers(result.duties[line_id], model, result.lines[line_id].choice)
        return {
            "devices": [
                {"rated": o.device.rated_a, "title": ", ".join((f"{o.device.series} {o.device.label}", *_extras(o.device))), "note": o.cable.size} | _offer(o)
                for o in devices
            ],
            "cables": [{"brand": o.cable.brand, "mm2": o.cable.mm2, "title": f"{o.cable.brand} {o.cable.size}", "note": ""} | _offer(o) for o in cables],
        }

    def floors(self, project: dict[str, Any], form: dict[str, Any]) -> dict[str, Any]:
        """Стояки и этажные щиты по анкете. Сам проект не меняется: возвращается новый."""
        model = _model(project)
        try:
            made = generate(model, FloorForm.model_validate(form))
        except ValidationError:
            raise
        except ValueError as exc:
            raise Refusal(str(exc)) from exc
        known = {b.id for b in model.boards}
        added = [b for b in made.boards if b.id not in known]
        names = [f.name for b in added for f in b.floors]
        flats = sum(len(b.floors) * len(b.lines) for b in added)
        return {"project": _dump(made), "risers": len(added), "names": names, "flats": flats}

    def balance(self, project: dict[str, Any], board_id: str) -> dict[str, Any]:
        model = _model(project)
        if board_id not in {b.id for b in model.boards}:
            raise Refusal("Такого щита нет.")
        return _dump(balance_phases(model, board_id))

    def sheet(self, sheet_id: str) -> dict[str, Any]:
        found = self._sheets.get(sheet_id)
        if found is None:
            raise Refusal("Такого листа нет, пересчитайте проект.")
        return {"svg": svg.render(found), "size": found.size}

    def curves(self, line_id: str) -> dict[str, Any]:
        """Карта селективности для линии последнего расчёта."""
        if self._result is None or line_id not in self._result.lines:
            raise Refusal("Такой линии нет, пересчитайте проект.")
        found = curves.draw(self._result, self._result.lines[line_id])
        return {"svg": svg.render(found), "title": found.title}

    def open(self, path: str) -> dict[str, Any]:
        return _dump(files.load_project(path))

    def save(self, project: dict[str, Any], path: str) -> dict[str, Any]:
        model = _model(project)
        copies.keep(path)
        return {"path": str(files.save_project(model, path))}

    def copies(self, path: str) -> list[dict[str, str]]:
        """Прежние версии файла, которые программа отложила при сохранении."""
        return copies.found(path)

    def open_copy(self, path: str, name: str) -> dict[str, Any]:
        return _dump(copies.load(path, name))

    def templates(self) -> list[dict[str, Any]]:
        return starter.templates()

    def starter(self, project: dict[str, Any], form: dict[str, Any]) -> dict[str, Any]:
        """Новый объект по вопросам. Из project берутся настройки отдела и питающая сеть."""
        made = starter.build(_model(project), starter.StarterForm.model_validate(form))
        return {"project": _dump(made)} | starter.summary(made)

    def export(self, project: dict[str, Any], folder: str, kinds: list[str], draft: bool = False, sheets: list[str] | None = None) -> dict[str, Any]:
        """sheets — какие листы записать в DXF и PDF; без него — все. Номера листов остаются от полного комплекта."""
        model = _model(project)
        target = files.folder(folder)
        if not kinds or set(kinds) - DOCUMENTS.keys():
            raise Refusal("Не выбраны документы.")
        result = calculate(model)
        drawn = album.drawn(result)
        wanted = {s.id for s in drawn} if sheets is None else set(sheets)
        if wanted - {s.id for s in drawn} or (not wanted and {"dxf", "pdf"} & set(kinds)):
            raise Refusal("Листы изменились. Обновите список и отметьте их ещё раз." if wanted else "Не отмечен ни один лист.")
        issues = _issues(result, drawn)
        errors = sum(1 for i in issues if i.level is Level.ERROR)
        if errors and not draft:
            raise Refusal(f"Выпуск закрыт: ошибок проверки — {errors}. Исправьте их или выпустите черновик.")
        name = files.safe_name(model.info.code or model.info.name) + (" ЧЕРНОВИК" if errors else "")
        numbers = [i for i, s in enumerate(drawn, 1) if s.id in wanted]
        written = []
        for kind in (k for k in DOCUMENTS if k in kinds):
            title = DOCUMENTS[kind]
            if kind in ("dxf", "pdf") and len(numbers) < len(drawn):
                title = title.replace("Схемы", f"Схемы, {_ranges(numbers)}")  # неполный набор не заменяет полный
            written.append(str(self._write(kind, result, issues, target / f"{name} {title}", bool(errors), wanted)))
        return {
            "files": written,
            "draft": bool(errors),
            "at": date.today().isoformat(),
            "prints": {key: x for key, x in album.prints(drawn).items() if key in wanted} if {"dxf", "pdf"} & set(kinds) else {},
        }

    def import_template(self, project: dict[str, Any], folder: str) -> dict[str, Any]:
        model = _model(project)
        return {"path": str(_fresh(folder, "Шаблон нагрузок.xlsx", lambda p: intake.template(model, p)))}

    def import_loads(self, project: dict[str, Any], path: str, source: str, create_boards: bool = False, drop_missing: bool = False) -> dict[str, Any]:
        """Сравнение файла с проектом. Проект не меняется: возвращается новый, а решает инженер."""
        name = source.strip()
        if not name or ":" in name or len(name) > 40:
            raise Refusal("Назовите раздел коротко и без двоеточия: ОВ, ВК, ТХ.")
        model = _model(project)
        made = intake.plan(model, intake.read(path), name, Path(path).name[:100], date.today(), create_boards=create_boards, drop_missing=drop_missing)
        return {"project": _dump(made.project), "rows": made.rows, "removed": made.removed, "boards": made.boards}

    def catalog_template(self, folder: str) -> dict[str, Any]:
        return {"path": str(_fresh(folder, "Каталог аппаратов.xlsx", shelf.template))}

    def catalog_load(self, project: dict[str, Any], path: str) -> dict[str, Any]:
        """Серии из Excel. Проект не меняется: возвращается новый каталог и отчёт по строкам."""
        made, rows = shelf.load(_model(project), path)
        return {"catalog": _dump(made)["catalog"], "rows": rows}

    def compare(self, project: dict[str, Any], path: str) -> dict[str, Any]:
        """Чем открытый проект отличается от сохранённой версии."""
        found = compare.compare(files.load_project(path), _model(project))
        return _table(compare.table(found.rows)) | {"sheets": found.sheets}

    def compare_export(self, project: dict[str, Any], path: str, folder: str) -> dict[str, Any]:
        model = _model(project)
        found = compare.compare(files.load_project(path), model)
        target = files.folder(folder) / f"{files.safe_name(model.info.code or model.info.name)} Сравнение версий.xlsx"
        heading = f"{model.info.code or model.info.name}. Прежняя версия: {Path(path).name[:100]}"
        return {"path": str(files.replace(target, lambda p: xlsx.write([compare.table(found.rows), compare.sheet_table(found.sheets)], p, heading)))}

    def plan_template(self, project: dict[str, Any], folder: str) -> dict[str, Any]:
        model = _model(project)
        return {"path": str(_fresh(folder, "Слои линий.dxf", lambda p: plan.template(model, p)))}

    def plan_read(self, project: dict[str, Any], path: str, unit: str = "", extra_m: float = 0) -> dict[str, Any]:
        """Длины линий с плана. Проект не меняется: инженер сначала смотрит, что получилось."""
        if isinstance(extra_m, bool) or not isinstance(extra_m, int | float) or not 0 <= extra_m <= 100:
            raise Refusal("Добавка к длине — от 0 до 100 м.")
        return plan.read(_model(project), path, unit, extra_m)

    def _write(self, kind: str, result: Result, issues: list[Issue], path: Path, draft: bool, wanted: set[str]) -> Path:
        today = date.today()
        info = result.project.info

        def schemes() -> list[Sheet]:
            return [s for s in album.build(result, today, draft=draft) if s.id in wanted]

        writers: dict[str, Callable[[Path], None]] = {
            "dxf": lambda p: dxf.write(schemes(), p),
            "pdf": lambda p: _pdf(result, schemes(), "Схемы", p),
            "curves": lambda p: _pdf(result, album.framed(result, curves.all_sheets(result), today, draft=draft), "Карты селективности", p),
            "xlsx": lambda p: xlsx.write(tables.build(result), p, ("ЧЕРНОВИК. " if draft else "") + (info.code or info.name)),
            "docx": lambda p: report.write(result, issues, p, today),
        }
        return files.replace(path, writers[kind])


# --- представление для экрана ---------------------------------------------------------------------------------------


def _issues(result: Result, sheets: list[Sheet]) -> list[Issue]:
    return accept(result.project, [*check(result), *marks.issues(result.project, sheets)])


def _ranges(numbers: list[int]) -> str:
    """Номера листов для имени файла: «лист 3», «листы 1, 4-7»; длинный перечень сокращается до количества."""
    groups: list[list[int]] = []
    for n in numbers:
        if groups and groups[-1][-1] == n - 1:
            groups[-1].append(n)
        else:
            groups.append([n])
    if len(groups) > MAX_RANGES:
        return f"листов {len(numbers)}"
    text = ", ".join(str(g[0]) if len(g) == 1 else f"{g[0]}-{g[-1]}" for g in groups)
    return f"{'лист' if len(numbers) == 1 else 'листы'} {text}"


def _failure(number: object, kind: str, error: str) -> dict[str, Any]:
    return {"id": number, "ok": False, "kind": kind, "error": error}


def _pdf(result: Result, sheets: list[Sheet], title: str, path: Path) -> None:
    info = result.project.info
    try:
        pdf.write(sheets, path, f"{info.code} {info.name}. {title}".strip())
    except pdf.NoFont as exc:
        raise Refusal("PDF не записан: в системе нет шрифта с кириллицей. Установите ISOCPEUR или Arial.") from exc


def _fresh(folder: str, name: str, write: Callable[[Path], None]) -> Path:
    """Шаблон не записывается поверх прежнего: тот мог быть уже заполнен."""
    target = files.folder(folder) / name
    if target.exists():
        raise Refusal(f"В этой папке уже есть «{name}». Он мог быть заполнен, поэтому не заменён: выберите другую папку.")
    return files.replace(target, write)


def _model(data: object) -> Project:
    return Project.model_validate(migrate(data))


def _dump(project: Project) -> dict[str, Any]:
    return project.model_dump(mode="json")


def _table(t: tables.Table) -> dict[str, Any]:
    return {"id": t.id, "title": t.title, "columns": t.columns, "rows": t.rows, "note": t.note}


def _bonds(result: Result) -> dict[str, Any]:
    found = bonding.calculate(result)
    return {
        "pe_mm2": found.pe_mm2,
        "assumed": found.assumed,
        "conductors": [bonding.conductor(b.model_copy(update={"conductor": ""}), found) for b in result.project.bonds],
    }


def _picture(symbol: str, title: str) -> str:
    """Обозначение для палитры: квадрат 28 мм с блоком посередине."""
    x1, y1, x2, y2 = extent(placed(Insert(symbol, 0, 0)))
    return svg.icon(Insert(symbol, 14 - (x1 + x2) / 2, 14 - (y1 + y2) / 2), 28, title)


def _offer(offer: Offer) -> dict[str, Any]:
    return {"problems": offer.problems, "current": offer.current}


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


def _extras(device: Device) -> list[str]:
    """Что стоит вместе с автоматом: УЗО отдельным аппаратом, ток утечки, УЗДП."""
    rcd = f"{device.rcd_series} {device.rcd_ma} мА".strip()
    return [*([rcd] if device.rcd_ma else []), *(["УЗДП"] if device.arc else [])]


def _line(item: LineResult) -> dict[str, Any]:
    c, d = item.choice, item.choice.device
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
        "extras": ", ".join(_extras(d)),
        "rated": d.rated_a,
        "cable": f"{c.cable.brand} {c.cable.size}",
        "brand": c.cable.brand,
        "route": tables.route_text(item.line),
        "mm2": c.cable.mm2,
        "decided_by": c.decided_by,
        "manual": c.manual,
        "options": c.options,
        "conditions": [_condition(x) for x in c.conditions],
        "tight": {"title": c.tight.title, "margin": _margin(c.tight)},
    }


def _margin(x: Condition) -> float:
    return round(x.margin_percent, 6) + 0.0  # без «−0» из-за округления


def _condition(x: Condition) -> dict[str, Any]:
    return {
        "key": x.key,
        "exact": x.exact,
        "title": x.title,
        "value": x.value,
        "limit": x.limit,
        "unit": x.unit,
        "at_most": x.at_most,
        "ok": x.ok,
        "margin": _margin(x),
        "source": x.source,
    }


def _guard(result: Result, item: LineResult) -> dict[str, Any]:
    """Как аппарат уживается с соседями: выше — питающий, ниже — самый неудобный из отходящих."""
    pairs = []
    own, below = result.guards.get(item.line.id), guard.worst_below(result, item)
    if own:
        pairs.append({"with": f"{own.upper_name}: {own.upper.label}", "verdict": own.verdict, "limit": own.limit_a, "fault": own.fault_a})
    if below and (lower := result.guards.get(below.line.id)):
        name = f"{result.tree.boards[below.board_id].name}, QF{below.number}: {below.choice.device.label}"
        pairs.append({"with": name, "verdict": lower.verdict, "limit": lower.limit_a, "fault": lower.fault_a})
    return {"selectivity": pairs, "extra_conditions": [_condition(x) for x in own.conditions] if own else []}


def _issue(issue: Issue) -> dict[str, Any]:
    return {
        "code": issue.code,
        "level": issue.level,
        "title": issue.title,
        "detail": issue.detail,
        "norm": issue.norm,
        "board": issue.board_id,
        "line": issue.line_id,
        "accepted": issue.accepted,
        "before": issue.before,
    }
