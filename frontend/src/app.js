import { LitElement, html, css, live, nothing } from "../vendor/lit-all.min.js";
import { api } from "./lib/api.js";
import { confirmDialog } from "./components/dialog.js";
import { poll } from "./lib/poll.js";
import "./components/picker.js";
import { withSuggestedName } from "./lib/names.js";
import { openCatalog } from "./components/catalog.js";
import { mismatchText, reportUrl } from "./lib/report.js";
import { findLabel, normalize, searchSettings } from "./lib/settings-search.js";
import { VIEW_ENTRIES } from "./lib/view-search.js";
import "./views/live-view.js";
import "./views/plan-view.js";
import "./views/control-view.js";
import "./views/analysis-view.js";
import "./views/stats-view.js";
import "./views/site-view.js";
import "./settings/standards-view.js";
import "./settings/vehicles-view.js";
import "./settings/heat-pump-view.js";
import "./settings/charging-view.js";
import "./settings/batteries-view.js";
import "./settings/optimizers-view.js";
import "./settings/scene-view.js";
import "./settings/grid-meter-view.js";
import { forecastChart, priceChart, SERIES_COLORS, UNASSIGNED_COLOR } from "./components/charts.js";
import {
  CATEGORIES,
  CATEGORY_LABELS,
  devicePurpose,
  formatSigned,
  formatValue,
  isControllable,
  roleHint,
  roleLabel,
  SIGNED_ROLES,
  FEED_IN_MODELS,
  displayUnit,
  fromDisplay,
  paramHint,
  paramLabel,
  toDisplay,
} from "./lib/format.js";
import { catalogState, changeCatalog } from "./lib/device-catalog.js";
import { decimal, locale, t, tc, tn } from "./lib/i18n.js";
import { isOpen, setOpen } from "./lib/collapse.js";
import { setShown, shown, toggleSheet } from "./lib/display-toggles.js";
import { uiSheet } from "./lib/ui.js";
import "./components/display-toggles.js";
import "./components/command-palette.js";
import { VIEWS } from "./components/app-header.js";
import { currentRoute, onRoute, setRoute } from "./lib/router.js";
import { setThemeChoice, themeChoice } from "./lib/theme.js";
import { PLACES, collapsed, menuChoice, ownMenu, setCollapsed, setConfiguredMenu, setOwnMenu } from "./lib/layout.js";
import { SECTIONS, controlSections, hiddenOf, lackingAreas, submenuOf } from "./lib/sections.js";
import { tilePower } from "./lib/site-tile.js";
import "./components/submenu-editor.js";
import "./components/control-cards.js";

/** What the MCP server may read; matches the areas in the backend. */
const MCP_AREAS = [
  ["live", t("Live, Plan, Preise und Prognosen")],
  ["history", t("Verlauf, Aufzeichnung und Auswertung (mit SQL)")],
  ["config", t("Konfiguration und Geräte")],
  ["control", t("Steuerung und Steuerungsprotokoll")],
  ["log", t("Fehler und Warnungen der App")],
];
/** What the MCP server may change; off until the user allows it. Never devices. */
const MCP_WRITE_AREAS = [
  ["site_edit", t("Grundstück (3D-Szene) bearbeiten, mit Rückgängig")],
];

// Inside Home Assistant (Ingress panel) HA's own toolbar already shows name and icon
const EMBEDDED = window.self !== window.top || window.location.pathname.includes("/api/hassio_ingress/");

// Remembered per browser; storage may be unavailable (private mode, previews)
const ADVANCED_KEY = "sunflow.advanced";

const REQUIRED_PARAMS = new Set(["capacity_wh", "tank_l"]);

const DIRECT_CONNECTIONS = { modbus_tcp: "Modbus TCP", http: "HTTP" };

/** Direct profiles grouped by kind of device and connection, e.g. "Wallboxen · Modbus TCP". */
function directProfileOptions(profiles) {
  const kind = (p) => (p.capabilities.includes("loadpoint") ? t("Wallboxen") : t("Wechselrichter und Speicher"));
  const connection = (p) => (p.remote === "eebus" ? "EEBUS" : DIRECT_CONNECTIONS[p.type] ?? p.type);
  return profiles
    .map((p) => ({
      value: p.profile,
      label: [p.manufacturer, p.model].filter(Boolean).join(" ") || p.profile,
      group: `${kind(p)} · ${connection(p)}`,
    }))
    .sort((a, b) => a.group.localeCompare(b.group) || a.label.localeCompare(b.label));
}

/** Category of a discovered device not taken over yet; a loadpoint measuring a temperature is a heater. */
function deviceCategory(device, preview) {
  const caps = device.capabilities ?? [];
  if (caps.includes("loadpoint") || caps.includes("ev_charger")) {
    const soc = preview?.roles?.find((r) => r.role === "vehicle_soc");
    return ["°C", "°F", "K"].includes(soc?.raw_unit) ? "heat" : "wallbox";
  }
  if (caps.includes("pv")) return "inverter";
  if (caps.includes("battery")) return "battery";
  if (caps.includes("grid_meter") || caps.includes("load_meter")) return "meter";
  return "load";
}

/** Configured devices by HA device id with what belongs to them, the switched off ones marked. */
function configuredDevices(config) {
  const withRelations = (d) => ({
    ...d,
    flex: config.planning?.[d.id] ?? { strategy: "cost", target: null, target_max: null, ready_by: null, uses_battery: true, alternative_cost_ct: null, legionella_c: null, legionella_days: 7 },
    feed_in: config.feed_in?.[d.id] ?? null,
    measured_by: config.measured_by?.[d.id] ?? null,
  });
  return Object.fromEntries([
    ...config.devices.map((d) => [d.ha_device_id, withRelations(d)]),
    ...(config.disabled_devices ?? []).map((d) => [d.ha_device_id, { ...withRelations(d), disabled: true }]),
  ]);
}

/** Ids of the wallboxes vehicles are assigned to. */
const carWallboxes = (config) => new Set((config.charging ?? []).map((c) => c.wallbox_id));

/** A few live values for the compact card. */
function summaryValues(preview) {
  return preview.roles
    .filter((r) => !r.missing && r.value !== null && r.value !== undefined && r.unit)
    .slice(0, 4)
    .map((r) => `${roleLabel(r.role)} ${SIGNED_ROLES.has(r.role) ? formatSigned(r.value, r.unit) : formatValue(r.value, r.unit)}`)
    .join(" · ");
}

const SETUP_DEVICES_KEY = "sunflow.setup.devices";

/** The first setup's choice of devices in this browser: {chosen: the choice was made, skipped: device ids left out}. */
function readSetupDevices() {
  try {
    const stored = JSON.parse(localStorage.getItem(SETUP_DEVICES_KEY) ?? "null");
    return { chosen: stored?.chosen === true, skipped: new Set(Array.isArray(stored?.skipped) ? stored.skipped : []) };
  } catch {
    return { chosen: false, skipped: new Set() };
  }
}

function writeSetupDevices({ chosen, skipped }) {
  try {
    localStorage.setItem(SETUP_DEVICES_KEY, JSON.stringify({ chosen, skipped: [...skipped] }));
  } catch {
    // Not remembered: the setup starts the choice again
  }
}

function readSetting(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeSetting(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Not remembered, the switch still works for this visit
  }
}

// Settings areas; the first setup walks through them in this order
const STEPS = [
  ["integrations", t("Integrationen")],
  ["devices", t("Geräte")],
  ["test", t("Gerätetest")],
  ["site", t("Bilanzprüfung")],
  ["optimizers", t("Optimierer")],
  ["vehicles", t("Fahrzeuge")],
  ["charging", t("Laden")],
  ["heat_pump", t("Wärmepumpe")],
  ["consumers", t("Verbraucher")],
  ["sources", t("Tarif & Prognose")],
  ["control", t("Sunflow steuert")],
  ["standards", t("Planung")],
  ["display", t("Anzeige")],
  ["summary", t("Übersicht")],
];
// The first setup walks through these areas only; the others wait under Einstellungen until needed
const FIRST_STEPS = ["integrations", "devices", "test", "sources", "summary"];
// From this many devices the submenu of "Geräte" lists them under their categories
const DEVICE_MENU_GROUP_FROM = 12;
const stepIndex = (step) => (typeof step === "number" ? step : Math.max(STEPS.findIndex(([key]) => key === step), 0));
const PREVIEW_INTERVAL_MS = 5000;
// Where a menu stands (lib/layout.js)
const PLACE_NAMES = { top: t("oben"), left: t("links") };
// The places to choose, [value, name], for the menu and the submenu
const MENU_PLACES = PLACES.map((place) => [place, PLACE_NAMES[place]]);
const submenuPlaces = (menu) =>
  menu === "top" ? [["top", t("oben, zum Aufklappen")], ["row", t("oben, als zweite Zeile")], ["tabs", t("oben, abgetrennt über der Seite")], ["left", PLACE_NAMES.left]] : MENU_PLACES;
// Whether Home Assistant answers; null when none is set up (nothing to report then)
const connectionOf = (health) => (health.ha_configured === false ? null : health.ha_connected);
const LOAD_RETRY_MS = 5000;
const STATUS_INTERVAL_MS = 30 * 1000;
// Signs in the search: a half-filled circle for the colour scheme, a switch
const THEME_ICON = "M12 3a9 9 0 1 0 0 18zM12 3a9 9 0 0 1 0 18";
const SWITCH_ICON = "M8 7h8a5 5 0 0 1 0 10H8A5 5 0 0 1 8 7zM16 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z";
// Sensors are polled at different times, so single readings can disagree.
const BALANCE_SAMPLES = 6;
const BALANCE_MIN_SAMPLES = 3;
const UNAVAILABLE = new Set(["unavailable", "unknown", ""]);

const ISSUE_STYLES = {
  error: { css: "error", icon: "✕" },
  warning: { css: "warn", icon: "⚠" },
  info: { css: "neutral", icon: "ℹ" },
};

const FIXED_PRICE = "__fixed__";
// Own consumers: profile per way of control
const MANUAL_PREFIX = "generic/";
const MANUAL_TYPES = {
  switch: t("Schalter (ein/aus)"),
  stepped: t("Leistungsstufen (Auswahl)"),
  level_number: t("Leistungsstufen (Zahl)"),
  setpoint: t("Leistung stufenlos (Zahl)"),
  current: t("Stromstärke (Zahl)"),
  relays: t("Relais je Phase (1–3)"),
  meter: t("nicht steuerbar – nur messen"),
};
const MAX_LEVELS = 20;
const PHASE_NAMES = ["L1", "L2", "L3"];

const MANUAL_CAPABILITIES = {
  meter: ["appliance"], grid_meter: ["grid_meter"], load_meter: ["load_meter"],
};
const EMPTY_DIRECT = { profile: "", name: "", host: "", port: "", unit_id: "", remote: "", remote_ip: "", remote_port: "" };

const EMPTY_MANUAL = {
  name: "", type: "switch", kind: "load", switch_entity: "", level_entity: "", current_entity: "", power_entity: "",
  energy_entity: "", temperature_entity: "", steps: {}, max_power: "", daily_energy: "", tank_l: "",
  // A number as power level: how many levels it has; stepless: its value at full power and the smallest power
  level_count: "", setpoint_full: "", min_power: "",
  // One relay per phase (heating rod with 1–3 elements)
  relays: ["", "", ""], relay_power: "",
};
/** Levels 0 (off) … count of a number; watts already entered are kept, new ones are empty. */
function numberLevels(count, previous = {}) {
  const steps = { 0: 0 };
  for (let level = 1; level <= count; level += 1) steps[level] = previous[level] ?? null;
  return steps;
}

const FORECAST_SOURCES = { solcast: "Solcast", forecast_solar: "Forecast.Solar" };

// Bidding zones Energy-Charts is asked for (as backend/sunflow/energy_charts.py ZONES)
const ENERGY_CHARTS_ZONES = ["DE-LU", "AT", "CH", "NL", "BE", "FR", "PL", "CZ", "DK1", "DK2", "SE3", "SE4", "NO1", "NO2"];
const PRICE_ADAPTERS = {
  timeslots: t("Zeittarif"),
  octopus_rates: t("Preis je Viertelstunde (Octopus)"),
  octopus_combined: t("Preis mit variablem Netzentgelt (Octopus)"),
  octopus_unavailable: t("dynamischer Tarif ohne aktuelle Preise (Octopus)"),
  tibber_prices: "Tibber Prices",
  green_planet_energy: "Green Planet Energy",
  energidataservice: "Energi Data Service",
  price_list: t("Preisliste"),
  price_dict: t("Preisliste"),
  forecast_list: t("Preisliste"),
  tibber: "Tibber",
  nordpool: t("Börsenpreis (Nord Pool)"),
  nordpool_core: t("Börsenpreis netto (Nord Pool)"),
  epex_spot: t("dynamischer Preis (EPEX Spot)"),
  epex_market: t("Börsenpreis netto (EPEX Spot)"),
  entsoe: t("Börsenpreis (ENTSO-e)"),
  fixed: t("nur aktueller Preis"),
};
const weekdayTimeFormat = new Intl.DateTimeFormat(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
const timeOnlyFormat = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });

function formatCt(eurPerKwh) {
  return `${decimal((eurPerKwh * 100).toFixed(1))} ct`;
}

function weekdayTime(iso) {
  return weekdayTimeFormat.format(new Date(iso));
}

function timeOnly(iso) {
  return timeOnlyFormat.format(new Date(iso));
}

// Non-numeric states such as a device status are shown as text
function isText(role) {
  return role.value === null && role.raw_state !== null && !UNAVAILABLE.has(role.raw_state) && isNaN(Number(role.raw_state));
}

const OPPOSITE_SIGN = {
  charge_positive: "discharge_positive",
  discharge_positive: "charge_positive",
  import_positive: "export_positive",
  export_positive: "import_positive",
};
const BALANCE_FORMULAS = {
  ac: t("Netz + WR-Ausgang (AC) + PV extern"),
  dc: t("Netz + PV + PV extern − Batterie"),
};

class SunflowApp extends LitElement {
  static properties = {
    // Where the main menu and the menu of the areas stand on wider screens (lib/layout.js); the content makes room
    // for a column on the left. tree: both on the left, the areas open below the page in the main menu
    menu: { reflect: true },
    submenu: { reflect: true },
    dropdown: { type: Boolean, reflect: true },
    row: { type: Boolean, reflect: true },
    _submenus: { state: true },
    _hiddenAreas: { state: true },
    _lacking: { state: true },
    _devicesTogether: { state: true },
    _deviceColumns: { state: true },
    collapsed: { type: Boolean, reflect: true },
    tree: { type: Boolean, reflect: true },
    // The column of explanations at the right is in use (hidden explanations open there)
    helpColumn: { type: Boolean, reflect: true, attribute: "help-column" },
    _helpText: { state: true },
    _helpIntro: { state: true },
    _helpOpen: { state: true },
    // Per page the area open (#/<page>/<area>), and the areas a page reported (the consumers of "Steuerung")
    _sections: { state: true },
    _reported: { state: true },
    // The page within the settings' devices (#/setup/devices/<item>): "" all devices, "new" those found but not taken
    // over, a device's id; during the first setup "choose", a device or "missing". null: the usual one (_deviceItem)
    _deviceChoice: { state: true },
    _setupDevices: { state: true },
    _step: { state: true },
    _navMore: { state: true },
    _setupCompleted: { state: true },
    _advanced: { state: true },
    _integrations: { state: true },
    _selected: { state: true },
    _previews: { state: true },
    _configDevices: { state: true },
    _carWallboxes: { state: true },
    _editing: { state: true },
    _categories: { state: true },
    _overrides: { state: true },
    _entities: { state: true },
    _dirty: { state: true },
    _params: { state: true },
    _paramEdits: { state: true },
    _feedEdits: { state: true },
    _site: { state: true },
    _discoveryError: { state: true },
    _pendingRestore: { state: true },
    _recommendationCount: { state: true },
    _suggestions: { state: true },
    _usages: { state: true },
    _restoring: { state: true },
    _measurements: { state: true },
    _sources: { state: true },
    _priceSeries: { state: true },
    _exchangeSeries: { state: true },
    _forecastSeries: { state: true },
    _summary: { state: true },
    _view: { state: true },
    _nameEdits: { state: true },
    _efficiency: { state: true },
    _flexEdits: { state: true },
    _candidates: { state: true },
    _manual: { state: true },
    _direct: { state: true },
    _directProfiles: { state: true },
    _eebus: { state: true },
    _link: { state: true },
    // Integrations not used by Sunflow are hidden until asked for
    _showUnusedIntegrations: { state: true },
    _mcp: { state: true },
    _integrationSettings: { state: true },
    _display: { state: true },
    _deviceCatalog: { state: true },
    _sitePage: { state: true },
    _manualEditId: { state: true },
    _manualError: { state: true },
    _tests: { state: true },
    _testConfirm: { state: true },
    _fixedPriceMode: { state: true },
    _fixedPriceEdit: { state: true },
    _surchargeEdit: { state: true },
    _gridFeeEdit: { state: true },
    _busy: { state: true },
    _reloads: { state: true },
    _startOptions: { state: true },
    _chargers: { state: true },
    _chargerEdits: { state: true },
    _error: { state: true },
    _haConnected: { state: true },
    _haConfigured: { state: true },
    _takeover: { state: true },
    _theme: { state: true },
  };

  constructor() {
    super();
    this._step = 0;
    this._advanced = readSetting(ADVANCED_KEY) === "1";
    this._integrations = null;
    this._selected = new Set();
    this._showUnusedIntegrations = false;
    // Chosen or unchosen in this visit: stays visible while the user decides
    this._touchedIntegrations = new Set();
    this._previews = {};
    // ha_device_id -> stored device config
    this._configDevices = {};
    this._editing = new Set();
    // Device cards opened by the user; configured and complete ones start compact
    this._categories = {};
    // ha_device_id -> {role: {entity_id?, sign?}}
    this._overrides = {};
    this._entities = {};
    this._dirty = new Set();
    // Sunflow device id -> parameter list from the backend
    this._params = {};
    this._paramEdits = {};
    this._feedEdits = {};
    this._site = null;
    this._sources = null;
    this._priceSeries = null;
    this._forecastSeries = null;
    this._summary = null;
    this._view = null;
    this._nameEdits = {};
    this._efficiency = {};
    this._flexEdits = {};
    this._candidates = null;
    this._chargerEdits = {};
    this._manual = { ...EMPTY_MANUAL };
    this._direct = null;
    this._directProfiles = null;
    this._link = null;
    // Undefined while loading, null until first shown
    this._mcp = null;
    this._integrationSettings = null;
    this._submenus = {};
    this._hiddenAreas = {};
    // Areas without use here, such as the room heating without a heat pump
    this._lacking = {};
    // Wallboxes with vehicles assigned under "Laden"
    this._carWallboxes = new Set();
    this._devicesTogether = false;
    this._deviceColumns = 3;
    this._display = null;
    this._deviceCatalog = null;
    // The page "Grundstück" can be switched off under Anzeige
    this._sitePage = true;
    // Sunflow device id -> device test state
    this._tests = {};
    this._testConfirm = new Set();
    this._fixedPriceMode = false;
    this._fixedPriceEdit = undefined;
    this._busy = new Set();
    this._error = null;
    this._haConnected = null;
    this._haConfigured = true;
    // Whether Sunflow controls devices, for the pill in the menu bar
    this._takeover = null;
    this._theme = themeChoice();
    this._applyMenu({ ...menuChoice(), collapsed: collapsed() });
    this.helpColumn = shown("column") && !shown("help");
    // The explanation last tapped ({title, texts}) and the page's own introduction, for the column
    this._helpText = null;
    this._helpIntro = null;
    this._helpOpen = false;
    this._sections = {};
    this._reported = {};
    this._deviceChoice = null;
    // The first setup's choice of devices, kept in this browser to go on where it stopped
    this._setupDevices = readSetupDevices();
    this._timer = null;
    this._balanceHistory = {};
    // Areas hidden left/right of the sideways scrolling row (phones)
    this._navMore = { left: false, right: false };
    this._onResize = () => this._updateNavMore();
  }

  connectedCallback() {
    super.connectedCallback();
    window.addEventListener("resize", this._onResize);
    this._load();
    this._loadRecommendationCount();
    this._stopRecommendations = poll(() => this._loadRecommendationCount(), 15 * 60 * 1000);
    // Views report changes of the count and ask to open another view
    this.addEventListener("sf-recommendations", (e) => (this._recommendationCount = e.detail.count));
    // The badge at "Analyse" follows the recommendations switch
    this._suggestions = shown("suggestions");
    this._onDisplayToggles = (e) => {
      this._suggestions = e.detail.suggestions;
      this.helpColumn = e.detail.column && !e.detail.help;
      // The choice under Anzeige follows a switch in the menu bar
      this.requestUpdate();
    };
    this._onHelp = (e) => {
      this._helpText = e.detail;
      this._helpOpen = true;
    };
    window.addEventListener("sf-help", this._onHelp);
    window.addEventListener("sf-display-toggles", this._onDisplayToggles);
    this.addEventListener("sf-navigate", (e) => this._setView(e.detail.view, e.detail.step, e.detail.item));
    this.addEventListener("sf-palette", () => this._palette?.open());
    this._loadStatus();
    this._stopStatus = poll(() => this._loadStatus(), STATUS_INTERVAL_MS);
    this._onControlChanged = () => this._loadStatus();
    window.addEventListener("sf-control-changed", this._onControlChanged);
    this._stopRoute = onRoute((route) => this._followRoute(route));
    this._onKey = (e) => this._onShortcut(e);
    window.addEventListener("keydown", this._onKey);
    this._onTheme = (e) => (this._theme = e.detail.choice);
    window.addEventListener("sf-theme", this._onTheme);
    this._onLayout = (e) => this._applyMenu(e.detail);
    window.addEventListener("sf-layout", this._onLayout);
    // A page with areas of its own (the consumers and heat pumps under "Steuerung")
    this.addEventListener("sf-sections", (e) => (this._reported = { ...this._reported, [e.detail.view]: e.detail.sections }));
  }

  _applyMenu({ menu, submenu, collapsed: narrow }) {
    this.menu = menu;
    this.submenu = submenu;
    this.collapsed = menu === "left" && narrow;
    this.tree = menu === "left" && submenu === "left" && !this.collapsed;
    this.dropdown = menu === "top" && submenu === "top";
    this.row = menu === "top" && submenu === "row";
    if (this.dropdown) this._loadControlSections();
  }

  /** The areas of a page: those it reported, else the fixed ones (lib/sections.js); the settings' steps elsewhere. */
  _sectionsOf(view) {
    return this._reported[view] ?? SECTIONS[view]?.filter(([key]) => !this._lacking[view]?.includes(key)) ?? null;
  }

  /** A heat pump added or removed brings or takes its areas; the first load reads them itself. */
  async _checkLacking() {
    const devices = Object.values(this._configDevices).filter((d) => !d.disabled).map((d) => d.id).sort().join();
    const before = this._lackingFor;
    this._lackingFor = devices;
    if (before === undefined || before === devices || !this._view) return;
    const status = await api.heatPumpStatus().catch(() => null);
    if (status) this._lacking = lackingAreas(status);
  }

  /** The menu of "Steuerung" opens before its page does: its consumers and heat pumps are read for it. */
  async _loadControlSections() {
    if (this._reported?.control) return;
    try {
      const [data, status] = await Promise.all([api.control(), api.heatPumpStatus().catch(() => ({}))]);
      // The page itself may have reported meanwhile
      if (!this._reported.control) this._reported = { ...this._reported, control: controlSections(data, status.devices) };
    } catch {
      // The page reports them once it is open
    }
  }

  /** The submenu of a page as set up: [{key, label, areas}] (lib/sections.js); null for a page without areas. */
  _submenuOf(view) {
    const sections = this._sectionsOf(view);
    return sections && submenuOf(view, sections, this._submenus[view], this._hiddenAreas, this._devicesTogether);
  }

  /** What is open on a page, {area, areas}: the entry with the area chosen (or that area alone, before the page reported it), else the first. */
  _openOf(view) {
    const entries = this._submenuOf(view);
    if (!entries) return null;
    const chosen = this._sections[view];
    const entry = entries.find(({ areas }) => areas.includes(chosen));
    if (entry) return { area: chosen, areas: entry.areas };
    // Not reported yet, or left out of the menu but asked for by a link or the search
    const known = (view === "control" && !this._reported.control) || this._sectionsOf(view).some(([key]) => key === chosen);
    return chosen && known ? { area: chosen, areas: [chosen] } : { area: entries[0].key, areas: entries[0].areas };
  }

  get _palette() {
    return this.renderRoot?.querySelector("sf-command-palette");
  }

  /** Ctrl/⌘+K anywhere, "/" outside of input fields: search and jump. */
  _onShortcut(e) {
    const typing = e.composedPath().some((el) => ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.isContentEditable);
    const combo = (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k";
    const slash = e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing;
    if (!combo && !slash) return;
    e.preventDefault();
    if (this._palette?.isOpen) this._palette.close();
    else this._palette?.open();
  }

  /** Connection and control state for the menu bar; pages that change them are followed within the interval. */
  async _loadStatus() {
    try {
      this._haConnected = connectionOf(await api.health());
    } catch {
      // The App itself is restarting: the pages say so
      return;
    }
    try {
      this._takeover = this._haConnected !== false ? await api.takeover() : null;
    } catch {
      this._takeover = null;
    }
  }

  /** The address changed (back, forward, a link): open that page, or put the address back when leaving is refused. */
  /** The pages of the menu: without those switched off in the settings. */
  _views() {
    return VIEWS.filter(([view]) => view !== "site" || this._sitePage);
  }

  async _followRoute({ view, step, item }) {
    if (!this._views().some(([key]) => key === view)) return;
    const area = view === "setup" ? (STEPS.some(([key]) => key === step) ? step : undefined) : step ?? undefined;
    await this._setView(view, area, item ?? "");
    await this.updateComplete;
    this._syncRoute(true);
  }

  _syncRoute(replace = false) {
    if (!this._view) return;
    const step = this._view === "setup" ? STEPS[this._step][0] : this._openOf(this._view)?.area ?? null;
    const item = this._view === "setup" && step === "devices" && this._deviceItem !== "loading" ? this._deviceItem || null : null;
    setRoute({ view: this._view, step, item }, { replace });
  }

  async _loadRecommendationCount() {
    try {
      this._recommendationCount = (await api.recommendations()).length;
    } catch {
      // Only a badge
    }
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    window.removeEventListener("resize", this._onResize);
    window.removeEventListener("sf-display-toggles", this._onDisplayToggles);
    clearTimeout(this._loadRetry);
    this._stopPreview();
    this._stopRecommendations?.();
    this._stopStatus?.();
    this._stopRoute?.();
    window.removeEventListener("keydown", this._onKey);
    window.removeEventListener("sf-theme", this._onTheme);
    window.removeEventListener("sf-layout", this._onLayout);
    window.removeEventListener("sf-help", this._onHelp);
    window.removeEventListener("sf-control-changed", this._onControlChanged);
  }

  async _load() {
    // Health and config decide the view and work without Home Assistant; discovery needs it
    try {
      const [health, config, heatPumps] = await Promise.all([api.health(), api.config(), api.heatPumpStatus().catch(() => null)]);
      this._haConnected = connectionOf(health);
      this._haConfigured = health.ha_configured !== false;
      this._lacking = lackingAreas(heatPumps);
      this._configDevices = configuredDevices(config);
      this._carWallboxes = carWallboxes(config);
      this._loadCategories();
      this._overrides = Object.fromEntries(Object.values(this._configDevices).map((d) => [d.ha_device_id, d.role_overrides ?? {}]));
      // Completed setups open on Live, new ones in the wizard
      this._setupCompleted = config.setup_completed;
      this._sitePage = config.display?.site_page !== false;
      setConfiguredMenu(config.display);
      this._submenus = config.display?.submenus ?? {};
      this._hiddenAreas = config.display?.hidden_areas ?? {};
      this._devicesTogether = config.display?.devices_together === true;
      this._deviceColumns = config.display?.device_columns ?? 3;
      if (!this._view) {
        // A reload or a link opens the page in the address; an unfinished setup stays in the settings, where it was
        const asked = currentRoute();
        const [view, step] = this._placeOf(asked.view, asked.step);
        const route = { view, step, item: asked.item };
        const linked = (config.setup_completed || route.view === "setup") && this._views().some(([key]) => key === route.view);
        this._view = linked ? route.view : config.setup_completed ? "live" : "setup";
        if (linked && route.step && SECTIONS[route.view]) this._sections = { ...this._sections, [route.view]: route.step };
        if (linked && route.view === "setup" && STEPS.some(([key]) => key === route.step)) {
          this._routeStep = route.step;
          this._routeItem = route.item;
        }
      }
      this._error = null;
    } catch (err) {
      this._view ??= VIEWS.some(([key]) => key === currentRoute().view) ? currentRoute().view : "live";
      this._error = t("Daten konnten nicht geladen werden: {error}", { error: err.message });
      // The App or Home Assistant restarting: without this the settings stay an empty first-run wizard
      clearTimeout(this._loadRetry);
      this._loadRetry = setTimeout(() => this._load(), LOAD_RETRY_MS);
      return;
    }
    if (this._routeStep) {
      this._goTo(this._routeStep, this._routeItem ?? undefined);
      this._routeStep = null;
      this._routeItem = null;
    }
    this._loadPendingRestore();
    api.latestPlan().then((plan) => (this._usages = plan.usages ?? {})).catch(() => {});
    await this._loadDiscovery();
  }

  _setAdvanced(on) {
    this._advanced = on;
    writeSetting(ADVANCED_KEY, on ? "1" : "0");
  }

  async _loadPendingRestore() {
    try {
      this._pendingRestore = await api.pendingRestore();
    } catch {
      // Only a hint; the views report connection problems themselves
    }
  }

  async _restoreAfterTest() {
    const pending = this._pendingRestore;
    if (!(await confirmDialog({
      title: t("Wechselrichter zurücksetzen"),
      text: pending?.previous_mode
        ? t("Sunflow stellt jetzt am Wechselrichter den Eigenverbrauch und den Betriebsmodus „{mode}“ wieder her.", { mode: pending.previous_mode })
        : t("Sunflow stellt jetzt am Wechselrichter den Eigenverbrauch wieder her."),
      confirm: t("Zurücksetzen"),
    }))) return;
    this._restoring = true;
    try {
      const result = await api.restoreAfterTest();
      this._error = result.restored ? null : t("Zurücksetzen nicht vollständig – bitte am Wechselrichter prüfen.");
      await this._loadPendingRestore();
    } catch (err) {
      this._error = t("Zurücksetzen fehlgeschlagen: {error}", { error: err.message });
    } finally {
      this._restoring = false;
    }
  }

  _renderPendingRestore() {
    const pending = this._pendingRestore;
    if (!pending) return nothing;
    const device = pending.device_name ?? t("Der Wechselrichter");
    return html`
      <div class="restore-banner" role="alert">
        <div>
          <strong>${pending.started
            ? t("Gerätetest wurde unterbrochen (seit {time}).", { time: new Date(pending.started).toLocaleString(locale()) })
            : t("Gerätetest wurde unterbrochen.")}</strong>
          ${pending.previous_mode
            ? t("{device} steht möglicherweise noch im Testzustand (z. B. Laden aus dem Netz oder begrenzte Ladung), Betriebsmodus vorher „{mode}“.", { device, mode: pending.previous_mode })
            : t("{device} steht möglicherweise noch im Testzustand (z. B. Laden aus dem Netz oder begrenzte Ladung).", { device })}
        </div>
        <button class="primary" ?disabled=${this._restoring} @click=${() => this._restoreAfterTest()}>
          ${this._restoring ? t("Stelle wieder her …") : t("Selbstverbrauch wiederherstellen")}
        </button>
      </div>
    `;
  }

  async _loadDiscovery() {
    this._discoveryError = null;
    try {
      const integrations = await api.discovery();
      this._integrations = integrations;
      // In use: an integration with a device taken over or its optimizers; the first setup proposes all with a profile
      this._selected = new Set(
        integrations
          .filter((i) => i.supported && (
            this._configuredOf(i).length || i.optimizers_used || (!this._setupCompleted && i.devices.some((d) => d.profile))))
          .map((i) => i.entry_id),
      );
    } catch (err) {
      this._discoveryError = t("Home Assistant nicht erreichbar: {error}", { error: err.message });
    }
  }

  get _devices() {
    return (this._integrations ?? [])
      .filter((i) => this._selected.has(i.entry_id))
      .flatMap((i) => i.devices.map((d) => ({ ...d, integration: i.name ?? i.title })))
      .filter((d) => d.profile);
  }

  /** Save what the current step has edited but not saved yet; false keeps the user there. */
  async _savePending() {
    const area = STEPS[this._step][0];
    if (area === "devices") {
      const find = (devices) =>
        devices.flatMap((d) => [d, ...find(d.components ?? [])]);
      const discovered = find((this._integrations ?? []).flatMap((i) => i.devices ?? []));
      for (const device of discovered.filter((d) => this._dirty.has(d.device_id) && this._configDevices[d.device_id])) {
        this._error = null;
        await this._accept(device);
        if (this._error) return false;
      }
    }
    if (area === "devices" || area === "consumers" || area === "sources") {
      const changed = (d) =>
        Object.keys(this._paramEdits[d.id] ?? {}).length > 0 ||
        this._feedEdits[d.id] !== undefined ||
        this._nameEdits[d.id] !== undefined ||
        this._flexEdits[d.id] !== undefined;
      for (const device of this._activeDevices.filter(changed)) {
        if (!(await this._saveDevice(device))) return false;
      }
    }
    if (area === "sources" && this._fixedPriceMode && this._fixedPriceEdit !== undefined) {
      await this._saveFixedPrice();
      if (this._fixedPriceEdit !== undefined) return false;
    }
    if (area === "charging") {
      const charging = this.renderRoot.querySelector("sf-charging");
      if (charging && !(await charging.saveIfChanged())) return false;
    }
    if (area === "standards") {
      const standards = this.renderRoot.querySelector("sf-standards");
      if (standards && !(await standards.saveIfChanged())) return false;
    }
    return true;
  }

  /** Open an area of the settings; item: the page within "Geräte" (undefined: the usual one, _deviceItem). */
  async _goTo(step, item) {
    step = stepIndex(step);
    // Moving on keeps the edits of this area instead of dropping them silently
    if (step !== this._step && !(await this._savePending())) return;
    if (STEPS[step][0] === "devices") {
      if (step === this._step && item !== undefined && item !== this._deviceItem && !(await this._savePending())) return;
      this._deviceChoice = item ?? null;
    }
    // An error of the area left (e.g. a price history that did not load) does not follow to the next
    if (step !== this._step) this._error = null;
    this._step = step;
    this._stopPreview();
    // On phones the areas scroll sideways: keep the chosen one in sight
    this.updateComplete.then(() =>
      this.renderRoot.querySelector(".step.active")?.scrollIntoView({ block: "nearest", inline: "nearest" }),
    );
    const area = STEPS[step][0];
    if (area === "devices") {
      this._startPreview();
      this._loadParameters();
      // The assignment may just have changed under "Laden"
      api.config().then((c) => (this._carWallboxes = carWallboxes(c))).catch(() => {});
      api.integrationReloads().then((r) => (this._reloads = r.devices)).catch(() => (this._reloads = {}));
      api.chargers().then((r) => (this._chargers = r.devices)).catch(() => (this._chargers = {}));
    }
    if (area === "consumers") this._loadParameters();
    if (area === "site") this._startSite();
    if (area === "sources") this._loadSources();
    if (area === "summary") this._loadSummary();
    if (area === "test") this._startTestPolling();
  }

  /** Configured and not switched off: only these are planned, tested and given settings. */
  /** The stored category of a configured device, else one from its live values. */
  _categoryOf(device) {
    const stored = this._configDevices[device.device_id ?? device.ha_device_id];
    return (stored && this._categories[stored.id]) ?? deviceCategory(device, this._previews[device.device_id ?? device.ha_device_id]);
  }

  /** Category of a configured device: from the backend, else from its capabilities. */
  _configuredCategory(device) {
    return (
      this._categories[device.id] ??
      deviceCategory({ capabilities: this._capabilitiesOf(device) }, this._previews[device.ha_device_id])
    );
  }

  async _loadCategories() {
    try {
      this._categories = await api.categories();
    } catch {
      // Grouping falls back to the live values
    }
  }

  get _activeDevices() {
    return Object.values(this._configDevices).filter((d) => !d.disabled);
  }

  get _testableDevices() {
    return this._activeDevices.filter((d) => {
      const caps = this._capabilitiesByHaDevice[d.ha_device_id] ?? [];
      return caps.includes("battery_window") || caps.includes("battery_control");
    });
  }

  _startTestPolling() {
    this._refreshTests();
    this._stopTimer = poll(() => this._refreshTests(), 2000);
  }

  async _refreshTests() {
    const entries = await Promise.all(
      this._testableDevices.map(async (d) => {
        try {
          return [d.id, await api.testState(d.id)];
        } catch {
          return [d.id, this._tests[d.id] ?? null];
        }
      }),
    );
    const tests = Object.fromEntries(entries);
    // A finished test may have stored test_passed_at; reload config once it ends
    const finished = entries.some(([id, t]) => t && !t.running && this._tests[id]?.running);
    this._tests = tests;
    if (finished) {
      this._loadPendingRestore();
      const config = await api.config();
      this._configDevices = configuredDevices(config);
    }
  }

  async _startTest(device) {
    try {
      this._tests = { ...this._tests, [device.id]: await api.startTest(device.id) };
      this._testConfirm = this._without(this._testConfirm, device.id);
      this._error = null;
    } catch (err) {
      this._error = t("Test konnte nicht gestartet werden: {error}", { error: err.message });
    }
  }

  async _abortTest(device) {
    try {
      this._tests = { ...this._tests, [device.id]: await api.abortTest(device.id) };
    } catch (err) {
      this._error = t("Abbruch fehlgeschlagen: {error}", { error: err.message });
    }
  }

  async _loadSummary() {
    try {
      this._summary = await api.summary();
      this._error = null;
    } catch (err) {
      this._error = t("Zusammenfassung konnte nicht geladen werden: {error}", { error: err.message });
    }
  }

  async _completeSetup() {
    try {
      this._summary = await api.completeSetup();
      this._error = null;
      // All areas show from now on, without the steps of the first setup
      if (this._summary.completed) this._setupCompleted = true;
    } catch (err) {
      this._error = t("Einrichtung konnte nicht abgeschlossen werden: {error}", { error: err.message });
    }
  }

  async _loadSources() {
    try {
      this._sources = await api.sources();
      this._error = null;
    } catch (err) {
      this._error = t("Quellen konnten nicht geladen werden: {error}", { error: err.message });
      return;
    }
    await Promise.all([this._loadPriceSeries(), this._loadForecastSeries()]);
  }

  async _loadPriceSeries() {
    this._loadExchangeSeries();
    const tariff = this._sources?.tariff;
    if (!tariff?.import_entity_id && tariff?.fixed_price_ct == null) {
      this._priceSeries = null;
      return;
    }
    try {
      this._priceSeries = await api.tariffSeries(tariff.import_entity_id);
    } catch (err) {
      this._error = t("Preisverlauf konnte nicht geladen werden: {error}", { error: err.message });
    }
  }

  /** How far the exchange prices are published, the rest of the preview is estimated. */
  _exchangeCaption(points) {
    const published = points.filter((p) => !p.estimated).at(-1);
    if (!published) return t("Börsenpreis in ct/kWh, noch nichts veröffentlicht: geschätzt (gestrichelt)");
    const end = new Date(published.end);
    return t("Börsenpreis in ct/kWh: veröffentlicht bis {time}, danach geschätzt (gestrichelt)", {
      time: new Intl.DateTimeFormat(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" }).format(end),
    });
  }

  /** The exchange price ahead for the preview; none (404) without a source. */
  async _loadExchangeSeries() {
    try {
      this._exchangeSeries = await api.tariffExchange();
    } catch {
      this._exchangeSeries = null;
    }
  }

  async _loadForecastSeries() {
    try {
      this._forecastSeries = await api.forecastSeries();
    } catch (err) {
      this._error = t("PV-Prognose konnte nicht geladen werden: {error}", { error: err.message });
    }
  }

  async _setTariff(entityId) {
    if (entityId === FIXED_PRICE) {
      this._fixedPriceMode = true;
      return;
    }
    this._fixedPriceMode = false;
    await this._saveTariff({ ...this._sources.tariff, import_entity_id: entityId || null, fixed_price_ct: null });
  }

  async _saveFixedPrice() {
    const value = fromDisplay(this._fixedPriceEdit ?? "", "ct");
    if (value === undefined || value === null || value < 0) {
      this._error = t("Bitte einen gültigen Preis in ct/kWh eingeben.");
      return;
    }
    // Keep the typed price when saving fails, so it is neither lost nor skipped by "Weiter"
    if (await this._saveTariff({ ...this._sources.tariff, import_entity_id: null, fixed_price_ct: value })) this._fixedPriceEdit = undefined;
  }

  async _saveSurcharges() {
    const edit = this._surchargeEdit ?? {};
    const value = (key, unit) => (edit[key] === undefined ? this._sources.tariff[key] : fromDisplay(edit[key], unit));
    const surcharge = value("exchange_surcharge_ct", "ct");
    const vat = value("exchange_vat_pct", "%");
    if (surcharge === undefined || vat === undefined || (vat !== null && (vat < 0 || vat > 50))) {
      this._error = t("Bitte Aufschlag in ct/kWh und Mehrwertsteuer in % (0–50) eingeben.");
      return;
    }
    if (await this._saveTariff({ ...this._sources.tariff, exchange_surcharge_ct: surcharge, exchange_vat_pct: vat })) {
      this._surchargeEdit = undefined;
      await this._loadPriceSeries();
    }
  }

  async _saveTariff(body) {
    try {
      const tariff = await api.setTariff(body);
      this._sources = { ...this._sources, tariff };
      await this._loadPriceSeries();
      return true;
    } catch (err) {
      this._error = t("Preisquelle konnte nicht gespeichert werden: {error}", { error: err.message });
      this.requestUpdate();
      return false;
    }
  }

  async _assignPlane(plane, deviceId) {
    // Strings of another plant no longer fit
    await this._savePlanes(plane, { device_id: deviceId || null, strings: [] });
  }

  _renderPlaneStrings(plane, strings) {
    const own = strings.filter((s) => s.device_id === plane.device_id);
    if (!plane.device_id || !own.length) return nothing;
    const chosen = new Set(plane.strings ?? []);
    const toggle = (id, on) => {
      const next = new Set(chosen);
      if (on) next.add(id);
      else next.delete(id);
      this._savePlanes(plane, { strings: [...next] });
    };
    return html`<div class="small plane-strings">
      <span class="muted">${t("Gemessen von:")}</span>
      ${own.map(
        (s) => html`<label class="inline"><input type="checkbox" .checked=${chosen.has(s.id)}
          @change=${(e) => toggle(s.id, e.target.checked)}> ${s.name}</label>`,
      )}
      <span class="muted">${t("– dann lernt Sunflow diese Fläche einzeln (z. B. Verschattung).")}</span>
    </div>`;
  }

  async _renamePlane(plane, name) {
    const custom = name.trim() || null;
    await this._savePlanes(plane, { custom_name: custom, name: custom ?? plane.detected_name });
  }

  async _savePlanes(plane, changes) {
    // Apply locally first and save one after another, so a rename followed quickly by an
    // assignment does not overwrite the rename with the older list
    const planes = this._sources.forecast_planes.map((p) =>
      p.ref === plane.ref && p.source === plane.source ? { ...p, ...changes } : p,
    );
    this._sources = { ...this._sources, forecast_planes: planes };
    this._planeSave = (this._planeSave ?? Promise.resolve()).then(() => this._storePlanes());
    return this._planeSave;
  }

  async _storePlanes() {
    const planes = this._sources.forecast_planes;
    try {
      await api.setForecast(
        planes.map(({ source, ref, detected_name, device_id, custom_name, strings }) => ({
          source,
          ref,
          name: detected_name,
          device_id,
          custom_name,
          strings: strings ?? [],
        })),
      );
      await this._loadForecastSeries();
    } catch (err) {
      this._error = t("Prognoseflächen konnten nicht gespeichert werden: {error}", { error: err.message });
    }
  }

  _startSite() {
    this._refreshSite();
    this._stopTimer = poll(() => this._refreshSite(), PREVIEW_INTERVAL_MS);
  }

  async _loadMeasurements() {
    try {
      this._measurements = await api.measurements();
    } catch (err) {
      this._error = t("Messquellen konnten nicht geladen werden: {error}", { error: err.message });
    }
  }

  _setMeasurement(quantity, deviceId) {
    return this._storeMeasurements(() => api.setMeasurements({ [quantity]: deviceId || null }));
  }

  _setLoadPlant(plants, id, added) {
    // Plants in one measurement are only known together: taking one out takes out all of them
    const { measured } = plants.find((p) => p.id === id);
    const keep = plants.filter((p) => (p.id === id ? added : p.added && (added || !measured || !p.measured)));
    return this._storeMeasurements(() => api.setLoadPlants(keep.map((p) => p.id)));
  }

  async _storeMeasurements(store) {
    try {
      this._measurements = await store();
      this._error = null;
    } catch (err) {
      this._error = t("Messquelle konnte nicht gespeichert werden: {error}", { error: err.message });
    }
  }

  _renderMeasurements(byId) {
    // The house load also without a measuring device: then from the balance
    const entries = Object.entries(this._measurements ?? {}).filter(([quantity, m]) => m.options.length || quantity === "load");
    if (!entries.length) return nothing;
    return html`
      <section class="device">
        <div class="device-title">${t("Messquellen")}</div>
        <p class="small muted help">${t("Welches Gerät liefert Leistung und Zählerstände? Gilt für Live, Verlauf, Energiebilanz, Schattenbetrieb und Lastprognose. „Automatisch“ nimmt einen eigenen Zähler (z. B. am Stromzähler) vor dem Wechselrichter; misst nichts den ganzen Hausverbrauch, berechnet Sunflow ihn aus PV, Netz und Speicher.")}</p>
        ${entries.map(([quantity, m]) => {
          const auto = m.effective && !m.selected
            ? t("Automatisch ({name})", { name: byId[m.effective]?.name ?? m.options.find((o) => o.id === m.effective)?.name })
            : m.effective ? t("Automatisch") : t("Automatisch (aus PV, Netz und Speicher berechnet)");
          return html`
            <div class="field wide">
              <span class="field-label">${m.label}</span>
              <sf-picker label=${m.label} hide-values empty-label=${auto} .value=${m.selected ?? ""}
                .options=${m.options.map((o) => ({ value: o.id, label: o.name, detail: o.power_w === null ? t("kein Messwert") : t("jetzt {value}", { value: formatValue(o.power_w, "W") }) }))}
                @change=${(e) => this._setMeasurement(quantity, e.detail.value)}></sf-picker>
              ${m.power_w === null ? nothing : html`<span class="small muted">${t("jetzt {value}", { value: formatValue(m.power_w, "W") })}</span>`}
              ${!m.selected && !m.effective && m.unmeasured.length
                ? html`<span class="small muted help">${t("{name} misst {plants} nicht mit, sein Hausverbrauch wäre zu niedrig. Deshalb berechnet Sunflow ihn.", { name: m.automatic, plants: m.unmeasured.join(", ") })}</span>`
                : nothing}
              ${m.plants.length ? this._renderLoadPlants(m.plants, byId[m.selected]?.name) : nothing}
            </div>
          `;
        })}
      </section>
    `;
  }

  /** Which other inverters count in addition to the one that gives the house load. */
  _renderLoadPlants(plants, name) {
    return html`
      <span class="field-label">${t("Dazu zählt die Leistung von")}</span>
      ${plants.map((p) => html`<label class="inline"><input type="checkbox" .checked=${p.added}
        @change=${(e) => this._setLoadPlant(plants, p.id, e.target.checked)}> ${p.name}
        ${p.power_w === null ? nothing : html`<span class="small muted">${t("jetzt {value}", { value: formatValue(p.power_w, "W") })}</span>`}</label>`)}
      <span class="small muted help">${t("Wähle die Wechselrichter, die {name} nicht in seinen Hausverbrauch einrechnet.", { name })}
        ${plants.some((p) => p.measured) ? t("Was er davon über „PV extern“ schon misst, zieht Sunflow ab, auch wenn diese Messung zeitweise ausfällt.") : nothing}</span>
    `;
  }

  async _refreshSite() {
    // The choices show what each source measures now
    this._loadMeasurements();
    try {
      this._site = await api.site();
    } catch (err) {
      this._error = t("Anlagenstatus konnte nicht geladen werden: {error}", { error: err.message });
    }
  }

  /** Capabilities of a configured device; manual devices are not part of discovery. */
  _capabilitiesOf(device) {
    return (
      this._capabilitiesByHaDevice[device.ha_device_id]
      ?? (device.profile.startsWith(MANUAL_PREFIX) ? MANUAL_CAPABILITIES[device.profile.slice(MANUAL_PREFIX.length)] ?? ["load"] : [])
    );
  }

  get _capabilitiesByHaDevice() {
    return Object.fromEntries(
      (this._integrations ?? []).flatMap((i) => i.devices.map((d) => [d.device_id, d.capabilities ?? []])),
    );
  }

  async _loadParameters() {
    this._loadCategories();
    const devices = this._activeDevices;
    try {
      const results = await Promise.all(devices.map(async (d) => [d.id, await api.parameters(d.id)]));
      this._params = Object.fromEntries(results);
      const estimates = await Promise.all(
        devices
          .filter((d) => this._params[d.id].some((p) => p.name === "efficiency_pct"))
          .map(async (d) => [d.id, await api.efficiency(d.id).catch(() => null)]),
      );
      this._efficiency = Object.fromEntries(estimates);
    } catch (err) {
      this._error = t("Kenndaten konnten nicht geladen werden: {error}", { error: err.message });
    }
  }

  _editParam(deviceId, name, text) {
    this._paramEdits = { ...this._paramEdits, [deviceId]: { ...(this._paramEdits[deviceId] ?? {}), [name]: text } };
  }

  _editFeedIn(deviceId, field, value) {
    this._feedEdits = { ...this._feedEdits, [deviceId]: { ...(this._feedEdits[deviceId] ?? {}), [field]: value } };
  }

  async _removeDevice(device) {
    if (!(await confirmDialog({
      title: t("„{name}“ entfernen?", { name: device.name }),
      text: t("Planung, Live und Steuerung berücksichtigen es dann nicht mehr. In Home Assistant bleibt das Gerät unverändert. Zum vorübergehenden Abschalten genügt „aktiv“ – dann bleiben die Einstellungen erhalten."),
      confirm: t("Entfernen"),
      danger: true,
    }))) {
      return;
    }
    try {
      const { warning } = await api.removeDevice(device.id);
      const remaining = { ...this._configDevices };
      delete remaining[device.ha_device_id];
      this._configDevices = remaining;
      // An integration with nothing taken over any more is no longer in use
      const owner = (this._integrations ?? []).find((i) => (i.devices ?? []).some(function has(d) {
        return d.device_id === device.ha_device_id || (d.components ?? []).some(has);
      }));
      if (owner && !this._configuredOf(owner).length && !owner.optimizers_used) {
        this._selected = new Set([...this._selected].filter((id) => id !== owner.entry_id));
      }
      this._error = warning ?? null;
    } catch (err) {
      this._error = t("Gerät konnte nicht entfernt werden: {error}", { error: err.message });
    }
  }

  async _saveDevice(device) {
    const params = this._params[device.id] ?? [];
    const parameters = {};
    for (const [name, text] of Object.entries(this._paramEdits[device.id] ?? {})) {
      const param = params.find((p) => p.name === name);
      const unit = param?.unit;
      const value = fromDisplay(text, unit);
      if (value === undefined) {
        this._error = t("Ungültige Zahl bei „{name}“.", { name: paramLabel(name) });
        return false;
      }
      const shown = (v) => `${toDisplay(v, unit)}${unit ? ` ${displayUnit(unit)}` : ""}`;
      if (value !== null && ((param?.min != null && value < param.min) || (param?.max != null && value > param.max))) {
        this._error = t("„{name}“: erlaubt sind {min} bis {max}.", {
          name: paramLabel(name),
          min: param.min != null ? shown(param.min) : "…",
          max: param.max != null ? shown(param.max) : "…",
        });
        return false;
      }
      parameters[name] = value;
    }
    const changes = { parameters };
    if (this._nameEdits[device.id] !== undefined) changes.name = this._nameEdits[device.id];
    if (this._flexEdits[device.id] !== undefined) {
      const flex = { ...device.flex, ...this._flexEdits[device.id] };
      if (flex.target === undefined || flex.target_max === undefined || flex.alternative_cost_ct === undefined
        || ("legionella_c" in flex && flex.legionella_c === undefined) || ("legionella_days" in flex && flex.legionella_days === undefined)) {
        this._error = t("Bitte gültige Zahlen bei der Planung eingeben.");
        return false;
      }
      changes.flex = flex;
    }
    const feedEdit = this._feedEdits[device.id];
    if (feedEdit) {
      const rate = fromDisplay(feedEdit.rate ?? toDisplay(device.feed_in?.rate_ct_per_kwh, "ct"), "ct");
      if (rate === undefined) {
        this._error = t("Ungültige Zahl bei der Vergütung.");
        return false;
      }
      changes.feed_in = { model: feedEdit.model ?? device.feed_in?.model ?? "eeg_fixed", rate_ct_per_kwh: rate };
    }
    this._busy = new Set([...this._busy, device.id]);
    try {
      const saved = await api.updateDevice(device.id, changes);
      this._configDevices = { ...this._configDevices, [saved.ha_device_id]: saved };
      this._loadCategories();
      const fresh = await api.parameters(device.id);
      this._params = { ...this._params, [device.id]: fresh };
      this._paramEdits = { ...this._paramEdits, [device.id]: {} };
      this._feedEdits = { ...this._feedEdits, [device.id]: undefined };
      this._nameEdits = { ...this._nameEdits, [device.id]: undefined };
      this._flexEdits = { ...this._flexEdits, [device.id]: undefined };
      this._error = null;
      return true;
    } catch (err) {
      this._error = t("Kenndaten konnten nicht gespeichert werden: {error}", { error: err.message });
      return false;
    } finally {
      this._busy = this._without(this._busy, device.id);
    }
  }

  async _setMeasuredBy(device, value) {
    const changes = value ? { measured_by: { device_id: value, role: "pv_ext_power" } } : { clear_measured_by: true };
    try {
      const saved = await api.updateDevice(device.id, changes);
      this._configDevices = { ...this._configDevices, [saved.ha_device_id]: saved };
      this._loadCategories();
      await this._refreshSite();
    } catch (err) {
      this._error = t("Zuordnung konnte nicht gespeichert werden: {error}", { error: err.message });
    }
  }

  _startPreview() {
    this._stopPreview();
    this._refreshPreviews();
    this._stopTimer = poll(() => this._refreshPreviews(), PREVIEW_INTERVAL_MS);
  }

  _stopPreview() {
    this._stopTimer?.();
    this._stopTimer = null;
  }

  async _refreshPreviews() {
    // Edits and the timer both refresh; an older, slower response must not win
    const sequence = (this._previewSequence = (this._previewSequence ?? 0) + 1);
    // On a device's own page only that one is asked for
    const item = STEPS[this._step][0] === "devices" ? this._deviceItem : "";
    const one = this._devices.filter((d) => d.device_id === item);
    const results = await Promise.all(
      (one.length ? one : this._devices).map(async (d) => {
        try {
          return [d.device_id, await api.preview(d.device_id, d.profile, this._overrides[d.device_id])];
        } catch (err) {
          return [d.device_id, { error: err.message }];
        }
      }),
    );
    if (sequence !== this._previewSequence) return;
    for (const [deviceId, preview] of results) {
      if (!preview.balance) continue;
      const history = [...(this._balanceHistory[deviceId] ?? []), preview.balance];
      this._balanceHistory[deviceId] = history.slice(-BALANCE_SAMPLES);
    }
    this._previews = { ...(one.length ? this._previews : {}), ...Object.fromEntries(results) };
  }

  /** The integration's devices (and components) taken over, active or not. */
  _configuredOf(integration) {
    const all = (devices) => devices.flatMap((d) => [d, ...all(d.components ?? [])]);
    return all(integration.devices ?? []).map((d) => this._configDevices[d.device_id]).filter(Boolean);
  }

  async _toggle(integration) {
    if (!integration.supported) return;
    const selected = new Set(this._selected);
    if (selected.has(integration.entry_id)) {
      // Not using an integration any more removes what was taken over from it
      const devices = this._configuredOf(integration);
      if ((devices.length || integration.optimizers_used) && !(await this._removeIntegration(integration, devices))) return;
      selected.delete(integration.entry_id);
    } else {
      selected.add(integration.entry_id);
    }
    this._selected = selected;
    this._touchedIntegrations = new Set([...this._touchedIntegrations, integration.entry_id]);
  }

  async _removeIntegration(integration, devices) {
    const names = [...devices.map((d) => d.name), ...(integration.optimizers_used ? [t("Optimierer")] : [])];
    if (!(await confirmDialog({
      title: t("„{name}“ nicht mehr verwenden?", { name: integration.name ?? integration.title }),
      text: t("Sunflow entfernt {names} mit allen Einstellungen. In Home Assistant bleibt alles unverändert. Zum vorübergehenden Abschalten genügt „aktiv“ beim Gerät.", { names: names.join(", ") }),
      confirm: t("Entfernen"),
      danger: true,
    }))) {
      return false;
    }
    this._busy = new Set([...this._busy, integration.entry_id]);
    try {
      const warnings = [];
      for (const device of devices) {
        const { warning } = await api.removeDevice(device.id);
        if (warning) warnings.push(warning);
        const remaining = { ...this._configDevices };
        delete remaining[device.ha_device_id];
        this._configDevices = remaining;
      }
      if (integration.optimizers_used) {
        await api.useOptimizers(integration.entry_id, false);
        this._integrations = this._integrations.map((i) => (i.entry_id === integration.entry_id ? { ...i, optimizers_used: false } : i));
      }
      this._error = warnings.join(" ") || null;
      return true;
    } catch (err) {
      this._error = t("Nicht alles entfernt: {error}", { error: err.message });
      return false;
    } finally {
      this._busy = this._without(this._busy, integration.entry_id);
    }
  }

  async _accept(device) {
    const id = device.device_id;
    const overrides = this._overrides[id] ?? {};
    this._busy = new Set([...this._busy, id]);
    try {
      const stored = this._configDevices[id];
      const saved = stored
        ? await api.setOverrides(stored.id, overrides)
        : await api.addDevice(id, device.profile, overrides);
      this._configDevices = { ...this._configDevices, [id]: saved };
      this._editing = this._without(this._editing, id);
      this._dirty = this._without(this._dirty, id);
      this._error = null;
    } catch (err) {
      this._error = t("Gerät konnte nicht gespeichert werden: {error}", { error: err.message });
    } finally {
      this._busy = this._without(this._busy, id);
    }
  }

  _without(set, value) {
    const copy = new Set(set);
    copy.delete(value);
    return copy;
  }

  async _toggleEdit(device) {
    const id = device.device_id;
    if (this._editing.has(id)) {
      this._editing = this._without(this._editing, id);
      return;
    }
    this._editing = new Set([...this._editing, id]);
    if (!this._entities[id]) {
      try {
        // Also sensors of other devices (a template for the house load), after the device's own
        this._entities = { ...this._entities, [id]: await api.entities(id, true) };
      } catch (err) {
        this._error = t("Entitäten konnten nicht geladen werden: {error}", { error: err.message });
      }
    }
  }

  _setOverride(deviceId, role, field, value) {
    const deviceOverrides = { ...(this._overrides[deviceId] ?? {}) };
    const roleOverride = { ...(deviceOverrides[role] ?? {}) };
    if (value === null || value === "") delete roleOverride[field];
    else roleOverride[field] = value;
    if (Object.keys(roleOverride).length) deviceOverrides[role] = roleOverride;
    else delete deviceOverrides[role];
    this._overrides = { ...this._overrides, [deviceId]: deviceOverrides };
    this._dirty = new Set([...this._dirty, deviceId]);
    this._balanceHistory[deviceId] = [];
    this._refreshPreviews();
  }

  _resetOverrides(deviceId) {
    this._overrides = { ...this._overrides, [deviceId]: {} };
    this._dirty = new Set([...this._dirty, deviceId]);
    this._balanceHistory[deviceId] = [];
    this._refreshPreviews();
  }

  /** The switches a page has: explanations wherever there are some (not Live), recommendations only in Analysis. */
  _displayToggles(placement) {
    const view = this._view;
    return html`<sf-display-toggles placement=${placement} ?help=${view !== "live"} ?suggestions=${view === "analysis"}></sf-display-toggles>`;
  }

  render() {
    return html`
      <sf-app-header .view=${this._view} .views=${this._views()} .menu=${this.menu} ?collapsed=${this.collapsed} ?dropdown=${this.dropdown}
        .subs=${this.tree ? this._subItems(this._view) : []} .menus=${this.dropdown ? this._dropdowns() : {}} .row=${this.row ? this._rowItems() : []} @sf-header-height=${this._onHeaderHeight} .spare=${this._spareSwitches()} ?narrow=${this.helpColumn} ?embedded=${EMBEDDED} .haConnected=${this._haConnected} .takeover=${this._takeover}
        .badge=${this._suggestions ? this._recommendationCount ?? 0 : 0}>
        ${this._displayToggles("header")}
      </sf-app-header>
      <sf-command-palette .search=${(query) => this._paletteItems(query)}></sf-command-palette>
      ${this._haConnected === false
        ? html`<div class="restore-banner" role="alert">${t("Keine Verbindung zu Home Assistant – Werte sind evtl. veraltet.")}</div>`
        : nothing}
      ${this._renderPendingRestore()}
      ${this._renderPage()}
      ${this._renderHelpColumn()}
    `;
  }

  /** The column of explanations: the one last tapped, and what the page is about. */
  _renderHelpColumn() {
    if (!this.helpColumn) return nothing;
    const text = this._helpText;
    return html`<aside class="help-column ${this._helpOpen && text ? "open" : ""}" aria-label=${t("Erklärungen")}>
      <div class="hc-head">
        <strong>${t("Erklärungen")}</strong>
        <button class="hc-close" aria-label=${t("Schließen")} @click=${() => (this._helpOpen = false)}>×</button>
      </div>
      ${text
        ? html`<section class="hc-text">${text.title ? html`<h3>${text.title}</h3>` : nothing}${text.texts.map((p) => html`<p>${p}</p>`)}</section>`
        : nothing}
      ${this._helpIntro ? html`<section class="hc-intro"><h3>${t("Diese Seite")}</h3><p>${this._helpIntro}</p></section>` : nothing}
      <p class="hc-hint">${t("Ein Klick auf ein ? zeigt dessen Erklärung hier.")}</p>
    </aside>`;
  }

  /** The introduction of the page now open (the explanation below its title), once its data is there. */
  async _collectIntro() {
    const token = (this._introToken = (this._introToken ?? 0) + 1);
    for (const wait of [200, 800, 2500]) {
      await new Promise((resolve) => setTimeout(resolve, wait));
      if (token !== this._introToken) return;
      const main = this.renderRoot.querySelector(".layout main");
      // The page itself, or an area of the settings that is a component of its own (sf-heat-pump, sf-vehicles …)
      const roots = [main, ...[...(main?.children ?? [])].filter((el) => el.shadowRoot && el.tagName !== "SF-DISPLAY-TOGGLES").map((el) => el.shadowRoot)];
      const help = roots.map((root) => root?.querySelector(".heading .help, .title-row + .help, h1 + .help")).find(Boolean);
      if (help) {
        this._helpIntro = help.textContent.replace(/\s+/g, " ").trim();
        return;
      }
    }
    this._helpIntro = null;
  }

  /** What the search offers: pages and switches at once, settings and devices for what is typed. */
  _paletteItems(query) {
    const go = (view, step) => () => this._setView(view, step);
    const help = shown("help");
    const fixed = [
      ...this._views().map(([view, label, icon]) => ({ label, icon, group: t("Seiten"), keywords: view, run: go(view) })),
      ...STEPS.map(([step, label]) => ({
        label, hint: t("Einstellungen"), icon: VIEWS.at(-1)[2], group: t("Einstellungen"), keywords: `einstellungen settings ${step}`, run: go("setup", step),
      })),
      ...[
        ["auto", t("Farbschema: wie Home Assistant"), "auto system"],
        ["light", t("Farbschema: hell"), "light tag"],
        ["dark", t("Farbschema: dunkel"), "dark nacht nachtmodus"],
      ]
        .filter(([choice]) => choice !== this._theme)
        .map(([choice, label, keywords]) => ({
          label, icon: THEME_ICON, group: t("Schalter"), keywords: `theme farbe ${keywords}`, run: () => setThemeChoice(choice),
        })),
      ...[["menu", t("Hauptmenü {place}")], ["submenu", t("Untermenü {place}")]].flatMap(([key, label]) =>
        this._placesOf(key).filter(([place]) => place !== this._placeChosen(key)).map(([place, name]) => ({
          label: t(label, { place: name }), icon: SWITCH_ICON, group: t("Schalter"),
          keywords: "layout menü untermenü bereiche seitenleiste sidebar oben links navigation", run: () => this._setMenu({ [key]: place }),
        }))),
      ...(this.menu === "left"
        ? [{
            label: this.collapsed ? t("Menü mit Namen zeigen") : t("Menü auf Symbole einklappen"),
            icon: SWITCH_ICON, group: t("Schalter"), keywords: "menü einklappen ausklappen symbole kompakt collapse", run: () => setCollapsed(!this.collapsed),
          }]
        : []),
      {
        label: shown("column") ? t("Erklärungen an ihrer Stelle öffnen") : t("Erklärungen in einer Spalte rechts öffnen"),
        icon: SWITCH_ICON, group: t("Schalter"), keywords: "hilfe help erklärung spalte column",
        run: () => {
          const column = !shown("column");
          setShown("column", column);
          if (column) setShown("help", false);
        },
      },
      {
        label: help ? t("Erklärtexte ausblenden") : t("Erklärtexte einblenden"),
        icon: SWITCH_ICON, group: t("Schalter"), keywords: "hilfe help erklärung", run: () => setShown("help", !help),
      },
      {
        label: this._advanced ? t("Expertenmodus ausschalten") : t("Expertenmodus einschalten"),
        icon: SWITCH_ICON, group: t("Schalter"), keywords: "experte expert advanced erweitert", run: () => this._setAdvanced(!this._advanced),
      },
    ];
    const words = normalize(query).split(" ").filter(Boolean);
    if (!words.length) return fixed.filter((item) => item.group !== t("Einstellungen"));
    const matches = fixed.filter((item) => {
      const text = normalize(`${item.label} ${item.keywords}`);
      return words.every((word) => text.includes(word));
    });
    const viewName = Object.fromEntries(VIEWS.map(([view, label]) => [view, label]));
    // What the other pages show: found by heading or a related word, opened in its area at that heading
    const pages = VIEW_ENTRIES.map(([view, label, keywords, section]) => ({
      view, section, label: t(label), keywords: `${label} ${keywords}`,
      hint: [viewName[view], SECTIONS[view]?.find(([key]) => key === section)?.[1]].filter(Boolean).join(" · "),
    }));
    const found = searchSettings(query, STEPS, [...pages, ...this._deviceEntries()], 12)
      .filter((r) => !r.area)
      .map((r) => ({
        label: r.label,
        hint: r.view ? r.hint : [STEPS.find(([key]) => key === r.step)?.[1], r.hint].filter(Boolean).join(" · "),
        icon: r.view ? VIEWS.find(([view]) => view === r.view)?.[2] : undefined,
        group: r.view ? t("Auf den Seiten") : t("Einstellungen"),
        run: async () => {
          await this._setView(r.view ?? "setup", r.view ? r.section : r.step);
          if (r.view && this._view === r.view) this._reveal(r.label);
          else if (!r.view && this._view === "setup") this._openSearchResult(r);
        },
      }))
      // Pages before settings, each kind in the order of its match
      .sort((x, y) => (x.group === t("Einstellungen")) - (y.group === t("Einstellungen")));
    return [...matches, ...found];
  }

  /** Whether Sunflow controls stands in the settings, unless the user shows it on the page "Steuerung". */
  _placeOf(view, step) {
    return view === "control" && step === "takeover" && hiddenOf("control", this._hiddenAreas).includes("takeover") ? ["setup", "control"] : [view, step];
  }

  /** Open a page; step: the area to open with it (of the settings, or of a page with areas). */
  async _setView(view, step, item) {
    [view, step] = this._placeOf(view, step);
    if (SECTIONS[view] && step !== undefined && step !== null) {
      if (this._sections[view] !== step) window.scrollTo({ top: 0 });
      this._sections = { ...this._sections, [view]: step };
    }
    if (view === this._view) {
      if (view === "setup" && step !== undefined) await this._goTo(step, item);
      return;
    }
    // Leaving the settings keeps their unsaved edits as well
    if (this._view === "setup" && !(await this._savePending())) return;
    this._view = view;
    // Coming from another page nothing is unsaved: page and area change in one go (one entry for the back button)
    if (view === "setup" && step !== undefined) this._step = stepIndex(step);
    if (view === "setup") this._goTo(this._step, item);
    else this._stopPreview();
    window.scrollTo({ top: 0 });
    // The control page may just have switched Sunflow on or off
    this._loadStatus();
  }

  updated(changed) {
    if (["_view", "_step", "_sections", "_reported"].some((key) => changed.has(key))) this._showOpenArea();
    if (changed.has("_configDevices")) this._checkLacking();
    this._updateNavMore();
    // Another page: its explanations, not those of the one before
    if (this.helpColumn && (changed.has("_view") || changed.has("_step") || changed.has("_sections") || changed.has("helpColumn"))) {
      if (!changed.has("helpColumn")) this._helpText = null;
      this._collectIntro();
    }
    // The first page replaces the address it was opened with; every further one can be gone back to
    if (changed.has("_view") || changed.has("_step") || changed.has("_sections") || changed.has("_deviceChoice")) {
      this._syncRoute(changed.has("_view") && !changed.get("_view"));
    }
  }

  _updateNavMore() {
    const nav = this.renderRoot?.querySelector(".nav-wrap nav");
    const more = nav
      ? { left: nav.scrollLeft > 2, right: nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 2 }
      : { left: false, right: false };
    // Only a real change renders again
    if (more.left !== this._navMore.left || more.right !== this._navMore.right) this._navMore = more;
  }

  /** Where the areas scroll sideways, the open one stands in the middle. */
  _showOpenArea() {
    const nav = this.renderRoot?.querySelector(".nav-wrap nav");
    const open = nav?.querySelector(".active");
    if (!open || nav.scrollWidth <= nav.clientWidth) return;
    const [bar, item] = [nav.getBoundingClientRect(), open.getBoundingClientRect()];
    nav.scrollLeft += item.left + item.width / 2 - (bar.left + bar.width / 2);
  }

  _scrollNav(direction) {
    const nav = this.renderRoot.querySelector(".nav-wrap nav");
    nav?.scrollBy({ left: direction * nav.clientWidth * 0.7, behavior: "smooth" });
  }

  /** The areas the step list shows: during the first setup only its own, afterwards all. */
  _wizardSteps() {
    const all = STEPS.map((step, i) => [i, ...step]);
    return this._setupCompleted ? all : all.filter(([, key]) => FIRST_STEPS.includes(key));
  }

  /** During the first setup: the next or previous of its areas from the one open (by position, also from another area). */
  _firstStep(direction) {
    const order = FIRST_STEPS.map((key) => stepIndex(key));
    const at = order.indexOf(this._step);
    if (at >= 0) return order[at + direction];
    // Opened from a link (e.g. a hint of the summary): back to the summary, forward too
    return order.at(-1);
  }

  _renderFirstSetupHead() {
    const at = FIRST_STEPS.indexOf(STEPS[this._step][0]);
    return html`<div class="first-setup">
      <div class="small muted">${at >= 0
        ? t("Einrichtung · Schritt {step} von {count}", { step: at + 1, count: FIRST_STEPS.length })
        : t("Einrichtung · zusätzlicher Bereich")}</div>
      <div class="progress" role="progressbar" aria-valuemin="0" aria-valuemax=${FIRST_STEPS.length} aria-valuenow=${at + 1}>
        <i style=${`width: ${((at >= 0 ? at + 1 : FIRST_STEPS.length - 1) / FIRST_STEPS.length) * 100}%`}></i>
      </div>
    </div>`;
  }

  /** The open page: with the menu of its areas (above or at the left of it) when it has areas. */
  _renderPage() {
    const view = this._view;
    const areas = this._openOf(view)?.areas ?? [];
    const page = {
      live: html`<sunflow-live></sunflow-live>`,
      control: html`<sunflow-control .areas=${areas} .columns=${this._deviceColumns} .hidden=${this._hiddenAreas}></sunflow-control>`,
      plan: html`<sunflow-plan .areas=${areas}></sunflow-plan>`,
      analysis: html`<sunflow-analysis .areas=${areas}></sunflow-analysis>`,
      stats: html`<sunflow-stats .areas=${areas}></sunflow-stats>`,
      site: html`<sunflow-site></sunflow-site>`,
    }[view] ?? this._renderSetupPage();
    const items = this._subItems(view);
    if (!items.length) return html`<div class="layout"><main>${page}</main></div>`;
    // The bar above the page may be wider than the page's content
    if (this.submenu !== "left") return html`${this._renderSubmenu(items)}<div class="layout"><main>${page}</main></div>`;
    return html`<div class="layout beside">${this._renderSubmenu(items)}<main>${page}</main></div>`;
  }

  /** The areas of the page open, for the menu: {key, label, active, dot, go}. */
  _subItems(view) {
    if (view === "setup") {
      const first = !this._setupCompleted;
      return this._wizardSteps().map(([i, key, label], n) => {
        const active = i === this._step;
        // The pages within "Geräte" below it, while it is open
        const children = active && key === "devices"
          ? this._deviceMenu().map((entry) => entry.group
            ? entry
            : { ...entry, active: entry.key === this._deviceItem, go: () => this._openDeviceItem(entry.key) })
          : [];
        return {
          key, label, active, children,
          dot: first ? { done: i < this._step, text: i < this._step ? "✓" : String(n + 1) } : null,
          go: () => this._goTo(i, key === "devices" ? null : undefined),
        };
      });
    }
    const entries = this._submenuOf(view);
    // All areas on one page: nothing to choose
    if (!entries || entries.length < 2) return [];
    const { area } = this._openOf(view);
    return entries.map(({ key, label, areas }) => ({ key, label, active: areas.includes(area), dot: null, go: () => this._setView(view, key) }));
  }

  /** Both menus at the top: the areas of every page, to open below its entry; the first setup keeps its steps in view. */
  _dropdowns() {
    return Object.fromEntries(this._views().map(([view]) => [view, view === "setup" && !this._setupCompleted ? [] : this._subItems(view)]));
  }

  /** The second row in the frame of the main menu; the first setup keeps its steps above the page. */
  _rowItems() {
    return this._view === "setup" && !this._setupCompleted ? [] : this._subItems(this._view);
  }

  /** What stays in view while a page scrolls stands below the menu bar, however many rows it has. */
  _onHeaderHeight({ detail: { height } }) {
    if (height === null) this.style.removeProperty("--sf-sticky-top");
    else this.style.setProperty("--sf-sticky-top", `${height + 8}px`);
  }

  /** Room for the switches this page lacks (_displayToggles), as wide as their buttons. */
  _spareSwitches() {
    return this._view === "analysis" ? 0 : this._view === "live" ? 72 : 38;
  }

  _placesOf(key) {
    return key === "menu" ? MENU_PLACES : submenuPlaces(this.menu);
  }

  /** The place in force among those offered: next to a main menu on the left there is one kind of "top". */
  _placeChosen(key) {
    return this._placesOf(key).some(([place]) => place === this[key]) ? this[key] : "top";
  }

  /** The menu of the areas: a column at the left (on a phone a row) or a row of tabs above the page. */
  _renderSubmenu(items) {
    const button = (item) => html`<button class="step ${item.active ? "active" : ""}" aria-current=${item.active ? "page" : "false"} @click=${item.go}>
      ${item.dot ? html`<span class="dot ${item.dot.done ? "done" : ""}">${item.dot.text}</span>` : nothing}
      <span>${item.label}</span>
    </button>`;
    // A third level (the devices of "Geräte"): below its entry, or a row of its own (tabs at the top, phones)
    const child = (entry) => entry.group
      ? html`<span class="child-group">${entry.group}</span>`
      : html`<button class="child ${entry.active ? "active" : ""}" aria-current=${entry.active ? "page" : "false"} @click=${entry.go}>
          ${entry.done ? html`<span class="child-done" aria-label=${t("erledigt")}>✓</span>` : nothing}<span>${entry.label}</span></button>`;
    const children = items.find((item) => item.active)?.children ?? [];
    const row = children.length ? html`<nav class="children-row" aria-label=${t("Geräte")}>${children.map(child)}</nav>` : nothing;
    const entry = (item) => (this.submenu === "left" && item.active && item.children?.length
      ? html`${button(item)}<div class="children">${item.children.map(child)}</div>`
      : button(item));
    const list = html`${this._navMore.left
        ? html`<button class="nav-more left" aria-label=${t("Weitere Bereiche links")} @click=${() => this._scrollNav(-1)}>‹</button>`
        : nothing}
      <nav aria-label=${t("Bereiche")} @scroll=${() => this._updateNavMore()}>${items.map(entry)}</nav>
      ${this._navMore.right
        ? html`<button class="nav-more right" aria-label=${t("Weitere Bereiche rechts")} @click=${() => this._scrollNav(1)}>›</button>`
        : nothing}`;
    if (this.submenu !== "left") {
      return html`<div class="subtabs-wrap">
        <div class="nav-wrap subtabs ${this._view === "setup" && !this._setupCompleted ? "steps" : ""}">${list}</div>${row}
      </div>`;
    }
    return html`<aside class="sidebar">
      <button class="find" @click=${() => this._palette?.open()}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4"></path></svg>
        ${t("Suchen und springen")}
      </button>
      <div class="nav-wrap">${list}</div>
      ${row}
    </aside>`;
  }

  /** The settings: the area open, during the first setup with its progress and Next/Back. */
  _renderSetupPage() {
    const first = !this._setupCompleted;
    return html`
      ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
      ${first ? this._renderFirstSetupHead() : nothing}
      ${this._displayToggles("title")}
      ${this._renderStep()}
      ${first && STEPS[this._step][0] === "devices" ? this._renderDevicesFooter() : first
        ? html`<div class="footer">
            ${this._firstStep(-1) !== undefined && this._step !== stepIndex(FIRST_STEPS[0])
              ? html`<button class="secondary" @click=${() => this._goTo(this._firstStep(-1))}>${t("Zurück")}</button>`
              : nothing}
            <span class="spacer"></span>
            ${!FIRST_STEPS.includes(STEPS[this._step][0])
              ? html`<button class="primary" @click=${() => this._goTo(this._firstStep(1))}>${t("Zurück zur Einrichtung")}</button>`
              : this._firstStep(1) !== undefined
                ? html`<button class="primary" @click=${() => this._goTo(this._firstStep(1))}>${t("Weiter")}</button>`
                : nothing}
          </div>`
        : nothing}
    `;
  }

  _deviceEntries() {
    return (this._devices ?? []).map((d) => ({ step: "devices", device: d.device_id, label: d.name, keywords: "gerät device", hint: t("Gerät") }));
  }

  /** Opens the area of a result and shows the setting: scrolled into view, opened and highlighted. */
  async _openSearchResult(result) {
    await this._goTo(result.step, result.device ?? (result.step === "devices" ? "" : undefined));
    if (STEPS[this._step][0] !== result.step) return;
    if (result.area || result.device) {
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    // A setting of the devices may stand on any device's page: all devices first, then each one
    if (result.step === "devices") {
      for (const item of ["", ...this._sortedDevices.filter((d) => this._taken(d)).map((d) => d.device_id)]) {
        if (item) await this._openDeviceItem(item);
        await this.updateComplete;
        await new Promise((resolve) => setTimeout(resolve, 400));
        const page = this.renderRoot.querySelector(".layout main");
        if (page && findLabel(page, result.label)) break;
      }
    }
    this._reveal(result.label, true);
  }

  /**
   * Shows the heading or field with this text on the open page: scrolled into view, opened and
   * highlighted. expert: switch the expert mode on when the text only shows there.
   */
  async _reveal(label, expert = false) {
    // Pages load their data after opening
    const started = Date.now();
    let element = null;
    while (!element && Date.now() - started < 4000) {
      await this.updateComplete;
      await new Promise((resolve) => setTimeout(resolve, 150));
      const page = this.renderRoot.querySelector(".layout main");
      element = page && findLabel(page, label);
      if (!element && expert && !this._advanced && Date.now() - started > 1500) this._setAdvanced(true);
    }
    if (!element) return;
    for (let node = element; node; node = node.parentNode ?? node.host) {
      if (node.tagName === "DETAILS") node.open = true;
    }
    const target = element.closest(".field, fieldset, label, .card, details, section") ?? element;
    await new Promise((resolve) => requestAnimationFrame(resolve));
    // A whole section is taller than the window: its heading goes to the top, below the menu bar
    const tall = target.getBoundingClientRect().height > window.innerHeight * 0.6;
    // Below the menu bar at the top; a menu on the left leaves the top free
    element.style.scrollMarginTop = this.menu === "top" ? "calc(var(--sf-sticky-top) + 8px)" : "16px";
    (tall ? element : target).scrollIntoView({ block: tall ? "start" : "center", behavior: "smooth" });
    (tall ? element : target).animate(
      [{ boxShadow: "0 0 0 3px var(--sf-primary)", borderRadius: "8px" }, { boxShadow: "0 0 0 3px transparent", borderRadius: "8px" }],
      { duration: 2400, easing: "ease-in" },
    );
  }

  _renderStep() {
    switch (STEPS[this._step][0]) {
      case "integrations":
        return this._renderIntegrations();
      case "devices":
        return this._renderDevices();
      case "test":
        return this._renderDeviceTest();
      case "site":
        return this._renderSite();
      case "vehicles":
        return html`<sf-vehicles></sf-vehicles>`;
      case "charging":
        return html`<sf-charging></sf-charging>`;
      case "heat_pump":
        return html`<sf-heat-pump @open-area=${(e) => this._goTo(e.detail.step)}></sf-heat-pump>`;
      case "consumers":
        return this._renderConsumers();
      case "sources":
        return this._renderSources();
      case "control":
        return html`<sf-takeover errors></sf-takeover>`;
      case "standards":
        return html`<sf-standards></sf-standards>`;
      case "display":
        return this._renderDisplay();
      case "optimizers":
        return html`<sf-optimizers></sf-optimizers>`;
      default:
        return this._renderSummary();
    }
  }

  _renderIntegrations() {
    if (this._integrations === null) {
      return html`<h1>${t("Gefundene Integrationen")}</h1>
        ${this._discoveryError
          ? html`<div class="alert error" role="alert">${this._discoveryError}</div>
              <div><button class="secondary" @click=${() => this._loadDiscovery()}>${t("Erneut versuchen")}</button></div>`
          : html`<p class="muted">${t("Suche in Home Assistant …")}</p>`}`;
    }
    if (!this._haConfigured) {
      return html`<div class="heading">
          <h1>${t("Integrationen")}</h1>
          <p class="muted">${t("Ohne Home Assistant arbeitet Sunflow mit den Geräten, die du hier direkt anbindest.")}
            <button class="link" @click=${() => openCatalog()}>${t("Welche Geräte unterstützt Sunflow?")}</button></p>
        </div>
        ${this._renderDirectForm()}
        ${this._renderMcp()}`;
    }
    return html`
      <div class="heading">
        <h1>${t("Gefundene Integrationen")}</h1>
        <p class="muted help">${t("In deinem Home Assistant laufen diese Integrationen. Wähle aus, was Sunflow nutzen soll.")}
          <button class="link" @click=${() => openCatalog()}>${t("Welche Geräte unterstützt Sunflow?")}</button></p>
      </div>
      ${this._integrations.length === 0
        ? html`<p class="muted">${t("Keine unterstützte Integration gefunden.")}</p>`
        : this._renderIntegrationCards()}
      ${this._renderUnrecognized()}
      ${this._renderDirectForm()}
      ${this._renderIntegrationLink()}
      ${this._renderMcp()}
    `;
  }

  _renderIntegrationCards() {
    const used = (i) => this._selected.has(i.entry_id) || this._touchedIntegrations.has(i.entry_id);
    const visible = this._showUnusedIntegrations ? this._integrations : this._integrations.filter(used);
    const unused = this._integrations.filter((i) => !used(i)).length;
    return html`
      ${visible.length ? html`<div class="cards">${visible.map((i) => this._renderIntegration(i))}</div>` : nothing}
      ${unused
        ? html`<div><button class="secondary" aria-expanded=${this._showUnusedIntegrations}
            @click=${() => (this._showUnusedIntegrations = !this._showUnusedIntegrations)}>
            ${this._showUnusedIntegrations
              ? t("Nicht verwendete ausblenden")
              : t("Nicht verwendete anzeigen ({count})", { count: unused })}
          </button></div>`
        : nothing}
    `;
  }

  /** Devices of supported integrations no profile fits, and unsupported integrations in the energy dashboard: why, and a report link. */
  _renderUnrecognized() {
    const integrations = this._integrations ?? [];
    const devices = integrations.filter((i) => i.supported).flatMap((i) => i.devices.filter((d) => d.mismatch).map((d) => ({ integration: i, device: d })));
    const unsupported = integrations.filter((i) => !i.supported);
    if (!devices.length && !unsupported.length) return nothing;
    return html`<details class="device compact unrecognized">
      <summary class="device-title">${t("Nicht erkannt ({count})", { count: devices.length + unsupported.length })}</summary>
      <p class="small muted help">${t("Diese Geräte und Integrationen kann Sunflow noch nicht einbinden. Mit „Gerät melden“ öffnet sich auf GitHub ein vorausgefülltes Formular – prüfe es vor dem Absenden.")}</p>
      <ul class="summary-list">
        ${devices.map(({ integration, device }) => html`<li>
          <div><strong>${[device.manufacturer, device.model].filter(Boolean).join(" ") || device.name}</strong>
            <span class="small muted">· ${integration.name ?? integration.domain}</span></div>
          <div class="small">${mismatchText(device)}</div>
          <a class="small" target="_blank" rel="noopener" href=${reportUrl({
            integration: integration.domain, manufacturer: device.manufacturer ?? "", model: device.model ?? "",
            details: `${t("Nächstes Profil")}: ${device.mismatch.profile}\n${mismatchText(device)}`,
          })}>${t("Gerät melden")}</a>
        </li>`)}
        ${unsupported.map((i) => html`<li>
          <div><strong>${i.name ?? i.domain}</strong> <span class="small muted">· ${t("im Energie-Dashboard, ohne Profil")}</span></div>
          <a class="small" target="_blank" rel="noopener" href=${reportUrl({
            integration: i.domain,
            manufacturer: i.devices[0]?.manufacturer ?? "", model: i.devices[0]?.model ?? "",
            details: t("Integration ohne Profil in Sunflow"),
          })}>${t("Gerät melden")}</a>
        </li>`)}
      </ul>
    </details>`;
  }

  /** How the Sunflow integration in Home Assistant connects to the App. */
  _renderIntegrationLink() {
    const link = this._link;
    return html`<section class="device compact">
      <div class="device-title">${t("Sunflow-Integration in Home Assistant")}</div>
      <p class="small muted help">${t("Sie bringt die gelernte PV-Prognose ins Energie-Dashboard (je Fläche, Anlage und gesamt), Zähler je PV-String und Sensoren für eigene Automationen. Home Assistant bietet sie unter „Einstellungen → Geräte & Dienste“ als gefunden an, und auch über „Integration hinzufügen“ verbindet sie sich ohne Eingabe. Adresse und Schlüssel braucht es nur ohne Supervisor (z. B. Home Assistant Container).")}</p>
      ${this._renderForecastKinds()}
      ${link
        ? html`<div class="fields">
            <label class="field"><span class="field-label">${t("Adresse")}</span>
              <span class="input-unit"><input readonly .value=${link.url}></span></label>
            <label class="field"><span class="field-label">${t("Schlüssel")}</span>
              <span class="input-unit"><input readonly .value=${link.token}></span></label>
          </div>`
        : html`<div><button class="secondary" @click=${() => this._showLink()}>${t("Zugangsdaten anzeigen …")}</button></div>`}
    </section>`;
  }

  _renderDisplay() {
    const display = this._display;
    if (!display) {
      // Loaded once when the area is first shown; undefined while loading
      if (display === null) {
        this._display = undefined;
        api.display().then((loaded) => (this._display = loaded)).catch(() => (this._display = null));
      }
      return html`<h1>${t("Anzeige")}</h1><p class="muted">${t("Lade …")}</p>`;
    }
    const option = (key, label) => html`<label class="inline">
      <input type="checkbox" .checked=${display[key]} @change=${(e) => this._setDisplay({ [key]: e.target.checked })}> ${label}</label>`;
    return html`
      <div class="heading">
        <h1 @click=${() => this._tapHeading()}>${t("Anzeige")}</h1>
        <p class="muted help">${t("Was die Seiten zeigen – für Handy und größere Bildschirme getrennt.")}</p>
      </div>
      <section class="device compact">
        <div class="device-title">${t("Wetter in der Live-Ansicht")}</div>
        <span class="choices">${option("weather_mobile", t("auf dem Handy"))} ${option("weather_desktop", t("auf Tablet und Computer"))}</span>
        <p class="small muted help">${t("Ausgeblendet bleibt mehr Platz für den Energiefluss. Ist es überall aus, fragt Sunflow die Wettervorhersage für die Live-Ansicht gar nicht erst ab.")}</p>
      </section>
      <section class="device compact">
        <div class="device-title">${t("Seite „Grundstück“")}</div>
        <span class="choices">${option("site_page", t("im Menü zeigen"))}</span>
        <p class="small muted help">${t("Das Grundstück als 3D-Szene mit den Live-Werten. Ausgeblendet bleibt die Szene gespeichert; hier schaltest du die Seite jederzeit wieder ein.")}</p>
      </section>
      <section class="device compact">
        <div class="device-title">${t("Klimadaten von PVGIS")}</div>
        <span class="choices">${option("pvgis", t("Abfrage erlauben"))}</span>
        <p class="small muted help">${t("Für die Ertragsschätzung auf der Seite „Grundstück“ kann Sunflow den Dienst PVGIS der Europäischen Kommission fragen: Gesendet werden der Standort des Grundstücks, auf etwa einen Kilometer gerundet, sowie Neigung und Richtung jeder PV-Fläche – und nur, wenn du dort auf „Klimadaten abrufen“ klickst. Ohne Haken fragt Sunflow nichts ab.")}</p>
      </section>
      ${this._renderDeviceCatalog()}
      <section class="device compact">
        <div class="device-title">${t("Sprache")}</div>
        <select aria-label=${t("Sprache")} @change=${(e) => this._setLanguage(e.target.value)}>
          ${[["auto", t("Wie Home Assistant")], ["de", "Deutsch"], ["en", "English"]].map(
            ([value, label]) => html`<option value=${value} ?selected=${(display.language ?? "auto") === value}>${label}</option>`,
          )}
        </select>
        <p class="small muted help">${t("Gilt für die Oberfläche und für Meldungen wie Planhinweise und Empfehlungen. Die Seite lädt danach neu.")}</p>
      </section>
      <section class="device compact">
        <div class="device-title">${t("Expertenmodus")}</div>
        <label class="inline">
          <input type="checkbox" .checked=${this._advanced} @change=${(e) => this._setAdvanced(e.target.checked)}> ${t("Experteneinstellungen zeigen")}</label>
        <p class="small muted help">${t("Zeigt in den Einstellungen zusätzlich, was selten gebraucht wird, z. B. je Rolle Entität, Einheit, Faktor und Vorzeichen. Gilt nur für diesen Browser; auch über „Suchen und springen“ umschaltbar.")}</p>
      </section>
      ${this._renderLayout()}
      ${this._renderHelpMode()}
      <section class="device compact">
        <div class="device-title">${t("Farbschema")}</div>
        <select aria-label=${t("Farbschema")} @change=${(e) => setThemeChoice(e.target.value)}>
          ${[["auto", t("Wie Home Assistant")], ["light", t("Hell")], ["dark", t("Dunkel")]].map(
            ([value, label]) => html`<option value=${value} ?selected=${this._theme === value}>${label}</option>`,
          )}
        </select>
        <p class="small muted help">${t("Gilt nur für diesen Browser. „Wie Home Assistant“ folgt dem Thema von Home Assistant, ohne Home Assistant dem Gerät.")}</p>
      </section>
      <sf-scene-settings></sf-scene-settings>
    `;
  }

  /** Where main menu and areas stand: for every browser (configuration) or kept by this one. */
  _renderLayout() {
    const own = ownMenu() !== null;
    const select = (key, label) => html`<label class="field"><span class="field-label">${label}</span>
      <select aria-label=${label} @change=${(e) => this._setMenu({ [key]: e.target.value })}>
        ${this._placesOf(key).map(([place, name]) => html`<option value=${place} ?selected=${this._placeChosen(key) === place}>${name}</option>`)}
      </select></label>`;
    return html`<section class="device compact">
      <div class="device-title">${t("Menü")}</div>
      <div class="fields">${select("menu", t("Hauptmenü"))}${select("submenu", t("Untermenü der Bereiche"))}</div>
      <span class="choices"><label class="inline">
        <input type="checkbox" .checked=${own} @change=${(e) => setOwnMenu(e.target.checked ? { menu: this.menu, submenu: this.submenu } : null)}> ${t("nur in diesem Browser")}</label></span>
      <p class="small muted help">${t("Gilt für Tablet und Computer; auf dem Handy steht das Hauptmenü unten und die Bereiche als Zeile oben. Beide oben: Die Bereiche klappen als Untermenü unter dem Eintrag der Seite auf, stehen als zweite Zeile im Rahmen des Hauptmenüs oder abgetrennt über der Seite. Beide links: Die Bereiche klappen im Hauptmenü unter der Seite auf. Ein Menü links lässt sich mit dem Knopf an seinem Fuß auf Symbole einklappen. Ohne Haken gilt die Wahl in jedem Browser, der keine eigene hat.")}</p>
      <sf-submenu-editor .submenus=${this._submenus} .hidden=${this._hiddenAreas} .lacking=${this._lacking} ?together=${this._devicesTogether} .columns=${this._deviceColumns} @submenus-change=${(e) => this._setDisplayLoaded(e.detail)}></sf-submenu-editor>
    </section>`;
  }

  /** Where explanations show: in the text, behind a "?" at their place or behind a "?" in the column at the right. */
  _renderHelpMode() {
    const mode = shown("help") ? "inline" : shown("column") ? "column" : "hidden";
    const choose = (value) => {
      if (value !== "inline") setShown("column", value === "column");
      setShown("help", value === "inline");
    };
    return html`<section class="device compact">
      <div class="device-title">${t("Erklärtexte")}</div>
      <select aria-label=${t("Erklärtexte")} @change=${(e) => choose(e.target.value)}>
        ${[
          ["inline", t("Im Text zeigen")],
          ["hidden", t("Ausblenden – ein ? zeigt sie an ihrer Stelle")],
          ["column", t("Ausblenden – ein ? zeigt sie in einer Spalte rechts")],
        ].map(([value, label]) => html`<option value=${value} ?selected=${mode === value}>${label}</option>`)}
      </select>
      <p class="small muted help">${t("Gilt nur für diesen Browser; ein- und ausblenden auch mit dem ?-Knopf oben. Erklärungen mit eigenen Knöpfen öffnen sich immer an ihrer Stelle.")}</p>
    </section>`;
  }

  /** Place the menus: in this browser only when it keeps its own, else in the configuration for every browser. */
  async _setMenu(changes) {
    const next = { menu: this.menu, submenu: this.submenu, ...changes };
    if (ownMenu() !== null) {
      setOwnMenu(next);
      return;
    }
    await this._setDisplayLoaded(next);
  }

  async _setDisplayLoaded(changes) {
    // The whole display settings are saved: loaded first when the area was not open
    if (!this._display) {
      try {
        this._display = await api.display();
      } catch (err) {
        this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
        return;
      }
    }
    await this._setDisplay(changes);
  }

  _renderDeviceCatalog() {
    const catalog = this._deviceCatalog;
    if (!catalog) {
      if (catalog === null) {
        this._deviceCatalog = undefined;
        catalogState().then((loaded) => (this._deviceCatalog = loaded)).catch((err) => (this._error = err.message));
      }
      return nothing;
    }
    if (!catalog.enabled) return nothing;
    return html`<section class="device compact">
      <div class="device-title">${t("Gerätedatenbank")}</div>
      <label class="field"><span class="field-label">${t("Adresse")}</span>
        <span class="input-unit"><input type="url" .value=${live(catalog.url)} placeholder=${catalog.default_url || "https://…"}
          @change=${(e) => this._setDeviceCatalog({ url: e.target.value })}></span></label>
      <span class="choices"><label class="inline"><input type="checkbox" .checked=${live(catalog.allowed)} ?disabled=${!catalog.available}
        @change=${(e) => this._setDeviceCatalog({ allowed: e.target.checked })}> ${t("Abfrage erlauben")}</label></span>
      <p class="small muted help">${t("Übernimmt Maße, Leistung und Kapazität von PV-Modulen und Speichern aus Datenblättern: auf der Seite „Grundstück“ und bei „Speicher planen“. Gesendet werden nur der Suchtext, gewählte Filter und ein anonymer Schlüssel dieser Installation. Ohne Haken fragt Sunflow nichts ab.")}</p>
    </section>`;
  }

  /** The hidden switch of the device catalog, which is not ready for everyone: seven quick clicks turn it on or off. */
  _tapHeading() {
    clearTimeout(this._tapTimer);
    this._tapTimer = setTimeout(() => (this._taps = 0), 1000);
    this._taps = (this._taps ?? 0) + 1;
    if (this._taps < 7 || !this._deviceCatalog) return;
    this._taps = 0;
    this._setDeviceCatalog({ enabled: !this._deviceCatalog.enabled });
  }

  async _setDeviceCatalog(changes) {
    try {
      this._deviceCatalog = await changeCatalog(changes);
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
      // Shows the stored values again
      this._deviceCatalog = { ...this._deviceCatalog };
    }
  }

  async _setDisplay(changes) {
    try {
      // The scene and the properties have their own editors and endpoints; a stale copy here must not undo them
      const { scene: _scene, sites: _sites, ...display } = { ...this._display, ...changes };
      this._display = await api.setDisplay(display);
      this._sitePage = this._display.site_page !== false;
      setConfiguredMenu(this._display);
      this._submenus = this._display.submenus ?? {};
      this._hiddenAreas = this._display.hidden_areas ?? {};
      this._devicesTogether = this._display.devices_together === true;
      this._deviceColumns = this._display.device_columns ?? 3;
      return true;
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
      return false;
    }
  }

  async _setLanguage(language) {
    // Texts and formats are fixed when the modules load
    if (await this._setDisplay({ language })) window.location.reload();
  }

  _renderForecastKinds() {
    const settings = this._integrationSettings;
    if (!settings) {
      // Loaded once when the section is first shown; undefined while loading
      if (settings === null) {
        this._integrationSettings = undefined;
        api.integrationSettings().then((loaded) => (this._integrationSettings = loaded)).catch(() => (this._integrationSettings = null));
      }
      return nothing;
    }
    const kinds = [
      ["total", t("Gesamt")],
      ["plant", t("je Wechselrichter")],
      ["plane", t("je Fläche / String")],
    ];
    return html`<div class="field">
      <span class="field-label">${t("PV-Prognosen fürs Energie-Dashboard")}</span>
      <span class="choices">${kinds.map(([kind, label]) => html`<label class="inline">
        <input type="checkbox" .checked=${settings.forecast_kinds.includes(kind)}
          @change=${(e) => this._setForecastKind(kind, e.target.checked)}> ${label}</label>`)}</span>
      <span class="small muted help">${t("Jede gewählte Prognose wird ein eigenes Gerät in Home Assistant. Abgewählte verschwinden dort beim nächsten Abgleich (bis zu 15 Minuten).")}</span>
    </div>`;
  }

  async _setForecastKind(kind, on) {
    const current = this._integrationSettings.forecast_kinds.filter((k) => k !== kind);
    const forecast_kinds = on ? [...current, kind] : current;
    try {
      this._integrationSettings = await api.setIntegrationSettings({ ...this._integrationSettings, forecast_kinds });
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
    }
  }

  /** The read-only MCP server, so an AI assistant can analyse Sunflow's data. */
  _renderMcp() {
    const mcp = this._mcp;
    if (mcp === null) {
      // Loaded once when the area is first shown; undefined while loading
      this._mcp = undefined;
      api.mcpLink().then((loaded) => (this._mcp = loaded)).catch(() => (this._mcp = false));
    }
    // The App's mapped port is on the Home Assistant host; the browser's address may be the external one
    const url = mcp?.port ? `http://${mcp.host ?? location.hostname}:${mcp.port}${mcp.path}` : null;
    const created = mcp?.key_created ? new Date(mcp.key_created).toLocaleString(locale()) : null;
    return html`<section class="device compact">
      <div class="device-title">${t("MCP-Server für KI-Assistenten")}</div>
      <p class="small muted help">${t("Damit kann ein KI-Assistent (z. B. Claude Code) Plan, Verlauf, Aufzeichnung, Steuerungsprotokoll und Konfiguration lesen, um Fragen zu beantworten oder Fehler zu finden. Er steuert nichts und ändert nur, was unter „Darf ändern“ freigegeben ist. Von außen erreichbar erst, wenn in der App unter „Konfiguration → Netzwerk“ ein Port eingetragen ist und ein Schlüssel erzeugt wurde.")}</p>
      ${mcp
        ? html`<div class="fields">
              <label class="field"><span class="field-label">${t("Adresse")}</span>
                <span class="input-unit"><input readonly .value=${url ?? t("kein Port freigegeben")}></span></label>
              <div class="field span2"><span class="field-label">${t("Schlüssel")}</span>
                <span class="input-unit">
                  <input readonly aria-label=${t("Schlüssel")}
                    .value=${mcp.key ?? (created ? t("erzeugt am {time}", { time: created }) : t("keiner – Server geschlossen"))}>
                  <button class="secondary" @click=${() => this._createMcpKey()}>${created ? t("Neu …") : t("Erzeugen")}</button>
                  ${created ? html`<button class="secondary" @click=${() => this._revokeMcpKey()}>${t("Zurückziehen …")}</button>` : nothing}
                </span></div>
            </div>
            <div class="field"><span class="field-label">${t("Darf lesen")}</span>
              <span class="choices">${MCP_AREAS.map(([area, label]) => html`<label class="inline">
                <input type="checkbox" .checked=${mcp.areas.includes(area)} @change=${(e) => this._setMcpArea(area, e.target.checked)}>
                ${label}</label>`)}</span>
              <span class="small muted help">${t("Version und Verbindung sind immer lesbar. Nicht freigegebene Bereiche fehlen in der Werkzeugliste des Assistenten.")}</span></div>
            <div class="field"><span class="field-label">${t("Darf ändern")}</span>
              <span class="choices">${MCP_WRITE_AREAS.map(([area, label]) => html`<label class="inline">
                <input type="checkbox" .checked=${mcp.areas.includes(area)} @change=${(e) => this._setMcpArea(area, e.target.checked)}>
                ${label}</label>`)}</span>
              <span class="small muted help">${t("Geprüft wie eine Änderung im Editor; die vorige Fassung bleibt erhalten. Geräte, Steuerung und Planung kann der Assistent nicht ändern.")}</span></div>
            ${mcp.key
              ? html`<p class="small">${t("Der Schlüssel wird nur jetzt angezeigt. Sunflow speichert ihn nicht, nur eine Prüfsumme.")}</p>
                  <label class="field"><span class="field-label">${t("Einrichten in Claude Code")}</span>
                    <span class="input-unit"><input readonly
                      .value=${`claude mcp add --transport http sunflow ${url ?? t("http://<Adresse>:<Port>/mcp")} --header "Authorization: Bearer ${mcp.key}"`}></span></label>`
              : nothing}`
        : html`<p class="muted">${mcp === false ? t("Nicht verfügbar.") : t("Lade …")}</p>`}
    </section>`;
  }

  async _setMcpArea(area, on) {
    const areas = on ? [...new Set([...this._mcp.areas, area])] : this._mcp.areas.filter((a) => a !== area);
    try {
      this._mcp = { ...this._mcp, ...(await api.setMcpSettings({ areas })) };
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
    }
  }

  async _createMcpKey() {
    if (this._mcp.key_created && !confirm(t("Der bisherige Schlüssel wird sofort ungültig. Neuen erzeugen?"))) return;
    try {
      this._mcp = { ...this._mcp, ...(await api.createMcpKey()) };
    } catch (err) {
      this._error = t("Schlüssel nicht erzeugt: {error}", { error: err.message });
    }
  }

  async _revokeMcpKey() {
    if (!confirm(t("Schlüssel zurückziehen? Der MCP-Server ist danach geschlossen."))) return;
    try {
      this._mcp = { ...this._mcp, ...(await api.revokeMcpKey()), key: undefined };
    } catch (err) {
      this._error = t("Schlüssel nicht zurückgezogen: {error}", { error: err.message });
    }
  }

  async _showLink() {
    try {
      this._link = await api.integrationLink();
    } catch (err) {
      this._error = t("Zugangsdaten nicht verfügbar: {error}", { error: err.message });
    }
  }

  /** Adding a device Sunflow talks to itself (Modbus TCP, HTTP), without an integration. */
  _renderDirectForm() {
    const form = this._direct;
    if (form === null) {
      return html`<section class="device compact">
        <div class="device-title">${t("Ohne Home-Assistant-Integration")}</div>
        <p class="small muted help">${t("Geräte ohne passende Integration liest und steuert Sunflow selbst über das Netzwerk: Wechselrichter wie Victron (GX) und viele Wallboxen über Modbus TCP, EEBUS-Wallboxen über die App „Sunflow EEBUS“.")}</p>
        <div class="actions-row"><button class="secondary" @click=${() => this._openDirect()}>${t("Gerät direkt anbinden …")}</button>
          <button class="link" @click=${() => openCatalog()}>${t("Welche Geräte gehen direkt?")}</button></div>
      </section>`;
    }
    const set = (field, value) => (this._direct = { ...this._direct, [field]: value });
    const profiles = this._directProfiles ?? [];
    const chosen = profiles.find((p) => p.profile === form.profile);
    return html`
      <section class="device">
        <div class="device-title">${t("Gerät direkt anbinden")}</div>
        <div class="fields">
          <label class="field">
            <span class="field-label">${t("Gerät")}</span>
            <sf-picker label=${t("Gerät")} hide-values empty-label=${t("bitte wählen …")} .value=${form.profile ?? ""}
              .options=${directProfileOptions(profiles)}
              @change=${(e) => this._chooseDirectProfile(e.detail.value)}></sf-picker>
          </label>
          <label class="field">
            <span class="field-label">${t("Name")}</span>
            <span class="input-unit"><input placeholder=${chosen?.model ?? t("z. B. Victron")} .value=${form.name}
              @input=${(e) => set("name", e.target.value)}></span>
          </label>
          <label class="field">
            <span class="field-label">${t("Adresse (IP oder Hostname)")}</span>
            <span class="input-unit"><input placeholder="192.168.1.50" .value=${form.host} @input=${(e) => set("host", e.target.value)}></span>
          </label>
          <label class="field">
            <span class="field-label">${t("Port")}</span>
            <span class="input-unit"><input inputmode="numeric" placeholder=${chosen?.port ?? 502} .value=${form.port}
              @input=${(e) => set("port", e.target.value)}></span>
          </label>
          ${chosen?.type === "modbus_tcp"
            ? html`<label class="field">
                <span class="field-label">${t("Modbus-Unit-ID")}</span>
                <span class="input-unit"><input inputmode="numeric" placeholder=${chosen?.unit_id ?? 1} .value=${form.unit_id}
                  @input=${(e) => set("unit_id", e.target.value)}></span>
              </label>`
            : nothing}
        </div>
        ${chosen?.remote === "eebus" ? this._renderEebusPairing(form) : nothing}
        <p class="small muted help">${t("Sunflow liest das Gerät sofort einmal; danach erscheint es unter „Geräte“ mit seinen Live-Werten. Gesteuert wird es erst, wenn du es unter „Sunflow steuert“ freigibst.")}</p>
        <div class="actions">
          <button class="primary" ?disabled=${!form.profile || !form.host.trim() || (chosen?.remote && !form.remote) || this._busy.has("direct")}
            @click=${() => this._addDirect()}>${t("Anbinden")}</button>
          <button class="secondary" @click=${() => (this._direct = null)}>${t("Abbrechen")}</button>
        </div>
      </section>
    `;
  }

  async _openDirect() {
    this._direct = { ...EMPTY_DIRECT };
    if (this._directProfiles === null) {
      try {
        this._directProfiles = await api.directProfiles();
      } catch (err) {
        this._error = t("Profile konnten nicht geladen werden: {error}", { error: err.message });
      }
    }
  }

  /** A profile with a fixed gateway (the Sunflow EEBUS App) brings its address along; an address typed in stays. */
  _chooseDirectProfile(profile) {
    const profiles = this._directProfiles ?? [];
    const chosen = profiles.find((p) => p.profile === profile);
    const previous = profiles.find((p) => p.profile === this._direct.profile);
    const typed = this._direct.host && this._direct.host !== previous?.host ? this._direct.host : "";
    this._direct = { ...this._direct, profile, host: chosen?.host ?? typed, remote: "" };
    this._eebus = null;
    if (chosen?.remote === "eebus") this._loadEebus();
  }

  async _loadEebus() {
    const form = this._direct;
    try {
      this._eebus = await api.eebusStatus(form.host.trim(), form.port);
    } catch (err) {
      this._eebus = { error: err.message };
    }
  }

  /** EEBUS: the App's own SKI (entered at the wallbox) and the wallboxes it found, to pair one. */
  _renderEebusPairing(form) {
    const eebus = this._eebus;
    if (!eebus) return html`<p class="small muted">${t("Suche EEBUS-Geräte …")}</p>`;
    if (eebus.error) {
      return html`<div class="alert warn">⚠ ${t("Die App „Sunflow EEBUS“ ist nicht erreichbar: {error}. Sie muss installiert sein und laufen.", { error: eebus.error })}</div>
        <div><button class="secondary" @click=${() => this._loadEebus()}>${t("Erneut suchen")}</button></div>`;
    }
    if (eebus.token_ok === false) {
      // Only Sunflow may steer the wallbox: the EEBUS App answers nothing without this key
      return html`
        <p class="small muted help">${t("Trag diesen Schlüssel in der Konfiguration der App „Sunflow EEBUS“ unter „token“ ein und starte sie neu:")}</p>
        <p><code>${eebus.token}</code></p>
        <div><button class="secondary" @click=${() => this._loadEebus()}>${t("Erneut suchen")}</button></div>`;
    }
    const setForm = (field, value) => (this._direct = { ...this._direct, [field]: value });
    const options = eebus.services.map((s) => ({
      value: s.ski,
      label: [s.brand, s.model].filter(Boolean).join(" ") || s.name || s.ski,
      detail: [s.ski, s.trusted ? t("vertraut") : null, s.connected ? t("verbunden") : null].filter(Boolean).join(" · "),
    }));
    return html`
      <p class="small muted help">${t("Trag diese SKI von Sunflow in der App der Wallbox ein (bei manchen heißt das „Energiemanager koppeln“), dann wähle die Wallbox:")}</p>
      <p><code>${eebus.ski}</code></p>
      <div class="field wide">
        <span class="field-label">${t("EEBUS-Wallbox")}</span>
        <sf-picker label=${t("EEBUS-Wallbox")} hide-values empty-label=${options.length ? t("bitte wählen …") : t("noch keine gefunden")}
          .value=${form.remote} .options=${options} @change=${(e) => setForm("remote", e.detail.value)}></sf-picker>
      </div>
      <details class="small">
        <summary>${t("Wallbox in einem anderen Netzsegment")}</summary>
        <p class="small muted help">${t("EEBUS findet Geräte per mDNS, das nicht über Netzsegmente (VLANs) reicht. Dann die SKI der Wallbox von Hand und ihre IP eintragen; der Port ist meist 4712. Alternativ im Router mDNS zwischen den Segmenten weiterleiten.")}</p>
        <div class="fields">
          <label class="field">
            <span class="field-label">${t("SKI der Wallbox")}</span>
            <span class="input-unit"><input placeholder="0123 4567 89AB …" .value=${form.remote} @input=${(e) => setForm("remote", e.target.value)}></span>
          </label>
          <label class="field">
            <span class="field-label">${t("IP der Wallbox (optional)")}</span>
            <span class="input-unit"><input placeholder="192.168.20.15" .value=${form.remote_ip} @input=${(e) => setForm("remote_ip", e.target.value)}></span>
          </label>
          <label class="field">
            <span class="field-label">${t("EEBUS-Port der Wallbox")}</span>
            <span class="input-unit"><input inputmode="numeric" placeholder="4712" .value=${form.remote_port} @input=${(e) => setForm("remote_port", e.target.value)}></span>
          </label>
        </div>
      </details>
      <div><button class="secondary" @click=${() => this._loadEebus()}>${t("Erneut suchen")}</button></div>
    `;
  }

  async _addDirect() {
    const form = this._direct;
    const number = (text) => (String(text).trim() === "" ? null : Number(text));
    this._busy = new Set([...this._busy, "direct"]);
    try {
      // The EEBUS App connects to the wallbox only once it trusts it
      if (form.remote) {
        const address = { ip: form.remote_ip.trim() || null, port: number(form.remote_port) };
        await api.eebusTrust(form.remote, form.host.trim(), form.port, address);
      }
      const saved = await api.addDirect({
        profile: form.profile, name: form.name, host: form.host.trim(), port: number(form.port), unit_id: number(form.unit_id),
        remote: form.remote || null,
      });
      this._configDevices = { ...this._configDevices, [saved.ha_device_id]: saved };
      await this._loadDiscovery();
      this._direct = null;
      this._error = null;
    } catch (err) {
      this._error = t("Gerät konnte nicht angebunden werden: {error}", { error: err.message });
    } finally {
      this._busy = this._without(this._busy, "direct");
    }
  }

  _renderIntegration(integration) {
    const selected = this._selected.has(integration.entry_id);
    const matched = integration.devices.filter((d) => d.profile);
    const capabilities = matched.flatMap((d) => d.capabilities ?? []);
    // Devices only adding values to a recognized one (the UART device of a heat pump), wherever they hang
    const all = integration.devices.flatMap((d) => [d, ...(d.components ?? [])]);
    const companions = all.filter((d) => d.companion_of && matched.some((m) => m.profile === d.companion_of));
    let chip;
    if (!integration.supported) chip = html`<span class="chip warn">${t("Nicht unterstützt – Schalter oder Steckdosen unten als eigene Verbraucher hinzufügen")}</span>`;
    else if (matched.length === 0 && integration.optimizers) chip = html`<span class="chip ok">${t("Unterstützt · Optimierer")}</span>`;
    else if (matched.length === 0) chip = html`<span class="chip warn">${t("Kein passendes Profil")}</span>`;
    else if (isControllable(capabilities) || matched.some((d) => d.writes)) chip = html`<span class="chip ok">${t("Unterstützt · steuerbar")}</span>`;
    else chip = html`<span class="chip neutral">${t("Unterstützt · nur lesen")}</span>`;
    return html`
      <button class="card ${selected ? "selected" : ""}" aria-pressed=${selected}
        ?disabled=${!integration.supported || this._busy.has(integration.entry_id)} @click=${() => this._toggle(integration)}>
        <div class="card-head">
          <span class="card-title">${integration.name ?? integration.title}</span>
          <span class="check ${selected ? "on" : ""}" aria-hidden="true">${selected ? "✓" : ""}</span>
        </div>
        ${matched.map(
          (d) => html`<span class="model">
            <strong>${devicePurpose(d.capabilities ?? [])}</strong> · ${[d.manufacturer, d.model].filter(Boolean).join(" ") || d.name}
          </span>`,
        )}
        ${companions.map(
          (d) => html`<span class="model">
            <strong>${t("Zusatzwerte")}</strong> · ${[d.manufacturer, d.model].filter(Boolean).join(" ") || d.name}
          </span>`,
        )}
        ${integration.optimizers
          ? html`<span class="model"><strong>${t("Optimierer")}</strong> · ${tn(integration.optimizers, "{count} Module", { count: integration.optimizers })}</span>`
          : nothing}
        <span class="muted small">${[
          integration.title !== integration.name ? t("Eintrag „{title}“", { title: integration.title }) : null,
          integration.in_energy_dashboard ? t("im Energie-Dashboard") : null,
        ].filter(Boolean).join(" · ")}</span>
        ${chip}
      </button>
    `;
  }

  // The devices area: one page per device, reached from its submenu (_deviceMenu)

  /** Found devices with a profile, in the order of their categories, then by name. */
  get _sortedDevices() {
    const order = Object.fromEntries(CATEGORIES.map(([key], i) => [key, i]));
    return [...this._devices].sort((a, b) =>
      (order[this._categoryOf(a)] ?? 99) - (order[this._categoryOf(b)] ?? 99) || a.name.localeCompare(b.name));
  }

  /** The devices the first setup goes through: those found and not left out. */
  get _chosenDevices() {
    return this._sortedDevices.filter((d) => !this._setupDevices.skipped.has(d.device_id));
  }

  _taken(device) {
    return Boolean(this._configDevices[device.device_id]);
  }

  /** Planning cannot do without these Kenndaten (others, e.g. a learned daily need, may stay empty). */
  _missingFacts(stored) {
    return Boolean(stored) && (this._params[stored.id] ?? []).some(
      (p) => REQUIRED_PARAMS.has(p.name) && (p.effective === null || p.effective === undefined),
    );
  }

  /** Done in the first setup: taken over and nothing it needs missing. */
  _deviceDone(device) {
    const stored = this._configDevices[device.device_id];
    return Boolean(stored) && !this._dirty.has(device.device_id) && !this._missingFacts(stored);
  }

  /** The page open within "Geräte": the one chosen, else where the first setup goes on, else all devices. */
  get _deviceItem() {
    if (this._deviceChoice !== null && this._deviceChoice !== undefined) return this._deviceChoice;
    if (this._setupCompleted) return "";
    if (!this._setupDevices.chosen) return "choose";
    // Where to go on is known once the devices are found
    if (!this._integrations) return "loading";
    return this._chosenDevices.find((d) => !this._deviceDone(d))?.device_id ?? "missing";
  }

  /** Open a page within "Geräte"; the edits of the one left are kept. */
  async _openDeviceItem(item) {
    if (!(await this._savePending())) return;
    this._deviceChoice = item;
    window.scrollTo({ top: 0 });
    this._refreshPreviews();
  }

  _chooseDevices(chosen, skipped = this._setupDevices.skipped) {
    this._setupDevices = { chosen, skipped };
    writeSetupDevices(this._setupDevices);
  }

  _skipDevice(device, skip) {
    const skipped = new Set(this._setupDevices.skipped);
    if (skip) skipped.add(device.device_id);
    else skipped.delete(device.device_id);
    this._chooseDevices(this._setupDevices.chosen, skipped);
  }

  /** The pages within "Geräte" for the submenu: {key, label, done, group}. */
  _deviceMenu() {
    if (!this._setupCompleted) {
      return [
        { key: "choose", label: t("Auswahl"), done: this._setupDevices.chosen },
        ...(this._setupDevices.chosen
          ? this._chosenDevices.map((d) => ({ key: d.device_id, label: d.name, done: this._deviceDone(d) }))
          : []),
        { key: "missing", label: t("Fehlt etwas?") },
      ];
    }
    const taken = this._sortedDevices.filter((d) => this._taken(d));
    const found = this._devices.filter((d) => !this._taken(d));
    // Many devices: under the names of their categories
    const grouped = taken.length > DEVICE_MENU_GROUP_FROM;
    const labels = Object.fromEntries(CATEGORIES);
    const items = [{ key: "", label: t("Übersicht") }];
    let group = null;
    for (const device of taken) {
      const category = this._categoryOf(device);
      if (grouped && category !== group) {
        group = category;
        items.push({ group: labels[category] ?? t("Weitere") });
      }
      items.push({ key: device.device_id, label: device.name });
    }
    if (found.length) items.push({ key: "new", label: t("Neu gefunden ({count})", { count: found.length }) });
    return items;
  }

  _renderDevices() {
    const item = this._deviceItem;
    if (item === "loading") return html`<h1>${t("Geräte")}</h1><p class="muted">${t("Lade …")}</p>`;
    if (item === "choose") return this._renderDeviceChoice();
    if (item === "missing") return this._renderDevicesMissing();
    if (item === "new") return this._renderDevicesFound();
    const device = item ? this._devices.find((d) => d.device_id === item) : null;
    if (device) return this._renderDevicePage(device);
    if (item && this._integrations) return html`<h1>${t("Geräte")}</h1><p class="muted">${t("Dieses Gerät meldet Home Assistant nicht (mehr).")}</p>
      <button class="link" @click=${() => this._openDeviceItem("")}>${t("Alle Geräte")}</button>`;
    return this._renderDeviceOverview();
  }

  /** State of a device in a word: for the lists and the submenu. */
  _deviceChip(device) {
    const stored = this._configDevices[device.device_id];
    if (stored?.disabled) return html`<span class="chip neutral">${t("deaktiviert")}</span>`;
    if (!stored || this._dirty.has(device.device_id)) return html`<span class="chip warn">${t("noch nicht übernommen")}</span>`;
    if (this._missingFacts(stored)) return html`<span class="chip warn">${t("Angabe fehlt")}</span>`;
    return html`<span class="chip ok">✓ ${t("übernommen")}</span>`;
  }

  /** One line per device, a click opens its page. */
  _renderDeviceRows(devices) {
    const labels = Object.fromEntries(CATEGORIES);
    return html`<div class="device-rows">${devices.map((d) => {
      const preview = this._previews[d.device_id];
      return html`<button class="device-row" @click=${() => this._openDeviceItem(d.device_id)}>
        <span class="row-main"><strong>${d.name}</strong>
          <span class="small muted">${labels[this._categoryOf(d)] ?? ""} · ${t("über {integration}", { integration: d.integration })}</span>
          ${preview?.roles ? html`<span class="small">${summaryValues(preview)}</span>` : nothing}</span>
        ${this._deviceChip(d)}
        <span class="row-go" aria-hidden="true">›</span>
      </button>`;
    })}</div>`;
  }

  /** All devices: one line each, then what is no single device (meters and consumers by hand, optimizers, leftovers). */
  _renderDeviceOverview() {
    const taken = this._sortedDevices.filter((d) => this._taken(d));
    const found = this._sortedDevices.filter((d) => !this._taken(d));
    const optimizerSources = (this._integrations ?? []).filter((i) => this._selected.has(i.entry_id) && i.optimizers);
    return html`
      <div class="heading">
        <h1>${t("Geräte")}</h1>
        <p class="muted help">${t("Ein Klick auf ein Gerät öffnet seine Seite: Live-Werte, Zuordnung der Entitäten und Kenndaten.")}
          <button class="link" @click=${() => openCatalog()}>${t("Unterstützte Geräte")}</button></p>
      </div>
      ${this._devices.length === 0 ? html`<p class="muted">${t("Keine Geräte mit passendem Profil ausgewählt.")}</p>` : nothing}
      ${taken.length ? html`<h2 class="category">${t("Übernommen")}</h2>${this._renderDeviceRows(taken)}` : nothing}
      ${found.length ? html`<h2 class="category">${t("Neu gefunden")}</h2>${this._renderDeviceRows(found)}` : nothing}
      ${optimizerSources.length ? html`<h2 class="category">${t("Optimierer")}</h2>${optimizerSources.map((i) => this._renderOptimizerSource(i))}` : nothing}
      <h2 class="category">${tc("group", "Zähler")}</h2>
      ${this._renderGridMeters()}
      <h2 class="category">${tc("group", "Verbraucher")}</h2>
      ${this._renderManualDevices()}
      ${this._renderOrphans(this._devices)}
    `;
  }

  /** Found by Sunflow, not taken over yet. */
  _renderDevicesFound() {
    const found = this._sortedDevices.filter((d) => !this._taken(d));
    return html`
      <div class="heading">
        <h1>${t("Neu gefunden")}</h1>
        <p class="muted help">${t("Geräte, für die Sunflow ein Profil hat, die aber noch nicht übernommen sind. Auf seiner Seite prüfst du die Live-Werte und übernimmst es.")}</p>
      </div>
      ${found.length ? this._renderDeviceRows(found) : html`<p class="muted">${t("Nichts Neues gefunden.")}</p>`}
    `;
  }

  /** One device on a page of its own: the card, during the first setup with where it stands. */
  _renderDevicePage(device) {
    const first = !this._setupCompleted;
    const chosen = this._chosenDevices;
    const at = chosen.findIndex((d) => d.device_id === device.device_id);
    const batteries = (device.capabilities ?? []).includes("battery") && this._taken(device);
    return html`
      <div class="heading">
        ${first
          ? html`<div class="small muted">${at >= 0 ? t("Gerät {n} von {count}", { n: at + 1, count: chosen.length }) : t("Gerät")}</div>
              <h1>${device.name}</h1>
              <p class="muted help">${t("Passen die Live-Werte zu dem, was deine Anlage gerade tut? Dann „Übernehmen und weiter“. Fehlt etwas, zeigt die Karte es an; „Entitäten zuordnen“ ändert, welche Werte Sunflow nimmt.")}</p>`
          : html`<button class="link back" @click=${() => this._openDeviceItem("")}>‹ ${t("Alle Geräte")}</button><h1>${device.name}</h1>`}
      </div>
      ${this._renderDevice(device, true)}
      ${batteries ? html`<sf-batteries></sf-batteries>` : nothing}
    `;
  }

  /** First setup, devices: which of the found ones Sunflow shall know. */
  _renderDeviceChoice() {
    const devices = this._sortedDevices;
    const labels = Object.fromEntries(CATEGORIES);
    return html`
      <div class="heading">
        <h1>${t("Welche Geräte soll Sunflow kennen?")}</h1>
        <p class="muted help">${t("Gefunden in den gewählten Integrationen. Danach prüfst du jedes gewählte Gerät einzeln. Lass weg, was Sunflow nicht braucht; aufnehmen lässt es sich jederzeit später.")}
          <button class="link" @click=${() => openCatalog()}>${t("Unterstützte Geräte")}</button></p>
      </div>
      ${this._discoveryError ? html`<div class="alert error">${this._discoveryError}</div>` : nothing}
      ${devices.length
        ? html`<div class="device-rows">${devices.map((d) => {
            const preview = this._previews[d.device_id];
            const taken = this._taken(d);
            return html`<label class="device-row choose">
              <input type="checkbox" .checked=${taken || !this._setupDevices.skipped.has(d.device_id)} ?disabled=${taken}
                title=${taken ? t("Schon übernommen; entfernen lässt es sich auf seiner Seite.") : ""}
                @change=${(e) => this._skipDevice(d, !e.target.checked)}>
              <span class="row-main"><strong>${d.name}</strong>
                <span class="small muted">${labels[this._categoryOf(d)] ?? ""} · ${[d.manufacturer, d.model].filter(Boolean).join(" ")}</span>
                ${preview?.roles ? html`<span class="small">${summaryValues(preview)}</span>` : nothing}</span>
              ${taken ? html`<span class="chip ok">✓ ${t("übernommen")}</span>` : nothing}
            </label>`;
          })}</div>`
        : html`<p class="muted">${t("Keine Geräte mit passendem Profil gefunden. Zurück zu den Integrationen, oder unter „Fehlt etwas?“ Zähler und Verbraucher von Hand anlegen.")}</p>`}
    `;
  }

  /** First setup, devices: meters and consumers no integration brings, added by hand (mostly nothing to do). */
  _renderDevicesMissing() {
    const optimizerSources = (this._integrations ?? []).filter((i) => this._selected.has(i.entry_id) && i.optimizers);
    return html`
      <div class="heading">
        <h1>${t("Fehlt etwas?")}</h1>
        <p class="muted help">${t("Meist ist hier nichts zu tun. Einen Zähler oder Verbraucher, den keine Integration mit Profil liefert (z. B. Tibber Pulse, Shelly), legst du hier von Hand an.")}</p>
      </div>
      ${optimizerSources.length ? html`<h2 class="category">${t("Optimierer")}</h2>${optimizerSources.map((i) => this._renderOptimizerSource(i))}` : nothing}
      <h2 class="category">${tc("group", "Zähler")}</h2>
      ${this._renderGridMeters()}
      <h2 class="category">${tc("group", "Verbraucher")}</h2>
      ${this._renderManualDevices()}
    `;
  }

  /** First setup, devices: back and on through choice, devices and "missing", then to the next step. */
  _renderDevicesFooter() {
    const item = this._deviceItem;
    const chosen = this._chosenDevices;
    const at = chosen.findIndex((d) => d.device_id === item);
    const order = ["choose", ...(this._setupDevices.chosen ? chosen.map((d) => d.device_id) : []), "missing"];
    const index = order.indexOf(item);
    const back = index > 0 ? () => this._openDeviceItem(order[index - 1]) : () => this._goTo(this._firstStep(-1));
    const next = async () => {
      if (item === "missing") return this._goTo(this._firstStep(1));
      if (item === "choose") this._chooseDevices(true);
      const following = item === "choose" ? chosen[0]?.device_id ?? "missing" : order[index + 1] ?? "missing";
      return this._openDeviceItem(following);
    };
    if (at < 0) {
      return html`<div class="footer">
        <button class="secondary" @click=${back}>${t("Zurück")}</button>
        <span class="spacer"></span>
        <button class="primary" ?disabled=${item === "choose" && !this._integrations} @click=${next}>${t("Weiter")}</button>
      </div>`;
    }
    const device = chosen[at];
    const preview = this._previews[device.device_id];
    const done = this._deviceDone(device);
    return html`<div class="footer">
      <button class="secondary" @click=${back}>${t("Zurück")}</button>
      <span class="spacer"></span>
      ${this._taken(device) ? nothing : html`<button class="secondary" @click=${async () => { this._skipDevice(device, true); await this._openDeviceItem(order[index + 1] ?? "missing"); }}>${t("Überspringen")}</button>`}
      ${done
        ? html`<button class="primary" @click=${next}>${t("Weiter")}</button>`
        : html`<button class="primary" ?disabled=${this._busy.has(device.device_id) || !preview?.complete} @click=${() => this._takeAndGoOn(device, next)}>
            ${t("Übernehmen und weiter")}</button>`}
    </div>`;
  }

  /** First setup: take the device over (with its edits), then on to the next unless a Kenndatum is still missing. */
  async _takeAndGoOn(device, next) {
    if (!this._taken(device) || this._dirty.has(device.device_id)) await this._accept(device);
    if (this._error) return;
    await this._savePending();
    await this._loadParameters();
    if (this._missingFacts(this._configDevices[device.device_id])) {
      this._error = t("Für {name} fehlt noch eine Angabe in den Kenndaten (z. B. die Kapazität).", { name: device.name });
      return;
    }
    await next();
  }

  /** Devices taken over that the list above does not show (gone from Home Assistant, integration unsupported): only removing is left. */
  _renderOrphans(devices) {
    if (!this._integrations || this._discoveryError) return nothing;
    const shown = new Set(devices.map((d) => d.device_id));
    // Own consumers, grid meters and heat pumps have their own places
    const orphans = Object.values(this._configDevices).filter((d) => !d.profile.startsWith(MANUAL_PREFIX) && !shown.has(d.ha_device_id));
    if (!orphans.length) return nothing;
    return html`
      <h2 class="category">${t("Weitere übernommene Geräte")}</h2>
      <section class="device">
        <p class="small muted help">${t("Diese Geräte sind in Sunflow übernommen, Home Assistant meldet sie aber nicht mehr mit passendem Profil, oder ihre Integration ist nicht ausgewählt. Planung und Steuerung finden sie nicht; entferne sie, wenn sie nicht zurückkommen.")}</p>
        <ul class="summary-list">${orphans.map((d) => html`<li class="manual-item">
          <div><strong>${d.name}</strong><div class="small muted">${t("Profil {profile}", { profile: d.profile })}${d.disabled ? ` · ${t("deaktiviert")}` : ""}</div></div>
          <span class="item-actions">
            <button class="secondary danger" ?disabled=${this._busy.has(d.id)} @click=${() => this._removeDevice(d)}>${t("Entfernen")}</button>
          </span>
        </li>`)}</ul>
      </section>
    `;
  }

  /** Grid and house load meters from any sensors: added, changed and removed on their own cards. */
  _renderGridMeters() {
    return html`${this._renderMeters("grid")}${this._renderMeters("load")}`;
  }

  _renderMeters(kind) {
    const meters = Object.values(this._configDevices).filter((d) => d.profile === `generic/${kind}_meter`);
    const changed = ({ detail }) => {
      const devices = { ...this._configDevices };
      if (detail.removed) delete devices[detail.removed.ha_device_id];
      else devices[detail.device.ha_device_id] = detail.device;
      this._configDevices = devices;
      this._loadCategories();
      this._loadMeasurements();
    };
    return html`<sf-grid-meters kind=${kind} .devices=${meters} @changed=${changed}></sf-grid-meters>`;
  }

  /** The optimizers of a chosen integration: taken over as a whole, placed under "Optimierer". */
  _renderOptimizerSource(integration) {
    const used = integration.optimizers_used;
    return html`<section class="device compact">
      <div class="device-title">${t("Optimierer")} · ${integration.name ?? integration.title}</div>
      <span class="small muted">${tn(integration.optimizers, "{count} Module", { count: integration.optimizers })}${integration.title !== integration.name ? ` · ${t("Eintrag „{title}“", { title: integration.title })}` : ""}</span>
      <label class="inline">
        <input type="checkbox" .checked=${used} ?disabled=${this._busy.has(integration.entry_id)}
          @change=${(e) => this._useOptimizers(integration, e.target.checked)}>
        ${t("von Sunflow nutzen")}
      </label>
      <p class="small muted help">${used
        ? t("Strings und Anordnung auf dem Dach legst du unter „Optimierer“ fest; die Werte zeigt die Live-Ansicht je Modul.")
        : t("Nicht genutzt: Sunflow zeigt die Module weder auf dem Dach noch in der Live-Ansicht. Zugeordnete Plätze bleiben gespeichert.")}</p>
    </section>`;
  }

  async _useOptimizers(integration, used) {
    this._busy = new Set([...this._busy, integration.entry_id]);
    try {
      await api.useOptimizers(integration.entry_id, used);
      this._integrations = this._integrations.map((i) => (i.entry_id === integration.entry_id ? { ...i, optimizers_used: used } : i));
    } catch (err) {
      this._error = t("Optimierer nicht gespeichert: {error}", { error: err.message });
    } finally {
      this._busy = this._without(this._busy, integration.entry_id);
    }
  }

  _renderManualDevices() {
    // Grid meters have their own settings area
    const manual = Object.values(this._configDevices).filter(
      (d) => d.profile.startsWith(MANUAL_PREFIX) && !["generic/grid_meter", "generic/load_meter"].includes(d.profile),
    );
    const form = this._manual;
    const set = (field, value) => (this._manual = { ...this._manual, [field]: value });
    const candidates = this._candidates;
    // An entity chosen for the consumer suggests its name
    const setEntity = (field, value, list) =>
      (this._manual = withSuggestedName({ ...this._manual, [field]: value }, (list ?? []).find((c) => c.entity_id === value)));
    const entity = (list, detail) => (list ?? []).map((c) => ({ value: c.entity_id, label: c.name, detail: detail(c) }));
    const unitDetail = (c) => `${c.state ?? "–"} ${c.unit ?? ""}`;
    const measureOnly = form.type === "meter";
    // What the consumer cannot be saved without; named next to the button, which stays locked until then
    const needed = [
      [t("Name"), form.name.trim()],
      ...({
        switch: [[t("Schalter"), form.switch_entity]],
        relays: [[t("mindestens ein Relais"), form.relays.some(Boolean)], [t("Leistung je Relais"), form.relay_power.trim()]],
        stepped: [[t("Leistungsstufe (Auswahl)"), form.level_entity]],
        level_number: [
          [t("Leistungsstufe (Zahl)"), form.level_entity],
          [t("Anzahl der Leistungsstufen"), Object.keys(form.steps).length > 1],
          [t("Leistung je Stufe"), Object.values(form.steps).every((w) => w !== null)],
        ],
        setpoint: [
          [t("Leistung (Zahl)"), form.level_entity],
          [t("Leistung"), form.max_power.trim()],
          [t("Wert bei voller Leistung"), form.setpoint_full.trim()],
        ],
        current: [[t("Ziel-Stromstärke (Zahl)"), form.current_entity]],
        meter: [[t("Leistungsmessung"), form.power_entity]],
      }[form.type] ?? []),
      ...(form.kind === "heater" && !measureOnly ? [[t("Temperatur im Speicher"), form.temperature_entity], [t("Speichervolumen"), form.tank_l.trim()]] : []),
    ];
    const missing = needed.filter(([, value]) => !value).map(([label]) => label);
    const selected = [...(candidates?.selects ?? []), ...(candidates?.numbers ?? [])].find((c) => c.entity_id === form.level_entity);
    return html`
      <section class="device">
        <div class="device-title">${t("Eigene Verbraucher")}</div>
        <p class="small muted help">${t("Geräte, die Sunflow nicht automatisch erkennt: ein- und ausschaltbar (Shelly, Steckdose), in Leistungsstufen (z. B. ESPHome-Heizstab mit Auswahl) oder mit Ziel-Stromstärke – jeweils mit oder ohne Leistungs- und Verbrauchsmessung. Ein Heizstab im Speicher wird als „Wärme“ mit Temperatur geplant. Nicht steuerbare Geräte mit eigener Leistungsmessung (Herd, Waschmaschine …) lassen sich zum Lernen „nur messen“.")}</p>
        ${manual.length
          ? html`<ul class="summary-list">${manual.map(
              (d) => html`<li class="manual-item"><div><strong>${d.name}</strong>
                <div class="small muted">${MANUAL_TYPES[d.profile.slice(MANUAL_PREFIX.length)] ?? ""}${d.kind === "heater" ? ` · ${t("Wärme")}` : ""}
                  · ${Object.values(d.role_overrides).map((o) => o.entity_id).filter(Boolean).join(", ")}</div>
                ${this._usages?.[d.id]
                  ? html`<div class="small">${t("gemessen: {energy} pro Tag", { energy: formatValue(this._usages[d.id].daily_wh, "Wh") })}${this._usages[d.id].running_w
                      ? html` · ${t("läuft mit {power}", { power: formatValue(this._usages[d.id].running_w, "W") })}`
                      : nothing}</div>`
                  : nothing}</div>
                <span class="item-actions">
                  <button class="secondary" ?disabled=${this._manualEditId === d.id} @click=${() => this._editManual(d)}>${t("Bearbeiten")}</button>
                  <button class="secondary danger" @click=${() => this._removeDevice(d)}>${t("Entfernen")}</button>
                </span>
                ${d.profile === "generic/meter"
                  ? html`<div class="field"><label class="inline wrap">
                      <input type="checkbox" .checked=${Boolean(d.start_hint)} @change=${(e) => this._setStartHint(d, e.target.checked)}>
                      ${t("Günstigste Startzeit anzeigen")}
                    </label>
                    <span class="small muted help">${t("Für Geräte, die du selbst startest (Waschmaschine, Trockner, Spülmaschine): Die Planung zeigt, wann ein typischer Lauf am wenigsten kostet.")}</span></div>
                    ${this._renderStartEntity(d)}`
                  : d.kind === "heater" || d.disabled ? nothing : this._renderCharger(d)}</li>`,
            )}</ul>`
          : nothing}
        ${candidates === null
          ? html`<button class="secondary" @click=${() => this._loadCandidates()}>${t("Verbraucher hinzufügen …")}</button>`
          : html`
              ${this._manualEditId
                ? html`<div class="field-label">${t("„{name}“ bearbeiten", { name: Object.values(this._configDevices).find((d) => d.id === this._manualEditId)?.name ?? "" })}</div>`
                : nothing}
              <div class="fields">
                <label class="field">
                  <span class="field-label">${t("Name")}</span>
                  <span class="input-unit"><input placeholder=${t("z. B. E-Bike")} .value=${form.name} @input=${(e) => set("name", e.target.value)}></span>
                </label>
                <label class="field">
                  <span class="field-label">${t("Gesteuert über")}</span>
                  <select @change=${(e) => (this._manual = { ...this._manual, type: e.target.value, level_entity: "", steps: {}, level_count: "" })}>
                    ${Object.entries(MANUAL_TYPES).map(([value, label]) => html`<option value=${value} ?selected=${form.type === value}>${label}</option>`)}
                  </select>
                </label>
                ${measureOnly
                  ? html`<p class="small muted field help">${t("Sunflow schaltet das Gerät nie. Es lernt aus der Leistungsmessung, wann und wie viel es läuft (Analyse → Lernen).")}</p>`
                  : html`<label class="field">
                      <span class="field-label">${t("Art")}</span>
                      <select @change=${(e) => set("kind", e.target.value)}>
                        <option value="load" ?selected=${form.kind === "load"}>${t("Verbraucher (Energie pro Tag)")}</option>
                        <option value="heater" ?selected=${form.kind === "heater"}>${t("Wärme (Speicher mit Temperatur)")}</option>
                      </select>
                    </label>`}
                ${form.type === "switch" || form.type === "current"
                  ? html`<div class="field">
                      <span class="field-label">${form.type === "current" ? t("Schalter (optional)") : t("Schalter")}</span>
                      <sf-picker label=${t("Schalter")} empty-label=${form.type === "current" ? t("keiner") : nothing} placeholder=${t("Name oder Entität suchen …")}
                        .value=${form.switch_entity} .options=${entity(candidates.switches, (c) => c.state)}
                        @change=${(e) => setEntity("switch_entity", e.detail.value, candidates?.switches)}></sf-picker>
                    </div>`
                  : nothing}
                ${form.type === "relays"
                  ? html`${PHASE_NAMES.map((phase, i) => html`<div class="field">
                      <span class="field-label">${t("Relais {phase}", { phase })}</span>
                      <sf-picker label=${t("Relais {phase}", { phase })} empty-label=${t("keins")} placeholder=${t("Name oder Entität suchen …")}
                        .value=${form.relays[i]} .options=${entity(candidates.switches, (c) => c.state)}
                        @change=${(e) => {
                          const relays = [...this._manual.relays];
                          relays[i] = e.detail.value;
                          this._manual = withSuggestedName({ ...this._manual, relays }, (candidates.switches ?? []).find((c) => c.entity_id === e.detail.value));
                        }}></sf-picker>
                    </div>`)}
                    <label class="field">
                      <span class="field-label">${t("Leistung je Relais")}</span>
                      <span class="input-unit"><input inputmode="decimal" placeholder=${t("z. B. {example}", { example: 2000 })} .value=${form.relay_power}
                        @input=${(e) => set("relay_power", e.target.value)}><span class="muted">W</span></span>
                      <span class="small muted help">${t("Sunflow schaltet so viele Relais ein, wie in die geplante Leistung passen, und wechselt täglich, welches zuerst kommt.")}</span>
                    </label>`
                  : nothing}
                ${form.type === "stepped"
                  ? html`<div class="field">
                      <span class="field-label">${t("Leistungsstufe (Auswahl)")}</span>
                      <sf-picker label=${t("Leistungsstufe")} placeholder=${t("z. B. Heizstab Heizleistung …")}
                        .value=${form.level_entity} .options=${entity(candidates.selects, (c) => c.state)}
                        @change=${(e) => this._setStepEntity(e.detail.value)}></sf-picker>
                    </div>`
                  : nothing}
                ${form.type === "level_number" || form.type === "setpoint"
                  ? html`<div class="field">
                      <span class="field-label">${form.type === "setpoint" ? t("Leistung (Zahl)") : t("Leistungsstufe (Zahl)")}</span>
                      <sf-picker label=${t("Leistungsstufe")} placeholder=${t("number-Entität …")}
                        .value=${form.level_entity} .options=${entity(candidates.numbers, unitDetail)}
                        @change=${(e) => this._setLevelNumber(e.detail.value)}></sf-picker>
                    </div>`
                  : nothing}
                ${form.type === "level_number"
                  ? html`<label class="field">
                      <span class="field-label">${t("Anzahl der Leistungsstufen")}</span>
                      <span class="input-unit"><input inputmode="numeric" placeholder=${t("z. B. {example}", { example: 3 })} .value=${form.level_count}
                        @input=${(e) => this._setLevelCount(e.target.value)}></span>
                      <span class="small muted help">${t("Ohne „aus“: bei 0 = aus, 1, 2, 3 sind es 3 Stufen.")}</span>
                    </label>`
                  : nothing}
                ${form.type === "setpoint"
                  ? html`<label class="field">
                      <span class="field-label">${t("Wert bei voller Leistung")}</span>
                      <span class="input-unit"><input inputmode="decimal" placeholder=${t("z. B. {example}", { example: 100 })} .value=${form.setpoint_full}
                        @input=${(e) => set("setpoint_full", e.target.value)}><span class="muted">${selected?.unit ?? ""}</span></span>
                      <span class="small muted help">${t("Sunflow rechnet die geplante Leistung linear um: 0 W ist 0, die volle Leistung dieser Wert (z. B. 100 bei Prozent, 3000 bei Watt).")}</span>
                    </label>
                    <label class="field">
                      <span class="field-label">${t("Kleinste Leistung")}</span>
                      <span class="input-unit"><input inputmode="decimal" placeholder="100" .value=${form.min_power}
                        @input=${(e) => set("min_power", e.target.value)}><span class="muted">W</span></span>
                      <span class="small muted help">${t("Darunter schaltet Sunflow das Gerät aus, statt es mit sehr wenig Leistung laufen zu lassen.")}</span>
                    </label>`
                  : nothing}
                ${form.type === "current"
                  ? html`<div class="field">
                      <span class="field-label">${t("Ziel-Stromstärke (Zahl)")}</span>
                      <sf-picker label=${t("Stromstärke")} placeholder=${t("number-Entität in A …")}
                        .value=${form.current_entity} .options=${entity(candidates.numbers, unitDetail)}
                        @change=${(e) => setEntity("current_entity", e.detail.value, candidates?.numbers)}></sf-picker>
                    </div>`
                  : nothing}
                <div class="field">
                  <span class="field-label">${measureOnly ? t("Leistungsmessung") : t("Leistungsmessung (optional)")}</span>
                  <sf-picker label=${t("Leistungsmessung")} empty-label=${measureOnly ? nothing : t("keine")} placeholder=${t("Name oder Entität suchen …")}
                    .value=${form.power_entity} .options=${entity(candidates.power, unitDetail)}
                    @change=${(e) => setEntity("power_entity", e.detail.value, candidates?.power)}></sf-picker>
                </div>
                <div class="field">
                  <span class="field-label">${t("Verbrauchsmessung (optional)")}</span>
                  <sf-picker label=${t("Verbrauchsmessung")} empty-label=${t("keine")} placeholder=${t("Energiezähler (kWh) …")}
                    .value=${form.energy_entity} .options=${entity(candidates.energy, unitDetail)}
                    @change=${(e) => setEntity("energy_entity", e.detail.value, candidates?.energy)}></sf-picker>
                </div>
                ${!["stepped", "level_number", "relays"].includes(form.type) && !measureOnly
                  ? html`<label class="field">
                      <span class="field-label">${t("Leistung")}</span>
                      <span class="input-unit"><input inputmode="decimal" placeholder="500" .value=${form.max_power}
                        @input=${(e) => set("max_power", e.target.value)}><span class="muted">W</span></span>
                    </label>`
                  : nothing}
                ${measureOnly
                  ? nothing
                  : form.kind === "heater"
                  ? html`
                      <div class="field">
                        <span class="field-label">${t("Temperatur im Speicher")}</span>
                        <sf-picker label=${t("Temperatur")} placeholder=${t("z. B. Speicher Temperatur oben …")}
                          .value=${form.temperature_entity} .options=${entity(candidates.temperature, unitDetail)}
                          @change=${(e) => set("temperature_entity", e.detail.value)}></sf-picker>
                      </div>
                      <label class="field">
                        <span class="field-label">${t("Speichervolumen")}</span>
                        <span class="input-unit"><input inputmode="decimal" placeholder=${t("z. B. {example}", { example: 300 })} .value=${form.tank_l}
                          @input=${(e) => set("tank_l", e.target.value)}><span class="muted">l</span></span>
                      </label>`
                  : html`<label class="field">
                      <span class="field-label">${t("Energiebedarf pro Tag")}</span>
                      <span class="input-unit"><input inputmode="decimal" placeholder=${t("z. B. 0,5")} .value=${form.daily_energy}
                        @input=${(e) => set("daily_energy", e.target.value)}><span class="muted">kWh</span></span>
                    </label>`}
              </div>
              ${(form.type === "stepped" || form.type === "level_number") && Object.keys(form.steps).length
                ? html`<div class="field">
                    <span class="field-label">${selected ? t("Leistung je Stufe ({name})", { name: selected.name }) : t("Leistung je Stufe")}</span>
                    <div class="steps">
                      ${Object.entries(form.steps).map(([option, watts]) => html`<label class="step-power">
                        <span>${form.type === "level_number" && option === "0" ? t("0 (aus)") : option}</span>
                        <span class="input-unit"><input inputmode="decimal" .value=${toDisplay(watts, "W")}
                          ?disabled=${form.type === "level_number" && option === "0"}
                          @input=${(e) => set("steps", { ...form.steps, [option]: fromDisplay(e.target.value, "W") })}><span class="muted">W</span></span>
                      </label>`)}
                    </div>
                    <span class="small muted help">${form.type === "level_number"
                      ? t("Trag die Leistung je Stufe ein. Sunflow schreibt die größte Stufe, die in die geplante Leistung passt, und 0 zum Ausschalten.")
                      : t("Aus den Namen der Optionen gelesen; 0 W ist „aus“. Sunflow wählt die größte Stufe, die in die geplante Leistung passt.")}</span>
                  </div>`
                : nothing}
              <div class="actions">
                <button class="ok" ?disabled=${missing.length > 0} @click=${() => this._addManual()}>
                  ${this._manualEditId ? t("Speichern") : t("Hinzufügen")}
                </button>
                <button class="secondary" @click=${() => this._closeManualForm()}>${t("Abbrechen")}</button>
              </div>
              ${missing.length ? html`<p class="small warn-text" role="status">${t("Noch nötig: {fields}", { fields: missing.join(", ") })}</p>` : nothing}
              ${this._manualError ? html`<div class="alert error" role="alert">${this._manualError}</div>` : nothing}
            `}
      </section>
    `;
  }

  /** A number as power level or power: its maximum suggests the number of levels or the value at full power. */
  _setLevelNumber(entityId) {
    const number = (this._candidates?.numbers ?? []).find((c) => c.entity_id === entityId);
    const max = Number(number?.max);
    const count = this._manual.level_count || (Number.isInteger(max) && max > 0 && max <= MAX_LEVELS ? String(max) : "");
    this._manual = withSuggestedName({
      ...this._manual,
      level_entity: entityId,
      level_count: count,
      steps: numberLevels(Number(count) || 0, this._manual.steps),
      setpoint_full: this._manual.setpoint_full || (max > 0 ? String(max) : ""),
    }, number);
  }

  _setLevelCount(text) {
    const count = Number(text);
    const valid = Number.isInteger(count) && count > 0 && count <= MAX_LEVELS;
    this._manual = { ...this._manual, level_count: text, steps: numberLevels(valid ? count : 0, this._manual.steps) };
  }

  /** A select chosen for the power steps: its options with the watts read from their names. */
  _setStepEntity(entityId) {
    const options = (this._candidates?.selects ?? []).find((c) => c.entity_id === entityId)?.options ?? [];
    const steps = {};
    for (const option of options) {
      const match = option.match(/(\d+(?:[.,]\d+)?)\s*(kw|w)\b/i);
      if (["off", "aus", "0", "none", "stop"].includes(option.trim().toLowerCase())) steps[option] = 0;
      else if (match) steps[option] = Number(match[1].replace(",", ".")) * (match[2].toLowerCase() === "kw" ? 1000 : 1);
    }
    const chosen = (this._candidates?.selects ?? []).find((c) => c.entity_id === entityId);
    this._manual = withSuggestedName({ ...this._manual, level_entity: entityId, steps }, chosen);
  }

  async _loadCandidates() {
    try {
      this._candidates = await api.candidates();
    } catch (err) {
      this._error = t("Entitäten konnten nicht geladen werden: {error}", { error: err.message });
    }
  }

  async _editManual(device) {
    if (this._candidates === null) await this._loadCandidates();
    const role = (name) => device.role_overrides[name]?.entity_id ?? "";
    this._manualEditId = device.id;
    this._manual = {
      ...EMPTY_MANUAL,
      name: device.name,
      type: device.profile.slice(MANUAL_PREFIX.length),
      level_count: device.profile === "generic/level_number" ? String(Object.keys(device.power_steps ?? {}).length - 1) : "",
      setpoint_full: device.parameters.setpoint_full != null ? String(device.parameters.setpoint_full) : "",
      min_power: toDisplay(device.parameters.min_power, "W"),
      kind: device.kind === "heater" ? "heater" : "load",
      switch_entity: role("switch"),
      level_entity: role("level") || role("setpoint"),
      current_entity: role("current"),
      power_entity: role("power"),
      energy_entity: role("energy"),
      temperature_entity: role("temperature"),
      steps: { ...(device.power_steps ?? {}) },
      max_power: toDisplay(device.parameters.max_power, "W"),
      daily_energy: toDisplay(device.parameters.daily_energy_wh, "Wh"),
      tank_l: device.parameters.tank_l ? String(device.parameters.tank_l) : "",
      relays: PHASE_NAMES.map((p) => role(`switch_${p.toLowerCase()}`)),
      relay_power: device.power_steps?.["1"] ? toDisplay(device.power_steps["1"], "W") : "",
    };
  }

  _closeManualForm() {
    this._candidates = null;
    this._manualEditId = null;
    this._manualError = null;
    this._manual = { ...EMPTY_MANUAL };
  }

  async _addManual() {
    const form = this._manual;
    const power = form.max_power === "" ? null : fromDisplay(form.max_power, "W");
    const daily = fromDisplay(form.daily_energy, "kWh");
    const tank = form.tank_l === "" ? null : fromDisplay(form.tank_l, "");
    const relayPower = form.type === "relays" ? fromDisplay(form.relay_power, "W") : null;
    if (relayPower === undefined) {
      this._manualError = t("Bitte gültige Zahlen eingeben.");
      return;
    }
    const stepless = form.type === "setpoint";
    const full = stepless ? fromDisplay(form.setpoint_full, "") : null;
    const minPower = stepless ? fromDisplay(form.min_power, "W") : null;
    if (
      power === undefined || daily === undefined || tank === undefined || full === undefined || minPower === undefined
      || (!stepless && Object.values(form.steps).some((w) => w === undefined))
    ) {
      this._manualError = t("Bitte gültige Zahlen eingeben.");
      return;
    }
    const body = {
      name: form.name.trim(),
      type: form.type,
      kind: form.kind,
      switch_entity: form.switch_entity || null,
      level_entity: ["stepped", "level_number", "setpoint"].includes(form.type) ? form.level_entity || null : null,
      current_entity: form.type === "current" ? form.current_entity || null : null,
      power_entity: form.power_entity || null,
      energy_entity: form.energy_entity || null,
      temperature_entity: form.kind === "heater" ? form.temperature_entity || null : null,
      tank_l: form.kind === "heater" ? tank : null,
      max_power: stepless ? power : ["stepped", "level_number", "meter"].includes(form.type) ? null : power ?? 500,
      daily_energy_wh: daily === null || form.kind === "heater" || form.type === "meter" ? null : daily * 1000,
      power_steps: ["stepped", "level_number"].includes(form.type) && Object.keys(form.steps).length ? form.steps : null,
      setpoint_full: full,
      min_power: minPower,
      ...(form.type === "relays"
        ? { relay_entities: form.relays.map((e) => e || null), relay_power_w: relayPower, max_power: null }
        : {}),
    };
    try {
      const device = this._manualEditId ? await api.updateManual(this._manualEditId, body) : await api.addManual(body);
      this._configDevices = { ...this._configDevices, [device.ha_device_id]: device };
      this._loadCategories();
      this._closeManualForm();
      this._manualError = null;
    } catch (err) {
      this._manualError = t("Verbraucher konnte nicht gespeichert werden: {error}", { error: err.message });
    }
  }

  /** A device's card; page: on its own page (always open, no collapsing). */
  _renderDevice(device, page = false) {
    const id = device.device_id;
    const preview = this._previews[id];
    const stored = this._configDevices[id];
    const configured = Boolean(stored);
    const disabled = Boolean(stored?.disabled);
    const editing = this._editing.has(id);
    const dirty = this._dirty.has(id);
    const missing = this._missingFacts(stored);
    const factsChanged = Boolean(stored) && (Object.keys(this._paramEdits[stored.id] ?? {}).length > 0 || this._nameEdits[stored.id] !== undefined);
    // Needs attention: not taken over yet, values missing or being edited
    const open = page || (!disabled && (!configured || dirty || editing || missing || factsChanged || (preview && !preview.complete))) ||
      isOpen(`device:${id}`, !disabled);
    const title = html`<span>
        <span class="device-title">${device.name}</span>
        <span class="muted small device-sub">${[device.manufacturer, device.model].filter(Boolean).join(" ")} · ${t("über {integration}", { integration: device.integration })}${open
          ? ` · ${t("Profil {profile}", { profile: device.profile })}`
          : ""}</span>
      </span>`;
    const head = html`
      <div class="device-head">
        ${page
          ? title
          : html`<button class="device-toggle" aria-expanded=${open} @click=${() => this._toggleExpanded(id, open)}>
              <span class="caret" aria-hidden="true">${open ? "▾" : "▸"}</span>${title}
            </button>`}
        <span class="device-chips">
          ${disabled
            ? html`<span class="chip neutral">${t("deaktiviert")}</span>`
            : !configured || dirty
              ? html`<span class="chip warn">${t("noch nicht übernommen")}</span>`
              : missing
                ? html`<span class="chip warn">${t("Angabe fehlt")}</span>`
                : html`<span class="chip ok">✓ ${t("übernommen")}</span>`}
          ${configured
            ? html`<label class="inline enable" title=${disabled ? t("Gerät wieder verwenden") : t("Gerät mit allen Einstellungen behalten, aber nicht verwenden")}>
                <input type="checkbox" .checked=${!disabled} ?disabled=${this._busy.has(id)}
                  @change=${(e) => this._setEnabled(device, e.target.checked, e.target)}>${t("aktiv")}</label>`
            : nothing}
        </span>
      </div>`;
    if (!open) {
      return html`
        <section class="device compact ${disabled ? "off" : ""}">
          ${head}
          ${preview?.roles && !disabled ? html`<div class="summary small">${summaryValues(preview)}</div>` : nothing}
        </section>
      `;
    }
    return html`
      <section class="device ${disabled ? "off" : ""}">
        ${head}
        ${device.components.length
          ? html`<span class="chip neutral">${t("{count} Komponenten", { count: device.components.length })}</span>`
          : nothing}
        ${device.recommendation && !disabled
          ? html`<div class="alert info">ℹ ${device.recommendation.text}
              ${device.recommendation.url
                ? html`<a href=${device.recommendation.url} target="_blank" rel="noopener">${t("Zur Integration")}</a>` : nothing}</div>`
          : nothing}
        ${device.profile_change && configured
          ? html`<div class="alert info">ℹ ${device.profile_change.text}
              <div class="actions"><button class="secondary" ?disabled=${this._busy.has(id)} @click=${() => this._changeProfile(device)}>${device.profile_change.battery === "missing"
                ? t("Ohne Speicher führen") : t("Mit Speicher führen")}</button></div></div>`
          : nothing}
        ${device.disabled_entities?.length && !configured
          ? html`<p class="small muted" title=${device.disabled_entities.join(", ")}>${t("{count} benötigte Entitäten sind in Home Assistant deaktiviert. Sunflow aktiviert sie beim Übernehmen; die Integration lädt danach kurz neu, bis dahin fehlen ihre Werte.", { count: device.disabled_entities.length })}</p>`
          : nothing}
        ${preview === undefined ? html`<p class="muted">${t("Lade Live-Werte …")}</p>` : nothing}
        ${preview?.error ? html`<div class="alert error">${preview.error}</div>` : nothing}
        ${preview?.roles ? this._renderTiles(preview) : nothing}
        ${preview?.roles ? this._renderVehicleSoc(device, preview) : nothing}
        ${preview?.balance ? this._renderBalance(device.device_id) : nothing}
        ${editing && preview?.roles ? this._renderRoleEditor(device, preview) : nothing}
        ${!editing && this._advanced && preview?.roles ? this._renderRoleTable(preview) : nothing}
        ${this._advanced && device.components.length ? this._renderComponents(device) : nothing}
        <div class="actions">
          ${disabled
            ? html`<span class="small muted">${t("Deaktiviert – zum Bearbeiten wieder auf „aktiv“ stellen.")}</span>`
            : configured && !dirty
            ? html`<span class="chip ok">✓ ${t("Übernommen")}</span>`
            // The first setup takes it over with "Übernehmen und weiter" below the page
            : page && !this._setupCompleted
            ? nothing
            : html`<button class="ok" ?disabled=${this._busy.has(id) || !preview?.complete}
                @click=${() => this._accept(device)}>
                ${configured ? t("Anpassungen speichern") : dirty ? t("Mit Anpassungen übernehmen") : t("Werte passen")}
              </button>`}
          ${this._advanced || editing || dirty || !preview?.complete
            ? html`<button class="secondary" aria-expanded=${editing} @click=${() => this._toggleEdit(device)}>
                ${editing ? t("Zuordnung schließen") : t("Entitäten zuordnen")}
              </button>`
            : nothing}
          ${stored && disabled
            ? html`<button class="secondary danger remove" ?disabled=${this._busy.has(id)} @click=${() => this._removeDevice(stored)}>${t("Entfernen")}</button>`
            : nothing}
        </div>
        ${stored && !disabled ? this._renderDeviceFacts(stored) : nothing}
        ${stored && !disabled && !stored.connection ? this._renderReload(stored) : nothing}
      </section>
    `;
  }

  /** A charger that does not know the car: its SoC comes from another integration (e.g. MQTT). */
  _renderVehicleSoc(device, preview) {
    const role = preview.roles.find((r) => r.role === "vehicle_soc");
    const chosen = this._overrides[device.device_id]?.vehicle_soc?.entity_id ?? "";
    // evcc knows the vehicle; only chargers without an own SoC entity get the choice
    if (!role || (role.entity_id && !role.missing && !chosen)) return nothing;
    const stored = this._configDevices[device.device_id];
    const withCars = this._carWallboxes.has(stored?.id);
    // Each assigned vehicle has its own sensor; a choice still stored stays visible so it can be removed
    if (withCars && !chosen && !stored?.role_overrides?.vehicle_soc?.entity_id) return nothing;
    if (this._candidates === null && !this._loadingCandidates) {
      this._loadingCandidates = true;
      this._loadCandidates().finally(() => (this._loadingCandidates = false));
    }
    return html`
      <div class="field vehicle-soc">
        <span class="field-label">${t("Ladestand des Fahrzeugs")}</span>
        <sf-picker label=${t("Ladestand des Fahrzeugs")} empty-label=${t("keiner")} placeholder=${t("z. B. MQTT-Sensor des Autos suchen …")}
          .value=${chosen}
          .options=${(this._candidates?.percent ?? []).map((c) => ({ value: c.entity_id, label: c.name, detail: `${c.state ?? "–"} %` }))}
          @change=${(e) => this._setOverride(device.device_id, "vehicle_soc", "entity_id", e.detail.value)}></sf-picker>
        <span class="small muted">${withCars
          ? t("Dieser Wallbox sind Fahrzeuge zugeordnet. Deren Ladestand steht unter „Fahrzeuge“, für jedes Auto einzeln. Hier „keiner“ wählen, danach „Anpassungen speichern“.")
          : t("Die Wallbox kennt den Ladestand nicht. Der Sensor hier gilt für jedes Auto, das an ihr lädt; danach „Anpassungen speichern“. Besser, und bei mehreren Autos nötig: jedes unter „Fahrzeuge“ mit seinem Ladestand anlegen und unter „Laden“ der Wallbox zuordnen.")}</span>
        <div><button class="link" @click=${() => this._goTo("vehicles")}>${t("zu „{area}“", { area: t("Fahrzeuge") })}</button></div>
      </div>
    `;
  }

  async _setKind(device, kind) {
    try {
      await api.setDeviceKind(device.id, kind);
      this._configDevices = { ...this._configDevices, [device.ha_device_id]: { ...device, kind } };
      await Promise.all([this._loadCategories(), this._loadParameters()]);
    } catch (err) {
      this._error = t("Art nicht gespeichert: {error}", { error: err.message });
    }
  }

  _toggleExpanded(id, open) {
    setOpen(`device:${id}`, !open);
    this.requestUpdate();
  }

  async _changeProfile(device) {
    const { profile, battery } = device.profile_change;
    if (!(await confirmDialog({
      title: battery === "missing" ? t("„{name}“ ohne Speicher führen?", { name: device.name }) : t("„{name}“ mit Speicher führen?", { name: device.name }),
      text: battery === "missing"
        ? t("Kenndaten, Verschleißkosten und Module des Speichers entfallen, und Sunflow steuert das Gerät nicht mehr. PV, Netz, Einspeisevergütung und die bisherige Aufzeichnung bleiben.")
        : t("PV, Netz, Einspeisevergütung und die bisherige Aufzeichnung bleiben. Bitte danach die Kenndaten des Speichers prüfen und den Gerätetest ausführen."),
      confirm: t("Umstellen"),
    }))) return;
    this._busy = new Set([...this._busy, device.device_id]);
    try {
      const { warning } = await api.setDeviceProfile(this._configDevices[device.device_id].id, profile);
      this._configDevices = configuredDevices(await api.config());
      this._loadCategories();
      await this._loadDiscovery();
      this._error = warning ?? null;
    } catch (err) {
      this._error = t("Gerät nicht umgestellt: {error}", { error: err.message });
    } finally {
      const busy = new Set(this._busy);
      busy.delete(device.device_id);
      this._busy = busy;
    }
  }

  async _setEnabled(device, enabled, input) {
    const stored = this._configDevices[device.device_id];
    if (!enabled && !(await confirmDialog({
      title: t("„{name}“ deaktivieren?", { name: device.name }),
      text: t("Die Einstellungen bleiben erhalten; Sunflow plant, misst und steuert das Gerät nicht mehr, bis es wieder aktiv ist."),
      confirm: t("Deaktivieren"),
    }))) {
      input.checked = true;
      return;
    }
    this._busy = new Set([...this._busy, device.device_id]);
    try {
      const { warning } = await api.setDeviceEnabled(stored.id, enabled);
      this._configDevices = configuredDevices(await api.config());
      this._loadCategories();
      this._error = warning ?? null;
    } catch (err) {
      this._error = t("Gerät nicht umgeschaltet: {error}", { error: err.message });
      input.checked = !enabled;
    } finally {
      const busy = new Set(this._busy);
      busy.delete(device.device_id);
      this._busy = busy;
    }
  }

  _renderTiles(preview) {
    return html`
      <div class="tiles">
        ${preview.roles
          .filter((r) => r.unit !== null || r.missing || r.problem || isText(r))
          .map(
            (r) => html`
              <div class="tile ${r.missing || r.problem ? "missing" : ""}">
                <div class="small muted">${roleLabel(r.role)}</div>
                <div class="value ${isText(r) ? "text" : ""}">
                  ${isText(r) ? r.raw_state : SIGNED_ROLES.has(r.role) ? formatSigned(r.value, r.unit) : formatValue(r.value, r.unit)}
                </div>
                <div class="small muted">
                  ${r.problem
                    ? t("inkompatibel: {reason}", { reason: r.problem })
                    : r.missing ? t("nicht gefunden") : roleHint(r.role, r.value)}
                </div>
              </div>
            `,
          )}
      </div>
    `;
  }

  _renderBalance(deviceId) {
    const history = this._balanceHistory[deviceId] ?? [];
    const latest = history.at(-1);
    const passed = history.filter((b) => b.plausible).length;
    let state, text;
    if (history.length < BALANCE_MIN_SAMPLES) {
      state = "neutral";
      text = t("Bilanz wird geprüft … ({count}/{total} Messungen)", { count: history.length, total: BALANCE_MIN_SAMPLES });
    } else if (passed * 2 > history.length) {
      state = "ok";
      text = `✓ ${t("Bilanz plausibel ({passed} von {count} Messungen)", { passed, count: history.length })}`;
    } else {
      state = "warn";
      text = `⚠ ${t("Bilanz unplausibel ({passed} von {count} Messungen)", { passed, count: history.length })}`;
    }
    return html`
      <div class="alert ${state}">
        <div>${text}</div>
        ${latest
          ? html`<div class="small">
          ${t("Letzte Messung: {formula} = {computed}, Hausverbrauch laut Gerät {reported} (Abweichung {deviation})", {
            formula: BALANCE_FORMULAS[latest.method],
            computed: formatValue(latest.computed_load, "W"),
            reported: formatValue(latest.reported_load, "W"),
            deviation: formatValue(Math.abs(latest.deviation), "W"),
          })}
        </div>`
          : nothing}
      </div>
    `;
  }

  _renderRoleTable(preview) {
    return html`
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>${t("Rolle")}</th><th>${t("Entität")}</th><th>${t("Rohwert")}</th><th>${t("Normalisiert")}</th></tr>
          </thead>
          <tbody>
            ${preview.roles.map(
              (r) => html`
                <tr>
                  <td>${roleLabel(r.role)}<div class="small muted mono">${r.key}</div></td>
                  <td class="mono">${r.entity_id ?? "–"}</td>
                  <td>${r.raw_state ?? "–"} ${r.raw_unit ?? ""}</td>
                  <td>${r.value === null ? "–" : `${r.value} ${r.unit ?? ""}`}</td>
                </tr>
              `,
            )}
          </tbody>
        </table>
      </div>
    `;
  }

  _renderRoleEditor(device, preview) {
    const id = device.device_id;
    const overrides = this._overrides[id] ?? {};
    const entities = this._entities[id];
    const sensors = (entities ?? []).filter((e) => e.entity_id.startsWith("sensor."));
    return html`
      <div class="editor">
        <div class="editor-head">
          <div>
            <div class="editor-title">${t("Zuordnung anpassen")}</div>
            <div class="small muted">${t("Wähle eine andere Entität oder kehre das Vorzeichen um. Die Vorschau aktualisiert sich sofort.")}</div>
          </div>
          <button class="secondary" ?disabled=${!Object.keys(overrides).length} @click=${() => this._resetOverrides(id)}>
            ${t("Auf Profil zurücksetzen")}
          </button>
        </div>
        ${entities === undefined ? html`<p class="muted small">${t("Lade Entitäten …")}</p>` : nothing}
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>${t("Rolle")}</th><th>${t("Entität")}</th><th>${t("Vorzeichen")}</th><th>${t("Wert")}</th></tr>
            </thead>
            <tbody>
              ${preview.roles.map((r) => {
                const override = overrides[r.role] ?? {};
                const inverted = Boolean(override.sign) && override.sign !== r.profile_sign;
                return html`
                  <tr class=${Object.keys(override).length ? "overridden" : ""}>
                    <td>
                      ${roleLabel(r.role)}
                      ${Object.keys(override).length ? html`<span class="chip warn">${t("angepasst")}</span>` : nothing}
                    </td>
                    <td>
                      <sf-picker inline label=${t("Entität für {role}", { role: roleLabel(r.role) })}
                        empty-label=${t("Profil: {entity}", { entity: r.profile_entity_id ?? t("nicht gefunden") })}
                        .value=${override.entity_id ?? ""}
                        .options=${sensors.map((e) => ({
                          value: e.entity_id, label: e.name,
                          detail: [`${e.state ?? "–"} ${e.unit ?? ""}`, e.own === false ? t("anderes Gerät") : null].filter(Boolean).join(" · "),
                        }))}
                        @change=${(e) => this._setOverride(id, r.role, "entity_id", e.detail.value)}></sf-picker>
                    </td>
                    <td>
                      ${r.profile_sign
                        ? html`<label class="inline">
                            <input type="checkbox" .checked=${inverted}
                              @change=${(e) =>
                                this._setOverride(id, r.role, "sign", e.target.checked ? OPPOSITE_SIGN[r.profile_sign] : null)}>
                            ${t("umkehren")}
                          </label>`
                        : html`<span class="muted small">–</span>`}
                    </td>
                    <td class="nowrap">
                      ${SIGNED_ROLES.has(r.role) ? formatSigned(r.value, r.unit) : formatValue(r.value, r.unit)}
                      <div class="small muted">${roleHint(r.role, r.value)}</div>
                    </td>
                  </tr>
                `;
              })}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  /** Kenndaten of a configured device: what it is. Planning and earnings have their own areas. */
  /** An own load with a battery of its own (e-bike …): when it is ready, how much it needs, when it is full. */
  _renderCharger(device) {
    const edit = this._chargerEdits?.[device.id];
    const settings = edit ?? device.charger;
    const status = this._chargers?.[device.id];
    if (settings && this._candidates === null && !this._loadingCandidates) {
      this._loadingCandidates = true;
      this._loadCandidates().finally(() => (this._loadingCandidates = false));
    }
    const set = (key, value) => (this._chargerEdits = { ...this._chargerEdits, [device.id]: { ...settings, [key]: value } });
    const number = (key, label, unit, hint) => html`<label class="field">
        <span class="field-label">${label}</span>
        <span class="input-unit"><input type="number" min="0" .value=${settings[key] ?? ""}
          @input=${(e) => set(key, e.target.value === "" ? null : Number(e.target.value))}><span class="muted">${unit}</span></span>
        ${hint ? html`<span class="small muted">${hint}</span>` : nothing}
      </label>`;
    const picker = (key, label, options, empty) => html`<div class="field">
        <span class="field-label">${label}</span>
        <sf-picker label=${label} empty-label=${empty} placeholder=${t("Name oder Entität suchen …")} .value=${settings[key] ?? ""}
          .options=${(options ?? []).map((c) => ({ value: c.entity_id, label: c.name, detail: c.state ?? "–" }))}
          @change=${(e) => set(key, e.detail.value || null)}></sf-picker>
      </div>`;
    const at = (iso) => weekdayTime(iso);
    // Collapsible like the device cards; open while being edited
    const open = Boolean(edit) || isOpen(`charger:${device.id}`);
    const summary = !settings
      ? t("aus")
      : status?.testing
        ? t("Probeladung läuft …")
        : status?.note ?? (status?.ready ? t("Ladebereit") : t("an"));
    return html`
      <div class="field charger">
        <button class="device-toggle" aria-expanded=${open}
          @click=${() => { setOpen(`charger:${device.id}`, !open); this.requestUpdate(); }}>
          <span class="caret" aria-hidden="true">${open ? "▾" : "▸"}</span>
          <span><span class="field-label">${t("Akku laden")}</span>${open ? nothing : html` <span class="small muted">· ${summary}</span>`}</span>
        </button>
        ${open ? html`<label class="inline wrap">
          <input type="checkbox" .checked=${Boolean(settings)}
            @change=${(e) => (e.target.checked
              ? (this._chargerEdits = { ...this._chargerEdits, [device.id]: { done_below_w: 10, done_after_min: 3, trigger_delay_min: 2, test_seconds: 60 } })
              : this._saveCharger(device, null))}>
          ${t("Verbraucher lädt einen eigenen Akku (z. B. E-Bike) und ist nur manchmal angesteckt")}
        </label>
        ${settings
          ? html`
            <span class="small muted help">${t("Sunflow plant ihn nur, wenn er ladebereit ist – mit PV-Überschuss oder günstigem Strom –, und schaltet ihn sonst aus. Ladebereit heißt: die Entität „angesteckt“ ist an, oder eine kurze Probeladung nach dem Auslöser hat Leistung gezeigt. Sinkt die Leistung beim Laden unter die Schwelle, gilt er als voll oder abgesteckt. Geschaltet wird nur, wenn Sunflow den Verbraucher steuert.")}</span>
            <div class="fields">
              ${picker("connected_entity", t("Angesteckt (optional)"), this._candidates?.presence, t("keine"))}
              ${picker("soc_entity", t("Ladestand (optional)"), this._candidates?.percent, t("keiner"))}
              ${settings.soc_entity
                ? number("capacity_wh", t("Akkukapazität"), "Wh")
                : number("energy_wh", t("Energie je Ladung"), "Wh", status?.charges
                  ? t("Gelernt aus {count} Ladungen: {energy}", { count: status.charges, energy: formatValue(status.energy_wh, "Wh") })
                  : t("Startwert, bis Sunflow es aus den ersten Ladungen gelernt hat"))}
              ${number("done_below_w", t("Voll oder abgesteckt unter"), "W")}
              ${number("done_after_min", t("… für"), "min")}
              ${settings.soc_entity
                ? nothing
                : number("needs_above_w", t("Ladebedarf ab"), "W",
                  t("Erst ab dieser Leistung gilt er bei der Probeladung als ladebereit. Ein voller Akku, der angesteckt blieb, zieht nur wenig für die Selbstentladung – das wird nicht eingeplant. Leer: wie „Voll oder abgesteckt unter“."))}
            </div>
            ${settings.connected_entity
              ? nothing
              : html`<div class="fields">
                  ${picker("trigger_entity", t("Auslöser für die Probeladung"), this._candidates?.triggers, t("keiner"))}
                  <label class="field">
                    <span class="field-label">${t("bei Zustand")}</span>
                    <span class="input-unit"><input .value=${settings.trigger_state ?? ""} placeholder=${t("jede Änderung")}
                      @input=${(e) => set("trigger_state", e.target.value.trim() || null)}></span>
                    <span class="small muted">${t("z. B. locked, off, closed")}</span>
                  </label>
                  ${number("trigger_delay_min", t("danach warten"), "min")}
                  ${number("test_seconds", t("Probeladung"), "s")}
                </div>`}
            ${status
              ? html`<span class="small ${status.ready ? "" : "muted"}">${status.testing
                ? t("Probeladung läuft …")
                : status.note ?? (status.ready ? t("Ladebereit") : t("Nicht ladebereit"))}${status.since && !status.testing ? ` · ${at(status.since)}` : ""}${status.test_due
                  ? ` · ${t("Probeladung um {time}", { time: at(status.test_due) })}`
                  : ""}</span>`
              : nothing}
            ${edit
              ? html`<div class="actions"><button class="ok" @click=${() => this._saveCharger(device, edit)}>${t("Speichern")}</button>
                  <button class="secondary" @click=${() => this._dropChargerEdit(device)}>${t("Abbrechen")}</button></div>`
              : nothing}`
          : nothing}` : nothing}
      </div>
    `;
  }

  _dropChargerEdit(device) {
    const edits = { ...this._chargerEdits };
    delete edits[device.id];
    this._chargerEdits = edits;
  }

  async _saveCharger(device, settings) {
    try {
      await api.setDeviceCharger(device.id, settings);
      this._dropChargerEdit(device);
      this._configDevices = configuredDevices(await api.config());
      this._chargers = (await api.chargers()).devices;
      this._error = null;
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
    }
  }

  /** What starts an appliance that is only measured, for the runs the user asks for. */
  _renderStartEntity(device) {
    const options = (this._startOptions ?? []).map((c) => ({ value: c.entity_id, label: c.name, detail: c.device ?? "" }));
    return html`<div class="field">
      <span class="field-label">${t("Fernstart (optional)")}</span>
      ${this._startOptions === undefined
        ? html`<span>${device.start_entity ?? ""} <button class="secondary" @click=${() => this._loadStartOptions()}>${device.start_entity ? t("Ändern …") : t("Taste zum Starten wählen …")}</button></span>`
        : html`<sf-picker label=${t("Fernstart")} empty-label=${t("keiner")} placeholder=${t("Name oder Entität suchen …")}
            .value=${device.start_entity ?? ""} .options=${options} @change=${(e) => this._setStartEntity(device, e.detail.value || null)}></sf-picker>`}
      <span class="small muted help">${t("Taste, Skript oder Schalter in Home Assistant, der das Gerät startet (z. B. von Home Connect). Sunflow drückt ihn nur für einen Lauf, den du in der Planung oder in Home Assistant anforderst, zum günstigsten Zeitpunkt.")}</span>
    </div>`;
  }

  async _loadStartOptions() {
    try {
      this._startOptions = (await api.candidates()).starts;
    } catch (err) {
      this._error = t("Entitäten konnten nicht geladen werden: {error}", { error: err.message });
    }
  }

  async _setStartEntity(device, entityId) {
    try {
      await api.setStartEntity(device.id, entityId);
      this._configDevices = configuredDevices(await api.config());
      this._error = null;
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
    }
  }

  async _setStartHint(device, enabled) {
    try {
      await api.setStartHint(device.id, enabled);
      this._configDevices = configuredDevices(await api.config());
      this._error = null;
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
    }
  }

  /** Explicit permission to reload the device's integration when it stays silent. */
  _renderReload(device) {
    const allowed = device.reload_after_min !== null && device.reload_after_min !== undefined;
    const status = this._reloads?.[device.id];
    const at = (iso) => weekdayTime(iso);
    return html`
      <div class="field reload">
        <span class="field-label">${t("Integration neu laden")}</span>
        <span class="choices">
          <label class="inline wrap">
            <input type="checkbox" .checked=${allowed} ?disabled=${this._busy.has(device.ha_device_id)}
              @change=${(e) => this._setReload(device, e.target.checked ? device.reload_after_min ?? 10 : null, e.target)}>
            ${t("erlaubt, wenn das Gerät keine Werte mehr liefert")}
          </label>
          ${allowed
            ? html`<span class="input-unit reload-minutes"><span class="muted">${t("nach")}</span>
                <input type="number" min="10" max="240" step="5" aria-label=${t("Minuten ohne Werte")} .value=${String(device.reload_after_min)}
                  @change=${(e) => this._setReload(device, Number(e.target.value), e.target)}>
                <span class="muted">min</span></span>`
            : nothing}
        </span>
        <span class="small muted help">${t("Manche Integrationen verbinden sich nach einem Ausfall nicht von selbst neu, z. B. nach einem Neustart von Home Assistant. Sunflow lädt dann den Eintrag der Integration in Home Assistant neu – höchstens alle 30 Minuten und 6-mal am Tag. An das Gerät wird dabei nichts geschrieben; alle Geräte dieser Integration verbinden sich neu.")}</span>
        ${status?.silent_since ? html`<span class="small warn-text">${t("Liefert seit {time} keine Werte", { time: at(status.silent_since) })}</span>` : nothing}
        ${status?.last_reload ? html`<span class="small muted">${t("Zuletzt neu geladen: {time}", { time: at(status.last_reload) })}</span>` : nothing}
      </div>
    `;
  }

  async _setReload(device, minutes, input) {
    if (minutes !== null && !(minutes >= 10 && minutes <= 240)) {
      this._error = t("Minuten ohne Werte: erlaubt sind 10 bis 240.");
      input.value = String(device.reload_after_min ?? 10);
      return;
    }
    try {
      await api.setDeviceReload(device.id, minutes);
      this._configDevices = configuredDevices(await api.config());
      this._error = null;
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
    }
  }

  _renderDeviceFacts(device) {
    const params = (this._params[device.id] ?? []).filter((p) => this._advanced || !p.advanced);
    const capabilities = this._capabilitiesOf(device);
    const edits = this._paramEdits[device.id] ?? {};
    const nameEdit = this._nameEdits[device.id];
    const changed = Object.keys(edits).length > 0 || nameEdit !== undefined;
    return html`
      <div class="facts">
        <div class="field-label">${t("Kenndaten")}</div>
        <div class="fields">
          <label class="field">
            <span class="field-label">${t("Bezeichnung")}</span>
            <span class="input-unit">
              <input .value=${nameEdit ?? device.name}
                @input=${(e) => (this._nameEdits = { ...this._nameEdits, [device.id]: e.target.value })}>
            </span>
          </label>
          ${capabilities.includes("loadpoint") && device.profile.startsWith("evcc_intg/")
            ? html`<label class="field">
                <span class="field-label">${t("Art des Ladepunkts")}</span>
                <select @change=${(e) => this._setKind(device, e.target.value || null)}>
                  <option value="" ?selected=${!device.kind}>${t("automatisch (aus der Einheit des Ladestands)")}</option>
                  <option value="vehicle" ?selected=${device.kind === "vehicle"}>${t("Wallbox (Fahrzeug)")}</option>
                  <option value="heater" ?selected=${device.kind === "heater"}>${t("Wärme (z. B. Heizstab im Warmwasserspeicher)")}</option>
                </select>
              </label>`
            : nothing}
          ${params.map((p) => this._renderParameterField(device, p, edits))}
        </div>
        ${this._params[device.id] === undefined ? html`<p class="muted small">${t("Lade Kenndaten …")}</p>` : nothing}
        <div class="actions">
          <button class="ok" ?disabled=${!changed || this._busy.has(device.id)} @click=${() => this._saveDevice(device)}>
            ${t("Kenndaten speichern")}
          </button>
          <span class="spacer"></span>
          <button class="secondary danger" ?disabled=${this._busy.has(device.id)} @click=${() => this._removeDevice(device)}>
            ${t("Entfernen")}
          </button>
        </div>
      </div>
    `;
  }

  /** How each consumer is planned (strategy, target, ready by, alternative heat). */
  _renderConsumers() {
    const consumers = this._activeDevices.filter((d) => {
      const caps = this._capabilitiesOf(d);
      return caps.includes("loadpoint") || caps.includes("load");
    });
    return html`
      <div class="heading">
        <h1>${t("Verbraucher")}</h1>
        <p class="muted help">${t("Wie Sunflow Warmwasser, eigene Verbraucher und Wallboxen einplant. Fahrzeuge an Wallboxen haben ihre eigenen Vorgaben unter „Laden“; die hier gelten für eine Wallbox ohne zugeordnete Fahrzeuge.")}</p>
      </div>
      ${consumers.length === 0 ? html`<p class="muted">${t("Keine steuerbaren Verbraucher eingerichtet.")}</p>` : nothing}
      ${CATEGORIES.map(([key, title]) => {
        const members = consumers.filter((d) => this._configuredCategory(d) === key);
        return members.length
          ? html`<h2 class="category">${title}</h2>${members.map((d) => html`
              <section class="device">
                <div class="device-head"><div class="device-title">${d.name}</div>
                  ${this._flexEdits[d.id] !== undefined ? html`<span class="chip warn">${t("nicht gespeichert")}</span>` : nothing}</div>
                ${this._renderFlexSettings(d, this._params[d.id] ?? [])}
                <div class="actions">
                  <button class="ok" ?disabled=${this._flexEdits[d.id] === undefined || this._busy.has(d.id)}
                    @click=${() => this._saveDevice(d)}>${t("Speichern")}</button>
                </div>
              </section>`)}`
          : nothing;
      })}
    `;
  }

  /** What the feed-in of each PV plant earns (part of the tariff, not of the device). */
  _renderFeedIns() {
    const plants = this._activeDevices.filter((d) => this._capabilitiesOf(d).includes("pv"));
    if (!plants.length) return nothing;
    return html`
      <section class="device">
        <div class="device-title">${t("Einspeisevergütung")}</div>
        ${plants.map((device) => {
          const feedEdit = this._feedEdits[device.id] ?? {};
          const direct = (feedEdit.model ?? device.feed_in?.model ?? "eeg_fixed") === "direct";
          return html`
            <div class="fields">
              <div class="field">
                <span class="field-label">${device.name}</span>
                <select aria-label=${t("Vergütung {name}", { name: device.name })} @change=${(e) => this._editFeedIn(device.id, "model", e.target.value)}>
                  ${Object.entries(FEED_IN_MODELS).map(
                    ([value, label]) => html`<option value=${value}
                      ?selected=${(feedEdit.model ?? device.feed_in?.model ?? "eeg_fixed") === value}>${label}</option>`,
                  )}
                </select>
              </div>
              <label class="field">
                <span class="field-label">${direct ? t("Aufschlag auf Börsenpreis") : t("Vergütung")}</span>
                <span class="input-unit">
                  <input inputmode="decimal" placeholder=${direct ? t("z. B. 1,5") : t("z. B. 8,2")}
                    .value=${feedEdit.rate ?? toDisplay(device.feed_in?.rate_ct_per_kwh, "ct")}
                    @input=${(e) => this._editFeedIn(device.id, "rate", e.target.value)}>
                  <span class="muted">ct/kWh</span>
                </span>
              </label>
              <div class="field">
                <span class="field-label">&nbsp;</span>
                <button class="ok" ?disabled=${this._feedEdits[device.id] === undefined || this._busy.has(device.id)}
                  @click=${() => this._saveDevice(device)}>${t("Speichern")}</button>
              </div>
            </div>`;
        })}
      </section>
    `;
  }

  /** The net exchange price: for direct marketing, the solar peak law and grid friendly planning. */
  _renderExchangeSource() {
    const sources = this._sources;
    if (!sources) return nothing;
    const plants = this._activeDevices.filter((d) => this._capabilitiesOf(d).includes("pv"));
    const models = plants.map((d) => this._feedEdits[d.id]?.model ?? d.feed_in?.model ?? "eeg_fixed");
    const needed = models.some((m) => m === "direct" || m === "solar_peak");
    const tariff = sources.tariff;
    const importExchange = sources.prices.find((p) => p.entity_id === tariff.import_entity_id)?.exchange;
    const fromEntity = Boolean(tariff.exchange_entity_id || importExchange);
    const options = [...sources.prices]
      .sort((a, b) => Number(b.exchange) - Number(a.exchange))
      .map((p) => ({
        value: p.entity_id,
        label: p.name,
        detail: [PRICE_ADAPTERS[p.adapter] ?? p.adapter, p.current !== null ? formatCt(p.current) : null].filter(Boolean).join(" · "),
      }));
    const zone = tariff.energy_charts_zone;
    return html`
      <section class="device">
        <div class="device-title">${t("Börsenpreis")}</div>
        <p class="small muted help">${t("Der reine Börsenpreis (Day-Ahead) ohne Aufschläge. Direktvermarktung und Solarspitzengesetz richten sich nach ihm: Bei Direktvermarktung ist er die Vergütung (plus Aufschlag, ohne Aufschlag bei negativen Preisen), beim Solarspitzengesetz gibt es bei negativem Börsenpreis nichts. „Netzdienlich nach Börsenpreis“ (Einstellungen → Planung) lädt und entlädt nach ihm.")}</p>
        <div class="field wide">
          <span class="field-label">${t("Börsenpreis aus Home Assistant")}</span>
          <sf-picker label=${t("Quelle Börsenpreis")}
            empty-label=${importExchange ? t("– wie Bezugspreis (ohne Aufschläge) –") : t("– keiner –")}
            .value=${tariff.exchange_entity_id ?? ""} .options=${options}
            @change=${(e) => this._saveTariff({ ...tariff, exchange_entity_id: e.detail.value || null })}></sf-picker>
        </div>
        <div class="field wide">
          <span class="field-label">${t("Börsenpreis aus dem Internet")}</span>
          <span class="inline">
            <input type="checkbox" .checked=${Boolean(zone)}
              @change=${(e) => this._setEnergyCharts(e.target.checked ? zone ?? ENERGY_CHARTS_ZONES[0] : null)}>
            ${t("Von Energy-Charts (Fraunhofer ISE) abrufen, wenn Home Assistant keinen liefert")}
          </span>
          <span class="small muted help">${t("Sunflow fragt dann höchstens alle 30 Minuten api.energy-charts.info nach den Day-Ahead-Preisen deiner Gebotszone. Der Dienst erfährt nur die Gebotszone und die Internetadresse deines Anschlusses; abschalten jederzeit hier.")}</span>
          ${zone
            ? html`<select aria-label=${t("Gebotszone")} @change=${(e) => this._setEnergyCharts(e.target.value)}>
                ${ENERGY_CHARTS_ZONES.map((z) => html`<option value=${z} ?selected=${z === zone}>${z}</option>`)}
              </select>
              <span class="small muted">${fromEntity
                ? t("Wird nicht genutzt, solange Home Assistant einen Börsenpreis liefert.")
                : html`${t("Daten: {source}", { source: "Energy-Charts (Fraunhofer ISE)" })} · <a href="https://www.energy-charts.info" target="_blank" rel="noopener">energy-charts.info</a>`}</span>`
            : nothing}
        </div>
        <div class="field wide">
          <span class="field-label">${t("Preise schätzen, die noch nicht veröffentlicht sind")}</span>
          <span class="inline">
            <input type="checkbox" .checked=${Boolean(tariff.price_weather)} @change=${(e) => this._setPriceWeather(e.target.checked)}>
            ${t("Wind- und Sonnenprognose für Deutschland von Open-Meteo nutzen")}
          </span>
          <span class="small muted help">${t("Viel Wind und Sonne machen Strom billig. Ohne diese Prognose nimmt Sunflow den üblichen Preis jeder Stunde. Sunflow fragt dann etwa alle 3 Stunden api.open-meteo.com nach dem Wetter an festen Orten in Deutschland; der Dienst (kostenlos für private Nutzung) erfährt nur die Internetadresse deines Anschlusses, nicht deinen Standort. Genutzt wird die Prognose nur, solange sie an den letzten Tagen besser traf. Gilt für dynamische Bezugspreise und den Börsenpreis; abschalten jederzeit hier.")}</span>
          ${tariff.price_weather
            ? html`<span class="small muted">${t("Daten: {source}", { source: "Open-Meteo, CC BY 4.0" })} · <a href="https://open-meteo.com/" target="_blank" rel="noopener">open-meteo.com</a></span>`
            : nothing}
        </div>
        ${this._exchangeSeries?.points?.length
          ? html`<figure>
              <figcaption class="small muted">${this._exchangeCaption(this._exchangeSeries.points)}</figcaption>
              ${priceChart(this._exchangeSeries.points, t("Börsenpreis"), { now: new Date() })}
            </figure>`
          : nothing}
        ${needed && !fromEntity && !zone
          ? html`<div class="alert warn">⚠ ${t("Ohne Börsenpreis erkennt Sunflow negative Preise nur am Bezugspreis, und Direktvermarktung rechnet mit dem Aufschlag als fester Vergütung. Geeignet ist z. B. der Sensor „Market Price“ von EPEX Spot oder Nord Pool – oder der Abruf von Energy-Charts.")}</div>`
          : nothing}
      </section>
    `;
  }

  async _setPriceWeather(allowed) {
    try {
      const tariff = await api.setPriceWeather(allowed);
      this._sources = { ...this._sources, tariff };
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
      this.requestUpdate();
    }
  }

  async _setEnergyCharts(zone) {
    try {
      const tariff = await api.setEnergyCharts(zone);
      this._sources = { ...this._sources, tariff };
      await this._loadExchangeSeries();
    } catch (err) {
      this._error = t("Preisquelle konnte nicht gespeichert werden: {error}", { error: err.message });
      this.requestUpdate();
    }
  }

  _renderFlexSettings(device, params) {
    const names = new Set(params.map((p) => p.name));
    const kind = names.has("tank_l") || device.kind === "heater" ? "heater" : names.has("vehicle_capacity_wh") ? "vehicle" : "load";
    const flex = { ...device.flex, ...(this._flexEdits[device.id] ?? {}) };
    const set = (field, value) =>
      (this._flexEdits = { ...this._flexEdits, [device.id]: { ...(this._flexEdits[device.id] ?? {}), [field]: value } });
    const strategies = {
      cost: [t("Kostenoptimal"), t("PV-Überschuss oder günstige Zeiten")],
      pv_only: [t("Nur PV-Überschuss"), t("nie aus dem Netz oder dem Hausspeicher")],
      fast: [t("Schnellstmöglich"), t("sofort mit voller Leistung")],
    };
    return html`
      <fieldset class="flex-settings">
        <legend class="field-label">${t("Planung")}</legend>
        <div class="strategy-options">
          ${Object.entries(strategies).map(
            ([value, [label, hint]]) => html`
              <label class="option ${flex.strategy === value ? "selected" : ""}">
                <input type="radio" name="strategy-${device.id}" .checked=${flex.strategy === value}
                  @change=${() => set("strategy", value)}>
                <span><strong>${label}</strong><br><span class="small muted">${hint}</span></span>
              </label>
            `,
          )}
        </div>
        <div class="fields">
          ${kind !== "load"
            ? html`<label class="field">
                <span class="field-label">${kind === "heater" ? t("Zieltemperatur") : t("Ziel-Ladestand")}</span>
                <span class="input-unit">
                  <input inputmode="decimal" placeholder=${t("aus evcc")} .value=${flex.target === null || flex.target === undefined ? "" : toDisplay(flex.target, "")}
                    @input=${(e) => set("target", fromDisplay(e.target.value, ""))}>
                  <span class="muted">${kind === "heater" ? "°C" : "%"}</span>
                </span>
                <span class="small muted help">${t("Leer = Wert aus evcc. Ein aktiver evcc-Ladeplan hat Vorrang.")}</span>
              </label>
              <label class="field">
                <span class="field-label">${t("Höchstes Ziel von Hand")}</span>
                <span class="input-unit">
                  <input inputmode="decimal" placeholder=${kind === "heater" ? "60" : "100"}
                    .value=${flex.target_max === null || flex.target_max === undefined ? "" : toDisplay(flex.target_max, "")}
                    @input=${(e) => set("target_max", fromDisplay(e.target.value, ""))}>
                  <span class="muted">${kind === "heater" ? "°C" : "%"}</span>
                </span>
                <span class="small muted help">${kind === "heater"
                  ? t("Bis hierhin lässt sich das Ziel in Steuerung und Live wählen. Leer = 60 °C; darüber Verbrühungsgefahr am Wasserhahn.")
                  : t("Bis hierhin lässt sich das Ziel in Steuerung und Live wählen. Leer = 100 %.")}</span>
              </label>`
            : nothing}
          <label class="field">
            <span class="field-label">${t("Fertig bis (täglich)")}</span>
            <span class="input-unit">
              <input type="time" .value=${flex.ready_by ?? ""} @change=${(e) => set("ready_by", e.target.value || null)}>
            </span>
            <span class="small muted help">${kind === "vehicle" ? t("Leer = bis zum Ende des Planungszeitraums.") : t("Leer = innerhalb von 24 h.")}</span>
          </label>
          ${kind === "heater"
            ? html`<label class="field">
                <span class="field-label">${t("Alternative Wärmequelle (Fernwärme, Gas …)")}</span>
                <span class="input-unit">
                  <input inputmode="decimal" placeholder=${t("keine")}
                    .value=${flex.alternative_cost_ct === null || flex.alternative_cost_ct === undefined ? "" : toDisplay(flex.alternative_cost_ct, "ct")}
                    @input=${(e) => set("alternative_cost_ct", fromDisplay(e.target.value, "ct"))}>
                  <span class="muted">${t("ct/kWh Wärme")}</span>
                </span>
                <span class="small muted help">${t("Elektrisch geheizt wird nur, wenn es günstiger ist; den Rest übernimmt die Alternative.")}</span>
              </label>
              <div class="field">
                <span class="field-label">${t("Legionellenschutz")}</span>
                <label class="inline wrap">
                  <input type="checkbox" .checked=${live(flex.legionella_c != null)}
                    @change=${(e) => set("legionella_c", e.target.checked ? 60 : null)}>
                  ${t("Speicher regelmäßig durchheizen")}
                </label>
                ${flex.legionella_c !== null
                  ? html`<span class="inline wrap">
                      <label class="input-unit"><input class="short" inputmode="decimal" aria-label=${t("Temperatur des Legionellenschutzes")} .value=${toDisplay(flex.legionella_c, "")}
                        @change=${(e) => set("legionella_c", fromDisplay(e.target.value, "") ?? undefined)}><span class="muted">°C</span></label>
                      ${t("mindestens alle")}
                      <label class="input-unit"><input class="short" inputmode="numeric" aria-label=${t("Tage zwischen zwei Durchheizungen")} .value=${toDisplay(flex.legionella_days ?? 7, "")}
                        @change=${(e) => set("legionella_days", fromDisplay(e.target.value, "") ?? undefined)}><span class="muted">${t("Tage")}</span></label>
                    </span>`
                  : nothing}
                <span class="small muted help">${t("Sunflow heizt zum günstigsten Zeitpunkt vor Ablauf der Frist, notfalls mit Netzstrom. War der Speicher ohnehin so heiß, beginnt die Frist neu. Verbrühungsgefahr am Wasserhahn: nur mit Mischer einschalten.")}</span>
              </div>`
            : nothing}
          <label class="field">
            <span class="field-label">${t("Strom aus dem Hausspeicher")}</span>
            <span class="inline wrap">
              <input type="checkbox" .checked=${flex.uses_battery} @change=${(e) => set("uses_battery", e.target.checked)}>
              ${t("Hausspeicher darf in diesen Verbraucher entladen")}
            </span>
            <span class="small muted help">${kind === "heater"
              ? t("Aus: der Speicher versorgt nur das Haus; geheizt wird dann nur aus PV-Überschuss oder dem Netz. Gleichzeitiges Laden des Hausspeichers ist immer erlaubt.")
              : t("Aus: der Speicher versorgt nur das Haus; geladen wird dann nur aus PV-Überschuss oder dem Netz. Gleichzeitiges Laden des Hausspeichers ist immer erlaubt.")}</span>
          </label>
        </div>
      </fieldset>
    `;
  }

  _renderParameterField(device, param, edits) {
    if (param.name === "phase_mode") return this._renderPhaseMode(device, param, edits);
    const edited = edits[param.name];
    const value = edited ?? toDisplay(param.stored, param.unit);
    // Empty (reset) means the value from the sensors or the profile, not the one stored so far
    const placeholder = toDisplay(param.derived ?? param.default ?? param.effective, param.unit);
    let source;
    if (param.stored !== null && edited === undefined) source = html`<span class="muted">${t("eigener Wert")}</span>`;
    else if (param.derived !== null && param.learned)
      source = html`<span class="ok-text">${t("gelernt: {value}", { value: `${toDisplay(param.derived, param.unit)} ${displayUnit(param.unit)}` })}${param.reported != null
        ? ` · ${t("vom Gerät gemeldet: {value}", { value: `${toDisplay(param.reported, param.unit)} ${displayUnit(param.unit)}` })}` : ""}</span>`;
    else if (param.derived !== null)
      source = html`<span class="ok-text">${t("aus Sensoren: {value}", { value: `${toDisplay(param.derived, param.unit)} ${displayUnit(param.unit)}` })}</span>`;
    else if (param.default !== null)
      source = html`<span class="muted">${t("Vorgabe: {value}", { value: `${toDisplay(param.default, param.unit)} ${displayUnit(param.unit)}` })}</span>`;
    return html`
      <label class="field">
        <span class="field-label">${paramLabel(param.name)}</span>
        <span class="input-unit">
          <input inputmode="decimal" .value=${value} placeholder=${placeholder}
            @input=${(e) => this._editParam(device.id, param.name, e.target.value)}>
          <span class="muted">${displayUnit(param.unit)}</span>
        </span>
        ${param.name === "efficiency_pct" ? this._renderEfficiencyHint(device, param) : nothing}
        ${param.written ? html`<span class="small muted">${t("Sunflow schreibt diesen Wert in das Gerät und ersetzt damit den dort eingestellten.")}</span>` : nothing}
        ${paramHint(param.name) ? html`<span class="small muted">${paramHint(param.name)}</span>` : nothing}
        <span class="small">
          ${source}
          ${param.stored !== null
            ? html` · <button class="link" @click=${() => this._editParam(device.id, param.name, "")}>${t("zurücksetzen")}</button>`
            : nothing}
        </span>
      </label>
    `;
  }

  /** Phase switching as a choice instead of a number (0 automatic, 1 or 3 phases always). */
  _renderPhaseMode(device, param, edits) {
    const value = Number(edits[param.name] ?? param.effective ?? 0);
    return html`
      <label class="field">
        <span class="field-label">${paramLabel(param.name)}</span>
        <select @change=${(e) => this._editParam(device.id, param.name, e.target.value)}>
          <option value="0" ?selected=${value === 0}>${t("automatisch (Sunflow schaltet 1 ↔ 3 Phasen)")}</option>
          <option value="3" ?selected=${value === 3}>${t("immer 3 Phasen")}</option>
          <option value="1" ?selected=${value === 1}>${t("immer 1 Phase")}</option>
        </select>
        <span class="small muted help">${t("Automatisch lädt das Auto schon bei wenig PV-Überschuss (1 Phase ab ≈ 1,4 kW) und schaltet bei genug Sonne auf 3 Phasen.")}</span>
      </label>
    `;
  }

  _renderEfficiencyHint(device, param) {
    const estimate = this._efficiency[device.id];
    if (estimate === undefined) return nothing;
    if (estimate === null) return html`<span class="small muted">${t("Noch keine Historie für eine Schätzung.")}</span>`;
    const pct = (v) => `${decimal((v * 100).toFixed(1))} %`;
    // The parameter is the round trip of the conversion; a constant standby draw does not
    // depend on how much is cycled and is left out when the history allows the split
    const split = estimate.conversion_round_trip !== null && estimate.conversion_round_trip !== undefined;
    const value = Math.round((split ? estimate.conversion_round_trip : estimate.round_trip) * 1000) / 10;
    const from = estimate.source === "counters" ? t("aus Energiezählern") : t("aus Historie");
    const cycles = { cycles: decimal(estimate.cycles.toFixed(1)), hours: Math.round(estimate.hours) };
    const offer = estimate.plausible
      ? html` · <button class="link" @click=${() => this._editParam(device.id, param.name, decimal(value))}>
          ${estimate.reliable ? t("übernehmen") : t("vorläufig übernehmen")}</button>`
      : nothing;
    return html`
      ${split
        ? html`<span class="small">
            ${from}: <strong>${pct(estimate.conversion_round_trip)}</strong>
            ${t("Umwandlung im Zyklus, {cycles} Zyklen in {hours} h", cycles)}${offer}
          </span>
          <span class="small muted">${t("Zusammen mit dem Eigenverbrauch der Batterie (etwa {standby}, unabhängig vom Laden) wären es {total} – den Eigenverbrauch rechnet die Planung getrennt. Die Wandlung im Wechselrichter ist ein eigener Wert.", {
            standby: formatValue(estimate.standby_w, "W"),
            total: pct(estimate.round_trip),
          })}</span>`
        : html`<span class="small">
            ${from}: <strong>${pct(estimate.round_trip)}</strong>
            ${t("Zyklus (je Richtung {efficiency}), {cycles} Zyklen in {hours} h", { efficiency: pct(estimate.efficiency), ...cycles })}${offer}
          </span>`}
      ${!estimate.plausible
        ? html`<span class="small warn-text">${t("Unplausibel – vermutlich Messfehler der Batterieleistung oder falsche Kapazität. Wird nicht angeboten.")}</span>`
        : !estimate.reliable
          ? html`<span class="small muted">${split
              ? t("Vorläufig – belastbar erst ab {cycles} vollen Zyklen.", { cycles: estimate.min_cycles })
              : t("Vorläufig – belastbar erst ab {cycles} vollen Zyklen. Enthält auch den Eigenverbrauch des Speichers.", { cycles: estimate.min_cycles })}</span>`
          : split
            ? nothing
            : html`<span class="small muted">${t("Enthält auch den Eigenverbrauch des Speichers (z. B. DC/DC-Wandler der Module).")}</span>`}
    `;
  }

  _renderSite() {
    const site = this._site;
    const devices = this._activeDevices;
    const byId = Object.fromEntries(devices.map((d) => [d.id, d]));
    const capabilities = this._capabilitiesByHaDevice;
    const measuring = devices.filter((d) => (capabilities[d.ha_device_id] ?? []).includes("pv_ext"));
    const pvOnly = devices.filter((d) => {
      const caps = capabilities[d.ha_device_id] ?? [];
      return caps.includes("pv") && !caps.includes("battery");
    });
    return html`
      <div class="heading">
        <h1>${t("Bilanzprüfung")}</h1>
        <p class="muted help">${t("Wie hängen deine Geräte zusammen? Sunflow prüft damit die Messwerte gegeneinander und zählt keine PV-Leistung doppelt.")}</p>
      </div>
      ${pvOnly.length && measuring.length
        ? html`
            <section class="device">
              <div class="device-title">${t("Zusammenhang der Anlagen")}</div>
              ${pvOnly.map(
                (d) => html`
                  <div class="field wide">
                    <span class="field-label">${t("{name} wird zusätzlich gemessen von", { name: d.name })}</span>
                    <sf-picker label=${t("{name} wird zusätzlich gemessen von", { name: d.name })} hide-values
                      empty-label=${t("niemandem (eigene Einspeisung)")} .value=${d.measured_by?.device_id ?? ""}
                      .options=${measuring.map((m) => ({ value: m.id, label: t("{name} als „PV extern“", { name: m.name }) }))}
                      @change=${(e) => this._setMeasuredBy(d, e.detail.value)}></sf-picker>
                  </div>
                `,
              )}
            </section>
          `
        : nothing}
      ${this._renderMeasurements(byId)}
      ${this._renderMeters("load")}
      ${site === null ? html`<p class="muted">${t("Lade Anlagenstatus …")}</p>` : this._renderSiteStatus(site, byId)}
    `;
  }

  _renderSiteStatus(site, byId) {
    return html`
      ${site.hints.map((h) => html`<div class="alert warn">⚠ ${h}</div>`)}
      ${site.cross_checks.map((c) => {
        const own = byId[c.device_id]?.name ?? "?";
        const other = byId[c.measured_by]?.name ?? "?";
        const state = c.plausible === null ? "neutral" : c.plausible ? "ok" : "warn";
        return html`
          <div class="alert ${state}">
            <div>${c.plausible === null ? t("Gegenprobe nicht möglich") : c.plausible ? `✓ ${t("Gegenprobe passt")}` : `⚠ ${t("Gegenprobe weicht ab")}`}:
              ${own} ${formatValue(c.own_value, "W")} · ${t("gemessen von {name}", { name: other })} ${formatValue(c.measured_value, "W")}</div>
            ${c.deviation !== null ? html`<div class="small">${t("Abweichung {value}", { value: formatValue(Math.abs(c.deviation), "W") })}</div>` : nothing}
          </div>
        `;
      })}
      <div class="tiles">
        ${site.devices.map((d) => {
          const { value, label } = tilePower(d);
          return html`
            <div class="tile">
              <div class="small muted">${d.name}</div>
              <div class="value">${value === null ? "–" : formatValue(value, "W")}</div>
              <div class="small muted">${label}</div>
              ${d.balance ? html`<div class="small muted">${d.balance.plausible ? `✓ ${t("Gerätebilanz plausibel")}` : `⚠ ${t("Gerätebilanz unplausibel")}`}</div>` : nothing}
            </div>
          `;
        })}
        <div class="tile total">
          <div class="small muted">${t("PV gesamt")}</div>
          <div class="value">${formatValue(site.pv_total, "W")}</div>
          <div class="small muted">${t("ohne Doppelzählung")}</div>
        </div>
      </div>
    `;
  }

  _renderSources() {
    return html`${this._renderSourcesBody()}${this._renderFeedIns()}${this._renderExchangeSource()}`;
  }

  _renderSourcesBody() {
    const sources = this._sources;
    if (sources === null) return html`<h1>${t("Tarif und Prognose")}</h1><p class="muted">${t("Suche Quellen …")}</p>`;
    return html`
      <div class="heading">
        <h1>${t("Tarif und Prognose")}</h1>
        <p class="muted help">${t("Strompreis und PV-Prognose kommen aus deinen vorhandenen Integrationen.")}</p>
      </div>
      ${this._renderPriceSource(sources)}
      ${this._renderForecastSource(sources)}
    `;
  }

  _renderPriceSource(sources) {
    const fixed = this._fixedPriceMode || (!sources.tariff.import_entity_id && sources.tariff.fixed_price_ct != null);
    const selected = fixed ? FIXED_PRICE : (sources.tariff.import_entity_id ?? "");
    const points = this._priceSeries?.points ?? [];
    return html`
      <section class="device">
        <div class="device-title">${t("Bezugspreis")}</div>
        ${sources.prices.length === 0
          ? html`<p class="small muted">${t("Keine Preis-Entität gefunden (Einheit €/kWh oder ct/kWh) – du kannst einen festen Preis angeben.")}</p>`
          : nothing}
        ${html`
              <div class="field wide">
                <span class="field-label">${t("Quelle")}</span>
                <sf-picker label=${t("Quelle Bezugspreis")} empty-label=${t("– keine (nur Eigenverbrauch) –")} .value=${selected ?? ""}
                  .options=${[
                    { value: FIXED_PRICE, label: t("Fester Preis …"), hideValue: true },
                    ...sources.prices.map((p) => ({
                      value: p.entity_id,
                      label: p.name,
                      detail: [PRICE_ADAPTERS[p.adapter] ?? p.adapter, p.current !== null ? formatCt(p.current) : null].filter(Boolean).join(" · "),
                    })),
                  ]}
                  @change=${(e) => this._setTariff(e.detail.value)}></sf-picker>
              </div>
            `}
        ${fixed
          ? html`
              <div class="fields">
                <label class="field">
                  <span class="field-label">${t("Arbeitspreis brutto")}</span>
                  <span class="input-unit">
                    <input inputmode="decimal" placeholder=${t("z. B. 32,5")}
                      .value=${this._fixedPriceEdit ?? toDisplay(sources.tariff.fixed_price_ct, "ct")}
                      @input=${(e) => (this._fixedPriceEdit = e.target.value)}>
                    <span class="muted">ct/kWh</span>
                  </span>
                </label>
              </div>
              <div class="actions">
                <button class="ok" ?disabled=${this._fixedPriceEdit === undefined} @click=${() => this._saveFixedPrice()}>
                  ${t("Preis speichern")}
                </button>
              </div>
            `
          : nothing}
        ${this._priceSeries?.exchange && !fixed ? this._renderSurcharges(sources.tariff) : nothing}
        ${points.length && (!fixed || points.length > 1) ? this._renderPriceSummary(points) : nothing}
        ${points.length && (!fixed || points.length > 1)
          ? html`<figure>
              <figcaption class="small muted">${t("Bezugspreis nächste {hours} h in ct/kWh", { hours: Math.round((new Date(points.at(-1).end) - new Date(points[0].start)) / 3_600_000) })}</figcaption>
              ${priceChart(points, t("Bezugspreis-Verlauf"))}
            </figure>`
          : nothing}
        ${["fixed", "octopus_unavailable"].includes(this._priceSeries?.adapter) && !fixed
          ? html`<div class="alert warn">⚠ ${t("Diese Quelle liefert nur den aktuellen Preis, keinen Verlauf. Schwankt er üblicherweise über den Tag, plant Sunflow mit seinem Verlauf der letzten Wochen, sonst als konstant.")}</div>`
          : nothing}
        ${sources.tariff.import_entity_id || sources.tariff.fixed_price_ct != null ? this._renderGridFees(sources.tariff) : nothing}
      </section>
    `;
  }

  /** The form of the time-variable grid fees: numbers as typed, from the saved ones or new with today as its first day. */
  _gridFeeForm(fees) {
    const today = new Date();
    return {
      standard: toDisplay(fees?.standard_ct, "ct"), high: toDisplay(fees?.high_ct, "ct"), low: toDisplay(fees?.low_ct, "ct"),
      vat: toDisplay(fees?.vat_pct ?? 19, "%"),
      since: fees ? fees.since ?? "" : `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`,
      windows: (fees?.windows ?? []).map((window) => ({ ...window, quarters: [...window.quarters] })),
    };
  }

  async _saveGridFees(tariff, form) {
    const [standard, high, low, vat] = [fromDisplay(form.standard, "ct"), fromDisplay(form.high, "ct"), fromDisplay(form.low, "ct"), fromDisplay(form.vat, "%")];
    if ([standard, high, low, vat].some((value) => value === undefined || value === null || value < 0)) {
      this._error = t("Bitte Standard-, Hoch- und Niedrigtarif in ct/kWh und die Mehrwertsteuer in % eingeben.");
      return;
    }
    if (form.windows.some((window) => !window.start || !window.end || !window.quarters.length)) {
      this._error = t("Jedes Zeitfenster braucht Beginn, Ende und mindestens ein Quartal.");
      return;
    }
    const fees = { standard_ct: standard, high_ct: high, low_ct: low, vat_pct: vat, since: form.since || null, windows: form.windows };
    if (await this._saveTariff({ ...tariff, grid_fees: fees })) this._gridFeeEdit = undefined;
  }

  /**
   * Time-variable grid fees (Germany: section 14a EnWG, module 3), as on the grid operator's price sheet:
   * three levels, and the daily windows of the high and the low one per quarter of the year.
   */
  _renderGridFees(tariff) {
    const saved = tariff.grid_fees ?? null;
    if (!saved && !this._gridFeeEdit) {
      return html`<div class="actions">
        <button class="secondary" @click=${() => { this._gridFeeEdit = this._gridFeeForm(null); }}>${t("Zeitvariables Netzentgelt eintragen (§ 14a EnWG, Modul 3) …")}</button>
      </div>`;
    }
    const form = this._gridFeeEdit ?? this._gridFeeForm(saved);
    // From the form as it is now, not as it was drawn: two changes before the next drawing both count
    const now = () => this._gridFeeEdit ?? form;
    const set = (change) => { this._gridFeeEdit = { ...now(), ...change }; };
    const setWindow = (index, change) => set({ windows: now().windows.map((window, at) => (at === index ? { ...window, ...change } : window)) });
    const price = (key, label) => html`<label class="field">
      <span class="field-label">${label}</span>
      <span class="input-unit"><input inputmode="decimal" .value=${form[key]} @input=${(e) => set({ [key]: e.target.value })}><span class="muted">ct/kWh</span></span>
    </label>`;
    return html`
      <div class="device-title">${t("Zeitvariables Netzentgelt (§ 14a EnWG, Modul 3)")}</div>
      <p class="small muted help">${t("Für steuerbare Verbrauchseinrichtungen mit Modul 3: Der Netzbetreiber nennt drei Netzentgelte (Standard-, Hoch- und Niedrigtarif) und die Zeitfenster dazu, je Quartal. Dein Bezugspreis enthält den Standardtarif; in den Zeitfenstern rechnet Sunflow den Unterschied dazu, mit Mehrwertsteuer. Die Werte stehen im Preisblatt deines Netzbetreibers (meist netto). Nicht eintragen, wenn dein Anbieter die Zeitfenster schon in seinen Preis einrechnet.")}</p>
      <div class="fields">
        ${price("standard", t("Standardtarif"))}
        ${price("high", t("Hochtarif"))}
        ${price("low", t("Niedrigtarif"))}
        <label class="field">
          <span class="field-label">${t("Mehrwertsteuer")}</span>
          <span class="input-unit"><input inputmode="decimal" .value=${form.vat} @input=${(e) => set({ vat: e.target.value })}><span class="muted">%</span></span>
        </label>
        <label class="field">
          <span class="field-label">${t("Gilt seit")}</span>
          <input type="date" .value=${form.since} @change=${(e) => set({ since: e.target.value })}>
        </label>
      </div>
      ${form.windows.map((window, index) => html`<div class="fields">
        <label class="field">
          <span class="field-label">${t("Von")}</span>
          <input type="time" step="900" .value=${window.start} @change=${(e) => setWindow(index, { start: e.target.value.slice(0, 5) })}>
        </label>
        <label class="field">
          <span class="field-label">${t("Bis")}</span>
          <input type="time" step="900" .value=${window.end} @change=${(e) => setWindow(index, { end: e.target.value.slice(0, 5) })}>
        </label>
        <label class="field">
          <span class="field-label">${t("Tarif")}</span>
          <select @change=${(e) => setWindow(index, { level: e.target.value })}>
            <option value="high" ?selected=${window.level === "high"}>${t("Hochtarif")}</option>
            <option value="low" ?selected=${window.level === "low"}>${t("Niedrigtarif")}</option>
          </select>
        </label>
        <div class="field">
          <span class="field-label">${t("Quartale")}</span>
          <span>${[1, 2, 3, 4].map((quarter) => html`<label class="inline"><input type="checkbox" .checked=${window.quarters.includes(quarter)}
            @change=${(e) => setWindow(index, { quarters: [1, 2, 3, 4].filter((q) => (q === quarter ? e.target.checked : now().windows[index].quarters.includes(q))) })}> Q${quarter}</label> `)}</span>
        </div>
        <button class="secondary" @click=${() => set({ windows: now().windows.filter((_, at) => at !== index) })}>${t("Entfernen")}</button>
      </div>`)}
      <div class="actions">
        <button class="secondary" @click=${() => set({ windows: [...now().windows, { start: "17:00", end: "20:00", level: "high", quarters: [1, 2, 3, 4] }] })}>${t("Zeitfenster hinzufügen")}</button>
        <button class="ok" ?disabled=${this._gridFeeEdit === undefined} @click=${() => this._saveGridFees(tariff, now())}>${t("Netzentgelte speichern")}</button>
        ${saved
          ? html`<button class="secondary" @click=${async () => { if (await this._saveTariff({ ...tariff, grid_fees: null })) this._gridFeeEdit = undefined; }}>${t("Zeitvariables Netzentgelt entfernen")}</button>`
          : html`<button class="secondary" @click=${() => { this._gridFeeEdit = undefined; }}>${t("Abbrechen")}</button>`}
      </div>
      ${form.windows.length ? nothing : html`<div class="alert warn">⚠ ${t("Ohne Zeitfenster ändert sich nichts am Preis.")}</div>`}
    `;
  }

  /** Exchange prices: what comes on top until it is the price paid. */
  _renderSurcharges(tariff) {
    const edit = this._surchargeEdit ?? {};
    const set = (key, value) => (this._surchargeEdit = { ...edit, [key]: value });
    return html`
      <p class="small muted help">${t("Diese Quelle liefert den reinen Börsenpreis. Für die Planung zählt, was du zahlst: Börsenpreis plus Netzentgelt, Umlagen und Gebühr des Anbieters, darauf die Mehrwertsteuer. Die Werte stehen auf deiner Rechnung bzw. im Preisblatt des Anbieters.")}</p>
      <div class="fields">
        <label class="field">
          <span class="field-label">${t("Aufschlag netto")}</span>
          <span class="input-unit">
            <input inputmode="decimal" placeholder=${t("z. B. 17,5")}
              .value=${edit.exchange_surcharge_ct ?? toDisplay(tariff.exchange_surcharge_ct, "ct")}
              @input=${(e) => set("exchange_surcharge_ct", e.target.value)}>
            <span class="muted">ct/kWh</span>
          </span>
        </label>
        <label class="field">
          <span class="field-label">${t("Mehrwertsteuer")}</span>
          <span class="input-unit">
            <input inputmode="decimal" placeholder="19"
              .value=${edit.exchange_vat_pct ?? toDisplay(tariff.exchange_vat_pct, "%")}
              @input=${(e) => set("exchange_vat_pct", e.target.value)}>
            <span class="muted">%</span>
          </span>
        </label>
      </div>
      <div class="actions">
        <button class="ok" ?disabled=${this._surchargeEdit === undefined} @click=${() => this._saveSurcharges()}>
          ${t("Aufschläge speichern")}
        </button>
      </div>
      ${tariff.exchange_surcharge_ct == null
        ? html`<div class="alert warn">⚠ ${t("Ohne Aufschläge plant Sunflow mit dem Börsenpreis allein – Netzbezug erscheint viel zu günstig.")}</div>`
        : nothing}
    `;
  }

  _renderPriceSummary(points) {
    const now = points[0];
    const min = Math.min(...points.map((p) => p.price));
    const firstMin = points.findIndex((p) => p.price === min);
    let lastMin = firstMin;
    while (lastMin + 1 < points.length && points[lastMin + 1].price === min) lastMin += 1;
    const window = `${weekdayTime(points[firstMin].start)}–${timeOnly(points[lastMin].end)}`;
    return html`
      <div class="tiles">
        <div class="tile"><div class="small muted">${t("Jetzt")}</div><div class="value">${formatCt(now.price)}</div></div>
        <div class="tile"><div class="small muted">${t("Günstigster Preis")}</div><div class="value">${formatCt(min)}</div>
          <div class="small muted">${window}</div></div>
        <div class="tile"><div class="small muted">${t("Höchster Preis")}</div>
          <div class="value">${formatCt(Math.max(...points.map((p) => p.price)))}</div></div>
      </div>
    `;
  }

  _renderForecastSource(sources) {
    const devices = this._activeDevices;
    const plants = devices.filter((d) => (this._capabilitiesByHaDevice[d.ha_device_id] ?? []).includes("pv"));
    // Color follows the plane (its position among all planes), never its rank in the chart
    const colorOf = (plane) => {
      const index = sources.forecast_planes.findIndex((p) => p.source === plane.source && p.ref === plane.ref);
      return index >= 0 && index < SERIES_COLORS.length ? SERIES_COLORS[index] : UNASSIGNED_COLOR;
    };
    const series = (this._forecastSeries?.planes ?? []).map((p) => ({
      name: `${FORECAST_SOURCES[p.source] ?? p.source} · ${p.name}`,
      plant: p.plant,
      color: colorOf(p),
      points: p.points,
      kwh: p.points.reduce((s, x) => s + (x.power * (new Date(x.end) - new Date(x.start))) / 3600_000, 0) / 1000,
    }));
    return html`
      <section class="device">
        <div class="device-title">${t("PV-Prognose")}</div>
        ${sources.forecast_planes.length === 0
          ? html`<p class="muted">${t("Keine Prognose gefunden. Unterstützt werden Solcast und Forecast.Solar.")}</p>`
          : html`
              <p class="small muted help">${t("Ordne jede Prognosefläche der Anlage zu, deren Module dort liegen. Gibt es eine Dachfläche bei mehreren Anbietern, verwende sie nur einmal – sonst wird sie doppelt gezählt.")}</p>
              <div class="fields">
                ${sources.forecast_planes.map(
                  (plane) => html`
                    <div class="field">
                      <span class="field-label">${FORECAST_SOURCES[plane.source] ?? plane.source} · ${plane.name}${plane.capacity_kw ? ` (${formatValue(plane.capacity_kw * 1000, "W")})` : ""}</span>
                      <span class="small muted">${plane.today_kwh !== null ? t("heute {energy} kWh", { energy: toDisplay(Math.round(plane.today_kwh * 10) / 10, "kWh") }) : t("keine Tagesprognose lesbar")}</span>
                      <span class="input-unit">
                        <input aria-label=${t("Name der Fläche")} placeholder=${plane.detected_name} .value=${plane.custom_name ?? ""}
                          @change=${(e) => this._renamePlane(plane, e.target.value)}>
                      </span>
                      <sf-picker label=${t("Anlage für {name}", { name: plane.name })} hide-values empty-label=${t("nicht verwenden")}
                        .value=${plane.device_id ?? ""} .options=${plants.map((p) => ({ value: p.id, label: p.name }))}
                        @change=${(e) => this._assignPlane(plane, e.detail.value)}></sf-picker>
                      ${this._renderPlaneStrings(plane, sources.pv_strings ?? [])}
                    </div>
                  `,
                )}
              </div>
            `}
        ${series.length
          ? html`
              <figure>
                <figcaption class="small muted">${t("PV-Prognose nächste 48 h je Fläche (gestapelt)")}</figcaption>
                <div class="legend">
                  ${series.map(
                    (s) => html`<span class="legend-item"><span class="swatch" style="background:${s.color}"></span>
                      ${s.name} → ${s.plant} · ${decimal(s.kwh.toFixed(1))} kWh</span>`,
                  )}
                </div>
                ${forecastChart(series, t("PV-Prognose je Fläche"))}
              </figure>
            `
          : nothing}
      </section>
    `;
  }

  _renderDeviceTest() {
    const devices = this._testableDevices;
    return html`
      <div class="heading">
        <h1>${t("Gerätetest")}</h1>
        <p class="muted help">${t("Ein kurzer Test prüft, ob die Steuerung beim Wechselrichter ankommt und die Vorzeichen stimmen. Danach geht der Speicher zurück auf Eigenverbrauch.")}</p>
      </div>
      ${devices.length === 0
        ? html`<p class="muted">${t("Kein steuerbares Gerät übernommen – für reine PV-Wechselrichter ist kein Test nötig.")}</p>`
        : devices.map((d) => this._renderDeviceTestCard(d))}
    `;
  }

  _renderDeviceTestCard(device) {
    const test = this._tests[device.id];
    const running = test?.running;
    const confirmed = this._testConfirm.has(device.id);
    const passedAt = device.test_passed_at ? new Date(device.test_passed_at) : null;
    return html`
      <section class="device">
        <div class="device-head">
          <div>
            <div class="device-title">${device.name}</div>
            <div class="muted small">${t("Profil {profile}", { profile: device.profile })}</div>
          </div>
          ${passedAt ? html`<span class="chip ok">✓ ${t("Bestanden {time}", { time: weekdayTime(passedAt.toISOString()) })}</span>` : nothing}
        </div>
        ${running ? nothing : this._renderTestPlan(device, confirmed)}
        ${test ? this._renderTestProgress(device, test) : nothing}
      </section>
    `;
  }

  _renderTestPlan(device, confirmed) {
    return html`
      <ol class="plan small">
        <li>${t("Ausgangszustand 20 s messen (nur lesen).")}</li>
        <li>${t("Falls nötig in den Steuermodus des Wechselrichters schalten (einmaliger Flash-Schreibzugriff).")}</li>
        <li>${t("Je nach Zustand 60 s lang Laden oder Entladen begrenzen oder sperren, oder mit 500 W laden bzw. entladen (Geräte ohne einstellbare Leistung: mit voller Leistung). Je nach Gerät stehen die Werte im RAM oder im Flash.")}</li>
        <li>${t("Prüfen, ob die Batterie dem Befehl in der erwarteten Richtung folgt.")}</li>
        <li>${t("Zurück auf Eigenverbrauch, ggf. zurück in den vorherigen Modus, 30 s beobachten. Bei Abbruch oder Fehler wird sofort zurückgesetzt.")}</li>
      </ol>
      <label class="inline confirm">
        <input type="checkbox" .checked=${confirmed}
          @change=${(e) =>
            (this._testConfirm = e.target.checked
              ? new Set([...this._testConfirm, device.id])
              : this._without(this._testConfirm, device.id))}>
        ${t("Automationen anderer Systeme, die dieselben Werte schreiben, sind pausiert.")}
      </label>
      <div class="actions">
        <button class="primary" ?disabled=${!confirmed} @click=${() => this._startTest(device)}>
          ${t("Test starten (schreibt in den Wechselrichter)")}
        </button>
      </div>
    `;
  }

  _renderTestProgress(device, test) {
    const phases = ["baseline", "command", "restore", "verify_restore"];
    const current = phases.indexOf(test.phase);
    const finished = !test.running;
    const passed = test.phase === "done" && test.control_works && test.sign_correct && test.restored;
    const lastSamples = test.samples.slice(-6);
    const result = (ok, good, bad) =>
      ok === null ? nothing : html`<li class=${ok ? "ok-text" : "error-text"}>${ok ? "✓" : "✕"} ${ok ? good : bad}</li>`;
    return html`
      <div class="alert ${passed ? "ok" : test.running ? "neutral" : "warn"}" role="status">
        <div><strong>${test.message}</strong></div>
        ${test.expectation ? html`<div class="small">${t("Erwartung: {expectation}", { expectation: test.expectation })}</div>` : nothing}
      </div>
      ${test.running
        ? html`
            <ol class="phases small">
              ${[t("Ausgangszustand"), t("Testbefehl"), t("Zurücksetzen"), t("Beobachten")].map(
                (label, i) => html`<li class=${i < current ? "done" : i === current ? "active" : ""}>${label}</li>`,
              )}
            </ol>
            <div class="actions">
              <button class="secondary" @click=${() => this._abortTest(device)}>${t("Abbrechen und zurücksetzen")}</button>
            </div>
          `
        : nothing}
      ${lastSamples.length
        ? html`<div class="small muted">${t("Batterie zuletzt:")}
            ${lastSamples.map((s) => (s.battery_power === null ? "–" : formatSigned(s.battery_power, "W"))).join(" · ")}
          </div>`
        : nothing}
      ${finished
        ? html`<ul class="results">
            ${result(test.control_works, t("Steuerung wirkt"), t("Batterie folgt dem Befehl nicht"))}
            ${result(test.sign_correct, t("Vorzeichen korrekt (+ = Laden)"), html`${t("Vorzeichen falsch – im Expertenmodus am Gerät unter „Entitäten zuordnen“ die Batterieleistung umkehren")}
              <button class="link" @click=${() => this._setView("setup", "devices", device.ha_device_id)}>${t("Zum Gerät")}</button>`)}
            ${result(test.restored, t("Zurück auf Eigenverbrauch"), t("Zurücksetzen fehlgeschlagen – bitte in HA prüfen!"))}
            ${test.previous_mode
              ? result(
                  test.previous_mode_restored === true,
                  t("Modus zurück auf „{mode}“", { mode: test.previous_mode }),
                  t("Modus nicht zurückgesetzt – bitte in HA auf „{mode}“ stellen!", { mode: test.previous_mode }),
                )
              : nothing}
          </ul>`
        : nothing}
      ${test.error ? html`<div class="alert error">${test.error}</div>` : nothing}
      ${this._advanced && test.calls.length
        ? html`<div class="table-wrap"><table>
            <thead><tr><th>${t("Aktion")}</th><th>${t("Entität")}</th><th>${t("Daten")}</th><th>${t("Status")}</th></tr></thead>
            <tbody>${test.calls.map(
              (c) => html`<tr><td class="mono">${c.service}</td><td class="mono">${c.entity_id}</td>
                <td class="mono">${JSON.stringify(c.data)}</td><td>${c.status}</td></tr>`,
            )}</tbody>
          </table></div>`
        : nothing}
    `;
  }

  _renderSummary() {
    const summary = this._summary;
    if (summary === null) return html`<h1>${t("Fertig")}</h1><p class="muted">${t("Lade Zusammenfassung …")}</p>`;
    const counts = { error: 0, warning: 0, info: 0 };
    for (const issue of summary.issues) counts[issue.level] += 1;
    const priceName = summary.tariff
      ? (this._sources?.prices.find((p) => p.entity_id === summary.tariff)?.name ?? summary.tariff)
      : summary.fixed_price_ct != null
        ? t("Fester Preis {price} ct/kWh", { price: toDisplay(summary.fixed_price_ct, "ct") })
        : t("keiner – nur Eigenverbrauch");
    return html`
      <div class="heading">
        <h1>${summary.completed ? t("Einrichtung abgeschlossen") : t("Fast fertig")}</h1>
        <p class="muted">
          ${summary.completed
            ? t("Sunflow ist eingerichtet und plant im Hintergrund. Ergebnisse siehst du unter Live, Steuerung und Planung.")
            : counts.error
              ? t("Bitte behebe die markierten Punkte, dann kannst du die Einrichtung abschließen.")
              : t("Prüfe die Übersicht und schließe die Einrichtung ab.")}
        </p>
      </div>
      ${summary.issues.length
        ? html`
            <ul class="issues">
              ${summary.issues.map(
                (i) => html`
                  <li class="alert ${ISSUE_STYLES[i.level].css}">
                    <span>${ISSUE_STYLES[i.level].icon} ${i.message}</span>
                    <button class="link" @click=${() => this._goTo(i.step)}>${t("zu „{area}“", { area: STEPS[stepIndex(i.step)][1] })}</button>
                  </li>
                `,
              )}
            </ul>
          `
        : html`<div class="alert ok">✓ ${t("Alles eingerichtet.")}</div>`}
      <ul class="summary-list">
        ${summary.devices.map(
          (d) => html`
            <li>
              <strong>${d.name}</strong> · ${devicePurpose(d.capabilities)}
              <div class="small muted">${this._summaryDetails(d).join(" · ")}</div>
            </li>
          `,
        )}
        <li>
          <strong>${t("Bezugspreis")}</strong>
          <div class="small muted">${priceName}</div>
        </li>
        <li>
          <strong>${t("PV-Prognose")}</strong>
          <div class="small muted">
            ${summary.forecast_planes.length
              ? summary.forecast_planes.map((p) => `${p.name} → ${p.plant ?? t("nicht zugeordnet")}`).join(" · ")
              : t("keine")}
          </div>
        </li>
      </ul>
      ${this._setupCompleted ? nothing : this._renderLaterAreas()}
      ${summary.completed
        ? html`<div class="actions"><span class="chip ok">✓ ${t("Abgeschlossen")}</span>
            <button class="primary" @click=${() => this._setView("live")}>${t("Zu Live")}</button></div>`
        : html`<div class="actions">
            <button class="ok" ?disabled=${!summary.can_complete} @click=${() => this._completeSetup()}>
              ${t("Einrichtung abschließen")}
            </button>
            ${counts.warning ? html`<span class="small muted">${t("{count} Hinweise kannst du auch später erledigen.", { count: counts.warning })}</span>` : nothing}
          </div>`}
    `;
  }

  /** During the first setup: the areas that wait for later, each a link. */
  _renderLaterAreas() {
    const later = STEPS.map(([key, label], i) => [key, label, i]).filter(([key]) => !FIRST_STEPS.includes(key));
    return html`<div class="later">
      <strong>${t("Später, wenn du sie brauchst")}</strong>
      <p class="small muted">${t("Diese Bereiche gehören nicht zur ersten Einrichtung; nach dem Abschluss stehen sie unter Einstellungen:")}</p>
      <div class="later-links">${later.map(([, label, i]) => html`<button class="link" @click=${() => this._goTo(i)}>${label}</button>`)}</div>
    </div>`;
  }

  _summaryDetails(device) {
    const details = [];
    const p = device.parameters;
    if (p.capacity_wh) details.push(`${toDisplay(p.capacity_wh, "Wh")} kWh`);
    if (p.min_soc !== undefined) details.push(t("min. {value}", { value: formatValue(p.min_soc, "%") }));
    if (p.max_charge) details.push(t("Laden ≤ {value}", { value: formatValue(p.max_charge, "W") }));
    if (p.max_discharge) details.push(t("Entladen ≤ {value}", { value: formatValue(p.max_discharge, "W") }));
    if (device.feed_in) {
      const rate = device.feed_in.rate_ct_per_kwh;
      details.push(`${FEED_IN_MODELS[device.feed_in.model]}${rate !== null ? ` ${toDisplay(rate, "ct")} ct/kWh` : ""}`);
    }
    if (device.measured_by) details.push(t("gemessen von {name} (PV extern)", { name: device.measured_by }));
    if (device.overrides.length) details.push(t("{count} angepasste Rollen", { count: device.overrides.length }));
    details.push(t("Profil {profile}", { profile: device.profile }));
    return details;
  }

  _renderComponents(device) {
    return html`
      <div class="small muted">
        ${t("Komponenten: {list}", { list: device.components.map((c) => `${c.name} (${c.model ?? "?"})`).join(", ") })}
      </div>
    `;
  }

  static styles = [uiSheet, toggleSheet, css`
    /* The room for the bottom bar on a phone lies within the screen height, not below it */
    :host { display: block; min-height: 100vh; box-sizing: border-box; --sf-sticky-top: 68px; }
    /* Below the menu bar at the top; a menu on the left leaves the top free */
    :host([menu="left"]) { --sf-sticky-top: 16px; }
    /* The column of explanations: fixed at the right on wide screens, else coming in when one is tapped */
    .help-column {
      position: fixed; z-index: 11; top: 0; right: 0; bottom: 0; width: var(--sf-help-width); overflow-y: auto;
      display: flex; flex-direction: column; gap: 18px; padding: 16px 18px;
      background: var(--sf-surface); border-left: 1px solid var(--sf-border); font-size: 14px; line-height: 1.5;
    }
    .help-column h3 { margin: 0 0 6px; font-size: 14px; }
    .help-column p { margin: 0 0 8px; }
    .hc-head { display: flex; align-items: center; justify-content: space-between; }
    .hc-close { border: 0; background: none; font-size: 22px; line-height: 1; cursor: pointer; color: var(--sf-muted); }
    .hc-text { padding: 12px 14px; border-radius: var(--sf-radius); background: var(--sf-primary-bg); }
    .hc-intro p, .hc-hint { color: var(--sf-muted); }
    .hc-hint { font-size: 13px; }
    @media (min-width: 1280px) {
      :host([help-column]) { padding-right: var(--sf-help-width); }
      .hc-close { display: none; }
    }
    @media (max-width: 1279px) {
      .help-column { transform: translateX(105%); transition: transform var(--sf-fast); box-shadow: var(--sf-shadow-lg); }
      .help-column.open { transform: none; }
    }
    @media (max-width: 700px) {
      .help-column {
        top: auto; left: 0; width: auto; max-height: 60vh; bottom: calc(60px + env(safe-area-inset-bottom));
        border-left: 0; border-top: 1px solid var(--sf-border); border-radius: 16px 16px 0 0; transform: translateY(110%);
      }
    }
    @media (prefers-reduced-motion: reduce) { .help-column { transition: none; } }
    /* The menu as a column on the left (sf-app-header): the pages start right of it */
    @media (min-width: 701px) {
      :host([menu="left"]) { padding-left: var(--sf-sidebar-width); }
      :host([menu="left"][collapsed]) { padding-left: var(--sf-rail-width); }
      /* Both menus on the left: the areas stand in the column of the main menu */
      :host([tree]) .layout > .sidebar { display: none; }
    }
    * { box-sizing: border-box; }
    button { font: inherit; color: inherit; }
    h1 { margin: 0; font-size: 20px; line-height: 1.25; }
    p { margin: 0; }
    .muted { color: var(--sf-muted); }
    .small { font-size: 13px; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }


    .layout {
      max-width: 1240px; margin: 0 auto; padding: 16px;
      display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-start;
      animation: enter 0.2s ease-out;
    }
    /* The areas as a column: the page stays in the middle with the column at its left edge (128px, half of the column
       and the gap, further left than both centred together); without the room for it both move right as far as needed */
    @media (min-width: 701px) { :host(:not([tree])) .layout.beside:not(:has(sunflow-site[editing])) { margin-left: max(0px, (100% - 1240px) / 2 - 128px); } }
    /* Editing the property takes all the width there is */
    .layout:has(sunflow-site[editing]) { max-width: none; }
    /* The areas as a bar above the page: as wide as the content, wider where the areas need it and the window has room */
    .subtabs {
      position: relative; width: max-content; margin: 0 auto;
      min-width: min(100% - 32px, 1208px); max-width: calc(100% - 32px);
    }
    /* Every area in view: what does not fit goes to a next line (a phone scrolls one line, with arrows) */
    .subtabs nav {
      display: flex; flex-wrap: wrap; gap: 2px; padding: 4px;
      background: color-mix(in srgb, var(--sf-surface) 92%, transparent); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
      border: 1px solid var(--sf-border); border-radius: var(--sf-radius);
    }
    @media (max-width: 700px) {
      .subtabs { width: auto; min-width: 0; max-width: none; margin: 0 8px; }
      .subtabs nav { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
    }
    /* Both menus at the top: the areas belong to the main menu (sf-app-header) */
    @media (min-width: 701px) { :host(:is([dropdown], [row])) .subtabs:not(.steps) { display: none; } }
    .subtabs .step { width: auto; flex: none; min-height: 38px; padding: 4px 12px; white-space: nowrap; gap: 8px; }
    /* Closer together before a next line begins */
    @media (min-width: 701px) and (max-width: 1520px) { .subtabs .step { padding: 4px 8px; } }
    /* The bar and, below it, the third level stay in view together */
    .subtabs-wrap { position: sticky; top: var(--sf-sticky-top); z-index: 2; display: flex; flex-direction: column; margin-top: 16px; }
    /* The third level (devices of "Geräte"): below its entry in a column, else a row of its own */
    .children { display: flex; flex-direction: column; gap: 1px; margin: 0 0 6px 22px; padding-left: 8px; border-left: 1px solid var(--sf-border); }
    .child {
      display: flex; align-items: center; gap: 6px; width: 100%; min-height: 34px; padding: 4px 8px; border: 0; border-radius: 8px;
      background: transparent; cursor: pointer; text-align: left; font-size: 13px; color: var(--sf-muted);
    }
    .child:hover { color: var(--sf-text); background: var(--sf-subtle); }
    .child.active { color: var(--sf-primary-text); font-weight: 600; background: var(--sf-primary-bg); }
    .child-done { color: var(--sf-ok); font-weight: 700; }
    .child-group { padding: 8px 8px 2px; font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--sf-muted); }
    .children-row {
      display: none; gap: 2px; padding: 4px; overflow-x: auto; scrollbar-width: none;
      background: var(--sf-surface); border: 1px solid var(--sf-border); border-radius: var(--sf-radius);
    }
    .subtabs-wrap .children-row { display: flex; flex-wrap: wrap; width: calc(100% - 32px); max-width: 1208px; margin: 6px auto 0; }
    /* Without the bar (its areas belong to the main menu) the row stands alone below the menu */
    @media (min-width: 701px) {
      :host(:is([dropdown], [row])) .subtabs:not(.steps) + .children-row { margin-top: 0; }
      :host(:is([dropdown], [row])) .subtabs-wrap:not(:has(.steps, .children-row)) { display: none; }
    }
    .children-row .child { width: auto; flex: none; white-space: nowrap; }
    .children-row .child-group { display: none; }
    /* Devices as rows: one line each, opening the device's page */
    .device-rows { display: flex; flex-direction: column; border: 1px solid var(--sf-border); border-radius: var(--sf-radius); overflow: hidden; }
    .device-row {
      display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 14px; border: 0; border-top: 1px solid var(--sf-border);
      background: var(--sf-surface); cursor: pointer; text-align: left; font: inherit; color: inherit;
    }
    .device-row:first-child { border-top: 0; }
    .device-row:hover { background: var(--sf-subtle); }
    .device-row.choose { cursor: default; }
    .device-row input { width: 18px; height: 18px; flex: none; }
    .row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
    .row-go { color: var(--sf-muted); font-size: 20px; }
    .link.back { align-self: flex-start; }
    .subtabs .dot { width: 22px; height: 22px; font-size: 12px; }
    /* A page opened from the menu comes in softly */
    @keyframes enter { from { opacity: 0; transform: translateY(4px); } }
    @media (prefers-reduced-motion: reduce) { .layout { animation: none; } }
    /* Next to the page (wide windows) the areas stay in view while a long page scrolls */
    @media (min-width: 880px) {
      .sidebar { position: sticky; top: var(--sf-sticky-top); }
      .sidebar nav { max-height: calc(100vh - 100px); overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; }
    }
    /* Fixed width: long step names must not squeeze the switch below */
    .sidebar { flex: 0 0 240px; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
    .nav-more { display: none; }
    /* Phones have no search in the menu bar: it opens from here */
    .find { display: none; }
    @media (max-width: 700px) {
      .find {
        display: flex; align-items: center; gap: 8px; min-height: 40px; padding: 0 12px; margin-bottom: 4px; cursor: pointer;
        border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-muted); font-size: 14px;
      }
      .find svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; }
    }
    .sidebar nav {
      background: var(--sf-surface);
      border: 1px solid var(--sf-border); border-radius: var(--sf-radius); padding: 8px;
    }
    @media (hover: hover) { .step:hover:not(.active) { background: var(--sf-subtle); } }
    .step {
      display: flex; align-items: center; gap: 12px; width: 100%; min-height: 44px; padding: 6px 10px;
      border: 0; border-radius: 8px; background: transparent; cursor: pointer; text-align: left; font-size: 14px;
    }
    .step.active { background: var(--sf-primary-bg); color: var(--sf-primary-text); font-weight: 600; }
    .dot {
      flex: none; width: 26px; height: 26px; border-radius: 13px; display: flex; align-items: center; justify-content: center;
      font-size: 13px; font-weight: 600; background: var(--sf-neutral-bg); color: var(--sf-neutral-text);
    }
    .step.active .dot { background: var(--sf-primary); color: var(--sf-on-primary); }
    .dot.done { background: var(--sf-ok); color: var(--sf-on-ok); }

    /* No frame around the content: on small screens every pixel of width counts */
    main { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: 16px; }
    /* Phones: the switches at the right of the area's title, which follows them (it is the first line of every area) */
    main > sf-display-toggles[placement="title"] { align-self: flex-end; height: 40px; margin: -8px 0 -48px; position: relative; z-index: 1; }
    @media (max-width: 700px) { main > h1, main > .heading-row h1 { padding-right: 96px; } }
    @media (max-width: 700px) {
      /* Room for the menu bar at the bottom (sf-app-header); nothing stands above the page */
      :host { padding-bottom: calc(68px + env(safe-area-inset-bottom)); --sf-sticky-top: 0px; }
      .layout { padding: 6px 8px; gap: 8px; }
      .restore-banner { margin: 8px 8px 0; }
      /* Steps as a compact row; during the first setup only the current one shows its name next
         to the numbers, afterwards (no numbers) all names, scrolling sideways */
      .sidebar { flex: 0 0 100%; }
      .sidebar nav { display: flex; align-items: center; gap: 4px; overflow-x: auto; min-width: 0; padding: 4px; }
      .step { width: auto; flex: none; min-height: 40px; padding: 4px 6px; white-space: nowrap; }
      .step:not(.active) .dot + span { display: none; }
      .nav-wrap:not(.subtabs) { position: relative; }
      /* Arrows over the edges: more areas to swipe to */
      .nav-more {
        display: flex; position: absolute; top: 1px; bottom: 1px; z-index: 1; width: 36px; align-items: center;
        justify-content: center; border: 0; padding: 0; cursor: pointer; font-size: 26px; line-height: 1;
        color: var(--sf-primary);
      }
      /* The third level as a row below the areas */
      .children { display: none; }
      .children-row { display: flex; margin-top: 4px; }
      .subtabs-wrap { margin-top: 6px; }
      .subtabs-wrap .children-row { flex-wrap: nowrap; width: auto; margin: 4px 8px 0; }
      .nav-more.left { left: 1px; border-radius: 12px 0 0 12px; background: linear-gradient(to right, var(--sf-surface) 60%, transparent); }
      .nav-more.right { right: 1px; border-radius: 0 12px 12px 0; background: linear-gradient(to left, var(--sf-surface) 60%, transparent); }
    }
    .heading { display: flex; flex-direction: column; gap: 6px; }
    /* The first setup: where in it, and how far */
    .first-setup { display: flex; flex-direction: column; gap: 6px; }
    .progress { height: 6px; border-radius: 3px; background: var(--sf-subtle); overflow: hidden; }
    .progress i { display: block; height: 100%; border-radius: 3px; background: var(--sf-primary); transition: width var(--sf-fast); }
    .later { display: flex; flex-direction: column; gap: 6px; padding: 12px 14px; border-radius: var(--sf-radius); background: var(--sf-subtle); }
    .later-links { display: flex; flex-wrap: wrap; gap: 6px 14px; }

    .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
    .card {
      display: flex; flex-direction: column; justify-content: flex-start; gap: 8px; align-items: flex-start; text-align: left; width: 100%;
      padding: 14px 16px; border-radius: 10px; cursor: pointer; border: 1px solid var(--sf-border);
      background: var(--sf-surface); margin: 1px;
    }
    .card.selected { border: 2px solid var(--sf-primary); background: var(--sf-primary-bg); margin: 0; }
    .card:disabled { cursor: default; opacity: .85; }
    .card-head { display: flex; justify-content: space-between; gap: 8px; width: 100%; }
    .card-title { font-weight: 600; }
    .model { font-size: 14px; }
    .check {
      flex: none; width: 22px; height: 22px; border-radius: 6px; display: flex; align-items: center; justify-content: center;
      border: 1.5px solid var(--sf-muted); font-size: 14px; font-weight: 700;
    }
    .check.on { background: var(--sf-primary); border-color: var(--sf-primary); color: var(--sf-on-primary); }

    .chip {
      display: inline-block; flex: none; align-self: flex-start; line-height: 1.4;
      font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 12px;
    }
    .chip.ok { background: var(--sf-ok-bg); color: var(--sf-ok-text); }
    .chip.warn { background: var(--sf-warn-bg); color: var(--sf-warn-text); }
    .chip.neutral { background: var(--sf-neutral-bg); color: var(--sf-neutral-text); }

    .device {
      border: 1px solid var(--sf-border); border-radius: 10px; padding: 18px;
      display: flex; flex-direction: column; gap: 14px;
    }
    .device-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; align-items: center; }
    .device-title { font-weight: 600; font-size: 16px; display: block; }
    .facts { display: flex; flex-direction: column; gap: 10px; border-top: 1px solid var(--sf-border); padding-top: 14px; }
    .device-sub { display: block; }
    .device-toggle { display: flex; gap: 8px; align-items: flex-start; border: 0; background: none; padding: 0; cursor: pointer; text-align: left; }
    .caret { width: 14px; color: var(--sf-muted); line-height: 22px; }
    .device-chips { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .device.compact { padding: 12px 18px; gap: 6px; }
    .device.off { opacity: .65; }
    .summary { color: var(--sf-muted); padding-left: 22px; }
    .category {
      font-size: 16px; margin: 22px 0 2px; padding-bottom: 6px; font-weight: 600; color: var(--sf-text);
      border-bottom: 2px solid var(--sf-border);
    }
    .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; }
    .tile { background: var(--sf-subtle); border-radius: 8px; padding: 10px 12px; }
    .tile.missing { outline: 1px dashed var(--sf-warn-text); }
    .tile .value { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
    .tile .value.text { font-size: 15px; padding-top: 4px; }


    .editor { display: flex; flex-direction: column; gap: 10px; padding: 14px; background: var(--sf-subtle); border-radius: 8px; }
    .editor-head { display: flex; flex-wrap: wrap; gap: 10px; justify-content: space-between; align-items: center; }
    .editor-title { font-weight: 600; }
    .editor .table-wrap { background: var(--sf-surface); }
    tr.overridden td:first-child { box-shadow: inset 3px 0 0 var(--sf-warn-text); }
    select {
      font: inherit; font-size: 13px; min-height: 36px; max-width: 100%; padding: 0 8px;
      border: 1px solid var(--sf-border-strong); border-radius: 6px; background: var(--sf-surface); color: var(--sf-text);
    }
    .inline { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; cursor: pointer; }
    .inline input { width: 18px; height: 18px; }
    .choices { display: flex; flex-wrap: wrap; gap: 6px 16px; }
    .inline.wrap { white-space: normal; }
    .nowrap { white-space: nowrap; }
    td .chip { margin-left: 6px; }

    .fields { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; }
    .field { display: flex; flex-direction: column; gap: 6px; font-size: 13px; }
    /* A field with buttons next to its input needs the room of two */
    .field.span2 { grid-column: span 2; }
    @media (max-width: 600px) {
      .field.span2 { grid-column: auto; }
      .field.span2 .input-unit { flex-wrap: wrap; }
    }
    .vehicle-soc { margin: 10px 0; max-width: 520px; }
    .field.wide { max-width: 520px; }
    .field-label { font-weight: 500; }
    .field select { min-height: 44px; font-size: 14px; }
    .input-unit { display: flex; align-items: center; gap: 8px; }
    .input-unit input {
      flex: 1; min-width: 0; min-height: 44px; padding: 0 12px; font: inherit; font-size: 15px;
      border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    .input-unit input.short { flex: none; width: 64px; }
    .ok-text { color: var(--sf-ok-text); }
    .link {
      border: 0; background: none; padding: 0; color: var(--sf-primary-text); text-decoration: underline;
      cursor: pointer; font-size: 13px;
    }
    .tile.total { background: var(--sf-primary-bg); }

    figure { margin: 0; display: flex; flex-direction: column; gap: 6px; }
    .chart { width: 100%; height: auto; display: block; }
    .chart .grid { stroke: var(--sf-border); stroke-width: 1; }
    .chart .axis { fill: var(--sf-muted); font-size: 11px; }
    .chart .hit { fill: transparent; }
    .chart .hit:hover { fill: var(--sf-text); fill-opacity: 0.06; }
    .legend { display: flex; flex-wrap: wrap; gap: 16px; font-size: 13px; }
    .legend-item { display: inline-flex; align-items: center; gap: 6px; }
    .swatch { width: 12px; height: 12px; border-radius: 3px; }

    .issues, .summary-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
    .actions-row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
    .unrecognized summary { cursor: pointer; }
    .unrecognized .summary-list li { display: flex; flex-direction: column; gap: 2px; }
    .issues li { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; align-items: center; }
    .issues .link { color: inherit; }
    .summary-list li { padding: 12px 14px; border: 1px solid var(--sf-border); border-radius: 8px; }
    .flex-settings { border: 1px solid var(--sf-border); border-radius: 8px; padding: 12px 14px; margin: 0; display: flex; flex-direction: column; gap: 12px; }
    .flex-settings legend { padding: 0 6px; }
    .strategy-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 8px; }
    .option {
      display: flex; gap: 10px; align-items: flex-start; padding: 10px 12px; border: 1px solid var(--sf-border);
      border-radius: 8px; cursor: pointer; font-size: 14px;
    }
    .option.selected { border-color: var(--sf-primary); background: var(--sf-primary-bg); }
    .option input { margin-top: 3px; width: 18px; height: 18px; }

    .plan { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 4px; }
    .confirm { white-space: normal; font-size: 14px; }
    .phases { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; }
    .phases li { padding: 4px 10px; border-radius: 12px; background: var(--sf-neutral-bg); color: var(--sf-neutral-text); }
    .phases li.active { background: var(--sf-primary); color: var(--sf-on-primary); }
    .phases li.done { background: var(--sf-ok-bg); color: var(--sf-ok-text); }
    .results { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; font-weight: 500; }
    /* Amber for hints, red only for failures */
    .warn-text { color: var(--sf-warn-text); }
    .error-text { color: var(--sf-error-text); }

    .table-wrap { overflow-x: auto; border: 1px solid var(--sf-border); border-radius: 8px; }
    table { border-collapse: collapse; width: 100%; min-width: 640px; font-size: 13px; }
    th { text-align: left; font-weight: 600; background: var(--sf-subtle); padding: 8px 10px; }
    td { padding: 6px 10px; border-top: 1px solid var(--sf-border); vertical-align: top; }

    .actions, .footer { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    /* Removing sits apart from taking over */
    .actions .remove { margin-left: auto; }
    .footer { border-top: 1px solid var(--sf-border); padding-top: 18px; }
    .spacer { flex: 1; }
    /* button.ok: chips and alerts have an "ok" state too and must not get the button's size */
    .primary, .secondary, button.ok {
      min-height: 44px; padding: 0 20px; border-radius: 8px; cursor: pointer; font-weight: 600;
    }
    .steps { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px; }
    .step-power { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
    .plane-strings { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: center; }
    .manual-item { display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between; align-items: center; }
    .item-actions { display: flex; gap: 8px; }
    /* Its own block below name and actions, with its own buttons */
    .manual-item .charger { flex-basis: 100%; border-top: 1px solid var(--sf-border); padding-top: 12px; margin-top: 4px; }
    .restore-banner {
      display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between;
      margin: 16px max(16px, calc((100% - 1240px) / 2)) 0; padding: 12px 16px; border-radius: 10px;
      background: var(--sf-warn-bg); color: var(--sf-warn-text); font-size: 14px;
    }
    .restore-banner button { min-height: 40px; padding: 0 16px; border-radius: 8px; cursor: pointer; font: inherit; }
    /* Fingers need about 40 px; with a mouse the compact size stays */
  `];
}

customElements.define("sunflow-app", SunflowApp);
