"""The fixed loss of a charging battery (converters, inverter stage), learned from the recorded slots.

    soc change = eta_c * charged - discharged / eta_d - (idle + charging + discharging) * hours

Small charging powers lose a large share to it. The discharging part is only fitted so it does
not end up in the others: the inverter draws less itself while the battery feeds the house.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np

PARAMETER = "charge_overhead_w"
# Mean charging power of the learned days: there the configured efficiency holds
TYPICAL = "charge_typical_w"
HISTORY = timedelta(days=90)
REFRESH = timedelta(days=1)
SLOT = timedelta(minutes=15)
# Long enough that the SoC's 1 % steps do not hide the losses
WINDOW_SLOTS = 24
MIN_WINDOWS = 60
ACTIVE_W = 20.0
MAX_OVERHEAD_W = 300.0
# Standard errors the loss must be above zero
MIN_SIGNIFICANCE = 3.0
MIN_CHANGE_W = 5.0


@dataclass(frozen=True, kw_only=True)
class ChargeOverhead:
    """Loss (W) while charging, whatever the power, and the mean charging power."""

    overhead_w: float
    typical_w: float


def learns_overhead(profile: dict[str, Any]) -> bool:
    """The profile's batteries take the learned loss."""
    return profile.get("parameters", {}).get(PARAMETER, {}).get("learn") == "charge_overhead"


def battery_series(rows: list[dict[str, Any]], key: str) -> list[tuple[datetime, float, float]]:
    """(start, SoC Wh, power W, + = charge) of one battery per recorded slot."""
    series = []
    for row in rows:
        values = (row.get("actual_batteries") or {}).get(key) or {}
        soc, power = values.get("soc_wh"), values.get("battery_w")
        if soc is not None and power is not None:
            series.append((datetime.fromisoformat(row["start"]), soc, power))
    return series


def learn(series: list[tuple[datetime, float, float]]) -> ChargeOverhead | None:
    """Fit the losses; None without enough data or a clear result."""
    equations, changes = [], []
    first = 0
    while first + WINDOW_SLOTS < len(series):
        window = series[first : first + WINDOW_SLOTS + 1]
        if window[-1][0] - window[0][0] != WINDOW_SLOTS * SLOT:
            first += 1
            continue
        # The recorded SoC is the one at the slot's end: the first slot only gives the start
        power = np.array([p for _, _, p in window[1:]])
        hours = np.full(len(power), 0.25)
        equations.append(
            [
                (np.maximum(power, 0) * hours).sum(),
                -(np.maximum(-power, 0) * hours).sum(),
                -hours.sum(),
                -hours[power > ACTIVE_W].sum(),
                -hours[power < -ACTIVE_W].sum(),
            ]
        )
        changes.append(window[-1][1] - window[0][1])
        first += WINDOW_SLOTS
    if len(changes) < MIN_WINDOWS:
        return None
    a, b = np.array(equations), np.array(changes)
    kept = np.ones(len(b), bool)
    # SoC jumps of a calibration would pull the fit
    for _ in range(3):
        x = np.linalg.lstsq(a[kept], b[kept], rcond=None)[0]
        rest = np.abs(b - a @ x)
        kept = rest <= 4 * max(1.4826 * float(np.median(rest[kept])), 50.0)
    a, b = a[kept], b[kept]
    if len(b) < MIN_WINDOWS or np.linalg.matrix_rank(a) < a.shape[1]:
        return None
    x = np.linalg.lstsq(a, b, rcond=None)[0]
    variance = float(((b - a @ x) ** 2).sum()) / (len(b) - len(x))
    error = float(np.sqrt(variance * np.linalg.inv(a.T @ a)[3, 3]))
    if not 0.8 <= x[0] <= 1.1 or x[3] <= 0 or x[3] < MIN_SIGNIFICANCE * error:
        return None
    charging = [p for _, _, p in series if p > ACTIVE_W]
    return ChargeOverhead(overhead_w=round(min(float(x[3]), MAX_OVERHEAD_W)), typical_w=round(float(np.mean(charging))))


def store_learned(learned: dict[str, float], result: ChargeOverhead) -> bool:
    """Put the result into a device's learned values; True when it changed noticeably."""
    previous = learned.get(PARAMETER)
    if previous is not None and abs(result.overhead_w - previous) < MIN_CHANGE_W:
        return False
    learned[PARAMETER], learned[TYPICAL] = result.overhead_w, result.typical_w
    return True
