"""Outside temperature for the control (design/heat_pump.md, 7).

    outside = measured + (forecast in h hours − forecast now), the change within ±OUTSIDE_AHEAD_LIMIT_K

The hourly forecast of the weather entity is read every OUTSIDE_FORECAST_EVERY_S and connected in straight lines
between the hours; by taking the difference a fixed offset between the sensor and the forecast drops out.
Without a forecast (no weather entity, the request failed, the forecast too old or not reaching far enough)
only the measured value counts.
"""

from datetime import UTC, datetime, timedelta
import logging
from typing import Any

from sunflow.config.models import SunflowConfig

from .defaults import OUTSIDE_AHEAD_LIMIT_K, OUTSIDE_FORECAST_EVERY_S, OUTSIDE_FORECAST_KEEP_S

_LOGGER = logging.getLogger(__name__)

EVERY = timedelta(seconds=OUTSIDE_FORECAST_EVERY_S)
KEEP = timedelta(seconds=OUTSIDE_FORECAST_KEEP_S)


def weather_entity(config: SunflowConfig, states: dict[str, Any]) -> str | None:
    """The configured weather entity, else the first one in Home Assistant (as the planning chooses it)."""
    if config.optimizer.weather_entity:
        return config.optimizer.weather_entity
    return next((e for e in sorted(states) if e.startswith("weather.")), None)


def forecast_points(forecast: Any) -> list[tuple[datetime, float]]:
    """(time, temperature) of an hourly forecast of Home Assistant, oldest first; entries without either are left out."""
    points = []
    for item in forecast if isinstance(forecast, list) else []:
        if not isinstance(item, dict):
            continue
        value = item.get("temperature")
        try:
            at = datetime.fromisoformat(item["datetime"]).astimezone(UTC)
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            points.append((at, float(value)))
    return sorted(points)


class OutsideForecast:
    """The hourly outside temperature forecast and the change it expects."""

    def __init__(self) -> None:
        """Nothing read yet."""
        self.points: list[tuple[datetime, float]] = []
        self.entity_id: str | None = None
        self.fetched_at: datetime | None = None
        self._tried_at: datetime | None = None

    async def refresh(self, client: Any, entity_id: str | None, now: datetime) -> None:
        """Read the forecast again when it is due; a failure keeps the last one (used while not too old)."""
        if entity_id != self.entity_id:
            self.points, self.entity_id, self.fetched_at, self._tried_at = [], entity_id, None, None
        call = getattr(client, "call_service", None)
        if entity_id is None or call is None or (self._tried_at is not None and timedelta(0) <= now - self._tried_at < EVERY):
            return
        self._tried_at = now
        try:
            response = await call("weather", "get_forecasts", {"type": "hourly"}, target={"entity_id": entity_id}, return_response=True)
            points = forecast_points(response["response"][entity_id]["forecast"])
        except Exception as err:  # noqa: BLE001 - whatever fails, the control goes on with the measured value
            _LOGGER.debug("Outside temperature forecast of %s not read: %s", entity_id, err)
            return
        if points:
            self.points, self.fetched_at = points, now

    def at(self, moment: datetime) -> float | None:
        """The forecast at a moment, between the hours in a straight line; before its first hour that hour's
        value, None behind its last."""
        points = self.points
        if not points or moment > points[-1][0]:
            return None
        if moment <= points[0][0]:
            return points[0][1]
        for (start, low), (end, high) in zip(points, points[1:], strict=False):
            if moment <= end:
                return low + (high - low) * ((moment - start) / (end - start))
        return None

    def change(self, now: datetime, hours: float) -> float | None:
        """Expected change of the outside temperature over the next hours, within its limit; None without a
        forecast that is recent and reaches that far."""
        if self.fetched_at is None or not timedelta(0) <= now - self.fetched_at <= KEEP:
            return None
        current, ahead = self.at(now), self.at(now + timedelta(hours=hours))
        if current is None or ahead is None:
            return None
        return min(max(ahead - current, -OUTSIDE_AHEAD_LIMIT_K), OUTSIDE_AHEAD_LIMIT_K)

    def status(self, now: datetime, hours: float) -> dict[str, Any]:
        """For the status: the weather entity, when it was read and the change used."""
        change = self.change(now, hours)
        return {
            "entity_id": self.entity_id, "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
            "ahead_h": hours, "change_k": round(change, 2) if change is not None else None,
        }
