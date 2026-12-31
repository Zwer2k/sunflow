"""A heat pump Sunflow switched off heats again whatever happens to Sunflow (design/heat_pump.md, 11): the App stops or is
killed in the middle, the call fails on the way back, the other Sunflow App runs, or the App no longer answers."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import FastAPI
import pytest
from sunflow.api.app import create_app
from sunflow.api.integration import integration_state
from sunflow.config.models import SunflowConfig
from sunflow.ha import HACommandError, HAError
from sunflow.heat_pump.guard import FOREIGN
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore
from sunflow.heat_pump.states import Reading
from sunflow.settings import load_settings

from tests.test_heat_pump_active import BLOCK_ENTITY, LEARNED, SETPOINT_ENTITY, Plant, _hide, _warm_until_blocked


def _restart(plant: Plant) -> None:
    """Sunflow starts anew from what it stored."""
    plant.flow = FlowShadow(HeatPumpStateStore(plant.tmp_path), plant.ha, plant.tmp_path)
    plant.flow.set_learned("hp", LEARNED)


def _once_blocked(plant: Plant, then: Callable[[], Awaitable[None]]) -> None:
    """The block arrives at the heat pump; then happens instead of Home Assistant's answer."""
    call = plant.ha.call_service

    async def call_service(domain: str, service: str, data: dict[str, Any] | None = None,
                           target: dict[str, Any] | None = None, return_response: bool = False) -> None:
        await call(domain, service, data, target, return_response)
        if service == "turn_on":
            await then()

    plant.ha.call_service = call_service  # type: ignore[method-assign]


async def _stop_while_blocking(plant: Plant) -> None:
    """The App stops while it waits for the answer to the block: the runner's task is cancelled."""
    waiting = asyncio.Event()

    async def never_answered() -> None:
        waiting.set()
        await asyncio.Event().wait()

    _once_blocked(plant, never_answered)
    tick = asyncio.create_task(_warm_until_blocked(plant))
    await waiting.wait()
    tick.cancel()
    with suppress(asyncio.CancelledError):
        await tick
    assert plant.hpsu.blocked


async def test_block_under_way_when_the_app_stops_is_given_back(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _stop_while_blocking(plant)

    await plant.flow.hand_back_all(plant.now)

    assert not plant.hpsu.blocked


async def test_block_under_way_when_the_app_is_killed_stays_sunflows_own(tmp_path: Path) -> None:
    """Nothing gives the block back then (power cut, stop timeout); the next start has to."""
    plant = Plant(tmp_path)
    await _stop_while_blocking(plant)
    _restart(plant)
    plant.room = 20.0

    await plant.run(60)

    assert plant.flow.guard("hp").block_reason != FOREIGN
    assert not plant.hpsu.blocked


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(HAError("Connection lost"), id="connection lost"),
        pytest.param(HACommandError("home_assistant_error: Timeout waiting for the bridge"), id="error of the integration"),
    ],
)
async def test_block_that_arrived_although_the_call_failed_is_released(tmp_path: Path, error: HAError) -> None:
    async def fails() -> None:
        raise error

    plant = Plant(tmp_path)
    _once_blocked(plant, fails)
    await _warm_until_blocked(plant)
    assert plant.hpsu.blocked
    plant.room = 20.0

    await plant.run(60)

    assert plant.flow.guard("hp").block_reason != FOREIGN
    assert not plant.hpsu.blocked


async def test_failed_block_leaves_an_unconfirmed_release_open(tmp_path: Path) -> None:
    """The release before it has not shown yet: a block that could not be sent changes nothing about that."""
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(2)
    guard = plant.flow.guard("hp")
    guard.release_at, guard.release_tries = plant.now, 2
    before = guard.snapshot()
    guard.switching_off()

    guard.undo(guard.last, {"reason": "block_on", "phase": "running"}, before)

    assert (guard.off_real, guard.release_at, guard.release_tries) == (False, plant.now, 2)


@pytest.mark.parametrize(
    ("mode", "enabled"), [pytest.param("off", True, id="heating_off"), pytest.param("heat", False, id="control_off")]
)
async def test_own_block_stays_own_when_taken_over_while_it_is_unknown(tmp_path: Path, mode: str, enabled: bool) -> None:
    """The bridge with the block is away while the user switches the control off and on again."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    shown = plant.hpsu.reading
    _hide(plant)
    plant.ha.unavailable = {BLOCK_ENTITY}
    climate, control = plant.config.house.climate, plant.config.control
    climate.mode, control.enabled = mode, enabled
    await plant.run(10)
    climate.mode, control.enabled = "heat", True
    await plant.run(5)

    plant.hpsu.reading = shown  # type: ignore[method-assign]
    plant.ha.unavailable = set()
    plant.room = 20.0
    await plant.run(120)

    assert plant.flow.guard("hp").block_reason != FOREIGN
    assert not plant.hpsu.blocked


async def test_taking_over_without_the_set_value_waits_for_it(tmp_path: Path) -> None:
    """The virtual value of learning only is none the heat pump has: Sunflow would see nothing to write."""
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
    assert plant.flow.guard("hp").written_c is None

    plant.hpsu.reading = shown  # type: ignore[method-assign]
    await plant.run(180)

    assert plant.hpsu.max_setpoint == 34.0


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    """Sunflow without a Supervisor and without a Home Assistant."""
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.setenv("SUNFLOW_HA_TOKEN", "")
    monkeypatch.setenv("SUNFLOW_DATA_DIR", str(tmp_path / "app"))
    monkeypatch.setattr("sunflow.api.app.HAND_BACK_TIMEOUT_S", 0.2)
    return create_app(load_settings())


async def _blocked_plant(path: Path) -> Plant:
    path.mkdir()
    plant = Plant(path)
    await _warm_until_blocked(plant)
    assert plant.hpsu.blocked
    return plant


async def test_own_block_is_given_back_when_the_app_stops_beside_the_other_app(tmp_path: Path, app: FastAPI) -> None:
    """The other App was started before this one is stopped (docs/installation.md)."""
    plant = await _blocked_plant(tmp_path / "plant")

    async with app.router.lifespan_context(app):
        app.state.runner.heat_pump.flow = plant.flow
        app.state.controller.blocked = "Sunflow Edge"

    assert not plant.hpsu.blocked


async def test_devices_that_do_not_answer_do_not_keep_the_block(tmp_path: Path, app: FastAPI) -> None:
    plant = await _blocked_plant(tmp_path / "plant")

    async def never_answered(_config: Any) -> None:
        await asyncio.Event().wait()

    async with app.router.lifespan_context(app):
        app.state.runner.heat_pump.flow = plant.flow
        app.state.controller.release_all = never_answered

    assert not plant.hpsu.blocked


def _fallback(plant: Plant) -> list[dict[str, Any]]:
    """What the integration's watchdog runs once the App no longer answers."""
    return integration_state(SunflowConfig(), None, None, None, None, plant.now, heat_pump=plant.flow)["fallback"]


async def test_watchdog_releases_the_block_only_while_it_is_sunflows(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(2)
    before = _fallback(plant)

    plant.room = 21.6
    await plant.run(40)

    assert before == []
    assert _fallback(plant) == [{"domain": "switch", "service": "turn_off", "data": {}, "target": {"entity_id": BLOCK_ENTITY}}]


async def test_watchdog_writes_the_flow_target_where_the_lowest_set_value_switched_off(tmp_path: Path) -> None:
    """A heat pump without a block input."""
    plant = Plant(tmp_path, block=False)
    await _warm_until_blocked(plant)
    assert plant.hpsu.max_setpoint == 15.0

    [call] = _fallback(plant)

    assert (call["domain"], call["service"], call["target"]) == ("number", "set_value", {"entity_id": SETPOINT_ENTITY})
    assert call["data"]["value"] >= 25.0
