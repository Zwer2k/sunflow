"""Limits of the set value (design/heat_pump.md, 10) and the profile's parameters of the protection layer (11).

- Range of the set value: the user's setting per heat pump (flow_min_c/flow_max_c), else the start limits
  of the heating surface type (HEATING_SURFACES); never outside the written entity's own range
  (its min/max in Home Assistant).
- Rounding to the entity's step, always the safe way where it protects (up).
- Deadband of writing (12): the measured swing, or a larger one the user set per heat pump.
The heat output range is learned in learned.py; the write budget is in budget.py.
"""

import math
from dataclasses import dataclass, field
from typing import Any

from sunflow.i18n import t

from .budget import BudgetLimits
from .defaults import (
    ADOPT_DELAY_S,
    BLOCK_MIN_S,
    CURVE_SLOPE_RANGE,
    CURVE_SLOPE_STEP,
    DEADBAND_K,
    DEFAULT_SETPOINT_STEP_K,
    HEATING_SURFACE_DEFAULT,
    HEATING_SURFACES,
    POWER_MIN_KW_DEFAULT,
    WRITE_INTERVAL_FLOOR_S,
    WRITE_MIN_INTERVAL_S,
    WRITE_PROTECT_INTERVAL_S,
)
from .entities import DEFAULT_LABELS, EntityInfo, role_labels

# Role of the heat pump's own heating curve slope (its entity's range is the slope's range, 8)
SLOPE_ROLE = "heating_curve_slope"
from .own_curve import OwnCurve
from .states import duration

_EPS = 1e-9


def _number(value: Any, default: float) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def _optional(value: Any) -> float | None:
    number = _number(value, math.nan)
    return number if math.isfinite(number) else None


@dataclass(frozen=True, kw_only=True)
class ControlSettings:
    """What the protection layer takes from the profile and the entities of one heat pump."""

    # Lowest heat output (start value, W)
    power_min_w: float = POWER_MIN_KW_DEFAULT * 1000
    block_min_s: float = BLOCK_MIN_S
    # The heat pump has the room thermostat input (role heating_block)
    has_block: bool = True
    deadband: float = DEADBAND_K
    # The user's deadband (device setting, 12); None: the measured swing
    user_deadband: float | None = None
    # Minimum spacing of two writes of the set value (12): normal and for protection steps
    min_interval_s: float = WRITE_MIN_INTERVAL_S
    protect_interval_s: float = WRITE_PROTECT_INTERVAL_S
    # Write budget of the set value (12): per day, emergency quota for protection steps, per hour
    budget: BudgetLimits = field(default_factory=BudgetLimits)
    # Step and range of the written entity; None when it names none
    step: float = DEFAULT_SETPOINT_STEP_K
    entity_min: float | None = None
    entity_max: float | None = None
    # The user's range of the set value (device setting); None: the heating surface type's start limit
    user_min: float | None = None
    user_max: float | None = None
    # Time the heat pump needs to take a written set value over (profile adopt_delay, 12)
    adopt_delay_s: float = ADOPT_DELAY_S
    # Range and step of the heating curve's slope (8): those of the heat pump's own slope entity,
    # else the defaults
    slope_min: float = CURVE_SLOPE_RANGE[0]
    slope_max: float = CURVE_SLOPE_RANGE[1]
    slope_step: float = CURVE_SLOPE_STEP
    # The heat pump's own heating curve with range and step of its parameters (5.1); None without
    own_curve: OwnCurve | None = None
    # Names of the written values in texts, from the profile (entities.role_labels)
    labels: dict[str, str] = field(default_factory=dict)

    def label(self, role: str) -> str:
        """Name of a written value in texts."""
        return self.labels.get(role) or t(DEFAULT_LABELS.get(role, role))

    @property
    def slope_range(self) -> tuple[float, float]:
        return self.slope_min, self.slope_max

    @classmethod
    def from_profile(
        cls,
        profile: dict[str, Any],
        infos: dict[str, EntityInfo | None] | None,
        user_min: float | None = None,
        user_max: float | None = None,
        user_deadband: float | None = None,
    ) -> "ControlSettings":
        """The profile's flow_control, the written flow entity and the heat pump's own curve (infos: role -> what
        its entity offers); defaults where missing."""
        infos = infos or {}
        flow = profile.get("flow_control") or {}
        power = flow.get("heat_power") or {}
        block = flow.get("heating_block") or {}
        strategies = [s for s in (flow.get("strategies") or {}).values() if s.get("enabled", True)]
        # The written flow temperature (Max T-Vorlauf): grid and range of the set value with any strategy
        role = next((s["write"]["role"] for s in strategies if "write" in s), None)
        entity = infos.get(role) if role else None
        curve = next((s["curve"] for s in strategies if "curve" in s), None)
        step = _number(entity.step if entity else None, 0.0)
        writes = flow.get("writes") or {}
        slope = infos.get(SLOPE_ROLE)
        slope_min, slope_max = _optional(slope.minimum if slope else None), _optional(slope.maximum if slope else None)
        if slope_min is None or slope_max is None or slope_min >= slope_max:
            slope_min, slope_max = CURVE_SLOPE_RANGE
        slope_step = _number(slope.step if slope else None, 0.0)
        return cls(
            labels=role_labels(profile),
            power_min_w=_number(power.get("min"), POWER_MIN_KW_DEFAULT) * 1000,
            block_min_s=duration(block.get("min_duration"), BLOCK_MIN_S).total_seconds(),
            has_block="heating_block" in profile.get("roles", {}) and bool(block),
            deadband=_number(writes.get("deadband"), DEADBAND_K),
            # Never shorter than the heat pump needs to take a value over (12)
            min_interval_s=max(duration(writes.get("min_interval"), WRITE_MIN_INTERVAL_S).total_seconds(), WRITE_INTERVAL_FLOOR_S),
            protect_interval_s=max(duration(writes.get("protect_interval"), WRITE_PROTECT_INTERVAL_S).total_seconds(), WRITE_INTERVAL_FLOOR_S),
            budget=BudgetLimits.from_writes(writes),
            step=step if step > 0 else DEFAULT_SETPOINT_STEP_K,
            entity_min=_optional(entity.minimum if entity else None),
            entity_max=_optional(entity.maximum if entity else None),
            user_min=user_min,
            user_max=user_max,
            user_deadband=user_deadband,
            adopt_delay_s=duration(flow.get("adopt_delay"), ADOPT_DELAY_S).total_seconds(),
            slope_min=slope_min,
            slope_max=slope_max,
            slope_step=slope_step if slope_step > 0 else CURVE_SLOPE_STEP,
            own_curve=OwnCurve.from_profile(curve, infos.get(curve["slope"]["role"]), infos.get(curve["room"]["role"])) if curve else None,
        )


def effective_deadband(settings: ControlSettings, steady_swing: float | None) -> float:
    """The deadband of writing (12): the measured swing, at least the step (the profile's value until the swing
    is measured); a larger one the user set replaces it."""
    measured = max(steady_swing, settings.step) if steady_swing is not None else settings.deadband
    return max(measured, settings.user_deadband or 0.0)


def surface_range(surface: str | None) -> tuple[float, float]:
    """Start limits of the set value for a heating surface type (the default type for an unknown one)."""
    limits = HEATING_SURFACES.get(surface or "", HEATING_SURFACES[HEATING_SURFACE_DEFAULT])
    return limits["min_c"], limits["max_c"]


def setpoint_range(surface: str | None, settings: ControlSettings) -> tuple[float, float]:
    """[min, max] of the set value: the user's setting, else the start limits of the heating surface type;
    within the entity's range. The upper bound protects the heating surfaces (screed): when the lower one
    lies above it (e.g. a user maximum below the type's start minimum), the range collapses to the upper."""
    low, high = surface_range(surface)
    if settings.user_min is not None:
        low = settings.user_min
    if settings.user_max is not None:
        high = settings.user_max
    low = min(low, high)
    if settings.entity_min is not None:
        low = max(low, settings.entity_min)
    if settings.entity_max is not None:
        high = min(high, settings.entity_max)
    return low, max(low, high)


def round_up(value: float, step: float) -> float:
    """Up to the step (safe against the shutdown); exact multiples stay."""
    return round(math.ceil(value / step - _EPS) * step, 3)


def round_down(value: float, step: float) -> float:
    """Down to the step (stays within an upper limit)."""
    return round(math.floor(value / step + _EPS) * step, 3)


def round_near(value: float, step: float) -> float:
    """To the nearest step."""
    return round(round(value / step) * step, 3)


def clamp(value: float, low: float, high: float, step: float) -> float:
    """Within [low, high] on the step grid: never above high, never below low."""
    return min(max(value, round_up(low, step)), round_down(high, step))
