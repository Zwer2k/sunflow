"""Which vehicle is connected to a wallbox.

Tried in this order, each switchable per wallbox: the RFID card scanned at the
charger, the choice in the control tab, a sensor of the car's own integration
("plugged in" / "at home"), and the only vehicle assigned to the wallbox. A card
that belongs to no assigned vehicle means a foreign car: it stays unknown, and the
wallbox regulates itself.
"""

from dataclasses import dataclass
import re
from typing import Any

from sunflow.config.models import ChargingCard, DeviceConfig, SunflowConfig, Vehicle
from sunflow.devices.vehicle_values import PRESENT_STATES, is_plugged
from sunflow.i18n import N_, t
from sunflow.planning.vehicle_soc import estimator

# States of a car's sensor that mean it is plugged in or at home
PLUGGED = set(PRESENT_STATES)
# go-e transaction options: "card_0" is card 1
CARD_OPTION = re.compile(r"^card_(\d+)$")

METHODS = {
    "card": N_("Karte"),
    "manual": N_("Auswahl"),
    "sensor": N_("Sensor des Fahrzeugs"),
    "single": N_("einziges Fahrzeug"),
    "expected": N_("unterwegs, erwartet"),
}


# Chosen by hand: none of the assigned cars (a guest's), the wallbox regulates itself until it is unplugged
OTHER_CAR = "other"


@dataclass(frozen=True, kw_only=True)
class Recognized:
    """The vehicle at a wallbox and how it was recognized; vehicle None when unknown."""

    vehicle: Vehicle | None
    method: str | None
    reason: str | None = None
    # The scanned card (method "card"): its settings apply instead of the vehicle's
    card: ChargingCard | None = None


def scanned_card(transaction: str | None) -> int | None:
    """Card number (1..) of the running transaction, None without a card."""
    if transaction and (match := CARD_OPTION.match(transaction)):
        return int(match[1]) + 1
    return None


def recognize(
    config: SunflowConfig, wallbox: DeviceConfig, roles: dict[str, Any], states: dict[str, dict[str, Any]]
) -> Recognized:
    """The vehicle connected to the wallbox, from its roles (transaction) and the cars' sensors."""
    assigned = config.vehicles_at(wallbox.id)
    detection = config.detection_of(wallbox.id)
    transaction = roles["transaction"].raw_state if "transaction" in roles else None
    if detection.card and (number := scanned_card(transaction)) is not None:
        found = config.charging_card(wallbox.id, number)
        vehicle = next((v for v in assigned if found and v.id == found[0].vehicle_id), None)
        if vehicle is None or found is None:
            return Recognized(vehicle=None, method=None, reason=t("Karte {card} gehört zu keinem Fahrzeug dieser Wallbox", card=number))
        return Recognized(vehicle=vehicle, method="card", card=found[1])
    if detection.manual and (chosen := config.selected_vehicles.get(wallbox.id)):
        if chosen == OTHER_CAR:
            return Recognized(vehicle=None, method="manual", reason=t("Anderes Auto gewählt"))
        if (vehicle := next((v for v in assigned if v.id == chosen), None)) is not None:
            return Recognized(vehicle=vehicle, method="manual")
    if detection.sensor:
        plugged = [v for v in assigned if is_plugged(v, states)]
        if len(plugged) == 1:
            return Recognized(vehicle=plugged[0], method="sensor")
    if detection.single and len(assigned) == 1:
        return Recognized(vehicle=assigned[0], method="single")
    return Recognized(vehicle=None, method=None, reason=t("Fahrzeug nicht erkannt"))


# Volts per phase
PHASE_VOLTS = 230.0


def vehicle_max_current(vehicle: Vehicle | None, phases: int) -> int | None:
    """Whole amperes the car takes at most on these phases, None without a limit."""
    limit = (vehicle.max_power_1p_w if phases == 1 else vehicle.max_power_3p_w) if vehicle else None
    # 11 kW on three phases are the usual 16 A (15.9)
    return round(limit / (PHASE_VOLTS * phases)) if limit else None


def car_phases(vehicle: Vehicle) -> int | None:
    """Phases the car charges on: as entered, else as measured; None while unknown."""
    return vehicle.phases or estimator.phases(vehicle)


def vehicle_current_limits(params: dict[str, Any], vehicle: Vehicle) -> dict[str, Any]:
    """Current limits and phases of wallbox and car together: the larger minimum, the smaller maximum, the fewer phases."""
    phases = min(int(params.get("phases") or 3), car_phases(vehicle) or 3)
    low = max(params.get("min_current_a") or 6, vehicle.min_current_a or 0)
    high = params.get("max_current_a") or 16
    if (car_max := vehicle_max_current(vehicle, phases)) is not None:
        high = min(high, car_max)
    # A car needing more than the wallbox gives charges with what there is
    return params | {"phases": phases, "min_current_a": min(low, high), "max_current_a": max(high, min(low, high))}


def vehicle_max_power(vehicle: Vehicle) -> float | None:
    """Most the car takes on any phases, None without a limit."""
    limits = [w for w in (vehicle.max_power_1p_w, vehicle.max_power_3p_w) if w]
    return max(limits) if limits else None


def car_limit(vehicle: Vehicle, states: dict[str, dict[str, Any]]) -> float | None:
    """The charge limit set in the car (%), None while unknown."""
    try:
        limit = float(states.get(vehicle.charge_limit_entity or "", {}).get("state"))
    except TypeError, ValueError:
        return None
    return limit if 0 < limit <= 100 else None


def syncs_limit(vehicle: Vehicle) -> bool:
    """Sunflow writes the planned target into the car instead of keeping to the car's limit."""
    return vehicle.commands and vehicle.sync_charge_limit and vehicle.profile is not None


def soc_of(vehicle: Vehicle, states: dict[str, dict[str, Any]]) -> float | None:
    """The vehicle's state of charge in %, between its reports estimated from what was charged; None while unknown."""
    return estimator.soc(vehicle, states)[0]


def vehicle_at(
    config: SunflowConfig, wallbox: DeviceConfig, roles: dict[str, Any], states: dict[str, dict[str, Any]]
) -> tuple[Recognized, float | None]:
    """The vehicle recognized at a wallbox with assigned vehicles, and its SoC from the car's own sensor."""
    if not config.vehicles_at(wallbox.id):
        return Recognized(vehicle=None, method=None), None
    recognized = recognize(config, wallbox, roles, states)
    return recognized, soc_of(recognized.vehicle, states) if recognized.vehicle else None


def unplugged_choices(config: SunflowConfig, connected: dict[str, bool]) -> list[str]:
    """Wallboxes whose manual vehicle choice ends because the car was unplugged."""
    return [wallbox_id for wallbox_id in config.selected_vehicles if connected.get(wallbox_id) is False]
