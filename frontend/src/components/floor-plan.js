import { LitElement, html, svg, css, keyed, nothing } from "../../vendor/lit-all.min.js";
import { PlanPictures, pictureIn } from "./plan-picture.js";
import { homography, matrix3d } from "../lib/site/homography.js";
import { icon } from "../lib/site/icons.js";
import { autoOpenings, floorBase, openingBottom, openingSize, storeys, wingOwner } from "../lib/site/openings.js";
import {
  INNER_WALL, OUTER_WALL, along, area, clearOutline, cornerPlace, divide, doorWall, facadeAt, heading, innerWalls, inside, isPlanned, join, labelPlace, middle, moveWall,
  nearest, planCorners, planOf, planOpenings, planOutline, reach, roomHue, wholeWall,
} from "../lib/site/rooms.js";
import { uiSheet } from "../lib/ui.js";
import { locale, t } from "../lib/i18n.js";

// Clear distances step by this (metres), with Alt finer; a wall catches at others in line within CATCH pixels
const STEP = 0.05;
const FINE = 0.01;
const CATCH = 10;
// How near a press must be to a wall, door or window, in pixels: with the mouse, with a finger
const GRIP = { mouse: 7, touch: 18 };
const SLOP = 5;
// Sideways way from which drawing turns into cutting off a corner
const CORNER = 24;
const DOOR = 0.9;
const NAMES = [t("Wohnzimmer"), t("Küche"), t("Bad"), t("WC"), t("Flur"), t("Schlafzimmer"), t("Kinderzimmer"), t("Arbeitszimmer"), t("Abstellraum"), t("Technik")];
const DOOR_TYPES = { door: t("Tür"), glass: t("Glastür"), open: t("Durchgang") };
const SIDES = { front: t("vorn"), back: t("hinten"), left: t("links"), right: t("rechts") };
const metres = (value, digits = 2) => value.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
const round = (value, step = FINE) => Math.round(Math.round(value / step) * step * 100) / 100;
const drawn = (ring) => `M${ring.map(([x, z]) => `${x.toFixed(3)} ${z.toFixed(3)}`).join("L")}Z`;
const minus = (a, b) => [a[0] - b[0], a[1] - b[1]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const left = ([x, z]) => [-z, x];

/** What a floor is called. */
export const floorName = (floor) => (floor === 0 ? t("Erdgeschoss") : t("{number}. Obergeschoss", { number: floor }));

/**
 * The floor plan of a building, filling the place it is put in: rooms made by dividing the floor with
 * walls. With the wall tool a click in a room puts a wall straight across it, from the wall nearest to
 * the pointer; dragging from a wall into the room cuts off a corner. Walls, doors and windows are
 * dragged with every tool. The panel beside it names rooms and takes exact measures.
 *
 * Events: "edit" {mutate(object)}, "floor" {floor}, "close", "undo", "redo", "inside" {floor} to look at it in 3D, "facade" {wing, side, index} to shape a window.
 */
class SunflowFloorPlan extends LitElement {
  static properties = {
    // Id of the property, the building and the floor of it shown
    site: {},
    object: { attribute: false },
    floor: { type: Number },
    // Compass direction the plot's back faces
    north: { type: Number },
    // Whether something can be taken back or done again
    steps: { attribute: false },
    _tool: { state: true },
    _chosen: { state: true },
    _ghost: { state: true },
    _draft: { state: true },
    _view: { state: true },
    _size: { state: true },
    // The corners of the house are being marked in the picture of the plan
    _fitting: { state: true },
    _over: { state: true },
  };

  static styles = [uiSheet, css`
    :host { display: grid; grid-template: auto minmax(0, 1fr) / minmax(0, 1fr) 290px; background: var(--sf-surface); color: var(--sf-text); font-size: 13px; border: 1px solid var(--sf-border); border-radius: 12px; overflow: hidden; container-type: inline-size; }
    header { grid-column: 1 / -1; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px; border-bottom: 1px solid var(--sf-border); }
    header .tabs { display: flex; gap: 4px; padding: 3px; border-radius: 10px; background: var(--sf-subtle); overflow-x: auto; }
    header .tabs button { border: 0; border-radius: 8px; background: none; color: var(--sf-muted); min-height: 32px; padding: 0 12px; font: inherit; font-weight: 500; white-space: nowrap; cursor: pointer; }
    header .tabs button[aria-selected="true"] { background: var(--sf-surface); color: var(--sf-primary-text); box-shadow: var(--sf-shadow-sm); font-weight: 600; }
    header .title { font-weight: 600; font-size: 14px; }
    header .grow { flex: 1; }
    header .done { display: inline-flex; align-items: center; gap: 6px; min-height: 36px; padding: 0 14px; }
    .picture { position: absolute; left: 0; top: 0; transform-origin: 0 0; max-width: none; pointer-events: none; -webkit-user-drag: none; }
    /* Over a picture of the plan everything lets it through */
    svg.plan.traced .room:not(.chosen) { fill-opacity: 0.35; }
    svg.plan.traced .outer { fill-opacity: 0.4; }
    svg.plan.traced .inner { stroke-opacity: 0.8; }
    svg.plan.traced .gap { fill-opacity: 0.6; }
    .drop { position: absolute; inset: 10px; display: grid; place-items: center; border: 2px dashed var(--sf-primary); border-radius: 12px; background: color-mix(in srgb, var(--sf-primary-bg) 85%, transparent); color: var(--sf-primary-text); font-weight: 600; pointer-events: none; }
    .section { display: flex; flex-direction: column; gap: 8px; padding-top: 10px; border-top: 1px solid var(--sf-border); }
    .section h4 { margin: 0; font-size: 13px; }
    .check { display: flex; gap: 8px; align-items: center; cursor: pointer; }
    .slide { display: flex; align-items: center; gap: 10px; font-size: 12px; color: var(--sf-muted); }
    .slide input { flex: 1; min-width: 0; }
    .board { position: relative; min-width: 0; min-height: 0; background: var(--sf-bg); overflow: hidden; }
    svg.plan { position: absolute; inset: 0; width: 100%; height: 100%; touch-action: none; user-select: none; -webkit-user-select: none; cursor: default; }
    svg.plan.wall, svg.plan.door, svg.plan.window { cursor: crosshair; }
    svg.plan.panning { cursor: grabbing; }
    svg.plan:focus { outline: none; }
    .room { stroke: none; }
    .room.chosen { stroke: var(--sf-primary); stroke-width: 3px; vector-effect: non-scaling-stroke; }
    .outer { fill: var(--sf-text); fill-rule: evenodd; }
    .inner { stroke: var(--sf-text); stroke-linecap: square; }
    .inner.warm { stroke: var(--sf-primary); }
    .below { stroke: var(--sf-muted); stroke-width: 1px; stroke-dasharray: 4 4; vector-effect: non-scaling-stroke; opacity: 0.7; }
    .gap { fill: var(--sf-surface); }
    .thin { fill: none; stroke: var(--sf-text); stroke-width: 1.3px; vector-effect: non-scaling-stroke; }
    .glass { stroke: #3d8bd0; stroke-width: 2px; }
    .auto .thin { opacity: 0.5; }
    .open { stroke-dasharray: 5 4; }
    .halo { fill: none; stroke: var(--sf-primary); stroke-width: 2.5px; vector-effect: non-scaling-stroke; }
    .ghost { stroke: var(--sf-primary); stroke-opacity: 0.75; fill: none; stroke-linejoin: miter; }
    .cut { fill: var(--sf-primary); fill-opacity: 0.14; }
    .line { stroke: var(--sf-primary); stroke-width: 1px; vector-effect: non-scaling-stroke; }
    text { font-family: inherit; text-anchor: middle; fill: var(--sf-text); pointer-events: none; }
    text.small { fill: var(--sf-muted); }
    .pill rect { fill: var(--sf-primary); }
    .pill text { fill: #ffffff; font-weight: 600; }
    .hint { position: absolute; left: 10px; right: 10px; top: 10px; width: fit-content; margin: 0 auto; box-sizing: border-box; padding: 6px 12px; border-radius: 999px; background: var(--sf-surface);
      border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-sm); font-size: 12px; text-align: center; pointer-events: none; }
    .tools { position: absolute; left: 50%; bottom: 12px; transform: translateX(-50%); display: flex; gap: 4px; padding: 5px; border-radius: 14px; background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-md); }
    .tools button { display: flex; flex-direction: column; align-items: center; gap: 2px; min-width: 62px; padding: 6px 6px 5px; border: 0; border-radius: 10px; background: none; color: var(--sf-text); font: inherit; font-size: 11px; cursor: pointer; }
    .tools button:hover { background: var(--sf-subtle); }
    .tools button[aria-pressed="true"] { background: var(--sf-primary-bg); color: var(--sf-primary-text); font-weight: 600; }
    .zoom { position: absolute; right: 10px; bottom: 12px; display: flex; flex-direction: column; gap: 4px; }
    .zoom button { width: 34px; height: 34px; padding: 0; display: grid; place-items: center; border-radius: 9px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); cursor: pointer; }
    aside { border-left: 1px solid var(--sf-border); padding: 12px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; min-height: 0; }
    aside h3 { margin: 0; font-size: 14px; display: flex; align-items: center; gap: 8px; }
    aside h3 span { flex: 1; }
    aside p { margin: 0; font-size: 12px; color: var(--sf-muted); }
    .x { border: 0; background: none; color: var(--sf-muted); padding: 2px; display: grid; cursor: pointer; }
    .list { display: flex; flex-direction: column; gap: 2px; margin: 0; padding: 0; list-style: none; }
    .list button { width: 100%; display: flex; align-items: center; gap: 8px; padding: 7px 8px; border: 0; border-radius: 8px; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
    .list button:hover { background: var(--sf-subtle); }
    .list .name { flex: 1; min-width: 0; }
    .list small { color: var(--sf-muted); display: block; }
    .list .dot { width: 12px; height: 12px; border-radius: 4px; flex: none; }
    .num { font-variant-numeric: tabular-nums; }
    .field { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--sf-muted); min-width: 0; }
    .field input { width: 100%; box-sizing: border-box; min-height: 34px; padding: 4px 8px; border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); font: inherit; font-size: 14px; }
    .field input:disabled { background: var(--sf-subtle); color: var(--sf-muted); }
    .pair { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
    .chips { display: flex; flex-wrap: wrap; gap: 5px; }
    .chips button { padding: 4px 10px; border-radius: 999px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); font: inherit; font-size: 12px; cursor: pointer; }
    .chips button:hover { background: var(--sf-subtle); }
    .chips button[aria-pressed="true"] { background: var(--sf-primary-bg); border-color: var(--sf-primary); color: var(--sf-primary-text); }
    .wide { display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 36px; width: 100%; }
    label.file { cursor: pointer; box-sizing: border-box; border-radius: var(--sf-radius-sm); }
    .danger { color: var(--sf-error-text); }
    /* The page's own ones are hidden only behind the plan on a phone */
    header .square { width: 36px; height: 36px; padding: 0; display: none; place-items: center; }
    :host([narrow]) header .square { display: grid; flex: none; }
    /* On a phone the plan takes the whole screen, what is chosen opens below it */
    :host([narrow]) { position: fixed !important; inset: 0 !important; z-index: 60 !important; border: 0; border-radius: 0; grid-template: auto minmax(0, 1fr) auto / minmax(0, 1fr); }
    :host([narrow]) aside { border-left: 0; border-top: 1px solid var(--sf-border); height: 34vh; box-sizing: border-box; }
    :host([narrow]) .tools { bottom: 8px; padding: 4px; }
    :host([narrow]) .tools button { min-width: 58px; }
    :host([narrow]) .zoom, :host([narrow]) header .title, :host([narrow]) header .done span { display: none; }
    :host([narrow]) header { flex-wrap: nowrap; }
    :host([narrow]) header .tabs { min-width: 0; }
    :host([narrow]) .hint { font-size: 11px; border-radius: 10px; top: 6px; left: 6px; right: 6px; padding: 5px 9px; }
    :host([narrow]) aside .chips { flex: none; flex-wrap: nowrap; overflow-x: auto; margin: 0 -12px; padding: 0 12px 2px; }
    :host([narrow]) aside .chips button { flex: none; }
  `];

  constructor() {
    super();
    this.floor = 0;
    this.north = 0;
    this._tool = null;
    this._chosen = null;
    this._ghost = null;
    this._draft = null;
    this._view = null;
    this._size = null;
    this._drag = null;
    this._fingers = new Map();
    this._fitting = false;
    this._over = false;
    this._pictures = new PlanPictures(this);
    this._keys = (event) => this._key(event);
    this._pasted = (event) => {
      const file = pictureIn(event.clipboardData);
      if (!file || this._fitting) return;
      event.preventDefault();
      this._underlay(file);
    };
  }

  connectedCallback() {
    super.connectedCallback();
    // Before the page's own keys: while the plan is open they are the plan's
    window.addEventListener("keydown", this._keys, true);
    window.addEventListener("paste", this._pasted);
    this._watch = new ResizeObserver(() => this._measure());
    this._watch.observe(this);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    window.removeEventListener("keydown", this._keys, true);
    window.removeEventListener("paste", this._pasted);
    this._watch.disconnect();
  }

  _measure() {
    this.toggleAttribute("narrow", this.clientWidth < 720);
    const board = this.renderRoot.querySelector(".board");
    if (board?.clientWidth) this._size = { width: board.clientWidth, height: board.clientHeight };
  }

  willUpdate(changed) {
    if (changed.has("floor") || (changed.has("object") && changed.get("object")?.id !== this.object?.id)) {
      this._chosen = null;
      this._ghost = null;
      this._view = null;
      // A floor without rooms starts with what makes them
      this._tool = isPlanned(this.object, this.floor) ? "pick" : "wall";
      this._fitting = false;
    }
    this._pictures.show(this.site, this.object.id, this.floor);
    if (changed.has("object") && !this._drag) this._draft = null;
    const object = this.object;
    this._outer = object.outer_wall ?? OUTER_WALL;
    this._inner = object.inner_wall ?? INNER_WALL;
    this._outline = planOutline(object, this.floor);
    this._plan = this._draft ?? planOf(object, this.floor);
    this._walls = innerWalls(this._plan, this._outline);
    this._openings = this._drag?.openings ?? planOpenings(object, this.floor);
    this._clear = this._plan.rooms.map((room) => this._faces(room));
    // What is chosen may be gone (taken back, or its wall removed)
    if (this._chosen?.type === "wall" && !this._chosenWall()) this._chosen = null;
    if (this._chosen?.type === "room" && !this._plan.rooms.some((room) => room.id === this._chosen.id)) this._chosen = null;
    if (this._chosen?.type === "door" && !this._plan.doors[this._chosen.index]) this._chosen = null;
    if (this._chosen?.type === "window" && !this._openings.some((entry) => this._isChosen(entry))) this._chosen = null;
  }

  firstUpdated() {
    this._measure();
  }

  _faces(room) {
    return clearOutline(room.points, this._outline, this._outer, this._inner);
  }

  _emit(name, detail) {
    this.dispatchEvent(new CustomEvent(name, { detail }));
  }

  _keep(plan) {
    const { floor } = this;
    // Shown at once, until the building comes back with it
    this._draft = plan;
    this._emit("edit", {
      mutate: (object) => {
        object.plans = [...(object.plans ?? []).filter((entry) => entry.floor !== floor), structuredClone(plan)].sort((a, b) => a.floor - b.floor);
      },
    });
  }

  _name(index) {
    return this._plan.rooms[index]?.name || t("Raum {number}", { number: index + 1 });
  }

  _floorLines() {
    return this.floor > 0 && isPlanned(this.object, this.floor - 1)
      ? innerWalls(planOf(this.object, this.floor - 1), planOutline(this.object, this.floor - 1)) : [];
  }

  // The picture of the building's plan under it

  async _underlay(file) {
    if (await this._pictures.put(file)) this._fitting = true;
  }

  /** How the picture lies on the board as it is shown; null while its corners are not marked, or those of a wing that is gone. */
  _pictureMatrix({ x, z, pixel }) {
    const { width, height, fit } = this._pictures.shown ?? {};
    const places = fit?.corners.map((key) => cornerPlace(this.object, this.floor, key, fit.inner));
    if (!places || places.some((place) => !place)) return null;
    return homography(fit.points.map(([u, v]) => [u * width, v * height]), places.map(([px, pz]) => [(px - x) / pixel, (pz - z) / pixel]));
  }

  _renderPicture() {
    const picture = this._pictures.shown;
    const matrix = picture && !this._pictures.hidden ? this._pictureMatrix(this._shown()) : null;
    return matrix ? html`<img class="picture" src=${picture.src} alt="" draggable="false"
      style="width: ${picture.width}px; height: ${picture.height}px; opacity: ${this._pictures.opacity}; transform: ${matrix3d(matrix)}" />` : nothing;
  }

  _renderFit() {
    const picture = this._pictures.shown;
    if (!this._fitting || !picture) return nothing;
    const words = { back: t("hinten"), front: t("vorn"), left: t("links"), right: t("rechts") };
    const corners = planCorners(this.object, this.floor).map(({ key, at, side }) => ({ key, at, name: side.map((word) => words[word]).join(" ") }));
    // Marked before for the same corners, here or on another floor of the same sheet: from there on
    const before = picture.fit ?? picture.start;
    const points = before && corners.every(({ key }) => before.corners.includes(key)) ? corners.map(({ key }) => before.points[before.corners.indexOf(key)]) : null;
    return html`<sf-plan-fit .src=${picture.src} .width=${picture.width} .height=${picture.height} .outline=${this._outline} .corners=${corners} .points=${points}
      ?busy=${this._pictures.working} @cancel=${() => { this._fitting = false; }}
      @fit=${async (event) => { if (await this._pictures.fit(event.detail)) this._fitting = false; }}></sf-plan-fit>`;
  }

  /** The picture in the panel: take one, or how the one there is looked at. */
  _renderPicturePanel() {
    const pictures = this._pictures;
    const picture = pictures.shown;
    const choose = (label, looks) => html`<label class="${looks} wide file" role="button" tabindex="0" @keydown=${(event) => { if (["Enter", " "].includes(event.key)) { event.preventDefault(); event.currentTarget.querySelector("input").click(); } }}>${icon("picture", 18)}${label}
      <input type="file" accept="image/*,application/pdf" hidden ?disabled=${pictures.working} @change=${(event) => { const [file] = event.target.files; event.target.value = ""; if (file) this._underlay(file); }} /></label>`;
    return html`<div class="section"><h4>${t("Bauplan als Vorlage")}</h4>
      ${pictures.error ? html`<p class="warn-text" role="alert">${pictures.error}</p>` : nothing}
      ${pictures.working ? html`<p role="status">${t("Einen Moment …")}</p>` : nothing}
      ${!picture
        ? html`<p>${t("Leg ein Foto deines Bauplans unter den Grundriss und zeichne die Wände einfach nach.")}</p>
            ${choose(t("Foto oder Bild wählen"), "secondary")}
            ${pictures.others.map((floor) => html`<button class="secondary wide" ?disabled=${pictures.working} @click=${async () => { if (await pictures.copy(floor)) this._fitting = true; }}>${icon("duplicate", 16)}${t("Bild von „{floor}“ nehmen", { floor: floorName(floor) })}</button>`)}`
        : html`<label class="check"><input type="checkbox" .checked=${!pictures.hidden} @change=${(event) => pictures.look({ hidden: !event.target.checked })} /> ${t("Bauplan zeigen")}</label>
            ${pictures.hidden ? nothing : html`<label class="slide">${t("Stärke")}<input type="range" min="0.15" max="1" step="0.05" .value=${String(pictures.opacity)} @input=${(event) => pictures.look({ opacity: Number(event.target.value) })} /></label>`}
            <button class="secondary wide" ?disabled=${pictures.working} @click=${() => { this._fitting = true; }}>${icon("fit", 16)}${this._pictureMatrix(this._shown()) ? t("Neu ausrichten") : t("Ausrichten")}</button>
            ${choose(t("Anderes Bild"), "secondary")}
            <button class="secondary wide danger" ?disabled=${pictures.working} @click=${() => pictures.remove()}>${icon("trash", 16)}${t("Bild entfernen")}</button>`}</div>`;
  }

  // The view: metres shown, and how many of them a pixel is

  _shown() {
    const size = this._size ?? { width: 800, height: 600 };
    if (this._view) return { ...this._view, width: size.width * this._view.pixel, height: size.height * this._view.pixel };
    const [xs, zs] = [this._outline.map(([x]) => x), this._outline.map(([, z]) => z)];
    const [w, h] = [Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs)];
    // Room for the hint above and the tools below
    const narrow = this.hasAttribute("narrow");
    const pixel = Math.max(w / Math.max(size.width - (narrow ? 24 : 70), 80), h / Math.max(size.height - (narrow ? 150 : 178), 80));
    return {
      pixel, width: size.width * pixel, height: size.height * pixel,
      x: (Math.max(...xs) + Math.min(...xs)) / 2 - (size.width * pixel) / 2, z: Math.min(...zs) - (narrow ? 56 : 66) * pixel,
    };
  }

  _at(event) {
    const box = this.renderRoot.querySelector("svg.plan").getBoundingClientRect();
    const { x, z, pixel } = this._shown();
    return [x + (event.clientX - box.left) * pixel, z + (event.clientY - box.top) * pixel];
  }

  _zoom(factor, at = null) {
    const { x, z, pixel, width, height } = this._shown();
    const [cx, cz] = at ?? [x + width / 2, z + height / 2];
    const next = Math.min(Math.max(pixel / factor, 0.002), 0.2);
    this._view = { pixel: next, x: cx - ((cx - x) * next) / pixel, z: cz - ((cz - z) * next) / pixel };
  }

  // What lies under a place

  _hit(p, grip) {
    const { pixel } = this._shown();
    const near = grip * pixel;
    const door = this._plan.doors.findIndex((entry) => {
      const wall = doorWall(this._walls, entry);
      if (!wall) return false;
      const off = minus(p, entry.at);
      const way = heading(wall.a, wall.b);
      return Math.abs(dot(off, way)) <= entry.width / 2 && Math.abs(dot(off, left(way))) <= this._inner / 2 + near;
    });
    if (door >= 0) return { type: "door", index: door };
    const opening = this._openings.find(({ a, b }) => {
      const way = heading(a, b);
      const deep = this._deep({ a, b });
      const [on, into] = [dot(minus(p, a), way), dot(minus(p, a), deep)];
      return on >= -near / 2 && on <= dot(minus(b, a), way) + near / 2 && into >= -near && into <= this._outer + near / 2;
    });
    if (opening) return { type: "window", opening };
    let best = null;
    for (const wall of this._walls) {
      const { away } = nearest(p, wall.a, wall.b);
      if (away <= this._inner / 2 + near && (!best || away < best.away)) best = { away, wall };
    }
    if (best) return { type: "wall", wall: best.wall };
    const room = this._plan.rooms.findIndex((entry) => inside(entry.points, p));
    return room >= 0 ? { type: "room", index: room } : null;
  }

  /** The direction into the building from an opening's outside. */
  _deep({ a, b }) {
    const way = heading(a, b);
    const into = left(way);
    return inside(this._outline, along(middle(a, b), into, 0.1)) ? into : [-into[0], -into[1]];
  }

  _isChosen(entry) {
    const { wing, index, side, offset } = this._chosen ?? {};
    return entry.wing === wing && entry.side === side && (index === null ? entry.index === null && entry.opening.offset === offset : entry.index === index);
  }

  _chosenWall() {
    const { at } = this._chosen;
    return this._walls.find(({ a, b }) => nearest(at, a, b).away < 0.02) ?? null;
  }

  _choose(hit) {
    this._chosen = !hit ? null
      : hit.type === "room" ? { type: "room", id: this._plan.rooms[hit.index].id }
      : hit.type === "wall" ? { type: "wall", at: middle(hit.wall.a, hit.wall.b) }
      : hit.type === "door" ? { type: "door", index: hit.index }
      : { type: "window", wing: hit.opening.wing, index: hit.opening.index, side: hit.opening.side, offset: hit.opening.opening.offset };
  }

  // Putting walls, doors and windows

  /** A way along a direction, caught by corners in line with it, else in steps of the clear distance to the wall behind. */
  _caught(from, direction, way, behind, points, fine) {
    if (!fine) {
      const near = CATCH * this._shown().pixel;
      let best = null;
      for (const corner of points) {
        const at = dot(minus(corner, from), direction);
        if (Math.abs(at - way) <= near && (!best || Math.abs(at - way) < Math.abs(best.at - way))) best = { at, corner };
      }
      if (best) return { way: best.at, corner: best.corner };
    }
    const step = fine ? FINE : STEP;
    const clear = behind + way - this._inner / 2;
    return { way: Math.round(clear / step) * step + this._inner / 2 - behind, corner: null };
  }

  /** The wall a pointer would put into a room: straight across, or round a corner once dragged sideways. */
  _wallGhost(p, from, fine) {
    const plan = this._plan;
    const index = plan.rooms.findIndex((room) => inside(room.points, from ?? p));
    if (index < 0) return null;
    const ring = plan.rooms[index].points;
    const clear = this._clear[index];
    const { pixel } = this._shown();
    const start = from ?? p;
    const sides = ring.map((a, at) => ({ a, b: ring[(at + 1) % ring.length] })).map((side) => ({ ...side, ...nearest(start, side.a, side.b) }));
    const side = sides.reduce((best, entry) => (entry.away < best.away ? entry : best));
    const [u, n] = [heading(side.a, side.b), left(heading(side.a, side.b))];
    // From inside the wall's face on
    const base = along(side.place, n, Math.max(side.away, this._outer + 0.02));
    const room = reach(clear, base, u);
    if (!room) return null;
    const others = [...plan.rooms.flatMap((entry) => entry.points), ...this._floorLines().flatMap(({ a, b }) => [a, b])];
    const inRoom = (q) => { const at = dot(minus(q, base), u); return at > -room[0] + 0.3 && at < room[1] - 0.3; };
    const over = from ? dot(minus(p, base), u) : 0;
    const cutting = Math.abs(over) > CORNER * pixel;
    // Round measures for the part cut off, else for the narrower one
    const ahead = cutting ? over > 0 : room[1] < room[0];
    const caught = this._caught(base, ahead ? [-u[0], -u[1]] : u, 0, room[ahead ? 1 : 0], others.filter(inRoom), fine);
    const foot = along(base, u, ahead ? -caught.way : caught.way);
    const across = reach(ring, foot, n);
    if (!across) return null;
    const a = along(foot, n, -across[0]);
    const lines = caught.corner ? [[caught.corner, foot]] : [];
    let path = [a, along(foot, n, across[1])];
    const [sideways, deep] = [dot(minus(p, a), u), dot(minus(p, a), n)];
    if (cutting && deep > 0.3 && deep < across[0] + across[1] - 0.3) {
      const into = reach(clear, foot, n);
      const depth = this._caught(foot, n, deep - across[0], into?.[0] ?? across[0], others.filter((q) => dot(minus(q, a), n) > 0.3), fine);
      const corner = along(foot, n, depth.way);
      const way = [u[0] * Math.sign(sideways), u[1] * Math.sign(sideways)];
      const end = reach(ring, corner, way);
      if (end) path = [a, corner, along(corner, way, end[1])];
      if (depth.corner) lines.push([depth.corner, corner]);
    }
    const next = divide(plan, index, path);
    if (!next) return null;
    return { type: "wall", path, lines, plan: next, parts: [next.rooms[index], next.rooms.at(-1)] };
  }

  _doorGhost(p, width = DOOR) {
    let best = null;
    for (const wall of this._walls) {
      const found = nearest(p, wall.a, wall.b);
      if (wall.rooms[1] !== null && (!best || found.away < best.away)) best = { ...found, wall };
    }
    if (!best || best.away > Math.max(0.7, 30 * this._shown().pixel)) return null;
    return this._doorIn(best.wall, best.place, width);
  }

  /** A door at a place in a wall, kept clear of its ends and caught by its middle. */
  _doorIn(wall, place, width, fine = false) {
    const way = heading(wall.a, wall.b);
    const long = dot(minus(wall.b, wall.a), way);
    const fits = Math.min(width, long - this._inner - 0.06);
    if (fits < 0.5) return null;
    const edge = fits / 2 + this._inner / 2 + 0.03;
    const at = dot(minus(place, wall.a), way);
    const caught = !fine && Math.abs(at - long / 2) < CATCH * this._shown().pixel ? long / 2 : round(at - edge, fine ? FINE : STEP) + edge;
    const spot = along(wall.a, way, Math.min(Math.max(caught, edge), long - edge));
    return { type: "door", at: [round(spot[0]), round(spot[1])], width: round(fits), wall };
  }

  _windowGhost(p) {
    const found = facadeAt(this.object, this.floor, p);
    if (!found || found.away > Math.max(0.9, 34 * this._shown().pixel)) return null;
    const width = openingSize({ type: "window" }).width;
    const edge = found.length / 2 - width / 2 - this._outer;
    const offset = Math.min(Math.max(round(found.offset, STEP), -edge), edge);
    const way = heading(found.a, found.b);
    const centre = along(found.a, way, found.length / 2 + offset);
    return { type: "window", wing: found.wing, side: found.side, offset: round(offset), a: along(centre, way, -width / 2), b: along(centre, way, width / 2) };
  }

  _aim(p, from = null, fine = false) {
    this._ghost = this._tool === "wall" ? this._wallGhost(p, from, fine) : this._tool === "door" ? this._doorGhost(p) : this._tool === "window" ? this._windowGhost(p) : null;
  }

  _put() {
    const ghost = this._ghost;
    this._ghost = null;
    if (!ghost) return;
    if (ghost.type === "wall") {
      this._keep(ghost.plan);
      // The new part to name first; the tool stays for the next wall
      this._chosen = { type: "room", id: ghost.plan.rooms.at(-1).id };
    } else if (ghost.type === "door") {
      const plan = this._plan;
      this._keep({ ...plan, doors: [...plan.doors, { at: ghost.at, type: "door", width: ghost.width, height: 2.05, swing: 0 }] });
      this._chosen = { type: "door", index: plan.doors.length };
    } else {
      const { wing, side, offset } = ghost;
      const list = this._adopted(wing, side);
      const { floor } = this;
      this._windows(wing, side, (openings) => { openings.push({ facade: side, type: "window", floor, offset }); });
      this._chosen = { type: "window", wing, side, index: list.length, offset };
    }
  }

  _owner(wing) {
    return wing === null ? this.object : wingOwner(this.object, this.object.wings[wing]);
  }

  /** The openings of a building's part with those Sunflow spread over a facade, which become the user's own with the first change there. */
  _adopted(wing, side) {
    const owner = this._owner(wing);
    return [...(owner.openings ?? []), ...autoOpenings(owner, side, wing !== null)];
  }

  _windows(wing, side, change) {
    const list = this._adopted(wing, side);
    this._emit("edit", {
      mutate: (object) => {
        const target = wing === null ? object : object.wings[wing];
        target.openings = structuredClone(list);
        change(target.openings);
        const left = target.openings.some((entry) => (entry.facade ?? "front") === side);
        target.blank = left ? (target.blank ?? []).filter((entry) => entry !== side) : [...new Set([...(target.blank ?? []), side])];
      },
    });
  }

  /** The place of a window among its facade's own ones, also of one Sunflow spread. */
  _ownIndex({ wing, side, index, opening }) {
    if (index !== null) return index;
    return this._adopted(wing, side).findIndex((entry, at) => at >= (this._owner(wing).openings ?? []).length && entry.offset === opening.offset && (entry.floor ?? 0) === this.floor && entry.type === opening.type);
  }

  _changeWindow(entry, values) {
    const index = this._ownIndex(entry);
    this._windows(entry.wing, entry.side, (openings) => Object.assign(openings[index], values));
    this._chosen = { type: "window", wing: entry.wing, side: entry.side, index, offset: values.offset ?? entry.opening.offset };
  }

  // Moving a wall

  /** The clear distance from a wall to the next one on each side, at a place on it: left of its direction and right. */
  _gaps(wall, at = middle(wall.a, wall.b), plan = this._plan) {
    const n = left(heading(wall.a, wall.b));
    return [1, -1].map((sign) => {
      const way = [n[0] * sign, n[1] * sign];
      const p = along(at, way, this._inner / 2 + 0.01);
      const index = plan.rooms.findIndex((room) => inside(room.points, p));
      const found = index < 0 ? null : reach(this._faces(plan.rooms[index]), p, way);
      return found ? { index, clear: found[1] + 0.01 } : null;
    });
  }

  _moveWall(drag, p, fine) {
    const { wall, plan, gaps, from } = drag;
    const n = left(heading(wall.a, wall.b));
    const way = dot(minus(p, from), n);
    const line = wholeWall(innerWalls(plan, this._outline), wall);
    const others = [...plan.rooms.flatMap((room) => room.points), ...this._floorLines().flatMap(({ a, b }) => [a, b])]
      .filter((q) => Math.abs(dot(minus(q, line.a), n)) > 0.02);
    // Round measures on the narrower side
    const side = gaps[0] && (!gaps[1] || gaps[0].clear < gaps[1].clear) ? 0 : 1;
    let caught = { way: round(way, fine ? FINE : STEP), corner: null };
    if (gaps[side]) {
      caught = this._caught(wall.a, side ? n : [-n[0], -n[1]], side ? way : -way, gaps[side].clear + this._inner / 2, others, fine);
      if (!side) caught.way = -caught.way;
    }
    const next = moveWall(plan, this._outline, wall, caught.way);
    if (!next) return;
    this._draft = next;
    const at = along(from, n, caught.way);
    // A line to what caught it
    drag.lines = caught.corner ? [[caught.corner, along(caught.corner, heading(wall.a, wall.b), dot(minus(at, caught.corner), heading(wall.a, wall.b)))]] : [];
    drag.at = at;
    this._chosen = { type: "wall", at: along(middle(wall.a, wall.b), n, caught.way) };
  }

  /** A wall set to an exact clear distance on one of its sides. */
  _setGap(wall, side, clear) {
    const gap = this._gaps(wall)[side];
    if (!gap || !Number.isFinite(clear)) return;
    const by = side === 0 ? gap.clear - clear : clear - gap.clear;
    const next = moveWall(this._plan, this._outline, wall, by);
    // Not possible: the field shows the old value again
    if (!next) this.requestUpdate();
    else {
      this._chosen = { type: "wall", at: along(middle(wall.a, wall.b), left(heading(wall.a, wall.b)), by) };
      this._keep(next);
    }
  }

  /** A room's clear size across (0) or deep (1) through its middle, and the wall that can change it. */
  _span(index, axis) {
    const clear = this._clear[index];
    const at = labelPlace(clear);
    const way = axis ? [0, 1] : [1, 0];
    const found = reach(clear, at, way);
    if (!found) return null;
    for (const sign of [1, -1]) {
      const edge = along(at, way, sign * (found[sign > 0 ? 1 : 0] + this._inner / 2));
      const wall = this._walls.find(({ a, b }) => nearest(edge, a, b).away < 0.02 && Math.abs(dot(heading(a, b), way)) < 0.02);
      if (wall) return { clear: found[0] + found[1], wall, side: dot(left(heading(wall.a, wall.b)), way) * sign < 0 ? 0 : 1, at: edge };
    }
    return { clear: found[0] + found[1], wall: null };
  }

  _remove() {
    const chosen = this._chosen;
    if (chosen?.type === "wall") {
      const [one, other] = this._chosenWall().rooms;
      const next = other === null ? null : join(this._plan, one, other, this._outline);
      if (!next) return;
      this._chosen = null;
      this._keep(next);
    } else if (chosen?.type === "door") {
      const plan = this._plan;
      this._chosen = null;
      this._keep({ ...plan, doors: plan.doors.filter((_, index) => index !== chosen.index) });
    } else if (chosen?.type === "window") {
      const entry = this._openings.find((opening) => this._isChosen(opening));
      const index = this._ownIndex(entry);
      this._chosen = null;
      this._windows(entry.wing, entry.side, (openings) => openings.splice(index, 1));
    }
  }

  // Pointer and keys

  _down(event) {
    this.renderRoot.querySelector("svg.plan").focus({ preventScroll: true });
    if (event.button > 1) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    this._fingers.set(event.pointerId, [event.clientX, event.clientY]);
    if (this._fingers.size > 1) {
      // A second finger: what the first began is dropped, both move the view
      this._cancel();
      this._pinch = null;
      return;
    }
    const p = this._at(event);
    const hit = event.button === 1 ? null : this._hit(p, GRIP[event.pointerType] ?? GRIP.touch);
    const base = { from: p, screen: [event.clientX, event.clientY], moved: false };
    if (hit?.type === "door") this._drag = { ...base, type: "door", index: hit.index, plan: this._plan };
    else if (hit?.type === "window") this._drag = { ...base, type: "window", entry: hit.opening };
    else if (hit?.type === "wall" && this._tool !== "door") this._drag = { ...base, type: "wall", wall: hit.wall, plan: this._plan, gaps: this._gaps(hit.wall, nearest(p, hit.wall.a, hit.wall.b).place) };
    else if (hit && this._tool !== "pick" && event.button === 0) {
      this._drag = { ...base, type: "put" };
      this._aim(p, null, event.altKey);
    } else if (this._tool === "window" && event.button === 0 && this._windowGhost(p)) {
      this._drag = { ...base, type: "put" };
      this._aim(p);
    } else this._drag = { ...base, type: "pan", view: this._shown() };
    if (["door", "window", "wall"].includes(this._drag.type)) {
      this._ghost = null;
      this._choose(hit);
    } else if (this._drag.type === "pan") this._drag.hit = hit;
  }

  _move(event) {
    if (this._fingers.has(event.pointerId)) this._fingers.set(event.pointerId, [event.clientX, event.clientY]);
    if (this._fingers.size > 1) {
      this._pinching();
      return;
    }
    const p = this._at(event);
    const drag = this._drag;
    if (!drag) {
      if (event.pointerType !== "touch") {
        const hit = this._hit(p, GRIP.mouse);
        this._over = hit?.type;
        // Over something to take hold of, that is what a press does
        if (hit && hit.type !== "room" && !(hit.type === "wall" && this._tool === "door")) this._ghost = null;
        else this._aim(p, null, event.altKey);
        const cursor = !hit || hit.type === "room" ? "" : hit.type === "wall" && this._tool !== "door"
          ? (Math.abs(heading(hit.wall.a, hit.wall.b)[0]) > 0.7 ? "ns-resize" : "ew-resize") : this._tool === "door" && hit.type === "wall" ? "" : "grab";
        event.currentTarget.style.cursor = cursor;
      }
      return;
    }
    if (!drag.moved && Math.hypot(event.clientX - drag.screen[0], event.clientY - drag.screen[1]) < SLOP) return;
    drag.moved = true;
    if (drag.type === "pan") {
      const { pixel, x, z } = drag.view;
      this._view = { pixel, x: x - (event.clientX - drag.screen[0]) * pixel, z: z - (event.clientY - drag.screen[1]) * pixel };
    } else if (drag.type === "put") this._aim(p, this._tool === "wall" ? drag.from : null, event.altKey);
    else if (drag.type === "wall") this._moveWall(drag, p, event.altKey);
    else if (drag.type === "door") {
      const door = drag.plan.doors[drag.index];
      const walls = this._walls.filter((wall) => wall.rooms[1] !== null).map((wall) => ({ wall, ...nearest(p, wall.a, wall.b) }));
      const found = walls.length ? walls.reduce((best, entry) => (entry.away < best.away ? entry : best)) : null;
      const next = found && this._doorIn(found.wall, found.place, door.width, event.altKey);
      if (next) this._draft = { ...drag.plan, doors: drag.plan.doors.map((entry, index) => (index === drag.index ? { ...door, at: next.at, width: next.width } : entry)) };
    } else if (drag.type === "window") {
      const { entry } = drag;
      const way = heading(entry.a, entry.b);
      const width = dot(minus(entry.b, entry.a), way);
      const half = (entry.side === "left" || entry.side === "right" ? this._owner(entry.wing).depth : this._owner(entry.wing).width) / 2 - width / 2;
      const offset = Math.min(Math.max(round((entry.opening.offset ?? 0) + dot(minus(p, drag.from), way), event.altKey ? FINE : STEP), -half), half);
      const by = offset - (entry.opening.offset ?? 0);
      drag.offset = round(offset);
      drag.openings = planOpenings(this.object, this.floor).map((other) => (this._isChosen(other) ? { ...other, a: along(other.a, way, by), b: along(other.b, way, by) } : other));
      this.requestUpdate();
    }
  }

  _up(event) {
    this._fingers.delete(event.pointerId);
    this._pinch = null;
    const drag = this._drag;
    if (!drag) return;
    const draft = this._draft;
    if (event.type !== "pointerup") {
      this._cancel();
      return;
    }
    this._drag = null;
    if (drag.type === "put") this._put();
    else if (drag.type === "pan") {
      if (!drag.moved) this._choose(drag.hit);
    } else if (drag.type === "window") {
      if (drag.moved && drag.offset !== undefined) this._changeWindow(drag.entry, { offset: drag.offset });
    } else if (drag.moved && draft) this._keep(draft);
    this.requestUpdate();
  }

  _pinching() {
    const [a, b] = [...this._fingers.values()];
    const now = { long: Math.hypot(a[0] - b[0], a[1] - b[1]), at: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] };
    if (this._pinch) {
      const { x, z, pixel } = this._shown();
      this._view = { pixel, x: x - (now.at[0] - this._pinch.at[0]) * pixel, z: z - (now.at[1] - this._pinch.at[1]) * pixel };
      this._zoom(now.long / this._pinch.long, this._at({ clientX: now.at[0], clientY: now.at[1] }));
    }
    this._pinch = now;
  }

  _cancel() {
    this._drag = null;
    this._draft = null;
    this._ghost = null;
  }

  _key(event) {
    const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(event.composedPath()[0]?.tagName);
    const command = event.ctrlKey || event.metaKey;
    // Taking back and saving stay the page's
    if (command) return;
    if (this._fitting) {
      if (event.key !== "Escape") return;
      this._fitting = false;
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (event.key === "Escape") {
      if (this._drag) this._cancel();
      else if (this._chosen) this._chosen = null;
      else if (this._tool !== "pick") {
        this._tool = "pick";
        this._ghost = null;
      } else this._emit("close");
    } else if (typing) {
      event.stopPropagation();
      return;
    } else if ((event.key === "Delete" || event.key === "Backspace") && this._chosen) this._remove();
    else if (event.key.startsWith("Arrow") && this._chosen) this._nudge(event.key, event.altKey ? FINE : STEP);
    else return;
    event.preventDefault();
    event.stopPropagation();
  }

  _nudge(key, step) {
    const way = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[key];
    if (!way) return;
    if (this._chosen.type === "wall") {
      const wall = this._chosenWall();
      const by = dot(way, left(heading(wall.a, wall.b)));
      const next = Math.abs(by) > 0.001 ? moveWall(this._plan, this._outline, wall, by) : null;
      if (!next) return;
      this._chosen = { type: "wall", at: along(this._chosen.at, left(heading(wall.a, wall.b)), by) };
      this._keep(next);
    } else if (this._chosen.type === "door") {
      const plan = this._plan;
      const door = plan.doors[this._chosen.index];
      const next = this._doorIn(doorWall(this._walls, door), along(door.at, way, 1), door.width, true);
      if (next) this._keep({ ...plan, doors: plan.doors.map((entry) => (entry === door ? { ...door, at: next.at } : entry)) });
    } else if (this._chosen.type === "window") {
      const entry = this._openings.find((opening) => this._isChosen(opening));
      const by = dot(way, heading(entry.a, entry.b));
      if (Math.abs(by) > 0.001) this._changeWindow(entry, { offset: round((entry.opening.offset ?? 0) + by) });
    }
  }

  // Drawing

  _pill([x, z], words, pixel) {
    const [w, h] = [(words.length * 6.6 + 14) * pixel, 20 * pixel];
    return svg`<g class="pill"><rect x=${x - w / 2} y=${z - h / 2} width=${w} height=${h} rx=${h / 2}></rect><text x=${x} y=${z + 4.2 * pixel} font-size=${12 * pixel}>${words}</text></g>`;
  }

  _drawOpening(entry, pixel) {
    const { a, b, opening, index } = entry;
    const into = this._deep(entry);
    const [c, d] = [along(b, into, this._outer), along(a, into, this._outer)];
    const chosen = this._chosen?.type === "window" && this._isChosen(entry);
    const door = opening.type === "door" || opening.type === "garage_door";
    const [g0, g1] = [along(a, into, this._outer / 2), along(b, into, this._outer / 2)];
    const width = dot(minus(b, a), heading(a, b));
    const leaf = along(d, into, width);
    return svg`<g class=${index === null ? "auto" : ""}>
      <path class="gap" d=${drawn([a, b, c, d])}></path>
      <path class="thin" d=${drawn([a, b, c, d])}></path>
      ${door
        ? opening.type === "door" ? svg`<path class="thin" d="M${d.join(" ")}L${leaf.join(" ")}A${width} ${width} 0 0 ${this._sweep(d, leaf, c)} ${c.join(" ")}"></path>` : svg`<path class="thin open" d="M${g0.join(" ")}L${g1.join(" ")}"></path>`
        : svg`<path class="thin glass" d="M${g0.join(" ")}L${g1.join(" ")}"></path>`}
      ${chosen ? svg`<path class="halo" d=${drawn([a, b, c, d])}></path>` : nothing}</g>`;
  }

  /** Which way round an arc goes from one place to another about a hinge. */
  _sweep(hinge, from, to) {
    const [p, q] = [minus(from, hinge), minus(to, hinge)];
    return p[0] * q[1] - p[1] * q[0] > 0 ? 1 : 0;
  }

  _drawDoor(door, chosen, ghost = false) {
    const wall = door.wall ?? doorWall(this._walls, door);
    if (!wall) return nothing;
    const way = heading(wall.a, wall.b);
    const n = left(way);
    const half = this._inner / 2 + 0.005;
    const [p, q] = [along(door.at, way, -door.width / 2), along(door.at, way, door.width / 2)];
    const box = [along(p, n, half), along(q, n, half), along(q, n, -half), along(p, n, -half)];
    const swing = door.swing ?? 0;
    const [hinge, latch] = swing % 2 ? [q, p] : [p, q];
    const side = swing < 2 ? 1 : -1;
    const [foot, end] = [along(hinge, n, side * half), along(latch, n, side * half)];
    const leaf = along(foot, n, side * door.width);
    return svg`<g class=${ghost ? "warm" : ""}>
      <path class="gap" d=${drawn(box)}></path>
      ${door.type === "open"
        ? svg`<path class="thin open" d="M${box[0].join(" ")}L${box[1].join(" ")}M${box[3].join(" ")}L${box[2].join(" ")}"></path>`
        : svg`<path class="thin ${door.type === "glass" ? "glass" : ""}" d="M${foot.join(" ")}L${leaf.join(" ")}"></path>
            <path class="thin" d="M${leaf.join(" ")}A${door.width} ${door.width} 0 0 ${this._sweep(foot, leaf, end)} ${end.join(" ")}"></path>`}
      ${chosen || ghost ? svg`<path class="halo" d=${drawn(box)}></path>` : nothing}</g>`;
  }

  _drawLabel(room, index, pixel) {
    const clear = this._clear[index];
    const at = labelPlace(clear);
    const wide = reach(clear, at, [1, 0]);
    const room_ = Math.min((wide?.[0] ?? 1), (wide?.[1] ?? 1)) * 2;
    const name = this._name(index);
    // Smaller in a narrow room, and gone where it could not be read
    const size = Math.min(14, (room_ / pixel / Math.max(name.length, 6)) * 1.5);
    if (size < 7) return nothing;
    return svg`<text x=${at[0]} y=${at[1]} font-size=${size * pixel} font-weight="600" opacity=${room.name ? 1 : 0.6}>${name}</text>
      <text class="small" x=${at[0]} y=${at[1] + size * 1.25 * pixel} font-size=${size * 0.85 * pixel}>${metres(area(clear), 1)} m²</text>`;
  }

  /** The clear distances from the chosen wall to both sides, while it is dragged where it is held. */
  _drawGaps(pixel) {
    if (this._chosen?.type !== "wall") return nothing;
    const wall = this._chosenWall();
    const at = this._drag?.at ? nearest(this._drag.at, wall.a, wall.b).place : middle(wall.a, wall.b);
    const n = left(heading(wall.a, wall.b));
    return this._gaps(wall, at).map((gap, side) => {
      if (!gap) return nothing;
      const way = side ? [-n[0], -n[1]] : n;
      const [from, to] = [along(at, way, this._inner / 2), along(at, way, this._inner / 2 + gap.clear)];
      return svg`<line class="line" x1=${from[0]} y1=${from[1]} x2=${to[0]} y2=${to[1]}></line>${this._pill(middle(from, to), `${metres(gap.clear)} m`, pixel)}`;
    });
  }

  _drawGhost(pixel) {
    const ghost = this._ghost;
    if (!ghost) return nothing;
    if (ghost.type === "door") return this._drawDoor({ ...ghost, type: "door", swing: 0 }, false, true);
    if (ghost.type === "window") return this._drawOpening({ ...ghost, opening: { type: "window" }, index: 0 }, pixel);
    const small = ghost.parts[1];
    return svg`<path class="cut" d=${drawn(small.points)}></path>
      ${ghost.lines.map(([a, b]) => svg`<line class="line" stroke-dasharray="4 4" x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`)}
      <path class="ghost" clip-path="url(#outside)" stroke-width=${this._inner} d="M${ghost.path.map((p) => p.join(" ")).join("L")}"></path>
      ${ghost.parts.map((room) => {
        const clear = this._faces(room);
        const at = labelPlace(clear);
        const [w, d] = [reach(clear, at, [1, 0]), reach(clear, at, [0, 1])];
        return w && d ? this._pill(at, `${metres(w[0] + w[1])} × ${metres(d[0] + d[1])}`, pixel) : nothing;
      })}`;
  }

  _renderDrawing() {
    const { x, z, width, height, pixel } = this._shown();
    const plan = this._plan;
    const chosenRoom = this._chosen?.type === "room" ? this._chosen.id : null;
    const line = this._chosen?.type === "wall" ? wholeWall(this._walls, this._chosenWall()) : null;
    const zs = this._outline.map(([, at]) => at);
    const xs = this._outline.map(([at]) => at);
    const traced = this._pictures.shown && !this._pictures.hidden && this._pictures.shown.fit;
    return html`<svg class="plan ${this._tool} ${traced ? "traced" : ""} ${this._drag?.type === "pan" && this._drag.moved ? "panning" : ""}" viewBox="${x} ${z} ${width} ${height}" tabindex="0" role="group"
        aria-label=${t("Grundriss: {floor}", { floor: floorName(this.floor) })}
        @pointerdown=${this._down} @pointermove=${this._move} @pointerup=${this._up} @pointercancel=${this._up}
        @pointerleave=${() => { if (!this._drag) this._ghost = null; }}
        @wheel=${(event) => { event.preventDefault(); this._zoom(Math.exp(-event.deltaY * 0.0012), this._at(event)); }}>
      ${plan.rooms.map((room) => svg`<path class="room" fill="color-mix(in srgb, ${roomHue(room)} ${room.id === chosenRoom ? 34 : 17}%, var(--sf-surface))" d=${drawn(room.points)}></path>`)}
      ${this._floorLines().map(({ a, b }) => svg`<line class="below" x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`)}
      <clipPath id="outside"><path d=${drawn(this._outline)}></path></clipPath>
      <g clip-path="url(#outside)">${this._walls.map((wall) => svg`<line class="inner ${line?.pieces.includes(wall) ? "warm" : ""}" stroke-width=${this._inner} x1=${wall.a[0]} y1=${wall.a[1]} x2=${wall.b[0]} y2=${wall.b[1]}></line>`)}</g>
      <path class="outer" d="${drawn(this._outline)}${drawn(clearOutline(this._outline, this._outline, this._outer, this._inner))}"></path>
      ${this._openings.map((entry) => this._drawOpening(entry, pixel))}
      ${plan.doors.map((door, index) => this._drawDoor(door, this._chosen?.type === "door" && this._chosen.index === index))}
      ${chosenRoom ? svg`<path class="room chosen" fill="none" d=${drawn(this._clear[plan.rooms.findIndex((room) => room.id === chosenRoom)])}></path>` : nothing}
      ${this._ghost?.type === "wall" ? nothing : plan.rooms.map((room, index) => this._drawLabel(room, index, pixel))}
      ${(this._drag?.lines ?? []).map(([a, b]) => svg`<line class="line" stroke-dasharray="4 4" x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`)}
      ${this._drawGaps(pixel)}
      ${this._drawGhost(pixel)}
      <text class="small" x=${(Math.min(...xs) + Math.max(...xs)) / 2} y=${Math.max(...zs) + 20 * pixel} font-size=${12 * pixel}>${t("vorn")}</text>
      <g transform="translate(${x + 30 * pixel} ${z + height - 34 * pixel}) scale(${pixel}) rotate(${-((this.north ?? 0) + (this.object.rotation ?? 0))})">
        <path d="M0 -16L6 8L0 4L-6 8Z" fill="var(--sf-muted)"></path><text class="small" y="-19" font-size="11">N</text></g>
    </svg>`;
  }

  _hint() {
    if (this._drag?.type === "wall") return this._drag.moved ? t("Alt: auf den Zentimeter genau") : null;
    if (this._tool === "wall") return t("In einen Raum klicken: eine Wand teilt ihn. Von einer Wand in den Raum ziehen: eine Ecke abteilen.");
    if (this._tool === "door") return this._walls.length ? t("Auf eine Wand klicken, dort kommt eine Tür hin.") : t("Türen kommen in Wände zwischen Räumen: zuerst den Raum mit einer Wand teilen.");
    if (this._tool === "window") return t("Auf eine Außenwand klicken, dort kommt ein Fenster hin.");
    return this._chosen ? null : t("Raum, Wand, Tür oder Fenster anklicken. Wände, Türen und Fenster lassen sich ziehen.");
  }

  _number(label, value, change, { digits = 2, unit = "m", disabled = false, step = "0.01" } = {}) {
    return html`<label class="field">${label} (${unit})
      <input type="number" inputmode="decimal" step=${step} min="0" ?disabled=${disabled} .value=${value === null ? "" : value.toFixed(digits)}
        @change=${(event) => { const next = Number(event.target.value.replace(",", ".")); event.target.value = value === null ? "" : value.toFixed(digits); if (next > 0) change(next); }} /></label>`;
  }

  _panelHead(title) {
    return html`<h3><span>${title}</span><button class="x" title=${t("Auswahl aufheben (Esc)")} aria-label=${t("Auswahl aufheben (Esc)")} @click=${() => { this._chosen = null; }}>${icon("close", 16)}</button></h3>`;
  }

  _renderRoom(index) {
    const room = this._plan.rooms[index];
    const rename = (name) => this._keep({ ...this._plan, rooms: this._plan.rooms.map((entry) => (entry === room ? { ...room, name: name.trim() || null } : entry)) });
    const [across, deep] = [this._span(index, 0), this._span(index, 1)];
    const half = (axis) => {
      const clear = this._clear[index];
      const at = labelPlace(clear);
      const way = axis ? [0, 1] : [1, 0];
      const found = reach(this._plan.rooms[index].points, at, way);
      const inner = reach(clear, at, axis ? [1, 0] : [0, 1]);
      const middle_ = along(at, axis ? [1, 0] : [0, 1], (inner[1] - inner[0]) / 2);
      const line = found && reach(room.points, middle_, way);
      const next = line && divide(this._plan, index, [along(middle_, way, -line[0]), along(middle_, way, line[1])]);
      if (next) {
        this._keep(next);
        this._tool = "pick";
        this._chosen = { type: "room", id: next.rooms.at(-1).id };
      }
    };
    return keyed(room.id, html`${this._panelHead(this._name(index))}
      <label class="field">${t("Name")}<input type="text" maxlength="60" placeholder=${t("Raum {number}", { number: index + 1 })} .value=${room.name ?? ""} @change=${(event) => rename(event.target.value)} /></label>
      <div class="chips">${NAMES.map((name) => html`<button aria-pressed=${room.name === name} @click=${() => rename(name)}>${name}</button>`)}</div>
      <div class="pair">
        ${across ? this._number(t("Breite"), across.clear, (value) => this._setGap(across.wall, across.side, this._gaps(across.wall)[across.side].clear + value - across.clear), { disabled: !across.wall }) : nothing}
        ${deep ? this._number(t("Tiefe"), deep.clear, (value) => this._setGap(deep.wall, deep.side, this._gaps(deep.wall)[deep.side].clear + value - deep.clear), { disabled: !deep.wall }) : nothing}
      </div>
      <p>${t("{area} m² zwischen den Wänden. Eine neue Breite oder Tiefe verschiebt die Wand zum Nachbarraum.", { area: metres(area(this._clear[index]), 1) })}</p>
      <div class="pair"><button class="secondary wide" @click=${() => half(1)}>${icon("splitX", 18)}${t("Teilen")}</button>
        <button class="secondary wide" @click=${() => half(0)}>${icon("splitY", 18)}${t("Teilen")}</button></div>`);
  }

  _renderWall() {
    const wall = this._chosenWall();
    const gaps = this._gaps(wall);
    // Named by the room on that side, the left or upper one first
    const flat = Math.abs(heading(wall.a, wall.b)[0]) > 0.7;
    const n = left(heading(wall.a, wall.b));
    const order = (flat ? n[1] : n[0]) < 0 ? [0, 1] : [1, 0];
    const line = wholeWall(this._walls, wall);
    const hits = this._openings.some(({ a, b }) => [line.a, line.b].some((end) => nearest(end, a, b).away < this._inner / 2));
    return html`${this._panelHead(t("Wand"))}
      ${hits ? html`<p class="warn-text">${t("Diese Wand trifft auf ein Fenster oder eine Haustür.")}</p>` : nothing}
      <p>${t("Lichter Abstand zur nächsten Wand. Eine Zahl eintippen rückt die Wand genau dorthin.")}</p>
      ${order.map((side) => (gaps[side] ? this._number(this._name(gaps[side].index), gaps[side].clear, (value) => this._setGap(wall, side, value)) : nothing))}
      <button class="secondary wide danger" ?disabled=${wall.rooms[1] === null} @click=${() => this._remove()}>${icon("trash", 16)}${t("Entfernen, Räume verbinden")}</button>`;
  }

  _renderDoor() {
    const plan = this._plan;
    const door = plan.doors[this._chosen.index];
    const change = (values) => this._keep({ ...plan, doors: plan.doors.map((entry) => (entry === door ? { ...door, ...values } : entry)) });
    return html`${this._panelHead(DOOR_TYPES[door.type ?? "door"])}
      <div class="chips">${Object.entries(DOOR_TYPES).map(([type, label]) => html`<button aria-pressed=${(door.type ?? "door") === type} @click=${() => change({ type })}>${label}</button>`)}</div>
      ${this._number(t("Breite"), door.width, (width) => {
        const next = this._doorIn(doorWall(this._walls, door), door.at, width, true);
        if (next) change({ width: next.width, at: next.at });
      })}
      ${door.type === "open" ? nothing : html`<button class="secondary wide" @click=${() => change({ swing: ((door.swing ?? 0) + 1) % 4 })}>${icon("rotate", 16)}${t("Anders herum öffnen")}</button>`}
      <button class="secondary wide danger" @click=${() => this._remove()}>${icon("trash", 16)}${t("Entfernen")}</button>`;
  }

  _renderWindow() {
    const entry = this._openings.find((opening) => this._isChosen(opening));
    const { opening, side, wing } = entry;
    const size = openingSize(opening);
    const names = { window: t("Fenster"), french_door: t("Terrassentür"), door: t("Haustür"), garage_door: t("Tor") };
    return html`${this._panelHead(opening.name || `${names[opening.type ?? "window"]} ${SIDES[side]}`)}
      ${this._number(t("Breite"), size.width, (width) => this._changeWindow(entry, { width: round(width) }))}
      <p>${t("Unterkante {sill} m über dem Boden, {height} m hoch.", { sill: metres(openingBottom(this._owner(wing), opening) - floorBase(this._owner(wing), this.floor)), height: metres(size.height) })}</p>
      <button class="secondary wide" @click=${() => {
        const index = this._ownIndex(entry);
        if (entry.index === null) this._changeWindow(entry, {});
        this._emit("facade", { wing, side, index });
      }}>${icon("window", 16)}${t("Form und Höhe in der Fassade")}</button>
      <button class="secondary wide danger" @click=${() => this._remove()}>${icon("trash", 16)}${t("Entfernen")}</button>`;
  }

  _renderFloor() {
    const plan = this._plan;
    const planned = isPlanned(this.object, this.floor);
    const sources = storeys(this.object).map((_, floor) => floor).filter((floor) => floor !== this.floor && isPlanned(this.object, floor) && planOf(this.object, floor).rooms.length > 1);
    const sameShape = (floor) => JSON.stringify(planOutline(this.object, floor)) === JSON.stringify(this._outline);
    const reachable = (index) => plan.doors.some((door) => doorWall(this._walls, door)?.rooms.includes(index));
    const thick = (key, value) => { this._emit("edit", { mutate: (object) => { object[key] = round(value / 100); } }); };
    return html`<h3><span>${floorName(this.floor)}</span><span class="num" style="flex: none">${metres(this._clear.reduce((sum, clear) => sum + area(clear), 0), 1)} m²</span></h3>
      <ul class="list">${plan.rooms.map((room, index) => html`<li><button @click=${() => { this._choose({ type: "room", index }); }}>
        <span class="dot" style="background: ${roomHue(room)}"></span><span class="name">${this._name(index)}${plan.rooms.length > 1 && !reachable(index) ? html`<small>${t("noch ohne Tür")}</small>` : nothing}</span>
        <span class="num">${metres(area(this._clear[index]), 1)} m²</span></button></li>`)}</ul>
      ${plan.rooms.length === 1
        ? sources.filter(sameShape).map((floor) => html`<button class="secondary wide" @click=${() => {
          // The walls, not what the rooms down there are used for
          const from = structuredClone(planOf(this.object, floor));
          this._keep({ ...from, floor: this.floor, rooms: from.rooms.map((room) => ({ ...room, name: null })) });
          this._tool = "pick";
        }}>${icon("duplicate", 16)}${t("Wände von „{floor}“ übernehmen", { floor: floorName(floor) })}</button>`)
        : nothing}
      <div class="pair">
        ${this._number(t("Außenwand"), this._outer * 100, (value) => thick("outer_wall", value), { digits: 0, unit: "cm", step: "1" })}
        ${this._number(t("Innenwand"), this._inner * 100, (value) => thick("inner_wall", value), { digits: 0, unit: "cm", step: "1" })}
      </div>
      ${this._renderPicturePanel()}
      ${planned ? html`<button class="secondary wide danger" @click=${() => { this._chosen = null; this._tool = "wall"; this._emit("edit", { mutate: (object) => { object.plans = object.plans.filter((entry) => entry.floor !== this.floor); } }); }}>${icon("trash", 16)}${t("Räume dieser Etage löschen")}</button>` : nothing}`;
  }

  render() {
    if (!this.object) return nothing;
    const chosen = this._chosen;
    const tool = (key, symbol, label) => html`<button aria-pressed=${this._tool === key} @click=${() => { this._tool = key; this._ghost = null; this._chosen = null; }}>${icon(symbol, 22)}<span>${label}</span></button>`;
    const hint = this._hint();
    return html`
      <header>
        <span class="title">${this.object.name || t("Gebäude")}</span>
        <div class="tabs" role="tablist" aria-label=${t("Etage")}>${storeys(this.object).map((_, floor) => html`<button role="tab" aria-selected=${floor === this.floor} @click=${() => this._emit("floor", { floor })}>${floorName(floor)}</button>`)}</div>
        <span class="grow"></span>
        <button class="secondary square" ?disabled=${!this.steps?.undo} title=${t("Rückgängig (Strg+Z)")} aria-label=${t("Rückgängig (Strg+Z)")} @click=${() => this._emit("undo")}>${icon("undo", 18)}</button>
        <button class="secondary square" ?disabled=${!this.steps?.redo} title=${t("Wiederholen (Strg+Y)")} aria-label=${t("Wiederholen (Strg+Y)")} @click=${() => this._emit("redo")}>${icon("redo", 18)}</button>
        ${isPlanned(this.object, this.floor) ? html`<button class="secondary done" title=${t("Etage räumlich ansehen")} aria-label=${t("Etage räumlich ansehen")} @click=${() => this._emit("inside", { floor: this.floor })}>${icon("cube", 18)}<span>3D</span></button>` : nothing}
        <button class="primary done" aria-label=${t("Zurück zum Haus")} @click=${() => this._emit("close")}>${icon("check", 18)}<span>${t("Zurück zum Haus")}</span></button>
      </header>
      <div class="board" @dragover=${(event) => { if ([...(event.dataTransfer?.types ?? [])].includes("Files")) { event.preventDefault(); this._over = true; } }}
        @dragleave=${(event) => { if (!event.currentTarget.contains(event.relatedTarget)) this._over = false; }}
        @drop=${(event) => { this._over = false; const file = pictureIn(event.dataTransfer); if (file) { event.preventDefault(); this._underlay(file); } }}>
        ${this._size ? html`${this._renderPicture()}${this._renderDrawing()}` : nothing}
        ${this._over ? html`<div class="drop">${t("Bauplan hier ablegen")}</div>` : nothing}
        ${hint ? html`<div class="hint" role="status">${hint}</div>` : nothing}
        <div class="tools" role="toolbar" aria-label=${t("Werkzeuge")}>
          ${tool("pick", "pointer", t("Auswählen"))}${tool("wall", "wallTool", t("Wand"))}${tool("door", "doorTool", t("Tür"))}${tool("window", "window", t("Fenster"))}</div>
        <div class="zoom"><button title=${t("Vergrößern")} aria-label=${t("Vergrößern")} @click=${() => this._zoom(1.3)}>${icon("zoomIn", 18)}</button>
          <button title=${t("Verkleinern")} aria-label=${t("Verkleinern")} @click=${() => this._zoom(1 / 1.3)}>${icon("zoomOut", 18)}</button>
          <button title=${t("Alles zeigen")} aria-label=${t("Alles zeigen")} @click=${() => { this._view = null; }}>${icon("fit", 18)}</button></div>
      </div>
      <aside>${chosen?.type === "room" ? this._renderRoom(this._plan.rooms.findIndex((room) => room.id === chosen.id))
        : chosen?.type === "wall" ? this._renderWall()
        : chosen?.type === "door" ? keyed(chosen.index, this._renderDoor())
        : chosen?.type === "window" ? keyed(`${chosen.wing}/${chosen.side}/${chosen.index}`, this._renderWindow())
        : this._renderFloor()}</aside>
      ${this._renderFit()}`;
  }
}

customElements.define("sf-floor-plan", SunflowFloorPlan);
