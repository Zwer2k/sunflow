"""Shipped inverter profiles against dummy devices with the entity keys of their integrations."""

from datetime import timedelta
from pathlib import Path
from typing import Any

from dummy_inverter import DummyInverter
import pytest
from sunflow.config.models import Connection, DeviceConfig, SunflowConfig
from sunflow.control.controller import device_variables, percent_variables
from sunflow.devices.discovery import Snapshot, match_profile
from sunflow.devices.executor import EepromGuard, execute, plan_battery, plan_pv_limit
from sunflow.devices.profiles import ProfileLibrary, battery_actions, controls_battery
from sunflow.devices.resolver import bind_roles, preview
from sunflow.devices.site import derive_parameter
from sunflow.direct.hub import DirectHub, direct_device_id, parse_duration

# Entity keys per domain as the integrations create them (unique_id = "<prefix>_<key>")
DUMMIES: dict[str, dict[str, Any]] = {
    "solax_modbus/solax_gen4_5": {
        "integration": "solax_modbus",
        "prefix": "solax",
        "keys": {
            "sensor": [
                "battery_capacity", "battery_power_charge", "pv_power_total", "pv_power_1", "pv_power_2",
                "measured_power", "house_load", "grid_import_total", "grid_export_total",
                "battery_input_energy_total", "battery_output_energy_total",
            ],
            "select": ["remotecontrol_power_control", "remotecontrol_set_type"],
            "number": ["remotecontrol_active_power", "remotecontrol_autorepeat_duration", "remotecontrol_duration"],
            "button": ["remotecontrol_trigger"],
        },
    },
    "huawei_solar/sun2000_luna2000": {
        "integration": "huawei_solar",
        "prefix": "HV2150012345",
        "keys": {
            "sensor": [
                "storage_state_of_capacity", "storage_charge_discharge_power", "input_power", "active_power",
                "power_meter_active_power", "accumulated_yield_energy", "grid_accumulated_energy",
                "grid_exported_energy", "storage_total_charge", "storage_total_discharge", "storage_rated_capacity",
                "storage_maximum_charge_power", "storage_maximum_discharge_power", "P_max",
            ],
            "number": [
                "storage_maximum_charging_power", "storage_maximum_discharging_power",
                "active_power_fixed_value_derating",
            ],
        },
    },
    "huawei_solar/pv_only": {
        "integration": "huawei_solar",
        "prefix": "HV2150099999",
        "has_battery": False,
        "keys": {
            "sensor": ["active_power", "input_power", "daily_yield_energy", "device_status", "P_max"],
            "number": ["active_power_fixed_value_derating"],
        },
    },
    "solax_modbus/growatt_hybrid": {
        "integration": "solax_modbus",
        "prefix": "growatt",
        "keys": {
            "sensor": [
                "battery_soc", "battery_combined_power", "pv_power_total", "pv_power_1", "pv_power_2", "ac_power_to_user_total",
                "ac_power_to_grid_total", "total_house_load", "total_solar_energy", "total_load", "total_grid_import",
                "total_grid_export", "total_battery_input_energy", "total_battery_output_energy",
            ],
            "select": ["vpp_status", "vpp_remote_control", "vpp_allow_ac_charging"],
            "number": ["vpp_power", "vpp_time"],
        },
    },
    "solax_modbus/growatt_pv": {
        "integration": "solax_modbus",
        "prefix": "growatt",
        "has_battery": False,
        "keys": {
            # An SPH without battery: its VPP entities and a battery_soc sensor exist as well
            "sensor": [
                "output_power", "pv_power_total", "ipm_inverter_temperature", "today_s_power_generation", "pv_power_1",
                "total_power_generation", "total_solar_energy", "battery_soc",
            ],
            "select": ["vpp_status", "vpp_remote_control"],
            "number": ["vpp_power", "vpp_time"],
        },
    },
    "solarman/deye_micro": {
        "integration": "solarman",
        "prefix": "2345678901",
        "has_battery": False,
        "keys": {
            "sensor": [
                "power_sensor", "pv_power_sensor", "pv1_power_sensor", "pv2_power_sensor", "today_production_sensor",
                "total_production_sensor",
            ],
        },
    },
    "e3dc_rscp/home_power_station": {
        "integration": "e3dc_rscp",
        "prefix": "S10-123456789012",
        "keys": {
            "sensor": [
                "db-day-soc", "db-day-solar-production", "db-day-battery-charge", "db-day-battery-discharge",
                "db-day-grid-consumption", "db-day-grid-production", "db-month-solar-production", "soc",
                "solar-production", "additional-production", "battery-charge", "battery-discharge", "grid-consumption",
                "grid-production", "house-consumption", "system-battery-installed-capacity",
            ],
            "switch": ["pset-weatherregulationenabled"],
        },
    },
    "e3dc/home_power_station": {
        "integration": "e3dc",
        "prefix": "S10-123456789012",
        "keys": {
            "sensor": [
                "battery_soc", "battery_power", "pv_power", "grid_power", "house_power", "additional_power",
                "grid_power_l1", "power_meter_2_power", "wallbox_power", "full_charge_energy",
            ],
        },
    },
    "solaredge_modbus/storedge": {
        "integration": "solaredge_modbus",
        "prefix": "7E123456",
        "keys": {
            "sensor": [
                "dc_power", "ac_power", "ac_energy", "battery_4A1B2C_dc_power", "battery_4A1B2C_state_of_energy",
                "battery_4A1B2C_energy_max", "battery_4A1B2C_max_charge_power", "battery_4A1B2C_max_discharge_power",
                "battery_4A1B2C_energy_imported", "battery_4A1B2C_energy_exported",
                "meter_slot_1_ac_power", "meter_slot_1_energy_imported", "meter_slot_1_energy_exported",
            ],
            "select": ["storage_control_mode", "storage_command_mode", "storage_default_mode"],
            "number": ["charge_limit", "discharge_limit", "backup_reserve"],
        },
    },
    "solaredge_modbus/without_battery": {
        "integration": "solaredge_modbus",
        "prefix": "7E123456",
        "has_battery": False,
        "keys": {
            "sensor": [
                "dc_power", "ac_power", "ac_energy", "temperature", "status",
                "meter_slot_1_ac_power", "meter_slot_1_energy_imported", "meter_slot_1_energy_exported",
            ],
            "number": ["active_power_limit", "site_limit"],
        },
    },
    "solaredge_modbus/binsentsu_storedge": {
        "integration": "solaredge_modbus",
        "prefix": "solaredge",
        "keys": {
            "sensor": [
                "dcpower", "acpower", "acenergy", "battery1_power", "battery1_state_of_charge", "battery1_state_of_health",
                "battery1_size_max", "battery1_size_available", "battery1_energy_charged", "battery1_energy_discharged",
                "m1_acpower", "m1_acpowera", "m1_imported", "m1_importeda", "m1_exported", "m1_exporteda",
            ],
            "select": [
                "export_control_mode", "storage_contol_mode", "storage_ac_charge_policy", "storage_default_mode",
                "storage_remote_command_mode",
            ],
            "number": [
                "storage_ac_charge_limit", "storage_backup_reserved", "storage_remote_command_timeout",
                "storage_remote_charge_limit", "storage_remote_discharge_limit",
            ],
        },
    },
    "solaredge_modbus/binsentsu_without_battery": {
        "integration": "solaredge_modbus",
        "prefix": "solaredge",
        "has_battery": False,
        "keys": {
            "sensor": ["dcpower", "acpower", "acenergy", "status", "m1_acpower", "m1_acpowera", "m1_imported", "m1_exported"],
            "select": ["export_control_mode"],
            "number": ["export_control_site_limit"],
        },
    },
    "solaredge_modbus_multi/without_battery": {
        "integration": "solaredge_modbus_multi",
        "prefix": "SE9K-RW00BNN4_7E123456",
        "has_battery": False,
        "keys": {
            "sensor": ["dc_power", "ac_power", "ac_power_a", "ac_energy_kwh", "M1_ac_power", "M1_imported_kwh", "M1_exported_kwh"],
        },
    },
    "solaredge_modbus_multi/storedge": {
        "integration": "solaredge_modbus_multi",
        # A serial starting with B: "<serial>_dc_power" must not pass as the battery's
        "prefix": "SE5K-RWS48BEN4_B7E12345",
        "keys": {
            "sensor": [
                "dc_power", "ac_power", "ac_energy_kwh", "B1_dc_power", "B1_battery_soe", "B1_max_energy",
                "B1_max_charge_power", "B1_max_discharge_power", "B1_energy_import", "B1_energy_export",
                "M1_ac_power", "M1_imported_kwh", "M1_exported_kwh", "dc_power_mmppt1",
            ],
            "select": ["storage_control_mode", "storage_command_mode", "storage_default_mode", "ac_charge_policy"],
            "number": [
                "storage_charge_limit", "storage_discharge_limit", "storage_command_timeout", "storage_backup_reserve",
            ],
        },
    },
    "goodwe/hybrid": {
        "integration": "goodwe",
        "unique_ids": {
            "sensor": [
                f"goodwe-{key}-9010KETU000W0000"
                for key in (
                    "battery_soc", "pbattery1", "ppv", "active_power", "house_consumption", "e_total",
                    "meter_e_total_imp", "meter_e_total_exp", "e_bat_charge_total", "e_bat_discharge_total",
                )
            ],
            "select": ["goodwe-operation_mode-9010KETU000W0000"],
        },
    },
    "kostal_plenticore/plenticore": {
        "integration": "kostal_plenticore",
        "unique_ids": {
            "sensor": [
                f"entry1_{key}"
                for key in (
                    "devices:local:battery_SoC", "devices:local:battery_P", "devices:local_Dc_P", "devices:local:pv1_P",
                    "devices:local:pv2_P", "devices:local:ac_P", "devices:local_Grid_P", "devices:local_Home_P",
                )
            ],
            "number": ["entry1_devices:local_Battery:MinSoc", "entry1_devices:local_Inverter:ActivePowerLimitation"],
        },
    },
    "fronius/without_battery": {
        "integration": "fronius",
        "has_battery": False,
        "unique_ids": {
            "sensor": ["net1-power_flow-power_photovoltaics", "net1-power_flow-power_grid", "INV1-energy_total"],
            "number": ["INV1-modbus-ac_power_limit"],
            "switch": ["INV1-modbus-ac_power_limit_enabled"],
        },
    },
    "fronius/gen24": {
        "integration": "fronius",
        "unique_ids": {
            "sensor": [
                "net1-power_flow-power_battery", "net1-power_flow-power_photovoltaics", "net1-power_flow-power_grid",
                "net1-power_flow-power_load_consumed", "BAT123-state_of_charge", "INV1-energy_total",
                "MTR1-energy_real_ac_plus", "MTR1-energy_real_ac_minus",
            ],
            "number": [
                f"INV1-modbus-{key}"
                for key in ("battery_charge_power_limit", "battery_discharge_power_limit", "ac_power_limit")
            ],
            "switch": [
                f"INV1-modbus-{key}"
                for key in (
                    "battery_charge_power_limit_enabled", "battery_discharge_power_limit_enabled",
                    "ac_power_limit_enabled",
                )
            ],
        },
    },
}


def dummy_entities(profile_id: str) -> list[dict[str, Any]]:
    """Registry entries of the dummy device."""
    dummy = DUMMIES[profile_id]
    if "unique_ids" in dummy:
        return [
            {"entity_id": f"{domain}.e{i}", "unique_id": unique_id, "device_id": "dev"}
            for domain, unique_ids in dummy["unique_ids"].items()
            for i, unique_id in enumerate(unique_ids)
        ]
    return [
        {"entity_id": f"{domain}.{dummy['prefix']}_{key}", "unique_id": f"{dummy['prefix']}_{key}", "device_id": "dev"}
        for domain, keys in dummy["keys"].items()
        for key in keys
    ]


@pytest.mark.parametrize("profile_id", list(DUMMIES))
def test_dummy_matches_its_profile(library: ProfileLibrary, profile_id: str) -> None:
    """The dummy is recognized as this profile, and every required role binds."""
    entities = dummy_entities(profile_id)
    device = {"id": "dev", "manufacturer": None, "model": None}
    has_battery = DUMMIES[profile_id].get("has_battery", True)
    assert match_profile(library, DUMMIES[profile_id]["integration"], device, entities, has_battery) == profile_id
    profile = library.profiles[profile_id]
    bound = bind_roles(profile, entities)
    missing = [role for role, spec in profile["roles"].items() if not spec.get("optional") and bound[role] is None]
    assert missing == []


@pytest.mark.parametrize("profile_id", list(DUMMIES))
def test_every_action_resolves(library: ProfileLibrary, profile_id: str) -> None:
    """Every battery action and the PV limit plan calls on existing entities."""
    profile = library.profiles[profile_id]
    entities = dummy_entities(profile_id)
    existing = {e["entity_id"] for e in entities}
    variables = {
        "P": 2000, "limit_w": 1500, "max_charge": 5000, "max_discharge": 5000, "max_ac_power": 10000,
        "device_id_batteries": "b", "P_pct": 40, "limit_pct": 15, "role_battery_soc": 55, "min_soc": 10,
    }
    actions = [*battery_actions(profile), "release"] if controls_battery(profile) else []
    for action in actions:
        for call in plan_battery(profile, action, {"capacity_wh": 10000}, variables, entities):
            assert call.entity_id is None or call.entity_id in existing, (action, call)
    if "pv_limit" in profile:
        for action in ("set", "release"):
            for call in plan_pv_limit(profile, action, {}, variables, entities):
                assert call.entity_id in existing, (action, call)


def test_solax_actions(library: ProfileLibrary) -> None:
    """SolaX remote control mode 1: charge and discharge by battery power, hold as no discharge."""
    profile = library.profiles["solax_modbus/solax_gen4_5"]
    entities = dummy_entities("solax_modbus/solax_gen4_5")

    def calls(action: str) -> list[tuple[str, Any]]:
        return [(c.entity_id, c.data) for c in plan_battery(profile, action, {}, {"P": 2500}, entities)]

    assert battery_actions(profile) == {"auto", "hold", "force_charge", "force_discharge"}
    assert calls("force_discharge") == [
        ("select.solax_remotecontrol_power_control", {"option": "Enabled Battery Control"}),
        ("number.solax_remotecontrol_active_power", {"value": -2500}),
        ("number.solax_remotecontrol_autorepeat_duration", {"value": 1800}),
        ("button.solax_remotecontrol_trigger", {}),
    ]
    assert calls("hold")[0][1] == {"option": "Enabled No Discharge"}
    assert calls("release") == [
        ("select.solax_remotecontrol_power_control", {"option": "Disabled"}),
        ("button.solax_remotecontrol_trigger", {}),
    ]


def test_sofar_is_not_taken_for_solax(library: ProfileLibrary) -> None:
    """Both run in solax_modbus; the Sofar keeps its passive mode profile."""
    entities = [
        {"entity_id": f"sensor.sofar_{key}", "unique_id": f"sofar_{key}", "device_id": "dev"}
        for key in ("charger_use_mode", "passive_mode_battery_charge_discharge", "battery_power_charge")
    ]
    assert match_profile(library, "solax_modbus", {"id": "dev"}, entities, True) == "solax_modbus/sofar"


def test_huawei_battery_actions_name_the_battery_device(library: ProfileLibrary) -> None:
    """Forced charging is an action of the battery sub-device; holding caps the discharge."""
    profile = library.profiles["huawei_solar/sun2000_luna2000"]
    entities = dummy_entities("huawei_solar/sun2000_luna2000")
    variables = {"P": 3000, "max_discharge": 5000, "device_id_batteries": "bat-device"}
    charge = plan_battery(profile, "force_charge", {}, variables, entities)
    assert [(c.domain, c.service, c.data) for c in charge] == [
        ("number", "set_value", {"value": 5000}),
        ("huawei_solar", "forcible_charge", {"device_id": "bat-device", "duration": 30, "power": 3000}),
    ]
    hold = plan_battery(profile, "hold", {}, variables, entities)
    assert [c.data for c in hold] == [{"device_id": "bat-device"}, {"value": 0}]
    assert hold[1].storage == "eeprom"
    assert battery_actions(profile) == {"auto", "hold", "force_charge", "force_discharge"}


def victron_registers() -> tuple[dict[int, int], dict[int, int]]:
    """GX at 62 % SoC, discharging 1.2 kW, 3 x 400 W import, 2 kW DC PV and 500 W AC PV."""
    inputs = {842: 0x10000 - 1200, 843: 62, 820: 400, 821: 400, 822: 400, 850: 2000, 808: 500}
    inputs |= {a: 0 for a in (809, 810, 811, 812, 813)}
    return {2901: 100}, inputs


async def test_victron_over_modbus(library: ProfileLibrary, tmp_path: Path) -> None:
    """Values read by unit 100 sum up per role; holding writes the current SoC as minimum."""
    profile = library.profiles["modbus/victron_gx"]
    holding, inputs = victron_registers()
    async with DummyInverter(holding, inputs) as dummy:
        device = DeviceConfig(
            id="victron1", ha_device_id=direct_device_id("victron1"), profile="modbus/victron_gx", profile_version=1,
            name="Victron", connection=Connection(host="127.0.0.1", port=dummy.port),
        )
        hub = DirectHub()
        await hub.sync(SunflowConfig(devices=[device]), library)
        await hub.poll()
        snapshot = hub.contribute(Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None))
        values = {r.role: r.value for r in preview(profile, snapshot, device.ha_device_id, {})}
        assert values == {"battery_soc": 62, "battery_power": -1200, "pv_power": 2500, "grid_power": 1200}

        variables = device_variables(profile, device, snapshot)
        direct = hub.by_ha_device(device.ha_device_id)
        for action in ("hold", "force_charge", "auto"):
            calls = plan_battery(profile, action, {}, variables, [])
            await execute(None, calls, {}, EepromGuard(tmp_path, 30), dry_run=False, direct=direct)
        await hub.stop()
    assert dummy.writes == [(2901, [620]), (2901, [1000]), (2901, [100])]


def test_solaredge_reads_attached_battery_and_meter(library: ProfileLibrary) -> None:
    """Wildcard keys find the battery and meter by serial; PV adds the battery's charge to the DC power."""
    profile = library.profiles["solaredge_modbus/storedge"]
    entities = dummy_entities("solaredge_modbus/storedge")
    bound = bind_roles(profile, entities)
    assert bound["battery_power"] == "sensor.7E123456_battery_4A1B2C_dc_power"
    assert bound["grid_power"] == "sensor.7E123456_meter_slot_1_ac_power"
    assert bound["ac_power"] == "sensor.7E123456_ac_power"
    states = {
        "sensor.7E123456_dc_power": {"state": "2600", "attributes": {"unit_of_measurement": "W"}},
        "sensor.7E123456_battery_4A1B2C_dc_power": {"state": "1400", "attributes": {"unit_of_measurement": "W"}},
        "sensor.7E123456_battery_4A1B2C_energy_max": {"state": "9.7", "attributes": {"unit_of_measurement": "kWh"}},
    }
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states=states, energy_prefs=None)
    values = {r.role: r.value for r in preview(profile, snapshot, "dev", {})}
    assert values["pv_power"] == 4000
    assert derive_parameter(profile["parameters"]["capacity_wh"], snapshot, "dev") == 9700
    hold = plan_battery(profile, "hold", {}, {"max_charge": 5000}, entities)
    default, command, *limits = hold
    assert default.entity_id == "select.7E123456_storage_default_mode"
    assert default.data == command.data == {"option": "maximize_self_consumption"}
    assert [c.data for c in limits] == [{"value": 5000}, {"value": 0}]


@pytest.mark.parametrize(
    ("profile_id", "keys"),
    [
        pytest.param("solaredge_modbus/without_battery", ("dc_power", "ac_power", "ac_energy", "meter_slot_1_ac_power"), id="core"),
        pytest.param("solaredge_modbus/binsentsu_without_battery", ("dcpower", "acpower", "acenergy", "m1_acpower"), id="binsentsu"),
        pytest.param("solaredge_modbus_multi/without_battery", ("dc_power", "ac_power", "ac_energy_kwh", "M1_ac_power"), id="multi"),
    ],
)
def test_solaredge_without_battery_reads_pv_and_grid(library: ProfileLibrary, profile_id: str, keys: tuple[str, ...]) -> None:
    """The inverter's own values bind, not the meter's; the meter's export counts negative."""
    entities = dummy_entities(profile_id)
    states = {
        f"sensor.{DUMMIES[profile_id]['prefix']}_{key}": {"state": value, "attributes": {"unit_of_measurement": unit}}
        for key, (value, unit) in zip(keys, (("3050", "W"), ("3000", "W"), ("41250.5", "kWh"), ("2200", "W")), strict=True)
    }
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states=states, energy_prefs=None)

    values = {r.role: r.value for r in preview(library.profiles[profile_id], snapshot, "dev", {})}

    assert (values["pv_power"], values["ac_power"], values["grid_power"]) == (3050, 3000, -2200)
    assert values["pv_energy"] == 41250500


@pytest.mark.parametrize(
    ("dummy", "has_battery", "without", "expected"),
    [
        pytest.param("solaredge_modbus/storedge", True, (), "solaredge_modbus/storedge", id="core-hybrid"),
        # An empty battery (0 %) counts as none: its controls still tell a hybrid
        pytest.param("solaredge_modbus/storedge", False, (), "solaredge_modbus/storedge", id="core-hybrid-empty"),
        # Without its controls it is no plant without a battery either: the DC power alone is not the PV
        pytest.param("solaredge_modbus/storedge", False, ("select.", "number."), None, id="core-hybrid-empty-no-controls"),
        pytest.param("solaredge_modbus/binsentsu_storedge", False, (), "solaredge_modbus/binsentsu_storedge", id="binsentsu-hybrid-empty"),
        pytest.param("solaredge_modbus/binsentsu_storedge", False, ("select.", "number."), None, id="binsentsu-hybrid-empty-no-controls"),
        pytest.param("solaredge_modbus_multi/storedge", False, ("select.", "number."), None, id="multi-hybrid-empty-no-controls"),
        pytest.param("solaredge_modbus_multi/without_battery", True, (), None, id="multi-battery-seen"),
    ],
)
def test_solaredge_hybrid_is_not_taken_for_pv_only(
    library: ProfileLibrary, dummy: str, has_battery: bool, without: tuple[str, ...], expected: str | None
) -> None:
    entities = [e for e in dummy_entities(dummy) if not e["entity_id"].startswith(without)]
    assert match_profile(library, DUMMIES[dummy]["integration"], {"id": "dev"}, entities, has_battery) == expected


def test_solaredge_binsentsu_reads_and_controls_the_battery(library: ProfileLibrary) -> None:
    """PV adds the battery's charge to the DC power; the options are the integration's own."""
    profile = library.profiles["solaredge_modbus/binsentsu_storedge"]
    entities = dummy_entities("solaredge_modbus/binsentsu_storedge")
    states = {
        f"sensor.solaredge_{key}": {"state": value, "attributes": {"unit_of_measurement": unit}}
        for key, value, unit in (
            ("dcpower", "2600", "W"), ("battery1_power", "1400", "W"), ("battery1_state_of_charge", "55", "%"),
            ("acpower", "2500", "W"), ("m1_acpower", "-300", "W"), ("battery1_size_max", "9700", "Wh"),
        )
    }
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states=states, energy_prefs=None)

    values = {r.role: r.value for r in preview(profile, snapshot, "dev", {})}
    calls = plan_battery(profile, "force_charge", {}, {"P": 2000}, entities)

    assert (values["pv_power"], values["battery_power"], values["battery_soc"]) == (4000, 1400, 55)
    assert (values["grid_power"], values["load_power"]) == (300, 2800)
    assert derive_parameter(profile["parameters"]["capacity_wh"], snapshot, "dev") == 9700
    assert [(c.entity_id, c.data) for c in calls] == [
        ("select.solaredge_storage_default_mode", {"option": "Maximize self consumption"}),
        ("number.solaredge_storage_remote_command_timeout", {"value": 1800}),
        ("select.solaredge_storage_remote_command_mode", {"option": "Charge from PV and AC"}),
        ("number.solaredge_storage_remote_charge_limit", {"value": 2000}),
    ]


def test_solaredge_multi_reads_battery_and_meter(library: ProfileLibrary) -> None:
    """Numbered sub-device keys bind; the battery's capacity comes in kWh."""
    profile = library.profiles["solaredge_modbus_multi/storedge"]
    entities = dummy_entities("solaredge_modbus_multi/storedge")
    prefix = "sensor.SE5K-RWS48BEN4_B7E12345"
    bound = bind_roles(profile, entities)
    assert bound["battery_power"] == f"{prefix}_B1_dc_power"
    assert bound["grid_power"] == f"{prefix}_M1_ac_power"
    assert bound["ac_power"] == f"{prefix}_ac_power"
    states = {
        f"{prefix}_dc_power": {"state": "595", "attributes": {"unit_of_measurement": "W"}},
        f"{prefix}_B1_dc_power": {"state": "-224", "attributes": {"unit_of_measurement": "W"}},
        f"{prefix}_B1_max_energy": {"state": "4.0", "attributes": {"unit_of_measurement": "kWh"}},
        f"{prefix}_ac_power": {"state": "586", "attributes": {"unit_of_measurement": "W"}},
        f"{prefix}_M1_ac_power": {"state": "-300", "attributes": {"unit_of_measurement": "W"}},
    }
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states=states, energy_prefs=None)
    values = {r.role: r.value for r in preview(profile, snapshot, "dev", {})}
    assert values["pv_power"] == 371
    # No house load sensor: AC output plus the 300 W imported
    assert values["load_power"] == 886
    # A sensor of another device chosen for the house load (a template) is taken as it is
    states["sensor.solar_house_consumption_w"] = {"state": "870", "attributes": {"unit_of_measurement": "W"}}
    chosen = {r.role: r for r in preview(profile, snapshot, "dev", {"load_power": {"entity_id": "sensor.solar_house_consumption_w"}})}
    assert (chosen["load_power"].value, chosen["load_power"].minus_role) == (870, None)
    assert derive_parameter(profile["parameters"]["capacity_wh"], snapshot, "dev") == 4000


async def test_solaredge_multi_refresh_renews_the_command(library: ProfileLibrary, tmp_path: Path) -> None:
    """A refresh writes the command again before its timeout; the default mode is only written on change."""
    profile = library.profiles["solaredge_modbus_multi/storedge"]
    entities = dummy_entities("solaredge_modbus_multi/storedge")
    prefix = "SE5K-RWS48BEN4_B7E12345"
    states = {
        f"select.{prefix}_storage_default_mode": {"state": "Maximize Self Consumption"},
        f"number.{prefix}_storage_command_timeout": {"state": "1800"},
        f"select.{prefix}_storage_command_mode": {"state": "Charge from Solar Power and Grid"},
        f"number.{prefix}_storage_charge_limit": {"state": "2000"},
    }
    calls = plan_battery(profile, "force_charge", {}, {"P": 2000}, entities)

    await execute(None, calls, states, EepromGuard(tmp_path, 30), dry_run=True, force=True)  # type: ignore[arg-type]

    assert [(c.entity_id.split(".")[0], c.status) for c in calls] == [
        ("select", "skipped"), ("number", "dry_run"), ("select", "dry_run"), ("number", "dry_run"),
    ]
    assert parse_duration(profile["battery_control"]["refresh"], timedelta()) < timedelta(seconds=1800) / 2


def test_percent_variables() -> None:
    """Integrations taking percent get P of the action's direction and the limit of the AC power."""
    variables = {"P": 1500, "max_charge": 6000, "max_discharge": 3000, "limit_w": 2500, "max_ac_power": 10000}
    assert percent_variables("limit_charge", variables)["P_pct"] == 25
    assert percent_variables("limit_discharge", variables)["P_pct"] == 50
    assert percent_variables("pv_set", variables)["limit_pct"] == 25
    assert "P_pct" not in percent_variables("auto", {"max_charge": 6000})


def test_growatt_grid_is_import_minus_export(library: ProfileLibrary) -> None:
    """solax_modbus has no signed grid power for Growatt: import minus export, + = import."""
    entities = dummy_entities("solax_modbus/growatt_hybrid")
    states = {e["entity_id"]: {"state": "0", "attributes": {"unit_of_measurement": "W"}} for e in entities}
    states["sensor.growatt_ac_power_to_grid_total"]["state"] = "1500"
    snapshot = Snapshot(entries=[], devices=[{"id": "dev"}], entities=entities, states=states, energy_prefs=None)

    values = {v.role: v.value for v in preview(library.profiles["solax_modbus/growatt_hybrid"], snapshot, "dev")}

    assert values["grid_power"] == -1500.0


def test_deye_micro_reads_the_ac_output(library: ProfileLibrary) -> None:
    """"power_sensor" also ends the DC keys; the shortest unique_id is the AC output."""
    entities = dummy_entities("solarman/deye_micro")

    assert bind_roles(library.profiles["solarman/deye_micro"], entities)["ac_power"] == "sensor.2345678901_power_sensor"


@pytest.mark.parametrize(
    ("profile_id", "states", "expected"),
    [
        pytest.param(
            "e3dc_rscp/home_power_station",
            {
                "solar-production": ("4200", "W"), "additional-production": ("800", "W"), "battery-charge": ("0", "W"),
                "battery-discharge": ("1500", "W"), "grid-consumption": ("0", "W"), "grid-production": ("2000", "W"),
                "db-day-solar-production": ("18.4", "kWh"), "system-battery-installed-capacity": ("13800", "Wh"),
            },
            {"pv_power": 4200, "pv_ext_power": 800, "battery_power": -1500, "grid_power": -2000, "pv_energy": 18400},
            id="rscp-discharging-and-exporting",
        ),
        pytest.param(
            "e3dc_rscp/home_power_station",
            {
                "solar-production": ("0", "W"), "battery-charge": ("2000", "W"), "battery-discharge": ("0", "W"),
                "grid-consumption": ("2400", "W"), "grid-production": ("0", "W"),
                "system-battery-installed-capacity": ("13.8", "kWh"),
            },
            {"pv_power": 0, "battery_power": 2000, "grid_power": 2400},
            id="rscp-charging-from-the-grid",
        ),
        pytest.param(
            "e3dc/home_power_station",
            {
                "pv_power": ("4200", "W"), "battery_power": ("1500", "W"), "grid_power": ("-2000", "W"),
                "full_charge_energy": ("13.8", "kWh"),
            },
            # The integration shows discharging as positive
            {"pv_power": 4200, "battery_power": -1500, "grid_power": -2000},
            id="core-discharging-and-exporting",
        ),
    ],
)
def test_e3dc_reads_battery_and_grid_signed(
    library: ProfileLibrary, profile_id: str, states: dict[str, tuple[str, str]], expected: dict[str, float]
) -> None:
    """The live values bind, not the daily counters; + = charge and import."""
    snapshot = Snapshot(
        entries=[], devices=[{"id": "dev"}], entities=dummy_entities(profile_id), energy_prefs=None,
        states={
            f"sensor.{DUMMIES[profile_id]['prefix']}_{key}": {"state": value, "attributes": {"unit_of_measurement": unit}}
            for key, (value, unit) in states.items()
        },
    )
    profile = library.profiles[profile_id]

    values = {r.role: r.value for r in preview(profile, snapshot, "dev", {})}

    assert {role: values[role] for role in expected} == expected
    assert derive_parameter(profile["parameters"]["capacity_wh"], snapshot, "dev") == 13800


@pytest.mark.parametrize(
    ("profile_id", "model"),
    [
        *(
            pytest.param("e3dc_rscp/home_power_station", model, id=f"rscp-{model}")
            for model in ("S10E", "S10E_Compact", "S10_Mini", "S10E_Pro", "S10E_Pro_Compact", "S10X", "Quattroporte", "NA", "S10E Farm Controller")
        ),
        *(pytest.param("e3dc/home_power_station", model, id=f"core-{model}") for model in ("S10 E", "S20 X PRO", "E3/DC one", None)),
    ],
)
def test_e3dc_models_share_one_profile(library: ProfileLibrary, profile_id: str, model: str | None) -> None:
    """The integrations create the same entities for every model, also for one they do not know (NA)."""
    device = {"id": "dev", "manufacturer": "E3DC", "model": model}

    assert match_profile(library, DUMMIES[profile_id]["integration"], device, dummy_entities(profile_id), True) == profile_id
