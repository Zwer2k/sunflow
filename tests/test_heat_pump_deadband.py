"""Deadband of writing the user sets per heat pump (design/heat_pump.md, 12): what applies, the preview of
what a choice would have caused, the setting in the configuration and its API."""

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sunflow.api.heat_pump import router
from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.heat_pump.deadband import DeadbandPreview, preview, room_offset
from sunflow.heat_pump.limits import ControlSettings, effective_deadband
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore

BERLIN = ZoneInfo("Europe/Berlin")
# 00:00 local time
START = datetime(2026, 12, 30, 23, tzinfo=UTC)
PROFILE = "daikin_heat_pump_control/rocon"


@pytest.mark.parametrize(
    ("swing", "step", "user", "expected"),
    [
        pytest.param(None, 0.1, None, 0.5, id="not_measured_profile_value"),
        pytest.param(0.5, 0.1, None, 0.5, id="measured_swing"),
        pytest.param(0.3, 0.5, None, 0.5, id="at_least_the_step"),
        pytest.param(0.5, 0.1, 1.0, 1.0, id="user_larger"),
        pytest.param(0.8, 0.1, 0.6, 0.8, id="user_never_below_the_swing"),
        pytest.param(None, 0.1, 1.5, 1.5, id="user_before_the_swing_is_measured"),
    ],
)
def test_effective_deadband(swing: float | None, step: float, user: float | None, expected: float) -> None:
    settings = ControlSettings(deadband=0.5, step=step, user_deadband=user)
    assert effective_deadband(settings, swing) == expected


def _rows(targets: list[float | None], valid: list[bool] | None = None, every: timedelta = timedelta(minutes=5)) -> list[dict[str, Any]]:
    flags = valid or [True] * len(targets)
    return [
        {"start": (START + i * every).isoformat(), "target_c": target, "flags": {"valid": ok}}
        for i, (target, ok) in enumerate(zip(targets, flags, strict=True))
    ]


# A target that rises by 2 K in steps of 0.25 K and falls back
RISE_AND_FALL = [30.0 + 0.25 * i for i in range(9)] + [32.0 - 0.25 * i for i in range(1, 9)]


@pytest.mark.parametrize(
    ("rows", "deadband", "interval_s", "expected"),
    [
        pytest.param(_rows(RISE_AND_FALL), 0.5, 300, DeadbandPreview(days=1, writes_mean=4, writes_max=4, offset_max_k=0.5), id="small_deadband"),
        pytest.param(_rows(RISE_AND_FALL), 1.0, 300, DeadbandPreview(days=1, writes_mean=2, writes_max=2, offset_max_k=1.0), id="larger_deadband"),
        pytest.param(_rows(RISE_AND_FALL), 3.0, 300, DeadbandPreview(days=1, writes_mean=0, writes_max=0, offset_max_k=2.0), id="never_written"),
        pytest.param(_rows(RISE_AND_FALL), 0.5, 1800, DeadbandPreview(days=1, writes_mean=3, writes_max=3, offset_max_k=1.25), id="minimum_spacing"),
        pytest.param(
            _rows([30.0, 31.0, 31.0, 31.0], [True, False, False, True]), 0.5, 300,
            DeadbandPreview(days=1, writes_mean=1, writes_max=1, offset_max_k=0.0), id="only_with_valid_heating",
        ),
        pytest.param(
            _rows([30.0, 31.0, 32.0], every=timedelta(hours=12)), 0.5, 300,
            DeadbandPreview(days=2, writes_mean=1, writes_max=1, offset_max_k=0.0), id="per_local_day",
        ),
        pytest.param(_rows([None, None]), 0.5, 300, None, id="no_target"),
    ],
)
def test_preview(rows: list[dict[str, Any]], deadband: float, interval_s: float, expected: DeadbandPreview | None) -> None:
    assert preview(rows, deadband, interval_s, BERLIN) == expected


@pytest.mark.parametrize(
    ("deadband", "kp", "share", "expected"),
    [
        pytest.param(1.0, 5.0, 1.0, 0.2, id="kp_5"),
        pytest.param(0.5, 2.0, 0.8, 0.2, id="with_share"),
        pytest.param(1.0, None, 0.9, None, id="kp_unknown"),
        pytest.param(1.0, 4.0, 0.0, None, id="share_unknown"),
    ],
)
def test_room_offset(deadband: float, kp: float | None, share: float | None, expected: float | None) -> None:
    assert room_offset(deadband, kp, share) == expected


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        pytest.param(1.0, 1.0, id="valid"),
        pytest.param(0, None, id="zero"),
        pytest.param(5.5, None, id="above_the_maximum"),
        pytest.param("1", None, id="text"),
        pytest.param(True, None, id="boolean"),
    ],
)
def test_broken_deadband_in_config_counts_as_not_set(tmp_path: Path, stored: Any, expected: float | None) -> None:
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[DeviceConfig(id="hp", ha_device_id="x", profile=PROFILE, profile_version=2, name="n")]))
    raw = json.loads((tmp_path / "config.json").read_text())
    raw["devices"][0] |= {"flow_deadband_k": stored}
    (tmp_path / "config.json").write_text(json.dumps(raw))

    assert ConfigStore(tmp_path).load().devices[0].flow_deadband_k == expected


async def test_recorder_uses_the_user_deadband(tmp_path: Path, library: Any) -> None:
    from test_heat_pump_samples import NOW, Pump  # noqa: PLC0415

    pump = Pump(tmp_path, library)
    pump.config.devices[0].flow_deadband_k = 2.0
    pump.recorder.flow = FlowShadow(HeatPumpStateStore(tmp_path))
    try:
        await pump.minutes(NOW, 2)
        settings = pump.recorder.flow.settings["hp"]
    finally:
        pump.store.close()

    assert (settings.user_deadband, settings.deadband) == (2.0, 2.0)


async def test_deadband_api(tmp_path: Path, library: Any) -> None:
    """PUT /heat_pump/<id>/deadband stores the setting; GET shows what applies and one preview per choice."""
    from test_heat_pump_samples import NOW, Pump  # noqa: PLC0415

    pump = Pump(tmp_path, library)
    try:
        await pump.minutes(NOW, 1)
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.state.profiles = library
        app.state.store = ConfigStore(tmp_path / "config", lambda: library.profiles)
        config = app.state.store.load()
        config.devices = pump.config.devices
        app.state.store.save(config)

        class Ha:
            async def command(self, msg_type: str, **data: Any) -> dict[str, Any]:
                return {"time_zone": "Europe/Berlin"}

        app.state.ha = Ha()
        app.state.runner = SimpleNamespace(heat_pump=pump.recorder, shadow=pump.store)
        client = TestClient(app)
        before = client.get("/api/v1/heat_pump/hp/deadband").json()
        answer = client.put("/api/v1/heat_pump/hp/deadband", json={"deadband_k": 1.004}).json()
        refused = [client.put("/api/v1/heat_pump/hp/deadband", json=body).status_code for body in ({"deadband_k": 0}, {"deadband_k": 6}, {"x": 1})]
        missing = client.get("/api/v1/heat_pump/nope/deadband").status_code
        cleared = client.put("/api/v1/heat_pump/hp/deadband", json={"deadband_k": None}).json()
    finally:
        pump.store.close()

    assert (before["deadband_k"], before["measured_k"], before["effective_k"], before["max_k"], before["days"]) == (None, 0.5, 0.5, 5.0, 14)
    assert [c["deadband_k"] for c in before["choices"]] == [None, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0]
    assert [c["effective_k"] for c in before["choices"][:3]] == [0.5, 0.75, 1.0]
    assert (answer["deadband_k"], answer["effective_k"]) == (1.0, 1.0)
    assert refused == [422, 422, 422] and missing == 404
    assert (cleared["deadband_k"], cleared["effective_k"]) == (None, 0.5)
    assert ConfigStore(tmp_path / "config", lambda: library.profiles).load().devices[0].flow_deadband_k is None
