"""What goes where in the live view's house pictures."""

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app
from sunflow.config.models import ForecastPlane
from sunflow.config.store import ConfigStore
from sunflow.devices.discovery import Snapshot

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
            "id": "house", "kind": "building", "name": "Haus", "x": -5.0, "z": -1.0, "width": 11.0, "depth": 9.0, "rotation": 0.0,
            "props": {"floors": 2, "roof": "gable", "pitch_a": 10, "pitch_b": 20, "hub": True},
            "bind": {"planes": {"a": "solcast:se", "b": "solcast:nw"}},
        },
        {"id": "grid", "kind": "grid", "name": None, "x": 12.0, "z": 10.0, "width": 0.5, "depth": 0.35, "rotation": 0.0, "props": {}, "bind": {"grid": True}},
    ],
    "night_brightness": 0.7,
    "day_brightness": 0.9,
}


def _site_client(tmp_path: Path) -> TestClient:
    """With Home Assistant's location and a Solcast site sensor telling the plane's direction and tilt."""

    class Snapshots:
        async def get(self, fresh: bool = False) -> Snapshot:
            states = {"sensor.solcast_se": {"attributes": {"resource_id": "se-ref", "azimuth": -135, "tilt": 10}}}
            return Snapshot(entries=[], devices=[], entities=[], states=states, energy_prefs=None)

    async def command(name: str, **_: object) -> dict[str, float]:
        return {"latitude": 50.1, "longitude": 8.7}

    client = _client(tmp_path)
    app = client.app
    app.state.snapshots = Snapshots()
    app.state.ha = SimpleNamespace(command=command)
    store = app.state.store
    config = store.load()
    config.forecast_planes = [ForecastPlane(source="solcast", ref="se-ref", name="Süd-Ost", device_id="inv", strings=["inv:1"])]
    store.save(config)
    return client


def test_site_scene_brings_location_and_planes(tmp_path: Path) -> None:
    """The scene page gets the sun's place and each plane with its direction from Solcast; no site yet."""
    data = _site_client(tmp_path).get("/api/v1/scene").json()

    assert data["location"] == {"latitude": 50.1, "longitude": 8.7}
    assert data["planes"] == [
        {"key": "solcast:se-ref", "name": "Süd-Ost", "device_id": "inv", "strings": ["inv:1"], "azimuth": 135.0, "tilt": 10.0}
    ]
    assert data["site"] is None


def test_site_scene_is_kept_apart_from_the_display(tmp_path: Path) -> None:
    """The edited scene is stored; saving the display page does not drop it."""
    client = _site_client(tmp_path)

    assert client.put("/api/v1/scene", json=SITE).json() == SITE
    client.put("/api/v1/config/display", json={"weather_mobile": False})

    assert client.get("/api/v1/scene").json()["site"] == SITE


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"kind": "pool"}, id="unknown kind"),
        pytest.param({"width": 0}, id="no width"),
        pytest.param({"id": ""}, id="no id"),
    ],
)
def test_site_scene_refuses_broken_objects(tmp_path: Path, change: dict[str, object]) -> None:
    """Objects of unknown kinds, without size or id are refused."""
    body = {**SITE, "objects": [{**SITE["objects"][1], **change}]}

    assert _client(tmp_path).put("/api/v1/scene", json=body).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"night_brightness": 1.5}, id="night above full"),
        pytest.param({"day_brightness": 0.1}, id="day too dark"),
    ],
)
def test_site_scene_refuses_brightness_out_of_range(tmp_path: Path, change: dict[str, object]) -> None:
    """The brightness sliders' ranges hold on the server too."""
    body = {**SITE, **change}

    assert _client(tmp_path).put("/api/v1/scene", json=body).status_code == 422
