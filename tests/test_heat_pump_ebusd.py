"""A heat pump of another make through a shared integration: the Elco AEROTOP over ebusd (MQTT), with the
generic parts it needs (design/heat_pump_ebusd.md): further devices told apart by keys, the compressor from its
frequency, the heat from the flow rate, the peak of the flow without a sensor of its own, values the controller
must have, the discovery of a shared integration and the diagnosis of the export."""

import io
import json
import zipfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sunflow.api.system import router
from sunflow.config.models import DeviceConfig, HouseSettings, Room, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.control.journal import ControlJournal
from sunflow.devices.discovery import discover
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.resolver import bind_device_roles, preview
from sunflow.heat_pump.compat import check_compatibility
from sunflow.heat_pump.diagnosis import candidates, diagnosis
from sunflow.heat_pump.entities import role_infos
from sunflow.heat_pump.samples import HeatPumpRecorder, heat_from_flow
from sunflow.heat_pump.states import HeatingTracker, StateSettings, read
from sunflow.shadow.store import ShadowStore

from tests.ebusd_node import EM, ENTRY, HP, ZIGBEE, EbusdNode

PROFILE = "mqtt/ebusd_elco_aerotop"
NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)


@pytest.fixture
def profile(library: ProfileLibrary) -> dict[str, Any]:
    return library.profiles[PROFILE]


def _reading(profile: dict[str, Any], node: EbusdNode) -> Any:
    snap = node.snapshot()
    values = preview(profile, snap, EM)
    entities = {v.role: v.entity_id for v in values}
    infos = role_infos(profile, snap, EM, entities)
    return read(profile, infos, {r: snap.states.get(e) if e else None for r, e in entities.items()}, {v.role: v.value for v in values})


def test_without_a_block_the_heat_pump_is_never_blocked(profile: dict[str, Any]) -> None:
    """No block in the profile: not "unknown", which would leave no minute of valid heating."""
    reading = _reading(profile, EbusdNode())

    assert reading.blocked is False


def test_heats_validly_without_a_program_and_a_bypass_valve(profile: dict[str, Any]) -> None:
    """It names neither: its activity alone tells, and no minute waits for a valve to settle."""
    evaluation = HeatingTracker(StateSettings.from_profile(profile)).evaluate(_reading(profile, EbusdNode()), NOW, usable=True)

    assert evaluation.frozen == ()


def test_heats_validly_without_an_error_code(profile: dict[str, Any]) -> None:
    """The error code is optional: a plant without that entity has no fault Sunflow knows of."""
    node = EbusdNode()
    del node.energymgr["error_error_code"]
    reading = _reading(profile, node)

    assert (reading.error, reading.fault) == ("no_error", False)
    assert HeatingTracker(StateSettings.from_profile(profile)).evaluate(reading, NOW, usable=True).valid


def test_an_error_code_that_cannot_be_read_is_not_no_fault(profile: dict[str, Any]) -> None:
    node = EbusdNode()
    node.set("error_error_code", "unavailable")

    evaluation = HeatingTracker(StateSettings.from_profile(profile)).evaluate(_reading(profile, node), NOW, usable=True)

    assert evaluation.frozen == ("error_missing",)


def test_roles_are_found_on_both_devices(profile: dict[str, Any]) -> None:
    node = EbusdNode()

    bindings, devices = bind_device_roles(profile, node.snapshot(), EM)

    assert bindings["flow_temperature"] == node.entity_id("elco_hp_lwt_temp") and devices["flow_temperature"] == HP
    assert bindings["outside_temperature"] == node.entity_id("ext_temp_ext_temp") and devices["outside_temperature"] == EM
    assert bindings["max_flow_setpoint"] == node.entity_id("z1_heat_setpoint_temp_set")
    assert bindings["heating_curve_slope"] == node.entity_id("z1_heat_slope")


@pytest.mark.parametrize(
    ("frequency", "running"),
    [pytest.param("42", True, id="running"), pytest.param("0", False, id="stopped"), pytest.param("unavailable", None, id="unknown")],
)
def test_compressor_from_its_frequency(profile: dict[str, Any], frequency: str, running: bool | None) -> None:
    node = EbusdNode()
    node.set("heatpump_compr_frequency", frequency)

    reading = _reading(profile, node)

    assert reading.compressor is running
    assert reading.compressor_since is None


@pytest.mark.parametrize(
    ("selection", "strategy"),
    [pytest.param("fixed", "fixed", id="fixed"), pytest.param("0", "fixed", id="number"), pytest.param("external_probe", "unknown", id="other")],
)
def test_strategy_from_one_of_several_keys(profile: dict[str, Any], selection: str, strategy: str) -> None:
    node = EbusdNode()
    node.set("z1_heat_therm_type_selection", selection)

    assert _reading(profile, node).strategy == strategy


@pytest.mark.parametrize(("code", "fault"), [pytest.param("0", False, id="none"), pytest.param("103", True, id="fault")])
def test_fault_pattern_of_the_profile(profile: dict[str, Any], code: str, fault: bool) -> None:
    node = EbusdNode()
    node.set("error_error_code", code)

    reading = _reading(profile, node)

    assert reading.fault is fault and reading.activity == "heating"


@pytest.mark.parametrize(
    ("unit", "heat"),
    [pytest.param("L/min", 4 * 4.19 * 720 / 3.6, id="per_minute"), pytest.param("L/h", 4 * 4.19 * 12 / 3.6, id="per_hour"),
     pytest.param(None, None, id="no_unit")],
)
def test_heat_from_the_flow_rate(profile: dict[str, Any], unit: str | None, heat: float | None) -> None:
    numbers = {"flow_rate": 12.0, "flow_temperature": 30.0, "return_temperature": 26.0}

    result = heat_from_flow(profile, numbers, {"flow_rate": unit})

    assert result == (pytest.approx(heat) if heat is not None else None)


@pytest.mark.parametrize(("influence", "compatible"), [pytest.param("0", True, id="zero"), pytest.param("5", False, id="five")])
def test_room_influence_must_be_zero(profile: dict[str, Any], influence: str, compatible: bool) -> None:
    node = EbusdNode()
    node.set("z1_heat_room_temp_infl", influence)
    snap = node.snapshot()
    values = preview(profile, snap, EM)
    infos = role_infos(profile, snap, EM, {v.role: v.entity_id for v in values})

    result = check_compatibility(profile, infos, {v.role: v.raw_state for v in values})

    assert result.compatible is compatible
    assert (result.for_role("room_influence") is None) is compatible


def test_discovery_of_the_shared_integration(library: ProfileLibrary) -> None:
    [mqtt] = discover(EbusdNode().snapshot(), library)
    devices = {d.device_id: d for d in mqtt.devices}

    assert mqtt.supported
    assert devices[EM].profile == PROFILE and devices[EM].writes
    assert devices[HP].companion_of == PROFILE
    # A Zigbee device of the same entry is no candidate and gets no explanation
    assert devices[ZIGBEE].profile is None and devices[ZIGBEE].mismatch is None


def test_mqtt_without_a_heat_pump_is_not_offered(library: ProfileLibrary) -> None:
    snap = EbusdNode().snapshot()
    snap = replace(snap, devices=[d for d in snap.devices if d["id"] == ZIGBEE],
                   entities=[e for e in snap.entities if e["device_id"] == ZIGBEE])

    assert discover(snap, library) == []


# Recording


class _Pump:
    def __init__(self, tmp_path: Path, library: ProfileLibrary) -> None:
        self.node = EbusdNode()
        self.config = SunflowConfig(
            devices=[DeviceConfig(id="hp", ha_device_id=EM, profile=PROFILE, profile_version=1, name="Elco")],
            house=HouseSettings(rooms=[Room(entity_id="sensor.wohnen")]),
        )
        self.store = ShadowStore(tmp_path / "data")
        links = SimpleNamespace(check=lambda *_: None, usable=lambda _: True, status=dict)
        self.recorder = HeatPumpRecorder(self.store, lambda: library.profiles, links, ControlJournal(tmp_path))

    async def minutes(self, start: datetime, flows: list[str]) -> None:
        for i, flow in enumerate(flows):
            self.node.set("elco_hp_lwt_temp", flow)
            snap = self.node.snapshot()
            room = {"entity_id": "sensor.wohnen", "state": "21.0", "attributes": {"unit_of_measurement": "°C"},
                    "last_changed": (start - timedelta(hours=1)).isoformat(), "last_reported": (start + i * MIN).isoformat()}
            await self.recorder.tick(self.config, replace(snap, states=snap.states | {"sensor.wohnen": room}), start + i * MIN)


async def test_row_with_heat_from_the_flow_and_the_highest_minute_as_peak(tmp_path: Path, library: ProfileLibrary) -> None:
    pump = _Pump(tmp_path, library)
    try:
        await pump.minutes(NOW, ["30.0", "30.6", "30.2", "29.8", "30.4", "30.0"])
        rows = pump.store.heat_pump_samples("hp", NOW - timedelta(hours=1))
    finally:
        pump.store.close()

    row = rows[0]
    assert row["tv_max_c"] == pytest.approx(30.6)
    assert row["heat_source"] == "flow" and row["heat_w"] == pytest.approx((30.2 - 26.0) * 4.19 * 720 / 3.6, rel=0.01)
    assert row["electric_w"] == pytest.approx(900.0)
    assert row["activity"] == "heating" and row["compressor"] == 1.0


async def test_status_names_no_program_and_no_bypass_valve(tmp_path: Path, library: ProfileLibrary) -> None:
    """Assumed for the control, not shown as if the heat pump had said so."""
    pump = _Pump(tmp_path, library)
    try:
        await pump.minutes(NOW, ["30.0"])
        status = pump.recorder.status()["hp"]
    finally:
        pump.store.close()

    assert status["valid"]
    assert (status["program"], status["bypass_pct"], status["bypass_absent"]) == (None, None, True)


async def test_compressor_stop_from_the_frequency(tmp_path: Path, library: ProfileLibrary) -> None:
    pump = _Pump(tmp_path, library)
    entity = pump.node.entity_id("heatpump_compr_frequency")
    try:
        await pump.minutes(NOW, ["30.0"])
        pump.recorder.on_state_changed({"data": {
            "entity_id": entity, "old_state": {"state": "42"},
            "new_state": {"state": "35", "last_updated": (NOW + MIN).isoformat()},
        }})
        pump.recorder.on_state_changed({"data": {
            "entity_id": entity, "old_state": {"state": "35"},
            "new_state": {"state": "0", "last_updated": (NOW + 2 * MIN).isoformat()},
        }})
        await pump.minutes(NOW + MIN, ["30.0"] * 5)
        rows = pump.store.heat_pump_samples("hp", NOW - timedelta(hours=1))
    finally:
        pump.store.close()

    assert [e["kind"] for e in rows[0]["events"] if e["kind"] in ("start", "stop")] == ["stop"]


# Diagnosis


def test_candidates_are_the_ebusd_devices(library: ProfileLibrary) -> None:
    assert candidates(EbusdNode().snapshot(), library, []) == sorted([EM, HP])


async def test_diagnosis_without_a_configured_heat_pump(library: ProfileLibrary) -> None:
    node = EbusdNode()
    asked: list[list[str]] = []

    async def query(command: str, **data: Any) -> dict[str, Any]:
        asked.append(data["entity_ids"])
        return {e: [{"s": "1", "lu": 1.0}] for e in data["entity_ids"]}

    result = await diagnosis(query, node.snapshot(), library, SunflowConfig(), {}, lambda _: {}, NOW)

    assert result["heat_pumps"] == []
    assert {d["id"] for d in result["devices"]} == {EM, HP}
    em = next(d for d in result["devices"] if d["id"] == EM)
    assert em["profile"] == PROFILE and em["integration"] == "mqtt"
    slope = next(e for e in em["entities"] if e["entity_id"] == node.entity_id("z1_heat_slope"))
    assert slope["unique_id"] == "ebusd_energymgr_z1_heat_slope" and slope["attributes"]["step"] == 0.1
    assert "sensor.plug_power" not in result["history"]["states"]
    assert result["history"]["states"][node.entity_id("elco_hp_lwt_temp")] == [[1.0, "1"]]
    assert sum(len(a) for a in asked) == len(node.energymgr) + len(node.heatpump)


async def test_diagnosis_of_a_configured_heat_pump(library: ProfileLibrary) -> None:
    async def query(command: str, **data: Any) -> dict[str, Any]:
        raise RuntimeError("recorder away")

    config = SunflowConfig(devices=[DeviceConfig(id="hp", ha_device_id=EM, profile=PROFILE, profile_version=1, name="Elco")])

    result = await diagnosis(query, EbusdNode().snapshot(), library, config, {"hp": {"status": "compatible"}}, lambda _: {}, NOW)

    [pump] = result["heat_pumps"]
    assert pump["link"] == {"status": "compatible"} and pump["further_devices"] == {"heatpump": HP}
    roles = {r["role"]: r for r in pump["roles"]}
    assert roles["compressor"]["raw_state"] == "42" and roles["flow_temperature"]["value"] == 30.0
    assert result["history"]["errors"] and result["history"]["states"] == {}
    assert ENTRY  # the entry the devices share


async def _snapshot_of(node: EbusdNode) -> Any:
    return node.snapshot()


def test_export_holds_the_diagnosis(tmp_path: Path, library: ProfileLibrary) -> None:
    node = EbusdNode()

    async def command(kind: str, **data: Any) -> dict[str, Any]:
        return {e: [{"s": "30.0", "lu": 1.0}] for e in data.get("entity_ids", [])}

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    shadow = ShadowStore(tmp_path / "data")
    app.state.runner = SimpleNamespace(shadow=shadow, latest=None, status=SimpleNamespace(last_plan=None), heat_pump=None)
    app.state.settings = SimpleNamespace(data_dir=tmp_path / "data")
    app.state.ha = SimpleNamespace(command=command)
    app.state.snapshots = SimpleNamespace(get=lambda: _snapshot_of(node))
    app.state.profiles = library
    app.state.store = ConfigStore(tmp_path / "config", lambda: library.profiles)
    try:
        answer = TestClient(app).get("/api/v1/export")
    finally:
        shadow.close()

    with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
        result = json.loads(archive.read("heat_pump_diagnosis.json"))
    assert {d["id"] for d in result["devices"]} == {EM, HP}
    assert result["history"]["states"][node.entity_id("elco_hp_lwt_temp")] == [[1.0, "30.0"]]
