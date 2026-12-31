"""Consumers that follow the sun: how it is shared out, and that nothing swings in a closed loop."""

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sunflow.control.sun_shares import SURPLUS_START, SURPLUS_STOP, Consumer, SunShares, steady_powers

from tests.house import House, after, config_of, device_of, metered
from tests.test_control import NOW

MINIMUM = 4140.0


def _slot(pv: float, **more: float) -> SimpleNamespace:
    return SimpleNamespace(**({"pv_w": pv, "load_w": 0.0, "curtail_w": 0.0, "capped_w": 0.0} | more))


def _live(pv: float, grid: float = 0.0, battery: float = 0.0, **consumers: float) -> SimpleNamespace:
    return SimpleNamespace(pv_w=pv, grid_w=grid, battery_w=battery, consumers=consumers, missing=set())


def _consumer(
    device_id: str, planned: float, most: float = 11000.0, adjustable: bool = True, before_battery: bool = True
) -> Consumer:
    return Consumer(device_id=device_id, planned_w=planned, max_w=most, adjustable=adjustable, before_battery=before_battery)


@pytest.mark.parametrize(
    ("pv", "export", "targets"),
    [
        pytest.param(10000, 0, (5000, 4000), id="as-planned"),
        pytest.param(12000, 0, (7000, 4000), id="more-sun-goes-to-the-first"),
        # The first one takes 11 kW at most, the rest goes on to the second
        pytest.param(18000, 0, (11000, 6000), id="more-than-the-first-can-take"),
        pytest.param(8000, 0, (5000, 2000), id="less-sun-is-taken-from-the-last"),
        pytest.param(4000, 0, (3000, 0), id="less-than-the-last-had"),
        pytest.param(8000, 1500, (5000, 3500), id="less-sun-is-missing-in-the-export-first"),
    ],
)
def test_sun_that_differs_from_the_plan_is_shared_by_rank(pv: float, export: float, targets: tuple[float, float]) -> None:
    """The difference counts once, not for every consumer."""
    shares = SunShares()
    consumers = [_consumer("a", 5000, before_battery=False), _consumer("b", 4000, before_battery=False)]

    shares.begin(_live(pv), _slot(10000, load_w=1000, export_w=export), consumers, NOW)

    assert (shares.planned("a")[0], shares.planned("b")[0]) == targets


def test_with_less_sun_the_battery_gives_way_to_those_before_it() -> None:
    """The first consumer keeps its power, the one after the battery does not."""
    shares = SunShares()
    consumers = [_consumer("a", 5000), _consumer("b", 4000, before_battery=False)]

    shares.begin(_live(11000, battery=1000, a=5000, b=4000), _slot(13000, load_w=1000), consumers, NOW)

    assert (shares.planned("a")[0], shares.planned("b")[0]) == (5000, 2000)


@pytest.mark.parametrize(
    ("slot", "steady"),
    [
        pytest.param(_slot(10000, load_w=1000), (0, 0), id="all-from-the-sun"),
        pytest.param(_slot(7000, load_w=1000), (0, 3000), id="the-last-one-partly-from-the-grid"),
        pytest.param(_slot(0, load_w=1000), (5000, 4000), id="at-night"),
        pytest.param(_slot(10000, load_w=1000, heat_w={"hp": 2000.0}), (0, 2000), id="the-heat-pump-comes-first"),
        # PV is limited away: the meter shows no surplus although there is more sun than the plan can use
        pytest.param(_slot(10000, load_w=1000, curtail_w=500), (5000, 4000), id="curtailed"),
    ],
)
def test_planned_power_that_is_not_from_the_sun_is_held(slot: Any, steady: tuple[float, float]) -> None:
    """What the plan buys or takes from the battery does not depend on the sun."""
    assert tuple(steady_powers(slot, [_consumer("a", 5000), _consumer("b", 4000)]).values()) == steady


@pytest.mark.parametrize(
    ("planned", "adjustable", "follows"),
    [
        pytest.param(5000, True, True, id="from-the-sun"),
        pytest.param(0, True, False, id="not-planned"),
        pytest.param(5000, False, False, id="regulates-itself"),
    ],
)
def test_who_follows_the_sun(planned: float, adjustable: bool, follows: bool) -> None:
    """Only a planned consumer whose power Sunflow sets."""
    shares = SunShares()
    shares.begin(_live(9000), _slot(9000), [_consumer("a", planned, adjustable=adjustable)], NOW)
    assert shares.follows("a") is follows


def test_a_consumer_from_the_grid_does_not_follow() -> None:
    """Cheap night hours: the car charges with what the plan gives it, whatever the meter shows."""
    shares = SunShares()
    shares.begin(_live(200, grid=11500), _slot(0), [_consumer("a", 11000)], NOW)
    assert not shares.follows("a")


@pytest.mark.parametrize(
    ("live", "room"),
    [
        # What the consumer takes now is available to it, whatever the house does
        pytest.param(_live(9000, grid=-2000, a=4000, b=0), 6300, id="exported"),
        pytest.param(_live(9000, grid=1500, a=4000, b=0), 2800, id="bought"),
        pytest.param(_live(9000, battery=3000, a=4000, b=0), 7300, id="the-battery-comes-after-it"),
        pytest.param(_live(9000, battery=-3000, a=4000, b=0), 1300, id="the-battery-helps-out"),
        # The second consumer follows as well and stands behind it: its share is there for the first
        pytest.param(_live(9000, a=4000, b=2000), 6300, id="the-one-behind-gives-way"),
        pytest.param(_live(9000, grid=9000, a=4000, b=0), 300, id="no-sun-left"),
    ],
)
def test_room_is_what_the_meter_shows(live: Any, room: float) -> None:
    """The most a planned consumer may take: the sun there is for it and a small margin."""
    shares = SunShares()
    consumers = [_consumer("a", 5000), _consumer("b", 4000)]
    shares.begin(live, _slot(9000), consumers, NOW)
    shares.decided("a", 4000, follows=True)
    shares.decided("b", 2000, follows=True)

    shares.begin(live, _slot(9000), consumers, after(1))

    assert shares.planned("a")[1] == room


def test_what_one_consumer_was_given_is_gone_for_the_next() -> None:
    """The meter does not show it yet in the same minute."""
    shares = SunShares()
    shares.begin(_live(9000, grid=-9000), _slot(0), [_consumer("a", 0), _consumer("b", 0)], NOW)
    assert shares.spare("a") == 9000

    shares.decided("a", 5000, follows=True)

    assert shares.spare("b") == 4000


@pytest.mark.parametrize(
    ("planned", "spare"),
    [
        # Nobody planned it for the second either: the first one has the right to it
        pytest.param(0, 6500, id="not-planned-for-the-other-either"),
        pytest.param(4000, 2500, id="only-what-the-other-takes-beyond-its-plan"),
        pytest.param(7000, 500, id="the-other-takes-less-than-planned"),
    ],
)
def test_sun_planned_for_another_consumer_is_not_spare(planned: float, spare: float) -> None:
    """The plan gave it to that one; what goes beyond the plan belongs to the first in order."""
    shares = SunShares()
    consumers = [_consumer("a", 0), _consumer("b", planned)]
    shares.decided("b", 6000, follows=True)

    shares.begin(_live(9000, grid=-500, a=0, b=6000), _slot(9000), consumers, NOW)

    assert shares.spare("a") == spare


def test_a_consumer_handed_back_no_longer_gives_way() -> None:
    """It regulates itself; what it takes is gone for the others."""
    shares = SunShares()
    consumers = [_consumer("a", 0), _consumer("b", 0)]
    shares.decided("b", 6000, follows=True)
    shares.decided("b", None)

    shares.begin(_live(9000, grid=-500, a=0, b=6000), _slot(9000), consumers, NOW)

    assert shares.spare("a") == 500


@pytest.mark.parametrize(
    ("measured", "spare"),
    [
        # It is starting up: the power it was given a minute ago is still to come
        pytest.param({"a": 1000.0}, 5000, id="ramping-up"),
        pytest.param({"a": 5000.0}, 5000, id="at-its-power"),
        # A car that is full takes nothing any more: not counted again every minute
        pytest.param({"a": 0.0}, 5000, id="takes-nothing"),
    ],
)
def test_power_set_before_is_not_counted_again(measured: dict[str, float], spare: float) -> None:
    """Only the change of this step counts; the meter shows the rest."""
    shares = SunShares()
    consumers = [_consumer("a", 0), _consumer("b", 0)]
    shares.begin(_live(9000, grid=-10000), _slot(0), consumers, NOW)
    shares.decided("a", 5000)

    shares.begin(_live(9000, grid=-5000, **measured), _slot(0), consumers, after(1))
    shares.decided("a", 5000)

    assert shares.spare("b") == spare


@pytest.mark.parametrize("measured", [pytest.param({"a": 0.0, "b": 0.0}, id="measured"), pytest.param({}, id="not-measured")])
def test_a_step_right_after_the_last_one_decides_the_same(measured: dict[str, float]) -> None:
    """The user changed something ten seconds later: the meter still shows the time before the last step."""
    shares = SunShares()
    consumers = [_consumer("a", 0), _consumer("b", 0)]
    seen = []
    for seconds in (0, 10):
        shares.begin(_live(9000, grid=-9000, **measured), _slot(0), consumers, NOW + timedelta(seconds=seconds))
        first = shares.spare("a")
        shares.decided("a", 5000)
        seen.append((first, shares.spare("b")))

    assert seen == [(9000, 4000), (9000, 4000)]


@pytest.mark.parametrize("measured", [pytest.param({"a": 8000.0, "b": 0.0}, id="measured"), pytest.param({}, id="not-measured")])
def test_power_given_up_a_moment_ago_is_free_for_the_next(measured: dict[str, float]) -> None:
    """Lowered from 8 to 5 kW ten seconds ago, which the meter does not show yet."""
    shares = SunShares()
    consumers = [_consumer("a", 0), _consumer("b", 0)]
    shares.decided("a", 8000)
    seen = []
    for seconds in (0, 10):
        shares.begin(_live(9000, grid=0, **measured), _slot(0), consumers, NOW + timedelta(seconds=seconds))
        shares.decided("a", 5000)
        seen.append(shares.spare("b"))

    assert seen == [3000, 3000]


def test_the_age_of_the_reading_counts() -> None:
    """A reading from before the last change does not show it, however late the step comes."""
    shares = SunShares()
    consumers = [_consumer("a", 0), _consumer("b", 0)]
    for at, minute in ((NOW, 0), (NOW, 0.9)):
        live = _live(9000, grid=-9000, a=0, b=0)
        live.at = at
        shares.begin(live, _slot(0), consumers, after(minute))
        shares.decided("a", 5000)

    assert shares.spare("b") == 4000


def test_an_unmeasured_consumer_counts_with_what_it_was_set_to() -> None:
    """Without a power sensor its own consumption would look like the house's."""
    shares = SunShares()
    shares.decided("a", 5000)

    shares.begin(_live(9000, grid=-500), _slot(0), [_consumer("a", 0)], NOW)

    assert shares.spare("a") == 5500


@pytest.mark.parametrize(
    ("before_battery", "battery", "spare"),
    [
        pytest.param(True, 3000, 4000, id="before-the-battery"),
        pytest.param(False, 3000, 1000, id="after-the-battery"),
        # What the battery gives is no surplus for anybody
        pytest.param(True, -3000, -2000, id="battery-discharging"),
        pytest.param(False, -3000, -2000, id="battery-discharging-after-it"),
    ],
)
def test_spare_sun_and_the_battery(before_battery: bool, battery: float, spare: float) -> None:
    """What charges the battery is surplus only for a consumer before it."""
    shares = SunShares()
    shares.begin(_live(9000, grid=-1000, battery=battery), _slot(0), [_consumer("a", 0, before_battery=before_battery)], NOW)
    assert shares.spare("a") == spare


def test_no_meter_no_spare_sun_but_the_plan_goes_on() -> None:
    """Without live values nothing unplanned starts; a planned consumer runs as planned."""
    shares = SunShares()
    shares.begin(None, _slot(9000), [_consumer("a", 5000)], NOW)
    assert (shares.spare("a"), shares.planned("a")) == (0.0, (5000, None))


class Gated:
    """One consumer at the gate, minute by minute."""

    def __init__(self, planned: bool) -> None:
        """planned: with sun the plan gives it."""
        self.shares = SunShares()
        self.planned = planned
        self.power: float | None = None

    def run(self, *watts: float) -> list[float | None]:
        """The power it runs with in every minute, with this much sun."""
        powers = []
        for minute, power in enumerate(watts):
            running = self.power is not None
            self.power = self.shares.gate(
                "a", power, power, MINIMUM, after(minute), running, self.planned, on_spare=running and not self.planned
            )
            powers.append(self.power)
        return powers


def test_unplanned_sun_has_to_last() -> None:
    """Two minutes before it starts; a gap begins anew."""
    assert SURPLUS_START == timedelta(minutes=2)
    assert Gated(planned=False).run(6000, 6000, 1000, 6000, 6000, 6000) == [None, None, None, None, None, 6000]


def test_a_cloud_does_not_switch() -> None:
    """The smallest power for three minutes, then off; the sun has to last again before the next start."""
    assert SURPLUS_STOP == timedelta(minutes=3)
    powers = Gated(planned=True).run(6000, 1000, 1000, 6000, 1000, 1000, 1000, 1000, 6000, 6000, 6000)
    assert powers == [6000, MINIMUM, MINIMUM, 6000, MINIMUM, MINIMUM, MINIMUM, None, None, None, 6000]


def test_planned_keeps_its_smallest_power_with_half_of_it_from_the_sun() -> None:
    """As long as it takes; unplanned sun ends after three minutes."""
    dim = [6000.0, 6000.0, 6000.0, *[2100.0] * 6]
    assert Gated(planned=True).run(*dim)[-1] == MINIMUM
    assert Gated(planned=False).run(*dim)[-1] is None


@pytest.mark.parametrize(
    ("power", "room", "runs"),
    [
        pytest.param(4000, 9000, MINIMUM, id="enough-for-the-smallest-power"),
        pytest.param(4000, None, MINIMUM, id="not-measured"),
        pytest.param(4000, 4000, None, id="not-enough-sun"),
        pytest.param(1000, 9000, None, id="planned-far-below"),
    ],
)
def test_planned_just_below_the_smallest_power(power: float, room: float | None, runs: float | None) -> None:
    """It runs with the smallest power if there is enough for it."""
    assert SunShares().gate("a", power, room, MINIMUM, NOW, running=False, planned=True) == runs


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
        "phases": {"default": 3, "unit": ""}, "max_power": {"default": 11000, "unit": "W"},
        "min_current_a": {"default": 6, "unit": "A"}, "max_current_a": {"default": 16, "unit": "A"},
    },
}


class Loop:
    """Half an hour with the real controller: what the cars take shows in the next minute's meter reading."""

    def __init__(self, data_dir: Path, planned: dict[str, float], planned_pv: float, load: float = 800.0, **slot: float) -> None:
        """planned: power of every car, its name is its id."""
        self.names = list(planned)
        entities = {f"{kind}.{n}_{key}": value for n in planned for kind, key, value in (("select", "frc", "off"), ("number", "amp", "6"))}
        self.house = House("box", entities, owners={e: e.split(".")[1].split("_")[0] for e in entities})
        self.controller = self.house.controller(CHARGER, data_dir)
        self.config = config_of(*(device_of("box", n, n, n) for n in planned))
        values = {"import_w": 0.0, "export_w": 0.0, "curtail_w": 0.0, "load_w": load} | slot
        start = NOW - timedelta(hours=1)
        slots = [
            SimpleNamespace(
                start=start + timedelta(hours=6 * i), end=start + timedelta(hours=6 * (i + 1)), action="auto", action_power_w=None,
                flex_w=dict(planned), pv_w=planned_pv, **values,
            )
            for i in (0, 1)
        ]
        flex = [
            SimpleNamespace(
                device_id=n, name=n, unknown_vehicle=False, fast=False, vehicle_id=None, vehicle_method="card", reason=None, need_wh=20000.0,
                current=40.0, target=80.0, min_soc_charge=False, soc_assumed=False,
            )
            for n in planned
        ]
        self.plan = SimpleNamespace(plan=SimpleNamespace(slots=slots), flex=flex, battery=SimpleNamespace(capacity_wh=10000.0))
        # Per minute: what every car takes, the battery and the grid
        self.taken: list[tuple[float, ...]] = []
        self.battery: list[float] = []
        self.grid: list[float] = []

    async def run(self, pv: Callable[[int], float], load: float = 800.0, measured: bool = True, battery_max: float = 0.0) -> None:
        """30 minutes with this PV and house consumption; the battery takes what is left, up to its maximum."""
        values = self.house.values
        for minute in range(30):
            taken = {n: float(values[f"number.{n}_amp"]) * 690 * (values[f"select.{n}_frc"] == "on") for n in self.names}
            left = pv(minute) - load - sum(taken.values())
            battery = max(min(left, battery_max), -battery_max)
            self.taken.append(tuple(taken.values()))
            self.battery.append(battery)
            self.grid.append(battery - left)
            live = SimpleNamespace(
                grid_w=metered(battery - left, minute), pv_w=pv(minute), battery_w=battery, soc_wh=5000.0, consumers=taken if measured else {},
                levels={}, missing=set(),
            )
            await self.controller.tick(self.config, self.plan, after(minute), self.house.snapshot(), after(minute), live)

    @property
    def bought_wh(self) -> float:
        """Energy from the grid."""
        return sum(max(w, 0.0) for w in self.grid) / 60


async def test_steady_when_the_house_takes_more_than_planned(tmp_path: Path) -> None:
    """2.5 kW less for the car: one power from then on, nothing bought."""
    loop = Loop(tmp_path, {"car": 7000}, 8000)
    await loop.run(lambda _: 8000, load=3500)

    assert set(loop.taken[1:]) == {(4140.0,)}
    assert loop.bought_wh == 0


async def test_clouds_do_not_switch_the_car_off(tmp_path: Path) -> None:
    """Two minutes of cloud in six: the smallest power until the sun is back."""
    loop = Loop(tmp_path, {"car": 7000}, 8000)
    await loop.run(lambda minute: 9000 if minute % 6 < 4 else 2500, load=600)

    assert min(loop.taken[1:]) == (4140.0,)


async def test_less_sun_for_two_cars_leaves_the_first_charging(tmp_path: Path) -> None:
    """3 kW missing are taken once, from the second car; its rest is too little to charge."""
    loop = Loop(tmp_path, {"a": 5000, "b": 4500}, 10500)
    await loop.run(lambda _: 7500)

    assert set(loop.taken[1:]) == {(5520.0, 0.0)}
    assert loop.bought_wh == 0


@pytest.mark.parametrize(
    ("priorities", "car", "battery"),
    [
        pytest.param(["car", "battery"], 4140, 60, id="car-first"),
        pytest.param(["battery", "car"], 0, 3000, id="battery-first"),
    ],
)
async def test_missing_sun_goes_by_the_priorities(tmp_path: Path, priorities: list[str], car: float, battery: float) -> None:
    """Planned: 4.1 kW for the car and 3 kW for the battery; 3 kW are missing."""
    loop = Loop(tmp_path, {"car": 4140}, 8000)
    loop.config.priorities = priorities
    await loop.run(lambda _: 5000, battery_max=3000)

    assert (loop.taken[-1], loop.battery[-1]) == ((car,), battery)


async def test_two_cars_do_not_take_the_same_unplanned_sun(tmp_path: Path) -> None:
    """10 kW nobody planned: the first car gets them, the second one does not start on top."""
    loop = Loop(tmp_path, {"a": 0, "b": 0}, 500)
    await loop.run(lambda _: 11000)

    assert loop.taken[-1] == (9660.0, 0.0)
    assert loop.bought_wh == 0


async def test_unmeasured_car_does_not_swing(tmp_path: Path) -> None:
    """What it was set to stands in for the reading."""
    loop = Loop(tmp_path, {"car": 0}, 500)
    await loop.run(lambda _: 7000, measured=False)

    assert set(loop.taken[4:]) == {(5520.0,)}
    assert loop.bought_wh == 0


async def test_full_power_from_the_sun_follows_it_as_well(tmp_path: Path) -> None:
    """Planned with 11 kW at noon, 5 kW less sun than forecast: nothing is bought for the difference."""
    loop = Loop(tmp_path, {"car": 11000}, 12000)
    await loop.run(lambda _: 7000)

    assert set(loop.taken[1:]) == {(6210.0,)}
    assert loop.bought_wh < 10


async def test_full_power_is_held_where_the_plan_limits_pv(tmp_path: Path) -> None:
    """Negative prices: the PV shows less because it is limited, not because there is no sun."""
    loop = Loop(tmp_path, {"car": 11000}, 14000, curtail_w=2000.0)
    await loop.run(lambda _: 4000)

    assert set(loop.taken[1:]) == {(11040.0,)}


async def test_unplanned_charging_ends_without_live_values(tmp_path: Path) -> None:
    """The meter no longer answers: nothing says there is sun left, and the control goes on."""
    loop = Loop(tmp_path, {"car": 0}, 500)
    await loop.run(lambda _: 7000)
    assert loop.house.values["select.car_frc"] == "on"

    for minute in range(30, 35):
        await loop.controller.tick(loop.config, loop.plan, after(minute), loop.house.snapshot(), after(minute), None)

    assert loop.house.values["select.car_frc"] == "off"
    assert loop.controller.statuses["car"].error is None
