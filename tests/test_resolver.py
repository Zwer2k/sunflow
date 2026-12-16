"""Tests for role binding, normalization and balance check."""

from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.resolver import (
    RoleValue,
    check_balance,
    device_entities,
    normalize,
    preview,
)

SOFAR_STATES = {
    "battery_capacity_total": ("29", "%"),
    "battery_power_total": ("-1.2", "kW"),
    "pv_power_total": ("3.0", "kW"),
    "active_power_pv_ext": ("1.4", "kW"),
    "active_power_pcc_total": ("-0.5", "kW"),
    "active_power_load_sys": ("6.1", "kW"),
}


def _snapshot(states: dict[str, tuple[str, str]]) -> Snapshot:
    entities: list[dict[str, Any]] = []
    state_map: dict[str, dict[str, Any]] = {}
    for key, (state, unit) in states.items():
        entity_id = f"sensor.sofar_{key}"
        entities.append({"entity_id": entity_id, "unique_id": f"sofar_{key}", "device_id": "d_inv"})
        state_map[entity_id] = {"state": state, "attributes": {"unit_of_measurement": unit}}
    # Battery module with a colliding key suffix must not win over the inverter entity
    entities.append({"entity_id": "sensor.bat1_power", "unique_id": "sofar_battery_1_battery_power_total", "device_id": "d_bat"})
    state_map["sensor.bat1_power"] = {"state": "99", "attributes": {"unit_of_measurement": "kW"}}
    devices = [{"id": "d_inv"}, {"id": "d_bat", "via_device_id": "d_inv"}]
    return Snapshot(entries=[], devices=devices, entities=entities, states=state_map, energy_prefs=None)


def test_preview_normalizes(library: ProfileLibrary) -> None:
    """Values are bound, converted to W and the grid sign is flipped to import positive."""
    values = {v.role: v for v in preview(library.profiles["solax_modbus/sofar"], _snapshot(SOFAR_STATES), "d_inv")}

    assert values["battery_soc"].value == 29
    assert values["battery_power"].entity_id == "sensor.sofar_battery_power_total"
    assert values["battery_power"].value == pytest.approx(-1200)
    assert values["pv_power"].value == pytest.approx(3000)
    assert values["grid_power"].value == pytest.approx(500)
    assert values["grid_power"].unit == "W"


def test_preview_overrides(library: ProfileLibrary) -> None:
    """Overrides replace the entity and the sign of a role."""
    overrides = {
        "pv_power": {"entity_id": "sensor.sofar_active_power_pv_ext", "unit": None, "sign": None},
        "grid_power": {"sign": "import_positive"},
    }

    values = {v.role: v for v in preview(library.profiles["solax_modbus/sofar"], _snapshot(SOFAR_STATES), "d_inv", overrides)}

    assert values["pv_power"].entity_id == "sensor.sofar_active_power_pv_ext"
    assert values["pv_power"].profile_entity_id == "sensor.sofar_pv_power_total"
    assert values["pv_power"].value == pytest.approx(1400)
    assert values["grid_power"].sign == "import_positive"
    assert values["grid_power"].profile_sign == "export_positive"
    assert values["grid_power"].value == pytest.approx(-500)


def test_preview_missing_and_unavailable(library: ProfileLibrary) -> None:
    """Missing entities and unavailable states yield no value."""
    states = dict(SOFAR_STATES)
    del states["active_power_pv_ext"]
    states["pv_power_total"] = ("unavailable", "kW")

    values = {v.role: v for v in preview(library.profiles["solax_modbus/sofar"], _snapshot(states), "d_inv")}

    assert values["pv_ext_power"].missing
    assert values["pv_power"].value is None
    assert check_balance(list(values.values())) is None


@pytest.mark.parametrize(
    ("raw", "unit", "sign", "expected"),
    [
        pytest.param("1.5", "kW", None, (1500, "W"), id="kw_to_w"),
        pytest.param("2", "kWh", None, (2000, "Wh"), id="kwh_to_wh"),
        pytest.param("-0.3", "kW", "export_positive", (300, "W"), id="flip_grid"),
        pytest.param("0.3", "kW", "discharge_positive", (-300, "W"), id="flip_battery"),
        pytest.param("12", "°C", None, (12, "°C"), id="other_unit"),
        pytest.param("unknown", "kW", None, (None, None), id="unknown"),
        pytest.param("Standby", None, None, (None, None), id="text"),
    ],
)
def test_normalize(raw: str, unit: str | None, sign: str | None, expected: tuple[float | None, str | None]) -> None:
    """Conversion and sign handling."""
    assert normalize(raw, unit, sign) == expected


def _values(**watts: float) -> list[RoleValue]:
    return [
        RoleValue(role=role, key=role, entity_id=f"sensor.{role}", raw_state=None, raw_unit=None, value=value, unit="W", optional=False)
        for role, value in watts.items()
    ]


@pytest.mark.parametrize(
    ("values", "method", "plausible"),
    [
        pytest.param(_values(grid_power=10660, pv_power=0, pv_ext_power=0, battery_power=0, load_power=10650), "dc", True, id="dc_night_import"),
        pytest.param(_values(grid_power=-500, pv_power=3000, pv_ext_power=1400, battery_power=-1200, load_power=5100), "dc", True, id="dc_sunny"),
        pytest.param(_values(grid_power=-500, pv_power=3000, pv_ext_power=1400, battery_power=-1200, load_power=3700), "dc", False, id="dc_pv_double_counted"),
        # Measured on the Sofar: DC values include conversion losses the AC side does not see
        pytest.param(_values(grid_power=-20, pv_power=2700, pv_ext_power=460, battery_power=2100, inverter_power=30, load_power=480), "ac", True, id="ac_charging"),
        pytest.param(_values(grid_power=-20, inverter_power=30, pv_ext_power=460, load_power=1480), "ac", False, id="ac_mismatch"),
        pytest.param(_values(grid_power=40, pv_power=0, load_power=0), "dc", True, id="idle_floor"),
    ],
)
def test_check_balance(values: list[RoleValue], method: str, plausible: bool) -> None:
    """The computed load is compared to the reported load."""
    balance = check_balance(values)
    assert balance is not None
    assert balance.method == method
    assert balance.plausible is plausible


def test_check_balance_needs_grid_and_load() -> None:
    """Without grid or load values no balance is computed."""
    assert check_balance(_values(pv_power=100, load_power=100)) is None
    assert check_balance(_values(grid_power=100, load_power=100)) is None


def test_fine_keys_replace_coarse_total() -> None:
    """Per input values with finer resolution replace the coarse total, with their precision."""
    from types import SimpleNamespace

    from sunflow.devices.resolver import preview

    profile = {
        "roles": {
            "battery_power": {"key": "power_total", "unit": "kW", "fine_keys": ["power_1", "power_2"]},
        }
    }
    entities = [
        {"entity_id": "sensor.total", "unique_id": "x_power_total", "device_id": "d",
         "options": {"sensor": {"suggested_display_precision": 1}}},
        {"entity_id": "sensor.p1", "unique_id": "x_power_1", "device_id": "d",
         "options": {"sensor": {"suggested_display_precision": 2}}},
        # Second input disabled: not connected
        {"entity_id": "sensor.p2", "unique_id": "x_power_2", "device_id": "d", "disabled_by": "integration"},
    ]
    states = {
        "sensor.total": {"state": "-0.5", "attributes": {"unit_of_measurement": "kW"}},
        "sensor.p1": {"state": "-0.55", "attributes": {"unit_of_measurement": "kW"}},
    }
    snapshot = SimpleNamespace(devices=[{"id": "d"}], entities=entities, states=states)

    role = preview(profile, snapshot, "d")[0]

    assert role.value == -550
    assert role.entity_id == "sensor.total"  # statistics keep using the total
    assert role.precision == 2

    states["sensor.p1"] = {"state": "unknown", "attributes": {"unit_of_measurement": "kW"}}
    assert preview(profile, snapshot, "d")[0].value == -500


def test_cascade_inverter_does_not_take_the_values_of_the_second() -> None:
    """Huawei cascade: inverter 2 hangs below inverter 1; the battery (a part) counts, inverter 2 does not."""
    keys = ["input_power", "active_power", "device_status", "daily_yield_energy"]
    devices = [
        {"id": "inv1", "via_device_id": None}, {"id": "bat", "via_device_id": "inv1"}, {"id": "inv2", "via_device_id": "inv1"},
    ]
    entities = (
        [{"entity_id": f"sensor.inv2_{k}", "unique_id": f"HV2_{k}", "device_id": "inv2"} for k in [*keys, "pv_02_voltage"]]
        + [{"entity_id": f"sensor.inv1_{k}", "unique_id": f"HV1_{k}", "device_id": "inv1"} for k in keys]
        + [{"entity_id": f"sensor.bat_{k}", "unique_id": f"HV1_{k}", "device_id": "bat"} for k in ["storage_state_of_capacity", "storage_total_charge"]]
    )
    snapshot = Snapshot(entries=[], devices=devices, entities=entities, states={}, energy_prefs=None)

    found = {e["entity_id"] for e in device_entities(snapshot, "inv1")}

    assert found == {f"sensor.inv1_{k}" for k in keys} | {"sensor.bat_storage_state_of_capacity", "sensor.bat_storage_total_charge"}


def _night_profile(role: str = "pv_power") -> dict[str, Any]:
    return {
        "roles": {
            role: {"key": "dc_power", "unit": "W", "fine_keys": ["dc_power", "B1_dc_power"]},
        }
    }


def _inverter_battery_snapshot(inverter: float, battery: float, sun: dict[str, Any] | None = None) -> SimpleNamespace:
    entities = [
        {"entity_id": "sensor.dc", "unique_id": "sn_dc_power", "device_id": "d"},
        {"entity_id": "sensor.b1", "unique_id": "sn_B1_dc_power", "device_id": "d"},
    ]
    states: dict[str, dict[str, Any]] = {
        "sensor.dc": {"state": str(inverter), "attributes": {"unit_of_measurement": "W"}},
        "sensor.b1": {"state": str(battery), "attributes": {"unit_of_measurement": "W"}},
    }
    if sun is not None:
        states["sun.sun"] = sun
    return SimpleNamespace(devices=[{"id": "d"}], entities=entities, states=states)


NIGHT_BY_ELEVATION = {"state": "below_horizon", "attributes": {"elevation": -20.0}}
NIGHT_BY_STATE = {"state": "below_horizon", "attributes": {}}
DAY = {"state": "above_horizon", "attributes": {"elevation": 30.0}}
DAWN = {"state": "above_horizon", "attributes": {"elevation": -0.5}}


@pytest.mark.parametrize(
    ("inverter", "battery", "sun", "expected"),
    [
        pytest.param(-2345.0, 2400.0, NIGHT_BY_ELEVATION, 0.0, id="night_by_elevation"),
        pytest.param(-2345.0, 2400.0, NIGHT_BY_STATE, 0.0, id="night_by_state"),
        pytest.param(-2345.0, 2400.0, DAY, 0.0, id="day_cancelling_parts"),
        pytest.param(-2000.0, 2400.0, DAY, 400.0, id="day_grid_charging_with_pv"),
        pytest.param(1000.0, 2000.0, DAY, 3000.0, id="day_pv_charging_battery"),
        pytest.param(-2345.0, 2400.0, None, 0.0, id="no_sun_cancelling_parts"),
        pytest.param(-2000.0, 2400.0, None, 400.0, id="no_sun_grid_charging_with_pv"),
        pytest.param(-2400.0, 2345.0, NIGHT_BY_ELEVATION, -55.0, id="night_negative_sum_kept"),
        pytest.param(30.0, 0.0, DAWN, 30.0, id="dawn_above_threshold"),
    ],
)
def test_pv_power_zero_without_pv(inverter: float, battery: float, sun: dict[str, Any] | None, expected: float) -> None:
    """A positive composite PV power is zero at night or when its parts nearly cancel."""
    from sunflow.devices.resolver import preview

    values = {v.role: v for v in preview(_night_profile(), _inverter_battery_snapshot(inverter, battery, sun), "d")}

    assert values["pv_power"].value == pytest.approx(expected)


def test_non_pv_role_keeps_cancelling_sum_at_night() -> None:
    """Only composite PV roles are cleared at night; a battery role keeps its sum."""
    from sunflow.devices.resolver import preview

    values = {
        v.role: v
        for v in preview(_night_profile("battery_power"), _inverter_battery_snapshot(-2345.0, 2400.0, NIGHT_BY_ELEVATION), "d")
    }

    assert values["battery_power"].value == pytest.approx(55.0)
