"""What a deadband of writing would have caused (design/heat_pump.md, 12), for choosing one in the settings.

Recomputed from the recorded flow target (heat_pump_samples.target_c): in a row with valid heating the target
is written when it differs by more than the deadband from the last written one and the minimum spacing has
passed. Protection steps, rounding and, with the heat pump's own curve, its following of the outside
temperature are not part of it, so the real count may be somewhat higher.
"""

from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from typing import Any

_EPS = 1e-9


@dataclass(frozen=True, kw_only=True)
class DeadbandPreview:
    """Writes per day (mean and most over the days with rows) and the largest distance of the written value
    from the flow target in a row with valid heating."""

    days: int
    writes_mean: float
    writes_max: int
    offset_max_k: float

    def as_dict(self) -> dict[str, Any]:
        return {"days": self.days, "writes_mean": round(self.writes_mean, 1), "writes_max": self.writes_max, "offset_max_k": round(self.offset_max_k, 1)}


def preview(rows: list[dict[str, Any]], deadband: float, min_interval_s: float, tz: tzinfo) -> DeadbandPreview | None:
    """Replays the flow target of the rows (oldest first) with the deadband; None without a row that has one."""
    writes: dict[date, int] = {}
    written: float | None = None
    last: datetime | None = None
    offset = 0.0
    for row in rows:
        target = row.get("target_c")
        if target is None:
            continue
        at = datetime.fromisoformat(row["start"])
        day = at.astimezone(tz).date()
        writes.setdefault(day, 0)
        if written is None:
            # What the heat pump had at the start of the period is not recorded: the first target counts as written,
            # when is not known (the first change after a pause is written at once)
            written = target
            continue
        if not (row.get("flags") or {}).get("valid"):
            continue
        spaced = last is None or (at - last).total_seconds() >= min_interval_s - _EPS
        if abs(target - written) > deadband + _EPS and spaced:
            written, last = target, at
            writes[day] += 1
        offset = max(offset, abs(target - written))
    if not writes:
        return None
    return DeadbandPreview(days=len(writes), writes_mean=sum(writes.values()) / len(writes), writes_max=max(writes.values()), offset_max_k=offset)


def room_offset(deadband: float, kp: float | None, share: float | None) -> float | None:
    """About how far the room is from its setpoint before the deadband lets a write through: the correction
    turns 1 K of room into Kp / share K of flow target (9). None without the correction's parameters."""
    if not kp or not share or kp <= 0 or share <= 0:
        return None
    return deadband * share / kp
