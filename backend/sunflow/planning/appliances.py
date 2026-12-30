"""Learn when and how much consumers that are only measured run (stove, washing machine …).

From the hourly means of the power sensor (long-term statistics): energy per day, on how
many days the consumer runs, and its usual hours on workdays and at the weekend; the load
model learns the base load apart from them. From the 5 minute means: a typical run, for a
hint when to start one cheaply. Sunflow never switches these consumers.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from statistics import median
from typing import Any

from sunflow.ha import HAClient

from .one_time import OneTimeLoad, best_start, run_cost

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
            runs.append((energy, end - begin))
    if len(runs) < MIN_RUNS:
        return None
    return ApplianceRun(
        runs=len(runs),
        energy_wh=median(energy for energy, _ in runs),
        duration=median(duration for _, duration in runs),
    )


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


async def learn_usage(client: HAClient, entity_id: str, tz: tzinfo) -> ApplianceUsage | None:
    """Usage over the last weeks from the statistics of the power sensor."""
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    means = await _means(client, [entity_id], end - timedelta(days=HISTORY_DAYS), end, "hour")
    return usage_from(means[entity_id], tz)
