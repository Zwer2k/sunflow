"""Battery schedule optimization as a linear program (HiGHS via SciPy).

Per 15 minute slot t (powers in W, energy in Wh):
    pv + import + discharge = load + charge + export
    soc[t] = soc[t-1] + (charge * eta_c - grid_charge * (eta_c - eta_g) - discharge / eta_d) * dt
minimize   sum(price * import - feed_in * export + wear * discharge
               + calendar aging * max(soc - threshold, 0)) * dt / 1000
           - value of the energy left at the end
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import math
from typing import Any, Literal

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

DT_H = 0.25
# €/kWh per hour below the backup reserve: above any price difference, so a battery below
# it is refilled right away (from the grid if allowed) and never planned below it again
RESERVE_PENALTY = 1.0
# €/kWh per hour within the tolerance below the reserve: less than a few hours' price
# difference, so a battery that slipped below it by its own draw waits for a cheap slot
RESERVE_TOLERANCE_PENALTY = 0.02
# €/kWh of the battery's own draw the plan cannot cover (no PV, no grid charging): only so
# the plan stays solvable at the floor; the battery drifts below it in reality then
STANDBY_UNCOVERED_PENALTY = 10.0

type Action = Literal["auto", "hold", "force_charge", "force_discharge", "limit_charge", "limit_discharge"]


@dataclass(frozen=True, kw_only=True)
class BatterySpec:
    """Battery characteristics in W, Wh and fractions.

    Several batteries are planned together; the values left at None take the Settings.
    """

    capacity_wh: float
    soc_wh: float
    min_soc_wh: float
    max_charge_w: float
    max_discharge_w: float
    # Charging from PV (DC side of a hybrid inverter), from the grid (through the
    # inverter, AC to DC) and discharging to the house (DC to AC); None: as from PV
    efficiency_charge: float = 0.95
    efficiency_discharge: float = 0.95
    efficiency_charge_grid: float | None = None
    # Id in PlanSlot.batteries (the Sunflow device id)
    key: str = "battery"
    wear_ct_per_kwh: float | None = None
    reserve_wh: float | None = None
    soc_limit_wh: float | None = None
    high_soc_wh: float | None = None
    # The device can be forced to charge (from the grid) and to discharge (into the grid)
    force_charge: bool = True
    force_discharge: bool = True
    # Without it PV fills the battery above the charge limit too; only the grid can keep to it
    limits_charge: bool = True
    # Own draw of BMS and converters (W), taken from the stored energy also while idle
    standby_w: float = 0.0
    # Lost while charging, whatever the power (W); the efficiencies hold at the typical power
    charge_overhead_w: float = 0.0
    charge_typical_w: float = 1000.0


@dataclass(frozen=True, kw_only=True)
class Settings:
    """Optimization settings."""

    wear_ct_per_kwh: float = 3.0
    allow_grid_charge: bool = True
    # Extra cost per exported kWh so the battery keeps room for PV ("pv_absorption")
    export_penalty_ct_per_kwh: float = 0.0
    # Extra cost per imported kWh: makes grid energy count far above any price difference
    # ("autarky": as little grid as possible rather than the cheapest grid)
    import_penalty_ct_per_kwh: float = 0.0
    # Grid friendly: export and import above these powers cost extra (soft limits)
    export_soft_limit_w: float | None = None
    import_soft_limit_w: float | None = None
    peak_penalty_ct_per_kwh: float = 20.0
    # More cannot be fed into the grid (a fixed limit at the grid connection, e.g. 60 % of the modules' power);
    # PV above it that nothing takes is cut by the inverter and lost
    export_cap_w: float | None = None
    # Energy that must stay in the battery for backup power
    reserve_wh: float = 0.0
    # Per slot how far the battery may be below the reserve at the slot's end, because a safe
    # forecast fills it back in time (empty: never below it)
    reserve_dip_wh: tuple[float, ...] = ()
    # How far the batteries may be below the backup reserve at a small cost (Wh), so the
    # SoC slipping one step below it by the own draw is refilled in a cheap slot
    reserve_tolerance_wh: float = 0.0
    # A fixed feed-in tariff only pays for PV; exporting stored grid energy is not
    # remunerated, so export is limited to the current PV unless allowed explicitly
    allow_battery_export: bool = False
    # Below this the battery is considered idle when choosing actions
    action_threshold_w: float = 100.0
    # The battery only charges from PV once these loads got this much energy (Wh);
    # until then it may only charge from the grid
    battery_gate_after: tuple[tuple[str, float], ...] = ()
    # Battery care: SoC kept below this (Wh) in everyday use
    soc_limit_wh: float | None = None
    # Lifted for PV only (a dull day ahead): the grid charges no battery above this share of
    # its capacity; a battery above it at dusk does not charge from the grid that night
    grid_soc_limit_share: float | None = None
    # A full charge is due: the battery should be full at the end of this slot (soft)
    full_charge_slot: int | None = None
    # €/kWh missing to full at that slot; high enough to prefer PV, low enough not to
    # force expensive grid charging
    full_charge_penalty: float = 0.25
    # Slots in which the battery must not charge from the grid (a full charge from PV or the cheap tariff)
    grid_charge_blocked: frozenset[int] = frozenset()
    # Calendar aging is faster at a high SoC: every kWh above this (Wh) costs per hour
    high_soc_wh: float | None = None
    high_soc_ct_per_kwh_h: float = 0.0
    # Share of the first slot still ahead (planned at 17:28, the 17:15 slot has 2 of 15 minutes left)
    first_slot_share: float = 1.0
    # Buffer for a day above the forecast (soft): (slot, Wh above the floor of all batteries
    # at its end, €/kWh missing)
    buffer: tuple[tuple[int, float, float], ...] = ()
    # Room for more PV than planned (soft): (slot, Wh the batteries hold at most at its end,
    # €/kWh above it)
    headroom: tuple[tuple[int, float, float], ...] = ()


@dataclass(frozen=True, kw_only=True)
class SlotInput:
    """Forecasts and prices for one slot."""

    start: datetime
    pv_w: float
    load_w: float
    price: float  # import €/kWh
    feed_in: float  # export €/kWh
    # Pessimistic PV (p10), when the forecast has a range
    pv_low_w: float | None = None
    # €/kWh added to the import price (e.g. "storage": the battery covers expensive periods)
    import_penalty: float = 0.0
    # Part of pv_w from plants whose output Sunflow can limit
    curtailable_w: float = 0.0
    # The price is not published yet but estimated
    price_estimated: bool = False
    # Grid friendly by the exchange price (€/kWh, not in the costs shown): added to import, taken
    # from export, so the plan imports where the exchange price is low and spares the grid where it is high
    grid_signal: float = 0.0


@dataclass(frozen=True, kw_only=True)
class FlexLoad:
    """A shiftable consumer (EV, heater): energy needed until the deadline.

    available[t] is False when the load cannot run in slot t (not plugged in,
    after its deadline).
    """

    name: str
    energy_wh: float
    max_power_w: float
    available: list[bool]
    # €/kWh for energy that is not delivered: high for a must-have need, the price of an
    # alternative (e.g. district heating) when the need can be covered otherwise
    unmet_cost: float = 2.0
    # Only PV surplus, never grid or battery
    pv_only: bool = False
    # €/kWh added per slot of delay: makes the load run as early as possible ("Sofort"); above any
    # price step, so a cheaper tariff later never puts it off
    urgency: float = 0.0
    # Whether the home battery may discharge into this load
    uses_battery: bool = True
    # €/kWh preference over lower-priority loads when they compete for the same energy
    priority_bonus: float = 0.0
    # Ranked below the home battery: optional energy (PV only, alternative heat) goes
    # to the battery first and only to this load when the battery cannot take it
    below_battery: bool = False
    # Recurring needs (e.g. reheating hot water every day) as (first slot, end slot, Wh);
    # energy_wh then only has to be delivered before the first of them
    later_needs: list[tuple[int, int, float]] = field(default_factory=list)
    # Released only once the home battery holds this much (Wh at the slot start) and the
    # named loads got this much energy; until then it may only run on grid power
    gate_battery_wh: float | None = None
    gate_after: list[tuple[str, float]] = field(default_factory=list)
    # Waits for a storage whose level is unknown: grid power only for now
    gate_closed: bool = False
    # A car not there yet (expected back): its need is no must, unmet_cost is what it is worth
    expected: bool = False
    # Only off or (nearly) full power, e.g. a charger on a switched socket: a slot plans
    # nothing or at least ON_OFF_MIN_SHARE of its power, never a fraction it cannot run at
    on_off: bool = False
    # On/off: switched on right now, so going on costs no new start (no restart at equal prices)
    running: bool = False
    # On/off: € per switching on, instead of ON_OFF_START_COST (a battery charger: higher)
    start_cost: float | None = None
    # Wh a restart costs at the slot's tariff (a car heats its battery again): pauses
    # between charging pieces must save more than that; running counts as on before slot 0
    restart_wh: float = 0.0
    # With restart_wh: least power while charging (e.g. 6 A); below it the charge counts as paused
    min_power_w: float = 1380.0
    # W drawn on top of the charge in every slot it charges in (car electronics, battery heating)
    overhead_w: float = 0.0
    # €/kWh of extra battery wear at max_power_w, rising with the power (none at 0)
    wear_full: float = 0.0

    @property
    def gated(self) -> bool:
        """Whether the load waits for other storages."""
        return self.gate_battery_wh is not None or bool(self.gate_after) or self.gate_closed

    def needs(self, n: int) -> list[tuple[int, int, float]]:
        """All needs as (first slot, end slot, Wh), in time order."""
        first_end = self.later_needs[0][0] if self.later_needs else n
        return [(0, first_end, self.energy_wh), *self.later_needs]


def least_loss(load: FlexLoad, price: float) -> float:
    """€ a kWh charged in one go loses at least at this price: its part of the restart, the base draw and the wear at the best power.

    For the slots without binaries for restarts and base draw (RESTART_SLOTS), where charging later would look cheaper
    than it is. The least wear of a kWh is in the plan's costs anyway.
    """
    power = load.max_power_w
    if load.wear_full > 0:
        # Slower wears the battery less, but the car's electronics run longer
        power = min(max(math.sqrt(load.overhead_w * price * power / load.wear_full), load.min_power_w), power)
    wear = load.wear_full * (power / load.max_power_w - 1 / WEAR_SEGMENTS)
    restart = load.restart_wh / max(load.energy_wh, load.restart_wh, 1.0)
    return max((load.overhead_w / power + restart) * price + wear, 0.0)


@dataclass(frozen=True, kw_only=True)
class ThermalLoad:
    """A heat pump warming the house, with the room temperature as a heat storage (linear, like EMHASS).

    The house model is one store (design/heat_pump.md, 14.1), the room T, in hours, kW and kWh/K:
        c·dT/dt = Q − u·(T − T_out) + g,   Q = COP·P/1000
    stepped exactly per slot with the inputs held. Below lower the plan pays cold_cost, above upper
    warm_cost (sun can push it there without the heat pump), per K and hour. With a target (the room
    setpoint) every kelvin away from it, up or down, costs deviation_cost per hour: without a saving the
    plan stays on the target (14.3).
    """

    name: str
    u: float
    c: float
    gains: float
    # The room temperature now
    inside: float
    outside: list[float]
    cop: list[float]
    lower: list[float]
    upper: list[float]
    max_power_w: float
    # What it draws without planning (holding the setpoint); taken out of the house load
    # and added back for the comparison without Sunflow
    baseline_w: list[float]
    cold_cost: float = 50.0
    warm_cost: float = 0.02
    # Reference room minus the model's mean: the plan shows the reference room's temperature
    offset: float = 0.0
    # The temperature the plan keeps to without a saving (per slot), and € per K and hour away from it
    target: list[float] | None = None
    deviation_cost: float = 0.0
    # Highest heat output per slot (W): the electric power is at most max_heat_w / COP
    max_heat_w: list[float] | None = None

    def step(self, dt: float) -> tuple[float, float]:
        """Over dt hours: φ = e^(−u·dt/c) and γ = ∫ e^(−u·s/c) ds, so T' = φ·T + γ·(Q + u·T_out + g)/c."""
        rate = self.u / self.c
        phi = math.exp(-rate * dt)
        return phi, (1 - phi) / rate if rate > 0 else dt

    def power_limit(self, t: int) -> float:
        """Highest electric power in slot t."""
        if self.max_heat_w is None:
            return self.max_power_w
        return min(self.max_power_w, self.max_heat_w[t] / max(self.cop[t], 1.0))


@dataclass(kw_only=True)
class FlexResult:
    """How much of a flexible load's need the plan covers."""

    name: str
    energy_wh: float
    planned_wh: float
    unmet_wh: float


SOLVER_TIME_LIMIT = 15
# Stop at 0.1 % from the optimum: the many equally cheap variants are not worth proving
SOLVER_GAP = 1e-3
# Coarser for the releases alone: the plan is found early, the rest of the time only proves it
RELEASE_GAP = 3e-3
# An on/off load is switched on when at least this share of its power is planned
ON_OFF_MIN_SHARE = 0.5
# € per switching on of an on/off load: equally cheap slots become one block instead of
# several pieces (a charger restarts each time), without passing up a clearly cheaper time
ON_OFF_START_COST = 0.01
# €/kWh for PV limited away: above the export tie-breaker, so PV is only limited when
# exporting it really costs (negative feed-in, peak penalty)
CURTAIL_COST = 0.01
# Above this share of the capacity the battery counts as full when choosing actions
FULL_FRACTION = 0.98
# Pieces of the power range for wear rising with the power (convex, so no binaries)
WEAR_SEGMENTS = 4
# Slots from now in which a restart is planned with binaries (more only slows the solver)
RESTART_SLOTS = 48
# What the grid signal may add to the cheapest plan: within the solver's own tolerance
SIGNAL_TOLERANCE = 1e-4
SIGNAL_TOLERANCE_EUR = 0.002
# Cost per W of change between consecutive slots (import, export, flexible loads): far below
# any price difference, it only picks the calm solution among equally cheap ones
SMOOTHING_COST = 1e-9
# €/kWh energy must be cheaper than its worth for a car only expected back
EXPECTED_MARGIN = 0.001
# The solver works with this multiple of the costs: per W they are so small that it would take the
# tie-breakers for rounding errors
COST_SCALE = 1e4


@dataclass(kw_only=True)
class BatterySlot:
    """One battery's share of a slot."""

    charge_w: float
    discharge_w: float
    soc_wh: float
    action: Action
    action_power_w: float | None


@dataclass(kw_only=True)
class PlanSlot:
    """Optimized values and the resulting control action for one slot.

    Charge, discharge and SoC are the sums over all batteries, the action is the first
    battery's; batteries holds each one by its key.
    """

    start: datetime
    end: datetime
    pv_w: float
    load_w: float
    price: float
    feed_in: float
    charge_w: float
    discharge_w: float
    import_w: float
    export_w: float
    soc_wh: float
    action: Action
    action_power_w: float | None
    flex_w: dict[str, float] = field(default_factory=dict)
    # Heat pumps planned with the house: power and what they would draw unplanned (W), room temperature (°C)
    heat_w: dict[str, float] = field(default_factory=dict)
    heat_base_w: dict[str, float] = field(default_factory=dict)
    room_c: dict[str, float] = field(default_factory=dict)
    # PV the plan limits away (negative feed-in, above the grid friendly export limit)
    curtail_w: float = 0.0
    # PV the inverter cuts at the fixed feed-in limit, as nothing takes it; not Sunflow's doing
    capped_w: float = 0.0
    price_estimated: bool = False
    batteries: dict[str, BatterySlot] = field(default_factory=dict)
    # Grid friendly by the exchange price: what the plan added to the price (€/kWh, see SlotInput)
    grid_signal: float = 0.0


@dataclass(kw_only=True)
class Plan:
    """Result of an optimization run."""

    slots: list[PlanSlot] = field(default_factory=list)
    flex: list[FlexResult] = field(default_factory=list)
    cost: float = 0.0
    baseline_cost: float = 0.0
    # Part of cost and baseline_cost for needs covered by an alternative (e.g. district heating)
    alternative_cost: float = 0.0
    baseline_alternative_cost: float = 0.0
    # Electricity cost per slot without Sunflow (for the cost chart)
    baseline_slot_costs: list[float] = field(default_factory=list)
    # Value of the energy left at the end; savings compare cost minus this value
    terminal_value: float = 0.0
    baseline_terminal_value: float = 0.0
    status: str = ""

    @property
    def savings(self) -> float:
        """Savings in € against self-consumption, including the energy left at the end."""
        return (self.baseline_cost - self.baseline_terminal_value) - (self.cost - self.terminal_value)


def choose_action(
    pv_w: float, load_w: float, charge_w: float, discharge_w: float, threshold: float, full: bool = False
) -> tuple[Action, float | None]:
    """Translate the optimized battery flow into a control action.

    Self-consumption (auto) already charges from surplus and covers deficits,
    so only deviations from it need an explicit command.
    """
    surplus = pv_w - load_w
    battery = charge_w - discharge_w
    if battery > max(surplus, 0) + threshold:
        return "force_charge", round(battery)
    if -battery > max(-surplus, 0) + threshold:
        return "force_discharge", round(-battery)
    if surplus < -threshold and -battery < -surplus - threshold:
        # Deficit but the battery should not fully cover it; a planned partial discharge
        # must be executed as a limit, "hold" would leave it unused
        if -battery > threshold:
            return "limit_discharge", round(-battery)
        return "hold", None
    # A (nearly) full battery takes nothing more in self-consumption anyway
    if surplus > threshold and battery < surplus - threshold and not full:
        # Surplus but the battery should not take all of it: the rest is exported
        return "limit_charge", round(max(battery, 0))
    return "auto", None


def smooth_actions(slots: list[PlanSlot] | list[BatterySlot], min_slots: int = 3) -> None:
    """Bridge short auto/hold blips between equal neighbours, in place.

    Partial discharges at low load sit on the auto/hold boundary; switching
    every 15 minutes gains fractions of a cent but makes the plan restless.
    Forced charge/discharge commands are never changed.
    """
    soft = {"auto", "hold"}
    changed = True
    while changed:
        changed = False
        i = 0
        while i < len(slots):
            j = i
            while j + 1 < len(slots) and slots[j + 1].action == slots[i].action:
                j += 1
            length = j - i + 1
            if (
                slots[i].action in soft
                and length < min_slots
                and 0 < i
                and j + 1 < len(slots)
                and slots[i - 1].action == slots[j + 1].action
                and slots[i - 1].action in soft
                and slots[i - 1].action != slots[i].action
            ):
                for k in range(i, j + 1):
                    slots[k].action = slots[i - 1].action
                changed = True
            i = j + 1


def simulate_self_consumption(
    inputs: list[SlotInput],
    battery: BatterySpec | list[BatterySpec],
    per_slot: list[float] | None = None,
    dts: list[float] | None = None,
    flows: list[tuple[float, float, float]] | None = None,
    export_cap_w: float | None = None,
) -> tuple[float, list[float]]:
    """Cost in € and final SoC per battery in Wh without Sunflow: batteries only follow surplus or deficit.

    Several batteries take the surplus and cover the deficit one after the other.
    per_slot, if given, receives the cost of every slot; flows its import, export and discharge (W).
    dts: hours per slot (the running slot counts for what is left of it, as in the plan it is compared with).
    export_cap_w: a fixed feed-in limit; the surplus above it is lost.
    """
    batteries = [battery] if isinstance(battery, BatterySpec) else battery
    socs = [b.soc_wh for b in batteries]
    cost = 0.0
    for t, slot in enumerate(inputs):
        dt = dts[t] if dts is not None else DT_H
        rest = slot.pv_w - slot.load_w
        discharged = 0.0
        for k, b in enumerate(batteries):
            if dt <= 0:
                break
            if rest >= 0:
                room = (b.capacity_wh - socs[k]) / (b.efficiency_charge * dt)
                charge = min(rest, b.max_charge_w, max(room, 0))
                socs[k] += charge * b.efficiency_charge * dt
                rest -= charge
            else:
                available = (socs[k] - b.min_soc_wh) * b.efficiency_discharge / dt
                discharge = min(-rest, b.max_discharge_w, max(available, 0))
                socs[k] -= discharge / b.efficiency_discharge * dt
                rest += discharge
                discharged += discharge
        export, imported = max(rest, 0.0), max(-rest, 0.0)
        if export_cap_w is not None:
            export = min(export, export_cap_w)
        slot_cost = (slot.price * imported - slot.feed_in * export) * dt / 1000
        cost += slot_cost
        if per_slot is not None:
            per_slot.append(slot_cost)
        if flows is not None:
            flows.append((imported, export, discharged))
    return cost, socs


def has_alternative(load: FlexLoad) -> bool:
    """The need can be covered otherwise at a real price (e.g. district heating)."""
    return load.unmet_cost < 1.0 and not load.expected


def immediate_flex(
    inputs: list[SlotInput], flex: list[FlexLoad], dts: list[float] | None = None
) -> tuple[list[SlotInput], float]:
    """Flexible loads without Sunflow, and the € the alternative covers.

    Must-have loads start right away at full power. Optional ones (PV only, or with an
    alternative heat source) only use the PV surplus, like a wallbox in PV mode; the
    alternative covers the rest.
    """
    extra = [0.0] * len(inputs)
    alternative = 0.0
    for load in flex:
        optional = load.pv_only or has_alternative(load)
        for first, end, energy in load.needs(len(inputs)):
            remaining = energy
            for t in range(first, end):
                if remaining <= 0:
                    break
                if not load.available[t]:
                    continue
                limit = load.max_power_w
                if optional:
                    limit = min(limit, max(inputs[t].pv_w - inputs[t].load_w - extra[t], 0.0))
                dt = dts[t] if dts is not None else DT_H
                if dt <= 0:
                    continue
                power = min(limit, remaining / dt)
                extra[t] += power
                remaining -= power * dt
            if has_alternative(load):
                alternative += max(remaining, 0.0) / 1000 * load.unmet_cost
    return [replace(slot, load_w=slot.load_w + extra[t]) for t, slot in enumerate(inputs)], alternative


# Efficiency of charging without its fixed loss, at most
MAX_PLAIN_EFFICIENCY = 0.995
# A surplus below the fixed loss stores nothing; kept above zero so the plan stays feasible
MIN_SMALL_CHARGE_EFFICIENCY = 0.02
# The fixed loss picks the slots of grid charging this far ahead; more binaries take the solver many
# seconds, so later slots count as charged at the gentle power
OVERHEAD_SLOTS = 24 * 4
# Charging above this share of the capacity per hour costs a little (€/kWh)
GENTLE_CHARGE_SHARE = 0.25
FAST_CHARGE_COST = 0.01


def overhead_candidates(
    inputs: list[SlotInput], pv_rest: list[float], round_trip: float, settings: Settings
) -> list[int]:
    """Slots without PV surplus in which charging from the grid can pay for later, dearer slots."""
    result = []
    dearest = 0.0
    prices = [slot.price + slot.import_penalty for slot in inputs]
    for t in range(len(inputs) - 1, -1, -1):
        if t < OVERHEAD_SLOTS and pv_rest[t] <= 0 and prices[t] < dearest * round_trip:
            result.append(t)
        dearest = max(dearest, prices[t])
    return result[::-1]


def optimize(
    inputs: list[SlotInput],
    battery: BatterySpec | list[BatterySpec],
    settings: Settings = Settings(),
    flex: list[FlexLoad] | tuple[FlexLoad, ...] = (),
    thermal: list[ThermalLoad] | tuple[ThermalLoad, ...] = (),
) -> Plan:
    """Compute the cost-optimal schedule of one or more batteries and the flexible loads.

    The full charge of the settings applies to the first battery only.
    """
    n = len(inputs)
    if n == 0:
        return Plan(status="no input")
    batteries = [battery] if isinstance(battery, BatterySpec) else list(battery)
    if not batteries:
        return Plan(status="no battery")
    batteries = [replace(b, soc_wh=min(max(b.soc_wh, 0), b.capacity_wh)) for b in batteries]
    m = len(batteries)
    flex = list(flex)
    # Variable layout: import, export (each n); per battery charge, discharge, soc (each n);
    # then per flexible load its power per slot, then the unmet energy of every need
    gi, ge = np.arange(n), n + np.arange(n)
    c = [2 * n + 3 * n * k + np.arange(n) for k in range(m)]
    d = [index + n for index in c]
    s = [index + 2 * n for index in c]
    base = 2 * n + 3 * n * m
    f = [base + k * n + np.arange(n) for k in range(len(flex))]
    needs = [load.needs(n) for load in flex]
    u: list[list[int]] = []
    for load_needs in needs:
        first = base + len(flex) * n + sum(len(x) for x in u)
        u.append(list(range(first, first + len(load_needs))))
    count = base + len(flex) * n + sum(len(x) for x in u)
    # Heat pumps with the house: power, room temperature, degrees below and above the band (each n)
    thermal = list(thermal)
    # PV left after the house with the heat pumps' usual draw: what PV-only uses and PV charging may take
    pv_rest = [inputs[t].pv_w - inputs[t].load_w - sum(heat.baseline_w[t] for heat in thermal) for t in range(n)]
    hp = [count + 4 * n * k + np.arange(n) for k in range(len(thermal))]
    room = [index + n for index in hp]
    cold = [index + 2 * n for index in hp]
    warm = [index + 3 * n for index in hp]
    count += 4 * n * len(thermal)
    # The end temperature that counts for later: the room at most the upper bound (warmth above it is no saving)
    kept = [count + k for k in range(len(thermal))]
    count += len(thermal)
    # Degrees above and below the target per slot (only with a target)
    above: list[Any] = []
    below: list[Any] = []
    for heat in thermal:
        if heat.target is not None:
            above.append(count + np.arange(n))
            below.append(count + n + np.arange(n))
            count += 2 * n
        else:
            above.append(None)
            below.append(None)
    eta_c = [b.efficiency_charge for b in batteries]
    eta_d = [b.efficiency_discharge for b in batteries]
    eta_g = [b.efficiency_charge_grid or b.efficiency_charge for b in batteries]
    # Grid charging loses more than PV charging: the share of the charge coming from the
    # grid gets its own variable (only when the efficiencies differ)
    cg: list[Any] = []
    for k in range(m):
        if eta_g[k] < eta_c[k] - 1e-9:
            cg.append(count + np.arange(n))
            count += n
        else:
            cg.append(None)
    split_grid = any(x is not None for x in cg)
    # Fixed loss while charging: from PV alone all of the surplus charges, so the loss is a share of
    # it; from the grid the plan chooses the slots and pays the loss in each (binaries below)
    eta_slot = [[eta_c[k]] * n for k in range(m)]
    overhead_slots: list[list[int]] = [[] for _ in range(m)]
    overhead: list[Any] = [None] * m
    fast: list[Any] = [None] * m
    for k, b in enumerate(batteries):
        if b.charge_overhead_w <= 0:
            continue
        # The efficiency holds at the typical power: without the fixed part it is higher
        plain = min(eta_c[k] + b.charge_overhead_w / max(b.charge_typical_w, 1.0), MAX_PLAIN_EFFICIENCY)
        bundled = min(b.capacity_wh * GENTLE_CHARGE_SHARE, b.max_charge_w)
        for t in range(n):
            power = min(pv_rest[t], b.max_charge_w) if pv_rest[t] > 0 else bundled
            eta_slot[k][t] = max(plain - b.charge_overhead_w / max(power, 1.0), MIN_SMALL_CHARGE_EFFICIENCY)
        if settings.allow_grid_charge and b.force_charge:
            overhead_slots[k] = overhead_candidates(inputs, pv_rest, eta_g[k] * eta_d[k], settings)
            for t in overhead_slots[k]:
                eta_slot[k][t] = plain
        overhead[k] = count + np.arange(n)
        fast[k] = count + n + np.arange(n)
        count += 2 * n
    # Power above the grid friendly limits per slot (export, import)
    over_export = count + np.arange(n) if settings.export_soft_limit_w is not None else None
    if over_export is not None:
        count += n
    over_import = count + np.arange(n) if settings.import_soft_limit_w is not None else None
    if over_import is not None:
        count += n
    # Shortfall (Wh) to a due full charge of the first battery
    full_short = count if settings.full_charge_slot is not None and 0 <= settings.full_charge_slot < n else None
    if full_short is not None:
        count += 1
    buffers = [(t, wh, penalty) for t, wh, penalty in settings.buffer if 0 <= t < n and wh > 0]
    buffer_short = count + np.arange(len(buffers))
    count += len(buffers)
    headrooms = [(t, wh, penalty) for t, wh, penalty in settings.headroom if 0 <= t < n]
    headroom_over = count + np.arange(len(headrooms))
    count += len(headrooms)
    # Wear rising with the power: per load and slot the power above each quarter of its maximum
    hinges: list[tuple[int, list[tuple[float, Any]]]] = []
    for k, load in enumerate(flex):
        if load.wear_full > 0:
            steps = []
            for j in range(1, WEAR_SEGMENTS):
                steps.append((load.max_power_w * j / WEAR_SEGMENTS, count + np.arange(n)))
                count += n
            hinges.append((k, steps))
    # Discharge limit or backup reserve, whichever is higher, per slot, also while a battery is below it
    dips = [settings.reserve_dip_wh[t] if t < len(settings.reserve_dip_wh) else 0.0 for t in range(n)]
    # A battery with its own reserve (or none) keeps it; the dip applies to the settings' reserve
    floors = [
        [max(b.min_soc_wh, b.reserve_wh if b.reserve_wh is not None else settings.reserve_wh - dips[t]) for t in range(n)]
        for b in batteries
    ]
    floor_sum = [sum(f[t] for f in floors) for t in range(n)]
    # Below it (at the start, after an outage) every slot short of it costs: refilled first. A floor
    # that rises after a dip below the reserve is kept the same way, so a forecast missed never
    # makes the plan infeasible
    dipping = any(dip > 0 for dip in dips)
    # Only while the batteries sit at the reserve: above it the reserve stays a hard floor
    tolerance = (
        max(settings.reserve_tolerance_wh, 0.0)
        if settings.reserve_wh > 0 and sum(b.soc_wh for b in batteries) <= max(floor_sum) + settings.reserve_tolerance_wh
        else 0.0
    )
    reserve_short = (
        count + np.arange(n)
        if dipping or tolerance > 0 or any(b.soc_wh < max(f) - 1 for b, f in zip(batteries, floors, strict=True))
        else None
    )
    if reserve_short is not None:
        count += n
    reserve_tolerated = count + np.arange(n) if tolerance > 0 else None
    if reserve_tolerated is not None:
        count += n
    # Own draw of each battery the plan cannot cover
    uncovered: list[Any] = []
    for b in batteries:
        if b.standby_w > 0:
            uncovered.append(count + np.arange(n))
            count += n
        else:
            uncovered.append(None)
    # Energy above the high SoC threshold per battery and slot
    high = [b.high_soc_wh if b.high_soc_wh is not None else settings.high_soc_wh for b in batteries]
    hs: list[Any] = []
    for k in range(m):
        if high[k] is not None and settings.high_soc_ct_per_kwh_h > 0:
            hs.append(count + np.arange(n))
            count += n
        else:
            hs.append(None)
    # PV limited away per slot, only where plants can be limited
    cu = count + np.arange(n) if any(i.curtailable_w > 0 for i in inputs) else None
    if cu is not None:
        count += n
    # PV the inverter cuts at the fixed feed-in limit: only where the surplus can exceed it
    feed_cap = settings.export_cap_w
    capped = count + np.arange(n) if feed_cap is not None and any(pv_rest[t] > feed_cap for t in range(n)) else None
    if capped is not None:
        count += n
    wear = [(b.wear_ct_per_kwh if b.wear_ct_per_kwh is not None else settings.wear_ct_per_kwh) / 100 for b in batteries]
    mean_price = float(np.mean([i.price for i in inputs]))
    # Energy left at the end is worth what it saves later, after losses and wear
    terminal = [max(mean_price * eta_d[k] - wear[k], 0.0) for k in range(m)]

    # Discharge leans towards the slots dear for the grid as well
    prices = [i.price + i.grid_signal for i in inputs]
    spread = max(prices) - min(prices)
    # Hours of each slot; of the running one only what is left, so its powers move less energy
    dts = [DT_H * min(max(settings.first_slot_share, 0.0), 1.0), *[DT_H] * (n - 1)]
    cost = np.zeros(count)
    # The grid signal alone: it only chooses among plans that cost the same (see solve)
    signal = np.zeros(count)
    for t, slot in enumerate(inputs):
        signal[gi[t]] = slot.grid_signal * dts[t] / 1000
        signal[ge[t]] = -slot.grid_signal * dts[t] / 1000
        cost[gi[t]] = (slot.price + slot.grid_signal + slot.import_penalty + settings.import_penalty_ct_per_kwh / 100) * dts[t] / 1000
        # Risk premium (max 0.5 ct/kWh): export late, after the battery is full. Equally
        # cheap if the forecast holds, but robust when PV falls short and like
        # self-consumption mode; must outweigh the smoothing of a flat export
        export_tie = 0.005 * (1 - t / n)
        cost[ge[t]] = (settings.export_penalty_ct_per_kwh / 100 - slot.feed_in - slot.grid_signal + export_tie) * dts[t] / 1000
        # Tie-breakers (max ~0.1 ct/kWh): when the timing does not matter, discharge in the
        # more expensive slots and, at equal prices, earlier, so the plan does not flip
        # between auto and hold every few minutes
        tie = 0.001 * (max(prices) - prices[t]) / spread if spread > 0 else 0.0
        tie += 0.001 * t / n
        for k in range(m):
            cost[d[k][t]] = (wear[k] + tie) * dts[t] / 1000
    # Slightly dearer early than late: PV that is lost anyway is stored today, not on a later day that may turn out different
    curtail_cost = CURTAIL_COST * (1.5 - 0.5 * np.arange(n) / n) * DT_H / 1000
    if capped is not None:
        # Always dearer than feeding in, so nothing is cut while the grid still takes it; cut energy costs nothing itself
        for t in range(n):
            cost[capped[t]] = max(cost[ge[t]], 0.0) + curtail_cost[t]
    for k in range(m):
        cost[s[k][-1]] -= terminal[k] / 1000
    if full_short is not None:
        cost[full_short] = settings.full_charge_penalty / 1000
    for index, (_, _, penalty) in zip(buffer_short, buffers, strict=True):
        cost[index] = penalty / 1000
    for index, (_, _, penalty) in zip(headroom_over, headrooms, strict=True):
        cost[index] = penalty / 1000
    if reserve_short is not None:
        cost[reserve_short] = RESERVE_PENALTY * DT_H / 1000
    if reserve_tolerated is not None:
        cost[reserve_tolerated] = RESERVE_TOLERANCE_PENALTY * DT_H / 1000
    for index in uncovered:
        if index is not None:
            cost[index] = STANDBY_UNCOVERED_PENALTY / 1000
    if cu is not None:
        cost[cu] = curtail_cost
    for k in range(m):
        if hs[k] is not None:
            cost[hs[k]] = settings.high_soc_ct_per_kwh_h / 100 * DT_H / 1000
    for over in (over_export, over_import):
        if over is not None:
            cost[over] = settings.peak_penalty_ct_per_kwh / 100 * DT_H / 1000
    # PV stored now is worth this much later; feed-in is what surplus earns otherwise
    stored_value = max(terminal[k] * eta_c[k] for k in range(m))
    mean_feed_in = float(np.mean([i.feed_in for i in inputs]))
    for k, load in enumerate(flex):
        # At the same price an expected car waits until it is there
        unmet = load.unmet_cost - (EXPECTED_MARGIN if load.expected else 0.0)
        optional = load.pv_only or unmet < 1.0
        if load.urgency and not optional:
            # Charging late must still beat not charging at all
            unmet += load.urgency * n
        if load.below_battery and optional:
            # Between feed-in and storage value: beats export, loses against charging
            unmet = min(unmet, max((stored_value + mean_feed_in) / 2, mean_feed_in + 0.001))
        for index in u[k]:
            cost[index] = unmet / 1000
        for t in range(n):
            cost[f[k][t]] += (load.urgency * t - load.priority_bonus) * DT_H / 1000
        if not load.on_off and load.max_power_w > 0 and (load.restart_wh > 0 or load.overhead_w > 0):
            for t in range(RESTART_SLOTS, n):
                cost[f[k][t]] += least_loss(load, max(inputs[t].price + inputs[t].import_penalty, 0.0)) * DT_H / 1000
    for k, steps in hinges:
        wear = flex[k].wear_full
        # wear * P² / Pmax as segments: slope wear/4 at first, then +wear/2 above each quarter
        for t in range(n):
            cost[f[k][t]] += wear / WEAR_SEGMENTS * dts[t] / 1000
            for _, over in steps:
                cost[over[t]] = 2 * wear / WEAR_SEGMENTS * dts[t] / 1000
    for k, heat in enumerate(thermal):
        for t in range(n):
            cost[cold[k][t]] = heat.cold_cost * dts[t]
            cost[warm[k][t]] = heat.warm_cost * dts[t]
            if above[k] is not None:
                cost[above[k][t]] = cost[below[k][t]] = heat.deviation_cost * dts[t]
        # Warmth left at the end in the house saves heat pump power later: worth it at the mean price and COP
        cost[kept[k]] -= mean_price * heat.c / max(float(np.mean(heat.cop)), 1.0)

    rows = n + m * n + sum(len(x) for x in u) + n * len(thermal)
    a_eq = lil_matrix((rows, count))
    b_eq = np.zeros(rows)
    for t, slot in enumerate(inputs):
        # Power balance
        a_eq[t, gi[t]] = 1
        a_eq[t, ge[t]] = -1
        for k in range(m):
            a_eq[t, d[k][t]] = 1
            a_eq[t, c[k][t]] = -1
        for k in range(len(flex)):
            a_eq[t, f[k][t]] = -1
        for k in range(len(thermal)):
            a_eq[t, hp[k][t]] = -1
        b_eq[t] = slot.load_w - slot.pv_w
        if cu is not None:
            a_eq[t, cu[t]] = -1
        if capped is not None:
            a_eq[t, capped[t]] = -1
        # State of charge of every battery
        for k, b in enumerate(batteries):
            row = n + k * n + t
            a_eq[row, s[k][t]] = 1
            a_eq[row, c[k][t]] = -eta_slot[k][t] * dts[t]
            a_eq[row, d[k][t]] = dts[t] / eta_d[k]
            if cg[k] is not None:
                a_eq[row, cg[k][t]] = eta_slot[k][t] * (1 - eta_g[k] / eta_c[k]) * dts[t]
            if overhead[k] is not None:
                a_eq[row, overhead[k][t]] = dts[t]
            if uncovered[k] is not None:
                a_eq[row, uncovered[k][t]] = -1
            b_eq[row] = -b.standby_w * dts[t]
            if t == 0:
                b_eq[row] += b.soc_wh
            else:
                a_eq[row, s[k][t - 1]] = -1
    row = n + m * n
    for k in range(len(flex)):
        for (first, end, energy), unmet_index in zip(needs[k], u[k], strict=True):
            # Energy delivered in the need's window plus unmet rest equals the need
            for t in range(first, end):
                a_eq[row, f[k][t]] = dts[t]
            a_eq[row, unmet_index] = 1
            b_eq[row] = energy
            row += 1
    for k, heat in enumerate(thermal):
        steps = {dt: heat.step(dt) for dt in set(dts)}
        for t in range(n):
            # T[t] − φ·T[t−1] − γ·COP·P/1000/c = γ·(u·T_out + gains)/c
            phi, gamma = steps[dts[t]]
            a_eq[row, room[k][t]] = 1
            a_eq[row, hp[k][t]] = -gamma * heat.cop[t] / 1000 / heat.c
            b_eq[row] = gamma * (heat.u * heat.outside[t] + heat.gains) / heat.c
            if t == 0:
                b_eq[row] += phi * heat.inside
            else:
                a_eq[row, room[k][t - 1]] = -phi
            row += 1

    soc_upper: list[float] = []
    grid_shares: list[float | None] = []
    soc_min: list[float] = []
    grid_charge = [settings.allow_grid_charge and b.force_charge for b in batteries]
    for k, b in enumerate(batteries):
        # A battery below its floor may stay there but must not be drained further; the
        # tolerance only lowers the settings' reserve, never the device's discharge limit
        lowest = min(*floors[k], b.soc_wh)
        if b.reserve_wh is None:
            lowest = max(min(b.min_soc_wh, b.soc_wh), lowest - tolerance)
        soc_min.append(lowest)
        # Charge limit for battery care; lifted while a full charge is due. Above it already,
        # the battery may stay there but not charge further
        limit = b.soc_limit_wh if b.soc_limit_wh is not None else settings.soc_limit_wh
        upper_k = b.capacity_wh
        grid_share = settings.grid_soc_limit_share if settings.soc_limit_wh is None else None
        if limit is not None and limit < b.capacity_wh and not b.limits_charge:
            grid_share = limit / b.capacity_wh
        elif limit is not None and not (k == 0 and full_short is not None):
            upper_k = min(b.capacity_wh, max(limit, b.soc_wh, soc_min[k]))
        soc_upper.append(upper_k)
        grid_shares.append(grid_share)
    lower = np.zeros(count)
    upper = np.full(count, np.inf)
    if reserve_tolerated is not None:
        upper[reserve_tolerated] = tolerance
    for t, slot in enumerate(inputs):
        surplus = max(pv_rest[t], 0)
        for k, b in enumerate(batteries):
            from_grid = grid_charge[k] and t not in settings.grid_charge_blocked
            # Without grid charging only the surplus over the house load may go into the battery
            upper[c[k][t]] = b.max_charge_w if from_grid else min(b.max_charge_w, surplus)
            upper[d[k][t]] = b.max_discharge_w
            if cg[k] is not None:
                upper[cg[k][t]] = b.max_charge_w if from_grid else 0.0
            lower[s[k][t]] = soc_min[k]
            upper[s[k][t]] = soc_upper[k]
            if uncovered[k] is not None:
                upper[uncovered[k][t]] = b.standby_w * dts[t]
            if overhead[k] is not None:
                upper[overhead[k][t]] = 0.0
                upper[fast[k][t]] = 0.0
        # The grid only carries what the house, loads and batteries can take or give
        upper[gi[t]] = max(slot.load_w, 0) + sum(b.max_charge_w for b in batteries) + sum(
            load.max_power_w for load in flex if load.available[t]
        ) + sum(heat.max_power_w for heat in thermal)
        # Export beyond the PV surplus would be stored energy sold at the feed-in price
        upper[ge[t]] = surplus + sum(
            b.max_discharge_w for b in batteries if settings.allow_battery_export and b.force_discharge
        )
        if cu is not None:
            upper[cu[t]] = min(max(slot.curtailable_w, 0.0), max(slot.pv_w, 0.0))
        if feed_cap is not None:
            upper[ge[t]] = min(upper[ge[t]], feed_cap)
        if capped is not None:
            # At most what is left of the surplus above the limit when nothing else takes it
            upper[capped[t]] = max(surplus - feed_cap, 0.0)
        for k, load in enumerate(flex):
            limit = load.max_power_w if load.available[t] else 0.0
            if load.pv_only:
                limit = min(limit, max(pv_rest[t], 0.0))
            upper[f[k][t]] = limit
        for k, heat in enumerate(thermal):
            upper[hp[k][t]] = heat.power_limit(t)
            lower[room[k][t]], upper[room[k][t]] = -np.inf, np.inf
    for k, heat in enumerate(thermal):
        lower[kept[k]], upper[kept[k]] = -np.inf, heat.upper[-1]

    # Import and export (charge and discharge) at the same time is physically impossible.
    # A linear model only does it when it pays: import cheaper than export, or negative
    # prices that reward burning energy in losses. Only those slots get binaries.
    export_value = [i.feed_in + i.grid_signal - settings.export_penalty_ct_per_kwh / 100 for i in inputs]
    grid_binary = [t for t, i in enumerate(inputs) if i.price + i.grid_signal < export_value[t] and upper[ge[t]] > 0]
    battery_binary = [
        (k, t) for t, i in enumerate(inputs) if i.price + i.grid_signal < 0 or export_value[t] < 0 for k in range(m)
    ]
    z = count + np.arange(len(grid_binary))
    y = count + len(grid_binary) + np.arange(len(battery_binary))
    total = count + len(grid_binary) + len(battery_binary)
    # Gates: one binary per gated slot (1 = released). Closed, the load (or the battery)
    # only runs on power imported at the same time, i.e. gets no PV or battery energy.
    names = {load.name: k for k, load in enumerate(flex)}

    def waits_for(after: list[tuple[str, float]] | tuple[tuple[str, float], ...]) -> list[tuple[int, float, int]]:
        """(load index, required Wh, last slot it can receive energy) per named load."""
        result = []
        for name, required in after:
            if name not in names or required <= 0:
                continue
            k = names[name]
            available = [t for t in range(n) if upper[f[k][t]] > 0]
            if not available:
                continue
            # What the load cannot get in the horizon must not hold others back forever
            deliverable = sum(upper[f[k][t]] for t in available) * DT_H
            result.append((k, min(required, deliverable * 0.999), available[-1]))
        return result

    # Rows as ({variable: coefficient}, upper bound), added to every solve
    gate_rows: list[tuple[dict[int, float], float]] = []
    if capped is not None:
        # The inverter only cuts while it feeds in: where importing can pay (a negative price), not both at once
        for k, t in enumerate(grid_binary):
            if upper[capped[t]] > 0:
                gate_rows.append(({capped[t]: 1, z[k]: upper[capped[t]]}, upper[capped[t]]))

    def add_gate(slots: list[tuple[int, int]], flows: list[Any], flow_max: float, soc_wh: float | None,
                 after: list[tuple[int, float, int]]) -> None:
        previous = None
        for t, b in slots:
            gate_rows.append(({**{flow[t]: 1 for flow in flows}, gi[t]: -1, b: -flow_max}, 0.0))
            if soc_wh is not None:
                # Energy in the batteries at the slot end: the load may take what is left in
                # the slot in which they reach the level (often the charge limit); the gate
                # closes again when they drop below
                gate_rows.append(({b: soc_wh, **{s[k][t]: -1 for k in range(m)}}, 0.0))
            for k, required, last in after:
                if t > last:
                    continue  # the named load cannot receive more: no longer waiting for it
                if t == 0:
                    upper[b] = 0.0
                    continue
                gate_rows.append(({b: required, **{f[k][tau]: -dts[tau] for tau in range(t)}}, 0.0))
            if soc_wh is None and previous is not None:
                # Received energy never decreases: once released, the gate stays open,
                # which also prunes the binary search a lot
                gate_rows.append(({previous: 1, b: -1}, 0.0))
            previous = b

    gate_slots: list[tuple[int, list[tuple[int, int]]]] = []
    for k, load in enumerate(flex):
        if load.gated:
            slots = [(t, total + i) for i, t in enumerate(t for t in range(n) if upper[f[k][t]] > 0)]
            total += len(slots)
            gate_slots.append((k, slots))
    # On/off loads: one binary per slot it may run in (1 = on) and one per switching on
    on_off_slots: list[tuple[int, list[tuple[int, int]]]] = []
    on_off_starts: list[int] = []
    for k, load in enumerate(flex):
        if load.on_off or load.restart_wh > 0 or load.overhead_w > 0:
            usable = (t for t in range(n) if upper[f[k][t]] > 0)
            if not load.on_off:
                first_end = load.needs(n)[0][1]
                usable = (t for t in usable if t < min(first_end, RESTART_SLOTS))
            slots = [(t, total + i) for i, t in enumerate(usable)]
            total += len(slots)
            on_off_slots.append((k, slots))
            on_off_starts.extend(range(total, total + len(slots)))
            total += len(slots)
    # Charging from the grid with a fixed loss: one binary per slot (1 = charging)
    charging: list[tuple[int, int, int]] = []
    for k in range(m):
        for t in overhead_slots[k]:
            if t not in settings.grid_charge_blocked:
                charging.append((k, t, total))
                total += 1
    battery_after = waits_for(settings.battery_gate_after)
    battery_slots = [(t, total + t) for t in range(n)] if battery_after else []
    total += len(battery_slots)
    # A charge limit only the grid keeps to (lifted for PV, or the device cannot limit its charge): one binary per stretch without PV surplus (1 = above
    # the limit, no grid charging in it)
    dark_runs: list[tuple[list[int], int]] = []
    if any(share is not None for share in grid_shares):
        run: list[int] = []
        for t in range(n + 1):
            if t < n and pv_rest[t] <= 0:
                run.append(t)
            elif run:
                dark_runs.append((run, total))
                total += 1
                run = []
    cost = np.concatenate([cost, np.zeros(total - count)])
    lower = np.concatenate([lower, np.zeros(total - count)])
    upper = np.concatenate([upper, np.ones(total - count)])
    for k, t, on in charging:
        b = batteries[k]
        upper[overhead[k][t]] = b.charge_overhead_w
        gate_rows.append(({c[k][t]: 1, on: -b.max_charge_w}, 0.0))
        gate_rows.append(({on: b.charge_overhead_w, overhead[k][t]: -1}, 0.0))
        # Fewer slots at more power lose less, but not at any power: gentle for the cells
        gentle = b.capacity_wh * GENTLE_CHARGE_SHARE
        if b.max_charge_w > gentle:
            upper[fast[k][t]] = b.max_charge_w
            cost[fast[k][t]] = FAST_CHARGE_COST * dts[t] / 1000
            gate_rows.append(({c[k][t]: 1, fast[k][t]: -1}, gentle))
    for k, slots in gate_slots:
        load = flex[k]
        add_gate(slots, [f[k]], load.max_power_w, load.gate_battery_wh, waits_for(load.gate_after))
        if load.gate_closed:
            for _, b in slots:
                upper[b] = 0.0
    if battery_slots:
        add_gate(battery_slots, c, sum(b.max_charge_w for b in batteries), None, battery_after)
    for k, b in enumerate(batteries):
        if not dark_runs or (share := grid_shares[k]) is None or (k == 0 and full_short is not None):
            continue
        grid_limit = b.capacity_wh * share
        for t in range(n):
            if pv_rest[t] > 0:
                # Charge beyond the PV surplus would be grid energy above the limit
                upper[c[k][t]] = min(upper[c[k][t]], pv_rest[t])
        for run, z in dark_runs:
            for t in run:
                # Below the limit (z = 0) the grid may charge up to it; above it (z = 1) not at all
                gate_rows.append(({s[k][t]: 1, z: -(b.capacity_wh - grid_limit)}, grid_limit))
                gate_rows.append(({c[k][t]: 1, z: upper[c[k][t]]}, upper[c[k][t]]))
    starts = iter(on_off_starts)
    for k, slots in on_off_slots:
        load = flex[k]
        previous: tuple[int, int] | None = None
        for t, b in slots:
            power = upper[f[k][t]]
            gate_rows.append(({f[k][t]: 1, b: -power}, 0.0))
            # Off, or between the minimum and full power: "on" while not charging would hide a pause
            least = ON_OFF_MIN_SHARE * power if load.on_off else min(load.min_power_w, power)
            gate_rows.append(({f[k][t]: -1, b: least}, 0.0))
            # Switched on in this slot: on now and not in the slot right before
            start = next(starts)
            if load.on_off:
                cost[start] = load.start_cost if load.start_cost is not None else ON_OFF_START_COST
            else:
                slot = inputs[t]
                # At the tariff without the grid signal: a restart is a loss, never grid friendly
                cost[start] = load.restart_wh / 1000 * max(slot.price + slot.import_penalty, 0.0)
                # Drawn while charging, whatever the power: fewer slots at more power waste less
                cost[b] = load.overhead_w * dts[t] / 1000 * max(slot.price + slot.import_penalty, 0.0)
            before = {previous[1]: -1} if previous is not None and previous[0] == t - 1 else {}
            # Running now: on in the first slot is no new start
            on_before = 1.0 if t == 0 and load.running else 0.0
            gate_rows.append(({b: 1, **before, start: -1}, on_before))
            previous = (t, b)
    for k, steps in hinges:
        for knee, over in steps:
            for t in range(n):
                if upper[f[k][t]] > knee:
                    gate_rows.append(({f[k][t]: 1, over[t]: -1}, knee))
                else:
                    upper[over[t]] = 0.0
    for over, flow, limit in (
        (over_export, ge, settings.export_soft_limit_w),
        (over_import, gi, settings.import_soft_limit_w),
    ):
        if over is not None:
            for t in range(n):
                # flow - over <= limit: only the part above the limit costs the penalty
                gate_rows.append(({flow[t]: 1, over[t]: -1}, limit))
    for k, heat in enumerate(thermal):
        for t in range(n):
            # T + cold >= lower and T - warm <= upper: only the degrees outside the band cost
            gate_rows.append(({room[k][t]: -1, cold[k][t]: -1}, -heat.lower[t]))
            gate_rows.append(({room[k][t]: 1, warm[k][t]: -1}, heat.upper[t]))
            if heat.target is not None:
                # T - above <= target and T + below >= target: only the degrees away from it cost
                gate_rows.append(({room[k][t]: 1, above[k][t]: -1}, heat.target[t]))
                gate_rows.append(({room[k][t]: -1, below[k][t]: -1}, -heat.target[t]))
        # kept <= T at the end
        gate_rows.append(({kept[k]: 1, room[k][-1]: -1}, 0.0))
    for k in range(m):
        if hs[k] is not None:
            # soc - above <= threshold: only the energy above it costs
            gate_rows.extend(({s[k][t]: 1, hs[k][t]: -1}, high[k]) for t in range(n))
    if full_short is not None:
        # soc at the target slot plus shortfall reaches (almost) full
        gate_rows.append(({s[0][settings.full_charge_slot]: -1, full_short: -1}, -batteries[0].capacity_wh * FULL_FRACTION))
    if reserve_short is not None:
        # soc of all batteries plus shortfall reaches their floors in every slot
        gate_rows.extend(
            (
                {
                    **{s[k][t]: -1 for k in range(m)},
                    reserve_short[t]: -1,
                    **({reserve_tolerated[t]: -1} if reserve_tolerated is not None else {}),
                },
                -floor_sum[t],
            )
            for t in range(n)
        )
    # soc of all batteries plus shortfall reaches the floor plus the buffer; the buffer lies
    # above the backup reserve, also while the battery is below the reserve now
    gate_rows.extend(
        ({**{s[k][t]: -1 for k in range(m)}, index: -1}, -(floor_sum[t] + wh))
        for index, (t, wh, _) in zip(buffer_short, buffers, strict=True)
    )
    # soc of all batteries minus what lies above stays within the room left for more PV
    gate_rows.extend(
        ({**{s[k][t]: 1 for k in range(m)}, index: -1}, wh)
        for index, (t, wh, _) in zip(headroom_over, headrooms, strict=True)
    )
    if m > 1:
        for t in range(n):
            surplus = max(pv_rest[t], 0.0)
            # Batteries charge from PV or the grid, not from each other (that only loses energy)
            gate_rows.append(({**{c[k][t]: 1 for k in range(m)}, gi[t]: -1}, surplus))
            if split_grid:
                # Together, the PV shares cannot exceed the surplus
                gate_rows.append(
                    ({**{c[k][t]: 1 for k in range(m)}, **{cg[k][t]: -1 for k in range(m) if cg[k] is not None}}, surplus)
                )
    integrality = np.zeros(total)
    integrality[count:] = 1
    # A start follows from the on/off binaries (minimized, it is 0 or 1 anyway): no branching on it
    integrality[on_off_starts] = 0
    binary_total = total
    smoothed = [gi, ge, *f, *hp]

    real = cost - np.concatenate([signal, np.zeros(total - count)])
    signalled = bool(np.any(signal))

    def solve(
        smooth: bool,
        fixed_binaries: np.ndarray | None = None,
        base: np.ndarray | None = None,
        cap: float | None = None,
        relaxed: list[int] | None = None,
        fixed: tuple[list[int], np.ndarray] | None = None,
        gap: float = SOLVER_GAP,
    ) -> Any:
        """Solve; smoothing adds delta[t] >= |v[t] - v[t-1]| for grid flows and flexible loads.

        base is the objective (default: with the grid signal); cap bounds the cost without it.
        relaxed lists binaries that may take fractions, fixed binaries and the solution they keep.
        """
        lo, up, integ = lower.copy(), upper.copy(), integrality.copy()
        if relaxed is not None:
            integ[relaxed] = 0
        if fixed is not None:
            indices, values = fixed
            lo[indices] = up[indices] = np.round(values[indices])
            integ[indices] = 0
        obj = (cost if base is None else base).copy()
        if fixed_binaries is not None:
            lo[count:binary_total] = up[count:binary_total] = fixed_binaries
            integ[count:binary_total] = 0
        size = binary_total
        if smooth:
            size += len(smoothed) * (n - 1)
            extra = size - binary_total
            obj = np.concatenate([obj, np.full(extra, SMOOTHING_COST)])
            lo = np.concatenate([lo, np.zeros(extra)])
            up = np.concatenate([up, np.full(extra, np.inf)])
            integ = np.concatenate([integ, np.zeros(extra)])

        restrict_battery = any(not load.uses_battery for load in flex)
        # Not where buying is paid for: there the PV that covers the house is cut too
        own_pv_slots = (
            [t for t, slot in enumerate(inputs) if slot.price + slot.grid_signal >= 0]
            if (cu is not None or capped is not None) and not settings.allow_battery_export
            else []
        )
        pv_only = [k for k, load in enumerate(flex) if load.pv_only]
        split_rows = sum(2 * n for x in cg if x is not None) if m == 1 else sum(n for x in cg if x is not None)
        a_ub = lil_matrix(
            (
                2 * (len(grid_binary) + len(battery_binary))
                + 2 * (size - binary_total)
                + (n if restrict_battery else 0)
                + (n if len(pv_only) > 1 else 0)
                + len(own_pv_slots)
                + split_rows
                + len(gate_rows),
                size,
            )
        )
        b_ub = np.zeros(a_ub.shape[0])
        row = 0
        for t in own_pv_slots:
            # Export + PV cut away <= PV surplus: the battery does not feed in what the PV could
            a_ub[row, ge[t]] = 1
            for lost in (cu, capped):
                if lost is not None:
                    a_ub[row, lost[t]] = 1
            b_ub[row] = max(inputs[t].pv_w - inputs[t].load_w, 0.0)
            row += 1
        for k, t in enumerate(grid_binary):
            # import <= M * z, export <= M * (1 - z)
            a_ub[row, gi[t]], a_ub[row, z[k]] = 1, -upper[gi[t]]
            a_ub[row + 1, ge[t]], a_ub[row + 1, z[k]] = 1, upper[ge[t]]
            b_ub[row + 1] = upper[ge[t]]
            row += 2
        for i, (k, t) in enumerate(battery_binary):
            a_ub[row, c[k][t]], a_ub[row, y[i]] = 1, -upper[c[k][t]]
            a_ub[row + 1, d[k][t]], a_ub[row + 1, y[i]] = 1, upper[d[k][t]]
            b_ub[row + 1] = upper[d[k][t]]
            row += 2
        if restrict_battery:
            # The batteries only serve the house, allowed loads and export
            for t, slot in enumerate(inputs):
                for k in range(m):
                    a_ub[row, d[k][t]] = 1
                a_ub[row, ge[t]] = -1
                for k, load in enumerate(flex):
                    if load.uses_battery:
                        a_ub[row, f[k][t]] = -1
                # The heat pumps are part of the house the battery serves
                for k in range(len(thermal)):
                    a_ub[row, hp[k][t]] = -1
                b_ub[row] = slot.load_w
                row += 1
        if len(pv_only) > 1:
            # Together, PV-only loads cannot take more than the surplus
            for t in range(n):
                for k in pv_only:
                    a_ub[row, f[k][t]] = 1
                b_ub[row] = max(pv_rest[t], 0.0)
                row += 1
        for k in range(m):
            if cg[k] is None:
                continue
            for t in range(n):
                # The grid share is part of the charge
                a_ub[row, cg[k][t]], a_ub[row, c[k][t]] = 1, -1
                row += 1
                if m == 1:
                    # The rest cannot exceed the PV surplus (several batteries: a joint row)
                    a_ub[row, c[k][t]], a_ub[row, cg[k][t]] = 1, -1
                    b_ub[row] = max(pv_rest[t], 0.0)
                    row += 1
        for coefficients, bound in gate_rows:
            for index, value in coefficients.items():
                a_ub[row, index] = value
            b_ub[row] = bound
            row += 1
        if smooth:
            delta = binary_total
            for series in smoothed:
                for t in range(1, n):
                    a_ub[row, series[t]], a_ub[row, series[t - 1]], a_ub[row, delta] = 1, -1, -1
                    a_ub[row + 1, series[t]], a_ub[row + 1, series[t - 1]], a_ub[row + 1, delta] = -1, 1, -1
                    row += 2
                    delta += 1

        a_eq_full = lil_matrix((rows, size))
        a_eq_full[:, :count] = a_eq
        constraints = [LinearConstraint(a_eq_full.tocsr(), b_eq, b_eq)]
        if row:
            constraints.append(LinearConstraint(a_ub.tocsr(), -np.inf, b_ub))
        if cap is not None:
            constraints.append(LinearConstraint(np.concatenate([real, np.zeros(size - total)]).reshape(1, -1), -np.inf, cap))
        return milp(
            obj * COST_SCALE,
            constraints=constraints,
            integrality=integ,
            bounds=Bounds(lo, up),
            options={"time_limit": SOLVER_TIME_LIMIT, "mip_rel_gap": gap},
        )

    # Releases (gates, restarts, the grid limit) and the slots of grid charging decided together take
    # the solver many times as long as one after the other, for a fraction of a cent: the releases
    # first, with the fixed charging loss spread, then the charging slots with the releases kept
    chargings = [on for _, _, on in charging]
    others = sorted({i for i in range(count, total) if integrality[i]} - set(chargings))
    decided = None
    if chargings and others:
        first = solve(smooth=False, base=real, relaxed=chargings, gap=RELEASE_GAP)
        if first.x is not None:
            decided = (others, first.x)

    cap = None
    if signalled:
        # Costs and battery life first: the cheapest plan without the signal sets the bound, the
        # signal then only picks the most grid friendly of the plans that cost no more
        cheapest = solve(smooth=False, base=real, fixed=decided)
        if cheapest.x is None and decided is not None:
            # Spread, the loss is smaller than in the plan: a release that only just worked may not any more
            decided = None
            cheapest = solve(smooth=False, base=real)
        if cheapest.x is not None:
            best = float(real @ cheapest.x[:total])
            cap = best + abs(best) * SIGNAL_TOLERANCE + SIGNAL_TOLERANCE_EUR
    if binary_total > count:
        # Smoothing makes the mixed-integer problem much harder: decide the binaries first,
        # then smooth the remaining linear problem with them fixed
        result = solve(smooth=False, cap=cap, fixed=decided)
        if result.x is None and decided is not None and cap is None:
            result = solve(smooth=False)
        if result.x is not None:
            smoothed_result = solve(smooth=True, fixed_binaries=np.round(result.x[count:binary_total]), cap=cap)
            if smoothed_result.success:
                result = smoothed_result
    else:
        result = solve(smooth=True, cap=cap)
    if result.x is None and cap is not None and cheapest.x is not None:
        result = cheapest
    plan = Plan(status=result.message)
    # On the time limit the best solution found so far is still a valid plan
    if result.x is None:
        return plan
    x = result.x
    for t, slot in enumerate(inputs):
        flex_now = sum(x[f[k][t]] for k in range(len(flex))) + sum(x[hp[k][t]] for k in range(len(thermal)))
        curtail = float(x[cu[t]]) if cu is not None else 0.0
        cut = float(x[capped[t]]) if capped is not None else 0.0
        net = [float(x[d[k][t]] - x[c[k][t]]) for k in range(m)]
        shares: dict[str, BatterySlot] = {}
        for k, b in enumerate(batteries):
            # What this battery sees: the house and loads after PV and the other batteries' plan
            action, power = choose_action(
                slot.pv_w - curtail + sum(net) - net[k],
                slot.load_w + flex_now,
                x[c[k][t]],
                x[d[k][t]],
                settings.action_threshold_w,
                # Only a really full battery stops by itself; at a care limit charging must be limited
                full=soc_upper[k] >= b.capacity_wh and x[s[k][t]] >= b.capacity_wh * FULL_FRACTION,
            )
            if m > 1 and action == "auto":
                # Batteries in self-consumption share every deficit and surplus among them;
                # one the plan leaves out must be told so
                own = net[k]
                house = slot.pv_w - curtail - slot.load_w - flex_now
                threshold = settings.action_threshold_w
                if house < -threshold and own < threshold:
                    action, power = "hold", None
                elif house > threshold and -own < threshold and x[s[k][t]] < b.capacity_wh * FULL_FRACTION:
                    action, power = "limit_charge", round(max(-own, 0.0))
            shares[b.key] = BatterySlot(
                charge_w=float(x[c[k][t]]),
                discharge_w=float(x[d[k][t]]),
                soc_wh=float(x[s[k][t]]),
                action=action,
                action_power_w=power,
            )
        plan.slots.append(
            PlanSlot(
                start=slot.start,
                end=slot.start + timedelta(minutes=15),
                pv_w=slot.pv_w,
                load_w=slot.load_w,
                price=slot.price,
                feed_in=slot.feed_in,
                charge_w=sum(share.charge_w for share in shares.values()),
                discharge_w=sum(share.discharge_w for share in shares.values()),
                import_w=float(x[gi[t]]),
                export_w=float(x[ge[t]]),
                soc_wh=sum(share.soc_wh for share in shares.values()),
                action="auto",
                action_power_w=None,
                flex_w={load.name: float(x[f[k][t]]) for k, load in enumerate(flex)},
                heat_w={heat.name: float(x[hp[k][t]]) for k, heat in enumerate(thermal)},
                heat_base_w={heat.name: heat.baseline_w[t] for heat in thermal},
                room_c={heat.name: float(x[room[k][t]]) + heat.offset for k, heat in enumerate(thermal)},
                curtail_w=curtail,
                capped_w=cut,
                grid_signal=slot.grid_signal,
                price_estimated=slot.price_estimated,
                batteries=shares,
            )
        )
    plan.flex = [
        FlexResult(
            name=load.name,
            energy_wh=sum(energy for _, _, energy in needs[k]),
            planned_wh=float(sum(x[f[k][t]] * dts[t] for t in range(n))),
            unmet_wh=float(sum(x[index] for index in u[k])),
        )
        for k, load in enumerate(flex)
    ]
    for b in batteries:
        smooth_actions([p.batteries[b.key] for p in plan.slots])
    first = batteries[0].key
    for p in plan.slots:
        p.action, p.action_power_w = p.batteries[first].action, p.batteries[first].action_power_w
    plan.terminal_value = sum(terminal[k] * plan.slots[-1].batteries[b.key].soc_wh for k, b in enumerate(batteries)) / 1000
    plan.alternative_cost = sum(
        r.unmet_wh / 1000 * load.unmet_cost for r, load in zip(plan.flex, flex, strict=True) if has_alternative(load)
    )
    plan.cost = plan.alternative_cost + sum(
        (p.price * p.import_w - p.feed_in * p.export_w) * dt / 1000 for p, dt in zip(plan.slots, dts, strict=False)
    )
    # The running slot for what is left of it, as in the plan: else the savings swing within every quarter hour
    baseline_inputs, plan.baseline_alternative_cost = immediate_flex(inputs, flex, dts)
    # Without Sunflow the heat pumps draw what they would unplanned
    baseline_inputs = [
        replace(slot, load_w=slot.load_w + sum(heat.baseline_w[t] for heat in thermal)) for t, slot in enumerate(baseline_inputs)
    ]
    plan.baseline_cost, baseline_socs = simulate_self_consumption(baseline_inputs, batteries, plan.baseline_slot_costs, dts, export_cap_w=feed_cap)
    plan.baseline_cost += plan.baseline_alternative_cost
    plan.baseline_terminal_value = sum(terminal[k] * baseline_socs[k] for k in range(m)) / 1000
    return plan
