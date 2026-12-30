"""Tests for the hints on values missing regularly in the recording."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sunflow.analysis.data_gaps import find_gaps
from sunflow.analysis.recommendations import build
from sunflow.config.models import DeviceConfig, ForecastPlane, SunflowConfig, Vehicle

START = datetime(2026, 12, 1, tzinfo=UTC)
DAYS = 14
Change = Callable[[dict[str, Any]], None]


def _config() -> SunflowConfig:
    return SunflowConfig(
        devices=[DeviceConfig(id="bat", ha_device_id="b", profile="solax_modbus/sofar", profile_version=1, name="Sofar")],
        vehicles=[Vehicle(id="car", name="Fiat", capacity_wh=42000, soc_entity="sensor.fiat_soc")],
        forecast_planes=[ForecastPlane(source="solcast", ref="roof", name="Roof", device_id="bat", strings=["bat:1", "bat:2"])],
    )


def _rows() -> list[dict[str, Any]]:
    """Two weeks without gaps; the sun shines from 9 to 15 h, the strings report 0 W in the dark."""
    rows = []
    for index in range(DAYS * 96):
        start = START + timedelta(minutes=15 * index)
        light = 9 <= start.hour < 15
        rows.append({
            "start": start.isoformat(), "samples": 15, "actual_grid_w": 300.0, "actual_load_w": 400.0, "weather_temp": 2.0,
            "forecast_pv_w": 2000.0 if light else 0.0,
            "actual_strings": {"bat:1": 900.0 if light else 0.0, "bat:2": 800.0 if light else 0.0},
            "actual_batteries": {"bat": {"soc_wh": 9000.0, "battery_w": 0.0}}, "actual_levels": {"vehicle:car": 60.0},
        })
    return rows


def _changed(change: Change, first_day: int = 0, last_day: int = DAYS - 1, hours: range = range(9, 14)) -> list[dict[str, Any]]:
    """The rows with a change in some hours of some days."""
    rows = _rows()
    inside = [r for r in rows if first_day <= (m := datetime.fromisoformat(r["start"]) - START).days <= last_day and m.seconds // 3600 in hours]
    for row in inside:
        change(row)
    return rows


def _without_soc(row: dict[str, Any]) -> None:
    row["actual_batteries"] = {"bat": {"soc_wh": None, "battery_w": 0.0}}


def _without_grid(row: dict[str, Any]) -> None:
    row |= {"actual_grid_w": None, "actual_load_w": None}


def _without_string(row: dict[str, Any]) -> None:
    row["actual_strings"] = {"bat:1": 900.0, "bat:2": 0.0}


def _without_car(row: dict[str, Any]) -> None:
    row["actual_levels"] = {}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param(lambda row: None, [], id="complete"),
        pytest.param(_without_soc, ["battery_soc"], id="battery-soc"),
        pytest.param(_without_grid, ["grid"], id="grid-hides-the-calculated-load"),
        pytest.param(lambda row: row.update(actual_load_w=None), ["load"], id="load"),
        pytest.param(_without_string, ["string"], id="one-string-of-the-plane"),
        pytest.param(_without_car, ["vehicle_soc"], id="car"),
        pytest.param(lambda row: row.update(weather_temp=None), ["weather_temp"], id="temperature"),
        pytest.param(lambda row: row.update(samples=None, actual_grid_w=None, actual_load_w=None, actual_levels={}), [], id="sunflow-was-off"),
    ],
)
def test_regular_gaps_are_found(change: Change, expected: list[str]) -> None:
    """Five hours missing every day are named; times Sunflow did not record are no gap of a sensor."""
    assert [gap.kind for gap in find_gaps(_config(), _changed(change), UTC)] == expected


@pytest.mark.parametrize(
    ("first_day", "last_day", "hours"),
    [
        pytest.param(0, 8, range(24), id="over-for-days"),
        pytest.param(12, 13, range(24), id="a-single-outage"),
        pytest.param(0, 13, range(3, 4), id="an-hour-a-day"),
        pytest.param(0, 9, range(24), id="car-added-later"),
    ],
)
def test_no_hint_for_passing_gaps(first_day: int, last_day: int, hours: range) -> None:
    """Outages that are over, happened once or are short, and values that only came later are no hint."""
    assert find_gaps(_config(), _changed(_without_car, first_day, last_day, hours), UTC) == []


def test_sensor_that_never_reported() -> None:
    """A car whose state of charge never came is missing all the time."""
    gaps = find_gaps(_config(), _changed(_without_car, hours=range(24)), UTC)

    assert [(gap.kind, gap.share, gap.days) for gap in gaps] == [("vehicle_soc", 1.0, DAYS)]


@pytest.mark.parametrize(
    "moved",
    [
        # Taken over with a battery, moved to the profile without one: the rows since have none
        pytest.param(timedelta(days=1), id="a-day-ago"),
        pytest.param(timedelta(minutes=15), id="in-the-last-quarter-hour"),
    ],
)
def test_no_hint_for_a_battery_no_longer_recorded(moved: timedelta) -> None:
    """A battery whose state of charge never came is no hint once it is no longer recorded."""
    rows = _changed(_without_soc, hours=range(24))
    since = datetime.fromisoformat(rows[-1]["start"]) + timedelta(minutes=15) - moved
    for row in rows:
        if datetime.fromisoformat(row["start"]) >= since:
            row["actual_batteries"] = {}

    assert find_gaps(_config(), rows, UTC) == []


def test_recommendation_names_the_sensor_and_its_page() -> None:
    """The hint names the car, the share and leads to the vehicles."""
    found = build(_config(), None, {}, _changed(_without_car), DAYS, None, [])

    hint = next(r for r in found if r["id"] == "data_gap:vehicle_soc:car")
    assert hint["title"].startswith("Fiat: Ladestand fehlt in 21")
    assert hint["action"] == {"type": "navigate", "view": "setup", "step": "vehicles"}


def test_state_of_charge_that_never_came_names_the_reasons() -> None:
    """No capacity or no battery at all: the sensor is not blamed."""
    found = build(_config(), None, {}, _changed(_without_soc, hours=range(24)), DAYS, None, [])

    hint = next(r for r in found if r["id"] == "data_gap:battery_soc:bat")
    assert hint["title"].endswith("Kein Ladestand des Speichers")
    assert "kein Speicher angeschlossen" in hint["text"]
    assert "Prüfe in Home Assistant" not in hint["text"]
