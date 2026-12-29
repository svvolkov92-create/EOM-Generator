"""Проверки проекта. Ошибка закрывает выпуск комплекта, предупреждение требует решения инженера."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from .calc import LineResult, Result
from .floors import flat_number
from .model import Kind, KnownFault, Mode, Phase
from .protocol import num
from .tables import table, unverified

SMALL_MARGIN = 5.0
# Условия, невыполнение которых — вопрос безопасности или прямого запрета нормы.
CONDITION_TITLES = {
    "rated": "Автомат меньше расчётного тока",
    "overload": "Кабель не защищён от перегрузки",
    "section": "Сечение меньше наименьшего",
    "breaking": "Аппарат не отключит ток КЗ",
    "thermal": "Кабель термически не стоек",
    "shutdown": "Время отключения КЗ не подтверждено",
    "drop": "Потеря напряжения больше предела",
    "far_fault": "Мал ток КЗ в конце линии",
    "start": "Аппарат может отключиться при пуске",
    "fire": "Линия СПЗ неогнестойкая",
    "emergency": "Перегружена линия аварийного освещения",
}


class Level(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Issue:
    level: Level
    code: str
    title: str
    detail: str
    norm: str = ""
    board_id: str = ""
    line_id: str = ""


def check(result: Result) -> list[Issue]:
    issues = [*_project(result), *_boards(result)]
    issues.extend(_flats(result))
    for line in result.lines.values():
        issues.extend(_line(result, line))
    return sorted(issues, key=lambda i: i.level is not Level.ERROR)


def _project(result: Result) -> Iterator[Issue]:
    project = result.project
    whole = result.boards[result.tree.root.id].worst
    allowed = project.info.allowed_kw
    if allowed is None:
        yield Issue(Level.WARNING, "allowed", "Не задана разрешённая мощность", "Сравнить нагрузку с ТУ не с чем.")
    elif whole.p_kw > allowed:
        yield Issue(Level.ERROR, "allowed", "Нагрузка больше разрешённой по ТУ", f"{num(whole.p_kw)} кВт при разрешённых {num(allowed)} кВт.")
    settings = project.settings
    has_flats = any(x.load.kind is Kind.FLATS for x in result.tree.leaves(result.tree.root))
    if has_flats and not settings.k_flats_origin:
        text = f"Принято kп.к = {num(settings.k_flats)}. Укажите значение и его источник для региона."
        yield Issue(Level.WARNING, "assumption", "ДОПУЩЕНИЕ: региональный коэффициент", text, "СП 256, табл. 7.5а")
    if isinstance(project.source, KnownFault):
        text = f"Iк взяты готовыми: {project.source.origin}. Угол сети неизвестен, расчёт выполнен в запас."
        yield Issue(Level.WARNING, "assumption", "ДОПУЩЕНИЕ: питающая сеть", text, "ГОСТ 28249-93")
    if tables := unverified():
        yield Issue(Level.WARNING, "tables", "Таблицы не сверены вторым инженером", "; ".join(tables) + ".")


def _boards(result: Result) -> Iterator[Issue]:
    data = table("loads_sp256")["skew"]
    for item in result.boards.values():
        board = item.board
        if not board.lines:
            yield Issue(Level.WARNING, "empty", "Щит без линий", f"В щите {board.name} нет ни одной линии.", "", board.id)
            continue
        demand = item.demands.get(Mode.NORMAL) or item.demands[Mode.ONE_INPUT]
        limit = data["feeder" if item.depth == 0 else "board"]
        if item.phase is Phase.ABC and demand.skew_percent > limit:
            text = f"Разница {num(demand.skew_percent, 0)} % при пределе {limit} %. Ток щита взят по самой загруженной фазе."
            yield Issue(Level.WARNING, "skew", "Фазы загружены неравномерно", text, f"СП 256, {data['clause']}", board.id)


def _flats(result: Result) -> Iterator[Issue]:
    """Скопированный стояк приносит с собой прежние номера квартир и щитов."""
    seen: set[int] = set()
    for board in result.tree.ordered:
        own = {flat_number(board, i, j) for i in range(len(board.floors)) for j in range(len(board.lines))}
        if twice := sorted(own & seen):
            text = f"{board.name}: номера с {twice[0]} по {twice[-1]} уже есть на другом стояке."
            yield Issue(Level.WARNING, "flats", "Повторяются номера квартир", text, "", board.id)
        seen |= own


def _line(result: Result, item: LineResult) -> Iterator[Issue]:
    line, choice = item.line, item.choice

    def issue(level: Level, code: str, title: str, detail: str, norm: str = "") -> Issue:
        return Issue(level, code, title, detail, norm, item.board_id, line.id)

    for condition in choice.failed:
        # Доля потерь на питающую линию — внутренняя настройка, а не норма: конечные линии проверяются целиком.
        level = Level.WARNING if condition.key == "drop" and line.board_id else Level.ERROR
        sign = "не больше" if condition.at_most else "не меньше"
        detail = f"Получилось {num(condition.value)} {condition.unit}, нужно {sign} {num(condition.limit)} {condition.unit}."
        yield issue(level, condition.key, CONDITION_TITLES[condition.key], detail, condition.source)
    if not line.length_m:
        yield issue(Level.ERROR, "length", "Не задана длина линии", "Без длины нельзя проверить потерю напряжения и отключение КЗ.")
    if line.board_id and (floors := result.tree.boards[line.board_id].floors) and line.length_m < floors[-1].offset_m:
        yield issue(Level.ERROR, "riser", "Стояк короче своей высоты", f"До верхнего щита не меньше {num(floors[-1].offset_m, 1)} м.")
    if line.load is not None and line.fixed is None and not line.load.unit_kw and line.load.kind is not Kind.FLATS:
        yield issue(Level.ERROR, "power", "Не задана мощность", "Обязательное поле не заполнено.")
    yield from _device(result, item, issue)


def _device(result: Result, item: LineResult, issue) -> Iterator[Issue]:  # type: ignore[no-untyped-def]
    line, device = item.line, item.choice.device
    if line.fixed is not None:
        yield issue(Level.WARNING, "fixed", "Нагрузка задана инженером", f"Рр = {num(line.fixed.p_kw)} кВт: {line.fixed.reason}.")
    margin = (device.rated_a - item.current_a) / device.rated_a * 100
    if 0 <= margin < SMALL_MARGIN:
        yield issue(Level.WARNING, "margin", "Малый запас по току", f"{num(margin, 1)} % номинала {device.rated_a} А.")
    limit = table("loads_sp256")["feeder_max_a"]
    if item.board_id == result.tree.root.id and item.current_a > limit["value"]:
        yield issue(
            Level.ERROR, "feeder", "Линия от ВРУ больше допустимой", f"{num(item.current_a)} А при пределе {limit['value']} А.", f"СП 256, {limit['clause']}"
        )
    if line.board_id:
        below = max((result.lines[x.id].choice.device.rated_a for x in result.tree.boards[line.board_id].lines), default=0)
        if device.rated_a < below * result.project.settings.step - 1e-9:
            text = f"Автомат {device.rated_a} А, наибольший отходящий ниже — {below} А."
            yield issue(Level.WARNING, "selectivity", "Нет ступени по номиналу", text)
    load = line.load
    if load is None:
        return
    lamps = table("loads_sp256")["emergency"]
    if load.kind is Kind.EMERGENCY and load.qty > lamps["lamps"]:
        yield issue(Level.ERROR, "lamps", "Много светильников на линии", f"{load.qty} при пределе {lamps['lamps']}.", f"СП 256, {lamps['clause']}")
    if load.is_fire_safety and not _has_backup(result, item):
        yield issue(Level.ERROR, "backup", "Нет второго питания", "Приёмник I категории должен питаться через АВР.", "СП 6.13130.2025")


def _has_backup(result: Result, item: LineResult) -> bool:
    if item.line.reserved:
        return True
    path = result.tree.path(result.tree.boards[item.board_id])
    return any(result.tree.feeder[b.id][1].reserved for b in path[1:])
