"""The house model (design/heat_pump.md, 14.1): the hold curve and its inertia in values of the house.

    C · dR/dt = Q − U · (R − A) + G

R room, A outside, Q heat of the heating into the house (kW, mean over time), U heat loss (kW/K), G heat the
house has without heating (kW), C heat storage (kWh/K). Time in hours.

Nothing is fitted here except the transfer Kf: the heat measured while the heating circuit is served against
the flow above the room (kW/K). Everything else comes from the hold curve (curve.py), which learns the same
equation divided by Kf: it holds the room with the flow excess H(x), x = R − A, and an excess beyond it lets
the room rise by (excess − H) / inertia. So

    U = Kf · S,  G = −Kf · P,  C = Kf · inertia,  heat that holds the room = Kf · H(x)

with S, P the line of the hold curve; where a range of the curve knows more than its line, Kf · H(x) holds.
The room is computed in 5 minute steps with the measured heat (14.1: test, chart) or with the heat from a flow
(16: preview, Q = Kf · share · (flow − room)).
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import math
from typing import Any

from .curve import HEATING, Curve, left_out, row_room, served

# One row of heat_pump_samples; more than GAP without a row starts anew from the measured room
STEP = timedelta(minutes=5)
STEP_H = STEP.total_seconds() / 3600
GAP = timedelta(minutes=15)
# Kf: rows with the compressor running at least this share of the row; at least TRANSFER_HOURS of them and a
# coefficient of determination of TRANSFER_R2 make it known
FULL_SHARE = 0.9
TRANSFER_HOURS = 24
TRANSFER_R2 = 0.5
# Physically possible ranges (14.1): they keep nonsense out, they describe no plant
LOSS_RANGE = (0.02, 2.0)
STORAGE_RANGE = (2.0, 500.0)
TAU_RANGE = (5.0, 1000.0)
GAINS_LIMIT = 3.0
# Test: the last TEST_HOURS predicted with the values that applied before them; chart of the last CHART_DAYS,
# restarted from the measured room every CHART_RESTART_H; preview: share of the last SHARE_DAYS, past hours shown
TEST_HOURS = 24
CHART_DAYS = 7
CHART_RESTART_H = 24
SHARE_DAYS = 7
PAST_HOURS = 48
# Why the model is not plausible (14.1)
TRANSFER = "transfer"
LOSS = "loss"
STORAGE = "storage"
TAU = "tau"
GAINS = "gains"


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) else None


def _start(row: dict[str, Any]) -> datetime | None:
    start = row.get("start")
    try:
        start = datetime.fromisoformat(start) if isinstance(start, str) else start
    except ValueError:
        return None
    return start.astimezone(UTC) if isinstance(start, datetime) else None


def _hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def _room(row: dict[str, Any], weights: dict[str, float]) -> float | None:
    """The room of a row for the model: only when every room counts. With a room left out (fast change, not
    reported for real; 6) the mean of the others can lie a kelvin away (rooms differ), which is no change of the
    house."""
    return None if left_out(row) else row_room(row, weights)


def has_heat(rows: list[dict[str, Any]]) -> bool:
    """Whether the heat pump's heat is measured: a heating row holds a heat value."""
    return any(row.get("activity") == HEATING and _num(row.get("heat_w")) is not None for row in rows)


@dataclass(frozen=True, kw_only=True)
class Transfer:
    """Kf: heat per kelvin of flow above the room while the heating circuit is served (kW/K)."""

    kf: float
    spread: float
    r2: float
    hours: float

    @property
    def known(self) -> bool:
        return self.hours >= TRANSFER_HOURS and self.r2 >= TRANSFER_R2 and self.kf > 0


def transfer(rows: list[dict[str, Any]], weights: dict[str, float]) -> Transfer | None:
    """Kf by least squares through the origin of the measured heat against Tv − room: rows heating with the
    compressor running, without a block and with every room counted (6); None without such rows."""
    pairs = []
    for row in rows:
        if row.get("activity") != HEATING or (row.get("flags") or {}).get("blocked"):
            continue
        heat, tv, share = _num(row.get("heat_w")), _num(row.get("tv_c")), _num(row.get("compressor"))
        room = _room(row, weights)
        if heat is None or tv is None or room is None or share is None or share < FULL_SHARE:
            continue
        pairs.append((tv - room, heat / 1000))
    sxx = sum(x * x for x, _ in pairs)
    if len(pairs) < 2 or sxx <= 0:
        return None
    kf = sum(x * y for x, y in pairs) / sxx
    residual = sum((y - kf * x) ** 2 for x, y in pairs)
    mean = sum(y for _, y in pairs) / len(pairs)
    total = sum((y - mean) ** 2 for _, y in pairs)
    return Transfer(
        kf=kf, spread=math.sqrt(residual / (len(pairs) - 1) / sxx), r2=1 - residual / total if total > 0 else 0.0,
        hours=len(pairs) * STEP_H,
    )


@dataclass(frozen=True, kw_only=True)
class Params:
    """The house in kW, kWh/K and hours, from the hold curve and Kf."""

    kf: float
    u: float
    c: float
    g: float
    curve: Curve

    @classmethod
    def of(cls, curve: Curve, kf: float) -> "Params":
        return cls(kf=kf, u=kf * curve.slope, c=kf * curve.inertia_h, g=-kf * curve.shift_k, curve=curve)

    @property
    def tau_h(self) -> float:
        return self.c / self.u if self.u > 0 else math.inf

    def hold_kw(self, room_c: float, outside_c: float) -> float:
        """Heat that holds the room at this outside temperature (Kf · H(x)); where a range of the curve knows
        more than its line, that counts."""
        return self.kf * self.curve.hold_k(room_c - outside_c)

    def step(self, room_c: float, heat_kw: float, outside_c: float, hours: float = STEP_H) -> float:
        """The room after `hours` with this heat (held over the step)."""
        return room_c + (heat_kw - self.hold_kw(room_c, outside_c)) / self.c * hours

    def linear_at(self, x_k: float) -> tuple[float, float]:
        """U and G of a straight line through the hold heat at x = room − outside (the planning, 14.3)."""
        slope = (self.curve.hold_k(x_k + 1.0) - self.curve.hold_k(x_k - 1.0)) / 2
        u = self.kf * max(slope, 1e-3)
        return u, u * x_k - self.kf * self.curve.hold_k(x_k)


def implausible(params: Params, kf: Transfer) -> list[str]:
    """Which values lie outside what is physically possible (14.1); empty when plausible."""
    names = []
    if not kf.known:
        names.append(TRANSFER)
    if not LOSS_RANGE[0] <= params.u <= LOSS_RANGE[1]:
        names.append(LOSS)
    if not STORAGE_RANGE[0] <= params.c <= STORAGE_RANGE[1]:
        names.append(STORAGE)
    if not TAU_RANGE[0] <= params.tau_h <= TAU_RANGE[1]:
        names.append(TAU)
    if abs(params.g) > GAINS_LIMIT:
        names.append(GAINS)
    return names


@dataclass(frozen=True, kw_only=True)
class Step:
    """One 5 minute row as the model runs it: measured heat (kW, 0 without heating), outside, measured room."""

    start: datetime
    heat_kw: float
    outside_c: float
    room_c: float | None


def steps(rows: list[dict[str, Any]], weights: dict[str, float]) -> list[Step]:
    """The rows in order; a heating row without a heat value and a row without outside or without a known activity
    are left out."""
    result = []
    for row in sorted(rows, key=lambda r: _start(r) or datetime.min.replace(tzinfo=UTC)):
        start, outside = _start(row), _num(row.get("outside_c"))
        heating = served(row)
        heat = _num(row.get("heat_w"))
        if start is None or outside is None or heating is None or (heating and heat is None):
            continue
        result.append(Step(
            start=start, heat_kw=heat / 1000 if heating and heat is not None else 0.0, outside_c=outside,
            room_c=_room(row, weights),
        ))
    return result


def run(params: Params, items: list[Step], restart: timedelta | None = None) -> list[float | None]:
    """The model's room at the start of every step: from the measured room, anew after a gap (and every
    `restart`); None before the first measured room."""
    result: list[float | None] = []
    room: float | None = None
    began: datetime | None = None
    previous: Step | None = None
    for item in items:
        gap = previous is None or item.start - previous.start > GAP
        due = restart is not None and began is not None and item.start - began >= restart
        if (gap or due or room is None) and item.room_c is not None:
            room, began = item.room_c, item.start
        elif gap:
            room = None
        elif room is not None and previous is not None:
            room = params.step(room, previous.heat_kw, previous.outside_c)
        result.append(room)
        previous = item
    return result


def hourly(items: list[Step], model: list[float | None]) -> list[tuple[datetime, float, float]]:
    """Per hour the measured and the modelled mean room over the rows that have both."""
    groups: dict[datetime, list[tuple[float, float]]] = {}
    for item, value in zip(items, model, strict=True):
        if item.room_c is not None and value is not None:
            groups.setdefault(_hour(item.start), []).append((item.room_c, value))
    return [
        (hour, sum(m for m, _ in members) / len(members), sum(v for _, v in members) / len(members))
        for hour, members in sorted(groups.items())
    ]


def test(params: Params | None, items: list[Step], now: datetime) -> tuple[float | None, float | None]:
    """The last TEST_HOURS predicted freely from the measured room at their start, with the values of before:
    rms of the model and of "the temperature stays"."""
    if params is None:
        return None, None
    tail = [i for i in items if i.start >= now - timedelta(hours=TEST_HOURS)]
    first = next((i.room_c for i in tail if i.room_c is not None), None)
    if first is None:
        return None, None
    hours = hourly(tail, run(params, tail))
    if not hours:
        return None, None
    model = math.sqrt(sum((p - m) ** 2 for _, m, p in hours) / len(hours))
    stay = math.sqrt(sum((first - m) ** 2 for _, m, _ in hours) / len(hours))
    return model, stay


@dataclass(kw_only=True)
class HouseModel:
    """The house as the planning, the preview and the display need it."""

    params: Params
    transfer: Transfer
    test_rms_k: float | None
    stay_rms_k: float | None
    computed_at: datetime
    # Room as last measured, outside of the last row
    room_c: float
    outside_c: float
    # Part of the time the heating circuit is served (preview)
    share: float
    # Outside range of the rows the transfer rests on
    outside_min_c: float
    outside_max_c: float
    # Measured and modelled room per hour of the last CHART_DAYS
    chart: list[dict[str, Any]] = field(default_factory=list)
    implausible: list[str] = field(default_factory=list)

    @property
    def plausible(self) -> bool:
        return not self.implausible

    @property
    def tested(self) -> bool:
        return self.test_rms_k is not None and self.stay_rms_k is not None and self.test_rms_k < self.stay_rms_k

    @property
    def usable(self) -> bool:
        """Automatic use by the planning (14.2): plausible and better than "it stays" in the test."""
        return self.plausible and self.tested

    def reason(self) -> str | None:
        """Why the model is not usable automatically; None when it is."""
        if not self.plausible:
            return "implausible"
        if not self.tested:
            return "test"
        return None


@dataclass(kw_only=True)
class Learning:
    """What is known about the house and why there is no model yet.

    state: ok (model), learning (the transfer not measured yet), no_heat (the heat pump's heat is not
    measured), no_curve (no hold curve yet), no_rooms, no_heat_pump."""

    state: str
    model: HouseModel | None = None
    heating_hours: float = 0.0
    computed_at: datetime | None = None


def learn(
    rows: list[dict[str, Any]], weights: dict[str, float], curve: Curve | None, before: Curve | None, now: datetime,
) -> Learning:
    """The house model from the hold curve in use and the rows since learning began (14.1); before: the hold
    curve as it was TEST_HOURS ago, for the test."""
    if any(row.get("activity") == HEATING for row in rows) and not has_heat(rows):
        return Learning(state="no_heat", computed_at=now)
    if curve is None:
        return Learning(state="no_curve", computed_at=now)
    kf = transfer(rows, weights)
    if kf is None or kf.kf <= 0:
        return Learning(state="learning", heating_hours=kf.hours if kf else 0.0, computed_at=now)
    params = Params.of(curve, kf.kf)
    items = steps(rows, weights)
    cutoff = now - timedelta(hours=TEST_HOURS)
    earlier = transfer([r for r in rows if (s := _start(r)) is not None and s < cutoff], weights)
    then = Params.of(before, earlier.kf) if before is not None and earlier is not None and earlier.kf > 0 else None
    test_rms, stay_rms = test(then, items, now)
    recent = [i for i in items if i.start >= now - timedelta(days=CHART_DAYS)]
    chart = [
        {"start": hour.isoformat(), "end": (hour + timedelta(hours=1)).isoformat(), "measured": round(m, 2), "model": round(p, 2)}
        for hour, m, p in hourly(recent, run(params, recent, timedelta(hours=CHART_RESTART_H)))
    ]
    measured = next((i for i in reversed(items) if i.room_c is not None), None)
    used = [_num(r.get("outside_c")) for r in rows if r.get("activity") == HEATING]
    outside = [a for a in used if a is not None] or [items[-1].outside_c if items else 0.0]
    model = HouseModel(
        params=params, transfer=kf, test_rms_k=test_rms, stay_rms_k=stay_rms, computed_at=now,
        room_c=measured.room_c if measured is not None and measured.room_c is not None else 0.0,
        outside_c=items[-1].outside_c if items else outside[-1], share=curve.share,
        outside_min_c=min(outside), outside_max_c=max(outside), chart=chart, implausible=implausible(params, kf),
    )
    if measured is None:
        return Learning(state="learning", heating_hours=kf.hours, computed_at=now)
    return Learning(state="ok", model=model, heating_hours=kf.hours, computed_at=now)


# What the house model says in everyday terms (14.1, display)

# Without heating: how far the room falls in COOL_HOURS at COOL_OUTSIDE_C; heating up 1 K at HEAT_OUTSIDE_C with
# the highest heat output delivered so far (at most HEAT_MAX_HOURS); the trend of the next TREND_HOURS
COOL_HOURS = 12
COOL_OUTSIDE_C = 0.0
HEAT_OUTSIDE_C = 5.0
HEAT_MAX_HOURS = 72
TREND_HOURS = 24


def _run_hours(params: Params, room: float, heat_kw: float, outside: float, hours: int) -> list[float]:
    """The room at the end of each hour with this heat held."""
    per_hour = round(1 / STEP_H)
    result = []
    for _ in range(hours):
        for _ in range(per_hour):
            room = params.step(room, heat_kw, outside)
        result.append(room)
    return result


def everyday(
    params: Params, heat_kw: float | None, trend_kw: float | None, setpoint_c: float, room_c: float, outside_c: float,
) -> dict[str, Any]:
    """The house in sentences: how fast it cools without heating, how long 1 K warmer takes at HEAT_OUTSIDE_C with
    the highest heat output delivered so far there (heat_kw), the mean gains; and the room of the next hours from
    now without heating and with the highest output so far at the outside temperature now (trend_kw). Without a
    learned output (None) the heating up and its trend are left out."""
    cooled = _run_hours(params, setpoint_c, 0.0, COOL_OUTSIDE_C, COOL_HOURS)[-1]
    heat_hours = None
    if heat_kw is not None:
        rising = _run_hours(params, setpoint_c, heat_kw, HEAT_OUTSIDE_C, HEAT_MAX_HOURS)
        above = next((i for i, room in enumerate(rising) if room >= setpoint_c + 1.0), None)
        if above is not None:
            before = rising[above - 1] if above else setpoint_c
            heat_hours = above + (setpoint_c + 1.0 - before) / (rising[above] - before)
    full = _run_hours(params, room_c, trend_kw, outside_c, TREND_HOURS) if trend_kw is not None else None
    return {
        "cool_k": round(setpoint_c - cooled, 1), "cool_hours": COOL_HOURS, "cool_outside_c": COOL_OUTSIDE_C,
        "heat_hours": round(heat_hours, 1) if heat_hours is not None else None, "heat_outside_c": HEAT_OUTSIDE_C,
        "heat_power_w": round(heat_kw * 1000) if heat_kw is not None else None,
        "gains_w": round(params.g * 1000),
        "trend": {
            "room_c": round(room_c, 2), "outside_c": round(outside_c, 1), "setpoint_c": setpoint_c,
            "power_w": round(trend_kw * 1000) if trend_kw is not None else None,
            "off": [round(r, 2) for r in _run_hours(params, room_c, 0.0, outside_c, TREND_HOURS)],
            "full": [round(r, 2) for r in full] if full is not None else None,
        },
    }


# Preview of the heating curve (16)


def crossing(start: datetime, rooms: list[float], room0: float, setpoint: float) -> datetime | None:
    """When the room reaches the setpoint from its side (linear between the hours); None if not."""
    below = room0 < setpoint
    previous = room0
    for i, room in enumerate(rooms):
        if (below and room >= setpoint) or (not below and room <= setpoint):
            share = (setpoint - previous) / (room - previous) if room != previous else 1.0
            return start + timedelta(hours=i + share)
        previous = room
    return None


def predict(
    model: HouseModel, start: datetime, outside: list[float], setpoint_c: float, slope: float, shift_k: float,
    limits: tuple[float, float],
) -> dict[str, Any]:
    """The room hour by hour with the hold curve S, P: flow = R + (S · (R − A) + P) / share within the limits of
    the set value, heat Q = Kf · share · (flow − room)."""
    params, share = model.params, max(model.share, 0.05)
    room = model.room_c
    flows, rooms = [], []
    per_hour = round(1 / STEP_H)
    for a in outside:
        flow = min(max(setpoint_c + (slope * (setpoint_c - a) + shift_k) / share, limits[0]), limits[1])
        for _ in range(per_hour):
            room = params.step(room, params.kf * share * (flow - room), a)
        flows.append(round(flow, 2))
        rooms.append(room)
    reach = crossing(start, rooms, model.room_c, setpoint_c)
    return {
        "slope": slope, "shift_k": shift_k, "setpoint_c": setpoint_c,
        "flow_c": flows, "room_c": [round(r, 3) for r in rooms],
        "reach_at": reach.isoformat() if reach else None, "end_c": round(rooms[-1], 2) if rooms else None,
    }


def outside_hours(start: datetime, count: int, hourly_: list[dict[str, Any]], daily: list[dict[str, Any]], measured: float) -> tuple[list[float], str]:
    """Outside per hour: the hourly forecast, then the daily one (mean of high and low), else the measured value."""
    by_hour: dict[datetime, float] = {}
    for item in hourly_:
        try:
            at = _hour(datetime.fromisoformat(item["datetime"]).astimezone(UTC))
        except (KeyError, TypeError, ValueError):
            continue
        if (value := _num(item.get("temperature"))) is not None:
            by_hour[at] = value
    by_day: list[tuple[datetime, float]] = []
    for item in daily:
        try:
            at = datetime.fromisoformat(item["datetime"]).astimezone(UTC)
        except (KeyError, TypeError, ValueError):
            continue
        high, low = _num(item.get("temperature")), _num(item.get("templow"))
        if high is not None:
            by_day.append((at, (high + low) / 2 if low is not None else high))
    by_day.sort()
    last_hourly = max(by_hour, default=None)
    values, source = [], "measured"
    last = measured
    for i in range(count):
        at = start + timedelta(hours=i)
        if at in by_hour:
            last, source = by_hour[at], "forecast"
        elif last_hourly is None or at > last_hourly:
            day = next((v for d, v in by_day if d <= at < d + timedelta(days=1)), None)
            if day is not None:
                last, source = day, "forecast"
        values.append(last)
    return values, source
