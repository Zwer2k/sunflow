"""Sunflow without a Home Assistant: nothing is reported missing, nothing is written."""

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sunflow.api.app import create_app
from sunflow.devices.discovery import SnapshotCache
from sunflow.ha import HAError, NoHomeAssistant
from sunflow.ha.none import local_time_zone
from sunflow.settings import load_settings


def _client(place: dict[str, float] | None = None) -> NoHomeAssistant:
    return NoHomeAssistant(lambda: place)


@pytest.mark.parametrize(
    ("command", "answer"),
    [
        pytest.param("get_states", [], id="states"),
        pytest.param("config_entries/get", [], id="integrations"),
        pytest.param("recorder/statistics_during_period", {}, id="statistics"),
        pytest.param("history/history_during_period", {}, id="history"),
        pytest.param("energy/get_prefs", None, id="energy dashboard"),
    ],
)
def test_reads_are_empty(command: str, answer: object) -> None:
    """What Home Assistant would know is empty, not an error."""
    assert asyncio.run(_client().command(command)) == answer


def test_actions_are_refused() -> None:
    """An action must not look as if it had worked."""
    with pytest.raises(HAError):
        asyncio.run(_client().call_service("switch", "turn_on", target={"entity_id": "switch.x"}))


def test_snapshot_is_empty() -> None:
    """The snapshot every page starts from works without entities."""
    snapshot = asyncio.run(SnapshotCache(_client(), live=True).get())
    assert (snapshot.devices, snapshot.states, snapshot.entries) == ([], {}, [])


def test_place_and_time_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    """The place is the property's, the time zone the computer's."""
    monkeypatch.setenv("TZ", "Europe/Vienna")
    config = asyncio.run(_client({"latitude": 48.2, "longitude": 16.4}).command("get_config"))
    assert config == {"time_zone": "Europe/Vienna", "latitude": 48.2, "longitude": 16.4}


def test_unknown_time_zone_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A TZ that names no zone does not stop Sunflow."""
    monkeypatch.setenv("TZ", "nowhere/at all")
    monkeypatch.setattr("os.path.realpath", lambda _path: "/etc/localtime")
    assert local_time_zone() == "Europe/Berlin"


@pytest.mark.parametrize(
    ("token", "configured"),
    [pytest.param("", False, id="not set up"), pytest.param("x", True, id="set up, not answering")],
)
def test_health_tells_missing_from_not_set_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, token: str, configured: bool
) -> None:
    """Only a Home Assistant that is set up can be unreachable."""
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.setenv("SUNFLOW_HA_TOKEN", token)
    monkeypatch.setenv("SUNFLOW_HA_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("SUNFLOW_DATA_DIR", str(tmp_path))
    with TestClient(create_app(load_settings())) as client:
        health = client.get("/api/v1/health").json()
    assert (health["ha_configured"], health["ha_connected"]) == (configured, False)
