"""The control without what it goes by: a grid meter that stands still, no plan, no values of the battery."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import DeviceOverride, RoleOverride
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.optimizer import Plan, PlanSlot
from sunflow.planning.plan import PlanResult
from sunflow.shadow.runner import LAST_PLAN_FOLLOWED, ShadowRunner

from tests.house import House, after, config_of, device_of
from tests.test_control import NOW
from tests.test_pv_limit import LIMIT, OUTPUT, SUN_W, Plant, plan_of

CHARGER: dict[str, Any] = {
    "profile": "box",
    "capabilities": ["loadpoint"],
    "roles": {"current": {"key": "amp"}},
    "charge_control": {
        "charge": [
            {"number": {"key": "amp", "value": "{{ current_a }}", "write": "if_differs"}},
            {"select": {"key": "frc", "option": "on", "write": "if_differs"}},
        ],
        "stop": [{"select": {"key": "frc", "option": "off", "write": "if_differs"}}],
        "release": [{"select": {"key": "frc", "option": "neutral", "write": "if_differs"}}],
    },
    "parameters": {
        "phases": {"default": 3, "unit": ""},
        "max_power": {"default": 11000, "unit": "W"},
        "min_current_a": {"default": 6, "unit": "A"},
        "max_current_a": {"default": 16, "unit": "A"},
    },
}
NO_PLAN = PlanResult(plan=Plan(status="no battery"))
SUN = SimpleNamespace(grid_w=-6000.0, pv_w=7000.0, battery_w=None, soc_wh=None, consumers={}, levels={}, missing=set())


def _box() -> House:
    return House("box", {"select.car_frc": "off", "number.car_amp": "6"}, owners={"select.car_frc": "car", "number.car_amp": "car"})


async def _car_powers(tmp_path: Path, shown: Callable[[list[float], int], float], planned_w: float) -> list[float]:
    """Charging power per minute with 7 kW of sun and 800 W of house load; shown: what the meter says of the true history."""
    house = _box()
    controller = house.controller(CHARGER, tmp_path)
    config = config_of(device_of("box", "car", "car", "car"))
    slot = SimpleNamespace(
        start=NOW - timedelta(hours=1), end=NOW + timedelta(hours=8), action="auto", action_power_w=None, flex_w={"car": planned_w},
        pv_w=6500.0, load_w=800.0, import_w=0.0, export_w=700.0, curtail_w=0.0,
    )
    car = SimpleNamespace(
        device_id="car", name="car", unknown_vehicle=False, vehicle_id=None, vehicle_method="card", reason=None, need_wh=40000.0,
        current=40.0, target=80.0, min_soc_charge=False, fast=False, soc_assumed=False,
    )
    plan = SimpleNamespace(plan=SimpleNamespace(slots=[slot], status=""), flex=[car], battery=None)
    history: list[float] = []
    powers = []
    for minute in range(30):
        power = float(house.values["number.car_amp"]) * 690 if house.values["select.car_frc"] == "on" else 0.0
        history.append(800.0 + power - 7000.0)
        live = SimpleNamespace(
            grid_w=shown(history, minute), pv_w=7000.0, battery_w=None, soc_wh=None, consumers={"car": power}, levels={}, missing=set(),
            at=after(minute),
        )
        await controller.tick(config, plan, after(minute), house.snapshot(), after(minute), live)
        powers.append(power)
    return powers


@pytest.mark.parametrize("planned_w", [pytest.param(5000.0, id="planned"), pytest.param(0.0, id="spare-sun")])
@pytest.mark.parametrize(
    "shown",
    [
        pytest.param(lambda history, m: history[m], id="ideal"),
        pytest.param(lambda history, m: history[0], id="stands-still"),
        pytest.param(lambda history, m: history[m - m % 5], id="every-five-minutes"),
        pytest.param(lambda history, m: history[max(m - 1, 0)], id="a-minute-late"),
    ],
)
async def test_the_meter_never_drives_the_car_above_the_sun(
    tmp_path: Path, shown: Callable[[list[float], int], float], planned_w: float
) -> None:
    """The same export found again after the car took it is no new sun."""
    powers = await _car_powers(tmp_path, shown, planned_w)
    assert 4000 < max(powers) <= 6200


async def test_a_frozen_meter_does_not_shut_the_pv_down(library: ProfileLibrary, tmp_path: Path) -> None:
    """The house needs 1.5 kW: the limit stays above it, first at what was set, then at what the plan leaves."""
    plant = Plant(library, tmp_path)
    plan = plan_of({"curtail_w": 6500, "pv_w": SUN_W})
    limits = []
    for minute in range(40):
        plant.house.values[OUTPUT] = str(min(SUN_W, float(plant.house.values[LIMIT])))
        live = SimpleNamespace(grid_w=1500.0 - SUN_W, pv_w=None, battery_w=0.0, consumers={}, levels={}, soc_wh=None)
        await plant.controller.tick(plant.config, plan, after(minute), plant.house.snapshot(), after(minute), live)
        limits.append(float(plant.house.values[LIMIT]))
    assert min(limits) >= 1500


async def test_pause_holds_without_a_plan(tmp_path: Path) -> None:
    """The wallbox is not left to itself while the user paused it."""
    house = _box()
    house.values["select.car_frc"] = "neutral"
    config = config_of(device_of("box", "car", "car", "car"))
    config.overrides["car"] = DeviceOverride(paused=True)
    await house.controller(CHARGER, tmp_path).tick(config, NO_PLAN, NOW, house.snapshot(), NOW, SUN)
    assert house.values["select.car_frc"] == "off"


@pytest.mark.parametrize(
    ("status", "states"),
    [
        pytest.param("no battery", ["on", "on"], id="home-without-a-battery"),
        # Whatever Sunflow had on before is switched off once
        pytest.param("no battery data", ["off", "on"], id="plan-missing"),
    ],
)
async def test_switched_on_by_hand_without_a_plan(library: ProfileLibrary, tmp_path: Path, status: str, states: list[str]) -> None:
    """A heating rod the user switches on stays on, not only until the next minute."""
    house = House("manual", {"switch.rod": "on"})
    device = device_of("generic/switch", "rod", "Heizstab", role_overrides={"switch": RoleOverride(entity_id="switch.rod")})
    controller, config = house.controller(library.profiles["generic/switch"], tmp_path), config_of(device)
    seen = []
    for minute in range(2):
        house.values["switch.rod"] = "on"
        for step in range(3):
            now = after(minute * 10 + step)
            await controller.tick(config, PlanResult(plan=Plan(status=status)), now, house.snapshot(), now, SUN)
        seen.append(house.values["switch.rod"])
    assert seen == states


@pytest.mark.parametrize(
    ("status", "age", "plugs", "followed"),
    [
        pytest.param("no battery data", timedelta(hours=1), {"wb": ("on", None)}, True, id="values-gone"),
        pytest.param("no battery data", LAST_PLAN_FOLLOWED + timedelta(minutes=1), {"wb": ("on", None)}, False, id="too-long-ago"),
        pytest.param("no battery data", timedelta(hours=1), {"wb": ("off", None)}, False, id="car-left"),
        pytest.param("no battery", timedelta(hours=1), {"wb": ("on", None)}, False, id="battery-removed"),
    ],
)
def test_last_plan_while_the_battery_is_silent(status: str, age: timedelta, plugs: dict[str, Any], followed: bool) -> None:
    """The waiting car keeps waiting for the cheap hours; the battery itself is left to its own logic."""
    now = datetime.now(UTC)
    slot = PlanSlot(
        start=now, end=now + timedelta(minutes=15), pv_w=0, load_w=0, price=0.3, feed_in=0.08, import_w=0, export_w=0, charge_w=0,
        discharge_w=0, soc_wh=0, action="hold", action_power_w=None, flex_w={"car": 5000.0},
    )
    runner = SimpleNamespace(
        latest=PlanResult(plan=Plan(status=status)), _plugs=plugs,
        _last_planned=(PlanResult(plan=Plan(status="", slots=[slot])), now - age, {"wb": ("on", None)}),
    )
    slots = ShadowRunner.followed(runner).plan.slots  # type: ignore[arg-type, union-attr]
    assert [(s.action, s.flex_w) for s in slots] == [("auto", {"car": 5000.0})] * followed
