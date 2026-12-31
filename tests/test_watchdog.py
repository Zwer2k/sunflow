"""The integration's watchdog gives a heat pump back that Sunflow switched off (design/heat_pump.md, 11).

Home Assistant itself is not installed here, so the few parts the watchdog uses are stood in for."""

import importlib
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

SOURCE = Path(__file__).parents[1] / "custom_components" / "sunflow_ems"
START = datetime(2026, 11, 21, 12, tzinfo=UTC)
RELEASE = {"domain": "switch", "service": "turn_off", "data": {}, "target": {"entity_id": "switch.daikin_can_room_therm"}}


class Services:
    """The heat pump's switch: the first calls fail, or are accepted without reaching the heat pump."""

    def __init__(self, failing: int, error: bool) -> None:
        self.failing, self.error = failing, error
        self.calls = 0
        self.blocked = True

    async def async_call(self, domain: str, service: str, data: dict[str, Any], target: dict[str, Any], blocking: bool) -> None:
        self.calls += 1
        if self.calls > self.failing:
            self.blocked = False
        elif self.error:
            raise RuntimeError("Timeout waiting for the bridge")


@pytest.fixture
def clock() -> SimpleNamespace:
    return SimpleNamespace(now=START)


@pytest.fixture
def watchdog(monkeypatch: pytest.MonkeyPatch, clock: SimpleNamespace) -> Any:
    """The module custom_components/sunflow_ems/watchdog.py with stand-ins for Home Assistant."""

    def module(name: str, **content: Any) -> ModuleType:
        stub = ModuleType(name)
        stub.__dict__.update(content)
        monkeypatch.setitem(sys.modules, name, stub)
        return stub

    issues = SimpleNamespace(
        async_create_issue=lambda *_args, **_kwargs: None, async_delete_issue=lambda *_args: None, IssueSeverity=SimpleNamespace(ERROR="error"),
    )
    module("homeassistant")
    module("homeassistant.core", HomeAssistant=object, callback=lambda func: func)
    module("homeassistant.helpers", issue_registry=issues)
    module("homeassistant.helpers.event", async_track_time_interval=lambda *_args: None)
    module("homeassistant.util", dt=SimpleNamespace(utcnow=lambda: clock.now))
    package = module("sunflow_ems_under_test")
    package.__path__ = [str(SOURCE)]
    module("sunflow_ems_under_test.const", DOMAIN="sunflow_ems")
    module("sunflow_ems_under_test.coordinator", SunflowData=object)
    monkeypatch.delitem(sys.modules, "sunflow_ems_under_test.watchdog", raising=False)
    return importlib.import_module("sunflow_ems_under_test.watchdog")


@pytest.mark.parametrize("error", [pytest.param(True, id="call fails"), pytest.param(False, id="accepted but lost")])
async def test_release_is_tried_again_while_the_app_stays_away(watchdog: Any, clock: SimpleNamespace, error: bool) -> None:
    """The App is dead; the one call in the tenth minute does not reach the heat pump."""
    services = Services(failing=1, error=error)
    # The switch shows what the heat pump has
    states = SimpleNamespace(get=lambda _entity_id: SimpleNamespace(state="on" if services.blocked else "off"))
    state = SimpleNamespace(data={"fallback": [RELEASE]}, last_update_success=False, last_update_success_time=START)
    guard = watchdog.Watchdog(SimpleNamespace(services=services, states=states), SimpleNamespace(state=state))

    for _ in range(12 * 60):
        clock.now += timedelta(minutes=1)
        await guard._check(clock.now)

    assert not services.blocked, f"{services.calls} call in twelve hours, the heat pump stays off"


VALUE = {"domain": "number", "service": "set_value", "data": {"value": 25.0}, "target": {"entity_id": "number.t_soll_z1"}}


async def _days(watchdog: Any, clock: SimpleNamespace, call: dict[str, Any], shown: Any, fails: Any) -> list[float]:
    """Minutes of the calls within three days; shown(minute, calls) is the entity's state."""
    times: list[float] = []

    def minute() -> float:
        return (clock.now - START).total_seconds() / 60

    async def async_call(*_args: Any, **_kwargs: Any) -> None:
        times.append(minute())
        if fails(minute()):
            raise RuntimeError("Timeout waiting for the bridge")

    services = SimpleNamespace(async_call=async_call)
    states = SimpleNamespace(get=lambda _entity_id: SimpleNamespace(state=shown(minute(), len(times))))
    state = SimpleNamespace(data={"fallback": [call]}, last_update_success=False, last_update_success_time=START)
    guard = watchdog.Watchdog(SimpleNamespace(services=services, states=states), SimpleNamespace(state=state))
    for _ in range(72 * 60):
        clock.now += timedelta(minutes=1)
        await guard._check(clock.now)
    return times


@pytest.mark.parametrize(
    ("call", "shown", "fails", "most", "last_after"),
    [
        pytest.param(RELEASE, lambda m, n: "off" if n else "on", lambda m: False, 1, 10, id="works at once"),
        pytest.param(VALUE, lambda m, n: "24.4", lambda m: False, 3, 10, id="never shows exactly"),
        pytest.param(RELEASE, lambda m, n: "unavailable" if m < 300 else "on" if n < 11 else "off", lambda m: False, 14, 300, id="unavailable for five hours"),
        pytest.param(RELEASE, lambda m, n: "on", lambda m: True, 90, 4200, id="always fails"),
    ],
)
async def test_three_days_without_the_app(
    watchdog: Any, clock: SimpleNamespace, call: dict[str, Any], shown: Any, fails: Any, most: int, last_after: int,
) -> None:
    """Each call may go to the device's flash: one that arrived but shows something else is not repeated for ever."""
    times = await _days(watchdog, clock, call, shown, fails)
    assert 1 <= len(times) <= most and times[-1] >= last_after
