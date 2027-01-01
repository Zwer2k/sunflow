"""Clicking single parts of a building in the property scene: what a click meets is what gets marked and whose settings open."""

from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node

HOUSE: dict[str, Any] = {
    "id": "h", "kind": "building", "type": "house", "x": 0, "z": 0, "rotation": 0, "width": 10, "depth": 8, "floors": 2, "floor_height": 2.8,
    "roof": {"shape": "gable", "ridge": "width", "pitch_front": 35, "overhang": 0.4},
    "windows": "auto", "blank": [],
    "openings": [
        {"type": "window", "facade": "front", "floor": 0, "offset": 2, "width": 1.4, "height": 1.3, "sill": 0.9},
        {"type": "door", "facade": "front", "floor": 0, "offset": -2, "width": 1, "height": 2.1, "sill": 0},
    ],
    "pv": [{"surface": "roof_front", "rows": 1, "columns": 2, "offset": 3, "module": {"width": 1.134, "height": 1.722}}],
    "roof_parts": [{"type": "skylight", "surface": "roof_front", "offset": -3, "offset_up": 1.5, "width": 1, "height": 1.2}],
    "wings": [{"side": "right", "width": 3, "depth": 4, "floors": 1, "floor_height": 2.8, "roof": {"shape": "flat"}, "openings": [
        {"type": "window", "facade": "left", "floor": 0, "offset": 0, "width": 1, "height": 1.2, "sill": 0.9}], "pv": []}],
}
INWARDS = [0, 0, -1]


@pytest.mark.parametrize(("ray", "part"), [
    pytest.param([[2, 1.6, 30], INWARDS], {"type": "opening", "wing": None, "index": 0}, id="a window's pane"),
    pytest.param([[-2, 1, 30], INWARDS], {"type": "opening", "wing": None, "index": 1}, id="a door"),
    pytest.param([[6.5, 1.6, 30], INWARDS], {"type": "opening", "wing": 0, "index": 0}, id="a window of a wing"),
    pytest.param([[6.5, 2.6, 30], INWARDS], {"type": "wing", "wing": None, "index": 0}, id="the wall of a wing"),
])
def test_a_click_finds_the_part(ray: list[list[float]], part: dict[str, Any]) -> None:
    """Its settings are in the list the part names, and something is there to mark."""
    [found] = js("return scene.partsOn(house, rays)", house=HOUSE, rays=[ray])
    assert found["at"] == part
    assert found["marked"] > 0
    assert found["listed"]


def test_a_wall_is_the_building_itself() -> None:
    assert js("return scene.partsOn(house, rays)", house=HOUSE, rays=[[[0, 2.7, 30], INWARDS]]) == [{"at": None, "marked": 0, "listed": False}]


def test_what_lies_on_top_can_be_met() -> None:
    """A net of rays from the front and above: under the eaves no window is met."""
    rays = [[[x / 5, z / 5 + 30, 30], [0, -1, -1]] for x in range(-26, 40) for z in range(0, 60)]
    found = js("return (await scene.partsOn(house, rays)).filter(({ at }) => at).map(({ at }) => [at.type, at.wing, at.index])", house=HOUSE, rays=rays)
    assert {tuple(part) for part in found} >= {("array", None, 0), ("roof", None, 0), ("wing", None, 0)}


def test_a_window_sunflow_placed_is_told_by_its_place() -> None:
    """It has no settings yet: its facade shows it instead."""
    rays = [[[-30, y / 5, z / 5], [1, 0, 0]] for y in range(2, 26) for z in range(-18, 19)]
    found = js("return (await scene.partsOn(house, rays)).filter(({ at }) => at)", house=HOUSE, rays=rays)
    assert found
    assert {entry["at"]["side"] for entry in found} == {"left"}
    assert all(entry["marked"] > 0 and not entry["listed"] for entry in found)
    assert len({tuple(entry["at"]["near"]) for entry in found}) > 1
