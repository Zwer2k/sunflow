"""Why the plan charges from the grid, and why it keeps the battery from discharging.

For every run of slots charging from the grid: what a kWh costs against what it saves later, what
the battery covers until the next cheap period, and what it should still hold at the end of that
period (discharge limit or backup reserve, and the buffer for a day above the forecast). The plan is
cost-optimal as a whole; these are its own numbers, not a second calculation. What keeps it from
charging more is named where a limit is reached; otherwise charging more would cost more than it saves.

For every run of slots in which the battery covers less than it could (hold, limited discharge): what
the grid delivers instead and at what price, and what the energy is kept for – a consumer that shall
not draw from the battery, dearer hours it then covers, the buffer for a poor day, or the time after
the plan.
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


def _runs(marked: list[int]) -> list[tuple[int, int]]:
    """Runs of marked slots (first, last index), short pauses bridged."""
    windows: list[tuple[int, int]] = []
    for i in marked:
        if windows and i - windows[-1][1] <= MERGE_GAP + 1:
            windows[-1] = (windows[-1][0], i)
        else:
            windows.append((i, i))
    return windows


def _windows(slots: list[PlanSlot]) -> list[tuple[int, int]]:
    """Runs of slots charging from the grid (first, last index), short pauses bridged."""
    charging = [i for i, slot in enumerate(slots) if grid_charge_w(slot) >= GRID_CHARGE_MIN_W]
    return [(a, b) for a, b in _runs(charging) if sum(grid_charge_w(slots[t]) for t in range(a, b + 1)) * DT_H >= MIN_CHARGE_WH]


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


# A later price counts as dearer from this much above the price while holding (€/kWh)
DEARER_BY = 0.005
# Of what is kept, at most this share may be the house's for the hold to be a consumer's alone
CONSUMER_SHARE = 0.2
# Where the price is the same later, when the battery discharges makes no difference: only larger ones are told
SAME_MIN_WH = 1000.0


@dataclass(kw_only=True)
class HoldReason:
    """A run of slots in which the battery covers less than it could, and what the energy is kept for."""

    start: datetime
    end: datetime
    # What the grid delivers meanwhile that the battery could have covered, and its price (weighted by it)
    kept_wh: float
    price: float
    # The battery still covers part (limited discharge) instead of nothing (hold)
    partly: bool
    soc_wh: float
    floor_wh: float
    # "consumer": a consumer that shall not draw from the battery; "dearer": kept for dearer hours;
    # "buffer": the buffer for a poor day; "end": kept beyond the plan, as power is cheap now; "same": the
    # battery does not last anyway and the price stays the same, so when it discharges makes no difference;
    # "cost": cheapest as a whole, no single cause
    kind: str
    consumers: list[str]
    # The time it is kept for: until the battery is down at its floor, the buffer is due or the plan ends
    until: datetime
    open_end: bool
    # What the battery delivers in that time and the import price it saves there (weighted by it)
    later_wh: float
    later_price: float
    # At its end: the SoC and the buffer wanted above the floor
    end_wh: float
    buffer_wh: float

    def as_dict(self) -> dict[str, Any]:
        """For the API: times as ISO strings, energy in Wh rounded."""
        result: dict[str, Any] = {}
        for key, value in self.__dict__.items():
            if isinstance(value, datetime):
                result[key] = value.isoformat()
            elif isinstance(value, float) and key.endswith("_wh"):
                result[key] = round(value)
            else:
                result[key] = value
        return result


def _deficit_w(slot: PlanSlot, without: frozenset[str] = frozenset()) -> float:
    """What the house and its consumers need beyond the PV; without: consumers left out."""
    consumers = sum(power for name, power in slot.flex_w.items() if name not in without)
    return slot.load_w + consumers + sum(slot.heat_w.values()) - (slot.pv_w - slot.curtail_w)


def _by_price(slots: list[PlanSlot], first: int, last: int) -> list[tuple[int, int]]:
    """A run of slots split where the import price changes."""
    pieces = [(first, first)]
    for t in range(first + 1, last + 1):
        if abs(slots[t].price - slots[pieces[-1][1]].price) > DEARER_BY:
            pieces.append((t, t))
        else:
            pieces[-1] = (pieces[-1][0], t)
    return pieces


def hold_reasons(
    slots: list[PlanSlot],
    *,
    buffers: dict[int, float],
    floor_wh: float,
    max_discharge_w: float,
    apart: frozenset[str] = frozenset(),
    start_soc_wh: float | None = None,
) -> list[HoldReason]:
    """The times the plan keeps the battery from covering what it could.

    buffers: wanted Wh above the floor by the slot it applies at; apart: the consumers that shall not
    draw from the battery; start_soc_wh: the SoC before the first slot (else taken from its flows).
    """
    n = len(slots)
    if not n:
        return []
    first_soc = start_soc_wh if start_soc_wh is not None else slots[0].soc_wh + (slots[0].discharge_w - slots[0].charge_w) * DT_H
    before = [first_soc, *[slot.soc_wh for slot in slots[:-1]]]

    def could_w(t: int, deficit: float) -> float:
        """What the battery could cover of a deficit: by its power and by what it holds above the floor."""
        return max(min(deficit, max_discharge_w, (before[t] - floor_wh) / DT_H), 0.0)

    def kept_w(t: int, without: frozenset[str] = frozenset()) -> float:
        # A slot charging from the grid is explained with its charge
        if grid_charge_w(slots[t]) >= GRID_CHARGE_MIN_W:
            return 0.0
        return max(could_w(t, _deficit_w(slots[t], without)) - slots[t].discharge_w, 0.0)

    def kept_in(first: int, last: int, without: frozenset[str] = frozenset()) -> list[float]:
        """Per slot of a run what the battery could have covered on top (W): it can give what it holds only once."""
        room = before[first] - floor_wh
        result = []
        for t in range(first, last + 1):
            slot = slots[t]
            room += slot.charge_w * DT_H
            charging = grid_charge_w(slot) >= GRID_CHARGE_MIN_W
            could = slot.discharge_w if charging else max(min(_deficit_w(slot, without), max_discharge_w, room / DT_H), slot.discharge_w)
            result.append(could - slot.discharge_w)
            room -= could * DT_H
        return result

    def buffer_met(first: int, last: int) -> int | None:
        """The last slot of a run at which a buffer is due that the plan just meets."""
        return next((t for t in range(last, first - 1, -1) if meets_buffer(t)), None)

    def meets_buffer(t: int) -> bool:
        due = buffers.get(t, 0.0)
        return due > LIMIT_SLACK_WH and slots[t].soc_wh <= floor_wh + due + LIMIT_SLACK_WH

    mean_price = sum(slot.price for slot in slots) / n
    reasons = []
    # A hold over a change of the price is told per price: a mean of both would be a price there is not
    windows = [
        piece
        for first, last in _runs([t for t in range(n) if kept_w(t) >= GRID_CHARGE_MIN_W])
        for piece in _by_price(slots, first, last)
    ]
    for first, last in windows:
        window = range(first, last + 1)
        kept = kept_in(first, last)
        kept_wh = sum(kept) * DT_H
        if kept_wh < MIN_CHARGE_WH:
            continue
        price = sum(k * slots[t].price for k, t in zip(kept, window, strict=True)) / sum(kept)
        # What of it is the house's own: the rest is consumers that shall not draw from the battery
        house_wh = sum(kept_in(first, last, apart)) * DT_H
        consumers = sorted({name for t in window for name, power in slots[t].flex_w.items() if name in apart and power >= GRID_CHARGE_MIN_W})
        # The time it is kept for: until the battery is down at its floor or a buffer is due that it just meets
        stop, kind = n - 1, "end"
        for t in range(last + 1, n):
            if meets_buffer(t):
                stop, kind = t, "buffer"
                break
            if slots[t].soc_wh <= floor_wh + LIMIT_SLACK_WH:
                stop, kind = t, "empty"
                break
        later = slots[last + 1 : stop + 1]
        later_w = sum(slot.discharge_w for slot in later)
        later_price = sum(slot.discharge_w * slot.price for slot in later) / later_w if later_w > 0 else 0.0
        if consumers and house_wh <= CONSUMER_SHARE * kept_wh:
            kind = "consumer"
        elif later_w * DT_H >= MIN_CHARGE_WH and later_price >= price + DEARER_BY:
            # Also where a buffer ends the time: the dearer hours before it are what the energy is used for
            kind = "dearer" if kind in ("empty", "end") or later_w * DT_H >= kept_wh else kind
        elif kind != "buffer" and (due := buffer_met(first, last)) is not None:
            # Down at the buffer already: it is kept for it, whatever comes after
            stop, kind, later_w, later_price = due, "buffer", 0.0, 0.0
        elif kind == "empty":
            # Used up later at the same price: a tie, not a decision; cheaper later: no single cause
            kind = "same" if later_price >= price - DEARER_BY else "cost"
        elif kind == "end" and price > mean_price - DEARER_BY:
            # Left over at the plan's end is valued at the mean price: no gain over using it now
            kind = "same"
        if kind == "same" and kept_wh < SAME_MIN_WH:
            continue
        reasons.append(
            HoldReason(
                start=slots[first].start,
                end=slots[last].end,
                kept_wh=kept_wh,
                price=price,
                partly=any(slots[t].discharge_w >= GRID_CHARGE_MIN_W for t in window),
                soc_wh=before[first],
                floor_wh=floor_wh,
                kind=kind,
                consumers=consumers,
                until=slots[stop].end,
                open_end=stop == n - 1 and kind != "buffer",
                later_wh=later_w * DT_H,
                later_price=later_price,
                end_wh=slots[stop].soc_wh,
                buffer_wh=buffers.get(stop, 0.0) if kind == "buffer" else 0.0,
            )
        )
    return reasons


def plan_hold_reasons(result: PlanResult) -> list[HoldReason]:
    """The times a plan result keeps the battery from discharging, with its buffers, floor and consumers."""
    specs = [spec for _, _, spec in result.batteries] or ([result.battery] if result.battery else [])
    if not result.plan.slots or not specs:
        return []
    return hold_reasons(
        result.plan.slots,
        buffers={buffer.slot: buffer.wh for buffer in result.buffers},
        floor_wh=max(sum(spec.min_soc_wh for spec in specs), result.reserve_wh),
        max_discharge_w=sum(spec.max_discharge_w for spec in specs),
        apart=frozenset(info.name for info in result.flex if not info.uses_battery),
        start_soc_wh=sum(spec.soc_wh for spec in specs),
    )
