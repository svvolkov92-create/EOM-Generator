"""Содержание табличных документов. Одни и те же строки идут на экран, в XLSX и в DOCX."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from eom_core.calc import LineResult, Result
from eom_core.model import Board, Line, Mode, Phase
from eom_core.protocol import num
from eom_core.tables import table

MODES = {Mode.NORMAL: "Рабочий", Mode.ONE_INPUT: "Один ввод", Mode.FIRE: "Пожар"}

Cell = str | float


@dataclass(frozen=True, slots=True)
class Table:
    id: str
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    note: str = ""


def build(result: Result) -> list[Table]:
    return [loads(result), faults(result), journal(result), specification(result)]


def _designation(result: Result, item: LineResult) -> str:
    return f"{result.tree.boards[item.board_id].name}-{item.number}"


def _target(result: Result, item: LineResult) -> str:
    return result.tree.boards[item.line.board_id].name if item.line.board_id else item.line.name


def route_text(line: Line) -> str:
    """Участки трассы: «лоток — 10 м; труба гофр. ПВХ Ø25 — 50 м»."""
    if len(line.route) == 1:
        return line.route[0].title
    return "; ".join(f"{s.title} — {num(s.length_m, 1)} м" for s in line.route)


def _count(result: Result, item: LineResult) -> int:
    """Сколько таких линий в объекте: типовой этаж повторяется на каждом щите стояка."""
    return result.tree.copies(result.tree.boards[item.board_id])


def _order(result: Result) -> list[LineResult]:
    return [result.lines[line.id] for board in result.tree.ordered for line in board.lines]


def loads(result: Result) -> Table:
    rows: list[tuple[Cell, ...]] = []
    for board in result.tree.ordered:
        for mode, demand in result.boards[board.id].demands.items():
            prefix = (board.name, MODES[mode])
            for r in demand.rows:
                rows.append((*prefix, r.title, r.qty, r.installed_kw, r.k, r.p_kw, r.q_kvar, "", "", r.source))
            total = (demand.installed_kw, demand.p_kw / demand.installed_kw if demand.installed_kw else 0.0, demand.p_kw, demand.q_kvar)
            idle = f"не учтено {num(demand.idle_kw)} кВт (п. 7.1.9)" if demand.idle_kw else ""
            rows.append((*prefix, "ИТОГО", "", *total, demand.s_kva, demand.current_a, idle))
    columns = ("Щит", "Режим", "Группа", "Кол.", "Ру, кВт", "Кс", "Рр, кВт", "Qр, квар", "Sр, кВА", "Iр, А", "Источник")
    return Table("loads", "Таблица нагрузок", columns, tuple(rows))


def faults(result: Result) -> Table:
    rows: list[tuple[Cell, ...]] = []
    for item in _order(result):
        c, d = item.choice, item.choice.device
        margin = min(c.conditions, key=lambda x: x.margin_percent)
        rows.append(
            (
                _designation(result, item),
                _target(result, item),
                f"{d.series} {d.label}",
                item.current_a,
                c.ampacity_a,
                c.ik3_start_ka,
                d.icu_ka,
                c.ik1_end_max_a,
                c.ik1_end_a,
                d.trip_high_a,
                item.drop_total,
                margin.title,
                margin.margin_percent,
            )
        )
    columns = (
        "Линия",
        "Потребитель",
        "Аппарат",
        "Iр, А",
        "Iдоп, А",
        "Iк3 в начале, кА",
        "Icu, кА",
        "Iк1 max в конце, А",
        "Iк1 min в конце, А",
        "Нужно для отключения, А",
        "ΔU от ВРУ, %",
        "Самое жёсткое условие",
        "Запас, %",
    )
    return Table("faults", "Токи КЗ и проверка защиты", columns, tuple(rows))


def journal(result: Result) -> Table:
    spare = 1 + result.project.settings.cable_spare / 100
    rows: list[tuple[Cell, ...]] = []
    for item in _order(result):
        cable = item.choice.cable
        copies = 2 if item.line.reserved else 1
        same = _count(result, item)
        for copy in range(copies):
            suffix = f".{copy + 1}" if copies > 1 else ""
            start = f"{result.tree.boards[item.board_id].name}, QF{item.number}" + (f", ввод {copy + 1}" if copies > 1 else "")
            rows.append(
                (
                    _designation(result, item) + suffix,
                    start,
                    _target(result, item),
                    route_text(item.line),
                    cable.brand,
                    cable.size,
                    same,
                    item.line.length_m,
                    math.ceil(item.line.length_m * same * spare - 1e-9),
                    "",
                    "",
                    "",
                )
            )
    columns = (
        "Обозначение кабеля",
        "Начало",
        "Конец",
        "Участок трассы",
        "Марка",
        "Кол., число и сечение жил",
        "Линий",
        "Длина одной, м",
        "Всего с запасом, м",
        "Проложен: марка",
        "Проложен: сечение",
        "Проложен: длина, м",
    )
    return Table("journal", "Кабельный журнал", columns, tuple(rows))


def specification(result: Result) -> Table:
    """Форма 1 ГОСТ 21.110: одинаковые позиции суммируются, места перечислены в примечании."""
    groups: dict[str, dict[tuple[str, str, str], tuple[float, list[str]]]] = {
        name: defaultdict(lambda: (0.0, [])) for name in ("Щиты", "Аппараты защиты и управления", "Приборы учёта", "Кабели", "Трубы")
    }

    def add(group: str, name: str, mark: str, unit: str, count: float, place: str) -> None:
        amount, places = groups[group][(name, mark, unit)]
        groups[group][(name, mark, unit)] = (amount + count, places if place in places else [*places, place])

    _add_boards(result, add)
    for item in _order(result):
        _add_line(result, item, add)
    rows: list[tuple[Cell, ...]] = []
    spare = 1 + result.project.settings.cable_spare / 100
    for group, items in groups.items():
        if not items:
            continue
        rows.append(("", group, "", "", "", "", "", "", ""))
        for (name, mark, unit), (amount, places) in sorted(items.items()):
            note = ", ".join(places)
            if unit == "м":
                note = f"по расчёту {num(amount, 1)} м; {note}"
                amount = math.ceil(amount * spare - 1e-9)
            rows.append(("", name, mark, "", "", unit, amount, "", note))
    columns = ("Поз.", "Наименование и техническая характеристика", "Тип, марка", "Код", "Изготовитель", "Ед. изм.", "Кол.", "Масса ед., кг", "Примечание")
    note = f"Длины кабелей — с запасом {num(result.project.settings.cable_spare)} %, расчётная длина указана в примечании."
    return Table("spec", "Спецификация оборудования, изделий и материалов", columns, tuple(rows), note)


def _add_line(result: Result, item: LineResult, add) -> None:  # type: ignore[no-untyped-def]
    place = _designation(result, item)
    d, cable = item.choice.device, item.choice.cable
    same = _count(result, item)
    copies = same * (2 if item.line.reserved else 1)
    if d.rcd_ma and not d.rcd_series:
        name = f"Автоматический выключатель дифференциального тока {d.label}, {d.rcd_ma} мА, тип А, {num(d.icu_ka)} кА"
    else:
        name = f"Выключатель автоматический {d.label}, {num(d.icu_ka)} кА"
    add("Аппараты защиты и управления", name, d.series, "шт.", copies, place)
    if d.rcd_series:
        poles = 4 if d.poles == 3 else 2
        add("Аппараты защиты и управления", f"Выключатель дифференциального тока {poles}P, {d.rcd_ma} мА, тип А", d.rcd_series, "шт.", same, place)
    if d.arc:
        add("Аппараты защиты и управления", f"Устройство защиты от дугового пробоя, {d.rated_a} А", "УЗДП", "шт.", same, place)
    length = item.line.length_m * cable.parallel * copies
    single = f"{cable.cores}×{cable.mm2:g}".replace(".", ",")
    add("Кабели", f"Кабель силовой {single} мм², 0,66/1 кВ", cable.brand, "м", length, place)
    for part in item.line.route:
        if table("cables_50571")["ways"][part.way.value]["pipe"] and part.length_m:
            add("Трубы", part.title[:1].upper() + part.title[1:], "", "м", part.length_m * cable.parallel * copies, place)


def _add_boards(result: Result, add) -> None:  # type: ignore[no-untyped-def]
    for board in result.tree.ordered:
        item = result.boards[board.id]
        apparatus = "Аппараты защиты и управления"
        if item.depth == 0:
            add("Щиты", f"Вводно-распределительное устройство {board.name}, вводов: {len(result.inputs)}", "по опросному листу", "шт.", 1, board.name)
            for entry in result.inputs:
                add(apparatus, f"Выключатель автоматический вводной, {entry.breaker}", entry.breaker.split()[0], "шт.", 1, board.name)
                add(apparatus, f"Переключатель вводов {entry.switch_a} А", "по опросному листу", "шт.", 1, board.name)
                add("Приборы учёта", f"Счётчик трёхфазный, {entry.transformer}", "по ТУ", "шт.", 1, board.name)
            continue
        if board.floors:
            _add_floor_boards(board, add)
            continue
        slots = _modules(result, board.id)
        add("Щиты", f"Щит распределительный {board.name}, не менее {slots} модулей", "по опросному листу", "шт.", 1, board.name)
        poles = "3P" if item.phase is Phase.ABC else "2P"
        add(apparatus, f"Выключатель нагрузки {poles}, {item.switch}", item.switch.split()[0], "шт.", 1, board.name)
        if result.tree.feeder[board.id][1].reserved:
            add("Щиты", f"Шкаф АВР для {board.name}", "по опросному листу", "шт.", 1, board.name)


def _add_floor_boards(board: Board, add) -> None:  # type: ignore[no-untyped-def]
    flats, count = len(board.lines), len(board.floors)
    place = ", ".join(f.name for f in board.floors)
    three = board.lines[0].phase is Phase.ABC if board.lines else False
    add("Щиты", f"Щит этажный на {flats} кв., с отсеками учёта и связи", "по опросному листу", "шт.", count, place)
    add("Аппараты защиты и управления", f"Выключатель нагрузки {'3P' if three else '2P'} 63 А, до счётчика", "ВН-32", "шт.", flats * count, place)
    meter = "Счётчик трёхфазный прямого включения, 3×230/400 В, 5(80) А" if three else "Счётчик однофазный 230 В, 5(80) А"
    add("Приборы учёта", meter, "по ТУ", "шт.", flats * count, place)


def _modules(result: Result, board_id: str) -> int:
    """Число модулей с резервом: УЗДП и ВДТ занимают свои места."""
    used = 3
    for line in result.tree.boards[board_id].lines:
        device = result.lines[line.id].choice.device
        used += device.poles + (2 if device.rcd_series else 0) + (2 if device.arc else 0)
    return math.ceil(used * (1 + result.project.settings.spare_slots / 100))
