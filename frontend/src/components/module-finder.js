import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { api } from "../lib/api.js";
import { hitDetails, moduleExtras } from "../lib/device-catalog.js";
import { decimal, t, tn } from "../lib/i18n.js";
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
  }

  disconnectedCallback() {
    super.disconnectedCallback();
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
    if (this._sort) query.set("sort", this._sort);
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
          ${this._offer?.sorts.length ? html`<select aria-label=${t("Sortieren nach")} @change=${(event) => { this._sort = event.target.value; this._search(); }}>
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
            ${this._answer?.results.length ? html`<ul>${this._answer.results.map((hit) => this._renderHit(hit))}</ul>${this._renderPages()}` : nothing}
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
    return results.length >= 20 ? t("Mehr Treffer – gib das Modell genauer ein.") : "";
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
      return html`<details ?open=${index < OPEN_GROUPS && !NARROW.matches}>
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

  _renderHit(hit) {
    return html`<li><button class="hit" ?disabled=${this.busy} @click=${() => this.dispatchEvent(new CustomEvent("hit-pick", { detail: hit }))}>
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
    dialog { padding: 0; border: 0; border-radius: 12px; width: min(980px, calc(100vw - 24px)); height: min(820px, calc(100dvh - 24px)); max-height: none;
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
    .columns { flex: 1; min-height: 0; display: grid; grid-template-columns: 330px minmax(0, 1fr); gap: 18px; }
    .filters, .results { overflow-y: auto; min-height: 0; }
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
