import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { api } from "../lib/api.js";
import { lang, t } from "../lib/i18n.js";
import { showModal } from "../lib/modal.js";
import { reportUrl } from "../lib/report.js";
import { toggleSheet } from "../lib/display-toggles.js";
import { uiSheet } from "../lib/ui.js";

const CLASSES = {
  inverters: "Wechselrichter",
  batteries: "Speicher",
  meters: "Zähler",
  loadpoints: "Wallboxen und Ladepunkte",
  heat_pumps: "Wärmepumpen",
  loads: "Eigene Verbraucher",
  vehicles: "Fahrzeuge",
  optimizers: "Optimierer",
  battery_modules: "Speichermodule",
};
export const SOURCES = {
  core: "Home Assistant",
  hacs: "HACS",
  modbus: "direkt, Modbus TCP",
  http: "direkt, HTTP",
  eebus: "EEBUS (App „Sunflow EEBUS“)",
  manual: "Entitäten von Hand",
};
export const STATUS = {
  used: ["genutzt", "ok"],
  installed: ["installiert", "neutral"],
  missing: ["nicht installiert", "muted"],
  available: ["ohne Installation", "neutral"],
};
const FEATURES = {
  measure: "messen",
  battery_control: "Speicher steuern",
  pv_limit: "PV abregeln",
  charge: "Laden steuern",
  phase_switch: "Phasen umschalten",
  heat_pump_control: "Wärmepumpe steuern",
  vehicle_commands: "Befehle ans Auto",
};
const VERIFIED = { hardware: ["✅", "an Hardware geprüft"], simulated: ["🧪", "nachgebildet getestet"], none: ["–", "noch nicht geprüft"] };

/** The devices Sunflow supports, from the profiles, with what this Home Assistant has of them. */
class SunflowCatalog extends LitElement {
  static properties = {
    kind: {},
    _entries: { state: true },
    _error: { state: true },
    _query: { state: true },
    _status: { state: true },
  };

  constructor() {
    super();
    this.kind = "";
    this._entries = null;
    this._error = null;
    this._query = "";
    this._status = "";
  }

  async open() {
    await this.updateComplete;
    showModal(this.renderRoot.querySelector("dialog"));
    this.renderRoot.querySelector("input")?.focus();
    try {
      this._entries = await api.catalog();
    } catch (err) {
      this._error = t("Liste nicht verfügbar: {error}", { error: err.message });
    }
  }

  _close() {
    this.renderRoot.querySelector("dialog")?.close();
    this.remove();
  }

  _name(entry) {
    return (lang() === "en" && entry.name_en) || entry.name;
  }

  _visible() {
    const query = this._query.trim().toLowerCase();
    return (this._entries ?? []).filter((e) =>
      (!this.kind || e.class === this.kind)
      && (!this._status || e.status === this._status)
      && (!query || [this._name(e), e.name, e.integration, e.integration_name, e.repo, e.profile].some((v) => v?.toLowerCase().includes(query))),
    );
  }

  render() {
    const visible = this._visible();
    const classes = Object.keys(CLASSES).filter((c) => visible.some((e) => e.class === c));
    return html`
      <dialog aria-labelledby="title" @cancel=${(e) => { e.preventDefault(); this._close(); }}
        @click=${(e) => e.target.tagName === "DIALOG" && this._close()}>
        <div class="box">
          <div class="head">
            <h2 id="title">${t("Unterstützte Geräte")}</h2>
            <button class="close" aria-label=${t("Schließen")} @click=${() => this._close()}>✕</button>
          </div>
          <p class="small muted">${t("Was Sunflow über welche Integration einbinden kann. Fehlt die Integration in deinem Home Assistant, installiere sie (Kern: Einstellungen → Geräte & Dienste, HACS: über HACS) und wähle sie dann unter „Integrationen“.")}</p>
          <div class="filters">
            <input type="search" placeholder=${t("Suchen: Marke, Modell, Integration …")} .value=${this._query}
              @input=${(e) => (this._query = e.target.value)}>
            <select .value=${this.kind} @change=${(e) => (this.kind = e.target.value)} aria-label=${t("Geräteart")}>
              <option value="" ?selected=${!this.kind}>${t("Alle Geräte")}</option>
              ${Object.entries(CLASSES).map(([key, label]) => html`<option value=${key} ?selected=${this.kind === key}>${t(label)}</option>`)}
            </select>
            <select .value=${this._status} @change=${(e) => (this._status = e.target.value)} aria-label=${t("Stand")}>
              <option value="" ?selected=${!this._status}>${t("Jeder Stand")}</option>
              ${Object.entries(STATUS).map(([key, [label]]) => html`<option value=${key} ?selected=${this._status === key}>${t(label)}</option>`)}
            </select>
          </div>
          ${this._error ? html`<div class="alert">${this._error}</div>` : nothing}
          <div class="list">
            ${this._entries === null && !this._error ? html`<p class="muted">${t("Lade …")}</p>` : nothing}
            ${this._entries !== null && !visible.length ? html`<p class="muted">${t("Nichts gefunden.")}</p>` : nothing}
            ${classes.map((c) => html`
              <h3>${t(CLASSES[c])}</h3>
              ${visible.filter((e) => e.class === c).map((e) => this._renderEntry(e))}
            `)}
          </div>
          <p class="small muted footer">${t("Dein Gerät fehlt?")}
            <a href=${reportUrl()} target="_blank" rel="noopener">${t("Gerät melden")}</a></p>
        </div>
      </dialog>
    `;
  }

  _renderEntry(e) {
    const [statusLabel, statusClass] = STATUS[e.status] ?? [e.status, "neutral"];
    const verified = Object.entries(e.verified ?? {}).map(([aspect, level]) => {
      const [mark, label] = VERIFIED[level] ?? VERIFIED.none;
      return html`<span title=${t(label)}>${aspect === "measure" ? t("Messen") : t("Steuern")} ${mark}</span>`;
    });
    return html`<div class="entry">
      <div class="entry-head">
        <strong>${this._name(e)}</strong>
        <span class="chip ${statusClass}">${t(statusLabel)}</span>
      </div>
      <div class="small muted">
        ${e.integration ? html`${e.integration_name ?? e.integration} · ` : nothing}${t(SOURCES[e.source] ?? e.source)}
        ${e.url ? html` · <a href=${e.url} target="_blank" rel="noopener">${e.source === "hacs" ? e.repo : t("Doku")}</a>` : nothing}
      </div>
      <div class="small">${e.features.map((f) => t(FEATURES[f] ?? f)).join(" · ")}${verified.length ? html` <span class="verified">${verified}</span>` : nothing}</div>
    </div>`;
  }

  static styles = [uiSheet, toggleSheet, css`
    dialog {
      padding: 0; border: 0; border-radius: 12px; width: min(760px, calc(100vw - 32px)); max-height: calc(100vh - 32px);
      background: var(--sf-surface); color: var(--sf-text); box-shadow: 0 12px 40px rgb(0 0 0 / 0.25);
    }
    dialog::backdrop { background: rgb(0 0 0 / 0.4); }
    .box { padding: 18px 20px; display: flex; flex-direction: column; gap: 12px; max-height: calc(100vh - 32px); box-sizing: border-box; }
    .head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
    h2 { margin: 0; font-size: 18px; }
    h3 { margin: 14px 0 6px; font-size: 15px; }
    p { margin: 0; }
    .small { font-size: 13px; }
    .muted { color: var(--sf-muted); }
    .filters { display: flex; flex-wrap: wrap; gap: 8px; }
    .filters input { flex: 1 1 220px; }
    input, select {
      min-height: 44px; padding: 0 12px; font: inherit; font-size: 15px; box-sizing: border-box;
      border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    .list { overflow-y: auto; min-height: 120px; }
    .entry { padding: 10px 0; border-top: 1px solid var(--sf-border); display: flex; flex-direction: column; gap: 3px; }
    .entry-head { display: flex; justify-content: space-between; gap: 10px; align-items: baseline; }
    .verified { display: inline-flex; gap: 10px; margin-left: 8px; color: var(--sf-muted); }
    .chip { font-size: 12px; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
    .chip.ok { background: var(--sf-ok-bg); color: var(--sf-ok-text); }
    .chip.neutral { background: var(--sf-neutral-bg); color: var(--sf-neutral-text); }
    .chip.muted { background: var(--sf-subtle); color: var(--sf-muted); }
    a { color: var(--sf-primary-text); }
    .close { border: 0; background: none; font-size: 18px; min-width: 44px; min-height: 44px; cursor: pointer; color: var(--sf-text); }
    .alert { padding: 10px 14px; border-radius: 8px; background: var(--sf-error-bg); color: var(--sf-error-text); }
    .footer { border-top: 1px solid var(--sf-border); padding-top: 10px; }
  `];
}

customElements.define("sf-catalog", SunflowCatalog);

/** Show the supported devices, optionally only one class (e.g. "vehicles"). */
export function openCatalog(kind = "") {
  const catalog = document.createElement("sf-catalog");
  catalog.kind = kind;
  document.body.append(catalog);
  return catalog.open();
}
