"""Exchange prices from Energy-Charts and grid friendly planning by them."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sunflow import energy_charts
from sunflow.api import create_app
from sunflow.api.plan import plan_response
from sunflow.config.models import SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot
from sunflow.energy_charts import EnergyChartsError, PriceCache, Prices, parse
from sunflow.log_state import Conditions
from sunflow.planning import plan
from sunflow.planning.optimizer import BatterySpec, Settings, SlotInput, optimize
from sunflow.planning.plan import PlanResult, energy_charts_prices, past_exchange, with_grid_signal
from sunflow.planning.sources import PricePoint

NOW = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
SLOT = timedelta(minutes=15)
BATTERY = BatterySpec(capacity_wh=10000, soc_wh=2000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)


def _answer(start: datetime, prices: list[float | None], step: timedelta = SLOT) -> dict[str, Any]:
    first = int(start.timestamp())
    return {
        "license_info": "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from Bundesnetzagentur | SMARD.de",
        "unix_seconds": [first + int(step.total_seconds()) * i for i in range(len(prices))],
        "price": prices,
        "unit": "EUR / MWh",
        "deprecated": False,
    }


def test_parse_gives_euro_per_kwh_per_slot() -> None:
    """EUR/MWh become €/kWh; each price lasts until the next, a missing one is left out."""
    result = parse("DE-LU", _answer(NOW, [131.4, None, -5.0]), NOW)

    assert [(p.start, p.end, p.price) for p in result.points] == [
        (NOW, NOW + SLOT, pytest.approx(0.1314)),
        (NOW + 2 * SLOT, NOW + 3 * SLOT, pytest.approx(-0.005)),
    ]
    assert "SMARD" in result.licence


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({"price": [1.0]}, id="no-times"),
        pytest.param(_answer(NOW, [1.0]) | {"unit": "EUR / kWh"}, id="other-unit"),
        pytest.param(_answer(NOW, [1.0, 2.0]) | {"unix_seconds": [10, 5]}, id="out-of-order"),
        pytest.param([], id="no-object"),
    ],
)
def test_parse_rejects_unexpected_answers(data: Any) -> None:
    """What does not look like day-ahead prices is no price."""
    with pytest.raises(EnergyChartsError):
        parse("DE-LU", data, NOW)


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _cache(monkeypatch: pytest.MonkeyPatch, answers: list[Prices | Exception]) -> tuple[PriceCache, list[str], _Clock]:
    asked: list[str] = []
    clock = _Clock()

    async def fetch(zone: str, now: datetime) -> Prices:
        asked.append(zone)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(energy_charts, "fetch", fetch)
    monkeypatch.setattr(energy_charts, "CONDITIONS", Conditions(energy_charts._LOGGER))
    monkeypatch.setattr(energy_charts, "monotonic", clock)
    return PriceCache(), asked, clock


def _prices(until: datetime) -> Prices:
    return Prices(zone="DE-LU", points=[PricePoint(start=NOW, end=until, price=0.1)], licence="x", fetched_at=NOW)


async def _settle() -> None:
    """Let a request in the background finish."""
    for _ in range(3):
        await asyncio.sleep(0)


async def test_cache_asks_at_most_every_half_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service allows few requests; known prices are given at once and renewed in the background."""
    first, second = _prices(NOW + timedelta(days=1)), _prices(NOW + timedelta(days=2))
    cache, asked, clock = _cache(monkeypatch, [first, second])

    assert await cache.get("DE-LU", NOW) is first
    clock.now += 29 * 60
    assert await cache.get("DE-LU", NOW) is first
    await _settle()
    assert asked == ["DE-LU"]
    clock.now += 2 * 60
    assert await cache.get("DE-LU", NOW) is first
    await _settle()
    assert await cache.get("DE-LU", NOW) is second
    assert asked == ["DE-LU", "DE-LU"]


async def test_cache_keeps_the_last_prices_while_failing(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    """A failed request falls back to the known prices as long as they reach beyond now, says so once, and is retried later."""
    known = _prices(NOW + timedelta(hours=5))
    cache, asked, clock = _cache(monkeypatch, [known, *[EnergyChartsError("HTTP 429")] * 3])

    await cache.get("DE-LU", NOW)
    for minutes in (31, 6):
        clock.now += minutes * 60
        assert await cache.get("DE-LU", NOW) is known
        await _settle()
    assert caplog.text.count("gives no new prices of DE-LU") == 1
    # Run out: no prices rather than old ones
    clock.now += 6 * 60
    with pytest.raises(EnergyChartsError, match="HTTP 429"):
        await cache.get("DE-LU", NOW + timedelta(hours=6))
    assert len(asked) == 4


async def test_slow_service_does_not_hold_up_the_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without known prices the plan goes on after WAIT_S; when they arrive, planning again is asked for."""
    cache, _, _ = _cache(monkeypatch, [])
    answered = asyncio.Event()
    late = _prices(NOW + timedelta(days=1))

    async def fetch(zone: str, now: datetime) -> Prices:
        await answered.wait()
        return late

    monkeypatch.setattr(energy_charts, "fetch", fetch)
    monkeypatch.setattr(energy_charts, "WAIT_S", 0.01)

    with pytest.raises(EnergyChartsError, match="no answer yet"):
        await cache.get("DE-LU", NOW)
    assert not cache.arrived
    answered.set()
    await _settle()

    assert cache.arrived
    assert await cache.get("DE-LU", NOW) is late


async def test_unexpected_error_is_logged_and_does_not_break_the_plan(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    """A programming error in the background ends as no prices, with its traceback in the log."""
    cache, _, _ = _cache(monkeypatch, [RuntimeError("boom")])

    with pytest.raises(EnergyChartsError, match="boom"):
        await cache.get("DE-LU", NOW)

    assert "Traceback" in caplog.text


async def test_prices_survive_a_restart(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """After a restart the stored prices serve at once, even while the service fails."""
    known = _prices(NOW + timedelta(days=1))
    cache, _, _ = _cache(monkeypatch, [known, EnergyChartsError("TimeoutError")])
    cache.load(tmp_path)
    await cache.get("DE-LU", NOW)

    restarted = PriceCache()
    restarted.load(tmp_path)

    assert await restarted.get("DE-LU", NOW) == known
    await _settle()
    assert await restarted.get("DE-LU", NOW) == known


@pytest.mark.parametrize("stored", [pytest.param("[]", id="other-shape"), pytest.param('{"DE-LU": {}}', id="incomplete"), pytest.param("{", id="cut-off")])
def test_unreadable_stored_prices_are_ignored(tmp_path: Path, stored: str) -> None:
    """A damaged file must not keep the App from starting."""
    (tmp_path / energy_charts.FILE).write_text(stored)
    cache = PriceCache()

    cache.load(tmp_path)

    assert cache._prices == {}


async def test_energy_charts_prices_estimate_beyond_the_published(monkeypatch: pytest.MonkeyPatch) -> None:
    """The past days give the usual course of each hour for the slots not published yet."""
    begin = NOW - timedelta(days=energy_charts.HISTORY_DAYS)
    past = [PricePoint(start=begin + i * SLOT, end=begin + (i + 1) * SLOT, price=0.1) for i in range(energy_charts.HISTORY_DAYS * 96)]
    ahead = [PricePoint(start=NOW + i * SLOT, end=NOW + (i + 1) * SLOT, price=0.05) for i in range(8)]

    async def get(zone: str, now: datetime) -> Prices:
        return Prices(zone=zone, points=[*past, *ahead], licence="CC BY 4.0", fetched_at=NOW)

    monkeypatch.setattr(energy_charts.CACHE, "get", get)

    exchange = await energy_charts_prices("AT", NOW, UTC)

    assert exchange is not None
    assert exchange.points[:8] == ahead
    assert exchange.points[8].estimated
    assert exchange.points[-1].end >= NOW + timedelta(hours=plan.HORIZON_HOURS)
    assert exchange.attribution == {"source": energy_charts.SOURCE, "licence": "CC BY 4.0", "link": energy_charts.LINK, "zone": "AT"}



async def test_past_exchange_from_energy_charts_within_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The past prices come from the cached ones, only those inside the window."""
    begin = NOW - timedelta(days=2)
    points = [PricePoint(start=begin + i * SLOT, end=begin + (i + 1) * SLOT, price=i / 1000) for i in range(2 * 96)]

    async def get(zone: str, now: datetime) -> Prices:
        return Prices(zone=zone, points=points, licence="CC BY 4.0", fetched_at=NOW)

    monkeypatch.setattr(energy_charts.CACHE, "get", get)
    config = SunflowConfig.model_validate({"tariff": {"energy_charts_zone": "DE-LU"}})
    snapshot = Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None)

    past = await past_exchange(SimpleNamespace(), snapshot, config, NOW - timedelta(hours=1), NOW)

    assert past == points[-4:]


async def test_past_exchange_from_the_entity_statistics(monkeypatch: pytest.MonkeyPatch) -> None:
    """An exchange entity gives its hourly means, converted from its unit."""

    async def hourly(client: object, entity_id: str, now: datetime, days: int) -> list[tuple[datetime, float]]:
        return [(NOW - timedelta(hours=3), 120.0), (NOW - timedelta(hours=1), 80.0)]

    monkeypatch.setattr(plan, "fetch_hourly_means", hourly)
    config = SunflowConfig.model_validate({"tariff": {"exchange_entity_id": "sensor.epex"}})
    state = {"entity_id": "sensor.epex", "state": "80", "attributes": {"unit_of_measurement": "EUR/MWh"}}
    snapshot = Snapshot(entries=[], devices=[], entities=[], states={"sensor.epex": state}, energy_prefs=None)

    past = await past_exchange(SimpleNamespace(), snapshot, config, NOW - timedelta(hours=2), NOW)

    assert past == [PricePoint(start=NOW - timedelta(hours=1), end=NOW, price=pytest.approx(0.08))]

def _fixed(n: int, spot: list[float]) -> list[SlotInput]:
    inputs = [SlotInput(start=NOW + i * SLOT, pv_w=0.0, load_w=500.0, price=0.30, feed_in=0.08) for i in range(n)]
    market = [PricePoint(start=NOW + i * SLOT, end=NOW + (i + 1) * SLOT, price=price) for i, price in enumerate(spot)]
    return with_grid_signal(inputs, market, 1.0)


def test_grid_signal_is_the_deviation_from_the_mean() -> None:
    """Weighted deviation of each slot's exchange price from the horizon's mean; slots without one stay neutral."""
    inputs = [SlotInput(start=NOW + i * SLOT, pv_w=0.0, load_w=0.0, price=0.3, feed_in=0.0) for i in range(3)]
    market = [PricePoint(start=NOW, end=NOW + SLOT, price=0.0), PricePoint(start=NOW + SLOT, end=NOW + 2 * SLOT, price=0.2)]

    result = with_grid_signal(inputs, market, 2.0)

    assert [slot.grid_signal for slot in result] == [pytest.approx(-0.2), pytest.approx(0.2), 0.0]


@pytest.mark.parametrize(
    "spread",
    [
        pytest.param(0.30, id="large-spread"),
        pytest.param(0.02, id="small-spread"),
    ],
)
def test_fixed_tariff_never_charges_for_the_signal_alone(spread: float) -> None:
    """With the same import price all day grid charging only costs losses and wear: costs come first."""
    # 4 h cheap at the exchange, then 8 h dear
    spot = [0.05 if i < 16 else 0.05 + spread for i in range(48)]
    inputs = _fixed(48, spot)

    result = optimize(inputs, BATTERY, Settings(wear_ct_per_kwh=3))

    grid_charge = sum(slot.charge_w for slot in result.slots[:16]) * 0.25
    assert grid_charge < 100
    # The costs shown are those of the real price
    assert result.cost == pytest.approx(sum(s.price * s.import_w - s.feed_in * s.export_w for s in result.slots) * 0.25 / 1000, abs=1e-6)


def _client(tmp_path: Path) -> TestClient:
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    return TestClient(app)


def test_only_its_own_endpoint_allows_energy_charts(tmp_path: Path) -> None:
    """Saving the tariff keeps the user's decision; an unknown zone is refused."""
    client = _client(tmp_path)

    assert client.put("/api/v1/config/tariff/energy-charts", json={"zone": "DE-LU"}).json()["energy_charts_zone"] == "DE-LU"
    saved = client.put("/api/v1/config/tariff", json={"fixed_price_ct": 30, "energy_charts_zone": None}).json()
    assert saved["energy_charts_zone"] == "DE-LU"
    assert client.put("/api/v1/config/tariff", json={"fixed_price_ct": 30, "energy_charts_zone": "AT"}).json()["energy_charts_zone"] == "DE-LU"
    assert client.put("/api/v1/config/tariff/energy-charts", json={"zone": "XX"}).status_code == 422
    assert client.put("/api/v1/config/tariff/energy-charts", json={"zone": None}).json()["energy_charts_zone"] is None


def test_plan_response_gives_the_exchange_price_within_the_plan() -> None:
    """The exchange price is shown with the plan's slots, nothing before or after them."""
    inputs = _fixed(4, [0.1] * 4)
    result = optimize(inputs, BATTERY, Settings())
    points = [PricePoint(start=NOW + i * SLOT, end=NOW + (i + 1) * SLOT, price=0.1, estimated=i > 3) for i in range(-2, 8)]

    response = plan_response(PlanResult(plan=result, exchange=points), SunflowConfig())

    assert [(p["start"], p["estimated"]) for p in response["exchange"]] == [(NOW + i * SLOT, False) for i in range(4)]


class _Snapshots:
    async def get(self, fresh: bool = False) -> Snapshot:
        return Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None)


async def _berlin(name: str, **_: object) -> dict[str, str]:
    return {"time_zone": "Europe/Berlin"}


@pytest.mark.parametrize(
    ("zone", "status"),
    [
        pytest.param("DE-LU", 200, id="energy-charts"),
        pytest.param(None, 404, id="no-source"),
    ],
)
def test_exchange_price_preview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, zone: str | None, status: int) -> None:
    """The settings preview gets the exchange price as the plan uses it, with its source; 404 without one."""
    ahead = [PricePoint(start=NOW, end=NOW + timedelta(hours=1), price=0.08)]

    async def prices(zone: str, start: datetime, tz: object, weather: object = None) -> plan.Exchange:
        return plan.Exchange(points=ahead, attribution={"source": energy_charts.SOURCE, "zone": zone})

    monkeypatch.setattr(plan, "energy_charts_prices", prices)
    client = _client(tmp_path)
    client.app.state.snapshots = _Snapshots()
    client.app.state.ha = SimpleNamespace(command=_berlin)
    client.put("/api/v1/config/tariff/energy-charts", json={"zone": zone})

    response = client.get("/api/v1/tariff/exchange")

    assert response.status_code == status
    assert response.json().get("attribution", {}).get("zone") == zone
