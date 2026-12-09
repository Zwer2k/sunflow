"""Snow on the modules: when it falls, when it goes, and the PV a covered plane still delivers.

Snow is no soiling: it comes with a snowfall and goes within hours when it thaws or the plane
delivers again. Sunflow follows it hour by hour and per plane, over the last hours (the weather
entity's recorded state, the measured power) and ahead (the weather forecast):

- it falls when the weather says snow in frost (ahead: from SNOW_MIN_MM of precipitation on), or
  when the planes with enough forecast (at least two) deliver next to nothing in frost;
- it goes for all planes with thaw (MELT_HOURS at MELT_C or more, or rain above freezing), and
  for one plane as soon as it delivers a fair share of its forecast again (sun, wind, sliding off).

While a plane is covered the plan expects SNOW_SHARE of its PV.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
import json
from typing import Any

from sunflow.ha import HAClient

# Weather conditions (Home Assistant) in which snow falls
SNOWING = ("snowy", "snowy-rainy")
RAINING = ("rainy", "pouring")
# At or below this the snow stays on the modules
FROST_C = 1.0
# A forecast snowfall counts from this much precipitation (mm water, about as many cm of snow)
SNOW_MIN_MM = 0.5
# A recorded snowy hour without an amount: two of them make a snowfall (a short flurry does not)
UNKNOWN_MM = 0.25
# Thaw: this many hours in a row at this temperature or above, or this many hours of rain above freezing
MELT_C = 3.0
MELT_HOURS = 3
RAIN_MELT_HOURS = 2
# Measured: a plane with this much raw forecast tells something; below the first share of it the
# plane is covered (all planes, frost, hours in a row), from the second on it is clear again
# (in December mornings the raw forecast per plane is often only 100 to 200 W)
MIN_FORECAST_W = 80.0
# At least this many planes must tell (one plane in the morning shade is no snow)
MIN_TELLING = 2
COVERED_SHARE = 0.1
COVERED_HOURS = 2
# (grey winter days without snow measured 20 to 40 % of the raw forecast, covered hours up to 12 %)
CLEAR_SHARE = 0.2
# PV of a covered plane as a share of what it would deliver
SNOW_SHARE = 0.05
HOUR = timedelta(hours=1)


@dataclass(frozen=True, kw_only=True)
class Hour:
    """The weather of one hour and, for past hours, per plane key the measured and raw forecast power (W)."""

    start: datetime
    condition: str | None = None
    temperature: float | None = None
    # mm; None where unknown (the recorded past): a snowy hour then counts UNKNOWN_MM
    precipitation: float | None = None
    measured: dict[str, tuple[float, float]] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class Snow:
    """Per hour the planes covered with snow, and why the snow came."""

    covered: dict[datetime, frozenset[str]]
    # The latest snowfall: "weather" (recorded or forecast) or "measured"
    cause: dict[datetime, str]

    def at(self, moment: datetime) -> frozenset[str]:
        """The planes covered in the hour of moment."""
        return self.covered.get(moment.replace(minute=0, second=0, microsecond=0), frozenset())

    def status(self, now: datetime, names: dict[str, str]) -> dict[str, Any] | None:
        """For the API: the planes covered now, since when, why, and until when it is expected to last."""
        current = self.at(now)
        hours = sorted(self.covered)
        hour = now.replace(minute=0, second=0, microsecond=0)
        if not current:
            ahead = next((h for h in hours if h > hour and self.covered[h]), None)
            return None if ahead is None else {"planes": [], "from": ahead.isoformat(), "until": _until(self, hours, ahead)}
        since = hour
        for h in reversed([h for h in hours if h < hour]):
            if not self.covered[h]:
                break
            since = h
        return {
            "planes": sorted(names.get(key, key) for key in current),
            "since": since.isoformat(),
            "until": _until(self, hours, hour),
            "cause": self.cause.get(hour),
        }


def _until(snow: Snow, hours: list[datetime], start: datetime) -> str | None:
    """The first hour from start on without snow; None when it lasts beyond the known hours."""
    end = next((h for h in hours if h > start and not snow.covered[h]), None)
    return end.isoformat() if end is not None else None


def follow(hours: Iterable[Hour], planes: Iterable[str]) -> Snow:
    """Snow per hour over the given hours (past and ahead, in time order) for the planes."""
    planes = frozenset(planes)
    covered: frozenset[str] = frozenset()
    cause: str | None = None
    fallen = warm = rain = low = 0.0
    result: dict[datetime, frozenset[str]] = {}
    causes: dict[datetime, str] = {}
    for hour in sorted(hours, key=lambda h: h.start):
        frost = hour.temperature is not None and hour.temperature <= FROST_C
        # Thaw first: snow falling into it does not stay
        warm = warm + 1 if hour.temperature is not None and hour.temperature >= MELT_C else 0
        rain = rain + 1 if hour.condition in RAINING and hour.temperature is not None and hour.temperature > FROST_C else 0
        if warm >= MELT_HOURS or rain >= RAIN_MELT_HOURS:
            covered, fallen = frozenset(), 0.0
        if hour.condition in SNOWING and (hour.temperature is None or frost):
            fallen += UNKNOWN_MM if hour.precipitation is None else hour.precipitation
            if fallen >= SNOW_MIN_MM:
                covered, cause = planes, "weather"
        telling = {key: value for key, value in hour.measured.items() if key in planes and value[1] >= MIN_FORECAST_W}
        low = low + 1 if frost and len(telling) >= min(MIN_TELLING, len(planes)) and all(
            actual < COVERED_SHARE * forecast for actual, forecast in telling.values()
        ) else 0
        if low >= COVERED_HOURS and covered != planes:
            covered, cause = planes, "measured"
        covered = covered - {key for key, (actual, forecast) in telling.items() if actual >= CLEAR_SHARE * forecast}
        result[hour.start] = covered
        if covered and cause is not None:
            causes[hour.start] = cause
    return Snow(covered=result, cause=causes)


def recorded_hours(
    rows: list[dict[str, Any]], strings: dict[str, list[str]], conditions: dict[datetime, str]
) -> list[Hour]:
    """Past hours from recorded slots: temperature, the weather's state and per plane measured and raw forecast.

    strings: the measured strings of each plane; conditions: the weather entity's state per hour.
    """
    by_hour: dict[datetime, list[dict[str, Any]]] = {}
    for row in rows:
        start = row["start"] if isinstance(row["start"], datetime) else datetime.fromisoformat(row["start"])
        by_hour.setdefault(start.replace(minute=0, second=0, microsecond=0), []).append(row)
    hours = []
    for start, slots in sorted(by_hour.items()):
        temperatures = [r["weather_temp"] for r in slots if r.get("weather_temp") is not None]
        measured = {}
        for plane, keys in strings.items():
            pairs = [
                (sum(_strings(r).get(key, 0.0) for key in keys), _planes(r).get(plane))
                for r in slots
                if r.get("actual_strings") and any(key in _strings(r) for key in keys)
            ]
            pairs = [(actual, forecast) for actual, forecast in pairs if forecast is not None]
            if pairs:
                measured[plane] = (sum(a for a, _ in pairs) / len(pairs), sum(f for _, f in pairs) / len(pairs))
        hours.append(
            Hour(
                start=start,
                condition=conditions.get(start),
                temperature=sum(temperatures) / len(temperatures) if temperatures else None,
                measured=measured,
            )
        )
    return hours


def _strings(row: dict[str, Any]) -> dict[str, float]:
    value = row.get("actual_strings")
    return (json.loads(value) if isinstance(value, str) else value) or {}


def _planes(row: dict[str, Any]) -> dict[str, float]:
    value = row.get("plane_forecasts")
    return (json.loads(value) if isinstance(value, str) else value) or {}


def forecast_hours(starts: list[datetime], weather: dict[str, list[Any]]) -> list[Hour]:
    """Hours ahead from the weather forecast per slot (the first slot of each hour)."""
    hours: dict[datetime, Hour] = {}
    for index, start in enumerate(starts):
        hour = start.replace(minute=0, second=0, microsecond=0)
        if hour not in hours:
            hours[hour] = Hour(
                start=hour,
                condition=weather.get("condition", [None] * len(starts))[index],
                temperature=weather.get("temperature", [None] * len(starts))[index],
                precipitation=weather.get("precipitation", [None] * len(starts))[index],
            )
    return list(hours.values())


def frost_days(rows: list[dict[str, Any]], tz: tzinfo) -> set[date]:
    """Local days with frost while the sun was up: snow or rime on the modules, no soiling."""
    days = set()
    for row in rows:
        if (row.get("forecast_pv_w") or 0.0) > 0 and row.get("weather_temp") is not None and row["weather_temp"] <= FROST_C:
            start = row["start"] if isinstance(row["start"], datetime) else datetime.fromisoformat(row["start"])
            days.add(start.astimezone(tz).date())
    return days


async def recorded_conditions(client: HAClient, entity_id: str, start: datetime, end: datetime) -> dict[datetime, str]:
    """The weather entity's state (its condition) per hour: the one in effect in the middle of the hour."""
    result = await client.command(
        "history/history_during_period",
        start_time=start.isoformat(),
        end_time=end.isoformat(),
        entity_ids=[entity_id],
        minimal_response=True,
        no_attributes=True,
    )
    changes = sorted(
        (datetime.fromtimestamp(row.get("lu") or row.get("lc") or 0, UTC), row.get("s"))
        for row in result.get(entity_id, [])
    )
    return conditions_by_hour(changes, start, end)


def conditions_by_hour(changes: list[tuple[datetime, str | None]], start: datetime, end: datetime) -> dict[datetime, str]:
    """Per hour from start to end the state in effect at its middle; unknown states are left out."""
    hours: dict[datetime, str] = {}
    hour = start.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    while hour < end:
        middle = hour + HOUR / 2
        state = next((value for moment, value in reversed(changes) if moment <= middle), None)
        if state and state not in ("unknown", "unavailable"):
            hours[hour] = state
        hour += HOUR
    return hours
