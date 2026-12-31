"""A photo of a building plan laid under the floor plan: where its places come to lie, and lengths typed from it."""

import pytest

from js import js, needs_node

pytestmark = needs_node

PLAN = [[-5, -4], [5, -4], [5, 4], [-5, 4]]
# The same rectangle seen straight, and as a camera held at a slant sees it
STRAIGHT = [[100, 100], [600, 100], [600, 500], [100, 500]]
SLANTED = [[310, 420], [2700, 300], [2900, 2050], [150, 1900]]


@pytest.mark.parametrize("seen", [pytest.param(STRAIGHT, id="straight"), pytest.param(SLANTED, id="slanted"), pytest.param([*reversed(STRAIGHT)], id="mirrored")])
def test_four_corners_settle_how_a_photo_lies(seen: list[list[float]]) -> None:
    """There and back again, every corner is where it was."""
    code = """const matrix = homography.homography(plan, seen);
    return [plan.map((p) => homography.taken(matrix, p)), seen.map((p) => homography.taken(homography.inverse(matrix), p))];"""
    there, back = js(code, plan=PLAN, seen=seen)
    assert there == [pytest.approx(point, abs=1e-6) for point in seen]
    assert back == [pytest.approx(point, abs=1e-6) for point in PLAN]


def test_corners_in_a_line_settle_nothing() -> None:
    """Three of four corners in one line: no photo of a rectangle looks like this."""
    assert js("return homography.homography(plan, seen)", plan=[[0, 0], [1, 0], [2, 0], [3, 0]], seen=STRAIGHT) is None


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_pinned_places_lie_where_they_were_put(count: int) -> None:
    """However many corners were put, none of them moves away again."""
    code = """const base = homography.homography(plan, straight);
    const matrix = homography.pinned(base, plan.slice(0, count).map((from, index) => ({ from, to: slanted[index] })));
    return plan.slice(0, count).map((p) => homography.taken(matrix, p));"""
    assert js(code, plan=PLAN, straight=STRAIGHT, slanted=SLANTED, count=count) == [pytest.approx(point, abs=1e-3) for point in SLANTED[:count]]


def test_one_pin_only_shifts() -> None:
    """The other corners go along by as much, so the photo keeps its size."""
    code = """const matrix = homography.pinned(homography.homography(plan, seen), [{ from: plan[0], to: [130, 80] }]);
    return plan.map((p) => homography.taken(matrix, p));"""
    assert js(code, plan=PLAN, seen=STRAIGHT) == [pytest.approx([x + 30, y - 20], abs=1e-6) for x, y in STRAIGHT]


@pytest.mark.parametrize(
    ("points", "way"),
    [
        pytest.param(STRAIGHT, 1, id="clockwise"),
        pytest.param([*reversed(STRAIGHT)], -1, id="mirrored"),
        pytest.param([[100, 100], [600, 500], [600, 100], [100, 500]], 0, id="crossing"),
        pytest.param([[100, 100], [600, 100], [200, 200], [100, 500]], 0, id="dented"),
    ],
)
def test_which_way_corners_go_round(points: list[list[float]], way: int) -> None:
    """Corners put in the wrong order are noticed."""
    assert js("return homography.roundabout(points)", points=points) == way


@pytest.mark.parametrize(("seen", "shape"), [pytest.param(STRAIGHT, 1.25, id="straight"), pytest.param(SLANTED, None, id="slanted")])
def test_proportion_only_told_by_a_straight_photo(seen: list[list[float]], shape: float | None) -> None:
    """Slanted, the sides seen say nothing about those of the house."""
    assert js("return homography.proportion(seen)", seen=seen) == shape


@pytest.mark.parametrize(
    ("text", "unit", "limits", "length"),
    [
        pytest.param("3,76", "m", (0.5, 20), 3.76, id="metres-with-a-comma"),
        pytest.param("376", "m", (0.5, 20), 3.76, id="centimetres"),
        pytest.param("3760", "m", (0.5, 20), 3.76, id="millimetres"),
        pytest.param("36.5", "cm", (5, 80), 36.5, id="wall-in-centimetres"),
        pytest.param("0,365", "cm", (5, 80), 36.5, id="wall-in-metres"),
        pytest.param("365", "cm", (5, 80), 36.5, id="wall-in-millimetres"),
        pytest.param("0", "m", (0.5, 20), 0, id="none-that-can-be-meant"),
    ],
)
def test_lengths_as_plans_give_them(text: str, unit: str, limits: tuple[float, float], length: float) -> None:
    """The unit is the one that gives a possible length."""
    assert js("return lengths.typed(text, unit, ...limits)", text=text, unit=unit, limits=limits) == pytest.approx(length)
