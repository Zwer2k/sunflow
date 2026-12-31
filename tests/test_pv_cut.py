"""PV that sits at a limit is no bad weather: neither the plan nor the learning takes it for the sun."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import OptimizerConfig, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.control.controller import DeviceControl, PlanController
from sunflow.planning.optimizer import BatterySpec, Settings, SlotInput, optimize
from sunflow.shadow import runner as module
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import Sample, ShadowStore, SlotRecorder, uncut

START = datetime(2026, 5, 12, 10, 0, tzinfo=UTC)
SLOT = timedelta(minutes=15)


def _sample(pv_w: float, grid_w: float = -3000.0) -> Sample:
    return Sample(soc_wh=9000.0, battery_w=0.0, grid_w=grid_w, pv_w=pv_w, load_w=500.0)


@pytest.mark.parametrize(
    ("limit_w", "output_w", "at_limit"),
    [
        pytest.param(3000.0, 2980.0, True, id="at-the-limit"),
        pytest.param(3000.0, 7000.0, True, id="limit-just-set"),
        pytest.param(3000.0, 1500.0, False, id="clouds-below-the-limit"),
        pytest.param(3000.0, None, True, id="output-unknown"),
        pytest.param(None, 7000.0, False, id="not-limited"),
        pytest.param(0.0, 0.0, True, id="cut-to-nothing"),
    ],
)
def test_output_at_the_limit(limit_w: float | None, output_w: float | None, at_limit: bool) -> None:
    """Only while the output reaches the limit nobody knows what the sun could give."""
    status = DeviceControl(device_id="inv", name="Inverter", limit_w=limit_w)
    controller = SimpleNamespace(statuses={"inv": status}, _outputs={"inv": output_w})
    assert PlanController.pv_at_limit(controller) is at_limit  # type: ignore[arg-type]


@pytest.fixture(name="runner")
def _runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A runner with a fixed feed-in limit of 3 kW that measures what the test tells it to."""
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(optimizer=OptimizerConfig(export_cap_w=3000.0)))
    shadow = ShadowStore(tmp_path)
    runner = ShadowRunner(SimpleNamespace(connected=True), store, None, shadow)

    async def replan(self: ShadowRunner, start: Any, *args: Any) -> None:
        self._planned_slot = start

    monkeypatch.setattr(ShadowRunner, "_replan", replan)
    yield runner
    shadow.close()


@pytest.mark.parametrize(
    ("grid_w", "recent", "cut"),
    [
        pytest.param(-2990.0, 0, True, id="exports-at-the-fixed-limit"),
        pytest.param(-1000.0, 3, False, id="exports-less"),
        pytest.param(200.0, 3, False, id="buys"),
    ],
)
async def test_fixed_feed_in_limit(runner: Any, monkeypatch: pytest.MonkeyPatch, grid_w: float, recent: int, cut: bool) -> None:
    """At the inverter's own feed-in limit the PV of the last minutes does not correct the forecast."""

    async def sample(*args: Any) -> Sample:
        return _sample(3500.0, grid_w)

    monkeypatch.setattr(module, "take_sample", sample)

    for _ in range(3):
        await runner._tick()

    assert len(runner._recent_pv) == recent
    assert runner._recorder.summary()["pv_cut"] == int(cut)


@pytest.mark.parametrize(("cut", "early"), [pytest.param(True, None, id="limited"), pytest.param(False, "PV -4000 W gegenüber Plan", id="clouds")])
def test_limited_pv_is_no_reason_to_plan_early(runner: Any, cut: bool, early: str | None) -> None:
    """Less PV than planned counts only when the sun is the reason."""
    now = datetime.now(UTC)
    slot = SimpleNamespace(start=now - SLOT, end=now + SLOT, pv_w=7500.0, load_w=500.0, flex_w={}, soc_wh=9000.0)
    runner.latest = SimpleNamespace(plan=SimpleNamespace(slots=[slot]), battery=SimpleNamespace(capacity_wh=10000.0))
    runner.status.last_plan = now - timedelta(hours=1)
    for _ in range(module.EARLY_REPLAN_SAMPLES):
        sample = _sample(3500.0)
        sample.pv_cut = cut
        runner._recent.append(sample)

    assert runner._deviation() == early


def test_limited_slots_are_not_learned_from(tmp_path: Path) -> None:
    """The recorded quarter hour is marked, also when only a part of it was limited, and its hour left out."""
    limited = _sample(3500.0)
    limited.pv_cut = True
    shadow = ShadowStore(tmp_path)
    try:
        shadow.store_actual(START, SlotRecorder(start=START, samples=[_sample(7000.0), limited]).summary())
        shadow.store_actual(START + 4 * SLOT, SlotRecorder(start=START + 4 * SLOT, samples=[_sample(7000.0)]).summary())
        rows, hours = shadow.rows(START), shadow.cut_hours()
    finally:
        shadow.close()

    assert [row["start"] for row in uncut(rows)] == [(START + 4 * SLOT).isoformat()]
    assert hours == {START}


BATTERY = BatterySpec(capacity_wh=10000, soc_wh=9500, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)


def _noon(price: float = 0.3, feed_in: float = 0.08) -> list[SlotInput]:
    """4 hours of strong sun, then 20 without."""
    return [
        SlotInput(
            start=START + i * SLOT, pv_w=8000.0 if i < 16 else 0.0, load_w=500.0, price=price, feed_in=feed_in,
            curtailable_w=8000.0 if i < 16 else 0.0,
        )
        for i in range(96)
    ]


@pytest.mark.parametrize(
    "settings",
    [
        pytest.param(Settings(export_soft_limit_w=3000, peak_penalty_ct_per_kwh=20), id="grid-friendly"),
        pytest.param(Settings(export_cap_w=3000), id="fixed-limit"),
    ],
)
def test_no_stored_energy_is_fed_in_while_pv_is_cut(settings: Settings) -> None:
    """Free PV is thrown away in these hours; the battery's energy stays for the evening."""
    plan = optimize(_noon(), BATTERY, settings)
    assert max(slot.discharge_w for slot in plan.slots[:16]) == pytest.approx(0, abs=1)


def test_paid_for_buying_all_pv_may_be_cut() -> None:
    """Where buying brings money, the PV that would cover the house is cut too."""
    plan = optimize(_noon(price=-0.2, feed_in=-0.2), BATTERY, Settings())
    assert plan.slots[8].curtail_w == pytest.approx(8000, abs=1)


def test_lost_pv_is_stored_as_soon_as_possible() -> None:
    """More sun than the battery takes and the grid may get: it fills at once, not at the end of the sunny hours."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=5000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    plan = optimize(_noon(feed_in=-0.05), battery, Settings())
    assert plan.slots[5].soc_wh == pytest.approx(10000, abs=100)


@pytest.mark.parametrize("dear_hours", [pytest.param(48, id="fixed-price"), pytest.param(16, id="hours-of-the-high-tariff")])
def test_equal_prices_discharge_early(dear_hours: int) -> None:
    """At one price the battery covers the house at once; holding first would flip with every new plan."""
    inputs = [
        SlotInput(start=START + i * SLOT, pv_w=0.0, load_w=500.0, price=0.32 if i < dear_hours * 4 else 0.22, feed_in=0.08) for i in range(192)
    ]
    battery = BatterySpec(capacity_wh=10000, soc_wh=4000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)

    plan = optimize(inputs, battery, Settings(wear_ct_per_kwh=3, allow_grid_charge=False))

    # 3 kWh last 5 to 6 hours
    assert [round(s.import_w) for s in plan.slots[:20]] == [0] * 20
