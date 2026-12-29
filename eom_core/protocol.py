"""Протокол расчёта: каждое число хранит формулу, подстановку и источник."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Step:
    title: str
    formula: str
    substitution: str
    value: float
    unit: str
    source: str = ""


def num(value: float, digits: int = 2) -> str:
    """Число для документа: запятая, без хвостовых нулей."""
    text = f"{value:.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text.replace(".", ",")
