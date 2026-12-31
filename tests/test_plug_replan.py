"""Plugging a car in, unplugging it or scanning a card replans at once."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from sunflow.config.models import DeviceOverride, SunflowConfig
from sunflow.config.store import ConfigStore
from sunflow.shadow.runner import ShadowRunner, plugs_differ

BEFORE = {"wb": ("off", "none")}


@pytest.mark.parametrize(
    ("current", "changed"),
    [
        pytest.param({"wb": ("on", "none")}, True, id="plugged in"),
        pytest.param({"wb": ("off", "card_0")}, True, id="card scanned"),
        pytest.param({"wb": ("off", "none")}, False, id="nothing"),
        pytest.param({"wb": ("unavailable", "none")}, False, id="charger offline"),
        pytest.param({"wb": ("off", "none"), "new": ("on", None)}, False, id="new wallbox"),
    ],
)
def test_plugs_differ(current: dict[str, tuple[str | None, str | None]], changed: bool) -> None:
    """Only a real change of a known wallbox counts; an offline charger or a new one does not."""
    assert plugs_differ(BEFORE, current) is changed


@pytest.mark.parametrize(
    ("plugs", "left"),
    [
        pytest.param(["on", "off"], {"wb2"}, id="unplugged"),
        pytest.param(["on", "unavailable", "off"], {"wb2"}, id="left while the wallbox was offline"),
        pytest.param(["on", "unavailable"], {"wb", "wb2"}, id="wallbox offline"),
        pytest.param(["off", "off"], {"wb", "wb2"}, id="made before the car came"),
        pytest.param(["off", "on", "off"], {"wb2"}, id="car came and left"),
    ],
)
def test_unplugging_ends_session_changes(tmp_path: Path, plugs: list[str], left: set[str]) -> None:
    """A change until the end of charging goes with the car; a timed one at another wallbox stays."""
    store = ConfigStore(tmp_path)
    config = SunflowConfig()
    config.overrides = {
        "wb": DeviceOverride(strategy="fast", until_done=True),
        "wb2": DeviceOverride(strategy="fast"),
    }
    store.save(config)

    for plug in plugs:
        ShadowRunner._follow_sessions(SimpleNamespace(_store=store), {"wb": (plug, None), "wb2": (plug, None)})

    assert set(store.load().overrides) == left
