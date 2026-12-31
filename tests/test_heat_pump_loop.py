"""The control of the heat pump over hours: what it learns, writes and leaves alone (design/heat_pump.md, 9 and 11)."""

import math
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sunflow.heat_pump.correction import Correction
from sunflow.heat_pump.learned import learn

from tests.test_heat_pump_active import LEARNED, NOW, Hpsu, Plant, _warm_until_blocked
from tests.test_heat_pump_samples import NOW as RECORDED
from tests.test_heat_pump_samples import Pump as Recorded
from tests.test_heat_pump_weather import Plant as WeatherPlant
from tests.test_heat_pump_weather import WeatherHpsu, _take_over


async def _control(plant: Plant) -> None:
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)


class WarmerThanTheRoom(Hpsu):
    """At its lowest output the flow stays 3 K above the room (21.6 °C) whatever the set value is."""

    lowest = 24.6

    def step(self, now: datetime) -> None:
        super().step(now)
        if self.compressor and self.tv < self.lowest:
            self.tv = self.lowest
            if self.tv >= self.effective + 3.0:
                self.compressor = False
                self.stops.append(now)


async def test_without_a_block_the_lowest_set_value_below_the_room_switches_off(tmp_path: Path) -> None:
    """11: off by the lowest set value, as "der Heizkreis kühlt nicht unter den Raum, die WP bleibt also aus". A start needs the
    set value E above the water, and the water is never colder than the room: 20 °C keeps the heat pump off, the surer the
    larger E is."""
    plant = Plant(tmp_path, WarmerThanTheRoom(has_block=False), block=False)
    plant.settings = replace(plant.settings, entity_min=20.0)
    await _warm_until_blocked(plant)

    assert ("block_on", 20.0) in plant.writes()
    await plant.run(60)
    assert not plant.hpsu.compressor


async def test_the_first_seconds_of_hot_water_are_no_distance_survived(tmp_path: Path, library: Any) -> None:
    """11: Ü is what the compressor ran through in steady heating. Hot water beginning after the last sample of a row is in
    none of its samples, but its flow is the peak of the row; three such rows decide, and none of them ages."""
    pump = Recorded(tmp_path, library)
    for hour in range(3):
        start = RECORDED + timedelta(hours=hour)
        pump.states["mode_of_operating"] = ("heating", None)
        await pump.minutes(start, 40)
        pump.event("mode_of_operating", "heating", "hot_water", start + timedelta(minutes=39, seconds=15))
        pump.event("tv_max", "30.4", "36.0", start + timedelta(minutes=39, seconds=45))
        pump.states["mode_of_operating"] = ("hot_water", None)
        await pump.minutes(start + timedelta(minutes=40), 20)
    learned = learn(pump.rows(), RECORDED + timedelta(hours=3))
    pump.store.close()

    # Heating, the peak of the flow (30.4 °C) stays below the setpoint of 31 °C
    assert learned.survived == pytest.approx(-0.6)


async def test_a_start_for_hot_water_out_of_a_pause_is_no_start_in_heating(tmp_path: Path, library: Any) -> None:
    """11: E counts "bei jedem Start im Heizen nach einer Pause". For hot water the heat pump starts whatever the distance is."""
    pump = Recorded(tmp_path, library)
    pump.states |= {
        "status_kompressor": ("off", None), "mode_of_operating": ("standby", None), "thermal_power": ("0.0", "kW"),
        "tv": ("30.3", "°C"), "tr": ("30.3", "°C"),
    }
    await pump.minutes(RECORDED, 40)
    started = RECORDED + timedelta(minutes=39, seconds=20)
    pump.event("status_kompressor", "off", "on", started)
    pump.event("mode_of_operating", "standby", "hot_water", started)
    pump.states |= {"status_kompressor": ("on", None), "mode_of_operating": ("hot_water", None)}
    await pump.minutes(RECORDED + timedelta(minutes=40), 20)
    learned = learn(pump.rows(), RECORDED + timedelta(hours=1))
    pump.store.close()

    assert (learned.start_margin, learned.start_samples) == (None, 0)


async def test_slow_part_rests_while_sunflow_writes_nothing(tmp_path: Path, library: Any) -> None:
    """9: the slow part rests "wenn Sunflow nicht heizen kann oder soll". In Automatik Sunflow writes nothing with the
    heat pump's own curve (5.1): what the room lacks then is none of its doing."""
    plant = WeatherPlant(tmp_path, library, WeatherHpsu(program="automatic_1"))
    await _take_over(plant)
    plant.room = 20.0
    status = await plant.run(24 * 60)

    assert "program_automatic_1" in status["guard"]["inactive"]
    assert status["integral_k"] == 0.0


async def test_no_restart_is_written_above_the_heat_pumps_own_limit(tmp_path: Path) -> None:
    """T-Vorlauf Nacht: the heat pump keeps to 25 °C and pauses, the room is a little below its setpoint. A higher Max
    T-Vorlauf has no effect and costs a write (4: "Einen höheren Wert schreibt es nicht")."""
    # The warm floor cools the flow slowly in a pause
    plant = Plant(tmp_path, Hpsu(max_setpoint=31.0, tv=30.5, follow=0.1, cool_k=0.02))
    await _control(plant)
    plant.target(31.0)
    await plant.run(30)
    before = len(plant.writes())
    plant.hpsu.cap, plant.room = 25.0, 20.9

    await plant.run(5 * 60)

    assert plant.hpsu.effective == 25.0 and not plant.hpsu.compressor
    assert plant.writes()[before:] == []


class LowestOutput(Hpsu):
    """At its lowest output the flow stays about 2 K above the set value whatever that is, with a slow swing."""

    period_min: float = 14.0

    def step(self, now: datetime) -> None:
        super().step(now)
        minutes = (now - NOW) / timedelta(minutes=1)
        self.compressor, self.tv = True, 30.0 + 0.45 * math.sin(2 * math.pi * minutes / self.period_min)


@pytest.mark.parametrize("period_min", [pytest.param(p, id=f"swing of {p} min") for p in (5, 10, 14, 20, 30)])
async def test_set_value_does_not_follow_every_swing_of_the_flow(tmp_path: Path, period_min: int) -> None:
    """11: "Zwischen Landen und Nachführen liegt immer eine Schwankung: Der Stellwert pendelt nicht."""
    hpsu = LowestOutput(max_setpoint=30.0)
    hpsu.period_min = period_min
    plant = Plant(tmp_path, hpsu)
    plant.target(26.0)
    await _control(plant)
    await plant.run(120)
    before = len(plant.writes())

    await plant.run(180)

    assert len(plant.writes()[before:]) <= 2, plant.writes()[before:]


@pytest.mark.parametrize(
    ("has_block", "off"), [pytest.param(True, True, id="block"), pytest.param(False, False, id="no-value-known-to-start-it-again")]
)
async def test_too_warm_rooms_end_the_heating_before_anything_is_learned(tmp_path: Path, has_block: bool, off: bool) -> None:
    """A heat pump too large for the weather starts so often that it never runs long enough to learn from."""
    plant = Plant(tmp_path, block=has_block)
    plant.settings = replace(plant.settings, entity_min=20.0)
    plant.flow.set_learned("hp", replace(LEARNED, steady_swing=None, survived=None, start_margin=None))
    await _control(plant)
    plant.target(20.0)
    plant.room = 21.6
    await plant.run(30)
    assert (plant.hpsu.blocked, plant.flow.guard("hp").off_real) == (off, off)
    assert plant.eeprom_times() == []

    plant.room = 21.0
    await plant.run(30)
    assert not plant.hpsu.blocked


def test_a_new_setpoint_is_no_lasting_error() -> None:
    """The room follows its planned way over a day: nothing of that is left to remove. A room that stays behind is."""
    follows, behind = Correction(), Correction()
    for minute in range(24 * 60):
        now = NOW + timedelta(minutes=minute)
        for correction, error in ((follows, 3.0 * math.exp(-minute / 60 / 8)), (behind, 3.0)):
            setpoint = 21.0 if minute else 18.0
            correction.step(error * bool(minute) - correction.approach(setpoint, now, 8.0), now, 2.0, 8.0)
    assert abs(follows.value_k) < 0.2
    assert behind.value_k > 3
