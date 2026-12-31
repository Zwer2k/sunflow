import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { uiSheet } from "../lib/ui.js";
import "./picker.js";
import "./target-dial.js";
import { confirmDialog } from "./dialog.js";
import { api } from "../lib/api.js";
import { poll } from "../lib/poll.js";
import { CATEGORY_LABELS, formatPower, formatValue } from "../lib/format.js";
import { STRATEGIES, strategyDetails } from "../lib/strategies.js";
import { locale, t } from "../lib/i18n.js";
import { MODES, currentMode, defaultTarget, targetRange, modeChanges, defaultDuration, deviceOverride, durationFields, untilFor, untilText } from "../lib/device-modes.js";
import { toggleSheet } from "../lib/display-toggles.js";
import { apply, subscribe } from "../lib/control-store.js";
import { actionLabel, doing, notHandedBack, pageLink, renderNow, renderProblems, testLink, when } from "../lib/control-status.js";

/**
 * The cards of the control, each usable on its own: on the page "Steuerung" and on the page of one device.
 * They share their data (lib/control-store.js): one load serves every card on a page.
 * - sf-takeover: whether Sunflow controls, the main switch and one per device, the heat pumps besides (also in the settings);
 * - sf-battery-control: strategy of the home batteries and the use of each one;
 * - sf-consumer-control device="<id>": mode, target and plan of one consumer (wallbox, heat, own load);
 * - sf-control-log [device="<id>"]: what Sunflow wrote to the devices, and changes by others.
 */

// Writes of the log that are no battery or charge action
const LOG_ACTIONS = {
  take_over: t("Steuerung übernommen"),
  mode: t("Modus zurückgestellt"),
  authorize: t("Ladevorgang freigegeben"),
  pv_set: t("PV begrenzt"),
  pv_release: t("PV-Begrenzung aufgehoben"),
  phases_one: t("auf 1 Phase"),
  phases_three: t("auf 3 Phasen"),
  phases_restore: t("Phasenmodus zurückgestellt"),
  wake: t("Auto geweckt"),
  reload: t("Keine Werte"),
  warning: t("Warnung"),
  heat_pump: t("Wärmepumpe"),
};
const LOG_HOURS = { 24: t("24 Stunden"), 72: t("3 Tage"), 336: t("14 Tage") };
// More rows make the page slow and say nothing more
const LOG_ROWS = 300;
const LOG_REFRESH_MS = 30 * 1000;

/** What a call wrote: its values (a direct write carries its instruction along, a JSON body its fields), else what it did. */
function written({ service, data }) {
  const { spec, ...values } = data ?? {};
  const shown = Object.values(values).flatMap((value) => (typeof value === "object" ? Object.values(value ?? {}) : [value]));
  return shown.join(", ") || spec?.method || service;
}
const KIND_LABELS = { vehicle: t("Wallbox"), heater: t("Wärme"), load: t("Verbraucher") };
const HEAT_PUMP_KEEPS = t("Eine Wärmepumpe behält, was zuletzt geschrieben wurde; hatte Sunflow sie ausgeschaltet, gibt es sie wieder frei.");
const DURATIONS = {
  midnight: t("bis Mitternacht"),
  hours4: t("4 Stunden"),
  open: t("bis auf Weiteres"),
};
// A change at a wallbox lasts until the car is unplugged by default
const SESSION = { session: t("bis Ladeende") };

const time = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });
const dayTime = new Intl.DateTimeFormat(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });

/** Styles the cards and the page "Steuerung" share. */
export const controlSheet = css`
  * { box-sizing: border-box; }
  button { font: inherit; color: inherit; }
  h2 { margin: 0; font-size: 17px; }
  h3 { margin: 0; font-size: 14px; font-weight: 600; }
  p { margin: 0; }
  .muted { color: var(--sf-muted); }
  .small { font-size: 13px; }
  select.mini { font-size: 12px; min-height: 28px; padding: 0 6px; border-radius: 6px; }
  select {
    min-height: 40px; padding: 0 10px; font: inherit; font-size: 14px; border: 1px solid var(--sf-border-strong);
    border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
  }
  .card {
    border: 1px solid var(--sf-border); border-radius: 10px; padding: 14px 16px;
    display: flex; flex-direction: column; gap: 12px;
  }
  .card-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; align-items: flex-start; }
  .head-actions { display: flex; gap: 6px; align-items: center; }
  .head-end { display: flex; flex-wrap: wrap; gap: 8px; align-items: flex-end; }
  .duration { display: flex; align-items: center; gap: 8px; }
  .strategy-details summary { cursor: pointer; color: var(--sf-primary-text); }
  .strategy-details ul { margin: 6px 0 0; padding-left: 18px; display: grid; gap: 4px; }
  .switch { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; font-size: 14px; }
  .switch input { width: 18px; height: 18px; margin: 0; }
  .warn-text { color: var(--sf-warn-text); }
  .pin {
    width: 34px; height: 34px; display: inline-flex; align-items: center; justify-content: center; padding: 0;
    border: 1px solid var(--sf-border); border-radius: 8px; background: transparent; cursor: pointer; color: var(--sf-muted);
  }
  .pin svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
  .pin.on { background: var(--sf-primary-bg); border-color: var(--sf-primary); color: var(--sf-primary-text); }
  .pin.on svg { fill: currentColor; }
  .chip {
    font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 12px;
    background: var(--sf-warn-bg); color: var(--sf-warn-text);
  }
  .segmented { display: flex; flex-wrap: wrap; gap: 4px; background: var(--sf-subtle); padding: 4px; border-radius: 10px; }
  .segmented button {
    flex: 1 1 auto; min-height: 40px; padding: 0 12px; border: 0; border-radius: 8px; background: transparent;
    cursor: pointer; font-size: 14px; color: var(--sf-muted);
  }
  .segmented button.on { background: var(--sf-surface); color: var(--sf-text); font-weight: 600; box-shadow: 0 1px 2px rgb(0 0 0 / 0.1); }
  .segmented button .std { display: block; font-size: 11px; font-weight: 400; color: var(--sf-muted); }
  .link {
    align-self: flex-start; border: 0; background: none; padding: 0; color: var(--sf-primary-text);
    text-decoration: underline; cursor: pointer; font-size: 13px;
  }
  .link.inline { font-size: inherit; }
  .log-filters { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .log-filters .device-filter { flex: 1 1 200px; max-width: 320px; }
  .log { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; max-height: 480px; overflow-y: auto; }
  .log li { display: grid; grid-template-columns: 5.5em 1fr; gap: 8px; padding: 4px 0; border-bottom: 1px solid var(--sf-border); }
  .log li.foreign { background: var(--sf-warn-bg); border-radius: 6px; padding: 4px 6px; }
  .log .calls { display: block; overflow-wrap: anywhere; }
  button:disabled { cursor: not-allowed; opacity: 0.5; }
  button:focus-visible, select:focus-visible { outline: 2px solid var(--sf-primary); outline-offset: 2px; }
  /* Fingers need about 40 px; with a mouse the compact size stays */
  @media (pointer: coarse) {
    .pin { min-width: 40px; min-height: 40px; }
    .link { padding: 10px 0; }
  }
`;

/** A card that follows the shared control state. */
class ControlCard extends LitElement {
  static properties = { _state: { state: true } };

  connectedCallback() {
    super.connectedCallback();
    this._stop = subscribe((state) => (this._state = state));
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._stop?.();
  }

  get _busy() {
    return this._state?.busy ?? false;
  }
}

/** Whether Sunflow controls: the main switch and one per device, with the state of each. */
class SunflowTakeover extends ControlCard {
  render() {
    const takeover = this._state?.takeover;
    return html`${this.hasAttribute("errors") && this._state?.error ? html`<div class="alert warn" role="alert">${this._state.error}</div>` : nothing}
      ${takeover ? this._renderTakeover(takeover) : nothing}`;
  }

  _renderTakeover(takeover) {
    const { devices, enabled } = takeover;
    const controlled = devices.filter((d) => d.enabled && d.status?.active).length;
    const problems = devices.filter((d) => d.status?.error || d.status?.warning).length;
    const pumps = devices.some((d) => d.kind === "heat_pump");
    return html`
      <section class="card takeover ${enabled ? "on" : ""}">
        <div>
          <h2>${t("Sunflow steuert")}</h2>
          ${enabled
            ? html`<p class="small muted help">${t("Sunflow setzt den Plan an den Geräten um. Ausschalten gibt sie zurück: Speicher in Eigenverbrauch und vorherigen Modus, Wallboxen an ihre eigene Logik; Verbraucher ohne eigene Regelung gehen aus.")}${pumps ? ` ${HEAT_PUMP_KEEPS}` : ""}</p>`
            : nothing}
          <p class="small muted">${enabled
            ? t("{controlled} von {total} Geräten gesteuert", { controlled, total: devices.length })
            : t("Aus: Sunflow plant nur, die Geräte arbeiten wie bisher.")}${problems
            ? html` · <span class="warn-text">${problems === 1 ? t("1 Gerät mit Fehler oder Warnung") : t("{count} Geräte mit Fehler oder Warnung", { count: problems })}</span>`
            : nothing}</p>
        </div>
        ${takeover.paused ? html`<div class="alert warn">⚠ ${takeover.paused}</div>` : nothing}
        <label class="switch main">
          <input type="checkbox" .checked=${enabled} ?disabled=${this._busy}
            @change=${(e) => this._switchTakeover({ enabled: e.target.checked }, e.target)}>
          <strong>${t("Hauptschalter")}</strong>
          <span class="muted">${enabled ? t("An") : t("Aus")}</span>
        </label>
        ${devices.length
          ? this._renderTakeoverDevices(takeover)
          : html`<p class="small muted">${t("Noch kein Gerät, das Sunflow steuern kann.")}</p>`}
      </section>
    `;
  }

  _deviceState(takeover, device) {
    if (device.kind === "heat_pump") return device.status.reason;
    const held = notHandedBack(takeover, device);
    if (held) return held;
    if (device.blocked) return t("nicht möglich: {reason}", { reason: device.blocked });
    if (!device.enabled) return t("aus – Sunflow plant nur");
    if (!takeover.enabled) return t("nicht gesteuert: Hauptschalter „Sunflow steuert“ ist aus");
    const s = device.status;
    if (!s?.active) return s?.reason ?? t("beginnt gleich");
    return [
      doing(device),
      // The reason of a PV inverter without battery says it
      s.limit_w !== null && device.kind !== "pv" ? t("PV begrenzt auf {power}", { power: formatValue(s.limit_w, "W") }) : null,
      s.reason,
      s.last_write ? t("zuletzt geschrieben {time}", { time: when(s.last_write) }) : null,
    ].filter(Boolean).join(" · ");
  }

  _renderTakeoverDevices(takeover) {
    const name = (d, kind) => html`<strong>${d.name}</strong> <span class="small muted">${kind}</span>`;
    return html`
        <ul class="takeover-devices">
          ${takeover.devices.map((d) => html`<li>
              ${d.kind === "heat_pump"
                ? html`<span class="switch no-switch">${name(d, t("Wärmepumpe"))}</span>`
                : html`<label class="switch">
                    <input type="checkbox" .checked=${d.enabled} ?disabled=${this._busy || Boolean(d.blocked)}
                      @change=${(e) => this._switchTakeover({ device_id: d.device_id, device_enabled: e.target.checked }, e.target)}>
                    ${name(d, d.kind === "battery" ? t("Speicher") : CATEGORY_LABELS[d.category] ?? "")}
                  </label>`}
              <span class="small status">${this._deviceState(takeover, d)}
                ${d.kind === "heat_pump"
                  ? pageLink(this, t("Modus ändern"), { view: "control", step: d.device_id })
                  : d.blocked ? testLink(this) : nothing}</span>
              ${renderProblems(d.status)}
            </li>`)}
        </ul>
        ${takeover.enabled && takeover.devices.some((d) => d.kind === "loadpoint" && d.enabled)
          ? html`<p class="small muted help">${t("Wird eine Wallbox oder ein Verbraucher auch an anderer Stelle gesteuert (z. B. durch eine Automation oder einen Zeitplan), dort ausschalten – sonst schalten zwei Steuerungen gegeneinander.")}</p>`
          : nothing}
    `;
  }

  async _switchTakeover(body, input) {
    const takeover = this._state.takeover;
    // A device switched on while the main switch is off would still not be controlled
    if (body.device_enabled === true && !takeover.enabled) body = { ...body, enabled: true };
    const on = body.enabled === true || body.device_enabled === true;
    const willControl = on && (body.enabled ?? takeover.enabled) && takeover.devices.some((d) => (d.device_id === body.device_id ? body.device_enabled : d.enabled));
    const pump = takeover.devices.some((d) => d.kind === "heat_pump" && d.enabled);
    if (willControl && !(await confirmDialog({
      title: t("Sunflow steuern lassen?"),
      text: (body.enabled && !takeover.enabled && body.device_id ? `${t("Der Hauptschalter „Sunflow steuert“ wird mit eingeschaltet.")}\n\n` : "") +
        [
          takeover.devices.some((d) => d.kind !== "heat_pump") && t("Sunflow schaltet dann laufend an den Geräten: Es lädt, hält und entlädt Speicher (wenn nötig stellt es dafür einmalig den Betriebsmodus des Wechselrichters um), startet und stoppt Wallboxen und Verbraucher und begrenzt die PV, wenn der Plan es verlangt."),
          pump && t("Bei der Wärmepumpe mit „Lernen + Regeln“ stellt Sunflow den Vorlauf."),
        ].filter(Boolean).join(" ") +
        `\n\n${pump ? `${t("Ausschalten gibt die Geräte zurück.")} ${HEAT_PUMP_KEEPS}` : t("Ausschalten gibt alles zurück.")}`,
      confirm: t("Einschalten"),
    }))) {
      input.checked = !input.checked;
      return;
    }
    if (!(await apply(() => api.setTakeover(body, willControl)))) input.checked = !input.checked;
  }

  static styles = [uiSheet, toggleSheet, controlSheet, css`
    :host { display: block; }
    .takeover.on { border-color: var(--sf-primary); }
    .switch.main { padding-bottom: 12px; border-bottom: 1px solid var(--sf-border); }
    .takeover-devices { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
    .takeover-devices li { display: flex; flex-direction: column; gap: 2px; }
    .takeover-devices li > :not(.switch), .no-switch { padding-left: 26px; }
    .alert.warn { padding: 10px 14px; border-radius: 8px; background: var(--sf-warn-bg); color: var(--sf-warn-text); margin: 8px 0; }
  `];
}

customElements.define("sf-takeover", SunflowTakeover);

/** The home batteries: the strategy, and per battery follow the plan, hold its energy or let it run on its own. */
class SunflowBatteryControl extends ControlCard {
  static properties = { _duration: { state: true } };

  constructor() {
    super();
    this._duration = "midnight";
  }

  _setStrategy(strategy) {
    const data = this._state.data.strategy;
    if (strategy === data.default) return apply(() => api.clearStrategyOverride());
    return apply(() => api.setStrategyOverride({ strategy, until: untilFor(this._duration) }));
  }

  /** How long changes of the battery strategy and mode last. */
  _renderDuration() {
    return html`<label class="duration">
      <span class="small muted">${t("Eingriffe gelten")}</span>
      <select aria-label=${t("Eingriffe gelten")} @change=${(e) => (this._duration = e.target.value)}>
        ${Object.entries(DURATIONS).map(
          ([value, label]) => html`<option value=${value} ?selected=${this._duration === value}>${label}</option>`,
        )}
      </select>
    </label>`;
  }

  render() {
    const data = this._state?.data;
    if (!data?.strategy.available) return nothing;
    const strategy = data.strategy;
    return html`
      <section class="card">
        <div class="card-head">
          <div>
            <h2>${t("Hausspeicher")}</h2>
            <span class="small muted">${t("Standard: {strategy}", { strategy: STRATEGIES[strategy.default].short })}</span>
          </div>
          <div class="head-end">
            ${strategy.override
              ? html`<span class="chip">${STRATEGIES[strategy.effective].short} · ${untilText(strategy.override.until)}</span>`
              : nothing}
            ${this._renderDuration()}
          </div>
        </div>
        <div class="segmented strategies" role="group" aria-label=${t("Strategie Hausspeicher")}>
          ${Object.entries(STRATEGIES).map(
            ([value, { short, tiny, label }]) => html`<button aria-pressed=${strategy.effective === value} ?disabled=${this._busy}
              class=${strategy.effective === value ? "on" : ""} title=${label} @click=${() => this._setStrategy(value)}>
              <span class="long">${short}</span><span class="tiny">${tiny}</span></button>`,
          )}
        </div>
        ${strategyDetails(strategy.effective, { alwaysShown: true })}
        ${strategy.override
          ? html`<button class="link" @click=${() => apply(() => api.clearStrategyOverride())}>${t("Zurück zum Standard")}</button>`
          : nothing}
        ${this._renderBatteryModes(data.batteries ?? [])}
      </section>
    `;
  }

  _renderBatteryModes(batteries) {
    const modes = [
      [null, t("Nach Plan")],
      ["hold", t("Halten")],
      ["self", t("Selbst regeln")],
    ];
    const hints = {
      hold: t("Gibt nichts ab, PV darf ihn weiter laden – z. B. Energie für später aufheben."),
      self: t("Sunflow steuert ihn nicht, er regelt im Eigenverbrauch selbst; der Plan rechnet mit ihm, ohne ihn zu zwingen."),
    };
    return html`<div class="battery-modes">
      ${batteries.map((b) => {
        const mode = b.override?.mode ?? null;
        return html`<div class="battery-mode">
          <div class="battery-mode-head">
            <strong>${b.name}</strong>
            ${b.override ? html`<span class="chip">${modes.find(([m]) => m === mode)[1]} · ${untilText(b.override.until)}</span>` : nothing}
          </div>
          ${renderNow(this._state.takeover, b.id, this)}
          <div class="segmented" role="group" aria-label=${t("Nutzung von {name}", { name: b.name })}>
            ${modes.filter(([value]) => value !== "hold" || b.can_hold !== false || mode === "hold").map(([value, label]) => html`<button aria-pressed=${mode === value} ?disabled=${this._busy}
              class=${mode === value ? "on" : ""}
              @click=${() => apply(() => (value === null
                ? api.clearBatteryOverride(b.id)
                : api.setBatteryOverride(b.id, { mode: value, until: untilFor(this._duration) })))}>${label}</button>`)}
          </div>
          ${mode ? html`<span class="small muted">${hints[mode]}</span>` : nothing}
          ${b.can_hold === false ? html`<span class="small muted">${t("Dieser Speicher lässt sich nicht halten: Er deckt den Verbrauch immer selbst.")}</span>` : nothing}
        </div>`;
      })}
    </div>`;
  }

  static styles = [uiSheet, toggleSheet, controlSheet, css`
    :host { display: block; }
    .battery-modes { display: grid; gap: 12px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--sf-border); }
    .battery-mode { display: grid; gap: 6px; }
    .battery-mode-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; }
    .strategies .tiny { display: none; }
    @media (max-width: 600px) {
      /* The four strategies in one row on a phone, with their tiny names */
      .strategies { flex-wrap: nowrap; gap: 2px; padding: 3px; }
      .strategies button { flex: 1 1 auto; min-width: 0; padding: 0 4px; font-size: 13px; white-space: nowrap; }
      .strategies .long { display: none; }
      .strategies .tiny { display: inline; }
    }
  `];
}

/** One consumer: its mode, its target, what is planned for it and how long a change lasts. */
class SunflowConsumerControl extends ControlCard {
  static properties = { device: { type: String } };

  constructor() {
    super();
    this.device = null;
  }

  _setDevice(device, changes) {
    const next = deviceOverride(device, changes);
    if (next === null) return apply(() => api.clearDeviceOverride(device.id));
    return apply(() => api.setDeviceOverride(device.id, next));
  }

  _setMode(device, mode) {
    return this._setDevice(device, modeChanges(device, mode));
  }

  /** How long a consumer's change lasts; shown once something was changed. */
  _renderDeviceDuration(device) {
    const override = device.override;
    const options = { ...(defaultDuration(device) === "session" ? SESSION : {}), ...DURATIONS };
    const current = override.until_done ? "session" : override.until === null ? "open" : "at";
    return html`<select class="mini" aria-label=${t("Änderung von {name} gilt", { name: device.name })} ?disabled=${this._busy}
      @change=${(e) => apply(() => api.setDeviceOverride(device.id, { ...override, ...durationFields(e.target.value) }))}>
      ${current === "at" ? html`<option value="at" selected disabled>${untilText(override.until)}</option>` : nothing}
      ${Object.entries(options).map(([value, label]) => html`<option value=${value} ?selected=${current === value}>${label}</option>`)}
    </select>`;
  }

  /** Wallbox with several vehicles: which one is plugged in, and the choice by hand. */
  _renderVehicle(device) {
    const v = device.vehicle;
    // The scanned card in the brackets, also when it belongs to no vehicle
    // A card with a name shows its name instead of the number
    const card = device.card_label ?? (device.card !== null && device.card !== undefined ? t("Karte {card}", { card: device.card }) : null);
    const how = v?.method_key === "card" && card ? card : [v?.method, card].filter(Boolean).join(", ");
    return html`
      <div class="row vehicle">
        <svg class="car" viewBox="0 0 24 24" role="img" aria-label=${t("Fahrzeug")}><path d="M3 16v-4l2-5h14l2 5v4zM3 16v3h3v-3M18 16v3h3v-3M7 12h0M17 12h0"></path></svg>
        ${device.manual_choice
          ? html`<sf-picker label=${t("Fahrzeug an {name}", { name: device.name })} hide-values ?disabled=${this._busy}
              empty-label=${t("automatisch erkennen")} .value=${device.selected_vehicle ?? ""}
              .options=${[...device.vehicles.map((o) => ({ value: o.id, label: o.name })), { value: "other", label: t("Anderes Auto (Gast)") }]}
              @change=${(e) => apply(() => api.chooseVehicle(device.id, e.detail.value || null))}></sf-picker>`
          : nothing}
        <span class="small">${v ? html`<strong>${v.name}</strong>` : html`<span class="muted">${device.selected_vehicle === "other" ? t("Wallbox regelt selbst") : t("nicht erkannt")}</span>`}${how
          ? html` <span class="muted">(${how})</span>`
          : nothing}</span>
        ${device.aux_battery ? this._renderAuxBattery(device.aux_battery) : nothing}
      </div>
    `;
  }

  /** A load with a battery of its own: ready or not, and "plugged in now" by hand. */
  _renderCharger(device) {
    const charger = device.charger;
    // The last result already says ready or not (e.g. "Not ready to charge (test drew no power)")
    const state = charger.testing ? t("Probeladung läuft …") : charger.note ?? (charger.ready ? t("Ladebereit") : t("Nicht ladebereit"));
    return html`
      <div class="row">
        <span class="small ${charger.ready ? "" : "muted"}">${state}</span>
        ${charger.manual
          ? html`<button class="plugged" ?disabled=${this._busy}
              @click=${() => apply(() => api.setPlugged(device.id, !charger.ready))}>
              ${charger.ready ? t("Nicht mehr eingesteckt") : t("Jetzt eingesteckt")}</button>`
          : nothing}
      </div>
    `;
  }

  /** Voltage of the car's 12 V battery and a running top-up. */
  _renderAuxBattery(aux) {
    const low = aux.voltage !== null && aux.voltage < aux.min_voltage;
    const until = aux.charging_until
      ? new Date(aux.charging_until).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })
      : null;
    return html`<span class="small">· ${t("12-V-Batterie")}
      <span class=${low ? "warn-text" : ""}>${aux.voltage !== null ? `${aux.voltage.toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 2 })} V` : t("nicht lesbar")}</span>${until
        ? html` <span class="muted">· ${t("wird bis {time} nachgeladen", { time: until })}</span>`
        : nothing}</span>`;
  }

  render() {
    const device = this._state?.data?.devices.find((d) => d.id === this.device);
    if (!device) return nothing;
    const mode = currentMode(device);
    const unit = device.kind === "heater" ? "°C" : "%";
    const targets = targetRange(device);
    const targetOverride = device.override?.target ?? null;
    const status = [
      formatPower(device.power_w, device.power_display),
      device.level !== null && device.level !== undefined ? `${device.level_estimated ? "≈ " : ""}${Math.round(device.level)} ${unit}` : device.level_unknown ? t("Ladestand unbekannt") : null,
      device.kind === "vehicle" && device.connected === false ? t("nicht angesteckt") : null,
    ].filter(Boolean);
    return html`
      <article class="card">
        <div class="card-head">
          <div>
            <h3>${device.name}</h3>
            <span class="small muted">${CATEGORY_LABELS[device.category] ?? KIND_LABELS[device.kind] ?? t("Verbraucher")} · ${status.join(" · ")}</span>
          </div>
          <div class="head-actions">
            ${device.override ? this._renderDeviceDuration(device) : nothing}
            <button class="pin ${device.live ? "on" : ""}" aria-pressed=${Boolean(device.live)} ?disabled=${this._busy}
              title=${device.live ? t("Nicht mehr in Live zeigen") : t("Schnellsteuerung in Live zeigen")}
              aria-label=${t("Schnellsteuerung von {name} in Live zeigen", { name: device.name })}
              @click=${() => apply(() => api.setLiveControl(device.id, !device.live))}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 3h6l-1 6 3 3v2H7v-2l3-3zM12 14v7"></path></svg>
            </button>
          </div>
        </div>
        ${device.vehicles?.length ? this._renderVehicle(device) : nothing}
        ${device.charger ? this._renderCharger(device) : nothing}
        <div class="segmented modes" role="group" aria-label=${t("Modus {name}", { name: device.name })}>
          ${Object.entries(MODES).map(
            ([value, label]) => html`<button aria-pressed=${mode === value} ?disabled=${this._busy}
              class=${mode === value ? "on" : ""} @click=${() => this._setMode(device, value)}>
              ${label}${value === device.default.strategy ? html`<span class="std">${t("Standard")}</span>` : nothing}
            </button>`,
          )}
        </div>
        ${targets
          ? html`<div class="row">
              <span class="small muted">${t("Ziel")}</span>
              <div class="segmented small-buttons" role="group" aria-label=${t("Ziel {name}", { name: device.name })}>
                <button class=${targetOverride === null ? "on" : ""} aria-pressed=${targetOverride === null} ?disabled=${this._busy}
                  @click=${() => this._setDevice(device, { target: null })}>
                  ${t("Standard")}${defaultTarget(device) !== null ? html`<span class="std">${defaultTarget(device)} ${unit}</span>` : nothing}
                </button>
                ${targets.presets.map(
                  (target) => html`<button class=${targetOverride === target ? "on" : ""} aria-pressed=${targetOverride === target} ?disabled=${this._busy}
                    @click=${() => this._setDevice(device, { target })}>${target} ${unit}</button>`,
                )}
                ${this._renderDial(device, targets, !targets.presets.includes(targetOverride) && targetOverride !== null)}
              </div>
            </div>`
          : nothing}
        <div class="plan small">
          ${renderNow(this._state.takeover, device.id, this)}
          <span>${device.reason
            ? html`<span class="muted">${t("Nicht eingeplant: {reason}", { reason: device.reason })}</span>`
            : device.windows.length
              ? t("Geplant: {windows}", {
                  windows: device.windows
                    .slice(0, 3)
                    .map((w) => `${dayTime.format(new Date(w.start))}–${time.format(new Date(w.end))} (${formatValue(w.energy_wh, "Wh")})`)
                    .join(" · "),
                })
              : html`<span class="muted">${t("Kein Zeitfenster geplant")}</span>`}</span>
        </div>
        ${device.override
          ? html`<button class="link" @click=${() => apply(() => api.clearDeviceOverride(device.id))}>${t("Zurück zum Standard")}</button>`
          : nothing}
      </article>
    `;
  }

  /** Any other target with the knob; shows the value once it is not one of the presets. */
  _renderDial(device, targets, custom) {
    return html`<sf-target-dial .value=${device.override?.target ?? null} .defaultValue=${defaultTarget(device)}
      .min=${targets.min} .max=${targets.max} unit=${targets.unit} ?active=${custom} ?disabled=${this._busy}
      text=${custom ? "" : "±"} label=${t("Beliebiges Ziel für {name}", { name: device.name })}
      @change=${(e) => this._setDevice(device, { target: e.detail.value })}></sf-target-dial>`;
  }

  static styles = [uiSheet, toggleSheet, controlSheet, css`
    :host { display: block; }
    .car { width: 20px; height: 20px; fill: none; stroke: var(--sf-muted); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; flex: none; }
    .segmented.small-buttons button, .segmented.small-buttons sf-target-dial::part(button) { min-height: 36px; font-size: 13px; }
    @media (max-width: 600px) {
      /* The modes in one row on a phone, as are Standard, the presets and the knob */
      .segmented.modes, .segmented.small-buttons { flex-wrap: nowrap; gap: 2px; padding: 3px; }
      .segmented.modes button { min-width: 0; padding: 0 5px; font-size: 13px; white-space: nowrap; }
      .segmented.small-buttons button, .segmented.small-buttons sf-target-dial::part(button) { padding: 0 6px; white-space: nowrap; }
      .segmented.small-buttons button { flex: 1 1 auto; min-width: 0; }
      .segmented.small-buttons sf-target-dial::part(button) { min-width: 36px; }
    }
    .row { display: flex; flex-direction: column; gap: 6px; }
    .row.vehicle { flex-direction: row; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
    .row.vehicle sf-picker { flex: 1 1 200px; max-width: 320px; }
    button.plugged {
      align-self: flex-start; min-height: 40px; padding: 0 14px; border: 1px solid var(--sf-border-strong); border-radius: 8px;
      background: var(--sf-surface); cursor: pointer; font-weight: 500;
    }
    .plan { display: grid; gap: 4px; padding: 8px 10px; border-radius: 8px; background: var(--sf-subtle); }
  `];
}

/**
 * What Sunflow wrote to the controlled devices, with write errors, and changes that did not come from Sunflow.
 * With "device" only that device's entries and no choice of the device.
 */
class SunflowControlLog extends ControlCard {
  static properties = {
    device: { type: String },
    _log: { state: true },
    _logDevice: { state: true },
    _logHours: { state: true },
    _logForeign: { state: true },
    _logErrors: { state: true },
  };

  constructor() {
    super();
    this.device = null;
    this._log = null;
    this._logDevice = "";
    this._logHours = 24;
    this._logForeign = false;
    this._logErrors = false;
  }

  connectedCallback() {
    super.connectedCallback();
    this._loadLog();
    this._stopLog = poll(() => this._loadLog(), LOG_REFRESH_MS);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._stopLog?.();
  }

  updated(changed) {
    if (changed.has("device") && changed.get("device") !== undefined) this._loadLog();
  }

  async _loadLog() {
    try {
      this._log = (await api.controlLog(this._logHours, this.device ?? this._logDevice)).entries;
    } catch {
      // Not essential: the rest of the page still works
      this._log = null;
    }
  }

  _setLogFilter(changes) {
    Object.assign(this, changes);
    this._loadLog();
  }

  /** Devices to filter the log by: those Sunflow took over and those with entries (the heat pump among them). */
  _logDevices(takeover, log) {
    const devices = takeover.map((d) => ({ device_id: d.device_id, name: d.name }));
    for (const entry of log) {
      if (entry.device_id && !devices.some((d) => d.device_id === entry.device_id)) devices.push({ device_id: entry.device_id, name: entry.device });
    }
    if (this._logDevice && !devices.some((d) => d.device_id === this._logDevice)) devices.push({ device_id: this._logDevice, name: this._logDevice });
    return devices;
  }

  render() {
    const log = this._log;
    const takeover = this._state?.takeover?.devices ?? [];
    if (!log || !(this.device || takeover.length || log.length || this._logDevice)) return nothing;
    const entries = log
      .filter((e) => (!this._logForeign || e.kind === "extern") && (!this._logErrors || e.error || e.action === "warning"))
      .slice(0, LOG_ROWS);
    const categories = Object.fromEntries(takeover.map((d) => [d.device_id, d.category]));
    return html`
      <section class="card">
        <div class="card-head">
          <div>
            <h2>${t("Protokoll")}</h2>
            <p class="small muted help">${t("Was Sunflow an den gesteuerten Geräten geschrieben hat, mit Schreibfehlern (ein Fehler, der jede Minute wiederkommt, steht einmal da) – und Änderungen, die nicht von Sunflow kamen, mit dem, was Home Assistant über den Auslöser weiß.")}
              ${t("Geprüft wird jede Minute.")}</p>
          </div>
        </div>
        <div class="log-filters">
          ${this.device
            ? nothing
            : html`<sf-picker class="device-filter" label=${t("Gerät")} hide-values empty-label=${t("Alle Geräte")} .value=${this._logDevice ?? ""}
                .options=${this._logDevices(takeover, log).map((d) => ({ value: d.device_id, label: d.name }))}
                @change=${(e) => this._setLogFilter({ _logDevice: e.detail.value })}></sf-picker>`}
          <select aria-label=${t("Zeitraum")} @change=${(e) => this._setLogFilter({ _logHours: Number(e.target.value) })}>
            ${Object.entries(LOG_HOURS).map(
              ([hours, label]) => html`<option value=${hours} ?selected=${this._logHours === Number(hours)}>${label}</option>`,
            )}
          </select>
          <label class="switch small">
            <input type="checkbox" .checked=${this._logForeign} @change=${(e) => (this._logForeign = e.target.checked)}>
            <span>${t("nur fremde Änderungen")}</span>
          </label>
          <label class="switch small">
            <input type="checkbox" .checked=${this._logErrors} @change=${(e) => (this._logErrors = e.target.checked)}>
            <span>${t("nur Fehler und Warnungen")}</span>
          </label>
        </div>
        ${entries.length
          ? html`<ul class="log">
              ${entries.map((e) => html`<li class=${e.kind === "extern" ? "foreign" : ""}>
                <span class="small muted when">${when(e.time)}</span>
                <span class="small"><strong>${e.device}</strong> · ${e.kind === "extern"
                  ? html`<span class="warn-text">${t("nicht von Sunflow geändert: {name} {old} → {new}", { name: e.name ?? e.entity_id, old: e.old, new: e.new })}</span>
                      <span class="muted">· ${t("durch {source}", { source: e.source })}</span>`
                  : html`${actionLabel(e.action, categories[e.device_id]) ?? LOG_ACTIONS[e.action] ?? e.action}${e.power_w ? ` · ${formatPower(e.power_w)}` : ""}${e.reason
                      ? html` <span class="muted">· ${e.reason}</span>`
                      : nothing}${e.calls?.length
                      ? html`<span class="muted calls">${e.calls.map((c) => `${c.entity_id} → ${written(c)}${c.status === "done" ? "" : ` (${c.status})`}`).join(" · ")}</span>`
                      : nothing}${e.error ? html`<span class="warn-text"> · ${t("Fehler: {error}", { error: e.error })}</span>` : nothing}`}</span>
              </li>`)}
            </ul>`
          : html`<p class="small muted">${this._logErrors
              ? t("Keine Fehler im gewählten Zeitraum.")
              : this._logForeign
                ? t("Keine fremden Änderungen im gewählten Zeitraum.")
                : t("Keine Einträge im gewählten Zeitraum.")}</p>`}
      </section>
    `;
  }

  static styles = [uiSheet, toggleSheet, controlSheet, css`:host { display: block; }`];
}

customElements.define("sf-battery-control", SunflowBatteryControl);
customElements.define("sf-consumer-control", SunflowConsumerControl);
customElements.define("sf-control-log", SunflowControlLog);
