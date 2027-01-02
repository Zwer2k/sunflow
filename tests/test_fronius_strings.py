"""Fronius: PV strings from the MPPT child devices, and the changeover from the whole PV as string 1."""

from datetime import UTC, datetime
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import DeviceConfig, ForecastPlane, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot, as_sub_device, discover, part_ids
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.site import string_powers
from sunflow.planning.pv_sun import string_power_entities
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import ShadowStore

NET = {"power_flow-power_battery": -500, "power_flow-power_grid": 0, "power_flow-power_photovoltaics": 3000}
SOLAR_API = {"current_dc": 5, "voltage_dc": 400, "current_dc_2": 3, "voltage_dc_2": 300}
# Modules 3 and 4 are the battery
MODBUS = {"modbus-mppt_1_power_dc": 2010, "modbus-mppt_2_power_dc": 910, "modbus-mppt_3_power_dc": 500, "modbus-mppt_4_power_dc": 0}
STORAGE = {"state_of_charge": 50, "voltage_dc": 210, "current_dc": 2}


def _mppt(key: str) -> str:
    digits = [c for c in key if c.isdigit()]
    return digits[0] if digits else "1"


def _snapshot(values: dict[str, int], inverters: tuple[str, ...] = ("111",), children: bool = True) -> Snapshot:
    """SolarNet with battery and inverters; the MPPT values on child devices (Home Assistant 2026.11) or the inverter."""
    devices: list[dict[str, Any]] = [{"id": "net", "name": "SolarNet", "config_entries": ["fr"], "via_device_id": None}]
    rows = [("net", f"net-{key}", value) for key, value in NET.items()]
    devices.append({"id": "bat", "name": "Storage", "config_entries": ["fr"], "via_device_id": "net"})
    rows += [("bat", f"BYD1-{key}", value) for key, value in STORAGE.items()]
    for serial in inverters:
        devices.append({"id": serial, "name": "Inverter", "config_entries": ["fr"], "via_device_id": "net"})
        rows.append((serial, f"{serial}-power_ac", 2900))
        numbers = sorted({_mppt(key) for key in values}) if children else []
        devices += [
            {"id": f"{serial}-m{n}", "name": f"MPPT {n}", "config_entry_id": "fr", "parent_device_id": serial} for n in numbers
        ]
        rows += [(f"{serial}-m{_mppt(key)}" if children else serial, f"{serial}-{key}", value) for key, value in values.items()]
    parents = {d["id"]: d for d in devices}
    entities = [
        {"entity_id": f"sensor.{uid.replace('-', '_')}", "unique_id": uid, "device_id": device, "config_entry_id": "fr", "disabled_by": None}
        for device, uid, _ in rows
    ]
    return Snapshot(
        entries=[{"entry_id": "fr", "domain": "fronius", "title": "Fronius", "state": "loaded"}],
        devices=[as_sub_device(d, parents) for d in devices],
        entities=entities,
        states={
            e["entity_id"]: {"entity_id": e["entity_id"], "state": str(value), "attributes": {"unit_of_measurement": "W"}}
            for e, (_, _, value) in zip(entities, rows, strict=True)
        },
        energy_prefs=None,
    )


def _config(*strings: str) -> SunflowConfig:
    return SunflowConfig(
        devices=[DeviceConfig(id="f", name="Fronius", profile="fronius/gen24", profile_version=1, ha_device_id="net")],
        forecast_planes=[ForecastPlane(source="forecast_solar", ref="s", name="S", device_id="f", strings=list(strings))],
    )


@pytest.mark.parametrize(
    ("snapshot", "expected"),
    [
        pytest.param(_snapshot(SOLAR_API | MODBUS), {"f:1": 2010, "f:2": 910}, id="modbus-without-the-battery-modules"),
        pytest.param(_snapshot(SOLAR_API), {"f:1": 2000, "f:2": 900}, id="solar-api-voltage-times-current"),
        pytest.param(_snapshot(SOLAR_API | MODBUS, children=False), {"f:1": 2010, "f:2": 910}, id="before-child-devices"),
        pytest.param(
            _snapshot(SOLAR_API | {"current_dc_3": 2, "voltage_dc_3": 250}), {"f:1": 2000, "f:2": 900, "f:3": 500}, id="three-trackers",
        ),
        pytest.param(_snapshot(SOLAR_API, ("111", "222")), {"f:1": 3000}, id="several-inverters-only-the-whole"),
    ],
)
def test_strings(library: ProfileLibrary, snapshot: Snapshot, expected: dict[str, float]) -> None:
    """Each PV tracker is a string; the battery is none."""
    assert string_powers(_config(), library.profiles, snapshot) == expected


def test_mppt_devices_belong_to_solarnet(library: ProfileLibrary) -> None:
    """The child devices of the inverter are parts of SolarNet, not devices of their own."""
    snapshot = _snapshot(SOLAR_API)
    assert sorted(part_ids(snapshot, "net")) == ["111", "111-m1", "111-m2", "bat"]
    [integration] = discover(snapshot, library)
    assert [(d.name, d.profile) for d in integration.devices] == [("SolarNet", "fronius/gen24")]


@pytest.mark.parametrize(
    ("string", "entity"),
    [
        pytest.param("f:0", "sensor.net_power_flow_power_photovoltaics", id="whole"),
        pytest.param("f:2", "sensor.111_modbus_mppt_2_power_dc", id="string"),
    ],
)
def test_statistics_of_a_plane(library: ProfileLibrary, string: str, entity: str) -> None:
    """A plane learns from the statistics of its string or of the whole PV."""
    config = _config(string)
    snapshot = _snapshot(SOLAR_API | MODBUS)
    assert string_power_entities(config, library.profiles, snapshot, config.forecast_planes[0]) == [entity]


def test_whole_is_measured_while_a_plane_uses_it(library: ProfileLibrary) -> None:
    """Next to the strings, for planes assigned before the strings were known."""
    assert string_powers(_config("f:0"), library.profiles, _snapshot(SOLAR_API)) == {"f:1": 2000, "f:2": 900, "f:0": 3000}


def test_migration_notes_fronius_devices(tmp_path: Path) -> None:
    """Only devices of the profile that had no strings are marked."""
    stored = _config("f:1").model_dump(mode="json") | {"version": 9}
    stored["devices"].append({"id": "h", "name": "Huawei", "profile": "huawei_solar/pv_only", "profile_version": 1, "ha_device_id": "hw"})
    (tmp_path / "config.json").write_text(json.dumps(stored))
    assert ConfigStore(tmp_path).load().whole_strings == ["f"]


@pytest.mark.parametrize(
    ("measured", "plane", "pending", "recorded"),
    [
        pytest.param({"f:1": 2000.0, "f:2": 900.0}, ["f:0"], [], {"f:0": 2500.0, "h:1": 40.0}, id="strings-known-now"),
        pytest.param({"f:1": 3000.0}, ["f:1"], ["f"], {"f:1": 2500.0, "h:1": 40.0}, id="still-only-the-whole"),
    ],
)
def test_changeover_keeps_plane_and_history(
    tmp_path: Path, measured: dict[str, float], plane: list[str], pending: list[str], recorded: dict[str, float]
) -> None:
    """What was called string 1 goes on as the whole PV, in the plane and in the records."""
    store, shadow = ConfigStore(tmp_path), ShadowStore(tmp_path)
    config = _config("f:1")
    config.whole_strings = ["f"]
    store.save(config)
    start = datetime(2027, 1, 1, 12, tzinfo=UTC)
    shadow.store_actual(start, {"actual_strings": json.dumps({"f:1": 2500.0, "h:1": 40.0})})
    runner = ShadowRunner(SimpleNamespace(connected=True), store, None, shadow)

    runner._separate_strings(SimpleNamespace(strings=dict(measured)))

    saved = store.load()
    assert saved.forecast_planes[0].strings == plane
    assert saved.whole_strings == pending
    assert shadow.rows(start)[0]["actual_strings"] == recorded
