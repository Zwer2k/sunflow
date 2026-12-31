"""A basement under a house in the property scene: its height, rooms, walls and the stairs up from it."""

from typing import Any

from pydantic import ValidationError
import pytest
from sunflow.config.site import SiteScene

from js import js, needs_node

STAIRS = {"corners": [[-1, -2], [0, 2]], "form": "straight", "up": "back"}
ROOMS = [
    {"id": "room-1", "name": "Cellar", "points": [[-5, -4], [1, -4], [1, 4], [-5, 4]]},
    {"id": "room-2", "name": None, "points": [[1, -4], [5, -4], [5, 4], [1, 4]], "undug": True},
]
PLAN = {"floor": -1, "rooms": ROOMS, "doors": [], "stairs": [STAIRS]}
HOUSE = {
    "id": "h", "kind": "building", "x": 0, "z": 0, "rotation": 0, "width": 10, "depth": 8, "floors": 2, "floor_height": 2.8, "plinth": 0.3,
    "roof": {"shape": "gable"}, "basement": {"height": 2.4}, "plans": [PLAN],
}
WITHOUT = HOUSE | {"basement": None}


@needs_node
@pytest.mark.parametrize(("house", "floors", "base"), [pytest.param(HOUSE, [-1, 0, 1], -2.1, id="with"), pytest.param(WITHOUT, [0, 1], None, id="without")])
def test_the_basement_is_the_lowest_floor(house: dict[str, Any], floors: list[int], base: float | None) -> None:
    """It lies its height under the ground floor, and nothing else about the house moves."""
    code = """const all = openings.floorsOf(house);
    return [all, all.includes(-1) ? openings.floorBase(house, -1) : null, openings.floorBase(house, 0), openings.floorBase(house, 1)];"""
    assert js(code, house=house) == [floors, pytest.approx(base), 0.3, pytest.approx(3.1)]


@needs_node
@pytest.mark.parametrize(("house", "openings", "height"), [pytest.param(HOUSE, 1, 2.4, id="with"), pytest.param(WITHOUT, 0, None, id="taken-away")])
def test_stairs_from_the_basement_open_the_ground_floor(house: dict[str, Any], openings: int, height: float | None) -> None:
    """They climb the basement's height; a plan kept of a basement that is gone opens nothing."""
    found = js("return [stairs.openingsIn(house, 0).length, house.basement ? stairs.stairHeight(house, -1) : null]", house=house)
    assert found == [openings, height]


@needs_node
@pytest.mark.parametrize(
    ("basement", "sides", "thick"),
    [
        pytest.param({}, {}, 0.36, id="as-above"),
        pytest.param({"outer_wall": 0.24}, {}, 0.24, id="its-own"),
        pytest.param({"outer_wall": 0.24}, {"left": 0.2}, 0.24, id="its-own-on-every-side"),
    ],
)
def test_basement_walls_may_be_thinner(basement: dict[str, Any], sides: dict[str, float], thick: float) -> None:
    code = "return [-1, 0].map((floor) => rooms.thickAt(rooms.shellOf(house, floor).outer, [-5, 0]))"
    assert js(code, house=HOUSE | {"outer_wall": 0.36, "outer_walls": sides, "basement": basement}) == [thick, sides.get("left", 0.36)]


@needs_node
def test_basement_rooms_go_with_the_house() -> None:
    """A wider house has a wider basement, and what is not dug out stays so."""
    [plan] = js("return rooms.refitPlans(house, { ...house, width: 12 })", house=HOUSE)
    assert [(min(x for x, _ in room["points"]), max(x for x, _ in room["points"]), room.get("undug", False)) for room in plan["rooms"]] == [(-6, 1, False), (1, 6, True)]


@needs_node
def test_a_basement_put_in_and_taken_away() -> None:
    """Taken away it goes with its rooms and stairs; other floors stay as they are."""
    ground = {"floor": 0, "rooms": [], "doors": [], "stairs": []}
    code = "rooms.digBasement(house); const dug = structuredClone(house.basement); rooms.fillBasement(house); return [dug, house.basement, house.plans]"
    assert js(code, house=WITHOUT | {"plans": [PLAN, ground]}) == [{}, None, [ground]]


@needs_node
@pytest.mark.parametrize(
    ("house", "floor", "place", "is_open"),
    [
        pytest.param(HOUSE, 0, (-0.5, -1), True, id="over-the-stairs"),
        pytest.param(HOUSE, 0, (3, 0), False, id="beside-them"),
        pytest.param(WITHOUT, 0, (-0.5, -1), False, id="no-basement"),
        pytest.param(HOUSE, 1, (-0.5, -1), False, id="a-floor-further-up"),
    ],
)
def test_the_ground_is_open_where_stairs_lead_down(house: dict[str, Any], floor: int, place: tuple[float, float], is_open: bool) -> None:
    """Looking into the ground floor one sees down the stairs, not the lawn under the house."""
    assert js("return (await scene.groundUnder(house, floor, place)).open", house=house, floor=floor, place=place) is is_open


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"plans": [PLAN | {"floor": 0}]}, id="undug-above-the-ground"),
        pytest.param({"plans": [PLAN | {"floor": -2}]}, id="a-second-basement"),
        pytest.param({"basement": {"height": 1}}, id="too-low"),
    ],
)
def test_what_a_basement_cannot_be(change: dict[str, Any]) -> None:
    SiteScene.model_validate({"objects": [HOUSE]})
    with pytest.raises(ValidationError):
        SiteScene.model_validate({"objects": [HOUSE | change]})
