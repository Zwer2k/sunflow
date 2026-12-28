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

/** The area to show: the one asked for when the page has it, else its first. */
export function sectionOf(sections, wanted) {
  return sections.some(([key]) => key === wanted) ? wanted : sections[0]?.[0] ?? null;
}

/** Tell the shell the areas of a page (the menu shows them). */
export function announceSections(element, view, sections) {
  element.dispatchEvent(new CustomEvent("sf-sections", { detail: { view, sections }, bubbles: true, composed: true }));
}
