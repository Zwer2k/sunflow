"""Consumers that follow the sun: what each of them may take, minute by minute.

The plan gives a consumer its share of the sun; the sun, the house and the other consumers then differ from the plan.
What counts is what the meter shows now: the sun the house leaves over. That does not depend on what the consumers
take themselves, so nothing swings: one that takes less leaves just as much more over.

The consumers take their shares in the order of the priorities. What was decided for one of them is not in the
measurement yet and is taken into account for the next.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

# Grid import tolerated while following the sun (the control runs once a minute)
GRID_MARGIN_W = 300.0
# Running as planned, a consumer keeps its smallest power while the sun covers this share of it
KEEP_SHARE = 0.5
# Sun the plan did not foresee is used once it lasts this long, planned sun after a stop for lack of it as well
SURPLUS_START = timedelta(minutes=2)
# Too little sun: the smallest power is kept this long, so a cloud does not switch
SURPLUS_STOP = timedelta(minutes=3)
# Planned from the grid or the battery to at least this share, the power is held whatever the sun does
STEADY_SHARE = 0.9
# The plan limits this much PV away: there is more sun than the consumers can take, though the meter shows none
CURTAILED_W = 100.0
# A meter reading shows what a consumer was set to only this long afterwards
SETTLING = timedelta(seconds=45)


@dataclass(frozen=True, kw_only=True)
class Consumer:
    """A consumer in the plan or under Sunflow's control."""

    device_id: str
    # What the running slot gives it, and the most it takes
    planned_w: float
    max_w: float
    # Sunflow sets its power, in between as well
    adjustable: bool
    # Ranked above the battery: with too little sun the battery gives way
    before_battery: bool


@dataclass(frozen=True, kw_only=True)
class Setting:
    """What a consumer was set to, since when, and what it had until then."""

    power: float
    since: datetime
    before: float


@dataclass(kw_only=True)
class Gate:
    """When a consumer starts and stops with the sun."""

    enough_since: datetime | None = None
    short_since: datetime | None = None
    # Stopped for lack of sun: it has to last again before the next start
    waits: bool = False


class SunShares:
    """Shares out the sun among the consumers in every step of the control."""

    def __init__(self) -> None:
        """Nothing runs yet."""
        self._live: Any = None
        self._now = self._read_at = datetime.min.replace(tzinfo=UTC)
        self._consumers: dict[str, Consumer] = {}
        self._targets: dict[str, float] = {}
        self._steady: dict[str, float] = {}
        # Change of the consumption this step has decided so far
        self._moved = 0.0
        # What every consumer was last set to, and those that follow the sun
        self._set: dict[str, Setting] = {}
        self._following: set[str] = set()
        self._gates: dict[str, Gate] = {}

    def begin(self, live: Any, slot: Any, consumers: list[Consumer], now: datetime) -> None:
        """A new step; consumers in the order of the priorities, slot: of the current plan."""
        self._live, self._moved, self._now = live, 0.0, now
        self._read_at = getattr(live, "at", None) or now
        self._consumers = {c.device_id: c for c in consumers}
        self._steady = steady_powers(slot, consumers)
        self._targets = {
            c.device_id: c.planned_w
            for c in consumers
            if c.adjustable and c.planned_w > 0 and self._steady[c.device_id] < STEADY_SHARE * c.planned_w
        }
        if slot is None or (pv := getattr(live, "pv_w", None)) is None:
            return
        following = [c for c in consumers if c.device_id in self._targets]
        more = pv - sun_of(slot)
        less = -more - (getattr(slot, "export_w", 0.0) or 0.0)
        # More sun than planned goes to the first consumers
        for consumer in following if more > 0 else []:
            extra = min(more, max(consumer.max_w - consumer.planned_w, 0.0))
            self._targets[consumer.device_id] += extra
            more -= extra
        # Less is missing in the export first, then for those after the battery, the last one first. The ones before the
        # battery keep their power as long as the meter shows that much sun; without a meter value they do not.
        for consumer in reversed(following) if less > 0 else []:
            if not consumer.before_battery or live.grid_w is None:
                missing = min(less, consumer.planned_w - self._steady[consumer.device_id])
                self._targets[consumer.device_id] -= missing
                less -= missing

    def follows(self, device_id: str) -> bool:
        """The consumer is planned with sun and follows it."""
        return device_id in self._targets

    def bought(self, device_id: str) -> float:
        """Part of a consumer's planned power from the grid or the battery (all of it where the plan limits the PV)."""
        return self._steady.get(device_id, 0.0)

    def own(self, device_id: str) -> float:
        """Power a consumer takes now; what it was set to where that is not measured."""
        measured = (getattr(self._live, "consumers", None) or {}).get(device_id)
        if measured is not None and device_id not in (getattr(self._live, "missing", None) or ()):
            return measured
        if (last := self._set.get(device_id)) is None:
            return 0.0
        return last.before if self._settling(last) else last.power

    def _settling(self, last: Setting) -> bool:
        """The meter does not show it yet (a step soon after the last one, e.g. because the user changed something)."""
        return self._read_at - last.since < SETTLING

    def _sun(self, device_id: str) -> float | None:
        """Sun there is for a consumer: what it takes, what is exported, what the battery takes and what others give up for it.

        The ones behind it give way: to a planned consumer altogether, to one that is not planned with what they take
        beyond their plan.
        """
        if self._live is None or self._live.grid_w is None:
            return None
        order = list(self._consumers)
        behind = [d for d in order[order.index(device_id) + 1 :] if d in self._following]
        planned = device_id in self._targets
        given_up = sum(max(self.own(d) - (0.0 if planned else self._consumers[d].planned_w), 0.0) for d in behind)
        return self.own(device_id) + given_up - self._live.grid_w + (self._live.battery_w or 0.0) - self._moved

    def planned(self, device_id: str) -> tuple[float, float | None]:
        """Power a planned consumer aims at and the most there is for it (None: not measured).

        What the battery is charging with counts, as the plan gave the consumer its share before; what the plan buys for
        it or takes from the battery comes on top.
        """
        sun = self._sun(device_id)
        room = max(sun, 0.0) + self._steady[device_id] + GRID_MARGIN_W if sun is not None else None
        return self._targets[device_id], room

    def spare(self, device_id: str) -> float:
        """Sun a consumer can have that is not planned for it; what charges the battery only if it comes before it."""
        if (sun := self._sun(device_id)) is None:
            return 0.0
        return sun if self._consumers[device_id].before_battery else sun - max(self._live.battery_w or 0.0, 0.0)

    def gate(
        self, device_id: str, power: float, room: float | None, minimum: float, now: datetime,
        running: bool, planned: bool, on_spare: bool = False,
    ) -> float | None:
        """The power to run with, at least the smallest one, or None: off.

        power: aimed at, room: the most there is, running: it runs now, on_spare: with sun that was not planned for it.
        """
        gate = self._gates.setdefault(device_id, Gate())
        # Planned a little below the smallest power it runs with that, if there is enough for it
        if power >= KEEP_SHARE * minimum and (room is None or room >= minimum):
            gate.short_since = None
            gate.enough_since = gate.enough_since or now
            if running or (planned and not gate.waits) or now - gate.enough_since >= SURPLUS_START:
                gate.waits = False
                return max(power, minimum)
            return None
        gate.enough_since = None
        if planned and running and power >= KEEP_SHARE * minimum:
            gate.short_since = None
            return minimum
        if on_spare or (planned and running):
            gate.short_since = gate.short_since or now
            if now - gate.short_since < SURPLUS_STOP:
                return minimum
            gate.waits = True
        gate.short_since = None
        return None

    def closed(self, device_id: str) -> None:
        """Neither planned nor any spare sun: what lasted so far no longer counts."""
        self._gates.pop(device_id, None)

    def decided(self, device_id: str, power: float | None, follows: bool = False) -> None:
        """What a consumer was set to in this step; None: it regulates itself."""
        (self._following.add if follows else self._following.discard)(device_id)
        if power is None:
            self._set.pop(device_id, None)
            return
        last, own = self._set.get(device_id), self.own(device_id)
        shown = own if last is None or self._settling(last) else last.power
        if power > shown:
            self._moved += max(power - max(shown, own), 0.0)
        elif power < shown:
            self._moved += min(power - own, 0.0)
        if last is None or power != last.power:
            self._set[device_id] = Setting(power=power, since=self._now, before=own if last is None else last.power)


def sun_of(slot: Any) -> float:
    """PV of a plan slot that is used or exported."""
    return (getattr(slot, "pv_w", 0.0) or 0.0) - _cut(slot)


def _cut(slot: Any) -> float:
    return (getattr(slot, "curtail_w", 0.0) or 0.0) + (getattr(slot, "capped_w", 0.0) or 0.0)


def curtailed(slot: Any) -> bool:
    """The plan limits the PV: there is more sun than the meter shows."""
    return slot is not None and _cut(slot) >= CURTAILED_W


def steady_powers(slot: Any, consumers: list[Consumer]) -> dict[str, float]:
    """Part of every consumer's planned power that is not sun but bought or from the battery: held, whatever the sun does.

    The house comes first, then the consumers in their order.
    """
    if slot is None or curtailed(slot):
        return {c.device_id: c.planned_w for c in consumers}
    heat = sum((getattr(slot, "heat_w", None) or {}).values())
    sun = max(sun_of(slot) - (getattr(slot, "load_w", 0.0) or 0.0) - heat, 0.0)
    steady = {}
    for consumer in consumers:
        covered = min(consumer.planned_w, sun)
        steady[consumer.device_id] = consumer.planned_w - covered
        sun -= covered
    return steady
