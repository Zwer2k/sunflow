"""go-e Charger V4 announcing itself over MQTT: current by topic, phases, recommendation of the better integration."""

from typing import Any

import pytest
from sunflow.config.models import DeviceConfig
from sunflow.control.controller import current_phases, device_variables
from sunflow.devices.discovery import Snapshot, discover
from sunflow.devices.executor import plan_charge
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.recommendation import recommendation
from sunflow.devices.resolver import preview

STATES = {
    "sensor.power_total": ("7200.5", "W"), "sensor.car_state": ("WaitCar", None), "sensor.energy_charged": ("16414.67", "Wh"),
    "sensor.allowed_charge_current": ("10", "A"), "number.set_max_ampere_limit": ("24", "A"),
    "select.force_state": ("Neutral", None), "select.phase_switch_mode": ("Force_1", None),
}
DEVICE = DeviceConfig(id="wb", ha_device_id="box", profile="mqtt/goe_v4", profile_version=1, name="Wallbox")


def _snapshot(manufacturer: str = "go-e", domains: tuple[str, ...] = ("mqtt",), **states: str) -> Snapshot:
    values = {e: (states.get(e.split(".")[1], value), unit) for e, (value, unit) in STATES.items()}
    return Snapshot(
        entries=[{"entry_id": d, "domain": d, "title": d, "state": "loaded"} for d in domains],
        devices=[{
            "id": "box", "name": "Wallbox", "manufacturer": manufacturer, "model": "go-eCharger_V4", "config_entries": ["mqtt"],
            "identifiers": [["mqtt", "go-e_123456"]], "serial_number": "123456", "via_device_id": None,
        }],
        entities=[
            {"entity_id": e, "unique_id": f"go-e_123456_{e.split('.')[1]}", "device_id": "box", "config_entry_id": "mqtt"} for e in values
        ],
        states={e: {"state": v, "attributes": {"unit_of_measurement": u} if u else {}} for e, (v, u) in values.items()},
        energy_prefs=None,
    )


@pytest.mark.parametrize(
    ("manufacturer", "profile"),
    [
        pytest.param("go-e", "mqtt/goe_v4", id="go-e"),
        # A bridge publishing another charger with the same names does not listen on go-e's topics
        pytest.param("Fronius", None, id="other-manufacturer"),
    ],
)
def test_only_a_goe_is_recognized(library: ProfileLibrary, manufacturer: str, profile: str | None) -> None:
    (integration,) = discover(_snapshot(manufacturer), library)

    assert integration.devices[0].profile == profile


@pytest.mark.parametrize(
    ("state", "connected"),
    [
        pytest.param("Idle", "off", id="no-car"),
        pytest.param("WaitCar", "on", id="car-waits"),
        pytest.param("Charging", "on", id="charging"),
        pytest.param("Complete", "on", id="full"),
        pytest.param("Error", "off", id="error"),
    ],
)
def test_reads_power_and_car(library: ProfileLibrary, state: str, connected: str) -> None:
    roles = {r.role: r for r in preview(library.profiles["mqtt/goe_v4"], _snapshot(car_state=state), "box", {})}

    assert (roles["charge_power"].value, roles["connected"].raw_state) == (7200.5, connected)
    assert roles["charged_energy"].value == 16414.67


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        pytest.param("charge", [("mqtt.publish", {"topic": "go-eCharger/123456/amp/set", "payload": 10}),
                                ("select.select_option", {"option": "On"})], id="charge"),
        pytest.param("stop", [("select.select_option", {"option": "Off"})], id="stop"),
        # The largest current of the installation: the one set before cannot be read
        pytest.param("release", [("mqtt.publish", {"topic": "go-eCharger/123456/amp/set", "payload": 24}),
                                 ("select.select_option", {"option": "Neutral"})], id="release"),
    ],
)
def test_current_goes_to_the_topic_never_to_the_installation_limit(
    library: ProfileLibrary, action: str, expected: list[tuple[str, dict[str, Any]]]
) -> None:
    profile, snapshot = library.profiles["mqtt/goe_v4"], _snapshot()

    calls = plan_charge(profile, action, {}, device_variables(profile, DEVICE, snapshot) | {"current_a": 10}, snapshot.entities)

    assert [(f"{c.domain}.{c.service}", c.data) for c in calls] == expected


@pytest.mark.parametrize(
    ("option", "phases"),
    [
        pytest.param("Force_1", 1, id="one"),
        pytest.param("Force_3", 3, id="three"),
        # The charger's own switching: the phases of the connection
        pytest.param("Auto", 3, id="auto"),
    ],
)
def test_phase_mode_is_read_by_the_names_of_the_profile(library: ProfileLibrary, option: str, phases: int) -> None:
    assert current_phases(library.profiles["mqtt/goe_v4"], DEVICE, _snapshot(phase_switch_mode=option), {"phases": 3}) == phases


@pytest.mark.parametrize(
    ("domains", "part"),
    [
        pytest.param(("mqtt",), "Binde dieses Gerät besser", id="integration-missing"),
        pytest.param(("mqtt", "goecharger_mqtt"), "Übernimm es nur dort", id="integration-there"),
    ],
)
def test_recommends_the_integration_that_can_do_more(library: ProfileLibrary, domains: tuple[str, ...], part: str) -> None:
    found = recommendation(library, _snapshot(domains=domains), "mqtt/goe_v4")

    assert found is not None
    assert part in (found["text"] or "")
    assert found["url"] == "https://github.com/syssi/homeassistant-goecharger-mqtt"
    assert recommendation(library, _snapshot(domains=domains), "goecharger_mqtt/charger") is None


def test_recommended_profiles_exist(library: ProfileLibrary) -> None:
    targets = {p["recommends"]["profile"] for p in library.profiles.values() if "recommends" in p}

    assert targets <= set(library.profiles)
