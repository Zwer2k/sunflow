"""What the interface is told about the control: what each device is set to, and when a change is through."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sunflow.api import plan as plan_api
from sunflow.api.app import create_app
from sunflow.config.models import RoleOverride
from sunflow.config.store import ConfigStore
from sunflow.devices.profiles import ProfileLibrary, charges_by_current
from sunflow.ha import HAError
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore
from sunflow.shadow import runner as runner_module
from sunflow.shadow.runner import ShadowRunner
from sunflow.shadow.store import ShadowStore

from tests.house import House, after, config_of, device_of, plan_of
from tests.test_control import NOW
from tests.test_heat_pump_samples import PROFILE as HEAT_PUMP

SWITCH = {"switch": RoleOverride(entity_id="switch.rod")}
LEVEL = {"level": RoleOverride(entity_id="select.rod")}
STEPS = {"off": 0.0, "1 kW": 1000.0, "2 kW": 2000.0}
OTHER_APP = "Die App „Sunflow“ läuft ebenfalls – diese steuert nichts."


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


@pytest.mark.parametrize("on", [True, False])
def test_a_switch_is_answered_as_it_was_saved(library: ProfileLibrary, tmp_path: Path, on: bool) -> None:
    """Also while Home Assistant is away: the change counts, so the page must not say that it failed."""
    client = _app(library, tmp_path, None, "generic/switch")
    store: ConfigStore = client.app.state.store  # type: ignore[attr-defined]
    config = store.load()
    config.control.enabled = not on
    store.save(config)

    async def away(fresh: bool = False) -> Any:
        raise HAError("Not connected to Home Assistant")

    client.app.state.snapshots = SimpleNamespace(get=away)  # type: ignore[attr-defined]

    answer = client.put("/api/v1/control/takeover?confirm=true", json={"enabled": on})

    assert (answer.status_code, answer.json()["enabled"], store.load().control.enabled) == (200, on, on)


@pytest.mark.parametrize("taken_before", [pytest.param(0, id="never-controlled"), pytest.param(1, id="controlled-before")])
async def test_each_device_says_that_another_app_controls(library: ProfileLibrary, tmp_path: Path, taken_before: int) -> None:
    """Nothing "begins shortly" while it runs."""
    house = House("x", {"switch.rod": "off", "switch.idle": "off"})
    controller = house.controller(library.profiles["generic/switch"], tmp_path)
    config = config_of(
        device_of("generic/switch", role_overrides=SWITCH),
        device_of("generic/switch", device_id="off", name="Aus", role_overrides={"switch": RoleOverride(entity_id="switch.idle")}),
    )
    config.control.devices["off"] = False
    for minute in range(taken_before):
        await controller.tick(config, plan_of({}), after(minute), house.snapshot(), after(minute), None)

    controller.blocked = OTHER_APP
    await controller.tick(config, plan_of({}), after(5), house.snapshot(), after(5), None)

    # One switched off has nothing to say
    assert {k: (s.active, s.reason) for k, s in controller.statuses.items()} == {"dev1": (False, OTHER_APP)}


def _heat_pump_app(library: ProfileLibrary, tmp_path: Path, active: bool, mode: str, main: bool, halted: str | None = None) -> TestClient:
    flow = FlowShadow(HeatPumpStateStore(tmp_path))
    flow.halt = lambda: halted
    runner = SimpleNamespace(heat_pump=SimpleNamespace(flow=flow), request_control=lambda: None)
    client = _app(library, tmp_path, runner, HEAT_PUMP)
    store: ConfigStore = client.app.state.store  # type: ignore[attr-defined]
    config = store.load()
    config.control.enabled, config.control.devices = main, {}
    config.devices[0].flow_active, config.house.climate.mode = active, mode
    store.save(config)
    return client


@pytest.mark.parametrize(
    ("active", "mode", "main", "halted", "enabled", "writing", "reason"),
    [
        pytest.param(True, "heat", True, None, True, True, "„Lernen + Regeln“: Sunflow stellt den Vorlauf", id="controls"),
        pytest.param(True, "heat", False, None, True, False, "„Sunflow steuert“ ist aus.", id="main-switch-off"),
        pytest.param(True, "heat", True, OTHER_APP, True, False, OTHER_APP, id="other-app"),
        pytest.param(True, "off", True, None, False, False, "Modus „Aus“: Sunflow regelt nicht", id="off"),
        pytest.param(False, "heat", True, None, False, False, "„Nur Lernen“: Sunflow schreibt nichts", id="learns"),
    ],
)
def test_a_heat_pump_is_among_the_controlled_devices(
    library: ProfileLibrary, tmp_path: Path, active: bool, mode: str, main: bool, halted: str | None, enabled: bool, writing: bool, reason: str
) -> None:
    """It follows the main switch, which a home with nothing else to control needs as well."""
    [device] = _heat_pump_app(library, tmp_path, active, mode, main, halted).get("/api/v1/control/takeover").json()["devices"]

    assert (device["kind"], device["enabled"], device["status"]["active"], device["status"]["reason"]) == ("heat_pump", enabled, writing, reason)


@pytest.mark.parametrize(
    ("active", "status"), [pytest.param(True, 400, id="writes-at-once"), pytest.param(False, 200, id="only-learns")]
)
def test_the_main_switch_asks_when_a_heat_pump_is_written_to(library: ProfileLibrary, tmp_path: Path, active: bool, status: int) -> None:
    """Without the confirmation real writes would begin unasked."""
    client = _heat_pump_app(library, tmp_path, active, "heat", False)

    assert client.put("/api/v1/control/takeover", json={"enabled": True}).status_code == status


async def test_the_plan_page_knows_what_is_controlled(library: ProfileLibrary, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the consumer is: a battery off the plan then regulates itself."""
    client = _app(library, tmp_path, None, "generic/switch", "solax_modbus/sofar")
    state = client.app.state  # type: ignore[attr-defined]
    monkeypatch.setattr(plan_api, "plan_response", lambda *_: {"warnings": []})
    state.controller._status(state.store.load().device("generic/switch")).doing("charge", 2000.0, "nach Plan", NOW)

    async def ensure_plan() -> SimpleNamespace:
        return SimpleNamespace(plan=SimpleNamespace(slots=[]))

    state.runner = SimpleNamespace(
        ensure_plan=ensure_plan, last_sample=None, last_sample_at=None, recent_means=lambda: None, recent_action=lambda: "auto",
        status=SimpleNamespace(last_error=None, last_plan=None), replanning=False,
    )

    answer = client.get("/api/v1/plan/latest").json()

    assert (answer["battery_device"], answer["controlled"]) == ("solax_modbus/sofar", ["generic/switch"])


@pytest.mark.parametrize(("place", "nights"), [
    # Spring near Munich, to the ten minutes the calculation steps by
    pytest.param({"latitude": 48.1, "longitude": 11.6}, [("00:00", "04:40"), ("18:00", "00:00")], id="home"),
    pytest.param({"latitude": None, "longitude": None}, None, id="without-a-place"),
    pytest.param({}, None, id="not-told"),
])
async def test_the_plan_tells_when_the_sun_is_down(place: dict[str, float | None], nights: list[tuple[str, str]] | None) -> None:
    async def command(_: str) -> dict[str, float | None]:
        return place

    start = datetime(2027, 4, 14, tzinfo=UTC)
    slots = [SimpleNamespace(start=start + timedelta(hours=h), end=start + timedelta(hours=h + 1)) for h in range(24)]
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(ha=SimpleNamespace(command=command))))

    told = await plan_api._nights(request, SimpleNamespace(plan=SimpleNamespace(slots=slots)))  # type: ignore[arg-type]

    assert (told and [(begin[11:16], end[11:16]) for begin, end in told]) == nights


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
    runner.controller = SimpleNamespace(tick=tick, chargers=SimpleNamespace(changed=False), commanded=dict)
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
    runner.controller = SimpleNamespace(tick=tick, chargers=SimpleNamespace(changed=False), commanded=dict)
    app = asyncio.create_task(runner.run())
    await asyncio.sleep(0)
    runner.request_control()
    await started.wait()

    app.cancel()
    ended = await asyncio.gather(app, runner._control_task, return_exceptions=True)

    assert [type(e) for e in ended] == [asyncio.CancelledError, asyncio.CancelledError]
