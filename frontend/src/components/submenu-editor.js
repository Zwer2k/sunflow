import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { t } from "../lib/i18n.js";
import { configurable, entriesOf, entryLabel, hiddenOf } from "../lib/sections.js";
import { uiSheet } from "../lib/ui.js";

const PAGES = [["control", t("Steuerung")], ["plan", t("Planung")], ["analysis", t("Analyse")], ["stats", t("Statistik")]];

/**
 * The submenu of each page: which areas it shows, their order and which stand together on one page.
 *
 * submenus: {page: [{name, areas}]} and hidden: {page: [area]} of the display settings; fires
 * "submenus-change" with the changed ones as {submenus} and/or {hidden_areas}.
 */
class SunflowSubmenuEditor extends LitElement {
  static properties = {
    submenus: { attribute: false },
    hidden: { attribute: false },
    _page: { state: true },
  };

  constructor() {
    super();
    this.submenus = {};
    this.hidden = {};
    this._page = "plan";
  }

  get _entries() {
    return entriesOf(this._page, this.submenus?.[this._page]);
  }

  _change(detail) {
    this.dispatchEvent(new CustomEvent("submenus-change", { detail }));
  }

  _show(key, shown) {
    const hidden = hiddenOf(this._page, this.hidden).filter((other) => other !== key);
    this._change({ hidden_areas: { ...this.hidden, [this._page]: shown ? hidden : [...hidden, key] } });
  }

  _reset() {
    const without = (all) => Object.fromEntries(Object.entries(all ?? {}).filter(([page]) => page !== this._page));
    this._change({ submenus: without(this.submenus), hidden_areas: without(this.hidden) });
  }

  /** Save the page's entries; the usual ones are not kept, so areas added later take their usual place. */
  _save(entries) {
    const { [this._page]: _old, ...others } = this.submenus ?? {};
    const usual = configurable(this._page).map(([key]) => key).join();
    const same = entries.every(({ name, areas }) => !name && areas.length === 1) && entries.map(({ areas }) => areas[0]).join() === usual;
    this._change({ submenus: same ? others : { ...others, [this._page]: entries } });
  }

  /** The areas one after the other, each with whether it stands with the one before. */
  _rows() {
    return this._entries.flatMap(({ name, areas }, entry) => areas.map((key, i) => ({ key, joined: i > 0, name: i ? "" : name, entry, size: areas.length })));
  }

  _saveRows(rows) {
    const entries = [];
    for (const { key, joined, name } of rows) {
      if (joined && entries.length) entries.at(-1).areas.push(key);
      else entries.push({ name, areas: [key] });
    }
    // A name belongs to areas put together
    this._save(entries.map(({ name, areas }) => ({ name: areas.length > 1 ? name : "", areas })));
  }

  _join(index, joined) {
    this._saveRows(this._rows().map((row, i) => (i === index ? { ...row, joined } : row)));
  }

  /** Swap an area with its neighbour; which places stand together stays. */
  _move(index, step) {
    const rows = this._rows();
    const [a, b] = [rows[index], rows[index + step]];
    rows[index] = { ...a, key: b.key };
    rows[index + step] = { ...b, key: a.key };
    this._saveRows(rows);
  }

  render() {
    const labels = new Map(configurable(this._page));
    const rows = this._rows();
    const hidden = hiddenOf(this._page, this.hidden).filter((key) => labels.has(key));
    const shown = (key) => !hidden.includes(key);
    return html`<details>
      <summary>${t("Bereiche auswählen, zusammenfassen und ordnen")}</summary>
      <p class="muted">${t("Bereiche ohne Haken fehlen im Menü; „Suchen und springen“ findet sie weiter. Zusammengefasste Bereiche stehen untereinander auf einer Seite und haben einen Eintrag im Untermenü. Gilt in jedem Browser.")}</p>
      <div class="pages" role="group" aria-label=${t("Seiten")}>
        ${PAGES.map(([page, label]) => html`<button class=${page === this._page ? "active" : ""} aria-pressed=${String(page === this._page)} @click=${() => (this._page = page)}>${label}</button>`)}
      </div>
      <ol>
        ${rows.map((row, i) => html`<li class=${row.joined ? "joined" : ""}>
          ${row.size > 1 && !row.joined
            ? html`<label class="name"><span>${t("Name im Menü")}</span><input type="text" maxlength="40" .value=${row.name}
                placeholder=${entryLabel("", this._entries[row.entry].areas.map((key) => labels.get(key)))}
                @change=${(event) => this._saveRows(rows.map((other, k) => (k === i ? { ...other, name: event.target.value.trim() } : other)))}></label>`
            : nothing}
          <div class="row">
            <label class="area ${shown(row.key) ? "" : "off"}"><input type="checkbox" .checked=${shown(row.key)}
              ?disabled=${shown(row.key) && hidden.length === labels.size - 1} @change=${(event) => this._show(row.key, event.target.checked)}>
              <span>${labels.get(row.key)}</span></label>
            ${i ? html`<label class="join"><input type="checkbox" .checked=${row.joined} @change=${(event) => this._join(i, event.target.checked)}
              aria-label=${t("{area} mit dem Bereich darüber zusammenfassen", { area: labels.get(row.key) })}>${t("mit darüber")}</label>` : nothing}
            <button class="move" ?disabled=${i === 0} aria-label=${t("{name} nach oben", { name: labels.get(row.key) })} @click=${() => this._move(i, -1)}>↑</button>
            <button class="move" ?disabled=${i === rows.length - 1} aria-label=${t("{name} nach unten", { name: labels.get(row.key) })} @click=${() => this._move(i, 1)}>↓</button>
          </div>
        </li>`)}
      </ol>
      <div class="actions">
        <button class="secondary" ?disabled=${this._entries.length === 1} @click=${() => this._save([{ name: "", areas: rows.map(({ key }) => key) }])}>${t("Alles auf eine Seite")}</button>
        <button class="secondary" ?disabled=${!this.submenus?.[this._page] && !this.hidden?.[this._page]} @click=${() => this._reset()}>${t("Zurücksetzen")}</button>
      </div>
    </details>`;
  }

  static styles = [uiSheet, css`
    :host { display: block; margin-top: 10px; font-size: 14px; }
    summary { min-height: 36px; align-content: center; font-weight: 600; }
    p { margin: 0 0 10px; }
    .muted { color: var(--sf-muted); font-size: 13px; }
    .pages { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 10px; }
    .pages button { min-height: 36px; padding: 0 14px; border: 1px solid var(--sf-border); border-radius: 999px; background: none; color: inherit; font: inherit; cursor: pointer; }
    .pages button.active { background: var(--sf-primary-bg); color: var(--sf-primary-text); border-color: transparent; font-weight: 600; }
    ol { margin: 0; padding: 0; list-style: none; max-width: 560px; }
    li { margin-top: 8px; padding: 4px 10px; border: 1px solid var(--sf-border); border-radius: 8px; }
    /* Areas together stand in one box */
    li.joined { margin-top: 0; border-top: 0; border-top-left-radius: 0; border-top-right-radius: 0; }
    li:has(+ .joined) { border-bottom: 0; border-bottom-left-radius: 0; border-bottom-right-radius: 0; }
    .row { display: flex; align-items: center; gap: 6px; min-height: 36px; }
    .area { flex: 1; display: flex; align-items: center; gap: 8px; min-width: 0; min-height: 36px; overflow-wrap: anywhere; }
    .area.off { color: var(--sf-muted); }
    .join { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--sf-muted); white-space: nowrap; }
    .move { width: 34px; height: 34px; border: 0; border-radius: 8px; background: none; color: inherit; font: inherit; cursor: pointer; }
    .move:hover:not(:disabled) { background: var(--sf-subtle); }
    .name { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 4px 0; font-size: 13px; color: var(--sf-muted); }
    .name input { flex: 1 1 180px; min-height: 36px; padding: 0 10px; border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); font: inherit; }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
    .actions button { min-height: 36px; padding: 0 14px; font: inherit; }
  `];
}

customElements.define("sf-submenu-editor", SunflowSubmenuEditor);
