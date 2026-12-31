"""Лист в DXF: слои, стиль ISOCPEUR, блоки с атрибутами и идентификатором элемента модели."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf.enums import TextEntityAlignment
from ezdxf.layouts.base import BaseLayout

from .sheet import Circle, Insert, Label, Segment, Sheet
from .symbols import SYMBOLS, placed

STYLE = "EOM"
GAP = 40.0  # между листами в пространстве модели
LAYERS = {"EOM_THIN": 18, "EOM_LINE": 35, "EOM_THICK": 70, "EOM_TEXT": 18, "EOM_SYMBOL": 35}
ALIGN = {"left": TextEntityAlignment.LEFT, "middle": TextEntityAlignment.CENTER, "right": TextEntityAlignment.RIGHT}


def write(sheets: Sequence[Sheet], path: Path) -> None:
    """Все листы — в пространстве модели слева направо, масштаб 1:1, единицы — мм."""
    doc = ezdxf.new("R2013", setup=False)  # type: ignore[attr-defined]
    doc.units = ezdxf.units.MM
    doc.linetypes.add("EOM_DASHED", [6.0, 4.0, -2.0])
    doc.styles.new(STYLE, dxfattribs={"font": "isocpeur.ttf"})
    for name, weight in LAYERS.items():
        doc.layers.add(name, lineweight=weight)
    for name, parts in SYMBOLS.items():
        block = doc.blocks.new(f"EOM_{name}")
        for part in parts:
            _draw(block, part, 0, "EOM_SYMBOL")
    turned = {(i.symbol, i.turn) for s in sheets for i in s.items if isinstance(i, Insert) and i.turn}
    for symbol, turn in sorted(turned):  # поворот — отдельным блоком: надписи внутри остаются горизонтальными
        block = doc.blocks.new(_block(symbol, turn))
        for part in placed(Insert(symbol, 0, 0, turn=turn)):
            _draw(block, part, 0, "EOM_SYMBOL")
    offset = 0.0
    model = doc.modelspace()
    for sheet in sheets:
        for item in sheet.items:
            _draw(model, item, offset)
        offset += sheet.size[0] + GAP
    doc.saveas(path)


def _draw(layout: BaseLayout, item: Segment | Circle | Label | Insert, dx: float, layer: str | None = None) -> None:
    if isinstance(item, Segment):
        attributes: dict[str, Any] = {"layer": layer or _layer(item.width)}
        if item.dashed:
            attributes["linetype"] = "EOM_DASHED"
        layout.add_line((item.x1 + dx, item.y1), (item.x2 + dx, item.y2), attributes)
    elif isinstance(item, Circle):
        layout.add_circle((item.x + dx, item.y), item.r, {"layer": layer or _layer(item.width)})
        if item.filled:
            hatch = layout.add_hatch(color=7, dxfattribs={"layer": layer or "EOM_THIN"})
            hatch.paths.add_edge_path().add_arc((item.x + dx, item.y), item.r, 0, 360)
    elif isinstance(item, Label):
        text = layout.add_text(item.text, height=item.height, rotation=90 if item.vertical else 0, dxfattribs={"layer": layer or "EOM_TEXT", "style": STYLE})
        text.set_placement((item.x + dx, item.y), align=ALIGN[item.anchor])
    else:
        _insert(layout, item, dx)


def _insert(layout: BaseLayout, item: Insert, dx: float) -> None:
    insert = layout.add_blockref(_block(item.symbol, item.turn), (item.x + dx, item.y), {"layer": "EOM_SYMBOL"})
    values = (("ID", item.element_id), *item.attributes) if item.element_id else item.attributes
    for tag, value in values:
        # Подписи на листе — обычный текст, а атрибуты хранят данные для обновления из модели.
        attribute = insert.add_attrib(tag, value, (item.x + dx, item.y), {"height": 2, "style": STYLE, "layer": "EOM_TEXT"})
        attribute.is_invisible = True


def _block(symbol: str, turn: int) -> str:
    return f"EOM_{symbol}_{turn}" if turn else f"EOM_{symbol}"


def _layer(width: float) -> str:
    return "EOM_THICK" if width >= 0.7 else "EOM_LINE" if width >= 0.3 else "EOM_THIN"
