import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import "../components/display-toggles.js";
import { uiSheet } from "../lib/ui.js";
import "../components/picker.js";
import { api } from "../lib/api.js";
import { poll } from "../lib/poll.js";
import { plugInHints } from "../lib/plug-in.js";
import { decimal, locale, t } from "../lib/i18n.js";
import { settingName, settingValue } from "../lib/setting-names.js";
import { toggleSheet } from "../lib/display-toggles.js";
import "../components/control-cards.js";
import { apply, subscribe } from "../lib/control-store.js";
import { renderPvLimits } from "../lib/control-status.js";
import { DEVICE_LOG, SECTIONS, announceSections, areasOf, controlSections, hiddenOf } from "../lib/sections.js";
import "../settings/heat-pump-view.js";

const SETTINGS_REFRESH_MS = 30 * 1000;
const SETTINGS_DAYS = { 1: t("24 Stunden"), 14: t("14 Tage"), 90: t("90 Tage") };
const CHANGE_SOURCES = {
  integration: t("Aktion in Home Assistant"),
  mcp: t("KI-Assistent"),
  sunflow: t("Sunflow selbst"),
};
// More rows make the page slow and say nothing more
const LOG_ROWS = 300;
const dateTime = new Intl.DateTimeFormat(locale(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const andList = new Intl.ListFormat(locale(), { type: "conjunction" });

/**
 * Quick control, one area at a time (section): whether Sunflow controls, the home batteries, each consumer and
 * each heat pump with its log, priorities, the log and the changed settings. The page tells the shell its areas
 * ("sf-sections"), with the consumers and heat pumps it knows. The cards of battery, consumers and log are
 * components of their own (components/control-cards.js) sharing the control data (lib/control-store.js).
 */
class SunflowControl extends LitElement {
  static properties = {
    areas: { attribute: false },
    hidden: { attribute: false },
    columns: { attribute: false },
    _state: { state: true },
    _pumps: { state: true },
    _editing: { state: true },
    _settingsLog: { state: true },
    _settingsDays: { state: true },
  };

  constructor() {
    super();
    this.areas = [];
    // {page: [area]} of the display settings
    this.hidden = {};
    // At most so many consumers and heat pumps side by side
    this.columns = 3;
    this._state = { data: null, takeover: null, error: null, busy: false };
    // The heat pumps (null until read)
    this._pumps = null;
    this._editing = null;
    this._settingsLog = null;
    this._settingsDays = 14;
  }

  connectedCallback() {
    super.connectedCallback();
    this._stopState = subscribe((state) => (this._state = state));
    this._loadSettingsLog();
    this._stopPolling = poll(() => this._loadSettingsLog(), SETTINGS_REFRESH_MS);
    api.heatPumpStatus()
      .then((status) => (this._pumps = (status.devices ?? []).map((d) => ({ id: d.id, name: d.name }))))
      .catch(() => (this._pumps = []));
  }

  _sections() {
    return controlSections(this._data, this._pumps);
  }

  updated() {
    const sections = this._sections();
    const key = JSON.stringify(sections);
    if (key !== this._announced) {
      this._announced = key;
      announceSections(this, "control", sections);
    }
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._stopState();
    this._stopPolling();
  }

  get _data() {
    return this._state.data;
  }

  get _busy() {
    return this._state.busy;
  }

  async _loadSettingsLog() {
    try {
      this._settingsLog = (await api.settingsLog(this._settingsDays)).entries;
    } catch {
      // Not essential: the rest of the page still works
      this._settingsLog = null;
    }
  }

  async _move(index, step) {
    const order = this._data.priorities.map((p) => p.id);
    const target = index + step;
    [order[index], order[target]] = [order[target], order[index]];
    if (!(await apply(() => api.setPriorities(order)))) return;
    await this.updateComplete;
    // The next press moves the same entry on, not the one now in its place
    const buttons = [...(this.renderRoot.querySelectorAll(".priorities > li")[target]?.querySelectorAll(".move") ?? [])];
    (step < 0 ? buttons : buttons.reverse()).find((button) => !button.disabled)?.focus();
  }

  render() {
    const data = this._data;
    const sections = this._sections();
    // An area not known (yet): a consumer or heat pump until the data is there, then the first
    const areas = data && this._pumps !== null || !this.areas.length ? areasOf(sections, this.areas) : this.areas;
    const ownLog = !areas.includes("log") && !hiddenOf("control", this.hidden).includes(DEVICE_LOG);
    return html`
      <div class="heading">
        <div>
          <div class="title-row">
            <h1>${t("Steuerung")}<span class="small muted pending" role="status">${data?.pending ? t("Plant neu …") : nothing}</span></h1>
            <sf-display-toggles placement="title" help></sf-display-toggles>
          </div>
          ${areas.some((area) => !["log", "settings"].includes(area))
            ? html`<p class="muted help">${t("Eingriffe in Strategie, Ziel und Speichermodus gelten vorübergehend (Dauer im jeweiligen Rahmen), danach gilt wieder der Standard aus den Einstellungen. Steuerung und Priorität gelten dauerhaft.")}
                ${t("Sunflow plant nach jeder Änderung sofort neu und setzt den neuen Plan gleich um.")}</p>`
            : nothing}
        </div>
      </div>
      ${this._state.error ? html`<div class="alert error" role="alert">${this._state.error}</div>` : nothing}
      ${data === null && !this._state.error ? html`<p class="muted">${t("Lade …")}</p>` : nothing}
      ${data && !data.strategy.available && data.devices.some((d) => areas.includes(d.id))
        ? html`<p class="muted no-plan">${t("Ohne steuerbaren Speicher erstellt Sunflow keinen Plan: Wallboxen laden nach ihrer eigenen Logik, eigene Verbraucher bleiben, wie sie sind. „Pause“ gilt trotzdem.")}</p>`
        : nothing}
      ${plugInHints(data?.plug_in_hints)}
      ${renderPvLimits(this._state.takeover)}
      ${this._rows(areas).map((row) => (Array.isArray(row)
        ? html`<div class="devices" style="--columns: ${this.columns}">${row.map((area) => html`<div class="device">${this._renderSection(area, data, ownLog)}</div>`)}</div>`
        : this._renderSection(row, data, ownLog)))}
    `;
  }

  /** The areas one below the other; consumers and heat pumps next to each other as a list of their own. */
  _rows(areas) {
    const fixed = new Set(SECTIONS.control.map(([key]) => key));
    const rows = [];
    for (const area of areas) {
      if (fixed.has(area)) rows.push(area);
      else if (Array.isArray(rows.at(-1))) rows.at(-1).push(area);
      else rows.push([area]);
    }
    return rows;
  }

  /** One area; ownLog: with the log of its device, not needed next to the whole log and left out on request. */
  _renderSection(section, data, ownLog) {
    if (section === "takeover") {
      return html`<sf-takeover></sf-takeover>`;
    }
    if (section === "battery") {
      const batteries = data?.batteries ?? [];
      return html`<sf-battery-control></sf-battery-control>
        ${ownLog ? html`<sf-control-log .device=${batteries.length === 1 ? batteries[0].id : null}></sf-control-log>` : nothing}`;
    }
    if (section === "priority") return data ? this._renderPriorities(data.priorities, data.condition_sources) : nothing;
    if (section === "log") return html`<sf-control-log></sf-control-log>`;
    if (section === "settings") return this._settingsLog ? this._renderSettingsLog(this._settingsLog) : nothing;
    if ((this._pumps ?? []).some((p) => p.id === section)) {
      return html`<section class="heat-pump"><sf-heat-pump part="control" .device=${section}></sf-heat-pump></section>
        ${ownLog ? html`<sf-control-log .device=${section}></sf-control-log>` : nothing}`;
    }
    // A consumer; until the data is there nothing shows
    return html`<sf-consumer-control .device=${section}></sf-consumer-control>
      ${ownLog ? html`<sf-control-log .device=${section}></sf-control-log>` : nothing}`;
  }

  _renderSettingsLog(log) {
    return html`
      <section class="card">
        <div class="card-head">
          <div>
            <h2>${t("Geänderte Einstellungen")}</h2>
            <p class="small muted help">${t("Jede Änderung an den Einstellungen und jeder Eingriff in der Steuerung, mit altem und neuem Wert. „Sunflow selbst“ sind gelernte Werte und abgelaufene Eingriffe. Reicht 90 Tage zurück.")}</p>
          </div>
          <select aria-label=${t("Zeitraum")} @change=${(e) => { this._settingsDays = Number(e.target.value); this._loadSettingsLog(); }}>
            ${Object.entries(SETTINGS_DAYS).map(
              ([days, label]) => html`<option value=${days} ?selected=${this._settingsDays === Number(days)}>${label}</option>`,
            )}
          </select>
        </div>
        ${log.length
          ? html`<ul class="log settings-log">
              ${log.slice(0, LOG_ROWS).map((e) => html`<li>
                <span class="small muted when">${dateTime.format(new Date(e.time))}</span>
                <span class="small">${e.changes.map((c) => html`<span class="setting">${c.item ? html`<strong>${c.item}</strong> · ` : nothing}${settingName(c.path)}: ${this._changeText(c)}</span>`)}
                  ${e.more ? html`<span class="muted">${t("und {count} weitere", { count: e.more })}</span>` : nothing}
                  ${CHANGE_SOURCES[e.source] ? html`<span class="muted">${t("durch {source}", { source: CHANGE_SOURCES[e.source] })}</span>` : nothing}</span>
              </li>`)}
            </ul>`
          : html`<p class="small muted">${t("Keine Änderungen im gewählten Zeitraum.")}</p>`}
      </section>
    `;
  }

  _changeText(change) {
    if (change.change === "added") return t("hinzugefügt");
    if (change.change === "removed") return t("entfernt");
    if (!("new" in change)) return t("geändert");
    return `${settingValue(change.old, change.path)} → ${settingValue(change.new, change.path)}`;
  }

  _saveConditions(deviceId, form) {
    const conditions = [...form.querySelectorAll("input")]
      .filter((input) => input.value !== "")
      .map((input) => ({ device_id: input.name, min_pct: Number(input.value) }));
    this._editing = null;
    return apply(() => api.setPriorityConditions(deviceId, conditions));
  }

  _renderPriorities(priorities, sources) {
    const names = Object.fromEntries(priorities.map((p) => [p.id, p.name]));
    const units = Object.fromEntries(sources.map((s) => [s.id, s.unit ?? "%"]));
    const limit = (c) => `${names[c.device_id] ?? c.device_id} ${decimal(c.min_pct)} ${units[c.device_id] ?? "%"}`;
    return html`
      <section class="card">
        <h2>${t("Priorität")}</h2>
        <p class="small muted help">${t("Reicht der PV-Überschuss nicht für alle, bekommt der obere Eintrag zuerst.")}
          ${t("Verbraucher unterhalb des Hausspeichers erhalten Überschuss erst, wenn der Speicher ihn nicht mehr aufnimmt.")}
          ${t("Mit „Grenzen“ wartet ein Eintrag, bis höher eingestufte Speicher (Hausspeicher, Auto, Warmwasser) einen Stand erreicht haben – bis dahin nutzt er nur Netzstrom, falls sein Ziel das verlangt.")}</p>
        <ol class="priorities">
          ${priorities.map((p, i) => {
            // Limits can only refer to entries ranked higher
            const above = new Set(priorities.slice(0, i).map((q) => q.id));
            const own = sources.filter((s) => above.has(s.id));
            const editing = this._editing === p.id;
            return html`<li class=${p.id === "battery" ? "battery" : ""}>
              <div class="entry">
                <span class="rank">${i + 1}</span>
                <span class="name">
                  ${p.name}
                  ${p.conditions.length
                    ? html`<span class="small muted">${t("ab {limits}", { limits: andList.format(p.conditions.map(limit)) })}</span>`
                    : nothing}
                  ${p.hidden_conditions?.length
                    ? html`<span class="small muted">${t("ausgeblendet (steht tiefer): {limits}", { limits: p.hidden_conditions.map(limit).join(", ") })}</span>`
                    : nothing}
                </span>
                ${own.length
                  ? html`<button class="text" aria-expanded=${editing} ?disabled=${this._busy}
                      @click=${() => (this._editing = editing ? null : p.id)}>${t("Grenzen")}</button>`
                  : nothing}
                <button class="move" aria-label=${t("{name} nach oben", { name: p.name })} ?disabled=${i === 0 || this._busy} @click=${() => this._move(i, -1)}>▲</button>
                <button class="move" aria-label=${t("{name} nach unten", { name: p.name })} ?disabled=${i === priorities.length - 1 || this._busy}
                  @click=${() => this._move(i, 1)}>▼</button>
              </div>
              ${editing
                ? html`<form class="conditions" @submit=${(e) => {
                    e.preventDefault();
                    this._saveConditions(p.id, e.target);
                  }}>
                    <span class="small muted">${p.id === "battery"
                      ? t("Der Hausspeicher lädt aus PV erst ab:")
                      : t("{name} bekommt PV- und Speicherenergie erst ab:", { name: p.name })}</span>
                    ${own.map((s) => {
                      const current = p.conditions.find((c) => c.device_id === s.id);
                      return html`<label class="condition">
                        <span>${s.name}${s.kind === "vehicle"
                          ? html` <span class="small muted">(${t("nur wenn angesteckt")})</span>`
                          : s.kind === "heater"
                            ? html` <span class="small muted">(${t("Wassertemperatur")})</span>`
                            : nothing}</span>
                        <span class="pct"><input type="number" name=${s.id} min="0" max="100" step="1"
                          placeholder="–" aria-label=${t("{name} in {unit}", { name: s.name, unit: s.unit ?? "%" })}
                          .value=${current ? String(current.min_pct) : ""}> ${s.unit ?? "%"}</span>
                      </label>`;
                    })}
                    <div class="actions">
                      <button type="submit" class="primary">${t("Übernehmen")}</button>
                      <button type="button" class="text" @click=${() => (this._editing = null)}>${t("Abbrechen")}</button>
                    </div>
                  </form>`
                : nothing}
            </li>`;
          })}
        </ol>
      </section>
    `;
  }

  static styles = [uiSheet, toggleSheet, css`
    :host { display: flex; flex-direction: column; gap: 16px; }
    * { box-sizing: border-box; }
    button { font: inherit; color: inherit; }
    h1 { margin: 0; font-size: 20px; }
    .pending { margin-left: 10px; font-weight: 400; }
    h2 { margin: 0; font-size: 17px; }
    h3 { margin: 0; font-size: 14px; font-weight: 600; }
    p { margin: 0; }
    .muted { color: var(--sf-muted); }
    .small { font-size: 13px; }
    /* The title with the page's switches at its right (phones; on a PC they sit in the menu bar) */
    .title-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .heading > div:first-child { flex: 1 1 260px; min-width: 0; }
    .heading { display: flex; flex-wrap: wrap; gap: 12px; justify-content: space-between; align-items: flex-end; }
    select {
      min-height: 40px; padding: 0 10px; font: inherit; font-size: 14px; border: 1px solid var(--sf-border-strong);
      border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    section { display: flex; flex-direction: column; gap: 10px; }
    /* As many columns as fit, up to the number set */
    .devices { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, max(320px, (100% - (var(--columns) - 1) * 12px) / var(--columns))), 1fr)); gap: 12px; }
    .device { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
    .device > sf-consumer-control { display: grid; flex: 1 0 auto; }
    .card {
      border: 1px solid var(--sf-border); border-radius: 10px; padding: 14px 16px;
      display: flex; flex-direction: column; gap: 12px;
    }
    .log { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; max-height: 480px; overflow-y: auto; }
    .log li { display: grid; grid-template-columns: 5.5em 1fr; gap: 8px; padding: 4px 0; border-bottom: 1px solid var(--sf-border); }
    .settings-log li { grid-template-columns: 7em 1fr; }
    .settings-log .setting { display: block; overflow-wrap: anywhere; }
    .card-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; align-items: flex-start; }
    .priorities { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
    .priorities li { padding: 6px 10px; border-radius: 8px; background: var(--sf-subtle); }
    .priorities .entry { display: flex; align-items: center; gap: 10px; }
    .priorities li.battery { background: var(--sf-primary-bg); }
    .priorities .rank { width: 24px; font-weight: 600; color: var(--sf-muted); }
    .priorities .name { flex: 1; display: flex; flex-direction: column; }
    .priorities .entry button.text, .conditions button.text { width: auto; padding: 0 10px; font-size: 13px; }
    .conditions { display: flex; flex-direction: column; gap: 8px; padding: 10px 0 4px 34px; }
    .condition { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; font-size: 14px; }
    .condition .pct { display: flex; align-items: center; gap: 6px; }
    .condition input {
      width: 80px; min-height: 36px; padding: 0 8px; font: inherit; font-size: 14px; border: 1px solid var(--sf-border-strong);
      border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    .conditions .actions { display: flex; gap: 8px; }
    .conditions button {
      width: auto; height: 36px; border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); cursor: pointer;
    }
    .conditions button.primary { padding: 0 14px; background: var(--sf-primary); border-color: var(--sf-primary); color: var(--sf-on-primary); }
    .priorities .entry button {
      width: 40px; height: 36px; border: 1px solid var(--sf-border-strong); border-radius: 8px;
      background: var(--sf-surface); cursor: pointer;
    }
    button:disabled { cursor: not-allowed; opacity: 0.5; }
    button:focus-visible, select:focus-visible { outline: 2px solid var(--sf-primary); outline-offset: 2px; }
  `];
}

customElements.define("sunflow-control", SunflowControl);
