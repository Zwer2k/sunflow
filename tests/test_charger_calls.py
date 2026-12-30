"""Chargers driven by action calls (Easee, KEBA, a current over MQTT): the calls cannot be read back."""

from pathlib import Path
from typing import Any

import pytest
from sunflow.control.journal import ControlJournal

from tests.house import House, after, config_of, device_of, plan_of

CLOUD: dict[str, Any] = {
    "profile": "cloud",
    "capabilities": ["loadpoint"],
    "roles": {"charge_power": {"key": "power", "canonical_unit": "W"}},
    "charge_control": {
        "charge": [
            {"service": {"action": "cloud.set_limit", "data": {"current": "{{ current_a }}"}}},
            {"service": {"action": "cloud.command", "data": {"command": "resume"}}},
        ],
        "stop": [{"service": {"action": "cloud.command", "data": {"command": "pause"}}}],
        "release": [{"service": {"action": "cloud.command", "data": {"command": "own"}}}],
    },
    "parameters": {
        "phases": {"default": 3, "unit": ""}, "max_power": {"default": 11000, "unit": "W"},
        "min_current_a": {"default": 6, "unit": "A"}, "max_current_a": {"default": 16, "unit": "A"},
    },
}
CHARGE = plan_of({"flex_w": {"Wallbox": 11000}, "import_w": 11000})
STOP = plan_of({})


class Charger:
    """The charger, its control and what was sent to it."""

    def __init__(self, data_dir: Path) -> None:
        """Not charging yet."""
        self.house = House("cloud", {"sensor.power": "0"})
        self.journal = ControlJournal(data_dir)
        self.controller = self.house.controller(CLOUD, data_dir, self.journal)

    async def run(self, plan: Any, minutes: range) -> list[str]:
        """Follow the plan in these minutes; the commands sent meanwhile."""
        before = len(self.house.calls)
        for minute in minutes:
            now = after(minute)
            await self.controller.tick(config_of(device_of("cloud")), plan, now, self.house.snapshot(), now, None)
        return [str(data.get("command", data.get("current"))) for _, data, _ in self.house.calls[before:]]


@pytest.fixture
def charger(tmp_path: Path) -> Charger:
    """A charger with action calls only."""
    return Charger(tmp_path)


async def test_it_charges_again_right_after_a_stop(charger: Charger) -> None:
    """The same current as before the stop: the start is sent all the same."""
    assert await charger.run(CHARGE, range(1)) == ["16", "resume"]
    assert await charger.run(STOP, range(1, 2)) == ["pause"]
    assert await charger.run(CHARGE, range(2, 3)) == ["16", "resume"]


async def test_calls_are_repeated_now_and_then_but_noted_once(charger: Charger) -> None:
    """One lost call must not last: the current goes out again every 5 minutes, a stop every 15; the log shows each once."""
    assert await charger.run(CHARGE, range(11)) == ["16", "resume"] * 3
    assert await charger.run(STOP, range(11, 42)) == ["pause"] * 3
    assert [e["action"] for e in charger.journal.entries(after(-1))] == ["stop", "charge"]


async def test_a_stop_is_repeated_at_once_while_it_still_charges(charger: Charger) -> None:
    """Started at the charger or its app, or the stop got lost: the plan says no."""
    await charger.run(STOP, range(2))
    charger.house.values["sensor.power"] = "7000"
    assert await charger.run(STOP, range(2, 4)) == ["pause"] * 2
    charger.house.values["sensor.power"] = "0"
    assert await charger.run(STOP, range(4, 8)) == []


async def test_a_release_is_sent_once(charger: Charger) -> None:
    """Without a plan the charger belongs to its own app; what is set there is not overwritten."""
    assert await charger.run(None, range(40)) == ["own"]
