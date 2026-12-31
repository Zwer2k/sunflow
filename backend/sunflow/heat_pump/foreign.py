"""Foreign writers of the set value (design/heat_pump.md, 5.1, 12).

Sunflow follows the real Max T-Vorlauf of the heat pump every minute, with its own curve also slope and room
setpoint of that curve, one watch each. A change it did not write itself
(an automation, a script, the integration's own dashboard, by hand) is a foreign write:
- the value Sunflow takes as written (in the shadow the virtual one) follows the real value, and the
  minimum spacing runs from the change, so Sunflow does not answer it at once;
- the first foreign change of an episode goes into the journal (warning); further ones are counted in
  the status, not noted one by one; the episode ends FOREIGN_EPISODE_S after the last change (journal);
- while an episode runs, the setup summary names it.
Its own writes Sunflow recognizes only once it writes for real: a change to the value
it wrote within OWN_WRITE_CONFIRM_S of that write; without such a change by then the write did not arrive (lost).
In the shadow every real change is foreign.
A change smaller than half a step of the entity is no change; an unknown value is skipped (the last
known one stays). The last value seen is kept in heat_pump_state.json, so a change while Sunflow was not
running counts as well.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sunflow.i18n import N_, number, t

from .defaults import FOREIGN_EPISODE_S, GUARD_RECENT_MAX, OWN_WRITE_CONFIRM_S, WRITE_TRIES

FOREIGN_EVENT = "foreign_write"
EPISODE = timedelta(seconds=FOREIGN_EPISODE_S)
CONFIRM = timedelta(seconds=OWN_WRITE_CONFIRM_S)
_EPS = 1e-6


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def _time(text: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None
    return moment if moment is not None and moment.tzinfo is not None else None


def _float(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


@dataclass(kw_only=True)
class Episode:
    """Foreign changes following each other (at most FOREIGN_EPISODE_S apart)."""

    since: datetime
    last_at: datetime
    count: int
    from_c: float | None
    value_c: float

    def as_dict(self) -> dict[str, Any]:
        """For the state file and the status."""
        return {"since": _iso(self.since), "last_at": _iso(self.last_at), "count": self.count, "from_c": self.from_c, "value_c": self.value_c}

    @classmethod
    def from_dict(cls, data: Any) -> "Episode | None":
        """From the state file; None if unreadable."""
        if not isinstance(data, dict):
            return None
        since, last_at, value = _time(data.get("since")), _time(data.get("last_at")), _float(data.get("value_c"))
        count = data.get("count")
        if since is None or last_at is None or value is None or not isinstance(count, int) or isinstance(count, bool):
            return None
        return cls(since=since, last_at=last_at, count=max(count, 1), from_c=_float(data.get("from_c")), value_c=value)


@dataclass(kw_only=True)
class ForeignStep:
    """What the watch saw this minute."""

    # The foreign change (event for heat_pump_samples); None when there was none
    change: dict[str, Any] | None = None
    # A change to the value Sunflow wrote (confirmed, from part 4.7)
    own: bool = False
    # What Sunflow wrote never showed
    lost: bool = False
    notes: list[tuple[str, bool]] = field(default_factory=list)


# What a watch follows: Max T-Vorlauf, or slope and room setpoint of the heat pump's own curve (5.1)
MAX_FLOW = "max_flow"
SLOPE = "slope"
ROOM = "room"
_WHAT = {MAX_FLOW: (N_("Max T-Vorlauf"), 1, " °C"), SLOPE: (N_("Heizkurve"), 2, ""), ROOM: (N_("Raumsoll der Heizkurve"), 1, " °C")}


class ForeignWatch:
    """Foreign changes of one value Sunflow writes to a heat pump; kept in the guard's state."""

    def __init__(self, state: Any = None, what: str = MAX_FLOW) -> None:
        """From the stored state (unreadable parts are dropped)."""
        self.what = what
        state = state if isinstance(state, dict) else {}
        self.seen_c = _float(state.get("seen_c"))
        self.expect_c = _float(state.get("expect_c"))
        self.expect_at = _time(state.get("expect_at"))
        # From an earlier run: the time the App was away does not count
        self._restored = self.expect_at is not None
        self.episode = Episode.from_dict(state.get("episode"))
        self.recent: list[dict[str, Any]] = [c for c in state.get("recent") or [] if isinstance(c, dict)][-GUARD_RECENT_MAX:]
        # In memory only: the value written last and how often in a row it has not shown
        self.tried_c: float | None = None
        self.tries = 0

    def as_dict(self) -> dict[str, Any]:
        """For heat_pump_state.json."""
        return {
            "seen_c": self.seen_c,
            "expect_c": self.expect_c,
            "expect_at": _iso(self.expect_at) if self.expect_at else None,
            "episode": self.episode.as_dict() if self.episode else None,
            "recent": self.recent[-GUARD_RECENT_MAX:],
        }

    def expect(self, value: float, now: datetime, accepted: bool = True) -> None:
        """Sunflow wrote value to the heat pump for real: the change to it is its own. Not accepted (no answer, an
        error), it may have arrived all the same, but says nothing about the heat pump refusing it."""
        self.expect_c, self.expect_at = value, now
        if accepted:
            self.tries = self.tries + 1 if value == self.tried_c else 1
            self.tried_c = value

    def refused(self, value: float) -> bool:
        """The heat pump never took this value over although Sunflow wrote it WRITE_TRIES times."""
        return value == self.tried_c and self.tries >= WRITE_TRIES and self.expect_at is None

    def step(self, now: datetime, actual: float | None, step: float, written_c: float | None) -> ForeignStep:
        """Follow the real set value for one minute."""
        result = ForeignStep()
        if self.episode is not None and now - self.episode.last_at > EPISODE:
            hours = round(EPISODE.total_seconds() / 3600)
            result.notes.append((t(
                "Seit {hours} h keine Änderung von {what} von außen mehr (zuvor {n}× geändert).", what=self.label(), hours=hours, n=self.episode.count,
            ), False))
            self.episode = None
        if actual is None:
            return result
        if self._restored and self.expect_at is not None:
            self.expect_at = now
        self._restored = False
        if self.seen_c is None:
            # First value: what the heat pump has, without a message
            self.seen_c = actual
            return result
        tolerance = max(step, 0.0) / 2
        expected = self.expect_c is not None and abs(actual - self.expect_c) <= tolerance + _EPS
        over = self.expect_at is not None and now - self.expect_at > CONFIRM
        if abs(actual - self.seen_c) <= tolerance + _EPS:
            if over:
                result.lost = not expected
                self.settled(expected)
            return result
        before, self.seen_c = self.seen_c, actual
        self.settled()
        if expected and not over:
            result.own = True
            return result
        change = {"at": _iso(now), "kind": FOREIGN_EVENT, "from_c": before, "value_c": actual, "written_c": written_c}
        if self.what != MAX_FLOW:
            change["what"] = self.what
        result.change = change
        self.recent.append(change)
        del self.recent[:-GUARD_RECENT_MAX]
        if self.episode is None:
            self.episode = Episode(since=now, last_at=now, count=1, from_c=before, value_c=actual)
            message = t(
                "{what} von außen geändert: {before} → {value}, nicht von Sunflow (Automation, Skript, Dashboard der Integration oder von Hand). Sunflow geht ab jetzt von diesem Wert aus; weitere Änderungen zählt es, meldet sie aber nicht einzeln.",
                what=self.label(), before=self._value(before), value=self._value(actual),
            )
            result.notes.append((message, True))
        else:
            self.episode.last_at, self.episode.count, self.episode.value_c = now, self.episode.count + 1, actual
        return result

    def settled(self, arrived: bool = True) -> None:
        """Nothing more to wait for: the write shows (or someone else changed the value), or it was lost."""
        self.expect_c = self.expect_at = None
        if arrived:
            self.tried_c, self.tries = None, 0

    def lost_text(self, actual: float) -> str:
        """The journal entry for a write that never showed."""
        return t(
            "{what} geschrieben ({value}), die Wärmepumpe zeigt aber {actual}: nicht übernommen. Sunflow geht vom angezeigten Wert aus und versucht es noch höchstens {n}-mal.",
            what=self.label(), value=self._value(self.tried_c) if self.tried_c is not None else "–", actual=self._value(actual), n=WRITE_TRIES - 1,
        )

    def label(self) -> str:
        """What the watch follows, translated."""
        return t(_WHAT[self.what][0])

    def _value(self, value: float) -> str:
        _, digits, unit = _WHAT[self.what]
        return f"{number(value, digits)}{unit}"

    def status(self, now: datetime) -> dict[str, Any]:
        """For the status: the running episode and the latest foreign changes."""
        return {
            "seen_c": self.seen_c,
            "episode": self.episode.as_dict() if self.episode and now - self.episode.last_at <= EPISODE else None,
            "recent": list(reversed(self.recent)),
            "own_pending": {"value_c": self.expect_c, "at": _iso(self.expect_at)} if self.expect_at else None,
        }
