"""Общие данные: ведомость рабочих чертежей и ведомость ссылочных и прилагаемых документов."""

from __future__ import annotations

from collections.abc import Sequence

from eom_core.calc import Result
from eom_core.tables import table

from .sheet import FRAME, NORMAL, STAMP, Anchor, Sheet, wrap

ROW, SMALL_ROW = 8.0, 5.6
SMALL = 2.5
CHAR = 0.75  # ширина знака Arial в долях высоты: ISOCPEUR уже, в графу войдёт и он
LEFT, GAP = 27.0, 10.0
COLUMNS = (14.0, 128.0, 34.0)
DOCUMENTS = (54.0, 108.0, 26.0)
WIDTH = sum(COLUMNS)
TITLE = "Общие данные"
OTHER_NORMS = (
    ("ПУЭ", "Правила устройства электроустановок, изд. 6 и 7"),
    ("СП 6.13130.2025", "Системы противопожарной защиты. Электроустановки низковольтные"),
    ("ГОСТ 31565-2012", "Кабельные изделия. Требования пожарной безопасности"),
    ("ГОСТ Р 21.101-2026", "СПДС. Основные требования к проектной и рабочей документации"),
    ("ГОСТ 21.613-2014", "СПДС. Правила выполнения рабочей документации силового электрооборудования"),
    ("ГОСТ 21.110-2013", "СПДС. Спецификация оборудования, изделий и материалов"),
)
KNOWN = {
    "loads_sp256": ("СП 256.1325800.2016", "Электроустановки жилых и общественных зданий, с Изменением № 9"),
    "cables_50571": ("ГОСТ Р 50571.5.52-2011", "Электроустановки низковольтные. Выбор и монтаж электропроводок"),
}


def draw(result: Result, sheets: Sequence[Sheet]) -> list[Sheet]:
    """Ведомость длиннее двух колонок переходит на следующий лист."""
    height = 297 - FRAME[1] - FRAME[3] - 24
    full, beside = int(height // ROW) - 1, int((height - STAMP[1]) // ROW) - 1
    documents = _documents(result)
    row = ROW if len(sheets) + 2 <= full else SMALL_ROW
    capacity = int(height // row) - 1
    pages = max(1, -(-(len(sheets) + 1) // capacity))
    rows = [(str(i), s.title, f"Формат {s.format}") for i, s in enumerate(sheets, pages + 1)]
    for i in range(pages, 0, -1):
        rows.insert(0, (str(i), _name(i - 1, pages), "Формат А3"))
    made = []
    for index in range(pages):
        sheet = Sheet(f"index-{index}", _name(index, pages), "А3")
        _table(
            sheet,
            "Ведомость рабочих чертежей основного комплекта",
            ("Лист", "Наименование", "Примечание"),
            rows[index * capacity : (index + 1) * capacity],
            COLUMNS,
            LEFT,
            row,
        )
        if index == 0:
            step = ROW if len(documents) <= beside else SMALL_ROW
            _table(
                sheet,
                "Ведомость ссылочных и прилагаемых документов",
                ("Обозначение", "Наименование", "Примечание"),
                documents,
                DOCUMENTS,
                LEFT + WIDTH + GAP,
                step,
            )
        made.append(sheet)
    return made


def _name(index: int, pages: int) -> str:
    if pages == 1:
        return TITLE
    return f"{TITLE} ({'начало' if index == 0 else 'окончание' if index == pages - 1 else 'продолжение'})"


def _documents(result: Result) -> list[tuple[str, str, str]]:
    rows = [(code, name, "") for code, name in KNOWN.values()]
    rows += [(code, name, "") for code, name in OTHER_NORMS]
    if any(x.choice.cable.build == "busbar" for x in result.lines.values()):
        rows.append((table("busbars")["series"], "Шинопровод распределительный, каталог СОЭМИ", ""))
    code = result.project.info.code or "без шифра"
    rows.append(("", "Прилагаемые документы", ""))
    rows += [(f"{code}.КЖ", "Кабельный журнал", ""), (f"{code}.СО", "Спецификация оборудования, изделий и материалов", "")]
    rows.append((f"{code}.РР", "Расчёт электрических нагрузок и сетей 0,4 кВ", ""))
    return rows


def _table(
    sheet: Sheet, title: str, head: tuple[str, str, str], rows: Sequence[tuple[str, str, str]], widths: tuple[float, float, float], x: float, row: float
) -> None:
    top = 297 - FRAME[3] - 16
    size = 3.0 if row == ROW else 2.5
    sheet.text(title, x + sum(widths) / 2, top + 4, 4, "middle")
    for i, cells in enumerate([head, *rows]):
        base = top - row * (i + 1)
        left = x
        for j, (text, width) in enumerate(zip(cells, widths, strict=True)):
            sheet.box(left, base, width, row, NORMAL if i == 0 else 0.18)
            limit = max(4, int((width - 4) / (size * CHAR)))
            anchor = i == 0 or (j == 0 and head[0] == "Лист")
            x0 = left + (width / 2 if anchor else 2)
            place: Anchor = "middle" if anchor else "left"
            lines, height = wrap(text, limit, 1) if text else [], size
            if row == ROW and lines and lines[0] != text:  # длинное название — мельче и, если нужно, в две строки
                lines, height = wrap(text, int((width - 4) / (SMALL * CHAR)), 2), SMALL
            for k, line in enumerate(lines):
                y = base + row / 2 - height / 2 + (len(lines) - 1) * 1.8 - k * 3.6
                sheet.text(line, x0, y, height, place)
            left += width
