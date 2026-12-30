"""The endpoint for consumers that are only measured: what it asks Home Assistant for and answers."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import HTTPException
import pytest
from sunflow.api import analysis
from sunflow.api.devices import StartHint, set_start_hint
from sunflow.config.models import DeviceConfig, RoleOverride, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.profiles import ProfileLibrary

ENTITY = "sensor.washer_power"


class Statistics:
    """Home Assistant with two washing runs a week apart from standby."""

    def __init__(self) -> None:
        """Count the requests."""
        self.periods: list[str] = []

    async def command(self, kind: str, **params: Any) -> dict[str, Any]:
        """Statistics of the power sensor."""
        assert kind == "recorder/statistics_during_period"
        self.periods.append(params["period"])
        step = timedelta(hours=1) if params["period"] == "hour" else timedelta(minutes=5)
        start, end = datetime.fromisoformat(params["start_time"]), datetime.fromisoformat(params["end_time"])
        first = start.replace(minute=0, second=0, microsecond=0)
        times = [first + step * i for i in range(int((end - first) / step))]
        return {ENTITY: [{"start": t.timestamp() * 1000, "mean": 1000.0 if t.hour == 10 else 1.0} for t in times]}


def _request(tmp_path: Path, library: ProfileLibrary, ha: Statistics) -> SimpleNamespace:
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[
        DeviceConfig(
            id="washer", ha_device_id="manual:1", profile="generic/meter", profile_version=1, name="Washer",
            role_overrides={"power": RoleOverride(entity_id=ENTITY)},
        ),
        DeviceConfig(id="plug", ha_device_id="manual:2", profile="generic/switch", profile_version=1, name="Plug"),
    ]))  # fmt: skip
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    slots = [
        SimpleNamespace(
            start=now + timedelta(minutes=15 * i), end=now + timedelta(minutes=15 * (i + 1)),
            price=0.1 if i >= 12 else 0.4, feed_in=0.08, export_w=0.0,
        )
        for i in range(96)
    ]  # fmt: skip
    runner = SimpleNamespace(latest=SimpleNamespace(plan=SimpleNamespace(slots=slots)))
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(store=store, library=library, ha=ha, runner=runner)))


@pytest.fixture(autouse=True)
def _surroundings(monkeypatch: pytest.MonkeyPatch) -> None:
    async def tz(request: Any) -> Any:
        return UTC

    async def snapshot(request: Any) -> Any:
        state = {"state": "0.001", "attributes": {"unit_of_measurement": "kW"}}
        return SimpleNamespace(states={ENTITY: state})

    monkeypatch.setattr(analysis, "_local_tz", tz)
    monkeypatch.setattr(analysis, "_snapshot", snapshot)
    monkeypatch.setattr(analysis, "_library", lambda request: request.app.state.library)


def test_hint_only_where_switched_on(tmp_path: Path, library: ProfileLibrary) -> None:
    """Use and run are learned once; the start follows the plan and the option of the device."""
    ha = Statistics()
    request = _request(tmp_path, library, ha)

    before = asyncio.run(analysis.get_appliance_usage(request))
    asyncio.run(set_start_hint(request, "washer", StartHint(enabled=True)))
    after = asyncio.run(analysis.get_appliance_usage(request))

    assert [d["device_id"] for d in before] == ["washer"]
    assert before[0]["run"]["duration_min"] == 60
    assert (before[0]["start_hint"], before[0]["start"]) == (False, None)
    assert after[0]["start"]["state"] == "later"
    assert after[0]["start"]["cost_eur"] == pytest.approx(0.1, abs=0.001)
    assert ha.periods == ["hour", "5minute"]


def test_no_hint_for_controlled_consumers(tmp_path: Path, library: ProfileLibrary) -> None:
    """A consumer Sunflow switches is planned already."""
    with pytest.raises(HTTPException):
        asyncio.run(set_start_hint(_request(tmp_path, library, Statistics()), "plug", StartHint(enabled=True)))
