"""Tests for finding optimizers, assigning them to strings and placing them on the roof."""

from pathlib import Path
from typing import Any

import pytest
from sunflow.config.models import (
    DeviceConfig,
    OptimizerPlacement,
    OptimizerSettings,
    SunflowConfig,
)
from sunflow.devices import optimizers as module
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import load_profiles, load_schema

HUAWEI_KEYS = ("output_power", "input_voltage", "input_current", "output_voltage", "output_current", "temperature", "accumulated_energy_yield")
TIGO_KEYS = ("power", "voltage_in", "current", "voltage_out", "temperature", "pwm", "energy_today", "energy_total")
REPO = Path(__file__).resolve().parents[1]
LIBRARY = load_profiles(REPO / "profiles", load_schema(REPO / "schema"), REPO / "schema")
HUAWEI = "huawei-entry"
TIGO = "tigo-entry"


def _snapshot() -> Snapshot:
    devices = [
        {"id": "inv", "name": "Inverter", "identifiers": [["huawei_solar", "HV1"]], "config_entries": [HUAWEI]},
        {"id": "o2", "name": "JV22B2", "identifiers": [["huawei_solar", "JV22B2"]], "via_device_id": "inv", "config_entries": [HUAWEI]},
        {"id": "o1", "name": "JV22B1", "identifiers": [["huawei_solar", "JV22B1"]], "via_device_id": "inv", "config_entries": [HUAWEI]},
        {"id": "a2", "name": "Tigo Optimizer A2", "identifiers": [["tigo_rs485", "e_A2"]], "config_entries": [TIGO]},
        {"id": "b1", "name": "Tigo Optimizer B1", "identifiers": [["tigo_rs485", "e_B1"]], "config_entries": [TIGO]},
        {"id": "x", "name": "Tigo Optimizer Garage", "identifiers": [["tigo_rs485", "e_Garage"]], "config_entries": [TIGO]},
        # Sum of string A (tigo_rs485 1.1.0), no optimizer
        {"id": "sa", "name": "Tigo String A", "identifiers": [["tigo_rs485", "e_group_string:A"]], "config_entries": [TIGO]},
    ]
    entities, states = [], {}
    # The inverter has an input power but is no optimizer
    entities.append({"entity_id": "sensor.inv_input_power", "unique_id": "HV1_input_power", "device_id": "inv"})
    for device, keys in (("o1", HUAWEI_KEYS), ("o2", HUAWEI_KEYS), ("a2", TIGO_KEYS), ("b1", TIGO_KEYS), ("x", TIGO_KEYS), ("sa", ("power", "energy_today"))):
        for key in keys:
            entity_id = f"sensor.{device}_{key}"
            entities.append({"entity_id": entity_id, "unique_id": f"{device.upper()}_{key}", "device_id": device})
            states[entity_id] = {"state": "300" if "power" in key else "40", "attributes": {}}
            if "energy" in key:
                today = key == "energy_today"
                states[entity_id] = {"state": "1.5" if today else "812", "attributes": {"unit_of_measurement": "kWh"}}
    states["sensor.o1_output_power"] = {"state": "0.31", "attributes": {"unit_of_measurement": "kW"}}
    return Snapshot(entries=[], devices=devices, entities=entities, states=states, energy_prefs=None)


def _strings(huawei_in_use: tuple[bool, bool] = (True, False)) -> list[dict[str, Any]]:
    return [
        {"key": f"hw:{i}", "device_id": "hw", "ha_device_id": "inv", "in_use": huawei_in_use[i - 1]} for i in (1, 2)
    ] + [{"key": f"sofar:{i}", "device_id": "sofar", "ha_device_id": "sof", "in_use": True} for i in (1, 2)]


def _found(config: SunflowConfig, monkeypatch: pytest.MonkeyPatch, strings: list[dict[str, Any]]) -> dict[str, module.Optimizer]:
    monkeypatch.setattr(module, "plant_strings", lambda *_: strings)
    if config.optimizer_settings.entries is None:
        config.optimizer_settings.entries = [HUAWEI, TIGO]
    found, _ = module.optimizers(config, LIBRARY, _snapshot())
    return {o.label: o for o in found}


def test_discovers_huawei_and_tigo_optimizers() -> None:
    """Sub-devices with optimizer values; "_power" does not take "_output_power"."""
    found = module.discover(_snapshot(), LIBRARY)

    huawei, tigo = "huawei_solar/optimizer", "tigo_rs485/optimizer"
    assert [(o.source, o.label) for o in found] == [
        (huawei, "JV22B1"), (huawei, "JV22B2"), (tigo, "A2"), (tigo, "B1"), (tigo, "Garage"),
    ]
    assert found[0].entities["power"] == "sensor.o1_output_power"
    assert found[2].entities["current_in"] == "sensor.a2_current"


def test_yield_per_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tigo reports today's and the total yield, Huawei the total; both in Wh."""
    found = _found(SunflowConfig(), monkeypatch, _strings())

    assert found["A2"].values["energy_today"] == pytest.approx(1_500)
    assert found["A2"].values["energy_total"] == pytest.approx(812_000)
    assert found["JV22B1"].values["energy_total"] == pytest.approx(812_000)
    assert "energy_today" not in found["JV22B1"].values


@pytest.mark.parametrize(
    ("in_use", "expected"),
    [
        pytest.param((True, False), "hw:1", id="one-string-in-use"),
        # Both in use: the integration does not tell which string
        pytest.param((True, True), None, id="unknown-string"),
    ],
)
def test_proposes_strings_and_positions(monkeypatch: pytest.MonkeyPatch, in_use: tuple[bool, bool], expected: str | None) -> None:
    """Huawei by the string in use; Tigo by its label "A2": string A of the plant without own optimizers, module 2."""
    found = _found(SunflowConfig(), monkeypatch, _strings(in_use))

    assert (found["JV22B1"].string, found["JV22B1"].col, found["JV22B2"].col) == (expected, 0, 1)
    assert (found["A2"].string, found["A2"].row, found["A2"].col) == ("sofar:1", 0, 1)
    assert found["B1"].string == "sofar:2"
    assert found["Garage"].string is None
    assert found["JV22B1"].values["power"] == pytest.approx(310)
    assert found["JV22B1"].string_auto


def test_placements_win_over_the_proposal(monkeypatch: pytest.MonkeyPatch) -> None:
    """A chosen string, "" for none, a position and a name are kept."""
    config = SunflowConfig(
        devices=[DeviceConfig(id="sofar", ha_device_id="sof", profile="p", profile_version=1, name="Sofar")],
        optimizer_settings=OptimizerSettings(placements=[
            OptimizerPlacement(ha_device_id="a2", string="sofar:2", row=1, col=3, name="Süd 5", rotated=True),
            OptimizerPlacement(ha_device_id="o1", string=""),
        ]),
    )
    found = _found(config, monkeypatch, _strings())

    assert (found["A2"].string, found["A2"].row, found["A2"].col, found["A2"].name, found["A2"].string_auto) == ("sofar:2", 1, 3, "Süd 5", False)
    assert found["A2"].rotated
    assert not found["B1"].rotated
    assert found["JV22B1"].string is None


def test_proposed_places_do_not_cover_placed_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    """A module put on the place another one is proposed for pushes that one aside."""
    config = SunflowConfig(optimizer_settings=OptimizerSettings(placements=[OptimizerPlacement(ha_device_id="o2", row=0, col=0)]))
    found = _found(config, monkeypatch, _strings())

    assert {(o.row, o.col) for o in (found["JV22B1"], found["JV22B2"])} == {(0, 0), (0, 1)}


async def test_layout_separators_are_stored(tmp_path: Path) -> None:
    """Separators between rows and places are kept per string."""
    from types import SimpleNamespace

    from sunflow.api.optimizers import set_optimizers
    from sunflow.config.models import StringLayout
    from sunflow.config.store import ConfigStore

    store = ConfigStore(tmp_path)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(store=store)))

    await set_optimizers(request, OptimizerSettings(layouts={"sofar:1": StringLayout(row_breaks=[2], col_breaks=[3, 5])}))

    assert ConfigStore(tmp_path).load().optimizer_settings.layouts["sofar:1"] == StringLayout(row_breaks=[2], col_breaks=[3, 5])


@pytest.mark.parametrize(
    ("settings", "labels"),
    [
        pytest.param(OptimizerSettings(), [], id="nothing-taken-over"),
        pytest.param(OptimizerSettings(entries=[TIGO]), ["A2", "B1", "Garage"], id="tigo-only"),
        # Before the choice existed: the integrations with placed optimizers
        pytest.param(
            OptimizerSettings(placements=[OptimizerPlacement(ha_device_id="o1", row=0, col=0)]), ["JV22B1", "JV22B2"],
            id="placed-before",
        ),
    ],
)
def test_only_taken_over_integrations_count(
    monkeypatch: pytest.MonkeyPatch, settings: OptimizerSettings, labels: list[str]
) -> None:
    """Optimizers only count once their integration was taken over under "Geräte"."""
    monkeypatch.setattr(module, "plant_strings", lambda *_: _strings())

    found, _ = module.optimizers(SunflowConfig(optimizer_settings=settings), LIBRARY, _snapshot())

    assert sorted(o.label for o in found) == labels


SOLAREDGE = "se-entry"


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        pytest.param("1.2.5", ("se:2", 0, 4), id="layout-name"),
        pytest.param("Modul 1.1.03", ("se:1", 0, 2), id="with-prefix-and-zeros"),
        # A name the portal was given by hand: placed by order, string by choice
        pytest.param("Garage", (None, 0, 0), id="free-name"),
    ],
)
def test_solaredge_optimizers_by_layout_name(monkeypatch: pytest.MonkeyPatch, label: str, expected: tuple[str | None, int, int]) -> None:
    """solaredgeoptimizers: one device per optimizer below its own inverter device; the layout name places it."""
    devices = [
        {"id": "seinv", "name": "SE10K", "identifiers": [["solaredgeoptimizers", "7E1"]], "config_entries": [SOLAREDGE]},
        {"id": "opt", "name": label, "identifiers": [["solaredgeoptimizers", "S1"]], "via_device_id": "seinv", "config_entries": [SOLAREDGE]},
    ]
    keys = {"Power": "312", "Voltage": "38.1", "Current": "8.2", "Optimizer_voltage": "40.2", "Lifetime_energy": "812"}
    snapshot = Snapshot(
        entries=[], devices=devices,
        entities=[{"entity_id": f"sensor.{k.lower()}_{label}", "unique_id": f"S1_{k}", "device_id": "opt"} for k in keys],
        states={f"sensor.{k.lower()}_{label}": {"state": v, "attributes": {}} for k, v in keys.items()}, energy_prefs=None,
    )
    monkeypatch.setattr(module, "plant_strings", lambda *_: [{"key": f"se:{i}", "device_id": "se", "ha_device_id": "inv", "in_use": True} for i in (1, 2)])
    config = SunflowConfig()
    config.optimizer_settings.entries = [SOLAREDGE]

    [found], _ = module.optimizers(config, LIBRARY, snapshot)

    assert (found.string, found.row, found.col) == expected
    assert (found.values["power"], found.values["voltage_in"], found.values["voltage_out"]) == (312.0, 38.1, 40.2)
