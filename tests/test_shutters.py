"""What shutters leave of the light in the rooms: a lowered one covers the glass from the top down."""

from typing import Any

import pytest

from js import js, needs_node
from test_room_light import BEDROOM, _house, _skylight, _window

pytestmark = needs_node


def _rooms(house: dict[str, Any], shutters: Any = None) -> list[dict[str, Any]]:
    return js(
        "return (await scene.roomLight([house], { shutters })).floors[0].rooms.map(({ median, windows, shut }) => ({ median: median[0], windows, shut }))",
        house=house, shutters=shutters,
    )


def _shuttered(**told: Any) -> dict[str, Any]:
    return _house(BEDROOM, [_window(shutter=True, **told)])


def test_a_lowered_shutter_leaves_the_lower_part_of_the_window() -> None:
    [half] = _rooms(_shuttered(height=1.4), 0.5)
    [low] = _rooms(_house(BEDROOM, [_window(height=0.7)]))
    assert half["median"] == pytest.approx(low["median"], rel=0.05)


def test_the_further_down_the_darker() -> None:
    medians = [_rooms(_shuttered(), down)[0]["median"] for down in (0, 0.3, 0.6, 1)]
    assert medians == sorted(medians, reverse=True)
    assert medians[-1] == 0


@pytest.mark.parametrize(("house", "windows"), [
    pytest.param(_shuttered(), 1, id="wall"),
    pytest.param(_house(BEDROOM, [], roof_parts=[_skylight(shutter=True)]), 1, id="flat-roof"),
])
def test_a_room_keeps_its_windows_behind_shutters(house: dict[str, Any], windows: int) -> None:
    assert _rooms(house, 1) == [{"median": 0, "windows": windows, "shut": windows}]


@pytest.mark.parametrize(("house", "shutters"), [
    pytest.param(_house(BEDROOM, [_window()]), 1, id="window-without-one"),
    pytest.param(_shuttered(), {"0/room-2": 1}, id="down-in-another-room"),
    pytest.param(_shuttered(), {"0/room-1": 0}, id="up"),
])
def test_other_shutters_take_nothing(house: dict[str, Any], shutters: Any) -> None:
    assert _rooms(house, shutters) == _rooms(house)


def test_shutters_are_down_by_room() -> None:
    assert _rooms(_shuttered(), {"0/room-1": 0.5}) == _rooms(_shuttered(), 0.5)


@pytest.mark.parametrize(("down", "fewer"), [
    pytest.param(0.5, lambda some, free: 0 < some < free, id="half"),
    pytest.param(1, lambda some, free: some == 0, id="down"),
])
def test_shutters_keep_the_sun_out(down: float, fewer: Any) -> None:
    glass = [
        js("return (await scene.roomSun([house], 'room-1', { shutters })).glass[0].reduce((sum, month) => sum + month, 0)", house=_shuttered(), shutters=shutters)
        for shutters in (None, down)
    ]
    assert fewer(glass[1], glass[0])
