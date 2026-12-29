"""Модель проекта: щиты, линии, электроприёмники.

Проект приходит из файла или с экрана, поэтому каждое поле ограничено: неизвестные поля,
NaN, бесконечности и управляющие символы отклоняются до расчёта.
"""

from __future__ import annotations

import unicodedata
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

MAX_BOARDS = 500
MAX_LINES = 200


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


Section = Annotated[float, AfterValidator(_standard_section)]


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
Laying = Literal["E", "C", "B2", "A2", "D1"]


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


class Line(Strict):
    id: Id
    name: Name
    board_id: Id | None = None
    load: Load | None = None
    phase: Phase = Phase.ABC
    section: Literal[1, 2] = Field(1, description="Секция шин щита")
    reserved: bool = Field(False, description="Второе питание через АВР")
    length_m: float = Field(0, ge=0, le=5000)
    moment_length_m: float | None = Field(None, ge=0, le=5000, description="Приведённая длина для ΔU")
    laying: Laying = "E"
    ambient_c: int = Field(25, ge=10, le=60)
    grouped: int = Field(1, ge=1, le=20, description="Число цепей, проложенных вместе")
    metal: Metal = "cu"
    device_a: int | None = Field(None, ge=1, le=1600, description="Номинал, заданный инженером")
    cable_mm2: Section | None = None
    override_reason: Text = ""

    @model_validator(mode="after")
    def _check(self) -> Line:
        if (self.board_id is None) == (self.load is None):
            raise ValueError("линия питает либо щит, либо электроприёмник")
        if (self.device_a or self.cable_mm2) and not self.override_reason:
            raise ValueError("для своего номинала или сечения нужна причина")
        if self.moment_length_m is not None and self.moment_length_m > self.length_m:
            raise ValueError("приведённая длина больше полной")
        return self


class Board(Strict):
    id: Id
    name: Name
    lines: list[Line] = Field(default_factory=list, max_length=MAX_LINES)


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
    arc_protection: bool = Field(True, description="УЗДП по п. 10.14 СП 256")


class Info(Strict):
    name: Name = "Новый объект"
    code: Text = ""
    stage: Literal["П", "Р"] = "Р"
    floors: int = Field(9, ge=1, le=100)
    allowed_kw: float | None = Field(None, gt=0, le=100000, description="Разрешённая мощность по ТУ")
    company: Text = ""
    author: Text = ""
    checker: Text = ""
    chief: Text = ""


class Project(Strict):
    schema_version: Literal[1] = 1
    info: Info = Field(default_factory=Info)
    source: Annotated[Transformer | KnownFault, Field(discriminator="kind")]
    settings: Settings = Field(default_factory=Settings)
    boards: list[Board] = Field(min_length=1, max_length=MAX_BOARDS, description="Первый щит — ВРУ")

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
        self._check_reachable(boards)
        return self

    def _check_reachable(self, boards: dict[str, Board]) -> None:
        seen: set[str] = set()
        queue = [self.boards[0].id]
        while queue:
            board_id = queue.pop()
            if board_id in seen:
                raise ValueError("петля в дереве сети")
            seen.add(board_id)
            queue.extend(line.board_id for line in boards[board_id].lines if line.board_id)
        if lost := [b.name for b in self.boards if b.id not in seen]:
            raise ValueError(f"щит без питания: {', '.join(lost)}")
