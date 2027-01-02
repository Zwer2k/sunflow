"""Resolve profile roles to entities and normalize their values."""

from dataclasses import dataclass, replace
from fnmatch import fnmatch
from typing import Any

from .discovery import Snapshot, entity_has_key, part_ids

UNAVAILABLE_STATES = {"unavailable", "unknown", ""}

# Factor to the canonical unit (W, Wh, %, km)
UNIT_FACTORS: dict[str, tuple[str, float]] = {
    # Car integrations report range and odometer in miles in some regions
    "km": ("km", 1),
    "mi": ("km", 1.609344),
    "W": ("W", 1),
    "kW": ("W", 1_000),
    "MW": ("W", 1_000_000),
    "Wh": ("Wh", 1),
    "kWh": ("Wh", 1_000),
    "MWh": ("Wh", 1_000_000),
    "%": ("%", 1),
}

# Sunflow conventions: battery + = charge, grid + = import
CANONICAL_SIGNS = {"charge_positive", "import_positive"}


@dataclass(frozen=True, kw_only=True)
class RoleValue:
    """A role bound to an entity with its raw and normalized value."""

    role: str
    key: str
    entity_id: str | None
    raw_state: str | None
    raw_unit: str | None
    value: float | None
    unit: str | None
    optional: bool
    sign: str | None = None
    profile_entity_id: str | None = None
    profile_sign: str | None = None
    # Decimals Home Assistant shows for the entity (user setting, else the integration's)
    precision: int | None = None
    # The role subtracted from this one (e.g. export from import), when it applies
    minus_role: str | None = None

    @property
    def display(self) -> dict[str, Any]:
        """Unit and decimals to show the value like the entity does in Home Assistant."""
        return {"unit": self.raw_unit, "precision": self.precision}

    @property
    def missing(self) -> bool:
        """Return True if no entity was found for the role."""
        return self.entity_id is None


def device_entities(snapshot: Snapshot, device_id: str) -> list[dict[str, Any]]:
    """Return enabled entities of a device and of its parts, the device's own first.

    A peer below it (second inverter of a cascade) is a device of its own: its entities
    must not fill roles or receive writes of this one.
    """
    parts = part_ids(snapshot, device_id)
    order = {device_id: 0} | dict.fromkeys(parts, 1)
    found = [e for e in snapshot.entities if e.get("device_id") in order and not e.get("disabled_by")]
    # Stable: equal unique_id lengths (the same key on parent and part) resolve to the parent
    return sorted(found, key=lambda e: order[e["device_id"]])


def role_domains(spec: dict[str, Any]) -> tuple[str, ...]:
    """The entity domains a role accepts (its field domain, one or a list); empty: any."""
    domain = spec.get("domain")
    if isinstance(domain, str):
        return (domain,)
    return tuple(domain or ())


def _beside(anchor: str, key: str, matches: list[dict[str, Any]], entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The matches whose unique id starts like that of the one entity carrying anchor; none when several carry it."""
    anchors = [uid for e in entities if entity_has_key(e, anchor) and (uid := e.get("unique_id") or "").endswith(anchor)]
    if len(anchors) != 1:
        return []
    return [e for e in matches if e.get("unique_id") == anchors[0].removesuffix(anchor) + key]


def bind_roles(profile: dict[str, Any], entities: list[dict[str, Any]]) -> dict[str, str | None]:
    """Return role -> entity_id; parent device entities win over sub-devices."""
    bindings: dict[str, str | None] = {}
    for role, spec in profile["roles"].items():
        matches = [e for e in entities if entity_has_key(e, spec["key"])]
        # The same key as sensor and switch (e.g. Zaptec's operation mode): the role names its domain
        if domains := role_domains(spec):
            matches = [e for e in matches if e["entity_id"].split(".", 1)[0] in domains]
        if beside := spec.get("beside"):
            matches = _beside(beside, spec["key"], matches, entities)
        # Prefer the shortest unique_id: "sofar_battery_power_total" over "sofar_battery_1_battery_power_total"
        # A numbered key ("M[0-9]_ac_power") takes the first number, whichever was registered first
        numbered = "[" in spec["key"]
        matches.sort(key=lambda e: (len(e.get("unique_id") or ""), (e.get("unique_id") or "") if numbered else ""))
        bindings[role] = matches[0]["entity_id"] if matches else None
    return bindings


def device_fits(spec: dict[str, Any], device: dict[str, Any], entities: list[dict[str, Any]]) -> bool:
    """A further device of a profile (devices: name -> spec): model glob, manufacturer and keys its entities
    must carry, each where given. Keys tell the bus devices of a shared config entry apart (MQTT: ebusd next
    to Zigbee2MQTT) when their models say little."""
    if "model" in spec and not fnmatch(device.get("model") or "", spec["model"]):
        return False
    if "manufacturer" in spec and device.get("manufacturer") != spec["manufacturer"]:
        return False
    return all(any(entity_has_key(e, key) for e in entities) for key in spec.get("requires") or [])


def named_devices(profile: dict[str, Any], snapshot: Snapshot, device_id: str) -> dict[str, str | None]:
    """The further devices a profile names (devices: name -> spec) -> Home Assistant device id: the one other
    device of the same config entry that fits the spec (device_fits); None without or with several."""
    own = next((d for d in snapshot.devices if d["id"] == device_id), None)
    entries = set((own or {}).get("config_entries") or [])
    result: dict[str, str | None] = {}
    for name, spec in (profile.get("devices") or {}).items():
        found = [
            d["id"]
            for d in snapshot.devices
            if d["id"] != device_id and entries & set(d.get("config_entries") or [])
            and device_fits(spec, d, device_entities(snapshot, d["id"]))
        ]
        result[name] = found[0] if len(found) == 1 else None
    return result


def _source_bus(spec: dict[str, Any], snapshot: Snapshot, entities: list[dict[str, Any]]) -> str | None:
    """The bus a role's source attribute names (e.g. flow_source of the values of the water side)."""
    attribute = spec["attribute"]
    for entity in entities:
        value = ((snapshot.states.get(entity["entity_id"]) or {}).get("attributes") or {}).get(attribute)
        if isinstance(value, str):
            return value
    return None


def bind_device_roles(
    profile: dict[str, Any], snapshot: Snapshot, device_id: str
) -> tuple[dict[str, str | None], dict[str, str | None]]:
    """Role -> entity_id and role -> the device it is read from.

    A role names one of the profile's further devices with device, else it is the device's own. With
    source the device chooses where the role is measured: the attribute of an entity of source.device names
    a bus; a bus listed in source.buses gives the device and key to read instead.
    """
    named = named_devices(profile, snapshot, device_id)
    groups: dict[str | None, list[dict[str, Any]]] = {None: device_entities(snapshot, device_id)}
    for name, other in named.items():
        groups[name] = device_entities(snapshot, other) if other else []
    bindings: dict[str, str | None] = {}
    devices: dict[str, str | None] = {}
    for role, spec in profile["roles"].items():
        where, key = spec.get("device"), spec["key"]
        if source := spec.get("source"):
            bus = _source_bus(source, snapshot, groups.get(source["device"], []))
            if (alternative := (source.get("buses") or {}).get(bus or "")) is not None:
                where, key = alternative.get("device", where), alternative.get("key", key)
        bound = bind_roles({"roles": {role: {**spec, "key": key}}}, groups.get(where, []))
        bindings[role] = bound[role]
        devices[role] = device_id if where is None else named.get(where)
    return bindings, devices


def normalize(
    raw_state: str | None, raw_unit: str | None, sign: str | None
) -> tuple[float | None, str | None]:
    """Convert a state to the canonical unit and sign convention."""
    if raw_state is None or raw_state in UNAVAILABLE_STATES:
        return None, None
    try:
        number = float(raw_state)
    except ValueError:
        return None, raw_unit
    unit, factor = UNIT_FACTORS.get(raw_unit or "", (raw_unit, 1))
    value = number * factor
    if sign is not None and sign not in CANONICAL_SIGNS:
        value = -value
    return value, unit


@dataclass(frozen=True, kw_only=True)
class Balance:
    """Load computed from the energy flows compared to the reported load."""

    method: str
    computed_load: float
    reported_load: float
    deviation: float
    plausible: bool


def check_balance(
    values: list[RoleValue], tolerance: float = 0.1, min_abs: float = 100
) -> Balance | None:
    """Compare the load computed from the energy flows with the reported load.

    AC method: load = grid + inverter AC output + pv_ext.
    DC method (no inverter output available): load = grid + pv + pv_ext - battery;
    it ignores conversion losses, so it gets a larger absolute floor.
    Returns None when a needed value is not available.
    """
    by_role = {v.role: v.value for v in values}
    if by_role.get("grid_power") is None or by_role.get("load_power") is None:
        return None
    pv_ext = by_role.get("pv_ext_power") or 0
    if by_role.get("inverter_power") is not None:
        method = "ac"
        computed = by_role["grid_power"] + by_role["inverter_power"] + pv_ext
    elif by_role.get("pv_power") is not None:
        method = "dc"
        computed = (
            by_role["grid_power"]
            + by_role["pv_power"]
            + pv_ext
            - (by_role.get("battery_power") or 0)
        )
        min_abs = max(min_abs, 500)
    else:
        return None
    reported = by_role["load_power"]
    deviation = computed - reported
    # Absolute floor so readings near zero do not fail on rounding
    allowed = max(abs(reported) * tolerance, min_abs)
    return Balance(
        method=method,
        computed_load=computed,
        reported_load=reported,
        deviation=deviation,
        plausible=abs(deviation) <= allowed,
    )


# A composite PV power whose parts nearly cancel (DC side of a hybrid minus what its battery
# takes) is conversion loss, not PV: e.g. charging from the grid at night leaves about 2 %
CANCEL_SHARE = 0.03
# Below this the sun gives no PV (HA's sun.sun; sunrise is at -0.833 degrees)
NIGHT_ELEVATION = -1.0


def _night(snapshot: Snapshot) -> bool:
    """Whether the sun is down, by Home Assistant's sun entity; False where it is missing."""
    sun = snapshot.states.get("sun.sun")
    if sun is None:
        return False
    elevation = sun.get("attributes", {}).get("elevation")
    if isinstance(elevation, int | float):
        return elevation < NIGHT_ELEVATION
    return sun.get("state") == "below_horizon"


def _no_pv(parts: list[float], snapshot: Snapshot) -> bool:
    """Whether a positive composite PV power is none: at night, or parts of opposite sign that nearly cancel."""
    if _night(snapshot):
        return True
    opposite = any(part > 0 for part in parts) and any(part < 0 for part in parts)
    return opposite and sum(parts) < CANCEL_SHARE * max(abs(part) for part in parts)


def _fine_value(
    spec: dict[str, Any],
    entities: list[dict[str, Any]],
    snapshot: Snapshot,
    sign: str | None,
    unit: str | None,
) -> tuple[list[float], str | None]:
    """The finer entities' values that can be read (empty if none can) and one of them."""
    parts = []
    first = None
    for key in spec["fine_keys"]:
        # The shortest unique_id, as for roles: "sn_dc_power" rather than "sn_battery_1_dc_power"
        entity = min((e for e in entities if entity_has_key(e, key)), key=lambda e: len(e.get("unique_id") or ""), default=None)
        state = snapshot.states.get(entity["entity_id"]) if entity else None
        if state is None:
            continue
        part, part_unit = normalize(state["state"], state["attributes"].get("unit_of_measurement") or spec.get("unit"), sign)
        if part is not None and part_unit == unit:
            parts.append(part)
            first = first or entity["entity_id"]
    return parts, first


def display_precision(entry: dict[str, Any] | None) -> int | None:
    """Decimals of a sensor as Home Assistant displays it."""
    if not entry:
        return None
    options = (entry.get("options") or {}).get("sensor") or {}
    precision = options.get("display_precision")
    return precision if precision is not None else options.get("suggested_display_precision")


def preview(
    profile: dict[str, Any],
    snapshot: Snapshot,
    device_id: str,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> list[RoleValue]:
    """Return the current normalized value of every role of a device.

    Overrides (advanced mode) replace entity, unit or sign of a role.
    """
    overrides = overrides or {}
    entities = device_entities(snapshot, device_id)
    bindings = bind_device_roles(profile, snapshot, device_id)[0] if profile.get("devices") else bind_roles(profile, entities)
    registry = {e["entity_id"]: e for e in snapshot.entities}
    result: list[RoleValue] = []
    for role, spec in profile["roles"].items():
        override = {k: v for k, v in overrides.get(role, {}).items() if v is not None}
        entity_id = override.get("entity_id", bindings[role])
        sign = override.get("sign", spec.get("sign"))
        state = snapshot.states.get(entity_id) if entity_id else None
        raw_state = state["state"] if state else None
        if spec.get("off_states") and raw_state is not None and raw_state not in UNAVAILABLE_STATES:
            # Known by its one "off" state (e.g. a car's charging state "connect_cable": not plugged in)
            raw_state = "off" if raw_state.lower() in {s.lower() for s in spec["off_states"]} else "on"
        elif spec.get("on_states") and raw_state is not None and raw_state not in UNAVAILABLE_STATES:
            # A text status read as on/off (e.g. the car status of an older wallbox)
            raw_state = "on" if raw_state.lower() in {s.lower() for s in spec["on_states"]} else "off"
        raw_unit = override.get("unit") or (
            state["attributes"].get("unit_of_measurement") if state else None
        ) or spec.get("unit")
        value, unit = normalize(raw_state, raw_unit, sign)
        precision = display_precision(registry.get(entity_id) if entity_id else None)
        if "entity_id" not in override and spec.get("fine_keys"):
            parts, fine_entity = _fine_value(spec, entities, snapshot, sign, unit)
            if parts:
                # The finer entities also set how precisely the value can be shown
                value, precision = sum(parts), display_precision(registry.get(fine_entity))
                if role.startswith("pv") and value > 0 and _no_pv(parts, snapshot):
                    value = 0.0
        result.append(
            RoleValue(
                role=role,
                key=spec["key"],
                entity_id=entity_id,
                raw_state=raw_state,
                raw_unit=raw_unit,
                value=value,
                unit=unit,
                optional=spec.get("optional", False),
                sign=sign,
                profile_entity_id=bindings[role],
                profile_sign=spec.get("sign"),
                precision=precision,
            )
        )
    return _subtract(profile, result, overrides)


def _subtract(profile: dict[str, Any], values: list[RoleValue], overrides: dict[str, dict[str, Any]]) -> list[RoleValue]:
    """Roles measured by two sensors (e.g. grid import and export): this one minus the other.

    A sensor chosen for the role alone is taken as already signed: nothing is subtracted.
    """
    by_role = {v.role: v for v in values}
    result = []
    for value in values:
        minus = profile["roles"][value.role].get("minus")
        other = by_role.get(minus) if minus else None
        chosen = overrides.get(value.role, {}).get("entity_id") is not None
        if other is None or other.entity_id is None or (chosen and overrides.get(minus, {}).get("entity_id") is None):
            result.append(value)
            continue
        difference = None
        if value.value is not None and other.value is not None and other.unit == value.unit:
            difference = value.value - other.value
        result.append(replace(value, value=difference, minus_role=minus))
    return result
