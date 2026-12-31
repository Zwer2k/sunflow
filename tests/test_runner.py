"""Tests for the background runner."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.store import ConfigStore
from sunflow.ha import HACommandError
from sunflow.shadow import runner as runner_module
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import Sample, ShadowStore


async def test_sampling_goes_on_while_planning_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing Home Assistant query stops the plan, not the measurement; it is retried later."""
    attempts = []

    async def failing_replan(self: ShadowRunner, start: Any) -> None:
        attempts.append(start)
        raise HACommandError("unknown_error: Unknown error")

    async def sample(*args: Any) -> Sample:
        return Sample(soc_wh=5000, battery_w=0, grid_w=300, pv_w=0, load_w=300)

    monkeypatch.setattr(ShadowRunner, "_replan", failing_replan)
    monkeypatch.setattr(runner_module, "take_sample", sample)
    shadow = ShadowStore(tmp_path)
    runner = ShadowRunner(SimpleNamespace(connected=True), ConfigStore(tmp_path), None, shadow)
    try:
        await runner._tick()
        await runner._tick()
    finally:
        shadow.close()

    assert len(runner._recorder.samples) == 2
    assert runner.last_sample is not None
    # The second tick within the retry pause does not query everything again
    assert len(attempts) == 1
    assert runner.status.last_error == "Plan: unknown_error: Unknown error"
    assert runner._replan_retry_at - runner_module.datetime.now(runner_module.UTC) <= runner_module.REPLAN_RETRY


async def test_replan_pause_grows_up_to_the_maximum(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each further failure doubles the pause: 5, 10, 20, then 30 minutes."""
    from datetime import UTC, datetime, timedelta

    async def failing_replan(self: ShadowRunner, start: Any) -> None:
        raise HACommandError("recorder_unavailable: paused")

    async def no_sample(*args: Any) -> None:
        return None

    monkeypatch.setattr(ShadowRunner, "_replan", failing_replan)
    monkeypatch.setattr(runner_module, "take_sample", no_sample)
    shadow = ShadowStore(tmp_path)
    runner = ShadowRunner(SimpleNamespace(connected=True), None, None, shadow)
    pauses = []
    try:
        for _ in range(5):
            runner._replan_retry_at = datetime.min.replace(tzinfo=UTC)
            await runner._tick()
            pauses.append(round((runner._replan_retry_at - datetime.now(UTC)) / timedelta(minutes=1)))
    finally:
        shadow.close()

    assert pauses == [5, 10, 20, 30, 30]


@pytest.mark.parametrize(
    ("cloud", "half_life_slots"),
    [
        pytest.param(10.0, 4, id="clear-sky-an-hour"),
        # A cloud in a broken sky has mostly passed after half an hour
        pytest.param(70.0, 2, id="broken-sky-half-an-hour"),
        pytest.param(None, 2, id="no-weather"),
    ],
)
def test_nowcast_carries_the_live_deviation_ahead(cloud: float | None, half_life_slots: int) -> None:
    """Twice the forecast PV now: the next slots get more, fading out faster unless the sky is clear."""
    from datetime import UTC, datetime, timedelta

    from sunflow.planning.optimizer import SlotInput
    from sunflow.planning.plan import nowcast

    start = datetime(2026, 10, 30, 11, tzinfo=UTC)
    inputs = [SlotInput(start=start + timedelta(minutes=15 * t), pv_w=2000, load_w=500, price=0.3, feed_in=0.08) for t in range(16)]

    result = nowcast(inputs, 4000, cloud)

    assert result[0].pv_w == pytest.approx(2000 * 4050 / 2050)
    assert result[half_life_slots].pv_w == pytest.approx(2000 * (1 + (4050 / 2050 - 1) / 2))
    assert result[0].pv_w > result[4].pv_w > result[15].pv_w > 2000
    # At night nothing changes
    assert nowcast([SlotInput(start=start, pv_w=0, load_w=500, price=0.3, feed_in=0.08)], 20)[0].pv_w == 0


@pytest.mark.parametrize(
    ("forecast", "live", "expected"),
    [
        # A clear measurement lifts a dull forecast beyond three times (as on 7 Nov: 0.7 kW planned, 4.4 kW there)
        pytest.param(600.0, 4400.0, 600.0 * 4450 / 650, id="bright-day"),
        # Little PV: three times the forecast at most
        pytest.param(200.0, 900.0, 3 * 200.0, id="small-values"),
    ],
)
def test_nowcast_follows_a_clear_measurement(forecast: float, live: float, expected: float) -> None:
    """A forecast far too low is lifted by the measurement, never above it."""
    from datetime import UTC, datetime, timedelta

    from sunflow.planning.optimizer import SlotInput
    from sunflow.planning.plan import nowcast

    start = datetime(2026, 11, 7, 12, tzinfo=UTC)
    inputs = [SlotInput(start=start + timedelta(minutes=15 * t), pv_w=forecast, load_w=500, price=0.3, feed_in=0.08) for t in range(8)]

    result = nowcast(inputs, live)

    assert result[0].pv_w == pytest.approx(expected)
    assert all(slot.pv_w <= live for slot in result)


def test_load_nowcast_starts_at_the_measured_consumption() -> None:
    """The house uses less than forecast now: the next slots start there and return to the forecast."""
    from datetime import UTC, datetime, timedelta

    from sunflow.planning.optimizer import SlotInput
    from sunflow.planning.plan import load_nowcast

    start = datetime(2026, 10, 31, 13, 45, tzinfo=UTC)
    inputs = [SlotInput(start=start + timedelta(minutes=15 * t), pv_w=900, load_w=1300, price=0.3, feed_in=0.08) for t in range(12)]

    result = [slot.load_w for slot in load_nowcast(inputs, 600)]

    assert result[0] == pytest.approx(600)
    # Half an hour ahead half of the deviation is left
    assert result[2] == pytest.approx(950)
    assert result[0] < result[2] < result[11] < 1300


def test_live_load_leaves_out_the_controllable_consumers() -> None:
    """Like the forecast it continues: without wallbox and heating rod."""
    from collections import deque

    runner = ShadowRunner.__new__(ShadowRunner)
    runner._recent = deque([Sample(soc_wh=None, battery_w=0, grid_w=0, pv_w=0, load_w=3400, loadpoint_w=2800)] * 4)

    assert runner.live_load() == pytest.approx(600)


@pytest.mark.parametrize(
    ("pv", "expected"),
    [
        # The mean of the last ten minutes: a short gap in the clouds weighs less
        pytest.param([3000] * 8 + [1000] * 4, (6 * 3000 + 4 * 1000) / 10, id="ten-minute-mean"),
        # Just after a start a few minutes are needed, a single gap in the clouds is chance
        pytest.param([1000] * 4, None, id="too-few-after-a-start"),
    ],
)
def test_live_pv_is_the_mean_of_the_last_minutes(pv: list[float], expected: float | None) -> None:
    """The nowcast starts from the PV of the last ten minutes, not of a single moment."""
    from collections import deque

    runner = ShadowRunner.__new__(ShadowRunner)
    runner._recent_pv = deque(maxlen=runner_module.PV_RECENT_SAMPLES)
    runner._recent_pv.extend(pv)

    assert runner.live_pv() == expected


def _runner_with_plan(tmp_path: Path, pv: float, load: float = 500, soc: float = 10000) -> ShadowRunner:
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    slot = SimpleNamespace(start=now - timedelta(minutes=5), end=now + timedelta(minutes=10), pv_w=pv, load_w=load, soc_wh=soc, flex_w={})
    runner = ShadowRunner(SimpleNamespace(connected=True), None, None, ShadowStore(tmp_path))
    runner.latest = SimpleNamespace(plan=SimpleNamespace(slots=[slot]), battery=SimpleNamespace(capacity_wh=20000))
    runner.status.last_plan = now - timedelta(minutes=10)
    return runner


@pytest.mark.parametrize(
    ("pv", "expected"),
    [
        pytest.param([3500] * 3, "PV +2500 W gegenüber Plan", id="more-pv-lasting"),
        pytest.param([3500, 3500, 1000, 3500, 3500], None, id="passing-cloud"),
        # Only the last three minutes count: the sun came out after a cloud
        pytest.param([1000, 1000, 3500, 3500, 3500], "PV +2500 W gegenüber Plan", id="sun-after-cloud"),
        pytest.param([3500] * 2, None, id="too-short"),
        pytest.param([1500] * 5, None, id="small-deviation"),
    ],
)
def test_early_replan_on_lasting_deviation(tmp_path: Path, pv: list[float], expected: str | None) -> None:
    """Only a deviation lasting all of the last three minutes replans before the next slot."""
    runner = _runner_with_plan(tmp_path, pv=1000)
    for value in pv:
        runner._recent.append(Sample(soc_wh=10000, battery_w=0, grid_w=0, pv_w=value, load_w=500))

    assert runner._deviation() == expected
    runner.shadow.close()


def test_risk_fades_where_measured_and_under_clear_sky() -> None:
    """The pessimistic share applies to cloudy hours ahead, not to now or a clear sky."""
    from sunflow.planning.plan import risk_shares

    shares = risk_shares(0.5, [80, 80, 5, None], [1.0, 0.0, 0.0, 0.5])

    assert shares == pytest.approx([0.0, 0.5, 0.125, 0.25])


def test_recent_action_goes_by_the_mean_of_the_last_minutes() -> None:
    """One reading with grid import while charging is no grid charging when the minutes around it are fine."""
    from sunflow.shadow.runner import ShadowRunner
    from sunflow.shadow.store import Sample

    runner = ShadowRunner.__new__(ShadowRunner)
    from collections import deque

    runner._recent = deque(
        [Sample(soc_wh=None, battery_w=560, grid_w=g, pv_w=None, load_w=None) for g in (-150, -120, -200, -100, 560)]
    )
    assert runner.recent_action() == "auto"
    runner._recent = deque([Sample(soc_wh=None, battery_w=560, grid_w=560, pv_w=None, load_w=None)] * 5)
    assert runner.recent_action() == "force_charge"
    # Just after a start one reading is no judgement yet
    runner._recent = deque([Sample(soc_wh=None, battery_w=560, grid_w=560, pv_w=None, load_w=None)] * 2)
    assert runner.recent_action() is None



def test_recent_losses_are_the_balance_minus_the_load() -> None:
    """PV + grid - battery - load over the last minutes; one reading out of step does not count alone."""
    from collections import deque

    from sunflow.shadow.runner import ShadowRunner
    from sunflow.shadow.store import Sample

    runner = ShadowRunner.__new__(ShadowRunner)
    runner._recent = deque(
        [Sample(soc_wh=None, battery_w=900, grid_w=g, pv_w=1500, load_w=480) for g in (0, 0, 0, -300)]
    )
    assert runner.recent_losses() == pytest.approx(45)
    runner._recent = deque([Sample(soc_wh=None, battery_w=0, grid_w=400, pv_w=0, load_w=None)] * 5)
    assert runner.recent_losses() is None

async def test_replan_waits_for_the_connection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A change while Home Assistant restarts is planned by the next tick once connected, without a warning."""
    attempts = []

    async def replan(self: ShadowRunner, start: Any, trigger: str = "slot") -> None:
        attempts.append(start)

    monkeypatch.setattr(ShadowRunner, "_replan", replan)
    client = SimpleNamespace(connected=False)
    runner = ShadowRunner(client, None, None, ShadowStore(tmp_path))
    runner._planned_slot = runner_module.slot_start(runner_module.datetime.now(runner_module.UTC))

    runner.request_replan()
    await runner._replan_task

    assert attempts == []
    assert runner._planned_slot is None
    assert runner.status.last_error is None


async def test_plan_request_does_not_wait_for_the_replan_after_a_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A view opened right after a change shows the plan there is and learns that a newer one is on its way."""
    release = asyncio.Event()

    async def replan(self: ShadowRunner, start: Any, trigger: str = "slot") -> None:
        await release.wait()
        self.latest = "new"

    monkeypatch.setattr(ShadowRunner, "_replan", replan)
    runner = ShadowRunner(SimpleNamespace(connected=True), None, None, ShadowStore(tmp_path))
    runner.latest = "old"

    runner.request_replan()
    during = (await runner.ensure_plan(), runner.replanning)
    release.set()
    await runner._replan_task

    assert during == ("old", True)
    assert (await runner.ensure_plan(), runner.replanning) == ("new", False)


@pytest.mark.parametrize(
    ("running", "steps"),
    [
        pytest.param(True, [("new", "snapshot", "live")], id="running"),
        # The App stops: the devices are given back, no step may take them over again
        pytest.param(False, [], id="stopping"),
    ],
)
async def test_a_requested_plan_is_carried_out_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, running: bool, steps: list[tuple[str, str, str]]
) -> None:
    """The user switched something on: it starts with its plan, not up to a minute later."""
    done: list[tuple[Any, Any, Any]] = []

    async def replan(self: ShadowRunner, start: Any, trigger: str = "slot") -> None:
        self.latest = "new"

    async def tick(config: Any, plan: Any, plan_at: Any, snapshot: Any, now: Any, live: Any) -> None:
        done.append((plan, snapshot, live))

    async def sample(*args: Any) -> str:
        return "live"

    async def snapshot() -> str:
        return "snapshot"

    monkeypatch.setattr(ShadowRunner, "_replan", replan)
    monkeypatch.setattr(runner_module, "take_sample", sample)
    runner = ShadowRunner(
        SimpleNamespace(connected=True), SimpleNamespace(load=lambda: None), None, ShadowStore(tmp_path), SimpleNamespace(get=snapshot)
    )
    runner.controller = SimpleNamespace(tick=tick, chargers=SimpleNamespace(changed=False), commanded=dict)
    runner.status.running = running

    runner.request_replan()
    await runner._replan_task
    await runner._control_task

    assert done == steps


async def test_first_plan_request_waits_for_the_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without any plan yet the view waits for the first one."""

    async def replan(self: ShadowRunner, start: Any, trigger: str = "slot") -> None:
        self.latest = "first"

    monkeypatch.setattr(ShadowRunner, "_replan", replan)
    runner = ShadowRunner(SimpleNamespace(connected=True), None, None, ShadowStore(tmp_path))

    assert await runner.ensure_plan() == "first"


def test_plan_warnings_reach_the_log_once(caplog: pytest.LogCaptureFixture) -> None:
    """A warning is logged when it comes and when it is gone, not with every plan; so is a missing plan."""
    runner = ShadowRunner.__new__(ShadowRunner)
    runner._logged_warnings, runner._logged_status = set(), None

    with caplog.at_level("INFO", logger="sunflow.shadow.runner"):
        runner._log_plan(["Keine PV-Prognose"], None)
        runner._log_plan(["Keine PV-Prognose"], None)
        runner._log_plan([], "no battery")
        runner._log_plan([], "no battery")

    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", "Plan: Keine PV-Prognose"),
        ("INFO", "Planning"),
        ("INFO", "Plan no longer: Keine PV-Prognose"),
        ("WARNING", "No plan: no battery"),
    ]


async def test_prices_arriving_late_ask_for_a_new_plan_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A plan made without the exchange price is made again when it arrives, not every minute after."""
    requested = []

    async def replan(self: ShadowRunner, start: Any) -> None:
        return None

    async def no_sample(*args: Any) -> None:
        return None

    monkeypatch.setattr(ShadowRunner, "_replan", replan)
    monkeypatch.setattr(ShadowRunner, "request_replan", lambda self: requested.append(True))
    monkeypatch.setattr(runner_module, "take_sample", no_sample)
    monkeypatch.setattr(runner_module.energy_charts.CACHE, "arrived", True)
    shadow = ShadowStore(tmp_path)
    runner = ShadowRunner(SimpleNamespace(connected=True), None, None, shadow)
    try:
        await runner._tick()
        await runner._tick()
    finally:
        shadow.close()

    assert requested == [True]
