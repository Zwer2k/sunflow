"""What is known about the days besides the date: holidays, home office, nobody at home.

From calendars of Home Assistant the user chose and, where switched on, from whether its
persons are at home. Calendars answer for the past too, so the learned consumption knows
such days from the start: a day off counts like a weekend, a home office day may learn a
consumption of its own, and with nobody at home the house needs what it needs at night.
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from statistics import fmean, median
from typing import Any

from sunflow.config.models import CalendarRule
from sunflow.ha import HAClient, HAError

# An event with a time counts for a day it covers this much of
MIN_EVENT = timedelta(hours=4)
# With every person away for this long nobody is expected back at once
AWAY_AFTER = timedelta(hours=24)
AWAY_AHEAD = timedelta(hours=24)
# A holiday in the calendar while someone is still at home: they leave later
LEAVING = timedelta(hours=6)
# Hours with nobody at home from which their own mean is used instead of the nights'
MIN_AWAY_HOURS = 72
NIGHT_HOURS = range(1, 5)
MIN_NIGHTS = 3

type Interval = tuple[datetime, datetime]


@dataclass(frozen=True, kw_only=True)
class DayContext:
    """Days that are not what their weekday says, and times nobody is at home."""

    days_off: frozenset[date] = frozenset()
    home_office: frozenset[date] = frozenset()
    away: tuple[Interval, ...] = ()
    # Every person is away for long and still is; expected to last some time more
    absence: Interval | None = None
    # The rules it was made from, and the days found for each, to show that a rule works
    rules: tuple[CalendarRule, ...] = ()
    found: tuple[int, ...] = ()
    # Calendars that did not answer
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def absences(self) -> tuple[Interval, ...]:
        """All times nobody is at home."""
        return (*self.away, self.absence) if self.absence is not None else self.away

    def free(self, local: datetime) -> bool:
        """Weekend or a day off."""
        return local.weekday() >= 5 or local.date() in self.days_off

    def at_home_office(self, local: datetime) -> bool:
        """A home office day that is no day off."""
        return local.date() in self.home_office and not self.free(local)

    def is_away(self, moment: datetime) -> bool:
        """Nobody at home."""
        return any(start <= moment < end for start, end in self.absences)

    def seen_from(self, now: datetime, persons_home: float | None) -> "DayContext":
        """Who is at home now decides over what a calendar or the last hours said."""
        if not persons_home:
            return self
        away = []
        for start, end in self.away:
            if start <= now < end:
                # They have not left yet
                away += [(start, now), *([(now + LEAVING, end)] if now + LEAVING < end else [])]
            else:
                away.append((start, end))
        # Back again: the absence is over
        ended = self.absence is not None and self.absence[0] < now
        return replace(self, away=tuple(away + ([(self.absence[0], now)] if ended else [])), absence=None)


NOTHING = DayContext()


def _moment(value: str, tz: tzinfo) -> tuple[datetime, bool]:
    """The start or end of an event and whether it is a whole-day one."""
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time(), tz), True
    moment = datetime.fromisoformat(value)
    return (moment if moment.tzinfo else moment.replace(tzinfo=tz)).astimezone(tz), False


def _days(start: datetime, end: datetime, tz: tzinfo) -> list[date]:
    """The local days an event covers enough of."""
    result = []
    day = start.date()
    while (begin := datetime.combine(day, time(), tz)) < end:
        until = datetime.combine(day + timedelta(days=1), time(), tz)
        if min(end, until).astimezone(UTC) - max(start, begin).astimezone(UTC) >= MIN_EVENT:
            result.append(day)
        day += timedelta(days=1)
    return result


def from_events(rules: list[CalendarRule], events: dict[str, list[dict[str, Any]]], tz: tzinfo) -> DayContext:
    """What the events of the calendars mean by the user's rules."""
    days: dict[str, set[date]] = {"day_off": set(), "workday": set(), "home_office": set(), "away": set()}
    away, found = [], []
    for rule in rules:
        text = (rule.text or "").strip().lower()
        covered: set[date] = set()
        for event in events.get(rule.entity_id, []):
            if text and text not in str(event.get("summary") or "").lower():
                continue
            (start, whole_day), (end, _) = _moment(event["start"], tz), _moment(event["end"], tz)
            if whole_day and end <= start:
                # The integration Workday ends its days on the day they start
                end = datetime.combine(start.date() + timedelta(days=1), time(), tz)
            hit = _days(start, end, tz)
            covered.update(hit)
            if rule.meaning == "away" and hit:
                away.append((start, end))
        if rule.meaning == "workday" and covered:
            # Only between its first and last day: Workday knows nothing before this year
            span = (min(covered) + timedelta(days=i) for i in range((max(covered) - min(covered)).days))
            days["day_off"].update(day for day in span if day not in covered)
        days[rule.meaning] |= covered
        found.append(len(covered))
    return DayContext(
        days_off=frozenset(days["day_off"]), home_office=frozenset(days["home_office"]),
        away=tuple(sorted(away)), rules=tuple(rules), found=tuple(found),
    )  # fmt: skip


async def fetch_context(client: HAClient, rules: list[CalendarRule], start: datetime, end: datetime, tz: tzinfo) -> DayContext:
    """The context from the calendars of Home Assistant; one that fails is left out and named."""
    events, failed = {}, {}
    for entity_id in dict.fromkeys(rule.entity_id for rule in rules):
        try:
            response = await client.call_service(
                "calendar", "get_events",
                {"start_date_time": start.isoformat(), "end_date_time": end.isoformat()},
                target={"entity_id": entity_id}, return_response=True,
            )  # fmt: skip
            events[entity_id] = response["response"][entity_id]["events"]
        except (HAError, KeyError, TypeError) as err:
            failed[entity_id] = str(err)
    return replace(from_events(rules, events, tz), failed=failed)


def nobody_home(rows: list[dict[str, Any]], now: datetime) -> tuple[list[Interval], Interval | None]:
    """Times all persons were away for long, from Sunflow's own recording: those over, and one still going on."""
    result = []
    begin: datetime | None = None
    last: datetime | None = None
    for row in rows:
        start = datetime.fromisoformat(row["start"])
        persons = row.get("actual_persons")
        gap = last is not None and start - last > timedelta(hours=1)
        if begin is not None and (persons != 0 or gap):
            result.append((begin, last + timedelta(minutes=15)))
            begin = None
        if persons == 0:
            begin = begin or start
            last = start
    if begin is not None and last is not None:
        result.append((begin, last + timedelta(minutes=15)))
    long = [(start, end) for start, end in result if end - start >= AWAY_AFTER]
    if long and now - long[-1][1] < timedelta(hours=1):
        return long[:-1], (long[-1][0], now + AWAY_AHEAD)
    return long, None


def away_power(history: list[tuple[datetime, float]], context: DayContext, tz: tzinfo) -> float | None:
    """What the house draws with nobody at home (W): measured then, else as in the nights; None without either."""
    away = [power for moment, power in history if context.is_away(moment)]
    if len(away) >= MIN_AWAY_HOURS:
        return fmean(away)
    nights: dict[date, list[float]] = {}
    for moment, power in history:
        local = moment.astimezone(tz)
        if local.hour in NIGHT_HOURS:
            nights.setdefault(local.date(), []).append(power)
    if len(nights) < MIN_NIGHTS:
        return None
    return median(fmean(powers) for powers in nights.values())
