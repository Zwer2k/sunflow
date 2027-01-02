"""Tariff, PV forecast planes, weather and what was learned about the PV forecast."""

import asyncio
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
import logging
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from sunflow import energy_charts
from sunflow.analysis.plausibility import (
    check,
    combined_quality,
    kind_of,
    quiet_intervals,
    recorder_offline,
    source_changes,
)
from sunflow.config.models import DayContextSettings, ForecastPlane, LearningSources, TariffConfig
from sunflow.config.shading import load_shadings, plane_power
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot
from sunflow.devices.resolver import preview
from sunflow.devices.site import pv_strings, site_status, whole_chosen, whole_input
from sunflow.ha import HAClient, HAError
from sunflow.planning.forecast_export import as_response, export_forecasts
from sunflow.planning.grid_fees import with_grid_fees
from sunflow.planning.day_context import NOTHING
from sunflow.planning.learning_sources import (
    learning_candidates,
    module_temperature_sources,
    plane_optimizer_temperatures,
)
from sunflow.planning.plan import cloud_coverage, exchange_prices, weather_entity
from sunflow.planning.pv_horizon import learned_horizon
from sunflow.planning.sources import (
    ForecastPoint,
    PricePoint,
    detect_price_adapter,
    fetch_prices,
    forecast_solar_forecast,
    forecast_solar_planes,
    is_exchange,
    price_sources,
    solcast_forecast,
    solcast_sites,
    sum_forecasts,
)
from sunflow.planning.sun import nights
from sunflow.shadow.runner import ShadowRunner

from .common import FORECAST_HOURS, _library, _local_tz, _replan, _slot_start, _snapshot

router = APIRouter()
_LOGGER = logging.getLogger(__name__)


@router.get("/sources")
async def get_sources(request: Request) -> dict[str, Any]:
    """Return price entities and PV forecast planes found in Home Assistant."""
    config = request.app.state.store.load()
    snapshot = await _snapshot(request)
    states = list(snapshot.states.values())
    solcast_entities = {
        e["entity_id"] for e in snapshot.entities if e.get("platform") == "solcast_solar"
    }
    stored = {(p.source, p.ref): p for p in config.forecast_planes}
    planes = []
    for site in [
        *solcast_sites(states, solcast_entities),
        *forecast_solar_planes(snapshot.entries, snapshot.devices, snapshot.entities, snapshot.states),
    ]:
        plane = stored.get((site.source, site.ref))
        planes.append(
            asdict(site)
            | {
                "device_id": plane.device_id if plane else None,
                "custom_name": plane.custom_name if plane else None,
                "strings": plane.strings if plane else [],
                "detected_name": site.name,
                "name": (plane.custom_name if plane else None) or site.name,
            }
        )
    # Strings a plane can be measured by, per plant
    strings = []
    for device in config.devices:
        profile = _library(request).profiles[device.profile]
        if "pv" not in profile["capabilities"]:
            continue
        roles = {
            r.role: r
            for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
        }
        found = pv_strings(roles, whole=True)
        if whole_chosen(config, device.id) and (total := whole_input(roles)) is not None:
            found.insert(0, total)
        strings += [{"id": f"{device.id}:{s['index']}", "device_id": device.id, "name": s["name"]} for s in found]
    return {
        "prices": [asdict(p) for p in price_sources(states, {e["entity_id"]: e for e in snapshot.entities})],
        "forecast_planes": planes,
        "pv_strings": strings,
        "tariff": config.tariff.model_dump(),
    }


@router.get("/config/learning-sources")
async def get_learning_sources(request: Request) -> dict[str, Any]:
    """The chosen learning sources, candidates per kind and the planes for module temperatures."""
    config = request.app.state.store.load()
    snapshot = await _snapshot(request)
    on_planes = plane_optimizer_temperatures(config, _library(request), snapshot)
    return {
        "sources": config.learning_sources.model_dump(),
        "candidates": learning_candidates(config, _library(request), snapshot),
        # Only planes in use: unassigned ones (e.g. a second provider for the same roof) are not planned
        "planes": [
            {"key": p.key, "name": p.display_name, "optimizers": len(on_planes.get(p.key, []))}
            for p in config.forecast_planes
            if p.device_id
        ],
    }


@router.get("/config/day-context")
async def get_day_context(request: Request) -> dict[str, Any]:
    """Calendars and persons that tell special days, what there is to choose, and the days found per calendar rule."""
    config = request.app.state.store.load()
    states = (await _snapshot(request)).states
    runner = getattr(request.app.state, "runner", None)
    context = runner.day_context if runner is not None else NOTHING

    def choices(domain: str) -> list[dict[str, str]]:
        found = [
            {"entity_id": e, "name": s.get("attributes", {}).get("friendly_name", e)} for e, s in states.items() if e.startswith(domain)
        ]
        return sorted(found, key=lambda c: c["name"].lower())

    return {
        "settings": config.day_context.model_dump(),
        # Sunflow's own calendar shows the plan, it says nothing about the day
        "calendars": [c for c in choices("calendar.") if not c["entity_id"].startswith("calendar.sunflow")],
        "persons": choices("person."),
        "found": list(context.found) if context.rules == tuple(config.day_context.calendars) else None,
        "failed": context.failed,
    }


@router.put("/config/day-context")
async def set_day_context(request: Request, settings: DayContextSettings) -> dict[str, Any]:
    """Store them; the consumption is learned anew with the next plan."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    config.day_context = settings
    store.save(config)
    if (runner := getattr(request.app.state, "runner", None)) is not None:
        runner.relearn()
    _replan(request)
    return config.day_context.model_dump()


QUALITY_DAYS = 100
# Below this the optimizers often have too little light to run
OPTIMIZER_MIN_ELEVATION = 5.0
QUALITY_TTL = timedelta(hours=1)
# Days ahead the season expectation is shown for
SEASON_DAYS = 7


@router.get("/config/learning-sources/quality")
async def get_learning_source_quality(request: Request) -> dict[str, Any]:
    """Per source in use: which share of its recorded values (up to 100 days) is plausible.

    A module temperature from several optimizers is judged per optimizer: the median share
    and the summed findings.
    """
    config = request.app.state.store.load()
    snapshot = await _snapshot(request)
    chosen: dict[str, list[str]] = {
        key: [entity_id]
        for key, entity_id in config.learning_sources.model_dump(exclude={"module_temperature"}).items()
        if entity_id
    } | {
        f"module_temperature:{plane}": entities
        for plane, entities in module_temperature_sources(config, _library(request), snapshot).items()
    }
    optimizer_sources = plane_optimizer_temperatures(config, _library(request), snapshot)
    now = datetime.now(UTC)
    cache = getattr(request.app.state, "quality_cache", None)
    if cache is not None and cache[1] == chosen and now - cache[0] <= QUALITY_TTL:
        return cache[2]
    client: HAClient = request.app.state.ha
    start = now - timedelta(days=QUALITY_DAYS)
    entity_ids = list(dict.fromkeys(e for entities in chosen.values() for e in entities))
    try:
        changes = {entity_id: await source_changes(client, entity_id, start, now) for entity_id in entity_ids}
        # From the first recorded value on: before it the recorder kept nothing
        first = min((m for c in changes.values() for m, _ in c), default=now)
        reference = _reference_entity(request, config, snapshot)
        quiet = quiet_intervals(list(changes.values()), first, now)
        offline = await recorder_offline(client, reference, quiet) if reference else []
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    # Optimizers sleep without sun: their nights are no outages
    ha_config = await client.command("get_config")
    dark = (
        nights(first, now, ha_config["latitude"], ha_config["longitude"], OPTIMIZER_MIN_ELEVATION)
        if ha_config.get("latitude") is not None and ha_config.get("longitude") is not None
        else []
    )
    from_optimizers = {e for entities in optimizer_sources.values() for e in entities}
    result = {}
    for key, entities in chosen.items():
        judged = []
        for entity_id in entities:
            unit = snapshot.states.get(entity_id, {}).get("attributes", {}).get("unit_of_measurement")
            kind = kind_of(key.split(":")[0], unit)
            if series := changes[entity_id]:
                ignore = dark if entity_id in from_optimizers else None
                # Thousands of states per sensor: computed off the event loop (slow on a Raspberry Pi)
                quality = await asyncio.to_thread(check, series, kind, min(m for m, _ in series), now, offline, ignore)
                judged.append(quality.as_dict())
        result[key] = {
            "entity_ids": entities,
            "kind": kind,
            "quality": combined_quality(judged),
        }
    request.app.state.quality_cache = (now, chosen, result)
    return result


def _reference_entity(request: Request, config: Any, snapshot: Snapshot) -> str | None:
    """A frequently changing measurement (grid, else load power) that shows when Home Assistant recorded."""
    site = site_status(config.devices, _library(request).profiles, snapshot, measured_by=config.measured_by)
    for role in ("grid_power", "load_power"):
        for device in site.devices:
            if (entity_id := next((r.entity_id for r in device.roles if r.role == role and r.entity_id), None)):
                return entity_id
    return None


@router.put("/config/learning-sources")
async def set_learning_sources(request: Request, sources: LearningSources) -> dict[str, Any]:
    """Store the learning sources."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    config.learning_sources = sources
    store.save(config)
    return config.learning_sources.model_dump()


@router.put("/config/tariff")
async def set_tariff(request: Request, tariff: TariffConfig) -> dict[str, Any]:
    """Store the import price source."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    # Asking a service on the internet is the user's own decision, made only by its own endpoint
    config.tariff = tariff.model_copy(update={
        "energy_charts_zone": config.tariff.energy_charts_zone, "price_weather": config.tariff.price_weather,
    })  # fmt: skip
    store.save(config)
    _replan(request)
    return config.tariff.model_dump()


@router.put("/config/tariff/energy-charts")
async def set_energy_charts(request: Request, body: dict[str, str | None]) -> dict[str, Any]:
    """Allow fetching the exchange price of a bidding zone from Energy-Charts (zone None: no longer)."""
    zone = body.get("zone")
    if zone is not None and zone not in energy_charts.ZONES:
        raise HTTPException(status_code=422, detail="Unknown bidding zone")
    store: ConfigStore = request.app.state.store
    config = store.load()
    config.tariff.energy_charts_zone = zone
    store.save(config)
    _LOGGER.info(
        "Fetching exchange prices from Energy-Charts is %s", f"allowed for {zone}" if zone else "no longer allowed"
    )
    _replan(request)
    return config.tariff.model_dump()


class PriceWeather(BaseModel):
    """The user's permission to ask Open-Meteo."""

    allowed: bool


@router.put("/config/tariff/price-weather")
async def set_price_weather(request: Request, body: PriceWeather) -> dict[str, Any]:
    """Allow asking Open-Meteo for wind and sun, to estimate the prices not published yet."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    config.tariff.price_weather = body.allowed
    store.save(config)
    _LOGGER.info("Asking Open-Meteo for wind and sun is %s", "allowed" if body.allowed else "no longer allowed")
    _replan(request)
    return config.tariff.model_dump()


@router.put("/config/forecast")
async def set_forecast(
    request: Request, planes: list[ForecastPlane]
) -> list[dict[str, Any]]:
    """Store which forecast plane belongs to which plant."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    known = {d.id for d in config.devices}
    if any(p.device_id is not None and p.device_id not in known for p in planes):
        raise HTTPException(status_code=422, detail="Plant not configured")
    # The setup does not know the learning restart; it stays with its plane
    since = {p.key: p.learn_since for p in config.forecast_planes}
    config.forecast_planes = [p if p.learn_since else p.model_copy(update={"learn_since": since.get(p.key)}) for p in planes]
    store.save(config)
    _replan(request)
    return [p.model_dump(mode="json") for p in config.forecast_planes]


@router.post("/pv-learning/planes/{key}/restart")
async def restart_plane_learning(request: Request, key: str) -> dict[str, Any]:
    """Learn the correction of one plane anew from now on (after cleaning, new shading)."""
    store: ConfigStore = request.app.state.store
    config = store.load()
    plane = next((p for p in config.forecast_planes if p.key == key), None)
    if plane is None:
        raise HTTPException(status_code=404, detail="Unknown forecast plane")
    plane.learn_since = datetime.now(UTC)
    store.save(config)
    runner: ShadowRunner = request.app.state.runner
    runner.relearn()
    _replan(request)
    return {"key": key, "learn_since": plane.learn_since.isoformat()}


@router.get("/pv-learning/sun")
async def get_pv_sun(request: Request, refresh: bool = False) -> dict[str, Any]:
    """PV correction by the sun's position per plane, learned from the history once a day.

    Learned in the background (minutes on a Raspberry Pi); refresh learns again now.
    """
    runner: ShadowRunner = request.app.state.runner
    runner.learn_sun(force=refresh)
    # What the property scenes shade themselves, per plane: left out of the horizon proposed from the measurements
    shadings = (await asyncio.to_thread(load_shadings, request.app.state.store.data_dir)).values()
    scenes = {plane.key: model for plane in runner.sun_planes if (model := plane_power(shadings, plane.key)) is not None}
    return {
        "enabled": request.app.state.store.load().optimizer.pv_sun,
        "computing": runner.sun_learning,
        "computed_at": runner.sun_learned_at.isoformat() if runner.sun_learned_at else None,
        "error": runner.sun_error,
        "planes": [plane.as_dict() for plane in runner.sun_planes],
        # What hides a low sun from every plane beyond what the scene shades, as a proposal for its horizon
        "horizon": [[direction, height] for direction, height in learned_horizon(runner.sun_planes, scenes)],
        "episodes": [episode.as_dict() for episode in runner.soiling.episodes],
        "season": await _season(request, runner),
        # Snow on the modules now or ahead, as the latest plan follows it
        "snow": runner.latest.snow if runner.latest is not None else None,
        "snow_ahead": runner.snow_ahead,
    }


async def _season(request: Request, runner: ShadowRunner) -> dict[str, Any]:
    """Per plane: soiling by month, the expectation for the next days and how it compared so far."""
    today = datetime.now(await _local_tz(request)).date()
    check = await runner.soiling_check()
    result = {}
    for key, season in runner.seasons.items():
        current, cleaned = runner.soiling_now(key)
        days = [today + timedelta(days=i) for i in range(1, SEASON_DAYS + 1)]
        result[key] = season.as_dict() | {
            "current": round(current, 3),
            "next_days": [{"day": d.isoformat(), "expected": round(season.expected(d, current, cleaned), 3)} for d in days],
            "check": check.get(key),
        }
    return result


@router.get("/tariff/series")
async def get_tariff_series(
    request: Request, entity_id: str | None = None, hours: Annotated[int, Query(ge=1, le=7 * 24)] = FORECAST_HOURS
) -> dict[str, Any]:
    """Return the import price schedule (€/kWh) of the given or configured source."""
    tariff = request.app.state.store.load().tariff
    # The time-variable grid fee belongs to the tariff in use, not to another source being looked at
    fees = tariff.grid_fees if entity_id in (None, tariff.import_entity_id) else None
    entity_id = entity_id or tariff.import_entity_id
    if entity_id is None:
        if tariff.fixed_price_ct is None:
            raise HTTPException(status_code=404, detail="No price source configured")
        start = _slot_start()
        points = [PricePoint(start=start, end=start + timedelta(hours=hours), price=tariff.fixed_price_ct / 100)]
        if fees is not None and fees.windows:
            points = with_grid_fees(points, fees, await _local_tz(request))
        return {"entity_id": None, "adapter": "fixed", "points": [asdict(p) for p in points]}
    snapshot = await _snapshot(request)
    if (state := snapshot.states.get(entity_id)) is None:
        raise HTTPException(status_code=404, detail=f"Unknown entity {entity_id}")
    entry = next((e for e in snapshot.entities if e["entity_id"] == entity_id), None)
    try:
        points = await fetch_prices(
            request.app.state.ha, state, entry, _slot_start(), hours, await _local_tz(request),
            tariff.exchange_surcharge_ct, tariff.exchange_vat_pct,
        )
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    points = with_grid_fees(points, fees, await _local_tz(request))
    return {
        "entity_id": entity_id,
        "adapter": detect_price_adapter(state.get("attributes", {}), (entry or {}).get("platform")),
        "exchange": is_exchange(state, entry),
        "points": [asdict(p) for p in points],
    }


@router.get("/tariff/exchange")
async def get_tariff_exchange(request: Request) -> dict[str, Any]:
    """The net exchange price ahead (€/kWh) as the plan uses it: published, then estimated."""
    config = request.app.state.store.load()
    snapshot = await _snapshot(request)
    exchange = await exchange_prices(request.app.state.ha, snapshot, config, _slot_start(), await _local_tz(request))
    if exchange is None:
        raise HTTPException(status_code=404, detail="No exchange price available")
    return {"points": [asdict(p) for p in exchange.points], "attribution": exchange.attribution}


@router.get("/forecast/series")
async def get_forecast_series(
    request: Request, hours: Annotated[int, Query(ge=1, le=7 * 24)] = FORECAST_HOURS
) -> dict[str, Any]:
    """Return the PV forecast per used plane (on a 30 minute grid) and its plant."""
    config = request.app.state.store.load()
    client: HAClient = request.app.state.ha
    start = _slot_start().replace(minute=0)
    names = {d.id: d.name for d in config.devices}
    planes: list[dict[str, Any]] = []
    try:
        for plane in config.forecast_planes:
            if plane.device_id is None:
                continue
            match plane.source:
                case "solcast":
                    points = await solcast_forecast(client, plane.ref, start, hours)
                case "forecast_solar":
                    points = await forecast_solar_forecast(client, plane.ref, start, hours)
                case _:
                    continue
            planes.append(
                {
                    "source": plane.source,
                    "ref": plane.ref,
                    "name": plane.display_name,
                    "device_id": plane.device_id,
                    "plant": names.get(plane.device_id, plane.device_id),
                    "points": [asdict(p) for p in sum_forecasts([points])],
                }
            )
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    return {"planes": planes}


@router.get("/strings/energy")
async def get_string_energy(request: Request) -> dict[str, Any]:
    """Energy (Wh, counted by Sunflow) and power of every PV string, with plant and plane."""
    config = request.app.state.store.load()
    runner: ShadowRunner = request.app.state.runner
    counters = runner.counters.wh if runner.counters is not None else {}
    powers = runner.last_sample.strings if runner.last_sample is not None else {}
    names = {d.id: d.name for d in config.devices}
    planes = {s: p.display_name for p in config.forecast_planes for s in p.strings}
    strings = []
    for key in sorted(counters):
        device_id, _, index = key.partition(":")
        if device_id not in names:
            continue
        strings.append(
            {
                "id": key,
                "device_id": device_id,
                "plant": names[device_id],
                "name": f"{names[device_id]} String {index}",
                "plane": planes.get(key),
                "energy_wh": round(counters[key], 1),
                "power_w": powers.get(key),
            }
        )
    return {"strings": strings}


# The energy dashboard shows the days ahead, and past days (week and month views) from
# the forecast Sunflow recorded then
EXPORT_DAYS = 7
EXPORT_PAST_DAYS = 31


@router.get("/forecast/export")
async def get_forecast_export(request: Request) -> dict[str, Any]:
    """The learned PV forecast by hour from the start of today: per plane, per plant and in total."""
    config = request.app.state.store.load()
    client: HAClient = request.app.state.ha
    runner: ShadowRunner = request.app.state.runner
    tz = await _local_tz(request)
    now = datetime.now(UTC)
    midnight = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    hours = int((now - midnight).total_seconds() // 3600) + 1 + EXPORT_DAYS * 24

    async def fetch(plane: ForecastPlane) -> list[ForecastPoint]:
        match plane.source:
            case "solcast":
                return await solcast_forecast(client, plane.ref, midnight, hours)
            case "forecast_solar":
                return await forecast_solar_forecast(client, plane.ref, midnight, hours)
        return []

    try:
        site = await runner.pv_correction()
        rows = await asyncio.to_thread(runner.shadow.rows, midnight - timedelta(days=EXPORT_PAST_DAYS))
        recorded: dict[str, list[ForecastPoint]] = {}
        for row in rows:
            begin = datetime.fromisoformat(row["start"])
            for key, power in (row.get("plane_forecasts") or {}).items():
                if power is not None:
                    recorded.setdefault(key, []).append(
                        ForecastPoint(start=begin, end=begin + timedelta(minutes=15), power=power)
                    )
        targets = await export_forecasts(config, fetch, site, runner.plane_corrections, tz, recorded)
        targets = [t for t in targets if t.kind in config.integration.forecast_kinds]
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    return as_response(targets, now, tz)


@router.get("/pv-learning")
async def get_pv_learning(request: Request) -> dict[str, Any]:
    """What was learned about the PV forecast of this site."""
    config = request.app.state.store.load()
    runner: ShadowRunner = request.app.state.runner
    correction = await runner.pv_correction()
    snapshot = await _snapshot(request)
    return correction.as_dict() | {
        "load_model": runner.load_model.as_dict() if runner.load_model else None,
        "planes": [
            {
                "key": plane.key,
                "name": plane.display_name,
                "strings": len(plane.strings),
                "learn_since": plane.learn_since.isoformat() if plane.learn_since else None,
                "state": state.as_dict() if (state := runner.plane_states.get(plane.key)) else None,
            }
            | runner.plane_corrections[plane.key].as_dict()
            for plane in config.forecast_planes
            if plane.strings and plane.key in runner.plane_corrections
        ],
        "enabled": config.optimizer.pv_learning,
        "weather_entity": weather_entity(config, snapshot),
    }


@router.get("/weather/entities")
async def get_weather_entities(request: Request) -> list[dict[str, Any]]:
    """Weather entities for the cloud coverage, with whether their forecast has it."""
    snapshot = await _snapshot(request)
    client: HAClient = request.app.state.ha
    result = []
    for entity_id, state in sorted(snapshot.states.items()):
        if not entity_id.startswith("weather."):
            continue
        # Sunflow uses the hourly forecast; some providers (e.g. Open-Meteo) have the cloud
        # coverage only there, not in the current state
        clouds = await cloud_coverage(client, entity_id, [datetime.now(UTC) + timedelta(hours=h) for h in range(1, 7)])
        result.append(
            {
                "entity_id": entity_id,
                "name": state["attributes"].get("friendly_name", entity_id),
                "provider": weather_provider(entity_id, snapshot),
                "cloud_coverage": any(c is not None for c in clouds),
            }
        )
    return result


def weather_provider(entity_id: str, snapshot: Snapshot) -> str | None:
    """Name of the integration behind a weather entity (e.g. "Open-Meteo", "Meteorologisk institutt")."""
    entry = next((e for e in snapshot.entities if e["entity_id"] == entity_id), None)
    if entry is None:
        return None
    return snapshot.integration_names.get(entry.get("platform"), entry.get("platform"))
