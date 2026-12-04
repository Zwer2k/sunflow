import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { t } from "../lib/i18n.js";
import { showModal } from "../lib/modal.js";
import { uiSheet } from "../lib/ui.js";

/**
 * Search and jump: pages, settings, devices and a few switches from the keyboard.
 *
 * `search(query)` returns the entries to show: {label, hint?, icon?, group?, run}. Choosing one
 * closes the palette and calls its run().
 */
class SunflowCommandPalette extends LitElement {
  static properties = {
    search: { attribute: false },
    _query: { state: true },
    _active: { state: true },
  };

  constructor() {
    super();
    this.search = () => [];
    this._query = "";
    this._active = 0;
  }

  get _dialog() {
    return this.renderRoot.querySelector("dialog");
  }

  get isOpen() {
    return this._dialog?.open ?? false;
  }

  async open() {
    this._query = "";
    this._active = 0;
    await this.updateComplete;
    showModal(this._dialog);
    this.renderRoot.querySelector("input").focus();
  }

  close() {
    this._dialog?.close();
  }

  _choose(item) {
    this.close();
    item.run();
  }

  _onKey(e, items) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      this._active = (this._active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % Math.max(items.length, 1);
      this.updateComplete.then(() => this.renderRoot.querySelector("li.active")?.scrollIntoView({ block: "nearest" }));
    } else if (e.key === "Enter" && items[this._active]) {
      e.preventDefault();
      this._choose(items[this._active]);
    }
  }

  render() {
    const items = this.search(this._query);
    const active = Math.min(this._active, items.length - 1);
    return html`
      <dialog aria-label=${t("Suchen und springen")} @click=${(e) => e.target === this._dialog && this.close()}>
        <div class="box">
          <div class="input">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4"></path></svg>
            <input type="text" .value=${this._query} placeholder=${t("Seite, Inhalt, Einstellung oder Gerät suchen …")}
              aria-label=${t("Suchen und springen")} role="combobox" aria-expanded="true" aria-controls="palette-results"
              aria-activedescendant=${items.length ? `palette-${active}` : nothing} autocomplete="off" spellcheck="false"
              @input=${(e) => {
                this._query = e.target.value;
                this._active = 0;
              }}
              @keydown=${(e) => this._onKey(e, items)}>
            <kbd>Esc</kbd>
          </div>
          <ul id="palette-results" role="listbox">
            ${items.length
              ? items.map((item, i) => html`
                  ${item.group && item.group !== items[i - 1]?.group ? html`<li class="group" role="presentation">${item.group}</li>` : nothing}
                  <li id="palette-${i}" role="option" aria-selected=${i === active} class=${i === active ? "active" : ""}
                    @mousemove=${() => (this._active = i)} @click=${() => this._choose(item)}>
                    <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d=${item.icon ?? "M9 6l6 6-6 6"}></path></svg>
                    <span class="label">${item.label}</span>
                    ${item.hint ? html`<span class="hint">${item.hint}</span>` : nothing}
                  </li>`)
              : html`<li class="empty">${t("Nichts gefunden – versuch ein anderes Wort.")}</li>`}
          </ul>
          <div class="foot"><span><kbd>↑</kbd><kbd>↓</kbd> ${t("wählen")}</span><span><kbd>↵</kbd> ${t("öffnen")}</span></div>
        </div>
      </dialog>
    `;
  }

  static styles = [uiSheet, css`
    dialog {
      width: min(600px, calc(100vw - 24px)); max-height: min(70vh, 560px); margin: 12vh auto auto; padding: 0; overflow: hidden;
      border: 1px solid var(--sf-border); border-radius: var(--sf-radius-lg); background: var(--sf-surface); color: var(--sf-text);
      box-shadow: var(--sf-shadow-lg);
    }
    dialog[open] { display: flex; animation: pop .14s ease-out; }
    dialog::backdrop { background: rgb(0 0 0 / 0.4); backdrop-filter: blur(2px); }
    @keyframes pop { from { opacity: 0; transform: translateY(-6px) scale(0.985); } }
    @media (prefers-reduced-motion: reduce) { dialog[open] { animation: none; } }
    * { box-sizing: border-box; }
    .box { display: flex; flex-direction: column; min-height: 0; width: 100%; }
    .input { display: flex; align-items: center; gap: 10px; padding: 0 14px; border-bottom: 1px solid var(--sf-border); }
    .input svg { flex: none; width: 20px; height: 20px; fill: none; stroke: var(--sf-muted); stroke-width: 1.8; stroke-linecap: round; }
    input {
      flex: 1; min-width: 0; height: 52px; border: 0; outline: 0; background: none; color: inherit; font: inherit; font-size: 16px;
    }
    input:focus-visible { outline: 0; }
    ul { flex: 1; min-height: 0; margin: 0; padding: 6px; list-style: none; overflow-y: auto; }
    li { display: flex; align-items: center; gap: 10px; min-height: 40px; padding: 6px 10px; border-radius: 8px; cursor: pointer; }
    li.active { background: var(--sf-primary-bg); color: var(--sf-primary-text); }
    li.group {
      min-height: 0; padding: 8px 10px 2px; cursor: default; font-size: 11px; font-weight: 600; letter-spacing: 0.04em;
      text-transform: uppercase; color: var(--sf-muted);
    }
    li.empty { cursor: default; color: var(--sf-muted); }
    .icon { flex: none; width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; opacity: 0.8; }
    .label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .hint { flex: none; font-size: 12px; opacity: 0.7; }
    .foot { display: flex; gap: 16px; padding: 8px 14px; border-top: 1px solid var(--sf-border); font-size: 12px; color: var(--sf-muted); }
    kbd {
      font: inherit; font-size: 11px; line-height: 1; padding: 3px 5px; margin-right: 2px; border-radius: 5px;
      border: 1px solid var(--sf-border); background: var(--sf-subtle); color: var(--sf-muted);
    }
    @media (pointer: coarse) { .foot { display: none; } li { min-height: 44px; } }
  `];
}

customElements.define("sf-command-palette", SunflowCommandPalette);
