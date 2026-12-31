"""Hold curve flow = R + H(R − A) / share (design/heat_pump.md, 8): start values (stored, the heat pump's slope,
the heating surface type's), learning from every hour with the drift of the room, knowledge per range of the
outside temperature, points of the user, the flow target from curve and correction, the API; with synthetic data."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import CurvePoint, DeviceConfig, HouseSettings, Room, SunflowConfig
from sunflow.heat_pump.curve import (
    FROM_HEAT_PUMP,
    FROM_SURFACE,
    FROM_USER,
    Curve,
    Knowledge,
    Start,
    UserPoint,
    fit,
    learn,
    range_center,
    range_of,
    row_values,
    start_curve,
    start_values,
)
from sunflow.heat_pump.defaults import CURVE_PRIOR_HOURS, CURVE_RANGE_K, CURVE_WINDOW_MIN_H, HEATING_SURFACES, curve_inertia_h, curve_slope
from sunflow.heat_pump.samples import Minute
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore
from sunflow.heat_pump.states import Evaluation, Reading

NOW = datetime(2026, 11, 21, 12, tzinfo=UTC)
FIVE = timedelta(minutes=5)
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
ROOM = "sensor.wohnzimmer"
OTHER = "sensor.kueche"
WEIGHTS = {ROOM: 1.0}
PROFILE = "daikin_heat_pump_control/rocon"
# The house the rows come from: this flow excess holds the room at x = room − outside; it needs INERTIA hours
# per kelvin of flow excess beyond it
S_TRUE, P_TRUE, INERTIA, SETPOINT = 0.3, 1.0, 60.0, 21.0
START = Start(slope=0.5, shift_k=0.0, source=FROM_HEAT_PUMP)


def _curve(slope: float, shift: float, start_slope: float = 0.5, start_shift: float = 0.0, hours: float = 50.0, **more: Any) -> Curve:
    return Curve(slope=slope, shift_k=shift, start_slope=start_slope, start_shift_k=start_shift, start_source=FROM_HEAT_PUMP,
                 hours=hours, learned_share=0.5, computed_at=NOW, **more)


def _hold(x: float) -> float:
    return S_TRUE * x + P_TRUE


def _rows(days: float, outside: float = 3.0, surplus: float = 0.0, room: float = SETPOINT, end: datetime = NOW, **changes: Any) -> list[dict[str, Any]]:
    """5 minute rows of a house heated with surplus K more flow excess than holds it: the room drifts by
    surplus / INERTIA per hour; outside constant."""
    count = int(days * 288)
    rows = []
    for i in range(count):
        start = end - (count - i) * FIVE
        row = {
            "start": start.isoformat(), "tv_c": room + _hold(room - outside) + surplus, "outside_c": outside, "activity": "heating",
            "rooms": {ROOM: room}, "flags": {"blocked": False, "ventilation": []},
        }
        rows.append(row | changes)
        room += surplus / INERTIA / 12
    return rows


# Start values


def test_start_values_stored_else_the_heat_pump_else_the_surface_type() -> None:
    assert start_values(0.3, -0.5, "user", "underfloor", 0.5) == Start(slope=0.3, shift_k=-0.5, source=FROM_USER)
    assert start_values(None, None, None, "underfloor", 0.5) == START
    # Not usable (missing, 0 = off, out of range): the heating surface type's
    assert start_values(None, None, None, "underfloor", None) == Start(slope=0.6, shift_k=0.0, source=FROM_SURFACE)
    assert start_values(None, None, None, "radiator", 0.0).slope == 1.4
    assert [curve_slope(s) for s in ("underfloor", "mixed", "radiator", "unknown")] == [0.6, 1.0, 1.4, 0.6]
    assert [curve_inertia_h(s) for s in ("underfloor", "mixed", "radiator", None)] == [100.0, 60.0, 30.0, 100.0]
    assert set(HEATING_SURFACES) == {"underfloor", "mixed", "radiator"}


def test_curve_formula() -> None:
    curve = start_curve(START, NOW)

    # 23 + 0.5 · (23 − 2): a setpoint 1 K higher raises the flow by 1.5 K
    assert curve.flow_c(23.0, 2.0) == pytest.approx(33.5)
    assert curve.flow_c(24.0, 2.0) - curve.flow_c(23.0, 2.0) == pytest.approx(1.5)
    assert curve.inertia_h == 100.0


def test_pauses_raise_the_flow_while_the_heating_circuit_is_served() -> None:
    """Served 80 % of the time, the flow has to be higher by a quarter of its excess to hold the room."""
    curve = _curve(0.5, 0.0, share=0.8)

    assert curve.flow_c(23.0, 2.0) == pytest.approx(23.0 + 10.5 / 0.8)


# Rows


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        pytest.param({}, (21.0, 3.0, 9.0), id="heating: flow over the room"),
        pytest.param({"activity": "hot_water"}, (21.0, 3.0, 0.0), id="hot water: heating circuit not served"),
        pytest.param({"activity": "idle", "tv_c": None}, (21.0, 3.0, 0.0), id="idle without a flow temperature"),
        pytest.param({"rooms": {ROOM: 21.0, OTHER: 25.0}, "flags": {"ventilation": [OTHER]}}, (21.0, 3.0, 9.0), id="room changing fast left out"),
        pytest.param({"rooms": {ROOM: 21.0, OTHER: 23.0}}, (22.0, 3.0, 8.0), id="two rooms"),
    ],
)
def test_row_values(changes: dict[str, Any], expected: tuple[float, float, float]) -> None:
    row = {"tv_c": 30.0, "outside_c": 3.0, "activity": "heating", "rooms": {ROOM: 21.0}, "flags": {}} | changes

    assert row_values(row, {ROOM: 1.0, OTHER: 1.0}) == pytest.approx(expected)


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"outside_c": None}, id="no outside"),
        pytest.param({"rooms": {}}, id="no room"),
        pytest.param({"tv_c": None}, id="heating without a flow temperature"),
        pytest.param({"flags": {"ventilation": [ROOM]}}, id="the only room changes fast"),
        pytest.param({"activity": "unknown"}, id="what the heat pump did not known"),
        pytest.param({"activity": None}, id="no activity"),
    ],
)
def test_rows_that_cannot_be_used(changes: dict[str, Any]) -> None:
    row = {"tv_c": 30.0, "outside_c": 3.0, "activity": "heating", "rooms": {ROOM: 21.0}, "flags": {}} | changes

    assert row_values(row, WEIGHTS) is None


# Learning


def test_a_room_at_rest_teaches_the_flow_that_held_it() -> None:
    knowledge, curve = learn(_rows(4), WEIGHTS, START, NOW, NOW - timedelta(days=4))

    x = SETPOINT - 3.0
    # Four days: 96 hours, the first five too few for a window
    assert sum(len(kept) for kept in knowledge.ranges.values()) == 91
    assert list(knowledge.ranges) == [range_of(x)]
    assert curve.hold_k(x) == pytest.approx(_hold(x), abs=0.3)
    assert curve.flow_c(SETPOINT, 3.0) == pytest.approx(SETPOINT + _hold(x), abs=0.3)
    assert 0.7 < curve.learned_share < 0.8


@pytest.mark.parametrize("surplus", [pytest.param(3.0, id="too warm"), pytest.param(-3.0, id="too cold")])
def test_a_drifting_room_teaches_the_flow_that_would_have_held_it(surplus: float) -> None:
    """Two days held, two days with 3 K too much or too little flow: the room drifts, the hold curve stays
    where it was and the inertia shows."""
    start = NOW - timedelta(days=4)
    held = _rows(2, end=NOW - timedelta(days=2))
    off = _rows(2, surplus=surplus)
    _, curve = learn([*held, *off], WEIGHTS, START, NOW, start)

    x = SETPOINT - 3.0
    assert curve.hold_k(x) == pytest.approx(_hold(x), abs=0.6)
    assert 30.0 < curve.inertia_h < 120.0


def test_few_hours_stay_close_to_the_start() -> None:
    """Before six hours there is no observation; a few pull a little, the start values keep their share."""
    since = NOW - timedelta(days=1)
    nothing = learn([], WEIGHTS, START, NOW, since)[1]
    short = learn(_rows(5 / 24), WEIGHTS, START, NOW, since)[1]
    few = learn(_rows(8 / 24), WEIGHTS, START, NOW, since)[1]

    x = SETPOINT - 3.0
    assert (nothing.slope, nothing.shift_k, nothing.learned_share, nothing.inertia_h) == (0.5, 0.0, 0.0, 100.0)
    assert (short.hours, short.residuals) == (0.0, {})
    assert 0 < few.learned_share < 0.1
    assert abs(few.hold_k(x) - START.slope * x) < 0.3 * abs(_hold(x) - START.slope * x)


def test_learning_pulls_to_a_shifted_start() -> None:
    """The prior lies on the start curve with its shift: without data the start values exactly."""
    start = Start(slope=0.3, shift_k=-1.0, source=FROM_USER)
    curve = learn([], WEIGHTS, start, NOW, NOW - HOUR)[1]

    assert (curve.slope, curve.shift_k) == (pytest.approx(0.3), pytest.approx(-1.0))


def test_rows_before_learning_began_do_not_count() -> None:
    knowledge, curve = learn(_rows(4), WEIGHTS, START, NOW, NOW - timedelta(hours=3))

    assert (knowledge.ranges, curve.hours) == ({}, 0.0)


def test_a_gap_starts_the_windows_anew() -> None:
    """Eight hours, a gap of two (mode off, nothing read), eight hours: three observations on each side."""
    rows = [*_rows(8 / 24, end=NOW - timedelta(hours=10)), *_rows(8 / 24)]
    knowledge = learn(rows, WEIGHTS, START, NOW, NOW - timedelta(hours=18))[0]

    assert [at for kept in knowledge.ranges.values() for at, *_ in kept] == [
        NOW - timedelta(hours=h) for h in (12, 11, 10, 2, 1, 0)
    ]


def test_hours_taken_in_piece_by_piece_give_the_same() -> None:
    rows = _rows(3, surplus=1.0)
    since = NOW - timedelta(days=3)
    whole = Knowledge(key="k", since=since)
    whole.take(rows, WEIGHTS, NOW)
    pieces = Knowledge(key="k", since=since)
    for upto in (NOW - timedelta(hours=50), NOW - timedelta(hours=49, minutes=30), NOW - timedelta(hours=7), NOW):
        pieces.take([r for r in rows if r["start"] >= pieces.read_from.isoformat()], WEIGHTS, upto)

    assert pieces.ranges == whole.ranges
    assert (pieces.until, pieces.tail, pieces.served) == (whole.until, whole.tail, whole.served)


def test_due_once_an_hour_ended_and_its_last_row_is_stored() -> None:
    knowledge = Knowledge(key="k", since=NOW - timedelta(minutes=30))

    assert [knowledge.due(NOW + timedelta(minutes=m)) for m in (0, 4, 5, 30)] == [False, False, True, True]
    knowledge.take([], WEIGHTS, NOW + timedelta(minutes=5))
    assert (knowledge.until, knowledge.due(NOW + timedelta(minutes=30)), knowledge.due(NOW + timedelta(minutes=65))) == (NOW, False, True)


def test_frost_does_not_displace_what_mild_days_taught() -> None:
    """Mild days where the house needs 2 K more than the line of the frost says, then four weeks of frost:
    the mild range still knows its 2 K."""
    since = NOW - timedelta(days=32)
    mild = _rows(4, outside=12.0, end=NOW - timedelta(days=28))
    for row in mild:
        row["tv_c"] += 2.0
    frost = _rows(28, outside=-6.0)
    before = learn(mild, WEIGHTS, START, NOW - timedelta(days=28), since)[1]
    after = learn([*mild, *frost], WEIGHTS, START, NOW, since)[1]

    x_mild, x_frost = SETPOINT - 12.0, SETPOINT + 6.0
    assert before.hold_k(x_mild) == pytest.approx(_hold(x_mild) + 2.0, abs=0.5)
    assert after.hold_k(x_mild) == pytest.approx(_hold(x_mild) + 2.0, abs=0.7)
    assert after.hold_k(x_frost) == pytest.approx(_hold(x_frost), abs=0.3)
    # The hours of the change lie between the two ranges
    assert {range_of(x_mild), range_of(x_frost)} <= set(after.residuals)
    assert after.weights[range_of(x_mild)] > 30


def test_between_the_ranges_in_a_straight_line_outside_them_the_nearest() -> None:
    curve = _curve(0.0, 0.0, residuals={2: 1.0, 4: 3.0})

    assert [curve.hold_k(x) for x in (0.0, range_center(2), range_center(3), range_center(4), 40.0)] == pytest.approx([1.0, 1.0, 2.0, 3.0, 3.0])


# Points of the user


def test_a_point_of_the_user_replaces_what_its_range_knew() -> None:
    """The curve goes through the point at once; the other range keeps what it learned."""
    since = NOW - timedelta(days=8)
    rows = [*_rows(4, outside=12.0, end=NOW - timedelta(days=4)), *_rows(4, outside=-6.0)]
    knowledge = Knowledge(key="k", since=since)
    knowledge.take(rows, WEIGHTS, NOW)
    x = range_center(range_of(SETPOINT - 12.0))
    point = UserPoint(at=NOW, x_k=x, excess_k=8.0)

    without = fit(knowledge, [], START, NOW)
    with_point = fit(knowledge, [point], START, NOW)

    assert without.hold_k(x) == pytest.approx(_hold(x), abs=0.4)
    assert with_point.hold_k(x) == pytest.approx(8.0)
    assert with_point.user_ranges == (range_of(x),)
    assert with_point.hold_k(SETPOINT + 6.0) == pytest.approx(_hold(SETPOINT + 6.0), abs=0.6)


@pytest.mark.parametrize(
    ("share", "flow"),
    [
        pytest.param(0.5, 35.0, id="keeps the flow"),
        # Set before the share was kept: the mean over time stays, as it always did
        pytest.param(None, 28.0, id="older point"),
    ],
)
def test_a_point_of_the_user_keeps_its_flow_when_the_heat_pump_heats_longer(share: float | None, flow: float) -> None:
    # Set at 35 °C while the heat pump heated half of the time: a mean excess of 7 K over the room of 21 °C
    x = range_center(5)
    knowledge = Knowledge(key="k", since=NOW, served=[(NOW - timedelta(hours=h), 12, 12) for h in range(1, 25)])

    curve = fit(knowledge, [UserPoint(at=NOW, x_k=x, excess_k=7.0, share=share)], START, NOW)

    assert (curve.share, curve.flow_c(21.0, 21.0 - x)) == (1.0, pytest.approx(flow, abs=0.01))


def test_newer_observations_displace_a_point_of_the_user() -> None:
    """A point 4 K too high, then days of measurements in its range: it counts less and less."""
    x = SETPOINT - 3.0
    point = UserPoint(at=NOW - timedelta(days=6), x_k=x, excess_k=_hold(x) + 4.0)
    since = NOW - timedelta(days=7)

    def after(days: float) -> float:
        end = point.at + timedelta(days=days)
        knowledge = Knowledge(key="k", since=since)
        knowledge.take(_rows(days, end=end), WEIGHTS, end)
        return fit(knowledge, [point], START, end).hold_k(x) - _hold(x)

    left = [after(days) for days in (0.5, 2.0, 6.0)]
    assert left == sorted(left, reverse=True)
    assert left[0] > 2.5 and left[-1] < 0.6


def test_a_point_of_the_user_without_any_observation() -> None:
    curve = fit(None, [UserPoint(at=NOW, x_k=range_center(5), excess_k=12.0)], START, NOW)

    assert curve.hold_k(range_center(5)) == pytest.approx(12.0)
    assert (curve.share, curve.since) == (1.0, None)


# Limits, share, cache


def test_limits_of_the_fit() -> None:
    rows = [*_rows(4, outside=12.0, end=NOW - timedelta(days=4)), *_rows(4, outside=-6.0)]
    for row in rows:
        row["tv_c"] += 60.0 if row["outside_c"] < 0 else -20.0
    curve = learn(rows, WEIGHTS, START, NOW, NOW - timedelta(days=8), slope_range=(0.0, 2.55))[1]

    assert curve.slope == 2.55 and -10.0 <= curve.shift_k <= 10.0
    assert 10.0 <= curve.inertia_h <= 500.0


@pytest.mark.parametrize(
    ("changes", "share"),
    [
        pytest.param({}, 1.0, id="always served"),
        pytest.param({"activity": "hot_water"}, 0.75, id="a quarter of the rows hot water"),
        pytest.param({"activity": "idle", "flags": {"blocked": True}}, 1.0, id="blocked rows do not count"),
        pytest.param({"activity": "defrost"}, 0.75, id="a quarter of the rows defrost"),
        pytest.param({"activity": "unknown"}, 1.0, id="rows without values of the heat pump do not count"),
    ],
)
def test_share_of_the_time_the_heating_circuit_is_served(changes: dict[str, Any], share: float) -> None:
    rows = _rows(1)
    for i, row in enumerate(rows):
        row |= changes if i % 4 == 0 else {}
    knowledge = learn(rows, WEIGHTS, START, NOW, NOW - timedelta(days=1))[0]

    assert knowledge.share == pytest.approx(share)


def test_share_not_below_its_minimum_and_one_without_rows() -> None:
    mostly_off = learn(_rows(1, activity="idle"), WEIGHTS, START, NOW, NOW - timedelta(days=1))[0]

    assert (mostly_off.share, Knowledge(key="k", since=NOW).share) == (0.5, 1.0)


def test_cache_round_trip() -> None:
    since = NOW - timedelta(days=3)
    knowledge = Knowledge(key="k", since=since)
    knowledge.take(_rows(3), WEIGHTS, NOW)
    curve = fit(knowledge, [UserPoint(at=NOW, x_k=30.0, excess_k=11.0)], START, NOW, key="k")

    assert Curve.from_dict(curve.as_dict()) == curve
    assert Curve.from_dict(start_curve(START, NOW).as_dict()) == start_curve(START, NOW)
    assert Curve.from_dict({"format": 4, "slope": 0.5}) is None


# In the control


def _minute(at: datetime, outside: float | None = 2.0, slope: float | None = 0.5) -> Minute:
    reading = Reading(program="heating", activity="heating", strategy="fixed", setpoint_kind="direct", setpoint_role="max_flow_setpoint", values={"flow_setpoint": 30.0, "heating_curve_slope": slope})
    return Minute(at=at, reading=reading, evaluation=Evaluation(valid=True, frozen=()), heat_w=None, heat_source=None, outside_c=outside, rooms={})


class House:
    def __init__(self, tmp_path: Path) -> None:
        self.device = DeviceConfig(id="hp", ha_device_id="dev", profile=PROFILE, profile_version=3, name="HPSU CAN")
        self.config = SunflowConfig(devices=[self.device], house=HouseSettings(rooms=[Room(entity_id=ROOM)]))
        self.config.house.climate.setpoint_c = 23.0
        self.shadow = FlowShadow(HeatPumpStateStore(tmp_path))
        self.room = "23.0"

    async def tick(self, at: datetime, minute: Minute | None = None) -> dict[str, Any]:
        states = {ROOM: {"state": self.room, "last_updated": at.isoformat()}}
        await self.shadow.tick(self.config, states, {"hp": (self.device, minute or _minute(at))}, at)
        return self.shadow.flow_status("hp")


async def test_flow_target_from_the_curve_and_a_setpoint_change_acts_at_once(tmp_path: Path) -> None:
    house = House(tmp_path)
    flow = await house.tick(NOW)

    assert (flow["outside_c"], flow["curve_c"], flow["target_c"]) == (2.0, 33.5, 33.5)
    assert flow["curve"] == {"slope": 0.5, "shift_k": 0.0, "start_slope": 0.5, "start_shift_k": 0.0, "start_source": FROM_HEAT_PUMP,
                             "hours": 0, "learned_pct": 0, "computed_at": NOW.isoformat(), "inertia_h": 100, "share": 1.0,
                             "ranges": 0, "since": None}
    assert flow["heat_pump_slope"] == 0.5
    house.config.house.climate.setpoint_c = 24.0
    house.room = "24.0"
    house.shadow._room_values.clear()
    flow = await house.tick(NOW + MIN)
    assert flow["curve_c"] == pytest.approx(35.0)


async def test_outside_averaged_and_without_it_no_target(tmp_path: Path) -> None:
    house = House(tmp_path)
    await house.tick(NOW, _minute(NOW, outside=2.0))
    flow = await house.tick(NOW + MIN, _minute(NOW + MIN, outside=4.0))
    assert (flow["outside_c"], flow["outside_measured_c"]) == (pytest.approx(3.0), pytest.approx(3.0))

    gone = House(tmp_path / "x")
    flow = await gone.tick(NOW, _minute(NOW, outside=None))
    assert (flow["target_c"], flow["reason"]) == (None, "no_outside")


async def test_surface_type_slope_without_the_heat_pumps(tmp_path: Path) -> None:
    house = House(tmp_path)
    flow = await house.tick(NOW, _minute(NOW, slope=None))

    assert (flow["curve"]["start_slope"], flow["curve"]["start_source"]) == (0.6, FROM_SURFACE)


@pytest.mark.parametrize(
    ("integral", "shift", "left", "target"),
    [
        pytest.param(1.0, 0.6, 0.4, 0.0, id="learned part of what the integral part had found"),
        pytest.param(1.0, 2.0, 0.0, 1.0, id="learned more: the rest acts at once"),
        pytest.param(1.0, -0.5, 1.0, -0.5, id="learned the other way: acts at once"),
        pytest.param(-1.0, -0.6, -0.4, 0.0, id="downwards"),
    ],
)
async def test_what_the_curve_learned_moves_out_of_the_integral_part(
    tmp_path: Path, integral: float, shift: float, left: float, target: float,
) -> None:
    house = House(tmp_path)
    house.shadow._store.devices["hp"] = {"correction": integral, "learn_since": None}
    before = await house.tick(NOW)
    house.shadow.set_curve("hp", _curve(0.5, 0.0), learned=True)
    house.shadow.set_curve("hp", _curve(0.5, shift), learned=True)
    after = await house.tick(NOW + MIN)

    assert after["integral_k"] == pytest.approx(left)
    assert after["target_c"] - before["target_c"] == pytest.approx(target)


async def test_a_curve_changed_by_the_user_acts_at_once(tmp_path: Path) -> None:
    house = House(tmp_path)
    house.shadow._store.devices["hp"] = {"correction": 1.0, "learn_since": None}
    before = await house.tick(NOW)
    house.shadow.set_curve("hp", _curve(0.5, 0.0))
    house.shadow.set_curve("hp", _curve(0.5, 0.6))
    after = await house.tick(NOW + MIN)

    assert (after["integral_k"], after["target_c"] - before["target_c"]) == (1.0, pytest.approx(0.6))


async def test_learned_curve_with_other_start_values_is_not_used(tmp_path: Path) -> None:
    """Other start values: the start curve until fitted anew."""
    house = House(tmp_path)
    house.shadow.set_curve("hp", _curve(0.9, 0.0, start_slope=0.4))
    flow = await house.tick(NOW)
    assert flow["curve"]["slope"] == 0.5

    house.shadow.set_curve("hp", _curve(0.9, 0.0))
    assert (await house.tick(NOW + MIN))["curve"]["slope"] == 0.9
    house.shadow.set_curve("hp", _curve(0.9, 0.0, start_shift=1.0))
    assert (await house.tick(NOW + 2 * MIN))["curve"]["slope"] == 0.5


async def test_stored_start_values_apply_at_once(tmp_path: Path) -> None:
    """The user's start values win over the heat pump's slope and act at once: the flow target follows."""
    house = House(tmp_path)
    before = await house.tick(NOW)
    house.device.curve_slope_start, house.device.curve_shift_start, house.device.curve_start_source = 0.3, -1.0, "user"
    after = await house.tick(NOW + MIN)

    # 23 + 0.3 · 21 − 1 = 28.3
    assert (before["curve_c"], after["curve_c"]) == (33.5, pytest.approx(28.3))
    assert after["correction_k"] == pytest.approx(before["correction_k"])
    assert (after["curve"]["start_slope"], after["curve"]["start_shift_k"], after["curve"]["start_source"]) == (0.3, -1.0, FROM_USER)


async def test_learning_begun_anew_drops_the_curve_and_the_integral_part(tmp_path: Path) -> None:
    house = House(tmp_path)
    house.device.curve_learn_since = NOW - timedelta(days=2)
    house.shadow._store.devices["hp"] = {"correction": 1.5, "learn_since": house.device.curve_learn_since.isoformat()}
    house.shadow.set_curve("hp", _curve(0.9, 1.0))
    house.shadow.knowledge["hp"] = Knowledge(key="k", since=house.device.curve_learn_since)
    kept = await house.tick(NOW)
    house.device.curve_learn_since = NOW
    anew = await house.tick(NOW + MIN)

    assert (kept["curve"]["slope"], kept["integral_k"]) == (0.9, 1.5)
    assert (anew["curve"]["slope"], anew["integral_k"], anew["curve_c"]) == (0.5, 0.0, 33.5)
    assert "hp" not in house.shadow.knowledge


async def test_a_state_of_before_starts_without_its_correction_and_curve(tmp_path: Path) -> None:
    """A state that names no beginning of learning yet: its correction and the curve it used belong to no
    learning of the hold curve."""
    house = House(tmp_path)
    house.shadow._store.devices["hp"] = {"correction": 1.1, "curve_used": {"slope": 0.46}, "curve": {"format": 4}}
    flow = await house.tick(NOW)

    assert (flow["integral_k"], flow["target_c"]) == (0.0, 33.5)
    assert house.shadow._store.devices["hp"]["learn_since"] is None
    assert not {"curve_used", "curve"} & set(house.shadow._store.devices["hp"])


async def test_recorder_learns_the_curve(tmp_path: Path, library: Any) -> None:
    from test_heat_pump_samples import Pump  # noqa: PLC0415

    pump = Pump(tmp_path, library)
    pump.recorder.flow = FlowShadow(HeatPumpStateStore(tmp_path))
    pump.config.house.climate.setpoint_c = SETPOINT
    pump.config.devices[0].curve_learn_since = NOW - timedelta(days=7)
    pump.states["heating_curve"] = ("0.5", None)
    room = pump.config.house.rooms[0].entity_id
    try:
        rows = _rows(7)
        for row in rows:
            row |= {"device_id": "hp", "start": datetime.fromisoformat(row["start"]), "rooms": {room: SETPOINT}}
        pump.store.store_heat_pump_samples(rows)
        # The last row of the hour before NOW is stored by now
        await pump.tick(NOW + FIVE)
        await pump.recorder._curve_task
        first = pump.recorder.flow.curves["hp"]
        observed = sum(len(kept) for kept in pump.recorder.flow.knowledge["hp"].ranges.values())
        # Within the hour nothing is computed anew; another heating surface type fits at once
        await pump.recorder.learn_curves(pump.config, NOW + timedelta(minutes=30))
        assert pump.recorder.flow.curves["hp"] is first
        pump.config.house.heating_surface = "radiator"
        await pump.recorder.learn_curves(pump.config, NOW + timedelta(minutes=31))
        # Other rooms: the observations are read again from the table
        pump.config.house.rooms[0].weight = 2.0
        known = pump.recorder.flow.knowledge["hp"]
        await pump.recorder.learn_curves(pump.config, NOW + timedelta(minutes=32))
    finally:
        pump.store.close()

    x = SETPOINT - 3.0
    assert observed == 7 * 24 - 5
    assert first.hold_k(x) == pytest.approx(_hold(x), abs=0.3)
    assert first.since == NOW - timedelta(days=7)
    # The heat pump's slope is the start value, whatever the type
    assert first.start_slope == pump.recorder.flow.curves["hp"].start_slope == 0.5
    assert pump.recorder.flow.curves["hp"] is not first
    assert pump.recorder.flow.knowledge["hp"] is not known


async def test_recorder_learns_nothing_before_learning_began(tmp_path: Path, library: Any) -> None:
    from test_heat_pump_samples import Pump  # noqa: PLC0415

    pump = Pump(tmp_path, library)
    pump.recorder.flow = FlowShadow(HeatPumpStateStore(tmp_path))
    try:
        await pump.tick(NOW)
        await pump.recorder._curve_task
    finally:
        pump.store.close()

    assert (pump.recorder.flow.curves, pump.recorder.flow.knowledge) == ({}, {})


# Start values: read once from the heat pump, set, taken over (API)


async def test_start_values_api_and_read_once_from_the_heat_pump(tmp_path: Path, library: Any) -> None:
    from test_heat_pump_guard import _limits_api  # noqa: PLC0415
    from test_heat_pump_samples import Pump  # noqa: PLC0415

    from sunflow.config.store import ConfigStore  # noqa: PLC0415
    from sunflow.shadow.runner import ShadowRunner  # noqa: PLC0415

    pump = Pump(tmp_path, library)
    pump.recorder.flow = FlowShadow(HeatPumpStateStore(tmp_path))
    pump.states["heating_curve"] = ("0.5", None)
    try:
        await pump.minutes(NOW, 1)
        client, store = _limits_api(tmp_path, library, pump.recorder)
        config = store.load()
        config.devices = pump.config.devices
        store.save(config)
        runner = SimpleNamespace(_store=store, flow_shadow=pump.recorder.flow)

        nothing = client.post("/api/v1/heat_pump/hp/curve_start/learned")
        before = client.get("/api/v1/heat_pump/status").json()["devices"][0]["curve_start"]
        ShadowRunner.keep_curve_starts(runner)
        read = store.load().devices[0]
        set_ = client.put("/api/v1/heat_pump/hp/curve_start", json={"slope": 0.3, "shift_k": -1.0}).json()
        # The heat pump reports another slope: the stored value stays, and learning began only once
        pump.recorder.flow._slopes["hp"] = 0.8
        ShadowRunner.keep_curve_starts(runner)
        kept = store.load().devices[0]
        again = client.post("/api/v1/heat_pump/hp/curve_start/heat_pump").json()
        pump.recorder.flow.set_curve("hp", _curve(0.42, -0.3, start_slope=0.8, start_shift=0.0))
        learned = client.post("/api/v1/heat_pump/hp/curve_start/learned").json()
        refused = [client.put("/api/v1/heat_pump/hp/curve_start", json=body).status_code
                   for body in ({"slope": 2.6, "shift_k": 0}, {"slope": -0.1, "shift_k": 0}, {"slope": 0.5, "shift_k": 11}, {"slope": 0.5})]
        missing = client.put("/api/v1/heat_pump/nope/curve_start", json={"slope": 0.5, "shift_k": 0}).status_code
        pump.recorder.flow._slopes["hp"] = None
        no_value = client.post("/api/v1/heat_pump/hp/curve_start/heat_pump")
    finally:
        pump.store.close()

    assert (nothing.status_code, nothing.json()["detail"]["reason"]) == (409, "nothing_learned")
    assert before == {"slope": None, "shift_k": None, "source": None, "slope_min": 0.0, "slope_max": 2.55, "slope_step": 0.01, "shift_max_k": 10.0}
    assert (read.curve_slope_start, read.curve_shift_start, read.curve_start_source) == (0.5, 0.0, "heat_pump")
    assert read.curve_learn_since is not None and kept.curve_learn_since == read.curve_learn_since
    assert set_ == {"slope": 0.3, "shift_k": -1.0, "source": "user"}
    assert (kept.curve_slope_start, kept.curve_start_source) == (0.3, "user")
    assert again == {"slope": 0.8, "shift_k": 0.0, "source": "heat_pump"}
    assert learned == {"slope": 0.42, "shift_k": -0.3, "source": "learned"}
    assert refused == [422, 422, 422, 422] and missing == 404
    assert (no_value.status_code, no_value.json()["detail"]["reason"]) == (409, "no_value")
    stored = ConfigStore(tmp_path / "config", lambda: library.profiles).load().devices[0]
    assert (stored.curve_slope_start, stored.curve_shift_start, stored.curve_start_source) == (0.42, -0.3, "learned")


def test_slope_range_from_the_heat_pumps_entity() -> None:
    """The slope's range and step are those of the heat pump's slope entity (HPSU 0-2.55)."""
    from sunflow.heat_pump.entities import EntityInfo  # noqa: PLC0415
    from sunflow.heat_pump.limits import ControlSettings  # noqa: PLC0415

    profile = {"roles": {"heating_curve_slope": {"key": "heating_curve"}}}
    slope = EntityInfo(entity_id="number.daikin_can_heating_curve", domain="number", available=True, minimum=0, maximum=2.55, step=0.01)
    with_entity = ControlSettings.from_profile(profile, {"heating_curve_slope": slope})
    without = ControlSettings.from_profile(profile, None)

    assert (with_entity.slope_min, with_entity.slope_max, with_entity.slope_step) == (0.0, 2.55, 0.01)
    assert without.slope_range == (0.0, 3.0)


async def test_new_start_values_show_at_once(tmp_path: Path) -> None:
    """refresh_curve: curve and flow target follow new start values without waiting for the next tick."""
    house = House(tmp_path)
    before = await house.tick(NOW)
    house.device.curve_slope_start, house.device.curve_shift_start, house.device.curve_start_source = 0.3, 0.0, "user"
    house.shadow.refresh_curve("hp", house.config, NOW)
    after = house.shadow.flow_status("hp")

    # 23 + 0.3 · 21 = 29.3
    assert (before["curve_c"], after["curve_c"]) == (33.5, pytest.approx(29.3))
    assert after["target_c"] == pytest.approx(29.3 + after["correction_k"])
    assert after["curve"]["start_slope"] == 0.3


# The chart and the points of the user (API)


async def test_curve_chart_points_and_restart_api(tmp_path: Path, library: Any) -> None:
    from test_heat_pump_guard import _limits_api  # noqa: PLC0415
    from test_heat_pump_samples import Pump  # noqa: PLC0415

    pump = Pump(tmp_path, library)
    pump.recorder.flow = FlowShadow(HeatPumpStateStore(tmp_path))
    pump.states["heating_curve"] = ("0.5", None)
    try:
        await pump.minutes(NOW, 1)
        client, store = _limits_api(tmp_path, library, pump.recorder)
        config = store.load()
        config.devices = pump.config.devices
        config.devices[0].curve_learn_since = NOW - timedelta(days=1)
        store.save(config)

        chart = client.get("/api/v1/heat_pump/hp/curve").json()
        # Room setpoint 21 °C: the range around 1.5 °C outside (18 to 21 K below the room)
        moved = client.put("/api/v1/heat_pump/hp/curve/point", json={"outside_c": 1.5, "flow_c": 27.0}).json()
        again = client.put("/api/v1/heat_pump/hp/curve/point", json={"outside_c": 2.5, "flow_c": 28.0}).json()
        stored = store.load().devices[0].curve_points
        status = pump.recorder.status()["hp"]["flow"]
        refused = [client.put("/api/v1/heat_pump/hp/curve/point", json=body).status_code
                   for body in ({"outside_c": 22.0, "flow_c": 27.0}, {"outside_c": 1.5, "flow_c": 10.0}, {"outside_c": 1.5})]
        cleared = client.delete("/api/v1/heat_pump/hp/curve/points").json()
        client.put("/api/v1/heat_pump/hp/curve/point", json={"outside_c": 1.5, "flow_c": 27.0})
        restarted = client.post("/api/v1/heat_pump/hp/curve/restart").json()
        # The page reads the chart right after it
        begun = client.get("/api/v1/heat_pump/hp/curve").json()
        after = store.load().devices[0]
        missing = client.get("/api/v1/heat_pump/nope/curve").status_code
    finally:
        pump.store.close()

    handle = next(h for h in chart["handles"] if h["outside_c"] == 1.5)
    assert (chart["setpoint_c"], chart["share"], chart["inertia_h"], chart["hours"], chart["points"], chart["observations"]) == (21.0, 1.0, 100, 0, [], [])
    # The start curve: 21 + 0.5 · 19.5
    assert (handle, chart["start"][0]) == ({"outside_c": 1.5, "flow_c": 30.75, "hours": 0.0, "user": False}, {"outside_c": -20, "flow_c": 41.5})
    assert chart["limits"] == {"min_c": 25.0, "max_c": 40.0}
    # How long the first observation takes, for the sentence while nothing is observed
    assert chart["window_min_h"] == CURVE_WINDOW_MIN_H
    assert chart["now"] == {"outside_c": 5.0, "flow_c": 29.0, "target_c": 29.0}
    assert next(h for h in moved["handles"] if h["outside_c"] == 1.5) == {"outside_c": 1.5, "flow_c": 27.0, "hours": 24.0, "user": True}
    # A second point in the same range replaces the first
    assert [(p.x_k, p.excess_k, p.share) for p in stored] == [(18.5, 7.0, 1.0)]
    assert [(p["outside_c"], p["flow_c"]) for p in again["points"]] == [(2.5, 28.0)]
    # The flow target follows at once
    assert status["curve_c"] < 29.0
    assert refused == [422, 422, 422] and missing == 404
    assert (cleared["points"], next(h for h in cleared["handles"] if h["outside_c"] == 1.5)["user"]) == ([], False)
    assert (after.curve_points, after.curve_learn_since.isoformat()) == ([], restarted["since"])
    assert (begun["since"], begun["points"], begun["handles"]) == (restarted["since"], [], chart["handles"])
    assert after.curve_learn_since > NOW


def test_points_in_the_configuration_that_cannot_be_read_are_left_out() -> None:
    device = DeviceConfig(
        id="hp", ha_device_id="dev", profile=PROFILE, profile_version=3, name="HPSU",
        curve_points=[{"at": NOW.isoformat(), "x_k": 18.0, "excess_k": 7.0}, {"at": "soon", "x_k": 3.0, "excess_k": 2.0}, {"x_k": -1}, "x"],
        curve_learn_since="yesterday",
    )

    assert device.curve_points == [CurvePoint(at=NOW, x_k=18.0, excess_k=7.0)]
    assert device.curve_learn_since is None
    assert DeviceConfig.model_validate(device.model_dump(mode="json")).curve_points == device.curve_points
    assert CURVE_RANGE_K == 3.0 and CURVE_PRIOR_HOURS == 24
