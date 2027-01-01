"""Tests for heating a tank through against legionella."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sunflow.config.models import ControlSettings, DeviceConfig, FlexSettings, SunflowConfig
from sunflow.planning.legionella import LegionellaWatch, Run, plan_runs, show_runs, with_runs
from sunflow.planning.one_time import SLOT
from sunflow.planning.optimizer import FlexLoad, PlanSlot, SlotInput
from sunflow.planning.plan import FlexInfo

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)
ROD = DeviceConfig(id="ww", ha_device_id="manual:ww", profile="generic/switch", profile_version=1, name="Warmwasser", kind="heater")
# 2 kW, 250 Wh/K: 10 K take 1.25 h
CHEAP_FROM = 40


def _config(legionella_c: float | None = 60, controlled: bool = True) -> SunflowConfig:
    return SunflowConfig(
        devices=[ROD], planning={"ww": FlexSettings(strategy="pv_only", legionella_c=legionella_c)},
        control=ControlSettings(enabled=True, devices={"ww": controlled}),
    )


def _info(level: float = 50) -> FlexInfo:
    return FlexInfo(
        device_id="ww", name="Warmwasser", kind="heater", current=level, target=50, unit="°C", need_wh=0, deadline=None,
        max_power_w=2000, wh_per_unit=250, reason="Ziel bereits erreicht",
    )


def _inputs(hours: int = 48) -> list[SlotInput]:
    """Two hours of cheap power from slot 40 on."""
    return [
        SlotInput(start=NOW + i * SLOT, pv_w=0, load_w=300, price=0.1 if CHEAP_FROM <= i < CHEAP_FROM + 8 else 0.3, feed_in=0.08)
        for i in range(hours * 4)
    ]


def _hot(tmp_path: Path, age: timedelta) -> LegionellaWatch:
    """A tank last seen at 61 °C age ago."""
    watch = LegionellaWatch(tmp_path)
    watch.observe(_config(), {"ww": 61}, NOW - age)
    return watch


@pytest.mark.parametrize(
    ("age", "first"),
    [
        pytest.param(timedelta(days=6), CHEAP_FROM, id="due tomorrow: the cheap hours before"),
        pytest.param(timedelta(days=6, hours=18), 0, id="due in six hours: before the cheap ones"),
        pytest.param(timedelta(days=9), 0, id="overdue: now"),
    ],
)
def test_runs_at_the_cheapest_time_before_it_is_due(tmp_path: Path, age: timedelta, first: int) -> None:
    """The run lies before the deadline, in the cheapest hours there; equal prices: the earliest."""
    info = _info()

    runs, warnings = plan_runs(_config(), [info], _inputs(), _hot(tmp_path, age), NOW, UTC)

    assert runs == {"ww": Run(name="Warmwasser", first=first, count=5, power_w=2000)}
    assert warnings == []
    assert (info.reason, info.legionella_start) == (None, NOW + first * SLOT)


@pytest.mark.parametrize(
    ("config", "age", "warnings"),
    [
        pytest.param(_config(), timedelta(days=1), 0, id="not due within the plan"),
        pytest.param(_config(None), timedelta(days=9), 0, id="not switched on by the user"),
        pytest.param(_config(controlled=False), timedelta(days=9), 1, id="Sunflow does not control the rod"),
    ],
)
def test_no_run(tmp_path: Path, config: SunflowConfig, age: timedelta, warnings: int) -> None:
    """Without the user's switch nothing is heated, and a run nobody carries out is not promised."""
    info = _info()

    runs, said = plan_runs(config, [info], _inputs(), _hot(tmp_path, age), NOW, UTC)

    assert (runs, len(said), info.reason) == ({}, warnings, "Ziel bereits erreicht")


def test_first_run_within_a_day(tmp_path: Path) -> None:
    """Just switched on nobody knows when the tank was last hot."""
    runs, _ = plan_runs(_config(), [_info()], _inputs(), LegionellaWatch(tmp_path), NOW, UTC)

    assert runs["ww"].first == CHEAP_FROM


def test_goes_on_until_hot(tmp_path: Path) -> None:
    """Begun at an expensive hour it is not put off again, over a restart too, and ends with the temperature."""
    _, _ = plan_runs(_config(), [_info()], _inputs(), _hot(tmp_path, timedelta(days=9)), NOW, UTC)
    later = NOW + timedelta(minutes=30)
    watch = LegionellaWatch(tmp_path)
    info = _info(56)

    runs, _ = plan_runs(_config(), [info], [replace(i, start=i.start + timedelta(minutes=30)) for i in _inputs()], watch, later, UTC)

    assert (runs["ww"].first, runs["ww"].count, info.fast) == (0, 2, True)
    assert watch.observe(_config(), {"ww": 59.5}, later) is False
    assert watch.observe(_config(), {"ww": 60}, later) is True
    assert watch.of("ww", later).reached == later


def test_gives_up_what_it_cannot_reach(tmp_path: Path) -> None:
    """A thermostat at 55 °C: a warning instead of heating on for ever, and another try a day later."""
    watch = _hot(tmp_path, timedelta(days=9))
    plan_runs(_config(), [_info()], _inputs(), watch, NOW, UTC)
    later = NOW + timedelta(hours=5)

    assert watch.observe(_config(), {"ww": 55}, later) is True
    runs, warnings = plan_runs(_config(), [_info(55)], [replace(i, start=i.start + timedelta(hours=5)) for i in _inputs()], watch, later, UTC)

    assert runs["ww"].first == 24 * 4
    assert "60 °C" in warnings[0]


def test_run_belongs_to_the_tank_in_the_plan() -> None:
    """The battery is planned with the run, and the plan shows and carries it out as the tank's."""
    run = Run(name="Warmwasser", first=1, count=2, power_w=2000)
    need = FlexLoad(name="Warmwasser", energy_wh=500, max_power_w=2000, available=[True] * 4)

    inputs, (own,) = with_runs(_inputs(1), [need], {"ww": run})
    slots = [
        PlanSlot(
            start=i.start, end=i.start + SLOT, pv_w=0, load_w=i.load_w, price=0.3, feed_in=0.08, import_w=i.load_w, export_w=0,
            charge_w=0, discharge_w=0, soc_wh=0, action="auto", action_power_w=None,
        )
        for i in inputs
    ]
    show_runs(slots, {"ww": run})

    assert [i.load_w for i in inputs] == [300, 2300, 2300, 300]
    assert own.available == [True, False, False, True]
    assert [(s.load_w, s.flex_w.get("Warmwasser", 0)) for s in slots] == [(300, 0), (300, 2000), (300, 2000), (300, 0)]
