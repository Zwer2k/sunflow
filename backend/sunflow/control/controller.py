"""Carry out the plan on the devices (only when the user switched control on).

Every minute the action of the current plan slot is translated into the device's
primitive (e.g. the Sofar's passive mode window). Values are written only when the
device shows something else, so a rebooted inverter (window reset to 0/0/0) gets
them again within a minute. Without a current plan the battery falls back to
self-consumption ("auto").

Loadpoints (wallbox, heating rod) charge in the slots the plan gives them energy
and are stopped otherwise; without a current plan they are released to their own
logic (e.g. the go-e charges when plugged in, evcc follows its previous mode).

Switching control off (main switch or per device) restores self-consumption and
the operating mode the device had before Sunflow took over. That previous mode is
kept in a file, so it survives a restart of the app.
"""

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
import math
import re
from typing import Any

from sunflow.config.models import (
    BATTERY_PRIORITY_ID,
    AuxBatteryGuard,
    DeviceConfig,
    SunflowConfig,
    Vehicle,
)
from sunflow.control.aux_battery import AuxCharge, aux_charge_due, aux_voltage
from sunflow.control.charger import ChargerWatch
from sunflow.control.journal import ControlJournal
from sunflow.control.marker import TakeoverMarker
from sunflow.control.phases import (
    PHASES_ONE,
    PHASES_PREFIX,
    PHASES_RESTORE,
    PHASES_THREE,
    PhaseSettings,
    PhaseStore,
    choose_phases,
    current_phases,
    phase_option,
    phase_steps,
    phases_switchable,
)
from sunflow.control.grid_meter import GridMeter
from sunflow.control.pv_limit import (
    AT_LIMIT_SHARE,
    MIN_CURTAIL_W,
    PV_LIMIT_PREFIX,
    PV_RELEASE,
    PV_SET,
    PvLimit,
    PvLimits,
    export_above_plan,
    in_flash,
    in_percent,
    limit_calls,
    pv_limit_w,
    shares,
    short_of_plan,
)
from sunflow.control.sun_shares import STEADY_SHARE, Consumer, SunShares, curtailed
from sunflow.control.vehicle_commands import VehicleCommander, limit_value
from sunflow.control.wake import (
    CAR,
    CHARGING_W,
    GIVE_UP,
    WAKE_ATTEMPTS,
    WALLBOX,
    WakeState,
    refresh_due,
    wake_step,
)
from sunflow.devices.discovery import Snapshot, fetch_snapshot, part_ids
from sunflow.devices.executor import (
    DIRECT,
    EXTRA_WRITES,
    RELEASE_RUNTIME,
    RESERVED_WRITES,
    EepromGuard,
    ExecutorError,
    PlannedCall,
    by_present_names,
    current_matches,
    execute,
    failure,
    find_entity,
    no_entity,
    plan_battery,
    plan_charge,
    plan_steps,
    remembered_name,
    service_call,
    unreachable,
    within_maximum,
)
from sunflow.devices.profiles import battery_refresh, controls_battery, supported_action, volatile_action
from sunflow.devices.resolver import UNAVAILABLE_STATES, RoleValue, device_entities, preview
from sunflow.devices.site import device_parameters
from sunflow.direct.hub import DirectDevice, DirectHub, parse_duration
from sunflow.direct.transports import TransportError
from sunflow.ha import HAClient, HAError
from sunflow.i18n import N_, number, t
from sunflow.log_state import Conditions
from sunflow.planning.optimizer import ON_OFF_MIN_SHARE
from sunflow.planning.vehicle_soc import estimator
from sunflow.planning.vehicles import (
    car_limit,
    syncs_limit,
    vehicle_at,
    vehicle_current_limits,
    vehicle_max_power,
)

_LOGGER = logging.getLogger(__name__)

# An older plan is not followed any more; the battery returns to self-consumption
MAX_PLAN_AGE = timedelta(minutes=30)
# Planned consumer power from which a loadpoint is switched on
MIN_CHARGE_W = 100.0
# A power step this much above the planned power still counts as fitting
STEP_TOLERANCE_W = 50.0
# An on/off consumer runs when at least this share of its power is planned (as the plan does it)
SWITCH_ON_SHARE = ON_OFF_MIN_SHARE
UNPLANNED = N_("nutzt PV-Überschuss, den der Plan nicht erwartet hat")
PLAN_STOP = N_("nach Plan: jetzt nicht")
# The battery level of a limit counts as reached this close below (the plan releases in the slot reaching it)
SOC_TOLERANCE_PCT = 1.0
# Why part power stops or what it follows: the planned PV surplus, or the unplanned one
FOLLOW_REASONS = {
    False: (N_("zu wenig PV-Überschuss für die kleinste Leistung"), N_("folgt dem PV-Überschuss")),
    True: (PLAN_STOP, UNPLANNED),
}
MINIMUM_AND_SUN = N_("kleinste Leistung nach Plan, dazu PV-Überschuss")
# What a consumer does while Sunflow lets it take power
CONSUMING = ("charge", "follow", "minimum")
HAND_BACK = N_("an das Gerät zurückgegeben")
SHUTDOWN = N_("Sunflow beendet")
HA_AWAY = N_("Home Assistant ist nicht erreichbar")
# Reason of an action taken from the current plan slot
ON_PLAN = N_("nach Plan")
# On shutdown a device that does not answer is given up after this long
RELEASE_TIMEOUT = timedelta(seconds=12)
# A planned partial discharge is energy for the slot: written every minute, the limit spreads what is
# left evenly over the rest of the slot, so the grid draw stays steady (only where the limit is not
# stored in flash)
BUDGET_STEP_W = 100.0
BUDGET_KEEP_W = 75.0
BUDGET_MIN_WH = 5.0
BUDGET_MAX_STEP = timedelta(minutes=5)
# Actions that give a device back to its own logic: a direct device's keepalive stops
HANDED_BACK = {"release"}
# Actions that take back what Sunflow set: they may exceed the daily limit of flash writes
GOING_BACK = {*HANDED_BACK, PV_RELEASE, PHASES_RESTORE}
# A temporary current (amx) is sent again after this time even when unchanged
CURRENT_REFRESH = timedelta(minutes=5)
# Action calls of a charger cannot be read back: repeated after this time, in case one got lost. A release is not:
# from then on the charger belongs to its own app
CALLS_AGAIN = {"charge": CURRENT_REFRESH, "stop": timedelta(minutes=15)}
# The charger shows the current set after this long, else it did not arrive
CURRENT_ARRIVES = timedelta(minutes=2)
# A stopped consumer takes no power any more after this long
STOP_ARRIVES = timedelta(minutes=5)
VOLTS = 230.0
ACTION_NAMES = {
    "hold": N_("Halten"),
    "force_charge": N_("Laden erzwingen"),
    "force_discharge": N_("Entladen erzwingen"),
    "limit_charge": N_("Laden begrenzen"),
    "limit_discharge": N_("Entladen begrenzen"),
}
# evcc's battery modes in which it leaves the home battery alone, also as its integration translates them; every other
# one means that evcc has it (their names change with the versions)
EVCC_BATTERY_FREE = {"normal", "", "none", "null", "unknown", "unavailable", "evccunknown", "unbekannt", "not-known", "nicht-bekannt"}
EVCC_HAS_IT = N_("evcc steuert gerade den Hausspeicher – Sunflow wartet")


@dataclass(kw_only=True)
class DeviceControl:
    """What happened on one device, for the UI."""

    device_id: str
    name: str
    active: bool = False
    action: str | None = None
    power_w: float | None = None
    reason: str | None = None
    last_write: datetime | None = None
    last_check: datetime | None = None
    error: str | None = None
    note: str | None = None
    current_a: int | None = None
    # Batteries: grid power the inverter regulates to (buffer only with PV surplus)
    grid_target_w: float | None = None
    # PV plants: output limit in force (None: not limited)
    limit_w: float | None = None
    # Chargers switching phases: the phases Sunflow charges with
    phases: int | None = None
    last_current_write: datetime | None = None
    # Action last written to the device, with its action calls (they cannot be read back) and when those were sent
    last_action: str | None = None
    last_calls: list[dict[str, Any]] = field(default_factory=list)
    last_calls_at: datetime | None = None
    # The last write failed part way (e.g. the committing press): written again whatever the entities show
    incomplete: bool = False
    # Something the device does not do as told (e.g. the current set does not arrive)
    warning: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    # The action runs since then
    since: datetime | None = None
    # It fails or does not do as told since then (error, warning)
    trouble_since: datetime | None = None

    def doing(self, action: str, power_w: float | None, reason: str, now: datetime) -> None:
        """What the device does from now on."""
        if action != self.action:
            self.since = now
        self.active, self.action, self.power_w, self.reason = True, action, power_w, reason

    def idle(self, reason: str) -> None:
        """Sunflow leaves the device alone."""
        self.active, self.action, self.power_w, self.since, self.warning, self.reason = False, None, None, None, None, reason


# One step of the control of a device
Step = Callable[[DeviceConfig, DeviceControl], Awaitable[None]]


@dataclass(kw_only=True)
class DischargeBudget:
    """Energy a planned partial discharge may take from the battery in the running slot."""

    slot: datetime
    power_w: float
    energy_wh: float
    last: datetime
    used_wh: float = 0.0
    limit_w: float | None = None


def desired_action(
    plan: Any, plan_at: datetime | None, now: datetime, fallback: str = N_("Eigenverbrauch"), battery: str | None = None
) -> tuple[str, float | None, str]:
    """The action of the slot running now (of one battery when several are planned), or self-consumption with the reason why not."""
    if plan is None or plan_at is None or not plan.plan.slots:
        return "auto", None, t("Kein Plan – {fallback}", fallback=t(fallback))
    if now - plan_at > MAX_PLAN_AGE:
        minutes = int(MAX_PLAN_AGE.total_seconds() // 60)
        return "auto", None, t("Plan älter als {minutes} min – {fallback}", minutes=minutes, fallback=t(fallback))
    for slot in plan.plan.slots:
        if datetime.fromisoformat(str(slot.start)) <= now < datetime.fromisoformat(str(slot.end)):
            share = (getattr(slot, "batteries", None) or {}).get(battery) if battery is not None else None
            if share is not None:
                return share.action, share.action_power_w, t(ON_PLAN)
            if battery is not None and getattr(slot, "batteries", None):
                return "auto", None, t("Speicher nicht im Plan – {fallback}", fallback=t(fallback))
            return slot.action, slot.action_power_w, t(ON_PLAN)
    return "auto", None, t("Plan deckt die aktuelle Zeit nicht ab – {fallback}", fallback=t(fallback))


def current_slot(plan: Any, now: datetime) -> Any:
    """The plan slot running now, None outside the plan or without one."""
    if plan is None:
        return None
    return next(
        (s for s in plan.plan.slots if datetime.fromisoformat(str(s.start)) <= now < datetime.fromisoformat(str(s.end))),
        None,
    )


def written_to(device: DeviceConfig) -> tuple[Any, ...]:
    """What decides which entities or registers of a device Sunflow writes."""
    return device.profile, device.ha_device_id, device.connection, device.role_overrides, device.power_steps


def off_is_safe(profile: dict[str, Any]) -> bool:
    """An own consumer (switch, steps, setpoint) has no logic of its own to go back to: without Sunflow it is off."""
    control = profile.get("charge_control")
    return control is not None and "release" not in control and "remember" not in control


def desired_charge(
    plan: Any, plan_at: datetime | None, now: datetime, name: str, fallback: str = N_("Gerät regelt selbst")
) -> tuple[str, float | None, str]:
    """Charge (with power), stop, or release when there is no current plan."""
    _, _, reason = desired_action(plan, plan_at, now, fallback)
    if reason != t(ON_PLAN):
        return "release", None, reason
    slot = next(s for s in plan.plan.slots if datetime.fromisoformat(str(s.start)) <= now < datetime.fromisoformat(str(s.end)))
    power = (getattr(slot, "flex_w", None) or {}).get(name, 0.0)
    if power >= MIN_CHARGE_W:
        return "charge", power, t(ON_PLAN)
    return "stop", None, t(PLAN_STOP)


def followed_slot(plan: Any, plan_at: datetime | None, now: datetime) -> Any:
    """The slot running now, None without a current plan."""
    return current_slot(plan, now) if desired_action(plan, plan_at, now)[2] == t(ON_PLAN) else None


def vehicle_of(config: SunflowConfig, info: Any) -> Vehicle | None:
    """The configured vehicle the plan assumes at a wallbox."""
    return next((v for v in config.vehicles if info is not None and v.id == info.vehicle_id), None)


def on_or_off(profile: dict[str, Any], device: DeviceConfig) -> bool:
    """A switch without power steps or a current: the consumer has nothing in between."""
    roles = profile.get("roles", {})
    return not device.power_steps and "switch" in roles and "current" not in roles


def planned_from_grid(slot: Any) -> bool:
    """The slot buys from the grid or has no PV: a loadpoint charges its planned power steadily."""
    if slot is None:
        return False
    return (getattr(slot, "import_w", 0.0) or 0.0) >= MIN_CHARGE_W or (getattr(slot, "pv_w", 0.0) or 0.0) < MIN_CHARGE_W


def grid_buffer(buffer: float, slot: Any, planned: bool) -> float:
    """Grid target of the battery window: the buffer only while the plan exports anyway.

    A buffer against load steps (e.g. -200 W) makes the battery feed that much into the
    grid. With PV surplus that the plan exports anyway this costs nothing; with little
    PV it would give away stored energy that is bought back dearer later, so then the
    inverter regulates to zero.
    """
    if buffer > 0:
        # A slight import on purpose (e.g. no feed-in allowed) always applies
        return buffer
    if planned and slot is not None and (getattr(slot, "export_w", 0.0) or 0.0) > abs(buffer):
        return buffer
    return 0.0


def wrong_mode(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None) -> str | None:
    """The operating mode the device shows when it is not the one control needs (e.g. changed in its app)."""
    if (control := profile.get("control_mode")) is None:
        return None
    mode = phase_option(control["key"], device, snapshot)
    return mode if mode not in (None, control["option"], "unknown", "unavailable") else None


def next_slot(plan: Any, now: datetime) -> Any:
    """The plan slot after the one running now."""
    if plan is None:
        return None
    slots = plan.plan.slots
    return next((s for s in slots if datetime.fromisoformat(str(s.start)) > now), None)


def charge_current(power: float, params: dict[str, float], room: float | None = None) -> int:
    """Whole amperes for a power on the configured phases, within the allowed range; rounded down where there is no room."""
    per_ampere = VOLTS * (params.get("phases") or 3)
    amps = math.ceil(power / per_ampere)
    if room is not None and amps * per_ampere > room:
        amps = math.floor(room / per_ampere)
    return int(min(max(amps, params.get("min_current_a") or 6), params.get("max_current_a") or 16))


def before_battery(config: SunflowConfig, device_id: str, live: Any, capacity_wh: float | None) -> bool:
    """The consumer comes before the battery: ranked above it, or its battery conditions are met."""
    if BATTERY_PRIORITY_ID not in config.ranked_above(device_id):
        return True
    levels = [config.battery_limit_pct(c.min_pct) for c in config.valid_conditions(device_id) if c.device_id == BATTERY_PRIORITY_ID]
    if not levels or not capacity_wh or live is None or live.soc_wh is None:
        return False
    return live.soc_wh / capacity_wh * 100 >= max(levels)


def unmet_limit(config: SunflowConfig, device_id: str, live: Any, capacity_wh: float | None, flex: list[Any]) -> str | None:
    """The first priority limit (Steuerung → Priorität → Grenzen) not reached now, None if all are.

    Measured values, not the plan's forecast. A vehicle not plugged in holds nothing back, one
    plugged in with an unknown level does.
    """
    infos = {f.device_id: f for f in flex}
    levels = getattr(live, "levels", None) or {}
    for condition in config.valid_conditions(device_id):
        if condition.device_id == BATTERY_PRIORITY_ID:
            if not capacity_wh or live is None or live.soc_wh is None:
                continue
            level = config.battery_limit_pct(condition.min_pct)
            if live.soc_wh / capacity_wh * 100 < level - SOC_TOLERANCE_PCT:
                return t("Grenze: Hausspeicher unter {level} %", level=number(level))
            continue
        info = infos.get(condition.device_id)
        if info is None:
            continue
        if info.unknown_vehicle:
            return t("Grenze: Ladestand von {name} unbekannt", name=info.name)
        # Not plugged in, also when only expected back: holds nothing back
        if info.reason or info.current is None or info.expected_arrival is not None:
            continue
        key = f"vehicle:{info.vehicle_id}" if info.vehicle_id else condition.device_id
        current = levels.get(key, info.current)
        required = min(condition.min_pct, info.target if info.target is not None else condition.min_pct)
        if current < required:
            return t("Grenze: {name} unter {level} {unit}", name=info.name, level=number(required), unit=info.unit or "%")
    return None


def _capacity(plan: Any) -> float | None:
    """Capacity of all planned batteries (live.soc_wh is their sum)."""
    if batteries := getattr(plan, "batteries", None):
        return sum(spec.capacity_wh for _, _, spec in batteries)
    battery = getattr(plan, "battery", None)
    return getattr(battery, "capacity_wh", None)


def choose_step(steps: dict[str, float], power: float) -> str | None:
    """The largest power step that fits into the power, None if not even the smallest does."""
    fitting = [(watts, option) for option, watts in steps.items() if 0 < watts <= power + STEP_TOLERANCE_W]
    return max(fitting)[1] if fitting else None


RELAY_PHASES = ("l1", "l2", "l3")


def relay_states(count: int, bound: list[str], day: int) -> dict[str, str]:
    """Which relays of a heating rod are on for `count` phases; the first one moves on every day.

    bound: the phases with a relay, e.g. ["l1", "l3"]. All relays wear evenly that way.
    """
    start = day % len(bound) if bound else 0
    on = {bound[(start + i) % len(bound)] for i in range(min(count, len(bound)))}
    return {f"relay_{phase}": "on" if phase in on else "off" for phase in RELAY_PHASES}


def level_value(option: str) -> float:
    """A level of a number entity as its value ("2" -> 2.0); 0 for an option that is no number."""
    try:
        return float(option)
    except ValueError:
        return 0.0


def setpoint_value(power: float, params: dict[str, float]) -> float:
    """The number a stepless consumer takes for a power: linear, max_power is setpoint_full."""
    max_power = params.get("max_power") or 0.0
    if max_power <= 0:
        return 0.0
    return round(min(max(power, 0.0), max_power) / max_power * (params.get("setpoint_full") or 100.0), 2)


def off_step(steps: dict[str, float]) -> str | None:
    """The option that switches a stepped consumer off."""
    return next((option for option, watts in steps.items() if watts <= 0), None)


def off_values(steps: dict[str, float]) -> dict[str, Any]:
    """What switches a stepped consumer off, for the steps of its profile."""
    option = off_step(steps) or ""
    return {"off_option": option, "off_value": level_value(option)} if steps else {}


def evcc_controls_battery(snapshot: Snapshot) -> bool:
    """True while evcc holds or charges the home battery itself (two controllers would fight)."""
    for entity_id, state in snapshot.states.items():
        value = str(state.get("state", "")).lower()
        if entity_id.startswith("sensor.evcc") and entity_id.endswith(("battery_mode", "battery_mode_value")):
            if value not in EVCC_BATTERY_FREE:
                return True
        if entity_id.startswith("binary_sensor.evcc") and entity_id.endswith("battery_grid_charge_active") and value == "on":
            return True
    return False


@dataclass(frozen=True, kw_only=True)
class DeviceAccess:
    """Writes to one device, provided by the API layer (Home Assistant calls)."""

    # Plan the calls of an action without writing: (calls, current states)
    plan: Callable[[str, dict[str, float]], Awaitable[tuple[list[PlannedCall], dict[str, dict[str, Any]]]]]
    # Run the calls; force writes if_differs values too (refresh)
    run: Callable[[list[PlannedCall], dict[str, dict[str, Any]], bool], Awaitable[None]]
    # What the device has now and gets back later (its mode, or a setting Sunflow overwrites); None: nothing to give back
    current_mode: Callable[[], Awaitable[str | None]] | None = None
    # Switch into the control mode
    ensure_mode: Callable[[], Awaitable[None]] | None = None
    set_mode: Callable[[str], Awaitable[None]] | None = None
    # Calls that restore the remembered option, without writing
    plan_mode: Callable[[str], Awaitable[list[PlannedCall]]] | None = None
    # Written when handing back ("auto" for batteries); None: only the mode is restored
    release: str | None = "auto"
    # Whether the device already holds what a call would write
    matches: Callable[[PlannedCall, dict[str, dict[str, Any]]], bool] = current_matches
    # The device limits its PV: the limit is lifted when handing back as well
    pv_limit: bool = False
    journal: ControlJournal | None = None
    # The remembered value is a setting Sunflow overwrites (e.g. a current), restored on every release
    remember_value: bool = False


async def apply(
    access: DeviceAccess,
    status: DeviceControl,
    action: str,
    power: float | None,
    now: datetime,
    runtime: dict[str, float] | None = None,
    refresh: timedelta | None = None,
    calls_every: timedelta | None = None,
    calls_now: bool = False,
    reason: str | None = None,
) -> bool:
    """Write the action if the device shows other values; status is updated in place.

    With refresh everything is written again once that long has passed since the last
    write, for devices that fall back to their own logic without new commands.
    Action calls (no entity to read back) are sent when the action or their data
    change, again after calls_every and with calls_now at once, as are the values
    of a direct device (not read back either).

    False when the daily write limit of a flash value kept it from being written.
    """
    if runtime is None:
        runtime = {"P": abs(power)} if power is not None else {}
    calls, states = await access.plan(action, runtime)
    status.last_check = now
    sent = [{"action": f"{c.domain}.{c.service}", "data": c.data} for c in calls if c.entity_id is None]
    known = status.last_action == action and status.last_calls == sent
    # Never written since the start: the entities may show what a device has already dropped on its own
    due = refresh is not None and (status.last_write is None or now - status.last_write >= refresh)
    force = due or status.incomplete or (calls_now and any(c.domain == DIRECT for c in calls))
    lately = status.last_calls_at is not None and (calls_every is None or now - status.last_calls_at < calls_every)
    if known and lately and not force and not calls_now:
        calls = [c for c in calls if c.entity_id is not None]
    # Numbers and selects that already hold the value need no write; a press commits them
    different = [c for c in calls if c.service != "press" and not access.matches(c, states)]
    if not force and not different:
        status.note = None
        if access.journal is not None:
            access.journal.settled(status.device_id)
        return True
    # Until it went through: numbers written before a failed press would look settled next minute
    unfinished, status.incomplete = status.incomplete, True
    try:
        await access.run(calls, states, force)
    except Exception as err:
        # Raised by Home Assistant (e.g. a Modbus exception of the inverter)
        if access.journal is not None:
            access.journal.wrote(status.device_id, status.name, action, power, reason, calls, now, str(err))
        raise
    status.calls = [{"entity_id": c.entity_id, "service": c.service, "data": c.data, "status": c.status} for c in calls]
    # The daily write limit of a flash value keeps the last value; the rest still applies
    failed = [c for c in calls if c.status not in ("done", "skipped", "blocked")]
    blocked = [c for c in calls if c.status == "blocked"]
    # Only renewed what was sent before, or refused again: kept out of the journal and the log, else they fill up every minute
    news = [c for c in different if c.status == "done" and c.entity_id is not None]
    routine = known and not unfinished and not failed and not news
    if access.journal is not None:
        error = failure(failed[0]) if failed else None
        access.journal.wrote(status.device_id, status.name, action, power, reason, calls, now, error, quiet=routine)
    if any(c.status == "done" for c in calls):
        status.last_write = now
    if any(c.entity_id is None for c in calls):
        status.last_calls_at = now
    status.last_action, status.last_calls = action, sent
    # A commit that did not go through: the values before it look settled next minute
    status.incomplete = bool(failed) and (unfinished or any(c.service == "press" for c in failed))
    status.note = failure(blocked[0]) if blocked else None
    if failed:
        raise ExecutorError(failure(failed[0]))
    _LOGGER.log(logging.DEBUG if routine else logging.INFO, "%s: %s %s", status.name, action, f"{power:.0f} W" if power is not None else "")
    return not blocked


async def take_over(access: DeviceAccess, marker: TakeoverMarker, device: DeviceConfig) -> bool:
    """Remember what the device has and switch it into the control mode once; True when it was taken over just now."""
    taken = marker.get()
    # Taken over before the value was remembered (older version): remember it now
    if device.id in taken and not (access.remember_value and taken[device.id] is None):
        return False
    previous = await access.current_mode() if access.current_mode else None
    # Remembered before the switch: one without an answer may have gone through all the same
    marker.set(device.id, previous)
    if access.ensure_mode is not None:
        await access.ensure_mode()
    if previous is not None and access.journal is not None:
        text = (
            t("eingestellten Wert „{previous}“ gemerkt", previous=previous)
            if access.remember_value
            else t("Steuermodus eingeschaltet (vorher „{previous}“)", previous=previous)
        )
        access.journal.note(device.id, device.name, "take_over", text, datetime.now(UTC))
    return True


async def take_back(
    access: DeviceAccess, status: DeviceControl, action: str, reason: str, runtime: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> None:
    """Take something back on the device; not even a flash value over its daily limit may stay behind unnoticed."""
    if not await apply(access, status, action, None, now or datetime.now(UTC), runtime, reason=reason):
        raise ExecutorError(status.note)


def device_roles(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot) -> dict[str, RoleValue]:
    """The device's values by role, as they are now."""
    overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
    return {r.role: r for r in preview(profile, snapshot, device.ha_device_id, overrides)}


def without_car(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot) -> bool:
    """The charger answers and no car is plugged in."""
    connected = device_roles(profile, device, snapshot).get("connected") if "connected" in profile.get("roles", {}) else None
    return connected is not None and connected.raw_state == "off"


def consumer_power(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None) -> float | None:
    """Power a consumer takes now, None if it is not measured."""
    roles = device_roles(profile, device, snapshot) if snapshot is not None else {}
    return next((roles[r].value for r in ("charge_power", "power") if r in roles and roles[r].value is not None), None)


def plant_output(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot) -> float | None:
    """Power a PV plant gives now, None if unknown: on the AC side, where its limit counts."""
    roles = device_roles(profile, device, snapshot)
    values = (roles[r].value if r in roles else None for r in ("ac_power", "pv_power", "battery_power"))
    ac, pv, battery = (v if isinstance(v, int | float) else None for v in values)
    if ac is not None or pv is None:
        return ac
    # What charges its own battery does not get there
    return pv - (battery or 0.0)


def device_variables(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot) -> dict[str, Any]:
    """Values a profile step may use: effective parameters (also derived), serial, role values and device ids."""
    ha_device = next((d for d in snapshot.devices if d.get("id") == device.ha_device_id), {})
    serial = next((ident[1] for ident in ha_device.get("identifiers") or [] if len(ident) > 1), None)
    roles = preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
    values: dict[str, Any] = {
        p["name"]: p["effective"] for p in device_parameters(profile, device, snapshot) if p["effective"] is not None
    }
    values |= {f"role_{r.role}": round(r.value) for r in roles if isinstance(r.value, int | float)}
    if serial is not None:
        values["device_serial"] = serial
    if serial_number := ha_device.get("serial_number"):
        values["serial_number"] = serial_number
    # Integrations whose actions take a (sub-)device, e.g. Huawei's battery: device_id_batteries
    values["device_id"] = device.ha_device_id
    parts = set(part_ids(snapshot, device.ha_device_id))
    for sub in snapshot.devices:
        if sub["id"] in parts and sub.get("model"):
            values.setdefault(f"device_id_{re.sub(r'[^a-z0-9]+', '_', sub['model'].lower()).strip('_')}", sub["id"])
    return values


def percent_variables(action: str, variables: dict[str, Any]) -> dict[str, Any]:
    """Powers also in percent of the device's maximum, for integrations that take percent.

    P_pct: P of max_discharge (discharge actions) or max_charge; limit_pct: limit_w of max_ac_power.
    """
    result = dict(variables)
    base = variables.get("max_discharge" if "discharge" in action else "max_charge")
    if isinstance(variables.get("P"), int | float) and isinstance(base, int | float) and base > 0:
        result["P_pct"] = round(min(max(variables["P"] / base * 100, 0), 100))
    rated = variables.get("max_ac_power")
    if isinstance(variables.get("limit_w"), int | float) and isinstance(rated, int | float) and rated > 0:
        result["limit_pct"] = round(min(max(variables["limit_w"] / rated * 100, 0), 100))
    return result


def device_access(
    client: HAClient, profile: dict[str, Any], device: DeviceConfig, guard: EepromGuard, hub: DirectHub | None = None,
    read: Callable[[], Awaitable[Snapshot]] | None = None,
) -> DeviceAccess:
    """Home Assistant calls for one device; every write passes the executor and its EEPROM guard.

    A directly connected device is read through the hub and written to without Home Assistant.
    read: the states as they are now, without bridged gaps (default: fetched from Home Assistant).
    """

    charging = profile.get("charge_control")
    if read is None:

        async def read() -> Snapshot:
            return await fetch_snapshot(client, hub)

    async def plan(action: str, runtime: dict[str, Any]) -> tuple[list[PlannedCall], dict[str, dict[str, Any]]]:
        planned[:] = [action]
        snapshot = await read()
        entities = device_entities(snapshot, device.ha_device_id)
        if action.startswith(PHASES_PREFIX):
            variables = device_variables(profile, device, snapshot) | runtime
            return plan_steps(phase_steps(profile, action, runtime), variables, entities, "eeprom"), snapshot.states
        if action.startswith(PV_LIMIT_PREFIX):
            variables = percent_variables(action, device_variables(profile, device, snapshot) | runtime)
            limit = runtime.get("pv_limit") or PvLimit()
            calls = limit_calls(profile, action, device.parameters, variables, entities, limit)
            return within_maximum(calls, snapshot.states), snapshot.states
        if charging:
            # Own consumers have no HA device: their steps address the entities chosen per role
            bound = {k: o.entity_id for k, o in device.role_overrides.items() if o.entity_id}
            variables = device_variables(profile, device, snapshot) | off_values(device.power_steps or {}) | runtime
            calls = plan_charge(profile, action, device.parameters, variables, entities, bound)
            if without_car(profile, device, snapshot):
                # What a charger offers only with a car (e.g. pausing) has nothing to do without one
                calls = [c for c in calls if not unreachable(c, snapshot.states)]
            calls = by_present_names(calls, charging.get("renamed", {}), entities, snapshot.states)
            return within_maximum(calls, snapshot.states), snapshot.states
        if action in HANDED_BACK and wrong_mode(profile, device, snapshot) is not None:
            # Out of its control mode the device no longer follows Sunflow (SolarEdge even hides the entities)
            return [], snapshot.states
        variables = percent_variables(action, device_variables(profile, device, snapshot) | runtime)
        return plan_battery(profile, action, device.parameters, variables, entities), snapshot.states

    def direct() -> DirectDevice | None:
        return hub.by_ha_device(device.ha_device_id) if hub else None

    # The action the calls of the next run belong to: a direct device is kept alive until handed back
    planned: list[str] = []

    def changes_hands() -> bool:
        """The calls begin or end the control of a direct device: what it was set to before no longer counts."""
        return (target := direct()) is not None and target.held == bool(HANDED_BACK.intersection(planned))

    async def states_now() -> dict[str, dict[str, Any]]:
        return (await read()).states

    async def run(calls: list[PlannedCall], states: dict[str, dict[str, Any]], force: bool = False) -> None:
        action = planned[-1] if planned else "auto"
        reserve = -EXTRA_WRITES if action in GOING_BACK else 0 if action == "auto" else RESERVED_WRITES
        target = direct()
        if target is not None and changes_hands():
            # While it was not controlled, somebody else may have changed flash values as well
            target.forget(flash=not target.held)
        await execute(client, calls, states, guard, dry_run=False, direct=target, force=force, reserve=reserve, read=states_now)
        # Switching phases happens while charging: it neither starts nor ends the control
        if target is not None and planned and not action.startswith(PHASES_PREFIX):
            target.held = action not in HANDED_BACK

    def matches(call: PlannedCall, states: dict[str, dict[str, Any]]) -> bool:
        return not changes_hands() and current_matches(call, states, direct())

    if charging:
        release = "release" if "release" in charging else "stop" if off_is_safe(profile) else None
        if not (remember := charging.get("remember")):
            return DeviceAccess(plan=plan, run=run, release=release, matches=matches)

        domain, renamed = remember.get("domain", "select"), charging.get("renamed", {})

        async def current_option() -> str | None:
            # Only remembered here; charge and stop switch it
            snapshot = await read()
            entities = device_entities(snapshot, device.ha_device_id)
            if (entity_id := find_entity(entities, domain, remember["key"])) is None:
                return None
            current = snapshot.states.get(entity_id, {}).get("state")
            if current is None or current in UNAVAILABLE_STATES:
                raise ExecutorError(t("Wert von {entity} nicht lesbar – Übernahme wartet, bis das Gerät antwortet", entity=entity_id))
            return remembered_name(current, renamed, entities, snapshot.states)

        async def restoring(option: str) -> tuple[list[PlannedCall], dict[str, dict[str, Any]]]:
            snapshot = await read()
            entities = device_entities(snapshot, device.ha_device_id)
            service, data = ("set_value", {"value": float(option)}) if domain == "number" else ("select_option", {"option": option})
            call = PlannedCall(
                domain=domain, service=service, data=data, entity_id=find_entity(entities, domain, remember["key"]),
                storage="volatile", write="if_differs",
            )
            return by_present_names([call], renamed, entities, snapshot.states), snapshot.states

        async def restore(option: str) -> None:
            calls, states = await restoring(option)
            await execute(client, calls, states, guard, dry_run=False, reserve=-EXTRA_WRITES, read=states_now)
            for call in calls:
                if call.status not in ("done", "skipped"):
                    raise ExecutorError(failure(call))

        async def plan_restore(option: str) -> list[PlannedCall]:
            return (await restoring(option))[0]

        return DeviceAccess(
            plan=plan, run=run, current_mode=current_option, set_mode=restore, plan_mode=plan_restore, release=release,
            matches=matches, remember_value=domain == "number",
        )

    limits = "pv_limit" in profile
    # Only the PV is controlled (e.g. a PV inverter without battery)
    release = "release" if controls_battery(profile) else None
    if not (control_mode := profile.get("control_mode")):
        return DeviceAccess(plan=plan, run=run, release=release, matches=matches, pv_limit=limits)

    def selecting(option: str, snapshot: Snapshot) -> PlannedCall:
        entity_id = find_entity(device_entities(snapshot, device.ha_device_id), "select", control_mode["key"])
        if entity_id is None:
            raise ExecutorError(no_entity("select", control_mode["key"]))
        return PlannedCall(
            domain="select", service="select_option", data={"option": option}, entity_id=entity_id, storage="eeprom", write="always"
        )

    def shown_mode(call: PlannedCall, snapshot: Snapshot) -> str:
        current = snapshot.states.get(call.entity_id or "", {}).get("state")
        # Without the current mode there is nothing to restore later: wait until the device answers
        if current is None or current in UNAVAILABLE_STATES:
            raise ExecutorError(t("Modus von {entity} nicht lesbar – Übernahme wartet, bis das Gerät antwortet", entity=call.entity_id))
        return current

    async def select(option: str, reserve: int) -> None:
        snapshot = await read()
        call = selecting(option, snapshot)
        if shown_mode(call, snapshot) == option:
            return
        await execute(client, [call], snapshot.states, guard, dry_run=False, reserve=reserve)
        if call.status != "done":
            raise ExecutorError(failure(call))

    async def current_mode() -> str | None:
        snapshot = await read()
        mode = shown_mode(selecting(control_mode["option"], snapshot), snapshot)
        return mode if mode != control_mode["option"] else None

    async def ensure_mode() -> None:
        await select(control_mode["option"], RESERVED_WRITES)

    async def set_mode(option: str) -> None:
        await select(option, -EXTRA_WRITES)

    async def plan_mode(option: str) -> list[PlannedCall]:
        return [selecting(option, await read())]

    return DeviceAccess(
        plan=plan, run=run, current_mode=current_mode, ensure_mode=ensure_mode, set_mode=set_mode, plan_mode=plan_mode,
        release=release, matches=matches, pv_limit=limits,
    )


class PlanController:
    """Applies the plan to the batteries and loadpoints the user switched control on for."""

    def __init__(
        self,
        marker: TakeoverMarker,
        access_for: Callable[[DeviceConfig], DeviceAccess],
        profiles: Callable[[], dict[str, dict[str, Any]]],
        journal: ControlJournal | None = None,
        vehicles: VehicleCommander | None = None,
    ) -> None:
        """Initialize; access_for builds the Home Assistant calls of a device, vehicles sends commands to cars."""
        self._marker = marker
        self.vehicles = vehicles
        # Waking the car per wallbox
        self._wake: dict[str, WakeState] = {}
        # Wallboxes whose car was woken for fresh values since it was plugged in
        self._refreshed: set[str] = set()
        self.journal = journal
        # What Sunflow switched on the chargers' phases, and what they had before
        self._phases = PhaseStore(marker.data_dir)
        # Top-ups of the 12 V battery per wallbox
        self._aux: dict[str, AuxCharge] = {}
        self._access_for = access_for
        self._profiles = profiles
        # The devices as they were taken over: one removed or given another switch since then is handed back like that
        self._controlled: dict[str, DeviceConfig] = {}
        self.statuses: dict[str, DeviceControl] = {}
        self.paused: str | None = None
        self._evcc_battery = False
        # Set while another Sunflow App runs: then this one hands everything back and waits
        self.blocked: str | None = None
        # Own loads with a battery of their own: readiness, test charges, charged energy
        self.chargers = ChargerWatch(marker.data_dir)
        # Planned partial discharge per battery
        self._budgets: dict[str, DischargeBudget] = {}
        self._config = SunflowConfig()
        # Writes of the PV limits, apart from the battery writes of the same device (refresh)
        self._limit_writes: dict[str, DeviceControl] = {}
        # The limits, what the plants had before, and each plant's present output and share of the correction
        self._limits = PvLimits(marker.data_dir)
        self._meter = GridMeter()
        self._outputs: dict[str, float | None] = {}
        self._shares: dict[str, float] = {}
        # Home Assistant calls that hand the taken-over devices back, for the integration's
        # watchdog when the App stops answering
        self.fallback: list[dict[str, Any]] = []
        # What every consumer may take of the sun
        self._sun = SunShares()
        # Kind of the warning noted last per device
        self._warned: dict[str, str | None] = {}
        # Devices whose control fails, logged when it starts and when it works again
        self._conditions = Conditions(_LOGGER)
        self._lock = asyncio.Lock()

    def controllable(self, device: DeviceConfig) -> bool:
        """A battery with a control primitive, a loadpoint with charge control or a PV limit."""
        profile = self._profiles()[device.profile]
        return controls_battery(profile) or "charge_control" in profile or "pv_limit" in profile

    def eligible(self, config: SunflowConfig, device: DeviceConfig) -> str | None:
        """Why a device cannot be controlled, None if it can."""
        profile = self._profiles()[device.profile]
        if "charge_control" in profile or ("pv_limit" in profile and not controls_battery(profile)):
            return None
        if not controls_battery(profile):
            return t("nicht steuerbar")
        if device.test_passed_at is None:
            return t("Gerätetest noch nicht bestanden")
        return None

    def wanted(self, config: SunflowConfig, device: DeviceConfig) -> bool:
        """Control is on for this device and no other Sunflow App has it."""
        return not self.blocked and self._switched_on(config, device)

    def _switched_on(self, config: SunflowConfig, device: DeviceConfig) -> bool:
        """Control is on for this device and it passed the checks."""
        # A profile no longer loaded: one device must not stop the control step of the others
        if device not in config.devices or device.profile not in self._profiles():
            return False
        return config.control.enabled and config.control.devices.get(device.id, False) and self.eligible(config, device) is None

    async def tick(
        self, config: SunflowConfig, plan: Any, plan_at: datetime | None, snapshot: Snapshot, now: datetime, live: Any = None
    ) -> None:
        """One control step; a failure on one device does not stop the others."""
        # Not while a device is handed back from the settings: its release must not be overwritten
        async with self._lock:
            await self._tick(config, plan, plan_at, snapshot, now, live)

    async def _tick(
        self, config: SunflowConfig, plan: Any, plan_at: datetime | None, snapshot: Snapshot, now: datetime, live: Any
    ) -> None:
        self._config = config
        live, at_reading = self._meter.read(live, now)
        if self._meter.stands_still:
            self._conditions.failed("grid_meter", "The grid meter has shown the same value for more than 10 minutes: the control goes by the plan alone")
        else:
            self._conditions.ok("grid_meter")
        self._evcc_battery = evcc_controls_battery(snapshot)
        self.paused = self.blocked or (t(EVCC_HAS_IT) if self._evcc_battery else None)
        # Disabled devices are not controlled, but one taken over earlier is handed back properly
        devices = {d.id: d for d in [*config.disabled_devices, *config.devices]}
        taken = self._taken(devices)
        for device_id in self._marker.get().keys() - taken.keys():
            # Removed before the last start: nothing left to write to
            self._marker.clear(device_id)
        for device in taken.values():
            # No longer wanted (switched off, disabled, removed, test reset), or not as it is set up now
            if self.wanted(config, device):
                continue
            await self._safely(device, self._hand_back)
            if device is not devices.get(device.id, device) and not self._evcc_has(device):
                # Only once: the old switch may be gone for good, and the new one must not wait for it
                self._forget(device.id)
        self._left_alone(config, devices.values())
        limited = [d for d in config.devices if "pv_limit" in self._profiles().get(d.profile, {}) and self.wanted(config, d)]
        self._outputs = {d.id: plant_output(self._profiles()[d.profile], d, snapshot) for d in limited}
        self._shares = shares(self._outputs)
        # Since a version that did not remember its limits: such a plant may still be limited
        for device in limited:
            self._limits.known(device.id, device.id in self._marker.get())
        order = config.priority_order()
        ranked = sorted(config.devices, key=lambda d: order.index(d.id))
        slot = followed_slot(plan, plan_at, now)
        self._sun.begin(at_reading, slot, self._consumers(config, plan, slot, ranked, live), now)
        for device in ranked:
            if not self.wanted(config, device):
                continue
            self._controlled.setdefault(device.id, device)
            profile = self._profiles()[device.profile]
            steps: list[Step] = [lambda d, _: self._observe(d, snapshot, now)]
            if "charge_control" in profile:
                steps.append(lambda d, s: self._charge(d, s, plan, plan_at, now, live, snapshot))
            elif controls_battery(profile) and self.paused:
                status = self._status(device)
                status.idle(self.paused)
                # evcc sets the device now: afterwards everything is written anew
                status.incomplete = True
            elif controls_battery(profile):
                steps.append(lambda d, s: self._battery(d, s, plan, plan_at, now, snapshot, live))
            if "pv_limit" in profile:
                steps.append(lambda d, s: self._limit(d, s, plan, plan_at, now, snapshot, live))
            await self._safely(device, *steps)
        await self._limits_back(config, snapshot, now)
        self.fallback = await self._fallback_calls(self._taken(devices))

    async def _limits_back(self, config: SunflowConfig, snapshot: Snapshot, now: datetime) -> None:
        """A car gets its own charge limit back once it is unplugged or its wallbox is no longer controlled."""
        if self.vehicles is None or self.blocked:
            return
        for vehicle_id in self.vehicles.limited():
            vehicle = next((v for v in config.vehicles if v.id == vehicle_id), None)
            if vehicle is None or not vehicle.commands:
                self.vehicles.forget_limit(vehicle_id)
                continue
            boxes = [d for d in config.devices if any(v.id == vehicle_id for v in config.vehicles_at(d.id)) and self.wanted(config, d)]
            roles = [device_roles(self._profiles()[d.profile], d, snapshot) for d in boxes]
            if syncs_limit(vehicle) and any("connected" in r and r["connected"].raw_state != "off" for r in roles):
                continue
            await self.vehicles.give_limit_back(vehicle, car_limit(vehicle, snapshot.states), snapshot, now)

    def _taken(self, devices: dict[str, DeviceConfig]) -> dict[str, DeviceConfig]:
        """The devices Sunflow controls by id, as it controls them; devices: as they are set up now."""
        taken = {}
        for device_id in self._marker.get():
            device, used = devices.get(device_id), self._controlled.get(device_id)
            if used is not None and (device is None or written_to(used) != written_to(device)):
                device = used
            if device is not None:
                taken[device_id] = device
        return taken

    def _forget(self, device_id: str) -> None:
        """Sunflow no longer controls the device."""
        self._marker.clear(device_id)
        self._phases.handed_back(device_id)
        self._limits.handed_back(device_id)
        self._controlled.pop(device_id, None)

    def _left_alone(self, config: SunflowConfig, devices: Iterable[DeviceConfig]) -> None:
        """Nothing is tried on a device that is neither controlled nor still to be handed back: an error is over."""
        taken = self._marker.get()
        for device in devices:
            if device.id in taken or self.wanted(config, device):
                continue
            if self.blocked and self._switched_on(config, device):
                self._status(device).idle(self.blocked)
            if (status := self.statuses.get(device.id)) is not None:
                status.error = status.trouble_since = None

    def commanded(self) -> dict[str, float]:
        """Power (W) of the consumers Sunflow has switched on, by device id."""
        return {key: s.power_w for key, s in self.statuses.items() if s.active and s.action == "charge" and s.power_w}

    def _consumers(self, config: SunflowConfig, plan: Any, slot: Any, ranked: list[DeviceConfig], live: Any) -> list[Consumer]:
        """The consumers in the order of the priorities, with what the slot gives them."""
        planned = getattr(slot, "flex_w", None) or {}
        infos = {f.device_id: f for f in getattr(plan, "flex", None) or []}
        consumers = []
        for device in ranked:
            profile, info = self._profiles().get(device.profile, {}), infos.get(device.id)
            if (control := profile.get("charge_control")) is None:
                continue
            most = device.parameters.get("max_power") or profile.get("parameters", {}).get("max_power", {}).get("default") or 0.0
            vehicle = vehicle_of(config, info)
            consumers.append(
                Consumer(
                    device_id=device.id, planned_w=planned.get(device.name) or 0.0,
                    max_w=min(most, (vehicle_max_power(vehicle) if vehicle is not None else None) or most),
                    # evcc regulates itself, an on/off consumer has nothing in between, and "Sofort" does not wait for the sun
                    adjustable="follow" not in control and not on_or_off(profile, device) and self.wanted(config, device)
                    and not (info is not None and info.fast),
                    before_battery=before_battery(config, device.id, live, _capacity(plan)),
                )
            )
        return consumers

    async def _observe(self, device: DeviceConfig, snapshot: Snapshot, now: datetime) -> None:
        """Note in the journal what others changed on the device."""
        if self.journal is not None:
            roles = device_roles(self._profiles()[device.profile], device, snapshot).values()
            await self.journal.observe(device.id, device.name, [r.entity_id for r in roles if r.entity_id], snapshot.states, now)

    def _evcc_has(self, device: DeviceConfig) -> bool:
        """evcc controls this battery now. It writes its lock only once: a release by Sunflow would undo it for good."""
        return self._evcc_battery and controls_battery(self._profiles().get(device.profile, {}))

    def _to_take_back(
        self, device: DeviceConfig, access: DeviceAccess
    ) -> list[tuple[str, dict[str, Any], Callable[[str], None] | None]]:
        """What gives a device back to itself, in this order: action, runtime and what to forget once it went through."""
        steps: list[tuple[str, dict[str, Any], Callable[[str], None] | None]] = []
        if (phases := self._phases.of(device.id).restore()) is not None:
            steps.append((PHASES_RESTORE, phases, self._phases.handed_back))
        if access.release is not None and not self._evcc_has(device):
            steps.append((access.release, dict(RELEASE_RUNTIME), None))
        if (limit := self._limits.of(device.id)).limited:
            steps.append((PV_RELEASE, {"pv_limit": limit}, self._limits.lifted))
        return steps

    async def _fallback_calls(self, taken: dict[str, DeviceConfig]) -> list[dict[str, Any]]:
        """Calls that hand every taken-over device back (without Sunflow running), as _hand_back does."""
        calls: list[PlannedCall] = []
        for device_id, previous in self._marker.get().items():
            device = taken.get(device_id)
            if device is None or device.profile not in self._profiles():
                continue
            access = self._access_for(device)
            for action, runtime, _ in self._to_take_back(device, access):
                with self._best_effort(device):
                    calls += (await access.plan(action, runtime))[0]
            if previous and previous not in UNAVAILABLE_STATES and access.plan_mode is not None and not self._evcc_has(device):
                with self._best_effort(device):
                    calls += await access.plan_mode(previous)
        # Directly connected devices are written by the App only
        return [service_call(c) for c in calls if c.domain != DIRECT]

    @staticmethod
    @contextmanager
    def _best_effort(device: DeviceConfig) -> Iterator[None]:
        try:
            yield
        except Exception as err:  # noqa: BLE001 - what can be handed back is
            _LOGGER.debug("No fallback for %s: %s", device.name, err)

    def pv_at_limit(self) -> bool:
        """Whether a plant's output sits at the limit Sunflow set: below it the sun decides again."""
        return any(
            (output := self._outputs.get(device_id)) is None or output >= AT_LIMIT_SHARE * status.limit_w
            for device_id, status in self.statuses.items()
            if status.limit_w is not None
        )

    async def _limit(
        self, device: DeviceConfig, status: DeviceControl, plan: Any, plan_at: datetime | None, now: datetime,
        snapshot: Snapshot, live: Any,
    ) -> None:
        """Limit the PV output while the plan curtails, corrected by the export actually measured."""
        access = self._access_for(device)
        await take_over(access, self._marker, device)
        profile = self._profiles()[device.profile]
        bookkeeping = self._limit_writes.setdefault(device.id, DeviceControl(device_id=device.id, name=device.name))
        # A hybrid inverter shows what its battery does; the limit is shown besides
        shown = DeviceControl(device_id=device.id, name=device.name) if controls_battery(profile) else status
        mine = self._limits.of(device.id)
        _, _, reason = desired_action(plan, plan_at, now, N_("keine Begrenzung"))
        slot = current_slot(plan, now) if reason == t(ON_PLAN) else None
        if (getattr(slot, "curtail_w", 0.0) or 0.0) < MIN_CURTAIL_W:
            shown.reason = t("keine Begrenzung ({reason})", reason=reason) if slot is not None else reason
            if mine.limited:
                await take_back(access, bookkeeping, PV_RELEASE, shown.reason, {"pv_limit": mine}, now)
                self._limits.lifted(device.id)
            status.active, status.limit_w = True, None
            return
        rated = device_variables(profile, device, snapshot).get("max_ac_power")
        if rated is None and in_percent(profile):
            raise ExecutorError(t("„Max. AC-Leistung“ fehlt in den Kenndaten – ohne sie lässt sich die PV nicht begrenzen"))
        output, excess = self._outputs.get(device.id), export_above_plan(slot, live)
        if excess is not None:
            excess -= mine.left_to_batteries(*short_of_plan(slot, live, device.id), excess, now)
        limit = pv_limit_w(output, slot, excess, self._shares.get(device.id, 1.0))
        if self._meter.repeated and not self._meter.stands_still and mine.limited and status.limit_w is not None:
            # The meter does not show the last limit yet
            limit = status.limit_w
        if not mine.limited:
            calls, states = await access.plan(PV_SET, {"limit_w": output or 0.0})
            self._limits.limiting(device.id, calls, states, output)
        if in_flash(profile):
            limit = mine.rare(now, limit)
        limit = min(limit, rated or limit)
        refresh = profile["pv_limit"].get("refresh")
        shown.reason = t("PV auf {limit} kW begrenzt ({reason})", limit=number(limit / 1000), reason=reason)
        # Before the write: one that fails half way may have reached the device and is lifted later all the same
        status.active, status.limit_w = True, limit
        await apply(
            access, bookkeeping, PV_SET, None, now, {"limit_w": limit, "pv_limit": mine},
            refresh=parse_duration(refresh, timedelta()) if refresh else None, reason=shown.reason,
        )

    async def _restore_control_mode(self, device: DeviceConfig, access: DeviceAccess, mode: str, now: datetime) -> None:
        """Switch back into the control mode; a mode remembered while unreadable becomes the real one."""
        if self._marker.get().get(device.id) in UNAVAILABLE_STATES:
            self._marker.set(device.id, mode)
        await access.ensure_mode()
        _LOGGER.warning("%s was in mode %s: switched back into the control mode", device.name, mode)
        if self.journal is not None:
            self.journal.note(device.id, device.name, "mode", t("Steuermodus wieder eingeschaltet (stand auf „{mode}“)", mode=mode), now)

    async def _battery(
        self, device: DeviceConfig, status: DeviceControl, plan: Any, plan_at: datetime | None, now: datetime,
        snapshot: Snapshot | None = None, live: Any = None,
    ) -> None:
        action, power, reason = desired_action(plan, plan_at, now, battery=device.id)
        access = self._access_for(device)
        profile = self._profiles()[device.profile]
        if taken := await take_over(access, self._marker, device):
            mode = None
        # Left the control mode (switch lost while the integration was down, or changed in its app)
        elif (mode := wrong_mode(profile, device, snapshot)) is not None and access.ensure_mode is not None:
            await self._restore_control_mode(device, access, mode, now)
        if taken or mode is not None:
            # Out of the control mode means a reset or a reboot: values kept in RAM are gone although the entities still show them
            status.incomplete = True
        if (supported := supported_action(profile, action, power))[0] != action:
            name = t(ACTION_NAMES[action]) if action in ACTION_NAMES else action
            reason = t("{reason} ({action} kann das Gerät nicht)", reason=reason, action=name)
            action, power = supported
        defaults = {n: spec["default"] for n, spec in profile.get("parameters", {}).items() if "default" in spec}
        planned = reason == t(ON_PLAN)
        if action == "limit_discharge" and power and planned and volatile_action(profile, action):
            max_discharge = (defaults | device.parameters).get("max_discharge")
            action, power = self._discharge_budget(device.id, current_slot(plan, now), power, now, live, max_discharge)
            if action == "hold":
                reason = t("nach Plan – geplante Entladung dieser Viertelstunde verbraucht")
        refresh = parse_duration(every, timedelta()) if (every := battery_refresh(profile)) else None
        runtime: dict[str, float] = {"P": abs(power)} if power is not None else {}
        if (buffer := (defaults | device.parameters).get("grid_offset")) is not None:
            runtime["grid_offset"] = grid_buffer(buffer, current_slot(plan, now) if plan else None, planned)
        try:
            await apply(access, status, action, power, now, runtime, refresh=refresh, reason=reason)
        except Exception as err:
            if (mode := wrong_mode(profile, device, snapshot)) is not None:
                raise RuntimeError(
                    t(
                        "{error} – der Wechselrichter steht auf „{mode}“ statt „{option}“",
                        error=err, mode=mode, option=profile["control_mode"]["option"],
                    )
                ) from err
            raise
        status.doing(action, power, reason, now)
        status.grid_target_w = runtime.get("grid_offset")

    def _discharge_budget(
        self, device_id: str, slot: Any, power: float, now: datetime, live: Any, max_discharge: float | None
    ) -> tuple[str, float | None]:
        """Limit of a planned partial discharge: the slot's energy left, spread over the rest of the slot."""
        if slot is None:
            return "limit_discharge", power
        start, end = datetime.fromisoformat(str(slot.start)), datetime.fromisoformat(str(slot.end))
        budget = self._budgets.get(device_id)
        # A new slot or a replan within it: its power is meant for the rest of the slot
        if budget is None or budget.slot != start or budget.power_w != power:
            budget = DischargeBudget(slot=start, power_w=power, energy_wh=power * (end - now).total_seconds() / 3600, last=now)
            self._budgets[device_id] = budget
        # This battery's own power; the site value is the sum of all batteries and only counts for a single one
        powers = getattr(live, "battery_powers", None) or {}
        battery_w = powers.get(device_id) if powers else getattr(live, "battery_w", None)
        step = now - budget.last
        if battery_w is not None and timedelta(0) < step <= BUDGET_MAX_STEP:
            budget.used_wh += max(-battery_w, 0.0) * step.total_seconds() / 3600
        elif step > timedelta(0):
            # Not measured (sensor away, a gap): counts as used as planned, else the limit would climb
            budget.used_wh += budget.power_w * step.total_seconds() / 3600
        budget.last = now
        remaining_wh = budget.energy_wh - budget.used_wh
        if remaining_wh < BUDGET_MIN_WH:
            return "hold", None
        # Less used so far (lower load) raises the limit for the rest; the last minute counts as a whole one
        wanted = remaining_wh / (max((end - now).total_seconds(), 60.0) / 3600)
        # Between two steps the limit stays, instead of changing every minute
        if budget.limit_w is None or abs(wanted - budget.limit_w) > BUDGET_KEEP_W:
            budget.limit_w = max(math.floor(wanted / BUDGET_STEP_W + 0.5), 1) * BUDGET_STEP_W
        return "limit_discharge", min(budget.limit_w, max_discharge) if max_discharge else budget.limit_w

    async def _charge(
        self, device: DeviceConfig, status: DeviceControl, plan: Any, plan_at: datetime | None, now: datetime, live: Any,
        snapshot: Snapshot | None = None,
    ) -> None:
        if off_is_safe(self._profiles()[device.profile]):
            action, power, reason = desired_charge(plan, plan_at, now, device.name, N_("ausgeschaltet"))
            action = "stop" if action == "release" else action
        else:
            action, power, reason = desired_charge(plan, plan_at, now, device.name)
        info = next((f for f in getattr(plan, "flex", None) or [] if f.device_id == device.id), None)
        # A simple charger goes by whether something is plugged in, also without a plan
        by_hand = device.charger is None and off_is_safe(self._profiles()[device.profile]) and followed_slot(plan, plan_at, now) is None
        if (override := self._config.overrides.get(device.id)) is not None and override.paused and override.active(now):
            # Also without a plan
            action, power, reason = "stop", None, t("pausiert")
        elif info is not None and info.unknown_vehicle:
            action, power, reason = "release", None, info.reason
        elif by_hand and status.action != "charge" and not status.incomplete:
            # Switched on by hand: without a plan it is only switched off once, after Sunflow had it on
            if status.action == "stop" or getattr(getattr(plan, "plan", None), "status", None) == "no battery":
                self._sun.decided(device.id, None)
                status.active, status.action, status.power_w = True, "stop", None
                status.reason = desired_charge(plan, plan_at, now, device.name, N_("bleibt, wie es ist"))[2]
                return
        if device.charger is not None and snapshot is not None:
            # Not ready: off; a due test switches on for a moment whatever the plan says
            profile = self._profiles()[device.profile]
            overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
            roles = {r.role: r for r in preview(profile, snapshot, device.ha_device_id, overrides)}
            switch_on = roles["switch"].raw_state == "on" if "switch" in roles and roles["switch"].raw_state else None
            power_w = roles["power"].value if "power" in roles else None
            if (forced := self.chargers.step(device, switch_on, power_w, snapshot.states, now)) is not None:
                action, reason = forced
                power = (device.parameters.get("max_power") or profile.get("parameters", {}).get("max_power", {}).get("default")) if action == "charge" else None
        action, power, unplanned, reason = self._unplanned_start(action, power, reason, device, info, plan, live, now)
        access = self._access_for(device)
        await take_over(access, self._marker, device)
        aux = self._aux_due(device, snapshot, now)
        if (
            (action == "charge" or aux is not None)
            and info is not None
            # Only a sure recognition: "the only vehicle" would also let a foreign car charge
            and info.vehicle_method in ("manual", "sensor")
            and self._config.detection_of(device.id).authorize
            and "authorize" in self._profiles()[device.profile]["charge_control"]
            and (profile := self._config.charging_profile(info.vehicle_id or "", device.id)) is not None
        ):
            # Recognized without its card: start the transaction as if its (first) card had been scanned
            transaction = f"card_{profile.cards[0].number - 1}" if profile.cards else "without_card"
            await apply(access, status, "authorize", None, now, {"transaction": transaction}, reason=t("Fahrzeug erkannt: Laden freigeben"))
        if aux is not None and action != "charge":
            await self._aux_top_up(device, status, access, aux, now, snapshot)
            return
        if action == "release" and access.release is None:
            self._sun.decided(device.id, None)
            # Nothing of its own to fall back to (evcc): its previous mode until a plan is there again
            if (previous := self._marker.get().get(device.id)) and previous not in UNAVAILABLE_STATES and access.set_mode:
                await access.set_mode(previous)
        else:
            profile = self._profiles()[device.profile]
            defaults = {n: spec["default"] for n, spec in profile.get("parameters", {}).items() if "default" in spec}
            params = defaults | device.parameters
            vehicle = vehicle_of(self._config, info)
            if vehicle is not None:
                params = vehicle_current_limits(params, vehicle)
            steps = device.power_steps or {}
            roles = profile.get("roles", {})
            binary = on_or_off(profile, device)
            fast = info is not None and info.fast
            max_power = params.get("max_power") or 0
            room = None
            # evcc follows the sun itself
            by_itself = "follow" in profile["charge_control"]
            partial = unplanned or (action == "charge" and self._sun.follows(device.id))
            if not partial:
                self._sun.closed(device.id)
            if binary:
                if action == "charge" and power < SWITCH_ON_SHARE * max_power:
                    action, reason = "stop", t("nach Plan: zu wenig für die volle Leistung")
            elif partial:
                smallest = min((w for w in steps.values() if w > 0), default=None) if steps else params.get("min_power")
                params, followed, room = await self._sun_power(
                    device, status, profile, params, MIN_CHARGE_W if by_itself else smallest, unplanned, plan, now, snapshot, vehicle
                )
                if followed is None and aux is not None:
                    await self._aux_top_up(device, status, access, aux, now, snapshot)
                    return
                stop_reason, follow_reason = FOLLOW_REASONS[unplanned]
                if followed is None:
                    action, reason = "stop", t(stop_reason)
                else:
                    power, reason = followed, t(follow_reason)
                    action = "follow" if by_itself else action
            elif by_itself and action == "charge" and not fast:
                action, reason = self._with_the_sun(device, profile, power, params, current_slot(plan, now))
            elif "phase_switch" in profile and action == "charge":
                phases = await self._switch_phases(device, status, profile, params, power, True, plan, now, snapshot)
                params = params | {"phases": phases}
            if vehicle is not None:
                # Again after a phase switch: the car's phases and limits apply to the new ones too
                params = vehicle_current_limits(params, vehicle)
            runtime: dict[str, Any] = {"current_a": charge_current(power, params, room)} if action == "charge" else {}
            if (
                action == "charge"
                and (interval := params.get("current_interval_min"))
                # Charging starts anew with the current that fits now
                and status.action == "charge"
                and status.current_a is not None
                and status.last_current_write is not None
                and now - status.last_current_write < timedelta(minutes=interval)
            ):
                # A current the charger keeps: not rewritten every minute
                runtime["current_a"] = status.current_a
            if action == "charge":
                # For chargers set by power instead of current (e.g. in 100 W steps)
                runtime["power_w"] = runtime["current_a"] * VOLTS * int(params.get("phases") or 3)
                if "setpoint" in roles:
                    runtime["setpoint"] = setpoint_value(power, params)
            if steps and action == "charge":
                if (option := choose_step(steps, power)) is None:
                    action, reason = "stop", t("geplante Leistung unter der kleinsten Stufe")
                else:
                    runtime |= {"step_option": option, "step_value": level_value(option)}
                    if profile.get("relays"):
                        bound = [p for p in RELAY_PHASES if f"switch_{p}" in device.role_overrides]
                        runtime |= relay_states(int(option), bound, now.toordinal())
            if action == "charge":
                # What the device is set to: on is full power, as is evcc's mode "now"
                full = binary or "follow" in profile["charge_control"]
                power = steps[option] if steps else (max_power or power) if full else power if "setpoint" in roles else runtime["power_w"]
                self._sun.decided(device.id, power, follows=partial)
            else:
                self._sun.decided(device.id, 0.0 if action == "stop" else None)
                power = None if action == "stop" else power
            await apply(
                access, status, action, power, now, runtime, calls_every=CALLS_AGAIN.get(action), reason=reason,
                # Charging although stopped: the call got lost, or somebody started it at the charger
                calls_now=action == "stop" and (consumer_power(profile, device, snapshot) or 0.0) >= CHARGING_W,
            )
            if action == "charge" and (runtime["current_a"] != status.current_a or status.action != "charge"):
                status.current_a, status.last_current_write = runtime["current_a"], now
            if action == "release" and access.remember_value and access.set_mode:
                # The charger regulates itself with the user's current again
                if (previous := self._marker.get().get(device.id)) and previous not in UNAVAILABLE_STATES:
                    await access.set_mode(previous)
                status.current_a = None
            problems = {
                "current": self._current_problem(device, status, profile, action, now, snapshot),
                "stop": self._stop_problem(device, status, profile, action, now, snapshot),
                "phases": self._phases.of(device.id).problem,
                "wake": await self._vehicle_steps(device, status, profile, access, action, info, vehicle, now, snapshot),
            }
            self._warn(device, status, problems, now)
        status.doing(action, power, reason, now)

    async def _vehicle_steps(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], access: DeviceAccess, action: str,
        info: Any, vehicle: Vehicle | None, now: datetime, snapshot: Snapshot | None,
    ) -> str | None:
        """For the recognized car plugged in here: its charge limit (if Sunflow sets it) and waking it.

        Returns the problem when the car does not charge all the same.
        """
        if vehicle is None or snapshot is None or info is None:
            self._wake.pop(device.id, None)
            return None
        roles = device_roles(profile, device, snapshot)
        connected = roles["connected"].raw_state if "connected" in roles else "off"
        if connected != "on":
            # Unplugged; a wallbox that does not answer for a moment says nothing about the car
            if connected == "off":
                self._wake.pop(device.id, None)
                self._refreshed.discard(device.id)
            return None
        commander = self.vehicles
        if vehicle.refresh_on_plug and commander is not None and commander.can(vehicle, "wake", snapshot):
            plugged = snapshot.states.get(roles["connected"].entity_id or "", {}).get("last_changed")
            soc = snapshot.states.get(vehicle.soc_entity or "", {}).get("last_updated")
            if refresh_due(device.id in self._refreshed, plugged, soc, aux_voltage(vehicle, snapshot.states), vehicle.aux_battery.min_voltage_v):
                self._refreshed.add(device.id)
                _LOGGER.info("%s: %s plugged in with an older SoC, waking it for fresh values", device.name, vehicle.name)
                await commander.send(vehicle, "wake", snapshot, now)
        if commander is not None and syncs_limit(vehicle) and info.target is not None and not info.min_soc_charge:
            # Not the minimum SoC: that is reached soon and would cost a second command back
            wanted = limit_value(info.target, commander.limits(vehicle))
            if (limit_now := car_limit(vehicle, snapshot.states)) != wanted and commander.due(vehicle, "set_charge_limit", now):
                commander.remember_limit(vehicle, limit_now, wanted)
                await commander.send(vehicle, "set_charge_limit", snapshot, now, {"limit_pct": wanted})
        power = roles["charge_power"].value if "charge_power" in roles else None
        if isinstance(power, int | float):
            # Only a current Sunflow set itself tells whether the car takes less than it could
            setting = f"{status.current_a} A/{status.phases or '-'}" if action == "charge" and status.current_a else None
            given = {n: s["default"] for n, s in profile.get("parameters", {}).items() if "default" in s} | device.parameters
            estimator.offered(
                vehicle, snapshot.states, setting, power, now,
                current_a=status.current_a, phases=int(status.phases or given.get("phases") or 3),
            )
        limit = min(info.target or 100.0, car_limit(vehicle, snapshot.states) or 100.0)
        car_can = vehicle.wake and commander is not None and (
            commander.can(vehicle, "wake", snapshot) or commander.can(vehicle, "start_charging", snapshot)
        )
        level = estimator.assumed(vehicle) if info.soc_assumed else info.current
        state = self._wake.setdefault(device.id, WakeState())
        # Without a measured power nobody can tell whether it charges
        step = None if action == "charge" and not isinstance(power, int | float) else wake_step(
            state, action == "charge", isinstance(power, int | float) and power >= CHARGING_W,
            level is None or level < limit - 1, vehicle.wake and "wake" in profile["charge_control"], car_can, now,
        )
        if step == WALLBOX:
            _LOGGER.info("%s: %s does not start charging, waking it through the wallbox (%d/%d)", device.name, vehicle.name, state.attempts, WAKE_ATTEMPTS)
            await apply(access, DeviceControl(device_id=device.id, name=device.name), "wake", None, now, {}, reason=t("{vehicle} lädt nicht, obwohl die Wallbox freigibt", vehicle=vehicle.name))
        elif step == CAR and commander is not None:
            _LOGGER.info("%s: %s does not start charging, waking the car (%d/%d)", device.name, vehicle.name, state.attempts, WAKE_ATTEMPTS)
            await commander.send(vehicle, "wake", snapshot, now)
            await commander.send(vehicle, "start_charging", snapshot, now)
        elif step == GIVE_UP:
            tried = f"woken {state.attempts} times" if state.attempts else "no way to wake it"
            _LOGGER.warning("%s: %s does not start charging although released (%s)", device.name, vehicle.name, tried)
        if not state.given_up:
            return None
        if state.attempts:
            return t("{vehicle} lädt nicht, obwohl die Wallbox freigibt – Wecken ohne Erfolg", vehicle=vehicle.name)
        return t(
            "{vehicle} lädt nicht, obwohl die Wallbox freigibt – im Auto kann eine Ladegrenze oder Abfahrtszeit eingestellt sein",
            vehicle=vehicle.name,
        )

    def _warn(self, device: DeviceConfig, status: DeviceControl, problems: dict[str, str | None], now: datetime) -> None:
        """Show what the device does not do as told; the log gets it when it comes up, not every minute."""
        kind, text = next(((k, p) for k, p in problems.items() if p is not None), (None, None))
        if text is not None and kind != self._warned.get(device.id) and self.journal is not None:
            self.journal.note(device.id, device.name, "warning", text, now)
        self._warned[device.id] = kind
        status.warning = text

    def _with_the_sun(
        self, device: DeviceConfig, profile: dict[str, Any], power: float, params: dict[str, Any], slot: Any
    ) -> tuple[str, str]:
        """How a charger that follows the sun itself (evcc) gets what the plan gives it, and why.

        By the sun alone, by its smallest power and what the sun gives on top, or by its full power: whichever comes
        closest to the plan.
        """
        max_power = params.get("max_power") or 0
        bought = self._sun.bought(device.id)
        if bought < MIN_CHARGE_W:
            return "follow", t(FOLLOW_REASONS[False][1])
        # Limited PV shows at no meter: only a planned full power takes about what there is of it
        if curtailed(slot):
            part = power < STEADY_SHARE * max_power
        else:
            smallest = (params.get("min_current_a") or 6) * VOLTS * (params.get("phases") or 3)
            part = abs(power - max(smallest, power - bought)) < abs(max_power - power)
        if part and "minimum" in profile["charge_control"]:
            return "minimum", t(MINIMUM_AND_SUN)
        return "charge", t(ON_PLAN)

    def _unplanned_start(
        self, action: str, power: float | None, reason: str, device: DeviceConfig, info: Any, plan: Any, live: Any,
        now: datetime,
    ) -> tuple[str, float | None, bool, str]:
        """Charging from surplus the forecast missed (it would go to the grid, or a battery the consumer comes before).

        Planned PV or battery energy only goes to a consumer whose priority limits are reached now;
        power planned from the grid may run before ("Sofort" ignores the limits).
        """
        fast = info.fast if info is not None else self._config.effective_flex(device, now)[0].strategy == "fast"
        if action == "stop" and reason == t(PLAN_STOP) and self._may_use_surplus(device, info, plan, live, now):
            return "charge", 0.0, True, reason
        if (
            action == "charge"
            and not fast
            and not planned_from_grid(current_slot(plan, now))
            and (limit := unmet_limit(self._config, device.id, live, _capacity(plan), getattr(plan, "flex", None) or []))
        ):
            return "stop", None, False, limit
        return action, power, False, reason

    def _may_use_surplus(self, device: DeviceConfig, info: Any, plan: Any, live: Any, now: datetime) -> bool:
        """A consumer the plan left out may take surplus it did not foresee.

        It still needs energy, is not paused, can take part power and its conditions are met.
        """
        profile = self._profiles()[device.profile]
        roles = profile.get("roles", {})
        if device.charger is not None or not (
            device.power_steps or "current" in roles or "setpoint" in roles or "follow" in profile["charge_control"]
        ):
            return False
        if info is None or info.unknown_vehicle or info.reason or (info.need_wh or 0.0) <= 0:
            return False
        if self._config.effective_flex(device, now)[1]:
            return False
        capacity = _capacity(plan)
        if unmet_limit(self._config, device.id, live, capacity, getattr(plan, "flex", None) or []):
            return False
        return self._sun.spare(device.id) > 0 or self._status(device).reason == t(UNPLANNED)

    async def _sun_power(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], params: dict[str, Any],
        smallest: float | None, unplanned: bool, plan: Any, now: datetime, snapshot: Snapshot | None, vehicle: Vehicle | None,
    ) -> tuple[dict[str, Any], float | None, float | None]:
        """Phases and power of a consumer that follows the sun (None: off), and the most there is for it."""
        room: float | None
        if unplanned:
            power = room = self._sun.spare(device.id)
        else:
            power, room = self._sun.planned(device.id)
            power = min(power, room) if room is not None else power
        if "phase_switch" in profile:
            # The sun there is decides the phases; their smallest current whether it charges
            phases = await self._switch_phases(device, status, profile, params, max(power, 0.0), False, plan, now, snapshot)
            params = params | {"phases": phases}
            if vehicle is not None:
                # A one-phase car takes its smallest power on one phase, whatever the charger is set to
                params = vehicle_current_limits(params, vehicle)
        minimum = smallest if smallest is not None else (params.get("min_current_a") or 6) * VOLTS * (params.get("phases") or 3)
        running = status.action in CONSUMING
        followed = self._sun.gate(
            device.id, power, room, minimum, now, running,
            planned=not unplanned, on_spare=running and status.reason == t(UNPLANNED),
        )
        return params, followed, room

    def _stop_problem(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], action: str, now: datetime,
        snapshot: Snapshot | None,
    ) -> str | None:
        """The consumer goes on although Sunflow stopped it a while ago."""
        if action != "stop" or status.action != "stop" or status.since is None or now - status.since < STOP_ARRIVES:
            return None
        if (power := consumer_power(profile, device, snapshot) or 0.0) < CHARGING_W:
            return None
        return t(
            "Nimmt weiter {power} kW auf, obwohl Sunflow angehalten hat – der Befehl kommt nicht an oder das Gerät wird anderswo eingeschaltet",
            power=number(power / 1000),
        )

    def _current_problem(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], action: str, now: datetime,
        snapshot: Snapshot | None,
    ) -> str | None:
        """The charger does not take the current Sunflow sets (it reports what it allows)."""
        if (
            action == "charge"
            and snapshot is not None
            and "allowed_current" in profile.get("roles", {})
            and status.current_a is not None
            and status.last_current_write is not None
            and now - status.last_current_write >= CURRENT_ARRIVES
        ):
            roles = device_roles(profile, device, snapshot)
            allowed = roles["allowed_current"].value if "allowed_current" in roles else None
            # Without a car some chargers report 0 A, which says nothing about the current
            waiting = allowed == 0 and "connected" in roles and roles["connected"].raw_state == "off"
            if isinstance(allowed, int | float) and not waiting and allowed < status.current_a - 1:
                return t(
                    "Wallbox erlaubt nur {allowed} A statt der vorgegebenen {current} A – der Ladestrom kommt nicht an (z. B. Logikmodus oder Lastmanagement der Wallbox)",
                    allowed=f"{allowed:.0f}", current=status.current_a,
                )
        return None

    async def _switch_phases(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], params: dict[str, Any],
        wanted_w: float, steady: bool, plan: Any, now: datetime, snapshot: Snapshot | None,
    ) -> int:
        """Phases to charge with now; switches the charger when the rules say so."""
        state = self._phases.of(device.id)
        current = current_phases(profile, device, snapshot, params, state)
        state.add(now, wanted_w)
        if not phases_switchable(profile, device, snapshot):
            status.phases = current
            return current
        slot = next_slot(plan, now)
        ahead = (getattr(slot, "flex_w", None) or {}).get(device.name) if slot is not None else None
        target = choose_phases(current, now, wanted_w, state, PhaseSettings.of(params), steady, ahead)
        reason = t("Phasenumschaltung {current} → {target}", current=current, target=target)
        if target != current and await self._set_phases(device, profile, current, target, now, snapshot, reason):
            current = target
        status.phases = current
        return current

    async def _set_phases(
        self, device: DeviceConfig, profile: dict[str, Any], current: int, target: int, now: datetime,
        snapshot: Snapshot | None, reason: str,
    ) -> bool:
        """Switch the charger; if that fails it charges on with the phases it has, and the switch is tried again later."""
        state = self._phases.of(device.id)
        if state.retry_at is not None and now < state.retry_at:
            return False
        if state.restore() is None:
            # Saved before the write: one without an answer may have reached the charger
            state.mode = phase_option(profile["phase_switch"].get("remember", {}).get("key"), device, snapshot)
            state.before = current
            self._phases.save(device.id)
        bookkeeping = DeviceControl(device_id=device.id, name=device.name)
        try:
            written = await apply(self._access_for(device), bookkeeping, PHASES_ONE if target == 1 else PHASES_THREE, None, now, reason=reason)
            problem = None if written else bookkeeping.note
        except (ExecutorError, HAError, TransportError) as err:
            problem = str(err)
        if problem is not None:
            _LOGGER.warning("%s: not switched to %d phases: %s", device.name, target, problem)
            state.failed(now, t("Phasen nicht umgeschaltet: {error}", error=problem))
            return False
        state.phases = target
        state.switched(now)
        self._phases.save(device.id)
        # Some cars hang after a phase switch: they get their time again before being woken
        if (wake := self._wake.get(device.id)) is not None:
            wake.restart(now)
        _LOGGER.info("%s: %d -> %d phases", device.name, current, target)
        return True

    def aux_charging_until(self, device_id: str, now: datetime) -> datetime | None:
        """End of the running 12 V top-up at a wallbox, None without one."""
        state = self._aux.get(device_id)
        return state.until if state and state.until and state.until > now else None

    def _aux_due(self, device: DeviceConfig, snapshot: Snapshot | None, now: datetime) -> tuple[Vehicle, AuxCharge] | None:
        """The plugged-in vehicle whose 12 V battery is being topped up now, with the top-up."""
        state = self._aux.setdefault(device.id, AuxCharge())
        if snapshot is None or not any(v.aux_battery.voltage_entity for v in self._config.vehicles_at(device.id)):
            state.until = None
            return None
        profile = self._profiles()[device.profile]
        overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
        roles = {r.role: r for r in preview(profile, snapshot, device.ha_device_id, overrides)}
        connected = "connected" in roles and roles["connected"].raw_state == "on"
        vehicle = vehicle_at(self._config, device, roles, snapshot.states)[0].vehicle
        if vehicle is None:
            aux_charge_due(AuxBatteryGuard(), None, None, connected, state, now)
            return None
        voltage = aux_voltage(vehicle, snapshot.states)
        return (vehicle, state) if aux_charge_due(vehicle.aux_battery, vehicle.id, voltage, connected, state, now) else None

    async def _aux_top_up(
        self, device: DeviceConfig, status: DeviceControl, access: DeviceAccess, aux: tuple[Vehicle, AuxCharge],
        now: datetime, snapshot: Snapshot | None,
    ) -> None:
        """Charge with the smallest power (one phase if the charger switches) for the 12 V battery."""
        vehicle, state = aux
        guard = vehicle.aux_battery
        profile = self._profiles()[device.profile]
        defaults = {n: spec["default"] for n, spec in profile.get("parameters", {}).items() if "default" in spec}
        params = defaults | device.parameters
        voltage, limit = (number(v) for v in (state.voltage or 0.0, guard.min_voltage_v))
        reason = t(
            "12-V-Batterie von {vehicle} bei {voltage} V (unter {limit} V): lädt {minutes} min mit kleinster Leistung",
            vehicle=vehicle.name, voltage=voltage, limit=limit, minutes=f"{guard.charge_min:.0f}",
        )
        if "minimum" in profile["charge_control"]:
            # The device charges with its minimum itself (evcc "Min+PV")
            self._sun.decided(device.id, None)
            await apply(access, status, "minimum", None, now, {}, reason=reason)
            status.doing("minimum", None, reason, now)
            return
        phase_state = self._phases.of(device.id)
        phases = current_phases(profile, device, snapshot, params, phase_state)
        if (
            guard.one_phase
            and "phase_switch" in profile
            and phases_switchable(profile, device, snapshot)
            and phases != 1
            and phase_state.switches_on(now) < PhaseSettings.of(params).max_per_day
        ):
            if await self._set_phases(device, profile, phases, 1, now, snapshot, t("{reason}: 1 Phase", reason=reason)):
                phases = 1
        status.phases = phases
        # Some cars need more than the 6 A of the wallbox to charge at all
        params = vehicle_current_limits(params | {"phases": phases}, vehicle)
        low, high = math.ceil(params["min_current_a"]), int(params["max_current_a"])
        current = min(max(guard.current_a or low, low), high)
        power = current * VOLTS * params["phases"]
        runtime = {"current_a": current, "power_w": power}
        await apply(access, status, "charge", power, now, runtime, calls_every=CURRENT_REFRESH, reason=reason)
        if current != status.current_a or status.action != "charge":
            status.current_a, status.last_current_write = current, now
        self._sun.decided(device.id, power)
        status.doing("charge", power, reason, now)

    async def _give_back(self, device: DeviceConfig, status: DeviceControl, reason: str, mode: str | None = None) -> None:
        """Take back what Sunflow set on the device; mode: the one it had before (None: the control mode stays).

        Every part on its own: a battery that does not answer must not keep the PV limited.
        """
        self._sun.decided(device.id, None)
        access = self._access_for(device)
        failed: list[str] = []
        for action, runtime, done in self._to_take_back(device, access):
            # Only the release is what the device does from now on
            target = status if action == access.release else DeviceControl(device_id=device.id, name=device.name)
            try:
                await take_back(access, target, action, reason, runtime)
            except (ExecutorError, HAError, TransportError) as err:
                failed.append(str(err))
                continue
            if done is not None:
                done(device.id)
        if not self._limits.of(device.id).limited:
            status.limit_w = None
        if mode is not None and access.set_mode is not None and not self._evcc_has(device):
            try:
                await access.set_mode(mode)
            except (ExecutorError, HAError, TransportError) as err:
                failed.append(str(err))
            else:
                if access.journal is not None:
                    text = t("{hand_back}: Modus wieder „{previous}“", hand_back=reason, previous=mode)
                    access.journal.note(device.id, device.name, "mode", text, datetime.now(UTC))
        if failed:
            raise ExecutorError("; ".join(dict.fromkeys(failed)))

    async def _hand_back(self, device: DeviceConfig, status: DeviceControl) -> None:
        """The device as it was before Sunflow; it counts as handed back only when everything went through."""
        previous = self._marker.get().get(device.id)
        # A mode remembered while the device did not answer (older versions) is never written back
        mode = previous if previous and previous not in UNAVAILABLE_STATES else None
        await self._give_back(device, status, t(HAND_BACK), mode)
        if self._evcc_has(device):
            # The battery follows once evcc leaves it alone
            status.idle(t(EVCC_HAS_IT))
            return
        self._forget(device.id)
        status.idle(t("An das Gerät zurückgegeben"))
        # Taken over again, everything is written anew
        status.last_action = None

    async def hand_back_device(self, device: DeviceConfig) -> str | None:
        """Hand one device back now (it is switched off or removed in the setup); the error if that failed.

        The step of every minute tries it again until the device takes it.
        """
        async with self._lock:
            if (taken := self._taken({device.id: device}).get(device.id)) is None:
                return None
            await self._safely(taken, self._hand_back)
            return self._status(taken).error

    async def release_all(self, config: SunflowConfig) -> None:
        """App shutdown: batteries to self-consumption (mode kept), the rest as before Sunflow; all at once."""
        async with self._lock:
            taken = self._taken({d.id: d for d in [*config.disabled_devices, *config.devices]})
            await asyncio.gather(*(self._release(d, t(SHUTDOWN)) for d in taken.values()))

    async def release_direct(self, config: SunflowConfig) -> bool:
        """Without Home Assistant there is no control: give the directly connected devices back; True if there are any."""
        async with self._lock:
            taken = self._taken({d.id: d for d in [*config.disabled_devices, *config.devices]})
            devices = [d for d in taken.values() if d.connection is not None]
            await asyncio.gather(*(self._release(d, t(HA_AWAY)) for d in devices))
            return bool(devices)

    async def _release(self, device: DeviceConfig, reason: str) -> None:
        if (profile := self._profiles().get(device.profile)) is None:
            _LOGGER.warning("%s not handed back: its profile %s is not loaded", device.name, device.profile)
            return

        async def give_back(device: DeviceConfig, status: DeviceControl) -> None:
            await self._give_back(device, status, reason)

        # Without Sunflow nobody would start or stop charging, nor lift a PV limit
        step = self._hand_back if "charge_control" in profile else give_back
        try:
            async with asyncio.timeout(RELEASE_TIMEOUT.total_seconds()):
                await self._safely(device, step)
        except TimeoutError:
            _LOGGER.error("%s not handed back: it did not answer in time", device.name)

    def _status(self, device: DeviceConfig) -> DeviceControl:
        status = self.statuses.setdefault(device.id, DeviceControl(device_id=device.id, name=device.name))
        status.name = device.name
        return status

    async def _safely(self, device: DeviceConfig, *steps: Step) -> None:
        """Run the steps of one device; a failing one stops neither the others nor the other devices."""
        status = self._status(device)
        errors: list[str] = []
        unexpected: Exception | None = None
        for step in steps:
            try:
                await step(device, status)
            except (ExecutorError, HAError, TransportError) as err:
                errors.append(str(err))
            except Exception as err:  # noqa: BLE001 - reported in the UI, retried next minute
                errors.append(str(err) or type(err).__name__)
                unexpected = err
        # Two steps may fail for the same reason (e.g. Home Assistant is away)
        status.error = "; ".join(dict.fromkeys(errors)) or None
        status.trouble_since = (status.trouble_since or datetime.now(UTC)) if status.error or status.warning else None
        if errors:
            self._conditions.failed(device.id, "Control of %s failed: %s", device.name, status.error, exc_info=unexpected)
        else:
            self._conditions.ok(device.id)
