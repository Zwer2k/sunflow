"""Selects: the strategy of the home battery and of each consumer."""

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SunflowConfigEntry
from .api import SunflowError
from .const import CONF_KIND, KIND_FORECAST
from .coordinator import SunflowCoordinator
from .entity import SunflowConsumerControl, SunflowEntity, add_per_item

PARALLEL_UPDATES = 1

STRATEGIES = ["balanced", "pv_absorption", "autarky", "storage"]
CONSUMER_STRATEGIES = ["cost", "pv_only", "fast"]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunflowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Selects of the App entry."""
    if entry.data.get(CONF_KIND) == KIND_FORECAST:
        return
    state = entry.runtime_data.state
    async_add_entities([SunflowStrategySelect(state, entry)])
    add_per_item(
        entry,
        state,
        "consumers",
        lambda c: [SunflowConsumerStrategySelect(state, entry, c)],
        async_add_entities,
        lambda c: "strategy" in c,
    )


class SunflowStrategySelect(SunflowEntity, SelectEntity):
    """Strategy in force; choosing the default ends a change, any other applies until changed again."""

    _attr_translation_key = "strategy"
    _attr_options = STRATEGIES

    def __init__(
        self, coordinator: SunflowCoordinator, entry: SunflowConfigEntry
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, "strategy")

    @property
    def current_option(self) -> str | None:
        """The strategy in force now."""
        return self.state_data["strategy"]["effective"]

    async def async_select_option(self, option: str) -> None:
        """Change the strategy (the default strategy itself stays as set in Sunflow)."""
        default = self.state_data["strategy"]["default"]
        try:
            await self.coordinator.config_entry.runtime_data.client.set_strategy(
                None if option == default else option
            )
        except SunflowError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class SunflowConsumerStrategySelect(SunflowConsumerControl, SelectEntity):
    """How a consumer is charged or run; a change applies for a while, as in Sunflow's control tab."""

    _attr_translation_key = "consumer_strategy"
    _attr_options = CONSUMER_STRATEGIES

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
        consumer: dict[str, Any],
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, consumer, "strategy")

    @property
    def current_option(self) -> str | None:
        """The strategy in force now."""
        return self.consumer.get("strategy")

    async def async_select_option(self, option: str) -> None:
        """Change the strategy; also ends a pause."""
        await self.change(strategy=option)
