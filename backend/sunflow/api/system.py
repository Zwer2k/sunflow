"""Health, profiles, discovery and data export/import."""

import asyncio
import io
import json
import logging
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query, Request, Response, UploadFile

from sunflow import API_VERSION, __version__
from sunflow.config.changes import SETTINGS_LOG_FILE
from sunflow.config.models import McpSettings
from sunflow.config.store import ConfigStore
from sunflow.control.charger import STATE_FILE as CHARGER_FILE
from sunflow.control.journal import JOURNAL_FILE
from sunflow.devices.catalog import catalog
from sunflow.devices.discovery import discover
from sunflow.devices.optimizers import discover as discover_optimizers
from sunflow.devices.optimizers import used_entries
from sunflow.devices.profile_change import profile_change
from sunflow.devices.recommendation import recommendation
from sunflow.ha import HAClient, HAError
from sunflow.heat_pump.diagnosis import diagnosis
from sunflow.i18n import t
from sunflow.integration_link import app_host, host_port
from sunflow.mcp_key import McpKey
from sunflow.planning.vehicle_soc import FILE as VEHICLE_FILE, estimator
from sunflow.shadow.counters import FILE as COUNTER_FILE
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import (
    FORECAST_QUALITY_DAYS,
    forecast_quality,
)
from sunflow.shadow.store import evaluate as evaluate_shadow

from .common import _library, _snapshot

# Learned values that are not in the recording and that Home Assistant's history cannot give again
LEARNED_FILES = (VEHICLE_FILE, CHARGER_FILE, COUNTER_FILE)
# Unpacked size an import may have (years of slots stay far below)
IMPORT_MAX_BYTES = 2_000_000_000

_LOGGER = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    """Return backend status and versions."""
    client: HAClient | None = getattr(request.app.state, "ha", None)
    return {
        "status": "ok",
        "version": __version__,
        "api": API_VERSION,
        # False: Sunflow runs without a Home Assistant, which is no fault
        "ha_configured": client is None or client.configured,
        "ha_connected": client is not None and client.configured and client.connected,
        "ha_version": client.ha_version if client else None,
    }


@router.get("/integration/link")
async def integration_link(request: Request) -> dict[str, Any]:
    """URL and token for setting up the Sunflow integration by hand (only through Ingress)."""
    settings = request.app.state.settings
    return {
        "url": f"http://{app_host()}:{settings.port}",
        "token": request.app.state.integration_token,
        "discovery": settings.supervisor_token is not None,
    }


@router.get("/mcp/link")
async def mcp_link(request: Request) -> dict[str, Any]:
    """Port of the MCP server and whether it has a key (only through Ingress); without a mapped port it is not reachable."""
    settings = request.app.state.settings
    port = await host_port(settings.supervisor_token, settings.port) if settings.supervisor_token else settings.port
    return {
        "host": await internal_host(request),
        "port": port,
        "path": "/mcp",
        "key_created": request.app.state.mcp_key.created,
        "areas": request.app.state.store.load().mcp.areas,
    }


@router.put("/config/mcp")
async def set_mcp_settings(request: Request, body: McpSettings) -> dict[str, Any]:
    """Choose what the MCP server may read; applies to the next tool call."""
    store = request.app.state.store
    config = store.load()
    config.mcp = body
    store.save(config)
    return body.model_dump()


async def internal_host(request: Request) -> str | None:
    """Host of Home Assistant in the home network; the browser may know it only by its external address."""
    try:
        urls = await request.app.state.ha.command("network/url")
    except HAError:
        return None
    return urlsplit(urls["internal"]).hostname if urls.get("internal") else None


@router.post("/mcp/key")
async def create_mcp_key(request: Request) -> dict[str, Any]:
    """A new key for the MCP server; the old one stops working. It is shown this once only."""
    key: McpKey = request.app.state.mcp_key
    return {"key": key.create(), "key_created": key.created}


@router.delete("/mcp/key")
async def revoke_mcp_key(request: Request) -> dict[str, Any]:
    """Close the MCP server until a new key is created."""
    request.app.state.mcp_key.revoke()
    return {"key_created": None}


@router.get("/profiles")
async def profiles(request: Request) -> dict[str, Any]:
    """Return loaded profiles and load errors."""
    library = _library(request)
    return {
        "profiles": sorted(library.profiles),
        "errors": [{"path": str(e.path), "message": e.message} for e in library.errors],
    }


@router.get("/catalog")
async def supported_devices(request: Request) -> list[dict[str, Any]]:
    """Every device Sunflow supports, with whether its integration runs here and the profile is in use."""
    snapshot = await _snapshot(request)
    config = request.app.state.store.load()
    used = {d.profile for d in [*config.devices, *config.disabled_devices]} | {v.profile for v in config.vehicles if v.profile}
    return catalog(_library(request), snapshot, used)


@router.get("/discovery")
async def discovery(request: Request) -> list[dict[str, Any]]:
    """Return integrations and devices found in Home Assistant."""
    # Newly installed integrations must show up right away
    snapshot = await _snapshot(request, fresh=True)
    found = discover_optimizers(snapshot, _library(request))
    used = used_entries(request.app.state.store.load(), found)
    # An integration with optimizers only (e.g. Tigo) can be chosen for them
    with_optimizers = frozenset(entry for o in found for entry in o.entry_ids)
    library = _library(request)
    config = request.app.state.store.load()
    configured = {d.ha_device_id: d.profile for d in [*config.devices, *config.disabled_devices]}
    return [
        asdict(integration)
        | {
            "devices": [
                asdict(d)
                | {
                    "recommendation": recommendation(library, snapshot, d.profile),
                    "profile_change": profile_change(library, snapshot, d.device_id, configured.get(d.device_id, ""), d.profile),
                }
                for d in integration.devices
            ],
            "optimizers": sum(integration.entry_id in o.entry_ids for o in found),
            "optimizers_used": integration.entry_id in used,
        }
        for integration in discover(snapshot, library, with_optimizers)
    ]


async def _heat_pump_diagnosis(request: Request, runner: ShadowRunner) -> dict[str, Any]:
    """heat_pump_diagnosis.json of the export; an error is written into it instead of failing the export."""
    try:
        recorder = getattr(runner, "heat_pump", None)
        links = recorder.links.status() if recorder is not None and hasattr(recorder.links, "status") else {}
        return await diagnosis(
            request.app.state.ha.command, await request.app.state.snapshots.get(), request.app.state.profiles,
            request.app.state.store.load(), links,
            lambda device_id: recorder.infos(device_id) if recorder is not None else {}, datetime.now(UTC),
        )
    except Exception as err:  # noqa: BLE001 - the rest of the export stays usable
        _LOGGER.warning("Heat pump diagnosis not exported: %s", err)
        return {"error": str(err)}


@router.get("/export")
async def export_data(request: Request) -> Response:
    """Download shadow mode data and configuration as a zip file."""
    runner: ShadowRunner = request.app.state.runner
    data_dir: Path = request.app.state.settings.data_dir
    latest, computed = runner.latest, runner.status.last_plan
    heat_pumps = await _heat_pump_diagnosis(request, runner)

    def build() -> bytes:
        # Compressing months of data takes seconds: not on the event loop, where control and all requests wait
        buffer = io.BytesIO()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "shadow.db"
            runner.shadow.backup_to(copy)
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(copy, "shadow.db")
                # heat_pump_state.json: for analysis only, not imported (discardable, design/heat_pump.md 15)
                for name in ("config.json", "eeprom_writes.json", JOURNAL_FILE, SETTINGS_LOG_FILE, "heat_pump_state.json", *LEARNED_FILES):
                    if (data_dir / name).exists():
                        archive.write(data_dir / name, name)
                # Heat pumps of every make: devices, entities, history, binding (heat_pump_device.md 4); not imported
                archive.writestr("heat_pump_diagnosis.json", json.dumps(heat_pumps, default=str))
                if latest is not None:
                    archive.writestr(
                        "plan.json",
                        json.dumps(
                            {
                                "computed": computed,
                                "warnings": latest.warnings,
                                "flex": [asdict(f) for f in latest.flex],
                                "plan": asdict(latest.plan),
                            },
                            default=str,
                            indent=1,
                        ),
                    )
        return buffer.getvalue()

    content = await asyncio.to_thread(build)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    return Response(
        content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="sunflow-export-{stamp}.zip"'},
    )


def _take_over_learned(request: Request, source: Path) -> dict[str, int]:
    """What was learned outside the recording, for the devices and cars of the imported configuration.

    A file that is missing or broken only means learning that part anew.
    """
    controller = getattr(request.app.state, "controller", None)
    counters = getattr(request.app.state.runner, "counters", None)
    owners = {
        VEHICLE_FILE: estimator,
        CHARGER_FILE: controller.chargers if controller is not None else None,
        COUNTER_FILE: counters,
    }
    taken = {}
    for name, owner in owners.items():
        if owner is None or not (source / name).exists():
            continue
        try:
            taken[name.removesuffix(".json")] = owner.take_over(source / name)
        except (OSError, ValueError, TypeError, AttributeError) as err:
            _LOGGER.warning("%s of the export not taken over, learned anew: %s", name, err)
    return taken


@router.post("/import")
async def import_data(request: Request, file: UploadFile, config: bool = False) -> dict[str, Any]:
    """Merge the shadow mode data of an export; with config also take over its configuration (moving)."""
    runner: ShadowRunner = request.app.state.runner
    content = await file.read()
    learned: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = archive.namelist()
                if "shadow.db" not in names:
                    raise HTTPException(status_code=422, detail=t("Export enthält keine shadow.db"))
                if config and "config.json" not in names:
                    raise HTTPException(status_code=422, detail=t("Export enthält keine Konfiguration"))
                wanted = [n for n in ("shadow.db", "config.json", "eeprom_writes.json", *LEARNED_FILES) if n in names]
                # A small zip can unpack to fill the disk
                if sum(archive.getinfo(n).file_size for n in wanted) > IMPORT_MAX_BYTES:
                    raise HTTPException(status_code=422, detail=t("Keine gültige Export-Datei"))
                await asyncio.to_thread(archive.extractall, tmp, wanted)
        except zipfile.BadZipFile as err:
            raise HTTPException(status_code=422, detail=t("Keine gültige Export-Datei")) from err
        if config:
            # Migrated like a stored configuration, so older exports work too
            imported = ConfigStore(Path(tmp), request.app.state.store.known_profiles).load()
        try:
            counts = await asyncio.to_thread(runner.shadow.merge_from, Path(tmp) / "shadow.db")
        except sqlite3.Error as err:
            raise HTTPException(status_code=422, detail=t("Export-Datei nicht lesbar: {error}", error=err)) from err
        if config:
            # Never control right after moving: the old App may still be running
            imported.control.enabled = False
            for device in [*imported.devices, *imported.disabled_devices]:
                # Nor write to a heat pump (design/heat_pump.md 4): switched on again by the user
                device.flow_active = False
            request.app.state.store.save(imported)
            eeprom = Path(tmp) / "eeprom_writes.json"
            if eeprom.exists():
                shutil.copyfile(eeprom, request.app.state.settings.data_dir / "eeprom_writes.json")
            learned = await asyncio.to_thread(_take_over_learned, request, Path(tmp))
        # The forecasts learn from the recording: with the merged one at once, not within the day
        runner.relearn()
        runner.learn_sun(force=True)
        if config:
            runner.request_replan()
    # imported: rows per table; imported_slots stays for the UI of older versions
    return {"imported_slots": counts.get("slots", 0), "imported": counts, "config": config, "learned": learned}


@router.get("/shadow")
async def get_shadow(request: Request, hours: Annotated[int, Query(ge=1, le=90 * 24)] = 48) -> dict[str, Any]:
    """Return recorded planned vs actual slots and their evaluation."""
    runner: ShadowRunner = request.app.state.runner
    since = datetime.now(UTC) - timedelta(hours=hours)
    rows = await asyncio.to_thread(runner.shadow.rows, since)
    longer = await asyncio.to_thread(runner.shadow.rows, datetime.now(UTC) - timedelta(days=FORECAST_QUALITY_DAYS))
    return {
        "status": asdict(runner.status),
        "evaluation": evaluate_shadow(rows),
        "forecast_quality": forecast_quality(longer),
        "rows": rows,
    }
