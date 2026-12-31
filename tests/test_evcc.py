"""evcc beside Sunflow: the modes of its loadpoints, whose names changed with evcc 0.316, and who has the home battery."""

from pathlib import Path
from typing import Any

import pytest
from sunflow.config.models import AuxBatteryGuard, ChargingProfile, SunflowConfig, Vehicle
from sunflow.devices import executor
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.ha import HACommandError

from tests.house import House, after, config_of, device_of, plan_of

EVCC, SOFAR = "evcc_intg/loadpoint", "solax_modbus/sofar"
MODE, ALWAYS, VOLTAGE = "select.evcc_garage_mode", "select.evcc_garage_always_charge", "sensor.car_12v"
BEFORE, SINCE = ("off", "pv", "minpv", "now"), ("off", "smart", "now")
NIGHT = plan_of({"flex_w": {"Garage": 11000}, "import_w": 11000})
SUN = plan_of({"flex_w": {"Garage": 5000}, "pv_w": 6000})
LOWEST = "number.passive_mode_battery_power_min"


@pytest.fixture(autouse=True)
def _at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The house here offers its entities without a delay."""
    monkeypatch.setattr(executor, "OFFERED_AFTER", 0)


class EvccHouse(House):
    """A loadpoint with these modes; like every selector of Home Assistant it refuses any other."""

    def __init__(self, mode: str, offered: tuple[str, ...], always: str | None = None) -> None:
        """mode: what it is in, always: the second selector evcc has since 0.316 (None: it has none)."""
        states = {MODE: mode, "sensor.evcc_garage_charge_power": "0", "binary_sensor.evcc_garage_connected": "on", VOLTAGE: "12.6"}
        super().__init__("evcc_intg", states | ({} if always is None else {ALWAYS: always}))
        self.offered = offered

    def snapshot(self) -> Snapshot:
        """The second selector is available while the mode is "smart" only."""
        snapshot = super().snapshot()
        snapshot.states[MODE]["attributes"] = {"options": list(self.offered)}
        hidden = {ALWAYS: {"entity_id": ALWAYS, "state": "unavailable", "attributes": {}}}
        snapshot.states.update(hidden if ALWAYS in self.values and self.values[MODE] != "smart" else {})
        return snapshot

    async def call_service(self, domain: str, service: str, data: dict[str, Any], target: dict[str, str] | None = None) -> None:
        """Home Assistant checks the option before the integration sees it."""
        if target == {"entity_id": MODE} and data["option"] not in self.offered:
            raise HACommandError(f"Option {data['option']} is not valid for entity {MODE}")
        await super().call_service(domain, service, data, target)


def garage(**more: Any) -> SunflowConfig:
    """The loadpoint under control."""
    return config_of(device_of(EVCC, name="Garage")).model_copy(update=more)


def watched_car() -> dict[str, Any]:
    """A car whose 12 V battery Sunflow looks after, at this loadpoint."""
    guard = AuxBatteryGuard(voltage_entity=VOLTAGE, min_voltage_v=12.2, charge_min=5, pause_min=60)
    return {
        "vehicles": [Vehicle(id="car", name="500e", capacity_wh=37000, aux_battery=guard)],
        "charging": [ChargingProfile(vehicle_id="car", wallbox_id="dev1")],
        "selected_vehicles": {"dev1": "car"},
    }


@pytest.mark.parametrize("before", [pytest.param(NIGHT, id="after-the-cheap-night"), pytest.param(plan_of({}), id="after-a-pause")])
@pytest.mark.parametrize(
    ("house", "follows"),
    [
        pytest.param(lambda: EvccHouse("pv", BEFORE), {MODE: "pv"}, id="before-0.316"),
        pytest.param(lambda: EvccHouse("smart", SINCE, "off"), {MODE: "smart", ALWAYS: "off"}, id="since-0.316"),
        # Set by the user: with it the car would charge from the grid as well
        pytest.param(lambda: EvccHouse("smart", SINCE, "on"), {MODE: "smart", ALWAYS: "off"}, id="always-charge-was-on"),
        pytest.param(lambda: EvccHouse("smart", SINCE), {MODE: "smart"}, id="a-plug-has-no-second-selector"),
    ],
)
async def test_evcc_follows_the_sun(library: ProfileLibrary, tmp_path: Path, before: Any, house: Any, follows: dict[str, str]) -> None:
    """The plan gives the car what the sun leaves over: evcc is told to follow it."""
    evcc = house()
    controller = evcc.controller(library.profiles[EVCC], tmp_path)
    await controller.tick(garage(), before, after(0), evcc.snapshot(), after(0), None)

    for minute in range(60, 75):
        await controller.tick(garage(), SUN, after(minute), evcc.snapshot(), after(minute), None)

    assert {e: evcc.values[e] for e in follows} == follows
    assert controller.statuses["dev1"].error is None


@pytest.mark.parametrize(
    ("mode", "always", "offered", "afterwards"),
    [
        pytest.param("minpv", None, BEFORE, {MODE: "minpv"}, id="before-0.316"),
        pytest.param("smart", "on", SINCE, {MODE: "smart", ALWAYS: "on"}, id="always-charge"),
        pytest.param("smart", "off", SINCE, {MODE: "smart", ALWAYS: "off"}, id="only-with-the-sun"),
        pytest.param("now", None, SINCE, {MODE: "now"}, id="full-power"),
    ],
)
async def test_evcc_gets_its_mode_back(
    library: ProfileLibrary, tmp_path: Path, mode: str, always: str | None, offered: tuple[str, ...], afterwards: dict[str, str]
) -> None:
    """The App stops while the car follows the sun: the loadpoint charges as it did before Sunflow."""
    evcc = EvccHouse(mode, offered, always)
    controller = evcc.controller(library.profiles[EVCC], tmp_path)
    await controller.tick(garage(), SUN, after(0), evcc.snapshot(), after(0), None)

    await controller.release_all(garage())

    assert {e: evcc.values[e] for e in afterwards} == afterwards


@pytest.mark.parametrize(
    ("mode", "afterwards"),
    [pytest.param("pv", {MODE: "smart", ALWAYS: "off"}, id="pv"), pytest.param("minpv", {MODE: "smart", ALWAYS: "on"}, id="min-and-pv")],
)
async def test_evcc_gets_its_mode_back_after_its_update(
    library: ProfileLibrary, tmp_path: Path, mode: str, afterwards: dict[str, str]
) -> None:
    """Taken over with its old modes, then evcc was updated: the mode is given back by its new name instead of staying off."""
    evcc = EvccHouse(mode, BEFORE)
    controller = evcc.controller(library.profiles[EVCC], tmp_path)
    await controller.tick(garage(), plan_of({}), after(0), evcc.snapshot(), after(0), None)
    assert evcc.values[MODE] == "off"

    evcc.offered, evcc.values[ALWAYS] = SINCE, "off"
    await controller.release_all(garage())

    assert {e: evcc.values[e] for e in afterwards} == afterwards


async def test_topping_up_the_12v_battery_with_evcc(library: ProfileLibrary, tmp_path: Path) -> None:
    """At night: "smart" alone waits for the sun, so the second selector is on for these minutes only."""
    evcc = EvccHouse("smart", SINCE, "off")
    controller = evcc.controller(library.profiles[EVCC], tmp_path)
    config = garage(**watched_car())
    evcc.values[VOLTAGE] = "11.8"
    await controller.tick(config, plan_of({}), after(0), evcc.snapshot(), after(0), None)
    assert (evcc.values[MODE], evcc.values[ALWAYS]) == ("smart", "on")

    evcc.values[VOLTAGE] = "12.8"
    await controller.tick(config, SUN, after(6), evcc.snapshot(), after(6), None)
    assert (evcc.values[MODE], evcc.values[ALWAYS]) == ("smart", "off")


async def test_topping_up_is_not_possible_at_a_plug(library: ProfileLibrary, tmp_path: Path) -> None:
    """evcc offers no charging without sun there: that is said instead of shown as running."""
    evcc = EvccHouse("smart", SINCE)
    controller = evcc.controller(library.profiles[EVCC], tmp_path)
    evcc.values[VOLTAGE] = "11.8"
    await controller.tick(garage(**watched_car()), plan_of({}), after(0), evcc.snapshot(), after(0), None)
    assert "always_charge" in (controller.statuses["dev1"].error or "")


def battery_house(**evcc: str) -> House:
    """A Sofar with its battery in self-consumption; evcc: the state of evcc's entities."""
    return House(
        "solax_modbus",
        {
            "number.passive_mode_grid_power": "0", LOWEST: "0", "number.passive_mode_battery_power_max": "0",
            "button.passive_mode_battery_charge_discharge": "unknown", "select.charger_use_mode": "Self Use",
        }
        | {f"sensor.evcc_{key}": state for key, state in evcc.items()},
    )


@pytest.mark.parametrize(
    ("sensor", "state"),
    [
        pytest.param("battery_mode", "hold", id="locked"),
        pytest.param("battery_mode", "holddischarge", id="locked-since-0.320"),
        pytest.param("battery_mode", "discharge", id="feeding-into-the-grid"),
        # The sensor its integration enables by itself shows texts in the language of Home Assistant
        pytest.param("battery_mode_value", "entladen sperren", id="locked-in-german"),
        pytest.param("battery_mode_value", "lock discharge", id="locked-in-english"),
        pytest.param("battery_mode_value", "laden...", id="charging-in-german"),
        pytest.param("battery_mode_value", "charging...", id="charging-in-english"),
    ],
)
async def test_waits_while_evcc_has_the_battery(library: ProfileLibrary, tmp_path: Path, sensor: str, state: str) -> None:
    """A car charges fast and evcc locks the home battery: Sunflow must not open it again, not even when it stops."""
    house = battery_house(**{sensor: "normal"})
    controller = house.controller(library.profiles[SOFAR], tmp_path)
    config, auto = config_of(device_of(SOFAR, name="Sofar")), plan_of({"action": "auto"})
    await controller.tick(config, auto, after(0), house.snapshot(), after(0), None)
    assert float(house.values[LOWEST]) == -20000

    house.values |= {f"sensor.evcc_{sensor}": state, LOWEST: "0"}
    await controller.tick(config, auto, after(1), house.snapshot(), after(1), None)
    assert controller.statuses["dev1"].reason == "evcc steuert gerade den Hausspeicher – Sunflow wartet"
    await controller.release_all(config)
    assert float(house.values[LOWEST]) == 0
    assert controller.fallback == []


@pytest.mark.parametrize("state", ["normal", "unknown", "unavailable", "unbekannt", "not-known"])
async def test_controls_the_battery_while_evcc_leaves_it_alone(library: ProfileLibrary, tmp_path: Path, state: str) -> None:
    """Also when evcc is gone: its last word must not keep Sunflow waiting for good."""
    house = battery_house(battery_mode_value=state)
    controller = house.controller(library.profiles[SOFAR], tmp_path)
    await controller.tick(
        config_of(device_of(SOFAR, name="Sofar")), plan_of({"action": "force_charge", "action_power_w": 3000}), after(0), house.snapshot(),
        after(0), None,
    )
    assert float(house.values[LOWEST]) == 3000


async def test_the_battery_is_given_back_once_evcc_leaves_it(library: ProfileLibrary, tmp_path: Path) -> None:
    """Control was switched off while evcc had the battery."""
    house = battery_house(battery_mode="normal")
    controller = house.controller(library.profiles[SOFAR], tmp_path)
    config = config_of(device_of(SOFAR, name="Sofar"))
    off = config.model_copy(update={"control": config.control.model_copy(update={"enabled": False})})
    await controller.tick(config, plan_of({"action": "auto"}), after(0), house.snapshot(), after(0), None)

    house.values |= {"sensor.evcc_battery_mode": "hold", LOWEST: "0"}
    await controller.tick(off, None, None, house.snapshot(), after(1), None)
    assert (float(house.values[LOWEST]), house.values["select.charger_use_mode"]) == (0, "Passive Mode")

    house.values["sensor.evcc_battery_mode"] = "normal"
    await controller.tick(off, None, None, house.snapshot(), after(2), None)
    assert (float(house.values[LOWEST]), house.values["select.charger_use_mode"]) == (-20000, "Self Use")
