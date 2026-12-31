"""Каталог аппаратов отдела: шаблон Excel и загрузка серий."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import ValidationError

from eom_core import catalog
from eom_core.model import OwnSeries, Project

from . import excel
from .excel import number, plain, put
from .files import FileProblem, describe

SHEET = "Аппараты"
MAX_ROWS = 200
KINDS = {"modular": "Модульный автомат", "moulded": "Силовой автомат", "rcbo": "Дифавтомат", "switch": "Выключатель нагрузки"}
# Поле, заголовок, начало заголовка для узнавания, пояснение, обязательна ли
COLUMNS: tuple[tuple[str, str, str, str, bool], ...] = (
    ("name", "Серия", "серия", "Как в каталоге. Название не должно повторять серию из программы", True),
    ("maker", "Изготовитель", "изготов", "EKF, КЭАЗ, Systeme Electric", True),
    ("kind", "Вид", "вид", "Из списка", True),
    ("rated", "Номиналы, А", "номинал", "Через точку с запятой: 6; 10; 16; 20; 25", True),
    ("curves", "Характеристики", "характер", "B; C; D. Для модульных и дифавтоматов обязательно, у остальных пусто", False),
    ("icu_ka", "Отключающая способность, кА", "отключ", "При 400 В. У выключателя нагрузки пусто", False),
    ("trip_low", "Мгновенно от, ×Iн", "мгновенно от", "Для силовых: нижняя граница расцепителя. Уставка 10 с допуском 20 % — это 8", False),
    ("trip_high", "Мгновенно до, ×Iн", "мгновенно до", "Для силовых: верхняя граница. Уставка 10 с допуском 20 % — это 12", False),
    ("code", "Правило кода заказа", "правило", "Например mcb4763-{полюса}-{номинал}{хар}. {номинал3} — с нулями впереди: 016", False),
    ("source", "Источник", "источник", "Каталог, год, страница. Без него программа будет предупреждать", False),
)


def template(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    notes = book.create_sheet("Как заполнять")
    for index, (_, title, _, hint, required) in enumerate(COLUMNS, 1):
        cell = sheet.cell(1, index, title + (" *" if required else ""))
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[get_column_letter(index)].width = 24
        for column, text in enumerate((title, "обязательно" if required else "", hint), 1):
            put(notes.cell(index, column), text)
    sheet.freeze_panes = "A2"
    for column, width in ((1, 30), (2, 14), (3, 90)):
        notes.column_dimensions[get_column_letter(column)].width = width
    rule = DataValidation(type="list", formula1=f'"{",".join(KINDS.values())}"', allow_blank=True, showErrorMessage=True)
    letter = get_column_letter([c[0] for c in COLUMNS].index("kind") + 1)
    rule.add(f"{letter}2:{letter}{MAX_ROWS}")
    sheet.add_data_validation(rule)
    book.save(path)


def load(project: Project, path: str) -> tuple[Project, list[dict[str, Any]]]:
    """Серии из файла добавляются к каталогу проекта, одноимённые заменяются. Прежний проект не меняется."""
    rows = excel.read(path, SHEET, _rows)
    builtin = {s.name.casefold() for s in catalog.builtin()}
    own = {s.name.casefold(): s for s in project.catalog}
    before, seen = set(own), set[str]()
    report = []
    for row, raw in rows:
        name = " ".join(plain(raw.get("name")).split())
        problems: list[str] = []
        fields = _fields(raw, problems)
        key = name.casefold()
        if key in builtin:
            problems.append("Серия: такая уже есть в программе")
        if key and key in seen:
            problems.append("Серия: повтор в файле")
        seen.add(key)
        if not problems:
            try:
                own[key] = OwnSeries.model_validate({**fields, "name": name})
            except ValidationError as exc:
                problems.append(describe(exc))
        status = "error" if problems else "same" if key in before and own[key] in project.catalog else "changed" if key in before else "new"
        report.append({"row": row, "status": status, "name": name, "maker": plain(raw.get("maker")), "problems": problems})
    copy = project.model_copy(deep=True)
    copy.catalog = list(own.values())
    return Project.model_validate(copy.model_dump()), report


def _rows(sheet: Any) -> list[tuple[int, dict[str, Any]]]:
    places: dict[str, int] = {}
    found: list[tuple[int, dict[str, Any]]] = []
    for index, cells in enumerate(sheet.iter_rows(values_only=True, max_col=40, max_row=2000), 1):
        if not places:
            places = _header(cells)
            if not places and index >= 20:
                break
            continue
        raw = {name: cells[i] if i < len(cells) else None for name, i in places.items()}
        if any(plain(v) for v in raw.values()):
            found.append((index, raw))
        if len(found) > MAX_ROWS:
            raise FileProblem(f"В таблице больше {MAX_ROWS} серий. Разделите файл.")
    if not places:
        needed = ", ".join(f"«{title}»" for _, title, _, _, required in COLUMNS if required)
        raise FileProblem(f"Не найдена строка заголовков. Нужны графы: {needed}. Возьмите шаблон.")
    return found


def _header(cells: tuple[Any, ...]) -> dict[str, int]:
    places: dict[str, int] = {}
    for index, cell in enumerate(cells):
        title = plain(cell).lower()
        for name, _, mark, _, _ in COLUMNS:
            if title.startswith(mark):
                places.setdefault(name, index)
                break
    return places if {c[0] for c in COLUMNS if c[4]} <= places.keys() else {}


def _fields(raw: dict[str, Any], problems: list[str]) -> dict[str, Any]:
    titles = {c[0]: c[1] for c in COLUMNS}
    fields: dict[str, Any] = {name: plain(raw.get(name)) for name in ("maker", "code", "source")}
    for name in (c[0] for c in COLUMNS if c[4]):
        if not plain(raw.get(name)):
            problems.append(f"{titles[name]}: не заполнено")
    kind = plain(raw.get("kind")).lower()
    fields["kind"] = next((key for key, title in KINDS.items() if title.lower() == kind), "")
    if kind and not fields["kind"]:
        problems.append(f"Вид: «{plain(raw.get('kind'))}» нет в списке")
    # Запятая — разделитель списка, а не дробь: номиналы автоматов целые.
    parts = [x for x in re.split(r"[;,\s]+", plain(raw.get("rated"))) if x]
    if all(x.isdecimal() and len(x) <= 4 for x in parts):
        fields["rated"] = [int(x) for x in parts]
    else:
        problems.append("Номиналы, А: нужны целые числа через точку с запятой")
    curves = plain(raw.get("curves")).upper().translate(str.maketrans("ВС", "BC"))  # кириллица вместо латиницы
    fields["curves"] = [x for x in re.split(r"[;,\s]+", curves) if x]
    for name in ("icu_ka", "trip_low", "trip_high"):
        try:
            value = number(raw.get(name))
        except ValueError:
            problems.append(f"{titles[name]}: «{plain(raw.get(name))}» — не число")
            continue
        if value is not None:
            fields[name] = value
    return fields
