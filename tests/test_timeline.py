"""Tests for looking up points on a time line by bisection."""

from datetime import UTC, datetime, timedelta

import pytest
from sunflow.planning.plan import Timeline, value_at
from sunflow.planning.sources import PricePoint

START = datetime(2026, 12, 5, tzinfo=UTC)
SLOT = timedelta(minutes=15)


def _point(begin: int, end: int, price: float) -> PricePoint:
    return PricePoint(start=START + begin * SLOT, end=START + end * SLOT, price=price)


@pytest.mark.parametrize(
    "points",
    [
        pytest.param([_point(t, t + 1, t / 10) for t in range(96)], id="in-order"),
        pytest.param([_point(0, 4, 0.1), _point(8, 12, 0.2), _point(12, 13, 0.3)], id="with-a-gap"),
        # Estimated prices behind published ones covering the same hours: the first one counts
        pytest.param([_point(0, 8, 0.1), _point(4, 12, 0.2)], id="overlapping"),
        pytest.param([_point(8, 12, 0.2), _point(0, 4, 0.1)], id="out-of-order"),
        pytest.param([_point(0, 4, 0.1), _point(4, 4, 0.9), _point(4, 8, 0.2)], id="empty-point"),
        pytest.param([], id="none"),
    ],
)
def test_same_point_as_the_linear_search(points: list[PricePoint]) -> None:
    """Every moment, between slots too, before and after all points, finds what value_at finds."""
    timeline = Timeline(points)
    moments = [START + t * SLOT / 3 for t in range(-6, 3 * 100)]

    assert [timeline.value(moment, "price") for moment in moments] == [value_at(points, moment, "price") for moment in moments]
