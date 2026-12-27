"""Tests for the log of changed settings."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sunflow.api.app import create_app
from sunflow.config.changes import KEEP, SETTINGS_LOG_FILE, TRIM_ABOVE_BYTES, changed_by, diff
from sunflow.config.models import (
    BatteryOverride,
    DeviceConfig,
    ForecastPlane,
    OptimizerPlacement,
    StrategyOverride,
    SunflowConfig,
    Vehicle,
)
from sunflow.config.store import ConfigStore
from sunflow.settings import Settings

EVER = datetime.min.replace(tzinfo=UTC)


def _config() -> SunflowConfig:
    return SunflowConfig(
        devices=[DeviceConfig(id="d1", ha_device_id="x", profile="p", profile_version=1, name="Sofar")],
        vehicles=[Vehicle(id="v1", name="Fiat", capacity_wh=42000)],
        priorities=["d1", "battery"],
    )


def _strategy(config: SunflowConfig) -> None:
    config.optimizer.strategy = "storage"


def _device_switch(config: SunflowConfig) -> None:
    config.control.devices["d1"] = True


def _learned(config: SunflowConfig) -> None:
    config.devices[0].learned["standby_w"] = 66


def _vehicle(config: SunflowConfig) -> None:
    config.vehicles[0].min_soc_pct = 20


def _order(config: SunflowConfig) -> None:
    config.priorities.reverse()


def _override(config: SunflowConfig) -> None:
    config.strategy_override = StrategyOverride(strategy="autarky")


def _hold(config: SunflowConfig) -> None:
    config.battery_overrides["d1"] = BatteryOverride(mode="hold")


def _plane(config: SunflowConfig) -> None:
    config.forecast_planes.append(ForecastPlane(source="solcast", ref="r", name="South"))


def _large(config: SunflowConfig) -> None:
    config.optimizer_settings.placements.append(OptimizerPlacement(ha_device_id="o"))


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param(_strategy, {"path": "optimizer.strategy", "old": "balanced", "new": "storage"}, id="setting"),
        pytest.param(_device_switch, {"path": "control.devices", "item": "Sofar", "old": None, "new": True}, id="by_device"),
        pytest.param(_learned, {"path": "devices.learned.standby_w", "item": "Sofar", "old": None, "new": 66.0}, id="learned"),
        pytest.param(_vehicle, {"path": "vehicles.min_soc_pct", "item": "Fiat", "old": None, "new": 20.0}, id="list_item"),
        pytest.param(
            _order, {"path": "priorities", "old": ["Sofar", "battery"], "new": ["battery", "Sofar"]}, id="names_for_ids"
        ),
        pytest.param(_override, {"path": "strategy_override", "old": None, "new": {"strategy": "autarky"}}, id="override"),
        pytest.param(
            _hold, {"path": "battery_overrides", "item": "Sofar", "old": None, "new": {"mode": "hold"}}, id="battery_override"
        ),
        pytest.param(
            _plane,
            {"path": "forecast_planes", "item": "South", "change": "added"},
            id="added_item",
        ),
        pytest.param(_large, {"path": "optimizer_settings.placements", "change": "added"}, id="large_without_values"),
    ],
)
def test_diff(change: Callable[[SunflowConfig], None], expected: dict[str, Any]) -> None:
    """One change gives one entry with the names of what it belongs to."""
    old, new = _config(), _config()
    change(new)
    assert diff(old, new) == [expected]


def test_removed_device_without_its_details() -> None:
    """A device with many values is only noted as removed."""
    new = _config()
    new.devices.clear()
    changes = diff(_config(), new)
    assert {"path": "devices", "item": "Sofar", "change": "removed"} in changes


def test_save_logs_only_changes(tmp_path: Path) -> None:
    """The first save and one without a difference leave no entry; the source is kept."""
    store = ConfigStore(tmp_path)
    config = _config()
    store.save(config)
    store.save(config)
    assert store.log.entries(EVER) == []

    config.optimizer.max_soc_pct = 95
    store.save(config)
    token = changed_by.set("sunflow")
    config.optimizer.grid_signal = True
    store.save(config)
    changed_by.reset(token)

    assert [(e["source"], e["changes"]) for e in store.log.entries(EVER)] == [
        ("sunflow", [{"path": "optimizer.grid_signal", "old": False, "new": True}]),
        ("user", [{"path": "optimizer.max_soc_pct", "old": 100.0, "new": 95.0}]),
    ]
    assert store.log.entries(datetime.now(UTC) + timedelta(hours=1)) == []


@pytest.mark.parametrize(
    "stored",
    [
        pytest.param("{broken", id="unreadable"),
        pytest.param('{"version": 1}', id="other_version"),
    ],
)
def test_stored_file_not_comparable(tmp_path: Path, stored: str) -> None:
    """Saving works without an entry when the stored file cannot be compared."""
    (tmp_path / "config.json").write_text(stored)
    store = ConfigStore(tmp_path)
    store.save(_config())
    assert store.load() == _config()
    assert store.log.entries(EVER) == []


def test_log_not_writable(tmp_path: Path) -> None:
    """A log that cannot be written never stops the configuration from being saved."""
    store = ConfigStore(tmp_path)
    store.save(_config())
    (tmp_path / SETTINGS_LOG_FILE).mkdir()
    config = _config()
    config.optimizer.max_soc_pct = 90
    store.save(config)
    assert store.load().optimizer.max_soc_pct == 90


def test_old_entries_are_dropped(tmp_path: Path) -> None:
    """A large file loses what is older than the kept time and unreadable lines."""
    old = json.dumps({"time": (datetime.now(UTC) - KEEP - timedelta(days=1)).isoformat(), "changes": []})
    file = tmp_path / SETTINGS_LOG_FILE
    file.write_text((old + "\n") * (TRIM_ABOVE_BYTES // len(old) + 1) + '{"cut')
    store = ConfigStore(tmp_path)
    store.save(_config())
    config = _config()
    config.optimizer.max_soc_pct = 90
    store.save(config)
    assert len(file.read_text().splitlines()) == 1


@pytest.mark.parametrize(
    ("headers", "source"),
    [
        pytest.param({}, "user", id="interface"),
        pytest.param({"Authorization": "Bearer integration-secret"}, "integration", id="home_assistant_action"),
    ],
)
def test_source_of_a_request(tmp_path: Path, headers: dict[str, str], source: str) -> None:
    """A change through the integration's token is told apart from one in the interface."""
    settings = Settings(
        ha_url="http://localhost:8123", ha_token="x", port=0, data_dir=tmp_path, profiles_dir=tmp_path,
        schema_dir=tmp_path, frontend_dir=tmp_path / "missing", ingress_only=True,
    )
    app = create_app(settings)
    app.state.settings = settings
    app.state.integration_token = "integration-secret"
    app.state.store = ConfigStore(tmp_path)
    app.state.store.save(_config())
    client = TestClient(app, client=("172.30.32.2", 50000))
    assert client.put("/api/v1/config/mcp", json={"areas": ["live"]}, headers=headers).status_code == 200

    entries = client.get("/api/v1/settings/log?days=1").json()["entries"]
    assert [(e["source"], e["changes"][0]["path"]) for e in entries] == [(source, "mcp.areas")]
