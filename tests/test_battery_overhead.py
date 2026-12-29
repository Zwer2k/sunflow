"""Tests for the fixed loss of a charging battery: learning it and planning with it."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.battery_overhead import (
    ChargeOverhead,
    battery_series,
    learn,
    learns_overhead,
    store_learned,
)
from sunflow.planning import optimizer
from sunflow.planning.optimizer import BatterySpec, FlexLoad, Settings, SlotInput, optimize
from sunflow.shadow.runner import ShadowRunner

START = datetime(2026, 11, 1, tzinfo=UTC)
SLOT = timedelta(minutes=15)
BATTERY = BatterySpec(
    capacity_wh=20000, soc_wh=8000, min_soc_wh=2000, max_charge_w=10000, max_discharge_w=10000,
    efficiency_charge=0.93, efficiency_discharge=0.9, charge_typical_w=1100.0,
)


def _series(days: int, overhead_w: float) -> list[tuple[datetime, float, float]]:
    """Days with charging of different length and power, then discharging; SoC in steps of 200 Wh."""
    soc, series = 10000.0, []
    for day in range(days):
        charge_slots, charge_w = 4 + day * 5 % 23, 400.0 + day * 700 % 2900
        for index in range(96):
            power = charge_w if index < charge_slots else -(200.0 + day * 130 % 600) if index >= 60 else 0.0
            change = power * 0.98 - overhead_w if power > 0 else power / 0.93
            soc += (change - 45.0) * 0.25
            series.append((START + (day * 96 + index) * SLOT, round(soc / 200) * 200.0, power))
    return series


def test_learns_the_fixed_loss() -> None:
    """The loss is found despite the coarse SoC."""
    result = learn(_series(60, 110.0))

    assert result is not None
    assert result.overhead_w == pytest.approx(110, abs=15)
    assert 400 < result.typical_w < 3300


@pytest.mark.parametrize(
    ("days", "overhead_w"),
    [pytest.param(10, 110.0, id="too-few-days"), pytest.param(60, 0.0, id="no-fixed-loss")],
)
def test_unclear_loss_is_not_learned(days: int, overhead_w: float) -> None:
    """Without enough data or a clear loss the efficiency stays as configured."""
    assert learn(_series(days, overhead_w)) is None


def test_battery_series_skips_gaps() -> None:
    """Slots without the battery's values are left out."""
    rows = [
        {"start": START.isoformat(), "actual_batteries": {"bat": {"soc_wh": 5000.0, "battery_w": 300.0}}},
        {"start": (START + SLOT).isoformat(), "actual_batteries": {}},
        {"start": (START + 2 * SLOT).isoformat(), "actual_batteries": {"bat": {"soc_wh": None, "battery_w": 300.0}}},
    ]

    assert battery_series(rows, "bat") == [(START, 5000.0, 300.0)]


@pytest.mark.parametrize(
    ("learned", "changed"),
    [
        pytest.param({}, True, id="first"),
        pytest.param({"charge_overhead_w": 107.0}, False, id="moved-a-little"),
        pytest.param({"charge_overhead_w": 80.0}, True, id="moved-clearly"),
    ],
)
def test_store_learned(learned: dict[str, float], changed: bool) -> None:
    """Small moves do not rewrite the configuration."""
    assert store_learned(learned, ChargeOverhead(overhead_w=110, typical_w=1100)) is changed


async def test_runner_learns_once_a_day(library: ProfileLibrary) -> None:
    """The loss lands in the device and is saved; the next call within the day does nothing."""
    device = DeviceConfig(id="bat", ha_device_id="b", profile="solax_modbus/sofar", profile_version=1, name="Sofar")
    config = SunflowConfig(devices=[device])
    saved: list[SunflowConfig] = []
    reads: list[datetime] = []
    rows = [
        {"start": start.isoformat(), "actual_batteries": {"bat": {"soc_wh": soc, "battery_w": power}}}
        for start, soc, power in _series(60, 110.0)
    ]

    def read(since: datetime) -> list[dict[str, object]]:
        reads.append(since)
        return rows

    runner = SimpleNamespace(
        _overhead_at=None, _store=SimpleNamespace(load=lambda: config, save=saved.append), _library=library,
        shadow=SimpleNamespace(rows=read),
    )

    await ShadowRunner._update_learned_overhead(runner)  # type: ignore[arg-type]
    await ShadowRunner._update_learned_overhead(runner)  # type: ignore[arg-type]

    assert learns_overhead(library.profiles["solax_modbus/sofar"])
    assert len(reads) == len(saved) == 1
    assert saved[0].devices[0].learned["charge_overhead_w"] == pytest.approx(110, abs=15)


def _night(pv_w: float = 0.0) -> list[SlotInput]:
    """Five cheap hours, then a dear day of 15 hours."""
    return [
        SlotInput(
            start=START + i * SLOT, pv_w=pv_w if 40 <= i < 56 else 0.0, load_w=500.0,
            price=0.22 if i < 20 else 0.36, feed_in=0.08,
        )
        for i in range(80)
    ]


def test_grid_charge_is_bundled_at_gentle_power() -> None:
    """With the fixed loss the night charge takes few slots, at most a quarter of the capacity per hour."""
    plan = optimize(_night(), replace(BATTERY, charge_overhead_w=110.0), Settings(wear_ct_per_kwh=3))
    charging = [s.charge_w for s in plan.slots[:20] if s.charge_w > 50]
    energy = sum(charging) / 4

    assert energy > 1000
    assert len(charging) <= energy / 1250 + 1.01
    assert max(charging) <= 5001


def test_small_surplus_stores_less() -> None:
    """Of 300 W of surplus the fixed loss takes its full share, as it runs all the time."""
    inputs = _night(pv_w=800.0)
    settings = Settings(wear_ct_per_kwh=0, allow_grid_charge=False)
    without = optimize(inputs, BATTERY, settings)
    plan = optimize(inputs, replace(BATTERY, charge_overhead_w=110.0), settings)

    def stored(result: object) -> float:
        return result.slots[55].soc_wh - result.slots[39].soc_wh

    assert stored(without) == pytest.approx(4 * 300 * 0.93, abs=5)
    assert stored(plan) == pytest.approx(4 * (300 * 0.995 - 110), abs=5)


GATED = FlexLoad(name="tank", energy_wh=3000, max_power_w=2000, available=[True] * 80, uses_battery=False, unmet_cost=0.3, gate_battery_wh=12000)
SIGNALLED = [replace(slot, grid_signal=0.02 if i % 4 else -0.02) for i, slot in enumerate(_night(pv_w=6000.0))]


@pytest.mark.parametrize("inputs", [pytest.param(_night(pv_w=6000.0), id="costs"), pytest.param(SIGNALLED, id="grid-signal")])
def test_releases_and_charging_decided_in_turn_cost_the_same(inputs: list[SlotInput], monkeypatch: pytest.MonkeyPatch) -> None:
    """Deciding the releases first is only faster: against both at once the plan costs the same within a cent."""
    battery, settings = replace(BATTERY, charge_overhead_w=110.0), Settings(wear_ct_per_kwh=3)
    in_turn = optimize(inputs, battery, settings, [GATED])
    solve = optimizer.milp
    calls: list[int] = []

    def without_releases(*args: Any, **kwargs: Any) -> Any:
        # The first solve decides the releases; without its result everything is decided at once
        calls.append(1)
        return SimpleNamespace(x=None, message="") if len(calls) == 1 else solve(*args, **kwargs)

    monkeypatch.setattr(optimizer, "milp", without_releases)
    at_once = optimize(inputs, battery, settings, [GATED])

    assert in_turn.cost - in_turn.terminal_value == pytest.approx(at_once.cost - at_once.terminal_value, abs=0.01)


def test_plans_at_once_when_the_releases_do_not_work_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """Releases decided with the loss spread may leave no plan: then everything is decided together."""
    solve = optimizer.milp
    calls: list[int] = []

    def no_plan_with_releases(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return SimpleNamespace(x=None, message="infeasible") if len(calls) == 2 else solve(*args, **kwargs)

    monkeypatch.setattr(optimizer, "milp", no_plan_with_releases)
    plan = optimize(_night(), replace(BATTERY, charge_overhead_w=110.0), Settings(wear_ct_per_kwh=3), [GATED])

    assert len(plan.slots) == 80
