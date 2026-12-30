"""Switching a charger between 1 and 3 phases: when to, and what it had before.

Many chargers do not tell their phases (action calls, registers). What Sunflow set is therefore kept in the
data directory: a restart must not forget it, nor the pause and the daily limit between two switches.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sunflow.config.models import DeviceConfig
from sunflow.devices.discovery import Snapshot
from sunflow.devices.executor import (
    DIRECT,
    STEP_DOMAINS,
    ExecutorError,
    current_matches,
    find_entity,
    plan_steps,
)
from sunflow.devices.resolver import UNAVAILABLE_STATES, device_entities

from .marker import TakeoverMarker

# Phase switching: actions besides the charge actions
PHASES_PREFIX = "phases_"
PHASES_ONE, PHASES_THREE, PHASES_RESTORE = f"{PHASES_PREFIX}one", f"{PHASES_PREFIX}three", f"{PHASES_PREFIX}restore"
MIN_PHASE_DELAY_MIN = 1.0
MIN_PHASE_INTERVAL_MIN = 5.0
PHASE_OPTIONS = {"one_phase": 1, "1": 1, "three_phases": 3, "3": 3}
# A switch that failed is tried again after this time, doubled with every further failure
PHASE_RETRY = timedelta(minutes=5)
PHASE_RETRY_MAX = timedelta(hours=1)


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
    """Recent power a charger could take, its switches and what it had before the first one."""

    samples: list[tuple[datetime, float]] = field(default_factory=list)
    last_switch: datetime | None = None
    day: date | None = None
    switches: int = 0
    # Since Sunflow switched the charger: phases it set last, phases and phase mode option from before (None: not switched)
    phases: int | None = None
    before: int | None = None
    mode: str | None = None
    # The last switch failed: why, how often in a row, and when it is tried again
    problem: str | None = None
    failures: int = 0
    retry_at: datetime | None = None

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
        self.problem, self.failures, self.retry_at = None, 0, None

    def failed(self, now: datetime, problem: str) -> None:
        """A switch did not go through."""
        self.problem, self.retry_at = problem, now + min(PHASE_RETRY * 2**self.failures, PHASE_RETRY_MAX)
        self.failures += 1

    def restore(self) -> dict[str, Any] | None:
        """What handing back has to set (runtime of PHASES_RESTORE), None when Sunflow switched nothing."""
        # An option remembered while the charger did not answer (older versions) is never written back
        if self.mode is not None and self.mode not in UNAVAILABLE_STATES:
            return {"phase_option": self.mode}
        return {"phases": self.before} if self.before is not None else None


class PhaseStore:
    """The phase state of every charger, saved with every switch."""

    def __init__(self, data_dir: Path) -> None:
        """Read what was switched before the start."""
        self._file = TakeoverMarker(data_dir, "phase_modes.json")
        self._states: dict[str, PhaseState] = {k: self._parse(v) for k, v in self._file.get().items()}

    @staticmethod
    def _parse(kept: Any) -> PhaseState:
        if not isinstance(kept, dict):
            # Only the option was kept (older version)
            return PhaseState(mode=kept)
        try:
            last, day = kept.get("last_switch"), kept.get("day")
            return PhaseState(
                last_switch=datetime.fromisoformat(last) if last else None, day=date.fromisoformat(day) if day else None,
                switches=int(kept.get("switches") or 0), phases=kept.get("phases"), before=kept.get("before"), mode=kept.get("mode"),
            )
        except TypeError, ValueError:
            return PhaseState(mode=kept.get("mode"), before=kept.get("before"), phases=kept.get("phases"))

    def of(self, device_id: str) -> PhaseState:
        """State of a charger."""
        return self._states.setdefault(device_id, PhaseState())

    def save(self, device_id: str) -> None:
        """Keep the state after a change."""
        state = self.of(device_id)
        self._file.set(
            device_id,
            {
                "mode": state.mode, "before": state.before, "phases": state.phases, "switches": state.switches,
                "last_switch": state.last_switch.isoformat() if state.last_switch else None,
                "day": state.day.isoformat() if state.day else None,
            },
        )

    def handed_back(self, device_id: str) -> None:
        """The charger has its own phases again; pause and daily limit go on counting."""
        state = self.of(device_id)
        state.phases = state.before = state.mode = state.problem = None
        state.samples = []
        if state.last_switch is None:
            self._file.clear(device_id)
        else:
            self.save(device_id)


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


def phase_options(profile: dict[str, Any]) -> dict[str, int]:
    """Phases by option of the charger's phase mode: those the profile switches with, named by each integration."""
    switch = profile.get("phase_switch", {})
    return PHASE_OPTIONS | {
        step["select"]["option"]: phases
        for name, phases in (("one", 1), ("three", 3)) for step in switch.get(name, []) if "select" in step
    }


def phase_option(key: str | None, device: DeviceConfig, snapshot: Snapshot | None) -> str | None:
    """Current option of a select of the device, e.g. the charger's phase mode."""
    if key is None or snapshot is None:
        return None
    entity_id = find_entity(device_entities(snapshot, device.ha_device_id), "select", key)
    return snapshot.states.get(entity_id or "", {}).get("state")


def shown_phases(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None) -> int | None:
    """Phases by the charger's own setting, None if it tells none (action calls, registers, an automatic mode)."""
    switch = profile.get("phase_switch")
    if switch is None or snapshot is None:
        return None
    option = phase_option(switch.get("remember", {}).get("key"), device, snapshot)
    if (phases := phase_options(profile).get(option or "")) is not None:
        return phases
    entities = device_entities(snapshot, device.ha_device_id)
    for name, phases in (("one", 1), ("three", 3)):
        try:
            calls = plan_steps(switch[name], {}, entities, "eeprom")
        except ExecutorError:
            continue
        readable = bool(calls) and all(c.entity_id is not None and c.domain != DIRECT for c in calls)
        if readable and all(current_matches(c, snapshot.states) for c in calls):
            return phases
    return None


def current_phases(
    profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None, params: dict[str, Any],
    state: PhaseState | None = None,
) -> int:
    """Phases the charger is set to: as it shows them, else as Sunflow set them last, else the configured ones."""
    if (shown := shown_phases(profile, device, snapshot)) is not None:
        return shown
    return (state.phases if state is not None else None) or int(params.get("phases") or 3)


def phases_switchable(profile: dict[str, Any], device: DeviceConfig, snapshot: Snapshot | None) -> bool:
    """The entities of the phase setting are there and answer.

    Else nothing is switched for now: the mode to restore later would be unknown, and a model
    without the setting still charges on the phases it has.
    """
    if snapshot is None:
        return True
    switch = profile["phase_switch"]
    keys = {
        (STEP_DOMAINS[kind], spec["key"])
        for name in ("one", "three") for step in switch[name] for kind, spec in step.items() if kind in STEP_DOMAINS and "key" in spec
    }
    if "remember" in switch:
        keys.add(("select", switch["remember"]["key"]))
    entities = device_entities(snapshot, device.ha_device_id)
    states = [snapshot.states.get(find_entity(entities, domain, key) or "", {}).get("state") for domain, key in keys]
    return all(state is not None and state not in UNAVAILABLE_STATES for state in states)


def phase_steps(profile: dict[str, Any], action: str, runtime: dict[str, Any]) -> list[dict[str, Any]]:
    """Steps of a phase action; restoring selects the remembered option again, else sets the number of phases from before."""
    switch = profile["phase_switch"]
    if action == PHASES_RESTORE and "phase_option" in runtime:
        return [{"select": {"key": switch["remember"]["key"], "option": "{{ phase_option }}", "storage": "eeprom", "write": "if_differs"}}]
    one = action == PHASES_ONE or (action == PHASES_RESTORE and runtime["phases"] == 1)
    return switch["one" if one else "three"]
