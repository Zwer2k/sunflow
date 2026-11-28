"""Every vehicle profile follows the vehicle standard (design/vehicle.md), and cars bind by it."""

import json
from typing import Any

import pytest
from sunflow.config.models import Vehicle
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.vehicle_values import available_commands, bind_vehicle, is_plugged, matching_profiles, vehicle_values

VIN = "5yj3e7eb0kf000001"


def _problems(profile: dict[str, Any]) -> list[str]:
    """What the profile lacks of the standard."""
    values, control, limits = profile["values"], profile.get("control", {}), profile.get("limits", {})
    checks = {
        "value soc": "soc" in values,
        "requires a key": bool(profile["match"].get("requires")),
        "limit_pct in set_charge_limit": "set_charge_limit" not in control or "{{ limit_pct }}" in json.dumps(control["set_charge_limit"]),
        "current_a in set_charge_current": "set_charge_current" not in control
        or "{{ current_a }}" in json.dumps(control["set_charge_current"]),
        "charge limit range": "set_charge_limit" not in control
        or {"charge_limit_min", "charge_limit_max", "charge_limit_step"} <= limits.keys(),
        # Cloud commands cost quota and may wake the car: every commanded car says how often
        "command pacing": not control or {"command_interval_min", "commands_wake"} <= limits.keys(),
        "stop needs start": "stop_charging" not in control or "start_charging" in control,
    }
    return [name for name, ok in checks.items() if not ok]


def test_vehicles_follow_the_standard(library: ProfileLibrary) -> None:
    """Values and commands the planning relies on are there in every vehicle profile."""
    assert {p: problems for p, profile in library.vehicles.items() if (problems := _problems(profile))} == {}
    assert len(library.vehicles) >= 20


def _snapshot(entities: list[tuple[str, str, str, dict[str, Any]]], domain: str = "myskoda") -> Snapshot:
    """A car device with (entity_id, unique_id, state, attributes) entities."""
    return Snapshot(
        entries=[{"entry_id": "e1", "domain": domain}],
        devices=[{"id": "car", "name": "Enyaq", "config_entries": ["e1"]}],
        entities=[{"entity_id": e, "unique_id": u, "device_id": "car"} for e, u, _, _ in entities],
        states={e: {"entity_id": e, "state": s, "attributes": a, "last_updated": "2026-11-28T10:00:00+00:00"} for e, _, s, a in entities},
        energy_prefs=None,
    )


SKODA = _snapshot([
    ("sensor.enyaq_battery", f"{VIN}_battery_percentage", "64", {"unit_of_measurement": "%"}),
    ("sensor.enyaq_target", f"{VIN}_target_battery_percentage", "80", {"unit_of_measurement": "%"}),
    ("sensor.enyaq_range", f"{VIN}_electric_range", "250", {"unit_of_measurement": "km"}),
    ("sensor.enyaq_gas_range", f"{VIN}_gas_range", "0", {"unit_of_measurement": "km"}),
    ("binary_sensor.enyaq_plug", f"{VIN}_charger_connected", "on", {}),
    ("sensor.enyaq_state", f"{VIN}_charging_state", "conserving", {}),
    ("switch.enyaq_charging", f"{VIN}_charging", "off", {}),
])
TESLA = _snapshot(
    [
        ("sensor.m3_battery", f"{VIN}-charge_state_battery_level", "51", {"unit_of_measurement": "%"}),
        ("sensor.m3_limit", f"{VIN}-charge_state_charge_limit_soc", "70", {"unit_of_measurement": "%"}),
        ("number.m3_limit", f"{VIN}-charge_state_charge_limit_soc", "80", {"unit_of_measurement": "%"}),
        ("binary_sensor.m3_cable", f"{VIN}-charge_state_conn_charge_cable", "off", {}),
        ("sensor.m3_range", f"{VIN}-charge_state_battery_range", "100", {"unit_of_measurement": "mi"}),
    ],
    domain="tesla_fleet",
)


@pytest.mark.parametrize(
    ("snapshot", "profile", "expected"),
    [
        pytest.param(
            SKODA,
            "myskoda/vehicle",
            {"soc": 64.0, "charge_limit": 80.0, "range": 250.0, "plugged": True, "charging": False},
            # The shortest unique id wins: battery_percentage is not target_battery_percentage
            id="skoda-short-keys",
        ),
        pytest.param(
            TESLA,
            "tesla_fleet/vehicle",
            {"soc": 51.0, "charge_limit": 80.0, "range": pytest.approx(160.9344), "plugged": False},
            # charge_limit is a sensor and a number: the value names its domain; miles become km
            id="tesla-domains-and-miles",
        ),
    ],
)
def test_vehicle_values(library: ProfileLibrary, snapshot: Snapshot, profile: str, expected: dict[str, Any]) -> None:
    """A car of an integration reads its values by its profile, by standard name."""
    car = Vehicle(id="car", name="Car", capacity_wh=60000, ha_device_id="car", profile=profile)

    values = vehicle_values(car, library.vehicles, snapshot)

    assert {n: v.value if v.on is None else v.on for n, v in values.items()} == expected


def test_bind_fills_the_fields_read_everywhere(library: ProfileLibrary) -> None:
    """Plan, recognition and 12 V guard read soc_entity and plugged_entity, also for a car of an integration."""
    car = Vehicle(id="car", name="Enyaq", capacity_wh=77000, ha_device_id="car", profile="myskoda/vehicle")

    bound = bind_vehicle(car, library.vehicles, SKODA)

    assert (bound.soc_entity, bound.plugged_entity) == ("sensor.enyaq_battery", "binary_sensor.enyaq_plug")
    assert is_plugged(bound, SKODA.states) is True


def test_entity_chosen_by_hand_wins(library: ProfileLibrary) -> None:
    """Someone with a better sensor (e.g. an OBD dongle) keeps it over the profile's entity."""
    car = Vehicle(
        id="car", name="Enyaq", capacity_wh=77000, ha_device_id="car", profile="myskoda/vehicle",
        entities={"soc": "sensor.enyaq_target"},
    )

    assert bind_vehicle(car, library.vehicles, SKODA).soc_entity == "sensor.enyaq_target"


def test_matching_profiles_offers_cars_of_known_integrations(library: ProfileLibrary) -> None:
    """A car of an integration with a vehicle profile is offered to take over."""
    assert matching_profiles(library.vehicles, SKODA) == [
        {"ha_device_id": "car", "name": "Enyaq", "profile": "myskoda/vehicle", "profile_name": "Škoda (MySkoda)"}
    ]


FIAT_UCONNECT = Snapshot(
    entries=[{"entry_id": "e1", "domain": "stellantis_vehicles"}],
    devices=[{"id": "car", "name": "500e", "config_entries": ["e1"]}],
    entities=[
        {"entity_id": e, "unique_id": f"{VIN}_{k}", "device_id": "car"}
        for e, k in [("sensor.fiat_battery", "battery"), ("binary_sensor.fiat_plugged", "battery_plugged"),
                     ("button.fiat_wakeup", "wakeup"), ("button.fiat_charge_start", "charge_start")]
    ],
    states={},
    energy_prefs=None,
)


def test_only_commands_the_car_has(library: ProfileLibrary) -> None:
    """A Fiat in stellantis_vehicles (Uconnect cloud) has no charge limit or stop: those are neither offered nor sent."""
    fiat = Vehicle(id="f", name="500e", capacity_wh=37300, ha_device_id="car", profile="stellantis_vehicles/vehicle")

    assert available_commands(fiat, library.vehicles, FIAT_UCONNECT) == ["start_charging", "wake"]
