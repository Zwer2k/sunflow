import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import "../components/picker.js";
import { api } from "../lib/api.js";
import { t } from "../lib/i18n.js";
import { toggleSheet } from "../lib/display-toggles.js";
import { uiSheet } from "../lib/ui.js";

const MEANINGS = [
  ["day_off", t("freier Tag")],
  ["workday", t("Arbeitstag, alle anderen frei")],
  ["home_office", t("Homeoffice")],
  ["away", t("niemand zu Hause")],
];
// The calendars are read with the next learning, shortly after saving
const POLL_MS = 4000;
const POLLS = 10;

/** Calendars and persons that tell special days (settings area "Planung"). */
class SunflowDayContext extends LitElement {
  static properties = {
    _data: { state: true },
    _error: { state: true },
    _saving: { state: true },
  };

  connectedCallback() {
    super.connectedCallback();
    this._load();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    clearTimeout(this._timer);
  }

  async _load(polls = 0) {
    clearTimeout(this._timer);
    try {
      this._data = await api.dayContext();
      this._error = null;
    } catch (err) {
      this._error = t("Besondere Tage konnten nicht geladen werden: {error}", { error: err.message });
      return;
    }
    if (polls > 0 && !this._data.found && this._data.settings.calendars.length && this.isConnected) {
      this._timer = setTimeout(() => this._load(polls - 1), POLL_MS);
    }
  }

  async _save(changes) {
    this._saving = true;
    try {
      await api.setDayContext({ ...this._data.settings, ...changes });
      await this._load(POLLS);
    } catch (err) {
      this._error = t("Besondere Tage konnten nicht gespeichert werden: {error}", { error: err.message });
      this.requestUpdate();
    } finally {
      this._saving = false;
    }
  }

  _saveRule(index, changes) {
    this._save({ calendars: this._data.settings.calendars.map((rule, i) => (i === index ? { ...rule, ...changes } : rule)) });
  }

  _state(rule, index) {
    const failed = this._data.failed[rule.entity_id];
    if (failed) return html`<span class="small warn">${t("Kalender nicht lesbar: {error}", { error: failed })}</span>`;
    const found = this._data.found?.[index];
    if (found === undefined) return html`<span class="small muted">${t("Wird beim nächsten Plan gelesen.")}</span>`;
    return html`<span class="small ${found ? "muted" : "warn"}">${found
      ? t("Gefundene Tage in den letzten Wochen und den nächsten Tagen: {count}", { count: found })
      : t("Keine passenden Termine in den letzten Wochen und den nächsten Tagen")}</span>`;
  }

  _renderRule(rule, index) {
    const { calendars } = this._data;
    const known = calendars.some((c) => c.entity_id === rule.entity_id);
    const options = [...calendars, ...(known ? [] : [{ entity_id: rule.entity_id, name: rule.entity_id }])];
    return html`<div class="rule">
      <sf-picker label=${t("Kalender")} ?disabled=${this._saving} .value=${rule.entity_id}
        .options=${options.map((c) => ({ value: c.entity_id, label: c.name }))}
        @change=${(e) => e.detail.value && this._saveRule(index, { entity_id: e.detail.value })}></sf-picker>
      <select aria-label=${t("Bedeutung der Termine")} ?disabled=${this._saving} .value=${rule.meaning}
        @change=${(e) => this._saveRule(index, { meaning: e.target.value })}>
        ${MEANINGS.map(([value, label]) => html`<option value=${value} ?selected=${value === rule.meaning}>${label}</option>`)}
      </select>
      <input type="text" maxlength="100" aria-label=${t("Nur Termine mit diesem Text im Titel")} placeholder=${t("Text im Titel (leer: alle Termine)")}
        ?disabled=${this._saving} .value=${rule.text ?? ""}
        @change=${(e) => this._saveRule(index, { text: e.target.value.trim() || null })}>
      <button class="button secondary" ?disabled=${this._saving}
        @click=${() => this._save({ calendars: this._data.settings.calendars.filter((_, i) => i !== index) })}>${t("Entfernen")}</button>
      ${this._state(rule, index)}
    </div>`;
  }

  render() {
    if (!this._data) return this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing;
    const { settings, calendars, persons } = this._data;
    const names = Object.fromEntries(persons.map((p) => [p.entity_id, p.name]));
    return html`
      <section>
        <h2>${t("Besondere Tage")}</h2>
        <p class="small muted help">${t("Feiertage, Homeoffice und Urlaub verändern den Verbrauch. Aus Kalendern in Home Assistant lernt Sunflow das auch rückwirkend und plant kommende Tage danach. Nichts davon ist nötig.")}</p>
        ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
        <h3>${t("Kalender")}</h3>
        ${settings.calendars.map((rule, index) => this._renderRule(rule, index))}
        ${calendars.length
          ? html`<sf-picker class="add" label=${t("Kalender hinzufügen")} empty-label=${t("Kalender hinzufügen …")} ?disabled=${this._saving} .value=${""}
              .options=${calendars.map((c) => ({ value: c.entity_id, label: c.name }))}
              @change=${(e) => e.detail.value && this._save({ calendars: [...settings.calendars, { entity_id: e.detail.value, meaning: "day_off", text: null }] })}></sf-picker>`
          : html`<p class="small muted">${t("In Home Assistant gibt es noch keinen Kalender. Feiertage liefern dort die Integrationen „Holiday“ und „Workday“.")}</p>`}
        ${persons.length || settings.persons.length
          ? html`<h3>${t("Anwesenheit")}</h3>
              <p class="small muted help">${t("Sind alle gewählten Personen einen ganzen Tag weg, plant Sunflow mit dem Verbrauch des leeren Hauses, bis jemand zurückkommt. Sunflow zeichnet dafür nur auf, wie viele von ihnen zu Hause sind.")}</p>
              ${settings.persons.map((id) => html`<div class="person"><span>${names[id] ?? id}</span>
                <button class="button secondary" ?disabled=${this._saving} aria-label=${t("{name} entfernen", { name: names[id] ?? id })}
                  @click=${() => this._save({ persons: settings.persons.filter((p) => p !== id) })}>${t("Entfernen")}</button></div>`)}
              ${persons.some((p) => !settings.persons.includes(p.entity_id))
                ? html`<sf-picker class="add" label=${t("Person hinzufügen")} empty-label=${t("Person hinzufügen …")} ?disabled=${this._saving} .value=${""}
                    .options=${persons.filter((p) => !settings.persons.includes(p.entity_id)).map((p) => ({ value: p.entity_id, label: p.name }))}
                    @change=${(e) => e.detail.value && this._save({ persons: [...settings.persons, e.detail.value] })}></sf-picker>`
                : nothing}`
          : nothing}
      </section>
    `;
  }

  static styles = [uiSheet, toggleSheet, css`
    :host { display: block; }
    * { box-sizing: border-box; }
    section { border-top: 1px solid var(--sf-border); padding-top: 16px; display: flex; flex-direction: column; gap: 12px; }
    h2 { margin: 0; font-size: 17px; }
    h3 { margin: 8px 0 0; font-size: 14px; font-weight: 600; }
    p { margin: 0; }
    .muted { color: var(--sf-muted); }
    .small { font-size: 13px; }
    .warn { color: var(--sf-warn-text); }
    .rule { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr) minmax(0, 1.4fr) auto; gap: 8px; align-items: center; }
    .rule > .small { grid-column: 1 / -1; }
    .add { max-width: 320px; }
    .person { display: flex; align-items: center; justify-content: space-between; gap: 12px; max-width: 420px; font-size: 14px; }
    select, input {
      min-height: 40px; width: 100%; padding: 0 10px; font: inherit; font-size: 14px; border: 1px solid var(--sf-border-strong);
      border-radius: 8px; background: var(--sf-surface); color: var(--sf-text);
    }
    @media (max-width: 700px) {
      .rule { grid-template-columns: minmax(0, 1fr); padding-bottom: 12px; border-bottom: 1px solid var(--sf-border); }
      .rule .button { justify-self: start; }
    }
  `];
}

customElements.define("sunflow-day-context", SunflowDayContext);
