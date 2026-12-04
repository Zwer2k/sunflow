"""Tests for reviewing past days: as they ran, without control and with a perfect forecast."""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest
from sunflow.analysis.review import DayReview, day_rows, review_day
from sunflow.api import create_app
from sunflow.planning.optimizer import BatterySpec, Settings
from sunflow.shadow.store import ShadowStore

BERLIN = ZoneInfo("Europe/Berlin")
DAY = date(2026, 12, 2)
SLOT = timedelta(minutes=15)
# Lossless and without wear: the runs differ only by when they buy
BATTERY = BatterySpec(
    capacity_wh=10000, soc_wh=0, min_soc_wh=1000, max_charge_w=3000, max_discharge_w=3000,
    efficiency_charge=1.0, efficiency_discharge=1.0, wear_ct_per_kwh=0.0,
)  # fmt: skip
SETTINGS = Settings(wear_ct_per_kwh=0.0)
FEED_IN = 0.08


def _price(moment: datetime, night: float, day: float) -> float:
    return night if moment.astimezone(BERLIN).hour < 5 else day


def _self_consumption_rows(start_soc: float = 4000.0, night: float = 0.20, day: float = 0.35, days: int = 2) -> list[dict[str, object]]:
    """Two days of 400 W house and PV of 2 kW at noon, the battery following surplus and deficit (lossless)."""
    start = datetime.combine(DAY, time(), BERLIN).astimezone(UTC)
    soc, rows = start_soc, []
    for i in range(-1, days * 96):
        moment = start + i * SLOT
        pv = 2000.0 if 10 <= moment.astimezone(BERLIN).hour < 14 else 0.0
        rest = pv - 400.0
        battery = min(rest, 3000.0, (10000 - soc) / 0.25) if rest >= 0 else -min(-rest, 3000.0, (soc - 1000) / 0.25)
        soc += battery * 0.25
        rows.append({
            "start": moment.isoformat(), "actual_pv_w": pv, "actual_load_w": 400.0, "actual_battery_w": battery,
            "actual_grid_w": -(rest - battery), "actual_soc_wh": soc, "planned_price": _price(moment, night, day),
            "dayahead_pv_w": pv, "dayahead_load_w": 400.0,
        })  # fmt: skip
    return rows


def _review(rows: list[dict[str, object]], premium: float = 0.0) -> DayReview:
    review = review_day(rows, DAY, BERLIN, BATTERY, SETTINGS, FEED_IN, SETTINGS, premium)
    assert review is not None
    return review


def test_a_battery_on_its_own_costs_as_the_simulation() -> None:
    """Run as self-consumption: the measured day and the simulation are the same."""
    review = _review(_self_consumption_rows())

    assert review.self_consumption.cost == pytest.approx(review.actual.cost)
    assert review.self_consumption.end_soc_wh == pytest.approx(review.actual.end_soc_wh)
    assert review.self_consumption.end_value == pytest.approx(0.0)


def test_a_perfect_forecast_charges_where_it_pays() -> None:
    """Cheap nights and a dear day: the perfect run charges at night and costs less than self-consumption."""
    review = _review(_self_consumption_rows(start_soc=1000.0, night=0.10, day=0.40))

    assert review.optimal.grid_charge_wh > 1000
    assert review.optimal.cost < review.self_consumption.cost - 0.1
    assert review.optimal.cost <= review.with_strategy.cost + 1e-6


def test_the_strategy_premium_charges_where_it_does_not_pay() -> None:
    """Losses eat the price difference: only the premium of "storage" makes the night charge, its cost shows."""
    lossy = replace(BATTERY, efficiency_charge=0.9, efficiency_discharge=0.9)
    rows = _self_consumption_rows(start_soc=1000.0, night=0.30, day=0.35)
    plain = review_day(rows, DAY, BERLIN, lossy, SETTINGS, FEED_IN)
    steered = review_day(rows, DAY, BERLIN, lossy, SETTINGS, FEED_IN, SETTINGS, 0.10)

    assert plain is not None
    assert steered is not None
    assert plain.optimal.grid_charge_wh == pytest.approx(0.0, abs=1)
    assert steered.with_strategy.grid_charge_wh > 1000
    assert steered.with_strategy.cost > steered.optimal.cost


def test_energy_left_is_worth_the_next_charge_it_replaces() -> None:
    """The battery idle all day ends at 4 kWh, self-consumption at 3.4 kWh.

    The next night charges cheaply anyway: each kWh less at midnight costs the night price.
    """
    rows = _self_consumption_rows()
    idle = [row | {"actual_battery_w": 0.0, "actual_grid_w": 400.0 - row["actual_pv_w"], "actual_soc_wh": 4000.0} for row in rows[:97]]
    review = _review(idle + rows[97:])

    assert (review.actual.end_soc_wh, review.self_consumption.end_soc_wh) == (4000.0, pytest.approx(3400.0))
    assert review.self_consumption.end_value == pytest.approx(-0.6 * 0.20)


@pytest.mark.parametrize(
    "rows",
    [
        # The next day is needed to value the energy left
        pytest.param(_self_consumption_rows(days=1), id="next-day-missing"),
        pytest.param([row for i, row in enumerate(_self_consumption_rows()) if i != 50], id="gap-in-the-day"),
        pytest.param(_self_consumption_rows()[1:], id="no-start-soc"),
    ],
)
def test_needs_the_day_and_the_next_complete(rows: list[dict[str, object]]) -> None:
    """Until then the day is not reviewed."""
    assert review_day(rows, DAY, BERLIN, BATTERY, SETTINGS, FEED_IN) is None


@pytest.mark.parametrize(
    ("day", "slots"),
    [
        pytest.param(date(2026, 3, 29), 92, id="spring-forward"),
        pytest.param(date(2026, 10, 25), 100, id="fall-back"),
        pytest.param(date(2026, 12, 2), 96, id="normal-day"),
    ],
)
def test_local_days_when_the_clocks_change(day: date, slots: int) -> None:
    """A local day has 92 or 100 quarter hours when the clocks change."""
    start = datetime.combine(day, time(), BERLIN).astimezone(UTC)
    rows = [
        {"start": (start + i * SLOT).isoformat(), "actual_pv_w": 0.0, "actual_load_w": 400.0, "actual_grid_w": 400.0,
         "actual_battery_w": 0.0, "actual_soc_wh": 5000.0, "planned_price": 0.3}
        for i in range(-1, 104)
    ]  # fmt: skip

    found = day_rows(rows, day, BERLIN)

    assert found is not None
    assert len(found[1]) == slots


def test_review_api_puts_each_charge_to_its_day(tmp_path: Path) -> None:
    """A night charge belongs to the day it ends on; days not computed yet are counted."""

    async def command(name: str, **_: object) -> dict[str, str]:
        return {"time_zone": "Europe/Berlin"}

    store = ShadowStore(tmp_path)
    day = datetime.now(BERLIN).date() - timedelta(days=2)
    night = datetime.combine(day, time(1), BERLIN)
    store.store_review(day, 1, {"day": day.isoformat()})
    store.store_charge_reason(night + timedelta(hours=22), night, {"start": night.isoformat(), "end": (night + timedelta(hours=4)).isoformat()})
    app = create_app()
    app.state.runner = SimpleNamespace(shadow=store)
    app.state.ha = SimpleNamespace(command=command)
    try:
        data = TestClient(app).get("/api/v1/analysis/review?days=5").json()
    finally:
        store.close()

    assert [d["day"] for d in data["days"]] == [day.isoformat()]
    assert len(data["days"][0]["charges"]) == 1
    # Four days from the day before yesterday back, one of them computed
    assert data["pending"] == 3
