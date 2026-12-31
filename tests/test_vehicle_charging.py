"""Charging a car by the vehicle standard: car limit, minimum SoC, current limits, commands and waking."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sunflow.config.models import ChargingProfile, DeviceConfig, FlexSettings, SunflowConfig, Vehicle
from sunflow.control.vehicle_commands import VehicleCommander, limit_value
from sunflow.control.wake import CAR, GIVE_UP, WAKE_ATTEMPTS, WALLBOX, WakeState, refresh_due, wake_step
from sunflow.devices.discovery import Snapshot
from sunflow.devices.executor import EepromGuard
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.plan import FAST_URGENCY, WAIT_URGENCY, flex_loads
from sunflow.planning.vehicle_soc import Learned, estimator
from sunflow.planning.vehicles import vehicle_current_limits

START = datetime(2026, 11, 28, 12, tzinfo=UTC)
GOE_ENTITIES = [
    {"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"},
    {"entity_id": "sensor.goe_power", "unique_id": "123456-sensor-nrg-11", "device_id": "goe"},
    {"entity_id": "select.goe_frc", "unique_id": "123456-select-frc-frc", "device_id": "goe"},
    {"entity_id": "number.goe_amp", "unique_id": "123456-number-amp-0", "device_id": "goe"},
]


def _plan(library: ProfileLibrary, vehicle: Vehicle, car_states: dict[str, str]) -> tuple[Any, Any]:
    """The load and info of a go-e with this car plugged in and a target of 90 %."""
    states = {
        "binary_sensor.goe_car": {"state": "on", "attributes": {}},
        "sensor.goe_power": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
    } | {e: {"state": s, "attributes": {"unit_of_measurement": "%"}} for e, s in car_states.items()}
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=GOE_ENTITIES, states=states, energy_prefs=None)
    wallbox = DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")
    config = SunflowConfig(
        devices=[wallbox], vehicles=[vehicle],
        charging=[ChargingProfile(vehicle_id=vehicle.id, wallbox_id="wb", flex=FlexSettings(target=90))],
    )
    loads, (info,), _, _ = flex_loads(
        config, library.profiles, snapshot, [START + timedelta(minutes=15 * i) for i in range(8)], ZoneInfo("Europe/Berlin")
    )
    return (loads[0] if loads else None), info


CAR_FIELDS = dict(id="car", name="Car", capacity_wh=60000, soc_entity="sensor.car_soc", charge_limit_entity="sensor.car_limit")


@pytest.mark.parametrize(
    ("vehicle", "car_states", "expected"),
    [
        # The car stops at 70 % itself: planning more would wait for energy that never goes in
        pytest.param(Vehicle(**CAR_FIELDS), {"sensor.car_soc": "50", "sensor.car_limit": "70"}, (70.0, 70.0, False), id="car-limit-caps"),
        pytest.param(Vehicle(**CAR_FIELDS), {"sensor.car_soc": "50", "sensor.car_limit": "100"}, (90.0, None, False), id="car-limit-above"),
        # Sunflow writes its target into the car: the car's present limit does not cap
        pytest.param(
            Vehicle(**CAR_FIELDS, profile="tesla_fleet/vehicle", ha_device_id="tesla", commands=True, sync_charge_limit=True),
            {"sensor.car_soc": "50", "sensor.car_limit": "70"}, (90.0, None, False), id="synced-limit",
        ),
        # Below the minimum: only up to it, at once
        pytest.param(Vehicle(**CAR_FIELDS, min_soc_pct=30), {"sensor.car_soc": "20"}, (30.0, None, True), id="below-minimum"),
        pytest.param(Vehicle(**CAR_FIELDS, min_soc_pct=30), {"sensor.car_soc": "40"}, (90.0, None, False), id="above-minimum"),
    ],
)
def test_target_of_the_car(library: ProfileLibrary, vehicle: Vehicle, car_states: dict[str, str], expected: tuple[float, float | None, bool]) -> None:
    """The plan's target follows the car's own limit and its minimum SoC."""
    load, info = _plan(library, vehicle, car_states)

    assert (info.target, info.car_limit, info.min_soc_charge) == expected
    assert load.urgency == (FAST_URGENCY if expected[2] else WAIT_URGENCY)


def test_unknown_soc_counts_as_empty_below_a_minimum(library: ProfileLibrary) -> None:
    """As evcc: with a minimum set, a car whose SoC is unknown gets the minimum at once."""
    load, info = _plan(library, Vehicle(**CAR_FIELDS, min_soc_pct=20), {"sensor.car_soc": "unavailable"})

    assert (info.current, info.soc_assumed, info.target, info.min_soc_charge) == (0.0, True, 20.0, True)
    assert load.energy_wh == pytest.approx(20 / 100 * 60000 / 0.9)


def test_slower_near_full_ends_the_charge_earlier(library: ProfileLibrary, monkeypatch: pytest.MonkeyPatch) -> None:
    """The car takes 5.5 instead of 11 kW from 80 %: the last 10 % need half an hour more."""
    monkeypatch.setattr(estimator, "learned", {"car": Learned(efficiency=0.9, taper={"80": 5520, "85": 5520})})

    load, info = _plan(library, Vehicle(**CAR_FIELDS), {"sensor.car_soc": "85"})

    # 5 % of 60 kWh with 90 %: 3.33 kWh
    assert info.slower_h == pytest.approx(3.333 / 5.52 - 3.333 / 11.04, abs=0.01)
    assert load.available == [True] * 7 + [False]


def test_one_phase_car_limits_the_planned_power(library: ProfileLibrary) -> None:
    """A plug-in hybrid charging on one phase takes at most one phase's current of the wallbox."""
    _, info = _plan(library, Vehicle(**CAR_FIELDS, phases=1), {"sensor.car_soc": "50"})

    assert info.max_power_w == 16 * 230


@pytest.mark.parametrize(
    ("params", "vehicle", "expected"),
    [
        pytest.param({"phases": 3, "min_current_a": 6, "max_current_a": 32}, {}, (3, 6, 32), id="no-car-limits"),
        # The larger minimum, the smaller maximum, the fewer phases
        pytest.param({"phases": 3, "min_current_a": 6, "max_current_a": 32}, {"phases": 1, "min_current_a": 8, "max_power_1p_w": 3680}, (1, 8, 16), id="car-limits"),
        # A car needing more than the wallbox gives still charges with what there is
        pytest.param({"phases": 3, "min_current_a": 6, "max_current_a": 10}, {"min_current_a": 12}, (3, 10, 10), id="minimum-above-maximum"),
    ],
)
def test_current_limits_of_wallbox_and_car(params: dict[str, float], vehicle: dict[str, Any], expected: tuple[int, float, float]) -> None:
    """Wallbox and car limits combine as evcc does."""
    limits = vehicle_current_limits(params, Vehicle(id="c", name="Car", capacity_wh=40000, **vehicle))

    assert (limits["phases"], limits["min_current_a"], limits["max_current_a"]) == expected


@pytest.mark.parametrize(
    ("target", "limits", "expected"),
    [
        pytest.param(80.0, {"charge_limit_min": 50, "charge_limit_max": 100, "charge_limit_step": 1}, 80, id="as-is"),
        # Up, so the car does not stop below the target
        pytest.param(72.0, {"charge_limit_min": 50, "charge_limit_max": 100, "charge_limit_step": 10}, 80, id="step-up"),
        pytest.param(30.0, {"charge_limit_min": 55, "charge_limit_max": 100, "charge_limit_step": 5}, 55, id="range-low"),
        pytest.param(100.0, {"charge_limit_min": 15, "charge_limit_max": 95, "charge_limit_step": 5}, 95, id="range-high"),
    ],
)
def test_limit_value(target: float, limits: dict[str, int], expected: int) -> None:
    """The planned target as a limit the car accepts."""
    assert limit_value(target, limits) == expected


PLUGGED = "2026-12-18T09:00:00+00:00"


@pytest.mark.parametrize(
    ("done", "plugged_at", "soc_updated", "voltage", "due"),
    [
        pytest.param(False, PLUGGED, "2026-12-17T16:31:00+00:00", 12.4, True, id="soc-older-than-plug-in"),
        pytest.param(False, PLUGGED, None, None, True, id="soc-never-reported"),
        pytest.param(False, PLUGGED, "2026-12-18T09:05:00+00:00", 12.4, False, id="soc-fresh"),
        pytest.param(True, PLUGGED, "2026-12-17T16:31:00+00:00", 12.4, False, id="woken-already"),
        pytest.param(False, PLUGGED, "2026-12-17T16:31:00+00:00", 11.2, False, id="aux-battery-low"),
        pytest.param(False, None, "2026-12-17T16:31:00+00:00", 12.4, False, id="plug-in-unknown"),
    ],
)
def test_refresh_on_plug(done: bool, plugged_at: str | None, soc_updated: str | None, voltage: float | None, due: bool) -> None:
    """Woken once after plugging in, only while its SoC predates the plug-in and its 12 V battery is fine."""
    assert refresh_due(done, plugged_at, soc_updated, voltage, 11.5) is due


def test_wake_alternates_then_gives_up() -> None:
    """After a short wait: wallbox and car in turn, a pause between, then a warning once."""
    state = WakeState()
    steps = [
        wake_step(state, True, False, True, True, True, START + timedelta(seconds=s))
        for s in (0, 20, 40, 60, 200, 340, 480, 620, 760, 900, 1040)
    ]

    assert steps == [None, None, WALLBOX, None, CAR, WALLBOX, CAR, WALLBOX, CAR, GIVE_UP, None]
    assert state.attempts == WAKE_ATTEMPTS


@pytest.mark.parametrize(
    ("giving", "charging", "below_limit"),
    [
        pytest.param(False, False, True, id="wallbox-stopped"),
        pytest.param(True, True, True, id="charging"),
        # Stopped at its limit: full, not asleep
        pytest.param(True, False, False, id="at-limit"),
    ],
)
def test_wake_resets(giving: bool, charging: bool, below_limit: bool) -> None:
    """A car that charges, is full or gets no power is not woken, and starts over later."""
    state = WakeState(since=START - timedelta(minutes=30), attempts=WAKE_ATTEMPTS, given_up=True)

    assert wake_step(state, giving, charging, below_limit, True, True, START) is None
    assert (state.since, state.attempts, state.given_up) == (None, 0, False)


class FakeClient:
    """Records action calls."""

    def __init__(self) -> None:
        """Initialize."""
        self.calls: list[tuple[str, str, dict[str, Any], dict[str, Any] | None]] = []

    async def call_service(self, domain: str, service: str, data: dict[str, Any], target: dict[str, Any] | None) -> None:
        """Record a call."""
        self.calls.append((domain, service, data, target))


TESLA = Snapshot(
    entries=[], devices=[{"id": "tesla"}],
    entities=[{"entity_id": "number.m3_limit", "unique_id": "vin-charge_state_charge_limit_soc", "device_id": "tesla"}],
    states={"number.m3_limit": {"entity_id": "number.m3_limit", "state": "70", "attributes": {}}},
    energy_prefs=None,
)


@pytest.mark.parametrize(
    ("commands", "sends"),
    [
        # Within Tesla's 5 min only once; after it again
        pytest.param(True, [True, False, True], id="paced"),
        # Not allowed by the owner: never
        pytest.param(False, [False, False, False], id="not-allowed"),
    ],
)
async def test_commands_are_paced(library: ProfileLibrary, tmp_path: Path, commands: bool, sends: list[bool]) -> None:
    """A command goes out only when allowed and its interval has passed, also after a restart."""
    client = FakeClient()
    car = Vehicle(id="m3", name="Model 3", capacity_wh=60000, ha_device_id="tesla", profile="tesla_fleet/vehicle", commands=commands)

    def commander() -> VehicleCommander:
        return VehicleCommander(client, lambda: library.vehicles, tmp_path, EepromGuard(tmp_path, 10))

    sent = [
        await commander().send(car, "set_charge_limit", TESLA, START + timedelta(minutes=m), {"limit_pct": 80})
        for m in (0, 3, 5)
    ]

    assert sent == sends
    assert client.calls == [("number", "set_value", {"value": 80}, {"entity_id": "number.m3_limit"})] * sends.count(True)


async def test_a_command_that_reached_nobody_is_not_counted(
    library: ProfileLibrary, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The car's entity is unavailable: tried again the next minute, not after the interval; logged once."""
    client = FakeClient()
    car = Vehicle(id="m3", name="Model 3", capacity_wh=60000, ha_device_id="tesla", profile="tesla_fleet/vehicle", commands=True)
    commander = VehicleCommander(client, lambda: library.vehicles, tmp_path, EepromGuard(tmp_path, 10))
    away = replace(TESLA, states={"number.m3_limit": {"entity_id": "number.m3_limit", "state": "unavailable", "attributes": {}}})

    sent = [
        await commander.send(car, "set_charge_limit", snapshot, START + timedelta(minutes=minute), {"limit_pct": 80})
        for minute, snapshot in ((0, away), (1, away), (2, TESLA))
    ]

    assert sent == [False, False, True]
    assert len(client.calls) == 1
    assert caplog.text.count("nicht verfügbar") == 1


async def test_uconnect_commands_are_actions_with_the_car(library: ProfileLibrary, tmp_path: Path) -> None:
    """hass-uconnect has its command buttons only on request; its actions with the car's device always work."""
    client = FakeClient()
    fiat = Vehicle(id="f", name="500e", capacity_wh=37300, ha_device_id="dev500e", profile="uconnect/vehicle", commands=True)
    snapshot = Snapshot(entries=[], devices=[{"id": "dev500e"}], entities=[], states={}, energy_prefs=None)
    commander = VehicleCommander(client, lambda: library.vehicles, tmp_path, EepromGuard(tmp_path, 10))

    assert await commander.send(fiat, "start_charging", snapshot, START)
    assert client.calls == [("uconnect", "charge_now", {"device_id": "dev500e"}, None)]
