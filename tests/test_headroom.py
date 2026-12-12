"""Tests for the room kept free for a sunnier day than planned."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sunflow.planning.optimizer import BatterySpec, Plan, Settings, SlotInput, optimize
from sunflow.planning.plan import (
    headroom_share,
    hold_cost,
    pv_headrooms,
    storage_buffers,
)
from sunflow.planning.pv_spread import PvSpread

START = datetime(2026, 11, 7, 22, 0, tzinfo=UTC)
SLOT = timedelta(minutes=15)
NIGHT = range(4, 24)  # 23:00 to 04:00, cheap
NEXT_NIGHT = range(100, 120)
SUN = range(40, 56)  # 08:00 to 12:00
BATTERY = BatterySpec(capacity_wh=10000, soc_wh=7000, min_soc_wh=1000, max_charge_w=5000, max_discharge_w=5000)


def _slots(pv: float = 2000.0) -> list[SlotInput]:
    """A cheap night, then four sunny hours whose planned surplus nearly fills the battery."""
    return [
        SlotInput(
            start=START + t * SLOT, pv_w=pv if t in SUN else 0.0, load_w=400.0,
            price=0.226 if t in NIGHT or t in NEXT_NIGHT else 0.326, feed_in=0.08,
        )
        for t in range(128)
    ]


def _band(high: float) -> list[tuple[float | None, float | None]]:
    return [(None, high if t in SUN else 0.0) for t in range(128)]


@pytest.mark.parametrize(
    ("high", "share", "room"),
    [
        # 4 h with 2 kW more surplus up to the optimistic forecast, 30 % of it kept free
        pytest.param(4000.0, 0.3, 0.3 * 4 * 2000, id="share-of-the-upside"),
        pytest.param(2000.0, 0.3, None, id="no-upside"),
        pytest.param(4000.0, 0.0, None, id="no-share"),
    ],
)
def test_room_for_the_optimistic_forecast(high: float, share: float, room: float | None) -> None:
    """At the end of the sunny period the battery should leave room for part of the extra PV."""
    headrooms = pv_headrooms(_slots(), _band(high), share, 9800.0)

    assert [h.wh for h in headrooms] == ([pytest.approx(room)] if room else [])
    assert all(h.slot == SUN[-1] and h.max_wh == pytest.approx(9800.0 - h.wh) for h in headrooms)
    # PV above the plan would replace a kWh at the cheapest price after it, less the feed-in
    assert all(h.penalty == pytest.approx(0.226 - 0.08) for h in headrooms)


def _night_import(plan: Plan) -> float:
    return sum(plan.slots[t].import_w for t in NIGHT)


def test_battery_covers_the_night_instead_of_holding_for_the_sun() -> None:
    """With room to keep for a sunnier day, the battery covers the cheap night instead of holding."""
    slots = _slots()
    plain = optimize(slots, BATTERY, Settings(wear_ct_per_kwh=0.0))
    headroom = pv_headrooms(slots, _band(4000.0), 0.3, 9800.0)
    roomy = optimize(slots, BATTERY, Settings(wear_ct_per_kwh=0.0, headroom=tuple((h.slot, h.max_wh, h.penalty) for h in headroom)))

    assert _night_import(roomy) < _night_import(plain)
    assert roomy.slots[SUN[-1]].soc_wh < plain.slots[SUN[-1]].soc_wh


@pytest.mark.parametrize(
    ("strategy", "share"),
    [
        pytest.param("balanced", 0.3, id="balanced: as PV risk"),
        pytest.param("pv_absorption", 0.7, id="absorb PV"),
        pytest.param("storage", 0.7, id="battery use"),
    ],
)
def test_headroom_share(strategy: str, share: float) -> None:
    """"Battery use" keeps as much room for a sunnier day as "Absorb PV"."""
    assert headroom_share(strategy, 0.3) == share


def test_battery_use_leaves_room_for_the_sun() -> None:
    """As on a site on Nov 7: a big buffer for the evening, a cheap night and a sunny morning.

    With only 30 % of the upside as room the night charge fills the battery up to where the planned
    PV just tops it off, so more sun than planned is lost; with 70 % less is charged at night.
    """
    big = BatterySpec(capacity_wh=20000, soc_wh=2600, min_soc_wh=6000, max_charge_w=5000, max_discharge_w=5000)
    slots = _slots(2000.0)
    # 7 kWh above the floor before the next cheap night, worth less than what spilling PV costs
    settings = Settings(wear_ct_per_kwh=0.0, buffer=((NEXT_NIGHT[0] - 1, 7000.0, 0.045),))

    def plan(share: float) -> Plan:
        rooms = pv_headrooms(slots, _band(5000.0), share, 19600.0)
        return optimize(slots, big, replace(settings, headroom=tuple((h.slot, h.max_wh, h.penalty) for h in rooms)))

    narrow, wide = plan(0.3), plan(headroom_share("storage", 0.3))
    # W per quarter hour: 2 kWh less from the grid at night
    assert _night_import(wide) / 4 < _night_import(narrow) / 4 - 2000
    assert wide.slots[SUN[-1]].soc_wh < narrow.slots[SUN[-1]].soc_wh


SPREAD = PvSpread(ratios=sorted([0.7, 0.75, 0.8, 0.85, 0.9, 0.9, 0.95, 1.0, 1.0, 1.05, 1.1, 1.2, 1.4, 1.8]))


SPILL = 0.226 - 0.08


@pytest.mark.parametrize(
    ("hold", "room"),
    [
        # Keeping room costs nothing: room for the sunniest day seen (4 h, 2 kW planned surplus, +80 %)
        pytest.param(0.0, 4 * 2000 * 0.8, id="free-room"),
        # Empty room costs much less than spilled PV: room for a day sunnier than 88 % of them
        pytest.param(0.02, 4 * 2000 * (SPREAD.quantile(SPILL / (SPILL + 0.02)) - 1), id="cheap-room"),
        # Both cost the same: the middle day is below the plan, no room
        pytest.param(SPILL, None, id="even-costs"),
    ],
)
def test_room_from_the_learned_spread(hold: float, room: float | None) -> None:
    """The room is the surplus of as sunny a day as the costs of spilling and of empty room call for."""
    headrooms = pv_headrooms(_slots(), _band(9999.0), 0.3, 9800.0, spread=SPREAD, hold=hold)

    assert [h.wh for h in headrooms] == ([pytest.approx(room)] if room else [])


def test_no_room_where_the_plan_is_mostly_too_high() -> None:
    """Learned days mostly below the plan: Solcast's wide upside does not count."""
    below = PvSpread(ratios=[0.6 + 0.02 * i for i in range(14)])

    assert pv_headrooms(_slots(), _band(5000.0), 0.7, 9800.0, spread=below, hold=0.05) == []


def test_measured_slots_have_no_upside() -> None:
    """Today's PV already measured leaves no room to keep for it."""
    measured = [1.0] * 128

    assert pv_headrooms(_slots(), _band(9999.0), 0.3, 9800.0, spread=SPREAD, hold=0.0, measured=measured) == []


def test_learned_spread_charges_less_at_night() -> None:
    """As on a site on Dec 3: Solcast's p10 at half the plan made the battery hold a big buffer.

    The measured days mostly came to 70 % of the plan or more: a smaller buffer, so the cheap
    night charges less and a sunnier day than planned still fits in.
    """
    big = BatterySpec(capacity_wh=20000, soc_wh=10000, min_soc_wh=6000, max_charge_w=5000, max_discharge_w=5000)
    slots = [replace(slot, pv_low_w=slot.pv_w / 2) for slot in _slots(2000.0)]

    def plan(spread: PvSpread | None) -> Plan:
        buffers = storage_buffers(slots, 1.64, 0.15, 0.84, 0.5, 7000, 0.10, spread.quantile(0.1) if spread else None)
        rooms = pv_headrooms(slots, _band(3000.0), 0.7, 19600.0, spread=spread, hold=hold_cost(slots, 0.84, 0.10))
        settings = Settings(
            wear_ct_per_kwh=0.0,
            buffer=tuple((b.slot, b.wh, b.penalty) for b in buffers),
            headroom=tuple((h.slot, h.max_wh, h.penalty) for h in rooms),
        )
        return optimize(slots, big, settings)

    solcast, learned = plan(None), plan(SPREAD)

    assert _night_import(learned) < _night_import(solcast)
    assert learned.slots[SUN[-1]].soc_wh < solcast.slots[SUN[-1]].soc_wh


@pytest.mark.parametrize(
    ("wear", "hold"),
    [
        pytest.param(0.0, 0.5 * (0.326 - 0.226 / 0.81), id="no-wear"),
        pytest.param(0.03, 0.5 * (0.326 - 0.226 / 0.81 - 0.03), id="small-wear"),
        pytest.param(0.0617, 0.0, id="night-saves-nothing"),
    ],
)
def test_hold_cost_after_wear(wear: float, hold: float) -> None:
    """An empty kWh costs what night charging saves after losses and wear, never less than nothing."""
    assert hold_cost(_slots(), 0.81, 0.0, wear) == pytest.approx(hold)


def test_room_for_the_sunniest_day_when_night_charging_saves_nothing() -> None:
    """As on Dec 12: 22.6 / 32.6 ct with 6.2 ct wear, the night only charged for the grid signal.

    An empty kWh then costs nothing, so the room is the one for the sunniest learned day.
    """
    spread = PvSpread(ratios=[0.6, 0.8, 1.0, 1.2, 1.5, 2.0])
    slots = _slots(2000.0)

    with_wear = pv_headrooms(slots, _band(3000.0), 0.0, 19600.0, spread=spread, hold=hold_cost(slots, 0.81, 0.0, 0.0617))
    without = pv_headrooms(slots, _band(3000.0), 0.0, 19600.0, spread=spread, hold=hold_cost(slots, 0.81, 0.0))

    assert with_wear[0].wh == pytest.approx(len(SUN) * 0.25 * 2000.0)
    assert with_wear[0].wh > without[0].wh
