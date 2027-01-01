"""Setup summary, measurement sources and planning settings."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from sunflow.analysis.summary import (
    SetupSummary,
    build_summary,
    values_not_found,
    with_newer_profile,
)
from sunflow.config.models import OptimizerConfig, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot
from sunflow.devices.site import (
    BALANCE,
    MEASUREMENTS,
    SiteStatus,
    added_plants,
    house_load_device,
    measurement_candidates,
    measurement_device,
    measures_grid_power,
    other_plants,
    site_status,
    unmeasured_plants,
)
from sunflow.devices.site_values import feed_in, site_values
from sunflow.i18n import N_, t

from .common import _library, _replan, _snapshot, _snapshot_if_connected
from .heat_pump import heat_pump_notes, link_status

router = APIRouter()


def _summary_response(summary: SetupSummary) -> dict[str, Any]:
    return asdict(summary) | {"can_complete": summary.can_complete}


async def _missing_values(request: Request, config: SunflowConfig) -> dict[str, list[str]]:
    profiles = _library(request).profiles
    if not with_newer_profile(config, profiles):
        return {}
    try:
        snapshot = await _snapshot(request)
    except HTTPException:
        # Without Home Assistant nothing can be said about its entities
        return {}
    return values_not_found(config, profiles, snapshot)


async def _build(request: Request, config: SunflowConfig) -> SetupSummary:
    missing_values = await _missing_values(request, config)
    return build_summary(
        config, _library(request).profiles, missing_values=missing_values, link_status=link_status(request),
        heat_pump_notes=heat_pump_notes(request, config),
        backup_error=getattr(getattr(getattr(request.app.state, "runner", None), "shadow", None), "backup_error", None),
    )


@router.get("/setup/summary")
async def get_setup_summary(request: Request) -> dict[str, Any]:
    """Return configured items and open issues of the setup."""
    config = request.app.state.store.load()
    return _summary_response(await _build(request, config))


@router.post("/setup/complete")
async def complete_setup(request: Request) -> dict[str, Any]:
    """Mark the setup as completed if nothing blocks it."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    summary = await _build(request, config)
    if not summary.can_complete:
        raise HTTPException(status_code=409, detail="Setup has open errors")
    # Load after the await: a parallel change in the meantime must not be overwritten
    config = store.load()
    config.setup_completed = True
    store.save(config)
    summary.completed = True
    return _summary_response(summary)


@router.put("/config/optimizer")
async def set_optimizer(request: Request, body: OptimizerConfig) -> dict[str, Any]:
    """Store planning settings."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    config.optimizer = body
    store.save(config)
    _replan(request)
    return body.model_dump()


MEASUREMENT_LABELS = {"grid": N_("Netz (Bezug und Einspeisung)"), "load": N_("Hausverbrauch")}


def _plants(config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot | None) -> list[dict[str, Any]]:
    device = measurement_device(config, profiles, "load", snapshot)
    if device is None or device.id != config.measurement_sources.get("load"):
        return []
    added = {d.id for d in added_plants(config, profiles, device)[0]}
    site = site_status(config.devices, profiles, snapshot) if snapshot is not None else SiteStatus()
    powers = {status.device_id: feed_in(status)[0] for status in site.devices}
    return [
        {
            "id": d.id, "name": d.name, "added": d.id in added, "power_w": powers.get(d.id),
            "measured": (link := config.measured_by.get(d.id)) is not None and link.device_id == device.id,
        }
        for d in other_plants(config, profiles, device)
    ]


def _measurements(config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot | None) -> dict[str, Any]:
    def power_now(quantity: str, source: str | None) -> float | None:
        """What the quantity is now with this source, to compare the choices."""
        if snapshot is None:
            return None
        sources = {q: s for q, s in config.measurement_sources.items() if q != quantity} | ({quantity: source} if source else {})
        return site_values(config.model_copy(update={"measurement_sources": sources}), profiles, snapshot)[quantity].value

    result = {}
    for quantity in MEASUREMENTS:
        candidates = measurement_candidates(config.devices, profiles, quantity)
        automatic = measurement_device(config.model_copy(update={"measurement_sources": {}}), profiles, quantity, snapshot)
        effective = (
            house_load_device(config, profiles, snapshot) if quantity == "load"
            else measurement_device(config, profiles, quantity, snapshot)
        )
        options = [{"id": d.id, "name": d.name} for d in candidates]
        if quantity == "load" and candidates and measures_grid_power(config, profiles, snapshot):
            options.append({"id": BALANCE, "name": t("Aus PV, Netz und Speicher berechnet")})
        result[quantity] = {
            "label": t(MEASUREMENT_LABELS[quantity]) if quantity in MEASUREMENT_LABELS else quantity,
            # None: automatic
            "selected": config.measurement_sources.get(quantity),
            "effective": effective.id if effective else None,
            "power_w": power_now(quantity, config.measurement_sources.get(quantity)),
            "options": [o | {"power_w": power_now(quantity, o["id"])} for o in options],
            # Plants the inverter that would give the house load does not see: why it is calculated on automatic
            "unmeasured": [d.name for d in unmeasured_plants(config, profiles, automatic)]
            if quantity == "load" and automatic is not None
            else [],
            "automatic": automatic.name if automatic is not None else None,
            # Plants that can be added to the inverter the user chose
            "plants": _plants(config, profiles, snapshot) if quantity == "load" else [],
        }
    return result


@router.get("/config/measurements")
async def get_measurements(request: Request) -> dict[str, Any]:
    """Which device measures grid and load, with the choices per quantity."""
    snapshot = await _snapshot_if_connected(request)
    return _measurements(request.app.state.store.load(), _library(request).profiles, snapshot)


@router.put("/config/measurements")
async def set_measurements(request: Request, body: dict[str, str | None]) -> dict[str, Any]:
    """Choose the device per quantity ("balance": calculate the house load); null returns to the automatic choice."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    profiles = _library(request).profiles
    for quantity, device_id in body.items():
        if quantity not in MEASUREMENTS:
            raise HTTPException(status_code=422, detail=f"Unknown quantity: {quantity}")
        if device_id is None:
            config.measurement_sources.pop(quantity, None)
        elif device_id in {d.id for d in measurement_candidates(config.devices, profiles, quantity)} or (
            quantity == "load" and device_id == BALANCE
        ):
            config.measurement_sources[quantity] = device_id
        else:
            raise HTTPException(status_code=422, detail=f"{device_id} cannot measure {quantity}")
    store.save(config)
    _replan(request)
    return _measurements(config, profiles, await _snapshot_if_connected(request))


@router.put("/config/measurements/plants")
async def set_load_plants(request: Request, body: list[str]) -> dict[str, Any]:
    """Choose the plants added to the house load of the inverter that gives it."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    profiles = _library(request).profiles
    plants = {d.id for d in config.devices if {"pv", "battery"} & set(profiles[d.profile]["capabilities"])}
    if unknown := set(body) - plants:
        raise HTTPException(status_code=422, detail=f"No plant: {', '.join(sorted(unknown))}")
    config.load_plants = list(dict.fromkeys(body))
    store.save(config)
    _replan(request)
    return _measurements(config, profiles, await _snapshot_if_connected(request))
