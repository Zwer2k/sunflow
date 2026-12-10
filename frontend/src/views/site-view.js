import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import "../components/site-scene.js";
import "../components/picker.js";
import { uiSheet } from "../lib/ui.js";
import { api } from "../lib/api.js";
import { poll } from "../lib/poll.js";
import { STYLES, TEMPLATES, applyStyle, arrayFor, fromTemplate, newObject, proposeSite, slopesOf } from "../lib/site/propose.js";
import { t } from "../lib/i18n.js";

const REFRESH_MS = 10 * 1000;
const CHECK_DELAY_MS = 250;
const KINDS = {
  building: t("Gebäude"),
  garage: t("Garage"),
  carport: t("Carport"),
  fence: t("Zaun"),
  battery: t("Speicher"),
  wallbox: t("Wallbox"),
  grid: t("Netzanschluss"),
  consumer: t("Verbraucher"),
  tree: t("Baum"),
  obstacle: t("Hindernis/Nachbarhaus"),
  path: t("Weg/Fläche"),
};
// Names of the settings in the editor (the schema's descriptions explain them in the JSON view and to an agent)
const FIELDS = {
  name: t("Name"),
  x: t("Position x (m)"),
  z: t("Position z (m)"),
  rotation: t("Drehung (°)"),
  width: t("Breite (m)"),
  depth: t("Tiefe (m)"),
  height: t("Höhe (m)"),
  floors: t("Geschosse"),
  wall_color: t("Wände"),
  hub: t("Energie läuft hier zusammen (Hausanschluss)"),
  shape: t("Form"),
  ridge: t("First entlang"),
  pitch_front: t("Neigung vorn/links (°)"),
  pitch_back: t("Neigung hinten/rechts (°)"),
  pitch: t("Neigung (°)"),
  color: t("Farbe"),
  doors: t("Tore"),
  type: t("Art"),
  crown_diameter: t("Kronendurchmesser (m)"),
  style: t("Art"),
  device: t("Gerät"),
  car_color: t("Farbe des Autos"),
  figure: t("Form"),
  material: t("Belag"),
  north: t("Norden: Richtung der Rückseite (°)"),
  night_brightness: t("Nacht"),
  day_brightness: t("Tag"),
  quality: t("Qualität"),
  surface: t("Fläche"),
  plane: t("Prognosefläche"),
  count: t("Anzahl Module"),
  orientation: t("Ausrichtung der Module"),
  show: t("Schild zeigen"),
  wall_material: t("Wandoberfläche"),
  roof: t("Dachform"),
  offset: t("Versatz (m)"),
  offset_up: t("Abstand von der Traufe (m)"),
  facade: t("Fassade"),
  side: t("Seite"),
  floor: t("Geschoss (0 = Erdgeschoss)"),
  window: t("mit Fenster"),
};
const GROUPS = { roof: t("Dach"), module: t("Modul"), labels: t("Schild") };
const OPTIONS = {
  shape: { gable: t("Satteldach"), hip: t("Walmdach"), shed: t("Pultdach"), flat: t("Flachdach"), box: t("Quader"), cylinder: t("Zylinder"), house: t("Haus") },
  ridge: { width: t("der Breite"), depth: t("der Tiefe") },
  orientation: { portrait: t("hochkant"), landscape: t("quer") },
  surface: {
    roof_front: t("Dach vorn"), roof_back: t("Dach hinten"), roof_left: t("Dach links"), roof_right: t("Dach rechts"), roof_top: t("Flachdach"),
    facade_front: t("Fassade/Seite vorn"), facade_back: t("Fassade/Seite hinten"), facade_left: t("Fassade links"), facade_right: t("Fassade rechts"),
  },
  type: {
    deciduous: t("Laubbaum"), conifer: t("Nadelbaum"), dormer: t("Gaube"), skylight: t("Dachfenster"), chimney: t("Schornstein"),
    window: t("Fenster"), door: t("Tür"), french_door: t("Terrassentür"), garage_door: t("Tor"),
  },
  style: {
    wood: t("Holz"), picket: t("Lattenzaun"), metal: t("Stabmatten"), chain_link: t("Maschendraht"), wall: t("Mauer"),
    gabion: t("Gabionen"), hedge: t("Hecke"), planted: t("Bepflanzt"), pv: t("PV-Zaun"), none: t("keiner"),
  },
  figure: { box: t("Kasten"), tank: t("Speicher/Kessel") },
  material: {
    paving: t("Pflaster"), gravel: t("Kies"), concrete: t("Beton"), tiles: t("Ziegel"), slate: t("Schiefer"), metal: t("Blech (Stehfalz)"),
    bitumen: t("Bitumen"), green: t("Gründach"),
  },
  wall_material: { plaster: t("Putz"), brick: t("Klinker"), wood: t("Holz"), concrete: t("Beton") },
  roof: { shed: t("Schleppdach"), gable: t("Satteldach"), flat: t("Flachdach") },
  facade: { front: t("vorn"), back: t("hinten"), left: t("links"), right: t("rechts") },
  side: { front: t("vorn"), back: t("hinten"), left: t("links"), right: t("rechts") },
  quality: { high: t("hoch"), medium: t("mittel"), low: t("niedrig (schwache Geräte)") },
};
const SKIP = new Set(["id", "kind", "version", "pv", "objects", "wings", "roof_parts", "openings"]);
// Parts of a building edited as lists: the definition of an item, its title, and a new one
const PARTS = {
  wings: { def: "Wing", title: t("Anbauten"), item: t("Anbau {number}"), add: t("Anbau hinzufügen"), create: () => ({ side: "right" }) },
  roof_parts: { def: "RoofPart", title: t("Gauben, Dachfenster, Schornsteine"), item: t("Dachaufbau {number}"), add: t("Dachaufbau hinzufügen"), create: (object) => ({ type: "dormer", surface: slopesOf(object.roof).at(-1) }) },
  openings: { def: "Opening", title: t("Fenster und Türen"), item: t("Öffnung {number}"), add: t("Öffnung hinzufügen"), create: () => ({ facade: "front", type: "window" }) },
};

/** The schema's own definition behind a property ($ref, or one of anyOf with null). */
function resolve(schema, prop) {
  const ref = prop.$ref ?? prop.anyOf?.find((p) => p.$ref)?.$ref;
  return ref ? schema.$defs[ref.split("/").at(-1)] : null;
}
const nullable = (prop) => Boolean(prop.anyOf?.some((p) => p.type === "null"));
const base = (prop) => prop.anyOf?.find((p) => p.type !== "null") ?? prop;

/**
 * The property as a 3D scene in full size, with its editor: objects from a palette, moved and turned
 * by mouse; their important settings in the side panel (from the schema), all of them as JSON.
 * Every change is checked by the backend, which fills defaults and tells what is wrong where.
 */
class SunflowSite extends LitElement {
  static properties = {
    _site: { state: true },
    _saved: { state: true },
    _earlier: { state: true },
    _planes: { state: true },
    _location: { state: true },
    _schema: { state: true },
    _orientations: { state: true },
    _live: { state: true },
    _snow: { state: true },
    _editing: { state: true },
    _selected: { state: true },
    _errors: { state: true },
    _json: { state: true },
    _error: { state: true },
    _busy: { state: true },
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
      aside { width: 320px; flex-shrink: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 10px;
        padding: 12px; border: 1px solid var(--sf-border); border-radius: 12px; background: var(--sf-surface); }
      aside h3 { margin: 4px 0 0; font-size: 15px; }
      aside h4 { margin: 4px 0 0; font-size: 13px; color: var(--sf-muted); }
      aside p { margin: 0; font-size: 12px; color: var(--sf-muted); }
      .palette { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
      .palette button { font-size: 12px; padding: 6px 8px; }
      label.field { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--sf-muted); }
      label.check { display: flex; gap: 6px; align-items: center; font-size: 13px; }
      input[type="number"], input[type="text"], select, textarea { width: 100%; box-sizing: border-box; }
      input[type="color"] { width: 100%; height: 30px; padding: 0; border: 1px solid var(--sf-border); border-radius: 6px; background: none; }
      input[type="range"] { width: 100%; }
      textarea { min-height: 260px; font: 12px/1.4 ui-monospace, monospace; }
      .array { border: 1px solid var(--sf-border); border-radius: 10px; padding: 8px; display: flex; flex-direction: column; gap: 8px; }
      .array .head { display: flex; justify-content: space-between; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; }
      .part { display: grid; grid-template-columns: 1fr 80px auto; gap: 6px; align-items: end; }
      .orientation { font-size: 12px; padding: 6px 8px; border-radius: 8px; background: var(--sf-subtle); }
      .orientation.warn { background: color-mix(in srgb, #f59e0b 18%, transparent); }
      .errors { font-size: 12px; color: var(--sf-danger, #c0392b); margin: 0; padding-left: 16px; }
      .tools button { min-width: 36px; }
      .small-button { font-size: 12px; padding: 4px 8px; }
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
    this._earlier = 0;
    this._saved = null;
    this._planes = [];
    this._location = null;
    this._schema = null;
    this._orientations = [];
    this._live = null;
    this._snow = false;
    this._editing = false;
    this._selected = null;
    this._errors = [];
    this._json = null;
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
    clearTimeout(this._checkTimer);
    window.removeEventListener("keydown", this._keys);
  }

  async _load() {
    try {
      const [scene, live] = await Promise.all([api.siteScene(), api.live()]);
      this._planes = scene.planes;
      this._location = scene.location;
      this._schema = scene.schema;
      this._orientations = scene.orientations;
      this._live = live;
      this._saved = scene.site;
      this._earlier = scene.earlier ?? 0;
      this._site = structuredClone(scene.site ?? proposeSite(scene.planes, live));
      this._error = null;
      // A proposal gets the model's defaults before it is shown
      if (!scene.site) this._check();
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
      this._snow = Boolean((await api.plan())?.snow?.planes?.length);
    } catch {
      this._snow = false;
    }
  }

  get _dirty() {
    return JSON.stringify(this._site) !== JSON.stringify(this._saved);
  }

  /** Have the backend check the scene: defaults filled in, orientations computed, or what is wrong where. */
  _check() {
    clearTimeout(this._checkTimer);
    this._checkTimer = setTimeout(async () => {
      const sent = this._site;
      try {
        const result = await api.checkSiteScene(sent);
        this._errors = result.errors;
        // A newer change waits for its own check
        if (!result.errors.length && this._site === sent) {
          this._site = result.site;
          this._orientations = result.orientations;
        }
      } catch (err) {
        this._errors = [{ loc: [], message: err.message }];
      }
    }, CHECK_DELAY_MS);
  }

  /** Change the site, remembering the state before for undo. */
  _change(mutate) {
    this._history.push(structuredClone(this._site));
    if (this._history.length > 50) this._history.shift();
    const site = structuredClone(this._site);
    mutate(site);
    this._site = site;
    this._check();
  }

  _undo() {
    const previous = this._history.pop();
    if (previous) {
      this._site = previous;
      this._check();
    }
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
      this._json = null;
    }
  }

  /** Set a value at a path ("roof.pitch_front", "pv.0.count") of the selected object, or of the scene without one. */
  _set(path, value) {
    this._change((site) => {
      let target = this._selected ? site.objects.find((o) => o.id === this._selected) : site;
      const keys = path.split(".");
      for (const key of keys.slice(0, -1)) {
        target[key] ??= {};
        target = target[key];
      }
      target[keys.at(-1)] = value;
      // One building is where the lines meet
      if (path === "hub" && value) {
        for (const other of site.objects) if (other.kind === "building" && other.id !== this._selected) other.hub = false;
      }
    });
  }

  _add(kind) {
    const object = newObject(kind, 0, 0);
    this._change((site) => site.objects.push(object));
    this._selected = object.id;
    this._json = null;
  }

  _addTemplate(key) {
    const object = fromTemplate(key);
    this._change((site) => site.objects.push(object));
    this._selected = object.id;
    this._json = null;
  }

  _remove(id) {
    this._change((site) => {
      site.objects = site.objects.filter((o) => o.id !== id);
    });
    this._selected = null;
    this._json = null;
  }

  _propose() {
    this._change((site) => {
      const proposal = proposeSite(this._planes, this._live);
      site.north = proposal.north;
      site.objects = proposal.objects;
    });
    this._selected = null;
  }

  async _save() {
    this._busy = true;
    try {
      const before = this._saved;
      this._saved = await api.setSiteScene(this._site);
      if (before) this._earlier = Math.min((this._earlier ?? 0) + 1, 20);
      this._site = structuredClone(this._saved);
      this._error = null;
    } catch (err) {
      this._error = t("Grundstück konnte nicht gespeichert werden: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  /** Bring back the scene saved before the last save (also one an assistant saved over MCP). */
  async _restore() {
    if (!confirm(t("Die zuletzt gespeicherte Fassung wird durch die davor ersetzt. Fortfahren?"))) return;
    this._busy = true;
    try {
      const result = await api.undoSiteScene();
      this._saved = result.site;
      this._earlier = result.earlier;
      this._site = structuredClone(result.site);
      this._history = [];
      this._selected = null;
      this._json = null;
      this._error = null;
      this._check();
    } catch (err) {
      this._error = t("Frühere Fassung nicht wiederhergestellt: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  _discard() {
    this._site = structuredClone(this._saved ?? proposeSite(this._planes, this._live));
    this._history = [];
    this._selected = null;
    this._json = null;
    this._check();
  }

  _previewMoment() {
    if (this._preview === null) return null;
    const moment = new Date();
    moment.setHours(0, this._preview, 0, 0);
    return moment;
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
              ${this._earlier && !this._dirty
                ? html`<button class="secondary" ?disabled=${this._busy} title=${t("{count} frühere Fassungen gespeichert", { count: this._earlier })}
                    @click=${() => this._restore()}>${t("Frühere Fassung")}</button>`
                : nothing}
              <button class="primary" ?disabled=${!this._dirty || this._busy || this._errors.length > 0} @click=${() => this._save()}>${t("Speichern")}</button>
              <button class="secondary" @click=${() => { this._editing = false; this._selected = null; this._json = null; }}>${t("Fertig")}</button>`
          : html`<button class="secondary" @click=${() => { this._editing = true; }}>${t("Bearbeiten")}</button>`}
      </div>
      ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
      ${!this._saved && this._site && !this._error
        ? html`<div class="alert info" role="status">${t("Vorschlag aus deiner Konfiguration: Dachflächen, Speicher und Wallboxen. Unter „Bearbeiten“ passt du ihn an und speicherst ihn.")}</div>`
        : nothing}
      <div class="stage">
        <sf-site-scene .site=${this._site} .live=${this._live} .planes=${this._planes} .location=${this._location}
          ?snow=${this._snow} ?editing=${this._editing} .selected=${this._selected} .moment=${this._previewMoment()}
          @select=${(e) => { this._selected = e.detail.id; this._json = null; }}
          @move=${(e) => this._moveTo(e.detail)}
          @rotate=${(e) => this._turnTo(e.detail)}></sf-site-scene>
        ${this._editing ? this._renderPanel() : nothing}
      </div>
    `;
  }

  _moveTo({ id, x, z }) {
    this._change((site) => Object.assign(site.objects.find((o) => o.id === id) ?? {}, { x, z }));
  }

  _turnTo({ id, rotation }) {
    this._change((site) => Object.assign(site.objects.find((o) => o.id === id) ?? {}, { rotation }));
  }

  _renderPanel() {
    const object = this._site?.objects.find((o) => o.id === this._selected);
    return html`<aside>
      <h3>${t("Hinzufügen")}</h3>
      <div class="palette">
        ${Object.entries(KINDS).map(([kind, label]) => html`<button class="secondary" @click=${() => this._add(kind)}>${label}</button>`)}
      </div>
      <label class="field">${t("Aus Vorlage")}
        <select @change=${(e) => { if (e.target.value) this._addTemplate(e.target.value); e.target.value = ""; }}>
          <option value="">${t("Vorlage wählen …")}</option>
          ${TEMPLATES.map((entry) => html`<option value=${entry.key}>${entry.label}</option>`)}
        </select></label>
      ${this._errors.length
        ? html`<ul class="errors" role="alert">${this._errors.map((error) => html`<li>${this._where(error.loc)}: ${error.message}</li>`)}</ul>`
        : nothing}
      ${object ? this._renderObject(object) : this._renderPlot()}
      ${this._renderJson(object)}
      <button class="secondary" @click=${() => this._propose()}>${t("Neu vorschlagen aus der Konfiguration")}</button>
      <p>${t("Ein Objekt anklicken zum Bearbeiten, ziehen zum Verschieben, mit Umschalt ziehen zum Drehen. Leere Fläche ziehen verschiebt die Ansicht, mit der rechten Maustaste drehen und neigen, das Mausrad zoomt. Entf löscht, Strg+Z macht rückgängig.")}</p>
    </aside>`;
  }

  /** Where an error is: the object's name instead of its index. */
  _where(loc) {
    if (loc[0] === "objects" && typeof loc[1] === "number") {
      const object = this._site?.objects[loc[1]];
      return [object?.name ?? KINDS[object?.kind] ?? loc[1], ...loc.slice(3)].join(" › ");
    }
    return loc.join(" › ") || t("Szene");
  }

  /** The definition of an object's kind in the schema. */
  _definition(kind) {
    return Object.values(this._schema?.$defs ?? {}).find((def) => def.properties?.kind?.const === kind);
  }

  /** The basic settings of a definition as controls; nested objects as a group, in schema order. */
  _fields(definition, value, path = "") {
    if (!definition) return nothing;
    const entries = Object.entries(definition.properties ?? {}).filter(([key]) => !SKIP.has(key));
    const groups = entries.filter(([, prop]) => resolve(this._schema, prop)?.properties);
    // The object's own settings first, then its parts (roof, label …) as groups
    return html`
      ${entries.filter(([, prop]) => !resolve(this._schema, prop)?.properties && prop.level === "basic")
        .map(([key, prop]) => this._control(key, prop, value?.[key], `${path}${key}`))}
      ${groups.map(([key, prop]) => {
        const nested = resolve(this._schema, prop);
        const any = Object.values(nested.properties).some((p) => p.level === "basic");
        return any ? html`<h4>${GROUPS[key] ?? key}</h4>${this._fields(nested, value?.[key] ?? {}, `${path}${key}.`)}` : nothing;
      })}`;
  }

  /** One control by the setting's type and hint (colour, slider, plane, device). */
  _control(key, prop, value, path) {
    const label = FIELDS[key] ?? key;
    const type = base(prop);
    const ui = prop.ui ?? "";
    if (ui === "color") {
      return html`<label class="field">${label}<input type="color" .value=${value ?? prop.default ?? "#888888"} @change=${(e) => this._set(path, e.target.value)} /></label>`;
    }
    if (ui === "slider") {
      return html`<label class="field">${label}: ${Math.round((value ?? prop.default) * 100)} %
        <input type="range" min=${type.minimum ?? 0} max=${type.maximum ?? 1} step="0.05" .value=${String(value ?? prop.default)}
          @input=${(e) => this._slide(path, Number(e.target.value))} @change=${() => { this._sliding = false; this._check(); }} /></label>`;
    }
    if (ui === "plane") {
      return html`<sf-picker label=${label} hide-values empty-label=${t("keine")} .options=${this._planeOptions()} .value=${value ?? ""}
        @change=${(e) => this._set(path, e.detail.value || null)}></sf-picker>`;
    }
    if (ui.startsWith("device:")) {
      return html`<sf-picker label=${label} hide-values empty-label=${t("keins")} .options=${this._deviceOptions(ui.slice(7))} .value=${value ?? ""}
        @change=${(e) => this._set(path, e.detail.value || null)}></sf-picker>`;
    }
    const values = type.enum ?? (type.anyOf ? type.anyOf.flatMap((p) => p.enum ?? (p.const !== undefined ? [p.const] : [])) : null);
    if (values?.length) {
      return html`<label class="field">${label}
        <select @change=${(e) => this._set(path, e.target.value)}>
          ${values.map((option) => html`<option value=${option} ?selected=${option === (value ?? prop.default)}>${OPTIONS[key]?.[option] ?? option}</option>`)}
        </select></label>`;
    }
    if (type.type === "boolean") {
      return html`<label class="check"><input type="checkbox" .checked=${Boolean(value ?? prop.default)} @change=${(e) => this._set(path, e.target.checked)} /> ${label}</label>`;
    }
    if (type.type === "number" || type.type === "integer") {
      const step = type.type === "integer" || key === "rotation" || key.startsWith("pitch") || key === "north" ? 1 : 0.1;
      return html`<label class="field">${label}
        <input type="number" step=${step} min=${type.minimum ?? type.exclusiveMinimum ?? ""} max=${type.maximum ?? ""}
          placeholder=${nullable(prop) ? t("automatisch") : ""} .value=${value === null || value === undefined ? "" : String(value)}
          @change=${(e) => this._set(path, this._number(e.target.value, prop, type))} /></label>`;
    }
    return html`<label class="field">${label}<input type="text" .value=${value ?? ""} @change=${(e) => this._set(path, e.target.value || null)} /></label>`;
  }

  _number(text, prop, type) {
    if (text === "") return nullable(prop) ? null : prop.default;
    return type.type === "integer" ? Math.round(Number(text)) : Number(text);
  }

  /** A slider changes the site while dragged; the state before goes to undo once, the check runs at the end. */
  _slide(path, value) {
    if (!this._sliding) {
      this._history.push(structuredClone(this._site));
      this._sliding = true;
    }
    const site = structuredClone(this._site);
    site[path] = value;
    this._site = site;
  }

  _planeOptions() {
    return this._planes.map((p) => ({
      value: p.key, label: p.name,
      detail: p.azimuth !== undefined ? t("{azimuth}° · Neigung {tilt}°", { azimuth: Math.round(p.azimuth), tilt: Math.round(p.tilt ?? 0) }) : undefined,
    }));
  }

  _deviceOptions(kind) {
    if (kind === "battery") return (this._live?.batteries ?? []).map((b) => ({ value: b.device_id, label: b.name }));
    const consumers = this._live?.consumers ?? [];
    return consumers.filter((c) => (kind === "vehicle") === (c.kind === "vehicle")).map((c) => ({ value: c.device_id, label: c.name }));
  }

  _stringOptions() {
    return [...new Set(this._planes.flatMap((p) => p.strings ?? []))].map((key) => {
      const plane = this._planes.find((p) => p.strings?.includes(key));
      return { value: key, label: `${plane?.name ?? ""} · ${t("String {index}", { index: key.split(":").at(-1) })}` };
    });
  }

  _renderPlot() {
    return html`
      <h3>${t("Grundstück")}</h3>
      ${this._fields(this._schema, this._site)}
      <p>${t("Die Rückseite des Grundstücks (oben links in der Ansicht) zeigt in diese Himmelsrichtung: 0 Nord, 90 Ost, 180 Süd. Sonne und Schatten richten sich danach.")}</p>
      ${this._renderTime()}`;
  }

  _renderTime() {
    const minutes = this._preview ?? new Date().getHours() * 60 + new Date().getMinutes();
    const clock = `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
    return html`
      <label class="field">${t("Vorschau Uhrzeit: {time}", { time: clock })}
        <input type="range" min="0" max="1439" step="10" .value=${String(minutes)} @input=${(e) => { this._preview = Number(e.target.value); }} /></label>
      ${this._preview !== null ? html`<button class="secondary small-button" @click=${() => { this._preview = null; }}>${t("Zurück zu jetzt")}</button>` : nothing}
      <p>${t("Die Vorschau zeigt das Licht zu einer anderen Uhrzeit heute; sie wird nicht gespeichert.")}</p>`;
  }

  _renderObject(object) {
    const definition = this._definition(object.kind);
    return html`
      <h3>${KINDS[object.kind] ?? object.kind}</h3>
      ${definition?.properties?.wall_material
        ? html`<label class="field">${t("Stil übernehmen")}
            <select @change=${(e) => { if (e.target.value) this._style(object, e.target.value); e.target.value = ""; }}>
              <option value="">${t("Stil wählen …")}</option>
              ${STYLES.map((entry) => html`<option value=${entry.key}>${entry.label}</option>`)}
            </select></label>`
        : nothing}
      ${this._fields(definition, object)}
      ${definition?.properties?.pv ? this._renderArrays(object) : nothing}
      ${Object.keys(PARTS).filter((key) => definition?.properties?.[key]).map((key) => this._renderParts(object, key))}
      <button class="secondary" @click=${() => this._remove(object.id)}>${t("Entfernen")}</button>
    `;
  }

  /** Settings of the selected object that are lists of parts (wings, roof parts, openings), each with its basic settings. */
  _renderParts(object, key) {
    const part = PARTS[key];
    const definition = this._schema?.$defs?.[part.def];
    const items = object[key] ?? [];
    const owner = (site) => site.objects.find((o) => o.id === object.id);
    return html`
      <h4>${part.title}</h4>
      ${items.map((item, index) => html`<div class="array">
        <div class="head"><span>${item.name || t(part.item, { number: index + 1 })}</span>
          <button class="secondary small-button" @click=${() => this._change((site) => owner(site)[key].splice(index, 1))}>${t("Entfernen")}</button></div>
        ${this._fields(definition, item, `${key}.${index}.`)}
        ${key === "wings" ? this._renderArrays(object, index) : nothing}
      </div>`)}
      <button class="secondary small-button" @click=${() => this._change((site) => {
        const target = owner(site);
        target[key] = [...(target[key] ?? []), part.create(target)];
      })}>${part.add}</button>`;
  }

  _style(object, key) {
    this._change((site) => applyStyle(site.objects.find((o) => o.id === object.id), key));
  }

  /** The object's (or one of its wings') PV arrays: surface, plane, number of modules, strings, and their direction against the forecast's. */
  _renderArrays(object, wing = null) {
    const arrayDef = this._schema?.$defs?.PvArray;
    const moduleDef = this._schema?.$defs?.Module;
    const basic = (definition) => Object.entries(definition?.properties ?? {}).filter(([, prop]) => prop.level === "basic" && !prop.$ref);
    const owner = wing === null ? object : object.wings[wing];
    const prefix = wing === null ? "" : `wings.${wing}.`;
    const ownerIn = (site) => {
      const found = site.objects.find((o) => o.id === object.id);
      return wing === null ? found : found.wings[wing];
    };
    return html`
      <h4>${t("PV-Felder")}</h4>
      ${(owner.pv ?? []).map((array, index) => html`<div class="array">
        <div class="head"><span>${t("Feld {number}", { number: index + 1 })}</span>
          <button class="secondary small-button" @click=${() => this._change((site) => ownerIn(site).pv.splice(index, 1))}>${t("Entfernen")}</button></div>
        ${basic(arrayDef).filter(([key]) => key !== "strings").map(([key, prop]) => this._control(key, prop, array[key], `${prefix}pv.${index}.${key}`))}
        ${basic(moduleDef).map(([key, prop]) => this._control(key, prop, array.module?.[key], `${prefix}pv.${index}.module.${key}`))}
        ${this._renderStrings(array, `${prefix}pv.${index}`, (site) => ownerIn(site).pv[index])}
        ${this._renderOrientation(object, index, wing)}
        ${array.plane ? html`<button class="secondary small-button" @click=${() => this._fromConfig(array, (site) => ownerIn(site).pv[index])}>${t("Anzahl und Strings aus der Konfiguration")}</button>` : nothing}
      </div>`)}
      <button class="secondary small-button" @click=${() => this._addArray(object, wing)}>${t("PV-Feld hinzufügen")}</button>`;
  }

  _renderStrings(array, path, target) {
    const parts = array.strings ?? [];
    return html`
      <h4>${t("Strings")}</h4>
      ${parts.map((part, at) => html`<div class="part">
        <sf-picker label=${t("String")} hide-values .options=${this._stringOptions()} .value=${part.string}
          @change=${(e) => this._set(`${path}.strings.${at}.string`, e.detail.value)}></sf-picker>
        <label class="field">${t("Module")}
          <input type="number" min="1" step="1" placeholder=${t("Rest")} .value=${part.count ? String(part.count) : ""}
            @change=${(e) => this._set(`${path}.strings.${at}.count`, e.target.value ? Math.round(Number(e.target.value)) : null)} /></label>
        <button class="secondary small-button" aria-label=${t("Entfernen")} @click=${() => this._change((site) => target(site).strings.splice(at, 1))}>×</button>
      </div>`)}
      <button class="secondary small-button" @click=${() => this._change((site) => {
        target(site).strings = [...(target(site).strings ?? []), { string: this._stringOptions()[0]?.value ?? "" }];
      })}>${t("String-Abschnitt hinzufügen")}</button>
      <p>${t("Die Module werden reihenweise von unten links gezählt; ein Abschnitt ohne Anzahl nimmt den Rest. Ohne Abschnitte gelten die Strings der Prognosefläche.")}</p>`;
  }

  _renderOrientation(object, index, wing = null) {
    const entry = this._orientations.find((o) => o.object === object.id && (o.wing ?? null) === wing && o.index === index);
    if (!entry) return nothing;
    const plane = this._planes.find((p) => p.key === entry.plane);
    const off = entry.deviation && (entry.deviation.azimuth > 15 || entry.deviation.tilt > 5);
    const model = entry.azimuth === null
      ? t("flach, Neigung {tilt}°", { tilt: entry.tilt })
      : t("{azimuth}°, Neigung {tilt}°", { azimuth: Math.round(entry.azimuth), tilt: entry.tilt });
    return html`<div class="orientation ${off ? "warn" : ""}">
      ${t("Im Modell: {model}", { model })}
      ${plane?.azimuth !== undefined
        ? html`<br />${t("Laut Prognose: {azimuth}°, Neigung {tilt}°", { azimuth: Math.round(plane.azimuth), tilt: plane.tilt ?? "–" })}${off
          ? html`<br />${t("Weicht ab: Nordrichtung, Drehung oder Dachneigung prüfen – oder die Angaben bei der Prognose.")}`
          : nothing}`
        : nothing}
    </div>`;
  }

  _addArray(object, wing = null) {
    const owner = wing === null ? object : object.wings[wing];
    const used = new Set((owner.pv ?? []).map((a) => a.surface));
    const candidates = object.kind === "fence" ? ["facade_front", "facade_back"]
      : object.kind === "carport" ? ["roof_front"]
      : slopesOf(owner.roof ?? (wing === null ? undefined : { ridge: "depth" }));
    const surface = candidates.find((s) => !used.has(s)) ?? candidates[0];
    this._change((site) => {
      const found = site.objects.find((o) => o.id === object.id);
      const target = wing === null ? found : found.wings[wing];
      target.pv = [...(target.pv ?? []), { surface }];
    });
  }

  /** Number of modules, strings and optimizers of the array from its plane (optimizers on its strings, else its capacity). */
  _fromConfig(array, target) {
    const plane = this._planes.find((p) => p.key === array.plane);
    if (!plane) return;
    const proposed = arrayFor(plane, array.surface);
    this._change((site) => {
      Object.assign(target(site), { count: proposed.count, strings: proposed.strings, optimizers: proposed.optimizers });
    });
  }

  /** All settings of the selected object (or of the scene) as JSON, applied after the backend's check. */
  _renderJson(object) {
    const open = this._json !== null;
    return html`
      <button class="secondary small-button" @click=${() => { this._json = open ? null : JSON.stringify(object ?? this._withoutObjects(), null, 2); }}>
        ${open ? t("Erweitert schließen") : t("Erweitert (alle Einstellungen als JSON)")}</button>
      ${open
        ? html`<textarea spellcheck="false" .value=${this._json} @input=${(e) => { this._json = e.target.value; }}></textarea>
            <button class="primary small-button" @click=${() => this._applyJson(object)}>${t("Übernehmen")}</button>
            <p>${t("Alle Einstellungen mit ihren Werten; was jede bedeutet, steht in der Beschreibung des Schemas (auch für einen Assistenten). Fehler zeigt Sunflow mit ihrer Stelle.")}</p>`
        : nothing}`;
  }

  _withoutObjects() {
    return Object.fromEntries(Object.entries(this._site ?? {}).filter(([key]) => key !== "objects"));
  }

  async _applyJson(object) {
    let parsed;
    try {
      parsed = JSON.parse(this._json);
    } catch (err) {
      this._errors = [{ loc: [], message: t("Kein gültiges JSON: {error}", { error: err.message }) }];
      return;
    }
    const candidate = structuredClone(this._site);
    if (object) candidate.objects[candidate.objects.findIndex((o) => o.id === object.id)] = parsed;
    else Object.assign(candidate, parsed, { objects: candidate.objects });
    const result = await api.checkSiteScene(candidate);
    this._errors = result.errors;
    if (result.errors.length) return;
    this._history.push(structuredClone(this._site));
    this._site = result.site;
    this._orientations = result.orientations;
    if (object) this._selected = parsed.id;
    this._json = JSON.stringify(object ? result.site.objects.find((o) => o.id === parsed.id) : this._withoutObjects(), null, 2);
  }
}

customElements.define("sunflow-site", SunflowSite);
