"""Tests for learning how far the measured PV lands from the plan made the evening before."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sunflow.planning.pv_spread import MIN_DAYS, PvSpread, learn_spread

BERLIN = ZoneInfo("Europe/Berlin")
TODAY = date(2026, 12, 3)


def _rows(ratios: list[float], planned_w: float = 400.0, slots: int = 96) -> list[dict[str, object]]:
    """Whole local days before today, each with the planned PV and ratio times it measured."""
    rows = []
    for back, ratio in enumerate(ratios, start=1):
        midnight = datetime.combine(TODAY - timedelta(days=back), datetime.min.time(), BERLIN).astimezone(UTC)
        rows += [
            {"start": (midnight + i * timedelta(minutes=15)).isoformat(), "dayahead_pv_w": planned_w, "actual_pv_w": planned_w * ratio}
            for i in range(slots)
        ]
    return rows


def test_learns_the_ratios_of_whole_days() -> None:
    """Measured / planned per local day, sorted; the sunny outlier is kept."""
    ratios = [0.7, 0.84, 1.11, 0.87, 0.83, 0.74, 1.84] * 2

    spread = learn_spread(_rows(ratios), BERLIN, TODAY)

    assert spread is not None
    assert spread.ratios == pytest.approx(sorted(ratios))
    assert spread.as_dict()["days"] == 14


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(_rows([1.0] * (MIN_DAYS - 1)), id="too-few-days"),
        # 400 W for a few hours: under a kWh planned
        pytest.param(_rows([1.0] * MIN_DAYS, planned_w=40.0), id="too-little-pv-planned"),
        pytest.param(_rows([1.0] * MIN_DAYS, slots=60), id="gaps-in-the-days"),
        pytest.param([{**row, "dayahead_pv_w": None} for row in _rows([1.0] * MIN_DAYS)], id="no-plan-kept"),
    ],
)
def test_needs_enough_whole_days(rows: list[dict[str, object]]) -> None:
    """Until then Solcast's own range is used."""
    assert learn_spread(rows, BERLIN, TODAY) is None


def test_today_does_not_count() -> None:
    """The day still running is not whole yet."""
    rows = _rows([1.0] * MIN_DAYS)
    today = [{**row, "start": (datetime.fromisoformat(str(row["start"])) + timedelta(days=1)).isoformat()} for row in _rows([3.0])]

    spread = learn_spread(rows + today, BERLIN, TODAY)

    assert spread is not None
    assert max(spread.ratios) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("share", "ratio"),
    [
        pytest.param(0.0, 0.5, id="lowest"),
        pytest.param(1.0, 1.5, id="highest"),
        pytest.param(0.25, 0.75, id="between-two-days"),
    ],
)
def test_quantile(share: float, ratio: float) -> None:
    """Linear between the sorted days."""
    assert PvSpread(ratios=[0.5, 1.0, 1.5]).quantile(share) == pytest.approx(ratio)
