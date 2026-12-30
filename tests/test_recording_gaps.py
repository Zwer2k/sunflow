"""Values missing for a while in the recording: a gap, not 0 W; a device that is off stays at 0 W."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sunflow.devices.site import pv_strings
from sunflow.shadow.runner import consumer_powers
from sunflow.shadow.store import SLOT, Sample, ShadowStore, SlotRecorder

START = datetime(2026, 12, 30, 9, tzinfo=UTC)
STRING, WALLBOX = "inv:1", "wallbox"


def _sample(string: float | None, wallbox: float | None = 0.0) -> Sample:
    """A minute; None: the device gave no value, counted as 0 W and marked."""
    powers = {STRING: string, WALLBOX: wallbox}
    return Sample(
        soc_wh=5000, battery_w=0, grid_w=0, pv_w=0, load_w=2500, loadpoint_w=wallbox or 0.0,
        consumers={WALLBOX: wallbox or 0.0}, strings={STRING: string or 0.0},
        missing={key for key, power in powers.items() if power is None},
    )


def _recorded(tmp_path: Path, slots: list[Sample]) -> list[dict[str, Any]]:
    """The rows of consecutive slots with one sample each, as learning reads them."""
    store = ShadowStore(tmp_path)
    try:
        for index, sample in enumerate(slots):
            start = START + index * SLOT
            store.store_actual(start, SlotRecorder(start=start, samples=[sample]).summary())
        return store.rows(START - timedelta(hours=1))
    finally:
        store.close()


def test_short_dropout_does_not_dilute_the_slot() -> None:
    """Minutes without a value do not count into the mean of the quarter hour."""
    samples = [_sample(1000.0, 2000.0), _sample(None, None), _sample(1000.0, 2000.0)]

    summary = SlotRecorder(start=START, samples=samples).summary()

    assert summary["actual_strings"] == '{"inv:1": 1000.0}'
    assert summary["actual_consumers"] == '{"wallbox": 2000.0}'
    assert summary["actual_loadpoint_w"] == 2000.0
    assert summary["missing_values"] is None


@pytest.mark.parametrize(
    ("powers", "expected"),
    [
        pytest.param([900.0, None, None, 800.0], [900.0, None, None, 800.0], id="silent-between-two-values"),
        pytest.param([0.0, None, None, 800.0], [0.0, 0.0, 0.0, 800.0], id="off-in-the-morning"),
        pytest.param([800.0, None, None], [800.0, 0.0, 0.0], id="off-in-the-evening"),
        pytest.param([800.0, *[None] * 13, 700.0], [800.0, *[0.0] * 13, 700.0], id="off-for-hours-snow-or-night"),
        pytest.param([800.0, 0.0, 700.0], [800.0, 0.0, 700.0], id="measured-zero"),
    ],
)
def test_string_without_a_value(tmp_path: Path, powers: list[float | None], expected: list[float | None]) -> None:
    """Only a short silence between two yields is a gap; an inverter that switched off gave nothing."""
    rows = _recorded(tmp_path, [_sample(power) for power in powers])

    assert [row["actual_strings"].get(STRING) for row in rows] == expected


@pytest.mark.parametrize(
    ("powers", "expected"),
    [
        pytest.param([3000.0, None, 0.0], [3000.0, None, 0.0], id="ran-before"),
        pytest.param([0.0, None, 3000.0], [0.0, None, 3000.0], id="ran-after"),
        pytest.param([0.0, None, 5.0], [0.0, 0.0, 5.0], id="idle"),
        pytest.param([None, None, None], [0.0, 0.0, 0.0], id="never-a-value"),
    ],
)
def test_consumer_without_a_value(tmp_path: Path, powers: list[float | None], expected: list[float | None]) -> None:
    """What the consumers took is unknown while a running one is silent, so its power is not learned as house load."""
    rows = _recorded(tmp_path, [_sample(0.0, power) for power in powers])

    assert [row["actual_loadpoint_w"] for row in rows] == expected


def test_powers_without_a_value_are_marked() -> None:
    """Reading marks what had no value, next to the 0 W."""
    missing: set[str] = set()
    config = SimpleNamespace(devices=[SimpleNamespace(id="a", profile="p"), SimpleNamespace(id="b", profile="p")])
    readings: dict[str, dict[str, float | None]] = {"a": {"power": None}, "b": {"power": 0.0}}
    role = SimpleNamespace(entity_id="sensor.pv1", value=None, display={"unit": "W", "precision": 0})

    powers = consumer_powers(config, {"p": {"capabilities": ["load"]}}, lambda device: readings[device.id], missing)

    assert powers == {"a": 0.0, "b": 0.0}
    assert missing == {"a"}
    assert [(s["power_w"], s.get("missing")) for s in pv_strings({"pv1_power": role})] == [(0.0, True)]
