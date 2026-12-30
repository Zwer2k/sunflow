"""Values missing again and again in Sunflow's own recording, and what cannot be learned without them.

Only quarter hours Sunflow recorded count: times it was off or Home Assistant was away are no
fault of a sensor. PV values are expected only while the forecast sees enough light, as many
inverters switch off at night; a string without a value is recorded as 0 W (only a short silence
between two yields is taken out), so in that light 0 W counts as missing.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any

from sunflow.config.models import SunflowConfig

from .history import level_key

Row = dict[str, Any]

# A gap worth a hint: this share of the expected quarter hours, spread over several days ...
MIN_SHARE = 0.1
MIN_GAP_DAYS = 3
# ... from enough of them to judge (a day; for PV about two short winter days) ...
MIN_SLOTS = 96
MIN_LIGHT_SLOTS = 40
# ... and not over yet
RECENT = timedelta(days=2)
# PV forecast above which the strings are expected to report: share of the highest in the period, and at least (W)
LIGHT_SHARE = 0.15
LIGHT_MIN_W = 200.0


@dataclass(frozen=True, kw_only=True)
class Gap:
    """A value that is missing regularly."""

    # battery_soc, grid, load, string, vehicle_soc or weather_temp
    kind: str
    key: str
    name: str
    # Of the quarter hours it was expected in
    share: float
    days: int


def _gap(kind: str, key: str, name: str, rows: list[Row], present: Callable[[Row], bool], tz: tzinfo, min_slots: int = MIN_SLOTS) -> Gap | None:
    """The gap of one value; before it was first seen it may not have been set up yet."""
    first = next((i for i, row in enumerate(rows) if present(row)), 0)
    expected = rows[first:]
    if len(expected) < min_slots:
        return None
    missing = [datetime.fromisoformat(row["start"]) for row in expected if not present(row)]
    days = len({moment.astimezone(tz).date() for moment in missing})
    share = len(missing) / len(expected)
    if share < MIN_SHARE or days < MIN_GAP_DAYS or missing[-1] < datetime.fromisoformat(expected[-1]["start"]) - RECENT:
        return None
    return Gap(kind=kind, key=key, name=name, share=share, days=days)


def find_gaps(config: SunflowConfig, rows: list[Row], tz: tzinfo) -> list[Gap]:
    """All regularly missing values in the recorded slots (ShadowStore.rows, oldest first)."""
    recorded = [row for row in rows if row.get("samples")]
    if not recorded:
        return []
    names = {device.id: device.name for device in config.devices}
    found: list[Gap | None] = []
    # A battery counts in the quarter hours it was recorded in, and only while it still is: a device moved to a
    # profile without a battery (or removed) stops being recorded as one
    batteries = {key for key in recorded[-1].get("actual_batteries") or {} if key in names}
    found += [
        _gap(
            "battery_soc", key, names[key], [row for row in recorded if key in (row.get("actual_batteries") or {})],
            lambda row, key=key: (row["actual_batteries"][key] or {}).get("soc_wh") is not None, tz,
        )
        for key in sorted(batteries)
    ]
    grid = _gap("grid", "grid", "", recorded, lambda row: row.get("actual_grid_w") is not None, tz)
    found.append(grid)
    if grid is None:
        # Without the grid power a calculated consumption is missing too: one hint is enough
        found.append(_gap("load", "load", "", recorded, lambda row: row.get("actual_load_w") is not None, tz))
    top = max((row.get("forecast_pv_w") or 0.0 for row in recorded), default=0.0)
    light = [row for row in recorded if (row.get("forecast_pv_w") or 0.0) >= max(LIGHT_SHARE * top, LIGHT_MIN_W)]
    found += [
        _gap(
            "string", plane.key, plane.display_name, light,
            lambda row, plane=plane: all((row.get("actual_strings") or {}).get(s) for s in plane.strings), tz, MIN_LIGHT_SLOTS,
        )
        for plane in config.forecast_planes
        if plane.device_id and plane.strings
    ]
    found += [
        _gap(
            "vehicle_soc", vehicle.id, vehicle.name, recorded,
            lambda row, key=level_key(vehicle.id): (row.get("actual_levels") or {}).get(key) is not None, tz,
        )
        for vehicle in config.vehicles
        if vehicle.soc_entity
    ]
    if any(row.get("weather_temp") is not None for row in recorded):
        found.append(_gap("weather_temp", "weather_temp", "", recorded, lambda row: row.get("weather_temp") is not None, tz))
    return [gap for gap in found if gap is not None]
