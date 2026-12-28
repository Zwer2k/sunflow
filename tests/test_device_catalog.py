"""The device catalog: permission, key, limits and how data sheet values become Sunflow's own."""

import logging
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from sunflow import device_catalog
from sunflow.config.models import BatteryScenario
from sunflow.config.site import Module
from sunflow.device_catalog import CatalogError, battery_values, module_values
from tests.test_scene import _client

BASE = "https://catalog.example"
MODULE = {
    "id": "m1", "kind": "module", "manufacturer": "Jinko", "model": "JKM440N", "status": "ok", "datasheet_date": "2024-05",
    "class": {"pmax_w": 440, "imp_a": 13.4, "voc_v": 39.2},
    "fields": {"length_mm": 1762, "width_mm": 1134, "bifacial": True, "bifaciality_pct": 80, "cell": {"cut": "half"}, "appearance": {"cell_color": "black"},
               "temperature": {"pmax_pct_per_k": -0.29, "noct_c": 44, "nmot_c": None}, "warranty": {"degradation_first_year_pct": 1, "degradation_annual_pct": 0.4}},
    "links": {"url": "https://jinko.example/sheet.pdf"},
}
STORAGE = {
    "id": "s1", "kind": "storage", "manufacturer": "BYD", "model": "BYD HVS 10.2", "status": "review", "links": {},
    "values": {"usable_capacity_kwh": 9, "nominal_capacity_kwh": 10, "max_charge_power_w": 5000, "round_trip_efficiency_pct": 96, "warranty_cycles": 6000},
}


class Catalog:
    """Stands in for the network: answers by path and keeps what was asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str, str | None, dict[str, str]]] = []
        self.keys = iter(["key-1", "key-2", "key-3"])
        self.valid = {"key-1", "key-2", "key-3"}
        self.answers: dict[str, tuple[int, int, Any]] = {
            "/v1/modules/search": (200, 0, {"results": [{"id": "m1", "manufacturer": "Jinko", "model": "JKM440N", "pmax_w": 440, "status": "ok", "internal": 1}, {"id": 5}]}),
            "/v1/modules/m1": (200, 0, MODULE),
            "/v1/products/storage/s1": (200, 0, STORAGE),
        }

    async def send(self, method: str, url: str, key: str | None, params: dict[str, str]) -> tuple[int, int, Any]:
        path = url.removeprefix(BASE)
        self.asked.append((method, path, key, params))
        answers = {"/v1/installations": (200, 0, {"key": next(self.keys)} if method == "POST" else None)} if path == "/v1/installations" else self.answers
        refused = path != "/v1/installations" and key not in self.valid
        return (401, 0, {"title": "unknown key"}) if refused else answers.get(path, (404, 0, {"title": "unknown"}))


@pytest.fixture
def catalog(monkeypatch: pytest.MonkeyPatch) -> Catalog:
    """A catalog without a network."""
    fake = Catalog()
    monkeypatch.setattr(device_catalog, "_send", fake.send)
    return fake


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    """Sunflow with a catalog the user allowed."""
    client = _client(tmp_path)
    assert client.put("/api/v1/config/device-catalog", json={"enabled": True, "allowed": True, "url": f"{BASE}/"}).json()["url"] == BASE
    return client


@pytest.mark.parametrize(
    "settings",
    [
        pytest.param({}, id="nothing set"),
        pytest.param({"allowed": True, "url": BASE}, id="switched off"),
        pytest.param({"enabled": True, "url": BASE}, id="not allowed"),
        pytest.param({"enabled": True, "allowed": True}, id="no address"),
    ],
)
def test_nothing_is_asked_without_permission(tmp_path: Path, catalog: Catalog, settings: dict[str, object]) -> None:
    """Without the user's permission or an address nothing leaves the house."""
    client = _client(tmp_path)
    client.put("/api/v1/config/device-catalog", json=settings)
    assert client.get("/api/v1/device-catalog/module/search?q=jinko").status_code == 403
    assert client.get("/api/v1/device-catalog/module/m1").status_code == 403
    assert catalog.asked == []


@pytest.mark.parametrize("url", ["ftp://x.example", "catalog.example", "https://user:pw@x.example", "https://x.example/?a=1"])
def test_address_must_be_plain(tmp_path: Path, url: str) -> None:
    """Only a plain web address is taken."""
    assert _client(tmp_path).put("/api/v1/config/device-catalog", json={"url": url}).status_code == 422


def test_hidden_until_switched_on(tmp_path: Path) -> None:
    """The interface offers no device while the hidden switch is off, whatever else is set."""
    client = _client(tmp_path)
    assert client.get("/api/v1/config/device-catalog").json()["enabled"] is False
    assert client.put("/api/v1/config/device-catalog", json={"allowed": True, "url": BASE}).json()["available"] is False
    assert client.put("/api/v1/config/device-catalog", json={"enabled": True, "url": BASE}).json()["available"] is True


def test_search_uses_one_key_and_asks_once(client: TestClient, catalog: Catalog, tmp_path: Path) -> None:
    """The key is fetched once and kept privately, a repeated search costs no quota, short words and unknown fields are left out."""
    first = client.get("/api/v1/device-catalog/module/search?q=JA Jinko").json()
    assert client.get("/api/v1/device-catalog/module/search?q=Jinko").json() == first
    assert first["results"] == [{
        "id": "m1", "manufacturer": "Jinko", "model": "JKM440N", "series": None, "datasheet_date": None,
        "pmax_w": 440, "length_mm": None, "width_mm": None, "efficiency_pct": None, "weight_kg": None, "bifacial": None, "checked": True, "source": "datasheet",
    }]
    assert catalog.asked == [("POST", "/v1/installations", None, {}), ("GET", "/v1/modules/search", "key-1", {"q": "Jinko"})]
    stored = next(tmp_path.rglob(device_catalog.KEY_FILE))
    assert stored.stat().st_mode & 0o777 == 0o600


OFFER = {
    "filters": [
        {"name": "manufacturer", "options": [{"value": "ja", "label": "JA Solar", "count": 12}, {"value": 5}, "x"]},
        {"name": "min_w"}, {"name": "technology", "options": [{"value": "topcon", "label": "topcon"}, {"value": "new"}]},
        {"name": "cut", "options": []}, {"name": "bifacial"}, {"name": "internal"}, None,
    ],
    "sorts": ["pmax_w", "series", "internal"],
}


def test_filters_the_catalog_offers(client: TestClient, catalog: Catalog) -> None:
    """Of what the catalog can filter by, Sunflow shows what it has words for."""
    catalog.answers["/v1/modules/filters"] = (200, 0, OFFER)
    answer = client.get("/api/v1/device-catalog/module/filters").json()
    assert {item["name"]: [(option["label"], option["count"]) for option in item["options"]] for item in answer["filters"]} == {
        "manufacturer": [("JA Solar", 12)], "min_w": [], "technology": [("TOPCon", None), ("new", None)], "bifacial": [("ja", None), ("nein", None)],
    }
    assert (answer["sorts"], answer["sortable"], answer["needs_text"]) == ([{"value": "-pmax_w", "label": "höchste Leistung"}], ["series", "pmax_w"], False)


@pytest.mark.usefixtures("catalog")
def test_catalog_without_filters(client: TestClient) -> None:
    """A catalog that does not say what it filters by takes a text and the power."""
    answer = client.get("/api/v1/device-catalog/module/filters").json()
    assert ([item["name"] for item in answer["filters"]], answer["sorts"], answer["needs_text"]) == (["min_w", "max_w"], [], True)


@pytest.mark.parametrize("filters", [pytest.param(None, id="none"), pytest.param({"name": "min_w"}, id="no list")])
def test_broken_offer_shows_no_filters(client: TestClient, catalog: Catalog, filters: object) -> None:
    """An answer of another shape offers nothing instead of failing."""
    catalog.answers["/v1/modules/filters"] = (200, 0, {"filters": filters, "sorts": 3})
    assert client.get("/api/v1/device-catalog/module/filters").json() == {"filters": [], "sorts": [], "sortable": [], "needs_text": False}


def test_search_by_filters(client: TestClient, catalog: Catalog) -> None:
    """Filters go to the catalog in its own form, no text is needed, and the number of hits comes back."""
    catalog.answers["/v1/modules/search"] = (200, 0, {"results": [], "total": 41, "page": 2, "pages": 3})
    query = "manufacturer=ja&manufacturer=rec&manufacturer=ja&min_w=430,5&status=1&overhead=1&back=glass&sort=-pmax_w&page=2"
    assert client.get(f"/api/v1/device-catalog/module/search?{query}").json() == {"results": [], "total": 41, "page": 2, "pages": 3}
    assert catalog.asked[-1][3] == {"manufacturer": ["ja", "rec"], "min_w": "430.5", "status": "ok", "overhead": "1", "back": "glass", "sort": "-pmax_w", "page": "2"}


@pytest.mark.parametrize("sort", ["series", "-series", "datasheet_date", "-size"])
def test_columns_sort_both_ways(client: TestClient, catalog: Catalog, sort: str) -> None:
    """Each column of the hits can be sorted up and down."""
    assert client.get(f"/api/v1/device-catalog/module/search?min_w=400&sort={sort}").status_code == 200
    assert catalog.asked[-1][3]["sort"] == sort


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("module/search?internal=1", id="unknown filter"),
        pytest.param("module/search?min_w=nan", id="no number"),
        pytest.param("module/search?min_w=1&min_w=2", id="two limits"),
        pytest.param("module/search?back=wood", id="unknown choice"),
        pytest.param("module/search?manufacturer=", id="empty value"),
        pytest.param("module/search?min_w=400&sort=price", id="unknown order"),
        pytest.param("module/search?min_w=400&q=JA", id="text too short"),
        pytest.param("module/search", id="nothing"),
        pytest.param("storage/search?q=byd&min_w=1", id="module filter for batteries"),
    ],
)
def test_unusable_filters_are_refused(client: TestClient, catalog: Catalog, path: str) -> None:
    """What the catalog could not answer is not sent, instead of searching for something else."""
    assert client.get(f"/api/v1/device-catalog/{path}").status_code == 422
    assert catalog.asked == []


def test_search_needs_a_word(client: TestClient, catalog: Catalog) -> None:
    """Two letters are not sent."""
    assert client.get("/api/v1/device-catalog/module/search?q=JA so").status_code == 422
    assert catalog.asked == []


def test_refused_key_is_replaced_once(client: TestClient, catalog: Catalog) -> None:
    """A key the catalog no longer knows is replaced; if the new one is refused too, that is an error."""
    catalog.valid = {"key-2"}
    assert client.get("/api/v1/device-catalog/module/m1").status_code == 200
    catalog.valid = set()
    assert client.get("/api/v1/device-catalog/storage/s1").status_code == 502
    assert [key for _, path, key, _ in catalog.asked if path != "/v1/installations"] == ["key-1", "key-2", "key-2", "key-3"]


def test_another_address_gets_another_key(client: TestClient, catalog: Catalog, monkeypatch: pytest.MonkeyPatch) -> None:
    """A key is never shown to another server."""
    client.get("/api/v1/device-catalog/module/m1")
    client.put("/api/v1/config/device-catalog", json={"enabled": True, "allowed": True, "url": "https://other.example"})
    client.get("/api/v1/device-catalog/module/m1")
    assert "key-1" not in [key for _, path, key, _ in catalog.asked if path.startswith("https://other.example")]


@pytest.mark.parametrize(
    ("answer", "status", "text"),
    [
        pytest.param((429, 20, {}), 429, "Zu viele Abfragen", id="too fast"),
        pytest.param((429, 7300, {}), 429, "etwa 3 Stunden", id="day's quota"),
        pytest.param((404, 0, {}), 404, "nicht mehr", id="gone"),
        pytest.param((500, 0, {}), 502, "HTTP 500", id="broken"),
        pytest.param((200, 0, []), 502, "HTTP 200", id="no object"),
        pytest.param((200, 0, {"id": "m1"}), 502, "unexpected", id="fields missing"),
        pytest.param((200, 0, MODULE | {"fields": None}), 502, "unexpected", id="wrong type"),
    ],
)
def test_problems_are_explained(client: TestClient, catalog: Catalog, answer: tuple[int, int, Any], status: int, text: str) -> None:
    """Limits, unknown devices and broken answers each get their own message."""
    catalog.answers["/v1/modules/m1"] = answer
    response = client.get("/api/v1/device-catalog/module/m1")
    assert response.status_code == status
    assert text in response.json()["detail"]


def test_lasting_failure_is_logged_once(client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    """An unreachable catalog is one warning, without what was searched for."""

    async def down(*_args: object) -> None:
        raise CatalogError("no route")

    monkeypatch.setattr(device_catalog, "_send", down)
    with caplog.at_level(logging.INFO):
        assert [client.get(f"/api/v1/device-catalog/module/search?q={word}").status_code for word in ("secretone", "secrettwo")] == [502, 502]
    warnings = [record.getMessage() for record in caplog.records if record.name == "sunflow.device_catalog" and record.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "secret" not in warnings[0]


def test_module_values() -> None:
    """A data sheet in millimetres and per cent becomes a module Sunflow accepts."""
    answer = module_values(MODULE)
    assert answer["values"] == {
        "width": 1.134, "height": 1.762, "power_wp": 440, "current_a": 13.4, "bifacial": True, "bifaciality": 0.8, "half_cut": True, "color": "#14161c",
        "temp_coefficient": -0.29, "noct": 44, "first_year_loss": 1, "yearly_loss": 0.4,
    }
    assert answer["ref"] == {"id": "m1", "manufacturer": "Jinko", "model": "JKM440N", "datasheet_date": "2024-05", "datasheet_url": "https://jinko.example/sheet.pdf"}
    assert (answer["missing"], answer["checked"]) == ([], True)
    Module(**answer["values"], ref=answer["ref"])


def test_listed_module() -> None:
    """A module only known from the CEC list has its values in another place."""
    answer = module_values({"id": "c1", "manufacturer": "A", "model": "B", "links": None, "cec": {"pmax_w": 400, "imp_a": 12, "length_mm": 1700, "width_mm": None, "pmax_pct_per_k": -0.34, "noct_c": 45.2}})
    assert answer["values"] == {"height": 1.7, "power_wp": 400, "current_a": 12, "temp_coefficient": -0.34, "noct": 45.2}
    assert answer["missing"] == ["width"]


@pytest.mark.parametrize(
    ("warranty", "first", "later"),
    [
        pytest.param({"degradation_first_year_pct": 2, "degradation_annual_pct": 0.45, "power_years": 30, "power_end_pct": 84}, 2, 0.45, id="stated"),
        pytest.param({"degradation_first_year_pct": 1, "power_years": 30, "power_end_pct": 87.4}, 1, 0.4, id="from the guaranteed end"),
        pytest.param({"power_years": 25, "power_end_pct": 80}, None, 0.8, id="only the end"),
        pytest.param({"power_years": 25}, None, None, id="no end stated"),
        pytest.param({"power_years": 25, "power_end_pct": 101}, None, None, id="impossible end"),
        pytest.param(None, None, None, id="nothing"),
    ],
)
def test_ageing_from_the_warranty(warranty: dict[str, float] | None, first: float | None, later: float | None) -> None:
    """How fast a module may age, stated or from the power guaranteed at the end."""
    values = module_values(MODULE | {"fields": MODULE["fields"] | {"warranty": warranty}})["values"]
    assert (values.get("first_year_loss"), values.get("yearly_loss")) == (first, later)


def test_impossible_values_and_links_are_left_out() -> None:
    """A misread size and a link that is no web address do not reach the configuration."""
    answer = module_values(MODULE | {"fields": {"length_mm": 176200, "width_mm": "1134"}, "links": {"url": "javascript:alert(1)"}})
    assert answer["missing"] == ["width", "height"]
    assert answer["ref"]["datasheet_url"] is None


@pytest.mark.parametrize(
    ("stated", "capacity", "usable"),
    [
        pytest.param({"usable_capacity_kwh": 9, "nominal_capacity_kwh": 10}, 10, 90, id="both"),
        pytest.param({"usable_capacity_kwh": 9}, 9, 100, id="only usable"),
        pytest.param({"nominal_capacity_kwh": 10, "depth_of_discharge_pct": 95}, 10, 95, id="nominal and depth"),
        pytest.param({"nominal_capacity_kwh": 10}, 10, None, id="only nominal"),
        pytest.param({}, None, None, id="no capacity"),
    ],
)
def test_battery_capacity(stated: dict[str, float], capacity: float | None, usable: float | None) -> None:
    """The usable share comes from whatever the data sheet states."""
    values = battery_values(STORAGE | {"values": stated})["values"]
    assert (values.get("capacity_kwh"), values.get("usable_pct")) == (capacity, usable)


def test_chosen_battery_is_saved_with_its_source(client: TestClient, catalog: Catalog) -> None:
    """What the catalog gives for a battery can be stored as a scenario, source included."""
    answer = client.get("/api/v1/device-catalog/storage/s1").json()
    assert answer["missing"] == ["max_discharge_kw"]
    assert answer["checked"] is False
    scenario = BatteryScenario(id="x", max_discharge_kw=5, ref=answer["ref"], **answer["values"])
    assert (scenario.name, scenario.max_charge_kw, scenario.cycles, scenario.ref.model) == ("BYD HVS 10.2", 5, 6000, "HVS 10.2")
