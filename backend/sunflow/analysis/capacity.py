"""The battery's usable capacity as the measurements show it, month by month (state of health).

Where the battery charges (or discharges) without a break over a wide range of its state of charge,
the energy counted per percent tells its size. Charging counts the energy before the losses, so
it shows more than the capacity; discharging counts it after them, so less:

    charge:    E_c / dSoC = C / eta        discharge:  E_d / dSoC = C * eta

With the same efficiency both ways their geometric mean is the capacity, whatever the efficiency:
C = sqrt((E_c / dSoC_c) * (E_d / dSoC_d)). The standby draw is taken out before: it weighs far more
on a slow discharge than on a fast charge and would make the battery look smaller. Per month the
medians of its runs give one value; with the capacity set for the battery, its share is the state
of health. Planning takes what several months agree on (planning/battery_measured.py).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import math
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from sunflow.ha import HAClient

# A run must move the state of charge this far (percentage points) to tell the size, without its first and last hour
MIN_SWEEP_PCT = 30.0
# In a run, energy the other way may be at most this share of the run's own
MAX_COUNTER_SHARE = 0.03
# The state of charge must keep moving: an hour standing still ends the run
MIN_STEP_PCT = 0.5
# And by being charged or discharged: an hour drifting down by the standby draw alone ends it too
MIN_HOUR_WH = 100.0
# Runs it takes in each direction for a month's value
MIN_RUNS = 2
# How far back the long-term statistics are asked for
HISTORY_DAYS = 730


@dataclass(frozen=True, kw_only=True)
class Run:
    """One charge or discharge without a break: its direction, start, energy and SoC change."""

    charging: bool
    start: datetime
    energy_wh: float
    soc_pct: float
    hours: float = 0.0

    def per_percent(self, standby_w: float = 0.0) -> float:
        """Energy per percentage point (Wh), without what the battery drew itself meanwhile."""
        own = standby_w * self.hours
        return max(self.energy_wh - own if self.charging else self.energy_wh + own, 0.0) / self.soc_pct


@dataclass(frozen=True, kw_only=True)
class MonthCapacity:
    """A month's estimate: usable capacity, efficiency one way, and what it rests on."""

    month: str
    capacity_wh: float
    efficiency: float
    charge_runs: int
    discharge_runs: int
    # The capacity set for the battery, and the estimate's share of it
    set_wh: float
    health_pct: float


def runs(hours: list[tuple[datetime, float, float, float]]) -> list[Run]:
    """Runs of charging or discharging without a break, from hourly (start, charged Wh, discharged Wh, mean SoC %).

    The SoC is the mean of each hour, so a run reaches from the middle of its first hour to the middle
    of its last: of the hours at both ends half the energy counts. The hours in which charging starts
    and stops are left out, as their energy is not spread evenly over them.
    """
    result: list[Run] = []
    i = 0
    while i < len(hours) - 1:
        rising = hours[i + 1][3] > hours[i][3]
        j = i
        while (
            j + 1 < len(hours)
            and hours[j + 1][0] - hours[j][0] == timedelta(hours=1)
            and (hours[j + 1][3] - hours[j][3] if rising else hours[j][3] - hours[j + 1][3]) >= MIN_STEP_PCT
            and (hours[j + 1][1] if rising else hours[j + 1][2]) >= MIN_HOUR_WH
        ):
            j += 1
        # The first and the last hour charging (or discharging) start or stop within the hour: their energy
        # is not spread evenly, so their mean SoC is not at their middle. The run is taken between the
        # hours next to them
        own_of = (lambda h: h[1]) if rising else (lambda h: h[2])
        first = next((k for k in range(i, j + 1) if own_of(hours[k]) >= MIN_HOUR_WH), j) + 1
        end = j - 1
        if end > first:
            part = hours[first : end + 1]
            weights = [0.5, *[1.0] * (len(part) - 2), 0.5]
            own = sum(w * (h[1] if rising else h[2]) for w, h in zip(weights, part, strict=True))
            other = sum(w * (h[2] if rising else h[1]) for w, h in zip(weights, part, strict=True))
            moved = abs(part[-1][3] - part[0][3])
            if moved >= MIN_SWEEP_PCT and own > 0 and other <= MAX_COUNTER_SHARE * own:
                result.append(Run(charging=rising, start=part[0][0], energy_wh=own, soc_pct=moved, hours=sum(weights)))
        i = max(j, i + 1)
    return result


def by_month(found: list[Run], set_wh: float, tz: ZoneInfo, standby_w: float = 0.0) -> list[MonthCapacity]:
    """Per month with enough runs each way: the capacity from the geometric mean of both directions."""
    months: dict[str, list[Run]] = {}
    for run in found:
        months.setdefault(run.start.astimezone(tz).strftime("%Y-%m"), []).append(run)
    result = []
    for month, part in sorted(months.items()):
        charge = [run.per_percent(standby_w) for run in part if run.charging]
        discharge = [run.per_percent(standby_w) for run in part if not run.charging]
        if len(charge) < MIN_RUNS or len(discharge) < MIN_RUNS:
            continue
        up, down = median(charge), median(discharge)
        if up <= 0:
            continue
        capacity = math.sqrt(up * down) * 100
        result.append(
            MonthCapacity(
                month=month,
                capacity_wh=round(capacity),
                efficiency=round(math.sqrt(down / up), 3),
                charge_runs=len(charge),
                discharge_runs=len(discharge),
                set_wh=set_wh,
                health_pct=round(capacity / set_wh * 100, 1) if set_wh > 0 else 0.0,
            )
        )
    return result


async def capacity_history(
    client: HAClient, charge_id: str, discharge_id: str, soc_id: str, set_wh: float, tz: ZoneInfo,
    standby_w: float = 0.0, days: int = HISTORY_DAYS,
) -> dict[str, Any]:
    """The battery's usable capacity month by month from its energy counters and SoC (long-term statistics)."""
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=(end - timedelta(days=days)).isoformat(),
        end_time=end.isoformat(),
        statistic_ids=[charge_id, discharge_id, soc_id],
        period="hour",
        types=["change", "mean"],
        units={"energy": "Wh"},
    )

    def by_hour(rows: list[dict[str, Any]], key: str) -> dict[float, float]:
        return {row["start"]: row[key] for row in rows if row.get(key) is not None}

    charged = by_hour(result.get(charge_id, []), "change")
    discharged = by_hour(result.get(discharge_id, []), "change")
    soc = by_hour(result.get(soc_id, []), "mean")
    hours = [
        (datetime.fromtimestamp(start / 1000, UTC), max(charged[start], 0.0), max(discharged[start], 0.0), soc[start])
        for start in sorted(soc)
        if start in charged and start in discharged
    ]
    found = runs(hours)
    return {
        "set_wh": set_wh,
        "standby_w": standby_w,
        "hours": len(hours),
        "charge_runs": sum(run.charging for run in found),
        "discharge_runs": sum(not run.charging for run in found),
        "months": [month.__dict__ for month in by_month(found, set_wh, tz, standby_w)],
        "min_sweep_pct": MIN_SWEEP_PCT,
    }
