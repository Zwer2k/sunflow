"""The values of an electric car, the same for every source: set by hand or from a car integration.

A car from an integration has a vehicle profile (profiles/vehicles/, see design/vehicle.md) that
finds the entities of its values; an entity chosen by hand wins. A car set by hand names its
state of charge, plugged-in and 12 V battery entities itself. bind_vehicle writes the entities
the profile found into those fields, so everything reading them works for both.
"""

from dataclasses import dataclass
from typing import Any

from sunflow.config.models import Vehicle

from .discovery import Snapshot, entity_has_key
from .executor import ExecutorError, plan_steps
from .resolver import device_entities, preview

# Standard names of a car's values (vehicle.schema.json)
VALUE_NAMES = (
    "soc", "range", "plugged", "charging", "at_home", "charge_limit", "charge_power", "aux_voltage", "odometer",
    "capacity", "max_current",
)
# States of a plug or presence sensor that mean plugged in / at home, unless its profile says otherwise
PRESENT_STATES = ["on", "true", "home", "connected", "plugged", "plugged_in", "charging"]
# A key no entity has: the entity of a value set by hand comes as override
UNBOUND = "\x00"


@dataclass(frozen=True, kw_only=True)
class VehicleValue:
    """One value of a car now: a number in the canonical unit (%, W, km, V …) or yes/no."""

    name: str
    entity_id: str | None
    value: float | None
    on: bool | None
    state: str | None
    unit: str | None
    updated: str | None


def _specs(vehicle: Vehicle, profiles: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The value specs of the car: its profile's, else those of a car set by hand."""
    if vehicle.profile and (profile := profiles.get(vehicle.profile)):
        return {name: {**spec, "optional": True} for name, spec in profile["values"].items()}
    return {
        "soc": {"key": UNBOUND, "unit": "%", "optional": True},
        "plugged": {"key": UNBOUND, "on_states": PRESENT_STATES, "optional": True},
        "aux_voltage": {"key": UNBOUND, "unit": "V", "optional": True},
    }


def _chosen(vehicle: Vehicle) -> dict[str, dict[str, Any]]:
    """Entities chosen by hand: the explicit ones, and for a car set by hand its three fields."""
    chosen = {name: {"entity_id": entity} for name, entity in vehicle.entities.items() if entity}
    if not vehicle.profile:
        legacy = {"soc": vehicle.soc_entity, "plugged": vehicle.plugged_entity, "aux_voltage": vehicle.aux_battery.voltage_entity}
        chosen = {name: {"entity_id": entity} for name, entity in legacy.items() if entity} | chosen
    return chosen


def vehicle_values(vehicle: Vehicle, profiles: dict[str, dict[str, Any]], snapshot: Snapshot) -> dict[str, VehicleValue]:
    """Every value the car has an entity for, by standard name."""
    specs = _specs(vehicle, profiles)
    result = {}
    for role in preview({"roles": specs}, snapshot, vehicle.ha_device_id or "", _chosen(vehicle)):
        if role.entity_id is None:
            continue
        state = snapshot.states.get(role.entity_id) or {}
        on = {"on": True, "off": False}.get(role.raw_state or "") if role.value is None else None
        result[role.role] = VehicleValue(
            name=role.role, entity_id=role.entity_id, value=role.value, on=on, state=state.get("state"),
            unit=role.unit, updated=state.get("last_updated"),
        )
    return result


def bind_vehicle(vehicle: Vehicle, profiles: dict[str, dict[str, Any]], snapshot: Snapshot) -> Vehicle:
    """A car from an integration with the entities its profile found in the fields read everywhere."""
    if not vehicle.profile or (profile := profiles.get(vehicle.profile)) is None:
        return vehicle
    values = vehicle_values(vehicle, profiles, snapshot)
    # Plugged in, else at home (e.g. its location): what tells a wallbox which car is there
    presence = next((name for name in ("plugged", "at_home") if name in values), None)
    spec = profile["values"].get(presence or "", {})
    return vehicle.model_copy(
        update={
            "soc_entity": values["soc"].entity_id if "soc" in values else None,
            "plugged_entity": values[presence].entity_id if presence else None,
            "plugged_on_states": spec.get("on_states"),
            "plugged_off_states": spec.get("off_states"),
            "charge_limit_entity": values["charge_limit"].entity_id if "charge_limit" in values else None,
            "aux_battery": vehicle.aux_battery.model_copy(
                update={"voltage_entity": values["aux_voltage"].entity_id if "aux_voltage" in values else None}
            ),
        }
    )


def available_commands(vehicle: Vehicle, profiles: dict[str, dict[str, Any]], snapshot: Snapshot) -> list[str]:
    """Commands of the car's profile whose entities the car has (e.g. no charge limit for a Fiat via Uconnect)."""
    profile = profiles.get(vehicle.profile or "")
    if profile is None or not vehicle.ha_device_id:
        return []
    entities = device_entities(snapshot, vehicle.ha_device_id)
    result = []
    for name, steps in profile.get("control", {}).items():
        try:
            plan_steps(steps, {"limit_pct": 0, "current_a": 0, "device_id": vehicle.ha_device_id}, entities, "ram")
        except ExecutorError:
            continue
        result.append(name)
    return result


def means_plugged(state: str, on_states: list[str] | None = None, off_states: list[str] | None = None) -> bool:
    """Whether a state of a plug or presence sensor means plugged in / at home (by the profile's states)."""
    state = state.lower()
    if off_states:
        return state not in [s.lower() for s in off_states]
    return state in [s.lower() for s in on_states or PRESENT_STATES]


def is_plugged(vehicle: Vehicle, states: dict[str, dict[str, Any]]) -> bool | None:
    """Whether the car is plugged in (or at home), by its plugged entity; None while unknown."""
    state = str((states.get(vehicle.plugged_entity or "") or {}).get("state", ""))
    if not vehicle.plugged_entity or state.lower() in ("", "unknown", "unavailable"):
        return None
    return means_plugged(state, vehicle.plugged_on_states, vehicle.plugged_off_states)


def matching_profiles(profiles: dict[str, dict[str, Any]], snapshot: Snapshot) -> list[dict[str, Any]]:
    """Cars of the integrations Sunflow has a vehicle profile for: device, name and profile."""
    by_entry = {e["entry_id"]: e["domain"] for e in snapshot.entries}
    result = []
    for device in snapshot.devices:
        domains = {by_entry.get(entry) for entry in device.get("config_entries") or []}
        entities = [e for e in snapshot.entities if e.get("device_id") == device["id"]]
        for profile in profiles.values():
            if profile["match"]["integration"] not in domains:
                continue
            if all(any(entity_has_key(e, key) for e in entities) for key in profile["match"].get("requires", [])):
                result.append({
                    "ha_device_id": device["id"],
                    "name": device.get("name_by_user") or device.get("name") or device["id"],
                    "profile": profile["profile"],
                    "profile_name": profile["name"],
                })
                break
    return result
