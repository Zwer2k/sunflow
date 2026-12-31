"""Hold curve, learned from heat_pump_samples (design/heat_pump.md, 8).

    flow = R + H(R − A) / share

R is the room setpoint, A the outside temperature. H(x) is the flow excess over the room - the measured flow
temperature minus the room temperature, averaged over time, with 0 while the heating circuit is not served
(hot water, defrost, block, standby) - that holds the room at x = room − outside; share is the part of the
time the heating circuit is served.

Learned from every hour since learning began, whether the room was at its setpoint or not: each hour gives an
observation over the last hours - x, the mean flow excess y and the drift of the room. A room that drifts got
too much or too little: the flow excess that would have held it is y − inertia · drift. The inertia (hours the
room needs per kelvin of flow excess) is fitted with a straight line H = S · x + P through all observations,
pulled to the start values (S₀, P₀, inertia of the heating surface type) as if CURVE_PRIOR_HOURS hours said so.
Observations are kept per range of x: what a range knows beyond the line is kept with it, and an observation
is displaced only by newer ones of its own range - what was learned in frost stays through mild weeks and the
other way round. A point set by the user replaces what its range knew and counts like CURVE_USER_POINT_H hours
measured there, until newer observations of that range displace it.

Helpers shared with learned.py (rows of heat_pump_samples) live here as well. The observations (Knowledge) are
computed from the table; the fitted curve kept in heat_pump_state.json is only a cache.
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
import math
from typing import Any

import numpy as np

from .defaults import (
    CURVE_DISPLACE_H,
    CURVE_INERTIA_RANGE_H,
    CURVE_PRIOR_HOURS,
    CURVE_PRIOR_X_K,
    CURVE_RANGE_K,
    CURVE_RANGE_KEEP,
    CURVE_SHARE_HOURS,
    CURVE_SHARE_MIN,
    CURVE_SHIFT_RANGE_K,
    CURVE_SHRINK_H,
    CURVE_SLOPE_RANGE,
    CURVE_USER_POINT_H,
    CURVE_WINDOW_H,
    CURVE_WINDOW_MIN_H,
    curve_inertia_h,
    curve_slope,
)
from .rooms import plausible
from .states import HEATING, UNKNOWN

INTERVAL = timedelta(minutes=5)
HOUR = timedelta(hours=1)
ROWS_PER_HOUR = HOUR // INTERVAL
# Cache format of a curve in heat_pump_state.json; a different one is computed anew
CACHE_FORMAT = 5
# Where the start slope comes from
FROM_HEAT_PUMP = "heat_pump"
FROM_SURFACE = "surface"
FROM_USER = "user"
FROM_LEARNED = "learned"
# Scale of the drift in the fit of the inertia (K per SCALE hours), so its numbers are of the size of the others
_DRIFT_SCALE = 100.0


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _start(row: dict[str, Any]) -> datetime | None:
    start = row.get("start")
    if isinstance(start, datetime):
        return start.astimezone(UTC)
    try:
        return datetime.fromisoformat(start).astimezone(UTC) if isinstance(start, str) else None
    except ValueError:
        return None


def _hour(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def left_out(row: dict[str, Any]) -> tuple[str, ...]:
    """The rooms the control did not count in a row (6): changing fast, not reported for real or not plausible (also
    in rows from before that rule)."""
    flags = row.get("flags") or {}
    absurd = (e for e, v in (row.get("rooms") or {}).items() if (value := _float(v)) is not None and not plausible(value))
    return tuple(sorted({*(flags.get("ventilation") or ()), *(flags.get("stale") or ()), *absurd}))


def served(row: dict[str, Any]) -> bool | None:
    """Whether the heating circuit was served in a row; None when what the heat pump did is not known (its values
    were missing while the rooms and the outside went on)."""
    activity = row.get("activity")
    return None if activity in (None, UNKNOWN) else activity == HEATING


def row_room(row: dict[str, Any], weights: dict[str, float], left_out: tuple[str, ...] | list[str] = ()) -> float | None:
    """Weighted mean of the configured rooms in a row, without the rooms left out; None without one of them."""
    total = weight = 0.0
    for entity_id, value in (row.get("rooms") or {}).items():
        if entity_id in weights and entity_id not in left_out and (number := _float(value)) is not None:
            total += number * weights[entity_id]
            weight += weights[entity_id]
    return total / weight if weight > 0 else None


def usable_slope(value: float | None, slope_range: tuple[float, float]) -> float | None:
    """A slope the heat pump reports as start value: above 0 (0 = not set) and within the range, else None."""
    low, high = slope_range
    return value if value is not None and value > 0 and low <= value <= high else None


def range_of(x_k: float) -> int:
    """The range of room − outside a value lies in."""
    return math.floor(x_k / CURVE_RANGE_K)


def range_center(index: int) -> float:
    """Room − outside in the middle of a range."""
    return (index + 0.5) * CURVE_RANGE_K


@dataclass(frozen=True, kw_only=True)
class Start:
    """Start values of the curve and where they came from (user, heat_pump, learned or surface)."""

    slope: float
    shift_k: float
    source: str

    def same(self, slope: float, shift_k: float) -> bool:
        return abs(self.slope - slope) < 1e-6 and abs(self.shift_k - shift_k) < 1e-6


def start_values(
    slope: float | None, shift_k: float | None, source: str | None, surface: str | None, heat_pump_slope: float | None,
) -> Start:
    """The start values: the stored ones (the user's, read from the heat pump or taken over from the learned
    curve); while none is stored, the heat pump's own slope, else the heating surface type's; shift 0."""
    if slope is not None:
        return Start(slope=slope, shift_k=shift_k or 0.0, source=source or FROM_USER)
    if heat_pump_slope is not None and heat_pump_slope > 0:
        return Start(slope=heat_pump_slope, shift_k=shift_k or 0.0, source=FROM_HEAT_PUMP)
    return Start(slope=curve_slope(surface), shift_k=shift_k or 0.0, source=FROM_SURFACE)


@dataclass(frozen=True, kw_only=True)
class UserPoint:
    """A point of the hold curve the user set: the flow excess that holds the room at x = room − outside."""

    at: datetime
    x_k: float
    excess_k: float
    # Share of the time heating when it was set: the flow the user meant is excess ÷ share; None: set before it was kept
    share: float | None = None

    def excess_at(self, share: float) -> float:
        """The mean excess over time that gives the user's flow while the heating circuit is served this share of it."""
        return self.excess_k if self.share is None else self.excess_k / self.share * share


# Observations


def row_values(row: dict[str, Any], weights: dict[str, float]) -> tuple[float, float, float] | None:
    """Room (without the rooms the control did not count), outside and flow excess of a 5 minute row; None when the room,
    outside, what the heat pump did or - while the heating circuit is served - the flow temperature is not known."""
    room = row_room(row, weights, left_out(row))
    outside = _float(row.get("outside_c"))
    heating = served(row)
    if room is None or outside is None or heating is None:
        return None
    if not heating:
        return room, outside, 0.0
    flow = _float(row.get("tv_c"))
    return (room, outside, flow - room) if flow is not None else None


@dataclass(kw_only=True)
class Knowledge:
    """The observations the hold curve rests on, taken hour by hour from heat_pump_samples.

    Kept in memory and computed anew from the table after a restart: tail are the last hours without a gap
    (start, room, outside, flow excess, rows), ranges the observations per range of room − outside, oldest
    first (end of the window, x, y, drift per hour, weight), served the rows per hour without a block and
    those of them with the heating circuit served.
    """

    # What the observations depend on besides the table: the rooms with their weights and when learning began
    key: str
    since: datetime
    # Hours before it are taken in
    until: datetime | None = None
    tail: list[tuple[datetime, float, float, float, int]] = field(default_factory=list)
    ranges: dict[int, list[tuple[datetime, float, float, float, float]]] = field(default_factory=dict)
    served: list[tuple[datetime, int, int]] = field(default_factory=list)

    @property
    def read_from(self) -> datetime:
        """Rows from here on are not taken in yet."""
        return self.until if self.until is not None else self.since

    def due(self, now: datetime) -> bool:
        """An hour not taken in yet has ended (its last row is stored an interval later)."""
        return _hour(now - INTERVAL) > max(self.read_from, _hour(self.since))

    def take(self, rows: list[dict[str, Any]], weights: dict[str, float], upto: datetime) -> None:
        """Take in the hours that ended before upto, from the rows starting at read_from (any order)."""
        first = _hour(self.read_from)
        last = _hour(upto)
        by_hour: dict[datetime, list[dict[str, Any]]] = {}
        for row in rows:
            start = _start(row)
            if start is not None and self.since <= start and first <= start < last:
                by_hour.setdefault(_hour(start), []).append(row)
        hour = first
        while hour < last:
            self._hour(hour, by_hour.get(hour, []), weights)
            hour += HOUR
        if last > first:
            self.until = last

    def _hour(self, hour: datetime, rows: list[dict[str, Any]], weights: dict[str, float]) -> None:
        counted = [heating for row in rows if (heating := served(row)) is not None and not (row.get("flags") or {}).get("blocked")]
        if counted:
            self.served.append((hour, sum(counted), len(counted)))
            del self.served[:-CURVE_SHARE_HOURS]
        values = [v for row in rows if (v := row_values(row, weights)) is not None]
        if not values:
            # A gap (mode off, nothing read, no room): the windows start anew behind it
            self.tail = []
            return
        if self.tail and self.tail[-1][0] != hour - HOUR:
            self.tail = []
        count = len(values)
        self.tail.append((hour, sum(v[0] for v in values) / count, sum(v[1] for v in values) / count, sum(v[2] for v in values) / count, count))
        del self.tail[:-CURVE_WINDOW_H]
        size = len(self.tail)
        if size < CURVE_WINDOW_MIN_H:
            return
        rooms = [h[1] for h in self.tail]
        x = sum(h[1] - h[2] for h in self.tail) / size
        y = sum(h[3] for h in self.tail) / size
        # Change of the room per hour between the first and the last hours of the window
        edge = 3 if size >= 9 else 2
        drift = (sum(rooms[-edge:]) - sum(rooms[:edge])) / edge / (size - edge)
        # A shorter window and hours with rows missing count less
        weight = size / CURVE_WINDOW_H * min(sum(h[4] for h in self.tail) / (size * ROWS_PER_HOUR), 1.0)
        kept = self.ranges.setdefault(range_of(x), [])
        kept.append((hour + HOUR, x, y, drift, weight))
        del kept[:-CURVE_RANGE_KEEP]

    def until_then(self, cutoff: datetime) -> "Knowledge":
        """What was known at cutoff: the observations and hours that ended by then (test of the house model, 14.1)."""
        return Knowledge(
            key=self.key, since=self.since, until=min(self.until, cutoff) if self.until else None,
            ranges={k: kept for k, items in self.ranges.items() if (kept := [o for o in items if o[0] <= cutoff])},
            served=[s for s in self.served if s[0] + HOUR <= cutoff],
        )

    @property
    def share(self) -> float:
        """Part of the time the heating circuit was served over the last hours without a block; 1 without rows."""
        heating = sum(h for _, h, _ in self.served)
        counted = sum(c for _, _, c in self.served)
        return min(max(heating / counted, CURVE_SHARE_MIN), 1.0) if counted else 1.0

    @property
    def latest(self) -> tuple[datetime, float, float, float, float] | None:
        """The newest observation."""
        return max((kept[-1] for kept in self.ranges.values() if kept), key=lambda o: o[0], default=None)


@dataclass(frozen=True, kw_only=True)
class Curve:
    """The hold curve in use: the line, what each range knows beyond it, the inertia and what it rests on."""

    slope: float
    shift_k: float
    start_slope: float
    start_shift_k: float
    start_source: str
    # Hours of observations the curve rests on (weights of the observations that count)
    hours: float
    # Share of the observations in the line (0-1); the rest is the start
    learned_share: float
    computed_at: datetime
    # What it depends on besides the table (rooms, start of learning, start values, points of the user,
    # heating surface type); a change fits it anew
    key: str = ""
    # Hours the room needs per kelvin of flow excess beyond the hold curve
    inertia_h: float = 100.0
    # Part of the time the heating circuit is served
    share: float = 1.0
    # Per range of room − outside: what it knows beyond the line (K) and the hours it rests on
    residuals: dict[int, float] = field(default_factory=dict)
    weights: dict[int, float] = field(default_factory=dict)
    # Ranges that rest on a point of the user
    user_ranges: tuple[int, ...] = ()
    since: datetime | None = None

    @property
    def start(self) -> Start:
        return Start(slope=self.start_slope, shift_k=self.start_shift_k, source=self.start_source)

    def line_k(self, x_k: float) -> float:
        """The line at x = room − outside."""
        return self.slope * x_k + self.shift_k

    def hold_k(self, x_k: float) -> float:
        """Flow excess over the room (mean over time) that holds it at x = room − outside: the line plus what
        the ranges know beyond it, between their centres in a straight line, outside them that of the nearest."""
        if not self.residuals:
            return self.line_k(x_k)
        keys = sorted(self.residuals)
        centers = [range_center(k) for k in keys]
        if x_k <= centers[0]:
            extra = self.residuals[keys[0]]
        elif x_k >= centers[-1]:
            extra = self.residuals[keys[-1]]
        else:
            i = next(i for i in range(1, len(keys)) if x_k <= centers[i])
            part = (x_k - centers[i - 1]) / (centers[i] - centers[i - 1])
            extra = self.residuals[keys[i - 1]] + part * (self.residuals[keys[i]] - self.residuals[keys[i - 1]])
        return self.line_k(x_k) + extra

    def flow_c(self, room_c: float, outside_c: float) -> float:
        """The flow while the heating circuit is served that holds the room at an outside temperature."""
        return room_c + self.hold_k(room_c - outside_c) / self.share

    def as_dict(self) -> dict[str, Any]:
        """For the cache in heat_pump_state.json."""
        return {
            "format": CACHE_FORMAT, "slope": self.slope, "shift_k": self.shift_k, "start_slope": self.start_slope,
            "start_shift_k": self.start_shift_k, "start_source": self.start_source, "hours": self.hours,
            "learned_share": self.learned_share, "computed_at": self.computed_at.isoformat(), "key": self.key,
            "inertia_h": self.inertia_h, "share": self.share,
            "residuals": {str(k): v for k, v in self.residuals.items()}, "weights": {str(k): v for k, v in self.weights.items()},
            "user_ranges": list(self.user_ranges), "since": self.since.isoformat() if self.since else None,
        }

    def status(self) -> dict[str, Any]:
        """For the status and the UI."""
        return {
            "slope": round(self.slope, 3), "shift_k": round(self.shift_k, 2), "start_slope": round(self.start_slope, 3),
            "start_shift_k": round(self.start_shift_k, 2), "start_source": self.start_source, "hours": round(self.hours, 1),
            "learned_pct": round(100 * self.learned_share), "computed_at": self.computed_at.isoformat(),
            "inertia_h": round(self.inertia_h), "share": round(self.share, 2), "ranges": len(self.residuals),
            "since": self.since.isoformat() if self.since else None,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Curve | None":
        """From the cache; None if unreadable or of another format."""
        if not isinstance(data, dict) or data.get("format") != CACHE_FORMAT:
            return None
        try:
            since = data.get("since")
            return cls(
                slope=float(data["slope"]), shift_k=float(data["shift_k"]), start_slope=float(data["start_slope"]),
                start_shift_k=float(data["start_shift_k"]), start_source=str(data["start_source"]), hours=float(data["hours"]),
                learned_share=float(data["learned_share"]),
                computed_at=datetime.fromisoformat(data["computed_at"]), key=str(data.get("key") or ""),
                inertia_h=float(data["inertia_h"]), share=float(data["share"]),
                residuals={int(k): float(v) for k, v in data["residuals"].items()},
                weights={int(k): float(v) for k, v in data["weights"].items()},
                user_ranges=tuple(int(k) for k in data["user_ranges"]),
                since=datetime.fromisoformat(since) if since else None,
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            return None


def start_curve(start: Start, now: datetime, key: str = "", surface: str | None = None) -> Curve:
    """The curve before anything is learned: the start values and the inertia of the heating surface type."""
    return Curve(
        slope=start.slope, shift_k=start.shift_k, start_slope=start.slope, start_shift_k=start.shift_k,
        start_source=start.source, hours=0.0, learned_share=0.0, computed_at=now, key=key, inertia_h=curve_inertia_h(surface),
    )


def counted(
    knowledge: Knowledge | None, points: list[UserPoint], share: float = 1.0,
) -> dict[int, list[tuple[float, float, float, float, bool]]]:
    """Per range what counts now, as (x, y, drift, weight, user): the newest point of the user in a range
    replaces what the range knew before it, with its flow at today's share of the time heating; every entry weighs
    half once CURVE_DISPLACE_H hours newer ones of its range came."""
    entries: dict[int, list[tuple[datetime, float, float, float, float, bool]]] = {}
    for index, kept in (knowledge.ranges.items() if knowledge is not None else ()):
        entries.setdefault(index, []).extend((at, x, y, drift, weight, False) for at, x, y, drift, weight in kept)
    newest: dict[int, UserPoint] = {}
    for point in points:
        index = range_of(point.x_k)
        if index not in newest or point.at > newest[index].at:
            newest[index] = point
    for index, point in newest.items():
        later = [e for e in entries.get(index, []) if e[0] > point.at]
        entries[index] = [(point.at, point.x_k, point.excess_at(share), 0.0, CURVE_USER_POINT_H, True), *later]
    result: dict[int, list[tuple[float, float, float, float, bool]]] = {}
    for index, items in entries.items():
        newer = 0.0
        weighed = []
        for _, x, y, drift, weight, user in sorted(items, key=lambda e: e[0], reverse=True):
            weighed.append((x, y, drift, weight * 0.5 ** (newer / CURVE_DISPLACE_H), user))
            newer += CURVE_USER_POINT_H if user else 1.0
        if weighed:
            result[index] = weighed
    return result


def _solve(rows: list[tuple[float, ...]], values: list[float], weights: list[float]) -> np.ndarray:
    root = np.sqrt(np.array(weights))
    return np.linalg.lstsq(np.array(rows) * root[:, None], np.array(values) * root, rcond=None)[0]


def fit(
    knowledge: Knowledge | None, points: list[UserPoint], start: Start, now: datetime, surface: str | None = None,
    slope_range: tuple[float, float] = CURVE_SLOPE_RANGE, key: str = "",
) -> Curve:
    """The hold curve from the observations and the user's points, pulled to the start values.

    The inertia k: the geometric mean of what both directions of the fit give (the drift explained by the flow
    excess, where noise of the excess makes k too large, and the flow excess explained by the drift, where
    noise of the drift makes it too small), each pulled to the heating surface type's start value. Then the
    line through the flow excess that would have held the room (y − k · drift); an observation with a large
    drift counts less. Then per range the weighted mean of what is left beyond the line.
    """
    per_range = counted(knowledge, points, knowledge.share if knowledge is not None else 1.0)
    entries = [e for items in per_range.values() for e in items]
    inertia0 = curve_inertia_h(surface)
    if not entries:
        return replace(
            start_curve(start, now, key, surface), share=knowledge.share if knowledge is not None else 1.0,
            since=knowledge.since if knowledge is not None else None,
        )
    prior = CURVE_PRIOR_HOURS / len(CURVE_PRIOR_X_K)
    prior_y = [start.slope * x + start.shift_k for x in CURVE_PRIOR_X_K]
    weights = [e[3] for e in entries]
    # The drift explained by flow excess and x
    answer = _solve(
        [*((e[1], e[0], 1.0) for e in entries), *((y, x, 1.0) for x, y in zip(CURVE_PRIOR_X_K, prior_y, strict=True)), (1.0, 0.0, 0.0)],
        [*(e[2] * _DRIFT_SCALE for e in entries), *(0.0 for _ in CURVE_PRIOR_X_K), _DRIFT_SCALE / inertia0],
        [*weights, *(prior for _ in CURVE_PRIOR_X_K), 9.0],
    )
    low, high = CURVE_INERTIA_RANGE_H
    by_drift = min(max(_DRIFT_SCALE / answer[0], low), high) if answer[0] > 1e-3 else high
    # The flow excess explained by x and the drift
    answer = _solve(
        [*((e[0], 1.0, e[2]) for e in entries), *((x, 1.0, 0.0) for x in CURVE_PRIOR_X_K), (0.0, 0.0, 1.0)],
        [*(e[1] for e in entries), *prior_y, inertia0],
        [*weights, *(prior for _ in CURVE_PRIOR_X_K), 0.0025],
    )
    by_excess = min(max(float(answer[2]), low), high)
    inertia = math.sqrt(by_drift * by_excess)
    # The line through the flow excess that would have held the room
    held = [e[1] - inertia * e[2] for e in entries]
    calm = [e[3] / (1.0 + (inertia * e[2]) ** 2) for e in entries]
    xs = [*(e[0] for e in entries), *CURVE_PRIOR_X_K]
    ys = [*held, *prior_y]
    ws = [*calm, *(prior for _ in CURVE_PRIOR_X_K)]
    answer = _solve([(x, 1.0) for x in xs], ys, ws)
    total = sum(ws)
    mean_x = sum(w * x for w, x in zip(ws, xs, strict=True)) / total
    mean_y = sum(w * y for w, y in zip(ws, ys, strict=True)) / total
    slope = min(max(float(answer[0]), slope_range[0]), slope_range[1])
    shift = min(max(mean_y - slope * mean_x, -CURVE_SHIFT_RANGE_K), CURVE_SHIFT_RANGE_K)
    residuals: dict[int, float] = {}
    hours: dict[int, float] = {}
    user_ranges = []
    for index, items in per_range.items():
        user = any(e[4] for e in items)
        weight = [e[3] / (1.0 + (inertia * e[2]) ** 2) for e in items]
        beyond = sum(w * (e[1] - inertia * e[2] - (slope * e[0] + shift)) for w, e in zip(weight, items, strict=True))
        # A point of the user is what the user wants there: not damped towards the line
        residuals[index] = beyond / (sum(weight) + (0.0 if user else CURVE_SHRINK_H))
        hours[index] = sum(e[3] for e in items)
        if user:
            user_ranges.append(index)
    data = sum(weights)
    return Curve(
        slope=slope, shift_k=shift, start_slope=start.slope, start_shift_k=start.shift_k, start_source=start.source,
        hours=data, learned_share=data / (data + CURVE_PRIOR_HOURS), computed_at=now, key=key, inertia_h=inertia,
        share=knowledge.share if knowledge is not None else 1.0, residuals=residuals, weights=hours,
        user_ranges=tuple(sorted(user_ranges)), since=knowledge.since if knowledge is not None else None,
    )


def learn(
    rows: list[dict[str, Any]], weights: dict[str, float], start: Start, now: datetime, since: datetime, surface: str | None = None,
    slope_range: tuple[float, float] = CURVE_SLOPE_RANGE, points: list[UserPoint] | None = None, key: str = "",
) -> tuple[Knowledge, Curve]:
    """The observations and the curve from all rows since learning began (any order)."""
    knowledge = Knowledge(key=key, since=since)
    knowledge.take(rows, weights, now)
    return knowledge, fit(knowledge, points or [], start, now, surface, slope_range, key)
