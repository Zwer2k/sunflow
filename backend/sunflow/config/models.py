"""The configuration: devices, tariff, forecast planes, planning and control settings."""

from datetime import UTC, date, datetime, time
from itertools import count
from typing import Annotated, Literal
from urllib.parse import urlsplit
import uuid

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationInfo,
    field_validator,
    model_validator,
)

from sunflow.heat_pump.defaults import (
    CURVE_POINT_RANGE_K,
    CURVE_SHIFT_RANGE_K,
    CURVE_SLOPE_LIMIT,
    DEADBAND_USER_MAX_K,
    FAST_MAX_H,
    FAST_MAX_H_RANGE,
    FAST_SETTLE_K,
    FAST_SETTLE_K_RANGE,
    FAST_SETTLE_MIN,
    FAST_SETTLE_MIN_RANGE,
    FAST_START_K,
    FAST_START_K_RANGE,
    FAST_START_MIN,
    FAST_START_MIN_RANGE,
    FLOW_LIMIT_HIGH_C,
    FLOW_LIMIT_LOW_C,
    HEATING_SURFACE_DEFAULT,
    HEATING_SURFACES,
    ROOM_LOWER_DEFAULT_K,
    ROOM_MARGIN_MAX_K,
    ROOM_PREHEAT_DEFAULT_K,
    ROOM_SETPOINT_DEFAULT_C,
    ROOM_SETPOINT_MAX_C,
    ROOM_SETPOINT_MIN_C,
    ROOM_SETPOINT_RESOLUTION_C,
)
from sunflow.i18n import t

from .device_ref import DeviceRef
from .site import SiteScene

# Raised with every change that needs a migration step (see store.MIGRATIONS)
CONFIG_VERSION = 9


class RoleOverride(BaseModel):
    """User deviation from a profile role (advanced mode)."""

    entity_id: str | None = None
    unit: str | None = None
    sign: str | None = None


class FeedIn(BaseModel):
    """Feed-in remuneration of a PV plant."""

    model_config = ConfigDict(allow_inf_nan=False)

    model: Literal["eeg_fixed", "solar_peak", "direct"] = "eeg_fixed"
    # Fixed rate; with direct marketing what comes on top of the exchange price (market premium
    # minus the marketer's fee, may be negative)
    rate_ct_per_kwh: float | None = None


class MeasuredBy(BaseModel):
    """Another device that also measures this device's output (e.g. as PV ext)."""

    device_id: str
    role: str


class FlexSettings(BaseModel):
    """How a flexible consumer (EV, heater, switchable load) should be planned."""

    # Fields of other versions (e.g. the former season modes of heating rods) survive saving
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    strategy: Literal["cost", "pv_only", "fast"] = "cost"
    # Overrides the target from evcc (% for vehicles, °C for heaters)
    target: float | None = None
    # Highest target that may be chosen by hand (e.g. against scalding); None: the usual range
    target_max: float | None = Field(default=None, ge=0, le=100)
    # Daily time ("HH:MM") by which the need has to be met
    ready_by: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    uses_battery: bool = True
    # Price of the alternative heat source (district heating, gas) in ct per kWh of heat
    alternative_cost_ct: float | None = None
    # Hot water: heat the tank through to this temperature against legionella; None: off, only the user switches it on
    legionella_c: float | None = Field(default=None, ge=55, le=80)
    # At the latest this many days after it was last that hot
    legionella_days: int = Field(default=7, ge=1, le=30)


class AuxBatteryGuard(BaseModel):
    """Keeps the 12 V battery of a plugged-in car charged (some cars drain it while waiting).

    Below the voltage the wallbox charges with its smallest power for a while; the
    car's DC/DC converter recharges the 12 V battery meanwhile.
    """

    model_config = ConfigDict(allow_inf_nan=False)

    # Voltage of the 12 V battery from the car's integration; None: not watched
    voltage_entity: str | None = None
    min_voltage_v: float = Field(default=12.2, ge=10, le=14)
    charge_min: float = Field(default=5, ge=1, le=120)
    # Not again before this long after the last time (the car's sensor may update rarely)
    pause_min: float = Field(default=60, ge=5, le=1440)
    one_phase: bool = True
    # None: the wallbox's minimum current
    current_a: int | None = Field(default=None, ge=6, le=32)


class Vehicle(BaseModel):
    """A car as it is: battery and the sensors of its own integration.

    Where it charges, with which card and to what target is a charging profile.
    """

    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    name: str = Field(min_length=1)
    capacity_wh: float = Field(gt=0)
    charge_efficiency_pct: float = Field(default=90, ge=50, le=100)
    # State of charge in % from the car's integration (e.g. MQTT)
    soc_entity: str | None = None
    # "on"/"home"/"connected" while the car is plugged in or at home (optional)
    plugged_entity: str | None = None
    # Between the car's reports, add what the wallbox charged since (learned from the reports)
    estimate_soc: bool = True
    # Without a SoC sensor: follow the SoC from what is charged, what it usually uses and when it was full
    track_soc: bool = False
    # Most the car's charger takes on one and on three phases (e.g. Fiat 500e: 7.4 / 11 kW); None: no limit
    max_power_1p_w: float | None = Field(default=None, gt=0, le=50000)
    max_power_3p_w: float | None = Field(default=None, gt=0, le=50000)
    aux_battery: AuxBatteryGuard = Field(default_factory=AuxBatteryGuard)
    # From a car integration: its Home Assistant device and vehicle profile (profiles/vehicles/).
    # The profile finds the entities of the car's values; one chosen in entities wins. The fields
    # above (soc_entity, plugged_entity, aux_battery.voltage_entity) then follow from it.
    ha_device_id: str | None = None
    profile: str | None = None
    entities: dict[str, str] = Field(default_factory=dict)
    # States of the plugged entity meaning plugged in / not (from the profile); None: on, home, …
    plugged_on_states: list[str] | None = None
    plugged_off_states: list[str] | None = None
    # The car's own charge limit (from the profile): caps the plan, set by Sunflow only with sync_charge_limit
    charge_limit_entity: str | None = None
    # Below this the car charges at once, from the grid if need be; unknown SoC counts as empty
    min_soc_pct: float | None = Field(default=None, ge=0, le=100)
    # Phases of the car's on-board charger (plug-in hybrids often 1 or 2); None: those of the wallbox
    phases: int | None = Field(default=None, ge=1, le=3)
    # Smallest current the car charges with (some need more than the 6 A of the standard)
    min_current_a: float | None = Field(default=None, ge=6, le=32)
    # Commands to the car through its integration (cloud quota, wakes the car): off unless the owner allows them
    commands: bool = False
    # Write the planned target as the car's charge limit; else the car stays at its limit and Sunflow stops at the target
    sync_charge_limit: bool = False
    # Wake the car when it does not start charging although the wallbox gives power
    wake: bool = True
    # Wake it once after plugging in when its SoC is older than that (a car cloud that rarely reports)
    refresh_on_plug: bool = False
    # What a charging restart costs the car (kWh, e.g. heating its battery again in the cold):
    # the plan pauses charging only where that saves more
    restart_kwh: float = Field(default=2.0, ge=0, le=5)
    # Drawn while charging on top of the charge (electronics, battery heating): favours fewer
    # slots at more power over long charging at a few amps
    charge_overhead_w: float = Field(default=300.0, ge=0, le=2000)
    # Extra battery wear per kWh charged at full power (ct), rising with the power from none at 0
    fast_wear_ct: float = Field(default=0.5, ge=0, le=10)
    # Its trips: a calendar of Home Assistant, only events with this in their title (None: all of them)
    trip_calendar: str | None = Field(default=None, pattern=r"^calendar\.")
    trip_text: str | None = Field(default=None, max_length=100)
    # What it uses on the road, for the charge a trip needs
    consumption_kwh_100km: float = Field(default=20.0, ge=5, le=60)


class ChargingCard(BaseModel):
    """An RFID card of a vehicle at a wallbox, with how the car is charged when it is scanned."""

    model_config = ConfigDict(allow_inf_nan=False)

    # Number at this charger (1..10 at the go-e)
    number: int = Field(ge=1, le=10)
    # Shown instead of "Karte 3" (e.g. "Arbeit", "Urlaub")
    name: str | None = Field(default=None, max_length=40)
    # Target (%), ready by, strategy, battery use when this card is scanned
    flex: FlexSettings = Field(default_factory=FlexSettings)

    @field_validator("name")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class ChargingProfile(BaseModel):
    """A vehicle allowed at a wallbox: its cards there and how it is charged there."""

    model_config = ConfigDict(allow_inf_nan=False)

    vehicle_id: str
    wallbox_id: str
    # Its cards at this charger, each with its own settings
    cards: list[ChargingCard] = Field(default_factory=list)
    # Target (%), ready by, strategy, battery use when recognized without a card (sensor, choice, the only one)
    flex: FlexSettings = Field(default_factory=FlexSettings)

    def card(self, number: int | None) -> ChargingCard | None:
        """One of its cards by number."""
        return next((c for c in self.cards if c.number == number), None) if number is not None else None


class VehicleDetection(BaseModel):
    """How a wallbox recognizes the connected vehicle; tried in this order."""

    model_config = ConfigDict(allow_inf_nan=False)

    card: bool = True
    manual: bool = True
    sensor: bool = True
    single: bool = True
    # A card is required at the charger and the car was recognized surely without one
    # (sensor of the car, choice in the app): Sunflow may start the transaction
    authorize: bool = True


class Connection(BaseModel):
    """Address of a device Sunflow talks to itself (profile with a connection)."""

    model_config = ConfigDict(allow_inf_nan=False)

    host: str
    # None: the profile's default port
    port: int | None = Field(default=None, ge=1, le=65535)
    # None: the profile's default unit id
    unit_id: int | None = Field(default=None, ge=0, le=255)
    # The device behind a gateway, for profiles with a remote (e.g. an EEBUS wallbox's SKI)
    remote: str | None = Field(default=None, max_length=64, pattern=r"^[0-9a-fA-F]*$")


class Room(BaseModel):
    """A room temperature sensor and how much the room counts (e.g. by its area)."""

    # Fields of other versions (e.g. the former reference room) survive saving
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    entity_id: str
    weight: float = Field(default=1.0, gt=0, le=1000)


class ClimateSettings(BaseModel):
    """The climate entity "Haus": room setpoint and mode (design/heat_pump.md, 6).

    Mode off: Sunflow writes nothing to the heat pump, but goes on computing and showing.
    """

    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    setpoint_c: float = Field(default=ROOM_SETPOINT_DEFAULT_C, ge=ROOM_SETPOINT_MIN_C, le=ROOM_SETPOINT_MAX_C)
    mode: Literal["heat", "off"] = "heat"
    # Margin of the planning (6, 14): preheat up to setpoint + preheat_k, lower down to setpoint - lower_k
    preheat_k: float = Field(default=ROOM_PREHEAT_DEFAULT_K, ge=0.0, le=ROOM_MARGIN_MAX_K)
    lower_k: float = Field(default=ROOM_LOWER_DEFAULT_K, ge=0.0, le=ROOM_MARGIN_MAX_K)
    # House model in the planning (14.2): off, auto (when usable) or on (when plausible)
    plan_model: Literal["off", "auto", "on"] = "auto"

    @field_validator("plan_model", mode="before")
    @classmethod
    def _known_plan_model(cls, value: object) -> object:
        # Added without a migration: missing or unknown (older or newer version) counts as auto, without an error
        return value if value in ("off", "auto", "on") else "auto"

    @field_validator("setpoint_c", "preheat_k", "lower_k")
    @classmethod
    def _resolution(cls, value: float) -> float:
        # Stored to 0.1 K (automations may set any value in the range)
        return round(round(value / ROOM_SETPOINT_RESOLUTION_C) * ROOM_SETPOINT_RESOLUTION_C, 1)

    @field_validator("preheat_k", "lower_k", mode="before")
    @classmethod
    def _known_margin(cls, value: object, info: ValidationInfo) -> object:
        # Added without a migration: missing, no number or outside the range (older or newer version,
        # edited by hand) counts as the start value, without an error; the API checks its input itself
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and 0.0 <= value <= ROOM_MARGIN_MAX_K
        if ok:
            return value
        return ROOM_PREHEAT_DEFAULT_K if info.field_name == "preheat_k" else ROOM_LOWER_DEFAULT_K


# A setting outside its range or no number counts as its start value (no error on loading)
_FAST_FIELDS = {
    "start_k": (FAST_START_K, FAST_START_K_RANGE),
    "start_min": (FAST_START_MIN, FAST_START_MIN_RANGE),
    "settle_k": (FAST_SETTLE_K, FAST_SETTLE_K_RANGE),
    "settle_min": (FAST_SETTLE_MIN, FAST_SETTLE_MIN_RANGE),
    "max_h": (FAST_MAX_H, FAST_MAX_H_RANGE),
}


class FastChangeSettings(BaseModel):
    """Fast change of a room (design/heat_pump.md, 6: airing, cooking ...): starts with at least start_k
    within start_min, down or up; over when the room moved by at most settle_k over settle_min, at the latest
    after max_h. Meanwhile the room does not count for the room temperature and the correction waits."""

    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    start_k: float = Field(default=FAST_START_K, ge=FAST_START_K_RANGE[0], le=FAST_START_K_RANGE[1])
    start_min: int = Field(default=FAST_START_MIN, ge=FAST_START_MIN_RANGE[0], le=FAST_START_MIN_RANGE[1])
    settle_k: float = Field(default=FAST_SETTLE_K, ge=FAST_SETTLE_K_RANGE[0], le=FAST_SETTLE_K_RANGE[1])
    settle_min: int = Field(default=FAST_SETTLE_MIN, ge=FAST_SETTLE_MIN_RANGE[0], le=FAST_SETTLE_MIN_RANGE[1])
    max_h: float = Field(default=FAST_MAX_H, ge=FAST_MAX_H_RANGE[0], le=FAST_MAX_H_RANGE[1])


def _fast_change(value: object) -> object:
    """Broken fields (no number, outside the range, older or newer version) at their start values; the UI
    only offers values within the ranges."""
    if not isinstance(value, dict):
        return {}
    fixed = dict(value)
    for name, (default, (low, high)) in _FAST_FIELDS.items():
        if name in fixed:
            number = fixed[name]
            ok = isinstance(number, (int, float)) and not isinstance(number, bool) and low <= number <= high
            if name.endswith("_min") and ok and number != int(number):
                ok = False
            if not ok:
                fixed[name] = default
    return fixed


class PresenceSettings(BaseModel):
    """Who counts as being at home (design/heat_pump.md, 6.1; only recorded): Home Assistant's persons, and a
    count of guests Home Assistant does not know."""

    model_config = ConfigDict(extra="allow")

    # person.* entities that count; None: every person
    persons: list[str] | None = Field(default=None, max_length=50)
    # An entity whose state is the number of guests (e.g. a number helper); None: no guests counted
    guests_entity: str | None = None

    @field_validator("persons", mode="before")
    @classmethod
    def _persons(cls, value: object) -> object:
        # Anything but a list of person entities (edited by hand, newer version) keeps only the person entities
        if value is None or not isinstance(value, list):
            return None
        return [e for e in value if isinstance(e, str) and e.startswith("person.")]


class HouseSettings(BaseModel):
    """The rooms Sunflow learns the house from, and the room setpoint."""

    # Fields of other versions (e.g. the former comfort band) survive saving
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    rooms: list[Room] = Field(default_factory=list, max_length=30)
    # Heat into the house in W (e.g. a heat meter); without it the heat pump's heat counts
    heat_entity: str | None = None
    # Outside temperature of the house model and the heat pump recording: auto = the learning
    # source when set, else the heat pump's sensor; heat_pump_unit = the sensor of its outdoor unit
    outside_source: Literal["auto", "heat_pump", "heat_pump_unit", "learning_source"] = "auto"
    climate: ClimateSettings = Field(default_factory=ClimateSettings)
    # Type of the heating surfaces (design/heat_pump.md, 8, 9): start slope of the heating curve, integral time of the correction
    heating_surface: Literal["underfloor", "radiator", "mixed"] = HEATING_SURFACE_DEFAULT
    # Fast change of a room (airing, cooking ...): when a room does not count for a while (6)
    fast_change: FastChangeSettings = Field(default_factory=FastChangeSettings)
    # Persons and guests at home, recorded with the heat pump (6.1)
    presence: PresenceSettings = Field(default_factory=PresenceSettings)

    @field_validator("presence", mode="before")
    @classmethod
    def _presence(cls, value: object) -> object:
        # Missing or broken (older or newer version, edited by hand): every person, no guests, without an error
        return value if isinstance(value, dict) else {}

    @field_validator("fast_change", mode="before")
    @classmethod
    def _fast(cls, value: object) -> object:
        # Missing or broken (older or newer version, edited by hand): the start values, without an error
        return _fast_change(value) if value is not None else {}

    @field_validator("heating_surface", mode="before")
    @classmethod
    def _known_surface(cls, value: object) -> object:
        # A type of a newer version (or anything unreadable) counts as the default, without an error
        return value if value in HEATING_SURFACES else HEATING_SURFACE_DEFAULT


class ChargerSettings(BaseModel):
    """A load that charges a battery of its own (e-bike, tool batteries) and is only sometimes plugged in.

    Ready to charge from a "plugged in" entity, else from a short test charge after a trigger
    (e.g. the shed door locked). Power below a threshold while switched on means full or
    unplugged.
    """

    soc_entity: str | None = None
    capacity_wh: float | None = Field(default=None, gt=0, le=1_000_000)
    connected_entity: str | None = None
    # Energy of a charge without a SoC; replaced by the mean of the last charges once known
    energy_wh: float | None = Field(default=None, gt=0, le=1_000_000)
    done_below_w: float = Field(default=10.0, ge=0, le=100_000)
    # Without a SoC: a charge (and a test) counts only from this power; below it a full battery
    # left plugged in just tops up its self-discharge. None: done_below_w
    needs_above_w: float | None = Field(default=None, ge=0, le=100_000)
    done_after_min: int = Field(default=3, ge=1, le=120)
    trigger_entity: str | None = None
    # State of the trigger that starts a test (e.g. "locked"); None: any change
    trigger_state: str | None = None
    trigger_delay_min: int = Field(default=2, ge=0, le=240)
    test_seconds: int = Field(default=60, ge=20, le=600)


class CurvePoint(BaseModel):
    """A point of a heat pump's hold curve the user set (design/heat_pump.md, 8): at room − outside x_k the
    flow excess over the room (mean over time) excess_k holds the room. share: the share of the time the heat pump
    heated then, so the flow the user set stays when that share changes (None: set before it was kept)."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    at: AwareDatetime
    x_k: float = Field(gt=0, le=60)
    excess_k: float = Field(ge=CURVE_POINT_RANGE_K[0], le=CURVE_POINT_RANGE_K[1])
    share: float | None = Field(None, gt=0, le=1)


class DeviceConfig(BaseModel):
    """A device managed by Sunflow: what it is and how its entities are read.

    How it is planned, which other devices it belongs to and what its energy earns
    are kept in SunflowConfig, by device id.
    """

    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ha_device_id: str
    profile: str
    profile_version: int
    name: str
    parameters: dict[str, float] = Field(default_factory=dict)
    # Parameter values Sunflow learned from the measurements; a stored parameter wins
    learned: dict[str, float] = Field(default_factory=dict)
    role_overrides: dict[str, RoleOverride] = Field(default_factory=dict)
    test_passed_at: datetime | None = None
    # Loadpoints: a car or a heater; None: from the unit of its "SoC" (°C means heater).
    # Own consumers: "heater" when they heat a tank
    kind: Literal["vehicle", "heater"] | None = None
    # Consumers with fixed power steps: option of the select -> watts (0 for off)
    power_steps: dict[str, float] | None = None
    # Devices without an integration: ha_device_id is a pseudo id (direct_<id>)
    connection: Connection | None = None
    # Reload its Home Assistant integration after this many minutes without any value; None: never
    reload_after_min: int | None = Field(default=None, ge=10, le=240)
    # Own loads with a battery of their own; None: planned by their daily need
    charger: ChargerSettings | None = None
    # Consumers that are only measured: say when a run started costs least (washing machine, dryer …)
    start_hint: bool = False
    # ... and the button, script or switch in Home Assistant that starts it; used only for runs the user asks for
    start_entity: str | None = None
    # Batteries: short name for the live diagram (e.g. "Haus", "Balk."); None: the name's first word
    short_name: str | None = Field(default=None, max_length=8)
    # Heat pumps: range of the set value (Max T-Vorlauf) the user allows (design/heat_pump.md, 10); None:
    # the start limit of the heating surface type. Always narrowed to the range of the written entity.
    # flow_max_c is also the highest flow the screed may get.
    flow_min_c: float | None = Field(default=None, ge=FLOW_LIMIT_LOW_C, le=FLOW_LIMIT_HIGH_C)
    flow_max_c: float | None = Field(default=None, ge=FLOW_LIMIT_LOW_C, le=FLOW_LIMIT_HIGH_C)
    # Heat pumps: the deadband of writing the user sets (design/heat_pump.md, 12); None: the measured swing.
    # Never lowers the deadband below the swing.
    flow_deadband_k: float | None = Field(default=None, gt=0, le=DEADBAND_USER_MAX_K)
    # Heat pumps: Sunflow writes the set value and the room thermostat block to the heat pump for real
    # (design/heat_pump.md, 4); off: shadow operation. Switched on only by the user.
    flow_active: bool = False
    # Heat pumps: start values of the heating curve (design/heat_pump.md, 8): slope and shift the learning
    # pulls to, and where they came from (heat_pump: read once from the heat pump, user: set, learned: taken
    # over from the learned curve). None: not set yet - the heat pump's slope while it reports one (then
    # stored), else the heating surface type's; shift 0.
    curve_slope_start: float | None = None
    curve_shift_start: float | None = None
    curve_start_source: Literal["heat_pump", "user", "learned"] | None = None
    # Heat pumps: when learning the hold curve began (design/heat_pump.md, 8): what was recorded before does
    # not count. None: not begun yet - set with the first sample of the heat pump.
    curve_learn_since: datetime | None = None
    # Heat pumps: points of the hold curve the user set (design/heat_pump.md, 8), at most one per range of
    # room − outside; an entry that cannot be read is left out
    curve_points: list[CurvePoint] = Field(default_factory=list)

    @field_validator("flow_active", mode="before")
    @classmethod
    def _flow_active(cls, value: object) -> object:
        # Anything but a real true is off: writing to the heat pump needs the user's explicit switch
        return value is True

    @field_validator("curve_slope_start", mode="before")
    @classmethod
    def _curve_slope(cls, value: object) -> object:
        # Outside the allowed range or no number: not set, without an error
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= CURVE_SLOPE_LIMIT else None

    @field_validator("curve_shift_start", mode="before")
    @classmethod
    def _curve_shift(cls, value: object) -> object:
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= CURVE_SHIFT_RANGE_K
        return value if ok else None

    @field_validator("curve_learn_since", mode="before")
    @classmethod
    def _curve_since(cls, value: object) -> object:
        # Unreadable: not begun, learning then begins with the next sample
        try:
            since = value if isinstance(value, datetime) else datetime.fromisoformat(value) if isinstance(value, str) else None
        except ValueError:
            return None
        return since.replace(tzinfo=UTC) if since is not None and since.tzinfo is None else since

    @field_validator("curve_points", mode="before")
    @classmethod
    def _curve_points(cls, value: object) -> object:
        points = []
        for item in value if isinstance(value, list) else []:
            try:
                points.append(item if isinstance(item, CurvePoint) else CurvePoint.model_validate(item))
            except ValueError:
                continue
        return points

    @field_validator("curve_start_source", mode="before")
    @classmethod
    def _curve_source(cls, value: object) -> object:
        return value if value in ("heat_pump", "user", "learned") else None

    @field_validator("flow_deadband_k", mode="before")
    @classmethod
    def _flow_deadband(cls, value: object) -> object:
        # No number or outside the allowed range: not set (the measured swing), without an error
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= DEADBAND_USER_MAX_K
        return value if ok else None

    @field_validator("flow_min_c", "flow_max_c", mode="before")
    @classmethod
    def _flow_limit(cls, value: object) -> object:
        # A value that is no number or outside the allowed range counts as not set (the start limit), without
        # an error: a broken limit must not stop Sunflow from starting
        if isinstance(value, (int, float)) and not isinstance(value, bool) and FLOW_LIMIT_LOW_C <= value <= FLOW_LIMIT_HIGH_C:
            return value
        return None


# A time of day of a grid fee window, in quarter hours ("17:00", "20:15")
QUARTER_HOUR = r"^([01]\d|2[0-3]):(00|15|30|45)$"


class GridFeeWindow(BaseModel):
    """A daily time window in which the high or the low grid fee holds, in local time."""

    start: str = Field(pattern=QUARTER_HOUR)
    # Earlier than the start: past midnight; "00:00": until the end of the day
    end: str = Field(pattern=QUARTER_HOUR)
    level: Literal["high", "low"]
    # The quarters of the year in which it holds (the grid operator sets them per quarter)
    quarters: list[Literal[1, 2, 3, 4]] = Field(default_factory=lambda: [1, 2, 3, 4], min_length=1, max_length=4)

    @model_validator(mode="after")
    def _has_a_length(self) -> GridFeeWindow:
        if self.start == self.end:
            raise ValueError(t("Ein Zeitfenster braucht verschiedene Zeiten für Beginn und Ende."))
        return self

    def covers(self, day: date, clock: time) -> bool:
        """Whether it holds at a local time of a day."""
        if (day.month - 1) // 3 + 1 not in self.quarters:
            return False
        start, end = time.fromisoformat(self.start), time.fromisoformat(self.end)
        return start <= clock < end if start < end else clock >= start or clock < end


class GridFees(BaseModel):
    """Time-variable grid fees (Germany: section 14a EnWG, module 3) as on the grid operator's price sheet.

    The import price holds the standard grid fee; in the windows of the high and the low tariff the
    difference to it comes on top, with VAT.
    """

    model_config = ConfigDict(allow_inf_nan=False)

    standard_ct: float = Field(ge=0, le=100)
    high_ct: float = Field(ge=0, le=100)
    low_ct: float = Field(ge=0, le=100)
    # VAT on these prices; 0 when they are entered gross
    vat_pct: float = Field(default=19.0, ge=0, le=50)
    windows: list[GridFeeWindow] = Field(default_factory=list, max_length=16)
    # First day it holds; earlier days are priced without it (costs of the past)
    since: date | None = None

    @model_validator(mode="after")
    def _levels_in_order(self) -> GridFees:
        if not self.low_ct <= self.standard_ct <= self.high_ct:
            raise ValueError(t("Der Niedrigtarif darf nicht über dem Standardtarif liegen, der Hochtarif nicht darunter."))
        return self

    @model_validator(mode="after")
    def _windows_apart(self) -> GridFees:
        # A day of each quarter, quarter hour by quarter hour: at most one window may hold
        for month in (1, 4, 7, 10):
            day = date(2001, month, 1)
            for minutes in range(0, 24 * 60, 15):
                clock = time(minutes // 60, minutes % 60)
                if sum(window.covers(day, clock) for window in self.windows) > 1:
                    raise ValueError(t("Zwei Zeitfenster überschneiden sich um {time} Uhr.", time=clock.strftime("%H:%M")))
        return self

    def delta(self, day: date, clock: time) -> float:
        """What a kWh costs more (high tariff) or less (low tariff) than at the standard grid fee, in €/kWh as paid."""
        if self.since is not None and day < self.since:
            return 0.0
        for window in self.windows:
            if window.covers(day, clock):
                level = self.high_ct if window.level == "high" else self.low_ct
                return (level - self.standard_ct) * (1 + self.vat_pct / 100) / 100
        return 0.0


class TariffConfig(BaseModel):
    """Where the import price comes from: an entity, else a fixed price."""

    model_config = ConfigDict(allow_inf_nan=False)

    import_entity_id: str | None = None
    fixed_price_ct: float | None = None
    # Added to a pure exchange price (Nord Pool, EPEX market price): grid fee, levies, provider fee
    exchange_surcharge_ct: float | None = Field(default=None, ge=-50, le=100)
    exchange_vat_pct: float | None = Field(default=None, ge=0, le=50)
    # Net exchange price for the feed-in (direct marketing, solar peak law); without it the import
    # price when that is an exchange price
    exchange_entity_id: str | None = None
    # Bidding zone whose exchange price Sunflow may fetch from Energy-Charts when no entity gives
    # one; None: not allowed. Only the user sets it (PUT /config/tariff/energy-charts)
    energy_charts_zone: str | None = None
    # Sunflow may ask Open-Meteo for wind and sun over Germany to estimate prices not published yet.
    # Only the user sets it (PUT /config/tariff/price-weather)
    price_weather: bool = False
    # Time-variable grid fees on top of the import price; None: the price holds all of the grid fee
    grid_fees: GridFees | None = None


class ForecastPlane(BaseModel):
    """A PV forecast plane assigned to a plant (Sunflow device id)."""

    source: str
    ref: str
    name: str
    device_id: str | None = None
    # Set by the user; the detected name may be generic ("Solar production forecast")
    custom_name: str | None = None
    # Measured PV strings of this plane ("<device id>:<string>"), for learning per plane
    strings: list[str] = Field(default_factory=list)
    # Learning ignores older data, e.g. from before the modules were cleaned
    learn_since: datetime | None = None

    @property
    def key(self) -> str:
        """Stable id of the plane in stored data."""
        return f"{self.source}:{self.ref}"

    @property
    def display_name(self) -> str:
        """Return the user's name, else the detected one."""
        return self.custom_name or self.name


class LearningSources(BaseModel):
    """Optional measurements that make the learned models more precise; none is required."""

    # Measured in the shade; without it the weather entity's temperature is used
    outdoor_temperature: str | None = None
    outdoor_humidity: str | None = None
    # Illuminance (lx) or irradiance (W/m²): how bright it really was, cloud or shade
    irradiance: str | None = None
    precipitation: str | None = None
    # By forecast plane key: a temperature sensor on its modules
    module_temperature: dict[str, str] = Field(default_factory=dict)


class CalendarRule(BaseModel):
    """What the events of a calendar of Home Assistant say about their days."""

    entity_id: str = Field(pattern=r"^calendar\.")
    # day_off: like a weekend; home_office: someone at home all day; away: nobody at home;
    # workday: the calendar lists the working days, all others are off (integration Workday)
    meaning: Literal["day_off", "workday", "home_office", "away"] = "day_off"
    # Only events with this in their title; None: all of them
    text: str | None = Field(default=None, max_length=100)


class DayContextSettings(BaseModel):
    """What tells ordinary days from others, for the consumption forecast; nothing is required."""

    calendars: list[CalendarRule] = Field(default_factory=list, max_length=20)
    # person.* entities: with all of them away for a day, Sunflow plans with nobody at home; empty: not used
    persons: list[str] = Field(default_factory=list, max_length=50)


class WearCalculation(BaseModel):
    """Battery wear from purchase price and the manufacturer's cycle rating."""

    model_config = ConfigDict(allow_inf_nan=False)

    price_eur: float = Field(gt=0)
    cycles: float = Field(gt=0)
    capacity_kwh: float = Field(gt=0)
    # Depth of discharge the cycle rating refers to
    depth_of_discharge_pct: float = Field(default=90, gt=0, le=100)
    # Remaining capacity at the end of the rated cycles; the capacity fades towards it
    end_of_life_pct: float = Field(default=70, gt=0, le=100)

    def ct_per_kwh(self) -> float:
        """Price per kWh discharged over the battery's rated life."""
        average_capacity = self.capacity_kwh * (1 + self.end_of_life_pct / 100) / 2
        lifetime_kwh = self.cycles * average_capacity * self.depth_of_discharge_pct / 100
        return self.price_eur * 100 / lifetime_kwh


class BatteryScenario(BaseModel):
    """A battery one might buy, for the simulation over the measured history (never controlled)."""

    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=60)
    capacity_kwh: float = Field(gt=0, le=1000)
    usable_pct: float = Field(default=90, gt=0, le=100)
    max_charge_kw: float = Field(gt=0, le=1000)
    max_discharge_kw: float = Field(gt=0, le=1000)
    # Round trip at the battery's terminals and AC/DC conversion per direction
    efficiency_pct: float = Field(default=93, ge=40, le=100)
    inverter_efficiency_pct: float = Field(default=96.5, ge=80, le=100)
    # "add": next to the existing battery, "replace": instead of it
    mode: Literal["add", "replace"] = "add"
    price_eur: float | None = Field(default=None, ge=0)
    cycles: float = Field(default=6000, gt=0)
    # Wear per discharged kWh as given; without it derived from price and cycles
    wear_ct: float | None = Field(default=None, ge=0, le=100)
    # The price optimized run may charge from the grid
    grid_charge: bool = True
    # The battery of the device catalog these values were taken from
    ref: DeviceRef | None = None

    def wear_ct_per_kwh(self) -> float:
        """Price per discharged kWh over the rated cycles; 0 without a price."""
        if self.wear_ct is not None:
            return self.wear_ct
        if not self.price_eur:
            return 0.0
        return self.price_eur / (self.cycles * self.capacity_kwh * self.usable_pct / 100) * 100


class BatteryCost(BaseModel):
    """Wear of one battery: what a discharged kWh costs and whether planning counts it."""

    model_config = ConfigDict(allow_inf_nan=False)

    # Off: the plan treats the battery's cycles as free
    include: bool = True
    wear_ct_per_kwh: float = Field(default=3.0, ge=0, le=100)
    # When set, wear_ct_per_kwh is derived from it
    calculation: WearCalculation | None = None

    @model_validator(mode="after")
    def _derive_wear(self) -> "BatteryCost":
        if self.calculation is not None:
            self.wear_ct_per_kwh = round(self.calculation.ct_per_kwh(), 2)
        return self


class OptimizerConfig(BaseModel):
    """User settings for planning."""

    model_config = ConfigDict(allow_inf_nan=False)

    # Wear of batteries without their own entry in SunflowConfig.battery_costs
    wear_ct_per_kwh: float = 3.0
    # When set, wear_ct_per_kwh is derived from it
    wear_calculation: WearCalculation | None = None
    allow_grid_charge: bool = True
    strategy: Literal["balanced", "pv_absorption", "autarky", "storage"] = "balanced"
    # Kept in the battery in every strategy; only an outage (EPS) may use it
    backup_reserve: bool = False
    backup_reserve_pct: float = Field(default=30.0, ge=0, le=100)
    # In a day's PV phase below the reserve (down to backup_reserve_min_pct) as far as that
    # day's pessimistic PV forecast surely fills it back
    backup_reserve_flexible: bool = False
    backup_reserve_min_pct: float = Field(default=10.0, ge=0, le=100)
    # Load forecast: average daily household consumption and the threshold above
    # which hours count as large sporadic loads (e.g. EV charging) and are left out
    daily_consumption_kwh: float | None = None
    large_load_threshold_w: float | None = 3500.0
    # Battery care: everyday charge limit and how often a full charge (balancing) is wanted
    max_soc_pct: float = Field(default=100, ge=50, le=100)
    # "always": the limit holds every day; "unless_poor_days": lifted while a day with less
    # PV than consumption is forecast within poor_days_ahead days, to store what PV gives
    max_soc_mode: Literal["always", "unless_poor_days"] = "always"
    poor_days_ahead: int = Field(default=2, ge=1, le=5)
    full_charge_every_days: int | None = Field(default=None, ge=1, le=90)
    # When PV did not fill the battery for this long, charge it full from the grid at the cheapest time
    full_charge_grid_after_days: int | None = Field(default=None, ge=1, le=120)
    # Calendar aging: cells age faster the longer they stay at a high SoC. Each kWh above the
    # threshold costs per hour, so the plan charges shortly before the energy is needed
    high_soc_aging: bool = True
    high_soc_threshold_pct: float = Field(default=80.0, ge=30, le=100)
    high_soc_ct_per_kwh_h: float = Field(default=0.1, ge=0, le=5)
    # Adapt the PV forecast to this site from shadow data; weather entity for the cloud
    # coverage (None: the first weather entity found)
    pv_learning: bool = True
    # Correct planes with forecast history by the sun's position (learned from the history) instead of the hour
    pv_sun: bool = False
    # How much to trust the PV forecast: expected value, or partly the pessimistic one
    pv_risk: Literal["expected", "balanced", "cautious"] = "balanced"
    # Grid friendly: keep export and import below these powers where it costs little
    grid_friendly: bool = False
    export_limit_w: float | None = Field(default=None, gt=0)
    import_limit_w: float | None = Field(default=None, gt=0)
    # A fixed feed-in limit at the grid connection (e.g. 60 % of the modules' power by the solar peak law),
    # kept by the inverter: PV above it that nothing takes is lost. Planning keeps room for it
    export_cap_w: float | None = Field(default=None, gt=0)
    # Grid friendly by the exchange price, also with a fixed tariff: each kWh imported or exported
    # counts this share of the exchange price's deviation from its mean as extra cost or gain
    grid_signal: bool = False
    grid_signal_pct: float = Field(default=100.0, ge=0, le=300)
    weather_entity: str | None = None

    @model_validator(mode="after")
    def _derive_wear(self) -> "OptimizerConfig":
        if self.wear_calculation is not None:
            self.wear_ct_per_kwh = round(self.wear_calculation.ct_per_kwh(), 2)
        return self


Strategy = Literal["balanced", "pv_absorption", "autarky", "storage"]
# Position of the home battery in the priority list
BATTERY_PRIORITY_ID = "battery"


class DeviceOverride(BaseModel):
    """Temporary change of a consumer's planning from the control tab."""

    model_config = ConfigDict(allow_inf_nan=False)

    strategy: Literal["cost", "pv_only", "fast"] | None = None
    target: float | None = None
    paused: bool = False
    # None: until reset
    until: datetime | None = None
    # At a wallbox: ends when the car is unplugged (the charging session is over)
    until_done: bool = False
    # Its car was plugged in, so a wallbox without one ends it, also when nobody saw the car leave
    car_seen: bool = False

    def active(self, now: datetime) -> bool:
        """Return True while the override applies."""
        return self.until is None or self.until > now


class PriorityCondition(BaseModel):
    """A consumer only gets PV or battery energy once another storage reached this level."""

    model_config = ConfigDict(allow_inf_nan=False)

    # BATTERY_PRIORITY_ID or the id of a vehicle or hot water loadpoint
    device_id: str
    # % for battery and vehicles, °C for hot water tanks (name kept for stored configs)
    min_pct: float = Field(ge=0, le=100)


class StrategyOverride(BaseModel):
    """Temporary battery strategy from the control tab."""

    model_config = ConfigDict(allow_inf_nan=False)

    strategy: Strategy
    until: datetime | None = None

    def active(self, now: datetime) -> bool:
        """Return True while the override applies."""
        return self.until is None or self.until > now


class BatteryOverride(BaseModel):
    """Temporary use of one battery from the control tab: hold its energy or let it run on its own."""

    model_config = ConfigDict(allow_inf_nan=False)

    mode: Literal["hold", "self"]
    until: datetime | None = None

    def active(self, now: datetime) -> bool:
        """Return True while the override applies."""
        return self.until is None or self.until > now


ForecastKind = Literal["total", "plant", "plane"]


class IntegrationSettings(BaseModel):
    """What the Sunflow integration in Home Assistant gets."""

    # PV forecasts for the energy dashboard: in total, per plant (inverter), per plane (string)
    forecast_kinds: list[ForecastKind] = Field(default_factory=lambda: ["total", "plant", "plane"])


# site_edit lets an assistant change the property scene; never on by default
McpArea = Literal["live", "history", "config", "control", "log", "site_edit"]


class McpSettings(BaseModel):
    """What the MCP server may read (and change), per area."""

    areas: list[McpArea] = Field(default_factory=lambda: ["live", "history", "config", "control", "log"])


class OptimizerPlacement(BaseModel):
    """Where one optimizer (Home Assistant device) hangs and sits; unset fields are proposed."""

    ha_device_id: str
    # "<device id>:<string>"; "" for none, None for the proposal
    string: str | None = None
    # Position on the roof, row 0 at the top
    row: int | None = Field(default=None, ge=0)
    col: int | None = Field(default=None, ge=0)
    name: str | None = None
    # Landscape instead of portrait
    rotated: bool | None = None


class StringLayout(BaseModel):
    """How the roof view of one string is drawn."""

    # Rows before which a separator sets the following ones apart (e.g. another roof part)
    row_breaks: list[int] = Field(default_factory=list)
    # Places before which a separator sets the following ones apart, in every row
    col_breaks: list[int] = Field(default_factory=list)


class OptimizerSettings(BaseModel):
    """Optimizers on the PV strings."""

    # Plant (device id) the Tigo optimizers hang on; None: proposed
    tigo_plant: str | None = None
    placements: list[OptimizerPlacement] = Field(default_factory=list)
    # Per string key "<device id>:<string>"
    layouts: dict[str, StringLayout] = Field(default_factory=dict)
    # Config entries whose optimizers Sunflow uses (taken over under "Geräte"); None: those with
    # placed optimizers, as before the choice existed
    entries: list[str] | None = None


# Places in the live view's house pictures; "hidden": not drawn
RoofFace = Literal["south", "annex", "carport", "north", "hidden"]
# "house": only part of the house load
SceneFigure = Literal["heatpump", "tank", "bike", "washer", "dryer", "stove", "vehicle", "house"]


class SceneSettings(BaseModel):
    """What goes where in the house pictures; whatever is not named is placed automatically."""

    # Per string ("<device id>:<index>") or plant without strings ("<device id>")
    roofs: dict[str, RoofFace] = Field(default_factory=dict)
    # Plants on the inverter places, the one next to the house first
    inverters: list[str] = Field(default_factory=list, max_length=2)
    # Per consumer or appliance device id
    consumers: dict[str, SceneFigure] = Field(default_factory=dict)


class SubmenuEntry(BaseModel):
    """One entry of a page's submenu: the areas it shows one below the other."""

    model_config = ConfigDict(extra="forbid")

    # Empty: named after its areas
    name: str = Field("", max_length=40)
    # Keys of frontend/src/lib/sections.js; "devices" stands for the areas of all consumers and heat pumps
    areas: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(min_length=1, max_length=40)


class DisplaySettings(BaseModel):
    """What the App's pages show; phones and wider screens apart."""

    weather_mobile: bool = True
    weather_desktop: bool = True
    # "auto" follows the language of Home Assistant
    language: Literal["auto", "de", "en"] = "auto"
    # Consumers with quick controls in the live view, in this order
    live_controls: list[str] = Field(default_factory=list)
    scene: SceneSettings = Field(default_factory=SceneSettings)
    # The page "Grundstück" in the menu; off for those who do not use it
    site_page: bool = True
    # Where the main menu and the menu of a page's areas stand on wider screens (a phone has the main menu at the
    # bottom and the areas as a row at the top); a browser may choose its own
    menu: Literal["top", "left"] = "top"
    # With the main menu at the top: "top" opens from it, "row" is a second row in its frame, "tabs" a bar of its own
    submenu: Literal["top", "row", "tabs", "left"] = "left"
    # The submenu of a page in the user's own order and grouping; areas not named follow one by one
    submenus: dict[Literal["control", "plan", "analysis", "stats"], list[SubmenuEntry]] = Field(default_factory=dict)
    # "Steuerung" shows all consumers and heat pumps side by side on one page instead of a page for each
    devices_together: bool = False
    # At most so many of them side by side where the page is wide enough
    device_columns: int = Field(3, ge=1, le=3)
    # Areas of a page left out of its menu; a page not named hides its usual ones (frontend/src/lib/sections.js)
    hidden_areas: dict[
        Literal["control", "plan", "analysis", "stats"],
        list[Annotated[str, Field(min_length=1, max_length=40)]],
    ] = Field(default_factory=dict)
    # The user allowed asking PVGIS (European Commission) for climate data of the properties' places: off until they say so
    pvgis: bool = False
    # The properties as 3D scenes (devices may stand on several plots); empty: one proposed from the configuration
    sites: list[SiteScene] = Field(default_factory=list, max_length=12)

    @model_validator(mode="before")
    @classmethod
    def _one_site_becomes_the_first(cls, data: object) -> object:
        """Up to the first prototype there was one scene, kept as "site"."""
        if isinstance(data, dict) and "site" in data:
            data = dict(data)
            site = data.pop("site")
            if site and not data.get("sites"):
                data["sites"] = [site]
        return data

    @model_validator(mode="after")
    def _areas_stand_in_one_entry(self) -> DisplaySettings:
        for page, entries in self.submenus.items():
            areas = [area for entry in entries for area in entry.areas]
            if len(areas) != len(set(areas)):
                raise ValueError(f"an area of the page {page} stands in two entries of its submenu")
        return self

    @model_validator(mode="after")
    def _site_ids_are_unique(self) -> DisplaySettings:
        ids = [site.id for site in self.sites]
        if len(ids) != len(set(ids)):
            raise ValueError("two properties share an id")
        return self

    def site(self, site_id: str | None = None) -> SiteScene | None:
        """The property with an id; without one the first."""
        if site_id is None:
            return self.sites[0] if self.sites else None
        return next((site for site in self.sites if site.id == site_id), None)


class DeviceCatalogSettings(BaseModel):
    """The device catalog with values from data sheets: asked only after the user allowed it."""

    # Not ready for everyone: off, the interface offers no device to choose and shows no trace of this.
    # Switched by seven clicks on the heading of the settings area "Anzeige" (frontend/src/app.js)
    enabled: bool = False
    allowed: bool = False
    # Address of the catalog; empty: the default, where there is one
    url: str = Field(default="", max_length=300)

    @field_validator("url")
    @classmethod
    def _plain_address(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value:
            return ""
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
            raise ValueError(t("Die Adresse der Gerätedatenbank muss mit http:// oder https:// beginnen"))
        return value


class ControlSettings(BaseModel):
    """Whether Sunflow carries out its plan on the devices (off: planning only)."""

    enabled: bool = False
    # Per device id; a device is controlled only when both switches are on
    devices: dict[str, bool] = Field(default_factory=dict)


class MigrationNotes(BaseModel):
    """What an update changed that the user has to look at (shown in the setup summary)."""

    model_config = ConfigDict(extra="ignore")

    # Names of the former heat pump devices removed with the old heat pump control (config.v4.json keeps them)
    removed_heat_pumps: list[str] = Field(default_factory=list, max_length=20)
    # Heating rods that followed the former heat pump's season modes: their control was switched off
    paused_rods: list[str] = Field(default_factory=list, max_length=20)


class SunflowConfig(BaseModel):
    """The complete configuration."""

    # Fields of a newer version survive a downgrade instead of being dropped on save
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    version: int = CONFIG_VERSION
    devices: list[DeviceConfig] = Field(default_factory=list)
    tariff: TariffConfig = Field(default_factory=TariffConfig)
    forecast_planes: list[ForecastPlane] = Field(default_factory=list)
    optimizer: OptimizerConfig = Field(default_factory=OptimizerConfig)
    setup_completed: bool = False
    overrides: dict[str, DeviceOverride] = Field(default_factory=dict)
    strategy_override: StrategyOverride | None = None
    # Device ids and BATTERY_PRIORITY_ID, highest priority first
    priorities: list[str] = Field(default_factory=list)
    # Recommendations hidden by the user, as "<id>#<fingerprint>"
    dismissed_recommendations: list[str] = Field(default_factory=list)
    # Measured quantity ("grid", "load") -> device id, or "balance" for a calculated load; missing means automatic
    measurement_sources: dict[str, str] = Field(default_factory=dict)
    # Plants whose output is added to the house load of the inverter chosen for it (device ids)
    load_plants: list[str] = Field(default_factory=list)
    # Per consumer id: all conditions must hold before it gets PV or battery energy
    priority_conditions: dict[str, list[PriorityCondition]] = Field(default_factory=dict)
    control: ControlSettings = Field(default_factory=ControlSettings)
    integration: IntegrationSettings = Field(default_factory=IntegrationSettings)
    mcp: McpSettings = Field(default_factory=McpSettings)
    display: DisplaySettings = Field(default_factory=DisplaySettings)
    device_catalog: DeviceCatalogSettings = Field(default_factory=DeviceCatalogSettings)
    optimizer_settings: OptimizerSettings = Field(default_factory=OptimizerSettings)
    vehicles: list[Vehicle] = Field(default_factory=list)
    learning_sources: LearningSources = Field(default_factory=LearningSources)
    day_context: DayContextSettings = Field(default_factory=DayContextSettings)
    # Vehicle at wallbox: card, target, ready by
    charging: list[ChargingProfile] = Field(default_factory=list)
    # By device id: how a consumer is planned (missing: defaults)
    planning: dict[str, FlexSettings] = Field(default_factory=dict)
    # By wallbox id: how the connected vehicle is recognized
    vehicle_detection: dict[str, VehicleDetection] = Field(default_factory=dict)
    # By inverter id: HA devices of its battery modules (missing: its sub-devices in HA)
    battery_modules: dict[str, list[str]] = Field(default_factory=dict)
    # By battery device id: its wear (missing: the planning-wide value in optimizer)
    battery_costs: dict[str, BatteryCost] = Field(default_factory=dict)
    # Batteries one might buy, simulated over the history in the analysis tab
    battery_scenarios: list[BatteryScenario] = Field(default_factory=list)
    # By battery device id: temporary hold or self-regulation from the control tab
    battery_overrides: dict[str, BatteryOverride] = Field(default_factory=dict)
    # By plant id: what its feed-in earns
    feed_in: dict[str, FeedIn] = Field(default_factory=dict)
    # By device id: another device whose sensors measure it
    measured_by: dict[str, MeasuredBy] = Field(default_factory=dict)
    # Switched off in the setup (e.g. a wallbox both as evcc loadpoint and directly): kept
    # with all settings, but planning, measuring and control only see self.devices
    disabled_devices: list[DeviceConfig] = Field(default_factory=list)
    # Wallbox id -> vehicle chosen in the control tab (until the car is unplugged)
    selected_vehicles: dict[str, str] = Field(default_factory=dict)
    house: HouseSettings = Field(default_factory=HouseSettings)
    migration_notes: MigrationNotes = Field(default_factory=MigrationNotes)
    # Devices left out when loading because their profile is unknown (config/store.py); saved again
    _set_aside: dict[str, list[DeviceConfig]] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def _names_apart(self) -> SunflowConfig:
        # The plan gives every consumer its power by name: two of the same name would both follow one plan
        names, seen = {d.name for d in self.devices}, set()
        for device in self.devices:
            if device.name in seen:
                number = next(n for n in count(2) if f"{device.name} {n}" not in names)
                device.name = f"{device.name} {number}"
                names.add(device.name)
            seen.add(device.name)
        return self

    @property
    def set_aside(self) -> dict[str, list[DeviceConfig]]:
        """Devices with an unknown profile per section ("devices", "disabled_devices"), kept for saving."""
        return self._set_aside

    def flex_of(self, device_id: str) -> FlexSettings:
        """How a consumer is planned (defaults when nothing was set)."""
        return self.planning.get(device_id) or FlexSettings()

    def charging_flex(self, device_id: str, vehicle_id: str | None, card: int | None = None) -> FlexSettings:
        """How a consumer is planned without a change by hand: a car's (or its card's) own settings at a wallbox come first."""
        profile = self.charging_profile(vehicle_id, device_id) if vehicle_id else None
        own = profile.card(card) if profile is not None and card is not None else None
        return own.flex if own else profile.flex if profile else self.flex_of(device_id)

    def battery_mode(self, device_id: str, now: datetime) -> str | None:
        """The active temporary mode of a battery ("hold", "self"), None when it follows the plan."""
        override = self.battery_overrides.get(device_id)
        return override.mode if override is not None and override.active(now) else None

    def battery_cost(self, device_id: str) -> BatteryCost:
        """Wear of a battery; without its own entry the planning-wide value."""
        return self.battery_costs.get(device_id) or BatteryCost(
            wear_ct_per_kwh=self.optimizer.wear_ct_per_kwh, calculation=self.optimizer.wear_calculation
        )

    def detection_of(self, wallbox_id: str) -> VehicleDetection:
        """How a wallbox recognizes the connected vehicle."""
        return self.vehicle_detection.get(wallbox_id) or VehicleDetection()

    def charging_profile(self, vehicle_id: str, wallbox_id: str) -> ChargingProfile | None:
        """Cards and charging settings of a vehicle at a wallbox, None if it may not charge there."""
        return next((c for c in self.charging if c.vehicle_id == vehicle_id and c.wallbox_id == wallbox_id), None)

    def charging_card(self, wallbox_id: str, number: int | None) -> tuple[ChargingProfile, ChargingCard] | None:
        """The vehicle's profile a card number belongs to at a wallbox, with the card."""
        for profile in self.charging:
            if profile.wallbox_id == wallbox_id and (card := profile.card(number)) is not None:
                return profile, card
        return None

    def card_label(self, wallbox_id: str, number: int | None) -> str | None:
        """How a card is shown: its name, else "Karte 3"."""
        if number is None:
            return None
        found = self.charging_card(wallbox_id, number)
        return found[1].name if found and found[1].name else t("Karte {number}", number=number)

    def forget_device(self, device_id: str) -> None:
        """Drop everything that refers to a removed device."""
        for relation in (
            self.planning, self.vehicle_detection, self.battery_modules, self.battery_costs, self.battery_overrides,
            self.feed_in, self.measured_by,
        ):
            relation.pop(device_id, None)
        self.measured_by = {k: v for k, v in self.measured_by.items() if v.device_id != device_id}
        self.charging = [c for c in self.charging if c.wallbox_id != device_id]
        self.display.live_controls = [d for d in self.display.live_controls if d != device_id]
        self.load_plants = [d for d in self.load_plants if d != device_id]

    def vehicles_at(self, wallbox_id: str) -> list[Vehicle]:
        """Vehicles that may charge at a wallbox."""
        allowed = {c.vehicle_id for c in self.charging if c.wallbox_id == wallbox_id}
        return [v for v in self.vehicles if v.id in allowed]

    def vehicle(self, vehicle_id: str) -> Vehicle | None:
        """Return a vehicle by its id."""
        return next((v for v in self.vehicles if v.id == vehicle_id), None)

    def device(self, device_id: str) -> DeviceConfig | None:
        """Return a configured device by its Sunflow id."""
        return next((d for d in self.devices if d.id == device_id), None)

    def effective_flex(
        self, device: DeviceConfig, now: datetime, base: FlexSettings | None = None
    ) -> tuple[FlexSettings, bool]:
        """Planning settings (base: e.g. a charging profile) with an active override, and whether it is paused."""
        settings = base or self.flex_of(device.id)
        override = self.overrides.get(device.id)
        if override is None or not override.active(now):
            return settings, False
        changes = {k: v for k, v in (("strategy", override.strategy), ("target", override.target)) if v is not None}
        return settings.model_copy(update=changes), override.paused

    def effective_strategy(self, now: datetime) -> Strategy:
        """Return the battery strategy with an active override applied."""
        if self.strategy_override is not None and self.strategy_override.active(now):
            return self.strategy_override.strategy
        return self.optimizer.strategy

    def priority_order(self) -> list[str]:
        """Return all flexible device ids and the battery in priority order (unlisted ones last)."""
        known = [d.id for d in self.devices] + [BATTERY_PRIORITY_ID]
        order = [i for i in self.priorities if i in known]
        return order + [i for i in known if i not in order]

    def ranked_above(self, device_id: str) -> set[str]:
        """Ids of the entries with a higher priority than the given one."""
        order = self.priority_order()
        return set(order[: order.index(device_id)]) if device_id in order else set()

    def battery_limit_pct(self, min_pct: float) -> float:
        """A limit on the home battery, at most its everyday charge limit: 100 % at a 98 % limit would never be met."""
        return min(min_pct, self.optimizer.max_soc_pct)

    def valid_conditions(self, device_id: str) -> list[PriorityCondition]:
        """Conditions that apply: those referring to entries ranked above the consumer.

        The others stay stored (hidden) and apply again once their entry moves up.
        """
        above = self.ranked_above(device_id)
        return [c for c in self.priority_conditions.get(device_id, []) if c.device_id in above]

    def hidden_conditions(self, device_id: str) -> list[PriorityCondition]:
        """Stored conditions that currently do not apply because their entry ranks lower."""
        above = self.ranked_above(device_id)
        return [c for c in self.priority_conditions.get(device_id, []) if c.device_id not in above]
