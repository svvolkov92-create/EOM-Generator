"""Длины линий с плана. Инженер рисует трассы полилиниями на слоях, названных обозначениями линий."""

from __future__ import annotations

import math
from itertools import pairwise
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf.document import Drawing
from ezdxf.entities.dxfentity import DXFEntity
from ezdxf.lldxf.const import DXFError
from ezdxf.math import Vec3

from eom_core.model import Board, Line, Project
from eom_docs.tables import short_name

from .files import FileProblem, checked

MAX_BYTES = 300 * 1024 * 1024
MAX_ENTITIES = 2_000_000
PREFIX = "ЭОМ "
FORBIDDEN = str.maketrans(dict.fromkeys('<>/\\":;?*|=`,', "_"))
METRES = {"mm": 0.001, "cm": 0.01, "m": 1.0}
UNITS = {4: "mm", 5: "cm", 6: "m"}
CURVES = {"LINE", "LWPOLYLINE", "POLYLINE", "ARC", "SPLINE"}
COLORS = (1, 2, 3, 4, 5, 6, 30, 40, 80, 140, 200, 220)


def layer(board: Board, number: int) -> str:
    """Имя слоя: «ЭОМ ЩС-ОДН-6» — то же обозначение, что в кабельном журнале."""
    return (PREFIX + f"{short_name(board)}-{number}").translate(FORBIDDEN)


def _lines(project: Project) -> dict[str, tuple[Board, Line]]:
    return {layer(b, i).casefold(): (b, x) for b in project.boards for i, x in enumerate(b.lines, 1)}


def template(project: Project, path: Path) -> None:
    """Чертёж со слоями всех линий: его вставляют в план и рисуют трассы на нужном слое."""
    doc = ezdxf.new("R2013", setup=False)  # type: ignore[attr-defined]
    doc.units = ezdxf.units.MM
    model = doc.modelspace()
    y = 0.0
    index = 0
    for board in project.boards:
        for number, line in enumerate(board.lines, 1):
            name = layer(board, number)
            if name in doc.layers:
                continue
            doc.layers.add(name, color=COLORS[index % len(COLORS)])
            model.add_text(f"{name}: {line.name}", height=250, dxfattribs={"layer": name}).set_placement((0, y))
            y -= 500
            index += 1
    doc.saveas(path)


def read(project: Project, path: str, unit: str, extra_m: float) -> dict[str, Any]:
    """Сравнить длины на плане с проектом. Проект не меняется."""
    doc = _open(path)
    if unit not in METRES:
        unit = UNITS.get(doc.units, "mm")
    known = _lines(project)
    totals: dict[str, float] = {}
    names: dict[str, str] = {}
    for count, entity in enumerate(doc.modelspace()):
        if count > MAX_ENTITIES:
            raise FileProblem("В чертеже слишком много объектов. Оставьте в файле только трассы.")
        name = str(entity.dxf.get("layer", ""))
        if not name.casefold().startswith(PREFIX.casefold()) or entity.dxftype() not in CURVES:
            continue
        key = name.casefold()
        totals[key] = totals.get(key, 0.0) + _length(entity) * METRES[unit]
        names[key] = name
    rows, unknown = [], []
    for key, total in sorted(totals.items(), key=lambda x: names[x[0]]):
        if key not in known:
            unknown.append(names[key])
            continue
        board, line = known[key]
        now = round(total + extra_m, 1)
        reason = "" if len(line.route) == 1 else "Несколько участков: длину каждого задайте вручную"
        if now > 5000:
            reason = "Больше 5000 м: проверьте единицы чертежа"
        rows.append({"line": line.id, "layer": names[key], "name": line.name, "board": board.name, "was": line.length_m, "now": now, "problem": reason})
    if not totals:
        raise FileProblem(f"На плане нет линий на слоях «{PREFIX}…». Возьмите файл со слоями и начертите трассы на них.")
    missing = [layer(b, i) for b in project.boards for i, x in enumerate(b.lines, 1) if layer(b, i).casefold() not in totals]
    return {"rows": rows, "unknown": unknown, "missing": missing, "unit": unit}


def _open(path: str) -> Drawing:
    target = checked(path, ".dxf")
    try:
        if target.stat().st_size > MAX_BYTES:
            raise FileProblem("Файл больше 300 МБ. Сохраните в отдельный DXF только трассы.")
        return ezdxf.readfile(target)  # type: ignore[attr-defined]
    except OSError as exc:
        raise FileProblem(f"Файл не читается: {exc.strerror or 'это не DXF'}.") from exc
    except (DXFError, ValueError, UnicodeError, IndexError, KeyError) as exc:
        raise FileProblem("Файл не похож на чертёж DXF. Сохраните план из nanoCAD или AutoCAD как DXF 2013.") from exc


def _length(entity: DXFEntity) -> float:
    kind = entity.dxftype()
    if kind == "LINE":
        return float(entity.dxf.start.distance(entity.dxf.end))
    if kind == "ARC":
        return float(entity.dxf.radius * math.radians((entity.dxf.end_angle - entity.dxf.start_angle) % 360))
    if kind == "SPLINE":
        return _along(list(entity.flattening(1.0)))  # type: ignore[attr-defined]
    return sum(_length(part) for part in entity.virtual_entities())  # type: ignore[attr-defined, misc]


def _along(points: list[Vec3]) -> float:
    return float(sum(a.distance(b) for a, b in pairwise(points)))
