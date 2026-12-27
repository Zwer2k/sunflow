"""Electricity costs per day from the energy counters and the price history.

Per hour: import x price, export x feed-in rate, and what the whole consumption
would have cost from the grid (no PV, no battery). The difference is what PV and
battery saved that day. With battery counters also the cost with PV but without the battery.
"""

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
import logging
from typing import Any

from sunflow.devices.state_history import state_means
from sunflow.ha import HAClient, HAError

from .energy import EnergySources

_LOGGER = logging.getLogger(__name__)

HOUR_MS = 3_600_000
HOUR = timedelta(hours=1)
# Hours without any price (Home Assistant down) keep the one before; a longer gap has no price
BRIDGE = timedelta(hours=3)


@dataclass(frozen=True, kw_only=True)
class PriceSource:
    """Where the import price of past hours comes from, and how it becomes €/kWh as paid.

    convert: unit factor and, for an exchange price, surcharges and VAT, as in the plan.
    recorded: Sunflow's own prices per hour (shadow recording), for hours Home Assistant has none of.
    """

    entity_id: str | None
    fixed: float | None
    convert: Callable[[float], float] = lambda price: price
    recorded: dict[datetime, float] = field(default_factory=dict)
    # What a time-variable grid fee adds to the tariff's price in an hour (€/kWh); the recording holds it already
    extra: Callable[[datetime], float] = lambda hour: 0.0


def _hour(row: dict[str, Any]) -> datetime:
    return datetime.fromtimestamp(row["start"] / 1000, UTC)


async def hourly_changes(
    client: HAClient, sources: EnergySources, keys: tuple[str, ...], start: datetime, end: datetime
) -> dict[str, dict[datetime, float]]:
    """Energy (Wh) per hour and balance key, summed over the key's statistics."""
    ids = [s for key in keys for s in sources.statistics.get(key, [])]
    per_hour: dict[str, dict[datetime, float]] = {key: {} for key in keys}
    if not ids:
        return per_hour
    energy = await client.command(
        "recorder/statistics_during_period",
        start_time=start.isoformat(),
        end_time=end.isoformat(),
        statistic_ids=sorted(set(ids)),
        period="hour",
        types=["change"],
        units={"energy": "Wh"},
    )
    for key in keys:
        for statistic in sources.statistics.get(key, []):
            for row in energy.get(statistic, []):
                if row.get("change") is not None:
                    hour = _hour(row)
                    per_hour[key][hour] = per_hour[key].get(hour, 0.0) + row["change"]
    return per_hour


async def hourly_prices(client: HAClient, source: PriceSource, start: datetime, end: datetime) -> Callable[[datetime], float | None]:
    """The import price (€/kWh) of an hour: the sensor's statistics, its state history, Sunflow's recording.

    A sensor's long-term statistics can end while its states go on (e.g. attributes above 16 KB
    leave the unit unknown to the recorder): the states and then the own recording fill in.
    """
    prices: dict[datetime, float] = {}
    if source.entity_id:
        # Price sensors are "total" or "measurement"; the hourly state is the price at the end
        result = await client.command(
            "recorder/statistics_during_period",
            start_time=(start - timedelta(days=1)).isoformat(),
            end_time=end.isoformat(),
            statistic_ids=[source.entity_id],
            period="hour",
            types=["state", "mean"],
        )
        for row in result.get(source.entity_id, []):
            value = row.get("mean") if row.get("mean") is not None else row.get("state")
            if value is not None:
                prices[_hour(row)] = source.convert(value) + source.extra(_hour(row))
        hours = _hours(start.astimezone(UTC), end)
        if missing := [h for h in hours if h not in prices]:
            try:
                for moment, value in await state_means(client, source.entity_id, missing[0], end, HOUR):
                    if value is not None:
                        prices.setdefault(moment, source.convert(value) + source.extra(moment))
            except HAError as err:
                _LOGGER.warning("State history of the price %s unavailable, using Sunflow's recording: %s", source.entity_id, err)
    for hour, value in source.recorded.items():
        prices.setdefault(hour, value)
    known = sorted(prices)

    def price_at(hour: datetime) -> float | None:
        if source.fixed is not None and not prices:
            return source.fixed + source.extra(hour)
        index = bisect_right(known, hour)
        if not index or hour - known[index - 1] > BRIDGE:
            return None
        return prices[known[index - 1]]

    return price_at


# Counters the consumption is calculated from when it has none of its own
BATTERY_KEYS = ("battery_charge", "battery_discharge")
BALANCE_KEYS = ("pv", *BATTERY_KEYS)


def balance_load(per_hour: dict[str, dict[datetime, float]]) -> dict[datetime, float]:
    """The house per hour from PV, grid and battery counters: hours with PV and grid only.

    Includes the losses of inverter and battery, like the energy balance without a load counter.
    """
    hours = set(per_hour.get("pv", {})) & set(per_hour["grid_import"])
    return {
        hour: max(
            per_hour["pv"][hour]
            + per_hour["grid_import"][hour]
            - per_hour["grid_export"].get(hour, 0.0)
            + per_hour.get("battery_discharge", {}).get(hour, 0.0)
            - per_hour.get("battery_charge", {}).get(hour, 0.0),
            0.0,
        )
        for hour in hours
    }


def grid_without_battery(grid_import: float, grid_export: float, charge: float, discharge: float) -> tuple[float, float]:
    """Import and export of an hour had the battery been idle: what it gave comes from the grid, what it took is left over.

    Import and export within the same hour (changing clouds) stay, so an idle battery changes nothing.
    """
    net = grid_import - grid_export + discharge - charge
    both = min(grid_import, grid_export)
    return both + max(net, 0.0), both + max(-net, 0.0)


def _hours(start: datetime, end: datetime) -> list[datetime]:
    first = start.replace(minute=0, second=0, microsecond=0)
    return [first + i * HOUR for i in range(int((end - first) / HOUR))]


async def cost_history(
    client: HAClient,
    sources: EnergySources,
    prices: PriceSource,
    feed_in: float,
    days: int,
    tz: tzinfo,
) -> list[dict[str, Any]]:
    """Daily import cost, export revenue, net cost and the cost without battery and without PV and battery (€)."""
    end = datetime.now(tz).replace(minute=0, second=0, microsecond=0)
    start = (end - timedelta(days=days)).replace(hour=0)
    # Without a consumption counter the house takes what is left in the balance, as in the energy balance
    keys = ("grid_import", "grid_export", "load", *(BATTERY_KEYS if sources.statistics.get("load") else BALANCE_KEYS))
    ids = [s for key in keys for s in sources.statistics.get(key, [])]
    if not ids or (prices.entity_id is None and prices.fixed is None):
        return []
    per_hour = await hourly_changes(client, sources, keys, start, end)
    if not per_hour["load"]:
        per_hour["load"] = balance_load(per_hour)
    price_at = await hourly_prices(client, prices, start, end)

    daily: dict[date, dict[str, float]] = {}
    for hour in sorted(set(per_hour["grid_import"]) | set(per_hour["grid_export"])):
        day = hour.astimezone(tz).date()
        entry = daily.setdefault(day, {"import": 0.0, "export": 0.0, "without": 0.0, "no_battery": 0.0, "hours": 0, "unpriced": 0})
        price = price_at(hour)
        if price is None:
            entry["unpriced"] += 1
            continue
        entry["import"] += per_hour["grid_import"].get(hour, 0.0) / 1000 * price
        entry["export"] += per_hour["grid_export"].get(hour, 0.0) / 1000 * feed_in
        # Without PV and battery the whole consumption would come from the grid
        entry["without"] += per_hour["load"].get(hour, 0.0) / 1000 * price
        bought, sold = grid_without_battery(*(per_hour[key].get(hour, 0.0) for key in ("grid_import", "grid_export", *BATTERY_KEYS)))
        entry["no_battery"] += bought / 1000 * price - sold / 1000 * feed_in
        entry["hours"] += 1
    has_load = bool(per_hour["load"])
    has_battery = all(per_hour[key] for key in BATTERY_KEYS)
    return [
        {
            "date": day.isoformat(),
            "import_cost": entry["import"],
            "export_revenue": entry["export"],
            "net_cost": entry["import"] - entry["export"],
            "without_pv_cost": entry["without"] if has_load else None,
            "without_battery_cost": entry["no_battery"] if has_battery else None,
            "savings": entry["without"] - (entry["import"] - entry["export"]) if has_load else None,
            "complete": entry["hours"] >= 23,
            # Hours with energy but no price anywhere: left out, not priced with an old value
            "unpriced_hours": entry["unpriced"],
        }
        for day, entry in sorted(daily.items())
    ]
