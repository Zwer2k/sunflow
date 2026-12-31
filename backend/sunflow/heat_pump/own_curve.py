"""The heat pump's own heating curve (design/heat_pump.md, 5.1).

While its heating circuit function is weather dependent, the heat pump works out its flow setpoint itself, from
its own heating curve: a slope, a room setpoint and the outside temperature it reckons with. To make it heat to
the set value Sunflow wants, Sunflow sets the room setpoint of the curve to the room setpoint and the slope that
brings the set value. This module is the arithmetic for that.

    flow = room + factor · slope · (room − outside)^exponent        (room above outside, else flow = room)

Factor and exponent describe the controller (profile), not a plant; range and step of the two parameters come
from their entities.
"""

from dataclasses import dataclass
import math
from typing import Any

from .entities import EntityInfo

_EPS = 1e-9


@dataclass(frozen=True, kw_only=True)
class Parameters:
    """Slope and room setpoint of the heat pump's own curve."""

    slope: float
    room_c: float


@dataclass(frozen=True, kw_only=True)
class OwnCurve:
    """The heat pump's own heating curve, with the range and step of the two parameters Sunflow sets."""

    factor: float
    exponent: float
    slope_min: float = 0.0
    slope_max: float = math.inf
    slope_step: float = 0.01
    room_min: float = -math.inf
    room_max: float = math.inf
    room_step: float = 0.5

    @classmethod
    def from_profile(cls, spec: dict[str, Any], slope: EntityInfo | None = None, room: EntityInfo | None = None) -> "OwnCurve":
        """From the strategy's curve block and the entities of slope and room setpoint (range, step)."""
        values: dict[str, float] = {}
        for prefix, info in (("slope", slope), ("room", room)):
            if info is None:
                continue
            for part, value in (("min", info.minimum), ("max", info.maximum), ("step", info.step)):
                if value is not None and (part != "step" or value > 0):
                    values[f"{prefix}_{part}"] = float(value)
        return cls(factor=float(spec["factor"]), exponent=float(spec["exponent"]), **values)

    def flow(self, parameters: Parameters, outside_c: float) -> float:
        """The flow setpoint the heat pump works out."""
        distance = parameters.room_c - outside_c
        if distance <= 0:
            return parameters.room_c
        return parameters.room_c + self.factor * parameters.slope * distance**self.exponent

    def reach(self, room_c: float, outside_c: float) -> tuple[float, float]:
        """Lowest and highest flow setpoint the slope's range gives at this outside temperature."""
        least, most = (self.flow(Parameters(slope=s, room_c=room_c), outside_c) for s in (self.slope_min, self.slope_max))
        return least, most

    def room(self, setpoint_c: float) -> float:
        """Room setpoint of the curve for Sunflow's room setpoint: on its step, in its range."""
        room = round(setpoint_c / self.room_step) * self.room_step
        return round(min(max(room, self.room_min), self.room_max), 6)

    def slope(self, flow_c: float, room_c: float, outside_c: float) -> float:
        """The slope with which the heat pump works out flow_c at outside_c with room setpoint room_c: on its
        step, in its range (so the flow can miss by half a step); its lowest where the curve cannot reach below
        (flow not above the room setpoint, outside not below it)."""
        distance = room_c - outside_c
        if distance <= _EPS or flow_c - room_c <= _EPS:
            return self.slope_min
        slope = (flow_c - room_c) / (self.factor * distance**self.exponent)
        slope = round(slope / self.slope_step) * self.slope_step
        return round(min(max(slope, self.slope_min), self.slope_max), 6)
