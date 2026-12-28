import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { api } from "../lib/api.js";
import { hitDetails, moduleExtras } from "../lib/device-catalog.js";
import { decimal, lang, t, tn } from "../lib/i18n.js";
import { showModal } from "../lib/modal.js";
import { uiSheet } from "../lib/ui.js";
import "./picker.js";

// Every search counts against the catalog's daily quota
const WAIT_MS = 600;
// Up to this many choices are ticked directly; longer lists are searched
const TICKED = 6;
const OPEN_GROUPS = 3;
// On a phone the hits stand below the filters: those start closed
const NARROW = window.matchMedia("(max-width: 720px)");

// Without a sorting catalog at most this many hits come back, whatever else fits
const CATALOG_LIMIT = 20;
const date = (text) => (lang() === "de" ? text.split("-").reverse().join(".") : text);
const figure = (value, digits) => (value === null ? "–" : decimal(String(Number(value.toFixed(digits)))));
const area = (hit) => (hit.length_mm && hit.width_mm ? hit.length_mm * hit.width_mm : null);

/** The columns of the hits by the catalog's sort key: heading, unit, what stands there and what it is sorted by here. */
const COLUMNS = {
  manufacturer: { label: t("Hersteller"), show: (hit) => hit.manufacturer, by: (hit) => hit.manufacturer.toLowerCase() },
  series: { label: t("Serie"), show: (hit) => hit.series ?? "–", by: (hit) => hit.series?.toLowerCase() ?? null },
  model: { label: t("Modell"), show: (hit) => hit.model, by: (hit) => hit.model.toLowerCase() },
  pmax_w: { label: t("Leistung"), unit: "Wp", number: true, show: (hit) => figure(hit.pmax_w, 1), by: (hit) => hit.pmax_w },
  efficiency_pct: { label: t("Wirkungsgrad"), unit: "%", number: true, show: (hit) => figure(hit.efficiency_pct, 2), by: (hit) => hit.efficiency_pct },
  size: { label: t("Maße"), unit: "mm", number: true, show: (hit) => (area(hit) ? `${figure(hit.length_mm, 0)} × ${figure(hit.width_mm, 0)}` : "–"), by: area },
  weight_kg: { label: t("Gewicht"), unit: "kg", number: true, show: (hit) => figure(hit.weight_kg, 1), by: (hit) => hit.weight_kg },
  bifacial: { label: t("Bifazial"), show: (hit) => (hit.bifacial === null ? "–" : hit.bifacial ? t("ja") : t("nein")), by: (hit) => hit.bifacial },
  status: { label: t("Werte"), show: (hit) => (hit.checked ? t("geprüft") : t("ungeprüft")), by: (hit) => (hit.checked ? 0 : 1) },
  datasheet_date: { label: t("Datenblatt vom"), show: (hit) => (hit.datasheet_date ? date(hit.datasheet_date) : "–"), by: (hit) => hit.datasheet_date },
};

/** The hits sorted here, missing values last, as the catalog does it. */
function sorted(hits, sort) {
  const { by } = COLUMNS[sort.replace("-", "")];
  const turn = sort.startsWith("-") ? -1 : 1;
  return hits.toSorted((a, b) => {
    const [x, y] = [by(a), by(b)];
    if (x === null || y === null) return (x === null) - (y === null);
    return x === y ? 0 : (x < y ? -1 : 1) * turn;
  });
}

/**
 * The advanced search for modules: a dialog with every filter the catalog offers.
 *
 * open() and close(); filters stay for the next time. Fires "hit-pick" with the chosen hit.
 * busy, problem: whether its values are being fetched, and why that failed.
 */
class SunflowModuleFinder extends LitElement {
  static properties = {
    busy: { type: Boolean },
    problem: {},
    _shown: { state: true },
    _offer: { state: true },
    _text: { state: true },
    _chosen: { state: true },
    _sort: { state: true },
    _answer: { state: true },
    _searching: { state: true },
    _error: { state: true },
    _narrow: { state: true },
  };

  constructor() {
    super();
    this.busy = false;
    this.problem = null;
    this._shown = false;
    this._offer = null;
    this._text = "";
    // Filter name -> list of values
    this._chosen = {};
    this._sort = "";
    this._answer = null;
    this._searching = false;
    this._error = null;
    this._asked = 0;
    this._narrow = NARROW.matches;
    this._resized = () => (this._narrow = NARROW.matches);
  }

  connectedCallback() {
    super.connectedCallback();
    NARROW.addEventListener("change", this._resized);
    this._resized();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    NARROW.removeEventListener("change", this._resized);
    clearTimeout(this._timer);
  }

  async open() {
    this._shown = true;
    this._error = null;
    await this.updateComplete;
    showModal(this.renderRoot.querySelector("dialog"));
    this.renderRoot.querySelector("input")?.focus();
    try {
      this._offer = await api.moduleFilters();
    } catch (err) {
      this._error = err.message;
    }
  }

  close() {
    clearTimeout(this._timer);
    this.renderRoot.querySelector("dialog")?.close();
    this._shown = false;
  }

  _changed() {
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._search(), WAIT_MS);
  }

  _set(name, values) {
    const { [name]: _old, ...others } = this._chosen;
    this._chosen = values.length ? { ...others, [name]: values } : others;
    this._changed();
  }

  _toggle(name, value, on) {
    const values = (this._chosen[name] ?? []).filter((other) => other !== value);
    this._set(name, on ? [...values, value] : values);
  }

  /** A click on a column's heading: upwards, and downwards on the next. */
  _sortBy(key) {
    this._sort = this._sort === key ? `-${key}` : key;
    if (this._byCatalog(key)) this._search();
  }

  /** Whether the catalog sorts by a column, over all pages; else only the hits at hand are. */
  _byCatalog(key) {
    return this._offer?.sortable.includes(key.replace("-", "")) ?? false;
  }

  _reset() {
    this._text = "";
    this._chosen = {};
    this._search();
  }

  /** Whether the catalog would answer: it wants a word of three characters, or a filter where it knows them. */
  get _ready() {
    const words = this._text.trim().split(/\s+/).filter(Boolean);
    if (words.length) return words.some((word) => word.length >= 3);
    return !this._offer?.needs_text && Object.keys(this._chosen).length > 0;
  }

  async _search(page = 1) {
    clearTimeout(this._timer);
    const asked = (this._asked += 1);
    this._error = null;
    if (!this._ready) {
      this._answer = null;
      this._searching = false;
      return;
    }
    const query = new URLSearchParams(Object.entries(this._chosen).flatMap(([name, values]) => values.map((value) => [name, value])));
    if (this._text.trim()) query.set("q", this._text.trim());
    if (this._sort && this._byCatalog(this._sort)) query.set("sort", this._sort);
    if (page > 1) query.set("page", page);
    this._searching = true;
    try {
      const answer = await api.findModules(query);
      if (asked !== this._asked) return;
      this._answer = answer;
      await this.updateComplete;
      this.renderRoot.querySelector(".results")?.scrollTo(0, 0);
    } catch (err) {
      if (asked === this._asked) {
        this._error = err.message;
        // Hits of other filters must not look like those of the present ones
        this._answer = null;
      }
    } finally {
      if (asked === this._asked) this._searching = false;
    }
  }

  render() {
    if (!this._shown) return nothing;
    const error = this._error ?? this.problem;
    return html`<dialog aria-labelledby="title" @cancel=${(event) => { event.preventDefault(); this.close(); }}
      @click=${(event) => event.target.tagName === "DIALOG" && this.close()}>
      <div class="box">
        <div class="head"><h2 id="title">${t("Module suchen")}</h2>
          <button class="close" aria-label=${t("Schließen")} @click=${() => this.close()}>✕</button></div>
        <div class="top">
          <input type="search" maxlength="100" aria-label=${t("Hersteller und Modell")} placeholder=${t("Hersteller und Modell")} .value=${this._text}
            @input=${(event) => { this._text = event.target.value; this._changed(); }}
            @keydown=${(event) => event.key === "Enter" && this._search()}>
          ${this._narrow && this._offer?.sorts.length ? html`<select aria-label=${t("Sortieren nach")} @change=${(event) => { this._sort = event.target.value; this._search(); }}>
            <option value="" ?selected=${!this._sort}>${t("Sortieren nach …")}</option>
            ${this._offer.sorts.map((sort) => html`<option value=${sort.value} ?selected=${this._sort === sort.value}>${sort.label}</option>`)}
          </select>` : nothing}
        </div>
        ${this._renderChosen()}
        ${this._offer?.needs_text ? html`<div class="alert neutral">${t("Diese Gerätedatenbank kann bisher nur nach Text und Leistung suchen. Weitere Filter erscheinen hier, sobald sie sie anbietet.")}</div>` : nothing}
        <div class="columns">
          <div class="filters">${this._offer ? this._renderGroups() : this._error ? nothing : html`<p class="muted">${t("Lade …")}</p>`}</div>
          <div class="results">
            ${error ? html`<div class="alert error" role="alert">${error}</div>` : nothing}
            <div role="status" class="muted">${this._status()}</div>
            ${this._answer?.results.length ? html`${this._narrow ? html`<ul>${this._answer.results.map((hit) => this._renderHit(hit))}</ul>` : this._renderTable()}${this._renderPages()}` : nothing}
          </div>
        </div>
      </div>
    </dialog>`;
  }

  _status() {
    if (this._searching) return t("Suche …");
    if (this._error) return "";
    if (!this._answer) return this._offer?.needs_text ? t("Gib einen Hersteller oder ein Modell ein.") : t("Gib einen Text ein oder wähle Filter.");
    const { results, total } = this._answer;
    if (!results.length) return t("Nichts gefunden.");
    if (total !== null) return tn(total, "{count} Treffer", { count: total });
    return results.length >= CATALOG_LIMIT ? t("Mehr Treffer – gib das Modell genauer ein.") : "";
  }

  _words(filter, value) {
    if (filter.kind === "flag") return filter.label;
    const text = filter.kind === "number" ? `${decimal(value)} ${filter.unit}` : filter.options.find((option) => option.value === value)?.label ?? value;
    return `${filter.label}: ${text}`;
  }

  _renderChosen() {
    const chips = (this._offer?.filters ?? []).flatMap((filter) => (this._chosen[filter.name] ?? []).map((value) => ({ filter, value })));
    if (!chips.length) return nothing;
    return html`<div class="chips">
      ${chips.map(({ filter, value }) => {
        const words = this._words(filter, value);
        return html`<button class="chip" aria-label=${t("{filter} entfernen", { filter: words })} @click=${() => this._toggle(filter.name, value, false)}>${words} ✕</button>`;
      })}
      <button class="link" @click=${() => this._reset()}>${t("Alle zurücksetzen")}</button>
    </div>`;
  }

  _renderGroups() {
    const groups = Map.groupBy(this._offer.filters, (filter) => filter.group);
    return [...groups].map(([group, filters], index) => {
      const active = filters.filter((filter) => this._chosen[filter.name]).length;
      return html`<details ?open=${index < OPEN_GROUPS && !this._narrow}>
        <summary>${group}${active ? html` <span class="count">${active}</span>` : nothing}</summary>
        <div class="fields">${filters.map((filter) => this._renderFilter(filter))}</div>
      </details>`;
    });
  }

  _renderFilter(filter) {
    const values = this._chosen[filter.name] ?? [];
    switch (filter.kind) {
      case "number":
        return html`<label class="number"><span>${filter.label}</span><span class="unit"><input type="number" step="any" .value=${values[0] ?? ""}
          @change=${(event) => this._set(filter.name, event.target.value ? [event.target.value] : [])}>${filter.unit}</span></label>`;
      case "flag":
        return html`<label class="check wide"><input type="checkbox" .checked=${values.length > 0} @change=${(event) => this._set(filter.name, event.target.checked ? ["1"] : [])}>${filter.label}</label>`;
      case "choice":
        return html`<label class="wide"><span>${filter.label}</span><select @change=${(event) => this._set(filter.name, event.target.value ? [event.target.value] : [])}>
          <option value="" ?selected=${!values.length}>${t("egal")}</option>
          ${filter.options.map((option) => html`<option value=${option.value} ?selected=${values[0] === option.value}>${option.label}</option>`)}</select></label>`;
      default:
        return filter.options.length <= TICKED
          ? html`<fieldset class="wide"><legend>${filter.label}</legend>${filter.options.map((option) => html`<label class="check">
              <input type="checkbox" .checked=${values.includes(option.value)} @change=${(event) => this._toggle(filter.name, option.value, event.target.checked)}>
              ${option.label}${option.count === null ? nothing : html` <span class="muted">(${option.count})</span>`}</label>`)}</fieldset>`
          : html`<div class="wide"><span>${filter.label}</span><sf-picker inline hide-values label=${filter.label} empty-label=${values.length ? t("weitere wählen …") : t("egal")}
              .options=${filter.options.filter((option) => !values.includes(option.value)).map(({ value, label, count }) => ({ value, label, detail: count === null ? undefined : tn(count, "{count} Module", { count }) }))}
              @change=${(event) => {
                const { value } = event.detail;
                // Picked values stand above as chips, the list is ready for the next one
                event.target.value = "";
                if (value) this._toggle(filter.name, value, true);
              }}></sf-picker></div>`;
    }
  }

  _pick(hit) {
    if (!this.busy) this.dispatchEvent(new CustomEvent("hit-pick", { detail: hit }));
  }

  _renderTable() {
    const { results, pages } = this._answer;
    const local = this._sort && !this._byCatalog(this._sort);
    const key = this._sort.replace("-", "");
    // Sorting one page of several would look like sorting all of them
    const columns = Object.entries(COLUMNS).map(([name, column]) => ({ name, ...column, sortable: this._byCatalog(name) || !(pages > 1) }));
    return html`<table>
      <thead><tr>${columns.map((column) => {
        const heading = html`${column.label}${column.unit ? html` <small>(${column.unit})</small>` : nothing}`;
        const way = key === column.name ? (this._sort.startsWith("-") ? "descending" : "ascending") : "none";
        return html`<th scope="col" class=${column.number ? "number" : ""} aria-sort=${way}>${column.sortable
          ? html`<button @click=${() => this._sortBy(column.name)}>${heading}<span aria-hidden="true">${{ ascending: " ▲", descending: " ▼", none: "" }[way]}</span></button>`
          : heading}</th>`;
      })}</tr></thead>
      <tbody>${(local ? sorted(results, this._sort) : results).map((hit) => html`<tr @click=${() => this._pick(hit)}>${columns.map((column) => html`<td class=${column.number ? "number" : ""}>${column.name === "model"
        ? html`<button class="link" title=${t("Werte übernehmen")} ?disabled=${this.busy} @click=${(event) => { event.stopPropagation(); this._pick(hit); }}>${column.show(hit)}</button>`
        : column.show(hit)}</td>`)}</tr>`)}</tbody>
    </table>`;
  }

  _renderHit(hit) {
    return html`<li><button class="hit" ?disabled=${this.busy} @click=${() => this._pick(hit)}>
      <span>${hit.manufacturer} <strong>${hit.model}</strong></span><span class="muted">${hitDetails("module", hit, moduleExtras(hit))}</span></button></li>`;
  }

  _renderPages() {
    const { page, pages } = this._answer;
    if (!(pages > 1)) return nothing;
    return html`<div class="pages">
      <button class="secondary" ?disabled=${this._searching || page <= 1} @click=${() => this._search(page - 1)}>${t("Zurück")}</button>
      <span>${t("Seite {page} von {pages}", { page, pages })}</span>
      <button class="secondary" ?disabled=${this._searching || page >= pages} @click=${() => this._search(page + 1)}>${t("Weiter")}</button>
    </div>`;
  }

  static styles = [uiSheet, css`
    dialog { padding: 0; border: 0; border-radius: 12px; width: min(1500px, calc(100vw - 24px)); height: calc(100dvh - 24px); max-width: none; max-height: none;
      background: var(--sf-surface); color: var(--sf-text); box-shadow: 0 12px 40px rgb(0 0 0 / 0.25); font-size: 14px; }
    dialog::backdrop { background: rgb(0 0 0 / 0.4); }
    .box { display: flex; flex-direction: column; gap: 10px; height: 100%; box-sizing: border-box; padding: 14px 18px; }
    .head { display: flex; justify-content: space-between; align-items: center; }
    h2 { margin: 0; font-size: 18px; }
    p { margin: 0; }
    .close { border: 0; background: none; font-size: 18px; min-width: 44px; min-height: 44px; cursor: pointer; color: inherit; }
    .top { display: flex; flex-wrap: wrap; gap: 8px; }
    .top input { flex: 1 1 240px; }
    input:not([type="checkbox"]), select { min-height: 40px; padding: 0 10px; box-sizing: border-box; min-width: 0; font: inherit;
      border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); }
    .muted { color: var(--sf-muted); font-size: 12px; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; max-height: 90px; overflow-y: auto; flex: none; }
    .chip { border: 0; border-radius: 999px; padding: 6px 12px; font: inherit; font-size: 13px; background: var(--sf-primary-bg); color: var(--sf-primary-text); cursor: pointer; }
    .link { border: 0; background: none; padding: 6px; font: inherit; font-size: 13px; color: var(--sf-primary-text); text-decoration: underline; cursor: pointer; }
    .columns { flex: 1; min-height: 0; display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 18px; }
    .filters, .results { overflow: auto; min-height: 0; }
    table { width: 100%; border-collapse: separate; border-spacing: 0; margin-top: 6px; font-size: 13px; white-space: nowrap; }
    th { position: sticky; top: 0; z-index: 1; padding: 0; background: var(--sf-surface); border-bottom: 1px solid var(--sf-border-strong); text-align: left; font-weight: 600; }
    th small { font-weight: 400; color: var(--sf-muted); }
    th button { border: 0; background: none; color: inherit; font: inherit; cursor: pointer; min-height: 40px; padding: 0 10px; }
    th:not(:has(button)) { padding: 0 10px; height: 40px; }
    td { padding: 7px 10px; border-bottom: 1px solid var(--sf-border); }
    td .link { padding: 0; text-align: left; white-space: normal; min-width: 130px; }
    .number:is(th, td) { text-align: right; font-variant-numeric: tabular-nums; }
    tbody tr { cursor: pointer; }
    tbody tr:hover { background: var(--sf-subtle); }
    .filters { padding-right: 8px; }
    details { border-top: 1px solid var(--sf-border); }
    summary { min-height: 40px; align-content: center; font-weight: 600; }
    .count { font-size: 12px; padding: 1px 8px; border-radius: 999px; background: var(--sf-primary-bg); color: var(--sf-primary-text); }
    .fields { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; padding: 2px 2px 14px; align-items: end; }
    .fields label:not(.check), .fields .wide:not(fieldset, .check) { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
    .wide { grid-column: 1 / -1; }
    fieldset { border: 0; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 4px 14px; }
    legend { padding: 0; margin-bottom: 4px; }
    .check { display: flex; align-items: center; gap: 6px; min-height: 30px; }
    .unit { display: flex; align-items: center; gap: 6px; color: var(--sf-muted); }
    .unit input { width: 100%; }
    ul { margin: 6px 0 0; padding: 0; list-style: none; }
    .hit { display: flex; flex-direction: column; gap: 2px; width: 100%; min-height: 48px; padding: 8px; border: 0; border-top: 1px solid var(--sf-border);
      background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
    .hit:hover { background: var(--sf-subtle); }
    .pages { display: flex; justify-content: center; align-items: center; gap: 14px; padding: 12px 0; }
    @media (max-width: 720px) {
      .box { overflow-y: auto; }
      .columns { display: flex; flex-direction: column; flex: none; }
      .filters, .results { overflow: visible; }
    }
  `];
}

customElements.define("sf-module-finder", SunflowModuleFinder);
