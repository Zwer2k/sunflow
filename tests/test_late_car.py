"""A car that is not ready at its time goes on charging while it is still here."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sunflow.config.models import ChargingProfile, DeviceConfig, FlexSettings, SunflowConfig, Vehicle
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.plan import FlexInfo, flex_loads

from tests.test_put_off import CAR, GOE

BERLIN = ZoneInfo("Europe/Berlin")
READY = datetime(2026, 11, 18, 7, tzinfo=BERLIN).astimezone(UTC)


def _at(library: ProfileLibrary, now: datetime, before: list[FlexInfo], soc: float = 60, strategy: str = "cost", car: Vehicle = CAR) -> Any:
    """What a new plan makes of the car, wanted by 7:00 every day."""
    states = {
        "binary_sensor.goe_car": {"state": "on", "attributes": {}},
        "sensor.goe_power": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
        "sensor.car_soc": {"state": str(soc), "attributes": {"unit_of_measurement": "%"}},
    }
    config = SunflowConfig(
        devices=[DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")],
        vehicles=[car],
        charging=[ChargingProfile(vehicle_id=car.id, wallbox_id="wb", flex=FlexSettings(target=80, strategy=strategy, ready_by="07:00"))],
    )
    _, infos, _, _ = flex_loads(
        config, library.profiles, Snapshot(entries=[], devices=[{"id": "goe"}], entities=GOE, states=states, energy_prefs=None),
        [now + timedelta(minutes=15 * i) for i in range(144)], BERLIN,
        due={i.device_id: (i.vehicle_id, i.due, i.due_since) for i in before if i.due},
    )
    return infos


@pytest.mark.parametrize(
    ("plugged", "now", "soc", "strategy", "car", "late"),
    [
        pytest.param(-2.5, 0, 60, "cost", CAR, True, id="behind-at-seven"),
        pytest.param(-2.5, 1.75, 60, "cost", CAR, True, id="still-here-later"),
        pytest.param(-2.5, 2, 60, "cost", CAR, False, id="stays-the-day"),
        pytest.param(-2.5, 0, 80, "cost", CAR, False, id="ready"),
        # Never had the time to be ready
        pytest.param(-0.25, 0, 60, "cost", CAR, False, id="just-plugged-in"),
        pytest.param(-2.5, 0, 60, "pv_only", CAR, False, id="sun-only"),
        pytest.param(-2.5, 0, 60, "cost", CAR.model_copy(update={"id": "other"}), False, id="another-car"),
    ],
)
def test_a_car_that_missed_its_time(
    library: ProfileLibrary, plugged: float, now: float, soc: float, strategy: str, car: Vehicle, late: bool
) -> None:
    """Up to two hours as fast as possible, then it waits for the next day's time."""
    before: list[FlexInfo] = []
    # A plan every quarter hour, as in the App
    for quarter in range(round(plugged * 4), round(now * 4)):
        before = _at(library, READY + timedelta(minutes=15 * quarter), before, strategy=strategy)

    (info,) = _at(library, READY + timedelta(hours=now), before, soc, strategy, car)

    assert (info.late == READY, info.fast) == (late, late)
    assert info.deadline == READY + timedelta(hours=2 if late else 24)
