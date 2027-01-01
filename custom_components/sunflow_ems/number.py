"""Number: the target of a consumer (charge level of a car, temperature of the hot water)."""

from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SunflowConfigEntry
from .const import CONF_KIND, KIND_FORECAST
from .coordinator import SunflowCoordinator
from .entity import SunflowConsumerControl, add_per_item

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunflowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Targets of the App entry's consumers that have one."""
    if entry.data.get(CONF_KIND) == KIND_FORECAST:
        return
    state = entry.runtime_data.state
    add_per_item(
        entry,
        state,
        "consumers",
        lambda c: [SunflowConsumerTarget(state, entry, c)],
        async_add_entities,
        lambda c: c.get("target_max") is not None,
    )


class SunflowConsumerTarget(SunflowConsumerControl, NumberEntity):
    """Target of a consumer; a change applies for a while, as in Sunflow's control tab."""

    _attr_translation_key = "consumer_target"
    _attr_mode = NumberMode.SLIDER
    _attr_native_step = 1

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
        consumer: dict[str, Any],
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, consumer, "target")
        self._attr_native_unit_of_measurement = consumer["unit"]
        self._attr_device_class = (
            NumberDeviceClass.TEMPERATURE
            if consumer["kind"] == "heater"
            else NumberDeviceClass.BATTERY
        )
        self._attr_native_min_value = consumer["target_min"]

    @property
    def native_max_value(self) -> float:
        """The maximum set in Sunflow."""
        return self.consumer.get("target_max") or 100

    @property
    def native_value(self) -> float | None:
        """The target in force."""
        return self.consumer.get("target")

    async def async_set_native_value(self, value: float) -> None:
        """Change the target for a while."""
        await self.change(target=value)
