"""The recording read month by month gives the same as read at once."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sunflow.shadow.store import ROWS_AT_ONCE, Sample, ShadowStore, SlotRecorder

QUARTER = timedelta(minutes=15)


def _sample(power: float | None) -> Sample:
    return Sample(
        soc_wh=5000.0, battery_w=0.0, grid_w=0.0, pv_w=0.0, load_w=2000.0, loadpoint_w=power or 0.0,
        consumers={"box": power or 0.0}, missing=set() if power is not None else {"box"},
    )  # fmt: skip


@pytest.mark.parametrize("silent", [pytest.param(-4, id="across-the-border"), pytest.param(0, id="from-the-border-on")])
def test_same_rows_as_at_once(tmp_path: Path, silent: int) -> None:
    """Also where a consumer was silent at the border of two parts: what it took stays unknown on both sides."""
    store = ShadowStore(tmp_path)
    border = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(days=5)
    powers = dict.fromkeys(range(-20, 20), 1500.0) | dict.fromkeys(range(silent, silent + 8))
    moments = {border - ROWS_AT_ONCE: 0.0} | {border + QUARTER * i: power for i, power in powers.items()}
    for start, power in moments.items():
        store.store_actual(start, SlotRecorder(start=start, samples=[_sample(power)]).summary())

    parts = list(store.each_row(datetime(2000, 1, 1, tzinfo=UTC)))

    assert parts == store.rows(datetime(2000, 1, 1, tzinfo=UTC))
    assert len(parts) == len(moments)
    assert sum(row["actual_loadpoint_w"] is None for row in parts) == 8


def test_nothing_recorded(tmp_path: Path) -> None:
    """A new installation."""
    assert list(ShadowStore(tmp_path).each_row(datetime(2000, 1, 1, tzinfo=UTC))) == []
