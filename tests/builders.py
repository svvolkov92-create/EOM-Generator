"""Короткая запись проектов для тестов."""

from __future__ import annotations

from itertools import count
from typing import Any

from eom_core.model import Project

_ids = count(1)
KNOWN = {"kind": "known", "ik3_ka": 6, "ik1_ka": 3.5, "origin": "тест"}


def route(length: float, way: str = "tray") -> list[dict[str, Any]]:
    return [{"way": way, "length_m": length}]


def load(name: str, kind: str, kw: float = 0, qty: int = 1, phase: str = "ABC", length: float = 20, **extra: Any) -> dict[str, Any]:
    fields = {k: extra.pop(k) for k in list(extra) if k in LINE_FIELDS}
    return {"id": f"l{next(_ids)}", "name": name, "phase": phase, "route": route(length), **fields, "load": {"kind": kind, "qty": qty, "unit_kw": kw, **extra}}


def feed(board_id: str, length: float = 20, **extra: Any) -> dict[str, Any]:
    return {"id": f"f_{board_id}", "name": f"Питание {board_id}", "board_id": board_id, "route": route(length), **extra}


def project(
    boards: dict[str, list[dict[str, Any]]],
    *,
    source: dict[str, Any] | None = None,
    info: dict[str, Any] | None = None,
    extra: dict[str, dict[str, Any]] | None = None,
    **settings: Any,
) -> Project:
    """extra — признаки щитов: {"p": {"role": "fire"}}."""
    return Project.model_validate(
        {
            "source": source or KNOWN,
            "info": info or {},
            "settings": settings,
            "boards": [{"id": key, "name": key, "lines": lines, **(extra or {}).get(key, {})} for key, lines in boards.items()],
        }
    )


LINE_FIELDS = {
    "section",
    "reserved",
    "moment_length_m",
    "ambient_c",
    "grouped",
    "brand",
    "fixed",
    "arc",
    "device_a",
    "cable_mm2",
    "override_reason",
    "route",
    "build",
    "panel_id",
    "level",
    "position",
    "origin",
    "control",
    "control_m",
}
