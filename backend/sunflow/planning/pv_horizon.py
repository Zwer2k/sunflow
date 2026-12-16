"""The far horizon as the measurements show it.

Where the sun stands in front of a plane under a clear sky and the plane still delivers next to
nothing, something hides the sun. What hides it from every plane that can tell, in a direction, is
proposed as the horizon there: hills, woods or buildings beyond the modelled scene. What the property
scene already shades is left out, so the proposal holds only what the scene does not explain. Near
things that shade all planes alike and are not in the scene count too, so it is a proposal to check,
not a measurement of the terrain.
"""

import math

from .pv_scene import PlaneModel
from .pv_sun import AZIMUTH_CELLS, AZIMUTH_STEP, ELEVATION_STEP, PlaneSun, SunCorrection

# Clear forecast energy (Wh) a cell needs to tell something: a few clear hours
MIN_CELL_WH = 500.0
# A plane needs this many days of history to have a say
MIN_DAYS = 60
# What a plane delivers of its forecast with the sun high is its level: from this height on, and with this
# much clear forecast energy (Wh) there. A plane that only knows a low sun (a first winter) cannot tell
# what it would deliver unshaded, so it has no say
LEVEL_ELEVATION = 35.0
MIN_LEVEL_WH = 10_000.0
# Measured against forecast, relative to that level: dark below, lit above, between them the edge.
# Behind a hill the sky's light still brings a quarter to a third of the forecast at a low sun
DARK = 0.5
LIT = 0.75
# The sun must stand this far in front of the plane (cosine of the angle to its normal); grazing light tells nothing
MIN_FACING = 0.2
# Assumed where the forecast provider tells no tilt
DEFAULT_TILT = 30.0
# Higher than this is no far horizon
MAX_ELEVATION = 45.0
# The scene explains a dark cell when it gives the plane at most this share of its unshaded power there
EXPLAINED = 0.6


def _facing(orientation: dict[str, float], elevation: float, azimuth: float) -> float:
    """Cosine of the angle between the sun and the normal of a plane."""
    tilt = math.radians(orientation.get("tilt", DEFAULT_TILT))
    height = math.radians(elevation)
    return math.sin(height) * math.cos(tilt) + math.cos(height) * math.sin(tilt) * math.cos(math.radians(azimuth - orientation["azimuth"]))


def _in_front(orientation: dict[str, float] | None, row: int, column: int) -> bool:
    """Whether the sun of a cell stands in front of the plane; a plane without a direction is taken at its word."""
    return orientation is None or _facing(orientation, (row + 0.5) * ELEVATION_STEP, (column + 0.5) * AZIMUTH_STEP) >= MIN_FACING


def _level(correction: SunCorrection, orientation: dict[str, float] | None) -> float | None:
    """What the plane delivers of its clear forecast with the sun high in front of it; None when it knows too little of that."""
    actual = forecast = 0.0
    for (clear, row, column), (cell_actual, cell_forecast) in correction.measured.items():
        if clear and row * ELEVATION_STEP >= LEVEL_ELEVATION and _in_front(orientation, row, column):
            actual += cell_actual
            forecast += cell_forecast
    return actual / forecast if forecast >= MIN_LEVEL_WH and actual > 0 else None


def _verdict(
    correction: SunCorrection, orientation: dict[str, float] | None, level: float, scene: PlaneModel | None, row: int, column: int
) -> str | None:
    """What a plane tells about the sun in a cell: dark, edge, lit, or None when it cannot tell."""
    actual, forecast = correction.measured.get((True, row, column), (0.0, 0.0))
    if forecast < MIN_CELL_WH or not _in_front(orientation, row, column):
        return None
    share = actual / forecast / level
    # What the scene shades there itself (with or without leaves) needs no horizon: a dark cell tells
    # nothing about what lies behind, a half-dark one is the scene's own edge
    explained = scene is not None and (row, column) in scene and min(scene[(row, column)]) <= EXPLAINED
    if share <= DARK:
        return None if explained else "dark"
    if explained:
        return "lit"
    # Without its direction a plane may see the sky's light only: it can tell darkness, not a free sun
    if orientation is None:
        return None
    return "lit" if share >= LIT else "edge"


def _plane_horizon(plane: PlaneSun, scene: PlaneModel | None, column: int) -> float | None:
    """How high the sun stays hidden from a plane in a direction (degrees); None when it has no say there."""
    correction = plane.correction
    if correction is None or correction.days < MIN_DAYS or (level := _level(correction, plane.orientation)) is None:
        return None
    height: float | None = None
    for row in range(int(MAX_ELEVATION // ELEVATION_STEP)):
        verdict = _verdict(correction, plane.orientation, level, scene, row, column)
        if verdict == "dark":
            height = (row + 1) * ELEVATION_STEP
        elif verdict == "edge":
            return (row + 0.5) * ELEVATION_STEP
        elif verdict == "lit":
            return height or 0.0
    return height


def learned_horizon(planes: list[PlaneSun], scenes: dict[str, PlaneModel] | None = None) -> list[tuple[float, float]]:
    """The horizon the planes agree on, as [compass degrees, elevation degrees]; empty when they show none.

    Per direction the lowest of the planes' horizons: what hides the sun from one plane only stands near it.
    A direction no plane can tell about stays free. scenes: per plane key what the property scene gives it
    per sun cell (config/shading.py: plane_power); where the scene shades a plane itself, that plane's
    darkness is explained and proposes nothing. Runs of the same height keep their ends, as the scene
    reads the heights between two points along a line.
    """
    heights = []
    for column in range(AZIMUTH_CELLS):
        told = [height for plane in planes if (height := _plane_horizon(plane, (scenes or {}).get(plane.key), column)) is not None]
        heights.append(min(told, default=0.0))
    if not any(heights):
        return []
    return [
        ((column + 0.5) * AZIMUTH_STEP, height)
        for column, height in enumerate(heights)
        if not (heights[column - 1] == height == heights[(column + 1) % AZIMUTH_CELLS])
    ]
