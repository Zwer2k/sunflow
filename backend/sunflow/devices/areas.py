"""What Home Assistant knows about the rooms of a house: its areas with their sensors, lights, covers and windows."""

from collections.abc import Iterable
from typing import Any

from .discovery import Snapshot

# What a binary sensor at an opening of a room is, and covers that close one instead of shading it
OPENINGS = {"window", "door", "opening", "garage_door"}
GATES = {"door", "garage", "gate", "window"}


def room_kind(entity_id: str, attributes: dict[str, Any]) -> str:
    """What an entity tells of a room: temperature, humidity, climate, light, cover, window, else other."""
    domain = entity_id.partition(".")[0]
    device_class = attributes.get("device_class")
    if domain in {"light", "climate"}:
        return domain
    if domain == "cover" and device_class != "awning":
        return "window" if device_class in GATES else "cover"
    if domain == "sensor" and device_class in {"temperature", "humidity"}:
        return str(device_class)
    return "window" if domain == "binary_sensor" and device_class in OPENINGS else "other"


def areas_with_entities(areas: Iterable[dict[str, Any]], snapshot: Snapshot) -> list[dict[str, Any]]:
    """Each area with what it tells of a room: {area_id, name, temperature, humidity (the sensors chosen in Home Assistant), entities: [{entity_id, name, kind}]}."""
    of_device = {device["id"]: device.get("area_id") for device in snapshot.devices if "id" in device}
    found: dict[str, list[dict[str, Any]]] = {}
    for entry in snapshot.entities:
        entity_id = entry["entity_id"]
        state = snapshot.states.get(entity_id)
        area = entry.get("area_id") or of_device.get(entry.get("device_id"))
        # Diagnostic values are of the device (its own temperature), not of the room
        if area is None or state is None or entry.get("entity_category") or entry.get("hidden_by") or entry.get("disabled_by"):
            continue
        attributes = state.get("attributes") or {}
        kind = room_kind(entity_id, attributes)
        # A group repeats what its members tell
        if kind != "other" and "entity_id" not in attributes:
            found.setdefault(area, []).append({"entity_id": entity_id, "name": attributes.get("friendly_name") or entity_id, "kind": kind})
    return sorted((
        {
            "area_id": area["area_id"], "name": area.get("name") or area["area_id"],
            "temperature": area.get("temperature_entity_id"), "humidity": area.get("humidity_entity_id"),
            "entities": sorted(found.get(area["area_id"], []), key=lambda entity: str(entity["entity_id"])),
        }
        for area in areas
    ), key=lambda area: str(area["name"]).casefold())
