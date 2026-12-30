import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import { api } from "../lib/api.js";
import { homography, matrix3d, roundabout } from "../lib/site/homography.js";
import { icon } from "../lib/site/icons.js";
import { uiSheet } from "../lib/ui.js";
import { t } from "../lib/i18n.js";

// A photo is scaled to this many pixels on its long side and kept as JPEG: a plan stays readable, and what the
// phone wrote into the file (where and when it was taken) is gone
const LONGEST = 2400;
const QUALITY = 0.85;
const LOOK = "sunflow.plan-picture";
// The loupe: its size on the screen and how much larger it shows the picture
const LOUPE = 132;
const LOUPE_ZOOM = 3;
const MOST_ZOOM = 12;
const SLOP = 4;

const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
const image = (src) => {
  const picture = new Image();
  picture.src = src;
  return picture.decode().then(() => picture);
};

/** A photo or screenshot as it is kept: turned upright, scaled, as JPEG. Throws in words for the user. */
export async function prepared(file) {
  if (file.type === "application/pdf" || /\.pdf$/i.test(file.name ?? "")) {
    throw new Error(t("PDF-Dateien lassen sich hier nicht öffnen. Öffne den Plan, mach ein Bildschirmfoto davon und füge es mit Strg+V ein."));
  }
  const src = URL.createObjectURL(file);
  try {
    const picture = await image(src).catch(() => {
      throw new Error(t("Dieses Bild kann der Browser nicht lesen. Speichere es als JPG oder PNG und versuche es noch einmal."));
    });
    const scale = Math.min(1, LONGEST / Math.max(picture.naturalWidth, picture.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(picture.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(picture.naturalHeight * scale));
    const context = canvas.getContext("2d");
    // Screenshots may have see-through parts, which JPEG would turn black
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.imageSmoothingQuality = "high";
    context.drawImage(picture, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", QUALITY));
    // Phones give the memory of a canvas back only when it is emptied
    canvas.width = 0;
    if (!blob) throw new Error(t("Dieses Bild kann der Browser nicht lesen. Speichere es als JPG oder PNG und versuche es noch einmal."));
    return blob;
  } finally {
    URL.revokeObjectURL(src);
  }
}

/** The first picture (or PDF, to say what to do with it) among dropped or pasted things; null for none. */
export function pictureIn(transfer) {
  const files = [...(transfer?.files ?? [])];
  return files.find((file) => file.type.startsWith("image/")) ?? files.find((file) => file.type === "application/pdf") ?? null;
}

/**
 * The pictures of a building's plans for the floor plan showing them: which floors have one, the one of the
 * floor shown, and how it is looked at (kept in this browser). Tells its host when something changed.
 */
export class PlanPictures {
  constructor(host) {
    this.host = host;
    host.addController(this);
    this.kept = [];
    this.error = null;
    this.working = false;
    // The floor's picture as loaded: {src, width, height, floor, fit}
    this.shown = null;
    this._key = null;
    const { opacity = 0.6, hidden = false } = this._look();
    this.opacity = opacity;
    this.hidden = hidden;
  }

  hostDisconnected() {
    this._drop();
    this._key = null;
  }

  _look() {
    try {
      return JSON.parse(localStorage.getItem(LOOK)) ?? {};
    } catch {
      return {};
    }
  }

  look(values) {
    Object.assign(this, values);
    try {
      localStorage.setItem(LOOK, JSON.stringify({ opacity: this.opacity, hidden: this.hidden }));
    } catch {
      // Without storage it is looked at like this until the page is left
    }
    this.host.requestUpdate();
  }

  _drop() {
    if (this.shown) URL.revokeObjectURL(this.shown.src);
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
    try {
      if (!same) {
        this.kept = [];
        const kept = (await api.sitePictures(site)).filter((picture) => picture.building === building);
        if (key !== this._key) return;
        this.kept = kept;
      }
      await this._fetch(key);
    } catch (err) {
      if (key === this._key) this._failed(err);
    }
    this.host.requestUpdate();
  }

  async _fetch(key) {
    const kept = this.kept.find((picture) => picture.floor === this._place.floor);
    if (kept) await this._take(key, await api.sitePicture(this._place), kept.fit);
  }

  async _take(key, blob, fit) {
    const src = URL.createObjectURL(blob);
    try {
      const picture = await image(src);
      if (key !== this._key) throw new DOMException("another floor", "AbortError");
      this._drop();
      this.shown = { src, width: picture.naturalWidth, height: picture.naturalHeight, floor: this._place.floor, fit };
    } catch (err) {
      URL.revokeObjectURL(src);
      if (err.name !== "AbortError") throw err;
    }
  }

  _failed(err) {
    this.error = err.message;
  }

  /** Something done with the server while the panel waits; whether it worked. */
  async _do(work) {
    const key = this._key;
    this.working = true;
    this.error = null;
    this.host.requestUpdate();
    try {
      await work(key);
      return key === this._key;
    } catch (err) {
      this._failed(err);
      return false;
    } finally {
      this.working = false;
      this.host.requestUpdate();
    }
  }

  _keep(picture) {
    this.kept = [...this.kept.filter((entry) => entry.floor !== picture.floor), picture];
  }

  /** Takes a photo or screenshot for the floor shown. */
  put(file) {
    return this._do(async (key) => {
      const place = this._place;
      const blob = await prepared(file);
      this._keep(await api.putSitePicture(place, blob));
      await this._take(key, blob, null);
      this.look({ hidden: false });
    });
  }

  /** The other floors that have a picture: one sheet often shows several. */
  get others() {
    return this.kept.filter((picture) => picture.floor !== this._place?.floor).map((picture) => picture.floor).sort((a, b) => a - b);
  }

  /** The picture of another floor for this one too, its corners as a start. */
  copy(floor) {
    return this._do(async (key) => {
      const place = this._place;
      const blob = await api.sitePicture({ ...place, floor });
      this._keep(await api.putSitePicture(place, blob));
      await this._take(key, blob, null);
      const from = this.kept.find((picture) => picture.floor === floor)?.fit;
      if (this.shown) this.shown.start = from ?? null;
      this.look({ hidden: false });
    });
  }

  fit(values) {
    return this._do(async (key) => {
      const picture = await api.fitSitePicture(this._place, values);
      this._keep(picture);
      if (key === this._key && this.shown) this.shown = { ...this.shown, fit: picture.fit, start: null };
    });
  }

  remove() {
    return this._do(async () => {
      const place = this._place;
      await api.deleteSitePicture(place);
      this.kept = this.kept.filter((picture) => picture.floor !== place.floor);
      this._drop();
    });
  }
}

/**
 * Laying a photo of a plan on the house: four points are dragged onto corners of the house in the photo, a
 * sketch tells which is which. A loupe shows the spot under the finger.
 *
 * Events: "fit" {points (shares of the picture), corners (their names)}, "cancel".
 */
class SunflowPlanFit extends LitElement {
  static properties = {
    src: {},
    width: { type: Number },
    height: { type: Number },
    // The house: its outline, and the four corners to mark in order round it, each {key, name, at: [x, z]}
    outline: { attribute: false },
    corners: { attribute: false },
    // Where they were marked before, as shares of the picture; null: not yet
    points: { attribute: false },
    busy: { type: Boolean },
    _points: { state: true },
    _turn: { state: true },
    _flip: { state: true },
    _view: { state: true },
    _size: { state: true },
    _held: { state: true },
  };

  static styles = [uiSheet, css`
    :host { position: absolute; inset: 0; z-index: 5; display: flex; flex-direction: column; background: var(--sf-surface); color: var(--sf-text); font-size: 13px; }
    .top { display: flex; gap: 12px; align-items: center; padding: 10px 12px; border-bottom: 1px solid var(--sf-border); }
    .top h3 { margin: 0 0 2px; font-size: 15px; }
    .top p { margin: 0; color: var(--sf-muted); }
    .top .words { flex: 1; min-width: 0; }
    .sketch { flex: none; width: 92px; height: 74px; }
    .sketch path { fill: var(--sf-primary-bg); stroke: var(--sf-text); stroke-width: 2px; vector-effect: non-scaling-stroke; }
    .sketch circle { fill: var(--sf-primary); }
    .sketch text { font: 700 11px/1 inherit; font-family: inherit; fill: var(--sf-on-primary); text-anchor: middle; }
    .sketch text.side { font-weight: 400; font-size: 9px; fill: var(--sf-muted); }
    .board { position: relative; flex: 1; min-height: 0; overflow: hidden; background: #6d7278; touch-action: none; cursor: grab; user-select: none; -webkit-user-select: none; }
    img { position: absolute; left: 0; top: 0; transform-origin: 0 0; max-width: none; pointer-events: none; -webkit-user-drag: none; }
    svg.lines { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
    svg.lines polygon { fill: var(--sf-primary); fill-opacity: 0.12; stroke: var(--sf-primary); stroke-width: 2.5; }
    svg.lines polygon.wrong { fill: var(--sf-error-text); stroke: var(--sf-error-text); }
    .corner { position: absolute; left: 0; top: 0; width: 44px; height: 44px; margin: -22px 0 0 -22px; padding: 0; border: 0; background: none; cursor: grab; touch-action: none; }
    .corner::before { content: ""; position: absolute; inset: 9px; border-radius: 50%; border: 3px solid var(--sf-primary); box-shadow: 0 0 0 1.5px #ffffff, inset 0 0 0 1.5px #ffffff; }
    .corner::after { content: ""; position: absolute; left: 21px; top: 21px; width: 2px; height: 2px; background: var(--sf-primary); box-shadow: 0 0 0 1px #ffffff; }
    .corner b { position: absolute; left: 32px; top: -4px; min-width: 20px; height: 20px; border-radius: 10px; background: var(--sf-primary); color: var(--sf-on-primary); font-size: 12px; line-height: 20px; box-shadow: 0 0 0 1.5px #ffffff; }
    .corner:focus-visible { outline: 2px solid var(--sf-primary); outline-offset: -4px; border-radius: 50%; }
    .corner.held::before { inset: 4px; }
    .loupe { position: absolute; top: 10px; width: ${LOUPE}px; height: ${LOUPE}px; border-radius: 50%; overflow: hidden; border: 3px solid var(--sf-surface); box-shadow: var(--sf-shadow-md); background: #6d7278; pointer-events: none; }
    .loupe::before, .loupe::after { content: ""; position: absolute; z-index: 1; background: var(--sf-primary); }
    .loupe::before { left: 50%; top: 18%; width: 1.5px; height: 64%; margin-left: -0.75px; }
    .loupe::after { top: 50%; left: 18%; height: 1.5px; width: 64%; margin-top: -0.75px; }
    .bottom { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 8px 12px; border-top: 1px solid var(--sf-border); }
    .bottom .grow { flex: 1; }
    .bottom button { display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 14px; }
    .wrong-text { color: var(--sf-error-text); }
    @media (max-width: 720px) {
      .bottom button { flex: 1; justify-content: center; padding: 0 10px; }
      .bottom .grow { display: none; }
    }
  `];

  constructor() {
    super();
    this._turn = 0;
    this._flip = false;
    this._view = { zoom: 1, x: 0, y: 0 };
    this._size = null;
    this._held = null;
    this._points = null;
    this._drag = null;
    this._fingers = new Map();
  }

  connectedCallback() {
    super.connectedCallback();
    this._watch = new ResizeObserver(() => {
      const board = this.renderRoot.querySelector(".board");
      if (board?.clientWidth) this._size = { width: board.clientWidth, height: board.clientHeight };
    });
    this._watch.observe(this);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._watch.disconnect();
  }

  willUpdate(changed) {
    if (changed.has("points") || changed.has("src")) {
      this._points = this.points ? this.points.map((point) => [...point]) : null;
      this._moved = Boolean(this.points);
    }
    if (this._size && !this._points) this._points = this._start();
  }

  // Where a place in the picture (as shares) is on the board, and back

  get _wide() {
    return this._turn % 2 ? [this.height, this.width] : [this.width, this.height];
  }

  _frame() {
    const [w, h] = this._wide;
    const scale = Math.min((this._size.width - 40) / w, (this._size.height - 40) / h) * this._view.zoom;
    return { w: w * scale, h: h * scale, x: (this._size.width - w * scale) / 2 + this._view.x, y: (this._size.height - h * scale) / 2 + this._view.y, scale };
  }

  _place([u, v]) {
    const { w, h, x, y } = this._frame();
    let [p, q] = [[u, v], [1 - v, u], [1 - u, 1 - v], [v, 1 - u]][this._turn];
    if (this._flip) p = 1 - p;
    return [x + p * w, y + q * h];
  }

  _back([left, top]) {
    const { w, h, x, y } = this._frame();
    let [p, q] = [(left - x) / w, (top - y) / h];
    if (this._flip) p = 1 - p;
    return [[p, q], [q, 1 - p], [1 - p, 1 - q], [1 - q, p]][this._turn];
  }

  /** The house's corners in the middle of the picture as it is turned now: a start to drag from. */
  _start() {
    const [xs, zs] = [this.outline.map(([x]) => x), this.outline.map(([, z]) => z)];
    const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
    const { w, h, x, y } = this._frame();
    const scale = Math.min((w * 0.7) / (x1 - x0), (h * 0.7) / (z1 - z0));
    return this.corners.map(({ at: [px, pz] }) => this._back([x + w / 2 + (px - (x0 + x1) / 2) * scale, y + h / 2 + (pz - (z0 + z1) / 2) * scale]));
  }

  _turned(change) {
    change();
    this._view = { zoom: 1, x: 0, y: 0 };
    // Points already set stay on their spot in the picture
    if (!this._moved) this._points = null;
  }

  _at(event) {
    const box = this.renderRoot.querySelector(".board").getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  }

  _zoom(factor, [px, py]) {
    const { zoom, x, y } = this._view;
    const next = clamp(zoom * factor, 1, MOST_ZOOM);
    const [cx, cy] = [px - this._size.width / 2, py - this._size.height / 2];
    this._view = { zoom: next, x: next === 1 ? 0 : cx - ((cx - x) * next) / zoom, y: next === 1 ? 0 : cy - ((cy - y) * next) / zoom };
  }

  _down(event, index = null) {
    if (event.button > 0) return;
    event.preventDefault();
    event.stopPropagation();
    const board = this.renderRoot.querySelector(".board");
    board.setPointerCapture(event.pointerId);
    const at = this._at(event);
    this._fingers.set(event.pointerId, at);
    if (this._fingers.size > 1) {
      this._drag = null;
      this._held = null;
      this._pinch = null;
      return;
    }
    if (index !== null) {
      // Held where it was taken hold of: the finger does not hide the spot it moves
      const [x, y] = this._place(this._points[index]);
      this._drag = { index, by: [x - at[0], y - at[1]] };
      this._held = index;
      this.renderRoot.querySelectorAll(".corner")[index]?.focus({ preventScroll: true });
    } else this._drag = { from: at, view: this._view };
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
    if (!drag) return;
    if (drag.index === undefined) {
      if (this._view.zoom > 1 && Math.hypot(at[0] - drag.from[0], at[1] - drag.from[1]) > SLOP) this._view = { ...drag.view, x: drag.view.x + at[0] - drag.from[0], y: drag.view.y + at[1] - drag.from[1] };
      return;
    }
    this._set(drag.index, this._back([clamp(at[0] + drag.by[0], 0, this._size.width), clamp(at[1] + drag.by[1], 0, this._size.height)]));
  }

  _set(index, [u, v]) {
    this._moved = true;
    // A corner cut off by the picture's edge may lie a little outside
    this._points = this._points.map((point, at) => (at === index ? [clamp(u, -0.5, 1.5), clamp(v, -0.5, 1.5)] : point));
  }

  _up(event) {
    this._fingers.delete(event.pointerId);
    this._pinch = null;
    if (this._fingers.size) return;
    this._drag = null;
    this._held = null;
  }

  _key(event, index) {
    const step = event.shiftKey ? 10 : 1;
    const by = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
    if (!by) return;
    event.preventDefault();
    event.stopPropagation();
    const [x, y] = this._place(this._points[index]);
    this._set(index, this._back([x + by[0], y + by[1]]));
    this._held = index;
  }

  /** How the picture lies on the board, or enlarged about a place for the loupe. */
  _matrix(about = null) {
    const place = (point) => {
      const [x, y] = this._place(point);
      return about ? [(x - about[0]) * LOUPE_ZOOM + LOUPE / 2 - 3, (y - about[1]) * LOUPE_ZOOM + LOUPE / 2 - 3] : [x, y];
    };
    const edges = [[0, 0], [1, 0], [1, 1], [0, 1]];
    return matrix3d(homography(edges.map(([u, v]) => [u * this.width, v * this.height]), edges.map(place)));
  }

  /** Four corners that go round a shape without crossing: else nothing can be laid on them. */
  get _sound() {
    return roundabout(this._points.map(([u, v]) => [u * this.width, v * this.height]), 1);
  }

  _renderSketch() {
    const [xs, zs] = [this.outline.map(([x]) => x), this.outline.map(([, z]) => z)];
    const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
    const scale = Math.min(62 / (x1 - x0), 44 / (z1 - z0));
    const at = ([x, z]) => [46 + (x - (x0 + x1) / 2) * scale, 32 + (z - (z0 + z1) / 2) * scale];
    return html`<svg class="sketch" viewBox="0 0 92 74" role="img" aria-label=${this.corners.map(({ name }, index) => `${index + 1}: ${name}`).join(", ")}>
      <path d="M${this.outline.map((point) => at(point).map((value) => value.toFixed(1)).join(" ")).join("L")}Z"></path>
      ${this.corners.map((corner, index) => {
        const [x, y] = at(corner.at);
        return svg`<circle cx=${x} cy=${y} r="8"></circle><text x=${x} y=${y + 4}>${index + 1}</text>`;
      })}
      <text class="side" x="46" y="72">${t("vorn (Straße)")}</text></svg>`;
  }

  render() {
    const ready = this._size && this._points;
    const sound = ready ? this._sound : 1;
    // Seen in the picture the corners go round the other way: it lies mirrored, which only a mirrored plan should
    const mirrored = sound !== 0 && sound < 0 !== this._flip;
    const held = this._held === null || !ready ? null : this._place(this._points[this._held]);
    return html`
      <div class="top">
        <div class="words"><h3>${t("Bauplan ausrichten")}</h3>
          <p>${sound === 0
            ? html`<span class="wrong-text" role="alert">${t("Die Punkte liegen über Kreuz. Die kleine Skizze zeigt, welcher Punkt an welche Ecke gehört.")}</span>`
            : mirrored ? html`<span class="wrong-text" role="alert">${t("So liegt der Plan spiegelverkehrt. Sind zwei Punkte vertauscht? Ist der Plan wirklich gespiegelt, drücke „Spiegeln“.")}</span>`
            : t("Ziehe die vier Punkte auf die Außenecken des Hauses im Bild. Die Skizze zeigt, welcher wohin gehört.")}</p></div>
        ${this._renderSketch()}</div>
      <div class="board" @pointerdown=${(event) => this._down(event)} @pointermove=${this._move} @pointerup=${this._up} @pointercancel=${this._up}
        @wheel=${(event) => { event.preventDefault(); if (this._size) this._zoom(Math.exp(-event.deltaY * 0.0015), this._at(event)); }}>
        ${ready ? html`<img src=${this.src} alt="" draggable="false" style="width: ${this.width}px; height: ${this.height}px; transform: ${this._matrix()}" />
          <svg class="lines"><polygon class=${sound === 0 ? "wrong" : ""} points=${this._points.map((point) => this._place(point).map((value) => value.toFixed(1)).join(",")).join(" ")}></polygon></svg>
          ${this._points.map((point, index) => {
            const [x, y] = this._place(point);
            return html`<button class="corner ${this._held === index ? "held" : ""}" style="transform: translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)"
              aria-label=${t("Punkt {number}: {corner}. Pfeiltasten verschieben ihn.", { number: index + 1, corner: this.corners[index].name })}
              @pointerdown=${(event) => this._down(event, index)} @keydown=${(event) => this._key(event, index)} @blur=${() => { if (!this._drag) this._held = null; }}><b>${index + 1}</b></button>`;
          })}
          ${held ? html`<div class="loupe" style=${held[0] < this._size.width / 2 && held[1] < LOUPE * 1.6 ? "right: 10px" : "left: 10px"}>
            <img src=${this.src} alt="" style="width: ${this.width}px; height: ${this.height}px; transform: ${this._matrix(held)}" /></div>` : nothing}` : nothing}</div>
      <div class="bottom">
        <button class="secondary" @click=${() => this._turned(() => { this._turn = (this._turn + 1) % 4; })}>${icon("turnRight", 18)}${t("Drehen")}</button>
        <button class="secondary" aria-pressed=${this._flip} @click=${() => this._turned(() => { this._flip = !this._flip; })}>${icon("mirror", 18)}${t("Spiegeln")}</button>
        <span class="grow"></span>
        <button class="secondary" @click=${() => this.dispatchEvent(new CustomEvent("cancel"))}>${t("Abbrechen")}</button>
        <button class="primary" ?disabled=${!ready || sound === 0 || this.busy} @click=${() => this.dispatchEvent(new CustomEvent("fit", {
          detail: { points: this._points.map((point) => point.map((value) => Math.round(value * 1e5) / 1e5)), corners: this.corners.map(({ key }) => key) },
        }))}>${icon("check", 18)}${t("Passt so")}</button>
      </div>`;
  }
}

customElements.define("sf-plan-fit", SunflowPlanFit);
