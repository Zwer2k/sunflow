"""Setup summary: what is configured and what is still missing."""

from dataclasses import dataclass, field
from typing import Any, Literal

from sunflow.config.models import SunflowConfig
from sunflow.devices.discovery import Snapshot
from sunflow.devices.resolver import preview
from sunflow.heat_pump.link import links_heat_pump
from sunflow.i18n import t

# Wizard step indices the UI links to
# Settings areas the UI opens for an issue
STEP_DEVICES = "devices"
STEP_PARAMETERS = "devices"
STEP_DEVICE_TEST = "test"
STEP_SITE = "site"
STEP_SOURCES = "sources"

# Defaults that come from register ranges, not from the device data sheet
DEFAULTS_TO_CONFIRM = ("max_charge", "max_discharge")


@dataclass(frozen=True, kw_only=True)
class Issue:
    """Something to fix (error) or check (warning, info) before planning."""

    level: Literal["error", "warning", "info"]
    step: str
    message: str


@dataclass(kw_only=True)
class SetupSummary:
    """Overview for the last wizard step."""

    devices: list[dict[str, Any]] = field(default_factory=list)
    tariff: str | None = None
    fixed_price_ct: float | None = None
    forecast_planes: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    completed: bool = False

    @property
    def can_complete(self) -> bool:
        """Return True if no error blocks finishing the setup."""
        return not any(i.level == "error" for i in self.issues)


def with_newer_profile(config: SunflowConfig, profiles: dict[str, dict[str, Any]]) -> list[str]:
    """Devices added with another version of their profile; heat pumps are checked by their link."""
    return [
        d.id for d in config.devices
        if (profile := profiles.get(d.profile)) and d.profile_version != profile["version"] and not links_heat_pump(profile)
    ]


def values_not_found(config: SunflowConfig, profiles: dict[str, dict[str, Any]], snapshot: Snapshot) -> dict[str, list[str]]:
    """What the current profile needs and Home Assistant does not have, by device added with another version of it."""
    missing = {}
    for device_id in with_newer_profile(config, profiles):
        device = config.device(device_id)
        overrides = {role: o.model_dump() for role, o in device.role_overrides.items()}
        roles = preview(profiles[device.profile], snapshot, device.ha_device_id, overrides)
        if names := [r.role for r in roles if r.missing and not r.optional]:
            missing[device_id] = names
    return missing


def build_summary(
    config: SunflowConfig,
    profiles: dict[str, dict[str, Any]],
    link_status: dict[str, dict[str, Any]] | None = None,
    heat_pump_notes: list[str] | None = None,
    backup_error: str | None = None,
    missing_values: dict[str, list[str]] | None = None,
) -> SetupSummary:
    """Collect configured items and open issues.

    link_status: whether heat pumps are found, reachable and compatible, by device id
    (HeatPumpLinks.status); heat_pump_notes: heat pumps whose set value someone else writes
    (design/heat_pump.md, 12); missing_values: see values_not_found.
    """
    summary = SetupSummary(
        tariff=config.tariff.import_entity_id,
        fixed_price_ct=config.tariff.fixed_price_ct,
        completed=config.setup_completed,
    )
    names = {d.id: d.name for d in config.devices}
    if not config.devices:
        summary.issues.append(
            Issue(level="error", step=STEP_DEVICES, message=t("Es ist noch kein Gerät übernommen."))
        )

    pv_plants = []
    for device in config.devices:
        profile = profiles.get(device.profile)
        if profile is None:
            summary.issues.append(
                Issue(level="error", step=STEP_DEVICES, message=t("{name}: Profil {profile} fehlt.", name=device.name, profile=device.profile))
            )
            continue
        capabilities = profile["capabilities"]
        if missing := (missing_values or {}).get(device.id):
            summary.issues.append(
                Issue(
                    level="warning",
                    step=STEP_DEVICES,
                    message=t(
                        "{name}: Das Geräteprofil wurde erweitert, in Home Assistant fehlt dafür: {values}. Bitte prüfen, ob die Entitäten dort deaktiviert sind.",
                        name=device.name, values=", ".join(missing),
                    ),
                )
            )
        if (link := (link_status or {}).get(device.id)) is not None:
            summary.issues.extend(_link_issues(device.name, link))
        summary.devices.append(
            {
                "id": device.id,
                "name": device.name,
                "profile": device.profile,
                "capabilities": capabilities,
                "parameters": device.parameters,
                "feed_in": feed_in.model_dump() if (feed_in := config.feed_in.get(device.id)) else None,
                "measured_by": names.get(link.device_id) if (link := config.measured_by.get(device.id)) else None,
                "overrides": sorted(device.role_overrides),
            }
        )
        params = profile.get("parameters", {})
        unconfirmed = [p for p in DEFAULTS_TO_CONFIRM if p in params and p not in device.parameters]
        if unconfirmed:
            summary.issues.append(
                Issue(
                    level="warning",
                    step=STEP_PARAMETERS,
                    message=t("{name}: Lade-/Entladeleistung ist nur eine Vorgabe – bitte mit dem Datenblatt abgleichen.", name=device.name),
                )
            )
        if "pv" in capabilities:
            pv_plants.append(device)
            if (feed_in := config.feed_in.get(device.id)) is None or feed_in.rate_ct_per_kwh is None:
                summary.issues.append(
                    Issue(level="warning", step=STEP_SOURCES, message=t("{name}: Einspeisevergütung fehlt.", name=device.name))
                )
        if {"battery_window", "battery_control"} & set(capabilities) and device.test_passed_at is None:
            summary.issues.append(
                Issue(
                    level="info",
                    step=STEP_DEVICE_TEST,
                    message=t("{name}: Gerätetest steht noch aus – Steuerung ist noch nicht bestätigt.", name=device.name),
                )
            )

    measuring = [
        d for d in config.devices if "pv_ext" in profiles.get(d.profile, {}).get("capabilities", [])
    ]
    for device in pv_plants:
        capabilities = profiles[device.profile]["capabilities"]
        if measuring and "battery" not in capabilities and device.id not in config.measured_by:
            summary.issues.append(
                Issue(
                    level="warning",
                    step=STEP_SITE,
                    message=t("{name}: Nicht festgelegt, ob ein anderes Gerät diese Anlage als PV extern misst.", name=device.name),
                )
            )

    for device in [d for devices in config.set_aside.values() for d in devices]:
        summary.issues.append(
            Issue(
                level="warning",
                step=STEP_DEVICES,
                message=t(
                    "{name}: Profil {profile} gibt es in dieser Version nicht – das Gerät bleibt unberücksichtigt; bei Bedarf neu übernehmen.",
                    name=device.name, profile=device.profile,
                ),
            )
        )
    summary.issues.extend(Issue(level="warning", step=STEP_DEVICES, message=note) for note in heat_pump_notes or [])
    if backup_error:
        summary.issues.append(Issue(level="warning", step=STEP_DEVICES, message=t(
            "Vor dem Update ließ sich keine Kopie der Aufzeichnung anlegen ({error}); umgestellt wurde trotzdem. Zur vorigen Version zurück geht deshalb nicht.",
            error=backup_error,
        )))
    notes = config.migration_notes
    if notes.removed_heat_pumps and not any("heat_pump" in (profiles.get(d.profile) or {}).get("capabilities", []) for d in config.devices):
        summary.issues.append(Issue(level="warning", step=STEP_DEVICES, message=t(
            "Die frühere Wärmepumpen-Steuerung gibt es nicht mehr: {names} wurde entfernt. Die Wärmepumpe bitte neu übernehmen; die vorige Konfiguration liegt in config.v4.json.",
            names=", ".join(notes.removed_heat_pumps),
        )))
    for rod in notes.paused_rods:
        if rod in names and config.control.devices.get(rod) is False:
            summary.issues.append(Issue(level="warning", step=STEP_DEVICES, message=t(
                "{name}: Sunflow steuert den Heizstab nicht mehr, weil seine Jahreszeit-Modi mit der früheren Wärmepumpen-Steuerung entfallen sind. Bitte seine Strategie prüfen und unter Steuerung wieder einschalten.",
                name=names[rod],
            )))

    if config.tariff.import_entity_id is None and config.tariff.fixed_price_ct is None:
        summary.issues.append(
            Issue(
                level="warning",
                step=STEP_SOURCES,
                message=t("Kein Bezugspreis angegeben – Sunflow optimiert dann nur auf Eigenverbrauch."),
            )
        )

    assigned = {p.device_id for p in config.forecast_planes if p.device_id}
    summary.forecast_planes = [
        # Unassigned planes are fine: the same roof may exist at several providers
        {"name": p.display_name, "plant": names.get(p.device_id) if p.device_id else None}
        for p in config.forecast_planes
    ]
    if pv_plants and not assigned:
        summary.issues.append(
            Issue(
                level="warning",
                step=STEP_SOURCES,
                message=t("Keine PV-Prognose zugeordnet – die Planung kann PV-Erträge dann nicht vorhersehen."),
            )
        )
    else:
        for device in pv_plants:
            if device.id not in assigned:
                summary.issues.append(
                    Issue(level="warning", step=STEP_SOURCES, message=t("{name}: Keine Prognosefläche zugeordnet.", name=device.name))
                )
    return summary


def _link_issues(name: str, link: dict[str, Any]) -> list[Issue]:
    """Issues of a heat pump's link (design/heat_pump_device.md, 1.3)."""
    required = [p["reason"] for p in link["problems"] if not p["optional"]]
    optional = [p["reason"] for p in link["problems"] if p["optional"]]
    issues = []
    match link["status"]:
        case "incompatible":
            reasons = "; ".join(required)
            issues.append(Issue(level="error", step=STEP_DEVICES, message=t("{name}: nicht kompatibel – {reasons}", name=name, reasons=reasons)))
        case "not_found":
            issues.append(Issue(level="error", step=STEP_DEVICES, message=t("{name}: Home-Assistant-Gerät nicht gefunden – bitte neu übernehmen.", name=name)))
        case "unavailable":
            issues.append(Issue(level="info", step=STEP_DEVICES, message=t("{name}: Gerät nicht erreichbar – wird geprüft, sobald es wieder da ist.", name=name)))
        case "pending":
            issues.append(Issue(level="info", step=STEP_DEVICES, message=t("{name}: wird noch geprüft.", name=name)))
    if optional:
        issues.append(
            Issue(level="warning", step=STEP_DEVICES, message=t("{name}: optionale Funktionen fehlen – {reasons}", name=name, reasons="; ".join(optional)))
        )
    return issues
