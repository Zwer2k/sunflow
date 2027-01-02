import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { api } from "../lib/api.js";
import { fromDisplay, toDisplay } from "../lib/format.js";
import "../components/picker.js";
import { SOURCES, STATUS } from "../components/catalog.js";
import { confirmDialog } from "../components/dialog.js";
import { decimal, lang, locale, t } from "../lib/i18n.js";
import { lineChart, SERIES_COLORS } from "../components/charts.js";
import { chainDiagram, diagramStyles, historyChart, holdCurveChart, marginGauge, plantDiagram, previewChart, trendChart } from "../components/heat-pump-diagrams.js";
import { toggleSheet } from "../lib/display-toggles.js";
import { uiSheet } from "../lib/ui.js";
import { isOpen, setOpen } from "../lib/collapse.js";
import { controlChanged } from "../lib/control-store.js";
import { pageLink } from "../lib/control-status.js";
import { keepFocus } from "../lib/focus.js";

/** Values of the house model outside what is physically possible (design 14.1). */
const HOUSE_VALUE_NAMES = () => ({
  transfer: t("Übergang Wasser → Haus noch nicht sicher gemessen"), loss: t("Wärmeverlust"), storage: t("Wärmespeicher"),
  tau: t("Zeitkonstante"), gains: t("Gewinne"),
});
// Where the outside temperature comes from (house.outside_source); a function so the texts follow the language
const OUTSIDE_SOURCES = () => ({
  auto: t("automatisch (eigener Sensor, sonst Wärmepumpe)"),
  heat_pump: t("Wärmepumpe: Außentemperatur"),
  heat_pump_unit: t("Wärmepumpe: Außengerät (TA2)"),
  learning_source: t("eigener Sensor (Lernquelle)"),
});
// Type of the heating surfaces (house.heating_surface): start value of the heating curve's exponent n
const SURFACES = () => ({
  underfloor: t("Fußbodenheizung"),
  mixed: t("gemischt (Fußboden und Heizkörper)"),
  radiator: t("Heizkörper"),
});
// Fast change of a room (house.fast_change, design/heat_pump.md 6): start values and allowed ranges
// [low, high, whole number] as in the backend (heat_pump/defaults.py)
const FAST_CHANGE_DEFAULTS = { start_k: 0.8, start_min: 20, settle_k: 0.5, settle_min: 30, max_h: 2 };
const FAST_CHANGE_RANGES = {
  start_k: [0.2, 5, false], start_min: [5, 120, true], settle_k: [0.1, 5, false], settle_min: [10, 180, true], max_h: [0.5, 12, false],
};
// Where the start slope of the heating curve comes from (design/heat_pump.md, 8)
const SLOPE_SOURCES = () => ({ heat_pump: t("aus der Wärmepumpe gelesen"), surface: t("Startwert des Heizflächentyps"), user: t("eingestellt"), learned: t("aus dem Gelernten übernommen") });
// Status of the latest values; refreshed while the view is open
const STATUS_EVERY_MS = 60_000;
// Days the counts of the writes Sunflow would have caused cover
const WRITES_DAYS = 7;
// Hours the history can show, and how often it is read again (its rows are 5 minute means)
const HISTORY_HOURS = [6, 24, 72];
const HISTORY_EVERY_MS = 5 * 60_000;
/** Name of a value Sunflow writes, from the heat pump's profile (e.g. "Max T-Vorlauf", "T Soll Z1"). */
const label = (device, role = "max_flow_setpoint") => device?.labels?.[role] ?? ({
  max_flow_setpoint: t("Stellwert der Wärmepumpe"), heating_curve_slope: t("Steilheit der Heizkurve"), curve_room_setpoint: t("Raum-Soll der Heizkurve"),
})[role];
/** A temperature or kelvin value with one decimal; "–" when unknown. */
const one = (v) => (v == null || !Number.isFinite(Number(v)) ? "–" : decimal(Number(v).toFixed(1)));
/** A temperature without ",0" when it is whole (limits). */
const whole = (v) => (v != null && Number.isInteger(Number(v)) ? String(v) : one(v));
/** A signed difference in kelvin. */
const signed = (v) => (v == null ? "–" : `${signedNumber(v)} K`);
/** A signed number with one decimal. */
const signedNumber = (v) => (v == null ? "–" : `${Number(Number(v).toFixed(1)) >= 0 ? "+" : "−"}${decimal(Math.abs(v).toFixed(1))}`);
/** A number with two decimals (slope). */
const two = (v) => (v == null || !Number.isFinite(Number(v)) ? "–" : decimal(Number(v).toFixed(2)));
// What the protection layer is doing (design/heat_pump.md, 11)
const GUARD_PHASES = () => ({
  idle: t("Kompressor aus, keine Wärme nötig"),
  off: t("Kompressor aus: wartet auf Wiederanlauf"),
  restart: t("Wiederanlauf"),
  hot_water: t("Warmwasser: nichts schreiben"),
  defrost: t("Abtauen: nichts schreiben"),
  starting: t("nach dem Start: abwarten"),
  running: t("Heizbetrieb"),
  blocked: t("Sperre: Wärmepumpe aus"),
  inactive: t("schreibt nicht"),
});
// Classes of a compressor stop (learned.py)
const STOP_KINDS = () => ({
  unexplained: t("ungeklärt"),
  own_setpoint: t("eigener Soll der Wärmepumpe"),
  defrost: t("Abtauen"),
  hot_water: t("Warmwasser"),
  block: t("Sperre"),
  other: t("andere Aktivität"),
  pending: t("noch offen"),
});
// Reasons of a write Sunflow would cause
const WRITE_REASONS = () => ({
  normal: t("normal"),
  start: t("Wiederanlauf"),
  track: t("Nachführen"),
  block_on: t("Sperre an"),
  block_off: t("Sperre aus"),
  room_warm: t("ausgeschaltet"),
  handed_back: t("zurückgegeben"),
  manual: t("manuell"),
  foreign: t("von außen geändert"),
});
// Why a value waits (write layer, 12) or a "write now" lapsed
const HELD = () => ({
  spacing: t("Mindestabstand"),
  budget: t("Budget erschöpft"),
  not_active: t("Regeln nicht eingeschaltet (nur Lernen)"),
  nothing_pending: t("kein ausstehender Wert"),
  inactive: t("kein gültiger Zustand zum Schreiben"),
  failed: t("Schreiben fehlgeschlagen (siehe Journal)"),
});
// Which limit of the budget holds a value back (12)
const BUDGET_LIMITS = () => ({
  day: t("Tagesbudget erschöpft"),
  emergency: t("Notkontingent erschöpft"),
  hour: t("Höchstzahl je Stunde erreicht"),
});
// Why the block would be set
const BLOCK_REASONS = () => ({
  room_warm: t("Raum deutlich über dem Ziel"),
  foreign: t("nicht von Sunflow gesetzt"),
});
// Limits the flow target reached (10)
const LIMITS = () => ({
  limit_max: t("Stellwert an der Obergrenze"),
  limit_min: t("Stellwert an der Untergrenze"),
  curve_end: t("Heizkurve der Wärmepumpe am Ende ihres Bereichs"),
  protect: t("Abschaltgrenze hält den Stellwert über dem Vorlauf-Ziel"),
  self_limited: t("Wärmepumpe begrenzt den Vorlauf selbst"),
});
const VALUE_SOURCES = () => ({ start: t("Startwert"), learned: t("gelernt") });
/** Why Sunflow would write nothing, in words. */
function inactiveText(reason) {
  const fixed = {
    mode_off: t("Modus Aus"),
    unusable: t("Gerät nicht erreichbar oder passt nicht"),
    fault: t("Störung"),
    tv_missing: t("Vorlauf unbekannt"),
    setpoint_missing: t("Stellwert in der Wärmepumpe unbekannt"),
    heating_limit: t("über der Heizgrenze der Wärmepumpe"),
    not_learned: t("lernt noch: Schwankung des Vorlaufs und überstandener Abstand sind noch nicht gemessen (etwa eine Stunde Dauerlauf)"),
  }[reason];
  if (fixed) return fixed;
  if (reason.startsWith("strategy_")) return t("Strategie: {state}", { state: STRATEGIES()[reason.slice(9)] ?? reason.slice(9) });
  return frozenText(reason);
}
// Canonical states (design/heat_pump.md, section 4)
const PROGRAMS = () => ({
  heating: t("Heizen"), summer: t("Sommer"), standby: t("Bereitschaft"), cooling: t("Kühlen"), unknown: t("unbekannt"),
});
// Operating modes of the heat pump as its entity names them (witterungsgeführt only "Heizen" is regulated, 5.1)
const PROGRAM_KEYS = () => ({
  lowering: t("Absenken"), automatic_1: t("Automatik 1"), automatic_2: t("Automatik 2"),
});
const ACTIVITIES = () => ({
  heating: t("Heizen"), hot_water: t("Warmwasser"), defrost: t("Abtauen"), idle: t("Bereitschaft"), cooling: t("Kühlen"), unknown: t("unbekannt"),
});
const STRATEGIES = () => ({ fixed: t("Fest"), weather: t("Witterungsgeführt"), unknown: t("unbekannt") });
const LINK = () => ({
  compatible: t("verbunden, passt"), incompatible: t("passt nicht"), unavailable: t("nicht erreichbar"), pending: t("wird geprüft"),
  not_found: t("Gerät nicht gefunden"),
});
/** Why control and learning are frozen, in words; unknown reasons as their key. */
function frozenText(reason) {
  const fixed = {
    unusable: t("Gerät nicht erreichbar oder passt nicht"),
    bypass: t("Bypass-Ventil offen"),
    bypass_missing: t("Bypass-Ventil unbekannt"),
    bypass_settling: t("Bypass-Ventil beruhigt sich"),
    after_hot_water: t("Nachlauf nach Warmwasser"),
    after_defrost: t("Nachlauf nach Abtauen"),
    after_unknown: t("Nachlauf nach Neustart"),
    blocked: t("Raumthermostat-Sperre aktiv"),
    blocked_unknown: t("Raumthermostat-Sperre unbekannt"),
    fault: t("Störung"),
    error_missing: t("Fehlercode unbekannt"),
    setpoint_missing: t("Vorlauf-Soll unbekannt"),
    rooms_missing: t("keine aktuellen Raumtemperaturen"),
    ventilation: t("schnelle Änderung erkannt"),
    strategy_unknown: t("Strategie unbekannt"),
    no_sample: t("keine Messwerte"),
    mode_off: t("Modus Aus"),
    heating_limit: t("über der Heizgrenze der Wärmepumpe"),
  }[reason];
  if (fixed) return fixed;
  if (reason.startsWith("program_")) {
    const key = reason.slice(8);
    return t("Programm: {state}", { state: PROGRAMS()[key] ?? PROGRAM_KEYS()[key] ?? key });
  }
  if (reason.startsWith("activity_")) return t("Aktivität: {state}", { state: ACTIVITIES()[reason.slice(9)] ?? reason.slice(9) });
  return reason;
}

// Why the set value is not the flow target now (guard.wait: protection layer and write layer, design 11, 12)
const WAITS = () => ({
  inactive: t("schreibt nicht"),
  blocked: t("Sperre"),
  busy: t("Warmwasser/Abtauen"),
  off: t("Kompressor aus"),
  starting: t("nach dem Start"),
  not_valid: t("kein gültiger Heizbetrieb"),
  self_limited: t("Wärmepumpe begrenzt den Vorlauf selbst"),
  spacing: t("Mindestabstand"),
  budget: t("Budget"),
  failed: t("Schreiben fehlgeschlagen"),
  deadband: t("Abweichung ≤ Totzone"),
});
/** Why the set value waits, with the time it ends (short for the chain, long for the detail). */
function waitText(wait, time, long = false) {
  if (!wait) return null;
  const reason = WAITS()[wait.reason] ?? wait.reason;
  const causes = wait.reason === "not_valid" ? (wait.causes ?? []).map(frozenText)
    : wait.reason === "inactive" ? (wait.causes ?? []).map(inactiveText)
    : wait.reason === "blocked" ? (wait.causes ?? []).map((c) => BLOCK_REASONS()[c] ?? c)
    : wait.reason === "busy" ? (wait.causes ?? []).map((c) => ACTIVITIES()[c] ?? c) : [];
  const what = long && causes.length ? `${reason}: ${causes.join(", ")}` : reason;
  return wait.until ? t("wartet bis {time} ({what})", { time: time(wait.until), what }) : t("wartet ({what})", { what });
}

// Why writing for real cannot be switched on (api/heat_pump.py, writing_refused)
const WRITING_REFUSED = () => ({
  incompatible: t("Wärmepumpe nicht kompatibel oder nicht erreichbar"),
  no_sample: t("noch keine Messwerte"),
  strategy: t("HK Funktion nicht auf Fest"),
});
/** Why the API refused a change, in words where it names the reason by a key. */
const refused = (err) => ({
  ...HELD(), ...WRITING_REFUSED(),
  no_value: t("keine Steilheit aus der Wärmepumpe lesbar"),
  nothing_learned: t("noch nichts gelernt"),
  slope_range: t("Steilheit außerhalb des erlaubten Bereichs"),
  point_range: t("Punkt außerhalb des erlaubten Bereichs"),
}[err.reason] ?? err.message);

/** The heat pump, shown in parts on the pages where they belong (design/heat_pump.md 16); the attribute "part"
 * picks one:
 * - "control" (Steuerung): what happens now, mode, room setpoint and the history per heat pump;
 * - "plan" (Planung, room heating): the margin of the planning and whether it uses the house model;
 * - "analysis" (Analyse, learning): heating curve, the house in sentences, how far Sunflow lowers, control chain,
 *   plant, writing and protection, compressor stops, values of the house, details and start values of the curve;
 * - "settings" (Einstellungen, default): rooms, fast change, house, presence and the limits of the set value.
 * Explanations carry the class "help" (shown or hidden with the "?" of the menu bar).
 * The attribute "device" (a Sunflow device id) shows one heat pump only, on the page of that device. */
class SunflowHeatPump extends LitElement {
  static properties = {
    part: { type: String },
    device: { type: String },
    _candidates: { state: true },
    _supported: { state: true },
    _house: { state: true },
    _houseEdit: { state: true },
    _houseModel: { state: true },
    _status: { state: true },
    _writes: { state: true },
    _history: { state: true },
    _hours: { state: true },
    _selected: { state: true },
    _open: { state: true },
    _limitsEdit: { state: true },
    _deadband: { state: true },
    _curveEdit: { state: true },
    _curve: { state: true },
    _curvePending: { state: true },
    _preview: { state: true },
    _previewDays: { state: true },
    _writeNow: { state: true },
    _climateBusy: { state: true },
    _error: { state: true },
    _busy: { state: true },
  };

  constructor() {
    super();
    this.part = "settings";
    this.device = null;
    this._candidates = null;
    // Heat pumps Sunflow supports, read only while none is set up; [] when the list is not available
    this._supported = null;
    this._house = null;
    this._houseEdit = null;
    this._houseModel = null;
    this._status = null;
    this._writes = {};
    // Per heat pump: rows and events of the last hours, and when they were read
    this._history = {};
    this._historyAt = {};
    // Per heat pump: the preview of the heating curve, the days it covers and the request it answers
    this._preview = {};
    this._previewDays = {};
    this._previewKey = {};
    this._previewTimer = null;
    this._hours = HISTORY_HOURS[1];
    // Per heat pump: the block of the control chain whose details show
    this._selected = {};
    // Bumped when a section opens or closes (the state itself is in lib/collapse.js)
    this._open = 0;
    // Per heat pump the range of the set value being edited: { min, max } as typed
    this._limitsEdit = {};
    // Per heat pump the deadband of writing with what each choice would have caused (read once per visit)
    this._deadband = {};
    this._curveEdit = {};
    // Per heat pump: the hold curve for its chart, when it was read, and the handles moved but not saved yet
    this._curve = {};
    this._curveAt = {};
    this._curvePending = {};
    // Per heat pump: "write now" sent, waiting for the next tick
    this._writeNow = {};
    this._climateBusy = false;
    this._timer = null;
    this._error = null;
    this._busy = false;
  }

  connectedCallback() {
    super.connectedCallback();
    this._load();
    this._timer = setInterval(() => this._loadStatus(), STATUS_EVERY_MS);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    clearInterval(this._timer);
    this._timer = null;
  }

  async _loadStatus() {
    try {
      this._status = await api.heatPumpStatus();
      // A "write now" is done once the tick ran: then its result shows instead of "being written"
      const waiting = Object.keys(this._writeNow).filter((id) =>
        this._status.devices?.find((d) => d.id === id)?.state?.flow?.guard?.write_now?.requested_at != null);
      this._writeNow = Object.fromEntries(waiting.map((id) => [id, true]));
    } catch (err) {
      this._status = { error: err.message, devices: [], house: null };
    }
    if (this.part === "settings" && this._withoutHeatPump() && this._supported === null) this._loadSupported();
    if (this._houseModel === null && this._needs("house_model")) this._loadHouseModel();
    if (this._needs("writes")) this._loadWrites();
    if (this._needs("history")) this._loadHistory();
    if (this._needs("curves")) this._loadCurves();
    if (this._needs("deadband")) this._loadDeadband();
  }

  /** The deadband of every heat pump with its choices; once, it covers whole days only. */
  async _loadDeadband(force = false) {
    for (const device of this._status?.devices ?? []) {
      if (!force && this._deadband[device.id]) continue;
      try {
        this._deadband = { ...this._deadband, [device.id]: await api.heatPumpDeadband(device.id) };
      } catch (err) {
        this._deadband = { ...this._deadband, [device.id]: { error: err.message } };
      }
    }
  }

  /** What the shown part reads besides the status. */
  _needs(what) {
    return {
      house_model: ["plan", "analysis"],
      writes: ["analysis"],
      history: ["control", "analysis"],
      curves: ["analysis"],
      candidates: ["control", "analysis", "settings"],
      deadband: ["settings"],
    }[what].includes(this.part);
  }

  /** The hold curve of every heat pump for its chart; read again every HISTORY_EVERY_MS (it is learned hourly). */
  async _loadCurves(force = false) {
    const now = Date.now();
    for (const device of this._status?.devices ?? []) {
      if (!device.state?.flow) continue;
      if (!force && now - (this._curveAt[device.id] ?? 0) < HISTORY_EVERY_MS) continue;
      this._curveAt[device.id] = now;
      try {
        this._curve = { ...this._curve, [device.id]: await api.heatPumpCurve(device.id) };
      } catch (err) {
        this._curve = { ...this._curve, [device.id]: { error: err.message } };
      }
    }
  }

  /** Per day the writes Sunflow caused or would have caused and the unwanted shutdowns. */
  async _loadWrites() {
    const writes = {};
    for (const device of this._status?.devices ?? []) {
      if (!device.state?.flow?.guard) continue;
      try {
        writes[device.id] = await api.heatPumpShadowWrites(device.id, WRITES_DAYS);
      } catch (err) {
        writes[device.id] = { error: err.message };
      }
    }
    this._writes = writes;
  }

  /** The history of every heat pump; read again every HISTORY_EVERY_MS (rows are 5 minute means). */
  async _loadHistory(force = false) {
    const now = Date.now();
    for (const device of this._status?.devices ?? []) {
      if (!force && now - (this._historyAt[device.id] ?? 0) < HISTORY_EVERY_MS) continue;
      this._historyAt[device.id] = now;
      try {
        const history = await api.heatPumpHistory(device.id, this._hours);
        this._history = { ...this._history, [device.id]: history };
      } catch (err) {
        this._history = { ...this._history, [device.id]: { error: err.message } };
      }
    }
  }

  async _load() {
    try {
      this._house = await api.house();
      this._error = null;
    } catch (err) {
      this._error = t("Einstellungen nicht verfügbar: {error}", { error: err.message });
    }
    if (this._needs("candidates")) this._loadCandidates();
    this._loadStatus();
  }

  /** The house model learns from the first heat pump (design/heat_pump.md 14.1). */
  async _loadHouseModel() {
    const first = this._status?.devices?.[0];
    if (!first) {
      if (this._status && !this._status.error) this._houseModel = { state: "no_heat_pump" };
      return;
    }
    try {
      this._houseModel = await api.houseModel(first.id);
    } catch (err) {
      this._houseModel = { state: "error", error: err.message };
    }
  }

  /** No heat pump is set up; not when the status could not be read. */
  _withoutHeatPump() {
    return this._status !== null && !this._status.error && !(this._status.devices ?? []).length;
  }

  async _loadSupported() {
    try {
      this._supported = (await api.catalog()).filter((e) => e.class === "heat_pumps");
    } catch {
      this._supported = [];
    }
  }

  async _loadCandidates() {
    if (this._candidates) return;
    try {
      this._candidates = await api.candidates();
    } catch (err) {
      this._error = t("Entitäten konnten nicht geladen werden: {error}", { error: err.message });
    }
  }

  render() {
    if (this.part === "settings") return this._renderSettingsPage();
    // Elsewhere the heat pump shows only once it is set up: without rooms and heat pump nothing
    if (this._status === null) return nothing;
    const devices = (this._status.devices ?? []).filter((d) => !this.device || d.id === this.device);
    if (!devices.length && !this._status.house) return nothing;
    const error = html`
      ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
      ${this._status.error ? html`<div class="alert error" role="alert">${t("Status nicht verfügbar: {error}", { error: this._status.error })}</div>` : nothing}`;
    if (this.part === "control") {
      return html`
        <div class="title-row"><h2>${t("Wärmepumpe")}</h2>${this._renderLink(devices)}</div>
        <p class="help small">${t("Sunflow lernt aus den Messwerten, wie Haus und Wärmepumpe reagieren, und regelt den Vorlauf, wenn du „Lernen + Regeln“ einschaltest. Was gelernt ist, steht unter Analyse → Wärmepumpe, die Statistik unter Statistik → Heizen, Räume und Grenzen unter Einstellungen → Wärmepumpe.")}</p>
        ${error}
        ${this._renderControls(devices)}
        ${devices.map((device) => this._renderControlDevice(device, devices.length > 1))}`;
    }
    if (this.part === "plan") return html`${error}${this._renderPlanPart()}`;
    return html`
      <div class="title-row"><h2>${t("Wärmepumpe")}</h2>${this._renderLink(devices)}</div>
      <p class="help small">${t("Was Sunflow über Haus und Wärmepumpe gelernt hat, und jede Einzelheit der Regelung, zum Nachsehen, wenn etwas unklar ist.")}</p>
      ${error}
      ${devices.map((device, index) => this._renderAnalysisDevice(device, devices.length > 1, index === 0))}`;
  }

  /** With one heat pump: its name and the state of its link. */
  _renderLink(devices) {
    const single = devices.length === 1 ? devices[0] : null;
    return single
      ? html`<span class="small ${single.status === "compatible" ? "muted" : "warn-text"}">${single.name} · ${LINK()[single.status] ?? single.status}</span>`
      : nothing;
  }

  /** Settings → Wärmepumpe: only what is set up once. */
  _renderSettingsPage() {
    if (this._house === null || (this._status === null && !this._error)) {
      return html`<h1>${t("Wärmepumpe")}</h1>${this._error
        ? html`<div class="alert error" role="alert">${this._error}</div>`
        : html`<p class="muted">${t("Lade …")}</p>`}`;
    }
    const devices = this._status?.devices ?? [];
    const without = this._withoutHeatPump();
    if (without && !this._house.rooms.length && this._houseEdit === null) {
      return html`<h1>${t("Wärmepumpe")}</h1>${this._error
        ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}${this._renderWithout()}`;
    }
    return html`
      <div class="title-row"><h1>${t("Wärmepumpe")}</h1>${this._renderLink(devices)}</div>
      <p class="help small">${t("Räume, Haus und Grenzen der Vorlaufregelung, meist einmal eingerichtet.")}</p>
      <p class="small muted">${t("Modus, Raum-Soll und Verlauf: Steuerung → Wärmepumpe. Heizkurve, Haus und Einzelheiten der Regelung: Analyse → Wärmepumpe. Spielraum der Planung: Planung → Raumheizung. Wärme, Strom und Kosten: Statistik → Heizen.")}</p>
      ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
      ${without ? this._renderWithout() : nothing}
      ${this._renderSettings()}
    `;
  }

  /** No heat pump yet: which ones Sunflow supports and where they are taken over. */
  _renderWithout() {
    const open = (step) => this.dispatchEvent(new CustomEvent("open-area", { detail: { step } }));
    return html`
      <section class="group">
        <strong>${t("Keine Wärmepumpe eingerichtet.")}</strong>
        <p class="small">${t("Sunflow findet eine Wärmepumpe über ihre Integration in Home Assistant: Wähle die Integration unter „Integrationen“ aus und übernimm die Wärmepumpe unter „Geräte“. Danach stellst du hier Räume und Haus ein.")}</p>
        <div class="actions">
          <button class="primary" @click=${() => open("integrations")}>${t("Zu den Integrationen")}</button>
          <button class="secondary" @click=${() => open("devices")}>${t("Zu den Geräten")}</button>
        </div>
        ${this._supported?.length ? html`
          <strong class="small">${t("Unterstützte Wärmepumpen")}</strong>
          <ul class="supported">${this._supported.map((e) => html`<li class="small">
            ${(lang() === "en" && e.name_en) || e.name}
            <span class="muted">· ${e.integration_name ?? e.integration}, ${t(SOURCES[e.source] ?? e.source)} · ${t(STATUS[e.status]?.[0] ?? e.status)}${e.verified?.control === "none"
              ? html` · ${t("Steuern noch nicht geprüft")}` : nothing}</span>
            ${e.url ? html`<a href=${e.url} target="_blank" rel="noopener">${t("Doku")}</a>` : nothing}
          </li>`)}</ul>` : nothing}
      </section>
    `;
  }

  /** A collapsible section; open or closed is remembered per browser (lib/collapse.js). */
  _section(id, title, summary, help, body, fallback = true) {
    const key = `heat_pump:${id}`;
    const open = isOpen(key, fallback);
    const toggle = () => {
      setOpen(key, !open);
      this._open += 1;
    };
    return html`
      <section class="sec">
        <div class="section-head" @click=${toggle}>
          <button class="sec-toggle" aria-expanded=${open} aria-label=${title} @click=${(e) => { e.stopPropagation(); toggle(); }}>
            <span class="chev ${open ? "open" : ""}"></span>
          </button>
          <h2>${title}</h2>
          <span class="sum">${summary ?? ""}</span>
        </div>
        ${open && help ? html`<p class="help small">${help}</p>` : nothing}
        ${open ? html`<div class="sec-body">${body()}</div>` : nothing}
      </section>
    `;
  }

  /** A collapsible part within a section (same memory as the sections). */
  _sub(id, title, summary, help, body, fallback = false) {
    const key = `heat_pump:${id}`;
    const open = isOpen(key, fallback);
    const toggle = () => {
      setOpen(key, !open);
      this._open += 1;
    };
    return html`
      <div class="sub">
        <div class="section-head sub-head" @click=${toggle}>
          <button class="sec-toggle" aria-expanded=${open} aria-label=${title} @click=${(e) => { e.stopPropagation(); toggle(); }}>
            <span class="chev ${open ? "open" : ""}"></span>
          </button>
          <h3>${title}</h3>
          <span class="sum">${summary ?? ""}</span>
        </div>
        ${open && help ? html`<p class="help small">${help}</p>` : nothing}
        ${open ? html`<div class="sub-body">${body()}</div>` : nothing}
      </div>
    `;
  }

  _tile(label, value, note = null, cls = "") {
    return html`<div class="tile ${cls}"><div class="small muted">${label}</div><div class="value">${value}</div>${note ? html`<div class="small muted">${note}</div>` : nothing}</div>`;
  }

  _roomName(entityId) {
    return (this._candidates?.temperature ?? []).find((c) => c.entity_id === entityId)?.name ?? entityId;
  }

  /** The latest row of the history (outside temperature and rooms are not in the status). */
  _lastRow(deviceId) {
    const rows = this._history[deviceId]?.rows ?? [];
    return rows.length ? rows[rows.length - 1] : null;
  }

  /** One sentence on what happens now, what Sunflow writes or would write, and marks of the state. */
  _renderStatusLine(device, named) {
    const house = this._status?.house;
    const state = device.state;
    const flow = state?.flow;
    const guard = flow?.guard;
    const shadow = flow ? flow.shadow !== false : !device.writing?.active;
    // "Learning + control" is on, yet nothing is written to any heat pump
    const paused = house?.mode !== "off" && device.writing?.active ? this._status.paused : null;
    const values = state?.values ?? {};
    let tone = "";
    let main;
    if (house?.mode === "off") main = t("Modus Aus: Sunflow regelt nicht und lernt nicht.");
    else if (!state) main = t("Noch keine Messwerte.");
    else if (state.fault) {
      tone = "error";
      main = t("Störung der Wärmepumpe: {error}", { error: state.error ?? "–" });
    } else if (device.status !== "compatible") {
      tone = "warn";
      main = t("Wärmepumpe: {state}", { state: LINK()[device.status] ?? device.status });
    } else if (!shadow && guard?.block && guard.block_reason === "room_warm") {
      // Normal operation, also without a block of its own (off by the lowest set value)
      const above = flow.room_c == null ? null : Number(flow.room_c) - Number(house?.setpoint_c);
      main = above > 0
        ? t("Von Sunflow ausgeschaltet: Raum {room} °C, {k} K über dem Soll. Wieder an, sobald der Raum fast am Soll ist.", { room: one(flow.room_c), k: one(above) })
        : t("Von Sunflow ausgeschaltet: Der Raum war zu warm.");
    } else if (state.blocked) {
      tone = "warn";
      main = guard?.block_reason === "foreign"
        ? t("Raumthermostat-Sperre aktiv, nicht von Sunflow gesetzt: Die Wärmepumpe heizt nicht. Sunflow hebt sie nicht auf.")
        : t("Raumthermostat-Sperre aktiv: Die Wärmepumpe heizt nicht.");
    } else if (state.activity === "hot_water") main = t("Warmwasser läuft – die Raumregelung pausiert.");
    else if (state.activity === "defrost") main = t("Abtauen – die Raumregelung pausiert.");
    else if (state.valid) {
      const blind = flow?.reason === "no_outside";
      if (blind) tone = "warn";
      main = flow?.target_c != null
        ? t("Heizbetrieb: Vorlauf-Ziel {target} °C.", { target: one(flow.target_c) })
        : blind ? t("Heizbetrieb, aber keine Außentemperatur: kein Vorlauf-Ziel, der Stellwert bleibt stehen.") : t("Heizbetrieb.");
    } else main = t("Raumregelung pausiert: {reasons}", { reasons: state.frozen.map(frozenText).join(", ") });
    if (paused && !tone) tone = "warn";
    const time = (iso) => new Date(iso).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const setpoint = flow?.setpoint;
    let sub = null;
    if (house?.mode !== "off" && guard && !paused) {
      const curve = setpoint?.curve;
      if (shadow) {
        sub = guard.setpoint_c == null
          ? t("Nur Lernen: Sunflow schreibt nichts an die Wärmepumpe.")
          : curve
            ? t("Nur Lernen: Sunflow würde die Heizkurve so stellen, dass die Wärmepumpe {value} °C Vorlauf rechnet; ihre Kurve gibt jetzt {real} °C.", { value: one(guard.setpoint_c), real: one(curve.flow_c) })
            : t("Nur Lernen: Sunflow würde {name} {value} °C schreiben; in der Wärmepumpe stehen {real} °C.", { name: label(device), value: one(guard.setpoint_c), real: one(values.max_flow_setpoint) });
      } else if (setpoint?.written_c != null) {
        const reason = WRITE_REASONS()[setpoint.written_reason] ?? setpoint.written_reason;
        const at = setpoint.written_at ? time(setpoint.written_at) : "–";
        const value = curve
          ? t("Vorlauf-Soll der Wärmepumpe {value} °C (Heizkurve {slope}, Raumsoll {room} °C, außen {outside} °C)", {
            value: one(setpoint.written_c), slope: two(curve.slope), room: one(curve.room_c), outside: one(curve.outside_c),
          })
          : t("{name} {value} °C", { name: label(device), value: one(setpoint.written_c) });
        sub = !reason
          ? t("{value} laut Wärmepumpe.", { value })
          : setpoint.written_reason === "foreign"
            ? t("{value}, von außen geändert {time}.", { value, time: at })
            : t("{value}, geschrieben {time} ({reason}).", { value, time: at, reason });
      }
      if (guard.phase === "off" && guard.restart_at) {
        sub = `${sub ?? ""} ${t("Kompressor aus: Wiederanlauf um {time}, falls er nicht selbst startet.", { time: time(guard.restart_at) })}`;
      } else if (guard.phase === "starting" && guard.run_since) {
        sub = `${sub ?? ""} ${t("Nach dem Start: Sunflow senkt ab {time} auf das Vorlauf-Ziel.", { time: time(new Date(Date.parse(guard.run_since) + 10 * 60_000).toISOString()) })}`;
      } else if (guard.wait && guard.wait.reason !== "deadband" && guard.wait.reason !== "failed" && guard.desired_c != null && guard.setpoint_c != null
        && Math.abs(guard.desired_c - guard.setpoint_c) > 1e-6) {
        // Why the set value is not the flow target yet
        sub = `${sub ?? ""} ${t("Vorlauf-Ziel {target} °C: {wait}.", { target: one(guard.desired_c), wait: waitText(guard.wait, time, true) })}`;
      }
    }
    // Writes that fail or get lost: also when only the block is concerned and the set value is the flow target
    const trouble = shadow || paused || house?.mode === "off" || !guard ? null
      : guard.wait?.reason === "failed"
        ? (guard.wait.until ? t("Schreiben fehlgeschlagen, nächster Versuch um {time}.", { time: time(guard.wait.until) }) : t("Schreiben fehlgeschlagen."))
        : guard.adopt?.missing ? t("Die Wärmepumpe übernimmt nicht, was Sunflow schreibt (zuletzt {value} °C).", { value: one(guard.adopt.value_c) }) : null;
    if (trouble && !tone) tone = "warn";
    // Only what needs attention; everything else is in the sections below
    const chips = [
      (flow?.limited ?? []).length ? [flow.limited.map((l) => LIMITS()[l] ?? l).join(", "), "warn"] : null,
      (flow?.guard?.inactive ?? []).includes("not_learned") ? [t("lernt noch die Anlage kennen"), "warn"] : null,
    ].filter(Boolean);
    return html`
      <div class="status ${tone}" role="status">
        <div class="status-main">${named ? html`<span class="muted">${device.name}: </span>` : nothing}${main}</div>
        ${paused
          ? html`<div class="status-sub">⚠ ${t("Pausiert, Sunflow schreibt nichts: {reason}", { reason: paused })}
              ${pageLink(this, t("Zu „Sunflow steuert“"), { view: "control", step: "takeover" })}</div>`
          : nothing}
        ${trouble ? html`<div class="status-sub">⚠ ${trouble}</div>` : nothing}
        ${sub ? html`<div class="status-sub">${sub}</div>` : nothing}
        ${chips.length ? html`<div class="chips">${chips.map(([text, cls]) => html`<span class="chip ${cls}">${text}</span>`)}</div>` : nothing}
      </div>
    `;
  }

  /** What happens now, then mode, room setpoint and the main values; warnings about rooms stay visible. */
  _renderControls(devices) {
    const house = this._status?.house;
    const now = devices.map((device) => this._renderStatusLine(device, devices.length > 1));
    if (!house) return now.length ? html`<section class="card">${now}</section>` : nothing;
    const pumps = (this._status?.devices ?? []).filter((d) => d.writing);
    const current = house.mode === "off" ? "off" : pumps.some((d) => d.writing.active) ? "control" : "learn";
    // Learning + control needs at least one heat pump that may be switched on
    const refused = pumps.length && !pumps.some((d) => d.writing.active || d.writing.refused == null)
      ? pumps.map((d) => WRITING_REFUSED()[d.writing.refused] ?? d.writing.refused).join(", ")
      : pumps.length ? null : t("keine Wärmepumpe");
    const modeHelp = {
      off: t("Sunflow regelt nicht, lernt nicht und zeichnet keine Messwerte der Wärmepumpe auf; das Gelernte bleibt erhalten."),
      learn: t("Sunflow zeichnet auf und lernt, zeigt an, was es schreiben würde, schreibt aber nichts an die Wärmepumpe."),
      control: t("Sunflow schreibt den Stellwert (EEPROM, im Budget) und die Raumthermostat-Sperre, wenn die Regeln es verlangen: bei HK-Funktion „Fest“ als Max T-Vorlauf, bei „Witterungsgeführt“ als Heizkurve der Wärmepumpe (dazu Raumsoll 1 = Raum-Soll und Max T-Vorlauf = Obergrenze; geregelt nur in der Betriebsart „Heizen“). Zurückschalten stellt nichts zurück: Was zuletzt geschrieben wurde, bleibt; hatte Sunflow die Wärmepumpe ausgeschaltet, gibt es sie wieder frei."),
    }[current];
    const mode = (value, label) => html`<button class=${current === value ? "on" : ""} aria-pressed=${current === value}
      ?disabled=${this._climateBusy || this._busy || (value === "control" && refused != null && current !== "control")}
      @click=${() => this._setOperation(value, current, pumps)}>${label}</button>`;
    const step = Number(house.step_c ?? 0.1);
    const setTo = (value) => {
      const clamped = Math.min(Number(house.max_c), Math.max(Number(house.min_c), Math.round(value / step) * step));
      if (clamped !== Number(house.setpoint_c)) this._setClimate({ setpoint_c: clamped });
    };
    const absurd = house.rooms_implausible ?? [];
    const silent = [...house.rooms_missing, ...house.rooms_stale.filter((e) => !absurd.includes(e))];
    const total = house.rooms_used.length + house.rooms_missing.length + house.rooms_stale.length + (house.rooms_ventilated ?? []).length;
    const first = this._status.devices?.[0];
    const values = first?.state?.values ?? {};
    const outside = first?.state?.flow?.outside_c ?? (first ? this._lastRow(first.id)?.outside_c : null);
    return html`
      <section class="card">
        ${now}
        <div class="controls">
          <div class="field">
            <span class="field-label">${t("Modus")}</span>
            <div class="seg" role="group" aria-label=${t("Modus")}>${mode("off", t("Aus"))}${mode("learn", t("Nur Lernen"))}${mode("control", t("Lernen + Regeln"))}</div>
            <span class="help small">${modeHelp}</span>
            ${refused != null && current !== "control"
              ? html`<span class="small warn-text">${t("„Lernen + Regeln“ nicht möglich: {reason}", { reason: refused })}</span>`
              : nothing}
          </div>
          <div class="field">
            <span class="field-label">${t("Raum-Soll")}</span>
            <div class="stepper">
              <button class="secondary" aria-label=${t("kälter")} ?disabled=${this._climateBusy} @click=${() => setTo(Number(house.setpoint_c) - step)}>−</button>
              <span class="input-unit"><input type="number" inputmode="decimal" min=${house.min_c} max=${house.max_c} step=${house.step_c}
                .value=${String(house.setpoint_c)} ?disabled=${this._climateBusy}
                @change=${(e) => this._setClimate({ setpoint_c: Number(e.target.value) })}> °C</span>
              <button class="secondary" aria-label=${t("wärmer")} ?disabled=${this._climateBusy} @click=${() => setTo(Number(house.setpoint_c) + step)}>+</button>
            </div>
            <span class="help small">${t("Mittlere Raumtemperatur aller Räume ({min} bis {max} °C). Auch als Thermostat „Haus“ in Home Assistant, z. B. für Zeitpläne. Aus dort entspricht Aus hier; Heizen dort kehrt zu „Nur Lernen“ bzw. „Lernen + Regeln“ zurück, je nachdem, was zuletzt galt. „Lernen + Regeln“ wird nur hier eingeschaltet.", { min: one(house.min_c), max: one(house.max_c) })}</span>
          </div>
          <div class="tiles main-tiles">
            ${this._tile(t("Raum-Ist"), `${one(house.room_c)} °C`, t("aus {used} von {total} Räumen", { used: house.rooms_used.length, total }))}
            ${this._tile(t("Außen"), `${one(outside)} °C`)}
            ${first?.state ? this._tile(t("Vorlauf"), `${one(values.flow_temperature)} °C`, t("Rücklauf {value} °C", { value: one(values.return_temperature) })) : nothing}
          </div>
        </div>
        ${silent.length
          ? html`<p class="small warn-text">${t("Nicht berücksichtigt (nicht verfügbar oder seit über 2 h keine Meldung): {rooms}", { rooms: silent.map((e) => this._roomName(e)).join(", ") })}</p>`
          : nothing}
        ${absurd.length
          ? html`<p class="small warn-text">${t("Nicht berücksichtigt (unplausibler Wert, Sensor prüfen): {rooms}", { rooms: absurd.map((e) => this._roomName(e)).join(", ") })}</p>`
          : nothing}
        ${this._renderFastNow(house)}
      </section>
    `;
  }

  /** Rooms with a fast change now (airing, cooking ...): left out of the room temperature. */
  _renderFastNow(house) {
    const active = house.ventilation ?? [];
    if (!active.length) return nothing;
    const time = (iso) => new Date(iso).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const hours = decimal(String((this._house?.fast_change?.max_h) ?? 2));
    return html`<p class="small warn-text">${t("Schnelle Änderung erkannt, Raum zählt vorerst nicht und die Korrektur wartet (höchstens {hours} h): {rooms}", {
      hours,
      rooms: active.map((e) => t("{room} seit {time} ({from} → {low} °C)", { room: this._roomName(e.entity_id), time: time(e.since), from: one(e.start_c), low: one(e.extreme_c ?? e.low_c) })).join(", "),
    })}</p>`;
  }

  /** Fast changes of the last 24 h, as a list. */
  _renderFastRecent(house) {
    const recent = house?.ventilation_recent ?? [];
    if (!recent.length) return nothing;
    const time = (iso) => new Date(iso).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const change = (e) => {
      const k = e.change_k ?? -e.drop_k;
      return `${k < 0 ? "−" : "+"}${decimal(Math.abs(Number(k)).toFixed(1))}`;
    };
    return html`<p class="small muted">${t("Schnelle Änderungen in den letzten 24 h: {events}", {
      events: recent.map((e) => t("{room} {from}–{until} ({change} K)", { room: this._roomName(e.entity_id), from: time(e.since), until: time(e.until), change: change(e) })).join(", "),
    })}</p>`;
  }

  /** Switch the mode. Order keeps it safe: the switch of the heat pumps first, then the climate mode. */
  async _setOperation(value, current, pumps) {
    if (value === current) return;
    if (value === "control" && !(await confirmDialog({
      title: t("„Lernen + Regeln“ einschalten?"),
      text: [
        t("Sunflow schreibt dann den Stellwert (Max T-Vorlauf, bei „Witterungsgeführt“ Heizkurve, Raumsoll 1 und Max T-Vorlauf) und die Raumthermostat-Sperre an die Wärmepumpe. Andere Regler, die diese Werte schreiben, vorher abschalten. Zurückschalten stellt nichts zurück, außer dass Sunflow eine von ihm ausgeschaltete Wärmepumpe wieder freigibt."),
        this._status.paused ? t("Im Moment schreibt Sunflow trotzdem nichts: {reason}", { reason: this._status.paused }) : null,
      ].filter(Boolean).join("\n\n"),
      confirm: t("Einschalten"),
    }))) {
      return;
    }
    await keepFocus(async () => {
      this._busy = true;
      try {
        if (value === "control") {
          for (const d of pumps.filter((p) => !p.writing.active && p.writing.refused == null)) await api.setHeatPumpWriting(d.id, true);
        } else if (value === "learn") {
          for (const d of pumps.filter((p) => p.writing.active)) await api.setHeatPumpWriting(d.id, false);
        }
        await api.setClimate({ mode: value === "off" ? "off" : "heat" });
        this._error = null;
        controlChanged();
      } catch (err) {
        this._error = t("Modus nicht umgeschaltet: {error}", { error: refused(err) });
      } finally {
        this._busy = false;
        await this._loadStatus();
      }
    });
  }

  _setClimate(changes) {
    return keepFocus(async () => {
      this._climateBusy = true;
      try {
        await api.setClimate(changes);
        this._error = null;
      } catch (err) {
        this._error = t("Raum-Soll konnte nicht gespeichert werden: {error}", { error: err.message });
      } finally {
        this._climateBusy = false;
        this._loadStatus();
      }
    });
  }

  /** A heat pump: problems, then the history, what was learned and the diagnosis. first: the heat pump the
   * house model learns from. */
  /** Steuerung: the history of one heat pump and the writes of today. */
  _renderControlDevice(device, named) {
    const id = device.id;
    const budget = device.state?.flow?.guard?.budget;
    return html`
      ${named ? html`<div class="title-row device-name"><h3>${device.name}</h3>
        <span class="small ${device.status === "compatible" ? "muted" : "warn-text"}">${LINK()[device.status] ?? device.status}</span></div>` : nothing}
      ${(device.problems ?? []).length
        ? html`<ul class="small warn-text">${device.problems.map((p) => html`<li>${p.reason}${p.optional ? ` (${t("optional")})` : ""}</li>`)}</ul>`
        : nothing}
      ${!device.state
        ? html`<p class="small muted">${t("Noch keine Messwerte.")}</p>`
        : this._section(`history:${id}`, t("Verlauf"), t("letzte {hours} h", { hours: this._hours }),
          t("Oben die Räume mit dem Raum-Soll, unten Vorlauf, Vorlauf-Ziel und Stellwert in der Wärmepumpe (Max T-Vorlauf, bei „Witterungsgeführt“ ihr Vorlauf-Soll), als 5-Minuten-Mittel. Bei Warmwasser und Abtauen springt der Vorlauf über den gezeigten Bereich hinaus; das zählt nicht für die Regelung. Ein Punkt ist ein Schreibvorgang; bei „Nur Lernen“ zeigt die gestrichelte Linie, was Sunflow schreiben würde."),
          () => this._renderHistory(device))}
      ${budget
        ? html`<p class="small muted">${t("{used} von {per_day} Schreibvorgängen heute{shadow}. Jeder Schreibvorgang steht unten im Protokoll.", {
          used: budget.used_today, per_day: budget.per_day, shadow: device.state?.flow?.shadow !== false ? t(" (virtuell, bei „Nur Lernen“)") : "",
        })}</p>`
        : nothing}`;
  }

  /** Analyse → Wärmepumpe: what was learned and every detail of the control of one heat pump. */
  _renderAnalysisDevice(device, named, first) {
    const flow = device.state?.flow;
    return html`
      ${named ? html`<div class="title-row device-name"><h3>${device.name}</h3>
        <span class="small ${device.status === "compatible" ? "muted" : "warn-text"}">${LINK()[device.status] ?? device.status}</span></div>` : nothing}
      ${!flow
        ? html`<p class="small muted">${t("Noch keine Messwerte.")}</p>`
        : html`
          ${this._section(`learned:${device.id}`, t("Gelernt"), this._learnedSummary(device), null, () => this._renderLearned(device, first))}
          ${this._section(`diagnosis:${device.id}`, t("Einzelheiten der Regelung"), this._diagnosisSummary(device),
            t("Wie weit Sunflow absenkt, wie der Stellwert entsteht, was die Wärmepumpe gerade tut, was Sunflow geschrieben hat, wann der Kompressor ausging und die Kennwerte des Hauses."),
            () => this._renderDiagnosis(device, first), false)}`}`;
  }

  /** Planung → Raumheizung: the margin of the planning and whether it uses the house model. */
  _renderPlanPart() {
    const house = this._status?.house;
    const result = this._houseModel;
    if (house?.preheat_k == null || house?.lower_k == null) return nothing;
    return html`
      <div class="group">
        <div class="title-row"><h3>${t("Spielraum der Raumheizung")}</h3></div>
        <p class="help small">${t("Bei PV-Überschuss oder günstigem Strom darf Sunflow das Haus bis zu so viel über den Raum-Soll heizen bzw. es bei teurem Strom so weit darunter fallen lassen. Ohne Ersparnis bleibt es beim Raum-Soll.")}</p>
        <div class="fields">${this._renderMargin(house)}</div>
        ${result && result.state !== "pending" ? this._renderPlanModel(result) : nothing}
        <p class="small ${result?.used ? "muted" : "warn-text"}">${result?.used
          ? t("Die Planung nutzt das Hausmodell.")
          : t("Wirkt noch nicht: Die Planung nutzt das Hausmodell nicht ({reason}; siehe Analyse → Wärmepumpe → Kennwerte des Hauses).", { reason: this._houseModelSummary() || "–" })}</p>
      </div>`;
  }

  /** What the heating curve rests on: hours observed and the outside temperatures they cover (from the handles
   * of its chart; without the chart only the hours). */
  _curveBasis(device) {
    const chart = this._curve[device.id];
    const curve = device.state?.flow?.curve;
    const hours = Math.round((chart && !chart.error ? chart.hours : curve?.hours) ?? 0);
    const seen = (chart?.handles ?? []).filter((h) => h.hours > 0).map((h) => h.outside_c);
    if (!hours) {
      return {
        hours,
        text: chart?.window_min_h
          ? t("Noch nichts beobachtet: Es gilt die Startkurve. Eine Beobachtung braucht {hours} Stunden am Stück mit Raum- und Außentemperatur; eine Lücke (Modus Aus, fehlende Werte) beginnt sie neu.", { hours: chart.window_min_h })
          : t("Noch nichts beobachtet: Es gilt die Startkurve."),
      };
    }
    if (!seen.length) return { hours, text: t("Gelernt aus {hours} Stunden.", { hours }) };
    // A handle stands in the middle of its range of the outside temperature
    const sorted = [...new Set((chart.handles ?? []).map((h) => h.outside_c))].sort((x, y) => x - y);
    const half = sorted.length > 1 ? (sorted[1] - sorted[0]) / 2 : 1.5;
    const range = { min: Math.round(Math.min(...seen) - half), max: Math.round(Math.max(...seen) + half) };
    return {
      hours, ...range,
      text: t("Gelernt aus {hours} Stunden bei außen etwa {min} bis {max} °C. Für anderes Wetter gilt die Startkurve, bis es beobachtet ist.", { hours, ...range }),
    };
  }

  _learnedSummary(device) {
    const curve = device.state?.flow?.curve;
    if (!curve) return "";
    const basis = this._curveBasis(device);
    if (!basis.hours) return t("Heizkurve: noch die Startkurve");
    return basis.min == null
      ? t("Heizkurve aus {hours} h", { hours: basis.hours })
      : t("Heizkurve aus {hours} h bei {min} bis {max} °C außen", basis);
  }

  _diagnosisSummary(device) {
    const flow = device.state?.flow;
    const guard = flow?.guard;
    const values = device.state?.values ?? {};
    const shadow = flow ? flow.shadow !== false : true;
    const budget = guard?.budget;
    return [
      flow?.target_c == null ? null : shadow
        ? t("Ziel {target} °C → würde {value} °C schreiben", { target: one(flow.target_c), value: one(guard?.setpoint_c) })
        : flow.setpoint?.curve
          ? t("Ziel {target} °C → Vorlauf-Soll der Wärmepumpe {value} °C", { target: one(flow.target_c), value: one(flow.setpoint.curve.flow_c) })
          : t("Ziel {target} °C → {name} {value} °C", { name: label(device), target: one(flow.target_c), value: one(values.max_flow_setpoint) }),
      budget ? t("{used}/{per_day} Schreibvorgänge heute", { used: budget.used_today, per_day: budget.per_day }) : null,
    ].filter(Boolean).join(" · ");
  }

  /** Everything about how the set value comes about: control chain, plant, writing and protection, stops. */
  _renderDiagnosis(device, first) {
    const state = device.state;
    const flow = state.flow;
    const guard = flow.guard;
    const id = device.id;
    return html`
      ${guard ? this._sub(`margin:${id}`, t("Wie weit Sunflow absenkt"), this._marginSummary(guard),
        t("Damit der Kompressor durchläuft, senkt Sunflow den Stellwert nur so weit, dass der Vorlauf nicht zu weit darüber liegt: höchstens bis zur dicken Linie. Gelernt an dieser Anlage, es gibt keine Startwerte; nichts davon veraltet, nur neue Beobachtungen ersetzen es."),
        () => this._renderLowering(device), true) : nothing}
      ${this._sub(`chain:${id}`, t("Regelkette"), "",
        t("So entsteht der Wert, den Sunflow an die Wärmepumpe schreibt (Max T-Vorlauf, bei „Witterungsgeführt“ über ihre Heizkurve), von links nach rechts. Jeder Block zeigt seinen aktuellen Wert; ein Klick zeigt darunter die Einzelheiten."),
        () => this._renderChain(device), true)}
      ${this._sub(`plant:${id}`, t("Anlage"),
        [ACTIVITIES()[state.activity] ?? state.activity, state.compressor == null ? null : state.compressor ? t("Kompressor an") : t("Kompressor aus"),
          state.bypass_pct == null ? null : t("Bypass {pct} %", { pct: Math.round(state.bypass_pct) })].filter(Boolean).join(" · "),
        t("Zustand der Wärmepumpe und wohin die Wärme gerade fließt. Die Räume sind nach ihrem Abstand zum Raum-Soll gefärbt: grün höchstens 0,5 K, rot wärmer, blau kälter."),
        () => this._renderPlant(device))}
      ${guard ? this._sub(`writing:${id}`, t("Schreiben und Schutz"), this._writingSummary(guard), null,
        () => this._renderGuard(id, guard, this._writes[id])) : nothing}
      ${guard ? this._sub(`stops:${id}`, t("Abschaltungen des Kompressors"), this._stopsSummary(id, guard.learned),
        t("Jeder Stopp des Kompressors im Heizbetrieb, eingeordnet nach dem, was folgte oder galt: Abtauen, Warmwasser, Sperre, eigener Soll der Wärmepumpe – sonst ungeklärt. Ein ungeklärter Stopp mit dem Vorlauf mehr als eine Schwankung über dem Soll ist die „Abschaltregel“ der Wärmepumpe; nur diese zählen für „Gestoppt bei“. Widerlegt ist ein Stopp, wenn der Kompressor denselben Abstand danach mehrfach überstanden hat. „über Soll“: Vorlauf (Spitze) − geltender Soll; UART: derselbe Abstand mit dem Vorlauf des UART-Geräts. Stündlich neu ausgewertet."),
        () => this._renderStops(guard.learned)) : nothing}
      ${first ? this._sub("house_model", t("Kennwerte des Hauses"), this._houseModelSummary(),
        html`${t("Das Hausmodell ist die Heizkurve in Kennwerten des Hauses: ein Wärmespeicher (Haus samt Estrich), sein Wärmeverlust nach außen und die Wärme, die die Heizung hineinbringt. Gemessen wird nur, wie viel Wärme je Kelvin Vorlauf über dem Raum ins Haus geht; alles andere kommt aus der Heizkurve. So können sich Heizkurve und Hausmodell nicht widersprechen.")} ${t("Die Planung (Vorheizen) und die Vorschau der Heizkurve nutzen das Modell; die Regelung arbeitet mit der Heizkurve selbst.")}`,
        () => this._renderHouseModel()) : nothing}
    `;
  }

  _curveStartSummary(curve) {
    return t("Startwerte: Steilheit {slope}, Verschiebung {shift} K", { slope: two(curve.start_slope), shift: signedNumber(curve.start_shift_k) });
  }

  _marginSummary(guard) {
    const v = guard.values ?? {};
    if (v.allowed == null) return t("noch nicht gelernt");
    return v.stopped == null
      ? t("bis {allowed} K über dem Stellwert", { allowed: decimal(v.allowed.toFixed(1)) })
      : t("bis {allowed} K über dem Stellwert, die WP schaltet bei {stopped} K ab", { allowed: decimal(v.allowed.toFixed(1)), stopped: decimal(v.stopped.toFixed(1)) });
  }

  /** The learned distances as one scale, the sentence on the restart and the table to look things up. */
  _renderLowering(device) {
    const state = device.state;
    const guard = state.flow.guard;
    const values = guard.values ?? {};
    const learned = guard.learned ?? {};
    const sources = values.sources ?? {};
    const v = state.values ?? {};
    const heating = state.compressor && state.activity === "heating" && v.flow_temperature != null && v.flow_setpoint != null;
    const kelvin = (value) => (value == null ? t("noch nicht gemessen") : `${two(value)} K`);
    const minutes = decimal(((values.restart_wait_s ?? 0) / 60).toFixed(0));
    const rows = [
      [t("Schwankung im Betrieb"), kelvin(values.steady_swing), t("aus {count} Zeilen im Dauerlauf", { count: learned.swing_rows ?? 0 })],
      [t("Überstanden"), kelvin(values.survived), t("Vorlauf über dem Soll, mehrfach")],
      [t("Gestoppt bei"), values.stopped == null ? t("noch nie") : `${two(values.stopped)} K`, t("{count} Abschaltungen nach der Abschaltregel", { count: learned.stop_samples ?? 0 })],
      [t("Erlaubter Abstand"), kelvin(values.allowed), values.allowed == null ? "" : t("beim Tasten {k} K", { k: two(values.allowed_probing) })],
      [t("Einschaltabstand"), kelvin(values.start_margin), t("aus {count} Starts; Wiederanlauf auf den kälteren Wert von Vorlauf und Rücklauf + diesen Wert", { count: learned.start_samples ?? 0 })],
      [t("Wartezeit vor dem Wiederanlauf"), `${decimal(((values.restart_wait_s ?? 0) / 60).toFixed(1))} min`, t("aus {count} eigenen Neustarts der Wärmepumpe", { count: learned.own_restarts ?? 0 })],
      [t("Kleinste Wärmeleistung"), `${decimal((values.power_min_w / 1000).toFixed(1))} kW`, VALUE_SOURCES()[sources.power] ?? sources.power ?? ""],
      [t("Bisher höchste Wärmeleistung"), values.power_max_w == null ? t("noch nicht gemessen") : `${decimal((values.power_max_w / 1000).toFixed(1))} kW`,
        t("was die Wärmepumpe bisher geliefert hat, keine Grenze der Regelung")],
      ...(values.power_ranges ?? []).map((r) => [
        t("… bei {from} bis {to} °C außen", { from: decimal(String(r.from_c)), to: decimal(String(r.to_c)) }),
        `${decimal((r.power_w / 1000).toFixed(1))} kW`,
        "",
      ]),
    ];
    return html`
      <div class="diagram">${marginGauge(values, heating ? v.flow_temperature - v.flow_setpoint : null)}</div>
      ${values.start_margin != null
        ? html`<p class="small">${t("Schaltet die Wärmepumpe trotzdem ab und das Haus braucht Wärme, startet Sunflow sie nach {minutes} min wieder: mit einem Stellwert {k} K über dem kälteren Wert von Vorlauf und Rücklauf.", { minutes, k: decimal(values.start_margin.toFixed(1)) })}</p>`
        : nothing}
      <table class="values">
        <thead><tr><th>${t("Größe")}</th><th>${t("Wert")}</th><th>${t("Grundlage")}</th></tr></thead>
        <tbody>${rows.map(([name, value, basis]) => html`<tr><td>${name}</td><td><strong>${value}</strong></td><td class="muted">${basis}</td></tr>`)}</tbody>
      </table>
    `;
  }

  // ---------- Control chain ----------

  /** The blocks of the control chain with their values and whether they are held or acting. */
  _chainBlocks(device) {
    const house = this._status?.house ?? {};
    const state = device.state;
    const flow = state.flow;
    const guard = flow.guard ?? {};
    const values = state.values ?? {};
    const shadow = flow.shadow !== false;
    const budget = guard.budget;
    const total = (house.rooms_used ?? []).length + (house.rooms_missing ?? []).length + (house.rooms_stale ?? []).length + (house.rooms_ventilated ?? []).length;
    const time = (iso) => new Date(iso).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const setpoint = flow.setpoint ?? {};
    const restarting = guard.phase === "off" || guard.phase === "restart";
    return {
      soll: { title: t("Raum-Soll"), value: `${one(house.setpoint_c)} °C`,
        sub: house.preheat_k ? t("Vorheizen bis +{k} K", { k: one(house.preheat_k) }) : "" },
      ist: { title: t("Raum-Ist"), value: `${one(house.room_c)} °C`, sub: t("{used} von {total} Räumen", { used: (house.rooms_used ?? []).length, total }),
        state: (house.rooms_missing ?? []).length + (house.rooms_stale ?? []).length ? "warn" : (house.ventilation ?? []).length ? "acting" : null },
      corr: { title: t("Korrektur"), value: signed(flow.correction_k), sub: flow.frozen.length ? t("angehalten") : t("läuft"),
        state: flow.frozen.length ? "frozen" : (flow.limited ?? []).length ? "acting" : null },
      heat: { title: t("Außen"), value: `${one(flow.outside_c)} °C`,
        sub: flow.forecast?.change_k != null
          ? t("gemessen {measured} °C, Prognose {change} K", { measured: one(flow.outside_measured_c), change: signedNumber(flow.forecast.change_k) })
          : t("gemessen, ohne Prognose"),
        state: flow.outside_c == null ? "warn" : null },
      ff: { title: t("Heizkurve"), value: `${one(flow.curve_c)} °C`,
        sub: flow.curve ? t("aus {hours} h gelernt", { hours: Math.round(flow.curve.hours ?? 0) }) : "" },
      target: { title: t("Vorlauf-Ziel"), value: `${one(flow.target_c)} °C`, sub: t("Heizkurve + Korrektur") },
      limits: { title: t("Grenzen"), value: `${whole(guard.min_c)}–${whole(guard.max_c)} °C`,
        sub: (guard.limited ?? flow.limited ?? []).length ? (guard.limited ?? flow.limited).map((l) => LIMITS()[l] ?? l).join(", ") : t("eingehalten"),
        state: (guard.limited ?? flow.limited ?? []).length ? "acting" : null },
      guard: {
        title: t("Schutz"),
        value: guard.block ? t("Sperre") : restarting && guard.floor_c != null ? `↑ ${one(guard.floor_c)} °C` : `${one(guard.setpoint_c)} °C`,
        sub: guard.wait && guard.desired_c != null && Math.abs(guard.desired_c - guard.setpoint_c) > 1e-6
          ? waitText(guard.wait, time)
          : [GUARD_PHASES()[guard.phase] ?? guard.phase, guard.floor_c != null && !restarting ? t("≥ {value} °C", { value: one(guard.floor_c) }) : null]
            .filter(Boolean).join(" · "),
        state: guard.block || restarting || (guard.wait && guard.desired_c != null && Math.abs(guard.desired_c - guard.setpoint_c) > 1e-6) ? "acting" : null,
      },
      writer: { title: t("Schreiben"), value: budget ? `${budget.used_today} / ${budget.per_day}` : "–",
        sub: guard.pending ? t("ausstehend {value} °C", { value: one(guard.pending.value_c) }) : t("Budget heute"),
        state: guard.pending?.held ? "acting" : null },
      hp: { title: t("Wärmepumpe"), value: `${one(setpoint.curve ? setpoint.curve.flow_c : values.max_flow_setpoint)} °C`,
        sub: (() => {
          const what = setpoint.curve ? `${label(device, "heating_curve_slope")} ${two(setpoint.curve.slope)}` : label(device);
          if (shadow) return t("{what} · Nur Lernen", { what });
          return setpoint.written_at ? t("{what} · {time}", { what, time: time(setpoint.written_at) }) : what;
        })(),
        state: state.fault ? "warn" : null },
    };
  }

  _renderChain(device) {
    const flow = device.state.flow;
    const selected = this._selected[device.id] ?? "target";
    const blocks = this._chainBlocks(device);
    const detail = this._chainDetail(device, selected);
    return html`
      <div class="diagram">${chainDiagram(blocks, {
        selected,
        onSelect: (id) => (this._selected = { ...this._selected, [device.id]: id }),
        live: flow.shadow === false,
        corrFrozen: flow.frozen.length > 0,
      })}</div>
      <div class="detail">
        <div class="title-row"><h3>${blocks[selected]?.title ?? ""}</h3><span class="small muted">${t("Block anklicken für Einzelheiten")}</span></div>
        ${detail.help ? html`<p class="help small">${detail.help}</p>` : nothing}
        ${detail.lead ?? nothing}
        <div class="tiles">${detail.tiles}</div>
        ${detail.notes ?? nothing}
      </div>
    `;
  }

  /** How the flow target comes about, with the current numbers (detail of the block "Heizkurve"). */
  _renderFormula(device) {
    const flow = device.state.flow;
    const house = this._status?.house ?? {};
    const known = flow.curve && house.setpoint_c != null && flow.outside_c != null && flow.curve_c != null;
    return html`<div class="formula">
      <div class="formula-main">${t("Vorlauf-Ziel = Heizkurve + Korrektur")}</div>
      ${known
        ? html`<div>${t("Heizkurve bei Raum-Soll {room} °C und außen {outside} °C: {curve} °C", { room: one(house.setpoint_c), outside: one(flow.outside_c), curve: one(flow.curve_c) })}</div>
          <div>${t("+ Korrektur {corr} = Vorlauf-Ziel {target} °C", { corr: signed(flow.correction_k), target: one(flow.target_c) })}</div>`
        : nothing}
      <div class="small muted">${t("Die Heizkurve ist der Vorlauf, der den Raum bei diesem Wetter hält – gelernt aus dem gemessenen Vorlauf und der Drift des Raums.")}</div>
    </div>`;
  }

  /** Tiles, notes and the explanation of one block of the control chain. */
  _chainDetail(device, id) {
    const house = this._status?.house ?? {};
    const state = device.state;
    const flow = state.flow;
    const guard = flow.guard ?? {};
    const values = state.values ?? {};
    const shadow = flow.shadow !== false;
    const tile = (...args) => this._tile(...args);
    const time = (iso) => new Date(iso).toLocaleString(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
    switch (id) {
      case "soll": {
        const setpoint = Number(house.setpoint_c);
        return {
          help: t("Gewünschte mittlere Raumtemperatur. Den Spielraum nutzt die Planung: bei PV-Überschuss oder günstigem Strom bis „Vorheizen bis“ über den Raum-Soll heizen, bei teurem Strom bis „Absenken bis“ darunter fallen lassen. Ohne Ersparnis bleibt es beim Raum-Soll. Einstellbar unter Planung → Raumheizung."),
          tiles: [
            tile(t("Raum-Soll"), `${one(setpoint)} °C`),
            house.preheat_k != null ? tile(t("Vorheizen bis"), `+${one(house.preheat_k)} K`, `= ${one(setpoint + Number(house.preheat_k))} °C`) : nothing,
            house.lower_k != null ? tile(t("Absenken bis"), `−${one(house.lower_k)} K`, `= ${one(setpoint - Number(house.lower_k))} °C`) : nothing,
          ],
        };
      }
      case "ist": {
        const row = this._lastRow(device.id);
        const rooms = (this._house?.rooms ?? []).map((r) => r.entity_id);
        const aired = new Set((house.ventilation ?? []).map((e) => e.entity_id));
        const out = new Set([...(house.rooms_missing ?? []), ...(house.rooms_stale ?? [])]);
        const absurd = new Set(house.rooms_implausible ?? []);
        return {
          help: t("Gewichteter Mittelwert der Raumtemperaturen (Gewicht unter Einstellungen → Wärmepumpe). Ein Raum mit schneller Änderung (Lüften, Kochen …) zählt bis zu ihrem Ende nicht; ein Raum ohne Meldung seit 2 h fällt heraus. Sunflow regelt keine einzelnen Räume."),
          tiles: rooms.map((e) => tile(this._roomName(e), row?.rooms?.[e] != null ? `${one(row.rooms[e])} °C` : "–",
            absurd.has(e) ? t("zählt nicht (unplausibler Wert)") : aired.has(e) ? t("schnelle Änderung, zählt nicht")
              : out.has(e) ? t("zählt nicht (keine Meldung)") : t("Mittel der letzten 5 min"),
            aired.has(e) || out.has(e) ? "warn" : "")),
          notes: this._renderFastRecent(house),
        };
      }
      case "corr": {
        const p = flow.parameters ?? {};
        const error = flow.room_c == null ? null : Number(house.setpoint_c) - Number(flow.room_c);
        return {
          help: t("Gleicht aus, was die Heizkurve nicht trifft: Die Abweichung von Raum-Soll und Raum-Ist wirkt sofort (Verstärkung), was dauerhaft bleibt, stellt der langsame Anteil nach. Beide Stärken folgen aus der gelernten Trägheit des Hauses. Ist der Raum zu warm, fällt das Vorlauf-Ziel bis zur Untergrenze, bevor die Sperre kommt. Der langsame Anteil ruht, wenn Sunflow nicht heizen kann oder soll (Sperre, Störung, Programm, Modus Aus, kein Raum) – nicht bei Warmwasser, Abtauen oder Pausen des Kompressors. Beim Einschalten von „Lernen + Regeln“ beginnt er bei 0."),
          tiles: [
            tile(t("Korrektur"), signed(flow.correction_k), t("Vorlauf-Ziel − Heizkurve")),
            tile(t("Abweichung"), error == null ? "–" : signed(error), t("Raum-Soll − Raum-Ist (Mittel 15 min)")),
            tile(t("Verstärkung"), p.kp == null ? "–" : `${decimal(String(p.kp))} K/K`, t("Kelvin Vorlauf je Kelvin Abweichung")),
            tile(t("Langsamer Anteil"), signed(flow.integral_k), t("Nachstellzeit {hours} h, höchstens ± {limit} K", { hours: decimal(String(p.ti_h ?? "–")), limit: decimal(String(p.limit_k ?? "–")) })),
          ],
          notes: html`<p class="small ${flow.frozen.length ? "warn-text" : "muted"}">${flow.frozen.length
            ? t("Langsamer Anteil ruht: {reasons}", { reasons: flow.frozen.map(frozenText).join(", ") })
            : t("Korrektur läuft.")}</p>
            ${(flow.limited ?? []).length
              ? html`<p class="small warn-text">${t("An einer Grenze, der langsame Anteil läuft nicht weiter darüber hinaus: {limits}", { limits: flow.limited.map((l) => LIMITS()[l] ?? l).join(", ") })}</p>`
              : nothing}`,
        };
      }
      case "heat": {
        const forecast = flow.forecast ?? {};
        return {
          help: t("Gemessene Außentemperatur (Mittel der letzten 15 Minuten) plus die Änderung, die die Wetterprognose bis in einigen Stunden erwartet – so weit voraus, wie ein geänderter Vorlauf braucht, bis er im Raum ankommt. Ein fester Versatz zwischen Fühler und Prognose fällt dabei heraus. Ohne Prognose zählt nur der gemessene Wert; ohne Außentemperatur gibt es kein Vorlauf-Ziel."),
          tiles: [
            tile(t("Außen (Regelung)"), `${one(flow.outside_c)} °C`, t("gemessen + Prognose-Änderung")),
            tile(t("Gemessen"), `${one(flow.outside_measured_c)} °C`, t("Mittel der letzten 15 min")),
            tile(t("Prognose-Änderung"), forecast.change_k == null ? "–" : signed(forecast.change_k),
              forecast.change_k == null
                ? (forecast.entity_id ? t("keine Prognose von {entity}", { entity: forecast.entity_id }) : t("keine Wetter-Entität"))
                : t("in {hours} h, {entity}", { hours: decimal(String(forecast.ahead_h)), entity: forecast.entity_id })),
          ],
        };
      }
      case "ff": {
        const c = flow.curve ?? {};
        return {
          help: t("Der Vorlauf, der den Raum bei diesem Wetter beim Raum-Soll hält. Anfangs die Startwerte, dann zunehmend das Gelernte: Sunflow lernt aus jeder Stunde, was der gemessene Vorlauf mit dem Raum gemacht hat, getrennt nach Bereichen der Außentemperatur. Kurve und Startwerte ansehen und von Hand anpassen unter „Gelernt“."),
          tiles: [
            tile(t("Heizkurve"), `${one(flow.curve_c)} °C`, t("bei Raum-Soll {room} °C und außen {outside} °C", { room: one(house.setpoint_c), outside: one(flow.outside_c) })),
            tile(t("Beobachtet"), t("{hours} h", { hours: one(c.hours ?? 0) }), t("Steilheit {slope}, Verschiebung {shift} K", { slope: two(c.slope), shift: signedNumber(c.shift_k) })),
            tile(t("Trägheit"), c.inertia_h == null ? "–" : t("{hours} h je K", { hours: c.inertia_h }), t("so lange braucht der Raum je Kelvin Vorlauf")),
            tile(t("Heizbetrieb"), c.share == null ? "–" : `${Math.round(c.share * 100)} %`, t("Anteil der Zeit ohne Warmwasser, Abtauen, Pausen")),
          ],
          lead: this._renderFormula(device),
          notes: html`<p class="small muted">${this._curveBasis(device).text}</p>`,
        };
      }
      case "target":
        return {
          help: t("Der Vorlauf, den Sunflow für die Räume für richtig hält: Heizkurve plus Korrektur, noch ohne Grenzen und Schutz."),
          tiles: [
            tile(t("Vorlauf-Ziel"), `${one(flow.target_c)} °C`, flow.reason === "no_outside" ? t("keine Außentemperatur") : null),
            tile(t("= Heizkurve"), `${one(flow.curve_c)} °C`),
            tile(t("+ Korrektur"), signed(flow.correction_k)),
          ],
        };
      case "limits":
        return {
          help: t("Der Stellwert bleibt im Bereich, den die Heizflächen vertragen (unter Einstellungen → Wärmepumpe änderbar, eingeengt auf den Bereich der Wärmepumpe)."),
          tiles: [
            tile(t("Bereich"), `${one(guard.min_c)}–${one(guard.max_c)} °C`),
            tile(t("Vorlauf-Ziel in Grenzen"), guard.desired_c == null ? "–" : `${one(guard.desired_c)} °C`),
          ],
        };
      case "guard":
        return {
          help: t("Der Kompressor soll nicht durch Sunflow ausgehen. Sunflow misst an der Anlage, wie weit der Vorlauf über dem Stellwert liegen darf (überstandener Abstand), und senkt den Stellwert nur in Stufen: Er landet eine Schwankung vor dem erlaubten Abstand; fällt der Vorlauf, folgt die nächste Stufe. Wird der Abstand größer als erlaubt, hebt Sunflow den Stellwert an. Ist der Raum nicht zu kalt, tastet Sunflow sich zwei Schwankungen weiter vor, bis die Wärmepumpe einmal zeigt, wo sie abschaltet. Nach einem Start wartet Sunflow 10 Minuten; im Nachlauf von Warmwasser und Abtauen zählt der Vorlauf nicht. Ist der Kompressor aus, obwohl die Räume Wärme brauchen, hebt Sunflow den Stellwert einmal auf den kälteren Wert von Vorlauf und Rücklauf + Einschaltabstand (Wiederanlauf) – sofort, wenn es selbst kurz vorher gesenkt hat, sonst nach der Zeit, die die Wärmepumpe für eigene Neustarts braucht. Bewusst aus geht die Wärmepumpe nur über die Raumthermostat-Sperre: wenn der Raum deutlich zu warm ist und der Stellwert nicht weiter herunter kann."),
          tiles: [
            tile(t("Stellwert → Vorlauf-Ziel"),
              `${one(guard.setpoint_c)} → ${guard.desired_c == null ? "–" : one(guard.desired_c)} °C`,
              guard.desired_c != null && Math.abs(guard.desired_c - guard.setpoint_c) <= 1e-6 ? t("erreicht")
                : waitText(guard.wait, time, true) ?? (shadow ? t("würde geschrieben") : t("wird geschrieben"))),
            tile(t("Phase"), GUARD_PHASES()[guard.phase] ?? guard.phase ?? "–",
              guard.phase === "off" && guard.restart_at ? t("Wiederanlauf um {time}", { time: time(guard.restart_at) }) : null),
            tile(guard.phase === "off" || guard.phase === "restart" ? t("Wiederanlauf auf") : t("Untergrenze"),
              guard.floor_c == null ? "–" : `${one(guard.floor_c)} °C`,
              null),
            tile(t("Erlaubter Abstand"), guard.values?.allowed == null ? "–" : `${one(guard.values.allowed)} K`,
              guard.values?.allowed == null ? t("noch nicht gemessen") : t("Vorlauf über dem Stellwert; beim Tasten {k} K", { k: one(guard.values.allowed_probing) })),
            tile(t("Sperre"), guard.block ? (guard.block_reason === "foreign" ? t("an (nicht von Sunflow)") : t("an")) : t("aus"),
              guard.block ? (BLOCK_REASONS()[guard.block_reason] ?? guard.block_reason ?? "") + (guard.block_since ? ` · ${t("seit {time}", { time: time(guard.block_since) })}` : "") : null),
          ],
          notes: html`
            ${guard.block && guard.block_reason !== "foreign"
              ? html`<p class="small warn-text">${shadow
                ? t("Sunflow würde die Raumthermostat-Sperre setzen: {reason}", { reason: BLOCK_REASONS()[guard.block_reason] ?? guard.block_reason ?? "–" })
                : t("Raumthermostat-Sperre von Sunflow gesetzt: {reason}", { reason: BLOCK_REASONS()[guard.block_reason] ?? guard.block_reason ?? "–" })}</p>`
              : nothing}
            ${guard.inactive?.length
              ? html`<p class="small muted">${shadow
                ? t("Würde nichts schreiben: {reasons}", { reasons: guard.inactive.map(inactiveText).join(", ") })
                : t("Schreibt nichts: {reasons}", { reasons: guard.inactive.map(inactiveText).join(", ") })}</p>`
              : nothing}`,
        };
      case "writer":
        return {
          help: t("Jeder Schreibvorgang landet im EEPROM der Wärmepumpe. Darum schreibt Sunflow sparsam: Mindestabstand, Totzone, ein Tagesbudget mit Notkontingent für Schutzschritte und eine Höchstzahl je Stunde. Einzelheiten unter „Schreiben und Schutz“."),
          tiles: this._budgetTiles(guard),
          notes: this._renderPending(device.id, guard),
        };
      case "hp":
      default:
        return {
          help: t("Sunflow stellt nur den Stellwert (Max T-Vorlauf, bei „Witterungsgeführt“ Heizkurve und Raumsoll 1) und bei Bedarf die Raumthermostat-Sperre; den Kompressor regelt die Wärmepumpe selbst. Zurückschalten auf „Nur Lernen“ stellt nichts zurück, außer dass Sunflow eine von ihm ausgeschaltete Wärmepumpe wieder freigibt."),
          tiles: [
            ...(flow.setpoint?.curve ? this._curveTiles(flow.setpoint.curve) : []),
            tile(label(device), `${one(values.max_flow_setpoint)} °C`, flow.setpoint?.curve ? t("Obergrenze") : shadow
              ? t("Nur Lernen: Sunflow würde {value} °C schreiben", { value: one(guard.setpoint_c) })
              : flow.setpoint?.written_at ? t("geschrieben {time}", { time: time(flow.setpoint.written_at) }) : null),
            tile(t("Vorlauf-Soll (wirksam)"), `${one(values.flow_setpoint)} °C`),
            tile(t("Vorlauf"), `${one(values.flow_temperature)} °C`, values.flow_temperature_max == null ? null : t("Spitze {value} °C", { value: one(values.flow_temperature_max) })),
            tile(t("Aktivität"), ACTIVITIES()[state.activity] ?? state.activity, state.compressor == null ? null : state.compressor ? t("Kompressor an") : t("Kompressor aus")),
          ],
          notes: this._renderAdopt(guard),
        };
    }
  }

  // ---------- History ----------

  _renderHistory(device) {
    const history = this._history[device.id];
    const hours = html`<div class="seg small-seg" role="group" aria-label=${t("Zeitraum")}>
      ${HISTORY_HOURS.map((h) => html`<button class=${this._hours === h ? "on" : ""} aria-pressed=${this._hours === h}
        @click=${() => { this._hours = h; this._loadHistory(true); }}>${h < 48 ? t("{hours} h", { hours: h }) : t("{days} Tage", { days: h / 24 })}</button>`)}
    </div>`;
    if (!history) return html`${hours}<p class="small muted">${t("Lade …")}</p>`;
    if (history.error) return html`${hours}<p class="small warn-text">${t("Verlauf nicht verfügbar: {error}", { error: history.error })}</p>`;
    if (!history.rows?.length) return html`${hours}<p class="small muted">${t("Noch keine Messwerte in diesem Zeitraum (bei Modus Aus zeichnet Sunflow nichts auf).")}</p>`;
    const names = Object.fromEntries((this._house?.rooms ?? []).map((r) => [r.entity_id, this._roomName(r.entity_id)]));
    const item = (cls, text, style = "") => html`<span><i class=${cls} style=${style}></i>${text}</span>`;
    return html`
      ${hours}
      <div class="legend">
        ${item("", t("Raum-Ist (dünn: einzelne Räume)"), "background: var(--sf-series-1)")}
        ${item("dash", t("Raum-Soll"), "color: var(--sf-series-4)")}
        ${item("box", t("schnelle Änderung"), "background: var(--hp-cold)")}
        ${item("", t("Vorlauf"), "background: var(--hp-hot)")}
        ${item("", t("Rücklauf"), "background: var(--hp-cold); opacity: .6")}
        ${item("", t("Vorlauf-Ziel"), "background: var(--sf-series-3)")}
        ${item("", t("Stellwert in der Wärmepumpe (● geschrieben)"), "background: var(--sf-text)")}
        ${(history.events ?? []).some((e) => e.kind === "write" && e.shadow !== false && e.value_c != null)
          ? item("dash", t("würde schreiben (Nur Lernen)"), "color: var(--sf-series-6)") : nothing}
        <span><i class="cross"></i>${t("Kompressor aus")}</span>
        ${item("box", t("Warmwasser"), "background: var(--hp-dhw)")}
        ${item("box", t("Sperre"), "background: var(--sf-muted)")}
        ${item("box", t("Kompressor an"), "background: var(--sf-ok)")}
      </div>
      <div class="diagram">${historyChart(history, { names, setLabel: label(device) })}</div>
    `;
  }

  // ---------- Plant ----------

  _renderPlant(device) {
    const state = device.state;
    const values = state.values ?? {};
    const house = this._status?.house ?? {};
    const row = this._lastRow(device.id);
    const aired = new Set((house.ventilation ?? []).map((e) => e.entity_id));
    const rooms = (this._house?.rooms ?? []).map((r) => ({ name: this._roomName(r.entity_id), value: row?.rooms?.[r.entity_id] ?? null, fast: aired.has(r.entity_id) }));
    const tile = (...args) => this._tile(...args);
    return html`
      <div class="diagram">${plantDiagram({
        outside: row?.outside_c, compressor: state.compressor, heatKw: row?.heat_w != null ? row.heat_w / 1000 : null,
        flow: values.flow_temperature, ret: values.return_temperature, maxSetpoint: values.max_flow_setpoint,
        bypass: state.bypass_pct, activity: state.activity, rooms, room: house.room_c, setpoint: house.setpoint_c, blocked: state.blocked,
      })}</div>
      <div class="tiles">
        ${state.program == null ? nothing : tile(t("Programm"), PROGRAMS()[state.program] ?? state.program,
          PROGRAM_KEYS()[state.program_key] ?? (state.program_key === state.program ? null : state.program_key))}
        ${tile(t("Aktivität"), ACTIVITIES()[state.activity] ?? state.activity, state.compressor == null ? null : state.compressor ? t("Kompressor an") : t("Kompressor aus"))}
        ${tile(t("Strategie"), STRATEGIES()[state.strategy] ?? state.strategy)}
        ${state.bypass_absent ? nothing : tile(t("Bypass-Ventil"), state.bypass_pct == null ? "–" : `${Math.round(state.bypass_pct)} %`)}
        ${tile(t("Vorlauf"), `${one(values.flow_temperature)} °C`, values.flow_temperature_max == null ? null : t("Spitze {value} °C", { value: one(values.flow_temperature_max) }))}
        ${tile(t("Rücklauf"), `${one(values.return_temperature)} °C`)}
        ${tile(t("Vorlauf-Soll (wirksam)"), `${one(values.flow_setpoint)} °C`, t("{name} {value} °C", { name: label(device), value: one(values.max_flow_setpoint) }))}
      </div>
      <p class="small ${state.valid ? "muted" : "warn-text"}">${state.valid
        ? (house.mode === "off" ? t("Gültiger Heizbetrieb; Modus Aus: Sunflow lernt nicht.") : t("Gültiger Heizbetrieb: Sunflow rechnet die Korrektur und lernt."))
        : t("Eingefroren: {reasons}", { reasons: state.frozen.map(frozenText).join(", ") })}</p>
    `;
  }

  // ---------- Writing and protection ----------

  _writingSummary(guard) {
    const budget = guard.budget;
    const parts = [
      budget ? t("{used}/{per_day} heute", { used: budget.used_today, per_day: budget.per_day }) : null,
      guard.pending ? t("ausstehend {value} °C", { value: one(guard.pending.value_c) }) : t("nichts ausstehend"),
    ];
    return parts.filter(Boolean).join(" · ");
  }

  /** Budget of today as tiles with bars. */
  /** Weather dependent (design 5.1): the heat pump's own curve as it shows it, and what Sunflow wrote. */
  _curveTiles(curve) {
    const notes = [
      curve.program_allowed === false ? t("nur in der Betriebsart „Heizen“ geregelt") : null,
      curve.adaptation ? t("Heizkurvenadaption an: die Wärmepumpe kann die Heizkurve selbst ändern") : null,
    ].filter(Boolean);
    return [
      this._tile(t("Heizkurve"), two(curve.slope), curve.written_slope != null ? t("zuletzt geschrieben {value}", { value: two(curve.written_slope) }) : null),
      this._tile(t("Raumsoll 1"), `${one(curve.room_c)} °C`, t("= Raum-Soll")),
      this._tile(t("Außen der Wärmepumpe"), `${one(curve.outside_c)} °C`, curve.heating_limit_c != null ? t("Heizgrenze {value} °C", { value: one(curve.heating_limit_c) }) : null),
      this._tile(t("Vorlauf-Soll ihrer Kurve"), `${one(curve.flow_c)} °C`, notes.join("; ") || null),
    ];
  }

  _budgetTiles(guard) {
    const budget = guard.budget;
    if (!budget) return [];
    const shadow = guard.shadow !== false;
    const bar = (used, limit, cls = "") => html`<div class="bar ${cls}"><div style=${`width: ${Math.min(100, limit ? (used / limit) * 100 : 0)}%`}></div></div>`;
    const emergencyUsed = budget.emergency_per_day - budget.emergency_left;
    return [
      html`<div class="tile"><div class="small muted">${shadow ? t("Heute (würde)") : t("Heute")}</div>
        <div class="value">${budget.used_today} / ${budget.per_day}</div>${bar(budget.used_today, budget.per_day)}</div>`,
      html`<div class="tile"><div class="small muted">${t("Notkontingent")}</div>
        <div class="value">${emergencyUsed} / ${budget.emergency_per_day}</div>${bar(emergencyUsed, budget.emergency_per_day, "emergency")}
        <div class="small muted">${t("nur Schutzschritte")}</div></div>`,
      html`<div class="tile"><div class="small muted">${t("Letzte Stunde")}</div>
        <div class="value">${budget.used_hour} / ${budget.per_hour}</div>${bar(budget.used_hour, budget.per_hour)}</div>`,
    ];
  }

  /** A value waiting to be written, "write now" and a lapsed "write now". */
  _renderPending(deviceId, guard) {
    const time = (iso) => new Date(iso).toLocaleString(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
    const shadow = guard.shadow !== false;
    const pending = guard.pending;
    const lastWriteNow = guard.write_now?.last;
    // "write now" sent: waiting until the tick ran (cleared in _loadStatus)
    const sent = Boolean(this._writeNow[deviceId]);
    const pendingText = !pending
      ? null
      : pending.due_at
        ? (shadow
          ? t("ausstehend: {value} °C ({reason}), würde um {time} geschrieben", { value: one(pending.value_c), reason: WRITE_REASONS()[pending.reason] ?? pending.reason, time: time(pending.due_at) })
          : t("ausstehend: {value} °C ({reason}), wird um {time} geschrieben", { value: one(pending.value_c), reason: WRITE_REASONS()[pending.reason] ?? pending.reason, time: time(pending.due_at) }))
        : t("ausstehend: {value} °C ({reason}), wartet: {why}", { value: one(pending.value_c), reason: WRITE_REASONS()[pending.reason] ?? pending.reason, why: (pending.held === "budget" && BUDGET_LIMITS()[pending.budget]) || (HELD()[pending.held] ?? pending.held) });
    return html`
      ${pendingText ? html`<p class="small">${pendingText}</p>` : nothing}
      ${!shadow && (pending || sent)
        ? html`<div class="actions">
            <button class="secondary" ?disabled=${sent} @click=${() => this._sendWriteNow(deviceId)}>${t("Jetzt schreiben")}</button>
            ${sent ? html`<span class="small muted">${t("wird geschrieben …")}</span>` : nothing}
          </div>`
        : nothing}
      ${lastWriteNow && !lastWriteNow.done
        ? html`<p class="small warn-text">${t("„Jetzt schreiben“ verfallen {time}: {why}", { time: time(lastWriteNow.at), why: HELD()[lastWriteNow.reason] ?? lastWriteNow.reason })}</p>`
        : nothing}
    `;
  }

  /** Whether the heat pump took the last written value over. */
  _renderAdopt(guard) {
    if (guard.adopt?.missing) {
      return html`<p class="small warn-text">${t("Zuletzt geschriebener Wert {value} °C von der Wärmepumpe nicht übernommen.", { value: one(guard.adopt.value_c) })}</p>`;
    }
    if (guard.adopt?.state === "limited") {
      return html`<p class="small warn-text">${t("Geschrieben {value} °C, wirksamer Vorlauf-Soll {effective} °C: die Wärmepumpe begrenzt selbst. Obergrenze des Stellwerts höchstens auf diesen Wert stellen.", { value: one(guard.adopt.value_c), effective: one(guard.adopt.effective_c) })}</p>`;
    }
    return nothing;
  }

  /** "Write now": the next tick writes the pending value without waiting for the spacing (only when active). */
  async _sendWriteNow(deviceId) {
    this._writeNow = { ...this._writeNow, [deviceId]: true };
    try {
      await api.heatPumpWriteNow(deviceId);
      this._error = null;
    } catch (err) {
      const { [deviceId]: _, ...rest } = this._writeNow;
      this._writeNow = rest;
      this._error = t("„Jetzt schreiben“ nicht möglich: {error}", { error: refused(err) });
    }
  }

  /** Budget, pending value, the last writes, counts per day. */
  _renderGuard(deviceId, guard, writes) {
    const time = (iso) => {
      const at = new Date(iso);
      return at.toDateString() === new Date().toDateString()
        ? at.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })
        : at.toLocaleString(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
    };
    const minutes = (s) => (s == null ? "–" : decimal((s / 60).toFixed(0)));
    const shadow = guard.shadow !== false;
    const params = guard.parameters ?? {};
    return html`
      ${guard.block && guard.block_reason === "foreign"
        ? html`<div class="alert warn" role="status">${t("Raumthermostat-Sperre aktiv, nicht von Sunflow gesetzt: Die Wärmepumpe heizt nicht. Sunflow hebt sie nicht auf – bitte selbst aufheben, wenn sie nicht gewollt ist.")}</div>`
        : nothing}
      ${this._renderAdopt(guard)}
      <div class="title-row"><h3>${t("Budget heute")}</h3></div>
      <p class="help small">${t("Mindestabstand zwischen zwei Schreibvorgängen {normal} min, bei Schutzschritten (Wiederanlauf, Nachführen) {protect} min; dazwischen merkt Sunflow nur den letzten Wert. Die erste Änderung nach einer Ruhepause geht sofort hinaus. Bei „Nur Lernen“ zählt Sunflow, was es schreiben würde.", { normal: minutes(params.min_interval_s), protect: minutes(params.protect_interval_s) })}</p>
      <div class="tiles">${this._budgetTiles(guard)}</div>
      ${this._renderPending(deviceId, guard)}
      <div class="row2">
        <div>
          <div class="title-row"><h3>${shadow ? t("Würde schreiben (zuletzt)") : t("Schreibvorgänge (zuletzt)")}</h3></div>
          <p class="help small">${t("„echt“: an die Wärmepumpe geschrieben; „würde“: nur ausgerechnet (Nur Lernen).")}</p>
          ${guard.writes?.length
            ? html`<table>
                <thead><tr><th>${t("Zeit")}</th><th>${t("Wert")}</th><th>${t("Grund")}</th><th></th></tr></thead>
                <tbody>${guard.writes.slice(0, 10).map((w) => html`<tr>
                  <td>${time(w.at)}</td>
                  <td>${w.reason === "block_on" || w.reason === "block_off" ? "–" : html`${one(w.from_c)} → <strong>${one(w.value_c)}</strong>`}</td>
                  <td>${WRITE_REASONS()[w.reason] ?? w.reason}${w.manual ? ` (${t("manuell")})` : ""}${w.block_reason ? ` – ${BLOCK_REASONS()[w.block_reason] ?? w.block_reason}` : ""}</td>
                  <td><span class="tag ${w.shadow === false ? "real" : ""}">${w.shadow === false ? t("echt") : t("würde")}</span></td>
                </tr>`)}</tbody>
              </table>`
            : html`<p class="small muted">${shadow ? t("würde noch nichts schreiben") : t("noch nichts geschrieben")}</p>`}
        </div>
        <div>${this._renderWriteCounts(writes)}</div>
      </div>
    `;
  }

  /** Per day: writes by reason and compressor stops, against the budget. */
  _renderWriteCounts(writes) {
    if (!writes) return nothing;
    if (writes.error) return html`<p class="small warn-text">${t("Zählung nicht verfügbar: {error}", { error: writes.error })}</p>`;
    const budget = writes.budget ?? {};
    const day = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(locale(), { weekday: "short", day: "2-digit", month: "2-digit" });
    const over = (count, limit) => (limit != null && count > limit ? "warn-text" : "");
    return html`
      <div class="title-row"><h3>${t("Schreibvorgänge je Tag")}</h3></div>
      <p class="help small">${t("Budget: {normal} Schreibvorgänge je Tag, dazu {emergency} nur für Schutzschritte (Wiederanlauf, Nachführen), höchstens {hour} je Stunde; der Tag folgt der Zeitzone von Home Assistant. Ist das Budget erschöpft, wartet der Wert. Die Raumthermostat-Sperre zählt nicht (nicht im EEPROM).", { normal: budget.per_day ?? "–", emergency: budget.emergency_per_day ?? "–", hour: budget.per_hour ?? "–" })}</p>
      <table>
        <thead><tr>
          <th>${t("Tag")}</th><th>${t("normal")}</th><th>${t("Wiederanlauf")}</th><th>${t("Nachführen")}</th>
          <th>${t("Sperre an/aus")}</th><th>${t("Kompressor-Stopps")}</th>
        </tr></thead>
        <tbody>
          ${writes.days.map((d) => html`<tr>
            <td>${day(d.date)}</td>
            <td class=${over(d.setpoint, budget.per_day)}>${d.normal}</td>
            <td class=${over(d.setpoint, (budget.per_day ?? 0) + (budget.emergency_per_day ?? 0))}>${d.start}</td>
            <td class=${over(d.setpoint, (budget.per_day ?? 0) + (budget.emergency_per_day ?? 0))}>${d.track}</td>
            <td>${d.block_on}/${d.block_off}</td>
            <td>${d.stops ?? "–"}</td>
          </tr>`)}
        </tbody>
      </table>
    `;
  }

  // ---------- Learned ----------

  /** What Sunflow knows about house and heat pump: the heating curve as a diagram to adjust, the measured
   * behaviour of the heat pump as a table and, for the first heat pump, the house model of the planning. */
  _renderLearned(device, first) {
    const curve = device.state.flow.curve;
    return html`
      <div class="part">
        <div class="title-row"><h3>${t("Heizkurve")}</h3></div>
        <p class="help small">${t("Der Vorlauf im Heizbetrieb, der den Raum beim aktuellen Raum-Soll hält, über der Außentemperatur. Gestrichelt: die Startkurve. Durchgezogen: die gelernte Kurve. Kleine Punkte: was den Raum in den beobachteten Stunden gehalten hat (gemessener Vorlauf, um die Drift des Raums bereinigt). Große Punkte: je Bereich der Außentemperatur ein Griff – nach oben ziehen, wenn es bei diesem Wetter zu kalt wird, nach unten, wenn es zu warm wird (auch mit den Pfeiltasten). Ein gesetzter Punkt gilt, bis neue Messungen aus seinem Bereich ihn ablösen; was bei anderem Wetter gelernt ist, bleibt.")}</p>
        ${!curve ? html`<p class="small muted">${t("Keine Heizkurve.")}</p>` : this._renderHoldCurve(device)}
        ${curve ? this._sub(`curve_start:${device.id}`, t("Startwerte und Einzelheiten der Heizkurve"), this._curveStartSummary(curve), null,
          () => html`${this._renderCurveTiles(device)}
            ${this._renderCurveStart(device, curve)}
            ${this._houseModel?.model?.usable ? this._renderPreview(device) : nothing}`) : nothing}
      </div>
      ${first ? this._renderHouseEveryday() : nothing}
    `;
  }

  /** What the house model says in everyday terms (design/heat_pump.md 14.1), the room of the next hours without
   * heating and with the highest heat output delivered so far, and whether the planning uses the model. */
  _renderHouseEveryday() {
    const result = this._houseModel;
    const e = result?.everyday;
    const n1 = (v) => decimal(String(Number(Number(v).toFixed(1))));
    const hours = (h) => (h < 1.5 ? t("etwa einer Stunde") : t("etwa {h} Stunden", { h: Math.round(h) }));
    return html`
      <div class="part">
        <div class="title-row"><h3>${t("Dein Haus")}</h3><span class="small muted">${this._houseModelSummary()}</span></div>
        ${!e
          ? html`<p class="small muted">${result?.state === "ok"
            ? t("Noch nicht berechnet.")
            : t("Sobald die Heizkurve und die gemessene Wärme reichen, steht hier, wie schnell das Haus auskühlt und aufheizt.")}</p>`
          : html`
            <ul class="facts">
              <li>${t("Ohne Heizung kühlt das Haus bei {outside} °C außen in {hours} Stunden um etwa {k} K ab.", { outside: n1(e.cool_outside_c), hours: e.cool_hours, k: n1(e.cool_k) })}</li>
              ${e.heat_power_w == null
                ? html`<li>${t("Wie schnell die Wärmepumpe aufheizt, steht hier, sobald ihre Leistung aus einigen Stunden gleichmäßigen Heizens bekannt ist.")}</li>`
                : html`<li>${e.heat_hours == null
                    ? t("Mit der bisher höchsten Leistung ({kw} kW) schafft die Wärmepumpe 1 K wärmer bei {outside} °C außen nicht in drei Tagen.", { kw: n1(e.heat_power_w / 1000), outside: n1(e.heat_outside_c) })
                    : t("1 K wärmer heizen dauert bei {outside} °C außen mit der bisher höchsten Leistung ({kw} kW) {hours}.", { kw: n1(e.heat_power_w / 1000), outside: n1(e.heat_outside_c), hours: hours(e.heat_hours) })}</li>`}
              <li>${e.gains_w > 0
                ? t("Personen, Geräte und Sonne bringen im Mittel etwa {kw} kW.", { kw: n1(e.gains_w / 1000) })
                : t("Wärme von Personen, Geräten und Sonne ist im Mittel nicht zu erkennen.")}</li>
            </ul>
            <div class="diagram">${trendChart(e.trend)}</div>
            <p class="help small">${e.trend?.full
              ? t("Raumtemperatur ab jetzt, wenn die Heizung ganz aus bliebe oder die Wärmepumpe mit der bisher höchsten Leistung liefe – daran sieht man, wie träge das Haus ist. Die Außentemperatur bleibt dabei wie jetzt; die Wärmepumpe kann auch mehr können.")
              : t("Raumtemperatur ab jetzt, wenn die Heizung ganz aus bliebe – daran sieht man, wie träge das Haus ist. Die Außentemperatur bleibt dabei wie jetzt.")}</p>`}
        <p class="small muted">${result?.used ? t("Vorheizen in der Planung: angezeigt (Sunflow plant es noch nicht ein).") : t("Vorheizen in der Planung: noch nicht (siehe „Einzelheiten der Regelung“ → „Kennwerte des Hauses“).")}</p>
      </div>
    `;
  }

  /** The hold curve as a chart with handles to drag, what it rests on, and the actions on it. */
  _renderHoldCurve(device) {
    const chart = this._curve[device.id];
    if (!chart) return html`<p class="small muted">${t("Lade …")}</p>`;
    if (chart.error) return html`<p class="small error-text">${t("Heizkurve nicht verfügbar: {error}", { error: chart.error })}</p>`;
    const pending = this._curvePending[device.id] ?? {};
    const moved = Object.entries(pending).map(([outside, flow]) => ({
      outside: Number(outside), flow, from: chart.handles.find((h) => h.outside_c === Number(outside))?.flow_c,
    })).sort((a, b) => a.outside - b.outside);
    const since = chart.since ? new Date(chart.since).toLocaleString(locale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : null;
    return html`
      <div class="diagram">${holdCurveChart(chart, {
        pending,
        onMove: (outside, flow) => (this._curvePending = { ...this._curvePending, [device.id]: { ...pending, [outside]: flow } }),
      })}</div>
      <div class="legend">
        <span><i style="background: var(--sf-series-2)"></i>${t("gelernte Kurve")}</span>
        <span><i class="dash" style="border-color: var(--sf-series-2)"></i>${t("Startkurve")}</span>
        <span><i class="knob" style="background: var(--sf-series-1); opacity: .45"></i>${t("beobachtet")}</span>
        <span><i class="knob" style="background: var(--sf-series-2)"></i>${t("Griff mit Messungen")}</span>
        <span><i class="knob hollow"></i>${t("Griff ohne Messungen")}</span>
        <span><i class="knob" style="background: var(--sf-series-4)"></i>${t("von dir gesetzt")}</span>
        <span><i class="box" style="background: var(--sf-ok)"></i>${t("Grenzen des Stellwerts")}</span>
      </div>
      ${moved.length
        ? html`<div class="group">
            <p class="small"><strong>${t("Noch nicht gespeichert:")}</strong>
              ${moved.map((m) => t("außen {outside} °C: {from} → {to} °C", { outside: one(m.outside), from: one(m.from), to: one(m.flow) })).join(" · ")}</p>
            <div class="actions">
              <button class="primary" ?disabled=${this._busy} @click=${() => this._saveCurvePoints(device.id)}>${t("Übernehmen")}</button>
              <button class="secondary" ?disabled=${this._busy} @click=${() => this._dropCurvePending(device.id)}>${t("Verwerfen")}</button>
            </div>
          </div>`
        : nothing}
      <p class="small">${this._curveBasis(device).text} <span class="muted">${since ? t("Lernen seit {time}.", { time: since }) : t("Lernen beginnt mit dem ersten Messwert.")}</span></p>
      <div class="actions">
        <button class="secondary" ?disabled=${this._busy || !(chart.points ?? []).length} @click=${() => this._clearCurvePoints(device.id)}>${t("Eigene Punkte entfernen")}</button>
        <button class="secondary" ?disabled=${this._busy} @click=${() => this._restartCurve(device.id)}>${t("Lernen neu beginnen")}</button>
      </div>
      `;
  }

  /** Inertia, share of heating and how the room went lately (from the chart of the hold curve). */
  _renderCurveTiles(device) {
    const chart = this._curve[device.id];
    if (!chart || chart.error) return nothing;
    const tile = (...args) => this._tile(...args);
    const latest = chart.latest;
    return html`
      <div class="tiles">
        ${tile(t("Trägheit"), t("{hours} h je K", { hours: chart.inertia_h }), t("so lange braucht der Raum je Kelvin Vorlauf"))}
        ${tile(t("Heizbetrieb"), `${Math.round(chart.share * 100)} %`, t("Anteil der Zeit ohne Warmwasser, Abtauen, Pausen"))}
        ${latest
          ? tile(t("Raum zuletzt"), t("{drift} K in 12 h", { drift: signedNumber(latest.drift_k_h * 12) }),
            Math.abs(latest.surplus_k) < 0.25 ? t("der Vorlauf hat den Raum gehalten")
              : latest.surplus_k > 0 ? t("Vorlauf lag {k} K über dem, was den Raum hält", { k: one(latest.surplus_k) })
                : t("Vorlauf lag {k} K unter dem, was den Raum hält", { k: one(-latest.surplus_k) }))
          : nothing}
      </div>
    `;
  }

  _dropCurvePending(deviceId) {
    const { [deviceId]: _, ...rest } = this._curvePending;
    this._curvePending = rest;
  }

  async _curveAction(deviceId, action, failed) {
    this._busy = true;
    try {
      const chart = await action();
      if (chart?.curve) this._curve = { ...this._curve, [deviceId]: chart };
      this._dropCurvePending(deviceId);
      this._error = null;
      await this._loadStatus();
    } catch (err) {
      this._error = failed(refused(err));
    } finally {
      this._busy = false;
    }
  }

  /** Save the handles that were moved, one point per range of the outside temperature. */
  async _saveCurvePoints(deviceId) {
    const pending = Object.entries(this._curvePending[deviceId] ?? {});
    await this._curveAction(deviceId, async () => {
      let chart = null;
      for (const [outside, flow] of pending) chart = await api.setHeatPumpCurvePoint(deviceId, Number(outside), flow);
      return chart;
    }, (error) => t("Punkte der Heizkurve nicht gespeichert: {error}", { error }));
  }

  async _clearCurvePoints(deviceId) {
    await this._curveAction(deviceId, () => api.clearHeatPumpCurvePoints(deviceId),
      (error) => t("Eigene Punkte nicht entfernt: {error}", { error }));
  }

  async _restartCurve(deviceId) {
    if (!(await confirmDialog({
      title: t("Lernen neu beginnen?"),
      text: t("Was Sunflow bisher über die Heizkurve gelernt hat und deine gesetzten Punkte zählen dann nicht mehr. Es gelten wieder die Startwerte, bis neue Stunden beobachtet sind. Die Aufzeichnung selbst bleibt."),
      confirm: t("Neu beginnen"),
    }))) {
      return;
    }
    await this._curveAction(deviceId, async () => {
      await api.restartHeatPumpCurve(deviceId);
      return api.heatPumpCurve(deviceId);
    }, (error) => t("Lernen nicht neu begonnen: {error}", { error }));
  }

  /** Start values of the heating curve: editable, read from the heat pump or taken over from the learned curve. */
  _renderCurveStart(device, curve, named = false) {
    const stored = device.curve_start ?? {};
    const edit = this._curveEdit[device.id];
    const value = (key) => (edit ? edit[key] : toDisplay(key === "slope" ? curve.start_slope : curve.start_shift_k, ""));
    const set = (key, text) => (this._curveEdit = { ...this._curveEdit, [device.id]: { slope: value("slope"), shift: value("shift"), [key]: text } });
    const own = device.state?.flow?.heat_pump_slope;
    const range = t("Steilheit {min}–{max} (Bereich der Wärmepumpe), Verschiebung ±{shift} K", {
      min: two(stored.slope_min ?? 0), max: two(stored.slope_max ?? 3), shift: decimal(String(stored.shift_max_k ?? 10)) });
    return html`
      <div class="group">
        <div class="title-row"><h3>${named ? t("Startwerte der Heizkurve ({name})", { name: device.name }) : t("Startwerte der Heizkurve")}</h3>
          <span class="small muted">${SLOPE_SOURCES()[stored.source ?? curve.start_source] ?? ""}</span></div>
        <p class="help small">${t("Die Gerade, zu der das Lernen hinzieht: Vorlauf = Raum-Soll + (Steilheit · (Raum-Soll − Außen) + Verschiebung) ÷ Anteil der Zeit, in der geheizt wird. Ohne eigene Werte liest Sunflow die Steilheit einmal aus der Wärmepumpe (HPSU „Heizkurve“; eine Verschiebung kennt sie nicht, dann 0 K). Eine Änderung wirkt sofort; die beobachteten Stunden bleiben und werden neu verrechnet. „Gelerntes übernehmen“ macht die gelernte Gerade zum Start. Die Kurve selbst verschiebst du im Diagramm darüber.")}</p>
        <div class="fields">
          <label class="field narrow">
            <span class="field-label">${t("Steilheit S")}</span>
            <span class="input-unit"><input inputmode="decimal" .value=${value("slope")} @input=${(e) => set("slope", e.target.value)}></span>
          </label>
          <label class="field narrow">
            <span class="field-label">${t("Verschiebung P")}</span>
            <span class="input-unit"><input inputmode="decimal" .value=${value("shift")} @input=${(e) => set("shift", e.target.value)}> K</span>
          </label>
        </div>
        <p class="small muted">${range}</p>
        <div class="actions">
          ${edit
            ? html`<button class="primary" ?disabled=${this._busy} @click=${() => this._saveCurveStart(device, device.id)}>${t("Speichern")}</button>
                <button class="secondary" @click=${() => { const { [device.id]: _, ...rest } = this._curveEdit; this._curveEdit = rest; }}>${t("Abbrechen")}</button>`
            : nothing}
          <button class="secondary" ?disabled=${this._busy || own == null} @click=${() => this._takeCurveStart(device.id, "heat_pump")}>
            ${own == null ? t("Aus der Wärmepumpe neu einlesen") : t("Aus der Wärmepumpe neu einlesen ({slope})", { slope: two(own) })}</button>
          <button class="secondary" ?disabled=${this._busy || !curve.hours} @click=${() => this._takeCurveStart(device.id, "learned")}>${t("Gelerntes übernehmen")}</button>
        </div>
      </div>`;
  }

  /** The entered slope and shift of the start values (while editing), else null: the stored start values. */
  _enteredCurve(deviceId) {
    const edit = this._curveEdit[deviceId];
    if (!edit) return { slope: null, shiftK: null };
    const slope = fromDisplay(edit.slope, "");
    const shiftK = fromDisplay(edit.shift, "");
    return { slope: Number.isFinite(slope) && slope >= 0 ? slope : null, shiftK: Number.isFinite(shiftK) ? shiftK : null };
  }

  /** Load the preview when days or entered values changed (shortly after typing stops), at least hourly. */
  _schedulePreview(deviceId) {
    const days = this._previewDays[deviceId] ?? 2;
    const entered = this._enteredCurve(deviceId);
    const key = `${days}|${entered.slope}|${entered.shiftK}|${this._house?.climate?.setpoint_c ?? ""}|${Math.floor(Date.now() / 3600e3)}`;
    if (this._previewKey[deviceId] === key) return;
    this._previewKey[deviceId] = key;
    clearTimeout(this._previewTimer);
    this._previewTimer = setTimeout(async () => {
      try {
        const preview = await api.heatPumpPreview(deviceId, { days, ...entered });
        if (this._previewKey[deviceId] === key) this._preview = { ...this._preview, [deviceId]: preview };
      } catch (err) {
        if (this._previewKey[deviceId] === key) this._preview = { ...this._preview, [deviceId]: { state: "error", error: err.message } };
      }
    }, this._preview[deviceId] ? 400 : 0);
  }

  /** Preview of the heating curve (design 16): how the room develops with the current and the entered curve. */
  _renderPreview(device) {
    queueMicrotask(() => this._schedulePreview(device.id));
    const preview = this._preview[device.id];
    const days = this._previewDays[device.id] ?? 2;
    const clock = (iso) => new Date(iso).toLocaleString(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
    const reach = (v) => (v?.reach_at ? clock(v.reach_at) : t("nicht in {days} Tagen", { days }));
    const daysSeg = html`<div class="seg small-seg" role="group" aria-label=${t("Zeitraum")}>
      ${[1, 2, 3, 4, 5, 6, 7].map((d) => html`<button class=${days === d ? "on" : ""} aria-pressed=${days === d}
        @click=${() => { this._previewDays = { ...this._previewDays, [device.id]: d }; }}>${d === 1 ? t("1 Tag") : t("{days} Tage", { days: d })}</button>`)}
    </div>`;
    let body;
    if (!preview) body = html`<p class="small muted">${t("Lade …")}</p>`;
    else if (preview.state === "error") body = html`<p class="small error-text">${t("Vorschau nicht verfügbar: {error}", { error: preview.error })}</p>`;
    else if (preview.state !== "ok") body = html`<p class="small muted">${t("Noch kein Hausmodell, siehe „Kennwerte des Hauses“.")}</p>`;
    else {
      const m = preview.model;
      const tile = (...args) => this._tile(...args);
      body = html`
        <div class="diagram">${previewChart(preview)}</div>
        <div class="legend">
          <span><i style="background: var(--sf-series-1)"></i>${t("Raum-Ist gemessen")}</span>
          <span><i class="dash" style="border-color: var(--sf-series-1)"></i>${t("Modell")}</span>
          <span><i style="background: var(--sf-muted)"></i>${t("aktuelle Kurve (S {s}, P {p} K)", { s: two(preview.current.slope), p: signedNumber(preview.current.shift_k) })}</span>
          <span><i style="background: var(--sf-series-2)"></i>${t("eingegeben (S {s}, P {p} K)", { s: two(preview.entered.slope), p: signedNumber(preview.entered.shift_k) })}</span>
          <span><i class="dash" style="border-color: var(--sf-series-4)"></i>${t("Raum-Soll {value} °C", { value: one(preview.setpoint_c) })}</span>
        </div>
        <div class="tiles">
          ${tile(t("Soll erreicht – eingegeben"), reach(preview.entered), t("nach {days} Tagen {value} °C", { days, value: one(preview.entered.end_c) }))}
          ${tile(t("Soll erreicht – aktuelle Kurve"), reach(preview.current), t("nach {days} Tagen {value} °C", { days, value: one(preview.current.end_c) }))}
          ${m.test_rms_k != null ? tile(t("Genauigkeit des Modells"), `±${decimal(Number(m.test_rms_k).toFixed(2))} K`, t("Test letzte 24 h")) : nothing}
        </div>
        <p class="small muted">${preview.outside_source === "forecast" ? t("Außen: Wetterprognose.") : t("Außen: keine Prognose, gemessener Wert konstant.")}
          ${t("Gerechnet wird nur die Heizkurve, ohne Korrektur; Warmwasser und Abtauen wie im Mittel der letzten 7 Tage ({share} % Heizbetrieb).", { share: Math.round(m.share * 100) })}</p>`;
    }
    return html`
      <div class="group">
        <div class="title-row"><h3>${t("Vorschau")}</h3>${daysSeg}</div>
        <p class="help small">${t("Was die Heizkurve mit dem Raum machen würde: das Hausmodell (siehe „Kennwerte des Hauses“) rechnet den Raum mit der aktuellen Kurve und mit den oben eingegebenen Startwerten (noch nicht gespeichert) voraus. Links gemessen und Modell zum Vergleich. Nur Anzeige – erst „Speichern“ ändert die Kurve.")}</p>
        ${body}
      </div>`;
  }

  async _saveCurveStart(device, deviceId) {
    const edit = this._curveEdit[deviceId];
    const stored = device.curve_start ?? {};
    const low = stored.slope_min ?? 0;
    const high = stored.slope_max ?? 3;
    const limit = stored.shift_max_k ?? 10;
    const slope = fromDisplay(edit.slope, "");
    const shift = fromDisplay(edit.shift, "");
    if (slope == null || shift == null || slope < low || slope > high || Math.abs(shift) > limit) {
      this._error = t("Startwerte: Steilheit {min}–{max}, Verschiebung ±{shift} K.", { min: two(low), max: two(high), shift: decimal(String(limit)) });
      return;
    }
    this._busy = true;
    try {
      await api.setHeatPumpCurveStart(deviceId, slope, shift);
      const { [deviceId]: _, ...rest } = this._curveEdit;
      this._curveEdit = rest;
      this._error = null;
      await this._loadStatus();
    } catch (err) {
      this._error = t("Startwerte konnten nicht gespeichert werden: {error}", { error: refused(err) });
    } finally {
      this._busy = false;
    }
  }

  async _takeCurveStart(deviceId, origin) {
    this._busy = true;
    try {
      await api.takeHeatPumpCurveStart(deviceId, origin);
      const { [deviceId]: _, ...rest } = this._curveEdit;
      this._curveEdit = rest;
      this._error = null;
      await this._loadStatus();
    } catch (err) {
      this._error = t("Startwerte nicht übernommen: {error}", { error: refused(err) });
    } finally {
      this._busy = false;
    }
  }

  /** In one line: stops in heating today, and how many of the latest ones were the heat pump's shutdown rule. */
  _stopsSummary(deviceId, learned) {
    const stops = learned?.stops ?? [];
    const today = this._writes[deviceId]?.days?.[0]?.stops;
    const rule = stops.filter((s) => s.rule && !s.refuted).length;
    return [
      today == null ? null : t("heute {count} im Heizbetrieb", { count: today }),
      !stops.length ? t("noch keine aufgezeichnet")
        : rule ? t("von den letzten {count} waren {rule} die Abschaltregel", { count: stops.length, rule })
          : t("von den letzten {count} keine durch die Abschaltregel", { count: stops.length }),
    ].filter(Boolean).join(" · ");
  }

  /** Compressor stops of the last days with their class and how far Tv was above the effective setpoint. */
  _renderStops(learned) {
    const stops = learned?.stops ?? [];
    const counts = learned?.stop_counts ?? {};
    const time = (iso) => new Date(iso).toLocaleString(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
    const k = (v) => (v == null ? "–" : `${v >= 0 ? "+" : "−"}${decimal(Math.abs(v).toFixed(1))}`);
    return html`
      <p class="small muted">${t("In der ganzen Aufzeichnung: {counts}", { counts: Object.entries(counts).filter(([, n]) => n).map(([kind, n]) => `${STOP_KINDS()[kind] ?? kind} ${n}`).join(" · ") || "–" })}</p>
      ${stops.length
        ? html`<table>
            <thead><tr><th>${t("Zeit")}</th><th>${t("Art")}</th><th>${t("Vorlauf")}</th><th>${t("Soll")}</th><th>${t("über Soll")}</th><th>UART</th></tr></thead>
            <tbody>${stops.map((s) => html`<tr>
              <td>${time(s.at)}</td>
              <td class=${s.rule && !s.refuted ? "warn-text" : ""}>${s.rule ? (s.refuted ? t("Abschaltregel (widerlegt)") : t("Abschaltregel")) : STOP_KINDS()[s.kind] ?? s.kind}</td>
              <td>${one(s.peak_c)} °C</td>
              <td>${one(s.setpoint_c)} °C</td>
              <td>${k(s.margin_k)} K</td>
              <td>${k(s.margin_uart_k)} K</td>
            </tr>`)}</tbody>
          </table>`
        : html`<p class="small muted">${t("Noch keine Abschaltungen aufgezeichnet.")}</p>`}
    `;
  }

  // ---------- House model ----------

  _houseModelSummary() {
    const result = this._houseModel;
    if (!result) return "";
    if (result.state === "ok") {
      if (result.used) return t("wird genutzt");
      if (result.plan_model === "off") return t("Nutzung aus");
      return result.model?.plausible ? t("noch nicht genutzt") : t("noch nicht plausibel");
    }
    return {
      learning: t("misst den Übergang: {hours} von {total} h Heizbetrieb", { hours: Math.round(result.heating_hours ?? 0), total: result.transfer_hours ?? 24 }),
      pending: t("Lade …"),
      no_heat: t("Wärme nicht gemessen"),
      no_curve: t("noch keine Heizkurve"),
      no_rooms: t("keine Räume"),
      no_heat_pump: t("keine Wärmepumpe"),
      other_heat_pump: t("aus der ersten Wärmepumpe"),
      error: t("nicht verfügbar"),
    }[result.state] ?? "";
  }

  /** The house in values that come from the heating curve and one measurement (design/heat_pump.md 14.1), how
   * well it predicts and whether the planning uses it (14.2). */
  _renderHouseModel() {
    const result = this._houseModel;
    if (!result) return html`<p class="small muted">${t("Lade …")}</p>`;
    const messages = {
      error: t("Nicht verfügbar: {error}", { error: result.error ?? "" }),
      pending: t("Wird gerade berechnet …"),
      no_rooms: t("Noch keine Räume: unter Einstellungen → Wärmepumpe hinzufügen."),
      no_heat_pump: t("Keine Wärmepumpe eingerichtet."),
      no_curve: t("Noch keine Heizkurve: das Hausmodell entsteht aus ihr."),
      no_heat: t("Die Wärmepumpe meldet keine Wärme: ohne Wärmemessung lässt sich der Übergang Wasser → Haus nicht messen und es gibt kein Hausmodell. Ein Wärmemengenzähler lässt sich unter Einstellungen → Wärmepumpe wählen."),
      other_heat_pump: t("Das Hausmodell kommt aus der Heizkurve der ersten Wärmepumpe ({name}).", { name: result.first ?? "" }),
      learning: t("Noch zu wenig Heizbetrieb mit gemessener Wärme ({hours} h), um den Übergang Wasser → Haus zu messen.", { hours: Math.round(result.heating_hours ?? 0) }),
    };
    if (messages[result.state]) return html`<p class="small muted">${messages[result.state]}</p>`;
    const m = result.model;
    return html`
      ${m ? this._renderHouseValues(m) : nothing}
      ${m ? this._renderHouseChecks(result, m) : nothing}
      ${result.chart?.length ? this._renderHouseChart(result.chart) : nothing}
    `;
  }

  /** Plausible, tested, used. */
  _renderHouseChecks(result, m) {
    const v2 = (v) => decimal(v.toFixed(2));
    const check = (ok, label, note) => html`<li class=${ok ? "" : "warn-text"}>${ok ? "✓" : "✗"} ${label}${note ? html` <span class="muted">– ${note}</span>` : nothing}</li>`;
    const tested = m.test_rms_k != null && m.stay_rms_k != null;
    return html`
      <ul class="checks small">
        ${check(m.plausible, t("plausibel"), m.plausible ? null : m.implausible.map((n) => HOUSE_VALUE_NAMES()[n] ?? n).join(", "))}
        ${check(tested && m.test_rms_k < m.stay_rms_k, t("Test: die letzten 24 h mit den Werten von davor vorhergesagt"),
          tested ? t("Modell ± {model} K, „Temperatur bleibt“ ± {stay} K", { model: v2(m.test_rms_k), stay: v2(m.stay_rms_k) }) : t("noch nicht möglich"))}
      </ul>
      <p class="small ${result.used ? "muted" : "warn-text"}">${result.used
        ? t("Die Planung nutzt das Modell.")
        : result.plan_model === "off"
          ? t("Die Planung nutzt das Modell nicht (ausgeschaltet).")
          : t("Die Planung nutzt das Modell noch nicht: kein Vorheizen, Planziel ist der Raum-Soll.")} ${t("Einstellbar unter Planung → Raumheizung.")}</p>`;
  }

  /** The values of the house, each with where it comes from. */
  _renderHouseValues(m) {
    const c = m.curve;
    const rows = [
      [t("Übergang Wasser → Haus"), `${m.transfer_w_per_k} ± ${m.transfer_spread} W/K`,
        t("gemessen: Wärme je Kelvin Vorlauf über dem Raum, aus {hours} h Heizbetrieb (Bestimmtheit {r2})", { hours: decimal(m.transfer_hours.toFixed(0)), r2: decimal(m.transfer_r2.toFixed(2)) })],
      [t("Wärmeverlust"), `${m.loss_w_per_k} W/K`,
        t("Übergang × Steilheit der Heizkurve ({s}); bei −10 °C außen und 20 °C innen etwa {kw} kW", { s: decimal(c.slope.toFixed(2)), kw: decimal((m.loss_w_per_k * 30 / 1000).toFixed(1)) })],
      [t("Gewinne"), `${m.gains_w > 0 ? "+" : ""}${m.gains_w} W`,
        t("− Übergang × Verschiebung der Heizkurve ({p} K): Personen, Geräte, Sonne im Mittel", { p: signedNumber(c.shift_k) })],
      [t("Wärmespeicher"), `${decimal(m.storage_kwh_per_k.toFixed(1))} kWh/K`, t("Übergang × Trägheit der Heizkurve ({h} h)", { h: c.inertia_h })],
      [t("Zeitkonstante"), m.tau_h != null ? `${m.tau_h} h` : "–", t("Wärmespeicher ÷ Wärmeverlust: so langsam folgt das Haus einer Änderung")],
    ];
    return html`
      <table class="values">
        <thead><tr><th>${t("Größe")}</th><th>${t("Wert")}</th><th>${t("Herkunft")}</th></tr></thead>
        <tbody>${rows.map(([name, value, basis]) => html`<tr><td>${name}</td><td><strong>${value}</strong></td><td class="muted">${basis}</td></tr>`)}</tbody>
      </table>
      <p class="small muted">${t("Heizkurve aus {hours} h ({pct} % gelernt), Heizbetrieb bei außen {min} bis {max} °C.", {
        hours: decimal(c.hours.toFixed(0)), pct: c.learned_pct, min: decimal(m.outside_min_c.toFixed(1)), max: decimal(m.outside_max_c.toFixed(1)),
      })}</p>
    `;
  }

  /** Whether the planning uses the house model: off, auto (when usable) or on (when plausible). */
  _renderPlanModel(result) {
    const current = result.plan_model ?? "auto";
    const option = (value, label) => html`<button class=${current === value ? "on" : ""} aria-pressed=${current === value}
      ?disabled=${this._climateBusy} @click=${() => this._setPlanModel(value)}>${label}</button>`;
    return html`
      <div class="field">
        <span class="field-label">${t("Hausmodell in der Planung")}</span>
        <div class="seg" role="group" aria-label=${t("Hausmodell in der Planung")}>
          ${option("off", t("Aus"))}${option("auto", t("Automatisch"))}${option("on", t("Immer"))}
        </div>
        <span class="help small">${t("Automatisch: sobald das Modell plausibel ist und die letzten 24 Stunden besser vorhersagt als „Temperatur bleibt“. Immer: sobald es plausibel ist. Aus: kein Vorheizen, Planziel ist der Raum-Soll.")}</span>
      </div>
    `;
  }

  async _setPlanModel(value) {
    await this._setClimate({ plan_model: value });
    this._loadHouseModel();
  }

  _renderHouseChart(points) {
    return html`
      <div class="title-row"><h3>${t("Letzte 7 Tage")}</h3></div>
      <div class="legend">
        <span><i style=${`background: ${SERIES_COLORS[0]}`}></i>${t("gemessen")}</span>
        <span><i style=${`background: ${SERIES_COLORS[1]}`}></i>${t("Modell")}</span>
      </div>
      ${lineChart(
        [
          { name: t("gemessen"), color: SERIES_COLORS[0], points: points.map((p) => ({ start: p.start, end: p.end, value: p.measured })) },
          { name: t("Modell"), color: SERIES_COLORS[1], dashed: true, points: points.map((p) => ({ start: p.start, end: p.end, value: p.model })) },
        ],
        {
          label: t("Raumtemperatur der letzten 7 Tage, gemessen und vom Modell erwartet"),
          formatY: (v) => `${decimal(v.toFixed(1))} °C`,
          yMin: Math.floor(Math.min(...points.map((p) => p.measured)) - 1),
          yMax: Math.ceil(Math.max(...points.map((p) => p.measured)) + 1),
        },
      )}
      <p class="help small">${t("Das Modell rechnet mit der gemessenen Wärme und Außentemperatur frei durch, ohne sich an der Messung zu korrigieren; alle 24 Stunden und nach einer Lücke startet es wieder bei der gemessenen Raumtemperatur.")}</p>
    `;
  }

  // ---------- Settings ----------

  _renderSettings() {
    const devices = this._status?.devices ?? [];
    return html`
      ${this._renderHouse()}
      ${devices.filter((d) => d.flow_limits).map((d) => this._renderLimits(d, devices.length > 1))}
      ${devices.filter((d) => this._deadband[d.id]).map((d) => this._renderDeadband(d, devices.length > 1))}
    `;
  }

  /** Margin of the planning around the room setpoint (design/heat_pump.md 6, 14): preheat up to +x, lower down to -y. */
  _renderMargin(house) {
    const max = house.margin_max_k ?? 3;
    const step = house.margin_step_k ?? 0.1;
    const setpoint = Number(house.setpoint_c);
    const field = (key, label, note) => html`
      <label class="field">
        <span class="field-label">${label}</span>
        <span class="input-unit"><input type="number" inputmode="decimal" min="0" max=${max} step=${step}
          .value=${String(house[key])} ?disabled=${this._climateBusy}
          @change=${(e) => this._setClimate({ [key]: Number(e.target.value) })}> K</span>
        <span class="small muted">${note}</span>
      </label>`;
    return html`
      ${field("preheat_k", t("Vorheizen bis"), t("= {temp} °C (0 bis {max} K)", { temp: one(setpoint + Number(house.preheat_k)), max: one(max) }))}
      ${field("lower_k", t("Absenken bis"), t("= {temp} °C (0 bis {max} K)", { temp: one(setpoint - Number(house.lower_k)), max: one(max) }))}
    `;
  }

  /** Range of the set value (Max T-Vorlauf) per heat pump; empty: the heating surface type's start limit. */
  _renderLimits(device, named) {
    const limits = device.flow_limits;
    const edit = this._limitsEdit[device.id];
    const value = (key) => (edit ? edit[key] : toDisplay(limits[`${key}_c`], ""));
    const set = (key, text) => (this._limitsEdit = { ...this._limitsEdit, [device.id]: { min: value("min"), max: value("max"), [key]: text } });
    const entity = limits.entity_min_c != null || limits.entity_max_c != null
      ? t("Die Wärmepumpe erlaubt {min}–{max} °C; enger gilt immer.", { min: one(limits.entity_min_c), max: one(limits.entity_max_c) })
      : t("Den Bereich der Wärmepumpe kennt Sunflow noch nicht (Entity nicht erreichbar).");
    return html`
      <fieldset class="group">
        <legend>${named ? t("Grenzen des Stellwerts: {name}", { name: device.name }) : t("Grenzen des Stellwerts")}</legend>
        <p class="help small">${t("Max T-Vorlauf, den Sunflow schreiben darf. Höchstens ist zugleich der höchste Vorlauf für Estrich bzw. Heizflächen; nicht höher als die Grenze, die die Wärmepumpe selbst setzt. Leer: Startwert der Heizflächen ({min}–{max} °C). {entity}", { min: one(limits.default_min_c), max: one(limits.default_max_c), entity })}</p>
        <div class="fields">
          <label class="field narrow">
            <span class="field-label">${t("Mindestens")}</span>
            <span class="input-unit"><input inputmode="decimal" .value=${value("min")} placeholder=${toDisplay(limits.default_min_c, "")}
              @input=${(e) => set("min", e.target.value)}> °C</span>
          </label>
          <label class="field narrow">
            <span class="field-label">${t("Höchstens")}</span>
            <span class="input-unit"><input inputmode="decimal" .value=${value("max")} placeholder=${toDisplay(limits.default_max_c, "")}
              @input=${(e) => set("max", e.target.value)}> °C</span>
          </label>
        </div>
        <p class="small muted">${t("Gilt jetzt: {min}–{max} °C", { min: one(limits.effective_min_c), max: one(limits.effective_max_c) })}</p>
        ${edit
          ? html`<div class="actions">
              <button class="primary" ?disabled=${this._busy} @click=${() => this._saveLimits(device.id)}>${t("Speichern")}</button>
              <button class="secondary" @click=${() => { const { [device.id]: _, ...rest } = this._limitsEdit; this._limitsEdit = rest; }}>${t("Abbrechen")}</button>
            </div>`
          : nothing}
      </fieldset>
    `;
  }

  /** Deadband of writing per heat pump (design/heat_pump.md 12): a larger one writes less often, the set value
   * then lies further from the flow target. Each choice shows what it would have caused over the last days. */
  _renderDeadband(device, named) {
    const data = this._deadband[device.id];
    const title = named ? t("Sparsamer regeln: {name}", { name: device.name }) : t("Sparsamer regeln");
    if (data.error) {
      return html`<fieldset class="group"><legend>${title}</legend>
        <p class="small muted">${t("Nicht verfügbar: {error}", { error: data.error })}</p></fieldset>`;
    }
    const kelvin = (v) => `${decimal(Number(v).toFixed(2).replace(/0$/, ""))} K`;
    const value = (choice) => (choice.deadband_k == null
      ? t("Automatisch: Schwankung der Anlage ({value})", { value: kelvin(choice.effective_k) })
      : kelvin(choice.deadband_k));
    const name = (choice) => (choice.preview
      ? t("{value} · Ø {mean} Regelungen pro Tag", { value: value(choice), mean: decimal(choice.preview.writes_mean.toFixed(1)) })
      : value(choice));
    const selected = data.choices.find((c) => c.deadband_k === data.deadband_k) ?? data.choices[0];
    const p = selected.preview;
    return html`
      <fieldset class="group">
        <legend>${title}</legend>
        <p class="help small">${t("Jeder Schreibvorgang belastet den Speicher (EEPROM) der Wärmepumpe. Sunflow schreibt das Vorlauf-Ziel erst, wenn es um mehr als die Totzone vom geschriebenen Wert abweicht. Eine größere Totzone heißt weniger Schreibvorgänge; der Vorlauf liegt dafür weiter neben dem Ziel. Die Schwankung der Anlage ist die kleinste Totzone, darunter zeigt sich eine Änderung im Vorlauf nicht.")}</p>
        <label class="field">
          <span class="field-label">${t("Totzone")}</span>
          <select ?disabled=${this._busy} @change=${(e) => this._saveDeadband(device.id, data.choices[Number(e.target.value)].deadband_k)}>
            ${data.choices.map((c, i) => html`<option value=${i} ?selected=${c === selected}>${name(c)}</option>`)}
          </select>
        </label>
        ${p
          ? html`<p class="small">${t("Mit diesem Wert hätte Sunflow in den letzten {days} Tagen im Mittel {mean}, höchstens {max} Regelungen pro Tag gemacht. Der Vorlauf lag dabei bis zu {offset} K neben dem Ziel.", { days: p.days, mean: decimal(p.writes_mean.toFixed(1)), max: p.writes_max, offset: one(p.offset_max_k) })}
              ${selected.room_k != null ? t("Der Raum weicht etwa ±{room} K vom Soll ab, bevor Sunflow schreibt.", { room: decimal(selected.room_k.toFixed(2).replace(/0$/, "")) }) : nothing}</p>
            <p class="small muted">${t("Nachgerechnet aus dem aufgezeichneten Vorlauf-Ziel; Schutzschritte und bei „Witterungsgeführt“ das Nachziehen der Heizkurve kommen dazu, tatsächlich sind es daher etwas mehr.")}</p>`
          : html`<p class="small muted">${t("Noch keine Aufzeichnung der letzten Tage: Die Vorschau erscheint, sobald ein ganzer Tag aufgezeichnet ist.")}</p>`}
      </fieldset>
    `;
  }

  async _saveDeadband(deviceId, value) {
    this._busy = true;
    try {
      this._deadband = { ...this._deadband, [deviceId]: await api.setHeatPumpDeadband(deviceId, value) };
      this._error = null;
    } catch (err) {
      this._error = t("Totzone konnte nicht gespeichert werden: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  async _saveLimits(deviceId) {
    const edit = this._limitsEdit[deviceId];
    const min = fromDisplay(edit.min, "");
    const max = fromDisplay(edit.max, "");
    if (min === undefined || max === undefined) {
      this._error = t("Grenzen: bitte Zahlen eingeben.");
      return;
    }
    this._busy = true;
    try {
      await api.setHeatPumpFlowLimits(deviceId, { min_c: min, max_c: max });
      const { [deviceId]: _, ...rest } = this._limitsEdit;
      this._limitsEdit = rest;
      this._error = null;
      await this._loadStatus();
    } catch (err) {
      this._error = t("Grenzen konnten nicht gespeichert werden: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  /** The house: rooms, fast change, heat into it, heating surfaces and outside temperature. */
  _renderHouse() {
    const house = this._houseEdit ?? this._house;
    const candidates = this._candidates ?? {};
    const options = (list) => (list ?? []).map((c) => ({ value: c.entity_id, label: c.name, detail: `${c.state ?? "–"} ${c.unit ?? ""}` }));
    const set = (changes) => (this._houseEdit = { ...house, ...changes });
    const setRoom = (i, changes) => set({ rooms: house.rooms.map((r, k) => (k === i ? { ...r, ...changes } : r)) });
    return html`
      <fieldset class="group">
        <legend>${t("Räume")}</legend>
        <p class="help small">${t("Aus den Raumtemperaturen bildet Sunflow das Raum-Ist und lernt das Hausmodell. Gewicht z. B. nach Fläche; ohne Angabe zählen alle Räume gleich. Sunflow regelt keine einzelnen Räume.")}</p>
        ${house.rooms.map((room, i) => html`<div class="room">
          <div class="field grow">
            <span class="field-label">${t("Temperatur")}</span>
            <sf-picker label=${t("Temperatur")} placeholder=${t("Name oder Entität suchen …")}
              .value=${room.entity_id} .options=${options(candidates.temperature)}
              @change=${(e) => e.detail.value && setRoom(i, { entity_id: e.detail.value })}></sf-picker>
          </div>
          <label class="field narrow">
            <span class="field-label">${t("Gewicht")}</span>
            <span class="input-unit"><input inputmode="decimal" .value=${toDisplay(room.weight, "")}
              @change=${(e) => { const v = fromDisplay(e.target.value, ""); if (v > 0) setRoom(i, { weight: v }); }}></span>
          </label>
          <button class="secondary" @click=${() => set({ rooms: house.rooms.filter((_, k) => k !== i) })}>${t("Entfernen")}</button>
        </div>`)}
        <div><button class="secondary" @click=${() => set({ rooms: [...house.rooms, { entity_id: "", weight: 1 }] })}>${t("Raum hinzufügen")}</button></div>
      </fieldset>
      ${this._renderFastChange(house, set)}
      <fieldset class="group">
        <legend>${t("Haus")}</legend>
        <div class="fields">
          <div class="field">
            <span class="field-label">${t("Wärme ins Haus (optional)")}</span>
            <sf-picker label=${t("Wärme ins Haus (optional)")} empty-label=${t("aus der Wärmepumpe")} placeholder=${t("Name oder Entität suchen …")}
              .value=${house.heat_entity ?? ""} .options=${options(candidates.power)}
              @change=${(e) => set({ heat_entity: e.detail.value || null })}></sf-picker>
            <span class="help small">${t("Wärmeleistung in W, z. B. vom Wärmemengenzähler der Heizung. Ohne Angabe nimmt Sunflow die Wärme der Wärmepumpe.")}</span>
          </div>
          <label class="field">
            <span class="field-label">${t("Heizflächen")}</span>
            <select @change=${(e) => set({ heating_surface: e.target.value })}>
              ${Object.entries(SURFACES()).map(([value, label]) => html`<option value=${value} ?selected=${(house.heating_surface ?? "underfloor") === value}>${label}</option>`)}
            </select>
            <span class="help small">${t("Startsteilheit der Heizkurve, wenn die Wärmepumpe keine eigene liefert (Fußboden 0,6, gemischt 1,0, Heizkörper 1,4), und Nachstellzeit der Korrektur.")}</span>
            ${this._houseEdit && (this._houseEdit.heating_surface ?? "underfloor") !== (this._house.heating_surface ?? "underfloor")
              ? html`<span class="small warn-text">${t("Nach dem Speichern gilt die neue Startsteilheit (falls die Wärmepumpe keine liefert); die Heizkurve wird neu gelernt.")}</span>`
              : nothing}
          </label>
          <label class="field">
            <span class="field-label">${t("Außentemperatur")}</span>
            <select @change=${(e) => set({ outside_source: e.target.value })}>
              ${Object.entries(OUTSIDE_SOURCES()).map(([value, label]) => html`<option value=${value} ?selected=${(house.outside_source ?? "auto") === value}>${label}</option>`)}
            </select>
            <span class="help small">${t("Für die Heizkurve, das Hausmodell und die Aufzeichnung. Den eigenen Sensor wählst du unter Lernquellen.")}</span>
          </label>
        </div>
      </fieldset>
      ${this._renderPresence(house, set, candidates, options)}
      ${this._houseEdit
        ? html`<div class="actions">
            <button class="primary" ?disabled=${this._busy || house.rooms.some((r) => !r.entity_id)} @click=${() => this._saveHouse()}>${t("Speichern")}</button>
            <button class="secondary" @click=${() => (this._houseEdit = null)}>${t("Abbrechen")}</button>
          </div>`
        : nothing}
    `;
  }

  /** Setting house.presence: who counts as at home, and guests (design 6.1; only recorded). */
  _renderPresence(house, set, candidates, options) {
    const presence = house.presence ?? {};
    const all = presence.persons == null;
    const people = candidates.persons ?? [];
    const chosen = new Set(all ? people.map((p) => p.entity_id) : presence.persons);
    const setPresence = (changes) => set({ presence: { ...presence, ...changes } });
    return html`
      <fieldset class="group">
        <legend>${t("Anwesenheit (nur aufgezeichnet)")}</legend>
        <p class="help small">${t("Personen, Kochen und Baden wärmen das Haus mit. Sunflow zeichnet auf, wer zuhause ist, und die Leistung der PV-Strings als Maß für die Sonne; ob das ins Lernen eingeht, wird später anhand der Daten entschieden. Welche Geräte eine Person anwesend machen, legst du in Home Assistant unter Einstellungen → Personen fest.")}</p>
        <label class="inline">
          <input type="checkbox" .checked=${all}
            @change=${(e) => setPresence({ persons: e.target.checked ? null : [...chosen] })}>
          ${t("Alle Personen aus Home Assistant")}
        </label>
        ${people.length
          ? html`<ul class="persons">${people.map((p) => html`<li><label class="inline">
              <input type="checkbox" .checked=${chosen.has(p.entity_id)} ?disabled=${all}
                @change=${(e) => setPresence({ persons: people.map((o) => o.entity_id)
                  .filter((id) => (id === p.entity_id ? e.target.checked : chosen.has(id))) })}>
              ${p.name} <span class="small muted">${p.state === "home" ? t("zuhause") : t("weg")}</span></label></li>`)}</ul>`
          : html`<p class="small muted">${t("Keine Personen in Home Assistant.")}</p>`}
        <div class="fields">
          <div class="field">
            <span class="field-label">${t("Gäste (optional)")}</span>
            <sf-picker label=${t("Gäste (optional)")} empty-label=${t("keine")} placeholder=${t("Name oder Entität suchen …")}
              .value=${presence.guests_entity ?? ""} .options=${options(candidates.counts)}
              @change=${(e) => setPresence({ guests_entity: e.detail.value || null })}></sf-picker>
            <span class="help small">${t("Eine Entität mit der Zahl der Gäste, z. B. ein Zahl-Helfer, den du von Hand oder per Automation setzt. Gäste kennt Home Assistant sonst nicht.")}</span>
          </div>
        </div>
      </fieldset>
    `;
  }

  /** Setting house.fast_change: when a room does not count for a while (airing, cooking ...). */
  _renderFastChange(house, set) {
    const current = { ...FAST_CHANGE_DEFAULTS, ...(house.fast_change ?? {}) };
    const input = (key, unit) => html`<input inputmode="decimal" class="short" .value=${toDisplay(current[key], "")}
      @change=${(e) => {
        const [low, high, whole] = FAST_CHANGE_RANGES[key];
        const v = fromDisplay(e.target.value, "");
        if (v == null || v < low || v > high || (whole && !Number.isInteger(v))) {
          e.target.value = toDisplay(current[key], "");
          return;
        }
        set({ fast_change: { ...current, [key]: v } });
      }}> ${unit}`;
    return html`
      <fieldset class="group">
        <legend>${t("Schnelle Änderung (Lüften, Kochen …)")}</legend>
        <p class="help small">${t("Ändert sich ein Raum so schnell, zählt er bis zum Ende nicht für das Raum-Ist und die Korrektur wartet; danach zählt er mit seinem Rückstand oder Überschuss.")}</p>
        <div class="fields">
          <div class="field">
            <span class="field-label">${t("Beginn ab")}</span>
            <span class="input-unit">${input("start_k", "K")} ${t("in")} ${input("start_min", "min")}</span>
          </div>
          <div class="field">
            <span class="field-label">${t("Vorbei bei höchstens")}</span>
            <span class="input-unit">${input("settle_k", "K")} ${t("in")} ${input("settle_min", "min")}</span>
          </div>
          <div class="field">
            <span class="field-label">${t("Höchstens")}</span>
            <span class="input-unit">${input("max_h", "h")}</span>
          </div>
        </div>
      </fieldset>
    `;
  }

  async _saveHouse() {
    this._busy = true;
    try {
      this._house = await api.setHouse(this._houseEdit);
      this._houseEdit = null;
      this._houseModel = null;
      this._loadHouseModel();
    } catch (err) {
      this._error = t("Haus konnte nicht gespeichert werden: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  static styles = [uiSheet, toggleSheet, diagramStyles, css`
    :host { display: flex; flex-direction: column; gap: 12px; }
    ul.facts { margin: 6px 0 10px; padding-left: 20px; display: grid; gap: 4px; }
    ul.checks { list-style: none; padding: 0; margin: 6px 0; display: grid; gap: 2px; }
    * { box-sizing: border-box; }
    button { font: inherit; color: inherit; }
    h1 { margin: 0; font-size: 20px; }
    h2 { margin: 0; font-size: 16px; font-weight: 600; }
    h3 { margin: 0; font-size: 14px; font-weight: 600; }
    .muted { color: var(--sf-muted); }
    .small { font-size: 13px; }
    p { margin: 0; }
    .title-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px 12px; justify-content: space-between; }
    .title-row > :is(h1, h2, h3) { flex: 0 1 auto; }
    .device-name { margin-top: 8px; }
    .status { display: flex; flex-direction: column; gap: 4px; padding-bottom: 10px; border-bottom: 1px solid var(--sf-border); }
    .status.warn, .status.error { padding: 10px 12px; border-radius: 8px; border-bottom: 0; }
    .status.warn { background: var(--sf-warn-bg); color: var(--sf-warn-text); }
    .status.error { background: var(--sf-error-bg); color: var(--sf-error-text); }
    .status-main { font-weight: 600; font-size: 15px; }
    .status-sub { font-size: 14px; color: var(--sf-muted); }
    .status.warn .status-sub, .status.error .status-sub { color: inherit; }
    .link { border: 0; background: none; padding: 0; color: inherit; font-size: inherit; text-decoration: underline; cursor: pointer; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
    .chip { font-size: 12px; padding: 1px 8px; border-radius: 10px; background: var(--sf-neutral-bg); color: var(--sf-neutral-text); }
    .chip.ok { background: var(--sf-ok-bg); color: var(--sf-ok-text); }
    .chip.warn { background: var(--sf-warn-bg); color: var(--sf-warn-text); }
    .card, .sec { border: 1px solid var(--sf-border); border-radius: 10px; }
    .card { padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
    .controls { display: grid; grid-template-columns: auto auto minmax(240px, 1fr); gap: 16px 28px; align-items: start; }
    .controls > .field { max-width: 330px; }
    /* Beside other cards the room is narrow on a wide screen too */
    .card:has(> .controls) { container-type: inline-size; }
    @container (max-width: 760px) {
      .controls { grid-template-columns: minmax(0, 1fr); }
      .controls > .field { max-width: none; }
    }
    @container (min-width: 761px) {
      .controls .seg { flex-wrap: nowrap; white-space: nowrap; }
    }
    .main-tiles { grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); }
    .seg { display: inline-flex; flex-wrap: wrap; border: 1px solid var(--sf-border-strong); border-radius: 8px; overflow: hidden; width: fit-content; }
    .seg button { border: 0; background: var(--sf-surface); padding: 0 14px; min-height: 40px; cursor: pointer; }
    .seg button + button { border-left: 1px solid var(--sf-border-strong); }
    .seg button.on { background: var(--sf-primary); color: var(--sf-on-primary); }
    .small-seg button { min-height: 32px; padding: 0 10px; font-size: 13px; }
    .stepper { display: flex; align-items: center; gap: 8px; }
    .stepper .secondary { min-width: 44px; padding: 0; font-size: 18px; }
    .stepper input { width: 5.5em; flex: none; text-align: center; font-weight: 600; }
    .sec { display: flex; flex-direction: column; }
    .section-head { display: flex; align-items: center; gap: 10px; padding: 12px 14px; cursor: pointer; }
    .sec-toggle { border: 0; background: none; padding: 0; width: 20px; height: 20px; display: inline-flex; align-items: center; justify-content: center; cursor: pointer; }
    .chev { width: 8px; height: 8px; border-right: 2px solid var(--sf-muted); border-bottom: 2px solid var(--sf-muted); transform: rotate(-45deg); transition: transform .15s; }
    .chev.open { transform: rotate(45deg); }
    .sum { margin-left: auto; color: var(--sf-muted); font-size: 13px; text-align: right; }
    .sec > .help { padding: 0 14px 8px 44px; }
    .sec-body { padding: 0 14px 14px; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
    .detail { display: flex; flex-direction: column; gap: 8px; border-top: 1px solid var(--sf-border); padding-top: 10px; }
    .part { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
    .sub { border-top: 1px solid var(--sf-border); display: flex; flex-direction: column; }
    .sub-head { padding: 10px 0 10px; }
    .sub > .help { padding: 0 0 8px 30px; }
    .sub-body { padding: 0 0 6px; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
    table.values td:first-child { white-space: normal; }
    table.values td:nth-child(2) { white-space: nowrap; }
    .row2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px 24px; }
    .row2 > div { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
    .help { color: var(--sf-muted); }
    .fields { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; }
    .field { display: flex; flex-direction: column; gap: 6px; font-size: 13px; }
    .field-label { font-weight: 500; font-size: 13px; }
    .input-unit { display: flex; align-items: center; gap: 8px; }
    .input-unit input, select {
      flex: 1; min-width: 0; min-height: 44px; padding: 0 12px; font: inherit; font-size: 15px;
      border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    .group { border: 1px solid var(--sf-border); border-radius: 8px; padding: 12px 14px; margin: 0; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
    .supported { margin: 0; padding-left: 18px; display: grid; gap: 6px; }
    .supported a { color: var(--sf-primary-text); }
    .group legend { font-weight: 600; font-size: 14px; padding: 0 4px; }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    .warn-text { color: var(--sf-warn-text); }
    .room { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }
    ul.persons { list-style: none; margin: 4px 0 8px; padding: 0 0 0 24px; display: flex; flex-wrap: wrap; gap: 4px 16px; }
    .room .grow { flex: 1 1 260px; }
    .room .narrow { flex: 0 0 90px; }
    .input-unit input.short { width: 4.5em; flex: none; }
    .chart { width: 100%; height: auto; display: block; }
    .chart .grid { stroke: var(--sf-border); stroke-width: 1; }
    .chart .axis { fill: var(--sf-muted); font-size: 11px; }
    .chart .hit { fill: transparent; }
    .chart .hit:hover { fill: var(--sf-text); fill-opacity: 0.06; }
    table { border-collapse: collapse; width: 100%; font-size: 14px; display: block; overflow-x: auto; }
    th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--sf-border); font-variant-numeric: tabular-nums; }
    th { font-size: 13px; color: var(--sf-muted); font-weight: 600; }
    td:first-child { white-space: nowrap; }
    .legend i.cross { width: 10px; height: 10px; background: linear-gradient(45deg, transparent 42%, var(--sf-error-text) 42% 58%, transparent 58%), linear-gradient(-45deg, transparent 42%, var(--sf-error-text) 42% 58%, transparent 58%); }
    .tag { font-size: 11px; padding: 0 6px; border-radius: 8px; background: var(--sf-neutral-bg); color: var(--sf-muted); white-space: nowrap; }
    .tag.real { background: var(--sf-ok-bg); color: var(--sf-ok-text); }
    .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; }
    .share { margin: 8px 0 12px; }
    .formula { background: var(--sf-subtle); border: 1px solid var(--sf-border); border-radius: 8px; padding: 10px 14px; margin: 0 0 12px; line-height: 1.6; }
    .formula-main { font-weight: 700; font-size: 1.05em; }
    .share-bar { height: 10px; border-radius: 5px; background: var(--sf-subtle); border: 1px solid var(--sf-border); overflow: hidden; margin-bottom: 4px; }
    .share-learned { display: block; height: 100%; background: var(--sf-primary); }
    .tile { background: var(--sf-subtle); border-radius: 8px; padding: 10px 12px; }
    .tile .value { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
    .tile.warn .value { color: var(--sf-warn-text); }
    .bar { height: 8px; background: var(--sf-neutral-bg); border-radius: 4px; overflow: hidden; margin: 4px 0; }
    .bar > div { height: 100%; background: var(--sf-primary); }
    .bar.emergency > div { background: var(--sf-warn-text); }
    .alert.warn { padding: 10px 14px; border-radius: 8px; background: var(--sf-warn-bg, var(--sf-subtle)); color: var(--sf-warn-text); font-weight: 600; }
    @media (max-width: 760px) {
      .controls { grid-template-columns: 1fr; }
      .sum { display: none; }
    }
  `];
}

customElements.define("sf-heat-pump", SunflowHeatPump);
