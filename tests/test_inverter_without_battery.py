"""Hybrid inverters without a battery: recognized by a state of charge of exactly 0 %, and changed after taking over."""

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app
from sunflow.config.models import BatteryCost, DeviceConfig, FeedIn, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot, discover
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.resolver import preview
from sunflow.shadow.runner import take_sample

WITH, WITHOUT = "solax_modbus/sofar", "solax_modbus/sofar_without_battery"
VALUES = {
    "battery_capacity_total": ("0", "%"), "battery_power_total": ("0", "kW"), "pv_power_total": ("4.2", "kW"),
    "active_power_pv_ext": ("0", "kW"), "active_power_pcc_total": ("3.1", "kW"), "active_power_load_sys": ("1.1", "kW"),
}


def _snapshot(soc: str) -> Snapshot:
    """A Sofar HYD as the plugin shows it with or without a battery."""
    values = VALUES | {"battery_capacity_total": (soc, "%")}
    keys = ["select.charger_use_mode", "button.passive_mode_battery_charge_discharge", *(f"sensor.{key}" for key in values)]
    return Snapshot(
        entries=[{"entry_id": "e", "domain": "solax_modbus", "title": "Sofar", "state": "loaded"}],
        devices=[{"id": "inv", "config_entries": ["e"], "name": "Sofar", "manufacturer": "Sofar Solar", "model": "HYDxxKTL-3P"}],
        entities=[
            {"entity_id": k, "unique_id": f"sofar_{k.split('.')[1]}", "device_id": "inv", "config_entry_id": "e", "disabled_by": None}
            for k in keys
        ],
        states={
            f"sensor.{key}": {
                "state": state,
                "attributes": {"unit_of_measurement": unit} | ({"device_class": "battery"} if unit == "%" else {}),
            }
            for key, (state, unit) in values.items()
        },
        energy_prefs=None,
    )


@pytest.mark.parametrize(
    ("soc", "profile"),
    [
        pytest.param("0", WITHOUT, id="none-connected"),
        pytest.param("55", WITH, id="battery"),
        # Home Assistant just started: no reason to drop the battery
        pytest.param("unavailable", WITH, id="no-answer"),
    ],
)
def test_state_of_charge_tells_the_profile(library: ProfileLibrary, soc: str, profile: str) -> None:
    """The plugin creates the battery's entities for every hybrid; only 0 % tells there is none."""
    [integration] = discover(_snapshot(soc), library)

    assert [d.profile for d in integration.devices] == [profile]


def test_reads_pv_and_grid_without_a_battery(library: ProfileLibrary) -> None:
    """The values of the profile with battery, without the battery's."""
    values = {r.role: r.value for r in preview(library.profiles[WITHOUT], _snapshot("0"), "inv")}

    assert (values["pv_power"], values["grid_power"], values["load_power"]) == (4200, -3100, 1100)
    assert not [role for role in values if role.startswith("battery")]


@pytest.mark.parametrize(
    ("soc", "profile", "battery"),
    [
        pytest.param("0", WITHOUT, (None, None), id="without-battery"),
        pytest.param("50", WITH, (None, 0.0), id="with-battery-capacity-unknown"),
    ],
)
async def test_recorded_without_a_battery(
    tmp_path: Path, library: ProfileLibrary, soc: str, profile: str, battery: tuple[float | None, float | None]
) -> None:
    """Without a battery the quarter hours are still recorded: PV, grid and load, no battery."""
    store = ConfigStore(tmp_path / "config.json")
    store.save(SunflowConfig(devices=[DeviceConfig(id="sofar", ha_device_id="inv", profile=profile, profile_version=1, name="Keller")]))
    snapshots = SimpleNamespace(get=lambda: _async(_snapshot(soc)))

    sample = await take_sample(SimpleNamespace(), store, library, snapshots)

    assert sample is not None
    # The plugin counts the export positive: 3.1 kW to the grid
    assert (sample.pv_w, sample.grid_w, sample.load_w) == (4200, -3100, 1100)
    assert (sample.soc_wh, sample.battery_w) == battery
    assert bool(sample.battery_powers) is (profile == WITH)


async def _async(value: Any) -> Any:
    return value


def _client(tmp_path: Path, library: ProfileLibrary, soc: str, profile: str) -> TestClient:
    device = DeviceConfig(
        id="sofar", ha_device_id="inv", profile=profile, profile_version=1, name="Keller", parameters={"min_soc": 15},
        test_passed_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    config = SunflowConfig(
        devices=[device], feed_in={"sofar": FeedIn(rate_ct_per_kwh=8.1)}, battery_costs={"sofar": BatteryCost()},
        measurement_sources={"battery": "sofar", "grid": "sofar"},
    )
    config.control.devices["sofar"] = True
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.store.save(config)
    app.state.profiles = library

    async def snapshot(fresh: bool = False) -> Snapshot:
        return _snapshot(soc)

    app.state.snapshots = SimpleNamespace(get=snapshot)
    return TestClient(app)


def _offered(client: TestClient) -> dict[str, Any] | None:
    [integration] = client.get("/api/v1/discovery").json()
    return integration["devices"][0]["profile_change"]


@pytest.mark.parametrize(
    ("soc", "configured", "offered"),
    [
        pytest.param("0", WITH, (WITHOUT, "missing"), id="no-battery"),
        pytest.param("55", WITHOUT, (WITH, "added"), id="battery-added"),
        pytest.param("55", WITH, None, id="fits"),
        pytest.param("0", WITHOUT, None, id="fits-without"),
        # Discovery takes a silent inverter for one with a battery
        pytest.param("unavailable", WITHOUT, None, id="no-answer"),
    ],
)
def test_change_is_offered(
    tmp_path: Path, library: ProfileLibrary, soc: str, configured: str, offered: tuple[str, str] | None
) -> None:
    """Only where the battery taken over and the one reported differ."""
    change = _offered(_client(tmp_path, library, soc, configured))

    assert (change and (change["profile"], change["battery"])) == offered


def test_change_keeps_the_device_and_drops_the_battery(tmp_path: Path, library: ProfileLibrary) -> None:
    """Same id (its history), name and tariff; nothing of the battery and no control stay."""
    client = _client(tmp_path, library, "0", WITH)

    assert client.put("/api/v1/config/devices/sofar/profile", json={"profile": WITHOUT}).status_code == 200

    config = client.app.state.store.load()
    [device] = config.devices
    assert (device.id, device.name, device.profile, device.parameters, device.test_passed_at) == ("sofar", "Keller", WITHOUT, {}, None)
    assert config.feed_in["sofar"].rate_ct_per_kwh == 8.1
    assert (config.battery_costs, config.control.devices, config.measurement_sources) == ({}, {}, {"grid": "sofar"})
    assert _offered(client) is None


def test_other_profiles_are_refused(tmp_path: Path, library: ProfileLibrary) -> None:
    """Only the profile discovery offers; the configuration stays."""
    client = _client(tmp_path, library, "55", WITH)

    assert client.put("/api/v1/config/devices/sofar/profile", json={"profile": WITHOUT}).status_code == 409
    assert client.app.state.store.load().devices[0].profile == WITH
