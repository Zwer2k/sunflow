"""Prices not published yet from the forecast of wind and sun, and the service it comes from."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sunflow import price_weather
from sunflow.api import create_app
from sunflow.config.store import ConfigStore
from sunflow.planning.price_estimate import RegionWeather, estimate
from sunflow.planning.sources import PricePoint
from sunflow.price_weather import PLACES, SUN, WIND, PriceWeatherError, WeatherCache, parse

HOUR = timedelta(hours=1)
NOW = datetime(2026, 11, 16, tzinfo=UTC)
# Wind of each day from two weeks before NOW on, changing without a weekly rhythm
WINDS = [0.1, 0.8, 0.5, 0.2, 0.9, 0.3, 0.6, 0.0, 0.7, 0.4, 0.9, 0.1, 0.5, 0.8, 0.2, 0.9, 0.0, 0.6, 0.3]


def _weather() -> RegionWeather:
    begin = NOW - timedelta(days=14)
    return {begin + h * HOUR: (WINDS[h // 24], 0.0) for h in range(len(WINDS) * 24)}


def _price(hour: datetime, wind: float) -> float:
    return 0.20 + (0.05 if hour.hour >= 17 else 0.0) - 0.10 * wind


def _prices(follow_wind: bool) -> tuple[list[PricePoint], list[tuple[datetime, float]]]:
    """Published prices of the day from NOW on, and the two weeks before."""
    weather = _weather()
    price = {hour: _price(hour, wind if follow_wind else 0.5) for hour, (wind, _) in weather.items()}
    known = [PricePoint(start=h, end=h + HOUR, price=price[h]) for h in (NOW + i * HOUR for i in range(24))]
    return known, [(hour, value) for hour, value in price.items() if hour < NOW]


def test_estimate_follows_the_wind() -> None:
    """Calm and windy days ahead get their own prices instead of the mean of the weeks."""
    known, history = _prices(follow_wind=True)
    weather = _weather()

    result = estimate(known, history, NOW + timedelta(days=4), UTC, weather)

    assert result.by_weather
    assert result.error_weather < result.error_usual / 2
    estimated = [p for p in result.points if p.estimated]
    assert estimated[-1].end == NOW + timedelta(days=4)
    for day in (1, 2, 3):
        noon = next(p for p in estimated if p.start == NOW + timedelta(days=day, hours=12))
        assert noon.price == pytest.approx(_price(noon.start, weather[noon.start][0]), abs=0.012)


@pytest.mark.parametrize(
    ("follow_wind", "weather"),
    [
        pytest.param(True, None, id="not allowed"),
        pytest.param(True, {h: v for h, v in _weather().items() if h < NOW + timedelta(days=2)}, id="forecast too short"),
        pytest.param(True, {h: v for h, v in _weather().items() if h > NOW - timedelta(days=5)}, id="too little of the past"),
        pytest.param(False, _weather(), id="prices without wind"),
    ],
)
def test_usual_course_stays(follow_wind: bool, weather: RegionWeather | None) -> None:
    """Without a use for the weather the estimate is the same as before."""
    known, history = _prices(follow_wind)
    until = NOW + timedelta(days=4)

    result = estimate(known, history, until, UTC, weather)

    assert not result.by_weather
    assert result.points == estimate(known, history, until, UTC).points


def _answer(wind: list[float | None], sun: list[float | None]) -> list[dict[str, Any]]:
    times = [int((NOW + i * HOUR).timestamp()) for i in range(len(wind))]
    return [{"hourly": {"time": times, WIND: wind, SUN: sun}} for _ in PLACES]


def test_parse_gives_shares_and_moves_the_sun_to_its_hour() -> None:
    """Radiation belongs to the hour before its time; hours without both are left out."""
    weather = parse(_answer([2.0, 7.5, 20.0, None], [0.0, 250.0, 500.0, 0.0]))

    assert weather == {NOW: (0.0, 0.5), NOW + HOUR: (0.25, 1.0), NOW + 2 * HOUR: (1.0, 0.0)}


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({"error": True, "reason": "limit"}, id="error"),
        pytest.param([], id="nothing"),
        pytest.param(_answer([None], [None]), id="no values"),
        pytest.param([{"hourly": {"time": [1, 2], WIND: [1.0], SUN: [1.0]}}], id="lengths differ"),
    ],
)
def test_parse_rejects_unexpected_answers(data: Any) -> None:
    """Never half an answer."""
    with pytest.raises(PriceWeatherError):
        parse(data)


async def test_cache_asks_in_the_background(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    """Planning never waits; a failure keeps the last forecast for a day and is logged once."""
    clock = [1000.0]
    answers: list[RegionWeather | Exception] = [{NOW: (0.5, 0.5)}, PriceWeatherError("HTTP 500"), PriceWeatherError("HTTP 500")]
    asked = []

    async def fetch() -> RegionWeather:
        asked.append(clock[0])
        return _raise_or_return(answers.pop(0))

    monkeypatch.setattr(price_weather, "monotonic", lambda: clock[0])
    monkeypatch.setattr(price_weather, "fetch", fetch)
    monkeypatch.setattr(price_weather, "CONDITIONS", price_weather.Conditions(price_weather._LOGGER))
    cache = WeatherCache()

    assert cache.get() is None
    await asyncio.sleep(0.01)
    assert cache.arrived
    assert cache.get() == {NOW: (0.5, 0.5)}
    assert len(asked) == 1
    for hours in (4, 5):
        clock[0] = 1000.0 + hours * 3600
        assert cache.get() == {NOW: (0.5, 0.5)}
        await asyncio.sleep(0.01)
    assert len(asked) == 3
    assert caplog.text.count("unavailable") == 1
    clock[0] = 1000.0 + 25 * 3600
    cache._tried = clock[0]
    assert cache.get() is None


def _raise_or_return(answer: RegionWeather | Exception) -> RegionWeather:
    if isinstance(answer, Exception):
        raise answer
    return answer


def test_only_its_own_endpoint_allows_asking(tmp_path: Path) -> None:
    """Saving the tariff neither grants nor takes back the permission."""
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    client = TestClient(app)

    assert client.put("/api/v1/config/tariff", json={"fixed_price_ct": 30, "price_weather": True}).json()["price_weather"] is False
    assert client.put("/api/v1/config/tariff/price-weather", json={"allowed": True}).json()["price_weather"] is True
    assert client.put("/api/v1/config/tariff", json={"fixed_price_ct": 30}).json()["price_weather"] is True
    assert client.put("/api/v1/config/tariff/price-weather", json={"allowed": False}).json()["price_weather"] is False
