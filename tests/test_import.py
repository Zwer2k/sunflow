"""Importing an export: the recording, and when moving also the configuration."""

import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app, system
from sunflow.config.models import ControlSettings, DeviceConfig, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.control.charger import ChargerWatch
from sunflow.planning.vehicle_soc import SocEstimator
from sunflow.shadow.counters import EnergyCounters
from sunflow.shadow.store import ShadowStore


LEARNED = {
    # A value only a newer version knows is left out
    "vehicle_soc.json": {"car": {"efficiency": 0.87, "charges": 9, "from_the_future": 1}},
    "chargers.json": {"bike": {"ready": True, "charges": [400, 420]}},
    "string_energy.json": {"wh": {"d/1": 5000, "d/2": 700}},
}


def _export(tmp_path: Path, learned: dict[str, str] | None = None) -> bytes:
    """An export of another installation with control and writing to its heat pump switched on."""
    source = tmp_path / "source"
    ShadowStore(source).close()
    ConfigStore(source).save(
        SunflowConfig(
            devices=[DeviceConfig(id="d", ha_device_id="x", profile="p", profile_version=1, name="Sofar", flow_active=True)],
            control=ControlSettings(enabled=True, devices={"d": True}),
        )
    )
    (source / "eeprom_writes.json").write_text('{"d": 3}')
    for name, content in (learned or {name: json.dumps(content) for name, content in LEARNED.items()}).items():
        (source / name).write_text(content)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in ("shadow.db", "config.json", "eeprom_writes.json", *LEARNED):
            archive.write(source / name, name)
    return buffer.getvalue()


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, SimpleNamespace]:
    """The App the export is imported into."""
    data = tmp_path / "target"
    data.mkdir()
    app = create_app()
    app.state.store = ConfigStore(data)
    app.state.settings = SimpleNamespace(data_dir=data)
    runner = SimpleNamespace(shadow=ShadowStore(data), request_replan=Mock(), relearn=Mock(), learn_sun=Mock(), counters=EnergyCounters(data))
    runner.counters.wh = {"d/2": 900.0}
    app.state.runner = runner
    app.state.controller = SimpleNamespace(chargers=ChargerWatch(data))
    learned = SocEstimator(path=data / "vehicle_soc.json")
    monkeypatch.setattr(system, "estimator", learned)
    return TestClient(app), runner


@pytest.mark.parametrize(("config", "devices"), [(False, []), (True, ["Sofar"])], ids=["recording", "moving"])
def test_import(
    tmp_path: Path, target: tuple[TestClient, SimpleNamespace], config: bool, devices: list[str]
) -> None:
    """Without the flag only the recording is merged; with it the configuration follows, control off and nothing
    written to a heat pump (the old App may still be running)."""
    client, runner = target
    response = client.post(
        f"/api/v1/import?config={str(config).lower()}", files={"file": ("export.zip", _export(tmp_path))}
    )
    assert response.status_code == 200
    assert response.json()["config"] is config
    # Every table of the export is merged, also the empty ones
    assert response.json()["imported"] == {
        "charge_reasons": 0, "day_reviews": 0, "heat_pump_samples": 0, "imported_sessions": 0, "plan_ahead": 0,
        "plan_dayahead": 0, "slots": 0, "soiling_ahead": 0,
    }
    assert response.json()["imported_slots"] == 0
    stored = client.app.state.store.load()
    assert [d.name for d in stored.devices] == devices
    assert stored.control.enabled is False
    assert all(d.flow_active is False for d in stored.devices)
    assert (tmp_path / "target" / "eeprom_writes.json").exists() is config
    assert runner.request_replan.called is config
    # The forecasts learn from the merged recording at once
    assert runner.relearn.called and runner.learn_sun.called


def test_moving_takes_what_was_learned(tmp_path: Path, target: tuple[TestClient, SimpleNamespace]) -> None:
    """Cars, chargers and string counters go on; whether a charger is ready is found anew."""
    client, runner = target

    response = client.post("/api/v1/import?config=true", files={"file": ("export.zip", _export(tmp_path))})

    assert response.json()["learned"] == {"vehicle_soc": 1, "chargers": 1, "string_energy": 2}
    assert system.estimator.learned["car"].efficiency == 0.87
    kept = json.loads((tmp_path / "target" / "chargers.json").read_text())["bike"]
    assert (kept["charges"], kept["ready"]) == ([400, 420], False)
    # A counter never falls
    assert runner.counters.wh == {"d/1": 5000, "d/2": 900}
    assert EnergyCounters(tmp_path / "target").wh == runner.counters.wh


@pytest.mark.parametrize(
    ("config", "broken"),
    [pytest.param(False, "{}", id="recording only"), pytest.param(True, "[1, 2", id="broken file"), pytest.param(True, "[1, 2]", id="wrong content")],
)
def test_nothing_learned_is_taken(
    tmp_path: Path, target: tuple[TestClient, SimpleNamespace], config: bool, broken: str
) -> None:
    """Without the configuration the devices are others; an unusable file does not stop the import."""
    client, runner = target
    export = _export(tmp_path, dict.fromkeys(LEARNED, broken))

    response = client.post(f"/api/v1/import?config={str(config).lower()}", files={"file": ("export.zip", export)})

    assert response.status_code == 200
    assert not any(response.json()["learned"].values())
    assert runner.counters.wh == {"d/2": 900}
