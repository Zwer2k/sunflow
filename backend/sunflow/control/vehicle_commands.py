"""Commands to an electric car through its integration, as its vehicle profile describes them.

Car clouds have quotas (Kia/Hyundai about 200 requests a day), some bill commands (Tesla) and
every command may wake the car, which drains its 12 V battery. So a command goes out only when
the owner allowed commands for the car, its profile has it, and the same command was not sent
within the profile's command_interval_min. When each was sent is kept across restarts.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
import logging
import math
from pathlib import Path
from typing import Any

from sunflow.config.models import Vehicle
from sunflow.devices.discovery import Snapshot
from sunflow.devices.executor import EepromGuard, ExecutorError, execute, failure, plan_steps
from sunflow.devices.resolver import device_entities
from sunflow.devices.vehicle_values import available_commands
from sunflow.ha.client import HAClient, HAError
from sunflow.log_state import Conditions, load_json, save_json

_LOGGER = logging.getLogger(__name__)
CONDITIONS = Conditions(_LOGGER)

STATE_FILE = "vehicle_commands.json"
# The charge limit a car had before Sunflow wrote its target, and what was written
LIMITS_FILE = "vehicle_limits.json"
# A profile without its own pacing: rarely, to spare quota and the 12 V battery
DEFAULT_INTERVAL_MIN = 15


def limit_value(target: float, limits: dict[str, Any]) -> int:
    """The target as a charge limit the car accepts: rounded up to its step, within its range."""
    step = limits.get("charge_limit_step", 1)
    # Up, so the car does not stop below the target
    value = math.ceil(round(target, 6) / step) * step
    return int(min(max(value, limits.get("charge_limit_min", 0)), limits.get("charge_limit_max", 100)))


class VehicleCommander:
    """Sends the commands of vehicle profiles, paced as each profile says."""

    def __init__(
        self, client: HAClient, profiles: Callable[[], dict[str, dict[str, Any]]], data_dir: Path, guard: EepromGuard
    ) -> None:
        """Load when each command was sent last."""
        self._client = client
        self._profiles = profiles
        self._path = data_dir / STATE_FILE
        self._guard = guard
        data = load_json(self._path, {})
        self._sent: dict[str, str] = data if isinstance(data, dict) else {}
        self._limits_path = data_dir / LIMITS_FILE
        limits = load_json(self._limits_path, {})
        self._limits: dict[str, dict[str, float]] = limits if isinstance(limits, dict) else {}

    def profile(self, vehicle: Vehicle) -> dict[str, Any] | None:
        """The vehicle profile of a car from an integration."""
        return self._profiles().get(vehicle.profile or "")

    def can(self, vehicle: Vehicle, command: str, snapshot: Snapshot) -> bool:
        """The owner allowed commands, the car's profile has this one and the car its entities."""
        return vehicle.commands and command in available_commands(vehicle, self._profiles(), snapshot)

    def limits(self, vehicle: Vehicle) -> dict[str, Any]:
        """Pacing and charge limit range of the car's profile."""
        return (self.profile(vehicle) or {}).get("limits", {})

    def due(self, vehicle: Vehicle, command: str, now: datetime) -> bool:
        """The same command was not sent within the profile's interval."""
        last = self._sent.get(f"{vehicle.id}:{command}")
        interval = timedelta(minutes=self.limits(vehicle).get("command_interval_min", DEFAULT_INTERVAL_MIN))
        return last is None or now - datetime.fromisoformat(last) >= interval

    async def send(
        self, vehicle: Vehicle, command: str, snapshot: Snapshot, now: datetime, variables: dict[str, Any] | None = None
    ) -> bool:
        """Send a command if allowed and due; True when it went out."""
        if not self.can(vehicle, command, snapshot) or not self.due(vehicle, command, now):
            return False
        profile = self.profile(vehicle) or {}
        key = f"{vehicle.id}:{command}"
        try:
            # Actions of car integrations name the car by its device (uconnect.charge_now, audiconnect.execute_vehicle_action)
            values = {"device_id": vehicle.ha_device_id} | (variables or {})
            calls = plan_steps(profile["control"][command], values, device_entities(snapshot, vehicle.ha_device_id or ""), "ram")
        except ExecutorError as err:
            CONDITIONS.failed(key, "%s: command %s not possible: %s", vehicle.name, command, err)
            return False
        # Counted before it runs: a failing cloud is not asked again every minute either
        last, self._sent[key] = self._sent.get(key), now.isoformat()
        self._save()
        try:
            await execute(self._client, calls, snapshot.states, self._guard, dry_run=False)
        except (HAError, ExecutorError) as err:
            CONDITIONS.failed(key, "%s: command %s failed: %s", vehicle.name, command, err)
            return False
        if (left_out := [c for c in calls if c.status not in ("done", "skipped")]) and all(c.status != "done" for c in calls):
            # Nothing reached the car: the next try need not wait for the interval
            self._sent = {k: v for k, v in (self._sent | {key: last}).items() if v is not None}
            self._save()
            CONDITIONS.failed(key, "%s: command %s failed: %s", vehicle.name, command, failure(left_out[0]))
            return False
        CONDITIONS.ok(key)
        _LOGGER.info("%s: %s sent to the car%s", vehicle.name, command, f" ({variables})" if variables else "")
        return True

    def limited(self) -> list[str]:
        """The cars whose charge limit Sunflow changed."""
        return list(self._limits)

    def remember_limit(self, vehicle: Vehicle, before: float | None, wanted: float) -> None:
        """Before a target goes into the car; a limit the user set meanwhile is the one to give back."""
        known = self._limits.get(vehicle.id)
        if before is None:
            return
        own = known is not None and before == known["set"]
        self._limits[vehicle.id] = {"before": known["before"] if own else before, "set": wanted}
        self._save_limits()

    def forget_limit(self, vehicle_id: str) -> None:
        """Nothing to give back."""
        self._limits.pop(vehicle_id, None)
        self._save_limits()

    async def give_limit_back(self, vehicle: Vehicle, shown: float | None, snapshot: Snapshot, now: datetime) -> None:
        """Until the car shows its own limit again, or one the user set."""
        known = self._limits[vehicle.id]
        if shown is None:
            return
        if shown != known["set"] or known["before"] == known["set"]:
            self.forget_limit(vehicle.id)
            return
        await self.send(vehicle, "set_charge_limit", snapshot, now, {"limit_pct": int(known["before"])})

    def _save_limits(self) -> None:
        try:
            save_json(self._limits_path, self._limits)
        except OSError as err:
            CONDITIONS.failed("vehicle_limits_file", "Charge limits of the cars not saved: %s", err)

    def _save(self) -> None:
        try:
            save_json(self._path, self._sent)
        except OSError as err:
            CONDITIONS.failed("vehicle_commands_file", "Times of the vehicle commands not saved: %s", err)
