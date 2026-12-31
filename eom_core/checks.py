"""Проверки проекта. Ошибка закрывает выпуск комплекта, предупреждение требует решения инженера."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from enum import StrEnum

from . import catalog
from .calc import LineResult, Result, shared_lines
from .floors import flat_number
from .guard import Verdict
from .model import TYPICAL, Kind, KnownFault, Mode, Phase, Project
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
    "busbar": "Шинопровод не выдержит ток КЗ",
    "fire": "Линия СПЗ неогнестойкая",
    "emergency": "Перегружена линия аварийного освещения",
    "selective": "Нет автомата с нужной селективностью",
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
    accepted: str = ""  # причина, с которой инженер принял замечание
    before: str = ""  # причина была, но замечание с тех пор изменилось


def check(result: Result) -> list[Issue]:
    issues = [*_project(result), *_boards(result), *_flats(result), *_fire_panels(result), *_metering(result), *_cables(result), *_together(result)]
    for line in result.lines.values():
        issues.extend(_line(result, line))
    return sorted(issues, key=lambda i: i.level is not Level.ERROR)


def accept(project: Project, issues: list[Issue]) -> list[Issue]:
    """Отметить принятые замечания и поставить их в конец. Ошибку принять нельзя."""
    known: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for a in project.accepted:
        known.setdefault((a.code, a.title, a.board or "", a.line or ""), {})[a.detail] = a.reason
    found = []
    for issue in issues:
        own = known.get((issue.code, issue.title, issue.board_id, issue.line_id))
        if own and issue.level is Level.WARNING:
            reason = own.get(issue.detail)
            issue = replace(issue, accepted=reason) if reason else replace(issue, before=next(reversed(own.values())))
        found.append(issue)
    return sorted(found, key=lambda i: bool(i.accepted))


def _project(result: Result) -> Iterator[Issue]:
    project = result.project
    whole = result.boards[result.tree.root.id].worst
    allowed = project.info.allowed_kw
    if allowed is None:
        yield Issue(Level.WARNING, "allowed", "Не задана разрешённая мощность", "Сравнить нагрузку с ТУ не с чем.")
    elif whole.p_kw > allowed:
        yield Issue(Level.ERROR, "allowed", "Нагрузка больше разрешённой по ТУ", f"{num(whole.p_kw)} кВт при разрешённых {num(allowed)} кВт.")
    yield from _inputs(result)
    settings = project.settings
    has_flats = any(x.load.kind is Kind.FLATS for x in result.tree.leaves(result.tree.root))
    if has_flats and not settings.k_flats_origin:
        text = f"Принято kп.к = {num(settings.k_flats)}. Укажите значение и его источник для региона."
        yield Issue(Level.WARNING, "assumption", "ДОПУЩЕНИЕ: региональный коэффициент", text, "СП 256, табл. 7.5а")
    if isinstance(project.source, KnownFault):
        text = f"Iк взяты готовыми: {project.source.origin}. Угол сети неизвестен, расчёт выполнен в запас."
        yield Issue(Level.WARNING, "assumption", "ДОПУЩЕНИЕ: питающая сеть", text, "ГОСТ 28249-93")
    used = {x.choice.device.series for x in result.lines.values()} | {x.device.series for x in result.inputs}
    if blind := [s.name for s in catalog.of(project) if s.own and not s.source and s.name in used]:
        text = f"{', '.join(blind)}: в каталоге отдела не указан документ изготовителя."
        yield Issue(Level.WARNING, "catalog", "Аппараты без источника данных", text)
    if tables := unverified():
        yield Issue(Level.WARNING, "tables", "Таблицы не сверены вторым инженером", "; ".join(tables) + ".")


def _inputs(result: Result) -> Iterator[Issue]:
    root = result.boards[result.tree.root.id]
    for entry in result.inputs:
        limit = entry.device.icu_ka
        margin = (entry.breaker_a - entry.demand.current_a) / entry.breaker_a * 100
        where = f"Ввод {entry.section}, {entry.breaker}"
        if root.ik3_ka > limit:
            text = f"{where}: отключает {num(limit)} кА, ток КЗ {num(root.ik3_ka)} кА."
            yield Issue(Level.ERROR, "breaking", CONDITION_TITLES["breaking"], text, "ГОСТ Р 50571.4.43, п. 434.5.1", root.board.id)
        if margin < 0:
            text = f"{where}: расчётный ток {num(entry.demand.current_a, 1)} А. Автомата крупнее в каталоге нет, разделите ввод."
            yield Issue(Level.ERROR, "rated", CONDITION_TITLES["rated"], text, "", root.board.id)
        elif margin < SMALL_MARGIN:
            yield Issue(Level.WARNING, "margin", "Малый запас по току", f"{where}: {num(margin, 1)} % номинала.", "", root.board.id)


def _boards(result: Result) -> Iterator[Issue]:
    data = table("loads_sp256")["skew"]
    names: set[str] = set()
    for item in result.boards.values():
        board = item.board
        if typical := sum(1 for x in board.lines if x.origin == TYPICAL):
            text = f"{board.name}: линий — {typical}. Мощности и длины взяты из заготовки, проверьте их по заданиям."
            yield Issue(Level.WARNING, "typical", "Типовые значения вместо задания", text, "", board.id)
        if board.name in names:
            yield Issue(Level.WARNING, "names", "Повторяется обозначение щита", f"{board.name}: в журнале линии двух щитов не различить.", "", board.id)
        names.add(board.name)
        if board.role == "flat" and not result.tree.users(board):
            yield Issue(
                Level.WARNING, "panel", "Квартирный щит не назначен", f"{board.name} не стоит ни в одной квартире, в спецификацию не войдёт.", "", board.id
            )
        if not board.lines:
            yield Issue(Level.WARNING, "empty", "Щит без линий", f"В щите {board.name} нет ни одной линии.", "", board.id)
            continue
        demand = item.demands.get(Mode.NORMAL) or item.demands[Mode.ONE_INPUT]
        assumed = shared_lines(board)
        if board.grouped is None and assumed > 1 and any(x.grouped is None for x in board.lines):
            text = f"Число кабелей рядом в лотке не задано: принято {assumed}, по числу линий щита."
            yield Issue(Level.WARNING, "assumption", "ДОПУЩЕНИЕ: соседние кабели", text, "ГОСТ Р 50571.5.52, табл. B.52.17", board.id)
        limit = data["feeder" if item.depth == 0 else "board"]
        if board.role != "flat" and item.phase is Phase.ABC and demand.skew_percent > limit:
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


def _fire_panels(result: Result) -> Iterator[Issue]:
    """К панели ПЭСПЗ подключают только противопожарную защиту и системы безопасности I категории."""
    norm = "СП 6.13130.2025"
    for board in result.tree.ordered:
        inside = any(b.role == "fire" for b in result.tree.path(board))
        for line in board.lines:
            load = line.load
            if load is None:
                continue
            if inside and not load.is_fire_safety and not load.safety_system:
                text = f"«{line.name}» не относится к противопожарной защите. Перенесите линию на другой щит."
                yield Issue(Level.ERROR, "foreign", "Посторонняя нагрузка на ПЭСПЗ", text, f"{norm}, п. 5.8", board.id, line.id)
            if not inside and load.is_fire_safety and _has_backup(result, result.lines[line.id]):
                text = f"«{line.name}» питается через АВР, но щит не отмечен как панель ПЭСПЗ."
                yield Issue(Level.WARNING, "panel_fire", "Нагрузка СПЗ не на ПЭСПЗ", text, f"{norm}, п. 5.3", board.id, line.id)
            if load.kind is Kind.EMERGENCY and line.control in ("sensor", "photo"):
                yield Issue(
                    Level.ERROR, "sensor", "Датчик на аварийном освещении", "На путях эвакуации оно не отключается.", f"{norm}, п. 5.24", board.id, line.id
                )
        if board.role == "fire" and (feeder := result.tree.feeder.get(board.id)) and not feeder[1].reserved:
            yield Issue(Level.ERROR, "backup", "У панели ПЭСПЗ один ввод", f"{board.name} должен питаться через АВР.", norm, board.id, feeder[1].id)


def _metering(result: Result) -> Iterator[Issue]:
    tree = result.tree
    for board in tree.ordered:
        if board.tenant and not board.meter:
            text = f"{board.name}: у каждого потребителя встроенных помещений свой счётчик."
            yield Issue(Level.ERROR, "meter", "Нет учёта у встроенного помещения", text, "СП 256, п. 17.4", board.id)
    common = [tree.boards[x.board_id] for x in tree.root.lines if x.board_id]
    if any(x.load.kind is Kind.FLATS for x in tree.leaves(tree.root)):
        missing = [b.name for b in common if not b.meter and not b.tenant and all(x.load.kind is not Kind.FLATS for x in tree.leaves(b))]
        if missing:
            text = f"Без счётчика: {', '.join(missing)}."
            yield Issue(Level.WARNING, "meter", "Нет учёта общедомовых нагрузок", text, "СП 256, п. 17.7", tree.root.id)


def _cables(result: Result) -> Iterator[Issue]:
    plain = {b["name"] for b in table("cables_22483")["brands"] if b.get("alloy") is False}
    found = [x for x in result.lines.values() if x.choice.cable.brand in plain]
    if found:
        text = f"{found[0].choice.cable.brand}: линий {len(found)}. Внутри зданий нужны жилы из сплава 8030 или 8176, например АсВВГнг(А)-LS."
        yield Issue(Level.WARNING, "alloy", "Алюминий без указания сплава", text, "СП 256, п. 15.3", found[0].board_id, found[0].line.id)
    if any(x.choice.cable.build == "busbar" for x in result.lines.values()):
        yield Issue(Level.WARNING, "assumption", "ДОПУЩЕНИЕ: шинопровод", f"{_sentence(table('busbars')['pe_note'])}.", table("busbars")["meta"]["document"])


def _together(result: Result) -> Iterator[Issue]:
    yield from _not_selective(result)
    for board in (*result.tree.ordered, *result.tree.panels):
        own = [(result.lines[x.id], result.guards[x.id]) for x in board.lines if x.id in result.guards]
        lamps = [item for item, g in own if g.verdict is Verdict.NONE and item.line.load and item.line.load.kind is Kind.EMERGENCY]
        if lamps:
            text = f"{board.name}: КЗ в одной группе погасит и остальные."
            yield Issue(Level.WARNING, "together", "Аварийное освещение без селективности", text, "СП 256, п. 10.11", board.id, lamps[0].line.id)
        for item, g in own:
            for c in g.conditions:
                if c.key == "leakage" and not c.ok:
                    text = f"{num(c.value, 1)} мА при пределе {num(c.limit, 1)} мА: УЗО может отключаться без повреждения. Разделите линию."
                    yield Issue(Level.WARNING, "leakage", "Большой ток утечки", text, c.source, board.id, item.line.id)
        weak = [item for item, g in own if any(c.key in ("burn", "backup_trip") and not c.ok for c in g.conditions)]
        if weak:
            text = f"{board.name}: {', '.join(f'QF{x.number}' for x in weak)}. Если свой автомат откажет, питающий может не отключить КЗ сразу."
            yield Issue(Level.WARNING, "burn", "Невозгорание кабеля не подтверждено", text, "Ц-02-98(Э), справочно", board.id, weak[0].line.id)


def _not_selective(result: Result) -> Iterator[Issue]:
    """Одно замечание на питающий щит: какие его автоматы отключатся вместе с нижними."""
    found: dict[str, dict[str, tuple[list[str], list[str]]]] = {}
    for board in (*result.tree.ordered, *result.tree.panels):
        for line in board.lines:
            g = result.guards.get(line.id)
            if g is None or g.verdict is not Verdict.NONE:
                continue
            feeder = result.tree.feeder.get(board.id)
            owner = feeder[0].id if feeder else board.id
            uppers, lowers = found.setdefault(owner, {}).setdefault(g.upper.label, ([], []))
            for names, name in ((uppers, g.upper_name.split(", ")[-1]), (lowers, result.lines[line.id].choice.device.label.split()[-1])):
                if name not in names:
                    names.append(name)
    for owner, pairs in found.items():
        text = "; ".join(f"{', '.join(uppers)} ({label}) — вместе с {', '.join(lowers)} ниже" for label, (uppers, lowers) in pairs.items())
        hint = (
            "" if result.project.settings.selective or result.tree.boards[owner].role == "flat" else " Помогает «Подбирать с селективностью» в исходных данных."
        )
        yield Issue(Level.WARNING, "together", "При КЗ отключится и питающий автомат", f"{_sentence(text)}.{hint}", "", owner)


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _line(result: Result, item: LineResult) -> Iterator[Issue]:
    line, choice = item.line, item.choice

    def issue(level: Level, code: str, title: str, detail: str, norm: str = "") -> Issue:
        return Issue(level, code, title, detail, norm, item.board_id, line.id)

    for condition in choice.failed:
        # Доля потерь на питающую линию — внутренняя настройка, а не норма: конечные линии проверяются целиком.
        level = Level.WARNING if condition.key == "selective" or (condition.key == "drop" and line.board_id) else Level.ERROR
        sign = "не больше" if condition.at_most else "не меньше"
        detail = f"Получилось {num(condition.value)} {condition.unit}, нужно {sign} {num(condition.limit)} {condition.unit}."
        yield issue(level, condition.key, CONDITION_TITLES[condition.key], detail, condition.source)
    if line.build != choice.cable.build:
        yield issue(Level.WARNING, "build", "Линия однофазная", "Одножильные кабели и шинопровод — для трёхфазных линий, показан обычный кабель.")
    if line.cable_mm2 and choice.cable.mm2 != line.cable_mm2:
        text = f"{num(line.cable_mm2, 1)} мм² у марки {choice.cable.brand} не выпускается, показано {choice.cable.size}."
        yield issue(Level.ERROR, "absent", "Заданного сечения нет", text)
    series = next((s for s in catalog.of(result.project) if s.name == choice.device.series), None)
    if line.device_a and series and line.device_a not in series.rated:
        yield issue(Level.ERROR, "absent", "Заданного номинала нет в каталоге", f"{line.device_a} А, ближайшая серия — {series.name}.")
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
    yield from _quantity(item, issue)
    if load.kind is Kind.FIRE and not load.overload_known and not device.magnetic:
        text = f"{num(item.current_a, 1)} А: автомата без теплового расцепителя в каталоге нет. Подберите его отдельно или отметьте, что перегрузка известна."
        yield issue(Level.WARNING, "magnetic", "Противодымная вентиляция: проверьте расцепитель", text, "СП 6.13130.2025, п. 5.12")
    lamps = table("loads_sp256")["emergency"]
    if load.kind is Kind.EMERGENCY and load.qty > lamps["lamps"]:
        yield issue(Level.ERROR, "lamps", "Много светильников на линии", f"{load.qty} при пределе {lamps['lamps']}.", f"СП 256, {lamps['clause']}")
    inside = any(b.role == "fire" for b in result.tree.path(result.tree.boards[item.board_id]))  # о самой панели уже сказано
    if load.is_fire_safety and not inside and not _has_backup(result, item):
        yield issue(Level.ERROR, "backup", "Нет второго питания", "Приёмник I категории должен питаться через АВР.", "СП 6.13130.2025")


def _quantity(item: LineResult, issue) -> Iterator[Issue]:  # type: ignore[no-untyped-def]
    """Сколько приёмников можно посадить на одну линию."""
    load, limits = item.line.load, table("loads_sp256")
    if load is None:
        return
    if load.kind is Kind.LIFT and load.qty > 1:
        rule = limits["lift_line"]
        if load.fire_safety:
            text = f"На линии {load.qty}: у каждого лифта для пожарных свой аппарат защиты."
            yield issue(Level.ERROR, "lifts", "Лифты для пожарных на одной линии", text, "СП 6.13130.2025, п. 5.18")
        elif load.qty > rule["max"]:
            yield issue(Level.ERROR, "lifts", "Много лифтов на одной линии", f"{load.qty} при пределе {rule['max']}.", f"СП 256, {rule['clause']}")
        else:
            text = f"{load.qty} лифта на одной линии допустимы, только если они в разных, не связанных между собой холлах. На вводе каждого — свой аппарат."
            yield issue(Level.WARNING, "lifts", "Несколько лифтов на одной линии", text, f"СП 256, {rule['clause']}")
    if load.kind is Kind.LIGHT:
        rule = limits["lamps_per_phase"]
        most = (rule["small"] if load.unit_kw <= rule["small_kw"] else rule["large"]) * (3 if item.phase is Phase.ABC else 1)
        if load.qty > most:
            text = f"{load.qty} при пределе {most} для лестниц, коридоров, холлов и техэтажей."
            yield issue(Level.WARNING, "many_lamps", "Много светильников на фазу", text, f"СП 256, {rule['clause']}")


def _has_backup(result: Result, item: LineResult) -> bool:
    if item.line.reserved:
        return True
    path = result.tree.path(result.tree.boards[item.board_id])
    return any(result.tree.feeder[b.id][1].reserved for b in path[1:])
