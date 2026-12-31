"""A grid meter that reports slowly or stands still.

A value counts together with what the consumers took when it arrived: added to what they take by now, each step would
find the same export again and raise them further.
"""

import copy
from datetime import UTC, datetime, timedelta
from typing import Any

# Near zero a battery holds the meter steady; anything above never stays exactly the same for a minute
STEADY_W = 100.0
# The same value for this long: the meter stands still and says nothing any more
STANDS_STILL = timedelta(minutes=10)


class GridMeter:
    """Follows how old the value of the grid meter is."""

    def __init__(self) -> None:
        """Nothing read yet."""
        self._first: Any = None
        self._since = datetime.min.replace(tzinfo=UTC)
        # The value is the one of an earlier step
        self.repeated = False
        # It has not moved for so long that it no longer counts
        self.stands_still = False

    def read(self, live: Any, now: datetime) -> tuple[Any, Any]:
        """The live values without a meter that stands still, and those that belong to its value."""
        value = getattr(live, "grid_w", None)
        if value is None or abs(value) < STEADY_W or self._first is None or value != self._first.grid_w:
            self._first, self._since = live if value is not None else None, now
            self.repeated = self.stands_still = False
            return live, live
        self.repeated, self.stands_still = True, now - self._since >= STANDS_STILL
        if self.stands_still:
            live = copy.copy(live)
            live.grid_w = None
            return live, live
        then = copy.copy(self._first)
        # Clouds count at once
        then.pv_w = live.pv_w
        return live, then
