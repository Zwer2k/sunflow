"""Tests for the learned load model."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from sunflow.planning.load_model import LoadFade, LoadModel, fit, fixed_fade, recent_deviation
from sunflow.planning.optimizer import SlotInput
from sunflow.planning.plan import load_nowcast

BERLIN = ZoneInfo("Europe/Berlin")


def _rows(days: int, heating_w_per_k: float = 40.0) -> list[dict[str, Any]]:
    """Base load: 300 W at night, 600 W in the evening, +40 W per degree below 15 °C; weekends +200 W."""
    rows = []
    start = datetime(2026, 10, 1, tzinfo=BERLIN)
    for day in range(days):
        temperature_day = 5.0 + 10.0 * (day % 7) / 6  # 5..15 °C over a week
        for quarter in range(96):
            local = start + timedelta(days=day, minutes=15 * quarter)
            base = 600.0 if 17 <= local.hour < 22 else 300.0
            if local.weekday() >= 5:
                base += 200.0
            base += heating_w_per_k * max(15.0 - temperature_day, 0.0)
            rows.append({
                "start": local.astimezone(UTC).isoformat(),
                "actual_load_w": base + 100.0,
                "actual_loadpoint_w": 100.0,  # a consumer that is not base load
                "weather_temp": temperature_day,
            })
    return rows


def test_learns_temperature_and_profile() -> None:
    """The model finds the heating share and beats the plain hourly average."""
    model = fit(_rows(28), BERLIN)

    assert model is not None and model.useful
    assert model.heating_w_per_k == pytest.approx(40, abs=5)
    monday_evening = datetime(2026, 11, 2, 19, 0, tzinfo=BERLIN)
    assert model.predict(monday_evening, 5.0) == pytest.approx(600 + 400, abs=40)
    saturday_night = datetime(2026, 11, 7, 3, 0, tzinfo=BERLIN)
    assert model.predict(saturday_night, 15.0) == pytest.approx(500, abs=40)


def test_needs_two_weeks_with_temperature() -> None:
    """Too few days, or rows without temperature, give no model."""
    assert fit(_rows(10), BERLIN) is None
    rows = _rows(28)
    for row in rows:
        row["weather_temp"] = None
    assert fit(rows, BERLIN) is None


def _with_stove(rows: list[dict[str, Any]], stove_w: float) -> tuple[list[dict[str, Any]], dict[datetime, float]]:
    """The rows with a stove on workdays at 18, and its hourly powers."""
    hours = {}
    for row in rows:
        start = datetime.fromisoformat(row["start"])
        local = start.astimezone(BERLIN)
        watts = stove_w if local.hour == 18 and local.weekday() < 5 else 0.0
        row["actual_load_w"] += watts
        hours[start.replace(minute=0)] = watts
    return rows, hours


def test_measured_consumer_is_learned_apart() -> None:
    """A stove above the limit for large loads is missing in the whole; learned apart it is expected."""
    rows, stove = _with_stove(_rows(28), 3000.0)

    whole = fit(rows, BERLIN, 2500)
    model = fit(rows, BERLIN, 2500, [stove])

    assert whole is not None and model is not None
    assert model.appliance_w is not None
    assert model.error_apart < model.error_whole
    monday, saturday = datetime(2026, 11, 2, 18, tzinfo=BERLIN), datetime(2026, 11, 7, 18, tzinfo=BERLIN)
    assert model.predict(monday, 15.0) == pytest.approx(600 + 3000, abs=60)
    assert model.predict(saturday, 15.0) == pytest.approx(800, abs=60)
    assert whole.predict(monday, 15.0) < 1500


def test_measured_consumer_stays_in_the_whole_without_gain() -> None:
    """A consumer whose measurement does not fit the load makes the forecast worse: not used."""
    rows = _rows(28)
    unrelated = {
        datetime.fromisoformat(row["start"]).replace(minute=0): 2000.0 * (i // 4 % 7 == 0) for i, row in enumerate(rows)
    }

    model = fit(rows, BERLIN, None, [unrelated])

    assert model is not None and model.appliance_w is None
    assert model.error_apart > model.error_whole


def test_too_few_hours_of_a_measured_consumer() -> None:
    """Measured for a week only: not compared yet."""
    rows, stove = _with_stove(_rows(28), 3000.0)
    recent = dict(sorted(stove.items())[-7 * 24 :])

    model = fit(rows, BERLIN, None, [recent])

    assert model is not None and model.appliance_w is None and model.error_apart is None


def _with_phases(rows: list[dict[str, Any]], hours: int) -> list[dict[str, Any]]:
    """Every third stretch of some hours the house uses 400 W more: a deviation that lasts."""
    for index, row in enumerate(rows):
        row["actual_load_w"] += 400.0 * ((index // (hours * 4)) % 3 == 0)
    return rows


def test_learns_how_long_a_deviation_lasts() -> None:
    """Where more consumption goes on for hours, the learned fade keeps it longer than half an hour."""
    model = fit(_with_phases(_rows(40), 5), BERLIN)

    assert model is not None and model.fade is not None
    assert model.fade.useful
    ahead = model.fade.ahead(400.0, 400.0)
    assert ahead[0] == pytest.approx(400)
    assert ahead[4] > 2 * 400 * fixed_fade(5)[4]


def test_recent_deviation_is_the_mean_of_the_last_hours() -> None:
    """What the recorded quarter hours were above the forecast; nothing recorded: not known."""
    model = fit(_rows(28), BERLIN)
    recent = _rows(28)[-12:]
    for row in recent:
        row["actual_load_w"] += 250.0

    assert model is not None
    assert recent_deviation(model, recent, BERLIN) == pytest.approx(250, abs=30)
    assert recent_deviation(model, [], BERLIN) is None


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        pytest.param(100.0, [800, 560, 540, 500], id="learned-did-better"),
        pytest.param(300.0, [800, 500 + 300 * 0.5**0.5, 650, 500 + 300 * 0.5**1.5], id="fixed-did-better"),
    ],
)
def test_nowcast_takes_the_better_fade(error: float, expected: list[float]) -> None:
    """The learned shares of now and of the last hours count only where they proved better."""
    fade = LoadFade(weights=np.array([[1.0, 0.2, 0.1], [0.0, 0.0, 0.1]]), error=error, error_fixed=200.0)
    model = LoadModel(coefficients=np.zeros(1), days=20, samples=2000, error_model=1, error_average=2, fade=fade)
    start = datetime(2026, 11, 2, tzinfo=UTC)
    inputs = [SlotInput(start=start + timedelta(minutes=15 * t), pv_w=0, load_w=500, price=0.3, feed_in=0.08) for t in range(4)]

    assert [slot.load_w for slot in load_nowcast(inputs, 800, model, 100.0)] == pytest.approx(expected)
