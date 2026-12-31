"""Battery commands at the makes that need more than the command itself: a permission of its own, a default for the time
after the command ran out."""

from pathlib import Path
from typing import Any

import pytest
from sunflow.devices.profiles import ProfileLibrary

from tests.house import House, after, config_of, device_of, plan_of

GROWATT, STOREDGE = "solax_modbus/growatt_hybrid", "solaredge_modbus/storedge"
REMOTE, POWER = "select.growatt_vpp_remote_control", "number.growatt_vpp_power"
ALLOWED, RENAMED = "select.growatt_vpp_allow_ac_charging", "select.growatt_vpp_allow_ac_charging_2"
VPP = {"select.growatt_vpp_status": "Enabled", REMOTE: "Disabled", POWER: "0", "number.growatt_vpp_time": "0", "sensor.growatt_battery_soc": "30"}
CONTROL, COMMAND, DEFAULT = (f"select.solaredge_storage_{key}_mode" for key in ("control", "command", "default"))
CHARGE_LIMIT, DISCHARGE_LIMIT = "number.solaredge_charge_limit", "number.solaredge_discharge_limit"
SIZES = {"sensor.solaredge_max_charge_power": "5000", "sensor.solaredge_max_discharge_power": "5000"}
SELF_CONSUMPTION, OFF = "maximize_self_consumption", "solar_power_only_off"
# The register's default, which Home Assistant's own integration has no entity for; it reads the settings every 5 minutes
TIMEOUT_MIN, POLL_MIN = 60, 5


@pytest.mark.parametrize(
    ("selectors", "uids", "allowed"),
    [
        pytest.param({ALLOWED: "Disabled"}, {}, ALLOWED, id="until-2026.11"),
        pytest.param({ALLOWED: "Disabled"}, {ALLOWED: "growatt_allow_ac_charging"}, ALLOWED, id="set-up-with-2026.12.02"),
        # Home Assistant keeps the entity the integration no longer provides
        pytest.param({ALLOWED: "unavailable", RENAMED: "Disabled"}, {RENAMED: "growatt_allow_ac_charging"}, RENAMED, id="updated"),
    ],
)
async def test_growatt_may_charge_from_the_grid(
    library: ProfileLibrary, tmp_path: Path, selectors: dict[str, str], uids: dict[str, str], allowed: str
) -> None:
    """solax_modbus 2026.12.02 dropped "vpp_" from the key of the permission: without it the battery does not charge."""
    house = House("solax_modbus", VPP | selectors, uids)
    controller = house.controller(library.profiles[GROWATT], tmp_path)
    charge = plan_of({"action": "force_charge", "action_power_w": 5000})

    await controller.tick(config_of(device_of(GROWATT, name="Growatt")), charge, after(0), house.snapshot(), after(0), None)

    assert (float(house.values[POWER]), house.values[REMOTE], house.values[allowed]) == (62, "Enabled", "Enabled")
    assert controller.statuses["dev1"].error is None


class StorEdge(House):
    """The inverter behind the entities: they show what was written at once, everything else with the next poll."""

    def __init__(self) -> None:
        """Self-consumption, not controlled yet; somebody had set the default to "off"."""
        self.inverter = {COMMAND: SELF_CONSUMPTION, CHARGE_LIMIT: "5000", DISCHARGE_LIMIT: "5000"}
        states = {CONTROL: SELF_CONSUMPTION, DEFAULT: OFF} | self.inverter | SIZES
        uids = {e: f"7E1_battery_4A1_{e.removeprefix('sensor.solaredge_')}" for e in SIZES}
        super().__init__("solaredge_modbus", states, uids)
        self.minute = self.told = 0

    async def call_service(self, domain: str, service: str, data: dict[str, Any], target: dict[str, str] | None = None) -> None:
        """A command reaches the inverter and starts its timeout again."""
        await super().call_service(domain, service, data, target)
        self.inverter = {e: self.values[e] for e in self.inverter}
        self.told = self.minute

    def passes(self, minute: int) -> None:
        """The integration polls, then a command that ran out gives way to the default mode."""
        self.minute = minute
        self.values |= self.inverter if minute % POLL_MIN == 0 else {}
        ran_out = {COMMAND: self.values[DEFAULT], CHARGE_LIMIT: "5000", DISCHARGE_LIMIT: "5000"}
        self.inverter |= ran_out if minute - self.told >= TIMEOUT_MIN else {}


async def test_solaredge_keeps_a_command_longer_than_an_hour(library: ProfileLibrary, tmp_path: Path) -> None:
    """A car charges at night, the battery is kept for the morning."""
    house = StorEdge()
    controller = house.controller(library.profiles[STOREDGE], tmp_path)
    config, hold = config_of(device_of(STOREDGE, name="StorEdge")), plan_of({"action": "hold"})
    limits = []

    for minute in range(1, 241):
        house.passes(minute)
        await controller.tick(config, hold, after(minute), house.snapshot(), after(minute), None)
        limits.append(float(house.inverter[DISCHARGE_LIMIT]))

    assert set(limits) == {0}


async def test_solaredge_runs_on_its_own_once_sunflow_is_silent(library: ProfileLibrary, tmp_path: Path) -> None:
    """The computer fails while the battery is held: an hour later it covers the house again, instead of standing still."""
    house = StorEdge()
    controller = house.controller(library.profiles[STOREDGE], tmp_path)
    hold = plan_of({"action": "hold"})
    await controller.tick(config_of(device_of(STOREDGE, name="StorEdge")), hold, after(0), house.snapshot(), after(0), None)

    house.passes(TIMEOUT_MIN)

    assert (house.inverter[COMMAND], float(house.inverter[DISCHARGE_LIMIT])) == (SELF_CONSUMPTION, 5000)
