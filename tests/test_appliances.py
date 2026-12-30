"""Tests for consumers that are only measured."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sunflow.planning.appliances import ApplianceRun, run_from, start_hint, usage_from

START = datetime(2026, 9, 7, tzinfo=UTC)  # a Monday


def _hours(days: int, power: Callable[[datetime], float]) -> list[tuple[datetime, float]]:
    return [(START + timedelta(hours=h), power(START + timedelta(hours=h))) for h in range(days * 24)]


def test_usual_hours_on_workdays_and_weekends() -> None:
    """A washing machine on Saturdays at 10, a stove on workdays at 18, standby otherwise."""

    def power(moment: datetime) -> float:
        if moment.weekday() == 5 and moment.hour == 10:
            return 1200.0
        if moment.weekday() < 5 and moment.hour == 18:
            return 900.0
        return 2.0

    usage = usage_from(_hours(28, power), UTC)

    assert usage is not None
    result = usage.as_dict()
    assert result["usual_workday_hour"] == 18
    assert result["usual_weekend_hour"] == 10
    # 5 × 900 + 1200 per week plus standby, on every day but Sunday
    assert result["daily_wh"] == pytest.approx((5 * 900 + 1200) / 7 + 2 * 24 - (5 + 1) * 2 / 7, abs=1)
    assert result["active_share"] == pytest.approx(6 / 7, abs=0.01)


def test_too_few_days() -> None:
    """Less than a week says nothing about the habits."""
    assert usage_from(_hours(5, lambda moment: 100.0), UTC) is None


def test_measured_consumer_needs_a_power_sensor() -> None:
    """Only measured: no switch needed, but a power sensor."""
    from fastapi import HTTPException
    from sunflow.api.devices import ManualDevice, _manual_setup
    from sunflow.devices.discovery import Snapshot

    snapshot = Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None)
    overrides, parameters, steps = _manual_setup(
        ManualDevice(name="Waschmaschine", type="meter", power_entity="sensor.waschmaschine_power"), snapshot
    )

    assert overrides["power"].entity_id == "sensor.waschmaschine_power"
    assert (parameters, steps) == ({}, None)
    with pytest.raises(HTTPException):
        _manual_setup(ManualDevice(name="Herd", type="meter"), snapshot)


def _five_minutes(runs: list[tuple[int, int, float]], minutes: int = 3 * 1440) -> list[tuple[datetime, float]]:
    """5 minute means with runs of (first minute, length, watts), 1 W standby otherwise."""
    powers = {m: watts for first, length, watts in runs for m in range(first, first + length, 5)}
    return [(START + timedelta(minutes=m), powers.get(m, 1.0)) for m in range(0, minutes, 5)]


def test_typical_run_with_a_pause() -> None:
    """Two washing runs, each with a pause of 10 minutes that belongs to the run."""
    run = run_from(_five_minutes([(600, 60, 1000.0), (670, 50, 200.0), (2000, 60, 1000.0), (2070, 50, 200.0)]))

    assert run is not None
    assert run.runs == 2
    assert run.duration == timedelta(minutes=120)
    assert run.energy_wh == pytest.approx(1000 + 200 * 50 / 60)


@pytest.mark.parametrize(
    "runs",
    [
        pytest.param([], id="never ran"),
        pytest.param([(600, 60, 1000.0)], id="one run"),
        pytest.param([(0, 60, 1000.0), (600, 60, 1000.0), (4260, 60, 1000.0)], id="cut at both ends"),
        pytest.param([(600, 60, 5.0), (2000, 60, 5.0)], id="standby"),
        pytest.param([(600, 600, 90.0), (2000, 600, 90.0)], id="longer than a cycle"),
    ],
)
def test_no_typical_run(runs: list[tuple[int, int, float]]) -> None:
    """Nothing to suggest a start from."""
    assert run_from(_five_minutes(runs)) is None


NOW = START + timedelta(hours=10, minutes=5)
RUN = ApplianceRun(runs=3, energy_wh=1000, duration=timedelta(hours=1))


def _slots(price: Callable[[int], float], quarters: int = 48) -> list[SimpleNamespace]:
    begin = START + timedelta(hours=10)
    return [
        SimpleNamespace(
            start=begin + timedelta(minutes=15 * i), end=begin + timedelta(minutes=15 * (i + 1)),
            price=price(i), feed_in=0.08, export_w=0.0,
        )
        for i in range(quarters)
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("slots", "power", "expected"),
    [
        pytest.param(
            _slots(lambda i: 0.10 if 8 <= i < 12 else 0.30), 1.0,
            {"state": "later", "start": (START + timedelta(hours=12)).isoformat(), "cost_eur": 0.1, "cost_now_eur": 0.3},
            id="cheaper later",
        ),
        pytest.param(_slots(lambda i: 0.30), None, {"state": "now", "cost_now_eur": 0.3}, id="same price"),
        pytest.param(_slots(lambda i: 0.29 if i >= 8 else 0.30), 1.0, {"state": "now", "cost_now_eur": 0.3}, id="not worth waiting"),
        pytest.param(_slots(lambda i: 0.30), 800.0, {"state": "running"}, id="running"),
        pytest.param(_slots(lambda i: 0.30, quarters=3), 1.0, None, id="plan too short"),
    ],
)  # fmt: skip
def test_start_hint(slots: list[SimpleNamespace], power: float | None, expected: dict[str, object] | None) -> None:
    """The cheapest start within the plan, against starting now."""
    assert start_hint(RUN, slots, NOW, power) == expected


def test_start_hint_within_a_day() -> None:
    """A price drop after more than a day is not worth waiting for."""
    slots = _slots(lambda i: 0.05 if i >= 120 else 0.30, quarters=192)

    assert start_hint(RUN, slots, NOW, None) == {"state": "now", "cost_now_eur": 0.3}
