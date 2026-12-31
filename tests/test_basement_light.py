"""How much light a basement gets through its windows: what the ground, a light well and its cover leave of it."""

from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node

WINDOW = {"facade": "front", "type": "window", "floor": -1, "width": 0.8, "height": 0.5, "sill": 1.4, "offset": 0}
DOOR = {"facade": "front", "type": "french_door", "floor": -1, "width": 2, "height": 2.1, "columns": 2, "offset": 0}
COURTYARD = {"width": 5, "depth": 3, "cover": "open"}
X, Z = 2.36, 2.86
WHOLE = [{"id": "cellar", "points": [[-X, -Z], [X, -Z], [X, Z], [-X, Z]]}]
FALLING = {"terrain": {"points": [{"x": 0, "z": -3, "height": 0}, {"x": 0, "z": 3, "height": -3}]}}


def _house(*openings: dict[str, Any], rooms: list[dict[str, Any]] = WHOLE) -> dict[str, Any]:
    """A house of one floor with one room and a window, and a basement with the openings."""
    return {
        "id": "h", "kind": "building", "x": 0, "z": 0, "width": 2 * X, "depth": 2 * Z, "floors": 1, "floor_height": 2.8, "plinth": 0.3, "rotation": 0,
        "roof": {"shape": "flat", "overhang": 0, "parapet": 0}, "basement": {"height": 2.5}, "blank": ["back", "left", "right"],
        "openings": [{"facade": "front", "type": "window", "width": 1.2, "height": 1.3, "sill": 0.9, "offset": 0}, *openings],
        "plans": [{"floor": 0, "rooms": [{**WHOLE[0], "id": "living"}], "doors": []}, {"floor": -1, "rooms": rooms, "doors": []}],
    }


def _bright(house: dict[str, Any], **more: Any) -> dict[str, float]:
    """The brightest place of each room, in percent of the light outside."""
    code = """
    const { floors } = await scene.roomLight([house], more);
    return Object.fromEntries(floors.flatMap(({ rooms }) => rooms.map(({ id, values }) => [id, Math.max(...values[0].filter((value) => !Number.isNaN(value)))])));
    """
    return js(code, house=house, more=more)


def _sky(house: dict[str, Any], **more: Any) -> float:
    """The share of the sky's light the basement's opening gets."""
    return js("return (await scene.windowLight([house], more)).windows.find(({ opening }) => opening.floor === -1).sky[0]", house=house, more=more)


def _light(**told: Any) -> dict[str, float]:
    """A plain well of 1 by 0.6 m, or as told."""
    wide, deep, down = told.pop("size", (1, 0.6, 0.95))
    ring = [[-wide / 2, 0], [wide / 2, 0], [wide / 2, deep], [-wide / 2, deep]]
    well = {
        "bottom": ring, "top": ring, "levels": [0] * 4, "foot": -down, "steps": [], "cover": "open", "exit": None, "house": [0], "rim": 0, "depth": deep,
        "walls": "concrete", "floor": "concrete", "color": None, "from": -wide / 2, "to": wide / 2, **told,
    }
    return js("const { floor, wall, sun } = (await scene.wells()).wellLight(well); return { floor, wall, sun };", well=well)


@pytest.mark.parametrize(("size", "color", "floor", "wall"), [
    pytest.param((1, 0.6, 0.95), None, 0.035, 0.037, id="light-well"),
    pytest.param((1, 0.6, 0.95), "#ffffff", 0.047, 0.113, id="painted-white"),
    pytest.param((3, 2, 1), None, 0.097, 0.065, id="wide-and-shallow"),
    pytest.param((5, 3, 2.2), None, 0.077, 0.057, id="courtyard"),
])
def test_brightness_of_walls_and_floor(size: tuple[float, float, float], color: str | None, floor: float, wall: float) -> None:
    """As a second program finds it that traces rays."""
    light = _light(size=size, color=color)
    assert light["floor"] == pytest.approx(floor, rel=0.12)
    assert light["wall"] == pytest.approx(wall, rel=0.12)


def test_a_lid_keeps_all_light_out() -> None:
    house = _house(WINDOW | {"well": {"cover": "lid"}})
    assert _bright(house)["cellar"] == 0
    assert _sky(house) == 0


@pytest.mark.parametrize(("darker", "brighter"), [
    pytest.param({"cover": "grating"}, {"cover": "open"}, id="grating"),
    pytest.param({"cover": "glass"}, {"cover": "open"}, id="glass"),
    pytest.param({"cover": "open"}, {"cover": "open", "depth": 2, "width": 3}, id="larger"),
    pytest.param({"cover": "open"}, {"cover": "open", "splay": 0.6}, id="leaning-walls"),
    pytest.param({"cover": "open"}, {"cover": "open", "color": "#ffffff"}, id="white-walls"),
])
def test_what_makes_a_basement_brighter(darker: dict[str, Any], brighter: dict[str, Any]) -> None:
    less, more = (_bright(_house(WINDOW | {"well": well}))["cellar"] for well in (darker, brighter))
    assert 0 < less < more


def test_a_window_above_the_slope_sees_all_of_the_sky() -> None:
    assert _sky(_house(WINDOW), **FALLING) == pytest.approx(1)
    assert _sky(_house(WINDOW)) < 0.1


def test_stairs_take_light() -> None:
    """Steps in front of a door hide less of the sky than the wall they replace, and more than nothing at all."""
    walled, climbed = (_sky(_house(DOOR | {"well": COURTYARD | more})) for more in ({}, {"stairs": {"to": "out"}}))
    assert walled < climbed < 1


def test_a_courtyard_lights_a_room_to_live_in() -> None:
    bright = _bright(_house(DOOR | {"well": COURTYARD}))
    assert bright["cellar"] > 3


def test_the_ground_floor_stays_as_it_is() -> None:
    """Its windows start above the ground: what is dug before them changes nothing."""
    assert _bright(_house())["living"] == _bright(_house(WINDOW))["living"] == _bright(_house(DOOR | {"well": COURTYARD}))["living"]


def test_no_room_where_there_is_no_basement() -> None:
    """The part without a basement is left out, and what comes in by the window stays in its room."""
    rooms = [{"id": "front", "points": [[-X, 0], [X, 0], [X, Z], [-X, Z]]}, {"id": "earth", "undug": True, "points": [[-X, -Z], [X, -Z], [X, 0], [-X, 0]]}]
    for_front = _bright(_house(WINDOW, rooms=rooms))
    assert set(for_front) == {"living", "front"}
    assert for_front["front"] > 0
    assert _bright(_house(WINDOW, rooms=rooms[::-1])) == for_front


def test_a_room_without_windows_is_dark() -> None:
    assert _bright(_house())["cellar"] == 0


def test_the_sun_lights_a_well() -> None:
    """At noon in June a cellar is brighter under a clear sky than on a grey day, though the sun never reaches the table."""
    code = """
    const light = await scene.roomLight([house], {});
    return Promise.all([false, true].map(async (clear) => (await light.at(new Date(2026, 5, 15, 12), clear)).floors[0].rooms[0].median[0]));
    """
    grey, clear = js(code, house=_house(WINDOW | {"well": {"cover": "open"}}))
    assert 0 < grey < clear
