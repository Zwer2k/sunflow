import { LitElement, html, css, nothing, unsafeCSS } from "../../vendor/lit-all.min.js";
import { t } from "../lib/i18n.js";
import { uiSheet } from "../lib/ui.js";
import { setCollapsed } from "../lib/layout.js";
import { framePath } from "../lib/menu-frame.js";

// Main menu: view, label, icon (24 px line icon)
export const VIEWS = [
  ["live", t("Live"), "M3 12h4l3-8 4 16 3-8h4"],
  ["site", t("Grundstück"), "M3 11l9-6 9 6-9 6zM3 11v5l9 6 9-6v-5M12 17v5"],
  ["control", t("Steuerung"), "M8 6h8a6 6 0 0 1 0 12H8A6 6 0 0 1 8 6zM16 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z"],
  ["plan", t("Planung"), "M3 3v18h18M7 15l4-4 3 3 5-6"],
  ["analysis", t("Analyse"), "M5 20V11M11 20V5M17 20v-7M3 20h18"],
  ["stats", t("Statistik"), "M12 3a9 9 0 1 0 9 9h-9zM15 2.5A9 9 0 0 1 21.5 9H15z"],
  ["setup", t("Einstellungen"), "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M16 4v4M10 10v4M18 16v4"],
];

// On a phone the menu is the bar at the bottom, the areas stand above the page
const PHONE = window.matchMedia("(max-width: 700px)");
const MENU_WIDTH = 340;
const HOVER_MS = 120;
const LEAVE_MS = 250;

const MAC = /Mac|iPhone|iPad/.test(navigator.platform ?? "");
/** How the search opens from the keyboard, as shown on the button. */
export const PALETTE_KEYS = MAC ? "⌘K" : t("Strg+K");

/**
 * What Sunflow does with the devices right now, for the pill in the menu bar:
 * {state: "offline" | "controlling" | "paused" | "preview", label, title}, null while unknown.
 */
export function controlState(haConnected, takeover) {
  if (haConnected === false) {
    return { state: "offline", label: t("Offline"), title: t("Keine Verbindung zu Home Assistant – Werte sind evtl. veraltet.") };
  }
  if (!takeover) return null;
  const count = takeover.devices.filter((d) => d.enabled && !d.blocked).length;
  if (!takeover.enabled || !count) {
    return { state: "preview", label: t("Vorschau"), title: t("Sunflow steuert nichts – die Planung zeigt, was es tun würde.") };
  }
  if (takeover.paused) return { state: "paused", label: t("Pausiert"), title: takeover.paused };
  return {
    state: "controlling",
    label: t("Steuert"),
    title: t("Sunflow steuert {count} von {total} Geräten", { count, total: takeover.devices.length }),
  };
}

/**
 * The menu bar: the brand (outside Home Assistant), the main menu, what Sunflow is doing and the
 * search. On a phone the menu is a bar at the bottom, within thumb reach. Asks for another page
 * with "sf-navigate" and for the search with "sf-palette"; further switches go into the slot.
 *
 * menu (lib/layout.js) places it on wider screens: "top" a bar, "left" a column with the names, or with
 * "collapsed" the signs only (the button at its foot switches). subs: the areas of the page open, shown below
 * its entry in the column (both menus on the left); a click asks for the area with "sf-navigate" {view, step}.
 * menus: the areas of every page by view, opening below its entry in the bar (both menus at the top): the mouse
 * opens them by pointing and goes to the page with a click; touch and keyboard open them with the entry itself.
 */
class SunflowAppHeader extends LitElement {
  static properties = {
    view: {},
    menu: { reflect: true },
    collapsed: { type: Boolean, reflect: true },
    // [{key, label, active}] of the page open, below its entry; empty: none
    subs: { attribute: false },
    menus: { attribute: false },
    // The areas of the page open as a second row below the menu, in one frame with it
    row: { attribute: false },
    rowed: { type: Boolean, reflect: true },
    // Room kept for the switches other pages have at the right, in px: the menu stays in place
    spare: { type: Number },
    _frame: { state: true },
    _menu: { state: true },
    _menuLeft: { state: true },
    // Less room than the window: the column of explanations stands at the right (the narrow form, as below 1180 px)
    narrow: { type: Boolean, reflect: true },
    embedded: { type: Boolean, reflect: true },
    haConnected: { attribute: false },
    takeover: { attribute: false },
    badge: { type: Number },
    // The pages of the menu: [view, label, icon] (VIEWS without those switched off, or in a preview's order)
    views: { attribute: false },
    // The properties the page "Grundstück" can switch between, and whether their list is open
    _sites: { state: true },
    _sitesOpen: { state: true },
  };

  constructor() {
    super();
    this.view = null;
    this.menu = "top";
    this.collapsed = false;
    this.subs = [];
    this.menus = {};
    this.row = [];
    this.rowed = false;
    this.spare = 0;
    this._frame = "";
    this._sizes = new ResizeObserver(() => this._measure());
    // The page whose areas are open below the bar, and where
    this._menu = null;
    this._menuLeft = 0;
    this.narrow = false;
    this.embedded = false;
    this.haConnected = null;
    this.takeover = null;
    this.badge = 0;
    this.views = VIEWS;
    this._sites = { scenes: [], current: null };
    this._sitesOpen = false;
    this._onSites = (event) => { this._sites = event.detail; };
    this._onClick = (event) => {
      if (event.composedPath().includes(this)) return;
      this._sitesOpen = false;
      this._closeMenu();
    };
    this._onKey = (event) => {
      if (event.key !== "Escape" || !this._menu) return;
      const tab = this._tab(this._menu);
      const inside = this.renderRoot.activeElement?.closest(".areas");
      this._closeMenu();
      if (inside) tab?.focus();
    };
  }

  connectedCallback() {
    super.connectedCallback();
    window.addEventListener("sf-site-scenes", this._onSites);
    window.addEventListener("click", this._onClick);
    window.addEventListener("keydown", this._onKey);
    this._sizes.observe(this);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    window.removeEventListener("sf-site-scenes", this._onSites);
    window.removeEventListener("click", this._onClick);
    window.removeEventListener("keydown", this._onKey);
    clearTimeout(this._menuTimer);
    this._sizes.disconnect();
    this._observed = [];
  }

  willUpdate(changed) {
    if (changed.has("row")) this.rowed = this.row.length > 0;
  }

  updated() {
    const bars = [...this.renderRoot.querySelectorAll(".tabs, .row")];
    this._observed?.filter((bar) => !bars.includes(bar)).forEach((bar) => this._sizes.unobserve(bar));
    bars.filter((bar) => !this._observed?.includes(bar)).forEach((bar) => this._sizes.observe(bar));
    this._observed = bars;
    this._measure();
  }

  /** The frame around menu and second row, and how much of the page the bar covers. */
  _measure() {
    const row = this.renderRoot?.querySelector(".row");
    const shown = Boolean(row) && !PHONE.matches;
    const height = shown ? this.offsetHeight : null;
    if (height !== this._height) {
      this._height = height;
      this.dispatchEvent(new CustomEvent("sf-header-height", { detail: { height } }));
    }
    if (!shown) return;
    const host = this.getBoundingClientRect();
    const box = (element) => {
      const { left, right, top, bottom } = element.getBoundingClientRect();
      return { left: left - host.left + 0.5, right: right - host.left - 0.5, top: top - host.top + 0.5, bottom: bottom - host.top - 0.5 };
    };
    const menu = box(this.renderRoot.querySelector(".tabs"));
    // Centred below the menu, which the switches at its right may push aside, as far as the window has room
    const spare = Math.max(0, (row.parentNode.host.clientWidth - row.offsetWidth) / 2 - 16);
    const shift = Math.max(-spare, Math.min(spare, (menu.left + menu.right - host.width) / 2));
    row.style.transform = `translateX(${Math.round(shift)}px)`;
    this._frame = framePath(menu, box(row));
  }

  /** Open another property on the page "Grundstück". */
  _openSite(id) {
    this._sitesOpen = false;
    window.dispatchEvent(new CustomEvent("sf-site-open", { detail: { id } }));
  }

  /** The list of properties under the tab "Grundstück", while it is shown and there are several. */
  _renderSites() {
    const { scenes, current } = this._sites;
    return html`<div class="sites" role="menu" aria-label=${t("Grundstücke")}>
      ${scenes.map((scene) => html`<button role="menuitemradio" aria-checked=${String(scene.id === current)} @click=${() => this._openSite(scene.id)}>${scene.name ?? scene.id}</button>`)}
    </div>`;
  }

  _tab(view) {
    return this.renderRoot.querySelector(`.tab[data-view="${view}"]`);
  }

  /** Whether the entry of a page opens its areas: only where the menu is the bar at the top. */
  _hasMenu(view) {
    return Boolean(this.menus?.[view]?.length) && !PHONE.matches;
  }

  _openMenu(view) {
    clearTimeout(this._menuTimer);
    if (!this._hasMenu(view)) {
      this._menu = null;
      return;
    }
    const host = this.getBoundingClientRect();
    const left = this._tab(view).getBoundingClientRect().left - host.left;
    this._menuLeft = Math.max(8, Math.min(left, host.width - MENU_WIDTH - 8));
    this._sitesOpen = false;
    this._menu = view;
  }

  _closeMenu() {
    clearTimeout(this._menuTimer);
    this._menu = null;
  }

  /** The mouse on an entry or on the open menu; on its way from one to the other it may leave both for a moment. */
  _hover(event, view) {
    if (event.pointerType !== "mouse") return;
    clearTimeout(this._menuTimer);
    if (view !== this._menu) this._menuTimer = setTimeout(() => this._openMenu(view), this._menu ? 60 : HOVER_MS);
  }

  _unhover(event) {
    if (event.pointerType !== "mouse") return;
    clearTimeout(this._menuTimer);
    this._menuTimer = setTimeout(() => this._closeMenu(), LEAVE_MS);
  }

  async _clickTab(event, view) {
    // Not every browser tells the pointer with the click; a click from the keyboard has no detail
    const keyboard = event.detail === 0;
    if (!this._hasMenu(view)) {
      this._closeMenu();
      this._go(view);
      return;
    }
    // The mouse has opened the menu already by pointing: its click must not close it again
    if (this._menu === view && (keyboard || this._pointer !== "mouse")) {
      this._closeMenu();
      return;
    }
    this._openMenu(view);
    if (!keyboard) return;
    await this.updateComplete;
    (this.renderRoot.querySelector(".areas .active") ?? this.renderRoot.querySelector(".areas button"))?.focus();
  }

  /** Arrow keys move within the open menu. */
  _menuKey(event) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const items = [...this.renderRoot.querySelectorAll(".areas button")];
    items[(items.indexOf(this.renderRoot.activeElement) + step + items.length) % items.length].focus();
  }

  _renderMenu() {
    const view = this._menu;
    const items = this.menus?.[view];
    if (!items?.length) return nothing;
    const name = this.views.find(([key]) => key === view)?.[1];
    return html`<div class="areas" id="areas" role="group" aria-label=${t("Bereiche von {page}", { page: name })} style=${`left: ${this._menuLeft}px`}
      @pointerenter=${(event) => this._hover(event, view)} @pointerleave=${(event) => this._unhover(event)} @keydown=${(event) => this._menuKey(event)}>
      ${items.map((item) => {
        const active = item.active && view === this.view;
        return html`<button class=${active ? "active" : ""} aria-current=${active ? "page" : "false"} @click=${() => {
          this._closeMenu();
          this.dispatchEvent(new CustomEvent("sf-navigate", { detail: { view, step: item.key }, bubbles: true, composed: true }));
        }}>${item.label}</button>`;
      })}
    </div>`;
  }

  _go(view, step) {
    // The open tab "Grundstück" opens the list of properties
    if (view === "site" && this.view === "site" && this._sites.scenes.length > 1) {
      this._sitesOpen = !this._sitesOpen;
      return;
    }
    this._sitesOpen = false;
    this.dispatchEvent(new CustomEvent("sf-navigate", { detail: { view, step }, bubbles: true, composed: true }));
  }

  _renderBrand() {
    const title = this.views.find(([view]) => view === this.view)?.[1] ?? "";
    return html`<div class="brand">
      <svg width="32" height="32" viewBox="0 0 256 256" aria-hidden="true">
        <!-- Same mark as brand/sunflow.svg: the sun with three energy flows -->
        <g stroke="#F59E0B" stroke-width="11" stroke-linecap="round">
          <line x1="80" y1="12" x2="80" y2="26"></line><line x1="12" y1="80" x2="26" y2="80"></line>
          <line x1="31.9" y1="31.9" x2="41.8" y2="41.8"></line><line x1="128.1" y1="31.9" x2="118.2" y2="41.8"></line>
          <line x1="31.9" y1="128.1" x2="41.8" y2="118.2"></line>
        </g>
        <g fill="none" stroke-width="15" stroke-linecap="round">
          <path d="M80 80 C 150 80, 150 62, 212 62" stroke="#10B981"></path>
          <path d="M80 80 C 140 100, 150 136, 212 136" stroke="#0EA5E9"></path>
          <path d="M80 80 C 110 150, 140 210, 212 210" stroke="#8B5CF6"></path>
        </g>
        <circle cx="80" cy="80" r="40" fill="#F59E0B"></circle>
        <circle cx="224" cy="62" r="18" fill="#10B981"></circle>
        <circle cx="224" cy="136" r="18" fill="#0EA5E9"></circle>
        <circle cx="224" cy="210" r="18" fill="#8B5CF6"></circle>
      </svg>
      <div class="brand-text">
        <div class="title">Sunflow</div>
        <div class="subtitle">${title}</div>
      </div>
    </div>`;
  }

  render() {
    const status = controlState(this.haConnected, this.takeover);
    return html`
      ${this.embedded ? nothing : this._renderBrand()}
      <nav class="tabs" aria-label=${t("Hauptmenü")}>
        ${this.views.map(
          ([view, label, icon]) => html`${this._renderTab(view, label, icon, status)}${this.view === view && this.subs?.length ? this._renderSubs() : nothing}`,
        )}
      </nav>
      ${this.row.length ? this._renderRow() : nothing}
      ${this._sitesOpen && this.view === "site" ? this._renderSites() : nothing}
      ${this._menu ? this._renderMenu() : nothing}
      <div class="tools">
        ${this.menu === "top" && this.spare ? html`<span class="spare" style=${`width: ${this.spare}px`}></span>` : nothing}
        ${status
          ? html`<button class="status ${status.state}" title=${status.title} aria-label=${`${status.label}: ${status.title}`}
              @click=${() => this._go("control", "takeover")}><span class="dot"></span><span class="status-label">${status.label}</span></button>`
          : nothing}
        <button class="search" title=${t("Suchen und springen ({keys})", { keys: PALETTE_KEYS })} aria-label=${t("Suchen und springen")}
          @click=${() => this.dispatchEvent(new CustomEvent("sf-palette", { bubbles: true, composed: true }))}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4"></path></svg>
          <kbd>${PALETTE_KEYS}</kbd>
        </button>
        <slot></slot>
        ${this.menu === "left"
          ? html`<button class="collapse" aria-expanded=${String(!this.collapsed)}
              title=${this.collapsed ? t("Menü mit Namen zeigen") : t("Menü auf Symbole einklappen")}
              aria-label=${this.collapsed ? t("Menü mit Namen zeigen") : t("Menü auf Symbole einklappen")} @click=${() => setCollapsed(!this.collapsed)}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d=${this.collapsed ? "M10 6l6 6-6 6" : "M14 6l-6 6 6 6"}></path></svg>
              <span class="collapse-label">${t("Einklappen")}</span>
            </button>`
          : nothing}
      </div>
    `;
  }

  /** The areas of the page open as a second row (both menus at the top). */
  _renderRow() {
    return html`<svg class="frame" aria-hidden="true"><path d=${this._frame}></path></svg>
      <nav class="row" aria-label=${t("Bereiche")}>
        ${this.row.map((item) => html`<button class="tab ${item.active ? "active" : ""}" aria-current=${item.active ? "page" : "false"} @click=${item.go}><span class="tab-label">${item.label}</span></button>`)}
      </nav>`;
  }

  /** The areas of the page open, below its entry (both menus on the left). */
  _renderSubs() {
    const go = (detail) => this.dispatchEvent(new CustomEvent("sf-navigate", { detail: { view: this.view, ...detail }, bubbles: true, composed: true }));
    return html`<div class="subs" role="group" aria-label=${t("Bereiche")}>
      ${this.subs.map((item) => html`<button class="sub ${item.active ? "active" : ""}" aria-current=${item.active ? "page" : "false"}
        @click=${() => go({ step: item.key })}>${item.label}</button>
        ${item.active && item.children?.length
          ? html`<div class="subs third">${item.children.map((child) => child.group
              ? html`<span class="sub-group">${child.group}</span>`
              : html`<button class="sub ${child.active ? "active" : ""}" aria-current=${child.active ? "page" : "false"}
                  @click=${() => go({ step: item.key, item: child.key })}>${child.done ? "✓ " : ""}${child.label}</button>`)}</div>`
          : nothing}`)}
    </div>`;
  }

  _renderTab(view, label, icon, status) {
    const areas = this.menus?.[view] ?? [];
    const open = this.view === view ? areas.find((item) => item.active)?.label : null;
    return html`<button class="tab ${this.view === view ? "active" : ""}" data-view=${view} title=${areas.length ? nothing : label} aria-label=${open ? `${label}: ${open}` : label}
            aria-current=${this.view === view ? "page" : "false"} aria-expanded=${areas.length ? String(this._menu === view) : nothing}
            aria-controls=${areas.length && this._menu === view ? "areas" : nothing}
            @pointerenter=${(event) => this._hover(event, view)} @pointerleave=${(event) => this._unhover(event)}
            @pointerdown=${(event) => (this._pointer = event.pointerType)} @click=${(event) => this._clickTab(event, view)}>
            <span class="tab-mark">
              <svg class="tab-icon" viewBox="0 0 24 24" aria-hidden="true"><path d=${icon}></path></svg>
              ${view === "control" && status && status.state !== "preview"
                ? html`<span class="tab-dot ${status.state}" title=${status.title}></span>`
                : nothing}
              ${view === "analysis" && this.badge
                ? html`<span class="badge" aria-label=${t("{count} Empfehlungen", { count: this.badge })}>${this.badge}</span>`
                : nothing}
            </span>
            <span class="tab-label">${view === "site" && this.view === "site" && this._sites.scenes.length > 1
              ? this._sites.scenes.find((scene) => scene.id === this._sites.current)?.name ?? label
              : label}</span>
            ${open ? html`<span class="tab-area">${open}</span>` : nothing}
            ${areas.length ? html`<span class="tab-arrow" aria-hidden="true">▾</span>` : nothing}
            ${view === "site" && this.view === "site" && this._sites.scenes.length > 1
              ? html`<span class="tab-more" role="button" aria-label=${t("Grundstück wählen")} aria-expanded=${String(this._sitesOpen)}
                  @click=${(event) => { event.stopPropagation(); this._sitesOpen = !this._sitesOpen; }}>▾</span>`
              : nothing}
          </button>`;
  }

  static styles = [uiSheet, css`
    /* The main menu stays in view while scrolling */
    :host {
      position: sticky; top: 0; z-index: 10; box-sizing: border-box;
      /* Menu centred, the brand (outside Home Assistant) on the left */
      display: grid; grid-template-columns: 1fr auto 1fr; gap: 8px 12px; align-items: center; padding: 8px 16px;
      background: color-mix(in srgb, var(--sf-surface) 86%, transparent);
      backdrop-filter: saturate(1.6) blur(12px); -webkit-backdrop-filter: saturate(1.6) blur(12px);
      border-bottom: 1px solid var(--sf-border);
    }
    * { box-sizing: border-box; }
    button { font: inherit; color: inherit; }
    .brand { grid-column: 1; display: flex; align-items: center; gap: 12px; min-width: 0; }
    .brand svg { flex: none; }
    .brand .title { font-weight: 700; font-size: 17px; line-height: 1.2; letter-spacing: -0.01em; }
    .brand .subtitle { font-size: 13px; color: var(--sf-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    .tabs {
      grid-column: 2; display: flex; gap: 2px; padding: 4px; border-radius: 999px; max-width: 100%; overflow-x: auto;
      background: var(--sf-subtle); border: 1px solid var(--sf-border); scrollbar-width: none;
    }
    .tab {
      position: relative; flex: none; display: flex; align-items: center; gap: 7px; min-height: 34px; padding: 0 12px;
      border: 0; border-radius: 999px; background: transparent; cursor: pointer; font-size: 14px; color: var(--sf-muted);
    }
    .tab:hover { color: var(--sf-text); }
    .tab.active { background: var(--sf-surface); color: var(--sf-primary-text); font-weight: 600; box-shadow: var(--sf-shadow-sm); }
    /* Emphasis without the wider letters of a bold font: the menu does not move when another entry is active */
    :host([menu="top"]) .tab.active { font-weight: 400; -webkit-text-stroke: 0.4px currentColor; }
    :host([menu="top"]) .tab.active :is(.tab-area, .tab-arrow, .badge) { -webkit-text-stroke: 0; }
    .tab-mark { position: relative; display: flex; }
    .tab-more { margin-left: -2px; padding: 2px 4px; border-radius: 6px; font-size: 12px; }
    .tab-more:hover { background: var(--sf-subtle); }
    .sites {
      position: absolute; top: calc(100% - 4px); left: 50%; transform: translateX(-50%); z-index: 20; min-width: 200px; display: flex; flex-direction: column;
      padding: 4px; border-radius: 12px; background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-md);
    }
    .sites button { text-align: left; border: 0; background: none; padding: 8px 12px; border-radius: 8px; cursor: pointer; font-size: 14px; }
    .sites button:hover { background: var(--sf-subtle); }
    .sites button[aria-checked="true"] { color: var(--sf-primary-text); font-weight: 600; }
    .areas {
      position: absolute; top: calc(100% - 6px); z-index: 20; width: max-content; min-width: 200px; max-width: ${unsafeCSS(MENU_WIDTH)}px; max-height: calc(100vh - 80px); overflow-y: auto;
      display: flex; flex-direction: column; padding: 4px; border-radius: 12px; background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-md);
    }
    .areas button { text-align: left; border: 0; background: none; min-height: 38px; padding: 6px 12px; border-radius: 8px; cursor: pointer; font-size: 14px; }
    .areas button:hover { background: var(--sf-subtle); }
    .areas button.active { background: var(--sf-primary-bg); color: var(--sf-primary-text); font-weight: 600; }
    /* The area open, as its menu is closed most of the time */
    .tab-area { max-width: 150px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 400; color: var(--sf-muted); }
    .tab-arrow { margin-left: -3px; font-size: 11px; }
    .tab-icon { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
    .badge {
      position: absolute; top: -7px; left: 11px; min-width: 16px; height: 16px; padding: 0 4px; border-radius: 8px;
      font-size: 10px; font-weight: 700; line-height: 16px; text-align: center;
      background: var(--sf-warn-text); color: var(--sf-surface); box-shadow: 0 0 0 2px var(--sf-subtle);
    }
    .tab.active .badge { box-shadow: 0 0 0 2px var(--sf-surface); }
    /* What the control is doing, at its menu entry: only on a phone, where the pill has no room */
    .tab-dot { display: none; position: absolute; top: -3px; right: -5px; width: 9px; height: 9px; border-radius: 50%; box-shadow: 0 0 0 2px var(--sf-surface); }

    /* Menu and second row stand in one frame, drawn behind both (lib/menu-frame.js) */
    .frame { position: absolute; inset: 0; z-index: -1; width: 100%; height: 100%; overflow: visible; pointer-events: none; }
    .frame path { fill: var(--sf-subtle); stroke: var(--sf-border); }
    .row {
      grid-column: 1 / -1; grid-row: 2; justify-self: center; display: flex; flex-wrap: wrap; justify-content: center; gap: 2px;
      max-width: 100%; padding: 4px; border: 1px solid transparent;
    }
    .row .tab { min-height: 32px; }
    @media (min-width: 701px) {
      :host([rowed]) { row-gap: 0; }
      :host([rowed]) :is(.brand, .tabs, .tools) { grid-row: 1; }
      :host([rowed]) .tabs { background: none; border-color: transparent; }
    }

    .tools { grid-column: 3; justify-self: end; display: flex; align-items: center; gap: 6px; }
    .subs { display: flex; flex-direction: column; gap: 1px; margin: 2px 0 6px 22px; padding-left: 10px; border-left: 1px solid var(--sf-border); }
    .sub {
      text-align: left; min-height: 32px; padding: 4px 10px; border: 0; border-radius: 8px; background: none; cursor: pointer;
      font-size: 13px; color: var(--sf-muted);
    }
    .sub:hover { color: var(--sf-text); background: var(--sf-subtle); }
    .sub.active { color: var(--sf-primary-text); font-weight: 600; background: var(--sf-primary-bg); }
    .subs.third { margin: 2px 0 4px 10px; }
    .sub-group { padding: 6px 10px 2px; font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--sf-muted); }
    .collapse {
      display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 12px; border-radius: 8px; cursor: pointer;
      border: 1px solid var(--sf-border); background: transparent; color: var(--sf-muted); font-size: 13px;
    }
    .collapse:hover { background: var(--sf-subtle); color: var(--sf-text); }
    .collapse svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
    ::slotted(*) { flex: none; }
    .spare { flex: none; margin-right: -6px; }
    .status {
      display: flex; align-items: center; gap: 7px; height: 34px; padding: 0 12px; border-radius: 999px; cursor: pointer;
      border: 1px solid var(--sf-border); background: transparent; font-size: 13px; font-weight: 600; color: var(--sf-neutral-text);
      white-space: nowrap;
    }
    .status:hover { background: var(--sf-subtle); }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--sf-series-neutral); }
    .status.controlling { color: var(--sf-ok-text); background: var(--sf-ok-bg); border-color: transparent; }
    .status.paused { color: var(--sf-warn-text); background: var(--sf-warn-bg); border-color: transparent; }
    .status.offline { color: var(--sf-error-text); background: var(--sf-error-bg); border-color: transparent; }
    .controlling .dot, .tab-dot.controlling { background: var(--sf-ok); }
    .paused .dot, .tab-dot.paused { background: var(--sf-warn-text); }
    .offline .dot, .tab-dot.offline { background: var(--sf-error-text); }
    .controlling .dot { animation: pulse 2.4s ease-out infinite; }
    @keyframes pulse {
      0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--sf-ok) 55%, transparent); }
      70%, 100% { box-shadow: 0 0 0 7px transparent; }
    }
    @media (prefers-reduced-motion: reduce) { .controlling .dot { animation: none; } }

    .search {
      display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 8px 0 10px; border-radius: 8px; cursor: pointer;
      border: 1px solid var(--sf-border); background: transparent; color: var(--sf-muted);
    }
    .search:hover { background: var(--sf-subtle); color: var(--sf-text); }
    .search svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; }
    kbd {
      font: inherit; font-size: 11px; line-height: 1; padding: 3px 5px; border-radius: 5px; white-space: nowrap;
      border: 1px solid var(--sf-border); background: var(--sf-subtle); color: var(--sf-muted);
    }

    /* Narrow windows: the pages keep their names, the tools shrink to their signs */
    @media (max-width: 1180px) {
      kbd, .status-label { display: none; }
      .search { width: 34px; padding: 0; justify-content: center; }
      .status { width: 34px; padding: 0; justify-content: center; }
      .brand-text { display: none; }
    }
    /* With the arrows of the submenus the names need more room */
    @media (max-width: 1500px) {
      .tab-area, kbd { display: none; }
      .search { width: 34px; padding: 0; justify-content: center; }
    }
    @media (min-width: 701px) and (max-width: 1220px) { :host([menu="top"]) .tabs .tab { padding: 0 8px; } }
    @media (min-width: 901px) and (max-width: 1100px) { :host([menu="top"]) .tabs .tab { padding: 0 6px; gap: 5px; } }
    @media (max-width: 1320px) { :host([menu="top"]) .brand-text { display: none; } }
    :host([narrow][menu="top"]) :is(kbd, .status-label, .brand-text) { display: none; }
    :host([narrow][menu="top"]) :is(.search, .status) { width: 34px; padding: 0; justify-content: center; }
    @media (max-width: 900px) {
      .tabs .tab:not(.active) .tab-label { display: none; }
      .tab { padding: 0 12px; }
    }
    /* Column on the left (wider screens): the menu one below the other, the tools at its foot */
    @media (min-width: 701px) {
      :host([menu="left"]) {
        position: fixed; top: 0; bottom: 0; left: 0; display: flex; flex-direction: column; align-items: stretch; gap: 16px;
        overflow: hidden auto; scrollbar-width: thin; border-bottom: 0; border-right: 1px solid var(--sf-border);
        background: var(--sf-surface); backdrop-filter: none; -webkit-backdrop-filter: none;
      }
      :host([menu="left"]:not([collapsed])) { width: var(--sf-sidebar-width); padding: 16px 12px; }
      :host([menu="left"][collapsed]) { width: var(--sf-rail-width); padding: 14px 8px; align-items: center; }
      :host([menu="left"]:not([collapsed])) .brand { padding: 0 6px; }
      :host([menu="left"]:not([collapsed])) .brand-text { display: block; }
      :host([menu="left"]:not([collapsed])) .brand .subtitle, :host([menu="left"][collapsed]) .brand-text { display: none; }
      :host([menu="left"]:not([collapsed])) .tabs, :host([menu="left"][collapsed]) .tabs {
        flex-direction: column; max-width: none; overflow: visible; padding: 0; gap: 2px; border: 0; border-radius: 0; background: none;
      }
      :host([menu="left"]:not([collapsed])) .tab { justify-content: flex-start; gap: 10px; min-height: 40px; padding: 0 12px; border-radius: 10px; }
      :host([menu="left"]:not([collapsed])) .tab .tab-label { display: block; }
      :host([menu="left"][collapsed]) .tab { justify-content: center; width: 48px; min-height: 44px; padding: 0; border-radius: 12px; }
      :host([menu="left"][collapsed]) .tab .tab-label, :host([menu="left"][collapsed]) .tab-more { display: none; }
      :host([menu="left"]:not([collapsed])) .tab.active, :host([menu="left"][collapsed]) .tab.active { background: var(--sf-primary-bg); box-shadow: none; }
      :host([menu="left"][collapsed]) .tab-dot { display: block; }
      :host([menu="left"]:not([collapsed])) .tools, :host([menu="left"][collapsed]) .tools {
        margin-top: auto; flex-direction: column; align-items: stretch; gap: 8px; justify-self: auto;
      }
      :host([menu="left"][collapsed]) .tools { align-items: center; }
      :host([menu="left"]:not([collapsed])) .status, :host([menu="left"]:not([collapsed])) .search { width: auto; justify-content: flex-start; padding: 0 12px; }
      :host([menu="left"]:not([collapsed])) .status-label, :host([menu="left"]:not([collapsed])) kbd { display: inline; }
      :host([menu="left"]:not([collapsed])) kbd { margin-left: auto; }
      :host([menu="left"][collapsed]) .status, :host([menu="left"][collapsed]) .search { width: 40px; padding: 0; justify-content: center; }
      :host([menu="left"][collapsed]) .status-label, :host([menu="left"][collapsed]) kbd { display: none; }
      :host([menu="left"][collapsed]) .collapse { width: 40px; padding: 0; justify-content: center; }
      :host([menu="left"][collapsed]) .collapse-label { display: none; }
      :host([menu="left"]:not([collapsed])) .sites { position: fixed; top: 72px; left: calc(var(--sf-sidebar-width) + 8px); transform: none; }
      :host([menu="left"][collapsed]) .sites { position: fixed; top: 72px; left: calc(var(--sf-rail-width) + 8px); transform: none; }
    }
    @media (max-width: 700px) {
      /* Without the own brand (inside Home Assistant) the header is only the bottom bar */
      :host { position: static; display: flex; padding: 4px 8px; border-bottom: 0; background: none; backdrop-filter: none; -webkit-backdrop-filter: none; }
      :host([embedded]) { padding: 0; }
      .brand-text, :host([menu="top"]) .brand-text { display: block; }
      .brand .subtitle { display: none; }
      .tools { margin-left: auto; }
      :host([embedded]) .tools, .status, ::slotted(*) { display: none; }
      /* Phones: bar with sign and name fixed at the bottom, within thumb reach */
      .tabs {
        position: fixed; left: 0; right: 0; bottom: 0; z-index: 10; border-radius: 0; gap: 0; border: 0;
        justify-content: space-around; padding: 4px 4px calc(4px + env(safe-area-inset-bottom));
        background: color-mix(in srgb, var(--sf-surface) 90%, transparent);
        backdrop-filter: saturate(1.6) blur(12px); -webkit-backdrop-filter: saturate(1.6) blur(12px);
        border-top: 1px solid var(--sf-border);
      }
      .tab, .tab.active { flex: 1 1 auto; min-width: 0; flex-direction: column; gap: 2px; min-height: 52px; padding: 4px 0; background: none; box-shadow: none; border-radius: 12px; }
      .tab-mark { justify-content: center; width: 52px; padding: 3px 0; border-radius: 999px; transition: background-color var(--sf-fast); }
      .tab.active .tab-mark { background: var(--sf-primary-bg); }
      .tab-icon { width: 22px; height: 22px; }
      .tabs .tab:not(.active) .tab-label, .tab-label {
        display: block; max-width: 100%; font-size: 10px; font-weight: 500; line-height: 1.2; letter-spacing: -0.02em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
      }
      .badge { top: 0; left: calc(50% + 4px); box-shadow: 0 0 0 2px var(--sf-surface); }
      .tab-dot { display: block; top: 2px; right: 10px; }
      .tab-more, .tab-area, .tab-arrow, .areas, .subs, .row, .frame, .spare, .collapse { display: none; }
      .sites { position: fixed; top: auto; bottom: calc(68px + env(safe-area-inset-bottom)); }
    }
  `];
}

customElements.define("sf-app-header", SunflowAppHeader);
