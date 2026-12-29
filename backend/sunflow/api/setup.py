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
    MEASUREMENTS,
    measurement_candidates,
    measurement_device,
)
from sunflow.i18n import N_, t

from .common import _library, _replan, _snapshot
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


def _measurements(config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot | None) -> dict[str, Any]:
    result = {}
    for quantity in MEASUREMENTS:
        candidates = measurement_candidates(config.devices, profiles, quantity)
        effective = measurement_device(config, profiles, quantity, snapshot)
        result[quantity] = {
            "label": t(MEASUREMENT_LABELS[quantity]) if quantity in MEASUREMENT_LABELS else quantity,
            # None: automatic
            "selected": config.measurement_sources.get(quantity),
            "effective": effective.id if effective else None,
            "options": [{"id": d.id, "name": d.name} for d in candidates],
        }
    return result


async def _snapshot_if_connected(request: Request) -> Snapshot | None:
    """The settings also open without Home Assistant; the choice then goes by the profiles alone."""
    if getattr(request.app.state, "snapshots", None) is None:
        return None
    try:
        return await _snapshot(request)
    except HTTPException:
        return None


@router.get("/config/measurements")
async def get_measurements(request: Request) -> dict[str, Any]:
    """Which device measures grid and load, with the choices per quantity."""
    snapshot = await _snapshot_if_connected(request)
    return _measurements(request.app.state.store.load(), _library(request).profiles, snapshot)


@router.put("/config/measurements")
async def set_measurements(request: Request, body: dict[str, str | None]) -> dict[str, Any]:
    """Choose the device per quantity; null returns to the automatic choice."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    profiles = _library(request).profiles
    for quantity, device_id in body.items():
        if quantity not in MEASUREMENTS:
            raise HTTPException(status_code=422, detail=f"Unknown quantity: {quantity}")
        if device_id is None:
            config.measurement_sources.pop(quantity, None)
        elif device_id in {d.id for d in measurement_candidates(config.devices, profiles, quantity)}:
            config.measurement_sources[quantity] = device_id
        else:
            raise HTTPException(status_code=422, detail=f"{device_id} cannot measure {quantity}")
    store.save(config)
    _replan(request)
    return _measurements(config, profiles, await _snapshot_if_connected(request))
