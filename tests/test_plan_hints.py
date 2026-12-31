"""Hints on floor plans that do not fit their building, for the page and for an assistant."""

from typing import Any

import pytest
from sunflow import i18n
from sunflow.config.plan_hints import floor_parts, plan_hints
from sunflow.config.site import SiteScene


def _room(name: str, x0: float, z0: float, x1: float, z1: float) -> dict[str, Any]:
    return {"id": name.lower(), "name": name, "points": [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]}


# A house of 10 x 8 m: the kitchen on the left, the hall on the right, a door between them
ROOMS = [_room("Kitchen", -5, -4, 0, 4), _room("Hall", 0, -4, 5, 4)]
HOUSE = {"id": "h", "kind": "building", "width": 10, "depth": 8, "floors": 2}
WING = {"side": "right", "offset": 0, "width": 4, "depth": 3, "floors": 1}


def _scene(floor: int = 0, rooms: list[dict[str, Any]] = ROOMS, doors: tuple[tuple[float, float], ...] = ((0, 1),), walls: tuple[tuple[float, float], ...] = (), unwalled: tuple[tuple[float, float], ...] = (), **house: Any) -> SiteScene:
    plan = {"floor": floor, "rooms": rooms, "doors": [{"at": at} for at in doors], "walls": [{"at": at, "thickness": 0.24} for at in walls], "unwalled": unwalled}
    return SiteScene.model_validate({"objects": [{"id": "t", "kind": "tree"}, {**HOUSE, "plans": [plan], **house}]})


@pytest.mark.parametrize(
    ("wings", "floor", "parts"),
    [
        pytest.param([], 0, [], id="the-house-alone"),
        pytest.param([WING | {"side": "front", "offset": 1}], 0, [(-1, 4, 3, 7)], id="in-front-to-the-right"),
        pytest.param([WING | {"side": "right", "offset": 1}], 0, [(5, -3, 8, 1)], id="right-side-to-the-back"),
        pytest.param([WING | {"side": "back", "offset": 1}], 0, [(-3, -7, 1, -4)], id="at-the-back-to-the-left"),
        pytest.param([WING | {"side": "left", "offset": 1}], 0, [(-8, -1, -5, 3)], id="left-side-to-the-front"),
        pytest.param([WING], 1, [], id="too-low-for-the-upper-floor"),
        pytest.param([WING | {"floors": None}], 1, [(5, -2, 8, 2)], id="as-high-as-the-house"),
        pytest.param([WING | {"offset": 6}], 0, [], id="touching-with-a-corner-only"),
        pytest.param([WING | {"offset": 6.5}, WING | {"side": "back", "offset": -4, "depth": 6}], 0, [(2, -10, 6, -4), (5, -8.5, 8, -4.5)], id="reached-through-another-wing"),
    ],
)
def test_what_a_floor_is_made_of(wings: list[dict[str, Any]], floor: int, parts: list[tuple[float, ...]]) -> None:
    """The house, then each wing where it stands, seen from the middle of the house; a wing apart from it is none of its rooms."""
    house = _scene(wings=wings).objects[1]

    assert floor_parts(house, floor) == [(-5, -4, 5, 4), *parts]


@pytest.mark.parametrize(
    ("scene", "told"),
    [
        pytest.param({}, [], id="rooms-fill-the-floor"),
        pytest.param({"width": 11}, [("open", "Erdgeschoss: 8,0 m² gehören zu keinem Raum.")], id="house-made-wider"),
        pytest.param({"width": 9}, [("outside", "Erdgeschoss: Nicht ganz innerhalb der Außenwände: Kitchen, Hall.")], id="house-made-narrower"),
        pytest.param({"width": 10.02}, [], id="a-centimetre-is-put-right-by-the-page"),
        pytest.param({"wings": [WING]}, [("open", "Erdgeschoss: 12,0 m² gehören zu keinem Raum.")], id="wing-without-a-room"),
        pytest.param({"floor": 1, "wings": [WING]}, [], id="wing-below-the-floor"),
        pytest.param({"rooms": [*ROOMS, _room("Wing", 5, -2, 8, 2)], "wings": [WING]}, [], id="wing-with-its-room"),
        pytest.param({"rooms": [*ROOMS, _room("Wing", 5, -2, 8, 2)]}, [("outside", "Erdgeschoss: Nicht ganz innerhalb der Außenwände: Wing.")], id="room-of-a-wing-taken-away"),
        pytest.param({"rooms": [ROOMS[0], _room("Hall", -0.5, -4, 5, 4)], "doors": ()}, [("double", "Erdgeschoss: 4,0 m² gehören zu mehreren Räumen zugleich.")], id="rooms-on-each-other"),
        pytest.param(
            {"rooms": [_room("Kitchen", -4.7, -3.7, -0.06, 3.7), _room("Hall", 0.06, -3.7, 4.7, 3.7)], "doors": ()},
            [("open", "Erdgeschoss: 11,3 m² gehören zu keinem Raum.")], id="clear-sizes-instead-of-the-middle-of-the-walls",
        ),
        pytest.param({"doors": ((0, 1), (2, 0), (5, 2))}, [("door", "Erdgeschoss: Türen, die nicht zwischen zwei Räumen stehen: 2.")], id="doors-in-no-wall-between-rooms"),
        pytest.param({"walls": ((0, 1), (2, 0))}, [("wall", "Erdgeschoss: Wandstärken, zu denen es keine Wand zwischen zwei Räumen gibt: 1.")], id="thickness-of-no-wall"),
        pytest.param({"unwalled": ((0, 1), (2, 0))}, [("unwalled", "Erdgeschoss: Offene Übergänge, die nicht zwischen zwei Räumen liegen: 1.")], id="open-in-the-middle-of-a-room"),
        pytest.param({"floor": 2}, [("no_floor", "2. Obergeschoss: So hoch ist das Gebäude nicht. Der Grundriss bleibt erhalten, wird aber nicht gezeigt.")], id="floor-the-house-lacks"),
        pytest.param({"floor": -1}, [("no_floor", "Das Gebäude hat keinen Keller. Sein Grundriss bleibt erhalten, wird aber nicht gezeigt.")], id="no-basement"),
        pytest.param({"floor": -1, "basement": {}, "rooms": [ROOMS[0], ROOMS[1] | {"undug": True}]}, [], id="basement-under-one-half"),
        pytest.param({"floor": -1, "basement": {}, "rooms": ROOMS[:1], "doors": ()}, [("open", "Untergeschoss: 40,0 m² gehören zu keinem Raum.")], id="basement-with-a-gap"),
        pytest.param({"floor": 5, "rooms": []}, [], id="not-divided-yet"),
        pytest.param(
            {"rooms": [{"id": "a", "points": [[-5, -4], [1, -4], [-1, 4], [-5, 4]]}, {"id": "b", "points": [[1, -4], [5, -4], [5, 4], [-1, 4]]}], "doors": ((0, 0),)},
            [], id="slanted-wall",
        ),
        pytest.param(
            {"rooms": [{"id": "a", "points": [[-5, -4], [1, -4], [-1, 4], [-5, 4]]}, {"id": "b", "points": [[2, -4], [5, -4], [5, 4], [0, 4]]}], "doors": ()},
            [("open", "Erdgeschoss: 8,0 m² gehören zu keinem Raum.")], id="gap-between-slanted-walls",
        ),
        pytest.param(
            {"rooms": [*ROOMS, {"id": "x", "points": [[5, -2], [6, -2], [6, 1], [5, 1]]}]}, [("outside", "Erdgeschoss: Nicht ganz innerhalb der Außenwände: Raum 3.")], id="room-without-a-name",
        ),
    ],
)
def test_what_is_told(scene: dict[str, Any], told: list[tuple[str, str]]) -> None:
    """A sentence for each case; what the page puts right by itself is no case."""
    hints = plan_hints(_scene(**scene))

    assert [(hint["kind"], hint["message"]) for hint in hints] == told


def test_numbers_to_put_it_right() -> None:
    """Where the plan is, how much of the floor it is about, where, and what the floor is made of; corners outside by room."""
    wider = plan_hints(_scene(width=11, wings=[WING]))
    narrower = plan_hints(_scene(width=9))

    assert wider == [{
        "loc": ["objects", 1, "building", "plans", 0], "kind": "open", "message": "Erdgeschoss: 20,0 m² gehören zu keinem Raum.",
        "area_m2": 20.0, "floor_m2": 100.0, "places": [[5.5, -2.0, 8.5, 2.0], [-5.5, -4.0, -5.0, 4.0], [5.0, -4.0, 5.5, 4.0]], "parts": [[-5.5, -4.0, 5.5, 4.0], [5.5, -2.0, 8.5, 2.0]],
    }]
    assert narrower[0]["places"] == [[-5.0, -4.0, -4.5, 4.0], [4.5, -4.0, 5.0, 4.0]]
    assert narrower[0]["corners"] == [
        {"room": "kitchen", "at": [-5.0, -4.0]}, {"room": "kitchen", "at": [-5.0, 4.0]}, {"room": "hall", "at": [5.0, -4.0]}, {"room": "hall", "at": [5.0, 4.0]},
    ]


def test_hints_speak_the_language_of_the_app() -> None:
    """In English where Sunflow does."""
    try:
        i18n.set_language("en")
        assert [hint["message"] for hint in plan_hints(_scene(floor=1, width=11))] == ["Floor 1: 8.0 m² belong to no room."]
    finally:
        i18n.set_language("de")
