"""A setting the user changes while Sunflow waits for Home Assistant is not overwritten."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import ControlSettings, DeviceConfig, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning import battery_measured, battery_overhead, battery_standby
from sunflow.shadow import runner as module
from sunflow.shadow.runner import ShadowRunner


@pytest.mark.parametrize(
    ("update", "parameter"),
    [
        pytest.param("_update_learned_standby", battery_standby.PARAMETER, id="standby"),
        pytest.param("_update_measured_capacity", battery_measured.PARAMETER, id="capacity"),
        pytest.param("_update_learned_overhead", battery_overhead.PARAMETER, id="charging-loss"),
    ],
)
async def test_switched_off_during_the_learning(
    monkeypatch: pytest.MonkeyPatch, library: ProfileLibrary, tmp_path: Path, update: str, parameter: str
) -> None:
    """The main switch stays off, and the learned value is kept."""
    device = DeviceConfig(id="bat", ha_device_id="b", profile="solax_modbus/sofar", profile_version=1, name="Sofar")
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[device], control=ControlSettings(enabled=True, devices={"bat": True})))

    def user_switches_off() -> None:
        config = store.load()
        config.control.enabled = False
        store.save(config)

    async def waits(*args: Any, **kwargs: Any) -> Any:
        user_switches_off()
        return {"months": []}

    def rows(*args: Any) -> list[Any]:
        user_switches_off()
        return []

    async def get() -> Any:
        return SimpleNamespace()

    async def timezone(client: Any) -> Any:
        return None

    counters = SimpleNamespace(device_id="bat", charge="c", discharge="d", soc="s", capacity_wh=10000.0)
    monkeypatch.setattr(module, "battery_counters", lambda *a, **k: [counters])
    monkeypatch.setattr(module, "estimate_from_counters", waits)
    monkeypatch.setattr(module, "capacity_history", waits)
    monkeypatch.setattr(module, "local_timezone", timezone)
    monkeypatch.setattr(module, "device_parameters", lambda *a, **k: [{"name": battery_measured.PARAMETER, "effective": 10000.0}])
    monkeypatch.setattr(battery_standby, "standby_of", lambda estimate: 70.0)
    monkeypatch.setattr(battery_measured, "measured_capacity", lambda months: 9000.0)
    monkeypatch.setattr(battery_overhead, "battery_series", lambda rows, device_id: [])
    monkeypatch.setattr(battery_overhead, "learn", lambda series: SimpleNamespace(overhead_w=120.0, typical_w=3000.0))
    runner = SimpleNamespace(
        _standby_at=None, _capacity_at=None, _overhead_at=None, _store=store, _library=library, _client=None,
        snapshots=SimpleNamespace(get=get), shadow=SimpleNamespace(rows=rows),
    )

    await getattr(ShadowRunner, update)(runner)

    saved = store.load()
    assert parameter in saved.device("bat").learned  # type: ignore[union-attr]
    assert saved.control.enabled is False
