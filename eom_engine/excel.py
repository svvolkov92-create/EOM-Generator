"""Чтение чужих таблиц Excel. Файлу не верим: размер ограничен, формулы не выполняются."""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .files import FileProblem, checked

MAX_BYTES = 10 * 1024 * 1024
MAX_UNPACKED = 100 * 1024 * 1024


def read[T](path: str, name: str, parse: Callable[[Any], T]) -> T:
    """Открыть книгу и разобрать лист с этим именем, а если такого нет — первый."""
    target = checked(path, ".xlsx")
    try:
        if target.stat().st_size > MAX_BYTES:
            raise FileProblem("Файл больше 10 МБ, это не похоже на таблицу для загрузки.")
        with zipfile.ZipFile(target) as archive:
            if sum(x.file_size for x in archive.infolist()) > MAX_UNPACKED:
                raise FileProblem("Файл распаковывается больше чем в 100 МБ, загрузка остановлена.")
        book = load_workbook(target, read_only=True, data_only=True)
    except OSError as exc:
        raise FileProblem(f"Файл не читается: {exc.strerror or 'ошибка чтения'}. Возможно, он открыт в Excel.") from exc
    except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
        raise FileProblem("Файл не похож на таблицу Excel. Сохраните его как .xlsx.") from exc
    try:
        return parse(book[name] if name in book.sheetnames else book.worksheets[0])
    except FileProblem:
        raise
    except Exception as exc:  # повреждённая разметка внутри архива проявляется только при чтении строк
        raise FileProblem("Таблица внутри файла повреждена. Откройте её в Excel и сохраните заново.") from exc
    finally:
        book.close()


def plain(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def number(value: Any) -> float | None:
    text = plain(value).replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if isinstance(value, bool):
        raise ValueError
    found = float(text) if text else None
    if found is not None and not abs(found) < 1e9:  # и бесконечность, и NaN
        raise ValueError
    return found


def put(cell: Any, text: str) -> None:
    cell.value = text
    cell.data_type = "s"  # «=…» из названия не должно стать формулой
