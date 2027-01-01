"""Live view: current flows, consumers and weather."""

import asyncio
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from sunflow import i18n, pvgis
from sunflow.config.models import DisplaySettings, SceneSettings, SunflowConfig
from sunflow.config.plan_hints import plan_hints
from sunflow.config.plan_pictures import PlanPictures
from sunflow.config.shading import SHADING_FILE, SiteShading, shading_key, summary as shading_summary
from sunflow.config.site import STORED, SiteScene, deviation, orientations, placed
from sunflow.devices.areas import areas_with_entities, room_kind
from sunflow.devices.battery_modules import battery_modules
from sunflow.devices.discovery import Snapshot
from sunflow.devices.optimizers import optimizers as optimizer_list
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.site import (
    device_kind,
    device_parameters,
    pv_output_roles,
    pv_strings,
    site_status,
)
from sunflow.devices.site_values import site_values
from sunflow.ha import HAError
from sunflow.log_state import load_json
from sunflow.planning.plan import weather_entity
from sunflow.planning.pv_sun import site_orientation
from sunflow.planning.vehicle_soc import estimator
from sunflow.planning.vehicles import vehicle_at

from .common import _library, _local_tz, _snapshot

_LOGGER = logging.getLogger(__name__)

router = APIRouter()

SITE_HISTORY_FILE = "site_history.json"
# Earlier scenes kept, so a change by hand or by an assistant can be taken back
SITE_HISTORY_SIZE = 20
SITE_CLIMATE_FILE = "site_climate.json"
SITE_MAX = 12


@router.get("/live")
async def get_live(request: Request) -> dict[str, Any]:
    """Current power flows (W; battery + = charging, grid + = import).

    Components that are not configured are null or empty, so the view adapts:
    no PV, no battery, several batteries (combined), grid and load from any
    device that measures them.
    """
    config = request.app.state.store.load()
    profiles = _library(request).profiles
    snapshot = await _snapshot(request)
    site = site_status(config.devices, profiles, snapshot, measured_by=config.measured_by)
    by_id = {d.id: d for d in config.devices}
    # Measured, else from the balance: the same values as recorded and planned with
    values = site_values(config, profiles, snapshot, site)
    pv: list[dict[str, Any]] = []
    batteries: list[dict[str, Any]] = []
    consumers: list[dict[str, Any]] = []
    appliances: list[dict[str, Any]] = []
    grid_w, load_w = values["grid"].value, values["load"].value
    # Unit and decimals of the source entities, so values look like in Home Assistant
    displays: dict[str, dict[str, Any] | None] = {"grid": values["grid"].display, "load": values["load"].display}
    # What the plan wants from each battery now (several batteries get their own actions)
    runner = getattr(request.app.state, "runner", None)
    latest = getattr(runner, "latest", None)
    now = datetime.now(UTC)
    slot = next((s for s in latest.plan.slots if s.start <= now < s.end), None) if latest is not None else None
    for status in site.devices:
        device = by_id[status.device_id]
        profile = profiles[device.profile]
        roles = {r.role: r for r in status.roles}

        def value(role: str) -> float | None:
            return roles[role].value if role in roles else None

        def display(role: str) -> dict[str, Any] | None:
            return roles[role].display if role in roles and roles[role].entity_id else None

        capabilities = status.capabilities
        if "pv" in capabilities:
            # Kept at night: inverters without sun often report "unavailable", that is 0 W
            pv.append(
                {
                    "name": device.name,
                    "power_w": status.pv_output or 0.0,
                    "available": status.pv_output is not None,
                    "display": next((display(r) for r in pv_output_roles(capabilities) if value(r) is not None), None)
                    or next((display(r) for r in pv_output_roles(capabilities) if display(r)), None),
                    "device_id": device.id,
                    "strings": pv_strings(roles, whole=True),
                }
            )
        # The node stays without readings, e.g. while the inverter restarts
        if "battery" in capabilities:
            params = {
                p["name"]: p["effective"]
                for p in device_parameters(profile, device, snapshot, config.battery_modules.get(device.id))
            }
            share = slot.batteries.get(device.id) if slot is not None else None
            batteries.append(
                {
                    "device_id": device.id,
                    "name": device.name,
                    "short_name": device.short_name or short_name(device.name),
                    "action": share.action if share is not None else None,
                    "action_power_w": share.action_power_w if share is not None else None,
                    "soc_pct": value("battery_soc"),
                    "capacity_wh": params.get("capacity_wh"),
                    "power_w": value("battery_power"),
                    "display": display("battery_power"),
                }
            )
        if "appliance" in capabilities:
            # Only measured (washing machine, stove …): for pictures of the site, not planned
            appliances.append(
                {"device_id": device.id, "name": device.name, "power_w": value("power"), "display": display("power")}
            )
        if "loadpoint" in capabilities or "load" in capabilities:
            kind = device_kind(profile, device, snapshot) or "load"
            # A wallbox with assigned vehicles shows the car it recognized, with the car's own SoC
            vehicle, vehicle_soc = None, None
            if kind == "vehicle":
                recognized, vehicle_soc = vehicle_at(config, device, roles, snapshot.states)
                vehicle = recognized.vehicle
            consumers.append(
                {
                    "device_id": device.id,
                    "name": device.name,
                    "kind": kind,
                    "power_w": value("charge_power") if "loadpoint" in capabilities else value("power"),
                    "display": display("charge_power" if "loadpoint" in capabilities else "power"),
                    "level": vehicle_soc if vehicle_soc is not None else value("vehicle_soc"),
                    # Between the car's reports, from what was charged since
                    "level_estimated": vehicle is not None and vehicle_soc is not None and estimator.soc(vehicle, snapshot.states)[1],
                    "vehicle": vehicle.name if vehicle else None,
                    "level_unit": {"heater": "°C", "vehicle": "%"}.get(kind),
                    "charging": roles["charging"].raw_state == "on" if "charging" in roles else None,
                    "connected": roles["connected"].raw_state == "on" if "connected" in roles else None,
                }
            )
    # Batteries with modules open the module view
    module_counts = {b["device_id"]: len(b["modules"]) for b in battery_modules(config, _library(request), snapshot)}
    for battery in batteries:
        battery["modules"] = module_counts.get(battery["device_id"], 0)
    # Strings with optimizers open the roof view; the forecast plane names the roof face
    assigned = optimizer_counts(config, _library(request), snapshot)
    planes = {key: plane.display_name for plane in config.forecast_planes for key in plane.strings}
    for plant in pv:
        for string in plant["strings"]:
            key = f"{plant['device_id']}:{string['index']}"
            string["optimizers"] = assigned.get(key, 0)
            string["plane"] = planes.get(key)
        # The whole PV input as string only where something hangs on it (else the roof key stays the plant's)
        plant["strings"] = [s for s in plant["strings"] if not s.get("whole") or s["optimizers"] or s["plane"]]
    return {
        "time": datetime.now(UTC).isoformat(),
        "pv": pv,
        "pv_w": sum(p["power_w"] for p in pv) if pv else None,
        "battery": combine_batteries(batteries),
        # Each battery with its device: the 3D view puts it next to its inverter
        "batteries": batteries,
        "grid_w": grid_w,
        "load_w": load_w,
        # "measured", "calculated" (from the balance) or None
        "origins": {"grid": values["grid"].origin, "load": values["load"].origin},
        "consumers": consumers,
        "appliances": appliances,
        # Inverter and battery losses, averaged over the last minutes (single readings are not in step)
        "losses_w": runner.recent_losses()
        if (runner := getattr(request.app.state, "runner", None)) and values["load"].origin == "measured"
        else None,
        "displays": displays,
        # Not fetched when no screen shows it
        "weather": await _live_weather(request, config, snapshot)
        if config.display.weather_mobile or config.display.weather_desktop
        else None,
        "display": config.display.model_dump(),
        # Devices whose values stand still and do not count
        "frozen": [
            {"device_id": d.id, "name": d.name, "since": snapshot.frozen[d.ha_device_id].isoformat()}
            for d in config.devices
            if d.ha_device_id in snapshot.frozen
        ],
    }


def optimizer_counts(config: SunflowConfig, library: ProfileLibrary, snapshot: Snapshot) -> dict[str, int]:
    """Number of optimizers per string key."""
    counts: dict[str, int] = {}
    for optimizer in optimizer_list(config, library, snapshot)[0]:
        if optimizer.string:
            counts[optimizer.string] = counts.get(optimizer.string, 0) + 1
    return counts


@router.get("/config/display")
async def get_display(request: Request) -> dict[str, Any]:
    """What the pages show."""
    return request.app.state.store.load().display.model_dump()


@router.put("/config/display")
async def set_display(request: Request, body: DisplaySettings) -> dict[str, Any]:
    """Choose what the pages show."""
    store = request.app.state.store
    config = store.load()
    language_changed = config.display.language != body.language
    # Pinned in the control tab; the display settings page does not send them
    if "live_controls" not in body.model_fields_set:
        body.live_controls = config.display.live_controls
    # Set on its own card (PUT /config/display/scene)
    if "scene" not in body.model_fields_set:
        body.scene = config.display.scene
    # Set in the property scenes' editor (PUT /scene)
    if "sites" not in body.model_fields_set:
        body.sites = config.display.sites
    config.display = body
    store.save(config)
    if language_changed:
        await i18n.update_language(request.app.state.ha, body.language)
        # Plan notices are written in the language of their plan
        if (runner := getattr(request.app.state, "runner", None)) is not None:
            runner.request_replan()
    return body.model_dump()


@router.put("/config/display/scene")
async def set_scene(request: Request, body: SceneSettings) -> dict[str, Any]:
    """Place strings, inverters and consumers in the house pictures."""
    store = request.app.state.store
    config = store.load()
    config.display.scene = body
    store.save(config)
    return body.model_dump()


def _scene_planes(request: Request, config: SunflowConfig, snapshot: Snapshot) -> list[dict[str, Any]]:
    """The forecast planes with an inverter: direction, tilt and capacity as entered at Solcast, and the
    optimizers on their strings in order (row by row), from which the number of modules is proposed."""
    capacities = {
        state.get("attributes", {}).get("resource_id"): state.get("attributes", {})
        for state in snapshot.states.values()
        if state.get("attributes", {}).get("resource_id")
    }
    by_string: dict[str, list[Any]] = {}
    try:
        for optimizer in optimizer_list(config, _library(request), snapshot)[0]:
            if optimizer.string:
                by_string.setdefault(optimizer.string, []).append(optimizer)
    except (HAError, KeyError, TypeError, ValueError) as err:
        _LOGGER.debug("Optimizers unavailable for the property scene: %s", err)
    planes = []
    for plane in config.forecast_planes:
        if not plane.device_id:
            continue
        attributes = capacities.get(plane.ref, {})
        capacity = attributes.get("capacity_dc") or attributes.get("capacity")
        planes.append({
            "key": plane.key,
            "name": plane.display_name,
            "device_id": plane.device_id,
            "strings": plane.strings,
            **(site_orientation(snapshot, plane.ref) or {}),
            "capacity_kw": float(capacity) if isinstance(capacity, int | float) else None,
            "optimizers": {
                string: [o.id for o in sorted(by_string.get(string, []), key=lambda o: (-(o.row or 0), o.col or 0))]
                for string in plane.strings
                if by_string.get(string)
            },
            # For choosing the optimizer of each module in the editor
            "optimizer_names": {o.id: o.label or o.name for string in plane.strings for o in by_string.get(string, [])},
        })
    return planes


def _scene_orientations(site: SiteScene | None, planes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each PV array's direction and tilt in the scene, against its plane's."""
    if site is None:
        return []
    by_key = {plane["key"]: plane for plane in planes}
    return [
        entry | {"deviation": deviation(entry, by_key[entry["plane"]]) if entry["plane"] in by_key else None}
        for entry in orientations(site)
    ]


async def _home_location(request: Request) -> dict[str, Any] | None:
    """Where Home Assistant is; None when it does not tell."""
    try:
        ha_config = await request.app.state.ha.command("get_config")
        return {"latitude": ha_config["latitude"], "longitude": ha_config["longitude"], "elevation": ha_config.get("elevation")}
    except (HAError, KeyError, TypeError) as err:
        _LOGGER.debug("Location unavailable for the property scene: %s", err)
        return None


def _scene_location(site: SiteScene | None, home: dict[str, Any] | None) -> dict[str, Any] | None:
    """Where the sun stands for a property: its own place, else Home Assistant's."""
    if site is None or site.latitude is None or site.longitude is None:
        return home
    return {"latitude": site.latitude, "longitude": site.longitude, "elevation": site.altitude if site.altitude is not None else (home or {}).get("elevation")}


def _zones(snapshot: Snapshot) -> list[dict[str, Any]]:
    """Home Assistant's zones with their place, to take a property's location from."""
    zones = []
    for entity_id, state in snapshot.states.items():
        attributes = state.get("attributes") or {}
        if entity_id.startswith("zone.") and attributes.get("latitude") is not None and attributes.get("longitude") is not None:
            zones.append({"name": attributes.get("friendly_name") or entity_id.removeprefix("zone."), "latitude": attributes["latitude"], "longitude": attributes["longitude"]})
    return sorted(zones, key=lambda zone: zone["name"].lower())


# How far back the measured consumption is taken for the self-use estimate of the property page
USAGE_DAYS = 365


def usage_profile(rows: list[dict[str, Any]], tz: Any) -> dict[str, Any]:
    """Measured consumption as kWh per hour of an average day in each month (local time), and the mean import price paid.

    rows: recorded slots with start (ISO), actual_load_w and planned_price (€/kWh); months without
    data stay None, so the page knows what it lacks.
    """
    sums = [[0.0] * 24 for _ in range(12)]
    counts = [[0] * 24 for _ in range(12)]
    prices: list[float] = []
    for row in rows:
        if row.get("actual_load_w") is None:
            continue
        local = datetime.fromisoformat(row["start"]).astimezone(tz)
        sums[local.month - 1][local.hour] += row["actual_load_w"]
        counts[local.month - 1][local.hour] += 1
        if row.get("planned_price") is not None:
            prices.append(row["planned_price"])
    load = [
        [round(total / count / 1000, 3) if count else None for total, count in zip(month, number, strict=True)]
        for month, number in zip(sums, counts, strict=True)
    ]
    return {"load_kwh": [month if all(value is not None for value in month) else None for month in load],
            "import_eur": round(sum(prices) / len(prices), 4) if prices else None}


@router.get("/scene/usage")
async def get_scene_usage(request: Request) -> dict[str, Any]:
    """Consumption and prices for the self-use and payback estimate of the property page: per month the kWh of each hour of an average day, measured over the last year, the mean import price paid, the feed-in rate and the batteries' capacity."""
    config = request.app.state.store.load()
    runner = getattr(request.app.state, "runner", None)
    rows = await asyncio.to_thread(runner.shadow.rows, datetime.now(UTC) - timedelta(days=USAGE_DAYS)) if runner is not None else []
    result = usage_profile(rows, await _local_tz(request))
    if result["import_eur"] is None and config.tariff.fixed_price_ct is not None:
        result["import_eur"] = config.tariff.fixed_price_ct / 100
    rates = [feed_in.rate_ct_per_kwh for feed_in in config.feed_in.values() if feed_in.rate_ct_per_kwh is not None]
    result["feed_in_eur"] = round(sum(rates) / len(rates) / 100, 4) if rates else None
    return result


@router.get("/scene/awnings")
async def get_scene_awnings(request: Request) -> list[dict[str, Any]]:
    """What Sunflow decided last for each awning it moves or watches (dry run): position, target, reason, wind and rain."""
    runner = getattr(request.app.state, "runner", None)
    awnings = getattr(runner, "awnings", None)
    return awnings.status() if awnings is not None else []


@router.get("/scene/entities")
async def get_scene_entities(request: Request, ids: str | None = None) -> list[dict[str, Any]]:
    """Home Assistant's entities to bind to objects of a scene: with ids (comma separated) their state, else all of them to choose from."""
    snapshot = await _snapshot(request)
    wanted = [entity_id for entity_id in (ids or "").split(",") if entity_id] if ids else sorted(snapshot.states)
    result = []
    for entity_id in wanted:
        state = snapshot.states.get(entity_id)
        if state is None:
            continue
        attributes = state.get("attributes") or {}
        entry: dict[str, Any] = {"entity_id": entity_id, "name": attributes.get("friendly_name") or entity_id}
        if ids:
            entry |= {
                "state": state.get("state"), "unit": attributes.get("unit_of_measurement"), "position": attributes.get("current_position"),
                "kind": room_kind(entity_id, attributes), "temperature": attributes.get("current_temperature"),
            }
        result.append(entry)
    return result


@router.get("/scene/areas")
async def get_scene_areas(request: Request) -> list[dict[str, Any]]:
    """Home Assistant's areas to connect the rooms of a building to, each with the entities that tell something of a room."""
    try:
        areas = await request.app.state.ha.get_areas()
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    return areas_with_entities(areas, await _snapshot(request))


@router.get("/scene")
async def get_site_scene(request: Request, id: str | None = None) -> dict[str, Any]:  # noqa: A002
    """A property scene (the first without an id) with what it needs: the location (sun), the roof planes, the schema, and all properties there are."""
    config = request.app.state.store.load()
    snapshot = await _snapshot(request)
    site = config.display.site(id)
    if id is not None and site is None:
        raise HTTPException(status_code=404, detail=f"No property {id}")
    planes = _scene_planes(request, config, snapshot)
    home = await _home_location(request)
    return {
        # The property's own place where it has one, else Home Assistant's (home); zones to choose a place from
        "location": _scene_location(site, home),
        "home": home,
        "zones": _zones(snapshot),
        "planes": planes,
        "scenes": [{"id": other.id, "name": other.name} for other in config.display.sites],
        # What each property shows already: a further one proposes the rest
        "placed": {other.id: placed(other) for other in config.display.sites},
        # Rooms that do not fit their building, as the check of a scene tells them
        "hints": plan_hints(site) if site else [],
        "site": site.model_dump() if site else None,
        "orientations": _scene_orientations(site, planes),
        # The shading of the modules as last computed, and the key of the scene as it is: another key in the shading means it is stale
        "shading": _stored_shading(request).get(site.id) if site else None,
        "shading_key": shading_key(site, _scene_location(site, home)) if site else None,
        # Climate data from PVGIS, where the user allowed asking for it (pvgis) and did
        "pvgis": config.display.pvgis,
        "climate": _stored_climate(request).get(site.id) if site else None,
        "schema": SiteScene.model_json_schema(),
        "earlier": len(_site_history(request)[1].get(site.id, [])) if site else 0,
    }


@router.post("/scene/check")
async def check_site_scene(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """Check a scene without keeping it: the scene as it would be stored with hints on rooms that do not fit their building, or what is wrong where."""
    try:
        site = SiteScene.model_validate(body)
    except ValidationError as err:
        return {"errors": [{"loc": list(error["loc"]), "message": error["msg"]} for error in err.errors()]}
    planes = _scene_planes(request, request.app.state.store.load(), await _snapshot(request))
    key = shading_key(site, _scene_location(site, await _home_location(request)))
    # Errors and hints first: an assistant's client may cut a long answer
    return {"errors": [], "hints": plan_hints(site), "site": site.model_dump(), "orientations": _scene_orientations(site, planes), "shading_key": key}


def _site_history(request: Request) -> tuple[Path, dict[str, list[dict[str, Any]]]]:
    """Earlier versions per property id."""
    path = request.app.state.store.data_dir / SITE_HISTORY_FILE
    history = load_json(path, {})
    # The first prototype kept one list for its one scene
    if isinstance(history, list):
        history = {"main": history}
    return path, history if isinstance(history, dict) else {}


def _remember(request: Request, site: SiteScene) -> None:
    path, history = _site_history(request)
    history[site.id] = [*history.get(site.id, []), site.model_dump()][-SITE_HISTORY_SIZE:]
    path.write_text(json.dumps(history))


def _drop_lost_pictures(request: Request, site: SiteScene) -> None:
    """Delete the plan pictures of buildings that neither the scene nor an earlier version of it holds."""
    earlier = _site_history(request)[1].get(site.id, [])
    known = {str(entry.get("id")) for version in earlier for entry in version.get("objects", [])}
    PlanPictures(request.app.state.store.data_dir).keep_only(site.id, known | {entry.id for entry in site.objects})


@router.put("/scene")
async def set_site_scene(request: Request, body: SiteScene) -> dict[str, Any]:
    """Keep a property scene as edited (in the editor or by an assistant): the one with its id, else a further one. The version before stays restorable."""
    store = request.app.state.store
    config = store.load()
    previous = config.display.site(body.id)
    if previous is None:
        if len(config.display.sites) >= SITE_MAX:
            raise HTTPException(status_code=409, detail=f"No more than {SITE_MAX} properties")
        config.display.sites.append(body)
    else:
        if previous != body:
            _remember(request, previous)
        config.display.sites[config.display.sites.index(previous)] = body
    store.save(config)
    _drop_lost_pictures(request, body)
    return body.model_dump()


@router.delete("/scene/{site_id}")
async def delete_site_scene(request: Request, site_id: str) -> dict[str, Any]:
    """Remove a property scene; it stays restorable by undo with its id."""
    store = request.app.state.store
    config = store.load()
    site = config.display.site(site_id)
    if site is None:
        raise HTTPException(status_code=404, detail=f"No property {site_id}")
    _remember(request, site)
    config.display.sites.remove(site)
    store.save(config)
    path, shadings = _shading_file(request)
    if shadings.pop(site_id, None) is not None:
        path.write_text(json.dumps(shadings))
    path, climates = _climate_file(request)
    if climates.pop(site_id, None) is not None:
        path.write_text(json.dumps(climates))
    # Private: gone with the property, also where that is brought back
    PlanPictures(store.data_dir).keep_only(site_id, set())
    return {"scenes": [{"id": other.id, "name": other.name} for other in config.display.sites]}


@router.post("/scene/undo")
async def undo_site_scene(request: Request, id: str | None = None) -> dict[str, Any]:  # noqa: A002
    """Bring back the version of a property stored before its last change (or the property itself after it was removed)."""
    store = request.app.state.store
    config = store.load()
    current = config.display.site(id)
    site_id = id or (current.id if current else "main")
    path, history = _site_history(request)
    earlier = history.get(site_id, [])
    if not earlier:
        raise HTTPException(status_code=409, detail="No earlier scene stored")
    site = SiteScene.model_validate(earlier.pop(), context=STORED)
    current = config.display.site(site_id)
    if current is None:
        config.display.sites.append(site)
    else:
        config.display.sites[config.display.sites.index(current)] = site
    store.save(config)
    path.write_text(json.dumps(history))
    return {"hints": plan_hints(site), "site": site.model_dump(), "earlier": len(earlier)}


def _shading_file(request: Request) -> tuple[Path, dict[str, Any]]:
    path = request.app.state.store.data_dir / SHADING_FILE
    stored = load_json(path, {})
    return path, stored if isinstance(stored, dict) else {}


def _stored_shading(request: Request) -> dict[str, Any]:
    """The shading computed per property id."""
    return _shading_file(request)[1]


@router.put("/scene/shading")
async def set_site_shading(request: Request, body: SiteShading, id: str = "main") -> dict[str, Any]:  # noqa: A002
    """Keep the shading of a property's modules as the browser computed it from the scene."""
    site = request.app.state.store.load().display.site(id)
    path, shadings = _shading_file(request)
    shadings[id] = body.model_dump(mode="json")
    path.write_text(json.dumps(shadings))
    current = shading_key(site, _scene_location(site, await _home_location(request))) if site else None
    return {"stale": body.key != current}


@router.get("/scene/shading")
async def get_site_shading(request: Request, id: str | None = None, modules: bool = False) -> dict[str, Any]:  # noqa: A002
    """The shading of a property's PV arrays (the first without an id), computed in the browser from its scene.

    Per array each module's yearly loss of direct light and the array's light per sun cell; with
    modules also every module's own cells. stale: the scene changed since it was computed.
    """
    site = request.app.state.store.load().display.site(id)
    if site is None:
        raise HTTPException(status_code=404, detail=f"No property {id}" if id else "No property yet")
    stored = _stored_shading(request).get(site.id)
    if stored is None:
        return {"computed": None, "arrays": [], "hint": "Not computed yet: open the property page and compute the shading there."}
    shading = SiteShading.model_validate(stored)
    stale = shading.key != shading_key(site, _scene_location(site, await _home_location(request)))
    return (stored if modules else shading_summary(shading)) | {"stale": stale}


def _climate_file(request: Request) -> tuple[Path, dict[str, Any]]:
    path = request.app.state.store.data_dir / SITE_CLIMATE_FILE
    stored = load_json(path, {})
    return path, stored if isinstance(stored, dict) else {}


def _stored_climate(request: Request) -> dict[str, Any]:
    """The climate data fetched per property id."""
    return _climate_file(request)[1]


@router.put("/scene/climate/consent")
async def set_climate_consent(request: Request, body: dict[str, bool]) -> dict[str, Any]:
    """Allow or forbid asking PVGIS for climate data: the user's own decision, never taken for them."""
    store = request.app.state.store
    config = store.load()
    config.display.pvgis = bool(body.get("allowed"))
    store.save(config)
    _LOGGER.info("Asking PVGIS for climate data is %s", "allowed" if config.display.pvgis else "no longer allowed")
    return {"pvgis": config.display.pvgis}


@router.post("/scene/climate")
async def fetch_site_climate(request: Request, body: SiteScene) -> dict[str, Any]:
    """Fetch the climate data of a property's place from PVGIS for the scene as it is edited, and keep it.

    Only when the user allowed it. Sent are the place, rounded to about a kilometre, and the tilt
    and direction of each PV face; nothing else leaves the home network.
    """
    if not request.app.state.store.load().display.pvgis:
        raise HTTPException(status_code=403, detail=i18n.t("Klimadaten von PVGIS sind nicht freigegeben"))
    location = _scene_location(body, await _home_location(request))
    if location is None:
        raise HTTPException(status_code=422, detail=i18n.t("Ohne Standort gibt es keine Klimadaten"))
    try:
        climate = await pvgis.fetch(location["latitude"], location["longitude"], pvgis.faces_of(body))
    except pvgis.PvgisError as err:
        _LOGGER.warning("Climate data from PVGIS not available: %s", err)
        raise HTTPException(status_code=502, detail=i18n.t("PVGIS antwortet nicht wie erwartet: {error}", error=str(err))) from err
    path, climates = _climate_file(request)
    climates[body.id] = climate
    path.write_text(json.dumps(climates))
    _LOGGER.info("Climate data fetched from PVGIS for property %s (%d faces)", body.id, len(climate["faces"]))
    return climate


@router.get("/language")
async def get_language(request: Request) -> dict[str, Any]:
    """The language of the App's texts, before the page loads its modules."""
    setting = request.app.state.store.load().display.language
    return {"language": await i18n.update_language(request.app.state.ha, setting), "setting": setting}


WEATHER_CACHE = timedelta(minutes=10)


# As far as the integration forecasts; the UI scrolls through them
WEATHER_HOURS = 48


WEATHER_DAYS = 16


async def _forecast(request: Request, entity_id: str, kind: str) -> list[dict[str, Any]]:
    """Hourly or daily forecast of a weather entity, cached; empty if the integration has none."""
    caches = getattr(request.app.state, "weather_cache", None)
    if not isinstance(caches, dict) or caches.get("entity") != entity_id:
        caches = {"entity": entity_id}
        request.app.state.weather_cache = caches
    now = datetime.now(UTC)
    cache = caches.get(kind)
    if cache is None or now - cache["at"] > WEATHER_CACHE:
        try:
            response = await request.app.state.ha.call_service(
                "weather", "get_forecasts", {"type": kind}, target={"entity_id": entity_id}, return_response=True
            )
            forecast = response["response"][entity_id]["forecast"]
        except (HAError, KeyError, TypeError) as err:
            # Shown only; the plan logs a failing weather forecast
            _LOGGER.debug("Weather forecast for the live view unavailable: %s", err)
            forecast = []
        cache = {"at": now, "forecast": forecast}
        caches[kind] = cache
    return cache["forecast"]


async def _live_weather(request: Request, config: SunflowConfig, snapshot: Snapshot) -> dict[str, Any] | None:
    """Current weather and the next hours of the configured weather entity (forecast cached)."""
    entity_id = weather_entity(config, snapshot)
    state = snapshot.states.get(entity_id or "")
    if not entity_id or state is None:
        return None
    now = datetime.now(UTC)
    hourly = await _forecast(request, entity_id, "hourly")
    upcoming = [f for f in hourly if "datetime" in f and datetime.fromisoformat(f["datetime"]) > now]
    tz = await _local_tz(request)
    today = now.astimezone(tz).date()
    # Daily entries are dated at local midnight (some integrations at noon); today included
    daily = [
        f for f in await _forecast(request, entity_id, "daily")
        if "datetime" in f and datetime.fromisoformat(f["datetime"]).astimezone(tz).date() >= today
    ]
    attributes = state["attributes"]
    return {
        "condition": state["state"],
        "temperature": attributes.get("temperature"),
        "temperature_unit": attributes.get("temperature_unit", "°C"),
        # Open-Meteo has no current cloud coverage; the next hour stands in
        "cloud": attributes.get("cloud_coverage", upcoming[0].get("cloud_coverage") if upcoming else None),
        "hours": [
            {
                "time": f["datetime"],
                "condition": f.get("condition"),
                "temperature": f.get("temperature"),
                "cloud": f.get("cloud_coverage"),
                "precipitation": f.get("precipitation"),
            }
            for f in upcoming[:WEATHER_HOURS]
        ],
        "days": [
            {
                "time": f["datetime"],
                "condition": f.get("condition"),
                "temperature": f.get("temperature"),
                "templow": f.get("templow"),
                "cloud": f.get("cloud_coverage"),
                "precipitation": f.get("precipitation"),
            }
            for f in daily[:WEATHER_DAYS]
        ],
    }


def short_name(name: str) -> str:
    """A battery's default short name: the first word of its name, at most 6 characters."""
    return (name.split() or [name])[0][:6]


def combine_batteries(batteries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """One battery node: summed power, SoC weighted by capacity (equal weights without)."""
    if not batteries:
        return None
    known = [b for b in batteries if b["soc_pct"] is not None]
    weights = [b["capacity_wh"] or 1.0 for b in known]
    soc = sum(b["soc_pct"] * w for b, w in zip(known, weights, strict=True)) / sum(weights) if known else None
    powers = [b["power_w"] for b in batteries if b["power_w"] is not None]
    return {
        "name": " + ".join(b["name"] for b in batteries),
        "count": len(batteries),
        "modules": sum(b.get("modules", 0) for b in batteries),
        "soc_pct": soc,
        "power_w": sum(powers) if powers else None,
        "parts": batteries if len(batteries) > 1 else [],
        "display": next((b["display"] for b in batteries if b.get("display")), None),
    }


@router.get("/site")
async def get_site(request: Request) -> dict[str, Any]:
    """Return live status, cross checks and PV total of all configured devices."""
    config = request.app.state.store.load()
    snapshot = await _snapshot(request)
    site = site_status(config.devices, _library(request).profiles, snapshot, measured_by=config.measured_by)
    result = asdict(site)
    for device in result["devices"]:
        for role in device["roles"]:
            role["missing"] = role["entity_id"] is None
    return result
