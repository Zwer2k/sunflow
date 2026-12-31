"""Room correction (design/heat_pump.md, 9).

What the flow target asks for besides the hold curve, as flow excess (K, mean over time):
    Kp · e + integral part,   e = room setpoint − room temperature
The proportional part acts at once and in full; the integral part removes what stays (a hold curve that is
off, the distance between set value and flow). Both gains follow from the learned inertia of the house (hours
the room needs per kelvin of flow excess): the room is to approach its setpoint with a time constant of a
sixth of the inertia, within 6 to 24 hours.
Above the setpoint the flow target falls to the lowest set value before the block is set (band).
The integral part moves only outside its deadband and stays within ±CORRECTION_LIMIT_K; a step counts at most
CORRECTION_MAX_STEP after a gap. While held (heating not wanted, no room, a limit in its direction) it does not
move, and the time meanwhile is dropped, not made up later.
Of a new setpoint the integral part counts only what the planned approach does not take anyway (approach).
"""

from datetime import datetime, timedelta
import math

from .defaults import (
    BLOCK_ROOM_ABOVE_K,
    CORRECTION_DEADBAND_K,
    CORRECTION_KP_RANGE,
    CORRECTION_LIMIT_K,
    CORRECTION_MAX_STEP_S,
    CORRECTION_TAU_DIVISOR,
    CORRECTION_TAU_RANGE_H,
    CORRECTION_TI_RANGE_H,
    ROOM_DEADBAND_K,
)

MAX_STEP = timedelta(seconds=CORRECTION_MAX_STEP_S)
_EPS = 1e-9


def _within(value: float, limits: tuple[float, float]) -> float:
    return min(max(value, limits[0]), limits[1])


def _sign(value: float) -> float:
    return 1.0 if value > 0 else -1.0 if value < 0 else 0.0


def gains(inertia_h: float, slope: float) -> tuple[float, float]:
    """Kp (K of flow excess per K) and the integral time (h) for a house.

    A room 1 K warmer needs slope K more flow excess and gets 1 K less at the same flow: the house itself
    answers with 1 + slope, the correction adds Kp, so the room approaches its setpoint with the time constant
    inertia / (1 + slope + Kp). Kp is chosen for the wanted time constant; the integral time is the time
    constant reached.
    """
    tau = _within(inertia_h / CORRECTION_TAU_DIVISOR, CORRECTION_TAU_RANGE_H)
    kp = _within(inertia_h / tau - (1.0 + slope), CORRECTION_KP_RANGE)
    return kp, _within(inertia_h / (1.0 + slope + kp), CORRECTION_TI_RANGE_H)


def banded(excess_k: float, error_k: float, hold_k: float, kp: float, lowest_k: float) -> float:
    """The flow excess asked for with the band above the setpoint: from ROOM_DEADBAND_K above it not more
    than a straight line from what is asked for there (hold_k: hold curve plus integral part) down to the
    lowest set value (lowest_k, as excess) at BLOCK_ROOM_ABOVE_K above it."""
    above = -error_k - ROOM_DEADBAND_K
    if above <= 0:
        return excess_k
    edge = hold_k - kp * ROOM_DEADBAND_K
    part = min(above / (BLOCK_ROOM_ABOVE_K - ROOM_DEADBAND_K), 1.0)
    return min(excess_k, edge + (lowest_k - edge) * part)


class Correction:
    """The integral part of the correction of one heat pump and strategy, in K of flow excess."""

    def __init__(self, value_k: float = 0.0) -> None:
        """Start at a stored value; the first step after (re)start only takes the time as reference."""
        self.value_k = max(-CORRECTION_LIMIT_K, min(CORRECTION_LIMIT_K, value_k))
        self._at: datetime | None = None
        # In memory only: what the room may still lack on its planned way to the setpoint, and that setpoint
        self._planned_k = 0.0
        self._setpoint_c: float | None = None

    def hold(self, now: datetime, error_k: float | None = None) -> None:
        """Held: the time until now is dropped. What the room lacks by then (error_k) it makes up afterwards."""
        self._at = now
        if error_k is not None:
            self._planned_k = max(error_k, 0.0)

    def approach(self, setpoint_c: float, now: datetime, ti_h: float) -> float:
        """The part of the error the room makes up on its own with the time constant of the control: a new setpoint
        takes hours, and integrated meanwhile it would carry the room beyond."""
        if self._setpoint_c is not None:
            self._planned_k += setpoint_c - self._setpoint_c
        self._setpoint_c = setpoint_c
        if self._at is not None and ti_h > 0:
            self._planned_k *= math.exp(-max(min(now - self._at, MAX_STEP), timedelta(0)).total_seconds() / 3600 / ti_h)
        return self._planned_k

    def shift(self, shift_k: float) -> None:
        """Move the integral part by shift_k, within its limit."""
        self.value_k = max(-CORRECTION_LIMIT_K, min(CORRECTION_LIMIT_K, self.value_k + shift_k))

    def learned(self, change_k: float) -> None:
        """The hold curve changed by change_k where the house is now: what it learned in the direction the
        integral part had gone moves from there into the curve (8); the rest of the change acts at once."""
        if change_k * self.value_k > 0:
            self.value_k -= _sign(change_k) * min(abs(change_k), abs(self.value_k))

    def step(self, error_k: float, now: datetime, kp: float, ti_h: float, block_up: bool = False, block_down: bool = False) -> bool:
        """Integrate the room error over the time since the last step; True if the integral part moved.

        block_up / block_down: the flow target is at a limit (10) or held by the protection (11) in that
        direction - an increment towards it is dropped (anti-windup), one away from it counts.
        """
        if self._at is None:
            self._at = now
            return False
        hours = max(min(now - self._at, MAX_STEP), timedelta(0)).total_seconds() / 3600
        self._at = now
        if abs(error_k) <= CORRECTION_DEADBAND_K + _EPS or ti_h <= 0:
            return False
        increment = kp / ti_h * error_k * hours
        if (increment > _EPS and block_up) or (increment < -_EPS and block_down) or abs(increment) <= _EPS:
            return False
        self.value_k = max(-CORRECTION_LIMIT_K, min(CORRECTION_LIMIT_K, self.value_k + increment))
        return True

