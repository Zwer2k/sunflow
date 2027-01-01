"""Start a measured consumer (washing machine, dryer …) at its cheapest time, when the user asked for that run.

Only for runs asked for one by one: somebody has to fill the machine. At the planned time Sunflow presses
the button (or runs the script, turns on the switch) the user chose for the device, once, and watches that its
power rises. Nothing is started while Sunflow does not control (main switch off, another Sunflow App running).
"""

from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import Any

from sunflow.config.models import SunflowConfig
from sunflow.ha import HAError
from sunflow.i18n import t
from sunflow.planning.appliances import RUNNING_W, Appliances
from sunflow.planning.one_time import OneTimeLoad, OneTimeLoads

_LOGGER = logging.getLogger(__name__)

# Domain of the start entity -> action
START_ACTIONS = {
    "button": "press",
    "input_button": "press",
    "script": "turn_on",
    "switch": "turn_on",
    "input_boolean": "turn_on",
}
START_DOMAINS = tuple(f"{domain}." for domain in START_ACTIONS)
# A start that did not work is tried for this long; later would surprise the user
START_TRIED = timedelta(minutes=30)
# The machine draws power this soon after its start
RUNS_WITHIN = timedelta(minutes=10)


class ApplianceStarter:
    """Each minute: start the asked runs whose time has come."""

    def __init__(self, client: Any, loads: OneTimeLoads, appliances: Appliances) -> None:
        """The runs are kept with the one-time loads."""
        self._client = client
        self._loads = loads
        self._appliances = appliances
        # Why nothing may be written now (another Sunflow App runs)
        self.halt: Callable[[], str | None] = lambda: None

    def planned(self, device_id: str) -> OneTimeLoad | None:
        """The run asked for."""
        return next((load for load in self._loads.loads if load.device_id == device_id), None)

    async def tick(self, config: SunflowConfig, slots: list[Any], now: datetime) -> None:
        """Place the runs in the latest plan, start those due, and check the started ones."""
        asked = [load for load in self._loads.loads if load.device_id is not None]
        if not asked:
            return
        for load in asked:
            device = config.device(load.device_id or "")
            if device is None or not device.start_entity:
                self._forget(load, "its start entity is gone")
            elif load.sent_at is None and self._runs(load):
                self._forget(load, "it was started by hand")
        self._loads.update(slots, now)
        for load in [load for load in self._loads.loads if load.device_id is not None and load.started]:
            if load.sent_at is None:
                await self._start(load, config, now)
            elif not load.seen_running:
                self._check(load, now)

    def _runs(self, load: OneTimeLoad) -> bool:
        return (self._appliances.power(load.device_id or "") or 0.0) >= RUNNING_W

    def _forget(self, load: OneTimeLoad, why: str) -> None:
        self._loads.loads.remove(load)
        self._loads.save()
        _LOGGER.info("Start of %s dropped: %s", load.name, why)

    def _fail(self, load: OneTimeLoad, problem: str, why: str) -> None:
        if load.problem != problem:
            _LOGGER.warning("%s not started: %s", load.name, why)
            load.problem = problem
            self._loads.save()

    async def _start(self, load: OneTimeLoad, config: SunflowConfig, now: datetime) -> None:
        if load.start is None or now - load.start > START_TRIED:
            return
        if (halted := self.halt()) is not None:
            self._fail(load, halted, "another Sunflow App is running")
            return
        if not config.control.enabled:
            self._fail(load, t("Sunflow steuert gerade nicht"), "Sunflow does not control (main switch)")
            return
        device = config.device(load.device_id or "")
        if device is None or not device.start_entity:
            return
        # Kept before the action: a restart in between must not start the machine twice
        load.sent_at = now
        self._loads.save()
        domain = device.start_entity.split(".", 1)[0]
        try:
            await self._client.call_service(domain, START_ACTIONS[domain], None, {"entity_id": device.start_entity})
        except HAError as err:
            load.sent_at = None
            self._loads.save()
            self._fail(load, t("Start fehlgeschlagen: {error}", error=err), str(err))
            return
        load.problem = None
        self._loads.save()
        _LOGGER.info("%s started at its cheapest time", load.name)

    def _check(self, load: OneTimeLoad, now: datetime) -> None:
        if self._runs(load):
            load.seen_running, load.problem = True, None
            self._loads.save()
        elif load.sent_at is not None and now - load.sent_at > RUNS_WITHIN:
            self._fail(
                load, t("Gestartet, aber das Gerät läuft nicht. Ist der Fernstart am Gerät freigegeben?"),
                "no power after its start",
            )
