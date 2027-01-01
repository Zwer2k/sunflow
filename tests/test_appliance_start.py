"""Starting a measured consumer on request, and what a running one still takes."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException
import pytest
from sunflow.api.devices import StartEntity, set_start_entity
from sunflow.api.integration import StartRequest, integration_state, plan_appliance_start
from sunflow.config.models import ControlSettings, DeviceConfig, RoleOverride, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.control.appliance_start import ApplianceStarter
from sunflow.ha import HAError
from sunflow.planning.appliances import Appliances, ApplianceRun, run_from, running_for
from sunflow.planning.one_time import OneTimeLoad, OneTimeLoads
from sunflow.planning.optimizer import SlotInput
from sunflow.planning.plan import with_running

NOW = datetime(2026, 11, 12, 10, tzinfo=UTC)
POWER = "sensor.washer_power"
BUTTON = "button.washer_start"
RUN = ApplianceRun(runs=3, energy_wh=1000, duration=timedelta(hours=1))


class Ha:
    """Home Assistant noting the actions, failing those told to."""

    def __init__(self, fails: int = 0) -> None:
        """Fail the first actions."""
        self.calls: list[tuple[str, str, str]] = []
        self._fails = fails

    async def call_service(self, domain: str, service: str, data: Any, target: dict[str, str]) -> None:
        """Note the action."""
        self._fails -= 1
        if self._fails >= 0:
            raise HAError("no answer")
        self.calls.append((domain, service, target["entity_id"]))


def _config(enabled: bool = True, start_entity: str | None = BUTTON) -> SunflowConfig:
    return SunflowConfig(
        control=ControlSettings(enabled=enabled),
        devices=[
            DeviceConfig(
                id="washer", ha_device_id="manual:1", profile="generic/meter", profile_version=1, name="Washer",
                role_overrides={"power": RoleOverride(entity_id=POWER)}, start_entity=start_entity,
            )
        ],
    )  # fmt: skip


def _slots(now: datetime, cheap_from: int) -> list[SimpleNamespace]:
    return [
        SimpleNamespace(
            start=now + timedelta(minutes=15 * i), end=now + timedelta(minutes=15 * (i + 1)),
            price=0.1 if i >= cheap_from else 0.4, feed_in=0.08, export_w=0.0, import_w=0.0, action="auto", action_power_w=None, soc_wh=0.0, flex_w={},
        )
        for i in range(48)
    ]  # fmt: skip


class House:
    """A washing machine with a run asked for, cheapest in two hours."""

    def __init__(self, path: Path, ha: Ha, halted: str | None = None) -> None:
        """Set up the starter."""
        self.loads = OneTimeLoads(path)
        self.appliances = Appliances(ha, lambda: {"washer": POWER})  # type: ignore[arg-type]
        self.starter = ApplianceStarter(ha, self.loads, self.appliances)
        self.starter.halt = lambda: halted
        self.slots = _slots(NOW, 8)
        self.loads.loads.append(
            OneTimeLoad(name="Washer", energy_wh=1000, power_w=1000, device_id="washer", finish_by=NOW + timedelta(hours=10))
        )

    def minutes(self, first: int, last: int, config: SunflowConfig, watts: float = 1.0) -> None:
        """Every minute of a stretch after now."""
        for minute in range(first, last):
            self.appliances.observe({POWER: {"state": str(watts), "attributes": {"unit_of_measurement": "W"}}})
            asyncio.run(self.starter.tick(config, self.slots, NOW + timedelta(minutes=minute)))


def test_starts_once_at_the_cheapest_time(tmp_path: Path) -> None:
    """Not before it, and only one press although the time has passed on later ticks."""
    ha = Ha()
    house = House(tmp_path, ha)

    house.minutes(0, 119, _config())
    assert ha.calls == []
    house.minutes(119, 125, _config())
    house.minutes(125, 150, _config(), watts=2000.0)

    assert ha.calls == [("button", "press", BUTTON)]
    assert house.starter.planned("washer").problem is None  # type: ignore[union-attr]


def test_no_second_start_after_a_restart(tmp_path: Path) -> None:
    """What was pressed is kept in the data directory."""
    ha = Ha()
    House(tmp_path, ha).minutes(0, 122, _config())

    again = OneTimeLoads(tmp_path)
    starter = ApplianceStarter(ha, again, Appliances(ha, lambda: {"washer": POWER}))  # type: ignore[arg-type]
    asyncio.run(starter.tick(_config(), _slots(NOW, 8), NOW + timedelta(minutes=123)))

    assert len(ha.calls) == 1


def test_a_failed_start_is_tried_again(tmp_path: Path) -> None:
    """Home Assistant did not answer once: the next minute works, and the problem is gone."""
    ha = Ha(fails=1)
    house = House(tmp_path, ha)
    house.minutes(0, 121, _config())
    assert "no answer" in (house.starter.planned("washer").problem or "")  # type: ignore[union-attr]

    house.minutes(121, 123, _config())

    assert len(ha.calls) == 1
    assert house.starter.planned("washer").problem is None  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("enabled", "halted"),
    [
        pytest.param(False, None, id="main-switch-off"),
        pytest.param(True, "other app", id="another-app-runs"),
    ],
)
def test_nothing_starts_without_control(tmp_path: Path, enabled: bool, halted: str | None) -> None:
    """The run stays visible with the reason; switched on too late, it does not surprise anybody."""
    ha = Ha()
    house = House(tmp_path, ha, halted)
    house.minutes(0, 155, _config(enabled))
    assert house.starter.planned("washer").problem  # type: ignore[union-attr]

    house.starter.halt = lambda: None
    house.minutes(155, 185, _config())

    assert ha.calls == []


def test_says_when_the_machine_does_not_run(tmp_path: Path) -> None:
    """The remote start was not allowed on the machine: pressed, but no power."""
    house = House(tmp_path, Ha())

    house.minutes(0, 132, _config())

    assert house.starter.planned("washer").problem  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("config", "watts"),
    [
        pytest.param(_config(), 500.0, id="started-by-hand"),
        pytest.param(_config(start_entity=None), 1.0, id="start-entity-removed"),
    ],
)
def test_the_run_is_dropped(tmp_path: Path, config: SunflowConfig, watts: float) -> None:
    """Nobody waits for it any more."""
    ha = Ha()
    house = House(tmp_path, ha)

    house.minutes(0, 130, config, watts)

    assert (ha.calls, house.loads.loads) == ([], [])


def _request(path: Path, config: SunflowConfig, watts: float = 1.0) -> SimpleNamespace:
    store = ConfigStore(path)
    store.save(config)
    appliances = Appliances(Ha(), lambda: {"washer": POWER})  # type: ignore[arg-type]
    appliances._learned = {"washer": (None, RUN)}
    appliances.observe({POWER: {"state": str(watts), "attributes": {"unit_of_measurement": "W"}}})
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    runner = SimpleNamespace(appliances=appliances, latest=SimpleNamespace(plan=SimpleNamespace(slots=_slots(now, 12), savings=0.0)))
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(store=store, runner=runner, loads=OneTimeLoads(path))))


def test_asking_for_a_run(tmp_path: Path) -> None:
    """It gets its start at once, asking again replaces it, and the integration shows it."""
    request = _request(tmp_path, _config())

    asyncio.run(plan_appliance_start(request, "washer", StartRequest()))  # type: ignore[arg-type]
    load = asyncio.run(plan_appliance_start(request, "washer", StartRequest()))  # type: ignore[arg-type]

    state = request.app.state
    shown = integration_state(
        _config(), state.runner.latest, None, None, None, datetime.now(UTC), loads=state.loads, appliances=state.runner.appliances
    )["appliances"]
    assert len(state.loads.loads) == 1
    assert [(a["id"], a["startable"], a["planned"]["id"], a["start"]["state"]) for a in shown] == [("washer", True, load["id"], "later")]


@pytest.mark.parametrize(
    ("config", "watts", "body", "status"),
    [
        pytest.param(_config(start_entity=None), 1.0, StartRequest(), 404, id="no-start-entity"),
        pytest.param(_config(enabled=False), 1.0, StartRequest(), 422, id="not-controlling"),
        pytest.param(_config(), 800.0, StartRequest(), 422, id="running"),
        pytest.param(_config(), 1.0, StartRequest(finish_by=NOW), 422, id="does-not-fit"),
    ],
)
def test_run_that_cannot_be_asked_for(tmp_path: Path, config: SunflowConfig, watts: float, body: StartRequest, status: int) -> None:
    """Said at once, and nothing is kept."""
    request = _request(tmp_path, config, watts)

    with pytest.raises(HTTPException) as err:
        asyncio.run(plan_appliance_start(request, "washer", body))  # type: ignore[arg-type]

    assert err.value.status_code == status
    assert request.app.state.loads.loads == []


def test_only_what_can_start_something(tmp_path: Path) -> None:
    """A sensor is refused, a button kept."""
    request = _request(tmp_path, _config(start_entity=None))

    with pytest.raises(HTTPException):
        asyncio.run(set_start_entity(request, "washer", StartEntity(entity_id=POWER)))  # type: ignore[arg-type]
    asyncio.run(set_start_entity(request, "washer", StartEntity(entity_id=BUTTON)))  # type: ignore[arg-type]

    assert request.app.state.store.load().device("washer").start_entity == BUTTON


# A washing cycle in 5 minute steps: heating, then little, then spinning
CYCLE = [2000.0] * 3 + [100.0] * 15 + [500.0] * 2


def _points(runs: list[list[float]], tail: int = 12) -> list[tuple[datetime, float]]:
    watts = [1.0] * 12
    for run in runs:
        watts += run + [1.0] * tail
    return [(NOW + timedelta(minutes=5 * i), w) for i, w in enumerate(watts)]


@pytest.mark.parametrize(
    ("runs", "followed"),
    [
        pytest.param([CYCLE] * 3, True, id="same-programme"),
        pytest.param([CYCLE] * 2, False, id="too-few"),
        pytest.param([[60.0] * 12, [2000.0] * 12, [100.0] * 12, [3000.0] * 12], False, id="any-power"),
    ],
)
def test_follows_only_runs_that_resemble_each_other(runs: list[list[float]], followed: bool) -> None:
    """Where a run tells nothing about the next one, what it takes now says more."""
    run = run_from(_points(runs))

    assert run is not None and run.followed is followed


def test_rest_of_a_running_cycle() -> None:
    """After the heating the plan expects little and the spinning, not the heating fading away."""
    points = _points([*[CYCLE] * 3, CYCLE[:3]], tail=12)[: 12 + 3 * 32 + 3]
    now = points[-1][0] + timedelta(minutes=5)

    class Statistics:
        async def command(self, kind: str, **params: Any) -> dict[str, Any]:
            return {POWER: [{"start": t.timestamp() * 1000, "mean": w} for t, w in points]}

    appliances = Appliances(Statistics(), lambda: {"washer": POWER})  # type: ignore[arg-type]
    appliances._learned = {"washer": (None, run_from(points))}
    appliances.observe({POWER: {"state": "0.1", "attributes": {"unit_of_measurement": "kW"}}})

    running = asyncio.run(appliances.running(now))

    assert running is not None
    assert running.now_w == pytest.approx(100)
    assert running.ahead_w[:7] == pytest.approx([100, 100, 100, 100, 100, 1000 / 3, 0])


def test_running_for_bridges_pauses() -> None:
    """Soaking belongs to the run; a run that ended a while ago is none."""
    points = [(NOW + timedelta(minutes=5 * i), w) for i, w in enumerate([1.0, 500.0, 1.0, 1.0, 500.0])]

    assert running_for(points, NOW + timedelta(minutes=25)) == timedelta(minutes=20)
    assert running_for(points, NOW + timedelta(minutes=60)) == timedelta(0)


def test_running_appliance_in_the_forecast() -> None:
    """The running slot holds what it takes now, later ones what it still takes, and nothing beyond."""
    inputs = [SlotInput(start=NOW + timedelta(minutes=15 * i), pv_w=0, load_w=300, price=0.3, feed_in=0.08) for i in range(4)]

    assert [s.load_w for s in with_running(inputs, 2000, [1500, 100, 500])] == [2300, 400, 800, 300]
