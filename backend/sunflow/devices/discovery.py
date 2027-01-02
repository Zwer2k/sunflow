"""Discovery of integrations and devices in Home Assistant."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatch
import logging
from typing import Any, Protocol

from sunflow.ha import HAClient, HAError

from .profiles import ProfileLibrary

_LOGGER = logging.getLogger(__name__)


@dataclass(kw_only=True)
class DiscoveredDevice:
    """A Home Assistant device and the profile matched to it."""

    device_id: str
    name: str
    manufacturer: str | None
    model: str | None
    entity_count: int
    profile: str | None
    capabilities: list[str] = field(default_factory=list)
    components: list[DiscoveredDevice] = field(default_factory=list)
    # Entities the profile needs that are disabled in Home Assistant (enabled when taken over)
    disabled_entities: list[str] = field(default_factory=list)
    # A device of a supported integration no profile fits: the closest profile and what it lacks
    mismatch: dict[str, Any] | None = None
    # Sunflow writes to the device beyond the capabilities' control (the flow control of a heat pump)
    writes: bool = False
    # A device only adding values to another one (the UART device next to a heat pump's CAN device): that
    # device's profile
    companion_of: str | None = None


@dataclass(kw_only=True)
class DiscoveredIntegration:
    """A config entry of an integration."""

    entry_id: str
    domain: str
    name: str
    title: str
    state: str
    supported: bool
    in_energy_dashboard: bool
    devices: list[DiscoveredDevice] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class Snapshot:
    """Registry data needed for matching."""

    entries: list[dict[str, Any]]
    devices: list[dict[str, Any]]
    entities: list[dict[str, Any]]
    states: dict[str, dict[str, Any]]
    energy_prefs: dict[str, Any] | None
    integration_names: dict[str, str] = field(default_factory=dict)
    # Devices whose values stand still, by since when (sunflow.devices.frozen)
    frozen: dict[str, datetime] = field(default_factory=dict)


def as_sub_device(device: dict[str, Any], parents: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """A child device (ChildDeviceInfo, HA 2026.11+) in the form of a sub-device with via_device_id.

    Children name one config entry and their parent, and no manufacturer or model of their own.
    """
    if "parent_device_id" not in device or "config_entries" in device:
        return device
    parent = parents.get(device["parent_device_id"], {})
    return device | {
        "config_entries": [device["config_entry_id"]] if device.get("config_entry_id") else [],
        "via_device_id": device["parent_device_id"],
        "manufacturer": parent.get("manufacturer"),
        "model": None,
        "child": True,
    }


async def _fetch_registries(client: HAClient) -> Snapshot:
    entries, devices, entities, energy_prefs = await asyncio.gather(
        client.get_config_entries(),
        client.get_device_registry(),
        client.get_entity_registry(),
        client.get_energy_prefs(),
    )
    manifests = await client.command(
        "manifest/list", integrations=sorted({e["domain"] for e in entries})
    )
    parents = {d["id"]: d for d in devices}
    return Snapshot(
        entries=entries,
        devices=[as_sub_device(d, parents) for d in devices],
        entities=entities,
        states={},
        energy_prefs=energy_prefs,
        integration_names={m["domain"]: m["name"] for m in manifests},
    )


class Contributor(Protocol):
    """Adds devices that are not in Home Assistant (sunflow.direct.hub.DirectHub)."""

    def contribute(self, snapshot: Snapshot) -> Snapshot:
        """Snapshot with the own devices added."""


class FrozenCheck(Protocol):
    """Takes out the values of devices that stand still (sunflow.devices.frozen.FrozenValues)."""

    def check(self, snapshot: Snapshot) -> None:
        """Look again which devices stand still."""

    def mask(self, snapshot: Snapshot) -> Snapshot:
        """The snapshot without their measured values."""


async def fetch_snapshot(client: HAClient, direct: Contributor | None = None) -> Snapshot:
    """Fetch registries, states and energy preferences."""
    registries, states = await asyncio.gather(_fetch_registries(client), client.get_states())
    snapshot = replace(registries, states={s["entity_id"]: s for s in states})
    return direct.contribute(snapshot) if direct else snapshot


def _apply_state_change(states: dict[str, dict[str, Any]], event: dict[str, Any]) -> None:
    """Apply a state_changed event; an older state than the one known is ignored."""
    data = event.get("data", {})
    entity_id, new = data.get("entity_id"), data.get("new_state")
    if entity_id is None:
        return
    if new is None:
        states.pop(entity_id, None)
    elif (known := states.get(entity_id)) is None or known.get("last_updated", "") <= new.get("last_updated", ""):
        states[entity_id] = new


GAP_STATES = {"unknown", "unavailable"}
# Inverter integrations report single failed reads as "unknown"; longer outages stay visible
GAP_BRIDGE = timedelta(minutes=15)


class SnapshotCache:
    """Shares snapshots between requests to spare Home Assistant.

    Registries and all states are several MB on large installations; fetching them
    for every poll of every open browser tab slows Home Assistant itself down.
    Registries change rarely and are reused for longer than the states.
    """

    def __init__(
        self,
        client: HAClient,
        registry_ttl: timedelta = timedelta(minutes=2),
        states_ttl: timedelta = timedelta(seconds=4),
        direct: Contributor | None = None,
        live: bool = False,
        frozen: FrozenCheck | None = None,
    ) -> None:
        """Initialize the cache; live keeps the states current from state_changed events.

        frozen takes the values of devices that stand still out.
        """
        self._frozen = frozen
        self._client = client
        self._live = live
        # Per connection (generation): all states, updated by events instead of fetched again
        self._live_states: dict[str, dict[str, Any]] | None = None
        self._live_generation = -1
        self._live_buffer: list[dict[str, Any]] | None = None
        self._live_failed = -1
        self._direct = direct
        self._registry_ttl = registry_ttl
        self._states_ttl = states_ttl
        self._lock = asyncio.Lock()
        self._registries: Snapshot | None = None
        self._registries_at = datetime.min.replace(tzinfo=UTC)
        self._snapshot: Snapshot | None = None
        self._states_at = datetime.min.replace(tzinfo=UTC)
        self._generation = -1
        # Last valid state per entity, to bridge short "unknown" phases (e.g. Modbus read errors)
        self._last_good: dict[str, tuple[dict[str, Any], datetime]] = {}
        # Called with every state_changed event, unbridged (e.g. to see a node going unavailable)
        self._listeners: list[Callable[[dict[str, Any]], None]] = []

    def add_state_listener(self, listener: Callable[[dict[str, Any]], None]) -> None:
        """Call listener with every state_changed event while states are followed live."""
        self._listeners.append(listener)

    async def get(self, fresh: bool = False) -> Snapshot:
        """Return a snapshot; fresh refetches registries and states."""
        # One fetch at a time: concurrent requests wait and reuse its result
        async with self._lock:
            now = datetime.now(UTC)
            registries = await self._current_registries(now, fresh)
            refreshed = False
            if fresh or self._snapshot is None or now - self._states_at > self._states_ttl:
                states = await self._kept_states() or await self._client.get_states()
                self._snapshot = replace(registries, states=self._bridge_gaps(states, now))
                self._states_at = now
                refreshed = True
            # Direct devices are polled on their own; their latest values are always added
            snapshot = self._direct.contribute(self._snapshot) if self._direct else self._snapshot
            if self._frozen is None:
                return snapshot
            if refreshed:
                self._frozen.check(snapshot)
            return self._frozen.mask(snapshot)

    async def current(self) -> Snapshot:
        """The states this moment, an unavailable entity as such: what a write is decided and checked with."""
        if not getattr(self._client, "connected", True):
            # The states kept from before the connection was lost would look settled
            raise HAError("Not connected to Home Assistant")
        async with self._lock:
            registries = await self._current_registries(datetime.now(UTC))
            states = await self._kept_states() or await self._client.get_states()
        snapshot = replace(registries, states={state["entity_id"]: state for state in states})
        return self._direct.contribute(snapshot) if self._direct else snapshot

    async def current_direct(self) -> Snapshot:
        """Like current(), for a directly connected device: while Home Assistant is away only those devices."""
        try:
            return await self.current()
        except HAError:
            if self._direct is None:
                raise
            return self._direct.contribute(Snapshot(entries=[], devices=[], entities=[], states={}, energy_prefs=None))

    async def _current_registries(self, now: datetime, fresh: bool = False) -> Snapshot:
        # After a reconnect (e.g. Home Assistant restarted) everything may have changed
        reconnected = getattr(self._client, "generation", 0) != self._generation
        if fresh or reconnected or self._registries is None or now - self._registries_at > self._registry_ttl:
            self._registries = await _fetch_registries(self._client)
            self._registries_at = now
            self._generation = getattr(self._client, "generation", 0)
            self._snapshot = None
        return self._registries

    async def _kept_states(self) -> list[dict[str, Any]] | None:
        """All states as kept current by events; None without a subscription (then fetched).

        Fetching all states is several MB on large installations and slowed every page that
        opened after a few seconds without a request.
        """
        generation = getattr(self._client, "generation", 0)
        if not self._live or self._live_failed == generation:
            return None
        if self._live_generation != generation:
            # A reconnect ends the old subscription; events during the fetch are applied after it
            self._live_states, self._live_buffer = None, []
            try:
                await self._client.subscribe(self._on_state_changed, event_type="state_changed")
                states = await self._client.get_states()
            except HAError as err:
                _LOGGER.warning("Cannot follow state changes, fetching states per request: %s", err)
                self._live_failed, self._live_buffer = generation, None
                return None
            by_entity = {state["entity_id"]: state for state in states}
            for event in self._live_buffer:
                _apply_state_change(by_entity, event)
            self._live_states, self._live_buffer, self._live_generation = by_entity, None, generation
        return list(self._live_states.values())

    def _on_state_changed(self, event: dict[str, Any]) -> None:
        for listener in self._listeners:
            try:
                listener(event)
            except Exception:  # noqa: BLE001 - one listener must not stop the states
                _LOGGER.exception("State listener failed")
        if self._live_states is not None:
            _apply_state_change(self._live_states, event)
        elif self._live_buffer is not None:
            self._live_buffer.append(event)

    def _bridge_gaps(self, states: list[dict[str, Any]], now: datetime) -> dict[str, dict[str, Any]]:
        """States by entity; a briefly unavailable value keeps its last valid state."""
        result = {}
        for state in states:
            entity_id = state["entity_id"]
            if state.get("state") not in GAP_STATES:
                self._last_good[entity_id] = (state, now)
            elif (good := self._last_good.get(entity_id)) is not None and now - good[1] <= GAP_BRIDGE:
                state = good[0]
            result[entity_id] = state
        return result


def energy_entity_ids(prefs: dict[str, Any] | None) -> set[str]:
    """Return all entity ids referenced by the energy dashboard."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and "." in value and " " not in value:
            found.add(value)

    walk(prefs)
    return found


def _is_battery(state: dict[str, Any]) -> bool:
    """A battery level sensor; one reading exactly 0 % belongs to a hybrid inverter without a battery."""
    if state.get("attributes", {}).get("device_class") != "battery":
        return False
    try:
        return float(state["state"]) != 0
    except KeyError, TypeError, ValueError:
        return True


# Share of entity keys two devices have in common from which a sub-device is a peer of its parent
PEER_OVERLAP = 0.5
PEER_MIN_SHARED = 3


def _keys(entities: list[dict[str, Any]]) -> set[str]:
    """Entity keys of a device: the unique_ids without the prefix they all share (serial, hub name)."""
    ids = [e.get("unique_id") or "" for e in entities]
    if len(ids) < 2:
        return set(ids)
    shortest, longest = min(ids), max(ids)
    prefix = shortest[: next((i for i, (a, b) in enumerate(zip(shortest, longest, strict=False)) if a != b), len(shortest))]
    cut = max(prefix.rfind("_"), prefix.rfind("-")) + 1
    return {i[cut:] for i in ids}


def is_peer(sub: list[dict[str, Any]], parent: list[dict[str, Any]]) -> bool:
    """A sub-device of the same kind as its parent (a second inverter of a cascade), not a part of it.

    Parts (battery, meter, a battery module) have keys of their own; a peer has mostly the same.
    """
    own, theirs = _keys(sub), _keys(parent)
    shared = len(own & theirs)
    return shared >= PEER_MIN_SHARED and shared >= PEER_OVERLAP * len(own | theirs)


def part_ids(snapshot: Snapshot, device_id: str, by_device: dict[str, list[dict[str, Any]]] | None = None) -> list[str]:
    """Sub-devices that are parts of a device (battery, meter, modules), without peers of its own kind.

    Child devices of a part belong to it (Fronius: SolarNet, its inverter, the inverter's MPPTs).
    """
    if by_device is None:
        ids = {device_id} | {d["id"] for d in snapshot.devices if d.get("via_device_id") == device_id}
        by_device = {}
        for entity in snapshot.entities:
            if entity.get("device_id") in ids:
                by_device.setdefault(entity["device_id"], []).append(entity)
    parent = by_device.get(device_id, [])
    parts = [
        d["id"]
        for d in snapshot.devices
        # A child device is a part by definition of Home Assistant
        if d.get("via_device_id") == device_id and (d.get("child") or not is_peer(by_device.get(d["id"], []), parent))
    ]
    # Grows while it is walked; a device is only added once, also when the registry holds a loop
    for part in parts:
        parts += [
            d["id"] for d in snapshot.devices
            if d.get("child") and d.get("via_device_id") == part and d["id"] not in parts and d["id"] != device_id
        ]
    return parts


def entity_has_key(entity: dict[str, Any], key: str) -> bool:
    """Return True if the entity's unique_id ends with the given key.

    A key may hold wildcards for parts the integration fills in, e.g. the serial of an
    attached battery in "battery_*_dc_power".
    """
    unique_id = entity.get("unique_id") or ""
    if any(c in key for c in "*?["):
        return fnmatch(unique_id, key) or fnmatch(unique_id, f"*_{key}") or fnmatch(unique_id, f"*-{key}")
    # Integrations join with "_" (solax_modbus, evcc) or "-" (go-e: "123456-select-frc-frc")
    return unique_id == key or unique_id.endswith((f"_{key}", f"-{key}"))


def match_profile(
    library: ProfileLibrary,
    domain: str,
    device: dict[str, Any],
    device_entities: list[dict[str, Any]],
    entry_has_battery: bool,
    by_model: bool = False,
) -> str | None:
    """Return the id of the first profile matching the device; by_model: only profiles naming a model."""
    for profile in library.for_integration(domain):
        match = profile["match"]
        if by_model and "model" not in match:
            continue
        if "has_battery" in match and match["has_battery"] != entry_has_battery:
            continue
        if "manufacturer" in match and match["manufacturer"] != device.get(
            "manufacturer"
        ):
            continue
        if "model" in match:
            patterns = match["model"] if isinstance(match["model"], list) else [match["model"]]
            if not any(fnmatch(device.get("model") or "", pattern) for pattern in patterns):
                continue
        if not all(
            any(entity_has_key(e, key) for e in device_entities)
            for key in match.get("requires", [])
        ):
            continue
        if any(entity_has_key(e, key) for e in device_entities for key in match.get("excludes", [])):
            continue
        return profile["profile"]
    return None


def match_problems(
    library: ProfileLibrary,
    domain: str,
    device: dict[str, Any],
    device_entities: list[dict[str, Any]],
    entry_has_battery: bool,
) -> dict[str, Any] | None:
    """Why no profile of the integration fits the device: the closest one, its unmet conditions and missing keys."""
    best: tuple[int, dict[str, Any]] | None = None
    for profile in library.for_integration(domain):
        match = profile["match"]
        conditions = []
        if "has_battery" in match and match["has_battery"] != entry_has_battery:
            conditions.append("battery" if match["has_battery"] else "no_battery")
        if "manufacturer" in match and match["manufacturer"] != device.get("manufacturer"):
            conditions.append("manufacturer")
        if "model" in match:
            patterns = match["model"] if isinstance(match["model"], list) else [match["model"]]
            if not any(fnmatch(device.get("model") or "", pattern) for pattern in patterns):
                conditions.append("model")
        if any(entity_has_key(e, key) for e in device_entities for key in match.get("excludes", [])):
            conditions.append("excluded")
        missing = [k for k in match.get("requires", []) if not any(entity_has_key(e, k) for e in device_entities)]
        # A wrong model or battery weighs more than a missing entity, which may only be disabled
        score = 10 * len(conditions) + len(missing)
        # Another integration of the same domain has none of the profile's keys: its names would only mislead
        own = {*match.get("requires", []), *(s["key"] for s in profile.get("roles", {}).values() if "key" in s and not s.get("optional"))}
        if own and not any(entity_has_key(e, k) for e in device_entities for k in own):
            score += 100
        if best is None or score < best[0]:
            best = (score, {"profile": profile["profile"], "name": profile.get("name"), "conditions": conditions, "missing_keys": missing})
    return best[1] if best else None


# Profile sections whose steps write entities
WRITING_SECTIONS = ("primitive", "battery_control", "pv_limit", "charge_control", "phase_switch", "control_mode")


def needed_keys(profile: dict[str, Any]) -> set[str]:
    """Entity keys a profile cannot work without: matching, required roles and everything it writes."""
    keys = set(profile.get("match", {}).get("requires", []))
    keys |= {spec["key"] for spec in profile.get("roles", {}).values() if "key" in spec and not spec.get("optional")}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for name, value in node.items():
                if name == "key" and isinstance(value, str):
                    keys.add(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for section in WRITING_SECTIONS:
        walk(profile.get(section))
    return keys


# Pseudo integration of the devices Sunflow talks to itself (sunflow.direct); their model is the profile id
DIRECT_DOMAIN = "sunflow_direct"
# Integrations many unrelated devices share (MQTT: Zigbee2MQTT, ebusd, Tasmota ...): supported only where a device
# fits a profile, and a device without a profile is only explained when it carries a key a profile requires
SHARED_INTEGRATIONS = frozenset({"mqtt"})


def _carries_required_key(library: ProfileLibrary, domain: str, entities: list[dict[str, Any]]) -> bool:
    return any(
        any(entity_has_key(e, key) for e in entities)
        for profile in library.for_integration(domain) for key in profile.get("match", {}).get("requires", [])
    )


def companion_models(library: ProfileLibrary, domain: str) -> list[tuple[str, dict[str, Any]]]:
    """(profile, spec) of the further devices the integration's profiles read roles from (e.g. the water side
    and the UART device of a heat pump)."""
    return [
        (profile["profile"], spec)
        for profile in library.for_integration(domain)
        for spec in (profile.get("devices") or {}).values()
    ]


def _discovered_device(
    library: ProfileLibrary,
    domain: str,
    device: dict[str, Any],
    device_entities: list[dict[str, Any]],
    entity_count: int,
    has_battery: bool,
    is_component: bool,
    sub: bool,
    explain: bool,
) -> DiscoveredDevice:
    """One device with its profile; sub is set for a device below another of the entry, explain names why
    no profile fits (supported integrations)."""
    if domain == DIRECT_DOMAIN:
        profile_id = device.get("model") if device.get("model") in library.profiles else None
    elif is_component:
        # A part with a model a profile names is a device of its own (the bus devices below a bridge)
        profile_id = match_profile(library, domain, device, device_entities, has_battery, by_model=True)
    else:
        profile_id = match_profile(library, domain, device, device_entities, has_battery)
    if sub and profile_id is None:
        is_component = True
    profile = library.profiles[profile_id] if profile_id else None
    needed = needed_keys(profile) if profile else set()
    disabled = {e["entity_id"] for e in device_entities if e.get("disabled_by") and any(entity_has_key(e, key) for key in needed)}
    mismatch = (
        match_problems(library, domain, device, device_entities, has_battery)
        if profile_id is None and not is_component and explain
        else None
    )
    return DiscoveredDevice(
        device_id=device["id"],
        name=device.get("name_by_user") or device.get("name") or device["id"],
        manufacturer=device.get("manufacturer"),
        model=device.get("model"),
        entity_count=entity_count,
        disabled_entities=sorted(disabled),
        profile=profile_id,
        capabilities=profile["capabilities"] if profile else [],
        mismatch=mismatch,
        writes=bool(profile and "flow_control" in profile),
    )


def discover(
    snapshot: Snapshot, library: ProfileLibrary, optimizer_entries: frozenset[str] = frozenset()
) -> list[DiscoveredIntegration]:
    """Build the integration and device overview for the setup wizard; optimizer_entries count as supported."""
    energy_ids = energy_entity_ids(snapshot.energy_prefs)
    supported_domains = library.integrations

    entities_by_device: dict[str, list[dict[str, Any]]] = {}
    entities_by_entry: dict[str, list[dict[str, Any]]] = {}
    # Integrations disable control entities by default; profiles match on them as well
    all_by_device: dict[str, list[dict[str, Any]]] = {}
    for entity in snapshot.entities:
        if device_id := entity.get("device_id"):
            all_by_device.setdefault(device_id, []).append(entity)
        if entity.get("disabled_by"):
            continue
        if device_id := entity.get("device_id"):
            entities_by_device.setdefault(device_id, []).append(entity)
        if entry_id := entity.get("config_entry_id"):
            entities_by_entry.setdefault(entry_id, []).append(entity)

    result: list[DiscoveredIntegration] = []
    for entry in snapshot.entries:
        entry_id = entry["entry_id"]
        domain = entry["domain"]
        entry_entities = entities_by_entry.get(entry_id, [])
        in_energy = any(e["entity_id"] in energy_ids for e in entry_entities)
        supported = domain in supported_domains or domain == DIRECT_DOMAIN or entry_id in optimizer_entries
        if not supported and not in_energy:
            continue

        entry_devices = [
            d
            for d in snapshot.devices
            if entry_id in d.get("config_entries", [])
            and all_by_device.get(d["id"])
        ]
        entry_device_ids = {d["id"] for d in entry_devices}
        parts = {d["id"]: part_ids(snapshot, d["id"], all_by_device) for d in entry_devices}
        part_of = {part for owned in parts.values() for part in owned}
        by_id: dict[str, DiscoveredDevice] = {}
        for device in entry_devices:
            # A device is matched with its parts: huawei_solar has the battery's entities on "Batteries"
            group = [device["id"], *parts[device["id"]]]
            has_battery = any(
                _is_battery(snapshot.states.get(e["entity_id"], {})) for d in group for e in entities_by_device.get(d, [])
            )
            sub = device.get("via_device_id") in entry_device_ids
            # A part with its own profile is matched on its own entities
            own = all_by_device.get(device["id"], []) if sub and device["id"] in part_of else None
            by_id[device["id"]] = _discovered_device(
                library, domain, device, own if own is not None else [e for d in group for e in all_by_device.get(d, [])],
                len(entities_by_device.get(device["id"], [])), has_battery,
                # Parts and peers without a profile of their own (battery modules) are shown with their parent
                is_component=sub and device["id"] in part_of,
                sub=sub,
                explain=domain in supported_domains and (
                    domain not in SHARED_INTEGRATIONS or _carries_required_key(library, domain, all_by_device.get(device["id"], []))
                ),
            )
        from .resolver import device_fits  # noqa: PLC0415 - the resolver imports this module

        companions = companion_models(library, domain)
        for device in entry_devices:
            discovered = by_id[device["id"]]
            if discovered.profile is None:
                discovered.companion_of = next(
                    (p for p, spec in companions if device_fits(spec, device, all_by_device.get(device["id"], []))), None
                )
                if discovered.companion_of is not None:
                    # Read with the device of its profile, no candidate of its own
                    discovered.mismatch = None
            recognized = discovered.profile is not None or discovered.companion_of is not None
            if recognized and (parent := by_id.get(device.get("via_device_id"))) is not None:
                # A device carrying a recognized part or a profile's companion (a bridge with its bus device)
                # is no candidate itself
                parent.mismatch = None
        if domain in SHARED_INTEGRATIONS and not any(d.profile or d.companion_of or d.mismatch for d in by_id.values()):
            supported = False
            if not in_energy:
                continue
        integration = DiscoveredIntegration(
            entry_id=entry_id,
            domain=domain,
            name=snapshot.integration_names.get(domain, domain),
            title=entry["title"],
            state=entry["state"],
            supported=supported,
            in_energy_dashboard=in_energy,
        )
        for device in entry_devices:
            discovered = by_id[device["id"]]
            # A peer with its own profile (second inverter of a cascade) is a device of its own
            if discovered.profile is None and (parent_id := device.get("via_device_id")) in by_id:
                by_id[parent_id].components.append(discovered)
            else:
                integration.devices.append(discovered)
        result.append(integration)

    result.sort(key=lambda i: (not i.supported, not i.in_energy_dashboard, i.title))
    return result
