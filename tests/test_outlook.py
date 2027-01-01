"""Without a plan the forecast, weather and price of the slot are recorded all the same, for learning."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import DeviceConfig, ForecastPlane, SunflowConfig, TariffConfig
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.ha import HACommandError
from sunflow.planning.plan import FlexInfo, PlanResult, SlotOutlook, compute_plan
from sunflow.planning.optimizer import Plan
from sunflow.shadow import runner as runner_module
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import SLOT, Sample, ShadowStore, SlotRecorder, slot_start

START = datetime(2026, 12, 30, 11, 0, tzinfo=UTC)
WATTS = {"south": 3.0, "west": 1.5, "other": 2.0}
PLANNED = {"action": "auto", "power": None, "soc": 5000.0, "pv": 800.0, "load": 400.0, "price": 0.25, "forecast_pv": 900.0}
OUTLOOK = {"price": 0.3, "forecast_pv": 4500.0, "cloud": 40.0, "temp": 2.0, "planes": "{}", "unused_planes": "{}"}


class _Client:
    """Solcast (kW per half hour) and a weather forecast; one Solcast site may fail."""

    def __init__(self, failing: str | None = None) -> None:
        self.failing = failing

    async def call_service(self, domain: str, service: str, data: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        """Answer the two actions the outlook uses."""
        return {"response": {"weather": self._weather, "solcast_solar": self._solcast}[domain](data)}

    def _weather(self, data: dict[str, Any]) -> dict[str, Any]:
        return {"weather.home": {"forecast": [{"datetime": START.isoformat(), "cloud_coverage": 40, "temperature": 2.0}]}}

    def _solcast(self, data: dict[str, Any]) -> dict[str, Any]:
        failures = {self.failing: HACommandError("unknown_error: no data")}
        for error in filter(None, [failures.get(data["site"])]):
            raise error
        kw = WATTS[data["site"]]
        return {"data": [{"period_start": START.isoformat(), "pv_estimate": kw, "pv_estimate10": kw, "pv_estimate90": kw}]}


def _plane(ref: str, device_id: str | None) -> ForecastPlane:
    return ForecastPlane(source="solcast", ref=ref, name=ref, device_id=device_id)


@pytest.mark.parametrize(
    ("failing", "pv_w", "planes"),
    [
        pytest.param(None, 4500.0, {"solcast:south": 3000.0, "solcast:west": 1500.0}, id="all-planes"),
        # A partial sum compared with the whole measurement would teach a wrong factor
        pytest.param("west", None, {"solcast:south": 3000.0}, id="one-plane-missing"),
        pytest.param("other", 4500.0, {"solcast:south": 3000.0, "solcast:west": 1500.0}, id="only-the-comparison-missing"),
    ],
)
async def test_outlook_without_a_battery(
    library: ProfileLibrary, failing: str | None, pv_w: float | None, planes: dict[str, float]
) -> None:
    """No plan without a battery, but what learning needs of the slot."""
    config = SunflowConfig(
        devices=[DeviceConfig(id="pv", ha_device_id="inv", profile="huawei_solar/pv_only", profile_version=1, name="Dach")],
        forecast_planes=[_plane("south", "pv"), _plane("west", "pv"), _plane("other", None)],
        tariff=TariffConfig(fixed_price_ct=30.0),
    )
    snapshot = Snapshot(entries=[], devices=[], entities=[], states={"weather.home": {"state": "sunny", "attributes": {}}}, energy_prefs=None)

    result = await compute_plan(_Client(failing), config, library.profiles, snapshot, START, UTC)

    assert result.plan.slots == []
    assert result.outlook is not None
    assert (result.outlook.pv_w, result.outlook.planes) == (pv_w, planes)
    assert (result.outlook.price, result.outlook.cloud, result.outlook.temperature) == (0.3, 40, 2.0)


def test_outlook_keeps_a_plan_already_stored(tmp_path: Path) -> None:
    """The battery unreadable for a moment: the slot's plan stays as it was."""
    store = ShadowStore(tmp_path)
    try:
        store.store_planned(START, PLANNED)
        store.store_outlook(START, OUTLOOK)
        store.store_outlook(START + timedelta(minutes=15), OUTLOOK)
        planned, outlook = store.rows(START)
    finally:
        store.close()

    assert (planned["planned_action"], planned["planned_price"], planned["forecast_pv_w"]) == ("auto", 0.25, 900.0)
    assert (outlook["planned_action"], outlook["planned_price"], outlook["forecast_pv_w"]) == (None, 0.3, 4500.0)


def _runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan: Any) -> ShadowRunner:
    """A runner that learns nothing and plans with this function."""
    async def nothing(*args: Any, **kwargs: Any) -> None:
        return None

    async def timezone(*args: Any) -> Any:
        return UTC

    monkeypatch.setattr(runner_module, "current_plan", plan)
    monkeypatch.setattr(runner_module, "local_timezone", timezone)
    monkeypatch.setattr(runner_module.i18n, "update_language", nothing)
    for step in ("_update_learned_standby", "_update_measured_capacity", "_update_learned_overhead", "pv_correction", "_snow_past"):
        monkeypatch.setattr(ShadowRunner, step, nothing)
    for step in ("learn_house", "learn_sun", "pv_recent", "sun_corrections", "house_input"):
        monkeypatch.setattr(ShadowRunner, step, lambda *args, **kwargs: None)
    return ShadowRunner(SimpleNamespace(connected=True), SimpleNamespace(load=SunflowConfig), SimpleNamespace(profiles={}), ShadowStore(tmp_path))


async def test_runner_records_the_outlook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The runner stores the forecast beside the measurement, so the next learning finds both."""
    async def no_plan(*args: Any, **kwargs: Any) -> PlanResult:
        return PlanResult(
            plan=Plan(status="no battery"),
            outlook=SlotOutlook(price=0.3, pv_w=4500.0, planes={"solcast:south": 4500.0}, cloud=40.0, temperature=2.0),
        )

    runner = _runner(tmp_path, monkeypatch, no_plan)
    try:
        await runner._replan_steps(START)
        runner.shadow.store_actual(START, {"actual_pv_w": 4000.0})
        [row] = runner.shadow.rows(START)
    finally:
        runner.shadow.close()

    assert (row["forecast_pv_w"], row["actual_pv_w"], row["weather_cloud"], row["planned_price"]) == (4500.0, 4000.0, 40.0, 0.3)
    assert row["plane_forecasts"] == {"solcast:south": 4500.0}


async def test_a_plan_knows_what_was_before(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What the consumers took since a moment, and until when the plan before promised to charge the cars."""
    told: list[dict[str, Any]] = []
    car = FlexInfo(
        device_id="wb", name="Wallbox", kind="vehicle", current=20.0, target=80.0, unit="%", need_wh=40000.0, deadline=None,
        max_power_w=11000.0, vehicle_id="car", promised=START + timedelta(hours=48),
    )

    async def plan(*args: Any, **kwargs: Any) -> PlanResult:
        told.append(kwargs)
        return PlanResult(plan=Plan(status="no battery"), flex=[car])

    runner = _runner(tmp_path, monkeypatch, plan)
    now = datetime.now(UTC)
    taken = Sample(soc_wh=None, battery_w=None, grid_w=None, pv_w=None, load_w=None, consumers={"pump": 1000.0})
    runner.shadow.store_actual(slot_start(now) - SLOT, SlotRecorder(start=slot_start(now) - SLOT, samples=[taken]).summary())
    try:
        await runner._replan_steps(START)
        await runner._replan_steps(START)
    finally:
        runner.shadow.close()

    assert [kwargs["promised"] for kwargs in told] == [None, {"wb": ("car", car.promised)}]
    assert told[0]["consumed"]("pump", now - timedelta(hours=1)) == pytest.approx(250)
