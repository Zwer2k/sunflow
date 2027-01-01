"""Heats a hot water tank through now and then against legionella, at the cheapest time before it is due.

Only where the user switched it on. What counts is the measured temperature, whoever heated the tank. Once the
next time falls into the plan, the run takes the cheapest contiguous slots before it, at full power; when it has
begun it goes on until the temperature is reached.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from sunflow.config.models import FlexSettings, SunflowConfig
from sunflow.i18n import t
from sunflow.log_state import load_json, save_json

from .one_time import SLOT, OneTimeLoad, best_start
from .optimizer import FlexLoad, SlotInput

if TYPE_CHECKING:
    from .plan import FlexInfo

# Never seen hot since it was switched on: heated through within a day, not only after the whole interval
FIRST_WITHIN = timedelta(days=1)
# A run that takes this much longer than calculated does not get there (a thermostat or limit stops it)
SLACK = timedelta(hours=2)
RETRY_AFTER = timedelta(days=1)


@dataclass(frozen=True, kw_only=True)
class TankState:
    """What is known of one tank; moments are None while there was none."""

    # When Sunflow began to watch it
    since: datetime
    # Last seen at the temperature
    reached: datetime | None = None
    # The run under way, and until when it must have got there
    begun: datetime | None = None
    give_up: datetime | None = None
    # The last run did not get there
    failed: datetime | None = None


@dataclass(frozen=True, kw_only=True)
class Run:
    """A planned run: slots first..first+count at power_w."""

    name: str
    first: int
    count: int
    power_w: float

    @property
    def energy_wh(self) -> float:
        """What it takes."""
        return self.count * self.power_w * (SLOT / timedelta(hours=1))


class LegionellaWatch:
    """Keeps when each tank was last hot enough, over restarts."""

    def __init__(self, data_dir: Path) -> None:
        """Load it."""
        self._path = data_dir / "legionella.json"
        self._tanks = {
            device_id: TankState(**{k: datetime.fromisoformat(v) if v else None for k, v in state.items()})
            for device_id, state in load_json(self._path, {}).items()
        }

    def _set(self, device_id: str, state: TankState) -> None:
        self._tanks[device_id] = state
        self._save()

    def _save(self) -> None:
        save_json(self._path, {
            key: {name: value.isoformat() if value else None for name, value in vars(tank).items()} for key, tank in self._tanks.items()
        })

    def of(self, device_id: str, now: datetime) -> TankState:
        """The state of a tank; watched from now on if it was not."""
        if device_id not in self._tanks:
            self._set(device_id, TankState(since=now))
        return self._tanks[device_id]

    def observe(self, config: SunflowConfig, levels: dict[str, float], now: datetime) -> bool:
        """Note the measured temperatures; True when a run has ended, so the plan can go on without it."""
        ended = False
        for device_id in [d for d in self._tanks if config.flex_of(d).legionella_c is None]:
            # Switched off: when it is switched on again, nobody knows what happened in between
            del self._tanks[device_id]
            self._save()
        for device in config.devices:
            target = config.flex_of(device.id).legionella_c
            if target is None:
                continue
            state = self.of(device.id, now)
            if (level := levels.get(device.id)) is not None and level >= target:
                ended = ended or state.begun is not None
                # Once a minute while it is hot is more than the file needs
                if state.reached is None or state.begun or state.failed or now - state.reached >= timedelta(hours=1):
                    self._set(device.id, TankState(since=state.since, reached=now))
            elif state.begun is not None and state.give_up is not None and now >= state.give_up:
                ended = True
                self._set(device.id, replace(state, begun=None, give_up=None, failed=now))
        return ended

    def begin(self, device_id: str, duration: timedelta, now: datetime) -> None:
        """The run starts with this plan."""
        state = self.of(device_id, now)
        if state.begun is None:
            self._set(device_id, replace(state, begun=now, give_up=now + duration * 2 + SLACK))


def next_due(state: TankState, settings: FlexSettings) -> datetime:
    """By when the tank has to be hot again."""
    if state.reached is not None:
        return state.reached + timedelta(days=settings.legionella_days)
    return state.since + FIRST_WITHIN


def _run(info: "FlexInfo", state: TankState, settings: FlexSettings, inputs: list[SlotInput], now: datetime) -> Run | None:
    """The cheapest slots for the run, from now on while it is under way; None: not within this plan."""
    energy = max(settings.legionella_c - info.current, 0.0) * info.wh_per_unit  # type: ignore[operator]
    load = OneTimeLoad(name=info.name, energy_wh=max(energy, 1.0), power_w=info.max_power_w)
    count = min(round(load.duration / SLOT), len(inputs))
    if state.begun is not None:
        return Run(name=info.name, first=0, count=count, power_w=load.power_w)
    due = next_due(state, settings)
    if state.failed is not None:
        due = max(due, state.failed + RETRY_AFTER)
        load.earliest = state.failed + RETRY_AFTER
    if due >= inputs[-1].start + SLOT:
        return None
    load.finish_by = max(due, now + load.duration + SLOT, (load.earliest or now) + load.duration + SLOT)
    # What is left of the sun goes before the grid, as for the one-time loads
    slots = [SimpleNamespace(start=i.start, export_w=max(i.pv_w - i.load_w, 0.0), feed_in=i.feed_in, price=i.price) for i in inputs]
    if (found := best_start(load, slots, now)) is None:
        return None
    first = next(index for index, slot in enumerate(inputs) if slot.start <= found[0] < slot.start + SLOT)
    return Run(name=info.name, first=first, count=count, power_w=load.power_w)


def plan_runs(
    config: SunflowConfig, infos: list["FlexInfo"], inputs: list[SlotInput], watch: LegionellaWatch | None, now: datetime, tz: tzinfo
) -> tuple[dict[str, Run], list[str]]:
    """The runs of this plan by device id, and what keeps a tank from being heated through."""
    runs: dict[str, Run] = {}
    warnings: list[str] = []
    for info in infos:
        settings = config.flex_of(info.device_id)
        if settings.legionella_c is None or info.kind != "heater" or watch is None or not inputs:
            continue
        device = config.device(info.device_id)
        state = watch.of(info.device_id, now)
        info.legionella_c, info.legionella_reached, info.legionella_due = settings.legionella_c, state.reached, next_due(state, settings)
        if not (config.control.enabled and config.control.devices.get(info.device_id)):
            warnings.append(t("{name}: Legionellenschutz ist an, aber Sunflow steuert das Gerät nicht.", name=info.name))
            continue
        if state.failed is not None:
            warnings.append(
                t(
                    "{name}: Der Legionellenschutz hat {target} °C am {time} nicht erreicht. Prüfe Thermostat und Grenzen des Geräts.",
                    name=info.name, target=f"{settings.legionella_c:.0f}", time=state.failed.astimezone(tz).strftime("%d.%m. %H:%M"),
                )
            )
        if info.current is None or not info.wh_per_unit or not info.max_power_w or device is None:
            continue
        if config.effective_flex(device, now)[1]:
            # Paused by the user
            continue
        if (run := _run(info, state, settings, inputs, now)) is None:
            continue
        runs[info.device_id] = run
        info.reason, info.legionella_start = None, max(inputs[run.first].start, now)
        info.legionella_wh = run.energy_wh
        if run.first == 0:
            # Full power, whatever the sun does
            info.fast = True
            watch.begin(info.device_id, SLOT * run.count, now)
    return runs, warnings


def with_runs(inputs: list[SlotInput], loads: list[FlexLoad], runs: dict[str, Run]) -> tuple[list[SlotInput], list[FlexLoad]]:
    """The runs as fixed load of their slots; the tank's own need does not run at the same time."""
    for run in runs.values():
        slots = range(run.first, run.first + run.count)
        inputs = [replace(slot, load_w=slot.load_w + run.power_w) if i in slots else slot for i, slot in enumerate(inputs)]
        loads = [
            replace(load, available=[free and i not in slots for i, free in enumerate(load.available)]) if load.name == run.name else load
            for load in loads
        ]
    return inputs, loads


def show_runs(slots: list[Any], runs: dict[str, Run]) -> None:
    """In the finished plan the runs belong to their tanks, not to the house."""
    for run in runs.values():
        for slot in slots[run.first : run.first + run.count]:
            slot.load_w -= run.power_w
            slot.flex_w[run.name] = slot.flex_w.get(run.name, 0.0) + run.power_w
