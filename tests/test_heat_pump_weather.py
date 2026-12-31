"""Regulating a heat pump that runs weather dependent (design/heat_pump.md, 5.1): Sunflow sets the room setpoint
of its own curve to the room setpoint and writes the slope that makes its flow setpoint the set value; Max
T-Vorlauf stands at the upper limit. An HPSU in that mode behind a fake Home Assistant, minute by minute."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from heat_pump_node import infos
import pytest
from sunflow.api.heat_pump import router
from sunflow.config.models import DeviceConfig, HouseSettings, Room, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.executor import EepromGuard
from sunflow.heat_pump.active import LIMITED, MISSING, WriteTargets, write_targets
from sunflow.heat_pump.learned import Learned
from sunflow.heat_pump.limits import ControlSettings
from sunflow.heat_pump.own_curve import OwnCurve, Parameters
from sunflow.heat_pump.samples import Minute
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore
from sunflow.heat_pump.states import CURVE, HeatingTracker, StateSettings, read

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)
PROFILE = "daikin_heat_pump_control/rocon"
ROOM = "sensor.wohnzimmer"
MAX_ENTITY = "number.daikin_can_max_target_flow_temp"
SLOPE_ENTITY = "number.daikin_can_heating_curve"
ROOM1_ENTITY = "number.daikin_can_target_room1_temperature"
BLOCK_ENTITY = "switch.daikin_can_room_therm"
LEARNED = Learned(computed_at=NOW, steady_swing=0.5, survived=2.0, stopped=3.0, start_margin=3.5)
ROCON = OwnCurve(factor=1.8, exponent=0.8, slope_min=0.0, slope_max=2.55, slope_step=0.01, room_min=5.0, room_max=40.0, room_step=0.5)
TARGETS = WriteTargets(
    setpoint_entity=MAX_ENTITY, slope_entity=SLOPE_ENTITY, room_entity=ROOM1_ENTITY,
    block_entity=BLOCK_ENTITY, block_on="on", block_off="off",
)
SETTINGS = ControlSettings(step=0.1, entity_min=20.0, entity_max=90.0, own_curve=ROCON)


@dataclass
class WeatherHpsu:
    """An HPSU in weather dependent mode: its flow setpoint from its own curve (averaged outside temperature),
    capped by Max T-Vorlauf; parameters taken over after a delay; 3 K start/stop, cooling in pauses."""

    slope: float = 0.5
    room1: float = 22.5
    max_setpoint: float = 31.0
    # The averaged outside temperature it reckons with
    outside: float = 6.0
    program: str = "heating"
    heating_limit: str = "23"
    adaptation: str = "off"
    tv: float = 28.0
    compressor: bool = True
    blocked: bool = False
    delay: timedelta = timedelta(seconds=30)
    follow: float = 0.5
    pending: list[tuple[str, float, datetime]] = field(default_factory=list)
    lose_writes: bool = False
    stops: list[datetime] = field(default_factory=list)
    # When the compressor last switched
    since: datetime = NOW - timedelta(hours=1)

    @property
    def effective(self) -> float:
        return min(ROCON.flow(Parameters(slope=self.slope, room_c=self.room1), self.outside), self.max_setpoint)

    def write(self, what: str, value: float, at: datetime) -> None:
        if not self.lose_writes:
            self.pending.append((what, value, at))

    def step(self, now: datetime) -> None:
        for item in [p for p in self.pending if now - p[2] >= self.delay]:
            setattr(self, item[0], item[1])
            self.pending.remove(item)
        if self.blocked and self.compressor:
            self.compressor, self.since = False, now
        if self.compressor:
            self.tv += (self.effective - 0.5 - self.tv) * self.follow
            if self.tv >= self.effective + 3.0:
                self.compressor, self.since = False, now
                self.stops.append(now)
        else:
            self.tv = max(22.0, self.tv - 0.3)
            if not self.blocked and self.effective >= self.tv + 3.0:
                self.compressor, self.since = True, now


class FakeHA:
    """Home Assistant as far as writing goes: the calls, applied to the HPSU."""

    def __init__(self, hpsu: WeatherHpsu) -> None:
        self.hpsu = hpsu
        self.calls: list[tuple[str, float | None]] = []
        self.now = NOW

    async def get_state(self, entity_id: str) -> dict[str, Any] | None:
        hpsu = self.hpsu
        shown = {MAX_ENTITY: str(hpsu.max_setpoint), SLOPE_ENTITY: str(hpsu.slope), ROOM1_ENTITY: str(hpsu.room1), BLOCK_ENTITY: "on" if hpsu.blocked else "off"}
        return {"entity_id": entity_id, "state": shown[entity_id]}

    async def call_service(self, domain: str, service: str, data: dict[str, Any] | None = None,
                           target: dict[str, Any] | None = None, return_response: bool = False) -> None:
        entity = (target or {})["entity_id"]
        value = (data or {}).get("value")
        self.calls.append((entity, value))
        what = {MAX_ENTITY: "max_setpoint", SLOPE_ENTITY: "slope", ROOM1_ENTITY: "room1"}.get(entity)
        if what is not None:
            self.hpsu.write(what, float(value), self.now)
        elif entity == BLOCK_ENTITY:
            self.hpsu.blocked = service == "turn_on"


class Plant:
    """FlowShadow on the weather dependent HPSU; Sunflow's curve asks for 42 − outside at room setpoint 21 °C."""

    def __init__(self, tmp_path: Path, library: Any, hpsu: WeatherHpsu | None = None, room: float = 21.0) -> None:
        self.hpsu = hpsu or WeatherHpsu()
        self.ha = FakeHA(self.hpsu)
        self.tmp_path = tmp_path
        self.profile = library.profiles[PROFILE]
        self.infos = infos(self.profile)
        self.device = DeviceConfig(
            id="hp", ha_device_id="dev", profile=PROFILE, profile_version=2, name="HPSU CAN",
            curve_slope_start=1.0, curve_shift_start=0.0, curve_start_source="user",
        )
        self.config = SunflowConfig(devices=[self.device], house=HouseSettings(rooms=[Room(entity_id=ROOM)]))
        # Sunflow controls (main switch); writing to the heat pump also needs the device's switch
        self.config.control.enabled = True
        self.flow = FlowShadow(HeatPumpStateStore(tmp_path), self.ha, tmp_path)
        self.flow.set_learned("hp", LEARNED)
        self.tracker = HeatingTracker(StateSettings(
            settle_after_bypass=timedelta(0), frozen_after={"hot_water": timedelta(minutes=10)}, deadband=0.5,
            self_limit_after=timedelta(minutes=5),
        ))
        self.room = room
        self.now = NOW
        self.notes: list[str] = []
        self.events: list[dict[str, Any]] = []
        # Sunflow's outside temperature: the flow target is 42 − outside
        self.outside = 12.0

    def reading(self) -> Any:
        hpsu = self.hpsu
        states = {
            "program": {"state": hpsu.program},
            "activity": {"state": "heating" if hpsu.compressor else "standby", "last_changed": hpsu.since.isoformat()},
            "strategy_select": {"state": "weather_dependent"}, "heating_block": {"state": "on" if hpsu.blocked else "off"},
            "error": {"state": "no_error"}, "compressor": {"state": "on" if hpsu.compressor else "off", "last_changed": hpsu.since.isoformat()},
            "heating_limit": {"state": hpsu.heating_limit}, "curve_adaptation": {"state": hpsu.adaptation},
        }
        values = {
            "flow_temperature": round(hpsu.tv, 1), "flow_setpoint": round(hpsu.effective, 1), "max_flow_setpoint": hpsu.max_setpoint,
            "heating_curve_slope": hpsu.slope, "curve_room_setpoint": hpsu.room1, "outside_temperature": hpsu.outside,
            "bypass_valve": 0.0,
        }
        return read(self.profile, self.infos, states, values)

    async def minute(self) -> dict[str, Any]:
        self.hpsu.step(self.now)
        self.ha.now = self.now
        reading = self.reading()
        evaluation = self.tracker.evaluate(reading, self.now, True)
        minute = Minute(at=self.now, reading=reading, evaluation=evaluation, heat_w=None, heat_source=None, outside_c=self.outside,
                        rooms={}, control=SETTINGS, targets=TARGETS)
        states = {ROOM: {"state": str(self.room), "last_updated": self.now.isoformat()}}
        await self.flow.tick(self.config, states, {"hp": (self.device, minute)}, self.now)
        self.notes += [m for _, m, _ in self.flow.notes]
        self.events += [e for _, e in self.flow.source_events]
        self.flow.notes, self.flow.source_events = [], []
        status = self.flow.flow_status("hp")
        assert status is not None
        self.now += MIN
        return status

    def target(self, flow_c: float) -> None:
        """Sunflow's outside temperature for a flow target, at once."""
        self.outside = 42.0 - flow_c
        self.flow._outside.pop("hp", None)

    async def run(self, minutes: int) -> dict[str, Any]:
        status: dict[str, Any] = {}
        for _ in range(minutes):
            status = await self.minute()
        return status

    def writes(self) -> list[tuple[str, Any]]:
        return [(e["reason"], e.get("slope", e.get("value_c"))) for e in self.events if e["kind"] == "write" and e["shadow"] is False]

    def calls(self, entity: str) -> list[float | None]:
        return [value for called, value in self.ha.calls if called == entity]


async def _take_over(plant: Plant, flow_c: float = 30.0, before: int = 3) -> dict[str, Any]:
    plant.target(flow_c)
    await plant.run(before)
    plant.device.flow_active = True
    return await plant.minute()


# What the profile and the entities give


def test_write_targets_and_own_curve_from_the_profile(library: Any) -> None:
    profile = library.profiles[PROFILE]
    entities = {"max_flow_setpoint": MAX_ENTITY, "heating_curve_slope": SLOPE_ENTITY, "curve_room_setpoint": ROOM1_ENTITY, "heating_block": BLOCK_ENTITY}

    targets = write_targets(profile, entities)
    settings = ControlSettings.from_profile(profile, infos(profile))

    assert targets == TARGETS
    assert targets.counted == (MAX_ENTITY, SLOPE_ENTITY, ROOM1_ENTITY)
    slope = targets.slope_call(0.42)
    assert slope is not None and (slope.entity_id, slope.data, slope.storage) == (SLOPE_ENTITY, {"value": 0.42}, "eeprom")
    assert settings.own_curve == ROCON


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param({}, {"program_allowed": True, "heating_limit_c": 23.0, "adaptation": False}, id="heating"),
        pytest.param({"program": "automatic_1"}, {"program_allowed": False}, id="automatic: room setpoints 1-3 and lowering"),
        pytest.param({"heating_limit": "off"}, {"heating_limit_c": None}, id="heating limit off"),
        pytest.param({"adaptation": "on"}, {"adaptation": True}, id="adaptation on"),
    ],
)
def test_reading_of_the_own_curve(tmp_path: Path, library: Any, change: dict[str, str], expected: dict[str, Any]) -> None:
    plant = Plant(tmp_path, library, WeatherHpsu(**change))

    reading = plant.reading()

    assert reading.setpoint_kind == CURVE
    # The set value in the heat pump is the flow setpoint its curve gives
    assert reading.set_value == pytest.approx(ROCON.flow(Parameters(slope=0.5, room_c=22.5), 6.0))
    assert {key: getattr(reading, key) for key in expected} == expected


# Learning only


async def test_learning_only_computes_the_slope_with_the_room_setpoint_it_would_write(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    plant.target(30.0)
    await plant.run(5)

    [event] = [e for e in plant.events if e["kind"] == "write"]
    # Raumsoll 1 is 22.5 °C at the heat pump; Sunflow would write 21 °C and the slope for it
    assert (event["shadow"], event["room_c"], event["slope"]) == (True, 21.0, ROCON.slope(30.0, 21.0, 6.0))
    assert plant.ha.calls == []


# Taking over


async def test_takeover_sets_room_setpoint_and_max_and_writes_the_slope(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    status = await _take_over(plant, 30.0)

    # Raumsoll 1 to the room setpoint, Max T-Vorlauf to the upper limit (underfloor: 40 °C), then the slope that
    # brings the flow target with that room setpoint at the heat pump's outside temperature
    slope = ROCON.slope(30.0, 21.0, 6.0)
    assert plant.calls(ROOM1_ENTITY) == [21.0] and plant.calls(MAX_ENTITY) == [40.0] and plant.calls(SLOPE_ENTITY) == [slope]
    assert [r for r, _ in plant.writes()] == ["curve_room", "curve_limit", "normal"]
    assert status["setpoint"]["mode"] == "active"
    assert any("witterungsgeführt" in n for n in plant.notes)
    assert any(n.startswith("Heizkurve ") and "geschrieben: Vorlauf-Soll der Wärmepumpe 30,0 °C" in n for n in plant.notes)
    await plant.run(3)
    # The heat pump took it over: its flow setpoint is the flow target within half a slope step
    assert plant.hpsu.effective == pytest.approx(30.0, abs=0.1)
    assert plant.flow.adopt_check("hp").state == "adopted"
    # All three count against the budget, in the EEPROM log
    times = EepromGuard(tmp_path, 72)
    assert [len(times.times(e)) for e in (ROOM1_ENTITY, MAX_ENTITY, SLOPE_ENTITY)] == [1, 1, 1]
    assert plant.flow.budget("hp").log.times() == sorted(t for e in TARGETS.counted for t in times.times(e))


async def test_room_setpoint_written_again_only_when_it_changes(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    await _take_over(plant)
    await plant.run(10)
    plant.config.house.climate.setpoint_c = 21.3
    await plant.run(3)

    # On the step of Raumsoll 1 (0.5 K); Max T-Vorlauf stays
    assert plant.calls(ROOM1_ENTITY) == [21.0, 21.5] and plant.calls(MAX_ENTITY) == [40.0]


async def test_the_set_value_follows_the_heat_pumps_outside_temperature_without_writing(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    await _take_over(plant)
    await plant.run(5)
    slopes = len(plant.calls(SLOPE_ENTITY))
    # Its averaged outside temperature falls a little: its flow setpoint rises along its curve
    plant.hpsu.outside = 5.7
    status = await plant.run(2)

    assert status["setpoint"]["written_c"] == pytest.approx(plant.hpsu.effective, abs=0.05)
    assert len(plant.calls(SLOPE_ENTITY)) == slopes
    assert not any(e["kind"] == "foreign_write" for e in plant.events)


# Where Sunflow writes nothing


@pytest.mark.parametrize(
    "stop",
    [pytest.param("mode_off", id="mode_off"), pytest.param("fault", id="fault"), pytest.param("main_switch", id="main_switch")],
)
async def test_room_setpoint_and_upper_limit_are_not_written_while_sunflow_does_not_control(
    tmp_path: Path, library: Any, stop: str,
) -> None:
    plant = Plant(tmp_path, library)
    await _take_over(plant)
    await plant.run(10)
    calls = len(plant.ha.calls)
    if stop == "mode_off":
        plant.config.house.climate.mode = "off"
    elif stop == "fault":
        plant.reading = lambda: replace(Plant.reading(plant), fault=True, error="e9001")
    else:
        plant.config.control.enabled = False
    plant.config.house.climate.setpoint_c = 22.0
    plant.config.house.heating_surface = "radiator"

    await plant.run(10)

    assert plant.ha.calls[calls:] == []


async def test_room_setpoint_changed_by_someone_else_is_written_back_only_with_spacing(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    await _take_over(plant)
    await plant.run(10)
    # Someone else sets Raumsoll 1 again and again
    for _ in range(10):
        plant.hpsu.room1 = 23.0
        await plant.minute()

    # Sunflow answers at most once per minimum spacing (5 min)
    assert plant.calls(ROOM1_ENTITY)[1:] == [21.0, 21.0]


async def test_automatic_program_writes_nothing(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library, WeatherHpsu(program="automatic_1"))
    status = await _take_over(plant)
    await plant.run(5)

    assert plant.ha.calls == []
    assert "program_automatic_1" in status["guard"]["inactive"]


async def test_above_the_heating_limit_nothing_is_written(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library, WeatherHpsu(heating_limit="10", outside=11.5))
    status = await _take_over(plant)

    assert "heating_limit" in status["guard"]["inactive"]
    assert plant.calls(SLOPE_ENTITY) == []
    # Below the limit + 1 K the heat pump keeps it off until the outside temperature is below the limit
    plant.hpsu.outside = 10.5
    assert "heating_limit" in (await plant.minute())["guard"]["inactive"]
    plant.hpsu.outside = 9.5
    assert "heating_limit" not in (await plant.minute())["guard"]["inactive"]


async def test_adaptation_on_is_noted_at_takeover(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library, WeatherHpsu(adaptation="on"))
    await _take_over(plant)

    assert any("Heizkurvenadaption der Wärmepumpe ist an" in n for n in plant.notes)


# Someone else


async def test_foreign_slope_is_noted_and_followed(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    await _take_over(plant)
    await plant.run(5)
    plant.hpsu.slope = 0.9
    status = await plant.minute()

    [event] = [e for e in plant.events if e["kind"] == "foreign_write"]
    assert (event["what"], event["value_c"]) == ("slope", 0.9)
    assert any(n.startswith("Heizkurve von außen geändert: ") for n in plant.notes)
    assert status["setpoint"]["written_reason"] == "foreign"
    assert status["setpoint"]["written_c"] == pytest.approx(ROCON.flow(Parameters(slope=0.9, room_c=21.0), 6.0))


async def test_foreign_max_flow_stays_the_upper_limit_and_shows_as_self_limited(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    await _take_over(plant, 32.0)
    await plant.run(3)
    plant.hpsu.max_setpoint = 29.0
    await plant.run(8)

    # Not written back; the heat pump keeps its flow setpoint below its curve: it limits itself
    assert plant.calls(MAX_ENTITY) == [40.0]
    assert any(e["kind"] == "foreign_write" and "what" not in e for e in plant.events)
    assert plant.tracker.evaluate(plant.reading(), plant.now, True).self_limited


async def test_slope_not_taken_over_is_noted(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    plant.hpsu.lose_writes = True
    await _take_over(plant, 30.0)
    await plant.run(2)

    assert plant.flow.adopt_check("hp").state == MISSING
    assert any(n.startswith("Heizkurve ") and "nicht übernommen" in n for n in plant.notes)
    # Sunflow goes on from the curve the heat pump has
    assert plant.flow.guard("hp").written_c == pytest.approx(plant.reading().set_value)


async def test_adopt_check_limited_by_max_flow(tmp_path: Path, library: Any) -> None:
    plant = Plant(tmp_path, library)
    await _take_over(plant, 30.0)
    # Max T-Vorlauf lowered by someone right after the slope went out
    plant.hpsu.pending = [p for p in plant.hpsu.pending if p[0] != "max_setpoint"]
    plant.hpsu.max_setpoint = 28.0
    await plant.run(2)

    assert plant.flow.adopt_check("hp").state == LIMITED
    assert any("unter dem Wert der Kurve" in n for n in plant.notes)


# The switch


def test_api_allows_switching_on_weather_dependent(tmp_path: Path, library: Any) -> None:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.profiles = library
    app.state.store = ConfigStore(tmp_path / "config", lambda: library.profiles)
    config = app.state.store.load()
    config.devices = [DeviceConfig(id="hp", ha_device_id="x", profile=PROFILE, profile_version=2, name="HPSU")]
    app.state.store.save(config)
    links = SimpleNamespace(usable=lambda device_id: True, status=dict)
    app.state.runner = SimpleNamespace(
        heat_pump=SimpleNamespace(flow=FlowShadow(HeatPumpStateStore(tmp_path)), status=lambda: {"hp": {"strategy": "weather"}}, links=links),
        shadow=None, request_replan=lambda: None,
    )

    answer = TestClient(app).put("/api/v1/heat_pump/hp/writing", json={"active": True})

    assert answer.status_code == 200 and answer.json() == {"active": True}
