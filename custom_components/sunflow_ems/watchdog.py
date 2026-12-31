"""Hand the devices back when the Sunflow App stops answering while it controls them.

The App would otherwise leave them in its last command, e.g. a battery charging from
the grid. The App keeps the integration supplied with the Home Assistant calls that
hand each device back; after a while without answer they are run, and again when they did
not arrive.
"""

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import SunflowData

_LOGGER = logging.getLogger(__name__)

UNREACHABLE_AFTER = timedelta(minutes=10)
CHECK_EVERY = timedelta(minutes=1)
ISSUE_ID = "app_unreachable"
# A call that failed, or whose entity was unavailable, is tried again further and further apart, at most this long
RETRY_MAX = timedelta(hours=1)
# One Home Assistant took for an available entity that still shows something else is repeated only so often: each may
# go to the device's flash
SEND_TRIES = 3


class Watchdog:
    """Watches the state coordinator of the App entry."""

    def __init__(self, hass: HomeAssistant, data: SunflowData) -> None:
        """Initialize."""
        self._hass = hass
        self._data = data
        self._handed_back = False
        # Calls not carried out yet with how often the device got each, and when they are tried again
        self._open: list[tuple[dict[str, Any], int]] = []
        self._tries = 0
        self._next: datetime | None = None

    def start(self) -> Any:
        """Check every minute; returns the function that stops it."""
        return async_track_time_interval(self._hass, self._check, CHECK_EVERY)

    @property
    def _fallback(self) -> list[dict[str, Any]]:
        return (self._data.state.data or {}).get("fallback", [])

    async def _check(self, now: datetime) -> None:
        state = self._data.state
        last = state.last_update_success_time
        if state.last_update_success or last is None:
            self._recovered()
            return
        now = dt_util.utcnow()
        if now - last < UNREACHABLE_AFTER:
            return
        if self._handed_back:
            await self._again(now)
            return
        self._handed_back, self._open, self._tries, self._next = True, [(call, 0) for call in self._fallback], 0, None
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            ISSUE_ID,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_ID,
            translation_placeholders={
                "minutes": str(int(UNREACHABLE_AFTER.total_seconds() // 60))
            },
        )
        await self._again(now)

    async def _again(self, now: datetime) -> None:
        """Run the calls that failed or do not show yet, further and further apart (at most hourly)."""
        if not self._open or (self._next is not None and now < self._next):
            return
        left = []
        for call, sent in self._open:
            if self._shows(call):
                continue
            available = self._available(call)
            try:
                await self._hass.services.async_call(
                    call["domain"], call["service"], call["data"], target=call["target"], blocking=True
                )
            except Exception:
                # Once: the next tries fail for the same reason
                _LOGGER.log(logging.DEBUG if self._tries else logging.ERROR, "Handing back with %s.%s failed", call["domain"], call["service"], exc_info=True)
                left.append((call, sent))
                continue
            if not available:
                # Home Assistant takes the call without an error, but it reaches nothing
                left.append((call, sent))
            elif self._shows(call) is not None and sent + 1 < SEND_TRIES:
                left.append((call, sent + 1))
        if self._tries == 0:
            _LOGGER.warning("Sunflow App unreachable: devices handed back (%d calls, %d to be repeated)", len(self._open), len(left))
        self._open, self._tries = left, self._tries + 1
        self._next = now + min(CHECK_EVERY * 2 ** min(self._tries - 1, 10), RETRY_MAX)

    def _available(self, call: dict[str, Any]) -> bool:
        """Does the call reach its entity."""
        state = self._hass.states.get(call["target"].get("entity_id"))
        return state is not None and state.state != "unavailable"

    def _shows(self, call: dict[str, Any]) -> bool | None:
        """Does the entity show what the call sets; None when it cannot tell (e.g. a button)."""
        state = self._hass.states.get(call["target"].get("entity_id"))
        value = state.state if state is not None else None
        match call["service"]:
            case "turn_on" | "turn_off":
                return value == call["service"].removeprefix("turn_")
            case "select_option":
                return value == call["data"]["option"]
            case "set_value":
                try:
                    return abs(float(value) - float(call["data"]["value"])) < 0.05
                except TypeError, ValueError:
                    return False
        return None

    @callback
    def _recovered(self) -> None:
        if self._handed_back:
            self._handed_back = False
        ir.async_delete_issue(self._hass, DOMAIN, ISSUE_ID)
