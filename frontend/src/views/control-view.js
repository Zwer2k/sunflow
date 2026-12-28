import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import "../components/display-toggles.js";
import { uiSheet } from "../lib/ui.js";
import "../components/picker.js";
import { api } from "../lib/api.js";
import { confirmDialog } from "../components/dialog.js";
import { poll } from "../lib/poll.js";
import { CATEGORY_LABELS } from "../lib/format.js";
import { plugInHints } from "../lib/plug-in.js";
import { decimal, locale, t } from "../lib/i18n.js";
import { settingName, settingValue } from "../lib/setting-names.js";
import { toggleSheet } from "../lib/display-toggles.js";
import { ACTION_LABELS } from "../components/control-cards.js";
import { apply, load, setBusy, setError, setTakeover, subscribe } from "../lib/control-store.js";
import { SECTIONS, announceSections, sectionOf } from "../lib/sections.js";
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
    section: { type: String },
    _state: { state: true },
    _pumps: { state: true },
    _editing: { state: true },
    _settingsLog: { state: true },
    _settingsDays: { state: true },
  };

  constructor() {
    super();
    this.section = null;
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

  /** The areas: the fixed ones, with the home batteries only when there are some, each consumer and each heat pump. */
  _sections() {
    const data = this._data;
    const [takeover, battery, priority, log, settings] = SECTIONS.control;
    return [
      takeover,
      ...(data && !data.strategy.available ? [] : [battery]),
      ...(data ? this._orderedDevices(data).map((d) => [d.id, d.name]) : []),
      ...(this._pumps ?? []).map((p) => [p.id, p.name]),
      ...(data && data.priorities.length < 2 ? [] : [priority]),
      log,
      settings,
    ];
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
    clearTimeout(this._takeoverTimer);
  }

  get _data() {
    return this._state.data;
  }

  get _takeover() {
    return this._state.takeover;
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

  _move(index, step) {
    const order = this._data.priorities.map((p) => p.id);
    const target = index + step;
    if (target < 0 || target >= order.length) return undefined;
    [order[index], order[target]] = [order[target], order[index]];
    return apply(() => api.setPriorities(order));
  }

  render() {
    const data = this._data;
    const sections = this._sections();
    // An area not known (yet): a consumer or heat pump until the data is there, then the first
    const section = data && this._pumps !== null ? sectionOf(sections, this.section) : this.section ?? sections[0][0];
    return html`
      <div class="heading">
        <div>
          <div class="title-row">
            <h1>${t("Steuerung")}</h1>
            <sf-display-toggles placement="title" help></sf-display-toggles>
          </div>
          ${section === sections[0][0]
            ? html`<p class="muted help">${t("Eingriffe in Strategie, Ziel und Speichermodus gelten vorübergehend (Dauer im jeweiligen Rahmen), danach gilt wieder der Standard aus den Einstellungen. Steuerung und Priorität gelten dauerhaft.")}
                ${t("Sunflow plant nach jeder Änderung sofort neu.")}</p>`
            : nothing}
        </div>
      </div>
      ${this._state.error ? html`<div class="alert error" role="alert">${this._state.error}</div>` : nothing}
      ${data === null && !this._state.error ? html`<p class="muted">${t("Lade …")}</p>` : nothing}
      ${plugInHints(data?.plug_in_hints)}
      ${this._renderSection(section, data)}
    `;
  }

  _renderSection(section, data) {
    if (section === "takeover") {
      return this._takeover?.devices.length
        ? this._renderTakeover(this._takeover)
        : html`<p class="muted">${t("Noch kein Gerät, das Sunflow steuern kann.")}</p>`;
    }
    if (section === "battery") {
      const batteries = data?.batteries ?? [];
      return html`<sf-battery-control></sf-battery-control>
        <sf-control-log .device=${batteries.length === 1 ? batteries[0].id : null}></sf-control-log>`;
    }
    if (section === "priority") return data ? this._renderPriorities(data.priorities, data.condition_sources) : nothing;
    if (section === "log") return html`<sf-control-log></sf-control-log>`;
    if (section === "settings") return this._settingsLog ? this._renderSettingsLog(this._settingsLog) : nothing;
    if ((this._pumps ?? []).some((p) => p.id === section)) {
      return html`<section class="heat-pump"><sf-heat-pump part="control" .device=${section}></sf-heat-pump></section>
        <sf-control-log .device=${section}></sf-control-log>`;
    }
    // A consumer; until the data is there nothing shows
    return html`<sf-consumer-control .device=${section}></sf-consumer-control>
      <sf-control-log .device=${section}></sf-control-log>`;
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

  _renderTakeover(takeover) {
    const controlled = takeover.enabled ? takeover.devices.filter((d) => d.enabled && !d.blocked).length : 0;
    const summary = takeover.enabled
      ? t("{controlled} von {total} Geräten gesteuert", { controlled, total: takeover.devices.length })
      : t("Aus: Sunflow plant nur");
    const problems = takeover.devices.filter((d) => d.status?.error || d.status?.warning).length;
    return html`
      <section class="card takeover ${takeover.enabled ? "on" : ""}">
        <div class="card-head">
          <div>
            <h2>${t("Sunflow steuert")}</h2>
            <p class="small muted help">${takeover.enabled
              ? t("Sunflow setzt den Plan an den Geräten um. Ausschalten gibt sie zurück: Speicher in Eigenverbrauch und vorherigen Modus, Ladepunkte an ihre eigene Logik.")
              : t("Aus: Sunflow plant nur, die Geräte arbeiten wie bisher.")}</p>
            <p class="small muted">${summary}${problems
              ? html` · <span class="warn-text">${problems === 1 ? t("1 Gerät mit Fehler oder Warnung") : t("{count} Geräte mit Fehler oder Warnung", { count: problems })}</span>`
              : nothing}</p>
          </div>
          <label class="switch">
            <input type="checkbox" .checked=${takeover.enabled} ?disabled=${this._busy}
              @change=${(e) => this._switchTakeover({ enabled: e.target.checked }, e.target)}>
            <span>${takeover.enabled ? t("An") : t("Aus")}</span>
          </label>
        </div>
        ${takeover.paused ? html`<div class="alert warn">⚠ ${takeover.paused}</div>` : nothing}
        ${this._renderTakeoverDevices(takeover)}
      </section>
    `;
  }

  _renderTakeoverDevices(takeover) {
    const time = (iso) => new Date(iso).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    return html`
        <ul class="takeover-devices">
          ${takeover.devices.map((d) => {
            const s = d.status;
            return html`<li>
              <label class="switch">
                <input type="checkbox" .checked=${d.enabled} ?disabled=${this._busy || Boolean(d.blocked)}
                  @change=${(e) => this._switchTakeover({ device_id: d.device_id, device_enabled: e.target.checked }, e.target)}>
                <strong>${d.name}</strong>
                <span class="small muted">${d.kind === "battery" ? t("Speicher") : CATEGORY_LABELS[d.category] ?? ""}</span>
              </label>
              <span class="small status">${d.blocked
                ? t("nicht möglich: {reason}", { reason: d.blocked })
                : !d.enabled
                  ? t("aus – Sunflow plant nur")
                  : !takeover.enabled
                    ? t("nicht gesteuert: Hauptschalter „Sunflow steuert“ (oben rechts) ist aus")
                  : s?.active
                    ? `${ACTION_LABELS[s.action] ?? s.action}${s.power_w ? ` · ${Math.round(s.power_w)} W` : ""}${s.grid_target_w !== null && s.grid_target_w !== undefined
                      ? ` · ${t("Netz-Ziel {power} W", { power: Math.round(s.grid_target_w) })}`
                      : ""}${s.phases ? ` · ${s.phases === 1 ? t("1 Phase") : t("{count} Phasen", { count: s.phases })}` : ""}${s.limit_w !== null && s.limit_w !== undefined
                      ? ` · ${t("PV begrenzt auf {power} W", { power: Math.round(s.limit_w) })}`
                      : ""} · ${s.reason}${s.last_write ? ` · ${t("zuletzt geschrieben {time}", { time: time(s.last_write) })}` : ""}`
                    : s?.reason ?? t("startet mit der nächsten Minute")}</span>
              ${d.kind === "loadpoint" && d.enabled && takeover.enabled
                ? html`<span class="small muted help">${t("Wird der Ladepunkt auch an anderer Stelle gesteuert (z. B. eine Automation oder ein Zeitplan), dort ausschalten – sonst schalten zwei Steuerungen gegeneinander.")}</span>`
                : nothing}
              ${s?.error ? html`<span class="small warn-text">${t("Fehler: {error} – nächster Versuch in einer Minute", { error: s.error })}</span>` : nothing}
              ${s?.note ? html`<span class="small muted">${s.note}</span>` : nothing}
              ${s?.warning ? html`<span class="small warn-text">⚠ ${s.warning}</span>` : nothing}
            </li>`;
          })}
        </ul>
    `;
  }

  async _switchTakeover(body, input) {
    const takeover = this._takeover;
    // A device switched on while the main switch is off would still not be controlled
    if (body.device_enabled === true && !takeover.enabled) body = { ...body, enabled: true };
    const on = body.enabled === true || body.device_enabled === true;
    const willControl = on && (body.enabled ?? takeover.enabled) && takeover.devices.some((d) => (d.device_id === body.device_id ? body.device_enabled : d.enabled));
    if (willControl && !(await confirmDialog({
      title: t("Sunflow steuern lassen?"),
      text: (body.enabled && !takeover.enabled && body.device_id ? `${t("Der Hauptschalter „Sunflow steuert“ wird mit eingeschaltet.")}\n\n` : "") +
        `${t("Sunflow schaltet dann laufend an den Geräten: am Wechselrichter Passiv-Modus mit Lade- und Entladefenster (der Betriebsmodus wird einmalig umgestellt), an Ladepunkten Laden starten und sperren.")}\n\n${t("Ausschalten gibt alles zurück.")}`,
      confirm: t("Einschalten"),
    }))) {
      input.checked = !input.checked;
      return;
    }
    setBusy(true);
    try {
      setTakeover(await api.setTakeover(body, willControl));
      setError(null);
      // The background loop applies it within a minute; show the result then
      clearTimeout(this._takeoverTimer);
      this._takeoverTimer = setTimeout(() => load(), 65_000);
    } catch (err) {
      setError(t("Steuerung nicht umgeschaltet: {error}", { error: err.message }));
      input.checked = !input.checked;
    } finally {
      setBusy(false);
    }
  }

  _orderedDevices(data) {
    const rank = Object.fromEntries(data.priorities.map((p, i) => [p.id, i]));
    return [...data.devices].sort((a, b) => (rank[a.id] ?? 99) - (rank[b.id] ?? 99));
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
                <button aria-label=${t("{name} nach oben", { name: p.name })} ?disabled=${i === 0 || this._busy} @click=${() => this._move(i, -1)}>▲</button>
                <button aria-label=${t("{name} nach unten", { name: p.name })} ?disabled=${i === priorities.length - 1 || this._busy}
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
    .card {
      border: 1px solid var(--sf-border); border-radius: 10px; padding: 14px 16px;
      display: flex; flex-direction: column; gap: 12px;
    }
    .takeover.on { border-color: var(--sf-primary); }
    .takeover-devices { list-style: none; margin: 10px 0 0; padding: 0; display: grid; gap: 8px; }
    .takeover-devices li { display: flex; flex-direction: column; gap: 2px; }
    .takeover-devices .status { padding-left: 26px; }
    .switch { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; font-size: 14px; }
    .switch input { width: 18px; height: 18px; margin: 0; }
    .alert.warn { padding: 10px 14px; border-radius: 8px; background: var(--sf-warn-bg); color: var(--sf-warn-text); margin-top: 8px; }
    .warn-text { color: var(--sf-warn-text); }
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
