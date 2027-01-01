"""What is wrong with the devices, for Home Assistant: control that fails, values that stand still or do not come."""

from datetime import datetime, timedelta
from typing import Any

from sunflow.config.models import SunflowConfig
from sunflow.i18n import t

from .discovery import Snapshot
from .frozen import MEASURING
from .resolver import UNAVAILABLE_STATES, preview

# A write that fails once works a minute later; nobody needs to hear of it
LASTING = timedelta(minutes=3)
# A reload of the integration is over by then
NO_VALUES_AFTER = timedelta(minutes=5)
# These answer day and night; a PV inverter sleeps in the dark
ALWAYS_ON = {"battery", "grid_meter", "load_meter"}


def _no_values_since(states: list[dict[str, Any]]) -> datetime | None:
    """Since when none of these sensors has a value; None while one has."""
    if not states or any(s["state"] not in UNAVAILABLE_STATES for s in states):
        return None
    times = [datetime.fromisoformat(s["last_changed"]) for s in states if s.get("last_changed")]
    return max(times, default=None)


def device_problems(
    config: SunflowConfig, profiles: dict[str, dict[str, Any]], controller: Any, snapshot: Snapshot | None, now: datetime
) -> list[dict[str, Any]]:
    """Every device that is controlled or measures, with its problem ("control", "frozen", "no_values") or None."""
    result = []
    for device in config.devices:
        if (profile := profiles.get(device.profile)) is None:
            continue
        measures = MEASURING & set(profile["capabilities"])
        if not measures and (controller is None or not controller.controllable(device)):
            continue
        problem, reason, since = None, None, None
        status = controller.statuses.get(device.id) if controller is not None else None
        if status is not None and status.trouble_since is not None and now - status.trouble_since >= LASTING:
            problem, reason, since = "control", status.error or status.warning, status.trouble_since
        elif snapshot is not None and (frozen := snapshot.frozen.get(device.ha_device_id)) is not None:
            problem, reason, since = "frozen", t("Die Messwerte stehen still und zählen nicht"), frozen
        elif snapshot is not None and ALWAYS_ON & measures:
            roles = preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
            sensors = {r.entity_id for r in roles if r.entity_id and r.entity_id.startswith("sensor.")}
            silent = _no_values_since([snapshot.states[e] for e in sensors if e in snapshot.states])
            if silent is not None and now - silent >= NO_VALUES_AFTER:
                problem, reason, since = "no_values", t("Es kommen keine Messwerte an"), silent
        result.append(
            {"id": device.id, "name": device.name, "problem": problem, "reason": reason, "since": since.isoformat() if since else None}
        )
    return result
