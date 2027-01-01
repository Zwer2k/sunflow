"""Rooms connected to Home Assistant: which entities of an area tell something of a room, and what the view into the house says of it."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from pydantic import ValidationError
import pytest
from sunflow.config.site import SiteScene
from sunflow.devices.areas import areas_with_entities, room_kind
from sunflow.devices.discovery import Snapshot
from sunflow.ha import HAError

from js import js, needs_node
from test_scene import _site_client


def _state(of: str, state: str = "on", **attributes: Any) -> dict[str, Any]:
    return {"entity_id": of, "state": state, "attributes": attributes}


@pytest.mark.parametrize(("entity_id", "attributes", "kind"), [
    pytest.param("sensor.a", {"device_class": "temperature"}, "temperature", id="thermometer"),
    pytest.param("sensor.a", {"device_class": "power"}, "other", id="power"),
    pytest.param("binary_sensor.a", {"device_class": "window"}, "window", id="window-contact"),
    pytest.param("binary_sensor.a", {"device_class": "motion"}, "other", id="motion"),
    pytest.param("cover.a", {"device_class": "shutter"}, "cover", id="shutter"),
    pytest.param("cover.a", {}, "cover", id="cover-of-any-kind"),
    pytest.param("cover.a", {"device_class": "garage"}, "window", id="garage-door"),
    pytest.param("cover.a", {"device_class": "awning"}, "other", id="awning"),
    pytest.param("light.a", {}, "light", id="light"),
])
def test_what_an_entity_tells_of_a_room(entity_id: str, attributes: dict[str, Any], kind: str) -> None:
    assert room_kind(entity_id, attributes) == kind


def test_an_area_has_the_entities_of_its_devices() -> None:
    """One put into another area itself is there; diagnostic, hidden and grouped ones tell nothing of the room."""
    states = [
        _state("light.lamp", friendly_name="Lampe"), _state("light.moved"), _state("light.hidden"), _state("light.group", entity_id=["light.lamp"]),
        _state("sensor.chip", device_class="temperature"), _state("sensor.power", device_class="power"),
    ]
    registry = [
        {"entity_id": "light.lamp", "device_id": "d"}, {"entity_id": "light.moved", "device_id": "d", "area_id": "hall"},
        {"entity_id": "light.hidden", "device_id": "d", "hidden_by": "user"}, {"entity_id": "light.group", "area_id": "living"},
        {"entity_id": "sensor.chip", "device_id": "d", "entity_category": "diagnostic"}, {"entity_id": "sensor.power", "device_id": "d"}, {"entity_id": "light.gone", "device_id": "d"},
    ]
    snapshot = Snapshot(entries=[], devices=[{"id": "d", "area_id": "living"}], entities=registry, states={state["entity_id"]: state for state in states}, energy_prefs=None)
    areas = [{"area_id": "living", "name": "Wohnzimmer", "temperature_entity_id": "sensor.t"}, {"area_id": "hall", "name": "Flur"}]

    assert areas_with_entities(areas, snapshot) == [
        {"area_id": "hall", "name": "Flur", "temperature": None, "humidity": None, "entities": [{"entity_id": "light.moved", "name": "light.moved", "kind": "light"}]},
        {"area_id": "living", "name": "Wohnzimmer", "temperature": "sensor.t", "humidity": None, "entities": [{"entity_id": "light.lamp", "name": "Lampe", "kind": "light"}]},
    ]


def test_the_page_asks_for_the_areas(tmp_path: Path) -> None:
    client = _site_client(tmp_path)

    async def areas() -> list[dict[str, Any]]:
        return [{"area_id": "living", "name": "Wohnzimmer"}]

    async def fails() -> list[dict[str, Any]]:
        raise HAError("gone")

    client.app.state.ha = SimpleNamespace(get_areas=areas)
    assert [area["name"] for area in client.get("/api/v1/scene/areas").json()] == ["Wohnzimmer"]
    client.app.state.ha = SimpleNamespace(get_areas=fails)
    assert client.get("/api/v1/scene/areas").status_code == 502


STATES = {
    "sensor.t": {"name": "Thermometer", "state": "21.44", "unit": "°C", "kind": "temperature"}, "sensor.fridge": {"name": "Kühlschrank", "state": "4", "unit": "°C", "kind": "temperature"},
    "sensor.dead": {"name": "Alt", "state": "unavailable", "unit": "°C", "kind": "temperature"}, "sensor.h": {"name": "Feuchte", "state": "48.2", "unit": "%", "kind": "humidity"},
    "climate.a": {"name": "Heizung", "state": "heat", "temperature": 20.5, "kind": "climate"}, "light.a": {"name": "A", "state": "on", "kind": "light"}, "light.b": {"name": "B", "state": "off", "kind": "light"},
    "binary_sensor.w": {"name": "W", "state": "on", "kind": "window"}, "binary_sensor.shut": {"name": "S", "state": "off", "kind": "window"},
    "cover.up": {"name": "Auf", "state": "open", "position": 100, "kind": "cover"}, "cover.half": {"name": "Halb", "state": "open", "position": 40, "kind": "cover"}, "cover.down": {"name": "Zu", "state": "closed", "kind": "cover"},
    "sensor.co2": {"name": "CO2", "state": "812", "unit": "ppm", "kind": "other"},
}


@needs_node
@pytest.mark.parametrize(("of_area", "told", "chosen", "words"), [
    pytest.param(["sensor.t", "sensor.h", "light.a", "light.b"], {}, [], ["21,4 °C · 48 %", "Licht an"], id="usual"),
    pytest.param(["sensor.t", "sensor.fridge"], {}, [], [], id="several-thermometers-none-guessed"),
    pytest.param(["sensor.t", "sensor.fridge"], {"temperature": "sensor.t"}, [], ["21,4 °C"], id="the-one-of-the-area"),
    pytest.param(["sensor.t", "sensor.fridge"], {"temperature": "sensor.fridge"}, ["sensor.t"], ["21,4 °C"], id="the-chosen-one"),
    pytest.param(["sensor.dead"], {}, [], [], id="unavailable"),
    pytest.param(["climate.a"], {}, [], ["20,5 °"], id="of-the-heating"),
    pytest.param(["binary_sensor.w", "binary_sensor.shut"], {}, [], ["Fenster/Tür offen"], id="open-window"),
    pytest.param(["binary_sensor.shut", "light.b", "cover.up"], {}, [], [], id="nothing-to-tell"),
    pytest.param(["cover.half"], {}, [], ["Rollladen 40 % offen"], id="half-down"),
    pytest.param(["cover.down", "cover.up"], {}, [], ["Rollladen zu"], id="down"),
    pytest.param([], {}, ["sensor.co2", "light.a"], ["Licht an", "CO2: 812 ppm"], id="entities-alone"),
])
def test_what_a_room_says(of_area: list[str], told: dict[str, str], chosen: list[str], words: list[str]) -> None:
    area = {"area_id": "a", "name": "A", "temperature": None, "humidity": None, "entities": [{"entity_id": entity, "kind": STATES[entity]["kind"]} for entity in of_area]} | told
    code = "return roomStates.roomWords(roomStates.roomStates(room, [area], states)).map(({ text }) => text)"
    assert js(code, room={"id": "r", "area": "a", "entities": chosen}, area=area, states=STATES) == words


@needs_node
@pytest.mark.parametrize(("covers", "down"), [
    pytest.param(["cover.half"], {"1/r": 0.6}, id="one"),
    pytest.param(["cover.down", "cover.up"], {"1/r": 0.5}, id="on-average"),
    pytest.param(["light.a"], {}, id="room-without-any"),
])
def test_how_far_down_the_shutters_of_a_room_are(covers: list[str], down: dict[str, float]) -> None:
    building = {"plans": [{"floor": 1, "rooms": [{"id": "r", "entities": covers}]}]}
    assert js("return roomStates.shuttersNow(building, [], states)", building=building, states=STATES) == down


@needs_node
def test_rooms_are_matched_by_their_names() -> None:
    """Each area once over all floors, and not where a room has one already."""
    rooms = [{"id": "a", "name": "küche "}, {"id": "b", "name": "Flur"}, {"id": "c", "name": "Bad"}, {"id": "d", "name": None}]
    upstairs = [{"id": "a", "name": "Flur oben", "area": "hall"}]
    areas = [{"area_id": "kitchen", "name": "Küche"}, {"area_id": "hall", "name": "Flur"}]
    code = "return roomStates.matching(below, areas, object).map(([room, area]) => [room.id, area.area_id])"
    assert js(code, below=rooms, areas=areas, object={"plans": [{"rooms": rooms}, {"rooms": upstairs}]}) == [["a", "kitchen"]]


@needs_node
def test_a_room_keeps_its_area_when_it_is_divided() -> None:
    """The part left over keeps it, the new one has none."""
    room = {"id": "room-1", "name": "Küche", "area": "kitchen", "entities": ["light.a"], "points": [[-4, -3], [4, -3], [4, 3], [-4, 3]]}
    code = "const h = { width: 8, depth: 6, plans: [{ floor: 0, rooms: [room], doors: [] }] }; return rooms.divide(rooms.planOf(h, 0), rooms.shellOf(h, 0), 0, [[0, -3], [0, 3]]).rooms.map(({ area, entities }) => [area ?? null, entities ?? null])"
    assert js(code, room=room) == [["kitchen", ["light.a"]], [None, None]]


@pytest.mark.parametrize("change", [pytest.param({"entities": ["no entity"]}, id="not-an-entity"), pytest.param({"entities": ["light.a"] * 21}, id="too-many"), pytest.param({"area": ""}, id="empty-area")])
def test_what_a_room_cannot_be_connected_to(change: dict[str, Any]) -> None:
    room = {"id": "r", "points": [[-4, -3], [4, -3], [4, 3], [-4, 3]], "area": "living", "entities": ["light.a"]}
    house = {"id": "h", "kind": "building", "width": 8, "depth": 6}
    SiteScene.model_validate({"objects": [house | {"plans": [{"floor": 0, "rooms": [room]}]}]})
    with pytest.raises(ValidationError):
        SiteScene.model_validate({"objects": [house | {"plans": [{"floor": 0, "rooms": [room | change]}]}]})
