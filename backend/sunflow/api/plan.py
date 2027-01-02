"""The plan and the measured history around it."""

import asyncio
import math
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from sunflow import price_weather
from sunflow.analysis.history import (
    FIVE_MINUTE_LIMIT,
    fetch_history,
    fill_from_shadow,
    history_series,
    level_key,
)
from sunflow.config.models import SunflowConfig
from sunflow.control.controller import PlanController
from sunflow.devices.profiles import controls_battery, planned_battery, volatile_action
from sunflow.ha import HAError
from sunflow.i18n import t
from sunflow.planning.explain import plan_charge_reasons, plan_hold_reasons
from sunflow.planning.plan import Timeline, expected_levels, past_exchange
from sunflow.planning.sun import nights
from sunflow.shadow.runner import ShadowRunner, current_plan

from .common import _library, _local_tz, _snapshot
from .live import _home_location

router = APIRouter()


PV_SOURCE_NAMES = {"solcast": "Solcast", "forecast_solar": "Forecast.Solar"}


def plan_response(result: Any, config: SunflowConfig) -> dict[str, Any]:
    """Serialize a plan result for the UI."""
    plan = result.plan
    return {
        "status": plan.status,
        "warnings": result.warnings,
        "price_source": result.price_source,
        "pv_planes": result.pv_planes,
        "load_quality": result.load.quality if result.load else None,
        "load_history_hours": result.load.history_hours if result.load else 0,
        "load_scaled_to_kwh": result.load.scaled_to_kwh if result.load else None,
        "load_history_daily_kwh": result.load.history_daily_kwh if result.load else None,
        "load_excluded_hours": result.load.excluded_hours if result.load else 0,
        "load_separated_hours": result.load.separated_hours if result.load else 0,
        "load_spread": result.load.daily_spread if result.load else None,
        "settings": config.optimizer.model_dump(),
        "strategy": config.effective_strategy(datetime.now(UTC)),
        "cost": plan.cost,
        "baseline_cost": plan.baseline_cost,
        "alternative_cost": plan.alternative_cost,
        "pv_correction": result.pv_correction.as_dict() if result.pv_correction and result.pv_correction.slots else None,
        "load_model": result.load_model.as_dict() if result.load_model else None,
        "usages": {device_id: asdict(usage) for device_id, usage in result.usages.items()},
        "baseline_alternative_cost": plan.baseline_alternative_cost,
        "baseline_slot_costs": plan.baseline_slot_costs,
        "terminal_value": plan.terminal_value,
        "baseline_terminal_value": plan.baseline_terminal_value,
        "savings": plan.savings if plan.slots else None,
        "battery": {
            "capacity_wh": result.battery.capacity_wh,
            "min_soc_wh": result.battery.min_soc_wh,
            "reserve_wh": result.reserve_wh,
            # Per slot how far below the reserve the safe forecast allows (flexible reserve)
            "reserve_dip_wh": [round(dip) for dip in result.reserve_dip_wh[: len(plan.slots)]],
            "limit_wh": result.care.limit_wh if result.care else None,
            "full_charge_at": result.care.full_charge_at.isoformat() if result.care and result.care.full_charge_at else None,
            "last_full": result.care.last_full.isoformat() if result.care and result.care.last_full else None,
        }
        if result.battery
        else None,
        # Each planned battery; slots hold their shares under the same id
        "batteries": [
            {"id": device_id, "name": name, "capacity_wh": spec.capacity_wh, "min_soc_wh": spec.min_soc_wh}
            for device_id, name, spec in getattr(result, "batteries", [])
        ],
        "flex": [
            asdict(info) | next(
                ({"planned_wh": r.planned_wh, "unmet_wh": r.unmet_wh} for r in plan.flex if r.name == info.name),
                {"planned_wh": 0.0, "unmet_wh": 0.0},
            )
            | {"levels": expected_levels(info, plan.slots)}
            | ({"planned_wh": info.legionella_wh + sum(r.planned_wh for r in plan.flex if r.name == info.name)} if info.legionella_wh else {})
            for info in result.flex
        ],
        # Cars at home but not plugged in that get energy soon
        "plug_in_hints": result.plug_in_hints,
        # Cars have their own level line, also while away
        "vehicles": [
            {
                "id": v.id, "key": level_key(v.id), "name": v.name, "capacity_wh": v.capacity_wh,
                # Days its use was learned from (0: not yet)
                "usage_days": usage.days if (usage := result.vehicle_usages.get(v.id)) else 0,
                "daily_pct": usage.daily_pct if usage else None,
            }
            for v in config.vehicles
            if v.soc_entity or v.track_soc
        ],
        "slots": [asdict(slot) for slot in plan.slots],
        # The forecast as its source delivers it, before learning and nowcast
        "raw_pv": result.raw_pv[: len(plan.slots)],
        "pv_band": [list(b) for b in result.pv_band[: len(plan.slots)]],
        # Energy above the floor the battery should still hold at these times (end of expensive periods)
        "buffers": [
            {"at": plan.slots[b.slot].end.isoformat(), "wh": round(b.wh), "penalty": round(b.penalty, 4)}
            for b in result.buffers
            if b.slot < len(plan.slots)
        ],
        # Why each planned grid charge: its price against later, what it covers, what stays at the end
        "charges": [reason.as_dict() for reason in plan_charge_reasons(result, config)],
        # Why the battery covers less than it could (hold, limited discharge): what the energy is kept for
        "holds": [reason.as_dict() for reason in plan_hold_reasons(result)],
        # Measured / planned PV of the recent days: what buffer and room for more sun are sized by
        "pv_spread": result.pv_spread.as_dict() if result.pv_spread else None,
        # Snow on the modules now or ahead: the plan expects little PV from the covered planes meanwhile
        "snow": result.snow,
        "exchange_attribution": result.exchange_attribution,
        "price_estimate": {
            "by_weather": result.price_estimate.by_weather,
            "error_weather": result.price_estimate.error_weather,
            "error_usual": result.price_estimate.error_usual,
            "attribution": price_weather.ATTRIBUTION if result.price_estimate.by_weather else None,
        }
        if result.price_estimate is not None and config.tariff.price_weather
        else None,
        "day_context": result.day_context,
        # Within the plan's slots
        "exchange": [
            asdict(p) for p in result.exchange
            if plan.slots and p.end > plan.slots[0].start and p.start < plan.slots[-1].end
        ],
        # Room kept free for more PV than planned (end of sunny periods)
        "headrooms": [
            {"at": plan.slots[h.slot].end.isoformat(), "wh": round(h.wh), "max_wh": round(h.max_wh), "penalty": round(h.penalty, 4)}
            for h in result.headrooms
            if h.slot < len(plan.slots)
        ],
        # The room heating planned with the house (design/heat_pump.md, 14): mode active (in this plan) or
        # shadow (a second run, only shown), the target room temperature and heat per slot, or why not
        "house": asdict(result.house) if getattr(result, "house", None) is not None else None,
        "pv_sources": sorted({PV_SOURCE_NAMES.get(p.source, p.source) for p in config.forecast_planes if p.device_id}),
    }


async def _nights(request: Request, result: Any) -> list[list[str]] | None:
    """When the sun is down at home during the plan; None without a place."""
    slots = result.plan.slots
    if not slots or (home := await _home_location(request)) is None or home["latitude"] is None or home["longitude"] is None:
        return None
    return [
        [start.isoformat(), end.isoformat()]
        for start, end in nights(slots[0].start, slots[-1].end, home["latitude"], home["longitude"])
    ]


@router.get("/plan")
async def get_plan(request: Request) -> dict[str, Any]:
    """Compute the plan anew ("Neu berechnen"): the runner's own plan, with live values and everything learned."""
    if (runner := getattr(request.app.state, "runner", None)) is not None and request.app.state.ha.connected:
        # The plan the control follows: computed like every quarter hour, not a poorer one in its place
        if (latest := await runner.replan_and_wait()) is None or runner.status.last_error:
            raise HTTPException(status_code=502, detail=runner.status.last_error or t("Plan wird noch berechnet"))
        return plan_response(latest, request.app.state.store.load()) | {"nights": await _nights(request, latest)}
    try:
        controller = getattr(request.app.state, "controller", None)
        result = await current_plan(
            request.app.state.ha,
            request.app.state.store,
            _library(request),
            request.app.state.snapshots,
            await runner.pv_correction() if runner else None,
            runner.load_model if runner else None,
            runner.plane_corrections if runner else None,
            chargers=controller.chargers if controller is not None else None,
            pv_spread=runner.pv_spread if runner else None,
            **({"day_context": runner.day_context} if runner else {}),
        )
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    return plan_response(result, request.app.state.store.load()) | {"nights": await _nights(request, result)}


@router.get("/plan/latest")
async def get_latest_plan(request: Request) -> dict[str, Any]:
    """Return the plan of the background runner (computed at most 15 minutes ago)."""
    runner: ShadowRunner = request.app.state.runner
    # Without a plan yet, all open tabs wait for one shared computation
    if (latest := await runner.ensure_plan()) is None:
        # 503: not ready yet; with an error of the last attempt it is a failure
        if runner.status.last_error:
            raise HTTPException(status_code=502, detail=runner.status.last_error)
        raise HTTPException(status_code=503, detail=t("Plan wird noch berechnet"))
    sample = runner.last_sample
    response = plan_response(latest, request.app.state.store.load())
    if runner.status.last_error and runner.status.last_plan:
        # An older plan is still shown; say that newer attempts failed and why
        since = runner.status.last_plan.astimezone(await _local_tz(request)).strftime("%H:%M")
        response["warnings"] = [
            t("Neuberechnung fehlgeschlagen, angezeigt wird der Plan von {time} ({error}).", time=since, error=runner.status.last_error),
            *response["warnings"],
        ]
    controller: PlanController | None = getattr(request.app.state, "controller", None)
    recent = runner.recent_means() or (None, None)
    config = request.app.state.store.load()
    profiles = _library(request).profiles
    return response | {
        "nights": await _nights(request, latest),
        # Which devices carry out the plan; the others only show what Sunflow would do
        "controlled": sorted(d for d, s in controller.statuses.items() if s.active) if controller else [],
        "battery_device": battery.id if (battery := planned_battery(config.devices, profiles)) else None,
        # A planned partial discharge is energy for the slot that covers peaks (see the controller)
        "discharge_budget": any(
            controls_battery(profiles[d.profile]) and volatile_action(profiles[d.profile], "limit_discharge") for d in config.devices
        ),
        "computed": runner.status.last_plan.isoformat() if runner.status.last_plan else None,
        # A newer plan is being computed (a setting was changed): the view asks again soon
        "replanning": runner.replanning,
        # What the battery does right now (Sunflow does not control yet; another system may)
        "actual": asdict(sample)
        | {"time": runner.last_sample_at.isoformat() if runner.last_sample_at else None}
        # Judged over the last minutes: a single reading often shows a deviation that is none
        | {"action": runner.recent_action(), "recent_grid_w": recent[0], "recent_battery_w": recent[1]}
        if sample
        else None,
    }


def _flex_windows(slots: list[Any], name: str) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    for slot in slots:
        power = slot.flex_w.get(name, 0.0)
        if power < 50:
            if windows and not windows[-1].get("closed"):
                windows[-1]["closed"] = True
            continue
        if windows and not windows[-1].get("closed"):
            windows[-1]["end"] = slot.end.isoformat()
            windows[-1]["energy_wh"] += power / 4
        else:
            windows.append({"start": slot.start.isoformat(), "end": slot.end.isoformat(), "energy_wh": power / 4})
    return [{k: v for k, v in w.items() if k != "closed"} for w in windows]


QUARTER = timedelta(minutes=15)


@router.get("/history")
async def get_history(
    request: Request,
    hours: Annotated[int, Query(ge=1, le=31 * 24)] = 24,
    end: datetime | None = None,
    exchange: bool = False,
) -> dict[str, Any]:
    """Return measured SoC, PV, load and grid of the hours before end (default: now) from HA statistics.

    exchange: also the exchange price of each point, for a plan that uses it.
    """
    hours = max(1, min(hours, 7 * 24))
    snapshot = await _snapshot(request)
    config = request.app.state.store.load()
    series = history_series(config, _library(request).profiles, snapshot)
    # Up to the last complete 5 minutes, so the measured lines reach almost to now
    clock = datetime.now(UTC).replace(second=0, microsecond=0)
    now = clock - timedelta(minutes=clock.minute % 5)
    # An earlier window when the charts are scrolled back; never into the future
    end = now if end is None else min(end.astimezone(UTC), now)
    if end < now - timedelta(days=31):
        raise HTTPException(status_code=422, detail=t("Nicht weiter als 31 Tage zurück"))
    start = end - timedelta(hours=hours)
    # 5 minutes up to two days while Home Assistant still has them, else hourly (also readable for a week)
    bucket = timedelta(minutes=5) if hours <= 48 and start >= now - FIVE_MINUTE_LIMIT else timedelta(hours=1)
    if bucket == timedelta(hours=1):
        start = start.replace(minute=0)
    try:
        points = await fetch_history(request.app.state.ha, series, start, end, bucket)
    except HAError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    if (runner := getattr(request.app.state, "runner", None)) is not None:
        rows = await asyncio.to_thread(runner.shadow.rows, start)
        fill_from_shadow(points, [r for r in rows if r["start"] < end.isoformat()], {s.device_id for s in series if s.device_id and s.key == "loadpoint_w"})
    if exchange:
        market = Timeline(await past_exchange(request.app.state.ha, snapshot, config, start, end))
        for point in points:
            # Hourly points take the mean of their quarter hours
            begin, until = datetime.fromisoformat(point["start"]), datetime.fromisoformat(point["end"])
            moments = [begin + i * QUARTER for i in range(max(1, math.ceil((until - begin) / QUARTER)))]
            prices = [price for moment in moments if (price := market.value(moment, "price")) is not None]
            if prices:
                point["exchange"] = sum(prices) / len(prices)
    return {"start": start.isoformat(), "end": end.isoformat(), "points": points}
