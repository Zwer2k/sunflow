"""Tests for the daily electricity costs."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sunflow.analysis.costs import PriceSource, cost_history, grid_without_battery
from sunflow.analysis.energy import EnergySources
from sunflow.planning.sources import price_converter

BERLIN = ZoneInfo("Europe/Berlin")
YESTERDAY = (datetime.now(BERLIN) - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
HOURS = [(YESTERDAY + timedelta(hours=h)).astimezone(UTC) for h in range(24)]
SOURCES = EnergySources(statistics={"grid_import": ["sensor.import"], "grid_export": ["sensor.export"], "load": ["sensor.load"]})


class Client:
    """Home Assistant with 4 kWh import, 2 kWh export and 10 kWh load yesterday, and the given price records."""

    def __init__(self, statistics: list[datetime], states: list[datetime], price: float) -> None:
        self.statistics, self.states, self.price = statistics, states, price

    async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
        if msg_type == "history/history_during_period":
            return {"sensor.price": [{"s": str(self.price), "lu": h.timestamp()} for h in self.states]}
        if data["statistic_ids"] == ["sensor.price"]:
            return {"sensor.price": [{"start": h.timestamp() * 1000, "mean": self.price} for h in self.statistics]}
        return {
            f"sensor.{key}": [{"start": h.timestamp() * 1000, "change": wh / 24} for h in HOURS]
            for key, wh in (("import", 4000), ("export", 2000), ("load", 10000))
        }


async def test_daily_costs_and_savings() -> None:
    """Yesterday: 4 kWh import at 30 ct, 2 kWh export at 8 ct, 10 kWh consumption."""
    prices = PriceSource(entity_id="sensor.price", fixed=None)

    (day,) = await cost_history(Client(HOURS, [], 0.30), SOURCES, prices, 0.08, 2, BERLIN)

    assert day["import_cost"] == pytest.approx(1.20)
    assert day["export_revenue"] == pytest.approx(0.16)
    assert day["net_cost"] == pytest.approx(1.04)
    assert day["without_pv_cost"] == pytest.approx(3.00)
    assert day["savings"] == pytest.approx(1.96)
    # No battery counters
    assert day["without_battery_cost"] is None
    assert (day["complete"], day["unpriced_hours"]) == (True, 0)


@pytest.mark.parametrize(
    ("prices", "statistics", "import_cost"),
    [
        # The price sensor's history holds the tariff's price alone: the grid fee of each hour comes on top
        pytest.param(PriceSource(entity_id="sensor.price", fixed=None, extra=lambda hour: 0.05), HOURS, 4 * 0.35, id="on-the-sensors-history"),
        # Sunflow's own recording is the price planned with, which held the fee already
        pytest.param(PriceSource(entity_id="sensor.price", fixed=None, recorded=dict.fromkeys(HOURS, 0.30), extra=lambda hour: 0.05), [], 4 * 0.30, id="not-twice-on-the-recording"),
        pytest.param(PriceSource(entity_id=None, fixed=0.30, extra=lambda hour: 0.05), [], 4 * 0.35, id="on-a-fixed-price"),
    ],
)
async def test_a_variable_grid_fee_counts_in_the_costs(prices: PriceSource, statistics: list[datetime], import_cost: float) -> None:
    """What the grid fee adds in an hour is part of that hour's price, once."""
    (day,) = await cost_history(Client(statistics, [], 0.30), SOURCES, prices, 0.08, 2, BERLIN)

    assert day["import_cost"] == pytest.approx(import_cost)


@pytest.mark.parametrize(
    ("statistics", "states", "recorded", "import_cost", "unpriced"),
    [
        # The recorder stopped the statistics (attributes above 16 KB): the states go on
        pytest.param(HOURS[:6], HOURS[6:], {}, 1.20, 0, id="states-after-the-statistics"),
        # States purged as well: Sunflow's own recording of the planned price
        pytest.param(HOURS[:6], [], {h: 0.30 for h in HOURS[6:]}, 1.20, 0, id="own-recording"),
        # Nothing for 18 hours: the price carries over 3 of them, the other 15 are left out
        pytest.param(HOURS[:6], [], {}, 4 / 24 * 9 * 0.30, 15, id="no-price-anywhere"),
        # Home Assistant down for two hours: the price before carries over
        pytest.param([*HOURS[:10], *HOURS[12:]], [], {}, 1.20, 0, id="short-gap-bridged"),
    ],
)
async def test_price_of_hours_without_statistics(
    statistics: list[datetime], states: list[datetime], recorded: dict[datetime, float], import_cost: float, unpriced: int
) -> None:
    """Statistics first, then the state history, then Sunflow's recording; never a stale price for long."""
    prices = PriceSource(entity_id="sensor.price", fixed=None, recorded=recorded)

    (day,) = await cost_history(Client(statistics, states, 0.30), SOURCES, prices, 0.08, 2, BERLIN)

    assert (round(day["import_cost"], 6), day["unpriced_hours"]) == (round(import_cost, 6), unpriced)


@pytest.mark.parametrize(
    ("unit", "platform", "attributes", "expected"),
    [
        pytest.param("€/kWh", "octopus_germany", {}, 0.30, id="final-price"),
        pytest.param("ct/kWh", "octopus_germany", {}, 0.003, id="cent"),
        # EPEX Spot's "Market Price": surcharges and VAT as in the plan
        pytest.param(
            "€/kWh", "epex_spot", {"data": [{"start_time": "2026-11-28T00:00:00+00:00"}], "price_per_kwh": 0.30},
            (0.30 + 0.20) * 1.19, id="exchange-price",
        ),
    ],
)
def test_recorded_price_as_paid(unit: str, platform: str, attributes: dict[str, Any], expected: float) -> None:
    """The sensor's records are converted like the plan's prices: unit, and surcharges for a pure exchange price."""
    state = {"state": "0.30", "attributes": {"unit_of_measurement": unit, **attributes}}

    convert = price_converter(state, {"platform": platform}, 20.0, 19.0)

    assert convert(0.30) == pytest.approx(expected)


async def test_without_pv_from_the_balance_without_a_load_counter() -> None:
    """No consumption counter (e.g. SolarEdge, the profile calculates it): PV + import − export + battery out − in."""
    sources = EnergySources(statistics={
        "grid_import": ["sensor.import"], "grid_export": ["sensor.export"], "pv": ["sensor.pv"],
        "battery_charge": ["sensor.charge"], "battery_discharge": ["sensor.discharge"],
    })

    class Counters(Client):
        async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
            if data.get("statistic_ids") == ["sensor.price"]:
                return await super().command(msg_type, **data)
            return {
                f"sensor.{key}": [{"start": h.timestamp() * 1000, "change": wh / 24} for h in HOURS]
                for key, wh in (("import", 4000), ("export", 2000), ("pv", 9000), ("charge", 3000), ("discharge", 2000))
            }

    (day,) = await cost_history(Counters(HOURS, [], 0.30), sources, PriceSource(entity_id="sensor.price", fixed=None), 0.08, 2, BERLIN)

    # 9 + 4 − 2 + 2 − 3 = 10 kWh in the house at 30 ct
    assert day["without_pv_cost"] == pytest.approx(3.00)
    assert day["savings"] == pytest.approx(1.96)
    # Per hour the battery took more than it gave: 4 − 2 + 2 − 3 = 1 kWh net, on top of the 2 kWh both ways
    assert day["without_battery_cost"] == pytest.approx(3 * 0.30 - 2 * 0.08)


@pytest.mark.parametrize(
    ("grid_import", "grid_export", "charge", "discharge", "expected"),
    [
        pytest.param(500, 200, 0, 0, (500, 200), id="idle-changes-nothing"),
        pytest.param(0, 0, 0, 800, (800, 0), id="house-from-the-battery"),
        pytest.param(0, 100, 900, 0, (0, 1000), id="charged-from-pv"),
        pytest.param(5000, 0, 4500, 0, (500, 0), id="charged-from-the-grid"),
        pytest.param(0, 3000, 0, 3500, (500, 0), id="discharged-into-the-grid"),
    ],
)
def test_grid_without_battery(grid_import: float, grid_export: float, charge: float, discharge: float, expected: tuple[float, float]) -> None:
    """What the grid would have seen in an hour had the battery been idle."""
    assert grid_without_battery(grid_import, grid_export, charge, discharge) == expected
