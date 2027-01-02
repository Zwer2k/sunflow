"""Fronius: PV strings from the MPPT child devices, and the changeover from the whole PV as string 1."""

from dataclasses import replace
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
from sunflow.devices.resolver import bind_roles, preview
from sunflow.devices.site import pv_strings, string_powers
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


def test_migration_notes_profiles_without_strings(tmp_path: Path) -> None:
    """Devices of the profiles that had no strings are marked, also in a configuration marked once already."""
    stored = _config("f:1").model_dump(mode="json") | {"version": 10, "whole_strings": ["f"]}
    stored["devices"] += [
        {"id": name, "name": name, "profile": profile, "profile_version": 1, "ha_device_id": name}
        for name, profile in (("h", "huawei_solar/pv_only"), ("k", "kostal_plenticore/plenticore"), ("g", "goodwe/hybrid"))
    ]
    (tmp_path / "config.json").write_text(json.dumps(stored))
    assert ConfigStore(tmp_path).load().whole_strings == ["f", "k", "g"]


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


@pytest.mark.parametrize("profile", ["fronius/gen24", "fronius/without_battery"])
def test_house_load_is_positive(library: ProfileLibrary, profile: str) -> None:
    """Fronius gives the load with the sign of the power flow (consuming = negative), and as a positive value next to it."""
    entities = [
        {"entity_id": f"sensor.{key}", "unique_id": f"net-power_flow-{key}", "device_id": "net"}
        for key in ("power_load", "power_load_generated", "power_load_consumed")
    ]
    assert bind_roles(library.profiles[profile], entities)["load_power"] == "sensor.power_load_consumed"


@pytest.mark.parametrize(
    ("keys", "profile"),
    [
        pytest.param(NET, "fronius/gen24", id="battery"),
        pytest.param({k: v for k, v in NET.items() if k != "power_flow-power_battery"}, "fronius/without_battery", id="no-battery"),
        pytest.param({"power_flow-power_photovoltaics": 3000}, "fronius/without_battery", id="no-battery-no-meter"),
    ],
)
def test_battery_power_tells_the_profile(library: ProfileLibrary, keys: dict[str, int], profile: str) -> None:
    """The integration has a battery power only with a battery."""
    snapshot = _snapshot(SOLAR_API)
    dropped = {f"net-{key}" for key in NET} - {f"net-{key}" for key in keys}
    entities = [e for e in snapshot.entities if e["unique_id"] not in dropped and e["device_id"] != "bat"]

    [integration] = discover(replace(snapshot, entities=entities), library)

    assert [d.profile for d in integration.devices] == [profile]


@pytest.mark.parametrize(
    ("profile", "unique_ids", "expected"),
    [
        pytest.param(
            "kostal_plenticore/plenticore", {f"e1_devices:local:pv{n}_P": n * 100 for n in (1, 2, 3)}, {1: 100, 2: 200}, id="kostal-third-is-the-battery",
        ),
        pytest.param("goodwe/hybrid", {"goodwe-ppv-SN1": 300} | {f"goodwe-ppv{n}-SN1": n * 100 for n in (1, 2)}, {1: 100, 2: 200}, id="goodwe"),
        pytest.param(
            "solaredge_modbus_multi/without_battery", {"se_dc_power": 300, "se_dc_power_mmppt0": 100, "se_dc_power_mmppt1": 200}, {1: 100, 2: 200},
            id="solaredge-synergy",
        ),
        pytest.param("solaredge_modbus_multi/without_battery", {"se_dc_power": 300}, {1: 300}, id="solaredge-only-the-whole"),
        pytest.param("solax_modbus/growatt_pv", {f"g_pv_power_{n}": n * 100 for n in (1, 2, 3)}, {1: 100, 2: 200, 3: 300}, id="growatt-three"),
        pytest.param("solarman/deye_micro", {f"d_pv{n}_power_sensor": n * 100 for n in (1, 2, 3, 4)}, {1: 100, 2: 200, 3: 300, 4: 400}, id="deye-four"),
        pytest.param(
            "huawei_solar/pv_only", {f"h_pv_0{n}_{kind}": n * 10 for n in (1, 2, 3) for kind in ("voltage", "current")}, {1: 100, 2: 400, 3: 900}, id="huawei-three",
        ),
    ],
)
def test_strings_of_other_inverters(library: ProfileLibrary, profile: str, unique_ids: dict[str, int], expected: dict[int, float]) -> None:
    """Every PV input the integration has is a string."""
    snapshot = Snapshot(
        entries=[], devices=[{"id": "inv", "name": "Inverter", "config_entries": ["e"], "via_device_id": None}],
        entities=[
            {"entity_id": f"sensor.e{i}", "unique_id": uid, "device_id": "inv", "config_entry_id": "e", "disabled_by": None}
            for i, uid in enumerate(unique_ids)
        ],
        states={f"sensor.e{i}": {"state": str(v), "attributes": {"unit_of_measurement": "W"}} for i, v in enumerate(unique_ids.values())},
        energy_prefs=None,
    )
    found = pv_strings({r.role: r for r in preview(library.profiles[profile], snapshot, "inv")}, whole=True)
    assert {s["index"]: s["power_w"] for s in found} == expected
