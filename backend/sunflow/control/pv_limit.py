"""Limiting the PV output: how far, and what the plant had before.

The plan curtails when feeding in costs money or exceeds the grid-friendly limit. The limit follows the export
measured now. A limit the plant had of its own (e.g. the grid operator's 70 %) is never exceeded and is there again
afterwards; it is kept in the data directory, so a restart in between does not forget it.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import math
from pathlib import Path
from typing import Any

from sunflow.devices.executor import DIRECT, ExecutorError, PlannedCall, plan_pv_limit
from sunflow.devices.resolver import UNAVAILABLE_STATES
from sunflow.i18n import t

from .marker import TakeoverMarker

# Actions of the PV limit, besides the battery and charge actions of a device
PV_LIMIT_PREFIX = "pv_"
PV_SET, PV_RELEASE = f"{PV_LIMIT_PREFIX}set", f"{PV_LIMIT_PREFIX}release"
# Planned curtailment from which the output is limited
MIN_CURTAIL_W = 100.0
# From this share of the limit on the output sits at it, and what the sun could give is unknown
AT_LIMIT_SHARE = 0.95
# Limits are written in these steps, so the minutely correction does not write every time
LIMIT_STEP_W = 100.0
# A limit the plant keeps in flash: the highest one needed within this time, in larger steps. Raised at once (else
# power is bought although the sun shines), lowered late: a few minutes of export cost next to nothing
FLASH_LIMIT_WINDOW = timedelta(minutes=30)
FLASH_LIMIT_STEP_W = 500.0
# Sun left to a battery that does not take it goes into the grid: this long, then offered again only after a while
OFFER_FOR = timedelta(minutes=5)
OFFER_AGAIN = timedelta(hours=1)


@dataclass
class PvLimit:
    """The limit Sunflow set on one plant."""

    limited: bool = False
    # States of the limit's entities from before
    before: dict[str, str] = field(default_factory=dict)
    # Entities whose state from before was a limit in force: not to be exceeded
    own: dict[str, float] = field(default_factory=dict)
    # Limits needed lately
    needed: list[tuple[datetime, float]] = field(default_factory=list)
    # A battery has not taken the sun left to it since then, and gets no more of it until then
    untaken_since: datetime | None = None
    offer_again: datetime | None = None

    def rare(self, now: datetime, limit: float) -> float:
        """The limit to write into flash for the one needed now."""
        self.needed = [(t, w) for t, w in self.needed if now - t < FLASH_LIMIT_WINDOW] + [(now, limit)]
        return math.ceil(max(w for _, w in self.needed) / FLASH_LIMIT_STEP_W) * FLASH_LIMIT_STEP_W

    def left_to_batteries(self, short_w: float, discharged_w: float, excess_w: float, now: datetime) -> float:
        """How far the limit rises for batteries that get less than planned (see short_of_plan; excess_w: fed in above the plan).

        One that is full or charges slower than planned would have it all fed in, so it is offered to it only now and
        then. What it gives without the plan wanting it always comes back: that load is there.
        """
        if short_w < LIMIT_STEP_W or excess_w < LIMIT_STEP_W:
            self.untaken_since = None
        elif self.untaken_since is None:
            self.untaken_since = now
        elif now - self.untaken_since >= OFFER_FOR:
            self.untaken_since, self.offer_again, self.needed = None, now + OFFER_AGAIN, []
        return discharged_w if self.offer_again is not None and now < self.offer_again else short_w


class PvLimits:
    """The PV limits Sunflow set, saved with every change."""

    def __init__(self, data_dir: Path) -> None:
        """Read what was limited before the start."""
        self._file = TakeoverMarker(data_dir, "pv_limits.json")
        self._limits: dict[str, PvLimit] = {}
        for device_id, kept in self._file.get().items():
            kept = kept if isinstance(kept, dict) else {}
            self._limits[device_id] = PvLimit(
                limited=bool(kept.get("limited")), before=dict(kept.get("before") or {}), own=dict(kept.get("own") or {})
            )

    def of(self, device_id: str) -> PvLimit:
        """The limit of a plant."""
        return self._limits.setdefault(device_id, PvLimit())

    def known(self, device_id: str, controlled: bool) -> None:
        """A plant under control; one controlled before Sunflow kept its limits here may still be limited."""
        if device_id not in self._file.get():
            self.of(device_id).limited = controlled
            self._save(device_id)

    def limiting(
        self, device_id: str, calls: list[PlannedCall], states: dict[str, dict[str, Any]], output: float | None
    ) -> None:
        """Remember the states before the first limit; calls: what a limit at the present output would write."""
        limit = self.of(device_id)
        entities = [c for c in calls if c.domain != DIRECT and c.entity_id is not None and c.service != "press"]
        shown: dict[str, str] = {}
        for entity_id in (str(c.entity_id) for c in entities):
            state = states.get(entity_id, {}).get("state")
            # A limit of the plant's own would be lost for good
            if state is None or state in UNAVAILABLE_STATES:
                raise ExecutorError(t("Wert von {entity} nicht lesbar – Übernahme wartet, bis das Gerät antwortet", entity=entity_id))
            shown[entity_id] = state
        limit.limited, limit.needed, limit.own = True, [], {}
        limit.before = dict(shown)
        if all(_shows(c, shown[c.entity_id]) for c in entities if c.service != "set_value"):
            # Its own limit was switched on, or has no switch
            for call in (c for c in entities if c.service == "set_value"):
                value = _number(shown[call.entity_id])
                if value is None or value <= 0 or (output is not None and value < call.data["value"] - call.tolerance):
                    # The plant gives more than that: no limit in force (e.g. 0 for "none"), and none to write back
                    limit.before.pop(call.entity_id, None)
                elif output is not None:
                    limit.own[call.entity_id] = value
        self._save(device_id)

    def lifted(self, device_id: str) -> None:
        """The plant has its own limit again."""
        self._limits[device_id] = PvLimit()
        self._save(device_id)

    def handed_back(self, device_id: str) -> None:
        """The plant is no longer controlled."""
        self._limits.pop(device_id, None)
        self._file.clear(device_id)

    def _save(self, device_id: str) -> None:
        limit = self.of(device_id)
        self._file.set(device_id, {"limited": limit.limited, "before": limit.before, "own": limit.own})


def _number(state: str | None) -> float | None:
    try:
        return float(state or "")
    except ValueError:
        return None


def _shows(call: PlannedCall, state: str | None) -> bool:
    return state == (call.data["option"] if call.service == "select_option" else call.service.removeprefix("turn_"))


def in_flash(profile: dict[str, Any]) -> bool:
    """The plant keeps its limit in flash, which wears with every write."""
    return any(spec.get("storage") == "eeprom" for step in profile["pv_limit"]["set"] for spec in step.values())


def in_percent(profile: dict[str, Any]) -> bool:
    """The plant takes its limit in percent of its rated power."""
    return any("limit_pct" in str(spec.get("value")) for step in profile["pv_limit"]["set"] for spec in step.values())


def limit_calls(
    profile: dict[str, Any], action: str, parameters: dict[str, float], runtime: dict[str, Any],
    entities: list[dict[str, Any]], limit: PvLimit,
) -> list[PlannedCall]:
    """Calls that limit the PV, not above a limit of its own, or that lift the limit: to what was set before, else to none."""
    if action == PV_SET:
        calls = plan_pv_limit(profile, "set", parameters, runtime, entities)
        for call in calls:
            if call.entity_id in limit.own:
                call.data["value"] = min(call.data["value"], limit.own[call.entity_id])
        return calls
    if limit.before:
        calls = plan_pv_limit(profile, "set", parameters, runtime | {"limit_w": 0.0, "limit_pct": 0}, entities)
        if all(c.entity_id in limit.before or c.service == "press" for c in calls):
            for call in calls:
                _restore(call, limit.before.get(call.entity_id or "", ""))
            return calls
    return plan_pv_limit(profile, "release", parameters, runtime, entities)


def _restore(call: PlannedCall, state: str) -> None:
    match call.service:
        case "set_value":
            call.data, call.tolerance = {"value": float(state)}, 0.0
        case "select_option":
            call.data = {"option": state}
        case "turn_on" | "turn_off":
            call.service = f"turn_{state}"


def export_above_plan(slot: Any, live: Any) -> float | None:
    """Power fed in above what the plan feeds in (W, negative below it), None without a meter value."""
    if live is None or live.grid_w is None:
        return None
    return -live.grid_w - (getattr(slot, "export_w", 0.0) or 0.0)


def short_of_plan(slot: Any, live: Any, own: str) -> tuple[float, float]:
    """How much less than planned the other batteries get (W), and how much of it they give without the plan wanting it.

    A battery in self-consumption keeps the meter at zero, so the sun a limit takes from it shows nowhere else. The
    battery of the limited plant itself (own) is charged before the limit counts.
    """
    planned, measured = getattr(slot, "batteries", None) or {}, getattr(live, "battery_powers", None) or {}
    powers = [(p.charge_w - p.discharge_w, measured[key]) for key, p in planned.items() if key != own and key in measured]
    return sum(max(p - m, 0.0) for p, m in powers), sum(max(min(p, 0.0) - m, 0.0) for p, m in powers)


def pv_limit_w(output: Any, slot: Any, excess: float | None, share: float = 1.0) -> float:
    """Output limit for a curtailed slot: what the plant gives now minus its share of the excess (the export above the plan).

    Below the plan (also while already limited) the limit rises again by the difference. Without the output or a meter
    value it is what the plan leaves of the planned PV. Rounded to steps so small fluctuations cause no writes.
    """
    if isinstance(output, int | float) and excess is not None:
        limit = output - share * excess
    else:
        limit = share * ((getattr(slot, "pv_w", 0.0) or 0.0) - slot.curtail_w)
    return max(round(limit / LIMIT_STEP_W) * LIMIT_STEP_W, 0.0)


def shares(outputs: dict[str, float | None]) -> dict[str, float]:
    """What every limited plant takes of the correction: by its output, evenly while that is unknown.

    Each correcting the whole of it would make them swing between too much and too little.
    """
    known = [w for w in outputs.values() if w is not None]
    if len(known) < len(outputs) or sum(known) <= 0:
        return dict.fromkeys(outputs, 1 / len(outputs)) if outputs else {}
    return {device_id: w / sum(known) for device_id, w in outputs.items() if w is not None}
