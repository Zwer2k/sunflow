"""Flow control: room temperature, correction, flow target, climate entity "Haus" (design/heat_pump.md, 6, 8, 9)."""

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sunflow.api.heat_pump import router
from sunflow.api.house import router as house_router
from sunflow.api.integration import router as integration_router
from sunflow.config.models import ClimateSettings, DeviceConfig, HouseSettings, Room, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.heat_pump.correction import Correction, banded, gains
from sunflow.heat_pump.defaults import HEATING_SURFACES
from sunflow.heat_pump.outside import OutsideForecast, forecast_points
from sunflow.heat_pump.rooms import device_sensors, reported_times, room_temperature
from sunflow.heat_pump.samples import Minute
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore
from sunflow.heat_pump.states import Evaluation, Reading
from sunflow.planning.appliances import Appliances

NOW = datetime(2026, 11, 21, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)
ROOM = "sensor.wohnzimmer"
PROFILE = "daikin_heat_pump_control/rocon"


# Correction (9)


@pytest.mark.parametrize(
    ("inertia", "slope", "kp", "ti"),
    [
        pytest.param(100.0, 0.5, 4.5, 100 / 6, id="underfloor start: time constant a sixth of the inertia"),
        pytest.param(30.0, 1.4, 2.6, 6.0, id="quick house: time constant not below 6 h"),
        pytest.param(300.0, 0.3, 6.0, 300 / 7.3, id="very slow house: Kp at its upper limit"),
        pytest.param(10.0, 0.5, 1.0, 4.0, id="Kp at its lower limit"),
        pytest.param(500.0, 0.0, 6.0, 48.0, id="integral time at its upper limit"),
    ],
)
def test_gains_follow_the_inertia(inertia: float, slope: float, kp: float, ti: float) -> None:
    assert gains(inertia, slope) == pytest.approx((kp, ti))


def test_steady_room_below_setpoint_integrates() -> None:
    """0.5 K below the setpoint for 6 h: Kp / Ti · e · t."""
    correction = Correction()
    for minute in range(6 * 60 + 1):
        correction.step(0.5, NOW + minute * MIN, 4.5, 18.0)

    assert correction.value_k == pytest.approx(4.5 / 18.0 * 0.5 * 6)


def test_no_integral_within_deadband() -> None:
    correction = Correction()
    for minute in range(6 * 60 + 1):
        correction.step(0.05, NOW + minute * MIN, 4.5, 18.0)

    assert correction.value_k == 0.0


def test_held_changes_nothing_not_even_afterwards() -> None:
    """Held for two hours with the room 1 K too cold: dropped, nothing is made up after releasing."""
    correction = Correction()
    correction.step(1.0, NOW, 4.5, 18.0)
    for minute in range(1, 120):
        correction.hold(NOW + minute * MIN)

    correction.step(1.0, NOW + 120 * MIN, 4.5, 18.0)

    assert correction.value_k == pytest.approx(4.5 / 18.0 / 60)


@pytest.mark.parametrize(("error", "limit"), [pytest.param(6.0, 6.0, id="upper"), pytest.param(-6.0, -6.0, id="lower")])
def test_clamped_at_the_limit(error: float, limit: float) -> None:
    correction = Correction(5.9)
    for minute in range(96 * 60):
        correction.step(error, NOW + minute * MIN, 4.5, 18.0)

    assert correction.value_k == limit
    assert Correction(9.0).value_k == 6.0


def test_gap_counts_at_most_30_minutes() -> None:
    """No step for 2 h (e.g. Sunflow not running): the next step counts 30 min."""
    correction = Correction()
    correction.step(1.0, NOW, 4.5, 18.0)

    correction.step(1.0, NOW + timedelta(hours=2), 4.5, 18.0)

    assert correction.value_k == pytest.approx(4.5 / 18.0 * 0.5)


@pytest.mark.parametrize(
    ("error", "block_up", "block_down", "moved"),
    [
        pytest.param(1.0, True, False, False, id="up at a limit"),
        pytest.param(-1.0, True, False, True, id="down away from the upper limit"),
        pytest.param(-1.0, False, True, False, id="down at a limit or held by the protection"),
        pytest.param(1.0, False, True, True, id="up away from the lower limit"),
    ],
)
def test_no_step_towards_a_limit(error: float, block_up: bool, block_down: bool, moved: bool) -> None:
    correction = Correction()
    correction.step(error, NOW, 4.5, 18.0)

    assert correction.step(error, NOW + 30 * MIN, 4.5, 18.0, block_up=block_up, block_down=block_down) is moved


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        pytest.param(0.5, 10.0 + 2.0, id="below the setpoint: as asked"),
        pytest.param(-0.2, 10.0 - 0.8, id="up to the deadband above: as asked"),
        pytest.param(-0.35, (9.2 + 2.0) / 2, id="halfway to the block: halfway to the lowest set value"),
        pytest.param(-0.5, 2.0, id="where the block is set: the lowest set value"),
        pytest.param(-1.0, 2.0, id="further above: the lowest set value"),
    ],
)
def test_band_above_the_setpoint(error: float, expected: float) -> None:
    """Hold curve plus integral part 10 K, Kp 4, the lowest set value 2 K above the room setpoint."""
    assert banded(10.0 + 4.0 * error, error, 10.0, 4.0, 2.0) == pytest.approx(expected)


def test_band_never_asks_for_more_than_the_correction() -> None:
    """A lowest set value above what is asked for anyway changes nothing."""
    assert banded(1.0, -0.4, 2.6, 4.0, 5.0) == 1.0


# Outside temperature for the control (7)


def _forecast(*values: float, start: datetime = NOW) -> list[dict[str, Any]]:
    return [{"datetime": (start + timedelta(hours=i)).isoformat(), "temperature": v} for i, v in enumerate(values)]


class Weather:
    """Home Assistant as far as the forecast goes."""

    def __init__(self, forecast: list[dict[str, Any]]) -> None:
        self.forecast = forecast
        self.calls = 0
        self.fail = False

    async def get_state(self, entity_id: str) -> dict[str, Any] | None:
        return None

    async def call_service(self, domain: str, service: str, data: dict[str, Any] | None = None,
                           target: dict[str, Any] | None = None, return_response: bool = False) -> dict[str, Any]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("no forecast")
        assert (domain, service, data, return_response) == ("weather", "get_forecasts", {"type": "hourly"}, True)
        return {"response": {(target or {})["entity_id"]: {"forecast": self.forecast}}}


@pytest.mark.parametrize(
    ("after", "hours", "expected"),
    [
        pytest.param(timedelta(0), 3.0, -3.0, id="three hours ahead"),
        pytest.param(timedelta(minutes=30), 1.0, -1.0, id="between the hours in a straight line"),
        pytest.param(timedelta(0), 5.0, -5.0, id="at most 5 K"),
        pytest.param(timedelta(hours=6), 3.0, None, id="does not reach that far"),
        pytest.param(timedelta(hours=7), 1.0, None, id="too old"),
    ],
)
async def test_expected_change_of_the_outside_temperature(after: timedelta, hours: float, expected: float | None) -> None:
    forecast = OutsideForecast()
    await forecast.refresh(Weather(_forecast(5.0, 4.0, 3.0, 2.0, 0.0, -3.0, -4.0, -5.0, -6.0)), "weather.home", NOW)

    assert forecast.change(NOW + after, hours) == (pytest.approx(expected) if expected is not None else None)


async def test_before_the_first_hour_of_the_forecast_that_hours_value() -> None:
    forecast = OutsideForecast()
    await forecast.refresh(Weather(_forecast(5.0, 3.0, 1.0, start=NOW + timedelta(minutes=30))), "weather.home", NOW)

    assert (forecast.at(NOW), forecast.change(NOW, 1.0)) == (5.0, pytest.approx(-1.0))


async def test_forecast_read_every_half_hour_and_kept_when_it_fails() -> None:
    weather = Weather(_forecast(5.0, 4.0, 3.0, 2.0))
    forecast = OutsideForecast()
    await forecast.refresh(weather, "weather.home", NOW)
    await forecast.refresh(weather, "weather.home", NOW + 29 * MIN)
    weather.fail = True
    await forecast.refresh(weather, "weather.home", NOW + 30 * MIN)

    assert weather.calls == 2
    assert (forecast.change(NOW + 30 * MIN, 1.0), forecast.fetched_at) == (pytest.approx(-1.0), NOW)
    # Another weather entity: the old forecast no longer counts
    await forecast.refresh(weather, "weather.other", NOW + 31 * MIN)
    assert (forecast.points, forecast.change(NOW + 31 * MIN, 1.0)) == ([], None)
    await forecast.refresh(weather, None, NOW + 32 * MIN)
    assert weather.calls == 3


def test_forecast_entries_that_cannot_be_read_are_left_out() -> None:
    items = [*_forecast(5.0, 4.0), {"datetime": "soon", "temperature": 1.0}, {"temperature": 2.0}, {"datetime": NOW.isoformat()}, "x"]

    assert forecast_points(items) == [(NOW, 5.0), (NOW + timedelta(hours=1), 4.0)]
    assert forecast_points(None) == []


# Room temperature (6)


def _state(value: str, updated: datetime | None = None) -> dict[str, Any]:
    return {"state": value, "attributes": {"unit_of_measurement": "°C"}, "last_updated": (updated or NOW - timedelta(hours=5)).isoformat()}


def test_room_temperature_weighted_without_stale_and_missing() -> None:
    rooms = [Room(entity_id="sensor.a", weight=2), Room(entity_id="sensor.b"), Room(entity_id="sensor.c"), Room(entity_id="sensor.d")]
    states = {"sensor.a": _state("21.0"), "sensor.b": _state("24.0"), "sensor.c": _state("30.0"), "sensor.d": _state("unavailable")}
    reported = {"sensor.a": NOW - timedelta(minutes=10), "sensor.b": None, "sensor.c": NOW - timedelta(hours=3)}

    room = room_temperature(rooms, states, reported, NOW)

    # Steady room still reporting counts (last_updated old), without last_reported it counts
    assert room.value_c == pytest.approx(22.0)
    assert (room.used, room.stale, room.missing) == (("sensor.a", "sensor.b"), ("sensor.c",), ("sensor.d",))


def test_all_rooms_stale_gives_no_room_temperature() -> None:
    room = room_temperature([Room(entity_id="sensor.a")], {"sensor.a": _state("21.0")}, {"sensor.a": NOW - timedelta(hours=3)}, NOW)

    assert room.value_c is None


class Reader:
    """get_state of HAClient: last_reported per sensor; a failure for one."""

    def __init__(self, reported: dict[str, datetime | None], failing: set[str] = frozenset()) -> None:
        self.reported, self.failing, self.calls = reported, failing, 0

    async def get_state(self, entity_id: str) -> dict[str, Any] | None:
        self.calls += 1
        if entity_id in self.failing:
            raise OSError("timeout")
        at = self.reported.get(entity_id)
        return {"entity_id": entity_id, "state": "21.0"} | ({"last_reported": at.isoformat()} if at else {})


async def test_reported_times_failed_request_means_no_check() -> None:
    reader = Reader({"sensor.a": NOW, "sensor.b": NOW}, failing={"sensor.b"})

    assert await reported_times(reader, ["sensor.a", "sensor.b", "sensor.c"]) == {"sensor.a": NOW, "sensor.b": None, "sensor.c": None}


REGISTRY = [
    {"entity_id": "sensor.kian_temperature", "device_id": "kian"},
    {"entity_id": "sensor.kian_humidity", "device_id": "kian"},
    {"entity_id": "sensor.kian_battery", "device_id": "kian"},
    {"entity_id": "sensor.kian_linkquality", "device_id": "kian", "disabled_by": "integration"},
    {"entity_id": "number.kian_temperature_calibration", "device_id": "kian"},
    {"entity_id": "sensor.other_humidity", "device_id": "other"},
    {"entity_id": "sensor.template_room"},
]


def test_device_sensors_are_the_other_enabled_sensors_of_the_device() -> None:
    siblings = device_sensors(REGISTRY, ["sensor.kian_temperature", "sensor.template_room", "sensor.unknown"])

    assert siblings == {
        "sensor.kian_temperature": ["sensor.kian_battery", "sensor.kian_humidity"],
        "sensor.template_room": [],
        "sensor.unknown": [],
    }


async def test_a_steady_temperature_counts_while_its_device_reports() -> None:
    """MQTT (Zigbee2MQTT) does not write an unchanged temperature again: its last_reported stands still while
    the humidity of the same device keeps reporting; the latest of the device counts (6)."""
    reader = Reader({"sensor.kian_temperature": NOW - timedelta(hours=3), "sensor.kian_humidity": NOW - timedelta(minutes=5),
                     "sensor.kian_battery": NOW - timedelta(hours=5)}, failing={"sensor.kian_battery"})
    siblings = device_sensors(REGISTRY, ["sensor.kian_temperature"])

    reported = await reported_times(reader, ["sensor.kian_temperature"], siblings)
    room = room_temperature([Room(entity_id="sensor.kian_temperature")], {"sensor.kian_temperature": _state("22.4")}, reported, NOW)

    assert reported == {"sensor.kian_temperature": NOW - timedelta(minutes=5)}
    assert room.value_c == 22.4 and room.stale == ()
    # The whole device silent: stale as before
    silent = Reader({"sensor.kian_temperature": NOW - timedelta(hours=3), "sensor.kian_humidity": NOW - timedelta(hours=3)})
    reported = await reported_times(silent, ["sensor.kian_temperature"], siblings)
    assert room_temperature([Room(entity_id="sensor.kian_temperature")], {"sensor.kian_temperature": _state("22.4")}, reported, NOW).stale == ("sensor.kian_temperature",)


async def test_flow_shadow_reads_the_device_sensors_from_the_registry(tmp_path: Path) -> None:
    class RegistryReader(Reader):
        async def get_entity_registry(self) -> list[dict[str, Any]]:
            return [{"entity_id": ROOM, "device_id": "room"}, {"entity_id": "sensor.room_humidity", "device_id": "room"}]

    reader = RegistryReader({ROOM: NOW - timedelta(hours=3), "sensor.room_humidity": NOW - timedelta(minutes=1)})
    house = House(tmp_path, reader)
    await house.tick(NOW)

    assert house.shadow.room is not None and house.shadow.room.used == (ROOM,)
    assert house.shadow.house_status(house.config)["rooms_stale"] == []


# Control: curve, correction and flow target (8, 9)


def _minute(at: datetime, setpoint: float | None = 31.0, valid: bool = True, strategy: str = "fixed", frozen: tuple[str, ...] = ()) -> Minute:
    reading = Reading(program="heating", activity="heating" if valid else "hot_water", strategy=strategy, values={"flow_setpoint": setpoint})
    evaluation = Evaluation(valid=valid, frozen=frozen if not valid else ())
    return Minute(at=at, reading=reading, evaluation=evaluation, heat_w=None, heat_source=None, outside_c=5.0, rooms={})


class House:
    """One heat pump, one room and the shadow control over minutes."""

    def __init__(self, tmp_path: Path, reader: Any = None) -> None:
        self.tmp_path = tmp_path
        self.device = DeviceConfig(id="hp", ha_device_id="dev", profile=PROFILE, profile_version=2, name="HPSU CAN")
        self.config = SunflowConfig(devices=[self.device], house=HouseSettings(rooms=[Room(entity_id=ROOM)]))
        self.room = "21.0"
        self.reader = reader
        self.shadow = self.restart()

    def restart(self) -> FlowShadow:
        self.shadow = FlowShadow(HeatPumpStateStore(self.tmp_path), self.reader)
        return self.shadow

    async def tick(self, at: datetime, minute: Minute | None | str = "default") -> None:
        sample = _minute(at) if minute == "default" else minute
        states = {ROOM: _state(self.room)} if self.room is not None else {}
        await self.shadow.tick(self.config, states, {"hp": (self.device, sample)}, at)

    def flow(self) -> dict[str, Any]:
        return self.shadow.flow_status("hp")


# Start values of an underfloor house: slope 0.6, inertia 100 h → Kp 4.4, integral time 100 / 6 h
KP, TI = 4.4, 100 / 6


async def test_flow_target_from_the_curve_also_during_hot_water(tmp_path: Path) -> None:
    """21 + 0.6·(21 − 5) = 30.6 (underfloor start slope); hot water does not hold the integral part."""
    house = House(tmp_path)
    await house.tick(NOW)
    await house.tick(NOW + MIN, _minute(NOW + MIN, 48.0, valid=False, frozen=("activity_hot_water", "bypass")))

    flow = house.flow()

    assert (flow["curve_c"], flow["correction_k"], flow["target_c"], flow["shadow"]) == (30.6, 0.0, 30.6, True)
    assert flow["frozen"] == []
    assert flow["parameters"] == {"kp": 4.4, "ti_h": 16.7, "deadband_k": 0.05, "limit_k": 6.0}


async def test_a_cold_room_raises_the_flow_target_at_once_and_more_over_time(tmp_path: Path) -> None:
    house = House(tmp_path)
    house.room = "20.5"
    await house.tick(NOW)
    first = house.flow()
    for minute in range(1, 6 * 60 + 1):
        await house.tick(NOW + minute * MIN)
    later = house.flow()

    assert (first["proportional_k"], first["integral_k"], first["target_c"]) == (pytest.approx(KP * 0.5), 0.0, pytest.approx(30.6 + KP * 0.5))
    assert later["integral_k"] == pytest.approx(KP / TI * 0.5 * 6, abs=1e-3)
    assert later["correction_k"] == pytest.approx(later["integral_k"] + KP * 0.5, abs=1e-3)
    assert later["target_c"] == pytest.approx(30.6 + later["correction_k"], abs=0.01)


@pytest.mark.parametrize(
    ("room", "target"),
    [
        pytest.param("21.2", 30.6 - KP * 0.2, id="a little too warm: as the correction asks"),
        pytest.param("21.35", (30.6 - KP * 0.2 + 25.0) / 2, id="halfway to the block"),
        pytest.param("21.5", 25.0, id="where the block is set: the lowest set value"),
    ],
)
async def test_above_the_setpoint_the_whole_range_is_used(tmp_path: Path, room: str, target: float) -> None:
    house = House(tmp_path)
    house.room = room
    await house.tick(NOW)

    assert house.flow()["target_c"] == pytest.approx(target)


async def test_room_temperature_for_the_control_is_its_mean_over_15_minutes(tmp_path: Path) -> None:
    house = House(tmp_path)
    for minute, room in enumerate(["21.0"] * 10 + ["20.7"] * 5):
        house.room = room
        await house.tick(NOW + minute * MIN)
    mixed = house.flow()["room_c"]
    for minute in range(15, 25):
        await house.tick(NOW + minute * MIN)

    assert (mixed, house.flow()["room_c"]) == (20.9, 20.7)


async def test_integral_part_survives_a_restart_a_setpoint_change_holds_nothing(tmp_path: Path) -> None:
    house = House(tmp_path)
    house.room = "20.5"
    for minute in range(6 * 60 + 1):
        await house.tick(NOW + minute * MIN)
    before = house.flow()["integral_k"]
    house.config.house.climate.setpoint_c = 22.0
    await house.tick(NOW + 361 * MIN)

    house.restart()
    house.config.house.climate.setpoint_c = 22.0
    await house.tick(NOW + 362 * MIN, _minute(NOW + 362 * MIN, valid=False, frozen=("blocked",)))

    flow = house.flow()
    assert before == pytest.approx(KP / TI * 0.5 * 6, abs=1e-3)
    # A setpoint change does not hold the integral part, but the kelvin the room now has to rise is planned
    assert flow["integral_k"] == pytest.approx(before + KP / TI * 0.5 / 60, abs=1e-3)
    assert flow["frozen"] == ["blocked"]
    stored = json.loads((tmp_path / "heat_pump_state.json").read_text())
    assert stored["devices"]["hp"]["correction"] == pytest.approx(flow["integral_k"], abs=1e-3)


@pytest.mark.parametrize(
    ("frozen", "held"),
    [
        pytest.param(("activity_hot_water", "bypass"), [], id="hot water"),
        pytest.param(("activity_defrost",), [], id="defrost"),
        pytest.param(("after_defrost", "bypass_settling"), [], id="after-run"),
        pytest.param(("activity_idle",), [], id="compressor pause"),
        pytest.param(("activity_idle", "blocked"), ["blocked"], id="block"),
        pytest.param(("program_summer",), ["program_summer"], id="program not heating"),
        pytest.param(("fault",), ["fault"], id="fault"),
        pytest.param(("unusable",), ["unusable"], id="device not usable"),
    ],
)
async def test_what_holds_the_integral_part(tmp_path: Path, frozen: tuple[str, ...], held: list[str]) -> None:
    house = House(tmp_path)
    house.room = "20.0"
    await house.tick(NOW)
    for minute in range(1, 61):
        await house.tick(NOW + minute * MIN, _minute(NOW + minute * MIN, valid=False, frozen=frozen))

    flow = house.flow()
    assert flow["frozen"] == held
    assert (flow["integral_k"] == 0.0) is bool(held)


async def test_mode_off_holds_the_integral_part(tmp_path: Path) -> None:
    house = House(tmp_path)
    house.room = "20.0"
    house.config.house.climate.mode = "off"
    for minute in range(61):
        await house.tick(NOW + minute * MIN)

    assert (house.flow()["frozen"], house.flow()["integral_k"]) == (["mode_off"], 0.0)


@pytest.mark.parametrize(
    ("back", "integral"),
    [
        pytest.param("20.1", KP / TI * 0.9 * 31 / 60, id="back with another value: counts at once"),
        pytest.param("20.0", 0.0, id="back with the value it had: not measured, does not count (6)"),
    ],
)
async def test_rooms_missing_holds_and_nothing_is_made_up(tmp_path: Path, back: str, integral: float) -> None:
    house = House(tmp_path)
    house.room = "20.0"
    await house.tick(NOW)
    house.room = "unavailable"
    for minute in range(1, 121):
        await house.tick(NOW + minute * MIN)
    missing = house.flow()

    house.room = back
    for minute in range(121, 152):
        await house.tick(NOW + minute * MIN)

    assert (missing["frozen"], missing["room_c"], missing["proportional_k"]) == (["rooms_missing"], None, 0.0)
    # Back after 2 h: 31 minutes
    assert house.flow()["integral_k"] == pytest.approx(integral, abs=1e-3)


async def test_outside_for_the_control_adds_what_the_forecast_expects(tmp_path: Path) -> None:
    """Underfloor looks 3 h ahead: 2 K colder then, so the curve is asked at 3 °C instead of the measured 5 °C."""
    weather = Weather(_forecast(6.0, 5.5, 5.0, 4.0, 3.0))
    house = House(tmp_path, weather)
    house.config.optimizer.weather_entity = "weather.home"
    await house.tick(NOW)

    flow = house.flow()
    assert (flow["outside_measured_c"], flow["outside_c"], flow["curve_c"]) == (5.0, 3.0, pytest.approx(21 + 0.6 * 18))
    assert flow["forecast"] == {"entity_id": "weather.home", "fetched_at": NOW.isoformat(), "ahead_h": 3.0, "change_k": -2.0}


async def test_without_a_forecast_the_measured_outside_temperature(tmp_path: Path) -> None:
    weather = Weather([])
    weather.fail = True
    house = House(tmp_path, weather)
    await house.tick(NOW, _minute(NOW))

    flow = house.flow()
    assert (flow["outside_c"], flow["forecast"]["change_k"], flow["forecast"]["entity_id"]) == (5.0, None, None)


async def test_stale_rooms_read_by_last_reported_freeze(tmp_path: Path) -> None:
    reader = Reader({ROOM: NOW - timedelta(hours=3)})
    house = House(tmp_path, reader)

    await house.tick(NOW)

    assert house.flow()["frozen"] == ["rooms_missing"]
    assert house.shadow.house_status()["rooms_stale"] == [ROOM]
    # Read again only after 30 min or when a room changed
    await house.tick(NOW + MIN)
    assert reader.calls == 1
    house.room = "21.2"
    await house.tick(NOW + 2 * MIN)
    assert reader.calls == 2


async def test_strategy_change_keeps_the_integral_part(tmp_path: Path) -> None:
    """One integral part for every heating circuit function: it describes the house (9)."""
    house = House(tmp_path)
    house.room = "20.0"
    for minute in range(61):
        await house.tick(NOW + minute * MIN)
    fixed = house.flow()["integral_k"]
    await house.tick(NOW + 61 * MIN, _minute(NOW + 61 * MIN, strategy="weather"))

    assert fixed > 0.2
    assert (house.flow()["integral_k"], house.flow()["strategy"]) == (pytest.approx(fixed), "weather")


# Gains per heating surface type before anything is learned (9)


@pytest.mark.parametrize(
    ("surface", "kp", "ti"),
    [pytest.param("underfloor", 4.4, 16.7, id="underfloor"), pytest.param("mixed", 4.0, 10.0, id="mixed"), pytest.param("radiator", 2.6, 6.0, id="radiator")],
)
async def test_gains_of_the_heating_surface_type_before_anything_is_learned(tmp_path: Path, surface: str, kp: float, ti: float) -> None:
    house = House(tmp_path)
    house.config.house.heating_surface = surface
    await house.tick(NOW)

    assert set(HEATING_SURFACES) == {"underfloor", "mixed", "radiator"}
    assert (house.flow()["parameters"]["kp"], house.flow()["parameters"]["ti_h"]) == (kp, ti)


async def test_changing_the_heating_surface_does_not_jump_the_integral_part(tmp_path: Path) -> None:
    house = House(tmp_path)
    house.room = "20.5"
    for minute in range(3 * 60 + 1):
        await house.tick(NOW + minute * MIN)
    before = house.flow()["integral_k"]

    house.config.house.heating_surface = "radiator"
    await house.tick(NOW + 181 * MIN)

    assert house.flow()["integral_k"] == pytest.approx(before + 2.6 / 6.0 * 0.5 / 60, abs=1e-3)
    assert house.flow()["parameters"]["ti_h"] == 6.0


# Climate entity "Haus" (6) and the room setpoint in the configuration


def _api(tmp_path: Path, library: Any, config: SunflowConfig | None = None) -> tuple[TestClient, ConfigStore]:
    app = FastAPI()
    for r in (router, house_router, integration_router):
        app.include_router(r, prefix="/api/v1")
    app.state.profiles = library
    app.state.store = ConfigStore(tmp_path, lambda: library.profiles)
    app.state.store.save(config or SunflowConfig(house=HouseSettings(rooms=[Room(entity_id=ROOM)])))
    app.state.runner = SimpleNamespace(
        heat_pump=None, latest=None, appliances=Appliances(None, dict), fresh_sample=lambda now: None, status=SimpleNamespace(last_plan=None, last_error=None),
        relearn_house=lambda: None, request_replan=lambda: None,
    )
    return TestClient(app), app.state.store


def test_setpoint_stored_to_a_tenth_and_survives_a_restart(tmp_path: Path, library: Any) -> None:
    client, _ = _api(tmp_path, library)

    answer = client.put("/api/v1/house/climate", json={"setpoint_c": 21.3}).json()
    client.put("/api/v1/house/climate", json={"mode": "off"})
    client.put("/api/v1/house/climate", json={"setpoint_c": 21.26})

    assert answer == {"setpoint_c": 21.3, "mode": "heat", "preheat_k": 1.0, "lower_k": 0.0, "plan_model": "auto"}
    # A new store reads the file as after a restart
    climate = ConfigStore(tmp_path).load().house.climate
    assert (climate.setpoint_c, climate.mode) == (21.3, "off")


@pytest.mark.parametrize("value", [pytest.param(17.5, id="too_low"), pytest.param(27.5, id="too_high")])
def test_setpoint_outside_the_range_refused(tmp_path: Path, library: Any, value: float) -> None:
    client, store = _api(tmp_path, library)

    assert client.put("/api/v1/house/climate", json={"setpoint_c": value}).status_code == 422
    assert store.load().house.climate.setpoint_c == 21.0


def test_saving_the_rooms_keeps_the_setpoint(tmp_path: Path, library: Any) -> None:
    client, store = _api(tmp_path, library)
    client.put("/api/v1/house/climate", json={"setpoint_c": 22.5})

    client.put("/api/v1/config/house", json={"rooms": [{"entity_id": ROOM, "weight": 2}], "climate": {"setpoint_c": 20.0}})

    assert store.load().house.climate.setpoint_c == 22.5
    assert store.load().house.rooms[0].weight == 2


def test_integration_state_has_the_house(tmp_path: Path, library: Any) -> None:
    client, _ = _api(tmp_path, library)

    house = client.get("/api/v1/integration/state").json()["house"]

    assert {k: house[k] for k in ("setpoint_c", "mode", "min_c", "max_c", "step_c", "shadow")} == {
        "setpoint_c": 21.0, "mode": "heat", "min_c": 18.0, "max_c": 27.0, "step_c": 0.1, "shadow": True,
    }


def test_no_house_without_rooms_and_heat_pump(tmp_path: Path, library: Any) -> None:
    client, _ = _api(tmp_path, library, SunflowConfig())

    assert client.get("/api/v1/integration/state").json()["house"] is None


def test_climate_model_rounds_and_refuses() -> None:
    assert ClimateSettings(setpoint_c=21.26).setpoint_c == 21.3
    with pytest.raises(ValueError):
        ClimateSettings(setpoint_c=17.9)


# Margin of the planning (6, 14)


def test_margin_stored_to_a_tenth_with_the_setpoint(tmp_path: Path, library: Any) -> None:
    client, _ = _api(tmp_path, library)

    answer = client.put("/api/v1/house/climate", json={"preheat_k": 1.54, "lower_k": 0.5}).json()
    client.put("/api/v1/house/climate", json={"setpoint_c": 20.0})

    assert answer == {"setpoint_c": 21.0, "mode": "heat", "preheat_k": 1.5, "lower_k": 0.5, "plan_model": "auto"}
    climate = ConfigStore(tmp_path).load().house.climate
    assert (climate.setpoint_c, climate.preheat_k, climate.lower_k) == (20.0, 1.5, 0.5)


@pytest.mark.parametrize("body", [pytest.param({"preheat_k": -0.1}, id="preheat_negative"), pytest.param({"preheat_k": 3.1}, id="preheat_too_high"), pytest.param({"lower_k": 3.5}, id="lower_too_high"), pytest.param({"lower_k": "x"}, id="lower_text")])
def test_margin_outside_the_range_refused(tmp_path: Path, library: Any, body: dict[str, Any]) -> None:
    client, store = _api(tmp_path, library)

    assert client.put("/api/v1/house/climate", json=body).status_code == 422
    climate = store.load().house.climate
    assert (climate.preheat_k, climate.lower_k) == (1.0, 0.0)


@pytest.mark.parametrize(("stored", "expected"), [
    pytest.param({}, (1.0, 0.0), id="missing"),
    pytest.param({"preheat_k": 2.0, "lower_k": 1.0}, (2.0, 1.0), id="stored"),
    pytest.param({"preheat_k": 9, "lower_k": -1}, (1.0, 0.0), id="out_of_range"),
    pytest.param({"preheat_k": "warm", "lower_k": None}, (1.0, 0.0), id="unreadable"),
    pytest.param({"preheat_k": True, "lower_k": 0.26}, (1.0, 0.3), id="bool_and_rounded"),
])
def test_margin_without_migration(tmp_path: Path, stored: dict[str, Any], expected: tuple[float, float]) -> None:
    # Missing or broken values (older or newer version, edited by hand) load as the start values, no error
    (tmp_path / "config.json").write_text(json.dumps({
        "version": 6, "house": {"rooms": [{"entity_id": ROOM}], "climate": {"setpoint_c": 21.5, **stored}},
    }))

    climate = ConfigStore(tmp_path).load().house.climate

    assert (climate.preheat_k, climate.lower_k) == expected
    assert climate.setpoint_c == 21.5


def test_status_has_the_margin(tmp_path: Path, library: Any) -> None:
    client, _ = _api(tmp_path, library)
    client.put("/api/v1/house/climate", json={"preheat_k": 0.5})

    house = client.get("/api/v1/integration/state").json()["house"]

    assert {k: house[k] for k in ("preheat_k", "lower_k", "margin_max_k", "margin_step_k")} == {
        "preheat_k": 0.5, "lower_k": 0.0, "margin_max_k": 3.0, "margin_step_k": 0.1,
    }


# Migration 5 -> 6


@pytest.mark.parametrize(("comfort", "expected"), [pytest.param(20.5, 20.5, id="taken_over"), pytest.param(16, 21.0, id="too_low"), pytest.param("warm", 21.0, id="text"), pytest.param(None, 21.0, id="none"), pytest.param(True, 21.0, id="bool")])
def test_setpoint_from_comfort_minimum(tmp_path: Path, comfort: Any, expected: float) -> None:
    house = {"rooms": [{"entity_id": ROOM, "weight": 1, "reference": True}], "comfort_max": 23.0, "night_min": 18.0,
             "night_start": "22:00", "night_end": "06:00", "reference": ROOM}
    if comfort is not None:
        house["comfort_min"] = comfort
    stored = {"version": 5, "house": house}
    (tmp_path / "config.json").write_text(json.dumps(stored))

    config = ConfigStore(tmp_path).load()

    assert config.house.climate.setpoint_c == expected
    saved = json.loads((tmp_path / "config.json").read_text())
    assert saved["version"] == 11
    # The former fields stay for older versions
    assert {k: saved["house"][k] for k in house if k != "rooms"} == {k: v for k, v in house.items() if k != "rooms"}
    assert saved["house"]["rooms"][0]["reference"] is True
    assert json.loads((tmp_path / "config.v5.json").read_text()) == stored
    # A second load changes nothing
    before = (tmp_path / "config.json").read_text()
    ConfigStore(tmp_path).load()
    assert (tmp_path / "config.json").read_text() == before


def test_rest_url_next_to_the_websocket() -> None:
    from sunflow.ha.client import HAClient  # noqa: PLC0415

    assert HAClient("ws://supervisor/core/websocket", "t").rest_url == "http://supervisor/core/api"
    assert HAClient("wss://ha.local:8123/api/websocket", "t").rest_url == "https://ha.local:8123/api"


async def test_recorder_feeds_the_shadow_control(tmp_path: Path, library: Any) -> None:
    """The recorder's minutes drive the control; its status shows curve, correction and target."""
    from test_heat_pump_samples import Pump  # noqa: PLC0415

    pump = Pump(tmp_path, library)
    pump.recorder.flow = FlowShadow(HeatPumpStateStore(tmp_path))
    try:
        await pump.minutes(NOW, 2)
        status = pump.recorder.status()["hp"]
    finally:
        pump.store.close()

    # Outside 5 °C, room setpoint 21 °C (default), the test node's own slope "1": 21 + 1·16
    assert (status["flow"]["outside_c"], status["flow"]["curve_c"]) == (5.0, 37.0)
    assert (status["flow"]["correction_k"], status["flow"]["target_c"], status["flow"]["frozen"]) == (0.0, 37.0, [])
    assert pump.recorder.flow.house_status()["room_c"] == 21.0
