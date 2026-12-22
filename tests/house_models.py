"""A house model for tests of the planning and the API, without learning one."""

from datetime import UTC, datetime
from typing import Any

from sunflow.heat_pump.curve import Curve
from sunflow.heat_pump.house import HouseModel, Params, Transfer

NOW = datetime(2026, 11, 24, 12, tzinfo=UTC)


def house_model(
    u: float = 0.5, c: float = 25.0, g: float = 1.25, kf: float = 1.0, *, test_rms_k: float | None = 0.05,
    stay_rms_k: float | None = 0.3, implausible: tuple[str, ...] = (), **changes: Any,
) -> HouseModel:
    """τ 50 h, 25 kWh/K, a little gain; usable by default. The hold curve is the straight line of u and g."""
    curve = Curve(
        slope=u / kf, shift_k=-g / kf, start_slope=0.5, start_shift_k=0.0, start_source="user", hours=200.0,
        learned_share=0.9, computed_at=NOW, inertia_h=c / kf, share=0.8,
    )
    values: dict[str, Any] = {
        "params": Params.of(curve, kf), "transfer": Transfer(kf=kf, spread=0.01, r2=0.9, hours=100.0),
        "test_rms_k": test_rms_k, "stay_rms_k": stay_rms_k, "computed_at": NOW, "room_c": 21.0, "outside_c": 2.0,
        "share": 0.8, "outside_min_c": -3.0, "outside_max_c": 8.0, "implausible": list(implausible),
    }
    return HouseModel(**(values | changes))
