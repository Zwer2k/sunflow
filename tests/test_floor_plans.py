"""Floor plans on the page (frontend/src/lib/site/rooms.js and openings.js): whatever a user does, the rooms fill their floor.

Most cases have a house of 10 x 8 m, its front at +z, and a wing on its right, 4 m wide and 3 m deep. What has to hold in
every plan is checked in tests/js/plans.mjs, which also knows the steps a user can take in one.
"""

from typing import Any

from js import js, needs_node
import pytest
from sunflow.config.plan_hints import plan_hints
from sunflow.config.site import SiteScene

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
