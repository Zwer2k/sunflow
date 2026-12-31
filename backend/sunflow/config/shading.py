"""Shading of the PV modules by the property scene.

The browser casts rays from every module to the sun for each cell of the sun's path (the same
cells as the learned correction by the sun's position, planning/pv_sun.py) against everything the
scene holds: buildings, dormers, fences, walls, other modules, trees with and without leaves, the
terrain. What it finds is kept here, to show, to compare with what was learned from measurements,
and later to plan with. It belongs to the scene it was computed for: a changed scene makes it stale.
"""

from collections.abc import Iterable
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Literal

from pydantic import AwareDatetime, Field, ValidationError, model_validator

from sunflow.log_state import load_json

from .site import SiteScene, Strict

_LOGGER = logging.getLogger(__name__)

# Where the shadings are kept, per property id
SHADING_FILE = "site_shading.json"

# The sun's cells, as in planning/pv_sun.py: lower edges in degrees are index times step
ELEVATION_STEP = 5
AZIMUTH_STEP = 10
MAX_VALUES = 2_000_000
# Settings that change how a scene looks but not what shades what
_LOOKS = frozenset({
    "name", "labels", "night_brightness", "day_brightness", "quality", "effects", "color", "wall_color", "car_color", "roof_color",
    "wall_material", "device", "hub", "figure", "ground", "markings", "sidewalks", "sidewalk_width", "railing",
    # How the scene is looked at, what a label shows and where an energy line runs cast no shade
    "view", "entity", "route", "port", "entry", "stripes",
    # What the plant costs only changes its payback
    "plant_cost_eur",
    # Windows and doors lie flush in the walls: the modules' shade does not change with them
    "openings", "windows", "blank",
    # Nor with what is inside a building
    "plans", "outer_wall", "outer_walls", "inner_wall",
    # Whether Sunflow moves an awning changes nothing it shades by itself
    "control",
    # Whether a carport is built already only sorts its shade in the light on windows and in rooms
    "stands",
})


class ArrayShading(Strict):
    """One PV array of the scene: per module what share of the direct light arrives from each of the sun's cells."""

    object: str = Field(description="Id of the object the array is on.")
    wing: int | None = Field(default=None, description="Index of the building's wing the array is on; none: the object itself.")
    index: int = Field(ge=0, description="Index of the array among the object's (or wing's) arrays.")
    plane: str | None = Field(default=None, description="The forecast plane the array belongs to.")
    modules: int = Field(ge=1, le=500, description="Number of modules, counted as in the scene (row by row from the lower left).")
    leaf_on: list[list[int]] = Field(description="Per module and sun cell: percent of the direct light arriving with leaves on the trees; -1: the sun stands behind the module.")
    leaf_off: list[list[int]] = Field(description="The same without leaves on deciduous trees.")
    lost: list[int] = Field(description="Per module: percent of a year's direct light under a clear sky lost to shade (leaves on from May to October).")
    sky_lost: list[int] | None = Field(
        default=None,
        description="Per module: percent of a usual year's light from the sky (diffuse) that the scene keeps from it, by rays over its half of the sky above the horizon. None: computed before Sunflow reckoned it.",
    )
    rear_lost: list[int] | None = Field(
        default=None,
        description="Per module of bifacial modules standing free: percent of the rear side's light (the sun behind it and its half of the sky) that the scene keeps from it. None: one-sided modules, or computed before Sunflow reckoned it.",
    )
    planned: bool = Field(default=False, description="The array is planned, not installed.")
    kwp: float = Field(default=0, ge=0, le=1000, description="Rated power of the array in kWp: its modules times their watt peak.")
    yield_kwh: float | None = Field(
        default=None, ge=0,
        description="Estimated yield of a year in kWh: the place's yield per kWp, scaled by the array's direction and tilt and by what shade costs its strings as wired. A rough estimate, not a forecast.",
    )
    unshaded_kwh: float | None = Field(default=None, ge=0, description="The same estimate without any shade.")
    clipped_kwh: float | None = Field(default=None, ge=0, description="What its inverter cuts off at its AC limit (clipping), already taken from yield_kwh.")
    aged_kwh: float | None = Field(default=None, ge=0, description="What the modules' ageing since their year of installation costs, already taken from yield_kwh.")
    monthly_kwh: list[float] | None = Field(default=None, min_length=12, max_length=12, description="yield_kwh spread over the months, January first: the light on the array's face month by month as shaded, weighed by the months' weather (PVGIS where fetched, else typical for central Europe).")

    @model_validator(mode="after")
    def _one_row_per_module(self) -> ArrayShading:
        if not len(self.leaf_on) == len(self.leaf_off) == len(self.lost) == self.modules:
            raise ValueError("leaf_on, leaf_off and lost need one entry per module")
        if any(not -1 <= value <= 100 for rows in (self.leaf_on, self.leaf_off) for row in rows for value in row):
            raise ValueError("shares are percent from 0 to 100, or -1")
        if self.sky_lost is not None and (len(self.sky_lost) != self.modules or any(not 0 <= value <= 100 for value in self.sky_lost)):
            raise ValueError("sky_lost needs one percent from 0 to 100 per module")
        if self.rear_lost is not None and (len(self.rear_lost) != self.modules or any(not 0 <= value <= 100 for value in self.rear_lost)):
            raise ValueError("rear_lost needs one percent from 0 to 100 per module")
        return self


class StringShading(Strict):
    """One string of modules in series: what shade costs it electrically, beyond the light it takes.

    A module has three groups of cells, each with a bypass diode. In a string the weakest group
    sets the current for all, unless its diode lets the current pass it by (its group then gives
    nothing) or an optimizer frees its module from the others.
    """

    string: str = Field(description="The measured string (\"<device id>:<index>\"); for modules bound to no string a key of their plane or array.")
    plane: str | None = Field(default=None, description="The forecast plane its modules belong to (the first, when they lie on several).")
    modules: int = Field(ge=1, le=500, description="Number of modules in the string.")
    optimizers: int = Field(ge=0, le=500, description="How many of them have an optimizer.")
    lost_light: int = Field(ge=0, le=100, description="Percent of a clear year's yield lost if the power followed the light on each module alone.")
    lost_wired: int = Field(ge=0, le=100, description="Percent lost as the string is wired: in series, with the optimizers it has.")
    lost_series: int = Field(ge=0, le=100, description="Percent lost without any optimizer.")
    lost_optimized: int = Field(ge=0, le=100, description="Percent lost with an optimizer on every module.")
    lost_mismatch: float = Field(
        default=0, ge=0, le=100,
        description="Percent its modules lose even unshaded because they differ in current (module types in one string), as wired; part of lost_wired and taken from yield_kwh.",
    )
    kwp: float | None = Field(default=None, ge=0, description="Rated power of its modules in kWp.")
    yield_kwh: float | None = Field(default=None, ge=0, description="Its share of the arrays' estimated yield in a year, in kWh, as wired and shaded.")
    monthly_kwh: list[float] | None = Field(default=None, min_length=12, max_length=12, description="yield_kwh spread over the months, January first: its share of its arrays' months.")
    monthly_planned_kwh: list[float] | None = Field(default=None, min_length=12, max_length=12, description="The part of monthly_kwh from planned arrays; none: all its modules are installed.")
    leaf_on: list[int] = Field(description="Per sun cell: percent of its unshaded power the string delivers as wired, with leaves on the trees.")
    leaf_off: list[int] = Field(description="The same without leaves on deciduous trees.")


class InverterShading(Strict):
    """An inverter with an AC limit: the PV arrays behind it and what it cuts off."""

    object: str = Field(description="Id of the inverter object.")
    device: str | None = Field(default=None, description="The Sunflow device it shows.")
    ac_kw: float = Field(gt=0, description="Its most AC power in kW.")
    dc_kwp: float = Field(ge=0, description="The rated power of the arrays behind it in kWp.")
    clipped_kwh: float = Field(ge=0, description="What it cuts off in a year, roughly.")
    clipped_pct: float = Field(ge=0, le=100, description="That as percent of what the arrays would give without the limit.")
    sizes: list[tuple[float, float]] = Field(
        default_factory=list, max_length=20, description="What other sizes would cut off: [kW, percent] from half the arrays' kWp to all of it.",
    )


class SiteShading(Strict):
    """The shading of a scene's PV arrays, as computed in the browser."""

    key: str = Field(max_length=80, description="Key of the scene it was computed for (shading_key); another key means the scene changed since.")
    computed: AwareDatetime = Field(description="When it was computed.")
    cells: list[tuple[int, int]] = Field(
        max_length=648,
        description=f"The sun's cells covered, as [elevation index, azimuth index]: lower edges are index times {ELEVATION_STEP} and {AZIMUTH_STEP} degrees (azimuth from north, clockwise).",
    )
    arrays: list[ArrayShading] = Field(max_length=200)
    strings: list[StringShading] = Field(default_factory=list, max_length=200, description="The strings of the arrays' modules with what shade costs them electrically.")
    inverters: list[InverterShading] = Field(default_factory=list, max_length=50, description="Inverters with an AC limit and what they cut off (clipping).")
    profile: list[list[float]] | None = Field(
        default=None, min_length=12, max_length=12,
        description="Per month (January first) the share of its yield in each hour of the day (local time, 24 values), for the self-use estimate.",
    )
    specific_yield: float | None = Field(default=None, description="The yield per kWp of the best unshaded array at the place (kWh per kWp and year) the estimates were scaled with.")
    yield_source: Literal["pvgis", "reference"] = Field(
        default="reference",
        description="Where the yields come from: pvgis (climate data of the place from PVGIS, European Commission Joint Research Centre) or reference (the scene's or the latitude's yield per kWp).",
    )

    @model_validator(mode="after")
    def _one_value_per_cell(self) -> SiteShading:
        cells = len(self.cells)
        if any(len(row) != cells for array in self.arrays for rows in (array.leaf_on, array.leaf_off) for row in rows):
            raise ValueError("every module needs one value per cell")
        if 2 * cells * sum(array.modules for array in self.arrays) > MAX_VALUES:
            raise ValueError("too many modules and cells")
        if any(len(row) != cells for string in self.strings for row in (string.leaf_on, string.leaf_off)):
            raise ValueError("every string needs one value per cell")
        return self


def _shape(value: Any) -> Any:
    """A scene's settings without those that only change how it looks."""
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in value.items() if key not in _LOOKS}
    if isinstance(value, list):
        return [_shape(item) for item in value]
    return value


def shading_key(scene: SiteScene, location: dict[str, Any] | None) -> str:
    """What a shading computation depends on, as a short key: the scene's shapes and where on earth it lies."""
    place = [round(location["latitude"], 2), round(location["longitude"], 2)] if location else None
    content = {"scene": _shape(scene.model_dump(mode="json", exclude={"id", "version"})), "place": place}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:24]


def _mean(values: list[int]) -> float:
    """Mean share of direct light; a sun behind the modules brings none."""
    return sum(max(value, 0) for value in values) / len(values) / 100


def plane_light(shading: SiteShading, plane: str, elevation: float, azimuth: float, leaves: bool) -> float | None:
    """Share of the direct light (0 to 1) the modules of a forecast plane get with the sun at a place in the sky.

    The mean over all modules of the plane's arrays; None when no array belongs to the plane or
    the scene was not computed for that part of the sky (the sun never stands there).
    """
    cell = (int(elevation // ELEVATION_STEP), int(azimuth % 360 // AZIMUTH_STEP))
    if cell not in shading.cells:
        return None
    at = shading.cells.index(cell)
    values = [row[at] for array in shading.arrays if array.plane == plane for row in (array.leaf_on if leaves else array.leaf_off)]
    return _mean(values) if values else None


def string_power(shading: SiteShading, string: str, elevation: float, azimuth: float, leaves: bool) -> float | None:
    """Share of its unshaded power (0 to 1) a string delivers as wired with the sun at a place in the sky; None when unknown."""
    cell = (int(elevation // ELEVATION_STEP), int(azimuth % 360 // AZIMUTH_STEP))
    found = next((entry for entry in shading.strings if entry.string == string), None)
    if found is None or cell not in shading.cells:
        return None
    return (found.leaf_on if leaves else found.leaf_off)[shading.cells.index(cell)] / 100


def load_shadings(data_dir: Path) -> dict[str, SiteShading]:
    """The shadings kept per property id; one that no longer reads is left out."""
    stored = load_json(data_dir / SHADING_FILE, {})
    shadings = {}
    for site_id, raw in (stored if isinstance(stored, dict) else {}).items():
        try:
            shadings[site_id] = SiteShading.model_validate(raw)
        except ValidationError as err:
            _LOGGER.warning("Shading of property %s cannot be read and is left out: %s", site_id, err.errors()[0]["msg"])
    return shadings


def plane_power(shadings: Iterable[SiteShading], plane: str) -> dict[tuple[int, int], tuple[float, float]] | None:
    """Per sun cell the share of its unshaded power (0 to 1) a forecast plane delivers under a clear sky, by the scenes' shading.

    Each value with leaves on the trees and without. By the plane's strings as they are wired,
    weighted by their modules; where the scene knows no strings, by the light on the plane's
    modules. None when no scene holds the plane.
    """
    sums: dict[tuple[int, int], list[float]] = {}
    for shading in shadings:
        strings = [(entry.modules, entry.leaf_on, entry.leaf_off) for entry in shading.strings if entry.plane == plane]
        if not strings:
            # No strings: every module of the plane's arrays by the light it gets
            strings = [
                (1, [max(value, 0) for value in on], [max(value, 0) for value in off])
                for array in shading.arrays if array.plane == plane
                for on, off in zip(array.leaf_on, array.leaf_off, strict=True)
            ]
        for modules, on, off in strings:
            for at, cell in enumerate(shading.cells):
                total = sums.setdefault(cell, [0.0, 0.0, 0.0])
                total[0] += modules * on[at] / 100
                total[1] += modules * off[at] / 100
                total[2] += modules
    return {cell: (on / weight, off / weight) for cell, (on, off, weight) in sums.items()} or None


def summary(shading: SiteShading) -> dict[str, Any]:
    """The shading per array without the single modules' maps: each module's yearly loss, and the array's mean light per sun cell; per string its yearly losses."""
    arrays = []
    for array in shading.arrays:
        cells = [
            {
                "elevation": elevation * ELEVATION_STEP, "azimuth": azimuth * AZIMUTH_STEP,
                "leaf_on": round(_mean([row[at] for row in array.leaf_on]), 2), "leaf_off": round(_mean([row[at] for row in array.leaf_off]), 2),
                # The sun behind the modules is no shade: it brings no direct light whatever stands around
                "behind": all(row[at] < 0 for row in array.leaf_on),
            }
            for at, (elevation, azimuth) in enumerate(shading.cells)
        ]
        arrays.append({
            "object": array.object, "wing": array.wing, "index": array.index, "plane": array.plane, "modules": array.modules,
            "planned": array.planned, "kwp": array.kwp, "yield_kwh": array.yield_kwh, "unshaded_kwh": array.unshaded_kwh,
            "lost_pct": array.lost, "mean_lost_pct": round(sum(array.lost) / array.modules, 1),
            "sky_lost_pct": array.sky_lost, "mean_sky_lost_pct": None if array.sky_lost is None else round(sum(array.sky_lost) / array.modules, 1),
            "rear_lost_pct": array.rear_lost, "mean_rear_lost_pct": None if array.rear_lost is None else round(sum(array.rear_lost) / array.modules, 1),
            "cells": cells,
        })
    strings = [string.model_dump(exclude={"leaf_on", "leaf_off"}) for string in shading.strings]
    return {
        "key": shading.key, "computed": shading.computed.isoformat(), "elevation_step": ELEVATION_STEP, "azimuth_step": AZIMUTH_STEP,
        "specific_yield": shading.specific_yield, "yield_source": shading.yield_source, "arrays": arrays, "strings": strings,
        # Estimates of a year's yield in kWh: what stands, and what is only planned
        "yield_kwh": {
            "installed": round(sum(array.yield_kwh or 0 for array in shading.arrays if not array.planned)),
            "planned": round(sum(array.yield_kwh or 0 for array in shading.arrays if array.planned)),
        },
    }

