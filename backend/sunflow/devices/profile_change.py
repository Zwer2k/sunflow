"""Moving a configured device to the other profile of its inverter when a battery is missing or was added."""

from typing import Any

from sunflow.config.models import SunflowConfig
from sunflow.i18n import t

from .discovery import Snapshot
from .profiles import ProfileLibrary
from .resolver import preview


def profile_change(
    library: ProfileLibrary, snapshot: Snapshot, ha_device_id: str, configured: str, found: str | None
) -> dict[str, str] | None:
    """The found profile and why it fits better; None unless the two differ in the battery only the device can tell."""
    if found is None or found == configured or configured not in library.profiles:
        return None
    old, new = library.profiles[configured], library.profiles[found]
    had, has = ("battery" in profile["capabilities"] for profile in (old, new))
    if old.get("match", {}).get("integration") != new["match"]["integration"] or had == has:
        return None
    # While the inverter does not answer, discovery assumes a battery: only a real state of charge tells one was added
    if has and not next((r.value for r in preview(new, snapshot, ha_device_id) if r.role == "battery_soc"), None):
        return None
    text = (
        t("Home Assistant meldet jetzt einen Speicher an diesem Wechselrichter, übernommen wurde er ohne.")
        if has
        else t("An diesem Wechselrichter ist offenbar kein Speicher angeschlossen: Home Assistant meldet keinen Ladestand oder genau 0 %. Übernommen wurde er mit Speicher.")
    )
    return {"profile": found, "text": text, "battery": "added" if has else "missing"}


def change_profile(config: SunflowConfig, device_id: str, profile: dict[str, Any]) -> None:
    """Give the device the profile; it keeps its id, name, tariff and history, but nothing the profile does not know."""
    device = next(d for d in [*config.devices, *config.disabled_devices] if d.id == device_id)
    device.profile, device.profile_version = profile["profile"], profile["version"]
    known = profile.get("parameters", {})
    device.parameters = {name: value for name, value in device.parameters.items() if name in known}
    device.learned = {name: value for name, value in device.learned.items() if name in known}
    device.role_overrides = {role: o for role, o in device.role_overrides.items() if role in profile["roles"]}
    # Another profile controls in another way: tested and switched on anew
    device.test_passed_at = None
    config.control.devices.pop(device_id, None)
    if "battery" not in profile["capabilities"]:
        for relation in (config.battery_modules, config.battery_costs, config.battery_overrides):
            relation.pop(device_id, None)
        config.measurement_sources = {
            quantity: source for quantity, source in config.measurement_sources.items()
            if source != device_id or not quantity.startswith("battery")
        }
