"""The list of supported devices: every profile describes itself, and the docs agree with the profiles."""

import re
from pathlib import Path
from typing import Any

import pytest
from sunflow.devices.catalog import catalog
from sunflow.devices.discovery import Snapshot, match_problems
from sunflow.devices.profiles import ProfileLibrary

ROOT = Path(__file__).resolve().parents[1]
# Described in their own sections of the docs, not in a table
IN_PROSE = {"huawei_solar/optimizer", "tigo_rs485/optimizer", "solaredgeoptimizers/optimizer"}
MARKS = {"✅": "hardware", "🧪": "simulated"}


def _all(library: ProfileLibrary) -> dict[str, dict[str, Any]]:
    return library.profiles | library.vehicles | library.optimizers | library.battery_modules


def _rows(path: Path) -> dict[str, dict[str, str]]:
    """Table rows of the docs by the profile id they name, as column -> cell."""
    rows, header = {}, None
    for line in path.read_text().splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if set(line) <= set("|- "):
            continue
        if header is None:
            header = cells
            continue
        for profile in re.findall(r"`([a-z0-9_]+/[a-z0-9_]+)`", line):
            rows[profile] = dict(zip(header, cells, strict=False))
    return rows


def test_every_profile_describes_itself(library: ProfileLibrary) -> None:
    """Name, source and tests for the list; a HACS integration with its repository."""
    problems = {
        p: missing
        for p, spec in _all(library).items()
        if (missing := [k for k in ("name", "source", "verified") if k not in spec]
            + (["repo"] if spec.get("source", {}).get("kind") == "hacs" and "repo" not in spec["source"] else [])
            + (["no repo"] if spec.get("source", {}).get("kind") != "hacs" and "repo" in spec.get("source", {}) else []))
    }

    assert problems == {}


@pytest.mark.parametrize(
    ("docs", "measured", "controlled", "tested"),
    [
        pytest.param("docs/geraete.md", "Messen geprüft", "Steuern geprüft", "geprüft", id="de"),
        pytest.param("docs/en/devices.md", "Measuring tested", "Control tested", "Verified", id="en"),
    ],
)
def test_docs_agree_with_the_profiles(library: ProfileLibrary, docs: str, measured: str, controlled: str, tested: str) -> None:
    """Every profile is in the docs, with the test marks of its profile (✅ hardware, 🧪 simulated, else none)."""
    rows = _rows(ROOT / docs)
    profiles = _all(library)

    assert sorted(set(profiles) - set(rows) - IN_PROSE) == []
    wrong = {}
    for profile, row in rows.items():
        verified = profiles[profile].get("verified", {})
        for column, aspect in ((measured, "measure"), (controlled, "control"), (tested, "measure")):
            if column in row and verified.get(aspect) != MARKS.get(row[column][:1], "none"):
                wrong[f"{profile} {aspect}"] = (row[column], verified.get(aspect))
    assert wrong == {}


SNAPSHOT = Snapshot(
    entries=[{"entry_id": "e1", "domain": "goecharger_mqtt"}], devices=[], entities=[], states={}, energy_prefs=None,
    integration_names={"goecharger_mqtt": "go-e Charger (MQTT)"},
)


@pytest.mark.parametrize(
    ("profile", "used", "expected"),
    [
        pytest.param("goecharger_mqtt/charger", set(), ("loadpoints", "installed", "https://github.com/syssi/homeassistant-goecharger-mqtt"), id="installed"),
        pytest.param("goecharger_mqtt/charger", {"goecharger_mqtt/charger"}, ("loadpoints", "used", "https://github.com/syssi/homeassistant-goecharger-mqtt"), id="used"),
        pytest.param("peblar/charger", set(), ("loadpoints", "missing", "https://www.home-assistant.io/integrations/peblar"), id="core-missing"),
        # Sunflow connects itself: nothing to install
        pytest.param("modbus/keba_p30", set(), ("loadpoints", "available", None), id="direct"),
        pytest.param("daikin_heat_pump_control/rocon", set(), ("heat_pumps", "missing", "https://github.com/wrfz/daikin-heat-pump-control"), id="heat-pump"),
        pytest.param("tesla_fleet/vehicle", set(), ("vehicles", "missing", "https://www.home-assistant.io/integrations/tesla_fleet"), id="vehicle"),
    ],
)
def test_catalog_status(library: ProfileLibrary, profile: str, used: set[str], expected: tuple[str, str, str | None]) -> None:
    """Class, status here and where the integration is described."""
    entry = next(e for e in catalog(library, SNAPSHOT, used) if e["profile"] == profile)

    assert (entry["class"], entry["status"], entry["url"]) == expected


@pytest.mark.parametrize(
    ("model", "keys", "expected"),
    [
        # A Sofar profile needs its control entities: shown as missing, maybe only disabled
        pytest.param("HYD 6000-EP", ["sofar_battery_power_total"], {"conditions": []}, id="missing-keys"),
    ],
)
def test_why_a_device_is_not_recognized(library: ProfileLibrary, model: str, keys: list[str], expected: dict[str, Any]) -> None:
    """The closest profile of the integration and what the device lacks for it."""
    entities = [{"entity_id": f"sensor.{k}", "unique_id": k} for k in keys]

    problems = match_problems(library, "solax_modbus", {"manufacturer": "Sofar", "model": model}, entities, True)

    assert problems is not None
    assert problems["conditions"] == expected["conditions"]
    assert problems["missing_keys"]


def test_heat_pump_features(library: ProfileLibrary) -> None:
    """The heat pump is measured and its flow is controlled."""
    from sunflow.devices.catalog import features  # noqa: PLC0415

    assert features(library.profiles["daikin_heat_pump_control/rocon"]) == ["measure", "heat_pump_control"]
