"""Tests for the setup summary."""

import pytest
from sunflow.analysis.summary import (
    STEP_DEVICES,
    STEP_SOURCES,
    build_summary,
    values_not_found,
)
from sunflow.config.models import (
    DeviceConfig,
    FeedIn,
    ForecastPlane,
    MeasuredBy,
    MigrationNotes,
    SunflowConfig,
    TariffConfig,
)
from sunflow.devices.discovery import Snapshot
from sunflow.devices.profiles import ProfileLibrary


def _complete_config() -> SunflowConfig:
    sofar = DeviceConfig(
        id="sofar",
        ha_device_id="d_inv",
        profile="solax_modbus/sofar",
        profile_version=1,
        name="Sofar",
        parameters={"max_charge": 6000, "max_discharge": 6000},
    )
    huawei = DeviceConfig(
        id="huawei",
        ha_device_id="d_hw",
        profile="huawei_solar/pv_only",
        profile_version=2,
        name="Huawei",
    )
    return SunflowConfig(
        devices=[sofar, huawei],
        feed_in={
            "sofar": FeedIn(model="eeg_fixed", rate_ct_per_kwh=8.2),
            "huawei": FeedIn(model="eeg_fixed", rate_ct_per_kwh=7.9),
        },
        measured_by={"huawei": MeasuredBy(device_id="sofar", role="pv_ext_power")},
        tariff=TariffConfig(import_entity_id="sensor.price"),
        forecast_planes=[
            ForecastPlane(source="solcast", ref="a", name="Nord-Ost", device_id="sofar"),
            ForecastPlane(source="solcast", ref="b", name="Süd-Ost", device_id="huawei"),
        ],
    )


def test_complete_setup(library: ProfileLibrary) -> None:
    """A complete setup only reports the pending device test."""
    summary = build_summary(_complete_config(), library.profiles)

    assert summary.can_complete
    assert [i.level for i in summary.issues] == ["info"]
    assert summary.devices[1]["measured_by"] == "Sofar"
    assert summary.forecast_planes == [{"name": "Nord-Ost", "plant": "Sofar"}, {"name": "Süd-Ost", "plant": "Huawei"}]


def test_empty_setup(library: ProfileLibrary) -> None:
    """Only a missing device blocks completion; a missing price is a warning."""
    summary = build_summary(SunflowConfig(), library.profiles)

    assert not summary.can_complete
    assert {(i.level, i.step) for i in summary.issues} == {("error", STEP_DEVICES), ("warning", STEP_SOURCES)}


def test_minimal_setup_can_complete(library: ProfileLibrary) -> None:
    """A device with a fixed price and no forecast can still be completed."""
    config = _complete_config()
    config.tariff = TariffConfig(fixed_price_ct=30)
    config.forecast_planes = []

    summary = build_summary(config, library.profiles)

    assert summary.can_complete
    assert not any(i.level == "error" for i in summary.issues)
    assert any("PV-Prognose" in i.message for i in summary.issues if i.level == "warning")


def test_open_items_are_warnings(library: ProfileLibrary) -> None:
    """Defaults, missing feed-in, link and plane assignment are warnings."""
    config = _complete_config()
    config.devices[0].parameters = {}
    config.feed_in.pop("huawei")
    config.measured_by.pop("huawei")
    config.forecast_planes[1].device_id = None

    summary = build_summary(config, library.profiles)

    assert summary.can_complete
    warnings = [i.message for i in summary.issues if i.level == "warning"]
    assert len(warnings) == 4


def test_notes_of_the_update(library: ProfileLibrary) -> None:
    """What an update changed is shown until the user has dealt with it: the removed heat pump (until a new one is
    set up), the rod whose control was switched off (until switched on again), a missing copy of the recording."""
    config = _complete_config()
    rod = config.devices[0]
    config.migration_notes = MigrationNotes(removed_heat_pumps=["Wärmepumpe"], paused_rods=[rod.id])
    config.control.devices[rod.id] = False

    messages = [i.message for i in build_summary(config, library.profiles, backup_error="disk full").issues]

    assert any("Wärmepumpe wurde entfernt" in m and "config.v4.json" in m for m in messages)
    assert any(m.startswith(f"{rod.name}: Sunflow steuert den Heizstab nicht mehr") for m in messages)
    assert any("keine Kopie der Aufzeichnung" in m and "disk full" in m for m in messages)
    config.control.devices[rod.id] = True
    assert not any("Heizstab" in i.message for i in build_summary(config, library.profiles).issues)


HUAWEI_KEYS = ("active_power", "input_power", "daily_yield_energy", "device_status")


@pytest.mark.parametrize(
    ("version", "disabled", "missing"),
    [
        pytest.param(1, None, {}, id="older-version-all-found"),
        pytest.param(1, "daily_yield_energy", {"huawei": ["daily_yield"]}, id="older-version-value-disabled"),
        pytest.param(2, "daily_yield_energy", {}, id="current-version"),
    ],
)
def test_newer_profile_only_warns_about_missing_values(
    library: ProfileLibrary, version: int, disabled: str | None, missing: dict[str, list[str]]
) -> None:
    """A newer profile version is used without asking, unless Home Assistant lacks a value it needs."""
    config = _complete_config()
    config.devices[1].profile_version = version
    entities = [
        {"entity_id": f"sensor.{key}", "unique_id": f"HV1_{key}", "device_id": "d_hw", "disabled_by": "user" if key == disabled else None}
        for key in HUAWEI_KEYS
    ]
    snapshot = Snapshot(entries=[], devices=[], entities=entities, states={}, energy_prefs=None)

    found = values_not_found(config, library.profiles, snapshot)
    warnings = [i.message for i in build_summary(config, library.profiles, missing_values=found).issues if i.level == "warning"]

    assert found == missing
    assert [m.startswith("Huawei: ") and "daily_yield" in m for m in warnings] == [True] * len(missing)
