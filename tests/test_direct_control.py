"""Directly connected devices under control: nothing can be read back, and they may restart or fall silent."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from dummy_inverter import DummyInverter
from sunflow.config.models import Connection, ControlSettings, DeviceConfig, SunflowConfig
from sunflow.control.controller import MAX_PLAN_AGE, PlanController, TakeoverMarker, device_access
from sunflow.devices.discovery import Snapshot, SnapshotCache
from sunflow.devices.executor import EepromGuard
from sunflow.devices.profiles import ProfileLibrary
from sunflow.direct.hub import GIVE_UP_AFTER, DirectDevice, DirectHub, direct_device_id
from sunflow.direct.transports import TransportError, Unreachable
from sunflow.ha import HAError
from sunflow.shadow.runner import ShadowRunner

from tests.house import after, plan_of
from tests.test_control import NOW

EMPTY = Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None)

BOX: dict[str, Any] = {
    "profile": "modbus/box",
    "version": 1,
    "connection": {
        "type": "modbus_tcp",
        "points": {
            "power": {"address": 100, "encoding": "uint16", "unit": "W", "device_class": "power"},
            "state": {"address": 101, "encoding": "uint16"},
        },
    },
    "capabilities": ["loadpoint"],
    "roles": {"charge_power": {"key": "power", "unit": "W"}},
    "charge_control": {
        "charge": [{"modbus": {"address": 1000, "value": "{{ current_a }}", "write": "if_differs"}}],
        "stop": [{"modbus": {"address": 1000, "value": 0, "write": "if_differs"}}],
        "release": [{"modbus": {"address": 1000, "value": "{{ max_current_a }}", "write": "if_differs"}}],
    },
    "parameters": {
        "phases": {"default": 3, "unit": ""}, "max_power": {"default": 11000, "unit": "W"},
        "min_current_a": {"default": 6, "unit": "A"}, "max_current_a": {"default": 16, "unit": "A"},
    },
}


class Site:
    """One directly connected wallbox with the real controller."""

    def __init__(self, dummy: DummyInverter, hub: DirectHub, config: SunflowConfig, controller: PlanController) -> None:
        """Keep the parts together."""
        self.dummy, self.hub, self.config, self.controller = dummy, hub, config, controller

    async def tick(self, minute: float, planned: float, plan_minute: float | None = None) -> None:
        """A poll and a control step; plan_minute: when the plan was made (default: now)."""
        await self.hub.poll()
        made = after(minute if plan_minute is None else plan_minute)
        await self.controller.tick(
            self.config, plan_of({"flex_w": {"Box": planned}}), made, self.hub.contribute(EMPTY), after(minute), None
        )


@asynccontextmanager
async def _site(tmp_path: Path) -> AsyncIterator[Site]:
    async with DummyInverter({100: 0, 101: 1, 1000: 10}) as dummy:
        device = DeviceConfig(
            id="box", ha_device_id=direct_device_id("box"), profile=BOX["profile"], profile_version=1, name="Box",
            connection=Connection(host="127.0.0.1", port=dummy.port),
        )
        config = SunflowConfig(devices=[device], control=ControlSettings(enabled=True, devices={"box": True}))
        hub = DirectHub()
        await hub.sync(config, ProfileLibrary(profiles={BOX["profile"]: BOX}))

        async def read() -> Snapshot:
            return hub.contribute(EMPTY)

        controller = PlanController(
            TakeoverMarker(tmp_path),
            lambda d: device_access(None, BOX, d, EepromGuard(tmp_path, 10), hub, read),  # type: ignore[arg-type]
            lambda: {BOX["profile"]: BOX},
        )
        yield Site(dummy, hub, config, controller)
        await hub.stop()


async def test_values_are_written_anew_when_the_control_begins_again(tmp_path: Path) -> None:
    """Given back, the wallbox belongs to its own app; what Sunflow wrote before says nothing about it any more."""
    async with _site(tmp_path) as site:
        await site.tick(0, 11000)
        # Without a current plan the wallbox regulates itself; somebody sets 6 A in its app
        await site.tick(1, 11000, plan_minute=-60)
        site.dummy.holding[1000] = 6

        await site.tick(2, 11000)

        assert site.dummy.holding[1000] == 16


async def test_the_heartbeat_ends_although_the_release_changes_nothing(tmp_path: Path) -> None:
    """Charging with the full current, then given back: the same value, but no longer Sunflow's wallbox."""
    async with _site(tmp_path) as site:
        await site.tick(0, 11000)
        assert site.hub.devices["box"].held

        await site.tick(1, 11000, plan_minute=-60)

        assert not site.hub.devices["box"].held
        assert site.dummy.writes == [(1000, [16]), (1000, [16])]
        # Given back once, not every minute
        await site.tick(2, 11000, plan_minute=-60)
        assert len(site.dummy.writes) == 2


async def test_values_are_written_again_after_a_restart(tmp_path: Path) -> None:
    """The wallbox was without power: silent for a while, then back with its own default."""
    async with _site(tmp_path) as site:
        await site.tick(0, 5000)
        assert site.dummy.holding[1000] == 8
        box = site.hub.devices["box"]
        read, box.transport.read = box.transport.read, _no_answer  # type: ignore[method-assign]
        await site.hub.poll()
        assert box.silent
        box.transport.read = read  # type: ignore[method-assign]
        site.dummy.holding[1000] = 32

        await site.tick(1, 5000)

        assert site.dummy.holding[1000] == 8


async def test_a_stop_that_got_lost_is_written_again(tmp_path: Path) -> None:
    """The wallbox goes on charging: the last value written does not count as arrived."""
    async with _site(tmp_path) as site:
        await site.tick(0, 0)
        assert site.dummy.writes == [(1000, [0])]
        site.dummy.holding[100] = 7000

        await site.tick(1, 0)
        site.dummy.holding[100] = 0
        await site.tick(2, 0)

        assert site.dummy.writes == [(1000, [0]), (1000, [0])]


async def test_direct_devices_are_given_back_while_home_assistant_is_away(tmp_path: Path) -> None:
    """The wallbox gets its own current; taken over again it is written anew."""
    async with _site(tmp_path) as site:
        await site.tick(0, 5000)

        assert await site.controller.release_direct(site.config)
        assert site.dummy.holding[1000] == 16
        # Nothing is left to give back
        assert not await site.controller.release_direct(site.config)

        await site.tick(1, 5000)
        assert site.dummy.holding[1000] == 8


async def _no_answer(point: dict[str, Any]) -> float:
    raise Unreachable("no answer")


class FakeTransport:
    """Answers per point; counts the reads."""

    def __init__(self, answers: dict[str, Any]) -> None:
        """answers: value or exception by the point's address."""
        self.answers = answers
        self.reads: list[str] = []
        self.written: list[Any] = []

    async def read(self, point: dict[str, Any]) -> float:
        """A value, or the exception given for the point."""
        self.reads.append(point["address"])
        answer = self.answers[point["address"]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def write(self, spec: dict[str, Any], value: Any) -> None:
        """Note the write."""
        self.written.append(value)

    async def close(self) -> None:
        """Nothing to close."""


def _device(answers: dict[str, Any], **connection: Any) -> DirectDevice:
    points = {f"p_{address}": {"address": address} for address in answers}
    return DirectDevice(
        id="d", name="Box", profile={"profile": "p", "connection": {"points": points} | connection},
        transport=FakeTransport(answers), address=("h", 1, 1, None),
    )


async def test_a_silent_device_is_not_asked_for_every_value() -> None:
    """Every read would wait for its timeout: two without an answer are enough, all values are unknown."""
    device = _device({key: Unreachable("no answer") for key in "abcde"})
    device.values = {"p_e": 5.0}

    await device.poll()

    assert device.transport.reads == ["a", "b"]  # type: ignore[attr-defined]
    assert len(device.transport.reads) == GIVE_UP_AFTER  # type: ignore[attr-defined]
    assert device.silent
    assert set(device.values.values()) == {None}


@pytest.mark.parametrize(
    "failure", [pytest.param(TransportError("Exception 2"), id="unknown-register"), pytest.param(Unreachable("timeout"), id="one-timeout")]
)
async def test_single_failures_leave_the_other_values(failure: Exception) -> None:
    """The device answers, only not to everything."""
    device = _device({"a": failure, "b": 2.0, "c": failure, "d": 4.0})

    await device.poll()

    assert device.values == {"p_a": None, "p_b": 2.0, "p_c": None, "p_d": 4.0}
    assert not device.silent


async def test_after_silence_only_flash_values_count_as_written() -> None:
    """A restart loses the others; a flash value is not written again for nothing."""
    device = _device({"a": 1.0})
    device.remember("limit", 6, flash=False)
    device.remember("min_soc", 20, flash=True)
    await device.poll()
    assert device.values_written == {"limit": 6, "min_soc": 20}

    device.transport.answers["a"] = Unreachable("no answer")  # type: ignore[attr-defined]
    await device.poll()
    device.transport.answers["a"] = 1.0  # type: ignore[attr-defined]
    await device.poll()

    assert device.values_written == {"min_soc": 20}


async def test_a_hanging_device_does_not_hold_up_the_others() -> None:
    """The heartbeat of a wallbox must go on every few seconds, whatever another device does."""
    hub = DirectHub()
    fast = _device({"a": 1.0}, poll="0s", keepalive={"every": "0s", "steps": [{"value": 1}]})
    fast.held = True
    slow = _device({"a": 1.0}, poll="0s")
    slow.id = "slow"
    never = asyncio.Event()

    async def hang(point: dict[str, Any]) -> float:
        await never.wait()
        return 0.0

    slow.transport.read = hang  # type: ignore[method-assign]

    async def keep(config: Any, library: Any) -> None:
        hub.devices = {"slow": slow, "fast": fast}

    hub.sync = keep  # type: ignore[method-assign]
    hub.start(lambda: (None, None))
    async with asyncio.timeout(5):
        while len(fast.transport.written) < 3:  # type: ignore[attr-defined]
            await asyncio.sleep(0)
    await hub.stop()

    assert fast.values == {"p_a": 1.0}


async def test_direct_devices_can_be_written_to_without_home_assistant() -> None:
    """Their own values are enough; everything else needs the connection."""
    hub = DirectHub()
    hub.devices = {"d": _device({"a": 1.0})}
    cache = SnapshotCache(SimpleNamespace(connected=False), direct=hub)  # type: ignore[arg-type]

    with pytest.raises(HAError):
        await cache.current()

    assert [d["id"] for d in (await cache.current_direct()).devices] == ["direct_d"]


async def test_the_runner_gives_direct_devices_back_after_half_an_hour(caplog: pytest.LogCaptureFixture) -> None:
    """As with a plan that got too old; tried again as long as Home Assistant is away, logged once."""
    released: list[Any] = []

    async def release_direct(config: Any) -> bool:
        released.append(config)
        return True

    runner = ShadowRunner(
        SimpleNamespace(connected=False), SimpleNamespace(load=lambda: "config"), None, SimpleNamespace()  # type: ignore[arg-type]
    )
    runner.controller = SimpleNamespace(release_direct=release_direct)  # type: ignore[assignment]
    runner._controlled_at = NOW

    for minutes in (1, 29, 31, 45, 62):
        await runner._without_ha(NOW + timedelta(minutes=minutes))

    assert timedelta(minutes=30) == MAX_PLAN_AGE
    assert released == ["config", "config"]
    assert caplog.text.count("Home Assistant stays away") == 1
