"""What Sunflow writes to the heat pump arrives, or Sunflow knows that it did not (design/heat_pump.md, 12): Home Assistant
takes a call for an unavailable entity without an error, an answer gets lost although the value arrived, and a heat pump
may refuse a value."""

from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sunflow.devices.executor import EepromGuard
from sunflow.ha import HACommandError, HAError, HATimeout
from sunflow.heat_pump.guard import CURVE_END
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore

from tests.test_heat_pump_active import SETPOINT_ENTITY, Hpsu, Plant
from tests.test_heat_pump_weather import MAX_ENTITY, ROCON, ROOM1_ENTITY, SETTINGS, SLOPE_ENTITY, WeatherHpsu, _take_over
from tests.test_heat_pump_weather import Plant as WeatherPlant

ALWAYS = 1000
NO_ANSWER = [
    pytest.param(HATimeout("No answer to call_service within 60 s"), id="no answer in time"),
    pytest.param(HAError("Connection lost"), id="connection lost"),
    pytest.param(HACommandError("home_assistant_error: Timeout waiting for the bridge"), id="error of the integration"),
]


@dataclass
class LossyHpsu(WeatherHpsu):
    """The writes of these values are lost this often: accepted by Home Assistant, never seen by the heat pump."""

    lost: dict[str, int] = field(default_factory=dict)

    def write(self, what: str, value: float, at: datetime) -> None:
        if self.lost.get(what, 0) > 0:
            self.lost[what] -= 1
        else:
            super().write(what, value, at)


async def _control(plant: Plant) -> None:
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)


def _unanswered(ha: Any, error: Exception) -> None:
    """Every call arrives at the heat pump, but its answer gets lost."""
    call = ha.call_service

    async def call_service(domain: str, service: str, data: dict[str, Any] | None = None,
                           target: dict[str, Any] | None = None, return_response: bool = False) -> None:
        await call(domain, service, data, target, return_response)
        raise error

    ha.call_service = call_service


def _foreign(plant: Any) -> list[dict[str, Any]]:
    return [e for e in plant.events if e["kind"] == "foreign_write"]


# Lost and refused


@pytest.mark.parametrize(
    ("what", "wanted"),
    [
        pytest.param("room1", 21.0, id="room setpoint of the curve"),
        pytest.param("max_setpoint", 40.0, id="upper limit"),
    ],
)
async def test_value_beside_the_slope_that_never_arrived_is_written_again(
    tmp_path: Path, library: Any, what: str, wanted: float,
) -> None:
    plant = WeatherPlant(tmp_path, library, LossyHpsu(lost={what: 1}))
    await _take_over(plant)

    await plant.run(20)

    assert getattr(plant.hpsu, what) == wanted
    assert sum("nicht übernommen" in n for n in plant.notes) == 1


@pytest.mark.parametrize(
    ("what", "entity", "wanted"),
    [
        pytest.param("room1", ROOM1_ENTITY, 21.0, id="room setpoint of the curve"),
        pytest.param("max_setpoint", MAX_ENTITY, 40.0, id="upper limit"),
    ],
)
async def test_value_the_heat_pump_never_takes_over_is_given_up(
    tmp_path: Path, library: Any, what: str, entity: str, wanted: float,
) -> None:
    """Every try may wear its memory; Sunflow goes on with what the heat pump shows."""
    plant = WeatherPlant(tmp_path, library, LossyHpsu(lost={what: ALWAYS}))
    await _take_over(plant)

    await plant.run(180)

    assert plant.calls(entity) == [wanted] * 3
    assert sum("nicht übernommen" in n for n in plant.notes) == 1
    # The flow target is reached all the same: the slope is reckoned with the room setpoint the heat pump has
    assert plant.hpsu.effective == pytest.approx(30.0, abs=0.2)


async def test_another_room_setpoint_is_tried_after_one_was_given_up(tmp_path: Path, library: Any) -> None:
    plant = WeatherPlant(tmp_path, library, LossyHpsu(lost={"room1": 3}))
    await _take_over(plant)
    await plant.run(60)
    assert plant.hpsu.room1 == 22.5

    plant.config.house.climate.setpoint_c = 20.0
    await plant.run(3)

    assert plant.hpsu.room1 == 20.0


async def test_values_beside_the_slope_are_written_after_a_long_outage(tmp_path: Path, library: Any) -> None:
    """Failed calls say nothing about the heat pump refusing a value."""
    plant = WeatherPlant(tmp_path, library)
    call = plant.ha.call_service

    async def not_connected(*_: Any, **__: Any) -> None:
        raise HAError("Not connected")

    plant.ha.call_service = not_connected  # type: ignore[method-assign]
    await _take_over(plant)
    await plant.run(180)
    assert (plant.hpsu.room1, plant.hpsu.max_setpoint) == (22.5, 31.0)

    plant.ha.call_service = call  # type: ignore[method-assign]
    await plant.run(65)

    assert (plant.hpsu.room1, plant.hpsu.max_setpoint) == (21.0, 40.0)


async def test_unavailable_entity_is_a_failed_write(tmp_path: Path) -> None:
    """Nothing went to the heat pump, nothing counts as written; written once the entity is back."""
    plant = Plant(tmp_path)
    await _control(plant)
    plant.ha.unavailable = {SETPOINT_ENTITY}
    plant.target(33.0)

    status = await plant.minute()

    assert (plant.ha.attempts, plant.eeprom_times(), plant.writes()) == (0, [], [])
    assert status["setpoint"]["written_c"] == 31.0
    assert [n for n in plant.notes if "nicht geschrieben" in n and "nicht verfügbar" in n]
    plant.ha.unavailable = set()
    await plant.run(6)
    assert plant.hpsu.max_setpoint == 33.0


async def test_state_that_cannot_be_read_does_not_stop_the_write(tmp_path: Path) -> None:
    async def no_answer(entity_id: str) -> None:
        raise HAError(f"State of {entity_id}: timeout")

    plant = Plant(tmp_path)
    await _control(plant)
    plant.ha.get_state = no_answer  # type: ignore[assignment]
    plant.target(33.0)

    await plant.run(3)

    assert plant.hpsu.max_setpoint == 33.0


async def test_value_the_heat_pump_has_already_is_not_written(tmp_path: Path, library: Any) -> None:
    """Max T-Vorlauf stands at the upper limit before Sunflow takes over: no write to its memory."""
    plant = WeatherPlant(tmp_path, library, WeatherHpsu(max_setpoint=40.0))
    await _take_over(plant)

    await plant.run(60)

    assert plant.calls(MAX_ENTITY) == []
    assert EepromGuard(tmp_path, 72).times(MAX_ENTITY) == []
    assert not any("nicht übernommen" in n for n in plant.notes)


# Arrived without an answer


@pytest.mark.parametrize("error", NO_ANSWER)
async def test_set_value_that_arrived_without_an_answer_is_sunflows(tmp_path: Path, error: HAError) -> None:
    plant = Plant(tmp_path)
    await _control(plant)
    _unanswered(plant.ha, error)
    plant.target(33.0)

    status = await plant.run(5)

    assert plant.hpsu.max_setpoint == 33.0
    assert _foreign(plant) == []
    assert (status["setpoint"]["written_c"], status["setpoint"]["written_reason"]) == (33.0, "normal")
    # In the record and the journal from when it was sent, and written once
    assert plant.writes() == [("normal", 33.0)] and len(plant.ha.calls) == 1
    assert sum(n.startswith("Max T-Vorlauf geschrieben: 33") for n in plant.notes) == 1


@pytest.mark.parametrize("error", NO_ANSWER)
async def test_own_curve_that_arrived_without_an_answer_is_sunflows(tmp_path: Path, library: Any, error: HAError) -> None:
    plant = WeatherPlant(tmp_path, library)
    _unanswered(plant.ha, error)
    await _take_over(plant)

    await plant.run(30)

    assert (plant.hpsu.room1, plant.hpsu.max_setpoint) == (21.0, 40.0)
    assert plant.hpsu.effective == pytest.approx(30.0, abs=0.2)
    assert _foreign(plant) == []
    assert [len(plant.calls(e)) for e in (ROOM1_ENTITY, MAX_ENTITY)] == [1, 1]


async def test_set_value_that_shows_only_after_the_check_is_no_foreign_write(tmp_path: Path) -> None:
    """The heat pump takes three minutes; Sunflow has already gone on from the old value then."""
    plant = Plant(tmp_path, Hpsu(delay=timedelta(minutes=3)))
    await _control(plant)
    plant.target(33.0)

    status = await plant.run(5)

    assert any("nicht übernommen" in n for n in plant.notes)
    assert status["setpoint"]["written_c"] == 33.0
    assert _foreign(plant) == []


async def test_failed_lowering_leaves_the_steps_before_it(tmp_path: Path) -> None:
    """What was allowed for a lowering that did not go through is not allowed for tracking."""
    plant = Plant(tmp_path)
    await _control(plant)
    guard = plant.flow.guard("hp")
    before = guard.snapshot()["steps"]
    plant.ha.fail = True
    plant.target(29.0)

    await plant.minute()

    assert guard.snapshot()["steps"][:3] == before[:3]


# "Write now"


# What the user is told


async def test_a_failing_write_says_so_and_when_it_is_tried_again(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _control(plant)
    plant.target(33.0)
    plant.ha.fail = True

    guard = (await plant.run(30))["guard"]

    assert (guard["setpoint_c"], guard["desired_c"], guard["wait"]["reason"]) == (31.0, 33.0, "failed")
    assert datetime.fromisoformat(guard["wait"]["until"]) > plant.now


async def test_a_block_that_cannot_be_set_is_no_block(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _control(plant)
    plant.target(25.0)
    await plant.run(60)
    plant.ha.fail = True
    # Too warm (not fast enough for airing), with the set value as low as it goes
    plant.room = 21.7

    guard = (await plant.run(30))["guard"]

    assert (guard["block"], guard["phase"], guard["wait"]["reason"]) == (False, "running", "failed")


async def test_lost_writes_are_told_until_one_arrives(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _control(plant)
    plant.target(33.0)
    plant.hpsu.lose_writes = True

    lost = [await plant.minute() for _ in range(20)][5:]
    plant.hpsu.lose_writes = False
    arrived = await plant.run(20)

    # Also while the next try is under way
    assert {s["guard"]["adopt"]["missing"] for s in lost} == {True}
    # What the heat pump shows is not what Sunflow wrote
    shown = [s["setpoint"] for s in lost if s["setpoint"]["written_c"] == 31.0]
    assert shown and {(s["written_at"], s["written_reason"]) for s in shown} == {(None, None)}
    assert (arrived["guard"]["adopt"]["missing"], arrived["setpoint"]["written_c"]) == (False, 33.0)
    assert arrived["setpoint"]["written_at"] is not None


async def _pending(plant: Plant) -> None:
    """A value waits for the minimum spacing."""
    await _control(plant)
    plant.target(33.0)
    await plant.run(2)
    plant.target(34.0)
    await plant.minute()


async def test_write_now_that_failed_is_not_reported_as_done(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _pending(plant)
    assert plant.flow.request_write_now("hp", plant.now)[0]
    plant.ha.fail = True

    status = await plant.minute()

    last = status["guard"]["write_now"]["last"]
    assert (last["done"], last["reason"]) == (False, "failed")


async def test_write_now_does_not_wait_for_the_next_try_after_a_failure(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _pending(plant)
    plant.ha.fail = True
    plant.flow.request_write_now("hp", plant.now)
    await plant.minute()
    plant.ha.fail = False
    await plant.minute()
    assert plant.hpsu.max_setpoint == 33.0
    plant.flow.request_write_now("hp", plant.now)

    status = await plant.minute()

    assert status["guard"]["write_now"]["last"]["done"] is True
    assert plant.writes()[-1] == ("normal", 34.0)


# Range of the set value


async def test_upper_limit_lowered_by_less_than_the_deadband_holds(tmp_path: Path) -> None:
    """The deadband is the learned swing of the plant (here 0.5 K)."""
    plant = Plant(tmp_path)
    await _control(plant)
    plant.target(33.0)
    await plant.run(15)
    assert plant.hpsu.max_setpoint == 33.0
    plant.settings = replace(plant.settings, user_max=32.6)

    await plant.run(10)

    assert plant.hpsu.max_setpoint == 32.6
    assert plant.writes() == [("normal", 33.0), ("normal", 32.6)]


@pytest.mark.parametrize(
    "heat_pump",
    [
        # A mild day behind, a cool evening: averaged, the outside temperature is still close to the room setpoint
        pytest.param({"outside": 19.5}, id="slope at the end of its range"),
        pytest.param({"lost": {"room1": 1}}, id="room setpoint of the curve lost"),
    ],
)
async def test_slope_the_heat_pump_already_has_is_not_written_again(
    tmp_path: Path, library: Any, heat_pump: dict[str, Any],
) -> None:
    """Where the heat pump's curve cannot give the flow target, the same slope once more changes nothing."""
    plant = WeatherPlant(tmp_path, library, LossyHpsu(**deepcopy(heat_pump)))
    await _take_over(plant, 30.0)

    await plant.run(120)

    slopes = plant.calls(SLOPE_ENTITY)
    assert len(slopes) <= 3 and len(set(slopes)) == len(slopes)


@pytest.mark.parametrize(
    ("flow", "at_its_end", "holds"),
    [
        pytest.param(35.0, True, (True, False), id="more than its steepest curve gives"),
        pytest.param(25.0, False, (False, False), id="within its curve"),
        pytest.param(20.5, True, (False, True), id="less than its room setpoint"),
    ],
)
async def test_the_own_curve_limits_the_set_value(
    tmp_path: Path, library: Any, monkeypatch: pytest.MonkeyPatch, flow: float, at_its_end: bool, holds: tuple[bool, bool],
) -> None:
    """The user allows 18 to 40 °C; at 19.5 °C outside the curve gives 21 to 27.4 °C. The correction does not run on
    beyond it."""
    monkeypatch.setattr("tests.test_heat_pump_weather.SETTINGS", replace(SETTINGS, user_min=18.0))
    plant = WeatherPlant(tmp_path, library, WeatherHpsu(outside=19.5))
    await _take_over(plant, flow)

    status = await plant.run(3)

    guard = status["guard"]
    least, most = ROCON.reach(21.0, 19.5)
    assert (guard["min_c"], guard["max_c"]) == (pytest.approx(least), pytest.approx(most))
    assert (CURVE_END in guard["limited"]) is at_its_end
    assert (guard["freeze_up"], guard["freeze_down"]) == holds


async def test_too_warm_room_ends_the_heating_where_the_own_curve_gives_no_less(
    tmp_path: Path, library: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its curve goes down to its room setpoint only, above the lowest set value the user allows."""
    monkeypatch.setattr("tests.test_heat_pump_weather.SETTINGS", replace(SETTINGS, user_min=18.0))
    plant = WeatherPlant(tmp_path, library, WeatherHpsu(outside=19.5))
    await _take_over(plant, 20.0)
    plant.room = 21.6

    await plant.run(55)

    slopes = plant.calls(SLOPE_ENTITY)
    assert plant.hpsu.blocked
    assert slopes[-1] <= 0.05 and len(set(slopes)) == len(slopes)


async def test_upper_limit_kept_beside_the_protection_layer_by_older_versions(tmp_path: Path) -> None:
    """Someone lowered Max T-Vorlauf on purpose: the update does not write it again."""
    store = HeatPumpStateStore(tmp_path)
    store.devices["hp"] = {"guard": {"limit_c": 35.0}, "curve_limit_for": 40.0}

    assert FlowShadow(store, None, tmp_path).guard("hp").limit_for == 40.0
