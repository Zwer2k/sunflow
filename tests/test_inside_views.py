"""The views into a house: walls cut low, walls at their full height, and the view from above."""

from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node

HOUSE: dict[str, Any] = {
    "id": "h", "kind": "building", "type": "house", "x": 0, "z": 0, "rotation": 0, "width": 10, "depth": 8, "floors": 1, "floor_height": 2.8,
    "roof": {"shape": "flat"}, "windows": "none", "blank": [], "openings": [], "wings": [],
    "plans": [{"floor": 0, "doors": [], "stairs": [], "rooms": [
        {"id": "a", "name": "A", "points": [[-5, -4], [0, -4], [0, 4], [-5, 4]]},
        {"id": "b", "name": "B", "points": [[0, -4], [5, -4], [5, 4], [0, 4]]},
    ]}],
}


def test_full_walls_are_cut_nowhere_and_from_above_everywhere() -> None:
    """From a side only the walls in the way are cut low; from above all are cut whatever was chosen for the walls."""
    views = js("return scene.insideViews(house, 0)", house=HOUSE)
    assert views["full"] == 0
    assert 0 < views["low"] < views["above"]
    assert views["aboveFull"] == views["above"]


def test_the_view_from_above_knows_the_size_of_each_room() -> None:
    """Between the walls: 36 cm outside and 12 cm between the rooms, as houses have them unless told otherwise."""
    sizes = js("return (await scene.insideViews(house, 0)).sizes", house=HOUSE)
    assert sizes == pytest.approx([4.58 * 7.28] * 2, abs=0.01)
