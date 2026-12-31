"""Лист чертежа: примитивы в миллиметрах, ось Y вверх. Из одного листа получаются SVG и DXF."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

Anchor = Literal["left", "middle", "right"]
FORMATS = {
    "А4": (210.0, 297.0),
    "А3": (420.0, 297.0),
    "А4×3": (630.0, 297.0),
    "А4×4": (841.0, 297.0),
    "А4×5": (1051.0, 297.0),
    "А2": (594.0, 420.0),
    "А3×3": (891.0, 420.0),
    "А3×4": (1189.0, 420.0),
    "А1": (841.0, 594.0),
}
FRAME = (20.0, 5.0, 5.0, 5.0)  # слева, снизу, справа, сверху — ГОСТ Р 21.101
STAMP = (185.0, 55.0)
THIN, NORMAL, THICK = 0.18, 0.35, 0.7


@dataclass(frozen=True, slots=True)
class Segment:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float = THIN
    dashed: bool = False


@dataclass(frozen=True, slots=True)
class Circle:
    x: float
    y: float
    r: float
    width: float = THIN
    filled: bool = False


@dataclass(frozen=True, slots=True)
class Label:
    text: str
    x: float
    y: float
    height: float = 2.5
    anchor: Anchor = "left"
    vertical: bool = False


@dataclass(frozen=True, slots=True)
class Insert:
    """Вставка блока. element_id связывает блок с элементом модели."""

    symbol: str
    x: float
    y: float
    element_id: str = ""
    attributes: tuple[tuple[str, str], ...] = ()
    turn: int = 0  # поворот против часовой стрелки, градусы


@dataclass(frozen=True, slots=True)
class Hit:
    """Область щелчка на экране."""

    kind: Literal["line", "board", "cell", "section", "mark"]
    element_id: str
    x: float
    y: float
    width: float
    height: float
    field: str = ""  # что правится щелчком: длина, нагрузка, кабель, автомат


Primitive = Segment | Circle | Label | Insert


@dataclass(slots=True)
class Sheet:
    id: str
    title: str
    format: str
    items: list[Primitive] = field(default_factory=list)
    hits: list[Hit] = field(default_factory=list)

    @property
    def size(self) -> tuple[float, float]:
        return FORMATS[self.format]

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float = THIN, dashed: bool = False) -> None:
        self.items.append(Segment(x1, y1, x2, y2, width, dashed))

    def box(self, x: float, y: float, w: float, h: float, width: float = THIN, dashed: bool = False) -> None:
        self.line(x, y, x + w, y, width, dashed)
        self.line(x + w, y, x + w, y + h, width, dashed)
        self.line(x + w, y + h, x, y + h, width, dashed)
        self.line(x, y + h, x, y, width, dashed)

    def text(self, text: str, x: float, y: float, height: float = 2.5, anchor: Anchor = "left", vertical: bool = False) -> None:
        if text:
            self.items.append(Label(text, x, y, height, anchor, vertical))

    def dot(self, x: float, y: float) -> None:
        self.items.append(Circle(x, y, 0.7, THIN, True))

    def insert(self, symbol: str, x: float, y: float, element_id: str = "", **attributes: str) -> None:
        self.items.append(Insert(symbol, x, y, element_id, tuple(attributes.items())))


def extent(items: Iterable[Segment | Circle | Label | Insert]) -> tuple[float, float, float, float]:
    """Прямоугольник вокруг примитивов. Ширина надписи — примерная: шрифт известен только при выпуске."""
    xs, ys = [], []
    for item in items:
        if isinstance(item, Segment):
            xs += [item.x1, item.x2]
            ys += [item.y1, item.y2]
        elif isinstance(item, Circle):
            xs += [item.x - item.r, item.x + item.r]
            ys += [item.y - item.r, item.y + item.r]
        elif isinstance(item, Label):
            long = len(item.text) * item.height * 0.72
            start = {"left": 0.0, "middle": -long / 2, "right": -long}[item.anchor]
            along, across = (ys, xs) if item.vertical else (xs, ys)
            origin, level = (item.y, item.x) if item.vertical else (item.x, item.y)
            along += [origin + start, origin + start + long]
            across += [level - item.height, level] if item.vertical else [level, level + item.height]
    return min(xs), min(ys), max(xs), max(ys)


def smallest_format(width: float, height: float, names: tuple[str, ...]) -> str | None:
    """Наименьший по площади формат, куда помещается чертёж."""
    fitting = [n for n in names if FORMATS[n][0] >= width and FORMATS[n][1] >= height]
    return min(fitting, key=lambda n: FORMATS[n][0] * FORMATS[n][1], default=None)


def wrap(text: str, limit: int, rows: int) -> list[str]:
    """Перенос по словам; лишнее обрывается многоточием, а не вылезает из графы."""
    lines = [""]
    for word in text.split():
        candidate = f"{lines[-1]} {word}".strip()
        if len(candidate) <= limit or not lines[-1]:
            lines[-1] = candidate
        else:
            lines.append(word)
    if len(lines) > rows:
        lines = lines[:rows]
        lines[-1] = lines[-1][: limit - 1] + "…"
    return [line if len(line) <= limit else line[: limit - 1] + "…" for line in lines]
