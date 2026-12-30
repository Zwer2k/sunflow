"""What each device had before Sunflow, kept in the data directory: it survives a restart of the App."""

import json
from pathlib import Path
from typing import Any

from sunflow.log_state import load_json


class TakeoverMarker:
    """Devices under Sunflow's control and the mode each had before (other files: what else Sunflow changed on them)."""

    def __init__(self, data_dir: Path, name: str = "control_active.json") -> None:
        """Initialize; name: file in the data directory."""
        self._path = data_dir / name

    @property
    def data_dir(self) -> Path:
        """Directory the marker lives in."""
        return self._path.parent

    def get(self) -> dict[str, Any]:
        """Device id -> what it had (control_active.json: the previous mode option, None when it was already right)."""
        data = load_json(self._path, {})
        return data if isinstance(data, dict) else {}

    def set(self, device_id: str, previous: Any) -> None:
        """Remember what the device had."""
        self._write(self.get() | {device_id: previous})

    def clear(self, device_id: str) -> None:
        """Forget a device after it was handed back."""
        data = self.get()
        if device_id in data:
            self._write({k: v for k, v in data.items() if k != device_id})

    def _write(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(self._path)
