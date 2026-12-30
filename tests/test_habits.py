"""Tests for learning the typical departure of the car."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sunflow.planning.habits import Departure, departures_from

BERLIN = ZoneInfo("Europe/Berlin")


def _session(plug: datetime, unplug: datetime) -> list[dict[str, object]]:
    return [{"s": "on", "lu": plug.timestamp()}, {"s": "off", "lu": unplug.timestamp()}]


def test_typical_departure_per_day_type() -> None:
    """Overnight stays on workdays end from 07:20 on: ready for the early one; short re-plugging does not count."""
    states = []
    monday = datetime(2026, 10, 12, 18, 0, tzinfo=BERLIN)
    for day, minute in zip(range(4), (20, 30, 35, 40), strict=True):  # Mon-Thu evening to next morning
        evening = monday + timedelta(days=day)
        states += _session(evening, evening.replace(hour=7, minute=minute) + timedelta(days=1))
    # A short top-up in the afternoon
    states += _session(monday.replace(hour=14), monday.replace(hour=14, minute=30))

    departure = departures_from(states, BERLIN)

    assert departure.workday == time(7, 20)
    assert departure.weekend is None  # no weekend sessions
    assert departure.sessions == 4
    # Friday evening: next workday departure is Monday morning, the weekend has none learned
    friday = datetime(2026, 10, 23, 20, 0, tzinfo=BERLIN)
    assert departure.next_after(friday, BERLIN) == datetime(2026, 10, 26, 7, 20, tzinfo=BERLIN)


def test_ready_for_all_but_the_earliest_departures() -> None:
    """Ten workdays, one of them very early: that one day does not decide, the median would be too late."""
    states = []
    minutes = [5 * 60, *(7 * 60 + m for m in (0, 10, 20, 30, 40, 45, 50, 55, 58))]
    workdays = [day for day in range(14) if day % 7 < 5]
    for day, minute in zip(workdays, minutes, strict=True):
        morning = datetime(2026, 10, 12, tzinfo=BERLIN) + timedelta(days=day)
        states += _session(morning - timedelta(hours=6), morning + timedelta(minutes=minute))

    departure = departures_from(states, BERLIN)

    assert departure.workday == time(7, 10)


def test_a_day_off_has_the_departure_of_a_weekend() -> None:
    """A holiday on a Monday."""
    departure = Departure(workday=time(7), weekend=time(10), sessions=20)
    sunday = datetime(2026, 10, 25, 20, 0, tzinfo=BERLIN)

    assert departure.next_after(sunday, BERLIN, frozenset({date(2026, 10, 26)})) == datetime(2026, 10, 26, 10, 0, tzinfo=BERLIN)


def test_too_few_sessions_learn_nothing() -> None:
    """Two sessions are no habit."""
    monday = datetime(2026, 10, 12, 18, 0, tzinfo=BERLIN)
    states = _session(monday, monday + timedelta(hours=13)) + _session(monday + timedelta(days=1), monday + timedelta(days=1, hours=13))

    departure = departures_from(states, BERLIN)

    assert departure.workday is None
    assert departure.next_after(monday, BERLIN) is None


def test_consumer_usage_from_power_means() -> None:
    """An e-bike charger: 2 h at 250 W each day, 1 W standby otherwise."""
    from sunflow.planning.habits import usage_from

    start = datetime(2026, 10, 1, tzinfo=BERLIN)
    means = [
        (start + timedelta(minutes=5 * i), 250.0 if (i % 288) < 24 else 1.0)
        for i in range(288 * 5)
    ]

    usage = usage_from(means)

    assert usage.days == 5
    assert usage.running_w == 250
    # 2 h x 250 W plus 22 h x 1 W standby
    assert round(usage.daily_wh) == 500 + 22
    assert usage_from(means[:288 * 2]) is None  # two days are too few


def test_usage_from_energy_counter() -> None:
    """A consumer with only an energy counter still gets its daily energy."""
    from datetime import UTC, datetime, timedelta

    from sunflow.planning.habits import usage_from_energy

    start = datetime(2026, 10, 20, tzinfo=UTC)
    changes = [(start + timedelta(hours=h), 50.0) for h in range(24 * 4)]

    usage = usage_from_energy(changes)

    assert usage.daily_wh == 1200
    assert usage.running_w is None
    assert usage_from_energy(changes[:24]) is None
