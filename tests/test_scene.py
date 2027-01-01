"""What goes where in the live view's house pictures."""

from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from typing import Any

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sunflow.api import create_app
from sunflow.api.live import usage_profile
from sunflow.config.models import DisplaySettings, ForecastPlane
from sunflow.config.shading import shading_key
from sunflow.config.site import Ground, SiteScene, albedo, ground_cover, ground_height, plot_outline, surface_orientation
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary

SCENE = {"roofs": {"inv:0": "carport", "inv:1": "hidden"}, "inverters": ["inv"], "consumers": {"wp": "heatpump", "tv": "house"}}


def _client(tmp_path: Path) -> TestClient:
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    return TestClient(app)


def test_scene_is_stored_apart_from_the_display(tmp_path: Path) -> None:
    """The display page saves without the scene and does not undo it."""
    client = _client(tmp_path)

    assert client.put("/api/v1/config/display/scene", json=SCENE).json() == SCENE
    client.put("/api/v1/config/display", json={"weather_mobile": False})

    assert client.get("/api/v1/config/display").json()["scene"] == SCENE


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"roofs": {"inv": "garden"}}, id="unknown roof face"),
        pytest.param({"consumers": {"wp": "pool"}}, id="unknown figure"),
        pytest.param({"inverters": ["a", "b", "c"]}, id="three inverters"),
    ],
)
def test_scene_refuses_unknown_places(tmp_path: Path, body: dict[str, object]) -> None:
    """Unknown roof faces or figures and more than two inverter places are refused."""
    assert _client(tmp_path).put("/api/v1/config/display/scene", json=body).status_code == 422



SITE = {
    "north": 315.0,
    "width": 30.0,
    "depth": 24.0,
    "objects": [
        {
            "id": "house", "kind": "building", "name": "Haus", "x": -5.0, "z": -1.0, "width": 11.0, "depth": 9.0,
            "floors": 2, "hub": True, "roof": {"shape": "gable", "pitch_front": 10, "pitch_back": 20},
            "pv": [{"surface": "roof_front", "plane": "solcast:se-ref"}, {"surface": "roof_back", "plane": "solcast:nw-ref"}],
        },
        {"id": "grid", "kind": "grid", "x": 12.0, "z": 10.0},
    ],
    "night_brightness": 0.7,
    "day_brightness": 0.9,
}


def _site_client(tmp_path: Path) -> TestClient:
    """With Home Assistant's location and a Solcast site sensor telling the plane's direction, tilt and capacity."""

    class Snapshots:
        async def get(self, fresh: bool = False) -> Snapshot:
            states = {
                "sensor.solcast_se": {"entity_id": "sensor.solcast_se", "attributes": {"resource_id": "se-ref", "azimuth": -135, "tilt": 10, "capacity": 6.8}},
                "zone.garden": {"entity_id": "zone.garden", "attributes": {"friendly_name": "Garten", "latitude": 50.2, "longitude": 8.9, "radius": 50}},
            }
            return Snapshot(entries=[], devices=[], entities=[], states=states, energy_prefs=None)

    async def command(name: str, **_: object) -> dict[str, float]:
        return {"latitude": 50.1, "longitude": 8.7, "elevation": 120}

    client = _client(tmp_path)
    app = client.app
    app.state.snapshots = Snapshots()
    app.state.ha = SimpleNamespace(command=command)
    app.state.profiles = ProfileLibrary(profiles={})
    store = app.state.store
    config = store.load()
    config.forecast_planes = [ForecastPlane(source="solcast", ref="se-ref", name="Süd-Ost", device_id="inv", strings=["inv:1"])]
    store.save(config)
    return client


def test_scene_entities_list_and_states(tmp_path: Path) -> None:
    """Without ids all entities come to choose from; with ids their states, a cover's position too, and unknown ids are left out."""
    client = _site_client(tmp_path)

    listed = client.get("/api/v1/scene/entities").json()
    states = client.get("/api/v1/scene/entities", params={"ids": "zone.garden,sensor.gone"}).json()

    assert [entry["entity_id"] for entry in listed] == ["sensor.solcast_se", "zone.garden"]
    assert states == [{"entity_id": "zone.garden", "name": "Garten", "state": None, "unit": None, "position": None, "kind": "other", "temperature": None}]


def test_site_scene_brings_location_planes_and_schema(tmp_path: Path) -> None:
    """The scene page gets the sun's place, each plane with direction, tilt and capacity, and the settings' schema."""
    data = _site_client(tmp_path).get("/api/v1/scene").json()

    assert data["location"] == {"latitude": 50.1, "longitude": 8.7, "elevation": 120}
    assert data["planes"] == [
        {"key": "solcast:se-ref", "name": "Süd-Ost", "device_id": "inv", "strings": ["inv:1"], "azimuth": 135.0, "tilt": 10.0, "capacity_kw": 6.8, "optimizers": {}, "optimizer_names": {}}
    ]
    assert data["site"] is None
    # Every setting tells what it is and whether the editor shows it
    roof = data["schema"]["$defs"]["Roof"]["properties"]
    assert roof["shape"]["level"] == "basic"
    assert roof["overhang"]["level"] == "advanced"
    assert all(prop.get("description") for prop in roof.values())


def test_site_scene_is_kept_apart_from_the_display(tmp_path: Path) -> None:
    """The edited scene is stored with its defaults filled in; saving the display page does not drop it."""
    client = _site_client(tmp_path)

    stored = client.put("/api/v1/scene", json=SITE).json()
    client.put("/api/v1/config/display", json={"weather_mobile": False})

    assert client.get("/api/v1/scene").json()["site"] == stored
    assert stored["objects"][0]["roof"]["overhang"] == 0.35
    assert stored["objects"][0]["pv"][0]["module"]["orientation"] == "portrait"


def test_saved_scenes_can_be_taken_back(tmp_path: Path) -> None:
    """Every saved change keeps the scene before it; undo brings them back one by one until none is left."""
    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)
    client.put("/api/v1/scene", json=SITE | {"north": 90.0})
    client.put("/api/v1/scene", json=SITE | {"north": 90.0})
    client.put("/api/v1/scene", json=SITE | {"north": 180.0})

    assert client.get("/api/v1/scene").json()["earlier"] == 2
    first = client.post("/api/v1/scene/undo").json()
    assert (first["site"]["north"], first["earlier"]) == (90.0, 1)
    assert client.post("/api/v1/scene/undo").json()["site"]["north"] == 315.0
    assert client.post("/api/v1/scene/undo").status_code == 409
    assert client.get("/api/v1/scene").json()["site"]["north"] == 315.0


def test_several_properties(tmp_path: Path) -> None:
    """Devices may stand on several plots: each scene has its id and name, its own place for the sun, and can be removed and brought back."""
    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)
    garden = {"id": "garden", "name": "Garten", "latitude": 48.0, "longitude": 11.0, "objects": [{"id": "shed", "kind": "building"}]}
    client.put("/api/v1/scene", json=garden)

    first = client.get("/api/v1/scene").json()
    assert first["scenes"] == [{"id": "main", "name": None}, {"id": "garden", "name": "Garten"}]
    assert first["site"]["id"] == "main"
    assert first["placed"] == {"main": {"planes": ["solcast:nw-ref", "solcast:se-ref"], "devices": []}, "garden": {"planes": [], "devices": []}}
    second = client.get("/api/v1/scene", params={"id": "garden"}).json()
    assert second["site"]["objects"][0]["id"] == "shed"
    assert second["location"] == {"latitude": 48.0, "longitude": 11.0, "elevation": 120}
    # Home Assistant's own place and its zones stay on offer to take a location from
    assert second["home"] == {"latitude": 50.1, "longitude": 8.7, "elevation": 120}
    assert second["zones"] == [{"name": "Garten", "latitude": 50.2, "longitude": 8.9}]
    assert client.get("/api/v1/scene", params={"id": "nowhere"}).status_code == 404

    assert client.delete("/api/v1/scene/garden").json() == {"scenes": [{"id": "main", "name": None}]}
    assert client.delete("/api/v1/scene/garden").status_code == 404
    assert client.post("/api/v1/scene/undo", params={"id": "garden"}).json()["site"]["name"] == "Garten"
    assert [scene["id"] for scene in client.get("/api/v1/scene").json()["scenes"]] == ["main", "garden"]


def test_the_one_scene_of_the_prototype_becomes_the_first() -> None:
    """A configuration with the single "site" of the first prototype keeps it as the first property."""
    display = DisplaySettings.model_validate({"site": SITE})

    assert [site.id for site in display.sites] == ["main"]
    assert display.site().north == 315.0


@pytest.mark.parametrize(
    ("outline", "valid"),
    [
        pytest.param([[0, 0], [10, 0], [10, 8], [4, 8], [4, 14], [0, 14]], True, id="l-shaped"),
        pytest.param([[0, 0], [10, 0]], False, id="two-corners"),
        pytest.param([[0, 0], [10, 10], [10, 0], [0, 10]], False, id="edges-cross"),
        pytest.param([[0, 0], [10, 0], [20, 0]], False, id="no-area"),
    ],
)
def test_outline_is_a_simple_plot(outline: list[list[float]], valid: bool) -> None:
    """A free outline needs three corners, an area, and edges that do not cross."""
    assert _valid({"outline": [{"x": x, "z": z} for x, z in outline]}) == valid


def test_rectangle_as_outline() -> None:
    """Without an outline the plot is its rectangle: back, right, front, left, each edge with its side's border."""
    scene = SiteScene.model_validate({"width": 20, "depth": 10, "borders": {"right": {"style": "wall", "height": 1.5}}})

    corners = plot_outline(scene)

    assert [(c.x, c.z, c.border) for c in corners] == [(-10, -5, "hedge"), (10, -5, "wall"), (10, 5, "none"), (-10, 5, "hedge")]
    assert corners[1].border_height == 1.5


@pytest.mark.parametrize(
    ("direction", "x", "z", "height"),
    [
        pytest.param(0, 0, 10, -1.0, id="falls-to-the-street"),
        pytest.param(180, 0, 10, 1.0, id="falls-to-the-back"),
        pytest.param(90, -10, 0, -1.0, id="falls-to-the-left"),
        pytest.param(270, -10, 0, 1.0, id="falls-to-the-right"),
    ],
)
def test_ground_height_on_a_slope(direction: float, x: float, z: float, height: float) -> None:
    """Ten percent slope: one metre per ten metres, falling towards its direction."""
    scene = SiteScene.model_validate({"terrain": {"slope": 10, "direction": direction}})

    assert ground_height(scene, x, z) == pytest.approx(height)


TERRACED = {
    "terrain": {"slope": 10, "direction": 0},
    "ground": "meadow",
    "objects": [
        {"id": "terrace", "kind": "path", "x": 0, "z": 5, "width": 6, "depth": 4, "material": "stone", "height": 1, "slope": 0, "edge": "stone"},
        {"id": "bed", "kind": "path", "x": 1, "z": 5, "width": 1, "depth": 1, "material": "bed", "height": 0.3},
        {"id": "ramp", "kind": "path", "x": 10, "z": 0, "width": 4, "depth": 4, "rotation": 45, "material": "gravel", "slope": 20, "direction": 90},
        {"id": "pit", "kind": "path", "x": -10, "z": 0, "shape": "polygon", "points": [[-2, -2], [2, -2], [2, 2], [0, 0], [-2, 2]], "material": "sand", "height": -0.5},
        {"id": "way", "kind": "path", "x": -10, "z": 8, "shape": "line", "points": [[0, 0], [3, 0]], "material": "gravel", "height": 2},
    ],
}


@pytest.mark.parametrize(
    ("x", "z", "height", "cover"),
    [
        pytest.param(0, 8, -0.8, "meadow", id="general-slope"),
        pytest.param(2.5, 6.5, 0.5, "stone", id="level-terrace-above-its-centre"),
        pytest.param(1, 5, 0.8, "bed", id="bed-on-the-terrace"),
        pytest.param(10, 0, 0.0, "gravel", id="ramp-centre"),
        pytest.param(9, 0, -0.2, "gravel", id="ramp-falls-to-the-left"),
        pytest.param(12.5, 0, 0.5, "gravel", id="ramp-corner-of-the-turned-square"),
        pytest.param(12.5, 1.5, -0.15, "meadow", id="beside-the-turned-ramp"),
        pytest.param(-11.8, 1.5, -0.65, "sand", id="hollow-follows-the-ground"),
        pytest.param(-10, 1.5, -0.15, "meadow", id="notch-of-the-polygon"),
        pytest.param(-9, 8, -0.8, "meadow", id="a-line-shapes-nothing"),
    ],
)
def test_areas_shape_and_cover_the_ground(x: float, z: float, height: float, cover: str) -> None:
    """Areas raise, lower or tilt the ground where they lie (turned, as polygons, on each other) and give it their cover."""
    scene = SiteScene.model_validate(TERRACED)

    assert ground_height(scene, x, z) == pytest.approx(height)
    assert ground_cover(scene, x, z) == cover


@pytest.mark.parametrize(
    ("points", "slope", "x", "z", "height"),
    [
        pytest.param([[5, 5, 1.0]], 0, -8, 3, 1.0, id="one-point-lifts-the-level-ground"),
        pytest.param([[0, 0, 1.0]], 10, 0, 10, 0.0, id="one-point-lifts-the-even-slope"),
        pytest.param([[0, 0, 0.0], [10, 0, 2.0]], 0, 5, 7, 1.0, id="two-points-a-slope-along-their-line"),
        pytest.param([[0, 0, 0.0], [10, 0, 1.0], [0, 10, 2.0]], 0, 10, 10, 3.0, id="three-points-a-plane"),
        pytest.param([[0, 0, 0.0], [10, 0, 1.0], [0, 10, 2.0], [10, 10, 3.0], [5, 5, 1.5]], 0, 2, 7, 1.6, id="points-on-a-plane-stay-a-plane"),
        pytest.param([[0, 0, 0.0], [5, 0, 1.0], [10, 0, 0.0]], 0, 5, 0, 1.0, id="points-in-a-line-are-met"),
    ],
)
def test_free_terrain_through_height_points(points: list[list[float]], slope: float, x: float, z: float, height: float) -> None:
    """The ground passes through its height points: one or two move the even slope, three and more give a smooth free form."""
    scene = SiteScene.model_validate({"terrain": {"slope": slope, "points": [{"x": px, "z": pz, "height": h} for px, pz, h in points]}})

    assert ground_height(scene, x, z) == pytest.approx(height, abs=1e-6)


def test_balcony_and_awning() -> None:
    """A balcony and an awning are objects of their own with their defaults; an awning is out between 0 and 1."""
    scene = SiteScene.model_validate({"objects": [{"id": "b", "kind": "balcony"}, {"id": "a", "kind": "awning", "extension": 0.5}]})

    balcony, awning = scene.objects
    assert (balcony.support, balcony.railing, balcony.depth) == ("cantilever", "bars", 1.5)
    assert (awning.extension, awning.tilt) == (0.5, 15.0)
    assert not _valid({"objects": [{"id": "a", "kind": "awning", "extension": 1.5}]})


WALL = [{"points": [[-10, z], [10, z]], "height": height} for z, height in [(0, 0.0), (1, 1.0), (2, 1.0), (3, 0.0)]]


@pytest.mark.parametrize(
    ("terrain", "x", "z", "height"),
    [
        pytest.param({"lines": WALL}, 0, -5, 0.0, id="before-the-bank-level"),
        pytest.param({"lines": WALL}, 3, 0.5, 0.5, id="flank-a-straight-ramp"),
        pytest.param({"lines": WALL}, -4, 1.5, 1.0, id="crest-between-two-lines-at-one-height"),
        pytest.param({"lines": WALL}, 7, 2.75, 0.25, id="back-flank"),
        pytest.param({"lines": WALL}, 0, 8, 0.0, id="behind-the-bank-level"),
        pytest.param({"lines": WALL}, 30, 1.5, 1.0, id="beyond-the-lines-the-nearest-edge-goes-on"),
        pytest.param({"lines": WALL, "slope": 10}, 0, 1.5, 1.0, id="lines-hold-on-a-slope"),
        pytest.param({"lines": WALL, "slope": 10}, 0, 10, -0.7, id="the-slope-goes-on-beyond"),
        pytest.param({"lines": [{"points": [[0, 0], [10, 0]], "height": 2}], "points": [{"x": 5, "z": 10, "height": 0}]}, 5, 5, 1.0, id="a-line-and-a-point"),
        pytest.param({"form": "linear", "points": [{"x": x, "z": z, "height": 0} for x, z in [(-10, -10), (10, -10), (10, 10), (-10, 10)]] + [{"x": 0, "z": 0, "height": 2}]},
                     -5, 0, 1.0, id="linear-points-straight-between"),
    ],
)
def test_height_lines_and_linear_terrain(terrain: dict[str, Any], x: float, z: float, height: float) -> None:
    """Height lines hold the ground at their height along them; between what is known it runs straight, beyond it keeps the outer edge."""
    scene = SiteScene.model_validate({"terrain": terrain})

    assert ground_height(scene, x, z) == pytest.approx(height, abs=1e-6)


def test_a_height_line_needs_two_points() -> None:
    """A line of one point is no line."""
    assert not _valid({"terrain": {"lines": [{"points": [[0, 0]], "height": 1}]}})
    assert _valid({"terrain": {"lines": [{"points": [[0, 0], [1, 0]], "height": 1}]}})


@pytest.mark.parametrize(
    ("building", "storeys"),
    [
        pytest.param({}, [2.8, 2.8], id="floors-times-floor-height"),
        pytest.param({"floors": 3, "wall_height": 9.3}, [3.0, 3.0, 3.0], id="wall-height-spread-over-the-floors"),
        pytest.param({"floors": 2, "floor_heights": [3.2, 2.5], "wall_height": 9}, [3.2, 2.5], id="floor-heights-come-first"),
    ],
)
def test_building_storeys(building: dict[str, Any], storeys: list[float]) -> None:
    """A building's floors: all alike, spread over a wall height, or each its own."""
    scene = SiteScene.model_validate({"objects": [{"id": "h", "kind": "building", **building}]})

    assert scene.objects[0].storeys() == pytest.approx(storeys)


@pytest.mark.parametrize(
    "building",
    [
        pytest.param({"floors": 2, "floor_heights": [3.0]}, id="fewer-heights-than-floors"),
        pytest.param({"floors": 3, "wall_height": 4}, id="walls-too-low-for-the-floors"),
    ],
)
def test_building_heights_must_fit(building: dict[str, Any]) -> None:
    """Heights that do not fit the floors are refused."""
    assert not _valid({"objects": [{"id": "h", "kind": "building", **building}]})


def test_rack_stack() -> None:
    """Racks hold one module by default, up to four one above the other."""
    array = {"surface": "roof_top", "tilt": 15}
    scene = SiteScene.model_validate({"objects": [{"id": "h", "kind": "building", "roof": {"shape": "flat"}, "pv": [array, {**array, "stack": 2}]}]})

    assert [a.stack for a in scene.objects[0].pv] == [1, 2]
    assert not _valid({"objects": [{"id": "h", "kind": "building", "roof": {"shape": "flat"}, "pv": [{**array, "stack": 5}]}]})


def test_scene_view() -> None:
    """A scene may keep the view it opens with; without one it opens from the front left."""
    assert SiteScene.model_validate({}).view is None
    assert SiteScene.model_validate({"view": {"azimuth": 135, "tilt": 1.1, "zoom": 1.6}}).view.azimuth == 135
    assert not _valid({"view": {"azimuth": 400}})
    # Views kept before the place was part of them still load
    placed = SiteScene.model_validate({"view": {"zoom": 3, "x": 4.5, "z": -2}}).view
    assert (placed.x, placed.z) == (4.5, -2) and SiteScene.model_validate({"view": {"zoom": 3}}).view.x is None


def test_rooms_run_the_same_way_round() -> None:
    """A room given the other way round is turned, so neighbours share their walls whoever wrote the plan."""
    corners = [[0, 0], [2, 0], [2, 3], [0, 3]]
    houses = [
        SiteScene.model_validate({"objects": [{"id": "h", "kind": "building", "x": 0, "z": 0, "plans": [{"rooms": [{"id": "a", "points": points}]}]}]})
        for points in (corners, corners[::-1])
    ]

    turns = [sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(room, [*room[1:], room[0]], strict=True)) for room in (h.objects[0].plans[0].rooms[0].points for h in houses)]

    assert turns == [12, 12]


def _stairs(**values: Any) -> dict[str, Any]:
    """A house with stairs on its ground floor, as given."""
    return {"objects": [{"id": "h", "kind": "building", "plans": [{"stairs": [{"corners": [[0, 0], [1, 4.2]], **values}]}]}]}


@pytest.mark.parametrize(
    "corners",
    [
        pytest.param([[-1, -2], [1, 2.2]], id="in-order"),
        pytest.param([[1, 2.2], [-1, -2]], id="the-far-one-first"),
        pytest.param([[1, -2], [-1, 2.2]], id="the-other-two"),
    ],
)
def test_corners_of_stairs_in_any_order(corners: list[list[float]]) -> None:
    """Two opposite corners tell a rectangle whichever they are: kept is the lower one first."""
    stairs = SiteScene.model_validate(_stairs(corners=corners)).objects[0].plans[0].stairs

    assert [entry.corners for entry in stairs] == [[(-1, -2), (1, 2.2)]]


@pytest.mark.parametrize(
    ("values", "valid"),
    [
        pytest.param({}, True, id="straight"),
        pytest.param({"form": "half", "bend": "landing", "up": "left", "turns": "left", "flight": 0.9, "risers": 17}, True, id="all-told"),
        pytest.param({"form": "spiral", "corners": [[0, 0], [1.9, 1.9]]}, True, id="spiral"),
        pytest.param({"corners": [[0, 0], [0.4, 4.2]]}, False, id="too-narrow"),
        pytest.param({"corners": [[0, 0], [1, 21]]}, False, id="too-long"),
        pytest.param({"corners": [[0, 0]]}, False, id="one-corner"),
        pytest.param({"corners": [[0, 0], [1, 2], [2, 4]]}, False, id="three-corners"),
        pytest.param({"up": "top"}, False, id="up-to-nowhere"),
        pytest.param({"form": "ramp"}, False, id="unknown-form"),
        pytest.param({"flight": 0.4}, False, id="flight-too-narrow"),
        pytest.param({"risers": 1}, False, id="one-riser"),
        pytest.param({"steps": 16}, False, id="unknown-field"),
    ],
)
def test_stairs_as_given(values: dict[str, Any], valid: bool) -> None:
    """Stairs of any form are taken, what makes none is refused."""
    assert _valid(_stairs(**values)) is valid


def test_stairs_stay_where_no_floor_is_above() -> None:
    """A house made lower keeps them, so it can be saved and made higher again; a plan without stairs has an empty list."""
    house = {"id": "h", "kind": "building", "floors": 1, "plans": [{"floor": 0}, {"floor": 3, "stairs": [{"corners": [[0, 0], [1, 4]]}]}]}
    plans = SiteScene.model_validate({"objects": [house]}).objects[0].plans

    assert [len(plan.stairs) for plan in plans] == [0, 1]


@pytest.mark.parametrize(
    "points",
    [
        pytest.param([[0, 0], [2, 0], [2, 3], [0, 3], [0, 0]], id="closed-by-the-first"),
        pytest.param([[0, 0], [2, 0], [2, 0], [2, 3], [0, 3]], id="twice-on-the-way"),
        pytest.param([[0, 0], [0, 0], [2, 0], [2, 3], [2, 3], [2, 3], [0, 3], [0, 0]], id="several-times"),
        pytest.param([[0, 0], [2, 0], [2, 3], [0, 3], [0.003, 0.003]], id="nearer-than-the-page-keeps"),
        pytest.param([[0, 0], [0, 3], [2, 3], [2, 0], [0, 0]], id="the-other-way-round"),
    ],
)
def test_each_corner_of_a_room_once(points: list[list[float]]) -> None:
    """A corner given again would be a wall of no length, and the page would measure the room wrongly."""
    house = SiteScene.model_validate({"objects": [{"id": "h", "kind": "building", "plans": [{"rooms": [{"id": "a", "points": points}]}]}]}).objects[0]

    assert sorted(house.plans[0].rooms[0].points) == [(0, 0), (0, 3), (2, 0), (2, 3)]


def test_rooms_left_behind_are_told_not_refused(tmp_path: Path) -> None:
    """A house one metre wider than its rooms: the check, the scene read and one taken back say so. What is stored stays a plain scene that can be checked and saved again."""
    client = _site_client(tmp_path)
    rooms = [{"id": "hall", "points": [[-5, -4], [0, -4], [0, 4], [-5, 4]]}, {"id": "kitchen", "points": [[0, -4], [5, -4], [5, 4], [0, 4]]}]
    house = {"id": "h", "kind": "building", "width": 11, "plans": [{"rooms": rooms}]}

    checked = client.post("/api/v1/scene/check", json={"objects": [house]}).json()
    stored = client.put("/api/v1/scene", json={"objects": [house]}).json()
    again = client.post("/api/v1/scene/check", json=stored).json()
    read = client.get("/api/v1/scene").json()
    client.put("/api/v1/scene", json={"objects": [house | {"width": 10}]})
    right = client.get("/api/v1/scene").json()
    undone = client.post("/api/v1/scene/undo").json()

    assert checked["errors"] == again["errors"] == []
    assert [(hint["kind"], hint["loc"], hint["area_m2"]) for hint in checked["hints"]] == [("open", ["objects", 0, "building", "plans", 0], 8.0)]
    assert again["hints"] == read["hints"] == undone["hints"] == checked["hints"]
    assert right["hints"] == []
    assert "hints" not in stored


def test_shading_key_ignores_windows() -> None:
    """Windows, doors and rooms: changing them leaves the modules' shading as computed."""
    house = {"id": "h", "kind": "building", "x": 0, "z": 0}
    plain, changed = (
        SiteScene.model_validate({"objects": [house | extra]}) for extra in ({}, {
            "openings": [{"shape": "round"}], "windows": "none", "blank": ["left"], "plans": [{"rooms": [{"id": "a", "points": [[0, 0], [2, 0], [2, 2]]}], "stairs": [{"corners": [[0, 0], [1, 4]]}]}],
        })
    )

    assert shading_key(plain, None) == shading_key(changed, None)


def test_shading_key_ignores_view_and_labels() -> None:
    """The view a scene opens with, a bound entity and an energy line's route leave the shading as it was."""
    base = {"objects": [{"id": "b", "kind": "battery"}]}
    changed = {"view": {"azimuth": 90}, "objects": [{"id": "b", "kind": "battery", "entity": "sensor.x", "route": [[1, 2]], "port": [1, 0], "entry": [0, 1]}]}

    assert shading_key(SiteScene.model_validate(base), None) == shading_key(SiteScene.model_validate(changed), None)


def test_usage_profile_by_month_and_hour() -> None:
    """Measured consumption becomes kWh per hour of an average day in each month (local time); months without data stay empty."""
    rows = [
        {"start": "2026-01-15T07:00:00+00:00", "actual_load_w": 1000, "planned_price": 0.30},
        {"start": "2026-01-16T07:15:00+00:00", "actual_load_w": 3000, "planned_price": 0.34},
        {"start": "2026-01-16T08:00:00+00:00", "actual_load_w": None},
    ]
    result = usage_profile(rows, ZoneInfo("Europe/Berlin"))

    assert result["import_eur"] == pytest.approx(0.32)
    # 07:00 UTC is 08:00 in Berlin in January; the month lacks other hours, so it counts as missing
    assert result["load_kwh"][0] is None
    assert all(month is None for month in result["load_kwh"])


def test_usage_profile_full_month() -> None:
    """A month with every hour measured gives its 24 values."""
    rows = [{"start": f"2026-03-10T{hour:02d}:00:00+00:00", "actual_load_w": 500} for hour in range(24)]

    assert usage_profile(rows, ZoneInfo("UTC"))["load_kwh"][2] == [0.5] * 24


def test_flat_roof_parapet() -> None:
    """A flat roof's parapet defaults to the low edge it always had."""
    roof = SiteScene.model_validate({"objects": [{"id": "h", "kind": "building", "roof": {"shape": "flat"}}]}).objects[0].roof

    assert (roof.parapet, roof.parapet_thickness) == (0.3, 0.1)


def test_free_terrain_is_smooth_and_carries_the_areas() -> None:
    """A hill between level corners: the ground meets every point, rises smoothly towards the hill, and an area lies on it as the ground does."""
    corners = [[-10, -10, 0.0], [10, -10, 0.0], [10, 10, 0.0], [-10, 10, 0.0]]
    scene = SiteScene.model_validate({
        "terrain": {"points": [{"x": x, "z": z, "height": h} for x, z, h in [*corners, [0, 0, 2.0]]]},
        "objects": [{"id": "bed", "kind": "path", "x": 4, "z": 0, "width": 2, "depth": 2, "material": "bed", "height": 0.3}],
    })
    ground = Ground(scene)

    assert [ground.height(x, z) for x, z, _ in corners] == pytest.approx([0.0] * 4, abs=1e-6)
    assert ground.height(0, 0) == pytest.approx(2.0)
    assert 0 < ground.height(-6, 0) < ground.height(-3, 0) < 2
    # The raised bed follows the hill's flank: 0.3 above the free ground at each of its places
    free = SiteScene.model_validate({"terrain": scene.terrain.model_dump()})
    assert ground.height(4.5, 0.5) == pytest.approx(ground_height(free, 4.5, 0.5) + 0.3)
    assert not _valid({"terrain": {"points": [{"x": 1, "z": 1, "height": 0}, {"x": 1.01, "z": 1, "height": 2}]}})


def test_albedo_by_the_cover() -> None:
    """Light sand throws back more light than a meadow; snow most of all."""
    scene = SiteScene.model_validate(TERRACED)

    assert albedo(scene, -11.8, 1.5) > albedo(scene, 0, 8)
    assert albedo(scene, 0, 8, snow=True) == 0.8


def test_orientation_of_the_arrays_against_solcast(tmp_path: Path) -> None:
    """North at 315: the front slope faces 135 (south-east) as at Solcast; the back slope has no plane known there."""
    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)

    found = {o["surface"]: o for o in client.get("/api/v1/scene").json()["orientations"]}

    assert found["roof_front"] == {"object": "house", "wing": None, "index": 0, "surface": "roof_front", "plane": "solcast:se-ref", "azimuth": 135.0, "tilt": 10.0, "deviation": {"azimuth": 0.0, "tilt": 0.0}}
    assert found["roof_back"]["azimuth"] == 315.0
    assert found["roof_back"]["tilt"] == 20.0
    assert found["roof_back"]["deviation"] is None


@pytest.mark.parametrize(
    ("change", "where"),
    [
        pytest.param({"kind": "pool"}, ["objects", 1], id="unknown-kind"),
        pytest.param({"colour": "#ffffff"}, ["objects", 1, "grid", "colour"], id="misspelt-setting"),
        pytest.param({"width": 0}, ["objects", 1, "grid", "width"], id="no-width"),
        pytest.param({"id": ""}, ["objects", 1, "grid", "id"], id="no-id"),
    ],
)
def test_check_tells_what_is_wrong_where(tmp_path: Path, change: dict[str, object], where: list[object]) -> None:
    """Unknown kinds, misspelt settings and impossible values come back with their place, nothing is kept."""
    body = {**SITE, "objects": [SITE["objects"][0], {**SITE["objects"][1], **change}]}
    client = _site_client(tmp_path)

    errors = client.post("/api/v1/scene/check", json=body).json()["errors"]

    assert errors and errors[0]["loc"][: len(where)] == where
    assert client.get("/api/v1/scene").json()["site"] is None


@pytest.mark.parametrize(
    ("obj", "valid"),
    [
        pytest.param({"kind": "building", "roof": {"shape": "gable"}, "pv": [{"surface": "roof_left"}]}, False, id="gable-has-no-left-slope"),
        pytest.param({"kind": "building", "roof": {"shape": "gable", "ridge": "depth"}, "pv": [{"surface": "roof_left"}]}, True, id="ridge-along-depth"),
        pytest.param({"kind": "building", "roof": {"shape": "flat"}, "pv": [{"surface": "roof_top", "tilt": 15}]}, True, id="flat-roof-racks"),
        pytest.param(
            {"kind": "building", "roof": {"shape": "shed"}, "pv": [{"surface": "roof_front", "tilt": 10, "facing": 180, "offset_up": 1.2, "row_spacing": 2.3}]},
            True, id="rack-rows-at-a-set-distance",
        ),
        pytest.param({"kind": "building", "roof": {"shape": "flat"}, "pv": [{"surface": "roof_top", "tilt": 15, "row_spacing": 0.1}]}, False, id="rack-rows-too-close"),
        pytest.param({"kind": "carport", "pv": [{"surface": "roof_back"}]}, False, id="carport-one-slope"),
        pytest.param({"kind": "fence", "style": "pv", "pv": [{"surface": "facade_front", "module": {"bifacial": True}}]}, True, id="pv-fence"),
        pytest.param({"kind": "building", "pv": [{"surface": "roof_front", "offset_up": -0.4}]}, True, id="past-the-eave"),
        pytest.param({"kind": "building", "pv": [{"surface": "roof_front", "module": {"power_wp": 300, "current_a": 9.3}}]}, True, id="module-with-its-current"),
        pytest.param({"kind": "building", "pv": [{"surface": "roof_front", "module": {"current_a": 0}}]}, False, id="module-current-must-be-positive"),
        pytest.param({"kind": "fence", "pv": [{"surface": "roof_top"}]}, False, id="fence-has-no-roof"),
        pytest.param({"kind": "building", "pv": [{"surface": "roof_front", "strings": [{"string": "inv:1", "count": 10}, {"string": "inv:2"}]}]}, True, id="split-strings"),
        pytest.param({"kind": "building", "wings": [{"roof": {"ridge": "depth"}, "pv": [{"surface": "roof_left"}]}]}, True, id="wing-slope"),
        pytest.param({"kind": "building", "wings": [{"pv": [{"surface": "facade_back"}]}]}, False, id="wing-back-is-built-on"),
        pytest.param({"kind": "building", "roof_parts": [{"type": "dormer", "surface": "roof_back"}]}, True, id="dormer"),
        pytest.param({"kind": "building", "roof_parts": [{"type": "dormer", "surface": "roof_left"}]}, False, id="dormer-on-missing-slope"),
        pytest.param({"kind": "building", "roof": {"shape": "flat"}, "roof_parts": [{"type": "dormer", "surface": "roof_top"}]}, False, id="dormer-on-flat-roof"),
        pytest.param({"kind": "building", "roof": {"shape": "flat"}, "roof_parts": [{"type": "skylight", "surface": "roof_top"}]}, True, id="skylight-on-flat-roof"),
        pytest.param({"kind": "building", "openings": [{"facade": "left", "type": "french_door"}]}, True, id="opening"),
        pytest.param({"kind": "building", "plans": [{"floor": 0, "rooms": [{"id": "hall", "points": [[-5, -4], [0, -4], [0, 4], [-5, 4]]}, {"id": "kitchen", "points": [[0, -4], [5, -4], [5, 4], [0, 4]]}], "doors": [{"at": [0, 1], "type": "open"}]}]}, True, id="floor-plan"),
        pytest.param({"kind": "building", "plans": [{"floor": 0, "rooms": [{"id": "hall", "points": [[-5, -4], [0, -4], [0, 4], [-5, 4]]}, {"id": "hall", "points": [[0, -4], [5, -4], [5, 4], [0, 4]]}]}]}, False, id="two-rooms-one-id"),
        pytest.param({"kind": "building", "plans": [{"floor": 1}, {"floor": 1}]}, False, id="two-plans-of-a-floor"),
        pytest.param({"kind": "building", "plans": [{"rooms": [{"id": "x", "points": [[0, 0], [2, 2], [2, 0], [0, 2]]}]}]}, False, id="room-crossing-itself"),
        pytest.param({"kind": "building", "plans": [{"rooms": [{"id": "x", "points": [[0, 0], [2, 0], [4, 0]]}]}]}, False, id="room-without-area"),
        pytest.param({"kind": "building", "plans": [{"rooms": [{"id": "x", "points": [[0, 0], [2, 0], [2, 0], [0, 0]]}]}]}, False, id="room-of-two-corners-given-twice"),
        pytest.param({"kind": "building", "openings": [{"facade": "top"}]}, False, id="opening-not-on-a-facade"),
        pytest.param({"kind": "building", "openings": [{"shape": "arch", "columns": 2, "rows": 2}]}, True, id="opening-arch"),
        pytest.param({"kind": "building", "openings": [{"shape": "gable", "height": 1.5, "rise": 1.5}]}, True, id="opening-triangle"),
        pytest.param({"kind": "building", "openings": [{"shape": "polygon", "points": [[0, 0], [1, 0], [0.7, 1], [0, 0.6]]}]}, True, id="opening-own-outline"),
        pytest.param({"kind": "building", "openings": [{"shape": "polygon", "points": [[0, 0], [1, 0], [0.5, 1], [0, 0]]}]}, True, id="opening-closed-by-its-first-corner"),
        pytest.param({"kind": "building", "openings": [{"shape": "polygon", "points": [[0, 0], [1, 0]]}]}, False, id="opening-of-two-corners"),
        pytest.param({"kind": "building", "openings": [{"shape": "polygon", "points": [[0, 0], [1, 0], [0, 0]]}]}, False, id="opening-of-two-corners-closed"),
        pytest.param({"kind": "building", "openings": [{"shape": "polygon", "points": [[0, 0], [1, 0], [0.5, 0]]}]}, False, id="opening-without-area"),
        pytest.param({"kind": "building", "openings": [{"shape": "polygon", "points": [[0, 0], [1.2, 0], [0, 1]]}]}, False, id="opening-corner-outside-its-size"),
        pytest.param({"kind": "building", "openings": [{"shape": "polygon", "points": [[0, 0], [1, 1], [1, 0], [0, 1]]}]}, False, id="opening-crossing-itself"),
        pytest.param({"kind": "building", "wings": [{"openings": [{"facade": "front", "shape": "round"}]}]}, True, id="wing-window"),
        pytest.param({"kind": "building", "wings": [{"openings": [{"facade": "back"}]}]}, False, id="wing-window-in-its-back"),
        pytest.param({"kind": "street", "sidewalks": "both", "markings": "solid"}, True, id="street"),
        pytest.param({"kind": "inverter", "device": "inv", "mount": 1.2}, True, id="inverter"),
        pytest.param({"kind": "inverter", "pv": [{"surface": "roof_top"}]}, False, id="inverter-has-no-pv"),
        pytest.param({"kind": "battery", "route": [[2, 3], [2, -4]]}, True, id="line-through-points"),
        pytest.param({"kind": "battery", "route": [[2, 3, 1]]}, False, id="line-point-has-two-values"),
        pytest.param({"kind": "building", "port": [3, -4.25]}, True, id="connection-point"),
        pytest.param({"kind": "building", "port": [3]}, False, id="connection-point-has-two-values"),
        pytest.param({"kind": "wallbox", "entry": [2, -4]}, True, id="line-end-at-target"),
        pytest.param({"kind": "stairs", "form": "ramp", "rise": 0.8, "material": "wood", "railing": "both"}, True, id="ramp"),
        pytest.param({"kind": "stairs", "width": 0.1}, False, id="stairs-too-narrow"),
        pytest.param({"kind": "path", "shape": "ellipse", "material": "water"}, True, id="pond"),
        pytest.param({"kind": "path", "width": 1.2, "points": [[0, 0], [2, 3], [2, 8]]}, True, id="winding-path"),
        pytest.param({"kind": "path", "points": [[0, 0]]}, False, id="path-of-one-point"),
        pytest.param({"kind": "path", "shape": "polygon", "points": [[0, 0], [4, 0], [4, 3]], "height": 0.8, "edge": "embankment"}, True, id="raised-polygon"),
        pytest.param({"kind": "path", "shape": "polygon", "points": [[0, 0], [4, 0]]}, False, id="polygon-of-two-corners"),
    ],
)
def test_pv_only_on_surfaces_the_object_has(obj: dict[str, object], valid: bool) -> None:
    """PV and roof parts go on slopes the roof has, the top of a flat roof, facades and fence sides."""
    scene = {"objects": [{"id": "a", **obj}]}

    assert _valid(scene) == valid


def _valid(scene: dict[str, object]) -> bool:
    try:
        SiteScene.model_validate(scene)
    except ValidationError:
        return False
    return True


def test_ids_are_unique() -> None:
    """Two objects with one id would make bindings and labels ambiguous."""
    assert not _valid({"objects": [{"id": "a", "kind": "grid"}, {"id": "a", "kind": "tree"}]})


@pytest.mark.parametrize(
    ("surface", "rotation", "racks", "azimuth", "tilt"),
    [
        pytest.param("roof_front", 0, {}, 135.0, 10.0, id="front"),
        pytest.param("roof_back", 0, {}, 315.0, 20.0, id="back"),
        pytest.param("roof_front", 90, {}, 225.0, 10.0, id="turned-quarter"),
        pytest.param("facade_left", 0, {}, 225.0, 90.0, id="facade"),
        # On racks the modules face their own way, whatever the slope under them
        pytest.param("roof_front", 0, {"tilt": 15, "facing": 180}, 315.0, 15.0, id="racks-on-a-slope"),
        pytest.param("roof_back", 90, {"tilt": 30, "facing": 0}, 225.0, 30.0, id="racks-turned"),
    ],
)
def test_surface_orientation(surface: str, rotation: float, racks: dict[str, float], azimuth: float, tilt: float) -> None:
    """Compass direction of a surface: the scene's north, the object's turn and the side, or the racks on it."""
    building = {
        "id": "h", "kind": "building", "rotation": rotation, "roof": {"shape": "gable", "pitch_front": 10, "pitch_back": 20},
        "pv": [{"surface": surface, **racks}],
    }
    scene = SiteScene.model_validate({"north": 315, "objects": [building]})

    assert surface_orientation(scene, scene.objects[0], scene.objects[0].pv[0]) == (azimuth, tilt)


@pytest.mark.parametrize(
    ("array", "azimuth", "tilt"),
    [
        pytest.param({"surface": "facade_front"}, 180.0, 90.0, id="flush"),
        pytest.param({"surface": "facade_front", "tilt": 20}, 180.0, 20.0, id="front-sloping-down"),
        pytest.param({"surface": "facade_back", "tilt": 20}, 0.0, 20.0, id="back-sloping-down"),
        pytest.param({"surface": "facade_front", "tilt": 20, "rising": True}, 0.0, 20.0, id="front-rising"),
        pytest.param({"surface": "facade_back", "tilt": 20, "rising": True}, 180.0, 20.0, id="back-rising"),
    ],
)
def test_canopy_on_a_fence(array: dict[str, object], azimuth: float, tilt: float) -> None:
    """Modules tilted on a fence stick out from their side and face outwards, or back over the fence when rising."""
    scene = SiteScene.model_validate({"north": 0, "objects": [{"id": "f", "kind": "fence", "pv": [array]}]})

    assert surface_orientation(scene, scene.objects[0], scene.objects[0].pv[0]) == (azimuth, tilt)


@pytest.mark.parametrize(
    ("array", "azimuth", "tilt"),
    [
        pytest.param({"surface": "facade_back"}, 136.0, 90.0, id="flush-on-the-wall"),
        pytest.param({"surface": "facade_back", "tilt": 45}, 136.0, 45.0, id="hanging-from-the-eave"),
        pytest.param({"surface": "facade_back", "tilt": 45, "rising": True}, 316.0, 45.0, id="rising-away-from-the-wall"),
    ],
)
def test_canopy_on_a_facade(array: dict[str, object], azimuth: float, tilt: float) -> None:
    """Modules tilted on a house's facade stick out like a canopy, as on a fence: facing out from the wall, or back over it when rising."""
    building = {"id": "h", "kind": "building", "roof": {"shape": "shed", "pitch_front": 5}, "pv": [array]}
    scene = SiteScene.model_validate({"north": 136, "objects": [building]})

    assert surface_orientation(scene, scene.objects[0], scene.objects[0].pv[0]) == (azimuth, tilt)


@pytest.mark.parametrize(
    ("side", "surface", "azimuth", "tilt"),
    [
        pytest.param("right", "roof_left", 135.0, 35.0, id="right-wing-left-slope"),
        pytest.param("right", "facade_front", 45.0, 90.0, id="right-wing-front"),
        pytest.param("back", "roof_right", 225.0, 35.0, id="back-wing-right-slope"),
        pytest.param("left", "facade_front", 225.0, 90.0, id="left-wing-front"),
    ],
)
def test_wing_orientation(side: str, surface: str, azimuth: float, tilt: float) -> None:
    """A wing faces away from the side it is built onto; its slopes turn with it."""
    building = {"id": "h", "kind": "building", "wings": [{"side": side, "pv": [{"surface": surface}]}]}
    scene = SiteScene.model_validate({"north": 315, "objects": [building]})
    wing = scene.objects[0].wings[0]

    assert surface_orientation(scene, scene.objects[0], wing.pv[0], wing) == (azimuth, tilt)


def test_scene_of_the_first_prototype_is_taken_over() -> None:
    """Scenes saved by the first prototype (props and bind per object) load in today's form."""
    old = {
        "north": 315, "width": 30, "depth": 24,
        "objects": [
            {
                "id": "h", "kind": "building", "name": "Haus", "x": -5, "z": -1, "width": 11, "depth": 9, "rotation": 0,
                "props": {"floors": 2, "roof": "gable", "pitch_a": 10, "pitch_b": 20, "hub": True}, "bind": {"planes": {"a": "p1", "b": "p2"}},
            },
            {"id": "b", "kind": "battery", "x": 1, "z": -3, "width": 0.8, "depth": 0.5, "rotation": 0, "props": {}, "bind": {"device": "inv"}},
        ],
    }

    scene = SiteScene.model_validate(old)

    house, battery = scene.objects
    assert (house.roof.pitch_front, house.roof.pitch_back, house.hub) == (10, 20, True)
    assert [(a.surface, a.plane) for a in house.pv] == [("roof_front", "p1"), ("roof_back", "p2")]
    assert battery.device == "inv"


SHADING = {
    "key": "to-be-set",
    "computed": "2026-12-10T12:00:00+01:00",
    "cells": [[2, 13], [3, 18], [5, 22]],
    "arrays": [
        {
            "object": "house", "wing": None, "index": 0, "plane": "solcast:se-ref", "modules": 2,
            "leaf_on": [[40, 100, 100], [0, 100, -1]], "leaf_off": [[80, 100, 100], [60, 100, -1]], "lost": [12, 30],
            "kwp": 0.85, "yield_kwh": 760.0, "unshaded_kwh": 850.0,
        },
        {
            "object": "house", "wing": None, "index": 1, "plane": None, "modules": 1, "planned": True,
            "leaf_on": [[100, 100, 100]], "leaf_off": [[100, 100, 100]], "lost": [0], "kwp": 0.425, "yield_kwh": 400.0, "unshaded_kwh": 400.0,
        },
    ],
    "specific_yield": 1000.0,
    "strings": [
        {
            "string": "inv:1", "plane": "solcast:se-ref", "modules": 2, "optimizers": 0,
            "lost_light": 9, "lost_wired": 21, "lost_series": 21, "lost_optimized": 11, "kwp": 0.85, "yield_kwh": 760.0,
            "leaf_on": [35, 100, 100], "leaf_off": [70, 100, 100],
        },
    ],
}


def test_a_pv_array_can_be_someone_elses() -> None:
    """A neighbour's modules are kept in the scene, marked as not part of the own plant."""
    scene = SiteScene.model_validate({"objects": [{"id": "end", "kind": "building", "pv": [{"surface": "roof_front", "foreign": True}, {"surface": "roof_back"}]}]})

    assert [array.foreign for array in scene.objects[0].pv] == [True, False]


def test_a_string_keeps_its_yield() -> None:
    """A string's kWp and yield are kept with the shading, also when it spans several arrays."""
    from sunflow.config.shading import SiteShading

    string = SiteShading.model_validate(SHADING).strings[0]

    assert (string.kwp, string.yield_kwh) == (0.85, 760.0)


@pytest.mark.parametrize(
    "given",
    [
        pytest.param({}, id="computed-before-strings-had-months"),
        pytest.param({"monthly_kwh": [60.0] * 12}, id="installed"),
        pytest.param({"monthly_kwh": [60.0] * 12, "monthly_planned_kwh": [20.0] * 12}, id="partly-planned"),
    ],
)
def test_a_string_keeps_its_months(given: dict[str, list[float]]) -> None:
    """The yield per month of a string is kept, with the part of planned arrays."""
    from sunflow.config.shading import SiteShading

    string = SiteShading.model_validate(SHADING | {"strings": [SHADING["strings"][0] | given]}).strings[0]

    assert (string.monthly_kwh, string.monthly_planned_kwh) == (given.get("monthly_kwh"), given.get("monthly_planned_kwh"))


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        pytest.param({}, 0.0, id="alike-modules"),
        pytest.param({"lost_mismatch": 10.6}, 10.6, id="different-module-types"),
    ],
)
def test_a_string_keeps_what_its_module_types_cost(given: dict[str, float], kept: float) -> None:
    """What modules of different types lose in one string is kept with it; shadings saved before have none."""
    from sunflow.config.shading import SiteShading

    shading = SiteShading.model_validate(SHADING | {"strings": [SHADING["strings"][0] | given]})

    assert shading.strings[0].lost_mismatch == kept


def test_shading_uses_the_cells_of_the_learned_correction() -> None:
    """The modelled shading and the correction learned by the sun's position share their cells, so they can be compared one by one."""
    from sunflow.config import shading
    from sunflow.planning import pv_sun

    assert (shading.ELEVATION_STEP, shading.AZIMUTH_STEP) == (pv_sun.ELEVATION_STEP, pv_sun.AZIMUTH_STEP)


def test_shading_is_kept_with_its_scene_and_goes_stale(tmp_path: Path) -> None:
    """The browser's shading is stored per property; a scene whose shapes change since makes it stale, a new colour does not."""
    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)
    key = client.get("/api/v1/scene").json()["shading_key"]

    assert client.put("/api/v1/scene/shading", json=SHADING | {"key": key}).json() == {"stale": False}
    loaded = client.get("/api/v1/scene").json()
    assert loaded["shading"]["arrays"][0]["lost"] == [12, 30]
    assert loaded["shading"]["key"] == loaded["shading_key"]

    repainted = SITE | {"objects": [SITE["objects"][0] | {"wall_color": "#ffffff", "name": "Wohnhaus"}, SITE["objects"][1]]}
    client.put("/api/v1/scene", json=repainted)
    assert client.get("/api/v1/scene/shading").json()["stale"] is False
    client.put("/api/v1/scene", json=SITE | {"north": 200.0})
    assert client.get("/api/v1/scene/shading").json()["stale"] is True
    # The check of an edited scene tells its key too, so the editor knows without saving
    assert client.post("/api/v1/scene/check", json=SITE).json()["shading_key"] == key


def test_shading_summary_and_light_of_a_plane(tmp_path: Path) -> None:
    """Per array the yearly loss per module and the mean light per sun cell; a plane's light at a place in the sky for later planning."""
    from sunflow.config.shading import SiteShading, plane_light, string_power

    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)
    assert client.get("/api/v1/scene/shading").json()["computed"] is None
    client.put("/api/v1/scene/shading", json=SHADING)

    summary = client.get("/api/v1/scene/shading").json()
    # What stands and what is only planned are summed apart: a plant can be tried before it is bought
    assert summary["yield_kwh"] == {"installed": 760, "planned": 400}
    assert [(entry["planned"], entry["kwp"], entry["yield_kwh"]) for entry in summary["arrays"]] == [(False, 0.85, 760.0), (True, 0.425, 400.0)]
    array = summary["arrays"][0]
    assert (array["mean_lost_pct"], array["lost_pct"]) == (21.0, [12, 30])
    assert array["cells"][0] == {"elevation": 10, "azimuth": 130, "leaf_on": 0.2, "leaf_off": 0.7, "behind": False}
    # One module with the sun behind it: no direct light there, but no shade either
    assert array["cells"][2] == {"elevation": 25, "azimuth": 220, "leaf_on": 0.5, "leaf_off": 0.5, "behind": False}
    assert "leaf_on" in client.get("/api/v1/scene/shading", params={"modules": True}).json()["arrays"][0]

    shading = SiteShading.model_validate(SHADING)
    assert plane_light(shading, "solcast:se-ref", 12.0, 134.0, leaves=True) == pytest.approx(0.2)
    assert plane_light(shading, "solcast:se-ref", 12.0, 134.0, leaves=False) == pytest.approx(0.7)
    assert plane_light(shading, "solcast:se-ref", 60.0, 180.0, leaves=True) is None
    assert plane_light(shading, "solcast:other", 12.0, 134.0, leaves=True) is None
    # A string loses more than the light it misses; the summary tells how much and what optimizers would save
    assert client.get("/api/v1/scene/shading").json()["strings"] == [
        {
            "string": "inv:1", "plane": "solcast:se-ref", "modules": 2, "optimizers": 0,
            "lost_light": 9, "lost_wired": 21, "lost_series": 21, "lost_optimized": 11, "lost_mismatch": 0.0, "kwp": 0.85, "yield_kwh": 760.0,
            "monthly_kwh": None, "monthly_planned_kwh": None,
        }
    ]
    assert string_power(shading, "inv:1", 12.0, 134.0, leaves=True) == pytest.approx(0.35)
    assert string_power(shading, "inv:2", 12.0, 134.0, leaves=True) is None


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"modules": 3}, id="modules-without-rows"),
        pytest.param({"leaf_on": [[40, 100], [0, 100]]}, id="a-cell-missing"),
        pytest.param({"leaf_off": [[80, 100, 100], [60, 100, 140]]}, id="more-than-all-light"),
        pytest.param({"sky_lost": [10]}, id="sky-light-of-one-module-missing"),
        pytest.param({"sky_lost": [10, 120]}, id="more-than-all-sky-light"),
        pytest.param({"rear_lost": [10]}, id="rear-light-of-one-module-missing"),
        pytest.param({"rear_lost": [-1, 10]}, id="less-than-no-rear-light"),
    ],
)
def test_shading_must_fit_together(tmp_path: Path, change: dict[str, object]) -> None:
    """A shading with rows or cells missing is refused."""
    body = SHADING | {"arrays": [SHADING["arrays"][0] | change]}

    assert _site_client(tmp_path).put("/api/v1/scene/shading", json=body).status_code == 422


@pytest.mark.parametrize(
    ("given", "mean"),
    [
        # Computed before Sunflow reckoned the sky's light: nothing is known about it
        pytest.param({}, None, id="computed-before"),
        pytest.param({"sky_lost": [4, 11]}, 7.5, id="per-module"),
    ],
)
def test_shading_summary_tells_the_sky_light_lost(tmp_path: Path, given: dict[str, list[int]], mean: float | None) -> None:
    """What the scene keeps of the sky's light from each module is kept and summed up per array."""
    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)
    client.put("/api/v1/scene/shading", json=SHADING | {"arrays": [SHADING["arrays"][0] | given, *SHADING["arrays"][1:]]})

    array = client.get("/api/v1/scene/shading").json()["arrays"][0]

    assert (array["sky_lost_pct"], array["mean_sky_lost_pct"]) == (given.get("sky_lost"), mean)


@pytest.mark.parametrize(
    ("given", "mean"),
    [
        # One-sided modules, or computed before Sunflow reckoned the rear side
        pytest.param({}, None, id="none"),
        pytest.param({"rear_lost": [20, 35]}, 27.5, id="per-module"),
    ],
)
def test_shading_summary_tells_the_rear_light_lost(tmp_path: Path, given: dict[str, list[int]], mean: float | None) -> None:
    """What the scene keeps from the rear side of bifacial modules is kept and summed up per array."""
    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)
    client.put("/api/v1/scene/shading", json=SHADING | {"arrays": [SHADING["arrays"][0] | given, *SHADING["arrays"][1:]]})

    array = client.get("/api/v1/scene/shading").json()["arrays"][0]

    assert (array["rear_lost_pct"], array["mean_rear_lost_pct"]) == (given.get("rear_lost"), mean)


GARDEN = {"id": "garden", "name": "Garten", "width": 20.0, "depth": 20.0, "objects": [
    {"id": "shed", "kind": "building", "x": 0.0, "z": 0.0, "width": 4.0, "depth": 3.0, "pv": [{"surface": "roof_front", "plane": "solcast:shed"}]},
]}


@pytest.mark.parametrize(
    ("sites", "places"),
    [
        pytest.param([SITE | {"id": "home"}], {}, id="property-without-a-place-of-its-own"),
        pytest.param([SITE | {"id": "home"}, GARDEN | {"latitude": 47.5, "longitude": 11.1}], {"solcast:shed": (47.5, 11.1)}, id="garden-far-away"),
        # A plane on two properties with places of their own: the first one counts
        pytest.param(
            [SITE | {"id": "home", "latitude": 50.2, "longitude": 8.7}, GARDEN | {"latitude": 47.5, "longitude": 11.1}],
            {"solcast:se-ref": (50.2, 8.7), "solcast:nw-ref": (50.2, 8.7), "solcast:shed": (47.5, 11.1)},
            id="both-with-a-place",
        ),
    ],
)
def test_each_plane_sees_the_sun_from_its_property(sites: list[dict[str, object]], places: dict[str, tuple[float, float]]) -> None:
    """Learning and planning reckon the sun of a plane at the place of the property its arrays stand on, else at home."""
    from sunflow.config.site import SiteScene, plane_places

    found = plane_places([SiteScene.model_validate(site) for site in sites], (50.1, 8.6))

    assert found.planes == places
    assert found.of("solcast:other") == (50.1, 8.6)


PVCALC = {
    "inputs": {
        "mounting_system": {"fixed": {"slope": {"value": 39, "optimal": True}, "azimuth": {"value": 3, "optimal": True}}},
        "meteo_data": {"radiation_db": "PVGIS-SARAH3", "year_min": 2005, "year_max": 2023},
    },
    "outputs": {"totals": {"fixed": {"E_y": 1369.16}}, "monthly": {"fixed": [{"month": month, "E_m": 100.0 + month} for month in range(1, 13)]}},
}
HORIZON = {"outputs": {"horizon_profile": [{"A": -180.0, "H_hor": 1.1}, {"A": -90.0, "H_hor": 4.0}, {"A": 0.0, "H_hor": 2.5}, {"A": 180.0, "H_hor": 1.1}]}}


def _pvgis(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, object]]]:
    """PVGIS stood in by fixed answers; what it was asked is kept."""
    from sunflow import pvgis

    asked: list[tuple[str, dict[str, object]]] = []

    async def answer(session: object, tool: str, params: dict[str, object]) -> dict[str, object]:
        asked.append((tool, params))
        return HORIZON if tool == "printhorizon" else PVCALC

    monkeypatch.setattr(pvgis, "_get", answer)
    monkeypatch.setattr(pvgis, "PAUSE_S", 0)
    return asked


def test_climate_data_only_after_the_user_allowed_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """PVGIS is asked only once the user allowed it; an assistant editing the scene cannot allow it for them."""
    asked = _pvgis(monkeypatch)
    client = _site_client(tmp_path)

    assert client.post("/api/v1/scene/climate", json=SITE).status_code == 403
    assert asked == []
    assert client.get("/api/v1/scene").json()["pvgis"] is False
    # The scene itself carries no such switch: saving one with it is refused
    assert client.put("/api/v1/scene", json=SITE | {"pvgis": True}).status_code == 422


def test_climate_data_from_pvgis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Allowed, PVGIS gets the place rounded to a kilometre and each face's tilt and direction; yields and horizon are kept with the property."""
    asked = _pvgis(monkeypatch)
    client = _site_client(tmp_path)
    client.put("/api/v1/scene", json=SITE)
    assert client.put("/api/v1/scene/climate/consent", json={"allowed": True}).json() == {"pvgis": True}

    site = SITE | {"latitude": 50.123456, "longitude": 8.654321}
    climate = client.post("/api/v1/scene/climate", json=site).json()

    # North at 315: the front slope faces 135 (south-east, PVGIS -45), the back one 315 (north-west, 135)
    assert [tool for tool, _ in asked] == ["PVcalc", "PVcalc", "PVcalc", "printhorizon"]
    assert all((params["lat"], params["lon"]) == (50.12, 8.65) for _, params in asked)
    assert asked[0][1] | {"optimalangles": 1, "usehorizon": 0, "loss": 14} == asked[0][1]
    assert [(params["angle"], params["aspect"]) for _, params in asked[1:3]] == [(10, -45), (20, 135)]
    assert climate["optimal"] == {"tilt": 39, "azimuth": 183, "yield": 1369.2, "monthly": [101.0 + month for month in range(12)]}
    assert [(face["tilt"], face["azimuth"], face["yield"]) for face in climate["faces"]] == [(10, 135, 1369.2), (20, 315, 1369.2)]
    # The horizon around the compass from north, each direction once
    assert climate["horizon"] == [[0.0, 1.1], [90.0, 4.0], [180.0, 2.5]]
    assert (climate["latitude"], climate["longitude"]) == (50.12, 8.65)
    assert "European Union" in climate["source"]
    assert client.get("/api/v1/scene").json()["climate"]["optimal"]["yield"] == 1369.2

    client.put("/api/v1/scene/climate/consent", json={"allowed": False})
    assert client.post("/api/v1/scene/climate", json=site).status_code == 403


def test_bifacial_fence_asks_for_both_its_sides() -> None:
    """A bifacial fence's rear side looks the other way and gets its own yield."""
    from sunflow.pvgis import aspect, faces_of

    fence = {"id": "f", "kind": "fence", "style": "pv", "pv": [{"surface": "facade_front", "module": {"bifacial": True}}]}
    flat = {"id": "g", "kind": "garage", "pv": [{"surface": "roof_top"}]}
    scene = SiteScene.model_validate({"north": 0, "objects": [fence, flat]})

    assert faces_of(scene) == [(0, 180), (90, 0), (90, 180)]
    assert [aspect(azimuth) for azimuth in (180, 270, 90, 0)] == [0, 90, -90, -180]


def test_canopy_on_a_fence_asks_for_its_front_only() -> None:
    """The rear side of a canopy looks at the ground, for which PVGIS has no face."""
    from sunflow.pvgis import faces_of

    fence = {"id": "f", "kind": "fence", "pv": [{"surface": "facade_front", "tilt": 20, "module": {"bifacial": True}}]}

    assert faces_of(SiteScene.model_validate({"north": 0, "objects": [fence]})) == [(20, 180)]
