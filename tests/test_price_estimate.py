"""Tests for estimating prices beyond the published ones."""

from datetime import UTC, datetime, timedelta
from itertools import groupby

import pytest
from sunflow.planning.price_estimate import extend_prices, from_history
from sunflow.planning.sources import PricePoint

START = datetime(2026, 11, 2, tzinfo=UTC)
HOUR = timedelta(hours=1)


def _known(hours: int, price: float = 0.30) -> list[PricePoint]:
    """Hourly prices, cheap at night (00-05)."""
    return [
        PricePoint(start=START + h * HOUR, end=START + (h + 1) * HOUR, price=0.20 if (h % 24) < 6 else price)
        for h in range(hours)
    ]


def test_estimates_from_the_usual_price_of_each_hour() -> None:
    """Two weeks of history: its mean per hour fills the hours after the published ones."""
    history = [(START - timedelta(days=14) + h * HOUR, 0.10 + (h % 24) / 100) for h in range(14 * 24)]

    known = [PricePoint(start=START + h * HOUR, end=START + (h + 1) * HOUR, price=0.10 + (h % 24) / 100) for h in range(36)]

    prices = extend_prices(known, history, START + 48 * HOUR, UTC)

    estimated = [p for p in prices if p.estimated]
    assert estimated[0].start == START + 36 * HOUR
    assert estimated[-1].end == START + 48 * HOUR
    # 12:00 next day: the usual 12 o'clock price
    assert estimated[0].price == pytest.approx(0.22)
    assert all(not p.estimated for p in prices[:36])


@pytest.mark.parametrize("offset", [pytest.param(-0.08, id="cheaper-than-usual"), pytest.param(0.08, id="dearer-than-usual")])
def test_estimates_start_at_the_level_of_the_last_published_prices(offset: float) -> None:
    """A windy (or calm) day off the usual course: no jump after it, and back to the usual prices over the days."""
    history = [(START - timedelta(days=14) + h * HOUR, 0.12) for h in range(14 * 24)]
    known = [PricePoint(start=START + h * HOUR, end=START + (h + 1) * HOUR, price=0.12 + offset) for h in range(24)]

    prices = [p.price for p in extend_prices(known, history, START + 96 * HOUR, UTC) if p.estimated]

    # The usual price holds the published day too (one of 15 days)
    usual = 0.12 + offset / 15
    assert prices[0] == pytest.approx(0.12 + offset)
    assert (prices[96] - usual) / (prices[0] - usual) == pytest.approx(0.368, abs=0.001)
    assert abs(prices[-1] - usual) < 0.005


def test_quarter_hours_weigh_no_more_than_hourly_history() -> None:
    """Hourly history of the recorder with quarter-hour published prices: a day counts once."""
    history = [(START - timedelta(days=9) + h * HOUR, 0.10) for h in range(9 * 24)]
    quarter = timedelta(minutes=15)
    known = [PricePoint(start=START + q * quarter, end=START + (q + 1) * quarter, price=0.20) for q in range(96)]

    prices = extend_prices(known, history, START + timedelta(days=14), UTC)

    # Long after, only the usual price is left: nine days at 10 ct and one at 20 ct
    assert prices[-1].price == pytest.approx(0.11, abs=0.0001)


def test_without_history_the_last_day_repeats() -> None:
    """Too little history: the last 24 published hours are repeated."""
    prices = extend_prices(_known(36), [], START + 60 * HOUR, UTC)

    by_start = {p.start: p.price for p in prices if p.estimated}
    assert by_start[START + 48 * HOUR] == pytest.approx(0.20)
    assert by_start[START + 54 * HOUR] == pytest.approx(0.30)


@pytest.mark.parametrize(
    "known",
    [
        pytest.param([], id="no-prices"),
        # Less than a day published and no history: nothing to repeat
        pytest.param(_known(12), id="half-a-day"),
    ],
)
def test_nothing_estimated_without_a_basis(known: list[PricePoint]) -> None:
    """Without history or a whole known day the plan stays as long as the published prices."""
    assert extend_prices(known, [], START + 48 * HOUR, UTC) == known


def test_plan_slots_say_which_prices_are_estimated() -> None:
    """The flag reaches the slot inputs of the optimizer."""
    from sunflow.planning.load_forecast import LoadForecast
    from sunflow.planning.plan import build_inputs

    prices = extend_prices(_known(24), [], START + 26 * HOUR, UTC)
    inputs = build_inputs(START, prices, [], LoadForecast(points=[], history_hours=0, quality="default"), 0.08)

    assert len(inputs) == 26 * 4
    assert [i.price_estimated for i in inputs[95:97]] == [False, True]


VARYING = [(START - timedelta(days=14) + h * HOUR, 0.10 + (h % 24) / 100) for h in range(14 * 24)]
STEADY = [(START - timedelta(days=14) + h * HOUR, 0.30) for h in range(14 * 24)]


@pytest.mark.parametrize(
    ("current", "history", "expected"),
    [
        # A dynamic price only read as its current value: now that, then the usual course
        pytest.param(0.35, VARYING, [(0.35, False), (0.11, True)], id="varying"),
        # A fixed tariff stays constant, also after a price change in its history
        pytest.param(0.32, STEADY, [(0.32, False)], id="steady"),
        pytest.param(0.32, [], [(0.32, False)], id="no-history"),
        # No reliable price now (Octopus without its forecast): all from the history
        pytest.param(None, VARYING, [(0.10, True), (0.11, True)], id="nothing-now"),
        pytest.param(None, [], [], id="nothing-at-all"),
    ],
)
def test_a_source_without_schedule_follows_its_usual_course(
    current: float | None, history: list[tuple[datetime, float]], expected: list[tuple[float, bool]]
) -> None:
    """Only the current price known: the hours after it follow the sensor's usual course if it varies."""
    prices = from_history(current, history, START + 45 * timedelta(minutes=1), START + 2 * HOUR, UTC)

    # Consecutive equal slots as one: the current one (00:45) and the hour after
    runs = [key for key, _ in groupby((round(p.price, 4), p.estimated) for p in prices)]
    assert runs == expected
