"""The attic of a house as a floor: how high it is under the drawn roof, its living space, and its place among the floors."""

import math
from typing import Any

from pydantic import ValidationError
import pytest
from sunflow.config.plan_hints import plan_hints
from sunflow.config.site import SiteScene

from js import js, needs_node


def _room(x0: float, z0: float, x1: float, z1: float) -> list[list[float]]:
    return [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]


WHOLE = _room(-5, -4, 5, 4)
PLAN = {"floor": 2, "rooms": [{"id": "room-1", "name": "Studio", "points": WHOLE}], "doors": []}
HOUSE = {
    "id": "h", "kind": "building", "x": 0, "z": 0, "rotation": 0, "width": 10, "depth": 8, "floors": 2, "floor_height": 2.8, "plinth": 0.3, "chimney": False,
    "roof": {"shape": "gable", "pitch_front": 45, "overhang": 0}, "attic": {"knee": 0.5}, "plans": [PLAN],
}
DORMER = {"type": "dormer", "surface": "roof_front", "offset": 1, "offset_up": 1, "width": 2.4, "height": 1.5}
PLACES = [[0.3, 0.1], [1, 2.5], [1.6, 2], [-3, -3.2], [4.4, 1], [-4.6, 0.5], [1, -1]]


@needs_node
@pytest.mark.parametrize(("roof", "parts"), [
    pytest.param({"shape": "gable", "pitch_front": 40}, [], id="gable"),
    pytest.param({"shape": "gable", "pitch_front": 30, "pitch_back": 50, "overhang": 0.6}, [], id="uneven-gable"),
    pytest.param({"shape": "gable", "pitch_front": 30, "pitch_back": 45, "ridge": "depth"}, [], id="ridge-along-the-depth"),
    pytest.param({"shape": "hip", "pitch_front": 35}, [], id="hip"),
    pytest.param({"shape": "hip"}, [], id="hip-as-usual"),
    pytest.param({"shape": "shed", "pitch_front": 15}, [], id="shed"),
    pytest.param({"shape": "shed"}, [], id="shed-as-usual"),
])
def test_the_ceiling_lies_under_the_drawn_roof(roof: dict[str, Any], parts: list[dict[str, Any]]) -> None:
    """Everywhere by what the roof takes, a quarter of a metre straight through it."""
    code = """
    const over = await scene.roofOver(house, places);
    const height = attic.ceilingOf(house);
    const floor = openings.floorBase(house, 2);
    return places.map((p, index) => over[index] - floor - height(p));
    """
    thick = js(code, house=HOUSE | {"roof": roof, "roof_parts": parts}, places=PLACES)
    pitches = [0.25 / math.cos(math.radians(pitch)) for pitch in (roof.get("pitch_front", {"shed": 20, "hip": 30}.get(roof["shape"])), roof.get("pitch_back", 0))]
    assert all(min(abs(value - wanted) for wanted in pitches) < 0.005 for value in thick)


@needs_node
@pytest.mark.parametrize("roof", ["shed", "flat", "gable"])
@pytest.mark.parametrize("surface", ["roof_front", "roof_back"])
def test_a_dormer_raises_the_ceiling(roof: str, surface: str) -> None:
    """In it the ceiling is a fifth of a metre under its drawn roof, beside it that of the slope."""
    code = """
    const way = part.surface === "roof_front" ? 1 : -1;
    const inside = [[way * 1.2, way * 3], [way * 0.6, way * 2.5]];
    const over = await scene.roofOver(house, inside);
    const plain = attic.ceilingOf({ ...house, roof_parts: [] });
    const height = attic.ceilingOf(house);
    const floor = openings.floorBase(house, 2);
    return [inside.map((p, index) => over[index] - floor - height(p)), inside.map((p) => height(p) - plain(p)), height([way * 3, way * 3]) - plain([way * 3, way * 3])];
    """
    part = DORMER | {"roof": roof, "surface": surface}
    under, gained, beside = js(code, house=HOUSE | {"roof_parts": [part]}, part=part)
    assert under == [pytest.approx(0.2, abs=0.01)] * 2
    assert min(gained) > 0.3
    assert beside == 0


@needs_node
@pytest.mark.parametrize(("attic", "ring", "area"), [
    # At 45 degrees it is 4.5 m less the roof's 0.354 m high in the middle: 2 m up to 2.146 m from there, 1 m up to a metre further
    pytest.param({"knee": 0.5}, WHOLE, 10 * (2 * 2.1464 + 2 * 1 * 0.5), id="both-slopes"),
    pytest.param({"knee": 3}, WHOLE, 80, id="high-walls"),
    pytest.param({"knee": 0.5, "ceiling": 1.9}, WHOLE, 10 * 2 * 3.1464 * 0.5, id="low-ceiling"),
    pytest.param({"knee": 0.5}, _room(-1, -2, 1, 2), 8, id="in-the-middle"),
])
def test_living_space(attic: dict[str, float], ring: list[list[float]], area: float) -> None:
    """Below one metre nothing counts, below two metres half."""
    assert js("return attic.livingArea(house, ring)", house=HOUSE | {"attic": attic}, ring=ring) == pytest.approx(area, rel=0.01)


@needs_node
def test_lines_of_a_height_run_where_it_is() -> None:
    code = "const height = attic.ceilingOf(house); return attic.heightLines(house, 2).flat().map((p) => [p[1], height(p)])"
    found = js(code, house=HOUSE)
    assert {round(abs(z), 2) for z, _ in found} == {2.15}
    assert all(height == pytest.approx(2, abs=0.01) for _, height in found)


@needs_node
@pytest.mark.parametrize(("house", "floors", "eaves"), [
    pytest.param(HOUSE, [0, 1, 2], 6.4, id="on-top"),
    pytest.param(HOUSE | {"wall_height": 5.9}, [0, 1, 2], 5.9, id="within-the-wall-height"),
    pytest.param(HOUSE | {"attic": None}, [0, 1], 5.9, id="none"),
    pytest.param(HOUSE | {"roof": {"shape": "flat"}}, [0, 1], 5.9, id="flat-roof"),
])
def test_the_attic_is_the_highest_floor(house: dict[str, Any], floors: list[int], eaves: float) -> None:
    """A wall height given stays; the page and the check of the scene agree on the floors below."""
    found, high, storeys = js("return [openings.floorsOf(house), openings.eavesOf(house), openings.storeys(house)]", house=house)
    assert found == floors
    assert high == pytest.approx(eaves)
    assert SiteScene.model_validate({"objects": [house]}).objects[0].storeys() == pytest.approx(storeys)


@needs_node
def test_wings_are_none_of_the_attic() -> None:
    house = HOUSE | {"wings": [{"side": "right", "width": 4, "depth": 3, "floors": None}]}
    assert js("return [1, 2].map((floor) => rooms.area(rooms.planOutline(house, floor)))", house=house) == [pytest.approx(92), pytest.approx(80)]


@needs_node
def test_stairs_lead_up_to_the_attic() -> None:
    """They climb the whole storey and have their opening up there."""
    house = HOUSE | {"floor_height": 3.2, "plans": [PLAN, {"floor": 1, "rooms": [], "doors": [], "stairs": [{"corners": [[-3, -0.5], [1.5, 0.5]], "form": "straight", "up": "right"}]}]}
    code = "return [house, { ...house, attic: null }].map((entry) => [stairs.stairHeight(entry, 1), stairs.openingsIn(entry, 2).length, stairs.stairTrouble(entry, 1, house.plans[1].stairs[0])])"
    assert js(code, house=house)[0] == [3.2, 1, None]


@needs_node
@pytest.mark.parametrize("floors", [pytest.param(3, id="more"), pytest.param(1, id="fewer")])
def test_the_attic_keeps_its_rooms_when_floors_change(floors: int) -> None:
    """And it is as before once they are changed back."""
    window = {"type": "window", "facade": "left", "floor": 2, "offset": 0, "sill": 0.8}
    below = {"floor": 1, "rooms": [], "doors": []}
    house = HOUSE | {"openings": [window], "plans": [below, PLAN]}
    code = """
    const next = { ...structuredClone(house), floors };
    rooms.moveAttic(house, next);
    const back = { ...structuredClone(next), floors: 2 };
    rooms.moveAttic(next, back);
    return [next.plans.find((plan) => plan.rooms.length).floor, next.openings[0].floor, back.plans, back.openings];
    """
    assert js(code, house=house, floors=floors) == [floors, floors, [below, PLAN], [window]]


@needs_node
def test_walls_end_under_the_slopes() -> None:
    """In the gable there is wall in the middle of the house where it is high, and none at the same height beside the eaves."""
    code = "return [await scene.wallAt(house, 2, [-5.5, 8.4, 0.1], [1, 0, 0]), await scene.wallAt(house, 2, [-5.5, 8.4, 3], [1, 0, 0])]"
    assert js(code, house=HOUSE) == [True, False]


@pytest.mark.parametrize(("change", "messages"), [
    pytest.param({}, 0, id="attic"),
    pytest.param({"attic": None}, 1, id="no-attic"),
    pytest.param({"roof": {"shape": "flat"}}, 1, id="flat-roof"),
    pytest.param({"wings": [{"side": "right", "width": 4, "depth": 3, "floors": None}]}, 0, id="beside-a-wing"),
])
def test_hints_about_rooms_in_the_attic(change: dict[str, Any], messages: int) -> None:
    assert len(plan_hints(SiteScene.model_validate({"objects": [HOUSE | change]}))) == messages


@pytest.mark.parametrize("change", [
    pytest.param({"attic": {"knee": -1}}, id="knee-below-the-floor"),
    pytest.param({"attic": {"ceiling": 1}}, id="too-low"),
    pytest.param({"wall_height": 3.5}, id="no-height-left-for-the-floors"),
])
def test_what_an_attic_cannot_be(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SiteScene.model_validate({"objects": [HOUSE | change]})


SKYLIGHT = {"type": "skylight", "surface": "roof_front", "offset": 0, "offset_up": 1.5, "width": 1.1, "height": 1.4}
GAUBE = {"type": "dormer", "surface": "roof_front", "offset": 0, "offset_up": 0.8, "width": 2.4, "height": 1.7}


def _studio(**told: Any) -> dict[str, Any]:
    """A house whose whole attic is one room, without windows but those told."""
    return {
        "id": "h", "kind": "building", "x": 0, "z": 0, "rotation": 0, "width": 8, "depth": 7, "floors": 1, "floor_height": 2.8, "plinth": 0.3, "chimney": False,
        "roof": {"shape": "gable", "pitch_front": 40, "overhang": 0}, "attic": {"knee": 1}, "openings": [], "blank": ["front", "back", "left", "right"],
        "plans": [{"floor": 1, "rooms": [{"id": "r", "name": None, "points": _room(-4, -3.5, 4, 3.5)}], "doors": []}], **told,
    }


LIGHT = """
const about = ({ grid, values }, x, z) => {
  const near = [...values[0]].filter((value, at) => !Number.isNaN(value) && Math.abs(grid.x0 + (at % grid.nx + 0.5) * grid.dx - x) < 0.4 && Math.abs(grid.z0 + (Math.floor(at / grid.nx) + 0.5) * grid.dz - z) < 0.4);
  return near.reduce((sum, value) => sum + value, 0) / near.length;
};
"""


@needs_node
@pytest.mark.parametrize(("part", "values"), [
    pytest.param(SKYLIGHT, [6.92, 3.76, 1.43, 0.69], id="roof-window"),
    pytest.param(GAUBE, [1.70, 0.85, 0.47, 0.31], id="dormer"),
])
def test_light_by_a_window_in_the_roof(part: dict[str, Any], values: list[float]) -> None:
    """From below it to the back of the room, as a second program finds it that follows rays through the room."""
    code = LIGHT + "const [room] = (await scene.roomLight([house])).floors[0].rooms; return [room.windows, ...[1.6, 0.6, -0.6, -1.6].map((z) => about(room, 0, z))];"
    windows, *found = js(code, house=_studio(roof_parts=[part]))
    assert windows == 1
    assert found == pytest.approx(values, rel=0.15)


@needs_node
@pytest.mark.parametrize("part", [pytest.param(SKYLIGHT, id="roof-window"), pytest.param(GAUBE, id="dormer")])
def test_the_light_turns_with_the_ridge(part: dict[str, Any]) -> None:
    """A house built a quarter round has the same light in it."""
    turned = _studio(width=7, depth=8, roof={"shape": "gable", "pitch_front": 40, "overhang": 0, "ridge": "depth"}, roof_parts=[part | {"surface": "roof_left"}])
    turned["plans"][0]["rooms"][0]["points"] = _room(-3.5, -4, 3.5, 4)
    code = "return Promise.all(houses.map(async (house) => (await scene.roomLight([house])).floors[0].rooms[0].median[0]))"
    one, two = js(code, houses=[_studio(roof_parts=[part]), turned])
    assert two == pytest.approx(one, rel=0.02)


@needs_node
def test_a_window_in_the_gable_lights_the_attic() -> None:
    """And where the attic is lower than living space begins nothing is told."""
    window = {"type": "window", "facade": "left", "floor": 1, "offset": 0, "width": 1.4, "height": 1.3, "sill": 0.8}
    code = LIGHT + """
    const [{ grid, values, windows }] = (await scene.roomLight([house])).floors[0].rooms;
    const room = { grid, values };
    const height = attic.ceilingOf(house);
    const low = [...values[0]].filter((value, at) => !Number.isNaN(value) && height([0, grid.z0 + (Math.floor(at / grid.nx) + 0.5) * grid.dz]) < 1);
    return [windows, about(room, -2.5, 0), about(room, 2.5, 0), low.length];
    """
    windows, near, far, low = js(code, house=_studio(openings=[window], blank=["front", "back", "right"], attic={"knee": 0.3}))
    assert windows == 1
    assert near > 4 * far > 0
    assert low == 0


@needs_node
@pytest.mark.parametrize(("ceiling", "windows"), [pytest.param(2, 0, id="above-it"), pytest.param(None, 1, id="open-to-the-ridge")])
def test_a_roof_window_above_a_level_ceiling_lights_nobody(ceiling: float | None, windows: int) -> None:
    house = _studio(attic={"knee": 1, "ceiling": ceiling}, roof_parts=[SKYLIGHT | {"offset_up": 2.6, "height": 1}])
    assert js("return (await scene.roomLight([house])).floors[0].rooms[0].windows", house=house) == windows


@needs_node
@pytest.mark.parametrize("part", [pytest.param(SKYLIGHT, id="roof-window"), pytest.param(GAUBE, id="dormer")])
def test_the_sun_falls_in_through_the_roof(part: dict[str, Any]) -> None:
    """At noon by a window to the south and not by one to the north, which changes its place alone."""
    code = """
    return Promise.all(houses.map(async (house) => {
      const light = await scene.roomLight([house]);
      const { floors: [{ rooms: [{ values }] }] } = await light.at(new Date(Date.UTC(2026, 11, 15, 11, 30)), true);
      return [...values[0]].filter((value) => value > 20).length;
    }));
    """
    south, north = js(code, houses=[_studio(roof_parts=[part | {"surface": surface}]) for surface in ("roof_front", "roof_back")])
    assert south > 5
    assert north == 0


@needs_node
@pytest.mark.parametrize(("part", "start", "way", "long"), [
    pytest.param(SKYLIGHT, [0, 10, 1.814], [0, -1, 0], 5.5, id="roof-window"),
    pytest.param(GAUBE, [0, 5.48, 10], [0, 0, -1], 8.3, id="dormer"),
])
@pytest.mark.parametrize("ridge", ["width", "depth"])
def test_the_roof_is_open_behind_its_glass(part: dict[str, Any], start: list[float], way: list[float], long: float, ridge: str) -> None:
    """So the sun shines on the attic's floor in the view into it; beside the window the roof keeps it out."""
    house = _studio(roof_parts=[part]) if ridge == "width" else _studio(width=7, depth=8, roof={"shape": "gable", "pitch_front": 40, "overhang": 0, "ridge": "depth"}, roof_parts=[part | {"surface": "roof_left"}])
    code = "return Promise.all([0, 2].map((aside) => scene.shadeOn(house, turned([start[0] + aside, start[1], start[2]]), turned(way), long)))"
    turn = "const turned = ([x, y, z]) => (house.roof.ridge === 'depth' ? [-z, y, x] : [x, y, z]);"
    assert js(turn + code, house=house, start=start, way=way, long=long) == [False, True]
