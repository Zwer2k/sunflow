"""Day-ahead exchange prices of a bidding zone from Energy-Charts (Fraunhofer ISE).

A service outside the home network: Sunflow asks it only where the user allowed it
(tariff.energy_charts_zone, set by the user's own click). It learns the bidding zone and
the address the request comes from, nothing else. Prices are shown with the licence each
answer names (LICENCE_FALLBACK where it names none).
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import json
import logging
from pathlib import Path
from time import monotonic
from typing import Any

import aiohttp

from sunflow.log_state import Conditions, load_json
from sunflow.planning.sources import PricePoint

_LOGGER = logging.getLogger(__name__)
CONDITIONS = Conditions(_LOGGER)

FILE = "energy_charts.json"
API = "https://api.energy-charts.info/price"
LINK = "https://www.energy-charts.info"
SOURCE = "Energy-Charts (Fraunhofer ISE)"
LICENCE_FALLBACK = "CC BY 4.0, energy-charts.info"
# The service is slow at times; it is asked in the background
TIMEOUT_S = 60
# Longest a plan waits for the first prices
WAIT_S = 5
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
    """The last prices per zone, asked again in the background at most every REFRESH (RETRY after a failure).

    Planning never waits for the service longer than WAIT_S, and not at all while known prices reach beyond now.
    """

    def __init__(self) -> None:
        """Start without prices."""
        self.path: Path | None = None
        # Prices came after a caller went without them: worth planning again
        self.arrived = False
        self._prices: dict[str, Prices] = {}
        self._tried: dict[str, float] = {}
        self._errors: dict[str, str] = {}
        self._running: dict[str, asyncio.Task[None]] = {}
        self._missed: set[str] = set()

    def load(self, data_dir: Path) -> None:
        """Prices from before the restart; they count until they run out."""
        self.path = data_dir / FILE
        try:
            self._prices = {
                zone: Prices(
                    zone=zone,
                    points=[
                        PricePoint(start=datetime.fromtimestamp(start, UTC), end=datetime.fromtimestamp(end, UTC), price=price)
                        for start, end, price in entry["points"]
                    ],
                    licence=entry["licence"],
                    fetched_at=datetime.fromisoformat(entry["fetched_at"]),
                )
                for zone, entry in load_json(self.path, {}).items()
            }
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Stored exchange prices not readable, asking anew: %s", err)

    def _save(self) -> None:
        if self.path is None:
            return
        data = {
            zone: {
                "points": [[p.start.timestamp(), p.end.timestamp(), p.price] for p in prices.points],
                "licence": prices.licence,
                "fetched_at": prices.fetched_at.isoformat(),
            }
            for zone, prices in self._prices.items()
        }
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(data))
            tmp.replace(self.path)
        except OSError as err:
            CONDITIONS.failed("save", "Exchange prices not saved: %s", err)
        else:
            CONDITIONS.ok("save")

    def _usable(self, zone: str, now: datetime) -> Prices | None:
        known = self._prices.get(zone)
        return known if known is not None and known.points and known.points[-1].end > now else None

    async def _refresh(self, zone: str, now: datetime) -> None:
        """Ask once; what went wrong is kept for the callers."""
        try:
            prices = await fetch(zone, now)
        except Exception as err:
            self._errors[zone] = str(err)
            if not isinstance(err, EnergyChartsError):
                _LOGGER.exception("Asking Energy-Charts failed")
            if (usable := self._usable(zone, now)) is not None:
                CONDITIONS.failed(
                    zone, "Energy-Charts gives no new prices of %s, the known ones last until %s: %s",
                    zone, usable.points[-1].end.isoformat(timespec="minutes"), err,
                )
            return
        self._errors.pop(zone, None)
        CONDITIONS.ok(zone)
        self._prices[zone] = prices
        self._save()
        if zone in self._missed:
            self._missed.discard(zone)
            self.arrived = True

    async def get(self, zone: str, now: datetime) -> Prices:
        """Prices of the zone: the known ones at once as long as they reach beyond now, else what comes within WAIT_S."""
        usable = self._usable(zone, now)
        task = self._running.get(zone)
        if task is None or task.done():
            last = self._tried.get(zone)
            pause = RETRY if zone in self._errors or usable is None else REFRESH
            if last is None or monotonic() - last >= pause.total_seconds():
                self._tried[zone] = monotonic()
                task = self._running[zone] = asyncio.create_task(self._refresh(zone, now))
        if usable is not None:
            return usable
        if task is not None and not task.done():
            # Several callers in a row share one wait
            left = WAIT_S - (monotonic() - self._tried[zone])
            await asyncio.wait({task}, timeout=max(left, 0))
            if (usable := self._usable(zone, now)) is not None:
                return usable
        self._missed.add(zone)
        raise EnergyChartsError(self._errors.get(zone) or "no answer yet")


CACHE = PriceCache()
