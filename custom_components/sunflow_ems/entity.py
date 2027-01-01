"""Base entity and devices of the Sunflow integration."""

from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import SunflowError
from .const import DOMAIN
from .coordinator import SunflowCoordinator


def app_device(entry: ConfigEntry) -> DeviceInfo:
    """The device of the Sunflow App: plan, control and consumers."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="Sunflow",
        manufacturer="Sunflow",
        model="Energiemanagement",
        entry_type=DeviceEntryType.SERVICE,
    )


class SunflowEntity(CoordinatorEntity[SunflowCoordinator]):
    """An entity on the Sunflow device, fed by the state coordinator."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: ConfigEntry,
        key: str,
        placeholders: dict[str, str] | None = None,
    ) -> None:
        """Initialize; key also names the translation."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = app_device(entry)
        self._attr_translation_placeholders = placeholders or {}

    @property
    def state_data(self) -> dict[str, Any]:
        """The latest state of the App."""
        return self.coordinator.data or {}

    def item(self, collection: str, item_id: str) -> dict[str, Any] | None:
        """One device or consumer of the state."""
        return next(
            (i for i in self.state_data.get(collection, []) if i["id"] == item_id),
            None,
        )


class SunflowConsumerControl(SunflowEntity):
    """One setting of a consumer that can be changed for a while."""

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: ConfigEntry,
        consumer: dict[str, Any],
        key: str,
    ) -> None:
        """Initialize."""
        super().__init__(
            coordinator,
            entry,
            f"consumer_{consumer['id']}_{key}",
            {"name": consumer["name"]},
        )
        self._id = consumer["id"]

    @property
    def consumer(self) -> dict[str, Any]:
        """The consumer as the App sees it."""
        return self.item("consumers", self._id) or {}

    @property
    def available(self) -> bool:
        """Unavailable once the consumer is gone."""
        return super().available and bool(self.consumer)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Whether something was changed by hand and how long that lasts."""
        return {
            k: self.consumer.get(k)
            for k in ("changed", "changed_until", "until_unplugged")
        }

    async def change(self, **changes: Any) -> None:
        """Change one setting; the others stay as they are."""
        try:
            await self.coordinator.config_entry.runtime_data.client.change_consumer(
                self._id, changes
            )
        except SunflowError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


def add_per_item(
    entry: ConfigEntry,
    coordinator: SunflowCoordinator,
    collection: str,
    factory: Any,
    async_add_entities: Any,
    wanted: Callable[[dict[str, Any]], bool] = lambda item: True,
) -> None:
    """Add entities for every (wanted) device or consumer of the state, also ones appearing later."""
    added: set[str] = set()

    def add_new() -> None:
        new = [
            i
            for i in (coordinator.data or {}).get(collection, [])
            if i["id"] not in added and wanted(i)
        ]
        added.update(i["id"] for i in new)
        entities = [entity for item in new for entity in factory(item)]
        if entities:
            async_add_entities(entities)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
