"""Содержание табличных документов. Одни и те же строки идут на экран, в XLSX и в DOCX."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from eom_core import bonding, catalog
from eom_core.calc import FLAT_SWITCH_A, BoardResult, LineResult, Result, meter_model, switch
from eom_core.floors import flat_number
from eom_core.guard import Guard, Verdict
from eom_core.loads import demand as node_demand
from eom_core.model import Board, Kind, Line, Mode, Phase
from eom_core.protocol import num
from eom_core.selection import Device
from eom_core.tables import table
from eom_core.tree import Leaf

MODES = {Mode.NORMAL: "Рабочий", Mode.ONE_INPUT: "Один ввод", Mode.FIRE: "Пожар"}

Cell = str | float
VERDICTS = {Verdict.FULL: "полная", Verdict.PARTIAL: "частичная", Verdict.NONE: "нет"}
ORDER = {Verdict.FULL: 0, Verdict.PARTIAL: 1, Verdict.NONE: 2}
CONTROL_CABLE = ("КВВГнг(А)-LS", "4×1,5")


@dataclass(frozen=True, slots=True)
class Table:
    id: str
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    note: str = ""


def build(result: Result) -> list[Table]:
    return [loads(result), faults(result), selectivity(result), journal(result), specification(result)]


def short_name(board: Board) -> str:
    """Имя для подписи: у стояка — диапазон этажных щитов."""
    if not board.floors:
        return board.name
    first, last = board.floors[0].name, board.floors[-1].name
    return first if first == last else f"{first}–{last}"


def _designation(result: Result, item: LineResult) -> str:
    return f"{short_name(result.tree.boards[item.board_id])}-{item.number}"


def _target(result: Result, item: LineResult) -> str:
    return short_name(result.tree.boards[item.line.board_id]) if item.line.board_id else item.line.name


def route_text(line: Line) -> str:
    """Участки трассы: «лоток — 10 м; труба гофр. ПВХ Ø25 — 50 м»."""
    if line.build == "busbar":
        return "открыто, на опорах"
    if len(line.route) == 1:
        return line.route[0].title
    return "; ".join(f"{s.title} — {num(s.length_m, 1)} м" for s in line.route)


def _order(result: Result) -> list[LineResult]:
    return [result.lines[line.id] for board in (*result.tree.ordered, *result.tree.panels) for line in board.lines]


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
        margin = c.tight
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


def selectivity(result: Result) -> Table:
    """Строка на каждое сочетание аппаратов: щит, его питающий автомат и отходящие одного номинала."""
    rows: dict[tuple[str, str, str], tuple[list[str], list[Guard]]] = {}
    for item in _order(result):
        if (g := result.guards.get(item.line.id)) is None:
            continue
        d = item.choice.device
        key = (g.upper_name, f"{g.upper.series} {g.upper.label}", f"{d.series} {d.label}")
        names, found = rows.setdefault(key, ([], []))
        names.append(_designation(result, item))
        found.append(g)
    body: list[tuple[Cell, ...]] = []
    for (name, upper, lower), (names, found) in rows.items():
        worst = max(found, key=lambda g: (ORDER[g.verdict], g.fault_a))
        places = ", ".join(dict.fromkeys(names))
        body.append((name, upper, places, lower, worst.fault_a, worst.limit_a, VERDICTS[worst.verdict]))
    columns = ("Аппарат выше", "Тип, номинал", "Линии", "Их аппарат", "Iк max за аппаратом, А", "Предел селективности Is, А", "Селективность")
    note = (
        "Токовая селективность по методике калькулятора IEK: до тока Is верхний аппарат мгновенно не сработает. "
        "«Нет»: аппараты могут отключиться вместе при любом КЗ. В зоне перегрузки смотрите карту селективности."
    )
    return Table("selectivity", "Селективность аппаратов", columns, tuple(body), note)


def journal(result: Result) -> Table:
    rows: list[tuple[Cell, ...]] = []
    for board in (*result.tree.ordered, *result.tree.panels):
        items = [result.lines[line.id] for line in board.lines]
        rows += _floor_rows(result, board, items) if board.floors else [r for item in items for r in _journal_rows(result, board, item)]
    columns = (
        "Обозначение кабеля",
        "Начало",
        "Конец",
        "Этаж, отметка",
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


def _journal_row(result: Result, item: LineResult, name: str, start: str, end: str, count: int) -> tuple[Cell, ...]:
    cable, line = item.choice.cable, item.line
    spare = 1 + result.project.settings.cable_spare / 100
    total = math.ceil(line.length_m * count * spare - 1e-9)
    return (name, start, end, line.level, route_text(line), cable.brand, cable.size, count, line.length_m, total, "", "", "")


def _journal_rows(result: Result, board: Board, item: LineResult) -> list[tuple[Cell, ...]]:
    name, start, line = _designation(result, item), f"{board.name}, QF{item.number}", item.line
    end, count = _target(result, item), result.tree.copies(board)
    if line.reserved:
        return [_journal_row(result, item, f"{name}.{i}", f"{start}, ввод {i}", end, count) for i in (1, 2)]
    rows = [_journal_row(result, item, name, start, end, count)]
    if line.control_m:
        spare = 1 + result.project.settings.cable_spare / 100
        total = math.ceil(line.control_m * count * spare - 1e-9)
        rows.append((f"{name}к", start, "Датчик управления", line.level, "", *CONTROL_CABLE, count, line.control_m, total, "", "", ""))
    return rows


def _floor_rows(result: Result, board: Board, items: list[LineResult]) -> list[tuple[Cell, ...]]:
    """По каждому этажному щиту: одинаковые линии к квартирам одной строкой, иначе — каждая отдельно."""
    same = len({(x.choice.cable, route_text(x.line), x.line.length_m) for x in items}) == 1
    rows = []
    for index, floor in enumerate(board.floors):
        numbers = [flat_number(board, index, i) for i in range(len(items))]
        if same and len(items) > 1:
            end = f"ЩК квартир {numbers[0]}–{numbers[-1]}"
            row = list(_journal_row(result, items[0], f"{floor.name}-ЩК", floor.name, end, len(items)))
            row[3] = f"{floor.number} этаж"
            rows.append(tuple(row))
            continue
        for item, flat in zip(items, numbers, strict=True):
            row = list(_journal_row(result, item, f"{floor.name}-{item.number}", floor.name, f"ЩК квартиры {flat}", 1))
            row[3] = f"{floor.number} этаж"
            rows.append(tuple(row))
    return rows


Groups = dict[str, dict[tuple[str, str, str, str, str], tuple[float, list[str]]]]
SHIELDS, DEVICES, METERS, CABLES, BUSBARS, PIPES, MATERIALS = (
    "Щиты",
    "Аппараты защиты и управления",
    "Приборы учёта",
    "Кабели",
    "Шинопровод",
    "Трубы",
    "Материалы",
)
BY_FORM = "по опросному листу"
LUG_FROM_MM2 = 16


class _Collector:
    """Складывает одинаковые позиции и помнит, из каких мест они собраны."""

    def __init__(self) -> None:
        self.groups: Groups = {name: {} for name in (SHIELDS, DEVICES, METERS, CABLES, BUSBARS, PIPES, MATERIALS)}

    def add(self, group: str, name: str, mark: str, unit: str, count: float, place: str, code: str = "", maker: str = "") -> None:
        key = (name, mark, unit, code, maker)
        amount, places = self.groups.setdefault(group, {}).get(key, (0.0, []))
        self.groups[group][key] = (amount + count, places if not place or place in places else [*places, place])


def specification(result: Result) -> Table:
    """Форма 1 ГОСТ 21.110: одинаковые позиции суммируются, места перечислены в примечании."""
    found = _Collector()
    _add_boards(result, found)
    for item in _order(result):
        if result.tree.copies(result.tree.boards[item.board_id]):
            _add_line(result, item, found)
    _add_bonds(result, found)
    for own in result.project.marks:
        if own.spec:
            found.add(DEVICES, own.spec, own.spec_mark, "шт.", 1, "вставлено на схему")
    for extra in result.project.extras:
        found.add(extra.group, extra.name, extra.mark, extra.unit, extra.qty, extra.note, extra.code, extra.maker)
    rows: list[tuple[Cell, ...]] = []
    spare = 1 + result.project.settings.cable_spare / 100
    manual = {(e.group, e.name) for e in result.project.extras}
    section = 0
    for group, items in found.groups.items():
        if not items:
            continue
        section += 1
        rows.append((str(section), group, "", "", "", "", "", "", ""))
        for number, ((name, mark, unit, code, maker), (amount, places)) in enumerate(sorted(items.items(), key=_natural), 1):
            note = ", ".join(places)
            if unit == "м" and (group, name) not in manual:
                note = f"по расчёту {num(amount, 1)} м; {note}"
                amount = math.ceil(amount * spare - 1e-9)
            rows.append((f"{section}.{number}", name, mark, code, maker, unit, amount, "", note))
    columns = ("Поз.", "Наименование и техническая характеристика", "Тип, марка", "Код", "Изготовитель", "Ед. изм.", "Кол.", "Масса ед., кг", "Примечание")
    note = (
        f"Длины кабелей и труб — с запасом {num(result.project.settings.cable_spare)} %, расчётная длина указана в примечании. "
        "Коды заказа построены по правилу обозначения: сверьте их с каталогом перед заказом."
    )
    return Table("spec", "Спецификация оборудования, изделий и материалов", columns, tuple(rows), note)


def _add_bonds(result: Result, found: _Collector) -> None:
    bonds = result.project.bonds
    size = bonding.calculate(result)
    if any(b.kind == "main" for b in bonds):
        found.add(MATERIALS, f"Главная заземляющая шина, не менее {num(size.pe_mm2)} мм² меди", "ГЗШ", "шт.", 1, "")
    if any(b.kind == "local" for b in bonds):
        flats = sum(x.load.qty for x in result.tree.leaves(result.tree.root) if x.load.kind is Kind.FLATS)
        found.add(MATERIALS, "Коробка уравнивания потенциалов", "КУП", "шт.", flats or 1, "по числу квартир, уточнить по планам")
    for bond in bonds:
        if bond.length_m:
            found.add(MATERIALS, f"Проводник уравнивания потенциалов {bonding.conductor(bond, size)}", "", "м", bond.length_m, bond.name)


def _natural(item: tuple[tuple[str, ...], object]) -> list[tuple[int, float, str]]:
    """Сечения и номиналы — по величине: 16, 25, 120, а не 120, 16, 25."""
    parts = re.split(r"(\d+(?:,\d+)?)", " ".join(item[0]))
    return [(0, float(x.replace(",", ".")), "") if i % 2 else (1, 0.0, x) for i, x in enumerate(parts)]


def article(device: Device) -> str:
    """Код заказа — только для серий, у которых правило обозначения известно."""
    return catalog.order_code(device.code, device.poles, device.rated_a, device.curve)


def _add_line(result: Result, item: LineResult, found: _Collector) -> None:
    board = result.tree.boards[item.board_id]
    place = short_name(board) if board.floors else _designation(result, item)
    d, line = item.choice.device, item.line
    same = result.tree.copies(board)
    copies = same * (2 if line.reserved else 1)
    maker = d.maker
    if d.rcd_ma and not d.rcd_series:
        name = f"Автоматический выключатель дифференциального тока {d.label}, {d.rcd_ma} мА, тип А, {num(d.icu_ka)} кА"
    else:
        name = f"Выключатель автоматический {d.label}, {num(d.icu_ka)} кА" + (", без теплового расцепителя" if d.magnetic else "")
    found.add(DEVICES, name, d.series, "шт.", copies, place, article(d), maker)
    if d.rcd_series:
        poles = 4 if d.poles == 3 else 2
        found.add(
            DEVICES, f"Выключатель дифференциального тока {poles}P, {d.rcd_ma} мА, тип А", d.rcd_series, "шт.", same, place, "", catalog.kit(maker)["maker"]
        )
    if d.arc:
        found.add(DEVICES, f"Устройство защиты от дугового пробоя, {d.rated_a} А", "УЗДП", "шт.", same, place)
    if line.id in result.tree.fire_trips:
        found.add(DEVICES, f"Расцепитель независимый к {d.series}, отключение при пожаре", "РН", "шт.", copies, place)
    _add_control(item, found, place, same)
    _add_conductor(result, item, found, place, copies)
    for part in line.route:
        if item.choice.cable.build != "busbar" and table("cables_50571")["ways"][part.way.value]["pipe"] and part.length_m:
            length = part.length_m * item.choice.cable.parallel * copies
            found.add(PIPES, part.title[:1].upper() + part.title[1:], "", "м", length, place)
            step = result.project.settings.pipe_step_m
            if part.way.value != "ground":
                found.add(MATERIALS, f"Крепление трубы (скоба, перфолента), шаг {num(step)} м", "", "шт.", math.ceil(length / step - 1e-9), "")


def _add_control(item: LineResult, found: _Collector, place: str, same: int) -> None:
    line, device = item.line, item.choice.device
    if not line.control:
        return
    kit = catalog.kit(device.maker)
    contactor = kit["contactors"]
    rated = next((a for a in contactor["rated"] if a >= device.rated_a), device.rated_a)
    poles = contactor.get("poles", 3) if item.phase is Phase.ABC else 2
    maker = "" if kit["maker"] == catalog.MAIN else kit["maker"]
    found.add(DEVICES, f"Контактор модульный {poles}P, {rated} А, катушка 230 В", contactor["series"], "шт.", same, place, "", maker)
    if line.control == "photo":
        found.add(DEVICES, "Фотореле с выносным датчиком", "", "шт.", same, place)
    if line.control == "sensor":
        found.add(DEVICES, "Датчик движения", "", "шт.", same, f"{place}, количество по планам")
    if line.control_m:
        brand, size = CONTROL_CABLE
        found.add(CABLES, f"Кабель контрольный {size} мм²", brand, "м", line.control_m * same, f"{place}к")


def _add_conductor(result: Result, item: LineResult, found: _Collector, place: str, copies: int) -> None:
    cable, line = item.choice.cable, item.line
    child = result.tree.boards[line.board_id] if line.board_id else None
    if cable.build == "busbar":
        _add_busbar(result, item, found, place, child)
        return
    single = cable.build == "single"
    size = num(cable.mm2, 1)
    name = f"Кабель силовой одножильный 1×{size} мм², 0,66/1 кВ" if single else f"Кабель силовой {cable.cores}×{size} мм², 0,66/1 кВ"
    found.add(CABLES, name, cable.brand, "м", line.length_m * cable.parallel * copies * (cable.cores if single else 1), place)
    riser = bool(child and child.floors)
    if cable.mm2 >= LUG_FROM_MM2:
        kind = "медный лужёный" if cable.metal == "cu" else "алюмомедный"
        ends = 1 if riser else 2  # стояк на верхнем этаже заканчивается сжимом
        found.add(
            MATERIALS,
            f"Наконечник кабельный {kind}, {size} мм²",
            "ТМЛ" if cable.metal == "cu" else "ТАМ",
            "шт.",
            cable.cores * cable.parallel * copies * ends,
            place,
        )
    if riser and child is not None:
        taps = sum(len({result.tree.floor_phase(child, x, i) for x in child.lines} - {Phase.ABC}) or 3 for i in range(len(child.floors)))
        name = f"Сжим ответвительный, магистраль {size} мм²"
        found.add(MATERIALS, name, "", "шт.", (taps + 2 * len(child.floors)) * cable.parallel, place)


def _add_busbar(result: Result, item: LineResult, found: _Collector, place: str, child: Board | None) -> None:
    """Состав стояка из шинопровода. Точную раскладку секций даёт завод по опросному листу."""
    data = table("busbars")
    rated = item.choice.cable.size
    maker = data["meta"]["document"].split(",")[0].removeprefix("Каталог ")
    kind = f"{data['series']}, {rated}, {data['ip']}"
    found.add(BUSBARS, f"Шинопровод распределительный пятипроводный, {rated}, {data['ip']}", data["series"], "м", item.line.length_m, place, "", maker)
    found.add(BUSBARS, f"Блок подвода питания к шинопроводу {kind}", BY_FORM, "шт.", 1, place, "", maker)
    found.add(BUSBARS, f"Заглушка концевая шинопровода {kind}", BY_FORM, "шт.", 1, place, "", maker)
    if child is not None and child.floors:
        floors = len(child.floors)
        name = f"Коробка ответвительная с автоматом 3P {floor_tap(result, child)} А"
        found.add(BUSBARS, name, data["series"], "шт.", floors, short_name(child), "", maker)
        found.add(BUSBARS, "Огнестойкая проходка шинопровода через перекрытие", BY_FORM, "шт.", floors, short_name(child))


def floor_tap(result: Result, board: Board) -> int:
    """Автомат в ответвительной коробке: нагрузка одного этажного щита и ступень к вводным автоматам квартир."""
    own = [Leaf(line, line.load, result.tree.phase(board, line)) for line in board.lines if line.load is not None]
    current = node_demand(result.project, own, Mode.NORMAL, house=False).current_a
    rated: list[int] = [*table("busbars")["tap_rated"], 125, 160, 200, 250, 315, 400]
    below = max((result.lines[x.id].choice.device.rated_a for x in board.lines), default=0)
    need = max(current, below * result.project.settings.step)
    return next((a for a in rated if a >= need - 1e-9), rated[-1])


def _add_boards(result: Result, found: _Collector) -> None:
    for board in result.tree.ordered:
        item = result.boards[board.id]
        if board is result.tree.root:
            _add_root(result, board, found)
            continue
        if board.floors:
            _add_floor_boards(result, board, found)
            continue
        kind = "Панель питания электрооборудования СПЗ" if board.role == "fire" else "Щит распределительный"
        body = f", {board.enclosure}" if board.enclosure else ""
        found.add(SHIELDS, f"{kind} {board.name}{body}, модулей не менее {_modules(result, board)}", BY_FORM, "шт.", 1, board.name)
        _add_switch(result, item, found, board.name, 1)
        if item.meter:
            _add_meter(result, found, "трёхфазный" if item.phase is Phase.ABC else "однофазный", item.meter, 1, board.name)
            _add_transformers(item.meter, found, board.name)
        if result.tree.feeder[board.id][1].reserved:
            found.add(SHIELDS, f"Шкаф АВР для {board.name}", BY_FORM, "шт.", 1, board.name)
    for board in result.tree.panels:
        if count := result.tree.copies(board) if result.tree.users(board) else 0:
            text = f"Щит квартирный {board.name}, модулей не менее {_modules(result, board)}"
            found.add(SHIELDS, text, board.enclosure, "шт.", count, "квартиры")
            _add_switch(result, result.boards[board.id], found, board.name, count)


def _add_switch(result: Result, item: BoardResult, found: _Collector, place: str, count: int) -> None:
    _put_switch(result, item.switch, 3 if item.phase is Phase.ABC else 2, found, place, count)


def _put_switch(result: Result, switch: str, poles: int, found: _Collector, place: str, count: float, note: str = "") -> None:
    name, amps, _ = switch.rsplit(" ", 2)
    series = next((s for s in catalog.of(result.project) if s.name == name), None)
    code = catalog.order_code(series.code, poles, int(amps), "") if series else ""
    found.add(DEVICES, f"Выключатель нагрузки {poles}P, {amps} А{note}", name, "шт.", count, place, code, series.maker if series else "")


def _add_meter(result: Result, found: _Collector, kind: str, meter: str, count: float, place: str) -> None:
    model = meter_model(result.project, meter)
    found.add(METERS, f"Счётчик {kind}, {meter}", model or "по ТУ", "шт.", count, place, "", result.project.settings.meters)


def _add_root(result: Result, board: Board, found: _Collector) -> None:
    body = f", {board.enclosure}" if board.enclosure else ""
    two = len(result.inputs) > 1
    found.add(SHIELDS, f"Вводно-распределительное устройство {board.name}{body}, вводов: {len(result.inputs)}", BY_FORM, "шт.", 1, board.name)
    for entry in result.inputs:
        found.add(
            DEVICES,
            f"Выключатель автоматический вводной, {entry.breaker}",
            entry.device.series,
            "шт.",
            1,
            board.name,
            article(entry.device),
            entry.device.maker,
        )
        found.add(DEVICES, f"{'Переключатель вводов' if two else 'Выключатель нагрузки вводной'} {entry.switch_a} А", BY_FORM, "шт.", 1, board.name)
        found.add(DEVICES, "УЗИП класса I+II, 3P+N, с предохранителями", BY_FORM, "компл.", 1, board.name)
        _add_meter(result, found, "трёхфазный", entry.transformer, 1, board.name)
        _add_transformers(entry.transformer, found, board.name)


def _add_transformers(text: str, found: _Collector, place: str) -> None:
    if "ТТ " in text:
        found.add(METERS, f"Трансформатор тока {text.split('ТТ ')[1]} А, класс 0,5S", "по ТУ", "шт.", 3, place)


def _add_floor_boards(result: Result, board: Board, found: _Collector) -> None:
    flats, count = len(board.lines), len(board.floors)
    place = short_name(board)
    found.add(SHIELDS, f"Щит этажный на {flats} кв., с отсеками учёта и связи", board.enclosure or BY_FORM, "шт.", count, place)
    for three in (False, True):
        own = sum(1 for x in board.lines if (x.phase is Phase.ABC) is three)
        if not own:
            continue
        _put_switch(result, switch(result.project, FLAT_SWITCH_A), 3 if three else 2, found, place, own * count, ", до счётчика")
        kind, meter = ("трёхфазный прямого включения", "3×230/400 В, 5(80) А") if three else ("однофазный", "230 В, 5(80) А")
        _add_meter(result, found, kind, meter, own * count, place)


def _modules(result: Result, board: Board) -> int:
    """Число модулей с резервом: УЗДП, ВДТ, контактор и счётчик занимают свои места."""
    used = 3 + (7 if board.meter else 0)
    for line in board.lines:
        device = result.lines[line.id].choice.device
        used += device.poles + (2 if device.rcd_series else 0) + (2 if device.arc else 0) + (3 if line.control else 0)
        used += 1 if line.id in result.tree.fire_trips else 0
    return math.ceil(used * (1 + result.project.settings.spare_slots / 100))
