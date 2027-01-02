"""The picture of the coming hours on the planning page: runs, moments, nights and where the marks stand."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node

START = datetime(2027, 4, 14, 0, 0, tzinfo=UTC)
SLOTS = 192


def _at(slot: int) -> str:
    return (START + timedelta(minutes=15 * slot)).isoformat()


def _plan(changes: dict[tuple[int, int], dict[str, Any]], **told: Any) -> dict[str, Any]:
    """Two days at 30 ct without sun or battery flows, changed within the given stretches of slots."""
    slots = [
        {
            "start": _at(i), "end": _at(i + 1), "price": 0.30, "feed_in": 0.08, "pv_w": 0.0, "load_w": 400.0, "import_w": 400.0,
            "charge_w": 0.0, "discharge_w": 0.0, "soc_wh": 5000.0, "flex_w": {},
        }
        for i in range(SLOTS)
    ]
    for (first, last), values in changes.items():
        for slot in slots[first:last]:
            slot.update(values)
    return {"slots": slots, "battery": {"capacity_wh": 10000}, "flex": [], "charges": [], "holds": [], **told}


CAR = [{"device_id": "car", "name": "Auto", "kind": "vehicle"}]
SUNNY = {"flex_w": {"Auto": 4000.0}, "pv_w": 6000.0, "import_w": 0.0}


@pytest.mark.parametrize(("values", "solar"), [
    pytest.param(SUNNY, True, id="sun"),
    pytest.param(SUNNY | {"import_w": 300.0}, False, id="some-grid"),
    pytest.param(SUNNY | {"discharge_w": 300.0}, False, id="some-battery"),
])
def test_sun_alone_only_without_grid_and_battery(values: dict[str, Any], solar: bool) -> None:
    plan = _plan({(48, 56): values}, flex=CAR)
    assert js("return story.consumerRuns(plan.slots, 'Auto')", plan=plan) == [{"from": 48, "to": 56, "wh": 8000, "solar": solar}]


def _charge(**told: Any) -> dict[str, Any]:
    return {"start": _at(8), "end": _at(16), "grid_wh": 4000, "price": 0.22, "dear_price": 0.32, **told}


def _hold(**told: Any) -> dict[str, Any]:
    return {"start": _at(4), "end": _at(8), "kept_wh": 2000, "price": 0.22, "later_price": 0.35, "kind": "dearer", **told}


@pytest.mark.parametrize(("plan", "titles"), [
    pytest.param(_plan({}), [], id="nothing-to-tell"),
    pytest.param(_plan({}, charges=[_charge()]), ["Speicher lädt aus dem Netz"], id="grid-charge"),
    pytest.param(_plan({}, holds=[_hold()]), ["Speicher hält zurück"], id="hold"),
    # Without a dearer time to come holding is worth nothing
    pytest.param(_plan({}, holds=[_hold(kind="same")]), [], id="hold-without-reason"),
    pytest.param(_plan({(48, 56): SUNNY}, flex=CAR), ["Auto lädt nur mit Sonne"], id="car-on-sun"),
    pytest.param(
        _plan({(8, 16): {"flex_w": {"Auto": 4000.0}, "import_w": 4400.0, "price": 0.20}}, flex=CAR), ["Auto lädt günstig"], id="car-cheap"
    ),
    pytest.param(_plan({(8, 16): {"flex_w": {"Auto": 4000.0}, "import_w": 4400.0}}, flex=CAR), [], id="car-at-the-usual-price"),
    pytest.param(
        _plan({(48, 56): {"charge_w": 4000.0, "import_w": 0.0}, (72, 90): {"discharge_w": 900.0, "import_w": 0.0}}),
        ["Sonne lädt den Speicher", "Strom aus dem Speicher"], id="battery-by-day-and-night",
    ),
    # Tomorrow's belong to the next page
    pytest.param(_plan({(150, 158): SUNNY}, flex=CAR), [], id="after-the-window"),
])
def test_moments_come_from_the_plan(plan: dict[str, Any], titles: list[str]) -> None:
    assert js("return story.moments(plan, 0).map(({ title }) => title)", plan=plan) == titles


def test_at_most_four_moments_in_the_order_of_time() -> None:
    """Of more the ones worth least are left out: here the hold of little energy."""
    plan = _plan(
        {(48, 56): SUNNY, (57, 64): {"charge_w": 4000.0, "import_w": 0.0}, (72, 90): {"discharge_w": 900.0, "import_w": 0.0}},
        flex=CAR, charges=[_charge()], holds=[_hold(kept_wh=500)],
    )
    told = js("return story.moments(plan, 0)", plan=plan)
    assert [moment["title"] for moment in told] == ["Speicher lädt aus dem Netz", "Auto lädt nur mit Sonne", "Sonne lädt den Speicher", "Strom aus dem Speicher"]
    assert [moment["from"] for moment in told] == [8, 48, 57, 72]
    assert "22,0 ct statt später 32,0 ct" in told[0]["text"]


def test_moments_of_the_next_page() -> None:
    plan = _plan({(150, 158): SUNNY}, flex=CAR)
    assert js("return story.moments(plan, 96).map(({ from }) => from)", plan=plan) == [150]


@pytest.mark.parametrize(("nights", "sun", "expected"), [
    pytest.param([[_at(0), _at(20)]], (30, 70), [[0, 20]], id="by-place"),
    # Sun around the clock is known, not missing
    pytest.param([], (30, 70), [], id="midnight-sun"),
    pytest.param(None, (30, 70), [[0, 30], [70, SLOTS]], id="by-pv"),
    pytest.param(None, (0, 0), [], id="unknown"),
])
def test_nights(nights: list[list[str]] | None, sun: tuple[int, int], expected: list[list[int]]) -> None:
    plan = _plan({sun: {"pv_w": 2000.0}}, nights=nights)
    start = START.timestamp() * 1000
    assert js("return story.nightTimes(plan)", plan=plan) == [[start + slot * 900_000 for slot in night] for night in expected]


@pytest.mark.parametrize(("wanted", "places"), [
    pytest.param([50, 120], [50, 120], id="apart"),
    pytest.param([50, 52, 54], [50, 75, 100], id="pushed-on"),
    pytest.param([2, 198], [10, 190], id="edges"),
    pytest.param([185, 190, 195], [140, 165, 190], id="pushed-back"),
])
def test_marks_do_not_cover_each_other(wanted: list[int], places: list[int]) -> None:
    assert js("return story.spread(wanted, 25, 10, 190)", wanted=wanted) == places
