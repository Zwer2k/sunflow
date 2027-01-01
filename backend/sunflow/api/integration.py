"""State for the Sunflow integration: plan, control, live values and consumers in one answer."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from sunflow.config.models import IntegrationSettings, SunflowConfig
from sunflow.control.controller import PlanController
from sunflow.devices.problems import device_problems
from sunflow.ha import HAError
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.i18n import N_, number, t
from sunflow.planning.appliances import RUNNING_W, START_WITHIN, Appliances, appliance_states
from sunflow.planning.one_time import OneTimeLoad, OneTimeLoads, best_start

from .analysis import energy_today
from .common import _library, _local_tz, _replan, _snapshot_if_connected
from .control import default_flex
from .heat_pump import house_status

router = APIRouter()
_LOGGER = logging.getLogger(__name__)

# Consumer power from which a slot counts as "runs"
RUNS_FROM_W = 100.0
# A PV surplus below this is not worth switching a load for
SURPLUS_FROM_W = 300.0
# What a target by hand may be; hot water above 60 °C only when set as the maximum in the settings (scalding)
TARGET_RANGE = {"vehicle": (10.0, 100.0), "heater": (30.0, 60.0)}


def _start(slot: Any) -> datetime:
    return datetime.fromisoformat(str(slot.start))


def consumers_of(result: Any) -> list[Any]:
    """Planned consumers of a plan result."""
    return list(getattr(result, "flex", None) or [])


def _windows(slots: list[Any], runs: Any) -> list[tuple[datetime, datetime, list[Any]]]:
    """Consecutive slots for which runs(slot) is true: (start, end, slots)."""
    windows: list[tuple[datetime, datetime, list[Any]]] = []
    for slot in slots:
        if not runs(slot):
            continue
        start = _start(slot)
        if windows and windows[-1][1] == start:
            windows[-1] = (windows[-1][0], start + timedelta(minutes=15), [*windows[-1][2], slot])
        else:
            windows.append((start, start + timedelta(minutes=15), [slot]))
    return windows


def calendar(slots: list[Any], consumers: list[Any], loads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Planned windows as calendar events: consumers, grid charging, PV limiting, one-time loads."""
    events = []
    summaries = {"vehicle": N_("{name} lädt"), "heater": N_("{name} heizt")}
    for info in consumers:
        for start, end, run in _windows(slots, lambda s, n=info.name: (s.flex_w or {}).get(n, 0.0) >= RUNS_FROM_W):
            energy = sum(s.flex_w[info.name] for s in run) * 0.25 / 1000
            events.append(
                {
                    "summary": t(summaries.get(info.kind, N_("{name} läuft")), name=info.name),
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "description": t("{energy} kWh geplant", energy=number(energy)),
                }
            )
    for start, end, run in _windows(slots, lambda s: s.action == "force_charge" and s.import_w > RUNS_FROM_W):
        energy = sum(s.import_w for s in run) * 0.25 / 1000
        events.append(
            {
                "summary": t("Speicher lädt aus dem Netz"),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "description": t("{energy} kWh aus dem Netz", energy=number(energy)),
            }
        )
    for start, end, _ in _windows(slots, lambda s: (getattr(s, "curtail_w", 0.0) or 0.0) > RUNS_FROM_W):
        events.append({"summary": t("PV wird begrenzt"), "start": start.isoformat(), "end": end.isoformat(), "description": ""})
    for load in loads:
        if load["start"] and load["end"]:
            events.append({"summary": load["name"], "start": load["start"], "end": load["end"], "description": t("Einmalige Last")})
    return sorted(events, key=lambda e: e["start"])


def _by_hand(config: SunflowConfig, info: Any, now: datetime) -> dict[str, Any]:
    """What Home Assistant can change on a consumer: as it applies now, and until when a change lasts."""
    if (device := config.device(info.device_id)) is None:
        return {}
    settings, paused = config.effective_flex(device, now, default_flex(config, device.id, info))
    override = config.overrides.get(device.id)
    changed = override is not None and override.active(now)
    low, high = TARGET_RANGE.get(info.kind, (None, None))
    return {
        "strategy": settings.strategy,
        "paused": paused,
        # At once what was chosen, not only with the next plan
        "target": override.target if changed and override.target is not None else info.target,
        "target_min": low,
        "target_max": (config.flex_of(device.id).target_max or high) if high is not None else None,
        "changed": changed,
        "changed_until": override.until.isoformat() if changed and override.until else None,
        "until_unplugged": changed and override.until_done,
    }


def integration_state(
    config: SunflowConfig, result: Any, plan_at: datetime | None, sample: Any, controller: PlanController | None,
    now: datetime, last_error: str | None = None, loads: OneTimeLoads | None = None, heat_pump: FlowShadow | None = None,
    appliances: Appliances | None = None,
) -> dict[str, Any]:
    """Everything the integration shows as entities, from the latest plan and measurement."""
    slots = list(result.plan.slots) if result is not None and result.plan is not None else []
    current = next((s for s in slots if _start(s) <= now < _start(s) + timedelta(minutes=15)), None)
    ahead = [s for s in slots if _start(s) + timedelta(minutes=15) > now]
    capacity = result.battery.capacity_wh if result is not None and getattr(result, "battery", None) else None
    in_an_hour = next((s for s in ahead if _start(s) >= now + timedelta(hours=1)), None)
    cheapest = min(ahead, key=lambda s: (s.price, _start(s)), default=None)
    surplus = None
    if sample is not None and sample.pv_w is not None and sample.load_w is not None:
        surplus = max(sample.pv_w - sample.load_w, 0.0)
    devices = []
    for device in config.devices:
        if controller is None or not controller.controllable(device):
            continue
        status = controller.statuses.get(device.id)
        devices.append(
            {
                "id": device.id,
                "name": device.name,
                # Switched on for this device; it is controlled while the main switch is on as well
                "enabled": config.control.devices.get(device.id, False),
                "controlled": config.control.enabled and config.control.devices.get(device.id, False),
                **({k: v for k, v in asdict(status).items() if k in ("action", "power_w", "reason", "phases", "limit_w", "error")} if status else {}),
            }
        )
    consumers = []
    for info in getattr(result, "flex", None) or []:
        runs = [s for s in ahead if (getattr(s, "flex_w", None) or {}).get(info.name, 0.0) >= RUNS_FROM_W]
        consumers.append(
            {
                "id": info.device_id,
                "name": info.name,
                "kind": info.kind,
                "level": None if info.soc_assumed else info.current,
                "target": info.target,
                "unit": info.unit,
                "vehicle": info.vehicle,
                "need_wh": info.need_wh,
                "planned_wh": sum(s.flex_w[info.name] for s in runs) * 0.25,
                "next_start": _start(runs[0]).isoformat() if runs else None,
                "running": current is not None and (current.flex_w or {}).get(info.name, 0.0) >= RUNS_FROM_W,
                "reason": info.reason,
                **_by_hand(config, info, now),
            }
        )
    if loads is not None:
        try:
            loads.update(slots, now)
        except (ArithmeticError, TypeError, ValueError) as err:
            # One load that cannot be placed must not take the integration's state (and its watchdog) down
            _LOGGER.warning("Placing the one-time loads failed: %s", err)
    load_list = loads.as_list() if loads is not None else []
    return {
        "calendar": calendar(ahead, consumers_of(result), load_list),
        # What hands the devices back if the App stops: those Sunflow controls, and a heat pump it switched off
        "fallback": [
            *(controller.fallback if controller is not None and config.control.enabled else []),
            *(heat_pump.fallback_calls(now) if heat_pump is not None else []),
        ],
        "time": now.isoformat(),
        "loads": load_list,
        "control": {"enabled": config.control.enabled, "paused": controller.paused if controller else None},
        "strategy": {"default": config.optimizer.strategy, "effective": config.effective_strategy(now)},
        "plan": {
            "updated": plan_at.isoformat() if plan_at else None,
            "error": last_error,
            "action": current.action if current else None,
            "action_power_w": current.action_power_w if current else None,
            "price_ct": round(current.price * 100, 2) if current else None,
            "feed_in_ct": round(current.feed_in * 100, 2) if current else None,
            "cheapest_start": _start(cheapest).isoformat() if cheapest else None,
            "cheapest_price_ct": round(cheapest.price * 100, 2) if cheapest else None,
            "soc_in_an_hour_pct": round(in_an_hour.soc_wh / capacity * 100, 1) if in_an_hour and capacity else None,
            "savings_eur": round(result.plan.savings, 2) if slots else None,
            "grid_charging": current is not None and current.action == "force_charge" and current.import_w > RUNS_FROM_W,
            "curtailing": current is not None and (getattr(current, "curtail_w", 0.0) or 0.0) > RUNS_FROM_W,
        },
        "live": {
            "pv_w": sample.pv_w if sample else None,
            "load_w": sample.load_w if sample else None,
            "grid_w": sample.grid_w if sample else None,
            "battery_w": sample.battery_w if sample else None,
            "soc_pct": round(sample.soc_wh / capacity * 100, 1) if sample and sample.soc_wh is not None and capacity else None,
            "surplus_w": surplus,
            "surplus": surplus is not None and surplus >= SURPLUS_FROM_W,
        },
        "devices": devices,
        "consumers": consumers,
        # Consumers that are only measured: cheapest start, and the run Sunflow was asked to start
        "appliances": appliance_states(config, appliances, slots, now, loads) if appliances is not None else [],
        # Cars worth plugging in now (at home, energy planned soon)
        "plug_in": list(getattr(result, "plug_in_hints", None) or []),
    }


class NewLoad(BaseModel):
    """A one-time run to place in the plan."""

    model_config = ConfigDict(allow_inf_nan=False)

    name: str = Field(min_length=1)
    energy_wh: float = Field(gt=0, le=100_000)
    # A run of a few watts would last for weeks
    power_w: float = Field(ge=10, le=50_000)
    # With an offset: compared with the plan's slots
    earliest: AwareDatetime | None = None
    finish_by: AwareDatetime | None = None


@router.post("/integration/loads")
async def add_load(request: Request, body: NewLoad) -> dict[str, Any]:
    """Place a one-time run (e.g. the washing machine) at its cheapest start; Home Assistant switches it."""
    loads: OneTimeLoads = request.app.state.loads
    load = OneTimeLoad(**body.model_dump())
    loads.loads.append(load)
    runner = request.app.state.runner
    try:
        loads.update(list(runner.latest.plan.slots) if runner.latest is not None else [], datetime.now(UTC))
    except (ArithmeticError, TypeError, ValueError) as err:
        # A load that cannot be placed must not stay: every later state request would fail on it
        loads.loads.remove(load)
        raise HTTPException(status_code=422, detail=str(err)) from err
    loads.save()
    return next(item for item in loads.as_list() if item["id"] == load.id)


class StartRequest(BaseModel):
    """One run of a measured consumer Sunflow starts at its cheapest time."""

    # With an offset: compared with the plan's slots
    finish_by: AwareDatetime | None = None


@router.post("/appliances/{device_id}/start")
async def plan_appliance_start(request: Request, device_id: str, body: StartRequest) -> dict[str, Any]:
    """Start this run at its cheapest time within a day (or finished by a time); replaces one asked for before."""
    runner, loads = request.app.state.runner, request.app.state.loads
    config: SunflowConfig = request.app.state.store.load()
    if (device := config.device(device_id)) is None or not device.start_entity:
        raise HTTPException(status_code=404, detail="No start entity chosen for this device")
    if not config.control.enabled:
        raise HTTPException(status_code=422, detail=t("Sunflow steuert gerade nicht"))
    if (run := runner.appliances.run(device_id)) is None:
        raise HTTPException(status_code=422, detail=t("Noch zu wenige Läufe gemessen (mindestens zwei in den letzten 10 Tagen)"))
    if (runner.appliances.power(device_id) or 0.0) >= RUNNING_W:
        raise HTTPException(status_code=422, detail=t("Das Gerät läuft gerade"))
    now = datetime.now(UTC)
    load = OneTimeLoad(
        name=device.name, energy_wh=run.energy_wh, power_w=run.power_w, device_id=device_id,
        finish_by=body.finish_by or now + START_WITHIN + run.duration,
    )
    if (found := best_start(load, list(runner.latest.plan.slots) if runner.latest is not None else [], now)) is None:
        raise HTTPException(status_code=422, detail=t("Bis dahin passt kein ganzer Lauf in den Plan"))
    load.start, load.cost_eur = found
    loads.loads = [other for other in loads.loads if other.device_id != device_id] + [load]
    loads.save()
    return next(item for item in loads.as_list() if item["id"] == load.id)


@router.delete("/integration/loads/{load_id}")
async def remove_load(request: Request, load_id: str) -> None:
    """Forget a one-time run."""
    loads: OneTimeLoads = request.app.state.loads
    if not any(load.id == load_id for load in loads.loads):
        raise HTTPException(status_code=404, detail="Unknown load")
    loads.loads = [load for load in loads.loads if load.id != load_id]
    loads.save()


@router.get("/config/integration")
async def get_integration_settings(request: Request) -> dict[str, Any]:
    """What the integration gets."""
    return request.app.state.store.load().integration.model_dump()


@router.put("/config/integration")
async def set_integration_settings(request: Request, body: IntegrationSettings) -> dict[str, Any]:
    """Choose what the integration gets; it follows within its next forecast update."""
    store = request.app.state.store
    config = store.load()
    config.integration = body
    store.save(config)
    return body.model_dump()


@router.post("/integration/replan")
async def replan(request: Request) -> dict[str, Any]:
    """Plan again now (e.g. from a button in Home Assistant)."""
    _replan(request)
    return {"requested": True}


async def _today(request: Request) -> dict[str, Any] | None:
    if (ha := getattr(request.app.state, "ha", None)) is None or not ha.connected:
        return None
    try:
        return energy_today(request.app.state, await _local_tz(request))
    except HAError:
        return None


@router.get("/integration/plan")
async def get_integration_plan(request: Request) -> dict[str, Any]:
    """The plan from now on per quarter hour, for charts and automations in Home Assistant."""
    runner = request.app.state.runner
    if (result := runner.latest) is None:
        raise HTTPException(status_code=422, detail=t("Plan wird noch berechnet"))
    now = datetime.now(UTC)
    capacity = result.battery.capacity_wh if result.battery else None
    return {
        "updated": runner.status.last_plan.isoformat() if runner.status.last_plan else None,
        "slots": [
            {
                "start": slot.start.isoformat(),
                "end": slot.end.isoformat(),
                "price_ct": round(slot.price * 100, 2),
                "price_estimated": slot.price_estimated,
                "feed_in_ct": round(slot.feed_in * 100, 2),
                "pv_w": round(slot.pv_w),
                # The house without what Sunflow plans (consumers)
                "load_w": round(slot.load_w),
                "consumers": {name: round(power) for name, power in slot.flex_w.items()},
                "grid_w": round(slot.import_w - slot.export_w),
                "battery_w": round(slot.charge_w - slot.discharge_w) if capacity else None,
                "soc_pct": round(slot.soc_wh / capacity * 100, 1) if capacity else None,
                "action": slot.action,
            }
            for slot in result.plan.slots
            if slot.end > now
        ],
    }


@router.get("/integration/state")
async def get_integration_state(request: Request) -> dict[str, Any]:
    """State for the Sunflow integration's entities."""
    runner = request.app.state.runner
    config = request.app.state.store.load()
    now = datetime.now(UTC)
    return integration_state(
        config,
        runner.latest,
        runner.status.last_plan,
        runner.fresh_sample(now),
        getattr(request.app.state, "controller", None),
        now,
        runner.status.last_error,
        getattr(request.app.state, "loads", None),
        getattr(getattr(runner, "heat_pump", None), "flow", None),
        runner.appliances,
    ) | {
        # Climate entity "Haus" (design/heat_pump.md, 6, 16); None: no rooms and no heat pump
        "house": house_status(request, config),
        # Energy and costs since midnight, every five minutes; None until first computed
        "today": await _today(request),
        # Devices that are controlled or measure, each with what is wrong with it
        "health": device_problems(
            config, _library(request).profiles, getattr(request.app.state, "controller", None), await _snapshot_if_connected(request), now
        ),
    }
