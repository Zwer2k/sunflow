import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import "../components/site-scene.js";
import "../components/picker.js";
import { uiSheet } from "../lib/ui.js";
import { api } from "../lib/api.js";
import { poll } from "../lib/poll.js";
import { newObject, proposeSite } from "../lib/site/propose.js";
import { t } from "../lib/i18n.js";

const REFRESH_MS = 10 * 1000;
const KINDS = {
  building: t("Gebäude"),
  garage: t("Garage"),
  carport: t("Carport"),
  battery: t("Speicher"),
  wallbox: t("Wallbox"),
  grid: t("Netzanschluss"),
  consumer: t("Verbraucher"),
  tree: t("Baum"),
  path: t("Weg/Fläche"),
};
const ROOFS = { gable: t("Satteldach"), hip: t("Walmdach"), shed: t("Pultdach"), flat: t("Flachdach") };
// Roof sides that can carry PV, by roof
const SIDES = { gable: ["a", "b"], hip: ["a", "b"], shed: ["a"], flat: ["a"] };
const SIDE_LABELS = { a: t("Dachseite vorn"), b: t("Dachseite hinten") };

/**
 * The property as a 3D scene in full size, with its editor: objects from a palette, moved by
 * dragging, sized and bound to Sunflow's devices in the side panel; kept with "Speichern".
 */
class SunflowSite extends LitElement {
  static properties = {
    _site: { state: true },
    _saved: { state: true },
    _planes: { state: true },
    _location: { state: true },
    _live: { state: true },
    _snow: { state: true },
    _editing: { state: true },
    _selected: { state: true },
    _error: { state: true },
    _busy: { state: true },
    // Minutes of today to look at the scene at another time; null: now
    _preview: { state: true },
  };

  static styles = [
    uiSheet,
    css`
      :host { display: flex; flex-direction: column; gap: 10px; height: calc(100vh - 120px); min-height: 480px; }
      .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
      .bar .grow { flex: 1; }
      .stage { flex: 1; display: flex; gap: 12px; min-height: 0; }
      sf-site-scene { flex: 1; min-width: 0; }
      aside { width: 300px; flex-shrink: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 12px;
        padding: 12px; border: 1px solid var(--sf-border); border-radius: 12px; background: var(--sf-surface); }
      aside h3 { margin: 0; font-size: 15px; }
      aside p { margin: 0; font-size: 12px; color: var(--sf-muted); }
      input[type="range"] { width: 100%; }
      .palette { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
      .palette button { font-size: 12px; padding: 6px 8px; }
      label.field { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--sf-muted); }
      .row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
      input[type="number"], input[type="text"], select { width: 100%; box-sizing: border-box; }
      input[type="color"] { width: 100%; height: 30px; padding: 0; border: 1px solid var(--sf-border); border-radius: 6px; background: none; }
      .tools button { min-width: 36px; }
      @media (max-width: 760px) {
        :host { height: auto; }
        .stage { flex-direction: column; }
        sf-site-scene { height: 62vh; flex: none; }
        aside { width: auto; }
      }
    `,
  ];

  constructor() {
    super();
    this._site = null;
    this._saved = null;
    this._planes = [];
    this._location = null;
    this._live = null;
    this._snow = false;
    this._editing = false;
    this._selected = null;
    this._error = null;
    this._busy = false;
    this._preview = null;
    this._sliding = false;
    this._history = [];
    this._keys = (event) => this._onKey(event);
  }

  connectedCallback() {
    super.connectedCallback();
    this._load();
    this._stopPolling = poll(() => this._refresh(), REFRESH_MS);
    window.addEventListener("keydown", this._keys);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._stopPolling?.();
    window.removeEventListener("keydown", this._keys);
  }

  async _load() {
    try {
      const [scene, live] = await Promise.all([api.siteScene(), api.live()]);
      this._planes = scene.planes;
      this._location = scene.location;
      this._live = live;
      this._saved = scene.site;
      this._site = structuredClone(scene.site ?? proposeSite(scene.planes, live));
      this._error = null;
    } catch (err) {
      this._error = t("Grundstück konnte nicht geladen werden: {error}", { error: err.message });
    }
    this._refreshSnow();
  }

  async _refresh() {
    try {
      this._live = await api.live();
    } catch {
      // The scene keeps the last values; the next poll tries again
    }
  }

  async _refreshSnow() {
    try {
      const plan = await api.plan();
      this._snow = Boolean(plan?.snow?.planes?.length);
    } catch {
      this._snow = false;
    }
  }

  get _dirty() {
    return JSON.stringify(this._site) !== JSON.stringify(this._saved);
  }

  /** Change the site, remembering the state before for undo. */
  _change(mutate) {
    this._history.push(structuredClone(this._site));
    if (this._history.length > 50) this._history.shift();
    const site = structuredClone(this._site);
    mutate(site);
    this._site = site;
  }

  _undo() {
    const previous = this._history.pop();
    if (previous) this._site = previous;
  }

  _onKey(event) {
    if (!this._editing) return;
    const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(event.composedPath()[0]?.tagName);
    if ((event.ctrlKey || event.metaKey) && event.key === "z" && !typing) {
      event.preventDefault();
      this._undo();
    } else if ((event.key === "Delete" || event.key === "Backspace") && this._selected && !typing) {
      event.preventDefault();
      this._remove(this._selected);
    } else if (event.key === "Escape") {
      this._selected = null;
    }
  }

  _update(id, patch) {
    this._change((site) => {
      const object = site.objects.find((o) => o.id === id);
      if (object) Object.assign(object, patch);
    });
  }

  _updateProps(id, patch) {
    this._change((site) => {
      const object = site.objects.find((o) => o.id === id);
      if (object) object.props = { ...object.props, ...patch };
    });
  }

  _updateBind(id, patch) {
    this._change((site) => {
      const object = site.objects.find((o) => o.id === id);
      if (object) object.bind = { ...object.bind, ...patch };
    });
  }

  _add(kind) {
    const object = newObject(kind, 0, 0);
    this._change((site) => site.objects.push(object));
    this._selected = object.id;
  }

  _remove(id) {
    this._change((site) => {
      site.objects = site.objects.filter((o) => o.id !== id);
    });
    this._selected = null;
  }

  _propose() {
    this._change((site) => Object.assign(site, proposeSite(this._planes, this._live)));
    this._selected = null;
  }

  async _save() {
    this._busy = true;
    try {
      this._saved = await api.setSiteScene(this._site);
      this._site = structuredClone(this._saved);
      this._error = null;
    } catch (err) {
      this._error = t("Grundstück konnte nicht gespeichert werden: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  _discard() {
    this._site = structuredClone(this._saved ?? proposeSite(this._planes, this._live));
    this._history = [];
    this._selected = null;
  }

  render() {
    const scene = () => this.renderRoot.querySelector("sf-site-scene");
    return html`
      <div class="bar">
        <h1 style="margin: 0">${t("Grundstück")}</h1>
        <span class="grow"></span>
        <div class="tools">
          <button class="secondary" title=${t("Ansicht nach links drehen")} aria-label=${t("Ansicht nach links drehen")} @click=${() => scene()?.turn(-1)}>⟲</button>
          <button class="secondary" title=${t("Ansicht nach rechts drehen")} aria-label=${t("Ansicht nach rechts drehen")} @click=${() => scene()?.turn(1)}>⟳</button>
          <button class="secondary" title=${t("Vergrößern")} aria-label=${t("Vergrößern")} @click=${() => scene()?.zoom(1.25)}>+</button>
          <button class="secondary" title=${t("Verkleinern")} aria-label=${t("Verkleinern")} @click=${() => scene()?.zoom(0.8)}>−</button>
        </div>
        ${this._editing
          ? html`
              <button class="secondary" ?disabled=${!this._history.length} @click=${() => this._undo()}>${t("Rückgängig")}</button>
              <button class="secondary" ?disabled=${!this._dirty || this._busy} @click=${() => this._discard()}>${t("Verwerfen")}</button>
              <button class="primary" ?disabled=${!this._dirty || this._busy} @click=${() => this._save()}>${t("Speichern")}</button>
              <button class="secondary" @click=${() => { this._editing = false; this._selected = null; }}>${t("Fertig")}</button>`
          : html`<button class="secondary" @click=${() => { this._editing = true; }}>${t("Bearbeiten")}</button>`}
      </div>
      ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
      ${!this._saved && this._site && !this._error
        ? html`<div class="alert info" role="status">${t("Vorschlag aus deiner Konfiguration: Dachflächen, Speicher und Wallboxen. Unter „Bearbeiten“ passt du ihn an und speicherst ihn.")}</div>`
        : nothing}
      <div class="stage">
        <sf-site-scene .site=${this._site} .live=${this._live} .planes=${this._planes} .location=${this._location}
          ?snow=${this._snow} ?editing=${this._editing} .selected=${this._selected} .moment=${this._previewMoment()}
          @select=${(e) => { this._selected = e.detail.id; }}
          @move=${(e) => this._update(e.detail.id, { x: e.detail.x, z: e.detail.z })}
          @rotate=${(e) => this._update(e.detail.id, { rotation: e.detail.rotation })}></sf-site-scene>
        ${this._editing ? this._renderPanel() : nothing}
      </div>
    `;
  }

  _renderPanel() {
    const object = this._site?.objects.find((o) => o.id === this._selected);
    return html`<aside>
      <h3>${t("Hinzufügen")}</h3>
      <div class="palette">
        ${Object.entries(KINDS).map(([kind, label]) => html`<button class="secondary" @click=${() => this._add(kind)}>${label}</button>`)}
      </div>
      ${object ? this._renderObject(object) : this._renderPlot()}
      ${this._renderLight()}
      <button class="secondary" @click=${() => this._propose()}>${t("Neu vorschlagen aus der Konfiguration")}</button>
      <p class="small muted">${t("Ein Objekt anklicken zum Bearbeiten, ziehen zum Verschieben, mit Umschalt ziehen zum Drehen. Leere Fläche ziehen verschiebt die Ansicht, mit der rechten Maustaste drehen und neigen, das Mausrad zoomt. Entf löscht, Strg+Z macht rückgängig.")}</p>
    </aside>`;
  }

  _number(label, value, onChange, { step = 0.25, min, max } = {}) {
    return html`<label class="field">${label}
      <input type="number" step=${step} min=${min ?? ""} max=${max ?? ""} .value=${String(value ?? "")}
        @change=${(e) => e.target.value !== "" && onChange(Number(e.target.value))} /></label>`;
  }

  /** The moment the preview shows: today at the chosen minute, else now. */
  _previewMoment() {
    if (this._preview === null) return null;
    const moment = new Date();
    moment.setHours(0, this._preview, 0, 0);
    return moment;
  }

  /** A slider changes the site while dragged; the state before it goes to undo once. */
  _slide(patch) {
    if (!this._sliding) {
      this._history.push(structuredClone(this._site));
      this._sliding = true;
    }
    this._site = { ...this._site, ...patch };
  }

  _renderLight() {
    const site = this._site;
    if (!site) return nothing;
    const night = site.night_brightness ?? 0.5;
    const day = site.day_brightness ?? 1;
    const minutes = this._preview ?? new Date().getHours() * 60 + new Date().getMinutes();
    const clock = `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
    return html`
      <h3>${t("Licht")}</h3>
      <label class="field">${t("Nacht: {value} %", { value: Math.round(night * 100) })}
        <input type="range" min="0" max="1" step="0.05" .value=${String(night)}
          @input=${(e) => this._slide({ night_brightness: Number(e.target.value) })} @change=${() => { this._sliding = false; }} /></label>
      <label class="field">${t("Tag: {value} %", { value: Math.round(day * 100) })}
        <input type="range" min="0.4" max="1.3" step="0.05" .value=${String(day)}
          @input=${(e) => this._slide({ day_brightness: Number(e.target.value) })} @change=${() => { this._sliding = false; }} /></label>
      <label class="field">${t("Vorschau Uhrzeit: {time}", { time: clock })}
        <input type="range" min="0" max="1439" step="10" .value=${String(minutes)}
          @input=${(e) => { this._preview = Number(e.target.value); }} /></label>
      ${this._preview !== null
        ? html`<button class="secondary" @click=${() => { this._preview = null; }}>${t("Zurück zu jetzt")}</button>`
        : nothing}
      <p class="small muted">${t("Die Vorschau zeigt das Licht zu einer anderen Uhrzeit heute; sie wird nicht gespeichert.")}</p>`;
  }

  _renderPlot() {
    const site = this._site;
    if (!site) return nothing;
    return html`
      <h3>${t("Grundstück")}</h3>
      <div class="row">
        ${this._number(t("Breite (m)"), site.width, (v) => this._change((s) => { s.width = v; }), { step: 1, min: 5 })}
        ${this._number(t("Tiefe (m)"), site.depth, (v) => this._change((s) => { s.depth = v; }), { step: 1, min: 5 })}
      </div>
      ${this._number(t("Norden: Richtung der Rückseite (°)"), site.north, (v) => this._change((s) => { s.north = ((v % 360) + 360) % 360; }), { step: 5 })}
      <p class="small muted">${t("Die Rückseite des Grundstücks (oben links in der Ansicht) zeigt in diese Himmelsrichtung: 0 Nord, 90 Ost, 180 Süd. Sonne und Schatten richten sich danach.")}</p>
    `;
  }

  _renderObject(object) {
    const id = object.id;
    const props = object.props ?? {};
    return html`
      <h3>${KINDS[object.kind] ?? object.kind}</h3>
      <label class="field">${t("Name")}
        <input type="text" .value=${object.name ?? ""} @change=${(e) => this._update(id, { name: e.target.value || null })} /></label>
      <div class="row">
        ${this._number(t("Position x (m)"), object.x, (v) => this._update(id, { x: v }))}
        ${this._number(t("Position z (m)"), object.z, (v) => this._update(id, { z: v }))}
      </div>
      <div class="row">
        ${this._number(t("Breite (m)"), object.width, (v) => this._update(id, { width: v }), { min: 0.1 })}
        ${this._number(t("Tiefe (m)"), object.depth, (v) => this._update(id, { depth: v }), { min: 0.1 })}
      </div>
      ${this._number(t("Drehung (°)"), object.rotation, (v) => this._update(id, { rotation: v }), { step: 15 })}
      ${this._renderKind(object, props)}
      <button class="secondary" @click=${() => this._remove(id)}>${t("Entfernen")}</button>
    `;
  }

  _renderKind(object, props) {
    const id = object.id;
    const roof = props.roof ?? (object.kind === "garage" ? "flat" : "gable");
    const roofFields = html`
      <label class="field">${t("Dach")}
        <select @change=${(e) => this._updateProps(id, { roof: e.target.value })}>
          ${Object.entries(ROOFS).map(([key, label]) => html`<option value=${key} ?selected=${key === roof}>${label}</option>`)}
        </select></label>
      ${roof !== "flat"
        ? html`<div class="row">
            ${this._number(roof === "gable" ? t("Neigung vorn (°)") : t("Neigung (°)"), props.pitch_a ?? 30, (v) => this._updateProps(id, { pitch_a: v }), { step: 1, min: 0, max: 60 })}
            ${roof === "gable" ? this._number(t("Neigung hinten (°)"), props.pitch_b ?? props.pitch_a ?? 30, (v) => this._updateProps(id, { pitch_b: v }), { step: 1, min: 0, max: 60 }) : nothing}
          </div>`
        : nothing}`;
    const planeOptions = this._planes.map((p) => ({ value: p.key, label: p.name, detail: p.azimuth !== undefined ? t("{azimuth}° · Neigung {tilt}°", { azimuth: Math.round(p.azimuth), tilt: Math.round(p.tilt ?? 0) }) : undefined }));
    const pvFields = (sides) => sides.map((side) => html`<sf-picker label=${`${t("PV auf")} ${object.kind === "carport" ? t("dem Dach") : SIDE_LABELS[side]}`} hide-values empty-label=${t("keine")}
      .options=${planeOptions} .value=${object.bind?.planes?.[side] ?? ""}
      @change=${(e) => this._updateBind(id, { planes: { ...(object.bind?.planes ?? {}), [side]: e.detail.value || null } })}></sf-picker>`);
    const colors = html`<div class="row">
      <label class="field">${t("Wände")}<input type="color" .value=${props.wall ?? "#b48c64"} @change=${(e) => this._updateProps(id, { wall: e.target.value })} /></label>
      <label class="field">${t("Dach")}<input type="color" .value=${props.roofColor ?? "#5f646c"} @change=${(e) => this._updateProps(id, { roofColor: e.target.value })} /></label>
    </div>`;
    const device = (options, label) => html`<sf-picker label=${label} hide-values empty-label=${t("keins")} .options=${options}
      .value=${object.bind?.device ?? ""} @change=${(e) => this._updateBind(id, { device: e.detail.value || null })}></sf-picker>`;
    const consumers = this._live?.consumers ?? [];
    switch (object.kind) {
      case "building":
        return html`
          ${this._number(t("Geschosse"), props.floors ?? 2, (v) => this._updateProps(id, { floors: Math.max(1, Math.round(v)) }), { step: 1, min: 1, max: 6 })}
          ${roofFields}
          ${pvFields(SIDES[roof])}
          ${colors}
          <label><input type="checkbox" .checked=${Boolean(props.hub)} @change=${(e) => this._setHub(id, e.target.checked)} /> ${t("Energie läuft hier zusammen (Hausanschluss)")}</label>`;
      case "garage":
        return html`
          ${this._number(t("Tore"), props.doors ?? 1, (v) => this._updateProps(id, { doors: Math.max(1, Math.min(3, Math.round(v))) }), { step: 1, min: 1, max: 3 })}
          ${roofFields}
          ${pvFields(SIDES[roof])}
          ${colors}`;
      case "carport":
        return html`
          <div class="row">
            ${this._number(t("Höhe (m)"), props.height ?? 2.6, (v) => this._updateProps(id, { height: v }), { step: 0.1, min: 2 })}
            ${this._number(t("Neigung (°)"), props.pitch_a ?? 5, (v) => this._updateProps(id, { pitch_a: v }), { step: 1, min: 0, max: 30 })}
          </div>
          ${pvFields(["a"])}`;
      case "battery":
        return device((this._live?.batteries ?? []).map((b) => ({ value: b.device_id, label: b.name })), t("Speicher"));
      case "wallbox":
        return html`
          ${device(consumers.filter((c) => c.kind === "vehicle").map((c) => ({ value: c.device_id, label: c.name })), t("Wallbox"))}
          <label class="field">${t("Farbe des Autos")}<input type="color" .value=${props.carColor ?? "#8a96a8"} @change=${(e) => this._updateProps(id, { carColor: e.target.value })} /></label>`;
      case "consumer":
        return html`
          ${device(consumers.filter((c) => c.kind !== "vehicle").map((c) => ({ value: c.device_id, label: c.name })), t("Verbraucher"))}
          <label class="field">${t("Form")}
            <select @change=${(e) => this._updateProps(id, { figure: e.target.value })}>
              <option value="box" ?selected=${props.figure !== "tank"}>${t("Kasten")}</option>
              <option value="tank" ?selected=${props.figure === "tank"}>${t("Speicher/Kessel")}</option>
            </select></label>`;
      case "tree":
        return html`<label class="field">${t("Art")}
          <select @change=${(e) => this._updateProps(id, { type: e.target.value })}>
            <option value="deciduous" ?selected=${props.type !== "conifer"}>${t("Laubbaum")}</option>
            <option value="conifer" ?selected=${props.type === "conifer"}>${t("Nadelbaum")}</option>
          </select></label>`;
      default:
        return nothing;
    }
  }

  /** One building is where the lines meet. */
  _setHub(id, on) {
    this._change((site) => {
      for (const object of site.objects) {
        if (object.kind === "building") object.props = { ...object.props, hub: on ? object.id === id : false };
      }
    });
  }
}

customElements.define("sunflow-site", SunflowSite);
