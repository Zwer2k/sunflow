"""Values of the protection layer learned from heat_pump_samples (design/heat_pump.md, 10, 11, 13).

Nothing here starts from a value of the profile: every distance is measured at the plant, from the whole
recording (knowledge does not age by the calendar; a newer observation replaces it).
- Swing: how far Tv peaks above its mean in steady running (rows with the compressor on through the row and
  SWING_STEADY_ROWS before, no start among them): a high quantile of tv_max − tv. The unit of every caution.
- Ran through: how far the peak of Tv was above the effective setpoint in rows of steady running without
  events while the compressor ran on - the SEVERAL_TIMES-th largest.
- Stopped: every compressor stop is recorded as an event ("stop", samples.py) with Tv, its peak, the return,
  Tv of the UART node, the effective setpoint, the set value and the activity before. Each is classified: the
  block (also Sunflow's own, switched within STOP_AFTER_WRITE_S before), a defrost or hot water following within
  STOP_CLASSIFY_S, another activity before it, the heat pump following a setpoint of its own (effective setpoint
  above the set value, no write just before) - or unexplained. An unexplained stop with Tv more than a swing
  above the set value in force (the lower of set value and effective setpoint: the effective one follows a
  write some seconds late) is the heat pump's own shutdown rule. It counts at once when the set value was
  lowered within STOP_AFTER_WRITE_S before or its distance is beyond what the compressor ran through; the
  others from SEVERAL_TIMES on. A stop the compressor ran through SEVERAL_TIMES afterwards is refuted.
- Start margin: how far the set value was above the colder of flow and return when the compressor started in
  heating after a pause (off through the row before, effective setpoint at the set value, not after a defrost,
  which the heat pump ends by itself) - the SEVERAL_TIMES-th smallest, with fewer starts the smallest.
- Restart wait: how long the heat pump takes for the restarts it does itself (after a stop in heating that
  defrost or hot water follows, or with a setpoint of its own): a high quantile of these pauses, times
  RESTART_WAIT_FACTOR, at most RESTART_AFTER_S.
- Heat output: the lowest is a low quantile of the heat in steady running of the last weeks; the highest
  delivered so far is kept per range of the outside temperature, from the newest rows of each range (mild
  weeks do not displace what a cold one showed).
Computed from the table every hour; what is kept in heat_pump_state.json is only a cache.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import math
from typing import Any

from .curve import INTERVAL, _float, _start
from .defaults import (
    POWER_HEAT_MAX_W,
    POWER_HEAT_MIN_W,
    POWER_LEARN_DAYS,
    POWER_MAX_QUANTILE,
    POWER_MIN_QUANTILE,
    POWER_MIN_ROWS,
    POWER_RANGE_K,
    POWER_RANGE_MIN_ROWS,
    POWER_RANGE_ROWS,
    PROBE_SWINGS,
    RESTART_AFTER_S,
    RESTART_OWN_MIN,
    RESTART_OWN_QUANTILE,
    RESTART_UNKNOWN_SWINGS,
    RESTART_WAIT_FACTOR,
    SEVERAL_TIMES,
    STEADY_COMPRESSOR_SHARE,
    STOP_AFTER_WRITE_S,
    STOP_CLASSIFY_S,
    STOPS_SHOWN,
    SWING_MIN_ROWS,
    SWING_QUANTILE,
    SWING_STEADY_ROWS,
)
from .limits import ControlSettings

# Cache format in heat_pump_state.json; a different one is computed anew
CACHE_FORMAT = 5
STOP_EVENT = "stop"
START_EVENT = "start"
WRITE_EVENTS = ("write", "foreign_write")
# Classes of a compressor stop
DEFROST = "defrost"
HOT_WATER = "hot_water"
BLOCK = "block"
OTHER = "other"
# The heat pump followed a setpoint of its own, not the set value
OWN = "own_setpoint"
UNEXPLAINED = "unexplained"
# Too recent to tell what followed it
PENDING = "pending"
STOP_CLASSES = (UNEXPLAINED, DEFROST, HOT_WATER, BLOCK, OTHER, OWN, PENDING)
# Stops the heat pump ends with a restart of its own
OWN_RESTART = (DEFROST, HOT_WATER, OWN)


def power_range(outside_c: float) -> int:
    """The range of the outside temperature the heat output is kept in (POWER_RANGE_K wide)."""
    return math.floor(outside_c / POWER_RANGE_K)


@dataclass(frozen=True)
class HeatOutput:
    """The highest heat output delivered so far per range of the outside temperature (range, W), at least one."""

    ranges: tuple[tuple[int, float], ...]

    @property
    def highest(self) -> float:
        return max(w for _, w in self.ranges)

    def at(self, outside_c: float) -> float:
        """At this outside temperature: its range, else the nearest one known (the colder of two as near)."""
        index = power_range(outside_c)
        return min(self.ranges, key=lambda r: (abs(r[0] - index), r[0]))[1]

    def as_list(self) -> list[dict[str, float]]:
        """For the status: per range its outside temperatures and the heat output."""
        return [
            {"from_c": i * POWER_RANGE_K, "to_c": (i + 1) * POWER_RANGE_K, "power_w": round(w)}
            for i, w in sorted(self.ranges)
        ]


def quantile(values: list[float], share: float) -> float:
    """The value below which share of the values lie (no interpolation)."""
    ordered = sorted(values)
    return ordered[int(share * (len(ordered) - 1))]


def _full(row: dict[str, Any] | None) -> bool:
    """The compressor ran through the row (at least STEADY_COMPRESSOR_SHARE of its minutes)."""
    return row is not None and (_float(row.get("compressor")) or 0.0) >= STEADY_COMPRESSOR_SHARE


def steady_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows of steady running: valid heating, the compressor on through the row and SWING_STEADY_ROWS
    rows before, no start in any of them."""
    by_start = {start: row for row in rows if (start := _start(row)) is not None}

    def calm(row: dict[str, Any] | None) -> bool:
        return _full(row) and not any(e.get("kind") == "start" for e in (row or {}).get("events") or [] if isinstance(e, dict))

    result = []
    for start, row in sorted(by_start.items()):
        if (row.get("flags") or {}).get("valid") is not True:
            continue
        if all(calm(by_start.get(start - k * INTERVAL)) for k in range(SWING_STEADY_ROWS + 1)):
            result.append(row)
    return result


def _at(event: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(event["at"])
    except (KeyError, TypeError, ValueError):
        return None


def _writes(rows: list[dict[str, Any]]) -> tuple[list[datetime], list[datetime]]:
    """When the real set value was lowered (by Sunflow or someone else) and when Sunflow set its block."""
    lowered, blocked = [], []
    for row in rows:
        for event in row.get("events") or []:
            if not isinstance(event, dict) or event.get("kind") not in WRITE_EVENTS or event.get("shadow") is True:
                continue
            if (at := _at(event)) is None:
                continue
            value, before = _float(event.get("value_c")), _float(event.get("from_c"))
            if value is not None and before is not None and value < before:
                lowered.append(at)
            if event.get("reason") == "block_on":
                blocked.append(at)
    return lowered, blocked


def swing(steady: list[dict[str, Any]]) -> tuple[float | None, int]:
    """How far Tv peaks above its mean in steady running, and from how many rows; None with too few."""
    swings = [max(peak - tv, 0.0) for row in steady if (tv := _float(row.get("tv_c"))) is not None and (peak := _float(row.get("tv_max_c"))) is not None]
    return (round(quantile(swings, SWING_QUANTILE), 2) if len(swings) >= SWING_MIN_ROWS else None), len(swings)


def distances(steady: list[dict[str, Any]]) -> list[tuple[datetime, float]]:
    """Per row of steady running without events: its start and how far the peak of Tv was above the effective
    setpoint while the compressor ran on."""
    result = []
    for row in steady:
        peak, setpoint, start = _float(row.get("tv_max_c")), _float(row.get("setpoint_c")), _start(row)
        if peak is not None and setpoint is not None and start is not None and not row.get("events"):
            result.append((start, peak - setpoint))
    return result


def survived(ran: list[tuple[datetime, float]]) -> float | None:
    """The distance the compressor ran through several times: the SEVERAL_TIMES-th largest; None with fewer
    than SWING_MIN_ROWS rows."""
    if len(ran) < SWING_MIN_ROWS:
        return None
    return round(sorted((d for _, d in ran), reverse=True)[SEVERAL_TIMES - 1], 2)


def _compressor_events(rows: list[dict[str, Any]]) -> list[tuple[datetime, dict[str, Any], dict[str, Any]]]:
    """Starts and stops of the compressor, oldest first: (time, event, its row)."""
    found = []
    for row in rows:
        for event in row.get("events") or []:
            if isinstance(event, dict) and event.get("kind") in (START_EVENT, STOP_EVENT) and (at := _at(event)) is not None:
                found.append((at, event, row))
    return sorted(found, key=lambda e: e[0])


def classify_stops(rows: list[dict[str, Any]], now: datetime | None = None, swing_k: float | None = None) -> list[dict[str, Any]]:
    """Every compressor stop of the rows with its class, how far Tv was above the set value in force, whether
    the set value was lowered just before, whether it is the heat pump's shutdown rule (rule; needs the swing)
    and how long the compressor stayed off (pause_s; None while it is off)."""
    activities = sorted(((start, row.get("activity")) for row in rows if (start := _start(row)) is not None), key=lambda a: a[0])
    starts = [start for start, _ in activities]
    window = timedelta(seconds=STOP_CLASSIFY_S)
    just = timedelta(seconds=STOP_AFTER_WRITE_S)
    lowered, blocked = _writes(rows)
    events = _compressor_events(rows)
    stops = []
    for index, (at, event, _row) in enumerate(events):
        if event.get("kind") != STOP_EVENT:
            continue
        # The rows overlapping the stop and the following STOP_CLASSIFY_S
        after = {activity for _, activity in activities[bisect_right(starts, at - INTERVAL):bisect_right(starts, at + window)]}
        was_lowered = any(timedelta(0) <= at - w <= just for w in lowered)
        tv, peak = _float(event.get("tv_c")), _float(event.get("tv_max_c"))
        effective, written = _float(event.get("setpoint_c")), _set_value(event)
        own = effective is not None and written is not None and effective - written > (swing_k or 0.0) and not was_lowered
        if event.get("blocked") or any(timedelta(0) <= at - b <= just for b in blocked):
            kind = BLOCK
        elif DEFROST in after:
            kind = DEFROST
        elif HOT_WATER in after:
            kind = HOT_WATER
        elif event.get("activity") not in (None, "heating"):
            kind = OTHER
        elif own:
            kind = OWN
        elif now is not None and at > now - window - INTERVAL:
            kind = PENDING
        else:
            kind = UNEXPLAINED
        # The effective setpoint follows a write some seconds late: the lower of both is in force
        setpoint = min((v for v in (effective, written) if v is not None), default=None)
        top = max((v for v in (tv, peak) if v is not None), default=None)
        uart = _float(event.get("tv_uart_c"))
        margin = round(top - setpoint, 2) if top is not None and setpoint is not None else None
        following = events[index + 1] if index + 1 < len(events) else None
        stops.append({
            "at": event["at"], "kind": kind, "tv_c": tv, "peak_c": top, "tv_uart_c": uart, "tvbh_c": _float(event.get("tvbh_c")),
            "setpoint_c": setpoint, "max_setpoint_c": written, "margin_k": margin,
            "margin_uart_k": round(uart - setpoint, 2) if uart is not None and setpoint is not None else None,
            "lowered": was_lowered,
            "rule": kind == UNEXPLAINED and margin is not None and swing_k is not None and margin > swing_k,
            "heating": event.get("activity") in (None, "heating"),
            "pause_s": round((following[0] - at).total_seconds()) if following is not None and following[1].get("kind") == START_EVENT else None,
        })
    return stops


def stopped(stops: list[dict[str, Any]], ran: list[tuple[datetime, float]], ran_through: float | None) -> tuple[float | None, int]:
    """The smallest distance at which the heat pump's shutdown rule stopped the compressor, and how many stops
    count for it. A stop counts at once when the set value was lowered just before or its distance is beyond
    what the compressor ran through; the others from SEVERAL_TIMES on (the SEVERAL_TIMES-th smallest). A stop
    the compressor ran through SEVERAL_TIMES afterwards is refuted."""
    at_once, others = [], []
    times = [start for start, _ in ran]
    for stop in stops:
        if not stop.get("rule"):
            continue
        margin, at = stop["margin_k"], datetime.fromisoformat(stop["at"])
        if sum(1 for _, distance in ran[bisect_right(times, at):] if distance >= margin) >= SEVERAL_TIMES:
            stop["refuted"] = True
            continue
        (at_once if stop.get("lowered") or ran_through is None or margin > ran_through else others).append(margin)
    limits = ([min(at_once)] if at_once else []) + ([sorted(others)[SEVERAL_TIMES - 1]] if len(others) >= SEVERAL_TIMES else [])
    return (round(min(limits), 2) if limits else None), len(at_once) + len(others)


def start_margins(rows: list[dict[str, Any]], stops: list[dict[str, Any]], swing_k: float | None) -> list[float]:
    """How far the set value was above the colder of flow and return at each start in heating after a pause:
    the compressor off through the row before, no block, the effective setpoint at the set value (within a
    swing). A start after a defrost does not count: the heat pump ends it by itself, whatever the distance."""
    by_start = {start: row for row in rows if (start := _start(row)) is not None}
    kinds = {stop["at"]: stop["kind"] for stop in stops}
    found = []
    stopped_by = None
    for _at_, event, row in _compressor_events(rows):
        if event.get("kind") == STOP_EVENT:
            stopped_by = kinds.get(event.get("at"))
            continue
        if stopped_by == DEFROST or event.get("activity") not in ("heating", "idle") or event.get("blocked"):
            continue
        before = by_start.get(start - INTERVAL) if (start := _start(row)) is not None else None
        if before is None or (_float(before.get("compressor")) or 0.0) > 1 - STEADY_COMPRESSOR_SHARE:
            continue
        effective, written = _float(event.get("setpoint_c")), _set_value(event)
        cold = min((v for v in (_float(event.get("tv_c")), _float(event.get("tr_c"))) if v is not None), default=None)
        following = by_start.get(start + INTERVAL) if start is not None else None
        if HOT_WATER in (row.get("activity"), (following or {}).get("activity")):
            # It started for hot water: the event has the activity of the minute before
            continue
        if effective is None or written is None or cold is None or abs(effective - written) > (swing_k or 0.0) or written <= cold:
            continue
        found.append(round(written - cold, 2))
    return found


def _set_value(event: dict[str, Any]) -> float | None:
    """The set value in force at a start or stop: Max T-Vorlauf, with the heat pump's own curve the flow
    setpoint of that curve (5.1)."""
    curve = _float(event.get("curve_c"))
    return curve if curve is not None else _float(event.get("max_setpoint_c"))


def start_margin(margins: list[float]) -> float | None:
    """The distance that sufficed for a start several times: the SEVERAL_TIMES-th smallest, with fewer starts
    the smallest; None without any."""
    if not margins:
        return None
    return sorted(margins)[SEVERAL_TIMES - 1] if len(margins) >= SEVERAL_TIMES else min(margins)


def restart_wait(stops: list[dict[str, Any]]) -> tuple[float, int]:
    """How long to wait after a stop in heating before it counts as one the heat pump does not end itself (s),
    and from how many of its own restarts: RESTART_WAIT_FACTOR times a high quantile of their pauses, at most
    RESTART_AFTER_S; with fewer than RESTART_OWN_MIN of them RESTART_AFTER_S."""
    pauses = [s["pause_s"] for s in stops if s["kind"] in OWN_RESTART and s.get("heating") and s.get("pause_s") is not None]
    if len(pauses) < RESTART_OWN_MIN:
        return float(RESTART_AFTER_S), len(pauses)
    return min(RESTART_WAIT_FACTOR * quantile(pauses, RESTART_OWN_QUANTILE), float(RESTART_AFTER_S)), len(pauses)


@dataclass(frozen=True, kw_only=True)
class Learned:
    """What was learned, None where the data are not enough yet, and what it rests on."""

    computed_at: datetime
    steady_swing: float | None = None
    swing_rows: int = 0
    # How far Tv was above the setpoint while the compressor ran on (several times), and where the heat pump's
    # shutdown rule stopped it (the smallest that counts; stop_samples: the stops it rests on)
    survived: float | None = None
    stopped: float | None = None
    stop_samples: int = 0
    # How far the set value was above the colder of flow and return at a start, and from how many starts
    start_margin: float | None = None
    start_samples: int = 0
    # How long the heat pump takes for its own restarts (wait before Sunflow restarts), and from how many
    restart_wait_s: float = float(RESTART_AFTER_S)
    own_restarts: int = 0
    stop_counts: dict[str, int] = field(default_factory=dict)
    # The latest stops, newest first (status, UI)
    stops: list[dict[str, Any]] = field(default_factory=list)
    power_min_w: float | None = None
    power_rows: int = 0
    # The highest heat output delivered so far per range of the outside temperature (range -> W)
    power_ranges: dict[int, float] = field(default_factory=dict)

    @property
    def power_max_w(self) -> float | None:
        return max(self.power_ranges.values()) if self.power_ranges else None

    def as_dict(self) -> dict[str, Any]:
        """For the cache in heat_pump_state.json and the status."""
        return {
            "format": CACHE_FORMAT, "computed_at": self.computed_at.isoformat(), "steady_swing": self.steady_swing,
            "swing_rows": self.swing_rows, "survived": self.survived, "stopped": self.stopped,
            "stop_samples": self.stop_samples, "start_margin": self.start_margin, "start_samples": self.start_samples,
            "restart_wait_s": self.restart_wait_s, "own_restarts": self.own_restarts,
            "stop_counts": self.stop_counts, "stops": self.stops, "power_min_w": self.power_min_w,
            "power_rows": self.power_rows, "power_ranges": {str(k): v for k, v in self.power_ranges.items()},
            "power_max_w": self.power_max_w,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Learned | None":
        """From the cache; None if unreadable or of another format."""
        if not isinstance(data, dict) or data.get("format") != CACHE_FORMAT:
            return None
        try:
            return cls(
                computed_at=datetime.fromisoformat(data["computed_at"]),
                steady_swing=_float(data.get("steady_swing")),
                swing_rows=int(data.get("swing_rows") or 0),
                survived=_float(data.get("survived")),
                stopped=_float(data.get("stopped")),
                stop_samples=int(data.get("stop_samples") or 0),
                start_margin=_float(data.get("start_margin")),
                start_samples=int(data.get("start_samples") or 0),
                restart_wait_s=_float(data.get("restart_wait_s")) or float(RESTART_AFTER_S),
                own_restarts=int(data.get("own_restarts") or 0),
                stop_counts={k: int(v) for k, v in (data.get("stop_counts") or {}).items() if k in STOP_CLASSES},
                stops=[s for s in data.get("stops") or [] if isinstance(s, dict)],
                power_min_w=_float(data.get("power_min_w")),
                power_rows=int(data.get("power_rows") or 0),
                power_ranges={int(k): float(v) for k, v in (data.get("power_ranges") or {}).items()},
            )
        except (KeyError, TypeError, ValueError):
            return None


def learn(rows: list[dict[str, Any]], now: datetime) -> Learned:
    """Swing, distances to the setpoint, start margin, restart wait and heat output range from the rows
    (oldest first)."""
    steady = steady_rows(rows)
    swing_k, swing_rows = swing(steady)
    recent = now - timedelta(days=POWER_LEARN_DAYS)
    heats = [
        heat for row in steady
        if (heat := _float(row.get("heat_w"))) is not None and POWER_HEAT_MIN_W <= heat <= POWER_HEAT_MAX_W
        and (start := _start(row)) is not None and start >= recent
    ]
    ran = distances(steady)
    ran_through = survived(ran)
    stops = classify_stops(rows, now, swing_k)
    stop_at, stop_samples = stopped(stops, ran, ran_through)
    starts = start_margins(rows, stops, swing_k)
    wait_s, own_restarts = restart_wait(stops)
    return Learned(
        computed_at=now,
        steady_swing=swing_k,
        swing_rows=swing_rows,
        survived=ran_through,
        stopped=stop_at,
        stop_samples=stop_samples,
        start_margin=start_margin(starts),
        start_samples=len(starts),
        restart_wait_s=round(wait_s),
        own_restarts=own_restarts,
        stop_counts={kind: sum(1 for s in stops if s["kind"] == kind) for kind in STOP_CLASSES},
        stops=list(reversed(stops[-STOPS_SHOWN:])),
        power_min_w=round(quantile(heats, POWER_MIN_QUANTILE)) if len(heats) >= POWER_MIN_ROWS else None,
        power_rows=len(heats),
        power_ranges=highest_output(steady),
    )


def highest_output(steady: list[dict[str, Any]]) -> dict[int, float]:
    """Per range of the outside temperature a high quantile of the heat of its newest steady rows (oldest first)."""
    by_range: dict[int, list[float]] = {}
    for row in steady:
        heat, outside = _float(row.get("heat_w")), _float(row.get("outside_c"))
        if heat is not None and outside is not None and POWER_HEAT_MIN_W <= heat <= POWER_HEAT_MAX_W:
            by_range.setdefault(power_range(outside), []).append(heat)
    return {
        index: round(quantile(heats[-POWER_RANGE_ROWS:], POWER_MAX_QUANTILE))
        for index, heats in sorted(by_range.items()) if len(heats) >= POWER_RANGE_MIN_ROWS
    }


@dataclass(frozen=True, kw_only=True)
class Values:
    """What the protection layer uses now. The distances are learned or unknown (None): there are no start
    values. Without swing and what the compressor ran through Sunflow does not write (ready)."""

    steady_swing: float | None
    survived: float | None
    stopped: float | None
    start_margin: float | None
    restart_wait_s: float
    power_min_w: float
    # The highest heat output delivered so far per range of the outside temperature (learned; None before): shown
    # and the bound of the planning, no limit of the control
    heat_output: HeatOutput | None
    # Where the lowest heat output comes from: start, learned
    sources: dict[str, str]

    @property
    def ready(self) -> bool:
        return self.steady_swing is not None and self.survived is not None

    @property
    def power_max_w(self) -> float | None:
        """The highest heat output delivered so far at any outside temperature."""
        return self.heat_output.highest if self.heat_output is not None else None

    def allowed(self, probing: bool = False) -> float | None:
        """How far the peak of Tv may be above the set value: what the compressor ran through (probing:
        PROBE_SWINGS swings beyond), never closer than a swing to where it stopped."""
        if self.steady_swing is None or self.survived is None:
            return None
        distance = self.survived + (PROBE_SWINGS * self.steady_swing if probing else 0.0)
        return min(distance, self.stopped - self.steady_swing) if self.stopped is not None else distance

    def restart_margin(self) -> float | None:
        """The start margin of a restart: learned, unknown RESTART_UNKNOWN_SWINGS swings."""
        if self.start_margin is not None:
            return self.start_margin
        return RESTART_UNKNOWN_SWINGS * self.steady_swing if self.steady_swing is not None else None

    def as_dict(self) -> dict[str, Any]:
        """For the status."""
        def two(value: float | None) -> float | None:
            return round(value, 2) if value is not None else None

        return {
            "ready": self.ready,
            "steady_swing": two(self.steady_swing), "survived": two(self.survived), "stopped": two(self.stopped),
            "allowed": two(self.allowed()), "allowed_probing": two(self.allowed(probing=True)),
            "start_margin": two(self.start_margin), "restart_margin": two(self.restart_margin()),
            "restart_wait_s": round(self.restart_wait_s),
            "power_min_w": round(self.power_min_w),
            "power_max_w": round(self.power_max_w) if self.power_max_w is not None else None,
            "power_ranges": self.heat_output.as_list() if self.heat_output is not None else [],
            "sources": self.sources,
        }


def values(settings: ControlSettings, learned: Learned | None) -> Values:
    """The learned distances (None where not learned yet); the lowest heat output learned, else the start value
    of the profile; the highest heat output delivered so far per range of the outside temperature (never below the
    lowest), None before one is learned."""
    power_min = learned.power_min_w if learned and learned.power_min_w is not None else settings.power_min_w
    ranges = learned.power_ranges if learned else {}
    return Values(
        steady_swing=learned.steady_swing if learned else None,
        survived=learned.survived if learned else None,
        stopped=learned.stopped if learned else None,
        start_margin=learned.start_margin if learned else None,
        restart_wait_s=learned.restart_wait_s if learned else float(RESTART_AFTER_S),
        power_min_w=power_min,
        heat_output=HeatOutput(tuple((i, max(w, power_min)) for i, w in sorted(ranges.items()))) if ranges else None,
        sources={"power": "learned" if learned and learned.power_min_w is not None else "start"},
    )
