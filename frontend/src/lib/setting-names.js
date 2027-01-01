import { STRATEGIES } from "./strategies.js";
import { MODES } from "./device-modes.js";
import { decimal, locale, t } from "./i18n.js";

// Sections of the configuration, for settings without a name of their own below
const SECTIONS = {
  battery_costs: t("Verschleißkosten"),
  battery_modules: t("Speicher"),
  battery_overrides: t("Eingriff am Speicher"),
  battery_scenarios: t("Speicher-Szenarien"),
  charging: t("Laden"),
  control: t("Sunflow steuert"),
  device_catalog: t("Gerätedatenbank"),
  devices: t("Geräte"),
  disabled_devices: t("Ausgeschaltete Geräte"),
  dismissed_recommendations: t("Ausgeblendete Empfehlungen"),
  display: t("Anzeige"),
  feed_in: t("Einspeisevergütung"),
  forecast_planes: t("PV-Prognose"),
  house: t("Haus"),
  integration: t("Integration"),
  day_context: t("Besondere Tage"),
  learning_sources: t("Lernquellen"),
  load_plants: t("Zum Hausverbrauch dazugezählt"),
  mcp: t("MCP-Server"),
  measured_by: t("Messung durch ein anderes Gerät"),
  measurement_sources: t("Messquellen"),
  optimizer: t("Planung"),
  optimizer_settings: t("Optimierer"),
  overrides: t("Eingriff am Verbraucher"),
  planning: t("Verbraucher"),
  priorities: t("Priorität"),
  priority_conditions: t("Bedingungen der Priorität"),
  selected_vehicles: t("Gewähltes Fahrzeug"),
  setup_completed: t("Einrichtung abgeschlossen"),
  strategy_override: t("Vorübergehende Strategie"),
  tariff: t("Tarif"),
  vehicle_detection: t("Fahrzeugerkennung"),
  vehicles: t("Fahrzeuge"),
};

const FLEX = {
  strategy: t("Strategie"),
  target: t("Ziel"),
  target_max: t("Höchstes Ziel"),
  ready_by: t("Fertig bis (täglich)"),
  uses_battery: t("Strom aus dem Hausspeicher"),
  alternative_cost_ct: t("Preis der alternativen Wärmequelle"),
  legionella_c: t("Temperatur des Legionellenschutzes"),
  legionella_days: t("Tage zwischen zwei Durchheizungen"),
  heating_mode: t("Betrieb in der Heizperiode"),
  summer_mode: t("Betrieb außerhalb der Heizperiode"),
};

const under = (prefix, names) => Object.fromEntries(Object.entries(names).map(([key, name]) => [`${prefix}.${key}`, name]));

const NAMES = {
  "control.enabled": t("Sunflow steuert"),
  "control.devices": t("Gerät wird gesteuert"),
  "optimizer.strategy": t("Strategie des Hausspeichers (Standard)"),
  "optimizer.allow_grid_charge": t("Laden aus dem Netz"),
  "optimizer.wear_ct_per_kwh": t("Verschleißkosten Speicher"),
  "optimizer.max_soc_pct": t("Ladegrenze im Alltag"),
  "optimizer.max_soc_mode": t("Ladegrenze gilt"),
  "optimizer.poor_days_ahead": t("Tage im Voraus"),
  "optimizer.full_charge_every_days": t("Voll laden alle"),
  "optimizer.full_charge_grid_after_days": t("Spätestens nach … aus dem Netz"),
  "optimizer.high_soc_aging": t("Alterung bei hohem Ladestand"),
  "optimizer.high_soc_threshold_pct": t("Alterung: Schwelle"),
  "optimizer.high_soc_ct_per_kwh_h": t("Alterung: Kosten je kWh und Stunde"),
  "optimizer.backup_reserve": t("Notstrom-Reserve"),
  "optimizer.backup_reserve_pct": t("Notstrom-Reserve in Prozent"),
  "optimizer.backup_reserve_flexible": t("Bei sicherer Prognose unterschreiten"),
  "optimizer.backup_reserve_min_pct": t("Tiefster Stand in Prozent"),
  "optimizer.daily_consumption_kwh": t("Hausverbrauch pro Tag (Startwert)"),
  "optimizer.large_load_threshold_w": t("Großverbraucher ausklammern ab"),
  "optimizer.pv_learning": t("PV-Prognose an die Anlage anpassen"),
  "optimizer.pv_sun": t("PV-Prognose nach Sonnenstand korrigieren"),
  "optimizer.pv_risk": t("Unsichere PV-Prognose"),
  "optimizer.grid_friendly": t("Netzdienlich"),
  "optimizer.export_limit_w": t("Einspeisung möglichst unter"),
  "optimizer.import_limit_w": t("Netzbezug möglichst unter"),
  "optimizer.export_cap_w": t("Feste Einspeisegrenze"),
  "optimizer.grid_signal": t("Netzdienlich nach dem Börsenpreis"),
  "optimizer.grid_signal_pct": t("Gewicht des Börsenpreises"),
  "optimizer.weather_entity": t("Wetter für die Bewölkung"),
  "tariff.import_entity_id": t("Bezugspreis"),
  "tariff.fixed_price_ct": t("Arbeitspreis brutto"),
  "tariff.exchange_surcharge_ct": t("Aufschlag netto"),
  "tariff.exchange_vat_pct": t("Mehrwertsteuer"),
  "vehicles.capacity_wh": t("Akkukapazität (nutzbar)"),
  "vehicles.charge_efficiency_pct": t("Ladewirkungsgrad"),
  "vehicles.min_soc_pct": t("Mindestladestand"),
  "display.sites": t("Grundstück"),
  "display.menu": t("Hauptmenü"),
  "display.submenu": t("Untermenü der Bereiche"),
  "display.submenus": t("Untermenüs zusammengefasst"),
  "display.devices_together": t("Verbraucher und Wärmepumpen auf einer Seite"),
  "display.device_columns": t("Verbraucher und Wärmepumpen nebeneinander"),
  "display.hidden_areas": t("Ausgeblendete Bereiche"),
  "devices.learned": t("Gelernter Wert"),
  "devices.parameters": t("Kenndaten"),
  ...under("planning", FLEX),
  ...under("charging.flex", FLEX),
  ...under("charging.cards.flex", FLEX),
};

/** Name of a changed setting: its own, else that of the nearest level above with the technical rest. */
export function settingName(path) {
  const parts = path.split(".");
  for (let n = parts.length; n > 0; n--) {
    const name = NAMES[parts.slice(0, n).join(".")] ?? (n === 1 ? SECTIONS[parts[0]] : undefined);
    if (name) return n === parts.length ? name : `${name}: ${parts.slice(n).join(".")}`;
  }
  return path;
}

const CHOICES = {
  top: t("oben"),
  left: t("links"),
  always: t("immer"),
  unless_poor_days: t("außer vor Schlechtwetter-Tagen"),
  hold: t("Speicher halten"),
  self: t("Gerät regelt selbst"),
};
const UNITS = [["_ct_per_kwh", "ct/kWh"], ["_ct", "ct"], ["_pct", "%"], ["_kwh", "kWh"], ["_wh", "Wh"], ["_w", "W"], ["_days", t("Tage")]];
const moment = new Intl.DateTimeFormat(locale(), { dateStyle: "short", timeStyle: "short" });
const ISO_TIME = /^\d{4}-\d\d-\d\dT\d\d:\d\d/;

/** A stored value for people: words for choices and switches, units from the field's name. */
export function settingValue(value, path = "") {
  if (value === null || value === undefined || value === "") return t("nicht gesetzt");
  if (typeof value === "boolean") return value ? t("an") : t("aus");
  const field = path.slice(path.lastIndexOf(".") + 1);
  if (typeof value === "number") {
    const unit = UNITS.find(([end]) => field.endsWith(end))?.[1];
    return `${decimal(Math.round(value * 100) / 100)}${unit ? ` ${unit}` : ""}`;
  }
  if (Array.isArray(value)) return value.length ? value.map((v) => settingValue(v)).join(", ") : t("leer");
  if (typeof value === "object") {
    const parts = Object.entries(value).filter(([, v]) => v !== false);
    return parts.length
      ? parts.map(([k, v]) => (["strategy", "mode"].includes(k) ? settingValue(v, k) : v === true ? FIELD_NAMES[k] ?? k : `${FIELD_NAMES[k] ?? k} ${settingValue(v, k)}`)).join(", ")
      : t("leer");
  }
  if (ISO_TIME.test(value)) return moment.format(new Date(value));
  return (field === "strategy" ? STRATEGIES[value]?.label ?? MODES[value] : undefined) ?? CHOICES[value] ?? value;
}

const FIELD_NAMES = { until: t("bis"), target: t("Ziel"), paused: t("Pause"), until_done: t("bis Ladeende") };
