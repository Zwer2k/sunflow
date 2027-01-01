"""Devices whose values stand still: the integration goes on showing the last ones although nothing arrives any more.

A device that measures a flowing power changes some value every few minutes, at the least an energy counter.
When none of them changes for FROZEN_AFTER, its measured values count as unavailable, so that nothing is
planned, controlled or learned from them.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sunflow.config.models import SunflowConfig

from .discovery import Snapshot, entity_has_key
from .resolver import UNIT_FACTORS, device_entities, normalize, preview

# Cloud integrations poll every 15 minutes at the slowest
FROZEN_AFTER = timedelta(minutes=30)
# Fewer values (a meter with its power only) may stand still for real
MIN_VALUES = 3
# A device at rest (an inverter at night) has nothing to change
MIN_POWER_W = 30.0
MEASURING = {"pv", "battery", "grid_meter", "load_meter"}


@dataclass(frozen=True, kw_only=True)
class Standing:
    """Since when a device's values stand still and the sensors its roles are read from."""

    since: datetime
    entities: set[str]


def _time(state: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(state["last_updated"])
    except KeyError, TypeError, ValueError:
        return None


def _standing_since(states: Iterable[dict[str, Any]], now: datetime) -> datetime | None:
    """Since when none of a device's values changed, if that cannot be real; else None."""
    times, flowing = [], False
    for state in states:
        value, unit = normalize(state.get("state"), state.get("attributes", {}).get("unit_of_measurement"), None)
        if value is None:
            continue
        if (changed := _time(state)) is None or now - changed < FROZEN_AFTER:
            return None
        times.append(changed)
        flowing = flowing or (unit == "W" and abs(value) >= MIN_POWER_W)
    return max(times) if flowing and len(times) >= MIN_VALUES else None


def frozen_devices(config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot) -> dict[str, Standing]:
    """Home Assistant device id -> its values that stand still, of the configured devices that measure."""
    # Home Assistant's own clock: the newest of all states
    now = max((t for s in snapshot.states.values() if (t := _time(s)) is not None), default=None)
    if now is None:
        return {}
    found = {}
    for device in config.devices:
        profile = profiles.get(device.profile)
        if profile is None or not MEASURING & set(profile["capabilities"]):
            continue
        roles = preview(profile, snapshot, device.ha_device_id, {r: o.model_dump() for r, o in device.role_overrides.items()})
        entities = {r.entity_id for r in roles if r.entity_id and r.entity_id.startswith("sensor.")}
        since = _standing_since((snapshot.states[e] for e in entities if e in snapshot.states), now)
        if since is not None:
            found[device.ha_device_id] = Standing(since=since, entities=entities)
    return found


def _is_measured(entity: dict[str, Any], state: dict[str, Any], ratings: set[str]) -> bool:
    """A power, level or counter; a rating such as the highest charge power may stand still and stays."""
    if any(entity_has_key(entity, key) for key in ratings):
        return False
    attributes = state.get("attributes", {})
    unit = UNIT_FACTORS.get(attributes.get("unit_of_measurement") or "", ("", 1))[0]
    return attributes.get("device_class") in ("power", "battery", "energy") or unit in ("W", "%")


class FrozenValues:
    """Takes the values of devices that stand still out of the snapshots."""

    def __init__(self, load: Callable[[], tuple[SunflowConfig, dict[str, dict[str, Any]]]]) -> None:
        """load gives the configuration and the profiles."""
        self._load = load
        self._frozen: dict[str, Standing] = {}
        self._ratings: dict[str, set[str]] = {}

    def check(self, snapshot: Snapshot) -> None:
        """Look again which devices stand still; called with fresh states."""
        config, profiles = self._load()
        self._frozen = frozen_devices(config, profiles, snapshot)
        self._ratings = {
            device.ha_device_id: {
                spec["derive"]["sum_key"]
                for spec in profiles[device.profile].get("parameters", {}).values()
                if "derive" in spec
            }
            for device in config.devices
            if device.ha_device_id in self._frozen
        }

    def mask(self, snapshot: Snapshot) -> Snapshot:
        """The snapshot with the measured values of these devices as unavailable."""
        if not self._frozen:
            return snapshot
        states = dict(snapshot.states)
        for device_id, standing in self._frozen.items():
            for entity_id in standing.entities & states.keys():
                # Also a sensor of another device the user chose for a role
                states[entity_id] = states[entity_id] | {"state": "unavailable"}
            for entity in device_entities(snapshot, device_id):
                entity_id = entity["entity_id"]
                state = states.get(entity_id)
                if state and entity_id.startswith("sensor.") and _is_measured(entity, state, self._ratings[device_id]):
                    states[entity_id] = state | {"state": "unavailable"}
        return replace(snapshot, states=states, frozen={d: s.since for d, s in self._frozen.items()})
