"""Every way a device is given back: switched off, no current plan, the App stops, or the integration's watchdog acts."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import timedelta
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
import pytest
from sunflow.api import app as app_module
from sunflow.config.models import RoleOverride, SunflowConfig
from sunflow.control import controller as controller_module
from sunflow.control.controller import DeviceAccess, PlanController
from sunflow.devices.profiles import ProfileLibrary

from tests.house import House, after, config_of, device_of, plan_of
from tests.test_control import NOW

type Ending = Callable[[House, PlanController, SunflowConfig, Any], Awaitable[None]]

FULL = plan_of({"flex_w": {"Wallbox": 11000}, "import_w": 11000})
LITTLE = plan_of(*[{"flex_w": {"Wallbox": 2300}, "pv_w": 2500}] * 2)
CHARGER: dict[str, Any] = {
    "profile": "box",
    "capabilities": ["loadpoint"],
    "roles": {"current": {"key": "amp"}},
    "charge_control": {
        "remember": {"key": "amp", "domain": "number"},
        "charge": [
            {"number": {"key": "amp", "value": "{{ current_a }}", "write": "if_differs"}},
            {"select": {"key": "frc", "option": "on", "write": "if_differs"}},
        ],
        "stop": [{"select": {"key": "frc", "option": "off", "write": "if_differs"}}],
        "release": [{"select": {"key": "frc", "option": "neutral", "write": "if_differs"}}],
    },
    "phase_switch": {
        "remember": {"key": "psm"},
        "one": [{"select": {"key": "psm", "option": "one_phase", "storage": "eeprom", "write": "if_differs"}}],
        "three": [{"select": {"key": "psm", "option": "three_phases", "storage": "eeprom", "write": "if_differs"}}],
    },
    "parameters": {
        "phases": {"default": 3, "unit": ""}, "max_power": {"default": 11000, "unit": "W"},
        "min_current_a": {"default": 6, "unit": "A"}, "max_current_a": {"default": 16, "unit": "A"},
    },
}
# Like evcc: only a mode, which it had before
MODES: dict[str, Any] = {
    "profile": "box",
    "capabilities": ["loadpoint"],
    "roles": {},
    "charge_control": {
        "remember": {"key": "mode"},
        "charge": [{"select": {"key": "mode", "option": "now", "write": "if_differs"}}],
        "follow": [{"select": {"key": "mode", "option": "pv", "write": "if_differs"}}],
        "stop": [{"select": {"key": "mode", "option": "off", "write": "if_differs"}}],
    },
    "parameters": {"max_power": {"default": 11000, "unit": "W"}},
}
BATTERY: dict[str, Any] = {
    "profile": "box",
    "capabilities": ["battery_control", "curtail"],
    "roles": {"ac_power": {"key": "output"}},
    "control_mode": {"key": "mode", "option": "Remote Control"},
    "battery_control": {
        "auto": [{"select": {"key": "command", "option": "self", "write": "if_differs"}}],
        "force_charge": [{"select": {"key": "command", "option": "charge", "write": "if_differs"}}],
    },
    "pv_limit": {
        "set": [{"number": {"key": "limit", "value": "{{ limit_w }}", "write": "if_differs"}}],
        "release": [{"number": {"key": "limit", "value": "{{ max_ac_power }}", "write": "if_differs"}}],
    },
    "parameters": {"max_ac_power": {"default": 10000, "unit": "W"}},
}


async def _switched_off(house: House, controller: PlanController, config: SunflowConfig, plan: Any) -> None:
    """Control is switched off in the settings."""
    off = config.model_copy(update={"control": config.control.model_copy(update={"enabled": False})})
    await controller.tick(off, plan, NOW, house.snapshot(), after(20), None)


async def _stopped(house: House, controller: PlanController, config: SunflowConfig, plan: Any) -> None:
    """The App is stopped."""
    await controller.release_all(config)


async def _watchdog(house: House, controller: PlanController, config: SunflowConfig, plan: Any) -> None:
    """The App does not answer any more: the integration runs the calls it was given last."""
    for call in controller.fallback:
        await house.call_service(call["domain"], call["service"], call["data"], call["target"])


async def _no_plan(house: House, controller: PlanController, config: SunflowConfig, plan: Any) -> None:
    """The plan is an hour old."""
    await controller.tick(config, plan, NOW - timedelta(hours=1), house.snapshot(), after(20), None)


@pytest.mark.parametrize(
    "ending",
    [
        pytest.param(_switched_off, id="switched-off"),
        pytest.param(_stopped, id="app-stopped"),
        pytest.param(_watchdog, id="watchdog"),
        pytest.param(_no_plan, id="no-current-plan"),
    ],
)
@pytest.mark.parametrize(
    ("profile", "roles", "steps", "on", "off"),
    [
        pytest.param("switch", {"switch": "switch.x"}, None, {"switch.x": "on"}, {"switch.x": "off"}, id="switch"),
        pytest.param("switch", {"switch": "input_boolean.x"}, None, {"input_boolean.x": "on"}, {"input_boolean.x": "off"}, id="helper"),
        pytest.param(
            "stepped", {"level": "select.x"}, {"Aus": 0, "1": 1000, "2": 2000}, {"select.x": "2"}, {"select.x": "Aus"}, id="steps"
        ),
        pytest.param("level_number", {"level": "number.x"}, {"0": 0, "3": 2000}, {"number.x": "3.0"}, {"number.x": "0.0"}, id="level"),
        pytest.param("setpoint", {"setpoint": "number.x"}, None, {"number.x": "100.0"}, {"number.x": "0"}, id="setpoint"),
        pytest.param(
            "relays", {"switch_l1": "switch.a", "switch_l2": "switch.b"}, {"0": 0, "1": 2000, "2": 4000},
            {"switch.a": "on", "switch.b": "on"}, {"switch.a": "off", "switch.b": "off"}, id="relays",
        ),
        pytest.param(
            "current", {"current": "number.x", "switch": "switch.y"}, None,
            {"number.x": "16", "switch.y": "on"}, {"number.x": "0", "switch.y": "off"}, id="current",
        ),
    ],
)
async def test_an_own_consumer_is_switched_off(
    library: ProfileLibrary, tmp_path: Path, ending: Ending, profile: str, roles: dict[str, str], steps: dict[str, float] | None,
    on: dict[str, str], off: dict[str, str],
) -> None:
    """It has no logic of its own: left on, a heating rod would heat until somebody notices."""
    house = House("shelly", off)
    config = config_of(
        device_of(f"generic/{profile}", role_overrides={r: RoleOverride(entity_id=e) for r, e in roles.items()}, power_steps=steps)
    )
    controller = house.controller(library.profiles[f"generic/{profile}"], tmp_path)
    await controller.tick(config, FULL, NOW, house.snapshot(), NOW, None)
    assert house.values == on

    await ending(house, controller, config, FULL)
    assert house.values == off


@pytest.mark.parametrize(
    "ending", [pytest.param(_switched_off, id="switched-off"), pytest.param(_watchdog, id="watchdog")]
)
@pytest.mark.parametrize(
    ("profile", "states", "plan"),
    [
        pytest.param(CHARGER, {"select.frc": "neutral", "number.amp": "13.0", "select.psm": "auto"}, LITTLE, id="charger"),
        pytest.param(MODES, {"select.mode": "minpv"}, plan_of({}), id="only-a-mode"),
        pytest.param(
            BATTERY, {"select.mode": "Self Use", "select.command": "self", "number.limit": "7000.0", "sensor.output": "6000"},
            plan_of({"action": "force_charge", "curtail_w": 4000, "pv_w": 6000}), id="battery-and-pv-limit",
        ),
    ],
)
async def test_a_device_is_as_it_was_before(
    tmp_path: Path, ending: Ending, profile: dict[str, Any], states: dict[str, str], plan: Any
) -> None:
    """Everything Sunflow changed is set back: action, current, phases, PV limit and mode."""
    house = House("box", states)
    controller = house.controller(profile, tmp_path)
    live = SimpleNamespace(grid_w=-3000.0, pv_w=2500.0, battery_w=0.0, consumers={"dev1": 2300.0}, levels={}, soc_wh=None)
    for minute in range(4):
        await controller.tick(config_of(device_of("box")), plan, NOW, house.snapshot(), after(minute), live)
    assert [entity for entity, value in house.values.items() if value == states[entity] and not entity.startswith("sensor.")] == []

    await ending(house, controller, config_of(device_of("box")), plan)
    assert house.values == states


async def test_the_watchdogs_calls_are_there_from_the_first_minute(tmp_path: Path) -> None:
    """A device switched on later is in them at once, one handed back no longer."""
    house = House("box", {"select.mode": "minpv"})
    controller = house.controller(MODES, tmp_path)
    seen = []
    for minute, enabled in enumerate((False, True, False)):
        await controller.tick(config_of(device_of("box"), enabled=enabled), plan_of({}), NOW, house.snapshot(), after(minute), None)
        seen.append([call["data"] for call in controller.fallback])
    assert seen == [[], [{"option": "minpv"}], []]


AWAY = {"select.mode": "unavailable", "select.command": "unavailable"}


def _battery() -> House:
    states = {"select.mode": "Self Use", "select.command": "self", "number.limit": "10000", "sensor.output": "0"}
    return House("x", states, uids={e: e.split(".")[1] for e in states})


async def test_a_device_not_handed_back_says_so_after_a_restart_too(tmp_path: Path) -> None:
    """The new run did not control it, yet it still carries out the last command."""
    house, config = _battery(), config_of(device_of("box", name="Speicher"))
    plan = plan_of({"action": "force_charge", "action_power_w": 3000})
    await house.controller(BATTERY, tmp_path).tick(config, plan, NOW, house.snapshot(), NOW, None)
    command = house.values["select.command"]
    house.values.update(AWAY)
    config.control.devices["dev1"] = False

    restarted = house.controller(BATTERY, tmp_path)
    await restarted.tick(config, plan, after(1), house.snapshot(), after(1), None)

    assert command == "charge"
    assert "nicht verfügbar" in (restarted.statuses["dev1"].error or "")


async def test_an_error_ends_with_the_control_of_the_device(tmp_path: Path) -> None:
    """Never taken over and switched off again: nothing is tried any more, so nothing "is tried again in a minute"."""
    house, config = _battery(), config_of(device_of("box", name="Speicher"))
    house.values.update(AWAY)
    plan = plan_of({"action": "force_charge", "action_power_w": 3000})
    controller = house.controller(BATTERY, tmp_path)
    await controller.tick(config, plan, NOW, house.snapshot(), NOW, None)
    failed = controller.statuses["dev1"].error
    config.control.devices["dev1"] = False

    await controller.tick(config, plan, after(1), house.snapshot(), after(1), None)

    assert failed is not None
    assert controller.statuses["dev1"].error is None


@pytest.fixture
def two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[House, PlanController, SunflowConfig]:
    """Two chargers, stopped by Sunflow; one that does not answer is given up quickly."""
    monkeypatch.setattr(controller_module, "RELEASE_TIMEOUT", timedelta(seconds=0.05))
    names = ("a", "b")
    house = House(
        "box", {f"select.{n}_{key}": state for n in names for key, state in (("frc", "neutral"), ("psm", "auto"))} | {
            f"number.{n}_amp": "16" for n in names
        }, owners={f"{kind}.{n}_{key}": n for n in names for kind, key in (("select", "frc"), ("select", "psm"), ("number", "amp"))},
    )
    return house, house.controller(CHARGER, tmp_path), config_of(*(device_of("box", n, n, n) for n in names))


async def test_a_device_that_hangs_does_not_keep_the_others(
    two: tuple[House, PlanController, SunflowConfig], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The App has little time to stop: all are handed back at once, each on its own."""
    house, controller, config = two
    await controller.tick(config, plan_of({}), NOW, house.snapshot(), NOW, None)
    ordinary = controller._access_for

    async def never(*_: Any) -> Any:
        await asyncio.sleep(60)

    answers = {"a": lambda access: replace(access, plan=never), "b": lambda access: access}

    def access_for(device: Any) -> DeviceAccess:
        return answers[device.id](ordinary(device))

    monkeypatch.setattr(controller, "_access_for", access_for)
    await controller.release_all(config)
    assert (house.values["select.a_frc"], house.values["select.b_frc"]) == ("off", "neutral")
    assert "a not handed back: it did not answer in time" in caplog.text


async def test_a_device_without_its_profile_does_not_keep_the_others(
    two: tuple[House, PlanController, SunflowConfig], caplog: pytest.LogCaptureFixture
) -> None:
    """A user profile was removed while its device was controlled."""
    house, controller, config = two
    await controller.tick(config, plan_of({}), NOW, house.snapshot(), NOW, None)
    config.devices[0].profile = "gone"
    await controller.release_all(config)
    assert (house.values["select.a_frc"], house.values["select.b_frc"]) == ("off", "neutral")
    assert "a not handed back: its profile gone is not loaded" in caplog.text


async def test_shutdown_hands_back_devices_and_heat_pump(caplog: pytest.LogCaptureFixture) -> None:
    """A failure of one is logged and does not keep the other."""
    done = []

    async def hand_back_all(now: Any) -> None:
        done.append("heat pump")

    async def release_all(config: Any) -> None:
        raise ValueError("no connection")

    app = FastAPI()
    app.state.store = SimpleNamespace(load=lambda: None)
    app.state.controller = SimpleNamespace(release_all=release_all, blocked=None)
    app.state.runner = SimpleNamespace(heat_pump=SimpleNamespace(flow=SimpleNamespace(hand_back_all=hand_back_all)))
    with caplog.at_level(logging.ERROR):
        await app_module._hand_back_all(app)
    assert done == ["heat pump"]
    assert "Handing back on shutdown failed: no connection" in caplog.text
