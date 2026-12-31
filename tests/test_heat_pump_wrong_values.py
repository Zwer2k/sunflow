"""Sensors that show nonsense or nothing do not steer the heating, and the user is told (design/heat_pump.md, 6 and 7)."""

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from sunflow.config.models import Room
from sunflow.devices.profiles import ProfileLibrary
from sunflow.heat_pump.curve import left_out
from sunflow.heat_pump.rooms import plausible
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore

from tests.test_heat_pump_active import ROOM, Plant
from tests.test_heat_pump_samples import MIN, NOW, Pump

ROOMS = ["sensor.wohnzimmer", "sensor.kueche", "sensor.bad", "sensor.schlafzimmer"]
BROKEN = ROOMS[2]
GARDEN = "sensor.garden"
# What a template falls back to, a sensor whose bus is lost and one after its reset
NONSENSE = [pytest.param("0.0", id="template fallback"), pytest.param("-127.0", id="sensor lost"), pytest.param("85.0", id="sensor reset")]


@pytest.fixture
def pump(tmp_path: Path, library: ProfileLibrary) -> Iterator[Pump]:
    """A heat pump in "Nur Lernen" with four rooms at 21 °C."""
    pump = Pump(tmp_path, library)
    pump.recorder.flow = FlowShadow(HeatPumpStateStore(tmp_path))
    pump.config.house.rooms = [Room(entity_id=e) for e in ROOMS]
    pump.config.devices[0].curve_learn_since = NOW
    pump.extra |= {e: pump._state("21.0", "°C") for e in ROOMS}
    yield pump
    pump.store.close()


# Rooms


@pytest.mark.parametrize("broken", NONSENSE)
async def test_a_room_with_an_impossible_value_does_not_count(pump: Pump, broken: str) -> None:
    await pump.minutes(NOW, 30)
    before = pump.recorder.status()["hp"]["flow"]
    pump.extra[BROKEN] = pump._state(broken, "°C")
    # Long after the fast change it began with has ended
    await pump.minutes(NOW + 30 * MIN, 180)
    after = pump.recorder.status()["hp"]["flow"]
    assert isinstance(pump.recorder.flow, FlowShadow)
    house = pump.recorder.flow.house_status(pump.config)

    assert (after["room_c"], after["target_c"]) == (pytest.approx(21.0), pytest.approx(before["target_c"], abs=0.2))
    assert (house["rooms_implausible"], house["rooms_stale"], len(house["rooms_used"])) == ([BROKEN], [BROKEN], 3)
    # The row keeps the value, marked, so the house model does not take the other rooms for the whole house
    assert pump.rows()[-1]["rooms"][BROKEN] == float(broken) and pump.rows()[-1]["flags"]["stale"] == [BROKEN]


async def test_a_broken_room_does_not_switch_the_heat_pump_off(tmp_path: Path) -> None:
    """One of four rooms shows 85 °C while the others cool down to 17 °C: their mean would be 34 °C."""
    plant = Plant(tmp_path)
    others = {"sensor.kueche": "21.0", BROKEN: "21.0", "sensor.schlafzimmer": "21.0"}
    plant.config.house.rooms = [Room(entity_id=e) for e in (ROOM, *others)]
    tick = plant.flow.tick

    async def with_all_rooms(config: Any, states: dict[str, Any], minutes: Any, now: datetime) -> None:
        await tick(config, states | {e: {"state": v, "last_updated": now.isoformat()} for e, v in others.items()}, minutes, now)

    plant.flow.tick = with_all_rooms  # type: ignore[method-assign]
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(20)
    others[BROKEN] = "85.0"
    await plant.run(120)
    plant.room = 17.0
    others |= {"sensor.kueche": "17.0", "sensor.schlafzimmer": "17.0"}

    await plant.run(180)

    assert not plant.hpsu.blocked


@pytest.mark.parametrize(
    ("value", "counts"),
    [pytest.param(4.9, False, id="colder"), pytest.param(5.0, True, id="lowest"), pytest.param(40.0, True, id="highest"), pytest.param(40.1, False, id="hotter")],
)
def test_the_range_of_a_room(value: float, counts: bool) -> None:
    # Rows recorded before the rule carry no mark
    row = {"rooms": {"sensor.a": 21.0, "sensor.b": value}, "flags": {}}

    assert (plausible(value), left_out(row)) == (counts, (("sensor.b",), ())[counts])


# Outside temperature


async def _garden_gone(pump: Pump, minutes: int) -> None:
    """The outside temperature comes from the garden; its sensor is gone for these minutes."""
    pump.config.learning_sources.outdoor_temperature = GARDEN
    pump.extra[GARDEN] = pump._state("4.0", "°C")
    await pump.minutes(NOW, 10)
    pump.extra[GARDEN] = pump._state("unavailable")
    await pump.minutes(NOW + 10 * MIN, minutes)


def _outside_notes(pump: Pump) -> list[str]:
    return [n for n in pump.notes() if "Außentemperatur" in n]


async def test_an_outside_temperature_that_is_gone_is_told_once(pump: Pump) -> None:
    await _garden_gone(pump, 60)
    flow = pump.recorder.status()["hp"]["flow"]
    [note] = _outside_notes(pump)
    pump.extra[GARDEN] = pump._state("3.0", "°C")
    await pump.minutes(NOW + 70 * MIN, 5)

    assert (flow["reason"], flow["target_c"]) == ("no_outside", None)
    assert GARDEN in note
    assert _outside_notes(pump)[1:] == ["Außentemperatur wieder da: Sunflow berechnet das Vorlauf-Ziel wieder."]


async def test_a_short_gap_of_the_outside_temperature_is_not_told(pump: Pump) -> None:
    await _garden_gone(pump, 12)

    assert _outside_notes(pump) == []
    # The mean of the last quarter of an hour goes on
    assert pump.recorder.status()["hp"]["flow"]["target_c"] is not None


async def test_without_heating_a_missing_outside_temperature_is_not_told(pump: Pump) -> None:
    pump.config.house.climate.mode = "off"

    await _garden_gone(pump, 60)

    assert _outside_notes(pump) == []
