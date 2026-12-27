"""Diagnosis of heat pumps for the data export (design/heat_pump_device.md 4).

What it takes to support a heat pump of another make, or to find out why one is not recognized, written into
the export as heat_pump_diagnosis.json: the devices that are or look like heat pumps with their registry entries,
every entity with its unique_id, state and attributes (options, range, step), the recorder's history of these
entities, the closest profile with what it misses, and per configured heat pump how its roles are bound.

A device looks like a heat pump when enough of its entities carry keys of the roles of a heat pump profile of its
integration (CANDIDATE_KEYS), whether or not that profile matches; devices of the same make in the same config
entry come along (e.g. the other bus devices of an ebusd). Nothing else of Home Assistant is included.
"""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sunflow.devices.discovery import (
    Snapshot,
    entity_has_key,
    match_problems,
    match_profile,
)
from sunflow.devices.profiles import ProfileLibrary
from sunflow.devices.resolver import named_devices, preview

from .link import links_heat_pump

FORMAT = 1
# Keys of a heat pump profile's roles a device must carry to count as a candidate
CANDIDATE_KEYS = 3
# History of the candidates' entities: days back, entities per recorder query, rows kept per entity (newest)
HISTORY_DAYS = 7
HISTORY_CHUNK = 40
HISTORY_ROWS_MAX = 20_000
# Registry fields of a device and an entity worth keeping
DEVICE_FIELDS = ("id", "name", "name_by_user", "manufacturer", "model", "model_id", "hw_version", "sw_version",
                 "via_device_id", "config_entries", "disabled_by", "entry_type")
ENTITY_FIELDS = ("entity_id", "unique_id", "platform", "device_id", "disabled_by", "hidden_by", "entity_category",
                 "original_name", "translation_key", "has_entity_name")

Query = Callable[..., Awaitable[Any]]


def _role_keys(profile: dict[str, Any]) -> set[str]:
    return {spec["key"] for spec in (profile.get("roles") or {}).values() if isinstance(spec.get("key"), str)}


def _domain(snapshot: Snapshot, device: dict[str, Any]) -> str | None:
    entries = {e.get("entry_id"): e.get("domain") for e in snapshot.entries}
    return next((entries[e] for e in device.get("config_entries") or [] if e in entries), None)


def candidates(snapshot: Snapshot, library: ProfileLibrary, configured: list[str]) -> list[str]:
    """Ids of the devices to diagnose: the configured heat pumps, devices carrying CANDIDATE_KEYS keys of a heat
    pump profile of their integration, the further devices the configured ones read from, and devices of the
    same make in the same config entry as any of these."""
    by_device: dict[str, list[dict[str, Any]]] = {}
    for entity in snapshot.entities:
        by_device.setdefault(entity.get("device_id") or "", []).append(entity)
    heat_pumps = [p for p in library.profiles.values() if links_heat_pump(p)]
    found: set[str] = {d for d in configured if any(x["id"] == d for x in snapshot.devices)}
    for device in snapshot.devices:
        domain = _domain(snapshot, device)
        entities = by_device.get(device["id"], [])
        for profile in heat_pumps:
            if profile.get("match", {}).get("integration") != domain:
                continue
            keys = _role_keys(profile)
            if sum(1 for key in keys if any(entity_has_key(e, key) for e in entities)) >= min(CANDIDATE_KEYS, len(keys)):
                found.add(device["id"])
                break
    for device_id in list(found):
        profile = next((library.profiles[p] for p in _profiles_of(snapshot, library, device_id, by_device) if p in library.profiles), None)
        if profile:
            found |= {other for other in named_devices(profile, snapshot, device_id).values() if other}
    makes = {
        (d.get("manufacturer"), entry)
        for d in snapshot.devices if d["id"] in found and d.get("manufacturer")
        for entry in d.get("config_entries") or []
    }
    for device in snapshot.devices:
        if any((device.get("manufacturer"), entry) in makes for entry in device.get("config_entries") or []):
            found.add(device["id"])
    return sorted(found)


def _profiles_of(snapshot: Snapshot, library: ProfileLibrary, device_id: str, by_device: dict[str, list[dict[str, Any]]]) -> list[str]:
    device = next(d for d in snapshot.devices if d["id"] == device_id)
    domain = _domain(snapshot, device) or ""
    found = match_profile(library, domain, device, by_device.get(device_id, []), False)
    return [found] if found else []


def device_record(snapshot: Snapshot, library: ProfileLibrary, device: dict[str, Any]) -> dict[str, Any]:
    """A device with its entities (registry, state, attributes) and, without a profile, the closest one."""
    entities = [e for e in snapshot.entities if e.get("device_id") == device["id"]]
    domain = _domain(snapshot, device) or ""
    profile = match_profile(library, domain, device, entities, False)
    records = []
    for entity in sorted(entities, key=lambda e: e["entity_id"]):
        state = snapshot.states.get(entity["entity_id"]) or {}
        records.append({k: entity.get(k) for k in ENTITY_FIELDS} | {
            "state": state.get("state"),
            "attributes": state.get("attributes"),
            "last_changed": state.get("last_changed"),
            "last_updated": state.get("last_updated"),
            "last_reported": state.get("last_reported"),
        })
    return {k: device.get(k) for k in DEVICE_FIELDS} | {
        "integration": domain,
        "profile": profile,
        "closest_profile": None if profile else match_problems(library, domain, device, entities, False),
        "entities": records,
    }


def heat_pump_record(snapshot: Snapshot, library: ProfileLibrary, device: Any, link: dict[str, Any] | None,
                     infos: dict[str, Any]) -> dict[str, Any]:
    """A configured heat pump: its profile, the status of the link and per role the entity, value and what it offers."""
    profile = library.profiles.get(device.profile) or {}
    overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
    roles = []
    if profile:
        for value in preview(profile, snapshot, device.ha_device_id, overrides):
            info = infos.get(value.role)
            roles.append({
                "role": value.role, "entity_id": value.entity_id, "raw_state": value.raw_state, "value": value.value,
                "unit": value.unit, "overridden": value.role in overrides,
                "info": None if info is None else {
                    "domain": info.domain, "unit": info.unit, "options": sorted(info.options) if info.options else None,
                    "minimum": info.minimum, "maximum": info.maximum, "step": info.step,
                },
            })
    return {
        "id": device.id, "name": device.name, "ha_device_id": device.ha_device_id, "profile": device.profile,
        "profile_version": device.profile_version, "link": link,
        "further_devices": named_devices(profile, snapshot, device.ha_device_id) if profile else {},
        "roles": roles,
    }


def _trim(rows: list[dict[str, Any]]) -> list[list[Any]]:
    """Compact rows [time (s), state] of the recorder's minimal response, the newest HISTORY_ROWS_MAX."""
    out = []
    for row in rows[-HISTORY_ROWS_MAX:]:
        at = row.get("lu") if "lu" in row else row.get("last_updated") or row.get("last_changed")
        out.append([at, row.get("s", row.get("state"))])
    return out


async def history(query: Query, entity_ids: list[str], now: datetime) -> dict[str, Any]:
    """The recorder's states of the entities over HISTORY_DAYS, without attributes; per chunk an error is kept."""
    start = now - timedelta(days=HISTORY_DAYS)
    result: dict[str, Any] = {}
    errors = []
    for i in range(0, len(entity_ids), HISTORY_CHUNK):
        chunk = entity_ids[i:i + HISTORY_CHUNK]
        try:
            answer = await query(
                "history/history_during_period", start_time=start.isoformat(), end_time=now.isoformat(),
                entity_ids=chunk, minimal_response=True, no_attributes=True, significant_changes_only=False,
            )
        except Exception as err:  # noqa: BLE001 - one chunk must not spoil the export
            errors.append({"entities": chunk, "error": str(err)})
            continue
        for entity_id, rows in (answer or {}).items():
            result[entity_id] = _trim(rows or [])
    return {"since": start.isoformat(), "until": now.isoformat(), "states": result, "errors": errors}


async def diagnosis(
    query: Query, snapshot: Snapshot, library: ProfileLibrary, config: Any, links: dict[str, dict[str, Any]],
    infos: Callable[[str], dict[str, Any]], now: datetime,
) -> dict[str, Any]:
    """Everything the export holds about heat pumps (see the module docstring)."""
    pumps = [d for d in [*config.devices, *config.disabled_devices] if links_heat_pump(library.profiles.get(d.profile) or {})]
    ids = candidates(snapshot, library, [d.ha_device_id for d in pumps])
    devices = [d for d in snapshot.devices if d["id"] in ids]
    entity_ids = sorted(e["entity_id"] for e in snapshot.entities if e.get("device_id") in ids and not e.get("disabled_by"))
    return {
        "format": FORMAT,
        "created": now.isoformat(),
        "heat_pumps": [heat_pump_record(snapshot, library, d, links.get(d.id), infos(d.id)) for d in pumps],
        "devices": [device_record(snapshot, library, d) for d in devices],
        "history": await history(query, entity_ids, now) if entity_ids else None,
    }
