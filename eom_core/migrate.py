"""Проекты прежних версий приводятся к текущей модели."""

from __future__ import annotations

import copy
from typing import Any

WAYS = {"E": "tray", "C": "wall", "B2": "pvc", "A2": "insulated", "D1": "ground"}


def migrate(data: Any) -> Any:
    """Непонятное возвращается как есть: ошибку назовёт проверка модели."""
    if not isinstance(data, dict) or data.get("schema_version", 1) != 1:
        return data
    result = copy.deepcopy(data)
    boards = result.get("boards")
    for board in boards if isinstance(boards, list) else []:
        lines = board.get("lines") if isinstance(board, dict) else None
        for line in lines if isinstance(lines, list) else []:
            if isinstance(line, dict):
                _line(line)
    result["schema_version"] = 2
    return result


def _line(line: dict[str, Any]) -> None:
    """Версия 1 → 2: длина и способ прокладки стали участками трассы, материал жил — маркой."""
    way = WAYS.get(line.pop("laying", "E"), "tray")
    line.setdefault("route", [{"way": way, "length_m": line.pop("length_m", 0)}])
    if line.pop("metal", "cu") == "al":
        line["brand"] = "АВВГнг(А)-LS"
