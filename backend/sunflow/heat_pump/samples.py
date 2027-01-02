"""Recording heat pumps: every minute their values and states, stored as 5 minute means.

Design/heat_pump.md, sections 4, 13 and 15: one row per heat pump and 5 minutes in the table
heat_pump_samples of shadow.db. The peak of the flow temperature (tv_max, published every 30 s)
and compressor starts and stops come from state_changed events, so none is lost between two
samples. Rooms with a fast change (6) are taken from the flow control each minute and noted per row
in flags.ventilation. The hold curve of each heat pump is learned from the table every hour (8), with
the swing, stop margin and output range of the protection layer (10, 11); the writes are noted in events.
Unknown states, faults, the room thermostat block and the heat pump limiting the flow itself are noted once
per change in the journal. The recorder itself only reads; writing to the heat pump is the flow control's
(shadow.py, only when the user switched it on), whose set value in force is noted per row (written_c).
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
import math
from typing import Any

from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.control.journal import ControlJournal
from sunflow.devices.discovery import Snapshot
from sunflow.devices.resolver import UNAVAILABLE_STATES, normalize, preview
from sunflow.devices.site import string_powers
from sunflow.i18n import t
from sunflow.shadow.store import HEAT_PUMP_KEEP, ShadowStore

from .active import WriteTargets, write_targets
from .budget import KEEP as BUDGET_KEEP
from .curve import Knowledge
from .defaults import CURVE_READ_DAYS, CURVE_REFRESH_S, GUARD_LEARN_DAYS
from .learned import Learned, learn as learn_guard
from .limits import ControlSettings
from .shadow import FlowShadow
from .entities import EntityInfo, role_infos
from .link import HeatPumpLinks, links_heat_pump
from .presence import guests, persons_home
from .states import BYPASS, HEATING, PROGRAM, UNKNOWN, Evaluation, HeatingTracker, Reading, StateSettings, canonical, compressor_on, read

_LOGGER = logging.getLogger(__name__)

INTERVAL = timedelta(minutes=5)
PRUNE_EVERY = timedelta(days=1)
CURVE_REFRESH = timedelta(seconds=CURVE_REFRESH_S)
JOURNAL_ACTION = "heat_pump"
# Column -> role of the numeric 5 minute means
NUMERIC = {
    "tv_c": "flow_temperature",
    "tr_c": "return_temperature",
    "tvbh_c": "flow_temperature_bh",
    "setpoint_c": "flow_setpoint",
    "max_setpoint_c": "max_flow_setpoint",
    "bypass_pct": "bypass_valve",
    # Electric power of the heat pump (W), for the heating statistics
    "electric_w": "electric_power",
}
PEAK_ROLE = "flow_temperature_max"
# Tv of the UART device (profile devices), kept with each compressor stop (11)
UART_ROLE = "flow_temperature_uart"
# Roles whose changes are followed between the samples
EVENT_ROLES = (
    PEAK_ROLE, "compressor", "activity", "flow_temperature", "flow_temperature_bh", "flow_setpoint", "max_flow_setpoint", UART_ROLE,
)


def interval_start(moment: datetime) -> datetime:
    """Start of the 5 minute interval containing moment (UTC)."""
    moment = moment.astimezone(UTC)
    return moment.replace(minute=moment.minute - moment.minute % 5, second=0, microsecond=0)


def _number(state: dict[str, Any] | None, default_unit: str | None = None) -> float | None:
    if not state or state.get("state") in UNAVAILABLE_STATES:
        return None
    value, _ = normalize(state.get("state"), (state.get("attributes") or {}).get("unit_of_measurement") or default_unit, None)
    return value if value is not None and math.isfinite(value) else None


def _time(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


def off(config: SunflowConfig) -> bool:
    """Mode off ("Aus"): Sunflow neither controls nor learns, and records no heat pump samples."""
    return config.house.climate.mode == "off"


# Specific heat of water in kJ/(kg K), a litre taken as a kilogram
SPECIFIC_HEAT_WATER = 4.19


# Litres per hour in one of a flow rate's unit (Home Assistant's volume flow units)
LITRES_PER_HOUR = {"l/h": 1.0, "L/h": 1.0, "l/min": 60.0, "L/min": 60.0, "m³/h": 1000.0, "m3/h": 1000.0}


def heat_from_flow(profile: dict[str, Any], numbers: dict[str, float | None], units: dict[str, str | None]) -> float | None:
    """Heat in W from the flow rate and flow minus return, for a heat pump that reports no heat of its own
    (flow_control.heat_from_flow: the role of the flow rate; its unit from the entity, else per_hour)."""
    spec = (profile.get("flow_control") or {}).get("heat_from_flow")
    if not spec:
        return None
    rate, tv, tr = numbers.get(spec["rate"]), numbers.get("flow_temperature"), numbers.get("return_temperature")
    per_hour = spec.get("per_hour") or LITRES_PER_HOUR.get(units.get(spec["rate"]) or "")
    if rate is None or tv is None or tr is None or per_hour is None:
        return None
    return (tv - tr) * SPECIFIC_HEAT_WATER * rate * float(per_hour) / 3.6


def outside_entity(config: SunflowConfig, roles: dict[str, str | None]) -> str | None:
    """The outside temperature chosen for the house (house.outside_source); roles: role -> entity of the heat pump.

    auto: the own sensor (learning source) when set, else the heat pump's outside sensor.
    """
    own = config.learning_sources.outdoor_temperature
    match config.house.outside_source:
        case "learning_source":
            return own
        case "heat_pump":
            return roles.get("outside_temperature")
        case "heat_pump_unit":
            return roles.get("outside_temperature_unit")
    return own or roles.get("outside_temperature")


@dataclass(frozen=True, kw_only=True)
class Minute:
    """One sample of a heat pump."""

    at: datetime
    reading: Reading
    evaluation: Evaluation
    heat_w: float | None
    heat_source: str | None
    outside_c: float | None
    rooms: dict[str, float]
    # Where the outside temperature comes from (house.outside_source)
    outside_entity: str | None = None
    # Rooms changing fast in this minute, and rooms not reported for real (6): the control does not count them
    ventilation: tuple[str, ...] = ()
    stale: tuple[str, ...] = ()
    # Highest tv_max published since the previous minute (11)
    tv_peak_c: float | None = None
    # Parameters of the protection layer from the profile and the entities (10, 11)
    control: ControlSettings | None = None
    # Entities Sunflow writes to once writing for real is switched on (4)
    targets: WriteTargets | None = None
    # Heat that does not come from the heating, only recorded (6.1): persons at home, guests, PV power per string
    persons: int | None = None
    guests: float | None = None
    pv: dict[str, float] = field(default_factory=dict)


@dataclass(kw_only=True)
class Recording:
    """What is collected for one heat pump."""

    device_id: str
    name: str
    tracker: HeatingTracker
    profile: dict[str, Any]
    # What the role entities offer (options, range, step), from the last sample
    infos: dict[str, EntityInfo | None] = field(default_factory=dict)
    interval: datetime | None = None
    minutes: list[Minute] = field(default_factory=list)
    # By interval start: highest tv_max published in it, compressor starts and stops
    peaks: dict[datetime, float] = field(default_factory=dict)
    events: dict[datetime, list[dict[str, Any]]] = field(default_factory=dict)
    # The interval in which something other than heating began last
    left_heating: datetime | None = None
    # Latest values of the followed roles, for the events
    current: dict[str, float] = field(default_factory=dict)
    last: Minute | None = None
    # Highest tv_max since the last sample
    minute_peak: float | None = None
    outside_entity: str | None = None
    # What the journal was told
    noted_unknown: set[tuple[str, str]] = field(default_factory=set)
    noted_fault: bool | None = None
    noted_block: bool | None = None
    noted_limit: bool = False
    # Set value Sunflow writes for real, per minute of the interval (12); empty in the shadow
    written: list[float] = field(default_factory=list)
    # Flow target and room setpoint per minute of the interval, for the history view (shadow and active)
    flow_targets: list[float] = field(default_factory=list)
    room_setpoints: list[float] = field(default_factory=list)


class HeatPumpRecorder:
    """Samples every configured heat pump each minute and stores 5 minute rows."""

    def __init__(
        self,
        store: ShadowStore,
        profiles: Callable[[], dict[str, dict[str, Any]]],
        links: HeatPumpLinks,
        journal: ControlJournal | None = None,
    ) -> None:
        """Initialize; links checks each minute whether a heat pump is reachable and compatible."""
        self._store = store
        self._profiles = profiles
        self.links = links
        self.journal = journal
        self._recordings: dict[str, Recording] = {}
        # entity_id -> (device id, role) of the roles followed between the samples
        self._watched: dict[str, tuple[str, str]] = {}
        self._pruned_at: datetime | None = None
        # Shadow control (room correction, flow target) computed from each minute's samples
        self.flow: FlowShadow | None = None
        self._curve_task: asyncio.Task[None] | None = None

    # Events between the samples

    def on_state_changed(self, event: dict[str, Any]) -> None:
        """Peaks of tv_max, compressor starts and stops, the end of hot water and defrost."""
        data = event.get("data", {})
        if (watched := self._watched.get(data.get("entity_id"))) is None:
            return
        recording = self._recordings.get(watched[0])
        if recording is None:
            return
        role = watched[1]
        new, old = data.get("new_state") or {}, data.get("old_state") or {}
        at = _time(new.get("last_updated")) or _time(new.get("last_changed")) or datetime.now(UTC)
        if role == "activity":
            self._activity_changed(recording, old.get("state"), new.get("state"), _time(new.get("last_changed")) or at)
            return
        if role == "compressor":
            spec = recording.profile.get("roles", {}).get("compressor")
            before, after = compressor_on(spec, old.get("state")), compressor_on(spec, new.get("state"))
            if before is not None and after is not None and before != after:
                last = recording.last
                recording.events.setdefault(interval_start(at), []).append(
                    {
                        "at": at.astimezone(UTC).isoformat(),
                        "kind": "start" if after else "stop",
                        "tv_c": recording.current.get("flow_temperature"),
                        "tv_max_c": recording.current.get(PEAK_ROLE),
                        "tr_c": recording.current.get("return_temperature"),
                        "setpoint_c": recording.current.get("flow_setpoint"),
                        "max_setpoint_c": recording.current.get("max_flow_setpoint"),
                        # For classifying the stop (learned.py): TVBH, Tv of the UART node, the activity and
                        # block of the minute before
                        "tvbh_c": recording.current.get("flow_temperature_bh"),
                        "tv_uart_c": recording.current.get(UART_ROLE),
                        "activity": last.reading.activity if last is not None else None,
                        "blocked": last.reading.blocked if last is not None else None,
                        # With the heat pump's own curve: the flow setpoint that curve gave the minute before (5.1)
                        "curve_c": last.reading.curve_flow_c if last is not None else None,
                    }
                )
            return
        if (value := _number(new)) is None:
            return
        recording.current[role] = value
        if role == PEAK_ROLE:
            bucket = interval_start(at)
            recording.peaks[bucket] = max(recording.peaks.get(bucket, value), value)
            recording.minute_peak = max(recording.minute_peak if recording.minute_peak is not None else value, value)

    def _activity_changed(self, recording: Recording, old: str | None, new: str | None, at: datetime) -> None:
        if old is None or new is None or old in UNAVAILABLE_STATES or new in UNAVAILABLE_STATES:
            return
        info = recording.infos.get("activity")
        before = canonical(recording.profile, "activity", info.state_key(old) if info else None)
        after = canonical(recording.profile, "activity", info.state_key(new) if info else None)
        if UNKNOWN not in (before, after):
            recording.tracker.activity_changed(before, after, at)
            if before == HEATING and after != HEATING:
                recording.left_heating = interval_start(at)

    # Sampling

    async def tick(self, config: SunflowConfig, snapshot: Snapshot, now: datetime) -> None:
        """Take a sample of every heat pump; store the intervals that ended; clear out old rows once a day."""
        profiles = self._profiles()
        devices = [d for d in config.devices if links_heat_pump(profiles.get(d.profile, {}))]
        self.links.check(config, profiles, snapshot, now)
        for gone in set(self._recordings) - {d.id for d in devices}:
            del self._recordings[gone]
        rows: list[dict[str, Any]] = []
        watched: dict[str, tuple[str, str]] = {}
        aired: tuple[str, ...] = ()
        stale: tuple[str, ...] = ()
        if self.flow is not None:
            try:
                aired = await self.flow.observe(config, snapshot.states, now)
                # Rooms the control does not count as measured (6): left out of the row's room temperature too
                stale = self.flow.room.stale if self.flow.room is not None else ()
            except Exception:
                # The recording goes on without it
                _LOGGER.exception("Ventilation detection failed")
        sampled: dict[str, tuple[DeviceConfig, Minute | None]] = {}
        for device in devices:
            profile = profiles[device.profile]
            recording = self._recordings.get(device.id)
            if recording is None:
                recording = self._recordings[device.id] = Recording(
                    device_id=device.id, name=device.name, tracker=HeatingTracker(StateSettings.from_profile(profile)), profile=profile
                )
            elif recording.profile is not profile:
                # Profiles loaded anew: same device, the times may have changed
                recording.profile, recording.tracker.settings = profile, StateSettings.from_profile(profile)
            recording.name = device.name
            interval = interval_start(now)
            if recording.interval is not None and recording.interval != interval:
                if (row := self._row(recording)) is not None:
                    rows.append(row)
                recording.minutes = []
                recording.written = []
                recording.flow_targets = []
                recording.room_setpoints = []
                # Peaks and events of intervals that are over (also of one without samples)
                recording.peaks = {k: v for k, v in recording.peaks.items() if k >= interval}
                recording.events = {k: v for k, v in recording.events.items() if k >= interval}
            recording.interval = interval
            minute, entities = self._sample(config, device, profile, recording, snapshot, now, aired, stale)
            watched |= {entity_id: (device.id, role) for role, entity_id in entities.items() if role in EVENT_ROLES and entity_id}
            sampled[device.id] = (device, minute)
            if self.flow is not None and not self.flow.budget(device.id).seeded:
                # The writes of today so far count against the budget (virtually, from the write events);
                # tried again next minute when the table cannot be read
                log = self.flow.budget(device.id).log
                try:
                    stored = await asyncio.to_thread(self._store.heat_pump_samples, device.id, now - BUDGET_KEEP - INTERVAL)
                    log.seed([e for row in stored for e in row.get("events") or []] + self.pending_events(device.id), now)
                except Exception:
                    _LOGGER.exception("Reading the writes of today failed")
            if minute is not None:
                recording.minutes.append(minute)
                recording.last = minute
                self._note(device, recording, minute, now)
        self._watched = watched
        if self.flow is not None:
            try:
                await self.flow.tick(config, snapshot.states, sampled, now)
            except Exception:
                # The recording goes on without the shadow control
                _LOGGER.exception("Shadow flow control failed")
            for device_id, recording in self._recordings.items():
                guard = self.flow.guards.get(device_id)
                if self.flow.writing_active(device_id) and guard is not None and guard.written_c is not None:
                    recording.written.append(guard.written_c)
                if (state := self.flow.flows.get(device_id)) is not None and state.target_c is not None:
                    recording.flow_targets.append(state.target_c)
                if not off(config):
                    recording.room_setpoints.append(config.house.climate.setpoint_c)
                # The self-limit time of the states counts from Sunflow's last real write (section 4)
                recording.tracker.written_at = self.flow.real_written_at.get(device_id)
            events, self.flow.source_events = self.flow.source_events, []
            for device_id, event in events:
                if (recording := self._recordings.get(device_id)) is not None:
                    recording.events.setdefault(interval_start(now), []).append(event)
            notes, self.flow.notes = self.flow.notes, []
            for device_id, message, warn in notes:
                if (device := next((d for d in devices if d.id == device_id), None)) is not None:
                    self._journal(device, message, now, warn=warn)
            if (self._curve_task is None or self._curve_task.done()) and not off(config):
                self._curve_task = asyncio.create_task(self.learn_curves(config, now))
        if off(config):
            # Mode off (16 step 3, "Aus"): nothing recorded, nothing learned; the rows of intervals that
            # ended meanwhile (with their events) are dropped
            rows = []
        if rows:
            await asyncio.to_thread(self._store.store_heat_pump_samples, rows)
        if self._pruned_at is None or now - self._pruned_at >= PRUNE_EVERY:
            self._pruned_at = now
            removed = await asyncio.to_thread(self._store.prune_heat_pump_samples, now - HEAT_PUMP_KEEP)
            if removed:
                _LOGGER.info("Removed %s heat pump samples older than a year", removed)

    # Hold curve (8)

    @staticmethod
    def curve_key(config: SunflowConfig) -> str:
        """What the observations of a hold curve depend on besides the table: the rooms with their weights."""
        return ",".join(f"{r.entity_id}={r.weight}" for r in sorted(config.house.rooms, key=lambda r: r.entity_id))

    async def learn_curves(self, config: SunflowConfig, now: datetime) -> None:
        """Learn what rests on the table: per heat pump the hold curve (its observations hour by hour, from
        when learning began; anew when the rooms changed) and, every CURVE_REFRESH, the values of the
        protection layer."""
        if self.flow is None:
            return
        for device_id in list(self._recordings):
            try:
                await self._learn_curve(config, device_id, now)
                learned: Learned | None = self.flow.learned.get(device_id)
                if learned is None or not timedelta(0) <= now - learned.computed_at < CURVE_REFRESH:
                    rows = await asyncio.to_thread(
                        self._store.heat_pump_samples, device_id, now - timedelta(days=GUARD_LEARN_DAYS),
                    )
                    self.flow.set_learned(device_id, await asyncio.to_thread(learn_guard, rows, now))
            except Exception:
                # Tried again with the next tick
                _LOGGER.exception("Learning from the heat pump samples failed")
                return

    async def _learn_curve(self, config: SunflowConfig, device_id: str, now: datetime) -> None:
        """Take in the hours that ended since the last time and fit the hold curve anew; also fitted anew when
        the start values, the user's points or the heating surface type changed."""
        flow = self.flow
        device = next((d for d in config.devices if d.id == device_id), None)
        if flow is None or device is None or device.curve_learn_since is None:
            return
        since = device.curve_learn_since
        weights = {room.entity_id: room.weight for room in config.house.rooms}
        key = f"{self.curve_key(config)}|{since.isoformat()}"
        knowledge = flow.knowledge.get(device_id)
        if knowledge is None or knowledge.key != key:
            knowledge = Knowledge(key=key, since=since)
        advanced = knowledge.due(now)
        if advanced:
            # Hours end an interval before now: the last row of an hour is stored when its interval is over
            upto = now - INTERVAL
            start = knowledge.read_from
            while start < upto:
                end = min(start + timedelta(days=CURVE_READ_DAYS), upto)
                rows = await asyncio.to_thread(self._store.heat_pump_samples, device_id, start, end)
                knowledge.take(rows, weights, end)
                start = end
        known = flow.knowledge.get(device_id) is knowledge
        flow.knowledge[device_id] = knowledge
        current = flow.curves.get(device_id)
        if advanced or not known or current is None or current.key != flow.curve_key(device_id, config):
            curve = flow.fitted(device_id, config, now)
            recording = self._recordings.get(device_id)
            if recording and (current is None or abs(current.slope - curve.slope) > 0.05 or abs(current.shift_k - curve.shift_k) > 0.5
                              or abs(current.inertia_h - curve.inertia_h) > 0.2 * current.inertia_h):
                _LOGGER.info(
                    "%s: hold curve slope %.2f, shift %.1f K, inertia %.0f h (%.0f hours of observations)",
                    recording.name, curve.slope, curve.shift_k, curve.inertia_h, curve.hours,
                )
            # What the hours taken in taught moves from the integral part into the curve; a change by the user acts at once
            flow.set_curve(device_id, curve, learned=advanced and known)

    def _sample(
        self,
        config: SunflowConfig,
        device: DeviceConfig,
        profile: dict[str, Any],
        recording: Recording,
        snapshot: Snapshot,
        now: datetime,
        aired: tuple[str, ...] = (),
        stale: tuple[str, ...] = (),
    ) -> tuple[Minute | None, dict[str, str | None]]:
        values = preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
        entities = {v.role: v.entity_id for v in values}
        recording.infos = role_infos(profile, snapshot, device.ha_device_id, entities)
        if all(v.raw_state is None or v.raw_state in UNAVAILABLE_STATES for v in values):
            # Nothing to read (bridge away): no sample
            return None, entities
        numbers = {v.role: v.value for v in values}
        for role in EVENT_ROLES:
            if (number := numbers.get(role)) is not None:
                recording.current[role] = number
        reading = read(profile, recording.infos, {role: snapshot.states.get(e) if e else None for role, e in entities.items()}, numbers)
        evaluation = recording.tracker.evaluate(reading, now, self.links.usable(device.id))
        heat_w, source = None, None
        if config.house.heat_entity:
            heat_w, source = _number(snapshot.states.get(config.house.heat_entity), "W"), "meter"
        elif numbers.get("heat_power") is not None:
            heat_w, source = numbers["heat_power"], "measured"
        elif (from_flow := heat_from_flow(profile, numbers, {v.role: v.raw_unit for v in values})) is not None:
            heat_w, source = from_flow, "flow"
        recording.outside_entity = outside_entity(config, entities)
        rooms = {
            room.entity_id: value
            for room in config.house.rooms
            if (value := _number(snapshot.states.get(room.entity_id))) is not None
        }
        minute = Minute(
            at=now,
            reading=reading,
            evaluation=evaluation,
            heat_w=heat_w,
            heat_source=source,
            outside_c=_number(snapshot.states.get(recording.outside_entity)) if recording.outside_entity else None,
            outside_entity=recording.outside_entity,
            rooms=rooms,
            ventilation=aired,
            stale=stale,
            tv_peak_c=recording.minute_peak,
            control=ControlSettings.from_profile(profile, recording.infos, device.flow_min_c, device.flow_max_c, device.flow_deadband_k),
            targets=write_targets(profile, entities),
            persons=persons_home(snapshot.states, config.house.presence),
            guests=guests(snapshot.states, config.house.presence),
            pv=self._pv_strings(config, snapshot),
        )
        recording.minute_peak = None
        return minute, entities

    def _pv_strings(self, config: SunflowConfig, snapshot: Snapshot) -> dict[str, float]:
        """DC power per PV string (6.1); empty when it cannot be read (the recording goes on without it)."""
        try:
            return string_powers(config, self._profiles(), snapshot)
        except Exception:  # noqa: BLE001 - only recorded
            _LOGGER.debug("PV strings not read", exc_info=True)
            return {}

    def _row(self, recording: Recording) -> dict[str, Any] | None:
        """The 5 minute row of the interval that ended; None without samples."""
        minutes, interval = recording.minutes, recording.interval
        if not minutes or interval is None:
            return None

        def mean(values: list[float | None]) -> float | None:
            known = [v for v in values if v is not None]
            return sum(known) / len(known) if known else None

        def common(values: list[str]) -> str:
            # Most frequent; on a tie the later one
            return max(set(values), key=lambda v: (values.count(v), max(i for i, x in enumerate(values) if x == v)))

        peaks = [p for p in (recording.peaks.get(interval), *(m.reading.values.get(PEAK_ROLE) for m in minutes)) if p is not None]
        if PEAK_ROLE not in recording.profile.get("roles", {}):
            # Without a peak of its own the highest minute of the flow stands for it (11, a coarser swing)
            peaks = [v for m in minutes if (v := m.reading.values.get("flow_temperature")) is not None]
        compressor = [m.reading.compressor for m in minutes if m.reading.compressor is not None]
        rooms = {
            entity_id: mean([m.rooms.get(entity_id) for m in minutes])
            for entity_id in sorted({e for m in minutes for e in m.rooms})
        }
        row: dict[str, Any] = {
            "device_id": recording.device_id,
            "start": interval,
            "samples": len(minutes),
            **{column: mean([m.reading.values.get(role) for m in minutes]) for column, role in NUMERIC.items()},
            "tv_max_c": max(peaks) if peaks else None,
            "heat_w": mean([m.heat_w for m in minutes]),
            "heat_source": next((m.heat_source for m in reversed(minutes) if m.heat_source), None),
            "outside_c": mean([m.outside_c for m in minutes]),
            # The set value in force while Sunflow writes for real (mean); None in the shadow
            "written_c": sum(recording.written) / len(recording.written) if recording.written else None,
            # Flow target and room setpoint in force (means of the minutes); None when not computed
            "target_c": sum(recording.flow_targets) / len(recording.flow_targets) if recording.flow_targets else None,
            "room_setpoint_c": sum(recording.room_setpoints) / len(recording.room_setpoints) if recording.room_setpoints else None,
            "compressor": sum(compressor) / len(compressor) if compressor else None,
            "program": common([m.reading.program for m in minutes]),
            "activity": common([m.reading.activity for m in minutes]),
            "strategy": common([m.reading.strategy for m in minutes]),
            "error": next((m.reading.error for m in reversed(minutes) if m.reading.error is not None), None),
            "rooms": rooms,
            # Heat that does not come from the heating (6.1): means of the minutes
            "persons": mean([m.persons for m in minutes]),
            "guests": mean([m.guests for m in minutes]),
            "pv": {key: mean([m.pv.get(key) for m in minutes]) for key in sorted({k for m in minutes for k in m.pv})} or None,
            "events": sorted(recording.events.get(interval, []), key=lambda e: e["at"]),
            "flags": {
                # Valid only when every minute was, and nothing else began after the last one: the peak has that already
                "valid": all(m.evaluation.valid for m in minutes) and recording.left_heating != interval,
                "frozen": sorted({r for m in minutes for r in m.evaluation.frozen}),
                "after_run": sorted({r for m in minutes for r in m.evaluation.after_run}),
                "blocked": any(m.reading.blocked for m in minutes),
                "fault": any(m.reading.fault for m in minutes),
                "self_limited": any(m.evaluation.self_limited for m in minutes),
                # Rooms changing fast in any minute (6); they do not count for the room temperature of the row
                "ventilation": sorted({r for m in minutes for r in m.ventilation}),
                # Rooms not reported for real in any minute (6): left out like a fast change
                "stale": sorted({r for m in minutes for r in m.stale}),
            },
        }
        return row

    # Journal

    def _note(self, device: DeviceConfig, recording: Recording, minute: Minute, now: datetime) -> None:
        reading, evaluation = minute.reading, minute.evaluation
        for role, text in sorted(reading.unknown.items()):
            if (role, text) not in recording.noted_unknown:
                recording.noted_unknown.add((role, text))
                self._journal(device, t("Unbekannter Zustand „{value}“ ({role}) – Sunflow greift dann nicht ein.", value=text, role=role), now, warn=True)
        if reading.error is not None and reading.fault != recording.noted_fault:
            if reading.fault:
                self._journal(device, t("Störung der Wärmepumpe: {error}", error=(reading.error or "–").upper()), now, warn=True)
            elif recording.noted_fault:
                self._journal(device, t("Störung der Wärmepumpe behoben"), now)
            recording.noted_fault = reading.fault
        if reading.blocked is not None and reading.blocked != recording.noted_block:
            if reading.blocked:
                self._journal(device, t("Raumthermostat-Sperre aktiv: die Wärmepumpe heizt nicht."), now)
            elif recording.noted_block:
                self._journal(device, t("Raumthermostat-Sperre aufgehoben"), now)
            recording.noted_block = reading.blocked
        if evaluation.self_limited and not recording.noted_limit:
            self._journal(device, t("Die Wärmepumpe begrenzt den Vorlauf selbst (Absenk-Zeit, T-Vorlauf Nacht)."), now)
        recording.noted_limit = evaluation.self_limited

    def _journal(self, device: DeviceConfig, message: str, now: datetime, warn: bool = False) -> None:
        (_LOGGER.warning if warn else _LOGGER.info)("%s: %s", device.name, message)
        if self.journal is not None:
            self.journal.note(device.id, device.name, JOURNAL_ACTION, message, now)

    # Status

    def pending_events(self, device_id: str) -> list[dict[str, Any]]:
        """Events of the intervals not stored yet (shown with the stored ones)."""
        recording = self._recordings.get(device_id)
        return [e for events in (recording.events.values() if recording else []) for e in events]

    def infos(self, device_id: str) -> dict[str, EntityInfo | None]:
        """What the role entities offered at the last sample (options, range, step); empty before."""
        recording = self._recordings.get(device_id)
        return recording.infos if recording is not None else {}

    def status(self) -> dict[str, dict[str, Any]]:
        """Per heat pump: the latest states and whether it heats validly."""
        result = {}
        for device_id, recording in self._recordings.items():
            if (last := recording.last) is None:
                continue
            reading, evaluation = last.reading, last.evaluation
            result[device_id] = {
                "at": last.at.isoformat(),
                # None: this heat pump has no program (bypass valve) Sunflow can read
                "program": None if PROGRAM in reading.absent else reading.program,
                "program_key": reading.program_key,
                "activity": reading.activity,
                "strategy": reading.strategy,
                "blocked": reading.blocked,
                "error": reading.error,
                "fault": reading.fault,
                "compressor": reading.compressor,
                "bypass_pct": reading.values.get(BYPASS),
                "bypass_absent": BYPASS in reading.absent,
                "valid": evaluation.valid,
                "frozen": list(evaluation.frozen),
                "after_run": list(evaluation.after_run),
                "self_limited": evaluation.self_limited,
                "heat_source": last.heat_source,
                "outside_entity": recording.outside_entity,
                "unknown": reading.unknown,
                "values": {
                    role: reading.values.get(role)
                    for role in ("flow_temperature", "flow_temperature_max", "return_temperature", "flow_setpoint", "max_flow_setpoint")
                },
                # Hold curve, correction and flow target (8, 9)
                "flow": self.flow.flow_status(device_id) if self.flow is not None else None,
            }
        return result
