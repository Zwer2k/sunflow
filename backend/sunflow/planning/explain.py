"""Why the plan charges from the grid: the parts of each planned grid charge.

For every run of slots charging from the grid: what a kWh costs against what it saves later, what
the battery covers until the next cheap period, and what it should still hold at the end of that
period (discharge limit or backup reserve, and the buffer for a day above the forecast). The plan is
cost-optimal as a whole; these are its own numbers, not a second calculation. What keeps it from
charging more is named where a limit is reached; otherwise charging more would cost more than it saves.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sunflow.config.models import SunflowConfig

from .optimizer import PlanSlot
from .plan import STORAGE_PREMIUM, PlanResult, cheap_slots

DT_H = 0.25
# Grid charge below this is rounding in the plan, not a decision (the optimizer's action threshold)
GRID_CHARGE_MIN_W = 100.0
# Pauses up to this many slots belong to the same charge
MERGE_GAP = 2
MIN_CHARGE_WH = 300.0
# A limit counts as reached this close to it
LIMIT_SLACK_WH = 100.0
LIMIT_SLACK_W = 50.0


@dataclass(kw_only=True)
class ChargeReason:
    """One planned grid charge and the period it is for."""

    start: datetime
    end: datetime
    grid_wh: float
    # Import price, weighted by the energy charged from the grid
    price: float
    soc_before_wh: float
    soc_after_wh: float
    # End of the period the charge is for: the next cheap period begins (or the plan ends)
    until: datetime
    open_end: bool
    # Mean import price in that period and what the strategy adds to it
    dear_price: float
    premium: float
    round_trip: float
    # Wear per kWh discharged (€), as the plan counts it
    wear: float
    # Planned in the period: the house from the battery, PV into the battery, PV and house load
    house_wh: float
    pv_charge_wh: float
    pv_wh: float
    load_wh: float
    import_wh: float
    # At the end of the period: the SoC, the discharge limit or reserve, and the buffer wanted above it
    end_wh: float
    floor_wh: float
    buffer_wh: float
    # What keeps the charge from being larger: "power", "full", "headroom" or None (the costs)
    limited_by: str | None
    headroom_at: datetime | None = None
    headroom_max_wh: float | None = None
    # Grid friendly by the exchange price: the signal while charging (weighted) and in the dear period
    signal: float = 0.0
    dear_signal: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        """For the API: times as ISO strings, energy in Wh rounded."""
        result: dict[str, Any] = {}
        for key, value in self.__dict__.items():
            if isinstance(value, datetime):
                result[key] = value.isoformat()
            elif isinstance(value, float) and key.endswith("_wh"):
                result[key] = round(value)
            elif isinstance(value, float):
                result[key] = round(value, 4)
            else:
                result[key] = value
        return result


def grid_charge_w(slot: PlanSlot) -> float:
    """The part of the slot's battery charge that comes from the grid."""
    demand = slot.load_w + sum(slot.flex_w.values()) + sum(slot.heat_w.values()) - (slot.pv_w - slot.curtail_w - slot.capped_w)
    return min(max(slot.import_w - max(demand, 0.0), 0.0), slot.charge_w)


def _windows(slots: list[PlanSlot]) -> list[tuple[int, int]]:
    """Runs of slots charging from the grid (first, last index), short pauses bridged."""
    charging = [i for i, slot in enumerate(slots) if grid_charge_w(slot) >= GRID_CHARGE_MIN_W]
    windows: list[tuple[int, int]] = []
    for i in charging:
        if windows and i - windows[-1][1] <= MERGE_GAP + 1:
            windows[-1] = (windows[-1][0], i)
        else:
            windows.append((i, i))
    return [(a, b) for a, b in windows if sum(grid_charge_w(slots[t]) for t in range(a, b + 1)) * DT_H >= MIN_CHARGE_WH]


def charge_reasons(
    slots: list[PlanSlot],
    cheap: list[bool],
    *,
    buffers: dict[int, float],
    headrooms: list[tuple[int, float]],
    floor_wh: float,
    capacity_wh: float,
    max_charge_w: float,
    round_trip: float,
    premium: float = 0.0,
    wear: float = 0.0,
) -> list[ChargeReason]:
    """The planned grid charges of the plan.

    cheap: per slot whether it counts as cheap (as for the buffers); buffers: wanted Wh above the
    floor by the slot it applies at; headrooms: (slot, at most Wh) of the room for more sun.
    """
    n = len(slots)
    reasons = []
    for first, last in _windows(slots):
        grid = [grid_charge_w(slots[t]) for t in range(first, last + 1)]
        grid_wh = sum(grid) * DT_H
        # The period it is for: the rest of this cheap period, then the expensive one up to the next cheap
        end = last + 1
        while end < n and cheap[end]:
            end += 1
        while end < n and not cheap[end]:
            end += 1
        period = slots[last + 1 : end]
        dear = [slots[t].price for t in range(last + 1, end) if not cheap[t]]
        dear_signal = [slots[t].grid_signal for t in range(last + 1, end) if not cheap[t]]
        stop = end - 1
        soc_after = slots[last].soc_wh
        limited_by, headroom_at, headroom_max = None, None, None
        binding = [(t, wh) for t, wh in headrooms if last < t <= stop and slots[t].soc_wh >= wh - LIMIT_SLACK_WH]
        if binding:
            limited_by = "headroom"
            headroom_at, headroom_max = slots[binding[0][0]].end, binding[0][1]
        elif soc_after >= capacity_wh - LIMIT_SLACK_WH:
            limited_by = "full"
        elif all(slots[t].charge_w >= max_charge_w - LIMIT_SLACK_W for t in range(first, last + 1)):
            limited_by = "power"
        reasons.append(
            ChargeReason(
                start=slots[first].start,
                end=slots[last].end,
                grid_wh=grid_wh,
                price=sum(g * slots[t].price for g, t in zip(grid, range(first, last + 1), strict=True)) / sum(grid),
                soc_before_wh=slots[first - 1].soc_wh if first > 0 else slots[first].soc_wh - slots[first].charge_w * DT_H,
                soc_after_wh=soc_after,
                until=slots[stop].end,
                open_end=end >= n,
                dear_price=sum(dear) / len(dear) if dear else 0.0,
                premium=premium,
                round_trip=round_trip,
                wear=wear,
                house_wh=sum(slot.discharge_w for slot in period) * DT_H,
                pv_charge_wh=sum(slot.charge_w - grid_charge_w(slot) for slot in period) * DT_H,
                pv_wh=sum(slot.pv_w for slot in period) * DT_H,
                load_wh=sum(slot.load_w + sum(slot.flex_w.values()) + sum(slot.heat_w.values()) for slot in period) * DT_H,
                import_wh=sum(slot.import_w - grid_charge_w(slot) for slot in period) * DT_H,
                end_wh=slots[stop].soc_wh,
                floor_wh=floor_wh,
                buffer_wh=buffers.get(stop, 0.0),
                limited_by=limited_by,
                headroom_at=headroom_at,
                headroom_max_wh=headroom_max,
                signal=sum(g * slots[t].grid_signal for g, t in zip(grid, range(first, last + 1), strict=True)) / sum(grid),
                dear_signal=sum(dear_signal) / len(dear_signal) if dear_signal else 0.0,
            )
        )
    return reasons


def plan_charge_reasons(result: PlanResult, config: SunflowConfig) -> list[ChargeReason]:
    """The planned grid charges of a plan result, with its buffers, room for more sun and floor."""
    strategy = config.effective_strategy(datetime.now(UTC))
    cost = config.battery_cost(result.battery_device or "")
    specs = [spec for _, _, spec in result.batteries] or ([result.battery] if result.battery else [])
    if not result.plan.slots or not specs:
        return []
    lead = specs[0]
    capacity = sum(spec.capacity_wh for spec in specs)
    return charge_reasons(
        result.plan.slots,
        # Grid friendly: cheap and dear as the plan weighs them, with the exchange price's signal
        cheap_slots([slot.price + slot.grid_signal for slot in result.plan.slots]),
        buffers={buffer.slot: buffer.wh for buffer in result.buffers},
        headrooms=[(headroom.slot, headroom.max_wh) for headroom in result.headrooms],
        floor_wh=max(sum(spec.min_soc_wh for spec in specs), result.reserve_wh),
        capacity_wh=min(capacity, result.care.limit_wh) if result.care and result.care.limit_wh is not None else capacity,
        max_charge_w=sum(spec.max_charge_w for spec in specs),
        round_trip=(lead.efficiency_charge_grid or lead.efficiency_charge) * lead.efficiency_discharge,
        premium=STORAGE_PREMIUM if strategy == "storage" else 0.0,
        wear=(lead.wear_ct_per_kwh if lead.wear_ct_per_kwh is not None else cost.wear_ct_per_kwh if cost.include else 0.0) / 100,
    )
