"""Sensors: key figures of each PV forecast, energy and power of each PV string, and per heat pump its flow
target, set value and writes today (design/heat_pump.md, 16)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import SunflowConfigEntry
from .const import CONF_KIND, CONF_TARGET, DOMAIN, KIND_FORECAST
from .coordinator import SunflowCoordinator
from .entity import SunflowEntity, add_per_item

PARALLEL_UPDATES = 0

KIND_MODELS = {
    "total": "PV-Prognose gesamt",
    "plant": "PV-Prognose Anlage",
    "plane": "PV-Prognose Fläche",
}


@dataclass(frozen=True, kw_only=True)
class SunflowSensorDescription(SensorEntityDescription):
    """A value of an item (forecast target or string) of a coordinator."""

    value_fn: Callable[[dict[str, Any]], float | None]


def _kwh(key: str) -> Callable[[dict[str, Any]], float | None]:
    return lambda item: (
        round(item[key] / 1000, 3) if item.get(key) is not None else None
    )


FORECAST_SENSORS = (
    SunflowSensorDescription(
        key="today",
        translation_key="forecast_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=_kwh("today_wh"),
    ),
    SunflowSensorDescription(
        key="remaining_today",
        translation_key="forecast_remaining_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=_kwh("remaining_today_wh"),
    ),
    SunflowSensorDescription(
        key="tomorrow",
        translation_key="forecast_tomorrow",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=_kwh("tomorrow_wh"),
    ),
    SunflowSensorDescription(
        key="power_now",
        translation_key="forecast_power_now",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda item: item.get("power_now_w"),
    ),
)

STRING_SENSORS = (
    SunflowSensorDescription(
        key="energy",
        translation_key="string_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        value_fn=_kwh("energy_wh"),
    ),
    SunflowSensorDescription(
        key="power",
        translation_key="string_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda item: item.get("power_w"),
    ),
)


@dataclass(frozen=True, kw_only=True)
class SunflowStateSensorDescription(SensorEntityDescription):
    """A value of the App's state."""

    value_fn: Callable[[dict[str, Any]], Any]


def _timestamp(value: str | None) -> datetime | None:
    return dt_util.parse_datetime(value) if value else None


PLAN_ACTIONS = [
    "auto",
    "hold",
    "force_charge",
    "force_discharge",
    "limit_charge",
    "limit_discharge",
]

# Battery actions, charge actions of loadpoints and "off" (not controlled)
DEVICE_ACTIONS = [
    *PLAN_ACTIONS,
    "charge",
    "minimum",
    "stop",
    "follow",
    "release",
    "off",
]

STATE_SENSORS = (
    SunflowStateSensorDescription(
        key="battery_action",
        translation_key="battery_action",
        device_class=SensorDeviceClass.ENUM,
        options=PLAN_ACTIONS,
        value_fn=lambda d: d["plan"]["action"],
    ),
    SunflowStateSensorDescription(
        key="price_now",
        translation_key="price_now",
        native_unit_of_measurement="ct/kWh",
        suggested_display_precision=1,
        value_fn=lambda d: d["plan"]["price_ct"],
    ),
    SunflowStateSensorDescription(
        key="cheapest_start",
        translation_key="cheapest_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _timestamp(d["plan"]["cheapest_start"]),
    ),
    SunflowStateSensorDescription(
        key="cheapest_price",
        translation_key="cheapest_price",
        native_unit_of_measurement="ct/kWh",
        suggested_display_precision=1,
        value_fn=lambda d: d["plan"]["cheapest_price_ct"],
    ),
    SunflowStateSensorDescription(
        key="soc_in_an_hour",
        translation_key="soc_in_an_hour",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda d: d["plan"]["soc_in_an_hour_pct"],
    ),
    SunflowStateSensorDescription(
        key="savings",
        translation_key="savings",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        suggested_display_precision=2,
        value_fn=lambda d: d["plan"]["savings_eur"],
    ),
    SunflowStateSensorDescription(
        key="surplus",
        translation_key="surplus",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["live"]["surplus_w"],
    ),
    SunflowStateSensorDescription(
        key="next_load",
        translation_key="next_load",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _timestamp(
            min(
                (
                    load["start"]
                    for load in d.get("loads", [])
                    if load["start"] and not load["started"]
                ),
                default=None,
            )
        ),
    ),
    SunflowStateSensorDescription(
        key="plan_updated",
        translation_key="plan_updated",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _timestamp(d["plan"]["updated"]),
    ),
)

# Measured now; only for what the home has (no battery: no battery sensors)
LIVE_SENSORS = (
    SunflowStateSensorDescription(
        key="pv_power",
        translation_key="pv_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["live"]["pv_w"],
    ),
    SunflowStateSensorDescription(
        key="house_consumption",
        translation_key="house_consumption",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["live"]["load_w"],
    ),
    SunflowStateSensorDescription(
        key="grid_power",
        translation_key="grid_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["live"]["grid_w"],
    ),
    SunflowStateSensorDescription(
        key="battery_power",
        translation_key="battery_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["live"]["battery_w"],
    ),
    SunflowStateSensorDescription(
        key="battery_level",
        translation_key="battery_level",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d["live"]["soc_pct"],
    ),
)


def _today(key: str) -> Callable[[dict[str, Any]], float | None]:
    return lambda d: (d.get("today") or {}).get(key)


def _today_kwh(key: str) -> Callable[[dict[str, Any]], float | None]:
    return lambda d: _kwh(key)(d.get("today") or {})


# Since midnight
TODAY_SENSORS = (
    SunflowStateSensorDescription(
        key="pv_today",
        translation_key="pv_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=1,
        value_fn=_today_kwh("pv_wh"),
    ),
    SunflowStateSensorDescription(
        key="consumption_today",
        translation_key="consumption_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=1,
        value_fn=_today_kwh("consumption_wh"),
    ),
    SunflowStateSensorDescription(
        key="grid_import_today",
        translation_key="grid_import_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=1,
        value_fn=_today_kwh("grid_import_wh"),
    ),
    SunflowStateSensorDescription(
        key="grid_export_today",
        translation_key="grid_export_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=1,
        value_fn=_today_kwh("grid_export_wh"),
    ),
    SunflowStateSensorDescription(
        key="cost_today",
        translation_key="cost_today",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=_today("cost_eur"),
    ),
    SunflowStateSensorDescription(
        key="autarky_today",
        translation_key="autarky_today",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=_today("autarky_pct"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunflowConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Forecast entries get their forecast sensors, the App entry the string sensors."""
    data = entry.runtime_data
    if entry.data.get(CONF_KIND) == KIND_FORECAST:
        target = entry.data[CONF_TARGET]
        device = DeviceInfo(
            identifiers={(DOMAIN, f"forecast_{target}")},
            name=f"Sunflow {entry.title}",
            manufacturer="Sunflow",
            model=KIND_MODELS.get(entry.data.get("target_kind", ""), "PV-Prognose"),
            entry_type=DeviceEntryType.SERVICE,
        )
        async_add_entities(
            SunflowItemSensor(
                data.forecasts,
                "targets",
                target,
                f"{entry.entry_id}_{d.key}",
                device,
                d,
            )
            for d in FORECAST_SENSORS
        )
        return

    device = DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_strings")},
        name="Sunflow PV-Strings",
        manufacturer="Sunflow",
        model="Zähler je PV-String",
        entry_type=DeviceEntryType.SERVICE,
    )
    added: set[str] = set()

    @callback
    def add_new_strings() -> None:
        new = [s for s in data.strings.data.get("strings", []) if s["id"] not in added]
        added.update(s["id"] for s in new)
        async_add_entities(
            SunflowItemSensor(
                data.strings,
                "strings",
                s["id"],
                f"{entry.entry_id}_string_{s['id']}_{d.key}",
                device,
                d,
                {"name": s["name"]},
            )
            for s in new
            for d in STRING_SENSORS
        )

    add_new_strings()
    entry.async_on_unload(data.strings.async_add_listener(add_new_strings))

    async_add_entities(SunflowStateSensor(data.state, entry, d) for d in STATE_SENSORS)
    add_live_sensors(entry, data.state, async_add_entities)
    add_per_item(
        entry,
        data.state,
        "devices",
        lambda d: [SunflowDeviceActionSensor(data.state, entry, d)],
        async_add_entities,
    )
    add_heat_pump_sensors(hass, entry, data.state, async_add_entities)
    add_per_item(
        entry,
        data.state,
        "consumers",
        lambda c: [
            SunflowConsumerSensor(data.state, entry, c, "next_start"),
            SunflowConsumerSensor(data.state, entry, c, "planned_energy"),
        ],
        async_add_entities,
    )
    add_per_item(
        entry,
        data.state,
        "appliances",
        lambda a: [SunflowApplianceSensor(data.state, entry, a)],
        async_add_entities,
    )


def add_live_sensors(
    entry: SunflowConfigEntry,
    coordinator: SunflowCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add each sensor of measured values once its value is known for the first time."""
    waiting = [*LIVE_SENSORS, *TODAY_SENSORS]

    @callback
    def add_known() -> None:
        known = [d for d in waiting if d.value_fn(coordinator.data) is not None]
        if known:
            waiting[:] = [d for d in waiting if d not in known]
            async_add_entities(SunflowStateSensor(coordinator, entry, d) for d in known)

    add_known()
    entry.async_on_unload(coordinator.async_add_listener(add_known))


class SunflowItemSensor(CoordinatorEntity[SunflowCoordinator], SensorEntity):
    """A value of one item in a list of the coordinator's data."""

    _attr_has_entity_name = True
    entity_description: SunflowSensorDescription

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        collection: str,
        item_id: str,
        unique_id: str,
        device: DeviceInfo,
        description: SunflowSensorDescription,
        placeholders: dict[str, str] | None = None,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self.entity_description = description
        self._collection = collection
        self._item_id = item_id
        self._attr_unique_id = unique_id
        self._attr_device_info = device
        self._attr_translation_placeholders = placeholders or {}

    @property
    def _item(self) -> dict[str, Any] | None:
        items = (self.coordinator.data or {}).get(self._collection, [])
        return next((i for i in items if i["id"] == self._item_id), None)

    @property
    def available(self) -> bool:
        """Unavailable when the App no longer has the item (e.g. a plane removed)."""
        return super().available and self._item is not None

    @property
    def native_value(self) -> float | None:
        """The value from the App."""
        item = self._item
        return self.entity_description.value_fn(item) if item is not None else None


class SunflowStateSensor(SunflowEntity, SensorEntity):
    """A value of the plan or the live state."""

    entity_description: SunflowStateSensorDescription

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
        description: SunflowStateSensorDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """The value from the App."""
        return self.entity_description.value_fn(self.state_data)

    @property
    def last_reset(self) -> datetime | None:
        """Midnight, for what counts from there."""
        if self.entity_description.state_class is not SensorStateClass.TOTAL:
            return None
        return _timestamp((self.state_data.get("today") or {}).get("start"))

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The one-time loads with their starts, and the hours today's costs lack a price for."""
        if self.entity_description.key == "cost_today":
            return {"unpriced_hours": _today("unpriced_hours")(self.state_data)}
        if self.entity_description.key != "next_load":
            return None
        return {"loads": self.state_data.get("loads", [])}


class SunflowDeviceActionSensor(SunflowEntity, SensorEntity):
    """What Sunflow does with a controllable device, and why."""

    _attr_translation_key = "device_action"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = DEVICE_ACTIONS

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
            f"device_{device['id']}_action",
            {"name": device["name"]},
        )
        self._id = device["id"]

    @property
    def available(self) -> bool:
        """Unavailable once the device is no longer controllable."""
        return super().available and self.item("devices", self._id) is not None

    @property
    def native_value(self) -> str | None:
        """The action, "nicht gesteuert" while control is off."""
        device = self.item("devices", self._id) or {}
        if not device.get("controlled"):
            return "off"
        return device.get("action") if device.get("action") in DEVICE_ACTIONS else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Reason, power and what else the control reports."""
        device = self.item("devices", self._id) or {}
        return {
            k: device.get(k)
            for k in ("reason", "power_w", "phases", "limit_w", "error")
        }


class SunflowConsumerSensor(SunflowEntity, SensorEntity):
    """When a consumer is planned to start, and how much energy it gets."""

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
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
        self._key = key
        self._attr_translation_key = f"consumer_{key}"
        if key == "next_start":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        else:
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
            self._attr_suggested_display_precision = 1

    @property
    def available(self) -> bool:
        """Unavailable once the consumer is gone."""
        return super().available and self.item("consumers", self._id) is not None

    @property
    def native_value(self) -> Any:
        """The planned start or energy."""
        consumer = self.item("consumers", self._id) or {}
        if self._key == "next_start":
            return _timestamp(consumer.get("next_start"))
        return round(consumer.get("planned_wh", 0.0) / 1000, 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Level, target, need and why it is not planned."""
        consumer = self.item("consumers", self._id) or {}
        return {
            k: consumer.get(k)
            for k in ("level", "target", "unit", "vehicle", "need_wh", "reason")
        }


class SunflowApplianceSensor(SunflowEntity, SensorEntity):
    """When a typical run of an appliance the user starts costs least."""

    _attr_translation_key = "appliance_cheapest_start"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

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
            f"appliance_{appliance['id']}_cheapest_start",
            {"name": appliance["name"]},
        )
        self._id = appliance["id"]

    @property
    def available(self) -> bool:
        """Unavailable once the hint is switched off."""
        return super().available and self.item("appliances", self._id) is not None

    @property
    def _start(self) -> dict[str, Any]:
        return (self.item("appliances", self._id) or {}).get("start") or {}

    @property
    def native_value(self) -> datetime | None:
        """The cheapest start; None while it runs, without a typical run, and when waiting saves nothing."""
        return _timestamp(self._start.get("start"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """State (now, later, running), cost then and now (EUR), energy and duration of a run."""
        run = (self.item("appliances", self._id) or {}).get("run") or {}
        return {
            k: self._start.get(k) for k in ("state", "cost_eur", "cost_now_eur")
        } | {k: run.get(k) for k in ("energy_wh", "duration_min")}


# Heat pumps (design/heat_pump.md, 16). One mark of shadow or active: the attribute mode.
SHADOW = "shadow"
ACTIVE = "active"
ICON_SHADOW = "mdi:ghost-outline"
HEAT_PUMP_SENSORS = ("flow_target", "setpoint", "writes_today")
ICONS_ACTIVE = {"flow_target": "mdi:thermometer-water", "setpoint": "mdi:thermometer-water", "writes_today": "mdi:counter"}
# Attributes of the set value: the App's key → attribute
SETPOINT_ATTRIBUTES = {
    "pending_c": "pending",
    "pending_at": "pending_at",
    "pending_reason": "pending_reason",
    "written_at": "written_at",
    "written_reason": "written_reason",
    "held": "held",
}


def heat_pumps(data: dict[str, Any] | None) -> list[dict[str, Any]] | None:
    """The heat pumps of the App's state; None when the state does not say (then nothing is removed)."""
    if not isinstance(data, dict) or "house" not in data:
        return None
    house = data.get("house")
    return [p for p in (house.get("heat_pumps") or []) if isinstance(p, dict) and "id" in p] if isinstance(house, dict) else []


def add_heat_pump_sensors(
    hass: HomeAssistant,
    entry: SunflowConfigEntry,
    coordinator: SunflowCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """The sensors of every heat pump, also of ones appearing later; removed with the heat pump in Sunflow."""
    added: dict[str, list[SunflowHeatPumpSensor]] = {}

    @callback
    def sync() -> None:
        pumps = heat_pumps(coordinator.data)
        if pumps is None or not coordinator.last_update_success:
            return
        ids = {p["id"] for p in pumps}
        new = [
            SunflowHeatPumpSensor(coordinator, entry, p, key)
            for p in pumps
            if p["id"] not in added
            for key in HEAT_PUMP_SENSORS
        ]
        for sensor in new:
            added.setdefault(sensor.heat_pump_id, []).append(sensor)
        if new:
            async_add_entities(new)
        registry = er.async_get(hass)
        for gone in set(added) - ids:
            for sensor in added.pop(gone):
                if sensor.entity_id and registry.async_get(sensor.entity_id) is not None:
                    registry.async_remove(sensor.entity_id)
        # Left in the registry from an earlier run (heat pump removed while Home Assistant was off)
        for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
            pump_id = heat_pump_of(entry, reg.unique_id) if reg.domain == "sensor" else None
            if pump_id is not None and pump_id not in ids:
                registry.async_remove(reg.entity_id)

    sync()
    entry.async_on_unload(coordinator.async_add_listener(sync))


def heat_pump_of(entry: SunflowConfigEntry, unique_id: str) -> str | None:
    """The heat pump a sensor of this entry belongs to; None for other entities."""
    prefix = f"{entry.entry_id}_heat_pump_"
    if not unique_id.startswith(prefix):
        return None
    rest = unique_id[len(prefix):]
    for key in HEAT_PUMP_SENSORS:
        if rest.endswith(f"_{key}") and len(rest) > len(key) + 1:
            return rest[: -len(key) - 1]
    return None


class SunflowHeatPumpSensor(SunflowEntity, SensorEntity):
    """Flow target, set value (written, in the shadow the virtual one) or writes today of one heat pump."""

    def __init__(
        self,
        coordinator: SunflowCoordinator,
        entry: SunflowConfigEntry,
        heat_pump: dict[str, Any],
        key: str,
    ) -> None:
        """Initialize; the unique id from Sunflow's id of the heat pump, not its name, so entity ids and
        history stay when it is renamed."""
        super().__init__(coordinator, entry, f"heat_pump_{heat_pump['id']}_{key}", {"name": heat_pump.get("name") or heat_pump["id"]})
        self.heat_pump_id: str = heat_pump["id"]
        self._key = key
        self._attr_translation_key = f"heat_pump_{key}"
        if key == "writes_today":
            # A count going back to 0 each day: history only, no long-term statistics
            self._attr_suggested_display_precision = 0
        else:
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_suggested_display_precision = 1

    @property
    def _pump(self) -> dict[str, Any] | None:
        return next((p for p in heat_pumps(self.state_data) or [] if p["id"] == self.heat_pump_id), None)

    @property
    def _flow(self) -> dict[str, Any]:
        return (self._pump or {}).get("flow") or {}

    @property
    def _setpoint(self) -> dict[str, Any]:
        return self._flow.get("setpoint") or {}

    @property
    def _mode(self) -> str:
        """Shadow until Sunflow writes to the heat pump for real."""
        return ACTIVE if self._setpoint.get("mode") == ACTIVE else SHADOW

    @property
    def available(self) -> bool:
        """Unavailable while the App does not report the heat pump."""
        return super().available and self._pump is not None

    @property
    def native_value(self) -> float | int | None:
        """The value from the App; unknown without one (never 0 instead)."""
        if self._key == "flow_target":
            return self._flow.get("target_c")
        if self._key == "setpoint":
            return self._setpoint.get("written_c")
        return self._setpoint.get("writes_today")

    @property
    def icon(self) -> str:
        """The ghost in the shadow; the name stays the same when Sunflow writes for real."""
        return ICON_SHADOW if self._mode == SHADOW else ICONS_ACTIVE[self._key]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """mode, and for the set value what is pending, when it was written and why, what holds it back."""
        attributes: dict[str, Any] = {"mode": self._mode}
        if self._key == "setpoint":
            setpoint = self._setpoint
            attributes |= {name: setpoint.get(key) for key, name in SETPOINT_ATTRIBUTES.items()}
        return attributes
