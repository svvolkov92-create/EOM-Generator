"""Модель проекта: щиты, линии, электроприёмники.

Проект приходит из файла или с экрана, поэтому каждое поле ограничено: неизвестные поля,
NaN, бесконечности и управляющие символы отклоняются до расчёта.
"""

from __future__ import annotations

import unicodedata
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from . import catalog
from .tables import table

MAX_BOARDS = 500
MAX_LINES = 200
MAX_SEGMENTS = 8
MAX_FLOORS = 60
MAX_FLATS = 12
TYPICAL = "типовое значение"  # пометка в Line.origin: мощность взята из заготовки, а не из задания


def _plain_text(value: str) -> str:
    if any(unicodedata.category(ch) in {"Cc", "Cs"} for ch in value):
        raise ValueError("недопустимые управляющие символы")
    return value.strip()


Text = Annotated[str, Field(max_length=200), AfterValidator(_plain_text)]
Name = Annotated[str, Field(min_length=1, max_length=120), AfterValidator(_plain_text)]
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")]


def _standard_section(value: float) -> float:
    if value not in SECTIONS:
        raise ValueError("сечения нет в стандартном ряду")
    return value


def _catalog_section(value: float) -> float:
    return value if value in table("busbars")["section_mm2"] else _standard_section(value)


Section = Annotated[float, AfterValidator(_standard_section)]
LineSection = Annotated[float, AfterValidator(_catalog_section)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)


class Kind(StrEnum):
    """Вид электроприёмника: от него зависят коэффициенты, защита и кабель."""

    FLATS = "flats"
    LIFT = "lift"
    MOTOR = "motor"
    LIGHT = "light"
    EMERGENCY = "emergency"
    SOCKET = "socket"
    HEAT = "heat"
    COOKER = "cooker"
    CLEANING = "cleaning"
    FIRE = "fire"
    BUILTIN = "builtin"
    OTHER = "other"


class Phase(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    ABC = "ABC"


class Mode(StrEnum):
    NORMAL = "normal"
    ONE_INPUT = "one_input"
    FIRE = "fire"


Stove = Literal["electric", "gas", "lpg", "cottage"]
Metal = Literal["cu", "al"]
SECTIONS = (1.5, 2.5, 4, 6, 10, 16, 25, 35, 50, 70, 95, 120, 150, 185, 240)


class Load(Strict):
    kind: Kind
    qty: int = Field(1, ge=1, le=5000, description="Число приёмников или квартир")
    unit_kw: float = Field(0, ge=0, le=5000, description="Мощность одного приёмника, кВт")
    on_shaft: bool = Field(False, description="Мощность дана на валу двигателя")
    efficiency: float = Field(1, gt=0, le=1)
    cos: float | None = Field(None, gt=0, le=1)
    start_ratio: float = Field(7, ge=1, le=12, description="Кратность пускового тока двигателя")
    demand: float | None = Field(None, gt=0, le=1, description="Кс, заданный инженером")
    demand_reason: Text = ""
    coincidence: float = Field(1, gt=0, le=1, description="Участие в максимуме дома, табл. 7.13 СП 256")
    stove: Stove = "electric"
    reserve: bool = False
    fire_safety: bool = Field(False, description="Работает при пожаре: огнестойкая линия, без УДТ, через АВР")
    off_in_fire: bool = False
    safety_system: bool = Field(False, description="Система безопасности I категории (СБС): можно питать от ПЭСПЗ")
    overload_known: bool = Field(False, description="Для противодымной вентиляции: перегрузка двигателя известна, нужен тепловой расцепитель")

    @model_validator(mode="after")
    def _check(self) -> Load:
        if self.demand is not None and not self.demand_reason:
            raise ValueError("для своего Кс нужна причина")
        if self.on_shaft and self.kind is not Kind.MOTOR and self.kind is not Kind.FIRE:
            raise ValueError("мощность на валу задаётся только для двигателя")
        if self.fire_safety and self.off_in_fire:
            raise ValueError("приёмник СПЗ нельзя отключать при пожаре")
        return self

    @property
    def is_fire_safety(self) -> bool:
        return self.fire_safety or self.kind in (Kind.FIRE, Kind.EMERGENCY)


class Way(StrEnum):
    """Способ прокладки участка. Расчётный метод и название — в таблице ways."""

    TRAY = "tray"
    BOX = "box"
    PVC = "pvc"
    PND = "pnd"
    PA = "pa"
    STEEL = "steel"
    HOSE = "hose"
    WALL = "wall"
    PLASTER = "plaster"
    INSULATED = "insulated"
    GROUND = "ground"


class Segment(Strict):
    """Участок трассы: 10 м по лотку, 50 м в трубе."""

    way: Way = Way.TRAY
    length_m: float = Field(0, ge=0, le=5000)
    diameter_mm: int | None = Field(None, ge=10, le=250)
    note: Text = ""

    @property
    def title(self) -> str:
        data = table("cables_50571")["ways"][self.way.value]
        size = f" Ø{self.diameter_mm}" if data["pipe"] and self.diameter_mm else ""
        return f"{data['title']}{size}" + (f", {self.note}" if self.note else "")

    @property
    def method(self) -> str:
        return str(table("cables_50571")["ways"][self.way.value]["method"])


class FixedLoad(Strict):
    """Расчётная нагрузка линии, заданная инженером вместо посчитанной."""

    p_kw: float = Field(gt=0, le=5000)
    cos: float = Field(0.9, gt=0, le=1)
    reason: Name


def _known_brand(name: str) -> str:
    if name not in {b["name"] for b in table("cables_22483")["brands"]}:
        raise ValueError("такой марки кабеля нет в каталоге")
    return name


Brand = Annotated[str, AfterValidator(_known_brand)]
Build = Literal["multi", "single", "busbar"]
Control = Literal["", "photo", "sensor", "contactor"]


class Line(Strict):
    id: Id
    name: Name
    board_id: Id | None = None
    load: Load | None = None
    phase: Phase = Phase.ABC
    section: Literal[1, 2] = Field(1, description="Секция шин щита")
    reserved: bool = Field(False, description="Второе питание через АВР")
    route: list[Segment] = Field(default_factory=lambda: [Segment()], min_length=1, max_length=MAX_SEGMENTS)
    moment_length_m: float | None = Field(None, ge=0, le=5000, description="Приведённая длина для ΔU")
    ambient_c: int = Field(25, ge=10, le=60)
    grouped: int | None = Field(None, ge=1, le=40, description="Число цепей, проложенных вместе; пусто — как у щита")
    build: Build = Field("multi", description="Многожильный кабель, пучок одножильных или шинопровод")
    panel_id: Id | None = Field(None, description="Типовой квартирный щит")
    level: Text = Field("", description="Этаж или отметка, где находится конец линии")
    position: Text = Field("", description="Позиция по заданию смежника")
    origin: Text = Field("", description="Откуда взята нагрузка: файл, раздел, дата")
    control: Control = Field("", description="Управление освещением")
    control_m: float = Field(0, ge=0, le=2000, description="Длина контрольного кабеля до датчика")
    brand: Brand | None = Field(None, description="Марка, заданная инженером")
    fixed: FixedLoad | None = None
    arc: bool | None = Field(None, description="УЗДП: пусто — по правилам проекта")
    device_a: int | None = Field(None, ge=1, le=1600, description="Номинал, заданный инженером")
    cable_mm2: LineSection | None = None
    override_reason: Text = ""

    @model_validator(mode="after")
    def _check(self) -> Line:
        if (self.board_id is None) == (self.load is None):
            raise ValueError("линия питает либо щит, либо электроприёмник")
        if (self.device_a or self.cable_mm2) and not self.override_reason:
            raise ValueError("для своего номинала или сечения нужна причина")
        if self.build != "multi" and (self.board_id is None or self.phase is not Phase.ABC):
            raise ValueError("одножильные кабели и шинопровод — только для трёхфазных линий к щитам")
        if self.cable_mm2 and (self.cable_mm2 in table("busbars")["section_mm2"]) is not (self.build == "busbar"):
            raise ValueError("сечение от другого исполнения линии: выберите его заново")
        if self.panel_id and (self.load is None or self.load.kind is not Kind.FLATS):
            raise ValueError("квартирный щит задаётся только для линии к квартире")
        if self.moment_length_m is not None and self.moment_length_m > self.length_m:
            raise ValueError("приведённая длина больше полной")
        return self

    @property
    def length_m(self) -> float:
        return sum(s.length_m for s in self.route)


class Floor(Strict):
    """Один из одинаковых этажных щитов на стояке."""

    number: int = Field(ge=-5, le=200)
    name: Name
    offset_m: float = Field(ge=0, le=1000, description="Расстояние по стояку от нижнего щита")
    first_flat: int = Field(1, ge=1, le=100000)


class Board(Strict):
    id: Id
    name: Name
    role: Literal["board", "fire", "flat"] = Field("board", description="Обычный щит, панель ПЭСПЗ, типовой квартирный щит")
    grouped: int | None = Field(None, ge=1, le=40, description="Сколько кабелей щита лежит рядом в лотке")
    meter: bool = Field(False, description="Счётчик на вводе щита")
    tenant: bool = Field(False, description="Встроенное помещение со своим потребителем")
    enclosure: Text = Field("", description="Тип корпуса, IP")
    lines: list[Line] = Field(default_factory=list, max_length=MAX_LINES)
    floors: list[Floor] = Field(default_factory=list, max_length=MAX_FLOORS, description="Этажные щиты одного стояка; линии — типовой этаж")

    @model_validator(mode="after")
    def _check(self) -> Board:
        if self.role == "flat" and (self.floors or any(x.board_id or (x.load and x.load.kind is Kind.FLATS) for x in self.lines)):
            raise ValueError("в квартирном щите — только групповые линии квартиры")
        if not self.floors:
            return self
        if any(x.load is None or x.load.kind is not Kind.FLATS or x.load.qty != 1 for x in self.lines):
            raise ValueError("в этажном щите могут быть только линии к отдельным квартирам")
        if self.role != "board":
            raise ValueError("этажный щит не может быть панелью ПЭСПЗ")
        if len(self.lines) > MAX_FLATS:
            raise ValueError(f"в этажном щите не больше {MAX_FLATS} квартир: добавьте на этаж второй щит")
        if any(x.fixed for x in self.lines):
            raise ValueError("в этажном щите нагрузка квартир не задаётся: задайте её для стояка")
        offsets = [f.offset_m for f in self.floors]
        if offsets != sorted(offsets):
            raise ValueError("этажи стояка должны идти снизу вверх")
        return self


class Transformer(Strict):
    kind: Literal["transformer"] = "transformer"
    power_kva: float = Field(gt=0, le=6300)
    uk_percent: float = Field(gt=0, le=20)
    loss_kw: float = Field(gt=0, le=100, description="Потери КЗ, кВт")
    r0_mohm: float | None = Field(None, ge=0, le=1000)
    x0_mohm: float | None = Field(None, ge=0, le=1000)
    winding: Literal["D/Yn", "Y/Yn"] = "D/Yn"
    cable_m: float = Field(0, ge=0, le=5000)
    cable_mm2: Section = 120
    cable_metal: Metal = "al"
    cable_parallel: int = Field(1, ge=1, le=6)

    @model_validator(mode="after")
    def _check(self) -> Transformer:
        if self.winding == "Y/Yn" and (self.r0_mohm is None or self.x0_mohm is None):
            raise ValueError("для схемы Y/Yн нужны сопротивления нулевой последовательности")
        return self


class KnownFault(Strict):
    kind: Literal["known"] = "known"
    ik3_ka: float = Field(gt=0, le=100, description="Трёхфазный ток КЗ на вводе, кА")
    ik1_ka: float = Field(gt=0, le=100, description="Однофазный ток КЗ на вводе, кА")
    origin: Name = Field(description="Откуда взяты токи: письмо, ТУ, расчёт")

    @model_validator(mode="after")
    def _check(self) -> KnownFault:
        if self.ik1_ka > 1.5 * self.ik3_ka:
            raise ValueError("однофазный ток КЗ не может быть больше трёхфазного в полтора раза")
        return self


class CableChoice(Strict):
    """Марки, которые программа рассматривает при подборе; порядок — приоритет."""

    feeder: list[Brand] = Field(default_factory=lambda: ["ВВГнг(А)-LS"], min_length=1, max_length=10)
    final: list[Brand] = Field(default_factory=lambda: ["ВВГнг(А)-LS"], min_length=1, max_length=10)
    fire: list[Brand] = Field(default_factory=lambda: ["ВВГнг(А)-FRLS"], min_length=1, max_length=10)

    @model_validator(mode="after")
    def _check(self) -> CableChoice:
        resistant = {b["name"] for b in table("cables_22483")["brands"] if b["fire"]}
        if set(self.fire) - resistant:
            raise ValueError("для линий СПЗ годятся только огнестойкие марки")
        return self


def _all_series() -> list[str]:
    return [s.name for s in catalog.main() if s.kind in catalog.BREAKERS and not s.magnetic]


class OwnSeries(Strict):
    """Серия аппаратов из каталога, который отдел загрузил из Excel."""

    name: Name
    maker: Name
    kind: Literal["modular", "moulded", "rcbo", "switch"]
    rated: list[Annotated[int, Field(ge=1, le=6300)]] = Field(min_length=1, max_length=40)
    curves: list[Literal["B", "C", "D"]] = Field(default_factory=list, max_length=3)
    icu_ka: float = Field(0, ge=0, le=200, description="Отключающая способность, кА")
    trip_low: float | None = Field(None, gt=1, le=30, description="Мгновенный расцепитель не сработает до, ×Iн")
    trip_high: float | None = Field(None, gt=1, le=40, description="Мгновенный расцепитель сработает с, ×Iн")
    code: Text = Field("", description="Правило кода заказа: {полюса}, {номинал}, {номинал3}, {хар}")
    source: Text = Field("", description="Документ изготовителя и страница")

    @model_validator(mode="after")
    def _check(self) -> OwnSeries:
        if len(set(self.rated)) != len(self.rated):
            raise ValueError("номиналы повторяются")
        if self.kind in ("modular", "rcbo") and not self.curves:
            raise ValueError("у модульного автомата нужна характеристика: B, C или D")
        if self.kind != "switch" and not self.icu_ka:
            raise ValueError("не задана отключающая способность")
        if (self.trip_low is None) != (self.trip_high is None) or (self.trip_low and self.trip_high and self.trip_low >= self.trip_high):
            raise ValueError("границы расцепителя задаются парой: от меньшей к большей")
        return self


class Settings(Strict):
    u_line: float = Field(380, ge=100, le=1000)
    u_phase: float = Field(220, ge=50, le=600)
    u_fault: float = Field(400, ge=100, le=1000, description="Среднее напряжение для токов КЗ")
    k_flats: float = Field(1, gt=0, le=1, description="kп.к, табл. 7.5а СП 256")
    k_flats_origin: Text = ""
    k_power: float = Field(0.9, gt=0, le=1, description="Коэффициент при Рс, формула (6)")
    hot_c: int = Field(70, ge=20, le=90, description="Температура жилы для ΔU и наименьших токов КЗ")
    arc_mohm: float = Field(15, ge=0, le=100)
    contact_mohm: float = Field(5, ge=0, le=100)
    feeder_du: float = Field(1.5, gt=0, le=4, description="Доля ΔU на питающие линии, %")
    flat_du: float = Field(1.5, ge=0, le=3, description="Запас ΔU на сети внутри квартир, %")
    step: float = Field(1.25, ge=1, le=3, description="Наименьшее отношение номиналов соседних ступеней")
    cable_spare: float = Field(10, ge=0, le=100, description="Запас кабеля, %")
    spare_slots: float = Field(20, ge=0, le=100, description="Резервные места в щитах, %")
    cables: CableChoice = Field(default_factory=CableChoice)
    breakers: list[Name] = Field(default_factory=_all_series, min_length=1, max_length=100)
    root_breakers: list[Name] = Field(default_factory=_all_series, min_length=1, max_length=100, description="Серии автоматов в ВРУ")
    rcbo: Text = Field("", description="Серия дифавтоматов; пусто — из каталога программы")
    switch: Text = Field("", description="Серия выключателей нагрузки; пусто — из каталога программы")
    meters: Literal["", "Энергомера"] = Field("", description="Чьи счётчики; пусто — тип по ТУ")
    light_mm2: Section = Field(1.5, description="Наименьшее сечение групп освещения, принятое в отделе")
    socket_mm2: Section = Field(2.5, description="Наименьшее сечение розеточных групп, принятое в отделе")
    pipe_step_m: float = Field(0.3, gt=0, le=2, description="Шаг крепления труб")
    arc_protection: bool = Field(True, description="УЗДП по п. 10.14 СП 256")
    selective: bool = Field(False, description="Подбирать питающие автоматы так, чтобы при КЗ ниже они не срабатывали мгновенно")
    burn_by: Literal["own", "backup"] = Field("backup", description="Невозгорание кабеля: по своей или по резервной защите")


class Info(Strict):
    name: Name = "Новый объект"
    code: Text = ""
    stage: Literal["П", "Р"] = "Р"
    floors: int = Field(9, ge=1, le=100)
    levels: list[Name] = Field(default_factory=list, max_length=80, description="Этажи и отметки снизу вверх")
    allowed_kw: float | None = Field(None, gt=0, le=100000, description="Разрешённая мощность по ТУ")
    company: Text = ""
    author: Text = ""
    checker: Text = ""
    chief: Text = ""


class Extra(Strict):
    """Позиция спецификации, которую инженер добавил сам: лоток, светильник, коробка."""

    group: Name = "Материалы"
    name: Name
    mark: Text = ""
    code: Text = ""
    maker: Text = ""
    unit: Name = "шт."
    qty: float = Field(gt=0, le=1e6)
    note: Text = ""


Coordinate = Annotated[float, Field(ge=-1200, le=1200)]
SheetId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,60}$")]


class Mark(Strict):
    """Элемент, который инженер вставил на лист сам.

    Координаты в мм. У элемента, привязанного к линии, они отсчитываются от её места на листе:
    линия сдвинулась — элемент сдвинулся вместе с ней.
    """

    id: Id
    sheet: SheetId
    line_id: Id | None = None
    kind: Literal["symbol", "text", "line", "box"]
    x: Coordinate
    y: Coordinate
    x2: Coordinate = 0
    y2: Coordinate = 0
    symbol: Text = ""
    turn: Literal[0, 90, 180, 270] = 0
    text: Text = ""
    height: float = Field(2.5, ge=1.5, le=20)
    dashed: bool = False
    spec: Text = Field("", description="Наименование для спецификации; пусто — в неё не входит")
    spec_mark: Text = ""

    @model_validator(mode="after")
    def _check(self) -> Mark:
        if self.kind == "text" and not self.text:
            raise ValueError("пустая надпись")
        if self.kind == "symbol" and self.symbol not in table("symbols")["titles"]:
            raise ValueError("такого обозначения нет")
        return self


class Bond(Strict):
    """Часть, которую присоединяют к системе уравнивания потенциалов."""

    name: Name
    kind: Literal["ground", "main", "local"] = Field("main", description="Заземлитель, основная система, дополнительная система")
    conductor: Text = Field("", description="Проводник, заданный инженером; пусто — сечение считает программа")
    length_m: float = Field(0, ge=0, le=5000)


class Accepted(Strict):
    """Замечание, которое инженер принял. Изменилось содержание замечания — решение принимается заново."""

    code: Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]
    title: Name
    board: Id | None = None
    line: Id | None = None
    detail: Annotated[str, Field(max_length=2000), AfterValidator(_plain_text)] = ""
    reason: Name


class Released(Strict):
    """Последний выпуск: отпечатки листов, чтобы показать, какие из них с тех пор изменились."""

    at: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    sheets: dict[SheetId, Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]] = Field(max_length=5000)


class Project(Strict):
    schema_version: Literal[6] = 6
    info: Info = Field(default_factory=Info)
    source: Annotated[Transformer | KnownFault, Field(discriminator="kind")]
    settings: Settings = Field(default_factory=Settings)
    boards: list[Board] = Field(min_length=1, max_length=MAX_BOARDS, description="Первый щит — ВРУ")
    extras: list[Extra] = Field(default_factory=list, max_length=500)
    catalog: list[OwnSeries] = Field(default_factory=list, max_length=200, description="Серии аппаратов из каталогов отдела")
    marks: list[Mark] = Field(default_factory=list, max_length=2000, description="Элементы, вставленные на листы вручную")
    bonds: list[Bond] = Field(default_factory=list, max_length=40, description="Система уравнивания потенциалов")
    supply_pe_mm2: Section | None = Field(None, description="Сечение PE (PEN) вводного кабеля")
    accepted: list[Accepted] = Field(default_factory=list, max_length=2000, description="Замечания, принятые инженером с причиной")
    released: Released | None = Field(None, description="Последний выпуск комплекта")

    @model_validator(mode="after")
    def _check(self) -> Project:
        boards = {b.id: b for b in self.boards}
        if len(boards) != len(self.boards):
            raise ValueError("у щитов повторяются идентификаторы")
        line_ids = [line.id for b in self.boards for line in b.lines]
        if len(set(line_ids)) != len(line_ids):
            raise ValueError("у линий повторяются идентификаторы")
        fed = [line.board_id for b in self.boards for line in b.lines if line.board_id]
        if unknown := set(fed) - boards.keys():
            raise ValueError(f"линия питает несуществующий щит: {', '.join(sorted(unknown))}")
        if len(set(fed)) != len(fed):
            raise ValueError("щит питается по двум линиям: второе питание задаётся признаком АВР")
        if self.boards[0].role != "board" or self.boards[0].floors:
            raise ValueError("первый щит проекта — ВРУ")
        panels = {b.id for b in self.boards if b.role == "flat"}
        if panels & set(fed):
            raise ValueError("квартирный щит — типовой: он назначается квартирам, а не питается отдельной линией")
        if any(x.panel_id and x.panel_id not in panels for b in self.boards for x in b.lines):
            raise ValueError("квартире назначен щит, которого нет")
        self._check_reachable(boards)
        self._check_catalog()
        if len({m.id for m in self.marks}) != len(self.marks):
            raise ValueError("у элементов на схеме повторяются идентификаторы")
        return self

    def _check_catalog(self) -> None:
        every = catalog.of(self)
        if len({s.name for s in every}) != len(every):
            raise ValueError("серия с таким названием уже есть в каталоге")
        kinds = {s.name: s.kind for s in every}
        if any(kinds.get(name) not in catalog.BREAKERS for name in (*self.settings.breakers, *self.settings.root_breakers)):
            raise ValueError("такой серии автоматов нет в каталоге")
        for name, kind in ((self.settings.rcbo, "rcbo"), (self.settings.switch, "switch")):
            if name and kinds.get(name) != kind:
                raise ValueError("такой серии аппаратов нет в каталоге")

    def _check_reachable(self, boards: dict[str, Board]) -> None:
        seen: set[str] = set()
        queue = [self.boards[0].id]
        while queue:
            board_id = queue.pop()
            if board_id in seen:
                raise ValueError("петля в дереве сети")
            seen.add(board_id)
            queue.extend(line.board_id for line in boards[board_id].lines if line.board_id)
        if lost := [b.name for b in self.boards if b.id not in seen and b.role != "flat"]:
            raise ValueError(f"щит без питания: {', '.join(lost)}")
