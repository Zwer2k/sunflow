"""Prices beyond those published, so the plan can look further ahead than the day-ahead market.

Dynamic tariffs publish tomorrow's prices around noon. Further on, the price is
estimated per local hour of the day: from the mean over the last weeks, shifted to
the level of the last published prices (windy days stay cheap for a while), else by
repeating the last known day. Estimated prices only shape the far end of the plan; it
is replanned as soon as the real prices are known.

Where the user allows the forecast of wind and sun over the region (price_weather), a small
regression on the same weeks follows them instead: price = hour of the day + weekend + wind
+ sun. It is used only while it met the last published days better than the usual course.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from math import exp
from statistics import fmean

import numpy as np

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

# Wind (share of the turbines' power, 0-1) and sun (share of a clear summer noon, 0-1) by hour (UTC)
type RegionWeather = dict[datetime, tuple[float, float]]
WEATHER_HALF_LIFE_DAYS = 30
# Days the weather model has to prove itself on, and the days before each it learns from at least.
# On the DE-LU prices of 2026 with the forecasts as they were made: mean error of the third day
# 3.0 instead of 4.5 ct/kWh
TEST_DAYS = 5
MIN_TRAIN_DAYS = 7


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


def _weather_row(hour: datetime, weather: tuple[float, float], tz: tzinfo) -> np.ndarray:
    local = hour.astimezone(tz)
    row = np.zeros(24 + 6 + 3)
    row[local.hour] = 1.0
    if local.weekday() >= 5:
        row[24 + local.hour // 4] = 1.0
    row[30] = float(local.weekday() == 6)
    row[31], row[32] = weather
    return row


@dataclass(frozen=True, kw_only=True)
class WeatherModel:
    """The price of an hour from its time, the wind and the sun."""

    mean: float
    coefficients: np.ndarray

    def price(self, hour: datetime, weather: tuple[float, float], tz: tzinfo) -> float:
        """The price (€/kWh)."""
        return self.mean + float(_weather_row(hour, weather, tz) @ self.coefficients)


def fit_weather(hourly: list[tuple[datetime, float]], weather: RegionWeather, tz: tzinfo) -> WeatherModel | None:
    """The model from past hourly prices; None with too few days of both."""
    known = [(hour, price) for hour, price in hourly if hour in weather]
    if len(known) < MIN_TRAIN_DAYS * 24:
        return None
    newest = known[-1][0]
    x = np.array([_weather_row(hour, weather[hour], tz) for hour, _ in known])
    y = np.array([price for _, price in known])
    weights = np.array([0.5 ** ((newest - hour) / timedelta(days=WEATHER_HALF_LIFE_DAYS)) for hour, _ in known])
    mean = float(np.average(y, weights=weights))
    # The hours stay nearly free, the rest must show in the prices
    penalty = np.full(x.shape[1], 2.0)
    penalty[:24] = 0.05
    weighted = x * weights[:, None]
    return WeatherModel(mean=mean, coefficients=np.linalg.solve(x.T @ weighted + np.diag(penalty), weighted.T @ (y - mean)))


@dataclass(frozen=True, kw_only=True)
class Estimate:
    """The prices with the estimated ones, and how the weather did on the last days (€/kWh, mean error)."""

    points: list[PricePoint]
    by_weather: bool = False
    error_weather: float | None = None
    error_usual: float | None = None


def _course(
    hourly: list[tuple[datetime, float]], hours: list[datetime], usual: Callable[[datetime], float]
) -> list[float]:
    """Prices of the hours after hourly: the usual ones, starting at the level of the last known hours."""
    end = hourly[-1][0] + timedelta(hours=1)

    def offset(window: timedelta) -> float:
        return fmean([price - usual(hour) for hour, price in hourly if hour >= end - window] or [0.0])

    level = offset(LEVEL_WINDOW)
    edge = offset(EDGE_WINDOW) - level
    return [usual(hour) + level * exp(-(hour - end) / LEVEL_FADE) + edge * exp(-(hour - end) / EDGE_FADE) for hour in hours]


def _compare(hourly: list[tuple[datetime, float]], weather: RegionWeather, tz: tzinfo) -> tuple[float, float] | None:
    """Mean error of the last days, each estimated from what was known before: by weather and by the usual course."""
    by_weather, usual = [], []
    end = hourly[-1][0] + timedelta(hours=1)
    for back in range(1, TEST_DAYS + 1):
        split = end - timedelta(days=back)
        before = [(hour, price) for hour, price in hourly if hour < split]
        day = [(hour, price) for hour, price in hourly if split <= hour < split + timedelta(days=1) and hour in weather]
        profile = hourly_profile(before, tz)
        model = fit_weather(before, weather, tz)
        if profile is None or model is None or not day:
            return None
        hours = [hour for hour, _ in day]
        for errors, course in (
            (by_weather, _course([h for h in before if h[0] in weather], hours, lambda h, m=model: m.price(h, weather[h], tz))),
            (usual, _course(before, hours, lambda h, p=profile: p[h.astimezone(tz).hour])),
        ):
            errors.extend(abs(price - guess) for (_, price), guess in zip(day, course, strict=True))
    return fmean(by_weather), fmean(usual)


def estimate(
    known: list[PricePoint],
    history: list[tuple[datetime, float]],
    until: datetime,
    tz: tzinfo,
    weather: RegionWeather | None = None,
) -> Estimate:
    """The known prices, followed by estimated ones per 15 minutes until the end of the horizon."""
    if not known:
        return Estimate(points=known)
    end = max(p.end for p in known)
    # The published hours belong to the usual course too, and tell the current level
    hourly = _hourly([*((m, price) for m, price in history if m < known[0].start), *((p.start, p.price) for p in known)])
    profile = hourly_profile(hourly, tz) or last_day_profile(known, tz)
    if profile is None or end >= until:
        return Estimate(points=known)
    moments = []
    moment = end
    while moment < until:
        moments.append(moment)
        moment += SLOT
    hours = [moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0) for moment in moments]
    errors = _compare(hourly, weather, tz) if weather and all(hour in weather for hour in hours) else None
    by_weather = errors is not None and errors[0] < errors[1]
    if by_weather and (model := fit_weather(hourly, weather, tz)) is not None:
        course = _course([h for h in hourly if h[0] in weather], hours, lambda hour: model.price(hour, weather[hour], tz))
    else:
        by_weather = False
        level = _offset(hourly, profile, end - LEVEL_WINDOW, tz)
        edge = _offset(hourly, profile, end - EDGE_WINDOW, tz) - level
        course = [
            profile[moment.astimezone(tz).hour]
            + level * exp(-(moment - end) / LEVEL_FADE) + edge * exp(-(moment - end) / EDGE_FADE)
            for moment in moments
        ]  # fmt: skip
    estimated = [PricePoint(start=m, end=m + SLOT, price=price, estimated=True) for m, price in zip(moments, course, strict=True)]
    return Estimate(
        points=[*known, *estimated],
        by_weather=by_weather,
        error_weather=errors[0] if errors else None,
        error_usual=errors[1] if errors else None,
    )


def extend_prices(
    known: list[PricePoint], history: list[tuple[datetime, float]], until: datetime, tz: tzinfo
) -> list[PricePoint]:
    """The known prices and the estimated ones after them, by the usual course."""
    return estimate(known, history, until, tz).points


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
