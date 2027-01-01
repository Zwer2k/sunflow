"""Floor plans on the page (frontend/src/lib/site/rooms.js and openings.js): whatever a user does, the rooms fill their floor.

Most cases have a house of 10 x 8 m, its front at +z, and a wing on its right, 4 m wide and 3 m deep. What has to hold in
every plan is checked in tests/js/plans.mjs, which also knows the steps a user can take in one.
"""

from typing import Any

from js import js, needs_node
import pytest
from sunflow.config.plan_hints import plan_hints
from sunflow.config.site import FloorPlan, PlanDoor, PlanRoom, PlanStairs, PlanWall, SiteScene

pytestmark = needs_node

HOUSE: dict[str, Any] = {"width": 10, "depth": 8, "floors": 2, "wings": []}
WING: dict[str, Any] = {"side": "right", "offset": 0, "width": 4, "depth": 3, "floors": 1}


def _plan(house: dict[str, Any], *steps: list[Any], floor: int = 0) -> dict[str, Any]:
    """The plan of a floor after some steps: its rooms and doors, and what does not hold in it."""
    return js("return plans.told(house, plans.edited(house, steps, floor))", house=house, steps=steps, floor=floor)


@pytest.mark.parametrize(
    ("wings", "floor", "outline"),
    [
        pytest.param([], 0, [-5, -4, 5, 4], id="house-alone"),
        pytest.param([WING], 0, [[-5, -4], [5, -4], [5, -2], [8, -2], [8, 2], [5, 2], [5, 4], [-5, 4]], id="wing-in-the-middle"),
        pytest.param([WING | {"offset": 2}], 0, [[-5, -4], [8, -4], [8, 0], [5, 0], [5, 4], [-5, 4]], id="flush-with-the-back"),
        pytest.param([WING | {"offset": 1.99}], 0, [[-5, -4], [8, -4], [8, 0.01], [5, 0.01], [5, 4], [-5, 4]], id="a-centimetre-beside-flush"),
        pytest.param([WING | {"offset": -4}], 0, [[-5, -4], [5, -4], [5, 2], [8, 2], [8, 6], [5, 6], [5, 4], [-5, 4]], id="past-the-front"),
        pytest.param(
            [WING, WING | {"side": "front", "offset": 4, "depth": 2}], 0,
            [[-5, -4], [5, -4], [5, -2], [8, -2], [8, 2], [5, 2], [5, 4], [6, 4], [6, 6], [2, 6], [2, 4], [-5, 4]], id="on-two-sides",
        ),
        pytest.param([WING | {"offset": -2}, WING | {"side": "front", "offset": 4}], 0, [[-5, -4], [5, -4], [5, 0], [8, 0], [8, 4], [6, 4], [6, 7], [2, 7], [2, 4], [-5, 4]], id="side-by-side"),
        pytest.param(
            [WING | {"offset": -4}, WING | {"side": "front", "offset": 4}], 0, [[-5, -4], [5, -4], [5, 2], [8, 2], [8, 6], [6, 6], [6, 7], [2, 7], [2, 4], [-5, 4]], id="overlapping",
        ),
        pytest.param([WING | {"offset": -7}], 0, [-5, -4, 5, 4], id="standing-apart"),
        pytest.param([WING | {"offset": -6}], 0, [-5, -4, 5, 4], id="touching-with-a-corner"),
        pytest.param([WING], 1, [-5, -4, 5, 4], id="lower-than-the-floor"),
        pytest.param([WING | {"floors": 3, "offset": 2}], 1, [[-5, -4], [8, -4], [8, 0], [5, 0], [5, 4], [-5, 4]], id="higher-than-the-house"),
        pytest.param([WING | {"floors": None, "offset": 2}], 1, [[-5, -4], [8, -4], [8, 0], [5, 0], [5, 4], [-5, 4]], id="as-high-as-the-house"),
    ],
)
def test_outline_of_a_floor(wings: list[dict[str, Any]], floor: int, outline: list[Any]) -> None:
    """At first the whole floor is one room: the house, and the wings that reach up to it and stand against it."""
    assert _plan(HOUSE | {"wings": wings}, floor=floor) == {"rooms": {"room-1": outline}, "doors": [], "problems": []}


# The hall on the left; on the right two rooms with a wall between them that ends at the hall's
THREE = (["wall", [1, 0], "z"], ["wall", [3, 1], "x"])
# Two walls that cross
FOUR = (["wall", [0, 0], "z"], ["wall", [-2, 0], "x"], ["wall", [2, 0], "x"])
# A wall from side to side, one that ends at it from behind and one from the front
OFFSET = (["wall", [0, 0], "x"], ["wall", [-1, -2], "z"], ["wall", [1, 2], "z"])
# The whole floor but its corner on the right in front
CORNERED = [[-5, -4], [5, -4], [5, 1], [1, 1], [1, 4], [-5, 4]]


@pytest.mark.parametrize(
    ("wings", "steps", "rooms"),
    [
        pytest.param([], [["wall", [1, 0], "z"]], [[-5, -4, 1, 4], [1, -4, 5, 4]], id="divided"),
        pytest.param([], [["wall", [4.9, 0], "z"]], [[-5, -4, 5, 4]], id="refused-where-it-leaves-no-room"),
        pytest.param([], THREE, [[-5, -4, 1, 4], [1, -4, 5, 1], [1, 1, 5, 4]], id="divided-again"),
        pytest.param([], [["corner", [1, 1], "right", "front"]], [CORNERED, [1, 1, 5, 4]], id="round-a-corner"),
        pytest.param([WING], [["wall", [5, 0], "z"]], [[-5, -4, 5, 4], [5, -2, 8, 2]], id="between-house-and-wing"),
        pytest.param([], [*THREE, ["remove", [1, -2]]], [CORNERED, [1, 1, 5, 4]], id="taken-out"),
        pytest.param([], [*THREE, ["remove", [3, 1]], ["remove", [1, 0]]], [[-5, -4, 5, 4]], id="all-taken-out"),
        pytest.param([], [*THREE, ["move", [1, -2], 1]], [[-5, -4, 2, 4], [2, -4, 5, 1], [2, 1, 5, 4]], id="moved-with-the-wall-that-ends-at-it"),
        pytest.param([], [*THREE, ["move", [1, -2], 3.9]], [[-5, -4, 1, 4], [1, -4, 5, 1], [1, 1, 5, 4]], id="not-moved-where-no-room-is-left"),
        pytest.param([], [*FOUR, ["move", [-2, 0], 1]], [[-5, -4, 0, 1], [-5, 1, 0, 4], [0, -4, 5, 1], [0, 1, 5, 4]], id="moved-on-both-sides-of-a-crossing"),
        pytest.param(
            [WING], [["wall", [5, 0], "z"], ["move", [5, 0], -1]], [[[-5, -4], [5, -4], [5, -2], [4, -2], [4, 2], [5, 2], [5, 4], [-5, 4]], [4, -2, 8, 2]], id="moved-from-the-wing-into-the-house",
        ),
        pytest.param([], [*OFFSET, ["move", [1, 2], -3]], [[-5, -4, -1, 0], [-1, -4, 5, 0], [-5, 0, -2, 4], [-2, 0, 5, 4]], id="moved-past-the-end-of-another"),
        pytest.param(
            [], [*OFFSET, ["move", [1, 2], -3], ["remove", [-1.5, 0]]],
            [[[-5, -4], [-1, -4], [-1, 0], [5, 0], [5, 4], [-2, 4], [-2, 0], [-5, 0]], [-1, -4, 5, 0], [-5, 0, -2, 4]], id="and-the-short-piece-between-them-taken-out",
        ),
        # It would leave a niche of 10 cm beside the outer wall, which is 36 cm thick
        pytest.param(
            [WING | {"offset": -4}], [["corner", [5.1, 3.7], "front", "right"]], [[[-5, -4], [5, -4], [5, 2], [8, 2], [8, 6], [5, 6], [5, 4], [-5, 4]]], id="refused-where-it-leaves-a-niche-within-the-outer-wall",
        ),
    ],
)
def test_walls(wings: list[dict[str, Any]], steps: list[list[Any]], rooms: list[Any]) -> None:
    """Put, moved and taken out: the rooms fill the floor, without gaps, nowhere on top of each other, and without spikes."""
    plan = _plan(HOUSE | {"wings": wings}, *steps)

    assert sorted(plan["rooms"].values(), key=str) == sorted(rooms, key=str)
    assert plan["problems"] == []


@pytest.mark.parametrize(
    ("steps", "rooms"),
    [
        # A wall from side to side, two rooms behind it and two in front
        pytest.param([["part", [-3, 0], 1, [-3, 2]]], [[-5, -4, -1, 1], [[-1, -4], [5, -4], [5, 0], [1, 0], [1, 1], [-1, 1]], [-5, 1, 1, 4], [1, 0, 5, 4]], id="at-the-room-in-front"),
        pytest.param([["part", [-3, 0], 1, [-3, -2]]], [[-5, -4, -1, 1], [-1, -4, 5, 0], [[-5, 1], [-1, 1], [-1, 0], [1, 0], [1, 4], [-5, 4]], [1, 0, 5, 4]], id="at-the-room-behind"),
        pytest.param([["part", [-3, 0], -1, [-3, 2]], ["part", [-3, -1], 1, [-3, 2]]], [[-5, -4, -1, 0], [-1, -4, 5, 0], [-5, 0, 1, 4], [1, 0, 5, 4]], id="and-back-again"),
    ],
)
def test_part_of_a_wall_moved(steps: list[list[Any]], rooms: list[Any]) -> None:
    """The rest of the wall stays, also where a room only meets the end of the part."""
    plan = _plan(HOUSE, *OFFSET, *steps)
    assert sorted(plan["rooms"].values(), key=str) == sorted(rooms, key=str)
    assert plan["problems"] == []


def test_part_of_a_wall_keeps_what_is_told_of_it() -> None:
    """Both parts stay as thick as the wall was, the opening beside the part stays where it is, and a door goes along. At 10 cm the faces of wall and opening lie in one line."""
    steps = [*OFFSET, ["thick", [-3, 0], 0.2], ["open", [3, 0]], ["door", [-3, 0]], ["part", [-3, 0], 0.1, [-3, 2]]]
    code = "const plan = plans.edited(house, steps, 0); return [plans.told(house, plan).problems, plan.walls.map(({ at, thickness }) => [at[1], thickness]), plan.unwalled, plan.doors[0].at]"
    problems, walls, unwalled, door = js(code, house=HOUSE, steps=steps)
    assert problems == []
    assert sorted(walls) == [[0, 0.2], [0.1, 0.2]]
    assert unwalled == [[3, 0]]
    assert door == [-3, 0.1]


@pytest.mark.parametrize(
    ("steps", "rooms"),
    [
        pytest.param([["name", [0, 0], "Living"], ["wall", [1, 0], "z"]], {"Living": [-5, -4, 1, 4], "room-2": [1, -4, 5, 4]}, id="the-larger-part-keeps-it"),
        pytest.param([["wall", [1, 0], "z"], ["name", [3, 0], "Kitchen"], ["remove", [1, 0]]], {"Kitchen": [-5, -4, 5, 4]}, id="two-rooms-keep-the-one-there-is"),
        pytest.param([*THREE, ["name", [-3, 0], "Hall"], ["name", [3, 0], "Bath"], ["remove", [1, 0]]], {"Hall": CORNERED, "room-3": [1, 1, 5, 4]}, id="of-two-the-larger-room-s"),
    ],
)
def test_names_of_rooms(steps: list[list[Any]], rooms: dict[str, Any]) -> None:
    """What becomes of a room's name when it is divided or joined with another."""
    assert _plan(HOUSE, *steps) == {"rooms": rooms, "doors": [], "problems": []}


@pytest.mark.parametrize(
    ("wings", "points", "faces"),
    [
        pytest.param([], [[-5, -4], [5, -4], [5, 4], [-5, 4]], [[-4.64, -3.64], [4.64, -3.64], [4.64, 3.64], [-4.64, 3.64]], id="outer-walls"),
        pytest.param([], [[-5, -4], [1, -4], [1, 4], [-5, 4]], [[-4.64, -3.64], [0.94, -3.64], [0.94, 3.64], [-4.64, 3.64]], id="a-wall-between-rooms"),
        pytest.param([], [[-5, -4], [1, -4], [1, 4], [-5, 4], [-5, -4]], [[-4.64, -3.64], [0.94, -3.64], [0.94, 3.64], [-4.64, 3.64]], id="first-corner-given-again"),
        # On the right the wall to the wing, then the outer wall straight on
        pytest.param(
            [WING | {"offset": 2}], [[-5, -4], [5, -4], [5, 4], [-5, 4]], [[-4.64, -3.64], [4.94, -3.64], [4.94, 0], [4.64, 0], [4.64, 3.64], [-4.64, 3.64]], id="thinner-then-thicker",
        ),
        # The wall to the wing a centimetre inside the line of the outer walls
        pytest.param(
            [WING], [[-5, -4], [5, -4], [5, -2], [4.99, -2], [4.99, 2], [5, 2], [5, 4], [-5, 4]],
            [[-4.64, -3.64], [4.64, -3.64], [4.64, -2.06], [4.93, -2.06], [4.93, 2.06], [4.64, 2.06], [4.64, 3.64], [-4.64, 3.64]], id="a-centimetre-beside-the-outer-walls",
        ),
        # The wall to the wing leans by 10 cm: its face and the outer wall's would only meet metres away
        pytest.param(
            [WING], [[-5, -4], [5, -4], [5, -2], [4.9, 2], [5, 2], [5, 4], [-5, 4]],
            [[-4.64, -3.64], [4.64, -3.64], [4.64, -2], [4.94, -2.001], [4.838, 2.06], [4.64, 2.06], [4.64, 3.64], [-4.64, 3.64]], id="leaning-a-little",
        ),
    ],
)
def test_faces_of_the_walls(wings: list[dict[str, Any]], points: list[list[float]], faces: list[list[float]]) -> None:
    """What is left of a room between its walls, 36 cm the outer ones and 12 cm those between rooms, also where one goes over into the other."""
    code = """
    const { outline, outer, inner } = rooms.shellOf(house, 0);
    return plans.shown(rooms.clearOutline(points, outline, outer, inner));
    """
    assert js(code, house=HOUSE | {"wings": wings}, points=points) == faces


@pytest.mark.parametrize(
    ("house", "wings", "faces"),
    [
        pytest.param({"left": 0.24}, [], [[-4.76, -3.64], [4.64, -3.64], [4.64, 3.64], [-4.76, 3.64]], id="a-side-of-the-house"),
        # The back wall goes over into that of the wing, which is 24 cm: the face steps where the wing begins
        pytest.param(
            {}, [WING | {"offset": 2, "outer_walls": {"right": 0.24}}],
            [[-4.64, -3.64], [5, -3.64], [5, -3.76], [7.64, -3.76], [7.64, -0.36], [4.64, -0.36], [4.64, 3.64], [-4.64, 3.64]], id="a-side-of-a-flush-wing",
        ),
    ],
)
def test_outer_walls_of_their_own_thickness(house: dict[str, float], wings: list[dict[str, Any]], faces: list[list[float]]) -> None:
    """A facade against a neighbour's house is thinner than the others; the outside stays where it is."""
    code = """
    const { outline, outer, inner } = rooms.shellOf(house, 0);
    return plans.shown(rooms.clearOutline(outline, outline, outer, inner));
    """
    assert js(code, house=HOUSE | {"wings": wings, "outer_walls": house}) == faces


# Two walls 4 m apart from side to side, and one between them for a door
BETWEEN = (["wall", [-2, 0], "z"], ["wall", [2, 0], "z"], ["wall", [0, 0], "x"])


@pytest.mark.parametrize(
    ("steps", "doors"),
    [
        pytest.param([*BETWEEN, ["door", [0.3, 0.1]]], [[0.3, 0, 0.9]], id="where-it-was-put"),
        # Half of the wall there is 6 cm, and 3 cm more stay free
        pytest.param([*BETWEEN, ["door", [-1.9, 0]]], [[-1.46, 0, 0.9]], id="clear-of-the-wall-at-the-end"),
        pytest.param([["wall", [-0.45, 0], "z"], ["wall", [0.45, 0], "z"], ["wall", [0, 0], "x"], ["door", [0, 0]]], [[0, 0, 0.72]], id="narrower-in-a-short-wall"),
        pytest.param([["wall", [-0.3, 0], "z"], ["wall", [0.3, 0], "z"], ["wall", [0, 0], "x"], ["door", [0, 0]]], [], id="none-in-a-wall-too-short"),
        pytest.param([*BETWEEN, ["door", [0, 0]], ["wall", [0.2, 2], "z"]], [[-0.34, 0, 0.9]], id="pushed-aside-by-a-new-wall"),
        pytest.param([["wall", [1, 0], "z"], ["door", [1, -3.9]]], [[1, -3.16, 0.9]], id="clear-of-the-outer-wall"),
        pytest.param([*BETWEEN, ["door", [1, 0]], ["move", [2, 1], -0.8]], [[0.66, 0, 0.9]], id="pushed-aside-by-a-moved-wall"),
        pytest.param([*BETWEEN, ["door", [1, 0]], ["move", [2, 1], -1]], [[0.46, 0, 0.9]], id="pushed-aside-by-a-wall-moved-onto-its-middle"),
        pytest.param([*BETWEEN, ["door", [1, 0]], ["move", [2, 1], -1.5]], [[-0.04, 0, 0.9]], id="pushed-aside-by-a-wall-moved-past-it"),
        pytest.param([*BETWEEN, ["door", [1, 0]], ["move", [1, 0], 0.5]], [[1, 0.5, 0.9]], id="going-with-its-wall"),
        pytest.param([*BETWEEN, ["door", [1, 0]], ["remove", [1, 0]]], [], id="gone-with-its-wall"),
        pytest.param([*BETWEEN, ["door", [1, 0]], ["remove", [2, 1]]], [[1, 0, 0.9]], id="left-alone-by-others"),
    ],
)
def test_doors(steps: list[list[Any]], doors: list[list[float]]) -> None:
    """A door stays between its two rooms and clear of the walls at the ends of its own."""
    plan = _plan(HOUSE, *steps)

    assert plan["doors"] == doors
    assert plan["problems"] == []


@pytest.mark.parametrize(
    ("steps", "walls"),
    [
        pytest.param([*THREE, ["thick", [1, 3], 0.24]], [[1, -1.5, 0.24]], id="the-whole-wall"),
        pytest.param([*THREE, ["thick", [1, 3], 0.24], ["thick", [1, -3], 0.07]], [[1, -1.5, 0.07]], id="another-one-in-its-place"),
        pytest.param([*THREE, ["thick", [1, 3], 0.24], ["thick", [1, 0], None]], [], id="as-the-others-again"),
        pytest.param([*THREE, ["thick", [1, 3], 0.24], ["move", [1, 0], -1]], [[0, -1.5, 0.24]], id="moved"),
        pytest.param([*THREE, ["thick", [3, 1], 0.24], ["move", [1, 0], -1]], [[2.5, 1, 0.24]], id="longer-with-the-wall-it-ends-at"),
        pytest.param([*THREE, ["thick", [1, 3], 0.24], ["wall", [-2, -1.5], "x"]], [[1, -0.25, 0.24]], id="another-one-ends-at-its-middle"),
        pytest.param([*THREE, ["thick", [1, 3], 0.24], ["remove", [1, -2]]], [[1, 2.5, 0.24]], id="a-part-taken-out"),
        pytest.param([*THREE, ["thick", [3, 1], 0.24], ["remove", [3, 1]]], [], id="taken-out"),
        pytest.param(
            [["wall", [-2, 0], "z"], ["wall", [2, 0], "z"], *(["wall", [x, 0], "x"] for x in (-3, 0, 3)), ["thick", [0, 0], 0.24], ["remove", [0, 0]]],
            [[-3.5, 0, 0.24], [3.5, 0, 0.24]], id="its-middle-taken-out",
        ),
        pytest.param([["wall", [-4.2, 0], "z"], ["thick", [-4.2, 0], 0.6]], [], id="refused-where-it-leaves-no-room"),
    ],
)
def test_inner_walls_of_their_own_thickness(steps: list[list[Any]], walls: list[list[float]]) -> None:
    """It counts for the whole wall as far as it runs straight on, and stays with it whatever is done to the plan."""
    code = """
    const plan = plans.edited(house, steps);
    return [(plan.walls ?? []).map(({ at, thickness }) => [...at, thickness]), plans.problems(house, 0, plan)];
    """
    assert js(code, house=HOUSE, steps=steps) == [walls, []]


@pytest.mark.parametrize(
    ("steps", "unwalled", "doors"),
    [
        pytest.param([*THREE, ["open", [3, 1]]], [[3, 1]], [], id="one-stretch"),
        pytest.param([*THREE, ["open", [1, 3]]], [[1, 2.5]], [], id="only-as-far-as-the-next-wall"),
        pytest.param([*THREE, ["door", [3, 1]], ["open", [3, 1]]], [[3, 1]], [], id="a-door-in-it-is-gone"),
        pytest.param([*THREE, ["open", [3, 1]], ["door", [3, 1]]], [[3, 1]], [], id="none-gets-into-it"),
        pytest.param([*THREE, ["open", [3, 1]], ["open", [3, 1], False]], [], [], id="walled-again"),
        pytest.param([*THREE, ["open", [3, 1]], ["move", [3, 1], 0.5]], [[3, 1.5]], [], id="moved"),
        pytest.param([*THREE, ["open", [3, 1]], ["move", [1, 0], -4]], [[1, 1]], [], id="much-longer-with-the-wall-it-ends-at"),
        pytest.param([*THREE, ["open", [3, 1]], ["wall", [3, 3], "z"]], [[4, 1], [2, 1]], [], id="another-one-ends-at-it"),
        pytest.param([*THREE, ["open", [3, 1]], ["remove", [3, 1]]], [], [], id="joined-to-one-room"),
        pytest.param([*THREE, ["thick", [3, 1], 0.24], ["open", [3, 1]], ["open", [3, 1], False], ["door", [3, 1]]], [], [[3, 1, 0.9]], id="as-thick-as-before-again"),
    ],
)
def test_rooms_without_a_wall_between_them(steps: list[list[Any]], unwalled: list[list[float]], doors: list[list[float]]) -> None:
    """An open kitchen stays a room of its own, up to the middle of where the wall was, whatever else is done to the plan."""
    code = """
    const plan = plans.edited(house, steps);
    return { unwalled: plan.unwalled ?? [], ...plans.told(house, plan) };
    """
    plan = js(code, house=HOUSE, steps=steps)
    assert sorted(plan["unwalled"]) == sorted(unwalled)
    assert plan["doors"] == doors
    assert plan["problems"] == []


def test_a_thick_wall_takes_its_place() -> None:
    """Half of it on each side: from the rooms, from a door beside it, and stairs that lean on it make way."""
    code = """
    const plan = { ...plans.edited(house, steps), stairs: [{ corners: [[-3.06, 1], [-2.06, 3.5]] }] };
    const shell = rooms.shellOf(house, 0);
    const next = rooms.thickenWall(plan, shell, { a: [-2, 0], b: [-2, 4] }, 0.3);
    const { inner } = rooms.shellFor(next, shell);
    return [next.doors[0].at, next.stairs[0].corners, plans.shown(rooms.clearOutline(next.rooms.find((room) => rooms.inside(room.points, [-3, 0])).points, shell.outline, shell.outer, inner))];
    """
    steps = [*BETWEEN, ["door", [-1.45, 0]]]
    assert js(code, house=HOUSE, steps=steps) == [[-1.37, 0], [[-3.15, 1], [-2.15, 3.5]], [[-4.64, -3.64], [-2.15, -3.64], [-2.15, 3.64], [-4.64, 3.64]]]


def _room(name: str, x0: float, z0: float, x1: float, z1: float) -> dict[str, Any]:
    return {"id": name.lower(), "name": name, "points": [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]}


# Living room and kitchen in the house, the study in the wing beside the kitchen; a door between each two
ROOMS = [_room("Living", -5, -4, 1, 4), _room("Kitchen", 1, -4, 5, 4), _room("Study", 5, -2, 8, 2)]
HOME = HOUSE | {"wings": [WING], "plans": [{"floor": 0, "rooms": ROOMS, "doors": [{"at": [1, 1]}, {"at": [5, 0]}]}]}
LIVING, KITCHEN, STUDY = [-5, -4, 1, 4], [1, -4, 5, 4], [5, -2, 8, 2]


def _changed(home: dict[str, Any], change: dict[str, Any], **options: Any) -> list[dict[str, Any]]:
    """The first plan of a building once its outside has changed, and once that is taken back."""
    code = """
    const after = { ...home, ...change };
    const now = rooms.refitPlans(home, after, options);
    const back = rooms.refitPlans({ ...after, plans: now }, { ...home, plans: now });
    return [plans.told(after, now[0]), plans.told(home, back[0])];
    """
    return js(code, home=home, change=change, options=options)


@pytest.mark.parametrize(
    ("change", "living", "kitchen", "study", "doors"),
    [
        pytest.param({"width": 12}, [-6, -4, 1, 4], [1, -4, 6, 4], [6, -2, 9, 2], [[1, 1], [6, 0]], id="house-wider"),
        pytest.param({"width": 8}, [-4, -4, 1, 4], [1, -4, 4, 4], [4, -2, 7, 2], [[1, 1], [4, 0]], id="house-narrower"),
        pytest.param({"depth": 10}, [-5, -5, 1, 5], [1, -5, 5, 5], STUDY, [[1, 1], [5, 0]], id="house-deeper"),
        pytest.param({"depth": 5}, [-5, -2.5, 1, 2.5], [1, -2.5, 5, 2.5], STUDY, [[1, 1], [5, 0]], id="house-less-deep"),
        pytest.param({"wings": [WING | {"width": 5}]}, LIVING, KITCHEN, [5, -2.5, 8, 2.5], [[1, 1], [5, 0]], id="wing-wider"),
        pytest.param({"wings": [WING | {"depth": 4}]}, LIVING, KITCHEN, [5, -2, 9, 2], [[1, 1], [5, 0]], id="wing-deeper"),
        pytest.param({"wings": [WING | {"offset": 1}]}, LIVING, KITCHEN, [5, -3, 8, 1], [[1, 1], [5, -1]], id="wing-moved"),
        pytest.param({"wings": [WING | {"offset": 2}]}, LIVING, KITCHEN, [5, -4, 8, 0], [[1, 1], [5, -2]], id="wing-flush-with-the-back"),
        pytest.param({"wings": [WING | {"side": "left"}]}, LIVING, KITCHEN, [-8, -2, -5, 2], [[1, 1], [-5, 0]], id="wing-on-the-other-side"),
        pytest.param({"wings": [WING | {"side": "front", "offset": 2.5}]}, LIVING, KITCHEN, [0.5, 4, 4.5, 7], [[1, 1], [2.5, 4]], id="wing-round-the-corner"),
        pytest.param({"width": 12, "wings": [WING | {"offset": 1, "depth": 4}]}, [-6, -4, 1, 4], [1, -4, 6, 4], [6, -3, 10, 1], [[1, 1], [6, -1]], id="all-at-once"),
    ],
)
def test_rooms_go_with_the_house(change: dict[str, Any], living: list[float], kitchen: list[float], study: list[float], doors: list[list[float]]) -> None:
    """Walls on the outside go with the part of the house they belong to, the others stay; taken back, all is where it was."""
    now, back = _changed(HOME, change)

    assert now == {"rooms": {"Living": living, "Kitchen": kitchen, "Study": study}, "doors": [[*at, 0.9] for at in doors], "problems": []}
    assert back == {"rooms": {"Living": LIVING, "Kitchen": KITCHEN, "Study": STUDY}, "doors": [[1, 1, 0.9], [5, 0, 0.9]], "problems": []}


def test_thick_walls_go_with_the_house() -> None:
    """The one to the wing goes with the wing, the other stays, and so do places without a wall; without the wing its wall is none between rooms."""
    walls = [{"at": [1, 0], "thickness": 0.24}, {"at": [5, 0], "thickness": 0.3}]
    home = HOME | {"plans": [HOME["plans"][0] | {"doors": [], "walls": walls, "unwalled": [[1, 1], [5, 1]]}]}
    code = """
    return changes.map((change) => {
      const after = { ...home, ...change };
      const [plan] = rooms.refitPlans(home, after);
      return [plan.walls.map(({ at, thickness }) => [...at, thickness]), plan.unwalled, plans.problems(after, 0, plan)];
    });
    """
    changes = [{"width": 12}, {"wings": [WING | {"side": "front", "offset": 2.5}]}, {"wings": []}, {"inner_wall": 0.1}]
    assert js(code, home=home, changes=changes) == [
        [[[1, 0, 0.24], [6, 0, 0.3]], [[1, 0], [6, 0]], []], [[[1, 0, 0.24], [2.75, 4, 0.3]], [[1, 0], [0.75, 4], [2.75, 4]], []],
        [[[1, 0, 0.24]], [[1, 0]], []], [[[1, 0, 0.24], [5, 0, 0.3]], [[1, 1], [5, 1]], []],
    ]


def test_a_wing_taken_away_and_built_again() -> None:
    """Its room and its door go with it. A new wing is a room of its own."""
    gone, back = _changed(HOME, {"wings": []})

    assert gone == {"rooms": {"Living": LIVING, "Kitchen": KITCHEN}, "doors": [[1, 1, 0.9]], "problems": []}
    assert back == {"rooms": {"Living": LIVING, "Kitchen": KITCHEN, "room-3": STUDY}, "doors": [[1, 1, 0.9]], "problems": []}


def test_room_of_a_new_wing_named_after_it() -> None:
    """What the user called the wing is what its room is called."""
    home = HOUSE | {"plans": [{"floor": 0, "rooms": ROOMS[:2]}]}

    assert _changed(home, {"wings": [WING | {"name": "Annex"}]})[0]["rooms"] == {"Living": LIVING, "Kitchen": KITCHEN, "Annex": STUDY}


def test_a_wing_gets_another_floor() -> None:
    """Up there it is a room of its own, and gone again with its floor. Below nothing changes."""
    upstairs = {"floor": 1, "rooms": ROOMS[:2], "doors": [{"at": [1, 1]}]}
    now, back = _changed(HOME | {"plans": [upstairs]}, {"wings": [WING | {"floors": 2}]})

    assert now == {"rooms": {"Living": LIVING, "Kitchen": KITCHEN, "room-3": STUDY}, "doors": [[1, 1, 0.9]], "problems": []}
    assert back == {"rooms": {"Living": LIVING, "Kitchen": KITCHEN}, "doors": [[1, 1, 0.9]], "problems": []}
    assert _changed(HOME, {"wings": [WING | {"floors": 2}]})[0] == _changed(HOME, {})[0]


@pytest.mark.parametrize(
    ("change", "options", "living", "kitchen"),
    [
        # The wall at x = 1 would stand outside
        pytest.param({"width": 2}, {}, [-1, -4, 0.2, 4], [0.2, -4, 1, 4], id="too-narrow-for-where-the-wall-was"),
        pytest.param({"width": 11}, {"stretch": True}, [-5.5, -4, 1.1, 4], [1.1, -4, 5.5, 4], id="a-size-that-is-corrected"),
    ],
)
def test_rooms_in_proportion(change: dict[str, Any], options: dict[str, Any], living: list[float], kitchen: list[float]) -> None:
    """Rooms shrink together before one of them is lost; and all of them grow where the user corrects a size."""
    home = HOUSE | {"plans": [{"floor": 0, "rooms": ROOMS[:2], "doors": []}]}
    assert _changed(home, change, **options)[0] == {"rooms": {"Living": living, "Kitchen": kitchen}, "doors": [], "problems": []}


# Two wings in front and on the right, and two on the right that reach into each other: what they share is the first one's
FRONT, ONE, TWO = WING | {"side": "front"}, WING | {"offset": -1}, WING | {"offset": -3, "depth": 2}
WHOLE, LEFT = _room("House", -5, -4, 5, 4), WING | {"side": "left"}
# A wall through a wing on the left and the house, a centimetre further in front there: so a corrected depth leaves it
STEPPED = [
    {"id": "back", "points": [[-8, -2], [-5, -2], [-5, -4], [5, -4], [5, 1.01], [-5, 1.01], [-5, 1], [-8, 1]]},
    {"id": "front", "points": [[-8, 1], [-5, 1], [-5, 1.01], [5, 1.01], [5, 4], [-5, 4], [-5, 2], [-8, 2]]},
]


@pytest.mark.parametrize(
    ("wings", "rooms", "changed"),
    [
        pytest.param([WING, FRONT], [WHOLE, _room("One", 5, -2, 8, 2), _room("Two", -2, 4, 2, 7)], [WING | {"offset": -3}, FRONT | {"offset": 4}], id="two-wings-now-in-each-other-s-way"),
        pytest.param([ONE, TWO], [WHOLE, _room("One", 5, -1, 8, 3), _room("Two", 5, 3, 7, 5)], [ONE | {"side": "front", "offset": 4}, TWO], id="and-another-place-now-open"),
        pytest.param([LEFT], STEPPED, [LEFT, FRONT], id="a-step-of-a-centimetre-and-a-new-wing"),
    ],
)
def test_no_two_rooms_in_one_place(wings: list[dict[str, Any]], rooms: list[dict[str, Any]], changed: list[dict[str, Any]]) -> None:
    """Where a change would put rooms on top of each other, one of them makes way."""
    home = HOUSE | {"wings": wings, "plans": [{"floor": 0, "rooms": rooms}]}
    code = "return [plans.problems(home, 0, home.plans[0]), plans.problems(after, 0, rooms.refitPlans(home, after)[0])]"

    assert js(code, home=home, after=home | {"wings": changed}) == [[], []]


def test_a_door_takes_another_wall_between_its_rooms() -> None:
    """The wall goes round a corner. Where the house gets narrower, one of its two stretches has no room for the door any more."""
    code = """
    const plan = plans.edited(house, [["corner", [3, 3], "right", "back"], ["door", [4, 3]]]);
    const after = { ...house, width: 7.3 };
    return [plan, ...rooms.refitPlans({ ...house, plans: [plan] }, { ...after, plans: [plan] })].map(({ doors }) => doors.map(({ at }) => at));
    """
    assert js(code, house=HOUSE) == [[[4, 3]], [[3, 2.46]]]


def test_a_slanted_wall() -> None:
    """The rooms beside it fill the floor too, and go with the house when that gets wider."""
    code = """
    const plan = rooms.divide(rooms.planOf(house, 0), rooms.shellOf(house, 0), 0, [[-1, -4], [1, 4]]);
    const [wider] = rooms.refitPlans({ ...house, plans: [plan] }, { ...house, width: 12, plans: [plan] });
    return [plans.told(house, plan), plans.told({ ...house, width: 12 }, wider)];
    """
    plan, wider = js(code, house=HOUSE)

    assert plan == {"rooms": {"room-1": [[-1, -4], [5, -4], [5, 4], [1, 4]], "room-2": [[-5, -4], [-1, -4], [1, 4], [-5, 4]]}, "doors": [], "problems": []}
    assert wider == {"rooms": {"room-1": [[-1, -4], [6, -4], [6, 4], [1, 4]], "room-2": [[-6, -4], [-1, -4], [1, 4], [-6, 4]]}, "doors": [], "problems": []}


@pytest.mark.parametrize(
    ("floor", "sill", "height", "floors"),
    [
        pytest.param(0, 0.9, 1.3, [0], id="downstairs"),
        pytest.param(1, 0.9, 1.3, [1], id="upstairs"),
        pytest.param(0, 0.5, 4.0, [0, 1], id="beside-the-stairs"),
        pytest.param(0, 0.9, 1.95, [0], id="five-centimetres-into-the-next-floor"),
    ],
)
def test_windows_on_every_floor_they_reach(floor: int, sill: float, height: float, floors: list[int]) -> None:
    """One beside the stairs is in the walls of both floors, 2.8 m high each."""
    house = HOUSE | {"openings": [{"facade": "front", "type": "window", "floor": floor, "offset": 1, "width": 1, "sill": sill, "height": height}]}
    code = "return [0, 1].map((level) => rooms.planOpenings(house, level).filter(({ index }) => index === 0).map(({ a, b }) => [a, b]))"

    assert js(code, house=house) == [[[[0.5, 4], [1.5, 4]]] * (level in floors) for level in (0, 1)]


@pytest.mark.parametrize(
    ("side", "floor", "free"),
    [
        pytest.param("front", 0, [[-5, 5]], id="no-wing-there"),
        pytest.param("right", 0, [[-4, -2], [2, 4]], id="beside-the-wing"),
        pytest.param("right", 1, [[-4, 4]], id="above-the-wing"),
        pytest.param("back", 0, [[3, 5]], id="beside-two-wings-side-by-side"),
        pytest.param("left", 0, [], id="behind-a-wing-as-long"),
    ],
)
def test_free_stretches_of_a_facade(side: str, floor: int, free: list[list[float]]) -> None:
    """Where no wing stands against it, in metres from its middle, to the right seen from outside."""
    back = [WING | {"side": "back", "offset": -3}, WING | {"side": "back", "offset": 1}]
    house = HOUSE | {"wings": [WING, *back, WING | {"side": "left", "width": 9}]}

    assert js("return openings.stretches(house, side, floor)", house=house, side=side, floor=floor) == free


@pytest.mark.parametrize(
    ("width", "wished", "offset"),
    [
        pytest.param(1.2, 3, 3, id="where-it-is-wished"),
        pytest.param(1.2, 0.5, 2.6, id="beside-the-wing"),
        pytest.param(1.2, -9, -3.4, id="within-the-facade"),
        pytest.param(3, 0.5, 3, id="too-wide-in-the-middle-of-the-nearest"),
    ],
)
def test_nearest_place_on_a_facade(width: float, wished: float, offset: float) -> None:
    """On the right, where the wing leaves 2 m free at both ends."""
    assert js("return openings.placeOn(house, 'right', 0, width, wished)", house=HOUSE | {"wings": [WING]}, width=width, wished=wished) == offset


@pytest.mark.parametrize(
    ("facade", "end", "gap", "offset"),
    [
        pytest.param("front", 0, 1.0, -3.4, id="from-the-left"),
        pytest.param("front", 1, 1.0, 3.4, id="from-the-right"),
        pytest.param("left", 0, 0, -3.4, id="in-the-corner"),
        pytest.param("left", 0, 1.135, -2.265, id="to-the-millimetre"),
    ],
)
def test_a_window_so_far_from_a_corner(facade: str, end: int, gap: float, offset: float) -> None:
    """The house is 10 m wide and 8 m deep, the window 1.2 m; what was typed is what is told afterwards."""
    code = """
    const placed = { ...opening, offset: openings.offsetFrom(house, opening, end, gap) };
    return [placed.offset, openings.cornerGaps(house, placed)[end]];
    """
    assert js(code, house=HOUSE, opening={"facade": facade, "width": 1.2}, end=end, gap=gap) == pytest.approx([offset, gap])


@pytest.mark.parametrize(
    ("side", "looks"),
    [
        pytest.param("front", ["front", "right", "back", "left"], id="in-front"),
        pytest.param("right", ["right", "back", "left", "front"], id="on-the-right"),
        pytest.param("back", ["back", "left", "front", "right"], id="at-the-back"),
        pytest.param("left", ["left", "front", "right", "back"], id="on-the-left"),
    ],
)
def test_where_the_sides_of_a_wing_look(side: str, looks: list[str]) -> None:
    """Its front looks away from the house, whatever side it stands on; told as sides of the house."""
    assert js("return ['front', 'right', 'back', 'left'].map((own) => openings.facing(wing, own))", wing=WING | {"side": side}) == looks


# Everything a plan can have, each once other than what it is without being told
TOLD = {
    "floor": 1, "rooms": [{"id": "a", "name": "Hall", "points": [[0, 0], [4, 0], [4, 4]], "undug": True, "area": "hall", "entities": ["light.hall"]}],
    "doors": [{"at": [1, 0], "type": "glass", "width": 1.2, "height": 2.2, "swing": 3, "glass": {"width": 0.3, "height": 1.5, "bottom": 0.3, "offset": 0.1}}],
    "stairs": [{"corners": [[0, 0], [1, 3]], "form": "half", "up": "left", "turns": "left", "bend": "landing", "flight": 0.8, "risers": 15}],
    "walls": [{"at": [2, 0], "thickness": 0.24}], "unwalled": [[3, 0]],
}


def test_every_change_in_a_plan_is_seen() -> None:
    """The page takes a plan that looks the same for not drawn in and puts back the one from before: one setting left out could not be changed."""
    parts = {"rooms": PlanRoom, "doors": PlanDoor, "stairs": PlanStairs, "walls": PlanWall}
    assert set(TOLD) == set(FloorPlan.model_fields)
    assert {name: set(TOLD[name][0]) for name in parts} == {name: set(model.model_fields) for name, model in parts.items()}
    fewer = [TOLD | {name: []} for name in [*parts, "unwalled"]]
    without = [TOLD | {name: [{key: value for key, value in TOLD[name][0].items() if key != left}]} for name in parts for left in TOLD[name][0]]
    seen = js("return variants.map((plan) => rooms.roomsIn([plan]))", variants=[TOLD, TOLD | {"floor": 0}, *fewer, *without])
    assert len(set(seen)) == len(seen)


@pytest.mark.parametrize("part", [{"width": 0.4}, {"height": 1.4}, {"bottom": 0.4}, {"offset": 0}])
def test_every_change_of_the_glass_is_seen(part: dict[str, float]) -> None:
    """The size and the place of the glass in a door count each."""
    [door] = TOLD["doors"]
    changed = TOLD | {"doors": [door | {"glass": door["glass"] | part}]}
    assert js("return rooms.roomsIn([told]) !== rooms.roomsIn([changed])", told=TOLD, changed=changed)


def test_what_the_check_fills_in_is_no_change() -> None:
    """Saved and read again a plan is the one that was drawn."""
    drawn = {"floor": 0, "rooms": [{"id": "a", "points": [[0, 0], [4, 0], [4, 4]]}], "doors": [{"at": [1, 0]}, {"at": [2, 0], "type": "glass", "glass": {"width": 0.3, "height": 1.5}}], "stairs": [{"corners": [[0, 0], [1, 3]]}]}
    stored = FloorPlan.model_validate(drawn).model_dump(mode="json")
    assert js("return rooms.roomsIn([drawn]) === rooms.roomsIn([stored])", drawn=drawn, stored=stored)


@pytest.fixture(scope="module")
def walk() -> dict[str, Any]:
    """Some hundred random steps and changes in 40 random houses, the same on every run."""
    return js("return chance.run(1, 40)")


def test_nothing_breaks_a_plan(walk: dict[str, Any]) -> None:
    """Whatever is done, in any order. A finding has its seed: chance.run(seed, 1) shows it again."""
    assert walk["found"] == []
    assert walk["done"] > 400


def test_page_and_backend_see_the_same_floor(walk: dict[str, Any]) -> None:
    """The backend takes every plan the page makes, and its hints find nothing in them: both have the same idea of a floor."""
    scene = {"objects": [{"id": f"house-{index}", "kind": "building", **house} for index, house in enumerate(walk["houses"])]}

    assert plan_hints(SiteScene.model_validate(scene)) == []


@pytest.mark.parametrize(
    ("room", "typed", "ends"),
    [
        pytest.param(1, {}, [[1, [2]], [-1, [0]]], id="nothing-typed-the-right-one"),
        pytest.param(1, {"2": 1}, [[-1, [0]], [1, [2]]], id="what-was-typed-stays"),
        pytest.param(1, {"0": 1, "2": 2}, [[-1, [0]], [1, [2]]], id="the-older-one-gives-way"),
        pytest.param(1, {"0": 2, "2": 1}, [[1, [2]], [-1, [0]]], id="the-older-one-on-the-right"),
        pytest.param(1, {"1": 3}, [[1, [2]], [-1, [0]]], id="its-own-size-does-not-count"),
        pytest.param(0, {"1": 1}, [[1, [1]]], id="an-outer-wall-never-moves"),
    ],
)
def test_wall_that_gives_way(room: int, typed: dict[str, int], ends: list[Any]) -> None:
    """A new width moves the wall towards the rooms whose width was typed in longest ago."""
    code = """
      const plan = plans.edited(house, [["wall", [-2, 0], "z"], ["wall", [2, 0], "z"]], 0);
      const shell = rooms.shellFor(plan, rooms.shellOf(house, 0));
      const order = plan.rooms.map((entry, index) => [Math.min(...entry.points.map(([x]) => x)), index]).sort(([a], [b]) => a - b).map(([, index]) => index);
      const walls = rooms.innerWalls(plan, shell.outline);
      const spans = plan.rooms.map(({ points }) => rooms.roomSpan(rooms.clearOutline(points, shell.outline, shell.outer, shell.inner), walls, 0, () => 0.12));
      const found = rooms.giveWay(spans, walls, order[room], (index) => typed[order.indexOf(index)] ?? 0);
      return found.map(({ sign, others }) => [sign, others.map((index) => order.indexOf(index))]);
    """
    assert js(code, house=HOUSE, room=room, typed=typed) == ends
