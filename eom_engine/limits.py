"""Пределы полей для экрана: неверное число объясняется у самого поля и в проект не попадает.

Берутся из модели, поэтому разойтись с ней не могут. Связи между полями проверяет сама модель.
"""

from __future__ import annotations

from functools import cache

from annotated_types import Ge, Gt, Le, Lt, MaxLen, MinLen
from pydantic import BaseModel

from eom_core.model import Board, Bond, Extra, FixedLoad, Floor, Info, KnownFault, Line, Load, Mark, Segment, Settings, Transformer

Limit = dict[str, float | bool]
# Начало пути поля на экране — модель. Номера в списках экран заменяет звёздочкой.
PLACES: dict[str, type[BaseModel]] = {
    "line/": Line,
    "line/load.": Load,
    "line/route.*.": Segment,
    "line/fixed.": FixedLoad,
    "board/": Board,
    "board/floors.*.": Floor,
    "info.": Info,
    "settings.": Settings,
    "source.": Transformer,
    "extras.*.": Extra,
    "bonds.*.": Bond,
    "marks.*.": Mark,
}
NAMES = {Ge: ("ge", "min"), Gt: ("gt", "above"), Le: ("le", "max"), Lt: ("lt", "below"), MinLen: ("min_length", "least"), MaxLen: ("max_length", "longest")}


@cache
def of_project() -> dict[str, Limit]:
    found = {f"{place}{name}": limit for place, model in PLACES.items() for name, limit in _fields(model).items()}
    # Токи КЗ и трансформатор — два вида одного раздела, поля у них разные.
    return found | {f"source.{name}": limit for name, limit in _fields(KnownFault).items()}


def _fields(model: type[BaseModel]) -> dict[str, Limit]:
    found = {}
    for name, field in model.model_fields.items():
        limit: Limit = {}
        for rule in field.metadata:
            for kind, (attribute, title) in NAMES.items():
                if isinstance(rule, kind) and not (title in ("least", "longest") and field.annotation is not str):
                    limit[title] = getattr(rule, attribute)
        if field.annotation in (int, int | None):
            limit["whole"] = True
        if limit:
            found[name] = limit
    return found
