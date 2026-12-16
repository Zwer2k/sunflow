import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import { t } from "../lib/i18n.js";
import { uiSheet } from "../lib/ui.js";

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
  const count = takeover.devices.filter((d) => d.enabled).length;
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
 */
class SunflowAppHeader extends LitElement {
  static properties = {
    view: {},
    embedded: { type: Boolean, reflect: true },
    haConnected: { attribute: false },
    takeover: { attribute: false },
    badge: { type: Number },
    // Pages left out of the menu (switched off in the settings)
    hidden: { attribute: false },
    // The properties the page "Grundstück" can switch between, and whether their list is open
    _sites: { state: true },
    _sitesOpen: { state: true },
  };

  constructor() {
    super();
    this.view = null;
    this.embedded = false;
    this.haConnected = null;
    this.takeover = null;
    this.badge = 0;
    this.hidden = [];
    this._sites = { scenes: [], current: null };
    this._sitesOpen = false;
    this._onSites = (event) => { this._sites = event.detail; };
    this._onClick = (event) => {
      if (this._sitesOpen && !event.composedPath().includes(this)) this._sitesOpen = false;
    };
  }

  connectedCallback() {
    super.connectedCallback();
    window.addEventListener("sf-site-scenes", this._onSites);
    window.addEventListener("click", this._onClick);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    window.removeEventListener("sf-site-scenes", this._onSites);
    window.removeEventListener("click", this._onClick);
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

  _go(view) {
    // The open tab "Grundstück" opens the list of properties
    if (view === "site" && this.view === "site" && this._sites.scenes.length > 1) {
      this._sitesOpen = !this._sitesOpen;
      return;
    }
    this._sitesOpen = false;
    this.dispatchEvent(new CustomEvent("sf-navigate", { detail: { view }, bubbles: true, composed: true }));
  }

  _renderBrand() {
    const title = VIEWS.find(([view]) => view === this.view)?.[1] ?? "";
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
        ${VIEWS.filter(([view]) => !this.hidden.includes(view)).map(
          ([view, label, icon]) => html`<button class="tab ${this.view === view ? "active" : ""}" title=${label}
            aria-current=${this.view === view ? "page" : "false"} @click=${() => this._go(view)}>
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
            ${view === "site" && this.view === "site" && this._sites.scenes.length > 1
              ? html`<span class="tab-more" role="button" aria-label=${t("Grundstück wählen")} aria-expanded=${String(this._sitesOpen)}
                  @click=${(event) => { event.stopPropagation(); this._sitesOpen = !this._sitesOpen; }}>▾</span>`
              : nothing}
          </button>`,
        )}
      </nav>
      ${this._sitesOpen && this.view === "site" ? this._renderSites() : nothing}
      <div class="tools">
        ${status
          ? html`<button class="status ${status.state}" title=${status.title} aria-label=${`${status.label}: ${status.title}`}
              @click=${() => this._go("control")}><span class="dot"></span><span class="status-label">${status.label}</span></button>`
          : nothing}
        <button class="search" title=${t("Suchen und springen ({keys})", { keys: PALETTE_KEYS })} aria-label=${t("Suchen und springen")}
          @click=${() => this.dispatchEvent(new CustomEvent("sf-palette", { bubbles: true, composed: true }))}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4"></path></svg>
          <kbd>${PALETTE_KEYS}</kbd>
        </button>
        <slot></slot>
      </div>
    `;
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
    .brand .title { font-weight: 700; font-size: 17px; line-height: 1.2; letter-spacing: -0.01em; }
    .brand .subtitle { font-size: 13px; color: var(--sf-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    .tabs {
      grid-column: 2; display: flex; gap: 2px; padding: 4px; border-radius: 999px; max-width: 100%; overflow-x: auto;
      background: var(--sf-subtle); border: 1px solid var(--sf-border); scrollbar-width: none;
    }
    .tab {
      position: relative; flex: none; display: flex; align-items: center; gap: 7px; min-height: 34px; padding: 0 14px;
      border: 0; border-radius: 999px; background: transparent; cursor: pointer; font-size: 14px; color: var(--sf-muted);
    }
    .tab:hover { color: var(--sf-text); }
    .tab.active { background: var(--sf-surface); color: var(--sf-primary-text); font-weight: 600; box-shadow: var(--sf-shadow-sm); }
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
    .tab-icon { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
    .badge {
      position: absolute; top: -7px; left: 11px; min-width: 16px; height: 16px; padding: 0 4px; border-radius: 8px;
      font-size: 10px; font-weight: 700; line-height: 16px; text-align: center;
      background: var(--sf-warn-text); color: var(--sf-surface); box-shadow: 0 0 0 2px var(--sf-subtle);
    }
    .tab.active .badge { box-shadow: 0 0 0 2px var(--sf-surface); }
    /* What the control is doing, at its menu entry: only on a phone, where the pill has no room */
    .tab-dot { display: none; position: absolute; top: -3px; right: -5px; width: 9px; height: 9px; border-radius: 50%; box-shadow: 0 0 0 2px var(--sf-surface); }

    .tools { grid-column: 3; justify-self: end; display: flex; align-items: center; gap: 6px; }
    ::slotted(*) { flex: none; }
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
    @media (max-width: 900px) {
      .tab:not(.active) .tab-label { display: none; }
      .tab { padding: 0 12px; }
    }
    @media (max-width: 700px) {
      /* Without the own brand (inside Home Assistant) the header is only the bottom bar */
      :host { position: static; display: flex; padding: 4px 8px; border-bottom: 0; background: none; backdrop-filter: none; -webkit-backdrop-filter: none; }
      :host([embedded]) { padding: 0; }
      .brand-text { display: block; }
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
      .tab:not(.active) .tab-label, .tab-label {
        display: block; max-width: 100%; font-size: 10px; font-weight: 500; line-height: 1.2; letter-spacing: -0.02em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
      }
      .badge { top: 0; left: calc(50% + 4px); box-shadow: 0 0 0 2px var(--sf-surface); }
      .tab-dot { display: block; top: 2px; right: 10px; }
      .tab-more { display: none; }
      .sites { position: fixed; top: auto; bottom: calc(68px + env(safe-area-inset-bottom)); }
    }
  `];
}

customElements.define("sf-app-header", SunflowAppHeader);
