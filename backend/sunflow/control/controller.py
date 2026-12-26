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
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
import json
import logging
import math
from pathlib import Path
import re
from typing import Any

from sunflow.config.models import (
    BATTERY_PRIORITY_ID,
    AuxBatteryGuard,
    DeviceConfig,
    HeatPumpSettings,
    SunflowConfig,
    Vehicle,
)
from sunflow.control.aux_battery import AuxCharge, aux_charge_due, aux_voltage
from sunflow.control.charger import ChargerWatch
from sunflow.control.heat_pump import (
    PREFIX as HEAT_PUMP_PREFIX,
    RELEASE as HEAT_PUMP_RELEASE,
    Choice as HeatPumpChoice,
    HeatPumpTrack,
    HouseView,
    RodChoice,
    next_rod,
    next_state as next_heat_pump_state,
    runtime as heat_pump_runtime,
    state_label as heat_pump_state_label,
)
from sunflow.control.journal import ControlJournal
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
    RELEASE_RUNTIME,
    EepromGuard,
    ExecutorError,
    PlannedCall,
    current_matches,
    execute,
    find_entity,
    plan_battery,
    plan_charge,
    plan_pv_limit,
    plan_steps,
)
from sunflow.devices.profiles import battery_refresh, controls_battery, supported_action, volatile_action
from sunflow.devices.resolver import UNAVAILABLE_STATES, device_entities, preview
from sunflow.devices.site import device_parameters
from sunflow.direct.hub import DirectDevice, DirectHub, parse_duration
from sunflow.ha import HAClient
from sunflow.i18n import N_, number, t
from sunflow.log_state import load_json
from sunflow.planning.house_model import HouseModel, lower_bound, room_now
from sunflow.planning.optimizer import ON_OFF_MIN_SHARE
from sunflow.planning.vehicles import (
    car_limit,
    syncs_limit,
    vehicle_at,
    vehicle_current_limits,
)

_LOGGER = logging.getLogger(__name__)

# An older plan is not followed any more; the battery returns to self-consumption
MAX_PLAN_AGE = timedelta(minutes=30)
# Planned consumer power from which a loadpoint is switched on
MIN_CHARGE_W = 100.0
# Share of the maximum power below which a loadpoint follows the surplus (evcc itself, a
# charger with current setpoint every minute)
FOLLOW_BELOW = 0.9
# A power step this much above the planned power still counts as fitting
STEP_TOLERANCE_W = 50.0
# An on/off consumer runs when at least this share of its power is planned (as the plan does it)
SWITCH_ON_SHARE = ON_OFF_MIN_SHARE
# Grid import tolerated while following the surplus (regulation lag)
GRID_MARGIN_W = 300.0
# Already charging, it keeps the minimum current down to this share of it
KEEP_CHARGING_SHARE = 0.5
# Surplus the plan did not foresee (forecast too low): used once it lasts this long, and
# kept at the minimum through a shortfall this long, so it does not toggle every minute
SURPLUS_START = timedelta(minutes=2)
SURPLUS_STOP = timedelta(minutes=3)
UNPLANNED = N_("nutzt PV-Überschuss, den der Plan nicht erwartet hat")
PLAN_STOP = N_("nach Plan: jetzt nicht")
# The battery level of a limit counts as reached this close below (the plan releases in the slot reaching it)
SOC_TOLERANCE_PCT = 1.0
# Why part power stops or what it follows: the planned PV surplus, or the unplanned one
FOLLOW_REASONS = {
    False: (N_("zu wenig PV-Überschuss für die kleinste Leistung"), N_("folgt dem PV-Überschuss")),
    True: (PLAN_STOP, UNPLANNED),
}
# Actions of the PV limit, besides the battery and charge actions of a device
PV_LIMIT_PREFIX = "pv_"
HAND_BACK = N_("an das Gerät zurückgegeben")
SHUTDOWN = N_("Sunflow beendet")
# Reason of an action taken from the current plan slot
ON_PLAN = N_("nach Plan")
PV_SET, PV_RELEASE = f"{PV_LIMIT_PREFIX}set", f"{PV_LIMIT_PREFIX}release"
# Planned curtailment from which the output is limited
MIN_CURTAIL_W = 100.0
# Limits are written in these steps, so the minutely correction does not write every time
LIMIT_STEP_W = 100.0
# How often the hand-back calls for the integration's watchdog are planned again
FALLBACK_REFRESH = timedelta(minutes=10)
# A planned partial discharge is energy for the slot: written every minute, the limit spreads what is
# left evenly over the rest of the slot, so the grid draw stays steady (only where the limit is not
# stored in flash)
BUDGET_STEP_W = 100.0
BUDGET_MIN_WH = 5.0
BUDGET_MAX_STEP = timedelta(minutes=5)
# Phase switching of chargers: actions besides the charge actions
PHASES_PREFIX = "phases_"
# Actions that give a device back to its own logic: a direct device's keepalive stops
HANDED_BACK = {"release"}
PHASES_ONE, PHASES_THREE, PHASES_RESTORE = f"{PHASES_PREFIX}one", f"{PHASES_PREFIX}three", f"{PHASES_PREFIX}restore"
MIN_PHASE_DELAY_MIN = 1.0
MIN_PHASE_INTERVAL_MIN = 5.0
PHASE_OPTIONS = {"one_phase": 1, "1": 1, "three_phases": 3, "3": 3}
# A temporary current (amx) is sent again after this time even when unchanged
CURRENT_REFRESH = timedelta(minutes=5)
# The charger shows the current set after this long, else it did not arrive
CURRENT_ARRIVES = timedelta(minutes=2)
VOLTS = 230.0
ACTION_NAMES = {
    "hold": N_("Halten"),
    "force_charge": N_("Laden erzwingen"),
    "force_discharge": N_("Entladen erzwingen"),
    "limit_charge": N_("Laden begrenzen"),
    "limit_discharge": N_("Entladen begrenzen"),
}
# evcc states that mean evcc itself controls the home battery
EVCC_BATTERY_CONTROL = {"hold", "charge", "holdcharge"}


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
    # Action last written to the device, with the values it was written with
    last_action: str | None = None
    last_runtime: dict[str, float] | None = None
    # The last write failed part way (e.g. the committing press): written again whatever the entities show
    incomplete: bool = False
    # Something the device does not do as told (e.g. the current set does not arrive)
    warning: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)


@dataclass(kw_only=True)
class DischargeBudget:
    """Energy a planned partial discharge may take from the battery in the running slot."""

    slot: datetime
    power_w: float
    energy_wh: float
    last: datetime
    used_wh: float = 0.0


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


def desired_charge(
    plan: Any, plan_at: datetime | None, now: datetime, name: str
) -> tuple[str, float | None, str]:
    """Charge (with power), stop, or release when there is no current plan."""
    _, _, reason = desired_action(plan, plan_at, now, N_("Gerät regelt selbst"))
    if reason != t(ON_PLAN):
        return "release", None, reason
    slot = next(s for s in plan.plan.slots if datetime.fromisoformat(str(s.start)) <= now < datetime.fromisoformat(str(s.end)))
    power = (getattr(slot, "flex_w", None) or {}).get(name, 0.0)
    if power >= MIN_CHARGE_W:
        return "charge", power, t(ON_PLAN)
    return "stop", None, t(PLAN_STOP)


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


def pv_limit_w(output: Any, slot: Any, live: Any) -> float:
    """Output limit for a curtailed slot: what the plant gives now minus the export above the plan.

    Below the plan (also while already limited) the limit rises again by the difference.
    Without live values the planned curtailment is taken off the output, without the
    output off the planned PV. Rounded to steps so small fluctuations cause no writes.
    """
    if not isinstance(output, int | float):
        limit = (getattr(slot, "pv_w", 0.0) or 0.0) - slot.curtail_w
    elif live is not None and live.grid_w is not None:
        limit = output - (-live.grid_w - (getattr(slot, "export_w", 0.0) or 0.0))
    else:
        limit = output - slot.curtail_w
    return max(round(limit / LIMIT_STEP_W) * LIMIT_STEP_W, 0.0)


@dataclass(frozen=True, kw_only=True)
class PhaseSettings:
    """When a charger switches between 1 and 3 phases (its parameters)."""

    mode: int = 0
    up_w: float = 4500.0
    down_w: float = 4000.0
    up_delay: timedelta = timedelta(minutes=5)
    down_delay: timedelta = timedelta(minutes=2)
    min_interval: timedelta = timedelta(minutes=15)
    max_per_day: int = 12

    @classmethod
    def of(cls, params: dict[str, Any]) -> PhaseSettings:
        """Settings from the device parameters (defaults where missing)."""
        defaults = cls()

        def get(name: str, default: float, low: float = 0.0) -> float:
            value = params.get(name)
            return max(default if value is None else float(value), low)

        return cls(
            mode=int(get("phase_mode", defaults.mode)),
            up_w=get("phase_up_w", defaults.up_w),
            down_w=min(get("phase_down_w", defaults.down_w), get("phase_up_w", defaults.up_w)),
            # Lower bounds as in the profile, also for values stored before them
            up_delay=timedelta(minutes=get("phase_up_delay_min", 5, MIN_PHASE_DELAY_MIN)),
            down_delay=timedelta(minutes=get("phase_down_delay_min", 2, MIN_PHASE_DELAY_MIN)),
            min_interval=timedelta(minutes=get("phase_min_interval_min", 15, MIN_PHASE_INTERVAL_MIN)),
            max_per_day=int(get("phase_max_switches_day", defaults.max_per_day, 1)),
        )


@dataclass
class PhaseState:
    """Recent power a charger could take, and its switches."""

    samples: list[tuple[datetime, float]] = field(default_factory=list)
    last_switch: datetime | None = None
    day: Any = None
    switches: int = 0

    def add(self, now: datetime, power: float) -> None:
        """Remember the power for the averages; an hour is more than any delay."""
        self.samples = [(t, p) for t, p in self.samples if now - t <= timedelta(hours=1)] + [(now, power)]

    def mean(self, now: datetime, window: timedelta) -> float | None:
        """Mean over the window, None until the samples cover it (first minutes, after a gap)."""
        values = [p for t, p in self.samples if now - t <= window]
        oldest = min((t for t, _ in self.samples if now - t <= window + timedelta(minutes=1)), default=now)
        if not values or now - oldest < window:
            return None
        return sum(values) / len(values)

    def switches_on(self, now: datetime) -> int:
        """Switches made today."""
        return self.switches if self.day == now.date() else 0

    def switched(self, now: datetime) -> None:
        """Count a switch."""
        self.switches = self.switches_on(now) + 1
        self.day, self.last_switch = now.date(), now


def choose_phases(
    current: int, now: datetime, wanted_w: float, state: PhaseState, settings: PhaseSettings, steady: bool,
    ahead_w: float | None,
) -> int:
    """1 or 3 phases for the power the car may take.

    A fixed mode wins. A steady planned power (e.g. from the grid) picks the phases at
    once; following the PV surplus goes by the mean over the delay, and up only when the
    plan expects enough in the next slot as well, so passing clouds do not switch. A
    hysteresis (up above down), a minimum interval and a daily limit keep it calm.
    """
    if settings.mode in (1, 3):
        return settings.mode
    if steady:
        desired = 3 if wanted_w >= settings.up_w else 1 if wanted_w < settings.down_w else current
    elif current == 1:
        mean = state.mean(now, settings.up_delay) if settings.up_delay else wanted_w
        enough_ahead = ahead_w is None or ahead_w >= settings.down_w
        desired = 3 if mean is not None and mean >= settings.up_w and enough_ahead else 1
    else:
        mean = state.mean(now, settings.down_delay) if settings.down_delay else wanted_w
        desired = 1 if mean is not None and mean < settings.down_w else 3
    if desired == current:
        return current
    if state.last_switch is not None and now - state.last_switch < settings.min_interval:
        return current
    if state.switches_on(now) >= settings.max_per_day:
        return current
    return desired


def current_phases(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None, params: dict[str, Any]) -> int:
    """Phases the charger is set to (its phase mode), else the configured phases."""
    if snapshot is not None:
        option = phase_option(profile.get("phase_switch", {}).get("remember", {}).get("key"), device, snapshot)
        if option in PHASE_OPTIONS:
            return PHASE_OPTIONS[option]
    return int(params.get("phases") or 3)


def phase_option(key: str | None, device: DeviceConfig, snapshot: Snapshot | None) -> str | None:
    """Current option of the charger's phase mode select."""
    if key is None or snapshot is None:
        return None
    entity_id = find_entity(device_entities(snapshot, device.ha_device_id), "select", key)
    return snapshot.states.get(entity_id or "", {}).get("state")


def wrong_mode(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None) -> str | None:
    """The operating mode the device shows when it is not the one control needs (e.g. changed in its app)."""
    if (control := profile.get("control_mode")) is None:
        return None
    mode = phase_option(control["key"], device, snapshot)
    return mode if mode not in (None, control["option"], "unknown", "unavailable") else None


def phase_steps(profile: dict[str, Any], action: str) -> list[dict[str, Any]]:
    """Steps of a phase action; restoring selects the remembered option again."""
    switch = profile["phase_switch"]
    if action == PHASES_RESTORE:
        return [{"select": {"key": switch["remember"]["key"], "option": "{{ phase_option }}", "storage": "eeprom", "write": "if_differs"}}]
    return switch["one" if action == PHASES_ONE else "three"]


def next_slot(plan: Any, now: datetime) -> Any:
    """The plan slot after the one running now."""
    if plan is None:
        return None
    slots = plan.plan.slots
    return next((s for s in slots if datetime.fromisoformat(str(s.start)) > now), None)


def charge_current(power: float, params: dict[str, float]) -> int:
    """Whole amperes for a power on the configured phases, within the allowed range."""
    phases = params.get("phases") or 3
    amps = math.ceil(power / (VOLTS * phases))
    return int(min(max(amps, params.get("min_current_a") or 6), params.get("max_current_a") or 16))


def follow_surplus(
    planned: float, planned_pv: float, live: Any, charging: bool, params: dict[str, float], minimum: float | None = None
) -> float | None:
    """Power for a slot charged (partly) from PV: the plan corrected by the PV actually there.

    More PV than forecast goes to the car, less is taken from it; grid import above a
    small margin is taken from it as well. Below the minimum current it stops (None),
    with a hysteresis so it does not toggle every minute.
    """
    if live is None or live.pv_w is None:
        return planned
    power = planned + live.pv_w - planned_pv
    if (live.grid_w or 0) > GRID_MARGIN_W:
        power -= live.grid_w - GRID_MARGIN_W
    if minimum is None:
        minimum = (params.get("min_current_a") or 6) * VOLTS * (params.get("phases") or 3)
    if power >= minimum:
        return power
    return minimum if charging and power >= minimum * KEEP_CHARGING_SHARE else None


def spare_surplus(own_w: float, live: Any, battery_charge: bool) -> float | None:
    """Power a consumer can have without grid or battery.

    Its own power, what goes to the grid and, when it comes before the battery, what the
    battery is charging with.
    """
    if live is None or live.grid_w is None:
        return None
    battery = live.battery_w or 0.0
    spare = own_w - live.grid_w - max(-battery, 0.0)
    return spare + max(battery, 0.0) if battery_charge else spare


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


HEAT_PUMP_REFRESH = timedelta(minutes=10)


def temperature(states: dict[str, dict[str, Any]], entity_id: str | None) -> float | None:
    """A sensor's temperature; None when it is unknown."""
    try:
        value = float(states[entity_id]["state"]) if entity_id else None
    except KeyError, TypeError, ValueError:
        return None
    return value if value is not None and math.isfinite(value) else None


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


def evcc_controls_battery(snapshot: Snapshot) -> bool:
    """True while evcc holds or charges the home battery itself (two controllers would fight)."""
    for entity_id, state in snapshot.states.items():
        value = str(state.get("state", "")).lower()
        if entity_id.startswith("sensor.evcc") and entity_id.endswith(("battery_mode", "battery_mode_value")):
            if value in EVCC_BATTERY_CONTROL:
                return True
        if entity_id.startswith("binary_sensor.evcc") and entity_id.endswith("battery_grid_charge_active") and value == "on":
            return True
    return False


class TakeoverMarker:
    """Devices under Sunflow's control and the mode each had before, in the data directory."""

    def __init__(self, data_dir: Path, name: str = "control_active.json") -> None:
        """Initialize; name: file in the data directory."""
        self._path = data_dir / name

    @property
    def data_dir(self) -> Path:
        """Directory the marker lives in."""
        return self._path.parent

    def get(self) -> dict[str, str | None]:
        """Device id -> previous mode option (None: the mode was already right)."""
        return load_json(self._path, {})

    def set(self, device_id: str, previous_mode: str | None) -> None:
        """Remember a device Sunflow took over."""
        data = self.get()
        data[device_id] = previous_mode
        self._write(data)

    def clear(self, device_id: str) -> None:
        """Forget a device after it was handed back."""
        data = self.get()
        data.pop(device_id, None)
        self._write(data)

    def _write(self, data: dict[str, str | None]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(self._path)


@dataclass(frozen=True, kw_only=True)
class DeviceAccess:
    """Writes to one device, provided by the API layer (Home Assistant calls)."""

    # Plan the calls of an action without writing: (calls, current states)
    plan: Callable[[str, dict[str, float]], Awaitable[tuple[list[PlannedCall], dict[str, dict[str, Any]]]]]
    # Run the calls; force writes if_differs values too (refresh)
    run: Callable[[list[PlannedCall], dict[str, dict[str, Any]], bool], Awaitable[None]]
    # Switch into the control mode; returns the previous option to restore later
    ensure_mode: Callable[[], Awaitable[str | None]] | None = None
    set_mode: Callable[[str], Awaitable[None]] | None = None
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
    skip_services: bool = False,
    refresh: timedelta | None = None,
    services_on_change: bool = False,
    reason: str | None = None,
) -> None:
    """Write the action if the device shows other values; status is updated in place.

    With refresh everything is written again once that long has passed since the last
    write, for devices that fall back to their own logic without new commands.
    services_on_change: action calls (not readable back) only when the action changes
    or a refresh is due, not every minute.
    """
    if runtime is None:
        runtime = {"P": abs(power)} if power is not None else {}
    calls, states = await access.plan(action, runtime)
    if skip_services:
        # Action calls (e.g. a temporary current over MQTT) cannot be read back: sent when they change
        calls = [c for c in calls if c.entity_id is not None]
    status.last_check = now
    # Never written since the start: the entities may show what a device has already dropped on its own
    due = refresh is not None and (status.last_write is None or now - status.last_write >= refresh)
    force = due or status.incomplete
    if services_on_change and not force and status.last_action == action and status.last_runtime == runtime:
        calls = [c for c in calls if c.entity_id is not None]
    # Numbers and selects that already hold the value need no write; a press commits them
    shown = all(access.matches(c, states) for c in calls if c.service != "press")
    if not force and shown:
        if access.journal is not None:
            access.journal.settled(status.device_id)
        return
    # Only renewing what the device shows (action calls cannot be read back): kept out of the journal and the log, else they fill up every minute
    readable_shown = all(access.matches(c, states) for c in calls if c.service != "press" and c.entity_id is not None)
    routine = due and readable_shown and not status.incomplete and status.last_action == action and status.last_runtime == runtime
    # Until it went through: numbers written before a failed press would look settled next minute
    status.incomplete = True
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
    if access.journal is not None:
        error = f"{failed[0].entity_id}: {failed[0].status} ({failed[0].reason})" if failed else None
        access.journal.wrote(status.device_id, status.name, action, power, reason, calls, now, error, quiet=routine and error is None)
    if failed:
        raise RuntimeError(f"{failed[0].entity_id}: {failed[0].status} ({failed[0].reason})")
    status.note = (
        t("{entity_id}: Schreiblimit für heute erreicht, bleibt beim letzten Wert", entity_id=blocked[0].entity_id)
        if (blocked := [c for c in calls if c.status == "blocked"])
        else None
    )
    status.last_write = now
    status.last_action = action
    status.last_runtime = dict(runtime)
    status.incomplete = False
    _LOGGER.log(logging.DEBUG if routine else logging.INFO, "%s: %s %s", status.name, action, f"{power:.0f} W" if power is not None else "")


async def take_over(access: DeviceAccess, marker: TakeoverMarker, device: DeviceConfig) -> None:
    """Switch into the control mode once and remember the previous one."""
    taken = marker.get()
    # Taken over before the value was remembered (older version): remember it now
    if device.id in taken and not (access.remember_value and taken[device.id] is None):
        return
    previous = await access.ensure_mode() if access.ensure_mode else None
    marker.set(device.id, previous)
    if previous is not None and access.journal is not None:
        text = (
            t("eingestellten Wert „{previous}“ gemerkt", previous=previous)
            if access.remember_value
            else t("Steuermodus eingeschaltet (vorher „{previous}“)", previous=previous)
        )
        access.journal.note(device.id, device.name, "take_over", text, datetime.now(UTC))


async def hand_back(access: DeviceAccess, marker: TakeoverMarker, device_id: str, status: DeviceControl) -> None:
    """Self-consumption and the previous mode again; the marker is cleared only on success."""
    taken = marker.get()
    if device_id not in taken:
        return
    if access.release is not None:
        await apply(access, status, access.release, None, datetime.now(UTC), dict(RELEASE_RUNTIME), reason=t(HAND_BACK))
    if access.pv_limit:
        await apply(access, DeviceControl(device_id=device_id, name=status.name), PV_RELEASE, None, datetime.now(UTC), reason=t(HAND_BACK))
        status.limit_w = None
    # A mode remembered while the device did not answer (older versions) is never written back
    if (previous := taken[device_id]) and previous not in UNAVAILABLE_STATES and access.set_mode:
        await access.set_mode(previous)
        if access.journal is not None:
            access.journal.note(device_id, status.name, "mode", t("{hand_back}: Modus wieder „{previous}“", hand_back=t(HAND_BACK), previous=previous), datetime.now(UTC))
    marker.clear(device_id)
    status.active = False
    status.action = None
    status.reason = t("An das Gerät zurückgegeben")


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
    client: HAClient, profile: dict[str, Any], device: DeviceConfig, guard: EepromGuard, hub: DirectHub | None = None
) -> DeviceAccess:
    """Home Assistant calls for one device; every write passes the executor and its EEPROM guard.

    A directly connected device is read through the hub and written to without Home Assistant.
    """

    charging = profile.get("charge_control")
    steers_heat_pump = "heat_pump_control" in profile

    async def plan(action: str, runtime: dict[str, float]) -> tuple[list[PlannedCall], dict[str, dict[str, Any]]]:
        planned[:] = [action]
        snapshot = await fetch_snapshot(client, hub)
        entities = device_entities(snapshot, device.ha_device_id)
        if action.startswith(HEAT_PUMP_PREFIX):
            # The state's values for the chosen method; only its roles are bound
            settings = device.heat_pump or HeatPumpSettings()
            variables = heat_pump_runtime(
                action.removeprefix(HEAT_PUMP_PREFIX), settings, runtime.get("surplus_w", 0.0), str(runtime.get("rod", "free"))
            )
            bound = {k: o.entity_id for k, o in device.role_overrides.items() if o.entity_id}
            return plan_steps(profile["heat_pump_control"], variables, entities, "ram", bound), snapshot.states
        if action.startswith(PHASES_PREFIX):
            return plan_steps(phase_steps(profile, action), runtime, entities, "eeprom"), snapshot.states
        if action.startswith(PV_LIMIT_PREFIX):
            variables = percent_variables(action, device_variables(profile, device, snapshot) | runtime)
            return plan_pv_limit(
                profile, action.removeprefix(PV_LIMIT_PREFIX), device.parameters, variables, entities
            ), snapshot.states
        if charging:
            # Own consumers have no HA device: their steps address the entities chosen per role
            bound = {k: o.entity_id for k, o in device.role_overrides.items() if o.entity_id}
            variables = device_variables(profile, device, snapshot) | runtime
            return plan_charge(profile, action, device.parameters, variables, entities, bound), snapshot.states
        variables = percent_variables(action, device_variables(profile, device, snapshot) | runtime)
        return plan_battery(profile, action, device.parameters, variables, entities), snapshot.states

    def direct() -> DirectDevice | None:
        return hub.by_ha_device(device.ha_device_id) if hub else None

    # The action the calls of the next run belong to: a direct device is kept alive until handed back
    planned: list[str] = []

    async def run(calls: list[PlannedCall], states: dict[str, dict[str, Any]], force: bool = False) -> None:
        await execute(client, calls, states, guard, dry_run=False, direct=direct(), force=force)
        # Switching phases happens while charging: it neither starts nor ends the control
        if (target := direct()) is not None and planned and not planned[-1].startswith(PHASES_PREFIX):
            target.held = planned[-1] not in HANDED_BACK

    def matches(call: PlannedCall, states: dict[str, dict[str, Any]]) -> bool:
        return current_matches(call, states, direct())

    if steers_heat_pump:
        # Handed back (also by the watchdog): normal operation, the heat pump decides alone
        return DeviceAccess(plan=plan, run=run, release=HEAT_PUMP_RELEASE, matches=matches)
    if charging:
        release = "release" if "release" in charging else None
        if not (remember := charging.get("remember")):
            return DeviceAccess(plan=plan, run=run, release=release, matches=matches)

        domain = remember.get("domain", "select")

        async def remembered_entity() -> tuple[str | None, dict[str, dict[str, Any]]]:
            snapshot = await fetch_snapshot(client, hub)
            return find_entity(device_entities(snapshot, device.ha_device_id), domain, remember["key"]), snapshot.states

        async def current_option() -> str | None:
            # Only remembered here; charge and stop switch it
            entity_id, states = await remembered_entity()
            current = states.get(entity_id or "", {}).get("state")
            if entity_id is not None and (current is None or current in UNAVAILABLE_STATES):
                raise ExecutorError(t("Wert von {entity} nicht lesbar – Übernahme wartet, bis das Gerät antwortet", entity=entity_id))
            return current

        async def restore(option: str) -> None:
            entity_id, states = await remembered_entity()
            if domain == "number":
                call = PlannedCall(
                    domain="number", service="set_value", data={"value": float(option)}, entity_id=entity_id,
                    storage="volatile", write="if_differs",
                )
            else:
                call = PlannedCall(
                    domain="select", service="select_option", data={"option": option}, entity_id=entity_id,
                    storage="volatile", write="if_differs",
                )
            await execute(client, [call], states, guard, dry_run=False)

        return DeviceAccess(
            plan=plan, run=run, ensure_mode=current_option, set_mode=restore, release=release, matches=matches,
            remember_value=domain == "number",
        )

    limits = "pv_limit" in profile
    # Only the PV is controlled (e.g. a PV inverter without battery)
    release = "release" if controls_battery(profile) else None
    if not (control_mode := profile.get("control_mode")):
        return DeviceAccess(plan=plan, run=run, release=release, matches=matches, pv_limit=limits)

    async def select(option: str) -> str | None:
        snapshot = await fetch_snapshot(client, hub)
        entity_id = find_entity(device_entities(snapshot, device.ha_device_id), "select", control_mode["key"])
        if entity_id is None:
            raise ExecutorError(f"No select entity for key {control_mode['key']}")
        current = snapshot.states.get(entity_id, {}).get("state")
        if current == option:
            return None
        # Without the current mode there is nothing to restore later: wait until the device answers
        if current is None or current in UNAVAILABLE_STATES:
            raise ExecutorError(t("Modus von {entity} nicht lesbar – Übernahme wartet, bis das Gerät antwortet", entity=entity_id))
        call = PlannedCall(
            domain="select", service="select_option", data={"option": option}, entity_id=entity_id, storage="eeprom", write="always"
        )
        await execute(client, [call], snapshot.states, guard, dry_run=False)
        if call.status != "done":
            raise ExecutorError(f"Mode switch {call.status}: {call.reason}")
        return current

    async def ensure_mode() -> str | None:
        return await select(control_mode["option"])

    async def set_mode(option: str) -> None:
        await select(option)

    return DeviceAccess(
        plan=plan, run=run, ensure_mode=ensure_mode, set_mode=set_mode, release=release, matches=matches, pv_limit=limits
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
        # Phase switch mode of chargers before Sunflow switched them, restored on hand back
        self._phase_marker = TakeoverMarker(marker.data_dir, "phase_modes.json")
        self._phases: dict[str, PhaseState] = {}
        # Top-ups of the 12 V battery per wallbox
        self._aux: dict[str, AuxCharge] = {}
        self._access_for = access_for
        self._profiles = profiles
        self.statuses: dict[str, DeviceControl] = {}
        self.paused: str | None = None
        # Set while another Sunflow App runs: then this one hands everything back and waits
        self.blocked: str | None = None
        # Own loads with a battery of their own: readiness, test charges, charged energy
        self.chargers = ChargerWatch(marker.data_dir)
        # Planned partial discharge per battery
        self._budgets: dict[str, DischargeBudget] = {}
        self._config = SunflowConfig()
        # Writes of the PV limits, apart from the battery writes of the same device (refresh)
        self._limit_writes: dict[str, DeviceControl] = {}
        # Home Assistant calls that hand the taken-over devices back, for the integration's
        # watchdog when the App stops answering; refreshed now and then
        self.fallback: list[dict[str, Any]] = []
        self._fallback_at = datetime.min.replace(tzinfo=UTC)
        # Unplanned surplus per consumer: since when there is enough, since when too little
        self._surplus_since: dict[str, datetime] = {}
        self._surplus_short: dict[str, datetime] = {}
        # Surplus handed out in this tick (the live values do not show it yet)
        self._surplus_used = 0.0
        self._lock = asyncio.Lock()
        # Chosen state per heat pump (minimum time, block limits); Home Assistant's time zone for "a day"
        self._heat_pumps: dict[str, HeatPumpTrack] = {}
        self.tz: tzinfo = UTC
        # What it would recommend to heat pumps it does not steer yet (shadow mode)
        self.heat_pump_shadow: dict[str, HeatPumpChoice] = {}
        # The built-in heating rod's state per heat pump, set or (shadow mode) recommended
        self.heat_pump_rod: dict[str, RodChoice] = {}
        # The learned house (set by the runner while it predicts better than "it stays")
        self.house_model: HouseModel | None = None

    def controllable(self, device: DeviceConfig) -> bool:
        """A battery with a control primitive, a loadpoint with charge control or a PV limit."""
        profile = self._profiles()[device.profile]
        return controls_battery(profile) or "charge_control" in profile or "pv_limit" in profile or "heat_pump_control" in profile

    def eligible(self, config: SunflowConfig, device: DeviceConfig) -> str | None:
        """Why a device cannot be controlled, None if it can."""
        profile = self._profiles()[device.profile]
        if "heat_pump_control" in profile:
            steered = device.heat_pump is not None and (device.heat_pump.method or device.heat_pump.rod)
            return None if steered else t("keine Ansteuerung gewählt")
        if "charge_control" in profile or ("pv_limit" in profile and not controls_battery(profile)):
            return None
        if not controls_battery(profile):
            return t("nicht steuerbar")
        if device.test_passed_at is None:
            return t("Gerätetest noch nicht bestanden")
        return None

    def wanted(self, config: SunflowConfig, device: DeviceConfig) -> bool:
        """Control is on for this device and it passed the checks."""
        # A profile no longer loaded: one device must not stop the control step of the others
        if device not in config.devices or self.blocked or device.profile not in self._profiles():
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
        # Disabled devices are not controlled, but one taken over earlier is handed back properly
        devices = {d.id: d for d in [*config.disabled_devices, *config.devices]}
        self._config = config
        # Devices taken over earlier but no longer wanted (switched off, removed, test reset)
        for device_id in list(self._marker.get()):
            device = devices.get(device_id)
            if device is None or not self.wanted(config, device):
                await self._safely(device_id, device, self._hand_back)
        self.paused = self.blocked or (
            t("evcc steuert gerade den Hausspeicher – Sunflow wartet") if evcc_controls_battery(snapshot) else None
        )
        self._surplus_used = 0.0
        order = config.priority_order()
        for device in sorted(config.devices, key=lambda d: order.index(d.id)):
            if not self.wanted(config, device):
                self._heat_pump_shadow(config, device, plan, plan_at, now, live, snapshot)
                continue
            profile = self._profiles()[device.profile]
            if self.journal is not None:
                overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
                roles = [r.entity_id for r in preview(profile, snapshot, device.ha_device_id, overrides) if r.entity_id]
                await self.journal.observe(device.id, device.name, roles, snapshot.states, now)
            if "heat_pump_control" in profile:
                await self._safely(device.id, device, lambda d, s: self._heat_pump(d, s, plan, plan_at, now, live, snapshot))
            elif "charge_control" in profile:
                await self._safely(device.id, device, lambda d, s: self._charge(d, s, plan, plan_at, now, live, snapshot))
            elif not controls_battery(profile):
                pass
            elif self.paused:
                self._status(device).reason = self.paused
            else:
                await self._safely(device.id, device, lambda d, s: self._battery(d, s, plan, plan_at, now, snapshot, live))
            if "pv_limit" in profile:
                await self._safely(device.id, device, lambda d, s: self._limit(d, s, plan, plan_at, now, snapshot, live))
        if now - self._fallback_at >= FALLBACK_REFRESH:
            self._fallback_at = now
            self.fallback = await self._fallback_calls(devices)

    async def _fallback_calls(self, devices: dict[str, DeviceConfig]) -> list[dict[str, Any]]:
        """Calls that hand every taken-over device back (without Sunflow running)."""
        calls: list[dict[str, Any]] = []
        for device_id in self._marker.get():
            if (device := devices.get(device_id)) is None:
                continue
            access = self._access_for(device)
            actions = [a for a in (access.release, PV_RELEASE if access.pv_limit else None) if a]
            for action in actions:
                try:
                    planned, _ = await access.plan(action, dict(RELEASE_RUNTIME))
                except Exception as err:  # noqa: BLE001 - the fallback is best effort
                    _LOGGER.debug("No fallback for %s: %s", device.name, err)
                    continue
                calls += [
                    {
                        "domain": c.domain,
                        "service": c.service,
                        "data": c.data,
                        "target": {"entity_id": c.entity_id} if c.entity_id else None,
                    }
                    for c in planned
                    # Directly connected devices are written by the App only
                    if c.domain != "direct"
                ]
        return calls

    async def _limit(
        self, device: DeviceConfig, status: DeviceControl, plan: Any, plan_at: datetime | None, now: datetime,
        snapshot: Snapshot, live: Any,
    ) -> None:
        """Limit the PV output while the plan curtails, corrected by the export actually measured."""
        access = self._access_for(device)
        await take_over(access, self._marker, device)
        profile = self._profiles()[device.profile]
        bookkeeping = self._limit_writes.setdefault(device.id, DeviceControl(device_id=device.id, name=device.name))
        _, _, reason = desired_action(plan, plan_at, now)
        slot = current_slot(plan, now) if reason == t(ON_PLAN) else None
        curtail = getattr(slot, "curtail_w", 0.0) or 0.0
        if curtail < MIN_CURTAIL_W:
            if status.limit_w is not None or bookkeeping.last_write is None:
                await apply(access, bookkeeping, PV_RELEASE, None, now, reason=t("keine Begrenzung ({reason})", reason=reason))
            status.limit_w = None
            status.active = True
            return
        roles = {
            r.role: r.value
            for r in preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
        }
        output = roles.get("ac_power") if isinstance(roles.get("ac_power"), int | float) else roles.get("pv_power")
        limit = pv_limit_w(output, slot, live)
        refresh = profile["pv_limit"].get("refresh")
        status.reason = t("PV auf {limit} kW begrenzt ({reason})", limit=number(limit / 1000), reason=reason)
        # Before the write: one that fails half way may have reached the device and is lifted later all the same
        status.limit_w = limit
        await apply(
            access, bookkeeping, PV_SET, None, now, {"limit_w": limit},
            refresh=parse_duration(refresh, timedelta()) if refresh else None, services_on_change=True, reason=status.reason,
        )
        status.active, status.limit_w = True, limit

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
        await take_over(access, self._marker, device)
        profile = self._profiles()[device.profile]
        # Left the control mode (switch lost while the integration was down, or changed in its app)
        if (mode := wrong_mode(profile, device, snapshot)) is not None and access.ensure_mode is not None:
            await self._restore_control_mode(device, access, mode, now)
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
            await apply(access, status, action, power, now, runtime, refresh=refresh, services_on_change=True, reason=reason)
        except Exception as err:
            if (mode := wrong_mode(profile, device, snapshot)) is not None:
                raise RuntimeError(
                    t(
                        "{error} – der Wechselrichter steht auf „{mode}“ statt „{option}“",
                        error=err, mode=mode, option=profile["control_mode"]["option"],
                    )
                ) from err
            raise
        status.active, status.action, status.power_w, status.reason = True, action, power, reason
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
        hours_left = max((end - now).total_seconds(), 60.0) / 3600
        limit = max(math.floor(remaining_wh / hours_left / BUDGET_STEP_W + 0.5), 1) * BUDGET_STEP_W
        return "limit_discharge", min(limit, max_discharge) if max_discharge else limit

    async def _charge(
        self, device: DeviceConfig, status: DeviceControl, plan: Any, plan_at: datetime | None, now: datetime, live: Any,
        snapshot: Snapshot | None = None,
    ) -> None:
        action, power, reason = desired_charge(plan, plan_at, now, device.name)
        info = next((f for f in getattr(plan, "flex", None) or [] if f.device_id == device.id), None)
        if info is not None and info.unknown_vehicle:
            action, power, reason = "release", None, info.reason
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
            # Nothing of its own to fall back to (evcc): its previous mode until a plan is there again
            if (previous := self._marker.get().get(device.id)) and previous not in UNAVAILABLE_STATES and access.set_mode:
                await access.set_mode(previous)
        else:
            profile = self._profiles()[device.profile]
            defaults = {n: spec["default"] for n, spec in profile.get("parameters", {}).items() if "default" in spec}
            params = defaults | device.parameters
            vehicle = next((v for v in self._config.vehicles if info is not None and v.id == info.vehicle_id), None)
            if vehicle is not None:
                params = vehicle_current_limits(params, vehicle)
            steps = device.power_steps or {}
            # A switch without power steps or a current setpoint: the consumer is either on or off
            roles = profile.get("roles", {})
            binary = not steps and "switch" in roles and "current" not in roles
            max_power = params.get("max_power") or 0
            # Planned from the grid (e.g. cheap night hours) the power is held, not taken from the PV surplus
            from_grid = planned_from_grid(current_slot(plan, now) if action == "charge" else None)
            partial = unplanned or (action == "charge" and power < FOLLOW_BELOW * max_power and not from_grid)
            if binary:
                if action == "charge" and power < SWITCH_ON_SHARE * max_power:
                    action, reason = "stop", t("nach Plan: zu wenig für die volle Leistung")
            elif partial and "follow" in profile["charge_control"]:
                # Without a current setpoint (evcc) the device follows the surplus itself
                action = "follow"
            elif partial:
                smallest = min((w for w in steps.values() if w > 0), default=None) if steps else params.get("min_power")
                follow = self._unplanned_power if unplanned else self._planned_power
                params, followed = await follow(device, status, profile, params, power, smallest, plan, now, live, snapshot)
                if followed is None and aux is not None:
                    await self._aux_top_up(device, status, access, aux, now, snapshot)
                    return
                stop_reason, follow_reason = FOLLOW_REASONS[unplanned]
                if followed is None:
                    action, reason = "stop", t(stop_reason)
                else:
                    power, reason = followed, t(follow_reason)
            elif "phase_switch" in profile and action == "charge":
                phases = await self._switch_phases(device, status, profile, params, power, True, plan, now, snapshot)
                params = params | {"phases": phases}
            if vehicle is not None:
                # Again after a phase switch: the car's phases and limits apply to the new ones too
                params = vehicle_current_limits(params, vehicle)
            runtime: dict[str, Any] = {"current_a": charge_current(power, params)} if action == "charge" else {}
            if (
                action == "charge"
                and (interval := params.get("current_interval_min"))
                and status.current_a is not None
                and status.last_current_write is not None
                and now - status.last_current_write < timedelta(minutes=interval)
            ):
                # A current the charger keeps: not rewritten every minute
                runtime["current_a"] = status.current_a
            if action == "charge" and "phases" in params:
                # What the current on these phases gives (e.g. one phase: at most 3.7 kW at 16 A)
                power = min(power, (params.get("max_current_a") or 16) * VOLTS * params["phases"])
            if action == "charge":
                # For chargers set by power instead of current (e.g. in 100 W steps)
                runtime["power_w"] = runtime["current_a"] * VOLTS * int(params.get("phases") or 3)
                if "setpoint" in roles:
                    runtime["setpoint"] = setpoint_value(power, params)
            if steps:
                runtime["off_option"] = off_step(steps) or ""
                runtime["off_value"] = level_value(runtime["off_option"])
                if action == "charge":
                    if (option := choose_step(steps, power)) is None:
                        action, reason = "stop", t("geplante Leistung unter der kleinsten Stufe")
                    else:
                        runtime["step_option"] = option
                        runtime["step_value"] = level_value(option)
                        if profile.get("relays"):
                            bound = [p for p in RELAY_PHASES if f"switch_{p}" in device.role_overrides]
                            runtime |= relay_states(int(option), bound, now.toordinal())
            # Steps and setpoints follow the power, not the current: always written (if it differs)
            unchanged = (
                action == "charge"
                and not steps
                and "setpoint" not in runtime
                and runtime["current_a"] == status.current_a
                and status.last_current_write is not None
                and now - status.last_current_write < CURRENT_REFRESH
            )
            # Release calls cannot be read back: sent again only on a change, not every minute
            await apply(
                access, status, action, power, now, runtime, skip_services=unchanged, reason=reason,
                services_on_change=action == "release",
            )
            if action == "charge" and not unchanged:
                status.current_a, status.last_current_write = runtime["current_a"], now
            if action == "release" and access.remember_value and access.set_mode:
                # The charger regulates itself with the user's current again
                if (previous := self._marker.get().get(device.id)) and previous not in UNAVAILABLE_STATES:
                    await access.set_mode(previous)
                status.current_a = None
            self._check_current(device, status, profile, action, now, snapshot)
            await self._vehicle_steps(device, status, profile, access, action, info, vehicle, now, snapshot)
        status.active, status.action, status.power_w, status.reason = True, action, power, reason

    async def _vehicle_steps(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], access: DeviceAccess, action: str,
        info: Any, vehicle: Vehicle | None, now: datetime, snapshot: Snapshot | None,
    ) -> None:
        """For the recognized car plugged in here: its charge limit (if Sunflow sets it) and waking it."""
        if vehicle is None or snapshot is None or info is None:
            self._wake.pop(device.id, None)
            return
        overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
        roles = {r.role: r for r in preview(profile, snapshot, device.ha_device_id, overrides)}
        if "connected" not in roles or roles["connected"].raw_state != "on":
            self._wake.pop(device.id, None)
            self._refreshed.discard(device.id)
            return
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
            if car_limit(vehicle, snapshot.states) != wanted:
                await commander.send(vehicle, "set_charge_limit", snapshot, now, {"limit_pct": wanted})
        if not vehicle.wake:
            return
        power = roles["charge_power"].value if "charge_power" in roles else None
        limit = min(info.target or 100.0, car_limit(vehicle, snapshot.states) or 100.0)
        car_can = commander is not None and (commander.can(vehicle, "wake", snapshot) or commander.can(vehicle, "start_charging", snapshot))
        state = self._wake.setdefault(device.id, WakeState())
        step = wake_step(
            state, action == "charge", isinstance(power, int | float) and power >= CHARGING_W,
            info.current is None or info.current < limit - 1, "wake" in profile["charge_control"], car_can, now,
        )
        if step == WALLBOX:
            _LOGGER.info("%s: %s does not start charging, waking it through the wallbox (%d/%d)", device.name, vehicle.name, state.attempts, WAKE_ATTEMPTS)
            await apply(access, DeviceControl(device_id=device.id, name=device.name), "wake", None, now, {}, reason=t("Auto wecken"))
        elif step == CAR and commander is not None:
            _LOGGER.info("%s: %s does not start charging, waking the car (%d/%d)", device.name, vehicle.name, state.attempts, WAKE_ATTEMPTS)
            await commander.send(vehicle, "wake", snapshot, now)
            await commander.send(vehicle, "start_charging", snapshot, now)
        elif step == GIVE_UP:
            _LOGGER.warning("%s: %s does not start charging although woken %d times", device.name, vehicle.name, WAKE_ATTEMPTS)
        if state.given_up and status.warning is None:
            status.warning = t("{vehicle} lädt nicht, obwohl die Wallbox freigibt – Wecken ohne Erfolg", vehicle=vehicle.name)
            if self.journal is not None:
                self.journal.note(device.id, device.name, "warning", status.warning, now)

    def _unplanned_start(
        self, action: str, power: float | None, reason: str, device: DeviceConfig, info: Any, plan: Any, live: Any,
        now: datetime,
    ) -> tuple[str, float | None, bool, str]:
        """Charging from surplus the forecast missed (it would go to the grid, or a battery the consumer comes before).

        Planned PV or battery energy only goes to a consumer whose priority limits are reached now;
        power planned from the grid may run before ("Sofort" ignores the limits).
        """
        if action == "stop" and reason == t(PLAN_STOP) and self._may_use_surplus(device, info, plan, live, now):
            return "charge", 0.0, True, reason
        if (
            action == "charge"
            and not planned_from_grid(current_slot(plan, now))
            and self._config.effective_flex(device, now)[0].strategy != "fast"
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
        before = before_battery(self._config, device.id, live, capacity)
        return (spare_surplus(0.0, live, before) or 0.0) > 0 or self._status(device).reason == t(UNPLANNED)

    async def _planned_power(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], params: dict[str, Any],
        power: float, smallest: float | None, plan: Any, now: datetime, live: Any, snapshot: Snapshot | None,
    ) -> tuple[dict[str, Any], float | None]:
        """Phases and power of a planned part charge, corrected by the PV actually there."""
        slot = current_slot(plan, now)
        if "phase_switch" in profile:
            # The surplus there is decides the phases; their minimum current whether it charges
            available = follow_surplus(power, getattr(slot, "pv_w", 0.0), live, True, params, 0.0) or 0.0
            phases = await self._switch_phases(device, status, profile, params, available, False, plan, now, snapshot)
            params = params | {"phases": phases}
        return params, follow_surplus(power, getattr(slot, "pv_w", 0.0), live, status.action == "charge", params, smallest)

    async def _unplanned_power(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], params: dict[str, Any],
        power: float, smallest: float | None, plan: Any, now: datetime, live: Any, snapshot: Snapshot | None,
    ) -> tuple[dict[str, Any], float | None]:
        """Phases and power from the surplus the plan did not foresee; what it takes is no longer free."""
        own = (live.consumers or {}).get(device.id, 0.0)
        before = before_battery(self._config, device.id, live, _capacity(plan))
        spare = (spare_surplus(own, live, before) or 0.0) - self._surplus_used
        if "phase_switch" in profile:
            phases = await self._switch_phases(device, status, profile, params, spare, False, plan, now, snapshot)
            params = params | {"phases": phases}
        power = self._surplus_gate(device.id, status, spare, params, smallest, now)
        if power is not None:
            self._surplus_used += max(power - own, 0.0)
        return params, power

    def _surplus_gate(
        self, device_id: str, status: DeviceControl, spare: float, params: dict[str, Any], smallest: float | None,
        now: datetime,
    ) -> float | None:
        """Power from unplanned surplus: starts once it lasts, keeps the minimum through a short dip."""
        minimum = smallest if smallest is not None else (params.get("min_current_a") or 6) * VOLTS * (params.get("phases") or 3)
        running = status.action == "charge" and status.reason == t(UNPLANNED)
        if spare >= minimum:
            self._surplus_short.pop(device_id, None)
            since = self._surplus_since.setdefault(device_id, now)
            return spare if running or now - since >= SURPLUS_START else None
        self._surplus_since.pop(device_id, None)
        if running and now - self._surplus_short.setdefault(device_id, now) < SURPLUS_STOP:
            return minimum
        self._surplus_short.pop(device_id, None)
        return None

    def _check_current(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], action: str, now: datetime,
        snapshot: Snapshot | None,
    ) -> None:
        """Warn when the charger does not take the current Sunflow sets (it reports what it allows)."""
        warning = None
        if (
            action == "charge"
            and snapshot is not None
            and "allowed_current" in profile.get("roles", {})
            and status.current_a is not None
            and status.last_current_write is not None
            and now - status.last_current_write >= CURRENT_ARRIVES
        ):
            overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
            allowed = next(
                (r.value for r in preview(profile, snapshot, device.ha_device_id, overrides) if r.role == "allowed_current"), None
            )
            if isinstance(allowed, int | float) and allowed < status.current_a - 1:
                warning = t(
                    "Wallbox erlaubt nur {allowed} A statt der vorgegebenen {current} A – der Ladestrom kommt nicht an (z. B. Logikmodus oder Lastmanagement der Wallbox)",
                    allowed=f"{allowed:.0f}", current=status.current_a,
                )
        if warning is not None and status.warning is None and self.journal is not None:
            self.journal.note(device.id, device.name, "warning", warning, now)
        status.warning = warning

    async def _switch_phases(
        self, device: DeviceConfig, status: DeviceControl, profile: dict[str, Any], params: dict[str, Any],
        wanted_w: float, steady: bool, plan: Any, now: datetime, snapshot: Snapshot | None,
    ) -> int:
        """Phases to charge with now; switches the charger when the rules say so."""
        current = current_phases(profile, device, snapshot, params)
        state = self._phases.setdefault(device.id, PhaseState())
        state.add(now, wanted_w)
        slot = next_slot(plan, now)
        ahead = (getattr(slot, "flex_w", None) or {}).get(device.name) if slot is not None else None
        target = choose_phases(current, now, wanted_w, state, PhaseSettings.of(params), steady, ahead)
        status.phases = target
        if target == current:
            return current
        await self._set_phases(device, profile, current, target, now, snapshot, t("Phasenumschaltung {current} → {target}", current=current, target=target))
        return target

    async def _set_phases(
        self, device: DeviceConfig, profile: dict[str, Any], current: int, target: int, now: datetime,
        snapshot: Snapshot | None, reason: str,
    ) -> None:
        if device.id not in self._phase_marker.get() and (remember := profile["phase_switch"].get("remember")):
            self._phase_marker.set(device.id, phase_option(remember["key"], device, snapshot))
        bookkeeping = DeviceControl(device_id=device.id, name=device.name)
        await apply(
            self._access_for(device), bookkeeping, PHASES_ONE if target == 1 else PHASES_THREE, None, now, reason=reason
        )
        self._phases.setdefault(device.id, PhaseState()).switched(now)
        # Some cars hang after a phase switch: they get their time again before being woken
        if (wake := self._wake.get(device.id)) is not None:
            wake.restart(now)
        _LOGGER.info("%s: %d -> %d phases", device.name, current, target)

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
            await apply(access, status, "minimum", None, now, {}, reason=reason)
            status.active, status.action, status.power_w, status.reason = True, "minimum", None, reason
            return
        phases = current_phases(profile, device, snapshot, params)
        phase_state = self._phases.setdefault(device.id, PhaseState())
        if (
            guard.one_phase
            and "phase_switch" in profile
            and phases != 1
            and phase_state.switches_on(now) < PhaseSettings.of(params).max_per_day
        ):
            await self._set_phases(device, profile, phases, 1, now, snapshot, t("{reason}: 1 Phase", reason=reason))
            phases = 1
        status.phases = phases
        low, high = int(params.get("min_current_a") or 6), int(params.get("max_current_a") or 16)
        current = min(max(guard.current_a or low, low), high)
        power = current * VOLTS * phases
        unchanged = (
            current == status.current_a
            and status.last_current_write is not None
            and now - status.last_current_write < CURRENT_REFRESH
        )
        await apply(access, status, "charge", power, now, {"current_a": current}, skip_services=unchanged, reason=reason)
        if not unchanged:
            status.current_a, status.last_current_write = current, now
        status.active, status.action, status.power_w, status.reason = True, "charge", power, reason

    def _outside(self, config: SunflowConfig, device: DeviceConfig, snapshot: Snapshot) -> float | None:
        """Outside temperature now: the heat pump's sensor, else the learning source."""
        role = device.role_overrides.get("outside_temperature")
        source = role.entity_id if role and role.entity_id else config.learning_sources.outdoor_temperature
        return temperature(snapshot.states, source)

    def _house_view(self, config: SunflowConfig, device: DeviceConfig, snapshot: Snapshot) -> HouseView | None:
        """The learned house with its rooms now; None without a useful model or current values."""
        house = config.house
        outside = self._outside(config, device, snapshot)
        if self.house_model is None or outside is None:
            return None
        now = room_now(house, snapshot.states)
        if now is None:
            return None
        inside, offset = now
        tz = self.tz

        def lower(moment: datetime) -> float:
            return lower_bound(house, moment, tz)

        return HouseView(
            model=self.house_model, inside=inside, offset=offset, outside=outside, upper=house.comfort_max, lower=lower
        )

    def _rod(
        self, config: SunflowConfig, device: DeviceConfig, plan: Any, on_plan: bool, now: datetime, snapshot: Snapshot,
        track: HeatPumpTrack,
    ) -> str:
        """The built-in rod's state; free without a rod or a current plan."""
        settings = device.heat_pump or HeatPumpSettings()
        if settings.rod is None:
            self.heat_pump_rod.pop(device.id, None)
            return "free"
        outside = self._outside(config, device, snapshot)
        slots = plan.plan.slots if on_plan else []
        # Colder than the band: the rod helps, whatever the outside temperature (no model needed)
        room = room_now(config.house, snapshot.states)
        cold = room is not None and sum(room) < lower_bound(config.house, now, self.tz)
        choice = next_rod(
            settings.rod, slots, now, config.heating_season.active, outside, settings.min_surplus_w, track, cold
        )
        self.heat_pump_rod[device.id] = choice
        return choice.state

    def _heat_pump_shadow(
        self, config: SunflowConfig, device: DeviceConfig, plan: Any, plan_at: datetime | None, now: datetime, live: Any,
        snapshot: Snapshot,
    ) -> None:
        """What Sunflow would recommend to a heat pump it does not steer (yet): shown, not written."""
        if device.profile not in self._profiles() or "heat_pump_control" not in self._profiles()[device.profile]:
            return
        if self.eligible(config, device) is not None:
            self.heat_pump_shadow.pop(device.id, None)
            return
        _, _, reason = desired_action(plan, plan_at, now)
        track = self._heat_pumps.setdefault(device.id, HeatPumpTrack())
        self._rod(config, device, plan, reason == t(ON_PLAN), now, snapshot, track)
        if reason != t(ON_PLAN):
            self.heat_pump_shadow[device.id] = HeatPumpChoice(state="normal", reason=reason)
            return
        settings = device.heat_pump or HeatPumpSettings()
        house = self._house_view(config, device, snapshot)
        self.heat_pump_shadow[device.id] = next_heat_pump_state(
            settings, plan.plan.slots, now, self.tz, track, getattr(live, "grid_w", None), house, config.heating_season.active,
            device.id,
        )

    async def _heat_pump(
        self, device: DeviceConfig, status: DeviceControl, plan: Any, plan_at: datetime | None, now: datetime, live: Any,
        snapshot: Snapshot,
    ) -> None:
        """Recommend a state to the heat pump: boost on surplus or cheap hours, block in dear ones."""
        access = self._access_for(device)
        await take_over(access, self._marker, device)
        settings = device.heat_pump or HeatPumpSettings()
        track = self._heat_pumps.setdefault(device.id, HeatPumpTrack())
        _, _, reason = desired_action(plan, plan_at, now)
        if reason == t(ON_PLAN):
            house = self._house_view(self._config, device, snapshot)
            choice = next_heat_pump_state(
                settings, plan.plan.slots, now, self.tz, track, getattr(live, "grid_w", None), house,
                self._config.heating_season.active, device.id,
            )
        else:
            # Without a current plan: normal operation
            track.state, track.since = "normal", now
            choice = HeatPumpChoice(state="normal", reason=reason)
        rod = self._rod(self._config, device, plan, reason == t(ON_PLAN), now, snapshot, track)
        text = t("{state}: {reason}", state=heat_pump_state_label(choice.state), reason=choice.reason)
        # Relays and setpoints are read back; the surplus is a number the heat pump may forget: refreshed
        await apply(
            access, status, f"{HEAT_PUMP_PREFIX}{choice.state}", None, now, {"surplus_w": choice.surplus_w, "rod": rod},
            refresh=HEAT_PUMP_REFRESH, reason=text,
        )
        # The state is the action; the reason says why
        status.active, status.action, status.power_w, status.reason = True, choice.state, None, choice.reason
        self.heat_pump_shadow.pop(device.id, None)

    async def _hand_back(self, device: DeviceConfig, status: DeviceControl) -> None:
        """The charger's phase mode as before Sunflow, then the device itself."""
        if previous := self._phase_marker.get().get(device.id):
            await apply(self._access_for(device), DeviceControl(device_id=device.id, name=device.name),
                        PHASES_RESTORE, None, datetime.now(UTC), {"phase_option": previous}, reason=t(HAND_BACK))
        self._phase_marker.clear(device.id)
        self._phases.pop(device.id, None)
        await hand_back(self._access_for(device), self._marker, device.id, status)

    async def hand_back_device(self, device: DeviceConfig) -> None:
        """Hand one device back now (it is switched off or removed in the setup)."""
        async with self._lock:
            if device.id in self._marker.get():
                await self._safely(device.id, device, self._hand_back)

    async def release_all(self, config: SunflowConfig) -> None:
        """App shutdown: batteries to self-consumption (mode kept), loadpoints back to their own logic."""
        for device in config.devices:
            if device.id not in self._marker.get():
                continue
            if "charge_control" in self._profiles()[device.profile]:
                # Without Sunflow nobody would start or stop charging
                await self._safely(device.id, device, self._hand_back)
            else:
                await self._safely(device.id, device, self._release_on_shutdown)

    async def _release_on_shutdown(self, device: DeviceConfig, status: DeviceControl) -> None:
        access = self._access_for(device)
        if access.release == HEAT_PUMP_RELEASE:
            # Normal operation and the built-in rod free: the heat pump decides alone again
            await apply(access, status, HEAT_PUMP_RELEASE, None, datetime.now(UTC), {}, reason=t(SHUTDOWN))
        elif access.release is not None:
            await apply(access, status, "auto", None, datetime.now(UTC), dict(RELEASE_RUNTIME), reason=t(SHUTDOWN))
        # Without Sunflow nobody would lift the limit again
        if access.pv_limit:
            await apply(access, DeviceControl(device_id=device.id, name=device.name), PV_RELEASE, None, datetime.now(UTC), reason=t(SHUTDOWN))
            status.limit_w = None

    def _status(self, device: DeviceConfig) -> DeviceControl:
        status = self.statuses.setdefault(device.id, DeviceControl(device_id=device.id, name=device.name))
        status.name = device.name
        return status

    async def _safely(
        self,
        device_id: str,
        device: DeviceConfig | None,
        step: Callable[[DeviceConfig, DeviceControl], Awaitable[None]],
    ) -> None:
        if device is None:
            # Removed from the configuration: nothing left to write to
            self._marker.clear(device_id)
            return
        status = self._status(device)
        try:
            await step(device, status)
            status.error = None
        except Exception as err:  # noqa: BLE001 - reported in the UI, retried next minute
            _LOGGER.warning("Control of %s failed: %s", device.name, err)
            status.error = str(err)
