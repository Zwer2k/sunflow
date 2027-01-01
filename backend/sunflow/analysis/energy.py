"""Energy balance of the site from energy counters (kWh) in Home Assistant's statistics.

Counters are exact where integrated power means miss short peaks. Grid and load
come from the device chosen under "Messquellen"; on "automatic" the grid counters
of the energy dashboard win, then a dedicated meter, then an inverter.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
import math
import re
from typing import Any

from sunflow.config.models import SunflowConfig
from sunflow.devices.discovery import Snapshot
from sunflow.devices.resolver import preview
from sunflow.devices.site import added_plants, device_parameters, house_load_device, measurement_device
from sunflow.ha import HAClient

# Balance keys that belong to one measured quantity: only its device counts
QUANTITY_KEYS = {"grid_import": "grid", "grid_export": "grid", "load": "load"}

# Profile role -> balance key
ENERGY_ROLES = {
    "pv_energy": "pv",
    "load_energy": "load",
    "grid_import_energy": "grid_import",
    "grid_export_energy": "grid_export",
    "battery_charge_energy": "battery_charge",
    "battery_discharge_energy": "battery_discharge",
}
FIVE_MINUTE_LIMIT = timedelta(days=10)
# The integration's energy sensor per PV string, counted by Sunflow from the measured power
STRING_ENERGY = re.compile(r"_string_(?P<string>[^:]+:\d+)_energy$")


@dataclass(kw_only=True)
class EnergySources:
    """Statistics per balance key and where they come from."""

    statistics: dict[str, list[str]] = field(default_factory=dict)
    origin: dict[str, str] = field(default_factory=dict)  # "devices" or "energy_dashboard"
    # Inverters with AC and DC counters: name -> (AC statistic, DC statistic)
    inverters: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Battery SoC statistics with their capacity (Wh), for the change of the stored energy
    battery_soc: list[tuple[str, float]] = field(default_factory=list)
    # Grid counters of the device whose load counter is used, while the grid comes from the
    # energy dashboard: their difference is between the meters, not a loss
    meter_grid: dict[str, list[str]] = field(default_factory=dict)


def _dashboard_statistics(prefs: dict[str, Any] | None) -> dict[str, list[str]]:
    """Grid, solar and battery statistics configured in the energy dashboard."""
    found: dict[str, list[str]] = {}

    def add(key: str, statistic: str | None) -> None:
        if statistic:
            found.setdefault(key, []).append(statistic)

    for source in (prefs or {}).get("energy_sources", []):
        kind = source.get("type")
        if kind == "grid":
            # Older format with flow lists, newer with the statistics on the source
            for flow in source.get("flow_from", []):
                add("grid_import", flow.get("stat_energy_from"))
            for flow in source.get("flow_to", []):
                add("grid_export", flow.get("stat_energy_to"))
            add("grid_import", source.get("stat_energy_from"))
            add("grid_export", source.get("stat_energy_to"))
        elif kind == "solar":
            add("pv", source.get("stat_energy_from"))
        elif kind == "battery":
            add("battery_discharge", source.get("stat_energy_from"))
            add("battery_charge", source.get("stat_energy_to"))
    return found


def _string_counters(snapshot: Snapshot) -> dict[str, list[str]]:
    """Sunflow's own energy sensors of the PV strings, by device id."""
    found: dict[str, list[str]] = {}
    for entity in snapshot.entities:
        if entity.get("platform") == "sunflow_ems" and (match := STRING_ENERGY.search(entity.get("unique_id") or "")):
            found.setdefault(match["string"].partition(":")[0], []).append(entity["entity_id"])
    return found


def energy_sources(config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot) -> EnergySources:
    """Pick the counters for every balance key."""
    devices: dict[str, list[str]] = {}
    sources = EnergySources()
    chosen = {
        "grid": measurement_device(config, profiles, "grid", snapshot),
        "load": house_load_device(config, profiles, snapshot),
    }
    # Plants the user adds to the house load whose energy its counter does not hold
    load = chosen["load"]
    missed = [
        plant for plant in added_plants(config, profiles, load)[0]
        if load is not None and ((link := config.measured_by.get(plant.id)) is None or link.device_id != load.id)
    ]
    fed: dict[str, list[str]] = {}
    # Plants whose yield the counter of the device measuring them already contains
    counted = {
        device_id
        for device_id, link in config.measured_by.items()
        if link.role == "pv_ext_power"
        and (meter := config.device(link.device_id)) is not None
        and profiles[meter.profile]["roles"].get("pv_energy", {}).get("includes_pv_ext")
    }
    string_counters = _string_counters(snapshot)
    for device in config.devices:
        profile = profiles[device.profile]
        roles = {
            r.role: r
            for r in preview(
                profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()}
            )
        }
        # Without a yield counter of its own: its strings as Sunflow counts them from the power
        yields = (
            [roles["pv_energy"].entity_id] if "pv_energy" in roles and roles["pv_energy"].entity_id
            else string_counters.get(device.id, []) if "pv" in profile["capabilities"]
            else []
        )
        # A hybrid's counters tell its PV, not what it feeds in
        fed[device.id] = [] if "battery" in profile["capabilities"] else yields
        for role, key in ENERGY_ROLES.items():
            quantity = QUANTITY_KEYS.get(key)
            if quantity and (chosen[quantity] is None or chosen[quantity].id != device.id):
                continue
            if key == "pv" and device.id in counted:
                continue
            if key == "pv" and yields:
                devices.setdefault(key, []).extend(yields)
            elif role in roles and roles[role].entity_id:
                devices.setdefault(key, []).append(roles[role].entity_id)
        soc = roles.get("battery_soc")
        if soc and soc.entity_id:
            params = device_parameters(profile, device, snapshot, config.battery_modules.get(device.id))
            if capacity := {p["name"]: p["effective"] for p in params}.get("capacity_wh"):
                sources.battery_soc.append((soc.entity_id, capacity))
        ac, dc = roles.get("pv_energy"), roles.get("pv_dc_energy")
        if ac and dc and ac.entity_id and dc.entity_id:
            sources.inverters[device.name] = (ac.entity_id, dc.entity_id)
    if "load" in devices:
        if all(fed[plant.id] for plant in missed):
            devices["load"] += [counter for plant in missed for counter in fed[plant.id]]
        else:
            # Not every plant is counted: the balance knows the consumption better
            del devices["load"]
    dashboard = _dashboard_statistics(snapshot.energy_prefs)
    for key in ENERGY_ROLES.values():
        # On automatic the energy dashboard's grid (usually the utility meter) is the reference
        prefer_dashboard = QUANTITY_KEYS.get(key) == "grid" and "grid" not in config.measurement_sources
        first, second = (dashboard, devices) if prefer_dashboard else (devices, dashboard)
        if key in first:
            sources.statistics[key] = first[key]
            sources.origin[key] = "energy_dashboard" if first is dashboard else "devices"
        elif key in second:
            sources.statistics[key] = second[key]
            sources.origin[key] = "energy_dashboard" if second is dashboard else "devices"
    load_device, grid_device = chosen["load"], chosen["grid"]
    if (
        sources.origin.get("grid_import") == "energy_dashboard"
        and "load" in sources.statistics
        and load_device is not None
        and grid_device is not None
        and load_device.id == grid_device.id
        and "grid_import" in devices
    ):
        sources.meter_grid = {key: devices[key] for key in ("grid_import", "grid_export") if key in devices}
    return sources


async def fetch_changes(client: HAClient, statistic_ids: list[str], start: datetime, end: datetime) -> dict[str, float]:
    """Energy (Wh) counted by each statistic between start and end."""
    if not statistic_ids:
        return {}
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=start.isoformat(),
        end_time=end.isoformat(),
        statistic_ids=sorted(set(statistic_ids)),
        period="5minute" if end - start <= FIVE_MINUTE_LIMIT else "hour",
        types=["change"],
        units={"energy": "Wh"},
    )
    return {
        statistic: sum(row["change"] for row in rows if row.get("change") is not None)
        for statistic, rows in result.items()
        if any(row.get("change") is not None for row in rows)
    }


async def fetch_stored_change(
    client: HAClient, batteries: list[tuple[str, float]], start: datetime, end: datetime
) -> float | None:
    """Change of the energy stored in all batteries (Wh) from the first and last SoC mean."""
    if not batteries:
        return None
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=start.isoformat(),
        end_time=end.isoformat(),
        statistic_ids=sorted({soc for soc, _ in batteries}),
        period="5minute" if end - start <= FIVE_MINUTE_LIMIT else "hour",
        types=["mean"],
    )
    change = 0.0
    for soc, capacity in batteries:
        means = [row["mean"] for row in result.get(soc, []) if row.get("mean") is not None]
        if len(means) < 2:
            return None
        change += capacity * (means[-1] - means[0]) / 100
    return change


def ratio(numerator: float | None, denominator: float | None) -> float | None:
    """numerator / denominator, None when undefined."""
    if numerator is None or not denominator:
        return None
    return numerator / denominator


async def energy_balance(client: HAClient, sources: EnergySources, start: datetime, end: datetime) -> dict[str, Any]:
    """Totals (Wh), autarky, self-consumption and inverter efficiencies for a period."""
    ids = [s for statistics in sources.statistics.values() for s in statistics]
    ids += [s for pair in sources.inverters.values() for s in pair]
    ids += [s for statistics in sources.meter_grid.values() for s in statistics]
    changes = await fetch_changes(client, ids, start, end)
    totals: dict[str, float | None] = {}
    for key in ENERGY_ROLES.values():
        values = [changes[s] for s in sources.statistics.get(key, []) if s in changes]
        totals[key] = sum(values) if values else None
    consumption, consumption_origin = totals["load"], "counter"
    rest = None
    if totals["grid_import"] is not None and totals["pv"] is not None:
        # What is left in the balance: the house plus the losses of inverter and battery
        # (PV and battery counters count on the DC side, standby is drawn around the clock)
        rest = (
            totals["pv"]
            + totals["grid_import"]
            - (totals["grid_export"] or 0)
            + (totals["battery_discharge"] or 0)
            - (totals["battery_charge"] or 0)
        )
    if consumption is None and rest is not None:
        # Without a consumption counter the house takes what is left in the balance
        consumption, consumption_origin = rest, "balance"
    losses = rest - consumption if rest is not None and consumption_origin == "counter" and consumption is not None else None
    meter_difference = None
    if losses is not None and (meter_import := sources.meter_grid.get("grid_import")) and all(s in changes for s in meter_import):
        meter_export = [s for s in sources.meter_grid.get("grid_export", []) if s in changes]
        meter_net = sum(changes[s] for s in meter_import) - sum(changes[s] for s in meter_export)
        meter_difference = totals["grid_import"] - (totals["grid_export"] or 0) - meter_net
    stored = None
    if losses is not None and totals["battery_charge"] is not None:
        stored = await fetch_stored_change(client, sources.battery_soc, start, end)
    split = None
    if losses is not None:
        conversion = losses - (meter_difference or 0)
        # Charged but neither discharged nor still stored: drawn by BMS and converters of the battery
        battery = (
            totals["battery_charge"] - (totals["battery_discharge"] or 0) - stored
            if stored is not None and totals["battery_charge"] is not None
            else None
        )
        split = {
            # A negative rest is measuring noise (counters in 0.1 kWh steps, SoC in 1 %)
            "conversion": max(conversion, 0.0),
            "battery": max(battery, 0.0) if battery is not None else None,
            # Positive: the utility meter counts more grid energy than the device's meter
            "meter_difference": meter_difference,
        }
    autarky = ratio(totals["grid_import"], consumption)
    self_consumption = ratio(totals["grid_export"], totals["pv"])
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "totals": totals,
        "origin": sources.origin,
        "consumption": consumption,
        "consumption_origin": consumption_origin if consumption is not None else None,
        # Only measurable with a consumption counter: conversion plus the battery's own draw
        "losses": split["conversion"] + (split["battery"] or 0) if split is not None else None,
        "loss_split": split,
        # Energy in the batteries at the end minus at the start, from the SoC
        "battery_stored_change": stored,
        "autarky": min(max(1 - autarky, 0), 1) if autarky is not None else None,
        "self_consumption": min(max(1 - self_consumption, 0), 1) if self_consumption is not None else None,
        "battery_ratio": ratio(totals["battery_discharge"], totals["battery_charge"]),
        "inverters": [
            {
                "name": name,
                "ac_wh": changes.get(ac),
                "dc_wh": changes.get(dc),
                "efficiency": ratio(changes.get(ac), changes.get(dc)),
            }
            for name, (ac, dc) in sources.inverters.items()
        ],
    }


@dataclass(frozen=True, kw_only=True)
class BatteryCounters:
    """Statistics needed for a battery's daily efficiency."""

    device_id: str
    name: str
    charge: str
    discharge: str
    soc: str
    capacity_wh: float


def battery_counters(
    config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot, need_capacity: bool = True
) -> list[BatteryCounters]:
    """Batteries with charge and discharge counters, SoC and capacity (0 where unknown and not needed)."""
    result = []
    for device in config.devices:
        profile = profiles[device.profile]
        roles = {
            r.role: r
            for r in preview(
                profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()}
            )
        }
        ids = [roles[r].entity_id if r in roles else None for r in ("battery_charge_energy", "battery_discharge_energy", "battery_soc")]
        params = device_parameters(profile, device, snapshot, config.battery_modules.get(device.id))
        capacity = {p["name"]: p["effective"] for p in params}.get("capacity_wh")
        if all(ids) and (capacity or not need_capacity):
            result.append(
                BatteryCounters(
                    device_id=device.id, name=device.name, charge=ids[0], discharge=ids[1], soc=ids[2], capacity_wh=capacity or 0.0
                )
            )
    return result


# Days with less energy through the device give only measurement noise
MIN_BATTERY_CYCLE = 0.2
MIN_INVERTER_WH = 500


def _windowed(
    dates: list[date],
    complete: Callable[[date], bool],
    value_of: Callable[[list[date]], float | None],
    energy_of: Callable[[list[date]], float],
) -> list[dict[str, Any]]:
    """One point per day; days with too little energy are merged with the following ones.

    In winter single days often stay below the minimum; together they still give a
    value. A day with gaps in the statistics ends the window, its days stay empty.
    """
    points: list[dict[str, Any]] = []
    window: list[date] = []

    def empty(days: list[date]) -> None:
        points.extend({"date": day.isoformat(), "days": 1, "value": None, "energy_wh": None} for day in days)

    for day in dates:
        if not complete(day):
            empty([*window, day])
            window = []
            continue
        window.append(day)
        if (value := value_of(window)) is not None:
            points.append({"date": window[0].isoformat(), "days": len(window), "value": value, "energy_wh": energy_of(window)})
            window = []
    empty(window)
    return points


async def efficiency_history(
    client: HAClient,
    batteries: list[BatteryCounters],
    inverters: dict[str, tuple[str, str]],
    days: int,
    tz: tzinfo,
) -> list[dict[str, Any]]:
    """Daily efficiency per battery (round trip, SoC corrected) and per inverter (AC / DC).

    An inverter's `mismatch` tells that over the whole period more came out than went in: its
    two counters do not fit together and the values are no efficiency.
    """
    end = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    # One hour before for the SoC around the first midnight
    query_start = start - timedelta(hours=1)
    ids = [s for b in batteries for s in (b.charge, b.discharge, b.soc)] + [s for pair in inverters.values() for s in pair]
    if not ids:
        return []
    result = await client.command(
        "recorder/statistics_during_period",
        start_time=query_start.isoformat(),
        # One hour more for the SoC at the end of the last day
        end_time=(end + timedelta(hours=1)).isoformat(),
        statistic_ids=sorted(set(ids)),
        period="hour",
        types=["change", "mean"],
        units={"energy": "Wh"},
    )

    def hours_in(day: date) -> int:
        """23, 24 or 25 hours, depending on daylight saving time changes."""
        midnight = datetime(day.year, day.month, day.day, tzinfo=tz)
        following = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        return round((following.astimezone(UTC) - midnight.astimezone(UTC)).total_seconds() / 3600)

    def per_day(statistic: str) -> dict[date, float]:
        """Daily totals of days without gaps (an hour without statistics would miss energy)."""
        totals: dict[date, float] = {}
        hours: dict[date, int] = {}
        for row in result.get(statistic, []):
            if row.get("change") is not None:
                day = datetime.fromtimestamp(row["start"] / 1000, tz).date()
                totals[day] = totals.get(day, 0.0) + row["change"]
                hours[day] = hours.get(day, 0) + 1
        return {day: total for day, total in totals.items() if hours[day] >= hours_in(day)}

    def soc_at_midnight(statistic: str) -> dict[date, float]:
        """SoC at each local midnight from the means of the hour before and after it."""
        means = {
            datetime.fromtimestamp(row["start"] / 1000, tz): row["mean"]
            for row in result.get(statistic, [])
            if row.get("mean") is not None
        }
        values = {}
        for moment, after in means.items():
            if moment.hour == 0 and (before := means.get(moment - timedelta(hours=1))) is not None:
                values[moment.date()] = (before + after) / 2
        return values

    dates = [(start + timedelta(days=i)).date() for i in range(days)]
    series = []
    for battery in batteries:
        charged, discharged, soc = per_day(battery.charge), per_day(battery.discharge), soc_at_midnight(battery.soc)

        def battery_value(window: list[date]) -> float | None:
            c = sum(charged[day] for day in window)
            d = sum(discharged[day] for day in window)
            begin, finish = soc.get(window[0]), soc.get(window[-1] + timedelta(days=1))
            if c < MIN_BATTERY_CYCLE * battery.capacity_wh or begin is None or finish is None:
                return None
            stored = battery.capacity_wh * (finish - begin) / 100
            root = stored * stored + 4 * c * d
            eta = (stored + math.sqrt(root)) / (2 * c) if root >= 0 else None
            return eta * eta if eta else None

        points = _windowed(
            dates,
            # A window starts only at a midnight with known SoC
            lambda day: day in charged and day in discharged and day in soc,
            battery_value,
            lambda window: sum(charged[day] for day in window),
        )
        series.append({"name": battery.name, "kind": "battery", "points": points})
    for name, (ac_id, dc_id) in inverters.items():
        ac, dc = per_day(ac_id), per_day(dc_id)

        def inverter_value(window: list[date]) -> float | None:
            a, d = sum(ac[day] for day in window), sum(dc[day] for day in window)
            return a / d if d >= MIN_INVERTER_WH else None

        points = _windowed(
            dates, lambda day: day in ac and day in dc, inverter_value, lambda window: sum(dc[day] for day in window)
        )
        measured = [p for p in points if p["value"] is not None]
        # Single days may exceed 100 % by noise, the whole period cannot
        mismatch = sum(p["value"] * p["energy_wh"] for p in measured) > sum(p["energy_wh"] for p in measured)
        series.append({"name": name, "kind": "inverter", "points": points, "mismatch": mismatch})
    return series
