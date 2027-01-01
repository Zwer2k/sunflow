import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import { OPENING_NAMES, floorShort, toldApart } from "./facade-editor.js";
import { icon } from "../lib/site/icons.js";
import { autoOpenings, facing, inBasement, lightOutline, openingOutline, openingSize, wingOwner } from "../lib/site/openings.js";
import { lightColor } from "../lib/site/palette.js";
import { AWNING, PLANNED, awningsIn } from "../lib/site/window-light.js";
import { uiSheet } from "../lib/ui.js";
import { locale, t } from "../lib/i18n.js";

const SIDES = { front: t("vorn"), back: t("hinten"), left: t("links"), right: t("rechts") };
const ROOF_NAMES = { skylight: t("Dachfenster"), dormer: t("Gaube") };
// How deep the glass sits where a window does not say (REVEAL in lib/site/build.js)
const REVEAL = 0.15;
// Settings that change nothing about the light: how things look and are called, what they are wired to, what the yield is worked out from and
// what is inside; an awning is worked out rolled in and out. The windows count apart, by where they are
export const UNLIT = new Set([
  "name", "labels", "plans", "inner_wall", "outer_wall", "outer_walls", "openings", "windows", "blank", "wall_material", "stripes", "entity", "area", "entities", "device", "hub", "shutter", "control", "extension", "route", "port", "entry",
  "plane", "strings", "optimizers", "foreign", "installed", "ref", "power_wp", "current_a", "temp_coefficient", "noct", "first_year_loss", "yearly_loss", "half_cut", "bifacial", "bifaciality",
]);
const [SUMMER, WINTER] = [[5, 6, 7], [11, 0, 1]];
const total = (values) => values.reduce((sum, value) => sum + value, 0);
const number = (value, digits = 0) => value.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
/** How much less light in a case than without, in percent. */
const less = (before, after) => (before > 0 ? Math.max(0, Math.round((1 - after / before) * 100)) : 0);

/** The buildings of a scene whose windows can be looked at: the one energy meets in first, then those with modules. */
export function litBuildings(site) {
  const rank = (object) => (object.hub ? 0 : (object.pv ?? []).length ? 1 : 2);
  return (site?.objects ?? []).filter((object) => object.kind === "building").sort((a, b) => rank(a) - rank(b));
}

/** Where a window is and how it is formed: the same for one of Sunflow's before and after it became the user's own. */
const placeOf = (wing, opening) => JSON.stringify([
  wing, opening.facade ?? "front", opening.floor ?? 0, opening.offset ?? 0, openingSize(opening).sill, openingOutline(opening), lightOutline(opening), opening.reveal ?? REVEAL,
]);

/** The windows in the facades of a building and its wings as they are now, by their place: {key, opening}, the key as the scene gives it to their glass. */
function windowsNow(object) {
  const found = new Map();
  for (const wing of [null, ...(object.wings ?? []).keys()]) {
    const owner = wing === null ? object : wingOwner(object, object.wings[wing]);
    const own = (owner.openings ?? []).map((opening, index) => ({ key: `${index}`, opening }));
    const auto = Object.keys(SIDES).flatMap((side) => autoOpenings(owner, side, wing !== null).map((opening, index) => ({ key: `${side}-${index}`, opening })));
    for (const entry of [...own, ...auto]) if (lightOutline(entry.opening)) found.set(placeOf(wing, entry.opening), entry);
  }
  return found;
}

/** Whether something stands right in front of a window, a garage built onto the wall for example: none of the sky is left. */
const isCovered = (window) => window.sky[0] < 0.005;

/**
 * The light on a building's windows: hours of sun and light of a usual year for each, and what planned
 * modules and awnings take from it. Worked out in the page when asked for, nothing is stored.
 *
 * Event: "tint" {id, values}|null, the windows to colour in the scene.
 */
class SunflowWindowLight extends LitElement {
  static properties = {
    site: { attribute: false },
    // The scene as drawn (sf-site-scene), which works the light out
    scene: { attribute: false },
    location: { attribute: false },
    _id: { state: true },
    _result: { state: true },
    _progress: { state: true },
    _error: { state: true },
    _case: { state: true },
    _chosen: { state: true },
    _tinted: { state: true },
    _shows: { state: true },
    _month: { state: true },
  };

  static styles = [uiSheet, css`
    :host { display: flex; flex-direction: column; gap: 8px; font-size: 12px; }
    :host([hidden]) { display: none; }
    p { margin: 0; color: var(--sf-muted); }
    p.finding { padding: 7px 9px; border-radius: 8px; background: var(--sf-subtle); color: var(--sf-text); }
    select { width: 100%; min-height: 32px; border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); font: inherit; padding: 4px 8px; }
    .wide { display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 36px; }
    progress { width: 100%; height: 10px; accent-color: var(--sf-primary); }
    .check { display: flex; gap: 8px; align-items: center; cursor: pointer; }
    table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
    th { text-align: left; font-weight: 600; color: var(--sf-muted); padding: 3px 4px; border-bottom: 1px solid var(--sf-border); }
    td { padding: 4px; border-bottom: 1px solid var(--sf-border); }
    th:not(:first-child), td:not(:first-child) { text-align: right; white-space: nowrap; }
    tbody tr { cursor: pointer; }
    tr.chosen td { background: var(--sf-primary-bg); }
    .link { border: 0; background: none; padding: 0; color: var(--sf-text); font: inherit; text-align: left; cursor: pointer; }
    .dot { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; box-shadow: inset 0 0 0 1px var(--sf-border); }
    figure { margin: 0; }
    figcaption { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: var(--sf-muted); margin-bottom: 4px; }
    .switch { display: inline-flex; border: 1px solid var(--sf-border); border-radius: 999px; overflow: hidden; flex: none; }
    .switch button { padding: 2px 8px; border: 0; background: var(--sf-surface); color: var(--sf-text); font: inherit; font-size: 11px; cursor: pointer; }
    .switch button[aria-pressed="true"] { background: var(--sf-primary-bg); color: var(--sf-primary-text); }
    svg.chart { width: 100%; height: auto; display: block; }
    .stays { fill: #e0a100; background: #e0a100; }
    .taken { fill: #9fb4d8; background: #9fb4d8; }
    .hit { fill: transparent; }
    g.now .hit { fill: var(--sf-text); fill-opacity: 0.07; }
    .axis { stroke: var(--sf-border); stroke-width: 1; }
    text { font-size: 9px; fill: var(--sf-muted); text-anchor: middle; }
    .legend { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 11px; color: var(--sf-muted); }
    .legend i { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
  `];

  constructor() {
    super();
    this._id = null;
    this._result = null;
    this._progress = null;
    this._error = null;
    this._case = PLANNED;
    this._chosen = 0;
    this._tinted = true;
    this._shows = "light";
    this._month = null;
    this._shown = null;
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._tell(null);
  }

  get _building() {
    const buildings = litBuildings(this.site);
    return buildings.find((object) => object.id === this._id) ?? buildings[0];
  }

  /** What the light depends on: a change of it makes the numbers old. */
  _key(windows = windowsNow(this._building)) {
    // With their colours: a white light well is brighter
    const wells = [this._building, ...(this._building.wings ?? [])].map(({ openings }) => (openings ?? []).filter((opening) => inBasement(opening) || opening.well)
      .map(({ facade, floor, offset, width, height, sill, type, well }) => JSON.stringify([facade, floor, offset, width, height, sill, type, well])));
    const { objects, terrain, north, borders, horizon, ground, width, depth, outline, diffuse_share } = this.site;
    return JSON.stringify([objects, [...windows.keys()].sort(), wells, terrain, north, borders, horizon, ground, width, depth, outline, diffuse_share, this.location],
      (key, value) => (UNLIT.has(key) || key.endsWith("color") ? undefined : value));
  }

  /** What of the ticked there is in the scene: planned modules, awnings. */
  get _which() {
    const { planned, awnings } = this._result;
    return this._case & ((planned ? PLANNED : 0) | (awnings ? AWNING : 0));
  }

  /** The result with its windows as they are called by now, and whether the scene has changed since. */
  willUpdate(changed) {
    if (!["site", "location", "_id", "_result"].some((key) => changed.has(key))) return;
    this._shown = null;
    const result = this._result;
    const building = this.site && this._building;
    if (!result || building?.id !== result.id) return;
    const now = windowsNow(building);
    const old = result.key !== this._key(now);
    const windows = result.windows.map((window) => ({ ...window, ...(window.opening && now.get(placeOf(window.wing, window.opening))) }));
    this._shown = { ...result, old, windows, names: this._names(windows, (old ? result : building).wings, building) };
  }

  _tell(detail) {
    this.dispatchEvent(new CustomEvent("tint", { detail }));
  }

  async _compute() {
    const { id, wings } = this._building;
    const key = this._key();
    this._progress = 0;
    this._error = null;
    try {
      const result = await this.scene.computeWindowLight(id, (share) => { this._progress = share; });
      if (!result) throw new Error(t("ohne Standort ist der Lauf der Sonne unbekannt"));
      this._result = { ...result, id, key, wings };
      this._chosen = this._darkest();
    } catch (err) {
      this._error = err.message;
    } finally {
      this._progress = null;
    }
  }

  /** The window that loses most light in the case shown: the one to look at first. */
  _darkest() {
    const loss = this._result.windows.map((window) => (isCovered(window) ? -1 : total(window.light[0]) - total(window.light[this._which])));
    return Math.max(0, loss.indexOf(Math.max(...loss)));
  }

  /** What each window is called: its own name, else its kind and where it looks (a wing's by the building's sides), counted from the left where several are alike. */
  _names(windows, wings, house) {
    return toldApart(windows.map(({ opening, part, wing }) => {
      // A flat roof has one surface only
      if (part) return [ROOF_NAMES[part.type ?? "dormer"], SIDES[(part.surface ?? "roof_front").replace("roof_", "")]].filter(Boolean).join(" ");
      const side = opening.facade ?? "front";
      const where = `${OPENING_NAMES[opening.type ?? "window"]} ${SIDES[wing === null ? side : facing(wings[wing], side)]}, ${floorShort(opening.floor ?? 0, wing === null ? house : wingOwner(house, wings[wing]))}`;
      return opening.name || (wing === null ? where : `${wings[wing].name || t("Anbau {number}", { number: wing + 1 })}: ${where}`);
    }), (at) => (windows[at].opening ?? windows[at].part).offset ?? 0);
  }

  updated(changed) {
    if (["_result", "_id", "_case", "_tinted", "site"].some((key) => changed.has(key))) {
      const result = this._shown;
      if (!result || !this._tinted) this._tell(null);
      else {
        // Against the most light a window of the house gets with nothing planned in front
        const most = Math.max(...result.windows.map((window) => total(window.light[0])), 1);
        this._tell({ id: result.id, values: new Map(result.windows.map((window) => [`${window.wing ?? ""}/${window.key}`, total(window.light[this._which]) / most])) });
      }
    }
  }

  /** In words, what the case shown takes from the chosen window. */
  _renderFinding(window) {
    const which = this._which;
    if (!which) return nothing;
    const [before, after] = [window.light[0], window.light[which]];
    const part = (months) => less(total(months.map((month) => before[month])), total(months.map((month) => after[month])));
    const hours = (index, months) => number(total(months.map((month) => window.sun[index][month])) / months.length, 1);
    const year = less(total(before), total(after));
    if (!year) return html`<p class="finding">${t("An diesem Fenster ändert sich nichts Nennenswertes.")}</p>`;
    return html`<p class="finding">${t("Dieses Fenster verliert {year} % seines Lichts im Jahr: im Sommer {summer} %, im Winter {winter} %. Sonne bei klarem Himmel im Sommer {sun0} → {sun1} Stunden am Tag, im Winter {win0} → {win1}.", {
      year, summer: part(SUMMER), winter: part(WINTER), sun0: hours(0, SUMMER), sun1: hours(which, SUMMER), win0: hours(0, WINTER), win1: hours(which, WINTER),
    })}</p>`;
  }

  /** The chosen window month by month: what stays in the case shown, and on top what is taken. */
  _renderMonths(window) {
    const sun = this._shows === "sun";
    const values = sun ? window.sun : window.light;
    const [before, after] = [values[0], values[this._which]];
    const top = Math.max(...before, 0.001);
    const names = Array.from({ length: 12 }, (_, month) => new Date(2026, month, 15).toLocaleString(locale(), { month: "short" }));
    const [width, height, bar] = [300, 90, 16];
    const y = (value) => (value / top) * (height - 6);
    const unit = sun ? t("Stunden am Tag") : "kWh/m²";
    const said = (month) => (this._which
      ? t("{month}: {after} von {before} {unit}", { month: names[month], after: number(after[month], sun ? 1 : 0), before: number(before[month], sun ? 1 : 0), unit })
      : `${names[month]}: ${number(after[month], sun ? 1 : 0)} ${unit}`);
    return html`<figure>
      <figcaption><span>${this._month === null ? (sun ? t("Sonne je Monat, Stunden am Tag bei klarem Himmel") : t("Licht je Monat in einem üblichen Jahr, kWh/m²")) : said(this._month)}</span>
        <span class="switch"><button aria-pressed=${!sun} @click=${() => { this._shows = "light"; }}>${t("Licht")}</button><button aria-pressed=${sun} @click=${() => { this._shows = "sun"; }}>${t("Sonne")}</button></span></figcaption>
      <svg class="chart" viewBox="0 0 ${width} ${height + 14}" role="img" aria-label=${names.map((_, month) => said(month)).join("; ")} @pointerleave=${() => { this._month = null; }}>
        <line x1="0" x2=${width} y1=${height} y2=${height} class="axis"></line>
        ${names.map((name, month) => {
          const x = month * (width / 12) + (width / 12 - bar) / 2;
          const [a, b] = [y(after[month]), y(Math.max(before[month] - after[month], 0))];
          return svg`<g class=${month === this._month ? "now" : ""} @pointerenter=${() => { this._month = month; }} @click=${() => { this._month = month; }}>
            <rect class="hit" x=${month * (width / 12)} y="0" width=${width / 12} height=${height + 14}></rect>
            <rect class="stays" x=${x} y=${height - a} width=${bar} height=${a}></rect>
            ${b > 0.5 ? svg`<rect class="taken" x=${x} y=${height - a - b} width=${bar} height=${Math.max(b - 1, 0.5)}></rect>` : nothing}
            <text x=${x + bar / 2} y=${height + 11}>${name.slice(0, 1)}</text></g>`;
        })}</svg>
      ${this._which ? html`<div class="legend"><i class="stays"></i>${t("bleibt")} <i class="taken"></i>${t("fällt weg")}</div>` : nothing}
    </figure>`;
  }

  render() {
    if (!this.site) return nothing;
    const buildings = litBuildings(this.site);
    const building = this._building;
    if (!building) return html`<p>${t("Noch kein Gebäude in der Szene.")}</p>`;
    const result = this._shown;
    const old = result?.old;
    const chosen = result?.windows[Math.min(this._chosen, result.windows.length - 1)];
    const flip = (bit) => (event) => { this._case = event.target.checked ? this._case | bit : this._case & ~bit; };
    // Kept while nothing planned stands there, but then without meaning
    return html`
      ${buildings.length > 1
        ? html`<select aria-label=${t("Gebäude")} @change=${(event) => { this._id = event.target.value; this._result = null; }}>
            ${buildings.map((object) => html`<option value=${object.id} .selected=${object === building}>${object.name || t("Gebäude")}</option>`)}</select>`
        : nothing}
      <p>${!result
        ? t("Sunflow schickt von jedem Fenster Strahlen zur Sonne und zum Himmel und prüft, was dazwischen steht – auch die geplanten Module und die Markisen.")
        : old ? t("Die Szene wurde seit der Berechnung geändert – neu berechnen.") : nothing}</p>
      ${this._error ? html`<p role="alert">${t("Licht nicht berechnet: {error}", { error: this._error })}</p>` : nothing}
      ${this._progress !== null
        ? html`<progress max="1" .value=${this._progress} aria-label=${t("Berechnung läuft")}></progress>`
        : html`<button class="${result && !old ? "secondary" : "primary"} wide" ?disabled=${!this.location} @click=${() => this._compute()}>${icon("window", 16)}${result ? t("Neu berechnen") : t("Berechnen")}</button>`}
      ${result && !result.windows.length ? html`<p>${t("Dieses Gebäude hat keine Fenster.")}</p>` : nothing}
      ${chosen
        ? html`
            ${result.planned ? html`<label class="check"><input type="checkbox" .checked=${Boolean(this._case & PLANNED)} @change=${flip(PLANNED)} /> ${t("mit den geplanten Modulen")}</label>` : nothing}
            ${result.assumed.length ? html`<p>${t("Als geplant gerechnet: {names}. Steht es schon, stell das beim Carport um.", { names: result.assumed.map((id) => this.site.objects.find((object) => object.id === id)?.name || t("Carport")).join(", ") })}</p>` : nothing}
            ${result.awnings ? html`<label class="check"><input type="checkbox" .checked=${Boolean(this._case & AWNING)} @change=${flip(AWNING)} /> ${t("mit ausgefahrener Markise")}</label>
              ${this._case & AWNING && this.location ? html`<p>${t("Von {from} bis {to} gilt sie als eingefahren.", Object.fromEntries(awningsIn(this.location.latitude).map((month, at) => [["from", "to"][at], new Date(2026, month, 15).toLocaleString(locale(), { month: "long" })])))}</p>` : nothing}` : nothing}
            <label class="check"><input type="checkbox" .checked=${this._tinted} @change=${(event) => { this._tinted = event.target.checked; }} /> ${t("Fenster einfärben")}</label>
            ${isCovered(chosen)
              ? html`<p class="finding">${t("Direkt vor diesem Fenster steht etwas, zum Beispiel eine angebaute Garage. Es bekommt kein Licht.")}</p>`
              : html`${this._renderFinding(chosen)}${this._renderMonths(chosen)}`}
            ${this._renderTable(result)}
            <p>${t("Sonne: Stunden am Tag bei klarem Himmel, im Mittel des Jahres, nach dem besonnten Teil des Glases. Himmel: wie viel vom Himmelslicht ankommt; 100 % bekäme das gleiche Fenster, wenn nichts davor stünde. Licht: in einem üblichen Jahr mit Wolken. Zum Vergleichen gedacht: Licht, das Nachbarwände oder die Unterseite eines Vordachs zurückwerfen, fehlt darin.")} ${t("Hier zählt auch die Sonne mit, unter „Räume“ nur ein trüber Tag.")}</p>`
        : nothing}`;
  }

  _renderTable({ windows, names }) {
    const most = Math.max(...windows.map((window) => total(window.light[0])), 1);
    const which = this._which;
    return html`<table>
      <thead><tr><th>${t("Fenster")}</th><th title=${t("Stunden am Tag bei klarem Himmel, im Mittel des Jahres")}>${t("Sonne")}</th><th title=${t("So viel vom Himmelslicht kommt an. 100 %: Vor dem Fenster steht nichts.")}>${t("Himmel")}</th>
        ${which ? html`<th title=${t("Verlust an Licht im Jahr durch das Angehakte")}>${t("Licht")}</th>` : nothing}</tr></thead>
      <tbody>${windows.map((window, index) => {
        const lost = less(total(window.light[0]), total(window.light[which]));
        return html`<tr class=${index === this._chosen ? "chosen" : ""} @click=${() => { this._chosen = index; }}>
          <td><button class="link" aria-pressed=${index === this._chosen}><i class="dot" style="background: ${lightColor(total(window.light[which]) / most)}"></i>${names[index]}</button></td>
          ${isCovered(window) ? html`<td colspan=${which ? 3 : 2}>${t("verdeckt")}</td>` : html`<td>${number(total(window.sun[which]) / 12, 1)} h</td><td>${Math.round(window.sky[which] * 100)} %</td>
            ${which ? html`<td>${lost ? `−${lost} %` : "–"}</td>` : nothing}`}</tr>`;
      })}</tbody></table>`;
  }
}

customElements.define("sf-window-light", SunflowWindowLight);
