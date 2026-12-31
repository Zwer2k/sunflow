"""An own consumer with a daily need (e.g. a pool pump) gets it once a day, however often Sunflow plans anew."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sunflow.config.models import DeviceConfig, FlexSettings, RoleOverride, SunflowConfig
from sunflow.control.controller import DeviceControl
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.optimizer import BatterySpec, Settings, SlotInput, optimize
from sunflow.planning.plan import flex_loads
from sunflow.shadow.runner import consumer_powers
from sunflow.shadow.store import Sample, ShadowStore, SlotRecorder, consumed_wh

from tests.house import House, config_of, plan_of
from tests.test_control import NOW

BERLIN = ZoneInfo("Europe/Berlin")
SLOT = timedelta(minutes=15)
# Nine in the morning
START = datetime(2026, 10, 29, 9, tzinfo=BERLIN).astimezone(UTC)
NEED_WH = 3000.0


def _pump(**roles: str) -> DeviceConfig:
    """A pump of 1 kW on a switched socket that needs 3 kWh a day."""
    return DeviceConfig(
        id="pump", ha_device_id="", profile="generic/switch", profile_version=1, name="Poolpumpe",
        role_overrides={role: RoleOverride(entity_id=entity) for role, entity in {"switch": "switch.pump", **roles}.items()},
        parameters={"max_power": 1000, "daily_energy_wh": NEED_WH},
    )


def _loads(library: ProfileLibrary, start: datetime, consumed: Callable[[str, datetime], float], ready_by: str | None, hours: int = 26) -> Any:
    snapshot = Snapshot(
        entries=[], devices=[], entities=[], energy_prefs=None, states={"switch.pump": {"state": "off", "attributes": {}}},
    )
    config = SunflowConfig(devices=[_pump()], planning={"pump": FlexSettings(ready_by=ready_by)})
    loads, (info,), _, _ = flex_loads(
        config, library.profiles, snapshot, [start + i * SLOT for i in range(hours * 4)], BERLIN, consumed=consumed
    )
    return loads, info


@pytest.mark.parametrize(
    ("pv_w", "soc_wh", "ready_by", "slots"),
    [
        pytest.param(4000.0, 1000.0, None, 60, id="a-lot-of-sun-until-midnight"),
        pytest.param(0.0, 4000.0, None, 60, id="with-the-home-battery"),
        pytest.param(0.0, 1000.0, "18:00", 36, id="from-the-grid-by-six"),
        pytest.param(0.0, 1000.0, None, 60, id="from-the-grid"),
    ],
)
def test_the_need_of_a_day_is_met_once(library: ProfileLibrary, pv_w: float, soc_wh: float, ready_by: str | None, slots: int) -> None:
    """A new plan every quarter hour: three hours of the pump until midnight or the set time, not more and not less."""
    rows: list[dict[str, Any]] = []
    for now in (START + i * SLOT for i in range(slots)):
        inputs = [SlotInput(start=now + i * SLOT, pv_w=pv_w, load_w=500.0, price=0.32, feed_in=0.08) for i in range(104)]
        battery = BatterySpec(
            capacity_wh=10000, soc_wh=soc_wh, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000,
            wear_ct_per_kwh=2,
        )
        loads, _ = _loads(library, now, lambda device, since: consumed_wh(rows, None, device, since, now), ready_by)
        plan = optimize(inputs, battery, Settings(), loads)
        rows.append({"start": now.isoformat(), "actual_consumers": {"pump": plan.slots[0].flex_w.get("Poolpumpe", 0.0)}})

    assert sum(row["actual_consumers"]["pump"] for row in rows) / 4 == pytest.approx(NEED_WH, abs=130)


@pytest.mark.parametrize(
    ("now", "ready_by", "begins", "ends"),
    [
        pytest.param("2026-10-29 09:00", None, "2026-10-29 00:00", "2026-10-30 00:00", id="until-midnight"),
        pytest.param("2026-10-29 09:00", "18:00", "2026-10-28 18:00", "2026-10-29 18:00", id="before-the-set-time"),
        pytest.param("2026-10-29 19:00", "18:00", "2026-10-29 18:00", "2026-10-30 18:00", id="after-the-set-time"),
        pytest.param("2026-10-30 00:00", None, "2026-10-30 00:00", "2026-10-31 00:00", id="at-midnight"),
        # 25 hours, as the clock goes back
        pytest.param("2026-10-25 09:00", None, "2026-10-25 00:00", "2026-10-26 00:00", id="clock-changes"),
    ],
)
def test_the_day_of_a_consumer(library: ProfileLibrary, now: str, ready_by: str | None, begins: str, ends: str) -> None:
    """Its day goes from one set time to the next, else from midnight to midnight."""
    asked: list[datetime] = []

    def consumed(device_id: str, since: datetime) -> float:
        asked.append(since)
        return 1200.0

    _, info = _loads(library, datetime.fromisoformat(now).replace(tzinfo=BERLIN), consumed, ready_by)

    assert asked == [datetime.fromisoformat(begins).replace(tzinfo=BERLIN)]
    assert info.deadline == datetime.fromisoformat(ends).replace(tzinfo=BERLIN)
    assert (info.need_wh, info.taken_wh, info.daily_wh) == (NEED_WH - 1200, 1200, NEED_WH)


@pytest.mark.parametrize(
    ("hours", "planned", "reason"),
    [
        # Until midnight only: there is nothing left to plan
        pytest.param(15, [], "Tagesbedarf für heute gedeckt", id="today-only"),
        # The prices of tomorrow are known: its need is planned already
        pytest.param(39, [0.0], None, id="with-tomorrow"),
    ],
)
def test_a_met_need_waits_for_the_next_day(library: ProfileLibrary, hours: int, planned: list[float], reason: str | None) -> None:
    """More than the daily need is not asked for, even when it took more than that."""
    loads, info = _loads(library, START, lambda device, since: NEED_WH + 200, None, hours)

    assert [load.energy_wh for load in loads] == planned
    assert info.reason == reason


def test_what_was_taken_since_then(tmp_path: Path) -> None:
    """The stored quarter hours, a part of the one the day began in, and the running one so far."""
    store = ShadowStore(tmp_path)
    sample = {"soc_wh": None, "battery_w": None, "grid_w": None, "pv_w": None, "load_w": None}
    for index in range(3):
        start = START + index * SLOT
        store.store_actual(start, SlotRecorder(start=start, samples=[Sample(**sample, consumers={"pump": 1000.0})]).summary())
    running = SlotRecorder(start=START + 3 * SLOT, samples=[Sample(**sample, consumers={"pump": 600.0})])

    taken = consumed_wh(store.rows(START), running, "pump", START + timedelta(minutes=10), START + timedelta(minutes=50))
    store.close()

    # 5 + 15 + 15 minutes at 1 kW, 5 minutes at 600 W
    assert taken == pytest.approx(1000 * 35 / 60 + 600 * 5 / 60)


@pytest.mark.parametrize(
    ("capability", "readings", "expected", "missing"),
    [
        pytest.param("load", {}, 1000.0, set(), id="not-measured"),
        pytest.param("load", {"power": 700.0}, 700.0, set(), id="measured"),
        # Its sensor is only away for a moment: the other minutes of the quarter hour count
        pytest.param("load", {"power": None}, 0.0, {"pump"}, id="sensor-silent"),
        # A car may take less than it is given
        pytest.param("loadpoint", {}, 0.0, {"pump"}, id="charger"),
    ],
)
def test_a_load_without_a_power_sensor(capability: str, readings: dict[str, float | None], expected: float, missing: set[str]) -> None:
    """Without a measurement it counts with the power Sunflow switched it on for."""
    config = SimpleNamespace(devices=[SimpleNamespace(id="pump", profile="p")])
    without: set[str] = set()

    powers = consumer_powers(config, {"p": {"capabilities": [capability]}}, lambda device: readings, without, {"pump": 1000.0})

    assert powers == {"pump": expected}
    assert without == missing


async def test_what_sunflow_switched_on(library: ProfileLibrary, tmp_path: Path) -> None:
    """Only a consumer switched on by the plan counts, with its full power."""
    house = House("shelly", {"switch.pump": "off"})
    controller = house.controller(library.profiles["generic/switch"], tmp_path)
    controller.statuses["other"] = DeviceControl(device_id="other", name="Andere", active=True, action="stop")
    before = controller.commanded()

    plan = plan_of({"flex_w": {"Poolpumpe": 1000.0}, "load_w": 500.0, "grid_w": 1500.0})
    await controller.tick(config_of(_pump().model_copy(update={"test_passed_at": NOW})), plan, NOW, house.snapshot(), NOW, None)

    assert before == {}
    assert house.values["switch.pump"] == "on"
    assert controller.commanded() == {"pump": 1000.0}
