import { t } from "./i18n.js";

/**
 * The areas of the pages besides the settings: [key, label], the first opens with the page. Each is a page
 * of its own in the address (#/plan/prices), so a reload stays there. The page "Steuerung" adds an area per
 * consumer and per heat pump once it knows them (event "sf-sections" {view, sections}).
 */
export const SECTIONS = {
  control: [
    ["takeover", t("Sunflow steuert")],
    ["battery", t("Hausspeicher")],
    ["priority", t("Priorität")],
    ["log", t("Protokoll")],
    ["settings", t("Geänderte Einstellungen")],
  ],
  plan: [
    ["overview", t("Überblick")],
    ["schedule", t("Geplante Steuerung")],
    ["consumers", t("Steuerbare Verbraucher")],
    ["battery", t("Speicher")],
    ["energy", t("PV & Verbrauch")],
    ["heating", t("Raumheizung")],
    ["costs", t("Kosten & Preise")],
  ],
  analysis: [
    ["recommendations", t("Empfehlungen")],
    ["energy", t("Energiebilanz")],
    ["costs", t("Stromkosten")],
    ["review", t("Rückblick")],
    ["battery", t("Speicher")],
    ["pv", t("PV")],
    ["learning", t("Lernen")],
    ["heat_pump", t("Wärmepumpe")],
    ["technical", t("Technik")],
  ],
  stats: [
    ["overview", t("Verlauf")],
    ["shares", t("Aufteilung")],
    ["groups", t("Verbraucher & Fahrzeuge")],
    ["sessions", t("Ladevorgänge")],
    ["heating", t("Heizen")],
  ],
};

/**
 * The areas this installation has no use for, {page: [area]}. status: api.heatPumpStatus(), null when it could
 * not be read (then nothing is left out). Rooms set up without a heat pump are analysed too.
 */
export function lackingAreas(status) {
  if (!status || status.devices?.length) return {};
  return { plan: ["heating"], stats: ["heating"], ...(status.house ? {} : { analysis: ["heat_pump"] }) };
}

/** Stands in the settings for the areas of all consumers and heat pumps of the page "Steuerung". */
export const DEVICES = "devices";

/** Not an area: among the hidden ones of "Steuerung" it leaves out each device's own log below its controls. */
export const DEVICE_LOG = "device_log";

/** The areas a page is set up with: the fixed ones but those lacking here (lackingAreas), for "Steuerung" with one entry for all its devices. */
export function configurable(view, lacking = {}) {
  if (view !== "control") return SECTIONS[view].filter(([key]) => !lacking[view]?.includes(key));
  const [takeover, battery, ...rest] = SECTIONS.control;
  return [takeover, battery, [DEVICES, t("Verbraucher und Wärmepumpen")], ...rest];
}

/** The entries of a page's submenu as set up, [{name, areas}], with every area in it once: those not named follow one by one. */
export function entriesOf(view, entries = [], lacking = {}) {
  const known = configurable(view, lacking).map(([key]) => key);
  const kept = entries.map(({ name = "", areas }) => ({ name, areas: areas.filter((key) => known.includes(key)) })).filter((entry) => entry.areas.length);
  const named = new Set(kept.flatMap((entry) => entry.areas));
  return entries.length ? [...kept, ...known.filter((key) => !named.has(key)).map((key) => ({ name: "", areas: [key] }))] : known.map((key) => ({ name: "", areas: [key] }));
}

/** What an entry is called: its own name, else its areas. */
export function entryLabel(name, labels) {
  if (name) return name;
  return labels.length > 2 ? t("{first} und {count} weitere", { first: labels[0], count: labels.length - 1 }) : labels.join(" · ");
}

/** Areas not in the menu until the user shows them: whether Sunflow controls is set in the settings. */
const USUALLY_HIDDEN = { control: ["takeover"] };

/** The areas of a page left out of its menu; hidden: {page: [area]} of the display settings. */
export function hiddenOf(view, hidden) {
  return hidden?.[view] ?? USUALLY_HIDDEN[view] ?? [];
}

/** The submenu to show, [{key, label, areas}], from the areas the page has now ([key, label]), the entries set up and the areas
 * hidden; together: the devices of "Steuerung" have one entry instead of one each. */
export function submenuOf(view, all, entries, hidden, together = false) {
  const left = hiddenOf(view, hidden);
  const own = new Set(SECTIONS[view].map(([key]) => key));
  const visible = all.filter(([key]) => !left.includes(own.has(key) ? key : DEVICES));
  // Only areas this installation lacks were left: better all than an empty page
  const sections = visible.length ? visible : all;
  if (!entries?.length && !(together && view === "control")) return sections.map(([key, label]) => ({ key, label, areas: [key] }));
  const labels = new Map(sections);
  const devices = sections.map(([key]) => key).filter((key) => !own.has(key));
  return entriesOf(view, entries).flatMap(({ name, areas }) => {
    // Alone the devices keep an entry each, unless the user wants them on one page
    const alone = areas.length === 1 && areas[0] === DEVICES;
    if (alone && together && devices.length > 1) return [{ key: devices[0], label: t("Verbraucher"), areas: devices }];
    if (alone) return devices.map((key) => ({ key, label: labels.get(key), areas: [key] }));
    const shown = areas.flatMap((key) => (key === DEVICES ? devices : labels.has(key) ? [key] : []));
    return shown.length ? [{ key: shown[0], label: entryLabel(name, shown.map((key) => labels.get(key))), areas: shown }] : [];
  });
}

/** The areas a page shows: those asked for that it has, else its first. */
export function areasOf(sections, wanted) {
  const found = (wanted ?? []).filter((key) => sections.some(([known]) => known === key));
  return found.length ? found : sections.slice(0, 1).map(([key]) => key);
}

/**
 * The areas of the page "Steuerung": the fixed ones, with the home batteries only when there are some, each
 * consumer in the order of priority and each heat pump. data: api.control(), pumps: [{id, name}]; null until read.
 */
export function controlSections(data, pumps) {
  const [takeover, battery, priority, log, settings] = SECTIONS.control;
  return [
    takeover,
    ...(data && !data.strategy.available ? [] : [battery]),
    ...(data ? orderedDevices(data).map((d) => [d.id, d.name]) : []),
    ...(pumps ?? []).map((p) => [p.id, p.name]),
    ...(data && data.priorities.length < 2 ? [] : [priority]),
    log,
    settings,
  ];
}

function orderedDevices(data) {
  const rank = Object.fromEntries(data.priorities.map((p, i) => [p.id, i]));
  return [...data.devices].sort((a, b) => (rank[a.id] ?? 99) - (rank[b.id] ?? 99));
}

/** Tell the shell the areas of a page (the menu shows them). */
export function announceSections(element, view, sections) {
  element.dispatchEvent(new CustomEvent("sf-sections", { detail: { view, sections }, bubbles: true, composed: true }));
}
