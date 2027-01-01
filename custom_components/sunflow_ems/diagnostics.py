"""Diagnostics download for problem reports."""

from typing import Any

from homeassistant.core import HomeAssistant

from . import SunflowConfigEntry
from .api import SunflowError
from .const import CONF_KIND, KIND_APP


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SunflowConfigEntry
) -> dict[str, Any]:
    """What the App tells about itself; address, token and names stay out."""
    data = entry.runtime_data
    try:
        app: dict[str, Any] = await data.client.diagnostics()
    except SunflowError as err:
        # The message holds the App's address
        app = {"error": type(err.__cause__ or err).__name__}
    return {
        "kind": entry.data.get(CONF_KIND, KIND_APP),
        "updates": {
            name: coordinator.last_update_success
            for name, coordinator in (
                ("state", data.state),
                ("forecasts", data.forecasts),
                ("strings", data.strings),
            )
        },
        "app": app,
    }
