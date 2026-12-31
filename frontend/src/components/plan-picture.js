import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import { api } from "../lib/api.js";
import { t } from "../lib/i18n.js";
import { copies, fitting, picture, prepared } from "../lib/plan-photo.js";
import { poll } from "../lib/poll.js";
import { homography, matrix3d, pinned, proportion, roundabout, taken } from "../lib/site/homography.js";
import { icon } from "../lib/site/icons.js";
import { metres, typed } from "../lib/site/lengths.js";
import { along, clearOutline, heading, houseCorners, inside, middle, planCorners, planOpenings, shellOf, thickAt } from "../lib/site/rooms.js";
import { uiSheet } from "../lib/ui.js";

// A photo sent with the phone shows on the computer after this at the latest
const AGAIN_MS = 10 * 1000;
// The loupe: its size on the screen and how much larger it shows the picture
const LOUPE = 132;
const LOUPE_ZOOM = 3;
const MOST_ZOOM = 16;
const SLOP = 4;
// The sizes of a house taken from a plan (metres), as the scene's model takes them
const HOUSE = [2, 100];
// The proportions of picture and house may differ by this before it is asked about
const AWRY = 0.015;
// A sheet photographed by hand lies turned by less than this: more comes from corners mistaken for others
const ASKEW = Math.PI / 6;

const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
const box = (points) => {
  const [xs, ys] = [points.map(([x]) => x), points.map(([, y]) => y)];
  return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
};

/**
 * The pictures of a building's plans for the floor plan showing them: which floors have one, and the one of the
 * floor shown. Tells its host when something changed.
 */
export class PlanPictures {
  constructor(host) {
    this.host = host;
    host.addController(this);
    this.kept = [];
    this.error = null;
    this.working = false;
    this.hidden = false;
    // The floor's picture as loaded: {src, width, height, smaller: copies to show from afar, fit, start: corners to go on from}
    this.shown = null;
    this._key = null;
  }

  hostConnected() {
    this._stop = poll(() => this._again(), AGAIN_MS);
  }

  hostDisconnected() {
    this._stop();
    this._drop();
    this._key = null;
  }

  look(hidden) {
    this.hidden = hidden;
    this.host.requestUpdate();
  }

  _drop() {
    for (const { src } of this.shown ? [this.shown, ...this.shown.smaller] : []) URL.revokeObjectURL(src);
    this.shown = null;
  }

  /** Has the picture of a floor ready; asks the server only when another one is meant. */
  async show(site, building, floor) {
    const key = JSON.stringify([site, building, floor]);
    if (key === this._key) return;
    const same = this._key && JSON.stringify(JSON.parse(this._key).slice(0, 2)) === JSON.stringify([site, building]);
    this._key = key;
    this._place = { site, building, floor };
    this._drop();
    this.error = null;
    if (!same) this.kept = [];
    try {
      if (!same) await this._list(key);
      await this._fetch(key);
    } catch (err) {
      if (key === this._key) this.error = err.message;
    }
    this.host.requestUpdate();
  }

  async _list(key) {
    const kept = (await api.sitePictures(this._place.site)).filter((entry) => entry.building === this._place.building);
    if (key === this._key) this.kept = kept;
  }

  get _own() {
    return this.kept.find((entry) => entry.floor === this._place.floor) ?? null;
  }

  async _fetch(key) {
    const own = this._own;
    if (key === this._key && own) await this._take(key, await api.sitePicture(this._place), own.fit);
  }

  /** What another device did meanwhile. */
  async _again() {
    if (!this._key || this.working) return;
    const [key, before] = [this._key, JSON.stringify(this._own)];
    try {
      await this._list(key);
      if (key !== this._key || this.working || JSON.stringify(this._own) === before) return;
      if (this._own) await this._fetch(key);
      else this._drop();
      this.host.requestUpdate();
    } catch {
      // The next time will tell
    }
  }

  async _take(key, blob, fit, start = null) {
    const src = URL.createObjectURL(blob);
    let smaller = [];
    try {
      const image = await picture(src);
      smaller = await copies(image);
      if (key !== this._key) throw new DOMException("another floor", "AbortError");
      this._drop();
      this.shown = { src, width: image.naturalWidth, height: image.naturalHeight, smaller, fit, start };
    } catch (err) {
      for (const one of [src, ...smaller.map((copy) => copy.src)]) URL.revokeObjectURL(one);
      if (err.name !== "AbortError") throw err;
    }
  }

  /** Something done with the server while the page waits; whether it worked. */
  async _do(work) {
    const key = this._key;
    this.working = true;
    this.error = null;
    this.host.requestUpdate();
    try {
      await work(key);
      return key === this._key;
    } catch (err) {
      this.error = err.message;
      return false;
    } finally {
      this.working = false;
      this.host.requestUpdate();
    }
  }

  _keep(entry) {
    this.kept = [...this.kept.filter(({ floor }) => floor !== entry.floor), entry];
  }

  /** Takes a photo or screenshot for the floor shown. */
  put(file) {
    return this._do(async (key) => {
      const place = this._place;
      const blob = await prepared(file);
      this._keep(await api.putSitePicture(place, blob));
      await this._take(key, blob, null);
      this.hidden = false;
    });
  }

  /** The other floors that have a picture: one sheet often shows several. */
  get others() {
    return this.kept.map(({ floor }) => floor).filter((floor) => floor !== this._place?.floor).sort((a, b) => a - b);
  }

  /** The picture of another floor for this one too, to be laid from where it lies there. */
  copy(floor) {
    return this._do(async (key) => {
      const place = this._place;
      const blob = await api.sitePicture({ ...place, floor });
      this._keep(await api.putSitePicture(place, blob));
      await this._take(key, blob, null, this.kept.find((entry) => entry.floor === floor)?.fit);
      this.hidden = false;
    });
  }

  fit(points) {
    return this._do(async (key) => {
      const entry = await api.fitSitePicture(this._place, { points });
      this._keep(entry);
      if (key === this._key && this.shown) this.shown = { ...this.shown, fit: entry.fit, start: null };
    });
  }

  remove() {
    return this._do(async (key) => {
      const place = this._place;
      await api.deleteSitePicture(place);
      this.kept = this.kept.filter(({ floor }) => floor !== place.floor);
      if (key === this._key) this._drop();
    });
  }
}

/**
 * The steps that lay a photo of a building's plan under its floor plan: choose it, tell which side is the front and
 * how large the house is, then pull the house's corners onto those in the photo. The house is drawn over the photo
 * all the while; a corner pulled takes those not yet placed along, so two are enough for a scan.
 *
 * Events: "file" {file}, "copy" {floor}, "size" {width, depth}, "fit" {points: the building's four corners as shares
 * of the picture, from the back on the left round it}, "close".
 */
class SunflowPlanPicture extends LitElement {
  static properties = {
    // What it is for, in words
    heading: {},
    object: { attribute: false },
    floor: { type: Number },
    // {src, width, height, smaller, fit, start}, null: none yet
    picture: { attribute: false },
    // Where to begin: "choose", "front", "corners", or "look" to only look at it; a picture that arrives goes on by itself
    step: {},
    // Other floors with a picture: [{floor, name}]
    others: { attribute: false },
    // The house's size was taken from a plan already
    sized: { type: Boolean },
    busy: { type: Boolean },
    error: {},
    // What a new size of the house costs, in words
    crowded: {},
    _step: { state: true },
    _turn: { state: true },
    _flip: { state: true },
    _pins: { state: true },
    _view: { state: true },
    _size: { state: true },
    _held: { state: true },
    _note: { state: true },
  };

  static styles = [uiSheet, css`
    :host { position: absolute; inset: 0; z-index: 5; display: flex; flex-direction: column; background: var(--sf-surface); color: var(--sf-text); font-size: 13px; }
    .top { display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; border-bottom: 1px solid var(--sf-border); }
    .words { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
    h3 { margin: 0; font-size: 15px; }
    p { margin: 0; line-height: 1.45; }
    .small, .count { color: var(--sf-muted); font-size: 12px; }
    .count { flex: none; padding-top: 3px; }
    .x { flex: none; border: 0; background: none; color: var(--sf-muted); padding: 2px; display: grid; cursor: pointer; }
    .alert { padding: 8px 10px; font-size: 12.5px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .alert button { min-height: 32px; }
    .sizes { display: flex; gap: 10px; align-items: end; }
    .field { flex: 0 1 180px; min-width: 0; display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--sf-muted); }
    .field input { width: 100%; box-sizing: border-box; min-height: 40px; padding: 4px 10px; border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); font: inherit; font-size: 16px; }
    .choose { flex: 1; min-height: 0; overflow-y: auto; padding: 16px; }
    .choose > div { max-width: 560px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
    .drop { display: flex; flex-direction: column; align-items: center; gap: 14px; padding: 34px 20px; border: 2px dashed var(--sf-border-strong); border-radius: 14px; background: var(--sf-subtle); text-align: center; font-size: 14px; }
    ul { margin: 0; padding-left: 20px; line-height: 1.6; font-size: 14px; }
    .choose button { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: 44px; padding: 0 18px; }
    .others { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .others p { flex-basis: 100%; }
    .board { position: relative; flex: 1; min-height: 0; overflow: hidden; background: #6d7278; touch-action: none; cursor: grab; user-select: none; -webkit-user-select: none; }
    .board.still { cursor: default; }
    img { position: absolute; left: 0; top: 0; transform-origin: 0 0; max-width: none; pointer-events: none; -webkit-user-drag: none; }
    svg.house { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
    .walls { fill: #0b5cad; fill-opacity: 0.42; fill-rule: evenodd; stroke: #0b5cad; stroke-width: 1.2; }
    .gap { fill: #ffffff; fill-opacity: 0.75; stroke: #0b5cad; stroke-width: 1; }
    .front { fill: #0b5cad; stroke: #ffffff; stroke-width: 4px; paint-order: stroke; font: 700 14px/1 inherit; font-family: inherit; text-anchor: middle; dominant-baseline: middle; }
    .corner { position: absolute; left: 0; top: 0; width: 48px; height: 48px; margin: -24px 0 0 -24px; padding: 0; border: 0; background: none; cursor: grab; touch-action: none; }
    .corner::before { content: ""; position: absolute; inset: 12px; box-sizing: border-box; border-radius: 50%; border: 3px solid #0b5cad; background: rgb(255 255 255 / 0.75); box-shadow: 0 0 0 1.5px #ffffff; }
    /* Placed: a cross on the spot, nothing over it */
    .corner.placed::before { background: linear-gradient(#0b5cad, #0b5cad) center / 1.5px 100% no-repeat, linear-gradient(#0b5cad, #0b5cad) center / 100% 1.5px no-repeat; }
    .corner.next::before { animation: next 1.4s ease-in-out infinite; }
    @keyframes next { 50% { box-shadow: 0 0 0 9px rgb(11 92 173 / 0.35); } }
    @media (prefers-reduced-motion: reduce) { .corner.next::before { animation: none; box-shadow: 0 0 0 6px rgb(11 92 173 / 0.35); } }
    .corner:focus-visible { outline: 2px solid #0b5cad; outline-offset: -6px; border-radius: 50%; }
    .loupe { position: absolute; top: 10px; width: ${LOUPE}px; height: ${LOUPE}px; border-radius: 50%; overflow: hidden; border: 3px solid #ffffff; box-shadow: var(--sf-shadow-md); background: #6d7278; pointer-events: none; box-sizing: border-box; }
    .loupe::before, .loupe::after { content: ""; position: absolute; z-index: 1; background: #a40e26; }
    .loupe::before { left: 50%; top: 22%; width: 1.5px; height: 56%; margin-left: -0.75px; }
    .loupe::after { top: 50%; left: 22%; height: 1.5px; width: 56%; margin-top: -0.75px; }
    .side { position: absolute; width: 84px; height: 44px; margin: -22px 0 0 -42px; padding: 0; border-radius: 22px; font-weight: 600; box-shadow: var(--sf-shadow-md); }
    /* Over the picture: nothing moves under the hand when it comes or goes */
    .trouble { position: absolute; box-sizing: border-box; box-shadow: var(--sf-shadow-md); }
    .zoom { position: absolute; right: 10px; bottom: 10px; display: flex; flex-direction: column; gap: 4px; }
    .zoom button { width: 36px; height: 36px; padding: 0; display: grid; place-items: center; border-radius: 9px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); cursor: pointer; }
    .bottom { position: relative; display: flex; gap: 8px; align-items: center; padding: 8px 12px; border-top: 1px solid var(--sf-border); }
    .bottom .grow { flex: 1; }
    .bottom button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 42px; padding: 0 14px; white-space: nowrap; }
    .bottom .aids { display: contents; }
    /* On a phone the row is for going on, what helps on the way lies over the picture */
    @media (max-width: 520px) {
      .bottom .aids { position: absolute; left: 10px; bottom: calc(100% + 10px); display: flex; gap: 8px; }
      .bottom .aids button { box-shadow: var(--sf-shadow-md); }
    }
  `];

  constructor() {
    super();
    this.others = [];
    this._step = null;
    this._turn = 0;
    this._flip = false;
    // The corners placed: their number among this._corners -> [u, v] in pixels of the picture
    this._pins = new Map();
    this._base = null;
    // How many corners have to be placed before the house may lie
    this._least = 2;
    this._view = { zoom: 1, x: 0, y: 0 };
    this._size = null;
    this._held = null;
    this._note = null;
    this._drag = null;
    this._fingers = new Map();
    // What was before each step of laying it, to take that back
    this._past = [];
  }

  connectedCallback() {
    super.connectedCallback();
    this._watch = new ResizeObserver(() => {
      const board = this.renderRoot.querySelector(".board");
      if (board?.clientWidth && (board.clientWidth !== this._size?.width || board.clientHeight !== this._size?.height)) this._size = { width: board.clientWidth, height: board.clientHeight };
    });
    this._watch.observe(this);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._watch.disconnect();
    cancelAnimationFrame(this._gliding);
  }

  updated() {
    // The words above it take more or fewer lines with each step
    const board = this.renderRoot.querySelector(".board");
    if (board !== this._board) {
      if (this._board) this._watch.unobserve(this._board);
      if (board) this._watch.observe(board);
      this._board = board;
    }
    if (this._nearing && this._size && board) {
      this._nearing = false;
      this._close(false);
    }
  }

  willUpdate(changed) {
    if (changed.has("step")) this._go(this.step);
    if (changed.has("picture") && this.picture?.src !== changed.get("picture")?.src) {
      this._begin();
      // Laid on another device meanwhile: nothing is left to do here
      if (this.picture?.fit && !["corners", "look"].includes(this._step)) this.updateComplete.then(() => this._emit("close"));
      else if (this.picture && this._step === "choose") this._go(this._way[1]);
    }
    this._corners = planCorners(this.object, this.floor);
    this._shell = shellOf(this.object, this.floor);
    if (this.picture && this._step === "corners" && !this._base) this._base = this._start();
  }

  /** A picture as it comes: turned and laid as before, or not at all yet. */
  _begin() {
    this._past = [];
    this._pins = new Map();
    this._base = null;
    this._turn = 0;
    this._flip = false;
    this._least = 2;
    const known = this.picture?.fit ?? this.picture?.start;
    const four = known?.points.map(([u, v]) => [u * this.picture.width, v * this.picture.height]);
    this._base = four ? homography(houseCorners(this.object), four) : null;
    if (!this._base) return;
    this._least = this.picture.fit ? 0 : 1;
    this._flip = roundabout(four) < 0;
    const [from, to] = [[0, 0], [0, 1]].map((p) => taken(this._base, p));
    const [right, down] = [to[0] - from[0], to[1] - from[1]];
    this._turn = Math.abs(down) >= Math.abs(right) ? (down > 0 ? 0 : 2) : right > 0 ? 1 : 3;
    if (this.picture.fit) this._pins = new Map(planCorners(this.object, this.floor).map((corner, index) => [index, taken(this._base, corner)]));
    // What is laid already is looked at close by
    this._nearing = this._pins.size > 0;
  }

  /** The steps from a picture to its place under the plan; one alone where the rest is known. */
  get _way() {
    if (!["choose", "front"].includes(this.step)) return [this.step];
    // A sheet that lies already for another floor only has to be moved
    return this.picture?.start ? ["choose", "corners"] : ["choose", "front", ...(this.sized ? [] : ["size"]), "corners"];
  }

  _go(step) {
    this._step = step;
    this._note = null;
    this._held = null;
    this._view = { zoom: 1, x: 0, y: 0 };
    this._nearing = step === "corners" && this._pins.size > 1;
  }

  /** One step back, out of it from the first one. */
  back() {
    const at = this._way.indexOf(this._step);
    // The sizes may be looked at again from the corners
    const before = at < 0 ? "corners" : this._way[at - 1];
    if (before) this._go(before);
    else this._emit("close");
  }

  _emit(name, detail) {
    this.dispatchEvent(new CustomEvent(name, { detail }));
  }

  // Where a place in the picture (pixels) is on the board, and back. Turned, so the house's front is below

  get _turned() {
    return ["size", "corners"].includes(this._step) ? { turn: this._turn, flip: this._flip } : { turn: 0, flip: false };
  }

  get _wide() {
    const { width, height } = this.picture;
    return this._turned.turn % 2 ? [height, width] : [width, height];
  }

  _frame() {
    const [w, h] = this._wide;
    const scale = Math.min((this._size.width - 40) / w, (this._size.height - 40) / h) * this._view.zoom;
    return { x: (this._size.width - w * scale) / 2 + this._view.x, y: (this._size.height - h * scale) / 2 + this._view.y, scale };
  }

  /** A place in the picture in pixels of the picture as it is turned. */
  _upright([u, v]) {
    const { width, height } = this.picture;
    const { turn, flip } = this._turned;
    const [x, y] = [[u, v], [height - v, u], [width - u, height - v], [v, width - u]][turn];
    return [flip ? this._wide[0] - x : x, y];
  }

  _asTaken([x, y]) {
    const { width, height } = this.picture;
    const { turn, flip } = this._turned;
    const across = flip ? this._wide[0] - x : x;
    return [[across, y], [y, height - across], [width - across, height - y], [width - y, across]][turn];
  }

  _place(p) {
    const { x, y, scale } = this._frame();
    const [across, down] = this._upright(p);
    return [x + across * scale, y + down * scale];
  }

  _back([left, top]) {
    const { x, y, scale } = this._frame();
    return this._asTaken([(left - x) / scale, (top - y) / scale]);
  }

  // The house over the picture

  /** The house in the middle of a new picture, upright and rather small: a start to pull from. */
  _start() {
    const { x0, x1, y0, y1 } = box(this._shell.outline);
    const [w, h] = this._wide;
    const scale = Math.min((w * 0.6) / (x1 - x0), (h * 0.6) / (y1 - y0));
    const four = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
    return homography(four, four.map(([x, z]) => this._asTaken([w / 2 + (x - (x0 + x1) / 2) * scale, h / 2 + (z - (y0 + y1) / 2) * scale])));
  }

  /** The matrix from the plan to the picture that the corners placed so far ask for. */
  get _laid() {
    return pinned(this._base, [...this._pins].map(([index, to]) => ({ from: this._corners[index], to })));
  }

  _seen(p, laid) {
    const at = taken(laid, p);
    return at && this._place(at);
  }

  /** The corner to pull next: any first, then the one across, then those left. */
  get _next() {
    if (!this._pins.size) return this._least ? 0 : null;
    const [first] = this._pins.keys();
    if (this._pins.size === 1 && this._least === 2) return (first + 2) % 4;
    return null;
  }

  _mark() {
    const { _pins, _base, _least, _turn, _flip } = this;
    this._past.push({ _pins, _base, _least, _turn, _flip });
  }

  /** Takes back the last corner placed, or what took all of them away. */
  undo() {
    if (this._step !== "corners" || this._drag || !this._past.length) return;
    Object.assign(this, this._past.pop());
    this._held = null;
  }

  /** Everything placed is taken back, the picture perhaps turned. */
  _anew(change) {
    this._mark();
    change?.();
    this._pins = new Map();
    this._base = null;
    this._least = 2;
    this._view = { zoom: 1, x: 0, y: 0 };
    this._held = null;
  }

  _set(index, [u, v]) {
    const { width, height } = this.picture;
    // A corner cut off by the picture's edge lies a little outside
    const pins = new Map(this._pins).set(index, [clamp(u, -0.5 * width, 1.5 * width), clamp(v, -0.5 * height, 1.5 * height)]);
    const laid = pinned(this._base, [...pins].map(([at, to]) => ({ from: this._corners[at], to })));
    if (laid) this._pins = pins;
  }

  // Looking closer

  _at(event) {
    const { left, top } = this.renderRoot.querySelector(".board").getBoundingClientRect();
    return [event.clientX - left, event.clientY - top];
  }

  _zoom(factor, [px, py] = [this._size.width / 2, this._size.height / 2]) {
    const { zoom, x, y } = this._view;
    const next = clamp(zoom * factor, 1, MOST_ZOOM);
    const [cx, cy] = [px - this._size.width / 2, py - this._size.height / 2];
    this._view = { zoom: next, x: next === 1 ? 0 : cx - ((cx - x) * next) / zoom, y: next === 1 ? 0 : cy - ((cy - y) * next) / zoom };
  }

  /** Brings the house near enough to see whether it lies right. */
  _close(gliding = true) {
    const laid = this._size && this.picture && this._step === "corners" ? this._laid : null;
    const seen = laid && this._shell.outline.map((p) => taken(laid, p));
    if (!seen || seen.includes(null)) return;
    const { x0, x1, y0, y1 } = box(seen.map((p) => this._upright(p)));
    const [w, h] = this._wide;
    const whole = Math.min((this._size.width - 40) / w, (this._size.height - 40) / h);
    const zoom = clamp(Math.min((this._size.width * 0.78) / (x1 - x0), (this._size.height * 0.78) / (y1 - y0)) / whole, 1, MOST_ZOOM);
    const to = { zoom, x: (w / 2 - (x0 + x1) / 2) * whole * zoom, y: (h / 2 - (y0 + y1) / 2) * whole * zoom };
    // Near enough already: nothing moves under the hand
    if (gliding && this._view.zoom > zoom * 0.7) return;
    cancelAnimationFrame(this._gliding);
    if (!gliding || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this._view = to;
      return;
    }
    const [from, began] = [this._view, performance.now()];
    const step = (now) => {
      const share = Math.min((now - began) / 350, 1);
      const eased = share * share * (3 - 2 * share);
      this._view = Object.fromEntries(Object.entries(to).map(([key, value]) => [key, from[key] + (value - from[key]) * eased]));
      if (share < 1) this._gliding = requestAnimationFrame(step);
    };
    this._gliding = requestAnimationFrame(step);
  }

  _down(event, index = null) {
    if (event.button > 0 || event.composedPath().some((element) => ["zoom", "side", "trouble"].some((name) => element.classList?.contains(name)))) return;
    event.preventDefault();
    event.stopPropagation();
    cancelAnimationFrame(this._gliding);
    this.renderRoot.querySelector(".board").setPointerCapture(event.pointerId);
    const at = this._at(event);
    this._fingers.set(event.pointerId, at);
    if (this._fingers.size > 1) {
      this._drag = null;
      this._held = null;
      this._pinch = null;
      return;
    }
    if (index === null) {
      this._drag = { from: at, view: this._view };
      return;
    }
    // Held where it was taken hold of: the finger does not hide the spot it moves
    const [x, y] = this._seen(this._corners[index], this._laid);
    this._drag = { index, from: at, by: [x - at[0], y - at[1]] };
    this._held = index;
    this.renderRoot.querySelectorAll(".corner")[index]?.focus({ preventScroll: true });
  }

  _move(event) {
    if (!this._fingers.has(event.pointerId)) return;
    const at = this._at(event);
    this._fingers.set(event.pointerId, at);
    if (this._fingers.size > 1) {
      const [a, b] = [...this._fingers.values()];
      const now = { long: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, at: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] };
      if (this._pinch) {
        this._view = { ...this._view, x: this._view.x + now.at[0] - this._pinch.at[0], y: this._view.y + now.at[1] - this._pinch.at[1] };
        this._zoom(now.long / this._pinch.long, now.at);
      }
      this._pinch = now;
      return;
    }
    const drag = this._drag;
    if (!drag || (!drag.moved && Math.hypot(at[0] - drag.from[0], at[1] - drag.from[1]) < SLOP)) return;
    if (!drag.moved && drag.index !== undefined) this._mark();
    drag.moved = true;
    if (drag.index !== undefined) this._set(drag.index, this._back([clamp(at[0] + drag.by[0], 0, this._size.width), clamp(at[1] + drag.by[1], 0, this._size.height)]));
    else if (this._view.zoom > 1) this._view = { ...drag.view, x: drag.view.x + at[0] - drag.from[0], y: drag.view.y + at[1] - drag.from[1] };
  }

  _up(event) {
    this._fingers.delete(event.pointerId);
    this._pinch = null;
    if (this._fingers.size) return;
    const placed = this._drag?.moved && this._drag.index !== undefined;
    this._drag = null;
    this._held = null;
    this.requestUpdate();
    if (placed && this._pins.size >= Math.max(this._least, 1)) this._close();
  }

  _key(event, index) {
    const step = event.shiftKey ? 10 : 1;
    const by = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
    if (!by) return;
    event.preventDefault();
    if (!event.repeat) this._mark();
    const [x, y] = this._seen(this._corners[index], this._laid);
    this._set(index, this._back([x + by[0], y + by[1]]));
    this._held = index;
  }

  /** How the picture lies on the board, or enlarged about a place of it for the loupe. */
  _matrix(show) {
    const { width, height } = this.picture;
    const edges = [[0, 0], [width, 0], [width, height], [0, height]];
    return matrix3d(homography(edges, edges.map((p) => show(this._place(p)))));
  }

  /** Walls, own windows and the front as they come to lie; `show` moves places on the board into the loupe. */
  _drawHouse(laid, show = (p) => p) {
    const { outline, outer, inner } = this._shell;
    const path = (points) => {
      const seen = points.map((p) => this._seen(p, laid));
      return seen.includes(null) ? "" : `M${seen.map((p) => show(p).map((value) => value.toFixed(1)).join(" ")).join("L")}Z`;
    };
    const windows = planOpenings(this.object, this.floor).filter(({ index }) => index !== null).map(({ a, b }) => {
      const way = heading(a, b);
      const into = inside(outline, along(middle(a, b), [-way[1], way[0]], 0.1)) ? [-way[1], way[0]] : [way[1], -way[0]];
      const thick = thickAt(outer, middle(a, b));
      return path([a, b, along(b, into, thick), along(a, into, thick)]);
    });
    const front = this._seen([0, this.object.depth / 2 + 0.7], laid);
    return svg`<path class="walls" d="${path(outline)}${path(clearOutline(outline, outline, outer, inner))}"></path>
      ${windows.map((d) => svg`<path class="gap" d=${d}></path>`)}
      ${front ? svg`<text class="front" x=${show(front)[0].toFixed(1)} y=${show(front)[1].toFixed(1)}>${t("vorn")}</text>` : nothing}`;
  }

  _cornerName([x, z]) {
    const { x0, x1, y0, y1 } = box(this._shell.outline);
    return `${z < (y0 + y1) / 2 ? t("hinten") : t("vorn")} ${x < (x0 + x1) / 2 ? t("links") : t("rechts")}`;
  }

  _renderCorners() {
    const laid = this._laid;
    const held = this._held === null ? null : this._seen(this._corners[this._held], laid);
    const next = this._drag ? null : this._next;
    const near = ([x, y]) => [(x - held[0]) * LOUPE_ZOOM + LOUPE / 2 - 3, (y - held[1]) * LOUPE_ZOOM + LOUPE / 2 - 3];
    return html`<svg class="house">${this._drawHouse(laid)}</svg>
      ${this._corners.map((corner, index) => {
        const at = this._seen(corner, laid);
        return at ? html`<button class="corner ${this._pins.has(index) ? "placed" : ""} ${next === index ? "next" : ""}" style="transform: translate(${at[0].toFixed(1)}px, ${at[1].toFixed(1)}px)"
          aria-label=${t("Hausecke {corner}. Pfeiltasten verschieben sie.", { corner: this._cornerName(corner) })}
          @pointerdown=${(event) => this._down(event, index)} @keydown=${(event) => this._key(event, index)} @blur=${() => { if (!this._drag) this._held = null; }}></button>` : nothing;
      })}
      ${held ? html`<div class="loupe" style=${held[0] < this._size.width / 2 && held[1] < LOUPE * 1.6 ? "right: 10px" : "left: 10px"}>
        <img src=${fitting(this.picture, this._frame().scale * LOUPE_ZOOM)} alt="" style="width: ${this.picture.width}px; height: ${this.picture.height}px; transform: ${this._matrix(near)}" />
        <svg class="house">${this._drawHouse(laid, near)}</svg></div>` : nothing}`;
  }

  /** The buttons at the picture's sides: the one pressed is the front. */
  _renderSides() {
    const { x, y, scale } = this._frame();
    const [w, h] = this._wide.map((value) => value * scale);
    const place = (left, top) => `left: ${clamp(left, 50, this._size.width - 50)}px; top: ${clamp(top, 28, this._size.height - 28)}px`;
    const sides = [[x + w / 2, y + h], [x + w, y + h / 2], [x + w / 2, y], [x, y + h / 2]];
    const names = [t("unten"), t("rechts"), t("oben"), t("links")];
    return sides.map(([left, top], turn) => html`<button class="side primary" style=${place(left, top)} aria-label=${t("Vorn ist im Bild {side}", { side: names[turn] })} @click=${() => {
      if (this._turn !== turn) this._anew(() => { this._turn = turn; });
      this._go(this._way[this._way.indexOf("front") + 1]);
    }}>${t("vorn")}</button>`);
  }

  _renderChoose() {
    const coarse = matchMedia("(pointer: coarse)").matches;
    const button = (label) => html`<button class="primary" ?disabled=${this.busy} @click=${() => this.renderRoot.querySelector("input[type=file]").click()}>${icon("picture", 20)}${this.busy ? t("Einen Moment …") : label}</button>`;
    const others = this.others.length ? html`<div class="others"><p>${t("Zeigt eins dieser Bilder auch diese Etage?")}</p>
      ${this.others.map(({ floor, name }) => html`<button class="secondary" ?disabled=${this.busy} @click=${() => this._emit("copy", { floor })}>${icon("duplicate", 18)}${t("Bild von „{floor}“ nehmen", { floor: name })}</button>`)}</div>` : nothing;
    return html`<div class="choose"><div>
      ${coarse
        ? html`<p><strong>${t("So wird das Foto genau")}</strong></p>
            <ul><li>${t("Plan glatt hinlegen, Falze flach drücken.")}</li><li>${t("Von weit oben gerade nach unten fotografieren und heranzoomen.")}</li><li>${t("Eine Etage mit ihren Maßzahlen genügt.")}</li></ul>
            ${button(t("Fotografieren oder auswählen"))}${others}`
        : html`<div class="drop"><p>${t("Zieh das Bild hierher, füg es mit Strg+V ein oder wähl eine Datei.")}</p>${button(t("Datei wählen"))}</div>${others}
            <p class="small">${t("Der Plan liegt auf Papier? Speichere das Haus, öffne Sunflow auf dem Handy und fotografiere ihn dort für diese Etage. Das Bild erscheint dann auch hier.")}</p>
            <p class="small">${t("Du hast ein PDF? Öffne es, vergrößere eine Etage mit ihren Maßzahlen und mach ein Bildschirmfoto: Windows+Umschalt+S, am Mac Ctrl+Umschalt+Cmd+4. Dann hier Strg+V (Mac: Cmd+V).")}</p>`}
      <input type="file" accept="image/*,application/pdf" hidden @change=${(event) => { const [file] = event.target.files; event.target.value = ""; if (file) this._emit("file", { file }); }} />
      <p class="small">${t("Das Bild bleibt in deinem Sunflow. Der Aufnahmeort im Foto wird entfernt.")}</p>
    </div></div>`;
  }

  /** The two sizes as typed; null with the reason shown when one cannot be. */
  _sizes() {
    const [width, depth] = [...this.renderRoot.querySelectorAll(".sizes input")].map((field) => Math.round(typed(field.value, "m", ...HOUSE) * 1000) / 1000);
    if ([width, depth].every((value) => value >= HOUSE[0] && value <= HOUSE[1])) return { width, depth };
    this._note = t("Möglich sind {min} bis {max} {unit}.", { min: metres(HOUSE[0]), max: metres(HOUSE[1]), unit: "m" });
    return null;
  }

  _renderSizes() {
    const { width, depth } = this.object;
    const { x0, x1, y0, y1 } = box(this._shell.outline);
    const wings = x1 - x0 > width + 0.05 || y1 - y0 > depth + 0.05;
    const field = (label, value) => html`<label class="field">${label} (m)<input type="text" inputmode="decimal" autocomplete="off" .value=${metres(value)} @focus=${(event) => event.target.select()}
      @keydown=${(event) => { if (event.key === "Enter") this._onward(); }} /></label>`;
    return html`<div class="sizes">${field(wings ? t("Haupthaus: Breite vorn") : t("Breite vorn"), width)}${field(wings ? t("Haupthaus: Tiefe") : t("Tiefe"), depth)}</div>
      ${wings ? html`<p class="small">${t("Mit Anbau zusammen {width} × {depth} m.", { width: metres(x1 - x0), depth: metres(y1 - y0) })}</p>` : nothing}`;
  }

  _onward() {
    const sizes = this._sizes();
    if (!sizes) return;
    const { width, depth } = this.object;
    if (Math.abs(sizes.width - width) > 0.004 || Math.abs(sizes.depth - depth) > 0.004) {
      // The start in the middle of the picture is made for the new size
      if (!this._pins.size) this._base = null;
      this._emit("size", sizes);
    }
    this._go("corners");
  }

  /** What is asked for in this step, and what stands out about it. */
  _words() {
    const turned = this._turn ? t("Vorn ist im Grundriss unten, darum steht das Bild jetzt anders als auf dem Papier.") : null;
    if (this._step === "choose") return { title: t("Bauplan unterlegen"), text: t("Leg ein Foto, einen Scan oder das Bild aus dem Exposé unter den Grundriss und fahr die Wände nach.") };
    if (this._step === "look") return { title: this.heading };
    if (this._step === "front") {
      // A house turned round on its plot has its front elsewhere
      const turned = Math.abs(((this.object.rotation ?? 0) % 360 + 540) % 360 - 180) > 45;
      return { title: t("Auf welcher Seite ist vorn?"), text: turned ? t("Tippe auf die Seite, die bei deinem Haus „vorn“ heißt. Im Grundriss liegt sie unten.") : t("Tippe auf die Seite des Hauses, die zur Straße zeigt.") };
    }
    if (this._step === "size") return { title: t("Wie groß ist das Haus laut Plan?"), text: t("Die Außenmaße stehen meist ganz außen an der Maßkette. Findest du keine, lass die Werte stehen."), small: t("Dein Haus wird damit auch in der 3D-Ansicht so groß.") };
    // While a corner is pulled the words stay: more or fewer lines would push the picture away under the hand
    this._counted = this._drag ? this._counted : this._pins.size;
    const count = this._counted;
    const text = count > 1 || (count && this._least < 2)
      ? t("Liegen die blauen Wände genau auf den Außenwänden? Wenn nicht, zieh auch die übrigen Ecken an ihren Platz.")
      : count ? t("Jetzt die Ecke schräg gegenüber.")
      : this.picture.start ? t("Zieh eine Ecke des blauen Hauses auf dieselbe Ecke dieser Etage. Eine genügt meist, eine zweite macht es genauer.")
      : t("Zieh eine Ecke des blauen Hauses genau auf dieselbe Ecke im Bild. Die anderen kommen mit.");
    return { title: t("Haus auf den Plan legen"), text, small: count ? turned : [t("Es zählt die Außenkante der Außenwände, nicht Blattrand, Dach oder Terrasse."), turned].filter(Boolean).join(" ") };
  }

  /** Why the house cannot lie as its corners were placed, or what looks wrong about it. */
  _trouble() {
    if (this._step !== "corners" || !this._size) return null;
    const four = houseCorners(this.object).map((p) => taken(this._laid, p));
    const round = four.includes(null) ? 0 : roundabout(four, 1);
    if (!round) return { stops: true, text: t("Zwei Ecken sind vertauscht oder liegen zu nah beieinander.") };
    if (round < 0 !== this._flip) return { stops: true, text: t("So liegt der Plan spiegelverkehrt. Sind zwei Ecken vertauscht? Ist dein Haus wirklich seitenverkehrt zum Plan gebaut, drücke „Spiegeln“.") };
    const [left, right] = four.map((p) => this._upright(p));
    if (this._pins.size === 2 && Math.abs(Math.atan2(right[1] - left[1], right[0] - left[0])) > ASKEW) {
      return { text: t("So liegt das Haus schräg im Bild. Stimmen die beiden Ecken? Ist es seitenverkehrt zum Plan gebaut, drücke „Spiegeln“.") };
    }
    const [seen, given] = [this._pins.size > 2 ? proportion(four) : null, this.object.width / this.object.depth];
    if (seen === null || Math.abs(seen / given - 1) < AWRY) return null;
    return { text: t("Im Bild ist das Haus {seen}-mal so breit wie tief, nach den Maßen {given}-mal. Stimmen die Außenmaße?", { seen: metres(seen), given: metres(given) }), sizes: true };
  }

  /** Where a note over the picture hides no corner that may have to be pulled. */
  _free() {
    const { width, height } = this._size;
    const narrow = width <= 520;
    // On a phone it lies above the buttons there
    const [wide, high, below] = [narrow ? width - 66 : 300, 120, narrow ? 62 : 10];
    const seen = this._corners.map((corner) => this._seen(corner, this._laid)).filter(Boolean);
    const spots = [["left", "bottom", below], ["left", "top", 10], ["right", "top", 10]];
    const [side, end, off] = spots.find((spot) => seen.every(([x, y]) => (spot[0] === "left" ? x : width - x) > wide + 34 || (spot[1] === "top" ? y : height - y) > spot[2] + high + 24)) ?? spots[0];
    return `width: ${wide}px; ${side}: 10px; ${end}: ${off}px`;
  }

  _renderBottom(trouble) {
    const way = this._way;
    const first = way.indexOf(this._step) <= 0;
    if (this._step === "look") return html`<div class="bottom"><span class="grow"></span><button class="primary" @click=${() => this._emit("close")}>${icon("check", 18)}${t("Fertig")}</button></div>`;
    return html`<div class="bottom">
      <button class="secondary" @click=${() => this.back()}>${first ? t("Abbrechen") : t("Zurück")}</button>
      ${this._step === "corners" ? html`<div class="aids">
        <button class="secondary" aria-pressed=${this._flip} title=${t("Dein Haus ist seitenverkehrt zum Plan gebaut, etwa als Reihenhaus")} @click=${() => this._anew(() => { this._flip = !this._flip; })}>${icon("mirror", 18)}${t("Spiegeln")}</button>
        ${this._pins.size ? html`<button class="secondary" @click=${() => this._anew()}>${t("Neu beginnen")}</button>` : nothing}</div>` : nothing}
      <span class="grow"></span>
      ${this._step === "size" ? html`<button class="primary" @click=${() => this._onward()}>${t("Weiter")}</button>` : nothing}
      ${this._step === "corners" ? html`<button class="primary" ?disabled=${this.busy || trouble?.stops || this._pins.size < this._least} @click=${() => {
        const { width, height } = this.picture;
        this._emit("fit", { points: houseCorners(this.object).map((p) => taken(this._laid, p)).map(([u, v]) => [u / width, v / height].map((value) => Math.round(value * 1e6) / 1e6)) });
      }}>${icon("check", 18)}${t("Passt so")}</button>` : nothing}</div>`;
  }

  render() {
    if (!this._step || !this.object) return nothing;
    const { title, text, small } = this._words();
    const way = this._way.filter((step) => step !== "choose");
    const ready = this._size && this.picture && this._step !== "choose";
    const trouble = ready ? this._trouble() : null;
    const note = this.error ?? this._note ?? (this._step === "corners" ? this.crowded : null);
    return html`
      <div class="top">
        <div class="words"><h3>${title}</h3>${text ? html`<p>${text}</p>` : nothing}${small ? html`<p class="small">${small}</p>` : nothing}
          ${this._step === "size" ? this._renderSizes() : nothing}
          ${note ? html`<div class="alert warn" role="alert">${note}</div>` : nothing}</div>
        ${way.length > 1 && way.includes(this._step) ? html`<span class="count">${t("{number} von {total}", { number: way.indexOf(this._step) + 1, total: way.length })}</span>` : nothing}
        <button class="x" title=${t("Schließen")} aria-label=${t("Schließen")} @click=${() => this._emit("close")}>${icon("close", 18)}</button></div>
      ${this._step === "choose" ? this._renderChoose() : html`<div class="board ${this._step === "front" ? "still" : ""}" @pointerdown=${(event) => this._down(event)} @pointermove=${this._move} @pointerup=${this._up} @pointercancel=${this._up}
        @wheel=${(event) => { event.preventDefault(); if (this._size) this._zoom(Math.exp(-event.deltaY * 0.0015), this._at(event)); }}>
        ${ready ? html`<img src=${fitting(this.picture, this._frame().scale)} alt=${t("Bauplan")} draggable="false" style="width: ${this.picture.width}px; height: ${this.picture.height}px; transform: ${this._matrix((p) => p)}" />
          ${this._step === "corners" ? this._renderCorners() : this._step === "front" ? this._renderSides() : nothing}
          ${trouble && !this._drag ? html`<div class="trouble alert warn" role="alert" style=${this._free()}><span>${trouble.text}</span>${trouble.sizes ? html`<button class="secondary" @click=${() => this._go("size")}>${t("Maße ändern")}</button>` : nothing}</div>` : nothing}
          ${this._step === "front" ? nothing : html`<div class="zoom"><button title=${t("Vergrößern")} aria-label=${t("Vergrößern")} @click=${() => this._zoom(1.5)}>${icon("zoomIn", 18)}</button>
            <button title=${t("Verkleinern")} aria-label=${t("Verkleinern")} @click=${() => this._zoom(1 / 1.5)}>${icon("zoomOut", 18)}</button></div>`}` : nothing}</div>`}
      ${this._renderBottom(trouble)}`;
  }
}

customElements.define("sf-plan-picture", SunflowPlanPicture);
