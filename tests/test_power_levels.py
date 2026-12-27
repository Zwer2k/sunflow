"""Own consumers whose power is a number: levels 0, 1, 2 … or a stepless value."""

import pytest
from fastapi import HTTPException
from sunflow.api.devices import ManualDevice, _manual_setup
from sunflow.control.controller import level_value, setpoint_value
from sunflow.devices.discovery import Snapshot
from sunflow.devices.executor import plan_steps
from sunflow.devices.profiles import ProfileLibrary

SNAPSHOT = Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None)


def test_level_number_setup() -> None:
    """The levels are the number's values; the largest step is the power."""
    overrides, parameters, steps = _manual_setup(
        ManualDevice(name="Heizstab", type="level_number", level_entity="number.rod_level", power_steps={"0": 0, "1": 1000, "2": 2000}),
        SNAPSHOT,
    )

    assert {role: o.entity_id for role, o in overrides.items()} == {"level": "number.rod_level"}
    assert steps == {"0": 0, "1": 1000, "2": 2000}
    assert parameters == {"max_power": 2000}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"type": "level_number", "level_entity": "number.x", "power_steps": {"aus": 0, "1": 1000}}, id="level not a number"),
        pytest.param({"type": "level_number", "level_entity": "number.x", "power_steps": {"1": 1000}}, id="no off level"),
        pytest.param({"type": "level_number", "level_entity": "select.x", "power_steps": {"0": 0, "1": 1000}}, id="select entity"),
        pytest.param({"type": "setpoint", "level_entity": "number.x", "max_power": 3000}, id="setpoint without full value"),
        pytest.param({"type": "setpoint", "level_entity": "number.x", "setpoint_full": 100}, id="setpoint without power"),
    ],
)
def test_number_setup_refused(body: dict[str, object]) -> None:
    """Levels need numbers and an off level, a setpoint its power and value at full power."""
    with pytest.raises(HTTPException):
        _manual_setup(ManualDevice(name="x", **body), SNAPSHOT)


def test_setpoint_setup() -> None:
    """The setpoint keeps its power, the value at full power and the smallest power."""
    overrides, parameters, steps = _manual_setup(
        ManualDevice(name="Heizstab", type="setpoint", level_entity="number.rod_power", max_power=3000, setpoint_full=100, min_power=300),
        SNAPSHOT,
    )

    assert {role: o.entity_id for role, o in overrides.items()} == {"setpoint": "number.rod_power"}
    assert steps is None
    assert parameters == {"max_power": 3000, "setpoint_full": 100, "min_power": 300}


@pytest.mark.parametrize(
    ("power", "params", "expected"),
    [
        pytest.param(1500, {"max_power": 3000, "setpoint_full": 100}, 50.0, id="half in percent"),
        pytest.param(1234, {"max_power": 3000, "setpoint_full": 3000}, 1234.0, id="watts"),
        pytest.param(5000, {"max_power": 3000, "setpoint_full": 255}, 255.0, id="capped at full"),
        pytest.param(-10, {"max_power": 3000, "setpoint_full": 100}, 0.0, id="never below zero"),
        pytest.param(1000, {"setpoint_full": 100}, 0.0, id="without power"),
    ],
)
def test_setpoint_value(power: float, params: dict[str, float], expected: float) -> None:
    """The planned power converted linearly: 0 W is 0, the full power the value at full power."""
    assert setpoint_value(power, params) == expected


@pytest.mark.parametrize(
    ("option", "expected"),
    [pytest.param("2", 2.0, id="level"), pytest.param("0", 0.0, id="off"), pytest.param("aus", 0.0, id="no number")],
)
def test_level_value(option: str, expected: float) -> None:
    """A level is written as its number."""
    assert level_value(option) == expected


@pytest.mark.parametrize(
    ("profile", "action", "role", "variables", "value"),
    [
        pytest.param("generic/level_number", "charge", "level", {"step_value": 2.0}, 2.0, id="level"),
        pytest.param("generic/level_number", "stop", "level", {"off_value": 0.0}, 0.0, id="level off"),
        pytest.param("generic/setpoint", "charge", "setpoint", {"setpoint": 42.5}, 42.5, id="setpoint"),
        pytest.param("generic/setpoint", "stop", "setpoint", {}, 0, id="setpoint off"),
    ],
)
def test_number_profiles_write_the_value(
    library: ProfileLibrary, profile: str, action: str, role: str, variables: dict[str, float], value: float
) -> None:
    """Both profiles set the number entity bound to their role."""
    steps = library.profiles[profile]["charge_control"][action]

    (call,) = plan_steps(steps, variables, [], "ram", {role: f"number.{role}"})

    assert (call.service, call.entity_id, call.data) == ("set_value", f"number.{role}", {"value": value})
