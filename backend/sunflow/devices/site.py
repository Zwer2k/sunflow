"""Device parameters and the site-wide view across configured devices."""

from dataclasses import dataclass, field
from typing import Any

from sunflow.config.models import DeviceConfig, MeasuredBy, SunflowConfig
from sunflow.i18n import t

from .discovery import Snapshot, entity_has_key, part_ids
from .resolver import (
    UNIT_FACTORS,
    Balance,
    RoleValue,
    check_balance,
    device_entities,
    preview,
)

# Roles that carry a plant's AC output, in order of preference
PV_OUTPUT_ROLES = ("ac_power", "pv_power")


def battery_module_ids(snapshot: Snapshot, device: DeviceConfig, chosen: list[str] | None = None) -> list[str]:
    """HA devices of the battery modules: chosen in the setup, else the inverter's sub-devices."""
    if chosen is not None:
        return list(chosen)
    # Not a second inverter below it (cascade): its P_max would count for this one
    return part_ids(snapshot, device.ha_device_id)


def _battery_entities(snapshot: Snapshot, device: DeviceConfig, modules: list[str] | None) -> list[dict[str, Any]]:
    ids = {device.ha_device_id, *battery_module_ids(snapshot, device, modules)}
    return [e for e in snapshot.entities if e.get("device_id") in ids and not e.get("disabled_by")]


def derive_parameter(
    spec: dict[str, Any],
    snapshot: Snapshot,
    ha_device_id: str,
    device: DeviceConfig | None = None,
    modules: list[str] | None = None,
) -> float | None:
    """Suggest a parameter value from sensors as defined by the profile (over the battery modules)."""
    derive = spec.get("derive")
    if derive is None:
        return None
    total = 0.0
    found = False
    entities = _battery_entities(snapshot, device, modules) if device is not None else device_entities(snapshot, ha_device_id)
    for entity in entities:
        if not entity_has_key(entity, derive["sum_key"]):
            continue
        try:
            state = snapshot.states[entity["entity_id"]]
            value = float(state["state"])
        except KeyError, TypeError, ValueError:
            continue
        # Shown in kWh (e.g. a suggested unit) but asked for in Wh
        canonical, factor = UNIT_FACTORS.get(state.get("attributes", {}).get("unit_of_measurement") or "", (None, 1))
        total += value * factor if canonical == spec["unit"] else value
        found = True
    return round(total * derive.get("factor", 1)) if found else None


def device_kind(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None) -> str | None:
    """Return "heater" or "vehicle" for loadpoints (a temperature as SoC means heater), "heater" for heating own consumers.
    Without a snapshot (Home Assistant is away) only what the user chose."""
    if "load" in profile["capabilities"]:
        return "heater" if device.kind == "heater" else None
    if "loadpoint" not in profile["capabilities"]:
        return None
    if device.kind is not None or snapshot is None:
        return device.kind
    roles = {r.role: r for r in preview(profile, snapshot, device.ha_device_id)}
    soc = roles.get("vehicle_soc")
    return "heater" if soc is not None and soc.raw_unit in ("°C", "°F", "K") else "vehicle"


# Groups of devices in the UI, in this order
CATEGORIES = ("inverter", "battery", "meter", "wallbox", "heat", "load")


def device_category(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None) -> str:
    """Inverter, battery, meter, wallbox, heat or load."""
    capabilities = profile["capabilities"]
    if "loadpoint" in capabilities or "ev_charger" in capabilities:
        return "heat" if device_kind(profile, device, snapshot) == "heater" else "wallbox"
    if "pv" in capabilities:
        return "inverter"
    if "battery" in capabilities:
        return "battery"
    if "grid_meter" in capabilities or "load_meter" in capabilities:
        return "meter"
    return "heat" if "heat_pump" in capabilities or device.kind == "heater" else "load"


# A measured value counts within this range of the one the device reports: further off, the device
# changed (a module added) or the measurement went wrong. An old battery keeps about 70 %
MEASURED_RANGE = (0.7, 1.15)


def _measured(device: DeviceConfig, name: str, reported: float | None) -> float | None:
    """The value Sunflow measured for a parameter the device reports or the user enters, if it is plausible."""
    value = device.learned.get(name)
    if value is None or not reported:
        return value
    low, high = MEASURED_RANGE
    return value if low * reported <= value <= high * reported else None


def writes_min_soc(profile: dict[str, Any]) -> bool:
    """Sunflow sets the battery's own minimum: what is entered replaces the value in the device."""
    steps = profile.get("battery_control", {})
    return any("min_soc" in str(step) for action in ("auto", "release") for step in steps.get(action, []))


def device_parameters(
    profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot, modules: list[str] | None = None
) -> list[dict[str, Any]]:
    """Return the profile parameters for this device with stored, derived and default value.

    A measured value (the capacity of a battery) goes before the one the device reports.
    """
    kind = device_kind(profile, device, snapshot)
    result = []
    for name, spec in profile.get("parameters", {}).items():
        if "kind" in spec and spec["kind"] != kind:
            continue
        reported = derive_parameter(spec, snapshot, device.ha_device_id, device, modules)
        measured = device.learned.get(name) if "learn" in spec else _measured(device, name, reported)
        derived = measured if measured is not None else reported
        stored = device.parameters.get(name)
        default = spec.get("default")
        result.append(
            {
                "name": name,
                "unit": spec["unit"],
                "min": spec.get("min"),
                "max": spec.get("max"),
                "advanced": spec.get("advanced", False),
                "stored": stored,
                "derived": derived,
                "learned": "learn" in spec or measured is not None,
                "written": name == "min_soc" and writes_min_soc(profile),
                "reported": reported,
                "default": default,
                "effective": next(
                    (v for v in (stored, derived, default) if v is not None), None
                ),
            }
        )
    return result


@dataclass(kw_only=True)
class CrossCheck:
    """Output of one device compared with another device's measurement of it."""

    device_id: str
    measured_by: str
    role: str
    own_value: float | None
    measured_value: float | None
    deviation: float | None
    plausible: bool | None


@dataclass(kw_only=True)
class DeviceStatus:
    """Live roles and balance of one configured device."""

    device_id: str
    name: str
    profile: str
    capabilities: list[str]
    roles: list[RoleValue]
    balance: Balance | None
    pv_output: float | None


@dataclass(kw_only=True)
class SiteStatus:
    """Site-wide view: devices, cross checks and the PV total."""

    devices: list[DeviceStatus] = field(default_factory=list)
    cross_checks: list[CrossCheck] = field(default_factory=list)
    pv_total: float | None = None
    hints: list[str] = field(default_factory=list)


def pv_output_roles(capabilities: list[str]) -> tuple[str, ...]:
    """Roles giving a plant's PV, best first: a hybrid's AC output also holds what its battery gives or takes."""
    return ("pv_power", "ac_power") if "battery" in capabilities else PV_OUTPUT_ROLES


def pv_output(roles: list[RoleValue], capabilities: list[str] | None = None) -> float | None:
    """Return the PV output of a plant from its roles (the AC output of a PV-only inverter)."""
    by_role = {r.role: r.value for r in roles}
    return next((by_role[r] for r in pv_output_roles(capabilities or []) if by_role.get(r) is not None), None)


# Measured quantities the user can assign to a device; a device qualifies when its
# profile has one of the roles
MEASUREMENTS: dict[str, tuple[str, ...]] = {
    "grid": ("grid_power", "grid_import_energy", "grid_export_energy"),
    "load": ("load_power", "load_energy"),
}


def measurement_candidates(
    devices: list[DeviceConfig], profiles: dict[str, dict[str, Any]], quantity: str
) -> list[DeviceConfig]:
    """Devices whose profile can measure the quantity, best automatic choice first."""
    roles = MEASUREMENTS[quantity]
    candidates = [d for d in devices if any(r in profiles[d.profile]["roles"] for r in roles)]
    # A dedicated meter (e.g. at the utility meter) is more exact than an inverter's own measurement
    return sorted(candidates, key=lambda d: bool({"pv", "battery"} & set(profiles[d.profile]["capabilities"])))


def measurement_device(
    config: SunflowConfig, profiles: dict[str, dict[str, Any]], quantity: str, snapshot: Snapshot | None = None
) -> DeviceConfig | None:
    """The device chosen for a quantity, or the automatic choice.

    With a snapshot the automatic choice takes a device that has an entity for it before one whose profile only
    could: of several inverters often only one has the meter.
    """
    candidates = measurement_candidates(config.devices, profiles, quantity)
    chosen = config.measurement_sources.get(quantity)
    if (device := next((d for d in candidates if d.id == chosen), None)) is not None:
        return device
    if snapshot is not None and len(candidates) > 1:
        measuring = (d for d in candidates if _has_entity_for(d, profiles[d.profile], snapshot, quantity))
        return next(measuring, candidates[0])
    return candidates[0] if candidates else None


# Chosen instead of a device: the house load from PV, grid and battery
BALANCE = "balance"


def measures_grid_power(config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot | None) -> bool:
    """Whether the grid power is known, without which the balance gives no house load."""
    device = measurement_device(config, profiles, "grid", snapshot)
    if device is None or snapshot is None:
        return device is not None
    values = preview(
        profiles[device.profile], snapshot, device.ha_device_id, {r: o.model_dump() for r, o in device.role_overrides.items()}
    )
    return any(v.role == "grid_power" and v.entity_id for v in values)


def other_plants(config: SunflowConfig, profiles: dict[str, dict[str, Any]], device: DeviceConfig) -> list[DeviceConfig]:
    """The plants besides an inverter; none for a meter, which sees the whole house."""
    plant = {"pv", "battery"}
    if not plant & set(profiles[device.profile]["capabilities"]):
        return []
    return [d for d in config.devices if d.id != device.id and plant & set(profiles[d.profile]["capabilities"])]


def unmeasured_plants(config: SunflowConfig, profiles: dict[str, dict[str, Any]], device: DeviceConfig) -> list[DeviceConfig]:
    """Other plants an inverter does not see: what they feed in is missing in the house load it reports."""
    return [
        other for other in other_plants(config, profiles, device)
        if (link := config.measured_by.get(other.id)) is None or link.device_id != device.id
    ]


def added_plants(
    config: SunflowConfig, profiles: dict[str, dict[str, Any]], device: DeviceConfig | None
) -> tuple[list[DeviceConfig], list[str]]:
    """Plants added to the house load of the inverter the user chose, and its roles already holding some of them.

    Those roles are subtracted, so a plant counts once whether or not its measurement works. One role measures
    all its plants together: adding one of them adds the others too.
    """
    if device is None or config.measurement_sources.get("load") != device.id:
        return [], []
    links = {d: link.role for d, link in config.measured_by.items() if link.device_id == device.id}
    others = other_plants(config, profiles, device)
    roles = list(dict.fromkeys(links[d.id] for d in others if d.id in config.load_plants and d.id in links))
    return [d for d in others if d.id in config.load_plants or links.get(d.id) in roles], roles


def house_load_device(
    config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot | None = None
) -> DeviceConfig | None:
    """The device giving the house load; None: nothing does, or it is calculated from the balance.

    Calculated when the user chose it, or by itself when the inverter reporting it does not see every plant.
    """
    device = measurement_device(config, profiles, "load", snapshot)
    chosen = config.measurement_sources.get("load")
    if device is None or device.id == chosen or not measures_grid_power(config, profiles, snapshot):
        return device
    return None if chosen == BALANCE or unmeasured_plants(config, profiles, device) else device


def _has_entity_for(device: DeviceConfig, profile: dict[str, Any], snapshot: Snapshot, quantity: str) -> bool:
    values = preview(profile, snapshot, device.ha_device_id, {r: o.model_dump() for r, o in device.role_overrides.items()})
    return any(v.role in MEASUREMENTS[quantity] and v.entity_id for v in values)


def site_status(
    devices: list[DeviceConfig],
    profiles: dict[str, dict[str, Any]],
    snapshot: Snapshot,
    tolerance: float = 0.2,
    min_abs: float = 150,
    measured_by: dict[str, MeasuredBy] | None = None,
) -> SiteStatus:
    """Build the site view; PV measured by another device is counted once."""
    site = SiteStatus()
    by_id: dict[str, DeviceStatus] = {}
    for device in devices:
        profile = profiles[device.profile]
        roles = preview(
            profile,
            snapshot,
            device.ha_device_id,
            {r: o.model_dump() for r, o in device.role_overrides.items()},
        )
        status = DeviceStatus(
            device_id=device.id,
            name=device.name,
            profile=device.profile,
            capabilities=profile["capabilities"],
            roles=roles,
            balance=check_balance(roles),
            pv_output=pv_output(roles, profile["capabilities"]) if "pv" in profile["capabilities"] else None,
        )
        site.devices.append(status)
        by_id[device.id] = status

    measured_roles: set[tuple[str, str]] = set()
    for device in devices:
        if (link := (measured_by or {}).get(device.id)) is None:
            continue
        own = by_id[device.id].pv_output
        other = by_id.get(link.device_id)
        measured = (
            next(
                (r.value for r in other.roles if r.role == link.role),
                None,
            )
            if other
            else None
        )
        measured_roles.add((link.device_id, link.role))
        deviation = own - measured if own is not None and measured is not None else None
        site.cross_checks.append(
            CrossCheck(
                device_id=device.id,
                measured_by=link.device_id,
                role=link.role,
                own_value=own,
                measured_value=measured,
                deviation=deviation,
                plausible=None
                if deviation is None
                else abs(deviation) <= max(abs(own or 0) * tolerance, min_abs),
            )
        )

    for status in site.devices:
        # Only hint when external PV is actually producing; idle pv_ext reads ~0
        has_pv_ext = any(
            r.role == "pv_ext_power" and r.value is not None and abs(r.value) > 50
            for r in status.roles
        )
        if has_pv_ext and (status.device_id, "pv_ext_power") not in measured_roles:
            site.hints.append(t("{name} misst eine externe PV-Anlage, die noch keinem Gerät zugeordnet ist.", name=status.name))

    outputs = [s.pv_output for s in site.devices if s.pv_output is not None]
    site.pv_total = sum(outputs) if outputs else None
    return site


MAX_STRINGS = 8
# The whole PV input next to measured strings, kept for planes assigned before the strings were known
WHOLE_INDEX = 0


def pv_strings(roles: dict[str, Any], whole: bool = False) -> list[dict[str, Any]]:
    """DC power per string: measured, or voltage times current; missing values count as 0 W (marked "missing").

    whole: a device without string values has its PV input as one string (marked "whole"),
    for optimizers and forecast planes to hang on.
    """
    strings = []
    for index in range(1, MAX_STRINGS + 1):
        # A role without entity means the device has no such string
        power, voltage, current = (
            role if (role := roles.get(f"pv{index}_{kind}")) is not None and role.entity_id else None
            for kind in ("power", "voltage", "current")
        )
        if power is None and (voltage is None or current is None):
            continue
        if power is not None:
            value = power.value
        else:
            value = voltage.value * current.value if voltage.value is not None and current.value is not None else None
        strings.append(
            {
                "index": index,
                "name": f"String {index}",
                "power_w": max(value or 0.0, 0.0),
                "display": power.display if power is not None else {"unit": "W", "precision": 0},
            }
            | ({"missing": True} if value is None else {})
        )
    if whole and not strings and (total := whole_input(roles, 1)) is not None:
        strings.append(total)
    return strings


def whole_input(roles: dict[str, Any], index: int = WHOLE_INDEX) -> dict[str, Any] | None:
    """The whole PV input in the form of a string; None without one."""
    if (pv := roles.get("pv_power")) is None or not pv.entity_id:
        return None
    return {
        "index": index, "name": t("Gesamte PV"), "power_w": max(pv.value or 0.0, 0.0), "display": pv.display, "whole": True,
    } | ({"missing": True} if pv.value is None else {})


def whole_chosen(config: SunflowConfig, device_id: str) -> bool:
    """A forecast plane is measured by the whole PV input of a device that also has strings."""
    return any(f"{device_id}:{WHOLE_INDEX}" in plane.strings for plane in config.forecast_planes)


def string_powers(
    config: SunflowConfig, profiles: dict[str, Any], snapshot: Any, missing: set[str] | None = None
) -> dict[str, float]:
    """DC power per PV string of all plants, keyed "<device id>:<string>"; missing collects those without a value (0 W)."""
    result = {}
    for device in config.devices:
        profile = profiles[device.profile]
        if "pv" not in profile["capabilities"]:
            continue
        roles = {
            r.role: r
            for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
        }
        strings = pv_strings(roles, whole=True)
        if whole_chosen(config, device.id) and (total := whole_input(roles)) is not None:
            strings.append(total)
        for string in strings:
            key = f"{device.id}:{string['index']}"
            result[key] = string["power_w"]
            if missing is not None and string.get("missing"):
                missing.add(key)
    return result
