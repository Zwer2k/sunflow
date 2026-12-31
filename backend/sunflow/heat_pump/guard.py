"""Protection layer of the set value (design/heat_pump.md, 5, 10, 11).

Turns the flow target into the set value Sunflow writes (Max T-Vorlauf, or with the heat pump's own curve the
flow setpoint of that curve, written as its slope: 5.1) and into the writes it causes -
each with time, value and reason (normal, start, track, block_on, block_off). In the shadow nothing is
written to the heat pump: the "written" value here is the one Sunflow would have written last (virtual,
starting from the heat pump's Max T-Vorlauf). Writing for real (switched on by the user)
the shadow control (shadow.py) sends the writes to the heat pump and takes one back when it fails (undo).
The protection layer only says which value it wants and whether that is a protection step; when it is
written (spacing, deadband, budget, "write now") decides the write layer behind it (writer.py, 12).

Rules (11). The layer holds no temperature of the plant: swing, what the compressor ran through, where it
stopped, the start margin and the wait before a restart are learned (learned.py); until swing and what the
compressor ran through are known, nothing is written (inactive "not_learned").
- Distance: peak of Tv over the last PEAK_LOOKBACK − set value. Allowed distance: what the compressor ran
  through, never closer than a swing to where it stopped.
- Lowering: only in steady running (LOWER_AFTER after a start; after Sunflow started: from when Home Assistant
  says the compressor runs in heating, unknown counts as now) and in valid heating, never below the shutdown
  bound (peak − allowed distance + swing): the set value lands a swing short of the allowed distance.
- Probing: while the flow target is below the set value and the room is not below its target (a stop does no
  harm then), the allowed distance is PROBE_SWINGS swings beyond what the compressor ran through - the set
  value lands a swing short of that. Running on, the compressor ran through more; stopping, the heat pump showed
  where it stops (learned.py).
- Tracking: when the distance exceeds the allowed one (that of the last lowering), the set value is raised to
  the shutdown bound (protection step "track"). Between landing and tracking lies a swing.
- While the shutdown bound keeps the set value above the flow target, the correction does not move further down.
- While the heat pump limits itself (4) its own lower setpoint is the one in force: Sunflow lowers from there; a
  higher value would change nothing, is not written, and the correction does not move further up.
- Restart: the compressor is off although heat is wanted (program heating, mode heat, no block, no hot water
  or defrost, room below its target + RESTART_DEMAND) for longer than the heat pump takes for its own restarts
  (learned), at once when Sunflow lowered the set value just before the stop - whatever stopped it. Then the
  set value is raised to the colder of flow and return + start margin (protection step "start"), once; still
  off RESTART_AFTER later, the value is taken anew with RESTART_UNKNOWN_SWINGS swings more each time.
- Wanted off only by the block: the room well above its target although the flow target is at the lowest set
  value and nothing is left to lower (compressor off, or the set value as low as the shutdown bound allows);
  each state of the block lasts at least its minimum duration. A block Sunflow did not set is never released (11).
- Foreign writers (foreign.py): a change of the real Max T-Vorlauf (with the heat pump's own curve: of its slope
  or room setpoint) Sunflow did not write is noted and the written value follows it.
Limits (10): the set value stays within [min, max], with the heat pump's own curve within what that curve gives now;
at a limit the correction does not move further beyond it (the direction is reported).
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
from typing import Any

from sunflow.devices.discovery import GAP_BRIDGE
from sunflow.i18n import number, t

from .budget import SETPOINT_REASONS
from .defaults import (
    BLOCK_ROOM_ABOVE_K,
    GUARD_RECENT_MAX,
    LOWER_AFTER_S,
    OWN_WRITE_CONFIRM_S,
    PEAK_LOOKBACK_S,
    PEAK_RECENT_S,
    RESTART_AFTER_S,
    RESTART_DEMAND_K,
    RESTART_UNKNOWN_SWINGS,
    ROOM_DEADBAND_K,
    STOP_AFTER_WRITE_S,
)
from .foreign import FOREIGN_EVENT, ROOM, SLOPE, ForeignWatch
from .learned import Values
from .limits import ControlSettings, clamp, round_near, round_up, setpoint_range
from .own_curve import OwnCurve
from .states import CURVE, DIRECT, FLOW_SETPOINT, HEATING, HEATING_LIMIT, Evaluation, Reading
from .writer import Pending, Request

_LOGGER = logging.getLogger(__name__)
_EPS = 1e-6

HOT_WATER = "hot_water"
DEFROST = "defrost"
IDLE = "idle"
BUSY = (HOT_WATER, DEFROST)
# Reasons of a planned write
NORMAL_WRITE = "normal"
START = "start"
TRACK = "track"
BLOCK_ON = "block_on"
BLOCK_OFF = "block_off"
# How Sunflow switches the heat pump off (11): its room thermostat block, or - without one - the lowest set value
# its entity takes, below what the heat circuit can cool to (the heat pump then stays off by its own rules)
OFF_SWITCH = "switch"
OFF_SETPOINT = "setpoint"
# Protection steps (12): shorter spacing, no deadband, emergency budget
PROTECT_REASONS = (START, TRACK)
WRITE_EVENT = "write"
# Why Sunflow wants the heat pump off (block)
ROOM_WARM = "room_warm"
# A block Sunflow did not set (found on start or set by someone else): never released by Sunflow (11)
FOREIGN = "foreign"
# Sunflow gave its off back when it stopped controlling (11)
HANDED_BACK = "handed_back"
# Max T-Vorlauf: the written flow, with the heat pump's own curve its upper limit (5.1)
MAX_FLOW_ROLE = "max_flow_setpoint"
# Earlier names in heat_pump_state.json: a block found on start (0.80.10); blocks of the old rules (0.80.26)
_ADOPTED = "adopted"
_OLD_BLOCKS = ("min_power", "budget")
# Reason of the written value besides the write reasons: a manual write ("write now")
MANUAL = "manual"

# Phases (status, UI)
PHASE_RUNNING = "running"
PHASE_STARTING = "starting"
PHASE_OFF = "off"
PHASE_RESTART = "restart"
PHASE_IDLE = "idle"
PHASE_BLOCKED = "blocked"
PHASE_INACTIVE = "inactive"

# Why the set value is not the flow target now (status, UI): set by the protection layer here, by the write
# layer in write_step (writer.py: spacing, budget, deadband)
WAIT_INACTIVE = "inactive"
# Swing and what the compressor ran through are not measured yet (11): nothing is written
NOT_LEARNED = "not_learned"
WAIT_BLOCKED = "blocked"
WAIT_BUSY = "busy"
WAIT_OFF = "off"
WAIT_STARTING = "starting"
WAIT_NOT_VALID = "not_valid"
# The heat pump keeps to a lower setpoint of its own (also a limit the flow target reached)
SELF_LIMITED = "self_limited"
# A limit the flow target reached: the heat pump's own curve gives no more or no less with any slope (10)
CURVE_END = "curve_end"

RESTART_AFTER = timedelta(seconds=RESTART_AFTER_S)
LOWER_AFTER = timedelta(seconds=LOWER_AFTER_S)
JUST_BEFORE = timedelta(seconds=STOP_AFTER_WRITE_S)
PEAK_LOOKBACK = timedelta(seconds=PEAK_LOOKBACK_S)
PEAK_RECENT = timedelta(seconds=PEAK_RECENT_S)
# The real block follows Sunflow's own switch within this time (writing for real)
BLOCK_CONFIRM = timedelta(seconds=OWN_WRITE_CONFIRM_S)
# Longer than the snapshots keep a state from before an outage (discovery.GAP_BRIDGE): that one says nothing about the switch
OFF_CONFIRM = GAP_BRIDGE + timedelta(minutes=1)
# A release the heat pump does not show is written again after BLOCK_CONFIRM, doubled each time up to this
RELEASE_CONFIRM_MAX = timedelta(hours=1)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def _time(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


def _wait(reason: str, until: datetime | None = None, causes: list[str] | None = None) -> dict[str, Any]:
    return {"reason": reason, "until": until, "causes": list(causes or [])}


def _float(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


@dataclass(frozen=True, kw_only=True)
class GuardInput:
    """One minute of one heat pump, with what the flow controller computed."""

    at: datetime
    reading: Reading
    evaluation: Evaluation
    settings: ControlSettings
    values: Values
    # Highest tv_max published since the last minute (events between the samples)
    tv_peak_c: float | None = None
    target_c: float | None = None
    room_c: float | None = None
    plan_c: float | None = None
    mode: str = "heat"
    surface: str | None = None
    # Sunflow writes to this heat pump for real (write_step)
    writing: bool = False


@dataclass(kw_only=True)
class GuardResult:
    """What the protection layer would do now."""

    phase: str
    # Why nothing would be written at all (mode off, strategy, program, ...)
    inactive: tuple[str, ...] = ()
    setpoint_c: float | None = None
    desired_c: float | None = None
    # The lowest set value the rules allow now (shutdown bound) or the value of a restart
    floor_c: float | None = None
    limits: tuple[float, float] | None = None
    # Limits the flow target reached (limit_max, limit_min, curve_end, self_limited) and the shutdown bound
    # holding the set value above the flow target (protect)
    limited: tuple[str, ...] = ()
    freeze_up: bool = False
    freeze_down: bool = False
    # Compressor off although heat is wanted: since when, and when Sunflow restarts it
    off_since: datetime | None = None
    restart_at: datetime | None = None
    writes: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    # The set value wanted this minute (for the write layer) and what it decided: a value waiting
    # (spacing, budget) and the outcome of a "write now"
    request: Request | None = None
    pending: Pending | None = None
    manual: dict[str, Any] | None = None
    # A foreign change of the set value this minute (foreign.py)
    foreign: dict[str, Any] | None = None
    # Why the set value is not the flow target now: {"reason", "until" (datetime or None), "causes"}
    wait: dict[str, Any] | None = None
    # Journal entries (message, warn)
    notes: list[tuple[str, bool]] = field(default_factory=list)
    # The journal entry of each write in writes (taken back with it when writing for real fails)
    write_notes: list[tuple[dict[str, Any], tuple[str, bool]]] = field(default_factory=list)


class Guard:
    """The protection layer of one heat pump; its state is a dict kept in heat_pump_state.json."""

    def __init__(self, state: dict[str, Any] | None = None) -> None:
        """Start from the stored state (unreadable parts and those of the old rules are dropped)."""
        state = state if isinstance(state, dict) else {}
        self.written_c = _float(state.get("written_c"))
        self.written_at = _time(state.get("written_at"))
        self.block: bool | None = state.get("block") if isinstance(state.get("block"), bool) else None
        self.block_at = _time(state.get("block_at"))
        self.block_reason: str | None = state.get("block_reason") if isinstance(state.get("block_reason"), str) else None
        if self.block_reason == _ADOPTED:
            self.block_reason = FOREIGN
        elif self.block_reason in _OLD_BLOCKS:
            # A block of the old rules: released by the room rule after its minimum duration
            self.block_reason = ROOM_WARM
        self.recent_writes: list[dict[str, Any]] = [w for w in state.get("recent_writes") or [] if isinstance(w, dict)]
        # Why the written value is what it is (HA sensor "Stellwert", 16): normal, start, track,
        # manual or foreign; None while it is the heat pump's own value (no write seen yet)
        self.written_reason: str | None = (
            state["written_reason"] if isinstance(state.get("written_reason"), str) else self._reason_from_writes()
        )
        # A restart held back by the budget was noted (once per episode)
        self.unprotected = bool(state.get("unprotected"))
        # Foreign writers (12): of Max T-Vorlauf, with the heat pump's own curve also of its slope and room setpoint
        self.foreign = ForeignWatch(state.get("foreign"))
        self.foreign_slope = ForeignWatch(state.get("foreign_slope"), SLOPE)
        self.foreign_room = ForeignWatch(state.get("foreign_room"), ROOM)
        # With the heat pump's own curve (5.1): room setpoint of the curve and Max T-Vorlauf as Sunflow wrote them
        # (or took them over from someone else); the curve, room setpoint and outside temperature of this minute
        self.curve_room_c = _float(state.get("curve_room_c"))
        self.limit_c = _float(state.get("limit_c"))
        # The upper limit Max T-Vorlauf was last written for: written again only when it changes, or did not arrive
        self.limit_for = _float(state.get("limit_for"))
        # Sunflow switched the heat pump off for real and has not given it back yet (11); how, and the set value
        # before switching off by the set value
        self.off_real = state.get("off_real") is True
        self.off_via: str | None = state.get("off_via") if state.get("off_via") in (OFF_SWITCH, OFF_SETPOINT) else None
        self.off_from_c = _float(state.get("off_from_c"))
        # The heat pump has shown Sunflow's block; when Sunflow may have released it without knowing (no answer, or the
        # integration's watchdog while the App was away) - over once the heat pump still shows it after that
        self.block_shown = self.off_real
        self.release_sent: datetime | None = datetime.min.replace(tzinfo=UTC) if self.off_real else None
        # Sunflow released its block and the heat pump has not shown it yet (11): since when, and how many
        # releases before it did not arrive
        self.release_at = _time(state.get("release_at"))
        tries = state.get("release_tries")
        self.release_tries: int = tries if isinstance(tries, int) and not isinstance(tries, bool) and tries > 0 else 0
        # Last real write of the room setpoint and of the upper limit of the heat pump's own curve (5.1, spacing)
        self.room_written_at = _time(state.get("room_written_at"))
        self.limit_written_at = _time(state.get("limit_written_at"))
        self._curve: tuple[OwnCurve, float, float] | None = None
        # In memory only: Tv of the running minutes (time, peak), when the compressor started running in
        # heating and since when it is off although heat is wanted
        self._peaks: deque[tuple[datetime, float]] = deque()
        self.run_since: datetime | None = None
        self.off_since: datetime | None = None
        self._seen = False
        # The restart of the running off spell: (off since, value taken at, value, times taken)
        self._restart: tuple[datetime, datetime, float, int] | None = None
        # The allowed distance the set value was last lowered with (tracking keeps to it), the one of the
        # request of this minute, and whether Sunflow's last write lowered the set value
        self._allowed: float | None = None
        self._request_allowed: float | None = None
        self._lowered = False
        # A write that failed but may have arrived all the same, with its journal entry (unclear)
        self._open: tuple[dict[str, Any], tuple[str, bool] | None] | None = None
        self.last: GuardResult | None = None
        # Writing for real this minute and when Sunflow last switched the real block
        self._writing = False
        self.block_written_at: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        """For heat_pump_state.json."""
        return {
            "written_c": self.written_c,
            "written_at": _iso(self.written_at) if self.written_at else None,
            "written_reason": self.written_reason,
            "block": self.block,
            "block_at": _iso(self.block_at) if self.block_at else None,
            "block_reason": self.block_reason,
            "recent_writes": self.recent_writes[-GUARD_RECENT_MAX:],
            "unprotected": self.unprotected,
            "foreign": self.foreign.as_dict(),
            "foreign_slope": self.foreign_slope.as_dict(),
            "foreign_room": self.foreign_room.as_dict(),
            "curve_room_c": self.curve_room_c,
            "limit_c": self.limit_c,
            "limit_for": self.limit_for,
            "off_real": self.off_real,
            "off_via": self.off_via,
            "off_from_c": self.off_from_c,
            "release_at": _iso(self.release_at) if self.release_at else None,
            "release_tries": self.release_tries,
            "room_written_at": _iso(self.room_written_at) if self.room_written_at else None,
            "limit_written_at": _iso(self.limit_written_at) if self.limit_written_at else None,
        }

    def _reason_from_writes(self) -> str | None:
        """State from before 0.80.17: the reason of the latest write of the set value at written_at, if kept."""
        if self.written_at is None:
            return None
        at = _iso(self.written_at)
        for event in reversed(self.recent_writes):
            if event.get("reason") in (NORMAL_WRITE, START, TRACK) and event.get("at") == at:
                return MANUAL if event.get("manual") else event["reason"]
        return None

    # Tv over the last minutes

    def _remember(self, now: datetime, peak: float | None) -> None:
        if peak is not None:
            self._peaks.append((now, peak))
        while self._peaks and now - self._peaks[0][0] > PEAK_LOOKBACK:
            self._peaks.popleft()

    def _peak(self, since: datetime | None = None) -> float | None:
        return max((p for at, p in self._peaks if since is None or at >= since), default=None)

    # One minute

    def step(self, data: GuardInput) -> GuardResult:
        """Follow the heat pump for one minute and decide what Sunflow wants written."""
        reading, now = data.reading, data.at
        self._writing = data.writing
        tv = reading.values.get("flow_temperature")
        peak_now = max((v for v in (tv, data.tv_peak_c, reading.values.get("flow_temperature_max")) if v is not None), default=None)
        running = reading.activity == HEATING and reading.compressor is True
        self._follow_run(running, reading, now)
        # Only Tv of the heating circuit with the compressor running counts for the distance to the setpoint; in
        # the after-run of hot water or defrost Tv shows their heat, and the heat pump follows its own rules
        self._remember(now, peak_now if running and not data.evaluation.after_run else None)
        result = GuardResult(phase=reading.activity)
        self._request_allowed = None
        if self.written_c is None and (current := reading.set_value) is not None:
            # Sunflow starts from what the heat pump has, without a write
            self.written_c = current
        self._follow_writers(data, result)
        self._curve = self._own_curve(data)
        low, high = result.limits = self._range(data)
        self._follow_block(reading, result, now, data.settings)
        self._limits(data, result, low, high)
        inactive = self._inactive(data, tv)
        result.inactive = tuple(inactive)
        if inactive:
            result.phase = PHASE_INACTIVE
            result.wait = _wait(WAIT_INACTIVE, causes=inactive)
            self.off_since = None
            if inactive == [NOT_LEARNED]:
                self._too_warm(data, result, low)
        else:
            self._decide(data, result, tv, running, low, high)
        result.setpoint_c = self.written_c
        self._seen = True
        self.last = result
        return result

    def _follow_run(self, running: bool, reading: Reading, now: datetime) -> None:
        """When the compressor started running in heating; since when it is off outside hot water and defrost."""
        if running:
            if self.run_since is None:
                # Seen starting: now. The first minute after Sunflow started: since Home Assistant says the
                # compressor runs in heating; unknown counts as just started
                known = (reading.compressor_since, reading.activity_since)
                since = max(known) if not self._seen and None not in known else None  # type: ignore[type-var]
                self.run_since = since if since is not None and since <= now else now
            self.off_since = None
            return
        self.run_since = None
        self._allowed = None
        self._peaks.clear()
        if reading.activity in BUSY or reading.compressor is not False:
            self.off_since = None
        elif self.off_since is None:
            # Since Home Assistant says the compressor is off and hot water or defrost are over; unknown: now
            known = (reading.compressor_since, reading.activity_since)
            since = max(known) if None not in known else None  # type: ignore[type-var]
            self.off_since = since if since is not None and since <= now else now

    def _own_curve(self, data: GuardInput) -> tuple[OwnCurve, float, float] | None:
        """With the heat pump's own curve: the curve, its room setpoint (writing for real the one Sunflow wrote
        last, in the shadow the one it would write) and the outside temperature it reckons with; None otherwise
        or while one is unknown."""
        reading, own = data.reading, data.settings.own_curve
        if reading.setpoint_kind != CURVE or own is None:
            return None
        room = self.curve_room_c if data.writing else (own.room(data.plan_c) if data.plan_c is not None else None)
        if room is None:
            room = reading.curve_room_c
        outside = reading.curve_outside_c
        return (own, room, outside) if room is not None and outside is not None else None

    def _range(self, data: GuardInput) -> tuple[float, float]:
        """Range of the set value (10); with the heat pump's own curve no more and no less than that curve gives at its
        outside temperature now (5.1)."""
        low, high = setpoint_range(data.surface, data.settings)
        if self._curve is None:
            return low, high
        own, room, outside = self._curve
        least, most = own.reach(room, outside)
        return min(max(low, least), most), max(min(high, most), least)

    def _follow_writers(self, data: GuardInput, result: GuardResult) -> None:
        """What the heat pump shows of the values Sunflow writes: it always goes on from that.

        A change it did not write is noted. The spacing of the next write runs from the change (written_at), so
        Sunflow does not answer it at once; the change does not count against Sunflow's budget. With the heat
        pump's own curve (5.1) the set value is the flow setpoint of that curve: a foreign slope or room setpoint
        changes it, Max T-Vorlauf changed by someone else stays the upper limit, and while Sunflow writes for real
        the set value follows the curve along the outside temperature (not a foreign change). Whether the set
        value arrived tells AdoptCheck (active.py); room setpoint and upper limit of the curve that never showed
        are written again (12)."""
        reading, now, settings = data.reading, data.at, data.settings
        curve = reading.setpoint_kind == CURVE
        actual = reading.values.get(MAX_FLOW_ROLE)
        seen = self.foreign.step(now, actual, settings.step, self.limit_c if curve else self.written_c)
        result.notes.extend(seen.notes)
        changed = False
        if seen.change is not None and actual is not None:
            if curve:
                self.limit_c = actual
            else:
                self.written_c, self.written_at, self.written_reason = actual, now, FOREIGN
                changed = True
            self._foreign_event(data, result, seen.change)
        elif seen.own and not curve:
            self._arrived(result)
            self.written_c = actual
        elif seen.lost and curve and actual is not None:
            self._lost(self.foreign, actual, result)
            self.limit_c, self.limit_for = actual, None
        if not curve:
            return
        own = settings.own_curve
        for watch, value, step in (
            (self.foreign_slope, reading.curve_slope, own.slope_step if own else 0.0),
            (self.foreign_room, reading.curve_room_c, own.room_step if own else 0.0),
        ):
            seen = watch.step(now, value, step, self.written_c)
            result.notes.extend(seen.notes)
            if seen.change is not None:
                changed = True
                self._foreign_event(data, result, seen.change)
            if watch is self.foreign_room:
                if seen.lost and value is not None:
                    self._lost(watch, value, result)
                if seen.change is not None or seen.own or seen.lost:
                    self.curve_room_c = value
            elif seen.own:
                self._arrived(result)
        current = reading.set_value
        if current is None:
            return
        if changed:
            self.written_c, self.written_at, self.written_reason = current, now, FOREIGN
        elif data.writing and (self.written_at is None or now - self.written_at >= timedelta(seconds=settings.adopt_delay_s)):
            # The heat pump follows its outside temperature; once it took Sunflow's last write over
            self.written_c = current

    @staticmethod
    def _lost(watch: ForeignWatch, actual: float, result: GuardResult) -> None:
        if watch.tries == 1:
            result.notes.append((watch.lost_text(actual), True))

    def _arrived(self, result: GuardResult) -> None:
        """A write that failed did arrive (unclear): it was Sunflow's, from when it was sent."""
        if self._open is None:
            return
        (event, note), self._open = self._open, None
        self._took(event)
        result.events.append(event)
        if note is not None:
            result.notes.append(note)

    @staticmethod
    def _foreign_event(data: GuardInput, result: GuardResult, change: dict[str, Any]) -> None:
        # With the activity of the heat pump at the change
        event = {**change, "activity": data.reading.activity, "shadow": not data.writing}
        result.events.append(event)
        result.foreign = event

    def shows_off(self, reading: Reading, settings: ControlSettings) -> bool | None:
        """Does the heat pump show Sunflow's off: its block, or the lowest set value (None: unknown)."""
        if self.off_via != OFF_SETPOINT:
            return reading.blocked
        value, low = reading.set_value, settings.entity_min
        return None if value is None or low is None else value <= low + settings.step / 2 + _EPS

    def _follow_block(self, reading: Reading, result: GuardResult, now: datetime, settings: ControlSettings) -> None:
        """A block Sunflow did not set is kept and only shown (status, UI, journal), never released (11).

        In the shadow Sunflow writes nothing, so every real block is someone else's. While Sunflow writes for
        real a block it set itself is its own: the real state may take BLOCK_CONFIRM to
        follow Sunflow's switch; after that a real state other than Sunflow's is someone else's doing - a
        block set by someone else is foreign, Sunflow's block released by someone else is released.
        """
        shown = self.shows_off(reading, settings)
        if shown is None:
            return
        if self.release_at is not None and not self.follow_release(shown, now, result.notes):
            return
        if self.off_via == OFF_SETPOINT:
            if self.off_real and self.block and not shown and not (
                self.block_written_at is not None and timedelta(0) <= now - self.block_written_at <= BLOCK_CONFIRM
            ):
                # Not switched off (lost, or someone else raised it): the rules ask for it again. It stays Sunflow's own
                # and is given back all the same: an entity may show it late (ebusd)
                self.block, self.block_at, self.block_reason = False, now, None
            return
        if self.off_real:
            if reading.blocked:
                self.block_shown = True
                if self.release_sent is not None and now > self.release_sent:
                    self.release_sent = None
                # Sunflow's own block (off_real decides, not the virtual state of the shadow): its own until given
                # back (shadow.py), also when the switch went through without an answer; in the shadow the virtual
                # state stays as it is
                if self._writing and (self.block is not True or self.block_reason in (None, FOREIGN)):
                    self.block, self.block_at = True, self.block_at or now
                    self.block_reason = self.block_reason if self.block_reason not in (None, FOREIGN) else ROOM_WARM
                return
            if self.block_written_at is not None and timedelta(0) <= now - self.block_written_at <= OFF_CONFIRM:
                # Sunflow's own switch not shown yet
                return
            # Not at the heat pump (released by someone else, or a switch without answer that did not arrive)
            if self.block is True and self.release_sent is None:
                result.notes.append((
                    t("Raumthermostat-Sperre von außen aufgehoben, nicht von Sunflow.") if self.block_shown
                    else t("Raumthermostat-Sperre gesetzt, die Wärmepumpe zeigt sie aber nicht: nicht übernommen."), True,
                ))
            self.off_real, self.off_via, self.off_from_c = False, None, None
            self.block, self.block_at, self.block_reason = False, now, None
            return
        if self._writing and self.block_reason != FOREIGN and self.block is not None:
            if reading.blocked == self.block:
                return
            if self.block_written_at is not None and timedelta(0) <= now - self.block_written_at <= BLOCK_CONFIRM:
                # Sunflow's own switch not shown yet
                return
            if not reading.blocked:
                self.block, self.block_at, self.block_reason = False, now, None
                result.notes.append((t("Raumthermostat-Sperre von außen aufgehoben, nicht von Sunflow."), True))
                return
        if reading.blocked and self.block_reason != FOREIGN:
            self.block, self.block_at, self.block_reason = True, now, FOREIGN
            result.notes.append((t("Raumthermostat-Sperre nicht von Sunflow gesetzt: Sunflow hebt sie nicht auf und regelt nicht, bis sie aufgehoben ist."), True))
        elif not reading.blocked and self.block_reason == FOREIGN:
            # Released by someone else; the minimum duration runs from here before Sunflow sets its own
            self.block, self.block_at, self.block_reason = False, now, None
        elif self.block is None:
            self.block = False

    def released(self, now: datetime) -> None:
        """Sunflow's release of its block was sent; Home Assistant also accepts it for an unavailable entity, so it
        counts only once the heat pump shows it (follow_release)."""
        self.off_real = False
        self.release_at = now

    def follow_release(self, blocked: bool | None, now: datetime, notes: list[tuple[str, bool]]) -> bool:
        """Did the release arrive (blocked: what the heat pump shows, None unknown)? True once that is settled; not
        arrived, the block is Sunflow's own again and is released anew."""
        if self.release_at is None:
            return True
        if blocked is None:
            return False
        if not blocked:
            self.release_at, self.release_tries = None, 0
            self.off_via, self.off_from_c = None, None
            return True
        if timedelta(0) <= now - self.release_at <= min(BLOCK_CONFIRM * 2**self.release_tries, RELEASE_CONFIRM_MAX):
            return False
        if self.release_tries == 0:
            notes.append((
                t("Die Wärmepumpe zeigt noch den kleinsten Stellwert: Das Freigeben kam nicht an, Sunflow versucht es weiter.") if self.off_via == OFF_SETPOINT
                else t("Raumthermostat-Sperre ist noch gesetzt: Das Aufheben kam nicht an, Sunflow versucht es weiter."), True,
            ))
        self.release_at = None
        # Bounded: only the waiting time grows with it
        self.release_tries = min(self.release_tries + 1, 10)
        self.off_real, self.off_via = True, self.off_via or OFF_SWITCH
        # Without a time: the minimum duration of the block was over before the first release
        self.block, self.block_at, self.block_reason = True, None, ROOM_WARM
        return True

    def _own_limit(self, data: GuardInput) -> float | None:
        """The setpoint the heat pump keeps to while it limits itself (4); None while the written value is in force."""
        effective = data.reading.values.get(FLOW_SETPOINT) if data.evaluation.self_limited else None
        return effective if effective is not None and self.written_c is not None and effective < self.written_c - _EPS else None

    def _limits(self, data: GuardInput, result: GuardResult, low: float, high: float) -> None:
        """Which limit the flow target reached; the correction does not move beyond it."""
        limited = []
        target, own = data.target_c, self._own_limit(data)
        user_low, user_high = setpoint_range(data.surface, data.settings)
        if target is not None:
            if target >= high - _EPS:
                limited.append("limit_max" if high >= user_high - _EPS else CURVE_END)
                result.freeze_up = True
            if own is not None and target >= own - _EPS:
                limited.append(SELF_LIMITED)
                result.freeze_up = True
            if target <= low + _EPS:
                limited.append("limit_min" if low <= user_low + _EPS else CURVE_END)
                result.freeze_down = True
            result.desired_c = clamp(round_near(target, data.settings.step), low, high, data.settings.step)
        result.limited = tuple(dict.fromkeys(limited))

    @classmethod
    def inactive_reasons(cls, data: GuardInput) -> list[str]:
        """Why Sunflow writes nothing in this minute (12); empty while it controls."""
        return cls._inactive(data, data.reading.values.get("flow_temperature"))

    @staticmethod
    def _inactive(data: GuardInput, tv: float | None) -> list[str]:
        """Why Sunflow would write nothing now (12: mode off, strategy, program, activity, device)."""
        reading, frozen = data.reading, set(data.evaluation.frozen)
        reasons = []
        if data.mode != "heat":
            reasons.append("mode_off")
        if reading.setpoint_kind is None:
            reasons.append(f"strategy_{reading.strategy}")
        if "unusable" in frozen:
            reasons.append("unusable")
        if reading.program != HEATING:
            reasons.append(f"program_{reading.program}")
        elif not reading.program_allowed:
            # The heat pump's own curve uses another room setpoint in this program (5.1)
            reasons.append(f"program_{reading.program_key}")
        if HEATING_LIMIT in frozen:
            reasons.append(HEATING_LIMIT)
        if reading.activity not in (HEATING, IDLE, HOT_WATER, DEFROST):
            reasons.append(f"activity_{reading.activity}")
        if reading.fault:
            reasons.append("fault")
        if tv is None:
            reasons.append("tv_missing")
        if reading.set_value is None:
            reasons.append("setpoint_missing")
        if not data.values.ready:
            reasons.append(NOT_LEARNED)
        return reasons

    def _request(self, result: GuardResult, value: float, reason: str) -> None:
        """The set value wanted now; the write layer decides when it is written (12). A set value outside its range
        comes back into it however little is missing; with the heat pump's own curve Max T-Vorlauf is that limit."""
        assert self.written_c is not None and result.limits is not None
        low, high = result.limits
        outside = self._curve is None and not low - _EPS <= self.written_c <= high + _EPS
        result.request = Request(value_c=value, reason=reason, protect=reason in PROTECT_REASONS, exact=outside)

    @staticmethod
    def heat_wanted(data: GuardInput) -> bool:
        """The rooms want heat: below their target + RESTART_DEMAND (unknown rooms: yes)."""
        return data.room_c is None or data.plan_c is None or data.room_c < data.plan_c + RESTART_DEMAND_K - _EPS

    def bound(self, data: GuardInput, low: float, high: float, allowed: float | None, since: datetime | None = None) -> float | None:
        """Lowest set value that keeps the compressor running: peak of Tv − allowed distance + swing; None
        without a Tv of the running compressor. since: counting the peak from then on only."""
        peak, swing = self._peak(since), data.values.steady_swing
        if peak is None or allowed is None or swing is None:
            return None
        step = data.settings.step
        return clamp(round_up(peak - allowed + swing, step), low, high, step)

    @staticmethod
    def _probing(data: GuardInput, result: GuardResult, settled: bool, in_force: float) -> bool:
        """Sunflow may go beyond what the compressor ran through: steady valid heating, the flow target below
        the set value in force, and the room not below its target (a stop does no harm then)."""
        if not settled or result.desired_c is None or result.desired_c >= in_force - _EPS:
            return False
        return data.room_c is not None and data.plan_c is not None and data.room_c >= data.plan_c - _EPS

    def _restart_value(self, data: GuardInput) -> float | None:
        """The set value that brings the compressor back: the colder of flow and return + the restart margin learned
        at this heat pump, within the limits."""
        tv, back = data.reading.values.get("flow_temperature"), data.reading.values.get("return_temperature")
        margin = data.values.restart_margin()
        known = [v for v in (tv, back) if v is not None]
        if not known or margin is None:
            return None
        low, high = self._range(data)
        step = data.settings.step
        return clamp(round_up(min(known) + margin, step), low, high, step)

    def _restart_at(self, data: GuardInput) -> datetime:
        """When Sunflow restarts the compressor that is off since off_since: after the heat pump's own restarts
        would have come; at once when Sunflow itself lowered the set value just before the stop."""
        assert self.off_since is not None
        own = (
            data.writing and self._lowered and self.written_at is not None
            and timedelta(0) <= self.off_since - self.written_at <= JUST_BEFORE
        )
        return self.off_since if own else self.off_since + timedelta(seconds=data.values.restart_wait_s)

    def _decide(self, data: GuardInput, result: GuardResult, tv: float | None, running: bool, low: float, high: float) -> None:
        now, step, values, swing = data.at, data.settings.step, data.values, data.values.steady_swing
        assert tv is not None and self.written_c is not None and swing is not None
        self._release(data, result)
        if self.block:
            result.phase = PHASE_BLOCKED
            result.wait = _wait(WAIT_BLOCKED, causes=[self.block_reason] if self.block_reason else [])
            self.off_since = None
            return
        activity = data.reading.activity
        if activity in BUSY:
            result.phase = activity
            result.wait = _wait(WAIT_BUSY, causes=[activity])
            return
        if self.release_at is not None and data.reading.blocked:
            # Released, but the heat pump still shows the block: no set value starts it now
            result.phase = PHASE_BLOCKED
            result.wait = _wait(WAIT_BLOCKED)
            self.off_since = None
            return
        if not running:
            if self._block_warm(data, result, low):
                return
            if self.off_since is not None and self.block_at is not None and self.block_at > self.off_since:
                # A block ended since: the heat pump takes its time to start from there
                self.off_since = self.block_at
            if not self.heat_wanted(data) or self.off_since is None:
                result.phase = PHASE_IDLE
                result.wait = _wait(WAIT_OFF)
                return
            result.off_since = self.off_since
            effective, current = data.reading.values.get(FLOW_SETPOINT), data.reading.set_value
            taken_over = self.written_at is None or now - self.written_at >= timedelta(seconds=data.settings.adopt_delay_s)
            if effective and current is not None and effective < current - data.settings.deadband - _EPS and taken_over:
                # The heat pump keeps to a lower setpoint of its own (4): a higher set value starts nothing
                self._restart = None
                result.phase = PHASE_OFF
                result.wait = _wait(SELF_LIMITED)
                return
            result.restart_at = self._restart_at(data)
            # With the compressor off the flow sensor may show heat left in the indoor unit: the colder of flow
            # and return is the heating circuit
            back = data.reading.values.get("return_temperature")
            cold, margin = min(tv, back if back is not None else tv), values.restart_margin()
            assert margin is not None
            if now < result.restart_at:
                result.floor_c = clamp(round_up(cold + margin, step), low, high, step)
                result.phase = PHASE_OFF
                result.wait = _wait(WAIT_OFF, until=result.restart_at)
                return
            result.phase = PHASE_RESTART
            # Raised once; still off RESTART_AFTER later, the value is taken anew with RESTART_UNKNOWN_SWINGS
            # swings more each time (the margin did not suffice)
            if self._restart is None or self._restart[0] != self.off_since:
                self._restart = (self.off_since, now, clamp(round_up(cold + margin, step), low, high, step), 1)
            elif now - self._restart[1] >= RESTART_AFTER and self.written_c >= self._restart[2] - _EPS:
                # In force (written, or the set value was that high already) for RESTART_AFTER without a start
                taken = self._restart[3]
                more = margin + taken * RESTART_UNKNOWN_SWINGS * swing
                self._restart = (self.off_since, now, clamp(round_up(cold + more, step), low, high, step), taken + 1)
            result.floor_c = self._restart[2]
            if result.floor_c > self.written_c + _EPS:
                self._request(result, result.floor_c, START)
            return
        peak, own_limit = self._peak(), self._own_limit(data)
        in_force = own_limit if own_limit is not None else self.written_c
        settling = self.run_since is not None and now - self.run_since < LOWER_AFTER
        result.phase = PHASE_STARTING if settling else PHASE_RUNNING
        probing = self._probing(data, result, not settling and data.evaluation.valid, in_force)
        allowed = values.allowed(probing)
        if allowed is not None and self._allowed is not None:
            # The distance the set value was lowered with stays allowed (the end of probing raises nothing),
            # unless the heat pump showed meanwhile that it stops closer
            allowed = max(allowed, self._allowed)
            if values.stopped is not None:
                allowed = min(allowed, values.stopped - swing)
        bound = self.bound(data, low, high, allowed)
        result.floor_c = bound
        if bound is not None and result.desired_c is not None and bound > result.desired_c + _EPS:
            # The shutdown bound keeps the set value above the flow target: the correction does not move further down
            result.limited = (*result.limited, "protect")
            result.freeze_down = True
        if own_limit is None and peak is not None and allowed is not None and peak - in_force > allowed + _EPS and bound is not None:
            # Tv rose beyond the allowed distance: the set value follows to the shutdown bound
            self._request(result, bound, TRACK)
            return
        if settling or result.desired_c is None or not data.evaluation.valid:
            if result.desired_c is not None and abs(result.desired_c - self.written_c) > data.settings.deadband + _EPS:
                # The flow target would be written: why not yet, and until when (all waiting times)
                evaluation = data.evaluation
                ends = [self.run_since + LOWER_AFTER] if settling and self.run_since is not None else []
                if not evaluation.valid:
                    ends = [*ends, evaluation.valid_at] if evaluation.valid_at is not None else []
                    result.wait = _wait(WAIT_NOT_VALID, until=max(ends) if ends else None, causes=list(evaluation.frozen))
                else:
                    result.wait = _wait(WAIT_STARTING, until=max(ends) if ends else None)
            elif result.desired_c is None and not settling and data.evaluation.valid:
                # No flow target (no outside temperature): the room alone decides about the block
                self._block_warm(data, result, low)
            return
        wanted = max(result.desired_c, bound) if bound is not None else result.desired_c
        if wanted >= in_force - data.settings.deadband - _EPS:
            recent = self.bound(data, low, high, allowed, now - PEAK_RECENT)
            nothing_left = max(result.desired_c, recent or low) >= in_force - data.settings.deadband - _EPS
            if nothing_left and self._block_warm(data, result, low):
                # The set value is as low as it gets and the room is still too warm
                return
            if own_limit is not None:
                # Only a value below its own setpoint changes what the heat pump does
                if abs(result.desired_c - self.written_c) > data.settings.deadband + _EPS:
                    result.wait = _wait(SELF_LIMITED)
                return
        self._request_allowed = allowed
        self._request(result, wanted, NORMAL_WRITE)

    # Writing for real

    def adopt(self, reading: Reading, now: datetime) -> None:
        """Sunflow takes over: it starts from what the heat pump has, not from the virtual values of the shadow.

        The written value is the set value in the heat pump (no write of Sunflow's yet, so no time and no reason:
        the next write goes when the rules ask for it); the block is the real one - set, it is someone else's
        (Sunflow did not set it) and stays until someone else releases it (11). With the heat pump's own curve
        its room setpoint and Max T-Vorlauf are what it shows until Sunflow writes them (5.1). What it does not
        show right now decides nothing: the set value is taken as soon as it is shown (step), Sunflow's own block
        stays its own."""
        self.written_c = reading.set_value
        for watch, value in (
            (self.foreign, reading.values.get(MAX_FLOW_ROLE)), (self.foreign_slope, reading.curve_slope), (self.foreign_room, reading.curve_room_c),
        ):
            if value is not None:
                watch.seen_c = value
            watch.settled()
        self.curve_room_c, self.limit_c, self.limit_for = reading.curve_room_c, reading.values.get(MAX_FLOW_ROLE), None
        self.written_at, self.written_reason, self._open = None, None, None
        blocked = reading.blocked
        if self.release_at is not None:
            if blocked is not False:
                # Sunflow's own release under way: a block still shown is not someone else's (follow_release)
                self.block, self.block_at, self.block_reason = False, self.release_at, None
                self.block_written_at = self.release_at
                self.unprotected = False
                return
            self.release_at, self.release_tries = None, 0
        if self.off_real and (self.off_via == OFF_SETPOINT or blocked is not False):
            # Sunflow's own off (11): still its own, given back when it no longer controls
            self.block, self.block_at = True, self.block_at or now
            if self.block_reason in (None, FOREIGN):
                self.block_reason = ROOM_WARM
            self.block_written_at = None
            self.unprotected = False
            return
        self.off_real, self.off_via, self.off_from_c = False, None, None
        if blocked is True:
            self.block, self.block_at, self.block_reason = True, now, FOREIGN
        elif blocked is False:
            self.block, self.block_at, self.block_reason = False, None, None
        else:
            self.block, self.block_at, self.block_reason = None, None, None
        self.block_written_at = None
        self.unprotected = False

    def hand_back(self, now: datetime, value: float | None) -> dict[str, Any] | None:
        """Sunflow no longer controls (11: mode off, inactive, writing switched off, stopping, device removed): its
        own off is given back - the block released, or a set value written instead of the lowest one (value:
        the flow target, else the set value before switching off). The event to write; None when there is
        nothing of Sunflow's to give back or no value to write. Only off_real decides: in the shadow the virtual
        block may already be released."""
        if not self.off_real and self.release_at is None:
            return None
        event = {"at": _iso(now), "kind": WRITE_EVENT, "reason": BLOCK_OFF, "block": False, "block_reason": HANDED_BACK,
                 "phase": PHASE_INACTIVE, "shadow": False, "via": self.off_via or OFF_SWITCH}
        if self.off_via == OFF_SETPOINT:
            back = value if value is not None else self.off_from_c
            if back is None:
                return None
            event.update(value_c=back, from_c=self.written_c)
        return event

    def handed_back(self, event: dict[str, Any], now: datetime) -> None:
        """The hand back was written: Sunflow's off is over, a released block once the heat pump shows it."""
        self.block, self.block_at, self.block_reason = False, now, None
        self.block_written_at = now
        if event.get("via") == OFF_SETPOINT:
            self.written_c, self.written_at, self.written_reason = float(event["value_c"]), now, HANDED_BACK
            self._expect(event, now)
        self.released(now)
        self.recent_writes.append(event)
        del self.recent_writes[:-GUARD_RECENT_MAX]

    def snapshot(self) -> dict[str, Any]:
        """What a real write changes, to take it back when the write fails."""
        return {
            "written": (self.written_c, self.written_at, self.written_reason),
            "expect": (self.foreign.expect_c, self.foreign.expect_at),
            "expect_slope": (self.foreign_slope.expect_c, self.foreign_slope.expect_at),
            "block": (self.block, self.block_at, self.block_reason, self.block_written_at),
            "off": (self.off_real, self.off_via, self.off_from_c),
            "release": (self.release_at, self.release_tries),
            "steps": (self._lowered, self._allowed, self._restart, self._open),
        }

    def undo(self, result: GuardResult, event: dict[str, Any], before: dict[str, Any]) -> tuple[str, bool] | None:
        """A real write failed: the event, its journal entry (returned) and its effect on the state are taken back."""
        self._lowered, self._allowed, self._restart, self._open = before["steps"]
        if event.get("reason") in (BLOCK_ON, BLOCK_OFF):
            if event["reason"] == BLOCK_ON:
                # Still on: what the heat pump did before
                result.phase = event["phase"] if event["phase"] in (PHASE_STARTING, PHASE_RUNNING) else PHASE_IDLE
            self.block, self.block_at, self.block_reason, self.block_written_at = before["block"]
            self.off_real, self.off_via, self.off_from_c = before["off"]
            self.release_at, self.release_tries = before["release"]
            if event.get("via") == OFF_SETPOINT:
                self.written_c, self.written_at, self.written_reason = before["written"]
                self.foreign.expect_c, self.foreign.expect_at = before["expect"]
                result.setpoint_c = self.written_c
        else:
            self.written_c, self.written_at, self.written_reason = before["written"]
            self.foreign.expect_c, self.foreign.expect_at = before["expect"]
            self.foreign_slope.expect_c, self.foreign_slope.expect_at = before["expect_slope"]
            result.setpoint_c = self.written_c
        result.writes = [w for w in result.writes if w is not event]
        self.recent_writes = [w for w in self.recent_writes if w is not event]
        note = next((n for w, n in result.write_notes if w is event), None)
        if note in result.notes:
            result.notes.remove(note)
        result.write_notes = [(w, n) for w, n in result.write_notes if w is not event]
        return note

    def switching_off(self) -> None:
        """Sunflow switches the heat pump off: its own off from before the call on, given back whatever happens to it (11)."""
        self.off_real, self.release_at, self.release_tries = True, None, 0
        self.block_shown, self.release_sent = False, None

    def unclear(self, event: dict[str, Any], note: tuple[str, bool] | None, now: datetime) -> None:
        """A real write failed (taken back by undo) but may have arrived all the same: a change to its value is
        Sunflow's own, and switching off stays its own off until the heat pump shows it is not (_follow_block) or
        it is given back (11)."""
        if event["reason"] == BLOCK_ON:
            self.off_real, self.off_via = True, event.get("via") or OFF_SWITCH
            self.block_written_at = now
            self.off_from_c = event.get("from_c")
        elif event["reason"] == BLOCK_OFF:
            self.release_sent = now
        self._expect(event, now)
        if event["reason"] in SETPOINT_REASONS:
            self._open = (event, note)

    def _expect(self, event: dict[str, Any], now: datetime) -> None:
        """The heat pump will show what this event wrote (the set value, or the slope for it): Sunflow's own change."""
        self._open = None
        if event.get("slope") is not None:
            self.foreign_slope.expect(float(event["slope"]), now)
        elif event.get("value_c") is not None:
            self.foreign.expect(float(event["value_c"]), now)

    def not_adopted(self, reading: Reading) -> None:
        """The heat pump does not show the value Sunflow wrote: Sunflow goes on from what it shows. Should it still
        arrive, it is no foreign write (foreign.py)."""
        if (current := reading.set_value) is not None:
            self.written_c = current
        self.written_reason = None

    def record_write(self, result: GuardResult, now: datetime, value: float, reason: str, *, shadow: bool = True, manual: bool = False) -> None:
        """The write layer wrote the set value (in the shadow virtually)."""
        event = {"at": _iso(now), "kind": WRITE_EVENT, "reason": reason, "value_c": value, "from_c": self.written_c,
                 "phase": result.phase, "shadow": shadow}
        if manual:
            event["manual"] = True
        if self._curve is not None:
            # With the heat pump's own curve the set value goes to it as the slope of that curve (5.1)
            own, room, outside = self._curve
            event.update(slope=own.slope(value, room, outside), room_c=room, outside_c=outside)
        if not shadow:
            self._expect(event, now)
        if reason == START and self._restart is not None:
            # The time a restart value gets to bring the compressor back counts from its write
            self._restart = (self._restart[0], now, *self._restart[2:])
        self._took(event)
        if self._lowered:
            # Tracking keeps to the allowed distance the set value was lowered with, until the compressor stops
            self._allowed = self._request_allowed
        self.unprotected = False
        result.setpoint_c = value
        result.writes.append(event)

    def _took(self, event: dict[str, Any]) -> None:
        """The set value of this write is the one in the heat pump."""
        before, value = event["from_c"], float(event["value_c"])
        self._lowered = event["reason"] == NORMAL_WRITE and before is not None and value < before
        self.written_c, self.written_at = value, _time(event["at"])
        self.written_reason = MANUAL if event.get("manual") else event["reason"]
        self.recent_writes.append(event)
        del self.recent_writes[:-GUARD_RECENT_MAX]

    def _switch_block(
        self, result: GuardResult, now: datetime, on: bool, reason: str | None, why: str,
        via: str = OFF_SWITCH, value: float | None = None,
    ) -> None:
        """Switch the heat pump off or on again (11): by its block, or by the set value (value: the lowest set
        value to switch off, the restart value to switch on)."""
        event = {"at": _iso(now), "kind": WRITE_EVENT, "reason": BLOCK_ON if on else BLOCK_OFF, "block": on,
                 "block_reason": reason, "phase": result.phase, "shadow": not self._writing, "via": via}
        if via == OFF_SETPOINT and value is not None:
            event.update(value_c=value, from_c=self.written_c)
            if on:
                self.off_from_c = self.written_c
            self.written_c, self.written_at, self.written_reason = value, now, reason or BLOCK_OFF
            result.setpoint_c = value
            if self._writing:
                self._expect(event, now)
        self.block, self.block_at, self.block_reason = on, now, reason
        if self._writing:
            self.block_written_at = now
            # Confirmed (or taken back) once written: shadow.py
            self.off_via = via if on else self.off_via
        result.writes.append(event)
        self.recent_writes.append(event)
        del self.recent_writes[:-GUARD_RECENT_MAX]
        if via == OFF_SETPOINT:
            shown = number(value) if value is not None else "–"
            if self._writing:
                message = (t("Wärmepumpe ausgeschaltet: Stellwert {value} °C ({why}).", value=shown, why=why) if on
                           else t("Wärmepumpe wieder freigegeben: Stellwert {value} °C ({why}).", value=shown, why=why))
            else:
                message = (t("Nur Lernen: Sunflow würde die Wärmepumpe mit dem Stellwert {value} °C ausschalten ({why}).", value=shown, why=why) if on
                           else t("Nur Lernen: Sunflow würde die Wärmepumpe mit dem Stellwert {value} °C wieder freigeben ({why}).", value=shown, why=why))
        elif self._writing:
            message = (t("Raumthermostat-Sperre gesetzt ({why}).", why=why) if on
                       else t("Raumthermostat-Sperre aufgehoben ({why}).", why=why))
        else:
            message = (t("Nur Lernen: Sunflow würde die Raumthermostat-Sperre setzen ({why}).", why=why) if on
                       else t("Nur Lernen: Sunflow würde die Raumthermostat-Sperre aufheben ({why}).", why=why))
        result.notes.append((message, False))
        result.write_notes.append((event, (message, False)))

    def off_mode(self, data: GuardInput) -> str | None:
        """How Sunflow can switch this heat pump off (11): its block; without one, with a fixed flow, the lowest
        set value its entity takes when the room is not colder: the water of the heat circuit never is, and a start
        needs a set value above it. Else, or with no value known to start it again, not at all."""
        settings = data.settings
        if settings.has_block:
            return OFF_SWITCH
        low = settings.entity_min
        if data.reading.setpoint_kind != DIRECT or low is None or data.values.restart_margin() is None or data.room_c is None:
            return None
        return OFF_SETPOINT if low <= data.room_c + _EPS else None

    def _may_switch(self, data: GuardInput) -> bool:
        """Sunflow may switch the heat pump off or on again: its off is not someone else's and lasted its minimum
        duration."""
        if self.block_reason == FOREIGN:
            return False
        return self.block_at is None or data.at - self.block_at >= timedelta(seconds=data.settings.block_min_s)

    def _too_warm(self, data: GuardInput, result: GuardResult, low: float) -> None:
        """Nothing learned yet: the set value stays, but the room alone decides about the block (11). A heat pump too
        large for the weather would never run long enough to learn anything."""
        self._release(data, result)
        if self.block:
            result.phase = PHASE_BLOCKED
            result.wait = _wait(WAIT_BLOCKED, causes=[self.block_reason] if self.block_reason else [])
        elif data.reading.activity not in BUSY:
            self._block_warm(data, result, low)

    def _release(self, data: GuardInput, result: GuardResult) -> None:
        """Sunflow's block is released once the room is back near its target (or unknown), after the minimum duration."""
        room, plan = data.room_c, data.plan_c
        if not self.block or not self._may_switch(data):
            return
        if room is None or plan is None or room <= plan + ROOM_DEADBAND_K + _EPS:
            why = t("Raum {room} °C, Ziel {plan} °C", room=number(room), plan=number(plan)) if room is not None and plan is not None else t("keine Raumtemperatur")
            if self.off_via == OFF_SETPOINT or (self.off_via is None and not data.settings.has_block):
                # Back on by the set value: the restart value (the colder of flow and return + the learned margin)
                value = self._restart_value(data)
                if value is None:
                    return
                self._switch_block(result, data.at, False, None, why, OFF_SETPOINT, value)
            else:
                self._switch_block(result, data.at, False, None, why)

    def _block_warm(self, data: GuardInput, result: GuardResult, low: float) -> bool:
        """Wanted off (11): the room well above its target although the flow target is at the lowest set value
        (or there is none); called where nothing is left to lower. True when the block was set."""
        room, plan = data.room_c, data.plan_c
        if self.block or not self._may_switch(data) or room is None or plan is None or room < plan + BLOCK_ROOM_ABOVE_K - _EPS:
            return False
        if result.desired_c is not None and result.desired_c > low + _EPS:
            return False
        if (via := self.off_mode(data)) is None or (via == OFF_SETPOINT and self.foreign.refused(data.settings.entity_min)):
            return False
        why = t("Raum {room} °C, {k} K über dem Ziel {plan} °C", room=number(room), k=number(room - plan), plan=number(plan))
        value = data.settings.entity_min if via == OFF_SETPOINT else None
        self._switch_block(result, data.at, True, ROOM_WARM, why, via, value)
        result.phase = PHASE_BLOCKED
        result.wait = _wait(WAIT_BLOCKED, causes=[ROOM_WARM])
        self.off_since = None
        return True

    def budget_unprotected(self, data: GuardInput) -> bool:
        """True the first time in an episode that a protection step is held back by the budget."""
        if self.unprotected:
            return False
        self.unprotected = True
        return True


# Daily counts for the user: writes Sunflow caused (or would have) and foreign writes

# With the heat pump's own curve Sunflow also writes its room setpoint and Max T-Vorlauf as upper limit (5.1)
CURVE_ROOM = "curve_room"
CURVE_LIMIT = "curve_limit"
COUNTED_REASONS = (NORMAL_WRITE, START, TRACK, BLOCK_ON, BLOCK_OFF, CURVE_ROOM, CURVE_LIMIT)


def daily_counts(events: list[dict[str, Any]], tz: Any, days: int, now: datetime) -> list[dict[str, Any]]:
    """Per local day (newest first, days of them): writes by reason, compressor stops and foreign writes."""
    today = now.astimezone(tz).date()
    counts: dict[Any, dict[str, Any]] = {}
    for back in range(days):
        day = today - timedelta(days=back)
        counts[day] = {"date": day.isoformat(), **dict.fromkeys(COUNTED_REASONS, 0), "stops": 0, "foreign_writes": 0}
    seen: set[tuple[Any, ...]] = set()
    for event in events:
        if not isinstance(event, dict) or (at := _time(event.get("at"))) is None:
            continue
        key = (event.get("at"), event.get("kind"), event.get("reason"))
        if key in seen:
            continue
        seen.add(key)
        day = counts.get(at.astimezone(tz).date())
        if day is None:
            continue
        if event.get("kind") == WRITE_EVENT and event.get("reason") in COUNTED_REASONS:
            day[event["reason"]] += 1
        elif event.get("kind") == "stop" and event.get("activity") in (None, HEATING):
            # Compressor stops in heating (heat_pump_samples), whatever the reason
            day["stops"] += 1
        elif event.get("kind") == FOREIGN_EVENT:
            # Changes of the real set value by someone else (12); not Sunflow's budget
            day["foreign_writes"] += 1
    for day in counts.values():
        # Normal budget and emergency budget (12): normal writes; restart and tracking (protection steps)
        day["setpoint"] = day[NORMAL_WRITE] + day[START] + day[TRACK]
        day["protect"] = day[START] + day[TRACK]
        day["block"] = day[BLOCK_ON] + day[BLOCK_OFF]
        day["curve"] = day[CURVE_ROOM] + day[CURVE_LIMIT]
    return [counts[day] for day in sorted(counts, reverse=True)]
