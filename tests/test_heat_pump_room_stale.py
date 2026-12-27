"""Rooms the control does not count as measured (design/heat_pump.md, 6): back from unavailable without a real
report, not reported for too long - and that the recording, the hold curve, the house model and the history
leave them out like a room changing fast."""

from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sqlite3
from typing import Any

import pytest
from sunflow.api.heat_pump import history_rows
from sunflow.config.models import Room
from sunflow.heat_pump.curve import left_out, row_values
from sunflow.heat_pump.rooms import ReturnWatch, room_temperature
from sunflow.shadow.store import ShadowStore, returned_rooms

NOW = datetime(2026, 12, 21, 11, tzinfo=UTC)
MIN = timedelta(minutes=1)
ROOM = "sensor.wohnen"


def _state(value: str) -> dict[str, Any]:
    return {"state": value, "attributes": {"unit_of_measurement": "°C"}}


# Back from unavailable (live)


@pytest.mark.parametrize(
    ("value", "reported_after", "counts"),
    [
        pytest.param(23.9, timedelta(seconds=20), False, id="the value an integration sent again at its start"),
        pytest.param(23.9, timedelta(minutes=12), True, id="a later report of its device"),
        pytest.param(23.6, timedelta(seconds=20), True, id="another value"),
        pytest.param(23.9, None, False, id="no last_reported known, same value"),
    ],
)
def test_back_from_unavailable_counts_from_a_real_report(value: float, reported_after: timedelta | None, counts: bool) -> None:
    watch = ReturnWatch()
    watch.update({ROOM: 23.9}, {}, NOW - 10 * MIN)
    watch.update({ROOM: None}, {}, NOW - 5 * MIN)
    back = NOW - 2 * MIN
    assert watch.update({ROOM: 23.9}, {ROOM: back}, back) == (ROOM,)

    reported = {ROOM: back + reported_after} if reported_after is not None else {}
    returning = watch.update({ROOM: value}, reported, NOW + 15 * MIN)

    assert (returning == ()) is counts


def test_back_with_another_value_counts_at_once() -> None:
    watch = ReturnWatch()
    watch.update({ROOM: 23.9}, {}, NOW - 10 * MIN)
    watch.update({ROOM: None}, {}, NOW - 5 * MIN)

    assert watch.update({ROOM: 22.4}, {ROOM: NOW}, NOW) == ()


def test_a_room_never_away_counts_after_a_restart_of_sunflow() -> None:
    assert ReturnWatch().update({ROOM: 23.9}, {ROOM: NOW - timedelta(hours=1)}, NOW) == ()


def test_returning_room_does_not_count_for_the_room_temperature() -> None:
    rooms = [Room(entity_id=ROOM), Room(entity_id="sensor.kueche")]
    states = {ROOM: _state("23.9"), "sensor.kueche": _state("22.0")}

    room = room_temperature(rooms, states, {}, NOW, returning=(ROOM,))

    assert (room.value_c, room.used, room.stale) == (22.0, ("sensor.kueche",), (ROOM,))


# Rows from before the rule (once, when the database is brought to the version)


def test_returned_rooms_in_recorded_rows() -> None:
    """Away in rows without it, back with the value it had, then a real change; back with another value counts at
    once; a missing row is no absence."""
    rows = [({ROOM: 23.9, "sensor.k": 22.0}, {}), ({"sensor.k": 22.0}, {}), ({ROOM: 23.9, "sensor.k": 22.1}, {}),
            ({ROOM: 23.9, "sensor.k": 22.1}, {}), ({ROOM: 23.6, "sensor.k": 22.1}, {}), ({ROOM: 23.6, "sensor.k": 22.1}, {})]

    other = [({ROOM: 23.0}, {}), ({}, {}), ({ROOM: 22.5}, {})]

    assert returned_rooms(rows) == [set(), set(), {ROOM}, {ROOM}, set(), set()]
    assert returned_rooms(other) == [set(), set(), set()]


def test_database_step_marks_the_rows_once(tmp_path: Path) -> None:
    store = ShadowStore(tmp_path)
    start = NOW - timedelta(hours=1)
    rooms = [{ROOM: 23.9}, {}, {ROOM: 23.9}, {ROOM: 23.9}, {ROOM: 23.6}]
    store.store_heat_pump_samples([
        {"device_id": "hp", "start": start + i * 5 * MIN, "samples": 5, "rooms": r, "flags": {"valid": True, "ventilation": []}}
        for i, r in enumerate(rooms)
    ])
    store.close()
    db = sqlite3.connect(tmp_path / "shadow.db")
    # From version 14 on the step that marks the rows runs (SCHEMA_STEPS[14])
    db.execute("PRAGMA user_version = 14")
    db.commit()
    db.close()

    ShadowStore(tmp_path).close()
    ShadowStore(tmp_path).close()
    db = sqlite3.connect(tmp_path / "shadow.db")
    flags = [json.loads(f) for (f,) in db.execute("SELECT flags FROM heat_pump_samples ORDER BY start")]
    db.close()

    assert [f.get("stale", []) for f in flags] == [[], [], [ROOM], [ROOM], []]
    assert flags[2]["valid"] is True


# Left out like a room changing fast


ROW = {"rooms": {ROOM: 23.9, "sensor.kueche": 22.0}, "outside_c": 5.0, "activity": "heating", "tv_c": 30.0}
WEIGHTS = {ROOM: 1.0, "sensor.kueche": 1.0}


@pytest.mark.parametrize(
    ("flags", "room"),
    [
        pytest.param({}, 22.95, id="both count"),
        pytest.param({"stale": [ROOM]}, 22.0, id="stale"),
        pytest.param({"ventilation": [ROOM]}, 22.0, id="fast change"),
    ],
)
def test_hold_curve_and_history_leave_the_room_out(flags: dict[str, Any], room: float) -> None:
    row = ROW | {"start": NOW.isoformat(), "flags": flags}

    values = row_values(row, WEIGHTS)
    [shown] = history_rows([row], WEIGHTS)

    assert values is not None and values[0] == pytest.approx(room)
    assert shown["room_c"] == pytest.approx(room)
    assert set(left_out(row)) == set(flags.get("stale", []) + flags.get("ventilation", []))
