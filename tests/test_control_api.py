"""What the interface is told about the control: what each device is set to, and when a change is through."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sunflow.api.app import create_app
from sunflow.config.models import RoleOverride
from sunflow.config.store import ConfigStore
from sunflow.devices.profiles import ProfileLibrary, charges_by_current
from sunflow.shadow import runner as runner_module
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import ShadowStore

from tests.house import House, config_of, device_of, plan_of
from tests.test_control import NOW

SWITCH = {"switch": RoleOverride(entity_id="switch.rod")}
LEVEL = {"level": RoleOverride(entity_id="select.rod")}
STEPS = {"off": 0.0, "1 kW": 1000.0, "2 kW": 2000.0}


@pytest.mark.parametrize(
    ("platform", "profile", "states", "device", "planned", "power"),
    [
        pytest.param("x", "generic/switch", {"switch.rod": "off"}, {"role_overrides": SWITCH}, 1600, 2400, id="on-is-full-power"),
        pytest.param("x", "generic/stepped", {"select.rod": "off"}, {"role_overrides": LEVEL, "power_steps": STEPS}, 1800, 1000, id="its-step"),
        pytest.param("evcc_intg", "evcc_intg/loadpoint", {"select.mode": "off", "sensor.charge_power": "0"}, {}, 1800, 2400, id="evcc-at-full-power"),
    ],
)
async def test_the_power_shown_is_what_the_device_is_set_to(
    library: ProfileLibrary, tmp_path: Path, platform: str, profile: str, states: dict[str, str], device: dict[str, Any],
    planned: float, power: float,
) -> None:
    """Not what the plan gives it on average over the quarter hour."""
    house = House(platform, states)
    controller = house.controller(library.profiles[profile], tmp_path)
    config = config_of(device_of(profile, name="Heizstab", parameters={"max_power": 2400}, **device))

    # Bought, so nothing follows the sun
    await controller.tick(config, plan_of({"flex_w": {"Heizstab": planned}, "import_w": planned}), NOW, house.snapshot(), NOW, None)

    assert (controller.statuses["dev1"].action, controller.statuses["dev1"].power_w) == ("charge", power)


@pytest.mark.parametrize(
    ("profile", "told"),
    [
        pytest.param("goecharger/charger", True, id="current"),
        pytest.param("modbus/compleo_ebox", True, id="power"),
        pytest.param("evcc_intg/loadpoint", False, id="regulates-itself"),
        pytest.param("generic/stepped", False, id="steps"),
        pytest.param("huawei_solar/pv_only", False, id="no-consumer"),
    ],
)
def test_which_devices_have_a_current_to_show(library: ProfileLibrary, profile: str, told: bool) -> None:
    """Others would show amperes nobody set."""
    assert charges_by_current(library.profiles[profile]) is told


def _app(library: ProfileLibrary, tmp_path: Path, runner: Any, *profiles: str) -> TestClient:
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.store.save(config_of(*(device_of(p, device_id=p, name=p) for p in profiles)))
    app.state.profiles = library
    house = House("x", {})
    app.state.controller = house.controller(library.profiles[profiles[0]], tmp_path)
    app.state.controller._profiles = lambda: library.profiles
    app.state.runner = runner

    async def snapshot(fresh: bool = False) -> Any:
        return house.snapshot()

    app.state.snapshots = SimpleNamespace(get=snapshot)
    return TestClient(app)


def test_what_is_controlled_on_each_device(library: ProfileLibrary, tmp_path: Path) -> None:
    """An inverter without battery is no battery: only its PV is limited."""
    client = _app(library, tmp_path, None, "solax_modbus/sofar", "huawei_solar/pv_only", "generic/switch")

    devices = client.get("/api/v1/control/takeover").json()["devices"]

    assert [(d["kind"], d["category"]) for d in devices] == [("battery", "inverter"), ("pv", "inverter"), ("loadpoint", "load")]


def test_switching_the_control_takes_effect_at_once(library: ProfileLibrary, tmp_path: Path) -> None:
    """Not up to a minute later."""
    steps: list[bool] = []
    client = _app(library, tmp_path, SimpleNamespace(request_control=lambda: steps.append(True)), "generic/switch")

    assert client.put("/api/v1/control/takeover", json={"enabled": False}).status_code == 200
    assert client.put("/api/v1/control/takeover?confirm=true", json={"enabled": True}).status_code == 200

    assert steps == [True, True]


@pytest.mark.parametrize("pending", [True, False])
def test_the_control_page_knows_when_a_change_is_through(library: ProfileLibrary, tmp_path: Path, pending: bool) -> None:
    """Until then it loads again soon."""
    runner = SimpleNamespace(latest=None, status=SimpleNamespace(last_plan=None), pending=pending)

    assert _app(library, tmp_path, runner, "generic/switch").get("/api/v1/control").json()["pending"] is pending


async def test_a_switch_during_a_control_step_is_carried_out_as_well(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The running step has read the settings before."""
    settings, seen, go_on = ["on"], [], asyncio.Event()

    async def tick(config: str, *args: Any) -> None:
        seen.append(config)
        await go_on.wait()

    async def answer(*args: Any) -> str:
        return "now"

    monkeypatch.setattr(runner_module, "take_sample", answer)
    runner = ShadowRunner(
        SimpleNamespace(connected=True), SimpleNamespace(load=lambda: settings[-1]), None, ShadowStore(tmp_path), SimpleNamespace(get=answer)
    )
    runner.controller = SimpleNamespace(tick=tick, chargers=SimpleNamespace(changed=False))
    runner.status.running = True

    runner.request_control()
    while not seen:
        await asyncio.sleep(0)
    settings.append("off")
    runner.request_control()
    during = runner.pending
    go_on.set()
    await runner._control_task

    assert (during, seen, runner.pending) == (True, ["on", "off"], False)


async def test_a_control_step_under_way_does_not_hold_up_the_shutdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Giving the devices back waits for the running step, e.g. one for a device that does not answer."""
    started = asyncio.Event()

    async def tick(*args: Any) -> None:
        started.set()
        await asyncio.Event().wait()

    async def answer(*args: Any) -> str:
        return "now"

    monkeypatch.setattr(runner_module, "take_sample", answer)
    runner = ShadowRunner(
        SimpleNamespace(connected=True), SimpleNamespace(load=lambda: "on"), None, ShadowStore(tmp_path), SimpleNamespace(get=answer)
    )
    monkeypatch.setattr(runner, "_tick", answer)
    runner.controller = SimpleNamespace(tick=tick, chargers=SimpleNamespace(changed=False))
    app = asyncio.create_task(runner.run())
    await asyncio.sleep(0)
    runner.request_control()
    await started.wait()

    app.cancel()
    ended = await asyncio.gather(app, runner._control_task, return_exceptions=True)

    assert [type(e) for e in ended] == [asyncio.CancelledError, asyncio.CancelledError]
