"""Tests for the energy balance from energy counters."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sunflow.analysis.energy import EnergySources, _dashboard_statistics, energy_balance
from sunflow.devices.profiles import ProfileLibrary

START = datetime(2026, 10, 20, tzinfo=UTC)


class FakeClient:
    """Answers statistics requests with fixed hourly changes per statistic."""

    def __init__(self, changes: dict[str, list[float]], means: dict[str, list[float]] | None = None) -> None:
        self.changes = changes
        self.means = means or {}
        self.requests: list[dict[str, Any]] = []

    async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
        self.requests.append(data)
        if data["types"] == ["mean"]:
            return {s: [{"start": i, "mean": v} for i, v in enumerate(self.means[s])] for s in data["statistic_ids"] if s in self.means}
        return {
            statistic: [{"start": i, "change": v} for i, v in enumerate(values)]
            for statistic, values in self.changes.items()
            if statistic in data["statistic_ids"]
        }


@pytest.mark.parametrize(
    "grid",
    [
        pytest.param(
            {"type": "grid", "flow_from": [{"stat_energy_from": "sensor.import"}], "flow_to": [{"stat_energy_to": "sensor.export"}]},
            id="flow-lists",
        ),
        pytest.param({"type": "grid", "stat_energy_from": "sensor.import", "stat_energy_to": "sensor.export"}, id="flat"),
    ],
)
def test_dashboard_statistics(grid: dict[str, Any]) -> None:
    """Grid, solar and battery statistics are read from both energy dashboard formats."""
    prefs = {
        "energy_sources": [
            grid,
            {"type": "solar", "stat_energy_from": "sensor.pv"},
            {"type": "battery", "stat_energy_from": "sensor.out", "stat_energy_to": "sensor.in"},
        ]
    }

    assert _dashboard_statistics(prefs) == {
        "grid_import": ["sensor.import"],
        "grid_export": ["sensor.export"],
        "pv": ["sensor.pv"],
        "battery_discharge": ["sensor.out"],
        "battery_charge": ["sensor.in"],
    }


async def test_energy_balance_from_counters() -> None:
    """Totals sum the counters; autarky and self-consumption follow from them."""
    sources = EnergySources(
        statistics={
            "pv": ["sensor.pv_a", "sensor.pv_b"],
            "load": ["sensor.load"],
            "grid_import": ["sensor.import"],
            "grid_export": ["sensor.export"],
            "battery_charge": ["sensor.in"],
            "battery_discharge": ["sensor.out"],
        },
        inverters={"Huawei": ("sensor.pv_b", "sensor.dc")},
    )
    client = FakeClient(
        {
            "sensor.pv_a": [6000, 4000],
            "sensor.pv_b": [1800],
            "sensor.dc": [2000],
            "sensor.load": [8000, 4000],
            "sensor.import": [3000],
            "sensor.export": [1180],
            "sensor.in": [5000],
            "sensor.out": [3600],
        }
    )

    balance = await energy_balance(client, sources, START, START + timedelta(days=1))

    assert balance["totals"]["pv"] == 11800
    assert balance["consumption"] == 12000
    assert balance["consumption_origin"] == "counter"
    # 11800 + 3000 - 1180 + 3600 - 5000 in the balance, 12000 measured in the house
    assert balance["losses"] == pytest.approx(220)
    assert balance["autarky"] == pytest.approx(0.75)
    assert balance["self_consumption"] == pytest.approx(0.9)
    assert balance["battery_ratio"] == pytest.approx(0.72)
    assert balance["inverters"] == [{"name": "Huawei", "ac_wh": 1800, "dc_wh": 2000, "efficiency": pytest.approx(0.9)}]
    assert client.requests[0]["types"] == ["change"]


@pytest.mark.parametrize(
    ("soc", "battery", "losses"),
    [
        pytest.param([30, 30.5, 30], 1800, 2302, id="soc-unchanged"),
        pytest.param([30, 34.5], 900, 1402, id="part-of-it-stored"),
        pytest.param([30], None, 502, id="soc-unknown"),
    ],
)
async def test_losses_split_into_conversion_battery_and_meters(soc: list[float], battery: float | None, losses: float) -> None:
    """Charged energy not stored is the battery's own draw; the meters' difference is no loss."""
    sources = EnergySources(
        statistics={
            "pv": ["sensor.pv"],
            "load": ["sensor.load"],
            "grid_import": ["sensor.import"],
            "grid_export": ["sensor.export"],
            "battery_charge": ["sensor.in"],
            "battery_discharge": ["sensor.out"],
        },
        battery_soc=[("sensor.soc", 20000)],
        meter_grid={"grid_import": ["sensor.meter_in"], "grid_export": ["sensor.meter_out"]},
    )
    client = FakeClient(
        {
            "sensor.pv": [4600], "sensor.load": [38200], "sensor.import": [36944], "sensor.export": [82],
            "sensor.in": [2500], "sensor.out": [700], "sensor.meter_in": [35984], "sensor.meter_out": [82],
        },
        {"sensor.soc": soc},
    )

    balance = await energy_balance(client, sources, START, START + timedelta(days=1))

    # 39662 in the balance, 38200 measured in the house, 960 more grid at the utility meter
    assert balance["loss_split"] == {
        "conversion": pytest.approx(502),
        "battery": pytest.approx(battery) if battery is not None else None,
        "meter_difference": pytest.approx(960),
    }
    assert balance["losses"] == pytest.approx(losses)


async def test_energy_balance_without_load_counter() -> None:
    """Without a consumption counter the house is what is left in the balance."""
    sources = EnergySources(statistics={"pv": ["sensor.pv"], "grid_import": ["sensor.import"], "grid_export": ["sensor.export"]})
    client = FakeClient({"sensor.pv": [10000], "sensor.import": [2000], "sensor.export": [4000]})

    balance = await energy_balance(client, sources, START, START + timedelta(days=1))

    assert balance["consumption"] == 8000
    assert balance["consumption_origin"] == "balance"
    assert balance["losses"] is None
    assert balance["battery_ratio"] is None


async def test_battery_efficiency_from_counters() -> None:
    """Charge and discharge counters plus the SoC change give the round trip."""
    from sunflow.analysis.efficiency import estimate_from_counters

    hour = 3_600_000

    class Client:
        async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
            return {
                "sensor.in": [{"start": i * hour, "change": 1000} for i in range(48)],
                "sensor.out": [{"start": i * hour, "change": 720} for i in range(48)],
                "sensor.soc": [{"start": i * hour, "mean": 50} for i in range(48)],
            }

    estimate = await estimate_from_counters(Client(), "sensor.in", "sensor.out", "sensor.soc", 10000)

    assert estimate.source == "counters"
    assert estimate.round_trip == pytest.approx(0.72)
    assert estimate.hours == 48


def test_split_losses_separates_standby() -> None:
    """Days with different throughput separate 85 % conversion per direction and 60 W standby."""
    from sunflow.analysis.efficiency import split_losses

    eta, standby = 0.85, 60.0
    days = []
    for charged in (5000, 12000, 8000, 15000, 3000, 10000, 7000, 14000):
        discharged = charged * 0.6
        days.append((charged, discharged, eta * charged - discharged / eta - standby * 24))

    found_eta, found_standby = split_losses(days)

    assert found_eta == pytest.approx(eta, abs=0.002)
    assert found_standby == pytest.approx(standby, abs=2)


def test_split_losses_ignores_outlier_days() -> None:
    """A day with a SoC jump (calibration) does not move the result."""
    from sunflow.analysis.efficiency import split_losses

    eta, standby = 0.968, 89.0
    days = [(c, 0.9 * c, eta * c - 0.9 * c / eta - standby * 24) for c in range(4000, 16000, 800)]
    found = split_losses([*days, (8000, 7200, 4000)])

    assert found == pytest.approx(split_losses(days), abs=0.002)


def test_daily_balances_fixed_day_start() -> None:
    """Days start at UTC midnight, whatever hour the queried window starts with."""
    from sunflow.analysis.efficiency import DAY_MS, daily_balances

    hour = 3_600_000
    midnight = 1_761_523_200_000  # 2025-10-27 00:00 UTC
    rows = [{"start": midnight - 5 * hour + h * hour, "change": 100.0, "mean": 50.0} for h in range(5 + 48)]

    days = daily_balances(rows, rows, rows, 20000)

    assert len(days) == 1
    assert midnight % DAY_MS == 0


def test_split_losses_needs_enough_varied_days() -> None:
    """Too few days or always the same cycle give no split."""
    from sunflow.analysis.efficiency import split_losses

    assert split_losses([(10000, 6000, -500)] * 3) is None
    assert split_losses([(10000, 6000, -500)] * 10) is None


def _hours_of(day: datetime) -> int:
    """23, 24 or 25: the tests run on any date, also around daylight saving time changes."""
    following = (day + timedelta(days=1)).replace(hour=0)
    return round((following.timestamp() - day.timestamp()) / 3600)


async def test_efficiency_history_per_day() -> None:
    """Daily battery round trip (SoC corrected) and inverter AC/DC; small or incomplete days stay empty."""
    from zoneinfo import ZoneInfo

    from sunflow.analysis.energy import BatteryCounters, efficiency_history

    tz = ZoneInfo("Europe/Berlin")
    end = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [end - timedelta(days=n) for n in (3, 2, 1)]

    def hourly(per_day: list[float], skip: set[tuple[int, int]] = frozenset()) -> list[dict[str, Any]]:
        """Spread daily energy over the hours; skip (day, hour) to simulate a gap."""
        rows = []
        for index, (day, total) in enumerate(zip(days, per_day, strict=True)):
            hours = _hours_of(day)
            for hour in range(hours):
                if (index, hour) not in skip:
                    rows.append({"start": day.timestamp() * 1000 + hour * 3_600_000, "change": total / hours})
        return rows

    soc = [
        {"start": (day + timedelta(hours=h)).timestamp() * 1000, "mean": 50}
        for day in [*days, end]
        for h in (-1, 0)
    ]

    class Client:
        async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
            return {
                # Day 1: 10 kWh in, 7.2 out at unchanged SoC -> 72 %; day 2: only 1 kWh; day 3: a gap
                "in": hourly([10000, 1000, 10000], skip={(2, 17)}),
                "out": hourly([7200, 900, 7200]),
                "soc": soc,
                "ac": hourly([1800, 200, 1800]),
                "dc": hourly([2000, 250, 2000]),
            }

    battery = BatteryCounters(device_id="bat", name="Sofar", charge="in", discharge="out", soc="soc", capacity_wh=20000)
    sofar, huawei = await efficiency_history(Client(), [battery], {"Huawei": ("ac", "dc")}, 3, tz)

    assert sofar["points"][0]["value"] == pytest.approx(0.72)
    # 1 kWh is below 0.2 cycles and the following day has a gap: both stay empty
    assert [p["value"] for p in sofar["points"][1:]] == [None, None]
    assert huawei["points"][0]["value"] == pytest.approx(0.9)
    # 250 Wh DC alone is too little; together with the next day it counts
    assert huawei["points"][1]["days"] == 2
    assert huawei["points"][1]["value"] == pytest.approx(2000 / 2250)


@pytest.mark.parametrize(
    ("ac", "mismatch"),
    [
        pytest.param([1900, 1900, 1900], False, id="losses"),
        pytest.param([2040, 1900, 1900], False, id="single-day-of-noise"),
        pytest.param([1960, 2360, 2060], True, id="more-out-than-in"),
    ],
)
async def test_efficiency_history_tells_counters_that_do_not_fit(ac: list[float], mismatch: bool) -> None:
    """An inverter cannot deliver more than it takes in over the whole period."""
    from zoneinfo import ZoneInfo

    from sunflow.analysis.energy import efficiency_history

    tz = ZoneInfo("Europe/Berlin")
    end = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [end - timedelta(days=n) for n in (3, 2, 1)]

    def hourly(per_day: list[float]) -> list[dict[str, Any]]:
        return [
            {"start": day.timestamp() * 1000 + hour * 3_600_000, "change": total / _hours_of(day)}
            for day, total in zip(days, per_day, strict=True)
            for hour in range(_hours_of(day))
        ]

    class Client:
        async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
            return {"ac": hourly(ac), "dc": hourly([2000, 2000, 2000])}

    (inverter,) = await efficiency_history(Client(), [], {"Huawei": ("ac", "dc")}, 3, tz)

    assert inverter["mismatch"] is mismatch


async def test_efficiency_history_merges_days_with_little_energy() -> None:
    """Winter days below the minimum are combined until there is enough energy for a value."""
    from zoneinfo import ZoneInfo

    from sunflow.analysis.energy import BatteryCounters, efficiency_history

    tz = ZoneInfo("Europe/Berlin")
    end = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [end - timedelta(days=n) for n in (3, 2, 1)]

    def hourly(per_day: list[float]) -> list[dict[str, Any]]:
        return [
            {"start": day.timestamp() * 1000 + hour * 3_600_000, "change": total / _hours_of(day)}
            for day, total in zip(days, per_day, strict=True)
            for hour in range(_hours_of(day))
        ]

    soc = [{"start": (day + timedelta(hours=h)).timestamp() * 1000, "mean": 50} for day in [*days, end] for h in (-1, 0)]

    class Client:
        async def command(self, msg_type: str, **data: Any) -> dict[str, list[dict[str, Any]]]:
            return {"in": hourly([2500, 2500, 1000]), "out": hourly([2000, 2000, 800]), "soc": soc}

    battery = BatteryCounters(device_id="bat", name="Sofar", charge="in", discharge="out", soc="soc", capacity_wh=20000)
    (sofar,) = await efficiency_history(Client(), [battery], {}, 3, tz)

    merged, last = sofar["points"]
    assert merged["date"] == days[0].date().isoformat()
    assert merged["days"] == 2
    assert merged["value"] == pytest.approx(0.8)
    assert merged["energy_wh"] == pytest.approx(5000)
    # Still too little on its own; the window is not closed yet
    assert last["value"] is None


@pytest.mark.parametrize(
    ("measured", "pv"),
    [
        pytest.param(True, ["sensor.sofar_solar_generation_total"], id="carport-behind-the-sofar-counted-once"),
        pytest.param(False, ["sensor.inverter_total_yield", "sensor.sofar_solar_generation_total"], id="separate-plants"),
    ],
)
def test_pv_measured_as_pv_ext_is_not_counted_twice(library, measured: bool, pv: list[str]) -> None:
    """The Sofar's yield counter includes the AC-coupled plant behind its external CT."""
    from sunflow.analysis.energy import energy_sources
    from sunflow.config.models import DeviceConfig, MeasuredBy, SunflowConfig
    from sunflow.devices.discovery import Snapshot

    def entity(entity_id: str, unique_id: str, device_id: str) -> dict[str, Any]:
        return {"entity_id": entity_id, "unique_id": unique_id, "device_id": device_id, "config_entry_id": "e", "disabled_by": None}

    entities = [
        entity("sensor.sofar_solar_generation_total", "sofar_solar_generation_total", "d_sofar"),
        entity("sensor.inverter_total_yield", "hw_accumulated_yield_energy", "d_hw"),
    ]
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states={}, energy_prefs=None)
    sofar = DeviceConfig(id="sofar", ha_device_id="d_sofar", profile="solax_modbus/sofar", profile_version=1, name="Sofar")
    huawei = DeviceConfig(id="hw", ha_device_id="d_hw", profile="huawei_solar/pv_only", profile_version=1, name="Carport")
    config = SunflowConfig(
        devices=[huawei, sofar], measured_by={"hw": MeasuredBy(device_id="sofar", role="pv_ext_power")} if measured else {}
    )

    assert sorted(energy_sources(config, library.profiles, snapshot).statistics["pv"]) == sorted(pv)


def _sofar_sources(measurement_sources: dict[str, str]) -> Any:
    from sunflow.analysis.energy import energy_sources
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.devices.discovery import Snapshot

    keys = ("load_consumption_total", "import_energy_total", "export_energy_total")
    entities = [
        {"entity_id": f"sensor.sofar_{key}", "unique_id": f"sofar_{key}", "device_id": "d_sofar", "config_entry_id": "e", "disabled_by": None}
        for key in keys
    ]
    prefs = {"energy_sources": [{"type": "grid", "stat_energy_from": "sensor.utility_import", "stat_energy_to": "sensor.utility_export"}]}
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states={}, energy_prefs=prefs)
    sofar = DeviceConfig(id="sofar", ha_device_id="d_sofar", profile="solax_modbus/sofar", profile_version=1, name="Sofar")
    config = SunflowConfig(devices=[sofar], measurement_sources=measurement_sources)
    return energy_sources, config, snapshot


@pytest.mark.parametrize(
    ("measurement_sources", "origin", "meter_grid"),
    [
        pytest.param(
            {}, "energy_dashboard",
            {"grid_import": ["sensor.sofar_import_energy_total"], "grid_export": ["sensor.sofar_export_energy_total"]},
            id="utility-meter-against-the-inverter",
        ),
        pytest.param({"grid": "sofar"}, "devices", {}, id="grid-from-the-inverter-itself"),
    ],
)
def test_meter_grid_of_the_load_device(
    library: ProfileLibrary, measurement_sources: dict[str, str], origin: str, meter_grid: dict[str, list[str]]
) -> None:
    """The inverter's grid counters are compared only while the grid comes from the energy dashboard."""
    energy_sources, config, snapshot = _sofar_sources(measurement_sources)

    sources = energy_sources(config, library.profiles, snapshot)

    assert sources.origin["grid_import"] == origin
    assert sources.meter_grid == meter_grid


@pytest.mark.parametrize(
    ("profile", "counter", "pv"),
    [
        pytest.param("solaredge_modbus_multi/storedge", None, ["sensor.sunflow_string_1_energy"], id="hybrid-without-yield-counter"),
        pytest.param("huawei_solar/pv_only", "hw_accumulated_yield_energy", ["sensor.inverter_total_yield"], id="own-yield-counter-wins"),
    ],
)
def test_pv_from_sunflows_string_counters(library: ProfileLibrary, profile: str, counter: str | None, pv: list[str]) -> None:
    """A plant without a yield counter of its own counts its PV with Sunflow's energy sensors of its strings."""
    from sunflow.analysis.energy import energy_sources
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.devices.discovery import Snapshot

    entities = [
        {
            "entity_id": "sensor.sunflow_string_1_energy", "unique_id": "entry_string_inv:1_energy", "platform": "sunflow_ems",
            "device_id": "d_sunflow", "config_entry_id": "s", "disabled_by": None,
        },
        {
            "entity_id": "sensor.sunflow_string_1_power", "unique_id": "entry_string_inv:1_power", "platform": "sunflow_ems",
            "device_id": "d_sunflow", "config_entry_id": "s", "disabled_by": None,
        },
    ]
    entities += [
        {"entity_id": "sensor.inverter_total_yield", "unique_id": key, "device_id": "d_inv", "config_entry_id": "e", "disabled_by": None}
        for key in [counter] if key
    ]
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states={}, energy_prefs=None)
    config = SunflowConfig(devices=[DeviceConfig(id="inv", ha_device_id="d_inv", profile=profile, profile_version=1, name="WR")])

    assert energy_sources(config, library.profiles, snapshot).statistics["pv"] == pv
