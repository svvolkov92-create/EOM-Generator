"""Серии аппаратов: каталог программы и серии, которые отдел добавил из Excel."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .tables import table

if TYPE_CHECKING:
    from .model import OwnSeries, Project

BREAKERS = ("modular", "moulded")


@dataclass(frozen=True, slots=True)
class Series:
    name: str
    maker: str
    kind: str  # modular, moulded, rcbo, switch
    rated: tuple[int, ...]
    curves: tuple[str, ...] = ()
    icu_ka: float = 0.0
    trip: tuple[float, float] | None = None  # границы мгновенного расцепителя, ×Iн; пусто — по стандарту
    code: str = ""  # правило кода заказа
    source: str = ""
    magnetic: bool = False
    single_rated: tuple[int, ...] = ()  # номиналы однофазного исполнения, если их меньше
    own: bool = False

    @property
    def moulded(self) -> bool:
        return self.kind == "moulded"


@cache
def builtin() -> tuple[Series, ...]:
    data = table("devices")
    maker, codes, source = data["articles"]["maker"], data["articles"], data["meta"]["document"]
    found = [
        Series(
            b["series"],
            maker,
            b["type"],
            tuple(b["rated"]),
            tuple(b["curves"]),
            b["icu_ka"],
            code=codes.get(b["series"], ""),
            source=source,
            magnetic=b.get("magnetic", False),
            single_rated=tuple(b.get("single_rated", ())),
        )
        for b in data["breakers"]
    ]
    rcbo = data["rcbo"]
    found.append(Series(rcbo["series"], maker, "rcbo", tuple(rcbo["rated"]), ("C",), rcbo["icu_ka"], source=source))
    found += [Series(s["series"], maker, "switch", tuple(s["rated"]), source=source) for s in data["switches"]]
    return tuple(found)


def of(project: Project) -> tuple[Series, ...]:
    return (*builtin(), *(_own(x) for x in project.catalog))


def _own(x: OwnSeries) -> Series:
    trip = (x.trip_low, x.trip_high) if x.trip_low and x.trip_high else None
    return Series(x.name, x.maker, x.kind, tuple(sorted(x.rated)), tuple(x.curves), x.icu_ka, trip, x.code, x.source, own=True)


def order_code(pattern: str, poles: int, rated: int, curve: str) -> str:
    """Подстановка, а не format: правило приходит из файла, и выражениям в нём не место."""
    for token, value in (("{полюса}", str(poles)), ("{номинал3}", f"{rated:03d}"), ("{номинал}", str(rated)), ("{хар}", curve)):
        pattern = pattern.replace(token, value)
    return pattern
