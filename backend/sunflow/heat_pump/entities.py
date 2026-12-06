"""The Home Assistant entities of a heat pump's roles and what they offer (design/heat_pump_device.md, 1).

The integration names its entities by stable keys (end of the unique_id) and shows language-neutral
states: a select's options and an enum sensor's states are keys (e.g. heating, hot_water), switches and
binary sensors on/off. What a role's entity offers - domain, unit, options, range and step of a number -
comes from Home Assistant's registry and state attributes; the compatibility check (compat.py), the
states (states.py), the limits (limits.py) and the write targets (active.py) read it from here.
"""

from dataclasses import dataclass
from fnmatch import fnmatch
import math
from typing import Any

from sunflow.devices.discovery import Snapshot, entity_has_key
from sunflow.devices.resolver import UNAVAILABLE_STATES, bind_roles, device_entities, role_domains

# Domains whose state is on/off
ON_OFF_DOMAINS = {"switch", "binary_sensor"}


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


def companion_device(profile: dict[str, Any], snapshot: Snapshot, ha_device_id: str) -> str | None:
    """The companion device of a heat pump (e.g. the UART device next to the CAN device): the one other
    device of the same config entry whose model matches the profile's companion; None without or with
    several."""
    match = (profile.get("companion") or {}).get("match") or {}
    pattern = match.get("model")
    own = next((d for d in snapshot.devices if d["id"] == ha_device_id), None)
    if not pattern or own is None:
        return None
    entries = set(own.get("config_entries") or [])
    found = [
        d["id"]
        for d in snapshot.devices
        if d["id"] != ha_device_id and entries & set(d.get("config_entries") or []) and fnmatch(d.get("model") or "", pattern)
    ]
    return found[0] if len(found) == 1 else None


def companion_entities(profile: dict[str, Any], snapshot: Snapshot, ha_device_id: str) -> dict[str, str | None]:
    """Role -> entity of the companion device's roles; nothing without a companion device."""
    roles = (profile.get("companion") or {}).get("roles") or {}
    device_id = companion_device(profile, snapshot, ha_device_id)
    if not roles or device_id is None:
        return {}
    return bind_roles({"roles": roles}, device_entities(snapshot, device_id))


def _bound(
    roles: dict[str, dict[str, Any]], bindings: dict[str, str | None], device_id: str | None, snapshot: Snapshot
) -> dict[str, EntityInfo | None]:
    """Info per role; a role bound to no enabled entity names a disabled one with its key, if there is one."""
    registry = {e["entity_id"]: e for e in snapshot.entities}
    disabled = [e for e in snapshot.entities if e.get("device_id") == device_id and e.get("disabled_by")] if device_id else []
    result: dict[str, EntityInfo | None] = {}
    for role, spec in roles.items():
        entity_id = bindings.get(role)
        if entity_id is not None:
            result[role] = entity_info(registry.get(entity_id) or {"entity_id": entity_id}, snapshot)
            continue
        domains = role_domains(spec)
        found = next(
            (
                e for e in sorted(disabled, key=lambda e: len(e.get("unique_id") or ""))
                if entity_has_key(e, spec["key"]) and (not domains or e["entity_id"].split(".", 1)[0] in domains)
            ),
            None,
        )
        result[role] = entity_info(found, snapshot) if found is not None else None
    return result


def role_infos(
    profile: dict[str, Any], snapshot: Snapshot, ha_device_id: str, entities: dict[str, str | None]
) -> dict[str, EntityInfo | None]:
    """What the entity of every role offers: the device's roles (entities: role -> bound entity, overrides
    applied) and, when the companion device is found, its roles; None for a role without an entity."""
    result = _bound(profile["roles"], entities, ha_device_id, snapshot)
    companion = (profile.get("companion") or {}).get("roles") or {}
    if companion and (device_id := companion_device(profile, snapshot, ha_device_id)) is not None:
        result |= _bound(companion, bind_roles({"roles": companion}, device_entities(snapshot, device_id)), device_id, snapshot)
    return result
