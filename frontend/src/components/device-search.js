import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { api } from "../lib/api.js";
import { catalogState, changeCatalog, hitDetails } from "../lib/device-catalog.js";
import { t } from "../lib/i18n.js";
import { uiSheet } from "../lib/ui.js";
import "./module-finder.js";

// The catalog wants words of three characters; every search counts against its daily quota
const MIN_WORD = 3;
const TYPING_MS = 600;

const VALUES = {
  width: t("Breite"),
  height: t("Höhe"),
  power_wp: t("Leistung"),
  current_a: t("Strom (Impp)"),
  capacity_kwh: t("Kapazität"),
  usable_pct: t("Nutzbar"),
  max_charge_kw: t("Ladeleistung"),
  max_discharge_kw: t("Entladeleistung"),
  efficiency_pct: t("Wirkungsgrad Speicher (Zyklus)"),
  cycles: t("Zyklen laut Hersteller"),
};

/**
 * Take the values of a device from the device catalog: search, choose, done. Nothing is asked before the user allowed it.
 *
 * kind: "module" or "storage"; device: the device the values were taken from (DeviceRef), or null.
 * Fires "device-pick" with detail {ref, values, missing} and "device-clear" (forget where the values came from).
 * Shows nothing while the catalog is switched off.
 */
class SunflowDeviceSearch extends LitElement {
  static properties = {
    kind: {},
    device: { attribute: false },
    _catalog: { state: true },
    _open: { state: true },
    _query: { state: true },
    _hits: { state: true },
    _busy: { state: true },
    _error: { state: true },
    _picked: { state: true },
    _advanced: { state: true },
  };

  constructor() {
    super();
    this.kind = "module";
    this.device = null;
    this._catalog = null;
    this._open = false;
    this._query = "";
    this._hits = null;
    this._busy = false;
    this._error = null;
    this._picked = null;
    // The advanced search was asked for before the user allowed asking the catalog
    this._advanced = false;
    // Answers to an earlier search must not replace those of a later one
    this._asked = 0;
  }

  connectedCallback() {
    super.connectedCallback();
    this._load();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    clearTimeout(this._timer);
  }

  async _load() {
    try {
      this._catalog = await catalogState();
    } catch (err) {
      console.warn("Device catalog state not loaded:", err);
    }
  }

  async _start() {
    await this._load();
    this._open = true;
    this._error = null;
    this._focusInput();
  }

  async _startAdvanced() {
    await this._load();
    if (!this._catalog?.allowed) {
      this._advanced = true;
      this._open = true;
      return;
    }
    this._close();
    await this.updateComplete;
    this.renderRoot.querySelector("sf-module-finder")?.open();
  }

  async _focusInput() {
    await this.updateComplete;
    this.renderRoot.querySelector("input")?.focus();
  }

  _close() {
    clearTimeout(this._timer);
    this._asked += 1;
    this._open = false;
    this._advanced = false;
    this._query = "";
    this._hits = null;
    this._busy = false;
    this._error = null;
  }

  async _allow() {
    try {
      this._catalog = await changeCatalog({ allowed: true });
      this._error = null;
      if (this._advanced) this._startAdvanced();
      else this._focusInput();
    } catch (err) {
      this._error = err.message;
    }
  }

  _type(text) {
    this._query = text;
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._search(), TYPING_MS);
  }

  async _search() {
    clearTimeout(this._timer);
    const asked = (this._asked += 1);
    const query = this._query.trim();
    this._error = null;
    if (!query.split(/\s+/).some((word) => word.length >= MIN_WORD)) {
      this._hits = null;
      this._busy = false;
      return;
    }
    this._busy = true;
    try {
      const { results } = await api.searchDevices(this.kind, query);
      if (asked === this._asked) this._hits = results;
    } catch (err) {
      if (asked === this._asked) this._error = err.message;
    } finally {
      if (asked === this._asked) this._busy = false;
    }
  }

  async _pick(hit) {
    const asked = (this._asked += 1);
    this._busy = true;
    this._error = null;
    try {
      const detail = await api.catalogDevice(this.kind, hit.id);
      if (asked !== this._asked) return;
      this._picked = { id: detail.ref.id, missing: detail.missing, checked: detail.checked };
      this.dispatchEvent(new CustomEvent("device-pick", { detail, bubbles: true, composed: true }));
      this._close();
      this.renderRoot.querySelector("sf-module-finder")?.close();
    } catch (err) {
      if (asked === this._asked) this._error = err.message;
    } finally {
      this._busy = false;
    }
  }

  render() {
    if (!this._catalog?.enabled) return nothing;
    if (!this._catalog.available) return this.device ? this._renderSource() : nothing;
    return html`${this.device ? this._renderSource() : nothing}
      ${this._open ? this._renderSearch() : html`<div class="actions"><button class="secondary" @click=${() => this._start()}>
        ${this.device ? t("Anderes Gerät suchen …") : t("In der Gerätedatenbank suchen …")}</button>${this._renderAdvanced()}</div>`}
      ${this.kind === "module" ? html`<sf-module-finder .busy=${this._busy} .problem=${this._error} @hit-pick=${(event) => this._pick(event.detail)}></sf-module-finder>` : nothing}`;
  }

  _renderAdvanced() {
    return this.kind === "module" ? html`<button class="secondary" @click=${() => this._startAdvanced()}>${t("Erweiterte Suche …")}</button>` : nothing;
  }

  _renderSource() {
    const { manufacturer, model, datasheet_date: date, datasheet_url: url } = this.device;
    const picked = this._picked?.id === this.device.id ? this._picked : null;
    return html`<div class="source">
      <div>${t("Werte übernommen von {device}", { device: `${manufacturer} ${model}` })}${date ? html` <span class="muted">(${t("Datenblatt {date}", { date })})</span>` : nothing}</div>
      <div class="links">
        ${url ? html`<a href=${url} target="_blank" rel="noopener noreferrer">${t("Datenblatt öffnen")}</a>` : nothing}
        ${this._catalog.available && this._catalog.allowed ? html`<button class="link" ?disabled=${this._busy} @click=${() => this._pick(this.device)}>${t("Werte neu übernehmen")}</button>` : nothing}
        <button class="link" @click=${() => this.dispatchEvent(new CustomEvent("device-clear", { bubbles: true, composed: true }))}>${t("Verweis entfernen")}</button>
      </div>
      ${picked?.missing.length ? html`<div class="alert warn">${t("Fehlt im Datenblatt, bitte selbst prüfen: {values}", { values: picked.missing.map((key) => VALUES[key] ?? key).join(", ") })}</div>` : nothing}
      ${picked && !picked.checked ? html`<div class="alert neutral">${t("Automatisch aus dem Datenblatt gelesen und noch nicht geprüft – vergleiche die Werte.")}</div>` : nothing}
      ${this._error && !this._open ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
    </div>`;
  }

  _renderSearch() {
    const cancel = html`<button class="secondary" @click=${() => this._close()}>${t("Abbrechen")}</button>`;
    const error = this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing;
    if (!this._catalog.allowed) {
      return html`<div class="panel">
        <p>${t("Sunflow kann Werte aus Datenblättern übernehmen und fragt dafür die Gerätedatenbank unter {url} ab. Gesendet werden der Suchtext, gewählte Filter und ein anonymer Schlüssel dieser Installation – kein Standort und nichts über deine Anlage. In den Einstellungen unter „Anzeige“ lässt sich das jederzeit wieder abschalten.", { url: this._catalog.url || this._catalog.default_url })}</p>
        ${error}
        <div class="actions"><button class="primary" @click=${() => this._allow()}>${t("Abfrage erlauben")}</button>${cancel}</div>
      </div>`;
    }
    return html`<div class="panel">
      <input type="search" maxlength="100" aria-label=${t("Hersteller und Modell")} placeholder=${t("Hersteller und Modell")} .value=${this._query}
        @input=${(event) => this._type(event.target.value)}
        @keydown=${(event) => {
          if (event.key === "Enter") this._search();
          if (event.key === "Escape") this._close();
        }}>
      ${error}
      <div role="status" class="muted">${this._busy ? t("Suche …") : this._hits?.length === 0 ? t("Nichts gefunden.") : this._hits?.length >= 20 ? t("Mehr Treffer – gib das Modell genauer ein.") : ""}</div>
      ${this._hits?.length ? html`<ul>${this._hits.map((hit) => this._renderHit(hit))}</ul>` : nothing}
      <div class="actions">${cancel}${this._renderAdvanced()}</div>
    </div>`;
  }

  _renderHit(hit) {
    return html`<li><button class="hit" ?disabled=${this._busy} @click=${() => this._pick(hit)}>
      <span>${hit.manufacturer} <strong>${hit.model}</strong></span><span class="muted">${hitDetails(this.kind, hit)}</span></button></li>`;
  }

  static styles = [uiSheet, css`
    :host { display: flex; flex-direction: column; gap: 8px; font-size: 13px; color: var(--sf-text); min-width: 0; }
    .secondary, .primary { min-height: 36px; padding: 0 12px; font: inherit; align-self: start; }
    p { margin: 0; overflow-wrap: anywhere; }
    .muted { color: var(--sf-muted); font-size: 12px; }
    .source { display: flex; flex-direction: column; gap: 4px; overflow-wrap: anywhere; }
    .links, .actions { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; }
    .link { padding: 0; border: 0; background: none; font: inherit; color: var(--sf-primary-text); text-decoration: underline; cursor: pointer; }
    a { color: var(--sf-primary-text); }
    .alert { font-size: 12px; padding: 6px 10px; }
    .panel { display: flex; flex-direction: column; gap: 8px; padding: 10px; border: 1px solid var(--sf-border); border-radius: 10px; background: var(--sf-surface); }
    input { width: 100%; box-sizing: border-box; min-height: 36px; padding: 4px 10px; border: 1px solid var(--sf-border-strong); border-radius: 8px;
      background: var(--sf-surface); color: var(--sf-text); font: inherit; }
    ul { margin: 0; padding: 0; list-style: none; max-height: 300px; overflow-y: auto; overscroll-behavior: contain; }
    .hit { display: flex; flex-direction: column; gap: 2px; width: 100%; min-height: 44px; padding: 6px 8px; border: 0; border-top: 1px solid var(--sf-border);
      background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
    .hit:hover { background: var(--sf-subtle); }
  `];
}

customElements.define("sf-device-search", SunflowDeviceSearch);
