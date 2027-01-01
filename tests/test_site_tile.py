"""What a device's tile shows in the balance check: its PV, else the power it measures."""

from typing import Any

import pytest

from js import js, needs_node

pytestmark = needs_node


def _role(role: str, value: float | None, entity_id: str | None = "sensor.x") -> dict[str, Any]:
    return {"role": role, "value": value, "entity_id": entity_id}


@pytest.mark.parametrize(
    ("capabilities", "roles", "expected"),
    [
        pytest.param(["pv", "grid_meter"], [_role("grid_power", 300)], {"value": 1500, "label": "PV-Leistung"}, id="inverter"),
        pytest.param(["grid_meter"], [_role("grid_power", -663)], {"value": 663, "label": "Einspeisung"}, id="meter-exporting"),
        pytest.param(["grid_meter"], [_role("grid_power", 38)], {"value": 38, "label": "Netzbezug"}, id="meter-importing"),
        pytest.param(["loadpoint"], [_role("charge_power", 0)], {"value": 0, "label": "Ladeleistung"}, id="wallbox"),
        pytest.param(["appliance"], [_role("power", None)], {"value": None, "label": "kein Messwert"}, id="unavailable"),
        pytest.param(["load"], [_role("power", None, None)], {"value": None, "label": "misst keine Leistung"}, id="without-sensor"),
    ],
)
def test_tile_power(capabilities: list[str], roles: list[dict[str, Any]], expected: dict[str, Any]) -> None:
    """Only a plant shows PV power; the direction of the others is in words."""
    device = {"capabilities": capabilities, "roles": roles, "pv_output": 1500}

    assert js("return siteTile.tilePower(device)", device=device) == expected
