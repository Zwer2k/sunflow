"""The heat pump of the integration Daikin Heat Pump Control: recognized, its further devices (water side,
UART) and the chosen sources, compatibility and link status (design/heat_pump_device.md, 1)."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from heat_pump_node import PROFILE, Node, infos, snapshot
import pytest
from sunflow.analysis.summary import build_summary
from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.control.journal import ControlJournal
from sunflow.devices.discovery import discover
from sunflow.devices.profiles import ProfileLibrary
from sunflow.heat_pump.compat import check_compatibility
from sunflow.devices.resolver import bind_device_roles, named_devices
from sunflow.heat_pump.link import HeatPumpLinks

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)


def _profile(library: ProfileLibrary) -> dict[str, Any]:
    return library.profiles[PROFILE]


# Recognized


@pytest.mark.parametrize("uart", [pytest.param(False, id="can_only"), pytest.param(True, id="with_uart")])
def test_the_can_device_is_recognized_below_its_bridge(library: ProfileLibrary, uart: bool) -> None:
    """The CAN device gets the profile; the bridge is no unrecognized device, the UART device hangs below it."""
    node = Node(uart=uart)

    [integration] = discover(snapshot(node), library)

    devices = {d.device_id: d for d in integration.devices}
    assert integration.supported
    assert devices[node.device_id].profile == PROFILE
    assert devices[node.device_id].capabilities == ["heat_pump"]
    # Sunflow writes the set value: controllable, though no battery or switch capability says so
    assert devices[node.device_id].writes
    bridge = devices[node.bridge_id]
    assert (bridge.profile, bridge.mismatch) == (None, None)
    assert [(c.device_id, c.companion_of) for c in bridge.components] == ([(node.uart_id, PROFILE)] if uart else [])
    # The water side is read with the heat pump: no device of its own, not "not recognized"
    water = devices[node.water_id]
    assert (water.profile, water.companion_of, water.mismatch) == (None, PROFILE, None)


def test_a_bridge_of_its_own_for_the_uart_device_is_no_unrecognized_device(library: ProfileLibrary) -> None:
    """CAN and UART on two ESPs: each bus device below its own bridge; neither bridge counts as not recognized."""
    node = Node(uart=True)
    snap = snapshot(node)
    uart_bridge = {**next(d for d in snap.devices if d["id"] == node.bridge_id), "id": "uart_bridge", "model": "UART bridge"}
    devices = [d | {"via_device_id": "uart_bridge"} if d["id"] == node.uart_id else d for d in snap.devices]
    entities = [*snap.entities, {**snap.entities[0], "entity_id": "sensor.daikin_bridge_uart_wifi", "device_id": "uart_bridge",
                                 "unique_id": f"{node.entry_id}_aabbcc_wifi_signal"}]

    [integration] = discover(replace(snap, devices=[*devices, uart_bridge], entities=entities), library)

    by_id = {d.device_id: d for d in integration.devices}
    assert by_id[node.device_id].profile == PROFILE
    assert (by_id["uart_bridge"].mismatch, [c.device_id for c in by_id["uart_bridge"].components]) == (None, [node.uart_id])
    assert by_id[node.bridge_id].mismatch is None


def test_a_disabled_entity_is_enabled_on_adding(library: ProfileLibrary) -> None:
    node = Node()
    node.disabled.add(node.entity_id("bypass_valve"))

    [integration] = discover(snapshot(node), library)

    device = next(d for d in integration.devices if d.device_id == node.device_id)
    assert device.disabled_entities == [node.entity_id("bypass_valve")]


# Further devices and sources


def test_further_devices_of_the_same_entry(library: ProfileLibrary) -> None:
    node = Node(uart=True)
    other = Node(entry_id="other", device_id="other_can", uart=True)
    snap = snapshot(node, other)

    assert named_devices(_profile(library), snap, node.device_id) == {"water": node.water_id, "uart": node.uart_id}
    bindings, devices = bind_device_roles(_profile(library), snap, node.device_id)
    assert (bindings["heat_power"], devices["heat_power"]) == (node.entity_id("thermal_power"), node.water_id)
    assert bindings["flow_temperature_max"] == node.entity_id("tv_max")
    assert (bindings["flow_temperature_uart"], bindings["compressor_speed"]) == (node.entity_id("tv", "uart"), node.entity_id("inv_freq", "uart"))
    assert named_devices(_profile(library), snapshot(Node()), "dev_can") == {"water": "dev_can_water", "uart": None}


def test_two_uart_devices_in_one_entry_are_none(library: ProfileLibrary) -> None:
    node = Node(uart=True)
    snap = snapshot(node)
    second = {**next(d for d in snap.devices if d["id"] == node.uart_id), "id": "second_uart"}

    assert named_devices(_profile(library), replace(snap, devices=[*snap.devices, second]), node.device_id)["uart"] is None


@pytest.mark.parametrize(
    ("sources", "bound"),
    [
        pytest.param({}, {"flow_temperature": ("tv", "can"), "return_temperature": ("tr", "can"), "flow_temperature_bh": ("tvbh", "can")}, id="can"),
        pytest.param(
            {"return": "uart", "tvbh": "uart"},
            {"flow_temperature": ("tv", "can"), "return_temperature": ("tr", "uart"), "flow_temperature_bh": ("tv_bh", "uart")},
            id="return-and-tvbh-from-uart",
        ),
        pytest.param({"flow": "uart"}, {"flow_temperature": ("tv", "uart")}, id="flow-from-uart"),
    ],
)
def test_tv_tr_tvbh_follow_the_sources_chosen_in_the_integration(
    library: ProfileLibrary, sources: dict[str, str], bound: dict[str, tuple[str, str]]
) -> None:
    node = Node(uart=True)
    node.sources |= sources

    bindings, _ = bind_device_roles(_profile(library), snapshot(node), node.device_id)

    assert {role: bindings[role] for role in bound} == {role: node.entity_id(key, bus) for role, (key, bus) in bound.items()}


def test_a_source_on_a_missing_uart_device_binds_nothing(library: ProfileLibrary) -> None:
    node = Node()
    node.sources["return"] = "uart"

    bindings, _ = bind_device_roles(_profile(library), snapshot(node), node.device_id)

    assert bindings["return_temperature"] is None


# Compatibility


def test_compatible_as_the_integration_reports_it(library: ProfileLibrary) -> None:
    # Without the UART device its roles are left out, not reported
    assert check_compatibility(_profile(library), infos(_profile(library))).problems == ()
    assert check_compatibility(_profile(library), infos(_profile(library), Node(uart=True))).problems == ()


def test_without_the_water_side_its_roles_are_missing(library: ProfileLibrary) -> None:
    node = Node()
    snap = snapshot(node)
    snap = replace(snap, devices=[d for d in snap.devices if d["id"] != node.water_id])
    from sunflow.heat_pump.entities import role_infos  # noqa: PLC0415

    found = role_infos(_profile(library), snap, node.device_id, bind_device_roles(_profile(library), snap, node.device_id)[0])
    problems = {p.role: p.reason for p in check_compatibility(_profile(library), found).problems}

    assert problems == {"heat_power": "Schlüssel thermal_power fehlt", "flow_temperature_max": "Schlüssel tv_max fehlt"}


@pytest.mark.parametrize(
    ("attributes", "role", "reason"),
    [
        pytest.param(
            {"max_target_flow_temp": {"unit_of_measurement": "°C", "min": 30, "max": 90, "step": 0.1}},
            "max_flow_setpoint", "Schlüssel max_target_flow_temp: Bereich 30–90 deckt 25–40 nicht ab", id="range",
        ),
        pytest.param(
            {"max_target_flow_temp": {"unit_of_measurement": "°C", "min": 20, "max": 90, "step": 1}},
            "max_flow_setpoint", "Schrittweite von number.daikin_can_max_target_flow_temp zu grob (1 K, höchstens 0,5 K)", id="step",
        ),
        pytest.param({"tv": {"unit_of_measurement": "K"}}, "flow_temperature", "Schlüssel tv hat die Einheit K statt °C", id="unit"),
        pytest.param(
            {"mode_of_operating": {"options": ["standby", "heating", "cooling", "defrosting"]}},
            "activity", "Schlüssel mode_of_operating: Auswahlwerte fehlen: hot_water", id="state",
        ),
    ],
)
def test_incompatible_entities(library: ProfileLibrary, attributes: dict[str, Any], role: str, reason: str) -> None:
    [problem] = check_compatibility(_profile(library), infos(_profile(library), **attributes)).problems

    assert (problem.role, problem.optional, problem.reason) == (role, False, reason)


def test_missing_and_disabled_entities(library: ProfileLibrary) -> None:
    node = Node()
    del node.can["hk_function"]
    node.disabled.add(node.entity_id("tv"))
    del node.can["ta2"]

    problems = {p.role: p for p in check_compatibility(_profile(library), infos(_profile(library), node)).problems}

    assert problems["strategy_select"].reason == "Schlüssel hk_function fehlt"
    assert problems["flow_temperature"].reason == "sensor.daikin_can_tv ist in Home Assistant deaktiviert"
    assert (problems["outside_temperature_unit"].optional, len(problems)) == (True, 3)


# Link status


class Links:
    """HeatPumpLinks on one configured heat pump with its journal."""

    def __init__(self, tmp_path: Path, library: ProfileLibrary, node: Node) -> None:
        self.library, self.node = library, node
        self.journal = ControlJournal(tmp_path)
        self.links = HeatPumpLinks(self.journal)
        self.config = SunflowConfig(
            devices=[DeviceConfig(id="hp", ha_device_id=node.device_id, profile=PROFILE, profile_version=2, name="Daikin CAN")]
        )

    def check(self, state: str = "1", **changes: Any) -> dict[str, Any]:
        snap = snapshot(self.node, state=state)
        self.links.check(self.config, self.library.profiles, replace(snap, **changes), NOW)
        return self.links.status()["hp"]

    def notes(self) -> list[str]:
        return [e["reason"] for e in reversed(self.journal.entries(NOW.replace(hour=0), "hp"))]


def test_link_status(tmp_path: Path, library: ProfileLibrary) -> None:
    links = Links(tmp_path, library, Node())

    assert links.check()["status"] == "compatible" and links.links.usable("hp")
    # A first check that finds everything in order is no news
    assert links.notes() == []
    assert links.check(state="unavailable")["status"] == "unavailable" and not links.links.usable("hp")
    assert links.check(devices=[])["status"] == "not_found"
    assert links.notes() == ["Home-Assistant-Gerät nicht gefunden – bitte die Wärmepumpe neu übernehmen."]
    links.node.can["max_target_flow_temp"]["step"] = 1
    incompatible = links.check()
    links.check()
    assert incompatible["status"] == "incompatible" and not links.links.usable("hp")
    assert links.notes()[1:] == [
        "Nicht kompatibel – Sunflow nutzt das Gerät nicht: Schrittweite von number.daikin_can_max_target_flow_temp zu grob (1 K, höchstens 0,5 K)",
    ]
    links.node.can["max_target_flow_temp"]["step"] = 0.1
    assert links.check()["status"] == "compatible"
    assert links.notes()[-1] == "Kompatibel"


def test_summary_names_the_link_and_devices_left_out(tmp_path: Path, library: ProfileLibrary) -> None:
    links = Links(tmp_path, library, Node())
    links.node.can["max_target_flow_temp"]["step"] = 1
    status = links.check()
    store = ConfigStore(tmp_path / "config", lambda: library.profiles)
    future = DeviceConfig(id="new", ha_device_id="x", profile="vendor/newer", profile_version=1, name="Neu")
    store.save(SunflowConfig(devices=[*links.config.devices, future]))

    summary = build_summary(store.load(), library.profiles, link_status={"hp": status})

    messages = [i.message for i in summary.issues]
    assert any(m.startswith("Daikin CAN: nicht kompatibel – Schrittweite") for m in messages)
    assert (
        "Neu: Profil vendor/newer gibt es in dieser Version nicht – das Gerät bleibt unberücksichtigt; "
        "bei Bedarf neu übernehmen."
    ) in messages
