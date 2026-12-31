"""Заготовки щитов и новый объект по вопросам: настоящий проект, а не картинка.

Мощности и длины здесь ориентировочные. Каждая такая линия помечена, и проверка напоминает о ней,
пока инженер не поставит значение из задания.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import Field

from eom_core.balance import balance_phases
from eom_core.floors import FloorForm, generate
from eom_core.model import TYPICAL, Board, Info, Line, Load, Name, Phase, Project, Segment, Strict, Text, Way

FLOOR_M = 3.0
FLOORS_PER_RISER = 6
Row = tuple[str, str, int, float, str, float]  # название, вид, количество, кВт одного, фаза, длина


class StarterForm(Strict):
    """Вопросы о здании."""

    name: Name = "Жилой дом"
    code: Text = ""
    floors: int = Field(9, ge=1, le=100)
    boards_per_floor: int = Field(1, ge=1, le=8)
    flats_per_board: int = Field(4, ge=1, le=12)
    stove: Literal["electric", "gas"] = "electric"
    lifts: int = Field(1, ge=0, le=12)
    shop: bool = False
    itp: bool = True
    pumps: bool = False
    fire_pumps: bool = False
    smoke: bool = False


@dataclass(slots=True)
class _Maker:
    """Собирает щиты с неповторяющимися идентификаторами."""

    height_m: float = 27
    boards: list[Board] = field(default_factory=list)
    count: int = 0

    def id(self, prefix: str) -> str:
        self.count += 1
        return f"{prefix}{self.count}"

    def lines(self, rows: list[Row], **extra: Any) -> list[Line]:
        return [self.line(row, **extra) for row in rows]

    def line(self, row: Row, *, line: dict[str, Any] | None = None, **extra: Any) -> Line:
        name, kind, qty, kw, phase, metres = row
        return Line(
            id=self.id("t"),
            name=name,
            load=Load(kind=kind, qty=qty, unit_kw=kw, **extra),
            phase=Phase(phase),
            route=[Segment(length_m=metres)],
            origin=TYPICAL,
            **(line or {}),
        )

    def board(self, name: str, lines: list[Line], **extra: Any) -> Board:
        made = Board(id=self.id("s"), name=name, lines=lines, **extra)
        self.boards.append(made)
        return made

    def feed(self, board: Board, metres: float, **extra: Any) -> Line:
        return Line(id=self.id("f"), name=f"Питание щита {board.name}", board_id=board.id, route=[Segment(length_m=metres)], **extra)


def _common(m: _Maker) -> Board:
    up = m.height_m
    return m.board(
        "ЩС-ОДН",
        m.lines(
            [
                ("Освещение лестничных клеток", "light", 20, 0.012, "A", up + 30),
                ("Освещение коридоров", "light", 32, 0.018, "B", up + 35),
                ("Освещение технических помещений", "light", 16, 0.036, "C", 45),
                ("Наружное освещение входов", "light", 6, 0.03, "A", 40),
                ("Розетки мест общего пользования", "socket", 4, 0.2, "B", 40),
                ("Уборочные машины", "cleaning", 1, 1.5, "C", up + 20),
                ("Домофоны и СКУД", "other", 4, 0.1, "A", up + 20),
            ]
        ),
    )


def _vent(m: _Maker) -> Board:
    fans: list[Row] = [("Вытяжной вентилятор В1", "motor", 1, 0.75, "ABC", 18), ("Вытяжной вентилятор В2", "motor", 1, 0.75, "ABC", 22)]
    return m.board("ЩВ", [*m.lines(fans, off_in_fire=True), m.line(("Обогрев водосточных воронок", "heat", 4, 0.03, "A", 35))])


def _heat_point(m: _Maker) -> Board:
    pump: Row = ("Насос отопления, рабочий", "motor", 1, 2.2, "ABC", 12)
    return m.board(
        "ЩС-ИТП",
        [
            m.line(pump),
            m.line(("Насос отопления, резервный", *pump[1:]), reserve=True),
            *m.lines(
                [
                    ("Насос ГВС циркуляционный", "motor", 1, 0.55, "B", 14),
                    ("Насос подпитки", "motor", 1, 0.75, "C", 10),
                    ("Автоматика и клапаны", "other", 1, 0.3, "A", 6),
                    ("Освещение ИТП", "light", 6, 0.036, "A", 20),
                ]
            ),
        ],
    )


def _water_pumps(m: _Maker) -> Board:
    pump: Row = ("Насос хозяйственно-питьевой, рабочий", "motor", 1, 4, "ABC", 10)
    return m.board(
        "ЩС-НС",
        [
            m.line(pump),
            m.line(("Насос хозяйственно-питьевой, резервный", *pump[1:]), reserve=True),
            *m.lines([("Дренажный насос", "motor", 1, 0.75, "A", 15), ("Освещение насосной", "light", 4, 0.036, "B", 15)]),
        ],
    )


def _shop_light(m: _Maker) -> Board:
    rows: list[Row] = [
        ("Освещение зала, ряд 1", "light", 14, 0.036, "A", 30),
        ("Освещение зала, ряд 2", "light", 14, 0.036, "B", 34),
        ("Освещение подсобных помещений", "light", 8, 0.036, "C", 28),
    ]
    return m.board("ЩО", m.lines(rows))


def _shop(m: _Maker) -> Board:
    inner = m.feed(_shop_light(m), 12)
    rows: list[Row] = [
        ("Технологическое оборудование", "other", 3, 2, "ABC", 20),
        ("Тепловая завеса", "heat", 1, 6, "ABC", 22),
        ("Розетки рабочих мест", "socket", 6, 0.3, "A", 24),
    ]
    return m.board("ЩСКП", [inner, *m.lines(rows), m.line(("Кондиционер", "motor", 1, 2.5, "B", 25), off_in_fire=True)], tenant=True, meter=True)


def _fire(m: _Maker, *, smoke: bool = True, pumps: bool = False) -> Board:
    up = m.height_m
    lines = [
        *m.lines(
            [
                ("Аварийное освещение лестниц", "emergency", 18, 0.012, "A", up + 30),
                ("Аварийное освещение коридоров", "emergency", 18, 0.018, "B", up + 35),
                ("Указатели «Выход»", "emergency", 18, 0.004, "A", up + 30),
            ]
        ),
        m.line(("Пожарная сигнализация и оповещение", "other", 1, 0.5, "C", 15), fire_safety=True),
    ]
    if smoke:
        lines += m.lines([("Дымоудаление ВД1", "fire", 1, 7.5, "ABC", up + 28), ("Подпор воздуха ПД1", "fire", 1, 5.5, "ABC", up + 33)])
    if pumps:
        pump: Row = ("Пожарный насос, рабочий", "fire", 1, 7.5, "ABC", 20)
        lines += [m.line(pump), m.line(("Пожарный насос, резервный", *pump[1:]), reserve=True)]
    return m.board("ПЭСПЗ", lines, role="fire")


def _flat(m: _Maker) -> Board:
    rows: list[Row] = [
        ("Освещение", "light", 1, 0.4, "A", 20),
        ("Розетки жилых комнат", "socket", 1, 2.2, "A", 20),
        ("Розетки кухни и коридора", "socket", 1, 2.2, "A", 15),
        ("Розетки ванной, стиральная машина", "socket", 1, 2.2, "A", 10),
        ("Электроплита", "cooker", 1, 7, "A", 10),
    ]
    lines = m.lines(rows)
    for line in lines:
        line.route = [Segment(way=Way.PVC, length_m=line.length_m, diameter_mm=25 if line.name == "Электроплита" else 20)]
    return m.board("ЩК", lines, role="flat")


TEMPLATES: dict[str, tuple[str, Callable[[_Maker], Board]]] = {
    "common": ("Общедомовые нагрузки", _common),
    "itp": ("Тепловой пункт", _heat_point),
    "water": ("Насосная водоснабжения", _water_pumps),
    "vent": ("Вентиляция", _vent),
    "fire": ("Панель противопожарных устройств", lambda m: _fire(m, pumps=True)),
    "shop": ("Встроенное помещение", _shop),
    "light": ("Щит освещения", _shop_light),
    "flat": ("Квартирный щит", _flat),
}


def templates() -> list[dict[str, Any]]:
    """Щит с линиями, вложенными щитами и питающей линией — в том виде, в каком его вставляет экран."""
    found = []
    for key, (title, make) in TEMPLATES.items():
        m = _Maker()
        top = make(m)
        line = None if top.role == "flat" else m.feed(top, 20, reserved=top.role == "fire")
        nested = [b for b in m.boards if b is not top]
        found.append(
            {
                "id": key,
                "title": title,
                "line": line and line.model_dump(mode="json"),
                "boards": [b.model_dump(mode="json") for b in (top, *nested)],
            }
        )
    return found


def build(base: Project, form: StarterForm) -> Project:
    """Проект по ответам. Из base берутся настройки отдела, подписи и питающая сеть."""
    m = _Maker(height_m=form.floors * FLOOR_M)
    up = m.height_m
    fed: list[Line] = [m.feed(_common(m), 25), m.feed(_vent(m), up + 15)]
    if form.itp:
        fed.append(m.feed(_heat_point(m), 30))
    if form.pumps:
        fed.append(m.feed(_water_pumps(m), 30))
    if form.shop:
        fed.append(m.feed(_shop(m), 40))
    fed.append(m.feed(_fire(m, smoke=form.smoke, pumps=form.fire_pumps), 6, reserved=True))
    fed += [m.line((f"Лифт {i}", "lift", 1, 7.5, "ABC", up + 18)) for i in range(1, form.lifts + 1)]
    for index, line in enumerate(fed):
        line.section = 2 if index % 2 else 1
    root = Board(id="vru", name="ВРУ", lines=fed)
    first = 2 if form.shop and form.floors > 1 else 1
    levels = ["Подвал", "1 этаж", "Технический этаж"] if first > 1 else ["Подвал", "Технический этаж"]
    info = Info.model_validate({**base.info.model_dump(), "name": form.name, "code": form.code, "floors": form.floors, "levels": levels, "allowed_kw": None})
    project = Project.model_validate(
        {
            "info": info.model_dump(),
            "source": base.source.model_dump(),
            "settings": base.settings.model_dump(),
            "catalog": [x.model_dump() for x in base.catalog],
            "bonds": [x.model_dump() for x in base.bonds],
            "boards": [b.model_dump() for b in (root, *m.boards)],
        }
    )
    flats = FloorForm(
        parent_id=root.id,
        first_floor=first,
        last_floor=form.floors,
        boards_per_floor=form.boards_per_floor,
        flats_per_board=form.flats_per_board,
        floors_per_riser=FLOORS_PER_RISER,
        stove=form.stove,
        panel="full",
        mask="ЩЭ{этаж}.{щит}",
    )
    return balance_phases(generate(project, flats), root.id)


def summary(project: Project) -> dict[str, int]:
    return {
        "boards": sum(1 for b in project.boards if b.role != "flat"),
        "risers": sum(1 for b in project.boards if b.floors),
        "flats": sum(len(b.floors) * len(b.lines) for b in project.boards),
        "lines": sum(len(b.lines) for b in project.boards),
    }
