"""The battery's usable capacity learned from its counters, planned with unless the user set one."""

from datetime import timedelta
from statistics import median
from typing import Any

from sunflow.config.models import SunflowConfig

PARAMETER = "capacity_wh"
# The estimate reads a year of hourly statistics and moves over months: once a day is enough
REFRESH = timedelta(days=1)
HISTORY_DAYS = 365
# The newest measured months that count; in winter a month often has too few wide runs
MONTHS = 6
# So many of them must agree this closely with their median: one odd month (a counter gone wrong,
# a module switched off) neither sets nor moves the value
MIN_AGREEING = 3
AGREEMENT = 0.1
# Smaller changes are the estimate moving with each day, not worth writing the configuration
MIN_CHANGE = 0.01


def measured_capacity(months: list[dict[str, Any]]) -> float | None:
    """The capacity (Wh) the newest measured months agree on, oldest month first; None while too few do."""
    values = [month["capacity_wh"] for month in months[-MONTHS:]]
    if len(values) < MIN_AGREEING:
        return None
    middle = median(values)
    agreeing = [value for value in values if abs(value - middle) <= AGREEMENT * middle]
    return float(round(median(agreeing), -1)) if len(agreeing) >= MIN_AGREEING else None


def store_learned(config: SunflowConfig, values: dict[str, float]) -> list[tuple[str, float | None, float]]:
    """Put the measured values into the devices; those that changed noticeably as (name, before, now)."""
    changed = []
    for device in config.devices:
        value = values.get(device.id)
        if value is None:
            continue
        previous = device.learned.get(PARAMETER)
        if previous is None or abs(value - previous) >= MIN_CHANGE * previous:
            device.learned[PARAMETER] = value
            changed.append((device.name, previous, value))
    return changed
