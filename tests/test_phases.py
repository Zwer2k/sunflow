"""Tests for switching a charger between 1 and 3 phases."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.control.controller import PlanController, TakeoverMarker
from sunflow.control.phases import PhaseSettings, PhaseState, PhaseStore, choose_phases
from sunflow.devices.profiles import ProfileLibrary

from tests.house import House, after, config_of, device_of, plan_of

NOW = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)
SETTINGS = PhaseSettings()


def _state(powers: list[float], last_switch: datetime | None = None, switches: int = 0) -> PhaseState:
    """Minute samples ending now, oldest first."""
    state = PhaseState(last_switch=last_switch, day=NOW.date() if switches else None, switches=switches)
    for i, power in enumerate(powers):
        state.add(NOW - timedelta(minutes=len(powers) - 1 - i), power)
    return state


@pytest.mark.parametrize(
    ("current", "powers", "ahead", "expected"),
    [
        pytest.param(1, [5000] * 6, 6000, 3, id="up-after-five-stable-minutes"),
        pytest.param(1, [5000] * 3, 6000, 1, id="up-not-before-the-delay"),
        pytest.param(1, [6000, 6000, 2000, 6000, 6000, 6000], None, 3, id="up-by-mean-despite-a-cloud"),
        pytest.param(1, [5000] * 6, 2000, 1, id="up-not-when-the-plan-expects-little-next"),
        pytest.param(1, [4200] * 6, 6000, 1, id="between-the-thresholds-stays"),
        pytest.param(3, [4200] * 6, None, 3, id="between-the-thresholds-stays-up"),
        pytest.param(3, [3000] * 3, None, 1, id="down-after-two-minutes"),
        pytest.param(3, [5000, 5000, 3000], None, 3, id="down-not-on-one-dip"),
    ],
)
def test_following_pv(current: int, powers: list[float], ahead: float | None, expected: int) -> None:
    """Following the surplus switches by the mean over the delay, with hysteresis and a look ahead."""
    assert choose_phases(current, NOW, powers[-1], _state(powers), SETTINGS, False, ahead) == expected


@pytest.mark.parametrize(
    ("current", "power", "expected"),
    [
        pytest.param(1, 7000, 3, id="planned-high-at-once"),
        pytest.param(3, 2500, 1, id="planned-low-at-once"),
        pytest.param(1, 4200, 1, id="planned-in-between-keeps"),
    ],
)
def test_steady_plan_switches_at_once(current: int, power: float, expected: int) -> None:
    """A planned fixed power (e.g. from the grid) picks the phases without waiting."""
    assert choose_phases(current, NOW, power, _state([power]), SETTINGS, True, None) == expected


@pytest.mark.parametrize(
    ("state", "settings", "expected"),
    [
        pytest.param(_state([3000] * 3, last_switch=NOW - timedelta(minutes=10)), SETTINGS, 3, id="minimum-interval"),
        pytest.param(_state([3000] * 3, switches=12), SETTINGS, 3, id="daily-limit"),
        pytest.param(_state([3000] * 3), PhaseSettings(mode=3), 3, id="fixed-three"),
        pytest.param(_state([9000] * 6), PhaseSettings(mode=1), 1, id="fixed-one"),
    ],
)
def test_limits_and_fixed_modes(state: PhaseState, settings: PhaseSettings, expected: int) -> None:
    """Interval, daily limit and a fixed mode keep the phases."""
    current = 1 if settings.mode == 1 else 3
    assert choose_phases(current, NOW, state.samples[-1][1], state, settings, False, None) == expected


def test_settings_from_parameters() -> None:
    """Down never lies above up, whatever was entered."""
    settings = PhaseSettings.of({"phase_mode": 0, "phase_up_w": 5000, "phase_down_w": 6000, "phase_up_delay_min": 3})
    assert (settings.up_w, settings.down_w, settings.up_delay) == (5000, 5000, timedelta(minutes=3))


GOE = {
    "capabilities": ["loadpoint"],
    "roles": {"phase_mode": {"key": "select-psm-psm"}},
    "charge_control": {"charge": [], "stop": [], "release": []},
    "phase_switch": {"remember": {"key": "select-psm-psm"}, "one": [], "three": []},
    "parameters": {
        "phases": {"default": 3}, "min_current_a": {"default": 6}, "max_current_a": {"default": 16},
        "max_power": {"default": 11000}, "phase_mode": {"default": 0},
    },
}


class PhaseCharger:
    """A charger with a phase mode select; records charge currents and phase switches."""

    def __init__(self) -> None:
        """Start on three phases."""
        self.option = "three_phases"
        self.actions: list[tuple[str, Any]] = []

    def snapshot(self) -> Any:
        """Its phase mode select as Home Assistant shows it."""
        from types import SimpleNamespace

        entity = {"entity_id": "select.psm", "unique_id": "123456-select-psm-psm", "device_id": "d"}
        return SimpleNamespace(devices=[], entities=[entity], states={"select.psm": {"state": self.option, "attributes": {}}})

    def access(self) -> Any:
        """Calls as the controller gets them."""
        from sunflow.control.controller import DeviceAccess
        from sunflow.devices.executor import PlannedCall

        options = {"phases_one": "one_phase", "phases_three": "three_phases"}

        async def plan(action: str, runtime: dict[str, Any]) -> tuple[list[PlannedCall], dict[str, Any]]:
            option = options.get(action) or runtime.get("phase_option")
            data = {"option": option} if option else dict(runtime)
            return [PlannedCall(domain="x", service=action, data=data, entity_id=f"x.{action}", storage="volatile", write="always")], {}

        async def run(calls: list[PlannedCall], states: dict[str, Any], force: bool = False) -> None:
            for call in calls:
                if call.service.startswith("phases_"):
                    self.option = call.data["option"]
                self.actions.append((call.service, call.data.get("option", call.data.get("current_a"))))
                call.status = "done"

        return DeviceAccess(plan=plan, run=run, release="release")


async def test_charger_drops_to_one_phase_and_gets_its_mode_back(tmp_path: Path) -> None:
    """Too little surplus for 3 x 6 A: after the delay it charges on one phase; handing back restores the mode."""
    from types import SimpleNamespace

    from sunflow.config.models import ControlSettings, DeviceConfig, SunflowConfig
    from sunflow.control.controller import PlanController, TakeoverMarker

    charger = PhaseCharger()
    controller = PlanController(TakeoverMarker(tmp_path), lambda d: charger.access(), lambda: {"goe": GOE})
    device = DeviceConfig(id="wb", ha_device_id="d", profile="goe", profile_version=1, name="Wallbox")
    config = SunflowConfig(devices=[device], control=ControlSettings(enabled=True, devices={"wb": True}))
    slot = SimpleNamespace(
        start=NOW.replace(minute=0), end=NOW.replace(minute=15), action="auto", action_power_w=None,
        flex_w={"Wallbox": 2500}, pv_w=4000,
    )
    plan = SimpleNamespace(plan=SimpleNamespace(slots=[slot]))
    # The planned 2.5 kW are exported while the car waits
    live = SimpleNamespace(pv_w=4000, grid_w=-2500, battery_w=0)

    for minute in range(3):
        await controller.tick(config, plan, NOW, charger.snapshot(), NOW + timedelta(minutes=minute), live)

    assert ("phases_one", "one_phase") in charger.actions
    # 2.5 kW on one phase: 11 A
    assert charger.actions[-1] == ("charge", 11)
    assert controller.statuses["wb"].phases == 1

    off = config.model_copy(update={"control": ControlSettings(enabled=False)})
    await controller.tick(off, plan, NOW, charger.snapshot(), NOW + timedelta(minutes=4), live)
    assert charger.option == "three_phases"


def test_delays_and_interval_never_below_their_minimum() -> None:
    """Values stored before the lower bounds still never switch at once or more often than every 5 minutes."""
    settings = PhaseSettings.of(
        {"phase_up_delay_min": 0, "phase_down_delay_min": 0, "phase_min_interval_min": 0, "phase_max_switches_day": 0}
    )
    assert (settings.up_delay, settings.down_delay, settings.min_interval, settings.max_per_day) == (
        timedelta(minutes=1), timedelta(minutes=1), timedelta(minutes=5), 1,
    )


BOX: dict[str, Any] = {
    "profile": "box",
    "capabilities": ["loadpoint"],
    "roles": {"current": {"key": "amp"}},
    "charge_control": {
        "charge": [
            {"number": {"key": "amp", "value": "{{ current_a }}", "write": "if_differs"}},
            {"select": {"key": "frc", "option": "on", "write": "if_differs"}},
        ],
        "stop": [{"select": {"key": "frc", "option": "off", "write": "if_differs"}}],
        "release": [{"select": {"key": "frc", "option": "neutral", "write": "if_differs"}}],
    },
    "parameters": {
        "phases": {"default": 3, "unit": ""}, "max_power": {"default": 11000, "unit": "W"},
        "min_current_a": {"default": 6, "unit": "A"}, "max_current_a": {"default": 16, "unit": "A"},
    },
}
SELECT = {
    "remember": {"key": "psm"},
    "one": [{"select": {"key": "psm", "option": "one_phase", "storage": "eeprom", "write": "if_differs"}}],
    "three": [{"select": {"key": "psm", "option": "three_phases", "storage": "eeprom", "write": "if_differs"}}],
}
SWITCH = {
    "one": [{"switch": {"key": "single", "state": "on", "storage": "eeprom", "write": "if_differs"}}],
    "three": [{"switch": {"key": "single", "state": "off", "storage": "eeprom", "write": "if_differs"}}],
}
CALL = {
    "one": [{"service": {"action": "box.phases", "data": {"serial": "{{ device_serial }}", "count": 1}}}],
    "three": [{"service": {"action": "box.phases", "data": {"serial": "{{ device_serial }}", "count": 3}}}],
}
BASE = {"select.frc": "neutral", "number.amp": "16"}
# 2.3 kW of surplus: too little for three phases
LITTLE = plan_of({"flex_w": {"Wallbox": 2300}, "pv_w": 2500}, {"flex_w": {"Wallbox": 2300}, "pv_w": 2500})
LIVE = SimpleNamespace(grid_w=0.0, pv_w=2500.0, battery_w=0.0, consumers={"dev1": 2300.0}, levels={}, soc_wh=None)


async def _follow(controller: PlanController, house: House, minutes: range, enabled: bool = True) -> list[tuple[int | None, str | None, str]]:
    """Charge from little surplus in these minutes: phases, action and current per minute."""
    seen = []
    for minute in minutes:
        now = after(minute)
        await controller.tick(config_of(device_of("box"), enabled=enabled), LITTLE, now, house.snapshot(), now, LIVE)
        status = controller.statuses["dev1"]
        seen.append((status.phases, status.action, house.values["number.amp"]))
    return seen


@pytest.mark.parametrize(
    ("switch", "states"),
    [
        pytest.param(SWITCH, BASE | {"switch.single": "off"}, id="switch"),
        # Nothing to read back: what Sunflow set counts
        pytest.param(CALL, BASE, id="action-call"),
    ],
)
async def test_phases_without_a_mode_to_remember(tmp_path: Path, switch: dict[str, Any], states: dict[str, str]) -> None:
    """Switched to one phase it charges with that phase's current, stays there, and is on three again when handed back."""
    house = House("box", states)
    controller = house.controller(BOX | {"phase_switch": switch}, tmp_path)

    seen = await _follow(controller, house, range(40))
    assert seen[-1] == (1, "charge", "10")
    # Not switched again although the charger may not tell its phases
    assert len([c for c in house.calls if c[0] in ("switch.turn_on", "box.phases")]) == 1

    # A restart forgets neither the phases nor the switch made today
    again = house.controller(BOX | {"phase_switch": switch}, tmp_path)
    assert await _follow(again, house, range(40, 43)) == [(1, "charge", "10")] * 3
    assert again._phases.of("dev1").switches == 1

    await _follow(again, house, range(43, 44), enabled=False)
    back = [c for c in house.calls if c[0] in ("switch.turn_off", "box.phases")][-1]
    assert (back[0], back[1].get("count")) in (("switch.turn_off", None), ("box.phases", 3))
    assert TakeoverMarker(tmp_path).get() == {}


@pytest.mark.parametrize("state", ["unavailable", "unknown"])
async def test_the_phase_mode_is_not_touched_while_unreadable(tmp_path: Path, state: str) -> None:
    """What was set before could not be restored later: it charges on three phases meanwhile, then switches."""
    house = House("box", BASE | {"select.psm": state})
    controller = house.controller(BOX | {"phase_switch": SELECT}, tmp_path)
    await _follow(controller, house, range(5))
    assert house.values["select.psm"] == state
    assert controller.statuses["dev1"].error is None

    house.values["select.psm"] = "auto"
    await _follow(controller, house, range(5, 10))
    assert house.values["select.psm"] == "one_phase"
    await _follow(controller, house, range(10, 11), enabled=False)
    assert house.values["select.psm"] == "auto"


async def test_a_failing_phase_switch_does_not_stop_the_control(tmp_path: Path) -> None:
    """The charger refuses: it goes on with the phases it has, with a warning, and the switch is tried again less and less often."""
    house = House("box", BASE | {"number.count": "3"}, maximum={"number.count": 0})
    count = {
        name: [{"number": {"key": "count", "value": value, "storage": "eeprom", "write": "if_differs"}}] for name, value in (("one", 1), ("three", 3))
    }
    controller = house.controller(BOX | {"phase_switch": count}, tmp_path)

    seen = await _follow(controller, house, range(30))

    status = controller.statuses["dev1"]
    assert (seen[-1][:2], status.error) == ((3, "stop"), None)
    assert status.warning is not None
    assert status.warning.startswith("Phasen nicht umgeschaltet: ")
    # After 2, 7 and 17 minutes
    assert len([c for c in house.calls if c[2] == "number.count"]) == 3


async def test_easee_switches_its_phases(library: ProfileLibrary, tmp_path: Path) -> None:
    """Its phase mode is an action call naming the charger by its serial number; it waits 5 minutes before going down."""
    house = House("easee", {"sensor.status": "charging", "sensor.power": "0"})
    controller = house.controller(library.profiles["easee/charger"], tmp_path)
    for minute in range(7):
        now = after(minute)
        await controller.tick(config_of(device_of("easee/charger")), LITTLE, now, house.snapshot(), now, LIVE)
    assert [c[1] for c in house.calls if c[0] == "easee.set_charger_phase_mode"] == [{"charger_id": "SN1", "phase_mode": "1_phase"}]
    assert controller.statuses["dev1"].error is None


def test_state_of_older_versions(tmp_path: Path) -> None:
    """Only the mode from before was kept; one remembered while the charger was away is not restored."""
    (tmp_path / "phase_modes.json").write_text('{"a": "auto", "b": "unavailable", "c": null}')
    store = PhaseStore(tmp_path)
    assert [store.of(d).restore() for d in ("a", "b", "c", "new")] == [{"phase_option": "auto"}, None, None, None]
