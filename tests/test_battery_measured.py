"""Tests for planning with the measured battery capacity."""

from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sunflow.analysis.recommendations import battery_capacity
from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.site import device_parameters
from sunflow.planning.battery_measured import measured_capacity, store_learned

E3DC = "e3dc_rscp/home_power_station"


def _months(*values: float) -> list[dict[str, Any]]:
    return [{"month": f"2026-{n:02d}", "capacity_wh": value} for n, value in enumerate(values, 1)]


def _device(parameters: dict[str, float], learned: dict[str, float]) -> DeviceConfig:
    return DeviceConfig(
        id="bat", ha_device_id="b", profile=E3DC, profile_version=1, name="E3DC", parameters=parameters, learned=learned
    )


def _snapshot(reported: str) -> Snapshot:
    """The station with the capacity it reports."""
    entity = {
        "entity_id": "sensor.capacity", "unique_id": "S10_system-battery-installed-capacity", "device_id": "b", "disabled_by": None,
    }
    state = {"state": reported, "attributes": {"unit_of_measurement": "Wh"}}
    return Snapshot(entries=[], devices=[], entities=[entity], states={"sensor.capacity": state}, energy_prefs=None)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        pytest.param([23000, 23200], None, id="too-few-months"),
        pytest.param([23000, 23200, 23100], 23100, id="three-agree"),
        pytest.param([20152, 10699, 20302, 20378], 20300, id="one-month-gone-wrong"),
        pytest.param([10000, 15000, 20000, 25000], None, id="no-agreement"),
        pytest.param([30000, 30000, 30000, 20000, 20000, 20000, 20000, 20000, 20000], 20000, id="only-the-newest-six"),
    ],
)
def test_measured_capacity(values: list[float], expected: float | None) -> None:
    """Several months must agree; a single odd one neither sets nor moves the value."""
    assert measured_capacity(_months(*values)) == expected


@pytest.mark.parametrize(
    ("parameters", "learned", "reported", "effective"),
    [
        pytest.param({}, {}, "28929", 28929, id="reported-until-measured"),
        pytest.param({}, {"capacity_wh": 23000.0}, "28929", 23000, id="measured-before-reported"),
        pytest.param({}, {"capacity_wh": 23000.0}, "unavailable", 23000, id="device-silent"),
        pytest.param({}, {"capacity_wh": 14000.0}, "28929", 28929, id="modules-added-since"),
        pytest.param({}, {"capacity_wh": 40000.0}, "28929", 28929, id="implausibly-large"),
        pytest.param({"capacity_wh": 25000.0}, {"capacity_wh": 23000.0}, "28929", 25000, id="own-value-wins"),
    ],
)
def test_capacity_planned_with(
    library: ProfileLibrary, parameters: dict[str, float], learned: dict[str, float], reported: str, effective: float
) -> None:
    """The order: own value, plausible measurement, what the device reports."""
    result = device_parameters(library.profiles[E3DC], _device(parameters, learned), _snapshot(reported))

    assert {p["name"]: p["effective"] for p in result}["capacity_wh"] == effective


@pytest.mark.parametrize(
    ("before", "value", "changed"),
    [
        pytest.param({}, 23000.0, [("E3DC", None, 23000.0)], id="first"),
        pytest.param({"capacity_wh": 23100.0}, 23000.0, [], id="moved-a-little"),
        pytest.param({"capacity_wh": 24000.0}, 23000.0, [("E3DC", 24000.0, 23000.0)], id="moved-clearly"),
    ],
)
def test_store_learned(before: dict[str, float], value: float, changed: list[tuple[str, float | None, float]]) -> None:
    """Small moves of the daily estimate do not rewrite the configuration."""
    assert store_learned(SunflowConfig(devices=[_device({}, before)]), {"bat": value}) == changed


@pytest.mark.parametrize(
    ("parameters", "learned", "suggested"),
    [
        pytest.param({"capacity_wh": 28900.0}, {"capacity_wh": 23040.0}, [23000], id="own-value-too-high"),
        pytest.param({"capacity_wh": 23500.0}, {"capacity_wh": 23000.0}, [], id="close-enough"),
        pytest.param({}, {"capacity_wh": 23000.0}, [], id="measured-is-used-already"),
        pytest.param({"capacity_wh": 28900.0}, {}, [], id="not-measured"),
    ],
)
def test_recommendation(parameters: dict[str, float], learned: dict[str, float], suggested: list[float]) -> None:
    """Only an own value that is clearly off is worth a hint."""
    found = battery_capacity(SunflowConfig(devices=[_device(parameters, learned)]))

    assert [r.action["value"] for r in found if r.action] == suggested


async def test_runner_measures_once_a_day(monkeypatch: pytest.MonkeyPatch, library: ProfileLibrary) -> None:
    """The measurement needs no capacity set, lands in the device and is saved; the next call within the day does nothing."""
    from sunflow.analysis.energy import BatteryCounters
    from sunflow.shadow import runner as module
    from sunflow.shadow.runner import ShadowRunner

    config = SunflowConfig(devices=[_device({}, {})])
    saved: list[SunflowConfig] = []
    asked: list[str] = []

    async def history(client: object, charge: str, *args: object, **kwargs: object) -> dict[str, Any]:
        asked.append(charge)
        return {"months": _months(23000, 23200, 23100)}

    async def snapshot() -> Snapshot:
        return _snapshot("unavailable")

    async def timezone(client: object) -> ZoneInfo:
        return ZoneInfo("Europe/Berlin")

    counters = BatteryCounters(device_id="bat", name="E3DC", charge="in", discharge="out", soc="soc", capacity_wh=0.0)
    monkeypatch.setattr(module, "battery_counters", lambda *args, **kwargs: [counters])
    monkeypatch.setattr(module, "capacity_history", history)
    monkeypatch.setattr(module, "local_timezone", timezone)
    runner = SimpleNamespace(
        _capacity_at=None, _store=SimpleNamespace(load=lambda: config, save=saved.append), _library=library,
        snapshots=SimpleNamespace(get=snapshot), _client=object(),
    )

    await ShadowRunner._update_measured_capacity(runner)  # type: ignore[arg-type]
    await ShadowRunner._update_measured_capacity(runner)  # type: ignore[arg-type]

    assert asked == ["in"]
    assert [c.devices[0].learned for c in saved] == [{"capacity_wh": 23100.0}]
