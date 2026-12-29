"""Работа с файлами проекта и комплекта.

Путь приходит с экрана, поэтому проверяется здесь: только абсолютный, только своё расширение,
папка должна существовать. Запись — через временный файл, чтобы сбой не испортил прежний.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from eom_core.migrate import migrate
from eom_core.model import Project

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


def describe(error: ValidationError) -> str:
    """Первая ошибка проверки словами: где и что не так."""
    first = error.errors(include_url=False, include_input=False)[0]
    where = ".".join(str(x) for x in first["loc"])
    message = str(first["msg"]).removeprefix("Value error, ")
    return f"{where}: {message}" if where else message


def safe_name(text: str) -> str:
    """Имя файла из названия проекта: буквы, цифры, пробел, точка, дефис, подчёркивание."""
    cleaned = "".join(ch if ch.isalnum() or ch in " .-_" else "_" for ch in text).strip(" .")[:80]
    return cleaned if cleaned and cleaned.lower() not in RESERVED else "Проект"
