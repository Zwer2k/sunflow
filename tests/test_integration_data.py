"""Tests for today's values, the plan and the diagnostics file Home Assistant gets."""

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest
from sunflow.api.analysis import energy_today
from sunflow.api.app import create_app
from sunflow.api.common import STALE_MAX, keep_fresh
from sunflow.api.diagnostics import masked
from sunflow.config.models import DeviceConfig, SunflowConfig, Vehicle
from sunflow.config.store import ConfigStore
from sunflow.control.controller import DeviceControl
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.optimizer import PlanSlot

TZ = ZoneInfo("Europe/Berlin")
SOFAR = DeviceConfig(id="sofar", name="Kellergerät Erika", ha_device_id="d_inv", profile="solax_modbus/sofar", profile_version=1)
CONFIG = SunflowConfig(devices=[SOFAR], vehicles=[Vehicle(id="v", name="Erikas Fiat", capacity_wh=42000)])


def _balance(start: datetime) -> dict[str, Any]:
    return {
        "start": start.isoformat(), "consumption": 9000.0, "autarky": 0.6543,
        "totals": {"pv": 7000.0, "grid_import": 3000.0, "grid_export": 1000.0},
    }


def test_today_holds_energy_and_costs() -> None:
    """The energy counted since midnight with the costs of the same day."""
    state = SimpleNamespace()
    midnight = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday = (midnight - timedelta(hours=2)).date().isoformat()
    keep_fresh(state, ("energy", "today"), _balance(midnight))
    keep_fresh(state, ("costs", "today"), [
        {"date": yesterday, "net_cost": 9.0, "unpriced_hours": 0},
        {"date": midnight.date().isoformat(), "net_cost": 0.75, "unpriced_hours": 1},
    ])

    assert energy_today(state, TZ) == {
        "start": midnight.isoformat(), "pv_wh": 7000.0, "consumption_wh": 9000.0, "grid_import_wh": 3000.0,
        "grid_export_wh": 1000.0, "autarky_pct": 65.4, "cost_eur": 0.75, "unpriced_hours": 1,
    }


@pytest.mark.parametrize(
    ("day", "age"),
    [
        pytest.param(timedelta(days=1), timedelta(), id="yesterday's, just after midnight"),
        pytest.param(timedelta(), STALE_MAX * 2, id="no longer computed"),
    ],
)
def test_old_values_are_not_todays(day: timedelta, age: timedelta) -> None:
    """Yesterday's sum must not count for the new day."""
    state = SimpleNamespace()
    midnight = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    keep_fresh(state, ("energy", "today"), _balance(midnight - day))
    stored, value = state.kept_fresh[("energy", "today")]
    state.kept_fresh[("energy", "today")] = (stored - age, value)

    assert energy_today(state, TZ) is None


def test_nothing_computed_yet() -> None:
    """Right after the start the state does not wait for the statistics."""
    assert energy_today(SimpleNamespace(), TZ) is None


@pytest.fixture(name="client")
def client_fixture(tmp_path: Path, library: ProfileLibrary) -> TestClient:
    """The App with an inverter that does not answer and a plan of an hour around now."""
    store = ConfigStore(tmp_path)
    store.save(CONFIG)
    entity = "sensor.erikas_haus_sn1234567_battery_capacity_total"

    async def snapshot(fresh: bool = False) -> Snapshot:
        return Snapshot(
            entries=[], devices=[{"id": "d_inv", "config_entries": ["e"], "name": "Sofar"}],
            entities=[{"entity_id": entity, "unique_id": "sofar_battery_capacity_total", "device_id": "d_inv"}],
            states={entity: {"entity_id": entity, "state": "90", "attributes": {"unit_of_measurement": "%"}}}, energy_prefs=None,
        )

    start = datetime.now(UTC) - timedelta(minutes=20)
    slots = [
        PlanSlot(
            start=start + timedelta(minutes=15 * i), end=start + timedelta(minutes=15 * (i + 1)), pv_w=3000, load_w=500, price=0.3,
            feed_in=0.08, charge_w=1500, discharge_w=0, import_w=0, export_w=1000, soc_wh=5000, action="auto", action_power_w=None,
        )
        for i in range(4)
    ]
    controller = SimpleNamespace(
        controllable=lambda device: True, paused=None,
        statuses={"sofar": DeviceControl(
            device_id="sofar", name=SOFAR.name, error=f"Kellergerät Erika: {entity} at 192.168.40.91:502 failed",
            trouble_since=datetime.now(UTC) - timedelta(hours=1),
        )},
    )
    app = create_app()
    app.state.store, app.state.profiles, app.state.controller = store, library, controller
    app.state.snapshots = SimpleNamespace(get=snapshot)
    app.state.runner = SimpleNamespace(
        latest=SimpleNamespace(
            plan=SimpleNamespace(slots=slots, status="optimal"), battery=SimpleNamespace(capacity_wh=10000), warnings=["Erikas Fiat: fehlt"]
        ),
        status=SimpleNamespace(last_plan=start, last_error=None),
    )
    return TestClient(app)


def test_plan_from_now_on(client: TestClient) -> None:
    """Without the quarter hours that are over, with the signs of the live values."""
    slots = client.get("/api/v1/integration/plan").json()["slots"]

    assert len(slots) == 3
    assert {k: slots[0][k] for k in ("price_ct", "feed_in_ct", "grid_w", "battery_w", "soc_pct", "action")} == {
        "price_ct": 30.0, "feed_in_ct": 8.0, "grid_w": -1000, "battery_w": 1500, "soc_pct": 50.0, "action": "auto",
    }


def test_diagnostics_help_without_personal_data(client: TestClient) -> None:
    """The problem and the values found are in the file, who and where it is is not."""
    answer = client.get("/api/v1/integration/diagnostics").json()

    (device,) = answer["devices"]
    assert (device["profile"], device["problem"]) == ("solax_modbus/sofar", "control")
    assert device["roles"]["battery_soc"] == {"found": True, "available": True, "value": 90.0, "unit": "%", "changed_by_user": False}
    assert device["control"]["error"] == "<solax_modbus/sofar>: sensor.<entity> at <ip>:502 failed"
    text = json.dumps(answer, ensure_ascii=False).lower()
    assert [word for word in ("erika", "1234567", "192.168", "d_inv") if word in text] == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("http://homeassistant.local:8123/x failed", "<url> failed", id="address"),
        pytest.param("a1:b2:c3:d4:e5:f6 gone", "<mac> gone", id="mac"),
        pytest.param("go-eCharger/216505 silent", "go-eCharger/<number> silent", id="serial"),
        pytest.param("Plan: Zeitüberschreitung nach 30 s", "Plan: Zeitüberschreitung nach 30 s", id="nothing personal"),
        pytest.param(None, None, id="no message"),
    ],
)
def test_masked(text: str | None, expected: str | None) -> None:
    """Messages stay readable."""
    assert masked(text, CONFIG) == expected
