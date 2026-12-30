"""A car's SoC between its reports, from what the wallbox charged, learned from the reports."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app, vehicles as vehicles_api
from sunflow.config.models import SunflowConfig, Vehicle
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.vehicle_soc import Learned, SocEstimator

START = datetime(2026, 11, 8, 18, 0, tzinfo=UTC)
FIAT = Vehicle(id="fiat", name="Fiat 500e", capacity_wh=37_300, charge_efficiency_pct=90, soc_entity="sensor.fiat_soc")


def report(soc: float | str, at: datetime) -> dict[str, dict[str, str]]:
    """The car's SoC sensor as Home Assistant has it."""
    return {"sensor.fiat_soc": {"state": str(soc), "last_updated": at.isoformat()}}


def charge(estimator: SocEstimator, states: dict[str, dict[str, str]], watts: float, minutes: int, vehicle: Vehicle = FIAT) -> None:
    """One sample a minute while the wallbox charges the car with watts."""
    for minute in range(minutes + 1):
        estimator.observe([vehicle], states, {vehicle.id: watts}, START + timedelta(minutes=minute))


def test_estimate_between_reports() -> None:
    """Two hours at 7.4 kW with 90 %: 14.8 kWh, 13.3 kWh in a 37.3 kWh battery are 35.7 points."""
    estimator = SocEstimator()
    states = report(40, START)
    charge(estimator, states, 7400, 120)
    assert estimator.soc(FIAT, states) == (75.7, True)
    # The car reports again: its value counts
    assert estimator.soc(FIAT, report(80, START + timedelta(hours=2))) == (80.0, False)


def test_learns_from_the_next_report(tmp_path: Path) -> None:
    """35 points from 14.8 kWh at the wallbox: 37.3 kWh * 0.35 / 14.8 kWh = 88 % reach the battery."""
    estimator = SocEstimator()
    estimator.load(tmp_path)
    states = report(40, START)
    charge(estimator, states, 7400, 120)
    estimator.observe([FIAT], report(75, START + timedelta(hours=2)), {}, START + timedelta(hours=2))
    learned = estimator.as_dict(FIAT)
    assert learned["learned"] is True
    assert learned["charges"] == 1
    assert learned["efficiency"] == pytest.approx(37_300 * 0.35 / 14_800, abs=0.001)
    assert learned["error_pct"] == pytest.approx(0.7, abs=0.05)
    # Kept across a restart
    again = SocEstimator()
    again.load(tmp_path)
    assert again.efficiency(FIAT) == pytest.approx(learned["efficiency"])


@pytest.mark.parametrize(
    ("new_soc", "learned"),
    [
        pytest.param(100, False, id="full: the car may have stopped earlier"),
        pytest.param(41, False, id="implausibly little"),
        pytest.param(35, False, id="driven in between"),
    ],
)
def test_no_learning_from_odd_reports(new_soc: float, learned: bool) -> None:
    """Reports that say nothing about the charging efficiency are not learned."""
    estimator = SocEstimator()
    states = report(40, START)
    charge(estimator, states, 7400, 120)
    estimator.observe([FIAT], report(new_soc, START + timedelta(hours=3)), {}, START + timedelta(hours=3))
    assert estimator.as_dict(FIAT)["learned"] is learned


@pytest.mark.parametrize("state", [pytest.param("unavailable", id="unavailable"), pytest.param("0", id="zero from the cloud")])
def test_unreadable_sensor_keeps_the_estimate(state: str) -> None:
    """The car's cloud is gone for a while or sends 0 %: the last report plus what was charged since."""
    estimator = SocEstimator()
    charge(estimator, report(40, START), 3700, 60)
    later = report(state, START + timedelta(hours=1))
    estimator.observe([FIAT], later, {FIAT.id: 3700}, START + timedelta(hours=1))
    assert estimator.soc(FIAT, later) == (48.9, True)


def test_switched_off() -> None:
    """Without the estimate only the car's own report counts."""
    vehicle = FIAT.model_copy(update={"estimate_soc": False})
    estimator = SocEstimator()
    states = report(40, START)
    charge(estimator, states, 7400, 120, vehicle)
    assert estimator.soc(vehicle, states) == (40.0, False)
    assert estimator.soc(vehicle, report("unavailable", START)) == (None, False)


def _samples(powers: list[float], eta: float, draw: float) -> Learned:
    return Learned(efficiency=0.9, charges=len(powers), samples=[[p, eta - draw / p, 10_000] for p in powers])


@pytest.mark.parametrize(
    ("learned", "expected"),
    [
        pytest.param(Learned(efficiency=0.9), (0.9, 300), id="nothing learned: as set"),
        pytest.param(_samples([1500, 2000, 4000, 7000, 11000, 11000], 0.95, 200), (0.95, 200), id="different powers tell both"),
        # 0.95 - 200 / 11000 measured; with the draw as set the share is higher by 300 / 11000
        pytest.param(_samples([11000] * 8, 0.95, 200), (0.959, 300), id="one power: the draw stays as set"),
        pytest.param(_samples([1500, 11000], 0.95, 200), (0.99, 300), id="too few charges, share bounded"),
        pytest.param(_samples([1500, 2000, 4000, 7000, 11000, 11000], 0.9, -200), (0.958, 0), id="no negative draw: the mean share"),
    ],
)
def test_losses_from_charges_at_different_powers(learned: Learned, expected: tuple[float, float]) -> None:
    """The share lost and the constant draw, for the plan."""
    estimator = SocEstimator(learned={FIAT.id: learned})

    eta, draw = estimator.losses(FIAT)

    assert (eta, draw) == (pytest.approx(expected[0], abs=0.03), pytest.approx(expected[1], abs=1))


def _offer(estimator: SocEstimator, vehicle: Vehicle, soc: float, watts: float, minutes: int, start: datetime, setting: str | None = "16 A/3") -> datetime:
    for minute in range(minutes):
        estimator.offered(vehicle, report(soc, start), setting, watts, start + timedelta(minutes=minute))
    return start + timedelta(minutes=minutes)


def test_learns_where_the_car_takes_less() -> None:
    """11 kW up to 90 %, then 5.5 kW: the last ten percent take twice as long."""
    estimator = SocEstimator()
    now = _offer(estimator, FIAT, 72, 11_000, 10, START)
    now = _offer(estimator, FIAT, 91, 5_500, 10, now)
    _offer(estimator, FIAT, 96, 5_500, 10, now)

    assert estimator.as_dict(FIAT)["taper"] == {"90": 5500, "95": 5500}
    # 3.73 kWh at 5.5 instead of 11 kW
    assert estimator.extra_hours(FIAT, 50, 100, 11_000, 1.0) == pytest.approx(3.73 / 5.5 - 3.73 / 11)
    assert estimator.extra_hours(FIAT, 50, 90, 11_000, 1.0) == 0
    assert estimator.extra_hours(FIAT, 50, 100, 3_700, 1.0) == 0


def test_a_lower_current_is_no_limit_of_the_car() -> None:
    """Following the PV surplus at 6 A near full says nothing about the car."""
    estimator = SocEstimator()
    now = _offer(estimator, FIAT, 72, 11_000, 10, START)

    _offer(estimator, FIAT, 91, 4_100, 10, now, setting="6 A/3")

    assert estimator.as_dict(FIAT)["taper"] == {}


ZOE = Vehicle(id="zoe", name="Zoe", capacity_wh=40_000, charge_efficiency_pct=100, track_soc=True)


def _drive(estimator: SocEstimator, now: datetime, hours: float) -> datetime:
    for _ in range(round(hours * 12)):
        now += timedelta(minutes=5)
        estimator.observe([ZOE], {}, {}, now)
    return now


def _charge_full(estimator: SocEstimator, now: datetime, hours: float) -> datetime:
    """10 kW until it stops by itself."""
    for _ in range(round(hours * 12)):
        now += timedelta(minutes=5)
        estimator.observe([ZOE], {}, {ZOE.id: 10_000}, now, {ZOE.id})
        estimator.offered(ZOE, {}, "16 A/3", 10_000, now)
    for _ in range(4):
        now += timedelta(minutes=5)
        estimator.observe([ZOE], {}, {}, now, {ZOE.id})
        estimator.offered(ZOE, {}, "16 A/3", 0, now)
    return now


def test_a_car_without_a_sensor_is_followed(tmp_path: Path) -> None:
    """Full when it stops by itself; away 10 h it uses 25 %, known after three times."""
    estimator = SocEstimator()
    estimator.load(tmp_path)
    assert estimator.soc(ZOE, {}) == (None, False)
    now = _charge_full(estimator, START, 1)
    assert estimator.soc(ZOE, {}) == (100.0, True)
    now = _drive(estimator, now, 10)
    assert estimator.soc(ZOE, {}) == (None, False), "its use is not known yet"
    for _ in range(2):
        now = _drive(estimator, _charge_full(estimator, now, 1), 10)
    now = _charge_full(estimator, now, 1)

    now = _drive(estimator, now, 4)

    assert estimator.soc(ZOE, {}) == (pytest.approx(90, abs=0.5), True)
    again = SocEstimator()
    again.load(tmp_path)
    assert again.soc(ZOE, {})[0] == pytest.approx(90, abs=1)


def test_paused_by_sunflow_is_not_full() -> None:
    """Only a car that could charge and does not is full; an entered value goes on from there."""
    estimator = SocEstimator()
    estimator.observe([ZOE], {}, {}, START, {ZOE.id})
    estimator.enter(ZOE, 50)
    now = _offer(estimator, ZOE, 0, 10_000, 10, START)
    _offer(estimator, ZOE, 0, 0, 30, now, setting=None)

    estimator.observe([ZOE], {}, {ZOE.id: 12_000}, START + timedelta(minutes=5), {ZOE.id})

    assert estimator.soc(ZOE, {}) == (52.5, True)


@pytest.mark.parametrize(
    ("vehicle_id", "soc", "status"),
    [
        pytest.param("zoe", 60, 200, id="followed car"),
        pytest.param("fiat", 60, 409, id="car with a sensor"),
        pytest.param("none", 60, 404, id="unknown car"),
        pytest.param("zoe", 120, 422, id="impossible value"),
    ],
)
def test_entering_the_soc(library: ProfileLibrary, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vehicle_id: str, soc: float, status: int) -> None:
    """The user reads it in the car."""

    async def snapshot(request: Any) -> Snapshot:
        return Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None)

    monkeypatch.setattr(vehicles_api, "_snapshot", snapshot)
    monkeypatch.setattr(vehicles_api, "estimator", SocEstimator())
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.profiles = library
    app.state.store.save(SunflowConfig(vehicles=[ZOE, FIAT]))

    assert TestClient(app).put(f"/api/v1/vehicles/{vehicle_id}/soc", json={"soc_pct": soc}).status_code == status
