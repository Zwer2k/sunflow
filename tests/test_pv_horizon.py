"""Tests for the horizon proposed from the measurements."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import math

import pytest
from sunflow.planning.pv_horizon import learned_horizon
from sunflow.planning.pv_sun import PlaneSun, fit, samples_from
from sunflow.planning.sun import sun_position

LAT, LON = 51.3, 9.5
START = datetime(2025, 9, 1, tzinfo=UTC)
WINTER = datetime(2025, 11, 20, tzinfo=UTC)
SOUTH = {"azimuth": 180.0, "tilt": 30.0}


def _hill(elevation: float, azimuth: float) -> bool:
    """A hill in the south-east: the sun stays behind it below 15 degrees."""
    return elevation < 15 and 120 <= azimuth < 160


def _tree(elevation: float, azimuth: float) -> bool:
    """A tree next to one plane: its shade reaches higher than the hill."""
    return elevation < 30 and 120 <= azimuth < 160


def _plane(
    key: str, hidden: Callable[[float, float], bool], orientation: dict[str, float] | None = SOUTH, days: int = 400,
    first: datetime = START, left: float = 0.03,
) -> PlaneSun:
    """A plane with a history in which only the share left of the forecast arrives where the sun is hidden."""
    forecast, measured = {}, {}
    for hour in range(days * 24):
        start = first + timedelta(hours=hour)
        elevation, azimuth = sun_position(start + timedelta(minutes=30), LAT, LON)
        if elevation <= 0:
            continue
        clear_sky = 2000 * math.sin(math.radians(elevation))
        forecast[start] = clear_sky
        measured[start] = clear_sky * (left if hidden(elevation, azimuth) else 0.95)
    return PlaneSun(key=key, name=key, source="solcast", correction=fit(samples_from(forecast, measured, LAT, LON)), orientation=orientation)


def _height(horizon: list[tuple[float, float]], direction: float) -> float:
    """The horizon's height in a direction, read between its points as the scene does; free without points."""
    if not horizon:
        return 0.0
    before = max((point for point in horizon if point[0] <= direction), default=horizon[-1])
    after = min((point for point in horizon if point[0] > direction), default=horizon[0])
    span = (after[0] - before[0]) % 360 or 360
    return before[1] + (after[1] - before[1]) * ((direction - before[0]) % 360) / span


def test_a_hill_all_planes_see_becomes_the_horizon() -> None:
    """Where every plane stays dark under a clear sky with the sun in front of it, the horizon stands that high."""
    horizon = learned_horizon([_plane("a", _hill), _plane("b", _hill)])

    assert _height(horizon, 135) == pytest.approx(15)
    assert _height(horizon, 145) == pytest.approx(15)
    # Free where the planes see the sun low, and where none can tell (the north)
    assert (_height(horizon, 205), _height(horizon, 5)) == (0, 0)


def test_shade_on_one_plane_alone_is_no_horizon() -> None:
    """What hides the sun from one plane but not from another stands near that plane: the horizon is what both miss."""
    horizon = learned_horizon([_plane("a", _hill), _plane("b", _tree)])

    assert _height(horizon, 145) == pytest.approx(15)


def test_the_skys_light_behind_a_hill_is_still_dark() -> None:
    """Behind a hill the sky's light keeps bringing about a third of the forecast: the sun counts as hidden all the same."""
    horizon = learned_horizon([_plane("a", _hill, left=0.35)])

    assert _height(horizon, 145) == pytest.approx(15)


def test_a_plane_that_only_knows_shade_has_no_say() -> None:
    """A new plane with a first winter in the shade does not know its own level: it neither raises nor lowers the horizon."""
    always = _plane("new", lambda elevation, azimuth: True, days=70, first=WINTER, left=0.4)

    horizon = learned_horizon([_plane("a", _hill), always])

    assert (_height(horizon, 145), _height(horizon, 205)) == (pytest.approx(15), 0)
    assert learned_horizon([always]) == []


def _scene(shaded: Callable[[float, float], bool]) -> dict[tuple[int, int], tuple[float, float]]:
    """What a property scene gives a plane per sun cell (with leaves, without): nothing where it shades the plane itself."""
    return {
        (row, column): ((0.1, 0.1) if shaded((row + 0.5) * 5, (column + 0.5) * 10) else (1.0, 1.0))
        for row in range(18) for column in range(36)
    }


@pytest.mark.parametrize(
    ("in_scene", "expected"),
    [
        # The hill stands in the scene as a building: nothing is left to propose
        pytest.param(_hill, 0.0, id="all-explained"),
        # The scene's building reaches 10 degrees, the plane stays dark to 15: something stands behind it
        pytest.param(lambda elevation, azimuth: elevation < 10 and 120 <= azimuth < 160, 15.0, id="higher-than-the-scene"),
        # The scene shades another part of the sky
        pytest.param(lambda elevation, azimuth: elevation < 20 and 200 <= azimuth < 240, 15.0, id="scene-shades-elsewhere"),
    ],
)
def test_what_the_scene_shades_itself_is_left_out(in_scene: Callable[[float, float], bool], expected: float) -> None:
    """The proposal holds only the darkness the property scene does not explain."""
    horizon = learned_horizon([_plane("a", _hill)], {"a": _scene(in_scene)})

    assert (_height(horizon, 145), _height(horizon, 225)) == (expected, 0.0)


def test_no_horizon_where_the_sun_is_free() -> None:
    """Planes that deliver at every height of the sun propose nothing."""
    assert learned_horizon([_plane("a", lambda elevation, azimuth: False)]) == []


@pytest.mark.parametrize(
    ("orientation", "days", "first", "expected"),
    [
        pytest.param(None, 400, START, 15.0, id="direction-unknown-tells-darkness"),
        pytest.param(SOUTH, 400, START, 15.0, id="a-year-of-history"),
        pytest.param(SOUTH, 40, WINTER, 0.0, id="too-few-days"),
        pytest.param(SOUTH, 70, WINTER, 0.0, id="never-saw-a-high-sun"),
        pytest.param({"azimuth": 300.0, "tilt": 60.0}, 400, START, 0.0, id="sun-behind-the-plane"),
    ],
)
def test_what_a_plane_can_tell(orientation: dict[str, float] | None, days: int, first: datetime, expected: float) -> None:
    """A plane without a direction tells only darkness; one with little history, or with the sun never high or behind it, tells nothing."""
    horizon = learned_horizon([_plane("a", _hill, orientation, days, first)])

    # Nothing is made up for the directions the plane cannot tell about
    assert (_height(horizon, 145), _height(horizon, 250)) == (expected, 0.0)
