"""Day-ahead exchange prices of a bidding zone from Energy-Charts (Fraunhofer ISE).

A service outside the home network: Sunflow asks it only where the user allowed it
(tariff.energy_charts_zone, set by the user's own click). It learns the bidding zone and
the address the request comes from, nothing else. Prices are shown with the licence each
answer names (LICENCE_FALLBACK where it names none).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import time
from typing import Any

import aiohttp

from sunflow.planning.sources import PricePoint

API = "https://api.energy-charts.info/price"
LINK = "https://www.energy-charts.info"
SOURCE = "Energy-Charts (Fraunhofer ISE)"
LICENCE_FALLBACK = "CC BY 4.0, energy-charts.info"
TIMEOUT_S = 20
# New prices come once a day (about 13:00 for the next day); the service allows 2 requests a minute
REFRESH = timedelta(minutes=30)
# After a failure: not again at once, but the last prices stay in use until they run out
RETRY = timedelta(minutes=5)
# Past days whose usual course estimates the prices not published yet (two weeks estimate better than one)
HISTORY_DAYS = 14
# Bidding zones offered in the settings (the service knows more)
ZONES = ("DE-LU", "AT", "CH", "NL", "BE", "FR", "PL", "CZ", "DK1", "DK2", "SE3", "SE4", "NO1", "NO2")


class EnergyChartsError(Exception):
    """Energy-Charts could not be asked or did not answer as expected."""


@dataclass(frozen=True, kw_only=True)
class Prices:
    """Net day-ahead prices (€/kWh) of a zone from some days ago until the last one published."""

    zone: str
    points: list[PricePoint]
    licence: str
    fetched_at: datetime


def parse(zone: str, data: Any, now: datetime) -> Prices:
    """The answer of /price as points; each lasts until the next one (the last as long as the one before)."""
    try:
        seconds = [int(value) for value in data["unix_seconds"]]
        prices = data["price"]
        unit = str(data.get("unit", "EUR / MWh")).replace(" ", "").upper()
    except (KeyError, TypeError, ValueError) as err:
        raise EnergyChartsError("unexpected answer") from err
    if unit != "EUR/MWH" or len(seconds) != len(prices):
        raise EnergyChartsError(f"unexpected answer ({unit})")
    points = []
    for index, (start, price) in enumerate(zip(seconds, prices, strict=True)):
        if price is None:
            continue
        length = seconds[index + 1] - start if index + 1 < len(seconds) else start - seconds[index - 1] if index else 3600
        if length <= 0:
            raise EnergyChartsError("unexpected answer (order)")
        begin = datetime.fromtimestamp(start, UTC)
        points.append(PricePoint(start=begin, end=begin + timedelta(seconds=length), price=float(price) / 1000))
    return Prices(zone=zone, points=points, licence=str(data.get("license_info") or LICENCE_FALLBACK), fetched_at=now)


async def fetch(zone: str, now: datetime, session: aiohttp.ClientSession | None = None) -> Prices:
    """Ask Energy-Charts for the prices of a zone from HISTORY_DAYS ago until the end of tomorrow."""
    own = session is None
    session = session or aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT_S))
    params = {
        "bzn": zone,
        "start": (now - timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%dT%H:00Z"),
        "end": (now + timedelta(days=2)).strftime("%Y-%m-%dT00:00Z"),
    }
    try:
        async with session.get(API, params=params) as response:
            if response.status != 200:
                raise EnergyChartsError(f"HTTP {response.status}")
            data = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise EnergyChartsError(str(err) or type(err).__name__) from err
    finally:
        if own:
            await session.close()
    return parse(zone, data, now)


class PriceCache:
    """The last prices per zone, asked again at most every REFRESH (RETRY after a failure)."""

    def __init__(self) -> None:
        """Start without prices."""
        self._prices: dict[str, Prices] = {}
        self._tried: dict[str, float] = {}
        self._failed: set[str] = set()

    async def get(self, zone: str, now: datetime, session: aiohttp.ClientSession | None = None) -> Prices:
        """Prices of the zone; the last known ones while a new request fails, as long as they reach beyond now."""
        known = self._prices.get(zone)
        usable = known if known is not None and known.points and known.points[-1].end > now else None
        last = self._tried.get(zone)
        wait = RETRY if zone in self._failed or known is None else REFRESH
        if last is not None and time.monotonic() - last < wait.total_seconds():
            if usable is not None:
                return usable
            raise EnergyChartsError("waiting before asking again")
        self._tried[zone] = time.monotonic()
        try:
            prices = await fetch(zone, now, session)
        except EnergyChartsError:
            self._failed.add(zone)
            if usable is not None:
                return usable
            raise
        self._failed.discard(zone)
        self._prices[zone] = prices
        return prices


CACHE = PriceCache()
