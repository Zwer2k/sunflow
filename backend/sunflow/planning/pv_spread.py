"""How far the measured PV lands from the plan made the evening before, learned per day.

The plan's PV for the next day is kept from DAYAHEAD_HOUR on (plan_dayahead), after every
correction and the lean towards the pessimistic forecast. Measured / planned PV of whole days
is the real spread of the forecast the plan works with. Solcast's own range (p10 to p90) does
not know these corrections and is often much wider below and narrower above: the battery was
charged for a poor day that seldom comes and kept too little room for a sunny one.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from typing import Any

# Days needed before the spread replaces Solcast's range; recent days only (the season changes it)
MIN_DAYS = 14
WINDOW_DAYS = 60
# Days with less planned PV say little (a few hundred Wh off are a large ratio)
MIN_PLANNED_WH = 1000.0
# Slots of a day with plan and measurement (of 96): a gap of a few hours would bias the ratio
MIN_SLOTS = 86
# A day far beyond is a missing or broken measurement rather than sun
MAX_RATIO = 3.0
SLOT_HOURS = 0.25


@dataclass(kw_only=True)
class PvSpread:
    """Measured / planned PV of the recent whole days, sorted."""

    ratios: list[float]

    def quantile(self, share: float) -> float:
        """The ratio not exceeded on this share of the days (linear between two days)."""
        position = min(max(share, 0.0), 1.0) * (len(self.ratios) - 1)
        lower = int(position)
        upper = min(lower + 1, len(self.ratios) - 1)
        return self.ratios[lower] + (self.ratios[upper] - self.ratios[lower]) * (position - lower)

    def as_dict(self) -> dict[str, Any]:
        """Number of days and the quantiles the plan view shows."""
        return {
            "days": len(self.ratios),
            "p10": round(self.quantile(0.1), 3),
            "p50": round(self.quantile(0.5), 3),
            "p90": round(self.quantile(0.9), 3),
        }


def learn_spread(rows: list[dict[str, Any]], tz: tzinfo, today: date) -> PvSpread | None:
    """The spread from the recorded slots (with dayahead_pv_w); None with too few days."""
    days: dict[date, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for row in rows:
        planned, measured = row.get("dayahead_pv_w"), row.get("actual_pv_w")
        if planned is None or measured is None:
            continue
        day = datetime.fromisoformat(row["start"]).astimezone(tz).date()
        if not 0 < (today - day).days <= WINDOW_DAYS:
            continue
        sums = days[day]
        sums[0] += planned * SLOT_HOURS
        sums[1] += max(measured, 0.0) * SLOT_HOURS
        sums[2] += 1
    ratios = sorted(
        min(measured / planned, MAX_RATIO)
        for planned, measured, slots in days.values()
        if planned >= MIN_PLANNED_WH and slots >= MIN_SLOTS
    )
    return PvSpread(ratios=ratios) if len(ratios) >= MIN_DAYS else None
