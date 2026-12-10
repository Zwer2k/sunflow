import { LitElement, html, css, nothing } from "../../vendor/lit-all.min.js";
import "../components/site-scene.js";
import "../components/site-inspector.js";
import { uiSheet } from "../lib/ui.js";
import { api } from "../lib/api.js";
import { poll } from "../lib/poll.js";
import { footprint, plotCorners } from "../lib/site/build.js";
import { icon } from "../lib/site/icons.js";
import { PALETTE } from "../lib/site/palette.js";
import { duplicate, newObject, proposeSite, sceneId } from "../lib/site/propose.js";
import { t } from "../lib/i18n.js";

const REFRESH_MS = 10 * 1000;
const CHECK_DELAY_MS = 250;
const SNAP = 0.25;
const SCENES_MAX = 12;
// The property shown last, so a reload stays on it
const REMEMBER = "sunflow.site";
// Whether the lines from the labels to their objects are shown, per browser
const LEADERS = "sunflow.site.leaders";

/**
 * The properties as 3D scenes in full size, each on its tab, with their editor: objects are picked
 * from a palette of symbols and placed by a click, moved, sized and turned in the scene; the
 * inspector at the side holds the settings of what is selected (from the schema). Every change is
 * checked by the backend, which fills defaults and tells what is wrong where.
 */
class SunflowSite extends LitElement {
  static properties = {
    _scenes: { state: true },
    _placed: { state: true },
    _site: { state: true },
    _saved: { state: true },
    _earlier: { state: true },
    _planes: { state: true },
    _home: { state: true },
    _zones: { state: true },
    _schema: { state: true },
    _orientations: { state: true },
    _live: { state: true },
    _snow: { state: true },
    _editing: { state: true },
    _selected: { state: true },
    _errors: { state: true },
    _error: { state: true },
    _busy: { state: true },
    _preview: { state: true },
    _placing: { state: true },
    _variants: { state: true },
    _plotEdit: { state: true },
    _terrainEdit: { state: true },
    _grid: { state: true },
    _top: { state: true },
    _steps: { state: true },
    _help: { state: true },
    _leaders: { state: true },
  };

  static styles = [
    uiSheet,
    css`
      :host { display: flex; flex-direction: column; gap: 10px; height: calc(100vh - 120px); min-height: 520px; }
      .icon { flex-shrink: 0; }
      .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
      .bar h1 { margin: 0 6px 0 0; font-size: 22px; }
      .bar .grow { flex: 1; }
      .bar button { display: inline-flex; align-items: center; gap: 6px; min-height: 38px; padding: 0 14px; }
      .bar .square { width: 38px; padding: 0; justify-content: center; }
      .tabs { display: flex; gap: 4px; padding: 3px; border-radius: 10px; background: var(--sf-subtle); max-width: 100%; overflow-x: auto; }
      .tabs button { border: 0; border-radius: 8px; background: none; color: var(--sf-muted); min-height: 32px; padding: 0 12px; cursor: pointer;
        font-weight: 500; white-space: nowrap; }
      .tabs button[aria-selected="true"] { background: var(--sf-surface); color: var(--sf-primary-text); box-shadow: var(--sf-shadow-sm); font-weight: 600; }
      .tabs .add { padding: 0 8px; color: var(--sf-primary); }
      .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--sf-primary); display: inline-block; }
      .stage { flex: 1; display: flex; gap: 10px; min-height: 0; }
      .canvas { flex: 1; min-width: 0; position: relative; display: flex; }
      sf-site-scene { flex: 1; min-width: 0; }
      .palette { width: 156px; flex-shrink: 0; overflow-y: auto; padding: 8px; border: 1px solid var(--sf-border); border-radius: 12px;
        background: var(--sf-surface); display: flex; flex-direction: column; gap: 4px; }
      .palette h3 { margin: 6px 2px 2px; font-size: 11px; letter-spacing: 0.04em; text-transform: uppercase; color: var(--sf-muted); font-weight: 600; }
      .tiles { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; }
      .tile { display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 8px 2px 6px; border: 1px solid transparent; border-radius: 10px;
        background: none; color: var(--sf-text); font-size: 11px; line-height: 1.15; cursor: pointer; min-width: 0; text-align: center; }
      .tile .icon { color: var(--tone); }
      .tile span { max-width: 100%; overflow-wrap: anywhere; }
      .tile:hover { background: color-mix(in srgb, var(--tone) 10%, transparent); }
      .tile[aria-pressed="true"] { background: color-mix(in srgb, var(--tone) 16%, transparent); border-color: var(--tone); }
      .tone-buildings { --tone: #c2570c; }
      .tone-energy { --tone: #b7791f; }
      .tone-garden { --tone: #1a7f37; }
      .tone-around { --tone: #57708a; }
      aside { width: 340px; flex-shrink: 0; overflow-y: auto; padding: 10px; border: 1px solid var(--sf-border); border-radius: 12px; background: var(--sf-bg); }
      .viewbar { position: absolute; left: 50%; bottom: 12px; transform: translateX(-50%); display: flex; gap: 2px; padding: 4px; border-radius: 12px;
        background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-md); }
      .viewbar button { width: 36px; height: 36px; padding: 0; border: 0; border-radius: 8px; background: none; color: var(--sf-text); display: grid;
        place-items: center; cursor: pointer; }
      .viewbar button:hover { background: var(--sf-subtle); }
      .viewbar button[aria-pressed="true"] { background: var(--sf-primary-bg); color: var(--sf-primary-text); }
      .viewbar .sep { width: 1px; margin: 6px 4px; background: var(--sf-border); }
      .hint { position: absolute; left: 50%; top: 12px; transform: translateX(-50%); display: flex; align-items: center; gap: 8px; padding: 7px 14px;
        border-radius: 999px; background: rgba(15, 22, 38, 0.9); color: #ffffff; font-size: 13px; box-shadow: var(--sf-shadow-md); white-space: nowrap;
        max-width: calc(100% - 24px); overflow: hidden; text-overflow: ellipsis; }
      .hint button { border: 0; background: rgba(255, 255, 255, 0.16); color: inherit; border-radius: 999px; padding: 2px 10px; cursor: pointer; }
      .variants { position: absolute; left: 10px; top: 10px; z-index: 2; width: min(300px, calc(100% - 20px)); padding: 8px; border-radius: 12px;
        background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-lg); display: flex; flex-direction: column; gap: 2px; }
      .help { position: absolute; left: 50%; bottom: 62px; transform: translateX(-50%); width: min(460px, calc(100% - 24px)); padding: 12px 14px;
        border-radius: 12px; background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-lg); font-size: 13px; }
      .help ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
      .variants h3 { margin: 2px 6px 4px; font-size: 13px; display: flex; align-items: center; }
      .variants h3 span { flex: 1; }
      .variants button.row { display: flex; align-items: center; gap: 10px; padding: 8px; border: 0; border-radius: 8px; background: none; color: var(--sf-text);
        font: inherit; text-align: left; cursor: pointer; }
      .variants button.row:hover { background: var(--sf-subtle); }
      .variants .row .icon { color: #c2570c; }
      .variants .x { border: 0; background: none; color: var(--sf-muted); cursor: pointer; padding: 2px; display: grid; }
      @media (max-width: 900px) {
        :host { height: auto; }
        .stage { flex-direction: column; }
        .canvas { height: 62vh; flex: none; }
        .palette { width: auto; flex-direction: row; overflow-x: auto; overflow-y: hidden; align-items: flex-start; }
        .palette h3 { display: none; }
        .tiles { display: flex; }
        .tile { width: 64px; flex-shrink: 0; }
        aside { width: auto; }
      }
    `,
  ];

  constructor() {
    super();
    this._scenes = [];
    this._placed = {};
    this._site = null;
    this._earlier = 0;
    this._saved = null;
    this._planes = [];
    this._home = null;
    this._zones = [];
    this._schema = null;
    this._orientations = [];
    this._live = null;
    this._snow = false;
    this._editing = false;
    this._selected = null;
    this._errors = [];
    this._error = null;
    this._busy = false;
    this._preview = null;
    this._placing = null;
    this._variants = null;
    this._plotEdit = false;
    this._terrainEdit = false;
    this._grid = true;
    this._top = false;
    // Steps that can be taken back and done again, counted for the buttons
    this._steps = { undo: 0, redo: 0 };
    this._help = false;
    this._leaders = this._stored(LEADERS) !== "off";
    this._sliding = false;
    this._history = [];
    this._future = [];
    this._keys = (event) => this._onKey(event);
  }

  connectedCallback() {
    super.connectedCallback();
    this._load(this._remembered());
    this._stopPolling = poll(() => this._refresh(), REFRESH_MS);
    window.addEventListener("keydown", this._keys);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._stopPolling?.();
    clearTimeout(this._checkTimer);
    window.removeEventListener("keydown", this._keys);
  }

  _remembered() {
    return this._stored(REMEMBER);
  }

  _remember(id) {
    this._store(REMEMBER, id);
  }

  _stored(key) {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return null;
    }
  }

  _store(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch {
      // Private windows: the default comes back next time
    }
  }

  _toggleLeaders() {
    this._leaders = !this._leaders;
    this._store(LEADERS, this._leaders ? "on" : "off");
  }

  /** Load a property (the first without an id, or when the remembered one is gone) with everything its scene needs. */
  async _load(id = null) {
    try {
      let scene;
      try {
        scene = await api.siteScene(id);
      } catch (err) {
        if (!id) throw err;
        scene = await api.siteScene();
      }
      const live = await api.live();
      this._planes = scene.planes;
      this._home = scene.home ?? null;
      this._zones = scene.zones ?? [];
      this._schema = scene.schema;
      this._orientations = scene.orientations;
      this._scenes = scene.scenes;
      this._placed = scene.placed ?? {};
      this._live = live;
      this._saved = scene.site;
      this._earlier = scene.earlier ?? 0;
      this._site = structuredClone(scene.site ?? proposeSite(scene.planes, live));
      this._error = null;
      this._reset();
      if (scene.site) this._remember(scene.site.id);
      // A proposal gets the model's defaults before it is shown
      else this._check();
    } catch (err) {
      this._error = t("Grundstück konnte nicht geladen werden: {error}", { error: err.message });
    }
    this._refreshSnow();
  }

  /** Nothing selected, nothing to take back: after loading, saving over or discarding. */
  _reset() {
    this._history = [];
    this._future = [];
    this._steps = { undo: 0, redo: 0 };
    this._selected = null;
    this._placing = null;
    this._variants = null;
    this._plotEdit = false;
    this._terrainEdit = false;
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

  /** Where the sun stands for the property shown: its own coordinates, else Home Assistant's. */
  get _location() {
    const site = this._site;
    if ((site?.latitude ?? null) !== null && (site?.longitude ?? null) !== null) return { latitude: site.latitude, longitude: site.longitude };
    return this._home;
  }

  get _scene() {
    return this.renderRoot.querySelector("sf-site-scene");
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

  _remembering() {
    this._history.push(structuredClone(this._site));
    if (this._history.length > 80) this._history.shift();
    this._future = [];
    this._steps = { undo: this._history.length, redo: 0 };
  }

  /** Change the site, remembering the state before for undo. */
  _change(mutate) {
    this._remembering();
    const site = structuredClone(this._site);
    mutate(site);
    this._site = site;
    this._check();
  }

  /** A slider changes the site while it moves: the state before is remembered once, the check runs at the end. */
  _slide(mutate) {
    if (!this._sliding) {
      this._remembering();
      this._sliding = true;
    }
    const site = structuredClone(this._site);
    mutate(site);
    this._site = site;
  }

  _slideEnd() {
    this._sliding = false;
    this._check();
  }

  _step(from, to) {
    const state = from.pop();
    if (!state) return;
    to.push(structuredClone(this._site));
    this._site = state;
    if (this._selected && !state.objects.some((object) => object.id === this._selected)) this._selected = null;
    this._steps = { undo: this._history.length, redo: this._future.length };
    this._check();
  }

  _undo() {
    this._step(this._history, this._future);
  }

  _redo() {
    this._step(this._future, this._history);
  }

  _object(site = this._site) {
    return site?.objects.find((object) => object.id === this._selected) ?? null;
  }

  _onKey(event) {
    if (!this._editing) return;
    const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(event.composedPath()[0]?.tagName);
    const command = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    if (event.key === "Escape") {
      if (this._placing || this._variants || this._terrainEdit || this._plotEdit) {
        this._placing = null;
        this._variants = null;
        this._terrainEdit = false;
        this._plotEdit = false;
      } else {
        this._selected = null;
      }
      return;
    }
    if (typing) return;
    if (command && key === "z") {
      event.preventDefault();
      if (event.shiftKey) this._redo();
      else this._undo();
    } else if (command && key === "y") {
      event.preventDefault();
      this._redo();
    } else if (command && key === "d" && this._selected) {
      event.preventDefault();
      this._duplicate(this._selected);
    } else if ((event.key === "Delete" || event.key === "Backspace") && this._selected) {
      event.preventDefault();
      this._remove(this._selected);
    } else if (event.key.startsWith("Arrow") && this._selected) {
      // Nudge by the grid, a metre with Shift; as on the screen in the view from above
      event.preventDefault();
      const step = event.shiftKey ? 1 : SNAP;
      const [dx, dz] = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
      this._change((site) => {
        const object = this._object(site);
        object.x = Math.round(((object.x ?? 0) + dx) * 100) / 100;
        object.z = Math.round(((object.z ?? 0) + dz) * 100) / 100;
      });
    }
  }

  /** Pick what to place: the next click in the scene puts it there. An entry with variants opens them first. */
  _pick(item) {
    if (item.variants) {
      this._variants = this._variants?.key === item.key ? null : item;
      this._placing = null;
      return;
    }
    this._variants = null;
    this._placing = this._placing?.key === item.key ? null : { ...item, size: footprint(item.object) };
    this._plotEdit = false;
    this._terrainEdit = false;
  }

  _place({ x, z }) {
    const item = this._placing;
    if (!item) return;
    const object = newObject(item.object, x, z);
    this._change((site) => site.objects.push(object));
    this._selected = object.id;
    // Trees and the like: the next click places another
    if (!item.repeat) this._placing = null;
  }

  _duplicate(id) {
    const source = this._site.objects.find((object) => object.id === id);
    if (!source) return;
    const copy = duplicate(source);
    this._change((site) => site.objects.push(copy));
    this._selected = copy.id;
  }

  _remove(id) {
    this._change((site) => {
      site.objects = site.objects.filter((object) => object.id !== id);
    });
    this._selected = null;
  }

  _propose() {
    const others = Object.entries(this._placed).filter(([id]) => id !== this._site.id).map(([, used]) => used);
    this._change((site) => {
      const proposal = proposeSite(this._planes, this._live, this._used(others));
      site.north = proposal.north;
      site.objects = proposal.objects;
    });
    this._selected = null;
  }

  /** Planes and devices other properties show already. */
  _used(entries) {
    return { planes: new Set(entries.flatMap((entry) => entry.planes)), devices: new Set(entries.flatMap((entry) => entry.devices)) };
  }

  /** The plot's outline as corners to change: a rectangle becomes its four corners first. */
  _outline(site) {
    if (!(site.outline?.length >= 3)) site.outline = plotCorners(site).map(({ x, z, border, border_height }) => ({ x, z, border, border_height }));
    return site.outline;
  }

  /** The height points of free terrain, changed as a list. */
  _heights(change) {
    this._change((site) => {
      site.terrain = { ...(site.terrain ?? {}), points: change((site.terrain?.points ?? []).map((point) => ({ ...point }))) };
    });
  }

  /** The points of a polygon or line, changed in the object's own frame. */
  _points(id, change) {
    this._change((site) => {
      const object = site.objects.find((entry) => entry.id === id);
      if (object) object.points = change(object.points.map(([x, z]) => [x, z]), object.shape === "polygon" ? 3 : 2);
    });
  }

  _pointMove({ id, index, x, z }) {
    this._points(id, (points) => points.map((point, at) => (at === index ? [x, z] : point)));
  }

  _pointAdd({ id, index, x, z }) {
    this._points(id, (points) => [...points.slice(0, index + 1), [x, z], ...points.slice(index + 1)]);
  }

  _pointRemove({ id, index }) {
    this._points(id, (points, least) => (points.length > least ? points.filter((_, at) => at !== index) : points));
  }

  _cornerMove({ index, x, z }) {
    this._change((site) => Object.assign(this._outline(site)[index], { x, z }));
  }

  _cornerAdd({ index, x, z }) {
    this._change((site) => {
      const outline = this._outline(site);
      outline.splice(index + 1, 0, { x, z, border: outline[index].border, border_height: outline[index].border_height });
    });
  }

  _cornerRemove({ index }) {
    if (plotCorners(this._site).length <= 3) return;
    this._change((site) => this._outline(site).splice(index, 1));
  }

  async _applyJson({ id, value }) {
    const candidate = structuredClone(this._site);
    if (id) candidate.objects[candidate.objects.findIndex((object) => object.id === id)] = value;
    else Object.assign(candidate, value, { objects: candidate.objects, id: candidate.id });
    try {
      const result = await api.checkSiteScene(candidate);
      this._errors = result.errors;
      if (result.errors.length) return;
      this._remembering();
      this._site = result.site;
      this._orientations = result.orientations;
      if (id) this._selected = value.id;
    } catch (err) {
      this._errors = [{ loc: [], message: err.message }];
    }
  }

  async _save() {
    this._busy = true;
    try {
      const before = this._saved;
      this._saved = await api.setSiteScene(this._site);
      if (before) this._earlier = Math.min((this._earlier ?? 0) + 1, 20);
      this._site = structuredClone(this._saved);
      const entry = { id: this._saved.id, name: this._saved.name };
      this._scenes = this._scenes.some((scene) => scene.id === entry.id) ? this._scenes.map((scene) => (scene.id === entry.id ? entry : scene)) : [...this._scenes, entry];
      this._remember(entry.id);
      this._error = null;
      return true;
    } catch (err) {
      this._error = t("Grundstück konnte nicht gespeichert werden: {error}", { error: err.message });
      return false;
    } finally {
      this._busy = false;
    }
  }

  /** Bring back the scene saved before the last save (also one an assistant saved over MCP). */
  async _restore() {
    if (!confirm(t("Die zuletzt gespeicherte Fassung wird durch die davor ersetzt. Fortfahren?"))) return;
    this._busy = true;
    try {
      const result = await api.undoSiteScene(this._site.id);
      this._saved = result.site;
      this._earlier = result.earlier;
      this._site = structuredClone(result.site);
      this._reset();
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
    this._reset();
    this._check();
  }

  /** Open another property; changes not saved are asked about first. */
  async _open(id) {
    if (id === this._site?.id) return;
    if (this._dirty && this._saved && !confirm(t("Die Änderungen an diesem Grundstück sind nicht gespeichert. Verwerfen und wechseln?"))) return;
    await this._load(id);
  }

  /** A further property: what the others do not show yet is proposed on it, and it is saved right away. */
  async _addScene() {
    // The scene shown is saved first, so the new one does not take its place
    if ((!this._saved || this._dirty) && !(await this._save())) return;
    const name = t("Grundstück {number}", { number: this._scenes.length + 1 });
    const proposal = proposeSite(this._planes, this._live, this._used(Object.values({ ...this._placed, [this._saved.id]: this._usedBy(this._saved) })));
    const site = { ...proposal, id: sceneId(name, this._scenes.map((scene) => scene.id)), name };
    this._busy = true;
    try {
      const checked = await api.checkSiteScene(site);
      if (checked.errors.length) throw new Error(checked.errors[0].message);
      await api.setSiteScene(checked.site);
      await this._load(site.id);
      this._editing = true;
    } catch (err) {
      this._error = t("Grundstück konnte nicht angelegt werden: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  /** Planes and devices a scene shows (as the backend tells for the saved ones). */
  _usedBy(site) {
    const arrays = site.objects.flatMap((object) => [...(object.pv ?? []), ...(object.wings ?? []).flatMap((wing) => wing.pv ?? [])]);
    return { planes: arrays.map((array) => array.plane).filter(Boolean), devices: site.objects.map((object) => object.device).filter(Boolean) };
  }

  async _deleteScene() {
    const name = this._site.name ?? t("Grundstück");
    if (!confirm(t("„{name}“ mit allen Objekten löschen?", { name }))) return;
    this._busy = true;
    try {
      await api.deleteSiteScene(this._site.id);
      await this._load();
    } catch (err) {
      this._error = t("Grundstück konnte nicht gelöscht werden: {error}", { error: err.message });
    } finally {
      this._busy = false;
    }
  }

  _previewMoment() {
    if (this._preview === null) return null;
    const moment = new Date();
    moment.setHours(0, this._preview, 0, 0);
    return moment;
  }

  _toggleTop() {
    this._top = !this._top;
    this._scene?.view(this._top ? "top" : "iso");
  }

  render() {
    const several = this._scenes.length > 1;
    return html`
      <div class="bar">
        <h1>${t("Grundstück")}</h1>
        ${several || this._editing ? this._renderTabs() : nothing}
        <span class="grow"></span>
        ${this._editing
          ? html`
              <button class="secondary square" ?disabled=${!this._steps.undo} title=${t("Rückgängig (Strg+Z)")} aria-label=${t("Rückgängig (Strg+Z)")} @click=${() => this._undo()}>${icon("undo")}</button>
              <button class="secondary square" ?disabled=${!this._steps.redo} title=${t("Wiederholen (Strg+Y)")} aria-label=${t("Wiederholen (Strg+Y)")} @click=${() => this._redo()}>${icon("redo")}</button>
              ${this._earlier && !this._dirty
                ? html`<button class="secondary" ?disabled=${this._busy} title=${t("{count} frühere Fassungen gespeichert", { count: this._earlier })}
                    @click=${() => this._restore()}>${icon("history", 18)}${t("Frühere Fassung")}</button>`
                : nothing}
              <button class="secondary" ?disabled=${!this._dirty || this._busy} @click=${() => this._discard()}>${t("Verwerfen")}</button>
              <button class="primary" ?disabled=${!this._dirty || this._busy || this._errors.length > 0} @click=${() => this._save()}>${icon("save", 18)}${t("Speichern")}</button>
              <button class="secondary" @click=${() => { this._editing = false; this._reset(); }}>${icon("check", 18)}${t("Fertig")}</button>`
          : html`<button class="secondary" @click=${() => { this._editing = true; }}>${icon("pencil", 18)}${t("Bearbeiten")}</button>`}
      </div>
      ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
      ${!this._saved && this._site && !this._error
        ? html`<div class="alert info" role="status">${t("Vorschlag aus deiner Konfiguration: Dachflächen, Speicher und Wallboxen. Unter „Bearbeiten“ passt du ihn an und speicherst ihn.")}</div>`
        : nothing}
      <div class="stage">
        ${this._editing ? this._renderPalette() : nothing}
        <div class="canvas">
          <sf-site-scene .site=${this._site} .live=${this._live} .planes=${this._planes} .location=${this._location}
            ?snow=${this._snow} ?editing=${this._editing} .selected=${this._selected} .moment=${this._previewMoment()}
            .placing=${this._placing?.size ?? null} ?plotEdit=${this._plotEdit} ?terrainEdit=${this._terrainEdit} ?grid=${this._grid} ?leaders=${this._leaders} .snap=${this._grid ? SNAP : 0}
            @select=${(event) => { this._selected = event.detail.id; }}
            @move=${(event) => this._change((site) => Object.assign(site.objects.find((object) => object.id === event.detail.id) ?? {}, { x: event.detail.x, z: event.detail.z }))}
            @rotate=${(event) => this._change((site) => Object.assign(site.objects.find((object) => object.id === event.detail.id) ?? {}, { rotation: event.detail.rotation }))}
            @resize=${(event) => this._change((site) => {
              const { id, ...size } = event.detail;
              Object.assign(site.objects.find((object) => object.id === id) ?? {}, size);
            })}
            @place=${(event) => this._place(event.detail)}
            @corner-move=${(event) => this._cornerMove(event.detail)}
            @corner-add=${(event) => this._cornerAdd(event.detail)}
            @corner-remove=${(event) => this._cornerRemove(event.detail)}
            @point-move=${(event) => this._pointMove(event.detail)}
            @point-add=${(event) => this._pointAdd(event.detail)}
            @point-remove=${(event) => this._pointRemove(event.detail)}
            @height-add=${(event) => this._heights((points) => [...points, event.detail])}
            @height-move=${(event) => this._heights((points) => points.map((point, index) => (index === event.detail.index ? { ...point, x: event.detail.x, z: event.detail.z } : point)))}
            @height-set=${(event) => this._heights((points) => points.map((point, index) => (index === event.detail.index ? { ...point, height: event.detail.height } : point)))}
            @height-remove=${(event) => this._heights((points) => points.filter((_, index) => index !== event.detail.index))}></sf-site-scene>
          ${this._variants ? this._renderVariants() : nothing}
          ${this._editing ? this._renderHint() : nothing}
          ${this._help ? this._renderHelp() : nothing}
          ${this._renderViewBar()}
        </div>
        ${this._editing
          ? html`<aside>
              <sf-site-inspector .site=${this._site} .schema=${this._schema} .selected=${this._selected} .planes=${this._planes} .live=${this._live}
                .orientations=${this._orientations} .errors=${this._errors} ?plotEdit=${this._plotEdit} ?terrainEdit=${this._terrainEdit} .preview=${this._preview} ?several=${several && Boolean(this._saved)}
                .home=${this._home} .zones=${this._zones}
                @edit=${(event) => this._change(event.detail.mutate)}
                @slide=${(event) => this._slide(event.detail.mutate)}
                @slide-end=${() => this._slideEnd()}
                @select=${(event) => { this._selected = event.detail.id; }}
                @duplicate=${(event) => this._duplicate(event.detail.id)}
                @remove=${(event) => this._remove(event.detail.id)}
                @plot-edit=${(event) => { this._plotEdit = event.detail.on; this._placing = null; if (event.detail.on) { this._selected = null; this._terrainEdit = false; } }}
                @terrain-edit=${(event) => { this._terrainEdit = event.detail.on; this._placing = null; if (event.detail.on) { this._selected = null; this._plotEdit = false; } }}
                @preview=${(event) => { this._preview = event.detail.minutes; }}
                @json=${(event) => this._applyJson(event.detail)}
                @propose=${() => this._propose()}
                @delete-scene=${() => this._deleteScene()}></sf-site-inspector>
            </aside>`
          : nothing}
      </div>
    `;
  }

  _renderTabs() {
    const current = this._site?.id;
    // A proposal not saved yet is the one tab there is
    const scenes = this._scenes.length ? this._scenes : [{ id: current, name: this._site?.name }];
    return html`<div class="tabs" role="tablist" aria-label=${t("Grundstücke")}>
      ${scenes.map((scene, index) => html`<button role="tab" aria-selected=${scene.id === current} @click=${() => this._open(scene.id)}>
        ${(scene.id === current ? this._site?.name : scene.name) ?? t("Grundstück {number}", { number: index + 1 })}
        ${scene.id === current && this._dirty && this._saved ? html` <span class="dot" title=${t("nicht gespeichert")}></span>` : nothing}</button>`)}
      ${this._editing && scenes.length < SCENES_MAX
        ? html`<button class="add" ?disabled=${this._busy || this._errors.length > 0} title=${t("Weiteres Grundstück anlegen")} aria-label=${t("Weiteres Grundstück anlegen")}
            @click=${() => this._addScene()}>${icon("plus", 18)}</button>`
        : nothing}
    </div>`;
  }

  /** What can be placed, as tiles with symbols by group. */
  _renderPalette() {
    return html`<nav class="palette" aria-label=${t("Hinzufügen")}>
      ${PALETTE.map((group) => html`<h3>${group.label}</h3>
        <div class="tiles tone-${group.key}">
          ${group.items.map((item) => html`<button class="tile" aria-pressed=${this._placing?.key === item.key || this._variants?.key === item.key}
            title=${item.variants ? t("{name}: Vorlagen zeigen", { name: item.label }) : t("{name} platzieren", { name: item.label })} @click=${() => this._pick(item)}>
            ${icon(item.icon, 26)}<span>${item.label}</span></button>`)}
        </div>`)}
    </nav>`;
  }

  _renderVariants() {
    const item = this._variants;
    return html`<div class="variants" role="dialog" aria-label=${item.label}>
      <h3><span>${item.label}</span><button class="x" aria-label=${t("Schließen")} @click=${() => { this._variants = null; }}>${icon("close", 16)}</button></h3>
      ${item.variants.map((variant) => html`<button class="row" @click=${() => this._pick(variant)}>${icon(variant.icon, 24)}${variant.label}</button>`)}
    </div>`;
  }

  _renderHint() {
    if (this._placing) {
      return html`<div class="hint" role="status">${this._placing.repeat
        ? t("„{name}“: in die Szene klicken, auch mehrmals", { name: this._placing.label })
        : t("„{name}“: in die Szene klicken zum Platzieren", { name: this._placing.label })}
        <button @click=${() => { this._placing = null; }}>${t("Abbrechen (Esc)")}</button></div>`;
    }
    if (this._terrainEdit) {
      return html`<div class="hint" role="status">${t("Klicken setzt einen Höhenpunkt · ziehen verschiebt · Umschalt+Ziehen hebt und senkt · Doppelklick entfernt")}
        <button @click=${() => { this._terrainEdit = false; }}>${t("Fertig")}</button></div>`;
    }
    if (this._plotEdit) {
      return html`<div class="hint" role="status">${t("Ecken ziehen · Plus fügt eine Ecke ein · Doppelklick entfernt sie")}
        <button @click=${() => { this._plotEdit = false; }}>${t("Fertig")}</button></div>`;
    }
    return nothing;
  }

  /** The tools of the view, floating over the scene. */
  _renderViewBar() {
    const scene = () => this._scene;
    const tool = (symbol, label, action, pressed) => html`<button title=${label} aria-label=${label} aria-pressed=${pressed === undefined ? nothing : String(pressed)}
      @click=${action}>${icon(symbol)}</button>`;
    return html`<div class="viewbar" role="toolbar" aria-label=${t("Ansicht")}>
      ${tool("turnLeft", t("Ansicht nach links drehen"), () => { this._top = false; scene()?.turn(-1); })}
      ${tool("turnRight", t("Ansicht nach rechts drehen"), () => { this._top = false; scene()?.turn(1); })}
      ${tool("zoomIn", t("Vergrößern"), () => scene()?.zoom(1.25))}
      ${tool("zoomOut", t("Verkleinern"), () => scene()?.zoom(0.8))}
      ${tool("fit", t("Alles zeigen"), () => { this._top = false; scene()?.turn(0); })}
      <span class="sep"></span>
      ${tool(this._top ? "cube" : "plan", this._top ? t("Räumliche Ansicht") : t("Draufsicht (Plan)"), () => this._toggleTop(), this._top)}
      ${tool("leaders", this._leaders ? t("Linien zu den Infos ausblenden") : t("Linien zu den Infos einblenden"), () => this._toggleLeaders(), this._leaders)}
      ${this._editing ? tool("gridLines", t("Raster (25 cm); Alt beim Ziehen setzt frei"), () => { this._grid = !this._grid; }, this._grid) : nothing}
      ${tool("info", t("Bedienung"), () => { this._help = !this._help; }, this._help)}
    </div>`;
  }

  _renderHelp() {
    const view = [
      t("Leere Fläche ziehen verschiebt die Ansicht, die rechte Maustaste dreht und neigt sie, das Mausrad oder zwei Finger zoomen."),
    ];
    const editing = [
      t("Links ein Symbol wählen und in die Szene klicken: das Objekt steht dort."),
      t("Ein Objekt anklicken wählt es aus, ziehen verschiebt es. Die gelben Punkte an seinen Kanten ziehen die Größe, der weiße Punkt davor dreht es."),
      t("Pfeiltasten schieben um 25 cm (mit Umschalt um 1 m), Strg+D dupliziert, Entf löscht."),
      t("Strg+Z nimmt zurück, Strg+Y wiederholt. Alt beim Ziehen setzt frei statt im Raster, Esc bricht ab."),
    ];
    return html`<div class="help" role="dialog" aria-label=${t("Bedienung")}>
      <ul>${[...(this._editing ? editing : []), ...view].map((line) => html`<li>${line}</li>`)}</ul>
    </div>`;
  }
}

customElements.define("sunflow-site", SunflowSite);
