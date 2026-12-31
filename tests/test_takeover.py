"""Taking a device over and giving it back when something gets in between: an answer is lost, a car or a fault makes
entities disappear, or the device is removed, disabled or set up differently meanwhile."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from dummy_inverter import DummyInverter
import pytest
from sunflow.api import device_test as api
from sunflow.config.models import Connection, RoleOverride, SunflowConfig
from sunflow.control.controller import PlanController, TakeoverMarker, device_access
from sunflow.control.journal import ControlJournal
from sunflow.devices import executor
from sunflow.devices.device_test import DeviceTestState, Timings, run_device_test
from sunflow.devices.discovery import Snapshot
from sunflow.devices.executor import EepromGuard
from sunflow.devices.profiles import ProfileLibrary, battery_actions
from sunflow.direct.hub import DirectHub, direct_device_id
from sunflow.direct.transports import Unreachable
from sunflow.ha import HAError, HATimeout

from tests.house import House, after, config_of, device_of, plan_of
from tests.test_control import NOW
from tests.test_inverter_profiles import victron_registers

SOFAR, HOMEVOLT, WALLBOX, HUAWEI = "solax_modbus/sofar", "homevolt/homevolt", "wallbox/charger", "huawei_solar/sun2000_luna2000"
MODE, LOWEST = "select.charger_use_mode", "number.passive_mode_battery_power_min"
SELF_USE = {
    "number.passive_mode_grid_power": "0", LOWEST: "0", "number.passive_mode_battery_power_max": "0",
    "button.passive_mode_battery_charge_discharge": "unknown", MODE: "Self Use",
}
AUTO, CHARGE = plan_of({"action": "auto"}), plan_of({"action": "force_charge", "action_power_w": 5000})
LOCAL, BATTERY_MODE, SETPOINT = "switch.homevolt_local_mode", "select.homevolt_battery_mode", "number.homevolt_setpoint"
POWER = "sensor.homevolt_power"
SIGN = {"inverter_charge": -1, "inverter_discharge": 1}
PAUSE, CURRENT, STATUS = "switch.pulsar_pause_resume", "number.pulsar_maximum_charging_current", "sensor.pulsar_status_description"
PULSAR = {PAUSE: "paused-12345", CURRENT: "max_charging_current-12345", STATUS: "status_description-12345"}
CAR, NO_CAR = {PAUSE: "on", STATUS: "Charging"}, {PAUSE: "unavailable", STATUS: "Disconnected"}
DISCHARGE, LIMIT = "number.storage_maximum_discharging_power", "number.active_power_fixed_value_derating"


@pytest.fixture(autouse=True)
def _at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The houses here offer their entities without a delay."""
    monkeypatch.setattr(executor, "OFFERED_AFTER", 0)


def switched_off(config: SunflowConfig) -> SunflowConfig:
    """The main switch is turned off."""
    return config.model_copy(update={"control": config.control.model_copy(update={"enabled": False})})


@pytest.mark.parametrize(
    "error", [pytest.param(HATimeout("No answer within 60 s"), id="timeout"), pytest.param(HAError("Connection lost"), id="gone")]
)
async def test_the_mode_from_before_survives_a_lost_answer(library: ProfileLibrary, tmp_path: Path, error: Exception) -> None:
    """The inverter switched, only the answer got lost: the mode it had is still the one to give back."""
    house = House("solax_modbus", SELF_USE)
    controller = house.controller(library.profiles[SOFAR], tmp_path)
    config = config_of(device_of(SOFAR, name="Sofar"))
    call, answers = house.call_service, [error]

    async def lossy(domain: str, service: str, data: dict[str, Any], target: dict[str, str] | None = None) -> None:
        await call(domain, service, data, target)
        for lost in answers[:]:
            answers.clear()
            raise lost

    house.call_service = lossy  # type: ignore[method-assign]
    for minute in range(3):
        await controller.tick(config, AUTO, after(minute), house.snapshot(), after(minute), None)
    assert (house.values[MODE], controller.statuses["dev1"].error) == ("Passive Mode", None)

    await controller.tick(switched_off(config), None, None, house.snapshot(), after(3), None)
    assert house.values[MODE] == "Self Use"


async def test_taking_over_is_not_a_lost_mode(library: ProfileLibrary, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Switching the control on: the mode is changed once and nothing went wrong."""
    house = House("solax_modbus", SELF_USE)
    journal = ControlJournal(tmp_path)
    controller = house.controller(library.profiles[SOFAR], tmp_path, journal)

    await controller.tick(config_of(device_of(SOFAR, name="Sofar")), AUTO, after(0), house.snapshot(), after(0), None)

    noted = [e["reason"] for e in journal.entries(NOW - timedelta(days=1)) if e["action"] in ("mode", "take_over")]
    assert noted == ["Steuermodus eingeschaltet (vorher „Self Use“)"]
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []


@pytest.mark.parametrize("answers", [pytest.param(True, id="while-a-step-waits"), pytest.param(False, id="while-it-does-not-answer")])
async def test_a_removed_battery_does_not_go_on_charging_from_the_grid(library: ProfileLibrary, tmp_path: Path, answers: bool) -> None:
    """What the settings do on "remove": hand back, then take the device out of the configuration."""
    house = House("solax_modbus", SELF_USE)
    controller = house.controller(library.profiles[SOFAR], tmp_path)
    device = device_of(SOFAR, name="Sofar")
    config = config_of(device)
    call = house.call_service

    async def slow(domain: str, service: str, data: dict[str, Any], target: dict[str, str] | None = None) -> None:
        await asyncio.sleep(0.001)
        await call(domain, service, data, target)

    house.call_service = slow  # type: ignore[method-assign]
    await controller.tick(config, CHARGE, after(0), house.snapshot(), after(0), None)
    assert (house.values[MODE], float(house.values[LOWEST])) == ("Passive Mode", 5000)

    shown = dict(house.values)
    house.values |= {} if answers else dict.fromkeys(SELF_USE, "unavailable")
    # The step of the minute read the configuration a moment before
    error, _ = await asyncio.gather(
        controller.hand_back_device(device), controller.tick(config, CHARGE, after(1), house.snapshot(), after(1), None)
    )
    assert (error is None) == answers
    house.values |= {} if answers else shown
    for minute in range(2, 5):
        await controller.tick(config.model_copy(update={"devices": []}), CHARGE, after(minute), house.snapshot(), after(minute), None)

    assert (house.values[MODE], float(house.values[LOWEST])) == ("Self Use", -20000)


async def test_a_battery_connected_directly_is_given_back_after_it_was_disabled_while_silent(
    library: ProfileLibrary, tmp_path: Path
) -> None:
    """Victron, charging: its minimum state of charge would stay at 100 % in the flash until somebody notices."""
    minimum = 2901
    holding, inputs = victron_registers()
    async with DummyInverter(holding, inputs) as dummy:
        device = device_of(
            "modbus/victron_gx", "victron", "Victron", direct_device_id("victron"), connection=Connection(host="127.0.0.1", port=dummy.port)
        )
        config, hub = config_of(device), DirectHub()
        await hub.sync(config, library)
        await hub.poll()

        async def read() -> Snapshot:
            return hub.contribute(Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None))

        controller = PlanController(
            TakeoverMarker(tmp_path),
            lambda d: device_access(None, library.profiles[d.profile], d, EepromGuard(tmp_path, 30), hub, read),  # type: ignore[arg-type]
            lambda: library.profiles,
        )
        await controller.tick(config, CHARGE, after(0), await read(), after(0), None)
        assert dummy.holding[minimum] == 1000

        async def silent(spec: dict[str, Any], value: Any) -> None:
            raise Unreachable("no answer")

        # "active" is switched off in the settings; the GX restarts and answers again a minute later
        transport = hub.devices["victron"].transport
        write, transport.write = transport.write, silent  # type: ignore[method-assign]
        assert await controller.hand_back_device(device) is not None
        transport.write = write  # type: ignore[method-assign]
        disabled = config.model_copy(update={"devices": [], "disabled_devices": [device]})
        await hub.sync(disabled, library)
        for minute in range(1, 4):
            await controller.tick(disabled, CHARGE, after(minute), await read(), after(minute), None)
        assert dummy.holding[minimum] == 100

        # Given back, it is no longer read either
        await hub.sync(disabled, library)
        assert hub.devices == {}


@pytest.mark.parametrize(
    "gone", [pytest.param({}, id="old-one-still-there"), pytest.param({"switch.old": "unavailable"}, id="old-one-taken-out")]
)
async def test_an_own_load_given_another_switch(library: ProfileLibrary, tmp_path: Path, gone: dict[str, str]) -> None:
    """Its switch is corrected in the settings while it runs: the old one does not stay on, nor does it hold up the new one."""
    house = House("shelly", {"switch.old": "off", "switch.new": "off"})
    controller = house.controller(library.profiles["generic/switch"], tmp_path)
    heat = plan_of({"flex_w": {"Heizstab": 2000}, "import_w": 2000})

    def bound(entity: str) -> SunflowConfig:
        overrides = {"switch": RoleOverride(entity_id=entity)}
        return config_of(device_of("generic/switch", name="Heizstab", role_overrides=overrides, parameters={"max_power": 2000}))

    await controller.tick(bound("switch.old"), heat, after(0), house.snapshot(), after(0), None)
    assert house.values["switch.old"] == "on"

    house.values |= gone
    await controller.tick(bound("switch.new"), heat, after(1), house.snapshot(), after(1), None)
    assert house.values == {"switch.old": "off", "switch.new": "on"} | gone
    await controller.tick(bound("switch.new"), plan_of({}), after(40), house.snapshot(), after(40), None)
    assert house.values == {"switch.old": "off", "switch.new": "off"} | gone


class HomevoltHouse(House):
    """As its integration in Home Assistant: the mode is available in local mode only, the setpoint while (dis)charging only."""

    def __init__(self) -> None:
        """The battery follows its own schedule."""
        states = {LOCAL: "off", BATTERY_MODE: "unavailable", SETPOINT: "unavailable", POWER: "0"}
        super().__init__("homevolt", states, {POWER: "123_Power"})

    async def call_service(self, domain: str, service: str, data: dict[str, Any], target: dict[str, str] | None = None) -> None:
        """The device is read again after each command: what is available now shows at once."""
        await super().call_service(domain, service, data, target)
        local, mode, setpoint = (self.values[e] for e in (LOCAL, BATTERY_MODE, SETPOINT))
        # Its schedule and the power it runs with are unknown to the selector and the number at first
        mode = {"off": "unavailable"}.get(local, mode.replace("unavailable", "unknown"))
        setpoint = setpoint.replace("unavailable", "unknown") if mode in SIGN else "unavailable"
        power = SIGN.get(mode, 0) * float(setpoint.replace("unknown", "0").replace("unavailable", "0"))
        self.values |= {BATTERY_MODE: mode, SETPOINT: setpoint, POWER: str(power)}


async def test_the_device_test_of_a_homevolt_passes(library: ProfileLibrary, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a passed device test the control of the battery cannot be switched on."""
    house = HomevoltHouse()

    async def fetch(*_args: Any) -> Snapshot:
        return house.snapshot()

    monkeypatch.setattr(api, "fetch_snapshot", fetch)
    app = SimpleNamespace(ha=house, settings=SimpleNamespace(data_dir=tmp_path), direct=SimpleNamespace(by_ha_device=lambda _id: None))
    request: Any = SimpleNamespace(app=SimpleNamespace(state=app))
    profile, state = library.profiles[HOMEVOLT], DeviceTestState(device_id="dev1")
    read, apply_action, mode = api._device_control(request, device_of(HOMEVOLT, name="Homevolt"), profile, state.calls)

    quick = Timings(baseline=0, hold=0.03, settle=0.01, verify_restore=0, sample=0.005)
    await run_device_test(state, read, apply_action, quick, mode=mode, supported=battery_actions(profile))

    assert (state.phase, state.control_works, state.sign_correct, state.restored) == ("done", True, True, True)


async def test_steps_that_build_on_each_other(library: ProfileLibrary, tmp_path: Path) -> None:
    """The cheap hour begins: a Homevolt charges with the first step, and the card shows no error."""
    house = HomevoltHouse()
    controller = house.controller(library.profiles[HOMEVOLT], tmp_path)
    config = config_of(device_of(HOMEVOLT, name="Homevolt"))
    await controller.tick(config, AUTO, after(0), house.snapshot(), after(0), None)

    await controller.tick(config, CHARGE, after(1), house.snapshot(), after(1), None)

    assert [house.values[e] for e in (LOCAL, BATTERY_MODE, SETPOINT)] == ["on", "inverter_charge", "5000"]
    assert controller.statuses["dev1"].error is None


async def test_a_wallbox_without_a_car(library: ProfileLibrary, tmp_path: Path) -> None:
    """It offers its pause switch only with a car: no error, and the App can stop meanwhile without leaving the current of
    the last sun."""
    house = House("wallbox", CAR | {CURRENT: "16"}, PULSAR)
    controller = house.controller(library.profiles[WALLBOX], tmp_path)
    config = config_of(device_of(WALLBOX))
    await controller.tick(config, plan_of({"flex_w": {"Wallbox": 4140}, "pv_w": 5000}), after(0), house.snapshot(), after(0), None)
    assert float(house.values[CURRENT]) == 6

    house.values |= NO_CAR
    await controller.tick(config, plan_of({}), after(1), house.snapshot(), after(1), None)
    assert controller.statuses["dev1"].error is None
    await controller.release_all(config)
    assert float(house.values[CURRENT]) == 16


async def test_a_wallbox_that_is_away_is_an_error(library: ProfileLibrary, tmp_path: Path) -> None:
    """It does not tell whether a car is there: nothing about it is certain."""
    house = House("wallbox", {PAUSE: "unavailable", STATUS: "unavailable", CURRENT: "16"}, PULSAR)
    controller = house.controller(library.profiles[WALLBOX], tmp_path)
    await controller.tick(config_of(device_of(WALLBOX)), plan_of({}), after(0), house.snapshot(), after(0), None)
    assert controller.statuses["dev1"].error == "switch.pulsar_pause_resume ist in Home Assistant nicht verfügbar"


async def _switched_off(house: House, controller: PlanController, config: SunflowConfig) -> None:
    await controller.tick(switched_off(config), None, None, house.snapshot(), after(1), None)


async def _app_stopped(house: House, controller: PlanController, config: SunflowConfig) -> None:
    await controller.release_all(config)


@pytest.mark.parametrize("ending", [pytest.param(_switched_off, id="switched-off"), pytest.param(_app_stopped, id="app-stopped")])
async def test_a_battery_that_is_away_does_not_keep_the_pv_limited(
    library: ProfileLibrary, tmp_path: Path, ending: Callable[[House, PlanController, SunflowConfig], Awaitable[None]]
) -> None:
    """The battery has a fault, the inverter answers: what can be given back is given back."""
    house = House("huawei_solar", {DISCHARGE: "5000", LIMIT: "10000", "sensor.active_power": "8000"})
    controller = house.controller(library.profiles[HUAWEI], tmp_path)
    config = config_of(device_of(HUAWEI, name="SUN2000", parameters={"max_ac_power": 10000, "max_discharge": 5000}))
    live = SimpleNamespace(grid_w=-6000.0, pv_w=8000.0, battery_w=0.0, consumers={}, levels={}, soc_wh=None)
    await controller.tick(config, plan_of({"curtail_w": 6000, "pv_w": 8000}), after(0), house.snapshot(), after(0), live)
    assert float(house.values[LIMIT]) == 2000

    house.values[DISCHARGE] = "unavailable"
    await ending(house, controller, config)

    assert float(house.values[LIMIT]) == 10000
    assert controller.statuses["dev1"].error == f"{DISCHARGE} ist in Home Assistant nicht verfügbar"
