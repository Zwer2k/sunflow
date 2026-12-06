"""Tests for measuring how long the parts of a plan take."""

import asyncio
from datetime import UTC, datetime
import logging
from pathlib import Path
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app
from sunflow.planning.timing import PlanTiming, lap, measure, phase, summary, timed
from sunflow.shadow.runner import SLOW_PLAN_S, ShadowRunner
from sunflow.shadow.store import ShadowStore

AT = datetime(2026, 12, 5, 12, tzinfo=UTC)


async def _sleep(seconds: float) -> str:
    await asyncio.sleep(seconds)
    return "done"


async def test_parts_add_up_and_the_solver_thread_counts() -> None:
    """Parts of the same name add up; the solver's thread belongs to the plan that started it."""
    with measure("request") as timing:
        assert await timed("prices", _sleep(0.02)) == "done"
        await timed("prices", _sleep(0.02))
        await timed("solver", asyncio.to_thread(time.sleep, 0.03))

    assert timing.trigger == "request"
    assert timing.phases["prices"] == pytest.approx(0.04, abs=0.03)
    assert timing.phases["solver"] == pytest.approx(0.03, abs=0.03)
    assert timing.total_s >= sum(timing.phases.values())
    assert not timing.failed


def test_lap_counts_the_computing_since_the_last_part() -> None:
    """Code between parts goes to the lap that ends it, not to the part before."""
    with measure("slot") as timing:
        with phase("prices"):
            time.sleep(0.01)
        time.sleep(0.03)
        lap("pv_planes")
        lap("empty")

    assert timing.phases["prices"] == pytest.approx(0.01, abs=0.01)
    assert timing.phases["pv_planes"] == pytest.approx(0.03, abs=0.01)
    assert timing.phases["empty"] < 0.005
    assert timing.other_s < 0.01


async def test_parts_outside_a_plan_are_not_kept() -> None:
    """A plan the API computes on its own leaves nothing behind for the next measured one."""
    await timed("prices", _sleep(0.01))
    with measure("slot") as timing:
        pass

    assert timing.phases == {}


def test_a_failed_plan_is_marked() -> None:
    """The time up to the failure counts, the plan is marked as failed."""
    with pytest.raises(RuntimeError), measure("slot") as timing, phase("weather"):
        raise RuntimeError("Home Assistant away")

    assert timing.failed
    assert "weather" in timing.phases


def _timing(total: float, failed: bool = False, **phases: float) -> PlanTiming:
    return PlanTiming(at=AT, trigger="slot", phases=phases, total_s=total, failed=failed)


def test_summary_over_finished_plans() -> None:
    """A part missing from a plan took no time there; failed plans do not count."""
    timings = [
        _timing(4.0, prices=1.0, solver=0.5),
        _timing(10.0, prices=7.0, solver=0.5, load_history=2.0),
        _timing(6.0, prices=3.0, solver=0.5),
        _timing(60.0, failed=True, prices=60.0),
    ]

    result = summary(timings)

    assert result["count"] == 3
    assert result["total"] == {"median_s": 6.0, "max_s": 10.0}
    assert result["phases"]["prices"] == {"median_s": 3.0, "max_s": 7.0}
    assert result["phases"]["load_history"] == {"median_s": 0.0, "max_s": 2.0}
    # What no part accounts for: 2.5, 0.5 and 2.5 s
    assert result["phases"]["other"] == {"median_s": 2.5, "max_s": 2.5}


def test_slowest_part_includes_the_rest() -> None:
    """Time no part accounts for can be the slowest."""
    assert _timing(10.0, prices=1.0, solver=0.5).slowest() == ("other", 8.5)
    assert _timing(10.0, prices=7.0, solver=0.5).slowest() == ("prices", 7.0)


@pytest.mark.parametrize(
    ("totals", "logged"),
    [
        pytest.param([2.0, 3.0], [], id="fast"),
        pytest.param([2.0, 25.0, 30.0], ["Planning is slow: 25.0 s, longest part prices (20.0 s)"], id="slow-once"),
        pytest.param(
            [25.0, 30.0, 3.0, 2.0],
            ["Planning is slow: 25.0 s, longest part prices (20.0 s)", "Planning is fast again: 3.0 s"],
            id="slow-then-fast",
        ),
    ],
)
def test_slow_planning_is_logged_when_it_starts_and_ends(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, totals: list[float], logged: list[str]
) -> None:
    """A lasting condition: one line when plans get slow, one when they are fast again."""
    shadow = ShadowStore(tmp_path)
    runner = ShadowRunner(SimpleNamespace(connected=True), None, None, shadow)
    caplog.set_level(logging.INFO, logger="sunflow.shadow.runner")
    try:
        for total in totals:
            runner._keep_timing(_timing(total, prices=total - 5.0, solver=0.5))
    finally:
        shadow.close()

    assert [record.getMessage() for record in caplog.records] == logged
    assert len(runner.plan_timings) == len(totals)


def test_plan_timing_api_lists_the_newest_first() -> None:
    """The analysis shows the threshold, the summary and the plans, newest first."""
    app = create_app()
    app.state.runner = SimpleNamespace(plan_timings=[_timing(4.0, prices=1.0), _timing(12.0, prices=9.0)])

    data = TestClient(app).get("/api/v1/analysis/plan-timing").json()

    assert data["slow_s"] == SLOW_PLAN_S
    assert [plan["total_s"] for plan in data["plans"]] == [12.0, 4.0]
    assert data["plans"][0]["phases"] == {"prices": 9.0, "other": 3.0}
    assert data["summary"]["count"] == 2
