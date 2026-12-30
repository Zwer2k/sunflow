"""Trips of a car from a calendar of Home Assistant: when it leaves and how much charge it needs.

The distance comes from the event itself ("120 km" in its title, place or description) or from a
zone of Home Assistant named in its place; nothing is looked up on the internet. An event may also
name the charge itself ("80 %"). Without either only the departure is known.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
import logging
from math import asin, cos, radians, sin, sqrt
import re
from typing import Any

from sunflow.config.models import SunflowConfig, Vehicle
from sunflow.ha import HAClient, HAError
from sunflow.log_state import Conditions

CONDITIONS = Conditions(logging.getLogger(__name__))

AHEAD = timedelta(days=4)
KM = re.compile(r"(?<![\d.,])(\d{1,4}(?:[.,]\d+)?)\s*km\b", re.IGNORECASE)
PERCENT = re.compile(r"(?<![\d.,])(\d{1,3})\s*%")
# By road against as the crow flies
DETOUR = 1.3
SPEED_KMH = 60.0
# Leaving this long before the event at least, also with an unknown distance
MIN_LEAD = timedelta(minutes=30)
# An event of the whole day names no time
WHOLE_DAY_START = time(8)
# Left in the battery at the end of the trip (%)
RESERVE_PCT = 15.0


@dataclass(frozen=True, kw_only=True)
class Trip:
    """One trip ahead."""

    departure: datetime
    # There and back
    km: float | None = None
    # SoC the car needs when it leaves (%); None: as usual
    soc_pct: float | None = None


def _road_km(zone: dict[str, Any], home: dict[str, Any]) -> float:
    lat1, lon1, lat2, lon2 = (radians(float(v)) for v in (home["latitude"], home["longitude"], zone["latitude"], zone["longitude"]))
    chord = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(chord)) * DETOUR


def distance_km(event: dict[str, Any], states: dict[str, dict[str, Any]]) -> float | None:
    """There and back: as written in the event, else to the zone its place names."""
    text = " ".join(str(event.get(key) or "") for key in ("summary", "location", "description"))
    if (match := KM.search(text)) is not None:
        return float(match[1].replace(",", "."))
    place = str(event.get("location") or "").lower()
    home = states.get("zone.home", {}).get("attributes", {})
    if not place or home.get("latitude") is None:
        return None
    # The longest name first: "Büro Nord" before "Büro"
    zones = sorted(
        (
            (str(s["attributes"].get("friendly_name") or ""), s["attributes"]) for e, s in states.items()
            if e.startswith("zone.") and e != "zone.home" and s.get("attributes", {}).get("latitude") is not None
        ),
        key=lambda z: -len(z[0]),
    )  # fmt: skip
    zone = next((attributes for name, attributes in zones if name and name.lower() in place), None)
    return 2 * _road_km(zone, home) if zone is not None else None


def trips_from(events: list[dict[str, Any]], vehicle: Vehicle, states: dict[str, dict[str, Any]], tz: tzinfo) -> list[Trip]:
    """The trips the events of the car's calendar mean, in time order."""
    wanted = (vehicle.trip_text or "").strip().lower()
    trips = []
    for event in events:
        if wanted and wanted not in str(event.get("summary") or "").lower():
            continue
        km = distance_km(event, states)
        if len(event["start"]) == 10:
            departure = datetime.combine(date.fromisoformat(event["start"]), WHOLE_DAY_START, tz)
        else:
            start = datetime.fromisoformat(event["start"])
            start = start if start.tzinfo else start.replace(tzinfo=tz)
            departure = start - max(MIN_LEAD, timedelta(hours=(km or 0) / 2 / SPEED_KMH))
        text = f"{event.get('summary') or ''} {event.get('description') or ''}"
        soc = None
        if (match := PERCENT.search(text)) is not None:
            soc = float(match[1])
        elif km is not None:
            soc = km / 100 * vehicle.consumption_kwh_100km * 1000 / vehicle.capacity_wh * 100 + RESERVE_PCT
        trips.append(Trip(departure=departure, km=km, soc_pct=min(soc, 100.0) if soc is not None else None))
    return sorted(trips, key=lambda trip: trip.departure)


def next_trip(trips: list[Trip], leaves: datetime | None, start: datetime, until: datetime, tz: tzinfo) -> Trip | None:
    """The trip the next charge is for: before the car usually leaves, or later on that same day.

    leaves: when it usually leaves (None: unknown), start: from when it can be charged.
    """
    for trip in trips:
        if trip.departure <= start:
            continue
        if trip.departure <= (leaves or until):
            return trip
        # It leaves earlier than the trip, and may not charge in between
        return trip if leaves is not None and trip.departure.astimezone(tz).date() == leaves.astimezone(tz).date() else None
    return None


async def vehicle_trips(
    client: HAClient, config: SunflowConfig, states: dict[str, dict[str, Any]], now: datetime, tz: tzinfo,
    cached: Callable[[str, Callable[[], Awaitable[list[dict[str, Any]]]]], Awaitable[list[dict[str, Any]]]],
) -> dict[str, list[Trip]]:
    """The trips of every car with a calendar."""

    async def fetch(entity_id: str) -> list[dict[str, Any]]:
        response = await client.call_service(
            "calendar", "get_events", {"start_date_time": now.isoformat(), "end_date_time": (now + AHEAD).isoformat()},
            target={"entity_id": entity_id}, return_response=True,
        )  # fmt: skip
        return response["response"][entity_id]["events"]

    result = {}
    for vehicle in config.vehicles:
        if (calendar := vehicle.trip_calendar) is None:
            continue
        try:
            events = await cached(calendar, lambda e=calendar: fetch(e))
        except (HAError, KeyError, TypeError) as err:
            CONDITIONS.failed(f"trips:{vehicle.id}", "Calendar with the trips of %s unavailable: %s", vehicle.name, err)
            continue
        CONDITIONS.ok(f"trips:{vehicle.id}")
        result[vehicle.id] = trips_from(events, vehicle, states, tz)
    return result
