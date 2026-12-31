"""States, failures and restarts of the heat pump control (design/heat_pump.md, 11 and 12).

Each test describes the intended behaviour: what Sunflow switched off stays its own and comes back, a release or a
set value lost on the way is noticed, and nobody else is named for what Sunflow did itself."""

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sunflow.devices.discovery import GAP_BRIDGE
from sunflow.devices.executor import EepromGuard
from sunflow.ha import HATimeout
from sunflow.heat_pump.guard import BLOCK_CONFIRM, FOREIGN
from sunflow.heat_pump.states import Reading

from tests.test_heat_pump_active import (
    BLOCK_ENTITY,
    LEARNED,
    SETPOINT_ENTITY,
    Plant,
    _hide,
    _ignore_releases,
    _warm_until_blocked,
)
from tests.test_heat_pump_own_off import _fallback, _once_blocked, _restart

FROM_OUTSIDE = "von außen aufgehoben"


def _lose(plant: Plant, matches: Callable[[str, dict[str, Any]], bool], count: int = 1) -> list[str]:
    """Home Assistant accepts the first matching calls without an error, but they never reach the heat pump."""
    call, lost = plant.ha.call_service, []

    async def call_service(domain: str, service: str, data: dict[str, Any] | None = None,
                           target: dict[str, Any] | None = None, return_response: bool = False) -> None:
        if len(lost) < count and matches(service, data or {}):
            lost.append(f"{service} {data}")
            return
        await call(domain, service, data, target, return_response)

    plant.ha.call_service = call_service  # type: ignore[method-assign]
    return lost


@pytest.mark.parametrize("stop", ["mode_off", "main_switch"])
async def test_own_off_stays_own_when_taken_over_while_the_block_is_unknown(tmp_path: Path, stop: str) -> None:
    """The heat pump's bridge is away; meanwhile the user switches Sunflow's control off and on again."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    shown = plant.hpsu.reading
    _hide(plant)
    plant.ha.unavailable = {BLOCK_ENTITY}
    climate, control = plant.config.house.climate, plant.config.control
    climate.mode, control.enabled = {"mode_off": ("off", True), "main_switch": ("heat", False)}[stop]
    await plant.run(10)
    climate.mode, control.enabled = "heat", True
    await plant.run(5)
    plant.hpsu.reading = shown  # type: ignore[method-assign]
    plant.ha.unavailable = set()
    plant.room = 20.0

    await plant.run(120)

    assert plant.flow.guard("hp").block_reason != FOREIGN
    assert not plant.hpsu.blocked


async def test_taking_over_without_the_set_value_starts_from_the_heat_pump(tmp_path: Path) -> None:
    """The virtual value of learning only is none the heat pump has."""
    plant = Plant(tmp_path)
    await plant.run(5)
    plant.target(34.0)
    await plant.run(10)
    shown = plant.hpsu.reading

    def without_set_value() -> Reading:
        reading = shown()
        return replace(reading, values={k: v for k, v in reading.values.items() if k != "max_flow_setpoint"})

    plant.hpsu.reading = without_set_value  # type: ignore[method-assign]
    plant.device.flow_active = True
    await plant.run(1)
    plant.hpsu.reading = shown  # type: ignore[method-assign]

    await plant.run(180)

    assert plant.hpsu.max_setpoint == 34.0


async def test_own_block_is_not_given_up_for_a_state_from_before_it(tmp_path: Path) -> None:
    """The bridge goes away while it sets the block: it arrived, the answer did not. For 15 min the snapshots keep the
    states from before (SnapshotCache), longer than the 10 min a switch may take to show."""
    assert GAP_BRIDGE > BLOCK_CONFIRM
    plant = Plant(tmp_path)
    shown, kept = plant.hpsu.reading, []

    async def bridge_gone() -> None:
        kept.append(replace(shown(), blocked=False))
        plant.hpsu.reading = lambda: kept[0]  # type: ignore[method-assign]
        plant.ha.unavailable = {BLOCK_ENTITY, SETPOINT_ENTITY}
        raise HATimeout("No answer to call_service within 30 s")

    _once_blocked(plant, bridge_gone)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(2)
    plant.room = 21.6
    while not kept:
        await plant.minute()
    await plant.run(14)
    plant.hpsu.reading = shown  # type: ignore[method-assign]
    plant.ha.unavailable = set()
    plant.room = 20.0

    await plant.run(120)

    assert plant.flow.guard("hp").block_reason != FOREIGN
    assert not plant.hpsu.blocked


async def test_release_that_has_not_shown_is_sent_again_when_the_app_stops(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    _ignore_releases(plant, 1)
    plant.room = 20.0
    await plant.run(5)
    assert plant.hpsu.blocked and plant.flow.guard("hp").release_at is not None

    await plant.flow.hand_back_all(plant.now)

    assert not plant.hpsu.blocked


async def test_watchdog_releases_a_block_whose_release_has_not_shown(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    _ignore_releases(plant, 1)
    plant.room = 20.0
    await plant.run(5)
    assert plant.hpsu.blocked

    assert _fallback(plant) == [{"domain": "switch", "service": "turn_off", "data": {}, "target": {"entity_id": BLOCK_ENTITY}}]


def _elco(tmp_path: Path) -> Plant:
    """No block, the numbers of profiles/heat_pumps/ebusd/elco_aerotop.yaml (tests/ebusd_node.py): T Soll Z1 from 20 to
    45 °C in steps of 0.5. The start margin is not learned yet, so two swings (1 K) count: 20 + 1 is below the room."""
    plant = Plant(tmp_path, block=False)
    plant.settings = replace(plant.settings, entity_min=20.0, entity_max=45.0, step=0.5)
    plant.flow.set_learned("hp", replace(LEARNED, start_margin=None))
    return plant


@pytest.mark.parametrize("stop", ["mode_off", "main_switch", "learning_only"])
async def test_flow_target_lost_on_the_way_back_is_written_again(tmp_path: Path, stop: str) -> None:
    """Switched off by the lowest set value; the value that gives the heat pump back never reaches it."""
    plant = _elco(tmp_path)
    await _warm_until_blocked(plant)
    assert plant.hpsu.max_setpoint == 20.0
    lost = _lose(plant, lambda service, data: service == "set_value")
    {
        "mode_off": lambda: setattr(plant.config.house.climate, "mode", "off"),
        "main_switch": lambda: setattr(plant.config.control, "enabled", False),
        "learning_only": lambda: setattr(plant.device, "flow_active", False),
    }[stop]()

    await plant.run(120)

    assert len(lost) == 1
    assert plant.hpsu.max_setpoint >= 25.0


async def test_switching_off_by_the_set_value_that_did_not_arrive_is_repeated(tmp_path: Path) -> None:
    plant = _elco(tmp_path)
    lost = _lose(plant, lambda service, data: data.get("value") == 20.0)

    await _warm_until_blocked(plant)
    await plant.run(120)

    assert len(lost) == 1
    # Either way out is fine: switched off by a second write, or not shown as switched off while it heats
    assert plant.hpsu.max_setpoint == 20.0 or plant.flow.guard("hp").block is not True


async def test_switched_off_with_the_last_write_of_the_day_it_is_switched_on_again(tmp_path: Path) -> None:
    """71 of the day's 72 writes are used when the room gets too warm; four hours later it is 1 K too cold."""
    plant = _elco(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(2)
    plant.room = 21.6
    # Lowered as far as it goes: the next write switches off
    while (plant.flow.guard("hp").written_c or 0.0) > 27.5:
        await plant.minute()
    counter = EepromGuard(tmp_path, 72)
    for _ in range(71 - len(plant.eeprom_times())):
        counter.record(SETPOINT_ENTITY, plant.now - timedelta(hours=3))
    await plant.run(20)
    plant.room = 20.0

    await plant.run(240)

    assert plant.hpsu.max_setpoint >= 25.0


async def test_no_restart_values_while_the_heat_pump_still_shows_the_released_block(tmp_path: Path) -> None:
    """Restart: the compressor is off although heat is wanted and there is no block (11). Here the block still shows."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    before, value = len(plant.eeprom_times()), plant.hpsu.max_setpoint
    _ignore_releases(plant, 3)
    plant.room = 20.0

    # The windows of the three lost releases: 10, 20 and 40 min
    await plant.run(69)

    assert plant.hpsu.blocked
    assert [w for w in plant.writes() if w[0] == "start"] == []
    assert (len(plant.eeprom_times()) - before, plant.hpsu.max_setpoint) == (0, value)


async def test_release_without_an_answer_is_not_someone_elses(tmp_path: Path) -> None:
    """The release arrived, Home Assistant's answer did not."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    call = plant.ha.call_service

    async def unanswered(domain: str, service: str, data: dict[str, Any] | None = None,
                         target: dict[str, Any] | None = None, return_response: bool = False) -> None:
        await call(domain, service, data, target, return_response)
        if service == "turn_off":
            raise HATimeout("No answer to call_service within 30 s")

    plant.ha.call_service = unanswered  # type: ignore[method-assign]
    plant.notes.clear()
    plant.room = 20.0
    await plant.run(10)

    assert not plant.hpsu.blocked
    assert not [n for n in plant.notes if FROM_OUTSIDE in n]


async def test_release_by_sunflows_watchdog_is_not_someone_elses(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    # The App is killed; ten minutes later the integration runs what the App left with it
    [call] = _fallback(plant)
    await plant.ha.call_service(call["domain"], call["service"], call["data"], call["target"])
    assert not plant.hpsu.blocked
    _restart(plant)
    plant.notes.clear()

    await plant.run(3)

    assert not [n for n in plant.notes if FROM_OUTSIDE in n]


async def test_block_that_never_arrived_was_not_released_by_someone_else(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    lost = _lose(plant, lambda service, data: service == "turn_on")

    await _warm_until_blocked(plant)
    await plant.run(20)

    assert len(lost) == 1
    assert not [n for n in plant.notes if FROM_OUTSIDE in n]


async def test_taking_over_does_not_call_sunflows_own_block_foreign(tmp_path: Path) -> None:
    """The heating circuit function changes while Sunflow's own block is on: taken over anew."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.ha.fail = True
    plant.config.control.enabled = False
    await plant.run(2)
    plant.ha.fail = False
    plant.notes.clear()
    plant.config.control.enabled = True

    await plant.run(1)

    assert plant.hpsu.blocked and plant.flow.guard("hp").off_real
    assert not [n for n in plant.notes if "nicht von Sunflow" in n]


async def test_set_value_written_when_stopping_is_not_someone_elses(tmp_path: Path) -> None:
    """A heat pump without a block, given back when the App stops; the App starts again half an hour later."""
    plant = _elco(tmp_path)
    await _warm_until_blocked(plant)
    await plant.flow.hand_back_all(plant.now)
    plant.now += timedelta(minutes=30)
    plant.room = 21.0
    _restart(plant)
    plant.notes.clear()

    await plant.run(3)

    assert plant.hpsu.max_setpoint >= 25.0
    assert not [n for n in plant.notes if "nicht von Sunflow" in n]
    assert plant.flow.summary_notes({"hp": "Elco"}, plant.now) == []


@pytest.mark.parametrize("started_anew", [pytest.param(lambda plant: None, id="running"), pytest.param(_restart, id="after-a-restart")])
async def test_someone_else_releases_the_block_later(tmp_path: Path, started_anew: Callable[[Plant], None]) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    started_anew(plant)
    await plant.run(30)
    assert plant.hpsu.blocked
    plant.notes.clear()
    plant.hpsu.blocked = False

    await plant.run(3)

    assert [n for n in plant.notes if FROM_OUTSIDE in n]


async def test_someone_else_releases_it_after_a_release_that_failed(tmp_path: Path) -> None:
    """Sunflow's release fails for good (an error of the integration), an hour later someone releases it by hand."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.ha.fail = True
    plant.room = 20.0
    await plant.run(60)
    assert plant.hpsu.blocked
    plant.notes.clear()
    plant.hpsu.blocked = False

    await plant.run(3)

    assert [n for n in plant.notes if FROM_OUTSIDE in n]
