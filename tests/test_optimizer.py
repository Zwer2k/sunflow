"""Tests for the optimizer, load forecast and plan inputs."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sunflow.api.plan import plan_response
from sunflow.config.models import SunflowConfig
from sunflow.planning.load_forecast import build_load_forecast
from sunflow.planning.optimizer import (
    BatterySpec,
    Plan,
    PlanSlot,
    Settings,
    SlotInput,
    choose_action,
    optimize,
    simulate_self_consumption,
    smooth_actions,
)
from sunflow.planning.plan import PlanResult, build_inputs, daily_needs
from sunflow.planning.sources import ForecastPoint, PricePoint

BERLIN = ZoneInfo("Europe/Berlin")
START = datetime(2026, 10, 26, 22, 0, tzinfo=BERLIN)
SLOT = timedelta(minutes=15)

BATTERY = BatterySpec(
    capacity_wh=20000, soc_wh=2000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000
)


def _slots(hours: int, price: callable, pv: callable = lambda t: 0.0, load: float = 500) -> list[SlotInput]:
    return [
        SlotInput(start=START + i * SLOT, pv_w=pv(i), load_w=load, price=price(i), feed_in=0.08)
        for i in range(hours * 4)
    ]


def test_cheap_night_charging() -> None:
    """With a cheap window (Octopus Go style) the battery charges from the grid and is used later."""
    # 22-24 h expensive, 0-5 h cheap, then expensive again
    inputs = _slots(24, price=lambda i: 0.226 if 8 <= i < 28 else 0.326)

    plan = optimize(inputs, BATTERY, Settings(wear_ct_per_kwh=3))

    cheap_actions = {s.action for s in plan.slots[8:28]}
    assert "force_charge" in cheap_actions
    assert max(s.soc_wh for s in plan.slots) > BATTERY.soc_wh + 5000
    assert plan.savings > 0
    # Never below the minimum
    assert min(s.soc_wh for s in plan.slots) >= BATTERY.min_soc_wh - 1


def test_no_grid_charge_when_disabled() -> None:
    """Without permission and without PV the battery is not charged."""
    inputs = _slots(24, price=lambda i: 0.226 if 8 <= i < 28 else 0.326)

    plan = optimize(inputs, BATTERY, Settings(allow_grid_charge=False))

    assert all(s.charge_w < 1 for s in plan.slots)
    assert all(s.action != "force_charge" for s in plan.slots)


def test_wear_prevents_small_spreads() -> None:
    """A spread smaller than wear and losses is not worth a cycle."""
    inputs = _slots(24, price=lambda i: 0.30 if 8 <= i < 28 else 0.31)

    plan = optimize(inputs, BATTERY, Settings(wear_ct_per_kwh=3))

    assert all(s.action != "force_charge" for s in plan.slots)


def test_pv_surplus_is_self_consumption() -> None:
    """Charging from PV surplus needs no explicit command."""
    inputs = _slots(4, price=lambda i: 0.30, pv=lambda i: 3000.0)

    plan = optimize(inputs, BATTERY, Settings())

    assert plan.status
    assert {s.action for s in plan.slots} == {"auto"}
    assert plan.slots[-1].soc_wh > BATTERY.soc_wh


@pytest.mark.parametrize(
    ("pv", "load", "charge", "discharge", "expected"),
    [
        pytest.param(3000, 500, 2500, 0, ("auto", None), id="charge_from_surplus"),
        pytest.param(0, 500, 3000, 0, ("force_charge", 3000), id="grid_charge"),
        pytest.param(0, 500, 0, 500, ("auto", None), id="cover_deficit"),
        pytest.param(0, 500, 0, 0, ("hold", None), id="save_for_later"),
        pytest.param(0, 500, 0, 3000, ("force_discharge", 3000), id="export_from_battery"),
        pytest.param(0, 2000, 0, 800, ("limit_discharge", 800), id="cover_part_of_deficit"),
        pytest.param(4000, 500, 1000, 0, ("limit_charge", 1000), id="charge_less_and_export"),
    ],
)
def test_choose_action(pv: float, load: float, charge: float, discharge: float, expected: tuple) -> None:
    """Optimized flows map to the minimal control action."""
    assert choose_action(pv, load, charge, discharge, 100) == expected


def test_choose_action_full_battery() -> None:
    """A full battery exporting the surplus is plain self-consumption."""
    assert choose_action(4000, 500, 0, 0, 100, full=True) == ("auto", None)


def test_load_forecast() -> None:
    """Same day type wins, other hours fall back, no history gives the default."""
    monday_18 = datetime(2026, 10, 19, 16, 0, tzinfo=UTC)  # 18:00 local (CEST)
    history = [(monday_18 + timedelta(days=d), 1000.0 + d) for d in (0, 1, 2)]  # Mon-Wed
    history.append((datetime(2026, 10, 24, 16, 0, tzinfo=UTC), 3000.0))  # Saturday 18:00 local

    start = datetime(2026, 10, 26, 18, 0, tzinfo=BERLIN)  # Monday
    forecast = build_load_forecast(history, start, 1, BERLIN)
    assert forecast.points[0].power == pytest.approx(1001)  # weekday mean, not the Saturday
    assert forecast.history_hours == 4

    saturday = datetime(2026, 10, 31, 18, 0, tzinfo=BERLIN)
    # Only one Saturday sample: falls back to the mean of all days at 18:00
    assert build_load_forecast(history, saturday, 1, BERLIN).points[0].power == pytest.approx(1500.75)

    empty = build_load_forecast([], start, 1, BERLIN)
    assert empty.quality == "default"
    assert len(empty.points) == 4


def test_build_inputs_stops_with_prices() -> None:
    """The horizon ends where prices end; PV is resampled to 15 minutes."""
    prices = [PricePoint(start=START, end=START + timedelta(hours=2), price=0.3)]
    pv = [ForecastPoint(start=START, end=START + timedelta(hours=1), power=1200)]
    load = build_load_forecast([], START, 48, BERLIN)

    inputs = build_inputs(START, prices, pv, load, 0.08)

    assert len(inputs) == 8
    assert [i.pv_w for i in inputs[:5]] == [1200, 1200, 1200, 1200, 0]


def test_build_inputs_bridges_a_hole_in_the_prices() -> None:
    """One hour without a price is carried over as an estimate; the prices after it still count."""
    hour = timedelta(hours=1)
    prices = [
        PricePoint(start=START, end=START + hour, price=0.3),
        PricePoint(start=START + 2 * hour, end=START + 3 * hour, price=0.2),
    ]
    load = build_load_forecast([], START, 48, BERLIN)

    inputs = build_inputs(START, prices, [], load, 0.08)

    assert [(i.price, i.price_estimated) for i in inputs[3:9]] == [
        (0.3, False), (0.3, True), (0.3, True), (0.3, True), (0.3, True), (0.2, False),
    ]
    assert len(inputs) == 12


def _slot(action: str) -> PlanSlot:
    return PlanSlot(
        start=START, end=START + SLOT, pv_w=0, load_w=300, price=0.2, feed_in=0.08, charge_w=0, discharge_w=0,
        import_w=300, export_w=0, soc_wh=5000, action=action, action_power_w=None,
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param("HHAHHAAHHHH", "HHHHHHHHHHH", id="blips_bridged"),
        pytest.param("HHAAAHH", "HHAAAHH", id="long_enough_kept"),
        pytest.param("HHFHH", "HHFHH", id="force_untouched"),
        pytest.param("AHHF", "AHHF", id="different_neighbours"),
    ],
)
def test_smooth_actions(before: str, after: str) -> None:
    """Short auto/hold segments between equal neighbours are bridged."""
    names = {"H": "hold", "A": "auto", "F": "force_charge"}
    slots = [_slot(names[c]) for c in before]

    smooth_actions(slots)

    assert "".join({v: k for k, v in names.items()}[s.action] for s in slots) == after


def test_backup_reserve_is_kept() -> None:
    """With a backup reserve the battery is never drained below it."""
    battery = BatterySpec(capacity_wh=20000, soc_wh=15000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(24, price=lambda i: 0.35)

    plan = optimize(inputs, battery, Settings(reserve_wh=6000))

    assert min(s.soc_wh for s in plan.slots) >= 6000 - 1
    assert min(s.soc_wh for s in optimize(inputs, battery, Settings()).slots) < 6000


def _expensive_cheap_expensive(i: int) -> float:
    """22-24 h expensive, 0-5 h cheap, then expensive again."""
    return 0.226 if 8 <= i < 28 else 0.326


@pytest.mark.parametrize(
    ("tolerance", "charged_while_expensive"),
    [
        pytest.param(200.0, False, id="one-step-below-waits-for-the-cheap-slots"),
        pytest.param(0.0, True, id="without-tolerance-refilled-right-away"),
    ],
)
def test_reserve_tolerance(tolerance: float, charged_while_expensive: bool) -> None:
    """A battery that slipped one SoC step below the reserve is refilled in the cheap slots."""
    battery = replace(BATTERY, soc_wh=5800)
    inputs = _slots(24, price=_expensive_cheap_expensive)

    plan = optimize(inputs, battery, Settings(reserve_wh=6000, reserve_tolerance_wh=tolerance))

    assert (sum(s.charge_w for s in plan.slots[:8]) > 100) is charged_while_expensive
    assert plan.slots[27].soc_wh >= 6000 - 1


def test_standby_is_charged_ahead_in_cheap_slots() -> None:
    """The battery's own draw lowers the SoC while idle; the plan covers it in the cheap slots."""
    battery = replace(BATTERY, soc_wh=6000, standby_w=80)
    inputs = _slots(24, price=_expensive_cheap_expensive)

    plan = optimize(inputs, battery, Settings(reserve_wh=6000, reserve_tolerance_wh=200))

    # 80 W over the 17 expensive hours after the cheap slots, the tolerance at most below
    assert plan.slots[27].soc_wh >= 6000 + 80 * 17 - 200 - 1
    assert sum(s.charge_w for s in plan.slots[:8]) + sum(s.charge_w for s in plan.slots[28:]) < 1
    assert plan.slots[-1].soc_wh < plan.slots[27].soc_wh


def test_standby_without_a_way_to_charge() -> None:
    """At the discharge limit without grid charging the plan stays solvable."""
    battery = replace(BATTERY, standby_w=80)

    plan = optimize(_slots(6, price=lambda i: 0.3), battery, Settings(allow_grid_charge=False))

    assert plan.slots
    assert min(s.soc_wh for s in plan.slots) >= BATTERY.min_soc_wh - 1


def test_pv_absorption_exports_less() -> None:
    """Preferring PV absorption keeps room in the battery: less is exported."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=1000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    # Night 22-06 cheaper than the feed-in tariff: plain cost optimization fills the battery
    # from the grid and exports the PV surplus of the following day instead
    def price(i: int) -> float:
        return 0.05 if i < 32 else 0.40

    def pv(i: int) -> float:
        return 1500.0 if 40 <= i < 72 else 0.0

    inputs = _slots(30, price=price, pv=pv)
    exported = lambda plan: sum(s.export_w for s in plan.slots)  # noqa: E731

    balanced = optimize(inputs, battery, Settings(wear_ct_per_kwh=1))
    absorbing = optimize(inputs, battery, Settings(wear_ct_per_kwh=1, export_penalty_ct_per_kwh=5))

    assert exported(absorbing) < exported(balanced)


def test_import_cheaper_than_feed_in() -> None:
    """Import below the feed-in tariff must not lead to unbounded grid pass-through."""
    inputs = _slots(8, price=lambda i: 0.05, pv=lambda i: 2000.0)

    plan = optimize(inputs, BATTERY, Settings())

    assert plan.slots, plan.status
    assert all(min(s.import_w, s.export_w) < 1 for s in plan.slots)


def test_negative_prices_do_not_burn_energy() -> None:
    """At negative prices the battery is not charged and discharged at the same time."""
    inputs = _slots(8, price=lambda i: -0.10)

    plan = optimize(inputs, BATTERY, Settings())

    assert plan.slots, plan.status
    assert all(min(s.charge_w, s.discharge_w) < 1 for s in plan.slots)


def test_load_forecast_excludes_large_loads_and_scales() -> None:
    """A one-off EV charge is left out; the daily total follows the configured consumption."""
    day = datetime(2026, 10, 24, 0, 0, tzinfo=BERLIN)
    history = [(day + timedelta(hours=h), 400.0) for h in range(24)]
    history[1] = (history[1][0], 10900.0)  # EV charging 01:00-02:00

    start = datetime(2026, 10, 27, 0, 0, tzinfo=BERLIN)
    plain = build_load_forecast(history, start, 24, BERLIN)
    filtered = build_load_forecast(history, start, 24, BERLIN, large_load_w=3500)
    scaled = build_load_forecast(history, start, 24, BERLIN, large_load_w=3500, daily_kwh=14)

    def daily_kwh(forecast: object) -> float:
        return sum(p.power for p in forecast.points) / 4 / 1000

    assert daily_kwh(plain) == pytest.approx(23 * 0.4 + 10.9)
    assert filtered.excluded_hours == 1
    assert filtered.points[4].power == pytest.approx(400)  # 01:00 falls back to the other hours
    assert daily_kwh(filtered) == pytest.approx(9.6)
    assert daily_kwh(scaled) == pytest.approx(14)
    assert scaled.scaled_to_kwh == 14


def test_load_forecast_typical_day_without_history() -> None:
    """Without history the typical household day is scaled to the configured consumption."""
    forecast = build_load_forecast([], START, 24, BERLIN, daily_kwh=14)

    assert sum(p.power for p in forecast.points) / 4 / 1000 == pytest.approx(14)
    evening = max(forecast.points, key=lambda p: p.power)
    assert evening.start.astimezone(BERLIN).hour in (18, 19)


def test_subtract_loadpoints() -> None:
    """Measured loadpoint power is removed from the household load where available."""
    from sunflow.planning.load_forecast import subtract_loads

    t0 = datetime(2026, 10, 25, 0, 0, tzinfo=UTC)
    hour = timedelta(hours=1)
    history = [(t0, 11300.0), (t0 + hour, 400.0), (t0 + 2 * hour, 9000.0)]
    wallbox = [(t0, 10900.0), (t0 + hour, 0.0)]
    heater = [(t0, 100.0)]

    base, separated = subtract_loads(history, [wallbox, heater])

    assert base == [(t0, 300.0), (t0 + hour, 400.0), (t0 + 2 * hour, 9000.0)]
    assert separated == 2


def test_ev_charges_in_cheap_window() -> None:
    """A plugged-in EV gets its energy in the cheap slots; the battery is not used for it."""
    from sunflow.planning.optimizer import FlexLoad

    inputs = _slots(10, price=lambda i: 0.226 if 8 <= i < 28 else 0.326)
    ev = FlexLoad(name="Auto", energy_wh=10000, max_power_w=11000, available=[True] * 40)

    plan = optimize(inputs, BATTERY, Settings(), [ev])

    (result,) = plan.flex
    assert result.planned_wh == pytest.approx(10000)
    assert result.unmet_wh == pytest.approx(0, abs=1)
    charged_cheap = sum(s.flex_w["Auto"] for s in plan.slots[8:28]) / 4
    assert charged_cheap == pytest.approx(10000)
    # The battery does not cover the EV during the cheap window
    assert all(s.discharge_w < s.load_w + 1 for s in plan.slots[8:28])


def test_flex_unmet_when_not_available() -> None:
    """A load that cannot run leaves its need unmet but the plan stays solvable."""
    from sunflow.planning.optimizer import FlexLoad

    inputs = _slots(4, price=lambda i: 0.3)
    ev = FlexLoad(name="Auto", energy_wh=5000, max_power_w=11000, available=[False] * 16)

    plan = optimize(inputs, BATTERY, Settings(), [ev])

    assert plan.slots
    assert plan.flex[0].unmet_wh == pytest.approx(5000)


def test_heater_uses_pv_surplus() -> None:
    """A heater with a whole day to go runs in the PV surplus, not from the grid."""
    from sunflow.planning.optimizer import FlexLoad

    full = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(24, price=lambda i: 0.30, pv=lambda i: 4000.0 if 40 <= i < 64 else 0.0)
    heater = FlexLoad(name="Warmwasser", energy_wh=5600, max_power_w=3000, available=[True] * 96)

    plan = optimize(inputs, full, Settings(), [heater])

    assert sum(s.flex_w["Warmwasser"] for s in plan.slots[40:64]) / 4 == pytest.approx(5600, abs=10)
    assert plan.savings > 0


def test_surplus_export_is_smooth() -> None:
    """With a full battery and a heater, the PV surplus is not split into a zigzag."""
    from sunflow.planning.optimizer import FlexLoad

    full = BatterySpec(capacity_wh=10000, soc_wh=9900, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    pv = [0.0] * 36 + [2500.0] * 24 + [0.0] * 36
    inputs = _slots(24, price=lambda i: 0.30, pv=lambda i: pv[i])
    heater = FlexLoad(name="Warmwasser", energy_wh=2000, max_power_w=3000, available=[True] * 96)

    plan = optimize(inputs, full, Settings(), [heater])

    export = [s.export_w for s in plan.slots]
    steps = [b - a for a, b in zip(export, export[1:], strict=False) if abs(b - a) > 50]
    reversals = sum(1 for a, b in zip(steps, steps[1:], strict=False) if (a > 0) != (b > 0))
    # Export rises while the battery fills and falls once in the evening: no zigzag
    assert reversals <= 1


def _heater(**options: object) -> object:
    from sunflow.planning.optimizer import FlexLoad

    return FlexLoad(name="Last", energy_wh=4000, max_power_w=2000, available=[True] * 96, **options)


def test_pv_only_never_uses_grid() -> None:
    """A PV-only load runs only in the surplus; the rest stays unmet."""
    pv = [0.0] * 40 + [1500.0] * 8 + [0.0] * 48  # 2 h with 1 kW surplus = 2 kWh
    plan = optimize(_slots(24, price=lambda i: 0.10, pv=lambda i: pv[i]), BATTERY, Settings(), [_heater(pv_only=True)])

    assert all(s.flex_w["Last"] <= max(s.pv_w - s.load_w, 0) + 1 for s in plan.slots)
    assert plan.flex[0].planned_wh == pytest.approx(2000, abs=5)
    assert plan.flex[0].unmet_wh == pytest.approx(2000, abs=5)


def test_urgency_runs_early() -> None:
    """Fast charging starts right away even though later slots are cheaper."""
    plan = optimize(
        _slots(12, price=lambda i: 0.35 if i < 24 else 0.20), BATTERY, Settings(), [_heater(urgency=1.0)]
    )

    assert sum(s.flex_w["Last"] for s in plan.slots[:8]) / 4 == pytest.approx(4000, abs=5)


@pytest.mark.parametrize(
    ("now_price", "later_price"),
    [
        pytest.param(0.326, 0.226, id="fixed-day-and-night"),
        pytest.param(0.45, -0.10, id="dynamic-negative-later"),
    ],
)
def test_fast_starts_at_once_whatever_the_tariff_later(now_price: float, later_price: float) -> None:
    """"Sofort" charges from the first slot at full power, even when the tariff drops 12 h later."""
    from sunflow.planning.optimizer import FlexLoad
    from sunflow.planning.plan import FAST_URGENCY

    car = FlexLoad(name="Last", energy_wh=5800, max_power_w=11000, available=[True] * 96, urgency=FAST_URGENCY)
    plan = optimize(_slots(24, price=lambda i: now_price if i < 49 else later_price), BATTERY, Settings(), [car])

    assert [round(s.flex_w["Last"]) for s in plan.slots[:3]] == [11000, 11000, 1200]
    assert plan.flex[0].unmet_wh == pytest.approx(0, abs=1)


def test_alternative_heat_is_used_when_cheaper() -> None:
    """With district heating at 12 ct/kWh, grid power at 30 ct is not used for heating."""
    full = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=10000, max_charge_w=5000, max_discharge_w=5000)
    pv = [0.0] * 40 + [1500.0] * 8 + [0.0] * 48
    plan = optimize(
        _slots(24, price=lambda i: 0.30, pv=lambda i: pv[i]), full, Settings(allow_grid_charge=False),
        [_heater(unmet_cost=0.12)],
    )

    # With a full battery the surplus would be exported at 8 ct: heating with it beats 12 ct
    assert plan.flex[0].planned_wh == pytest.approx(2000, abs=50)
    assert plan.flex[0].unmet_wh == pytest.approx(2000, abs=50)


def test_battery_not_used_for_load() -> None:
    """Without permission the home battery does not discharge into the load."""
    full = BatterySpec(capacity_wh=20000, soc_wh=18000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(4, price=lambda i: 0.35)

    allowed = optimize(inputs, full, Settings(), [_heater()])
    denied = optimize(inputs, full, Settings(), [_heater(uses_battery=False)])

    assert sum(s.import_w for s in allowed.slots) < 100
    assert all(s.discharge_w <= s.load_w + 1 for s in denied.slots)
    assert sum(s.import_w for s in denied.slots) / 4 == pytest.approx(4000, abs=10)


@pytest.mark.parametrize(
    ("after", "hhmm", "expected"),
    [
        pytest.param(datetime(2026, 10, 24, 22, 0, tzinfo=BERLIN), "07:00", datetime(2026, 10, 25, 7, 0, tzinfo=BERLIN), id="next_morning_over_dst"),
        pytest.param(datetime(2026, 10, 26, 6, 0, tzinfo=BERLIN), "07:00", datetime(2026, 10, 26, 7, 0, tzinfo=BERLIN), id="same_day"),
        pytest.param(datetime(2026, 10, 26, 7, 0, tzinfo=BERLIN), "07:00", datetime(2026, 10, 27, 7, 0, tzinfo=BERLIN), id="exactly_now"),
    ],
)
def test_next_time(after: datetime, hhmm: str, expected: datetime) -> None:
    """Daily ready-by times resolve to the next local wall-clock time."""
    from sunflow.planning.plan import next_time

    result = next_time(hhmm, after, BERLIN)
    assert result == expected
    assert result.astimezone(BERLIN).hour == 7


def test_round_trip_efficiency_parameter(library: object) -> None:
    """Battery round trip is split per direction; the inverter adds to grid charging and discharging."""
    from types import SimpleNamespace

    from sunflow.config.models import DeviceConfig
    from sunflow.planning.plan import battery_spec

    device = DeviceConfig(
        ha_device_id="d_inv", profile="solax_modbus/sofar", profile_version=1, name="Sofar",
        parameters={"capacity_wh": 20000, "efficiency_pct": 93.7, "inverter_efficiency_pct": 96.5},
    )
    snapshot = SimpleNamespace(
        devices=[{"id": "d_inv"}],
        entities=[{"entity_id": "sensor.soc", "unique_id": "x_battery_capacity_total", "device_id": "d_inv"}],
        states={"sensor.soc": {"state": "50", "attributes": {"unit_of_measurement": "%"}}},
    )

    spec, problem = battery_spec(library.profiles["solax_modbus/sofar"], device, snapshot)

    assert problem is None
    # PV -> battery -> house: battery round trip and one inverter pass
    assert spec.efficiency_charge * spec.efficiency_discharge == pytest.approx(0.937 * 0.965)
    # Grid -> battery -> house: two inverter passes
    assert spec.efficiency_charge_grid * spec.efficiency_discharge == pytest.approx(0.937 * 0.965**2)


def test_battery_fills_before_export() -> None:
    """With more PV surplus than room, the battery is charged first and the rest exported later."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=5000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    pv = [0.0] * 32 + [2500.0] * 32 + [0.0] * 32  # 8 h with 2 kW surplus = 16 kWh, room 5 kWh
    plan = optimize(_slots(24, price=lambda i: 0.326, pv=lambda i: pv[i]), battery, Settings())

    first_hours = plan.slots[32:40]
    assert sum(s.export_w for s in first_hours) < 50
    assert all(s.charge_w > 1900 for s in first_hours)
    assert max(s.soc_wh for s in plan.slots) == pytest.approx(10000, abs=10)


def test_priority_between_loads() -> None:
    """With limited PV surplus the higher-priority load gets the energy."""
    full = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=10000, max_charge_w=5000, max_discharge_w=5000)
    pv = [0.0] * 40 + [1500.0] * 8 + [0.0] * 48  # 2 kWh surplus
    inputs = _slots(24, price=lambda i: 0.30, pv=lambda i: pv[i])
    from sunflow.planning.optimizer import FlexLoad

    def load(name: str, bonus: float) -> FlexLoad:
        return FlexLoad(name=name, energy_wh=2000, max_power_w=2000, available=[True] * 96, pv_only=True, priority_bonus=bonus)

    plan = optimize(inputs, full, Settings(), [load("A", 0.0), load("B", 0.001)])

    results = {r.name: r.planned_wh for r in plan.flex}
    assert results["B"] == pytest.approx(2000, abs=5)
    assert results["A"] == pytest.approx(0, abs=5)


@pytest.mark.parametrize(("below_battery", "load_gets"), [(False, 2000), (True, 0)])
def test_battery_position_in_priorities(below_battery: bool, load_gets: float) -> None:
    """A PV-only load ranked below the battery only gets surplus the battery cannot take."""
    from sunflow.planning.optimizer import FlexLoad

    room = BatterySpec(capacity_wh=10000, soc_wh=5000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    pv = [0.0] * 40 + [1500.0] * 8 + [0.0] * 48  # 2 kWh surplus, battery has room for it
    plan = optimize(
        _slots(24, price=lambda i: 0.30, pv=lambda i: pv[i]), room, Settings(),
        [FlexLoad(name="E-Bike", energy_wh=2000, max_power_w=2000, available=[True] * 96, pv_only=True, below_battery=below_battery)],
    )

    assert plan.flex[0].planned_wh == pytest.approx(load_gets, abs=10)


@pytest.mark.parametrize(
    ("reserve_wh", "expected"),
    [
        pytest.param(0.0, 0.0, id="no-reserve"),
        pytest.param(6000.0, 6000.0, id="backup-reserve"),
    ],
)
def test_plan_response_battery_limits(reserve_wh: float, expected: float) -> None:
    """The plan reports capacity, discharge limit and reserve for the SoC chart."""

    battery = BatterySpec(capacity_wh=20000, soc_wh=10000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    result = PlanResult(plan=Plan(status="optimal"), battery=battery, reserve_wh=reserve_wh)
    assert plan_response(result, SunflowConfig())["battery"] == {
        "capacity_wh": 20000,
        "min_soc_wh": 2000,
        "reserve_wh": expected,
        "reserve_dip_wh": [],
        "limit_wh": None,
        "full_charge_at": None,
        "last_full": None,
    }


def test_heater_reheats_every_day() -> None:
    """A heater heated on day one still uses the PV surplus of day two for that day's need."""
    from sunflow.planning.optimizer import FlexLoad

    full = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    sunny = lambda i: 4000.0 if 40 <= i % 96 < 64 else 0.0  # noqa: E731
    inputs = _slots(48, price=lambda i: 0.30, pv=sunny)
    heater = FlexLoad(
        name="Warmwasser", energy_wh=5000, max_power_w=3000, available=[True] * 192, later_needs=[(96, 192, 3500)]
    )

    plan = optimize(inputs, full, Settings(), [heater])

    assert sum(s.flex_w["Warmwasser"] for s in plan.slots[:96]) / 4 == pytest.approx(5000, abs=10)
    assert sum(s.flex_w["Warmwasser"] for s in plan.slots[136:160]) / 4 == pytest.approx(3500, abs=10)
    assert plan.flex[0].energy_wh == 8500
    assert plan.flex[0].unmet_wh == pytest.approx(0, abs=1)


@pytest.mark.parametrize(
    ("hours", "expected"),
    [
        pytest.param(48, [(96, 192, 3500)], id="second-day-fits"),
        pytest.param(40, [], id="second-day-cut-off"),
        pytest.param(72, [(96, 192, 3500), (192, 288, 3500)], id="two-more-days"),
    ],
)
def test_daily_needs(hours: int, expected: list[tuple[int, int, float]]) -> None:
    """Recurring needs only cover whole 24 h windows inside the horizon."""
    starts = [START + i * SLOT for i in range(hours * 4)]
    assert daily_needs(starts, START + timedelta(hours=24), 3500) == expected


def test_gate_waits_for_battery_level() -> None:
    """A load released at 80 % battery only takes PV once the battery got there."""
    from sunflow.planning.optimizer import FlexLoad

    battery = BatterySpec(capacity_wh=10000, soc_wh=2000, min_soc_wh=1000, max_charge_w=3000, max_discharge_w=3000)
    inputs = _slots(24, price=lambda i: 0.30, pv=lambda i: 5000.0 if 32 <= i < 72 else 0.0)
    heater = FlexLoad(
        name="Warmwasser", energy_wh=4000, max_power_w=3000, available=[True] * 96,
        unmet_cost=0.12, gate_battery_wh=8000,
    )

    plan = optimize(inputs, battery, Settings(), [heater])

    running = [t for t, s in enumerate(plan.slots) if s.flex_w["Warmwasser"] > 10]
    assert running
    # Released in the slot by whose end the battery holds the level
    assert all(plan.slots[t].soc_wh >= 8000 - 1 for t in running)
    assert all(plan.slots[t].import_w >= plan.slots[t].flex_w["Warmwasser"] - 1 for t in running if t < 40)


def test_gate_at_the_charge_limit_leaves_nothing_for_export() -> None:
    """Battery level of the gate = charge limit: the slot that fills the battery gives the rest to the heater."""
    from sunflow.planning.optimizer import FlexLoad

    battery = BatterySpec(capacity_wh=20000, soc_wh=17760, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(2, price=lambda i: 0.326, pv=lambda i: 2400.0 if i < 4 else 0.0, load=1200)
    heater = FlexLoad(
        name="Warmwasser", energy_wh=8000, max_power_w=2800, available=[True] * 8,
        unmet_cost=0.228, pv_only=True, uses_battery=False, below_battery=True, gate_battery_wh=18000,
    )

    plan = optimize(inputs, battery, Settings(soc_limit_wh=18000), [heater])

    assert plan.slots[0].export_w == pytest.approx(0, abs=1)
    assert plan.slots[0].flex_w["Warmwasser"] > 100


def test_gate_waits_for_vehicle() -> None:
    """A load released after the vehicle got its energy runs after the car in the PV surplus."""
    from sunflow.planning.optimizer import FlexLoad

    full = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(24, price=lambda i: 0.30, pv=lambda i: 3500.0 if 40 <= i < 72 else 0.0)
    car = FlexLoad(name="Auto", energy_wh=6000, max_power_w=3000, available=[True] * 96, unmet_cost=0.12)
    heater = FlexLoad(
        name="Warmwasser", energy_wh=3000, max_power_w=3000, available=[True] * 96, unmet_cost=0.12,
        priority_bonus=0.01, gate_after=[("Auto", 6000)],
    )

    plan = optimize(inputs, full, Settings(), [car, heater])

    car_done = next(t for t in range(96) if sum(s.flex_w["Auto"] for s in plan.slots[: t + 1]) / 4 >= 6000 - 1)
    assert all(s.flex_w["Warmwasser"] < 10 for s in plan.slots[: car_done + 1])
    assert plan.flex[1].planned_wh > 1000


@pytest.mark.parametrize(
    ("conditions", "fast", "battery_wh", "after"),
    [
        pytest.param([("battery", 80.0)], set(), 16000.0, [], id="battery"),
        pytest.param([("ev", 90.0)], set(), None, [("Auto", 20 * 400.0)], id="vehicle"),
        pytest.param([("ev", 95.0)], set(), None, [("Auto", 20 * 400.0)], id="vehicle-above-target"),
        pytest.param([("battery", 80.0), ("ev", 90.0)], {"ww"}, None, [], id="fast-ignores"),
    ],
)
def test_with_conditions(
    conditions: list[tuple[str, float]], fast: set[str], battery_wh: float | None, after: list[tuple[str, float]]
) -> None:
    """Priority conditions become gates on the planned loads."""
    from sunflow.config.models import DeviceConfig, PriorityCondition
    from sunflow.planning.optimizer import FlexLoad
    from sunflow.planning.plan import with_conditions

    devices = [
        DeviceConfig(id="ev", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Auto"),
        DeviceConfig(id="ww", ha_device_id="y", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser"),
    ]
    config = SunflowConfig(
        devices=devices,
        priorities=["battery", "ev", "ww"],
        priority_conditions={"ww": [PriorityCondition(device_id=d, min_pct=p) for d, p in conditions]},
    )
    loads = {
        "ev": FlexLoad(name="Auto", energy_wh=10000, max_power_w=11000, available=[True] * 4),
        "ww": FlexLoad(name="Warmwasser", energy_wh=3000, max_power_w=2800, available=[True] * 4),
    }
    # Car at 70 %, target 90 %, 400 Wh per %
    result = with_conditions(config, loads, {"ev": (70.0, 90.0, 400.0)}, 20000.0, fast=fast)

    assert result["ww"].gate_battery_wh == battery_wh
    assert result["ww"].gate_after == after
    assert not result["ev"].gated


@pytest.mark.parametrize(
    ("condition", "expected_car", "battery_wh", "after"),
    [
        # 100 % with a 98 % charge limit would never be met: it counts at the limit
        pytest.param(("battery", 100.0), False, 19600.0, [], id="battery above its charge limit"),
        pytest.param(("battery", 78.0), False, 15600.0, [], id="battery in 1 % steps"),
        pytest.param(("ev", 90.0), True, None, [], id="car only expected back"),
        pytest.param(("ev", 90.0), False, None, [("Auto", 20 * 400.0)], id="car plugged in"),
    ],
)
def test_conditions_that_can_be_met(
    condition: tuple[str, float], expected_car: bool, battery_wh: float | None, after: list[tuple[str, float]]
) -> None:
    """Limits the battery cannot reach or a car away cannot hold back do not block a load for good."""
    from sunflow.config.models import DeviceConfig, OptimizerConfig, PriorityCondition
    from sunflow.planning.optimizer import FlexLoad
    from sunflow.planning.plan import with_conditions

    devices = [
        DeviceConfig(id="ev", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Auto"),
        DeviceConfig(id="ww", ha_device_id="y", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser"),
    ]
    config = SunflowConfig(
        devices=devices,
        optimizer=OptimizerConfig(max_soc_pct=98.0),
        priorities=["battery", "ev", "ww"],
        priority_conditions={"ww": [PriorityCondition(device_id=condition[0], min_pct=condition[1])]},
    )
    loads = {
        "ev": FlexLoad(name="Auto", energy_wh=10000, max_power_w=11000, available=[True] * 4, expected=expected_car),
        "ww": FlexLoad(name="Warmwasser", energy_wh=3000, max_power_w=2800, available=[True] * 4),
    }
    result = with_conditions(config, loads, {"ev": (70.0, 90.0, 400.0)}, 20000.0)

    assert result["ww"].gate_battery_wh == battery_wh
    assert result["ww"].gate_after == after


def test_battery_gate_waits_for_vehicle() -> None:
    """A battery ranked below the car only charges from PV once the car got its energy."""
    from sunflow.planning.optimizer import FlexLoad

    battery = BatterySpec(capacity_wh=10000, soc_wh=1000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(24, price=lambda i: 0.30, pv=lambda i: 4000.0 if 40 <= i < 72 else 0.0)
    car = FlexLoad(name="Auto", energy_wh=6000, max_power_w=3000, available=[True] * 96, unmet_cost=0.12)

    plan = optimize(inputs, battery, Settings(battery_gate_after=(("Auto", 6000.0),)), [car])

    car_done = next(t for t in range(96) if sum(s.flex_w["Auto"] for s in plan.slots[: t + 1]) / 4 >= 6000 - 1)
    assert all(s.charge_w <= s.import_w + 1 for s in plan.slots[: car_done + 1])
    assert max(s.soc_wh for s in plan.slots) > 3000


def test_with_conditions_hot_water_tank() -> None:
    """The car can wait for the hot water tank (°C); the battery for both."""
    from sunflow.config.models import DeviceConfig, PriorityCondition
    from sunflow.planning.optimizer import FlexLoad
    from sunflow.planning.plan import storage_gates, with_conditions

    config = SunflowConfig(
        devices=[
            DeviceConfig(id="ww", ha_device_id="y", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser"),
            DeviceConfig(id="ev", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Auto"),
        ],
        priorities=["ww", "ev", "battery"],
        priority_conditions={
            "ev": [PriorityCondition(device_id="ww", min_pct=55)],
            "battery": [PriorityCondition(device_id="ww", min_pct=60), PriorityCondition(device_id="ev", min_pct=80)],
        },
    )
    loads = {
        "ww": FlexLoad(name="Warmwasser", energy_wh=5000, max_power_w=2800, available=[True] * 4),
        "ev": FlexLoad(name="Auto", energy_wh=10000, max_power_w=11000, available=[True] * 4),
    }
    # Tank at 45 °C of 60 °C with 349 Wh per K; car at 70 % of 90 % with 400 Wh per %
    storages = {"ww": (45.0, 60.0, 349.0), "ev": (70.0, 90.0, 400.0)}

    assert with_conditions(config, loads, storages, 20000.0)["ev"].gate_after == [("Warmwasser", 10 * 349.0)]
    assert storage_gates(config, "battery", loads, storages) == (("Warmwasser", 15 * 349.0), ("Auto", 10 * 400.0))


def test_baseline_runs_optional_loads_on_pv_only() -> None:
    """Without Sunflow a heater with district heating only uses surplus; heating covers the rest."""
    from sunflow.planning.optimizer import FlexLoad

    full = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(24, price=lambda i: 0.30, pv=lambda i: 1500.0 if 40 <= i < 48 else 0.0)
    heater = FlexLoad(name="Warmwasser", energy_wh=5000, max_power_w=3000, available=[True] * 96, unmet_cost=0.12)

    plan = optimize(inputs, full, Settings(), [heater])

    # 2 h with 1 kW surplus: 2 kWh from PV, 3 kWh by district heating at 12 ct
    assert plan.baseline_alternative_cost == pytest.approx(3 * 0.12, abs=0.01)
    assert plan.alternative_cost == pytest.approx(plan.flex[0].unmet_wh / 1000 * 0.12)
    assert plan.savings >= -0.01


@pytest.mark.parametrize(
    ("days", "saturday_kwh", "scaled"),
    [
        # Short history: the setting is the start value, every calendar day adds up to it
        pytest.param(5, 14.0, True, id="start-value"),
        # A week or more: the measured hourly means count (weekend 800 W x 24 h)
        pytest.param(14, 19.2, False, id="own-history"),
    ],
)
def test_daily_consumption_is_a_start_value(days: int, saturday_kwh: float, scaled: bool) -> None:
    """The daily consumption setting scales the forecast only while the history is short."""
    monday = datetime(2026, 10, 19, 0, 0, tzinfo=BERLIN)
    # Weekdays use 400 W, the weekend 800 W: day types with different shapes
    history = [
        ((monday + timedelta(days=d, hours=h)).astimezone(UTC), 800.0 if d % 7 >= 5 else 400.0)
        for d in range(days)
        for h in range(24)
    ]
    start = datetime(2026, 10, 30, 12, 0, tzinfo=BERLIN)  # Friday noon, horizon into the weekend

    forecast = build_load_forecast(history, start, 48, BERLIN, daily_kwh=14)

    saturday = [p.power for p in forecast.points if p.start.date() == datetime(2026, 10, 31).date()]
    assert sum(saturday) / 4 / 1000 == pytest.approx(saturday_kwh, rel=0.01)
    assert (forecast.scaled_to_kwh is not None) == scaled
    assert (forecast.history_daily_kwh is not None) == (not scaled)


def test_grid_charging_needs_more_spread_than_pv_charging() -> None:
    """With inverter losses on grid charging, a spread that pays for PV storage does not pay from the grid."""
    battery = BatterySpec(
        capacity_wh=10000, soc_wh=1000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000,
        efficiency_charge=0.97, efficiency_charge_grid=0.97 * 0.9, efficiency_discharge=0.97 * 0.9,
    )
    # Cheap 0.25 at night, 0.30 in the evening: 0.25 / (0.97 * 0.9 * 0.97 * 0.9) = 0.33 > 0.30
    inputs = _slots(24, price=lambda i: 0.25 if i < 20 else 0.30)

    plan = optimize(inputs, battery, Settings(wear_ct_per_kwh=0))

    assert max(s.charge_w for s in plan.slots) < 1


async def test_last_valid_value_skips_unknown() -> None:
    """The newest numeric state wins; "unknown" entries are skipped."""
    from sunflow.planning.plan import last_valid_value

    class Client:
        async def command(self, msg_type: str, **data: object) -> dict:
            return {"sensor.soc": [{"s": "11", "lu": 1000.0}, {"s": "10", "lu": 2000.0}, {"s": "unknown", "lu": 3000.0}]}

    value, since = await last_valid_value(Client(), "sensor.soc", timedelta(hours=6))

    assert value == 10
    assert since == datetime.fromtimestamp(2000, UTC)
    assert await last_valid_value(Client(), None, timedelta(hours=6)) is None


def test_charge_limit_for_battery_care() -> None:
    """The battery stays below the care limit; at the limit the surplus is exported with charging limited."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=5000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(12, price=lambda i: 0.30, pv=lambda i: 4000.0)

    plan = optimize(inputs, battery, Settings(soc_limit_wh=8000))

    assert max(s.soc_wh for s in plan.slots) <= 8000 + 1
    assert plan.slots[-1].action == "limit_charge"


def test_due_full_charge_lifts_the_limit() -> None:
    """When a full charge is due, the battery reaches full at the target slot from PV."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=5000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(12, price=lambda i: 0.30, pv=lambda i: 4000.0 if i < 40 else 0.0)

    plan = optimize(inputs, battery, Settings(soc_limit_wh=8000, full_charge_slot=39))

    assert plan.slots[39].soc_wh >= 10000 * 0.98 - 1
    assert all(s.import_w < 1 for s in plan.slots[:40])


async def test_battery_care_targets_end_of_pv_on_due_day() -> None:
    """Limit from the settings; a due full charge aims at the last PV surplus slot of the due day."""
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from sunflow.config.models import OptimizerConfig
    import sunflow.planning.plan as plan_module

    tz = ZoneInfo("Europe/Berlin")
    config = SunflowConfig(optimizer=OptimizerConfig(max_soc_pct=90, full_charge_every_days=14))
    battery = BatterySpec(capacity_wh=20000, soc_wh=5000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    # Two days; PV surplus 08:00-15:45 local each day
    begin = datetime(2026, 10, 26, 0, 0, tzinfo=tz)
    inputs = [
        SlotInput(start=(begin + i * SLOT).astimezone(UTC), pv_w=3000.0 if 32 <= i % 96 < 64 else 0.0, load_w=500, price=0.3, feed_in=0.08)
        for i in range(192)
    ]

    async def last_full(client: object, entity: object, days: int) -> datetime:
        # Last full 13 days ago at noon: due tomorrow
        return (begin - timedelta(days=13)).replace(hour=12).astimezone(UTC)

    original = plan_module.last_full_charge
    plan_module.last_full_charge = last_full
    try:
        care = await plan_module.battery_care(
            None, config, {"roles": {}}, SimpleNamespace(ha_device_id="x", role_overrides={}),
            SimpleNamespace(devices=[], entities=[], states={}), battery, inputs, tz,
        )
    finally:
        plan_module.last_full_charge = original

    assert care.limit_wh == 18000
    assert care.full_charge_slot == 96 + 63  # tomorrow 15:45, the last slot with surplus
    assert "Vollladung fällig" in care.notes[0]


def test_cheapest_window_end() -> None:
    """The overdue full charge aims at the end of the first cheapest block (e.g. the night tariff)."""
    from sunflow.planning.plan import cheapest_window_end

    inputs = _slots(24, price=lambda i: 0.226 if 4 <= i < 24 else 0.326)

    assert cheapest_window_end(inputs) == 23


def test_overdue_full_charge_from_grid() -> None:
    """Overdue and without PV, the battery is charged full from the grid in the cheap slots."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=2000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(24, price=lambda i: 0.226 if 4 <= i < 24 else 0.326)

    plan = optimize(
        inputs, battery, Settings(allow_grid_charge=True, soc_limit_wh=9000, full_charge_slot=23, full_charge_penalty=2.0)
    )

    assert plan.slots[23].soc_wh >= 10000 * 0.98 - 1
    # Charged in the cheap window only
    assert all(s.charge_w < 1 for s in plan.slots[:4])


async def test_battery_care_overdue_uses_grid(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not full for longer than allowed: grid charge at the cheapest time, with a hint."""
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from sunflow.config.models import OptimizerConfig
    import sunflow.planning.plan as plan_module

    async def never_full(client: object, entity: object, days: int) -> None:
        return None

    monkeypatch.setattr(plan_module, "last_full_charge", never_full)
    config = SunflowConfig(optimizer=OptimizerConfig(full_charge_every_days=14, full_charge_grid_after_days=21))
    battery = BatterySpec(capacity_wh=20000, soc_wh=5000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(24, price=lambda i: 0.226 if 4 <= i < 24 else 0.326)

    care = await plan_module.battery_care(
        None, config, {"roles": {}}, SimpleNamespace(ha_device_id="x", role_overrides={}),
        SimpleNamespace(devices=[], entities=[], states={}), battery, inputs, ZoneInfo("Europe/Berlin"),
    )

    assert care.from_grid
    assert care.full_charge_slot == 23
    assert "überfällig" in care.notes[0]


@pytest.mark.parametrize(
    ("first_soc_wh", "target"),
    [
        pytest.param(20000, None, id="just_full"),
        pytest.param(19800, 71, id="almost_full"),
    ],
)
async def test_full_charge_is_done_once_the_battery_is_full(
    monkeypatch: pytest.MonkeyPatch, first_soc_wh: float, target: int | None
) -> None:
    """Full now ends the due full charge at once and stays known while the statistics lag behind."""
    from sunflow.config.models import OptimizerConfig
    import sunflow.planning.plan as plan_module

    monkeypatch.setattr(plan_module, "_query_cache", {})
    config = SunflowConfig(optimizer=OptimizerConfig(full_charge_every_days=14))
    battery = BatterySpec(
        capacity_wh=20000, soc_wh=first_soc_wh, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000
    )
    inputs = _slots(24, price=_night_tariff, pv=lambda i: 3000.0 if 48 <= i < 72 else 0.0)

    first = await _due_care(monkeypatch, config, battery, inputs)
    later = await _due_care(monkeypatch, config, replace(battery, soc_wh=19700), inputs)

    assert first.full_charge_slot == target
    assert later.full_charge_slot == target


def test_blocked_slots_charge_no_grid_for_the_full_charge() -> None:
    """A full charge with the grid blocked stays short rather than buy at the normal price."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=5000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    inputs = _slots(12, price=lambda i: 0.30)

    plan = optimize(
        inputs, battery, Settings(allow_grid_charge=True, full_charge_slot=23, grid_charge_blocked=frozenset(range(24)))
    )

    assert all(s.charge_w < 1 for s in plan.slots[:24])


def _night_tariff(i: int) -> float:
    """22:00-06:00 local cheap (START is 22:00)."""
    return 0.226 if i % 96 < 32 else 0.326


async def _due_care(monkeypatch: pytest.MonkeyPatch, config: SunflowConfig, battery: BatterySpec, inputs: list[SlotInput]):
    from types import SimpleNamespace

    import sunflow.planning.plan as plan_module

    async def due_now(client: object, entity: object, days: int) -> datetime:
        return (START - timedelta(days=14)).astimezone(UTC)

    monkeypatch.setattr(plan_module, "last_full_charge", due_now)
    return await plan_module.battery_care(
        None, config, {"roles": {}}, SimpleNamespace(ha_device_id="x", role_overrides={}),
        SimpleNamespace(devices=[], entities=[], states={}), battery, inputs, BERLIN,
    )


@pytest.mark.parametrize(
    ("soc_wh", "pv_w", "target", "blocked"),
    [
        # Weak PV: full in the first night, the next day's surplus still fits
        pytest.param(10000, lambda i: 1000.0 if 48 <= i < 64 else 0.0, 31, frozenset(), id="first_night"),
        # A full battery after the first night would feed in the next day: the second night
        pytest.param(2000, lambda i: 1500.0 if 48 <= i < 72 else 0.0, 127, frozenset(range(32, 96)), id="second_night"),
    ],
)
async def test_full_charge_without_pv_waits_for_the_cheap_tariff(
    monkeypatch: pytest.MonkeyPatch, soc_wh: float, pv_w: callable, target: int, blocked: frozenset[int]
) -> None:
    """PV does not fill the battery: the full charge moves to the end of a cheap window, never the normal price."""
    from sunflow.config.models import OptimizerConfig

    config = SunflowConfig(optimizer=OptimizerConfig(full_charge_every_days=14))
    battery = BatterySpec(capacity_wh=20000, soc_wh=soc_wh, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)

    care = await _due_care(monkeypatch, config, battery, _slots(72, price=_night_tariff, pv=pv_w))

    assert care.full_charge_slot == target
    assert not care.from_grid
    assert "günstigen Tarif" in care.notes[0]
    # The normal price of the day in between is blocked for grid charging
    assert care.grid_blocked == blocked


@pytest.mark.parametrize(
    ("price", "allow_grid_charge"),
    [
        pytest.param(lambda i: 0.30, True, id="no_cheap_tariff"),
        pytest.param(_night_tariff, False, id="grid_charging_off"),
    ],
)
async def test_full_charge_without_pv_or_cheap_tariff_waits(
    monkeypatch: pytest.MonkeyPatch, price: callable, allow_grid_charge: bool
) -> None:
    """Without enough PV and without a usable cheap tariff no full charge is planned yet."""
    from sunflow.config.models import OptimizerConfig

    config = SunflowConfig(optimizer=OptimizerConfig(full_charge_every_days=14, allow_grid_charge=allow_grid_charge))
    battery = BatterySpec(capacity_wh=20000, soc_wh=10000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)

    care = await _due_care(monkeypatch, config, battery, _slots(72, price=price))

    assert care.full_charge_slot is None
    assert "wartet" in care.notes[0]


def test_cautious_pv_charges_more_from_the_grid() -> None:
    """Planning towards the pessimistic PV forecast stores more cheap night energy."""
    import math

    battery = BatterySpec(capacity_wh=10000, soc_wh=1000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000,
                          efficiency_charge=math.sqrt(0.95), efficiency_discharge=math.sqrt(0.95))
    # Night cheap, day expensive; PV expected 3 kW but only 1 kW in the pessimistic case
    def inputs(pv: float) -> list[SlotInput]:
        return [
            SlotInput(start=START + i * SLOT, pv_w=pv if 32 <= i < 64 else 0.0, load_w=1500, price=0.20 if i < 24 else 0.35, feed_in=0.08)
            for i in range(96)
        ]

    def night_charge(pv: float) -> float:
        plan = optimize(inputs(pv), battery, Settings(wear_ct_per_kwh=1))
        return sum(s.charge_w for s in plan.slots[:24]) / 4

    expected = night_charge(3000)
    cautious = night_charge(3000 - 0.7 * (3000 - 1000))
    assert cautious > expected


def test_autarky_minimizes_grid_import() -> None:
    """With a cheap night and an expensive evening, autarky discharges right away and never grid charges."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=4000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    # Night 0.22 (slots 0-19), evening 0.40 (20-39), load 1 kW
    inputs = [
        SlotInput(start=START + i * SLOT, pv_w=0.0, load_w=1000, price=0.22 if i < 20 else 0.40, feed_in=0.08)
        for i in range(40)
    ]

    def imported(settings: Settings) -> float:
        plan = optimize(inputs, battery, settings)
        assert all(s.import_w <= s.load_w + 1 for s in plan.slots)  # no grid charging
        return sum(s.import_w for s in plan.slots) / 4

    cheapest = imported(Settings(allow_grid_charge=False))
    autarky = imported(Settings(allow_grid_charge=False, import_penalty_ct_per_kwh=100))
    # The battery covers 3 kWh either way; autarky does not hold it back for the evening
    assert autarky <= cheapest + 1


def test_grid_friendly_shaves_the_midday_export_peak() -> None:
    """With an export limit the battery charges in the PV peak instead of first thing in the morning."""
    battery = BatterySpec(capacity_wh=10000, soc_wh=1000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    # PV ramps up to 6 kW at noon (slot 24) and down again; 500 W load
    inputs = [
        SlotInput(start=START + i * SLOT, pv_w=max(6000 - abs(i - 24) * 400, 0), load_w=500, price=0.30, feed_in=0.08)
        for i in range(48)
    ]

    def peak_export(settings: Settings) -> float:
        return max(s.export_w for s in optimize(inputs, battery, settings).slots)

    assert peak_export(Settings(export_soft_limit_w=2500)) <= 2500 + 1
    assert peak_export(Settings()) > 2500


FULL = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)


@pytest.mark.parametrize(
    ("feed_in", "curtailable", "limit", "expected"),
    [
        pytest.param(-0.05, 3000, None, 3000, id="negative-feed-in-limits"),
        pytest.param(-0.05, 1500, None, 1500, id="only-the-curtailable-part"),
        pytest.param(0.08, 3000, None, 0, id="paid-feed-in-exports"),
        pytest.param(0.0, 3000, None, 0, id="free-export-is-no-reason"),
        pytest.param(0.08, 3000, 2000, 1500, id="above-grid-friendly-limit"),
    ],
)
def test_curtailment(feed_in: float, curtailable: float, limit: float | None, expected: float) -> None:
    """PV is limited only when exporting it costs, and only on plants that can be limited."""
    inputs = [
        SlotInput(start=START + i * SLOT, pv_w=4000, load_w=500, price=0.3, feed_in=feed_in, curtailable_w=curtailable)
        for i in range(8)
    ]
    plan = optimize(inputs, FULL, Settings(export_soft_limit_w=limit))
    assert plan.slots[0].curtail_w == pytest.approx(expected, abs=1)
    assert plan.slots[0].export_w == pytest.approx(3500 - expected, abs=1)


def _daily_pv(start: datetime, kwh_per_day: list[float]) -> list[ForecastPoint]:
    """Hourly PV between 08:00 and 16:00 local with the given energy per day."""
    points = []
    for day, kwh in enumerate(kwh_per_day):
        for hour in range(8, 16):
            begin = start + timedelta(days=day, hours=hour)
            points.append(ForecastPoint(start=begin, end=begin + timedelta(hours=1), power=kwh * 1000 / 8))
    return points


@pytest.mark.parametrize(
    ("mode", "pv_kwh", "load_w", "lifted"),
    [
        pytest.param("always", [30, 3, 30], 1000, False, id="always-keeps-the-limit"),
        pytest.param("unless_poor_days", [30, 3, 30], 1000, True, id="poor-tomorrow-lifts-it"),
        pytest.param("unless_poor_days", [30, 30, 3, 30], 1000, True, id="poor-in-two-days-lifts-it"),
        pytest.param("unless_poor_days", [30, 30, 30, 3], 1000, False, id="poor-day-too-far-ahead"),
        pytest.param("unless_poor_days", [3, 30, 30], 1000, False, id="poor-today-does-not-count"),
        # 12 kWh a day, 3 from PV: the 14 kWh below the limit cover the rest
        pytest.param("unless_poor_days", [20, 3, 20], 500, True, id="battery-below-the-limit-covers-it"),
    ],
)
async def test_charge_limit_lifted_before_poor_pv_days(mode: str, pv_kwh: list[float], load_w: float, lifted: bool) -> None:
    """With "unless_poor_days" a poor day ahead lifts the limit for PV; for the grid only if the battery below it falls short."""
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from sunflow.config.models import OptimizerConfig
    import sunflow.planning.plan as plan_module

    tz = ZoneInfo("Europe/Berlin")
    config = SunflowConfig(optimizer=OptimizerConfig(max_soc_pct=80, max_soc_mode=mode, poor_days_ahead=2, backup_reserve=False))
    battery = BatterySpec(capacity_wh=20000, soc_wh=5000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    begin = datetime(2026, 10, 26, 0, 0, tzinfo=tz)
    inputs = [SlotInput(start=begin + i * SLOT, pv_w=0.0, load_w=load_w, price=0.3, feed_in=0.08) for i in range(192)]
    care = await plan_module.battery_care(
        None, config, {"roles": {}}, SimpleNamespace(ha_device_id="x", role_overrides={}),
        SimpleNamespace(states={}, devices=[], entities=[]), battery, inputs, tz, _daily_pv(begin, pv_kwh),
    )
    assert (care.limit_wh is None) == lifted
    assert (care.poor_day is not None) == lifted
    # 12 kWh a day with 3 from PV fit below the limit: the grid stays below it
    assert care.grid_limit_wh == (16000 if load_w == 500 and lifted else None)


def test_high_soc_aging_charges_just_in_time() -> None:
    """With calendar aging the battery charges late in the cheap window instead of standing high for hours."""
    # Cheap 0-5 h (slots 8-27), expensive afterwards
    inputs = _slots(24, price=lambda i: 0.226 if 8 <= i < 28 else 0.326)

    plain = optimize(inputs, BATTERY, Settings(wear_ct_per_kwh=3))
    aging = optimize(inputs, BATTERY, Settings(wear_ct_per_kwh=3, high_soc_wh=8000, high_soc_ct_per_kwh_h=0.1))

    def first_charge(plan: Plan) -> int:
        return next(t for t, s in enumerate(plan.slots) if s.charge_w > 1000)

    assert first_charge(plain) == 8
    assert first_charge(aging) > 8
    # The same energy is stored for the expensive hours
    assert aging.slots[27].soc_wh == pytest.approx(plain.slots[27].soc_wh)
    assert sum(s.soc_wh for s in aging.slots[8:28]) < sum(s.soc_wh for s in plain.slots[8:28])


def test_high_soc_aging_settings() -> None:
    """The threshold follows the capacity; switched off it is not planned."""
    from sunflow.config.models import OptimizerConfig
    from sunflow.planning.plan import optimizer_settings

    battery = BatterySpec(capacity_wh=20000, soc_wh=5000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    on = optimizer_settings(SunflowConfig(optimizer=OptimizerConfig(high_soc_threshold_pct=75)), battery)
    off = optimizer_settings(SunflowConfig(optimizer=OptimizerConfig(high_soc_aging=False)), battery)

    assert (on.high_soc_wh, on.high_soc_ct_per_kwh_h) == (15000, 0.1)
    assert off.high_soc_wh is None


@pytest.mark.parametrize(
    ("excluded", "history", "shown"),
    [
        pytest.param(1, 672, False, id="a-rare-peak"),
        pytest.param(13, 672, False, id="two-percent"),
        pytest.param(20, 672, True, id="many"),
        pytest.param(6, 48, True, id="short-history"),
    ],
)
def test_large_load_notice(excluded: int, history: int, shown: bool) -> None:
    """Rare peaks are left out silently; only many such hours ask for a consumer to be set up."""
    from sunflow.planning.load_forecast import LoadForecast
    from sunflow.planning.plan import large_load_notice

    load = LoadForecast(points=[], history_hours=history, quality="day_type", excluded_hours=excluded)

    assert (large_load_notice(load, 3500.0) is not None) is shown
    assert large_load_notice(load, None) is None


def test_on_off_load_runs_at_full_power() -> None:
    """A charger on a switched socket is planned off or at least half its power, never spread thin."""
    from sunflow.planning.optimizer import ON_OFF_MIN_SHARE, FlexLoad

    # Weak sun all day: spreading 400 Wh at a fraction of 143 W would be the cheapest continuous plan
    inputs = _slots(24, price=lambda i: 0.326, pv=lambda i: 600.0 if 32 <= i < 64 else 0.0)
    bike = FlexLoad(name="E-Bike", energy_wh=400, max_power_w=143, available=[True] * 96, on_off=True)

    plan = optimize(inputs, BATTERY, Settings(), [bike])

    powers = [s.flex_w["E-Bike"] for s in plan.slots]
    assert sum(powers) / 4 == pytest.approx(400, abs=1)
    assert all(p < 1 or p >= ON_OFF_MIN_SHARE * 143 - 0.5 for p in powers)


def test_on_off_load_charges_in_one_block() -> None:
    """In an equally cheap night window the charger runs in one piece, not switched on several times."""
    from sunflow.planning.optimizer import FlexLoad

    inputs = _slots(24, price=lambda i: 0.226 if i < 20 else 0.326)
    bike = FlexLoad(name="E-Bike", energy_wh=400, max_power_w=143, available=[True] * 96, on_off=True)

    plan = optimize(inputs, BATTERY, Settings(), [bike])

    on = [s.flex_w["E-Bike"] >= 1 for s in plan.slots]
    switched_on = sum(1 for t, running in enumerate(on) if running and (t == 0 or not on[t - 1]))
    assert switched_on == 1
    assert sum(on[:20]) == sum(on)




def _charger_plan(running: bool) -> list[int]:
    """Slots a battery charger runs in at equal night prices (cheap until slot 20)."""
    from sunflow.planning.optimizer import FlexLoad
    from sunflow.planning.plan import CHARGER_START_COST

    inputs = _slots(10, price=lambda i: 0.226 if i < 20 else 0.326)
    bike = FlexLoad(
        name="E-Bike", energy_wh=280, max_power_w=140, available=[True] * 40, uses_battery=False,
        on_off=True, running=running, start_cost=CHARGER_START_COST,
    )
    plan = optimize(inputs, BATTERY, Settings(), [bike])
    return [i for i, s in enumerate(plan.slots) if s.flex_w.get("E-Bike", 0) > 1]


def test_charger_charges_in_one_block() -> None:
    """At equal night prices a battery charger is one block within the cheap hours, not pieces."""
    on = _charger_plan(running=False)

    assert on == list(range(on[0], on[0] + len(on)))
    assert on[-1] < 20


def test_running_charger_goes_on() -> None:
    """Switched on already: it goes on now instead of stopping and starting again later."""
    on = _charger_plan(running=True)

    assert on == list(range(len(on)))


# Grid signal of the night that showed the pause (€/kWh): a little dearer right after now
CAR_NIGHT_SIGNAL = [-0.061, -0.060, -0.064, -0.061, -0.066, -0.070, -0.071, -0.074, -0.077, -0.078,
                    -0.081, -0.084, -0.088, -0.086, -0.089, -0.089]


def _car_plan(restart_wh: float, running: bool) -> list[int]:
    """Slots an 11 kW car charges 30 kWh in at a flat night price with the grid signal."""
    from dataclasses import replace

    from sunflow.planning.optimizer import FlexLoad

    inputs = [
        replace(slot, grid_signal=CAR_NIGHT_SIGNAL[i] if i < 16 else -0.09)
        for i, slot in enumerate(_slots(6, price=lambda i: 0.2262 if i < 16 else 0.3262))
    ]
    car = FlexLoad(
        name="Auto", energy_wh=30000, max_power_w=11000, available=[i < 20 for i in range(24)],
        uses_battery=False, running=running, restart_wh=restart_wh, min_power_w=4140,
    )
    plan = optimize(inputs, BATTERY, Settings(), [car])
    return [i for i, s in enumerate(plan.slots) if s.flex_w.get("Auto", 0) > 1]


@pytest.mark.parametrize(
    ("restart_wh", "running", "first"),
    [
        pytest.param(2000.0, True, 0, id="charging-goes-on"),
        pytest.param(2000.0, False, 5, id="one-block-later"),
        pytest.param(0.0, True, 5, id="no-restart-cost-pauses"),
    ],
)
def test_car_restart_cost(restart_wh: float, running: bool, first: int) -> None:
    """A restart costs the car heating its battery again: a few cents of grid signal are no reason to pause."""
    on = _car_plan(restart_wh, running)

    assert on == list(range(first, first + len(on)))
    assert on[-1] < 16


# Grid signal of the night that showed 11 kW, then 1.4 kW, then 11 kW again (€/kWh)
CAR_MIXED_SIGNAL = [-0.0108, -0.0144, -0.0148, -0.0150, -0.0158, -0.0150, -0.0176, -0.0141, -0.0143,
                    -0.0137, -0.0142, -0.0139, -0.0134, -0.0141, -0.0136, -0.0139, -0.0159, -0.0150, -0.0144]


def _car_powers(overhead_w: float, wear_full: float) -> list[float]:
    """Powers an 11 kW car charges 26.7 kWh with at a flat night price and a slightly varying grid signal."""
    from dataclasses import replace

    from sunflow.planning.optimizer import FlexLoad

    inputs = [
        replace(slot, grid_signal=CAR_MIXED_SIGNAL[i] if i < 19 else -0.014)
        for i, slot in enumerate(_slots(6, price=lambda i: 0.2262 if i < 19 else 0.3262))
    ]
    car = FlexLoad(
        name="Auto", energy_wh=26667, max_power_w=11000, available=[i < 19 for i in range(24)],
        uses_battery=False, restart_wh=2000, min_power_w=1380, overhead_w=overhead_w, wear_full=wear_full,
    )
    plan = optimize(inputs, BATTERY, Settings(), [car])
    return [s.flex_w.get("Auto", 0.0) for s in plan.slots[:19]]


def test_charge_overhead_keeps_the_car_at_full_power() -> None:
    """Drawn while charging at any power: a few tenths of a cent of grid signal are no reason for 1.4 kW in between."""
    without = _car_powers(0.0, 0.0)
    powers = _car_powers(300.0, 0.0)

    assert any(1 < p < 2000 for p in without)
    charging = [i for i, p in enumerate(powers) if p > 1]
    assert charging == list(range(charging[0], charging[-1] + 1))
    assert sum(1 for p in powers if 1 < p < 10900) <= 1
    assert sum(powers) / 4 == pytest.approx(26667, abs=50)


@pytest.mark.parametrize(
    ("wear_full", "most"),
    [
        pytest.param(0.0, 11000.0, id="no-wear-full-power"),
        pytest.param(0.1, 9000.0, id="dear-wear-less-power"),
    ],
)
def test_fast_charging_wear_lowers_the_power(wear_full: float, most: float) -> None:
    """Wear rising with the power: with enough time it is worth charging slower, despite the overhead."""
    powers = _car_powers(300.0, wear_full)

    assert max(powers) <= most + 1
    assert sum(powers) / 4 == pytest.approx(26667, abs=50)


def test_condition_on_an_unknown_vehicle_keeps_the_gate_closed() -> None:
    """A car plugged in but not recognized yet: hot water waiting for it gets no PV or battery energy."""
    from sunflow.config.models import DeviceConfig, PriorityCondition
    from sunflow.planning.optimizer import BatterySpec, FlexLoad, SlotInput, optimize
    from sunflow.planning.plan import with_conditions

    devices = [
        DeviceConfig(id="ev", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Auto"),
        DeviceConfig(id="ww", ha_device_id="y", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser"),
    ]
    config = SunflowConfig(
        devices=devices,
        priorities=["battery", "ev", "ww"],
        priority_conditions={"ww": [PriorityCondition(device_id="ev", min_pct=80)]},
    )
    loads = {"ww": FlexLoad(name="Warmwasser", energy_wh=1000, max_power_w=2800, available=[True] * 4, pv_only=True)}

    result = with_conditions(config, loads, {}, 20000.0, {"ev"})

    assert result["ww"].gate_closed
    slots = [SlotInput(start=START + timedelta(minutes=15 * t), pv_w=5000, load_w=300, price=0.3, feed_in=0.08) for t in range(4)]
    battery = BatterySpec(capacity_wh=10000, soc_wh=10000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
    plan = optimize(slots, battery, Settings(), [result["ww"]])
    # Whatever it gets comes from the grid at the same time, none of the PV surplus
    assert all(slot.flex_w["Warmwasser"] <= slot.import_w + 1e-6 for slot in plan.slots)


@pytest.mark.parametrize("share", [1.0, 2 / 15])
def test_nothing_to_optimise_saves_nothing_whatever_is_left_of_the_running_slot(share: float) -> None:
    """Empty battery, flat price, no PV: plan and baseline cost the same, also late in the quarter hour."""
    plan = optimize(_slots(4, lambda t: 0.30, load=4000), BATTERY, Settings(first_slot_share=share))

    assert plan.baseline_cost == pytest.approx(plan.cost, abs=0.005)




def _night_then_sun(pv_low: float | None, sun_slots: int = 24, morning_load: float = 500.0) -> list[SlotInput]:
    """22:00 to 22:00: PV from 07:00 to 13:00 (p10 as given for sun_slots), the load from 07:00 to 08:00 as given."""
    return [
        SlotInput(
            start=START + i * SLOT, pv_w=5000.0 if 36 <= i < 60 else 0.0,
            load_w=morning_load if 36 <= i < 40 else 500.0, price=0.30, feed_in=0.08,
            pv_low_w=None if pv_low is None else pv_low if 36 <= i < 36 + sun_slots else 0.0,
        )
        for i in range(96)
    ]


RESERVE_BATTERY = BatterySpec(capacity_wh=20000, soc_wh=6000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)


@pytest.mark.parametrize(
    ("pv_low", "sun_slots", "at", "expected"),
    [
        pytest.param(4000.0, 24, 36, 4000.0, id="morning with safe sun ahead: down to the lowest level"),
        pytest.param(4000.0, 24, 0, 0.0, id="evening: reserve kept"),
        pytest.param(4000.0, 24, 12, 0.0, id="night before sunrise: reserve kept"),
        pytest.param(4000.0, 24, 60, 0.0, id="after the sun: reserve kept"),
        pytest.param(None, 24, 36, 0.0, id="no pessimistic forecast: reserve kept"),
        # p10 surplus of 300 W after the factor for the load in the 7 slots after 07:00
        pytest.param(925.0, 8, 36, 7 * 300 * 0.95 * 0.25, id="little safe sun: only that much"),
    ],
)
def test_reserve_dips(pv_low: float | None, sun_slots: int, at: int, expected: float) -> None:
    """The reserve may be undercut in a day's PV phase as far as that day's pessimistic PV surely fills it back."""
    from sunflow.planning.plan import reserve_dips

    dips = reserve_dips(_night_then_sun(pv_low, sun_slots), RESERVE_BATTERY, 6000.0, 2000.0, BERLIN)

    assert dips[at] == pytest.approx(expected)


@pytest.mark.parametrize(
    ("flexible", "lowest"),
    [
        pytest.param(True, 2000.0, id="flexible: the battery covers the morning load"),
        pytest.param(False, 6000.0, id="fixed reserve: the grid covers it"),
    ],
)
def test_morning_load_at_the_reserve(flexible: bool, lowest: float) -> None:
    """At the reserve in the morning a large load takes the battery, not the grid; the sun refills it the same day."""
    from sunflow.planning.plan import reserve_dips

    inputs = _night_then_sun(4000.0, morning_load=7000.0)
    dips = tuple(reserve_dips(inputs, RESERVE_BATTERY, 6000.0, 2000.0, BERLIN)) if flexible else ()

    plan = optimize(inputs, RESERVE_BATTERY, Settings(reserve_wh=6000, reserve_dip_wh=dips, allow_grid_charge=False))

    soc = [s.soc_wh for s in plan.slots]
    assert min(soc) >= lowest - 1
    assert (sum(s.import_w for s in plan.slots[36:40]) < 100) == flexible
    assert soc[59] >= 6000 - 1


def _night_then_dull_day(soc_wh: float, signal: bool) -> list[SlotInput]:
    """Cheap night (slots 4-23), a dull day with a little surplus (slots 40-55), as on Dec 12."""
    from dataclasses import replace

    inputs = _slots(24, price=lambda i: 0.226 if 4 <= i < 24 else 0.326, pv=lambda i: 1500.0 if 40 <= i < 56 else 0.0, load=500)
    return [replace(slot, grid_signal=(-0.10 if 4 <= i < 24 else -0.06) if signal else 0.0) for i, slot in enumerate(inputs)]


@pytest.mark.parametrize(
    ("soc_wh", "night_top"),
    [
        pytest.param(8000, 19000, id="grid-charges-up-to-the-limit"),
        pytest.param(19500, 19500, id="above-the-limit-at-dusk-no-grid-charge"),
    ],
)
def test_grid_stays_below_the_limit_lifted_for_pv(soc_wh: float, night_top: float) -> None:
    """Limit lifted for PV only: the grid charges at most to the limit, PV may fill above it."""
    battery = BatterySpec(capacity_wh=20000, soc_wh=soc_wh, min_soc_wh=2000, max_charge_w=10000, max_discharge_w=10000)
    inputs = _night_then_dull_day(soc_wh, signal=False)

    plan = optimize(inputs, battery, Settings(wear_ct_per_kwh=0.0, grid_soc_limit_share=0.95))

    assert max(s.soc_wh for s in plan.slots[:40]) <= night_top + 1
    assert max(s.soc_wh for s in plan.slots[40:56]) > 19000


@pytest.mark.parametrize(
    ("wear", "charges"),
    [
        pytest.param(0.0617, False, id="night-saves-nothing-after-wear"),
        pytest.param(0.0, True, id="night-saves-without-wear"),
    ],
)
def test_grid_signal_never_costs_money(wear: float, charges: bool) -> None:
    """The grid signal only picks among equally cheap plans: it never charges from the grid at a loss."""
    battery = BatterySpec(capacity_wh=20000, soc_wh=6000, min_soc_wh=2000, max_charge_w=10000, max_discharge_w=10000)
    inputs = _night_then_dull_day(6000, signal=True)

    plan = optimize(inputs, battery, Settings(wear_ct_per_kwh=wear * 100))

    # Wh from the grid at night (a few hundred Wh may shift at equal cost)
    assert (sum(s.charge_w for s in plan.slots[4:24]) / 4 > 1000) == charges


CAP_BATTERY = BatterySpec(
    capacity_wh=10000, soc_wh=1000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000
)
CAP_DAY = [
    SlotInput(
        start=START + i * SLOT,
        pv_w=max(8000 - abs(i - 32) * 320, 0),
        load_w=500,
        price=0.30,
        feed_in=0.08,
    )
    for i in range(64)
]
CAP_FULL_BATTERY = replace(CAP_BATTERY, soc_wh=10000)


def _capped_kwh(plan: Plan) -> float:
    return sum(s.capped_w for s in plan.slots) / 4000


@pytest.mark.parametrize(
    "cap", [pytest.param(3000, id="3kw"), pytest.param(4800, id="4_8kw")]
)
def test_a_feed_in_cap_is_never_exceeded(cap: int) -> None:
    """No slot exports more than the fixed feed-in limit."""
    plan = optimize(CAP_DAY, CAP_BATTERY, Settings(export_cap_w=cap))

    assert all(s.export_w <= cap + 1 for s in plan.slots)


def test_the_battery_keeps_room_for_the_peak_above_the_cap() -> None:
    """The battery takes the PV peak above the cap, so nothing is cut and the cost stays the same."""
    free = optimize(CAP_DAY, CAP_BATTERY, Settings())
    plan = optimize(CAP_DAY, CAP_BATTERY, Settings(export_cap_w=4800))

    peak = [s for s in plan.slots if s.pv_w - s.load_w > 4800]
    assert _capped_kwh(plan) == pytest.approx(0, abs=0.01)
    assert any(s.charge_w > 1000 for s in peak)
    assert plan.cost == pytest.approx(free.cost, abs=0.01)


def test_what_nothing_takes_above_the_cap_is_lost() -> None:
    """With a full battery the PV above the cap is cut and the power still adds up."""
    plan = optimize(CAP_DAY, CAP_FULL_BATTERY, Settings(export_cap_w=4800))

    assert _capped_kwh(plan) == pytest.approx(4.56, abs=0.1)
    assert all(
        s.pv_w - s.capped_w + s.import_w + s.discharge_w
        == pytest.approx(s.load_w + s.charge_w + s.export_w, abs=1)
        for s in plan.slots
    )


def test_a_cap_never_reached_changes_nothing() -> None:
    """A cap far above any export leaves the plan exactly as without a cap."""
    free = optimize(CAP_DAY, CAP_BATTERY, Settings())
    plan = optimize(CAP_DAY, CAP_BATTERY, Settings(export_cap_w=20000))

    assert [round(s.export_w) for s in plan.slots] == [round(s.export_w) for s in free.slots]
    assert [round(s.soc_wh) for s in plan.slots] == [round(s.soc_wh) for s in free.slots]
    assert all(s.capped_w == 0 for s in plan.slots)


def test_savings_count_what_the_cap_would_have_cost() -> None:
    """The baseline without Sunflow also suffers the cap, so the savings include it."""
    plan = optimize(CAP_DAY, CAP_BATTERY, Settings(export_cap_w=4800))

    capped_cost, _ = simulate_self_consumption(CAP_DAY, CAP_BATTERY, export_cap_w=4800)
    free_cost, _ = simulate_self_consumption(CAP_DAY, CAP_BATTERY)
    assert plan.baseline_cost > plan.cost + 0.3
    assert capped_cost > free_cost


def test_nothing_is_cut_while_importing_pays() -> None:
    """The inverter only cuts PV while it feeds in, never in a slot that imports."""
    inputs = [replace(slot, price=-0.05, feed_in=0.0) for slot in CAP_DAY]
    # Room and power enough to take the grid's paid energy on top of all PV: cutting PV would let it import even more
    hungry = BatterySpec(capacity_wh=200000, soc_wh=1000, min_soc_wh=1000, max_charge_w=12000, max_discharge_w=5000)

    plan = optimize(inputs, hungry, Settings(export_cap_w=4800))

    assert not any(s.import_w > 1 and s.capped_w > 1 for s in plan.slots)
    assert sum(s.import_w for s in plan.slots) > 0


@pytest.mark.parametrize(
    ("pv_w", "price", "highest_wh"),
    [
        # 20 kWh of sun: it fills the battery whatever the limit says
        pytest.param(5000.0, lambda i: 0.3, 10000, id="pv-fills-it"),
        pytest.param(0.0, lambda i: 0.1 if i < 16 else 0.4, 8000, id="grid-keeps-to-the-limit"),
    ],
)
def test_charge_limit_of_a_battery_that_cannot_limit(pv_w: float, price: callable, highest_wh: float) -> None:
    """The plan shows what will happen: PV goes above the limit, grid charging does not."""
    inputs = _slots(12, price=price, pv=lambda i: pv_w if i < 16 else 0.0)
    battery = BatterySpec(
        capacity_wh=10000, soc_wh=5000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000, limits_charge=False
    )
    plan = optimize(inputs, battery, Settings(soc_limit_wh=8000))
    assert max(slot.soc_wh for slot in plan.slots) == pytest.approx(highest_wh, abs=20)
