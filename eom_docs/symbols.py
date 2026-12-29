"""Условные обозначения.

У аппаратов базовая точка — нижний вывод, высота 14 мм. У потребителей — верх: линия приходит сверху от шин.
"""

from __future__ import annotations

import math
from itertools import pairwise

from .sheet import NORMAL, THIN, Circle, Label, Segment

Part = Segment | Circle | Label
DEVICE_HEIGHT = 14.0


def _polyline(points: list[tuple[float, float]], width: float = THIN) -> list[Part]:
    return [Segment(*a, *b, width) for a, b in pairwise(points)]


def _rectangle(x: float, y: float, w: float, h: float, width: float = NORMAL) -> list[Part]:
    return _polyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], width)


def _ellipse(x: float, y: float, a: float, b: float) -> list[Part]:
    return _polyline([(x + a * math.cos(i * math.pi / 8), y + b * math.sin(i * math.pi / 8)) for i in range(17)])


def _contact(y: float) -> list[Part]:
    return [Segment(0, 0, 0, y, NORMAL), Segment(0, y, -3.2, y + 6.2, NORMAL), Segment(0, y + 7, 0, DEVICE_HEIGHT, NORMAL)]


def _breaker() -> list[Part]:
    trip = _polyline([(-1.2, 5.6), (-0.3, 6.1), (-1.3, 7.9), (-2.2, 7.4), (-1.2, 5.6)], NORMAL)
    cross: list[Part] = [Segment(-1, 10, 1, 12, NORMAL), Segment(-1, 12, 1, 10, NORMAL)]
    return [Segment(0, 0, 0, 4, NORMAL), Segment(0, 4, -3.2, 10.2, NORMAL), Segment(0, 11, 0, DEVICE_HEIGHT, NORMAL), *trip, *cross]


def _contactor() -> list[Part]:
    """Контакт контактора: высота 8 мм, база — нижний вывод."""
    half = [(1.2 * math.cos(math.pi * i / 6 + math.pi / 2), 6.2 + 1.2 * math.sin(math.pi * i / 6 + math.pi / 2)) for i in range(7)]
    return [Segment(0, 0, 0, 1.5, NORMAL), Segment(0, 1.5, -2.6, 5.4, NORMAL), Segment(0, 6.2, 0, 8, NORMAL), *_polyline(half, NORMAL)]


def _changeover() -> list[Part]:
    """Переключатель вводов: общий вывод внизу, слева и справа — два ввода, замкнут левый."""
    return [
        Segment(0, 0, 0, 3, NORMAL),
        Segment(0, 3, -4, 9.5, NORMAL),
        Segment(-4, 9.5, -4, 14, NORMAL),
        Segment(4, 9.5, 4, 14, NORMAL),
        Circle(0, 3, 0.7, NORMAL),
        Circle(-4, 9.5, 0.7, NORMAL),
        Circle(4, 9.5, 0.7, NORMAL),
    ]


def _arrester() -> list[Part]:
    """Предохранитель и УЗИП с выводом на PE: база — верх, высота 24 мм."""
    return [
        Segment(0, 0, 0, -3, NORMAL),
        *_rectangle(-1.3, -9, 2.6, 6),
        Segment(0, -3, 0, -12, THIN),
        *_rectangle(-2, -20, 4, 8),
        Segment(-3, -19, 3, -13, NORMAL),
        Segment(0, -20, 0, -24, NORMAL),
    ]


def _lamp() -> list[Part]:
    d = 3.2 * math.sqrt(0.5)
    return [Circle(0, -3.2, 3.2, NORMAL), Segment(-d, -3.2 - d, d, -3.2 + d), Segment(-d, -3.2 + d, d, -3.2 - d)]


def _socket() -> list[Part]:
    arc = [(3.2 * math.cos(math.pi * i / 10), -5 + 3.2 * math.sin(math.pi * i / 10)) for i in range(11)]
    return [Segment(0, 0, 0, -1.8, NORMAL), *_polyline(arc, NORMAL), Segment(-3.2, -5, 3.2, -5, NORMAL)]


def _heater() -> list[Part]:
    return [*_rectangle(-4, -4, 8, 4), *(Segment(x, -4, x, 0) for x in (-2.0, 0.0, 2.0))]


SYMBOLS: dict[str, list[Part]] = {
    "BREAKER": _breaker(),
    "SWITCH": [*_contact(4), Segment(-1.3, DEVICE_HEIGHT - 3, 1.3, DEVICE_HEIGHT - 3, NORMAL), Circle(0, DEVICE_HEIGHT - 3.7, 0.7, NORMAL)],
    "CONTACTOR": _contactor(),
    "CHANGEOVER": _changeover(),
    "SPD": _arrester(),
    "RCD": _ellipse(0, 0, 3.2, 1.2),
    "METER": [*_rectangle(-4, 0, 8, 8), Segment(-4, 6, 4, 6), Label("Wh", 0, 1.8, 3, "middle")],
    "ATS": [*_rectangle(-6, 0, 12, 6), Label("АВР", 0, 1.6, 3, "middle")],
    "MOTOR": [Circle(0, -3.6, 3.6, NORMAL), Label("М", 0, -5.2, 3.5, "middle")],
    "LAMP": _lamp(),
    "SOCKET": _socket(),
    "HEATER": _heater(),
    "BOARD": [*_rectangle(-5, -5, 10, 5), Segment(-4.4, -3.9, 4.4, -3.9, 1.2), Segment(-4.4, -4.5, 4.4, -4.5, 0.7)],
    "FLATS": [*_rectangle(-5, -6, 10, 6), Label("ЩК", 0, -4.4, 3, "middle")],
    "LOAD": _rectangle(-4, -5, 8, 5),
}
