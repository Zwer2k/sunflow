"""Measuring in the floor plan: where the points of a measure land."""

from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node

ROOM = [[0, 0], [4, 0], [4, 3], [0, 3]]
NEAR = 0.2


@pytest.mark.parametrize(
    ("point", "start", "lands"),
    [
        pytest.param([0.1, 0.1], None, [0, 0], id="corner"),
        pytest.param([1.05, 3.1], None, [1, 3.36], id="end of a window before the wall"),
        pytest.param([2.5, 0.15], None, [2.5, 0], id="wall"),
        pytest.param([2, 1.5], None, [2, 1.5], id="free"),
        pytest.param([2.1, 2.5], [2, 1], [2, 2.5], id="straight"),
        pytest.param([2.1, 2.9], [2, 0], [2, 3], id="straight to the wall"),
        pytest.param([3.1, 1.6], [3.9, 1.5], [3.1, 1.5], id="straight beside no wall"),
        pytest.param([3.85, 2], [3.9, 1], [3.9, 2], id="straight along a wall stays straight"),
    ],
)
def test_a_measure_catches_at_corners_walls_and_straight_lines(point: list[float], start: list[float] | None, lands: list[float]) -> None:
    """Corners come first; led straight from the last point it stays straight up to the wall it meets."""
    drawn: dict[str, Any] = {"outline": [[-0.36, -0.36], [4.36, -0.36], [4.36, 3.36], [-0.36, 3.36]], "rooms": [ROOM], "openings": [[[1, 3.36], [2, 3.36]]]}
    found = js("return measure.measurePoint(point, measure.catches(drawn), near, start)", point=point, drawn=drawn, near=NEAR + 0.07, start=start)
    assert found == pytest.approx(lands)
