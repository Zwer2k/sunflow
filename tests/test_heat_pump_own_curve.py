"""The heat pump's own heating curve (design/heat_pump.md, 5.1): the flow setpoint a RoCon controller works out,
and the slope and room setpoint that make it work out the set value Sunflow wants."""

import pytest
from sunflow.heat_pump.entities import EntityInfo
from sunflow.heat_pump.own_curve import OwnCurve, Parameters

# The RoCon controller: factor and exponent of its curve, range and step of slope and room setpoint
ROCON = OwnCurve(factor=1.8, exponent=0.8, slope_min=0.0, slope_max=2.55, slope_step=0.01, room_min=5.0, room_max=40.0, room_step=0.5)


@pytest.mark.parametrize(
    ("slope", "room", "outside", "shown"),
    [
        pytest.param(0.48, 23.0, 2.8, 32.6, id="20 K between room setpoint and outside"),
        pytest.param(0.48, 22.0, 10.9, 27.9, id="11 K: above the straight line"),
        pytest.param(0.44, 20.0, 3.9, 27.35, id="slope with two decimals"),
        pytest.param(0.44, 21.0, 4.05, 28.65, id="the same plant, room setpoint 1 K higher"),
        pytest.param(0.40, 19.0, -0.9, 26.9, id="frost"),
        pytest.param(0.30, 22.0, -1.5, 28.9, id="flat curve"),
        pytest.param(0.40, 21.5, 2.5, 29.1, id="another controller generation"),
        pytest.param(0.47, 20.5, 2.0, 29.3, id="18 K"),
    ],
)
def test_flow_setpoints_recorded_at_rocon_controllers(slope: float, room: float, outside: float, shown: float) -> None:
    """Flow setpoints controllers showed for their slope, room setpoint and outside temperature."""
    assert ROCON.flow(Parameters(slope=slope, room_c=room), outside) == pytest.approx(shown, abs=0.2)


def test_outside_warmer_than_the_room_setpoint_gives_the_room_setpoint() -> None:
    assert ROCON.flow(Parameters(slope=0.5, room_c=21.0), 25.0) == 21.0


@pytest.mark.parametrize(
    ("flow", "room", "outside"),
    [
        pytest.param(29.2, 22.5, 3.0, id="underfloor in winter"),
        pytest.param(33.5, 21.0, -8.0, id="frost"),
        pytest.param(26.4, 22.0, 11.0, id="mild"),
        pytest.param(48.0, 21.0, -5.0, id="radiators"),
    ],
)
def test_the_slope_brings_the_flow(flow: float, room: float, outside: float) -> None:
    slope = ROCON.slope(flow, room, outside)

    # Within half a slope step of the flow
    assert ROCON.flow(Parameters(slope=slope, room_c=room), outside) == pytest.approx(flow, abs=0.5 * 0.01 * 1.8 * (room - outside) ** 0.8 + 1e-6)
    assert round(slope * 100) == pytest.approx(slope * 100)


@pytest.mark.parametrize(
    ("flow", "room", "outside", "expected"),
    [
        pytest.param(22.0, 22.5, 3.0, 0.0, id="flow below the room setpoint: lowest slope"),
        pytest.param(30.0, 22.5, 23.0, 0.0, id="outside above the room setpoint"),
        pytest.param(120.0, 20.0, -20.0, 2.55, id="slope at its highest"),
    ],
)
def test_slope_at_the_limits(flow: float, room: float, outside: float, expected: float) -> None:
    assert ROCON.slope(flow, room, outside) == expected


@pytest.mark.parametrize(
    ("setpoint", "expected"),
    [
        pytest.param(22.5, 22.5, id="on the step"),
        pytest.param(22.3, 22.5, id="to the nearest step"),
        pytest.param(22.2, 22.0, id="down to the nearest step"),
        pytest.param(45.0, 40.0, id="in the range"),
    ],
)
def test_room_setpoint_of_the_curve(setpoint: float, expected: float) -> None:
    assert ROCON.room(setpoint) == expected


def test_range_and_step_from_the_entities() -> None:
    slope = EntityInfo(entity_id="number.heizkurve", domain="number", minimum=0.0, maximum=2.55, step=0.01)
    room = EntityInfo(entity_id="number.raumsoll_1", domain="number", minimum=5.0, maximum=40.0, step=0.5)

    curve = OwnCurve.from_profile({"factor": 1.8, "exponent": 0.8}, slope, room)

    assert curve == ROCON
    assert OwnCurve.from_profile({"factor": 1.8, "exponent": 0.8}) == OwnCurve(factor=1.8, exponent=0.8)
