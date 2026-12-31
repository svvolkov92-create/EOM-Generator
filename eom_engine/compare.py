"""Что изменилось между двумя версиями проекта: исходные данные, результат расчёта и листы."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from eom_core.calc import LineResult, Result, calculate
from eom_core.model import Board, Bond, Extra, Line, OwnSeries, Project
from eom_core.protocol import num
from eom_docs import album
from eom_docs.sheet import Sheet
from eom_docs.tables import Table, route_text

from .files import FIELDS
from .intake import KINDS as LOADS

ADDED, REMOVED, CHANGED = "добавлено", "удалено", "изменено"
YES = {True: "да", False: "нет"}
BUILDS = {"multi": "многожильный кабель", "single": "одножильные кабели", "busbar": "шинопровод"}
LINE_FIELDS = {
    "name": "Потребитель",
    "phase": "Фаза",
    "section": "Секция шин",
    "reserved": "Два ввода через АВР",
    "ambient_c": "Температура",
    "grouped": "Кабелей рядом",
    "level": "Этаж",
    "control": "Управление",
    "control_m": "Кабель до датчика, м",
    "brand": "Заданная марка",
    "arc": "УЗДП",
    "device_a": "Заданный номинал, А",
    "cable_mm2": "Заданное сечение, мм²",
}
BOARD_FIELDS = {
    "name": "Название",
    "role": "Назначение",
    "grouped": "Кабелей рядом",
    "meter": "Счётчик на вводе",
    "tenant": "Встроенное помещение",
    "enclosure": "Корпус, IP",
}
WORDS = {
    "board": "обычный щит",
    "fire": "панель ПЭСПЗ",
    "flat": "квартирный щит",
    "own": "по своему автомату",
    "backup": "по питающему автомату",
    "known": "токи КЗ на вводе",
    "transformer": "трансформатор и кабель",
    "al": "алюминий",
    "cu": "медь",
    "photo": "фотореле",
    "sensor": "датчик движения",
    "contactor": "контактор",
}


@dataclass(frozen=True, slots=True)
class Row:
    place: str
    kind: str
    what: str
    was: str = ""
    now: str = ""


@dataclass(frozen=True, slots=True)
class Changes:
    rows: list[Row]
    sheets: list[dict[str, Any]]


def compare(old: Project, new: Project) -> Changes:
    before, after = calculate(old), calculate(new)
    rows = [*_info(old, new), *_boards(old, new), *_lines(before, after)]
    return Changes(rows, _sheets(album.drawn(before), album.drawn(after)))


def table(rows: list[Row]) -> Table:
    body = tuple((r.place, r.kind, r.what, r.was, r.now) for r in rows)
    return Table("changes", "Сравнение версий", ("Где", "Вид", "Что", "Было", "Стало"), body)


def sheet_table(sheets: list[dict[str, Any]]) -> Table:
    return Table("sheets", "Листы к перевыпуску", ("Лист", "Наименование", "Вид"), tuple((s["number"] or "", s["title"], s["kind"]) for s in sheets))


def _info(old: Project, new: Project) -> list[Row]:
    rows = []
    for title, a, b in (("Объект", old.info, new.info), ("Настройки", old.settings, new.settings), ("Питающая сеть", old.source, new.source)):
        was, now = a.model_dump(), b.model_dump()
        rows += [Row(title, CHANGED, _title(k), _text(was.get(k)), _text(now.get(k))) for k in {**was, **now} if was.get(k) != now.get(k)]
    for title, x, y in (
        ("Свои позиции спецификации", old.extras, new.extras),
        ("Уравнивание потенциалов", old.bonds, new.bonds),
        ("Каталог отдела", old.catalog, new.catalog),
    ):
        rows += _members(title, _named(x), _named(y))
    if old.supply_pe_mm2 != new.supply_pe_mm2:
        rows.append(Row("Питающая сеть", CHANGED, "PE вводного кабеля, мм²", _text(old.supply_pe_mm2), _text(new.supply_pe_mm2)))
    if old.marks != new.marks:
        rows.append(Row("Схемы", CHANGED, "Элементы, вставленные вручную", str(len(old.marks)), str(len(new.marks))))
    return rows


def _named(items: Sequence[Extra | Bond | OwnSeries]) -> dict[str, Any]:
    """По названию; у одинаковых названий — ещё и по порядку."""
    found: dict[str, Any] = {}
    for item in items:
        name, n = item.name, 1
        while name in found:
            n += 1
            name = f"{item.name} ({n})"
        found[name] = item
    return found


def _members(title: str, was: dict[str, Any], now: dict[str, Any]) -> list[Row]:
    rows = [Row(title, REMOVED, name) for name in was if name not in now]
    rows += [Row(title, ADDED, name) for name in now if name not in was]
    return rows + [Row(title, CHANGED, name) for name in now if name in was and was[name] != now[name]]


def _title(field: str) -> str:
    text = EXTRA_TITLES.get(field) or FIELDS.get(field, field)
    return text[:1].upper() + text[1:]


EXTRA_TITLES = {
    "code": "шифр",
    "stage": "стадия",
    "company": "организация",
    "author": "разработал",
    "checker": "проверил",
    "chief": "ГИП",
    "u_fault": "напряжение для токов КЗ",
    "k_flats_origin": "источник kп.к",
    "cables": "марки для подбора",
    "breakers": "серии автоматов",
    "root_breakers": "серии автоматов в ВРУ",
    "rcbo": "серия дифавтоматов",
    "switch": "серия выключателей нагрузки",
    "meters": "изготовитель счётчиков",
    "arc_protection": "УЗДП на групповых линиях",
    "selective": "подбор с селективностью",
    "burn_by": "проверка на невозгорание",
    "kind": "вид данных",
    "winding": "схема обмоток",
    "r0_mohm": "сопротивление r0",
    "x0_mohm": "сопротивление x0",
}


def _text(value: Any) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return YES[value]
    if isinstance(value, int | float):
        return num(value)
    if isinstance(value, dict):
        return "; ".join(_text(v) for v in value.values())
    if isinstance(value, list):
        return ", ".join(_text(v) for v in value)
    return WORDS.get(str(value), str(value))


def _boards(old: Project, new: Project) -> list[Row]:
    was, now = {b.id: b for b in old.boards}, {b.id: b for b in new.boards}
    rows = [Row(b.name, REMOVED, "Щит") for key, b in was.items() if key not in now]
    rows += [Row(b.name, ADDED, "Щит") for key, b in now.items() if key not in was]
    for key, board in now.items():
        if key not in was:
            continue
        other = was[key]
        for field, title in BOARD_FIELDS.items():
            a, b = getattr(other, field), getattr(board, field)
            if a != b:
                rows.append(Row(board.name, CHANGED, title, _text(a), _text(b)))
        if other.floors != board.floors:
            rows.append(Row(board.name, CHANGED, "Этажные щиты", _floors(other), _floors(board)))
    return rows


def _floors(board: Board) -> str:
    if not board.floors:
        return "—"
    return f"{len(board.floors)}: {board.floors[0].name} … {board.floors[-1].name}"


def _lines(before: Result, after: Result) -> list[Row]:
    was, now = _located(before), _located(after)
    rows = []
    for key, (board, line) in was.items():
        if key not in now:
            rows.append(Row(board.name, REMOVED, _line_name(line, before), _brief(before.lines[key])))
    for key, (board, line) in now.items():
        place = f"{board.name}, QF{board.lines.index(line) + 1}. {_line_name(line, after)}"
        if key not in was:
            rows.append(Row(place, ADDED, "Линия", "", _brief(after.lines[key])))
            continue
        other_board, other = was[key]
        if other_board.id != board.id:
            rows.append(Row(place, CHANGED, "Щит", other_board.name, board.name))
        pairs = [(title, _text(getattr(other, f)), _text(getattr(line, f))) for f, title in LINE_FIELDS.items()]
        pairs += [("Чем выполнена", BUILDS[other.build], BUILDS[line.build]), ("Нагрузка", _load(other), _load(line))]
        pairs += [("Прокладка", route_text(other), route_text(line)), ("Длина, м", num(other.length_m, 1), num(line.length_m, 1))]
        pairs += list(zip(("Рр, кВт", "Аппарат", "Кабель"), _outcome(before.lines[key]), _outcome(after.lines[key]), strict=True))
        rows += [Row(place, CHANGED, title, a, b) for title, a, b in pairs if a != b]
    return rows


def _located(result: Result) -> dict[str, tuple[Board, Line]]:
    return {x.id: (b, x) for b in result.project.boards for x in b.lines if x.id in result.lines}


def _line_name(line: Line, result: Result) -> str:
    return result.tree.boards[line.board_id].name if line.board_id else line.name


def _load(line: Line) -> str:
    if line.fixed:
        return f"задана {num(line.fixed.p_kw)} кВт: {line.fixed.reason}"
    if (load := line.load) is None:
        return "щит"
    kind = LOADS[load.kind][0].lower() if load.kind in LOADS else "квартиры"
    flags = [title for on, title in ((load.reserve, "резерв"), (load.fire_safety, "СПЗ"), (load.off_in_fire, "отключается при пожаре")) if on]
    own = [f"Кс {num(load.demand)}"] if load.demand else []
    own += [f"cos φ {num(load.cos)}"] if load.cos else []
    return ", ".join([f"{kind}, {load.qty} × {num(load.unit_kw, 3)} кВт", *own, *flags])


def _outcome(item: LineResult) -> tuple[str, str, str]:
    c = item.choice
    return num(item.p_kw), f"{c.device.series} {c.device.label}", f"{c.cable.brand} {c.cable.size}"


def _brief(item: LineResult) -> str:
    return ", ".join((f"{_outcome(item)[0]} кВт", *_outcome(item)[1:]))


def _sheets(old: list[Sheet], new: list[Sheet]) -> list[dict[str, Any]]:
    """Какие листы перевыпустить. Номера — по новому комплекту, рамка и дата в сравнение не входят."""
    was = {s.id: s for s in old}
    found = []
    for number, sheet in enumerate(new, 1):
        other = was.pop(sheet.id, None)
        if other is None or (other.title, other.format, other.items) != (sheet.title, sheet.format, sheet.items):
            found.append({"number": number, "title": sheet.title, "kind": ADDED if other is None else CHANGED})
    return found + [{"number": None, "title": s.title, "kind": REMOVED} for s in was.values()]
