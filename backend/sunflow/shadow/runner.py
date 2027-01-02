"""Background loop: periodic planning and shadow recording."""

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
import json
import logging
from typing import Any
from zoneinfo import ZoneInfo

from sunflow import energy_charts, i18n, price_weather
from sunflow.analysis.capacity import capacity_history
from sunflow.analysis.efficiency import estimate_from_counters
from sunflow.analysis.energy import battery_counters
from sunflow.analysis.history import level_key
from sunflow.analysis.review import (
    REVIEW_DAYS,
    REVIEW_VERSION,
    combined,
    review_day,
    review_settings,
)
from sunflow.config.changes import changed_by
from sunflow.config.models import DeviceConfig, PresenceSettings, SunflowConfig
from sunflow.config.shading import load_shadings, plane_power
from sunflow.config.site import Places, plane_places
from sunflow.config.store import ConfigStore
from sunflow.control.charger import ChargerWatch
from sunflow.control.controller import MAX_PLAN_AGE, PlanController
from sunflow.control.pv_limit import AT_LIMIT_SHARE
from sunflow.devices.discovery import Snapshot, SnapshotCache, fetch_snapshot
from sunflow.devices.optimizers import power_by_string
from sunflow.devices.profiles import ProfileLibrary, controls_battery, planned_battery
from sunflow.devices.resolver import UNAVAILABLE_STATES, preview
from sunflow.devices.site import WHOLE_INDEX, device_parameters, site_status, string_powers
from sunflow.devices.site_values import site_values
from sunflow.ha import HAClient, HAError
from sunflow.heat_pump.house import TEST_HOURS as HOUSE_TEST_HOURS, Learning, learn as learn_house_model
from sunflow.heat_pump.presence import persons_home
from sunflow.log_state import Conditions
from sunflow.planning import battery_measured, battery_overhead, battery_standby
from sunflow.planning.appliances import Appliances, Running, hourly_powers, measured_appliances
from sunflow.planning.day_context import NOTHING, DayContext, fetch_context, nobody_home
from sunflow.planning.explain import plan_charge_reasons
from sunflow.planning.house_plan import HouseInput, heat_pump_device, house_input
from sunflow.planning.legionella import LegionellaWatch
from sunflow.planning.load_forecast import HISTORY_DAYS
from sunflow.planning.load_model import MIN_DAYS as LOAD_MODEL_DAYS, RECENT_SLOTS, LoadModel, fit as fit_load_model, recent_deviation
from sunflow.planning.plan import (
    SLOT,
    SLOT_HOURS,
    STORAGE_PREMIUM,
    PlanResult,
    cached,
    compute_plan,
    feed_in_price,
    optimizer_settings,
    weather_entity,
)
from sunflow.planning.pv_episodes import SoilingHistory
from sunflow.planning.pv_learning import PvCorrection, cloud_class, learn, learn_planes
from sunflow.planning.pv_season import (
    PlaneSeason,
    compare,
    day_levels,
    season_profile,
    snow_ahead,
)
from sunflow.planning.pv_spread import PvSpread, learn_spread
from sunflow.planning.pv_steps import Expected, PlaneState, daily_energy, plane_states
from sunflow.planning.pv_sun import (
    PlaneSun,
    SunCorrection,
    learn_planes as learn_sun_planes,
    learned_expectation,
    refresh_levels,
)
from sunflow.planning.snow import (
    Hour as SnowHour,
    frost_days,
    recorded_conditions,
    recorded_hours,
)
from sunflow.planning.timing import PlanTiming, measure, phase
from sunflow.planning.vehicle_soc import estimator
from sunflow.planning.vehicles import recognize, soc_of, unplugged_choices
from sunflow.shadow.counters import EnergyCounters

from .store import (
    DAYAHEAD_HOUR,
    PLAN_AHEAD,
    Sample,
    ShadowStore,
    uncut,
    SlotRecorder,
    actual_action,
    consumed_wh,
    slot_start,
)

_LOGGER = logging.getLogger(__name__)
# Sources the runner makes do without: logged when they fail and when they work again
CONDITIONS = Conditions(_LOGGER)
# Without the battery's values the consumers follow the last plan this long
LAST_PLAN_FOLLOWED = timedelta(hours=6)

SAMPLE_SECONDS = 60


async def local_timezone(client: HAClient) -> ZoneInfo:
    """Return Home Assistant's configured time zone."""
    config = await client.command("get_config")
    return ZoneInfo(config["time_zone"])


# PV correction: learned from this many days of shadow data, refreshed this often
LEARNING_WINDOW = timedelta(days=120)
# Live values older than this are not used for control
SAMPLE_MAX_AGE = timedelta(minutes=3)
CORRECTION_REFRESH = timedelta(hours=1)
# Calendars are read until after the longest plan
CONTEXT_AHEAD = timedelta(days=6)
# Hourly values a measured consumer needs to be learned apart from the base load
MIN_APPLIANCE_HOURS = LOAD_MODEL_DAYS * 24
# The correction by sun position learns from up to two years of history: once a day
SUN_REFRESH = timedelta(hours=24)
# After a failed run (e.g. Home Assistant away at the start)
SUN_RETRY = timedelta(minutes=15)
# The state of the modules (leaves blown away by the wind) from the last days: more often
SUN_LEVEL_REFRESH = timedelta(hours=3)
# Past days are computed again hourly, a few per run (each one an optimization)
REVIEW_REFRESH = timedelta(hours=1)
REVIEWS_PER_RUN = 10
REVIEW_GIVE_UP = timedelta(days=3)
# The house model is learned anew every hour (design/heat_pump.md, 13)
HOUSE_REFRESH = timedelta(hours=1)
# Rows of the house model: since the hold curve began learning, at most a year; without a beginning four weeks
HOUSE_DAYS = 365
HOUSE_DEFAULT_DAYS = 28
# A failed replan runs every query again; not every minute while Home Assistant has a
# problem. The pause doubles with each failure up to the maximum
REPLAN_RETRY = timedelta(minutes=5)
REPLAN_RETRY_MAX = timedelta(minutes=30)
# Snow on the modules: followed over this many past hours; the weather's recorded states refreshed this often
SNOW_PAST = timedelta(hours=36)
SNOW_CONDITIONS_TTL = timedelta(minutes=15)
# Recorded days looked at for frost (the planes' state uses the last three)
FROST_DAYS_BACK = timedelta(days=4)
# A plan taking longer is logged with its slowest part (once when it starts, once when it ends)
SLOW_PLAN_S = 10.0
# Kept for the analysis: about two days of quarter-hour plans and the requested ones in between
PLAN_TIMINGS = 200
# Live values deviating this much from the running slot replan before the next slot
EARLY_REPLAN_PV_W = 800.0
EARLY_REPLAN_PV_SHARE = 0.3
EARLY_REPLAN_LOAD_W = 1500.0
EARLY_REPLAN_SOC_SHARE = 0.05
# Not more often than this; the deviation has to last a few minutes (clouds pass)
EARLY_REPLAN_PAUSE = timedelta(minutes=3)
EARLY_REPLAN_SAMPLES = 3
RECENT_SAMPLES = 5
# Fewer samples (just after a start) say nothing about what the battery does
RECENT_ACTION_MIN_SAMPLES = 3
NOWCAST_MIN_SAMPLES = 2
# PV is averaged over more minutes than the rest: a single gap in the clouds should not move the
# next hours; and only from a few minutes on, a start right in such a gap would count it fully
PV_RECENT_SAMPLES = 10
PV_NOWCAST_MIN_SAMPLES = 5
# How the day went so far: measured against raw forecast PV over this time
PV_RECENT = timedelta(hours=3)
# What a consumer already took of its daily need: a day, an hour longer when the clock changes, and a slot
CONSUMED_BACK = timedelta(hours=25, minutes=15)


PLUG_ROLES = ("connected", "transaction")


def plug_states(
    config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot
) -> dict[str, tuple[str | None, str | None]]:
    """Per wallbox: the raw state of its connection and of its transaction (scanned card)."""
    result = {}
    for device in config.devices:
        profile = profiles.get(device.profile, {})
        if not any(role in profile.get("roles", {}) for role in PLUG_ROLES):
            continue
        overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
        roles = {r.role: r.raw_state for r in preview(profile, snapshot, device.ha_device_id, overrides)}
        result[device.id] = (roles.get("connected"), roles.get("transaction"))
    return result


def plugs_differ(previous: dict[str, tuple[str | None, str | None]], current: dict[str, tuple[str | None, str | None]]) -> bool:
    """A wallbox known before shows another connection or card; unavailable states are no change."""
    for device_id, states in current.items():
        before = previous.get(device_id)
        if before is None:
            continue
        for old, new in zip(before, states, strict=True):
            if old != new and old not in UNAVAILABLE_STATES and new not in UNAVAILABLE_STATES:
                return True
    return False


def _runs(task: asyncio.Task[Any] | None) -> bool:
    return task is not None and not task.done()


async def current_plan(
    client: HAClient,
    store: ConfigStore,
    library: ProfileLibrary,
    snapshots: SnapshotCache | None = None,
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
    """Plan from the current slot on with live data."""
    # Fresh states for the plan, registries from the shared cache
    with phase("states"):
        snapshot = await snapshots.get() if snapshots else await fetch_snapshot(client)
    return await compute_plan(
        client,
        store.load(),
        library.profiles,
        snapshot,
        slot_start(datetime.now(UTC)),
        await local_timezone(client),
        pv_correction,
        load_model,
        plane_corrections,
        live_pv_w,
        live_load_w,
        consumer_hours,
        vehicle_hours,
        chargers,
        sun_corrections,
        pv_recent,
        house,
        pv_spread,
        snow_past,
        day_context,
        consumed,
        promised,
        due,
        recent_load_w,
        legionella,
        running,
    )


def expected_pv_w(
    row: dict[str, Any],
    tz: tzinfo,
    site: PvCorrection | None,
    own: dict[str, PvCorrection],
    sun: dict[str, SunCorrection],
    location: Places | None,
) -> float:
    """What the plan expects for a recorded slot's raw forecast: each plane with the correction the plan uses.

    location: where the sun stands for each plane (its property's place, else home).
    """
    start = datetime.fromisoformat(row["start"])
    hour, kind = start.astimezone(tz).hour, cloud_class(row.get("weather_cloud"))
    site_factor = site.factor(hour, kind) if site is not None and site.slots else 1.0
    planes = row.get("plane_forecasts") or {}
    if not planes:
        return row["forecast_pv_w"] * site_factor
    total = 0.0
    for key, power in planes.items():
        if key in sun and location is not None:
            factor = sun[key].factor_at(start + SLOT / 2, power, *location.of(key))
        elif key in own and own[key].slots:
            factor = own[key].factor(hour, kind)
        else:
            factor = site_factor
        total += power * factor
    return total


async def take_sample(
    client: HAClient,
    store: ConfigStore,
    library: ProfileLibrary,
    snapshots: SnapshotCache | None = None,
    commanded: dict[str, float] | None = None,
) -> Sample | None:
    """Read SoC, battery, grid and load of the battery inverter and the site PV; without a battery the rest (the
    recording of PV, grid, load and consumers does not depend on one). commanded: see consumer_powers."""
    config = store.load()
    profiles = library.profiles
    device = planned_battery(config.devices, profiles)
    snapshot = await snapshots.get() if snapshots else await fetch_snapshot(client)

    def values(source: DeviceConfig | None) -> dict[str, float | None]:
        if source is None:
            return {}
        return {
            r.role: r.value
            for r in preview(
                profiles[source.profile],
                snapshot,
                source.ha_device_id,
                {k: o.model_dump() for k, o in source.role_overrides.items()},
            )
            # A role without an entity is not measured, unlike one whose entity has no value right now
            if r.entity_id is not None or r.value is not None
        }

    missing: set[str] = set()
    consumers = consumer_powers(config, profiles, values, missing, commanded)
    # Also without a battery: the cars' SoC between their reports
    charging, plugged = vehicle_charging(config, profiles, snapshot, consumers)
    estimator.observe(config.vehicles, snapshot.states, charging, datetime.now(UTC), plugged)

    socs: dict[str, float] = {}
    powers: dict[str, float] = {}
    for battery in [d for d in config.devices if controls_battery(profiles[d.profile])]:
        roles = values(battery)
        params = {
            p["name"]: p["effective"]
            for p in device_parameters(profiles[battery.profile], battery, snapshot, config.battery_modules.get(battery.id))
        }
        if (capacity := params.get("capacity_wh")) and (soc := roles.get("battery_soc")) is not None:
            socs[battery.id] = capacity * soc / 100
        if (power := roles.get("battery_power")) is not None:
            powers[battery.id] = power
    site = site_status(config.devices, profiles, snapshot, measured_by=config.measured_by)
    # Measured, else from the balance, as in Live and the history
    measured = site_values(config, profiles, snapshot, site)
    return Sample(
        # All batteries as one, like the plan; unknown while the first one's SoC is
        soc_wh=sum(socs.values()) if device is not None and device.id in socs else None,
        battery_w=sum(powers.values()) if device is not None and device.id in powers else None,
        grid_w=measured["grid"].value,
        pv_w=site.pv_total,
        load_w=measured["load"].value,
        load_calculated=measured["load"].origin == "calculated",
        loadpoint_w=sum(consumers.values()) if consumers else None,
        consumers=consumers,
        levels=consumer_levels(config, profiles, snapshot),
        strings=string_powers(config, profiles, snapshot, missing),
        missing=missing,
        persons=persons_home(snapshot.states, PresenceSettings(persons=config.day_context.persons)) if config.day_context.persons else None,
        battery_socs=socs,
        battery_powers=powers,
        at=datetime.now(UTC),
    )


def vehicle_charging(
    config: SunflowConfig, profiles: dict[str, Any], snapshot: Any, consumers: dict[str, float]
) -> tuple[dict[str, float], set[str]]:
    """What each car is charged with now (W by vehicle id) and which are plugged in, from the wallbox that recognized them."""
    charging: dict[str, float] = {}
    plugged: set[str] = set()
    for device in config.devices:
        if not config.vehicles_at(device.id):
            continue
        roles = {
            r.role: r
            for r in preview(
                profiles[device.profile], snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()}
            )
        }
        if (vehicle := recognize(config, device, roles, snapshot.states).vehicle) is not None:
            if power := consumers.get(device.id):
                charging[vehicle.id] = charging.get(vehicle.id, 0.0) + power
            if power or ("connected" in roles and roles["connected"].raw_state == "on"):
                plugged.add(vehicle.id)
    return charging, plugged


def consumer_levels(config: SunflowConfig, profiles: dict[str, Any], snapshot: Any) -> dict[str, float]:
    """Levels by key: every car's SoC (also away), tank temperatures and the SoC of wallboxes without cars."""
    levels = {level_key(v.id): soc for v in config.vehicles if (soc := soc_of(v, snapshot.states)) is not None}
    for device in config.devices:
        profile = profiles[device.profile]
        if ("loadpoint" not in profile["capabilities"] and "load" not in profile["capabilities"]) or config.vehicles_at(device.id):
            continue
        roles = {
            r.role: r
            for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
        }
        level = next(
            (roles[r].value for r in ("vehicle_soc", "temperature") if r in roles and isinstance(roles[r].value, int | float)), None
        )
        if level is not None:
            levels[device.id] = level
    return levels


def consumer_powers(
    config: SunflowConfig, profiles: dict[str, Any], values: Any, missing: set[str] | None = None,
    commanded: dict[str, float] | None = None,
) -> dict[str, float]:
    """Power of every controllable consumer by device id; missing collects those without a value (0 W).

    commanded: what Sunflow switched them on with, which counts for a load without a power sensor.
    """
    powers = {}
    for device in config.devices:
        capabilities = profiles[device.profile]["capabilities"]
        if "loadpoint" in capabilities or "load" in capabilities:
            readings = values(device)
            power = readings.get("charge_power") if "loadpoint" in capabilities else readings.get("power")
            if "loadpoint" not in capabilities and "power" not in readings:
                # Not for a charger: the car may take less than it is given
                power = (commanded or {}).get(device.id)
            powers[device.id] = max(power or 0.0, 0.0)
            if missing is not None and power is None:
                missing.add(device.id)
    return powers


@dataclass(kw_only=True)
class RunnerStatus:
    """State of the background loop for the UI."""

    running: bool = False
    since: datetime | None = None
    last_plan: datetime | None = None
    last_error: str | None = None


class ShadowRunner:
    """Samples every minute, records slots and replans at each slot boundary."""

    def __init__(
        self,
        client: HAClient,
        store: ConfigStore,
        library: ProfileLibrary,
        shadow: ShadowStore,
        snapshots: SnapshotCache | None = None,
    ) -> None:
        """Initialize."""
        self._client = client
        self._store = store
        self._library = library
        self.shadow = shadow
        self.snapshots = snapshots
        # Set by the app; carries out the plan where the user switched control on
        self.controller: PlanController | None = None
        # Last control step, or when the directly connected devices were given back without one
        self._controlled_at = datetime.now(UTC)
        self.status = RunnerStatus()
        self.latest: PlanResult | None = None
        # Latest live reading, to show what the battery really does next to the plan
        self.last_sample: Sample | None = None
        self.last_sample_at: datetime | None = None
        self._correction: PvCorrection | None = None
        self.load_model: LoadModel | None = None
        self.day_context: DayContext = NOTHING
        self.plane_corrections: dict[str, PvCorrection] = {}
        self.pv_spread: PvSpread | None = None
        # Planes that changed suddenly against the others (leaves, cleaning), by key
        self.plane_states: dict[str, PlaneState] = {}
        # PV correction by sun position per plane, learned in the background
        self.sun_planes: list[PlaneSun] = []
        self.soiling = SoilingHistory()
        # Soiling to expect by season per plane, compared in shadow mode
        self.seasons: dict[str, PlaneSeason] = {}
        # Snow on all planes over the last days (shadow mode: shown, not planned with)
        # Planes covered with snow as last logged
        self._snow_logged: frozenset[str] = frozenset()
        # Snow the weather forecast expects in the next days
        self.snow_ahead: dict[str, Any] | None = None
        self._location: Places | None = None
        self.sun_learned_at: datetime | None = None
        # The house model (design/heat_pump.md, 14.1), learned hourly from the first heat pump's samples
        self.house: Learning | None = None
        # Per wallbox: plugged in and the running transaction (card), to replan when they change
        self._plugs: dict[str, tuple[str | None, str | None]] | None = None
        self._house_at: datetime | None = None
        self._standby_at: datetime | None = None
        self._capacity_at: datetime | None = None
        self._overhead_at: datetime | None = None
        self._house_task: asyncio.Task[None] | None = None
        # The heat pump whose house model waits for the observations of its hold curve (just started), else None
        self._house_waits_curve: str | None = None
        self._sun_level_at: datetime | None = None
        self.sun_error: str | None = None
        self._sun_task: asyncio.Task[None] | None = None
        self._review_at: datetime | None = None
        self._review_task: asyncio.Task[None] | None = None
        # Energy per PV string for Home Assistant (set by the app)
        self.counters: EnergyCounters | None = None
        # Records the heat pumps every minute (set by the app; HeatPumpRecorder)
        self.heat_pump: Any = None
        # Awnings of the property scene moved by sun, wind and rain (control/awning.py)
        self.awnings: Any = None
        # When hot water tanks were last heated through (set by the app)
        self.legionella: LegionellaWatch | None = None
        # Consumers that are only measured, and what starts them on request
        self.appliances = Appliances(
            client, lambda: measured_appliances(self._store.load().devices, self._library.profiles)
        )
        self.starter: Any = None
        self._home: tuple[float, float] | None = None
        self._correction_at = datetime.min.replace(tzinfo=UTC)
        self._recorder: SlotRecorder | None = None
        self._replan_task: asyncio.Task[None] | None = None
        # The control step after a requested replan or a switch of the control
        self._control_task: asyncio.Task[None] | None = None
        self._control_again = False
        self.plan_timings: deque[PlanTiming] = deque(maxlen=PLAN_TIMINGS)
        self._slow_plan = False
        # Slot of the last successful plan; a failed replan is retried on the next tick
        self._planned_slot: datetime | None = None
        # A change arrived while a replan was running: plan once more afterwards
        self._replan_again = False
        self._replan_retry_at = datetime.min.replace(tzinfo=UTC)
        # The last minutes, for the nowcast and to notice deviations from the plan
        self._recent: deque[Sample] = deque(maxlen=RECENT_SAMPLES)
        # The last plan with slots, when it was made and what was plugged in
        self._last_planned: tuple[PlanResult, datetime, dict[str, tuple[str | None, str | None]] | None] | None = None
        self._recent_pv: deque[float] = deque(maxlen=PV_RECENT_SAMPLES)
        self._replan_failures = 0
        # Plan warnings and status already in the log: logged when they come and go, not every plan
        self._logged_warnings: set[str] = set()
        self._logged_status: str | None = None

    async def run(self) -> None:
        """Run until cancelled."""
        # What this task saves is learned or ended by itself, not changed by the user
        changed_by.set("sunflow")
        self.status.running = True
        self.status.since = datetime.now(UTC)
        try:
            while True:
                try:
                    await self._tick()
                except Exception:
                    # Never end the loop: a frozen plan until the next restart is worse
                    _LOGGER.exception("Shadow tick failed unexpectedly")
                await asyncio.sleep(SAMPLE_SECONDS - datetime.now(UTC).second % SAMPLE_SECONDS)
        finally:
            self.status.running = False
            # Under way still, it would hold up giving the devices back
            if self._control_task is not None:
                self._control_task.cancel()

    async def _tick(self) -> None:
        now = datetime.now(UTC)
        if not self._client.connected:
            await self._without_ha(now)
            return
        start = slot_start(now)
        if self._recorder is None or self._recorder.start != start:
            try:
                await self._finish_slot()
            except Exception:
                # E.g. the database full or locked: this slot is lost, measuring and control go on
                _LOGGER.exception("Storing the finished slot failed")
            self._recorder = SlotRecorder(start=start)
        # Measuring goes on while planning fails, so the shadow data has no holes
        if self._planned_slot != start and now >= self._replan_retry_at:
            try:
                await self._replan(start)
                self.status.last_error = None
                self._replan_failures = 0
            except Exception as err:
                # Whatever fails in planning: the control step below still runs and falls back on a stale plan
                pause = min(REPLAN_RETRY * 2**self._replan_failures, REPLAN_RETRY_MAX)
                self._replan_failures += 1
                _LOGGER.warning(
                    "Replan failed, retrying in %s: %s", pause, err, exc_info=not isinstance(err, (HAError, KeyError, ValueError))
                )
                self.status.last_error = f"Plan: {err}"
                self._replan_retry_at = now + pause
        try:
            if (sample := await take_sample(self._client, self._store, self._library, self.snapshots, self._commanded())) is not None:
                self._separate_strings(sample)
                sample.pv_cut = self._pv_cut(sample)
                self._recorder.samples.append(sample)
                self._recent.append(sample)
                if sample.pv_cut:
                    self._recent_pv.clear()
                elif sample.pv_w is not None:
                    self._recent_pv.append(sample.pv_w)
                self.last_sample = sample
                self.last_sample_at = datetime.now(UTC)
                if self.legionella is not None and self.legionella.observe(self._store.load(), sample.levels, self.last_sample_at):
                    _LOGGER.info("Replanning early: heating the hot water through has ended")
                    self.request_replan()
                if self.counters is not None and sample.strings:
                    self.counters.add(
                        {
                            k: w for k, w in sample.strings.items()
                            # The whole input is the sum of the strings counted already
                            if k not in sample.missing and not k.endswith(f":{WHOLE_INDEX}")
                        },
                        self.last_sample_at,
                    )
        except Exception as err:
            _LOGGER.warning("Sample failed: %s", err, exc_info=not isinstance(err, (HAError, KeyError, ValueError)))
        if (why := self._deviation()) is not None and now >= self._replan_retry_at:
            _LOGGER.info("Replanning early: %s", why)
            try:
                await self._replan(start, "deviation")
            except Exception as err:
                _LOGGER.warning("Early replan failed: %s", err, exc_info=not isinstance(err, (HAError, KeyError, ValueError)))
        if energy_charts.CACHE.arrived:
            energy_charts.CACHE.arrived = False
            _LOGGER.info("Replanning early: exchange prices arrived")
            self.request_replan()
        if price_weather.CACHE.arrived:
            price_weather.CACHE.arrived = False
            self.request_replan()
        if self.snapshots is not None and self.heat_pump is not None:
            try:
                await self.heat_pump.tick(self._store.load(), await self.snapshots.get(), now)
                self.keep_curve_starts()
                # The house model waits for the hold curve's observations after a start (14.1)
                if self._house_waits_curve is not None:
                    self.learn_house()
            except Exception as err:
                _LOGGER.warning("Recording the heat pump failed: %s", err, exc_info=not isinstance(err, HAError))
        if self.snapshots is not None and self.awnings is not None:
            try:
                await self.awnings.tick(self._store.load(), (await self.snapshots.get()).states, await self._home_place(), now)
            except Exception as err:
                _LOGGER.warning("Awning control failed: %s", err, exc_info=not isinstance(err, HAError))
        if self.snapshots is not None:
            try:
                self.appliances.observe((await self.snapshots.get()).states)
                if self.starter is not None:
                    slots = self.latest.plan.slots if self.latest is not None else []
                    await self.starter.tick(self._store.load(), slots, now)
            except Exception as err:
                _LOGGER.warning("Starting appliances failed: %s", err, exc_info=not isinstance(err, HAError))
        if self.snapshots is not None:
            try:
                snapshot = await self.snapshots.get()
                self._end_vehicle_choices(snapshot)
                if self._plugs_changed(snapshot):
                    # Plugged in, unplugged or a card scanned: the car is planned now, not at the next quarter hour
                    _LOGGER.info("Replanning early: wallbox plugged, unplugged or card changed")
                    self.request_replan()
                await self._control(snapshot, now, self.fresh_sample(now))
            except Exception as err:
                _LOGGER.warning("Control step failed: %s", err, exc_info=not isinstance(err, HAError))

    def fresh_sample(self, now: datetime) -> Sample | None:
        """The latest live values; None once samples fail: old ones tell what was, not what is."""
        fresh = self.last_sample_at is not None and now - self.last_sample_at <= SAMPLE_MAX_AGE
        return self.last_sample if fresh else None

    def followed(self) -> PlanResult | None:
        """The plan the control follows: without the battery's values the consumers go on with the last one that had them."""
        if self.latest is None or self._last_planned is None or self.latest.plan.slots or self.latest.plan.status != "no battery data":
            return self.latest
        result, at, plugs = self._last_planned
        if datetime.now(UTC) - at > LAST_PLAN_FOLLOWED or plugs_differ(plugs or {}, self._plugs or {}):
            # A car that came or left since is not in it
            return self.latest
        slots = [replace(slot, action="auto", action_power_w=None, batteries={}) for slot in result.plan.slots]
        return replace(result, plan=replace(result.plan, slots=slots))

    async def _control(self, snapshot: Snapshot, now: datetime, live: Sample | None) -> None:
        """Carry the plan out where the user switched control on."""
        if self.controller is None:
            return
        self._controlled_at = now
        CONDITIONS.ok("ha_away")
        await self.controller.tick(self._store.load(), self.followed(), self.status.last_plan, snapshot, now, live)
        # A charger became ready (test) or full: the plan follows right away
        if self.controller.chargers.changed:
            self.controller.chargers.changed = False
            self.request_replan()

    async def _control_now(self) -> None:
        """What the user changed, or a car plugged in, takes effect with its plan instead of with the next minute."""
        while True:
            self._control_again = False
            if self.controller is None or self.snapshots is None or not self._client.connected:
                return
            try:
                live = await take_sample(self._client, self._store, self._library, self.snapshots, self._commanded())
                snapshot = await self.snapshots.get()
                # Not while the App stops: the devices are given back
                if self.status.running:
                    await self._control(snapshot, datetime.now(UTC), live)
            except Exception as err:
                _LOGGER.warning("Control step failed: %s", err, exc_info=not isinstance(err, HAError))
            if not self._control_again:
                return

    async def _without_ha(self, now: datetime) -> None:
        """Directly connected devices would go on with the last command: they get back to their own logic, as with an old plan."""
        if self.controller is None or now - self._controlled_at < MAX_PLAN_AGE:
            return
        self._controlled_at = now
        if await self.controller.release_direct(self._store.load()):
            CONDITIONS.failed("ha_away", "Home Assistant stays away, directly connected devices are given back to their own control")

    async def _home_place(self) -> tuple[float, float] | None:
        """Where Home Assistant is, asked once."""
        if self._home is None:
            location = await self._client.command("get_config")
            if location.get("latitude") is not None and location.get("longitude") is not None:
                self._home = (location["latitude"], location["longitude"])
        return self._home

    def _log_plan(self, warnings: list[str], problem: str | None) -> None:
        """What the plan has to make do without, in the App's log: once when it comes, and when it is gone.

        problem: why there is no plan (e.g. "no battery"), None for a plan.
        """
        current = {w for w in warnings if w}
        for warning in sorted(current - self._logged_warnings):
            _LOGGER.warning("Plan: %s", warning)
        for warning in sorted(self._logged_warnings - current):
            _LOGGER.info("Plan no longer: %s", warning)
        self._logged_warnings = current
        state = problem or "planned"
        if state != self._logged_status:
            # The first plan after the start and every change between planning and not are worth a line
            if problem is None:
                _LOGGER.info("Planning")
            else:
                _LOGGER.warning("No plan: %s", problem)
            self._logged_status = state

    def _plugs_changed(self, snapshot: Snapshot) -> bool:
        """Whether a wallbox was plugged in or unplugged or its card changed since the last step."""
        current = plug_states(self._store.load(), self._library.profiles, snapshot)
        previous, self._plugs = self._plugs, current
        self._follow_sessions(current)
        if previous is None:
            return False
        return plugs_differ(previous, current)

    def _follow_sessions(self, plugs: dict[str, tuple[str | None, str | None]]) -> None:
        """Changes meant for one charging session end once its car is gone; made before it came, they wait for it."""
        config = self._store.load()
        changed = False
        for device_id, override in list(config.overrides.items()):
            plug = plugs.get(device_id, (None, None))[0]
            if not override.until_done:
                continue
            if plug == "on" and not override.car_seen:
                override.car_seen = changed = True
            elif plug == "off" and override.car_seen:
                del config.overrides[device_id]
                changed = True
        if changed:
            self._store.save(config)

    def _separate_strings(self, sample: Sample) -> None:
        """Once the strings of a device known only as a whole are measured, its "1" so far becomes the whole input.

        Its planes and recorded values go on as before; "1" is from now on the first string.
        """
        config = self._store.load()
        known = [d for d in config.whole_strings if f"{d}:2" in sample.strings]
        if not known:
            return
        for device_id in known:
            first, whole = f"{device_id}:1", f"{device_id}:{WHOLE_INDEX}"
            self.shadow.rename_string(first, whole)
            for plane in config.forecast_planes:
                if first in plane.strings:
                    plane.strings = [whole if key == first else key for key in plane.strings]
                    sample.strings[whole] = sum(w for k, w in sample.strings.items() if k.startswith(f"{device_id}:") and k != whole)
            _LOGGER.info("PV strings of %s are measured one by one now; its planes stay with the whole PV", device_id)
        config.whole_strings = [d for d in config.whole_strings if d not in known]
        self._store.save(config)

    def _end_vehicle_choices(self, snapshot: Snapshot) -> None:
        """A vehicle chosen in the control tab counts until it is unplugged."""
        config = self._store.load()
        if not config.selected_vehicles:
            return
        connected = {}
        for device in config.devices:
            if device.id in config.selected_vehicles:
                roles = {
                    r.role: r
                    for r in preview(
                        self._library.profiles[device.profile],
                        snapshot,
                        device.ha_device_id,
                        {k: o.model_dump() for k, o in device.role_overrides.items()},
                    )
                }
                if "connected" in roles and roles["connected"].raw_state in ("on", "off"):
                    connected[device.id] = roles["connected"].raw_state == "on"
        if ended := unplugged_choices(config, connected):
            for wallbox_id in ended:
                config.selected_vehicles.pop(wallbox_id)
            self._store.save(config)

    def _commanded(self) -> dict[str, float]:
        return self.controller.commanded() if self.controller is not None else {}

    def _pv_cut(self, sample: Sample) -> bool:
        """The PV sits at Sunflow's limit or at the inverter's fixed feed-in limit."""
        if self.controller is not None and self.controller.pv_at_limit():
            return True
        cap = self._store.load().optimizer.export_cap_w
        return cap is not None and sample.grid_w is not None and -sample.grid_w >= AT_LIMIT_SHARE * cap

    def consumed(self) -> Callable[[str, datetime], float]:
        """What a consumer took since a moment of the last day (Wh)."""
        now, running = datetime.now(UTC), self._recorder
        rows = self.shadow.rows(now - CONSUMED_BACK)
        return lambda device_id, since: consumed_wh(rows, running, device_id, since, now)

    def live_pv(self) -> float | None:
        """Mean PV of the last minutes."""
        values = list(self._recent_pv)
        return sum(values) / len(values) if len(values) >= PV_NOWCAST_MIN_SAMPLES else None

    def live_load(self) -> float | None:
        """Mean consumption of the last minutes without the controllable consumers (as forecast)."""
        values = [s.load_w - (s.loadpoint_w or 0.0) for s in self._recent if s.load_w is not None]
        return max(sum(values) / len(values), 0.0) if len(values) >= NOWCAST_MIN_SAMPLES else None

    def recent_load(self, tz: tzinfo) -> float | None:
        """How far the consumption of the last three hours was from the learned forecast, on average (W)."""
        if self.load_model is None:
            return None
        rows = self.shadow.rows(datetime.now(UTC) - SLOT * RECENT_SLOTS)
        return recent_deviation(self.load_model, rows, tz, self.day_context)

    async def _running_appliances(self) -> Running | None:
        """What running appliances still take; the plan does without it while Home Assistant does not answer."""
        try:
            await self.appliances.learn(await local_timezone(self._client))
            running = await self.appliances.running(datetime.now(UTC))
        except HAError as err:
            CONDITIONS.failed("appliances", "Learning the appliances' runs failed: %s", err)
            return None
        CONDITIONS.ok("appliances")
        return running

    def _deviation(self) -> str | None:
        """Why the plan no longer fits the live values (lasting the last minutes), None if it does."""
        if self.latest is None or self.status.last_plan is None or len(self._recent) < EARLY_REPLAN_SAMPLES:
            return None
        if datetime.now(UTC) - self.status.last_plan < EARLY_REPLAN_PAUSE:
            return None
        slot = next(
            (s for s in self.latest.plan.slots if s.start <= datetime.now(UTC) < s.end),
            None,
        )
        if slot is None:
            return None

        def lasting(value: Callable[[Sample], float | None], limit: float) -> float | None:
            deviations = [d for s in list(self._recent)[-EARLY_REPLAN_SAMPLES:] if (d := value(s)) is not None]
            if len(deviations) < EARLY_REPLAN_SAMPLES or not all(abs(d) > limit for d in deviations):
                return None
            # The same direction throughout, not a flicker around the plan
            return sum(deviations) / len(deviations) if all(d > 0 for d in deviations) or all(d < 0 for d in deviations) else None

        pv_limit = max(EARLY_REPLAN_PV_W, EARLY_REPLAN_PV_SHARE * slot.pv_w)
        if (d := lasting(lambda s: None if s.pv_w is None or s.pv_cut else s.pv_w - slot.pv_w, pv_limit)) is not None:
            return f"PV {d:+.0f} W gegenüber Plan"
        # The heat pump planned with the house is part of the load ("Lernen + Regeln")
        planned_load = slot.load_w + sum((slot.flex_w or {}).values()) + sum((getattr(slot, "heat_w", None) or {}).values())
        if (d := lasting(lambda s: None if s.load_w is None else s.load_w - planned_load, EARLY_REPLAN_LOAD_W)) is not None:
            return f"Verbrauch {d:+.0f} W gegenüber Plan"
        capacity = self.latest.battery.capacity_wh if self.latest.battery else None
        if capacity and (d := lasting(lambda s: None if s.soc_wh is None else s.soc_wh - slot.soc_wh, EARLY_REPLAN_SOC_SHARE * capacity)) is not None:
            return f"Ladestand {d:+.0f} Wh gegenüber Plan"
        return None

    async def _finish_slot(self) -> None:
        if self._recorder is None or not self._recorder.samples:
            return
        await asyncio.to_thread(self.shadow.store_actual, self._recorder.start, self._recorder.summary())
        if (vehicles := self.plugged_vehicles()):
            await asyncio.to_thread(self.shadow.store_vehicles, self._recorder.start, vehicles)

    def plugged_vehicles(self) -> dict[str, dict[str, Any]]:
        """Per wallbox with a car plugged in: the vehicle recognized (None if unknown) and the scanned card."""
        result: dict[str, dict[str, Any]] = {}
        for info in getattr(self.latest, "flex", None) or []:
            # "expected": not plugged in, only planned for its return
            if info.vehicle_id and info.vehicle_method != "expected":
                result[info.device_id] = {"vehicle": info.vehicle_id, "card": info.vehicle_card}
            elif info.unknown_vehicle:
                result[info.device_id] = {"vehicle": None, "card": None}
        return result

    def own_hours(self) -> tuple[list[tuple[datetime, float]], dict[str, list[tuple[datetime, float]]]]:
        """From the own samples of the history window: hourly power of all controllable consumers, hourly SoC per car."""
        hours: dict[datetime, list[float]] = {}
        socs: dict[str, dict[datetime, list[float]]] = {}
        prefix = level_key("")
        for row in self.shadow.rows(datetime.now(UTC) - timedelta(days=HISTORY_DAYS)):
            hour = datetime.fromisoformat(row["start"]).replace(minute=0)
            if row.get("actual_loadpoint_w") is not None:
                hours.setdefault(hour, []).append(row["actual_loadpoint_w"])
            for key, value in (row.get("actual_levels") or {}).items():
                if key.startswith(prefix):
                    socs.setdefault(key.removeprefix(prefix), {}).setdefault(hour, []).append(value)
        return (
            [(hour, sum(values) / len(values)) for hour, values in sorted(hours.items())],
            {car: [(hour, sum(v) / len(v)) for hour, v in sorted(by_hour.items())] for car, by_hour in socs.items()},
        )

    def request_replan(self) -> None:
        """Replan right away (after a change in the control tab), in the background."""
        if self.replanning:
            self._replan_again = True
            return
        self._replan_task = asyncio.create_task(self._replan_now())

    async def replan_and_wait(self) -> PlanResult | None:
        """Compute a new plan now, the same way as every quarter hour, and return it."""
        self.request_replan()
        if self._replan_task is not None:
            await asyncio.shield(self._replan_task)
        return self.latest

    async def ensure_plan(self) -> PlanResult | None:
        """Return the latest plan, computing one (shared with other callers) if there is none.

        A replan that runs (a setting was just changed) is not waited for: the view shows the plan
        there is, says so (replanning) and asks again.
        """
        if self.latest is None:
            self.request_replan()
            await asyncio.shield(self._replan_task)
        return self.latest

    @property
    def replanning(self) -> bool:
        """A requested replan runs: the latest plan is from before the change."""
        return _runs(self._replan_task)

    @property
    def pending(self) -> bool:
        """A change is still being planned or carried out."""
        return self.replanning or _runs(self._control_task)

    async def _replan_now(self) -> None:
        while True:
            self._replan_again = False
            if not self._client.connected:
                # Home Assistant restarting: the tick plans again once connected
                _LOGGER.info("Home Assistant not connected (restarting?) – planning again once it is back")
                self._planned_slot = None
                return
            try:
                await self._replan(slot_start(datetime.now(UTC)), "request")
                self.status.last_error = None
            except Exception as err:
                _LOGGER.warning("Replan failed: %s", err)
                self.status.last_error = f"Plan: {err}"
            if not self._replan_again:
                break
        self.request_control()

    def request_control(self) -> None:
        """Carry the plan out right away (the control was switched), in the background."""
        if _runs(self._control_task):
            self._control_again = True
            return
        self._control_task = asyncio.create_task(self._control_now())

    def recent_means(self) -> tuple[float, float] | None:
        """Mean grid and battery power of the last minutes, None while too few samples.

        One sample combines meters read at different moments (e.g. the grid meter every
        few seconds, the inverter every half minute) and catches load steps the inverter
        is still regulating; it often looks like grid charging that is not there.
        """
        pairs = [(s.grid_w, s.battery_w) for s in self._recent if s.grid_w is not None and s.battery_w is not None]
        if len(pairs) < RECENT_ACTION_MIN_SAMPLES:
            return None
        return sum(g for g, _ in pairs) / len(pairs), sum(b for _, b in pairs) / len(pairs)

    def recent_losses(self) -> float | None:
        """Mean losses of inverter and battery over the last minutes (W): the balance minus the measured load."""
        # A load calculated from the balance leaves no losses to see
        gaps = [
            s.pv_w + s.grid_w - s.battery_w - s.load_w
            for s in self._recent
            if None not in (s.pv_w, s.grid_w, s.battery_w, s.load_w) and not s.load_calculated
        ]
        if len(gaps) < RECENT_ACTION_MIN_SAMPLES:
            return None
        return max(sum(gaps) / len(gaps), 0.0)

    def recent_action(self) -> str | None:
        """What the battery did over the last minutes."""
        return actual_action(*means) if (means := self.recent_means()) else None

    def relearn(self) -> None:
        """Learn again with the next plan instead of within the hour."""
        self._correction_at = datetime.min.replace(tzinfo=UTC)

    @property
    def sun_learning(self) -> bool:
        """The correction by sun position is being learned."""
        return self._sun_task is not None and not self._sun_task.done()

    def learn_sun(self, force: bool = False) -> None:
        """Learn the correction by sun position in the background when it is a day old (or forced)."""
        now = datetime.now(UTC)
        stale = self.sun_learned_at is None or now - self.sun_learned_at > SUN_REFRESH
        if self.sun_learning:
            return
        if force or stale:
            self._sun_task = asyncio.create_task(self._learn_sun())
        elif self.sun_planes and (self._sun_level_at is None or now - self._sun_level_at > SUN_LEVEL_REFRESH):
            self._sun_task = asyncio.create_task(self._refresh_sun_levels())

    async def _refresh_sun_levels(self) -> None:
        try:
            snapshot = await self.snapshots.get() if self.snapshots else await fetch_snapshot(self._client)
            config = self._store.load()
            tz = await local_timezone(self._client)
            await refresh_levels(
                self._client, config, self._library.profiles, snapshot, self.sun_planes, tz,
                power_by_string(config, self._library, snapshot), await self._frost_days(tz), await asyncio.to_thread(self.shadow.cut_hours),
            )
            self.snow_ahead = await self._snow_ahead(config, snapshot)
        except (HAError, KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Updating the state of the PV planes failed: %s", err)
        self._sun_level_at = datetime.now(UTC)

    async def _learn_sun(self) -> None:
        if not getattr(self._client, "configured", True):
            # Learned from the statistics of Home Assistant
            return
        try:
            snapshot = await self.snapshots.get() if self.snapshots else await fetch_snapshot(self._client)
            config = self._store.load()
            tz = await local_timezone(self._client)
            # The property scenes' shading per plane, where one was computed: compared with the learning, not planned with
            shadings = (await asyncio.to_thread(load_shadings, self._store.data_dir)).values()
            scene = {plane.key: model for plane in config.forecast_planes if (model := plane_power(shadings, plane.key)) is not None}
            self.sun_planes, self.soiling = await learn_sun_planes(
                self._client, config, self._library.profiles, snapshot, tz, self.plane_states,
                power_by_string(config, self._library, snapshot), await self._frost_days(tz), scene,
                await asyncio.to_thread(self.shadow.cut_hours),
            )
            self.seasons = season_profile(self.soiling, datetime.now(tz).date())
            location = await self._client.command("get_config")
            self._location = plane_places(config.display.sites, (location["latitude"], location["longitude"]))
            # The planes' states then compare with what each plane has learned to deliver
            self.relearn()
            self.snow_ahead = await self._snow_ahead(config, snapshot)
            self.sun_error = None
            self._sun_level_at = datetime.now(UTC)
            self.sun_learned_at = datetime.now(UTC)
        except Exception as err:
            _LOGGER.warning("Learning PV by sun position failed: %s", err, exc_info=not isinstance(err, HAError))
            self.sun_error = str(err)
            # Tried again in a while, not with every plan and not only tomorrow
            self.sun_learned_at = datetime.now(UTC) - SUN_REFRESH + SUN_RETRY
        if self._store.load().optimizer.pv_sun:
            self.request_replan()

    async def _snow_ahead(self, config: SunflowConfig, snapshot: Snapshot) -> dict[str, Any] | None:
        """Snow in the hourly forecast of the weather entity; None without one."""
        if (entity_id := weather_entity(config, snapshot)) is None:
            return None
        try:
            response = await self._client.call_service(
                "weather", "get_forecasts", {"type": "hourly"}, target={"entity_id": entity_id}, return_response=True
            )
            return snow_ahead(response["response"][entity_id]["forecast"])
        except (HAError, KeyError, TypeError) as err:
            # The weather forecast's failure is logged by the plan
            _LOGGER.debug("Snow forecast of %s unavailable: %s", entity_id, err)
            return None

    async def _frost_days(self, tz: tzinfo) -> set[date]:
        """Days of the recent ones with frost while the sun was up: left out of the planes' state."""
        rows = await asyncio.to_thread(self.shadow.rows, datetime.now(UTC) - FROST_DAYS_BACK)
        return frost_days(rows, tz)

    async def _snow_past(self) -> list[SnowHour]:
        """The last hours to follow snow on the modules from: recorded slots and the weather entity's state."""
        config = self._store.load()
        now = datetime.now(UTC)
        rows = await asyncio.to_thread(self.shadow.rows, now - SNOW_PAST)
        strings = {plane.key: plane.strings for plane in config.forecast_planes if plane.device_id and plane.strings}
        conditions: dict[datetime, str] = {}
        snapshot = await self.snapshots.get() if self.snapshots else await fetch_snapshot(self._client)
        if (entity_id := weather_entity(config, snapshot)) is not None:
            try:
                conditions = await cached(
                    ("conditions", entity_id), SNOW_CONDITIONS_TTL,
                    lambda: recorded_conditions(self._client, entity_id, now - SNOW_PAST, now),
                )
                CONDITIONS.ok("snow_conditions")
            except HAError as err:
                CONDITIONS.failed("snow_conditions", "Recorded weather of %s unavailable for the snow on the modules: %s", entity_id, err)
        return recorded_hours(uncut(rows), strings, conditions)

    def _log_snow(self, snow: dict[str, Any] | None) -> None:
        """Snow on the modules as it starts and ends (a lasting condition, not every plan)."""
        planes = frozenset((snow or {}).get("planes") or [])
        if planes and planes != self._snow_logged:
            _LOGGER.info(
                "Snow on the modules (%s): planning with little PV until %s", ", ".join(sorted(planes)),
                (snow or {}).get("until") or "beyond the forecast",
            )
        elif self._snow_logged and not planes:
            _LOGGER.info("No more snow on the modules: planning with the full PV again")
        self._snow_logged = planes

    def pv_recent(self, tz: tzinfo) -> tuple[float, float, float] | None:
        """Measured, raw forecast and expected PV energy (Wh) of the last hours, for how the day goes."""
        rows = uncut(self.shadow.rows(datetime.now(UTC) - PV_RECENT))
        rows = [r for r in rows if r["actual_pv_w"] is not None and r["forecast_pv_w"] is not None]
        if not rows:
            return None
        optimizer = self._store.load().optimizer
        learning = optimizer.pv_learning
        expected = [
            expected_pv_w(
                row, tz,
                self._correction if learning else None,
                self.plane_corrections if learning else {},
                self.sun_corrections() if optimizer.pv_sun else {},
                self._location,
            )
            for row in rows
        ]
        return (
            sum(max(r["actual_pv_w"], 0.0) for r in rows) * SLOT_HOURS,
            sum(r["forecast_pv_w"] for r in rows) * SLOT_HOURS,
            sum(expected) * SLOT_HOURS,
        )

    def sun_corrections(self) -> dict[str, SunCorrection]:
        """The learned corrections good enough to plan with, by plane key."""
        return {p.key: p.correction for p in self.sun_planes if p.plannable and p.correction is not None}

    async def pv_correction(self) -> PvCorrection | None:
        """Correction learned from the shadow data, refreshed hourly."""
        now = datetime.now(UTC)
        if self._correction is None or now - self._correction_at > CORRECTION_REFRESH:
            rows = await asyncio.to_thread(self.shadow.rows, now - LEARNING_WINDOW)
            tz = await local_timezone(self._client)
            sun_rows = uncut(rows)
            self._correction = learn(sun_rows, tz)
            self.pv_spread = learn_spread(sun_rows, tz, now.astimezone(tz).date())
            config = self._store.load()
            strings = {plane.key: plane.strings for plane in config.forecast_planes if plane.strings}
            self.plane_states = plane_states(sun_rows, strings, tz, self._plane_expected())
            self._store_soiling_ahead(tz)
            self.plane_corrections = learn_planes(
                sun_rows,
                strings,
                tz,
                {plane.key: plane.learn_since for plane in config.forecast_planes if plane.learn_since},
                self.plane_states,
            )
            self.day_context = await self._learn_day_context(config, rows, tz, now)
            self.load_model = await asyncio.to_thread(
                fit_load_model, rows, tz, config.optimizer.large_load_threshold_w, await self._appliance_hours(config), self.day_context
            )
            self._correction_at = now
        return self._correction

    async def _learn_day_context(
        self, config: SunflowConfig, rows: list[dict[str, Any]], tz: tzinfo, now: datetime
    ) -> DayContext:
        """Days off, home office and absences from the learning window until after the plan."""
        settings = config.day_context
        context = NOTHING
        if settings.calendars:
            context = await fetch_context(self._client, settings.calendars, now - LEARNING_WINDOW, now + CONTEXT_AHEAD, tz)
            for entity_id in {rule.entity_id for rule in settings.calendars}:
                if (reason := context.failed.get(entity_id)) is not None:
                    CONDITIONS.failed(f"calendar:{entity_id}", "Calendar %s unavailable, its days count as usual ones: %s", entity_id, reason)
                else:
                    CONDITIONS.ok(f"calendar:{entity_id}")
        if settings.persons:
            over, absence = nobody_home(rows, now)
            context = replace(context, away=tuple(sorted([*context.away, *over])), absence=absence)
        return context

    async def _appliance_hours(self, config: SunflowConfig) -> list[dict[datetime, float]]:
        """Hourly powers of the consumers that are only measured; empty: the house load is learned as a whole."""
        entities = sorted(set(measured_appliances(config.devices, self._library.profiles).values()))
        if not entities:
            return []
        try:
            hours = await hourly_powers(self._client, entities)
        except HAError as err:
            CONDITIONS.failed("appliance_hours", "Hourly values of the measured consumers unavailable, not learned apart: %s", err)
            return []
        CONDITIONS.ok("appliance_hours")
        # One added lately has too few hours to learn from; it stays in the base load until then
        return [powers for powers in hours.values() if len(powers) >= MIN_APPLIANCE_HOURS]

    def _plane_expected(self) -> Expected | None:
        """The forecast per plane as its history corrects it; None until learned."""
        return learned_expectation(self.sun_planes, self._location) if self._location is not None else None

    def _store_dayahead(self, result: PlanResult, tz: tzinfo) -> None:
        """From DAYAHEAD_HOUR on, keep what the plan expects for every slot of the next local day."""
        now = datetime.now(UTC)
        local = now.astimezone(tz)
        if local.hour < DAYAHEAD_HOUR:
            return
        tomorrow = local.date() + timedelta(days=1)
        rows = []
        for index, slot in enumerate(result.plan.slots):
            if slot.start.astimezone(tz).date() != tomorrow:
                continue
            planes = {key: series["raw"][index] for key, series in result.plane_pv.items() if index < len(series["raw"])}
            planes |= {key: values[index] for key, values in result.unused_pv.items() if index < len(values)}
            raw = result.raw_pv[index] if index < len(result.raw_pv) else None
            rows.append((slot.start, slot.pv_w, raw, slot.load_w, slot.soc_wh, planes))
        if rows:
            self.shadow.store_dayahead(now, rows)

    def _store_charge_reason(self, result: PlanResult) -> None:
        """Keep why the plan charges from the grid when such a charge begins (for the review of the day)."""
        now = datetime.now(UTC)
        for reason in plan_charge_reasons(result, self._store.load()):
            if reason.start <= now < reason.end:
                self.shadow.store_charge_reason(reason.until, reason.start, reason.as_dict())

    def review_days(self) -> None:
        """Compute the past days not reviewed yet, a few at a time, in the background (hourly)."""
        now = datetime.now(UTC)
        running = self._review_task is not None and not self._review_task.done()
        if running or (self._review_at is not None and now - self._review_at < REVIEW_REFRESH):
            return
        self._review_at = now
        self._review_task = asyncio.create_task(self._review_days())

    async def _review_days(self) -> None:
        latest = self.latest
        if latest is None or not latest.batteries:
            return
        try:
            tz = await local_timezone(self._client)
            config = self._store.load()
            today = datetime.now(tz).date()
            done = await asyncio.to_thread(self.shadow.reviewed_days, REVIEW_VERSION)
            # A day needs its next day recorded (to value the energy left): the day before yesterday first
            batch = [day for k in range(2, REVIEW_DAYS + 2) if (day := today - timedelta(days=k)) not in done][:REVIEWS_PER_RUN]
            if not batch:
                return
            battery = combined([spec for _, _, spec in latest.batteries])
            device = planned_battery(config.devices, self._library.profiles)
            settings = review_settings(config, battery, device.id if device else "")
            feed_in = feed_in_price(config, device)
            strategy_settings = optimizer_settings(config, battery, device.id if device else "")
            strategy = config.effective_strategy(datetime.now(UTC))
            premium = STORAGE_PREMIUM if strategy == "storage" else 0.0
            since = datetime.combine(min(batch) - timedelta(days=1), datetime.min.time(), tz)
            rows = await asyncio.to_thread(self.shadow.rows, since)
            for day in batch:
                review = await asyncio.to_thread(
                    review_day, rows, day, tz, battery, settings, feed_in, strategy_settings, premium
                )
                if review is not None:
                    await asyncio.to_thread(self.shadow.store_review, day, REVIEW_VERSION, review.as_dict() | {"strategy": strategy})
                elif today - day >= REVIEW_GIVE_UP:
                    # Gaps in the record stay: not tried again (the last slots may still come in for younger days)
                    await asyncio.to_thread(self.shadow.store_review, day, REVIEW_VERSION, None)
        except (HAError, KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Reviewing past days failed: %s", err)

    def _store_soiling_ahead(self, tz: tzinfo) -> None:
        """Keep tomorrow's expected share per plane, by season and as now, to compare once it is measured."""
        tomorrow = datetime.now(tz).date() + timedelta(days=1)
        for key, season in self.seasons.items():
            current, cleaned = self.soiling_now(key)
            self.shadow.store_soiling_ahead(tomorrow, key, season.expected(tomorrow, current, cleaned), current)

    def soiling_now(self, key: str) -> tuple[float, date | None]:
        """The plane's current share of its clean yield and its latest cleaning, from the recorded days."""
        state = self.plane_states.get(key)
        if state is None:
            return 1.0, None
        cleanings = [date.fromisoformat(c["since"]) for c in state.changes if c["change"] > 1]
        return state.level, max(cleanings, default=None)

    async def soiling_check(self) -> dict[str, dict[str, Any] | None]:
        """Per plane: how close the season expectation and keeping the current level came to the measured share."""
        tz = await local_timezone(self._client)
        since = datetime.now(tz).date() - timedelta(days=LEARNING_WINDOW.days)
        stored = await asyncio.to_thread(self.shadow.soiling_ahead, since)
        if not stored:
            return {}
        rows = uncut(await asyncio.to_thread(self.shadow.rows, datetime.now(UTC) - LEARNING_WINDOW))
        strings = {plane.key: plane.strings for plane in self._store.load().forecast_planes if plane.strings}
        expected = self._plane_expected()
        energy = daily_energy(rows, strings, tz, expected)
        states = plane_states(rows, strings, tz, expected)
        return {
            key: compare(expected, day_levels(energy, key, states.get(key) or PlaneState()))
            for key, expected in stored.items()
        }

    def relearn_house(self) -> None:
        """The rooms changed: the old model no longer applies, learn anew with the next plan."""
        self._house_at = None
        self.house = None

    @property
    def house_model(self) -> Any:
        """The learned house model (HouseModel), None before one is learned."""
        return self.house.model if self.house is not None else None

    def learn_house(self) -> None:
        """The house model in the background (14.1), from the hold curve and the rows: hourly, when rooms are set; in
        mode off ("Aus") nothing is learned, a model known before stays (computed once after a restart)."""
        now = datetime.now(UTC)
        config = self._store.load()
        if not config.house.rooms:
            self._house_at = now
            self.house = Learning(state="no_rooms", computed_at=now)
            return
        if self._house_task is not None and not self._house_task.done():
            return
        if self.house_model is not None and config.house.climate.mode == "off":
            return
        flow = self.flow_shadow
        waited = self._house_waits_curve is not None and flow is not None and self._house_waits_curve in getattr(flow, "knowledge", {})
        if self._house_at is None or now - self._house_at > HOUSE_REFRESH or waited:
            self._house_task = asyncio.create_task(self._learn_house())

    async def _learn_house(self) -> None:
        now = datetime.now(UTC)
        config = self._store.load()
        device = heat_pump_device(config, self._library.profiles)
        before = None
        try:
            if device is None or self.shadow is None:
                learning = Learning(state="no_heat_pump", computed_at=now)
            else:
                # The rows the hold curve rests on: since its learning began (at most HOUSE_DAYS)
                since = max(device.curve_learn_since or now - timedelta(days=HOUSE_DEFAULT_DAYS), now - timedelta(days=HOUSE_DAYS))
                rows = await asyncio.to_thread(self.shadow.heat_pump_samples, device.id, since)
                weights = {room.entity_id: room.weight for room in config.house.rooms}
                flow = self.flow_shadow
                curve = flow.curve(device.id, config, now) if flow is not None else None
                before = flow.fitted_then(device.id, config, now - timedelta(hours=HOUSE_TEST_HOURS)) if flow is not None else None
                learning = await asyncio.to_thread(learn_house_model, rows, weights, curve, before, now)
        except Exception:
            # Tried again with the next refresh, not with every plan
            _LOGGER.exception("Learning the house failed")
            learning = None
        self._house_at = now
        # Just started: the observations of the hold curve are not read yet, so there is no test; computed again as
        # soon as they are (learn_house)
        self._house_waits_curve = device.id if learning is not None and learning.model is not None and before is None and device else None
        if learning is not None:
            self.house = learning

    def house_input(self) -> HouseInput | None:
        """The first heat pump with the house model and room temperature for the planning (14)."""
        return house_input(self._store.load(), self._library.profiles, self.flow_shadow, self.house_model, datetime.now(UTC))

    def keep_curve_starts(self) -> None:
        """A heat pump without start values of its hold curve takes the slope its own curve reports, once
        (design/heat_pump.md, 8); afterwards the stored value applies, whatever the heat pump reports. Learning
        the hold curve begins with the first sample of a heat pump: what was recorded before does not count."""
        flow = self.flow_shadow
        if flow is None:
            return
        config = self._store.load()
        changed = False
        for device in config.devices:
            if device.curve_slope_start is None and (slope := flow.heat_pump_slope(device.id)) is not None:
                device.curve_slope_start, device.curve_start_source = slope, "heat_pump"
                device.curve_shift_start = device.curve_shift_start or 0.0
                changed = True
            if device.curve_learn_since is None and device.id in getattr(flow, "last_minutes", {}):
                device.curve_learn_since = datetime.now(UTC).replace(microsecond=0)
                changed = True
        if changed:
            self._store.save(config)

    @property
    def flow_shadow(self) -> Any:
        """The shadow flow control of the heat pump recording (FlowShadow), if there is one."""
        return getattr(self.heat_pump, "flow", None)

    async def _update_learned_standby(self) -> None:
        """Learn each battery's own draw from its energy counters, once a day."""
        now = datetime.now(UTC)
        if self._standby_at is not None and now - self._standby_at < battery_standby.REFRESH:
            return
        self._standby_at = now
        config = self._store.load()
        profiles = self._library.profiles
        try:
            snapshot = await self.snapshots.get() if self.snapshots else await fetch_snapshot(self._client)
        except HAError as err:
            _LOGGER.warning("Learning the battery standby draw failed: %s", err)
            return
        values = {}
        for counters in battery_counters(config, profiles, snapshot):
            device = config.device(counters.device_id)
            if device is None or not battery_standby.learns_standby(profiles[device.profile]):
                continue
            try:
                estimate = await estimate_from_counters(
                    self._client, counters.charge, counters.discharge, counters.soc, counters.capacity_wh
                )
            except HAError as err:
                _LOGGER.warning("Learning the standby draw of %s failed: %s", device.name, err)
                continue
            if (value := battery_standby.standby_of(estimate)) is not None:
                values[device.id] = value
        # Changed while this waited: only the learned values are added
        config = self._store.load()
        if battery_standby.store_learned(config, values):
            _LOGGER.info("Learned battery standby draw: %s", values)
            self._store.save(config)

    async def _update_measured_capacity(self) -> None:
        """Measure each battery's usable capacity from its energy counters, once a day."""
        now = datetime.now(UTC)
        if self._capacity_at is not None and now - self._capacity_at < battery_measured.REFRESH:
            return
        self._capacity_at = now
        config = self._store.load()
        try:
            snapshot = await self.snapshots.get() if self.snapshots else await fetch_snapshot(self._client)
            tz = await local_timezone(self._client)
        except HAError as err:
            _LOGGER.warning("Measuring the battery capacity failed: %s", err)
            return
        values = {}
        for counters in battery_counters(config, self._library.profiles, snapshot, need_capacity=False):
            device = config.device(counters.device_id)
            modules = config.battery_modules.get(device.id)
            parameters = device_parameters(self._library.profiles[device.profile], device, snapshot, modules)
            params = {p["name"]: p["effective"] for p in parameters}
            if battery_measured.PARAMETER not in params:
                continue
            try:
                history = await capacity_history(
                    self._client, counters.charge, counters.discharge, counters.soc, counters.capacity_wh, tz,
                    standby_w=params.get(battery_standby.PARAMETER) or 0.0, days=battery_measured.HISTORY_DAYS,
                )
            except HAError as err:
                _LOGGER.warning("Measuring the capacity of %s failed: %s", device.name, err)
                continue
            if (value := battery_measured.measured_capacity(history["months"])) is not None:
                values[device.id] = value
        # Changed while this waited: only the learned values are added
        config = self._store.load()
        if changed := battery_measured.store_learned(config, values):
            for name, before, value in changed:
                _LOGGER.info(
                    "Measured usable capacity of %s: %.1f kWh (before: %s)",
                    name, value / 1000, "not measured" if before is None else f"{before / 1000:.1f} kWh",
                )
            self._store.save(config)

    async def _update_learned_overhead(self) -> None:
        """Learn each battery's fixed loss while charging from the recorded slots, once a day."""
        now = datetime.now(UTC)
        if self._overhead_at is not None and now - self._overhead_at < battery_overhead.REFRESH:
            return
        self._overhead_at = now
        config = self._store.load()
        batteries = [d for d in config.devices if battery_overhead.learns_overhead(self._library.profiles[d.profile])]
        if not batteries:
            return
        rows = await asyncio.to_thread(self.shadow.rows, now - battery_overhead.HISTORY)
        results = {
            d.id: await asyncio.to_thread(battery_overhead.learn, battery_overhead.battery_series(rows, d.id)) for d in batteries
        }
        # Changed while this waited: only the learned values are added
        config = self._store.load()
        changed = False
        for device in config.devices:
            result = results.get(device.id)
            if result is not None and battery_overhead.store_learned(device.learned, result):
                changed = True
                _LOGGER.info(
                    "Learned fixed charging loss of %s: %.0f W (mean charging power %.0f W)",
                    device.name, result.overhead_w, result.typical_w,
                )
        if changed:
            self._store.save(config)

    async def _replan(self, start: datetime, trigger: str = "slot") -> None:
        """Plan, measuring how long each part takes (trigger: slot, request after a change, deviation)."""
        timing: PlanTiming | None = None
        try:
            with measure(trigger) as timing:
                await self._replan_steps(start)
        finally:
            if timing is not None:
                self._keep_timing(timing)

    def _keep_timing(self, timing: PlanTiming) -> None:
        self.plan_timings.append(timing)
        slow = timing.total_s >= SLOW_PLAN_S
        if slow and not self._slow_plan:
            name, seconds = timing.slowest()
            _LOGGER.info("Planning is slow: %.1f s, longest part %s (%.1f s)", timing.total_s, name, seconds)
        elif self._slow_plan and not slow and not timing.failed:
            _LOGGER.info("Planning is fast again: %.1f s", timing.total_s)
        if not timing.failed:
            self._slow_plan = slow

    async def _replan_steps(self, start: datetime) -> None:
        with phase("setup"):
            await i18n.update_language(self._client, self._store.load().display.language)
            await self._update_learned_standby()
            await self._update_measured_capacity()
            await self._update_learned_overhead()
        with phase("learning"):
            self.learn_house()
            correction = await self.pv_correction()
            self.learn_sun()
        with phase("own_data"):
            own = await asyncio.to_thread(self.own_hours)
            recent = await asyncio.to_thread(self.pv_recent, await local_timezone(self._client))
            consumed = await asyncio.to_thread(self.consumed)
            recent_load = await asyncio.to_thread(self.recent_load, await local_timezone(self._client))
            running = await self._running_appliances()
        with phase("snow_history"):
            snow_past = await self._snow_past()
        result = await current_plan(
            self._client,
            self._store,
            self._library,
            self.snapshots,
            correction,
            self.load_model,
            self.plane_corrections,
            self.live_pv(),
            self.live_load(),
            *own,
            chargers=self.controller.chargers if self.controller is not None else None,
            sun_corrections=self.sun_corrections(),
            pv_recent=recent,
            house=self.house_input(),
            pv_spread=self.pv_spread,
            snow_past=snow_past,
            day_context=self.day_context.seen_from(start, self.last_sample.persons if self.last_sample else None),
            consumed=consumed,
            promised={i.device_id: (i.vehicle_id, i.promised) for i in self.latest.flex if i.promised} if self.latest else None,
            due={i.device_id: (i.vehicle_id, i.due, i.due_since) for i in self.latest.flex if i.due} if self.latest else None,
            recent_load_w=recent_load,
            legionella=self.legionella,
            running=running,
        )
        self.latest = result
        if result.plan.slots:
            self._last_planned = (result, datetime.now(UTC), self._plugs)
        self._log_snow(result.snow)
        self.status.last_plan = datetime.now(UTC)
        self._planned_slot = start
        self._log_plan(result.warnings, None if result.plan.slots else result.plan.status or "empty")
        if not result.plan.slots:
            if (outlook := result.outlook) is not None:
                # Learning compares forecast and measurement; that needs no battery
                await asyncio.to_thread(self.shadow.store_outlook, start, {
                    "price": outlook.price, "forecast_pv": outlook.pv_w, "cloud": outlook.cloud, "temp": outlook.temperature,
                    "planes": json.dumps(outlook.planes), "unused_planes": json.dumps(outlook.unused_planes),
                })  # fmt: skip
            return
        first = result.plan.slots[0]
        planned: dict[str, Any] = {
            "action": first.action,
            "power": first.action_power_w,
            "soc": first.soc_wh,
            "pv": first.pv_w,
            # The house load forecast as learned, with what the heat pump would draw unplanned (taken out
            # while it is planned with the house)
            "load": first.load_w + sum(first.heat_base_w.values()),
            "price": first.price,
            # Learning compares the uncorrected forecast with the measurement
            "forecast_pv": result.raw_pv[0] if result.raw_pv else None,
            "cloud": result.clouds[0] if result.clouds else None,
            "temp": result.temperatures[0] if result.temperatures else None,
            "planes": json.dumps(result.plane_forecasts_now),
            "unused_planes": json.dumps({key: values[0] for key, values in result.unused_pv.items() if values}),
            "batteries": json.dumps(
                {key: {"soc_wh": share.soc_wh, "action": share.action} for key, share in first.batteries.items()}
            ),
        }
        with phase("storing"):
            await self._store_plan(start, planned, result)
        self.review_days()

    async def _store_plan(self, start: datetime, planned: dict[str, Any], result: PlanResult) -> None:
        await asyncio.to_thread(self.shadow.store_planned, start, planned)
        ahead = next((slot for slot in result.plan.slots if slot.start == start + PLAN_AHEAD), None)
        if ahead is not None:
            await asyncio.to_thread(
                self.shadow.store_ahead,
                ahead.start,
                ahead.soc_wh,
                {key: share.soc_wh for key, share in ahead.batteries.items()},
                ahead.pv_w,
                ahead.load_w,
            )
        await asyncio.to_thread(self._store_dayahead, result, await local_timezone(self._client))
        await asyncio.to_thread(self._store_charge_reason, result)
