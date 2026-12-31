"""A car plugged in whose state of charge nobody knows: it is charged all the same, and known as full once it takes no more."""

from datetime import timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sunflow.config.models import ChargingProfile, DeviceConfig, FlexSettings, SunflowConfig, Vehicle
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.plan import flex_loads
from sunflow.planning.vehicle_soc import SocEstimator, estimator

from tests.test_vehicle_charging import GOE_ENTITIES
from tests.test_vehicle_soc import FIAT, START, ZOE, charge, report

SILENT = {"sensor.fiat_soc": {"state": "unavailable"}}
SETTING = "16 A/3"


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch: pytest.MonkeyPatch) -> None:
    """The estimator of the App as after its first start."""
    for name in ("tracks", "learned", "offers", "seen"):
        monkeypatch.setattr(estimator, name, {})
    monkeypatch.setattr(estimator, "path", None)


def _minutes(known: SocEstimator, vehicle: Vehicle, first: int, count: int, watts: float, plugged: bool = True, setting: str | None = SETTING) -> None:
    """One sample a minute at the wallbox."""
    for minute in range(first, first + count):
        now = START + timedelta(minutes=minute)
        known.observe([vehicle], SILENT, {vehicle.id: watts}, now, {vehicle.id} if plugged else set())
        known.offered(vehicle, SILENT, setting if plugged else None, watts, now)


@pytest.mark.parametrize("vehicle", [pytest.param(FIAT, id="its-cloud-is-silent"), pytest.param(ZOE, id="no-sensor")])
def test_level_counts_from_empty_when_plugged_in(vehicle: Vehicle) -> None:
    """An hour at 10 kW; a short gap at the wallbox does not start anew, unplugging does."""
    known = SocEstimator()
    _minutes(known, vehicle, 0, 61, 10_000)
    charged = 10_000 * vehicle.charge_efficiency_pct / vehicle.capacity_wh

    assert known.assumed(vehicle) == pytest.approx(charged, abs=0.1)
    _minutes(known, vehicle, 61, 10, 0, plugged=False)
    _minutes(known, vehicle, 71, 1, 0)
    assert known.assumed(vehicle) == pytest.approx(charged, abs=0.1)
    _minutes(known, vehicle, 72, 40, 0, plugged=False)
    _minutes(known, vehicle, 112, 1, 0)
    assert known.assumed(vehicle) == 0


@pytest.mark.parametrize(
    ("watts", "idle", "setting", "level"),
    [
        pytest.param(10_000, 12, SETTING, 100, id="stopped-by-itself"),
        pytest.param(0, 13, SETTING, 100, id="plugged-in-full"),
        # 1.7 kWh in ten minutes; Sunflow holds it back afterwards
        pytest.param(10_000, 30, None, 4, id="paused-by-sunflow"),
    ],
)
def test_full_once_it_takes_no_more(watts: float, idle: int, setting: str | None, level: float) -> None:
    """Only while it could charge."""
    known = SocEstimator()
    _minutes(known, FIAT, 0, 11 if watts else 0, watts)

    _minutes(known, FIAT, 11, idle, 0, setting=setting)

    assert known.assumed(FIAT) == pytest.approx(level, abs=0.1)


def test_a_known_level_is_not_overruled() -> None:
    """A car at 40 % that takes nothing is asleep or at its own limit, not full."""
    known = SocEstimator()
    states = report(40, START)
    for minute in range(20):
        now = START + timedelta(minutes=minute)
        known.observe([FIAT], states, {}, now, {FIAT.id})
        known.offered(FIAT, states, SETTING, 0, now)

    assert known.soc(FIAT, states) == (40.0, False)
    assert known.assumed(FIAT) == 0


def test_what_was_charged_survives_a_restart_of_the_app(tmp_path: Path) -> None:
    """The car has not reported since: its last report and the energy since then still count."""
    known = SocEstimator()
    known.load(tmp_path)
    states = report(40, START)
    known.observe([FIAT], states, {FIAT.id: 7400}, START, {FIAT.id})
    charge(known, states, 7400, 60)
    before = known.soc(FIAT, states)
    known.save()
    again = SocEstimator()
    again.load(tmp_path)

    again.observe([FIAT], states, {}, START + timedelta(minutes=63), {FIAT.id})

    assert again.soc(FIAT, states) == before == (57.9, True)


@pytest.mark.parametrize(
    ("soc", "minute", "expected"),
    [
        # Two minutes without a sample: the old report comes with a new time
        pytest.param(40, 63, (58.7, True), id="the-old-report-again"),
        pytest.param(55, 63, (55.0, False), id="a-new-report"),
        pytest.param(40, 61, (40.0, False), id="reported-without-a-restart"),
    ],
)
def test_restart_of_home_assistant(soc: float, minute: int, expected: tuple[float, bool]) -> None:
    """Every sensor has a new time then."""
    known = SocEstimator()
    charge(known, report(40, START), 7400, 60)
    later = report(soc, START + timedelta(minutes=minute))

    known.observe([FIAT], later, {}, START + timedelta(minutes=minute))

    assert known.soc(FIAT, later) == expected


def _plan(library: ProfileLibrary, vehicles: list[Vehicle], parameters: dict[str, float] | None = None, paused: bool = False) -> tuple[list[Any], Any]:
    """A go-e with a car plugged in that says nothing."""
    states = {
        "binary_sensor.goe_car": {"state": "on", "attributes": {}}, "sensor.goe_power": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
    }
    snapshot = Snapshot(entries=[], devices=[{"id": "goe"}], entities=GOE_ENTITIES, states=states, energy_prefs=None)
    wallbox = DeviceConfig(
        id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox", parameters=parameters or {}
    )
    config = SunflowConfig(
        devices=[wallbox], vehicles=vehicles, charging=[ChargingProfile(vehicle_id=v.id, wallbox_id="wb", flex=FlexSettings(target=80)) for v in vehicles],
        overrides={"wb": {"paused": paused}},
    )
    loads, (info,), _, _ = flex_loads(
        config, library.profiles, snapshot, [START + timedelta(minutes=15 * i) for i in range(8)], ZoneInfo("Europe/Berlin")
    )
    return loads, info


def test_a_car_of_unknown_level_is_planned(library: ProfileLibrary) -> None:
    """From empty to its target."""
    loads, info = _plan(library, [FIAT])

    assert (info.soc_assumed, info.reason, info.unknown_vehicle) == (True, None, False)
    assert loads[0].energy_wh == pytest.approx(0.8 * 37_300 / 0.9)


def test_nothing_is_planned_for_a_full_car(library: ProfileLibrary) -> None:
    """Else the plan keeps energy for it all night."""
    _minutes(estimator, FIAT, 0, 15, 0)

    loads, info = _plan(library, [FIAT])

    assert (loads, info.reason) == ([], "Das Auto nimmt nichts mehr und gilt als voll")


@pytest.mark.parametrize(
    ("vehicles", "parameters", "reason"),
    [
        pytest.param([], {}, "Akkukapazität fehlt in den Kenndaten", id="no-car-set-up"),
        pytest.param([], {"vehicle_capacity_wh": 60_000}, "Ladestand des Fahrzeugs unbekannt", id="only-a-capacity"),
        pytest.param([FIAT, ZOE], {}, "Fahrzeug nicht erkannt", id="one-of-two-cars"),
    ],
)
@pytest.mark.parametrize("paused", [pytest.param(False, id="runs"), pytest.param(True, id="paused")])
def test_a_need_nobody_can_tell_is_left_to_the_wallbox(
    library: ProfileLibrary, vehicles: list[Vehicle], parameters: dict[str, float], reason: str, paused: bool
) -> None:
    """Except in a pause: that means no charging at all."""
    _, info = _plan(library, vehicles, parameters, paused)

    assert (info.unknown_vehicle, info.reason) == (not paused, "pausiert" if paused else f"{reason} – Wallbox regelt selbst")
