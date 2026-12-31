"""Writing to the heat pump for real (design/heat_pump.md, 4, 5.1, 12).

Switched on per heat pump only by the user (DeviceConfig.flow_active, default off). While it is on, what the
protection and write layers decide goes to the heat pump: the set value as Max T-Vorlauf or, with the heat
pump's own curve, as its slope (with the room setpoint of the curve and Max T-Vorlauf as upper limit); all of
them stored in its EEPROM and counted by EepromGuard. The room thermostat block is not stored there and not
counted. Switching off, mode off and failures reset nothing (4, 12).

- WriteTargets: the entities and values to write, from the profile and the bound entities.
- AdoptCheck: after a real write of the set value and the profile's adopt_delay, whether the heat pump took
  it over - it shows the written parameter, and while heating its flow setpoint does not stay below it.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sunflow.devices.executor import PlannedCall
from sunflow.i18n import number, t

from .states import HEATING, Reading

IDLE = "idle"
_EPS = 1e-6
# Outcome of the check of a written value
PENDING = "pending"
ADOPTED = "adopted"
# The real Max T-Vorlauf does not show the written value
MISSING = "missing"
# The effective setpoint stays below the written value: the heat pump limits itself (15, point 9)
LIMITED = "limited"


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


@dataclass(frozen=True, kw_only=True)
class WriteTargets:
    """Where the set value, the parameters of the heat pump's own curve and the block are written; None where
    the heat pump has no such entity."""

    # The written flow temperature (Max T-Vorlauf): the set value with a fixed flow, the upper limit with the
    # heat pump's own curve (5.1)
    setpoint_entity: str | None = None
    setpoint_storage: str = "eeprom"
    # Slope and room setpoint of the heat pump's own curve (5.1)
    slope_entity: str | None = None
    slope_storage: str = "eeprom"
    room_entity: str | None = None
    room_storage: str = "eeprom"
    block_entity: str | None = None
    # Value written to block / release: the option of a select, "on"/"off" of a switch
    block_on: str | None = None
    block_off: str | None = None

    @property
    def counted(self) -> tuple[str, ...]:
        """The entities whose writes count against the budget (12)."""
        return tuple(e for e in (self.setpoint_entity, self.slope_entity, self.room_entity) if e is not None)

    def setpoint_call(self, value: float) -> PlannedCall | None:
        """Writing the flow temperature (number entity)."""
        return _number_call(self.setpoint_entity, value, self.setpoint_storage)

    def slope_call(self, value: float) -> PlannedCall | None:
        """Writing the slope of the heat pump's own curve."""
        return _number_call(self.slope_entity, value, self.slope_storage)

    def room_call(self, value: float) -> PlannedCall | None:
        """Writing the room setpoint of the heat pump's own curve."""
        return _number_call(self.room_entity, value, self.room_storage)

    def block_call(self, on: bool) -> PlannedCall | None:
        """Setting (on) or releasing the room thermostat block."""
        value = self.block_on if on else self.block_off
        if self.block_entity is None or value is None:
            return None
        domain = self.block_entity.split(".", 1)[0]
        if domain == "select":
            service, data = "select_option", {"option": value}
        elif value in ("on", "off"):
            service, data = f"turn_{value}", {}
        else:
            return None
        return PlannedCall(domain=domain, service=service, data=data, entity_id=self.block_entity, storage="volatile", write="always")


def _number_call(entity: str | None, value: float, storage: str) -> PlannedCall | None:
    if entity is None:
        return None
    return PlannedCall(
        domain=entity.split(".", 1)[0], service="set_value", data={"value": value}, entity_id=entity, storage=storage, write="if_differs",
    )


def _number_entity(entities: dict[str, str | None], role: Any) -> str | None:
    entity = entities.get(role) if isinstance(role, str) else None
    return entity if entity is not None and entity.startswith(("number.", "input_number.")) else None


def write_targets(profile: dict[str, Any], entities: dict[str, str | None]) -> WriteTargets:
    """The entities Sunflow writes to: the written flow of the strategy that writes one, slope and room setpoint
    of the strategy with the heat pump's own curve, and the block (role heating_block).

    The block is written with the profile's keys: the option of a select, on/off of a switch."""
    flow = profile.get("flow_control") or {}
    strategies = [s for s in (flow.get("strategies") or {}).values() if s.get("enabled", True)]
    write = next((s["write"] for s in strategies if "write" in s), {})
    curve = next((s["curve"] for s in strategies if "curve" in s), {})
    slope, room = curve.get("slope") or {}, curve.get("room") or {}
    block = flow.get("heating_block") or {}
    block_entity = entities.get("heating_block") if block else None
    on = off = None
    if block_entity is not None:
        on, off = str(block.get("on")), str(block.get("off"))
    return WriteTargets(
        setpoint_entity=_number_entity(entities, write.get("role")), setpoint_storage=str(write.get("storage") or "eeprom"),
        slope_entity=_number_entity(entities, slope.get("role")), slope_storage=str(slope.get("storage") or "eeprom"),
        room_entity=_number_entity(entities, room.get("role")), room_storage=str(room.get("storage") or "eeprom"),
        block_entity=block_entity, block_on=on, block_off=off,
    )


@dataclass(frozen=True, kw_only=True)
class Written:
    """The parameter written for the set value: Max T-Vorlauf, or the slope of the heat pump's own curve (curve)."""

    value: float
    # Step of its entity: a shown value within half a step is the written one
    step: float
    curve: bool = False


@dataclass(kw_only=True)
class AdoptResult:
    """What the check of the last real write found this minute."""

    # The set value in the heat pump when it does not show the written parameter (MISSING)
    actual_c: float | None = None
    notes: list[tuple[str, bool]] | None = None


class AdoptCheck:
    """Whether the heat pump took the set value Sunflow wrote over (in memory; a restart drops a check)."""

    def __init__(self) -> None:
        """Nothing written yet."""
        self.value_c: float | None = None
        self.written: Written | None = None
        self.at: datetime | None = None
        self.state: str | None = None
        self.checked_at: datetime | None = None
        self.effective_c: float | None = None
        # A warning of this kind was noted; again only after a check passed
        self._noted: set[str] = set()

    def wrote(self, value: float, at: datetime, written: Written) -> None:
        """Sunflow wrote the set value for real, through the parameter written: checked after the adopt delay."""
        self.value_c, self.written, self.at, self.state, self.checked_at, self.effective_c = value, written, at, PENDING, None, None

    def reset(self) -> None:
        """Writing switched off: nothing to check."""
        self.__init__()

    def step(self, now: datetime, reading: Reading, delay_s: float, deadband: float) -> AdoptResult:
        """Check once the delay passed: the written parameter first, the effective setpoint while heating."""
        result = AdoptResult(notes=[])
        written = self.written
        if self.state != PENDING or self.at is None or self.value_c is None or written is None or now - self.at < timedelta(seconds=delay_s):
            return result
        value = self.value_c
        actual = reading.curve_slope if written.curve else reading.set_value
        if actual is None:
            return result
        if abs(actual - written.value) > max(written.step, 0.0) / 2 + _EPS:
            self._done(now, MISSING)
            result.actual_c = reading.set_value
            if MISSING not in self._noted:
                self._noted.add(MISSING)
                if written.curve:
                    message = t(
                        "Heizkurve {value} geschrieben, die Wärmepumpe zeigt aber {actual}: nicht übernommen. Sunflow geht von ihrem Vorlauf-Soll aus.",
                        value=number(written.value), actual=number(actual),
                    )
                else:
                    message = t(
                        "Max T-Vorlauf {value} °C geschrieben, die Wärmepumpe zeigt aber {actual} °C: nicht übernommen. Sunflow geht vom angezeigten Wert aus.",
                        value=number(value), actual=number(actual),
                    )
                result.notes.append((message, True))
            return result
        effective = reading.values.get("flow_setpoint")
        # Blocked or nothing requested the heat pump shows no flow setpoint (HPSU: 0): that tells nothing
        heating = (
            reading.program == HEATING and reading.activity in (HEATING, IDLE) and reading.bypass == 0
            and not reading.fault and not reading.blocked and effective is not None and effective > 0
        )
        # With the own curve the value of the curve now: the heat pump follows its outside temperature
        expected = reading.curve_flow_c if written.curve else value
        if not heating or expected is None:
            # Only while heating the effective setpoint tells; checked again next minute
            return result
        assert effective is not None
        self.effective_c = effective
        if effective < expected - deadband - _EPS:
            self._done(now, LIMITED)
            if LIMITED not in self._noted:
                self._noted.add(LIMITED)
                if written.curve:
                    message = t(
                        "Heizkurve {value} geschrieben, der wirksame Vorlauf-Soll bleibt bei {effective} °C unter dem Wert der Kurve ({expected} °C): die Wärmepumpe begrenzt selbst (z. B. Max T-Vorlauf).",
                        value=number(written.value), effective=number(effective), expected=number(round(expected, 1)),
                    )
                else:
                    message = t(
                        "Max T-Vorlauf {value} °C geschrieben, der wirksame Vorlauf-Soll bleibt bei {effective} °C: die Wärmepumpe begrenzt selbst (z. B. T-Vorlauf Tag). Obergrenze des Stellwerts höchstens auf diese Grenze stellen.",
                        value=number(value), effective=number(effective),
                    )
                result.notes.append((message, True))
            return result
        self._done(now, ADOPTED)
        self._noted.clear()
        return result

    def _done(self, now: datetime, state: str) -> None:
        self.state, self.checked_at = state, now

    def status(self) -> dict[str, Any] | None:
        """For the status: the value checked, when written, the outcome."""
        if self.value_c is None or self.at is None:
            return None
        return {
            "value_c": self.value_c, "written_at": _iso(self.at), "state": self.state,
            # Writes do not arrive: from the first one the heat pump did not show until one arrives
            "missing": MISSING in self._noted,
            "checked_at": _iso(self.checked_at) if self.checked_at else None, "effective_c": self.effective_c,
            "slope": self.written.value if self.written is not None and self.written.curve else None,
        }
