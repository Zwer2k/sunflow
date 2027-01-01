"""Tests for the live values the App hands to the integration's sensors."""

from datetime import UTC, datetime, timedelta

import pytest
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import Sample

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
SAMPLE = Sample(soc_wh=5000.0, battery_w=-400.0, grid_w=100.0, pv_w=300.0, load_w=800.0)


@pytest.mark.parametrize(
    ("measured_at", "expected"),
    [
        pytest.param(NOW - timedelta(seconds=30), SAMPLE, id="just measured"),
        pytest.param(NOW - timedelta(minutes=4), None, id="samples failing"),
        pytest.param(None, None, id="nothing measured yet"),
    ],
)
def test_old_live_values_are_not_handed_out(measured_at: datetime | None, expected: Sample | None) -> None:
    """A value that stopped being measured must not stay in Home Assistant as if it were current."""
    runner = ShadowRunner.__new__(ShadowRunner)
    runner.last_sample = SAMPLE
    runner.last_sample_at = measured_at

    assert runner.fresh_sample(NOW) is expected
