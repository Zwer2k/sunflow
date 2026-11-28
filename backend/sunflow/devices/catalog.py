"""The devices Sunflow supports, built from the profiles, with what this Home Assistant has of them.

Every profile names its device (name, name_en), where its connection comes from (source: a core
or HACS integration with its repository, Sunflow itself, or entities chosen by hand) and how far it
is tested (verified). The list shows that per device class, and whether the integration is
installed here and the profile in use.
"""

from typing import Any

from .discovery import Snapshot
from .profiles import ProfileLibrary, controls_battery

INTEGRATION_KINDS = ("core", "hacs")
# Order of the classes in the list; loads with a heat pump control are heat pumps
CLASSES = ("inverters", "batteries", "meters", "loadpoints", "heat_pumps", "loads", "vehicles", "optimizers", "battery_modules")


def _class(library: ProfileLibrary, profile_id: str, profile: dict[str, Any]) -> str:
    folder = library.classes.get(profile_id, "loads")
    return "heat_pumps" if folder == "loads" and "heat_pump" in profile.get("capabilities", []) else folder


def features(profile: dict[str, Any]) -> list[str]:
    """What Sunflow does with the device, as fixed names the UI labels."""
    result = []
    if profile.get("roles") or profile.get("values"):
        result.append("measure")
    # Sub-device and vehicle profiles have no capabilities
    if "capabilities" in profile and controls_battery(profile):
        result.append("battery_control")
    for section, name in (
        ("pv_limit", "pv_limit"), ("charge_control", "charge"), ("phase_switch", "phase_switch"),
        ("heat_pump_control", "heat_pump_control"), ("control", "vehicle_commands"),
    ):
        if section in profile:
            result.append(name)
    return result


def source_url(profile: dict[str, Any]) -> str | None:
    """Where the integration is described: its GitHub repository (HACS) or its Home Assistant page (core)."""
    source = profile.get("source", {})
    if source.get("kind") == "hacs" and source.get("repo"):
        return f"https://github.com/{source['repo']}"
    if source.get("kind") == "core" and (integration := profile.get("match", {}).get("integration")):
        return f"https://www.home-assistant.io/integrations/{integration}"
    return None


def catalog(library: ProfileLibrary, snapshot: Snapshot, used: set[str]) -> list[dict[str, Any]]:
    """Every supported device: class, names, source, tests, features and its status here.

    Status: "used" (a device or car of this profile is taken over), "installed" (the integration
    runs here, nothing taken over), "missing" (the integration is not installed) or "available"
    (Sunflow connects itself or by entities chosen by hand: nothing to install).
    """
    installed = {entry["domain"] for entry in snapshot.entries}
    groups = [
        *((_class(library, p, spec), p, spec) for p, spec in library.profiles.items()),
        *(("vehicles", p, spec) for p, spec in library.vehicles.items()),
        *(("optimizers", p, spec) for p, spec in library.optimizers.items()),
        *(("battery_modules", p, spec) for p, spec in library.battery_modules.items()),
    ]
    result = []
    for kind, profile_id, profile in groups:
        source = profile.get("source", {"kind": "manual"})
        integration = profile.get("match", {}).get("integration")
        if profile_id in used:
            status = "used"
        elif source["kind"] not in INTEGRATION_KINDS:
            status = "available"
        else:
            status = "installed" if integration in installed else "missing"
        result.append({
            "profile": profile_id,
            "class": kind,
            "name": profile.get("name", profile_id),
            "name_en": profile.get("name_en"),
            "integration": integration if source["kind"] in INTEGRATION_KINDS else None,
            "integration_name": snapshot.integration_names.get(integration or "") if integration else None,
            "source": source["kind"],
            "repo": source.get("repo"),
            "url": source_url(profile),
            "verified": profile.get("verified", {}),
            "features": features(profile),
            "status": status,
        })
    result.sort(key=lambda e: (CLASSES.index(e["class"]) if e["class"] in CLASSES else len(CLASSES), e["name"].lower()))
    return result
