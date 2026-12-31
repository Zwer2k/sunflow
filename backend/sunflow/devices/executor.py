"""Translate profile actions into Home Assistant action calls and run them."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
import json
import logging
from pathlib import Path
import re
from typing import Any, Protocol

from sunflow.ha import HAClient, HATimeout
from sunflow.i18n import t
from sunflow.log_state import Conditions, load_json

from .discovery import entity_has_key

_LOGGER = logging.getLogger(__name__)
CONDITIONS = Conditions(_LOGGER)

PLACEHOLDER = re.compile(r"\{\{\s*(-?)([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
# Calls for a directly connected device (sunflow.direct) instead of Home Assistant
DIRECT = "direct"
DIRECT_STEPS = {"modbus", "http"}
STEP_DOMAINS = {"number": "number", "select": "select", "press": "button", "switch": "switch"}
# Flash writes of a day that control leaves for going back to normal: a battery must not stay on hold, nor the PV
# limited, because the day's writes are used up. Handing a device back may even exceed the day's limit by EXTRA_WRITES
RESERVED_WRITES = 2
EXTRA_WRITES = 10
# How long an integration takes to offer an entity that depends on what was just written (s)
OFFERED_AFTER = 1.0


class ExecutorError(Exception):
    """An action cannot be planned or executed."""


@dataclass(kw_only=True)
class PlannedCall:
    """One Home Assistant action call derived from a profile step."""

    domain: str
    service: str
    data: dict[str, Any]
    entity_id: str | None
    storage: str
    write: str
    status: str = "planned"
    reason: str | None = None
    # A number this close to the current value counts as already set (spares flash writes)
    tolerance: float = 0.0
    # Left out without an error when its entity is not available
    optional: bool = False


def service_call(call: PlannedCall) -> dict[str, Any]:
    """A call as the integration runs it when the App no longer answers."""
    return {
        "domain": call.domain, "service": call.service, "data": call.data,
        "target": {"entity_id": call.entity_id} if call.entity_id else None,
    }


@dataclass(kw_only=True)
class ActionResult:
    """Outcome of planning or executing an action."""

    action: str
    params: dict[str, float]
    dry_run: bool
    calls: list[PlannedCall] = field(default_factory=list)


def resolve_value(expr: float | str, variables: dict[str, float]) -> float:
    """Resolve a number or a (negated) variable name."""
    if isinstance(expr, int | float):
        return expr
    negate = expr.startswith("-")
    name = expr.removeprefix("-")
    if name not in variables:
        raise ExecutorError(f"Missing value for {name}")
    return -variables[name] if negate else variables[name]


def render(template: Any, variables: dict[str, float]) -> Any:
    """Replace {{ name }} / {{ -name }} placeholders in a step value."""
    if not isinstance(template, str):
        return template
    if match := PLACEHOLDER.fullmatch(template.strip()):
        return resolve_value(f"{match[1]}{match[2]}", variables)
    return PLACEHOLDER.sub(
        lambda m: str(resolve_value(f"{m[1]}{m[2]}", variables)), template
    )


def render_deep(template: Any, variables: dict[str, float]) -> Any:
    """render() for every string inside lists and dicts (request bodies)."""
    if isinstance(template, dict):
        return {k: render_deep(v, variables) for k, v in template.items()}
    if isinstance(template, list):
        return [render_deep(v, variables) for v in template]
    return render(template, variables)


def find_entity(
    entities: list[dict[str, Any]], domain: str, key: str
) -> str | None:
    """Return the entity of the given domain whose unique_id ends with key."""
    matches = [
        e
        for e in entities
        if e["entity_id"].startswith(f"{domain}.") and entity_has_key(e, key)
    ]
    matches.sort(key=lambda e: len(e.get("unique_id") or ""))
    return matches[0]["entity_id"] if matches else None


def no_entity(domain: str, key: str) -> str:
    """The device has no entity a step needs, for the UI."""
    return t("Entität „{key}“ ({domain}) fehlt am Gerät oder ist in Home Assistant deaktiviert", key=key, domain=domain)


def plan_steps(
    steps: list[dict[str, Any]],
    variables: dict[str, Any],
    entities: list[dict[str, Any]],
    default_storage: str,
    roles: dict[str, str] | None = None,
) -> list[PlannedCall]:
    """Turn profile steps into planned action calls.

    A step names its entity by key (unique id suffix) or by role; the latter for
    devices whose entities the user chose (own consumers). An optional step is left
    out when its role is not bound or the device has no such entity.
    """
    calls: list[PlannedCall] = []
    for step in steps:
        ((kind, spec),) = step.items()
        storage = spec.get("storage", default_storage)
        write = spec.get("write", "always")
        if kind in DIRECT_STEPS:
            if kind == "modbus":
                value = render(spec["value"], variables)
                if isinstance(value, int | float):
                    value = min(max(value, spec.get("min", value)), spec.get("max", value))
                target = f"modbus:{spec['address']}"
            else:
                value = render_deep(spec.get("body"), variables)
                target = f"http:{spec['path']}"
            calls.append(
                PlannedCall(
                    domain=DIRECT,
                    service=kind,
                    data={"spec": {k: v for k, v in spec.items() if k not in ("value", "body")}, "value": value},
                    entity_id=f"{DIRECT}:{target}",
                    storage=storage,
                    write=write,
                    tolerance=spec.get("tolerance", 0.0),
                )
            )
            continue
        if kind == "service":
            domain, service = spec["action"].split(".", 1)
            calls.append(
                PlannedCall(
                    domain=domain,
                    service=service,
                    data={k: render(v, variables) for k, v in spec.get("data", {}).items()},
                    entity_id=None,
                    storage=storage,
                    write=write,
                )
            )
            continue

        if "role" in spec:
            entity_id = (roles or {}).get(spec["role"])
            if entity_id is None:
                if spec.get("optional"):
                    continue
                raise ExecutorError(f"No entity for role {spec['role']}")
            # A switch role may be an input_boolean as well
            domain = entity_id.split(".", 1)[0]
        else:
            domain = STEP_DOMAINS[kind]
            entity_id = find_entity(entities, domain, spec["key"])
            if entity_id is None:
                if spec.get("optional"):
                    continue
                raise ExecutorError(no_entity(domain, spec["key"]))
        match kind:
            case "number":
                value = render(spec["value"], variables)
                # Number entities have limits (e.g. 6..32 A)
                if isinstance(value, int | float):
                    value = min(max(value, spec.get("min", value)), spec.get("max", value))
                service, data = "set_value", {"value": value}
            case "select":
                service, data = "select_option", {"option": str(render(spec["option"], variables))}
            case "switch":
                # A fixed state, or one Sunflow sets per call (e.g. which relay of a heating rod is on)
                state = render(spec["state"], variables)
                if state not in ("on", "off"):
                    raise ExecutorError(f"Invalid switch state {state!r}")
                service, data = f"turn_{state}", {}
            case _:
                service, data = "press", {}
        calls.append(
            PlannedCall(
                domain=domain,
                service=service,
                data=data,
                entity_id=entity_id,
                storage=storage,
                write=write,
                tolerance=spec.get("tolerance", 0.0),
                optional=bool(spec.get("optional")),
            )
        )
    return calls


def plan_action(
    profile: dict[str, Any],
    action: str,
    parameters: dict[str, float],
    runtime: dict[str, float],
    entities: list[dict[str, Any]],
) -> tuple[dict[str, float], list[PlannedCall]]:
    """Resolve an action preset to primitive parameters and planned calls."""
    if action not in profile.get("actions", {}):
        raise ExecutorError(f"Unknown action {action}")
    ((_, primitive),) = profile["primitive"].items()
    defaults = {
        name: spec["default"]
        for name, spec in profile.get("parameters", {}).items()
        if "default" in spec
    }
    variables = {**defaults, **parameters, **runtime}
    params = {
        name: resolve_value(expr, variables)
        for name, expr in profile["actions"][action].items()
    }
    calls = plan_steps(
        primitive["steps"], params, entities, primitive.get("storage", "eeprom")
    )
    return params, calls


# Handing the battery back (shutdown, end of control, device test): without Sunflow the
# inverter regulates the grid to zero; a buffer (e.g. -200 W) would make the battery feed
# into the grid around the clock, also at night
RELEASE_RUNTIME = {"grid_offset": 0.0}


def plan_battery(
    profile: dict[str, Any],
    action: str,
    parameters: dict[str, float],
    runtime: dict[str, float],
    entities: list[dict[str, Any]],
) -> list[PlannedCall]:
    """Calls of a battery action: the power window of the profile or its action steps.

    "release" hands the battery back (battery_control.release, else auto); an action
    the device cannot do must have been replaced before (profiles.supported_action).
    """
    control = profile.get("battery_control")
    if control is None:
        _, calls = plan_action(profile, "auto" if action == "release" else action, parameters, runtime, entities)
        return calls
    if action == "release":
        action = "release" if "release" in control else "auto"
    if action not in control:
        raise ExecutorError(f"Unsupported battery action {action}")
    defaults = {name: spec["default"] for name, spec in profile.get("parameters", {}).items() if "default" in spec}
    return plan_steps(control[action], {**defaults, **parameters, **runtime}, entities, "volatile")


def plan_pv_limit(
    profile: dict[str, Any],
    action: str,
    parameters: dict[str, float],
    runtime: dict[str, float],
    entities: list[dict[str, Any]],
) -> list[PlannedCall]:
    """Calls limiting the PV output ("set", runtime limit_w) or lifting the limit ("release")."""
    control = profile.get("pv_limit")
    if control is None or action not in ("set", "release"):
        raise ExecutorError(f"Unknown PV limit action {action}")
    defaults = {name: spec["default"] for name, spec in profile.get("parameters", {}).items() if "default" in spec}
    return plan_steps(control[action], {**defaults, **parameters, **runtime}, entities, "volatile")


def plan_charge(
    profile: dict[str, Any],
    action: str,
    parameters: dict[str, float],
    runtime: dict[str, Any],
    entities: list[dict[str, Any]],
    roles: dict[str, str] | None = None,
) -> list[PlannedCall]:
    """Calls of a charge control action ("charge", "stop", "release") of a loadpoint or own consumer."""
    control = profile.get("charge_control", {})
    if action not in control:
        raise ExecutorError(f"Unknown charge action {action}")
    defaults = {name: spec["default"] for name, spec in profile.get("parameters", {}).items() if "default" in spec}
    return plan_steps(control[action], {**defaults, **parameters, **runtime}, entities, "volatile", roles)


class EepromGuard:
    """Count EEPROM writes per entity and day, persisted in the data directory.

    Besides today's counters the times of the writes of the last EEPROM_TIMES_KEEP are kept (key
    "times"), for budgets per hour and per local day (heat pump set value, design/heat_pump.md 12).
    """

    def __init__(self, data_dir: Path, max_writes_per_day: int) -> None:
        """Initialize the guard."""
        self._path = data_dir / "eeprom_writes.json"
        self._max = max_writes_per_day

    def _read(self) -> dict[str, Any]:
        # A file cut off by a crash must not block every write from then on
        data = load_json(self._path, {})
        return data if isinstance(data, dict) else {}

    def _load(self) -> dict[str, int]:
        counts = self._read().get(date.today().isoformat(), {})
        return counts if isinstance(counts, dict) else {}

    def _times(self, data: dict[str, Any]) -> dict[str, list[str]]:
        times = data.get("times")
        if not isinstance(times, dict):
            return {}
        return {k: [t for t in v if isinstance(t, str)] for k, v in times.items() if isinstance(v, list)}

    def allowed(self, entity_id: str, reserve: int = 0) -> bool:
        """Return True if another write is allowed today; reserve: writes left to others (negative: beyond the limit)."""
        return self._load().get(entity_id, 0) < max(self._max - reserve, min(self._max, 1))

    def times(self, entity_id: str) -> list[datetime]:
        """Times of the recorded writes of the entity (last EEPROM_TIMES_KEEP), oldest first."""
        return sorted(d for t in self._times(self._read()).get(entity_id, []) if (d := _parse(t)) is not None)

    def record(self, entity_id: str, at: datetime | None = None) -> None:
        """Record a write; only today's counters and the times of the last EEPROM_TIMES_KEEP are kept."""
        data = self._read()
        counts = self._load()
        counts[entity_id] = counts.get(entity_id, 0) + 1
        moment = (at or datetime.now(UTC)).astimezone(UTC)
        times = self._times(data)
        times.setdefault(entity_id, []).append(moment.isoformat())
        kept: dict[str, list[str]] = {}
        for key, values in times.items():
            recent = [t for t in values if (d := _parse(t)) is not None and moment - d <= EEPROM_TIMES_KEEP]
            if recent:
                kept[key] = recent
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps({date.today().isoformat(): counts, "times": kept}))
        tmp.replace(self._path)


# Times of EEPROM writes kept: a local day (up to 25 h at a change of daylight saving time) and an hour
EEPROM_TIMES_KEEP = timedelta(hours=26)


def _parse(text: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def current_matches(
    call: PlannedCall, states: dict[str, dict[str, Any]], direct: DirectWriter | None = None
) -> bool:
    """Return True if the entity already has the value the call would write."""
    if call.domain == DIRECT:
        if direct is None or call.entity_id not in direct.values_written:
            return False
        last, value = direct.values_written[call.entity_id], call.data["value"]
        if isinstance(last, int | float) and isinstance(value, int | float):
            return abs(last - value) <= call.tolerance
        return last == value
    state = states.get(call.entity_id or "", {}).get("state")
    match call.service:
        case "select_option":
            return state == call.data["option"]
        case "set_value":
            try:
                return abs(float(state) - float(call.data["value"])) <= call.tolerance
            except TypeError, ValueError:
                return False
        case "turn_on" | "turn_off":
            return state == call.service.removeprefix("turn_")
    return False


def by_present_names(
    calls: list[PlannedCall], renamed: dict[str, dict[str, str]], entities: list[dict[str, Any]], states: dict[str, dict[str, Any]]
) -> list[PlannedCall]:
    """The calls with the options as the installed version of the integration has them.

    renamed: an option older versions have -> the options that replace it, by the key of their selector (evcc's
    "minpv" is "smart" now, with a second selector for charging without sun). A selector the device does not have is off.
    """
    result = []
    for call in calls:
        option = call.data.get("option")
        offered = states.get(call.entity_id or "", {}).get("attributes", {}).get("options") or []
        if call.service != "select_option" or option not in renamed or not offered or option in offered:
            result.append(call)
            continue
        for key, new in renamed[option].items():
            if (entity_id := find_entity(entities, "select", key)) is not None:
                result.append(replace(call, data={"option": new}, entity_id=entity_id, optional=new == "off"))
            elif new != "off":
                raise ExecutorError(no_entity("select", key))
    return result


def remembered_name(
    option: str, renamed: dict[str, dict[str, str]], entities: list[dict[str, Any]], states: dict[str, dict[str, Any]]
) -> str:
    """The option to remember: by its old name (see by_present_names) if the device shows all that replaced it."""
    for old, now in renamed.items():
        if all(states.get(find_entity(entities, "select", key) or "", {}).get("state") == new for key, new in now.items()):
            return old
    return option


def within_maximum(calls: list[PlannedCall], states: dict[str, dict[str, Any]]) -> list[PlannedCall]:
    """The calls with no number above what its entity takes: Home Assistant would refuse it altogether."""
    for call in calls:
        most = states.get(call.entity_id or "", {}).get("attributes", {}).get("max")
        if call.service == "set_value" and isinstance(most, int | float):
            call.data["value"] = min(call.data["value"], most)
    return calls


def unreachable(call: PlannedCall, states: dict[str, dict[str, Any]]) -> bool:
    """The call would reach nobody: Home Assistant leaves out an entity that is unavailable, disabled or gone, and
    still answers with success."""
    return (
        call.domain != DIRECT
        and call.entity_id is not None
        and states.get(call.entity_id, {}).get("state") in (None, "unavailable")
    )


def failure(call: PlannedCall) -> str:
    """Why a call did not go through, for the UI and the log."""
    match call.status:
        case "unavailable":
            return t("{entity} ist in Home Assistant nicht verfügbar", entity=call.entity_id)
        case "blocked":
            return t("{entity_id}: Schreiblimit für heute erreicht, bleibt beim letzten Wert", entity_id=call.entity_id)
    return f"{call.entity_id}: {call.status} ({call.reason})"


class DirectWriter(Protocol):
    """A directly connected device (sunflow.direct.hub.DirectDevice)."""

    values_written: dict[str, Any]

    async def write(self, spec: dict[str, Any], value: Any) -> None:
        """Run a write step of the profile."""

    def remember(self, target: str, value: Any, flash: bool) -> None:
        """What a write target was set to."""


async def execute(
    client: HAClient,
    calls: list[PlannedCall],
    states: dict[str, dict[str, Any]],
    guard: EepromGuard,
    dry_run: bool,
    direct: DirectWriter | None = None,
    force: bool = False,
    at: datetime | None = None,
    reserve: int = 0,
    read: Callable[[], Awaitable[dict[str, dict[str, Any]]]] | None = None,
) -> None:
    """Run planned calls in order, honoring if_differs and the EEPROM guard.

    A press with write=if_differs commits preceding values and is skipped
    when none of them was written. Register writes go to the direct device;
    if_differs compares them with the value last written there. force writes
    if_differs values regardless (refreshing devices that need repeated commands).
    at is the time recorded for an EEPROM write (default: now), reserve the flash writes
    of the day this action leaves to others (see EepromGuard.allowed). An unavailable
    entity is left out, the other calls still run; without states none counts as such.
    read: the states as they are now, for entities an earlier call makes available (the
    Homevolt offers its mode in local mode only).
    """
    wrote_since_press = outdated = False
    for call in calls:
        if outdated and read is not None and states and unreachable(call, states):
            await asyncio.sleep(OFFERED_AFTER)
            states, outdated = await read(), False
        # A refresh renews what the device forgets, never values kept in flash
        if call.write == "if_differs" and not (force and call.storage == "volatile"):
            if call.service == "press":
                if not wrote_since_press:
                    call.status, call.reason = "skipped", "nothing to commit"
                    continue
            elif current_matches(call, states, direct):
                call.status, call.reason = "skipped", "already set"
                continue
        if call.storage == "eeprom" and call.entity_id:
            if not guard.allowed(call.entity_id, reserve):
                call.status, call.reason = "blocked", "EEPROM write limit reached"
                CONDITIONS.failed(f"eeprom:{call.entity_id}", "EEPROM write limit reached for %s", call.entity_id)
                continue
            CONDITIONS.ok(f"eeprom:{call.entity_id}")
        if states and not dry_run and unreachable(call, states):
            call.status, call.reason = "skipped" if call.optional else "unavailable", "not available in Home Assistant"
            continue
        if dry_run:
            call.status = "dry_run"
        else:
            if call.domain == DIRECT:
                if direct is None:
                    raise ExecutorError(f"{call.service} step for a device without a direct connection")
                await direct.write(call.data["spec"], call.data["value"])
                direct.remember(call.entity_id, call.data["value"], call.storage == "eeprom")
            else:
                target = {"entity_id": call.entity_id} if call.entity_id else None
                try:
                    await client.call_service(call.domain, call.service, call.data, target)
                except HATimeout:
                    # No answer in time: the value may have been stored all the same
                    if call.storage == "eeprom" and call.entity_id:
                        guard.record(call.entity_id, at)
                    raise
            call.status, outdated = "done", True
            if call.storage == "eeprom" and call.entity_id:
                guard.record(call.entity_id, at)
        wrote_since_press = call.service != "press"
