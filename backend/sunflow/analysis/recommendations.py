"""Recommendations: settings that the measured data or the plan suggest to change.

Each check looks at one aspect and returns at most one recommendation. A
recommendation has a stable id plus a fingerprint of its numbers: dismissing it
hides it until the numbers change noticeably.
"""

from dataclasses import asdict, dataclass, field
from datetime import UTC, date, tzinfo
import hashlib
from typing import Any

from sunflow.config.models import BATTERY_PRIORITY_ID, SunflowConfig
from sunflow.i18n import number, t
from sunflow.planning.plan import NO_DAILY_NEED, PlanResult, short_date
from sunflow.planning.pv_learning import PvCorrection
from sunflow.planning.pv_sun import PlaneSun

from .data_gaps import Gap, find_gaps
from .efficiency import EfficiencyEstimate

# Shadow data needed before load or PV deviations count
MIN_SHADOW_DAYS = 3
# Battery efficiency off by more than this (percentage points) from the counters
EFFICIENCY_GAP = 3.0
# Measured standby draw off by more than this (W) from the battery's setting
STANDBY_GAP_W = 10.0
# Own capacity of a battery off by more than this share from the measured one
CAPACITY_GAP = 0.05
# Hot water reheated per day above this temperature drop of the tank looks implausible
MAX_DAILY_DROP_K = 20
WATER_WH_PER_LITRE_KELVIN = 1.163


@dataclass(kw_only=True)
class Recommendation:
    """One suggestion; action, when present, can be applied by the UI with one click."""

    id: str
    severity: str  # "warn" or "info"
    title: str
    text: str
    action: dict[str, Any] | None = None
    fingerprint: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def _fingerprint(*values: Any) -> str:
    """Rounded numbers, so small fluctuations do not bring a dismissed hint back."""
    text = "|".join(f"{v:.0f}" if isinstance(v, float) else str(v) for v in values)
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def _pct(value: float) -> str:
    return number(value) + " %"


def battery_efficiency(
    config: SunflowConfig, estimates: dict[str, EfficiencyEstimate | None]
) -> list[Recommendation]:
    """The battery efficiency differs from what the energy counters show."""
    result = []
    for device in config.devices:
        estimate = estimates.get(device.id)
        current = device.parameters.get("efficiency_pct")
        # Only the counter based split: the overall round trip includes the standby draw and
        # would alternate with it by several points whenever the split is not possible
        if estimate is None or current is None or not estimate.plausible or estimate.conversion_round_trip is None:
            continue
        # As the settings show and offer it; the fingerprint below keeps whole points
        suggested = round(estimate.conversion_round_trip * 1000) / 10
        if abs(suggested - current) < EFFICIENCY_GAP:
            continue
        standby = (
            " "
            + t(
                "Der Eigenverbrauch der Batterie (etwa {watts} W) ist darin nicht enthalten – er hängt nicht vom Laden ab.",
                watts=f"{estimate.standby_w:.0f}",
            )
            if estimate.standby_w
            else ""
        )
        result.append(
            Recommendation(
                id=f"battery_efficiency:{device.id}",
                severity="warn",
                title=t(
                    "{name}: Wirkungsgrad {suggested} statt {current}",
                    name=device.name, suggested=_pct(suggested), current=_pct(current),
                ),
                text=t(
                    "Die Energiezähler zeigen für den Speicher {efficiency} im Zyklus ({cycles} Zyklen ausgewertet).{standby} Ein zu niedriger Wert lässt den Speicher schlechter aussehen, als er ist.",
                    efficiency=_pct(suggested), cycles=number(round(estimate.cycles, 1)), standby=standby,
                ),
                action={"type": "set_parameter", "device_id": device.id, "name": "efficiency_pct", "value": round(suggested, 1)},
                fingerprint=_fingerprint(round(suggested), round(current)),
            )
        )
    return result


def battery_standby(
    config: SunflowConfig, estimates: dict[str, EfficiencyEstimate | None]
) -> list[Recommendation]:
    """An own value for the battery's standby draw differs from the measured one (else it is learned)."""
    result = []
    for device in config.devices:
        estimate = estimates.get(device.id)
        current = device.parameters.get("standby_w")
        if current is None or estimate is None or not estimate.plausible or estimate.standby_w is None:
            continue
        suggested = round(estimate.standby_w / 5) * 5
        if abs(suggested - current) < STANDBY_GAP_W:
            continue
        result.append(
            Recommendation(
                id=f"battery_standby:{device.id}",
                severity="info",
                title=t("{name}: Eigenverbrauch {suggested} W statt {current} W", name=device.name, suggested=f"{suggested:.0f}", current=f"{current:.0f}"),
                text=t(
                    "Die Energiezähler zeigen, dass der Speicher auch im Leerlauf etwa {watts} W aus den Zellen zieht (BMS, Wandler). Ohne eigenen Wert lernt Sunflow ihn selbst; der Plan lädt ihn dann in günstigen Stunden vor, statt zum teuren Preis nachzuladen, wenn der Ladestand unter die Notstrom-Reserve rutscht.",
                    watts=f"{estimate.standby_w:.0f}",
                ),
                action={"type": "set_parameter", "device_id": device.id, "name": "standby_w", "value": suggested},
                fingerprint=_fingerprint(suggested, round(current)),
            )
        )
    return result


def battery_capacity(config: SunflowConfig) -> list[Recommendation]:
    """An own value for the battery's capacity differs from the measured one (else the measured one is used)."""
    result = []
    for device in config.devices:
        current, measured = device.parameters.get("capacity_wh"), device.learned.get("capacity_wh")
        if not current or measured is None or abs(measured - current) < CAPACITY_GAP * current:
            continue
        suggested = round(measured, -2)
        result.append(
            Recommendation(
                id=f"battery_capacity:{device.id}",
                severity="info",
                title=t(
                    "{name}: Kapazität {suggested} kWh statt {current} kWh",
                    name=device.name, suggested=number(round(suggested / 1000, 1)), current=number(round(current / 1000, 1)),
                ),
                text=t(
                    "So viel ist laut Energiezählern und Ladestand über mehrere Monate nutzbar. Der Plan rechnet mit deinem eigenen Wert. Setzt du ihn unter Geräte → Kenndaten zurück, folgt er der Messung von selbst.",
                ),
                action={"type": "set_parameter", "device_id": device.id, "name": "capacity_wh", "value": suggested},
                fingerprint=_fingerprint(round(suggested / 500), round(current)),
            )
        )
    return result


def missing_settings(config: SunflowConfig, latest: PlanResult | None) -> list[Recommendation]:
    """Consumers that cannot be planned for lack of a value."""
    result = []
    for info in latest.flex if latest else []:
        if info.reason == t(NO_DAILY_NEED):
            result.append(
                Recommendation(
                    id=f"daily_energy:{info.device_id}",
                    severity="warn",
                    title=t("{name}: Energiebedarf pro Tag fehlt", name=info.name),
                    text=t(
                        "Ohne Tagesbedarf plant Sunflow den Verbraucher nicht ein. Trage ein, wie viel er an einem typischen Tag braucht (Einstellungen → Geräte)."
                    ),
                    action={"type": "navigate", "view": "setup", "step": "devices"},
                )
            )
    for device in config.devices:
        if device.parameters.get("tank_l") and config.flex_of(device.id).alternative_cost_ct is None:
            result.append(
                Recommendation(
                    id=f"alternative_cost:{device.id}",
                    severity="warn",
                    title=t("{name}: Preis der üblichen Heizung fehlt", name=device.name),
                    text=t(
                        "Ohne ihn behandelt Sunflow das Warmwasser als Pflicht und heizt im Zweifel mit Netzstrom. Trage den Preis z. B. der Fernwärme in ct/kWh ein (Einstellungen → Verbraucher)."
                    ),
                    action={"type": "navigate", "view": "setup", "step": "consumers"},
                )
            )
    return result


def hot_water_demand(config: SunflowConfig) -> list[Recommendation]:
    """A daily hot water demand that would mean a very large temperature drop."""
    result = []
    for device in config.devices:
        litres, daily = device.parameters.get("tank_l"), device.parameters.get("daily_energy_wh")
        if not litres or not daily:
            continue
        drop = daily / (litres * WATER_WH_PER_LITRE_KELVIN)
        if drop > MAX_DAILY_DROP_K:
            result.append(
                Recommendation(
                    id=f"hot_water_demand:{device.id}",
                    severity="info",
                    title=t("{name}: {energy} kWh pro Tag prüfen", name=device.name, energy=number(daily / 1000)),
                    text=t(
                        "Das entspricht einer Abkühlung der {litres} l um etwa {drop} K pro Tag. Ist der Verbrauch geringer, plant Sunflow zu viel Warmwasser ein.",
                        litres=f"{litres:.0f}", drop=f"{drop:.0f}",
                    ),
                    action={"type": "navigate", "view": "setup", "step": "devices"},
                    fingerprint=_fingerprint(daily, litres),
                )
            )
    return result


def limits_cost_pv(config: SunflowConfig, latest: PlanResult | None) -> list[Recommendation]:
    """A priority limit on the battery keeps PV from a consumer that then uses its alternative."""
    if latest is None:
        return []
    result = []
    results = {r.name: r for r in latest.plan.flex}
    for info in latest.flex:
        device = config.device(info.device_id)
        planned = results.get(info.name)
        if device is None or planned is None or config.flex_of(device.id).alternative_cost_ct is None:
            continue
        limit = next(
            (c for c in config.valid_conditions(device.id) if c.device_id == BATTERY_PRIORITY_ID and c.min_pct >= 80),
            None,
        )
        if limit is None or planned.unmet_wh < 2000:
            continue
        result.append(
            Recommendation(
                id=f"limit_blocks_pv:{device.id}",
                severity="info",
                title=t("{name}: Grenze „ab Hausspeicher {pct} %“ kostet PV", name=device.name, pct=f"{limit.min_pct:.0f}"),
                text=t(
                    "Im aktuellen Plan deckt die übliche Heizung {energy} kWh, weil {name} erst ab {pct} % Hausspeicher PV bekommt. An Tagen, an denen der Speicher diesen Stand nicht erreicht (Winter), geht so keine PV ins Warmwasser. Eine niedrigere Grenze (z. B. 60 %) nutzt mehr PV direkt.",
                    energy=number(planned.unmet_wh / 1000), name=device.name, pct=f"{limit.min_pct:.0f}",
                ),
                action={"type": "navigate", "view": "control"},
                # The limit is what the hint is about; the energy changes with every plan
                fingerprint=_fingerprint(limit.min_pct),
            )
        )
    return result


def plan_worse_than_baseline(latest: PlanResult | None) -> list[Recommendation]:
    """The plan costs more than simple self-consumption; usually settings force it."""
    if latest is None or not latest.plan.slots:
        return []
    savings = latest.plan.savings
    if savings > -0.2:
        return []
    return [
        Recommendation(
            id="plan_worse",
            severity="info",
            title=t("Plan ist {amount} € teurer als reiner Eigenverbrauch", amount=number(abs(savings), 2)),
            text=t(
                "Das liegt meist an Vorgaben: Grenzen in der Priorität, „Nur PV“ ohne Speicher, Ladegrenze oder Vollladung. Sunflow hält sich daran, auch wenn es Geld kostet. Prüfe die Grenzen unter Steuerung."
            ),
            action={"type": "navigate", "view": "control"},
            # Back only when the plan gets clearly worse (steps of 5 €), not with every plan
            fingerprint=_fingerprint(float(int(abs(savings) // 5))),
        )
    ]


# Learned and set consumer values differing by more than this share
USAGE_DEVIATION = 0.3


def consumer_usage(config: SunflowConfig, latest: PlanResult | None) -> list[Recommendation]:
    """Own consumers whose measured use differs from the set daily energy or power."""
    result = []
    for device_id, usage in (latest.usages if latest else {}).items():
        device = config.device(device_id)
        if device is None:
            continue
        daily = device.parameters.get("daily_energy_wh")
        # 0 counts as not set, as in the plan
        if not daily or abs(usage.daily_wh / daily - 1) > USAGE_DEVIATION:
            result.append(
                Recommendation(
                    id=f"consumer_daily:{device_id}",
                    severity="info",
                    title=t("{name}: gemessen {energy} kWh pro Tag", name=device.name, energy=number(usage.daily_wh / 1000, 2)),
                    text=(
                        t("Aus {days} Tagen Leistungsmessung.", days=usage.days)
                        + " "
                        + (
                            t("Eingestellt sind {energy} kWh.", energy=number(daily / 1000, 2))
                            if daily
                            else t("Eingestellt ist nichts – die Planung nutzt bereits den gemessenen Wert.")
                        )
                    ),
                    action={"type": "set_parameter", "device_id": device_id, "name": "daily_energy_wh", "value": round(usage.daily_wh)},
                    fingerprint=_fingerprint(round(usage.daily_wh / 100), daily),
                )
            )
        power = device.parameters.get("max_power")
        # With power steps the measured mean mixes the steps (and on/off phases): no single power to take over
        if usage.running_w and power and not device.power_steps and abs(usage.running_w / power - 1) > USAGE_DEVIATION:
            result.append(
                Recommendation(
                    id=f"consumer_power:{device_id}",
                    severity="info",
                    title=t(
                        "{name}: läuft mit etwa {measured} W statt {power} W",
                        name=device.name, measured=f"{usage.running_w:.0f}", power=f"{power:.0f}",
                    ),
                    text=t("Die Planung reserviert die eingestellte Leistung; mit der gemessenen passt sie besser in den PV-Überschuss."),
                    action={"type": "set_parameter", "device_id": device_id, "name": "max_power", "value": round(usage.running_w)},
                    fingerprint=_fingerprint(round(usage.running_w / 50), power),
                )
            )
    return result


def pv_forecast(config: SunflowConfig, correction: PvCorrection | None, weather: list[dict[str, Any]]) -> list[Recommendation]:
    """PV forecast far off while learning is off, or no weather with cloud coverage."""
    result = []
    if correction and correction.days >= MIN_SHADOW_DAYS and not config.optimizer.pv_learning:
        if abs(correction.overall - 1) > 0.15:
            result.append(
                Recommendation(
                    id="pv_learning_off",
                    severity="warn",
                    title=t("PV-Prognose liegt bei {pct} % der Messung", pct=f"{correction.overall * 100:.0f}"),
                    text=t(
                        "Das Anpassen der PV-Prognose ist ausgeschaltet. Eingeschaltet plant Sunflow mit dem, was deine Anlage tatsächlich liefert."
                    ),
                    action={"type": "set_optimizer", "changes": {"pv_learning": True}},
                    # Steps of 10 %: the learned factor moves a little every day
                    fingerprint=_fingerprint(float(round(correction.overall * 10))),
                )
            )
    if weather and not any(w.get("cloud_coverage") for w in weather):
        result.append(
            Recommendation(
                id="weather_without_clouds",
                severity="info",
                title=t("Keine Wetter-Entität mit Bewölkung"),
                text=t(
                    "Mit stündlicher Bewölkung lernt Sunflow, wie stark die PV-Prognose bei Wolken danebenliegt. Open-Meteo (in Home Assistant enthalten) liefert sie."
                ),
            )
        )
    return result


def pv_soiling(planes: list[PlaneSun]) -> list[Recommendation]:
    """A plane delivers far less than expected for days: leaves, snow or dirt on the modules."""
    result = []
    for plane in planes:
        if plane.soiling is None:
            continue
        pct = plane.soiling["ratio"] * 100
        since = short_date(date.fromisoformat(plane.soiling["since"]))
        result.append(
            Recommendation(
                id=f"pv_soiling:{plane.key}",
                severity="warn",
                title=t("„{name}“ liefert seit {date} nur {pct} % des Erwarteten", name=plane.name, date=since, pct=f"{pct:.0f}")
                if plane.soiling_learned
                else t("„{name}“ liefert seit {date} nur {pct} % der Prognose", name=plane.name, date=since, pct=f"{pct:.0f}"),
                text=(
                    t("Gemessen gegen das, was die Fläche sonst bei diesem Sonnenstand und Wetter liefert.")
                    if plane.soiling_learned
                    else t("Für diese Fläche gibt es noch keine eigene Vergleichsbasis; stimmen Leistung und Ausrichtung in der Prognosequelle, liegt es an der Anlage.")
                )
                + " "
                + (
                    # Relearning would also drop the shading learned over the years
                    t("Laub, Schnee oder Schmutz auf den Modulen? Sunflow plant so lange mit der geringeren Leistung und lernt diese Tage nicht mit; liefert die Fläche wieder mehr (Wind, Regen, gesäubert), stellt es sich von selbst darauf ein.")
                    if plane.soiling_learned
                    else t("Laub, Schnee oder Schmutz auf den Modulen? Die Korrektur nach Uhrzeit stellt sich nach und nach darauf ein. Wurde die Fläche gesäubert, beschleunigt „Neu lernen ab heute“ unter Analyse → Lernen das.")
                ),
                action={"type": "navigate", "view": "analysis"},
                # Once per episode: leaves come and go in autumn
                fingerprint=_fingerprint(plane.soiling["since"]),
            )
        )
    return result


def _gap_text(gap: Gap) -> tuple[str, str, str]:
    """Title, what cannot be learned, and the settings page with the sensor."""
    pct = _pct(round(gap.share * 100))
    if gap.kind == "battery_soc" and gap.share == 1:
        return (
            t("{name}: Kein Ladestand des Speichers", name=gap.name),
            t("Entweder fehlt die Kapazität in den Kenndaten, dann kann Sunflow den Speicher weder planen noch auswerten. Oder es ist gar kein Speicher angeschlossen: Dann bietet die Seite des Geräts an, es ohne Speicher zu führen, sofern Sunflow dafür ein Profil hat."),
            "devices",
        )
    if gap.kind == "battery_soc":
        return (
            t("{name}: Ladestand fehlt in {pct} der Zeit", name=gap.name, pct=pct),
            t("Ohne ihn kann Sunflow den Speicher in dieser Zeit nicht zuverlässig planen und Kapazität und Eigenverbrauch schlechter messen."),
            "devices",
        )
    if gap.kind == "grid":
        return (
            t("Netzleistung fehlt in {pct} der Zeit", pct=pct),
            t("Ohne sie lernt Sunflow aus dieser Zeit weder den Verbrauch noch, was der Plan gebracht hat."),
            "site",
        )
    if gap.kind == "load":
        return (
            t("Hausverbrauch fehlt in {pct} der Zeit", pct=pct),
            t("Die Verbrauchsprognose lernt aus dieser Zeit nichts."),
            "site",
        )
    if gap.kind == "string":
        return (
            t("„{name}“: keine PV-Leistung in {pct} der hellen Zeit", name=gap.name, pct=pct),
            t("Ein String der Fläche meldet dann nichts oder 0 W. Sunflow kann das als fehlenden Ertrag lernen und die Fläche zu niedrig einplanen. Bei Schnee oder Abregelung ist das normal."),
            "devices",
        )
    if gap.kind == "vehicle_soc":
        return (
            t("{name}: Ladestand fehlt in {pct} der Zeit", name=gap.name, pct=pct),
            t("Ohne ihn lernt Sunflow nicht, wie viel das Auto unterwegs verbraucht, und schätzt den Ladebedarf ungenauer."),
            "vehicles",
        )
    return (
        t("Außentemperatur fehlt in {pct} der Zeit", pct=pct),
        t("Ohne sie lernt Sunflow aus dieser Zeit nicht, wie der Verbrauch von der Temperatur abhängt. Sie kommt aus der Wetter-Entität."),
        "sources",
    )


def data_gaps(gaps: list[Gap]) -> list[Recommendation]:
    """Sensors that leave the learning without values again and again."""
    result = []
    for gap in gaps:
        title, effect, step = _gap_text(gap)
        result.append(
            Recommendation(
                id=f"data_gap:{gap.kind}:{gap.key}",
                severity="warn",
                title=title,
                # Never a state of charge: the capacity or the battery is missing, not the sensor now and then
                text=effect if gap.kind == "battery_soc" and gap.share == 1
                else t("Aufzeichnung der letzten 14 Tage, Lücken an {days} Tagen.", days=gap.days) + " " + effect
                + " " + t("Prüfe in Home Assistant, ob der Sensor zeitweise nicht verfügbar ist."),
                action={"type": "navigate", "view": "setup", "step": step},
                # Steps of a quarter: the share moves a little every day
                fingerprint=_fingerprint(int(gap.share * 4)),
            )
        )
    return result


def build(
    config: SunflowConfig,
    latest: PlanResult | None,
    estimates: dict[str, EfficiencyEstimate | None],
    shadow_rows: list[dict[str, Any]],
    shadow_days: int,
    correction: PvCorrection | None,
    weather: list[dict[str, Any]],
    sun_planes: list[PlaneSun] | None = None,
    tz: tzinfo = UTC,
) -> list[dict[str, Any]]:
    """All recommendations that are not dismissed, warnings first."""
    found = [
        *battery_efficiency(config, estimates),
        *battery_standby(config, estimates),
        *battery_capacity(config),
        *missing_settings(config, latest),
        *limits_cost_pv(config, latest),
        *plan_worse_than_baseline(latest),
        *hot_water_demand(config),
        *consumer_usage(config, latest),
        *pv_forecast(config, correction, weather),
        *pv_soiling(sun_planes or []),
        *data_gaps(find_gaps(config, shadow_rows, tz)),
    ]
    dismissed = set(config.dismissed_recommendations)
    visible = [r for r in found if f"{r.id}#{r.fingerprint}" not in dismissed]
    visible.sort(key=lambda r: r.severity != "warn")
    return [asdict(r) for r in visible]
