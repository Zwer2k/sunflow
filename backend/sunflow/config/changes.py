"""Log of changed settings: when, by whom, the old and the new value."""

from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
import json
import logging
from pathlib import Path
from typing import Any

from .models import CONFIG_VERSION, SunflowConfig
from .site import STORED

_LOGGER = logging.getLogger(__name__)

SETTINGS_LOG_FILE = "settings_log.jsonl"
KEEP = timedelta(days=90)
# Older entries are dropped once the file is larger than this
TRIM_ABOVE_BYTES = 200_000
# More changes at once (e.g. an imported configuration) are only counted
MAX_CHANGES = 40
# A longer value (a scene, a layout) says nothing in a list: only that it changed
MAX_VALUE_CHARS = 200
# Large drawings: one entry for the whole of it
WHOLE = {("display", "sites"), ("optimizer_settings", "placements"), ("optimizer_settings", "layouts")}
# What identifies an item of a list
KEYS = (("id",), ("vehicle_id", "wallbox_id"), ("source", "ref"), ("entity_id",), ("number",))

# Who changes the configuration in the current task: "user" (the interface), "integration" (an
# action in Home Assistant), "mcp" (an assistant) or "sunflow" (learned values, ended overrides)
changed_by: ContextVar[str] = ContextVar("changed_by", default="user")


def _names(*configs: SunflowConfig) -> dict[str, str]:
    """Names of devices and vehicles by id."""
    return {
        item.id: item.name
        for config in configs
        for item in (*config.devices, *config.disabled_devices, *config.vehicles)
    }


def _keyed(items: list[Any]) -> dict[str, Any] | None:
    """A list of objects by their identity, None when they have none."""
    for fields in KEYS:
        if items and all(isinstance(i, dict) and all(i.get(f) is not None for f in fields) for i in items):
            return {"|".join(str(i[f]) for f in fields): i for i in items}
    return None


def _shown(value: Any, names: dict[str, str]) -> Any:
    """A value as it is kept: names instead of ids, without unset fields."""
    if isinstance(value, dict):
        return {names.get(k, k): _shown(v, names) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_shown(v, names) for v in value]
    return names.get(value, value) if isinstance(value, str) else value


def diff(old: SunflowConfig, new: SunflowConfig) -> list[dict[str, Any]]:
    """Every changed setting as {path, item, old, new}; long values only as {path, item}."""
    names = _names(old, new)
    changes: list[dict[str, Any]] = []

    def add(path: tuple[str, ...], items: tuple[str, ...], before: Any, after: Any) -> None:
        change: dict[str, Any] = {"path": ".".join(path)}
        if items:
            change["item"] = " · ".join(items)
        shown = {"old": _shown(before, names), "new": _shown(after, names)}
        if path not in WHOLE and all(len(json.dumps(v)) <= MAX_VALUE_CHARS for v in shown.values()):
            change |= shown
        elif not before or not after:
            change["change"] = "added" if after else "removed"
        changes.append(change)

    def walk(path: tuple[str, ...], items: tuple[str, ...], before: Any, after: Any) -> None:
        if before == after or path[-1:] == ("car_seen",):
            return
        if path in WHOLE:
            add(path, items, before, after)
            return
        if isinstance(before, list) and isinstance(after, list):
            a, b = _keyed(before), _keyed(after)
            # Only the order changed, or items without an identity
            if (a is None and b is None) or (a is None and before) or (b is None and after) or a == b:
                add(path, items, before, after)
                return
            for key in dict.fromkeys([*(a or {}), *(b or {})]):
                one, other = (a or {}).get(key), (b or {}).get(key)
                name = (other or one).get("name") or " · ".join(names.get(part, part) for part in key.split("|"))
                if one is None or other is None:
                    changes.append({
                        "path": ".".join(path), "item": " · ".join((*items, name)), "change": "added" if one is None else "removed",
                    })
                else:
                    walk(path, (*items, name), one, other)
            return
        if isinstance(before, dict) and isinstance(after, dict):
            for key in dict.fromkeys([*before, *after]):
                if key in names:
                    walk(path, (*items, names[key]), before.get(key), after.get(key))
                else:
                    walk((*path, key), items, before.get(key), after.get(key))
            return
        add(path, items, before, after)

    dumps = [c.model_dump(mode="json", exclude={"version"}) for c in (old, new)]
    walk((), (), *dumps)
    return changes


class SettingsLog:
    """The changes of the last three months as JSON lines in the data directory."""

    def __init__(self, data_dir: Path) -> None:
        """Initialize the log."""
        self._path = data_dir / SETTINGS_LOG_FILE

    def compare(self, stored: str, config: SunflowConfig) -> None:
        """Note what differs from the stored configuration; never raises, saving matters more."""
        try:
            raw = json.loads(stored)
            # Another version differs by its format, not by what somebody changed
            if raw.get("version") != CONFIG_VERSION:
                return
            changes = diff(SunflowConfig.model_validate(raw, context=STORED), config)
            if changes:
                self._write(changes)
        except Exception:
            _LOGGER.exception("Changed settings not logged")

    def _write(self, changes: list[dict[str, Any]]) -> None:
        entry: dict[str, Any] = {
            "time": datetime.now(UTC).isoformat(), "source": changed_by.get(), "changes": changes[:MAX_CHANGES],
        }
        if len(changes) > MAX_CHANGES:
            entry["more"] = len(changes) - MAX_CHANGES
        if self._path.exists() and self._path.stat().st_size > TRIM_ABOVE_BYTES:
            kept = reversed(self.entries(datetime.now(UTC) - KEEP))
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text("".join(json.dumps(e) + "\n" for e in kept))
            tmp.replace(self._path)
        with self._path.open("a") as file:
            file.write(json.dumps(entry) + "\n")

    def entries(self, since: datetime) -> list[dict[str, Any]]:
        """Entries since then, newest first."""
        try:
            lines = self._path.read_text().splitlines()
        except FileNotFoundError:
            return []
        found = []
        for line in reversed(lines):
            try:
                entry = json.loads(line)
                if datetime.fromisoformat(entry["time"]) >= since:
                    found.append(entry)
            except (ValueError, KeyError, TypeError):
                # Usually the last line, cut off by a crash
                _LOGGER.debug("Unreadable line in the settings log skipped")
        return found
