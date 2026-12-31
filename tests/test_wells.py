"""Light wells, sunken courtyards and outside stairs before the windows and doors of a basement."""

from typing import Any

from pydantic import ValidationError
import pytest
from sunflow.config.plan_hints import plan_hints
from sunflow.config.site import SiteScene

from js import js, needs_node

WINDOW = {"type": "window", "floor": -1, "width": 0.8, "height": 0.5, "sill": 1.4, "offset": 0}
DOOR = {"type": "door", "floor": -1, "offset": 0}
# The basement's floor is 2.2 m below the ground, the window's lower edge 0.8 m
HOUSE = {"id": "h", "kind": "building", "x": 0, "z": 0, "rotation": 0, "width": 10, "depth": 8, "floors": 2, "floor_height": 2.8, "plinth": 0.3, "roof": {"shape": "gable"}, "basement": {"height": 2.5}}
WELLS = "return wells.wellsOn({ ...house, openings: list }, 'front', (across) => level + slope * across)"


def _wells(*openings: dict[str, Any], level: float = 0, slope: float = 0, **house: Any) -> list[dict[str, Any]]:
    return js(WELLS, house=HOUSE | house, list=list(openings), level=level, slope=slope)


@needs_node
@pytest.mark.parametrize(
    ("opening", "level", "count"),
    [
        pytest.param(WINDOW, 0, 1, id="below-the-ground"),
        pytest.param(WINDOW, -1, 0, id="on-a-slope"),
        pytest.param(WINDOW | {"floor": 0}, 0, 0, id="above-the-basement"),
        pytest.param(WINDOW | {"facade": "back"}, 0, 0, id="another-facade"),
        pytest.param(WINDOW | {"well": {}}, -1.2, 0, id="its-own-but-free"),
    ],
)
def test_a_window_below_the_ground_gets_a_well(opening: dict[str, Any], level: float, count: int) -> None:
    assert len(_wells(opening, level=level)) == count


@needs_node
def test_a_plain_well() -> None:
    """A little wider and deeper than its window, with a grating, its walls just above the ground."""
    [well] = _wells(WINDOW)
    assert (well["from"], well["to"], well["depth"], well["foot"], well["cover"]) == (pytest.approx(-0.5), pytest.approx(0.5), 0.6, pytest.approx(-0.95), "grating")
    assert well["levels"] == pytest.approx([0.05] * 4)


@needs_node
def test_no_basement_no_wells() -> None:
    assert _wells(WINDOW, basement=None) == []


@needs_node
@pytest.mark.parametrize(
    ("openings", "shared"),
    [
        pytest.param([WINDOW, WINDOW | {"offset": 3}], [[0], [1]], id="apart"),
        pytest.param([WINDOW, WINDOW | {"offset": 1}], [[0, 1]], id="plain-ones-that-meet"),
        pytest.param([WINDOW | {"offset": 1.5}, DOOR | {"well": {"width": 5, "depth": 3}}], [[1, 0]], id="in-a-courtyard"),
        pytest.param([WINDOW, WINDOW | {"offset": 1, "well": {}}], [[1], [0]], id="beside-one-set-by-hand"),
    ],
)
def test_openings_share_a_well(openings: list[dict[str, Any]], shared: list[list[int]]) -> None:
    """None overlaps another one."""
    found = _wells(*openings)
    assert [well["openings"] for well in found] == shared
    spans = sorted(well["span"] for well in found)
    assert all(before[1] < after[0] for before, after in zip(spans, spans[1:], strict=False))


@needs_node
@pytest.mark.parametrize(
    ("to", "exit_"),
    [
        pytest.param("right", [[3.67, 0], [3.67, 1.2]], id="right"),
        pytest.param("left", [[-3.67, 0], [-3.67, 1.2]], id="left"),
        pytest.param("out", [[-0.7, 4.17], [0.7, 4.17]], id="out"),
    ],
)
def test_outside_stairs_reach_the_ground(to: str, exit_: list[list[float]]) -> None:
    """Twelve risers of 18.3 cm make 2.2 m; the last step is the ground."""
    [well] = _wells(DOOR | {"well": {"stairs": {"to": to}}})
    corners = well["top"] + well["top"][:1]
    assert sorted(corners[well["exit"]:well["exit"] + 2]) == [pytest.approx(corner) for corner in exit_]
    assert len(well["steps"]) == 11
    assert well["steps"][-1]["top"] + well["rise"] == pytest.approx(0)


@needs_node
def test_stairs_down_a_slope_are_shorter() -> None:
    """How far they go depends on the ground where they end."""
    [level], [falling] = _wells(DOOR | {"well": {"stairs": {}}}), _wells(DOOR | {"well": {"stairs": {}}}, slope=-0.2)
    assert len(falling["steps"]) < len(level["steps"])


@needs_node
def test_a_courtyard_leans_outwards() -> None:
    """Its top is wider than its floor by the splay, in front and at each side."""
    [well] = _wells(DOOR | {"well": {"width": 4, "depth": 3, "splay": 1.5, "splay_sides": 1}})
    assert well["bottom"] == [pytest.approx(corner) for corner in ([-2, 0], [2, 0], [2, 3], [-2, 3])]
    assert well["top"] == [pytest.approx(corner) for corner in ([-3, 0], [3, 0], [3, 4.5], [-3, 4.5])]


@needs_node
def test_past_the_corner_a_well_has_its_own_wall() -> None:
    """The house's wall ends at 5 m: from there on something else must hold the ground."""
    [well] = _wells(DOOR | {"offset": 4, "well": {"stairs": {"to": "right"}}})
    assert [[well["top"][at][0], well["top"][at + 1][0]] for at in well["house"]] == [[pytest.approx(3.3), pytest.approx(5)]]


@needs_node
@pytest.mark.parametrize(("place", "is_open"), [pytest.param((0, 4.3), True, id="in-the-well"), pytest.param((2, 4.3), False, id="beside-it")])
def test_the_ground_is_open_at_a_well(place: tuple[float, float], is_open: bool) -> None:
    assert js("return (await scene.groundUnder(house, 1, place)).open", house=HOUSE | {"openings": [WINDOW]}, place=place) is is_open


@needs_node
def test_windows_above_stay_spread_over_a_basement_window() -> None:
    code = "const spread = (list) => openings.autoOpenings({ ...house, openings: list }, 'front').length; return [spread([]), spread([window])]"
    without, with_one = js(code, house=HOUSE, window=WINDOW)
    assert without == with_one > 0


@needs_node
def test_a_basement_changes_no_light_above() -> None:
    """Its windows are in the list, and their wells take nothing from the others."""
    above = WINDOW | {"floor": 0, "sill": 0.9}
    code = "return Promise.all([[above], [above, below]].map(async (openings) => (await scene.windowLight([{ ...house, openings, windows: 'none' }])).windows.filter((entry) => entry.key === '0' || entry.opening.floor < 0)))"
    [without, with_one] = js(code, house=HOUSE, above=above, below=WINDOW | {"well": {"rim": 1, "railing": 1}})
    assert [window["key"] for window in with_one] == ["0", "1"]
    assert with_one[:1] == without


@needs_node
def test_the_basement_takes_its_windows_along() -> None:
    """Those of the other floors stay, on wings too."""
    above = WINDOW | {"floor": 0}
    house = HOUSE | {"openings": [WINDOW, above], "wings": [{"openings": [above, WINDOW]}]}
    assert js("rooms.fillBasement(house); return [house.openings, house.wings[0].openings]", house=house) == [[above], [above]]


@needs_node
@pytest.mark.parametrize(
    ("bottom", "place"),
    [pytest.param(-0.8, {"floor": -1, "sill": 1.4}, id="basement"), pytest.param(1.2, {"floor": 0, "sill": 0.9}, id="ground-floor")],
)
def test_the_floor_of_a_height(bottom: float, place: dict[str, float]) -> None:
    assert js("return openings.floorAndSill(house, bottom)", house=HOUSE, bottom=bottom) == place


@pytest.mark.parametrize(
    "well",
    [
        pytest.param({"width": 0}, id="no-width"), pytest.param({"depth": 50}, id="too-deep"), pytest.param({"shape": "star"}, id="unknown-shape"),
        pytest.param({"stairs": {"steps": 0}}, id="no-steps"), pytest.param({"color": "red"}, id="not-a-colour"),
    ],
)
def test_what_a_well_cannot_be(well: dict[str, Any]) -> None:
    SiteScene.model_validate({"objects": [HOUSE | {"openings": [WINDOW | {"well": {}}]}]})
    with pytest.raises(ValidationError):
        SiteScene.model_validate({"objects": [HOUSE | {"openings": [WINDOW | {"well": well}]}]})


@pytest.mark.parametrize(("basement", "told"), [pytest.param({}, [], id="with"), pytest.param(None, [["objects", 0, "building", "openings"]], id="without")])
def test_basement_windows_need_a_basement(basement: dict[str, Any] | None, told: list[list[Any]]) -> None:
    scene = SiteScene.model_validate({"objects": [HOUSE | {"basement": basement, "openings": [WINDOW]}]})
    assert [hint["loc"] for hint in plan_hints(scene)] == told
