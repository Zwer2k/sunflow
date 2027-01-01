"""Sunflow without a Home Assistant: only devices connected directly."""

from collections.abc import Callable
import os
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sunflow.i18n import t

from .client import EventCallback, HAClient, HACommandError

DEFAULT_TIME_ZONE = "Europe/Berlin"
# What Home Assistant would list
LISTS = {
    "get_states",
    "config_entries/get",
    "config/area_registry/list",
    "config/device_registry/list",
    "config/entity_registry/list",
    "config/auth/list",
    "manifest/list",
}


def local_time_zone() -> str:
    """The time zone of this computer (TZ or /etc/localtime), else the one of Germany."""
    linked = os.path.realpath("/etc/localtime").partition("zoneinfo/")[2]
    for name in (os.environ.get("TZ", "").removeprefix(":"), linked):
        try:
            # A computer left at UTC says nothing about where the house is
            if name and name not in {"UTC", "Etc/UTC"}:
                return ZoneInfo(name).key
        except (ZoneInfoNotFoundError, ValueError, OSError):
            continue
    return DEFAULT_TIME_ZONE


class NoHomeAssistant(HAClient):
    """Stands in for the connection when none is set up: nothing to read, nothing to wait for.

    Lists and histories are empty, so every page and the plan work with the directly connected
    devices; an action in Home Assistant is refused.
    """

    configured = False

    def __init__(self, place: Callable[[], dict[str, float] | None]) -> None:
        """Initialize; place: {latitude, longitude} of the house, None while not known."""
        super().__init__("", "")
        self._place = place
        self.generation = 1

    @property
    def connected(self) -> bool:
        """Nothing to connect to, so nothing to wait for."""
        return True

    async def connect(self) -> None:
        """Nothing to connect to."""

    async def _send(self, msg_type: str, **data: Any) -> Any:
        if msg_type in LISTS:
            return []
        if msg_type == "recorder/info":
            return {"thread_running": True, "backlog": 0}
        if msg_type.startswith(("recorder/", "history/")):
            return {}
        if msg_type == "energy/get_prefs":
            return None
        if msg_type == "get_config":
            return {"time_zone": local_time_zone(), **(self._place() or {})}
        raise HACommandError(t("Home Assistant ist nicht eingerichtet"))

    async def subscribe(
        self, callback: EventCallback, msg_type: str = "subscribe_events", **data: Any
    ) -> Callable[[], Any]:
        """No events ever come."""

        async def unsubscribe() -> None:
            """Nothing to end."""

        return unsubscribe

    async def get_state(self, entity_id: str) -> dict[str, Any] | None:
        """There are no entities."""
        return None
