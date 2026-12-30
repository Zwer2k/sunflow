import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import "./site-scene.js";
import { api } from "../lib/api.js";
import { t } from "../lib/i18n.js";

// The property the page "Grundstück" showed last (the same key as there)
const REMEMBER = "sunflow.site";
// The scene itself changes rarely: looked up again after this long
const RELOAD_MS = 10 * 60_000;

/**
 * The property's 3D scene small in the live view, with the live values the view already has. Only drawn
 * while this view is chosen; it pauses by itself while it is out of sight.
 */
class SunflowLiveSite extends LitElement {
  static properties = {
    live: { attribute: false },
    _scene: { state: true },
    _error: { state: true },
  };

  static styles = css`
    :host { display: block; }
    sf-site-scene { width: 100%; height: max(260px, min(var(--flow-room, 60dvh), 70dvh)); }
    p { margin: 24px 0; text-align: center; color: var(--sf-muted); }
  `;

  constructor() {
    super();
    this._scene = null;
    this._error = null;
    this._loaded = 0;
  }

  connectedCallback() {
    super.connectedCallback();
    this._load();
  }

  async _load() {
    let remembered = null;
    try {
      remembered = localStorage.getItem(REMEMBER);
    } catch {
      // Without storage the first property is shown
    }
    try {
      let scene;
      try {
        scene = await api.siteScene(remembered);
      } catch (err) {
        if (!remembered) throw err;
        scene = await api.siteScene();
      }
      this._scene = scene;
      this._error = null;
    } catch (err) {
      this._error = err.message;
    }
    this._loaded = Date.now();
  }

  willUpdate(changed) {
    if (changed.has("live") && this._loaded && Date.now() - this._loaded > RELOAD_MS) this._load();
  }

  /** Where the sun stands: the property's own coordinates, else Home Assistant's. */
  _location(scene) {
    const site = scene.site;
    if ((site?.latitude ?? null) !== null && (site?.longitude ?? null) !== null) return { latitude: site.latitude, longitude: site.longitude };
    return scene.home ?? null;
  }

  render() {
    if (this._error) return html`<p>${t("Grundstück konnte nicht geladen werden: {error}", { error: this._error })}</p>`;
    const scene = this._scene;
    if (!scene) return nothing;
    if (!scene.site) return html`<p>${t("Noch kein Grundstück angelegt: unter „Grundstück“ entsteht es aus einem Vorschlag.")}</p>`;
    return html`<sf-site-scene .site=${scene.site} .live=${this.live} .planes=${scene.planes} .location=${this._location(scene)}></sf-site-scene>`;
  }
}

customElements.define("sf-live-site", SunflowLiveSite);
