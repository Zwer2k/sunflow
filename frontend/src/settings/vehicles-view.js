import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { withSuggestedName } from "../lib/names.js";
import { api } from "../lib/api.js";
import { confirmDialog } from "../components/dialog.js";
import { formatValue, fromDisplay, toDisplay } from "../lib/format.js";
import { poll } from "../lib/poll.js";
import "../components/picker.js";
import { openCatalog } from "../components/catalog.js";
import { decimal, t } from "../lib/i18n.js";
import { toggleSheet } from "../lib/display-toggles.js";
import { uiSheet } from "../lib/ui.js";

// Live values follow the car's sensors; they change slowly
const REFRESH_MS = 30000;

// Defaults of the 12 V battery guard (as in the backend)
const AUX_DEFAULTS = { min_voltage_v: 12.2, charge_min: 5, pause_min: 60 };
const EMPTY = {
  name: "", capacity_kwh: "", efficiency: "", max_1p_kw: "", max_3p_kw: "", soc_entity: "", estimate_soc: true, track_soc: false, plugged_entity: "",
  ha_device_id: "", profile: "", entities: {}, aux: auxForm({}),
  min_soc: "", phases: "", min_current: "", restart: "2", overhead: "300", fast_wear: "0.5", charge_limit_entity: "", commands: false, sync_charge_limit: false, wake: true, refresh_on_plug: false,
  trip_calendar: "", trip_text: "", consumption: "20",
};
// Further values of a car from an integration, shown as tiles (soc, plugged and 12 V have their own)
const EXTRA_VALUES = [
  ["range", "Reichweite"], ["charge_limit", "Ladegrenze im Auto"], ["charging", "Lädt"], ["charge_power", "Ladeleistung (Auto)"],
  ["max_current", "Höchster Ladestrom"], ["odometer", "Kilometerstand"],
];
// Commands of a vehicle profile, as the UI names them
const COMMANDS = {
  set_charge_limit: "Ladegrenze setzen", start_charging: "Laden starten", stop_charging: "Laden anhalten",
  set_charge_current: "Ladestrom setzen", wake: "Wecken",
};

/** The 12 V guard as form strings. */
function auxForm(guard) {
  const value = (key) => toDisplay(guard[key] ?? AUX_DEFAULTS[key], key === "min_voltage_v" ? "V" : "min");
  return {
    voltage_entity: guard.voltage_entity ?? "",
    min_voltage_v: value("min_voltage_v"),
    charge_min: value("charge_min"),
    pause_min: value("pause_min"),
    one_phase: guard.one_phase ?? true,
    current_a: guard.current_a ? String(guard.current_a) : "",
  };
}

/** Vehicles as they are: battery and the sensors of their own integration (settings area "Fahrzeuge"). */
class SunflowVehicles extends LitElement {
  static properties = {
    _data: { state: true },
    _candidates: { state: true },
    _calendars: { state: true },
    _form: { state: true },
    _editId: { state: true },
    _error: { state: true },
    _busy: { state: true },
  };

  constructor() {
    super();
    this._data = null;
    this._candidates = null;
    this._form = null;
    this._editId = null;
    this._error = null;
    this._busy = false;
  }

  connectedCallback() {
    super.connectedCallback();
    // poll() waits a full interval before its first call
    this._load();
    this._stopPolling = poll(() => this._load(), REFRESH_MS);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._stopPolling?.();
  }

  async _load() {
    try {
      const data = await api.vehicles();
      // A poll must not overwrite what is being saved
      if (!this._busy) {
        this._data = data;
        this._error = null;
      }
    } catch (err) {
      this._error = t("Fahrzeuge nicht verfügbar: {error}", { error: err.message });
    }
  }

  /** Values of the car's sensors as tiles (open card) or one line (closed card). */
  _liveValues(vehicle) {
    const live = this._data?.live?.[vehicle.id];
    if (!live) return [];
    const values = [];
    if (!vehicle.soc_entity && vehicle.track_soc) {
      const estimate = live.soc_estimate;
      const left = Math.max((estimate?.cycles_needed ?? 0) - (estimate?.cycles ?? 0), 0);
      values.push({
        label: t("Ladestand (berechnet)"),
        value: live.soc_pct === null ? "–" : `≈ ${formatValue(live.soc_pct, "%")}`,
        hint: live.soc_pct === null
          ? t("unbekannt, bis das Auto einmal voll ist oder du ihn einträgst")
          : left ? t("Verbrauch noch nicht gelernt: es fehlen {count} volle Ladungen", { count: left }) : t("mit gelerntem Verbrauch"),
      });
    }
    if (vehicle.soc_entity) {
      const estimate = live.soc_estimate;
      values.push({
        label: live.soc_estimated ? t("Ladestand (berechnet)") : t("Ladestand"),
        value: live.soc_pct === null ? "–" : `${live.soc_estimated ? "≈ " : ""}${formatValue(live.soc_pct, "%")}`,
        hint: live.soc_estimated && estimate?.reported_soc !== null
          ? t("gemeldet {value} {since}, seitdem {energy} geladen", {
              value: formatValue(estimate.reported_soc, "%"),
              since: since(live.soc_updated),
              energy: formatValue(estimate.charged_since_wh ?? 0, "Wh"),
            })
          : live.soc_unavailable ? t("Sensor gerade nicht lesbar") : since(live.soc_updated),
      });
      if (estimate) {
        values.push({
          label: t("Im Akku kommt an"),
          value: formatValue(estimate.efficiency * 100, "%"),
          hint: estimate.learned
            ? t("gelernt aus {count} Ladungen, Abweichung zuletzt ± {error} Punkte", {
                count: estimate.charges,
                error: toDisplay(Math.round((estimate.error_pct ?? 0) * 10) / 10, "%"),
              })
            : t("wie eingestellt, lernt ab der nächsten Ladung"),
        });
      }
      if (live.energy_wh !== null) {
        values.push({ label: t("Im Akku"), value: formatValue(live.energy_wh, "Wh"), hint: t("von {capacity}", { capacity: formatValue(vehicle.capacity_wh, "Wh") }) });
      }
    }
    const charging = live.soc_estimate;
    if (!vehicle.phases && charging?.phases) {
      values.push({
        label: t("Lädt auf"),
        value: { 1: t("1 Phase"), 2: t("2 Phasen"), 3: t("3 Phasen") }[charging.phases],
        hint: t("gemessen; unter „Laden“ lässt es sich fest eintragen"),
      });
    }
    const limited = Object.entries(charging?.taper ?? {});
    if (limited.length) {
      const [from, power] = limited[0];
      values.push({
        label: t("Lädt langsamer"),
        value: t("ab {soc}", { soc: formatValue(Number(from), "%") }),
        hint: t("dort höchstens {power}, gelernt", { power: formatValue(power, "W") }),
      });
    }
    if (vehicle.aux_battery?.voltage_entity) {
      const voltage = live.aux_voltage;
      values.push({
        label: t("12-V-Batterie"),
        value: voltage === null ? "–" : `${toDisplay(voltage, "V")} V`,
        hint: voltage !== null && voltage < vehicle.aux_battery.min_voltage_v ? t("unter der Grenze") : since(live.aux_updated),
      });
    }
    if (live.wallbox) {
      // The wallbox knows at once; a car's cloud may report much later
      const own = live.values?.plugged;
      values.push({
        label: t("Angesteckt / zuhause"),
        value: t("ja, an {wallbox}", { wallbox: live.wallbox.name }),
        hint: live.plugged === false
          ? t("das Auto meldet noch „nein“ ({since})", { since: since(own?.updated) })
          : since(live.wallbox.since),
      });
    } else if (vehicle.plugged_entity) {
      values.push({
        label: t("Angesteckt / zuhause"),
        value: live.plugged === null ? (live.plugged_state ?? "–") : live.plugged ? t("ja") : t("nein"),
        hint: "",
      });
    }
    for (const [name, label] of EXTRA_VALUES) {
      const v = live.values?.[name];
      if (v) values.push({ label: t(label), value: valueText(name, v), hint: since(v.updated) });
    }
    return values;
  }

  _renderTiles(vehicle) {
    const values = this._liveValues(vehicle);
    return values.length
      ? html`<div class="tiles">${values.map((v) => html`<div class="tile">
          <div class="small muted">${v.label}</div>
          <div class="value">${v.value}</div>
          <div class="small muted">${v.hint}</div>
        </div>`)}</div>`
      : nothing;
  }

  render() {
    const data = this._data;
    return html`
      <div class="heading">
        <h1>${t("Fahrzeuge")}</h1>
        <p class="muted help">${t("Was das Auto ist: Akku und die Sensoren seiner eigenen Integration. An welcher Wallbox es mit welcher Karte und welchem Ziel lädt, steht unter „Laden“.")}</p>
      </div>
      ${this._error ? html`<div class="alert error">${this._error}</div>` : nothing}
      ${data === null ? html`<p class="muted">${t("Lade …")}</p>` : nothing}
      ${(data?.vehicles ?? []).map((v) => {
        const open = this._form !== null && this._editId === v.id;
        const where = (data.charging ?? []).filter((c) => c.vehicle_id === v.id)
          .map((c) => data.wallboxes.find((w) => w.id === c.wallbox_id)?.name)
          .filter(Boolean);
        return html`
          <section class="device ${open ? "" : "compact"}">
            <button class="device-toggle" aria-expanded=${open} @click=${() => (open ? this._cancel() : this._edit(v))}>
              <span class="caret" aria-hidden="true">${open ? "▾" : "▸"}</span>
              <span>
                <span class="device-title">${v.name}</span>
                <span class="small muted block">${v.profile ? `${data.profiles?.[v.profile]?.name ?? v.profile} · ` : ""}${toDisplay(v.capacity_wh / 1000, "kWh")} kWh${where.length
                  ? ` · ${t("lädt an {wallboxes}", { wallboxes: where.join(", ") })}`
                  : ` · ${t("noch an keiner Wallbox (→ Laden)")}`}</span>
              </span>
            </button>
            ${v.soc_entity ? nothing : html`<span class="small warn-text">${t("kein Ladestand-Sensor")}</span>`}
            ${open
              ? html`${this._renderTiles(v)}${this._renderEnterSoc(v)}${this._renderForm(v)}`
              : this._liveValues(v).length
                ? html`<div class="summary small">${this._liveValues(v).map((x) => `${x.label} ${x.value}`).join(" · ")}</div>`
                : nothing}
          </section>`;
      })}
      ${this._form !== null && this._editId === null
        ? html`<section class="device">${this._renderForm(null)}</section>`
        : html`<div><button class="secondary" @click=${() => this._edit(null)}>${t("Fahrzeug hinzufügen …")}</button></div>`}
    `;
  }

  _renderForm(vehicle) {
    const form = this._form;
    const set = (field, value) => (this._form = { ...this._form, [field]: value });
    const options = (list, detail) => (list ?? []).map((c) => ({ value: c.entity_id, label: c.name, detail: detail(c) }));
    return html`
      <div class="editor">
        ${this._renderSource(vehicle)}
        <div class="fields">
          <label class="field">
            <span class="field-label">${t("Name")}</span>
            <span class="input-unit"><input placeholder=${t("z. B. {example}", { example: "Fiat 500e" })} .value=${form.name} @input=${(e) => set("name", e.target.value)}></span>
          </label>
          <label class="field">
            <span class="field-label">${t("Akkukapazität (nutzbar)")}</span>
            <span class="input-unit"><input inputmode="decimal" placeholder=${decimal("37.5")} .value=${form.capacity_kwh}
              @input=${(e) => set("capacity_kwh", e.target.value)}><span class="muted">kWh</span></span>
          </label>
          <label class="field">
            <span class="field-label">${t("Ladewirkungsgrad")}</span>
            <span class="input-unit"><input inputmode="decimal" placeholder="90" .value=${form.efficiency}
              @input=${(e) => set("efficiency", e.target.value)}><span class="muted">%</span></span>
          </label>
          <label class="field">
            <span class="field-label">${t("Höchste Ladeleistung einphasig (optional)")}</span>
            <span class="input-unit"><input inputmode="decimal" placeholder=${t("z. B. {example}", { example: decimal("7.4") })} .value=${form.max_1p_kw}
              @input=${(e) => set("max_1p_kw", e.target.value)}><span class="muted">kW</span></span>
          </label>
          <label class="field">
            <span class="field-label">${t("Höchste Ladeleistung dreiphasig (optional)")}</span>
            <span class="input-unit"><input inputmode="decimal" placeholder=${t("z. B. {example}", { example: "11" })} .value=${form.max_3p_kw}
              @input=${(e) => set("max_3p_kw", e.target.value)}><span class="muted">kW</span></span>
          </label>
          <div class="field">
            <span class="field-label">${t("Ladestand")}</span>
            ${form.profile
              ? this._overridePicker("soc", t("Ladestand"), options(this._candidates?.percent, (c) => `${c.state ?? "–"} %`))
              : html`<sf-picker label=${t("Ladestand")} empty-label=${t("keiner")} placeholder=${t("z. B. MQTT-Sensor des Autos …")} .value=${form.soc_entity}
              .options=${options(this._candidates?.percent, (c) => `${c.state ?? "–"} %`)}
              @change=${(e) => (this._form = withSuggestedName({ ...this._form, soc_entity: e.detail.value }, (this._candidates?.percent ?? []).find((c) => c.entity_id === e.detail.value)))}></sf-picker>`}
            <label class="check">
              <input type="checkbox" .checked=${form.estimate_soc} ?disabled=${!form.soc_entity && !form.profile}
                @change=${(e) => (this._form = { ...this._form, estimate_soc: e.target.checked })}>
              <span>${t("Zwischen den Meldungen berechnen")}</span>
            </label>
            ${!form.soc_entity && !form.profile
              ? html`<label class="check">
                    <input type="checkbox" .checked=${form.track_soc} @change=${(e) => set("track_soc", e.target.checked)}>
                    <span>${t("Ohne Sensor mitrechnen")}</span>
                  </label>
                  <span class="small muted help">${t("Voll ist das Auto, wenn es an der von Sunflow gesteuerten Wallbox von selbst aufhört zu laden. Von dort zählt Sunflow, was geladen wird, und zieht unterwegs den üblichen Verbrauch ab, sobald er aus drei vollen Ladungen bekannt ist. Lade ab und zu ganz voll, sonst wird die Rechnung ungenau.")}</span>`
              : nothing}
            <span class="small muted help">${t("Für Autos, die ihren Ladestand nur ab und zu senden: Sunflow zählt dazu, was die Wallbox seitdem geladen hat, und lernt bei jeder neuen Meldung, wie viel davon im Akku ankommt.")}</span>
          </div>
          <div class="field">
            <span class="field-label">${t("Angesteckt / zuhause (optional)")}</span>
            ${form.profile
              ? this._overridePicker("plugged", t("Angesteckt"), options(this._candidates?.presence, (c) => c.state ?? "–"))
              : html`<sf-picker label=${t("Angesteckt")} empty-label=${t("keiner")} placeholder=${t("Sensor des Autos …")} .value=${form.plugged_entity}
              .options=${options(this._candidates?.presence, (c) => c.state ?? "–")}
              @change=${(e) => (this._form = withSuggestedName({ ...this._form, plugged_entity: e.detail.value }, (this._candidates?.presence ?? []).find((c) => c.entity_id === e.detail.value)))}></sf-picker>`}
            <span class="small muted help">${t("Am besten die Anwesenheit (z. B. ein device_tracker des Autos): Sunflow lernt daraus, wann es nach Hause kommt, und meldet, wenn sich das Einstecken lohnt.")}</span>
          </div>
          <div class="field">
            <span class="field-label">${t("Ladegrenze im Auto (optional)")}</span>
            ${form.profile
              ? this._overridePicker("charge_limit", t("Ladegrenze im Auto"), options(this._candidates?.percent, (c) => `${c.state ?? "–"} %`))
              : html`<sf-picker label=${t("Ladegrenze im Auto")} empty-label=${t("keine")} placeholder=${t("Sensor des Autos …")} .value=${form.charge_limit_entity}
                .options=${options(this._candidates?.percent, (c) => `${c.state ?? "–"} %`)}
                @change=${(e) => set("charge_limit_entity", e.detail.value)}></sf-picker>`}
            <span class="small muted help">${t("Das Auto hört dort selbst auf: Sunflow plant nicht mehr ein und weckt es dafür nicht.")}</span>
          </div>
        </div>
        ${this._renderCharging(form)}
        ${this._renderTrips(form)}
        ${this._renderAux(form, options)}
        <div class="actions">
          <button class="primary" ?disabled=${this._busy} @click=${() => this._save()}>${t("Speichern")}</button>
          <button class="secondary" @click=${() => this._cancel()}>${t("Abbrechen")}</button>
          ${vehicle ? html`<span class="spacer"></span><button class="link danger" @click=${() => this._remove(vehicle)}>${t("Entfernen")}</button>` : nothing}
        </div>
      </div>
    `;
  }

  /** Minimum SoC, the car's charger, and what Sunflow may tell the car. */
  _renderCharging(form) {
    const set = (field, value) => (this._form = { ...this._form, [field]: value });
    // What this car has entities for (a Fiat via Uconnect has no charge limit), else what its profile knows
    const commands = this._data?.live?.[this._editId]?.commands ?? this._data?.profiles?.[form.profile]?.control ?? [];
    const number = (field, label, unit, placeholder, help = null) => html`<label class="field">
      <span class="field-label">${label}</span>
      <span class="input-unit"><input inputmode="decimal" placeholder=${placeholder} .value=${form[field]}
        @input=${(e) => set(field, e.target.value)}><span class="muted">${unit}</span></span>
      ${help ? html`<span class="small muted help">${help}</span>` : nothing}
    </label>`;
    return html`<fieldset class="group">
      <legend>${t("Laden")}</legend>
      <div class="fields">
        ${number("min_soc", t("Mindestladestand (optional)"), "%", "20", t("Darunter lädt das Auto sofort, notfalls aus dem Netz; ist der Ladestand unbekannt, gilt es als leer."))}
        <label class="field">
          <span class="field-label">${t("Phasen des Bordladers")}</span>
          <select .value=${form.phases} @change=${(e) => set("phases", e.target.value)}>
            <option value="" ?selected=${form.phases === ""}>${t("wie die Wallbox")}</option>
            ${["1", "2", "3"].map((p) => html`<option value=${p} ?selected=${form.phases === p}>${p}</option>`)}
          </select>
          <span class="small muted help">${t("Plug-in-Hybride laden oft nur auf einer oder zwei Phasen.")}</span>
        </label>
        ${number("min_current", t("Kleinster Ladestrom (optional)"), "A", "6")}
        ${number("restart", t("Wiederbeginn nach einer Ladepause kostet"), "kWh", "2", t("Gemeint ist, dass das Laden ganz stoppt und später wieder beginnt, nicht eine Phasenumschaltung oder ein kleinerer Strom. Nach so einer Pause heizt das Auto seinen Akku oft erneut. Sunflow plant sie nur, wenn sie mehr spart als diese Energie zum Tarifpreis; sonst lädt es mit kleinem Strom weiter. 0 erlaubt jede Pause."))}
        ${number("overhead", t("Grundverbrauch beim Laden"), "W", "300", t("Strom für Elektronik und Akkuheizung, solange das Auto lädt, egal mit welcher Leistung: langsames Laden verliert davon mehr."))}
        ${number("fast_wear", t("Mehrverschleiß bei voller Ladeleistung"), "ct/kWh", "0,5", t("Schnelles Laden altert den Akku etwas mehr. Der Betrag gilt je kWh bei voller Leistung und sinkt mit ihr; Sunflow wägt ihn gegen den Grundverbrauch ab."))}
      </div>
      <label class="check">
        <input type="checkbox" .checked=${form.wake} @change=${(e) => set("wake", e.target.checked)}>
        <span>${t("Wecken, wenn das Auto trotz Freigabe nicht lädt")}</span>
      </label>
      <p class="small muted help">${t("Nach 30 Sekunden ohne Ladung bis zu sechs Versuche: über die Wallbox, wenn ihr Profil das kann, und mit den Befehlen „Wecken“ und „Laden starten“, wenn sie erlaubt sind. Danach eine Warnung.")}</p>
      ${form.profile && commands.length
        ? html`
            <label class="check">
              <input type="checkbox" .checked=${form.commands} @change=${(e) => set("commands", e.target.checked)}>
              <span>${t("Befehle an das Auto erlauben")}</span>
            </label>
            <p class="small muted help">${t("Über die Integration des Autos ({commands}). Jeder Befehl kann das Auto wecken und Kontingent der Hersteller-Cloud kosten; Sunflow sendet ihn höchstens so oft, wie das Profil erlaubt.", { commands: commands.map((c) => t(COMMANDS[c] ?? c)).join(", ") })}</p>
            ${commands.includes("wake")
              ? html`<label class="check">
                  <input type="checkbox" .checked=${form.refresh_on_plug} ?disabled=${!form.commands} @change=${(e) => set("refresh_on_plug", e.target.checked)}>
                  <span>${t("Beim Anstecken frische Werte holen")}</span>
                </label>
                <p class="small muted help">${t("Für Autos, deren Cloud selten meldet: Ist der Ladestand älter als das Anstecken, weckt Sunflow das Auto einmal, damit es neue Werte schickt. Nicht, wenn die 12-V-Batterie unter ihrer Grenze ist.")}</p>`
              : nothing}
            ${commands.includes("set_charge_limit")
              ? html`<label class="check">
                  <input type="checkbox" .checked=${form.sync_charge_limit} ?disabled=${!form.commands} @change=${(e) => set("sync_charge_limit", e.target.checked)}>
                  <span>${t("Ziel als Ladegrenze ins Auto schreiben")}</span>
                </label>
                <p class="small muted help">${t("Empfohlen ist, die Grenze im Auto auf 100 % zu lassen: Sunflow beendet das Laden am Ziel über die Wallbox. Nur wenn das Auto selbst aufhören soll, schreibt Sunflow das Ziel als Grenze ins Auto.")}</p>`
              : nothing}`
        : nothing}
    </fieldset>`;
  }

  /** A calendar with the car's trips: departure and the charge they need. */
  _renderTrips(form) {
    const set = (field, value) => (this._form = { ...this._form, [field]: value });
    const calendars = this._calendars ?? [];
    const known = !form.trip_calendar || calendars.some((c) => c.entity_id === form.trip_calendar);
    if (!calendars.length && !form.trip_calendar) return nothing;
    return html`<fieldset class="group">
      <legend>${t("Fahrten aus dem Kalender")}</legend>
      <div class="fields">
        <div class="field">
          <span class="field-label">${t("Kalender (optional)")}</span>
          <sf-picker label=${t("Kalender")} empty-label=${t("keiner")} .value=${form.trip_calendar}
            .options=${[...calendars, ...(known ? [] : [{ entity_id: form.trip_calendar, name: form.trip_calendar }])].map((c) => ({ value: c.entity_id, label: c.name }))}
            @change=${(e) => set("trip_calendar", e.detail.value)}></sf-picker>
        </div>
        ${form.trip_calendar
          ? html`<label class="field">
                <span class="field-label">${t("Nur Termine mit diesem Text im Titel")}</span>
                <span class="input-unit"><input maxlength="100" placeholder=${t("leer: alle Termine")} .value=${form.trip_text}
                  @input=${(e) => set("trip_text", e.target.value)}></span>
              </label>
              <label class="field">
                <span class="field-label">${t("Verbrauch auf der Straße")}</span>
                <span class="input-unit"><input inputmode="decimal" placeholder="20" .value=${form.consumption}
                  @input=${(e) => set("consumption", e.target.value)}><span class="muted">kWh/100 km</span></span>
              </label>`
          : nothing}
      </div>
      <p class="small muted help">${t("Sunflow lädt rechtzeitig vor dem Termin. Wie viel nötig ist, sagt der Termin selbst: „120 km“ (hin und zurück) oder „80 %“ im Titel oder in der Beschreibung, oder als Ort der Name einer Zone aus Home Assistant. Sonst gilt das übliche Ziel; weniger lädt Sunflow nie.")}</p>
    </fieldset>`;
  }

  /** Where the car's values come from: chosen by hand, or a car of an integration with a vehicle profile. */
  _renderSource(vehicle) {
    const form = this._form;
    const taken = new Set((this._data?.vehicles ?? []).filter((v) => v.id !== vehicle?.id).map((v) => v.ha_device_id).filter(Boolean));
    const devices = (this._data?.devices ?? []).filter((d) => !taken.has(d.ha_device_id));
    const profile = this._data?.profiles?.[form.profile];
    const choose = (id) => {
      const device = devices.find((d) => d.ha_device_id === id);
      this._form = {
        ...form,
        ha_device_id: id,
        profile: device?.profile ?? "",
        entities: {},
        name: form.name || device?.name || "",
      };
    };
    return html`<div class="field">
      <span class="field-label">${t("Quelle")}</span>
      <sf-picker label=${t("Quelle")} empty-label=${t("Sensoren von Hand wählen")} placeholder=${t("Auto aus einer Integration …")} .value=${form.ha_device_id}
        .options=${devices.map((d) => ({ value: d.ha_device_id, label: d.name, detail: d.profile_name }))}
        @change=${(e) => choose(e.detail.value)}></sf-picker>
      <span class="small muted help">${profile
        ? t("Werte kommen aus der Integration ({name}); jede Entität lässt sich unten durch eine eigene ersetzen.", { name: profile.name })
        : devices.length
          ? t("Autos aus Integrationen, für die Sunflow ein Fahrzeugprofil hat, übernehmen ihre Werte selbst.")
          : t("Kein Auto einer unterstützten Integration gefunden; Sensoren einzeln wählen.")}
        <button class="link" @click=${() => openCatalog("vehicles")}>${t("Welche Autos werden unterstützt?")}</button></span>
      ${profile?.control?.length
        ? html`<span class="small muted">${t("Befehle der Integration: {commands}", { commands: profile.control.map((c) => t(COMMANDS[c] ?? c)).join(", ") })}</span>`
        : nothing}
    </div>`;
  }

  /** An entity of a car from an integration: the profile's, or one chosen by hand instead. */
  _overridePicker(name, label, options) {
    const form = this._form;
    const found = this._data?.live?.[this._editId]?.values?.[name]?.entity_id;
    return html`<sf-picker label=${label} empty-label=${found && !form.entities[name] ? t("aus der Integration: {entity}", { entity: found }) : t("aus der Integration")}
      .value=${form.entities[name] ?? ""} .options=${options}
      @change=${(e) => (this._form = { ...form, entities: { ...form.entities, [name]: e.detail.value } })}></sf-picker>`;
  }

  _renderAux(form, options) {
    const aux = form.aux;
    const set = (field, value) => (this._form = { ...this._form, aux: { ...aux, [field]: value } });
    const watched = form.profile
      ? Boolean(form.entities.aux_voltage || this._data?.live?.[this._editId]?.values?.aux_voltage)
      : Boolean(aux.voltage_entity);
    const number = (field, label, unit, placeholder) => html`<label class="field">
      <span class="field-label">${label}</span>
      <span class="input-unit"><input inputmode="decimal" placeholder=${placeholder} .value=${aux[field]}
        ?disabled=${!watched} @input=${(e) => set(field, e.target.value)}><span class="muted">${unit}</span></span>
    </label>`;
    return html`<fieldset class="group">
      <legend>${t("12-V-Batterie schützen")}</legend>
      <p class="small muted help">${t("Manche Autos (z. B. Fiat 500e) entladen ihre 12-V-Batterie, wenn sie lange angesteckt sind, ohne zu laden. Fällt die Spannung unter die Grenze, lädt die Wallbox für kurze Zeit mit der kleinsten Leistung – dabei lädt das Auto auch die 12-V-Batterie. Wirkt nur, solange Sunflow die Wallbox steuert.")}</p>
      <div class="fields">
        <div class="field">
          <span class="field-label">${t("Spannung der 12-V-Batterie")}</span>
          ${form.profile
            ? this._overridePicker("aux_voltage", t("12-V-Batterie"), options(this._candidates?.voltage, (c) => `${c.state ?? "–"} V`))
            : html`<sf-picker label=${t("12-V-Batterie")} empty-label=${t("nicht überwachen")} placeholder=${t("Sensor des Autos …")} .value=${aux.voltage_entity}
            .options=${options(this._candidates?.voltage, (c) => `${c.state ?? "–"} V`)}
            @change=${(e) => set("voltage_entity", e.detail.value)}></sf-picker>`}
        </div>
        ${number("min_voltage_v", t("Laden unter"), "V", decimal("12.2"))}
        ${number("charge_min", t("Laden für"), "min", "5")}
        ${number("pause_min", t("Frühestens wieder nach"), "min", "60")}
        ${number("current_a", t("Ladestrom (leer: kleinster der Wallbox)"), "A", "6")}
        <label class="check">
          <input type="checkbox" .checked=${aux.one_phase} ?disabled=${!watched}
            @change=${(e) => set("one_phase", e.target.checked)}>
          <span>${t("einphasig laden (wenn die Wallbox umschalten kann)")}</span>
        </label>
      </div>
    </fieldset>`;
  }

  /** The 12 V guard from the form; null with an invalid value. */
  _auxFromForm(aux) {
    const parse = (field, unit) => (aux[field] === "" ? AUX_DEFAULTS[field] : fromDisplay(aux[field], unit));
    const guard = {
      voltage_entity: aux.voltage_entity || null,
      min_voltage_v: parse("min_voltage_v", "V"),
      charge_min: parse("charge_min", "min"),
      pause_min: parse("pause_min", "min"),
      one_phase: aux.one_phase,
      current_a: aux.current_a === "" ? null : Math.round(fromDisplay(aux.current_a, "A")),
    };
    const ok = guard.min_voltage_v >= 10 && guard.min_voltage_v <= 14 && guard.charge_min >= 1 && guard.charge_min <= 120
      && guard.pause_min >= 5 && guard.pause_min <= 1440 && (guard.current_a === null || (guard.current_a >= 6 && guard.current_a <= 32));
    return ok ? guard : null;
  }

  async _edit(vehicle) {
    if (this._candidates === null) {
      try {
        this._candidates = await api.candidates();
      } catch (err) {
        this._error = t("Entitäten konnten nicht geladen werden: {error}", { error: err.message });
      }
    }
    if (!this._calendars) {
      // Only for the trips; the form works without it
      api.dayContext().then((data) => (this._calendars = data.calendars)).catch(() => {});
    }
    this._editId = vehicle?.id ?? null;
    this._form = vehicle
      ? {
          name: vehicle.name,
          capacity_kwh: toDisplay(vehicle.capacity_wh / 1000, "kWh"),
          efficiency: toDisplay(vehicle.charge_efficiency_pct, "%"),
          max_1p_kw: vehicle.max_power_1p_w ? toDisplay(vehicle.max_power_1p_w / 1000, "kW") : "",
          max_3p_kw: vehicle.max_power_3p_w ? toDisplay(vehicle.max_power_3p_w / 1000, "kW") : "",
          soc_entity: vehicle.soc_entity ?? "",
          estimate_soc: vehicle.estimate_soc ?? true,
          track_soc: vehicle.track_soc ?? false,
          plugged_entity: vehicle.plugged_entity ?? "",
          ha_device_id: vehicle.ha_device_id ?? "",
          profile: vehicle.profile ?? "",
          entities: { ...(vehicle.entities ?? {}) },
          aux: auxForm(vehicle.aux_battery ?? {}),
          min_soc: vehicle.min_soc_pct == null ? "" : toDisplay(vehicle.min_soc_pct, "%"),
          phases: vehicle.phases ? String(vehicle.phases) : "",
          min_current: vehicle.min_current_a == null ? "" : toDisplay(vehicle.min_current_a, "A"),
          restart: toDisplay(vehicle.restart_kwh ?? 2, "kWh"),
          overhead: toDisplay(vehicle.charge_overhead_w ?? 300, "W"),
          fast_wear: toDisplay(vehicle.fast_wear_ct ?? 0.5, "ct"),
          charge_limit_entity: vehicle.profile ? "" : vehicle.charge_limit_entity ?? "",
          commands: vehicle.commands ?? false,
          sync_charge_limit: vehicle.sync_charge_limit ?? false,
          wake: vehicle.wake ?? true,
          refresh_on_plug: vehicle.refresh_on_plug ?? false,
          trip_calendar: vehicle.trip_calendar ?? "",
          trip_text: vehicle.trip_text ?? "",
          consumption: toDisplay(vehicle.consumption_kwh_100km ?? 20, "kWh"),
        }
      : { ...EMPTY };
  }

  _cancel() {
    this._form = null;
    this._editId = null;
  }

  async _save() {
    const form = this._form;
    const capacity = fromDisplay(form.capacity_kwh, "kWh");
    const efficiency = form.efficiency === "" ? 90 : fromDisplay(form.efficiency, "%");
    if (!form.name.trim() || !capacity || capacity <= 0 || !efficiency) {
      this._error = t("Bitte Name, Akkukapazität und einen gültigen Wirkungsgrad angeben.");
      return;
    }
    const limit = (text) => (text === "" ? null : fromDisplay(text, "kW"));
    const [max1p, max3p] = [limit(form.max_1p_kw), limit(form.max_3p_kw)];
    if ([max1p, max3p].some((w) => w !== null && !(w > 0 && w <= 50))) {
      this._error = t("Höchste Ladeleistung: leer lassen oder eine Leistung bis 50 kW angeben.");
      return;
    }
    const minSoc = form.min_soc === "" ? null : fromDisplay(form.min_soc, "%");
    const minCurrent = form.min_current === "" ? null : fromDisplay(form.min_current, "A");
    if ((minSoc !== null && !(minSoc >= 0 && minSoc <= 100)) || (minCurrent !== null && !(minCurrent >= 6 && minCurrent <= 32))) {
      this._error = t("Mindestladestand 0–100 %, kleinster Ladestrom 6–32 A.");
      return;
    }
    const restart = form.restart === "" ? 2 : fromDisplay(form.restart, "kWh");
    if (!(restart >= 0 && restart <= 5)) {
      this._error = t("Wiederbeginn nach einer Ladepause: 0–5 kWh.");
      return;
    }
    const overhead = form.overhead === "" ? 300 : fromDisplay(form.overhead, "W");
    const fastWear = form.fast_wear === "" ? 0.5 : fromDisplay(form.fast_wear, "ct");
    if (!(overhead >= 0 && overhead <= 2000) || !(fastWear >= 0 && fastWear <= 10)) {
      this._error = t("Grundverbrauch beim Laden 0–2000 W, Mehrverschleiß 0–10 ct/kWh.");
      return;
    }
    const consumption = form.consumption === "" ? 20 : fromDisplay(form.consumption, "kWh");
    if (!(consumption >= 5 && consumption <= 60)) {
      this._error = t("Verbrauch auf der Straße: 5–60 kWh/100 km.");
      return;
    }
    const aux = this._auxFromForm(form.aux);
    if (aux === null) {
      this._error = t("12-V-Batterie: Grenze 10–14 V, Ladezeit 1–120 min, Pause 5–1440 min, Strom 6–32 A.");
      return;
    }
    const previous = this._data.vehicles.find((v) => v.id === this._editId);
    const vehicle = {
      ...(previous ?? {}),
      name: form.name.trim(),
      capacity_wh: capacity * 1000,
      charge_efficiency_pct: efficiency,
      max_power_1p_w: max1p === null ? null : Math.round(max1p * 1000),
      max_power_3p_w: max3p === null ? null : Math.round(max3p * 1000),
      soc_entity: form.soc_entity || null,
      estimate_soc: form.estimate_soc,
      track_soc: form.track_soc && !form.soc_entity && !form.profile,
      plugged_entity: form.plugged_entity || null,
      ha_device_id: form.ha_device_id || null,
      profile: form.profile || null,
      // Only entities chosen by hand; the backend binds the profile's
      entities: form.profile ? Object.fromEntries(Object.entries(form.entities).filter(([, e]) => e)) : {},
      aux_battery: aux,
      min_soc_pct: minSoc,
      phases: form.phases ? Number(form.phases) : null,
      min_current_a: minCurrent,
      restart_kwh: restart,
      charge_overhead_w: overhead,
      fast_wear_ct: fastWear,
      // From the profile the backend binds it; set by hand only for a car without one
      charge_limit_entity: form.profile ? (previous?.charge_limit_entity ?? null) : form.charge_limit_entity || null,
      commands: Boolean(form.profile) && form.commands,
      sync_charge_limit: Boolean(form.profile) && form.commands && form.sync_charge_limit,
      wake: form.wake,
      refresh_on_plug: form.refresh_on_plug,
      trip_calendar: form.trip_calendar || null,
      trip_text: form.trip_text.trim() || null,
      consumption_kwh_100km: consumption,
    };
    const vehicles = previous
      ? this._data.vehicles.map((v) => (v.id === previous.id ? vehicle : v))
      : [...this._data.vehicles, vehicle];
    await this._store(vehicles);
    if (!this._error) this._cancel();
  }

  /** The SoC of a car without a sensor, as read in the car. */
  _renderEnterSoc(vehicle) {
    if (!vehicle.track_soc || vehicle.soc_entity) return nothing;
    const save = async (event) => {
      event.preventDefault();
      const input = event.target.elements.soc;
      const soc = fromDisplay(input.value, "%");
      if (!(input.value !== "" && soc >= 0 && soc <= 100)) {
        this._error = t("Bitte einen Ladestand von 0 bis 100 % eingeben.");
        return;
      }
      try {
        this._data = await api.enterVehicleSoc(vehicle.id, soc);
        this._error = null;
        input.value = "";
      } catch (err) {
        this._error = t("Ladestand nicht gespeichert: {error}", { error: err.message });
      }
    };
    return html`<form class="enter" @submit=${save}>
      <label class="field"><span class="field-label">${t("Ladestand jetzt eintragen")}</span>
        <span class="input-unit"><input name="soc" inputmode="decimal" placeholder="60"><span class="muted">%</span></span></label>
      <button class="secondary">${t("Übernehmen")}</button>
    </form>`;
  }

  async _remove(vehicle) {
    if (!(await confirmDialog({
      title: t("„{name}“ entfernen?", { name: vehicle.name }),
      text: t("Mit dem Fahrzeug gehen auch seine Ladeprofile an den Wallboxen."),
      confirm: t("Entfernen"),
      danger: true,
    }))) return;
    await this._store(this._data.vehicles.filter((v) => v.id !== vehicle.id));
    this._cancel();
  }

  async _store(vehicles) {
    this._busy = true;
    try {
      this._data = await api.setVehicles(vehicles);
      this._error = null;
    } catch (err) {
      this._error = t("Fahrzeuge nicht gespeichert: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  static styles = [uiSheet, toggleSheet, css`
    :host { display: flex; flex-direction: column; gap: 12px; }
    * { box-sizing: border-box; }
    button { font: inherit; color: inherit; }
    h1 { margin: 0; font-size: 20px; }
    .heading { display: flex; flex-direction: column; gap: 4px; }
    .muted { color: var(--sf-muted); }
    .small { font-size: 13px; }
    .block { display: block; }
    .enter { display: flex; align-items: flex-end; gap: 8px; }
    .enter .field { max-width: 220px; }
    .device { border: 1px solid var(--sf-border); border-radius: 10px; padding: 18px; display: flex; flex-direction: column; gap: 12px; }
    .device.compact { padding: 12px 18px; gap: 6px; }
    .device-title { font-weight: 600; font-size: 16px; display: block; }
    .device-toggle { display: flex; gap: 8px; align-items: flex-start; border: 0; background: none; padding: 0; cursor: pointer; text-align: left; }
    .caret { width: 14px; color: var(--sf-muted); line-height: 22px; }
    .editor { display: flex; flex-direction: column; gap: 14px; padding: 14px; background: var(--sf-subtle); border-radius: 8px; }
    .fields { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; }
    .field { display: flex; flex-direction: column; gap: 6px; font-size: 13px; }
    .field-label { font-weight: 500; font-size: 13px; }
    .input-unit { display: flex; align-items: center; gap: 8px; }
    .input-unit input {
      flex: 1; min-width: 0; min-height: 44px; padding: 0 12px; font: inherit; font-size: 15px;
      border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    .group { border: 1px solid var(--sf-border); border-radius: 8px; padding: 12px 14px; margin: 0; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
    .group legend { font-weight: 600; font-size: 14px; padding: 0 4px; }
    .group p { margin: 0; }
    .check { display: flex; gap: 8px; align-items: center; font-size: 14px; min-height: 44px; }
    .field select {
      min-height: 44px; padding: 0 12px; font: inherit; font-size: 15px;
      border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    .spacer { flex: 1; }
    .link { border: 0; background: none; padding: 0; color: var(--sf-primary-text); text-decoration: underline; cursor: pointer; font-size: 13px; }
    /* Amber for hints, red only for failures */
    .warn-text { color: var(--sf-warn-text); }
    .error-text { color: var(--sf-error-text); }
    .summary { padding-left: 22px; color: var(--sf-text); }
    .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; }
    .tile { background: var(--sf-subtle); border-radius: 8px; padding: 10px 12px; }
    .tile .value { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
  `];
}

/** A car's value as text: yes/no, or the number in its unit. */
function valueText(name, v) {
  if (v.on !== null && v.on !== undefined) return v.on ? t("ja") : t("nein");
  if (v.value === null || v.value === undefined) return v.state ?? "–";
  if (name === "range" || name === "odometer") return `${toDisplay(Math.round(v.value), "km")} km`;
  if (name === "max_current") return `${toDisplay(v.value, "A")} A`;
  return formatValue(v.value, v.unit);
}

/** "vor 3 min" for an ISO time, empty without one. */
function since(iso) {
  if (!iso) return "";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return t("gerade eben");
  if (minutes < 60) return t("vor {minutes} min", { minutes });
  const hours = Math.round(minutes / 60);
  return hours < 48 ? t("vor {hours} h", { hours }) : t("vor {days} Tagen", { days: Math.round(hours / 24) });
}

customElements.define("sf-vehicles", SunflowVehicles);
