"""Limiting the PV: the limit follows the house, is rare for a value kept in flash and never touches the plant's own limit."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from sunflow.control.controller import PlanController, TakeoverMarker
from sunflow.control.pv_limit import pv_limit_w, shares
from sunflow.devices.profiles import ProfileLibrary

from tests.house import House, after, config_of, device_of, plan_of

HUAWEI = "huawei_solar/pv_only"
LIMIT, OUTPUT = "number.active_power_fixed_value_derating", "sensor.active_power"
SUN_W = 8000.0


class Plant:
    """One inverter in the sun: its output follows its limit, the meter shows the rest of the house."""

    def __init__(self, library: ProfileLibrary, data_dir: Path, limit: str = "10000", present: bool = True) -> None:
        """limit: what the inverter is set to before Sunflow; present: it has the entity for it."""
        states = {OUTPUT: "0", "sensor.input_power": "0"} | ({LIMIT: limit} if present else {})
        self.house = House("huawei_solar", states, maximum={LIMIT: 10000})
        self.config = config_of(device_of(HUAWEI, name="SUN2000", parameters={"max_ac_power": 10000}))
        self._library, self._data_dir = library, data_dir
        self.controller = self.started()

    def started(self) -> PlanController:
        """The control after a start of the App."""
        self.controller = self.house.controller(self._library.profiles[HUAWEI], self._data_dir, max_writes=30)
        return self.controller

    async def run(self, minutes: range, curtail_w: float, loads: list[float], export_w: float = 0.0) -> list[float]:
        """Follow the plan with these loads in turn; the grid import of every minute."""
        grid = []
        for minute in minutes:
            load, now = loads[minute % len(loads)], after(minute)
            # A limit of 0 or none: the inverter gives what the sun does
            output = min(SUN_W, float(self.house.values.get(LIMIT, 0)) or SUN_W)
            self.house.values[OUTPUT] = str(output)
            live = SimpleNamespace(grid_w=load - output, pv_w=output, battery_w=0.0, consumers={}, levels={}, soc_wh=None)
            plan = plan_of({"curtail_w": curtail_w, "pv_w": SUN_W, "export_w": export_w})
            await self.controller.tick(self.config, plan, now, self.house.snapshot(), now, live)
            grid.append(load - output)
        return grid


@pytest.mark.parametrize(
    ("own", "afterwards"),
    [
        pytest.param("10000", 10000, id="no-limit-of-its-own"),
        # Set by the installer, e.g. for the grid operator: not Sunflow's to lift
        pytest.param("7000", 7000, id="own-limit"),
        # Shown for "none": written back it would switch the PV off
        pytest.param("0", 10000, id="zero-for-none"),
    ],
)
async def test_the_plants_own_limit(library: ProfileLibrary, tmp_path: Path, own: str, afterwards: float) -> None:
    """It is not exceeded while Sunflow limits, and is there again afterwards."""
    plant = Plant(library, tmp_path, own)
    await plant.run(range(3), 7000, [1000])
    assert float(plant.house.values[LIMIT]) == 1000

    # The plan lets more out than the plant's own limit allows
    await plant.run(range(3, 6), 500, [1000], export_w=6600)
    assert float(plant.house.values[LIMIT]) == min(afterwards, 8000)

    await plant.run(range(6, 7), 0, [1000])
    assert float(plant.house.values[LIMIT]) == afterwards


async def test_nothing_is_written_without_curtailment(library: ProfileLibrary, tmp_path: Path) -> None:
    """A limit of the plant's own stays, and a plant without the entity (no installer login) shows no error."""
    plant = Plant(library, tmp_path, "7000")
    await plant.run(range(3), 0, [1000])
    await plant.controller.tick(plant.config.model_copy(update={"control": plant.config.control.model_copy(update={"enabled": False})}),
                                None, None, plant.house.snapshot(), after(3), None)
    assert plant.house.calls == []


async def test_a_plant_that_cannot_be_limited_says_so_only_when_it_should(library: ProfileLibrary, tmp_path: Path) -> None:
    """The entity is missing or disabled: an error while the plan curtails, none before and after."""
    plant = Plant(library, tmp_path, present=False)
    errors = []
    for curtail in (0, 5000, 0):
        await plant.run(range(1), curtail, [1000])
        errors.append(plant.controller.statuses["dev1"].error)
    assert errors == [
        None, "Entität „active_power_fixed_value_derating“ (number) fehlt am Gerät oder ist in Home Assistant deaktiviert", None
    ]


async def test_a_limit_in_flash_is_written_rarely(library: ProfileLibrary, tmp_path: Path) -> None:
    """Loads come and go every few minutes: the limit is raised for them at once and stays there, not to wear the flash."""
    plant = Plant(library, tmp_path)
    grid = await plant.run(range(60), 7000, [400, 400, 400, 3000, 3000, 400])
    assert len(plant.house.arrived) == 2
    # Bought only in the minute the first larger load came
    assert [minute for minute, power in enumerate(grid) if power > 0] == [3]

    # The larger load is gone for good
    await plant.run(range(60, 100), 7000, [400])
    assert float(plant.house.values[LIMIT]) == 500
    assert len(plant.house.arrived) == 3


async def test_the_limit_stays_within_the_device(library: ProfileLibrary, tmp_path: Path) -> None:
    """More is needed than the inverter gives: Home Assistant rejects a number above its maximum."""
    plant = Plant(library, tmp_path)
    await plant.run(range(3), 7000, [1000])
    await plant.run(range(3, 6), 200, [12000])
    assert (plant.controller.statuses["dev1"].error, float(plant.house.values[LIMIT])) == (None, 10000)


async def test_a_limit_from_before_a_crash_is_lifted(library: ProfileLibrary, tmp_path: Path) -> None:
    """The App was killed while limiting: after its start it knows."""
    plant = Plant(library, tmp_path, "7000")
    await plant.run(range(3), 7000, [1000])
    plant.started()
    await plant.run(range(3, 4), 0, [1000])
    assert float(plant.house.values[LIMIT]) == 7000


async def test_a_plant_controlled_by_an_older_version_may_still_be_limited(library: ProfileLibrary, tmp_path: Path) -> None:
    """That version kept no limits: lifted once, then left alone."""
    TakeoverMarker(tmp_path).set("dev1", None)
    plant = Plant(library, tmp_path, "1200")
    await plant.run(range(2), 0, [1000])
    plant.house.values[LIMIT] = "7000"
    plant.started()
    await plant.run(range(2, 4), 0, [1000])
    assert plant.house.arrived == [(LIMIT, "10000.0")]


@pytest.mark.parametrize("states", [("100", "off"), ("70", "on")], ids=["no-limit-of-its-own", "own-limit"])
async def test_a_limit_with_its_own_switch(library: ProfileLibrary, tmp_path: Path, states: tuple[str, str]) -> None:
    """Fronius: percent and a switch; both are as before afterwards."""
    number, switch = "number.ac_power_limit", "switch.ac_power_limit_enabled"
    uids = {number: "1-modbus-ac_power_limit", switch: "1-modbus-ac_power_limit_enabled", "sensor.pv": "1-power_flow-power_photovoltaics"}
    house = House("fronius", {number: states[0], switch: states[1], "sensor.pv": "6900"}, uids)
    profile = {k: v for k, v in library.profiles["fronius/gen24"].items() if k not in ("battery_control", "capabilities")}
    controller = house.controller(profile | {"capabilities": ["pv"]}, tmp_path)
    config = config_of(device_of("fronius/gen24", parameters={"max_ac_power": 10000}))
    live = SimpleNamespace(grid_w=-5900.0, pv_w=6900.0, battery_w=0.0, consumers={}, levels={}, soc_wh=None)

    await controller.tick(config, plan_of({"curtail_w": 5000, "pv_w": 6900}), after(0), house.snapshot(), after(0), live)
    assert (float(house.values[number]), house.values[switch]) == (10, "on")
    await controller.tick(config, plan_of({}), after(1), house.snapshot(), after(1), live)
    assert (float(house.values[number]), house.values[switch]) == (float(states[0]), states[1])


async def test_two_plants_share_the_correction(library: ProfileLibrary, tmp_path: Path) -> None:
    """Each taking the whole of it they would swing between too much and too little."""
    entities = {f"number.{d}_active_power_fixed_value_derating": d for d in ("east", "west")}
    sensors = {f"sensor.{d}_active_power": d for d in ("east", "west")}
    house = House("huawei_solar", dict.fromkeys(entities, "10000") | dict.fromkeys(sensors, "0"), owners=entities | sensors)
    controller = house.controller(library.profiles[HUAWEI], tmp_path, max_writes=30)
    config = config_of(*(device_of(HUAWEI, d, d, d, parameters={"max_ac_power": 10000}) for d in ("east", "west")))
    sun = {"east": 6000.0, "west": 3000.0}
    grid = []
    for minute in range(8):
        for sensor, name in sensors.items():
            house.values[sensor] = str(min(sun[name], float(house.values[f"number.{name}_active_power_fixed_value_derating"])))
        grid.append(3000 - sum(float(house.values[s]) for s in sensors))
        live = SimpleNamespace(grid_w=grid[-1], pv_w=9000.0, battery_w=0.0, consumers={}, levels={}, soc_wh=None)
        await controller.tick(config, plan_of({"curtail_w": 6000, "pv_w": 9000}), after(minute), house.snapshot(), after(minute), live)
    assert grid == [-6000, *[0] * 7]


@pytest.mark.parametrize(
    ("outputs", "expected"),
    [
        pytest.param({"a": 6000.0, "b": 2000.0}, {"a": 0.75, "b": 0.25}, id="by-output"),
        pytest.param({"a": 6000.0, "b": None}, {"a": 0.5, "b": 0.5}, id="one-unknown"),
        pytest.param({"a": 0.0, "b": 0.0}, {"a": 0.5, "b": 0.5}, id="none-gives-power"),
        pytest.param({}, {}, id="no-plant"),
    ],
)
def test_shares(outputs: dict[str, float | None], expected: dict[str, float]) -> None:
    """What each plant takes of the correction."""
    assert shares(outputs) == expected


@pytest.mark.parametrize(
    ("output", "live", "expected"),
    [
        pytest.param(6000.0, SimpleNamespace(grid_w=-4000.0), 3000.0, id="measured"),
        pytest.param(6000.0, None, 4000.0, id="without-live-values"),
        pytest.param(None, None, 5000.0, id="without-the-output"),
    ],
)
def test_limit_of_a_curtailed_slot(output: float | None, live: SimpleNamespace | None, expected: float) -> None:
    """1 kW of export planned, 2 kW curtailed of 7 kW."""
    assert pv_limit_w(output, SimpleNamespace(pv_w=7000.0, curtail_w=2000.0, export_w=1000.0), live) == expected
