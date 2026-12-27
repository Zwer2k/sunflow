"""Whether configured heat pumps are found, reachable and compatible (design/heat_pump_device.md, 1.3).

Checked every minute before the heat pumps are sampled (and right after a heat pump is added) from the
snapshot: the Home Assistant device still exists, the role entities are reachable, and every role's
entity serves as the profile needs (compat.py, from what Home Assistant reports, entities.py). A change
of the status is noted once in the journal and the log. Nothing is written to a device.
"""

from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any

from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.control.journal import ControlJournal
from sunflow.devices.discovery import Snapshot
from sunflow.devices.resolver import UNAVAILABLE_STATES, preview
from sunflow.i18n import t

from .compat import RoleProblem, check_compatibility
from .entities import role_infos

_LOGGER = logging.getLogger(__name__)

JOURNAL_ACTION = "heat_pump_link"

Status = str  # pending | compatible | incompatible | unavailable | not_found


def links_heat_pump(profile: dict[str, Any]) -> bool:
    """A heat pump whose entities Sunflow checks and records (a profile with states)."""
    return "heat_pump" in profile.get("capabilities", []) and "states" in profile


@dataclass(kw_only=True)
class DeviceLink:
    """Status of one configured heat pump."""

    status: Status = "pending"
    problems: tuple[RoleProblem, ...] = ()
    checked_at: datetime | None = None
    # Last status noted in the journal
    reported: list[Any] | None = None


class HeatPumpLinks:
    """The link status of every configured heat pump."""

    def __init__(self, journal: ControlJournal | None = None) -> None:
        """Initialize."""
        self.journal = journal
        self._links: dict[str, DeviceLink] = {}

    def check(self, config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot, now: datetime) -> None:
        """Check every configured heat pump against the snapshot."""
        devices = [d for d in config.devices if links_heat_pump(profiles.get(d.profile, {}))]
        for gone in set(self._links) - {d.id for d in devices}:
            del self._links[gone]
        registry = {d["id"] for d in snapshot.devices}
        for device in devices:
            link = self._links.setdefault(device.id, DeviceLink())
            link.checked_at = now
            if device.ha_device_id not in registry:
                link.status, link.problems = "not_found", ()
                self._report(device, link, ["not_found"], t("Home-Assistant-Gerät nicht gefunden – bitte die Wärmepumpe neu übernehmen."), now)
                continue
            profile = profiles[device.profile]
            values = preview(profile, snapshot, device.ha_device_id, {k: o.model_dump() for k, o in device.role_overrides.items()})
            infos = role_infos(profile, snapshot, device.ha_device_id, {v.role: v.entity_id for v in values})
            # The device's own entities tell whether it is reachable (not those of the water side or UART)
            required = [
                info for role, info in infos.items() if info is not None and not info.disabled and not profile["roles"][role].get("device")
            ]
            if required and all((snapshot.states.get(info.entity_id) or {}).get("state") in UNAVAILABLE_STATES for info in required):
                # Not reported: a bridge restarting is normal; checked again with the next minute
                link.status = "unavailable"
                continue
            compatibility = check_compatibility(profile, infos, {v.role: v.raw_state for v in values})
            link.problems = compatibility.problems
            if not compatibility.compatible:
                link.status = "incompatible"
                message = t("Nicht kompatibel – Sunflow nutzt das Gerät nicht: {reasons}", reasons="; ".join(compatibility.reasons(optional=False)))
            else:
                link.status = "compatible"
                optional = compatibility.reasons(optional=True)
                message = t("Kompatibel; optionale Funktionen fehlen: {reasons}", reasons="; ".join(optional)) if optional else t("Kompatibel")
            self._report(device, link, [link.status, *sorted(compatibility.reasons())], message, now)

    def _report(self, device: DeviceConfig, link: DeviceLink, signature: list[Any], message: str, now: datetime) -> None:
        """Journal and log a status once per change; a first check that finds everything in order is no news."""
        previous, link.reported = link.reported, signature
        if previous == signature or (previous is None and signature == ["compatible"]):
            return
        (_LOGGER.info if signature[0] == "compatible" else _LOGGER.warning)("%s: %s", device.name, message)
        if self.journal is not None:
            self.journal.note(device.id, device.name, JOURNAL_ACTION, message, now)

    def usable(self, device_id: str) -> bool:
        """The heat pump was checked compatible and reachable at the last minute."""
        link = self._links.get(device_id)
        return link is not None and link.status == "compatible"

    def status(self) -> dict[str, dict[str, Any]]:
        """Per configured heat pump: status and problems."""
        return {
            device_id: {
                "status": link.status,
                "usable": self.usable(device_id),
                "problems": [{"role": p.role, "key": p.key, "optional": p.optional, "reason": p.reason} for p in link.problems],
                "checked_at": link.checked_at.isoformat() if link.checked_at else None,
            }
            for device_id, link in self._links.items()
        }
