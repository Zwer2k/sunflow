"""Writing to the heat pump for real (design/heat_pump.md, 4, 12).

The user's switch per heat pump (DeviceConfig.flow_active, default off); taking over with the integral part
of the correction at 0; the set value (EEPROM, EepromGuard) and the block go to the heat pump through a fake Home
Assistant; a failed write is taken back; the check after adopt_delay; switching off resets nothing. The
acceptance is a simulation with a simple HPSU (section 14): it takes Max T-Vorlauf over after 60 s, starts
and stops by the 3 K rules, jumps after a start and follows the room thermostat block. Nothing here talks to
a real heat pump.
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sunflow.api.heat_pump import router
from sunflow.config.models import DeviceConfig, HouseSettings, Room, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.devices.executor import EepromGuard
from sunflow.ha import HATimeout
from sunflow.heat_pump.active import ADOPTED, LIMITED, MISSING, AdoptCheck, WriteTargets, Written, write_targets
from sunflow.heat_pump.budget import EepromLog, VirtualLog
from sunflow.heat_pump.guard import FOREIGN
from sunflow.heat_pump.learned import Learned
from sunflow.heat_pump.limits import ControlSettings
from sunflow.heat_pump.samples import Minute
from sunflow.heat_pump.shadow import FlowShadow
from sunflow.heat_pump.state_store import HeatPumpStateStore
from sunflow.heat_pump.states import HeatingTracker, Reading, StateSettings

NOW = datetime(2026, 11, 21, 12, tzinfo=UTC)
LEARNED = Learned(computed_at=NOW, steady_swing=0.5, survived=2.0, stopped=3.0, start_margin=3.5)
MIN = timedelta(minutes=1)
PROFILE = "daikin_heat_pump_control/rocon"
ROOM = "sensor.wohnzimmer"
SETPOINT_ENTITY = "number.daikin_can_max_target_flow_temp"
BLOCK_ENTITY = "switch.daikin_can_room_therm"
TARGETS = WriteTargets(setpoint_entity=SETPOINT_ENTITY, block_entity=BLOCK_ENTITY, block_on="on", block_off="off")
SETTINGS = ControlSettings(step=0.1, entity_min=20.0, entity_max=90.0, labels={"max_flow_setpoint": "Max T-Vorlauf"})


@dataclass
class Hpsu:
    """A simple HPSU in fixed mode: Max T-Vorlauf taken over after the delay, the effective setpoint at most
    its own limit (T-Vorlauf Tag), 3 K start/stop, a jump after the start, cooling in pauses and while blocked."""

    max_setpoint: float = 31.0
    tv: float = 30.0
    compressor: bool = True
    blocked: bool = False
    cap: float = 40.0
    delay: timedelta = timedelta(seconds=60)
    jump_k: float = 4.0
    cool_k: float = 0.3
    # Share of the way to its setpoint Tv makes each minute
    follow: float = 0.5
    pending: tuple[float, datetime] | None = None
    started_at: datetime | None = None
    stops: list[datetime] = field(default_factory=list)
    shown_setpoint: float | None = None
    # Writes the heat pump ignores (lost on the bus)
    lose_writes: bool = False
    # Shows an error code of a fault
    fault: bool = False
    # Has a block input Sunflow can switch
    has_block: bool = True

    @property
    def effective(self) -> float:
        return min(self.max_setpoint, self.cap)

    def write(self, value: float, at: datetime) -> None:
        if not self.lose_writes:
            self.pending = (value, at)

    def step(self, now: datetime) -> None:
        if self.pending is not None and now - self.pending[1] >= self.delay:
            self.max_setpoint, self.pending = self.pending[0], None
        if self.blocked:
            self.compressor = False
        if self.compressor:
            since = now - self.started_at if self.started_at else timedelta(hours=1)
            if since <= MIN:
                self.tv += self.jump_k
            else:
                self.tv += (self.effective - 0.5 - self.tv) * self.follow
            if self.tv >= self.effective + 3.0:
                self.compressor = False
                self.stops.append(now)
        else:
            self.tv = max(22.0, self.tv - self.cool_k)
            if not self.blocked and self.effective >= self.tv + 3.0:
                self.compressor, self.started_at = True, now

    def reading(self) -> Reading:
        return Reading(
            program="heating", activity="heating" if self.compressor else "idle", strategy="fixed", setpoint_kind="direct", setpoint_role="max_flow_setpoint",
            blocked=self.blocked and self.has_block,
            error="e9001" if self.fault else "err_0", fault=self.fault, compressor=self.compressor, compressor_since=NOW - timedelta(hours=1), activity_since=NOW - timedelta(hours=1),
            values={
                "flow_temperature": round(self.tv, 1), "flow_setpoint": self.effective,
                "max_flow_setpoint": self.max_setpoint if self.shown_setpoint is None else self.shown_setpoint, "bypass_valve": 0.0,
                # Slope 1 of the heat pump's curve: flow target = 21 + (21 − outside) at the default setpoint
                "heating_curve_slope": 1.0,
            },
        )


class FakeHA:
    """Home Assistant as far as writing goes: the calls, applied to the HPSU."""

    def __init__(self, hpsu: Hpsu) -> None:
        self.hpsu = hpsu
        self.calls: list[tuple[str, str, dict[str, Any], str]] = []
        self.fail = False
        # No answer in time: the write may have gone through or not
        self.timeout = False
        # Setting the block arrives, but the answer does not
        self.block_on_unanswered = False
        self.unavailable: set[str] = set()
        self.attempts = 0
        self.now = NOW

    async def get_state(self, entity_id: str) -> dict[str, Any] | None:
        shown = {SETPOINT_ENTITY: str(self.hpsu.max_setpoint), BLOCK_ENTITY: "on" if self.hpsu.blocked else "off"}
        return {"entity_id": entity_id, "state": "unavailable" if entity_id in self.unavailable else shown[entity_id]}

    async def call_service(self, domain: str, service: str, data: dict[str, Any] | None = None,
                           target: dict[str, Any] | None = None, return_response: bool = False) -> None:
        self.attempts += 1
        if self.timeout:
            raise HATimeout("No answer to call_service within 30 s")
        if self.fail:
            raise RuntimeError("node away")
        entity = (target or {})["entity_id"]
        self.calls.append((domain, service, dict(data or {}), entity))
        if entity == SETPOINT_ENTITY:
            self.hpsu.write(float((data or {})["value"]), self.now)
        elif entity == BLOCK_ENTITY:
            self.hpsu.blocked = service == "turn_on"
            if self.block_on_unanswered and service == "turn_on":
                raise HATimeout("No answer to call_service within 30 s")


class Plant:
    """FlowShadow on one heat pump with the HPSU behind a fake Home Assistant, minute by minute."""

    def __init__(self, tmp_path: Path, hpsu: Hpsu | None = None, room: float = 21.0, block: bool = True) -> None:
        self.hpsu = hpsu or Hpsu(has_block=block)
        # Without a block (other makes): switched off by the lowest set value
        self.targets = TARGETS if block else WriteTargets(setpoint_entity=SETPOINT_ENTITY)
        # (its lowest value 15 °C + the learned restart margin 3.5 K stay below the room)
        self.settings = SETTINGS if block else replace(SETTINGS, has_block=False, entity_min=15.0)
        self.ha = FakeHA(self.hpsu)
        self.tmp_path = tmp_path
        self.device = DeviceConfig(id="hp", ha_device_id="dev", profile=PROFILE, profile_version=3, name="HPSU CAN")
        self.config = SunflowConfig(devices=[self.device], house=HouseSettings(rooms=[Room(entity_id=ROOM)]))
        # Sunflow controls (main switch); writing to the heat pump also needs the device's switch
        self.config.control.enabled = True
        self.flow = FlowShadow(HeatPumpStateStore(tmp_path), self.ha, tmp_path)
        # What the HPSU has shown: Tv swings 0.5 K, the compressor ran through 2 K above the setpoint and stopped
        # at 3 K; it started with the set value 3.5 K above the colder of flow and return
        self.flow.set_learned("hp", LEARNED)
        self.tracker = HeatingTracker(StateSettings(
            settle_after_bypass=timedelta(0), frozen_after={"hot_water": timedelta(minutes=10)}, deadband=0.5,
            self_limit_after=timedelta(minutes=5),
        ))
        self.room = room
        self.now = NOW
        self.notes: list[str] = []
        self.events: list[dict[str, Any]] = []
        self.flows: list[dict[str, Any]] = []
        # Outside temperature: with slope 1 and room setpoint 21 °C the flow target is 42 − outside
        self.outside = 11.0

    async def minute(self, hpsu_steps: bool = True) -> dict[str, Any]:
        if hpsu_steps:
            self.hpsu.step(self.now)
        self.ha.now = self.now
        reading = self.hpsu.reading()
        evaluation = self.tracker.evaluate(reading, self.now, True)
        minute = Minute(at=self.now, reading=reading, evaluation=evaluation, heat_w=None, heat_source=None, outside_c=self.outside,
                        rooms={}, control=self.settings, targets=self.targets)
        states = {ROOM: {"state": str(self.room), "last_updated": self.now.isoformat()}}
        await self.flow.tick(self.config, states, {"hp": (self.device, minute)}, self.now)
        self.notes += [m for _, m, _ in self.flow.notes]
        self.events += [e for _, e in self.flow.source_events]
        self.flow.notes, self.flow.source_events = [], []
        status = self.flow.flow_status("hp")
        assert status is not None
        self.flows.append(status)
        self.now += MIN
        return status

    def target(self, flow_c: float) -> None:
        """Outside temperature for a flow target of the curve, at once (no averaging over the last minutes)."""
        self.outside = 42.0 - flow_c
        self.flow._outside.pop("hp", None)

    async def run(self, minutes: int) -> dict[str, Any]:
        status: dict[str, Any] = {}
        for _ in range(minutes):
            status = await self.minute()
        return status

    def writes(self, shadow: bool | None = False) -> list[tuple[str, Any]]:
        return [(e["reason"], e.get("value_c", e.get("block"))) for e in self.events
                if e["kind"] == "write" and (shadow is None or e["shadow"] is shadow)]

    def eeprom_times(self) -> list[datetime]:
        return EepromGuard(self.tmp_path, 72).times(SETPOINT_ENTITY)


# The switch


def test_switch_is_off_by_default_and_only_true_switches_it_on() -> None:
    assert DeviceConfig(ha_device_id="x", profile=PROFILE, profile_version=3, name="HPSU").flow_active is False
    for value in ("true", 1, "on", None):
        assert DeviceConfig(ha_device_id="x", profile=PROFILE, profile_version=3, name="HPSU", flow_active=value).flow_active is False
    assert DeviceConfig(ha_device_id="x", profile=PROFILE, profile_version=3, name="HPSU", flow_active=True).flow_active is True


def test_write_targets_from_the_profile(library: Any) -> None:
    entities = {"max_flow_setpoint": SETPOINT_ENTITY, "heating_block": BLOCK_ENTITY}

    targets = write_targets(library.profiles[PROFILE], entities)

    assert targets == WriteTargets(setpoint_entity=SETPOINT_ENTITY, setpoint_storage="eeprom", block_entity=BLOCK_ENTITY, block_on="on", block_off="off")
    setpoint = targets.setpoint_call(32.5)
    assert setpoint is not None and (setpoint.domain, setpoint.service, setpoint.data, setpoint.storage) == ("number", "set_value", {"value": 32.5}, "eeprom")
    block = targets.block_call(True)
    assert block is not None and (block.domain, block.service, block.data, block.storage) == ("switch", "turn_on", {}, "volatile")
    # A select as block is written with the profile's key; a sensor where the number should be: no setpoint target
    select = write_targets(library.profiles[PROFILE], {"max_flow_setpoint": "sensor.x", "heating_block": "select.block"})
    assert select.setpoint_entity is None
    off = select.block_call(False)
    assert off is not None and (off.domain, off.service, off.data) == ("select", "select_option", {"option": "off"})


async def test_shadow_writes_nothing(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await plant.run(5)
    plant.target(33.0)
    status = await plant.run(3)

    assert plant.ha.calls == []
    assert status["setpoint"]["mode"] == "shadow" and status["target_c"] == 33.0
    assert [r for r, _ in plant.writes(shadow=True)] == ["normal"]
    assert plant.eeprom_times() == []


# Taking over


async def test_switching_on_starts_the_integral_part_at_zero(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    # The curve asks for 30.6 °C, the heat pump runs at 31 °C
    plant.target(30.6)
    await plant.run(5)
    # An integral part run up in the shadow, a virtual write in the guard
    plant.flow._correction("hp").value_k = 2.0
    plant.flow.guard("hp").written_c = 35.0
    plant.device.flow_active = True
    taken = await plant.minute()

    # The flow target is the curve from the first minute, whatever the shadow had run up to
    assert (taken["integral_k"], taken["correction_k"]) == (0.0, 0.0) and taken["target_c"] == pytest.approx(30.6)
    assert taken["setpoint"]["mode"] == "active"
    # The guard starts from the real Max T-Vorlauf, without time or reason; within the deadband nothing is written
    assert (taken["setpoint"]["written_c"], taken["setpoint"]["written_at"], taken["setpoint"]["written_reason"]) == (31.0, None, None)
    assert plant.ha.calls == []
    assert any("Lernen + Regeln eingeschaltet" in n for n in plant.notes)
    assert any("übernimmt die Wärmepumpe: Max T-Vorlauf 31" in n for n in plant.notes)
    # The flags survive a restart: no second takeover
    stored = HeatPumpStateStore(tmp_path).devices["hp"]
    assert (stored["active"], stored["writing"], stored["correction"]) == (True, True, 0.0)
    # The next minutes go on from there
    again = await plant.minute()
    assert again["integral_k"] == 0.0 and plant.ha.calls == []


async def test_takeover_writes_the_flow_target_when_the_heat_pump_was_set_elsewhere(tmp_path: Path) -> None:
    """The heat pump runs at 31 °C, the curve asks for 29 °C: Sunflow writes it, it does not keep the value found."""
    plant = Plant(tmp_path)
    plant.target(29.0)
    await plant.run(3)
    plant.device.flow_active = True
    taken = await plant.minute()

    assert (taken["integral_k"], taken["target_c"]) == (0.0, pytest.approx(29.0))
    assert plant.writes() == [("normal", 29.0)]
    assert plant.ha.calls == [("number", "set_value", {"value": 29.0}, SETPOINT_ENTITY)]


async def test_takeover_with_a_foreign_block_keeps_it(tmp_path: Path) -> None:
    plant = Plant(tmp_path, Hpsu(blocked=True, compressor=False))
    await plant.run(3)
    plant.device.flow_active = True
    status = await plant.minute()

    guard = plant.flow.guard("hp")
    assert (guard.block, guard.block_reason) == (True, FOREIGN)
    assert status["guard"]["phase"] == "blocked"
    assert plant.ha.calls == []
    assert any("nicht von Sunflow: Sunflow hebt sie nicht auf" in n for n in plant.notes)


# Writing for real


async def test_a_real_write_goes_to_the_heat_pump_and_counts_in_eeprom(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)
    # Colder outside: the curve raises the flow target
    plant.target(33.0)
    await plant.run(2)

    assert plant.writes() == [("normal", 33.0)]
    assert plant.ha.calls == [("number", "set_value", {"value": 33.0}, SETPOINT_ENTITY)]
    assert len(plant.eeprom_times()) == 1
    assert isinstance(plant.flow.budget("hp").log, EepromLog)
    assert any(n.startswith("Max T-Vorlauf geschrieben: 33,0 °C (vorher 31,0 °C)") for n in plant.notes)
    # The change of the real value to it is Sunflow's own, not foreign; the heat pump takes it over after 60 s
    await plant.run(3)
    assert plant.hpsu.max_setpoint == 33.0
    assert [e for e in plant.events if e["kind"] == "foreign_write"] == []
    assert plant.flow.adopt_check("hp").state == ADOPTED
    budget = plant.flows[-1]["guard"]["budget"]
    assert (budget["virtual"], budget["used_hour"]) == (False, 1)


async def test_a_failed_write_is_taken_back_and_tried_again(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)
    plant.target(33.0)
    plant.ha.fail = True
    status = await plant.minute()

    assert plant.writes() == [] and plant.eeprom_times() == []
    assert status["setpoint"]["written_c"] == 31.0
    assert not any(n.startswith("Max T-Vorlauf geschrieben") for n in plant.notes)
    assert any(n.startswith("Max T-Vorlauf nicht geschrieben (node away)") for n in plant.notes)
    # Not tried again before the minimum spacing (5 min), noted once
    await plant.run(3)
    assert plant.ha.attempts == 1 and sum("nicht geschrieben" in n for n in plant.notes) == 1
    # Back: written once the spacing from the failure has passed
    plant.ha.fail = False
    await plant.minute()
    assert plant.writes() == []
    await plant.minute()
    assert plant.writes() == [("normal", 33.0)] and len(plant.eeprom_times()) == 1


async def test_failing_writes_are_tried_with_growing_spacing(tmp_path: Path) -> None:
    """5, then 10, then 20 minutes between tries while the heat pump keeps failing."""
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)
    plant.target(33.0)
    plant.ha.fail = True

    await plant.run(36)

    assert plant.ha.attempts == 4 and plant.writes() == []


async def test_a_write_without_answer_counts_in_the_eeprom_count(tmp_path: Path) -> None:
    """No answer in time: the value may have been stored, so it counts, and the next try waits."""
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)
    plant.target(33.0)
    plant.ha.timeout = True

    await plant.run(4)

    assert plant.ha.attempts == 1 and len(plant.eeprom_times()) == 1 and plant.writes() == []


async def test_eeprom_limit_refuses_the_write(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    guard = EepromGuard(tmp_path, 72)
    for _ in range(72):
        guard.record(SETPOINT_ENTITY, NOW - timedelta(days=2))
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)
    plant.target(33.0)
    await plant.minute()

    # The daily counter of EepromGuard is per date: the old writes are of today's file date
    assert plant.ha.calls == []
    assert any("Max T-Vorlauf nicht geschrieben" in n and "Schreiblimit für heute erreicht" in n for n in plant.notes)


async def test_not_taken_over_the_guard_follows_the_value_shown(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(6)
    plant.hpsu.lose_writes = True
    plant.target(33.0)
    await plant.run(3)

    assert plant.writes() == [("normal", 33.0)]
    assert plant.flow.adopt_check("hp").state == MISSING
    assert plant.flow.guard("hp").written_c == 31.0
    assert sum("nicht übernommen" in n for n in plant.notes) == 1
    # Tried again after the spacing; a second miss is not noted again
    await plant.run(6)
    assert plant.writes() == [("normal", 33.0), ("normal", 33.0)]
    assert sum("nicht übernommen" in n for n in plant.notes) == 1


def test_adopt_check_limited_while_heating() -> None:
    check = AdoptCheck()
    check.wrote(45.0, NOW, Written(value=45.0, step=0.1))
    reading = Reading(program="heating", activity="heating", strategy="fixed", setpoint_kind="direct", setpoint_role="max_flow_setpoint", compressor=True,
                      values={"max_flow_setpoint": 45.0, "flow_setpoint": 40.0, "bypass_valve": 0.0})

    early = check.step(NOW + timedelta(seconds=30), reading, 60, 0.5)
    hot_water = check.step(NOW + MIN, replace(reading, activity="hot_water", values={"max_flow_setpoint": 45.0, "flow_setpoint": 48.0, "bypass_valve": 100.0}), 60, 0.5)
    limited = check.step(NOW + 2 * MIN, reading, 60, 0.5)

    assert early.notes == [] and hot_water.notes == [] and check.state == LIMITED
    [(message, warn)] = limited.notes or []
    assert warn and "bleibt bei 40,0 °C" in message
    assert check.status() == {"value_c": 45.0, "written_at": NOW.isoformat(), "state": LIMITED, "missing": False,
                              "checked_at": (NOW + 2 * MIN).isoformat(), "effective_c": 40.0, "slope": None}


@pytest.mark.parametrize(
    ("blocked", "effective"),
    [
        pytest.param(True, 0.0, id="blocked: the heat pump shows 0"),
        pytest.param(False, 0.0, id="nothing requested: 0"),
    ],
)
def test_adopt_check_ignores_no_flow_setpoint(blocked: bool, effective: float) -> None:
    check = AdoptCheck()
    check.wrote(31.1, NOW, Written(value=31.1, step=0.1))
    reading = Reading(program="heating", activity="idle", strategy="fixed", setpoint_kind="direct", setpoint_role="max_flow_setpoint",
                      blocked=blocked, values={"max_flow_setpoint": 31.1, "flow_setpoint": effective, "bypass_valve": 0.0})

    result = check.step(NOW + 2 * MIN, reading, 60, 0.5)

    assert result.notes == [] and check.state != LIMITED


async def _warm_until_blocked(plant: Plant) -> None:
    """Sunflow controls, then the room is 0.6 K above its target: the flow target falls to the lowest set value,
    the set value follows above the shutdown bound, then the block."""
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(2)
    plant.room = 21.6
    await plant.run(55)


async def test_own_block_is_not_foreign_and_goes_to_the_heat_pump(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)

    assert ("switch", "turn_on", {}, BLOCK_ENTITY) in plant.ha.calls
    guard = plant.flow.guard("hp")
    assert (guard.block, guard.block_reason) == (True, "room_warm")
    assert plant.hpsu.blocked and not plant.hpsu.compressor
    assert any(n.startswith("Raumthermostat-Sperre gesetzt") for n in plant.notes)
    assert not any("nicht von Sunflow" in n for n in plant.notes)
    # Lowered first, down to the lowest set value, without the heat pump switching off by itself
    writes = plant.writes()
    lowered = [v for _, v in writes[:-1]]
    assert writes[-1] == ("block_on", True) and [r for r, _ in writes[:-1]] == ["normal"] * len(lowered)
    # Down to within the deadband of what the shutdown bound allows
    assert lowered == sorted(lowered, reverse=True) and len(lowered) >= 2 and 25.0 <= lowered[-1] <= 26.5
    assert plant.hpsu.stops == []
    # The block does not count in the EEPROM budget
    assert len(plant.eeprom_times()) == len(writes) - 1


async def test_own_block_released_by_someone_else(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    assert plant.flow.guard("hp").block is True
    plant.hpsu.blocked = False
    # Within the confirm time the own switch counts; after it the heat pump's state
    await plant.run(11)

    guard = plant.flow.guard("hp")
    assert guard.block is False and guard.block_reason is None
    assert sum("von außen aufgehoben" in n for n in plant.notes) == 1


# Switching off, mode off


async def test_switching_off_gives_the_own_block_back_and_resets_nothing_else(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.target(33.0)
    calls = len(plant.ha.calls)
    written = plant.hpsu.max_setpoint
    plant.device.flow_active = False
    status = await plant.run(30)

    # Only the block is released (the house would not be heated otherwise); Max T-Vorlauf stays as written
    assert plant.ha.calls[calls:] == [("switch", "turn_off", {}, BLOCK_ENTITY)]
    assert not plant.hpsu.blocked and plant.hpsu.max_setpoint == written
    assert plant.flow.guard("hp").off_real is False
    assert status["setpoint"]["mode"] == "shadow"
    assert any("Regeln ausgeschaltet" in n for n in plant.notes)
    assert any("wieder freigegeben" in n for n in plant.notes)
    assert isinstance(plant.flow.budget("hp").log, VirtualLog)
    assert HeatPumpStateStore(tmp_path).devices["hp"]["active"] is False


@pytest.mark.parametrize(
    "stop",
    [
        pytest.param("mode_off", id="mode_off"),
        pytest.param("main_switch", id="main_switch"),
        pytest.param("other_app", id="other_app"),
        pytest.param("fault", id="fault"),
    ],
)
async def test_own_block_is_given_back_when_sunflow_stops_controlling(tmp_path: Path, stop: str) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    assert plant.hpsu.blocked
    calls = len(plant.ha.calls)
    if stop == "mode_off":
        plant.config.house.climate.mode = "off"
    elif stop == "main_switch":
        plant.config.control.enabled = False
    elif stop == "other_app":
        plant.flow.halt = lambda: "Die App „Sunflow“ läuft ebenfalls."
    else:
        plant.hpsu.fault = True

    await plant.run(3)

    assert plant.ha.calls[calls:] == [("switch", "turn_off", {}, BLOCK_ENTITY)] and not plant.hpsu.blocked


async def test_main_switch_or_other_app_stop_every_write(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    plant.config.control.enabled = False
    plant.device.flow_active = True
    plant.target(33.0)
    status = await plant.run(10)

    assert plant.ha.calls == [] and status["setpoint"]["mode"] == "shadow"
    assert any("pausiert" in n and "Sunflow steuert" in n for n in plant.notes)
    plant.config.control.enabled = True
    plant.flow.halt = lambda: "Die App „Sunflow“ läuft ebenfalls."
    await plant.run(10)
    assert plant.ha.calls == []
    plant.flow.halt = None
    await plant.run(3)
    assert plant.ha.calls and any("läuft wieder" in n for n in plant.notes)


async def test_own_block_is_given_back_when_sunflow_stops_or_the_device_goes(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)

    await plant.flow.hand_back_all(plant.now)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").off_real is False
    # Blocked again, then the heat pump removed from the configuration
    plant.flow.guard("hp").block = None
    await plant.run(25)
    assert plant.hpsu.blocked
    plant.config.devices = []
    await plant.flow.tick(plant.config, {ROOM: {"state": str(plant.room), "last_updated": plant.now.isoformat()}}, {}, plant.now)
    assert not plant.hpsu.blocked


async def test_own_block_stays_own_after_a_restart(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    # Sunflow restarts: a new FlowShadow from the stored state
    plant.flow = FlowShadow(HeatPumpStateStore(tmp_path), plant.ha, tmp_path)
    plant.flow.set_learned("hp", LEARNED)

    await plant.run(2)

    guard = plant.flow.guard("hp")
    assert guard.block is True and guard.block_reason != FOREIGN and guard.off_real
    plant.room = 21.0
    await plant.run(25)
    assert not plant.hpsu.blocked


async def test_mode_off_writes_nothing_and_takes_over_anew(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await plant.run(3)
    plant.device.flow_active = True
    await plant.run(2)
    plant.config.house.climate.mode = "off"
    plant.target(34.0)
    plant.flow._correction("hp").value_k = 1.0
    status = await plant.run(10)

    assert plant.ha.calls == []
    assert status["guard"]["inactive"] == ["mode_off"]
    plant.config.house.climate.mode = "heat"
    back = await plant.minute()
    # Taken over anew: the integral part starts at 0 again, the flow target is the curve
    assert back["integral_k"] == 0.0 and back["target_c"] == pytest.approx(34.0)
    assert sum("Sunflow übernimmt die Wärmepumpe" in n for n in plant.notes) == 2


# Acceptance: simulation with the HPSU


async def test_simulation_block_pause_start_without_self_caused_shutdown(tmp_path: Path) -> None:
    """Running, the room gets warm: the set value is lowered in steps above the shutdown bound down to the
    lowest, then the block; the room cools again (release), the compressor stays off: Sunflow restarts it after
    5 minutes; all through the fake Home Assistant, within the budget, no shutdown by the heat pump itself."""
    plant = Plant(tmp_path, Hpsu(max_setpoint=27.0, tv=26.5, cool_k=0.02))
    plant.target(27.0)
    await plant.run(10)
    plant.device.flow_active = True
    await plant.run(10)
    plant.room = 21.6
    await plant.run(35)
    # Released after the block's minimum duration (20 min): the HPSU would not start on 25 °C by itself
    plant.room = 21.1
    await plant.run(80)

    setpoint_calls = [c for c in plant.ha.calls if c[3] == SETPOINT_ENTITY]
    block_calls = [c[1] for c in plant.ha.calls if c[3] == BLOCK_ENTITY]
    writes = plant.writes()
    assert block_calls == ["turn_on", "turn_off"]
    reasons = [r for r, _ in writes if r in ("normal", "start", "track")]
    # Lowered in three steps, one restart after the release, lowered to the flow target once it runs steadily
    assert reasons == ["normal", "normal", "normal", "start", "normal"]
    assert [v for _, v in writes[:3]] == [26.4, 25.6, 25.0]
    assert writes[3:] == [("block_on", True), ("block_off", False), ("start", 27.6), ("normal", 26.6)]
    restart = next(f for f in plant.flows if f["guard"]["phase"] == "restart")
    assert restart["guard"]["restart_at"] is not None
    assert len(setpoint_calls) == len(reasons) == len(plant.eeprom_times())
    assert plant.hpsu.stops == []
    assert [e for e in plant.events if e["kind"] == "foreign_write"] == []
    assert plant.hpsu.compressor and not plant.hpsu.blocked
    # The real write events carry shadow false; the budget counts them per hour
    assert all(e["shadow"] is False for e in plant.events if e["kind"] == "write")
    assert plant.flows[-1]["guard"]["budget"]["used_today"] == len(setpoint_calls)


async def test_simulation_probing_finds_where_the_heat_pump_stops_and_restarts_at_once(tmp_path: Path) -> None:
    """Nothing known yet about where the HPSU stops (Tv ≥ setpoint + 3 K), the room at its target: the set value
    lands two swings beyond the 2.5 K the compressor ran through, the HPSU switches off; Sunflow lowered just
    before, so it restarts at once."""
    plant = Plant(tmp_path, Hpsu(max_setpoint=35.0, tv=34.0, follow=0.1))
    plant.flow.set_learned("hp", Learned(computed_at=NOW, steady_swing=0.5, survived=2.5, start_margin=3.5))
    plant.target(35.0)
    await plant.run(5)
    plant.device.flow_active = True
    await plant.minute()
    # Taken over at 35 °C; then the curve asks for 29 °C
    plant.target(29.0)
    await plant.run(12)

    writes = [e for e in plant.events if e["kind"] == "write"]
    # 34.3 − (2.5 + 3 × 0.5) + 0.5; the restart from Tv (this HPSU shows no return) + start margin
    assert [(w["reason"], w["value_c"]) for w in writes[:2]] == [("normal", 30.8), ("start", 37.4)]
    [stop] = plant.hpsu.stops
    lowered, restarted = (datetime.fromisoformat(w["at"]) for w in writes[:2])
    assert lowered < stop <= lowered + 2 * MIN and stop <= restarted <= stop + 2 * MIN


# API


def _api(tmp_path: Path, library: Any, flow: Any, usable: bool = True, strategy: str = "fixed", sampled: bool = True) -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.profiles = library
    app.state.store = ConfigStore(tmp_path / "config", lambda: library.profiles)
    config = app.state.store.load()
    config.devices = [DeviceConfig(id="hp", ha_device_id="x", profile=PROFILE, profile_version=3, name="HPSU")]
    app.state.store.save(config)
    links = SimpleNamespace(usable=lambda device_id: usable, status=dict)
    status = {"hp": {"strategy": strategy}} if sampled else {}
    app.state.runner = SimpleNamespace(
        heat_pump=SimpleNamespace(flow=flow, status=lambda: status, links=links), shadow=None, request_replan=lambda: None
    )
    return TestClient(app)


@pytest.mark.parametrize(
    ("usable", "strategy", "sampled", "reason"),
    [
        pytest.param(False, "fixed", True, "incompatible", id="incompatible"),
        pytest.param(True, "fixed", False, "no_sample", id="no_sample"),
        pytest.param(True, "unknown", True, "strategy", id="strategy"),
    ],
)
def test_api_refuses_switching_on(tmp_path: Path, library: Any, usable: bool, strategy: str, sampled: bool, reason: str) -> None:
    flow = FlowShadow(HeatPumpStateStore(tmp_path))
    client = _api(tmp_path, library, flow, usable=usable, strategy=strategy, sampled=sampled)

    answer = client.put("/api/v1/heat_pump/hp/writing", json={"active": True})

    assert answer.status_code == 409 and answer.json()["detail"] == {"reason": reason}
    assert ConfigStore(tmp_path / "config", lambda: library.profiles).load().devices[0].flow_active is False


@pytest.mark.parametrize(
    ("main", "halted", "reason"),
    [
        pytest.param(True, None, None, id="writes"),
        pytest.param(False, None, "„Sunflow steuert“ ist aus.", id="main-switch-off"),
        pytest.param(True, "Die andere App steuert.", "Die andere App steuert.", id="other-app"),
    ],
)
def test_api_says_why_nothing_is_written(tmp_path: Path, library: Any, main: bool, halted: str | None, reason: str | None) -> None:
    """Else the user waits for an effect that never comes."""
    flow = FlowShadow(HeatPumpStateStore(tmp_path))
    flow.halt = lambda: halted
    client = _api(tmp_path, library, flow)
    store = client.app.state.store
    config = store.load()
    config.control.enabled = main
    store.save(config)

    assert client.get("/api/v1/heat_pump/status").json()["paused"] == reason


def test_api_switches_on_and_off(tmp_path: Path, library: Any) -> None:
    client = _api(tmp_path, library, FlowShadow(HeatPumpStateStore(tmp_path)))
    store = ConfigStore(tmp_path / "config", lambda: library.profiles)

    on = client.put("/api/v1/heat_pump/hp/writing", json={"active": True})
    assert on.status_code == 200 and on.json() == {"active": True}
    assert store.load().devices[0].flow_active is True
    off = client.put("/api/v1/heat_pump/hp/writing", json={"active": False})
    assert off.json() == {"active": False} and store.load().devices[0].flow_active is False
    assert client.put("/api/v1/heat_pump/nope/writing", json={"active": True}).status_code == 404
    assert client.put("/api/v1/heat_pump/hp/writing", json={"active": "yes"}).status_code == 422


def test_api_takes_over_the_rows_of_a_former_device(tmp_path: Path, library: Any) -> None:
    from sunflow.shadow.store import ShadowStore  # noqa: PLC0415

    flow = FlowShadow(HeatPumpStateStore(tmp_path))
    client = _api(tmp_path, library, flow)
    shadow = ShadowStore(tmp_path / "shadow")
    shadow.store_heat_pump_samples([{"device_id": "old", "start": NOW, "samples": 5, "tv_c": 30.0}])
    runner = client.app.state.runner
    runner.shadow = shadow
    runner.relearned = 0
    runner.relearn_house = lambda: setattr(runner, "relearned", runner.relearned + 1)
    try:
        listed = client.get("/api/v1/heat_pump/samples/devices").json()
        refused = client.post("/api/v1/heat_pump/hp/samples/adopt", json={"from": "hp"})
        taken = client.post("/api/v1/heat_pump/hp/samples/adopt", json={"from": "old"}).json()
        rows = shadow.heat_pump_samples("hp", NOW - timedelta(hours=1))
    finally:
        shadow.close()

    assert [(d["device_id"], d["configured"]) for d in listed] == [("old", False)]
    assert refused.status_code == 409
    assert taken == {"moved": 1} and [r["tv_c"] for r in rows] == [30.0]
    assert runner.relearned == 1


# Without a block: off by the lowest set value (11)


async def test_without_a_block_the_lowest_set_value_switches_off_and_the_restart_value_on(tmp_path: Path) -> None:
    plant = Plant(tmp_path, block=False)
    await _warm_until_blocked(plant)

    # The entity's lowest value: the heat pump stops and stays off (water cannot cool below the room)
    assert ("block_on", 15.0) in plant.writes() and plant.hpsu.max_setpoint == 15.0
    assert not plant.hpsu.compressor and not plant.hpsu.blocked
    assert any("ausgeschaltet" in n and "15" in n for n in plant.notes)
    assert plant.flow.guard("hp").off_real
    # Back near the target: the restart value, the colder of flow and return + the learned margin
    plant.room = 21.0
    await plant.run(25)
    back = [v for r, v in plant.writes() if r == "block_off"]
    assert back and back[0] > 15.0 and plant.flow.guard("hp").off_real is False
    await plant.run(5)
    assert plant.hpsu.compressor


async def test_without_a_block_switching_off_writes_the_flow_target_back(tmp_path: Path) -> None:
    plant = Plant(tmp_path, block=False)
    await _warm_until_blocked(plant)
    plant.device.flow_active = False

    await plant.run(3)

    assert plant.hpsu.max_setpoint > 15.0 and plant.flow.guard("hp").off_real is False
    assert any("wieder freigegeben" in n for n in plant.notes)


async def test_without_a_block_and_a_too_high_lowest_value_sunflow_does_not_switch_off(tmp_path: Path) -> None:
    """Lowest value above the room: the water may get colder than that and the heat pump start by itself, so no off."""
    plant = Plant(tmp_path, block=False)
    plant.settings = replace(plant.settings, entity_min=23.0)
    await _warm_until_blocked(plant)

    assert not any(r == "block_on" for r, _ in plant.writes()) and not plant.flow.guard("hp").off_real


# Giving the own off back in every way Sunflow stops controlling (11)


@pytest.mark.parametrize("stop", [pytest.param("learning_only", id="learning_only"), pytest.param("main_switch", id="main_switch")])
async def test_own_block_is_given_back_when_switched_off_in_the_minute_it_should_end(tmp_path: Path, stop: str) -> None:
    """The room setpoint rises and Sunflow stops controlling in the same minute: the shadow step would release
    the block only virtually, the real one is given back all the same."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.config.house.climate.setpoint_c = 23.0
    if stop == "learning_only":
        plant.device.flow_active = False
    else:
        plant.config.control.enabled = False

    await plant.run(3)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").off_real is False
    assert plant.flow.guard("hp").block_reason != FOREIGN


async def test_own_block_is_given_back_after_a_failed_release_and_switching_off(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    # The room is back near its target, releasing fails
    plant.room = 21.0
    plant.ha.fail = True
    await plant.run(25)
    assert plant.hpsu.blocked
    plant.device.flow_active = False
    plant.ha.fail = False

    await plant.run(30)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").off_real is False


async def test_block_set_without_answer_stays_own_and_is_released(tmp_path: Path) -> None:
    """Setting the block arrives at the heat pump, but no answer: still Sunflow's own off, released once the
    room is below its target again."""
    plant = Plant(tmp_path)
    plant.ha.block_on_unanswered = True
    await _warm_until_blocked(plant)
    assert plant.hpsu.blocked
    guard = plant.flow.guard("hp")
    assert guard.off_real and guard.block_reason != FOREIGN

    plant.room = 20.0
    await plant.run(30)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").off_real is False


async def test_block_set_without_answer_that_did_not_arrive_is_no_own_off(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    plant.ha.timeout = True
    await _warm_until_blocked(plant)
    assert not plant.hpsu.blocked

    await plant.run(15)

    assert plant.flow.guard("hp").off_real is False


async def test_removed_heat_pump_is_given_back_once_the_release_goes_through(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.ha.fail = True
    plant.config.devices = []
    states = {ROOM: {"state": str(plant.room), "last_updated": plant.now.isoformat()}}

    await plant.flow.tick(plant.config, states, {}, plant.now)
    assert plant.hpsu.blocked and "hp" in HeatPumpStateStore(tmp_path).devices
    plant.ha.fail = False
    for minute in range(1, 7):
        await plant.flow.tick(plant.config, states, {}, plant.now + minute * MIN)

    assert not plant.hpsu.blocked and "hp" not in HeatPumpStateStore(tmp_path).devices


async def test_removed_heat_pump_is_given_back_after_a_restart(tmp_path: Path) -> None:
    """Removed while Sunflow was not running: the first step after the start gives the block back from the
    stored state."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    flow = FlowShadow(HeatPumpStateStore(tmp_path), plant.ha, tmp_path)
    plant.config.devices = []

    await flow.tick(plant.config, {ROOM: {"state": str(plant.room), "last_updated": plant.now.isoformat()}}, {}, plant.now)

    assert not plant.hpsu.blocked and "hp" not in HeatPumpStateStore(tmp_path).devices


async def test_stopping_gives_back_at_once_also_after_a_failure(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.ha.fail = True
    plant.device.flow_active = False
    await plant.minute()
    assert plant.hpsu.blocked
    # Home Assistant is back, the next try would wait for the spacing; the App stops now
    plant.ha.fail = False

    await plant.flow.hand_back_all(plant.now)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").off_real is False


# A release counts only once the heat pump shows it (11)


def _ignore_releases(plant: Plant, count: int) -> None:
    """Home Assistant accepts the first releases without an error, but they never reach the heat pump."""
    call, ignored = plant.ha.call_service, []

    async def call_service(domain: str, service: str, data: dict[str, Any] | None = None,
                           target: dict[str, Any] | None = None, return_response: bool = False) -> None:
        if service == "turn_off" and len(ignored) < count:
            ignored.append(plant.now)
            return
        await call(domain, service, data, target, return_response)

    plant.ha.call_service = call_service  # type: ignore[method-assign]


def _hide(plant: Plant) -> None:
    """The block and the flow temperature are not available."""
    reading = plant.hpsu.reading

    def hidden() -> Reading:
        shown = reading()
        return replace(shown, blocked=None, values={k: v for k, v in shown.values.items() if k != "flow_temperature"})

    plant.hpsu.reading = hidden  # type: ignore[method-assign]


@pytest.mark.parametrize("lost", [pytest.param(1, id="once"), pytest.param(3, id="three_times")])
@pytest.mark.parametrize("active", [pytest.param(True, id="controlling"), pytest.param(False, id="learning_only")])
async def test_release_that_did_not_arrive_is_repeated(tmp_path: Path, active: bool, lost: int) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    _ignore_releases(plant, lost)
    plant.device.flow_active = active
    plant.room = 20.0
    await plant.run(5)
    assert plant.hpsu.blocked and plant.flow.guard("hp").block_reason != FOREIGN

    await plant.run(120)

    guard = plant.flow.guard("hp")
    assert not plant.hpsu.blocked
    assert (guard.off_real, guard.release_at, guard.release_tries) == (False, None, 0)
    assert sum("kam nicht an" in n for n in plant.notes) == 1
    assert not any("nicht von Sunflow" in n for n in plant.notes)


@pytest.mark.parametrize("minutes", [pytest.param(1, id="one_minute"), pytest.param(90, id="longer_than_the_confirmation")])
async def test_release_while_the_heat_pump_is_unavailable_is_repeated(tmp_path: Path, minutes: int) -> None:
    """Values missing: Sunflow gives the block back, but Home Assistant ignores calls to an unavailable entity."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    shown = plant.hpsu.reading
    _hide(plant)
    _ignore_releases(plant, 1)
    await plant.run(minutes)
    assert plant.hpsu.blocked
    plant.hpsu.reading = shown  # type: ignore[method-assign]
    plant.room = 20.0

    await plant.run(30)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").block_reason != FOREIGN


async def test_release_under_way_survives_a_restart(tmp_path: Path) -> None:
    """The release when stopping did not arrive: after the start the block is still Sunflow's own."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    _ignore_releases(plant, 1)
    await plant.flow.hand_back_all(plant.now)
    plant.flow = FlowShadow(HeatPumpStateStore(tmp_path), plant.ha, tmp_path)
    plant.flow.set_learned("hp", LEARNED)
    plant.room = 20.0

    await plant.run(30)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").block_reason != FOREIGN


async def test_block_set_by_someone_else_after_the_release_stays(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.room = 20.0
    await plant.run(3)
    assert not plant.hpsu.blocked and plant.flow.guard("hp").release_at is None
    plant.hpsu.blocked = True

    await plant.run(60)

    assert plant.hpsu.blocked and plant.flow.guard("hp").block_reason == FOREIGN


async def test_own_block_is_given_back_when_its_entity_is_missing(tmp_path: Path) -> None:
    """Switched off in the minute the block's entity is missing: the last known entity is written."""
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    plant.targets = replace(TARGETS, block_entity=None, block_on=None, block_off=None)
    plant.device.flow_active = False

    await plant.run(3)

    assert not plant.hpsu.blocked and plant.flow.guard("hp").off_real is False


async def test_removed_heat_pump_keeps_its_state_until_the_release_shows(tmp_path: Path) -> None:
    plant = Plant(tmp_path)
    await _warm_until_blocked(plant)
    _ignore_releases(plant, 1)
    plant.config.devices = []

    async def ticks(count: int) -> None:
        for _ in range(count):
            states = {
                ROOM: {"state": str(plant.room), "last_updated": plant.now.isoformat()},
                BLOCK_ENTITY: {"state": {True: "on", False: "off"}[plant.hpsu.blocked]},
            }
            await plant.flow.tick(plant.config, states, {}, plant.now)
            plant.now += MIN

    await ticks(3)
    assert plant.hpsu.blocked and "hp" in HeatPumpStateStore(tmp_path).devices

    await ticks(15)

    assert not plant.hpsu.blocked and "hp" not in HeatPumpStateStore(tmp_path).devices
