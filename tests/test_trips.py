"""Trips of a car from a calendar: departure and charge."""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from sunflow.config.models import ChargingProfile, DeviceConfig, FlexSettings, SunflowConfig, Vehicle
from sunflow.devices.discovery import Snapshot
from sunflow.ha import HACommandError
from sunflow.planning.habits import Departure
from sunflow.planning.plan import flex_loads
from sunflow.planning.trips import Trip, next_trip, trips_from, vehicle_trips

CAR = Vehicle(id="car", name="Car", capacity_wh=50000, soc_entity="sensor.soc", trip_calendar="calendar.car", consumption_kwh_100km=20)
# A Wednesday
START = datetime(2026, 11, 4, 20, tzinfo=UTC)
MORNING = START + timedelta(hours=14)
ZONES = {
    "zone.home": {"state": "0", "attributes": {"latitude": 50.0, "longitude": 8.0, "friendly_name": "Zuhause"}},
    "zone.office": {"state": "0", "attributes": {"latitude": 50.5, "longitude": 8.0, "friendly_name": "Büro"}},
}


def _event(summary: str, start: str = "2026-11-05T12:00:00+00:00", **more: str) -> dict[str, str]:
    return {"summary": summary, "start": start, "end": start, **more}


@pytest.mark.parametrize(
    ("event", "km", "soc", "lead_min"),
    [
        pytest.param(_event("Messe 120 km"), 120, 63, 60, id="distance in the title"),
        pytest.param(_event("Messe", description="hin und zurück 37,5 km"), 37.5, 30, 30, id="in the description, decimal comma"),
        pytest.param(_event("Weit weg 600 km"), 600, 100, 300, id="more than the battery holds"),
        pytest.param(_event("Messe 80 %"), None, 80, 30, id="charge in the title"),
        pytest.param(_event("Termin", location="Büro, Hauptstraße 1"), 144.6, 72.8, 72, id="place is a zone"),
        pytest.param(_event("Termin", location="Musterstadt"), None, None, 30, id="unknown place"),
    ],
)
def test_what_an_event_says(event: dict[str, str], km: float | None, soc: float | None, lead_min: float) -> None:
    """Distance there and back, the charge for it with a reserve, and leaving in time."""
    (trip,) = trips_from([event], CAR, ZONES, UTC)

    assert (trip.km, trip.soc_pct) == (pytest.approx(km, abs=0.1), pytest.approx(soc, abs=0.1))
    assert (datetime(2026, 11, 5, 12, tzinfo=UTC) - trip.departure) / timedelta(minutes=1) == pytest.approx(lead_min, abs=0.5)


def test_whole_day_and_title_filter() -> None:
    """A whole-day event leaves at 8:00; events without the wanted text are none of this car."""
    car = CAR.model_copy(update={"trip_text": "auto"})

    trips = trips_from([_event("Zahnarzt"), _event("Auto Ausflug", "2026-11-07")], car, {}, UTC)

    assert trips == [Trip(departure=datetime(2026, 11, 7, 8, tzinfo=UTC))]


@pytest.mark.parametrize(
    ("leaves", "counts"),
    [
        pytest.param(None, True, id="no usual departure"),
        pytest.param(MORNING + timedelta(hours=2), True, id="before the usual one"),
        pytest.param(MORNING - timedelta(hours=3), True, id="later that day"),
        pytest.param(MORNING - timedelta(hours=16), False, id="the day after"),
    ],
)
def test_which_charge_a_trip_is_for(leaves: datetime | None, counts: bool) -> None:
    """The last one before it."""
    trip = Trip(departure=MORNING)

    assert (next_trip([trip], leaves, START - timedelta(hours=5), START + timedelta(days=2), UTC) == trip) == counts


def _planned(library: Any, trips: list[Trip], flex: FlexSettings, departure: Departure | None = None) -> Any:
    entities = [{"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"}]
    states = {"binary_sensor.goe_car": {"state": "on", "attributes": {}}, "sensor.soc": {"state": "40", "attributes": {}}}
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=entities, states=states, energy_prefs=None)
    config = SunflowConfig(
        devices=[DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")],
        vehicles=[CAR], charging=[ChargingProfile(vehicle_id="car", wallbox_id="wb", flex=flex)],
    )  # fmt: skip
    slots = [START + timedelta(minutes=15 * i) for i in range(160)]
    departures = {"wb": departure} if departure else None
    _, (info,), _, _ = flex_loads(config, library.profiles, snapshot, slots, UTC, departures=departures, trips={"car": trips})
    return info


def test_a_trip_raises_the_target_and_moves_the_departure(library: Any) -> None:
    """Earlier than usual and further than the usual target reaches."""
    usual = Departure(workday=MORNING.time(), weekend=None, sessions=10)
    trip = Trip(departure=MORNING - timedelta(hours=4), km=160, soc_pct=79)

    info = _planned(library, [trip], FlexSettings(target=60), usual)

    assert (info.target, info.deadline, info.learned_departure, info.trip) == (79, trip.departure, False, trip)


def test_a_short_trip_later_that_day_changes_nothing(library: Any) -> None:
    """The usual target is enough, and the car leaves before."""
    usual = Departure(workday=MORNING.time(), weekend=None, sessions=10)
    trip = Trip(departure=MORNING + timedelta(hours=4), km=20, soc_pct=23)

    info = _planned(library, [trip], FlexSettings(target=60), usual)

    assert (info.target, info.deadline, info.learned_departure) == (60, MORNING, True)


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        pytest.param({"response": {"calendar.car": {"events": [_event("80 %")]}}}, {"car": 1}, id="answers"),
        pytest.param(HACommandError("not_found", "gone"), {}, id="unavailable"),
    ],
)
async def test_trips_of_the_cars_with_a_calendar(answer: Any, expected: dict[str, int]) -> None:
    """A calendar that fails leaves the usual plan."""
    config = SunflowConfig(vehicles=[CAR, Vehicle(id="other", name="Other", capacity_wh=40000)])

    # A list: an exception in it is raised
    client = AsyncMock(call_service=AsyncMock(side_effect=[answer]))

    async def uncached(entity_id: str, fetch: Any) -> Any:
        return await fetch()

    trips = await vehicle_trips(client, config, {}, START, UTC, uncached)

    assert {vehicle: len(found) for vehicle, found in trips.items()} == expected
