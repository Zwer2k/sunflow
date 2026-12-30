"""Forecast of wind and sun over Germany from Open-Meteo, for the exchange prices not published yet.

A service outside the home network: Sunflow asks it only where the user allowed it
(tariff.price_weather, set by the user's own click). The places are fixed and the same for
everyone, so the service learns nothing but the address the request comes from. Its data is
shown with its source and licence, as CC BY 4.0 asks.
"""

import asyncio
from datetime import UTC, datetime, timedelta
import logging
from statistics import fmean
from time import monotonic
from typing import Any

import aiohttp

from sunflow.log_state import Conditions
from sunflow.planning.price_estimate import RegionWeather

_LOGGER = logging.getLogger(__name__)
CONDITIONS = Conditions(_LOGGER)

API = "https://api.open-meteo.com/v1/forecast"
ATTRIBUTION = {"source": "Open-Meteo", "licence": "CC BY 4.0", "link": "https://open-meteo.com/"}
# Where Germany's wind turbines and PV plants stand, coast and sea included
PLACES = (
    (54.3, 9.0), (53.5, 7.5), (54.0, 12.5), (52.5, 13.5), (52.7, 9.5), (51.6, 8.8),
    (51.5, 11.5), (50.0, 7.5), (48.5, 9.5), (48.6, 12.3), (54.5, 6.5),
)  # fmt: skip
WIND, SUN = "wind_speed_80m", "shortwave_radiation"
# The weeks the prices are learned from, and as far ahead as a plan reaches
PAST_DAYS = 16
AHEAD_DAYS = 6
TIMEOUT_S = 30
REFRESH = timedelta(hours=3)
RETRY = timedelta(minutes=15)
# A forecast older than this says too little about the days ahead
MAX_AGE = timedelta(hours=24)
# Turbines start at about 3 m/s and give their full power from about 12 m/s
WIND_START, WIND_FULL = 3.0, 12.0
FULL_SUN = 500.0


class PriceWeatherError(Exception):
    """Open-Meteo could not be asked or did not answer as expected."""


def parse(data: Any) -> RegionWeather:
    """The answer as the mean of all places per hour: wind and sun as shares of their full power."""
    hours: dict[datetime, tuple[list[float], list[float]]] = {}
    try:
        for place in data:
            hourly = place["hourly"]
            for moment, wind, sun in zip(hourly["time"], hourly[WIND], hourly[SUN], strict=True):
                start = datetime.fromtimestamp(moment, UTC)
                if wind is not None:
                    share = min(max((wind - WIND_START) / (WIND_FULL - WIND_START), 0.0), 1.0) ** 2
                    hours.setdefault(start, ([], []))[0].append(share)
                if sun is not None:
                    # Radiation is the mean of the hour before
                    hours.setdefault(start - timedelta(hours=1), ([], []))[1].append(sun / FULL_SUN)
    except (KeyError, TypeError, ValueError) as err:
        raise PriceWeatherError("unexpected answer") from err
    complete = {hour: (fmean(w), fmean(s)) for hour, (w, s) in hours.items() if len(w) == len(s) == len(PLACES)}
    if not complete:
        raise PriceWeatherError("unexpected answer (no values)")
    return complete


async def fetch() -> RegionWeather:
    """Ask Open-Meteo for the last weeks and the days ahead."""
    params = {
        "latitude": ",".join(str(latitude) for latitude, _ in PLACES),
        "longitude": ",".join(str(longitude) for _, longitude in PLACES),
        "hourly": f"{WIND},{SUN}",
        "past_days": str(PAST_DAYS),
        "forecast_days": str(AHEAD_DAYS),
        "timeformat": "unixtime",
        "wind_speed_unit": "ms",
    }
    try:
        async with (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as session,
            session.get(API, params=params) as response,
        ):
            if response.status != 200:
                raise PriceWeatherError(f"HTTP {response.status}")
            data = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise PriceWeatherError(str(err) or type(err).__name__) from err
    return parse(data)


class WeatherCache:
    """The last forecast, asked again in the background; planning never waits for it."""

    def __init__(self) -> None:
        """Start without a forecast."""
        # The first forecast (or the first after a failure) came: worth planning again
        self.arrived = False
        self._weather: RegionWeather | None = None
        self._fetched = 0.0
        self._tried: float | None = None
        self._task: asyncio.Task[None] | None = None

    async def _refresh(self) -> None:
        try:
            weather = await fetch()
        except PriceWeatherError as err:
            CONDITIONS.failed("open-meteo", "Wind and sun forecast for the price estimate unavailable: %s", err)
            return
        except Exception:
            _LOGGER.exception("Asking Open-Meteo failed")
            return
        CONDITIONS.ok("open-meteo")
        self.arrived = self._known() is None
        self._weather, self._fetched = weather, monotonic()

    def _known(self) -> RegionWeather | None:
        fresh = self._weather is not None and monotonic() - self._fetched < MAX_AGE.total_seconds()
        return self._weather if fresh else None

    def get(self) -> RegionWeather | None:
        """The last forecast, None while there is none; asks for a newer one when it is time."""
        known = self._known()
        current = known is not None and monotonic() - self._fetched < REFRESH.total_seconds()
        waited = self._tried is None or monotonic() - self._tried >= RETRY.total_seconds()
        if not current and waited and (self._task is None or self._task.done()):
            self._tried = monotonic()
            self._task = asyncio.create_task(self._refresh())
        return known


CACHE = WeatherCache()
