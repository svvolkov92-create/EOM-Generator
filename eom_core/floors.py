"""Анкета этажных щитов: из десятка ответов — стояки, щиты и линии к квартирам."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .model import Board, Brand, Floor, Id, Kind, Line, Load, Name, Phase, Project, Segment, Strict, Way
from .tree import SINGLE


class FloorForm(Strict):
    parent_id: Id
    first_floor: int = Field(2, ge=1, le=100)
    last_floor: int = Field(9, ge=1, le=100)
    boards_per_floor: int = Field(1, ge=1, le=8, description="Щитов ЩЭ на этаже, по одному на стояк")
    flats_per_board: int = Field(4, ge=1, le=12)
    floors_per_riser: int = Field(6, ge=1, le=60, description="Сколько этажей питает одна линия")
    first_flat: int = Field(1, ge=1, le=100000)
    stove: Literal["electric", "gas", "lpg"] = "electric"
    three_phase_flats: bool = False
    floor_height_m: float = Field(3, gt=0, le=10)
    base_m: float = Field(30, ge=0, le=1000, description="От щита питания до щита первого из этажей")
    flat_line_m: float = Field(10, gt=0, le=200)
    riser_way: Way = Way.TRAY
    flat_way: Way = Way.PVC
    flat_diameter_mm: int | None = Field(32, ge=10, le=250)
    riser_brand: Brand | None = None
    arc: bool = Field(True, description="УЗДП на вводе квартиры в этажном щите")
    replace_flats: bool = Field(False, description="Убрать прежние линии квартир у этого щита")
    mask: Name = "ЩЭ{этаж}.{щит}"

    @model_validator(mode="after")
    def _check(self) -> FloorForm:
        if self.last_floor < self.first_floor:
            raise ValueError("последний этаж ниже первого")
        if "{этаж}" not in self.mask or (self.boards_per_floor > 1 and "{щит}" not in self.mask):
            raise ValueError("в обозначении щита нужны {этаж} и {щит}, иначе имена повторятся")
        return self


def generate(project: Project, form: FloorForm) -> Project:
    """Новый проект со стояками. Каждый стояк — одна запись с перечнем этажных щитов."""
    parent = next((b for b in project.boards if b.id == form.parent_id), None)
    if parent is None or parent.floors:
        raise ValueError("щита питания нет в проекте")
    data = project.model_copy(deep=True)
    target = next(b for b in data.boards if b.id == form.parent_id)
    removed: set[str] = set()
    if form.replace_flats:
        removed = _drop_flats(data, target)
    used = {b.id for b in data.boards} | {x.id for b in data.boards for x in b.lines}
    two_sections = target is data.boards[0] and len({x.section for x in target.lines}) > 1
    groups = _groups(form)
    boards, feeders = [], []
    for index, (stand, floors) in enumerate(((s, g) for s in range(1, form.boards_per_floor + 1) for g in groups), 1):
        board = _board(form, index, stand, floors, used)
        boards.append(board)
        section: Literal[1, 2] = 2 if two_sections and index % 2 == 0 else 1
        feeders.append(_feeder(form, board, index, floors, section, used))
    # Проверка модели: общее число щитов и линий, уникальность, связность.
    return Project.model_validate(
        {
            **data.model_dump(),
            "boards": [
                {**b.model_dump(), "lines": [x.model_dump() for x in ([*feeders, *b.lines] if b.id == target.id else b.lines)]}
                for b in data.boards
                if b.id not in removed
            ]
            + [b.model_dump() for b in boards],
        }
    )


def _drop_flats(project: Project, target: Board) -> set[str]:
    floor_boards = {b.id for b in project.boards if b.floors}
    removed = {x.board_id for x in target.lines if x.board_id in floor_boards}
    target.lines = [x for x in target.lines if x.board_id not in removed and not (x.load and x.load.kind is Kind.FLATS)]
    return {x for x in removed if x}


def _groups(form: FloorForm) -> list[list[int]]:
    floors = list(range(form.first_floor, form.last_floor + 1))
    return [floors[i : i + form.floors_per_riser] for i in range(0, len(floors), form.floors_per_riser)]


def _new_id(prefix: str, used: set[str]) -> str:
    number = 1
    while f"{prefix}{number}" in used:
        number += 1
    used.add(f"{prefix}{number}")
    return f"{prefix}{number}"


def _board(form: FloorForm, index: int, stand: int, floors: list[int], used: set[str]) -> Board:
    per_floor = form.boards_per_floor * form.flats_per_board
    lines = []
    for flat in range(form.flats_per_board):
        lines.append(
            Line(
                id=_new_id("kv", used),
                name=f"Квартира {flat + 1}",
                load=Load(kind=Kind.FLATS, qty=1, stove=form.stove),
                phase=Phase.ABC if form.three_phase_flats else SINGLE[flat % 3],
                route=[Segment(way=form.flat_way, length_m=form.flat_line_m, diameter_mm=form.flat_diameter_mm)],
                arc=form.arc and not form.three_phase_flats,
            )
        )
    return Board(
        id=_new_id("floor", used),
        name=f"Стояк {index}, этажи {floors[0]}–{floors[-1]}" if len(floors) > 1 else f"Стояк {index}, этаж {floors[0]}",
        lines=lines,
        floors=[
            Floor(
                number=n,
                name=form.mask.replace("{этаж}", str(n)).replace("{щит}", str(stand)),
                offset_m=(n - floors[0]) * form.floor_height_m,
                first_flat=form.first_flat + (n - form.first_floor) * per_floor + (stand - 1) * form.flats_per_board,
            )
            for n in floors
        ],
    )


def _feeder(form: FloorForm, board: Board, index: int, floors: list[int], section: Literal[1, 2], used: set[str]) -> Line:
    length = form.base_m + (floors[-1] - form.first_floor) * form.floor_height_m
    return Line(
        id=_new_id("riser", used),
        name=f"Питающая линия квартир, {board.name[0].lower()}{board.name[1:]}",
        board_id=board.id,
        section=section,
        route=[Segment(way=form.riser_way, length_m=length)],
        brand=form.riser_brand,
    )


def flat_number(board: Board, floor_index: int, line_index: int) -> int:
    return board.floors[floor_index].first_flat + line_index
