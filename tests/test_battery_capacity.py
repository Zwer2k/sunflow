"""Tests for the battery capacity estimate (analysis/capacity.py) on a simulated battery."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sunflow.analysis.capacity import Run, by_month, capacity_history, runs

TZ = ZoneInfo("Europe/Berlin")


def _history(
    days: int,
    capacity: float = 18000.0,
    eta: float = 0.95,
    standby: float = 60.0,
    start: datetime = datetime(2026, 1, 1, tzinfo=UTC),
) -> list[tuple[datetime, float, float, float]]:
    """Minute by minute: charge 8-16 h at 2 kW up to 90 %, discharge 16-24 h at 1.7 kW down to 15 %, a standby draw always; hourly rows."""
    soc = 0.2 * capacity
    rows = []
    for hour in range(days * 24):
        h = hour % 24
        charged = discharged = 0.0
        socs = []
        for _ in range(60):
            p = 2000 if 8 <= h < 16 else (-1700 if 16 <= h < 24 else 0)
            if p > 0 and soc < 0.9 * capacity:
                soc += p * eta / 60
                charged += p / 60
            elif p < 0 and soc > 0.15 * capacity:
                soc += p / eta / 60
                discharged += -p / 60
            soc -= standby / 60
            socs.append(soc / capacity * 100)
        rows.append((start + timedelta(hours=hour), charged, discharged, sum(socs) / 60))
    return rows


def _january(rows: list[tuple[datetime, float, float, float]], set_wh: float = 20000.0) -> Any:
    """The estimate of January from the rows."""
    return by_month(runs(rows), set_wh, TZ)[0]


@pytest.mark.parametrize(
    ("eta", "standby"),
    [
        pytest.param(0.95, 60.0, id="default"),
        pytest.param(0.85, 60.0, id="poor_efficiency"),
        pytest.param(0.95, 0.0, id="no_standby"),
        pytest.param(0.90, 150.0, id="high_standby"),
    ],
)
def test_capacity_independent_of_efficiency_and_standby(eta: float, standby: float) -> None:
    """The geometric mean of both directions finds the capacity whatever the efficiency and standby draw."""
    month = _january(_history(40, eta=eta, standby=standby))
    assert month.capacity_wh == pytest.approx(18000, rel=0.01)


@pytest.mark.parametrize(
    ("known_standby", "expected"),
    [
        pytest.param(66.0, 20000, id="taken_out"),
        pytest.param(0.0, 18500, id="ignored_looks_smaller"),
    ],
)
def test_slow_discharge_does_not_shrink_the_battery(known_standby: float, expected: float) -> None:
    """Charged at 3 kW, discharged at 400 W: only with the standby draw taken out the size is right."""
    stored, eta, standby = 10000.0, 0.95, 66.0
    charge_h = stored / (3000 * eta - standby)
    discharge_h = stored / (400 / eta + standby)
    start = datetime(2026, 1, 5, tzinfo=UTC)
    found = [
        Run(charging=True, start=start, energy_wh=3000 * charge_h, soc_pct=50.0, hours=charge_h),
        Run(charging=False, start=start, energy_wh=400 * discharge_h, soc_pct=50.0, hours=discharge_h),
    ] * 2

    (month,) = by_month(found, 20000.0, TZ, known_standby)

    assert month.capacity_wh == pytest.approx(expected, rel=0.02)


def test_efficiency_found_without_standby() -> None:
    """Without standby the efficiency each way comes out of the two directions."""
    month = _january(_history(40, eta=0.9, standby=0))
    assert month.efficiency == pytest.approx(0.9, abs=0.01)


@pytest.mark.parametrize(
    ("set_wh", "expected"),
    [
        pytest.param(20000.0, 90.0, id="share_of_set"),
        pytest.param(0.0, 0.0, id="no_set_capacity"),
    ],
)
def test_health_is_share_of_set_capacity(set_wh: float, expected: float) -> None:
    """Health is the estimate's share of the set capacity; without one it is 0 and nothing divides by zero."""
    month = _january(_history(40), set_wh)
    assert month.health_pct == pytest.approx(expected, abs=1)


def test_narrow_swing_is_no_run() -> None:
    """A battery that only moves between 50 and 70 % never sweeps the 30 % a run needs."""
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows = []
    for day in range(10):
        for step in range(5):
            rows.append((start + timedelta(days=day, hours=step), 1000.0, 0.0, 50.0 + 5 * step))
        for step in range(5):
            rows.append((start + timedelta(days=day, hours=5 + step), 0.0, 1000.0, 70.0 - 5 * step))
    assert runs(rows) == []


def test_gap_ends_a_run() -> None:
    """With the hours of 11:00 and 12:00 missing, the charge of day 1 is no longer one run."""
    rows = [row for row in _history(2) if row[0] not in (datetime(2026, 1, 1, 11, tzinfo=UTC), datetime(2026, 1, 1, 12, tzinfo=UTC))]
    charge_starts = [run.start for run in runs(rows) if run.charging]
    assert all(start >= datetime(2026, 1, 2, tzinfo=UTC) for start in charge_starts)


def _charge_runs(rows: list[tuple[datetime, float, float, float]]) -> int:
    return sum(run.charging for run in runs(rows))


def test_counter_energy_spoils_a_run() -> None:
    """500 Wh of discharge inside the charge window of day 1 means that charge run is not counted."""
    plain = _history(2)
    at = plain.index(next(row for row in plain if row[0] == datetime(2026, 1, 1, 11, tzinfo=UTC)))
    t, c, d, s = plain[at]
    spoiled = [*plain[:at], (t, c, d + 500.0, s), *plain[at + 1 :]]
    assert _charge_runs(spoiled) < _charge_runs(plain)


def test_month_needs_two_runs_each_way() -> None:
    """One run each way is not enough for a month's value."""
    assert by_month(runs(_history(1)), 20000.0, TZ) == []


class _FakeClient:
    """Answers the statistics request with rows built from the simulator."""

    def __init__(self, rows: list[tuple[datetime, float, float, float]]) -> None:
        self._rows = rows

    async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
        """Return charge, discharge and SoC statistics by their ids."""
        return {
            "sensor.charge": [{"start": t.timestamp() * 1000, "change": c} for t, c, _, _ in self._rows],
            "sensor.discharge": [{"start": t.timestamp() * 1000, "change": d} for t, _, d, _ in self._rows],
            "sensor.soc": [{"start": t.timestamp() * 1000, "mean": s} for t, _, _, s in self._rows],
        }


async def test_capacity_history_from_statistics() -> None:
    """The statistics are joined by hour and give the monthly capacity."""
    client = _FakeClient(_history(40))
    result = await capacity_history(client, "sensor.charge", "sensor.discharge", "sensor.soc", 20000.0, TZ)  # type: ignore[arg-type]
    assert result["set_wh"] == 20000.0
    assert result["hours"] == 40 * 24
    assert result["months"][0]["capacity_wh"] == pytest.approx(18000, rel=0.01)
    assert result["charge_runs"] > 30
    assert result["discharge_runs"] > 30
