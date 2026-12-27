"""The Home Assistant entities of a heat pump's roles and what they offer (design/heat_pump_device.md, 1).

The integration names its entities by stable keys (end of the unique_id) and shows language-neutral
states: a select's options and an enum sensor's states are keys (e.g. heating, hot_water), switches and
binary sensors on/off. What a role's entity offers - domain, unit, options, range and step of a number -
comes from Home Assistant's registry and state attributes; the compatibility check (compat.py), the
states (states.py), the limits (limits.py) and the write targets (active.py) read it from here. Roles may
live on further devices of the same config entry (profile devices, e.g. the water side and the UART device;
devices/resolver.py, bind_device_roles).
"""

import math
from dataclasses import dataclass
from typing import Any

from sunflow.devices.discovery import Snapshot, entity_has_key
from sunflow.devices.resolver import UNAVAILABLE_STATES, bind_device_roles, role_domains
from sunflow.i18n import N_, language, t

# Domains whose state is on/off
ON_OFF_DOMAINS = {"switch", "binary_sensor"}
# Names of the written values in texts when the profile names none (role label, label_en)
DEFAULT_LABELS = {
    "max_flow_setpoint": N_("Stellwert der Wärmepumpe"),
    "heating_curve_slope": N_("Steilheit der Heizkurve"),
    "curve_room_setpoint": N_("Raum-Soll der Heizkurve"),
}


def role_label(profile: dict[str, Any], role: str) -> str:
    """The name of a role's value in texts: the profile's label in the language of the UI, else a default."""
    spec = (profile.get("roles") or {}).get(role) or {}
    if language() == "en" and spec.get("label_en"):
        return str(spec["label_en"])
    if spec.get("label"):
        return str(spec["label"])
    return t(DEFAULT_LABELS.get(role, role))


def role_labels(profile: dict[str, Any]) -> dict[str, str]:
    """The names of the written values (for the UI)."""
    return {role: role_label(profile, role) for role in DEFAULT_LABELS}


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


@dataclass(frozen=True, kw_only=True)
class EntityInfo:
    """What the entity of a role offers, as Home Assistant reports it."""

    entity_id: str
    domain: str
    # Disabled in Home Assistant's entity registry (no state)
    disabled: bool = False
    # Has a state other than unavailable
    available: bool = False
    unit: str | None = None
    # Keys of its states: options of a select or enum sensor, on/off of a switch or binary sensor;
    # None when Home Assistant names none (a plain sensor or number, or no attributes while unavailable)
    options: frozenset[str] | None = None
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None

    def state_key(self, raw: str | None) -> str | None:
        """The state as a key the entity offers; None for an unreadable state or one it does not list."""
        if raw is None or raw in UNAVAILABLE_STATES:
            return None
        if self.options is not None and raw not in self.options:
            return None
        return raw


def entity_info(entity: dict[str, Any], snapshot: Snapshot) -> EntityInfo:
    """What a registry entity offers, from its state attributes."""
    entity_id = entity["entity_id"]
    domain = entity_id.split(".", 1)[0]
    state = snapshot.states.get(entity_id)
    attributes = (state or {}).get("attributes") or {}
    options: frozenset[str] | None = None
    if domain in ON_OFF_DOMAINS:
        options = frozenset(("on", "off"))
    elif isinstance(listed := attributes.get("options"), list):
        options = frozenset(str(o) for o in listed)
    return EntityInfo(
        entity_id=entity_id,
        domain=domain,
        disabled=bool(entity.get("disabled_by")),
        available=state is not None and state.get("state") != "unavailable",
        unit=attributes.get("unit_of_measurement"),
        options=options,
        minimum=_float(attributes.get("min")),
        maximum=_float(attributes.get("max")),
        step=_float(attributes.get("step")),
    )


def _disabled_entity(spec: dict[str, Any], device_id: str | None, snapshot: Snapshot) -> dict[str, Any] | None:
    """A disabled entity of the device with the role's key, if there is one."""
    if device_id is None:
        return None
    domains = role_domains(spec)
    disabled = [e for e in snapshot.entities if e.get("device_id") == device_id and e.get("disabled_by")]
    return next(
        (
            e for e in sorted(disabled, key=lambda e: len(e.get("unique_id") or ""))
            if entity_has_key(e, spec["key"]) and (not domains or e["entity_id"].split(".", 1)[0] in domains)
        ),
        None,
    )


def optional_device(profile: dict[str, Any], role: str) -> bool:
    """The role is read from a further device the profile allows to be missing (e.g. the UART device)."""
    where = profile["roles"][role].get("device")
    return bool(where and (profile.get("devices") or {}).get(where, {}).get("optional"))


def role_infos(
    profile: dict[str, Any], snapshot: Snapshot, ha_device_id: str, entities: dict[str, str | None]
) -> dict[str, EntityInfo | None]:
    """What the entity of every role offers (entities: role -> bound entity, overrides applied); None for a
    role without an entity. A role with no enabled entity names a disabled one with its key, if there is one.
    Roles of a further device the profile allows to be missing are left out while that device is."""
    devices = bind_device_roles(profile, snapshot, ha_device_id)[1] if profile.get("devices") else {}
    registry = {e["entity_id"]: e for e in snapshot.entities}
    result: dict[str, EntityInfo | None] = {}
    for role, spec in profile["roles"].items():
        device_id = devices.get(role, ha_device_id)
        if device_id is None and optional_device(profile, role):
            continue
        if (entity_id := entities.get(role)) is not None:
            result[role] = entity_info(registry.get(entity_id) or {"entity_id": entity_id}, snapshot)
            continue
        found = _disabled_entity(spec, device_id, snapshot)
        result[role] = entity_info(found, snapshot) if found is not None else None
    return result
