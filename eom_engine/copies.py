"""Прежние версии сохранённых проектов.

Перед записью поверх файла его прежнее содержание откладывается в папку программы у пользователя.
Рядом с проектом ничего не создаётся: он может лежать в общей папке отдела.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from eom_core.model import Project

from . import files

KEEP = 10
NAME = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}$")


def _folder(path: str) -> Path:
    """Своя папка на каждый проект: имя — отпечаток полного пути."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    target = files.checked(path, files.PROJECT_SUFFIX)
    return Path(base) / "EOM-Konstruktor" / "copies" / hashlib.sha256(os.path.normcase(target).encode()).hexdigest()[:16]


def keep(path: str) -> None:
    """Отложить нынешний файл. Неудача сохранению не мешает: копия — подстраховка, а не условие."""
    source = files.checked(path, files.PROJECT_SUFFIX)
    if not source.is_file():
        return
    try:
        folder = _folder(path)
        folder.mkdir(parents=True, exist_ok=True)
        written = datetime.fromtimestamp(source.stat().st_mtime)
        shutil.copy2(source, folder / f"{written:%Y-%m-%d %H-%M-%S}{files.PROJECT_SUFFIX}")
        for old in _files(folder)[KEEP:]:
            old.unlink()
    except OSError as exc:
        print(f"Копия прежней версии не записана: {exc}", file=sys.stderr)


def _files(folder: Path) -> list[Path]:
    """Свежие — первыми."""
    return sorted((p for p in folder.glob(f"*{files.PROJECT_SUFFIX}") if NAME.match(p.stem)), reverse=True)


def found(path: str) -> list[dict[str, str]]:
    folder = _folder(path)
    if not folder.is_dir():
        return []
    return [{"name": p.stem, "title": f"{datetime.strptime(p.stem, '%Y-%m-%d %H-%M-%S'):%d.%m.%Y %H:%M}"} for p in _files(folder)]


def load(path: str, name: str) -> Project:
    if not NAME.match(name):
        raise files.FileProblem("Такой копии нет.")
    return files.load_project(str(_folder(path) / f"{name}{files.PROJECT_SUFFIX}"))
