"""Vehicles, their charging profiles at wallboxes and how wallboxes recognize them."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from sunflow.config.models import ChargingProfile, Vehicle, VehicleDetection
from sunflow.config.store import ConfigStore
from sunflow.control.aux_battery import aux_voltage
from sunflow.devices.resolver import preview
from sunflow.devices.site import device_kind
from sunflow.devices.vehicle_values import (
    available_commands,
    bind_vehicle,
    is_plugged,
    matching_profiles,
    vehicle_values,
)
from sunflow.i18n import t
from sunflow.planning.vehicle_soc import estimator, follows, reading as _reported
from sunflow.planning.vehicles import OTHER_CAR, recognize

from .common import _library, _replan, _snapshot

router = APIRouter()


@router.get("/config/vehicles")
async def get_vehicles(request: Request) -> dict[str, Any]:
    """Vehicles, the wallboxes, which vehicle may charge where (charging profiles) and the recognition."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    library = _library(request)
    profiles = library.profiles
    snapshot = await _snapshot(request)
    # What was saved while this waited stays
    config = store.load()
    # A car from an integration follows its profile: entities found anew (e.g. after a rename)
    bound = [bind_vehicle(v, library.vehicles, snapshot) for v in config.vehicles]
    if bound != config.vehicles:
        config.vehicles = bound
        store.save(config)
    wallboxes = [
        {
            "id": d.id,
            "name": d.name,
            "detection": config.detection_of(d.id).model_dump(),
            "cards": "transaction" in profiles[d.profile]["roles"],
        }
        for d in config.devices
        if "loadpoint" in profiles[d.profile]["capabilities"] and device_kind(profiles[d.profile], d, snapshot) != "heater"
    ]
    at_wallbox = _at_wallbox(config, profiles, snapshot)
    return {
        "vehicles": [v.model_dump() for v in config.vehicles],
        "wallboxes": wallboxes,
        "charging": [c.model_dump() for c in config.charging],
        "live": {
            v.id: vehicle_live(v, snapshot.states)
            | {"values": _values(v, library.vehicles, snapshot), "commands": available_commands(v, library.vehicles, snapshot),
               "wallbox": at_wallbox.get(v.id)}
            for v in config.vehicles
        },
        # Cars of integrations Sunflow has a vehicle profile for, to take over
        "devices": matching_profiles(library.vehicles, snapshot),
        "profiles": {p: {"name": spec["name"], "values": sorted(spec["values"]), "control": sorted(spec.get("control", {}))}
                     for p, spec in library.vehicles.items()},
    }


def _at_wallbox(config: Any, profiles: dict[str, dict[str, Any]], snapshot: Any) -> dict[str, dict[str, Any]]:
    """Per vehicle the wallbox it is plugged into, as the wallbox sees it (a car's cloud may report late)."""
    found: dict[str, dict[str, Any]] = {}
    for device in config.devices:
        profile = profiles.get(device.profile) or {}
        if "loadpoint" not in profile.get("capabilities", []) or not config.vehicles_at(device.id):
            continue
        overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
        roles = {r.role: r for r in preview(profile, snapshot, device.ha_device_id, overrides)}
        if "connected" not in roles or roles["connected"].raw_state != "on":
            continue
        if (vehicle := recognize(config, device, roles, snapshot.states).vehicle) is not None:
            since = snapshot.states.get(roles["connected"].entity_id or "", {}).get("last_changed")
            found[vehicle.id] = {"id": device.id, "name": device.name, "since": since}
    return found


def _values(vehicle: Vehicle, profiles: dict[str, dict[str, Any]], snapshot: Any) -> dict[str, dict[str, Any]]:
    """Every value of the car now (range, target at the car, charge power …), by standard name."""
    return {
        name: {"value": v.value, "on": v.on, "state": v.state, "unit": v.unit, "entity_id": v.entity_id, "updated": v.updated}
        for name, v in vehicle_values(vehicle, profiles, snapshot).items()
    }


def vehicle_live(vehicle: Vehicle, states: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Current values of a vehicle's own sensors: SoC, energy in the battery, plugged in, as of when."""
    soc, estimated = estimator.soc(vehicle, states)
    soc_state = states.get(vehicle.soc_entity or "")
    plugged_state = states.get(vehicle.plugged_entity or "", {}).get("state")
    aux_state = states.get(vehicle.aux_battery.voltage_entity or "")
    plugged = is_plugged(vehicle, states)
    return {
        "soc_pct": soc,
        "energy_wh": soc / 100 * vehicle.capacity_wh if soc is not None else None,
        "soc_updated": soc_state.get("last_updated") if soc_state else None,
        "soc_unavailable": vehicle.soc_entity is not None and _reported(vehicle, states) is None,
        "soc_estimated": estimated,
        "soc_estimate": estimator.as_dict(vehicle) if follows(vehicle) or (vehicle.estimate_soc and vehicle.soc_entity) else None,
        "plugged": plugged,
        "plugged_state": plugged_state,
        "aux_voltage": aux_voltage(vehicle, states),
        "aux_updated": aux_state.get("last_updated") if aux_state else None,
    }


@router.put("/config/vehicles")
async def set_vehicles(request: Request, vehicles: list[Vehicle]) -> dict[str, Any]:
    """Store all vehicles; charging profiles and choices of removed ones go with them."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    library = _library(request)
    if unknown := [v.profile for v in vehicles if v.profile and v.profile not in library.vehicles]:
        raise HTTPException(status_code=422, detail=f"Unknown vehicle profile: {', '.join(unknown)}")
    snapshot = await _snapshot(request)
    # What was saved while this waited stays
    config = store.load()
    config.vehicles = [bind_vehicle(v, library.vehicles, snapshot) for v in vehicles]
    ids = {v.id for v in vehicles}
    config.charging = [c for c in config.charging if c.vehicle_id in ids]
    config.selected_vehicles = {w: v for w, v in config.selected_vehicles.items() if v in ids or v == OTHER_CAR}
    store.save(config)
    _replan(request)
    return await get_vehicles(request)


@router.put("/config/devices/{device_id}/vehicle-detection")
async def set_vehicle_detection(request: Request, device_id: str, body: VehicleDetection) -> dict[str, Any]:
    """How a wallbox recognizes the connected vehicle."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    device = config.device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Unknown device")
    config.vehicle_detection[device.id] = body
    store.save(config)
    _replan(request)
    return body.model_dump()


@router.put("/config/charging")
async def set_charging(request: Request, profiles: list[ChargingProfile]) -> dict[str, Any]:
    """Which vehicle may charge at which wallbox, with its card there, target and ready-by time."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    wallboxes, vehicles = {d.id for d in config.devices}, {v.id for v in config.vehicles}
    if any(p.wallbox_id not in wallboxes or p.vehicle_id not in vehicles for p in profiles):
        raise HTTPException(status_code=422, detail="Unknown wallbox or vehicle")
    pairs = [(p.wallbox_id, p.vehicle_id) for p in profiles]
    cards = [(p.wallbox_id, c.number) for p in profiles for c in p.cards]
    if len(pairs) != len(set(pairs)) or len(cards) != len(set(cards)):
        raise HTTPException(status_code=422, detail=t("Eine Kartennummer ist an einer Wallbox mehrfach vergeben"))
    config.charging = profiles
    store.save(config)
    _replan(request)
    return await get_vehicles(request)


class EnteredSoc(BaseModel):
    """The SoC as the user reads it in the car (%)."""

    soc_pct: float = Field(ge=0, le=100, allow_inf_nan=False)


@router.put("/vehicles/{vehicle_id}/soc")
async def enter_soc(request: Request, vehicle_id: str, body: EnteredSoc) -> dict[str, Any]:
    """Where a car without a SoC sensor stands now; Sunflow follows it from there."""
    config = request.app.state.store.load()
    vehicle = next((v for v in config.vehicles if v.id == vehicle_id), None)
    if vehicle is None:
        raise HTTPException(status_code=404, detail="Unknown vehicle")
    if not follows(vehicle):
        raise HTTPException(status_code=409, detail=t("Dieses Fahrzeug meldet seinen Ladestand selbst"))
    estimator.enter(vehicle, body.soc_pct)
    _replan(request)
    return await get_vehicles(request)


class VehicleChoice(BaseModel):
    """The vehicle at a wallbox, chosen in the control tab; None: recognize it, "other": none of the assigned."""

    vehicle_id: str | None = None


@router.put("/control/vehicles/{wallbox_id}")
async def choose_vehicle(request: Request, wallbox_id: str, body: VehicleChoice) -> dict[str, Any]:
    """Which vehicle is plugged in; counts until it is unplugged."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    if config.device(wallbox_id) is None:
        raise HTTPException(status_code=404, detail="Unknown wallbox")
    if body.vehicle_id is None:
        config.selected_vehicles.pop(wallbox_id, None)
    elif body.vehicle_id not in {OTHER_CAR, *(v.id for v in config.vehicles_at(wallbox_id))}:
        raise HTTPException(status_code=422, detail="Vehicle not assigned to this wallbox")
    else:
        config.selected_vehicles[wallbox_id] = body.vehicle_id
    store.save(config)
    _replan(request)
    return {"wallbox_id": wallbox_id, "vehicle_id": body.vehicle_id}
