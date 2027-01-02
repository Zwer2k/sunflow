"""Flow temperature control of every heat pump (design/heat_pump.md, 3, 6-12).

Each minute: the outside temperature for the control (measured and averaged, plus the change the forecast
expects, 7), the hold curve (8) and the room correction (9):
    flow target = R + (H(R − A) + Kp · (R − room) + integral part) / share
with R the room setpoint, A the outside temperature, H the flow excess that holds the room and share the part
of the time the heating circuit is served. Above the setpoint the flow target falls to the lowest set value
before the block is set. Then limits, protection (guard.py) and writing (writer.py). With "Nur Lernen" (shadow)
everything is computed and shown, nothing is written; with "Lernen + Regeln" (DeviceConfig.flow_active,
active.py) the set value and the block go to the heat pump: as Max T-Vorlauf, or with the heat pump's own curve
as its slope, with its room setpoint and Max T-Vorlauf as upper limit (5.1). Taking over starts the integral part
at 0 and the protection layer from the real set value and block; switching off resets nothing.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta, tzinfo
import logging
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.devices.executor import EXTRA_WRITES, EepromGuard, PlannedCall, execute, failure, service_call
from sunflow.ha import HAError
from sunflow.i18n import number, t

from .active import MISSING, AdoptCheck, WriteTargets, Written
from .budget import SETPOINT_REASONS, EepromLog, VirtualLog, WriteBudget
from .correction import Correction, banded, gains
from .curve import Curve, Knowledge, Start, UserPoint, fit, range_center, range_of, start_curve, start_values, usable_slope
from .defaults import (
    CORRECTION_DEADBAND_K,
    CORRECTION_LIMIT_K,
    CORRECTION_MAX_STEP_S,
    CURVE_WINDOW_MIN_H,
    OUTSIDE_MEAN_S,
    ROOM_BLEND_S,
    ROOM_MARGIN_MAX_K,
    ROOM_MARGIN_STEP_K,
    ROOM_MEAN_S,
    ROOM_SETPOINT_MAX_C,
    ROOM_SETPOINT_MIN_C,
    ROOM_SETPOINT_RESOLUTION_C,
    RETRY_MAX_S,
    outside_ahead_h,
)
from .foreign import ForeignWatch
from .guard import BLOCK_OFF, BLOCK_ON, CURVE_LIMIT, CURVE_ROOM, FOREIGN, NOT_LEARNED, OFF_SETPOINT, OFF_SWITCH, WRITE_EVENT, Guard, GuardInput, GuardResult
from .learned import Learned, values as guard_values
from .limits import ControlSettings, effective_deadband, setpoint_range
from .outside import OutsideForecast, weather_entity
from .rooms import ReturnWatch, RoomTemperature, StateReader, celsius, device_sensors, reported_times, room_temperature
from .state_store import HeatPumpStateStore
from .states import CURVE, HEATING, UNKNOWN
from .ventilation import VentilationWatch
from .writer import FAILED, NOT_ACTIVE, NOTHING_PENDING, Writer, write_step

if TYPE_CHECKING:
    from .samples import Minute

_LOGGER = logging.getLogger(__name__)

# last_reported of the room sensors is read again at least this often (and when a room changed)
REPORTED_EVERY = timedelta(seconds=CORRECTION_MAX_STEP_S)
# Home Assistant's time zone (local day of the write budget) is read again this often
TIMEZONE_EVERY = timedelta(hours=1)
OUTSIDE_MEAN = timedelta(seconds=OUTSIDE_MEAN_S)
ROOM_MEAN = timedelta(seconds=ROOM_MEAN_S)
# Reasons heating is not valid (4) that do not hold the integral part of the correction (9): the room goes on
# telling whether it gets enough while the heat pump makes hot water, defrosts or pauses
FLOWING = ("activity_hot_water", "activity_defrost", "activity_idle", "after_", "bypass")
# Outside temperatures the chart of the hold curve covers and how many observations it shows
CHART_OUTSIDE_C = (-20, 20)
CHART_OBSERVATIONS = 300
# Role of the heat pump's own heating curve slope (start value of the curve, 8)
SLOPE_ROLE = "heating_curve_slope"
# Whether Sunflow writes to a heat pump for real or computes in the shadow (HA sensors, climate attribute mode)
SHADOW = "shadow"
ACTIVE = "active"
# Why nothing is written although Sunflow would (setpoint.held): besides the write layer's spacing and
# budget, the room thermostat block
HELD_BLOCK = "block"


def _time(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


def _float(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


@dataclass(kw_only=True)
class FlowState:
    """What the flow control computed for one heat pump."""

    strategy: str
    # Flow target − hold curve: what the correction adds in all (integral part, room error, band)
    correction_k: float | None
    target_c: float | None
    # Why the integral part of the correction is held
    frozen: tuple[str, ...]
    reason: str | None
    # Outside temperature for the control (measured plus the forecast's change) and the hold curve's flow (8)
    outside_c: float | None = None
    curve_c: float | None = None
    # Measured outside temperature (mean) and the change the forecast expects, None without a forecast
    outside_measured_c: float | None = None
    forecast_change_k: float | None = None
    # Integral part and room error part of the correction (K of flow excess), its gains
    integral_k: float | None = None
    proportional_k: float | None = None
    kp: float | None = None
    ti_h: float | None = None
    # Protection layer (10, 11): set value and writes Sunflow would cause, limits reached
    guard: GuardResult | None = None
    limited: tuple[str, ...] = ()



@dataclass(frozen=True)
class HandBack:
    """What giving Sunflow's own off back needs (11), stored with the state: it must also work after a restart and
    for a heat pump already removed from the configuration."""

    name: str
    targets: WriteTargets
    # The flow target of the last minute, rounded into the limits of the set value (written instead of the lowest one)
    value_c: float | None
    setpoint_label: str
    min_interval_s: int
    eeprom_limit: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "targets": asdict(self.targets), "value_c": self.value_c,
            "setpoint_label": self.setpoint_label, "min_interval_s": self.min_interval_s, "eeprom_limit": self.eeprom_limit,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "HandBack | None":
        if not isinstance(data, dict) or not isinstance(data.get("targets"), dict):
            return None
        try:
            return cls(
                name=str(data.get("name") or ""), targets=WriteTargets(**data["targets"]),
                value_c=float(data["value_c"]) if data.get("value_c") is not None else None,
                setpoint_label=str(data.get("setpoint_label") or ""),
                min_interval_s=int(data.get("min_interval_s") or 300), eeprom_limit=int(data.get("eeprom_limit") or 72),
            )
        except (TypeError, ValueError):
            return None

class FlowShadow:
    """Room correction and flow target of every heat pump, computed each minute, never written."""

    def __init__(self, store: HeatPumpStateStore, client: StateReader | None = None, data_dir: Path | None = None) -> None:
        """Start from the stored state; client reads last_reported of the room sensors and writes to the heat
        pump once that is switched on; data_dir holds eeprom_writes.json (default: the state file's)."""
        self._store = store
        self._client = client
        self._data_dir = data_dir or store.data_dir
        house = store.house
        self._corrections: dict[str, Correction] = {}
        # Strategy each heat pump was computed in last (a change starts the new one without a jump)
        self._active: dict[str, str] = {}
        self._reported: dict[str, datetime | None] = {}
        self._reported_at: datetime | None = None
        self._reported_key: tuple[Any, ...] | None = None
        self.ventilation = VentilationWatch(house.get("ventilation"))
        # Rooms back from unavailable that have not reported for real yet (6)
        self.returns = ReturnWatch()
        # Rooms being aired at the last observation
        self.aired: tuple[str, ...] = ()
        self.room: RoomTemperature | None = None
        # The room temperature for the control: its mean over ROOM_MEAN, None while no room counts (9)
        self.room_c: float | None = None
        self._room_values: list[tuple[datetime, float]] = []
        # The step the room temperature made when its rooms changed, fading (K); the last value with its rooms
        self._room_bias = 0.0
        self._room_last: tuple[datetime, float, tuple[str, ...]] | None = None
        # Outside temperature forecast of the house (7)
        self.forecast = OutsideForecast()
        self.flows: dict[str, FlowState] = {}
        # The last sample of each heat pump (room heating planning, 7: program, outside temperature)
        self.last_minutes: dict[str, "Minute"] = {}
        self._config: SunflowConfig | None = None
        self._observed_at: datetime | None = None
        # Hold curves per heat pump (from the cache until fitted anew), the observations they rest on (computed
        # from the table after a restart), the heat pump's own slope and the measured outside temperature of
        # the last minutes
        self.curves: dict[str, Curve] = {}
        self.knowledge: dict[str, Knowledge] = {}
        for device_id, stored in store.devices.items():
            if (curve := Curve.from_dict(stored.get("curve"))) is not None:
                self.curves[device_id] = curve
        self._slopes: dict[str, float | None] = {}
        self._outside: dict[str, list[tuple[datetime, float]]] = {}
        # When it was last known, or first asked for
        self._outside_at: dict[str, datetime] = {}
        # Protection layer per heat pump and its learned values (from the cache until learned anew)
        self.guards: dict[str, Guard] = {}
        self.learned: dict[str, Learned] = {}
        self.settings: dict[str, ControlSettings] = {}
        # Write layer per heat pump (12) and the heat pumps Sunflow writes to for real: the user's switch
        # (DeviceConfig.flow_active, 4), set every tick; off: shadow
        self.writers: dict[str, Writer] = {}
        self.active: dict[str, bool] = {}
        # Whether the heat pump took the last real write over (12), the last real write of the
        # set value (the self-limit time of the states counts from it)
        self.adopt_checks: dict[str, AdoptCheck] = {}
        self.real_written_at: dict[str, datetime] = {}
        # Real writes failing (device id, set value or block): noted once until one succeeds again
        # (device, block or what) whose write failed: noted once until it goes through
        self._failing: set[tuple[str, Any]] = set()
        # Write budget per heat pump (12), counted virtually in the shadow; the local day needs Home
        # Assistant's time zone (None until read: then the last 24 hours count)
        self.budgets: dict[str, WriteBudget] = {}
        self.tz: tzinfo | None = None
        self._tz_at: datetime | None = None
        for device_id, stored in store.devices.items():
            if (learned := Learned.from_dict(stored.get("learned"))) is not None:
                self.learned[device_id] = learned
        # Writes, starts and stops of this tick: (device id, event)
        # for heat_pump_samples; journal entries (device id, message, warn)
        self.source_events: list[tuple[str, dict[str, Any]]] = []
        self.notes: list[tuple[str, str, bool]] = []
        # Why Sunflow may not control at all now (another Sunflow App runs: the controller's block); set by the app
        self.halt: Callable[[], str | None] | None = None
        # Per heat pump what giving back needs (also stored as "hand" with its state)
        self._hand: dict[str, HandBack] = {}
        # The last real write was sent and failed: it may have arrived all the same (set by _send_call)
        self._unclear = False
        # Real writes that did not go through, per (device id, entity): failures in a row and when the next try may
        # go (12: spacing growing with every failure)
        self._retry: dict[tuple[str, str], tuple[int, datetime]] = {}

    def set_curve(self, device_id: str, curve: Curve, learned: bool = False) -> None:
        """A newly fitted curve; kept as cache with the next save. learned: it changed by what was observed
        (not by the user): what it learned in the direction the integral part had gone moves from there into
        the curve (8)."""
        old, flow = self.curves.get(device_id), self.flows.get(device_id)
        if learned and old is not None and flow is not None and flow.outside_c is not None and self._config is not None and flow.strategy != UNKNOWN:
            x = self._config.house.climate.setpoint_c - flow.outside_c
            self._correction(device_id).learned(curve.hold_k(x) - old.hold_k(x))
        self.curves[device_id] = curve
        self._store.devices.setdefault(device_id, {})["curve"] = curve.as_dict()

    def set_learned(self, device_id: str, learned: Learned) -> None:
        """Newly learned swing, stop margin and heat output range; kept as cache with the next save."""
        self.learned[device_id] = learned
        self._store.devices.setdefault(device_id, {})["learned"] = learned.as_dict()

    def guard(self, device_id: str) -> Guard:
        """The protection layer of one heat pump (from the stored state)."""
        if device_id not in self.guards:
            stored = self._store.devices.get(device_id) or {}
            state = stored.get("guard")
            if isinstance(state, dict) and "limit_for" not in state:
                # Kept beside the protection layer up to 0.84
                state = {**state, "limit_for": stored.get("curve_limit_for")}
            self.guards[device_id] = Guard(state)
        return self.guards[device_id]

    def writer(self, device_id: str) -> Writer:
        """The write layer of one heat pump."""
        return self.writers.setdefault(device_id, Writer())

    def budget(self, device_id: str) -> WriteBudget:
        """The write budget of one heat pump (virtual in the shadow, EepromGuard while writing for real)."""
        return self.budgets.setdefault(device_id, WriteBudget())

    def adopt_check(self, device_id: str) -> AdoptCheck:
        """The check whether the heat pump took the last real write over."""
        return self.adopt_checks.setdefault(device_id, AdoptCheck())

    async def _timezone(self, now: datetime) -> None:
        """Home Assistant's time zone, read again every TIMEZONE_EVERY; the last one stays on a failure."""
        command = getattr(self._client, "command", None)
        if command is None or (self._tz_at is not None and timedelta(0) <= now - self._tz_at < TIMEZONE_EVERY):
            return
        self._tz_at = now
        try:
            self.tz = ZoneInfo((await command("get_config"))["time_zone"])
        except Exception:
            # The last one (or the last 24 hours) keeps counting
            _LOGGER.debug("Time zone of Home Assistant not read", exc_info=True)

    def writing_active(self, device_id: str) -> bool:
        """Sunflow writes to this heat pump for real: the user switched it on (4), Sunflow controls at all (main
        switch "Sunflow steuert") and no other Sunflow App runs."""
        return self.active.get(device_id, False)

    def paused(self, config: SunflowConfig) -> str | None:
        """Why Sunflow writes to no heat pump now, whatever their own switches say; None when it may."""
        if (halted := self.halt() if self.halt is not None else None):
            return halted
        if not config.control.enabled:
            return t("„Sunflow steuert“ ist aus.")
        return None

    def request_write_now(self, device_id: str, now: datetime) -> tuple[bool, str | None, dict[str, Any] | None]:
        """"Write now": accepted (written with the next tick) or why not, and the value pending."""
        if not self.writing_active(device_id):
            return False, NOT_ACTIVE, None
        writer = self.writers.get(device_id)
        pending = writer.pending if writer is not None else None
        if pending is None:
            return False, NOTHING_PENDING, None
        writer.request_now(now)
        return True, None, pending.as_dict()

    def heat_pump_slope(self, device_id: str) -> float | None:
        """The slope of the heat pump's own curve as last read (within the allowed range), None without one."""
        return usable_slope(_float(self._slopes.get(device_id)), self.slope_range(device_id))

    def slope_range(self, device_id: str) -> tuple[float, float]:
        """Range of the slope: that of the heat pump's own slope entity, else the default (8)."""
        return (self.settings.get(device_id) or ControlSettings()).slope_range

    def refresh_curve(self, device_id: str, config: SunflowConfig, now: datetime) -> None:
        """New start values or points of the user: the curve and the flow target at once, not only with the
        next tick (8). The integral part stays; the next tick takes over from here."""
        self._config = config
        device = next((d for d in config.devices if d.id == device_id), None)
        if device is not None and (stored := self._store.devices.get(device_id)) is not None:
            self._learning(device_id, device, stored, now)
        cached = self.curves.get(device_id)
        if device_id in self.knowledge or cached is None or set(cached.residuals) <= set(cached.user_ranges):
            # After a restart a curve resting on observations waits until they are read again; the recorder
            # then fits anew (its key changed)
            self.set_curve(device_id, self.fitted(device_id, config, now))
        flow = self.flows.get(device_id)
        if flow is None or flow.outside_c is None:
            return
        setpoint = config.house.climate.setpoint_c
        curve_c = self.curve(device_id, config, now).flow_c(setpoint, flow.outside_c)
        if flow.curve_c is not None and flow.target_c is not None:
            flow.target_c += curve_c - flow.curve_c
        flow.curve_c = curve_c

    def start(self, device_id: str, config: SunflowConfig) -> Start:
        """Start values of the hold curve (8): the stored ones, else the heat pump's slope, else the heating
        surface type's."""
        device = next((d for d in config.devices if d.id == device_id), None)
        return start_values(
            device.curve_slope_start if device else None, device.curve_shift_start if device else None,
            device.curve_start_source if device else None, config.house.heating_surface, self.heat_pump_slope(device_id),
        )

    @staticmethod
    def user_points(device: DeviceConfig | None) -> list[UserPoint]:
        """The points of the hold curve the user set (8)."""
        return [UserPoint(at=p.at, x_k=p.x_k, excess_k=p.excess_k, share=p.share) for p in (device.curve_points if device else [])]

    def curve_key(self, device_id: str, config: SunflowConfig) -> str:
        """What a fitted curve depends on besides the observations: start values, the user's points, the heating
        surface type and the range of the slope."""
        device = next((d for d in config.devices if d.id == device_id), None)
        start = self.start(device_id, config)
        points = ";".join(f"{p.at.isoformat()},{p.x_k:.2f},{p.excess_k:.2f},{p.share}" for p in self.user_points(device))
        low, high = self.slope_range(device_id)
        return f"{config.house.heating_surface}|{start.slope:.3f}|{start.shift_k:.2f}|{low:.2f}-{high:.2f}|{points}"

    def fitted(self, device_id: str, config: SunflowConfig, now: datetime) -> Curve:
        """The hold curve fitted now from the observations in memory, the user's points and the start values."""
        device = next((d for d in config.devices if d.id == device_id), None)
        return fit(
            self.knowledge.get(device_id), self.user_points(device), self.start(device_id, config), now,
            config.house.heating_surface, self.slope_range(device_id), self.curve_key(device_id, config),
        )

    def fitted_then(self, device_id: str, config: SunflowConfig, cutoff: datetime) -> Curve | None:
        """The hold curve as it was fitted at cutoff, from what was observed by then (test of the house model,
        14.1); None while the observations are not read."""
        knowledge = self.knowledge.get(device_id)
        if knowledge is None:
            return None
        device = next((d for d in config.devices if d.id == device_id), None)
        points = [p for p in self.user_points(device) if p.at <= cutoff]
        return fit(
            knowledge.until_then(cutoff), points, self.start(device_id, config), cutoff,
            config.house.heating_surface, self.slope_range(device_id), self.curve_key(device_id, config),
        )

    def curve(self, device_id: str, config: SunflowConfig, now: datetime) -> Curve:
        """The hold curve in use: the fitted one while it rests on the current start values, else the start."""
        start = self.start(device_id, config)
        learned = self.curves.get(device_id)
        if learned is not None and start.same(learned.start_slope, learned.start_shift_k):
            return learned
        return start_curve(start, now, surface=config.house.heating_surface)

    def outside(self, device_id: str, value: float | None, now: datetime) -> float | None:
        """The measured outside temperature averaged over OUTSIDE_MEAN (7); None without a value in that time."""
        values = [(at, v) for at, v in self._outside.get(device_id, []) if timedelta(0) <= now - at < OUTSIDE_MEAN]
        if value is not None:
            values.append((now, value))
        self._outside[device_id] = values
        return sum(v for _, v in values) / len(values) if values else None

    def _note_outside(self, device_id: str, measured: float | None, entity_id: str | None, stored: dict[str, Any], now: datetime) -> None:
        """A journal entry once the outside temperature is gone: no flow target without it (7); and one when it is back."""
        if measured is not None:
            self._outside_at[device_id] = now
            if stored.pop("outside_missing", None):
                self.notes.append((device_id, t("Außentemperatur wieder da: Sunflow berechnet das Vorlauf-Ziel wieder."), False))
        elif "outside_missing" not in stored and now - self._outside_at.setdefault(device_id, now) >= OUTSIDE_MEAN:
            stored["outside_missing"] = True
            self.notes.append((device_id, t(
                "Keine Außentemperatur ({sensor}): Sunflow berechnet kein Vorlauf-Ziel und lässt den Stellwert stehen.",
                sensor=entity_id or t("kein Sensor gewählt"),
            ), True))

    def _correction(self, device_id: str) -> Correction:
        """The integral part of one heat pump, one for every heating circuit function (9)."""
        if device_id not in self._corrections:
            stored = self._store.devices.get(device_id) or {}
            value = _float(stored.get("correction"))
            if value is None and isinstance(old := stored.get("corrections"), dict):
                # Kept per heating circuit function before: the one of the fixed flow, else any
                value = _float(old.get("fixed")) if "fixed" in old else next((v for v in map(_float, old.values()) if v is not None), None)
            self._corrections[device_id] = Correction(value or 0.0)
        return self._corrections[device_id]

    def _reset_corrections(self, device_id: str, stored: dict[str, Any], now: datetime) -> None:
        """The integral part starts at 0 (taking over, learning begun anew)."""
        correction = self._correction(device_id)
        correction.value_k = 0.0
        correction.hold(now)
        stored.pop("corrections", None)
        stored["correction"] = 0.0

    async def _reported_times(self, config: SunflowConfig, states: dict[str, dict[str, Any]], now: datetime) -> dict[str, datetime | None]:
        """last_reported per room sensor, read again when a room changed or REPORTED_EVERY passed."""
        ids = [room.entity_id for room in config.house.rooms]
        key = tuple((e, (states.get(e) or {}).get("state")) for e in ids)
        if self._client is not None and (
            key != self._reported_key or self._reported_at is None or now - self._reported_at >= REPORTED_EVERY
        ):
            self._reported = await reported_times(self._client, ids, await self._device_sensors(ids))
            self._reported_at, self._reported_key = now, key
        result: dict[str, datetime | None] = {}
        for entity_id in ids:
            fetched = self._reported.get(entity_id)
            # A change seen since is a report as well; without last_reported there is no staleness check
            updated = _time((states.get(entity_id) or {}).get("last_updated"))
            result[entity_id] = max(fetched, updated) if fetched is not None and updated is not None else fetched
        return result

    async def _device_sensors(self, ids: list[str]) -> dict[str, list[str]]:
        """The other sensors of each room sensor's device (6), from the entity registry; none if it cannot be read."""
        registry = getattr(self._client, "get_entity_registry", None)
        if registry is None:
            return {}
        try:
            return device_sensors(await registry(), ids)
        except Exception:
            # Then only the room sensor's own last_reported counts
            _LOGGER.debug("Entity registry not read for the room sensors", exc_info=True)
            return {}

    async def observe(self, config: SunflowConfig, states: dict[str, dict[str, Any]], now: datetime) -> tuple[str, ...]:
        """Ventilation and room temperature of this minute (once per minute); the rooms being aired."""
        if self._observed_at == now:
            return self.aired
        self._config = config
        reported = await self._reported_times(config, states, now)
        self.aired = self.ventilation.update((room.entity_id for room in config.house.rooms), states, now, config.house.fast_change)
        returning = self.returns.update({room.entity_id: celsius(states.get(room.entity_id)) for room in config.house.rooms}, reported, now)
        self.room = room_temperature(config.house.rooms, states, reported, now, self.aired, returning)
        self._room_values = [(at, v) for at, v in self._room_values if timedelta(0) <= now - at < ROOM_MEAN]
        value = self.room.value_c
        if value is not None:
            if (last := self._room_last) is not None:
                self._room_bias *= math.exp(-max((now - last[0]).total_seconds(), 0.0) / ROOM_BLEND_S)
                if last[2] != self.room.used:
                    # Other rooms than a minute ago: what that alone changed is no change of the house
                    self._room_bias += last[1] - value
            self._room_last = (now, value, self.room.used)
            self._room_values.append((now, value + self._room_bias))
            self.room_c = sum(v for _, v in self._room_values) / len(self._room_values)
        else:
            # No room counts: nothing to control by, and the mean starts anew when one is back
            self._room_values, self.room_c, self._room_bias, self._room_last = [], None, 0.0, None
        self._observed_at = now
        return self.aired

    async def tick(
        self,
        config: SunflowConfig,
        states: dict[str, dict[str, Any]],
        minutes: dict[str, tuple[DeviceConfig, "Minute | None"]],
        now: datetime,
    ) -> None:
        """One step: room temperature and forecast, then hold curve, correction and flow target per heat pump."""
        await self.observe(config, states, now)
        await self._timezone(now)
        room = self.room
        assert room is not None
        room_c = self.room_c
        setpoint = config.house.climate.setpoint_c
        surface = config.house.heating_surface
        ahead_h = outside_ahead_h(surface)
        await self.forecast.refresh(self._client, weather_entity(config, states), now)
        change = self.forecast.change(now, ahead_h)
        flows: dict[str, FlowState] = {}
        for device_id, (device, minute) in minutes.items():
            stored = self._store.devices.setdefault(device_id, {})
            if minute is None:
                # Nothing read (node away): the time meanwhile is dropped
                if (active := self._active.get(device_id)) is not None:
                    self._correction(device_id).hold(now)
                flows[device_id] = FlowState(
                    strategy=active or UNKNOWN,
                    correction_k=self._correction(device_id).value_k if active else None,
                    target_c=None, frozen=("no_sample",), reason="no_sample",
                )
                continue
            self.last_minutes[device_id] = minute
            reading, evaluation = minute.reading, minute.evaluation
            self._slopes[device_id] = reading.values.get(SLOPE_ROLE)
            # The user's switch; taking over starts the integral part at 0 (below)
            self._switch(config, device_id, device, minute, stored, now)
            self._learning(device_id, device, stored, now)
            # Why the integral part is held (9): heating not wanted or not possible, no room
            frozen = [r for r in evaluation.frozen if not r.startswith(FLOWING)]
            if room_c is None:
                frozen.append("rooms_missing")
            if config.house.climate.mode == "off":
                frozen.append("mode_off")
            if reading.program == HEATING and not reading.program_allowed:
                # Sunflow writes nothing in this program (5.1)
                frozen.append(f"program_{reading.program_key}")
            strategy = reading.strategy
            curve = self.curve(device_id, config, now)
            kp, ti_h = gains(curve.inertia_h, curve.slope)
            error = setpoint - room_c if room_c is not None else None
            if strategy == UNKNOWN:
                frozen.append("strategy_unknown")
                integral = None
            else:
                correction = self._correction(device_id)
                # Limits reached in the previous minute (10, 11): the integral part does not move beyond them
                last = self.guard(device_id).last
                planned = correction.approach(setpoint, now, ti_h)
                if self._active.get(device_id) != strategy:
                    correction.hold(now)
                    self._active[device_id] = strategy
                up, down = last is not None and last.freeze_up, last is not None and last.freeze_down
                if frozen or error is None or (up and error > 0):
                    correction.hold(now, error)
                else:
                    correction.step(error - planned, now, kp, ti_h, block_up=up, block_down=down)
                integral = correction.value_k
                stored.pop("corrections", None)
                stored["correction"] = round(integral, 4)
            measured = self.outside(device_id, minute.outside_c, now)
            if config.house.climate.mode != "off":
                self._note_outside(device_id, measured, minute.outside_entity, stored, now)
            outside = measured + (change or 0.0) if measured is not None else None
            curve_c = target = proportional = None
            if outside is not None:
                hold = curve.hold_k(setpoint - outside)
                curve_c = setpoint + hold / curve.share
                if integral is not None:
                    proportional = kp * error if error is not None else 0.0
                    low, _ = setpoint_range(surface, minute.control or ControlSettings())
                    excess = banded(hold + integral + proportional, error or 0.0, hold + integral, kp, (low - setpoint) * curve.share)
                    target = setpoint + excess / curve.share
            reason = "no_outside" if curve_c is None else "strategy_unknown" if integral is None else None
            result = await self._guard_step(config, device_id, device, minute, target, room_c, now)
            stored["guard"] = self.guard(device_id).as_dict()
            flows[device_id] = FlowState(
                strategy=strategy, correction_k=target - curve_c if target is not None and curve_c is not None else integral,
                target_c=target, frozen=tuple(sorted(set(frozen))), reason=reason, outside_c=outside, curve_c=curve_c,
                outside_measured_c=measured, forecast_change_k=change if measured is not None else None,
                integral_k=integral, proportional_k=proportional, kp=kp, ti_h=ti_h,
                guard=result, limited=result.limited if result else (),
            )
        self.flows = flows
        for gone in set(self._store.devices) - set(minutes):
            # Removed: what Sunflow switched off goes back first (11); its state stays until that went through
            if await self._give_back_removed(gone, states, now):
                self._store.devices[gone]["guard"] = self.guard(gone).as_dict()
                continue
            self._hand.pop(gone, None)
            del self._store.devices[gone]
            self.curves.pop(gone, None)
            self.knowledge.pop(gone, None)
            self.last_minutes.pop(gone, None)
            self._slopes.pop(gone, None)
            self._outside.pop(gone, None)
            self._outside_at.pop(gone, None)
            self.guards.pop(gone, None)
            self._corrections.pop(gone, None)
            self.writers.pop(gone, None)
            self.budgets.pop(gone, None)
            self.active.pop(gone, None)
            self.adopt_checks.pop(gone, None)
            self.real_written_at.pop(gone, None)
            self._failing = {f for f in self._failing if f[0] != gone}
            self._retry = {k: v for k, v in self._retry.items() if k[0] != gone}
            self.learned.pop(gone, None)
            self.settings.pop(gone, None)
        self._store.house = {
            "ventilation": self.ventilation.as_dict(),
        }
        self._store.save()

    def _learning(self, device_id: str, device: DeviceConfig, stored: dict[str, Any], now: datetime) -> None:
        """Learning the hold curve began (anew) (8): what was observed before no longer counts, the curve is the
        start again and the integral part starts at 0."""
        since = device.curve_learn_since.isoformat() if device.curve_learn_since else None
        if "learn_since" in stored and stored["learn_since"] == since:
            return
        # Also a state that does not name it yet: what it holds belongs to no learning of the hold curve
        stored["learn_since"] = since
        self.knowledge.pop(device_id, None)
        self.curves.pop(device_id, None)
        stored.pop("curve", None)
        stored.pop("curve_used", None)
        self._reset_corrections(device_id, stored, now)

    def _switch(
        self, config: SunflowConfig, device_id: str, device: DeviceConfig, minute: "Minute",
        stored: dict[str, Any], now: datetime,
    ) -> bool:
        """The user's switch (4); True while Sunflow takes the heat pump over (switched on, mode heat).

        Switched on: journal; once in mode heat Sunflow takes over (integral part at 0, protection layer from
        the real values). Switched off: nothing is reset (12), journal; the shadow again. Mode off while
        switched on writes nothing (inactive); back in mode heat Sunflow takes over anew."""
        paused = self.paused(config) if device.flow_active else None
        on = device.flow_active and paused is None
        self.active[device_id] = on
        if paused != stored.get("paused"):
            if paused is not None:
                self.notes.append((device_id, t("Lernen + Regeln pausiert, Sunflow schreibt nichts: {reason}", reason=paused), True))
            elif stored.get("paused") is not None:
                self.notes.append((device_id, t("Lernen + Regeln läuft wieder."), False))
            stored["paused"] = paused
        was_on = stored.get("active") is True
        if on != was_on:
            stored["active"] = on
            if on:
                self.notes.append((device_id, t(
                    "Lernen + Regeln eingeschaltet: Sunflow schreibt ab jetzt den Stellwert (Max T-Vorlauf, bei „Witterungsgeführt“ die Heizkurve) und die Raumthermostat-Sperre an die Wärmepumpe."
                ), True))
            else:
                self.adopt_check(device_id).reset()
                self.writer(device_id).pending = None
                message = t("Regeln ausgeschaltet: Sunflow lernt nur noch. Was zuletzt geschrieben wurde, bleibt (nichts zurückgestellt); hatte Sunflow die Wärmepumpe ausgeschaltet, gibt es sie wieder frei.")
                self.notes.append((device_id, message, True))
        writing = on and config.house.climate.mode == "heat"
        strategy = minute.reading.strategy
        # Another heating circuit function while writing: taken over anew (4); a state that does not name the
        # strategy yet keeps the one it finds
        changed = "writing_strategy" in stored and stored["writing_strategy"] != strategy and strategy != UNKNOWN
        if writing and (stored.get("writing") is not True or changed):
            self._adopt(device_id, minute, stored, now)
        stored["writing"] = writing
        if strategy != UNKNOWN or "writing_strategy" not in stored:
            stored["writing_strategy"] = strategy
        return writing

    def _adopt(self, device_id: str, minute: "Minute", stored: dict[str, Any], now: datetime) -> None:
        """Taking over (4, 9): the integral part starts at 0 - the flow target is hold curve plus room error from
        the first minute, whatever the heat pump was set to before. The protection layer starts from the real set
        value and block; written is only what the rules ask for. With the heat pump's own curve Sunflow then
        writes its room setpoint and Max T-Vorlauf (5.1, _curve_writes)."""
        reading = minute.reading
        self.guard(device_id).adopt(reading, now)
        self._reset_corrections(device_id, stored, now)
        writer = self.writer(device_id)
        writer.pending, writer.manual_at = None, None
        self.adopt_check(device_id).reset()
        actual = reading.set_value
        if reading.setpoint_kind == CURVE:
            message = t(
                "Sunflow übernimmt die Wärmepumpe (witterungsgeführt): Vorlauf-Soll ihrer Kurve {value} °C wie vorgefunden. Sunflow setzt Max T-Vorlauf auf die Obergrenze und Raumsoll 1 auf den Raum-Soll; die Heizkurve schreibt es, wenn die Regeln es verlangen.",
                value=number(actual) if actual is not None else "–",
            )
        else:
            message = t(
                "Sunflow übernimmt die Wärmepumpe: Max T-Vorlauf {value} °C wie vorgefunden. Das Vorlauf-Ziel folgt ab jetzt Kennlinie und Raum; geschrieben wird, wenn die Regeln es verlangen.",
                value=number(actual) if actual is not None else "–",
            )
        if self.guard(device_id).block_reason == FOREIGN:
            message = t("{message} Die Raumthermostat-Sperre ist gesetzt, nicht von Sunflow: Sunflow hebt sie nicht auf.", message=message)
        if reading.adaptation:
            message = t("{message} Die Heizkurvenadaption der Wärmepumpe ist an: sie kann die Heizkurve selbst ändern.", message=message)
        self.notes.append((device_id, message, False))

    async def _curve_writes(
        self, config: SunflowConfig, device_id: str, device: DeviceConfig, minute: "Minute", settings: ControlSettings,
        targets: WriteTargets, now: datetime,
    ) -> None:
        """With the heat pump's own curve, writing for real (5.1): its room setpoint follows the room setpoint, Max
        T-Vorlauf stands at the upper limit of the set value (after taking over and when that limit changes). Only
        in the programs whose room setpoint Sunflow writes; a failed write is tried again with growing spacing (_send),
        one that never showed as often as WRITE_TRIES (12, foreign.py)."""
        reading, own = minute.reading, settings.own_curve
        if reading.setpoint_kind != CURVE or own is None or reading.program != HEATING or not reading.program_allowed:
            return
        guard = self.guard(device_id)
        budget = self.budget(device_id)

        async def write(watch: ForeignWatch, value: float, call: PlannedCall | None, role: str, last: datetime | None) -> bool:
            # Like the set value (12): the minimum spacing from the last write of the same value, within the budget;
            # someone else changing it again and again is not answered every minute
            spaced = last is None or now - last >= timedelta(seconds=settings.min_interval_s)
            if not spaced or watch.refused(value) or budget.check(False, now) is not None:
                return False
            error = await self._send(device_id, device, call, settings.label(role), settings, now)
            if error is None or self._unclear:
                # The change to it is Sunflow's own, also should it have arrived without an answer
                watch.expect(value, now, accepted=error is None)
            if error is None:
                budget.wrote(now)
            return error is None

        room = own.room(config.house.climate.setpoint_c)
        current = guard.curve_room_c if guard.curve_room_c is not None else reading.curve_room_c
        differs = current is None or abs(current - room) > own.room_step / 2 + 1e-9
        if differs and await write(guard.foreign_room, room, targets.room_call(room), "curve_room_setpoint", guard.room_written_at):
            guard.curve_room_c, guard.room_written_at = room, now
            self._curve_event(device_id, CURVE_ROOM, room, current, now)
        _, high = setpoint_range(config.house.heating_surface, settings)
        limit = guard.limit_c
        if guard.limit_for != high and await write(guard.foreign, high, targets.setpoint_call(high), "max_flow_setpoint", guard.limit_written_at):
            guard.limit_c, guard.limit_for, guard.limit_written_at = high, high, now
            self._curve_event(device_id, CURVE_LIMIT, high, limit, now)

    def _curve_event(self, device_id: str, reason: str, value: float, before: float | None, now: datetime) -> None:
        event = {"at": now.astimezone(UTC).isoformat(), "kind": WRITE_EVENT, "reason": reason, "value_c": value, "from_c": before, "shadow": False}
        self.source_events.append((device_id, event))

    async def _send(
        self, device_id: str, device: DeviceConfig, call: PlannedCall | None, what: str, settings: ControlSettings, now: datetime,
        wait: bool = True, reserve: int = 0,
    ) -> str | None:
        """Write one call to the heat pump for real (_send_call with the heat pump's settings)."""
        limit = settings.budget.per_day + settings.budget.emergency_per_day
        return await self._send_call(device_id, device.name, call, what, settings.min_interval_s, limit, now, wait, reserve)

    async def _send_call(
        self, device_id: str, name: str, call: PlannedCall | None, what: str, min_interval_s: int, eeprom_limit: int,
        now: datetime, wait: bool = True, reserve: int = 0,
    ) -> str | None:
        """Write one call to the heat pump for real; the error, noted once, or None when it went through (or the
        entity has the value already: nothing goes to the EEPROM then).

        After a failure the same entity is tried again only after the minimum spacing, doubled with every further
        failure (at most RETRY_MAX); a write whose outcome is unclear (no answer in time) may have been stored and
        counts as one in the EEPROM count (12). wait=False: tried at once, also within the spacing (when stopping, "write
        now")."""
        error: str | None = None
        self._unclear = False
        key = (device_id, call.entity_id or what) if call is not None else (device_id, what)
        if call is None:
            error = t("keine Entität zum Schreiben")
        elif self._client is None or not hasattr(self._client, "call_service"):
            error = t("keine Verbindung zu Home Assistant")
        elif wait and (retry := self._retry.get(key)) is not None and now < retry[1]:
            return t("wartet nach einem Fehler bis {time}", time=retry[1].astimezone().strftime("%H:%M"))
        else:
            guard_eeprom = EepromGuard(self._data_dir, eeprom_limit)
            states = await self._state_now(call.entity_id)
            try:
                await execute(self._client, [call], states, guard_eeprom, dry_run=False, at=now, reserve=reserve)  # type: ignore[arg-type]
            except Exception as err:  # noqa: BLE001 - any failure takes the write back
                _LOGGER.warning("%s: writing %s failed: %s", name, call.entity_id, err)
                error = str(err) or type(err).__name__
                # Sent: no answer, a lost connection or an error on the way back tell nothing about the heat pump
                self._unclear = True
            else:
                if call.status not in ("done", "skipped"):
                    error = failure(call)
        if error is not None:
            _LOGGER.info("%s: %s not written: %s", name, call.entity_id if call else what, error)
            if call is not None:
                failures = self._retry.get(key, (0, now))[0] + 1
                spacing = min(min_interval_s * 2 ** (failures - 1), RETRY_MAX_S)
                self._retry[key] = (failures, now + timedelta(seconds=spacing))
            if key not in self._failing:
                self._failing.add(key)
                self.notes.append((device_id, t("{what} nicht geschrieben ({error}); Sunflow versucht es wieder, wenn die Regeln es verlangen.", what=what, error=error), True))
            return error
        self._retry.pop(key, None)
        self._failing.discard(key)
        return None

    async def _state_now(self, entity_id: str | None) -> dict[str, dict[str, Any]]:
        """The entity as Home Assistant has it right now: it takes a call for an unavailable one without an error, and
        the states of the minute bridge gaps. Empty without an answer: the write itself tells then."""
        if entity_id is None:
            return {}
        try:
            return {entity_id: await self._client.get_state(entity_id) or {}}  # type: ignore[union-attr]
        except HAError as err:
            _LOGGER.debug("State of %s before writing unknown: %s", entity_id, err)
            return {}

    async def _guard_step(
        self, config: SunflowConfig, device_id: str, device: DeviceConfig, minute: "Minute",
        target: float | None, room_c: float | None, now: datetime,
    ) -> GuardResult | None:
        """The protection layer for this minute: set value and writes Sunflow causes (in the shadow virtually)."""
        guard = self.guard(device_id)
        settings = minute.control or ControlSettings()
        values = guard_values(settings, self.learned.get(device_id))
        # A change of the set value below the plant's own swing does not show in its flow; the user may want a larger one (12)
        settings = replace(settings, deadband=effective_deadband(settings, values.steady_swing))
        self.settings[device_id] = settings
        active = self.writing_active(device_id)
        targets = minute.targets or WriteTargets()
        budget = self.budget(device_id)
        budget.limits, budget.tz = settings.budget, self.tz
        self._budget_log(budget, active, targets, settings)
        data = GuardInput(
            at=now, reading=minute.reading, evaluation=minute.evaluation, settings=settings,
            values=values,
            tv_peak_c=minute.tv_peak_c, target_c=target,
            room_c=room_c, plan_c=config.house.climate.setpoint_c, mode=config.house.climate.mode,
            surface=config.house.heating_surface,
        )
        self._keep_hand(config, device_id, device, targets, settings, target)
        reasons = Guard.inactive_reasons(data)
        if not active or (reasons and not (reasons == [NOT_LEARNED] and guard.off_via == OFF_SWITCH)):
            # Not controlling (mode off, fault, values missing, writing off or paused): Sunflow's own off goes back,
            # before the shadow step works on the block virtually (11). The block goes by the room, learned or not
            await self._hand_back(device_id, now)
        if active:
            self._check_adopted(device_id, guard, minute, settings, now)
            if not reasons:
                # Only while Sunflow controls (12): not in mode off, with a fault or without the values it needs; before
                # the set value, which the heat pump's own curve reckons with this room setpoint
                await self._curve_writes(config, device_id, device, minute, settings, targets, now)
        before = guard.snapshot()
        try:
            result = write_step(guard, self.writer(device_id), data, active=active, budget=budget)
        except Exception:
            # The flow target goes on without it
            _LOGGER.exception("%s: protection layer failed", device.name)
            return None
        if active:
            await self._write(device_id, device, guard, result, targets, settings, before, now)
        for event in (*result.events, *result.writes):
            self.source_events.append((device_id, event))
        for message, warn in result.notes:
            self.notes.append((device_id, message, warn))
        return result

    def _budget_log(self, budget: WriteBudget, active: bool, targets: WriteTargets, settings: ControlSettings) -> None:
        """Writing for real the writes EepromGuard records count; in the shadow the virtual ones (seeded anew
        from the events by the recorder after switching back)."""
        if active and targets.counted:
            if not isinstance(budget.log, EepromLog) or budget.log.entity_ids != targets.counted:
                limit = settings.budget.per_day + settings.budget.emergency_per_day
                budget.log = EepromLog(EepromGuard(self._data_dir, limit), targets.counted)
        elif not active and not isinstance(budget.log, VirtualLog):
            budget.log = VirtualLog()

    def _check_adopted(self, device_id: str, guard: Guard, minute: "Minute", settings: ControlSettings, now: datetime) -> None:
        """After adopt_delay: did the heat pump take the last real write over (journal when not)."""
        check = self.adopt_check(device_id)
        outcome = check.step(now, minute.reading, settings.adopt_delay_s, settings.deadband)
        if check.state == MISSING and check.checked_at == now:
            guard.not_adopted(minute.reading)
        for message, warn in outcome.notes or []:
            self.notes.append((device_id, message, warn))

    async def _write(
        self, device_id: str, device: DeviceConfig, guard: Guard, result: GuardResult, targets: WriteTargets,
        settings: ControlSettings, before: dict[str, Any], now: datetime,
    ) -> None:
        """The writes of this minute go to the heat pump: the set value (EEPROM, EepromGuard) and the block.

        A write that cannot be made (no entity, no connection, refused, EEPROM limit) is taken back - the
        state stays as before, so the rules ask for it again - and noted in the journal."""
        for event in [w for w in result.writes if w.get("shadow") is False]:
            block = event.get("reason") in (BLOCK_ON, BLOCK_OFF)
            by_setpoint = block and event.get("via") == OFF_SETPOINT
            if by_setpoint:
                # Off or on again by the set value (11)
                call = targets.setpoint_call(float(event["value_c"]))
                what = settings.label("max_flow_setpoint")
            elif block:
                call = targets.block_call(bool(event.get("block")))
                what = t("Raumthermostat-Sperre")
            elif event.get("reason") in SETPOINT_REASONS and event.get("slope") is not None:
                # The heat pump's own curve: the set value as its slope (5.1)
                call = targets.slope_call(float(event["slope"]))
                what = settings.label("heating_curve_slope")
            elif event.get("reason") in SETPOINT_REASONS:
                call = targets.setpoint_call(float(event["value_c"]))
                what = settings.label("max_flow_setpoint")
            else:
                continue
            if block and event.get("block"):
                # Kept before it goes out: the App may be stopped or killed before the answer
                guard.switching_off()
                self._store.devices.setdefault(device_id, {})["guard"] = guard.as_dict()
                self._store.save()
            manual = event.get("manual") is True
            # Switching on again is worth a write beyond the day's limit
            extra = -EXTRA_WRITES if by_setpoint and not event.get("block") else 0
            if await self._send(device_id, device, call, what, settings, now, wait=not manual, reserve=extra) is not None:
                note = guard.undo(result, event, before)
                retry = self._retry.get((device_id, call.entity_id or what)) if call is not None else None
                result.wait = {"reason": FAILED, "until": retry[1] if retry is not None else None, "causes": []}
                if self._unclear:
                    guard.unclear(event, note, now)
                if manual and result.manual is not None:
                    result.manual.update(done=False, reason=FAILED)
                continue
            if block and not event.get("block"):
                guard.released(now)
            if not block or by_setpoint:
                own = settings.own_curve
                written = (
                    Written(value=float(event["slope"]), step=own.slope_step, curve=True)
                    if event.get("slope") is not None and own is not None and not by_setpoint
                    else Written(value=float(event["value_c"]), step=settings.step)
                )
                self.adopt_check(device_id).wrote(float(event["value_c"]), now, written)
                self.real_written_at[device_id] = now

    def _keep_hand(
        self, config: SunflowConfig, device_id: str, device: DeviceConfig, targets: WriteTargets, settings: ControlSettings,
        target: float | None,
    ) -> None:
        """What giving back needs, from this minute; stored with the state when it changed."""
        if targets.block_call(False) is None and (known := self._hand_record(device_id)) is not None:
            # The block's entity is missing just now (integration loading, entity disabled): the last known one stays
            targets = replace(
                targets, block_entity=known.targets.block_entity, block_on=known.targets.block_on, block_off=known.targets.block_off,
            )
        value = None
        if target is not None:
            low, high = setpoint_range(config.house.heating_surface, settings)
            value = round(min(max(round(target / settings.step) * settings.step, low), high), 3)
        hand = HandBack(
            name=device.name, targets=targets, value_c=value, setpoint_label=settings.label("max_flow_setpoint"),
            min_interval_s=settings.min_interval_s, eeprom_limit=settings.budget.per_day + settings.budget.emergency_per_day,
        )
        self._hand[device_id] = hand
        stored = self._store.devices.setdefault(device_id, {})
        if stored.get("hand") != (data := hand.as_dict()):
            stored["hand"] = data

    async def _give_back_removed(self, device_id: str, states: dict[str, dict[str, Any]], now: datetime) -> bool:
        """A removed heat pump: give Sunflow's own off back; True while that is still open. Its readings are gone
        with it, so the block's entity itself tells whether the release arrived."""
        guard, hand = self.guard(device_id), self._hand_record(device_id)
        if hand is None:
            return False
        state = states.get(hand.targets.block_entity or "")
        if guard.release_at is not None and state is not None:
            shown = {hand.targets.block_on: True, hand.targets.block_off: False}.get(state.get("state"))
            notes: list[tuple[str, bool]] = []
            guard.follow_release(shown, now, notes)
            self.notes += [(device_id, message, warn) for message, warn in notes]
        await self._hand_back(device_id, now)
        if guard.off_real:
            return guard.off_via == OFF_SETPOINT or hand.targets.block_call(False) is not None
        # Without the entity in Home Assistant nothing can show the release any more
        return guard.release_at is not None and state is not None

    def _hand_record(self, device_id: str) -> HandBack | None:
        """What giving back needs: from this run, else as stored (after a restart, also for a removed heat pump)."""
        if (hand := self._hand.get(device_id)) is None:
            hand = HandBack.from_dict((self._store.devices.get(device_id) or {}).get("hand"))
            if hand is not None:
                self._hand[device_id] = hand
        return hand

    def _giving_back(self, device_id: str, now: datetime, last: bool = False) -> tuple[Guard, HandBack, dict[str, Any], PlannedCall] | None:
        """How Sunflow's own off goes back (11): release the block, or write the flow target instead of the lowest set
        value; None without one, or with nowhere to write (it stays Sunflow's own until there is an entity)."""
        guard = self.guards.get(device_id) or (self.guard(device_id) if device_id in self._store.devices else None)
        if guard is None or not (guard.off_real or (last and guard.release_at is not None)) or (hand := self._hand_record(device_id)) is None:
            return None
        if (event := guard.hand_back(now, hand.value_c)) is None:
            return None
        by_setpoint = event.get("via") == OFF_SETPOINT
        call = hand.targets.setpoint_call(float(event["value_c"])) if by_setpoint else hand.targets.block_call(False)
        return (guard, hand, event, call) if call is not None else None

    async def _hand_back(self, device_id: str, now: datetime, wait: bool = True) -> None:
        """Give Sunflow's own off back (11). Tried again (with the spacing after a failure) until it goes through;
        wait=False when stopping."""
        if (giving := self._giving_back(device_id, now, last=not wait)) is None:
            return
        guard, hand, event, call = giving
        by_setpoint = event.get("via") == OFF_SETPOINT
        what = hand.setpoint_label if by_setpoint else t("Raumthermostat-Sperre")
        if await self._send_call(
            device_id, hand.name, call, what, hand.min_interval_s, hand.eeprom_limit, now, wait, -EXTRA_WRITES if by_setpoint else 0,
        ) is not None:
            if self._unclear:
                guard.unclear(event, None, now)
            return
        again = guard.release_tries > 0
        guard.handed_back(event, now)
        self._store.devices.setdefault(device_id, {})["guard"] = guard.as_dict()
        self.source_events.append((device_id, event))
        if again:
            # Noted with the first try
            return
        self.notes.append((device_id, t("Sunflow regelt nicht mehr: Wärmepumpe wieder freigegeben ({what}).", what=(
            t("Stellwert {value} °C", value=number(float(event["value_c"]))) if by_setpoint else t("Raumthermostat-Sperre aufgehoben")
        )), True))

    def _handed(self) -> list[str]:
        """The heat pumps with what giving back needs, also those of an earlier run and removed ones."""
        return sorted(set(self._hand) | {d for d, v in self._store.devices.items() if v.get("hand")})

    def fallback_calls(self, now: datetime) -> list[dict[str, Any]]:
        """What gives every own off back while the App does not answer (11): run by the integration's watchdog."""
        return [service_call(giving[3]) for d in self._handed() if (giving := self._giving_back(d, now, last=True)) is not None]

    async def hand_back_all(self, now: datetime) -> None:
        """Sunflow stops: every own off is given back at once (11), also within the spacing after a failure."""
        for device_id in self._handed():
            try:
                await self._hand_back(device_id, now, wait=False)
            except Exception:
                _LOGGER.exception("Giving the heat pump back failed")
        self._store.save()

    # Status

    def summary_notes(self, names: dict[str, str], now: datetime) -> list[str]:
        """For the setup summary: heat pumps whose set value someone else changes."""
        notes = []
        for device_id, guard in self.guards.items():
            name = names.get(device_id)
            if name is None:
                continue
            for watch in (guard.foreign, guard.foreign_slope, guard.foreign_room):
                status = watch.status(now)
                episode = watch.episode
                if status["episode"] is None or episode is None:
                    continue
                minutes = max(0, round((now - episode.last_at).total_seconds() / 60))
                ago = t("{n} min", n=minutes) if minutes < 120 else t("{n} h", n=round(minutes / 60))
                notes.append(t(
                    "{name}: {what} wird von außen geändert, nicht von Sunflow ({n}× geändert, zuletzt vor {ago}) – andere Regler abschalten, die ihn schreiben.",
                    name=name, what=watch.label(), n=episode.count, ago=ago,
                ))
        return notes

    def house_status(self, config: SunflowConfig | None = None) -> dict[str, Any]:
        """Room setpoint, mode and room temperature for the climate entity and the UI."""
        return climate_status(config or self._config, self.room, self.ventilation, shadow=not any(self.active.values()))

    def flow_status(self, device_id: str) -> dict[str, Any] | None:
        """Hold curve, correction and flow target of one heat pump (shadow: nothing is written)."""
        flow = self.flows.get(device_id)
        if flow is None:
            return None
        surface = self._config.house.heating_surface if self._config else None
        now = self._observed_at or datetime.now(UTC)

        def rounded(value: float | None, digits: int = 2) -> float | None:
            return round(value, digits) if value is not None else None

        return {
            "shadow": not self.writing_active(device_id),
            "strategy": flow.strategy,
            "correction_k": rounded(flow.correction_k, 3),
            "target_c": rounded(flow.target_c),
            "frozen": list(flow.frozen),
            "reason": flow.reason,
            # Hold curve (8): outside temperature for the control, the curve's flow and the curve in use
            "outside_c": rounded(flow.outside_c),
            "curve_c": rounded(flow.curve_c),
            "curve": self.curve(device_id, self._config, now).status() if self._config else None,
            # Outside temperature (7): measured (mean) and the change the forecast expects (None: no forecast)
            "outside_measured_c": rounded(flow.outside_measured_c),
            "forecast": self.forecast.status(now, outside_ahead_h(surface)) | {"change_k": rounded(flow.forecast_change_k)},
            # Correction (9): integral part and room error part as flow excess, the room temperature it controls by
            "integral_k": rounded(flow.integral_k, 3),
            "proportional_k": rounded(flow.proportional_k, 3),
            "room_c": rounded(self.room_c),
            # The heat pump's own slope as read now (offered to read in again as start value)
            "heat_pump_slope": self.heat_pump_slope(device_id),
            "surface": surface,
            "parameters": {
                "kp": rounded(flow.kp), "ti_h": rounded(flow.ti_h, 1), "deadband_k": CORRECTION_DEADBAND_K, "limit_k": CORRECTION_LIMIT_K,
            },
            # Limits the integral part does not move beyond (10, 11); the direction in guard.freeze_up/down
            "limited": list(flow.limited),
            "guard": self.guard_status(device_id),
            "setpoint": self.setpoint_status(device_id),
        }

    def curve_chart(self, device_id: str, config: SunflowConfig, now: datetime) -> dict[str, Any]:
        """The hold curve for the chart (16): flow while the heating circuit is served over the outside
        temperature at the room setpoint - the curve, the start curve, per range of the outside temperature a
        handle the user can set, the observations behind them and where the house is now."""
        device = next((d for d in config.devices if d.id == device_id), None)
        curve = self.curve(device_id, config, now)
        setpoint = config.house.climate.setpoint_c
        share = curve.share
        knowledge = self.knowledge.get(device_id)
        low_c, high_c = CHART_OUTSIDE_C
        outside = list(range(low_c, high_c + 1))

        def start_c(a: float) -> float:
            return setpoint + (curve.start_slope * (setpoint - a) + curve.start_shift_k) / share

        handles = []
        for index in range(range_of(setpoint - high_c), range_of(setpoint - low_c) + 1):
            a = setpoint - range_center(index)
            if low_c <= a <= high_c:
                handles.append({
                    "outside_c": round(a, 2), "flow_c": round(curve.flow_c(setpoint, a), 2),
                    "hours": round(curve.weights.get(index, 0.0), 1), "user": index in curve.user_ranges,
                })
        observations = sorted(
            (o for kept in (knowledge.ranges.values() if knowledge is not None else ()) for o in kept), key=lambda o: o[0],
        )[-CHART_OBSERVATIONS:]
        latest = knowledge.latest if knowledge is not None else None
        flow = self.flows.get(device_id)
        settings = self.settings.get(device_id) or ControlSettings()
        limits = setpoint_range(config.house.heating_surface, settings)
        return {
            "setpoint_c": setpoint, "share": round(share, 2), "inertia_h": round(curve.inertia_h),
            "since": device.curve_learn_since.isoformat() if device and device.curve_learn_since else None,
            "hours": round(curve.hours, 1), "learned_pct": round(100 * curve.learned_share),
            # Hours in a row with room and outside temperature before the first observation
            "window_min_h": CURVE_WINDOW_MIN_H,
            "limits": {"min_c": limits[0], "max_c": limits[1]},
            "curve": [{"outside_c": a, "flow_c": round(curve.flow_c(setpoint, a), 2)} for a in outside],
            "start": [{"outside_c": a, "flow_c": round(start_c(a), 2)} for a in (low_c, high_c)],
            "handles": handles,
            # What held the room in each observation: its flow excess less what its drift took, at the setpoint
            "observations": [
                {"at": at.isoformat(), "outside_c": round(setpoint - x, 2), "flow_c": round(setpoint + (y - curve.inertia_h * drift) / share, 2)}
                for at, x, y, drift, _ in observations
            ],
            "points": [
                {"at": p.at.isoformat(), "outside_c": round(setpoint - p.x_k, 2), "flow_c": round(setpoint + p.excess_at(share) / share, 2)}
                for p in self.user_points(device)
            ],
            "now": {
                "outside_c": round(flow.outside_c, 2), "flow_c": round(curve.flow_c(setpoint, flow.outside_c), 2),
                "target_c": round(flow.target_c, 2) if flow.target_c is not None else None,
            } if flow is not None and flow.outside_c is not None else None,
            # The last hours: how the room drifted and how far the flow was above what holds it
            "latest": {
                "at": latest[0].isoformat(), "drift_k_h": round(latest[3], 3), "surplus_k": round(curve.inertia_h * latest[3] / share, 2),
            } if latest is not None else None,
        }

    def mode(self, device_id: str) -> str:
        """Shadow or active: the one mark of the HA sensors and the climate attributes (16)."""
        return ACTIVE if self.writing_active(device_id) else SHADOW

    def setpoint_status(self, device_id: str) -> dict[str, Any]:
        """The set value for the HA sensors "Stellwert" and "Schreibvorgänge heute" (16).

        written: the last written set value (in the shadow the virtual one), a foreign change taken over
        with reason foreign; None until a value is known. pending: a value waiting, with when it is due and
        why it is wanted. held: why it waits (spacing, budget) or why nothing is written although Sunflow
        would (block). writes_today: writes of the set value on the local day, None until the
        writes before this run are counted and Home Assistant's time zone is known (never a premature 0).
        """
        guard = self.guards.get(device_id)
        flow = self.flows.get(device_id)
        result = flow.guard if flow is not None else None
        pending = result.pending if result is not None else None
        held: str | None = pending.held if pending is not None else None
        if held is None and guard is not None and result is not None:
            if guard.block:
                held = HELD_BLOCK
        writes_today: int | None = None
        budget = self.budgets.get(device_id)
        # The budget's own time zone (set each tick from Home Assistant's): without it the last 24 hours count
        if budget is not None and budget.seeded and budget.tz is not None:
            writes_today = budget.used(self._observed_at or datetime.now(UTC))[0]
        return {
            "mode": self.mode(device_id),
            "written_c": guard.written_c if guard is not None else None,
            # Without a reason the value is only what the heat pump shows (the write did not arrive)
            "written_at": guard.written_at.astimezone(UTC).isoformat()
            if guard is not None and guard.written_at and guard.written_reason else None,
            "written_reason": guard.written_reason if guard is not None else None,
            "pending_c": pending.value_c if pending is not None else None,
            "pending_at": pending.due_at.astimezone(UTC).isoformat() if pending is not None and pending.due_at else None,
            "pending_reason": pending.reason if pending is not None else None,
            "held": held,
            "held_budget": pending.budget if pending is not None else None,
            "writes_today": writes_today,
            # How the set value goes to the heat pump (5): "direct" (Max T-Vorlauf) or "curve" (its own curve)
            "kind": minute.reading.setpoint_kind if (minute := self.last_minutes.get(device_id)) is not None else None,
            "curve": self._curve_status(device_id),
        }

    def _curve_status(self, device_id: str) -> dict[str, Any] | None:
        """With the heat pump's own curve (5.1): its parameters as it shows them, the flow setpoint they give at its
        outside temperature, Max T-Vorlauf, and the parameters Sunflow writes (or would write)."""
        minute = self.last_minutes.get(device_id)
        if minute is None or minute.reading.setpoint_kind != CURVE:
            return None
        reading, guard = minute.reading, self.guards.get(device_id)
        last = next((e for e in reversed(guard.recent_writes) if e.get("slope") is not None), None) if guard is not None else None
        return {
            "slope": reading.curve_slope, "room_c": reading.curve_room_c, "outside_c": reading.curve_outside_c,
            "flow_c": reading.curve_flow_c, "max_c": reading.values.get("max_flow_setpoint"),
            "program_allowed": reading.program_allowed, "heating_limit_c": reading.heating_limit_c, "adaptation": reading.adaptation,
            "written_slope": last.get("slope") if last is not None else None,
            "room_written_c": guard.curve_room_c if guard is not None else None,
            "max_written_c": guard.limit_c if guard is not None else None,
        }

    def guard_status(self, device_id: str) -> dict[str, Any] | None:
        """Set value and writes Sunflow causes or would cause (10, 11), learned values and compressor stops."""
        flow = self.flows.get(device_id)
        guard = self.guards.get(device_id)
        result = flow.guard if flow else None
        if guard is None or result is None:
            return None
        settings = self.settings.get(device_id) or ControlSettings()
        learned = self.learned.get(device_id)
        now = self._observed_at or datetime.now(UTC)
        writer = self.writers.get(device_id)
        return {
            "shadow": not self.writing_active(device_id),
            "phase": result.phase,
            "inactive": list(result.inactive),
            "setpoint_c": result.setpoint_c,
            "desired_c": result.desired_c,
            "floor_c": result.floor_c,
            "min_c": result.limits[0] if result.limits else None,
            "max_c": result.limits[1] if result.limits else None,
            "limited": list(result.limited),
            "freeze_up": result.freeze_up,
            "freeze_down": result.freeze_down,
            "off_since": result.off_since.isoformat() if result.off_since else None,
            "restart_at": result.restart_at.isoformat() if result.restart_at else None,
            "run_since": guard.run_since.isoformat() if guard.run_since else None,
            "block": guard.block,
            "block_since": guard.block_at.isoformat() if guard.block_at else None,
            "block_reason": guard.block_reason,
            "written_at": guard.written_at.isoformat() if guard.written_at else None,
            # Write layer (12): a value waiting for the spacing or the budget, the last "write now"
            "pending": result.pending.as_dict() if result.pending else None,
            # Why the set value is not the flow target now and until when (12): reason, until, causes
            "wait": {**result.wait, "until": result.wait["until"].isoformat() if result.wait.get("until") else None}
            if result.wait else None,
            "write_now": {
                "requested_at": writer.manual_at.isoformat() if writer.manual_at else None,
                "last": writer.manual_result,
            } if writer is not None else None,
            # Budget (12): used today and in the last hour, left, what it holds back (virtual in the shadow)
            "budget": self.budget(device_id).status(now, virtual=not self.writing_active(device_id)),
            # Foreign writers (12): the running episode and the latest foreign changes; with the heat pump's own
            # curve also of its slope and room setpoint (5.1)
            "foreign": guard.foreign.status(now),
            "foreign_slope": guard.foreign_slope.status(now),
            "foreign_room": guard.foreign_room.status(now),
            # Writing for real (12): whether the heat pump took the last write over
            "adopt": self.adopt_checks[device_id].status() if device_id in self.adopt_checks else None,
            "writes": list(reversed(guard.recent_writes)),
            "values": guard_values(settings, learned).as_dict(),
            "learned": learned.as_dict() if learned else None,
            "parameters": {
                "deadband_k": settings.deadband, "step_k": settings.step, "block_min_s": settings.block_min_s,
                "min_interval_s": settings.min_interval_s, "protect_interval_s": settings.protect_interval_s,
            },
        }


def climate_status(
    config: SunflowConfig | None,
    room: RoomTemperature | None,
    ventilation: VentilationWatch | None = None,
    shadow: bool = True,
) -> dict[str, Any]:
    """Room setpoint, its range, mode, room temperature, fast changes of rooms."""
    climate = config.house.climate if config is not None else None
    return {
        "setpoint_c": climate.setpoint_c if climate else None,
        "mode": climate.mode if climate else None,
        "min_c": ROOM_SETPOINT_MIN_C,
        "max_c": ROOM_SETPOINT_MAX_C,
        "step_c": ROOM_SETPOINT_RESOLUTION_C,
        # Margin of the planning around the setpoint (6; used by the planning, 14)
        "preheat_k": climate.preheat_k if climate else None,
        "lower_k": climate.lower_k if climate else None,
        "margin_max_k": ROOM_MARGIN_MAX_K,
        "margin_step_k": ROOM_MARGIN_STEP_K,
        "room_c": round(room.value_c, 2) if room and room.value_c is not None else None,
        "rooms_used": list(room.used) if room else [],
        "rooms_missing": list(room.missing) if room else [],
        "rooms_stale": list(room.stale) if room else [],
        # Of those: shows a temperature no room can have
        "rooms_implausible": list(room.implausible) if room else [],
        "rooms_ventilated": list(room.ventilated) if room else [],
        # Fast changes (6): rooms being aired and events that ended within the last 24 h, newest first
        "ventilation": [e.as_dict() for e in ventilation.active.values()] if ventilation else [],
        "ventilation_recent": [e.as_dict() for e in reversed(ventilation.recent)] if ventilation else [],
        # The controller follows the plan target later (17) (the plan itself: GET /plan, house); until then the setpoint
        "plan_target_c": climate.setpoint_c if climate else None,
        # No heat pump is written to for real (the mark per heat pump is in its flow status, setpoint.mode)
        "shadow": shadow,
    }
