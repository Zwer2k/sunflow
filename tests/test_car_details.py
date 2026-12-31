"""What Sunflow measures of a car, a guest's car, and the charge limit it gives back."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import ChargingProfile, Vehicle
from sunflow.control.controller import PlanController, TakeoverMarker
from sunflow.control.vehicle_commands import VehicleCommander
from sunflow.devices.discovery import Snapshot
from sunflow.devices.executor import EepromGuard
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.vehicle_soc import SocEstimator
from sunflow.planning.vehicles import OTHER_CAR, recognize

from tests.test_control import CAR_SNAPSHOT, GOE_CAR, NOW, FakeCharger, RecordingClient, _charge_plan, _charger_config
from tests.test_vehicle_soc import FIAT, START, ZOE, report

CAR = Vehicle(
    id="m3", name="Model 3", capacity_wh=60000, ha_device_id="tesla", profile="tesla_fleet/vehicle",
    commands=True, sync_charge_limit=True, charge_limit_entity="number.m3_limit",
)


@pytest.mark.parametrize(
    ("watts", "minutes", "soc", "phases", "expected"),
    [
        pytest.param([3680], 40, 40, 3, 1, id="one-phase"),
        pytest.param([7360], 40, 40, 3, 2, id="two-phases"),
        pytest.param([11040], 5, 40, 3, 3, id="three-phases"),
        pytest.param([3680], 20, 40, 3, None, id="too-short"),
        pytest.param([3680], 40, 85, 3, None, id="near-full"),
        # A car limiting itself does not keep to a whole number of phases
        pytest.param([3680, 5000], 40, 40, 3, None, id="changing-power"),
        pytest.param([3680], 40, 40, 1, None, id="one-phase-wallbox"),
    ],
)
def test_phases_of_the_car(watts: list[float], minutes: int, soc: float, phases: int, expected: int | None) -> None:
    """From the power at 16 A."""
    known = SocEstimator()
    for minute in range(minutes):
        known.offered(
            FIAT, report(soc, START), "16 A/3", watts[minute // 5 % len(watts)], START + timedelta(minutes=minute), current_a=16, phases=phases
        )

    assert known.phases(FIAT) == expected


def test_a_guest_is_none_of_the_cars() -> None:
    """Even where only one car is assigned."""
    config = _charger_config("goe").model_copy(
        update={"vehicles": [ZOE], "charging": [ChargingProfile(vehicle_id="zoe", wallbox_id="wb")], "selected_vehicles": {"wb": OTHER_CAR}}
    )

    found = recognize(config, config.devices[0], {}, {})

    assert (found.vehicle, found.reason) == (None, "Anderes Auto gewählt")


def _with(limit: int, plugged: str) -> Snapshot:
    states = {e: dict(s) for e, s in CAR_SNAPSHOT.states.items()}
    states["number.m3_limit"] |= {"state": str(limit)}
    states["binary_sensor.wb_car"] |= {"state": plugged}
    return replace(CAR_SNAPSHOT, states=states)


@pytest.mark.parametrize(
    ("enabled", "limit", "plugged", "back"),
    [
        pytest.param(True, 60, "off", [90], id="unplugged"),
        pytest.param(False, 60, "on", [90], id="no-longer-controlled"),
        pytest.param(True, 60, "unavailable", [], id="wallbox-silent"),
        pytest.param(True, 70, "off", [], id="changed-by-its-owner"),
    ],
)
async def test_the_car_gets_its_own_limit_back(
    tmp_path: Path, library: ProfileLibrary, enabled: bool, limit: int, plugged: str, back: list[int]
) -> None:
    """Its owner had set 90 %, the target of this charge was 60 %."""
    charger, client = FakeCharger(), RecordingClient()
    commander = VehicleCommander(client, lambda: library.vehicles, tmp_path, EepromGuard(tmp_path, 10))
    controller = PlanController(TakeoverMarker(tmp_path), lambda d: charger.access(), lambda: {"goe": GOE_CAR}, vehicles=commander)
    config = _charger_config("goe").model_copy(update={"vehicles": [CAR], "charging": [ChargingProfile(vehicle_id="m3", wallbox_id="wb")]})
    plan: Any = _charge_plan(4100)
    plan.flex = [SimpleNamespace(
        device_id="wb", unknown_vehicle=False, fast=False, vehicle_id="m3", vehicle_method="sensor", target=60.0, current=50.0,
        min_soc_charge=False, soc_assumed=False, reason=None,
    )]
    await controller.tick(config, plan, NOW, _with(90, "on"), NOW)
    written = len(client.calls)
    after = config.model_copy(update={"control": config.control.model_copy(update={"enabled": enabled})})

    later = NOW + timedelta(minutes=20)
    await controller.tick(after, plan, later, _with(limit, plugged), later)

    assert [c[2]["value"] for c in client.calls[:written] if c[0] == "number"] == [60]
    assert [c[2]["value"] for c in client.calls[written:] if c[0] == "number"] == back
