"""Awnings of the property scene moved by sun, wind and rain through their cover entities.

Wind and rain come first: they roll an awning in whatever else holds, also after it was moved by
hand. By the sun it goes out while the sun stands high enough in front of it and shines (weather
sunny or partly cloudy, warm enough if asked), and comes in once it is gone; both only after the
weather held for a while, so passing clouds do not move it. Moved by hand, it is left alone for a
few hours. Without any wind value although a wind sensor was chosen it does not stay out. As a dry run Sunflow only tells what it would do; it moves the awning only when its mode
is "on" and Sunflow controls at all. One it moved out comes in once when that ends: nobody watches the wind
for it any more.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import Any

from sunflow.config.site import Awning, AwningControl, SiteScene
from sunflow.ha import HAError
from sunflow.log_state import Conditions
from sunflow.planning.sun import sun_position

_LOGGER = logging.getLogger(__name__)
CONDITIONS = Conditions(_LOGGER)

# Weather conditions that roll an awning in, and those it goes out in
RAIN = frozenset({"rainy", "pouring", "lightning", "lightning-rainy", "snowy", "snowy-rainy", "hail", "exceptional"})
SUNNY = frozenset({"sunny", "partlycloudy"})
# How long the sun must shine (or be gone) before the awning follows
SUN_HOLD = timedelta(minutes=10)
GONE_HOLD = timedelta(minutes=15)
# Between two moves by the sun at least this long; wind and rain do not wait
MOVE_PAUSE = timedelta(minutes=10)
# A position this close counts as reached; further off after a command of Sunflow's: moved by hand
NEAR = 5
SETTLE = timedelta(minutes=3)
# Wind speed units to km/h
TO_KMH = {"km/h": 1.0, "m/s": 3.6, "mph": 1.609, "kn": 1.852, "ft/s": 1.097}
# cover supports setting a position
SET_POSITION = 4


@dataclass
class Weather:
    """What the awning goes by now."""

    condition: str | None = None
    wind_kmh: float | None = None
    rain: bool | None = None
    temperature: float | None = None


@dataclass
class AwningState:
    """What Sunflow remembers of one awning between ticks."""

    sun_since: datetime | None = None
    gone_since: datetime | None = None
    wind_at: datetime | None = None
    commanded: int | None = None
    commanded_at: datetime | None = None
    moved_at: datetime | None = None
    manual_until: datetime | None = None
    decision: dict[str, Any] = field(default_factory=dict)
    # The move last told in the log: a dry run tells each one once, not every tick
    told: tuple[int, str] | None = None
    # The cover Sunflow moved out and its name, None while it is in or no longer Sunflow's
    out: tuple[str, str] | None = None


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _positions(cover: dict[str, Any]) -> bool:
    """The cover can be set to a position, not only opened and closed."""
    return bool((cover.get("attributes", {}).get("supported_features") or 0) & SET_POSITION)


def _kmh(value: Any, unit: str | None) -> float | None:
    speed = _number(value)
    return None if speed is None else speed * TO_KMH.get(unit or "km/h", 1.0)


def read_weather(control: AwningControl, fallback: str | None, states: dict[str, dict[str, Any]]) -> Weather:
    """Wind, rain, sunshine and temperature from the chosen entities; what is missing stays None."""
    weather = states.get(control.weather or fallback or "")
    attributes = (weather or {}).get("attributes", {})
    result = Weather(condition=(weather or {}).get("state"), temperature=_number(attributes.get("temperature")))
    if control.wind_sensor:
        sensor = states.get(control.wind_sensor) or {}
        result.wind_kmh = _kmh(sensor.get("state"), sensor.get("attributes", {}).get("unit_of_measurement"))
    # Without an own sensor, and while that one says nothing
    if result.wind_kmh is None and weather is not None:
        unit = attributes.get("wind_speed_unit")
        speeds = [_kmh(attributes.get(key), unit) for key in ("wind_speed", "wind_gust_speed")]
        result.wind_kmh = max((speed for speed in speeds if speed is not None), default=None)
    if control.rain_sensor:
        sensor = states.get(control.rain_sensor) or {}
        value = sensor.get("state")
        if control.rain_sensor.startswith("binary_sensor."):
            result.rain = None if value not in ("on", "off") else value == "on"
        else:
            rate = _number(value)
            result.rain = None if rate is None else rate > 0
    if result.rain is None and result.condition not in (None, "unavailable", "unknown"):
        result.rain = result.condition in RAIN
    return result


def facing(scene: SiteScene, awning: Awning) -> float:
    """Compass direction the awning reaches out to: the front of the object."""
    return (scene.north + 180 + awning.rotation) % 360


def _apart(a: float, b: float) -> float:
    return abs((a - b + 540) % 360 - 180)


def decide(
    control: AwningControl, weather: Weather, sun: tuple[float, float], faces: float, position: int | None,
    state: AwningState, now: datetime,
) -> tuple[int | None, str]:
    """Where the awning should be (cover position) and why; None to leave it as it is."""
    # Protection first, whatever else holds
    if weather.rain:
        return 0, "rain"
    if weather.wind_kmh is not None and weather.wind_kmh >= control.wind_max_kmh:
        state.wind_at = now
        return 0, "wind"
    if state.wind_at is not None and now - state.wind_at < timedelta(minutes=control.wind_calm_minutes):
        return 0, "wind_calm"
    if state.manual_until is not None and now < state.manual_until:
        return None, "manual"
    elevation, azimuth = sun
    # The chosen sensor says nothing and no weather entity does instead: a gust would find it out
    blind = weather.wind_kmh is None and control.wind_sensor is not None
    shining = (
        not blind
        and elevation >= control.sun_elevation
        and _apart(azimuth, faces) <= control.sun_angle
        and (weather.condition is None or weather.condition in SUNNY)
        and (control.temperature_min is None or (weather.temperature is not None and weather.temperature >= control.temperature_min))
    )
    if shining:
        state.gone_since = None
        state.sun_since = state.sun_since or now
        if now - state.sun_since < SUN_HOLD:
            return None, "sun_wait"
        return control.out_position, "sun"
    state.sun_since = None
    state.gone_since = state.gone_since or now
    # Already in: nothing to wait for
    if (position or 0) > NEAR and now - state.gone_since < GONE_HOLD:
        return None, "no_wind" if blind else "no_sun_wait"
    return 0, "no_wind" if blind else "no_sun"


class AwningController:
    """Each tick: every awning with a control mode decides, tells and (when on) moves its cover."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._states: dict[str, AwningState] = {}
        # Another Sunflow running: nothing is moved
        self.halt = lambda: False

    def status(self) -> list[dict[str, Any]]:
        """The last decision of each awning, for the editor and the MCP."""
        return [state.decision for state in self._states.values() if state.decision]

    async def tick(self, config: Any, states: dict[str, dict[str, Any]], home: tuple[float, float] | None, now: datetime) -> None:
        """Decide for every controlled awning of every property."""
        seen = set()
        for scene in config.display.sites:
            location = (scene.latitude, scene.longitude) if scene.latitude is not None and scene.longitude is not None else home
            for obj in scene.objects:
                if not isinstance(obj, Awning) or obj.control.mode == "off" or not obj.entity or location is None:
                    continue
                key = f"{scene.id}/{obj.id}"
                seen.add(key)
                await self._one(key, scene, obj, states, location, config, now)
        for key in set(self._states) - seen:
            if await self._bring_in(self._states[key], states):
                del self._states[key]

    async def roll_in(self, states: dict[str, dict[str, Any]]) -> None:
        """Sunflow stops: from now on nobody watches the wind for the awnings it moved out."""
        for state in self._states.values():
            await self._bring_in(state, states)

    async def _bring_in(self, state: AwningState, states: dict[str, dict[str, Any]]) -> bool:
        """Roll an awning in that Sunflow moved out; False while that has to be tried again."""
        if state.out is None or self.halt():
            return True
        entity, name = state.out
        cover = states.get(entity)
        if cover is None or cover.get("state") in (None, "unavailable", "unknown"):
            return False
        try:
            await self._move(entity, cover, 0)
        except HAError as err:
            CONDITIONS.failed(f"move:{entity}", "Awning %s not moved: %s", name, err)
            return False
        CONDITIONS.ok(f"move:{entity}")
        _LOGGER.info("Awning %s rolled in: Sunflow no longer controls it", name)
        state.out = state.commanded = None
        return True

    async def _one(
        self, key: str, scene: SiteScene, awning: Awning, states: dict[str, dict[str, Any]], location: tuple[float, float],
        config: Any, now: datetime,
    ) -> None:
        state = self._states.setdefault(key, AwningState())
        control = awning.control
        cover = states.get(awning.entity or "")
        if cover is None or cover.get("state") in (None, "unavailable", "unknown"):
            self._tell(state, awning, key, None, "unavailable", None, live=False)
            return
        position = cover.get("attributes", {}).get("current_position")
        if position is None:
            position = {"open": 100, "closed": 0}.get(cover.get("state"))
        # Off from what Sunflow set, a while after: moved by hand
        if (
            state.commanded is not None and position is not None and state.commanded_at is not None
            and now - state.commanded_at > SETTLE and abs(position - state.commanded) > NEAR
            and cover.get("state") not in ("opening", "closing")
        ):
            state.manual_until = now + timedelta(hours=control.manual_hours)
            state.commanded = state.out = None
            _LOGGER.info("Awning %s moved by hand: left alone until %s", awning.name or awning.id, state.manual_until.isoformat(timespec="minutes"))
        weather = read_weather(control, config.optimizer.weather_entity, states)
        target, reason = decide(control, weather, sun_position(now, *location), facing(scene, awning), position, state, now)
        if target and not _positions(cover):
            # Open and closed is all it knows
            target = 100
        name = awning.name or awning.id
        if reason == "no_wind":
            CONDITIONS.failed(f"wind:{key}", "Awning %s: no wind value from %s nor the weather entity, it stays in", name, control.wind_sensor)
        elif weather.wind_kmh is not None:
            CONDITIONS.ok(f"wind:{key}")
        live = control.mode == "on" and config.control.enabled and not self.halt()
        if not live:
            await self._bring_in(state, states)
        protect = reason in ("rain", "wind", "wind_calm")
        if target is not None and position is not None and abs(position - target) <= NEAR:
            target = None
        if target is not None and not protect and state.moved_at is not None and now - state.moved_at < MOVE_PAUSE:
            target = None
        if target is not None:
            state.moved_at = now
            if live:
                try:
                    await self._move(str(awning.entity), cover, target)
                except HAError as err:
                    # The other awnings have to come in all the same; this one is tried again
                    CONDITIONS.failed(f"move:{awning.entity}", "Awning %s not moved: %s", name, err)
                else:
                    CONDITIONS.ok(f"move:{awning.entity}")
                    state.commanded, state.commanded_at = target, now
                    state.out = (str(awning.entity), name) if target > 0 else None
        self._tell(state, awning, key, target, reason, weather, live=live, position=position)

    async def _move(self, entity: str, cover: dict[str, Any], target: int) -> None:
        if _positions(cover):
            await self._client.call_service("cover", "set_cover_position", {"position": target}, {"entity_id": entity})
        else:
            await self._client.call_service("cover", "open_cover" if target > 0 else "close_cover", None, {"entity_id": entity})

    def _tell(
        self, state: AwningState, awning: Awning, key: str, target: int | None, reason: str, weather: Weather | None,
        *, live: bool, position: int | None = None,
    ) -> None:
        """Keep the decision for the editor; log a move (or what a dry run would move) when it happens."""
        state.decision = {
            "key": key, "object": awning.id, "entity": awning.entity, "mode": awning.control.mode, "live": live,
            "position": position, "target": target, "reason": reason,
            "wind_kmh": None if weather is None or weather.wind_kmh is None else round(weather.wind_kmh, 1),
            "rain": None if weather is None else weather.rain,
            "condition": None if weather is None else weather.condition,
            "manual_until": state.manual_until.isoformat() if state.manual_until else None,
        }
        if target is None:
            # Another reason since: the same move later is told again
            if state.told is not None and state.told[1] != reason:
                state.told = None
            return
        if state.told == (target, reason):
            return
        state.told = (target, reason)
        name = awning.name or awning.id
        if live:
            _LOGGER.info("Awning %s to %d %% (%s)", name, target, reason)
        else:
            _LOGGER.info("Awning %s would go to %d %% (%s, dry run)", name, target, reason)
