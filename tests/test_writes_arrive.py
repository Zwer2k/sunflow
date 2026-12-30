"""Writes that do not reach the device: unavailable entities, the daily limit of flash writes, a mode left by itself."""

from datetime import timedelta
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.control.controller import TakeoverMarker
from sunflow.control.journal import ControlJournal
from sunflow.devices.profiles import ProfileLibrary

from tests.house import House, after, config_of, device_of, plan_of
from tests.test_control import NOW

LIMIT = "number.active_power_fixed_value_derating"
DISCHARGE = "number.storage_maximum_discharging_power"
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
REMOTE: dict[str, Any] = {
    "profile": "remote",
    "capabilities": ["battery_control"],
    "roles": {},
    "control_mode": {"key": "mode", "option": "Remote Control"},
    "battery_control": {
        "auto": [{"select": {"key": "command", "option": "self", "write": "if_differs"}}],
        "hold": [{"select": {"key": "command", "option": "hold", "write": "if_differs"}}],
    },
    "parameters": {},
}


def _live(grid_w: float, pv_w: float = 6000.0) -> SimpleNamespace:
    return SimpleNamespace(grid_w=grid_w, pv_w=pv_w, battery_w=0.0, consumers={}, levels={}, soc_wh=None)


async def test_the_pv_limit_is_lifted_although_the_days_writes_are_used_up(library: ProfileLibrary, tmp_path: Path) -> None:
    """A changing limit stored in flash uses up its writes; lifting it still goes through, else the PV stays limited."""
    house = House("huawei_solar", {LIMIT: "10000", "sensor.input_power": "6000", "sensor.active_power": "6000"})
    config = config_of(device_of("huawei_solar/pv_only", parameters={"max_ac_power": 10000}))
    controller = house.controller(library.profiles["huawei_solar/pv_only"], tmp_path)

    for minute in range(40):
        # Two loads in turn: another limit every minute
        live = _live(-3000.0 if minute % 2 else 1000.0)
        await controller.tick(config, plan_of({"curtail_w": 2000, "pv_w": 6000}), after(minute), house.snapshot(), after(minute), live)
    assert float(house.values[LIMIT]) < 10000
    await controller.tick(config, plan_of({}), after(40), house.snapshot(), after(40), None)

    assert float(house.values[LIMIT]) == 10000


@pytest.mark.parametrize(
    "last",
    [
        # The day's last write a control action may make puts the battery on hold
        pytest.param(8, id="last-write-is-a-hold"),
        pytest.param(9, id="last-write-is-self-consumption"),
    ],
)
async def test_a_battery_does_not_stay_on_hold_when_the_days_writes_are_used_up(
    library: ProfileLibrary, tmp_path: Path, last: int
) -> None:
    """Going back to self-consumption has writes of its own, handing the battery back even beyond the limit."""
    house = House("huawei_solar", {DISCHARGE: "5000", LIMIT: "10000"})
    device = device_of("huawei_solar/sun2000_luna2000", parameters={"max_discharge": 5000, "max_charge": 5000, "max_ac_power": 10000})
    journal = ControlJournal(tmp_path)
    controller = house.controller(library.profiles["huawei_solar/sun2000_luna2000"], tmp_path, journal)

    for minute in range(20):
        action = "hold" if minute % 2 == last % 2 else "auto"
        await controller.tick(config_of(device), plan_of({"action": action}), after(minute), house.snapshot(), after(minute), None)
    await controller.tick(config_of(device), plan_of({"action": "auto"}), after(20), house.snapshot(), after(20), None)
    assert float(house.values[DISCHARGE]) == 5000

    # A hold refused for the rest of the day is one entry, not one a minute
    noted = len(journal.entries(NOW - timedelta(hours=1)))
    for minute in range(21, 26):
        await controller.tick(config_of(device), plan_of({"action": "hold"}), after(minute), house.snapshot(), after(minute), None)
    assert controller.statuses["dev1"].note == f"{DISCHARGE}: Schreiblimit für heute erreicht, bleibt beim letzten Wert"
    assert len(journal.entries(NOW - timedelta(hours=1))) == noted + 1

    house.values[DISCHARGE] = "0"
    await controller.tick(config_of(device, enabled=False), None, None, house.snapshot(), after(26), None)
    assert float(house.values[DISCHARGE]) == 5000
    assert TakeoverMarker(tmp_path).get() == {}


async def test_a_command_to_an_unavailable_entity_did_not_arrive(tmp_path: Path) -> None:
    """Home Assistant leaves the entity out and answers with success: Sunflow tells, and stops charging once it is back."""
    house = House("box", {"select.frc": "neutral", "number.amp": "16"})
    journal = ControlJournal(tmp_path)
    controller = house.controller(BOX, tmp_path, journal)
    config, charge, stop = config_of(device_of("box")), plan_of({"flex_w": {"Wallbox": 11000}, "import_w": 11000}), plan_of({})
    await controller.tick(config, charge, NOW, house.snapshot(), NOW, None)
    assert house.values["select.frc"] == "on"

    house.values["select.frc"] = "unavailable"
    for minute in range(1, 6):
        await controller.tick(config, stop, after(minute), house.snapshot(), after(minute), None)
    assert controller.statuses["dev1"].error == "select.frc ist in Home Assistant nicht verfügbar"
    assert [e["action"] for e in journal.entries(NOW - timedelta(hours=1))] == ["stop", "charge"]

    house.values["select.frc"] = "on"
    await controller.tick(config, stop, after(6), house.snapshot(), after(6), None)
    assert (house.values["select.frc"], controller.statuses["dev1"].error) == ("off", None)


async def test_an_unavailable_device_is_handed_back_once_it_answers(tmp_path: Path) -> None:
    """Switched off while the wallbox is away: it stays marked and gets its own logic back later."""
    house = House("box", {"select.frc": "neutral", "number.amp": "16"})
    controller = house.controller(BOX, tmp_path)
    await controller.tick(config_of(device_of("box")), plan_of({}), NOW, house.snapshot(), NOW, None)
    assert house.values["select.frc"] == "off"

    house.values["select.frc"] = "unavailable"
    await controller.tick(config_of(device_of("box"), enabled=False), None, None, house.snapshot(), after(1), None)
    assert "dev1" in TakeoverMarker(tmp_path).get()
    house.values["select.frc"] = "off"
    await controller.tick(config_of(device_of("box"), enabled=False), None, None, house.snapshot(), after(2), None)

    assert house.values["select.frc"] == "neutral"
    assert TakeoverMarker(tmp_path).get() == {}


async def test_a_battery_out_of_its_control_mode_is_handed_back(tmp_path: Path) -> None:
    """Left the control mode, the inverter hides the command entities: only its previous mode is restored."""
    house = House("remote", {"select.mode": "Self Consumption", "select.command": "self"})
    controller = house.controller(REMOTE, tmp_path)
    device = device_of("remote")
    await controller.tick(config_of(device), plan_of({"action": "hold"}), NOW, house.snapshot(), NOW, None)
    assert (house.values["select.mode"], house.values["select.command"]) == ("Remote Control", "hold")

    house.values |= {"select.mode": "Backup", "select.command": "unavailable"}
    await controller.tick(config_of(device, enabled=False), None, None, house.snapshot(), after(1), None)

    assert house.values["select.mode"] == "Self Consumption"
    assert TakeoverMarker(tmp_path).get() == {}


async def test_one_error_of_a_device_does_not_hide_another(library: ProfileLibrary, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """The PV limit works, the battery does not: the error stays shown, and is logged when it starts and ends only."""
    house = House("huawei_solar", {DISCHARGE: "unavailable", LIMIT: "10000"})
    device = device_of("huawei_solar/sun2000_luna2000", parameters={"max_discharge": 5000, "max_ac_power": 10000})
    controller = house.controller(library.profiles["huawei_solar/sun2000_luna2000"], tmp_path)
    caplog.set_level(logging.INFO, "sunflow.control.controller")

    for minute in range(3):
        await controller.tick(config_of(device), plan_of({"action": "hold"}), after(minute), house.snapshot(), after(minute), None)
    assert controller.statuses["dev1"].error == f"{DISCHARGE} ist in Home Assistant nicht verfügbar"
    house.values[DISCHARGE] = "5000"
    await controller.tick(config_of(device), plan_of({"action": "hold"}), after(3), house.snapshot(), after(3), None)

    assert controller.statuses["dev1"].error is None
    told = f"Control of Wallbox failed: {DISCHARGE} ist in Home Assistant nicht verfügbar"
    assert [r.getMessage() for r in caplog.records if "failed" in r.getMessage()] == [told, f"Works again: {told}"]


async def test_after_evcc_had_the_battery_everything_is_written_anew(tmp_path: Path) -> None:
    """While evcc controls the battery Sunflow says so and shows no action of its own; what evcc changed need not show."""
    evcc = "sensor.evcc_battery_mode"
    house = House("remote", {"select.mode": "Remote Control", "select.command": "self", evcc: "normal"})
    controller = house.controller(REMOTE, tmp_path)
    config = config_of(device_of("remote"))
    plan = plan_of({"action": "hold"})
    await controller.tick(config, plan, after(0), house.snapshot(), after(0), None)
    status = controller.statuses["dev1"]
    assert (status.active, status.action) == (True, "hold")

    house.values[evcc] = "charge"
    await controller.tick(config, plan, after(1), house.snapshot(), after(1), None)
    assert (status.active, status.action) == (False, None)
    assert status.reason == "evcc steuert gerade den Hausspeicher – Sunflow wartet"

    house.values[evcc] = "normal"
    house.calls.clear()
    await controller.tick(config, plan, after(2), house.snapshot(), after(2), None)

    assert house.calls == [("select.select_option", {"option": "hold"}, "select.command")]
