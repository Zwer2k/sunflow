"""Switches: Sunflow controls the devices (main switch), each device, starts an appliance, pauses a consumer."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SunflowConfigEntry
from .api import SunflowError
from .const import CONF_KIND, KIND_FORECAST
from .coordinator import SunflowCoordinator
from .entity import SunflowConsumerControl, SunflowEntity, add_per_item

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunflowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Switches of the App entry."""
    if entry.data.get(CONF_KIND) == KIND_FORECAST:
        return
    state = entry.runtime_data.state
    async_add_entities([SunflowControlSwitch(state, entry)])
    add_per_item(
        entry,
        state,
        "devices",
        lambda d: [SunflowDeviceSwitch(state, entry, d)],
        async_add_entities,
    )
    add_per_item(
        entry,
        state,
        "appliances",
        lambda a: [SunflowApplianceSwitch(state, entry, a)],
        async_add_entities,
        lambda a: a["startable"],
    )
    add_per_item(
        entry,
        state,
        "consumers",
        lambda c: [SunflowConsumerPauseSwitch(state, entry, c)],
        async_add_entities,
        lambda c: "paused" in c,
    )


class _SunflowSwitch(SunflowEntity, SwitchEntity):
    """Writes the control setting to the App and refreshes the state."""

    async def _set(self, **body: Any) -> None:
        try:
            await self.coordinator.config_entry.runtime_data.client.set_control(**body)
        except SunflowError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class SunflowControlSwitch(_SunflowSwitch):
    """Main switch: Sunflow carries out the plan on the devices switched on below."""

    _attr_translation_key = "control"

    def __init__(
        self, coordinator: SunflowCoordinator, entry: SunflowConfigEntry
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, "control")

    @property
    def is_on(self) -> bool:
        """Whether Sunflow controls."""
        return self.state_data["control"]["enabled"]

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let Sunflow control (writes to the devices from the next minute on)."""
        await self._set(enabled=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Hand all devices back."""
        await self._set(enabled=False)


class SunflowDeviceSwitch(_SunflowSwitch):
    """Sunflow controls this device (with the main switch on)."""

    _attr_translation_key = "device_control"

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
        device: dict[str, Any],
    ) -> None:
        """Initialize."""
        super().__init__(
            coordinator,
            entry,
            f"device_{device['id']}_control",
            {"name": device["name"]},
        )
        self._id = device["id"]

    @property
    def available(self) -> bool:
        """Unavailable once the device is no longer controllable."""
        return super().available and self.item("devices", self._id) is not None

    @property
    def is_on(self) -> bool | None:
        """Whether this device is switched on (controlled while the main switch is on)."""
        device = self.item("devices", self._id)
        return device["enabled"] if device else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Control this device while the main switch is on."""
        await self._set(device_id=self._id, device_enabled=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Hand this device back."""
        await self._set(device_id=self._id, device_enabled=False)


class SunflowApplianceSwitch(SunflowEntity, SwitchEntity):
    """On while Sunflow is asked to start one run of an appliance at its cheapest time."""

    _attr_translation_key = "appliance_start"

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
        appliance: dict[str, Any],
    ) -> None:
        """Initialize."""
        super().__init__(
            coordinator,
            entry,
            f"appliance_{appliance['id']}_start",
            {"name": appliance["name"]},
        )
        self._id = appliance["id"]

    @property
    def available(self) -> bool:
        """Unavailable once Sunflow can no longer start it."""
        return super().available and (self.item("appliances", self._id) or {}).get(
            "startable", False
        )

    @property
    def is_on(self) -> bool:
        """Whether a run is planned and not started yet."""
        planned = (self.item("appliances", self._id) or {}).get("planned")
        return planned is not None and not planned["started"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Start of the run asked for, and what went wrong with it."""
        planned = (self.item("appliances", self._id) or {}).get("planned") or {}
        return {k: planned.get(k) for k in ("start", "end", "cost_eur", "problem")}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Ask for one run at the cheapest time."""
        try:
            await self.coordinator.config_entry.runtime_data.client.start_appliance(
                self._id
            )
        except SunflowError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Forget the run asked for."""
        planned = (self.item("appliances", self._id) or {}).get("planned")
        if planned is None:
            return
        try:
            await self.coordinator.config_entry.runtime_data.client.remove_load(
                planned["id"]
            )
        except SunflowError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class SunflowConsumerPauseSwitch(SunflowConsumerControl, SwitchEntity):
    """On while a consumer is paused: nothing is planned for it."""

    _attr_translation_key = "consumer_pause"

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
        consumer: dict[str, Any],
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, consumer, "pause")

    @property
    def is_on(self) -> bool | None:
        """Whether it is paused."""
        return self.consumer.get("paused")

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Pause it for a while."""
        await self.change(paused=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Plan it again."""
        await self.change(paused=False)
