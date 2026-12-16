"""Tests for time-variable grid fees on top of the import price."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sunflow.api import create_app
from sunflow.config.models import GridFees, TariffConfig
from sunflow.config.store import ConfigStore
from sunflow.planning.grid_fees import fee_delta, hour_delta, with_grid_fees
from sunflow.planning.sources import PricePoint

TZ = ZoneInfo("Europe/Berlin")
# Net prices as on a grid operator's sheet: 5 ct more in the evening (winter quarters), 7 ct less at night
FEES = GridFees(
    standard_ct=10, high_ct=15, low_ct=3, vat_pct=19,
    windows=[
        {"start": "17:00", "end": "20:00", "level": "high", "quarters": [1, 4]},
        {"start": "23:00", "end": "05:00", "level": "low"},
    ],
)
HIGH, LOW = 0.05 * 1.19, -0.07 * 1.19


def _at(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, month, day, hour, minute, tzinfo=TZ)


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        pytest.param(_at(1, 15, 12), 0.0, id="standard"),
        pytest.param(_at(1, 15, 17), HIGH, id="high-from-its-start"),
        pytest.param(_at(1, 15, 19, 45), HIGH, id="high-last-quarter"),
        pytest.param(_at(1, 15, 20), 0.0, id="high-ends"),
        pytest.param(_at(7, 15, 18), 0.0, id="high-not-in-summer"),
        pytest.param(_at(7, 15, 23, 30), LOW, id="low-before-midnight"),
        pytest.param(_at(7, 16, 4, 45), LOW, id="low-after-midnight"),
        pytest.param(_at(7, 16, 5), 0.0, id="low-ends"),
    ],
)
def test_the_fee_of_a_moment(moment: datetime, expected: float) -> None:
    """The level whose window holds at the local time and in the quarter of the year, as paid with VAT."""
    assert fee_delta(FEES, moment, TZ) == pytest.approx(expected)


def test_no_fees_change_nothing() -> None:
    """Without grid fees, or without a window, the price points stay as they are."""
    points = [PricePoint(start=_at(1, 15, 12), end=_at(1, 16, 12), price=0.3)]

    assert with_grid_fees(points, None, TZ) is points
    assert with_grid_fees(points, GridFees(standard_ct=10, high_ct=15, low_ct=3), TZ) is points
    assert fee_delta(None, _at(1, 15, 18), TZ) == 0.0


def test_a_fixed_price_is_cut_at_the_windows() -> None:
    """One price for a day becomes the prices of its windows; an estimated point stays estimated."""
    points = with_grid_fees([PricePoint(start=_at(1, 15, 12), end=_at(1, 16, 12), price=0.3, estimated=True)], FEES, TZ)

    assert [(p.start, p.end, round(p.price, 4)) for p in points] == [
        (_at(1, 15, 12), _at(1, 15, 17), 0.3),
        (_at(1, 15, 17), _at(1, 15, 20), round(0.3 + HIGH, 4)),
        (_at(1, 15, 20), _at(1, 15, 23), 0.3),
        (_at(1, 15, 23), _at(1, 16, 5), round(0.3 + LOW, 4)),
        (_at(1, 16, 5), _at(1, 16, 12), 0.3),
    ]
    assert all(p.estimated for p in points)


def test_hourly_prices_keep_their_hours() -> None:
    """Prices per hour each get the fee of their hour and are not cut."""
    hours = [PricePoint(start=_at(1, 15, 16) + timedelta(hours=i), end=_at(1, 15, 17) + timedelta(hours=i), price=0.2 + i / 100) for i in range(3)]

    assert [round(p.price, 4) for p in with_grid_fees(hours, FEES, TZ)] == [0.2, round(0.21 + HIGH, 4), round(0.22 + HIGH, 4)]


def test_the_window_holds_by_the_clock_across_a_time_change() -> None:
    """On the night the clocks go back the low tariff still ends at five by the clock."""
    night = with_grid_fees([PricePoint(start=_at(10, 30, 22), end=_at(10, 31, 8), price=0.3)], FEES, TZ)

    assert [(p.start.astimezone(TZ).strftime("%H:%M"), p.end.astimezone(TZ).strftime("%H:%M")) for p in night] == [("22:00", "23:00"), ("23:00", "05:00"), ("05:00", "08:00")]
    # 23:00 to 05:00 with the hour from two to three passing twice (in UTC: two local times subtract by the clock)
    assert night[1].end.astimezone(UTC) - night[1].start.astimezone(UTC) == timedelta(hours=7)


def test_not_before_its_first_day() -> None:
    """Days before the fee began are priced without it, so past costs stay right."""
    since = FEES.model_copy(update={"since": date(2027, 2, 1)})

    assert (fee_delta(since, _at(1, 31, 18), TZ), fee_delta(since, _at(2, 1, 18), TZ)) == (0.0, pytest.approx(HIGH))


def test_an_hour_of_the_past_takes_the_mean_of_its_quarters() -> None:
    """A window starting within an hour counts for its part of the hour."""
    half = GridFees(standard_ct=10, high_ct=15, low_ct=3, vat_pct=0, windows=[{"start": "17:30", "end": "20:00", "level": "high"}])

    assert hour_delta(half, _at(1, 15, 17), TZ) == pytest.approx(0.025)


@pytest.mark.parametrize(
    "fees",
    [
        pytest.param({"standard_ct": 10, "high_ct": 8, "low_ct": 3}, id="high-below-standard"),
        pytest.param({"standard_ct": 10, "high_ct": 15, "low_ct": 12}, id="low-above-standard"),
        pytest.param({"standard_ct": 10, "high_ct": 15, "low_ct": 3, "windows": [{"start": "17:10", "end": "20:00", "level": "high"}]}, id="not-a-quarter-hour"),
        pytest.param({"standard_ct": 10, "high_ct": 15, "low_ct": 3, "windows": [{"start": "17:00", "end": "17:00", "level": "high"}]}, id="window-without-length"),
        pytest.param({"standard_ct": 10, "high_ct": 15, "low_ct": 3, "windows": [{"start": "17:00", "end": "20:00", "level": "high", "quarters": []}]}, id="window-in-no-quarter"),
        pytest.param(
            {"standard_ct": 10, "high_ct": 15, "low_ct": 3, "windows": [{"start": "17:00", "end": "20:00", "level": "high"}, {"start": "19:00", "end": "23:00", "level": "low"}]},
            id="windows-overlap",
        ),
    ],
)
def test_what_is_refused(fees: dict[str, object]) -> None:
    """Levels out of order and windows that are no windows or overlap are refused."""
    with pytest.raises(ValidationError):
        TariffConfig(fixed_price_ct=30, grid_fees=fees)


def test_windows_of_different_quarters_may_share_their_hours() -> None:
    """The same hours can be high in winter and low in summer."""
    fees = GridFees(
        standard_ct=10, high_ct=15, low_ct=3, vat_pct=0,
        windows=[{"start": "17:00", "end": "20:00", "level": "high", "quarters": [1, 4]}, {"start": "17:00", "end": "20:00", "level": "low", "quarters": [2, 3]}],
    )

    assert (fee_delta(fees, _at(1, 15, 18), TZ), fee_delta(fees, _at(7, 15, 18), TZ)) == (pytest.approx(0.05), pytest.approx(-0.07))


class HomeAssistant:
    """Home Assistant as far as the tariff's series asks it: the time zone."""

    async def command(self, msg_type: str, **data: Any) -> dict[str, str]:
        return {"time_zone": "Europe/Berlin"}


def test_fees_are_saved_with_the_tariff_and_shape_a_fixed_price(tmp_path: Path) -> None:
    """The tariff keeps its grid fees; a fixed price then shows the prices of its windows over two days."""
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.ha = HomeAssistant()
    client = TestClient(app)
    fees = FEES.model_dump(mode="json")

    saved = client.put("/api/v1/config/tariff", json={"fixed_price_ct": 30, "grid_fees": fees}).json()
    points = client.get("/api/v1/tariff/series", params={"hours": 48}).json()["points"]

    assert saved["grid_fees"] == fees
    # The night's low tariff shows whatever the season; the evening's high one only in its quarters
    assert round(0.3 + LOW, 4) in {round(point["price"], 4) for point in points}
    assert {round(point["price"], 4) for point in points} <= {0.3, round(0.3 + HIGH, 4), round(0.3 + LOW, 4)}
    assert client.put("/api/v1/config/tariff", json={"fixed_price_ct": 30, "grid_fees": fees | {"high_ct": 5}}).status_code == 422
