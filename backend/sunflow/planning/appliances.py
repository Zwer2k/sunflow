"""Learn when and how much consumers that are only measured run (stove, washing machine …).

From the hourly means of the power sensor (long-term statistics): energy per day, on how
many days the consumer runs, and its usual hours on workdays and at the weekend; the load
model learns the base load apart from them. From the 5 minute means: a typical run, for a
hint when to start one cheaply and for what a running one still takes. Sunflow never switches these
consumers; it starts one only on request, with the entity the user chose for it (control/appliance_start.py).
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from statistics import median
from typing import Any

from sunflow.config.models import SunflowConfig
from sunflow.devices.resolver import UNAVAILABLE_STATES, UNIT_FACTORS
from sunflow.ha import HAClient

from .one_time import SLOT, OneTimeLoad, OneTimeLoads, best_start, run_cost

HISTORY_DAYS = 56
MIN_DAYS = 7
# A day with less is a day the consumer did not run (standby only)
ACTIVE_DAY_WH = 50.0
# The usual hour counts when the consumer used at least this much there on average
USUAL_HOUR_WH = 20.0

# Home Assistant keeps the 5 minute means for 10 days by default
RUN_DAYS = 10
RUN_STEP = timedelta(minutes=5)
# Running from this power on; below it is standby
RUNNING_W = 10.0
# A pause inside a run (soaking, between two spins)
RUN_PAUSE = timedelta(minutes=15)
# Longer is no cycle (a fridge, a server)
RUN_MAX = timedelta(hours=8)
MIN_RUNS = 2
# A start is suggested within this time
START_WITHIN = timedelta(hours=24)
# Less is not worth waiting for
MIN_SAVING_EUR = 0.02
# What a running one still takes is expected this far ahead
REST_AHEAD = timedelta(hours=3)
# ... where that did better on its own runs over this time, each compared with the others
REST_JUDGED = timedelta(hours=1)
REST_MIN_RUNS = 3
# Learned again after this time
LEARNED_TTL = timedelta(hours=6)
# Live values the power now is the mean of (one a minute)
RECENT_SAMPLES = 5


@dataclass(kw_only=True)
class ApplianceUsage:
    """What one measured consumer usually uses."""

    days: int = 0
    daily_wh: float = 0.0
    active_share: float = 0.0
    # Mean energy (Wh) per hour of the day, for workdays and for the weekend
    workday: list[float] = field(default_factory=lambda: [0.0] * 24)
    weekend: list[float] = field(default_factory=lambda: [0.0] * 24)

    @staticmethod
    def _usual(profile: list[float]) -> int | None:
        hour = max(range(24), key=lambda h: profile[h])
        return hour if profile[hour] >= USUAL_HOUR_WH else None

    def as_dict(self) -> dict[str, Any]:
        """For the API."""
        return {
            "days": self.days,
            "daily_wh": round(self.daily_wh),
            "active_share": round(self.active_share, 2),
            "usual_workday_hour": self._usual(self.workday),
            "usual_weekend_hour": self._usual(self.weekend),
            "workday": [round(w, 1) for w in self.workday],
            "weekend": [round(w, 1) for w in self.weekend],
        }


def usage_from(hours: list[tuple[datetime, float]], tz: tzinfo) -> ApplianceUsage | None:
    """Usage from hourly mean powers (W, so Wh per hour); None with less than a week of data."""
    per_day: dict[date, dict[int, float]] = {}
    for start, watts in hours:
        local = start.astimezone(tz)
        per_day.setdefault(local.date(), {})[local.hour] = max(watts, 0.0)
    # Only whole days: a day cut by the start of the history or by now would count too little
    full = {day: values for day, values in per_day.items() if len(values) >= 23}
    if len(full) < MIN_DAYS:
        return None
    usage = ApplianceUsage(days=len(full))
    totals = [sum(values.values()) for values in full.values()]
    usage.daily_wh = sum(totals) / len(totals)
    usage.active_share = sum(1 for total in totals if total >= ACTIVE_DAY_WH) / len(totals)
    for weekend in (False, True):
        days = [values for day, values in full.items() if (day.weekday() >= 5) == weekend]
        if days:
            profile = [sum(values.get(h, 0.0) for values in days) / len(days) for h in range(24)]
            if weekend:
                usage.weekend = profile
            else:
                usage.workday = profile
    return usage


@dataclass(kw_only=True)
class ApplianceRun:
    """A typical run: the middle of the last ones."""

    runs: int
    energy_wh: float
    duration: timedelta
    # Mean power (W) per 5 minutes of each run
    shapes: list[list[float]] = field(default_factory=list)
    # The runs resemble each other enough to tell what a running one still takes
    followed: bool = False

    @property
    def power_w(self) -> float:
        """Mean power over the run."""
        return self.energy_wh / (self.duration / timedelta(hours=1))

    def as_dict(self) -> dict[str, Any]:
        """For the API."""
        return {
            "runs": self.runs,
            "energy_wh": round(self.energy_wh),
            "duration_min": round(self.duration / timedelta(minutes=1)),
            "power_w": round(self.power_w),
        }


def run_from(points: list[tuple[datetime, float]]) -> ApplianceRun | None:
    """The typical run from 5 minute mean powers in order of time; None with too few complete runs."""
    if not points:
        return None
    blocks: list[list[tuple[datetime, float]]] = []
    for start, watts in points:
        if watts < RUNNING_W:
            continue
        if blocks and start - blocks[-1][-1][0] <= RUN_PAUSE + RUN_STEP:
            blocks[-1].append((start, watts))
        else:
            blocks.append([(start, watts)])
    first, last = points[0][0], points[-1][0]
    runs = []
    for block in blocks:
        begin, end = block[0][0], block[-1][0] + RUN_STEP
        energy = sum(watts for _, watts in block) * (RUN_STEP / timedelta(hours=1))
        # One cut by the start of the data, or still going on, is no whole run
        if begin - first < RUN_PAUSE or last - block[-1][0] < RUN_PAUSE:
            continue
        if energy >= ACTIVE_DAY_WH and end - begin <= RUN_MAX:
            # Steps without a value inside the run are pauses
            by_step = {round((start - begin) / RUN_STEP): watts for start, watts in block}
            runs.append((energy, end - begin, [by_step.get(i, 0.0) for i in range(round((end - begin) / RUN_STEP))]))
    if len(runs) < MIN_RUNS:
        return None
    shapes = [shape for _, _, shape in runs]
    return ApplianceRun(
        runs=len(runs),
        energy_wh=median(energy for energy, _, _ in runs),
        duration=median(duration for _, duration, _ in runs),
        shapes=shapes,
        followed=_rest_predictable(shapes),
    )


def _rest(shapes: list[list[float]], elapsed: int, steps: int) -> list[float] | None:
    """Mean power (W) in the next 5 minute steps of a run already going on for some: of the runs that lasted longer.

    None when none did.
    """
    longer = [shape for shape in shapes if len(shape) > elapsed]
    if not longer:
        return None
    return [sum(shape[i] for shape in longer if i < len(shape)) / len(longer) for i in range(elapsed, elapsed + steps)]


def _rest_predictable(shapes: list[list[float]]) -> bool:
    """Whether the other runs tell the energy of the next hour better than the power now fading away."""
    if len(shapes) < REST_MIN_RUNS:
        return False
    steps = round(REST_JUDGED / RUN_STEP)
    # As the plan fades a deviation from the forecast: half after 30 minutes
    fading = sum(0.5 ** ((i + 0.5) / 6) for i in range(steps))
    error = error_fading = 0.0
    for index, shape in enumerate(shapes):
        others = shapes[:index] + shapes[index + 1 :]
        for elapsed in range(1, len(shape)):
            took, faded = sum(shape[elapsed : elapsed + steps]), shape[elapsed - 1] * fading
            expected = _rest(others, elapsed, steps)
            error += (took - (faded if expected is None else sum(expected))) ** 2
            error_fading += (took - faded) ** 2
    return error < error_fading


def running_for(points: list[tuple[datetime, float]], now: datetime) -> timedelta:
    """How long the run going on at the end of the 5 minute means lasts already; 0 if they do not show it yet."""
    begin = last = None
    for start, watts in points:
        if watts < RUNNING_W:
            continue
        if last is None or start - last > RUN_PAUSE + RUN_STEP:
            begin = start
        last = start
    if begin is None or last is None or now - last > RUN_PAUSE + RUN_STEP:
        return timedelta(0)
    return now - begin


def start_hint(run: ApplianceRun, slots: list[Any], now: datetime, power_w: float | None) -> dict[str, Any] | None:
    """When a run started within a day costs least, against starting now; None if the plan is too short for it."""
    if power_w is not None and power_w >= RUNNING_W:
        return {"state": "running"}
    load = OneTimeLoad(
        name="", energy_wh=run.energy_wh, power_w=run.power_w, finish_by=now + START_WITHIN + run.duration
    )
    ahead = [slot for slot in slots if slot.end > now]
    if (best := best_start(load, ahead, now)) is None:
        return None
    start, cost = best
    cost_now = round(run_cost(ahead, 0, round(load.duration / (ahead[0].end - ahead[0].start)), load.power_w), 3)
    if cost_now - cost < MIN_SAVING_EUR:
        return {"state": "now", "cost_now_eur": cost_now}
    return {"state": "later", "start": start.isoformat(), "cost_eur": cost, "cost_now_eur": cost_now}


async def _means(
    client: HAClient, entity_ids: list[str], start: datetime, end: datetime, period: str
) -> dict[str, list[tuple[datetime, float]]]:
    """Mean powers (W) from the statistics of Home Assistant, by entity."""
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=start.isoformat(),
        end_time=end.isoformat(),
        statistic_ids=entity_ids,
        period=period,
        types=["mean"],
        units={"power": "W"},
    )
    return {
        entity_id: [
            (datetime.fromtimestamp(row["start"] / 1000, UTC), row["mean"])
            for row in result.get(entity_id, [])
            if row.get("mean") is not None
        ]
        for entity_id in entity_ids
    }


async def hourly_powers(client: HAClient, entity_ids: list[str]) -> dict[str, dict[datetime, float]]:
    """Hourly mean powers (W) over the last weeks, by entity and start of the hour."""
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    means = await _means(client, entity_ids, end - timedelta(days=HISTORY_DAYS), end, "hour")
    return {entity_id: {start: max(watts, 0.0) for start, watts in hours} for entity_id, hours in means.items()}


async def learn_run(client: HAClient, entity_id: str) -> ApplianceRun | None:
    """The typical run over the last days."""
    end = datetime.now(UTC)
    return run_from((await _means(client, [entity_id], end - timedelta(days=RUN_DAYS), end, "5minute"))[entity_id])


def measured_appliances(devices: list[Any], profiles: dict[str, Any]) -> dict[str, str]:
    """Power sensor of every consumer that is only measured, by device id.

    Without heat pumps: they run by the weather, not in cycles or by habit.
    """
    return {
        device.id: device.role_overrides["power"].entity_id
        for device in devices
        if "appliance" in (capabilities := profiles[device.profile]["capabilities"])
        and "heat_pump" not in capabilities
        and "power" in device.role_overrides
        and device.role_overrides["power"].entity_id
    }


def watts_of(state: dict[str, Any] | None) -> float | None:
    """The power (W) an entity shows now."""
    if state is None or state["state"] in UNAVAILABLE_STATES:
        return None
    try:
        return float(state["state"]) * UNIT_FACTORS.get(state["attributes"].get("unit_of_measurement"), ("W", 1))[1]
    except ValueError:
        return None


@dataclass(kw_only=True)
class Running:
    """The measured consumers running now: their power (W) and what they are expected to take per slot from now on."""

    now_w: float
    ahead_w: list[float]


class Appliances:
    """What is learned about the consumers that are only measured, and which of them run now."""

    def __init__(self, client: HAClient, measured: Callable[[], dict[str, str]]) -> None:
        """Measured: the power sensors by device id, as configured now."""
        self._client = client
        self._measured = measured
        self._at: datetime | None = None
        self._entities: dict[str, str] = {}
        self._learned: dict[str, tuple[ApplianceUsage | None, ApplianceRun | None]] = {}
        self._recent: dict[str, deque[float]] = {}

    async def learn(self, tz: tzinfo) -> dict[str, tuple[ApplianceUsage | None, ApplianceRun | None]]:
        """Usage and typical run by device id; from Home Assistant at most every few hours."""
        entities, now = self._measured(), datetime.now(UTC)
        if self._at is None or entities != self._entities or now - self._at > LEARNED_TTL:
            learned = {
                device_id: (await learn_usage(self._client, entity_id, tz), await learn_run(self._client, entity_id))
                for device_id, entity_id in entities.items()
            }
            self._at, self._entities, self._learned = now, entities, learned
        return self._learned

    def measures(self, device_id: str) -> bool:
        """Whether it is a consumer that is only measured."""
        return device_id in self._measured()

    def run(self, device_id: str) -> ApplianceRun | None:
        """Its typical run as learned last."""
        return self._learned.get(device_id, (None, None))[1]

    def observe(self, states: dict[str, dict[str, Any]]) -> None:
        """Take the powers of this minute."""
        entities = self._measured()
        for device_id in self._recent.keys() - entities.keys():
            del self._recent[device_id]
        for device_id, entity_id in entities.items():
            if (watts := watts_of(states.get(entity_id))) is None:
                self._recent.pop(device_id, None)
            else:
                self._recent.setdefault(device_id, deque(maxlen=RECENT_SAMPLES)).append(max(watts, 0.0))

    def power(self, device_id: str) -> float | None:
        """Its power (W) now; None: not known."""
        recent = self._recent.get(device_id)
        return recent[-1] if recent else None

    async def running(self, now: datetime) -> Running | None:
        """What the running ones still take, where their runs resemble each other; None if none of them runs."""
        running = {
            device_id: (run, sum(recent) / len(recent))
            for device_id, recent in self._recent.items()
            if recent[-1] >= RUNNING_W and (run := self.run(device_id)) is not None and run.followed
        }
        if not running:
            return None
        entities = self._measured()
        means = await _means(self._client, [entities[device_id] for device_id in running], now - RUN_MAX, now, "5minute")
        per_slot = round(SLOT / RUN_STEP)
        result = Running(now_w=0.0, ahead_w=[0.0] * round(REST_AHEAD / SLOT))
        for device_id, (run, watts) in running.items():
            elapsed = round(running_for(means[entities[device_id]], now) / RUN_STEP)
            if (rest := _rest(run.shapes, elapsed, len(result.ahead_w) * per_slot)) is None:
                # Longer than any before: nothing known about it
                continue
            result.now_w += watts
            for index in range(len(result.ahead_w)):
                result.ahead_w[index] += sum(rest[index * per_slot : (index + 1) * per_slot]) / per_slot
        return result if result.now_w else None


def appliance_states(
    config: SunflowConfig, appliances: Appliances, slots: list[Any], now: datetime, loads: OneTimeLoads | None
) -> list[dict[str, Any]]:
    """The appliances the user starts or lets Sunflow start: when a run costs least, and the run asked for."""
    planned = {load["device_id"]: load for load in loads.as_list() if load["device_id"]} if loads is not None else {}
    result = []
    for device in config.devices:
        if not appliances.measures(device.id) or not (device.start_hint or device.start_entity):
            continue
        run = appliances.run(device.id)
        result.append(
            {
                "id": device.id,
                "name": device.name,
                "startable": device.start_entity is not None,
                "run": run.as_dict() if run else None,
                "start": start_hint(run, slots, now, appliances.power(device.id)) if run and slots else None,
                "planned": planned.get(device.id),
            }
        )
    return result


async def learn_usage(client: HAClient, entity_id: str, tz: tzinfo) -> ApplianceUsage | None:
    """Usage over the last weeks from the statistics of the power sensor."""
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    means = await _means(client, [entity_id], end - timedelta(days=HISTORY_DAYS), end, "hour")
    return usage_from(means[entity_id], tz)
