"""A car or tank without a time to be ready by is charged some day, not put off again by every new plan."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import math
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sunflow.config.models import ChargingProfile, DeviceConfig, FlexSettings, RoleOverride, SunflowConfig, Vehicle
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.optimizer import BatterySpec, FlexLoad, Settings, SlotInput, optimize
from sunflow.planning.plan import WAIT_URGENCY, FlexInfo, flex_loads

BERLIN = ZoneInfo("Europe/Berlin")
SLOT = timedelta(minutes=15)
# Plugged in at five in the afternoon
START = datetime(2026, 10, 29, 17, tzinfo=BERLIN).astimezone(UTC)
BATTERY = BatterySpec(capacity_wh=10000, soc_wh=1000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)
GOE = [
    {"entity_id": "binary_sensor.goe_car", "unique_id": "123456-binary_sensor-car-1", "device_id": "goe"},
    {"entity_id": "sensor.goe_power", "unique_id": "123456-sensor-nrg-11", "device_id": "goe"},
    {"entity_id": "number.goe_amp", "unique_id": "123456-number-amp-0", "device_id": "goe"},
]
CAR = Vehicle(id="car", name="Car", capacity_wh=60000, soc_entity="sensor.car_soc")


def _fixed(now: datetime, moment: datetime) -> float:
    return 0.32


def _night(now: datetime, moment: datetime) -> float:
    """Cheap from 22 to 6."""
    return 0.34 if 6 <= moment.astimezone(BERLIN).hour < 22 else 0.22


def _dear_week(now: datetime, moment: datetime) -> float:
    """Cheapest at 3:00; dearer than usual all week, which the estimate for the days not published yet does not know."""
    local, today = moment.astimezone(BERLIN), now.astimezone(BERLIN)
    published = today.date() + timedelta(days=1 if today.hour >= 13 else 0)
    return 0.30 - 0.05 * math.exp(-((local.hour - 3) ** 2) / 8) + (0.10 if local.date() <= published else 0.0)


def _goe(now: datetime, soc: float, promised: list[FlexInfo], library: ProfileLibrary, car: Vehicle = CAR, strategy: str = "cost") -> Any:
    """The car at the wallbox as a new plan sees it."""
    states = {
        "binary_sensor.goe_car": {"state": "on", "attributes": {}},
        "sensor.goe_power": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
        "sensor.car_soc": {"state": str(soc), "attributes": {"unit_of_measurement": "%"}},
    }
    config = SunflowConfig(
        devices=[DeviceConfig(id="wb", ha_device_id="goe", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")],
        vehicles=[car],
        charging=[ChargingProfile(vehicle_id=car.id, wallbox_id="wb", flex=FlexSettings(target=80, strategy=strategy))],
    )
    return flex_loads(
        config, library.profiles, Snapshot(entries=[], devices=[{"id": "goe"}], entities=GOE, states=states, energy_prefs=None),
        [now + i * SLOT for i in range(208)], BERLIN,
        promised={i.device_id: (i.vehicle_id, i.promised) for i in promised if i.promised},
    )


@pytest.mark.parametrize(
    ("price", "hours"),
    [
        pytest.param(_fixed, 14, id="fixed-price"),
        pytest.param(_night, 14, id="night-tariff"),
        # At the latest two days after plugging in
        pytest.param(_dear_week, 48, id="dear-week-of-a-dynamic-tariff"),
    ],
)
def test_a_car_without_a_departure(library: ProfileLibrary, price: Callable[[datetime, datetime], float], hours: int) -> None:
    """In the dark season, 20 % in the evening and a new plan every two hours: charged to its target of 80 %."""
    soc, infos = 20.0, []
    for now in (START + timedelta(hours=h) for h in range(0, hours, 2)):
        loads, infos, _, _ = _goe(now, soc, infos, library)
        slots = [SlotInput(start=now + i * SLOT, pv_w=0, load_w=500, price=price(now, now + i * SLOT), feed_in=0.08) for i in range(208)]
        plan = optimize(slots, BATTERY, Settings(), loads)
        soc += sum(slot.flex_w.get("Wallbox", 0.0) for slot in plan.slots[:8]) / 4 * 0.9 / CAR.capacity_wh * 100

    assert soc == pytest.approx(80, abs=1)


@pytest.mark.parametrize(
    ("later", "car", "strategy", "expected"),
    [
        pytest.param(timedelta(hours=30), CAR, "cost", timedelta(hours=48), id="kept"),
        # Not charged by then (paused, say): counted anew
        pytest.param(timedelta(hours=48), CAR, "cost", timedelta(hours=96), id="passed"),
        pytest.param(timedelta(hours=30), CAR.model_copy(update={"id": "other"}), "cost", timedelta(hours=78), id="another-car"),
        # It waits for the sun, however long that takes
        pytest.param(timedelta(hours=30), CAR, "pv_only", timedelta(hours=78), id="only-the-sun"),
    ],
)
def test_the_promised_time(library: ProfileLibrary, later: timedelta, car: Vehicle, strategy: str, expected: timedelta) -> None:
    """The first plan with the car says when it is charged at the latest, the next ones keep to it."""
    _, first, _, _ = _goe(START, 20, [], library)

    _, (info,), _, _ = _goe(START + later, 20, first, library, car, strategy)

    assert info.deadline == START + expected


def test_a_charged_car_has_no_promise(library: ProfileLibrary) -> None:
    """What it needs after that (a higher target, a drive) has two days again."""
    _, first, _, _ = _goe(START, 20, [], library)
    _, charged, _, _ = _goe(START + timedelta(hours=20), 80, first, library)

    _, (info,), _, _ = _goe(START + timedelta(hours=40), 70, charged, library)

    assert (first[0].promised, charged[0].promised) == (START + timedelta(hours=48), None)
    assert info.promised == START + timedelta(hours=88)


def test_a_tank_without_learned_use(library: ProfileLibrary) -> None:
    """A fixed price, no sun, no other heat source: heated within a day."""
    rod = DeviceConfig(
        id="ww", ha_device_id="", profile="generic/relays", profile_version=1, name="Warmwasser", kind="heater",
        power_steps={"0": 0, "1": 1000, "2": 2000}, parameters={"max_power": 2000, "tank_l": 300},
        role_overrides={
            "switch_l1": RoleOverride(entity_id="switch.a"), "switch_l2": RoleOverride(entity_id="switch.b"),
            "temperature": RoleOverride(entity_id="sensor.tank"),
        },
    )
    config = SunflowConfig(devices=[rod], planning={"ww": FlexSettings(target=60)})
    temperature = 40.0
    for now in (START + timedelta(hours=h) for h in range(24)):
        states = {e: {"state": "off", "attributes": {}} for e in ("switch.a", "switch.b")} | {
            "sensor.tank": {"state": str(temperature), "attributes": {"unit_of_measurement": "°C"}}
        }
        snapshot = Snapshot(entries=[], devices=[], entities=[], states=states, energy_prefs=None)
        loads, _, _, _ = flex_loads(config, library.profiles, snapshot, [now + i * SLOT for i in range(192)], BERLIN)
        slots = [SlotInput(start=now + i * SLOT, pv_w=0, load_w=500, price=0.32, feed_in=0.08) for i in range(192)]
        plan = optimize(slots, BATTERY, Settings(), loads)
        temperature += (sum(slot.flex_w.get("Warmwasser", 0.0) for slot in plan.slots[:4]) / 4 - 60) / (300 * 1.163)

    assert temperature > 57


def test_later_restarts_are_not_free() -> None:
    """At the same price a charge is not put behind the hours in which a restart is planned exactly."""
    slots = [SlotInput(start=START + i * SLOT, pv_w=0, load_w=500, price=0.32, feed_in=0.08) for i in range(192)]
    car = FlexLoad(name="Car", energy_wh=20000, max_power_w=11000, available=[True] * 192, restart_wh=2000, overhead_w=300, urgency=WAIT_URGENCY)

    plan = optimize(slots, BATTERY, Settings(), [car])

    assert sum(slot.flex_w["Car"] for slot in plan.slots[:48]) / 4 == pytest.approx(20000, rel=0.01)
