"""A replica of an Elco AEROTOP read through ebusd's MQTT discovery (profile mqtt/ebusd_elco_aerotop): the
devices "energymgr" and "heatpump" in Home Assistant's MQTT config entry, next to a Zigbee2MQTT device of the
same entry. unique_ids are built as ebusd does (ebusd_<circuit>_<message>_<field>), states as text."""

from typing import Any

from sunflow.devices.discovery import Snapshot

ENTRY = "entry_mqtt"
EM, HP, ZIGBEE = "dev_em", "dev_hp", "dev_zigbee"
# key -> (domain, state, attributes)
ENERGYMGR: dict[str, tuple[str, str, dict[str, Any]]] = {
    "ext_temp_ext_temp": ("sensor", "4.5", {"unit_of_measurement": "°C"}),
    "z1_setpoint_temp_z1_setpoint_temp": ("sensor", "31.0", {"unit_of_measurement": "°C"}),
    "heat_mode": ("sensor", "heating", {}),
    "z1_heat_therm_type_selection": ("sensor", "fixed", {}),
    "z1_heat_setpoint_temp_set": ("number", "31.0", {"unit_of_measurement": "°C", "min": 20, "max": 45, "step": 0.5}),
    "z1_heat_slope": ("number", "0.6", {"min": 0.2, "max": 1.0, "step": 0.1}),
    "z1_heat_offset": ("number", "0", {"min": -7, "max": 7, "step": 1}),
    "z1_day_temp": ("number", "21.0", {"unit_of_measurement": "°C", "min": 10, "max": 30, "step": 0.5}),
    "z1_night_temp": ("number", "18.0", {"unit_of_measurement": "°C", "min": 10, "max": 30, "step": 0.5}),
    "z1_heat_temp_range": ("sensor", "low", {}),
    "z1_heat_room_temp_infl": ("number", "0", {"min": 0, "max": 20, "step": 1}),
    "error_error_code": ("sensor", "0", {}),
}
HEATPUMP: dict[str, tuple[str, str, dict[str, Any]]] = {
    "elco_hp_lwt_temp": ("sensor", "30.0", {"unit_of_measurement": "°C"}),
    "elco_hp_ewt_temp": ("sensor", "26.0", {"unit_of_measurement": "°C"}),
    "heatpump_compr_frequency": ("sensor", "42", {"unit_of_measurement": "Hz"}),
    "heatpump_flowmeter": ("sensor", "12.0", {"unit_of_measurement": "L/min"}),
    "heatpump_inverter_nominal_power": ("sensor", "0.9", {"unit_of_measurement": "kW"}),
    "heatpump_ext_unit_info_ext_temp": ("sensor", "4.0", {"unit_of_measurement": "°C"}),
}


class EbusdNode:
    """The two ebusd devices and a foreign device of the MQTT entry; states can be changed per key."""

    def __init__(self) -> None:
        """Initialize."""
        self.energymgr = {k: (d, s, dict(a)) for k, (d, s, a) in ENERGYMGR.items()}
        self.heatpump = {k: (d, s, dict(a)) for k, (d, s, a) in HEATPUMP.items()}

    def entity_id(self, key: str) -> str:
        """Entity id as ebusd's discovery names it."""
        circuit, table = ("energymgr", self.energymgr) if key in self.energymgr else ("heatpump", self.heatpump)
        return f"{table[key][0]}.ebusd_{circuit}_ebusd_{circuit}_{key}"

    def set(self, key: str, state: str) -> None:
        """Change the state of a key."""
        table = self.energymgr if key in self.energymgr else self.heatpump
        domain, _, attributes = table[key]
        table[key] = (domain, state, attributes)

    def snapshot(self) -> Snapshot:
        """Registries and states, with a Zigbee2MQTT plug in the same MQTT entry."""
        entities, states = [], {}
        for circuit, device, table in (("energymgr", EM, self.energymgr), ("heatpump", HP, self.heatpump)):
            for key, (domain, state, attributes) in table.items():
                entity_id = f"{domain}.ebusd_{circuit}_ebusd_{circuit}_{key}"
                entities.append({
                    "entity_id": entity_id, "unique_id": f"ebusd_{circuit}_{key}", "platform": "mqtt",
                    "device_id": device, "config_entry_id": ENTRY, "disabled_by": None,
                })
                states[entity_id] = {"entity_id": entity_id, "state": state, "attributes": attributes}
        entities.append({
            "entity_id": "sensor.plug_power", "unique_id": "0x00158d0001_power_zigbee2mqtt", "platform": "mqtt",
            "device_id": ZIGBEE, "config_entry_id": ENTRY, "disabled_by": None,
        })
        states["sensor.plug_power"] = {"entity_id": "sensor.plug_power", "state": "12", "attributes": {"unit_of_measurement": "W"}}
        return Snapshot(
            entries=[{"entry_id": ENTRY, "domain": "mqtt", "title": "MQTT", "state": "loaded"}],
            devices=[
                {"id": EM, "name": "ebusd energymgr", "manufacturer": "ebusd.eu", "model": "energymgr", "config_entries": [ENTRY], "via_device_id": None},
                {"id": HP, "name": "ebusd heatpump", "manufacturer": "ebusd.eu", "model": "heatpump", "config_entries": [ENTRY], "via_device_id": None},
                {"id": ZIGBEE, "name": "Plug", "manufacturer": "IKEA", "model": "TRETAKT", "config_entries": [ENTRY], "via_device_id": None},
            ],
            entities=entities,
            states=states,
            energy_prefs=None,
            integration_names={"mqtt": "MQTT"},
        )
