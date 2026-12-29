"""Загрузка нагрузок из Excel: шаблон, разбор и сравнение с проектом.

Файл приходит от смежника, поэтому ему не верим: размер ограничен, формулы не выполняются,
каждая строка проверяется отдельно и ошибка называет строку, графу и причину.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import ValidationError

from eom_core.loads import power_kw
from eom_core.model import Board, Kind, Line, Load, Phase, Project, Segment
from eom_core.protocol import num

from .files import FileProblem, checked, describe

MAX_BYTES = 10 * 1024 * 1024
MAX_UNPACKED = 100 * 1024 * 1024
MAX_ROWS = 2000
MAX_BLANK = 50  # столько пустых строк подряд — конец таблицы
SHEET = "Нагрузки"
KINDS = {
    Kind.LIGHT: ("Освещение", "свет"),
    Kind.EMERGENCY: ("Аварийное освещение", "эвакуационное освещение"),
    Kind.SOCKET: ("Розетки", "розетка"),
    Kind.CLEANING: ("Уборочные машины",),
    Kind.MOTOR: ("Насос, вентилятор", "насос", "вентилятор", "двигатель", "кондиционер"),
    Kind.LIFT: ("Лифт", "подъёмник"),
    Kind.HEAT: ("Электронагрев", "нагреватель", "завеса", "конвектор"),
    Kind.COOKER: ("Электроплита", "плита"),
    Kind.FIRE: ("Противопожарное устройство", "дымоудаление", "подпор"),
    Kind.BUILTIN: ("Встроенное помещение",),
    Kind.OTHER: ("Прочее", "шкаф", "щит автоматики"),
}
# Поле, заголовок графы, слова для узнавания, пояснение, обязательна ли
COLUMNS: tuple[tuple[str, str, tuple[str, ...], str, bool], ...] = (
    ("position", "Позиция", ("позиц", "поз."), "Обозначение по заданию: В1, П2, К1. По нему узнаются строки при повторной загрузке", False),
    ("name", "Наименование", ("наименование", "потребитель"), "Что питаем", True),
    ("board", "Щит", ("щит",), "Обозначение щита, как в проекте", True),
    ("kind", "Вид нагрузки", ("вид",), "Из списка", True),
    ("qty", "Количество", ("кол",), "Пусто — 1", False),
    ("unit_kw", "Мощность одного, кВт", ("мощность одного", "мощность, ", "рном"), "Потребляемая из сети", True),
    ("phases", "Фаз", ("фаз",), "1 или 3. Пусто — 1 до 3 кВт, дальше 3", False),
    ("cos", "cos φ", ("cos",), "Пусто — по СП 256", False),
    ("start_ratio", "Кратность пуска", ("кратность", "пуск"), "Для двигателей. Пусто — 7", False),
    ("fire_safety", "СПЗ", ("спз",), "да, если работает при пожаре", False),
    ("off_in_fire", "Отключать при пожаре", ("отключ",), "да, если отключается по сигналу о пожаре", False),
    ("reserve", "Резервный", ("резерв",), "да, если включается вместо рабочего", False),
    ("length_m", "Длина линии, м", ("длина",), "Можно задать потом", False),
    ("level", "Этаж", ("этаж", "отметка"), "Где стоит", False),
)
YES, NO = {"да", "1", "+", "true", "yes"}, {"", "нет", "0", "-", "false", "no"}


@dataclass(slots=True)
class Entry:
    """Строка файла после разбора."""

    row: int
    values: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def template(project: Project, path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    for index, (_, title, _, hint, required) in enumerate(COLUMNS, 1):
        cell = sheet.cell(1, index, title + (" *" if required else ""))
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[get_column_letter(index)].width = max(12, len(title) * 1.1)
        if len(hint) > 40:
            sheet.column_dimensions[get_column_letter(index)].width = 22
    sheet.freeze_panes = "A2"
    notes = book.create_sheet("Как заполнять")
    for row, (_, title, _, hint, required) in enumerate(COLUMNS, 1):
        for column, text in enumerate((title, "обязательно" if required else "", hint), 1):
            _put(notes.cell(row, column), text)
    _put(notes.cell(len(COLUMNS) + 2, 1), "Виды нагрузки")
    _put(notes.cell(len(COLUMNS) + 2, 2), "Щиты проекта")
    first = len(COLUMNS) + 3
    kinds = [names[0] for names in KINDS.values()]
    boards = [b.name for b in project.boards if _holds(b)]
    for column, names in ((1, kinds), (2, boards)):
        for offset, text in enumerate(names):
            _put(notes.cell(first + offset, column), text)
    for column, width in ((1, 30), (2, 30), (3, 80)):
        notes.column_dimensions[get_column_letter(column)].width = width
    fields = [c[0] for c in COLUMNS]
    for name, source, count, strict in (("kind", "A", len(kinds), True), ("board", "B", len(boards), False)):
        rule = DataValidation(
            type="list", formula1=f"'Как заполнять'!${source}${first}:${source}${first + count - 1}", allow_blank=True, showErrorMessage=strict
        )
        letter = get_column_letter(fields.index(name) + 1)
        rule.add(f"{letter}2:{letter}{MAX_ROWS}")
        sheet.add_data_validation(rule)
    book.save(path)


def _put(cell: Any, text: str) -> None:
    cell.value = text
    cell.data_type = "s"  # «=…» из названия щита не должно стать формулой


def _holds(board: Board) -> bool:
    return not board.floors and board.role != "flat"


# --- чтение ---------------------------------------------------------------------------------------------------------


def read(path: str) -> list[Entry]:
    target = checked(path, ".xlsx")
    try:
        if target.stat().st_size > MAX_BYTES:
            raise FileProblem("Файл больше 10 МБ, это не похоже на таблицу нагрузок.")
        with zipfile.ZipFile(target) as archive:
            if sum(x.file_size for x in archive.infolist()) > MAX_UNPACKED:
                raise FileProblem("Файл распаковывается больше чем в 100 МБ, загрузка остановлена.")
        book = load_workbook(target, read_only=True, data_only=True)
    except OSError as exc:
        raise FileProblem(f"Файл не читается: {exc.strerror or 'ошибка чтения'}. Возможно, он открыт в Excel.") from exc
    except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        raise FileProblem("Файл не похож на таблицу Excel. Сохраните его как .xlsx.") from exc
    try:
        sheet = book[SHEET] if SHEET in book.sheetnames else book.worksheets[0]
        return _entries(sheet)
    except FileProblem:
        raise
    except Exception as exc:  # повреждённая разметка внутри архива проявляется только при чтении строк
        raise FileProblem("Таблица внутри файла повреждена. Откройте её в Excel и сохраните заново.") from exc
    finally:
        book.close()


def _entries(sheet: Any) -> list[Entry]:
    places: dict[str, int] = {}
    scale = 1.0
    found: list[Entry] = []
    blank = 0
    for number, cells in enumerate(sheet.iter_rows(values_only=True, max_col=60), 1):
        if not places:
            places, scale = _header(cells)
            if not places and number >= 20:
                break
            continue
        values = {name: cells[index] if index < len(cells) else None for name, index in places.items()}
        if all(_text(v) == "" for v in values.values()):
            blank += 1
            if blank > MAX_BLANK:
                break
            continue
        blank = 0
        if len(found) == MAX_ROWS:
            raise FileProblem(f"В таблице больше {MAX_ROWS} строк. Разделите файл.")
        found.append(_entry(number, values, scale))
    if not places:
        missing = ", ".join(f"«{title}»" for _, title, _, _, required in COLUMNS if required)
        raise FileProblem(f"Не найдена строка заголовков. Нужны графы: {missing}. Возьмите шаблон.")
    return found


def _header(cells: tuple[Any, ...]) -> tuple[dict[str, int], float]:
    places: dict[str, int] = {}
    scale = 1.0
    for index, cell in enumerate(cells):
        text = _text(cell).lower()
        if not text:
            continue
        for name, title, marks, _, _ in COLUMNS:
            if name in places or not (text.startswith(title.lower()) or any(text.startswith(m) for m in marks)):
                continue
            places[name] = index
            if name == "unit_kw" and "квт" not in text and "вт" in text:
                scale = 0.001
            break
    required = {name for name, _, _, _, needed in COLUMNS if needed}
    return (places, scale) if required <= places.keys() else ({}, 1.0)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _entry(row: int, raw: dict[str, Any], scale: float) -> Entry:
    entry = Entry(row)
    for name in ("position", "name", "board", "level"):
        entry.values[name] = " ".join(_text(raw.get(name)).split())
    for name in ("name", "board"):
        if not entry.values[name]:
            _problem(entry, name, "не заполнено")
    entry.values["kind"] = _kind(_text(raw.get("kind")))
    if entry.values["kind"] is None:
        _problem(entry, "kind", f"«{_text(raw.get('kind'))}» нет в списке" if _text(raw.get("kind")) else "не заполнено")
    _read_numbers(entry, raw, scale)
    for name in ("fire_safety", "off_in_fire", "reserve"):
        text = _text(raw.get(name)).lower()
        entry.values[name] = text in YES
        if text not in YES | NO:
            _problem(entry, name, f"«{text}» — ответьте да или нет")
    return entry


def _problem(entry: Entry, name: str, reason: str) -> None:
    title = next(title for field_name, title, *_ in COLUMNS if field_name == name)
    entry.problems.append(f"{title}: {reason}")


def _read_numbers(entry: Entry, raw: dict[str, Any], scale: float) -> None:
    for name in ("qty", "unit_kw", "phases", "cos", "start_ratio", "length_m"):
        try:
            entry.values[name] = _number(raw.get(name))
        except ValueError:
            entry.values[name] = None
            _problem(entry, name, f"«{_text(raw.get(name))}» — не число")
    power, qty = entry.values["unit_kw"], entry.values["qty"]
    if power is not None:
        entry.values["unit_kw"] = power * scale
    elif not _text(raw.get("unit_kw")):
        _problem(entry, "unit_kw", "не заполнено")
    if entry.values["phases"] not in (None, 1, 3):
        _problem(entry, "phases", "должно быть 1 или 3")
    if qty is not None and qty != int(qty):
        _problem(entry, "qty", "должно быть целым")


def _number(value: Any) -> float | None:
    text = _text(value).replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if isinstance(value, bool):
        raise ValueError
    number = float(text) if text else None
    if number is not None and not abs(number) < 1e9:  # и бесконечность, и NaN
        raise ValueError
    return number


def _kind(text: str) -> Kind | None:
    wanted = text.lower()
    if not wanted:
        return None
    for kind, names in KINDS.items():
        if wanted == names[0].lower():
            return kind
    return next((kind for kind, names in KINDS.items() if any(wanted.startswith(n.lower()) for n in names)), None)


# --- сравнение с проектом -------------------------------------------------------------------------------------------


@dataclass(slots=True)
class Intake:
    """Что изменится в проекте."""

    project: Project
    rows: list[dict[str, Any]]
    removed: list[str]
    boards: list[str]


def plan(project: Project, entries: list[Entry], source: str, file_name: str, today: date, *, create_boards: bool, drop_missing: bool) -> Intake:
    """Новый проект с нагрузками из файла. Прежний не меняется.

    Строки одного раздела узнаются по позиции, без позиции — по щиту и названию.
    Решения инженера (кабель, автомат, прокладка) у изменённых строк сохраняются.
    """
    copy = project.model_copy(deep=True)
    boards = {b.name.casefold(): b for b in copy.boards if _holds(b)}
    known = _known(copy, source)
    origin = f"{source}: {file_name}, {today:%d.%m.%Y}"
    rows: list[dict[str, Any]] = []
    created: list[str] = []
    used: set[str] = set()
    for entry in entries:
        board = boards.get(entry.values["board"].casefold()) if entry.values["board"] else None
        if board is None and entry.values["board"] and not entry.problems and create_boards:
            try:
                board = _new_board(copy, entry.values["board"])
                boards[board.name.casefold()] = board
                created.append(board.name)
            except ValidationError as exc:
                entry.problems.append(f"Щит: {describe(exc)}")
        elif board is None and entry.values["board"]:
            entry.problems.append(f"Щит: «{entry.values['board']}» нет в проекте")
        key = _key(entry.values["position"], entry.values["board"], entry.values["name"])
        if key in used:
            entry.problems.append("Повтор: такая позиция уже была в файле")
        used.add(key)
        old = known.get(key)
        status, changes = "error", list[str]()
        if board is not None and not entry.problems:
            try:
                status, changes = _apply(copy, board, old, entry, origin)
            except ValidationError as exc:
                entry.problems.append(describe(exc))
        rows.append(
            {
                "row": entry.row,
                "status": "error" if entry.problems else status,
                "position": entry.values["position"],
                "name": entry.values["name"],
                "board": entry.values["board"],
                "changes": changes,
                "problems": entry.problems,
            }
        )
    missing = [(b, x) for b, x in ((b, x) for b in copy.boards for x in b.lines) if _section(x) == source and _line_key(b, x) in known.keys() - used]
    if drop_missing:
        for board, line in missing:
            board.lines.remove(line)
    names = [f"{x.position or x.name} ({b.name})" for b, x in missing]
    return Intake(Project.model_validate(copy.model_dump()), rows, names, created)


def _section(line: Line) -> str:
    return line.origin.split(":")[0]


def _key(position: str, board: str, name: str) -> str:
    return f"p:{position.casefold()}" if position else f"n:{board.casefold()}|{name.casefold()}"


def _line_key(board: Board, line: Line) -> str:
    return _key(line.position, board.name, line.name)


def _known(project: Project, source: str) -> dict[str, tuple[Board, Line]]:
    """Линии этого раздела; введённые вручную узнаются, если совпала позиция."""
    found: dict[str, tuple[Board, Line]] = {}
    for own in (False, True):
        for board in project.boards:
            for line in board.lines:
                if line.load is not None and line.load.kind is not Kind.FLATS and (_section(line) == source if own else not line.origin):
                    found[_line_key(board, line)] = (board, line)
    return found


def _apply(project: Project, board: Board, old: tuple[Board, Line] | None, entry: Entry, origin: str) -> tuple[str, list[str]]:
    v = entry.values
    base = old[1].load.model_dump() if old and old[1].load else {}
    fields = {
        "kind": v["kind"],
        "qty": int(v["qty"] or 1),
        "unit_kw": v["unit_kw"],
        "cos": v["cos"],
        "start_ratio": v["start_ratio"] or base.get("start_ratio", 7),
    }
    flags = {name: v[name] for name in ("fire_safety", "off_in_fire", "reserve")}
    if base.get("kind") != v["kind"]:
        base = {}
    load = Load.model_validate({**base, **fields, **flags})
    three = v["phases"] == 3 or (v["phases"] is None and (old[1].phase is Phase.ABC if old else v["unit_kw"] > 3))
    if old is None:
        phase = Phase.ABC if three else _lightest(board)
        line = Line(id=_free_id(project), name=v["name"], load=load, phase=phase, route=[Segment(length_m=v["length_m"] or 0)])
        line.position, line.level, line.origin = v["position"], v["level"], origin
        board.lines.append(line)
        return "new", []
    place, line = old
    changes = _changes(place, board, line, load, v)
    line.load, line.name, line.origin = load, v["name"], origin
    if three != (line.phase is Phase.ABC):
        line.phase = Phase.ABC if three else _lightest(board)
        changes.append(f"фаз: {3 if three else 1}")
    if v["level"]:
        line.level = v["level"]
    if v["length_m"] is not None and len(line.route) == 1 and line.route[0].length_m != v["length_m"]:
        changes.append(f"длина {num(line.route[0].length_m, 1)} → {num(v['length_m'], 1)} м")
        line.moment_length_m = None
        line.route[0].length_m = v["length_m"]
    if place is not board:
        place.lines.remove(line)
        line.section = 1
        board.lines.append(line)
    return ("changed" if changes else "same"), changes


def _changes(place: Board, board: Board, line: Line, load: Load, values: dict[str, Any]) -> list[str]:
    old = line.load
    if old is None:
        return []
    before, after = power_kw(old), power_kw(load)
    checks = [
        (place is not board, f"щит {place.name} → {board.name}"),
        (line.name != values["name"], f"название «{line.name}» → «{values['name']}»"),
        (abs(before - after) > 1e-6, f"мощность {num(before, 3)} → {num(after, 3)} кВт"),
        (old.qty != load.qty, f"количество {old.qty} → {load.qty}"),
        (old.kind is not load.kind, f"вид: {KINDS[load.kind][0].lower()}"),
        (old.cos != load.cos, f"cos φ: {num(load.cos) if load.cos else 'по СП 256'}"),
        (old.start_ratio != load.start_ratio, f"кратность пуска {num(load.start_ratio)}"),
        (bool(values["level"]) and line.level != values["level"], f"этаж: {values['level']}"),
    ]
    flags = (("fire_safety", "СПЗ"), ("off_in_fire", "отключать при пожаре"), ("reserve", "резервный"))
    checks += [(getattr(old, name) != getattr(load, name), f"{title}: {'да' if getattr(load, name) else 'нет'}") for name, title in flags]
    return [text for changed, text in checks if changed]


def _lightest(board: Board) -> Phase:
    totals = {Phase.A: 0.0, Phase.B: 0.0, Phase.C: 0.0}
    for line in board.lines:
        if line.phase in totals and line.load is not None:
            totals[line.phase] += power_kw(line.load)
    return min(totals, key=lambda p: totals[p])


def _ids(project: Project) -> set[str]:
    return {b.id for b in project.boards} | {x.id for b in project.boards for x in b.lines}


def _free_id(project: Project, prefix: str = "in") -> str:
    used = _ids(project)
    number = len(used) + 1
    while f"{prefix}{number}" in used:
        number += 1
    return f"{prefix}{number}"


def _new_board(project: Project, name: str) -> Board:
    """Новый щит питается от ВРУ. Длина не задана: об этом скажет проверка."""
    board = Board(id=_free_id(project, "ib"), name=name)
    feeder = Line(id=_free_id(project, "if"), name=f"Питание щита {name}", board_id=board.id)
    project.boards.append(board)  # только когда годятся обе записи: щит без линии питания недопустим
    project.boards[0].lines.append(feeder)
    return board
