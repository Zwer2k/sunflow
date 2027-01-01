"""What helps with a problem report: state of the App and how its devices are recognized, without personal data."""

from datetime import UTC, datetime
import re
from typing import Any

from fastapi import APIRouter, Request

from sunflow import __version__
from sunflow.config.models import SunflowConfig
from sunflow.devices.problems import device_problems
from sunflow.devices.resolver import UNAVAILABLE_STATES, preview

from .common import _library, _snapshot_if_connected

router = APIRouter()

# Entity ids often carry names of persons and rooms, and long numbers are serials
MASKS = (
    (re.compile(r"\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", re.IGNORECASE), "<mac>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<ip>"),
    (re.compile(r"\bhttps?://\S+"), "<url>"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+"), "<mail>"),
    (re.compile(r"\b([a-z_]+)\.[a-z0-9_]*[a-z][a-z0-9_]*\b"), r"\1.<entity>"),
    (re.compile(r"\w*\d{6,}\w*"), "<number>"),
)


def _names(config: SunflowConfig) -> dict[str, str]:
    """Names the user gave -> what stands for them, longest first ("Wallbox Garage" before "Wallbox")."""
    names = {d.name: f"<{d.profile}>" for d in [*config.devices, *config.disabled_devices]}
    names |= {v.name: "<vehicle>" for v in config.vehicles}
    names |= {card.name: "<card>" for profile in config.charging for card in profile.cards if card.name}
    return {name: names[name] for name in sorted(names, key=len, reverse=True) if name}


def masked(text: str | None, config: SunflowConfig) -> str | None:
    """A message without names, addresses, entity ids and serial numbers."""
    if text is None:
        return None
    for name, placeholder in _names(config).items():
        text = text.replace(name, placeholder)
    for pattern, placeholder in MASKS:
        text = pattern.sub(placeholder, text)
    return text


@router.get("/integration/diagnostics")
async def get_diagnostics(request: Request) -> dict[str, Any]:
    """For the integration's diagnostics download; only what is listed here leaves the App."""
    runner, controller = request.app.state.runner, getattr(request.app.state, "controller", None)
    config: SunflowConfig = request.app.state.store.load()
    profiles = _library(request).profiles
    snapshot = await _snapshot_if_connected(request)
    now = datetime.now(UTC)
    problems = {p["id"]: p for p in device_problems(config, profiles, controller, snapshot, now)}
    devices = []
    for device in config.devices:
        profile = profiles.get(device.profile)
        status = controller.statuses.get(device.id) if controller is not None else None
        overrides = {k: o.model_dump() for k, o in device.role_overrides.items()}
        roles = preview(profile, snapshot, device.ha_device_id, overrides) if profile is not None and snapshot is not None else []
        devices.append(
            {
                "profile": device.profile,
                "profile_loaded": profile is not None,
                "capabilities": profile["capabilities"] if profile is not None else None,
                "test_passed": device.test_passed_at is not None,
                "enabled": config.control.devices.get(device.id, False),
                "problem": problems.get(device.id, {}).get("problem"),
                "since": problems.get(device.id, {}).get("since"),
                "control": {
                    "active": status.active, "action": status.action, "power_w": status.power_w,
                    "reason": masked(status.reason, config), "error": masked(status.error, config), "warning": masked(status.warning, config),
                }
                if status is not None
                else None,
                # Which values were found; texts (cards, sessions) are left out
                "roles": {
                    r.role: {
                        "found": r.entity_id is not None,
                        "available": r.raw_state is not None and r.raw_state not in UNAVAILABLE_STATES,
                        "value": r.value, "unit": r.unit, "changed_by_user": r.role in overrides,
                    }
                    for r in roles
                },
            }
        )
    plan = runner.latest.plan if runner.latest is not None else None
    return {
        "version": __version__,
        "time": now.isoformat(),
        "connected": snapshot is not None,
        "control": {
            "enabled": config.control.enabled, "paused": masked(controller.paused, config) if controller is not None else None,
        },
        "strategy": config.effective_strategy(now),
        "plan": {
            "updated": runner.status.last_plan.isoformat() if runner.status.last_plan else None,
            "error": masked(runner.status.last_error, config),
            "slots": len(plan.slots) if plan is not None else 0,
            "status": plan.status if plan is not None else None,
            "warnings": [masked(w, config) for w in runner.latest.warnings] if runner.latest is not None else [],
        },
        "vehicles": len(config.vehicles),
        "devices": devices,
    }
