"""Statistics of a heat pump per day and month (design/heat_pump.md 16): heat and electricity per activity, the
coefficient of performance over the energy, where the electricity came from and what it cost, compressor starts
and writes.

Heat and electricity come from the 5 minute rows of the heat pump (heat_pump_samples). The electricity is split
into PV, home battery and grid per 15 minute slot of the recording the same way as for the other consumers
(consumer_stats.split_slot), with the heat pump as one more consumer next to those of the slot; prices as there:
grid energy at the import price of its slot, own energy at the feed-in it did not earn.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from .consumer_stats import SLOT_HOURS, BatteryContent, split_slot

# Length of one heat pump row
ROW = timedelta(minutes=5)
ROW_HOURS = ROW.total_seconds() / 3600
SLOT = timedelta(hours=SLOT_HOURS)
# Activities shown on their own; the rest (standby, after-run, unknown) counts as "other"
ACTIVITIES = ("heating", "hot_water", "defrost")
OTHER = "other"
# Key of the heat pump among the consumers of a slot
HEAT_PUMP = "__heat_pump__"


@dataclass(kw_only=True)
class Totals:
    """Sums of a day, a month or the whole period."""

    heat_wh: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    electric_wh: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    # Of the rows whose heat and electricity are both known: what the coefficient of performance divides
    heat_known_wh: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    electric_known_wh: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    pv_wh: float = 0.0
    battery_wh: float = 0.0
    battery_solar_wh: float = 0.0
    grid_wh: float = 0.0
    paid_eur: float = 0.0
    cost_eur: float = 0.0
    grid_only_eur: float = 0.0
    starts: int = 0
    writes: int = 0
    compressor_h: float = 0.0
    hours: float = 0.0
    # Hours whose electricity is known
    electric_h: float = 0.0
    outside: list[float] = field(default_factory=list)

    def add(self, other: "Totals") -> None:
        for name in ("heat_wh", "electric_wh", "heat_known_wh", "electric_known_wh"):
            mine = getattr(self, name)
            for key, value in getattr(other, name).items():
                mine[key] += value
        for name in ("pv_wh", "battery_wh", "battery_solar_wh", "grid_wh", "paid_eur", "cost_eur", "grid_only_eur",
                     "compressor_h", "hours", "electric_h"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.starts += other.starts
        self.writes += other.writes
        self.outside.extend(other.outside)

    def as_dict(self) -> dict[str, Any]:
        """For the API: energies in Wh (rounded), the coefficients of performance, the solar share."""
        heat = sum(self.heat_wh.values())
        electric = sum(self.electric_wh.values())
        known, known_electric = sum(self.heat_known_wh.values()), sum(self.electric_known_wh.values())

        def ratio(heat_wh: float, electric_wh: float) -> float | None:
            return round(heat_wh / electric_wh, 2) if electric_wh > 0 and heat_wh > 0 else None

        cop = {key: ratio(self.heat_known_wh.get(key, 0.0), self.electric_known_wh.get(key, 0.0)) for key in ("heating", "hot_water")}
        own = self.pv_wh + self.battery_solar_wh
        return {
            "heat_wh": round(heat), "electric_wh": round(electric) if self.electric_h else None,
            "heat_by_activity": {key: round(value) for key, value in self.heat_wh.items() if abs(value) >= 1},
            "electric_by_activity": {key: round(value) for key, value in self.electric_wh.items() if value >= 1},
            "cop": ratio(known, known_electric), "cop_by_activity": cop,
            "pv_wh": round(self.pv_wh), "battery_wh": round(self.battery_wh), "grid_wh": round(self.grid_wh),
            "solar_share": round(own / electric, 4) if electric > 0 else None,
            "paid_eur": round(self.paid_eur, 4), "cost_eur": round(self.cost_eur, 4),
            "saved_eur": round(self.grid_only_eur - self.paid_eur, 4),
            "starts": self.starts, "writes": self.writes,
            "compressor_h": round(self.compressor_h, 2), "hours": round(self.hours, 2),
            "electric_share": round(self.electric_h / self.hours, 4) if self.hours else None,
            "outside_c": round(sum(self.outside) / len(self.outside), 1) if self.outside else None,
        }


def _activity(row: dict[str, Any]) -> str:
    activity = row.get("activity")
    return activity if activity in ACTIVITIES else OTHER


def _slot_start(at: datetime) -> datetime:
    return at.replace(minute=at.minute - at.minute % 15, second=0, microsecond=0)


def heating_days(
    rows: list[dict[str, Any]], slots: list[dict[str, Any]], tz: tzinfo, feed_in: float,
) -> dict[date, Totals]:
    """Per local day the sums of the heat pump's rows (oldest first) and its share of the recorded slots.

    feed_in: € per kWh that own energy would have earned.
    """
    days: dict[date, Totals] = defaultdict(Totals)
    # Electricity of the heat pump per slot (Wh) and the day it belongs to
    per_slot: dict[datetime, float] = defaultdict(float)
    for row in rows:
        start = datetime.fromisoformat(row["start"]).astimezone(UTC)
        day = days[start.astimezone(tz).date()]
        activity = _activity(row)
        day.hours += ROW_HOURS
        if (outside := row.get("outside_c")) is not None:
            day.outside.append(outside)
        if (compressor := row.get("compressor")) is not None:
            day.compressor_h += compressor * ROW_HOURS
        heat = row.get("heat_w")
        if heat is not None:
            day.heat_wh[activity] += heat * ROW_HOURS
        electric = row.get("electric_w")
        if electric is not None:
            electric = max(electric, 0.0)
            day.electric_wh[activity] += electric * ROW_HOURS
            day.electric_h += ROW_HOURS
            if heat is not None:
                day.heat_known_wh[activity] += heat * ROW_HOURS
                day.electric_known_wh[activity] += electric * ROW_HOURS
            per_slot[_slot_start(start)] += electric * ROW_HOURS
        for event in row.get("events") or []:
            if event.get("kind") == "start":
                day.starts += 1
            elif event.get("kind") == "write" and not event.get("shadow"):
                day.writes += 1
    if per_slot:
        _origin(days, per_slot, slots, tz, feed_in)
    return days


def _origin(days: dict[date, Totals], per_slot: dict[datetime, float], slots: list[dict[str, Any]], tz: tzinfo, feed_in: float) -> None:
    """Split the heat pump's electricity of each slot into PV, home battery and grid, with its price."""
    content = BatteryContent()
    for slot in slots:
        start = datetime.fromisoformat(slot["start"]).astimezone(UTC)
        price = slot.get("planned_price")
        battery_solar = content.solar
        battery_price = content.grid_price if content.grid_price is not None else price
        content.step(slot)
        energy = per_slot.get(start)
        if not energy:
            continue
        consumers = dict(slot.get("actual_consumers") or {}) | {HEAT_PUMP: energy / SLOT_HOURS}
        pv_wh, battery_wh, grid_wh = split_slot(slot | {"actual_consumers": consumers}).get(HEAT_PUMP, (0.0, 0.0, energy))
        day = days[start.astimezone(tz).date()]
        day.pv_wh += pv_wh
        day.battery_wh += battery_wh
        day.battery_solar_wh += battery_wh * battery_solar
        day.grid_wh += grid_wh
        paid = 0.0
        if battery_price is not None:
            paid += battery_wh * (1 - battery_solar) / 1000 * battery_price
        if price is not None:
            paid += grid_wh / 1000 * price
            day.grid_only_eur += energy / 1000 * price
        day.paid_eur += paid
        day.cost_eur += paid + (pv_wh + battery_wh * battery_solar) / 1000 * feed_in
    # Slots without a recording: all from the grid, price unknown
    recorded = {datetime.fromisoformat(s["start"]).astimezone(UTC) for s in slots}
    for start, energy in per_slot.items():
        if start not in recorded:
            days[start.astimezone(tz).date()].grid_wh += energy


def statistics(days: dict[date, Totals], since: date | None, until: date | None) -> dict[str, Any]:
    """Days and months of the period (newest first) and its totals."""
    chosen = {d: t for d, t in days.items() if (since is None or d >= since) and (until is None or d < until)}
    months: dict[str, Totals] = defaultdict(Totals)
    total = Totals()
    for day in sorted(chosen):
        months[day.strftime("%Y-%m")].add(chosen[day])
        total.add(chosen[day])
    return {
        "days": [{"day": d.isoformat(), **chosen[d].as_dict()} for d in sorted(chosen, reverse=True)],
        "months": [{"month": m, **months[m].as_dict()} for m in sorted(months, reverse=True)],
        "total": total.as_dict(),
        "first": min(chosen).isoformat() if chosen else None,
    }
