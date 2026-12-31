"""Проекты прежних версий приводятся к текущей модели, шаг за шагом."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

WAYS = {"E": "tray", "C": "wall", "B2": "pvc", "A2": "insulated", "D1": "ground"}


def migrate(data: Any) -> Any:
    """Непонятное возвращается как есть: ошибку назовёт проверка модели."""
    if not isinstance(data, dict) or data.get("schema_version", 1) not in (1, 2, 3, 4):
        return data
    result = copy.deepcopy(data)
    if result.get("schema_version", 1) == 1:
        for line in _lines(result):
            _to_second(line)
    if result.get("schema_version", 1) < 3:
        _to_third(result)
    result["schema_version"] = 5  # в четвёртой и пятой версиях только новые поля
    return result


def _boards(data: dict[str, Any]) -> list[dict[str, Any]]:
    boards = data.get("boards")
    return [b for b in boards if isinstance(b, dict)] if isinstance(boards, list) else []


def _lines(data: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for board in _boards(data):
        lines = board.get("lines")
        yield from (x for x in lines if isinstance(x, dict)) if isinstance(lines, list) else ()


def _to_second(line: dict[str, Any]) -> None:
    """Длина и способ прокладки стали участками трассы, материал жил — маркой."""
    way = WAYS.get(line.pop("laying", "E"), "tray")
    line.setdefault("route", [{"way": way, "length_m": line.pop("length_m", 0)}])
    if line.pop("metal", "cu") == "al":
        line["brand"] = "АВВГнг(А)-LS"


def _to_third(data: dict[str, Any]) -> None:
    """Единица в «кабелей вместе» была значением по умолчанию, а не решением инженера: теперь спрашивается у щита.

    Панель ПЭСПЗ стала признаком щита. Раньше её выдавало питание через АВР и нагрузка СПЗ.
    """
    reserved = set()
    for line in _lines(data):
        if line.get("grouped") == 1:
            line["grouped"] = None
        if line.get("reserved") and isinstance(line.get("board_id"), str):
            reserved.add(line["board_id"])
    for board in _boards(data):
        lines = board.get("lines")
        loads = [x.get("load") for x in lines if isinstance(x, dict)] if isinstance(lines, list) else []
        fire = any(isinstance(x, dict) and (x.get("fire_safety") or x.get("kind") in ("fire", "emergency")) for x in loads)
        if board.get("id") in reserved and fire:
            board.setdefault("role", "fire")
