"""Tests for explaining why the plan charges from the grid."""

from datetime import UTC, datetime, timedelta

import pytest
from sunflow.planning.explain import charge_reasons, grid_charge_w
from sunflow.planning.optimizer import PlanSlot

START = datetime(2026, 12, 2, 23, 0, tzinfo=UTC)
SLOT = timedelta(minutes=15)
# Four cheap slots charging 2 kW from the grid, eight expensive ones covering the house, cheap again
CHEAP = [True] * 4 + [False] * 8 + [True] * 4


def _slot(t: int, charge: float = 0.0, discharge: float = 0.0, pv: float = 0.0, load: float = 400.0, soc: float = 0.0) -> PlanSlot:
    return PlanSlot(
        start=START + t * SLOT, end=START + (t + 1) * SLOT, pv_w=pv, load_w=load,
        price=0.226 if CHEAP[t] else 0.326, feed_in=0.08,
        charge_w=charge, discharge_w=discharge,
        import_w=max(load + charge - pv - discharge, 0.0), export_w=max(pv + discharge - load - charge, 0.0),
        soc_wh=soc, action="auto", action_power_w=None,
    )  # fmt: skip


def _night(charge_w: float = 2000.0, top: float = 0.0) -> list[PlanSlot]:
    """2 kWh charged at night, the house covered from the battery by day, top: PV charge by day."""
    slots, soc = [], 3000.0
    for t in range(16):
        charge = charge_w if t < 4 else top if 4 <= t < 8 else 0.0
        discharge = 400.0 if 8 <= t < 12 else 0.0
        pv = top if 4 <= t < 8 else 0.0
        soc += (charge - discharge) * 0.25
        slots.append(_slot(t, charge=charge, discharge=discharge, pv=pv + (400.0 if 4 <= t < 8 else 0.0), soc=soc))
    return slots


def _reasons(slots: list[PlanSlot], **kwargs: object) -> list:
    options = {"buffers": {11: 500.0}, "headrooms": [], "floor_wh": 2000.0, "capacity_wh": 10000.0, "max_charge_w": 5000.0, "round_trip": 0.81, "wear": 0.0617}
    return charge_reasons(slots, CHEAP, **(options | kwargs))  # type: ignore[arg-type]


def test_a_night_charge_and_the_day_it_is_for() -> None:
    """What was charged, at what price, and what the battery covers until the next cheap period."""
    [reason] = _reasons(_night())

    assert (reason.start, reason.end) == (START, START + 4 * SLOT)
    assert reason.grid_wh == pytest.approx(2000.0)
    assert reason.price == pytest.approx(0.226)
    assert (reason.soc_before_wh, reason.soc_after_wh) == (pytest.approx(3000.0), pytest.approx(5000.0))
    assert reason.until == START + 12 * SLOT
    assert reason.dear_price == pytest.approx(0.326)
    # Four slots at 400 W from the battery, nothing from PV
    assert (reason.house_wh, reason.pv_charge_wh, reason.import_wh) == (pytest.approx(400.0), 0.0, 0.0)
    assert (reason.end_wh, reason.floor_wh, reason.buffer_wh) == (pytest.approx(4600.0), 2000.0, 500.0)
    assert reason.limited_by is None


@pytest.mark.parametrize(
    ("slots", "options", "limit"),
    [
        pytest.param(_night(5000.0), {}, "power", id="charging-at-full-power"),
        pytest.param(_night(), {"capacity_wh": 5000.0}, "full", id="battery-full"),
        # The room for more sun at the end of the sunny slots is reached
        pytest.param(_night(top=1000.0), {"headrooms": [(7, 6000.0)]}, "headroom", id="room-for-the-sun"),
    ],
)
def test_what_keeps_the_charge_from_being_larger(slots: list[PlanSlot], options: dict[str, object], limit: str) -> None:
    """Named where a limit is reached; otherwise the costs decided."""
    [reason] = _reasons(slots, **options)

    assert reason.limited_by == limit


def test_pv_charge_is_no_grid_charge() -> None:
    """Charging from a PV surplus is no reason to explain."""
    slots = [_slot(t, charge=1000.0, pv=1400.0, soc=3000.0 + t * 250) for t in range(16)]

    assert [grid_charge_w(slot) for slot in slots[:2]] == [0.0, 0.0]
    assert _reasons(slots) == []


def test_short_pauses_belong_to_one_charge() -> None:
    """A slot without charge between two charging ones does not split the charge."""
    slots = _night()
    slots[1] = _slot(1, soc=slots[0].soc_wh)

    assert len(_reasons(slots)) == 1
