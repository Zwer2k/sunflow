"""A heat pump of the integration Daikin Heat Pump Control as Home Assistant sees it: config entry, a
bridge device with the bus devices "Daikin CAN" and "Daikin UART" below it, the device "Daikin Heat Pump"
with the values of the water side, entities and states."""

from typing import Any

from sunflow.devices.discovery import Snapshot
from sunflow.devices.resolver import bind_device_roles
from sunflow.heat_pump.entities import EntityInfo, role_infos

DOMAIN = "daikin_heat_pump_control"
PROFILE = "daikin_heat_pump_control/rocon"
ERRORS = ["no_error", "e9001", "e9002", "e9003", "e9004", "e9005", "w8006", "w8007", "unknown"]

# Entities of the CAN device: key -> domain and attributes as the integration reports them
CAN: dict[str, dict[str, Any]] = {
    "tv": {"domain": "sensor", "unit_of_measurement": "°C"},
    "tvbh": {"domain": "sensor", "unit_of_measurement": "°C"},
    "tr": {"domain": "sensor", "unit_of_measurement": "°C"},
    "target_supply_temperature": {"domain": "sensor", "unit_of_measurement": "°C"},
    "temperature_outside": {"domain": "sensor", "unit_of_measurement": "°C"},
    "ta2": {"domain": "sensor", "unit_of_measurement": "°C"},
    "bypass_valve": {"domain": "sensor", "unit_of_measurement": "%"},
    "total_electrical_energy": {"domain": "sensor", "unit_of_measurement": "kWh"},
    "status_kompressor": {"domain": "binary_sensor"},
    "mode_of_operating": {"domain": "sensor", "options": ["standby", "heating", "cooling", "defrosting", "hot_water"]},
    "error_code": {"domain": "sensor", "options": ERRORS},
    "operating_mode": {
        "domain": "select", "options": ["standby", "heating", "lowering", "summer", "cooling", "automatic_1", "automatic_2"],
    },
    "hk_function": {"domain": "select", "options": ["weather_dependent", "fixed"]},
    "outdoor_unit": {"domain": "select", "options": ["none", "4", "6", "8", "11", "14", "16"]},
    "room_therm": {"domain": "switch"},
    "max_target_flow_temp": {"domain": "number", "unit_of_measurement": "°C", "min": 20, "max": 90, "step": 0.1},
    "heating_curve": {"domain": "number", "min": 0, "max": 2.55, "step": 0.01},
    "target_room1_temperature": {"domain": "number", "unit_of_measurement": "°C", "min": 5, "max": 40, "step": 0.5},
    "heating_limit_day": {"domain": "select", "options": [*(str(d) for d in range(10, 41)), "off"]},
    "heating_curve_adaptation": {"domain": "switch"},
}
# Values of the water side (device "Daikin Heat Pump"), with the inputs whose source each names
WATER: dict[str, dict[str, Any]] = {
    "thermal_power": {"domain": "sensor", "unit_of_measurement": "kW", "inputs": ("flow", "return")},
    "tv_max": {"domain": "sensor", "unit_of_measurement": "°C", "inputs": ("flow",)},
    "tv_tvbh_delta": {"domain": "sensor", "unit_of_measurement": "K", "inputs": ("flow", "tvbh")},
}
# Entities of the UART device
UART: dict[str, dict[str, Any]] = {
    "tv": {"domain": "sensor", "unit_of_measurement": "°C"},
    "tv_bh": {"domain": "sensor", "unit_of_measurement": "°C"},
    "tr": {"domain": "sensor", "unit_of_measurement": "°C"},
    "inv_prim_current": {"domain": "sensor", "unit_of_measurement": "A"},
    "inverter_power": {"domain": "sensor", "unit_of_measurement": "kW"},
    "inv_freq": {"domain": "sensor", "unit_of_measurement": "rpm"},
    "mode_of_operating": {"domain": "sensor", "options": ["standby", "heating", "cooling", "defrosting", "hot_water"]},
}


class Node:
    """One config entry of the integration with a bridge, the CAN device, the water side and optionally the
    UART device; sources: the bus chosen for flow, return and tvbh (can, uart)."""

    def __init__(self, entry_id: str = "entry_dhpc", device_id: str = "dev_can", uart: bool = False) -> None:
        """Initialize."""
        self.entry_id, self.device_id = entry_id, device_id
        self.bridge_id = f"{device_id}_bridge"
        self.uart_id = f"{device_id}_uart" if uart else None
        self.water_id = f"{device_id}_water"
        self.can = {k: dict(v) for k, v in CAN.items()}
        self.water = {k: dict(v) for k, v in WATER.items()}
        self.uart = {k: dict(v) for k, v in UART.items()}
        self.sources = {"flow": "can", "return": "can", "tvbh": "can"}
        self.disabled: set[str] = set()

    def entity_id(self, key: str, bus: str = "can") -> str:
        """Entity id of a key on a bus device; the values of the water side keep the ids of CAN."""
        table = (self.can if key in self.can else self.water) if bus == "can" else self.uart
        return f"{table[key]['domain']}.daikin_{bus}_{key}"

    def _tables(self) -> list[tuple[str, dict[str, dict[str, Any]], str]]:
        tables = [("can", self.can, self.device_id), ("can", self.water, self.water_id)]
        return tables + ([("uart", self.uart, self.uart_id)] if self.uart_id else [])

    def _bus_entities(self, bus: str, table: dict[str, dict[str, Any]], device_id: str) -> list[dict[str, Any]]:
        return [
            {
                "entity_id": f"{spec['domain']}.daikin_{bus}_{key}",
                "unique_id": f"{self.entry_id}_{bus}_{key}",
                "platform": DOMAIN,
                "device_id": device_id,
                "config_entry_id": self.entry_id,
                "disabled_by": "integration" if f"{spec['domain']}.daikin_{bus}_{key}" in self.disabled else None,
            }
            for key, spec in table.items()
        ]

    def entities(self) -> list[dict[str, Any]]:
        """Registry entries: the bridge's diagnosis, the CAN entities and (with UART) the UART entities."""
        bridge = [{
            "entity_id": "sensor.daikin_bridge_hpsu_wifi_signal",
            "unique_id": f"{self.entry_id}_34b7da5e5340_wifi_signal",
            "platform": DOMAIN,
            "device_id": self.bridge_id,
            "config_entry_id": self.entry_id,
            "disabled_by": None,
        }]
        return bridge + [e for bus, table, device_id in self._tables() for e in self._bus_entities(bus, table, device_id)]

    def entry(self) -> dict[str, Any]:
        """The config entry."""
        return {"entry_id": self.entry_id, "domain": DOMAIN, "title": "Daikin Heat Pump Control", "state": "loaded"}

    def devices(self) -> list[dict[str, Any]]:
        """The device registry entries: bridge, CAN, the water side and (with UART) the UART device."""
        devices = [
            {"id": self.bridge_id, "name": "Daikin Bridge hpsu", "manufacturer": "wrfz", "model": "CAN + UART bridge",
             "config_entries": [self.entry_id], "via_device_id": None},
            {"id": self.device_id, "name": "Daikin CAN", "manufacturer": "Daikin", "model": "RoCon (CAN)",
             "config_entries": [self.entry_id], "via_device_id": self.bridge_id},
        ]
        devices.append(
            {"id": self.water_id, "name": "Daikin Heat Pump", "manufacturer": "Daikin", "model": "Water side (CAN/UART)",
             "config_entries": [self.entry_id], "via_device_id": None}
        )
        if self.uart_id:
            devices.append(
                {"id": self.uart_id, "name": "Daikin UART", "manufacturer": "Daikin", "model": "Indoor unit (UART)",
                 "config_entries": [self.entry_id], "via_device_id": self.bridge_id}
            )
        return devices

    def states(self, state: str = "1") -> dict[str, dict[str, Any]]:
        """Every enabled entity with the same state and the attributes the integration reports."""
        result = {}
        for bus, table, _device in self._tables():
            for key, spec in table.items():
                entity_id = f"{spec['domain']}.daikin_{bus}_{key}"
                if entity_id in self.disabled:
                    continue
                attributes = {k: v for k, v in spec.items() if k not in ("domain", "inputs")}
                attributes |= {f"{name}_source": self.sources[name] for name in spec.get("inputs", ())}
                result[entity_id] = {"entity_id": entity_id, "state": state, "attributes": attributes}
        return result


def snapshot(*nodes: Node, state: str = "1", extra_entries: list[dict[str, Any]] | None = None) -> Snapshot:
    """Registries and states of the nodes."""
    states: dict[str, dict[str, Any]] = {}
    for node in nodes:
        states |= node.states(state)
    return Snapshot(
        entries=[n.entry() for n in nodes] + (extra_entries or []),
        devices=[d for n in nodes for d in n.devices()],
        entities=[e for n in nodes for e in n.entities()],
        states=states,
        energy_prefs=None,
        integration_names={DOMAIN: "Daikin Heat Pump Control"},
    )


def infos(profile: dict[str, Any], node: Node | None = None, **attributes: dict[str, Any]) -> dict[str, EntityInfo | None]:
    """What the role entities of the node offer (attributes: key -> attributes replacing the CAN entity's)."""
    node = node or Node()
    for key, changed in attributes.items():
        table = node.can if key in node.can else node.water
        table[key] = {"domain": table[key]["domain"], **changed}
    snap = snapshot(node)
    return role_infos(profile, snap, node.device_id, bind_device_roles(profile, snap, node.device_id)[0])
