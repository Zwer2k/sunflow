"""How bright rooms are on a grey day and when the sun comes in, against values worked out independently and what has to hold."""

from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node

OUTER = 0.36
BEDROOM = (4.0, 5.0)


def _window(**told: Any) -> dict[str, Any]:
    return {"facade": "front", "type": "window", "width": 1.2, "height": 1.3, "sill": 0.9, "offset": 0, **told}


def _house(size: tuple[float, float], openings: list[dict[str, Any]], **told: Any) -> dict[str, Any]:
    """A house of one room, so large between its walls."""
    x, z = (side / 2 + OUTER for side in size)
    used = {opening["facade"] for opening in openings}
    return {
        "id": "h", "kind": "building", "x": 0, "z": 0, "width": 2 * x, "depth": 2 * z, "floors": 1, "floor_height": 2.8, "rotation": 0,
        "roof": {"shape": "flat", "overhang": 0, "parapet": 0}, "openings": openings, "blank": sorted({"front", "back", "left", "right"} - used),
        "plans": [{"floor": 0, "rooms": [{"id": "room-1", "name": None, "points": [[-x, -z], [x, -z], [x, z], [-x, z]]}], "doors": []}], **told,
    }


def _divided(doors: list[dict[str, Any]], offset: float = 0) -> dict[str, Any]:
    """A house with a room at the front that has the window and one behind it, or beside it where the wall runs the other way."""
    house = _house((4, 8), [_window(offset=offset)])
    x, z = house["width"] / 2, house["depth"] / 2
    house["plans"] = [{"floor": 0, "doors": doors, "rooms": [
        {"id": "room-1", "name": None, "points": [[-x, 0], [x, 0], [x, z], [-x, z]]}, {"id": "room-2", "name": None, "points": [[-x, -z], [x, -z], [x, 0], [-x, 0]]},
    ]}]
    return house


CANOPY = [{"surface": "facade_front", "tilt": 10, "rows": 1, "columns": 4, "offset_up": 2.6, "offset": 0, "planned": True}]
TERRACE_DOOR = _window(type="french_door", width=2, height=2.1, sill=0, columns=2)
TERRACE_ROOF = {
    "id": "c", "kind": "carport", "x": 0, "z": BEDROOM[1] / 2 + OUTER + 1.6, "width": 5, "depth": 3.2, "height": 2.5,
    "pv": [{"surface": "roof_front", "rows": 1, "columns": 2, "planned": True}],
}


def _medians(*objects: dict[str, Any], **more: Any) -> list[list[float]]:
    return js("return (await scene.roomLight(objects, more)).floors[0].rooms.map((room) => room.median)", objects=list(objects), more=more)


@pytest.mark.parametrize(("size", "openings", "median"), [
    pytest.param(BEDROOM, [_window()], 0.443, id="bedroom"),
    pytest.param((3, 4), [_window()], 0.79, id="childs-room"),
    pytest.param(BEDROOM, [_window(width=1.9, columns=2)], 0.753, id="wide-window"),
    pytest.param((3.5, 4), [_window(height=1.1), _window(facade="left", height=1.1)], 1.246, id="windows-on-two-sides"),
    pytest.param(BEDROOM, [TERRACE_DOOR], 1.071, id="terrace-door"),
    pytest.param((1.2, 2), [_window(width=0.6, height=0.6, sill=1.4)], 0.31, id="toilet"),
])
def test_brightness_of_usual_rooms(size: tuple[float, float], openings: list[dict[str, Any]], median: float) -> None:
    """Half of the room gets at least this much of the light outside (percent), as a second program works it out."""
    [[now, planned]] = _medians(_house(size, openings))
    assert now == pytest.approx(median, abs=0.02)
    assert planned == now


def test_every_facade_has_its_own_thickness() -> None:
    """Four thinner facades are the same as a house with thinner walls, and not as one with the usual ones."""
    house = _house(BEDROOM, [_window()])
    sides = _medians(house | {"outer_walls": dict.fromkeys(["front", "back", "left", "right"], 0.2)})
    assert sides == _medians(house | {"outer_wall": 0.2})
    assert sides != _medians(house)


def test_an_open_kitchen_is_as_bright_as_in_one_room() -> None:
    """Without a wall between them two rooms get together what one of their size gets; the wall takes nearly all of it from the one behind."""
    whole = _house((4, 8), [_window()])
    divided = _divided([])
    opened = divided | {"plans": [divided["plans"][0] | {"unwalled": [[0, 0]]}]}
    code = """
    const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
    return Promise.all(houses.map(async (house) => mean((await scene.roomLight([house], {})).floors[0].rooms.flatMap(({ values }) => [...values[0]].filter((value) => !Number.isNaN(value))))));
    """
    one, two, walled = js(code, houses=[whole, opened, divided])
    assert two == pytest.approx(one, rel=0.05)
    assert walled < one


def test_light_through_a_passage_in_a_thick_wall() -> None:
    """A wall with a thickness of its own counts with that one: the same as in a house whose walls are all so thick."""
    x, z = 3 + OUTER, 2 + OUTER
    rooms = [{"id": "a", "points": [[-x, -z], [0, -z], [0, z], [-x, z]]}, {"id": "b", "points": [[0, -z], [x, -z], [x, z], [0, z]]}]
    plan = {"floor": 0, "rooms": rooms, "doors": [{"at": [0, 0], "type": "open", "width": 1.5, "height": 2.2}]}
    house = _house((6, 4), [_window(facade="left")]) | {"plans": [plan]}
    thick = _medians(house | {"plans": [plan | {"walls": [{"at": [0, 1], "thickness": 0.5}]}]})
    assert thick == _medians(house | {"inner_wall": 0.5})
    assert thick != _medians(house)


@pytest.mark.parametrize(("away", "share"), [(0.5, 20.05), (1, 9.18), (2, 2.11), (3, 0.691), (4, 0.294)])
def test_light_through_a_bare_opening(away: float, share: float) -> None:
    """Straight in front of an opening of 1.2 x 1.3 m that begins just over the table: the values of a closed formula with the angle of the glass."""
    window = {"outline": [[-0.6, 0.05], [0.6, 0.05], [0.6, 1.35], [-0.6, 1.35]], "x0": -0.6, "x1": 0.6, "y0": 0.05, "y1": 1.35, "reveal": 0}
    got = js("return 100 * daylight.glassParts(pane, 0, 0, 0, away).reduce((sum, { sky }) => sum + sky, 0)", pane=window, away=away)
    assert got == pytest.approx(share, rel=0.02)


@pytest.mark.parametrize("rotation", [0, 30])
def test_a_planned_canopy_takes_half(rotation: float) -> None:
    """However the house is turned, a grey sky is alike all around."""
    [[now, planned]] = _medians(_house(BEDROOM, [_window()], pv=CANOPY, rotation=rotation))
    assert [now, planned] == pytest.approx([0.443, 0.21], abs=0.02)


@pytest.mark.parametrize(("stands", "expected"), [
    pytest.param("auto", [1.07, 0.41], id="planned-with-its-modules"), pytest.param("no", [1.07, 0.41], id="said-to-be-planned"), pytest.param("yes", [0.49, 0.49], id="already-built"),
])
def test_a_roof_over_the_terrace(stands: str, expected: list[float]) -> None:
    """A carport whose modules are all planned is no part of what stands today, unless it is said to be."""
    [medians] = _medians(_house(BEDROOM, [TERRACE_DOOR]), {**TERRACE_ROOF, "stands": stands})
    assert medians == pytest.approx(expected, abs=0.02)


def test_windows_know_the_planned_roof_too() -> None:
    """The light on the windows is worked out with the same idea of what is planned."""
    found = js("const { planned, assumed, windows } = await scene.windowLight(objects); return [planned, assumed, windows[0].sky];", objects=[_house(BEDROOM, [TERRACE_DOOR]), TERRACE_ROOF])
    assert found[:2] == [True, ["c"]]
    assert found[2][0] == pytest.approx(1, abs=0.02)
    assert found[2][1] < 0.7


@pytest.mark.parametrize(("doors", "low", "high"), [
    pytest.param([], 0, 0, id="only-a-wall"),
    pytest.param([{"at": [0, 0], "type": "door"}], 0, 0, id="closed-door"),
    pytest.param([{"at": [0, 0], "type": "glass"}], 0.0001, 0.3, id="glass-door"),
    pytest.param([{"at": [0, 0], "type": "open", "width": 1.5}], 0.01, 0.4, id="passage"),
])
def test_light_reaches_the_room_behind(doors: list[dict[str, Any]], low: float, high: float) -> None:
    """A room without a window has the light its doors let through, and no more."""
    lit, behind = _medians(_divided(doors))
    assert lit[0] > 0.3
    assert low <= behind[0] <= high


def test_overlapping_windows_count_once() -> None:
    """A second window in the same place brings nothing."""
    assert _medians(_house(BEDROOM, [_window(), _window(width=1.0, height=1.1)])) == [pytest.approx(pair, abs=0.01) for pair in _medians(_house(BEDROOM, [_window()]))]


@pytest.mark.parametrize(("value", "step"), [(0.29, 0), (0.3, 1), (0.69, 1), (0.7, 2), (1.49, 2), (1.5, 3)])
def test_steps_begin_with_their_limit(value: float, step: int) -> None:
    """A value right on a limit belongs to the brighter step."""
    assert js("return daylight.level(value)", value=value) == step


@pytest.mark.parametrize(("facade", "hours"), [
    pytest.param("front", [7.7, 9.2, 9.4, 6.5, 3.7, 3.3, 3.5, 4.9, 8.3, 9.7, 8.3, 7.2], id="south"),
    pytest.param("right", [2.5, 3.2, 4.1, 4.6, 5.4, 6.0, 5.8, 5.0, 4.3, 3.6, 2.9, 2.4], id="east"),
    pytest.param("back", [0, 0, 0, 0, 1.1, 2.5, 2.0, 0.3, 0, 0, 0, 0], id="north"),
])
def test_hours_of_sun(facade: str, hours: list[float]) -> None:
    """Hours a day under a clear sky at 50 degrees north: the high sun of summer does not get past the wall round a window to the south."""
    found = js("return (await scene.roomSun(objects, 'room-1')).hours[0]", objects=[_house(BEDROOM, [_window(facade=facade)])])
    assert found == pytest.approx(hours, abs=0.3)


def test_a_canopy_keeps_the_summer_sun_out() -> None:
    """Of the sun on the glass it takes most in June and much less in December."""
    now, planned = js("const { glass } = await scene.roomSun(objects, 'room-1'); return [glass[0], glass[1]];", objects=[_house(BEDROOM, [_window()], pv=CANOPY)])
    assert planned[5] < 0.5 * now[5]
    assert planned[11] > 0.6 * now[11]
