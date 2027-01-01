"""Tests for what Home Assistant gets about problems of the devices, and for changing single settings of a consumer."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest
from sunflow.api.app import create_app
from sunflow.api.integration import integration_state
from sunflow.config.models import ChargingProfile, DeviceConfig, DeviceOverride, FlexSettings, SunflowConfig, Vehicle
from sunflow.config.store import ConfigStore
from sunflow.control.controller import DeviceControl, PlanController
from sunflow.devices.discovery import Snapshot
from sunflow.devices.problems import LASTING, NO_VALUES_AFTER, device_problems
from sunflow.devices.profiles import ProfileLibrary

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
SOFAR = DeviceConfig(id="sofar", name="Sofar", ha_device_id="d_inv", profile="solax_modbus/sofar", profile_version=1)
WALLBOX = DeviceConfig(id="wb", name="Wallbox", ha_device_id="d_wb", profile="evcc_intg/loadpoint", profile_version=1)
ROD = DeviceConfig(id="rod", name="Heizstab", ha_device_id="d_rod", profile="generic/switch", profile_version=1)


def _snapshot(state: str = "90", age: timedelta = timedelta(), frozen: dict[str, datetime] | None = None) -> Snapshot:
    """The inverter with its state of charge only."""
    return Snapshot(
        entries=[], devices=[{"id": "d_inv", "config_entries": ["e"], "name": "Sofar"}],
        entities=[{"entity_id": "sensor.soc", "unique_id": "sofar_battery_capacity_total", "device_id": "d_inv"}],
        states={"sensor.soc": {
            "entity_id": "sensor.soc", "state": state, "attributes": {"unit_of_measurement": "%"},
            "last_changed": (NOW - age).isoformat(),
        }},
        energy_prefs=None, frozen=frozen or {},
    )


def _controller(**status: Any) -> Any:
    return SimpleNamespace(
        controllable=lambda device: True, statuses={"sofar": DeviceControl(device_id="sofar", name="Sofar", **status)}
    )


@pytest.mark.parametrize(
    ("snapshot", "status", "expected"),
    [
        pytest.param(_snapshot(), {}, None, id="all well"),
        pytest.param(_snapshot(), {"error": "timeout", "trouble_since": NOW - timedelta(minutes=1)}, None, id="failed once"),
        pytest.param(_snapshot(), {"error": "timeout", "trouble_since": NOW - LASTING}, "control", id="keeps failing"),
        pytest.param(_snapshot(), {"warning": "current ignored", "trouble_since": NOW - LASTING}, "control", id="not as told"),
        pytest.param(_snapshot("unavailable", frozen={"d_inv": NOW - timedelta(hours=1)}), {}, "frozen", id="standing still"),
        pytest.param(_snapshot("unavailable", timedelta(minutes=1)), {}, None, id="reloading"),
        pytest.param(_snapshot("unavailable", NO_VALUES_AFTER), {}, "no_values", id="no values"),
    ],
)
def test_problem_of_a_device(library: ProfileLibrary, snapshot: Snapshot, status: dict[str, Any], expected: str | None) -> None:
    """Only what lasts is a problem: a single failed write or a reload must not send a message."""
    (device,) = device_problems(SunflowConfig(devices=[SOFAR]), library.profiles, _controller(**status), snapshot, NOW)

    assert device["problem"] == expected
    assert (device["reason"] is None, device["since"] is None) == (expected is None, expected is None)


async def test_trouble_lasts_from_the_first_failure_until_it_works(tmp_path: Path) -> None:
    """The time of the first failure stays while it goes on, and is gone with the first step that works."""
    controller = PlanController.__new__(PlanController)
    controller.statuses = {}
    controller._conditions = SimpleNamespace(failed=lambda *a, **k: None, ok=lambda key: None)

    async def fails(device: DeviceConfig, status: DeviceControl) -> None:
        raise ValueError("no answer")

    async def works(device: DeviceConfig, status: DeviceControl) -> None:
        return None

    await controller._safely(SOFAR, fails)
    first = controller.statuses["sofar"].trouble_since
    await controller._safely(SOFAR, fails)
    assert first is not None and controller.statuses["sofar"].trouble_since == first

    await controller._safely(SOFAR, works)
    assert controller.statuses["sofar"].trouble_since is None


@pytest.fixture(name="home")
def home_fixture(tmp_path: Path, library: ProfileLibrary) -> tuple[TestClient, ConfigStore]:
    """A wallbox whose only car charges from the sun there, and a heating rod without a plug."""
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(
        devices=[WALLBOX, ROD],
        vehicles=[Vehicle(id="fiat", name="Fiat", capacity_wh=42000)],
        charging=[ChargingProfile(vehicle_id="fiat", wallbox_id="wb", flex=FlexSettings(strategy="pv_only"))],
        planning={"rod": FlexSettings(target_max=55)},
    ))

    async def snapshot(fresh: bool = False) -> Snapshot:
        return _snapshot()

    async def command(name: str) -> dict[str, str]:
        return {"time_zone": "Europe/Berlin"}

    app = create_app()
    app.state.store = store
    app.state.profiles = library
    app.state.snapshots = SimpleNamespace(get=snapshot)
    app.state.ha = SimpleNamespace(command=command, connected=True)
    app.state.runner = SimpleNamespace(latest=None, request_replan=lambda: None)
    return TestClient(app), store


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        pytest.param([{"strategy": "fast"}], {"strategy": "fast", "target": None, "paused": False}, id="strategy"),
        pytest.param([{"strategy": "cost"}], {"strategy": "cost", "target": None, "paused": False}, id="not the car's own"),
        pytest.param([{"strategy": "fast"}, {"target": 70}], {"strategy": "fast", "target": 70, "paused": False}, id="target keeps the strategy"),
        pytest.param([{"target": 70}, {"paused": True}], {"strategy": None, "target": 70, "paused": True}, id="pause keeps the target"),
        pytest.param([{"paused": True}, {"strategy": "fast"}], {"strategy": "fast", "target": None, "paused": False}, id="strategy ends the pause"),
    ],
)
def test_one_setting_changes_and_the_others_stay(
    home: tuple[TestClient, ConfigStore], changes: list[dict[str, Any]], expected: dict[str, Any]
) -> None:
    """Each entity changes its own setting; at a wallbox until the car is unplugged."""
    client, store = home

    assert [client.patch("/api/v1/control/devices/wb", json=c).status_code for c in changes] == [200] * len(changes)

    override = store.load().overrides["wb"]
    assert override.model_dump(include={"strategy", "target", "paused"}) == expected
    assert (override.until, override.until_done) == (None, True)


@pytest.mark.parametrize(
    "back",
    [pytest.param({"strategy": "pv_only"}, id="the car's own strategy"), pytest.param({"paused": False}, id="not paused")],
)
def test_back_at_the_default_nothing_is_kept(home: tuple[TestClient, ConfigStore], back: dict[str, Any]) -> None:
    """Later changes of the settings apply again once nothing differs from them."""
    client, store = home
    client.patch("/api/v1/control/devices/wb", json={"paused": True})

    assert client.patch("/api/v1/control/devices/wb", json=back).json() is None
    assert store.load().overrides == {}


def test_without_a_plug_a_change_lasts_until_midnight(home: tuple[TestClient, ConfigStore]) -> None:
    """Midnight where the home is."""
    client, store = home

    client.patch("/api/v1/control/devices/rod", json={"strategy": "fast"})

    until = store.load().overrides["rod"].until
    assert until is not None and timedelta() < until - datetime.now(UTC) <= timedelta(hours=25)
    local = until.astimezone(ZoneInfo("Europe/Berlin"))
    assert (local.hour, local.minute) == (0, 0)


def test_a_change_keeps_the_time_chosen_before(home: tuple[TestClient, ConfigStore]) -> None:
    """Set with an end in the app or by an action: Home Assistant's entities do not shorten it."""
    client, store = home
    until = datetime.now(UTC) + timedelta(days=3)
    config = store.load()
    config.overrides["rod"] = DeviceOverride(strategy="fast", until=until)
    store.save(config)

    client.patch("/api/v1/control/devices/rod", json={"target": 50})

    override = store.load().overrides["rod"]
    assert (override.strategy, override.target, override.until) == ("fast", 50, until)


@pytest.mark.parametrize(
    ("device_id", "change", "status"),
    [
        pytest.param("rod", {"target": 56}, 422, id="above the maximum"),
        pytest.param("rod", {"strategy": "nope"}, 422, id="unknown strategy"),
        pytest.param("gone", {"paused": True}, 404, id="unknown consumer"),
    ],
)
def test_refused_changes(home: tuple[TestClient, ConfigStore], device_id: str, change: dict[str, Any], status: int) -> None:
    """Hot water may not get hotter than allowed, also not from Home Assistant."""
    client, store = home

    assert client.patch(f"/api/v1/control/devices/{device_id}", json=change).status_code == status
    assert store.load().overrides == {}


def test_consumer_state_shows_the_cars_own_strategy_and_a_change_at_once(home: tuple[TestClient, ConfigStore]) -> None:
    """Without a change what the car has at this wallbox; a new target before the next plan is there."""
    _, store = home
    config = store.load()
    info = SimpleNamespace(
        device_id="wb", name="Wallbox", kind="vehicle", current=40.0, target=80.0, unit="%", vehicle="Fiat", vehicle_id="fiat",
        vehicle_card=None, soc_assumed=False, need_wh=12000.0, reason=None,
    )
    result = SimpleNamespace(plan=None, battery=None, flex=[info])

    (before,) = integration_state(config, result, NOW, None, None, NOW)["consumers"]
    config.overrides["wb"] = DeviceOverride(target=60, until_done=True)
    (after,) = integration_state(config, result, NOW, None, None, NOW)["consumers"]

    keys = ("strategy", "target", "target_max", "changed", "until_unplugged")
    assert [before[k] for k in keys] == ["pv_only", 80.0, 100.0, False, False]
    assert [after[k] for k in keys] == ["pv_only", 60, 100.0, True, True]
