"""Работа с файлами проекта и комплекта.

Путь приходит с экрана, поэтому проверяется здесь: только абсолютный, только своё расширение,
папка должна существовать. Запись — через временный файл, чтобы сбой не испортил прежний.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from eom_core.migrate import migrate
from eom_core.model import Project
from eom_core.protocol import num

PROJECT_SUFFIX = ".eom"
MAX_PROJECT_BYTES = 20 * 1024 * 1024
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class FileProblem(Exception):
    """Понятная пользователю причина, по которой файл не прочитан или не записан."""


def checked(path: str, suffix: str) -> Path:
    target = Path(path)
    if not target.is_absolute() or "\x00" in path or ".." in target.parts:
        raise FileProblem("Нужен полный путь к файлу.")
    if target.suffix.lower() != suffix:
        raise FileProblem(f"Ожидается файл {suffix}.")
    if target.stem.lower() in RESERVED:
        raise FileProblem("Такое имя файла в Windows занято системой.")
    return target


def folder(path: str) -> Path:
    target = Path(path)
    if not target.is_absolute() or ".." in target.parts or not target.is_dir():
        raise FileProblem("Папка не найдена.")
    return target


def load_project(path: str) -> Project:
    target = checked(path, PROJECT_SUFFIX)
    try:
        if target.stat().st_size > MAX_PROJECT_BYTES:
            raise FileProblem("Файл проекта больше 20 МБ, это не похоже на проект.")
        raw = target.read_bytes()
    except OSError as exc:
        raise FileProblem(f"Файл не читается: {exc.strerror}.") from exc
    try:
        return Project.model_validate(migrate(json.loads(raw)))
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as exc:
        raise FileProblem("Файл повреждён: это не проект ЭОМ-Конструктора.") from exc
    except ValidationError as exc:
        raise FileProblem(f"Файл повреждён или создан другой программой: {describe(exc)}") from exc


def save_project(project: Project, path: str) -> Path:
    target = checked(path, PROJECT_SUFFIX)
    data = project.model_dump_json(indent=1, exclude_defaults=False)
    return replace(target, lambda temporary: temporary.write_text(data, encoding="utf-8"))


def replace(target: Path, write: Callable[[Path], object]) -> Path:
    """Записать рядом и подменить одним действием."""
    if not target.parent.is_dir():
        raise FileProblem("Папка не найдена.")
    handle, name = tempfile.mkstemp(prefix=".eom-", suffix=target.suffix, dir=target.parent)
    os.close(handle)
    temporary = Path(name)
    try:
        write(temporary)
        temporary.replace(target)
    except PermissionError as exc:
        raise FileProblem(f"Файл «{target.name}» занят другой программой или защищён от записи.") from exc
    except OSError as exc:
        raise FileProblem(f"Файл «{target.name}» не записан: {exc.strerror}.") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return target


FIELDS = {
    "name": "название",
    "qty": "количество",
    "unit_kw": "мощность одного",
    "length_m": "длина",
    "moment_length_m": "приведённая длина",
    "diameter_mm": "диаметр трубы",
    "cos": "cos φ",
    "start_ratio": "кратность пуска",
    "efficiency": "КПД",
    "demand": "свой Кс",
    "coincidence": "участие в максимуме",
    "ambient_c": "температура",
    "grouped": "кабелей рядом",
    "device_a": "номинал автомата",
    "cable_mm2": "сечение",
    "control_m": "кабель до датчика",
    "offset_m": "расстояние от нижнего щита",
    "first_flat": "номер первой квартиры",
    "p_kw": "расчётная мощность",
    "floors": "этажей",
    "levels": "этажи и отметки",
    "allowed_kw": "разрешённая мощность",
    "ik3_ka": "трёхфазный ток КЗ",
    "ik1_ka": "однофазный ток КЗ",
    "origin": "источник",
    "power_kva": "мощность трансформатора",
    "uk_percent": "напряжение КЗ",
    "loss_kw": "потери КЗ",
    "cable_m": "кабель до ВРУ",
    "cable_parallel": "кабелей параллельно",
    "unit": "единица измерения",
    "group": "раздел",
    "k_flats": "kп.к",
    "k_power": "коэффициент при силовой нагрузке",
    "u_line": "линейное напряжение",
    "u_phase": "фазное напряжение",
    "feeder_du": "потери на питающие линии",
    "flat_du": "запас потерь на сети квартир",
    "hot_c": "температура жилы",
    "arc_mohm": "сопротивление дуги",
    "contact_mohm": "переходные контакты",
    "step": "ступень номиналов",
    "rcbo": "серия дифавтоматов",
    "switch": "серия выключателей нагрузки",
    "meters": "изготовитель счётчиков",
    "cable_spare": "запас кабеля",
    "spare_slots": "резервные места",
    "pipe_step_m": "шаг крепления труб",
    "last_floor": "последний этаж",
    "first_floor": "первый этаж",
    "boards_per_floor": "щитов на этаже",
    "flats_per_board": "квартир на щит",
    "floors_per_riser": "этажей на одну линию",
    "floor_height_m": "высота этажа",
    "base_m": "до щита первого этажа",
    "flat_line_m": "длина линии к квартире",
    "flat_diameter_mm": "диаметр трубы",
    "mask": "обозначение щита",
    "light_mm2": "освещение не тоньше",
    "socket_mm2": "розетки не тоньше",
    "enclosure": "корпус",
    "level": "этаж",
    "position": "позиция",
    "note": "примечание",
    "reason": "причина",
    "text": "надпись",
    "height": "высота надписи",
    "symbol": "обозначение",
    "x": "место по горизонтали",
    "y": "место по вертикали",
    "x2": "размер по горизонтали",
    "y2": "размер по вертикали",
    "spec": "наименование для спецификации",
    "spec_mark": "марка для спецификации",
    "conductor": "проводник",
    "supply_pe_mm2": "PE вводного кабеля",
    "maker": "изготовитель",
    "mark": "тип, марка",
    "code": "код",
    "rated": "номиналы",
    "curves": "характеристики",
    "icu_ka": "отключающая способность",
    "trip_low": "мгновенно от",
    "trip_high": "мгновенно до",
    "source": "источник",
}
REASONS = {
    "missing": "не заполнено",
    "string_too_short": "не заполнено",
    "string_too_long": "длиннее {max_length} знаков",
    "greater_than": "должно быть больше {gt}",
    "greater_than_equal": "не меньше {ge}",
    "less_than": "должно быть меньше {lt}",
    "less_than_equal": "не больше {le}",
    "int_from_float": "должно быть целым",
    "int_parsing": "должно быть целым числом",
    "int_type": "должно быть целым числом",
    "float_type": "должно быть числом",
    "float_parsing": "должно быть числом",
    "finite_number": "должно быть обычным числом",
    "too_long": "слишком много: не больше {max_length}",
    "too_short": "нужно хотя бы {min_length}",
    "extra_forbidden": "неизвестное поле",
    "literal_error": "недопустимое значение",
    "enum": "недопустимое значение",
}


LISTS = {
    "boards": "щит",
    "lines": "линия",
    "floors": "щит",
    "extras": "позиция спецификации",
    "bonds": "часть уравнивания потенциалов",
    "catalog": "серия",
    "marks": "элемент на схеме",
}


def describe(error: ValidationError, data: Any = None) -> str:
    """Первая ошибка словами: у какого щита, в какой линии, какое поле и что с ним не так."""
    first = error.errors(include_url=False, include_input=False)[0]
    reason = REASONS.get(first["type"])
    limits = {k: num(float(v)) if isinstance(v, int | float) else v for k, v in first.get("ctx", {}).items()}
    message = reason.format(**limits) if reason else str(first["msg"]).removeprefix("Value error, ")
    path = [x for x in first["loc"] if x not in ("known", "transformer")]
    where = _place(path, data)
    names = [str(x) for x in path if isinstance(x, str) and x not in ("boards", "lines", "load", "route", "fixed", "info", "settings", *LISTS)]
    if names and names[-1] not in ("boards", "lines"):
        where.append(FIELDS.get(names[-1], names[-1]))
    return f"{', '.join(where)}: {message}" if where else message


def _place(path: list[Any], data: Any) -> list[str]:
    """Названия вместо номеров: «ЩС-ИТП», «Насос подпитки»."""
    found = []
    node = data
    for key, following in pairwise([*path, None]):
        try:
            node = node[key]
        except (KeyError, IndexError, TypeError):
            node = None
        if isinstance(following, int) and key in LISTS:
            try:
                name = str(node[following]["name"]).strip()
            except (KeyError, IndexError, TypeError):
                name = ""
            found.append(name or f"{LISTS[key]} {following + 1}")
    return found


def safe_name(text: str) -> str:
    """Имя файла из названия проекта: буквы, цифры, пробел, точка, дефис, подчёркивание."""
    cleaned = "".join(ch if ch.isalnum() or ch in " .-_" else "_" for ch in text).strip(" .")[:80]
    return cleaned if cleaned and cleaned.lower() not in RESERVED else "Проект"
