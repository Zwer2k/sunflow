"""Household load forecast from Home Assistant long-term statistics.

First version without ML: the mean load per hour of day, preferring the
same day type (weekday / weekend), falling back to all days and finally to
a constant when there is too little history.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from itertools import groupby
from statistics import fmean
from typing import Any

from sunflow.devices.state_history import state_means
from sunflow.ha import HAClient

from .day_context import NOTHING, DayContext

HISTORY_DAYS = 28
# From this much history (hours) the daily consumption setting no longer scales the forecast
OWN_HISTORY_HOURS = 7 * 24
MIN_SAMPLES = 2
DEFAULT_LOAD_W = 400.0
SLOT = timedelta(minutes=15)


@dataclass(frozen=True, kw_only=True)
class LoadPoint:
    """Expected average household load for an interval, in W."""

    start: datetime
    end: datetime
    power: float


@dataclass(kw_only=True)
class LoadForecast:
    """Forecast plus how much history it is based on."""

    points: list[LoadPoint]
    history_hours: int
    quality: str  # "day_type", "all_days", "mixed" or "default"
    excluded_hours: int = 0
    scaled_to_kwh: float | None = None
    separated_hours: int = 0
    # Mean daily base load of the history (large loads left out), as a suggestion
    history_daily_kwh: float | None = None
    # How far a day's consumption strays from its day type's mean (standard deviation / mean)
    daily_spread: float | None = None


# Statistics that end longer ago than this are continued from the states
STATISTICS_STALE = timedelta(hours=3)


# A power above this in W that keeps one value over whole hours is a device that no longer delivers
STANDING_MIN_W = 30.0
STANDING_HOURS = 2


def without_standing(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hourly statistics (mean, min, max) without runs of hours in which the value never changed."""

    def value(row: dict[str, Any]) -> float | None:
        low, high = row.get("min"), row.get("max")
        return low if low is not None and low == high and abs(low) >= STANDING_MIN_W else None

    kept: list[dict[str, Any]] = []
    for standing, group in groupby(rows, key=value):
        run = list(group)
        if standing is None or len(run) < STANDING_HOURS:
            kept += run
    return kept


async def fetch_hourly_means(
    client: HAClient, statistic_id: str, now: datetime, days: int = HISTORY_DAYS, kind: str = "mean",
    moving: bool = False,
) -> list[tuple[datetime, float]]:
    """Return (hour start, mean W) from the recorder's hourly statistics, else from the recorded states.

    kind: "max" for the highest value of each hour from the statistics instead of the mean.
    moving: the sensor measures a power that never stands still: hours in which it did are left out.
    """
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=(now - timedelta(days=days)).isoformat(),
        statistic_ids=[statistic_id],
        period="hour",
        types=[kind, "min", "max"] if moving else [kind],
        units={"power": "W"},
    )
    rows = []
    recorded = result.get(statistic_id, [])
    for row in without_standing(recorded) if moving else recorded:
        if row.get(kind) is None:
            continue
        rows.append((datetime.fromtimestamp(row["start"] / 1000, UTC), float(row[kind])))
    start = (now - timedelta(days=days)).replace(minute=0, second=0, microsecond=0)
    if not rows:
        # A sensor without statistics (no state_class): its states are kept for the purge period
        return await state_means(client, statistic_id, start, now, timedelta(hours=1))
    last = rows[-1][0]
    if kind == "mean" and now - last > STATISTICS_STALE:
        # The statistics ended while the sensor goes on (e.g. a unit the recorder lost): its states continue
        rows += [(moment, value) for moment, value in await state_means(client, statistic_id, last + timedelta(hours=1), now, timedelta(hours=1)) if value is not None]
    return rows


def combined(histories: list[tuple[list[tuple[datetime, float]], float]]) -> list[tuple[datetime, float]]:
    """A load from several statistics (e.g. PV + grid - battery), each with its factor, hour by hour.

    Only hours all of them have: a part alone is no load.
    """
    if not histories:
        return []
    by_hour = [dict(history) for history, _ in histories]
    hours = sorted(set.intersection(*(set(h) for h in by_hour)))
    return [(hour, max(sum(h[hour] * factor for h, (_, factor) in zip(by_hour, histories, strict=True)), 0.0)) for hour in hours]


def subtract_loads(
    history: list[tuple[datetime, float]], loads: list[list[tuple[datetime, float]]]
) -> tuple[list[tuple[datetime, float]], int]:
    """Subtract separately measured loads (e.g. evcc loadpoints) hour by hour.

    Returns the base load history and how many hours were separated; hours
    without data of the separate loads stay unchanged.
    """
    by_hour: dict[datetime, float] = {}
    for series in loads:
        for moment, power in series:
            by_hour[moment] = by_hour.get(moment, 0.0) + power
    base = []
    separated = 0
    for moment, power in history:
        if moment in by_hour:
            base.append((moment, max(power - by_hour[moment], 0.0)))
            separated += 1
        else:
            base.append((moment, power))
    return base, separated


def unmeasured_consumers(
    measured: list[tuple[datetime, float]], loads: list[list[tuple[datetime, float]]]
) -> list[tuple[datetime, float]]:
    """Consumer power per hour that Sunflow measured but Home Assistant's statistics lack.

    measured: hourly means of all consumers from Sunflow's own samples; a sensor
    excluded from the recorder (e.g. a chatty wallbox) has no statistics.
    """
    by_hour: dict[datetime, float] = {}
    for series in loads:
        for moment, power in series:
            by_hour[moment] = by_hour.get(moment, 0.0) + power
    return [(moment, power - by_hour.get(moment, 0.0)) for moment, power in measured if power > by_hour.get(moment, 0.0)]


def _day_type(moment: datetime, context: DayContext) -> str:
    return "weekend" if context.free(moment) else "weekday"


# Typical household day (share of daily energy per local hour, sums to 1);
# used for hours without history, scaled to the configured daily consumption
TYPICAL_DAY = (
    0.025, 0.025, 0.025, 0.025, 0.025, 0.025, 0.035, 0.045, 0.045, 0.04, 0.04, 0.045,
    0.05, 0.045, 0.04, 0.04, 0.045, 0.055, 0.065, 0.065, 0.06, 0.055, 0.045, 0.035,
)


def daily_spread(history: list[tuple[datetime, float]], tz: tzinfo) -> float | None:
    """Relative standard deviation of whole days' consumption around their day type's mean."""
    days: dict[Any, list[float]] = {}
    for moment, mean in history:
        days.setdefault(moment.astimezone(tz).date(), []).append(mean)
    totals: dict[str, list[float]] = {}
    for day, values in days.items():
        if len(values) >= 22:
            totals.setdefault("weekend" if day.weekday() >= 5 else "weekday", []).append(fmean(values) * 24)
    deviations = [total / fmean(group) - 1 for group in totals.values() if len(group) >= 3 for total in group]
    if len(deviations) < 7:
        return None
    return (sum(x * x for x in deviations) / len(deviations)) ** 0.5


def build_load_forecast(
    history: list[tuple[datetime, float]],
    start: datetime,
    hours: int,
    tz: tzinfo,
    default: float = DEFAULT_LOAD_W,
    large_load_w: float | None = None,
    daily_kwh: float | None = None,
    context: DayContext = NOTHING,
) -> LoadForecast:
    """Forecast the load per 15 minutes from hourly means in local time.

    Hours above large_load_w (e.g. EV charging) are left out: one-off large
    loads would otherwise repeat every day. With daily_kwh the daily shape is
    scaled to that total. Hours nobody was at home (context) are no example for the others.
    """
    history = [(m, v) for m, v in history if not context.is_away(m)]
    kept = [(m, v) for m, v in history if large_load_w is None or v <= large_load_w]
    by_type: dict[tuple[str, int], list[float]] = {}
    by_hour: dict[int, list[float]] = {}
    for moment, mean in kept:
        local = moment.astimezone(tz)
        by_type.setdefault((_day_type(local, context), local.hour), []).append(mean)
        by_hour.setdefault(local.hour, []).append(mean)
    overall = fmean(v for _, v in kept) if kept else None
    typical_w = (daily_kwh * 1000 if daily_kwh else default * 24)

    def hour_value(local: datetime) -> tuple[float, str]:
        same_type = by_type.get((_day_type(local, context), local.hour), [])
        same_hour = by_hour.get(local.hour, [])
        if len(same_type) >= MIN_SAMPLES:
            return fmean(same_type), "day_type"
        if same_hour:
            return fmean(same_hour), "all_days"
        if overall is not None:
            return overall, "all_days"
        return typical_w * TYPICAL_DAY[local.hour], "default"

    factors: dict[Any, float] = {}
    # The daily consumption setting is a start value: with a week of history the
    # measured hourly means stand on their own
    scale = bool(daily_kwh) and len(kept) < OWN_HISTORY_HOURS

    def factor(local: datetime) -> float:
        """Scale each calendar day on its own so it adds up to daily_kwh (day types differ)."""
        if not scale:
            return 1.0
        day = local.date()
        if day not in factors:
            midnight = datetime(day.year, day.month, day.day, tzinfo=tz)
            day_wh = sum(hour_value((midnight + timedelta(hours=h)).astimezone(tz))[0] for h in range(24))
            factors[day] = daily_kwh * 1000 / day_wh if day_wh > 0 else 1.0
        return factors[day]

    used: set[str] = set()
    points = []
    moment = start.astimezone(UTC)
    for _ in range(hours * 4):
        local = moment.astimezone(tz)
        power, kind = hour_value(local)
        used.add(kind)
        points.append(
            LoadPoint(start=local, end=(moment + SLOT).astimezone(tz), power=power * factor(local))
        )
        moment += SLOT

    quality = used.pop() if len(used) == 1 else "mixed"
    return LoadForecast(
        points=points,
        history_hours=len(history),
        quality=quality,
        excluded_hours=len(history) - len(kept),
        scaled_to_kwh=daily_kwh if scale else None,
        history_daily_kwh=fmean(v for _, v in kept) * 24 / 1000 if len(kept) >= OWN_HISTORY_HOURS else None,
        daily_spread=daily_spread(kept, tz),
    )
