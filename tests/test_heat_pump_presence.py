"""Who is at home, recorded with the heat pump (design/heat_pump.md, 6.1)."""

from typing import Any

import pytest
from sunflow.config.models import HouseSettings, PresenceSettings
from sunflow.heat_pump.presence import guests, persons, persons_home

STATES: dict[str, dict[str, Any]] = {
    "person.irina": {"state": "home"},
    "person.kian": {"state": "not_home"},
    "person.nick": {"state": "home"},
    "person.gast": {"state": "unavailable"},
    "input_number.gaeste": {"state": "3.0"},
    "sensor.text": {"state": "viele"},
}


@pytest.mark.parametrize(
    ("chosen", "expected"),
    [
        pytest.param(None, 2, id="without a choice every person"),
        pytest.param(["person.irina", "person.kian"], 1, id="only the chosen ones"),
        pytest.param([], None, id="nobody chosen: unknown"),
        pytest.param(["person.gast"], None, id="only persons without a state: unknown"),
    ],
)
def test_persons_home(chosen: list[str] | None, expected: int | None) -> None:
    assert persons_home(STATES, PresenceSettings(persons=chosen)) == expected


def test_every_person_sorted_without_a_choice() -> None:
    assert persons(STATES, PresenceSettings()) == ["person.gast", "person.irina", "person.kian", "person.nick"]


@pytest.mark.parametrize(
    ("entity", "expected"),
    [
        pytest.param(None, None, id="no entity"),
        pytest.param("input_number.gaeste", 3.0, id="a number helper"),
        pytest.param("sensor.text", None, id="not a number"),
        pytest.param("input_number.missing", None, id="no state"),
    ],
)
def test_guests(entity: str | None, expected: float | None) -> None:
    assert guests(STATES, PresenceSettings(guests_entity=entity)) == expected


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        pytest.param(None, PresenceSettings(), id="missing: every person, no guests"),
        pytest.param("broken", PresenceSettings(), id="not an object"),
        pytest.param({"persons": ["person.a", "sensor.x", 3]}, PresenceSettings(persons=["person.a"]), id="only person entities"),
        pytest.param({"persons": "person.a"}, PresenceSettings(), id="not a list: every person"),
    ],
)
def test_stored_presence(stored: Any, expected: PresenceSettings) -> None:
    raw = {} if stored is None else {"presence": stored}

    assert HouseSettings.model_validate(raw).presence == expected
