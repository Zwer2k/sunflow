"""Wake a car that does not start charging although the wallbox gives power.

Many cars fall asleep plugged in, or hang after a phase switch, and then ignore the wallbox
(as evcc and openWB found). After a short wait Sunflow tries a few times, alternating the
wallbox (an interruption of the control pilot, if its profile has one) and the car's own
command (wake, then start charging), and then gives up with a warning until the car is
unplugged, starts charging or the wallbox stops giving power. Without a way to wake it the
warning comes after the same time: the car's own limit or timer may keep it from charging.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

# The car gets this long to start on its own after the wallbox enables charging or switches phases
WAKE_AFTER = timedelta(seconds=30)
# Between two attempts: a car cloud takes a while to pass on a command
WAKE_RETRY = timedelta(minutes=2)
WAKE_ATTEMPTS = 6
# Less than this at the wallbox: the car does not take power
CHARGING_W = 200.0

WALLBOX, CAR, GIVE_UP = "wallbox", "car", "give_up"


@dataclass
class WakeState:
    """Waking of the car at one wallbox."""

    since: datetime | None = None
    attempts: int = 0
    last: datetime | None = None
    given_up: bool = False

    def restart(self, now: datetime) -> None:
        """The wallbox switched phases: the car gets its time again."""
        if self.since is not None:
            self.since, self.last = now, None


def wake_step(
    state: WakeState, giving: bool, charging: bool, below_limit: bool, wallbox_can: bool, car_can: bool, now: datetime
) -> str | None:
    """What to try now: WALLBOX, CAR, GIVE_UP (once, after the last attempt) or None; updates state."""
    if not giving or charging or not below_limit:
        state.since, state.attempts, state.last, state.given_up = None, 0, None, False
        return None
    if state.since is None:
        state.since = now
        return None
    ways = [way for way, can in ((WALLBOX, wallbox_can), (CAR, car_can)) if can]
    if state.given_up or now - state.since < WAKE_AFTER:
        return None
    if not ways:
        if now - state.since < WAKE_AFTER + WAKE_ATTEMPTS * WAKE_RETRY:
            return None
        state.given_up = True
        return GIVE_UP
    if state.last is not None and now - state.last < WAKE_RETRY:
        return None
    if state.attempts >= WAKE_ATTEMPTS:
        state.given_up = True
        return GIVE_UP
    way = ways[state.attempts % len(ways)]
    state.attempts, state.last = state.attempts + 1, now
    return way


def refresh_due(
    done: bool, plugged_at: str | None, soc_updated: str | None, voltage: float | None, min_voltage: float
) -> bool:
    """Whether to wake a car once after plugging in, so that its cloud reports a fresh SoC.

    Only while its SoC is older than the plug-in, and not with its 12 V battery below its limit.
    """
    if done or plugged_at is None or (voltage is not None and voltage < min_voltage):
        return False
    try:
        plugged = datetime.fromisoformat(plugged_at)
        return soc_updated is None or datetime.fromisoformat(soc_updated) < plugged
    except ValueError:
        return False
