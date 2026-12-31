"""Charging cars in a closed loop: what they take shows at the meter a minute later, and the control goes by it."""

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.config.models import ChargingProfile, SunflowConfig, Vehicle
from sunflow.control.controller import DeviceControl, PlanController
from sunflow.devices.profiles import ProfileLibrary

from tests.house import House, after, config_of, device_of, metered
from tests.test_control import NOW
from tests.test_sun_shares import CHARGER

EVCC, GOE = "evcc_intg/loadpoint", "goecharger_mqtt/charger"
EVCC_STATES = {"select.mode": "pv", "sensor.charge_power": "0", "binary_sensor.connected": "on"}
GOE_UIDS = {
    "binary_sensor.goe_car": "123456-binary_sensor-car-1", "sensor.goe_power": "123456-sensor-nrg-11",
    "select.goe_frc": "123456-select-frc-frc", "number.goe_amp": "123456-number-amp-0", "select.goe_psm": "123456-select-psm-psm",
}
GOE_STATES = {
    "binary_sensor.goe_car": "on", "sensor.goe_power": "0", "select.goe_frc": "off", "number.goe_amp": "6", "select.goe_psm": "three_phases",
}
LOAD_W = 500.0


def car(**more: Any) -> SimpleNamespace:
    """What the plan knows of the car at the wallbox."""
    known = {
        "device_id": "dev1", "name": "Wallbox", "unknown_vehicle": False, "fast": False, "vehicle_id": None, "vehicle_method": "card",
        "reason": None, "need_wh": 20000.0, "current": 40.0, "target": 80.0, "min_soc_charge": False, "soc_assumed": False,
    }
    return SimpleNamespace(**(known | more))


def plan_for(info: SimpleNamespace, power: float, pv: float, **slot: float) -> SimpleNamespace:
    """The same slot for hours: this power for the wallbox and this PV."""
    values = {"import_w": 0.0, "export_w": 0.0, "curtail_w": 0.0, "load_w": LOAD_W} | slot
    start = NOW - timedelta(hours=1)
    slots = [
        SimpleNamespace(
            start=start + timedelta(hours=6 * i), end=start + timedelta(hours=6 * (i + 1)), action="auto", action_power_w=None,
            flex_w={"Wallbox": power}, pv_w=pv, **values,
        )
        for i in (0, 1)
    ]
    return SimpleNamespace(plan=SimpleNamespace(slots=slots), flex=[info], battery=None)


class Site:
    """A wallbox, the house and the PV; the car takes what draw makes of the surplus."""

    def __init__(self, house: House, controller: PlanController, config: SunflowConfig, plan: Any, draw: Callable[[float], float]) -> None:
        """draw: what the car takes, by the surplus there is without it."""
        self.house, self.controller, self.config, self.plan, self.draw = house, controller, config, plan, draw
        # Per minute
        self.taken: list[float] = []
        self.grid: list[float] = []

    async def run(self, minutes: int, pv: Callable[[int], float]) -> None:
        """This many minutes with this PV."""
        for minute in range(minutes):
            surplus = pv(minute) - LOAD_W
            taken = self.draw(surplus)
            self.taken.append(taken)
            self.grid.append(taken - surplus)
            live = SimpleNamespace(
                grid_w=metered(taken - surplus, minute), pv_w=pv(minute), battery_w=None, soc_wh=None, consumers={"dev1": taken}, levels={}, missing=set(),
                at=after(minute),
            )
            await self.controller.tick(self.config, self.plan, after(minute), self.house.snapshot(), after(minute), live)

    @property
    def status(self) -> DeviceControl:
        """What the control says of the wallbox."""
        return self.controller.statuses["dev1"]

    @property
    def bought_wh(self) -> float:
        """Energy from the grid."""
        return sum(max(w, 0.0) for w in self.grid) / 60


def evcc_site(library: ProfileLibrary, data_dir: Path, plan: Any) -> Site:
    """evcc with 11 kW: full power, the surplus from its smallest power up, at least its smallest power, or off."""
    house = House("evcc_intg", dict(EVCC_STATES))

    def draw(surplus: float) -> float:
        following = min(int(surplus // 690), 16) * 690.0 if surplus >= 4140 else 0.0
        return {"now": 11040.0, "pv": following, "minpv": max(following, 4140.0), "off": 0.0}[house.values["select.mode"]]

    return Site(house, house.controller(library.profiles[EVCC], data_dir), config_of(device_of(EVCC)), plan, draw)


@pytest.mark.parametrize(
    ("power", "pv", "slot", "sun", "most_wh"),
    [
        # 5 kWp in the morning: the smallest power, 156 W of it bought
        pytest.param(4140.0, 4484.0, {"import_w": 156.0}, lambda _: 4484.0, 400, id="smallest-power-with-a-little-bought"),
        pytest.param(4140.0, 2942.0, {"import_w": 1698.0}, lambda _: 2942.0, 1800, id="half-from-the-sun"),
        pytest.param(10500.0, 11200.0, {}, lambda m: 11200.0 if m < 5 else 5500.0, 400, id="full-power-from-the-sun-then-clouds"),
        # 2 kW of sun more than the house and the car can have at this moment: the meter does not show it
        pytest.param(6000.0, 8500.0, {"curtail_w": 2000.0}, lambda _: 4640.0, 100, id="limited-pv"),
    ],
)
async def test_evcc_buys_about_what_the_plan_buys(
    library: ProfileLibrary, tmp_path: Path, power: float, pv: float, slot: dict[str, float], sun: Callable[[int], float], most_wh: float
) -> None:
    """An hour: evcc's full power only where the plan buys (nearly) all of it."""
    site = evcc_site(library, tmp_path, plan_for(car(), power, pv, **slot))
    await site.run(60, sun)

    assert site.bought_wh <= most_wh
    assert min(site.taken[5:]) >= 4140


@pytest.mark.parametrize(
    ("power", "pv", "bought", "mode"),
    [
        # Its smallest power would miss 1.9 kW, its full power buy 5 kW too much
        pytest.param(6000.0, 0.0, 6000.0, "minpv", id="a-little-bought"),
        pytest.param(9000.0, 0.0, 9000.0, "now", id="a-lot-bought"),
        # 7.5 kW of sun and 3 kW bought: the sun alone would leave the car behind
        pytest.param(10500.0, 8000.0, 3000.0, "now", id="nearly-full-power-with-sun"),
    ],
)
async def test_evcc_gets_the_mode_closest_to_the_plan(
    library: ProfileLibrary, tmp_path: Path, power: float, pv: float, bought: float, mode: str
) -> None:
    """Between its smallest and its full power evcc cannot be told a power."""
    site = evcc_site(library, tmp_path, plan_for(car(), power, pv, import_w=bought))
    await site.run(3, lambda _: pv)

    assert site.house.values["select.mode"] == mode


async def test_evcc_charges_with_full_power_at_night(library: ProfileLibrary, tmp_path: Path) -> None:
    """Planned from the grid in a cheap hour."""
    site = evcc_site(library, tmp_path, plan_for(car(), 11000.0, 0.0, import_w=11500.0))
    await site.run(5, lambda _: 0.0)

    assert (site.house.values["select.mode"], site.status.reason) == ("now", "nach Plan")


@pytest.mark.parametrize(
    ("sun", "modes", "says"),
    [
        pytest.param(lambda m: 400.0 if m % 10 == 9 else 6000.0, ["pv"], "nutzt PV-Überschuss, den der Plan nicht erwartet hat", id="a-cloudy-minute"),
        pytest.param(lambda m: 6000.0 if m < 20 else 400.0, ["pv", "off"], "nach Plan: jetzt nicht", id="gone-for-good"),
    ],
)
async def test_evcc_on_sun_the_plan_did_not_foresee(
    library: ProfileLibrary, tmp_path: Path, sun: Callable[[int], float], modes: list[str], says: str
) -> None:
    """As at other wallboxes: it starts once the sun lasts, a cloud does not switch it, and the card says why it charges."""
    site = evcc_site(library, tmp_path, plan_for(car(), 0.0, 1000.0))
    site.house.values["select.mode"] = "off"
    await site.run(39, sun)

    assert [data["option"] for _, data, _ in site.house.calls] == modes
    assert site.status.reason == says


def box_site(data_dir: Path, plan: Any) -> Site:
    """A wallbox set in amperes on three phases."""
    house = House("box", {"select.dev_frc": "off", "number.dev_amp": "6"})
    return Site(
        house, house.controller(CHARGER, data_dir), config_of(device_of("box")), plan,
        lambda _: float(house.values["number.dev_amp"]) * 690 * (house.values["select.dev_frc"] == "on"),
    )


@pytest.mark.parametrize(
    ("pv", "slot", "sun"),
    [
        pytest.param(9000.0, {"import_w": 2500.0}, lambda _: 3000.0, id="less-sun-than-planned"),
        pytest.param(11500.0, {}, lambda m: 11500.0 if m < 3 else 800.0, id="no-sun-at-all"),
    ],
)
async def test_charging_at_once_does_not_wait_for_the_sun(
    tmp_path: Path, pv: float, slot: dict[str, float], sun: Callable[[int], float]
) -> None:
    """ "Sofort", "Schnellstmöglich" or below the minimum state of charge: full power whatever the sun does."""
    site = box_site(tmp_path, plan_for(car(fast=True), 11000.0, pv, **slot))
    await site.run(15, sun)

    assert set(site.taken[1:]) == {11040.0}
    assert site.status.reason == "nach Plan"


async def test_a_one_phase_car_charges_with_little_sun_on_three_phases(library: ProfileLibrary, tmp_path: Path) -> None:
    """A plug-in hybrid needs 1.4 kW. The wallbox stays on three phases (set so), which makes no difference to this car."""
    house = House("goecharger_mqtt", dict(GOE_STATES), GOE_UIDS)
    config = config_of(device_of(GOE, parameters={"phase_mode": 3}))
    config.vehicles = [Vehicle(id="phev", name="Hybrid", capacity_wh=13000, phases=1)]
    config.charging = [ChargingProfile(vehicle_id="phev", wallbox_id="dev1")]
    site = Site(
        house, house.controller(library.profiles[GOE], tmp_path), config, plan_for(car(vehicle_id="phev"), 2500.0, 3000.0),
        lambda _: float(house.values["number.goe_amp"]) * 230 * (house.values["select.goe_frc"] == "charge"),
    )
    await site.run(15, lambda _: 3000.0)

    assert (site.taken[-1], site.bought_wh < 50, house.values["select.goe_psm"]) == (2530.0, True, "three_phases")


@pytest.mark.parametrize("wakes", [pytest.param(True, id="no-way-to-wake-it"), pytest.param(False, id="waking-switched-off")])
async def test_a_car_that_takes_nothing_is_told(library: ProfileLibrary, tmp_path: Path, wakes: bool) -> None:
    """Its own limit or timer keeps it from charging: the user has to know, and once is enough in the log."""
    house = House("goecharger_mqtt", dict(GOE_STATES), GOE_UIDS)
    config = config_of(device_of(GOE))
    config.vehicles = [Vehicle(id="fiat", name="Fiat 500e", capacity_wh=42000, wake=wakes)]
    config.charging = [ChargingProfile(vehicle_id="fiat", wallbox_id="dev1")]
    site = Site(
        house, house.controller(library.profiles[GOE], tmp_path), config, plan_for(car(vehicle_id="fiat"), 5000.0, 6000.0), lambda _: 0.0
    )
    await site.run(12, lambda _: 6000.0)
    assert (site.status.action, site.status.warning) == ("charge", None)

    await site.run(15, lambda _: 6000.0)
    assert site.status.warning == (
        "Fiat 500e lädt nicht, obwohl die Wallbox freigibt – im Auto kann eine Ladegrenze oder Abfahrtszeit eingestellt sein"
    )


@pytest.mark.parametrize(
    ("profile_id", "uids"),
    [
        pytest.param("ocpp/chargepoint", {"number.wb": "number.ocpp.cp1.maximum_current", "sensor.wb": "ocpp.cp1.status_connector.sensor"}, id="ocpp"),
        pytest.param("mennekes_amtron/charger", {"number.wb": "E3_hems_current_limit"}, id="mennekes"),
    ],
)
async def test_a_wallbox_set_to_16_a_is_given_back(library: ProfileLibrary, tmp_path: Path, profile_id: str, uids: dict[str, str]) -> None:
    """Home Assistant refuses more than the maximum of its number entity: the box would stay at 0 A."""
    house = House(profile_id.split("/")[0], {"number.wb": "0", "sensor.wb": "Charging"}, uids, maximum={"number.wb": 16.0})
    access = house.controller(library.profiles[profile_id], tmp_path)._access_for(device_of(profile_id))

    calls, states = await access.plan("release", {})
    await access.run(calls, states)

    assert float(house.values["number.wb"]) == 16
