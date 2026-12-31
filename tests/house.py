"""A small Home Assistant for the control tests: its entities follow the action calls Sunflow makes."""

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sunflow.config.models import ControlSettings, DeviceConfig, SunflowConfig
from sunflow.control.controller import DeviceAccess, PlanController, TakeoverMarker, device_access
from sunflow.control.journal import ControlJournal
from sunflow.devices.discovery import Snapshot
from sunflow.devices.executor import EepromGuard
from sunflow.ha import HACommandError

from tests.test_control import NOW


class House:
    """One device (and its battery) or more of an integration, with states that follow the calls."""

    generation = 1

    def __init__(
        self, platform: str, states: dict[str, str], uids: dict[str, str] | None = None, maximum: dict[str, float] | None = None,
        owners: dict[str, str] | None = None,
    ) -> None:
        """states by entity id; uids: unique ids that differ from the entity id, maximum: of a number entity, owners: other devices than "dev"."""
        self.platform = platform
        self.values = dict(states)
        self._uids = uids or {}
        self._maximum = maximum or {}
        self._owners = owners or {}
        # Every call as (action, data, entity), and the values that arrived
        self.calls: list[tuple[str, dict[str, Any], str | None]] = []
        self.arrived: list[tuple[str, str]] = []

    def snapshot(self) -> Snapshot:
        """Registries and states as they are now."""
        device = {"config_entries": ["e"], "manufacturer": "X", "identifiers": [[self.platform, "SN1"]]}
        return Snapshot(
            entries=[{"entry_id": "e", "domain": self.platform, "title": "x", "state": "loaded"}],
            devices=[
                *(device | {"id": owner, "model": "M", "via_device_id": None} for owner in sorted({"dev", *self._owners.values()})),
                device | {"id": "bat", "model": "Batteries", "via_device_id": "dev"},
            ],
            entities=[
                {
                    "entity_id": e, "unique_id": self._uids.get(e, e.split(".")[1]), "device_id": self._owners.get(e, "dev"),
                    "config_entry_id": "e",
                    "disabled_by": None, "platform": self.platform,
                }
                for e in self.values
            ],
            states={
                e: {"entity_id": e, "state": v, "attributes": {"max": self._maximum[e]} if e in self._maximum else {}}
                for e, v in self.values.items()
            },
            energy_prefs=None,
        )

    async def call_service(self, domain: str, service: str, data: dict[str, Any], target: dict[str, str] | None = None) -> None:
        """Like Home Assistant: a call to an unavailable entity does nothing and succeeds, one above the maximum fails."""
        entity = (target or {}).get("entity_id")
        self.calls.append((f"{domain}.{service}", data, entity))
        if entity is None or self.values.get(entity) in (None, "unavailable"):
            return
        match service:
            case "set_value":
                if data["value"] > self._maximum.get(entity, float("inf")):
                    raise HACommandError(f"Value {data['value']} for {entity} is outside valid range")
                self.values[entity] = str(data["value"])
            case "select_option":
                self.values[entity] = data["option"]
            case "turn_on" | "turn_off":
                self.values[entity] = service.removeprefix("turn_")
        self.arrived.append((entity, self.values[entity]))

    def controller(
        self, profile: dict[str, Any], data_dir: Path, journal: ControlJournal | None = None, max_writes: int = 10
    ) -> PlanController:
        """The real controller and device access on top of this house."""

        async def read() -> Snapshot:
            return self.snapshot()

        def access(device: DeviceConfig) -> DeviceAccess:
            guard = EepromGuard(data_dir, max_writes)
            return replace(device_access(self, profile, device, guard, read=read), journal=journal)  # type: ignore[arg-type]

        return PlanController(TakeoverMarker(data_dir), access, lambda: {profile["profile"]: profile}, journal)


def config_of(*devices: DeviceConfig, enabled: bool = True) -> SunflowConfig:
    """These devices, all switched on for control (or the main switch off)."""
    return SunflowConfig(devices=list(devices), control=ControlSettings(enabled=enabled, devices={d.id: True for d in devices}))


def device_of(profile: str, device_id: str = "dev1", name: str = "Wallbox", owner: str = "dev", **more: Any) -> DeviceConfig:
    """A device of the house with a passed device test."""
    return DeviceConfig(
        id=device_id, ha_device_id=owner, profile=profile, profile_version=1, name=name, test_passed_at=NOW, **more
    )


def plan_of(*slots: dict[str, Any], minutes: int = 360) -> SimpleNamespace:
    """A plan of slots this long, the first one started an hour ago; what a slot leaves out is zero."""
    defaults = {"action": "auto", "action_power_w": None, "curtail_w": 0.0, "export_w": 0.0, "import_w": 0.0, "pv_w": 0.0, "flex_w": {}}
    start, length = NOW - timedelta(hours=1), timedelta(minutes=minutes)
    made = [
        SimpleNamespace(start=start + i * length, end=start + (i + 1) * length, **(defaults | slot)) for i, slot in enumerate(slots)
    ]
    return SimpleNamespace(plan=SimpleNamespace(slots=made), flex=[])


def after(minutes: float) -> datetime:
    """This long after the tests' start."""
    return NOW + timedelta(minutes=minutes)


def metered(power_w: float, minute: int) -> float:
    """What a real meter shows of a steady power: never exactly the same twice."""
    return power_w * (1 - 0.0001 * (minute % 2))
