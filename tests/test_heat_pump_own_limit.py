"""The heat pump limits its flow itself (design/heat_pump.md, 4): by T-Vorlauf Tag, by Max T-Vorlauf over its own curve or
by a night setback. Its own lower setpoint is the one in force then; Sunflow lowers from there and does not wait for it."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sunflow.heat_pump.guard import SELF_LIMITED
from sunflow.heat_pump.learned import learn

from tests.test_heat_pump_active import Hpsu, Plant
from tests.test_heat_pump_samples import NOW as PUMP_NOW
from tests.test_heat_pump_samples import Pump
from tests.test_heat_pump_weather import Plant as WeatherPlant
from tests.test_heat_pump_weather import WeatherHpsu, _take_over


async def _control(plant: Plant) -> None:
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)


async def test_steep_curve_found_in_a_pause_is_brought_to_the_flow_target(tmp_path: Path, library: Any) -> None:
    """Taken over while the compressor pauses: Max T-Vorlauf goes to the upper limit (40 °C) at once, the slope only once the
    compressor runs. Until then the heat pump holds that limit below its curve."""
    hpsu = WeatherHpsu(slope=1.2, room1=21.0, max_setpoint=50.0, outside=-5.0, compressor=False, tv=48.0)
    plant = WeatherPlant(tmp_path, library, hpsu)
    await _take_over(plant, 33.0)

    await plant.run(180)

    assert hpsu.effective == pytest.approx(33.0, abs=1.0)


async def test_slope_of_a_warm_spell_is_lowered_once_it_is_cold(tmp_path: Path, library: Any) -> None:
    plant = WeatherPlant(tmp_path, library, WeatherHpsu(outside=19.5, room1=21.0))
    await _take_over(plant, 25.0)
    await plant.run(30)
    plant.room = 22.0
    await plant.run(60)
    assert plant.hpsu.blocked
    # Nothing is written while the warm spell keeps the heat pump blocked; then a cold front, the room at its setpoint
    plant.hpsu.outside, plant.room = 7.0, 21.0
    plant.target(32.0)

    await plant.run(180)

    assert plant.hpsu.effective == pytest.approx(32.0, abs=1.0)


async def test_fixed_flow_below_max_flow_is_taken_over(tmp_path: Path) -> None:
    """T-Vorlauf Tag at 38 °C, Max T-Vorlauf above it at 50 °C, the user allows 35 °C at most."""
    plant = Plant(tmp_path, Hpsu(max_setpoint=50.0, cap=38.0, tv=37.5))
    plant.settings = replace(plant.settings, user_max=35.0)
    plant.target(31.0)
    await plant.run(10)
    plant.device.flow_active = True

    await plant.run(180)

    assert plant.hpsu.effective == pytest.approx(31.0, abs=1.0)


async def test_swing_is_learned_while_the_heat_pump_holds_its_fixed_flow(tmp_path: Path, library: Any) -> None:
    """While Sunflow only learns; without the swing it would never write."""
    pump = Pump(tmp_path, library)
    pump.states["max_target_flow_temp"] = ("50.0", "°C")
    await pump.minutes(PUMP_NOW, 181)
    rows = pump.rows()
    pump.store.close()

    assert learn(rows, PUMP_NOW + timedelta(hours=3)).steady_swing is not None


async def test_set_value_above_the_heat_pumps_own_limit_is_lowered_again(tmp_path: Path) -> None:
    """T-Vorlauf Tag at 33 °C, a cold night asks for 37 °C, then it gets milder. Sunflow advises to set the upper limit
    to the heat pump's own; the flow has to follow down then as well."""
    plant = Plant(tmp_path, Hpsu(cap=33.0))
    await _control(plant)
    plant.target(37.0)
    await plant.run(30)
    plant.settings = replace(plant.settings, user_max=33.0)
    plant.target(28.0)

    await plant.run(180)

    assert plant.hpsu.effective == pytest.approx(28.0, abs=1.0)


async def test_too_warm_room_ends_the_heating_at_the_upper_limit(tmp_path: Path, library: Any) -> None:
    hpsu = WeatherHpsu(slope=1.2, room1=21.0, max_setpoint=40.0, outside=-5.0, tv=39.5)
    plant = WeatherPlant(tmp_path, library, hpsu)
    await _take_over(plant, 33.0, before=10)
    plant.room = 23.0

    await plant.run(180)

    assert hpsu.blocked


async def test_nothing_is_written_above_the_heat_pumps_own_limit(tmp_path: Path) -> None:
    """A higher value would change nothing and cost a write; the status says so."""
    plant = Plant(tmp_path, Hpsu(cap=33.0))
    await _control(plant)
    plant.target(35.0)
    await plant.run(20)
    written = list(plant.writes())

    plant.target(38.0)
    status = await plant.run(30)

    assert plant.writes() == written
    assert status["guard"]["wait"]["reason"] == SELF_LIMITED
    assert SELF_LIMITED in status["limited"]


@pytest.mark.parametrize(
    ("room", "moves"),
    [
        pytest.param(20.0, False, id="too cold: more flow would not come"),
        pytest.param(21.2, True, id="too warm: less flow does"),
    ],
)
async def test_integral_part_moves_only_down_at_the_heat_pumps_own_limit(tmp_path: Path, room: float, moves: bool) -> None:
    plant = Plant(tmp_path, Hpsu(cap=33.0))
    await _control(plant)
    plant.target(37.0)
    await plant.run(20)
    before = plant.flows[-1]["integral_k"]
    plant.room = room

    status = await plant.run(60)

    assert (status["integral_k"] < before - 1e-3) is moves
    assert status["integral_k"] <= before + 1e-3
