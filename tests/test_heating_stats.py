"""Heating statistics of a heat pump (design/heat_pump.md 16): heat and electricity per activity and day, the
coefficient of performance, where the electricity came from, what it cost, starts and writes."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sunflow.analysis.heating_stats import heating_days, statistics
from sunflow.api.heat_pump import router as heat_pump_router
from sunflow.config.models import DeviceConfig, RoleOverride
from sunflow.config.store import ConfigStore

TZ = ZoneInfo("Europe/Berlin")
# 10:00 local time
START = datetime(2026, 12, 20, 9, tzinfo=UTC)
DAY = date(2026, 12, 20)


def _rows(hours: float, activity: str = "heating", heat_w: float | None = 3000.0, electric_w: float | None = 1000.0,
          start: datetime = START, **extra: Any) -> list[dict[str, Any]]:
    return [
        {"start": (start + timedelta(minutes=5 * k)).isoformat(), "activity": activity, "heat_w": heat_w,
         "electric_w": electric_w, "compressor": 1.0, "outside_c": 2.0, "events": [], **extra}
        for k in range(round(hours * 12))
    ]


def _slots(hours: float, start: datetime = START, **values: Any) -> list[dict[str, Any]]:
    base = {"actual_load_w": 1000.0, "actual_pv_w": 0.0, "actual_battery_w": 0.0, "planned_price": 0.30}
    return [{"start": (start + timedelta(minutes=15 * k)).isoformat(), **(base | values)} for k in range(round(hours * 4))]


def test_heat_and_electricity_per_activity() -> None:
    rows = _rows(2) + _rows(1, "hot_water", 5000.0, 2000.0, START + timedelta(hours=2)) + _rows(
        1 / 6, "defrost", -2000.0, 1000.0, START + timedelta(hours=3))

    total = heating_days(rows, [], TZ, 0.0)[DAY].as_dict()

    assert total["heat_by_activity"] == {"heating": 6000, "hot_water": 5000, "defrost": round(-2000 / 6)}
    assert total["electric_by_activity"] == {"heating": 2000, "hot_water": 2000, "defrost": round(1000 / 6)}
    assert total["cop_by_activity"] == {"heating": 3.0, "hot_water": 2.5}
    # Over everything the defrost's heat is taken off
    assert total["cop"] == pytest.approx((6000 + 5000 - 2000 / 6) / (4000 + 1000 / 6), abs=0.01)


def test_without_electricity_only_heat() -> None:
    total = heating_days(_rows(1, electric_w=None), [], TZ, 0.0)[DAY].as_dict()

    assert total["heat_wh"] == 3000
    assert total["electric_wh"] is None and total["cop"] is None and total["electric_share"] == 0


def test_coefficient_only_over_the_rows_with_electricity() -> None:
    rows = _rows(1, electric_w=None) + _rows(1, start=START + timedelta(hours=1))

    total = heating_days(rows, [], TZ, 0.0)[DAY].as_dict()

    assert total["heat_wh"] == 6000 and total["electric_wh"] == 1000
    assert total["cop"] == 3.0 and total["electric_share"] == 0.5


def test_coefficient_only_over_the_rows_with_heat() -> None:
    # The heat pump's gateway is away for an hour: its heat is unknown, not 0; the meter in the fuse box goes on
    rows = _rows(2) + _rows(1, "unknown", None, 1000.0, START + timedelta(hours=2))

    total = heating_days(rows, [], TZ, 0.0)[DAY].as_dict()

    assert (total["heat_wh"], total["electric_wh"], total["cop"]) == (6000, 3000, 3.0)
    assert total["cop_by_activity"]["heating"] == 3.0


@pytest.mark.parametrize(
    ("slot", "pv", "grid"),
    [
        pytest.param({"actual_load_w": 1000.0, "actual_pv_w": 0.0}, 0, 1000, id="night"),
        # 400 W of the house first, the rest of the PV goes to the heat pump
        pytest.param({"actual_load_w": 1400.0, "actual_pv_w": 1000.0}, 600, 400, id="partly_sun"),
        pytest.param({"actual_load_w": 1400.0, "actual_pv_w": 3000.0}, 1000, 0, id="sunny"),
    ],
)
def test_origin_and_cost(slot: dict[str, float], pv: float, grid: float) -> None:
    total = heating_days(_rows(1), _slots(1, **slot), TZ, 0.08)[DAY].as_dict()

    assert (total["pv_wh"], total["grid_wh"]) == (pv, grid)
    assert total["paid_eur"] == pytest.approx(grid / 1000 * 0.30)
    assert total["cost_eur"] == pytest.approx(grid / 1000 * 0.30 + pv / 1000 * 0.08)
    assert total["saved_eur"] == pytest.approx(1.0 * 0.30 - grid / 1000 * 0.30)
    assert total["solar_share"] == pytest.approx(pv / 1000)


def test_shares_the_sun_with_the_other_consumers() -> None:
    # 2 kW of PV left after the house: the wallbox (3 kW) and the heat pump (1 kW) share it by power
    slots = _slots(1, actual_load_w=4500.0, actual_pv_w=2500.0, actual_consumers={"wallbox": 3000.0})

    total = heating_days(_rows(1), slots, TZ, 0.0)[DAY].as_dict()

    assert total["pv_wh"] == 500 and total["grid_wh"] == 500


def test_slots_not_recorded_count_from_the_grid() -> None:
    total = heating_days(_rows(1), [], TZ, 0.0)[DAY].as_dict()

    assert total["grid_wh"] == 1000 and total["paid_eur"] == 0


def test_starts_and_real_writes() -> None:
    rows = _rows(1)
    rows[0]["events"] = [{"kind": "start"}, {"kind": "write", "shadow": False}]
    rows[1]["events"] = [{"kind": "write", "shadow": True}, {"kind": "stop"}, {"kind": "foreign_write"}]

    total = heating_days(rows, [], TZ, 0.0)[DAY].as_dict()

    assert (total["starts"], total["writes"]) == (1, 1)


def test_days_follow_the_local_time() -> None:
    # 22:30 to 23:30 UTC is 23:30 to 00:30 in Berlin: half each day
    days = heating_days(_rows(1, start=datetime(2026, 12, 20, 22, 30, tzinfo=UTC)), [], TZ, 0.0)

    assert {d: t.as_dict()["heat_wh"] for d, t in days.items()} == {DAY: 1500, date(2026, 12, 21): 1500}


def test_period_days_and_months() -> None:
    rows = _rows(1, start=datetime(2026, 11, 30, 9, tzinfo=UTC)) + _rows(1) + _rows(1, start=START + timedelta(days=1))
    days = heating_days(rows, [], TZ, 0.0)

    result = statistics(days, date(2026, 12, 1), date(2026, 12, 21))

    assert [d["day"] for d in result["days"]] == ["2026-12-20"]
    assert [m["month"] for m in result["months"]] == ["2026-12"]
    assert result["total"]["heat_wh"] == 3000 and result["first"] == "2026-12-20"
    everything = statistics(days, None, None)
    assert [m["month"] for m in everything["months"]] == ["2026-12", "2026-11"]
    assert everything["total"]["heat_wh"] == 9000


# Endpoint


class _Shadow:
    def __init__(self, rows: list[dict[str, Any]], slots: list[dict[str, Any]]) -> None:
        self._rows, self._slots = rows, slots

    def heat_pump_samples(self, device_id: str, since: datetime, until: datetime | None = None) -> list[dict[str, Any]]:
        return self._rows if device_id == "hp" else []

    def rows(self, since: datetime) -> list[dict[str, Any]]:
        return [s for s in self._slots if datetime.fromisoformat(s["start"]) >= since]


class _Ha:
    async def command(self, kind: str) -> dict[str, Any]:
        return {"time_zone": "Europe/Berlin"}


def _client(tmp_path: Path, library: Any, overrides: dict[str, RoleOverride] | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(heat_pump_router, prefix="/api/v1")
    app.state.profiles = library
    app.state.ha = _Ha()
    app.state.store = ConfigStore(tmp_path / "config", lambda: library.profiles)
    config = app.state.store.load()
    config.devices = [DeviceConfig(
        id="hp", ha_device_id="x", profile="daikin_heat_pump_control/rocon", profile_version=2, name="HPSU",
        role_overrides=overrides or {},
    )]
    app.state.store.save(config)
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
    rows = _rows(1, electric_w=None, start=now) + _rows(1, start=now + timedelta(hours=1))
    app.state.runner = SimpleNamespace(shadow=_Shadow(rows, _slots(2, start=now)), heat_pump=None)
    return TestClient(app)


def test_stats_endpoint(tmp_path: Path, library: Any) -> None:
    answer = _client(tmp_path, library).get("/api/v1/heat_pump/hp/stats?period=30d").json()

    assert answer["total"]["heat_wh"] == 6000 and answer["total"]["electric_wh"] == 1000
    assert answer["total"]["grid_wh"] == 1000 and answer["total"]["paid_eur"] == pytest.approx(0.3)
    assert answer["electric"]["source"] == "estimate" and answer["electric"]["since"] is not None
    assert answer["period"] == "30d" and answer["days"] and answer["months"]


def test_stats_endpoint_with_an_own_meter(tmp_path: Path, library: Any) -> None:
    client = _client(tmp_path, library, {"electric_power": RoleOverride(entity_id="sensor.wp_power")})

    electric = client.get("/api/v1/heat_pump/hp/stats").json()["electric"]

    assert (electric["source"], electric["entity_id"]) == ("entity", "sensor.wp_power")
    assert client.get("/api/v1/heat_pump/nope/stats").status_code == 404
