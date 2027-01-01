"""The FastAPI app: lifespan (HA connection, background loop, control) and the frontend."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime
import hashlib
from pathlib import Path
import secrets
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from sunflow import __version__, energy_charts
from sunflow.config.changes import changed_by
from sunflow.config.models import DeviceConfig
from sunflow.config.store import ConfigError, ConfigStore
from sunflow.control.appliance_start import ApplianceStarter
from sunflow.control.awning import AwningController
from sunflow.control.controller import (
    DeviceAccess,
    PlanController,
    TakeoverMarker,
    device_access,
)
from sunflow.control.journal import ControlJournal
from sunflow.control.reload import ReloadWatchdog
from sunflow.control.vehicle_commands import VehicleCommander
from sunflow.devices.device_test import RestoreMarker
from sunflow.devices.discovery import SnapshotCache
from sunflow.devices.executor import EepromGuard
from sunflow.devices.frozen import FrozenValues
from sunflow.devices.profiles import load_profiles, load_schema
from sunflow.direct.hub import DirectHub
from sunflow.ha import HAClient, HAError, NoHomeAssistant
from sunflow.heat_pump.link import HeatPumpLinks
from sunflow.heat_pump.samples import HeatPumpRecorder
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore
from sunflow.i18n import t
from sunflow.integration_link import announce, eebus_token, integration_token, running_peer
from sunflow.log_state import Conditions
from sunflow.mcp_key import McpKey
from sunflow.planning.legionella import LegionellaWatch
from sunflow.planning.one_time import OneTimeLoads
from sunflow.planning.vehicle_soc import estimator
from sunflow.settings import Settings
from sunflow.shadow.counters import EnergyCounters
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import ShadowStore

from . import mcp
from .analysis import keep_energy_today
from .common import _LOGGER, DEFAULT_MAX_EEPROM_WRITES, router

# On shutdown: longest time for giving all devices back
HAND_BACK_TIMEOUT_S = 15
RECONNECT_DELAYS = (1, 2, 5, 10, 30)
PEER_CHECK_SECONDS = 60
RELOAD_CHECK_SECONDS = 60


def _plan_controller(app: FastAPI, settings: Settings) -> PlanController:
    journal = ControlJournal(settings.data_dir, app.state.ha)

    def access_for(device: DeviceConfig) -> DeviceAccess:
        profile = app.state.profiles.profiles[device.profile]
        limit = profile.get("eeprom_guard", {}).get("max_writes_per_day", DEFAULT_MAX_EEPROM_WRITES)
        guard = EepromGuard(settings.data_dir, limit)
        read = app.state.snapshots.current if device.connection is None else app.state.snapshots.current_direct
        access = device_access(app.state.ha, profile, device, guard, app.state.direct, read)
        return replace(access, journal=journal)

    vehicles = VehicleCommander(
        app.state.ha, lambda: app.state.profiles.vehicles, settings.data_dir, EepromGuard(settings.data_dir, DEFAULT_MAX_EEPROM_WRITES)
    )
    return PlanController(TakeoverMarker(settings.data_dir), access_for, lambda: app.state.profiles.profiles, journal, vehicles)


def _place(config: SunflowConfig) -> dict[str, float] | None:
    """Where the house is without Home Assistant: the first property with a place."""
    return next(
        ({"latitude": s.latitude, "longitude": s.longitude} for s in config.display.sites if s.latitude is not None and s.longitude is not None),
        None,
    )


async def _hand_back_all(app: FastAPI) -> None:
    """Without Sunflow running no plan is followed: the devices go back to their own logic, all at once.

    The Supervisor kills the App after a while (timeout in its config.yaml), so nothing may wait for long.
    """

    async def devices() -> None:
        await app.state.controller.release_all(app.state.store.load())

    async def heat_pump() -> None:
        # One this App switched off gets back to heating, also while the other App runs (design/heat_pump.md 11)
        flow = getattr(app.state.runner.heat_pump, "flow", None)
        if flow is not None:
            await flow.hand_back_all(datetime.now(UTC))

    async def awnings() -> None:
        runner = app.state.runner
        if runner.awnings is not None and runner.snapshots is not None:
            await runner.awnings.roll_in((await runner.snapshots.get()).states)

    results = await asyncio.gather(
        *(asyncio.wait_for(job(), HAND_BACK_TIMEOUT_S) for job in (devices, heat_pump, awnings)), return_exceptions=True
    )
    for err in (r for r in results if isinstance(r, Exception)):
        _LOGGER.error("Handing back on shutdown failed: %s", str(err) or type(err).__name__, exc_info=err)


async def _keep_connected(client: HAClient) -> None:
    """Reconnect to Home Assistant with increasing delays."""
    attempt = 0
    while True:
        if not client.connected:
            try:
                await client.connect()
                attempt = 0
            except Exception as err:  # noqa: BLE001 - the keeper must never die
                delay = RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)]
                _LOGGER.warning("%s, retrying in %ss", err, delay)
                attempt += 1
                await asyncio.sleep(delay)
                continue
        await asyncio.sleep(1)


async def _watch_integrations(app: FastAPI) -> None:
    """Reload the integration of a device that stays silent, where the user allowed it."""
    watchdog: ReloadWatchdog = app.state.reload_watchdog
    while True:
        await asyncio.sleep(RELOAD_CHECK_SECONDS)
        if not app.state.ha.connected:
            continue
        try:
            snapshot = await app.state.snapshots.get()
            busy = {device_id for device_id, (_, task) in app.state.device_tests.items() if not task.done()}
            await watchdog.check(app.state.store.load(), snapshot, datetime.now(UTC), busy)
        except Exception:  # noqa: BLE001 - the watchdog must never die
            _LOGGER.exception("Checking for silent devices failed")


async def _watch_peer(app: FastAPI, supervisor_token: str, port: int) -> None:
    """Stand aside while the other Sunflow App (stable or Edge) runs; announce to the integration otherwise."""
    announced = False
    conditions = Conditions(_LOGGER)
    while True:
        try:
            peer = await running_peer(supervisor_token)
        except Exception as err:  # noqa: BLE001 - the watcher must never die; without an answer nothing changes
            conditions.failed("peer", "Checking for another Sunflow App failed: %s", str(err) or type(err).__name__)
            await asyncio.sleep(PEER_CHECK_SECONDS)
            continue
        conditions.ok("peer")
        if peer:
            if not app.state.controller.blocked:
                _LOGGER.warning("%s is running as well: not controlling and not announcing", peer)
            app.state.controller.blocked = t(
                "Die App „{name}“ läuft ebenfalls – diese steuert nichts. Bitte nur eine Sunflow-App starten.", name=peer
            )
            announced = False
        else:
            app.state.controller.blocked = None
            # The integration follows the App that announced last
            if not announced:
                await announce(supervisor_token, port, app.state.integration_token)
                announced = True
        await asyncio.sleep(PEER_CHECK_SECONDS)


# The Supervisor's Ingress proxy, and local calls inside the container
INGRESS_CLIENTS = {"172.30.32.2", "127.0.0.1"}
# Health for the integration; the MCP server checks its own token
OPEN_PATHS = {"/api/v1/health", "/mcp"}


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the FastAPI application."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings is None:
            yield
            return
        app.state.settings = settings
        app.state.integration_token = integration_token(settings.data_dir)
        app.state.eebus_token = eebus_token(settings.data_dir)
        app.state.mcp_key = McpKey(settings.data_dir)
        app.state.store = ConfigStore(settings.data_dir, lambda: app.state.profiles.profiles)
        estimator.load(settings.data_dir)
        energy_charts.CACHE.load(settings.data_dir)
        app.state.profiles = load_profiles(
            settings.profiles_dir, load_schema(settings.schema_dir), settings.schema_dir
        )
        app.state.ha = (
            HAClient(settings.ha_websocket_url, settings.ha_token)
            if settings.ha_token
            else NoHomeAssistant(lambda: _place(app.state.store.load()))
        )
        if not app.state.ha.configured:
            _LOGGER.info("No Home Assistant set up (SUNFLOW_HA_TOKEN): only directly connected devices")
        app.state.direct = DirectHub()
        app.state.direct.tokens["eebus"] = app.state.eebus_token
        app.state.direct.start(lambda: (app.state.store.load(), app.state.profiles))
        app.state.snapshots = SnapshotCache(
            app.state.ha, direct=app.state.direct, live=True,
            frozen=FrozenValues(lambda: (app.state.store.load(), app.state.profiles.profiles)),
        )
        app.state.device_tests = {}
        app.state.restore_marker = RestoreMarker(settings.data_dir)
        keeper = asyncio.create_task(_keep_connected(app.state.ha))
        shadow = ShadowStore(settings.data_dir)
        app.state.runner = ShadowRunner(app.state.ha, app.state.store, app.state.profiles, shadow, app.state.snapshots)
        app.state.controller = app.state.runner.controller = _plan_controller(app, settings)
        app.state.runner.heat_pump = HeatPumpRecorder(
            shadow, lambda: app.state.profiles.profiles, HeatPumpLinks(app.state.controller.journal), app.state.controller.journal
        )
        app.state.runner.heat_pump.flow = FlowShadow(HeatPumpStateStore(settings.data_dir), app.state.ha, settings.data_dir)
        # Another Sunflow App running: the heat pump is not written to either
        app.state.runner.heat_pump.flow.halt = lambda: app.state.controller.blocked
        app.state.snapshots.add_state_listener(app.state.runner.heat_pump.on_state_changed)
        app.state.runner.awnings = AwningController(app.state.ha)
        app.state.runner.awnings.halt = lambda: app.state.controller.blocked
        app.state.runner.legionella = LegionellaWatch(settings.data_dir)
        app.state.runner.counters = EnergyCounters(settings.data_dir)
        app.state.loads = OneTimeLoads(settings.data_dir)
        app.state.runner.starter = ApplianceStarter(app.state.ha, app.state.loads, app.state.runner.appliances)
        app.state.runner.starter.halt = lambda: app.state.controller.blocked
        config = app.state.store.load()
        _LOGGER.info(
            "Sunflow %s started: %d devices, %s, %d profiles",
            __version__, len(config.devices), "controlling" if config.control.enabled else "planning only (shadow mode)",
            len(app.state.profiles.profiles),
        )
        runner_task = asyncio.create_task(app.state.runner.run())
        app.state.reload_watchdog = ReloadWatchdog(
            app.state.ha, lambda: app.state.profiles.profiles, app.state.controller.journal
        )
        reload_task = asyncio.create_task(_watch_integrations(app))
        energy_task = asyncio.create_task(keep_energy_today(app))
        peer_task = (
            asyncio.create_task(_watch_peer(app, settings.supervisor_token, settings.port))
            if settings.supervisor_token
            else None
        )
        try:
            yield
        finally:
            for task in (reload_task, energy_task):
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            if peer_task is not None:
                peer_task.cancel()
                with suppress(asyncio.CancelledError):
                    await peer_task
            runner_task.cancel()
            with suppress(asyncio.CancelledError):
                await runner_task
            await _hand_back_all(app)
            estimator.save()
            shadow.close()
            # A running device test restores self-consumption when cancelled
            for _, task in app.state.device_tests.values():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            keeper.cancel()
            with suppress(asyncio.CancelledError):
                await keeper
            await app.state.direct.stop()
            await app.state.ha.close()

    app = FastAPI(title="Sunflow", version=__version__, lifespan=lifespan)
    app.include_router(router)
    app.include_router(mcp.router)

    @app.exception_handler(HAError)
    async def ha_error(request: Request, err: HAError) -> JSONResponse:
        return JSONResponse({"detail": f"Home Assistant: {err}"}, status_code=502)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, err: RequestValidationError) -> JSONResponse:
        # Leave out the rejected input: NaN or Infinity cannot be serialized as JSON
        errors = [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in err.errors()]
        return JSONResponse({"detail": errors}, status_code=422)

    @app.exception_handler(ConfigError)
    async def config_error(request: Request, err: ConfigError) -> JSONResponse:
        return JSONResponse({"detail": str(err)}, status_code=503)

    @app.middleware("http")
    async def mcp_token_only(request: Request, call_next: Any) -> Any:
        # The MCP server only reads, but what it reads is private: always its own token, and that token nowhere else
        key: McpKey | None = getattr(app.state, "mcp_key", None)
        authorized = key is not None and key.matches(request.headers.get("authorization", ""))
        if (request.url.path == "/mcp") != authorized:
            if request.url.path == "/mcp":
                return JSONResponse({"detail": "MCP token required"}, status_code=401)
            return JSONResponse({"detail": "The MCP token is only valid for /mcp"}, status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def note_source(request: Request, call_next: Any) -> Any:
        # For the log of changed settings; a tool's own request inside the process keeps "mcp"
        if request.url.path == "/mcp":
            changed_by.set("mcp")
        elif secrets.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {getattr(app.state, 'integration_token', None)}".encode()
        ):
            changed_by.set("integration")
        return await call_next(request)

    if settings is not None and settings.ingress_only:

        @app.middleware("http")
        async def ingress_only(request: Request, call_next: Any) -> Any:
            # Port 8099 is reachable by every container on the hassio network; without
            # this, any of them could change the configuration or start the device test
            client = request.client.host if request.client else None
            token = getattr(app.state, "integration_token", None)
            authorized = token is not None and secrets.compare_digest(
                request.headers.get("authorization", ""), f"Bearer {token}"
            )
            if client not in INGRESS_CLIENTS and not authorized and request.url.path not in OPEN_PATHS:
                return JSONResponse({"detail": "Only available through Home Assistant"}, status_code=403)
            return await call_next(request)

    if settings is not None and settings.require_token and not settings.ingress_only:

        @app.middleware("http")
        async def wrong_token(request: Request, call_next: Any) -> Any:
            # The browser sends no token: only a wrong one is refused
            header = request.headers.get("authorization")
            if (
                header
                and request.url.path not in OPEN_PATHS
                and not secrets.compare_digest(header, f"Bearer {app.state.integration_token}")
            ):
                return JSONResponse({"detail": "Wrong integration token"}, status_code=403)
            return await call_next(request)

    if settings is not None and settings.frontend_dir.is_dir():
        add_frontend(app, settings.frontend_dir)
    return app


def frontend_version(frontend_dir: Path) -> str:
    """Return a hash over all frontend files; changes with every edit."""
    digest = hashlib.sha256()
    for path in sorted(frontend_dir.rglob("*")):
        if path.is_file():
            digest.update(str(path.relative_to(frontend_dir)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def add_frontend(app: FastAPI, frontend_dir: Path) -> None:
    """Serve the frontend below a versioned path.

    There is no build step producing hashed file names, so all assets are
    served under /assets/<version>/. Relative module imports stay inside
    that prefix, so a browser can never mix cached files of an old version.
    """
    root = frontend_dir.resolve()

    @app.get("/", include_in_schema=False)
    async def index() -> HTMLResponse:
        html = (root / "index.html").read_text()
        html = html.replace("__ASSETS__", f"assets/{frontend_version(root)}")
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    @app.get("/assets/{version}/{path:path}", include_in_schema=False)
    async def asset(version: str, path: str) -> FileResponse:
        file = (root / path).resolve()
        if not file.is_relative_to(root) or not file.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(
            file, headers={"Cache-Control": "public, max-age=31536000, immutable"}
        )
