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
    [[now, planned, *_]] = _medians(_house(size, openings))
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


@pytest.mark.parametrize("moment", [
    pytest.param(None, id="comparison"), pytest.param([7, 16, False], id="overcast"), pytest.param([7, 16, True], id="sunny"),
])
def test_no_edge_where_no_wall_is(moment: list[Any] | None) -> None:
    """An open kitchen with much more glass than the living room is lit place by place as if both were drawn as one room."""
    openings = [_window(type="french_door", width=3, height=2.1, sill=0), _window(facade="back", width=0.6)]
    x, z = 2 + OUTER, 4 + OUTER
    whole = _house((4, 8), openings)
    rooms = [{"id": "kitchen", "points": [[-x, 0], [x, 0], [x, z], [-x, z]]}, {"id": "living", "points": [[-x, -z], [x, -z], [x, 0], [-x, 0]]}]
    opened = whole | {"plans": [{"floor": 0, "rooms": rooms, "doors": [], "unwalled": [[0, 0]]}]}
    code = """
    return Promise.all(houses.map(async (house) => {
      const light = await scene.roomLight([house], { location: { latitude: 50, longitude: 8 } });
      const { floors: [{ rooms }] } = moment ? await light.at(new Date(2026, moment[0], 15, moment[1]), moment[2]) : light;
      const found = rooms.flatMap(({ grid, values }) => [...values[0]].map((value, at) => [grid.z0 + (Math.floor(at / grid.nx) + 0.5) * grid.dz, (at % grid.nx), value]));
      return found.sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(([, , value]) => value);
    }));
    """
    one, two = js(code, houses=[whole, opened], moment=moment)
    assert two == pytest.approx(one, rel=0.02)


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
    [[now, planned, *_]] = _medians(_house(BEDROOM, [_window()], pv=CANOPY, rotation=rotation))
    assert [now, planned] == pytest.approx([0.443, 0.21], abs=0.02)


@pytest.mark.parametrize(("stands", "expected"), [
    pytest.param("auto", [1.07, 0.41], id="planned-with-its-modules"), pytest.param("no", [1.07, 0.41], id="said-to-be-planned"), pytest.param("yes", [0.49, 0.49], id="already-built"),
])
def test_a_roof_over_the_terrace(stands: str, expected: list[float]) -> None:
    """A carport whose modules are all planned is no part of what stands today, unless it is said to be."""
    [medians] = _medians(_house(BEDROOM, [TERRACE_DOOR]), {**TERRACE_ROOF, "stands": stands})
    assert medians[:2] == pytest.approx(expected, abs=0.02)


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
    pytest.param([{"at": [0, 0], "type": "glass", "glass": {"width": 0.3, "height": 1.5, "bottom": 0.3}}], 0.0001, 0.1, id="door-with-a-strip-of-glass"),
    pytest.param([{"at": [0, 0], "type": "open", "width": 1.5}], 0.01, 0.4, id="passage"),
])
def test_light_reaches_the_room_behind(doors: list[dict[str, Any]], low: float, high: float) -> None:
    """A room without a window has the light its doors let through, and no more."""
    lit, behind = _medians(_divided(doors))
    assert lit[0] > 0.3
    assert low <= behind[0] <= high


@pytest.mark.parametrize(("pane", "share"), [
    pytest.param([0, -50, 50, 0, 50], 0.5, id="touching-it"), pytest.param([1, -50, 50, -1, 0], 0, id="below-the-table"),
    # The view factor from a small face to a rectangle standing on its plane, from a table of them: twice the corner of 1 by 1 at 1
    pytest.param([1, -1, 1, 0, 1], 0.1116, id="a-square-metre-each-side"),
])
def test_how_much_of_a_pane_a_table_sees(pane: list[float], share: float) -> None:
    assert js("return daylight.paneSeen(...pane)", pane=pane) == pytest.approx(share, abs=0.002)


@pytest.mark.parametrize(("door", "low", "high"), [
    pytest.param({"type": "open", "width": 1.5, "height": 2.4}, 0.7, 1.05, id="passage"),
    pytest.param({"type": "glass", "width": 1.5, "height": 2.4}, 0.4, 0.75, id="glass-door"),
    pytest.param({"type": "door", "width": 1.5, "height": 2.4}, 0, 0.05, id="closed-door"),
])
def test_it_is_brighter_right_behind_a_door(door: dict[str, Any], low: float, high: float) -> None:
    """Behind a passage nearly as bright as before it, behind glass as much less as the glass takes."""
    code = """
    const { rooms: [lit, behind] } = (await scene.roomLight([house], {})).floors[0];
    const middle = ({ grid, values }, row) => values[0][row * grid.nx + Math.floor(grid.nx / 2)];
    return middle(behind, behind.grid.nz - 1) / middle(lit, 0);
    """
    assert low <= js(code, house=_divided([door | {"at": [0, 0]}])) <= high


STRIP = {"width": 0.3, "height": 1.5, "bottom": 0.3, "offset": 0.2}


@pytest.mark.parametrize(("glass", "pane"), [
    pytest.param(STRIP, [0.05, 0.3, 0.35, 1.8], id="as-set"),
    pytest.param(STRIP | {"width": 9, "height": 9}, [-0.45, 0.3, 0.45, 2.05], id="cut-off-at-the-frame"),
    pytest.param(STRIP | {"offset": 3}, None, id="beside-the-door"),
])
def test_glass_stays_in_its_door(glass: dict[str, float], pane: list[float] | None) -> None:
    """What reaches past a door of 1.0 x 2.1 m is cut off, so a door made smaller keeps what fits."""
    assert js("return openings.glassIn(glass, 1, 2.1)", glass=glass) == (pane and pytest.approx(pane))


def test_glass_keeps_to_a_round_top() -> None:
    """The corners of the glass do not stick out of a door with an arch."""
    outline = js("return openings.lightOutline(door)", door={"type": "door", "shape": "arch", "glass": {"width": 0.9, "height": 2, "bottom": 0.05}})
    assert max(y for _, y in outline) == pytest.approx(2.05, abs=0.01)
    assert max(y for x, y in outline if abs(x) > 0.4) < 1.85


@pytest.mark.parametrize(("swing", "way", "middle"), [
    pytest.param(0, [1, 0], 0.2, id="hinged-left"), pytest.param(1, [1, 0], -0.2, id="hinged-right"),
    pytest.param(0, [-1, 0], -0.2, id="hinged-left-seen-back"), pytest.param(3, [0, 1], -0.2, id="along-the-depth"),
])
def test_glass_moves_with_the_handle(swing: int, way: list[int], middle: float) -> None:
    """Hinges on the other side turn the leaf round, and its glass with it."""
    x0, _, x1, _ = js("return rooms.doorPane(door, way)", door={"type": "glass", "width": 1, "height": 2.1, "swing": swing, "glass": STRIP}, way=way)
    assert (x0 + x1) / 2 == pytest.approx(middle)


@pytest.mark.parametrize(("x", "share"), [pytest.param(0.2, 0.6, id="through-the-glass"), pytest.param(-0.2, 0, id="beside-it")])
def test_rays_pass_the_glass_only(x: float, share: float) -> None:
    """The rest of a door with some glass is closed."""
    wall = {"a": [-2, 0], "b": [2, 0], "thick": 0.1, "doors": [{"at": [0, 0], "type": "glass", "width": 1, "height": 2.1, "glass": STRIP}]}
    assert js("return daylight.throughWalls([wall], [x, 0.85, 1], [x, 1, -1])", wall=wall, x=x) == share


DOOR = _window(type="door", width=1, height=2.1, sill=0)


def test_glass_in_the_front_door_lights_the_room() -> None:
    """The more of it the brighter, as light and as sun; a closed door brings none."""
    whole = {"width": 0.9, "height": 2, "bottom": 0.05}
    houses = [_house(BEDROOM, [DOOR | {"glass": glass}]) for glass in (None, STRIP, whole)]
    dark, strip, full = (_medians(house)[0][0] for house in houses)
    assert dark == 0 < strip < 0.5 * full
    sun = js("return Promise.all(houses.map(async (house) => (await scene.roomSun([house], 'room-1'))?.glass?.[0][11] ?? 0))", houses=houses)
    assert sun[0] == 0 < sun[1] < 0.5 * sun[2]


def test_glass_in_the_front_door_is_a_window() -> None:
    """It is among the windows whose light can be looked at; a closed door is not."""
    windows = js("return Promise.all(houses.map(async (house) => (await scene.windowLight([house])).windows.length))", houses=[_house(BEDROOM, [DOOR]), _house(BEDROOM, [DOOR | {"glass": STRIP}])])
    assert windows == [0, 1]


def _at(house: dict[str, Any], month: int, slot: int, clear: bool) -> dict[str, Any]:
    """A house's first room at a time: lux outside, its median and brightest place in lux, as it stands and as planned."""
    return js("""
        const light = await scene.roomLight([house]);
        const { momentAt } = await scene.times();
        const { outside, floors: [{ rooms: [room] }] } = await light.at(momentAt(month, slot), clear);
        return { outside, median: room.median.map((value) => value * 100), most: room.values.map((values) => 100 * Math.max(...values.filter((value) => !Number.isNaN(value)))) };
    """, house=house, month=month, slot=slot, clear=clear)


NOON = 15


@pytest.mark.parametrize(("sine", "lux"), [(-0.1, 0), (0.25, 5550), (0.5, 10800), (1, 21300)])
def test_light_outside_on_a_grey_day(sine: float, lux: float) -> None:
    """The formula of DIN 5034, and nothing at night."""
    assert js("return daylight.greyOutside(sine)", sine=sine) == lux


@pytest.mark.parametrize("month", [0, 3, 6, 11])
def test_a_grey_day_keeps_the_daylight_factor(month: int) -> None:
    """The share of the light outside is the one the rooms are compared by, at any time."""
    house = _house(BEDROOM, [_window()])
    found = _at(house, month, NOON, clear=False)
    assert found["median"][0] / found["outside"] == pytest.approx(_medians(house)[0][0] / 100, rel=0.001)


def test_seasons_and_times_of_day() -> None:
    """Dark at night, brighter at noon than in the evening and in June than in December."""
    house = _house(BEDROOM, [_window()])
    night, winter, evening, summer = (_at(house, month, slot, clear=False)["median"][0] for month, slot in [(11, 30), (11, NOON), (5, 29), (5, NOON)])
    assert 0 == night < winter < summer
    assert evening < summer


def test_the_suns_patch_has_the_light_of_the_sun() -> None:
    """In December the noon sun falls deep into a room to the south: there is what glass and frame let through of the sun, about 0.42 of four fifths of the light outside. To the north there is no patch."""
    south, north = (_at(_house(BEDROOM, [_window(facade=facade)]), 11, NOON, clear=True) for facade in ("front", "back"))
    assert 0.28 * south["outside"] < south["most"][0] < 0.36 * south["outside"]
    assert north["most"][0] < 0.05 * north["outside"]
    assert south["median"][0] > north["median"][0]


def test_a_canopy_takes_the_high_sun() -> None:
    """Under a clear sky planned modules over a window take much in June and little of the low sun in December."""
    summer, winter = (_at(_house(BEDROOM, [_window()], pv=CANOPY), month, NOON, clear=True)["median"] for month in (5, 11))
    assert summer[1] < 0.6 * summer[0]
    assert winter[1] / winter[0] > summer[1] / summer[0]


@pytest.mark.parametrize("clear", [False, True])
def test_the_calendar_tells_what_the_plan_does(clear: bool) -> None:
    """Each half hour of a room's calendar is the median of that time."""
    house = _house(BEDROOM, [_window()], pv=CANOPY)
    year = js("return (await (await scene.roomLight([house])).calendar(0, clear))['room-1']", house=house, clear=clear)
    assert [case[2][NOON] * 100 for case in year] == pytest.approx(_at(house, 2, NOON, clear=clear)["median"])
    assert [case[11][0] for case in year] == [0, 0, 0, 0]


AWNING = {"id": "awning", "kind": "awning", "x": 0, "z": BEDROOM[1] / 2 + OUTER + 1.25, "rotation": 0, "width": 4, "depth": 2.5, "height": 2.6, "tilt": 15, "extension": 1}


def test_an_awning_darkens_the_room_when_out() -> None:
    """Rolled in it takes nothing, out it takes much, together with planned modules at least as much as each alone."""
    [bare] = _medians(_house(BEDROOM, [TERRACE_DOOR], pv=CANOPY))
    [found] = _medians(_house(BEDROOM, [TERRACE_DOOR], pv=CANOPY), AWNING)
    now, planned, awning, both = found
    assert [now, planned] == pytest.approx(bare[:2], rel=0.03)
    assert bare[2:] == bare[:2]
    assert 0.2 * now < awning < 0.7 * now
    assert both <= min(planned, awning)


def test_an_awning_keeps_the_sun_out() -> None:
    """It takes the patch of the sun in June; in winter it stays rolled in."""
    times = """
        const light = await scene.roomLight(objects);
        const { momentAt } = await scene.times();
        const patch = async (month) => (await light.at(momentAt(month, 15), true)).floors[0].rooms[0].values.map((values) => Math.max(...values.filter((value) => !Number.isNaN(value))));
        return [await patch(5), await patch(11)];
    """
    summer, winter = js(times, objects=[_house(BEDROOM, [TERRACE_DOOR]), AWNING])
    assert summer[2] < 0.2 * summer[0]
    assert winter[2:] == winter[:2]


@pytest.mark.parametrize(("latitude", "months"), [pytest.param(50, [3, 4, 5, 6, 7, 8], id="north"), pytest.param(-35, [0, 1, 2, 9, 10, 11], id="south")])
def test_awnings_are_out_in_the_warm_half_of_the_year(latitude: float, months: list[int]) -> None:
    """Where the year is worked out they are taken for rolled in from October to March, in the south the other way round."""
    out = js("const { caseIn } = await scene.windows(); return [...Array(12).keys()].filter((month) => caseIn(3, month, latitude) === 3)", latitude=latitude)
    assert out == months


def test_the_year_knows_when_awnings_are_out() -> None:
    """The months of a window and a room's calendars take light for an awning in summer only."""
    window, sun, room = js("""
        const { windows: [{ light }] } = await scene.windowLight(objects);
        const { glass } = await scene.roomSun(objects, "room-1");
        const year = await (await scene.roomLight(objects)).calendar(0, true);
        return [light, glass, year["room-1"].map((months) => months.map((slots) => slots[15]))];
    """, objects=[_house(BEDROOM, [TERRACE_DOOR]), AWNING])
    for rolled_in, _, rolled_out, _ in (window, sun, room):
        assert [rolled_out[month] == rolled_in[month] for month in (0, 1, 2, 9, 10, 11)] == [True] * 6
        assert rolled_out[5] < 0.7 * rolled_in[5]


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


@pytest.mark.parametrize(
    ("darker", "brighter"),
    [
        pytest.param(0.28, 0.44, id="behind a glass door"),
        pytest.param(0.32, 0.65, id="within dim"),
        pytest.param(0.75, 1.4, id="within bright"),
        pytest.param(2, 5, id="within very bright"),
    ],
)
def test_colours_tell_brightness_apart_within_a_step(darker: float, brighter: float) -> None:
    found = js("return values.map(palette.brightnessColor)", values=[darker, brighter])
    dark, light = (sum(int(colour[at : at + 2], 16) for at in (1, 3, 5)) for colour in found)
    assert light - dark > 30


@pytest.mark.parametrize("edge", [0.3, 0.7, 1.5])
def test_no_jump_in_colour_where_a_step_ends(edge: float) -> None:
    found = js("return values.map(palette.brightnessColor)", values=[edge * 0.99, edge * 1.01])
    below, above = ([int(colour[at : at + 2], 16) for at in (1, 3, 5)] for colour in found)
    assert max(abs(one - other) for one, other in zip(below, above, strict=True)) <= 4


def test_colours_end_where_the_scale_does() -> None:
    dark, darkest, lightest, light = js("return [0, ...palette.BRIGHTNESS_SCALE, 500].map(palette.brightnessColor)")
    assert (dark, light) == (darkest, lightest)


STAIRS = {"corners": [[-0.5, -1.5], [0.5, 1.5]], "form": "straight", "up": "back"}
UPSTAIRS = [_window(floor=1), _window(floor=1, facade="back"), _window(floor=1, facade="left")]


def _two_floors(openings: list[dict[str, Any]], stairs: list[dict[str, Any]], *, divided: tuple[int, ...] = (0, 1)) -> dict[str, Any]:
    """A house of two floors of one room each, 4 by 5 m."""
    house = _house((4, 5), openings, floors=2, blank=["front", "back", "left", "right"])
    [plan] = house["plans"]
    return house | {"plans": [plan | {"floor": floor, "stairs": stairs if floor == 0 else []} for floor in divided]}


def _floors(house: dict[str, Any], moment: list[Any] | None = None) -> list[float]:
    """The median of each floor's room, compared or at a time [month, hour, clear]."""
    code = """
    const light = await scene.roomLight([house], {});
    const { floors } = moment ? await light.at(new Date(2026, moment[0], 15, moment[1]), moment[2]) : light;
    return floors.map(({ rooms: [room] }) => room.median[0]);
    """
    return js(code, house=house, moment=moment)


@pytest.mark.parametrize("moment", [
    pytest.param(None, id="comparison"), pytest.param([5, 13, False], id="overcast"), pytest.param([5, 13, True], id="sunny"),
])
def test_light_comes_down_open_stairs(moment: list[Any] | None) -> None:
    """A floor without windows gets a little of the light from above, which has nearly as much as without the opening."""
    dark, above = _floors(_two_floors(UPSTAIRS, []), moment)
    below, left = _floors(_two_floors(UPSTAIRS, [STAIRS]), moment)
    assert dark == 0
    assert 0.02 * above < below < 0.3 * above
    assert 0.9 * above < left <= above


def test_light_comes_up_open_stairs() -> None:
    below, above = _floors(_two_floors([_window(), _window(facade="back"), _window(facade="left")], [STAIRS]))
    assert 0 < above < 0.1 * below


def test_it_is_brightest_under_the_opening() -> None:
    code = """
    const { floors: [{ rooms: [{ grid, values }] }] } = await scene.roomLight([house], {});
    const at = (x, z) => values[0][Math.floor((z - grid.z0) / grid.dz) * grid.nx + Math.floor((x - grid.x0) / grid.dx)];
    return [at(0, 0), at(0, -1), at(-1.8, 2.3)];
    """
    middle, under, corner = js(code, house=_two_floors(UPSTAIRS, [STAIRS]))
    assert under > corner
    assert middle > corner


@pytest.mark.parametrize(("divided", "linked"), [pytest.param((0, 1), True, id="both"), pytest.param((0,), False, id="the-lower-one-only")])
def test_stairs_count_where_both_floors_are_divided(divided: tuple[int, ...], linked: bool) -> None:
    code = "const { stairs, linked } = (await scene.roomLight([house], {})).floors[0].rooms[0]; return [stairs, linked];"
    assert js(code, house=_two_floors(UPSTAIRS, [STAIRS], divided=divided)) == [True, linked]


def test_the_year_counts_the_light_from_above() -> None:
    """The calendar tells the same as a single time, for the floor the stairs lead down to."""
    code = """
    const { times } = scene;
    const { momentAt } = await times();
    const light = await scene.roomLight([house], {});
    const year = await light.calendar(0, true);
    const { floors: [{ rooms: [room] }] } = await light.at(momentAt(5, 16), true);
    return [year["room-1"][0][5][16], room.median[0]];
    """
    of_year, single = js(code, house=_two_floors(UPSTAIRS, [STAIRS]))
    assert of_year > 0
    assert of_year == pytest.approx(single)


@pytest.mark.parametrize(("box", "share"), [
    pytest.param([1, -1000, 1000, -1000, 1000], 1, id="all-of-the-ceiling"),
    pytest.param([1, 0, 1000, -1000, 1000], 0.5, id="one-half"),
    # Four times the corner formula of textbooks for a = b = 1: 0.1385 each
    pytest.param([1, -1, 1, -1, 1], 0.5541, id="square"),
    pytest.param([2, 1, 1, -1, 1], 0, id="nothing"),
])
def test_how_much_of_an_opening_above_a_table_sees(box: list[float], share: float) -> None:
    assert js("return daylight.ceilingSeen(...box)", box=box) == pytest.approx(share, abs=0.002)


def _skylight(**told: Any) -> dict[str, Any]:
    """A window in the middle of the roof of a house of one room."""
    return {"type": "skylight", "surface": "roof_top", "width": 1.0, "height": 1.0, "offset": 0, "offset_up": 2.36, **told}


@pytest.mark.parametrize(("told", "median"), [
    pytest.param({}, 0.904, id="square"),
    pytest.param({"width": 2.0}, 2.515, id="wide"),
    pytest.param({"height": 1.5, "offset_up": 2.11}, 1.659, id="long"),
])
def test_light_through_a_flat_roof(told: dict[str, Any], median: float) -> None:
    """As rays followed one by one through glass, shaft and room by a second program tell."""
    [[now, *_]] = _medians(_house(BEDROOM, [], roof_parts=[_skylight(**told)]))
    assert now == pytest.approx(median, rel=0.1)


def test_a_window_in_the_roof_adds_to_those_in_the_walls() -> None:
    [[window, *_]] = _medians(_house(BEDROOM, [_window()]))
    [[both, *_]] = _medians(_house(BEDROOM, [_window()], roof_parts=[_skylight()]))
    assert both > 2 * window


def test_a_window_in_the_roof_lights_the_room_below_it() -> None:
    """Not the one next to it, behind a wall without a door."""
    house = _divided([]) | {"openings": [], "roof_parts": [_skylight(offset_up=1.5)]}
    [front, back] = [now for now, *_ in _medians(house)]
    assert front > 0.5
    assert back == 0


@pytest.mark.parametrize(("roof", "floors"), [
    pytest.param({"shape": "gable", "pitch_front": 35}, 1, id="attic-between"),
    pytest.param({"shape": "flat", "overhang": 0, "parapet": 0}, 2, id="storey-between"),
])
def test_a_window_in_the_roof_lights_only_what_is_right_below(roof: dict[str, Any], floors: int) -> None:
    surface = {"gable": "roof_front", "flat": "roof_top"}[roof["shape"]]
    assert _medians(_house(BEDROOM, [], roof=roof, floors=floors, roof_parts=[_skylight(surface=surface, offset_up=1.0)])) == [[0, 0, 0, 0]]


def test_the_sun_shines_in_through_the_roof() -> None:
    """High in June it reaches the table, dimmed by the glass only; low in December it stays in the shaft."""
    june, december = (_at(_house(BEDROOM, [], roof_parts=[_skylight()]), month, NOON, clear=True) for month in (5, 11))
    assert 0.28 * june["outside"] < june["most"][0] < 0.4 * june["outside"]
    assert 0 < december["most"][0] < 0.1 * december["outside"]
