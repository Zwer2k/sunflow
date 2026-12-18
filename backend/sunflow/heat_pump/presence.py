"""Heat into the house that does not come from the heating (design/heat_pump.md, 6.1); only recorded.

Persons at home: Home Assistant's person entities that show "home" (which devices make a person present is set
per person in Home Assistant), the chosen ones or all; guests: the number an entity shows (e.g. a number helper).
The sun: the DC power of every PV string (devices/site.py), recorded per string.
"""

from typing import Any

from sunflow.config.models import PresenceSettings
from sunflow.devices.resolver import UNAVAILABLE_STATES

PERSON = "person."
HOME = "home"


def persons(states: dict[str, dict[str, Any]], presence: PresenceSettings) -> list[str]:
    """The person entities that count: the chosen ones, without a choice every person Home Assistant has."""
    if presence.persons is not None:
        return list(presence.persons)
    return sorted(e for e in states if e.startswith(PERSON))


def persons_home(states: dict[str, dict[str, Any]], presence: PresenceSettings) -> int | None:
    """How many of them are at home; None when none of them has a state."""
    shown = [(states.get(e) or {}).get("state") for e in persons(states, presence)]
    known = [s for s in shown if s is not None and s not in UNAVAILABLE_STATES]
    return sum(1 for s in known if s == HOME) if known else None


def guests(states: dict[str, dict[str, Any]], presence: PresenceSettings) -> float | None:
    """The number of guests the chosen entity shows (never below 0); None without one or without a number."""
    if not presence.guests_entity:
        return None
    raw = (states.get(presence.guests_entity) or {}).get("state")
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return max(value, 0.0) if value == value else None
