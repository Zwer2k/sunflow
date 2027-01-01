"""Collect forecasts, prices and battery state and run the optimizer."""

import asyncio
from bisect import bisect_right
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from itertools import pairwise
import logging
import math
from statistics import fmean, median
import time
from typing import Any

from sunflow.config.models import (
    BATTERY_PRIORITY_ID,
    DeviceConfig,
    FeedIn,
    ForecastPlane,
    SunflowConfig,
    Vehicle,
)
from sunflow.config.site import plane_places
from sunflow.control.charger import ChargerReady, ChargerWatch
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import (
    battery_actions,
    controls_battery,
    planned_battery,
    supported_action,
)
from sunflow.devices.resolver import preview
from sunflow.devices.site import device_kind, device_parameters
from sunflow.devices.site_values import site_values
from sunflow.devices.vehicle_values import means_plugged
from sunflow import energy_charts, price_weather
from sunflow.ha import HAClient, HACommandError, HAError
from sunflow.i18n import N_, number, t
from sunflow.log_state import Conditions

from . import battery_overhead
from .appliances import Running
from .grid_fees import with_grid_fees
from .habits import (
    ConsumerUsage,
    Departure,
    learn_departure,
    learn_usage,
    learn_usage_from_energy,
)
from .hot_water import HotWaterUsage, learn_hot_water
from .legionella import LegionellaWatch, plan_runs, show_runs, with_runs
from .house_plan import ACTIVE as HOUSE_ACTIVE, HouseInput, HousePlan, house_plan, house_setup
from .load_forecast import (
    LoadForecast,
    build_load_forecast,
    combined,
    fetch_hourly_means,
    subtract_loads,
    unmeasured_consumers,
)
from .day_context import NOTHING, DayContext, away_power
from .load_model import LoadModel, fixed_fade
from .optimizer import (
    DT_H,
    FULL_FRACTION,
    BatterySpec,
    FlexLoad,
    Plan,
    Settings,
    SlotInput,
    optimize,
)
from .price_estimate import Estimate, RegionWeather, estimate, from_history
from .pv_learning import PvCorrection, cloud_class
from .pv_spread import PvSpread
from .pv_sun import SunCorrection
from .snow import SNOW_SHARE, Hour as SnowHour, Snow, follow, forecast_hours
from .sources import (
    NO_SCHEDULE_ADAPTERS,
    ForecastPoint,
    PricePoint,
    detect_price_adapter,
    fetch_prices,
    forecast_solar_forecast,
    is_exchange,
    price_factor,
    resample,
    solcast_forecast,
    sum_forecasts,
    with_surcharges,
)
from .timing import lap, timed
from .trips import Trip, next_trip, vehicle_trips
from .vehicle_soc import estimator
from .vehicle_usage import VehicleUsage, usage_from as vehicle_usage_from
from .vehicles import (
    PHASE_VOLTS,
    Recognized,
    car_limit,
    car_phases,
    recognize,
    soc_of,
    syncs_limit,
    vehicle_current_limits,
    vehicle_max_power,
)

_LOGGER = logging.getLogger(__name__)
# Sources the plan makes do without: logged when they fail and when they work again
CONDITIONS = Conditions(_LOGGER)

_LOGGER = logging.getLogger(__name__)

# The plan looks this far ahead; beyond the published prices with estimated ones
HORIZON_HOURS = 96
# Database queries change slowly; every replan (each quarter hour) reusing them keeps
# the load on the recorder low. On a failure the last result stays good enough
HOURLY_TTL = timedelta(hours=1)
HABITS_TTL = timedelta(hours=6)
# A trip entered in the calendar soon counts
TRIPS_TTL = timedelta(minutes=5)
# Price history whose mean per hour estimates prices not published yet
PRICE_HISTORY_DAYS = 14
_query_cache: dict[tuple[str, ...], tuple[float, Any]] = {}


async def cached[T](key: tuple[str, ...], ttl: timedelta, fetch: Callable[[], Awaitable[T]]) -> T:
    """Result of fetch, at most ttl old; the last known one when Home Assistant fails."""
    hit = _query_cache.get(key)
    if hit is not None and time.monotonic() - hit[0] < ttl.total_seconds():
        return hit[1]
    try:
        value = await fetch()
    except HACommandError:
        if hit is not None:
            return hit[1]
        raise
    _query_cache[key] = (time.monotonic(), value)
    return value

MIN_HORIZON_HOURS = 4
SLOT = timedelta(minutes=15)
# Without any price, a nominal one makes the optimizer maximize self-consumption
NOMINAL_PRICE = 0.30


PRIORITY_STEP = 0.001
# €/kWh for needs that must be met (above any price)
MUST_HAVE_COST = 2.0
# €/kWh per quarter hour of delay for "Sofort": more than any tariff step, so it starts at once
FAST_URGENCY = 0.5
# €/kWh per quarter hour of delay without a time to be ready by: 0.4 ct/kWh a day, so a new plan does not put it off
# again and again for (nearly) the same price
WAIT_URGENCY = 4e-5
CHARGE_RESERVE = 1.25
# € per start of a battery charger: well above the solver's tolerance and small price steps
CHARGER_START_COST = 0.05
# Above this a loadpoint counts as charging right now
CHARGING_W = 500.0
# Heating 1 litre of water by 1 K takes 1.163 Wh
WATER_WH_PER_LITRE_KELVIN = 1.163
# Target of a heating own consumer when none is set (evcc loadpoints report their own)
DEFAULT_HOT_WATER_C = 60.0
HEATER_DEADLINE = timedelta(hours=24)
# Charger of an e-bike or tool battery: energy from the socket per energy into the battery
CHARGER_EFFICIENCY = 0.85
# A car at home but not plugged in: hinted when the plan gives it this much within this time
PLUG_IN_HINT_AHEAD = timedelta(hours=6)
PLUG_IN_HINT_MIN_WH = 1000.0
MIN_CHARGE_W = 100.0
SLOT_HOURS = 0.25
# A car without a departure (set or learned) is charged within this time
VEHICLE_DEADLINE = timedelta(hours=48)
# A car not ready at its time charges on this long; one plugged in less than this before had no chance to be ready
LATE = timedelta(hours=2)
# The learned main usage counts as deadline only this long ahead, so there is time to heat
HEATER_MIN_LEAD = timedelta(hours=3)
# Reason of a consumer without a daily need (a recommendation asks for it)
NO_DAILY_NEED = N_("Energiebedarf pro Tag fehlt")
# Without a configured daily need the tank is assumed to cool down by this much per day
HEATER_DAILY_DROP_K = 10
# A hot water tank at this temperature counts as empty (0 %)
COLD_WATER_C = 15.0


@dataclass(kw_only=True)
class FlexInfo:
    """Need of a loadpoint as seen by the planner, also when it is not planned."""

    device_id: str
    name: str
    kind: str
    current: float | None
    target: float | None
    unit: str
    need_wh: float
    deadline: datetime | None
    max_power_w: float
    # Need in every following 24 h window (hot water used, daily consumption)
    daily_wh: float = 0.0
    # Own consumers: what of the daily need was already taken today
    taken_wh: float = 0.0
    # May draw from the home battery (the user's setting; "only PV surplus" never does)
    uses_battery: bool = True
    # At once with full power ("Sofort", "Schnellstmöglich", below the minimum SoC): no waiting for sun or conditions
    fast: bool = False
    # The deadline is the departure learned from the history
    learned_departure: bool = False
    # A plugged-in car without a time: until when the first plan promised to charge it; the next ones keep to it
    promised: datetime | None = None
    # A plugged-in car's ready time and since when the plans know of it; not ready then: that time, it charges on at once
    due: datetime | None = None
    due_since: datetime | None = None
    late: datetime | None = None
    # Vehicles: the trip from its calendar this charge is for (departure, km, soc_pct)
    trip: Trip | None = None
    # Hours charging takes longer than at full power, as the car takes less near full (learned)
    slower_h: float = 0.0
    reason: str | None = None  # why nothing is planned
    # Wallboxes with assigned vehicles: the one recognized, and how
    vehicle_id: str | None = None
    vehicle: str | None = None
    vehicle_method: str | None = None
    # Recognized by this card: its number and how it is shown (its name, else "Karte 3")
    vehicle_card: int | None = None
    vehicle_card_label: str | None = None
    # A car is connected but not one of the assigned: the wallbox regulates itself
    unknown_vehicle: bool = False
    # Level over time (vehicle %, tank °C): its sensor, energy per unit (from the grid),
    # what the storage loses per day, and the range shown as 0..100 %
    level_entity: str | None = None
    wh_per_unit: float | None = None
    loss_wh_per_day: float = 0.0
    level_range: tuple[float, float] | None = None
    # Tanks: temperature another heat source keeps (learned), the forecast does not fall below it
    level_floor: float | None = None
    # Vehicles: battery capacity, to show the level as energy
    capacity_wh: float | None = None
    # Hot water and cars on the way: the usual draw per slot (learned), and from how many days
    drawn_wh: list[float] = field(default_factory=list)
    usage_days: int = 0
    # A car on the way: when it usually comes back (planned from then on), with which SoC
    expected_arrival: datetime | None = None
    arrival_soc: float | None = None
    # At home (its presence sensor) but not plugged in: worth plugging in when energy is planned
    at_home: bool = False
    # Vehicles: the charge limit set in the car, when it lowers the target
    car_limit: float | None = None
    # Below its minimum SoC: charged at once up to it
    min_soc_charge: bool = False
    # Its SoC is unknown: current counts from empty when it was plugged in
    soc_assumed: bool = False
    # Tanks with the legionella protection on: its temperature, when it was last reached, by when it has to be
    # again, and the run in this plan
    legionella_c: float | None = None
    legionella_reached: datetime | None = None
    legionella_due: datetime | None = None
    legionella_start: datetime | None = None
    legionella_wh: float = 0.0


def plug_in_hints(infos: list[FlexInfo], slots: list[Any], now: datetime) -> list[dict[str, Any]]:
    """Cars at home but not plugged in that the plan gives energy soon: worth plugging in."""
    hints = []
    for info in infos:
        if not info.at_home:
            continue
        soon = [s for s in slots if s.start < now + PLUG_IN_HINT_AHEAD and (s.flex_w or {}).get(info.name, 0.0) >= MIN_CHARGE_W]
        energy = sum(s.flex_w[info.name] for s in soon) * SLOT_HOURS
        if energy < PLUG_IN_HINT_MIN_WH:
            continue
        # The share the PV surplus covers (what the house does not use)
        pv = sum(min(s.flex_w[info.name], max(s.pv_w - s.load_w, 0.0)) for s in soon) * SLOT_HOURS
        hints.append(
            {
                "vehicle_id": info.vehicle_id, "vehicle": info.vehicle, "wallbox_id": info.device_id, "wallbox": info.name,
                "start": soon[0].start.isoformat(), "energy_wh": round(energy), "pv_wh": round(pv),
            }
        )
    return hints


def is_home(vehicle_id: str, presences: dict[str, Departure] | None, states: dict[str, dict[str, Any]] | None) -> bool:
    """Whether the car's presence sensor says it is at home now."""
    presence = (presences or {}).get(vehicle_id)
    state = str((states or {}).get(presence.entity_id or "", {}).get("state", "")) if presence else ""
    return bool(state) and state.lower() not in ("unknown", "unavailable") and means_plugged(state, presence.on_states, presence.off_states)


def coming_back(recognized: Recognized, assigned: list[Vehicle], connected: bool) -> tuple[Vehicle | None, str | None]:
    """The recognized car; with none plugged in, the only car of the wallbox is the one that comes back."""
    if recognized.vehicle is None and not connected and len(assigned) == 1:
        return assigned[0], "expected"
    return recognized.vehicle, recognized.method


def on_the_way(
    info: FlexInfo, connected: bool, usages: dict[str, VehicleUsage] | None, habits: dict[str, Departure] | None,
    slot_starts: list[datetime], tz: tzinfo, presences: dict[str, Departure] | None = None,
    states: dict[str, dict[str, Any]] | None = None,
) -> list[float] | None:
    """SoC a car on the way uses per slot until its usual arrival (none while plugged in); None without enough learned data or its SoC.

    A car at home but not plugged in may be plugged in any time; a car's own presence
    habit (when it comes home) wins over the plug-in times at the wallbox.
    """
    if connected:
        return []
    vehicle = info.vehicle_id or ""
    if vehicle in (presences or {}) and is_home(vehicle, presences, states) and info.current is not None:
        info.expected_arrival, info.at_home = slot_starts[0], True
        return [0.0] * len(slot_starts)
    usage = (usages or {}).get(vehicle)
    presence = (presences or {}).get(vehicle)
    habit = presence if presence is not None and presence.arrival_workday is not None else (habits or {}).get(info.device_id)
    arrival = habit.next_arrival(slot_starts[0], tz) if habit is not None and usage is not None else None
    if usage is None or arrival is None or arrival >= slot_starts[-1] + SLOT or info.current is None:
        return None
    info.expected_arrival, info.usage_days = arrival, usage.days
    return [usage.used_pct(start, min(start + SLOT, arrival), tz) if start < arrival else 0.0 for start in slot_starts]


def hot_water_need(
    info: FlexInfo, drawn: HotWaterUsage | None, ready_by: datetime | None, params: dict[str, Any],
    slot_starts: list[datetime], tz: tzinfo,
) -> None:
    """Deadline, daily need and draw per slot of a tank, from its learned usage where known."""
    wh_per_kelvin = params["tank_l"] * WATER_WH_PER_LITRE_KELVIN
    # Without a ready time: hot by the usual main usage, with time enough to heat
    first = ready_by or (drawn.next_peak(slot_starts[0] + HEATER_MIN_LEAD, tz) if drawn else slot_starts[0] + HEATER_DEADLINE)
    info.deadline = min(first, slot_starts[-1] + SLOT)
    info.daily_wh = params.get("daily_energy_wh") or (drawn.daily_wh if drawn else HEATER_DAILY_DROP_K * wh_per_kelvin)
    info.wh_per_unit, info.loss_wh_per_day = wh_per_kelvin, info.daily_wh
    if drawn is not None:
        info.drawn_wh = [drawn.drawn_wh(start, start + SLOT, tz) for start in slot_starts]
        info.usage_days = drawn.days
        info.level_floor = drawn.floor_c


def expected_levels(info: FlexInfo, slots: list[Any]) -> list[float]:
    """Level at the end of every slot (vehicle %, tank °C) from the planned power and the losses."""
    if info.current is None or info.soc_assumed or not info.wh_per_unit:
        return []
    level, result = info.current, []
    for index, slot in enumerate(slots):
        hours = (slot.end - slot.start).total_seconds() / 3600
        # The learned draw of this slot, else an even share of the daily need
        drawn = info.drawn_wh[index] if index < len(info.drawn_wh) else info.loss_wh_per_day * hours / 24
        energy = (slot.flex_w or {}).get(info.name, 0.0) * hours - drawn
        level += energy / info.wh_per_unit
        if info.level_range is not None:
            low, high = info.level_range
            # A car stops at full; a tank does not cool below cold water or what its other heat source keeps
            level = min(max(level, low), high) if info.kind == "vehicle" else max(level, low, info.level_floor or low)
        result.append(round(level, 2))
    return result


def _number(states: dict[str, dict[str, Any]], entity_id: str | None) -> float | None:
    """The numeric state of an entity; None without a usable value."""
    try:
        return float(states[entity_id]["state"]) if entity_id else None
    except KeyError, TypeError, ValueError:
        return None


def leave_to_wallbox(info: FlexInfo, reason: str | None, paused: bool, unknown: set[str]) -> None:
    """A car plugged in whose need nobody can tell: the wallbox regulates itself, unless it is paused."""
    if paused:
        info.reason = t("pausiert")
        return
    info.reason = t("{reason} – Wallbox regelt selbst", reason=reason)
    info.unknown_vehicle = True
    unknown.add(info.device_id)


def charger_need(
    info: FlexInfo, device: DeviceConfig, charger: ChargerReady | None, states: dict[str, dict[str, Any]], target: float | None
) -> str | None:
    """Need of a load with a battery of its own; the reason when it is not planned (not ready, no energy)."""
    if charger is None or not charger.ready or device.charger is None:
        return t("Nicht ladebereit (nicht angesteckt oder voll)")
    soc = _number(states, device.charger.soc_entity)
    if soc is not None and device.charger.capacity_wh:
        info.current, info.unit = soc, "%"
        info.target = target if target is not None else 100.0
        info.need_wh = max(info.target - soc, 0.0) / 100 * device.charger.capacity_wh / CHARGER_EFFICIENCY
    elif charger.energy_wh:
        # Without a SoC the charge may take longer than the learned mean: the planned time has a
        # reserve, and the charger is switched off anyway once it draws no more power
        info.need_wh = charger.energy_wh * CHARGE_RESERVE
    else:
        return t("Energie je Ladung fehlt (Einstellungen → Geräte → Akku laden)")
    return None


def flex_loads(
    config: SunflowConfig,
    profiles: dict[str, dict[str, Any]],
    snapshot: Snapshot,
    slot_starts: list[datetime],
    tz: tzinfo,
    battery_capacity_wh: float | None = None,
    departures: dict[str, Departure] | None = None,
    usages: dict[str, ConsumerUsage] | None = None,
    hot_water: dict[str, HotWaterUsage] | None = None,
    vehicle_usages: dict[str, VehicleUsage] | None = None,
    presences: dict[str, Departure] | None = None,
    chargers: dict[str, ChargerReady] | None = None,
    trips: dict[str, list[Trip]] | None = None,
    days_off: frozenset[date] = frozenset(),
    consumed: Callable[[str, datetime], float] | None = None,
    promised: dict[str, tuple[str | None, datetime]] | None = None,
    due: dict[str, tuple[str | None, datetime, datetime]] | None = None,
) -> tuple[list[FlexLoad], list[FlexInfo], list[str], tuple[tuple[str, float], ...]]:
    """Derive the energy need of every flexible consumer from live values and its settings.

    consumed: what a consumer (device id) took since then, in Wh; promised: per wallbox the car and the time of
    FlexInfo.promised in the plan before; due: per wallbox the car, its ready time and since when it is known.
    Also returns the storages (name, Wh) the home battery waits for before charging from PV.
    """
    loads: list[FlexLoad] = []
    by_device: dict[str, FlexLoad] = {}
    # Per vehicle: current level and target in %, Wh per %
    # Per vehicle or hot water tank: current level and target (% or °C), Wh per unit
    storages: dict[str, tuple[float, float, float]] = {}
    # Vehicles plugged in whose level Sunflow does not know (not recognized yet): what waits for them keeps waiting
    unknown: set[str] = set()
    infos: list[FlexInfo] = []
    warnings: list[str] = []
    if not slot_starts:
        return loads, infos, warnings, ()
    horizon_end = slot_starts[-1] + SLOT
    order = config.priority_order()
    battery_rank = order.index(BATTERY_PRIORITY_ID)
    flex_ids = [i for i in order if i != BATTERY_PRIORITY_ID]
    for device in config.devices:
        profile = profiles[device.profile]
        if "loadpoint" not in profile["capabilities"] and "load" not in profile["capabilities"]:
            continue
        settings, paused = config.effective_flex(device, slot_starts[0])
        ready_by = next_time(settings.ready_by, slot_starts[0], tz) if settings.ready_by else None
        # Whether there is a time it has to be ready by (set, learned or its day's end)
        has_time = ready_by is not None
        roles = {
            r.role: r
            for r in preview(
                profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()}
            )
        }
        params = {p["name"]: p["effective"] for p in device_parameters(profile, device, snapshot)}
        restart_wh, min_power, overhead_w, wear_full = 0.0, 0.0, 0.0, 0.0
        kind = device_kind(profile, device, snapshot) or ("load" if "load" in profile["capabilities"] else "vehicle")
        usage = (usages or {}).get(device.id)
        max_power = params.get("max_power") or (usage.running_w if usage and usage.running_w else 0.0)
        if "setpoint" in profile.get("roles", {}):
            # Stepless: anything from its smallest power up
            min_power = params.get("min_power") or 0.0
        # A loadpoint reports the tank temperature as its "SoC", an own heating consumer as temperature
        level = roles.get("vehicle_soc") or roles.get("temperature")
        current = level.value if level is not None else None
        target = roles["limit_soc"].value if "limit_soc" in roles else None
        if kind == "heater" and target is None:
            target = DEFAULT_HOT_WATER_C
        if settings.target is not None:
            target = settings.target
        info = FlexInfo(
            device_id=device.id,
            name=device.name,
            kind=kind,
            current=current,
            target=target,
            unit={"heater": "°C", "vehicle": "%"}.get(kind, ""),
            need_wh=0.0,
            deadline=None,
            max_power_w=max_power,
        )
        infos.append(info)
        info.level_entity = level.entity_id if level is not None else None

        if kind == "heater":
            litres = params.get("tank_l")
            if not litres:
                info.reason = t("Speichervolumen fehlt in den Kenndaten")
                warnings.append(t("{name}: Speichervolumen fehlt – Warmwasser wird nicht eingeplant.", name=device.name))
                continue
            if current is None or target is None:
                info.reason = t("Temperatur oder Ziel nicht lesbar")
                continue
            info.need_wh = max(target - current, 0) * litres * WATER_WH_PER_LITRE_KELVIN
            hot_water_need(info, (hot_water or {}).get(device.id), ready_by, params, slot_starts, tz)
            has_time = has_time or device.id in (hot_water or {})
            storages[device.id] = (current, target, litres * WATER_WH_PER_LITRE_KELVIN)
            # Shown as share between cold water and the target
            info.level_range = (COLD_WATER_C, max(target, COLD_WATER_C + 1))
            if settings.alternative_cost_ct is None:
                warnings.append(
                    t(
                        "{name}: Kosten der üblichen Heizung (z. B. Fernwärme) fehlen – Sunflow heizt im Zweifel mit Netzstrom. Preis unter Einstellungen → Verbraucher eintragen.",
                        name=device.name,
                    )
                )
        elif kind == "load" and device.charger is not None:
            if (reason := charger_need(info, device, (chargers or {}).get(device.id), snapshot.states, target)) is not None:
                info.reason = reason
                continue
            info.deadline = min(ready_by or slot_starts[0] + HEATER_DEADLINE, horizon_end)
        elif kind == "load":
            # Set by the user, else learned from the power sensor
            daily = params.get("daily_energy_wh") or (usage.daily_wh if usage else None)
            if not daily:
                info.reason = t(NO_DAILY_NEED)
                continue
            # Its day ends when it has to be done, else at midnight
            day_end = ready_by or next_time("00:00", slot_starts[0], tz)
            if consumed is not None:
                info.taken_wh = consumed(device.id, day_end.astimezone(tz) - timedelta(days=1))
            info.need_wh = max(daily - info.taken_wh, 0.0)
            info.deadline = min(day_end, horizon_end)
            info.daily_wh = daily
            has_time = True
        else:
            connected = roles.get("connected") is not None and roles["connected"].raw_state == "on"
            vehicle = None
            if assigned := config.vehicles_at(device.id):
                recognized = recognize(config, device, roles, snapshot.states)
                vehicle, method = coming_back(recognized, assigned, connected)
                if vehicle is None:
                    if connected:
                        leave_to_wallbox(info, recognized.reason, paused, unknown)
                    else:
                        info.reason = t("Fahrzeug nicht angesteckt")
                    continue
                info.vehicle_id, info.vehicle, info.vehicle_method = vehicle.id, vehicle.name, method
                restart_wh = vehicle.restart_kwh * 1000
                charge_share, overhead_w = estimator.losses(vehicle)
                wear_full = vehicle.fast_wear_ct / 100
                limits = vehicle_current_limits(params, vehicle)
                # With phase switching it can go down to one phase
                phases = 1 if "phase_switch" in profile and params.get("phase_mode") != 3 else limits["phases"]
                min_power = limits["min_current_a"] * PHASE_VOLTS * phases
                card = recognized.card if method == "card" else None
                if card is not None:
                    info.vehicle_card, info.vehicle_card_label = card.number, card.name or t("Karte {number}", number=card.number)
                if (limit := vehicle_max_power(vehicle)) is not None and max_power:
                    # The car's own charger may take less than the wallbox gives
                    max_power = info.max_power_w = min(max_power, limit)
                if (on_phases := car_phases(vehicle)) and max_power:
                    # A charger on fewer phases than the wallbox draws only on those (plug-in hybrids)
                    max_power = info.max_power_w = min(max_power, (params.get("max_current_a") or 16) * PHASE_VOLTS * on_phases)
                params = params | {"vehicle_capacity_wh": vehicle.capacity_wh, "charge_efficiency_pct": charge_share * 100}
                # The car's own sensor first; without one what the wallbox reports (EEBUS, OCPP, evcc)
                own = soc_of(vehicle, snapshot.states)
                current = info.current = own if own is not None else current
                info.level_entity = vehicle.soc_entity or info.level_entity
                info.capacity_wh, info.level_range = vehicle.capacity_wh, (0.0, 100.0)
                # How this vehicle charges at this wallbox, with the scanned card its own settings; a change in
                # the control tab still applies on top
                profile_at = config.charging_profile(vehicle.id, device.id)
                base = card.flex if card is not None else profile_at.flex if profile_at else None
                settings, paused = config.effective_flex(device, slot_starts[0], base)
                ready_by = next_time(settings.ready_by, slot_starts[0], tz) if settings.ready_by else None
                target = info.target = settings.target if settings.target is not None else target
                if (limit := car_limit(vehicle, snapshot.states)) is not None and limit < (target or 100) and not syncs_limit(vehicle):
                    # The car stops at its own limit: more is neither planned nor waited for
                    target = info.target = info.car_limit = limit
            # On the way: planned from its usual arrival with the SoC it usually comes back with
            used = on_the_way(info, connected, vehicle_usages, departures, slot_starts, tz, presences, snapshot.states)
            if used is None:
                info.reason = t("Fahrzeug nicht angesteckt")
                # Nothing planned and no usage learned: the chart keeps its SoC until it is plugged in
                if (capacity := params.get("vehicle_capacity_wh")) and info.current is not None:
                    info.wh_per_unit, info.capacity_wh, info.level_range = capacity / 100, capacity, (0.0, 100.0)
                continue
            current = info.arrival_soc = max(info.current - sum(used), 0.0) if used else current
            capacity = params.get("vehicle_capacity_wh")
            if not capacity:
                leave_to_wallbox(info, t("Akkukapazität fehlt in den Kenndaten"), paused, unknown)
                warnings.append(t("{name}: Akkukapazität des Fahrzeugs fehlt – Laden wird nicht eingeplant.", name=device.name))
                continue
            if current is None and connected and vehicle is not None:
                # Safety first (as evcc): counts as empty plus what it got here, until the car reports or takes no more
                current = info.current = estimator.assumed(vehicle)
                info.soc_assumed = True
            if current is None:
                leave_to_wallbox(info, t("Ladestand des Fahrzeugs unbekannt"), paused, unknown)
                continue
            if connected and vehicle is not None and vehicle.min_soc_pct and current < vehicle.min_soc_pct:
                # Up to the minimum at once, from the grid or the battery as well; then the strategy again
                target = info.target = min(target or 100, vehicle.min_soc_pct)
                settings = settings.model_copy(update={"strategy": "fast", "uses_battery": True})
                info.min_soc_charge = True
            learned = (departures or {}).get(device.id)
            has_time = ready_by is not None
            if ready_by:
                info.deadline = min(ready_by, horizon_end)
            elif learned and (departure := learned.next_after(info.expected_arrival or slot_starts[0], tz, days_off)) is not None:
                # No departure set: the car usually leaves at this time
                info.deadline = min(departure, horizon_end)
                info.learned_departure = has_time = True
            else:
                # A longer plan must not put charging off for days
                info.deadline = min(slot_starts[0] + VEHICLE_DEADLINE, horizon_end)
            trip = next_trip(
                (trips or {}).get(info.vehicle_id or "", []), info.deadline if has_time else None,
                info.expected_arrival or slot_starts[0], horizon_end, tz,
            )  # fmt: skip
            if trip is not None:
                info.trip = trip
                if trip.departure < info.deadline or not has_time:
                    info.deadline, info.learned_departure = trip.departure, False
                has_time = True
                if trip.soc_pct is not None and target is not None and not info.min_soc_charge:
                    # Never below the usual target, nor above what the car itself allows
                    target = info.target = max(target, min(trip.soc_pct, info.car_limit or 100.0))
            plan_soc = roles["plan_soc"].value if "plan_soc" in roles else None
            plan_time = roles["plan_time"].raw_state if "plan_time" in roles else None
            if plan_soc and plan_time and plan_time not in ("unknown", "unavailable"):
                # A charging plan in evcc sets target and departure
                try:
                    info.deadline = min(datetime.fromisoformat(plan_time), horizon_end)
                    target = info.target = plan_soc
                    has_time = True
                except ValueError:
                    pass
            efficiency = (params.get("charge_efficiency_pct") or 90) / 100
            info.need_wh = max((target or 100) - current, 0) / 100 * capacity / efficiency
            if not has_time and connected and info.need_wh > 0 and settings.strategy != "pv_only":
                car, by = (promised or {}).get(device.id, (None, None))
                # Another car, or the time has passed (e.g. paused meanwhile): counted anew
                info.promised = by if by is not None and car == info.vehicle_id and by > slot_starts[0] else slot_starts[0] + VEHICLE_DEADLINE
                info.deadline = min(info.promised, horizon_end)
            if connected and has_time:
                car, by, since = (due or {}).get(device.id, (None, None, None))
                known = by is not None and since is not None and car == info.vehicle_id
                if (
                    known and by <= slot_starts[0] < by + LATE and by - since >= LATE
                    and info.need_wh > 0 and settings.strategy != "pv_only"
                ):
                    # Not ready in time and still here: on as fast as possible instead of waiting for tomorrow's time
                    info.late, info.due, info.due_since = by, by, since
                    info.deadline, info.learned_departure = min(by + LATE, horizon_end), False
                    settings = settings.model_copy(update={"strategy": "fast"})
                else:
                    info.due, info.due_since = info.deadline, since if known and by == info.deadline else slot_starts[0]
            if vehicle is not None and info.need_wh > 0:
                info.slower_h = estimator.extra_hours(vehicle, current, target or 100, max_power, efficiency)
            info.wh_per_unit, info.level_range = capacity / 100 / efficiency, (0.0, 100.0)
            info.capacity_wh = capacity
            # The chart drains the car on its way (the expected levels start from now)
            info.drawn_wh = [pct * info.wh_per_unit for pct in used]
            storages[device.id] = (current, target or 100, capacity / efficiency / 100)

        # "Sofort" pressed by hand: until the target is reached it heats at any price, and nothing beyond that is a must
        override = config.overrides.get(device.id)
        at_once = override is not None and override.strategy == "fast" and override.active(datetime.now(UTC))
        must_now = at_once and settings.alternative_cost_ct is not None
        later_needs = daily_needs(slot_starts, info.deadline, info.daily_wh) if info.daily_wh and not must_now else []
        if info.need_wh <= 0 and not later_needs:
            info.reason = (
                t("Tagesbedarf für heute gedeckt") if info.taken_wh
                else t("Das Auto nimmt nichts mehr und gilt als voll") if info.soc_assumed and (info.current or 0.0) >= 100
                else t("Ziel bereits erreicht")
            )
            continue
        if paused:
            info.reason = t("pausiert")
            continue
        rank = flex_ids.index(device.id) if device.id in flex_ids else len(flex_ids)
        end = slot_starts[later_needs[-1][1] - 1] + SLOT if later_needs else info.deadline
        if info.slower_h:
            # Done earlier by what the last percent take longer
            end = max(end - timedelta(hours=info.slower_h), (info.expected_arrival or slot_starts[0]) + SLOT)
        info.uses_battery = settings.uses_battery and settings.strategy != "pv_only"
        info.fast = settings.strategy == "fast"
        by_device[device.id] = load = (
            FlexLoad(
                name=device.name,
                energy_wh=info.need_wh,
                later_needs=later_needs,
                max_power_w=max_power,
                available=[start < end and (info.expected_arrival is None or start >= info.expected_arrival) for start in slot_starts],
                # With an alternative heat source the need is optional at that price
                unmet_cost=settings.alternative_cost_ct / 100
                if settings.alternative_cost_ct is not None and not at_once
                else MUST_HAVE_COST,
                pv_only=settings.strategy == "pv_only",
                urgency=FAST_URGENCY if info.fast else 0.0 if has_time else WAIT_URGENCY,
                # "Only PV surplus" excludes the home battery as a source
                uses_battery=info.uses_battery,
                # 0.1 ct/kWh per rank: decides only when loads compete for the same energy
                priority_bonus=PRIORITY_STEP * (len(flex_ids) - rank),
                below_battery=order.index(device.id) > battery_rank if device.id in order else True,
                expected=info.expected_arrival is not None,
                # Switched on and off only (a socket, no power steps or current): off or nearly full power
                on_off="switch" in profile.get("roles", {}) and "current" not in profile.get("roles", {}) and not device.power_steps,
                running=("switch" in roles and roles["switch"].raw_state == "on") or charging_now(roles),
                restart_wh=restart_wh,
                min_power_w=min_power or FlexLoad.min_power_w,
                overhead_w=overhead_w,
                wear_full=wear_full,
                # Charging a battery in pieces strains it (in the cold even more): one block if at all possible
                start_cost=CHARGER_START_COST if device.charger is not None else None,
            )
        )
        loads.append(load)
    fast = {i.device_id for i in infos if i.fast}
    loads = list(with_conditions(config, by_device, storages, battery_capacity_wh, unknown, fast).values())
    return loads, infos, warnings, storage_gates(config, BATTERY_PRIORITY_ID, by_device, storages)


def charging_now(roles: dict[str, Any]) -> bool:
    """Whether the charger draws power right now (a car charging: continuing costs no restart)."""
    power = roles.get("charge_power") or roles.get("power")
    return power is not None and (power.value or 0) >= CHARGING_W


def storage_gates(
    config: SunflowConfig,
    device_id: str,
    by_device: dict[str, FlexLoad],
    storages: dict[str, tuple[float, float, float]],
) -> tuple[tuple[str, float], ...]:
    """Energy (Wh) the planned vehicles and tanks above an entry must get before it is released."""
    gates = []
    for condition in config.valid_conditions(device_id):
        # A vehicle not plugged in (also one only expected back) or a storage that is not planned does not hold anything back
        if condition.device_id in storages and condition.device_id in by_device and not by_device[condition.device_id].expected:
            current, target, wh_per_unit = storages[condition.device_id]
            # A condition above the storage's target is met once the target is reached
            required = max(min(condition.min_pct, target) - current, 0) * wh_per_unit
            if required > 0:
                gates.append((by_device[condition.device_id].name, required))
    return tuple(gates)


def with_conditions(
    config: SunflowConfig,
    by_device: dict[str, FlexLoad],
    storages: dict[str, tuple[float, float, float]],
    battery_capacity_wh: float | None,
    unknown: set[str] | frozenset[str] = frozenset(),
    fast: set[str] | frozenset[str] = frozenset(),
) -> dict[str, FlexLoad]:
    """Apply the priority conditions as gates; storages map to (current, target, Wh per unit).

    A condition on a vehicle that is plugged in with an unknown level keeps the gate closed. Those in fast ("Sofort")
    ignore their conditions.
    """
    result = {}
    for device_id, load in by_device.items():
        if config.device(device_id) is None or device_id in fast:
            result[device_id] = load
            continue
        battery_wh: float | None = None
        for condition in config.valid_conditions(device_id):
            if condition.device_id == BATTERY_PRIORITY_ID and battery_capacity_wh:
                battery_wh = max(battery_wh or 0.0, battery_capacity_wh * config.battery_limit_pct(condition.min_pct) / 100)
        after = list(storage_gates(config, device_id, by_device, storages))
        closed = any(c.device_id in unknown for c in config.valid_conditions(device_id))
        result[device_id] = (
            replace(load, gate_battery_wh=battery_wh, gate_after=after, gate_closed=closed)
            if battery_wh or after or closed
            else load
        )
    return result


def daily_needs(slot_starts: list[datetime], first_deadline: datetime, daily_wh: float) -> list[tuple[int, int, float]]:
    """Recurring 24 h needs after the first deadline, as long as a whole window fits the horizon."""
    needs = []
    window_start = first_deadline
    while True:
        window_end = window_start + timedelta(hours=24)
        if window_end > slot_starts[-1] + SLOT:
            return needs
        first = sum(1 for start in slot_starts if start < window_start)
        end = sum(1 for start in slot_starts if start < window_end)
        needs.append((first, end, daily_wh))
        window_start = window_end


def next_time(hhmm: str, after: datetime, tz: tzinfo) -> datetime:
    """Return the next local wall-clock time hh:mm after the given moment."""
    hour, minute = (int(x) for x in hhmm.split(":"))
    local = after.astimezone(tz)
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local:
        # Build tomorrow's time from the date so DST changes keep the wall clock
        tomorrow = (local + timedelta(days=1)).date()
        candidate = datetime(tomorrow.year, tomorrow.month, tomorrow.day, hour, minute, tzinfo=tz)
    return candidate


@dataclass(frozen=True, kw_only=True)
class Buffer:
    """Energy the battery should still hold at the end of an expensive period."""

    slot: int
    wh: float
    penalty: float  # €/kWh missing


@dataclass(kw_only=True)
class Headroom:
    """Room kept free in the battery for more PV than planned, at the end of a sunny period."""

    slot: int
    wh: float  # room for the PV above the plan
    max_wh: float  # what all batteries hold at most then
    penalty: float  # €/kWh above it


@dataclass(frozen=True, kw_only=True)
class SlotOutlook:
    """Forecast, weather and price of one slot, recorded for learning where there is no plan."""

    price: float | None = None
    # Sum of the planes with an inverter; None unless every one of them answered
    pv_w: float | None = None
    planes: dict[str, float] = field(default_factory=dict)
    unused_planes: dict[str, float] = field(default_factory=dict)
    cloud: float | None = None
    temperature: float | None = None


@dataclass(kw_only=True)
class PlanResult:
    """Plan with the inputs' provenance and warnings."""

    plan: Plan
    battery_device: str | None = None
    load: LoadForecast | None = None
    price_source: str = "none"
    pv_planes: int = 0
    flex: list[FlexInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    battery: BatterySpec | None = None
    # Every planned battery as (device id, name, spec), the first one is battery
    batteries: list[tuple[str, str, BatterySpec]] = field(default_factory=list)
    reserve_wh: float = 0.0
    reserve_dip_wh: tuple[float, ...] = ()
    care: BatteryCare | None = None
    # Uncorrected PV forecast and forecast cloud coverage per slot (for learning)
    raw_pv: list[float] = field(default_factory=list)
    # Per slot the corrected range of the forecast (p10, p90), for the chart
    pv_band: list[tuple[float | None, float | None]] = field(default_factory=list)
    # What the battery should still hold at the end of each expensive period
    buffers: list[Buffer] = field(default_factory=list)
    headrooms: list[Headroom] = field(default_factory=list)
    # Measured / planned PV of the recent days, when enough are recorded
    pv_spread: PvSpread | None = None
    # Snow on the modules now or ahead (planes, since/from, until, cause), None without
    snow: dict[str, Any] | None = None
    # Days off, home office and nobody at home within the plan, None without any
    day_context: dict[str, Any] | None = None
    # Exchange price from a service on the internet: its source and licence, to be named with it
    exchange_attribution: dict[str, str] | None = None
    # How the prices not published yet were estimated (usual course or wind and sun), None without any
    price_estimate: Estimate | None = None
    # The net exchange price the plan used (feed-in, grid signal), published and estimated
    exchange: list[PricePoint] = field(default_factory=list)
    plane_forecasts_now: dict[str, float] = field(default_factory=dict)
    # Per plane and slot: Solcast's forecast (raw, low = p10, high = p90) and the learned expectation
    plane_pv: dict[str, dict[str, list[float | None]]] = field(default_factory=dict)
    plane_corrections: dict[str, PvCorrection] = field(default_factory=dict)
    # Per plane not used for planning (no inverter chosen, e.g. a second forecast service) and slot: its
    # forecast, only recorded to compare the services
    unused_pv: dict[str, list[float]] = field(default_factory=dict)
    clouds: list[float | None] = field(default_factory=list)
    temperatures: list[float | None] = field(default_factory=list)
    load_model: LoadModel | None = None
    usages: dict[str, ConsumerUsage] = field(default_factory=dict)
    vehicle_usages: dict[str, VehicleUsage] = field(default_factory=dict)
    plug_in_hints: list[dict[str, Any]] = field(default_factory=list)
    pv_correction: PvCorrection | None = None
    # The room heating planned with the house (design/heat_pump.md, 14): in the plan ("Lernen + Regeln"),
    # from a second run only shown ("Nur Lernen"), or why not
    house: HousePlan | None = None
    # Without a plan (no battery, or its data unreadable): what is known about the current slot
    outlook: SlotOutlook | None = None


async def consumer_usages(
    client: HAClient, config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot
) -> dict[str, ConsumerUsage]:
    """Learned daily energy (and running power) of own consumers with a power sensor or energy counter."""
    result = {}
    for device in config.devices:
        profile = profiles[device.profile]
        if "load" not in profile["capabilities"]:
            continue
        roles = {
            r.role: r
            for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
            if r.entity_id
        }
        # The power sensor also tells the running power; a counter only the energy
        if "power" in roles:
            entity, learner = roles["power"].entity_id, learn_usage
        elif "energy" in roles:
            entity, learner = roles["energy"].entity_id, learn_usage_from_energy
        else:
            continue
        try:
            usage = await cached(("usage", entity), HABITS_TTL, lambda entity=entity, learner=learner: learner(client, entity))
        except HAError as err:
            CONDITIONS.failed(f"usage:{entity}", "Learning the usage of %s from %s failed: %s", device.name, entity, err)
            continue
        CONDITIONS.ok(f"usage:{entity}")
        if usage is not None:
            result[device.id] = usage
    return result


async def hot_water_usages(
    client: HAClient, config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot, now: datetime, tz: tzinfo
) -> dict[str, HotWaterUsage]:
    """Learned hot water usage of tanks with a temperature and a heating power sensor."""
    result = {}
    for device in config.devices:
        profile = profiles[device.profile]
        if device_kind(profile, device, snapshot) != "heater":
            continue
        roles = {
            r.role: r
            for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
            if r.entity_id
        }
        params = {p["name"]: p["effective"] for p in device_parameters(profile, device, snapshot)}
        level = roles.get("temperature") or roles.get("vehicle_soc")
        power = roles.get("power") or roles.get("charge_power")
        if level is None or power is None or not params.get("tank_l"):
            continue
        wh_per_kelvin = params["tank_l"] * WATER_WH_PER_LITRE_KELVIN
        try:
            usage = await cached(
                ("hot_water", level.entity_id, power.entity_id),
                HABITS_TTL,
                lambda t=level.entity_id, p=power.entity_id, k=wh_per_kelvin: learn_hot_water(client, t, p, k, now, tz),
            )
        except HAError as err:
            CONDITIONS.failed(f"hot_water:{device.id}", "Learning the hot water use of %s failed: %s", device.name, err)
            continue
        CONDITIONS.ok(f"hot_water:{device.id}")
        if usage is not None:
            result[device.id] = usage
    return result


async def learned_vehicle_usages(
    client: HAClient, config: SunflowConfig, now: datetime, tz: tzinfo, own: dict[str, list[tuple[datetime, float]]] | None
) -> dict[str, VehicleUsage]:
    """Learned use per car from its SoC statistics, else from Sunflow's own samples (own: car id -> hourly SoC)."""
    result = {}
    for vehicle in config.vehicles:
        if not vehicle.soc_entity:
            continue
        try:
            # The highest value per hour: a car's cloud sending 0 % for a moment would look like driving
            socs = await cached(
                ("hourly_max", vehicle.soc_entity),
                HABITS_TTL,
                lambda e=vehicle.soc_entity: fetch_hourly_means(client, e, now, kind="max"),
            )
            CONDITIONS.ok(f"vehicle_soc:{vehicle.id}")
        except HAError as err:
            CONDITIONS.failed(f"vehicle_soc:{vehicle.id}", "History of the SoC of %s unavailable: %s", vehicle.name, err)
            socs = []
        # A sensor without statistics: the samples Sunflow kept itself
        if (usage := vehicle_usage_from(socs or (own or {}).get(vehicle.id, []), tz)) is not None:
            result[vehicle.id] = usage
    return result


async def vehicle_presences(client: HAClient, config: SunflowConfig, tz: tzinfo) -> dict[str, Departure]:
    """When each car with a presence sensor usually comes home and leaves."""
    result = {}
    for vehicle in config.vehicles:
        if not vehicle.plugged_entity:
            continue
        try:
            result[vehicle.id] = await cached(
                ("presence", vehicle.plugged_entity),
                HABITS_TTL,
                lambda v=vehicle: learn_departure(client, v.plugged_entity or "", tz, v.plugged_on_states, v.plugged_off_states),
            )
            CONDITIONS.ok(f"presence:{vehicle.id}")
        except HAError as err:
            CONDITIONS.failed(f"presence:{vehicle.id}", "Learning when %s leaves failed: %s", vehicle.name, err)
            continue
    return result


async def vehicle_departures(
    client: HAClient, config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot, tz: tzinfo
) -> dict[str, Departure]:
    """Typical departure per loadpoint with a connected sensor (vehicles only)."""
    result = {}
    for device in config.devices:
        profile = profiles[device.profile]
        if "loadpoint" not in profile["capabilities"] or device_kind(profile, device, snapshot) != "vehicle":
            continue
        role = next(
            (
                r
                for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
                if r.role == "connected"
            ),
            None,
        )
        if role is None or not role.entity_id:
            continue
        try:
            result[device.id] = await cached(
                ("departure", role.entity_id), HABITS_TTL, lambda entity=role.entity_id: learn_departure(client, entity, tz)
            )
            CONDITIONS.ok(f"departure:{device.id}")
        except HAError as err:
            CONDITIONS.failed(f"departure:{device.id}", "Learning the departures at %s failed: %s", device.name, err)
            continue
    return result


def weather_entity(config: SunflowConfig, snapshot: Snapshot) -> str | None:
    """The configured weather entity, else the first one in Home Assistant."""
    if config.optimizer.weather_entity:
        return config.optimizer.weather_entity
    return next((e for e in sorted(snapshot.states) if e.startswith("weather.")), None)


async def weather_forecast(
    client: HAClient, entity_id: str | None, slot_starts: list[datetime], attributes: tuple[str, ...]
) -> dict[str, list[float | None]]:
    """Values of the weather entity's hourly forecast (e.g. cloud_coverage, temperature) per slot."""
    empty = {attribute: [None] * len(slot_starts) for attribute in attributes}
    if not entity_id or not slot_starts:
        return empty
    try:
        response = await client.call_service(
            "weather", "get_forecasts", {"type": "hourly"}, target={"entity_id": entity_id}, return_response=True
        )
        forecast = response["response"][entity_id]["forecast"]
    except (HAError, KeyError, TypeError) as err:
        # Corrections and models then work without weather
        CONDITIONS.failed("weather", "Weather forecast of %s unavailable, planning without weather: %s", entity_id, err)
        return empty
    CONDITIONS.ok("weather")
    by_hour = {
        datetime.fromisoformat(item["datetime"]).astimezone(UTC).replace(minute=0, second=0, microsecond=0): item
        for item in forecast
        if "datetime" in item
    }
    if not by_hour:
        return empty
    known = sorted(by_hour)

    def nearest(moment: datetime) -> dict[str, Any] | None:
        # The hourly forecast starts with the next hour; the current one takes its neighbour
        hour = moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        if hour in by_hour:
            return by_hour[hour]
        closest = min(known, key=lambda h: abs(h - hour))
        return by_hour[closest] if abs(closest - hour) <= timedelta(hours=2) else None

    items = [nearest(start) for start in slot_starts]
    return {attribute: [item.get(attribute) if item else None for item in items] for attribute in attributes}


async def cloud_coverage(client: HAClient, entity_id: str | None, slot_starts: list[datetime]) -> list[float | None]:
    """Forecast cloud coverage (%) per slot."""
    return (await weather_forecast(client, entity_id, slot_starts, ("cloud_coverage",)))["cloud_coverage"]


@dataclass(kw_only=True)
class BatteryCare:
    """Charge limit and due full charge of the plan."""

    limit_wh: float | None = None
    last_full: datetime | None = None
    full_charge_slot: int | None = None
    full_charge_at: datetime | None = None
    # Overdue: charge full from the grid if PV does not do it in time
    from_grid: bool = False
    # Slots before the full charge in which the grid must not charge the battery
    grid_blocked: frozenset[int] = frozenset()
    # A day with less PV than consumption ahead, for which the charge limit is lifted
    poor_day: date | None = None
    # Lifted for PV only: the grid still charges up to here (the battery below it covers the poor day)
    grid_limit_wh: float | None = None
    notes: list[str] = field(default_factory=list)


WEEKDAYS = (N_("Mo"), N_("Di"), N_("Mi"), N_("Do"), N_("Fr"), N_("Sa"), N_("So"))


def german_time(moment: datetime) -> str:
    """'Mo 16:30' independent of the system locale."""
    return f"{t(WEEKDAYS[moment.weekday()])} {moment:%H:%M}"


def short_date(moment: date | datetime) -> str:
    """'24.12.' in German, '12/24' in English."""
    return t("{day}.{month}.", day=f"{moment:%d}", month=f"{moment:%m}")


def cheapest_window_end(inputs: list[SlotInput], hours: int = 24) -> int:
    """Last slot of the first block with the lowest price within the next hours."""
    ahead = inputs[: hours * 4]
    lowest = min(slot.price for slot in ahead)
    first = next(t for t, slot in enumerate(ahead) if slot.price <= lowest + 1e-9)
    last = first
    while last + 1 < len(ahead) and ahead[last + 1].price <= lowest + 1e-9:
        last += 1
    return last


# Share of the way from the expected (p50) towards the pessimistic PV forecast (p10)
PV_RISK = {"expected": 0.0, "balanced": 0.3, "cautious": 0.7}

# Buffer for a day above the forecast, as the normal quantile it covers: about 4 of 5 days
# ("balanced"), 19 of 20 ("storage")
BUFFER_Z = {"balanced": 0.84, "pv_absorption": 0.84, "storage": 1.64}
# A missing kWh of buffer costs this share of what cheap charging saves per kWh: below the
# saving, so a day above the forecast uses the buffer, above the losses, so it is charged
BUFFER_PENALTY_SHARE = 0.5
# "storage": grid power in expensive periods counts this much more (€/kWh), so charging in cheap
# hours and covering the day from the battery pays even with high losses and wear
STORAGE_PREMIUM = 0.10
# Day to day deviation of the consumption until enough history is there
DEFAULT_LOAD_SPREAD = 0.15
# A slot is cheap when it is within this much of the lowest price 12 h around it
CHEAP_AROUND = 48
CHEAP_TOLERANCE = 0.1
MIN_PRICE_SPREAD = 0.01
# At most this share of the usable capacity is held as a buffer
MAX_BUFFER_SHARE = 0.5
# p10 lies this many standard deviations below p50
P10_Z = 1.2816
P10_SHARE = 0.1


def cheap_slots(prices: list[float]) -> list[bool]:
    """Slots within reach of the lowest price 12 h around them; none where the price hardly changes."""
    cheap = []
    for index in range(len(prices)):
        around = prices[max(index - CHEAP_AROUND, 0) : index + CHEAP_AROUND + 1]
        low, high = min(around), max(around)
        cheap.append(high - low >= MIN_PRICE_SPREAD and prices[index] <= low + CHEAP_TOLERANCE * (high - low))
    return cheap


def storage_buffers(
    inputs: list[SlotInput],
    z: float,
    load_spread: float,
    round_trip: float,
    penalty_share: float,
    max_wh: float,
    premium: float = 0.0,
    pv_low_ratio: float | None = None,
) -> list[Buffer]:
    """A buffer for every expensive period between two cheap ones.

    Consumption and PV are not certain: charging only for the expected need runs the battery
    empty on every day above it. A kWh too little costs the expensive price, a kWh too much
    only stays for the next period and saves the next cheap charge, so the battery is charged
    for a day above the forecast (the share given by z). pv_low_ratio: the poor day's PV as a
    share of the plan's, learned from the measured days; else the pessimistic forecast (p10).
    """
    n = len(inputs)
    prices = [slot.price for slot in inputs]
    cheap = cheap_slots(prices)
    buffers = []
    end = 0
    while end < n:
        if cheap[end]:
            end += 1
            continue
        first = end
        while end < n and not cheap[end]:
            end += 1
        # Only periods that end in a cheap one: that is where the battery can be charged again
        if end == n:
            break
        period = inputs[first:end]
        low = min(prices[max(first - CHEAP_AROUND, 0) : end + CHEAP_AROUND])
        # premium: what the strategy adds to grid power in expensive periods ("storage")
        saving = fmean(slot.price for slot in period) + premium - low / round_trip
        if saving <= 0:
            continue
        load = sum(slot.load_w for slot in period) * DT_H
        pv = sum(slot.pv_w for slot in period) * DT_H
        pv_low = sum(
            slot.pv_w * pv_low_ratio if pv_low_ratio is not None else slot.pv_low_w if slot.pv_low_w is not None else slot.pv_w
            for slot in period
        ) * DT_H
        # Only PV that would cover the house counts; less of a surplus is only less export
        pv_short = max(min(pv, load) - min(pv_low, load), 0.0)
        spread = math.hypot(load_spread * load, pv_short / P10_Z)
        if (wh := min(z * spread, max_wh)) > 0:
            buffers.append(Buffer(slot=end - 1, wh=wh, penalty=penalty_share * saving))
    return buffers


# Below the backup reserve only on a safe forecast: pessimistic PV (p10) against this much
# more consumption than forecast; without a p10 the PV counts as nothing
SAFE_LOAD_FACTOR = 1.25


def reserve_dips(inputs: list[SlotInput], battery: BatterySpec, reserve_wh: float, floor_wh: float, tz: tzinfo) -> list[float]:
    """Per slot how far the battery may be below the reserve at the slot's end (never below floor_wh).

    Only in a day's PV phase (e.g. large loads in the morning) and only as far as that day's safe
    surplus still fills it back to the reserve. Where the PV does not cover the house in between,
    the plan's floor holds the battery, so that surplus stays enough. Evenings and nights keep the
    reserve.
    """
    room = max(reserve_wh - floor_wh, 0.0)
    gain = [
        min(max((slot.pv_low_w or 0.0) - slot.load_w * SAFE_LOAD_FACTOR, 0.0), battery.max_charge_w)
        * battery.efficiency_charge
        * DT_H
        for slot in inputs
    ]
    days = [slot.start.astimezone(tz).date() for slot in inputs]
    dips = [0.0] * len(inputs)
    ahead = 0.0
    sun_seen: dict[date, bool] = {}
    # From the end: the safe surplus still to come on the same day
    for i in range(len(inputs) - 1, -1, -1):
        if i + 1 < len(inputs) and days[i + 1] == days[i]:
            ahead += gain[i + 1]
        else:
            ahead = 0.0
        dips[i] = ahead
    for i, slot in enumerate(inputs):
        sun_seen[days[i]] = sun_seen.get(days[i], False) or slot.pv_w > 0
        # Before sunrise the battery keeps the reserve
        dips[i] = min(dips[i], room) if sun_seen[days[i]] else 0.0
    return dips


# Room for a sunnier day: the same share of the way towards the optimistic forecast as the
# planning goes towards the pessimistic one ("PV aufnehmen" and "Speichernutzung" at least this much)
PV_ABSORPTION_HEADROOM = 0.7
MIN_HEADROOM_WH = 300.0


def headroom_share(strategy: str, risk: float) -> float:
    """Share of the extra PV up to the optimistic forecast to keep room for.

    "storage" charges for a day well below the forecast; without as much room the other way,
    every sunnier day than planned finds the battery full by noon.
    """
    return max(risk, PV_ABSORPTION_HEADROOM) if strategy in ("pv_absorption", "storage") else risk


def hold_cost(inputs: list[SlotInput], round_trip: float, premium: float, wear: float = 0.0) -> float:
    """What a kWh of room costs when the sun does not fill it: missing in the buffer, as the buffer prices it.

    At the tariff after losses and wear: where cheap grid energy saves nothing (it may still charge
    for the grid signal), an empty kWh costs nothing and the room is kept for the sunniest day.
    """
    prices = [slot.price for slot in inputs]
    dear = [price for price, cheap in zip(prices, cheap_slots(prices), strict=True) if not cheap]
    if not dear:
        return 0.0
    return BUFFER_PENALTY_SHARE * max(fmean(dear) + premium - min(prices) / round_trip - wear, 0.0)


def pv_headrooms(
    inputs: list[SlotInput],
    band: list[tuple[float | None, float | None]],
    share: float,
    limit_wh: float,
    extra_penalty: float = 0.0,
    spread: PvSpread | None = None,
    hold: float = 0.0,
    measured: list[float] | None = None,
) -> list[Headroom]:
    """Room to keep free before each sunny period for the PV the optimistic forecast adds.

    With cheap hours every night, holding the battery overnight only saves the price difference;
    a fuller day than planned would then spill PV for the feed-in tariff and buy it back later.
    The room is the share of the extra surplus up to the optimistic forecast; a kWh above it costs
    what that PV would replace (the cheapest price after it, less the feed-in) plus extra_penalty.

    With the learned spread the optimistic day is the one the costs call for: room for as sunny a
    day as is worth it when a kWh of room left empty costs hold and a kWh of spilled PV the penalty
    (spill / (spill + hold) of the days fit in). Slots already measured (measured: share) are known.
    """
    n = len(inputs)
    known = measured or [0.0] * n

    def upper(t: int, ratio: float) -> float:
        return inputs[t].pv_w * (1 + (ratio - 1) * (1 - known[t]))

    if spread is not None:
        high = [upper(t, spread.quantile(1.0)) for t in range(n)]
    else:
        high = [band[t][1] if t < len(band) and band[t][1] is not None else inputs[t].pv_w for t in range(n)]
    sunny = [max(high[t], inputs[t].pv_w) > inputs[t].load_w for t in range(n)]

    def upside(first: int, end: int, top: list[float]) -> float:
        return sum(
            max(max(top[t], inputs[t].pv_w) - inputs[t].load_w, 0.0) - max(inputs[t].pv_w - inputs[t].load_w, 0.0)
            for t in range(first, end)
        ) * DT_H

    result = []
    end = 0
    while end < n:
        if not sunny[end]:
            end += 1
            continue
        first = end
        while end < n and sunny[end]:
            end += 1
        replaced = min(slot.price for slot in inputs[end - 1 : end + CHEAP_AROUND * 2]) - inputs[end - 1].feed_in
        if (penalty := max(replaced, 0.0) + extra_penalty) <= 0:
            continue
        if spread is not None:
            ratio = spread.quantile(penalty / (penalty + hold))
            room = upside(first, end, [upper(t, ratio) if first <= t < end else 0.0 for t in range(n)])
        else:
            room = share * upside(first, end, high)
        if room < MIN_HEADROOM_WH:
            continue
        result.append(Headroom(slot=end - 1, wh=room, max_wh=max(limit_wh - room, 0.0), penalty=penalty))
    return result


# A due full charge is worth this much per kWh missing; overdue it must happen
OVERDUE_FULL_CHARGE_PENALTY = 2.0


# The SoC counts as full from here (BMS readings rarely show exactly 100)
FULL_SOC_PCT = 99
# Live it counts from here, so a running full charge is not stopped just below full
FULL_NOW_SHARE = 0.995


async def last_full_charge(client: HAClient, entity_id: str | None, days: int) -> datetime | None:
    """Start of the last hour in which the SoC reached full, from the hourly statistics."""
    if not entity_id:
        return None
    end = datetime.now(UTC)
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=(end - timedelta(days=days)).isoformat(),
        end_time=end.isoformat(),
        statistic_ids=[entity_id],
        period="hour",
        types=["max"],
    )
    full = [row["start"] for row in result.get(entity_id, []) if (row.get("max") or 0) >= FULL_SOC_PCT]
    return datetime.fromtimestamp(max(full) / 1000, UTC) if full else None


def poor_pv_day(
    pv: list[ForecastPoint], inputs: list[SlotInput], tz: tzinfo, days: int, usable_wh: float = 0.0
) -> date | None:
    """First of the next days whose PV forecast falls short of the expected consumption by more than usable_wh.

    Tomorrow and the following days up to days ahead; today does not count, its PV is
    what the battery is charged with now. Consumption is the mean of the load forecast,
    the PV forecast the full range of the source (beyond the price horizon). usable_wh is
    what the battery holds below its limit: a day it covers needs no lifted limit.
    """
    if not inputs or not pv:
        return None
    daily_load_wh = sum(slot.load_w for slot in inputs) / len(inputs) * 24
    today = inputs[0].start.astimezone(tz).date()
    energy: dict[date, float] = {}
    for point in pv:
        day = point.start.astimezone(tz).date()
        if today < day <= today + timedelta(days=days):
            energy[day] = energy.get(day, 0.0) + point.power * (point.end - point.start).total_seconds() / 3600
    # A day only counts when the forecast reaches past it (some sources leave out the night)
    last = max(point.end for point in pv).astimezone(tz)
    covered = [day for day in sorted(energy) if last >= datetime.combine(day, datetime.max.time(), tz) - timedelta(hours=4)]
    return next((day for day in covered if daily_load_wh - energy[day] > usable_wh), None)


async def battery_care(
    client: HAClient,
    config: SunflowConfig,
    profile: dict[str, Any],
    device: DeviceConfig,
    snapshot: Snapshot,
    battery: BatterySpec,
    inputs: list[SlotInput],
    tz: tzinfo,
    pv: list[ForecastPoint] | None = None,
) -> BatteryCare:
    """Everyday charge limit, and when a full charge is due the slot to reach it.

    The full charge is aimed at the end of the PV surplus on the day it falls due (or
    later in the horizon), so it comes from PV rather than the grid. With
    "unless_poor_days" the limit is lifted while a poor PV day is ahead.
    """
    options = config.optimizer
    care = BatteryCare()
    if options.max_soc_pct < 100:
        limit_wh = battery.capacity_wh * options.max_soc_pct / 100
        reserve_wh = battery.reserve_wh if battery.reserve_wh is not None else (
            battery.capacity_wh * options.backup_reserve_pct / 100 if options.backup_reserve else 0.0
        )
        unless_poor = options.max_soc_mode == "unless_poor_days"
        # Free PV may fill the battery before any dull day; the grid only before one the battery
        # below the limit cannot bridge
        poor = poor_pv_day(pv or [], inputs, tz, options.poor_days_ahead) if unless_poor else None
        usable_wh = max(limit_wh - max(battery.min_soc_wh, reserve_wh), 0.0)
        short = poor_pv_day(pv or [], inputs, tz, options.poor_days_ahead, usable_wh) if poor is not None else None
        if poor is None:
            care.limit_wh = limit_wh
        else:
            care.poor_day = short or poor
            care.grid_limit_wh = None if short is not None else limit_wh
            care.notes.append(
                t(
                    "Wenig PV erwartet am {weekday} {date} – Ladegrenze ausgesetzt, der Speicher darf voll laden.",
                    weekday=t(WEEKDAYS[short.weekday()]), date=short_date(short),
                )
                if short is not None
                else t(
                    "Wenig PV erwartet am {weekday} {date} – PV darf den Speicher über die Ladegrenze füllen, das Netz nicht.",
                    weekday=t(WEEKDAYS[poor.weekday()]), date=short_date(poor),
                )
            )
    every = options.full_charge_every_days
    grid_after = options.full_charge_grid_after_days
    if not (every or grid_after) or not inputs:
        return care
    window = max(every or 0, grid_after or 0) + 3
    entity = soc_entity(profile, device, snapshot)
    key = ("full", str(entity), str(window))
    if battery.soc_wh >= battery.capacity_wh * FULL_NOW_SHARE:
        # The hourly statistics only know it up to two hours later; until then the plan would hold the battery full
        _query_cache[key] = (time.monotonic(), inputs[0].start)
    try:
        care.last_full = await cached(key, HOURLY_TTL, lambda: last_full_charge(client, entity, window))
    except HACommandError:
        # Unknown counts as not full within the window: a full charge gets planned
        care.last_full = None
    since = short_date(care.last_full.astimezone(tz)) if care.last_full else t("vor über {days} Tagen", days=window)
    # Not full within the queried window counts as overdue as well
    if grid_after and (care.last_full is None or inputs[0].start - care.last_full >= timedelta(days=grid_after)):
        care.full_charge_slot = cheapest_window_end(inputs)
        care.full_charge_at = inputs[care.full_charge_slot].start + SLOT
        care.from_grid = True
        care.notes.append(
            t(
                "Vollladung überfällig (zuletzt voll: {since}) – wird bis {time} zum günstigsten Preis aus dem Netz nachgeholt, falls PV nicht reicht.",
                since=since, time=german_time(care.full_charge_at.astimezone(tz)),
            )
        )
        return care
    if not every:
        return care
    due = (care.last_full + timedelta(days=every)) if care.last_full else inputs[0].start
    if due > inputs[-1].start:
        return care
    # Last slot with PV surplus on each day from the due day on
    candidates: dict[Any, int] = {}
    due_day = due.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    for index, slot in enumerate(inputs):
        if slot.start >= due_day and slot.pv_w > slot.load_w:
            candidates[slot.start.astimezone(tz).date()] = index
    cheap = cheap_slots([slot.price for slot in inputs])
    pv_slot = candidates[min(candidates)] if candidates else None
    if pv_slot is not None and fills_from_pv(inputs, battery, pv_slot):
        target, text = pv_slot, N_("Vollladung fällig (zuletzt voll: {since}) – geplant bis {time}.")
    else:
        first = next((index for index, slot in enumerate(inputs) if slot.start >= due_day), 0)
        target = cheap_full_slot(inputs, battery, cheap, first) if options.allow_grid_charge else None
        text = N_("Vollladung fällig (zuletzt voll: {since}) – PV reicht nicht, wird bis {time} im günstigen Tarif nachgeholt.")
    if target is None:
        care.notes.append(
            t("Vollladung fällig (zuletzt voll: {since}) – PV reicht nicht; sie wartet auf einen günstigen Tarif, nach dem am Folgetag nichts eingespeist würde.", since=since)
        )
        return care
    care.full_charge_slot = target
    care.full_charge_at = inputs[target].start + SLOT
    # Only PV or the cheap tariff fill it, never grid power at the normal price
    care.grid_blocked = frozenset(index for index in range(target + 1) if not cheap[index])
    care.notes.append(t(text, since=since, time=german_time(care.full_charge_at.astimezone(tz))))
    return care


# Wh above full that still count as no feed-in after a full charge from the grid
EXPORT_TOLERANCE_WH = 200


def _run_battery(inputs: list[SlotInput], battery: BatterySpec, soc: float, slots: range) -> tuple[float, float]:
    """SoC after the slots on PV and load alone (no grid charging), and the most it would have topped full by."""
    over = 0.0
    for index in slots:
        net = (inputs[index].pv_w - inputs[index].load_w) * SLOT.total_seconds() / 3600
        soc += net * battery.efficiency_charge if net > 0 else net / battery.efficiency_discharge
        soc = max(soc, battery.min_soc_wh)
        if soc > battery.capacity_wh:
            over = max(over, soc - battery.capacity_wh)
            soc = battery.capacity_wh
    return soc, over


def fills_from_pv(inputs: list[SlotInput], battery: BatterySpec, target: int) -> bool:
    """Whether the PV surplus up to the target slot charges the battery full."""
    soc, over = _run_battery(inputs, battery, battery.soc_wh, range(target + 1))
    return over > 0 or soc >= battery.capacity_wh * FULL_FRACTION


def cheap_full_slot(inputs: list[SlotInput], battery: BatterySpec, cheap: list[bool], first: int) -> int | None:
    """End of the first cheap window from first on after which a full battery feeds nothing in for a day."""
    day = int(timedelta(days=1) / SLOT)
    for end in range(first, len(inputs) - day):
        if not cheap[end] or cheap[end + 1]:
            continue
        _, over = _run_battery(inputs, battery, battery.capacity_wh, range(end + 1, end + 1 + day))
        if over <= EXPORT_TOLERANCE_WH:
            return end
    return None


# The problem of a battery whose SoC cannot be read (then the history's last value stands in)
SOC_UNREADABLE = N_("{name}: Ladestand nicht lesbar.")
# A device whose values stand still (sunflow.devices.frozen): its last ones say nothing about now
FROZEN = N_("{name}: seit {time} keine neuen Werte – Sunflow rechnet nicht mit den alten.")
# How old the last valid SoC from the history may be when the live value is missing
SOC_FALLBACK_AGE = timedelta(hours=6)


def soc_entity(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot) -> str | None:
    """Entity of the battery SoC role."""
    role = next(
        (
            r
            for r in preview(
                profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()}
            )
            if r.role == "battery_soc"
        ),
        None,
    )
    return role.entity_id if role else None


async def last_valid_value(client: HAClient, entity_id: str | None, age: timedelta) -> tuple[float, datetime] | None:
    """Last numeric state of an entity within age, with the time it was reported."""
    if not entity_id:
        return None
    end = datetime.now(UTC)
    result = await client.command(
        "history/history_during_period",
        start_time=(end - age).isoformat(),
        end_time=end.isoformat(),
        entity_ids=[entity_id],
        minimal_response=True,
        no_attributes=True,
    )
    for row in reversed(result.get(entity_id, [])):
        try:
            return float(row["s"]), datetime.fromtimestamp(row["lu"], UTC)
        except (KeyError, TypeError, ValueError):
            continue
    return None


def battery_spec(
    profile: dict[str, Any],
    device: DeviceConfig,
    snapshot: Snapshot,
    soc_fallback: float | None = None,
    modules: list[str] | None = None,
) -> tuple[BatterySpec | None, str | None]:
    """Build the battery spec from parameters and the live SoC; returns (spec, problem).

    soc_fallback (%) stands in when the live SoC cannot be read.
    """
    params = {p["name"]: p["effective"] for p in device_parameters(profile, device, snapshot, modules)}
    capacity = params.get("capacity_wh")
    if not capacity:
        return None, t("{name}: Kapazität unbekannt – bitte in den Kenndaten angeben.", name=device.name)
    roles = {
        r.role: r.value
        for r in preview(
            profile,
            snapshot,
            device.ha_device_id,
            {k: o.model_dump() for k, o in device.role_overrides.items()},
        )
    }
    soc = roles.get("battery_soc")
    if soc is None:
        soc = soc_fallback
    if soc is None:
        return None, t(SOC_UNREADABLE, name=device.name)
    # Battery round trip at its terminals (cells, DC/DC), split evenly between directions;
    # the inverter's AC/DC conversion applies to grid charging and to every discharge
    battery_way = math.sqrt((params.get("efficiency_pct") or 90) / 100)
    inverter = (params.get("inverter_efficiency_pct") or 100) / 100
    # A plug-in storage on the house's AC side converts PV as well, not only grid energy
    ac_coupled = profile.get("coupling") == "ac"
    return (
        BatterySpec(
            key=device.id,
            capacity_wh=capacity,
            soc_wh=capacity * soc / 100,
            min_soc_wh=capacity * (params.get("min_soc") or 0) / 100,
            max_charge_w=params.get("max_charge") or 0,
            max_discharge_w=params.get("max_discharge") or 0,
            efficiency_charge=battery_way * inverter if ac_coupled else battery_way,
            efficiency_charge_grid=battery_way * inverter,
            efficiency_discharge=battery_way * inverter,
            standby_w=params.get("standby_w") or 0.0,
            charge_overhead_w=params.get(battery_overhead.PARAMETER) or 0.0,
            charge_typical_w=device.learned.get(battery_overhead.TYPICAL) or 1000.0,
        ),
        None,
    )


# Excluded large-load hours worth a notice: more than this many and this share of the history
LARGE_LOAD_NOTICE_HOURS = 5
LARGE_LOAD_NOTICE_SHARE = 0.02


def short_forecasts(planes: list[Any], ends: list[datetime], published_end: datetime, tz: tzinfo) -> list[str]:
    """One warning per end time for forecasts ending well before the prices (a free plan ends all planes alike)."""
    short: dict[str, list[str]] = {}
    for plane, last in zip(planes, ends, strict=False):
        if last < published_end - timedelta(hours=12):
            short.setdefault(german_time(last.astimezone(tz)), []).append(plane.display_name)
    return [
        t(
            "PV-Prognose „{plane}“ reicht nur bis {time} – danach fehlt ihr Ertrag im Plan (die PV-Prognose ist dort eher zu niedrig).",
            plane=names[0], time=time,
        )
        if len(names) == 1
        else t(
            "PV-Prognosen von {count} Flächen ({planes}) reichen nur bis {time} – danach fehlt ihr Ertrag im Plan (die PV-Prognose ist dort eher zu niedrig).",
            count=len(names), planes=", ".join(names), time=time,
        )
        for time, names in short.items()
    ]


def large_load_notice(load: LoadForecast, threshold_w: float | None) -> str | None:
    """A notice when many hours were left out of the load forecast as large loads."""
    # A few rare peaks (oven, sauna) are what the exclusion is for; many hint at an unknown large consumer
    if threshold_w is None or load.excluded_hours <= max(LARGE_LOAD_NOTICE_HOURS, LARGE_LOAD_NOTICE_SHARE * load.history_hours):
        return None
    return t(
        "{hours} h mit Hausverbrauch über {threshold} kW im Stundenmittel (ohne Wallbox, Heizstab und andere Verbraucher in Sunflow) zählen nicht zur Lastprognose. Steckt ein regelmäßiger Großverbraucher dahinter, lege ihn als Verbraucher an oder setze die Grenze unter Planung höher.",
        hours=load.excluded_hours, threshold=number(threshold_w / 1000),
    )


# Import penalty for "autarky": far above price differences and wear, so the battery
# covers every demand it can and loads go to the PV surplus
AUTARKY_IMPORT_PENALTY_CT = 100.0

# Export penalty for "pv_absorption": large enough to keep room for PV before sunny days
PV_ABSORPTION_PENALTY_CT = 5.0


def optimizer_settings(config: SunflowConfig, battery: BatterySpec, battery_device_id: str = "") -> Settings:
    """Translate the user's planning settings and strategy into optimizer settings."""
    options = config.optimizer
    strategy = config.effective_strategy(datetime.now(UTC))
    autarky = strategy == "autarky"
    cost = config.battery_cost(battery_device_id)
    return Settings(
        wear_ct_per_kwh=cost.wear_ct_per_kwh if cost.include else 0.0,
        # Autarky never charges from the grid
        allow_grid_charge=options.allow_grid_charge and not autarky,
        import_penalty_ct_per_kwh=AUTARKY_IMPORT_PENALTY_CT if autarky else 0.0,
        export_soft_limit_w=options.export_limit_w if options.grid_friendly else None,
        import_soft_limit_w=options.import_limit_w if options.grid_friendly else None,
        export_cap_w=options.export_cap_w,
        export_penalty_ct_per_kwh=PV_ABSORPTION_PENALTY_CT if strategy == "pv_absorption" else 0.0,
        reserve_wh=battery.capacity_wh * options.backup_reserve_pct / 100 if options.backup_reserve else 0.0,
        # The SoC comes in whole percent: one step below the reserve waits for a cheap slot
        reserve_tolerance_wh=battery.capacity_wh * RESERVE_TOLERANCE_SHARE if options.backup_reserve else 0.0,
        high_soc_wh=battery.capacity_wh * options.high_soc_threshold_pct / 100 if options.high_soc_aging else None,
        high_soc_ct_per_kwh_h=options.high_soc_ct_per_kwh_h,
    )


RESERVE_TOLERANCE_SHARE = 0.01


def with_override(battery: BatterySpec, mode: str | None) -> BatterySpec:
    """A battery held from the control tab gives nothing; one running on its own is never forced."""
    if mode == "hold":
        return replace(battery, max_discharge_w=0.0)
    if mode == "self":
        return replace(battery, force_charge=False, force_discharge=False)
    return battery


def further_battery(config: SunflowConfig, battery: BatterySpec, limit_share: float | None) -> BatterySpec:
    """Planning values of a battery besides the first: its own wear, calendar aging and charge limit.

    The backup reserve stays with the first battery (the one on the backup output).
    """
    options = config.optimizer
    cost = config.battery_cost(battery.key)
    return replace(
        battery,
        wear_ct_per_kwh=cost.wear_ct_per_kwh if cost.include else 0.0,
        reserve_wh=0.0,
        # Nothing above the capacity costs: switched off without a threshold
        high_soc_wh=battery.capacity_wh * (options.high_soc_threshold_pct / 100 if options.high_soc_aging else 1),
        soc_limit_wh=battery.capacity_wh * (limit_share if limit_share is not None else 1),
    )


def restrict_to_device(
    battery: BatterySpec, actions: set[str], settings: Settings, warnings: list[str], name: str
) -> BatterySpec:
    """Only plan what the battery can be told: grid charging needs force_charge, export force_discharge, a charge limit limit_charge."""
    if "force_charge" not in actions and settings.allow_grid_charge:
        warnings.append(t("{name} kann nicht zum Laden gezwungen werden – kein Laden aus dem Netz eingeplant.", name=name))
    limit_wh = battery.soc_limit_wh if battery.soc_limit_wh is not None else settings.soc_limit_wh
    limits_charge = "limit_charge" in actions
    if not limits_charge and limit_wh is not None and limit_wh < battery.capacity_wh:
        warnings.append(t("{name} kann das Laden nicht begrenzen: PV füllt ihn auch über die Ladegrenze, das Netz nicht.", name=name))
    if not actions & {"hold", "limit_discharge"}:
        warnings.append(t("{name} lässt sich nicht halten: Er deckt den Verbrauch auch dann, wenn der Plan seine Energie für später aufhebt.", name=name))
    return replace(
        battery, force_charge="force_charge" in actions, force_discharge="force_discharge" in actions, limits_charge=limits_charge
    )


def device_actions(plan: Plan, profile: dict[str, Any], key: str | None = None) -> None:
    """A battery's slot actions as the device carries them out (the closest supported one), in place."""
    for slot in plan.slots:
        share = slot.batteries.get(key) if key is not None else None
        target: Any = share if share is not None else slot
        if (action := supported_action(profile, target.action, target.action_power_w))[0] != target.action:
            target.action, target.action_power_w = action


def feed_in_of(config: SunflowConfig, battery_device: DeviceConfig | None) -> FeedIn | None:
    """Feed-in of the battery inverter's plant first, else the first configured rate (direct marketing needs none)."""
    candidates = ([battery_device] if battery_device else []) + config.devices
    for device in candidates:
        if (feed_in := config.feed_in.get(device.id)) and (feed_in.rate_ct_per_kwh is not None or feed_in.model == "direct"):
            return feed_in
    return None


def feed_in_price(config: SunflowConfig, battery_device: DeviceConfig | None) -> float:
    """Feed-in €/kWh (see feed_in_of)."""
    feed_in = feed_in_of(config, battery_device)
    return feed_in.rate_ct_per_kwh / 100 if feed_in and feed_in.rate_ct_per_kwh is not None else 0.0


def slot_feed_in(inputs: list[SlotInput], feed_in: FeedIn | None, exchange: list[PricePoint] | None = None) -> list[SlotInput]:
    """Feed-in per slot by the net exchange price.

    Solar peak law: nothing at a negative exchange price; without one known only where even the
    import price is negative. Direct marketing: the exchange price plus the rate (market premium),
    at a negative price no premium; without an exchange price the rate as fixed.
    """
    if feed_in is None or feed_in.model == "eeg_fixed":
        return inputs
    rate = (feed_in.rate_ct_per_kwh or 0.0) / 100
    result = []
    market_prices = Timeline(exchange or [])
    for slot in inputs:
        market = market_prices.value(slot.start, "price")
        if feed_in.model == "solar_peak":
            negative = market < 0 if market is not None else slot.price < 0
            result.append(replace(slot, feed_in=0.0) if negative else slot)
        elif market is None:
            result.append(slot)
        else:
            result.append(replace(slot, feed_in=market + rate if market >= 0 else market))
    return result


@dataclass(frozen=True, kw_only=True)
class Exchange:
    """The net exchange price per slot and, from a service on the internet, its source to name."""

    points: list[PricePoint]
    attribution: dict[str, str] | None = None
    # How the prices beyond the published ones were estimated
    estimate: Estimate | None = None


def price_weather_of(config: SunflowConfig) -> RegionWeather | None:
    """Wind and sun over the region for the price estimate, where the user allowed asking for them."""
    return price_weather.CACHE.get() if config.tariff.price_weather else None


def exchange_entity(snapshot: Snapshot, config: SunflowConfig) -> str | None:
    """The entity of the exchange price: the chosen one, else the import price where it is an exchange price."""
    tariff = config.tariff
    if tariff.exchange_entity_id is not None:
        return tariff.exchange_entity_id
    if tariff.import_entity_id:
        state = snapshot.states.get(tariff.import_entity_id)
        entry = next((e for e in snapshot.entities if e["entity_id"] == tariff.import_entity_id), None)
        if state is not None and is_exchange(state, entry):
            return tariff.import_entity_id
    return None


async def past_exchange(
    client: HAClient, snapshot: Snapshot, config: SunflowConfig, start: datetime, end: datetime
) -> list[PricePoint]:
    """The exchange price of a past window, from the same source as the plan's.

    An entity from its hourly statistics; Energy-Charts from the cached prices, which reach some days back.
    """
    entity_id = exchange_entity(snapshot, config)
    if entity_id is None:
        if not config.tariff.energy_charts_zone:
            return []
        try:
            prices = await energy_charts.CACHE.get(config.tariff.energy_charts_zone, datetime.now(UTC))
        except energy_charts.EnergyChartsError:
            return []
        return [p for p in prices.points if p.end > start and p.start < end]
    if (state := snapshot.states.get(entity_id)) is None:
        return []
    days = max(1, math.ceil((end - start).total_seconds() / 86400))
    try:
        hourly = await fetch_hourly_means(client, entity_id, end, days)
    except HAError as err:
        _LOGGER.debug("History of the exchange price unavailable: %s", err)
        return []
    factor = price_factor(state.get("attributes", {}).get("unit_of_measurement")) or 1.0
    return [
        PricePoint(start=moment, end=moment + timedelta(hours=1), price=price * factor)
        for moment, price in hourly
        if moment + timedelta(hours=1) > start and moment < end
    ]


async def exchange_prices(
    client: HAClient, snapshot: Snapshot, config: SunflowConfig, start: datetime, tz: tzinfo
) -> Exchange | None:
    """The net exchange price per slot: the chosen entity, else an exchange import price, else Energy-Charts where allowed.

    Beyond the published prices the usual ones of each hour; None without a source.
    """
    tariff = config.tariff
    entity_id = exchange_entity(snapshot, config)
    if entity_id is None and tariff.energy_charts_zone:
        return await energy_charts_prices(tariff.energy_charts_zone, start, tz, price_weather_of(config))
    if entity_id is None or (state := snapshot.states.get(entity_id)) is None:
        return None
    entry = next((e for e in snapshot.entities if e["entity_id"] == entity_id), None)
    try:
        # Without surcharges and VAT: the market price itself
        points = await fetch_prices(client, state, entry, start, HORIZON_HOURS, tz)
    except HAError as err:
        CONDITIONS.failed("exchange", "Exchange price of %s unavailable for the feed-in: %s", entity_id, err)
        return None
    CONDITIONS.ok("exchange")
    horizon_end = start + timedelta(hours=HORIZON_HOURS)
    estimated = None
    if points and max(p.end for p in points) < horizon_end:
        try:
            history = await cached(
                ("hourly", entity_id), HABITS_TTL, lambda: fetch_hourly_means(client, entity_id, start, PRICE_HISTORY_DAYS)
            )
        except HAError as err:
            # Without it the last known day repeats
            _LOGGER.debug("History of the exchange price unavailable: %s", err)
            history = []
        factor = price_factor(state.get("attributes", {}).get("unit_of_measurement")) or 1.0
        history = [(moment, price * factor) for moment, price in history]
        estimated = estimate(points, history, horizon_end, tz, price_weather_of(config))
        points = estimated.points
    return Exchange(points=points, estimate=estimated) if points else None


async def energy_charts_prices(
    zone: str, start: datetime, tz: tzinfo, weather: RegionWeather | None = None
) -> Exchange | None:
    """The exchange price of a bidding zone from Energy-Charts; beyond the published ones the usual ones of each hour."""
    try:
        prices = await energy_charts.CACHE.get(zone, datetime.now(UTC))
    except energy_charts.EnergyChartsError as err:
        CONDITIONS.failed("exchange", "Exchange price of %s from Energy-Charts unavailable: %s", zone, err)
        return None
    CONDITIONS.ok("exchange")
    ahead = [p for p in prices.points if p.end > start]
    # The past days as the usual course of each hour, like an entity's history
    history = [(p.start, p.price) for p in prices.points if p.end <= start]
    estimated = estimate(ahead, history, start + timedelta(hours=HORIZON_HOURS), tz, weather)
    if not estimated.points:
        return None
    return Exchange(
        points=estimated.points,
        estimate=estimated,
        attribution={"source": energy_charts.SOURCE, "licence": prices.licence, "link": energy_charts.LINK, "zone": zone},
    )


def with_grid_signal(inputs: list[SlotInput], exchange: list[PricePoint], share: float) -> list[SlotInput]:
    """Grid friendly by the exchange price: per slot the share of its deviation from the mean as grid signal.

    Cheap exchange prices mean plenty of (renewable) energy in the grid, dear ones scarcity; with
    a fixed tariff the plan follows them only as far as the signal outweighs losses and wear.
    """
    market = Timeline(exchange)
    values = [market.value(slot.start, "price") for slot in inputs]
    known = [value for value in values if value is not None]
    if not known or share <= 0:
        return inputs
    mean = fmean(known)
    return [
        replace(slot, grid_signal=share * (value - mean)) if value is not None else slot
        for slot, value in zip(inputs, values, strict=True)
    ]


def curtailable_shares(
    config: SunflowConfig,
    profiles: dict[str, dict[str, Any]],
    planes: list[ForecastPlane],
    plane_slots: dict[str, list[float]],
    n: int,
) -> list[float]:
    """Share of the PV per slot from plants Sunflow may limit (their planes).

    Only plants switched to Sunflow's control: limiting often needs extra rights (e.g. the
    installer login), so a plant that merely could be limited is planned without.
    """
    limited = {d.id for d in config.devices if "pv_limit" in profiles[d.profile] and config.control.devices.get(d.id)}
    keys = {p.key for p in planes if p.device_id in limited}
    if not keys:
        return [0.0] * n
    shares = []
    for index in range(n):
        total = sum(powers[index] for powers in plane_slots.values())
        part = sum(powers[index] for key, powers in plane_slots.items() if key in keys)
        shares.append(part / total if total > 0 else 0.0)
    return shares


def value_at(points: list[Any], moment: datetime, attribute: str) -> float | None:
    """Return the attribute of the point covering moment."""
    for point in points:
        if point.start <= moment < point.end:
            return getattr(point, attribute)
    return None


class Timeline:
    """Points with start and end, looked up by moment: by bisection where they follow each other without overlap.

    Gives the same point as value_at (the first covering the moment); points out of order or
    overlapping are searched one by one as there.
    """

    def __init__(self, points: list[Any]) -> None:
        """Index the points by their start."""
        self.points = points
        self._starts = [point.start for point in points]
        self._ordered = all(a.end <= b.start for a, b in pairwise(points)) and all(
            point.start < point.end for point in points
        )

    def at(self, moment: datetime) -> Any | None:
        """The point covering moment, None if none does."""
        if not self._ordered:
            return next((point for point in self.points if point.start <= moment < point.end), None)
        index = bisect_right(self._starts, moment) - 1
        if index >= 0 and moment < self.points[index].end:
            return self.points[index]
        return None

    def value(self, moment: datetime, attribute: str) -> Any | None:
        """The attribute of the point covering moment."""
        point = self.at(moment)
        return getattr(point, attribute) if point is not None else None


# The last hours that, under snow, keep the day's measurement from moving the rest of the day
SNOW_RECENT_HOURS = 3
SNOW_HOUR = timedelta(hours=1)


def with_snow(
    inputs: list[SlotInput],
    band: list[tuple[float | None, float | None]],
    plane_expected: dict[str, list[float]],
    snow: Snow,
) -> tuple[list[SlotInput], list[tuple[float | None, float | None]]]:
    """Covered planes deliver SNOW_SHARE of their PV; the slot's PV and its range shrink by their part of it."""
    slots, ranges = [], []
    for index, (slot, (low, high)) in enumerate(zip(inputs, band, strict=True)):
        covered = snow.at(slot.start) & plane_expected.keys()
        total = sum(powers[index] for powers in plane_expected.values())
        if not covered or total <= 0:
            slots.append(slot)
            ranges.append((low, high))
            continue
        for key in covered:
            plane_expected[key][index] *= SNOW_SHARE
        factor = sum(powers[index] for powers in plane_expected.values()) / total
        slots.append(replace(slot, pv_w=slot.pv_w * factor, pv_low_w=slot.pv_low_w * factor if slot.pv_low_w is not None else None))
        ranges.append((low * factor if low is not None else None, high * factor if high is not None else None))
    return slots, ranges


def build_inputs(
    start: datetime,
    prices: list[PricePoint],
    pv: list[ForecastPoint],
    load: LoadForecast,
    feed_in: float,
) -> list[SlotInput]:
    """Align all series on 15 minute slots until prices run out (at most the horizon)."""
    pv_15 = Timeline(resample(pv, SLOT))
    loads = Timeline(load.points)
    price_points = Timeline(prices)
    inputs = []
    moment = start
    for _ in range(HORIZON_HOURS * 4):
        point = price_points.at(moment)
        gap = None
        if prices and point is None:
            later = [p for p in prices if p.start > moment]
            if not later:
                break
            # A hole in the published prices (one hour without a value, a failed request for today):
            # carried over from its neighbour, not the end of the plan with all prices after it lost
            gap = inputs[-1].price if inputs else min(later, key=lambda p: p.start).price
        price = gap if gap is not None else point.price if point is not None else NOMINAL_PRICE
        inputs.append(
            SlotInput(
                start=moment,
                pv_w=pv_15.value(moment, "power") or 0.0,
                pv_low_w=pv_15.value(moment, "power10"),
                load_w=loads.value(moment, "power") or 0.0,
                price=price,
                feed_in=feed_in,
                price_estimated=gap is not None or (point.estimated if point is not None else False),
            )
        )
        moment += SLOT
    return inputs


# Weight of the live PV deviation halves over this time ahead: a cloud in a broken sky has mostly
# passed after half an hour, a clear sky stays longer (measured over 33 days of recorded slots)
NOWCAST_HALF_LIFE = timedelta(minutes=30)
NOWCAST_CLEAR_HALF_LIFE = timedelta(minutes=60)
NOWCAST_RANGE = (0.2, 3.0)
# From this much measured PV the measurement is clear enough to scale the forecast further
# (a dull forecast on a bright day); no slot ahead gets more than is measured now
NOWCAST_CLEAR_W = 1000.0
NOWCAST_CLEAR_MAX = 10.0
# How the day so far went (measured / raw forecast over the last hours) carries over to the rest
# of the day: a clear or dull day usually stays so longer than a single cloud
DAY_NOWCAST_HALF_LIFE = timedelta(hours=3)
DAY_NOWCAST_RANGE = (0.2, 1.5)
# Less raw forecast energy than this over the last hours (Wh) says nothing about the day
DAY_NOWCAST_MIN_WH = 600.0
# Twilight: the ratio of small values says nothing
NOWCAST_MIN_W = 150.0
# Cloud coverage (%) below which the sky counts as clear, and the share of the risk left then
CLEAR_SKY_CLOUD = 20
CLEAR_SKY_RISK = 0.25


async def plane_forecast(client: HAClient, plane: ForecastPlane, start: datetime) -> list[ForecastPoint] | None:
    """Forecast of one plane from its service, None for an unknown one."""
    match plane.source:
        case "solcast":
            return await solcast_forecast(client, plane.ref, start, HORIZON_HOURS)
        case "forecast_solar":
            return await forecast_solar_forecast(client, plane.ref, start, HORIZON_HOURS)
        case _:
            return None


async def current_price(
    client: HAClient, config: SunflowConfig, snapshot: Snapshot, start: datetime, tz: tzinfo
) -> float | None:
    """The import price (€/kWh) of the slot, None while unknown."""
    tariff = config.tariff
    if tariff.import_entity_id and (state := snapshot.states.get(tariff.import_entity_id)):
        entry = next((e for e in snapshot.entities if e["entity_id"] == tariff.import_entity_id), None)
        try:
            prices = await fetch_prices(
                client, state, entry, start, HORIZON_HOURS, tz, tariff.exchange_surcharge_ct, tariff.exchange_vat_pct
            )
        except HAError as err:
            CONDITIONS.failed("outlook_price", "Price of %s unavailable, recording without it: %s", tariff.import_entity_id, err)
            return None
        CONDITIONS.ok("outlook_price")
    elif tariff.fixed_price_ct is not None:
        prices = [PricePoint(start=start, end=start + SLOT, price=tariff.fixed_price_ct / 100)]
    else:
        return None
    point = Timeline(with_grid_fees(prices, tariff.grid_fees, tz)).at(start)
    return point.price if point is not None else None


async def slot_outlook(
    client: HAClient, config: SunflowConfig, snapshot: Snapshot, start: datetime, tz: tzinfo
) -> SlotOutlook:
    """What learning needs of the slot besides the measurement: PV forecast per plane, weather and price."""
    used: dict[str, float] = {}
    unused: dict[str, float] = {}
    complete = True
    for plane in config.forecast_planes:
        try:
            points = await plane_forecast(client, plane, start)
        except HACommandError as err:
            CONDITIONS.failed(f"outlook:{plane.key}", "PV forecast of %s unavailable, recording without it: %s", plane.display_name, err)
            points = None
        else:
            CONDITIONS.ok(f"outlook:{plane.key}")
        if points is None:
            complete = complete and plane.device_id is None
            continue
        power = Timeline(resample(points, SLOT)).value(start, "power") or 0.0
        (unused if plane.device_id is None else used)[plane.key] = power
    weather = await weather_forecast(client, weather_entity(config, snapshot), [start], ("cloud_coverage", "temperature"))
    return SlotOutlook(
        price=await current_price(client, config, snapshot, start, tz),
        pv_w=sum(used.values()) if used and complete else None,
        planes=used,
        unused_planes=unused,
        cloud=weather["cloud_coverage"][0],
        temperature=weather["temperature"][0],
    )


async def unused_plane_forecasts(
    client: HAClient, config: SunflowConfig, inputs: list[SlotInput], start: datetime
) -> dict[str, list[float]]:
    """Forecast per slot of the planes without an inverter (not planned with); failing ones are left out."""
    result = {}
    for plane in config.forecast_planes:
        if plane.device_id is not None or not inputs:
            continue
        try:
            points = await plane_forecast(client, plane, start)
        except HACommandError as err:
            # Only compared with, not planned with
            _LOGGER.debug("Forecast of plane %s for comparison unavailable: %s", plane.display_name, err)
            continue
        if points is None:
            continue
        slots = Timeline(resample(points, SLOT))
        result[plane.key] = [slots.value(slot.start, "power") or 0.0 for slot in inputs]
    return result


def nowcast_weights(count: int, cloud: float | None = None) -> list[float]:
    """How much the measured PV counts per slot ahead: fully now, half after the half-life of the sky now."""
    half_life = NOWCAST_CLEAR_HALF_LIFE if cloud is not None and cloud < CLEAR_SKY_CLOUD else NOWCAST_HALF_LIFE
    return [0.5 ** ((t * SLOT) / half_life) for t in range(count)]


def day_nowcast(
    inputs: list[SlotInput], raw_pv: list[float], recent: tuple[float, float, float], tz: tzinfo
) -> tuple[list[SlotInput], list[float]]:
    """Move the rest of today's expectation by how the last hours went against what was expected for them.

    recent: measured, raw forecast and expected (learned) energy (Wh) of the last hours. Measured against
    the expectation of the same hours, not against the raw forecast: a roof shaded all morning as learned
    says nothing about the afternoon. Returns the slots and per slot how much the measurement counts
    (0 from tomorrow on).
    """
    measured_wh, raw_wh, expected_wh = recent
    weights = [0.0] * len(inputs)
    if raw_wh < DAY_NOWCAST_MIN_WH or expected_wh <= 0 or not inputs:
        return inputs, weights
    ratio = measured_wh / expected_wh
    today = inputs[0].start.astimezone(tz).date()
    result = []
    for index, (slot, raw) in enumerate(zip(inputs, raw_pv, strict=True)):
        if slot.start.astimezone(tz).date() != today or raw <= 0:
            result.append(slot)
            continue
        weights[index] = 0.5 ** ((index * SLOT) / DAY_NOWCAST_HALF_LIFE)
        # No further than a plausible share of the raw forecast
        target = min(max(slot.pv_w * ratio, raw * DAY_NOWCAST_RANGE[0]), raw * DAY_NOWCAST_RANGE[1])
        pv = slot.pv_w + (target - slot.pv_w) * weights[index]
        factor = pv / slot.pv_w if slot.pv_w > 0 else 1.0
        low = min(slot.pv_low_w * factor, pv) if slot.pv_low_w is not None else None
        result.append(replace(slot, pv_w=pv, pv_low_w=low))
    return result, weights


def nowcast(inputs: list[SlotInput], live_pv_w: float, cloud: float | None = None) -> list[SlotInput]:
    """Carry the current deviation of the measured PV over to the next hours.

    Clouds that are there now (or a sunnier hour than forecast) usually last a while:
    the forecast is scaled by measured / forecast, fully now and fading out ahead, slower
    under a clear sky (cloud: coverage now in %).
    """
    forecast = inputs[0].pv_w
    if max(forecast, live_pv_w) < NOWCAST_MIN_W:
        return inputs
    upper = NOWCAST_CLEAR_MAX if live_pv_w >= NOWCAST_CLEAR_W else NOWCAST_RANGE[1]
    ratio = min(max((live_pv_w + 50) / (forecast + 50), NOWCAST_RANGE[0]), upper)
    result = []
    for slot, weight in zip(inputs, nowcast_weights(len(inputs), cloud), strict=True):
        factor = 1 + (ratio - 1) * weight
        ceiling = max(live_pv_w, slot.pv_w) if ratio > 1 else math.inf
        pv = min(slot.pv_w * factor, ceiling)
        low = min(slot.pv_low_w * factor, pv) if slot.pv_low_w is not None else None
        result.append(replace(slot, pv_w=pv, pv_low_w=low))
    return result


def with_running(inputs: list[SlotInput], now_w: float, ahead_w: list[float]) -> list[SlotInput]:
    """Add what the running appliances take now (the first slot) and are expected to take after it."""
    more = [now_w, *ahead_w[1:]]
    return [
        replace(slot, load_w=slot.load_w + more[t]) if t < len(more) else slot for t, slot in enumerate(inputs)
    ]


def load_nowcast(inputs: list[SlotInput], live_load_w: float, model: LoadModel | None = None, recent_w: float | None = None) -> list[SlotInput]:
    """Start the consumption forecast at what the house uses now, fading into the forecast.

    The forecast knows typical hours, not the moment: someone away or a device running
    now usually lasts a while, but less long than a cloud does. How long is learned (model), with the mean
    deviation of the last hours (recent_w), where that did better than the fixed fade.
    """
    difference = live_load_w - inputs[0].load_w
    ahead = difference * fixed_fade(len(inputs))
    if model is not None and model.fade is not None and model.fade.useful and recent_w is not None:
        learned = model.fade.ahead(difference, recent_w)[: len(inputs)]
        ahead[:] = 0.0
        ahead[: len(learned)] = learned
    return [
        replace(slot, load_w=max(slot.load_w + float(more), 0.0))
        for slot, more in zip(inputs, ahead, strict=True)
    ]


def risk_shares(risk: float, clouds: list[float | None], measured: list[float]) -> list[float]:
    """Share of the way towards the pessimistic forecast per slot.

    Nothing where the PV is being measured (the nowcast covers it) and only a quarter
    under a clear sky: the forecast's spread is about clouds that may or may not come.
    """
    return [
        risk * (1 - known) * (CLEAR_SKY_RISK if cloud is not None and cloud < CLEAR_SKY_CLOUD else 1.0)
        for cloud, known in zip(clouds, measured, strict=True)
    ]


async def optimize_with_house(
    config: SunflowConfig,
    house: HouseInput | None,
    inputs: list[SlotInput],
    temperatures: list[float | None],
    batteries: list[BatterySpec],
    settings: Settings,
    loads: list[FlexLoad],
) -> tuple[Plan, HousePlan | None]:
    """Optimize, with the room heating as the mode wants it (design/heat_pump.md, 14).

    "Lernen + Regeln": the heat pump planned with the house in the plan, its usual draw out of the house
    load. "Nur Lernen": the plan as without room heating, a second run only shows what Sunflow would
    preheat. Off, without a usable house model, outside the heating program ...: no room heating plan.
    The solver is CPU bound and runs in a thread, keeping the event loop (HA connection, API) responsive.
    Without a heat pump there is no room heating to show (None).
    """
    if house is None:
        return await asyncio.to_thread(optimize, inputs, batteries, settings, loads), None
    setup = house_setup(config, house, inputs, temperatures)
    if setup.load is not None and setup.mode == HOUSE_ACTIVE:
        plan = await asyncio.to_thread(optimize, setup.adjusted, batteries, settings, loads, [setup.load])
        return plan, house_plan(config, house, setup, plan)
    plan = await asyncio.to_thread(optimize, inputs, batteries, settings, loads)
    shown = None
    if setup.load is not None:
        try:
            shown = await asyncio.to_thread(optimize, setup.adjusted, batteries, settings, loads, [setup.load])
        except Exception:
            # Only shown: the plan itself goes on without it
            _LOGGER.exception("Planning the room heating (shown only) failed")
    return plan, house_plan(config, house, setup, shown)


def context_summary(context: DayContext, inputs: list[SlotInput], away_w: float | None, tz: tzinfo) -> dict[str, Any] | None:
    """What the consumption forecast of the plan took from the day context."""
    if not inputs:
        return None
    days = sorted({slot.start.astimezone(tz).date() for slot in inputs})
    away = [
        {"start": max(start, inputs[0].start).isoformat(), "end": end.isoformat()}
        for start, end in context.absences
        if away_w is not None and end > inputs[0].start and start < inputs[-1].start
    ]
    result = {
        # A weekend is one anyway
        "days_off": [day.isoformat() for day in days if day in context.days_off and day.weekday() < 5],
        "home_office": [day.isoformat() for day in days if day in context.home_office and day not in context.days_off and day.weekday() < 5],
        "away": away,
        "away_w": away_w if away else None,
    }
    return result if any(result.values()) else None


async def compute_plan(
    client: HAClient,
    config: SunflowConfig,
    profiles: dict[str, dict[str, Any]],
    snapshot: Snapshot,
    start: datetime,
    tz: tzinfo,
    pv_correction: PvCorrection | None = None,
    load_model: LoadModel | None = None,
    plane_corrections: dict[str, PvCorrection] | None = None,
    live_pv_w: float | None = None,
    live_load_w: float | None = None,
    consumer_hours: list[tuple[datetime, float]] | None = None,
    vehicle_hours: dict[str, list[tuple[datetime, float]]] | None = None,
    chargers: ChargerWatch | None = None,
    sun_corrections: dict[str, SunCorrection] | None = None,
    pv_recent: tuple[float, float, float] | None = None,
    house: HouseInput | None = None,
    pv_spread: PvSpread | None = None,
    snow_past: list[SnowHour] | None = None,
    day_context: DayContext = NOTHING,
    consumed: Callable[[str, datetime], float] | None = None,
    promised: dict[str, tuple[str | None, datetime]] | None = None,
    due: dict[str, tuple[str | None, datetime, datetime]] | None = None,
    recent_load_w: float | None = None,
    legionella: LegionellaWatch | None = None,
    running: Running | None = None,
) -> PlanResult:
    """Fetch forecasts and prices, then optimize the battery schedule.

    consumer_hours: hourly power of all controllable consumers from Sunflow's own samples;
    vehicle_hours: hourly SoC per car from them; sun_corrections: correction by sun position;
    pv_recent: measured, raw forecast and expected PV energy (Wh) of the last hours
    per plane, used instead of the hourly one when switched on; pv_spread: how far the measured
    PV of whole days lands from the plan's, for the buffer and the room for more sun. house: the first
    heat pump with the house model and the room temperature, planned with the house (14); snow_past:
    the last hours (weather, measured planes) to follow snow on the modules from; day_context: days off,
    home office and times nobody is at home; consumed, promised and due: see flex_loads.
    """
    snow_past = snow_past or []
    warnings: list[str] = [
        t(FROZEN, name=device.name, time=snapshot.frozen[device.ha_device_id].astimezone(tz).strftime("%d.%m. %H:%M"))
        for device in config.devices
        if device.ha_device_id in snapshot.frozen
    ]
    battery_device = planned_battery(config.devices, profiles)
    if battery_device is None:
        return PlanResult(
            plan=Plan(status="no battery"), warnings=[*warnings, t("Kein steuerbarer Speicher übernommen.")],
            outlook=await slot_outlook(client, config, snapshot, start, tz),
        )  # fmt: skip
    profile = profiles[battery_device.profile]

    async def spec_of(device: DeviceConfig) -> tuple[BatterySpec | None, str | None]:
        device_profile = profiles[device.profile]
        modules = config.battery_modules.get(device.id)
        spec, problem = battery_spec(device_profile, device, snapshot, modules=modules)
        if spec is None and device.ha_device_id not in snapshot.frozen and problem == t(SOC_UNREADABLE, name=device.name):
            # Inverter integrations drop single reads ("unknown"); the last valid value from
            # the history is good enough, the SoC changes slowly
            try:
                fallback = await last_valid_value(client, soc_entity(device_profile, device, snapshot), SOC_FALLBACK_AGE)
            except HACommandError:
                fallback = None
            if fallback is not None:
                value, since = fallback
                spec, problem = battery_spec(device_profile, device, snapshot, soc_fallback=value, modules=modules)
                if since < datetime.now(UTC) - timedelta(minutes=30):
                    warnings.append(
                        t(
                            "{name}: Ladestand seit {time} nicht lesbar – geplant mit dem letzten Wert {value} %.",
                            name=device.name, time=since.astimezone(tz).strftime("%H:%M"), value=f"{value:.0f}",
                        )
                    )
        if spec is not None and (not spec.max_charge_w or not spec.max_discharge_w):
            warnings.append(t("{name}: Lade- oder Entladeleistung ist 0 – der Speicher kann so nicht genutzt werden.", name=device.name))
        return spec, problem

    battery, problem = await timed("battery", spec_of(battery_device))
    if battery is None:
        return PlanResult(
            plan=Plan(status="no battery data"), warnings=[*warnings, problem or ""],
            outlook=await slot_outlook(client, config, snapshot, start, tz),
        )  # fmt: skip
    # Further batteries (e.g. a plug-in storage) are planned together with the first one
    others: list[tuple[DeviceConfig, BatterySpec]] = []
    for device in config.devices:
        if device is battery_device or not controls_battery(profiles[device.profile]):
            continue
        spec, problem = await timed("battery", spec_of(device))
        if spec is None:
            warnings.append(t("{problem} {name} wird nicht eingeplant.", problem=problem or "", name=device.name))
        else:
            others.append((device, spec))

    # Prices
    price_source = "none"
    prices: list[PricePoint] = []
    price_estimate: Estimate | None = None
    if config.tariff.import_entity_id and (state := snapshot.states.get(config.tariff.import_entity_id)):
        tariff = config.tariff
        entry = next((e for e in snapshot.entities if e["entity_id"] == tariff.import_entity_id), None)
        try:
            prices = await timed("prices", fetch_prices(
                client, state, entry, start, HORIZON_HOURS, tz, tariff.exchange_surcharge_ct, tariff.exchange_vat_pct
            ))
        except HAError as err:
            warnings.append(t("Strompreise nicht abrufbar ({error}) – geplant wird nur auf Eigenverbrauch.", error=err))
        adapter = detect_price_adapter(state.get("attributes", {}), (entry or {}).get("platform"))
        horizon_end = start + timedelta(hours=HORIZON_HOURS)
        if adapter in NO_SCHEDULE_ADAPTERS or (prices and max(p.end for p in prices) < horizon_end):
            # Beyond the published prices, or for a source without a schedule: the usual ones of each
            # hour (the sensor's history)
            try:
                history = await timed("price_history", cached(
                    ("hourly", tariff.import_entity_id), HABITS_TTL,
                    lambda: fetch_hourly_means(client, tariff.import_entity_id or "", start, PRICE_HISTORY_DAYS),
                ))
                CONDITIONS.ok("price_history")
            except HAError as err:
                CONDITIONS.failed("price_history", "History of the price %s unavailable, estimating from the known days: %s", tariff.import_entity_id, err)
                history = []
            factor = price_factor(state.get("attributes", {}).get("unit_of_measurement")) or 1.0
            history = [(moment, price * factor) for moment, price in history]
            if is_exchange(state, entry):
                history = [(p.start, p.price) for p in with_surcharges(
                    [PricePoint(start=m, end=m + SLOT, price=v) for m, v in history],
                    tariff.exchange_surcharge_ct, tariff.exchange_vat_pct,
                )]
            if adapter in NO_SCHEDULE_ADAPTERS:
                current = prices[0].price if prices else None
                prices = from_history(current, history, start, horizon_end, tz)
            else:
                price_estimate = estimate(prices, history, horizon_end, tz, price_weather_of(config))
                prices = price_estimate.points
        if adapter == "octopus_unavailable":
            warnings.append(
                t("Octopus liefert gerade keine Preise je Viertelstunde für den dynamischen Tarif – geplant wird mit dem üblichen Verlauf der letzten Wochen.")
                if prices
                else t("Octopus liefert gerade keine Preise je Viertelstunde für den dynamischen Tarif – geplant wird nur auf Eigenverbrauch.")
            )
        if is_exchange(state, entry) and tariff.exchange_surcharge_ct is None:
            warnings.append(
                t(
                    "Der Strompreis ist ein reiner Börsenpreis – Netzentgelt, Umlagen und Steuern fehlen. Aufschlag und Mehrwertsteuer unter Einstellungen → Tarif & Prognose eintragen."
                )
            )
        price_source = "entity"
    elif config.tariff.fixed_price_ct is not None:
        prices = [PricePoint(start=start, end=start + timedelta(hours=HORIZON_HOURS), price=config.tariff.fixed_price_ct / 100)]
        price_source = "fixed"
    else:
        warnings.append(t("Kein Bezugspreis – geplant wird nur auf Eigenverbrauch."))
    # Time-variable grid fees: the high or low tariff's difference to the standard one, at its times
    prices = with_grid_fees(prices, config.tariff.grid_fees, tz)

    lap("prices")
    # PV forecast of all used planes
    series = []
    used_planes = []
    for plane in config.forecast_planes:
        if plane.device_id is None:
            continue
        # One failing forecast integration must not stop the plan; the others still count
        try:
            points = await timed("pv_forecast", plane_forecast(client, plane, start))
        except HACommandError as err:
            warnings.append(
                t("PV-Prognose „{plane}“ nicht abrufbar ({error}) – geplant wird ohne diese Fläche.", plane=plane.display_name, error=err)
            )
            continue
        if points is None:
            continue
        series.append(points)
        used_planes.append(plane)
    if not series:
        warnings.append(t("Keine PV-Prognose – geplant wird ohne PV-Ertrag."))
    # Published prices; estimated ones only reach as far as every PV forecast
    published_end = max((p.end for p in prices if not p.estimated), default=start + timedelta(hours=HORIZON_HOURS))
    pv_ends = [max((p.end for p in points), default=start) for points in series]
    if pv_ends:
        prices = [p for p in prices if not p.estimated or p.end <= min(pv_ends)]
    warnings.extend(short_forecasts(used_planes, pv_ends, published_end, tz))
    pv = sum_forecasts(series) if series else []
    lap("pv_forecast")

    # Load forecast from the history of the house load: measured, else from the balance of PV, grid and battery
    load_terms = site_values(config, profiles, snapshot)["load"].terms
    history = []
    try:
        parts = [
            (await timed("load_history", cached(("moving", term.entity_id), HOURLY_TTL, lambda e=term.entity_id: fetch_hourly_means(client, e, start, moving=True))), term.factor)
            for term in load_terms
        ]
        history = combined(parts)
    except HACommandError as err:
        warnings.append(t("Verlauf des Hausverbrauchs nicht abrufbar ({error}) – Lastprognose mit Standardwerten.", error=err))
    # Loadpoints (wallbox, heater) are part of the measured household load
    loadpoint_histories = []
    for device in config.devices:
        capabilities = profiles[device.profile]["capabilities"]
        if "loadpoint" not in capabilities and "load" not in capabilities:
            continue
        lp_roles = preview(
            profiles[device.profile],
            snapshot,
            device.ha_device_id,
            {k: o.model_dump() for k, o in device.role_overrides.items()},
        )
        if entity := next(
            (r.entity_id for r in lp_roles if r.role in ("charge_power", "power") and r.entity_id), None
        ):
            try:
                loadpoint_histories.append(
                    await timed("load_history", cached(("hourly", entity), HOURLY_TTL, lambda: fetch_hourly_means(client, entity, start)))
                )
            except HACommandError as err:
                warnings.append(t("Verlauf von {name} nicht abrufbar ({error}) – bleibt im Hausverbrauch.", name=device.name, error=err))
    if consumer_hours:
        loadpoint_histories.append(unmeasured_consumers(consumer_hours, loadpoint_histories))
    history, separated = subtract_loads(history, loadpoint_histories)
    load = build_load_forecast(
        history,
        start,
        HORIZON_HOURS,
        tz,
        large_load_w=config.optimizer.large_load_threshold_w,
        daily_kwh=config.optimizer.daily_consumption_kwh,
        context=day_context,
    )
    load.separated_hours = separated
    if load.history_hours < 7 * 24 and not config.optimizer.daily_consumption_kwh:
        warnings.append(
            t(
                "Erst {hours} h Verbrauchshistorie – gib deinen durchschnittlichen Tagesverbrauch in den Einstellungen an, damit die Lastprognose stimmt.",
                hours=load.history_hours,
            )
        )
    if notice := large_load_notice(load, config.optimizer.large_load_threshold_w):
        warnings.append(notice)

    lap("load_forecast")
    settings = optimizer_settings(config, battery, battery_device.id)
    feed_in = feed_in_of(config, battery_device)
    signal = config.optimizer.grid_friendly and config.optimizer.grid_signal
    wanted = signal or (feed_in is not None and feed_in.model != "eeg_fixed")
    exchange = await timed("exchange_prices", exchange_prices(client, snapshot, config, start, tz)) if wanted else None
    if feed_in is not None and feed_in.model == "direct" and exchange is None:
        warnings.append(
            t("Direktvermarktung ohne Börsenpreis – geplant wird mit der eingetragenen Vergütung als festem Wert. Börsenpreis unter Einstellungen → Tarif & Prognose wählen.")
        )
    if signal and exchange is None:
        warnings.append(
            t("Netzdienlich nach Börsenpreis ohne Börsenpreis – Quelle unter Einstellungen → Tarif & Prognose wählen.")
        )
    market = exchange.points if exchange is not None else None
    inputs = slot_feed_in(build_inputs(start, prices, pv, load, feed_in_price(config, battery_device)), feed_in, market)
    if signal and market is not None:
        inputs = with_grid_signal(inputs, market, config.optimizer.grid_signal_pct / 100)
    if len(inputs) < MIN_HORIZON_HOURS * 4:
        warnings.append(t("Preise reichen nur wenige Stunden in die Zukunft."))
    raw_pv = [slot.pv_w for slot in inputs]
    # Forecast per plane and slot, to learn and correct each plane on its own
    plane_points = {plane.key: Timeline(resample(points, SLOT)) for plane, points in zip(used_planes, series, strict=False)}
    plane_slots = {key: [points.value(slot.start, "power") or 0.0 for slot in inputs] for key, points in plane_points.items()}
    # The pessimistic case per plane: how uncertain Solcast is itself
    plane_slots10 = {key: [points.value(slot.start, "power10") for slot in inputs] for key, points in plane_points.items()}
    plane_slots90 = {key: [points.value(slot.start, "power90") for slot in inputs] for key, points in plane_points.items()}
    plane_expected = {key: list(powers) for key, powers in plane_slots.items()}
    lap("pv_planes")
    unused_pv = await timed("unused_planes", unused_plane_forecasts(client, config, inputs, start))
    pv_15 = Timeline(resample(pv, SLOT))
    # Range of the forecast (p10 to p90) for the chart, corrected like the forecast but without
    # leaning towards p10 for uncertainty
    band = [(pv_15.value(slot.start, "power10"), pv_15.value(slot.start, "power90")) for slot in inputs]
    lap("pv_planes")
    weather = await timed("weather", weather_forecast(
        client, weather_entity(config, snapshot), [slot.start for slot in inputs],
        ("cloud_coverage", "temperature", "condition", "precipitation"),
    ))
    clouds = weather["cloud_coverage"]
    if load_model is not None and load_model.useful:
        # Learned from this household with the outside temperature; slots without a
        # temperature keep the statistical forecast
        inputs = [
            replace(slot, load_w=load_model.predict(slot.start.astimezone(tz), temperature, day_context))
            if temperature is not None
            else slot
            for slot, temperature in zip(inputs, weather["temperature"], strict=True)
        ]
    away_w = away_power(history, day_context, tz) if any(end > start for _, end in day_context.absences) else None
    if away_w is not None:
        inputs = [
            replace(slot, load_w=min(slot.load_w, away_w)) if day_context.is_away(slot.start) else slot for slot in inputs
        ]
    own = {key: c for key, c in (plane_corrections or {}).items() if c.slots and key in plane_slots}
    site = pv_correction if pv_correction is not None and pv_correction.slots else None
    if not config.optimizer.pv_learning:
        own, site = {}, None
    sun = {key: c for key, c in (sun_corrections or {}).items() if key in plane_slots} if config.optimizer.pv_sun else {}
    if site or own or sun:
        location = await timed("weather", client.command("get_config")) if sun else {}
        # A plane on a property of its own place sees the sun from there
        places = plane_places(config.display.sites, (location["latitude"], location["longitude"])) if sun else None
        corrected = []
        for index, (slot, cloud) in enumerate(zip(inputs, clouds, strict=True)):
            hour, kind = slot.start.astimezone(tz).hour, cloud_class(cloud)
            site_factor = site.factor(hour, kind) if site else 1.0
            # Each plane with its own factor (e.g. shading of one roof), the rest with the site's;
            # by sun position with the sun in the middle of the slot
            factors, range_factors = {}, {}
            for key, powers in plane_slots.items():
                if key in sun:
                    position = (slot.start + SLOT / 2, powers[index], *places.of(key))
                    factors[key] = sun[key].factor_at(*position, plane_slots10[key][index])
                    range_factors[key] = sun[key].factor_at(*position)
                else:
                    factors[key] = range_factors[key] = own[key].factor(hour, kind) if key in own else site_factor
                plane_expected[key][index] = factors[key] * powers[index]
            total = sum(powers[index] for powers in plane_slots.values())
            weighted = sum(factors[key] * powers[index] for key, powers in plane_slots.items())
            factor = weighted / total if total > 0 else site_factor
            range_factor = (
                sum(range_factors[key] * powers[index] for key, powers in plane_slots.items()) / total if total > 0 else site_factor
            )
            low, high = band[index]
            band[index] = (low * range_factor if low is not None else None, high * range_factor if high is not None else None)
            low = slot.pv_low_w * factor if slot.pv_low_w is not None else None
            corrected.append(replace(slot, pv_w=slot.pv_w * factor, pv_low_w=low))
        inputs = corrected
    lap("pv_correction")
    snow = follow(
        [*snow_past, *[h for h in forecast_hours([slot.start for slot in inputs], weather) if h.start not in {p.start for p in snow_past}]],
        plane_slots,
    )
    inputs, band = with_snow(inputs, band, plane_expected, snow)
    # The last hours under snow say nothing about the rest of the day: snow is planned with already
    recent_snow = any(snow.at(start - k * SNOW_HOUR) for k in range(SNOW_RECENT_HOURS + 1))
    lap("snow")
    measured = [0.0] * len(inputs)
    if pv_recent is not None and not recent_snow:
        inputs, measured = day_nowcast(inputs, raw_pv, pv_recent, tz)
    if live_pv_w is not None and inputs:
        cloud_now = clouds[0] if clouds else None
        inputs = nowcast(inputs, live_pv_w, cloud_now)
        measured = [max(a, b) for a, b in zip(measured, nowcast_weights(len(inputs), cloud_now), strict=True)]
    if live_load_w is not None and inputs:
        # Nobody at home: the model expects the usual day, the plan does not
        at_home = load_model if load_model is not None and load_model.useful and not day_context.is_away(start) else None
        running_w = min(running.now_w, live_load_w) if running is not None else 0.0
        inputs = load_nowcast(inputs, live_load_w - running_w, at_home, recent_load_w)
        if running is not None:
            inputs = with_running(inputs, running_w, running.ahead_w)
    if (risk := PV_RISK[config.optimizer.pv_risk]) > 0:
        # Plan part of the way towards the pessimistic forecast: a shortfall costs grid
        # power at the full price, a surplus only the feed-in tariff
        inputs = [
            replace(slot, pv_w=slot.pv_w - share * max(slot.pv_w - slot.pv_low_w, 0.0))
            if slot.pv_low_w is not None
            else slot
            for slot, share in zip(inputs, risk_shares(risk, clouds, measured), strict=True)
        ]
    lap("nowcast")
    departures = await timed("consumers", vehicle_departures(client, config, profiles, snapshot, tz))
    usages = await timed("consumers", consumer_usages(client, config, profiles, snapshot))
    hot_water = await timed("consumers", hot_water_usages(client, config, profiles, snapshot, start, tz))
    vehicle_usages = await timed("consumers", learned_vehicle_usages(client, config, start, tz, vehicle_hours))
    presences = await timed("consumers", vehicle_presences(client, config, tz))
    trips = await timed(
        "consumers",
        vehicle_trips(client, config, snapshot.states, start, tz, lambda entity, fetch: cached(("trips", entity), TRIPS_TTL, fetch)),
    )
    loads, flex_infos, flex_warnings, battery_gate = flex_loads(
        config,
        profiles,
        snapshot,
        [i.start for i in inputs],
        tz,
        battery_capacity_wh=battery.capacity_wh + sum(spec.capacity_wh for _, spec in others),
        departures=departures,
        usages=usages,
        hot_water=hot_water,
        vehicle_usages=vehicle_usages,
        presences=presences,
        chargers=chargers.planning(config, snapshot.states) if chargers else None,
        trips=trips,
        days_off=day_context.days_off,
        consumed=consumed,
        promised=promised,
        due=due,
    )
    settings = replace(settings, battery_gate_after=battery_gate)
    lap("consumers")
    warnings += flex_warnings
    runs, run_warnings = plan_runs(config, flex_infos, inputs, legionella, datetime.now(UTC), tz)
    inputs, loads = with_runs(inputs, loads, runs)
    warnings += run_warnings
    care = await timed("battery_care", battery_care(client, config, profile, battery_device, snapshot, battery, inputs, tz, pv))
    settings = replace(
        settings,
        soc_limit_wh=care.limit_wh,
        grid_soc_limit_share=care.grid_limit_wh / battery.capacity_wh if care.grid_limit_wh is not None else None,
        full_charge_slot=care.full_charge_slot,
        grid_charge_blocked=care.grid_blocked,
    )
    if care.from_grid:
        # Explicitly wanted by the user: grid charging for the overdue full charge
        settings = replace(settings, allow_grid_charge=True, full_charge_penalty=OVERDUE_FULL_CHARGE_PENALTY)
    warnings += care.notes
    batteries = [restrict_to_device(battery, battery_actions(profile), settings, warnings, battery_device.name)]
    for device, spec in others:
        spec = further_battery(config, spec, care.limit_wh / battery.capacity_wh if care.limit_wh is not None else None)
        batteries.append(restrict_to_device(spec, battery_actions(profiles[device.profile]), settings, warnings, device.name))
    now = datetime.now(UTC)
    batteries = [with_override(spec, config.battery_mode(spec.key, now)) for spec in batteries]
    shares = curtailable_shares(config, profiles, used_planes, plane_slots, len(inputs))
    inputs = [replace(slot, curtailable_w=slot.pv_w * share) for slot, share in zip(inputs, shares, strict=True)]
    # A car only expected back may come later or not at all: charged where cheaper than the median price
    worth = median(slot.price for slot in inputs) if inputs else MUST_HAVE_COST
    loads = [replace(load, unmet_cost=worth) if load.expected else load for load in loads]
    buffers = []
    if not config.optimizer.pv_learning:
        pv_spread = None
    strategy = config.effective_strategy(now)
    premium = STORAGE_PREMIUM if strategy == "storage" else 0.0
    if premium:
        inputs = [
            replace(slot, import_penalty=0.0 if cheap else premium)
            for slot, cheap in zip(inputs, cheap_slots([slot.price for slot in inputs]), strict=True)
        ]
    if settings.allow_grid_charge and strategy in BUFFER_Z:
        first = batteries[0]
        buffers = storage_buffers(
            inputs,
            BUFFER_Z[strategy],
            load.daily_spread if load.daily_spread is not None else DEFAULT_LOAD_SPREAD,
            (first.efficiency_charge_grid or first.efficiency_charge) * first.efficiency_discharge,
            BUFFER_PENALTY_SHARE,
            MAX_BUFFER_SHARE * sum(b.capacity_wh - max(b.min_soc_wh, settings.reserve_wh if b.reserve_wh is None else b.reserve_wh) for b in batteries),
            premium,
            pv_spread.quantile(P10_SHARE) if pv_spread is not None else None,
        )
        settings = replace(settings, buffer=tuple((b.slot, b.wh, b.penalty) for b in buffers))
    risk = PV_RISK[config.optimizer.pv_risk]
    share = headroom_share(strategy, risk)
    limit_share = care.limit_wh / battery.capacity_wh if care.limit_wh is not None else 1.0
    lead = batteries[0]
    headrooms = pv_headrooms(
        inputs, band, share, sum(b.capacity_wh * (limit_share if b.limits_charge else 1.0) for b in batteries),
        settings.export_penalty_ct_per_kwh / 100,
        pv_spread,
        hold_cost(
            inputs,
            (lead.efficiency_charge_grid or lead.efficiency_charge) * lead.efficiency_discharge,
            premium,
            (lead.wear_ct_per_kwh if lead.wear_ct_per_kwh is not None else settings.wear_ct_per_kwh) / 100,
        ),
        measured,
    ) if share > 0 or pv_spread is not None else []
    settings = replace(settings, headroom=tuple((h.slot, h.max_wh, h.penalty) for h in headrooms))
    if inputs and inputs[0].start <= (moment := datetime.now(UTC)) < inputs[0].start + SLOT:
        # Of the running slot only the rest is ahead; at least a minute so it still steers
        settings = replace(settings, first_slot_share=max((inputs[0].start + SLOT - moment) / SLOT, 1 / 15))
    options = config.optimizer
    if options.backup_reserve and options.backup_reserve_flexible and settings.reserve_wh > 0:
        floor = max(batteries[0].min_soc_wh, batteries[0].capacity_wh * options.backup_reserve_min_pct / 100)
        settings = replace(
            settings,
            reserve_dip_wh=tuple(reserve_dips(inputs, batteries[0], settings.reserve_wh, floor, tz)),
        )
    lap("buffers")
    # The room heating with the house as the mode wants it (14); the solver runs in a thread
    plan, heating = await timed(
        "solver", optimize_with_house(config, house, inputs, weather["temperature"], batteries, settings, loads)
    )
    show_runs(plan.slots, runs)
    device_actions(plan, profile, battery_device.id)
    for device, _ in others:
        device_actions(plan, profiles[device.profile], device.id)
    for slot in plan.slots:
        for key, share in slot.batteries.items():
            if config.battery_mode(key, now) == "self":
                # Runs on its own: Sunflow only hands it back
                share.action, share.action_power_w = "auto", None
        if (first := slot.batteries.get(battery_device.id)) is not None:
            slot.action, slot.action_power_w = first.action, first.action_power_w
    result = PlanResult(
        raw_pv=raw_pv,
        pv_band=band,
        buffers=buffers,
        headrooms=headrooms,
        pv_spread=pv_spread,
        snow=snow.status(datetime.now(UTC), {plane.key: plane.display_name for plane in used_planes}),
        exchange_attribution=exchange.attribution if exchange is not None else None,
        # A fixed tariff has only the exchange price to estimate
        price_estimate=price_estimate or (exchange.estimate if exchange is not None else None),
        day_context=context_summary(day_context, inputs, away_w, tz),
        exchange=exchange.points if exchange is not None else [],
        plane_forecasts_now={key: powers[0] for key, powers in plane_slots.items() if powers},
        plane_pv={
            key: {"raw": powers, "low": plane_slots10[key], "high": plane_slots90[key], "expected": plane_expected[key]}
            for key, powers in plane_slots.items()
        },
        plane_corrections=own if config.optimizer.pv_learning else {},
        unused_pv=unused_pv,
        clouds=clouds,
        temperatures=weather["temperature"],
        load_model=load_model if load_model is not None and load_model.useful else None,
        usages=usages,
        vehicle_usages=vehicle_usages,
        plug_in_hints=plug_in_hints(flex_infos, plan.slots, start),
        pv_correction=pv_correction if config.optimizer.pv_learning else None,
        care=care,
        plan=plan,
        battery_device=battery_device.id,
        load=load,
        price_source=price_source,
        pv_planes=len(series),
        flex=flex_infos,
        warnings=warnings,
        # All batteries as one: plan slots hold their summed SoC
        battery=replace(
            battery,
            capacity_wh=sum(b.capacity_wh for b in batteries),
            soc_wh=sum(b.soc_wh for b in batteries),
            min_soc_wh=sum(b.min_soc_wh for b in batteries),
            max_charge_w=sum(b.max_charge_w for b in batteries),
            max_discharge_w=sum(b.max_discharge_w for b in batteries),
        ),
        batteries=[(battery_device.id, battery_device.name, spec) for spec in batteries[:1]]
        + [(device.id, device.name, spec) for (device, _), spec in zip(others, batteries[1:], strict=True)],
        reserve_wh=settings.reserve_wh,
        reserve_dip_wh=settings.reserve_dip_wh,
        house=heating,
    )
    lap("result")
    return result
