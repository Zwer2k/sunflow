"""Tests for explaining why the plan keeps the battery from covering the house."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sunflow.planning.explain import HoldReason, hold_reasons
from sunflow.planning.optimizer import BatterySpec, FlexLoad, Plan, Settings, SlotInput, optimize

START = datetime(2026, 10, 26, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))
SLOT = timedelta(minutes=15)
BATTERY = BatterySpec(capacity_wh=10000, soc_wh=6000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
BIG_BATTERY = BatterySpec(capacity_wh=20000, soc_wh=15000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)


def _inputs(load_w: float, price_of: Callable[[int], float]) -> list[SlotInput]:
    return [SlotInput(start=START + i * SLOT, pv_w=0.0, load_w=load_w, price=price_of(i), feed_in=0.08) for i in range(72)]


def _flat(load_w: float = 400.0) -> list[SlotInput]:
    return _inputs(load_w, lambda _i: 0.30)


def _reasons(plan: Plan, battery: BatterySpec, buffers: dict[int, float] | None = None, apart: frozenset[str] = frozenset()) -> list[HoldReason]:
    return hold_reasons(
        plan.slots, buffers=buffers or {}, floor_wh=battery.min_soc_wh, max_discharge_w=battery.max_discharge_w, apart=apart, start_soc_wh=battery.soc_wh
    )


def _cheap_night() -> tuple[Plan, BatterySpec]:
    def price(i: int) -> float:
        return 0.20 if 24 <= i < 44 else 0.40 if 44 <= i < 60 else 0.32

    return optimize(_inputs(600.0, price), BATTERY, Settings(allow_grid_charge=False)), BATTERY


def test_dearer_hours_later_explain_the_hold() -> None:
    """The battery is kept for the dearer morning, told per price: the evening and the cheap night apart."""
    plan, battery = _cheap_night()
    reasons = _reasons(plan, battery)
    berlin = ZoneInfo("Europe/Berlin")
    assert [(r.start, r.end, r.kind, round(r.price, 2)) for r in reasons] == [
        (datetime(2026, 10, 26, 21, 45, tzinfo=berlin), datetime(2026, 10, 27, 0, 0, tzinfo=berlin), "dearer", 0.32),
        (datetime(2026, 10, 27, 0, 0, tzinfo=berlin), datetime(2026, 10, 27, 5, 0, tzinfo=berlin), "dearer", 0.2),
    ]
    # The battery covers the early evening, then part of one slot, in the cheap night nothing
    assert [r.partly for r in reasons] == [True, False]
    assert [r.kept_wh for r in reasons] == [pytest.approx(1250, abs=100), pytest.approx(2526, abs=100)]
    assert all(r.later_wh == pytest.approx(2400, abs=100) and r.later_price == pytest.approx(0.4, abs=0.01) for r in reasons)
    assert all(r.consumers == [] for r in reasons)


@pytest.mark.parametrize(
    ("battery", "kind", "kept_wh", "tolerance"),
    [
        pytest.param(BIG_BATTERY, "consumer", 8000, 100, id="big_battery_the_car_alone_is_the_cause"),
        # Empty before the car is full: only what it holds until then is kept from the car
        pytest.param(BATTERY, "consumer", 2758, 100, id="small_battery_only_what_it_holds"),
    ],
)
def test_car_apart_from_the_battery(battery: BatterySpec, kind: str, kept_wh: float, tolerance: float) -> None:
    """A car that shall not draw from the battery is named as the cause only when the battery could have covered it."""
    car = FlexLoad(name="Auto", energy_wh=8000, max_power_w=3700, available=[8 <= i < 48 for i in range(72)], uses_battery=False)
    plan = optimize(_flat(), battery, Settings(allow_grid_charge=False), flex=[car])
    reasons = _reasons(plan, battery, apart=frozenset({"Auto"}))
    assert len(reasons) == 1
    assert reasons[0].kind == kind
    assert reasons[0].consumers == ["Auto"]
    assert reasons[0].kept_wh == pytest.approx(kept_wh, abs=tolerance)


def test_car_apart_time_window() -> None:
    """The hold for the car lasts as long as the car is plugged in."""
    car = FlexLoad(name="Auto", energy_wh=8000, max_power_w=3700, available=[8 <= i < 48 for i in range(72)], uses_battery=False)
    plan = optimize(_flat(), BIG_BATTERY, Settings(allow_grid_charge=False), flex=[car])
    reason = _reasons(plan, BIG_BATTERY, apart=frozenset({"Auto"}))[0]
    assert reason.start == START + 8 * SLOT
    assert reason.end == START + 48 * SLOT


def test_buffer_for_a_poor_day() -> None:
    """Energy kept back as a buffer is explained by the buffer."""
    plan = optimize(_flat(), BATTERY, Settings(allow_grid_charge=False, buffer=((60, 3000.0, 0.5),)))
    reasons = _reasons(plan, BATTERY, buffers={60: 3000.0})
    assert len(reasons) == 1
    reason = reasons[0]
    assert reason.kind == "buffer"
    assert reason.buffer_wh == 3000
    assert reason.end_wh == pytest.approx(4000, abs=50)
    assert reason.open_end is False
    assert reason.until == START + 61 * SLOT


def test_small_ties_at_the_same_price_are_not_told() -> None:
    """At one price all along, short pauses of the discharge make no difference and are left out."""
    plan = optimize(_flat(), BATTERY, Settings(allow_grid_charge=False))
    assert _reasons(plan, BATTERY) == []


def test_energy_left_at_the_end_is_valued_at_the_mean_price() -> None:
    """Without wear the plan keeps the battery to the end at one price all along: told as making no difference."""
    plan = optimize(_flat(), BATTERY, Settings(allow_grid_charge=False, wear_ct_per_kwh=0))
    assert [reason.kind for reason in _reasons(plan, BATTERY)] == ["same"]


def test_grid_charge_is_no_hold() -> None:
    """The slots in which the battery charges from the grid are never part of a hold."""

    def price(i: int) -> float:
        return 0.10 if 8 <= i < 24 else 0.40

    battery = replace(BATTERY, soc_wh=1000)
    plan = optimize(_inputs(600.0, price), battery, Settings(wear_ct_per_kwh=0))
    reasons = _reasons(plan, battery)
    charging = [s for s in plan.slots if s.charge_w > 100]
    assert charging
    assert all(not (r.start <= s.start < r.end) for r in reasons for s in charging)


def test_as_dict_for_the_api() -> None:
    """The API form has ISO times, whole Wh and the other fields unchanged."""
    plan, battery = _cheap_night()
    reason = _reasons(plan, battery)[0]
    data = reason.as_dict()
    assert all(isinstance(data[key], str) for key in ("start", "end", "until"))
    assert isinstance(data["kept_wh"], int)
    assert data["kind"] == reason.kind
    assert data["consumers"] == reason.consumers
    assert data["partly"] == reason.partly
    assert data["open_end"] == reason.open_end
