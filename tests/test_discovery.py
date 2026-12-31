"""Tests for integration and device discovery."""

from dataclasses import replace
from typing import Any

import pytest
from sunflow.devices.discovery import Snapshot, as_sub_device, discover, energy_entity_ids
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.resolver import bind_roles
from sunflow.ha import HAError

SOFAR_KEYS = ["charger_use_mode", "passive_mode_battery_charge_discharge", "battery_capacity_total"]


def _entity(entity_id: str, unique_id: str, device_id: str, entry_id: str) -> dict[str, Any]:
    return {
        "entity_id": entity_id,
        "unique_id": unique_id,
        "device_id": device_id,
        "config_entry_id": entry_id,
        "disabled_by": None,
    }


@pytest.fixture
def snapshot() -> Snapshot:
    """Return a snapshot with Sofar (+ battery module), Huawei and an unrelated integration."""
    entries = [
        {"entry_id": "e_sofar", "domain": "solax_modbus", "title": "Sofar", "state": "loaded"},
        {"entry_id": "e_huawei", "domain": "huawei_solar", "title": "Huawei", "state": "loaded"},
        {"entry_id": "e_met", "domain": "met", "title": "Home", "state": "loaded"},
        {"entry_id": "e_meter", "domain": "shelly", "title": "Meter", "state": "loaded"},
    ]
    devices = [
        {"id": "d_inv", "config_entries": ["e_sofar"], "name": "Sofar Inverter", "manufacturer": "Sofar Solar", "model": "HYD10KTL-3P 2nd"},
        {"id": "d_bat", "config_entries": ["e_sofar"], "name": "Sofar Battery 1/1", "model": "BTS 5K", "via_device_id": "d_inv"},
        {"id": "d_hw", "config_entries": ["e_huawei"], "name": "Inverter", "model": "SUN2000-3KTL-L1"},
        {"id": "d_met", "config_entries": ["e_met"], "name": "Forecast"},
        {"id": "d_meter", "config_entries": ["e_meter"], "name": "Meter"},
    ]
    entities = [
        *(_entity(f"sensor.sofar_{k}", f"sofar_{k}", "d_inv", "e_sofar") for k in SOFAR_KEYS),
        _entity("sensor.sofar_battery_1_soc", "sofar_battery_1_soc", "d_bat", "e_sofar"),
        _entity("sensor.inverter_active_power", "hw_active_power", "d_hw", "e_huawei"),
        _entity("weather.home", "met_home", "d_met", "e_met"),
        _entity("sensor.meter_energy", "meter_energy", "d_meter", "e_meter"),
    ]
    states = {
        "sensor.sofar_battery_capacity_total": {"attributes": {"device_class": "battery"}},
    }
    energy_prefs = {
        "energy_sources": [{"type": "grid", "flow_from": [{"stat_energy_from": "sensor.meter_energy"}]}],
        "device_consumption": [],
    }
    names = {"solax_modbus": "SolaX Inverter Modbus", "huawei_solar": "Huawei Solar"}
    return Snapshot(entries=entries, devices=devices, entities=entities, states=states, energy_prefs=energy_prefs, integration_names=names)


def test_discover(snapshot: Snapshot, library: ProfileLibrary) -> None:
    """Supported and energy-dashboard integrations are listed with matched profiles."""
    result = {i.domain: i for i in discover(snapshot, library)}

    assert list(result) == ["huawei_solar", "solax_modbus", "shelly"]

    sofar = result["solax_modbus"]
    assert sofar.name == "SolaX Inverter Modbus"
    assert result["shelly"].name == "shelly"
    assert [d.name for d in sofar.devices] == ["Sofar Inverter"]
    inverter = sofar.devices[0]
    assert inverter.profile == "solax_modbus/sofar"
    assert "battery_window" in inverter.capabilities
    assert [c.name for c in inverter.components] == ["Sofar Battery 1/1"]
    assert inverter.components[0].profile is None

    assert result["huawei_solar"].devices[0].profile == "huawei_solar/pv_only"
    assert result["huawei_solar"].devices[0].capabilities == ["pv", "curtail"]
    assert inverter.components[0].capabilities == []

    shelly = result["shelly"]
    assert not shelly.supported
    assert shelly.in_energy_dashboard


def test_missing_required_key_prevents_match(snapshot: Snapshot, library: ProfileLibrary) -> None:
    """A device lacking a required control entity gets no profile."""
    snapshot.entities[:] = [e for e in snapshot.entities if "charger_use_mode" not in e["unique_id"]]

    sofar = next(i for i in discover(snapshot, library) if i.domain == "solax_modbus")

    assert sofar.devices[0].profile is None


def test_energy_entity_ids() -> None:
    """Entity ids are collected from nested energy preferences."""
    prefs = {"energy_sources": [{"type": "solar", "stat_energy_from": "sensor.pv", "config_entry_solar_forecast": ["abc"]}]}

    assert energy_entity_ids(prefs) == {"sensor.pv"}


@pytest.mark.parametrize(
    ("name", "strip", "expected"),
    [
        pytest.param("Inverter", [], "Huawei SUN2000-3KTL-L1", id="generic_name"),
        pytest.param("Sofar Inverter", [], "Sofar Inverter", id="descriptive_name"),
        pytest.param("evcc - Loadpoint Wallbox Carport [evcc]", ["evcc - ", "Loadpoint ", " [evcc]"], "Wallbox Carport", id="stripped"),
    ],
)
def test_display_name(name: str, strip: list[str], expected: str) -> None:
    """New devices get a readable name."""
    from sunflow.api.common import display_name
    from sunflow.devices.discovery import DiscoveredDevice

    device = DiscoveredDevice(
        device_id="d", name=name, manufacturer="Huawei", model="SUN2000-3KTL-L1", entity_count=1, profile="x/y"
    )

    assert display_name(device, {"name_strip": strip}) == expected


@pytest.mark.parametrize("model", ["Loadpoint Wallbox Carport [evcc]", "Ladepunkt Wallbox Carport [evcc]"])
def test_evcc_loadpoint_in_any_language(library: ProfileLibrary, model: str) -> None:
    """evcc names devices in the HA language; English and German loadpoints match."""
    from sunflow.devices.discovery import match_profile

    device = {"id": "lp", "model": model}
    entities = [
        {"entity_id": "sensor.evcc_wallbox_carport_charge_power", "unique_id": "evcc_intg.evcc_wallbox_carport_charge_power"},
        {"entity_id": "select.evcc_wallbox_carport_mode", "unique_id": "evcc_intg.evcc_wallbox_carport_mode"},
    ]

    assert match_profile(library, "evcc_intg", device, entities, False) == "evcc_intg/loadpoint"
    assert match_profile(library, "evcc_intg", {"id": "v", "model": "Fahrzeug Fiat 500e [evcc]"}, entities, False) is None


async def test_snapshot_cache_shares_fetches() -> None:
    """Concurrent and repeated requests reuse one fetch; registries live longer than states."""
    import asyncio
    from datetime import timedelta

    from sunflow.devices.discovery import SnapshotCache

    calls: dict[str, int] = {}

    class Client:
        async def command(self, msg_type: str, **data: object) -> list:
            calls[msg_type] = calls.get(msg_type, 0) + 1
            return []

        async def get_config_entries(self) -> list:
            return await self.command("config_entries/get")

        async def get_device_registry(self) -> list:
            return await self.command("device_registry")

        async def get_entity_registry(self) -> list:
            return await self.command("entity_registry")

        async def get_energy_prefs(self) -> None:
            return None

        async def get_states(self) -> list:
            await asyncio.sleep(0)
            return await self.command("get_states")

    cache = SnapshotCache(Client(), registry_ttl=timedelta(minutes=2), states_ttl=timedelta(0))

    await asyncio.gather(*(cache.get() for _ in range(5)))
    assert calls["device_registry"] == 1

    await cache.get()
    # States expired (ttl 0), registries are reused
    assert calls["device_registry"] == 1
    assert calls["get_states"] > 1

    await cache.get(fresh=True)
    assert calls["device_registry"] == 2


async def test_snapshot_cache_bridges_short_gaps() -> None:
    """A briefly unknown value keeps its last valid state; a long outage shows up."""
    from datetime import UTC, datetime, timedelta

    import sunflow.devices.discovery as discovery
    from sunflow.devices.discovery import SnapshotCache

    answers = [
        [{"entity_id": "sensor.soc", "state": "55"}],
        [{"entity_id": "sensor.soc", "state": "unknown"}],
        [{"entity_id": "sensor.soc", "state": "unknown"}],
    ]

    class Client:
        generation = 1

        async def command(self, msg_type: str, **data: object) -> list:
            return []

        async def get_config_entries(self) -> list:
            return []

        async def get_device_registry(self) -> list:
            return []

        async def get_entity_registry(self) -> list:
            return []

        async def get_energy_prefs(self) -> None:
            return None

        async def get_states(self) -> list:
            return answers.pop(0)

    cache = SnapshotCache(Client(), states_ttl=timedelta(0))
    assert (await cache.get()).states["sensor.soc"]["state"] == "55"
    assert (await cache.get()).states["sensor.soc"]["state"] == "55"

    cache._last_good["sensor.soc"] = (cache._last_good["sensor.soc"][0], datetime.now(UTC) - discovery.GAP_BRIDGE * 2)
    assert (await cache.get()).states["sensor.soc"]["state"] == "unknown"


def test_disabled_control_entities_still_match(library: ProfileLibrary) -> None:
    """Integrations disable their control entities by default: the profile matches and lists them for enabling."""
    entry = "e_marstek"
    prefix = "01M6PXNG5T04ZWSYBR9X06R8EA"
    entities = [
        _entity(f"sensor.venus_{key}", f"{prefix}_{key}", "d_venus", entry)
        for key in ("battery_soc", "battery_power", "battery_total_energy")
    ] + [
        {**_entity(f"{domain}.venus_{key}", f"{prefix}_{key}", "d_venus", entry), "disabled_by": "integration"}
        for domain, key in (
            ("switch", "rs485_control_mode"), ("select", "force_mode"), ("number", "set_charge_power"),
            ("number", "set_discharge_power"), ("sensor", "max_cell_voltage"),
        )
    ]
    snapshot = Snapshot(
        entries=[{"entry_id": entry, "domain": "marstek_modbus", "title": "Venus", "state": "loaded"}],
        devices=[{"id": "d_venus", "config_entries": [entry], "name": "Marstek Venus Modbus"}],
        entities=entities,
        states={},
        energy_prefs=None,
    )

    (integration,) = discover(snapshot, library)
    (device,) = integration.devices

    assert device.profile == "marstek_modbus/venus"
    assert device.entity_count == 3
    # Only what the profile needs, not every disabled entity
    assert device.disabled_entities == [
        "number.venus_set_charge_power", "number.venus_set_discharge_power", "select.venus_force_mode",
        "switch.venus_rs485_control_mode",
    ]


async def test_snapshot_cache_follows_state_changes() -> None:
    """States are fetched once per connection and then kept current by events; older events are ignored."""
    from datetime import timedelta

    from sunflow.devices.discovery import SnapshotCache

    fetches: list[int] = []
    callbacks: list = []

    class Client:
        generation = 1
        connected = True

        async def command(self, msg_type: str, **data: object) -> list:
            return []

        async def get_config_entries(self) -> list:
            return []

        async def get_device_registry(self) -> list:
            return []

        async def get_entity_registry(self) -> list:
            return []

        async def get_energy_prefs(self) -> None:
            return None

        async def subscribe(self, callback: object, **data: object) -> None:
            callbacks.append(callback)

        async def get_states(self) -> list:
            fetches.append(self.generation)
            return [{"entity_id": "sensor.pv", "state": "100", "last_updated": "2026-11-06T10:00:00+00:00"}]

    def change(state: str, updated: str) -> dict:
        return {"data": {"entity_id": "sensor.pv", "new_state": {"entity_id": "sensor.pv", "state": state, "last_updated": updated}}}

    client = Client()
    cache = SnapshotCache(client, states_ttl=timedelta(0), live=True)

    assert (await cache.get()).states["sensor.pv"]["state"] == "100"
    callbacks[-1](change("250", "2026-11-06T10:00:05+00:00"))
    callbacks[-1](change("90", "2026-11-06T09:59:00+00:00"))
    assert (await cache.get()).states["sensor.pv"]["state"] == "250"
    assert fetches == [1]

    # What a write is decided with: an entity just gone unavailable is, no gap bridged and nothing fetched again
    callbacks[-1](change("unavailable", "2026-11-06T10:00:10+00:00"))
    assert (await cache.current()).states["sensor.pv"]["state"] == "unavailable"
    assert (await cache.get()).states["sensor.pv"]["state"] == "250"
    assert fetches == [1]
    client.connected = False
    with pytest.raises(HAError):
        await cache.current()
    client.connected = True

    # After a reconnect the old subscription is gone: subscribe and fetch again
    client.generation = 2
    await cache.get()
    assert fetches == [1, 2]
    assert len(callbacks) == 2


GROWATT_KEYS = [
    "vpp_remote_control", "vpp_power", "vpp_time", "battery_soc", "output_power", "pv_power_total", "ipm_inverter_temperature",
    "today_s_power_generation",
]


@pytest.mark.parametrize(
    ("soc", "profile"),
    [
        pytest.param("55", "solax_modbus/growatt_hybrid", id="with battery"),
        pytest.param("unavailable", "solax_modbus/growatt_hybrid", id="battery not readable"),
        pytest.param("0", "solax_modbus/growatt_pv", id="SPH without battery"),
    ],
)
def test_battery_reading_zero_is_no_battery(library: ProfileLibrary, soc: str, profile: str) -> None:
    """A hybrid inverter without battery still has a battery level sensor, always at 0 %."""
    snapshot = Snapshot(
        entries=[{"entry_id": "e", "domain": "solax_modbus", "title": "SPH", "state": "loaded"}],
        devices=[{"id": "d", "config_entries": ["e"], "name": "Growatt SPH", "manufacturer": "Growatt", "model": "SPH"}],
        entities=[_entity(f"sensor.sph_{k}", f"sph_{k}", "d", "e") for k in GROWATT_KEYS],
        states={"sensor.sph_battery_soc": {"state": soc, "attributes": {"device_class": "battery"}}},
        energy_prefs=None,
    )

    (integration,) = discover(snapshot, library)

    assert integration.devices[0].profile == profile


SOLAREDGE_CONTROL = [
    "select.storage_control_mode", "select.storage_command_mode", "number.storage_charge_limit", "number.storage_discharge_limit",
]


@pytest.mark.parametrize(
    ("control", "profile"),
    [
        pytest.param(SOLAREDGE_CONTROL, "solaredge_modbus_multi/storedge", id="storage_control"),
        # The control entities only exist with "Storage Control" enabled in the integration
        pytest.param([], None, id="without_storage_control"),
    ],
)
def test_solaredge_multi_is_offered(library: ProfileLibrary, control: list[str], profile: str | None) -> None:
    """The HACS integration is listed; battery and meter are sub-devices of the inverter."""
    uid = "SE5K-RWS48BEN4_7E123456"
    devices = [
        {"id": "inv", "name": "SolarEdge I1", "config_entries": ["se"], "via_device_id": None},
        {"id": "bat", "name": "SolarEdge I1 B1", "config_entries": ["se"], "via_device_id": "inv"},
        {"id": "met", "name": "SolarEdge I1 M1", "config_entries": ["se"], "via_device_id": "inv"},
    ]
    keys = {
        "inv": ["sensor.dc_power", "sensor.ac_power", *control],
        "bat": ["sensor.B1_battery_soe", "sensor.B1_dc_power"],
        "met": ["sensor.M1_ac_power"],
    }
    entities = [
        {"entity_id": f"{key.split('.')[0]}.{device}_{i}", "unique_id": f"{uid}_{key.split('.')[1]}",
         "device_id": device, "config_entry_id": "se"}
        for device, device_keys in keys.items()
        for i, key in enumerate(device_keys)
    ]
    snapshot = Snapshot(
        entries=[{"entry_id": "se", "domain": "solaredge_modbus_multi", "title": "SolarEdge", "state": "loaded"}],
        devices=devices, entities=entities, states={}, energy_prefs=None,
    )

    [integration] = discover(snapshot, library)

    assert integration.supported
    assert [(d.name, d.profile) for d in integration.devices] == [("SolarEdge I1", profile)]
    assert sorted(c.name for c in integration.devices[0].components) == ["SolarEdge I1 B1", "SolarEdge I1 M1"]


HUAWEI_INVERTER = ["input_power", "active_power", "device_status", "daily_yield_energy", "pv_01_voltage", "pv_01_current"]
HUAWEI_BATTERY = ["storage_state_of_capacity", "storage_maximum_discharging_power", "storage_charge_discharge_power"]


def _huawei(devices: dict[str, tuple[str | None, str, list[str]]]) -> Snapshot:
    """huawei_solar's layout: unique_id is the inverter's serial and the key, also on its sub-devices."""
    return Snapshot(
        entries=[{"entry_id": "hw", "domain": "huawei_solar", "title": "Huawei", "state": "loaded"}],
        devices=[
            {"id": d, "name": d, "manufacturer": "Huawei", "model": d, "config_entries": ["hw"], "via_device_id": parent}
            for d, (parent, _, _) in devices.items()
        ],
        entities=[_entity(f"sensor.{d}_{k}", f"{serial}_{k}", d, "hw") for d, (_, serial, keys) in devices.items() for k in keys],
        states={"sensor.Batteries_storage_state_of_capacity": {"state": "64", "attributes": {"device_class": "battery"}}},
        energy_prefs=None,
    )


@pytest.mark.parametrize(
    ("devices", "expected"),
    [
        pytest.param(
            {"Inverter": (None, "HV1", HUAWEI_INVERTER), "Batteries": ("Inverter", "HV1", HUAWEI_BATTERY),
             "Power meter": ("Inverter", "HV1", ["power_meter_active_power", "grid_exported_energy"])},
            [("Inverter", "huawei_solar/sun2000_luna2000", ["Batteries", "Power meter"])],
            id="battery-on-sub-device",
        ),
        pytest.param(
            {"Inverter": (None, "HV1", HUAWEI_INVERTER), "Batteries": ("Inverter", "HV1", HUAWEI_BATTERY),
             "Inverter 2": ("Inverter", "HV2", HUAWEI_INVERTER)},
            [("Inverter", "huawei_solar/sun2000_luna2000", ["Batteries"]), ("Inverter 2", "huawei_solar/pv_only", [])],
            id="cascade-second-inverter-own-device-without-battery",
        ),
        pytest.param(
            {"Inverter": (None, "HV1", HUAWEI_INVERTER), "Inverter 2": ("Inverter", "HV2", HUAWEI_INVERTER)},
            [("Inverter", "huawei_solar/pv_only", []), ("Inverter 2", "huawei_solar/pv_only", [])],
            id="cascade-without-battery",
        ),
    ],
)
def test_huawei_sub_devices(library: ProfileLibrary, devices: dict[str, tuple[str | None, str, list[str]]], expected: list[tuple[str, str, list[str]]]) -> None:
    """Parts (battery, meter) count for their inverter; a second inverter below the first is a device of its own."""
    [integration] = discover(_huawei(devices), library)

    assert [(d.name, d.profile, sorted(c.name for c in d.components)) for d in integration.devices] == expected


def test_fronius_inverters_stay_parts_of_solarnet(library: ProfileLibrary) -> None:
    """Fronius: the profile is on SolarNet; inverters and storage below it are parts, not devices of their own."""
    keys = {
        "solarnet": (None, "123.4567", ["power_flow-power_battery", "power_flow-power_grid", "power_flow-power_photovoltaics", "power_flow-power_load"]),
        "inverter": ("solarnet", "28136344", ["energy_total", "power_ac", "voltage_dc", "current_dc", "frequency_ac"]),
        "storage": ("solarnet", "BYD1", ["state_of_charge", "capacity_designed", "voltage_dc", "current_dc"]),
    }
    snapshot = Snapshot(
        entries=[{"entry_id": "fr", "domain": "fronius", "title": "Fronius", "state": "loaded"}],
        devices=[{"id": d, "name": d, "config_entries": ["fr"], "via_device_id": parent} for d, (parent, _, _) in keys.items()],
        entities=[_entity(f"sensor.{d}_{i}", f"{serial}-{k}", d, "fr") for d, (_, serial, ks) in keys.items() for i, k in enumerate(ks)],
        states={}, energy_prefs=None,
    )

    [integration] = discover(snapshot, library)

    assert [(d.name, d.profile, sorted(c.name for c in d.components)) for d in integration.devices] == [
        ("solarnet", "fronius/gen24", ["inverter", "storage"]),
    ]


def test_child_device_counts_for_its_parent(library: ProfileLibrary) -> None:
    """A child device (ChildDeviceInfo) is listed with one config entry and its parent, not via_device_id."""
    snapshot = _huawei({"Inverter": (None, "HV1", HUAWEI_INVERTER), "Batteries": ("Inverter", "HV1", HUAWEI_BATTERY)})
    parents = {d["id"]: d for d in snapshot.devices}
    registry = [
        parents["Inverter"],
        {"id": "Batteries", "name": "Batteries", "config_entry_id": "hw", "parent_device_id": "Inverter", "identifiers": []},
    ]
    snapshot = replace(snapshot, devices=[as_sub_device(d, parents) for d in registry])

    [integration] = discover(snapshot, library)

    assert [(d.name, d.profile, [c.name for c in d.components]) for d in integration.devices] == [
        ("Inverter", "huawei_solar/sun2000_luna2000", ["Batteries"]),
    ]


@pytest.mark.parametrize(
    "connectors",
    [
        pytest.param({"charger": ["ocpp.charger.status_connector.sensor"]}, id="one-connector-on-the-charger"),
        # With several connectors their values are on connector devices below the charger
        pytest.param(
            {"conn1": ["ocpp.charger.conn1.status_connector.sensor"], "conn2": ["ocpp.charger.conn2.status_connector.sensor"]},
            id="connectors-as-sub-devices",
        ),
    ],
)
def test_ocpp_charger_with_its_connectors(library: ProfileLibrary, connectors: dict[str, list[str]]) -> None:
    """OCPP: the Central System has no entities; the charger is found with values on its connectors."""
    entities = {"charger": ["number.ocpp.charger.maximum_current", "ocpp.charger.status.sensor"]}
    for device, ids in connectors.items():
        entities.setdefault(device, []).extend(ids)
    snapshot = Snapshot(
        entries=[{"entry_id": "oc", "domain": "ocpp", "title": "OCPP", "state": "loaded"}],
        devices=[
            {"id": "central", "name": "central", "config_entries": ["oc"], "via_device_id": None},
            {"id": "charger", "name": "charger", "config_entries": ["oc"], "via_device_id": "central"},
            {"id": "conn1", "name": "conn1", "config_entries": ["oc"], "via_device_id": "charger"},
            {"id": "conn2", "name": "conn2", "config_entries": ["oc"], "via_device_id": "charger"},
        ],
        entities=[_entity(f"{u.split('.')[0] if u.startswith('number') else 'sensor'}.{d}_{i}", u, d, "oc")
                  for d, ids in entities.items() for i, u in enumerate(ids)],
        states={}, energy_prefs=None,
    )

    [integration] = discover(snapshot, library)

    assert [(d.name, d.profile) for d in integration.devices] == [("charger", "ocpp/chargepoint")]


STORAGE_OF_EVERY_INVERTER = [
    "storage_control_mode", "storage_command_mode", "storage_charge_limit", "storage_discharge_limit",
]
CORE_INVERTER = ["dc_power", "ac_power", "ac_energy"]


@pytest.mark.parametrize(
    ("domain", "keys", "parts", "profile", "closest"),
    [
        # "Storage Control" makes its entities for every inverter of the hub
        pytest.param("solaredge_modbus_multi", ["dc_power", "ac_power", "ac_energy_kwh", *STORAGE_OF_EVERY_INVERTER], [],
                     "solaredge_modbus_multi/without_battery", None, id="multi-pv-only-with-storage-control"),
        pytest.param("solaredge_modbus_multi", ["dc_power", "ac_power", "ac_energy_kwh", *STORAGE_OF_EVERY_INVERTER],
                     ["B1_battery_soe", "B1_dc_power"], "solaredge_modbus_multi/storedge", None, id="multi-hybrid"),
        pytest.param("solaredge_modbus", CORE_INVERTER, ["meter_606A_ac_power"], "solaredge_modbus/without_battery", None, id="core-pv-only"),
        # The explanation names the own integration's profile, not the one of the other with the same domain
        pytest.param("solaredge_modbus", CORE_INVERTER, ["battery_9_dc_power", "battery_9_state_of_energy"], None,
                     "solaredge_modbus/storedge", id="core-hybrid-without-controls"),
        pytest.param("solaredge_modbus", [*CORE_INVERTER, "storage_state_of_charge"], [], None,
                     "solaredge_modbus/storedge", id="core-battery-in-storage-block"),
        pytest.param("solaredge_modbus", ["dcpower", "acpower", "acenergy", "battery1_power", "battery1_state_of_charge"], [], None,
                     "solaredge_modbus/binsentsu_storedge", id="binsentsu-hybrid-without-controls"),
    ],
)
def test_solaredge_inverters_find_their_profile(
    library: ProfileLibrary, domain: str, keys: list[str], parts: list[str], profile: str | None, closest: str | None
) -> None:
    snapshot = Snapshot(
        entries=[{"entry_id": "se", "domain": domain, "title": "SolarEdge", "state": "loaded"}],
        devices=[
            {"id": "inv", "name": "SE9K", "config_entries": ["se"], "via_device_id": None},
            {"id": "part", "name": "Part", "config_entries": ["se"], "via_device_id": "inv"},
        ],
        entities=[
            {"entity_id": f"sensor.{device}_{key}", "unique_id": f"7E123456_{key}", "device_id": device, "config_entry_id": "se"}
            for device, own in (("inv", keys), ("part", parts)) for key in own
        ],
        states={}, energy_prefs=None,
    )

    (integration,) = discover(snapshot, library)
    device = integration.devices[0]

    assert device.profile == profile
    assert (device.mismatch or {}).get("profile") == closest


def test_numbered_meter_binds_the_first_number(library: ProfileLibrary) -> None:
    """Whichever meter Home Assistant registered first."""
    entities = [{"entity_id": f"sensor.{key}", "unique_id": f"solaredge_{key}", "device_id": "d"} for key in ("m2_acpower", "m1_acpower")]

    assert bind_roles(library.profiles["solaredge_modbus/binsentsu_without_battery"], entities)["grid_power"] == "sensor.m1_acpower"


def test_huawei_taken_over_without_battery_is_told_when_one_was_added(library: ProfileLibrary) -> None:
    """The state of charge sits on the sub-device of the battery, not on the inverter."""
    from sunflow.devices.profile_change import profile_change

    snapshot = _huawei({"Inverter": (None, "HV1", HUAWEI_INVERTER), "Batteries": ("Inverter", "HV1", HUAWEI_BATTERY)})

    change = profile_change(library, snapshot, "Inverter", "huawei_solar/pv_only", "huawei_solar/sun2000_luna2000")

    assert change is not None
    assert change["battery"] == "added"
