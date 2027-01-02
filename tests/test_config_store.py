"""Tests for the configuration store."""

from pathlib import Path
from typing import Any

from pydantic import ValidationError
import pytest
from sunflow.config.models import DeviceConfig, RoleOverride, SunflowConfig
from sunflow.config.plan_hints import plan_hints
from sunflow.config.site import SiteScene
from sunflow.config.store import ConfigStore


def test_roundtrip(tmp_path: Path) -> None:
    """A saved configuration loads back unchanged."""
    store = ConfigStore(tmp_path / "data")
    assert store.load().devices == []

    config = store.load()
    config.devices.append(
        DeviceConfig(
            ha_device_id="d_inv",
            profile="solax_modbus/sofar",
            profile_version=1,
            name="Sofar Inverter",
            parameters={"max_charge": 5000},
            role_overrides={"grid_power": RoleOverride(sign="export_positive")},
        )
    )
    store.save(config)

    loaded = store.load()
    assert loaded == config
    assert loaded.device(config.devices[0].id) == config.devices[0]
    assert loaded.device("nope") is None


def _named(*names: str) -> list[DeviceConfig]:
    return [
        DeviceConfig(id=f"d{i}", ha_device_id=f"h{i}", profile="generic/switch", profile_version=1, name=name)
        for i, name in enumerate(names)
    ]


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        pytest.param(["Steckdose", "Boiler"], ["Steckdose", "Boiler"], id="different"),
        pytest.param(["Steckdose", "Steckdose", "Steckdose"], ["Steckdose", "Steckdose 2", "Steckdose 3"], id="the-same"),
        # The one that already has the number keeps its name
        pytest.param(["Steckdose", "Steckdose", "Steckdose 2"], ["Steckdose", "Steckdose 3", "Steckdose 2"], id="number-taken"),
    ],
)
def test_devices_have_different_names(tmp_path: Path, names: list[str], expected: list[str]) -> None:
    """The plan knows consumers by name: two with one name would both follow the plan of one of them."""
    store = ConfigStore(tmp_path)
    store.save(SunflowConfig().model_copy(update={"devices": _named(*names)}))

    loaded = store.load()
    assert [d.name for d in loaded.devices] == expected
    # Saved and loaded again they stay
    store.save(loaded)
    assert [d.name for d in store.load().devices] == expected


def test_cost_override_beats_pv_only_default() -> None:
    """A device set to "only PV" by default can be switched to cost optimal temporarily."""
    from datetime import UTC, datetime

    from sunflow.config.models import DeviceOverride, FlexSettings, SunflowConfig

    device = DeviceConfig(
        id="ww", ha_device_id="x", profile="evcc_intg/loadpoint", profile_version=1, name="Warmwasser",
        flex=FlexSettings(strategy="pv_only"),
    )
    config = SunflowConfig(devices=[device], overrides={"ww": DeviceOverride(strategy="cost")})

    effective, paused = config.effective_flex(device, datetime.now(UTC))

    assert effective.strategy == "cost"
    assert not paused


def test_save_keeps_backup_and_unknown_fields(tmp_path: Path) -> None:
    """Saving keeps the previous file; fields of a newer version survive a load/save cycle."""
    import json

    store = ConfigStore(tmp_path)
    store.save(SunflowConfig())
    raw = json.loads((tmp_path / "config.json").read_text())
    raw["future_feature"] = {"on": True}
    (tmp_path / "config.json").write_text(json.dumps(raw))

    store.save(store.load())

    assert json.loads((tmp_path / "config.json").read_text())["future_feature"] == {"on": True}
    assert (tmp_path / "config.json.bak").exists()


def test_invalid_config_raises_config_error(tmp_path: Path) -> None:
    """A broken file gives a clear error instead of a validation traceback."""
    import pytest
    from sunflow.config.store import ConfigError

    (tmp_path / "config.json").write_text('{"devices": "broken"}')
    with pytest.raises(ConfigError, match="ungültig"):
        ConfigStore(tmp_path).load()


@pytest.mark.parametrize(
    ("house", "flaw"),
    [
        pytest.param({"openings": [{"shape": "polygon", "points": [[0, 0], [1, 0], [0.5, 0]]}]}, "the outline has no area", id="window-with-its-corners-in-a-line"),
        pytest.param({"openings": [{"shape": "polygon", "points": [[0, 0], [0, 0], [0, 1]]}]}, "at least three corners are needed", id="window-of-two-corners"),
        # Corners so near are one now; what is stored keeps them, also the one it has twice
        pytest.param(
            {"plans": [{"rooms": [{"id": "a", "points": [[0, 0], [12, 0], [12, 0], [12, 0.0043], [0, 0.0043]]}], "doors": [{"at": [6, 0]}]}]}, "at least three corners are needed", id="room-of-four-millimetres",
        ),
    ],
)
def test_a_rule_added_since_does_not_refuse_what_is_stored(tmp_path: Path, house: dict[str, Any], flaw: str) -> None:
    """Outlines that could be stored once: Sunflow still starts with them, and finds its hints. Only a scene given anew is refused."""
    import json

    scene = {"objects": [{"id": "h", "kind": "building", **house}]}
    raw = SunflowConfig().model_dump(mode="json") | {"display": {"sites": [scene]}}
    (tmp_path / "config.json").write_text(json.dumps(raw))

    loaded = ConfigStore(tmp_path).load().display.site()

    assert loaded.objects[0].model_dump(exclude_unset=True, mode="json") == scene["objects"][0]
    assert all(hint["message"] for hint in plan_hints(loaded))
    with pytest.raises(ValidationError, match=flaw):
        SiteScene.model_validate(scene)


def test_wear_from_purchase_price() -> None:
    """Price / (cycles x mean capacity x depth of discharge) gives the wear per kWh."""
    from sunflow.config.models import OptimizerConfig, WearCalculation

    calc = WearCalculation(price_eur=8000, cycles=6000, capacity_kwh=20, depth_of_discharge_pct=90, end_of_life_pct=70)
    # 6000 x 17 kWh x 0.9 = 91 800 kWh -> 8,71 ct/kWh
    assert calc.ct_per_kwh() == pytest.approx(8.71, abs=0.01)
    assert OptimizerConfig(wear_ct_per_kwh=1, wear_calculation=calc).wear_ct_per_kwh == pytest.approx(8.71)
    assert OptimizerConfig(wear_ct_per_kwh=4).wear_ct_per_kwh == 4


@pytest.mark.parametrize(
    ("costs", "expected"),
    [
        pytest.param({}, 4.0, id="planning-wide-default"),
        pytest.param({"bat": {"wear_ct_per_kwh": 6.5}}, 6.5, id="own-value"),
        pytest.param({"bat": {"calculation": {"price_eur": 8000, "cycles": 6000, "capacity_kwh": 20}}}, 8.71, id="calculated"),
        pytest.param({"bat": {"include": False, "wear_ct_per_kwh": 6.5}}, 0.0, id="not-counted"),
        pytest.param({"other": {"wear_ct_per_kwh": 9}}, 4.0, id="other-battery"),
    ],
)
def test_wear_per_battery(costs: dict, expected: float) -> None:
    """Each battery has its own wear; switched off, planning treats its cycles as free."""
    from sunflow.config.models import OptimizerConfig
    from sunflow.planning.optimizer import BatterySpec
    from sunflow.planning.plan import optimizer_settings

    battery = BatterySpec(capacity_wh=20_000, soc_wh=10_000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    config = SunflowConfig.model_validate({"optimizer": OptimizerConfig(wear_ct_per_kwh=4).model_dump(), "battery_costs": costs})

    assert optimizer_settings(config, battery, "bat").wear_ct_per_kwh == pytest.approx(expected)


def test_battery_cost_dropped_with_device() -> None:
    config = SunflowConfig.model_validate({"battery_costs": {"bat": {"wear_ct_per_kwh": 5}}})

    config.forget_device("bat")

    assert config.battery_costs == {}


def test_migrates_older_version_and_keeps_original(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Steps run in order on the raw JSON; the original stays next to the migrated file."""
    import json

    from sunflow.config import store as config_store

    def rename_strategy(raw: dict) -> dict:
        raw.setdefault("optimizer", {})["strategy"] = raw.pop("old_strategy")
        return raw

    monkeypatch.setattr(config_store, "CONFIG_VERSION", 2)
    monkeypatch.setattr(config_store, "MIGRATIONS", {1: rename_strategy})
    (tmp_path / "config.json").write_text(json.dumps({"version": 1, "old_strategy": "autarky"}))

    config = ConfigStore(tmp_path).load()

    assert config.optimizer.strategy == "autarky"
    assert config.version == 2
    assert json.loads((tmp_path / "config.v1.json").read_text())["old_strategy"] == "autarky"
    stored = json.loads((tmp_path / "config.json").read_text())
    assert stored["version"] == 2
    assert "old_strategy" not in stored


def test_newer_version_falls_back_to_defaults(tmp_path: Path) -> None:
    """After a downgrade unknown values get their default instead of stopping Sunflow."""
    import json

    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "version": 99,
                "future_field": {"a": 1},
                "optimizer": {"strategy": "future_strategy", "max_soc_pct": 90},
                "devices": [
                    {"ha_device_id": "d", "profile": "p", "profile_version": 1, "name": "Ok"},
                    {"profile": "p", "profile_version": 1, "name": "Without device"},
                ],
            }
        )
    )

    config = ConfigStore(tmp_path).load()

    assert config.optimizer.strategy == "balanced"
    assert config.optimizer.max_soc_pct == 90
    assert [d.name for d in config.devices] == ["Ok"]
    # Kept for the newer version when saved again
    assert config.version == 99
    assert config.model_extra == {"future_field": {"a": 1}}


def test_broken_json_raises_config_error(tmp_path: Path) -> None:
    """A truncated file is reported, not replaced by an empty configuration."""
    from sunflow.config.store import ConfigError

    (tmp_path / "config.json").write_text('{"version": 1, "devi')

    with pytest.raises(ConfigError):
        ConfigStore(tmp_path).load()


@pytest.mark.parametrize(
    ("stored", "strategy", "override"),
    [
        pytest.param({"optimizer": {"strategy": "backup", "backup_reserve_pct": 40}}, "balanced", None, id="default"),
        pytest.param(
            {"optimizer": {"strategy": "autarky"}, "strategy_override": {"strategy": "backup"}},
            "autarky",
            None,
            id="temporary",
        ),
    ],
)
def test_backup_strategy_becomes_reserve(tmp_path: Path, stored: dict, strategy: str, override: None) -> None:
    """Version 1 had backup power as a strategy; version 2 keeps the reserve in every strategy."""
    import json

    (tmp_path / "config.json").write_text(json.dumps({"version": 1} | stored))

    config = ConfigStore(tmp_path).load()

    assert config.optimizer.strategy == strategy
    assert config.optimizer.backup_reserve
    assert config.optimizer.backup_reserve_pct == stored["optimizer"].get("backup_reserve_pct", 30)
    assert config.strategy_override is override


@pytest.mark.parametrize(
    ("strategy", "reserve", "expected"),
    [
        pytest.param("balanced", True, 5000, id="balanced"),
        pytest.param("pv_absorption", True, 5000, id="pv_absorption"),
        pytest.param("autarky", True, 5000, id="autarky"),
        pytest.param("balanced", False, 0, id="off"),
    ],
)
def test_reserve_applies_in_every_strategy(strategy: str, reserve: bool, expected: float) -> None:
    """The reserve is a floor for the optimizer whatever the strategy."""
    from sunflow.config.models import OptimizerConfig
    from sunflow.planning.optimizer import BatterySpec
    from sunflow.planning.plan import optimizer_settings

    battery = BatterySpec(capacity_wh=20_000, soc_wh=10_000, min_soc_wh=2000, max_charge_w=5000, max_discharge_w=5000)
    config = SunflowConfig(optimizer=OptimizerConfig(strategy=strategy, backup_reserve=reserve, backup_reserve_pct=25))

    assert optimizer_settings(config, battery).reserve_wh == expected


def test_relations_move_out_of_devices_and_vehicles(tmp_path: Path) -> None:
    """Version 2 kept plans, links and cards on devices and vehicles; version 3 keeps them apart."""
    import json

    (tmp_path / "config.json").write_text(json.dumps({
        "version": 2,
        "devices": [
            {"id": "wb", "ha_device_id": "w", "profile": "goecharger_mqtt/charger", "profile_version": 1, "name": "Wallbox",
             "flex": {"strategy": "cost"}, "vehicle_detection": {"authorize": False}},
            {"id": "ww", "ha_device_id": "h", "profile": "evcc_intg/loadpoint", "profile_version": 1, "name": "Warmwasser",
             "flex": {"strategy": "pv_only", "alternative_cost_ct": 22.8}},
            {"id": "pv", "ha_device_id": "p", "profile": "huawei_solar/pv_only", "profile_version": 1, "name": "Huawei",
             "feed_in": {"rate_ct_per_kwh": 8.2}, "measured_by": {"device_id": "wb", "role": "pv_ext_power"}},
            {"id": "inv", "ha_device_id": "i", "profile": "solax_modbus/sofar", "profile_version": 1, "name": "Sofar",
             "battery_modules": ["m1"]},
        ],
        "vehicles": [{"id": "fiat", "name": "Fiat", "capacity_wh": 37500, "card": 1, "wallboxes": ["wb"], "flex": {"target": 80}}],
    }))

    config = ConfigStore(tmp_path).load()

    assert all(not d.model_extra for d in config.devices)
    assert config.flex_of("ww").alternative_cost_ct == 22.8
    # Defaults are not copied
    assert set(config.planning) == {"ww"}
    assert config.detection_of("wb").authorize is False
    assert config.feed_in["pv"].rate_ct_per_kwh == 8.2
    assert config.measured_by["pv"].device_id == "wb"
    assert config.battery_modules == {"inv": ["m1"]}
    assert config.vehicles[0].model_dump().keys() == {"id", "name", "capacity_wh", "charge_efficiency_pct", "soc_entity", "plugged_entity", "estimate_soc", "max_power_1p_w", "max_power_3p_w", "aux_battery",
        "ha_device_id", "profile", "entities", "plugged_on_states", "plugged_off_states",
        "charge_limit_entity", "min_soc_pct", "phases", "min_current_a", "commands", "sync_charge_limit", "wake", "refresh_on_plug", "restart_kwh", "charge_overhead_w", "fast_wear_ct", "track_soc", "trip_calendar", "trip_text", "consumption_kwh_100km",
    }
    (profile,) = config.charging
    # Version 4: the card became one of a list, with the settings it charged with until then
    ((card,),) = [profile.cards]
    assert (profile.vehicle_id, profile.wallbox_id, card.number, card.flex.target, profile.flex.target) == ("fiat", "wb", 1, 80, 80)


def _device(device_id: str, profile: str, **extra: object) -> dict:
    return {"id": device_id, "ha_device_id": f"h_{device_id}", "profile": profile, "profile_version": 1, "name": device_id} | extra


def test_old_heat_pump_removed_with_its_references(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Version 4 knew the former heat pump; version 5 removes it and everything that refers to it."""
    import json

    hp = "hp"
    other = _device("rod", "generic/relays", kind="heater")
    pv = _device("pv", "huawei_solar/pv_only")
    stored = {
        "version": 4,
        "devices": [_device(hp, "generic/heat_pump", heat_pump={"method": "sg_relay", "rod_id": "rod"}), other, pv],
        "disabled_devices": [_device("hp2", "generic/heat_pump")],
        "planning": {hp: {"strategy": "cost"}, "rod": {"strategy": "pv_only"}},
        "overrides": {hp: {"paused": True}},
        "priorities": [hp, "battery", "rod"],
        "load_plants": [hp, "pv"],
        "priority_conditions": {hp: [{"device_id": "battery", "min_pct": 50}], "rod": [{"device_id": hp, "min_pct": 1}]},
        "measured_by": {hp: {"device_id": "pv", "role": "x"}, "pv": {"device_id": hp, "role": "y"}},
        "measurement_sources": {"load": hp, "grid": "pv"},
        "control": {"enabled": True, "devices": {hp: True, "rod": True}},
        "display": {"live_controls": [hp, "rod"], "scene": {"consumers": {hp: "heatpump", "rod": "tank"}}},
        "feed_in": {hp: {}},
    }
    (tmp_path / "config.json").write_text(json.dumps(stored))

    config = ConfigStore(tmp_path).load()

    assert [d.id for d in config.devices] == ["rod", "pv"]
    assert config.disabled_devices == []
    assert config.devices[0].model_dump(mode="json", exclude={"kind"}) == DeviceConfig.model_validate(other).model_dump(
        mode="json", exclude={"kind"}
    )
    assert list(config.planning) == ["rod"]
    assert config.overrides == {}
    assert config.priorities == ["battery", "rod"]
    assert config.load_plants == ["pv"]
    assert {k: [c.device_id for c in v] for k, v in config.priority_conditions.items()} == {"rod": []}
    assert config.measured_by == {}
    assert config.measurement_sources == {"grid": "pv"}
    # The rod followed the old heat pump's season modes: its control is off until the user checks it
    assert config.control.devices == {"rod": False}
    assert config.migration_notes.paused_rods == ["rod"]
    assert config.migration_notes.removed_heat_pumps == ["hp", "hp2"]
    assert config.display.live_controls == ["rod"]
    assert config.display.scene.consumers == {"rod": "tank"}
    assert config.feed_in == {}
    saved = json.loads((tmp_path / "config.json").read_text())
    # Only the note for the user still names it
    assert '"hp"' not in json.dumps({k: v for k, v in saved.items() if k != "migration_notes"})
    assert json.loads((tmp_path / "config.v4.json").read_text()) == stored
    assert "Heat pump 'hp' removed" in caplog.text


def test_esphome_heat_pump_removed_with_its_references(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Version 6 knew the heat pump of the former ESPHome components; version 7 removes it and everything that
    refers to it; the previous configuration stays as config.v6.json."""
    import json

    from sunflow.config.models import CONFIG_VERSION

    hp = "hp"
    pv = _device("pv", "huawei_solar/pv_only")
    stored = {
        "version": 6,
        "devices": [_device(hp, "esphome/rotex_hpsu_can", flow_active=True), pv],
        "disabled_devices": [_device("hp2", "esphome/rotex_hpsu_can")],
        "planning": {hp: {"strategy": "cost"}},
        "priorities": [hp, "battery"],
        "control": {"enabled": True, "devices": {hp: True}},
        "display": {"live_controls": [hp]},
    }
    (tmp_path / "config.json").write_text(json.dumps(stored))

    config = ConfigStore(tmp_path, lambda: {"huawei_solar/pv_only"}).load()

    assert [d.id for d in config.devices] == ["pv"]
    assert config.disabled_devices == []
    assert config.set_aside == {}
    assert (config.planning, config.priorities, config.control.devices, config.display.live_controls) == ({}, ["battery"], {}, [])
    saved = json.loads((tmp_path / "config.json").read_text())
    assert saved["version"] == CONFIG_VERSION == 11
    assert "esphome/rotex_hpsu_can" not in json.dumps(saved)
    assert json.loads((tmp_path / "config.v6.json").read_text()) == stored
    assert "Heat pump 'hp' removed: now through the integration Daikin Heat Pump Control" in caplog.text


def test_learning_phase_switch_removed_with_version_9(tmp_path: Path) -> None:
    """The switch of the learning phase is gone (Sunflow probes the shutdown distance itself): versions 7 and 8
    lose the field; the previous configuration stays as config.v<n>.json."""
    import json

    stored = {
        "version": 7,
        "devices": [_device("hp", "daikin_heat_pump_control/rocon", flow_learn_stops=True, flow_active=True), _device("pv", "huawei_solar/pv_only")],
        "disabled_devices": [_device("hp2", "daikin_heat_pump_control/rocon", flow_learn_stops=True)],
    }
    (tmp_path / "config.json").write_text(json.dumps(stored))

    config = ConfigStore(tmp_path).load()
    saved = json.loads((tmp_path / "config.json").read_text())

    assert [(d.id, d.flow_active) for d in config.devices] == [("hp", True), ("pv", False)]
    assert not any("flow_learn_stops" in d for d in (*saved["devices"], *saved["disabled_devices"]))
    assert saved["version"] == 11
    assert json.loads((tmp_path / "config.v7.json").read_text()) == stored


def test_device_with_unknown_profile_set_aside(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A profile of a newer version (e.g. after a downgrade): the device is skipped, but saved again unchanged."""
    import json

    from sunflow.config.models import CONFIG_VERSION

    future = _device("new", "rotex/hpsu_can", future_field=1)
    stored = {"version": CONFIG_VERSION, "devices": [_device("pv", "huawei_solar/pv_only"), future], "disabled_devices": [future]}
    (tmp_path / "config.json").write_text(json.dumps(stored))
    store = ConfigStore(tmp_path, lambda: {"huawei_solar/pv_only"})

    config = store.load()
    config.devices[0].name = "PV"
    store.save(config)

    assert [d.id for d in config.devices] == ["pv"]
    assert config.disabled_devices == []
    assert "rotex/hpsu_can is not known" in caplog.text
    saved = json.loads((tmp_path / "config.json").read_text())
    assert [d["name"] for d in saved["devices"]] == ["PV", "new"]
    assert saved["devices"][1]["future_field"] == 1
    assert saved["disabled_devices"] == [DeviceConfig.model_validate(future).model_dump(mode="json")]
    # Without the profile list (tests, tools) nothing is set aside
    assert [d.id for d in ConfigStore(tmp_path).load().devices] == ["pv", "new"]


def test_old_heat_pump_fields_survive(tmp_path: Path) -> None:
    """Fields of the former heat pump control are not used any more, but stay in the file for older versions."""
    import json

    from sunflow.config.models import CONFIG_VERSION

    season = {"source": "dates", "active": False}
    flex = {"strategy": "cost", "heating_mode": "off", "summer_mode": "pv_only", "manual_max_h": 12}
    stored = {"version": CONFIG_VERSION, "heating_season": season, "planning": {"rod": flex}}
    (tmp_path / "config.json").write_text(json.dumps(stored))
    store = ConfigStore(tmp_path)

    config = store.load()
    store.save(config)

    assert config.flex_of("rod").strategy == "cost"
    saved = json.loads((tmp_path / "config.json").read_text())
    assert saved["heating_season"] == season
    assert {k: saved["planning"]["rod"][k] for k in flex} == flex
