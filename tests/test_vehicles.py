"""Tests for recognizing the vehicle at a wallbox."""

from types import SimpleNamespace

import pytest
from sunflow.config.models import (
    ChargingCard,
    ChargingProfile,
    DeviceConfig,
    SunflowConfig,
    Vehicle,
    VehicleDetection,
)
from sunflow.planning.vehicles import recognize, scanned_card

FIAT = Vehicle(id="fiat", name="Fiat 500e", capacity_wh=37500, plugged_entity="binary_sensor.fiat_plugged")
TESLA = Vehicle(id="tesla", name="Model 3", capacity_wh=60000, plugged_entity="binary_sensor.tesla_plugged")
# The card belongs to the vehicle at this wallbox, not to the vehicle itself
CARDS = {"fiat": 1, "tesla": 2}


def _config(vehicles: list[Vehicle], detection: VehicleDetection | None = None, chosen: str | None = None) -> SunflowConfig:
    wallbox = DeviceConfig(id="wb", ha_device_id="w", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")
    return SunflowConfig(
        devices=[wallbox],
        vehicles=vehicles,
        charging=[ChargingProfile(vehicle_id=v.id, wallbox_id="wb", cards=[ChargingCard(number=CARDS[v.id])]) for v in vehicles],
        vehicle_detection={"wb": detection} if detection else {},
        selected_vehicles={"wb": chosen} if chosen else {},
    )


def _roles(transaction: str = "none") -> dict:
    return {"transaction": SimpleNamespace(raw_state=transaction)}


@pytest.mark.parametrize(
    ("config", "transaction", "states", "expected"),
    [
        pytest.param(_config([FIAT, TESLA]), "card_1", {}, ("tesla", "card"), id="card"),
        pytest.param(_config([FIAT, TESLA], chosen="fiat"), "none", {}, ("fiat", "manual"), id="manual"),
        pytest.param(_config([FIAT, TESLA]), "none", {"binary_sensor.tesla_plugged": {"state": "on"}}, ("tesla", "sensor"), id="sensor"),
        pytest.param(_config([FIAT]), "none", {}, ("fiat", "single"), id="single"),
        pytest.param(_config([FIAT, TESLA]), "none", {}, (None, None), id="unknown"),
        # A card scanned that belongs to nobody here: a foreign car, even with one assigned vehicle
        pytest.param(_config([FIAT]), "card_5", {}, (None, None), id="foreign-card"),
        pytest.param(_config([FIAT], VehicleDetection(single=False)), "none", {}, (None, None), id="single-off"),
        # Card wins over a stale choice in the app
        pytest.param(_config([FIAT, TESLA], chosen="fiat"), "card_1", {}, ("tesla", "card"), id="card-before-choice"),
    ],
)
def test_recognize(config: SunflowConfig, transaction: str, states: dict, expected: tuple) -> None:
    """Card, choice in the app, the car's sensor and the only vehicle, in this order."""
    found = recognize(config, config.devices[0], _roles(transaction), states)

    assert (found.vehicle.id if found.vehicle else None, found.method) == expected


def test_scanned_card() -> None:
    """The go-e counts cards from 0."""
    assert scanned_card("card_0") == 1
    assert scanned_card("without_card") is None
    assert scanned_card(None) is None


@pytest.mark.parametrize(
    ("plugged", "energies", "reason", "level"),
    [
        # 40 % of 37.5 kWh at 90 % charging efficiency
        pytest.param("on", [pytest.approx(0.4 * 37500 / 0.9)], None, 40.0, id="plugged-in"),
        # Nothing planned, usage not learned: its SoC stays in the chart
        pytest.param("off", [], "Fahrzeug nicht angesteckt", 40.0, id="unplugged-shows-soc"),
    ],
)
def test_flex_loads_plan_the_recognized_vehicle(
    library, plugged: str, energies: list, reason: str | None, level: float
) -> None:
    """A go-e wallbox with an assigned car: SoC and target from the car and its charging profile, planned when plugged in."""
    from datetime import UTC, datetime, timedelta
    from zoneinfo import ZoneInfo

    from sunflow.config.models import FlexSettings
    from sunflow.devices.discovery import Snapshot
    from sunflow.devices.site import device_parameters
    from sunflow.planning.plan import expected_levels, flex_loads

    entities = [
        {"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"},
        {"entity_id": "sensor.goe_power", "unique_id": "123456-sensor-nrg-11", "device_id": "goe"},
        {"entity_id": "select.goe_frc", "unique_id": "123456-select-frc-frc", "device_id": "goe"},
        {"entity_id": "number.goe_amp", "unique_id": "123456-number-amp-0", "device_id": "goe"},
        {"entity_id": "number.goe_ama", "unique_id": "123456-number-ama-0", "device_id": "goe"},
    ]
    states = {
        "binary_sensor.goe_car": {"state": plugged, "attributes": {}},
        "sensor.goe_power": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
        "sensor.fiat_soc": {"state": "40", "attributes": {"unit_of_measurement": "%"}},
        # A 22 kW go-e
        "number.goe_ama": {"state": "32", "attributes": {"unit_of_measurement": "A"}},
    }
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=entities, states=states, energy_prefs=None)
    wallbox = DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")
    fiat = Vehicle(
        id="fiat", name="Fiat", capacity_wh=37500, charge_efficiency_pct=90, soc_entity="sensor.fiat_soc",
        max_power_1p_w=7400, max_power_3p_w=11000,
    )
    config = SunflowConfig(
        devices=[wallbox],
        vehicles=[fiat],
        charging=[ChargingProfile(vehicle_id="fiat", wallbox_id="wb", flex=FlexSettings(target=80))],
    )
    start = datetime(2026, 10, 30, 12, tzinfo=UTC)

    loads, infos, _, _ = flex_loads(config, library.profiles, snapshot, [start + timedelta(minutes=15 * i) for i in range(96)], ZoneInfo("Europe/Berlin"))

    (info,) = infos
    assert (info.vehicle, info.vehicle_method, info.current, info.target) == ("Fiat", "single", 40.0, 80.0)
    assert [load.energy_wh for load in loads] == energies
    assert info.reason == reason
    # Without planned charging the expected SoC of the chart starts at the current one
    slots = [SimpleNamespace(start=start, end=start + timedelta(minutes=15), flex_w={})]
    assert expected_levels(info, slots) == [level]
    # The 22 kW wallbox, but the car takes at most 11 kW
    assert info.max_power_w == 11000
    derived = {p["name"]: p["effective"] for p in device_parameters(library.profiles[wallbox.profile], wallbox, snapshot)}
    assert (derived["max_current_a"], derived["max_power"]) == (32, 22080)


@pytest.mark.parametrize(
    ("car_sensor", "expected"),
    [
        # The car's own integration knows best
        pytest.param("sensor.fiat_soc", 40.0, id="car-sensor"),
        # No sensor of the car: what the wallbox reports (EEBUS, OCPP, evcc)
        pytest.param(None, 55.0, id="wallbox-reports-it"),
    ],
)
def test_soc_of_the_car_or_of_the_wallbox(library, car_sensor: str | None, expected: float) -> None:
    """A recognized car without a SoC sensor takes the SoC the wallbox reports."""
    from datetime import UTC, datetime, timedelta
    from zoneinfo import ZoneInfo

    from sunflow.devices.discovery import Snapshot
    from sunflow.planning.plan import flex_loads

    entities = [
        {"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"},
        {"entity_id": "sensor.goe_power", "unique_id": "123456-sensor-nrg-11", "device_id": "goe"},
        {"entity_id": "select.goe_frc", "unique_id": "123456-select-frc-frc", "device_id": "goe"},
        {"entity_id": "number.goe_amp", "unique_id": "123456-number-amp-0", "device_id": "goe"},
        {"entity_id": "sensor.goe_soc", "unique_id": "123456-sensor-vehicle_soc", "device_id": "goe"},
    ]
    states = {
        "binary_sensor.goe_car": {"state": "on", "attributes": {}},
        "sensor.goe_power": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
        "sensor.goe_soc": {"state": "55", "attributes": {"unit_of_measurement": "%"}},
        "sensor.fiat_soc": {"state": "40", "attributes": {"unit_of_measurement": "%"}},
    }
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=entities, states=states, energy_prefs=None)
    wallbox = DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")
    fiat = Vehicle(id="fiat", name="Fiat", capacity_wh=37500, soc_entity=car_sensor)
    config = SunflowConfig(devices=[wallbox], vehicles=[fiat], charging=[ChargingProfile(vehicle_id="fiat", wallbox_id="wb")])
    start = datetime(2026, 10, 30, 12, tzinfo=UTC)

    _, (info,), _, _ = flex_loads(config, library.profiles, snapshot, [start + timedelta(minutes=15 * i) for i in range(4)], ZoneInfo("Europe/Berlin"))

    assert (info.vehicle, info.current) == ("Fiat", expected)


@pytest.mark.parametrize(
    ("transaction", "target", "deadline_hour", "label"),
    [
        # Without a ready-by time a day after now (12:00 UTC); with 07:00 Berlin it is 06:00 UTC
        pytest.param("card_1", 60.0, 12, "Karte 2", id="card without a name, own target"),
        pytest.param("card_2", 100.0, 6, "Urlaub", id="named card, own target and ready-by"),
        # Recognized otherwise (the only vehicle): the vehicle's own settings
        pytest.param("without_card", 80.0, 12, None, id="no card"),
    ],
)
def test_each_card_charges_with_its_own_settings(
    library, transaction: str, target: float, deadline_hour: int, label: str | None
) -> None:
    """One car with two cards at the wallbox: the scanned card decides target and ready-by; its name is shown."""
    from datetime import UTC, datetime, timedelta
    from zoneinfo import ZoneInfo

    from sunflow.config.models import FlexSettings
    from sunflow.devices.discovery import Snapshot
    from sunflow.planning.plan import flex_loads

    entities = [
        {"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"},
        {"entity_id": "sensor.goe_power", "unique_id": "123456-sensor-nrg-11", "device_id": "goe"},
        {"entity_id": "select.goe_frc", "unique_id": "123456-select-frc-frc", "device_id": "goe"},
        {"entity_id": "select.goe_trx", "unique_id": "123456-select-trx-trx", "device_id": "goe"},
    ]
    states = {
        "binary_sensor.goe_car": {"state": "on", "attributes": {}},
        "sensor.goe_power": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
        "select.goe_trx": {"state": transaction, "attributes": {}},
        "sensor.fiat_soc": {"state": "40", "attributes": {"unit_of_measurement": "%"}},
    }
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=entities, states=states, energy_prefs=None)
    wallbox = DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")
    fiat = Vehicle(id="fiat", name="Fiat", capacity_wh=37500, soc_entity="sensor.fiat_soc")
    cards = [
        ChargingCard(number=2, flex=FlexSettings(target=60)),
        ChargingCard(number=3, name="Urlaub", flex=FlexSettings(target=100, ready_by="07:00")),
    ]
    config = SunflowConfig(
        devices=[wallbox], vehicles=[fiat],
        charging=[ChargingProfile(vehicle_id="fiat", wallbox_id="wb", cards=cards, flex=FlexSettings(target=80))],
    )
    start = datetime(2026, 10, 30, 12, tzinfo=UTC)

    _, infos, _, _ = flex_loads(config, library.profiles, snapshot, [start + timedelta(minutes=15 * i) for i in range(96)], ZoneInfo("Europe/Berlin"))

    (info,) = infos
    assert (info.target, info.vehicle_card_label) == (target, label)
    assert info.deadline is not None and info.deadline.astimezone(UTC).hour == deadline_hour
    assert config.card_label("wb", 3) == "Urlaub" and config.card_label("wb", 2) == "Karte 2"


def test_flex_loads_plan_an_own_heating_rod(library) -> None:
    """A heating rod added by hand: its need comes from the tank temperature and volume."""
    from datetime import UTC, datetime, timedelta
    from zoneinfo import ZoneInfo

    from sunflow.config.models import RoleOverride
    from sunflow.devices.discovery import Snapshot
    from sunflow.planning.plan import WATER_WH_PER_LITRE_KELVIN, flex_loads

    states = {
        "select.heizstab": {"state": "off", "attributes": {"options": ["off", "2,8kW"]}},
        "sensor.speicher_oben": {"state": "45", "attributes": {"unit_of_measurement": "°C"}},
    }
    snapshot = Snapshot(entries=[], devices=[], entities=[], states=states, energy_prefs=None)
    rod = DeviceConfig(
        id="ww", ha_device_id="manual:ww", profile="generic/stepped", profile_version=1, name="Warmwasser",
        kind="heater", power_steps={"off": 0, "2,8kW": 2800}, parameters={"max_power": 2800, "tank_l": 300},
        role_overrides={"level": RoleOverride(entity_id="select.heizstab"), "temperature": RoleOverride(entity_id="sensor.speicher_oben")},
    )
    start = datetime(2026, 10, 30, 12, tzinfo=UTC)

    loads, infos, _, _ = flex_loads(SunflowConfig(devices=[rod]), library.profiles, snapshot,
                                     [start + timedelta(minutes=15 * i) for i in range(96)], ZoneInfo("Europe/Berlin"))

    (info,) = infos
    assert (info.kind, info.current, info.target) == ("heater", 45.0, 60.0)
    assert loads[0].energy_wh == pytest.approx(15 * 300 * WATER_WH_PER_LITRE_KELVIN)


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        pytest.param(
            {"sensor.soc": {"state": "62", "last_updated": "2026-10-30T10:00:00+00:00"}, "binary_sensor.plug": {"state": "on"}},
            {"soc_pct": 62.0, "energy_wh": 23250.0, "soc_unavailable": False, "plugged": True},
            id="readable",
        ),
        pytest.param(
            {"sensor.soc": {"state": "unavailable"}, "binary_sensor.plug": {"state": "not_home"}},
            {"soc_pct": None, "energy_wh": None, "soc_unavailable": True, "plugged": False},
            id="unavailable-away",
        ),
    ],
)
def test_vehicle_live_values(states: dict, expected: dict) -> None:
    """SoC, energy in the battery and plugged state from the car's own sensors."""
    from sunflow.api.vehicles import vehicle_live
    from sunflow.config.models import Vehicle

    vehicle = Vehicle(name="Fiat", capacity_wh=37500, soc_entity="sensor.soc", plugged_entity="binary_sensor.plug")
    live = vehicle_live(vehicle, states)
    assert {k: live[k] for k in expected} == expected


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        pytest.param(_config([FIAT.model_copy(update={"soc_entity": "sensor.fiat_soc"})]), ("fiat", 71.0), id="recognized"),
        pytest.param(_config([FIAT]), ("fiat", None), id="no-soc-sensor"),
        pytest.param(_config([]), (None, None), id="no-vehicles"),
    ],
)
def test_vehicle_at_wallbox(config: SunflowConfig, expected: tuple) -> None:
    """Overviews show the car recognized at the wallbox with the SoC of its own sensor."""
    from sunflow.planning.vehicles import vehicle_at

    recognized, soc = vehicle_at(config, config.devices[0], _roles(), {"sensor.fiat_soc": {"state": "71"}})
    assert (recognized.vehicle.id if recognized.vehicle else None, soc) == expected


@pytest.mark.parametrize(
    ("kind", "current", "power", "expected"),
    [
        # 37.5 kWh at 90 %: 11 kW for 15 min are 6.6 %; a car stops at full
        pytest.param("vehicle", 95.0, 11000.0, [100.0, 100.0], id="vehicle-stops-at-full"),
        pytest.param("vehicle", 40.0, 11000.0, [46.6, 53.2], id="vehicle"),
        # 300 l: 2.8 kW for 15 min warm the tank by 2 K, it loses 10 K a day
        pytest.param("heater", 50.0, 2800.0, [51.9, 53.8], id="heater"),
    ],
)
def test_expected_levels(kind: str, current: float, power: float, expected: list[float]) -> None:
    """The level at the end of each slot from the planned power and the losses."""
    from datetime import UTC, datetime, timedelta

    from sunflow.planning.plan import WATER_WH_PER_LITRE_KELVIN, FlexInfo, expected_levels

    start = datetime(2026, 11, 1, tzinfo=UTC)
    slots = [SimpleNamespace(start=start + timedelta(minutes=15 * i), end=start + timedelta(minutes=15 * (i + 1)), flex_w={"WB": power}) for i in range(2)]
    tank = 300 * WATER_WH_PER_LITRE_KELVIN
    info = FlexInfo(
        device_id="d", name="WB", kind=kind, current=current, target=None, unit="", need_wh=0, deadline=None, max_power_w=power,
        wh_per_unit=37500 / 100 / 0.9 if kind == "vehicle" else tank,
        loss_wh_per_day=0.0 if kind == "vehicle" else 10 * tank,
        level_range=(0.0, 100.0) if kind == "vehicle" else (15.0, 60.0),
    )

    assert expected_levels(info, slots) == pytest.approx(expected, abs=0.05)


def test_every_car_has_its_own_level(library) -> None:
    """Cars are recorded and shown by car (also while away), not by the wallbox they charge at."""
    from sunflow.analysis.history import history_series
    from sunflow.devices.discovery import Snapshot
    from sunflow.shadow.runner import consumer_levels

    entities = [{"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"}]
    states = {"sensor.fiat_soc": {"state": "40", "attributes": {}}, "sensor.tesla_soc": {"state": "75", "attributes": {}}}
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=entities, states=states, energy_prefs=None)
    wallbox = DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")
    config = SunflowConfig(
        devices=[wallbox],
        vehicles=[
            Vehicle(id="fiat", name="Fiat", capacity_wh=37500, soc_entity="sensor.fiat_soc"),
            Vehicle(id="tesla", name="Tesla", capacity_wh=60000, soc_entity="sensor.tesla_soc"),
        ],
        charging=[ChargingProfile(vehicle_id="fiat", wallbox_id="wb")],
    )

    levels = [(s.statistic_id, s.device_id) for s in history_series(config, library.profiles, snapshot) if s.key == "level"]

    assert levels == [("sensor.fiat_soc", "vehicle:fiat"), ("sensor.tesla_soc", "vehicle:tesla")]
    assert consumer_levels(config, library.profiles, snapshot) == {"vehicle:fiat": 40.0, "vehicle:tesla": 75.0}


@pytest.mark.parametrize(
    ("plugged", "expected"),
    [
        pytest.param("on", {"fiat": {"id": "wb", "name": "Wallbox", "since": "2026-12-18T09:00:00+00:00"}}, id="plugged-in"),
        pytest.param("off", {}, id="not-plugged-in"),
    ],
)
def test_wallbox_tells_where_a_car_is_plugged_in(library, plugged: str, expected: dict) -> None:
    """The wallbox's plug state names the car even while the car's own sensor still says no."""
    from sunflow.api.vehicles import _at_wallbox
    from sunflow.devices.discovery import Snapshot

    entities = [{"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"}]
    states = {
        "binary_sensor.goe_car": {"state": plugged, "attributes": {}, "last_changed": "2026-12-18T09:00:00+00:00"},
        "binary_sensor.fiat_plugged": {"state": "off", "attributes": {}},
    }
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=entities, states=states, energy_prefs=None)
    wallbox = DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")
    config = SunflowConfig(devices=[wallbox], vehicles=[FIAT], charging=[ChargingProfile(vehicle_id="fiat", wallbox_id="wb")])

    assert _at_wallbox(config, library.profiles, snapshot) == expected
