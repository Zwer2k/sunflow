"""Holidays, home office and nobody at home in the consumption forecast."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app, sources
from sunflow.config.models import CalendarRule
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot
from sunflow.ha import HACommandError
from sunflow.planning.day_context import DayContext, away_power, fetch_context, from_events, nobody_home
from sunflow.planning.load_forecast import build_load_forecast
from sunflow.planning.load_model import fit
from sunflow.shadow.store import Sample, SlotRecorder

BERLIN = ZoneInfo("Europe/Berlin")
HOUR = timedelta(hours=1)
# A Monday
MONDAY = datetime(2026, 11, 2, tzinfo=BERLIN)


def _event(start: str, end: str, summary: str = "x") -> dict[str, str]:
    return {"start": start, "end": end, "summary": summary}


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        pytest.param(_event("2026-11-03", "2026-11-05"), {date(2026, 11, 3), date(2026, 11, 4)}, id="whole days, end excluded"),
        pytest.param(_event("2026-11-03T08:00:00+01:00", "2026-11-03T17:00:00+01:00"), {date(2026, 11, 3)}, id="working hours"),
        pytest.param(_event("2026-11-03T08:00:00+01:00", "2026-11-03T09:00:00+01:00"), set(), id="an appointment"),
        pytest.param(_event("2026-11-03T22:00:00+01:00", "2026-11-04T12:00:00+01:00"), {date(2026, 11, 4)}, id="over midnight"),
        pytest.param(_event("2026-11-03T23:30:00+00:00", "2026-11-04T08:00:00+00:00"), {date(2026, 11, 4)}, id="other time zone"),
    ],
)
def test_days_of_an_event(event: dict[str, str], expected: set[date]) -> None:
    """An event tells about the days it covers for long enough."""
    context = from_events([CalendarRule(entity_id="calendar.a")], {"calendar.a": [event]}, BERLIN)

    assert context.days_off == expected


def test_rules_pick_events_by_their_title() -> None:
    """One calendar can tell several things; a rule without a title takes every event."""
    rules = [
        CalendarRule(entity_id="calendar.family", meaning="home_office", text="Homeoffice"),
        CalendarRule(entity_id="calendar.family", meaning="away", text="urlaub"),
        CalendarRule(entity_id="calendar.holidays"),
    ]
    events = {
        "calendar.family": [
            _event("2026-11-03", "2026-11-04", "homeoffice Anna"),
            _event("2026-11-05", "2026-11-08", "Urlaub Ostsee"),
            _event("2026-11-09", "2026-11-10", "Geburtstag"),
        ],
        "calendar.holidays": [_event("2026-11-18", "2026-11-19")],
    }

    context = from_events(rules, events, BERLIN)

    assert context.home_office == {date(2026, 11, 3)}
    assert context.days_off == {date(2026, 11, 18)}
    assert context.found == (1, 3, 1)
    assert context.is_away(datetime(2026, 11, 6, 12, tzinfo=BERLIN))
    assert not context.is_away(datetime(2026, 11, 8, 0, tzinfo=BERLIN))


def test_workday_calendar_lists_the_working_days() -> None:
    """The integration Workday: its days start and end on the same day, and nothing is known outside them."""
    days = ("2026-11-02", "2026-11-03", "2026-11-05", "2026-11-06", "2026-11-09")
    events = {"calendar.workday": [_event(day, day) for day in days]}

    context = from_events([CalendarRule(entity_id="calendar.workday", meaning="workday")], events, BERLIN)

    assert context.days_off == {date(2026, 11, 4), date(2026, 11, 7), date(2026, 11, 8)}
    assert context.found == (5,)


class _Calendars:
    """Home Assistant with one calendar that answers and one that does not."""

    async def call_service(self, domain: str, service: str, data: dict[str, Any], target: dict[str, Any], return_response: bool) -> Any:
        """The events of the calendar."""
        return {"response": {"calendar.good": {"events": [_event("2026-11-03", "2026-11-04")]}}} if self._good(target) else _fail()

    @staticmethod
    def _good(target: dict[str, Any]) -> bool:
        return target["entity_id"] == "calendar.good"


def _fail() -> None:
    raise HACommandError("not_found", "gone")


async def test_a_calendar_that_fails_is_named() -> None:
    """The others still count."""
    rules = [CalendarRule(entity_id="calendar.gone"), CalendarRule(entity_id="calendar.good")]

    context = await fetch_context(_Calendars(), rules, MONDAY, MONDAY + timedelta(days=5), BERLIN)

    assert context.days_off == {date(2026, 11, 3)}
    assert list(context.failed) == ["calendar.gone"]


def _rows(persons: list[int | None]) -> list[dict[str, Any]]:
    """One row per hour."""
    start = MONDAY.astimezone(UTC)
    return [{"start": (start + i * HOUR).isoformat(), "actual_persons": n} for i, n in enumerate(persons)]


@pytest.mark.parametrize(
    ("persons", "over", "going_on"),
    [
        pytest.param([1] * 10 + [0] * 30 + [2] * 10, [(10, 39.25)], False, id="a trip that is over"),
        pytest.param([1] * 10 + [0] * 30, [], True, id="still away"),
        pytest.param([1] * 10 + [0] * 10 + [1] * 10, [], False, id="a day at work"),
        pytest.param([0] * 15 + [None] * 3 + [0] * 15, [], False, id="unknown in between"),
        pytest.param([None] * 40, [], False, id="no persons chosen"),
    ],
)
def test_absences_from_the_recording(persons: list[int | None], over: list[tuple[float, float]], going_on: bool) -> None:
    """Only a whole day without anybody counts."""
    start = MONDAY.astimezone(UTC)
    now = start + len(persons) * HOUR

    past, absence = nobody_home(_rows(persons), now)

    assert past == [(start + a * HOUR, start + b * HOUR) for a, b in over]
    assert (absence is not None) == going_on


def test_somebody_at_home_ends_an_absence() -> None:
    """Back earlier than expected, or not left yet for the holiday in the calendar."""
    now = MONDAY + 12 * HOUR
    holiday = (MONDAY, MONDAY + timedelta(days=4))
    away = DayContext(absence=(now - timedelta(days=3), now + timedelta(days=1)))

    assert away.seen_from(now, 0).is_away(now + HOUR)
    assert not away.seen_from(now, 1).is_away(now + HOUR)
    assert away.seen_from(now, 1).is_away(now - HOUR)
    leaving = DayContext(away=(holiday,)).seen_from(now, 2)
    assert [leaving.is_away(now + h * HOUR) for h in (0, 5, 6, 48)] == [False, False, True, True]
    assert DayContext(away=(holiday,)).seen_from(now, None).is_away(now)


def _history(days: int, power: Any) -> list[tuple[datetime, float]]:
    return [(moment, power(moment)) for moment in (MONDAY.astimezone(UTC) + h * HOUR for h in range(days * 24))]


def _usual(moment: datetime) -> float:
    local = moment.astimezone(BERLIN)
    return 200.0 if local.hour < 6 else 800.0 if local.weekday() >= 5 else 400.0


def test_a_holiday_is_planned_like_a_weekend() -> None:
    """In the statistics forecast, for the past and for the days ahead."""
    context = DayContext(days_off=frozenset({date(2026, 12, 1)}))

    forecast = build_load_forecast(_history(28, _usual), datetime(2026, 11, 30, tzinfo=BERLIN), 48, BERLIN, context=context)

    noon = {p.start.astimezone(BERLIN).date(): p.power for p in forecast.points if p.start.astimezone(BERLIN).hour == 12}
    assert noon == {date(2026, 11, 30): pytest.approx(400), date(2026, 12, 1): pytest.approx(800)}


def test_away_power_from_nights_then_from_absences() -> None:
    """The nights stand in until there are enough hours without anybody."""
    history = _history(14, _usual)
    away = DayContext(away=((MONDAY + timedelta(days=5), MONDAY + timedelta(days=9)),))

    assert away_power(history, DayContext(), BERLIN) == pytest.approx(200)
    measured = [(m, 150.0 if away.is_away(m) else p) for m, p in history]
    assert away_power(measured, away, BERLIN) == pytest.approx(150)
    assert away_power(history[:24], DayContext(), BERLIN) is None


def _model_rows(context: DayContext, days: int = 42) -> list[dict[str, Any]]:
    """400 W; 700 W on days off, 650 W from 8 to 16 with home office, 100 W with nobody at home."""
    rows = []
    for quarter in range(days * 96):
        moment = MONDAY.astimezone(UTC) + quarter * timedelta(minutes=15)
        local = moment.astimezone(BERLIN)
        load = 700.0 if context.free(local) else 650.0 if context.at_home_office(local) and 8 <= local.hour < 16 else 400.0
        load = 100.0 if context.is_away(moment) else load
        rows.append({"start": moment.isoformat(), "actual_load_w": load, "actual_loadpoint_w": 0.0, "weather_temp": 18.0})
    return rows


def test_model_learns_special_days() -> None:
    """Home office gets its own consumption, a holiday the weekend's, an absence teaches nothing."""
    office = frozenset(date(2026, 11, 3) + timedelta(days=7 * week) for week in range(8))
    context = DayContext(
        days_off=frozenset({date(2026, 11, 18), date(2026, 12, 16)}), home_office=office,
        away=((MONDAY + timedelta(days=28), MONDAY + timedelta(days=33)),),
    )  # fmt: skip

    model = fit(_model_rows(context), BERLIN, context=context)

    assert model is not None
    noon = {day: model.predict(datetime(2026, 12, day, 12, tzinfo=BERLIN), 18.0, context) for day in (14, 15, 16)}
    assert noon == {14: pytest.approx(400, abs=15), 15: pytest.approx(650, abs=25), 16: pytest.approx(700, abs=25)}
    evening = datetime(2026, 12, 15, 21, tzinfo=BERLIN)
    assert model.predict(evening, 18.0, context) == pytest.approx(400, abs=15)


def test_recording_keeps_the_persons_at_home() -> None:
    """Only where the user chose persons."""
    values: dict[str, Any] = {"soc_wh": None, "battery_w": None, "grid_w": None, "pv_w": None, "load_w": 1.0}

    with_persons = SlotRecorder(start=MONDAY, samples=[Sample(**values, persons=0), Sample(**values, persons=1)])
    without = SlotRecorder(start=MONDAY, samples=[Sample(**values)])

    assert with_persons.summary()["actual_persons"] == 0.5
    assert without.summary()["actual_persons"] is None


def test_settings_offer_calendars_and_persons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sunflow's own calendar is not offered; a rule needs a calendar."""
    states = {
        e: {"state": "off", "attributes": {"friendly_name": name}}
        for e, name in (("calendar.family", "Familie"), ("calendar.sunflow_plan", "Plan"), ("person.anna", "Anna"), ("light.x", "X"))
    }

    async def snapshot(request: Any) -> Snapshot:
        return Snapshot(entries=[], devices=[], entities=[], states=states, energy_prefs=None)

    monkeypatch.setattr(sources, "_snapshot", snapshot)
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    client = TestClient(app)
    rule = {"entity_id": "calendar.family", "meaning": "away", "text": "Urlaub"}

    saved = client.put("/api/v1/config/day-context", json={"calendars": [rule], "persons": ["person.anna"]})
    shown = client.get("/api/v1/config/day-context").json()

    assert saved.json()["calendars"] == [rule]
    assert [c["entity_id"] for c in shown["calendars"]] == ["calendar.family"]
    assert [p["name"] for p in shown["persons"]] == ["Anna"]
    assert shown["settings"]["persons"] == ["person.anna"]
    assert client.put("/api/v1/config/day-context", json={"calendars": [{"entity_id": "light.x"}]}).status_code == 422
