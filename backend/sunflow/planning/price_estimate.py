"""Prices beyond those published, so the plan can look further ahead than the day-ahead market.

Dynamic tariffs publish tomorrow's prices around noon. Further on, the price is
estimated per local hour of the day: from the mean over the last weeks, shifted to
the level of the last published prices (windy days stay cheap for a while), else by
repeating the last known day. Estimated prices only shape the far end of the plan; it
is replanned as soon as the real prices are known.
"""

from datetime import UTC, datetime, timedelta, tzinfo
from math import exp
from statistics import fmean

from .sources import SLOT, PricePoint

# Days of price history from which their mean per hour is used
MIN_HISTORY_DAYS = 7
# A source with only its current price: from this spread over the day (€/kWh) its usual
# course is planned with instead of a constant price
VARYING_SPREAD = 0.01
# How far the last published day and its last hours are off the usual course, and how fast that fades.
# Best of the variants tried on the DE-LU day-ahead prices of 2025 and 2026 (mean error of the first
# three hours 1.2 instead of 2.3 ct/kWh, of the first day 2.7 instead of 3.4)
LEVEL_WINDOW = timedelta(hours=24)
LEVEL_FADE = timedelta(hours=24)
EDGE_WINDOW = timedelta(hours=3)
EDGE_FADE = timedelta(hours=12)


def hourly_profile(history: list[tuple[datetime, float]], tz: tzinfo) -> list[float] | None:
    """Mean price per local hour of the day; None with too few days or hours missing."""
    by_hour: list[list[float]] = [[] for _ in range(24)]
    days = set()
    for moment, price in history:
        local = moment.astimezone(tz)
        by_hour[local.hour].append(price)
        days.add(local.date())
    if len(days) < MIN_HISTORY_DAYS or not all(by_hour):
        return None
    return [fmean(prices) for prices in by_hour]


def last_day_profile(known: list[PricePoint], tz: tzinfo) -> list[float] | None:
    """The last 24 known hours per local hour; None if they do not cover a whole day."""
    if not known:
        return None
    end = max(p.end for p in known)
    by_hour: list[list[float]] = [[] for _ in range(24)]
    for point in known:
        if point.start >= end - timedelta(hours=24):
            by_hour[point.start.astimezone(tz).hour].append(point.price)
    return [fmean(prices) for prices in by_hour] if all(by_hour) else None


def _hourly(points: list[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
    """One mean per hour, so quarter-hour prices weigh no more than hourly ones."""
    hours: dict[datetime, list[float]] = {}
    for moment, price in points:
        hours.setdefault(moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0), []).append(price)
    return [(hour, fmean(prices)) for hour, prices in sorted(hours.items())]


def _offset(hourly: list[tuple[datetime, float]], profile: list[float], since: datetime, tz: tzinfo) -> float:
    """How far the prices since then are off the usual ones of their hours (€/kWh)."""
    return fmean([price - profile[hour.astimezone(tz).hour] for hour, price in hourly if hour >= since] or [0.0])


def extend_prices(
    known: list[PricePoint], history: list[tuple[datetime, float]], until: datetime, tz: tzinfo
) -> list[PricePoint]:
    """The known prices, followed by estimated ones per 15 minutes until the end of the horizon."""
    if not known:
        return known
    end = max(p.end for p in known)
    # The published hours belong to the usual course too, and tell the current level
    hourly = _hourly([*((m, price) for m, price in history if m < known[0].start), *((p.start, p.price) for p in known)])
    profile = hourly_profile(hourly, tz) or last_day_profile(known, tz)
    if profile is None or end >= until:
        return known
    level = _offset(hourly, profile, end - LEVEL_WINDOW, tz)
    edge = _offset(hourly, profile, end - EDGE_WINDOW, tz) - level
    estimated = []
    moment = end
    while moment < until:
        shift = level * exp(-(moment - end) / LEVEL_FADE) + edge * exp(-(moment - end) / EDGE_FADE)
        price = profile[moment.astimezone(tz).hour] + shift
        estimated.append(PricePoint(start=moment, end=moment + SLOT, price=price, estimated=True))
        moment += SLOT
    return [*known, *estimated]


def from_history(
    current: float | None, history: list[tuple[datetime, float]], start: datetime, until: datetime, tz: tzinfo
) -> list[PricePoint]:
    """A source without a schedule: the current price now, then the usual course of each hour.

    Constant when the price does not vary over the day (a fixed tariff) or too little history
    is there; current None: the source has no reliable price now (all from the history).
    """
    profile = hourly_profile(history, tz)
    if profile is None or max(profile) - min(profile) < VARYING_SPREAD:
        if current is None:
            return []
        return [PricePoint(start=start, end=until, price=current)]
    known = [PricePoint(start=start, end=start + SLOT, price=current)] if current is not None else []
    estimated = []
    moment = start + SLOT if known else start
    while moment < until:
        estimated.append(PricePoint(start=moment, end=moment + SLOT, price=profile[moment.astimezone(tz).hour], estimated=True))
        moment += SLOT
    return [*known, *estimated]
