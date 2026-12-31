"""Tests for the pictures of building plans under the floor plans."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app
from sunflow.config import plan_pictures
from sunflow.config.store import ConfigStore

JPEG = b"\xff\xd8\xff\xe0 a photo of the plan"
PNG = b"\x89PNG\r\n\x1a\n a screenshot"
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 "
FLOOR = {"site": "main", "building": "Haus/1", "floor": 0}
FIT = {"points": [[0.1, 0.12], [0.9, 0.1], [0.92, 0.95], [-0.05, 0.9]]}
PICTURE = "/api/v1/site-picture"


@pytest.fixture(name="client")
def client_fixture(tmp_path: Path) -> TestClient:
    """The API on an empty data directory."""
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    return TestClient(app)


def _listed(client: TestClient, site: str = "main") -> list[dict[str, object]]:
    return client.get("/api/v1/site-pictures", params={"site": site}).json()


@pytest.mark.parametrize(
    ("content", "kind"),
    [pytest.param(JPEG, "image/jpeg", id="jpeg"), pytest.param(PNG, "image/png", id="png"), pytest.param(WEBP, "image/webp", id="webp")],
)
def test_a_picture_comes_back_as_it_was(client: TestClient, content: bytes, kind: str) -> None:
    """A picture is kept for its floor, comes back unchanged and as nothing but a picture, and is gone once deleted."""
    stored = client.put(PICTURE, params=FLOOR, content=content)
    back = client.get(PICTURE, params=FLOOR)

    assert stored.status_code == 200
    assert (back.content, back.headers["content-type"], back.headers["x-content-type-options"]) == (content, kind, "nosniff")
    assert back.headers["cache-control"] == "no-store"
    assert [(entry["building"], entry["floor"], entry["fit"]) for entry in _listed(client)] == [("Haus/1", 0, None)]

    assert client.delete(PICTURE, params=FLOOR).json() == {"removed": True}
    assert client.get(PICTURE, params=FLOOR).status_code == 404
    assert _listed(client) == []


def test_its_place_belongs_to_the_picture(client: TestClient) -> None:
    """Where the house's corners are is kept with the picture; another picture for the floor starts without."""
    client.put(PICTURE, params=FLOOR, content=JPEG)

    assert client.put(f"{PICTURE}/fit", params=FLOOR, json=FIT).json()["fit"] == FIT
    assert _listed(client)[0]["fit"] == FIT

    client.put(PICTURE, params=FLOOR, content=PNG)

    assert _listed(client)[0]["fit"] is None


def test_each_floor_and_building_has_its_own(client: TestClient) -> None:
    """Pictures of other floors, buildings and properties stay apart."""
    others = [FLOOR | {"floor": 1}, FLOOR | {"building": "garage"}, FLOOR | {"site": "garden"}]
    client.put(PICTURE, params=FLOOR, content=JPEG)
    for other in others:
        client.put(PICTURE, params=other, content=PNG)

    client.delete(PICTURE, params=FLOOR)

    assert [client.get(PICTURE, params=other).content for other in others] == [PNG] * 3
    assert len(_listed(client)) == 2


@pytest.mark.parametrize(
    ("content", "status"),
    [
        pytest.param(b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", 415, id="svg-can-hold-scripts"),
        pytest.param(b"%PDF-1.7", 415, id="pdf"),
        pytest.param(b"", 415, id="nothing"),
        pytest.param(JPEG + bytes(plan_pictures.MAX_BYTES), 413, id="too-large"),
    ],
)
def test_only_pictures_of_a_sensible_size(client: TestClient, content: bytes, status: int) -> None:
    """Anything a browser might run or that fills the disk is refused, and nothing is kept of it."""
    assert client.put(PICTURE, params=FLOOR, content=content).status_code == status
    assert _listed(client) == []


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"points": FIT["points"][:3]}, id="three-points"),
        pytest.param({"points": [[50, 0], *FIT["points"][1:]]}, id="far-outside-the-picture"),
        pytest.param({"points": [[None, 0], *FIT["points"][1:]]}, id="no-number"),
        pytest.param({"corners": ["house:back_left"] * 4}, id="something-else"),
    ],
)
def test_corners_must_make_sense(client: TestClient, change: dict[str, object]) -> None:
    """Four places in or around the picture, one for each corner of the house."""
    client.put(PICTURE, params=FLOOR, content=JPEG)

    assert client.put(f"{PICTURE}/fit", params=FLOOR, json=FIT | change).status_code == 422


def test_no_corners_without_a_picture(client: TestClient) -> None:
    """There is nothing to settle for a floor without a picture."""
    assert client.put(f"{PICTURE}/fit", params=FLOOR, json=FIT).status_code == 404


def test_not_without_end(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """With the most pictures kept a further one is refused, replacing one is not."""
    monkeypatch.setattr(plan_pictures, "MAX_PICTURES", 1)
    client.put(PICTURE, params=FLOOR, content=JPEG)

    assert client.put(PICTURE, params=FLOOR | {"floor": 1}, content=JPEG).status_code == 409
    assert client.put(PICTURE, params=FLOOR, content=PNG).status_code == 200


def test_pictures_go_with_what_they_belong_to(client: TestClient) -> None:
    """A picture stays while an earlier version of the scene still holds its building, and goes with the property."""
    house = {"id": "Haus/1", "kind": "building", "x": 0, "z": 0}
    client.put("/api/v1/scene", json={"objects": [house]})
    client.put(PICTURE, params=FLOOR, content=JPEG)

    client.put("/api/v1/scene", json={"objects": []})
    assert len(_listed(client)) == 1

    for north in range(25):
        client.put("/api/v1/scene", json={"objects": [], "north": north})
    assert _listed(client) == []

    client.put("/api/v1/scene", json={"objects": [house]})
    client.put(PICTURE, params=FLOOR, content=JPEG)
    client.delete("/api/v1/scene/main")
    assert _listed(client) == []


def test_a_basement_has_a_picture_of_its_own(client: TestClient) -> None:
    """The floor below the ground floor counts as -1, and there is none under it."""
    assert client.put(PICTURE, params=FLOOR | {"floor": -1}, content=JPEG).status_code == 200
    assert [entry["floor"] for entry in _listed(client)] == [-1]
    assert client.put(PICTURE, params=FLOOR | {"floor": -2}, content=JPEG).status_code == 422


def test_a_broken_record_harms_nothing_else(client: TestClient, tmp_path: Path) -> None:
    """A record cut off by a crash is left out; the other pictures stay."""
    client.put(PICTURE, params=FLOOR, content=JPEG)
    client.put(PICTURE, params=FLOOR | {"floor": 1}, content=PNG)
    broken = next(path for path in (tmp_path / plan_pictures.PICTURES_DIR).glob("*.json") if '"floor":0' in path.read_text())
    broken.write_text("{")

    assert [entry["floor"] for entry in _listed(client)] == [1]
    assert client.put(PICTURE, params=FLOOR, content=JPEG).status_code == 200
