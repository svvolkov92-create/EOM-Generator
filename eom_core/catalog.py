"""Серии аппаратов: каталог программы и серии, которые отдел добавил из Excel."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Any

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


MAIN = "IEK"  # изготовитель по умолчанию: его сериями программа закрывает то, чего нет у остальных


@cache
def _kits() -> dict[str, dict[str, Any]]:
    """Разделы каталога по изготовителям."""
    data = table("devices")
    main = {**data, "maker": MAIN, "document": data["meta"]["document"]}
    main["breakers"] = [{**b, "code": data["articles"].get(b["series"], "")} for b in data["breakers"]]
    return {kit["maker"]: kit for kit in (main, *data["others"])}


def kit(maker: str) -> dict[str, Any]:
    """Каталог изготовителя. Для серий отдела дополнительные аппараты берутся у основного."""
    return _kits().get(maker, _kits()[MAIN])


@cache
def builtin() -> tuple[Series, ...]:
    found = []
    for maker, data in _kits().items():
        source = data["document"]
        trip = data.get("moulded_trip")
        for b in data["breakers"]:
            series = Series(
                b["series"],
                maker,
                b["type"],
                tuple(b["rated"]),
                tuple(b["curves"]),
                b["icu_ka"],
                trip=(float(trip[0]), float(trip[1])) if trip and b["type"] == "moulded" else None,
                code=b["code"],
                source=source,
                magnetic=b.get("magnetic", False),
                single_rated=tuple(b.get("single_rated", ())),
            )
            found.append(series)
        rcbo = data["rcbo"]
        found.append(Series(rcbo["series"], maker, "rcbo", tuple(rcbo["rated"]), ("C",), rcbo["icu_ka"], code=rcbo.get("code", ""), source=source))
        found += [Series(s["series"], maker, "switch", tuple(s["rated"]), code=s.get("code", ""), source=source) for s in data["switches"]]
    return tuple(found)


def main() -> tuple[Series, ...]:
    return tuple(s for s in builtin() if s.maker == MAIN)


def of(project: Project) -> tuple[Series, ...]:
    """Серия отдела важнее одноимённой из программы: её могли загрузить до того, как она появилась здесь."""
    own = {x.name for x in project.catalog}
    return (*(s for s in builtin() if s.maker == MAIN or s.name not in own), *(_own(x) for x in project.catalog))


def _own(x: OwnSeries) -> Series:
    trip = (x.trip_low, x.trip_high) if x.trip_low and x.trip_high else None
    return Series(x.name, x.maker, x.kind, tuple(sorted(x.rated)), tuple(x.curves), x.icu_ka, trip, x.code, x.source, own=True)


def order_code(pattern: str, poles: int, rated: int, curve: str) -> str:
    """Подстановка, а не format: правило приходит из файла, и выражениям в нём не место."""
    for token, value in (("{полюса}", str(poles)), ("{номинал3}", f"{rated:03d}"), ("{номинал}", str(rated)), ("{хар}", curve)):
        pattern = pattern.replace(token, value)
    return pattern
