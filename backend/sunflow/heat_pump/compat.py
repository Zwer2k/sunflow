"""Compatibility of a heat pump's entities with its profile (design/heat_pump_device.md, 1.3).

Sunflow checks exactly what it uses: per role of the profile (on further devices too) that an entity
exists and is enabled, its domain, unit and state keys, and for written roles the range and step.
What a role needs is derived from the profile in one place, role_requirements; what an entity offers
comes from Home Assistant (entities.py).
"""

from dataclasses import dataclass
from typing import Any

from sunflow.i18n import language, t

from .defaults import MAX_SETPOINT_STEP_K
from .entities import EntityInfo
from .states import when_values

# Sunflow writes a set value only to a number entity
WRITABLE_DOMAIN = "number"


@dataclass(frozen=True, kw_only=True)
class RoleRequirement:
    """What Sunflow needs from the entity of a role."""

    role: str
    key: str
    domains: tuple[str, ...] | None
    unit: str | None
    # Value keys Sunflow reacts to (from states and flow_control of the profile), in groups of alternatives: the
    # keys of one canonical state or one strategy condition; the entity must offer at least one of each group
    values: frozenset[frozenset[str]]
    # Set value range the entity must cover (roles Sunflow writes)
    cover: tuple[float, float] | None
    # Coarsest step Sunflow can write with (roles Sunflow writes)
    max_step: float | None
    optional: bool
    # Read from a further device the profile allows to be missing: skipped while that device is
    optional_device: bool = False
    # Sunflow writes this role: domain number, range and step are checked
    written: bool = False


@dataclass(frozen=True, kw_only=True)
class RoleProblem:
    """A role whose entity does not serve as needed."""

    role: str
    key: str
    optional: bool
    reason: str


@dataclass(frozen=True, kw_only=True)
class Compatibility:
    """Result of the check; incompatible when a required role has a problem."""

    problems: tuple[RoleProblem, ...] = ()

    @property
    def compatible(self) -> bool:
        """No required role has a problem."""
        return not any(not p.optional for p in self.problems)

    def reasons(self, optional: bool | None = None) -> list[str]:
        """Problem texts; optional=False only required roles, True only optional ones."""
        return [p.reason for p in self.problems if optional is None or p.optional == optional]

    def for_role(self, role: str) -> RoleProblem | None:
        """The problem of a role, if any."""
        return next((p for p in self.problems if p.role == role), None)


def role_requirements(profile: dict[str, Any]) -> dict[str, RoleRequirement]:
    """Domain, unit, value keys and range per role, derived from the profile."""
    flow = profile.get("flow_control", {})
    strategies = flow.get("strategies", {})
    values: dict[str, set[frozenset[str]]] = {}
    for role, mapping in profile.get("states", {}).items():
        for keys in mapping.values():
            values.setdefault(role, set()).add(frozenset(keys))
    for strategy in strategies.values():
        for role, value in strategy["when"].items():
            values.setdefault(role, set()).add(frozenset(when_values(value)))
    if block := flow.get("heating_block"):
        values.setdefault("heating_block", set()).update((frozenset({block["on"]}), frozenset({block["off"]})))
    enabled = [s for s in strategies.values() if s.get("enabled", True)]
    written = {s["write"]["role"] for s in enabled if "write" in s}
    # Parameters of the heat pump's own curve: written as numbers, in their own range and step (5.1)
    curve_written = {s["curve"][part]["role"] for s in enabled if "curve" in s for part in ("slope", "room")}
    limits = flow.get("limits")

    result: dict[str, RoleRequirement] = {}
    devices = profile.get("devices") or {}
    for role, spec in profile["roles"].items():
        is_written = role in written
        result[role] = RoleRequirement(
            role=role,
            key=spec["key"],
            # A written role is a number, whatever else the profile allows
            domains=(WRITABLE_DOMAIN,) if is_written or role in curve_written else _domains(spec),
            unit=spec.get("unit"),
            values=frozenset(values.get(role, set())),
            cover=(limits["min"], limits["max"]) if is_written and limits else None,
            max_step=MAX_SETPOINT_STEP_K if is_written else None,
            optional=spec.get("optional", False),
            optional_device=bool(spec.get("device") and devices.get(spec["device"], {}).get("optional")),
            written=is_written or role in curve_written,
        )
    return result


def _domains(spec: dict[str, Any]) -> tuple[str, ...] | None:
    domain = spec.get("domain")
    if isinstance(domain, str):
        return (domain,)
    return tuple(domain) if domain else None


def _number(value: float) -> str:
    text = f"{value:g}"
    return text.replace(".", ",") if language() == "de" else text


def role_problems(requirement: RoleRequirement, entity: EntityInfo | None) -> list[str]:
    """Why the role's entity does not serve it; empty when it does. Units, options and ranges are only
    checked on an available entity (Home Assistant shows no attributes while it is unavailable)."""
    key = requirement.key
    if entity is None:
        return [t("Schlüssel {key} fehlt", key=key)]
    if entity.disabled:
        return [t("{entity} ist in Home Assistant deaktiviert", entity=entity.entity_id)]
    problems = []
    if requirement.domains and entity.domain not in requirement.domains:
        problems.append(
            t("Schlüssel {key} ist {domain} statt {expected}", key=key, domain=entity.domain, expected="/".join(requirement.domains))
        )
    if not entity.available:
        return problems
    if requirement.unit is not None and entity.unit != requirement.unit:
        problems.append(
            t("Schlüssel {key} hat die Einheit {unit} statt {expected}", key=key, unit=entity.unit or "–", expected=requirement.unit)
        )
    # A text sensor lists no options: its states only show while they occur (unknown ones go to the journal)
    offered = entity.options
    if requirement.values and offered is not None and (
        missing := sorted(" / ".join(sorted(group)) for group in requirement.values if not group & offered)
    ):
        problems.append(t("Schlüssel {key}: Auswahlwerte fehlen: {values}", key=key, values=", ".join(missing)))
    if requirement.cover is not None:
        low, high = requirement.cover
        lowest, highest = entity.minimum, entity.maximum
        if lowest is None or highest is None or lowest > low or highest < high:
            problems.append(
                t(
                    "Schlüssel {key}: Bereich {min}–{max} deckt {low}–{high} nicht ab",
                    key=key,
                    min=_number(lowest) if lowest is not None else "?",
                    max=_number(highest) if highest is not None else "?",
                    low=_number(low),
                    high=_number(high),
                )
            )
    if requirement.max_step is not None:
        step = entity.step
        if step is None or not 0 < step <= requirement.max_step:
            problems.append(
                t(
                    "Schrittweite von {entity} zu grob ({step} K, höchstens {max} K)",
                    entity=entity.entity_id,
                    step=_number(step) if step is not None else "?",
                    max=_number(requirement.max_step),
                )
            )
    return problems


def required_value_problem(expected: float | str, raw: str | None) -> str | None:
    """Why a role's state is not the value flow_control.requires_values asks for; None when it is or is unknown."""
    if raw is None:
        return None
    if isinstance(expected, int | float):
        try:
            if abs(float(raw) - float(expected)) < 1e-9:
                return None
        except ValueError:
            pass
    elif raw == expected:
        return None
    return t("steht auf {value}, Sunflow braucht {expected}", value=raw, expected=_number(expected) if isinstance(expected, int | float) else expected)


def check_compatibility(
    profile: dict[str, Any], entities: dict[str, EntityInfo | None], states: dict[str, str | None] | None = None,
) -> Compatibility:
    """Check every role of the profile against its entity (role -> what it offers); roles of a further
    device the profile allows to be missing only count while that device is there (entities holds them).
    states (role -> raw state) checks the values flow_control.requires_values asks for (e.g. the controller's
    own room influence 0, which would work against Sunflow's correction)."""
    problems = []
    for role, expected in ((profile.get("flow_control") or {}).get("requires_values") or {}).items():
        if (reason := required_value_problem(expected, (states or {}).get(role))) is not None:
            problems.append(RoleProblem(role=role, key=profile["roles"][role]["key"], optional=False, reason=reason))
    for requirement in role_requirements(profile).values():
        if requirement.optional_device and requirement.role not in entities:
            continue
        if reasons := role_problems(requirement, entities.get(requirement.role)):
            problems.append(
                RoleProblem(role=requirement.role, key=requirement.key, optional=requirement.optional, reason="; ".join(reasons))
            )
    return Compatibility(problems=tuple(problems))
