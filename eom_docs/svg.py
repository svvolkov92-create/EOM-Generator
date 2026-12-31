"""Лист в SVG для экрана. Текст проекта экранируется, стилей и скриптов внутри нет."""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from .sheet import Circle, Insert, Label, Segment, Sheet
from .symbols import placed

FONT = "ISOCPEUR, 'Arial Narrow', Arial, sans-serif"
ANCHORS = {"left": "start", "middle": "middle", "right": "end"}
CAP = 1.36  # высота прописной буквы → кегль


def render(sheet: Sheet) -> str:
    width, height = sheet.size
    body = "".join(_item(item, 0, 0, height) for item in sheet.items)
    hits = "".join(
        f'<rect class="hit" data-kind="{h.kind}" data-id={quoteattr(h.element_id)} data-field="{h.field}" x="{h.x:.2f}" y="{height - h.y - h.height:.2f}" '
        f'width="{h.width:.2f}" height="{h.height:.2f}" fill="transparent"/>'
        for h in sheet.hits
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" role="img" aria-label={quoteattr(sheet.title)}>'
        f'<g stroke="#111" fill="none" stroke-linecap="round" font-family="{FONT}">{body}</g>{hits}</svg>'
    )


def icon(item: Insert, size: float, title: str) -> str:
    """Одно обозначение квадратом: для палитры вставки."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size:g} {size:g}" role="img" aria-label={quoteattr(title)}>'
        f'<g stroke="#111" fill="none" stroke-linecap="round" font-family="{FONT}">{_item(item, 0, 0, size)}</g></svg>'
    )


def _item(item: Segment | Circle | Label | Insert, dx: float, dy: float, height: float) -> str:
    if isinstance(item, Insert):
        return "".join(_item(part, dx, dy, height) for part in placed(item))
    if isinstance(item, Segment):
        dash = ' stroke-dasharray="4 2"' if item.dashed else ""
        return f'<path d="M{item.x1 + dx:.2f} {height - item.y1 - dy:.2f}L{item.x2 + dx:.2f} {height - item.y2 - dy:.2f}" stroke-width="{item.width:g}"{dash}/>'
    x, y = item.x + dx, height - item.y - dy
    if isinstance(item, Circle):
        fill = ' fill="#111"' if item.filled else ""
        return f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{item.r:g}" stroke-width="{item.width:g}"{fill}/>'
    turn = f' transform="rotate(-90 {x:.2f} {y:.2f})"' if item.vertical else ""
    return (
        f'<text x="{x:.2f}" y="{y:.2f}" font-size="{item.height * CAP:.2f}" text-anchor="{ANCHORS[item.anchor]}" '
        f'stroke="none" fill="#111"{turn}>{escape(item.text)}</text>'
    )
