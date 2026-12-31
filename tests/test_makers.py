"""Изготовители в каталоге программы: IEK, DKC и счётчики Энергомеры."""

import pytest

from eom_core import catalog
from eom_core.calc import calculate
from eom_core.checks import check
from eom_core.model import OwnSeries, Project
from eom_docs import tables
from eom_engine import starter
from eom_engine.core import Engine

DKC = [s.name for s in catalog.builtin() if s.maker == "DKC" and s.kind in catalog.BREAKERS]
FORM = {"floors": 16, "boards_per_floor": 2, "lifts": 2, "shop": True, "pumps": True, "fire_pumps": True, "smoke": True}


def building(**settings):
    made = starter.build(Project.model_validate(Engine().example()), starter.StarterForm.model_validate(FORM))
    return Project.model_validate(made.model_copy(update={"settings": made.settings.model_copy(update=settings)}).model_dump())


def dkc(**extra):
    return building(breakers=DKC, root_breakers=DKC, rcbo="MDR63N", switch="MSD", **extra)


def spec(result):
    return [r for r in next(t for t in tables.build(result) if t.id == "spec").rows if r[1] and r[5]]


def test_default_is_still_one_maker():
    result = calculate(building())
    assert {r[4] for r in spec(result) if r[2] and r[4]} <= {"IEK", "СОЭМИ"}


def test_whole_building_on_dkc():
    result = calculate(dkc())
    assert not [i for i in check(result) if i.level == "error"]
    devices = [x.choice.device for x in result.lines.values()]
    # Без теплового расцепителя у DKC ряд номиналов не подтверждён: эти линии остаются на IEK.
    assert {d.maker for d in devices if not d.magnetic and not d.series.startswith("ВА88")} == {"DKC"}
    assert all(x.device.maker == "DKC" for x in result.inputs)
    marks = {r[2] for r in spec(result)}
    assert {"MDR63N", "MSD"} <= marks
    assert not {"АВДТ32", "ВН-32", "ВД1-63"} & marks


def test_motor_gets_its_curve_even_if_the_simplest_series_has_none():
    result = calculate(dkc())
    motors = [x.choice.device for x in result.lines.values() if x.line.load and x.line.load.kind in ("motor", "lift") and not x.choice.device.moulded]
    assert motors
    assert {d.curve for d in motors} == {"D"}
    assert "MD63S" not in {d.series for d in motors}


@pytest.mark.parametrize(
    ("series", "poles", "rated", "curve", "code"),
    [
        ("MD63N", 3, 16, "C", "MD63N-3PC16"),
        ("MD125H", 3, 80, "D", "MD125H-3PD80"),
        ("MGS160N", 3, 63, "", "MGS160N-3TAMF0063"),
        ("MGS400S", 3, 400, "", "MGS400S-3TAMF0400"),
        ("MDR63N", 2, 25, "C", "MDR63N-1N2C25-A"),
        ("MSD", 3, 63, "", "MSD-3P63"),
    ],
)
def test_order_codes_match_the_shop_pages(series, poles, rated, curve, code):
    found = next(s for s in catalog.builtin() if s.name == series)
    assert catalog.order_code(found.code, poles, rated, curve) == code


def test_input_prefers_the_marked_maker_and_falls_back_only_beyond_its_range():
    result = calculate(building(root_breakers=DKC))
    assert {x.device.maker for x in result.inputs} == {"DKC"}
    assert {x.device.maker for x in calculate(building()).inputs} == {"IEK"}


def test_meters_have_models():
    result = calculate(dkc(meters="Энергомера"))
    meters = {r[1]: (r[2], r[4]) for r in spec(result) if r[1].startswith("Счётчик")}
    assert meters
    assert all(model.startswith("CE") and maker == "Энергомера" for model, maker in meters.values())
    flat = next(v for k, v in meters.items() if k.startswith("Счётчик однофазный"))
    assert flat[0] == "CE207 R7.849.2.OA.QUVLF SPDS"
    plain = [r for r in spec(calculate(building())) if r[1].startswith("Счётчик")]
    assert {r[2] for r in plain} == {"по ТУ"}


def test_series_loaded_from_excel_earlier_wins_over_the_new_builtin():
    own = OwnSeries(name="MD63N", maker="ДКС", kind="modular", rated=[16, 25], curves=["C"], icu_ka=6, source="наш каталог")
    project = Project.model_validate(building().model_copy(update={"catalog": [own]}).model_dump())
    assert [s.maker for s in catalog.of(project) if s.name == "MD63N"] == ["ДКС"]


def test_every_document_is_written_for_dkc(tmp_path):
    project = dkc(meters="Энергомера").model_dump(mode="json")
    done = Engine().export(project, str(tmp_path), ["dxf", "pdf", "xlsx", "docx", "curves"])
    assert len(done["files"]) == 5
    assert not done["draft"]
