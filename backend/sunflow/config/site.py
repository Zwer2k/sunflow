"""The property as a 3D scene: the plot, buildings with roofs and PV, trees and other objects.

Real dimensions in metres and the real orientation: the scene is to compute shading and yield
later, not only to show it. Every field carries a description (the manual for users and for an
agent) and a level: "basic" fields get a control in the editor, "advanced" ones are set in its
JSON view. Unknown fields are refused, so a typo does not vanish silently.

Frame of an object: its centre on the ground, x along its width, z along its depth with +z its
front, y up. rotation turns it clockwise seen from above. The scene's north says which compass
direction its back (-z) faces; so the front of an object turned by r faces north + 180 + r.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
import itertools
import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator
from pydantic_core import PydanticUndefined

from .device_ref import DeviceRef

SITE_VERSION = 2
# Validation context for what was stored already: a rule added since must not refuse it, or Sunflow would lose its whole configuration over a window
STORED = {"stored": True}
Level = Literal["basic", "advanced"]


def setting(default: Any = PydanticUndefined, *, description: str, level: Level = "advanced", ui: str | None = None, **kwargs: Any) -> Any:
    """A field with its description and level (and how the editor shows it, e.g. "color", "plane")."""
    extra: dict[str, Any] = {"level": level}
    if ui:
        extra["ui"] = ui
    return Field(default, description=description, json_schema_extra=extra, **kwargs)


class Strict(BaseModel):
    """Refuses unknown fields: a misspelt setting is an error, not ignored."""

    model_config = ConfigDict(extra="forbid")


COLOR = r"^#[0-9a-fA-F]{6}$"
RoofShape = Literal["gable", "hip", "shed", "flat"]
RoofMaterial = Literal["tiles", "slate", "metal", "bitumen", "green", "gravel"]
WallMaterial = Literal["plaster", "brick", "wood", "concrete"]
Side = Literal["front", "back", "left", "right"]
OuterWall = Annotated[float, Field(ge=0.05, le=1.2)]
# Compass turn of a side against the object's front: left is +90, right -90
SIDE_TURN = {"front": 0, "back": 180, "left": 90, "right": -90}
Surface = Literal[
    "roof_front", "roof_back", "roof_left", "roof_right", "roof_top",
    "facade_front", "facade_back", "facade_left", "facade_right",
]


class Roof(Strict):
    """The roof over the walls."""

    shape: RoofShape = setting("gable", description="Gable (two slopes), hip (four), shed (one slope rising to the back) or flat.", level="basic")
    ridge: Literal["width", "depth"] = setting(
        "width", description="The ridge runs along the width (slopes to the front and back) or along the depth (slopes to the left and right).", level="basic"
    )
    pitch_front: float = setting(35.0, description="Pitch in degrees of the front slope (left with the ridge along the depth); of all slopes on a hip roof.", level="basic", ge=0, le=75)
    pitch_back: float | None = setting(None, description="Pitch in degrees of the back slope (right); none: as the front.", level="basic", ge=0, le=75)
    overhang: float = setting(0.35, description="How far the roof reaches beyond the walls, in metres.", ge=0, le=2)
    parapet: float = setting(
        0.3, description="Flat roof: height of the parapet (Attika) around it above the roof's surface, in metres; it shades modules near the edge.", level="basic", ge=0, le=3,
    )
    parapet_thickness: float = setting(0.1, description="Flat roof: thickness of the parapet in metres.", ge=0.05, le=1)
    color: str = setting("#5f646c", description="Colour of the roofing.", level="basic", ui="color", pattern=COLOR)
    material: RoofMaterial = setting(
        "tiles",
        description="Roofing: tiles, slate, metal (standing seam), bitumen, green (planted) or gravel (flat roofs). Also how snow slides off and how much light it reflects.",
        level="basic",
    )


class Module(Strict):
    """One PV module as mounted."""

    width: float = setting(1.134, description="Short side of the module in metres.", level="basic", gt=0.2, le=3)
    height: float = setting(1.722, description="Long side of the module in metres.", level="basic", gt=0.2, le=3)
    power_wp: float = setting(425.0, description="Rated power in watt peak, for yield estimates.", level="basic", gt=0, le=1500)
    current_a: float | None = setting(
        None,
        description=(
            "Current at the working point (Impp) in ampere, from the data sheet. It counts when modules of different types hang in one string: "
            "the string runs at one current, so stronger modules are held back or weaker ones passed by. None: guessed from power and size."
        ),
        level="basic", gt=0, le=30,
    )
    orientation: Literal["portrait", "landscape"] = setting("portrait", description="Long side up the slope (portrait) or along it (landscape).", level="basic")
    color: str = setting("#1b2a4c", description="Colour of the cells.", level="basic", ui="color", pattern=COLOR)
    bifacial: bool = setting(False, description="Both sides take light (e.g. glass-glass modules on a PV fence).")
    bifaciality: float = setting(0.7, description="Yield of the rear side as a share of the front side's (bifacial modules).", ui="slider", ge=0, le=1)
    half_cut: bool = setting(
        True,
        description="Half-cut cells: each of the module's three bypass groups has an upper and a lower half working side by side, so shade on one half costs half. False: full cells, where shade on part of a group stops the whole group.",
    )
    temp_coefficient: float | None = setting(
        None, description="Temperature coefficient of the power (Pmax) in percent per kelvin, negative as on the data sheet (e.g. -0.29): what warm modules lose in summer. None: -0.35.", ge=-1, le=0,
    )
    noct: float | None = setting(
        None, description="Nominal operating cell temperature (NOCT, not NMOT) in °C from the data sheet: how warm the modules get in the sun. None: 45.", ge=30, le=70,
    )
    first_year_loss: float | None = setting(
        None, description="Most power lost in the first year in percent, as the data sheet guarantees; none: as in the later years.", ge=0, le=10,
    )
    yearly_loss: float | None = setting(
        None, description="Most power lost in each later year in percent of the rated power, as the data sheet guarantees; none: the scene's degradation.", ge=0, le=5,
    )
    ref: DeviceRef | None = setting(None, description="The module of the device catalog these values were taken from; none: entered by hand.")


FenceStyle = Literal["wood", "picket", "metal", "chain_link", "wall", "gabion", "hedge", "planted", "pv"]
FENCE_STYLES_TEXT = "wood, picket (slats), metal (bar mats), chain_link, wall, gabion, hedge, planted (fence covered with plants), pv (PV fence)"


class StringPart(Strict):
    """Modules of an array wired to one string, in the order the modules are counted."""

    string: str = setting(description="The measured string (\"<device id>:<index>\").", level="basic", ui="strings")
    count: int | None = setting(None, description="How many of the array's modules belong to it; none: all the rest.", level="basic", ge=1, le=500)


class PvArray(Strict):
    """A block of modules on one surface of an object, bound to a roof plane of the forecast.

    A surface can carry several arrays (blocks at different places, partly covered roofs), and a
    string can run over several arrays or be split between them. Modules are counted row by row
    from the lower left of the block.
    """

    surface: Surface = setting(
        "roof_front",
        description="Where the modules are: a roof slope (front, back, left, right as the roof has them), the top of a flat roof, or a facade.",
        level="basic",
    )
    plane: str | None = setting(None, description="The forecast plane (e.g. Solcast) these modules belong to.", level="basic", ui="plane")
    count: int | None = setting(
        None,
        description="Number of modules; none: from the configuration (the optimizers on its strings, else the plane's capacity over the module's power), else as many as fit.",
        level="basic", ge=1, le=500,
    )
    strings: list[StringPart] = setting(
        default_factory=list,
        description="Strings the modules are wired to, in order (e.g. 10 to one, the rest to another); empty: those of the plane.",
    )
    planned: bool = setting(
        False,
        description="Planned, not installed yet (before buying, or an extension): drawn lighter, takes no part in the live values, and gets a yield estimate with the shading.",
        level="basic",
    )
    foreign: bool = setting(
        False,
        description="Someone else's modules (e.g. a neighbour's roof): drawn and casting shade, but not part of the own plant: no yield, no strings, no live values.",
        level="basic",
    )
    module: Module = setting(default_factory=Module, description="The modules used.")
    rows: int | None = setting(None, description="Rows of modules; none: as many as fit.", level="basic", ge=1, le=60)
    columns: int | None = setting(None, description="Modules per row; none: as many as fit.", level="basic", ge=1, le=100)
    margin: float | None = setting(None, description="Free edge around the block on the surface, in metres; none: 0.3 on roofs and facades, 0.05 on a fence.", ge=0, le=5)
    gap: float = setting(0.02, description="Gap between neighbouring modules, in metres.", ge=0, le=1)
    offset: float = setting(0.0, description="Shift of the block along the surface (to the right), in metres; 0 centred.", level="basic", ge=-50, le=50)
    offset_up: float | None = setting(
        None, description="Distance of the block's lower edge (with racks: of the first row) from the surface's lower edge (eave), in metres; "
        "with racks on a flat roof from the roof's edge the modules face; none: from the margin. "
        "For a canopy on a fence or a facade: where it is fixed above the side's lower edge; none: at the fence's top, on a facade at the roof's edge out on the overhang. "
        "Below 0 modules lying flat on a roof slope stick out past the eave, at most by half a module.", level="basic", ge=-2, le=50
    )
    tilt: float = setting(
        0.0, description="Tilt of mounting racks in degrees, on a flat roof or on any roof slope; 0: the modules lie on the surface. "
        "On a fence or a facade above 0: the modules stick out from the side like a canopy, tilted this much from level.", level="basic", ge=0, le=60
    )
    rising: bool = setting(
        False, description="A canopy on a fence or a facade rises away from it, its modules facing back over it; off: it slopes down away from it, facing outwards.", level="basic"
    )
    facing: float = setting(
        0.0, description="With racks: the direction the modules face, in degrees clockwise from the object's front seen from above (90: towards its left, 180: towards its back).", level="basic", ge=-180, le=360
    )
    installed: int | None = setting(
        None, description="Year the modules were installed, for their ageing in the yield estimate; none: new (a planned array is always new).", level="basic", ge=1980, le=2100,
    )
    stack: int = setting(
        1, description="With racks: modules one above the other on each rack (e.g. 2 landscape modules per rack), together tilted as one.", level="basic", ge=1, le=4,
    )
    row_spacing: float | None = setting(
        None,
        description=(
            "Distance from one row to the next, in metres. With racks; none: the module's depth plus room for its shadow at a low sun. "
            "Lying flat; none: the module and its gap (more leaves a walkway between the rows). "
            "Rows standing back to back and facing opposite ways are two arrays with the same spacing."
        ),
        level="basic", ge=0.3, le=20,
    )
    column_gap: float | None = setting(
        None,
        description="Free gap between neighbouring modules in a row, in metres (e.g. room between racks); none: the gap.",
        level="basic", ge=0, le=20,
    )
    optimizers: dict[int, str] = setting(default_factory=dict, description="Per module (counted row by row from the lower left) the optimizer device on it; 'geplant-<number>' for one planned but not yet installed.")


class Labels(Strict):
    """The object's label in the scene."""

    show: bool = setting(True, description="Show a label with its values.", level="basic")
    side: Literal["auto", "left", "right"] = setting("auto", description="Column the label stands in on wide screens.")
    compact: bool = setting(False, description="Show it small: only its title and value in one line. A click on a label in the scene folds it too (remembered by the browser).")


class Shading(Strict):
    """How the object shades others, for yield calculations."""

    casts: bool = setting(True, description="It casts shadows on others.")
    transmittance: float | None = setting(
        None, description="Share of the light passing through (0 none, 1 all); none: by kind (trees by season, else 0).", ge=0, le=1
    )


class ObjectBase(Strict):
    """What every object has."""

    id: str = Field(min_length=1, max_length=40, description="Unique id within the scene.")
    name: str | None = setting(None, description="Name shown in labels.", level="basic", max_length=60)
    x: float = setting(0.0, description="Position of the centre along the plot's width, in metres (right positive).", level="basic", ge=-500, le=500)
    z: float = setting(0.0, description="Position of the centre along the plot's depth, in metres (towards the street positive).", level="basic", ge=-500, le=500)
    base: float = setting(0.0, description="Height of the ground under the object over the plot, in metres (slopes, raised areas).", ge=-20, le=50)
    rotation: float = setting(0.0, description="Clockwise turn seen from above, in degrees.", level="basic", ge=-360, le=360)
    labels: Labels = setting(default_factory=Labels, description="Its label.")
    shading: Shading = setting(default_factory=Shading, description="How it shades others.")
    entity: str | None = setting(
        None,
        description="A Home Assistant entity whose state its label shows (a sensor, a switch, a temperature …); an awning takes its extension from a cover entity.",
        level="basic", ui="entity", pattern=r"^[a-z0-9_]+\.[a-z0-9_]+$", max_length=255,
    )
    route: list[tuple[float, float]] = setting(
        default_factory=list,
        description=(
            "For an object with an energy line (PV, battery, inverter, grid, wallbox, consumer): points the line passes on its way, "
            "[x, z] on the plot in metres, in order from the object; empty: the short way with one bend."
        ),
        max_length=40,
    )
    port: tuple[float, float] | None = setting(
        None,
        description=(
            "Where energy lines leave or enter it, [x, z] in metres from its middle in its own frame (turns with it); "
            "none: the middle of the side facing the line."
        ),
    )
    entry: tuple[float, float] | None = setting(
        None,
        description=(
            "Where its own energy line reaches the object it goes to (the house, an inverter), [x, z] in metres from that "
            "object's middle in its frame; none: that object's connection point."
        ),
    )


class RoofPart(Strict):
    """Something on a roof slope: a dormer, a roof window or a chimney. It shades and takes room from modules."""

    type: Literal["dormer", "skylight", "chimney"] = setting("dormer", description="A dormer, a roof window (flush) or a chimney.", level="basic")
    surface: Surface = setting("roof_front", description="The roof slope (or flat top for a roof window or chimney) it sits on.", level="basic")
    offset: float = setting(0.0, description="Position of its centre along the slope (to the right seen from outside), in metres; 0 centred.", level="basic", ge=-50, le=50)
    offset_up: float = setting(1.0, description="Distance of its lower edge from the eave, along the slope, in metres.", level="basic", ge=0, le=30)
    width: float = setting(2.4, description="Width in metres.", level="basic", gt=0.2, le=30)
    height: float = setting(
        1.6, description="Dormer: height of its front wall; roof window: its length up the slope; chimney: height above the roof; in metres.", level="basic", gt=0.1, le=10
    )
    roof: Literal["shed", "gable", "flat"] = setting("shed", description="Dormer: its roof (shed rising to the main roof, gable, or flat).", level="basic")
    pitch: float = setting(12.0, description="Dormer: pitch of its own roof in degrees (shed: lower than the main roof).", ge=0, le=60)
    window: bool = setting(True, description="Dormer: a window in its front.")
    shutter: bool = setting(False, description="Roof window or a dormer's window: with a roller shutter; the light in the rooms can then be worked out with it lowered.", level="basic")
    color: str | None = setting(None, description="Colour; none: walls and roof of the building.", ui="color", pattern=COLOR)


GroundCover = Literal["lawn", "meadow", "soil", "bed", "bark", "gravel", "sand", "paving", "stone", "concrete", "asphalt", "wood", "water"]
GROUND_COVERS_TEXT = (
    "lawn, meadow, soil (bare earth), bed (planted), bark (mulch), gravel, sand, paving, stone (slabs), concrete, asphalt, wood (deck), water (pond, pool)"
)

OpeningShape = Literal["rectangle", "arch", "gable", "slant_left", "slant_right", "round", "polygon"]


def outline_area(points: list[tuple[float, float]]) -> float:
    """Area of a closed outline; below 0 when it runs the other way round."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, [*points[1:], *points[:1]], strict=True)) / 2


def _crosses_itself(points: list[tuple[float, float]]) -> bool:
    """Whether two edges of a closed outline that share no corner meet."""

    def side(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    edges = list(zip(points, [*points[1:], points[0]], strict=True))
    return any(
        side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0
        for index, (a, b) in enumerate(edges)
        for c, d in edges[index + 2 :]
    )


def _outlined(points: list[tuple[float, float]], info: ValidationInfo, least: float, near: float = 1e-6) -> list[tuple[float, float]]:
    """A closed outline with each corner once: one given again (the first at the end, as in GeoJSON) would be a wall of no length. Refused where it encloses less than told, but not when it is stored already."""
    corners = [point for point, after in zip(points, [*points[1:], *points[:1]], strict=True) if math.dist(point, after) > near]
    flaw = (
        "at least three corners are needed" if len(corners) < 3
        else "the outline crosses itself" if _crosses_itself(corners)
        else "the outline has no area" if abs(outline_area(corners)) < least
        else None
    )
    if flaw and info.context != STORED:
        raise ValueError(f"points: {flaw}")
    return points if flaw else corners


# An outline covering less of a window's width times height is a line
LEAST_SHARE = 0.001


class DoorGlass(Strict):
    """The glass in a door, a rectangle; what reaches past the door is cut off."""

    width: float = Field(description="Width of the glass in metres.", ge=0.05, le=20)
    height: float = Field(description="Height of the glass in metres.", ge=0.05, le=10)
    bottom: float = setting(0.05, description="Height of its lower edge over the door's lower edge in metres.", ge=0, le=10)
    offset: float = setting(
        0.0, description="How far its middle is from the door's middle in metres: to the right seen from outside, in an inner door towards the handle; to the other side negative.", ge=-10, le=10,
    )


class WellStairs(Strict):
    """Stairs from a well before a basement door up to the ground."""

    to: Literal["left", "right", "out"] = setting("right", description="Where they lead up to, seen from outside: along the wall to the left or right, or straight away from it.", level="basic")
    width: float | None = setting(None, description="Width of the stairs in metres; none: as wide as the well.", level="basic", ge=0.4, le=10)
    steps: int | None = setting(None, description="How many steps up to the ground; none: as many as make them about 18 cm high.", level="basic", ge=1, le=60)
    tread: float = setting(0.27, description="Depth of a step in metres.", level="basic", ge=0.1, le=2)


class LightWell(Strict):
    """The pit before a window or door that lies below the ground: a light well, a sunken courtyard, or the landing of outside stairs to a basement. Other openings standing in it share it."""

    width: float | None = setting(None, description="Clear width along the wall in metres; none: a little wider than the opening.", level="basic", ge=0.2, le=40)
    depth: float | None = setting(None, description="How far it reaches out from the wall in metres; none: 0.6 before windows, 1.2 before doors.", level="basic", ge=0.15, le=20)
    offset: float = setting(0.0, description="How far its middle is from the opening's in metres, to the right seen from outside.", level="basic", ge=-20, le=20)
    below: float | None = setting(None, description="How far its floor lies under the opening's lower edge in metres; none: 0.15 under windows, 0 at doors.", level="basic", ge=0, le=5)
    rim: float = setting(0.05, description="How far its walls stand out of the ground in metres.", level="basic", ge=0, le=2)
    shape: Literal["rectangle", "round", "slanted"] = setting("rectangle", description="Seen from above: rectangle, round (half an oval) or slanted (the outer corners cut off). With stairs always a rectangle.", level="basic")
    splay: float = setting(0.0, description="How much further out it reaches at the ground than at its floor, in metres: a wall leaning out lets more light in. Not with stairs.", level="basic", ge=0, le=10)
    splay_sides: float = setting(0.0, description="The same for its two sides, each by so many metres.", level="basic", ge=0, le=10)
    walls: Literal["concrete", "stone", "planted"] = setting("concrete", description="What its walls are: concrete, natural stone, or planted as a bank (with splay).", level="basic")
    floor: GroundCover = setting("concrete", description=f"What covers its floor: {GROUND_COVERS_TEXT}.", level="basic")
    cover: Literal["grating", "glass", "lid", "open"] | None = setting(None, description="What lies on it; none: a grating before windows, open before doors. With stairs always open.", level="basic")
    railing: float | None = setting(None, description="Height of a railing round it in metres, 0 without; none: 0.9 before doors, else without.", level="basic", ge=0, le=2)
    color: str | None = setting(None, description="Colour of its walls; none: by what they are.", level="basic", ui="color", pattern=COLOR)
    stairs: WellStairs | None = setting(None, description="Outside stairs from its floor up to the ground.", level="basic")


class Opening(Strict):
    """A window or door set by hand on a facade."""

    name: str | None = setting(None, description="What it is called in lists (e.g. Kitchen).", level="basic", max_length=60)
    facade: Side = setting("front", description="The facade it is in.", level="basic")
    type: Literal["window", "door", "french_door", "garage_door"] = setting("window", description="Window, door, glass door to a terrace, or garage door.", level="basic")
    floor: int = setting(0, description="Floor, 0 the ground floor, -1 the basement.", level="basic", ge=-1, le=20)
    offset: float = setting(0.0, description="Position of its centre along the facade (to the right seen from outside), in metres; 0 centred.", level="basic", ge=-100, le=100)
    width: float | None = setting(None, description="Width of the opening in the wall in metres, frame included; none: by type (window 1.2, door 1.0, glass door 1.8, garage door 2.5).", level="basic", gt=0.2, le=20)
    height: float | None = setting(None, description="Height of the opening in the wall in metres, frame included; none: by type (window 1.3, doors 2.1, garage door 2.2).", level="basic", gt=0.2, le=10)
    sill: float | None = setting(None, description="Height of its lower edge over the floor in metres; none: 0.9 for windows, 0 for doors.", level="basic", ge=0, le=8)
    shape: OpeningShape = setting(
        "rectangle",
        description="Outline within its width and height: rectangle; arch (rounded top); gable (pointed top, a triangle when rise is the full height); slant_left or slant_right (top falling to that side seen from outside, for roof slopes); round (circle or oval); polygon (the corners in points).",
        level="basic",
    )
    rise: float | None = setting(
        None, description="Arch, gable and slants: how much of the height the shaped top takes, in metres; none: half the width for an arch (at most the height), else a third of the height.",
        level="basic", gt=0, le=10,
    )
    points: list[tuple[float, float]] = setting(
        default_factory=list,
        description="Polygon: its corners in order as [across, up], shares from 0 to 1 of width and height, seen from outside from the lower left, each once; so it keeps its form when sized. They must enclose an area.",
        max_length=16,
    )
    reveal: float = setting(0.15, description="How deep the glass sits behind the wall's outside, in metres: a deep one takes light that comes in at an angle.", level="basic", ge=0, le=1)
    columns: int = setting(1, description="Panes side by side, divided by the frame.", level="basic", ge=1, le=12)
    rows: int = setting(1, description="Panes above each other.", level="basic", ge=1, le=8)
    shutter: bool = setting(False, description="Windows and glass doors: with a roller shutter; the light in the rooms can then be worked out with it lowered.", level="basic")
    glass: DoorGlass | None = setting(None, description="Front and garage doors: the glass in it, which lets light in; none: a closed door.", level="basic")
    well: LightWell | None = setting(
        None, description="The light well or outside stairs before it where it lies below the ground. None: in the basement a plain light well wherever the ground needs one, elsewhere none.", level="basic",
    )

    @model_validator(mode="after")
    def _outline(self, info: ValidationInfo) -> Opening:
        if any(not 0 <= value <= 1 for point in self.points for value in point):
            raise ValueError("points: shares of width and height between 0 and 1")
        if self.shape == "polygon":
            self.points = _outlined(self.points, info, LEAST_SHARE)
        return self


Place = tuple[Annotated[float, Field(ge=-200, le=200)], Annotated[float, Field(ge=-200, le=200)]]
# Corners of rooms nearer than this are one, as on the page (lib/site/rooms.js)
SAME_CORNER = 0.0045

# Sides of the rectangle stairs take inside a building (metres)
LEAST_STAIRS = 0.5
MOST_STAIRS = 20


class PlanRoom(Strict):
    """A room of a floor plan by its outline."""

    id: str = Field(pattern=r"^[a-z0-9_-]{1,40}$", description="Unique id within the floor (lower-case letters, digits, - and _).")
    name: str | None = setting(None, description="Name of the room (e.g. Kitchen).", level="basic", max_length=60)
    points: list[Place] = Field(
        min_length=3, max_length=64,
        description=(
            "Corners in order as [x, z] in metres in the building's frame (from its middle, x to the right, z to its front), each once: the first is not repeated at the end. "
            "Rooms share walls: the outline runs along the middle of the walls between rooms and along the outside of the outer walls, so all rooms of a floor together fill the building. "
            "Neighbours have the same corners along their wall; the page keeps corners to 5 mm."
        ),
    )
    undug: bool = setting(False, description="Only on floor -1, for a house with a basement under a part of it: no room here but ground.", level="basic")
    area: str | None = setting(
        None,
        description=(
            "The area of Home Assistant this room is (its area_id): the view into the house shows the area's temperature, humidity, lights, covers and open windows. Display only, nothing is switched."
        ),
        level="basic", min_length=1, max_length=255,
    )
    entities: list[Annotated[str, Field(pattern=r"^[a-z0-9_]+\.[a-z0-9_]+$", max_length=255)]] = setting(
        default_factory=list, description="Entities of Home Assistant this room shows, too; a thermometer, light, cover or window here stands for all of its kind from the area.", level="basic", max_length=20,
    )

    @model_validator(mode="after")
    def _outline(self, info: ValidationInfo) -> PlanRoom:
        self.points = _outlined(self.points, info, 0.05, SAME_CORNER)
        # All run the same way round, so neighbours meet along their shared walls
        if outline_area(self.points) < 0:
            self.points.reverse()
        return self


class PlanDoor(Strict):
    """A door or an open passage in a wall between two rooms (doors to the outside are openings)."""

    at: Place = Field(description="Its middle on the wall, as [x, z] in metres in the building's frame.")
    type: Literal["door", "glass", "open"] = setting("door", description="A door, a glass door (light passes) or an open passage without a door.", level="basic")
    width: float = setting(0.9, description="Width in metres.", level="basic", ge=0.4, le=12)
    height: float = setting(2.05, description="Height in metres.", ge=1, le=6)
    swing: int = setting(
        0,
        description=(
            "Which way it opens: 0 and 1 towards the front, 2 and 3 towards the back; in a wall along the depth 0 and 1 towards the left, 2 and 3 towards the right. "
            "With 0 and 2 it is hinged at its left end, in a wall along the depth at its back end; with 1 and 3 at the other end."
        ),
        ge=0, le=3,
    )
    glass: DoorGlass | None = setting(None, description="Glass doors: the glass in it, the rest is closed; none: glass all over.", level="basic")


class PlanWall(Strict):
    """A wall between rooms that is not as thick as the others."""

    at: Place = Field(description="A place on the wall between its ends, clear of the walls that meet it, as [x, z] in metres in the building's frame.")
    thickness: float = Field(description="Its thickness in metres. It counts for the whole wall as far as it goes straight on.", ge=0.03, le=0.6)


class PlanStairs(Strict):
    """Stairs inside a building, from the floor they are kept with up to the next one: a rectangle with a form and the way up."""

    corners: list[Place] = Field(
        min_length=2, max_length=2,
        description="Two opposite corners of the rectangle they take, as [x, z] in metres in the building's frame. A storey of 2.8 m needs about 1.0 x 4.2 m straight, 2.7 x 2.7 quarter, 2.1 x 2.3 half with winders, 2.1 x 3.0 half with a landing, 1.9 x 1.9 spiral.",
    )
    form: Literal["straight", "quarter", "half", "spiral"] = setting(
        "straight", description="One flight; two that turn a corner (quarter, an L) or turn back (half, a U); or round a post (spiral).", level="basic",
    )
    up: Side = setting("back", description="The way the first flight leads up: the lowest step is at the opposite edge of the rectangle.", level="basic")
    turns: Literal["right", "left"] = setting("right", description="Which way they turn for someone going up. Turning right, the first flight lies at the left of the rectangle.", level="basic")
    bend: Literal["winders", "landing"] = setting("winders", description="In the corners of quarter and half: angled steps or a landing.", level="basic")
    flight: float | None = setting(None, description="Quarter and half: width of one flight in metres; none: 1.0, or what fits.", level="basic", ge=0.5, le=4)
    risers: int | None = setting(None, description="Number of risers as building plans give it (16 in 16 x 17.5/28), one more than the steps; none: about 17.5 cm each.", level="basic", ge=2, le=60)

    @model_validator(mode="after")
    def _rectangle(self) -> PlanStairs:
        (x0, z0), (x1, z1) = self.corners
        self.corners = [(min(x0, x1), min(z0, z1)), (max(x0, x1), max(z0, z1))]
        if not all(LEAST_STAIRS - 1e-6 <= abs(size) <= MOST_STAIRS + 1e-6 for size in (x1 - x0, z1 - z0)):
            raise ValueError(f"corners: each side of the rectangle {LEAST_STAIRS} to {MOST_STAIRS} m")
        return self


class FloorPlan(Strict):
    """The rooms of one floor of a building, and the stairs that start there."""

    floor: int = setting(0, description="Floor, 0 the ground floor, -1 the basement, the one after the last full floor the attic. A plan for a floor the building does not have is kept, but not shown.", ge=-1, le=20)
    rooms: list[PlanRoom] = setting(default_factory=list, description="The rooms; none: not divided yet.", max_length=60)
    doors: list[PlanDoor] = setting(default_factory=list, description="Doors and passages between the rooms.", max_length=120)
    stairs: list[PlanStairs] = setting(
        default_factory=list, description="The stairs from this floor up to the next one, each only here: the floor above gets its opening from them.", max_length=10,
    )
    walls: list[PlanWall] = setting(default_factory=list, description="Walls between rooms with a thickness of their own; all others are as thick as the building's inner_wall.", max_length=120)
    unwalled: list[Place] = setting(
        default_factory=list,
        description=(
            "Where two rooms go over into each other without a wall, such as an open kitchen: for each such stretch, from one wall that meets it to the next, "
            "a place on it as [x, z] in metres in the building's frame."
        ),
        max_length=120,
    )

    @model_validator(mode="after")
    def _rooms_differ(self) -> FloorPlan:
        if len({room.id for room in self.rooms}) != len(self.rooms):
            raise ValueError("rooms: every id only once")
        if self.floor >= 0 and any(room.undug for room in self.rooms):
            raise ValueError("rooms: undug only on floor -1")
        return self


class Basement(Strict):
    """The storey under a building's ground floor, as large as that with its wings; its rooms and stairs are in the building's plans, on floor -1."""

    height: float = setting(2.5, description="Height from its floor up to the ground floor, in metres.", level="basic", ge=1.8, le=6)
    outer_wall: float | None = setting(None, description="Thickness of its outer walls in metres; none: as those above.", ge=0.05, le=1.2)


class Attic(Strict):
    """The space under a building's pitched roof as a floor to live in; its rooms are in the building's plans, on the floor after the last full one. Wings have none."""

    knee: float = setting(
        0.0,
        description="Height of the outer walls above its floor before the roof begins, in metres. Comes on top of the floors; with wall_height it is part of that.",
        level="basic", ge=0, le=3,
    )
    ceiling: float | None = setting(None, description="Height of a level ceiling in it above its floor, in metres; none: open up to the ridge.", level="basic", ge=1.8, le=6)


class Wing(Strict):
    """A wing built onto one side of a building: its own walls, roof and PV, facing away from the main building."""

    name: str | None = setting(None, description="Name shown in its label.", level="basic", max_length=60)
    side: Side = setting("right", description="The side of the building it is built onto; its front faces away from it.", level="basic")
    offset: float = setting(0.0, description="Shift along that side (to the right seen from outside), in metres; 0 centred.", level="basic", ge=-100, le=100)
    width: float = setting(5.0, description="Its width along the side it is built onto, in metres.", level="basic", gt=1, le=100)
    depth: float = setting(4.0, description="How far it reaches out from the building, in metres.", level="basic", gt=0.5, le=100)
    floors: int | None = setting(1, description="Full floors; none: as the building.", level="basic", ge=1, le=20)
    wall_color: str | None = setting(None, description="Colour of the walls; none: as the building.", ui="color", pattern=COLOR)
    roof: Roof = setting(
        default_factory=lambda: Roof(ridge="depth"),
        description="Its roof; a ridge along its depth meets the building's roof at right angles (L or T shape).",
    )
    pv: list[PvArray] = setting(default_factory=list, description="PV arrays on its surfaces (its back facade is built onto the building).", level="basic")
    openings: list[Opening] = setting(
        default_factory=list, description="Windows and doors placed by hand on its facades (not the back, which is built onto the building).", level="basic", max_length=300
    )
    blank: list[Side] = setting(default_factory=list, description="Its facades that stay without windows.", max_length=4)
    outer_walls: dict[Literal["front", "left", "right"], OuterWall] = setting(
        default_factory=dict, description="Thickness of single outer walls of the wing in metres, by facade; the others have the building's outer_wall."
    )

    @model_validator(mode="after")
    def _surfaces_exist(self) -> Wing:
        for index, opening in enumerate(self.openings):
            if opening.facade == "back":
                raise ValueError(f"openings[{index}]: a wing's back is built onto the building")
        allowed = _pv_surfaces(self.roof.shape, self.roof.ridge) - {"facade_back"}
        for index, array in enumerate(self.pv):
            if array.surface not in allowed:
                raise ValueError(f"pv[{index}]: no surface {array.surface} here; possible: {', '.join(sorted(allowed))}")
        return self


def _check_roof_parts(roof: Roof, parts: list[RoofPart]) -> None:
    slopes = _pv_surfaces(roof.shape, roof.ridge) - {"facade_front", "facade_back", "facade_left", "facade_right"}
    for index, part in enumerate(parts):
        if part.surface not in slopes:
            raise ValueError(f"roof_parts[{index}]: no roof surface {part.surface} here; possible: {', '.join(sorted(slopes))}")
        if part.type == "dormer" and part.surface == "roof_top":
            raise ValueError(f"roof_parts[{index}]: a dormer needs a sloped roof")


def _pv_surfaces(shape: RoofShape, ridge: str) -> set[str]:
    """Surfaces a building or garage can carry PV on with its roof."""
    facades = {"facade_front", "facade_back", "facade_left", "facade_right"}
    slopes = {
        "gable": {"roof_front", "roof_back"} if ridge == "width" else {"roof_left", "roof_right"},
        "hip": {"roof_front", "roof_back", "roof_left", "roof_right"},
        "shed": {"roof_front"},
        "flat": {"roof_top"},
    }[shape]
    return slopes | facades


class WithPv(ObjectBase):
    """An object that can carry PV on its roof or facades."""

    pv: list[PvArray] = setting(default_factory=list, description="PV arrays on its surfaces.", level="basic")

    def roof_shape(self) -> Roof:
        """The roof the slopes of its PV lie on."""
        raise NotImplementedError

    def pv_surfaces(self) -> set[str]:
        """Surfaces it can carry PV on."""
        roof = self.roof_shape()
        return _pv_surfaces(roof.shape, roof.ridge)

    @model_validator(mode="after")
    def _surfaces_exist(self) -> WithPv:
        allowed = self.pv_surfaces()
        for index, array in enumerate(self.pv):
            if array.surface not in allowed:
                raise ValueError(f"pv[{index}]: no surface {array.surface} here; possible: {', '.join(sorted(allowed))}")
        return self


# Said at every size the rooms depend on
ROOMS_STAY = "Rooms in plans do not move by themselves when this is changed (only the page's editor moves them): move their corners too, so that they fill the floor again."


class Building(WithPv):
    """A house or other building: walls, floors, a roof, PV."""

    kind: Literal["building"] = "building"
    width: float = setting(10.0, description=f"Outer width of the walls in metres. {ROOMS_STAY}", level="basic", gt=1, le=200)
    depth: float = setting(8.0, description=f"Outer depth of the walls in metres. {ROOMS_STAY}", level="basic", gt=1, le=200)
    floors: int = setting(2, description="Full floors under the roof.", level="basic", ge=1, le=20)
    floor_height: float = setting(2.8, description="Height of one floor in metres (all floors alike, unless wall_height or floor_heights say otherwise).", level="basic", ge=2, le=6)
    wall_height: float | None = setting(
        None,
        description="Height of the walls from the ground to the eaves (where the roof begins; on a flat roof its surface), plinth included, in metres. Spread evenly over the floors; none: plinth plus floors times floor height.",
        level="basic", ge=1.5, le=150,
    )
    floor_heights: list[float] = setting(
        default_factory=list,
        description="Height of each floor from the bottom, in metres, where they differ; as many as floors. Takes the place of floor_height and wall_height.",
        max_length=20,
    )
    basement: Basement | None = setting(None, description="Its basement; none: it has none. What of it is not dug out are rooms with undug in the plan of floor -1.", level="basic")
    attic: Attic | None = setting(None, description="Its attic as a floor to live in; none: nobody lives under the roof. Not under a flat roof.", level="basic")
    plinth: float = setting(0.3, description="Height of the base under the ground floor in metres.", ge=0, le=3)
    wall_color: str = setting("#b48c64", description="Colour of the walls.", level="basic", ui="color", pattern=COLOR)
    wall_material: WallMaterial = setting("plaster", description="Surface of the walls: plaster, brick, wood or concrete.", level="basic")
    roof: Roof = setting(default_factory=Roof, description="Its roof.")
    windows: Literal["auto", "none"] = setting(
        "auto",
        description=(
            "auto: windows spread over the facades that have neither openings set by hand nor modules lying flat on the wall (those of wings too), and a door in the front; "
            "modules standing out from a wall as a canopy (tilt above 0) leave it its windows. none: only that door and what is set by hand."
        ),
    )
    blank: list[Side] = setting(default_factory=list, description="Facades that stay without windows and door, whatever windows says (e.g. the wall to a neighbour).", max_length=4)
    chimney: bool = setting(True, description="A chimney in a standard place; for one placed by hand use roof_parts.")
    hub: bool = setting(False, description="Energy lines meet here (the house connection).", level="basic")
    roof_parts: list[RoofPart] = setting(
        default_factory=list, description="Dormers, roof windows and chimneys placed on the roof slopes; no modules lie where they are.", level="basic", max_length=30
    )
    openings: list[Opening] = setting(default_factory=list, description="Windows and doors placed by hand on the facades.", level="basic", max_length=300)
    plans: list[FloorPlan] = setting(
        default_factory=list,
        description=(
            "Floor plans: the rooms of each floor, those in wings included (floor -1: the basement; the one after the last full floor, so 2 in a house with floors 0 and 1: the attic, without wings); together they fill the floor. Also the stairs between the floors. A floor without one is not divided into rooms. "
            "Rooms do not move by themselves when width, depth or wings are changed (only the page's editor moves them): move their corners too."
        ),
        max_length=22,
    )
    outer_wall: float = setting(
        0.36, description="Thickness of the outer walls in metres. A room's outline runs along their outside, so inside it is smaller by this at every outer wall.", ge=0.05, le=1.2
    )
    outer_walls: dict[Side, OuterWall] = setting(
        default_factory=dict,
        description="Thickness of single outer walls in metres, by facade, where it differs from outer_wall: a wall against a neighbour's house mostly has no insulation and is thinner.",
    )
    inner_wall: float = setting(
        0.12, description="Thickness of the walls between rooms in metres. A room's outline runs along their middle, so inside it is smaller by half of this at every such wall.", ge=0.03, le=0.6
    )
    wings: list[Wing] = setting(
        default_factory=list,
        description=(
            "Wings built onto a side (L- or T-shaped houses, annexes), moving with the building. Their rooms are in the building's plans, on every floor the wing reaches. "
            f"{ROOMS_STAY}"
        ),
        level="basic", max_length=8,
    )

    def roof_shape(self) -> Roof:
        return self.roof

    @model_validator(mode="after")
    def _parts_fit(self) -> Building:
        _check_roof_parts(self.roof, self.roof_parts)
        if len({plan.floor for plan in self.plans}) != len(self.plans):
            raise ValueError("plans: one plan for each floor")
        if self.floor_heights and len(self.floor_heights) != self.floors:
            raise ValueError(f"floor_heights: {len(self.floor_heights)} heights for {self.floors} floors")
        if any(not 1.5 <= height <= 10 for height in self.floor_heights):
            raise ValueError("floor_heights: each between 1.5 and 10 metres")
        if self.wall_height is not None and self.wall_height <= self.plinth + self.knee() + self.floors * 1.5:
            raise ValueError(f"wall_height: too low for {self.floors} floors on a plinth of {self.plinth} m")
        return self

    def has_attic(self) -> bool:
        return self.attic is not None and self.roof.shape != "flat"

    def knee(self) -> float:
        """How far the outer walls go on above the attic's floor."""
        return self.attic.knee if self.attic is not None and self.has_attic() else 0.0

    def storeys(self) -> list[float]:
        """Height of each floor from the bottom, in metres, as drawn (lib/site/build.js storeys)."""
        if self.floor_heights:
            return list(self.floor_heights)
        if self.wall_height is not None:
            return [(self.wall_height - self.plinth - self.knee()) / self.floors] * self.floors
        return [self.floor_height] * self.floors


class Garage(WithPv):
    """A garage with doors."""

    kind: Literal["garage"] = "garage"
    width: float = setting(6.5, description="Outer width in metres.", level="basic", gt=1, le=100)
    depth: float = setting(6.5, description="Outer depth in metres.", level="basic", gt=1, le=100)
    height: float = setting(2.9, description="Height of the walls in metres.", ge=2, le=8)
    doors: int = setting(1, description="Doors at the front.", level="basic", ge=1, le=4)
    wall_color: str = setting("#9a7a5c", description="Colour of the walls.", level="basic", ui="color", pattern=COLOR)
    wall_material: WallMaterial = setting("plaster", description="Surface of the walls: plaster, brick, wood or concrete.", level="basic")
    roof: Roof = setting(default_factory=lambda: Roof(shape="flat", pitch_front=0, material="bitumen"), description="Its roof.")

    def roof_shape(self) -> Roof:
        return self.roof


class Carport(WithPv):
    """A carport: posts and a roof sloping to the front."""

    kind: Literal["carport"] = "carport"
    width: float = setting(6.0, description="Width of the roof in metres.", level="basic", gt=1, le=100)
    depth: float = setting(5.5, description="Depth of the roof in metres.", level="basic", gt=1, le=100)
    height: float = setting(2.6, description="Height of the roof's lower edge in metres.", level="basic", ge=1.8, le=8)
    pitch: float = setting(5.0, description="Pitch of the roof in degrees, rising to the back.", level="basic", ge=0, le=45)
    color: str = setting("#6b5440", description="Colour of the posts and beams.", level="basic", ui="color", pattern=COLOR)
    roof_color: str = setting("#55595f", description="Colour of the roofing.", ui="color", pattern=COLOR)
    stands: Literal["auto", "yes", "no"] = setting(
        "auto",
        description="Whether the carport or terrace roof is already built: yes, no (planned like its modules), or auto: planned while all its PV arrays are planned. The light on windows and in rooms is worked out without and with what is planned.",
        level="basic",
    )

    def roof_shape(self) -> Roof:
        return Roof(shape="shed", pitch_front=self.pitch)

    def pv_surfaces(self) -> set[str]:
        return {"roof_front"}


class Tree(ObjectBase):
    """A tree: its trunk and crown in real sizes, which decide its shadow in the morning and evening."""

    kind: Literal["tree"] = "tree"
    type: Literal["deciduous", "conifer"] = setting("deciduous", description="Deciduous (bare in winter) or conifer.", level="basic")
    height: float = setting(8.0, description="Total height in metres.", level="basic", gt=0.5, le=60)
    crown_diameter: float = setting(4.0, description="Diameter of the crown in metres.", level="basic", gt=0.3, le=40)
    crown_base: float = setting(2.0, description="Height where the crown begins (where the branches start), in metres.", ge=0, le=40)
    crown_shape: Literal["oval", "round", "cone", "column"] = setting(
        "oval",
        description="Shape of a deciduous tree's crown: oval (filling the height above the crown base), round (about as high as wide, at the top), cone (wide at the bottom, pointed) or column (narrow and upright, set its width small). Conifers are drawn as cones.",
        level="basic",
    )
    branches: int = setting(5, description="How many main branches leave the trunk where the crown begins; they show in winter.", ge=2, le=12)
    branch_spread: float = setting(40.0, description="How far the branches lean out from upright, in degrees.", ge=10, le=80)
    transmittance_leaf_on: float = setting(0.15, description="Light passing through the crown with leaves (0 to 1).", ge=0, le=1)
    transmittance_leaf_off: float = setting(0.6, description="Light passing through a deciduous crown without leaves (0 to 1).", ge=0, le=1)


class Fence(WithPv):
    """A fence, wall or hedge anywhere on the plot; as a PV fence it carries modules on its sides."""

    kind: Literal["fence"] = "fence"
    style: FenceStyle = setting("wood", description=f"Its kind: {FENCE_STYLES_TEXT}.", level="basic")
    width: float = setting(6.0, description="Its length in metres.", level="basic", gt=0.2, le=500)
    depth: float = setting(0.1, description="Its thickness in metres.", gt=0.02, le=3)
    height: float = setting(1.6, description="Its height in metres.", level="basic", gt=0.1, le=6)
    color: str = setting("#7a5c40", description="Its colour (posts and boards, wall, or the plants' green).", level="basic", ui="color", pattern=COLOR)

    def roof_shape(self) -> Roof:
        return Roof(shape="flat")

    def pv_surfaces(self) -> set[str]:
        return {"facade_front", "facade_back"}


class Obstacle(ObjectBase):
    """Something that casts shade without its own role: a neighbour's house, a wall, a hedge block, a pole."""

    kind: Literal["obstacle"] = "obstacle"
    shape: Literal["box", "cylinder", "house"] = setting("box", description="A box, a cylinder, or a simple house with a gable roof.", level="basic")
    width: float = setting(4.0, description="Width (diameter for a cylinder) in metres.", level="basic", gt=0.1, le=200)
    depth: float = setting(4.0, description="Depth in metres.", level="basic", gt=0.1, le=200)
    height: float = setting(3.0, description="Height (of the walls for a house) in metres.", level="basic", gt=0.1, le=200)
    color: str = setting("#8a8f96", description="Its colour.", level="basic", ui="color", pattern=COLOR)


class Battery(ObjectBase):
    """A home battery."""

    kind: Literal["battery"] = "battery"
    width: float = setting(0.8, description="Width in metres.", gt=0.1, le=10)
    depth: float = setting(0.5, description="Depth in metres.", gt=0.1, le=10)
    device: str | None = setting(None, description="The battery shown (Sunflow device id).", level="basic", ui="device:battery")


class Wallbox(ObjectBase):
    """A wallbox with the car parked in front of it while plugged in."""

    kind: Literal["wallbox"] = "wallbox"
    width: float = setting(0.5, description="Width in metres.", gt=0.1, le=5)
    depth: float = setting(0.3, description="Depth in metres.", gt=0.1, le=5)
    device: str | None = setting(None, description="The wallbox shown (Sunflow device id).", level="basic", ui="device:vehicle")
    car_color: str = setting("#8a96a8", description="Colour of the car.", level="basic", ui="color", pattern=COLOR)


class GridConnection(ObjectBase):
    """Where the grid comes in (meter pillar)."""

    kind: Literal["grid"] = "grid"
    width: float = setting(0.5, description="Width in metres.", gt=0.1, le=5)
    depth: float = setting(0.35, description="Depth in metres.", gt=0.1, le=5)


class Balcony(ObjectBase):
    """A balcony on a facade: its floor slab at a height, held by posts or jutting out, with a railing on its three open sides.

    Its back edge (towards -z in its own frame) lies on the wall; it reaches out by its depth.
    """

    kind: Literal["balcony"] = "balcony"
    width: float = setting(3.0, description="Width along the wall in metres.", level="basic", gt=0.5, le=30)
    depth: float = setting(1.5, description="How far it reaches out from the wall in metres.", level="basic", gt=0.3, le=6)
    height: float = setting(2.8, description="Height of its floor above the ground in metres.", level="basic", ge=0.2, le=60)
    thickness: float = setting(0.2, description="Thickness of the floor slab in metres.", gt=0.05, le=1)
    support: Literal["cantilever", "posts"] = setting("cantilever", description="Jutting out from the wall (cantilever) or on posts at its front corners.", level="basic")
    railing: Literal["bars", "glass", "perforated", "wall", "none"] = setting(
        "bars", description="Its railing: bars, glass panes, perforated sheet, a low wall, or none.", level="basic",
    )
    railing_height: float = setting(1.0, description="Height of the railing above the floor in metres.", ge=0.3, le=2)
    color: str = setting("#d9d6d0", description="Colour of the slab, posts and railing.", level="basic", ui="color", pattern=COLOR)


class AwningControl(Strict):
    """Sunflow moving the awning by the sun, wind and rain: off, as a dry run that only tells what it would do, or on."""

    mode: Literal["off", "dry_run", "on"] = setting(
        "off",
        description="off: Sunflow leaves the awning alone. dry_run: it decides and tells what it would do, without moving it. on: it moves it through its cover entity (only while Sunflow controls at all).",
        level="basic",
    )
    weather: str | None = setting(
        None,
        description="A Home Assistant weather entity for sunshine, rain, wind and temperature; none: the one Sunflow uses for planning.",
        level="basic", ui="entity:weather", pattern=r"^weather\.[a-z0-9_]+$", max_length=255,
    )
    wind_sensor: str | None = setting(
        None,
        description="A sensor of the wind speed at the house (km/h, m/s or mph by its unit); none: the weather entity's wind and gusts.",
        level="basic", ui="entity:sensor", pattern=r"^sensor\.[a-z0-9_]+$", max_length=255,
    )
    rain_sensor: str | None = setting(
        None,
        description="A rain sensor: a binary sensor (on: rain) or a sensor of the rain rate (above 0: rain); none: the weather entity's condition.",
        level="basic", ui="entity", pattern=r"^(binary_sensor|sensor)\.[a-z0-9_]+$", max_length=255,
    )
    wind_max_kmh: float = setting(30.0, description="Rolled in at this wind speed or gust and above, in km/h.", level="basic", ge=5, le=120)
    wind_calm_minutes: int = setting(20, description="Minutes without wind above the limit before it goes out again.", ge=5, le=240)
    sun_elevation: float = setting(10.0, description="The sun at least this high (degrees) for it to go out.", ge=0, le=60)
    sun_angle: float = setting(
        75.0, description="The sun at most this many degrees to the side of the direction the awning faces for it to go out.", ge=10, le=90,
    )
    temperature_min: float | None = setting(
        None, description="Out only from this outside temperature on (°C, the weather entity's); none: whatever the temperature.", ge=-20, le=45,
    )
    out_position: int = setting(100, description="How far out it goes by the sun, as the cover's position (100 fully out).", level="basic", ge=10, le=100)
    manual_hours: float = setting(
        4.0, description="Moved by hand: Sunflow leaves it for this many hours (wind and rain still roll it in).", ge=0.5, le=24,
    )


class Awning(ObjectBase):
    """An awning on a wall or a balcony: fabric on folding arms without posts, falling to the front.

    Its back edge (towards -z in its own frame) is fixed on the wall at its height; it reaches out
    by its depth times how far it is extended.
    """

    kind: Literal["awning"] = "awning"
    width: float = setting(4.0, description="Width in metres.", level="basic", gt=0.5, le=12)
    depth: float = setting(3.0, description="Length of the fabric when fully out (its projection), in metres.", level="basic", gt=0.3, le=6)
    height: float = setting(2.6, description="Height where it is fixed on the wall, in metres.", level="basic", ge=1, le=60)
    tilt: float = setting(15.0, description="How steeply the fabric falls from the wall, in degrees.", level="basic", ge=0, le=60)
    extension: float = setting(1.0, description="How far it is out: 0 rolled in, 1 fully out.", level="basic", ui="slider", ge=0, le=1)
    color: str = setting("#c8553d", description="Colour of the fabric.", level="basic", ui="color", pattern=COLOR)
    stripes: bool = setting(True, description="Fabric in stripes of its colour and white.")
    entity: str | None = setting(
        None,
        description="A Home Assistant cover entity of the awning: the scene shows it out as far as the cover's position (100 fully out), its label the state.",
        level="basic", ui="entity:cover", pattern=r"^[a-z0-9_]+\.[a-z0-9_]+$", max_length=255,
    )
    control: AwningControl = setting(
        default_factory=AwningControl,
        description="Sunflow moving the awning by sun, wind and rain through its cover entity: off by default, a dry run first.",
    )


class Inverter(ObjectBase):
    """An inverter: the PV arrays of its forecast planes and a battery of the same device send their energy through it."""

    kind: Literal["inverter"] = "inverter"
    width: float = setting(0.45, description="Width in metres.", gt=0.1, le=5)
    depth: float = setting(0.2, description="Depth in metres.", gt=0.05, le=5)
    height: float = setting(0.6, description="Height of the case in metres.", gt=0.1, le=3)
    mount: float = setting(1.0, description="Height of the case's lower edge above the ground in metres (0: standing on it).", level="basic", ge=0, le=10)
    device: str | None = setting(None, description="The inverter shown (Sunflow device id).", level="basic", ui="device:inverter")
    ac_power_kw: float | None = setting(
        None,
        description="Most AC power it delivers, in kW (its rated output). The yield estimate cuts the PV arrays of its forecast planes there (clipping); none: no limit.",
        level="basic", gt=0, le=200,
    )


class Consumer(ObjectBase):
    """A consumer shown by its power (hot water tank, e-bike charger …)."""

    kind: Literal["consumer"] = "consumer"
    width: float = setting(0.8, description="Width in metres.", gt=0.1, le=20)
    depth: float = setting(0.8, description="Depth in metres.", gt=0.1, le=20)
    device: str | None = setting(None, description="The consumer shown (Sunflow device id).", level="basic", ui="device:consumer")
    figure: Literal["box", "tank", "heat_pump"] = setting("box", description="Its shape: a box, a tank (hot water), or a heat pump's outdoor unit with its fan.", level="basic")


# Share of the light the ground throws back (for the rear side of bifacial modules and for facades); typical values
ALBEDO: dict[str, float] = {
    "lawn": 0.23, "meadow": 0.2, "soil": 0.15, "bed": 0.15, "bark": 0.12, "gravel": 0.25, "sand": 0.35, "paving": 0.25,
    "stone": 0.3, "concrete": 0.3, "asphalt": 0.1, "wood": 0.2, "water": 0.07,
}
SNOW_ALBEDO = 0.8


class Path(ObjectBase):
    """A path or an area of ground: its cover, and where wanted its own height and slope (a terrace level, a bank, a hollow)."""

    kind: Literal["path"] = "path"
    shape: Literal["rectangle", "ellipse", "polygon", "line"] = setting(
        "rectangle",
        description="A rectangle or an ellipse of width by depth, a polygon through its points, or a line: a path of its width along its points.",
        level="basic",
    )
    width: float = setting(2.0, description="Width in metres (of the path itself for a line; unused for a polygon).", level="basic", gt=0.1, le=200)
    depth: float = setting(6.0, description="Depth in metres (unused for a polygon or line).", level="basic", gt=0.1, le=200)
    material: GroundCover = setting(
        "paving", description=f"Its cover: {GROUND_COVERS_TEXT}. Also how much light it reflects.", level="basic"
    )
    points: list[tuple[float, float]] = setting(
        default_factory=list,
        description="For a polygon its corners in order, for a line the points it runs along: [x, z] in the object's own frame (metres from its centre).",
        max_length=40,
    )
    height: float = setting(
        0.0,
        description="How far its surface lies above the ground around it, measured at its centre, in metres (negative: a hollow, which must lie within the plot); 0 flush.",
        level="basic", ge=-5, le=10,
    )
    slope: float | None = setting(
        None,
        description="Its own slope in percent, falling towards its direction; none: it lies as the ground below it does.",
        level="basic", ge=0, le=100,
    )
    direction: float = setting(
        0.0,
        description="Where its own slope falls towards, in degrees clockwise seen from above: 0 the front (street), 90 the left seen from the street, 180 the back, 270 the right.",
        level="basic", ge=0, lt=360,
    )
    edge: Literal["none", "embankment", "stone", "concrete", "gabion", "wood"] = setting(
        "none",
        description="What holds a raised or sunken area at its sides: nothing (a plain step), an embankment sloping to the ground, or a retaining wall of stone, concrete, gabions or wood.",
        level="basic",
    )

    @model_validator(mode="before")
    @classmethod
    def _points_made_a_line(cls, data: Any) -> Any:
        """Before polygons there were only paths along points."""
        if isinstance(data, dict) and data.get("points") and "shape" not in data:
            return {**data, "shape": "line"}
        return data

    @model_validator(mode="after")
    def _points_fit_the_shape(self) -> Path:
        needed = {"polygon": 3, "line": 2}.get(self.shape, 0)
        if len(self.points) < needed:
            raise ValueError(f"points: a {self.shape} needs at least {needed}")
        return self

    def shapes_ground(self) -> bool:
        """Whether it changes the ground's height or slope instead of only covering it."""
        return self.shape != "line" and (self.height != 0 or self.slope is not None)

    def holds(self, x: float, z: float) -> bool:
        """Whether a place of the plot lies on it (not for lines)."""
        if self.shape == "line":
            return False
        turn = math.radians(self.rotation)
        dx, dz = x - self.x, z - self.z
        # Into its own frame: its centre, turned back
        lx, lz = dx * math.cos(turn) + dz * math.sin(turn), -dx * math.sin(turn) + dz * math.cos(turn)
        if self.shape == "rectangle":
            return abs(lx) <= self.width / 2 and abs(lz) <= self.depth / 2
        if self.shape == "ellipse":
            return (2 * lx / self.width) ** 2 + (2 * lz / self.depth) ** 2 <= 1
        inside = False
        for index, (ax, az) in enumerate(self.points):
            bx, bz = self.points[index - 1]
            if (az > lz) != (bz > lz) and lx < (bx - ax) * (lz - az) / (bz - az) + ax:
                inside = not inside
        return inside


class Street(ObjectBase):
    """A street beside the plot, with sidewalks and markings; x runs along it."""

    kind: Literal["street"] = "street"
    width: float = setting(34.0, description="Its length in metres.", level="basic", gt=1, le=500)
    depth: float = setting(6.0, description="Width of the carriageway in metres.", level="basic", gt=1, le=40)
    surface: Literal["asphalt", "paving", "gravel"] = setting("asphalt", description="Its surface.", level="basic")
    sidewalks: Literal["none", "back", "front", "both"] = setting(
        "back", description="Sidewalks: none, at its back (towards the plot when the street lies in front of it), at its front, or both.", level="basic"
    )
    sidewalk_width: float = setting(1.5, description="Width of a sidewalk in metres.", ge=0.5, le=6)
    markings: Literal["none", "dashed", "solid"] = setting("dashed", description="The centre line.", level="basic")


class Stairs(ObjectBase):
    """Steps or a ramp from one level of the ground to another: between the ground at its front end and at its back end."""

    kind: Literal["stairs"] = "stairs"
    form: Literal["steps", "ramp"] = setting("steps", description="Steps or a ramp.", level="basic")
    width: float = setting(1.2, description="Width in metres.", level="basic", gt=0.3, le=30)
    depth: float = setting(2.0, description="Its length on the ground from its front end to its back end, in metres.", level="basic", gt=0.3, le=60)
    rise: float | None = setting(
        None,
        description="How far its back end lies above its front end, in metres (negative: below); none: as the ground does at both ends, so it joins two levels by itself.",
        level="basic", ge=-10, le=10,
    )
    material: Literal["stone", "concrete", "wood", "paving", "gravel"] = setting("stone", description="What it is made of.", level="basic")
    railing: Literal["none", "left", "right", "both"] = setting("none", description="Handrails at its sides, seen from its front.", level="basic")


SiteObject = Annotated[
    Building | Garage | Carport | Balcony | Awning | Fence | Tree | Obstacle | Battery | Wallbox | GridConnection | Inverter | Consumer | Path | Street | Stairs,
    Field(discriminator="kind"),
]


class Border(Strict):
    """What runs along one side of the plot."""

    style: Literal["none"] | FenceStyle = setting("hedge", description=f"Nothing or a kind of fence: {FENCE_STYLES_TEXT}. A PV fence with modules is a fence object of its own.", level="basic")
    height: float = setting(0.8, description="Its height in metres.", ge=0.1, le=5)


class Borders(Strict):
    """The plot's sides; the front faces the street."""

    front: Border = setting(default_factory=lambda: Border(style="none"), description="Towards the street.")
    back: Border = setting(default_factory=Border, description="At the back.")
    left: Border = setting(default_factory=Border, description="On the left.")
    right: Border = setting(default_factory=Border, description="On the right.")


class Corner(Strict):
    """A corner of the plot's outline, and what runs along the edge from it to the next corner."""

    x: float = setting(description="Position along the plot's width, in metres.", level="basic", ge=-500, le=500)
    z: float = setting(description="Position along the plot's depth, in metres (towards the street positive).", level="basic", ge=-500, le=500)
    border: Literal["none"] | FenceStyle = setting(
        "hedge", description=f"What runs along the edge to the next corner: nothing or a kind of fence ({FENCE_STYLES_TEXT}).", level="basic"
    )
    border_height: float = setting(0.8, description="Height of that border in metres.", ge=0.1, le=5)


class HeightPoint(Strict):
    """A place where the ground's height is known; the ground passes through it."""

    x: float = setting(description="Position along the plot's width, in metres.", level="basic", ge=-500, le=500)
    z: float = setting(description="Position along the plot's depth, in metres (towards the street positive).", level="basic", ge=-500, le=500)
    height: float = setting(0.0, description="Height of the ground there over the plot's zero level, in metres.", level="basic", ge=-50, le=100)


class HeightLine(Strict):
    """A line along which the ground's height is known, such as the foot or the crest of a bank; the ground passes through it."""

    points: list[tuple[float, float]] = setting(
        description="The line's points [x, z] in metres on the plot, in order.", level="basic", min_length=2, max_length=100,
    )
    height: float = setting(0.0, description="Height of the ground along the line over the plot's zero level, in metres.", level="basic", ge=-50, le=100)


class Terrain(Strict):
    """The lie of the land: one even slope, or a free form through points and lines of known height."""

    slope: float = setting(0.0, description="How much the ground falls, in percent (metres per 100 metres); 0 level.", level="basic", ge=0, le=60)
    direction: float = setting(
        0.0,
        description="Where the ground falls towards, in degrees clockwise seen from above: 0 the front (street), 90 the left seen from the street, 180 the back, 270 the right.",
        level="basic", ge=0, lt=360,
    )
    points: list[HeightPoint] = setting(
        default_factory=list,
        description=(
            "Free terrain: places where the ground's height was measured (the plot's corners, the terrace, the garden's low end). "
            "The ground passes through them and runs smoothly between (a thin-plate surface; three points give a plane, "
            "one or two keep the even slope and move it). Empty: the even slope alone."
        ),
        level="basic", max_length=60,
    )
    lines: list[HeightLine] = setting(
        default_factory=list,
        description=(
            "Height lines: lines along which the ground's height is known, such as the foot and the crest of a bank or wall of earth. "
            "Two lines a metre apart at different heights give a ramp between them; with lines the ground runs straight between "
            "everything known (form linear)."
        ),
        level="basic", max_length=20,
    )
    form: Literal["smooth", "linear"] = setting(
        "smooth",
        description=(
            "How the ground runs between the height points: smooth (a thin-plate surface, bends gently and far around each point) "
            "or linear (straight between neighbouring points and lines, each shaping only its surroundings). With height lines always linear."
        ),
        level="basic",
    )

    @model_validator(mode="after")
    def _points_apart(self) -> Terrain:
        for index, point in enumerate(self.points):
            for other in self.points[:index]:
                if math.hypot(point.x - other.x, point.z - other.z) < 0.05:
                    raise ValueError(f"points[{index}]: another height point lies at the same place")
        return self


class Effects(Strict):
    """What the scene shows besides the objects."""

    stars: bool = setting(True, description="Stars at night and the moon where it stands.")
    sun_path: bool = setting(True, description="The sun's path of the day over the plot, with a dot each full hour.")
    seasons: bool = setting(True, description="Trees and lawn change with the seasons.")
    snow: bool = setting(True, description="Snow on roofs and ground when Sunflow finds snow on the modules.")
    flow: Literal["smooth", "calm", "off"] = setting(
        "smooth",
        description="How the energy moves along its lines: smooth (30 frames a second), calm (12, easy on weak devices) or off (coloured lines without motion, no load at all).",
        level="basic",
    )


class SceneView(Strict):
    """How the scene is looked at when it opens and after "show all"."""

    azimuth: float = setting(225.0, description="Where the viewer stands around the plot, in degrees clockwise seen from above: 180 in front of it (street), 0 behind it, 225 front left.", ge=0, lt=360)
    tilt: float = setting(0.82, description="How steeply the viewer looks down: 0.3 nearly level, 2.2 nearly from above (the scene's own scale).", ge=0.3, le=2.2)
    zoom: float = setting(1.0, description="How near: 1 the whole plot in view, more is nearer.", ge=0.3, le=30)
    x: float | None = setting(None, description="What is in the middle of the view: metres right of the plot's middle; none: the whole plot.", ge=-1000, le=1000)
    z: float | None = setting(None, description="What is in the middle of the view: metres towards the street from the plot's middle; none: the whole plot.", ge=-1000, le=1000)


class SiteScene(Strict):
    """The property: the plot, where north is, its objects, and how the scene looks."""

    version: int = Field(default=SITE_VERSION, description="Version of this format.")
    id: str = Field(default="main", pattern=r"^[a-z0-9_-]{1,40}$", description="Unique id of this property among several (lower-case letters, digits, - and _).")
    name: str | None = setting(None, description="Name of the property, shown on its tab (e.g. Home, Garden plot).", level="basic", max_length=40)
    latitude: float | None = setting(
        None, description="Latitude of this property in degrees (GPS, north positive) for the sun's position; none: Home Assistant's location.", level="basic", ge=-90, le=90
    )
    longitude: float | None = setting(
        None, description="Longitude of this property in degrees (GPS, east positive); none: Home Assistant's location.", level="basic", ge=-180, le=180
    )
    north: float = setting(0.0, description="Compass direction (degrees, 0 north, 90 east) the plot's back faces; sun and shadows follow it.", level="basic", ge=0, lt=360)
    width: float = setting(30.0, description="Width of the plot in metres.", level="basic", gt=2, le=500)
    depth: float = setting(24.0, description="Depth of the plot in metres.", level="basic", gt=2, le=500)
    altitude: float | None = setting(None, description="Height above sea level in metres; none: from Home Assistant.", level="basic", ge=-500, le=9000)
    specific_yield: float | None = setting(
        None,
        description=(
            "Yearly yield of an unshaded array here that faces the equator at its best tilt, in kWh per kWp (from a yield map or an installer); "
            "the estimates for planned and installed arrays scale with it. None: a rough value from the latitude."
        ),
        level="basic", ge=300, le=2500,
    )
    diffuse_share: float = setting(
        0.5, description="Share of a year's light that comes from the sky without direct sun (about 0.5 in central Europe, less in sunny climates); shade costs only the rest.", ge=0.2, le=0.8
    )
    ground: GroundCover = setting(
        "lawn", description=f"The plot's cover where no area lies: {GROUND_COVERS_TEXT}. Also how much light it reflects.", level="basic"
    )
    borders: Borders = setting(default_factory=Borders, description="Hedges, fences or walls along the sides of a rectangular plot (with an outline its corners tell).")
    outline: list[Corner] = setting(
        default_factory=list,
        description="The plot's outline as corners in order, for plots that are no rectangle; empty: a rectangle of width by depth around the centre.",
        max_length=40,
    )
    terrain: Terrain = setting(
        default_factory=Terrain,
        description="The general slope of the ground. Areas (objects of kind path) with a height or slope of their own shape it further; objects stand at the ground's height plus their own base.",
    )
    horizon: list[tuple[float, float]] = setting(
        default_factory=list,
        description="The far horizon (hills, buildings beyond the plot) as [compass degrees, elevation degrees] pairs.",
        max_length=72,
    )
    objects: list[SiteObject] = Field(default_factory=list, max_length=300, description="Everything on and around the plot.")
    night_brightness: float = setting(0.5, description="Brightness of the scene at night (0 dark, 1 bright).", level="basic", ui="slider", ge=0, le=1)
    day_brightness: float = setting(1.0, description="Brightness by day (1 as computed, lower darker, higher brighter).", level="basic", ui="slider", ge=0.4, le=1.3)
    quality: Literal["high", "medium", "low"] = setting("high", description="Detail of shadows and edges; lower for weak tablets.", level="basic")
    effects: Effects = setting(default_factory=Effects, description="What the scene shows besides the objects.")
    plant_cost_eur: float | None = setting(
        None, description="What the planned PV arrays cost (or, without planned ones, the whole plant), in euros, for the payback in the yield estimate.", ge=0, le=10_000_000,
    )
    degradation: float = setting(
        0.5, description="How much of their power modules lose each year, in percent, for the yield estimate of arrays with a year of installation; a module's own yearly_loss goes first.", ge=0, le=3,
    )
    view: SceneView | None = setting(None, description="The view the scene opens with and returns to with \"show all\"; none: from the front left.")

    @model_validator(mode="before")
    @classmethod
    def _from_prototype(cls, data: Any) -> Any:
        """Scenes of the first prototype (version 1: "props" and "bind" per object) in today's form."""
        if not isinstance(data, dict) or (data.get("version", 1) >= SITE_VERSION and "version" in data):
            return data
        return {**data, "version": SITE_VERSION, "objects": [_object_from_prototype(o) for o in data.get("objects", [])]}

    @model_validator(mode="after")
    def _outline_is_a_plot(self) -> SiteScene:
        points = [(corner.x, corner.z) for corner in self.outline]
        if not points:
            return self
        if len(points) < 3:
            raise ValueError("outline: a plot needs at least three corners")
        count = len(points)
        area = sum(points[i][0] * points[(i + 1) % count][1] - points[(i + 1) % count][0] * points[i][1] for i in range(count)) / 2
        if abs(area) < 1:
            raise ValueError("outline: the corners enclose no area")
        for i in range(count):
            for j in range(i + 2, count):
                # Neighbouring edges share a corner
                if (j + 1) % count == i:
                    continue
                if _cross(points[i], points[(i + 1) % count], points[j], points[(j + 1) % count]):
                    raise ValueError(f"outline: the edges from corner {i} and from corner {j} cross")
        return self

    @model_validator(mode="after")
    def _unique_ids(self) -> SiteScene:
        seen: set[str] = set()
        for obj in self.objects:
            if obj.id in seen:
                raise ValueError(f"object id {obj.id} is used twice")
            seen.add(obj.id)
        return self


def _cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float], d: tuple[float, float]) -> bool:
    """Whether the segments a-b and c-d cross."""

    def side(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def plot_outline(scene: SiteScene) -> list[Corner]:
    """The plot's corners in order, each with the border along the edge to the next; a rectangle from its sides."""
    if scene.outline:
        return list(scene.outline)
    w, d = scene.width / 2, scene.depth / 2
    sides = scene.borders
    return [
        Corner(x=-w, z=-d, border=sides.back.style, border_height=sides.back.height),
        Corner(x=w, z=-d, border=sides.right.style, border_height=sides.right.height),
        Corner(x=w, z=d, border=sides.front.style, border_height=sides.front.height),
        Corner(x=-w, z=d, border=sides.left.style, border_height=sides.left.height),
    ]


def placed(scene: SiteScene) -> dict[str, list[str]]:
    """The forecast planes and devices a scene shows, so a further property proposes only what is left."""
    planes: set[str] = set()
    devices: set[str] = set()
    for obj in scene.objects:
        if device := getattr(obj, "device", None):
            devices.add(device)
        arrays = [*getattr(obj, "pv", []), *(array for wing in getattr(obj, "wings", []) for array in wing.pv)]
        planes.update(array.plane for array in arrays if array.plane)
    return {"planes": sorted(planes), "devices": sorted(devices)}


def _fall(slope: float, direction: float, x: float, z: float) -> float:
    """How far a slope (percent, falling towards a direction) has fallen at a place from its origin."""
    turn = math.radians(direction)
    return slope / 100 * (-math.sin(turn) * x + math.cos(turn) * z)


def _solve(matrix: list[list[float]], values: list[float]) -> list[float] | None:
    """The solution of a system of linear equations (Gauss with pivoting); None when it has none of its own."""
    size = len(values)
    rows = [[*row, value] for row, value in zip(matrix, values, strict=True)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(rows[row][column]))
        if abs(rows[pivot][column]) < 1e-9:
            return None
        rows[column], rows[pivot] = rows[pivot], rows[column]
        for row in range(column + 1, size):
            factor = rows[row][column] / rows[column][column]
            for at in range(column, size + 1):
                rows[row][at] -= factor * rows[column][at]
    solution = [0.0] * size
    for row in range(size - 1, -1, -1):
        solution[row] = (rows[row][size] - sum(rows[row][at] * solution[at] for at in range(row + 1, size))) / rows[row][row]
    return solution


def _plate(distance: float) -> float:
    """The thin plate's kernel: how a point bends the surface at a distance."""
    return distance * distance * math.log(distance) if distance > 1e-9 else 0.0


def smooth_surface(points: list[tuple[float, float, float]]) -> Callable[[float, float], float]:
    """A smooth surface through points (x, z, value), as the frontend computes it too (lib/site/build.js).

    One point gives its value everywhere, two a slope along their line, three or more a thin-plate
    spline (the surface a thin sheet takes when pinned at the points). Points in one line have no
    such surface: nearer points then count more (inverse distance weighting).
    """
    if not points:
        return lambda x, z: 0.0
    if len(points) == 1:
        return lambda x, z: points[0][2]
    if len(points) == 2:
        (ax, az, a), (bx, bz, b) = points
        span = (bx - ax) ** 2 + (bz - az) ** 2
        return lambda x, z: a + (b - a) * ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / span
    count = len(points)
    matrix = [
        *([*(_plate(math.hypot(px - qx, pz - qz)) for qx, qz, _ in points), 1.0, px, pz] for px, pz, _ in points),
        [*(1.0 for _ in points), 0.0, 0.0, 0.0],
        [*(px for px, _, _ in points), 0.0, 0.0, 0.0],
        [*(pz for _, pz, _ in points), 0.0, 0.0, 0.0],
    ]
    solution = _solve(matrix, [*(value for _, _, value in points), 0.0, 0.0, 0.0])
    if solution is None:

        def weighted(x: float, z: float) -> float:
            weights = [1 / max((x - px) ** 2 + (z - pz) ** 2, 1e-9) for px, pz, _ in points]
            return sum(weight * value for weight, (_, _, value) in zip(weights, points, strict=True)) / sum(weights)

        return weighted
    weights, (level, along_x, along_z) = solution[:count], solution[count:]

    def surface(x: float, z: float) -> float:
        return level + along_x * x + along_z * z + sum(weight * _plate(math.hypot(x - px, z - pz)) for weight, (px, pz, _) in zip(weights, points, strict=True))

    return surface


# Height lines are known every so many metres along them
LINE_STEP = 1.0
# At most this many places of known height for the linear ground
MAX_SAMPLES = 1500


def _line_samples(lines: list[HeightLine]) -> list[tuple[float, float, float]]:
    """Places of known height along the height lines: their points and between them every LINE_STEP metres (wider for very long lines)."""
    length = sum(math.hypot(bx - ax, bz - az) for line in lines for (ax, az), (bx, bz) in itertools.pairwise(line.points))
    step = max(LINE_STEP, length / MAX_SAMPLES)
    samples: list[tuple[float, float, float]] = []
    for line in lines:
        for (ax, az), (bx, bz) in itertools.pairwise(line.points):
            parts = max(1, math.ceil(math.hypot(bx - ax, bz - az) / step))
            samples.extend((ax + (bx - ax) * i / parts, az + (bz - az) * i / parts, line.height) for i in range(parts))
        samples.append((*line.points[-1], line.height))
    return samples


def _circumcircle(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> tuple[float, float, float] | None:
    """Centre and squared radius of the circle through three places; None when they lie in one line."""
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return None
    sa, sb, sc = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2
    x = (sa * (b[1] - c[1]) + sb * (c[1] - a[1]) + sc * (a[1] - b[1])) / d
    z = (sa * (c[0] - b[0]) + sb * (a[0] - c[0]) + sc * (b[0] - a[0])) / d
    return x, z, (a[0] - x) ** 2 + (a[1] - z) ** 2


def delaunay(places: list[tuple[float, float]]) -> list[tuple[int, int, int]]:
    """Triangles over places, none with another place inside its circle (Bowyer-Watson), as indexes; as lib/site/build.js computes them."""
    if len(places) < 3:
        return []
    xs, zs = [x for x, _ in places], [z for _, z in places]
    span = max(max(xs) - min(xs), max(zs) - min(zs), 1.0) * 20
    mx, mz = (max(xs) + min(xs)) / 2, (max(zs) + min(zs)) / 2
    every = [*places, (mx - span, mz - span), (mx + span, mz - span), (mx, mz + span)]
    count = len(places)
    triangles: list[tuple[tuple[int, int, int], tuple[float, float, float] | None]] = []
    first = (count, count + 1, count + 2)
    triangles.append((first, _circumcircle(*(every[i] for i in first))))
    for index in range(count):
        x, z = every[index]
        bad = [t for t in triangles if t[1] is not None and (x - t[1][0]) ** 2 + (z - t[1][1]) ** 2 < t[1][2] - 1e-9]
        edges: dict[tuple[int, int], int] = {}
        for (a, b, c), _ in bad:
            for edge in ((a, b), (b, c), (c, a)):
                key = (min(edge), max(edge))
                edges[key] = edges.get(key, 0) + 1
        triangles = [t for t in triangles if t not in bad]
        for (a, b), seen in edges.items():
            if seen == 1:
                corners = (a, b, index)
                triangles.append((corners, _circumcircle(*(every[i] for i in corners))))
    return [corners for corners, circle in triangles if circle is not None and max(corners) < count]


def linear_surface(points: list[tuple[float, float, float]]) -> Callable[[float, float], float]:
    """A surface straight between points (x, z, value): flat triangles between neighbours (Delaunay), as the frontend computes it too.

    Beyond the outermost points it keeps the value of the nearest edge. One or two points, or points
    in one line, give the same as smooth_surface.
    """
    unique: dict[tuple[float, float], float] = {}
    for x, z, value in points:
        unique.setdefault((round(x, 6), round(z, 6)), value)
    places = list(unique)
    values = list(unique.values())
    triangles = delaunay(places)
    if not triangles:
        return smooth_surface([(x, z, value) for (x, z), value in zip(places, values, strict=True)])
    seen: dict[tuple[int, int], int] = {}
    for a, b, c in triangles:
        for edge in ((a, b), (b, c), (c, a)):
            key = (min(edge), max(edge))
            seen[key] = seen.get(key, 0) + 1
    hull = [edge for edge, times in seen.items() if times == 1]

    def surface(x: float, z: float) -> float:
        for a, b, c in triangles:
            (ax, az), (bx, bz), (cx, cz) = places[a], places[b], places[c]
            det = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz)
            u = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / det
            v = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / det
            if u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9:
                return u * values[a] + v * values[b] + (1 - u - v) * values[c]
        # Beyond the known places: the value at the nearest place of the outer edge
        best, nearest = math.inf, 0.0
        for a, b in hull:
            (ax, az), (bx, bz) = places[a], places[b]
            length = (bx - ax) ** 2 + (bz - az) ** 2
            t = min(max(((x - ax) * (bx - ax) + (z - az) * (bz - az)) / length, 0.0), 1.0)
            distance = (x - ax - t * (bx - ax)) ** 2 + (z - az - t * (bz - az)) ** 2
            if distance < best:
                best, nearest = distance, values[a] + t * (values[b] - values[a])
        return nearest

    return surface


class Ground:
    """The ground of a scene, prepared once to ask many places: its even slope, its free form through the height points and lines, and the areas shaping it."""

    def __init__(self, scene: SiteScene) -> None:
        """Prepare the free form and the areas in their order."""
        self._scene = scene
        terrain = scene.terrain
        # The height points and lines bend the even slope: the surface runs through what each lies above or below it
        known = [(p.x, p.z, p.height) for p in terrain.points] + _line_samples(terrain.lines)
        lifted = [(x, z, height + _fall(terrain.slope, terrain.direction, x, z)) for x, z, height in known]
        self._free = linear_surface(lifted) if terrain.lines or terrain.form == "linear" else smooth_surface(lifted)
        # Areas that shape the ground, later ones on earlier ones, each with the height its own is measured from
        self.levels: list[tuple[Path, float]] = []
        for obj in scene.objects:
            if isinstance(obj, Path) and obj.shapes_ground():
                self.levels.append((obj, self._height(len(self.levels), obj.x, obj.z)))

    def _height(self, count: int, x: float, z: float) -> float:
        terrain = self._scene.terrain
        height = self._free(x, z) - _fall(terrain.slope, terrain.direction, x, z)
        for area, reference in self.levels[:count]:
            if not area.holds(x, z):
                continue
            if area.slope is None:
                # It lies as the ground below it does, only higher or lower
                height += area.height
            else:
                height = reference + area.height - _fall(area.slope, area.direction, x - area.x, z - area.z)
        return height

    def height(self, x: float, z: float) -> float:
        """Height of the ground at a place over the plot's zero level, in metres."""
        return self._height(len(self.levels), x, z)

    def cover(self, x: float, z: float) -> str:
        """What covers the ground at a place: the topmost area there, else the plot's own cover."""
        cover: str = self._scene.ground
        for obj in self._scene.objects:
            if isinstance(obj, Path) and obj.holds(x, z):
                cover = obj.material
        return cover


def ground_height(scene: SiteScene, x: float, z: float) -> float:
    """Height of the ground at a place over the plot's zero level, in metres: the even slope or free terrain, shaped by the areas with their own height or slope."""
    return Ground(scene).height(x, z)


def ground_cover(scene: SiteScene, x: float, z: float) -> str:
    """What covers the ground at a place: the topmost area there, else the plot's own cover."""
    return Ground(scene).cover(x, z)


def albedo(scene: SiteScene, x: float, z: float, snow: bool = False) -> float:
    """Share of the light the ground throws back at a place (for bifacial modules and facades)."""
    return SNOW_ALBEDO if snow else ALBEDO[ground_cover(scene, x, z)]


def _object_from_prototype(old: Any) -> Any:
    if not isinstance(old, dict) or ("props" not in old and "bind" not in old):
        return old
    props = old.get("props") or {}
    bind = old.get("bind") or {}
    new = {key: old[key] for key in ("id", "kind", "name", "x", "z", "rotation") if key in old}
    planes = bind.get("planes") or {}
    pv = [{"surface": {"a": "roof_front", "b": "roof_back"}[side], "plane": key} for side, key in planes.items() if key and side in ("a", "b")]
    kind = old.get("kind")
    if kind in ("building", "garage"):
        roof = {"shape": props.get("roof", "gable" if kind == "building" else "flat")}
        if "pitch_a" in props:
            roof["pitch_front"] = props["pitch_a"]
        if "pitch_b" in props:
            roof["pitch_back"] = props["pitch_b"]
        if "roofColor" in props:
            roof["color"] = props["roofColor"]
        new |= {"width": old.get("width", 10), "depth": old.get("depth", 8), "roof": roof, "pv": pv}
        if "wall" in props:
            new["wall_color"] = props["wall"]
        if kind == "building":
            new |= {"floors": props.get("floors", 2), "hub": bool(props.get("hub"))}
        else:
            new["doors"] = props.get("doors", 1)
    elif kind == "carport":
        new |= {"width": old.get("width", 6), "depth": old.get("depth", 5.5), "height": props.get("height", 2.6), "pitch": props.get("pitch_a", 5), "pv": pv}
    elif kind == "tree":
        new |= {"type": props.get("type", "deciduous"), "crown_diameter": max(old.get("width", 3), old.get("depth", 3)) * 4 / 3}
    elif kind in ("battery", "wallbox", "consumer"):
        new |= {"width": old.get("width", 0.8), "depth": old.get("depth", 0.5), "device": bind.get("device")}
        if kind == "wallbox" and "carColor" in props:
            new["car_color"] = props["carColor"]
        if kind == "consumer":
            new["figure"] = props.get("figure", "box")
    elif kind in ("grid", "path"):
        new |= {"width": old.get("width", 0.5), "depth": old.get("depth", 0.35)}
    return new


def _front(obj: ObjectBase, north: float) -> float:
    """Compass direction the object's front faces."""
    return (north + 180 + obj.rotation) % 360


def surface_orientation(scene: SiteScene, obj: WithPv, array: PvArray, wing: Wing | None = None) -> tuple[float | None, float]:
    """Compass direction and tilt (degrees) the modules of an array face; direction None when they lie flat."""
    front = _front(obj, scene.north)
    turn = SIDE_TURN
    roof = obj.roof_shape()
    if wing is not None:
        front = (front + turn[wing.side]) % 360
        roof = wing.roof
    # On racks the modules face their own way, on a flat roof as on a slope
    if array.surface.startswith("roof_") and array.tilt:
        return (front + array.facing) % 360, array.tilt
    if array.surface == "roof_top":
        return None, 0.0
    # A canopy on a fence or a facade faces out from its side, or back over it when rising
    if array.surface.startswith("facade_") and array.tilt:
        return (front + turn[array.surface.removeprefix("facade_")] + (180 if array.rising else 0)) % 360, array.tilt
    if array.surface.startswith("facade_"):
        return (front + turn[array.surface.removeprefix("facade_")]) % 360, 90.0
    side = array.surface.removeprefix("roof_")
    pitch = roof.pitch_front
    if roof.shape == "gable" and side in ("back", "right"):
        pitch = roof.pitch_back if roof.pitch_back is not None else roof.pitch_front
    if roof.shape == "hip" and side in ("left", "right") and roof.ridge == "width":
        pitch = roof.pitch_front
    return (front + turn[side]) % 360, float(pitch)


def orientations(scene: SiteScene) -> list[dict[str, Any]]:
    """Per PV array its compass direction and tilt in the scene, with the object and the plane it is bound to."""
    result = []
    for obj in scene.objects:
        if not isinstance(obj, WithPv):
            continue
        parts: list[tuple[int | None, Wing | None, list[PvArray]]] = [(None, None, obj.pv)]
        if isinstance(obj, Building):
            parts += [(at, wing, wing.pv) for at, wing in enumerate(obj.wings)]
        for at, wing, arrays in parts:
            for index, array in enumerate(arrays):
                azimuth, tilt = surface_orientation(scene, obj, array, wing)
                result.append({
                    "object": obj.id, "wing": at, "index": index, "surface": array.surface, "plane": array.plane,
                    "azimuth": None if azimuth is None else round(azimuth, 1), "tilt": round(tilt, 1),
                })
    return result


def deviation(model: dict[str, Any], plane: dict[str, Any]) -> dict[str, float] | None:
    """How far an array's direction and tilt in the scene lie from its plane's (Solcast) values; None when unknown."""
    if plane.get("azimuth") is None or plane.get("tilt") is None:
        return None
    tilt = abs(model["tilt"] - plane["tilt"])
    # Flat modules face nowhere: only the tilt tells
    azimuth = 0.0 if model["azimuth"] is None or model["tilt"] < 3 else abs((model["azimuth"] - plane["azimuth"] + 540) % 360 - 180)
    return {"azimuth": round(azimuth, 1), "tilt": round(tilt, 1)}



@dataclass(frozen=True)
class Places:
    """Where the sun is reckoned for each forecast plane: the place of the property its arrays stand on, else home."""

    home: tuple[float, float]
    planes: dict[str, tuple[float, float]] = field(default_factory=dict)

    def of(self, key: str) -> tuple[float, float]:
        """Latitude and longitude for a plane's sun."""
        return self.planes.get(key, self.home)


def plane_places(sites: list[SiteScene], home: tuple[float, float]) -> Places:
    """The places of the planes whose arrays stand on a property with a place of its own; the first property wins."""
    planes: dict[str, tuple[float, float]] = {}
    for scene in sites:
        if scene.latitude is None or scene.longitude is None:
            continue
        for entry in orientations(scene):
            if entry["plane"]:
                planes.setdefault(entry["plane"], (scene.latitude, scene.longitude))
    return Places(home, planes)
