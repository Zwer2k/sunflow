"""Configured devices: discovery preview, entities, parameters, batteries, categories."""

from dataclasses import asdict
import logging
import re
from typing import Any, Literal
import uuid

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, Field, FiniteFloat

from sunflow.analysis.capacity import capacity_history
from sunflow.analysis.efficiency import (
    EfficiencyEstimate,
    estimate_from_counters,
    estimate_from_history,
)
from sunflow.config.models import (
    BatteryCost,
    ChargerSettings,
    DeviceConfig,
    FeedIn,
    FlexSettings,
    HeatPumpSettings,
    MeasuredBy,
    RoleOverride,
    SunflowConfig,
)
from sunflow.config.store import ConfigStore
from sunflow.control.controller import PlanController
from sunflow.devices.discovery import Snapshot, discover, entity_has_key
from sunflow.devices.executor import ActionResult, ExecutorError, plan_action
from sunflow.devices.heat_pump import PHASES
from sunflow.devices.resolver import (
    CANONICAL_SIGNS,
    check_balance,
    device_entities,
    preview,
)
from sunflow.devices.site import (
    battery_module_ids,
    derive_parameter,
    device_category,
    device_parameters,
)
from sunflow.ha import HAError
from sunflow.i18n import N_, t

from .common import _configured_device, _library, _local_tz, _replan, _snapshot, display_name

_LOGGER = logging.getLogger(__name__)

router = APIRouter()


class AddDevice(BaseModel):
    """Request body to add a discovered device."""

    ha_device_id: str
    profile: str | None = None
    role_overrides: dict[str, RoleOverride] = {}


class PreviewRequest(BaseModel):
    """Preview with unsaved role overrides."""

    profile: str | None = None
    role_overrides: dict[str, RoleOverride] = {}


@router.get("/devices/{device_id}/entities")
async def device_entity_list(request: Request, device_id: str, others: bool = False) -> list[dict[str, Any]]:
    """Return the entities of a device and its sub-devices for manual mapping.

    others: also every other sensor (e.g. a template sensor of the house load), after the device's own.
    """
    snapshot = await _snapshot(request)
    own = device_entities(snapshot, device_id)
    own_ids = {e["entity_id"] for e in own}
    rest = [
        e for e in snapshot.entities
        if others and e["entity_id"] not in own_ids and e["entity_id"].startswith("sensor.") and not e.get("disabled_by")
    ]

    def listed(entity: dict[str, Any], is_own: bool) -> dict[str, Any]:
        state = snapshot.states.get(entity["entity_id"], {})
        attributes = state.get("attributes", {})
        return {
            "entity_id": entity["entity_id"],
            "name": attributes.get("friendly_name") or entity["entity_id"],
            "state": state.get("state"),
            "unit": attributes.get("unit_of_measurement"),
            "device_class": attributes.get("device_class"),
            "own": is_own,
        }

    return [
        *sorted((listed(e, True) for e in own), key=lambda e: e["entity_id"]),
        *sorted((listed(e, False) for e in rest), key=lambda e: e["entity_id"]),
    ]


@router.get("/devices/{device_id}/preview")
async def device_preview(
    request: Request, device_id: str, profile: str | None = None
) -> dict[str, Any]:
    """Return the live, normalized role values of a Home Assistant device.

    Without a profile parameter the profile found by discovery is used.
    Role overrides of a configured device are applied.
    """
    configured = next(
        (
            d
            for d in request.app.state.store.load().devices
            if d.ha_device_id == device_id
        ),
        None,
    )
    overrides = configured.role_overrides if configured else {}
    return await _preview(request, device_id, profile, overrides)


@router.post("/devices/{device_id}/preview")
async def device_preview_with_overrides(
    request: Request, device_id: str, body: PreviewRequest
) -> dict[str, Any]:
    """Return the preview with unsaved role overrides (advanced mode)."""
    return await _preview(request, device_id, body.profile, body.role_overrides)


async def _preview(
    request: Request,
    device_id: str,
    profile: str | None,
    overrides: dict[str, RoleOverride],
) -> dict[str, Any]:
    library = _library(request)
    snapshot = await _snapshot(request)

    if profile is None:
        devices = {
            d.device_id: d for i in discover(snapshot, library) for d in i.devices
        }
        if device_id not in devices:
            raise HTTPException(status_code=404, detail="Device not found")
        profile = devices[device_id].profile
        if profile is None:
            raise HTTPException(status_code=422, detail="No matching profile")
    if profile not in library.profiles:
        raise HTTPException(status_code=404, detail=f"Unknown profile {profile}")

    roles = preview(
        library.profiles[profile],
        snapshot,
        device_id,
        {role: o.model_dump() for role, o in overrides.items()},
    )
    balance = check_balance(roles)
    # A role whose entity is disabled in Home Assistant is enabled when the device is taken over
    specs = library.profiles[profile]["roles"]
    disabled = [e for e in snapshot.entities if e.get("device_id") == device_id and e.get("disabled_by")]

    def enabled_later(role: Any) -> str | None:
        if not role.missing or "key" not in specs.get(role.role, {}):
            return None
        return next((e["entity_id"] for e in disabled if entity_has_key(e, specs[role.role]["key"])), None)

    later = {r.role: entity_id for r in roles if (entity_id := enabled_later(r))}
    return {
        "device_id": device_id,
        "profile": profile,
        "complete": not any(r.missing and not r.optional and r.role not in later for r in roles),
        "roles": [asdict(r) | {"missing": r.missing and r.role not in later, "enabled_later": later.get(r.role)} for r in roles],
        "balance": asdict(balance) if balance else None,
    }


@router.get("/config")
async def get_config(request: Request) -> dict[str, Any]:
    """Return the stored configuration."""
    return request.app.state.store.load().model_dump(mode="json")


@router.post("/config/devices")
async def add_device(request: Request, body: AddDevice) -> dict[str, Any]:
    """Add a discovered device to the configuration."""
    library = _library(request)
    store: ConfigStore = request.app.state.store
    snapshot = await _snapshot(request)
    # Load after the await: a parallel add in the meantime must not be overwritten
    config = store.load()
    if any(d.ha_device_id == body.ha_device_id for d in [*config.devices, *config.disabled_devices]):
        raise HTTPException(status_code=409, detail="Device already configured")
    found = {d.device_id: d for i in discover(snapshot, library) for d in i.devices}
    if (discovered := found.get(body.ha_device_id)) is None:
        raise HTTPException(status_code=404, detail="Device not found")
    profile_id = body.profile or discovered.profile
    if profile_id not in library.profiles:
        raise HTTPException(status_code=422, detail="No matching profile")

    device = DeviceConfig(
        ha_device_id=body.ha_device_id,
        profile=profile_id,
        profile_version=library.profiles[profile_id]["version"],
        name=display_name(discovered, library.profiles[profile_id]),
        role_overrides=body.role_overrides,
    )
    profile = library.profiles[profile_id]
    if "loadpoint" in profile["capabilities"]:
        # Fixed on adding while the "SoC" is readable, so the category does not depend on it later
        roles = {r.role: r for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in body.role_overrides.items()})}
        if (soc := roles.get("vehicle_soc")) is not None and soc.raw_unit:
            device.kind = "heater" if soc.raw_unit in ("°C", "°F", "K") else "vehicle"
    config.devices.append(device)
    store.save(config)
    # Control entities many integrations disable by default; Home Assistant reloads the integration
    # by itself shortly after they are enabled
    enabled = []
    for entity_id in discovered.disabled_entities:
        try:
            await request.app.state.ha.command("config/entity_registry/update", entity_id=entity_id, disabled_by=None)
        except HAError as err:
            _LOGGER.warning("Could not enable %s: %s", entity_id, err)
        else:
            enabled.append(entity_id)
    _replan(request)
    return device.model_dump() | {"enabled_entities": enabled}


class ManualDevice(BaseModel):
    """A consumer added by hand: switched (Shelly …), in power steps (select or number), by power or current (number) or only measured."""

    name: str
    type: Literal[
        "switch", "stepped", "level_number", "setpoint", "current", "meter", "heat_pump", "relays", "grid_meter", "load_meter"
    ] = "switch"
    switch_entity: str | None = None
    level_entity: str | None = None
    current_entity: str | None = None
    power_entity: str | None = None
    energy_entity: str | None = None
    # A heating rod in a tank: temperature, volume, and it counts as "heat"
    kind: Literal["load", "heater"] = "load"
    temperature_entity: str | None = None
    tank_l: FiniteFloat | None = Field(default=None, gt=0, le=100_000)
    max_power: FiniteFloat | None = Field(default=None, gt=0, le=100_000)
    daily_energy_wh: FiniteFloat | None = Field(default=None, ge=0)
    # Stepped: option -> watts; None reads them from the option names ("0,7kW"). Level number: level -> watts
    power_steps: dict[str, FiniteFloat] | None = None
    # Setpoint: the number's value at max_power (0 W is 0) and the smallest power it runs with
    setpoint_full: FiniteFloat | None = Field(default=None, gt=0, le=1_000_000)
    min_power: FiniteFloat | None = Field(default=None, ge=0, le=100_000)
    # Heat pump: power or current per phase (index 0 is L1; None for a phase without sensor)
    phase_power_entities: list[str | None] = Field(default_factory=list, max_length=3)
    phase_current_entities: list[str | None] = Field(default_factory=list, max_length=3)
    voltage: FiniteFloat | None = Field(default=None, ge=100, le=260)
    heat_power_entity: str | None = None
    heat_energy_entity: str | None = None
    cop_entity: str | None = None
    outside_temperature_entity: str | None = None
    # Heat pump control: the entities of the chosen method and how Sunflow steers
    sg_contact1_entity: str | None = None
    sg_contact2_entity: str | None = None
    sg_select_entity: str | None = None
    setpoint_entity: str | None = None
    surplus_entity: str | None = None
    boost_switch_entity: str | None = None
    # The heat pump's built-in heating rod: the entity of its method (heat_pump.rod)
    rod_entity: str | None = None
    heat_pump: HeatPumpSettings | None = None
    # Relays: one switch per phase (index 0 is L1; None for a phase without relay) and the power of one
    relay_entities: list[str | None] = Field(default_factory=list, max_length=3)
    relay_power_w: FiniteFloat | None = Field(default=None, gt=0, le=10_000)
    # Grid meter: power_entity is the grid power (signed, or the import when export_power_entity is set)
    export_power_entity: str | None = None
    export_positive: bool = False
    import_energy_entity: str | None = None
    export_energy_entity: str | None = None


MANUAL_PROFILES = {
    "switch": "generic/switch",
    "stepped": "generic/stepped",
    "level_number": "generic/level_number",
    "setpoint": "generic/setpoint",
    "current": "generic/current",
    "meter": "generic/meter",
    "heat_pump": "generic/heat_pump",
    "relays": "generic/relays",
    "grid_meter": "generic/grid_meter",
    "load_meter": "generic/load_meter",
}
MANUAL_PROFILE = MANUAL_PROFILES["switch"]
SWITCH_DOMAINS = ("switch.", "input_boolean.")
SELECT_DOMAINS = ("select.", "input_select.")
NUMBER_DOMAINS = ("number.", "input_number.")
TRIGGER_DOMAINS = (
    "lock.", "binary_sensor.", "input_boolean.", "switch.", "cover.", "person.", "device_tracker.", "input_select.", "select.",
)
STEP_POWER = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kw|w)\b", re.IGNORECASE)
OFF_OPTIONS = {"off", "aus", "0", "none", "stop"}


def power_steps_from_options(options: list[str]) -> dict[str, float]:
    """Watts per option from its name ("0,7kW" -> 700, "off" -> 0); options without a power are left out."""
    steps = {}
    for option in options:
        if option.strip().lower() in OFF_OPTIONS:
            steps[option] = 0.0
        elif match := STEP_POWER.search(option):
            value = float(match[1].replace(",", "."))
            steps[option] = value * 1000 if match[2].lower() == "kw" else value
    return steps


def _heat_pump_setup(body: ManualDevice) -> tuple[dict[str, RoleOverride], dict[str, float], None]:
    """Role bindings and parameters of a heat pump; every measurement is optional, but one is needed."""
    bindings: dict[str, str | None] = {
        "power": body.power_entity,
        "energy": body.energy_entity,
        "heat_power": body.heat_power_entity,
        "heat_energy": body.heat_energy_entity,
        "cop": body.cop_entity,
        "temperature": body.temperature_entity,
        "outside_temperature": body.outside_temperature_entity,
    }
    for phase, entity in zip(PHASES, body.phase_power_entities, strict=False):
        bindings[f"power_{phase}"] = entity
    for phase, entity in zip(PHASES, body.phase_current_entities, strict=False):
        bindings[f"current_{phase}"] = entity
    overrides = {role: RoleOverride(entity_id=entity) for role, entity in bindings.items() if entity}
    if any(not entity.startswith("sensor.") for entity in (o.entity_id for o in overrides.values()) if entity):
        raise HTTPException(status_code=422, detail=t("Messungen müssen Sensoren sein"))
    electric = {"power", "energy", "power_l1", "power_l2", "power_l3", "current_l1", "current_l2", "current_l3"}
    if not electric & overrides.keys() and not {"heat_power", "cop"} <= overrides.keys():
        raise HTTPException(
            status_code=422, detail=t("Bitte den Stromverbrauch der Wärmepumpe angeben (oder Wärmeleistung und COP)")
        )
    overrides |= _heat_pump_control(body) | _rod_control(body)
    parameters = {"voltage": body.voltage} if body.voltage else {}
    return overrides, parameters, None


def _check_rod(config: SunflowConfig, body: ManualDevice, device_id: str | None) -> None:
    """A heat pump's rod is a consumer that heats and belongs to no other heat pump."""
    rod_id = body.heat_pump.rod_id if body.type == "heat_pump" and body.heat_pump else None
    if rod_id is None:
        return
    rod = config.device(rod_id)
    if rod is None or rod.kind != "heater":
        raise HTTPException(status_code=422, detail=t("Der Heizstab muss ein Verbraucher mit Art „Wärme“ sein"))
    if any(d.id != device_id and d.heat_pump and d.heat_pump.rod_id == rod_id for d in config.devices):
        raise HTTPException(status_code=422, detail=t("Der Heizstab gehört schon zu einer anderen Wärmepumpe"))


def _heat_pump_control(body: ManualDevice) -> dict[str, RoleOverride]:
    """The entities the chosen method writes; those of other methods are not bound (the steps skip them)."""
    settings = body.heat_pump
    if settings is None or settings.method is None:
        return {}
    contact1 = settings.use_block or settings.use_forced
    needed: dict[str, list[tuple[str, str | None, tuple[str, ...]]]] = {
        "sg_relays": [("sg_contact2", body.sg_contact2_entity, SWITCH_DOMAINS)]
        + ([("sg_contact1", body.sg_contact1_entity, SWITCH_DOMAINS)] if contact1 else []),
        "sg_relay": [("sg_contact2", body.sg_contact2_entity, SWITCH_DOMAINS)],
        "sg_select": [("sg_select", body.sg_select_entity, SELECT_DOMAINS)],
        "setpoint": [("setpoint", body.setpoint_entity, NUMBER_DOMAINS)],
        "surplus": [("surplus_power", body.surplus_entity, NUMBER_DOMAINS)],
        "boost_switch": [("boost_switch", body.boost_switch_entity, SWITCH_DOMAINS)],
    }
    overrides = {}
    for role, entity, domains in needed[settings.method]:
        if not entity or not entity.startswith(domains):
            raise HTTPException(status_code=422, detail=t("Bitte die Entität für die Ansteuerung wählen ({domains})", domains=", ".join(d.rstrip(".") for d in domains)))
        overrides[role] = RoleOverride(entity_id=entity)
    if settings.method == "sg_relays" and not contact1 and body.sg_contact1_entity:
        # Contact 1 stays bound so a handed back heat pump has it off as well
        overrides["sg_contact1"] = RoleOverride(entity_id=body.sg_contact1_entity)
    if settings.method == "sg_select" and not {"normal", "boost"} <= settings.options.keys():
        raise HTTPException(status_code=422, detail=t("Bitte die Optionen für „normal“ und „verstärkt“ wählen"))
    if settings.method == "setpoint" and settings.setpoint_normal is None:
        raise HTTPException(status_code=422, detail=t("Bitte den normalen Sollwert angeben"))
    return overrides


ROD_ROLES: dict[str, tuple[str, tuple[str, ...]]] = {
    "allow_switch": ("rod_allow", SWITCH_DOMAINS),
    "block_switch": ("rod_block", SWITCH_DOMAINS),
    "select": ("rod_select", SELECT_DOMAINS),
    "limit": ("rod_limit", NUMBER_DOMAINS),
}


def _rod_control(body: ManualDevice) -> dict[str, RoleOverride]:
    """The built-in rod's entity; a select needs its free and blocked options, a limit its normal value."""
    rod = body.heat_pump.rod if body.heat_pump else None
    if rod is None:
        return {}
    role, domains = ROD_ROLES[rod.method]
    if not body.rod_entity or not body.rod_entity.startswith(domains):
        raise HTTPException(status_code=422, detail=t("Bitte die Entität für den Heizstab wählen ({domains})", domains=", ".join(d.rstrip(".") for d in domains)))
    if rod.method == "select" and not {"free", "blocked"} <= rod.options.keys():
        raise HTTPException(status_code=422, detail=t("Bitte die Optionen für „frei“ und „gesperrt“ wählen"))
    if rod.method == "limit" and rod.limit_normal is None:
        raise HTTPException(status_code=422, detail=t("Bitte den normalen Wert der Heizstab-Leistung angeben"))
    return {role: RoleOverride(entity_id=body.rod_entity)}


def _load_meter_setup(body: ManualDevice) -> dict[str, RoleOverride]:
    """A house load meter from any sensors: its power, optionally its energy counter."""
    if not body.power_entity or not body.power_entity.startswith("sensor."):
        raise HTTPException(status_code=422, detail=t("Bitte die Leistung des Hausverbrauchs wählen"))
    overrides = {"load_power": RoleOverride(entity_id=body.power_entity)}
    if body.energy_entity:
        overrides["load_energy"] = RoleOverride(entity_id=body.energy_entity)
    return overrides


def _grid_meter_setup(body: ManualDevice) -> dict[str, RoleOverride]:
    """A grid meter from any sensors: one signed power, or import and export apart."""
    if not body.power_entity or not body.power_entity.startswith("sensor."):
        raise HTTPException(status_code=422, detail=t("Bitte die Netzleistung wählen"))
    if body.export_power_entity and body.export_positive:
        raise HTTPException(status_code=422, detail=t("Mit eigenem Einspeisesensor misst der erste Sensor nur den Bezug"))
    sign = "export_positive" if body.export_positive else None
    overrides = {"grid_power": RoleOverride(entity_id=body.power_entity, sign=sign)}
    for role, entity in (
        ("grid_export_power", body.export_power_entity),
        ("grid_import_energy", body.import_energy_entity),
        ("grid_export_energy", body.export_energy_entity),
    ):
        if entity:
            overrides[role] = RoleOverride(entity_id=entity)
    return overrides


def _manual_setup(body: ManualDevice, snapshot: Snapshot) -> tuple[dict[str, RoleOverride], dict[str, float], dict[str, float] | None]:
    """Role bindings, parameters and power steps of a consumer added by hand; 422 on missing or wrong entities."""
    if body.type == "heat_pump":
        return _heat_pump_setup(body)
    if body.type == "grid_meter":
        return _grid_meter_setup(body), {}, None
    if body.type == "load_meter":
        return _load_meter_setup(body), {}, None
    if body.type == "meter":
        # Not switched: the power measurement is what it is about
        if not body.power_entity or not body.power_entity.startswith("sensor."):
            raise HTTPException(status_code=422, detail=t("Bitte die Leistungsmessung wählen"))
        overrides = {"power": RoleOverride(entity_id=body.power_entity)}
        if body.energy_entity:
            overrides["energy"] = RoleOverride(entity_id=body.energy_entity)
        return overrides, {}, None
    if body.type == "relays":
        overrides = _relay_overrides(body)
    else:
        overrides = _control_override(body)
    for role_name, value in (("power", body.power_entity), ("energy", body.energy_entity), ("temperature", body.temperature_entity)):
        if value:
            overrides[role_name] = RoleOverride(entity_id=value)
    if body.kind == "heater" and (not body.temperature_entity or not body.tank_l):
        raise HTTPException(status_code=422, detail=t("Für Wärme bitte Temperatursensor und Speichervolumen angeben"))
    steps = None
    if body.type == "relays":
        relays = sum(1 for role in overrides if role.startswith("switch_"))
        steps = {str(n): n * body.relay_power_w for n in range(relays + 1)}
    elif body.type == "stepped":
        options = snapshot.states.get(body.level_entity, {}).get("attributes", {}).get("options") or []
        steps = body.power_steps or power_steps_from_options(options)
        if not any(w > 0 for w in steps.values()) or not any(w <= 0 for w in steps.values()):
            raise HTTPException(status_code=422, detail=t("Leistungsstufen und eine Stufe „aus“ angeben"))
    elif body.type == "level_number":
        steps = body.power_steps or {}
        if not all(_numeric({"state": level}) for level in steps):
            raise HTTPException(status_code=422, detail=t("Die Stufen einer Zahl müssen Zahlen sein"))
        if not any(w > 0 for w in steps.values()) or not any(w <= 0 for w in steps.values()):
            raise HTTPException(status_code=422, detail=t("Leistungsstufen und eine Stufe „aus“ angeben"))
    if body.type == "setpoint" and (not body.max_power or not body.setpoint_full):
        raise HTTPException(status_code=422, detail=t("Bitte die Leistung und den Wert bei voller Leistung angeben"))
    parameters: dict[str, float] = {}
    # Relays: their steps say it; stepped: an entered power wins over the largest step
    max_power = body.max_power if body.max_power and body.type != "relays" else max(steps.values()) if steps else None
    if max_power:
        parameters["max_power"] = max_power
    if body.daily_energy_wh is not None:
        parameters["daily_energy_wh"] = body.daily_energy_wh
    if body.kind == "heater" and body.tank_l:
        parameters["tank_l"] = body.tank_l
    if body.type == "setpoint":
        parameters["setpoint_full"] = body.setpoint_full
        if body.min_power is not None:
            parameters["min_power"] = body.min_power
    return overrides, parameters, steps


def _relay_overrides(body: ManualDevice) -> dict[str, RoleOverride]:
    """One relay per phase, each in its phase's role."""
    relays = {f"switch_{phase}": entity for phase, entity in zip(PHASES, body.relay_entities, strict=False) if entity}
    if not relays or any(not e.startswith(SWITCH_DOMAINS) for e in relays.values()):
        raise HTTPException(status_code=422, detail=t("Bitte mindestens ein Relais (switch oder input_boolean) wählen"))
    if not body.relay_power_w:
        raise HTTPException(status_code=422, detail=t("Bitte die Leistung je Relais angeben"))
    return {role: RoleOverride(entity_id=entity) for role, entity in relays.items()}


def _control_override(body: ManualDevice) -> dict[str, RoleOverride]:
    """The entity that switches, steps or sets the current of a consumer."""
    controls = {
        "switch": ("switch", body.switch_entity, SWITCH_DOMAINS, N_("Schalter (switch oder input_boolean)")),
        "stepped": ("level", body.level_entity, SELECT_DOMAINS, N_("Auswahl der Leistungsstufe (select)")),
        "level_number": ("level", body.level_entity, NUMBER_DOMAINS, N_("Leistungsstufe (number)")),
        "setpoint": ("setpoint", body.level_entity, NUMBER_DOMAINS, N_("Leistung (number)")),
        "current": ("current", body.current_entity, NUMBER_DOMAINS, N_("Stromstärke (number)")),
    }
    role, entity, domains, label = controls[body.type]
    if not entity or not entity.startswith(domains):
        raise HTTPException(status_code=422, detail=t("Bitte {label} wählen", label=t(label)))
    overrides = {role: RoleOverride(entity_id=entity)}
    if body.type == "current" and body.switch_entity:
        if not body.switch_entity.startswith(SWITCH_DOMAINS):
            raise HTTPException(status_code=422, detail=t("Der Schalter muss ein switch oder input_boolean sein"))
        overrides["switch"] = RoleOverride(entity_id=body.switch_entity)
    return overrides


def _numeric(state: dict[str, Any]) -> bool:
    try:
        float(state.get("state"))
    except TypeError, ValueError:
        return False
    return True


@router.get("/entities/candidates")
async def entity_candidates(request: Request) -> dict[str, list[dict[str, Any]]]:
    """Entities that can switch a consumer, power sensors to measure it and % sensors (vehicle SoC)."""
    snapshot = await _snapshot(request)
    switches, power, percent, presence, voltage = [], [], [], [], []
    selects, numbers, temperature, energy, triggers = [], [], [], [], []
    # Heat pumps: current per phase and plain numbers (COP)
    currents, ratios = [], []
    # The device's name is the natural name of a consumer or car (the entity's adds "Switch" etc.)
    devices = {d["id"]: d.get("name_by_user") or d.get("name") for d in snapshot.devices}
    device_of = {e["entity_id"]: devices.get(e.get("device_id")) for e in snapshot.entities}
    for entity_id, state in sorted(snapshot.states.items()):
        attributes = state.get("attributes", {})
        item = {
            "entity_id": entity_id,
            "name": attributes.get("friendly_name") or entity_id,
            "device": device_of.get(entity_id),
            "state": state.get("state"),
            "unit": attributes.get("unit_of_measurement"),
        }
        if entity_id.startswith(SWITCH_DOMAINS):
            switches.append(item)
        elif entity_id.startswith("sensor.") and attributes.get("device_class") == "power":
            power.append(item)
        elif entity_id.startswith("sensor.") and attributes.get("unit_of_measurement") == "%":
            percent.append(item)
        elif entity_id.startswith("sensor.") and attributes.get("unit_of_measurement") == "V":
            # 12 V battery of a car
            voltage.append(item)
        if entity_id.startswith(("binary_sensor.", "device_tracker.")):
            # "Plugged in" or "at home" of a car
            presence.append(item)
        if entity_id.startswith(TRIGGER_DOMAINS):
            # Starts a test charge of a load with a battery of its own (e.g. the shed door locked)
            triggers.append(item)
        if entity_id.startswith(SELECT_DOMAINS):
            selects.append(item | {"options": attributes.get("options") or []})
        elif entity_id.startswith(NUMBER_DOMAINS):
            # Its range suggests the levels or the value at full power
            numbers.append(item | {k: attributes.get(k) for k in ("min", "max", "step")})
        elif entity_id.startswith("sensor.") and (
            attributes.get("device_class") == "temperature" or attributes.get("unit_of_measurement") in ("°C", "°F")
        ):
            temperature.append(item)
        elif entity_id.startswith("sensor.") and attributes.get("device_class") == "energy":
            energy.append(item)
        elif entity_id.startswith("sensor.") and attributes.get("unit_of_measurement") == "A":
            currents.append(item)
        elif entity_id.startswith("sensor.") and attributes.get("unit_of_measurement") in (None, "", "COP") and _numeric(state):
            ratios.append(item)
    return {
        "currents": currents,
        "ratios": ratios,
        "switches": switches,
        "power": power,
        "percent": percent,
        "presence": presence,
        "voltage": voltage,
        "selects": selects,
        "numbers": numbers,
        "temperature": temperature,
        "energy": energy,
        "triggers": triggers,
    }


@router.post("/config/devices/manual")
async def add_manual_device(request: Request, body: ManualDevice) -> dict[str, Any]:
    """Add a consumer that is not found by discovery."""
    library = _library(request)
    profile_id = MANUAL_PROFILES[body.type]
    if profile_id not in library.profiles:
        raise HTTPException(status_code=500, detail="Generic profile missing")
    overrides, parameters, steps = _manual_setup(body, await _snapshot(request))
    store: ConfigStore = request.app.state.store
    config = store.load()
    _check_rod(config, body, None)
    device = DeviceConfig(
        ha_device_id=f"manual:{uuid.uuid4().hex}",
        profile=profile_id,
        profile_version=library.profiles[profile_id]["version"],
        name=body.name.strip() or next(o.entity_id for o in overrides.values()),
        parameters=parameters,
        role_overrides=overrides,
        kind="heater" if body.kind == "heater" else None,
        power_steps=steps,
        heat_pump=body.heat_pump if body.type == "heat_pump" else None,
    )
    config.devices.append(device)
    store.save(config)
    _replan(request)
    return device_with_relations(config, device)


@router.put("/config/devices/manual/{device_id}")
async def update_manual_device(request: Request, device_id: str, body: ManualDevice) -> dict[str, Any]:
    """Change how a consumer added by hand is switched, measured and what it heats."""
    library = _library(request)
    overrides, parameters, steps = _manual_setup(body, await _snapshot(request))
    store: ConfigStore = request.app.state.store
    config = store.load()
    if (device := config.device(device_id)) is None or device.profile not in MANUAL_PROFILES.values():
        raise HTTPException(status_code=404, detail="Manual device not configured")
    _check_rod(config, body, device_id)
    device.profile = MANUAL_PROFILES[body.type]
    device.profile_version = library.profiles[device.profile]["version"]
    device.name = body.name.strip() or device.name
    device.role_overrides = overrides
    # Learned or entered values of the device stay, the setup values are replaced
    for name in ("max_power", "daily_energy_wh", "tank_l", "voltage"):
        device.parameters.pop(name, None)
    device.parameters.update(parameters)
    device.kind = "heater" if body.kind == "heater" else None
    device.power_steps = steps
    stored_rod = device.heat_pump.rod if device.heat_pump else None
    device.heat_pump = body.heat_pump if body.type == "heat_pump" else None
    if device.heat_pump is not None and device.heat_pump.rod is not None:
        # Released by hand on its own endpoint: an edit (maybe opened before) does not undo it
        device.heat_pump.rod.released_until = stored_rod.released_until if stored_rod else None
    store.save(config)
    _replan(request)
    return device_with_relations(config, device)


@router.put("/config/devices/{device_id}/role_overrides")
async def set_role_overrides(
    request: Request, device_id: str, overrides: dict[str, RoleOverride] = Body(...)
) -> dict[str, Any]:
    """Replace the role overrides of a configured device."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if (device := config.device(device_id)) is None:
        raise HTTPException(status_code=404, detail="Device not configured")
    device.role_overrides = overrides
    store.save(config)
    return device.model_dump()


def device_with_relations(config: SunflowConfig, device: DeviceConfig) -> dict[str, Any]:
    """The device with what belongs to it (planning, feed-in, measurement link), for the UI."""
    feed_in, measured = config.feed_in.get(device.id), config.measured_by.get(device.id)
    return device.model_dump(mode="json") | {
        "flex": config.flex_of(device.id).model_dump(),
        "feed_in": feed_in.model_dump() if feed_in else None,
        "measured_by": measured.model_dump() if measured else None,
    }


class DeviceUpdate(BaseModel):
    """Partial update of a configured device; omitted fields stay unchanged."""

    name: str | None = None
    # NaN or Infinity would make config.json unreadable for the UI and break the plan
    parameters: dict[str, FiniteFloat | None] | None = None
    feed_in: FeedIn | None = None
    measured_by: MeasuredBy | None = None
    clear_measured_by: bool = False
    flex: FlexSettings | None = None


@router.patch("/config/devices/{device_id}")
async def update_device(
    request: Request, device_id: str, body: DeviceUpdate
) -> dict[str, Any]:
    """Update parameters (None removes a value), feed-in and measurement link."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if (device := config.device(device_id)) is None:
        raise HTTPException(status_code=404, detail="Device not configured")
    if body.name is not None and body.name.strip():
        device.name = body.name.strip()
    if body.parameters is not None:
        specs = _library(request).profiles[device.profile].get("parameters", {})
        for name, value in body.parameters.items():
            if value is None:
                device.parameters.pop(name, None)
                continue
            spec = specs.get(name, {})
            if ("min" in spec and value < spec["min"]) or ("max" in spec and value > spec["max"]):
                raise HTTPException(
                    status_code=422, detail=t("{name}: erlaubt sind {min} bis {max}", name=name, min=spec.get("min", "…"), max=spec.get("max", "…"))
                )
            device.parameters[name] = value
    # Not the device itself but what belongs to it: kept by device id
    if body.feed_in is not None:
        config.feed_in[device.id] = body.feed_in
    if body.flex is not None:
        config.planning[device.id] = body.flex
    if body.clear_measured_by:
        config.measured_by.pop(device.id, None)
    elif body.measured_by is not None:
        if config.device(body.measured_by.device_id) is None:
            raise HTTPException(status_code=422, detail="Measuring device not configured")
        config.measured_by[device.id] = body.measured_by
    store.save(config)
    _replan(request)
    return device_with_relations(config, device)


@router.get("/config/devices/{device_id}/parameters")
async def get_parameters(request: Request, device_id: str) -> list[dict[str, Any]]:
    """Return profile parameters with stored, derived and default values."""
    device = _configured_device(request, device_id)
    snapshot = await _snapshot(request)
    modules = request.app.state.store.load().battery_modules.get(device.id)
    return device_parameters(_library(request).profiles[device.profile], device, snapshot, modules)


@router.get("/config/devices/{device_id}/capacity")
async def get_capacity(request: Request, device_id: str) -> dict[str, Any] | None:
    """The battery's usable capacity month by month from its energy counters (shadow mode: shown, not planned with)."""
    device = _configured_device(request, device_id)
    profile = _library(request).profiles[device.profile]
    snapshot = await _snapshot(request)
    roles = {
        r.role: r
        for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
    }
    modules = request.app.state.store.load().battery_modules.get(device.id)
    params = {p["name"]: p["effective"] for p in device_parameters(profile, device, snapshot, modules)}
    soc, charge, discharge = roles.get("battery_soc"), roles.get("battery_charge_energy"), roles.get("battery_discharge_energy")
    if not (soc and soc.entity_id and charge and charge.entity_id and discharge and discharge.entity_id and params.get("capacity_wh")):
        return None
    try:
        return await capacity_history(
            request.app.state.ha, charge.entity_id, discharge.entity_id, soc.entity_id, params["capacity_wh"], await _local_tz(request),
            standby_w=params.get("standby_w") or 0.0,
        )
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err


@router.get("/config/devices/{device_id}/efficiency")
async def get_efficiency(request: Request, device_id: str, days: int = 10) -> dict[str, Any] | None:
    """Estimate the battery efficiency from the measured history (suggestion only)."""
    result = await _efficiency_estimate(request, _configured_device(request, device_id), days)
    return asdict(result) if result else None


async def _efficiency_estimate(request: Request, device: DeviceConfig, days: int = 10) -> EfficiencyEstimate | None:
    """From the battery energy counters if there are some, else from the power history."""
    profile = _library(request).profiles[device.profile]
    snapshot = await _snapshot(request)
    roles = {
        r.role: r
        for r in preview(
            profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()}
        )
    }
    power, soc = roles.get("battery_power"), roles.get("battery_soc")
    modules = request.app.state.store.load().battery_modules.get(device.id)
    params = {p["name"]: p["effective"] for p in device_parameters(profile, device, snapshot, modules)}
    if soc is None or not soc.entity_id or not params.get("capacity_wh"):
        return None
    charge, discharge = roles.get("battery_charge_energy"), roles.get("battery_discharge_energy")
    if charge and discharge and charge.entity_id and discharge.entity_id:
        # The inverter's counters cover more days and miss no peaks
        try:
            result = await estimate_from_counters(
                request.app.state.ha, charge.entity_id, discharge.entity_id, soc.entity_id, params["capacity_wh"]
            )
        except HAError as err:
            raise HTTPException(status_code=502, detail=str(err)) from err
        if result:
            return result
    if power is None or not power.entity_id:
        return None
    # The sensor's sign convention applies to its statistics as well
    sign = -1.0 if power.sign is not None and power.sign not in CANONICAL_SIGNS else 1.0
    try:
        return await estimate_from_history(
            request.app.state.ha,
            power.entity_id,
            soc.entity_id,
            params["capacity_wh"],
            min(max(days, 1), 10),
            sign,
        )
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err


def _module_capacity(spec: dict[str, Any] | None, snapshot: Snapshot, ha_device_id: str) -> float | None:
    """Capacity of one battery module from the profile's derive key, in Wh also from kWh sensors."""
    return derive_parameter(spec, snapshot, ha_device_id) if spec else None


@router.get("/config/batteries")
async def get_batteries(request: Request) -> list[dict[str, Any]]:
    """Each inverter's battery with its modules (sub-devices in HA or chosen in the setup)."""
    config = request.app.state.store.load()
    profiles = _library(request).profiles
    snapshot = await _snapshot(request)
    names = {d["id"]: d.get("name_by_user") or d.get("name") or d["id"] for d in snapshot.devices}
    batteries = [d for d in config.devices if "battery" in profiles[d.profile]["capabilities"]]
    result = []
    for device in batteries:
        profile = profiles[device.profile]
        roles = {r.role: r for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})}
        chosen = config.battery_modules.get(device.id)
        params = {p["name"]: p for p in device_parameters(profile, device, snapshot, chosen)}
        spec = profile.get("parameters", {}).get("capacity_wh")
        # Modules may move between inverters of the same kind: their sub-devices are offered.
        # Sub-devices without the capacity sensor (e.g. a tower controller) are no modules.
        owners = {b.ha_device_id for b in batteries if b.profile == device.profile}
        key = (spec or {}).get("derive", {}).get("sum_key")
        candidates = {
            d["id"]: d
            for d in snapshot.devices
            if d.get("via_device_id") in owners
            and (key is None or any(e.get("device_id") == d["id"] and entity_has_key(e, key) for e in snapshot.entities))
        }
        assigned = [m for m in battery_module_ids(snapshot, device, chosen) if chosen is not None or m in candidates]
        result.append(
            {
                "device_id": device.id,
                "inverter": device.name,
                "auto": chosen is None,
                "soc_pct": roles["battery_soc"].value if "battery_soc" in roles else None,
                "power_w": roles["battery_power"].value if "battery_power" in roles else None,
                "capacity_wh": params.get("capacity_wh", {}).get("effective"),
                "cost": config.battery_cost(device.id).model_dump(),
                "short_name": device.short_name,
                "modules": [
                    {
                        "ha_device_id": module_id,
                        "name": names.get(module_id, module_id),
                        "model": candidates[module_id].get("model"),
                        "capacity_wh": _module_capacity(spec, snapshot, module_id),
                        "assigned": module_id in assigned,
                        "native": candidates[module_id].get("via_device_id") == device.ha_device_id,
                    }
                    for module_id in sorted(candidates, key=lambda i: names.get(i, i))
                ],
            }
        )
    return result


class BatteryModules(BaseModel):
    """The modules of an inverter's battery; None: its sub-devices in HA."""

    modules: list[str] | None = None


@router.put("/config/devices/{device_id}/battery-modules")
async def set_battery_modules(request: Request, device_id: str, body: BatteryModules) -> list[dict[str, Any]]:
    """Assign battery modules to an inverter (the capacity follows from them)."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    device = config.device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not configured")
    if body.modules is None:
        config.battery_modules.pop(device.id, None)
    else:
        taken = {m for owner, modules in config.battery_modules.items() if owner != device_id for m in modules}
        if taken & set(body.modules):
            raise HTTPException(status_code=422, detail=t("Ein Modul ist schon einem anderen Wechselrichter zugeordnet"))
        config.battery_modules[device.id] = body.modules
    store.save(config)
    _replan(request)
    return await get_batteries(request)


class BatteryShortName(BaseModel):
    """Short name of a battery in the live diagram; None: the name's first word."""

    short_name: str | None = Field(default=None, max_length=8)


@router.put("/config/devices/{device_id}/short-name")
async def set_battery_short_name(request: Request, device_id: str, body: BatteryShortName) -> list[dict[str, Any]]:
    """Set the short name a battery is shown with in the live diagram."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if (device := config.device(device_id)) is None:
        raise HTTPException(status_code=404, detail="Device not configured")
    device.short_name = (body.short_name or "").strip() or None
    store.save(config)
    return await get_batteries(request)


@router.put("/config/devices/{device_id}/battery-cost")
async def set_battery_cost(request: Request, device_id: str, body: BatteryCost) -> list[dict[str, Any]]:
    """Set a battery's wear and whether planning counts it."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if config.device(device_id) is None:
        raise HTTPException(status_code=404, detail="Device not configured")
    config.battery_costs[device_id] = body
    store.save(config)
    _replan(request)
    return await get_batteries(request)


@router.get("/config/categories")
async def get_categories(request: Request) -> dict[str, str]:
    """Category of every configured device (also switched off ones), for grouping in the UI."""
    config = request.app.state.store.load()
    profiles = _library(request).profiles
    snapshot = await _snapshot(request)
    result = {}
    for device in [*config.devices, *config.disabled_devices]:
        if (profile := profiles.get(device.profile)) is None:
            # Profile no longer shipped: the UI groups it by itself
            continue
        result[device.id] = device_category(profile, device, snapshot)
    return result


class DeviceKind(BaseModel):
    """What a loadpoint supplies."""

    kind: Literal["vehicle", "heater"] | None = None


@router.put("/config/devices/{device_id}/kind")
async def set_device_kind(request: Request, device_id: str, body: DeviceKind) -> dict[str, Any]:
    """Wallbox (vehicle) or heat (heater) for an evcc loadpoint; None: from the unit of its SoC."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    device = config.device(device_id)
    if device is None or "loadpoint" not in _library(request).profiles[device.profile]["capabilities"]:
        raise HTTPException(status_code=404, detail="No loadpoint")
    device.kind = body.kind
    store.save(config)
    _replan(request)
    return {"device_id": device_id, "kind": body.kind}


class DeviceEnabled(BaseModel):
    """Switch a configured device on or off."""

    enabled: bool


@router.put("/config/devices/{device_id}/enabled")
async def set_device_enabled(request: Request, device_id: str, body: DeviceEnabled) -> dict[str, Any]:
    """Keep a device with its settings but leave it out of planning, measuring and control."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    active = config.device(device_id)
    disabled = next((d for d in config.disabled_devices if d.id == device_id), None)
    if active is None and disabled is None:
        raise HTTPException(status_code=404, detail="Device not configured")
    if body.enabled and disabled is not None:
        config.disabled_devices.remove(disabled)
        config.devices.append(disabled)
    elif not body.enabled and active is not None:
        controller: PlanController | None = getattr(request.app.state, "controller", None)
        if controller is not None:
            # A device under control is handed back first (e.g. the wallbox released)
            await controller.hand_back_device(active)
        config.devices.remove(active)
        config.disabled_devices.append(active)
    store.save(config)
    _replan(request)
    return {"device_id": device_id, "enabled": body.enabled}


class DeviceReload(BaseModel):
    """Allow reloading a device's integration when it delivers no values (None: not allowed)."""

    minutes: int | None = Field(default=None, ge=10, le=240)


@router.put("/config/devices/{device_id}/reload")
async def set_device_reload(request: Request, device_id: str, body: DeviceReload) -> dict[str, Any]:
    """Explicit permission to reload the integration of a silent device."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if (device := config.device(device_id)) is None:
        raise HTTPException(status_code=404, detail="Device not configured")
    device.reload_after_min = body.minutes
    store.save(config)
    return {"device_id": device_id, "minutes": body.minutes}


@router.put("/config/devices/{device_id}/charger")
async def set_device_charger(request: Request, device_id: str, body: ChargerSettings | None = None) -> dict[str, Any]:
    """A battery of its own for an own load (e-bike …): readiness, test charge, done threshold; null switches it off."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if (device := config.device(device_id)) is None or device.profile not in MANUAL_PROFILES.values():
        raise HTTPException(status_code=404, detail="Manual device not configured")
    # Test and end of a charge are judged by the power
    if body is not None and "power" not in device.role_overrides:
        raise HTTPException(status_code=422, detail=t("Für „Akku laden“ braucht der Verbraucher eine Leistungsmessung"))
    if body is not None and body.soc_entity and not body.capacity_wh:
        raise HTTPException(status_code=422, detail=t("Zum Ladestand bitte die Akkukapazität angeben"))
    device.charger = body
    store.save(config)
    _replan(request)
    return {"device_id": device_id, "charger": body.model_dump() if body else None}


@router.get("/chargers")
async def get_chargers(request: Request) -> dict[str, Any]:
    """Per own load with a battery: ready, since when, last result, a test that is due, learned energy."""
    controller: PlanController | None = getattr(request.app.state, "controller", None)
    if controller is None:
        return {"devices": {}}
    config = request.app.state.store.load()
    states = (await _snapshot(request)).states
    return {"devices": {d.id: controller.chargers.status(d, states) for d in config.devices if d.charger is not None}}


@router.get("/integration-reloads")
async def get_integration_reloads(request: Request) -> dict[str, Any]:
    """When Sunflow last reloaded the integration of a device and whether it is silent now."""
    watchdog = getattr(request.app.state, "reload_watchdog", None)
    return {"devices": watchdog.status() if watchdog is not None else {}}


@router.delete("/config/devices/{device_id}")
async def remove_device(request: Request, device_id: str) -> None:
    """Remove a device from the configuration."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if config.device(device_id) is None and all(d.id != device_id for d in config.disabled_devices):
        raise HTTPException(status_code=404, detail="Device not configured")
    controller: PlanController | None = getattr(request.app.state, "controller", None)
    if controller is not None and (active := config.device(device_id)) is not None:
        # A device under control is handed back first; afterwards nobody could
        await controller.hand_back_device(active)
        config = store.load()
    config.devices = [d for d in config.devices if d.id != device_id]
    config.disabled_devices = [d for d in config.disabled_devices if d.id != device_id]
    # Nothing may keep referring to the removed device
    config.overrides.pop(device_id, None)
    config.priorities = [i for i in config.priorities if i != device_id]
    config.priority_conditions.pop(device_id, None)
    config.priority_conditions = {
        owner: kept
        for owner, conditions in config.priority_conditions.items()
        if (kept := [c for c in conditions if c.device_id != device_id])
    }
    config.measurement_sources = {q: d for q, d in config.measurement_sources.items() if d != device_id}
    config.forget_device(device_id)
    store.save(config)
    _replan(request)


@router.post("/config/devices/{device_id}/actions/{action}")
async def run_action(
    request: Request,
    device_id: str,
    action: str,
    params: dict[str, float] = Body(default_factory=dict),
) -> dict[str, Any]:
    """Plan a profile action and show the service calls (never executed).

    Runtime parameters such as P (power in W) are passed in the body. Writing to a
    device happens only in the device test, which requires an explicit confirmation.
    """
    device = _configured_device(request, device_id)
    profile = _library(request).profiles[device.profile]
    snapshot = await _snapshot(request)
    try:
        resolved, calls = plan_action(
            profile,
            action,
            device.parameters,
            params,
            device_entities(snapshot, device.ha_device_id),
        )
    except ExecutorError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    return asdict(ActionResult(action=action, params=resolved, dry_run=True, calls=calls))
