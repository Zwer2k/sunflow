"""Each past day computed again with what was measured: as it ran, without control, with a perfect forecast.

Every run starts from the SoC measured at the start of the local day and sees the measured PV and house
load (controllable consumers as they ran) at the recorded import prices. A run costs grid import less
feed-in plus the battery's wear per kWh discharged, as the plan weighs them.

- "actual": the measured grid and battery.
- "self_consumption": the battery only follows surplus and deficit, above the same floor.
- "optimal": the optimizer with the measured days as forecast, by cost alone.
- "with_strategy": the same with the strategy chosen ("storage" adds to grid power in expensive periods).

The runs end the day with different SoCs. What that energy is worth depends on the next day: it may
replace the next cheap charge, cover the evening or only push PV to the grid. So each end is valued by
the measured next day: the least the next day costs from it, against the least it costs from the
measured end. A day is reviewed once its next day is recorded too; the perfect runs plan both days, so
they do not empty the battery at midnight for lack of a tomorrow.

actual - with_strategy is what not knowing the day cost at most: forecast errors of PV and consumption
and deviations of the control from the plan. with_strategy - optimal is what the strategy costs on
purpose. The model's losses are the configured ones; where the real battery loses less or more, the
runs differ by that too. The battery's own draw counts in the computed runs as a load it covers (the
measured run has it in its SoC already); else they would gain a kWh and more a day.
"""

from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from sunflow.config.models import SunflowConfig
from sunflow.planning.explain import grid_charge_w
from sunflow.planning.optimizer import (
    BatterySpec,
    PlanSlot,
    Settings,
    SlotInput,
    optimize,
    simulate_self_consumption,
)
from sunflow.planning.plan import cheap_slots, optimizer_settings

# Raised when the computation changes: stored days of an older version are computed again
REVIEW_VERSION = 1
REVIEW_DAYS = 30
DT_H = 0.25
SLOT = timedelta(minutes=15)
MEASURED = ("actual_pv_w", "actual_load_w", "actual_grid_w", "actual_battery_w", "actual_soc_wh", "planned_price")


@dataclass(kw_only=True)
class Run:
    """Energy and cost of one way the day could have run."""

    grid_cost: float
    wear_cost: float
    # € the SoC at the end saves the next day against the measured end (negative: costs more)
    end_value: float
    import_wh: float
    export_wh: float
    grid_charge_wh: float
    discharge_wh: float
    end_soc_wh: float

    @property
    def cost(self) -> float:
        """What the day cost, with the energy left over valued by the next day."""
        return self.grid_cost + self.wear_cost - self.end_value


@dataclass(kw_only=True)
class DayReview:
    """A past day as it ran, without control and with a perfect forecast."""

    day: date
    actual: Run
    self_consumption: Run
    # Perfect forecast: by cost alone, and with the strategy chosen (what the strategy costs on purpose)
    optimal: Run
    with_strategy: Run
    pv_wh: float
    load_wh: float
    # The plan of the evening before (None where it was not recorded for the whole day)
    pv_planned_wh: float | None
    load_planned_wh: float | None

    def as_dict(self) -> dict[str, Any]:
        """For the store and the API: runs with their cost, energy in Wh."""
        result: dict[str, Any] = {"day": self.day.isoformat()}
        for name in ("actual", "self_consumption", "optimal", "with_strategy"):
            run: Run = getattr(self, name)
            result[name] = {key: round(value, 4 if key.endswith(("cost", "value")) else 1) for key, value in asdict(run).items()}
            result[name]["cost"] = round(run.cost, 4)
        for key in ("pv_wh", "load_wh", "pv_planned_wh", "load_planned_wh"):
            value = getattr(self, key)
            result[key] = round(value, 1) if value is not None else None
        return result


def combined(specs: list[BatterySpec]) -> BatterySpec:
    """Several batteries as one (the review compares the site, not the share of each)."""
    lead = specs[0]
    return replace(
        lead,
        capacity_wh=sum(s.capacity_wh for s in specs),
        soc_wh=sum(s.soc_wh for s in specs),
        min_soc_wh=sum(s.min_soc_wh for s in specs),
        max_charge_w=sum(s.max_charge_w for s in specs),
        max_discharge_w=sum(s.max_discharge_w for s in specs),
        standby_w=sum(s.standby_w for s in specs),
        reserve_wh=None,
        soc_limit_wh=None,
        high_soc_wh=None,
    )


def review_settings(config: SunflowConfig, battery: BatterySpec, battery_device_id: str = "") -> Settings:
    """The plan's settings without what only expresses the strategy: money, wear and the reserve count."""
    return replace(
        optimizer_settings(config, battery, battery_device_id),
        allow_grid_charge=config.optimizer.allow_grid_charge,
        import_penalty_ct_per_kwh=0.0,
        export_penalty_ct_per_kwh=0.0,
        export_soft_limit_w=None,
        import_soft_limit_w=None,
        reserve_tolerance_wh=0.0,
    )


def day_rows(rows: list[dict[str, Any]], day: date, tz: tzinfo) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """The slot before the local day (for its start SoC) and every slot of it; None where one is missing."""
    # In UTC: a local day has 92 or 100 slots when the clocks change
    start = datetime.combine(day, time(), tz).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(), tz).astimezone(UTC)
    by_start = {datetime.fromisoformat(row["start"]).astimezone(UTC): row for row in rows}
    previous = by_start.get(start - SLOT)
    slots = []
    moment = start
    while moment < end:
        slots.append(by_start.get(moment))
        moment += SLOT
    complete = [row for row in slots if row is not None and all(row.get(key) is not None for key in MEASURED)]
    if previous is None or previous.get("actual_soc_wh") is None or len(complete) < len(slots):
        return None
    return previous, complete


def perfect_settings(settings: Settings, floor: float) -> Settings:
    """For a known day: no buffer or room against forecast errors, the reserve down to where the battery went."""
    return replace(
        settings, reserve_wh=min(settings.reserve_wh, floor), reserve_dip_wh=(), buffer=(), headroom=(),
        full_charge_slot=None, first_slot_share=1.0,
    )  # fmt: skip


class _Day:
    """The measured slots of one day as optimizer input, and what the battery may do in them."""

    def __init__(self, slots: list[dict[str, Any]], battery: BatterySpec, settings: Settings, feed_in: float, floor: float) -> None:
        self.inputs = [
            SlotInput(
                start=datetime.fromisoformat(row["start"]),
                pv_w=max(row["actual_pv_w"], 0.0),
                load_w=max(row["actual_load_w"], 0.0) + battery.standby_w,
                price=row["planned_price"],
                feed_in=feed_in,
            )
            for row in slots
        ]
        self.spec = replace(battery, standby_w=0.0, min_soc_wh=min(battery.min_soc_wh, floor))
        self.settings = perfect_settings(settings, floor)
        self.wear = (battery.wear_ct_per_kwh if battery.wear_ct_per_kwh is not None else settings.wear_ct_per_kwh) / 100
        mean_price = sum(slot.price for slot in self.inputs) / len(self.inputs)
        # As the optimizer values what is left after its horizon
        self.terminal_per_wh = max(mean_price * battery.efficiency_discharge - self.wear, 0.0) / 1000

    def money(self, slots: list[PlanSlot]) -> float:
        """Grid and wear of planned slots (€)."""
        return sum((p.import_w * p.price - p.export_w * p.feed_in + p.discharge_w * self.wear) * DT_H for p in slots) / 1000

    def least_cost(self, start_soc: float) -> float:
        """The least the day costs from this SoC, net of what is left at its end."""
        plan = optimize(self.inputs, replace(self.spec, soc_wh=start_soc), self.settings)
        return self.money(plan.slots) - plan.slots[-1].soc_wh * self.terminal_per_wh


def _run_of(slots: list[PlanSlot], day: _Day, end_value: float) -> Run:
    return Run(
        grid_cost=sum((p.import_w * p.price - p.export_w * p.feed_in) * DT_H for p in slots) / 1000,
        wear_cost=sum(p.discharge_w for p in slots) * DT_H / 1000 * day.wear,
        end_value=end_value,
        import_wh=sum(p.import_w for p in slots) * DT_H,
        export_wh=sum(p.export_w for p in slots) * DT_H,
        grid_charge_wh=sum(grid_charge_w(p) for p in slots) * DT_H,
        discharge_wh=sum(p.discharge_w for p in slots) * DT_H,
        end_soc_wh=slots[-1].soc_wh,
    )


def _actual(rows: list[dict[str, Any]], feed_in: float, wear: float) -> Run:
    grid = [row["actual_grid_w"] for row in rows]
    battery = [row["actual_battery_w"] for row in rows]
    return Run(
        grid_cost=sum((max(g, 0.0) * row["planned_price"] - max(-g, 0.0) * feed_in) * DT_H for g, row in zip(grid, rows, strict=True)) / 1000,
        wear_cost=sum(max(-b, 0.0) for b in battery) * DT_H / 1000 * wear,
        end_value=0.0,
        import_wh=sum(max(g, 0.0) for g in grid) * DT_H,
        export_wh=sum(max(-g, 0.0) for g in grid) * DT_H,
        grid_charge_wh=sum(min(max(b, 0.0), max(g, 0.0)) for b, g in zip(battery, grid, strict=True)) * DT_H,
        discharge_wh=sum(max(-b, 0.0) for b in battery) * DT_H,
        end_soc_wh=rows[-1]["actual_soc_wh"],
    )


def review_day(
    rows: list[dict[str, Any]],
    day: date,
    tz: tzinfo,
    battery: BatterySpec,
    settings: Settings,
    feed_in: float,
    strategy_settings: Settings | None = None,
    premium: float = 0.0,
) -> DayReview | None:
    """The day's runs; None until the day and the next one are recorded completely.

    settings: money, wear and reserve only (review_settings); strategy_settings and premium: the plan's
    with the strategy (optimizer_settings, STORAGE_PREMIUM) for the perfect run with the strategy.
    """
    found, following = day_rows(rows, day, tz), day_rows(rows, day + timedelta(days=1), tz)
    if found is None or following is None:
        return None
    previous, slots = found
    _, next_slots = following
    start_soc = previous["actual_soc_wh"]
    # The perfect runs may go as low as the battery went (the flexible reserve dips below it on sunny days)
    floor = min(start_soc, *(row["actual_soc_wh"] for row in slots + next_slots))
    today, tomorrow = _Day(slots, battery, settings, feed_in, floor), _Day(next_slots, battery, settings, feed_in, floor)
    both = _Day(slots + next_slots, battery, settings, feed_in, floor)
    actual = _actual(slots, feed_in, today.wear)
    baseline = tomorrow.least_cost(actual.end_soc_wh)

    def end_value(soc: float) -> float:
        return baseline - tomorrow.least_cost(soc)

    flows: list[tuple[float, float, float]] = []
    reserve = max(today.spec.min_soc_wh, today.settings.reserve_wh)
    grid_cost, socs = simulate_self_consumption(
        today.inputs, replace(today.spec, soc_wh=start_soc, min_soc_wh=reserve), flows=flows, export_cap_w=today.settings.export_cap_w
    )
    own = Run(
        grid_cost=grid_cost,
        wear_cost=sum(d for _, _, d in flows) * DT_H / 1000 * today.wear,
        end_value=end_value(socs[0]),
        import_wh=sum(i for i, _, _ in flows) * DT_H,
        export_wh=sum(e for _, e, _ in flows) * DT_H,
        grid_charge_wh=0.0,
        discharge_wh=sum(d for _, _, d in flows) * DT_H,
        end_soc_wh=socs[0],
    )

    n = len(slots)
    plan = optimize(both.inputs, replace(both.spec, soc_wh=start_soc), both.settings)
    if not plan.slots:
        return None
    optimal = _run_of(plan.slots[:n], today, end_value(plan.slots[n - 1].soc_wh))
    # The strategy as the plan applies it: "storage" adds to grid power in expensive periods; money only counts
    cheap = cheap_slots([slot.price for slot in both.inputs])
    steered = [replace(slot, import_penalty=0.0 if low else premium) for slot, low in zip(both.inputs, cheap, strict=True)]
    plan = optimize(steered, replace(both.spec, soc_wh=start_soc), perfect_settings(strategy_settings or settings, floor))
    if not plan.slots:
        return None
    with_strategy = _run_of(plan.slots[:n], today, end_value(plan.slots[n - 1].soc_wh))

    def planned(key: str) -> float | None:
        values = [row.get(key) for row in slots]
        return sum(values) * DT_H if all(v is not None for v in values) else None  # type: ignore[misc]

    return DayReview(
        day=day,
        actual=actual,
        self_consumption=own,
        optimal=optimal,
        with_strategy=with_strategy,
        pv_wh=sum(max(row["actual_pv_w"], 0.0) for row in slots) * DT_H,
        # The house without the wallboxes, as the load forecast is compared
        load_wh=sum(max(row["actual_load_w"] - (row.get("actual_loadpoint_w") or 0.0), 0.0) for row in slots) * DT_H,
        pv_planned_wh=planned("dayahead_pv_w"),
        load_planned_wh=planned("dayahead_load_w"),
    )
