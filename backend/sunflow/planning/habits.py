"""Habits learned from the history: when the car usually leaves and comes back.

From the "connected" history of a loadpoint, charging sessions (plug in until
unplug) are found. Departures scatter, and a car that leaves before it is charged is
worse than one charged a little early: planned is with the time by which it has left
on at most one day in five (EARLY_SHARE), per day type (workday / weekend) and from
sessions that lasted long enough to be a real stay. The typical arrival is the median
plug-in time of those stays.
"""

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from statistics import median
from typing import Any

from sunflow.devices.vehicle_values import means_plugged
from sunflow.ha import HAClient

MIN_SESSIONS = 3
# An expected arrival plans charging for a car that is not there yet: more evidence
MIN_ARRIVALS = 5
# Shorter stays are re-plugging or a quick top-up, not a parking period
MIN_STAY = timedelta(hours=2)
HISTORY_DAYS = 28
# Share of the days on which the car may leave before the planned departure
EARLY_SHARE = 0.2


@dataclass(frozen=True, kw_only=True)
class Departure:
    """Time (local) by which the car has rarely left yet, per day type; None without enough sessions."""

    workday: time | None
    weekend: time | None
    sessions: int
    # Typical plug-in time of a stay (local); None without enough of them
    arrival_workday: time | None = None
    arrival_weekend: time | None = None
    # The sensor it was learned from, and its states meaning plugged in / at home (None: the usual ones)
    entity_id: str | None = None
    on_states: list[str] | None = None
    off_states: list[str] | None = None

    def next_arrival(self, moment: datetime, tz: tzinfo) -> datetime | None:
        """The next typical arrival after moment."""
        return _next_typical(moment, tz, self.arrival_workday, self.arrival_weekend)

    def next_after(self, moment: datetime, tz: tzinfo, days_off: frozenset[date] = frozenset()) -> datetime | None:
        """The next departure to be ready for after moment; a day off counts as a weekend."""
        return _next_typical(moment, tz, self.workday, self.weekend, days_off)


def _next_typical(
    moment: datetime, tz: tzinfo, workday: time | None, weekend: time | None, days_off: frozenset[date] = frozenset()
) -> datetime | None:
    local = moment.astimezone(tz)
    for offset in range(8):
        day: date = (local + timedelta(days=offset)).date()
        typical = weekend if day.weekday() >= 5 or day in days_off else workday
        if typical is None:
            continue
        candidate = datetime.combine(day, typical, tzinfo=tz)
        if candidate > local:
            return candidate
    return None


def departures_from(
    states: list[dict[str, Any]], tz: tzinfo, on_states: list[str] | None = None, off_states: list[str] | None = None
) -> Departure:
    """Learn from minimal history states ({"s": "on"/"home"/..., "lu": timestamp})."""
    unplug: dict[str, list[int]] = {"workday": [], "weekend": []}
    plug_in: dict[str, list[int]] = {"workday": [], "weekend": []}
    plugged_at: datetime | None = None
    for row in states:
        moment = datetime.fromtimestamp(row.get("lu") or row.get("lc") or 0, UTC).astimezone(tz)
        state = str(row.get("s", "")).lower()
        if state not in ("unknown", "unavailable", "") and means_plugged(state, on_states, off_states):
            plugged_at = plugged_at or moment
        elif state not in ("unknown", "unavailable", "") and plugged_at is not None:
            if moment - plugged_at >= MIN_STAY:
                kind = "weekend" if moment.weekday() >= 5 else "workday"
                unplug[kind].append(moment.hour * 60 + moment.minute)
                arrived = "weekend" if plugged_at.weekday() >= 5 else "workday"
                plug_in[arrived].append(plugged_at.hour * 60 + plugged_at.minute)
            plugged_at = None

    def ready_by(minutes: list[int]) -> time | None:
        if len(minutes) < MIN_SESSIONS:
            return None
        value = sorted(minutes)[int(EARLY_SHARE * len(minutes))]
        return time(value // 60, value % 60)

    def typical(minutes: list[int]) -> time | None:
        if len(minutes) < MIN_ARRIVALS:
            return None
        value = int(median(minutes))
        return time(value // 60, value % 60)

    return Departure(
        workday=ready_by(unplug["workday"]),
        weekend=ready_by(unplug["weekend"]),
        sessions=len(unplug["workday"]) + len(unplug["weekend"]),
        arrival_workday=typical(plug_in["workday"]),
        arrival_weekend=typical(plug_in["weekend"]),
    )


async def learn_departure(
    client: HAClient, entity_id: str, tz: tzinfo, on_states: list[str] | None = None, off_states: list[str] | None = None
) -> Departure:
    """Typical departure from the recorder history of the connected sensor."""
    end = datetime.now(UTC)
    result = await client.command(
        "history/history_during_period",
        start_time=(end - timedelta(days=HISTORY_DAYS)).isoformat(),
        end_time=end.isoformat(),
        entity_ids=[entity_id],
        minimal_response=True,
        no_attributes=True,
    )
    departure = departures_from(result.get(entity_id, []), tz, on_states, off_states)
    return replace(departure, entity_id=entity_id, on_states=on_states, off_states=off_states)


# A consumer counts as running above this power (standby of smart plugs stays below)
RUNNING_ABOVE_W = 20.0
# Five minute statistics are kept 10 days by default
CONSUMER_DAYS = 10
MIN_CONSUMER_DAYS = 3


@dataclass(frozen=True, kw_only=True)
class ConsumerUsage:
    """What a switchable consumer with a power sensor typically needs."""

    daily_wh: float
    running_w: float | None
    days: int


def usage_from(means: list[tuple[datetime, float]]) -> ConsumerUsage | None:
    """From five minute power means (W); None with less than MIN_CONSUMER_DAYS days."""
    days = len({moment.date() for moment, _ in means})
    if days < MIN_CONSUMER_DAYS:
        return None
    energy_wh = sum(max(power, 0.0) for _, power in means) * 5 / 60
    running = sorted(power for _, power in means if power > RUNNING_ABOVE_W)
    # A high quantile: the power when it runs, not the average with switching on and off
    running_w = running[int(0.9 * (len(running) - 1))] if running else None
    return ConsumerUsage(daily_wh=energy_wh / _covered_days(means, timedelta(minutes=5)), running_w=running_w, days=days)


def _covered_days(values: list[tuple[datetime, float]], step: timedelta) -> float:
    """The time the values span in days: a window ending in the afternoon touches one calendar date more than it covers."""
    moments = [moment for moment, _ in values]
    return max((max(moments) - min(moments) + step) / timedelta(days=1), 1.0)


def usage_from_energy(changes: list[tuple[datetime, float]]) -> ConsumerUsage | None:
    """From hourly energy counter changes (Wh); the running power stays unknown."""
    days = len({moment.date() for moment, _ in changes})
    if days < MIN_CONSUMER_DAYS:
        return None
    daily_wh = sum(max(c, 0.0) for _, c in changes) / _covered_days(changes, timedelta(hours=1))
    return ConsumerUsage(daily_wh=daily_wh, running_w=None, days=days)


async def learn_usage_from_energy(client: HAClient, entity_id: str) -> ConsumerUsage | None:
    """Typical daily energy from an energy counter, for consumers without a power sensor."""
    end = datetime.now(UTC)
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=(end - timedelta(days=CONSUMER_DAYS)).isoformat(),
        end_time=end.isoformat(),
        statistic_ids=[entity_id],
        period="hour",
        types=["change"],
        units={"energy": "Wh"},
    )
    changes = [
        (datetime.fromtimestamp(row["start"] / 1000, UTC), row["change"])
        for row in result.get(entity_id, [])
        if row.get("change") is not None
    ]
    return usage_from_energy(changes)


async def learn_usage(client: HAClient, entity_id: str) -> ConsumerUsage | None:
    """Typical daily energy and running power from the power sensor's statistics."""
    end = datetime.now(UTC)
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=(end - timedelta(days=CONSUMER_DAYS)).isoformat(),
        end_time=end.isoformat(),
        statistic_ids=[entity_id],
        period="5minute",
        types=["mean"],
        units={"power": "W"},
    )
    means = [
        (datetime.fromtimestamp(row["start"] / 1000, UTC), row["mean"])
        for row in result.get(entity_id, [])
        if row.get("mean") is not None
    ]
    return usage_from(means)
