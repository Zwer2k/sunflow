"""Tests for serving the frontend under a versioned asset path."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sunflow.api import create_app
from sunflow.settings import Settings


def _client(frontend: Path) -> TestClient:
    settings = Settings(
        ha_url="http://localhost:8123",
        ha_token="x",
        port=0,
        data_dir=frontend / "data",
        profiles_dir=frontend,
        schema_dir=frontend,
        frontend_dir=frontend,
    )
    # Not used as context manager: lifespan (HA connection) is not started
    return TestClient(create_app(settings))


def test_versioned_assets(tmp_path: Path) -> None:
    """Index references assets by version; the version changes with the files."""
    (tmp_path / "src").mkdir()
    (tmp_path / "index.html").write_text('<script src="./__ASSETS__/src/app.js"></script>')
    (tmp_path / "src" / "app.js").write_text("console.log(1)")
    client = _client(tmp_path)

    index = client.get("/")
    assert index.headers["cache-control"] == "no-cache"
    path = index.text.split('"./')[1].split('"')[0]
    assert path.startswith("assets/") and path.endswith("/src/app.js")

    asset = client.get(f"/{path}")
    assert asset.text == "console.log(1)"
    assert "immutable" in asset.headers["cache-control"]

    (tmp_path / "src" / "app.js").write_text("console.log(2)")
    assert client.get("/").text != index.text


def test_asset_outside_frontend_is_rejected(tmp_path: Path) -> None:
    """Paths escaping the frontend directory are not served."""
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("")
    (tmp_path / "secret.txt").write_text("secret")
    client = _client(frontend)

    assert client.get("/assets/x/%2E%2E/secret.txt").status_code == 404
    assert client.get("/assets/x/missing.js").status_code == 404


def test_manual_device_and_flex_settings(tmp_path: Path) -> None:
    """A switchable consumer can be added and its planning strategy stored."""
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    from types import SimpleNamespace

    async def snapshot(fresh: bool = False) -> SimpleNamespace:
        return SimpleNamespace(states={}, entities=[], devices=[])

    app.state.snapshots = SimpleNamespace(get=snapshot)
    client = TestClient(app)

    response = client.post(
        "/api/v1/config/devices/manual",
        json={"name": "E-Bike", "switch_entity": "switch.shelly_ebike", "power_entity": "sensor.shelly_ebike_power",
              "max_power": 250, "daily_energy_wh": 500},
    )
    assert response.status_code == 200
    device = response.json()
    assert device["profile"] == "generic/switch"
    assert device["role_overrides"]["switch"]["entity_id"] == "switch.shelly_ebike"
    assert device["parameters"] == {"max_power": 250, "daily_energy_wh": 500}

    bad = client.post("/api/v1/config/devices/manual", json={"name": "x", "switch_entity": "sensor.x"})
    assert bad.status_code == 422

    update = client.patch(
        f"/api/v1/config/devices/{device['id']}",
        json={"flex": {"strategy": "pv_only", "ready_by": "18:00", "uses_battery": False}},
    )
    assert update.json()["flex"] == {
        "strategy": "pv_only", "target": None, "target_max": None, "ready_by": "18:00", "uses_battery": False, "alternative_cost_ct": None,
        "legionella_c": None, "legionella_days": 7,
    }
    assert client.patch(f"/api/v1/config/devices/{device['id']}", json={"flex": {"ready_by": "25:00"}}).status_code == 422

    # Edit afterwards: other switch, no power sensor, no daily energy; planning settings stay
    edited = client.put(
        f"/api/v1/config/devices/manual/{device['id']}",
        json={"name": "E-Bike Keller", "switch_entity": "switch.plug_2", "max_power": 300},
    ).json()
    assert edited["name"] == "E-Bike Keller"
    assert edited["role_overrides"] == {"switch": {"entity_id": "switch.plug_2", "unit": None, "sign": None}}
    assert edited["parameters"] == {"max_power": 300}
    assert edited["flex"]["strategy"] == "pv_only"
    assert client.put(
        f"/api/v1/config/devices/manual/{device['id']}", json={"name": "x", "switch_entity": "sensor.x"}
    ).status_code == 422


def test_combine_batteries() -> None:
    """Several batteries become one node with capacity-weighted SoC."""
    from sunflow.api.live import combine_batteries

    assert combine_batteries([]) is None
    combined = combine_batteries(
        [
            {"name": "A", "soc_pct": 80, "capacity_wh": 20000, "power_w": 1000},
            {"name": "B", "soc_pct": 20, "capacity_wh": 5000, "power_w": -400},
        ]
    )
    assert combined["soc_pct"] == 68
    assert combined["power_w"] == 600
    assert combined["count"] == 2
    assert [p["name"] for p in combined["parts"]] == ["A", "B"]


def test_control_overrides_and_priorities(tmp_path: Path) -> None:
    """Overrides, battery strategy and priorities are stored and trigger a replan."""
    from datetime import UTC, datetime, timedelta

    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[DeviceConfig(id="ev", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Auto")]))
    replans: list[bool] = []
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.runner = type("Runner", (), {"request_replan": lambda self: replans.append(True)})()
    client = TestClient(app)

    until = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    assert client.put("/api/v1/control/devices/ev", json={"strategy": "fast", "until": until}).status_code == 200
    config = store.load()
    effective, paused = config.effective_flex(config.devices[0], datetime.now(UTC))
    assert effective.strategy == "fast" and not paused

    assert client.put("/api/v1/control/strategy", json={"strategy": "autarky"}).status_code == 200
    assert store.load().effective_strategy(datetime.now(UTC)) == "autarky"

    assert client.put("/api/v1/control/priorities", json=["battery", "ev"]).json() == ["battery", "ev"]
    assert client.put("/api/v1/control/priorities", json=["nope"]).status_code == 422

    client.delete("/api/v1/control/devices/ev")
    client.delete("/api/v1/control/strategy")
    config = store.load()
    assert config.overrides == {} and config.strategy_override is None
    assert len(replans) == 5


@pytest.mark.parametrize(
    ("target", "status"),
    [pytest.param(55.0, 200, id="up-to-the-maximum"), pytest.param(56.0, 422, id="above-the-maximum")],
)
def test_target_by_hand_respects_the_maximum(tmp_path: Path, target: float, status: int) -> None:
    """A target chosen by hand may not exceed the configured maximum (e.g. hot water against scalding)."""
    from sunflow.config.models import DeviceConfig, FlexSettings, SunflowConfig
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(
        devices=[DeviceConfig(id="heat", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser")],
        planning={"heat": FlexSettings(target_max=55)},
    ))
    app = create_app()
    app.state.store = store
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()
    client = TestClient(app)

    assert client.put("/api/v1/control/devices/heat", json={"target": target}).status_code == status


def test_live_controls_are_pinned_per_consumer(tmp_path: Path) -> None:
    """Pinned consumers keep their order, pinning twice adds nothing, removing the device unpins it."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[
        DeviceConfig(id=key, ha_device_id=key, profile="evcc_intg/loadpoint", profile_version=1, name=key) for key in ("ev", "heat")
    ]))
    app = create_app()
    app.state.store = store
    client = TestClient(app)

    client.put("/api/v1/control/devices/heat/live", json={"shown": True})
    client.put("/api/v1/control/devices/ev/live", json={"shown": True})
    pinned = client.put("/api/v1/control/devices/heat/live", json={"shown": True}).json()["live_controls"]
    config = store.load()
    config.forget_device("heat")

    assert pinned == ["ev", "heat"]
    assert config.display.live_controls == ["ev"]
    assert client.put("/api/v1/control/devices/nope/live", json={"shown": True}).status_code == 404


def test_priority_conditions(tmp_path: Path) -> None:
    """Conditions are stored per consumer, validated and removed with an empty list."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    store = ConfigStore(tmp_path)
    store.save(
        SunflowConfig(
            devices=[
                DeviceConfig(id="ev", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Auto"),
                DeviceConfig(id="ww", ha_device_id="y", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser"),
            ],
            priorities=["battery", "ev", "ww"],
        )
    )
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()
    client = TestClient(app)
    conditions = [{"device_id": "battery", "min_pct": 80.0}, {"device_id": "ev", "min_pct": 90.0}]

    assert client.put("/api/v1/control/priorities/ww/conditions", json=conditions).status_code == 200
    assert [c.model_dump() for c in store.load().priority_conditions["ww"]] == conditions
    assert client.put("/api/v1/control/priorities/ww/conditions", json=[{"device_id": "ww", "min_pct": 50}]).status_code == 422
    assert client.put("/api/v1/control/priorities/ww/conditions", json=[{"device_id": "battery", "min_pct": 120}]).status_code == 422

    # Only higher entries: the car (2nd) cannot wait for the hot water (3rd), the battery (1st) has no limits
    assert client.put("/api/v1/control/priorities/ev/conditions", json=[{"device_id": "ww", "min_pct": 50}]).status_code == 422
    # The battery has no entry above it in this order
    assert client.put("/api/v1/control/priorities/battery/conditions", json=[{"device_id": "ev", "min_pct": 80}]).status_code == 422

    # Moving the car below the hot water hides its limit but keeps it stored
    client.put("/api/v1/control/priorities", json=["battery", "ww", "ev"])
    config = store.load()
    assert [c.device_id for c in config.valid_conditions("ww")] == ["battery"]
    assert [c.device_id for c in config.hidden_conditions("ww")] == ["ev"]

    # Clearing the visible limits keeps the hidden one; moving the car up again restores it
    assert client.put("/api/v1/control/priorities/ww/conditions", json=[]).status_code == 200
    # Below the car, the battery can wait for it
    client.put("/api/v1/control/priorities", json=["ev", "battery", "ww"])
    assert client.put("/api/v1/control/priorities/battery/conditions", json=[{"device_id": "ev", "min_pct": 80}]).status_code == 200
    client.put("/api/v1/control/priorities", json=["battery", "ev", "ww"])
    assert [c.model_dump() for c in store.load().valid_conditions("ww")] == [{"device_id": "ev", "min_pct": 90.0}]


def test_measurement_sources(tmp_path: Path) -> None:
    """A dedicated grid meter wins automatically; the user can choose another device or go back."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    store = ConfigStore(tmp_path)
    store.save(
        SunflowConfig(
            devices=[
                DeviceConfig(id="sofar", ha_device_id="x", profile="solax_modbus/sofar", profile_version=1, name="Sofar"),
                DeviceConfig(id="pulse", ha_device_id="y", profile="tibber_local/pulse", profile_version=1, name="Pulse"),
            ]
        )
    )
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    client = TestClient(app)

    grid = client.get("/api/v1/config/measurements").json()["grid"]
    assert grid["selected"] is None
    assert grid["effective"] == "pulse"
    assert [o["id"] for o in grid["options"]] == ["pulse", "sofar"]

    assert client.put("/api/v1/config/measurements", json={"grid": "sofar"}).json()["grid"]["effective"] == "sofar"
    assert client.put("/api/v1/config/measurements", json={"load": "pulse"}).status_code == 422
    assert client.put("/api/v1/config/measurements", json={"grid": None}).json()["grid"]["effective"] == "pulse"


def test_ingress_only(tmp_path: Path) -> None:
    """As an App only the Ingress proxy may use the API; health stays open for the integration."""
    settings = Settings(
        ha_url="http://localhost:8123",
        ha_token="x",
        port=0,
        data_dir=tmp_path,
        profiles_dir=tmp_path,
        schema_dir=tmp_path,
        frontend_dir=tmp_path / "missing",
        ingress_only=True,
    )
    from sunflow.config.store import ConfigStore

    app = create_app(settings)
    app.state.store = ConfigStore(tmp_path)
    other = TestClient(app, client=("172.30.33.5", 50000))
    ingress = TestClient(app, client=("172.30.32.2", 50000))

    assert other.get("/api/v1/config").status_code == 403
    assert other.post("/api/v1/config/devices/x/test?confirm=true").status_code == 403
    assert other.get("/api/v1/health").status_code == 200
    assert ingress.get("/api/v1/config").status_code == 200


    # The integration with its token, from any address
    app.state.integration_token = "secret"
    assert other.get("/api/v1/config", headers={"Authorization": "Bearer secret"}).status_code == 200
    assert other.get("/api/v1/config", headers={"Authorization": "Bearer wrong"}).status_code == 403



def test_require_token_in_development(tmp_path: Path) -> None:
    """Without the Supervisor a wrong token can be refused; the browser sends none."""
    settings = Settings(
        ha_url="http://localhost:8123",
        ha_token="x",
        port=0,
        data_dir=tmp_path,
        profiles_dir=tmp_path,
        schema_dir=tmp_path,
        frontend_dir=tmp_path / "missing",
        require_token=True,
    )
    from sunflow.config.store import ConfigStore

    app = create_app(settings)
    app.state.store = ConfigStore(tmp_path)
    app.state.integration_token = "secret"
    client = TestClient(app, client=("192.168.1.20", 50000))

    assert client.get("/api/v1/config").status_code == 200
    assert client.get("/api/v1/config", headers={"Authorization": "Bearer secret"}).status_code == 200
    assert client.get("/api/v1/config", headers={"Authorization": "Bearer wrong"}).status_code == 403
    assert client.get("/api/v1/health", headers={"Authorization": "Bearer wrong"}).status_code == 200

def test_rejects_nan_parameters(tmp_path: Path) -> None:
    """NaN must not reach config.json, where it would break every later request."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[DeviceConfig(id="d", ha_device_id="x", profile="solax_modbus/sofar", profile_version=1, name="S")]))
    app = create_app()
    app.state.store = store
    client = TestClient(app)

    response = client.patch(
        "/api/v1/config/devices/d", content='{"parameters": {"capacity_wh": NaN}}', headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert store.load().devices[0].parameters == {}


def test_remove_device_cleans_references(tmp_path: Path) -> None:
    """Removing a device drops its overrides, priority entry, limits and measurement choice."""
    from sunflow.config.models import (
        DeviceConfig,
        DeviceOverride,
        PriorityCondition,
        SunflowConfig,
    )
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(
        SunflowConfig(
            devices=[
                DeviceConfig(id="ev", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Auto"),
                DeviceConfig(id="ww", ha_device_id="y", profile="evcc_intg/loadpoint", profile_version=1, name="WW"),
            ],
            overrides={"ev": DeviceOverride(paused=True)},
            priorities=["battery", "ev", "ww"],
            priority_conditions={"ww": [PriorityCondition(device_id="ev", min_pct=80)]},
            measurement_sources={"grid": "ev"},
        )
    )
    app = create_app()
    app.state.store = store
    client = TestClient(app)

    assert client.delete("/api/v1/config/devices/ev").status_code == 200

    config = store.load()
    assert [d.id for d in config.devices] == ["ww"]
    assert config.overrides == {}
    assert config.priorities == ["battery", "ww"]
    assert config.priority_conditions == {}
    assert config.measurement_sources == {}


def test_restore_requires_confirmation(tmp_path: Path) -> None:
    """Restoring writes to the device: only with confirm=true; without a marker nothing is written."""
    from sunflow.config.store import ConfigStore
    from sunflow.devices.device_test import RestoreMarker

    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.restore_marker = RestoreMarker(tmp_path)
    client = TestClient(app)

    assert client.get("/api/v1/device-test/pending-restore").json() is None
    app.state.restore_marker.set({"device_id": "gone", "started": None, "previous_mode": "Self Use"})
    assert client.get("/api/v1/device-test/pending-restore").json()["previous_mode"] == "Self Use"
    assert client.post("/api/v1/device-test/restore").status_code == 400
    # No battery device configured: nothing to restore with
    assert client.post("/api/v1/device-test/restore?confirm=true").status_code == 404


def test_pv_strings() -> None:
    """String power is measured or voltage x current; strings without entities are left out."""
    from types import SimpleNamespace

    from sunflow.devices.site import pv_strings

    def role(value: float | None, entity: str | None = "sensor.x") -> SimpleNamespace:
        return SimpleNamespace(value=value, entity_id=entity, display={"unit": "kW", "precision": 2})

    sofar = {"pv1_power": role(1200.0), "pv2_power": role(None)}
    huawei = {
        "pv1_voltage": role(400.0), "pv1_current": role(2.5),
        "pv2_voltage": role(None, entity=None), "pv2_current": role(None, entity=None),
    }

    kw = {"unit": "kW", "precision": 2}
    assert pv_strings(sofar) == [
        {"index": 1, "name": "String 1", "power_w": 1200.0, "display": kw},
        {"index": 2, "name": "String 2", "power_w": 0.0, "display": kw, "missing": True},
    ]
    # Computed from voltage x current: whole watts
    assert pv_strings(huawei) == [{"index": 1, "name": "String 1", "power_w": 1000.0, "display": {"unit": "W", "precision": 0}}]
    # Without string values the whole PV input is one string, only when asked for
    inverter = {"pv_power": role(2500.0)}
    assert pv_strings(inverter) == []
    assert pv_strings(inverter, whole=True) == [{"index": 1, "name": "Gesamte PV", "power_w": 2500.0, "display": kw, "whole": True}]
    assert pv_strings(sofar, whole=True) == pv_strings(sofar)


def test_display_precision_from_registry() -> None:
    """The user's display precision wins over the integration's suggestion."""
    from sunflow.devices.resolver import display_precision

    assert display_precision({"options": {"sensor": {"suggested_display_precision": 1}}}) == 1
    assert display_precision({"options": {"sensor": {"suggested_display_precision": 1, "display_precision": 3}}}) == 3
    assert display_precision({"options": {}}) is None
    assert display_precision(None) is None


async def test_live_weather_hours_and_days() -> None:
    """Hourly and daily forecast are fetched once each and cached; past days are left out."""
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from sunflow.api import live as api
    from sunflow.config.models import SunflowConfig

    now = datetime.now(UTC)
    calls = []

    class Client:
        async def call_service(self, domain: str, service: str, data: dict, **kwargs: object) -> dict:
            calls.append(data["type"])
            if data["type"] == "hourly":
                forecast = [{"datetime": (now + timedelta(hours=1)).isoformat(), "condition": "sunny", "temperature": 12}]
            else:
                forecast = [
                    {"datetime": (now - timedelta(days=2)).isoformat(), "condition": "rainy"},
                    {"datetime": (now + timedelta(days=1)).isoformat(), "condition": "cloudy", "temperature": 14, "templow": 6},
                ]
            return {"response": {"weather.home": {"forecast": forecast}}}

        async def command(self, msg_type: str, **data: object) -> dict:
            return {"time_zone": "Europe/Berlin"}

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(ha=Client())))
    config = SunflowConfig()
    config.optimizer.weather_entity = "weather.home"
    snapshot = SimpleNamespace(states={"weather.home": {"state": "sunny", "attributes": {"temperature": 11}}})

    weather = await api._live_weather(request, config, snapshot)
    await api._live_weather(request, config, snapshot)

    assert [h["condition"] for h in weather["hours"]] == ["sunny"]
    assert weather["days"] == [
        {"time": (now + timedelta(days=1)).isoformat(), "condition": "cloudy", "temperature": 14, "templow": 6, "cloud": None, "precipitation": None}
    ]
    assert calls == ["hourly", "daily"]


def test_restart_plane_learning_survives_setup_save(tmp_path: Path) -> None:
    """The restart is stored with the plane; saving the planes from the setup keeps it."""
    from sunflow.config.models import ForecastPlane, SunflowConfig
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(forecast_planes=[ForecastPlane(source="solcast", ref="cp", name="Carport", strings=["h:1"])]))
    relearned: list[bool] = []
    app = create_app()
    app.state.store = store
    app.state.runner = type(
        "Runner", (), {"request_replan": lambda self: None, "relearn": lambda self: relearned.append(True)}
    )()
    client = TestClient(app)

    assert client.post("/api/v1/pv-learning/planes/solcast:cp/restart").status_code == 200
    since = store.load().forecast_planes[0].learn_since
    assert since is not None and relearned == [True]

    planes = [{"source": "solcast", "ref": "cp", "name": "Carport", "custom_name": "Carport", "strings": ["h:1"]}]
    assert client.put("/api/v1/config/forecast", json=planes).status_code == 200
    assert store.load().forecast_planes[0].learn_since == since
    assert client.post("/api/v1/pv-learning/planes/solcast:nope/restart").status_code == 404


def test_takeover_needs_confirmation_and_a_passed_test(tmp_path: Path) -> None:
    """Switching control on writes to the inverter: confirm=true and a passed device test are required."""
    from datetime import UTC, datetime

    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore
    from sunflow.control.controller import PlanController, TakeoverMarker
    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[
        DeviceConfig(id="bat", ha_device_id="x", profile="solax_modbus/sofar", profile_version=1, name="Sofar"),
    ]))
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.controller = PlanController(TakeoverMarker(tmp_path), lambda d: None, lambda: app.state.profiles.profiles)
    from types import SimpleNamespace

    async def snapshot(fresh: bool = False) -> SimpleNamespace:
        return SimpleNamespace(states={}, entities=[], devices=[])

    app.state.snapshots = SimpleNamespace(get=snapshot)
    client = TestClient(app)

    assert client.put("/api/v1/control/takeover", json={"device_id": "bat", "device_enabled": True}).status_code == 422

    config = store.load()
    config.devices[0].test_passed_at = datetime.now(UTC)
    store.save(config)
    assert client.put("/api/v1/control/takeover", json={"device_id": "bat", "device_enabled": True}).status_code == 200
    assert client.put("/api/v1/control/takeover", json={"enabled": True}).status_code == 400
    response = client.put("/api/v1/control/takeover?confirm=true", json={"enabled": True})
    assert response.status_code == 200
    assert response.json()["enabled"] and response.json()["devices"][0]["enabled"]
    # Switching off needs no confirmation
    assert client.put("/api/v1/control/takeover", json={"enabled": False}).status_code == 200


def test_vehicles_cards_and_manual_choice(tmp_path: Path) -> None:
    """Vehicles are stored per wallbox; a card may belong to one vehicle per wallbox; the choice is validated."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[DeviceConfig(id="wb", ha_device_id="x", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox")]))
    from types import SimpleNamespace

    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()

    async def snapshot(fresh: bool = False) -> SimpleNamespace:
        return SimpleNamespace(states={}, entities=[], devices=[], entries=[])

    app.state.snapshots = SimpleNamespace(get=snapshot)
    client = TestClient(app)

    fiat = {"id": "fiat", "name": "Fiat", "capacity_wh": 37500}
    tesla = {"id": "tesla", "name": "Tesla", "capacity_wh": 60000}
    assert client.put("/api/v1/config/vehicles", json=[fiat, tesla]).status_code == 200

    def charging(card_fiat: int, card_tesla: int, wallbox: str = "wb") -> list[dict]:
        return [
            {"vehicle_id": "fiat", "wallbox_id": wallbox, "cards": [{"number": card_fiat}]},
            {"vehicle_id": "tesla", "wallbox_id": "wb", "cards": [{"number": card_tesla}], "flex": {"target": 80}},
        ]

    assert client.put("/api/v1/config/charging", json=charging(1, 1)).status_code == 422
    # Two cards of one vehicle with the same number
    twice = [{"vehicle_id": "fiat", "wallbox_id": "wb", "cards": [{"number": 3}, {"number": 3, "name": "Arbeit"}]}]
    assert client.put("/api/v1/config/charging", json=twice).status_code == 422
    assert client.put("/api/v1/config/charging", json=charging(1, 2, wallbox="nope")).status_code == 422
    stored = client.put("/api/v1/config/charging", json=charging(1, 2))
    assert stored.status_code == 200
    assert stored.json()["wallboxes"][0]["cards"] is True
    config = store.load()
    assert config.charging_profile("tesla", "wb").flex.target == 80
    assert [v.name for v in config.vehicles_at("wb")] == ["Fiat", "Tesla"]

    # Removing a vehicle removes its charging profiles
    assert client.put("/api/v1/config/vehicles", json=[fiat, tesla]).status_code == 200

    assert client.put("/api/v1/control/vehicles/wb", json={"vehicle_id": "tesla"}).status_code == 200
    assert store.load().selected_vehicles == {"wb": "tesla"}
    assert client.put("/api/v1/control/vehicles/wb", json={"vehicle_id": "none-of-them"}).status_code == 422
    # A guest's car
    assert client.put("/api/v1/control/vehicles/wb", json={"vehicle_id": "other"}).status_code == 200
    assert client.put("/api/v1/control/vehicles/wb", json={"vehicle_id": None}).status_code == 200
    assert store.load().selected_vehicles == {}

    detection = {"card": True, "manual": True, "sensor": False, "single": True, "authorize": False}
    assert client.put("/api/v1/config/devices/wb/vehicle-detection", json=detection).status_code == 200
    assert store.load().detection_of("wb").authorize is False

    assert client.put("/api/v1/config/vehicles", json=[fiat]).status_code == 200
    assert [c.vehicle_id for c in store.load().charging] == ["fiat"]


def test_disable_device_keeps_settings(tmp_path: Path) -> None:
    """A switched off device is kept aside with its settings and comes back unchanged."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[
        DeviceConfig(id="wb", ha_device_id="x", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox", parameters={"max_power": 7400}),
    ]))
    app = create_app()
    app.state.store = store
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()
    client = TestClient(app)

    assert client.put("/api/v1/config/devices/wb/enabled", json={"enabled": False}).status_code == 200
    config = store.load()
    assert config.devices == [] and config.disabled_devices[0].parameters == {"max_power": 7400}

    assert client.put("/api/v1/config/devices/wb/enabled", json={"enabled": True}).status_code == 200
    assert store.load().devices[0].parameters == {"max_power": 7400}
    assert client.put("/api/v1/config/devices/nope/enabled", json={"enabled": True}).status_code == 404


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        pytest.param("PUT", "/api/v1/config/devices/wb/enabled", {"enabled": False}, id="disabled"),
        pytest.param("DELETE", "/api/v1/config/devices/wb", None, id="removed"),
    ],
)
def test_a_device_that_does_not_take_the_hand_back_says_so(tmp_path: Path, method: str, path: str, body: dict[str, bool] | None) -> None:
    """The answer tells what to look at; settings saved while the device was given back are kept."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[
        DeviceConfig(id="wb", ha_device_id="x", profile="goecharger_mqtt/charger", profile_version=1, name="Wallbox"),
    ]))

    class Controller:
        """Its wallbox does not answer; meanwhile somebody saves another setting."""

        async def hand_back_device(self, device: DeviceConfig) -> str:
            config = store.load()
            config.control.enabled = True
            store.save(config)
            return "switch.wb ist nicht verfügbar"

    app = create_app()
    app.state.store, app.state.controller = store, Controller()
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()

    answer = TestClient(app).request(method, path, json=body).json()

    assert answer["warning"].startswith("Wallbox ließ sich nicht zurückgeben: switch.wb ist nicht verfügbar.")
    assert (store.load().devices, store.load().control.enabled) == ([], True)


def test_loadpoint_kind_sets_the_category(tmp_path: Path) -> None:
    """An evcc loadpoint is a wallbox or heat; the choice is stored and wins over the SoC unit."""
    from types import SimpleNamespace

    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[
        DeviceConfig(id="ww", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser"),
        DeviceConfig(id="bat", ha_device_id="y", profile="solax_modbus/sofar", profile_version=1, name="Sofar"),
    ]))
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()

    async def snapshot(fresh: bool = False) -> SimpleNamespace:
        return SimpleNamespace(states={}, entities=[], devices=[])

    app.state.snapshots = SimpleNamespace(get=snapshot)
    client = TestClient(app)

    # Unreadable SoC: counted as wallbox until chosen
    assert client.get("/api/v1/config/categories").json() == {"ww": "wallbox", "bat": "inverter"}
    assert client.put("/api/v1/config/devices/ww/kind", json={"kind": "heater"}).status_code == 200
    assert client.get("/api/v1/config/categories").json()["ww"] == "heat"
    assert client.put("/api/v1/config/devices/bat/kind", json={"kind": "heater"}).status_code == 404


def test_manual_heating_rod_in_power_steps(tmp_path: Path) -> None:
    """An ESPHome heating rod with a select of power steps becomes a stepped heat consumer."""
    from types import SimpleNamespace

    from sunflow.api.devices import power_steps_from_options
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema

    options = ["off", "0,7kW", "1,4kW", "2,1kW", "2,8kW"]
    assert power_steps_from_options(options) == {"off": 0, "0,7kW": 700, "1,4kW": 1400, "2,1kW": 2100, "2,8kW": 2800}

    repo = Path(__file__).resolve().parents[1]
    store = ConfigStore(tmp_path)
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()

    async def snapshot(fresh: bool = False) -> SimpleNamespace:
        return SimpleNamespace(states={"select.heizstab": {"state": "off", "attributes": {"options": options}}}, entities=[], devices=[])

    app.state.snapshots = SimpleNamespace(get=snapshot)
    client = TestClient(app)
    body = {
        "name": "Warmwasser",
        "type": "stepped",
        "level_entity": "select.heizstab",
        "power_entity": "sensor.heizstab_leistung",
        "energy_entity": "sensor.heizstab_verbrauch",
        "kind": "heater",
        "temperature_entity": "sensor.speicher_oben",
        "tank_l": 300,
    }

    # Heat needs a temperature and the tank volume
    assert client.post("/api/v1/config/devices/manual", json=body | {"tank_l": None}).status_code == 422
    device = client.post("/api/v1/config/devices/manual", json=body).json()

    assert device["profile"] == "generic/stepped"
    assert device["kind"] == "heater"
    assert device["power_steps"]["2,8kW"] == 2800
    assert device["parameters"] == {"max_power": 2800, "tank_l": 300}
    assert set(device["role_overrides"]) == {"level", "power", "energy", "temperature"}
    assert client.get("/api/v1/config/categories").json() == {device["id"]: "heat"}


def test_add_direct_device(tmp_path: Path) -> None:
    """A Modbus device is added by profile and address; an unreachable one is reported, not refused."""
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema
    from sunflow.direct.hub import DirectHub

    repo = Path(__file__).resolve().parents[1]
    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.direct = DirectHub()
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()
    client = TestClient(app)

    profiles = client.get("/api/v1/direct/profiles").json()
    units = {p["profile"]: p["unit_id"] for p in profiles}
    # The profile's default unit id is offered with it, e.g. Victron's 100, the wallboxes' 255
    assert (units["modbus/victron_gx"], units["modbus/webasto_next"]) == (100, 255)
    assert client.post("/api/v1/config/devices/direct", json={"profile": "generic/switch", "host": "x"}).status_code == 422

    response = client.post(
        "/api/v1/config/devices/direct", json={"profile": "modbus/victron_gx", "host": "127.0.0.1", "port": 1}
    )
    assert response.status_code == 200, response.text
    device = response.json()
    assert device["ha_device_id"] == f"direct_{device['id']}"
    assert device["name"] == "GX (ESS)"
    assert device["connection"] == {"host": "127.0.0.1", "port": 1, "unit_id": None, "remote": None}
    status = client.get("/api/v1/direct/status").json()
    assert "battery_soc" in status[device["id"]]["error"]


def test_parameters_outside_their_range_are_rejected(tmp_path: Path) -> None:
    """A phase switch interval below 5 minutes is refused and not stored; one inside is kept."""
    from sunflow.config.models import DeviceConfig, SunflowConfig
    from sunflow.config.store import ConfigStore
    from sunflow.devices.profiles import load_profiles, load_schema

    repo = Path(__file__).resolve().parents[1]
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig(devices=[DeviceConfig(id="wb", ha_device_id="x", profile="goecharger_mqtt/charger", profile_version=2, name="W")]))
    app = create_app()
    app.state.store = store
    app.state.profiles = load_profiles(repo / "profiles", load_schema(repo / "schema"))
    app.state.runner = type("Runner", (), {"request_replan": lambda self: None})()
    client = TestClient(app)

    assert client.patch("/api/v1/config/devices/wb", json={"parameters": {"phase_min_interval_min": 2}}).status_code == 422
    assert client.patch("/api/v1/config/devices/wb", json={"parameters": {"phase_up_delay_min": 0}}).status_code == 422
    assert store.load().devices[0].parameters == {}
    assert client.patch("/api/v1/config/devices/wb", json={"parameters": {"phase_min_interval_min": 5}}).status_code == 200
    assert store.load().devices[0].parameters == {"phase_min_interval_min": 5}


def test_integration_forecast_kinds(tmp_path: Path) -> None:
    """All forecast kinds by default; the choice is stored."""
    from sunflow.config.store import ConfigStore

    app = create_app()
    app.state.store = ConfigStore(tmp_path)
    client = TestClient(app)

    assert client.get("/api/v1/config/integration").json() == {"forecast_kinds": ["total", "plant", "plane"]}
    assert client.put("/api/v1/config/integration", json={"forecast_kinds": ["plane"]}).status_code == 200
    assert app.state.store.load().integration.forecast_kinds == ["plane"]
    assert client.put("/api/v1/config/integration", json={"forecast_kinds": ["strings"]}).status_code == 422


async def test_display_settings_are_stored(tmp_path: Path) -> None:
    """Weather shown by default; switching it off per screen size is kept."""
    from types import SimpleNamespace

    from sunflow.api import live as api
    from sunflow.config.models import DisplaySettings
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(store=store)))
    assert await api.get_display(request) == {
        "weather_mobile": True, "weather_desktop": True, "language": "auto", "live_controls": [],
        "scene": {"roofs": {}, "inverters": [], "consumers": {}}, "site_page": True, "menu": "top", "submenu": "left", "submenus": {}, "devices_together": False, "device_columns": 3, "hidden_areas": {}, "pvgis": False, "sites": [],
    }
    config = store.load()
    config.display.live_controls = ["ev"]
    store.save(config)

    await api.set_display(request, DisplaySettings(weather_mobile=False))

    # The quick controls pinned in the control tab stay
    assert ConfigStore(tmp_path).load().display == DisplaySettings(weather_mobile=False, weather_desktop=True, live_controls=["ev"])


@pytest.mark.parametrize("place", [pytest.param("top", id="to open"), pytest.param("row", id="second row"), pytest.param("tabs", id="separate bar"), pytest.param("left", id="column")])
def test_place_of_the_submenu_is_kept(tmp_path: Path, place: str) -> None:
    """Each place the settings offer for the submenu survives saving."""
    from sunflow.config.models import DisplaySettings
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    config = store.load()
    config.display = DisplaySettings.model_validate({"submenu": place})
    store.save(config)

    assert ConfigStore(tmp_path).load().display.submenu == place


@pytest.mark.parametrize(
    ("submenus", "valid"),
    [
        pytest.param({"plan": [{"name": "Grafiken", "areas": ["battery", "energy"]}, {"areas": ["costs"]}]}, True, id="two together"),
        pytest.param({"control": [{"areas": ["battery", "devices"]}]}, True, id="devices"),
        pytest.param({"plan": [{"areas": ["battery"]}, {"areas": ["battery"]}]}, False, id="area twice"),
        pytest.param({"plan": [{"areas": []}]}, False, id="empty entry"),
        pytest.param({"live": [{"areas": ["flow"]}]}, False, id="page without areas"),
    ],
)
def test_submenus_hold_each_area_once(submenus: dict[str, object], valid: bool) -> None:
    """The user's grouping of a page's areas is stored; an area stands in one entry only."""
    from pydantic import TypeAdapter, ValidationError

    from sunflow.config.models import DisplaySettings

    adapter = TypeAdapter(DisplaySettings)
    refused = []
    try:
        adapter.validate_python({"submenus": submenus})
    except ValidationError as err:
        refused.append(err)
    assert (not refused) is valid


async def test_kept_fresh_answers_at_once_and_refreshes_behind() -> None:
    """Within its age the result is reused; older it is answered at once and refreshed for the next request."""
    import asyncio
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from sunflow.api.common import kept_fresh

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    values = iter([1, 2])

    async def compute() -> int:
        return next(values)

    assert await kept_fresh(request, "k", timedelta(minutes=1), compute) == 1
    assert await kept_fresh(request, "k", timedelta(minutes=1), compute) == 1
    stamp, value = request.app.state.kept_fresh["k"]
    request.app.state.kept_fresh["k"] = (datetime.now(UTC) - timedelta(minutes=2), value)

    assert await kept_fresh(request, "k", timedelta(minutes=1), compute) == 1
    await asyncio.sleep(0)
    assert await kept_fresh(request, "k", timedelta(minutes=1), compute) == 2


async def test_todays_energy_is_recomputed_after_each_statistics_compilation(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loop waits until shortly after the next 5 minutes and keeps the result for the pages."""
    import asyncio
    from datetime import timedelta
    from types import SimpleNamespace

    from sunflow.api import analysis

    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) > 1:
            raise asyncio.CancelledError

    async def energy(request: object, period: str) -> dict:
        return {"period": period}

    monkeypatch.setattr(analysis.asyncio, "sleep", sleep)
    monkeypatch.setattr(analysis, "_energy", energy)
    app = SimpleNamespace(state=SimpleNamespace(ha=SimpleNamespace(connected=True)))

    with pytest.raises(asyncio.CancelledError):
        await analysis.keep_energy_today(app)

    assert 0 <= waits[0] <= timedelta(minutes=5).total_seconds()
    assert app.state.kept_fresh[("energy", "today")][1] == {"period": "today"}


def test_battery_scenarios_are_stored_with_unique_ids(tmp_path: Path) -> None:
    """Scenarios are kept as given; two with the same id are refused."""
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    app = create_app()
    app.state.store = store
    client = TestClient(app)
    scenario = {"id": "a", "name": "10 kWh", "capacity_kwh": 10, "max_charge_kw": 5, "max_discharge_kw": 5, "price_eur": 6000}

    stored = client.put("/api/v1/config/battery-scenarios", json=[scenario]).json()

    assert stored[0]["mode"] == "add"
    assert store.load().battery_scenarios[0].wear_ct_per_kwh() == pytest.approx(6000 / (6000 * 9) * 100)
    assert client.put("/api/v1/config/battery-scenarios", json=[scenario, scenario]).status_code == 422


@pytest.mark.parametrize(
    ("kind", "planning", "charging", "recognized", "evcc", "expected"),
    [
        pytest.param("vehicle", {}, [85.0], "car", None, 85.0, id="charging-settings-of-the-car"),
        pytest.param("vehicle", {}, [85.0], None, None, 85.0, id="only-car-at-the-wallbox-not-recognized"),
        pytest.param("vehicle", {"wb": {"target": 70.0}}, [85.0], "car", None, 85.0, id="car-before-wallbox"),
        pytest.param("vehicle", {"wb": {"target": 70.0}}, [], None, None, 70.0, id="settings-of-the-wallbox"),
        pytest.param("vehicle", {}, [], None, 90.0, 90.0, id="from-evcc"),
        pytest.param("vehicle", {}, [], None, None, None, id="nothing-known"),
        pytest.param("heater", {}, [], None, None, 60.0, id="hot-water-default"),
    ],
)
def test_default_target(
    kind: str, planning: dict, charging: list[float], recognized: str | None, evcc: float | None, expected: float | None
) -> None:
    """The default target as the next plan takes it, never the last plan's (which may still hold a change by hand)."""
    from types import SimpleNamespace

    from sunflow.api.control import _default_target
    from sunflow.config.models import ChargingProfile, FlexSettings, SunflowConfig, Vehicle
    from sunflow.planning.plan import FlexInfo

    car = Vehicle(id="car", name="Fiat 500e", capacity_wh=37500)
    config = SunflowConfig(
        vehicles=[car],
        charging=[ChargingProfile(vehicle_id="car", wallbox_id="wb", flex=FlexSettings(target=target)) for target in charging],
        planning={key: FlexSettings(**value) for key, value in planning.items()},
    )
    # The last plan still holds a target chosen by hand before
    info = FlexInfo(
        device_id="wb", name="Wallbox", kind=kind, current=35, target=73.0, unit="%",
        need_wh=0, deadline=None, max_power_w=11000, vehicle_id=recognized,
    )
    roles = {"limit_soc": SimpleNamespace(value=evcc)}

    assert _default_target(config, "wb", kind, info, None, roles) == expected
