"""Лист в PDF: те же примитивы, шрифт встраивается в файл.

Записан без библиотеки отчётов: она тянет за собой обработку картинок с известными уязвимостями,
а чертежу нужны только линии, окружности и текст.
ISOCPEUR берётся из системы пользователя. В программу он не входит: права у Autodesk.
"""

from __future__ import annotations

import io
import os
import zlib
from collections.abc import Iterator, Sequence
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont, TTLibError

from .sheet import Circle, Insert, Label, Segment, Sheet
from .symbols import SYMBOLS

MM = 72 / 25.4
CAP = 1.36  # высота прописной буквы → кегль
ARC = 0.5522847498  # управляющие точки четверти окружности
FONTS = ("isocpeur.ttf", "arialn.ttf", "arial.ttf", "LiberationSansNarrow-Regular.ttf", "DejaVuSansCondensed.ttf", "DejaVuSans.ttf")
RESTRICTED, WHOLE_ONLY = 0x0002, 0x0100  # OS/2.fsType: нельзя встраивать, нельзя урезать


class NoFont(Exception):
    """В системе нет ни одного подходящего шрифта с кириллицей."""


def write(sheets: Sequence[Sheet], path: Path, title: str) -> None:
    font = _Font("".join(sorted({ch for s in sheets for i in s.items for ch in _characters(i)})))
    out = _File()
    catalog, pages, outlines, info = (out.reserve() for _ in range(4))
    resources = font.write(out)
    page_ids, marks = [out.reserve() for _ in sheets], [out.reserve() for _ in sheets]
    for sheet, page in zip(sheets, page_ids, strict=True):
        content = out.stream("\n".join(["1 J", *(x for item in sheet.items for x in _draw(item, font, 0, 0))]).encode("ascii"))
        width, height = (_n(v * MM) for v in sheet.size)
        out.put(page, f"<</Type/Page/Parent {pages} 0 R/MediaBox[0 0 {width} {height}]/Resources {resources} 0 R/Contents {content} 0 R>>")
    for index, (sheet, mark) in enumerate(zip(sheets, marks, strict=True)):
        near = "".join(f"/{name} {marks[i]} 0 R" for name, i in (("Prev", index - 1), ("Next", index + 1)) if 0 <= i < len(marks))
        out.put(mark, f"<</Title {_text(sheet.title)}/Parent {outlines} 0 R{near}/Dest[{page_ids[index]} 0 R/Fit]>>")
    out.put(pages, f"<</Type/Pages/Count {len(page_ids)}/Kids[{' '.join(f'{p} 0 R' for p in page_ids)}]>>")
    ends = f"/First {marks[0]} 0 R/Last {marks[-1]} 0 R" if marks else ""
    out.put(outlines, f"<</Type/Outlines/Count {len(marks)}{ends}>>")
    out.put(info, f"<</Title {_text(title)}/Creator {_text('ЭОМ-Конструктор')}>>")
    out.put(catalog, f"<</Type/Catalog/Pages {pages} 0 R/Outlines {outlines} 0 R/PageMode/UseOutlines>>")
    path.write_bytes(out.finish(catalog, info))


# --- файл -----------------------------------------------------------------------------------------------------------


class _File:
    """Нумерованные объекты PDF и таблица их смещений."""

    def __init__(self) -> None:
        self._objects: list[bytes] = []

    def reserve(self) -> int:
        self._objects.append(b"null")
        return len(self._objects)

    def put(self, number: int, body: str | bytes) -> None:
        self._objects[number - 1] = body.encode("ascii") if isinstance(body, str) else body

    def add(self, body: str) -> int:
        number = self.reserve()
        self.put(number, body)
        return number

    def stream(self, data: bytes, extra: str = "") -> int:
        packed = zlib.compress(data, 9)
        number = self.reserve()
        self.put(number, f"<</Length {len(packed)}/Filter/FlateDecode{extra}>>stream\n".encode("ascii") + packed + b"\nendstream")
        return number

    def finish(self, catalog: int, info: int) -> bytes:
        data = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(self._objects, 1):
            offsets.append(len(data))
            data += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        start = len(data)
        data += f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode("ascii")
        data += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("ascii")
        data += f"trailer\n<</Size {len(offsets) + 1}/Root {catalog} 0 R/Info {info} 0 R>>\nstartxref\n{start}\n%%EOF\n".encode("ascii")
        return bytes(data)


def _text(value: str) -> str:
    """Строка PDF в UTF-16: любые буквы и никаких спецсимволов разметки."""
    return f"<FEFF{value.encode('utf-16-be').hex().upper()}>"


def _n(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


# --- шрифт ----------------------------------------------------------------------------------------------------------


class _Font:
    """Шрифт из системы, урезанный до букв, которые есть на листах."""

    def __init__(self, characters: str) -> None:
        self._font, self._name = _open()
        if not self._font["OS/2"].fsType & WHOLE_ONLY:
            options = subset.Options(layout_features=[], hinting=False, notdef_outline=True, name_IDs=[], drop_tables=["GSUB", "GPOS", "GDEF", "DSIG"])
            tool = subset.Subsetter(options)
            tool.populate(text=characters + " ?")
            tool.subset(self._font)
        names = self._font.getBestCmap()
        order = {name: i for i, name in enumerate(self._font.getGlyphOrder())}
        self._unknown = order.get(names.get(ord("?"), ""), 0)
        self._glyphs = {chr(code): order[name] for code, name in names.items()}
        scale = 1000 / self._font["head"].unitsPerEm
        self._widths = [self._font["hmtx"][name][0] * scale for name in self._font.getGlyphOrder()]
        self._scale = scale

    def codes(self, text: str) -> list[int]:
        return [self._glyphs.get(ch, self._unknown) for ch in text]

    def width(self, text: str) -> float:
        """В долях кегля."""
        return float(sum(self._widths[code] for code in self.codes(text))) / 1000

    def write(self, out: _File) -> int:
        buffer = io.BytesIO()
        self._font.save(buffer)
        data = buffer.getvalue()
        file = out.stream(data, f"/Length1 {len(data)}")
        head, hhea = self._font["head"], self._font["hhea"]
        box = " ".join(_n(v * self._scale) for v in (head.xMin, head.yMin, head.xMax, head.yMax))
        ascent, descent = _n(hhea.ascent * self._scale), _n(hhea.descent * self._scale)
        descriptor = out.add(
            f"<</Type/FontDescriptor/FontName/{self._name}/Flags 4/FontBBox[{box}]/ItalicAngle 0"
            f"/Ascent {ascent}/Descent {descent}/CapHeight {ascent}/StemV 80/FontFile2 {file} 0 R>>"
        )
        widths = " ".join(_n(w) for w in self._widths)
        child = out.add(
            f"<</Type/Font/Subtype/CIDFontType2/BaseFont/{self._name}/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
            f"/FontDescriptor {descriptor} 0 R/CIDToGIDMap/Identity/W[0[{widths}]]>>"
        )
        unicode = out.stream(self._to_unicode())
        font = out.add(f"<</Type/Font/Subtype/Type0/BaseFont/{self._name}/Encoding/Identity-H/DescendantFonts[{child} 0 R]/ToUnicode {unicode} 0 R>>")
        return out.add(f"<</Font<</F {font} 0 R>>>>")

    def _to_unicode(self) -> bytes:
        """Чтобы текст в PDF искался и копировался."""
        pairs = [f"<{code:04X}> <{ch.encode('utf-16-be').hex().upper()}>" for ch, code in self._glyphs.items()]
        blocks = [pairs[i : i + 100] for i in range(0, len(pairs), 100)]
        body = "\n".join(f"{len(b)} beginbfchar\n" + "\n".join(b) + "\nendbfchar" for b in blocks)
        return (
            "/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /EOM def /CMapType 2 def\n"
            f"1 begincodespacerange <0000> <FFFF> endcodespacerange\n{body}\nendcmap end end"
        ).encode("ascii")


def _open() -> tuple[TTFont, str]:
    for name in FONTS:
        for folder in _folders():
            path = folder / name
            if not path.is_file():
                continue
            try:
                font = TTFont(path)
                if "glyf" in font and not font["OS/2"].fsType & RESTRICTED and ord("Ж") in font.getBestCmap():
                    return font, "EOMAAA+" + "".join(ch for ch in path.stem if ch.isascii() and ch.isalnum())
            except (TTLibError, OSError, KeyError):
                continue  # шрифт повреждён — берётся следующий
    raise NoFont


def _folders() -> list[Path]:
    windows, local = os.environ.get("WINDIR"), os.environ.get("LOCALAPPDATA")
    folders = [Path(windows) / "Fonts"] if windows else []
    folders += [Path(local) / "Microsoft" / "Windows" / "Fonts"] if local else []
    linux = Path("/usr/share/fonts/truetype")
    return [*folders, *(linux / name for name in ("isocpeur", "liberation", "dejavu"))]


# --- рисование ------------------------------------------------------------------------------------------------------


def _characters(item: Segment | Circle | Label | Insert) -> str:
    if isinstance(item, Insert):
        return "".join(p.text for p in SYMBOLS[item.symbol] if isinstance(p, Label))
    return item.text if isinstance(item, Label) else ""


def _draw(item: Segment | Circle | Label | Insert, font: _Font, dx: float, dy: float) -> Iterator[str]:
    if isinstance(item, Insert):
        for part in SYMBOLS[item.symbol]:
            yield from _draw(part, font, dx + item.x, dy + item.y)
    elif isinstance(item, Segment):
        dash = f"[{_n(4 * MM)} {_n(2 * MM)}]" if item.dashed else "[]"
        ends = " ".join(_n(v * MM) for v in (item.x1 + dx, item.y1 + dy))
        yield f"{_n(item.width * MM)} w {dash} 0 d {ends} m {_n((item.x2 + dx) * MM)} {_n((item.y2 + dy) * MM)} l S"
    elif isinstance(item, Circle):
        yield f"{_n(item.width * MM)} w [] 0 d {_circle((item.x + dx) * MM, (item.y + dy) * MM, item.r * MM)} {'B' if item.filled else 'S'}"
    else:
        yield _label(item, font, dx, dy)


def _circle(x: float, y: float, r: float) -> str:
    k = r * ARC
    points = (
        ((x + r, y + k), (x + k, y + r), (x, y + r)),
        ((x - k, y + r), (x - r, y + k), (x - r, y)),
        ((x - r, y - k), (x - k, y - r), (x, y - r)),
        ((x + k, y - r), (x + r, y - k), (x + r, y)),
    )
    curves = " ".join(" ".join(f"{_n(a)} {_n(b)}" for a, b in part) + " c" for part in points)
    return f"{_n(x + r)} {_n(y)} m {curves} h"


def _label(item: Label, font: _Font, dx: float, dy: float) -> str:
    size = item.height * CAP * MM
    shift = {"left": 0.0, "middle": 0.5, "right": 1.0}[item.anchor] * font.width(item.text) * size
    x, y = (item.x + dx) * MM, (item.y + dy) * MM
    matrix = f"0 1 -1 0 {_n(x)} {_n(y - shift)}" if item.vertical else f"1 0 0 1 {_n(x - shift)} {_n(y)}"
    codes = "".join(f"{code:04X}" for code in font.codes(item.text))
    return f"BT /F {_n(size)} Tf {matrix} Tm <{codes}> Tj ET"
