"""Tests for devices whose values stand still although their power flows."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sunflow.config.models import DeviceConfig, SunflowConfig
from sunflow.devices.discovery import Snapshot
from sunflow.devices.frozen import FROZEN_AFTER, FrozenValues
from sunflow.devices.profiles import ProfileLibrary
from sunflow.planning.load_forecast import without_standing
from sunflow.planning.plan import compute_plan

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
SOFAR = DeviceConfig(id="sofar", name="Sofar", ha_device_id="d_inv", profile="solax_modbus/sofar", profile_version=1)
CONFIG = SunflowConfig(devices=[SOFAR])
# key: (state, unit)
VALUES = {
    "battery_capacity_total": ("90", "%"),
    "battery_power_total": ("0.15", "kW"),
    "active_power_load_sys": ("0.33", "kW"),
    "pv_power_total": ("0", "kW"),
    "load_consumption_total": ("5120.4", "kWh"),
}


def _snapshot(ages: dict[str, timedelta], states: dict[str, str] | None = None) -> Snapshot:
    """The inverter with its values last changed ages ago, and another entity that changed just now."""
    found: dict[str, dict[str, Any]] = {
        "sensor.clock": {"entity_id": "sensor.clock", "state": "1", "attributes": {}, "last_updated": NOW.isoformat()}
    }
    for key, (state, unit) in VALUES.items():
        entity_id = f"sensor.sofar_{key}"
        found[entity_id] = {
            "entity_id": entity_id,
            "state": (states or {}).get(key, state),
            "attributes": {"unit_of_measurement": unit},
            "last_updated": (NOW - ages.get(key, FROZEN_AFTER * 2)).isoformat(),
        }
    return Snapshot(
        entries=[], devices=[{"id": "d_inv", "config_entries": ["e"], "name": "Sofar"}],
        entities=[{"entity_id": f"sensor.sofar_{k}", "unique_id": f"sofar_{k}", "device_id": "d_inv"} for k in VALUES],
        states=found, energy_prefs=None,
    )


def _masked(library: ProfileLibrary, snapshot: Snapshot) -> Snapshot:
    frozen = FrozenValues(lambda: (CONFIG, library.profiles))
    frozen.check(snapshot)
    return frozen.mask(snapshot)


def test_standing_values_count_as_unavailable(library: ProfileLibrary) -> None:
    """Nothing changed for longer than any device reports: none of its values counts, others stay."""
    masked = _masked(library, _snapshot({}))

    assert masked.frozen == {"d_inv": NOW - FROZEN_AFTER * 2}
    assert {masked.states[f"sensor.sofar_{k}"]["state"] for k in VALUES} == {"unavailable"}
    assert masked.states["sensor.clock"]["state"] == "1"


@pytest.mark.parametrize(
    ("ages", "states"),
    [
        pytest.param({"load_consumption_total": timedelta(minutes=5)}, {}, id="a counter moved"),
        pytest.param({}, {"battery_power_total": "0", "active_power_load_sys": "0"}, id="at rest"),
        pytest.param(dict.fromkeys(VALUES, timedelta(minutes=20)), {}, id="not long enough"),
        pytest.param({}, dict.fromkeys(["pv_power_total", "load_consumption_total", "battery_capacity_total"], "unknown"), id="too few values"),
    ],
)
def test_a_working_device_keeps_its_values(
    library: ProfileLibrary, ages: dict[str, timedelta], states: dict[str, str]
) -> None:
    """One change is enough, and a device at rest has nothing to change."""
    snapshot = _snapshot(ages, states)

    assert _masked(library, snapshot) is snapshot


def test_ratings_stay(library: ProfileLibrary) -> None:
    """A capacity or highest power the profile reads never changes: it is no sign of a broken connection."""
    snapshot = _snapshot({})
    key = library.profiles["solax_modbus/sofar"]["parameters"]["capacity_wh"]["derive"]["sum_key"]
    rating = {"entity_id": "sensor.rating", "state": "100", "attributes": {"unit_of_measurement": "W"}, "last_updated": "2026-12-01T00:00:00+00:00"}
    snapshot = replace(
        snapshot,
        entities=[*snapshot.entities, {"entity_id": "sensor.rating", "unique_id": f"sofar_{key}", "device_id": "d_inv"}],
        states=snapshot.states | {"sensor.rating": rating},
    )

    assert _masked(library, snapshot).states["sensor.rating"]["state"] == "100"


def _hours(*values: tuple[float, float]) -> list[dict[str, Any]]:
    return [{"start": i, "mean": low, "min": low, "max": high} for i, (low, high) in enumerate(values)]


@pytest.mark.parametrize(
    ("values", "kept"),
    [
        pytest.param([(300, 800), (330, 330), (330, 330), (330, 330), (250, 900)], [0, 4], id="standing hours"),
        pytest.param([(300, 800), (330, 330), (250, 900)], [0, 1, 2], id="a single hour"),
        pytest.param([(0, 0), (0, 0), (0, 0)], [0, 1, 2], id="nothing flows"),
        pytest.param([(330, 330), (340, 340)], [0, 1], id="still moving"),
    ],
)
def test_standing_hours_are_not_learned(values: list[tuple[float, float]], kept: list[int]) -> None:
    """Hours of one unchanged power in a row come from a device that no longer delivered."""
    assert [row["start"] for row in without_standing(_hours(*values))] == kept


class _NoHistory:
    """Home Assistant whose history must not be asked: it ends with the same old charge level."""

    async def call_service(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Neither weather nor forecast."""
        return {"response": {}}


async def test_plan_leaves_out_the_old_charge_level(library: ProfileLibrary) -> None:
    """A charge level from hours ago is no basis for a plan, and the user reads why there is none."""
    sofar = SOFAR.model_copy(update={"parameters": {"capacity_wh": 20000}})
    config = SunflowConfig(devices=[sofar])
    snapshot = _masked(library, _snapshot({}))

    result = await compute_plan(_NoHistory(), config, library.profiles, snapshot, NOW, UTC)

    assert result.plan.status == "no battery data"
    assert result.warnings == [
        "Sofar: seit 31.12. 11:00 keine neuen Werte – Sunflow rechnet nicht mit den alten.",
        "Sofar: Ladestand nicht lesbar.",
    ]
