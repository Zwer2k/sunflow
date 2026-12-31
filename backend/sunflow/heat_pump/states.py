"""States of a heat pump and whether it heats validly (design/heat_pump.md, section 4).

Two axes through the language-neutral state keys of the entities, mapped by the profile's `states`: the
program the user chose (operating mode) and what the heat pump is doing (activity). Besides them
the strategy (`hk_function`), the room thermostat block and faults. "Valid heating" is the
condition for writing normal values of the set value and for learning the swing and the output of the heat
pump; its reasons also tell the correction when heating is not wanted or not possible.
Reads only; nothing here writes to a device.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import re
from typing import Any

from sunflow.devices.resolver import UNAVAILABLE_STATES

from .defaults import DEADBAND_K, FROZEN_AFTER_S, SELF_LIMIT_AFTER_S, SETTLE_AFTER_BYPASS_S
from .entities import EntityInfo
from .own_curve import OwnCurve, Parameters

UNKNOWN = "unknown"
HEATING = "heating"
# How a strategy takes the set value (profile setpoint_kind, 5)
DIRECT = "direct"
CURVE = "curve"
# Role of the flow setpoint the heat pump regulates with
FLOW_SETPOINT = "flow_setpoint"
HEATING_LIMIT = "heating_limit"
# Roles read as states (text or on/off) rather than numbers
STATE_ROLES = ("program", "activity", "strategy_select", "heating_block", "error")
PROGRAM = "program"
ERROR = "error"
BYPASS = "bypass_valve"
BLOCK = "heating_block"
# Error key of a heat pump without a fault
NO_ERROR = "no_error"
# A fault: error keys of E codes (e9001); W codes (w8006) are warnings, no_error none. A profile names its own
# pattern in flow_control.fault
FAULT_KEY = re.compile(r"^e\d")


def when_values(value: str | list[str]) -> list[str]:
    """The value keys a strategy's when condition accepts (one key or a list)."""
    return [value] if isinstance(value, str) else list(value)


def compressor_on(spec: dict[str, Any] | None, raw: str | None) -> bool | None:
    """Whether the compressor runs, from the state of its role: on/off, or with on_above a number (e.g. its
    frequency) above that value; None when unknown."""
    if raw is None or raw in UNAVAILABLE_STATES:
        return None
    if spec is not None and "on_above" in spec:
        try:
            return float(raw) > float(spec["on_above"])
        except ValueError:
            return None
    return {"on": True, "off": False}.get(raw)
_DURATION = re.compile(r"^(\d+)(s|min|h)$")
_UNITS = {"s": 1, "min": 60, "h": 3600}


def duration(text: Any, default_s: float) -> timedelta:
    """A profile duration ("10min", "60s", "1h"); the default when left out."""
    if not isinstance(text, str) or (match := _DURATION.match(text)) is None:
        return timedelta(seconds=default_s)
    return timedelta(seconds=int(match[1]) * _UNITS[match[2]])


@dataclass(frozen=True, kw_only=True)
class StateSettings:
    """Times of the profile's flow_control that decide valid heating."""

    settle_after_bypass: timedelta
    # Canonical activity -> how long heating stays frozen after it ended (after-run)
    frozen_after: dict[str, timedelta]
    deadband: float
    self_limit_after: timedelta

    @classmethod
    def from_profile(cls, profile: dict[str, Any]) -> "StateSettings":
        """The profile's values, Sunflow's defaults where it has none."""
        flow = profile.get("flow_control", {})
        frozen = flow.get("frozen_after") or {"hot_water": None, "defrost": None}
        return cls(
            settle_after_bypass=duration(flow.get("settle_after_bypass"), SETTLE_AFTER_BYPASS_S),
            frozen_after={activity: duration(text, FROZEN_AFTER_S) for activity, text in frozen.items()},
            deadband=float(flow.get("writes", {}).get("deadband", DEADBAND_K)),
            self_limit_after=timedelta(seconds=SELF_LIMIT_AFTER_S),
        )


def canonical(profile: dict[str, Any], axis: str, key: str | None) -> str:
    """Canonical state of a key on an axis of the profile (program, activity); unknown if not mapped."""
    for name, keys in profile.get("states", {}).get(axis, {}).items():
        if key in keys:
            return name
    return UNKNOWN


def _since(state: dict[str, Any] | None) -> datetime | None:
    text = (state or {}).get("last_changed")
    try:
        return datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


@dataclass(frozen=True, kw_only=True)
class Reading:
    """The states of a heat pump at one moment."""

    program: str = UNKNOWN
    # Key of the program as the entity shows it (e.g. lowering), for the journal
    program_key: str | None = None
    activity: str = UNKNOWN
    strategy: str = UNKNOWN
    # Room thermostat block: True blocked, False released, None unknown
    blocked: bool | None = None
    # Key of the error (no_error, e9001, w8006) or a state the entity does not list; None unreadable
    error: str | None = None
    fault: bool = False
    compressor: bool | None = None
    # Numeric values by role (normalized, e.g. W)
    values: dict[str, float | None] = field(default_factory=dict)
    # Since when the bypass valve reads 0 % (Home Assistant's last change), None if unknown or open
    bypass_closed_since: datetime | None = None
    # When the activity last changed (Home Assistant)
    activity_since: datetime | None = None
    # When the compressor last switched (Home Assistant)
    compressor_since: datetime | None = None
    # Role -> shown text Sunflow does not know
    unknown: dict[str, str] = field(default_factory=dict)
    # Conditions of valid heating this heat pump has no value for (program, error, bypass valve, block): they are met
    absent: frozenset[str] = frozenset()
    # How the strategy takes the set value (5): DIRECT (a flow written), CURVE (the heat pump's own curve);
    # None when Sunflow cannot write it
    setpoint_kind: str | None = None
    # Role of the written flow (DIRECT): its value is the set value in the heat pump
    setpoint_role: str | None = None
    # Own curve (5.1): the program lets Sunflow write; the flow its curve gives with its slope, room setpoint
    # and outside temperature; its heating limit (None: off or unknown); its adaptation is on
    program_allowed: bool = True
    curve_slope: float | None = None
    curve_room_c: float | None = None
    curve_flow_c: float | None = None
    curve_outside_c: float | None = None
    heating_limit_c: float | None = None
    heating_limit_k: float = 0.0
    adaptation: bool | None = None

    @property
    def bypass(self) -> float | None:
        """Bypass valve in %: 0 = water into the heating circuit, also without a valve Sunflow can read."""
        return 0.0 if BYPASS in self.absent else self.values.get(BYPASS)

    @property
    def set_value(self) -> float | None:
        """The set value in the heat pump (5): Max T-Vorlauf, or with its own curve the flow setpoint that curve
        gives (5.1; what it shows unless it limits itself)."""
        if self.setpoint_kind == CURVE:
            return self.curve_flow_c
        return self.values.get(self.setpoint_role) if self.setpoint_role else None


def _absent(profile: dict[str, Any], infos: dict[str, EntityInfo | None], role: str) -> bool:
    """The heat pump has no value for the role: the profile names none, or an optional one without an entity."""
    spec = profile["roles"].get(role)
    return spec is None or bool(spec.get("optional") and infos.get(role) is None)


def read(
    profile: dict[str, Any],
    infos: dict[str, EntityInfo | None],
    states: dict[str, dict[str, Any] | None],
    values: dict[str, float | None],
) -> Reading:
    """The states from the role entities' states (role -> Home Assistant state), what the entities offer
    (role -> info) and numeric values."""
    roles = profile["roles"]
    keys: dict[str, str | None] = {}
    raws: dict[str, str | None] = {}
    unknown: dict[str, str] = {}
    for role in STATE_ROLES:
        if role not in roles:
            continue
        state = states.get(role)
        raw = state.get("state") if state else None
        if raw is None or raw in UNAVAILABLE_STATES:
            keys[role] = raws[role] = None
            continue
        raws[role] = raw
        keys[role] = info.state_key(raw) if (info := infos.get(role)) is not None else None
        if keys[role] is None:
            unknown[role] = raw
    absent = frozenset(role for role in (PROGRAM, ERROR, BYPASS, BLOCK) if _absent(profile, infos, role))
    # Without a program to read the activity alone tells whether it heats
    program = HEATING if PROGRAM in absent else canonical(profile, "program", keys.get("program"))
    activity = canonical(profile, "activity", keys.get("activity"))
    for role, state in (("program", program), ("activity", activity)):
        # Offered by the entity but not known to the profile (e.g. a new mode)
        if state == UNKNOWN and keys.get(role) is not None:
            unknown[role] = raws[role] or ""
    flow = profile.get("flow_control", {})
    strategy = next(
        (
            name
            for name, spec in flow.get("strategies", {}).items()
            if all(keys.get(role) in when_values(value) for role, value in spec["when"].items())
        ),
        UNKNOWN,
    )
    spec = flow.get("strategies", {}).get(strategy) or {}
    block = flow.get("heating_block") or {}
    # A heat pump without a block is never blocked; with one, None while its state is unknown
    blocked = False if not block or BLOCK in absent else {block.get("on"): True, block.get("off"): False}.get(keys.get(BLOCK))
    error_key, error_raw = keys.get("error"), raws.get("error")
    fault_key = re.compile(flow["fault"]) if flow.get("fault") else FAULT_KEY
    fault = bool(error_key and fault_key.match(error_key))
    compressor_spec = roles.get("compressor")
    compressor_state = (states.get("compressor") or {}).get("state")
    bypass = values.get(BYPASS)
    return Reading(
        program=program,
        program_key=keys.get("program"),
        activity=activity,
        strategy=strategy,
        blocked=blocked,
        error=NO_ERROR if ERROR in absent else error_key or error_raw,
        fault=fault,
        compressor=compressor_on(compressor_spec, compressor_state),
        values=dict(values),
        bypass_closed_since=_since(states.get(BYPASS)) if bypass == 0 else None,
        activity_since=_since(states.get("activity")),
        # A number (on_above) changes with every value: when it crossed the line is not in its state
        compressor_since=None if compressor_spec and "on_above" in compressor_spec else _since(states.get("compressor")),
        unknown=unknown,
        absent=absent,
        **_setpoint(spec, keys.get("program"), states, values),
    )


def _setpoint(
    spec: dict[str, Any], program_key: str | None, states: dict[str, dict[str, Any] | None], values: dict[str, float | None],
) -> dict[str, Any]:
    """How the strategy takes the set value (5) and, with the heat pump's own curve, what it shows (5.1)."""
    if not spec.get("enabled", True):
        return {}
    if "write" in spec:
        return {"setpoint_kind": DIRECT, "setpoint_role": spec["write"]["role"]}
    curve = spec.get("curve")
    if not curve:
        return {}
    slope, room = values.get(curve["slope"]["role"]), values.get(curve["room"]["role"])
    outside = values.get(curve["outside"])
    flow = None
    if slope is not None and room is not None and outside is not None:
        flow = OwnCurve(factor=float(curve["factor"]), exponent=float(curve["exponent"])).flow(Parameters(slope=slope, room_c=room), outside)
    programs = curve.get("programs")
    adaptation = (states.get(curve["adaptation"]) or {}).get("state") if "adaptation" in curve else None
    return {
        "setpoint_kind": CURVE,
        "program_allowed": programs is None or program_key in programs,
        "curve_slope": slope,
        "curve_room_c": room,
        "curve_flow_c": flow,
        "curve_outside_c": outside,
        "heating_limit_c": _degrees((states.get(limit["role"]) or {}).get("state")) if (limit := curve.get("heating_limit")) else None,
        "heating_limit_k": float(limit["off_above_k"]) if limit else 0.0,
        "adaptation": {"on": True, "off": False}.get(adaptation or ""),
    }


def _degrees(raw: Any) -> float | None:
    """A select key in degrees ("23"); None for off or anything else."""
    try:
        return float(raw) if isinstance(raw, str) and raw not in UNAVAILABLE_STATES else None
    except ValueError:
        return None


@dataclass(frozen=True, kw_only=True)
class Evaluation:
    """Whether the heat pump heats validly, and why not."""

    valid: bool
    # Why heating is not valid, sorted
    frozen: tuple[str, ...] = ()
    # After-runs going on (hot_water, defrost; unknown after a restart of Sunflow)
    after_run: tuple[str, ...] = ()
    # The heat pump limits the flow itself: its effective setpoint, below the set value, is the one in force (guard.py)
    self_limited: bool = False
    # When heating becomes valid if only waiting times hold it (after-runs, bypass settling); else None
    valid_at: datetime | None = None


# Reasons of the frozen list that end by themselves at a known time
_TIMED = ("bypass_settling",)


class HeatingTracker:
    """Valid heating of one heat pump over time: bypass settling, after-runs, self-limiting."""

    def __init__(self, settings: StateSettings) -> None:
        """Initialize with the profile's times."""
        self.settings = settings
        self._bypass_closed_since: datetime | None = None
        # When the bypass settling ends (with bypass_settling)
        self._bypass_settled_at: datetime | None = None
        # End of the last hot water production / defrost by canonical activity
        self._ends: dict[str, datetime] = {}
        self._activity: str | None = None
        self._activity_at: datetime | None = None
        self._limited_since: datetime | None = None
        # Above the heating limit of the heat pump's own curve
        self._above_limit = False
        # Last write of Sunflow's set value (from step 3): the self-limit time counts from it
        self.written_at: datetime | None = None

    def activity_changed(self, old: str, new: str, at: datetime) -> None:
        """The activity changed (state_changed event): an after-run starts when hot water or defrost ends."""
        if old != new and old in self.settings.frozen_after:
            self._ends[old] = max(self._ends.get(old, at), at)

    def _after_runs(self, reading: Reading, now: datetime) -> tuple[str, ...]:
        activity, previous = reading.activity, self._activity
        changed = reading.activity_since
        if previous is not None and previous != activity and previous in self.settings.frozen_after:
            # Seen by sampling (an event may have been missed): ended at the last change, unless
            # that lies before the reading that still showed the old activity
            seen = self._activity_at
            end = changed if changed is not None and (seen is None or changed >= seen) and changed <= now else now
            self._ends[previous] = max(self._ends.get(previous, end), end)
        elif previous is None and activity not in self.settings.frozen_after and self.settings.frozen_after:
            # First reading (Sunflow started): what came before the last change is not known
            longest = max(self.settings.frozen_after.values())
            if reading.activity_since is not None and now - reading.activity_since < longest:
                self._ends[UNKNOWN] = reading.activity_since
        self._activity, self._activity_at = activity, now
        running = []
        for kind, end in self._ends.items():
            length = self.settings.frozen_after.get(kind) or max(self.settings.frozen_after.values())
            # During hot water or defrost itself the activity freezes; the after-run is what follows
            if kind != activity and end <= now < end + length:
                running.append(kind)
        return tuple(sorted(running))

    def _bypass_settled(self, reading: Reading, now: datetime) -> str | None:
        if BYPASS in reading.absent:
            return None
        bypass = reading.bypass
        if bypass is None:
            self._bypass_closed_since = None
            return "bypass_missing"
        if bypass > 0:
            self._bypass_closed_since = None
            return "bypass"
        own = self._bypass_closed_since = self._bypass_closed_since or now
        since = reading.bypass_closed_since or own
        self._bypass_settled_at = since + self.settings.settle_after_bypass
        return None if now - since >= self.settings.settle_after_bypass else "bypass_settling"

    def _self_limited(self, reading: Reading, now: datetime) -> tuple[bool, str | None]:
        """The effective setpoint stays below what Sunflow set: Max T-Vorlauf, or with the heat pump's own curve
        the value of that curve (5.1). Also why it cannot be told (not valid heating then)."""
        if reading.setpoint_kind is None:
            self._limited_since = None
            return False, None
        effective = reading.values.get(FLOW_SETPOINT)
        written = reading.set_value
        if reading.setpoint_kind == CURVE and written is None:
            # Parameters of the curve unknown: nothing to tell
            self._limited_since = None
            return False, None
        if effective is None or written is None:
            self._limited_since = None
            return False, "setpoint_missing"
        if reading.blocked or effective <= 0:
            # Blocked or nothing requested: the heat pump shows no flow setpoint then (HPSU: 0), it limits nothing
            self._limited_since = None
            return False, None
        if written - effective <= self.settings.deadband + 1e-9:
            # Ends without waiting
            self._limited_since = None
            return False, None
        self._limited_since = self._limited_since or now
        since = max(self._limited_since, self.written_at) if self.written_at else self._limited_since
        return now - since > self.settings.self_limit_after, None

    def _heating_limit(self, reading: Reading) -> bool:
        """With its own curve: the heat pump switched the heating circuit off above its heating limit (5.1) - off
        more than the profile's off_above_k above it, on again below it."""
        limit, outside = reading.heating_limit_c, reading.curve_outside_c
        if reading.setpoint_kind != CURVE or limit is None or outside is None:
            self._above_limit = False
        elif outside > limit + reading.heating_limit_k:
            self._above_limit = True
        elif outside < limit:
            self._above_limit = False
        return self._above_limit

    def evaluate(self, reading: Reading, now: datetime, usable: bool) -> Evaluation:
        """Valid heating now: all conditions of section 4 at the same time."""
        frozen: list[str] = []
        if not usable:
            frozen.append("unusable")
        if reading.program != HEATING:
            frozen.append(f"program_{reading.program}")
        if reading.activity != HEATING:
            frozen.append(f"activity_{reading.activity}")
        if (bypass := self._bypass_settled(reading, now)) is not None:
            frozen.append(bypass)
        after_run = self._after_runs(reading, now)
        frozen.extend(f"after_{kind}" for kind in after_run)
        if reading.blocked is None:
            frozen.append("blocked_unknown")
        elif reading.blocked:
            frozen.append("blocked")
        if reading.fault:
            frozen.append("fault")
        elif reading.error is None:
            frozen.append("error_missing")
        limited, reason = self._self_limited(reading, now)
        if reason is not None:
            frozen.append(reason)
        if self._heating_limit(reading):
            frozen.append(HEATING_LIMIT)
        return Evaluation(
            valid=not frozen, frozen=tuple(sorted(frozen)), after_run=after_run, self_limited=limited,
            valid_at=self._valid_at(frozen, after_run),
        )

    def _valid_at(self, frozen: list[str], after_run: tuple[str, ...]) -> datetime | None:
        """When heating becomes valid, if only after-runs and the bypass settling hold it (status: why the set
        value waits and until when); None when valid or something else holds it."""
        timed = {f"after_{kind}" for kind in after_run} | set(_TIMED)
        if not frozen or any(reason not in timed for reason in frozen):
            return None
        ends = []
        for kind in after_run:
            end = self._ends.get(kind)
            length = self.settings.frozen_after.get(kind) or max(self.settings.frozen_after.values())
            if end is None:
                return None
            ends.append(end + length)
        if "bypass_settling" in frozen:
            if self._bypass_settled_at is None:
                return None
            ends.append(self._bypass_settled_at)
        return max(ends) if ends else None
