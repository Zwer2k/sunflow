"""Stairs in a floor plan: their steps and openings, where a click puts them, and what the plan says about them."""

from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node

HOUSE = {
    "width": 9, "depth": 10, "floors": 2, "floor_height": 2.8,
    "wings": [{"side": "right", "offset": 0, "width": 5, "depth": 5, "floors": 1}],
}
HALVES = [
    {"id": "room-1", "name": None, "points": [[-4.5, 0], [4.5, 0], [4.5, 5], [-4.5, 5]]},
    {"id": "room-2", "name": None, "points": [[-4.5, -5], [4.5, -5], [4.5, 0], [-4.5, 0]]},
]
WING = {"id": "room-3", "name": None, "points": [[4.5, -2.5], [9.5, -2.5], [9.5, 2.5], [4.5, 2.5]]}


def _stairs(corners: list[list[float]], **told: Any) -> dict[str, Any]:
    return {"corners": corners, "form": "straight", "up": "back", "turns": "right", "bend": "winders", "flight": None, "risers": None, **told}


def _sized(width: float, depth: float, **told: Any) -> dict[str, Any]:
    return _stairs([[-width / 2, -depth / 2], [width / 2, depth / 2]], **told)


@pytest.mark.parametrize(("stairs", "tread", "area"), [
    pytest.param(_sized(1, 4.2), 0.28, 4.2, id="straight"),
    pytest.param(_sized(2.1, 2.96, form="half", bend="landing", flight=1), 0.28, 6.02, id="half-landing"),
    pytest.param(_sized(2.1, 2.26, form="half", flight=1), 0.279, 4.62, id="half-winders"),
    pytest.param(_sized(2.71, 2.71, form="quarter", flight=1), 0.28, 4.42, id="quarter-winders"),
    pytest.param(_sized(2.6, 3.2, form="quarter", bend="landing", flight=1), 0.271, 4.8, id="quarter-landing"),
    pytest.param(_sized(1.9, 1.9, form="spiral"), 0.216, 2.815, id="spiral"),
])
def test_the_steps_fill_the_flights(stairs: dict[str, Any], tread: float, area: float) -> None:
    """16 risers in a storey of 2.8 m, as deep on the walking line as a building plan gives them, without gaps between them."""
    risers, steps, deep, covered = js("""const { risers, steps, tread } = stairs.stairGeometry(told, 2.8);
    return [risers, steps.length, tread, steps.reduce((sum, { ring }) => sum + rooms.area(ring), 0)];""", told=stairs)
    assert (risers, steps) == (16, 15)
    assert deep == pytest.approx(tread, abs=0.001)
    assert covered == pytest.approx(area, abs=0.02)


def test_the_first_steps_find_room_below_the_ceiling() -> None:
    """The opening of straight stairs begins where a head would touch the ceiling, and reaches to the last step."""
    [[left, back, right, front]] = js("return stairs.stairOpening(told, 2.8)", told=_sized(1, 4.2))
    assert [left, back, right] == pytest.approx([-0.5, -2.1, 0.5])
    # One step of 28 cm is low enough to stay below a ceiling of 30 cm with 2 m of headroom
    assert front == pytest.approx(2.1 - 0.28)


@pytest.mark.parametrize("form", ["straight", "quarter", "half"])
def test_swapping_bottom_and_top_changes_the_ends(form: str) -> None:
    """The lowest step comes to be where the stairs ended, and back again."""
    before, after, again = js("""const ends = (told) => { const { start, end } = stairs.stairGeometry(told, 2.8); return [rooms.middle(...start), rooms.middle(...end)]; };
    return [told, stairs.swapped(told), stairs.swapped(stairs.swapped(told))].map(ends);""", told=_sized(2.7, 2.9, form=form, flight=1))
    assert after == [pytest.approx(place) for place in reversed(before)]
    assert again == [pytest.approx(place) for place in before]


@pytest.mark.parametrize(("size", "form"), [
    pytest.param([1, 4.2], "straight", id="long"), pytest.param([2.71, 2.71], "quarter", id="square"), pytest.param([2.1, 2.96], "half", id="two-flights"),
])
def test_the_drawn_rectangle_settles_the_form(size: list[float], form: str) -> None:
    """Whoever draws the usual size of a form gets that form, leading away from where the drawing began."""
    told = js("return stairs.drawnStairs([0, 0], [size[0], -size[1]], 2.8)", size=size)
    assert (told["form"], told["up"]) == (form, "back")


@pytest.mark.parametrize("room", [
    pytest.param([2.2, 4.0], id="hall"), pytest.param([1.2, 5.2], id="narrow-hall"), pytest.param([4.0, 6.0], id="living-room"),
])
def test_a_click_puts_stairs_that_fit(room: list[float]) -> None:
    """They stay between the walls."""
    told, tight = js("""const [x, z] = [size[0] / 2, size[1] / 2];
    const got = stairs.proposeStairs([[-x, -z], [x, -z], [x, z], [-x, z]], [-x + 0.3, z - 0.4], 2.8);
    return [got.stairs, got.tight];""", size=room)
    assert not tight
    assert all(abs(place) <= size / 2 + 0.001 for corner in told["corners"] for place, size in zip(corner, room, strict=True))


def test_a_click_keeps_doors_free() -> None:
    """Stairs do not stand where people come through a door, if there is room beside it."""
    free = js("""const door = [-2, 1, -1, 2];
    const got = stairs.proposeStairs([[-2, -3], [2, -3], [2, 3], [-2, 3]], [-1.7, 1.5], 2.8, { doors: [door] });
    const [[x0, z0], [x1, z1]] = got.stairs.corners;
    return x0 >= door[2] - 0.001 || x1 <= door[0] + 0.001 || z0 >= door[3] - 0.001 || z1 <= door[1] + 0.001;""")
    assert free


@pytest.mark.parametrize(("stairs", "trouble"), [
    pytest.param(_stairs([[-4.14, -4.64], [-3.14, -1.04]]), None, id="fine"),
    pytest.param(_stairs([[-5, -4.64], [-4, -0.44]]), "outside", id="through-the-outer-wall"),
    pytest.param(_stairs([[6, -1.5], [7, 2]]), "above", id="under-the-roof-of-a-wing"),
    pytest.param(_stairs([[-4.14, -4.64], [-3.14, -0.44]], up="front"), "before", id="lowest-step-at-a-wall"),
    pytest.param(_stairs([[-4.14, -3.64], [-3.14, -1]]), "shallow", id="steps-too-shallow"),
    pytest.param(_stairs([[-4.14, -4.64], [-3.14, -1.2]], risers=12), "steep", id="too-few-steps"),
    pytest.param(_stairs([[1, -2.1], [2, 2.1]]), "wall", id="wall-above-the-opening"),
])
def test_stairs_say_what_does_not_add_up(stairs: dict[str, Any], trouble: str | None) -> None:
    """Only the first thing to put right is named."""
    plans = [{"floor": 0, "rooms": [*HALVES, WING], "doors": [], "stairs": [stairs]}, {"floor": 1, "rooms": HALVES, "doors": [], "stairs": []}]
    assert js("return stairs.stairTrouble(house, 0, told)?.type", house={**HOUSE, "plans": plans}, told=stairs) == trouble


def test_the_opening_is_no_floor() -> None:
    """The floor above has as much less area as the stairs leave open."""
    opening, left = js("""const [box] = stairs.openingsIn(house, 1)[0].boxes;
    return [(box[2] - box[0]) * (box[3] - box[1]), stairs.freeArea([[-4.5, -5], [4.5, -5], [4.5, 0], [-4.5, 0]], stairs.takenOn(house, 1))];""",
    house={**HOUSE, "plans": [{"floor": 0, "rooms": HALVES, "doors": [], "stairs": [_stairs([[-4.14, -4.64], [-3.14, -1.04]])]}]})
    assert opening > 1
    assert left == pytest.approx(45 - opening)


@pytest.mark.parametrize(("ring", "boxes"), [
    pytest.param([[0, 0], [5, 0], [5, 2], [2, 2], [2, 6], [0, 6]], [[1, 1, 3, 4]], id="round-a-corner"),
    pytest.param([[-2, -2], [2, -2], [2, 2], [-2, 2]], [[-1, -1, 1, 1]], id="in-the-middle"),
    pytest.param([[-2, -2], [2, -2], [2, 2], [-2, 2]], [[-1, -1, 1, 0], [-1, 0, 0, 1]], id="two-that-touch"),
    pytest.param([[0, 0], [4, 0], [6, 3], [1, 5]], [[-1, -1, 1.5, 2]], id="slanted"),
])
def test_a_floor_with_openings_has_neither_gaps_nor_overlaps(ring: list[list[float]], boxes: list[list[float]]) -> None:
    """Every place of the outline is in exactly one piece, none of an opening is."""
    wrong = js("""const pieces = rooms.without(ring, boxes);
    const places = Array.from({ length: 6400 }, (_, index) => [-2.0347 + (index % 80) * 0.101, -2.0347 + Math.floor(index / 80) * 0.101]);
    return places.filter((p) => {
      const open = boxes.some(([x0, z0, x1, z1]) => p[0] > x0 && p[0] < x1 && p[1] > z0 && p[1] < z1);
      return pieces.filter((piece) => rooms.inside(piece, p)).length !== (rooms.inside(ring, p) && !open ? 1 : 0);
    });""", ring=ring, boxes=boxes)
    assert wrong == []
