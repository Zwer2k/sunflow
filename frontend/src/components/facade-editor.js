import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import { t } from "../lib/i18n.js";
import {
  RISING, autoOpenings, facadeOutline, floorAndSill, floorBase, openingBars, openingBottom, openingOutline, openingRise, openingSize, sticksOut, storeys,
} from "../lib/site/openings.js";

// Steps of dragging (with Alt the fine one), how near an edge of another opening catches, and the smallest opening, in metres
const STEP = 0.05;
const FINE = 0.01;
const CATCH = 0.12;
const SMALLEST = 0.3;
// What the picture shows round the chosen opening when zoomed in
const NEAR = 6;
// A press that moves less than this many pixels only chooses
const SLOP = 4;
const DOUBLE_MS = 400;
const round = (value, step = FINE) => Math.round(Math.round(value / step) * step * 100) / 100;
const path = (points) => `M${points.map(([x, y]) => `${x.toFixed(3)} ${(-y).toFixed(3)}`).join("L")}Z`;

/** A small drawing of an opening, for choosing one. */
export function openingThumb(opening, size = 34) {
  const { width, height } = openingSize(opening);
  const span = Math.max(width, height) * 1.15;
  const door = opening.type === "door" || opening.type === "garage_door";
  return html`<svg class="thumb ${door ? "door" : ""}" width=${size} height=${size} viewBox="${-span / 2} ${-height / 2 - span / 2} ${span} ${span}" aria-hidden="true">
    <path d=${path(openingOutline(opening))}></path>
    ${openingBars(opening).map(([x0, y0, x1, y1]) => svg`<line x1=${x0} y1=${-y0} x2=${x1} y2=${-y1}></line>`)}</svg>`;
}

/**
 * One facade of a building seen from outside, to place its windows and doors: a click chooses one,
 * dragging moves it, its edges size it, the round handle sets the height of a shaped top, and the
 * corners of an own outline can be dragged, added (plus) and removed (double click).
 *
 * Events: "choose" {index}, "change" {index, values} when a drag ends, "adopt" {near: [x, y]} when one
 * of the windows Sunflow placed by itself is clicked, "remove" {index}.
 */
class SunflowFacadeEditor extends LitElement {
  static properties = {
    // The building, or a wing as one (wingOwner), and the facade shown
    owner: { attribute: false },
    side: {},
    // Index of the chosen opening among the owner's openings
    chosen: { attribute: false },
    attached: { type: Boolean },
    _draft: { state: true },
    _guides: { state: true },
    _near: { state: true },
  };

  static styles = css`
    :host { display: block; position: relative; }
    svg { display: block; width: 100%; max-height: 300px; border-radius: 8px; background: var(--sf-surface); border: 1px solid var(--sf-border); touch-action: none; user-select: none; box-sizing: border-box; }
    svg:focus-visible { outline: 2px solid var(--sf-primary); outline-offset: 1px; }
    path, line, circle, rect { vector-effect: non-scaling-stroke; }
    .wall { fill: var(--sf-subtle); stroke: var(--sf-border-strong); stroke-width: 1.5; }
    .floor { stroke: var(--sf-border-strong); stroke-width: 1; stroke-dasharray: 4 4; }
    .opening { cursor: grab; }
    .opening path { fill: #9cc3e6; fill-opacity: 0.75; stroke: var(--sf-text); stroke-width: 1.2; }
    .opening line { stroke: var(--sf-text); stroke-width: 1; pointer-events: none; }
    .opening.door path { fill: #8a6a4e; }
    .opening.auto { cursor: pointer; opacity: 0.45; }
    .opening.out path { stroke: var(--sf-error-text); stroke-width: 2; }
    .opening.chosen path { stroke: var(--sf-primary); stroke-width: 2.5; }
    .handle { fill: var(--sf-surface); stroke: var(--sf-primary); stroke-width: 2; }
    .grip { fill: transparent; }
    .x { cursor: ew-resize; } .y { cursor: ns-resize; } .free { cursor: move; } .add { cursor: copy; opacity: 0.6; }
    .guide { stroke: var(--sf-primary); stroke-width: 1; stroke-dasharray: 3 3; pointer-events: none; }
    text { font-family: inherit; fill: var(--sf-muted); pointer-events: none; }
    button { position: absolute; right: 6px; top: 6px; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); font: inherit; font-size: 11px; cursor: pointer; }
  `;

  constructor() {
    super();
    this.side = "front";
    this.chosen = null;
    this._draft = null;
    this._guides = [];
    this._near = false;
    this._drag = null;
  }

  /** The openings of this facade with their index, the dragged one as it is now. */
  get _list() {
    return (this.owner.openings ?? []).map((opening, index) => ({ index, opening: this._drag?.index === index && this._draft ? this._draft : opening }))
      .filter(({ opening }) => (opening.facade ?? "front") === this.side);
  }

  _emit(name, detail) {
    this.dispatchEvent(new CustomEvent(name, { detail }));
  }

  /** What the picture shows: the whole facade, or the part round the chosen opening. */
  _view() {
    const outline = facadeOutline(this.owner, this.side);
    const chosen = this._near && !this._drag ? this._list.find(({ index }) => index === this.chosen) : null;
    // While dragging the picture stands still
    if (this._drag) return this._shown;
    let [x0, x1, y1] = [Math.min(...outline.map(([x]) => x)), Math.max(...outline.map(([x]) => x)), Math.max(...outline.map(([, y]) => y))];
    let y0 = 0;
    const pad = Math.max(x1 - x0, y1) * 0.05;
    [x0, x1, y0, y1] = [x0 - pad, x1 + pad, y0 - pad, y1 + pad];
    if (chosen) {
      const { width, height } = openingSize(chosen.opening);
      const half = Math.max(NEAR, width * 1.4, height * 1.4) / 2;
      const [x, y] = [chosen.opening.offset ?? 0, openingBottom(this.owner, chosen.opening) + height / 2];
      [x0, x1, y0, y1] = [x - half, x + half, y - half * 0.8, y + half * 0.8];
    }
    // Metres of one pixel, for handles of an even size
    this._shown = { outline, x0, y1, width: x1 - x0, height: y1 - y0, pixel: Math.max((x1 - x0) / (this.clientWidth || 300), (y1 - y0) / 298) };
    return this._shown;
  }

  _point(event) {
    const drawing = this.renderRoot.querySelector("svg");
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(drawing.getScreenCTM().inverse());
    return [point.x, -point.y];
  }

  _down(event, index, part) {
    if (event.button > 0 || this._drag) return;
    event.stopPropagation();
    event.preventDefault();
    const opening = this.owner.openings[index];
    const drawing = this.renderRoot.querySelector("svg");
    drawing.setPointerCapture(event.pointerId);
    drawing.focus();
    this._drag = { index, part, pointer: event.pointerId, from: this._point(event), at: [event.clientX, event.clientY], opening, moved: false };
    if (this.chosen !== index) this._emit("choose", { index });
  }

  _move(event) {
    const drag = this._drag;
    if (!drag || drag.pointer !== event.pointerId) return;
    if (!drag.moved && Math.hypot(event.clientX - drag.at[0], event.clientY - drag.at[1]) < SLOP) return;
    drag.moved = true;
    const [x, y] = this._point(event);
    this._guides = [];
    drag.values = this._dragged(drag, x - drag.from[0], y - drag.from[1], event.altKey);
    this._draft = { ...drag.opening, ...drag.values };
  }

  _up(event) {
    const drag = this._drag;
    if (!drag || drag.pointer !== event.pointerId) return;
    this._drag = null;
    this._draft = null;
    this._guides = [];
    if (event.type !== "pointerup") return;
    if (drag.moved) {
      this._emit("change", { index: drag.index, values: drag.values });
      return;
    }
    // A corner pressed twice goes (a double click never reaches it: the press is captured by the drawing)
    const { points = [] } = drag.opening;
    const again = this._pressed?.part === drag.part && this._pressed.index === drag.index && performance.now() - this._pressed.at < DOUBLE_MS;
    this._pressed = again ? null : { part: drag.part, index: drag.index, at: performance.now() };
    if (again && typeof drag.part === "number" && points.length > 3) {
      this._emit("change", { index: drag.index, values: { points: points.filter((_, at) => at !== drag.part) } });
    }
  }

  /** A place caught by another opening's edge near it, else on the grid; tells the guide line to show. */
  _snap(value, edges, targets, fine, axis) {
    if (!fine) {
      let best = null;
      for (const edge of edges) {
        for (const target of targets) {
          const away = Math.abs(value + edge - target);
          if (away <= CATCH && (!best || away < best.away)) best = { away, value: target - edge, target };
        }
      }
      if (best) {
        this._guides = [...this._guides, [axis, best.target]];
        return round(best.value);
      }
    }
    return round(value, fine ? FINE : STEP);
  }

  /** The settings an opening gets when a part of it was dragged by dx, dy. */
  _dragged({ index, part, opening }, dx, dy, fine) {
    const { width, height } = openingSize(opening);
    const offset = opening.offset ?? 0;
    const bottom = openingBottom(this.owner, opening);
    const others = this._list.filter((entry) => entry.index !== index).map((entry) => {
      const size = openingSize(entry.opening);
      const [middle, low] = [entry.opening.offset ?? 0, openingBottom(this.owner, entry.opening)];
      return { x: [middle - size.width / 2, middle, middle + size.width / 2], y: [low, low + size.height] };
    });
    const xs = [0, ...others.flatMap((other) => other.x)];
    const ys = [...others.flatMap((other) => other.y), ...storeys(this.owner).map((_, floor) => floorBase(this.owner, floor))];
    if (part === "move") {
      const x = this._snap(offset + dx, [-width / 2, 0, width / 2], xs, fine, "x");
      const y = this._snap(Math.max(bottom + dy, floorBase(this.owner, 0)), [0, height], ys, fine, "y");
      return { offset: x, ...floorAndSill(this.owner, y) };
    }
    if (part === "left" || part === "right") {
      const sign = part === "right" ? 1 : -1;
      const fixed = offset - (sign * width) / 2;
      const edge = this._snap(offset + (sign * width) / 2 + dx, [0], xs, fine, "x");
      const size = Math.min(Math.max(sign * (edge - fixed), SMALLEST), 20);
      return { width: round(size), offset: round(fixed + (sign * size) / 2) };
    }
    if (part === "top") return this._sized(opening, this._snap(bottom + height + dy, [0], ys, fine, "y") - bottom);
    if (part === "bottom") {
      const top = bottom + height;
      const low = Math.min(Math.max(this._snap(bottom + dy, [0], ys, fine, "y"), floorBase(this.owner, 0)), top - SMALLEST);
      return { ...this._sized(opening, top - low), ...floorAndSill(this.owner, low) };
    }
    if (part === "rise") return { rise: Math.min(Math.max(round(openingRise(opening) - dy, fine ? FINE : STEP), 0.05), height) };
    // A corner of an own outline, kept within its size
    const points = opening.points.map((point) => [...point]);
    const share = (value) => Math.min(Math.max(Math.round(value * 1000) / 1000, 0), 1);
    const grid = (metres) => round(metres, fine ? FINE : STEP);
    points[part] = [share(grid(points[part][0] * width + dx) / width), share(grid(points[part][1] * height + dy) / height)];
    return { points };
  }

  _sized(opening, height) {
    const size = round(Math.min(Math.max(height, SMALLEST), 10));
    return { height: size, ...(opening.rise > size && { rise: size }) };
  }

  _key(event) {
    const opening = this.owner.openings?.[this.chosen];
    if (!opening || (opening.facade ?? "front") !== this.side) return;
    const step = event.altKey ? FINE : STEP;
    const by = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }[event.key];
    if (by) {
      const bottom = Math.max(openingBottom(this.owner, opening) + by[1], floorBase(this.owner, 0));
      this._emit("change", { index: this.chosen, values: { offset: round((opening.offset ?? 0) + by[0]), ...floorAndSill(this.owner, bottom) } });
    } else if (event.key === "Delete" || event.key === "Backspace") this._emit("remove", { index: this.chosen });
    else return;
    // Not also moving or removing the building
    event.preventDefault();
    event.stopPropagation();
  }

  _renderOpening({ index, opening }) {
    const auto = index === null;
    const door = opening.type === "door" || opening.type === "garage_door";
    const classes = ["opening", auto && "auto", door && "door", index === this.chosen && !auto && "chosen", !auto && sticksOut(this.owner, opening) && "out"].filter(Boolean).join(" ");
    const near = [opening.offset ?? 0, openingBottom(this.owner, opening)];
    return svg`<g class=${classes} transform="translate(${near[0]} ${-near[1]})"
      @pointerdown=${(event) => { if (!auto) this._down(event, index, "move"); }} @click=${() => { if (auto) this._emit("adopt", { near }); }}>
      <path d=${path(openingOutline(opening))}></path>
      ${openingBars(opening).map(([x0, y0, x1, y1]) => svg`<line x1=${x0} y1=${-y0} x2=${x1} y2=${-y1}></line>`)}</g>`;
  }

  /** The handles of the chosen opening; each with a larger invisible grip for fingers. */
  _renderHandles({ index, opening }, pixel) {
    const { width, height } = openingSize(opening);
    const [x, y] = [opening.offset ?? 0, openingBottom(this.owner, opening)];
    const handle = (hx, hy, part, kind, title) => svg`<g class=${kind} transform="translate(${x + hx} ${-(y + hy)})"
      @pointerdown=${(event) => this._down(event, index, part)}>
      <title>${title}</title><circle class="grip" r=${pixel * 13}></circle><circle class="handle" r=${pixel * 5}></circle></g>`;
    const list = [
      handle(-width / 2, height / 2, "left", "x", t("Breite ziehen")), handle(width / 2, height / 2, "right", "x", t("Breite ziehen")),
      handle(0, 0, "bottom", "y", t("Unterkante ziehen")), handle(0, height, "top", "y", t("Oberkante ziehen")),
    ];
    if (RISING.has(opening.shape)) {
      const low = height - openingRise(opening);
      list.push(handle((opening.shape === "slant_right" ? 1 : -1) * (width / 2), low, "rise", "y", t("Höhe der Form oben ziehen")));
    }
    if (opening.shape === "polygon") {
      const points = opening.points ?? [];
      const keep = (next) => this._emit("change", { index, values: { points: next } });
      points.forEach(([px, py], at) => {
        const [nx, ny] = points[(at + 1) % points.length];
        const [mx, my] = [(px + nx) / 2, (py + ny) / 2];
        if (points.length < 16) {
          list.push(svg`<g class="add" transform="translate(${x + (mx - 0.5) * width} ${-(y + my * height)})"
            @pointerdown=${(event) => { event.stopPropagation(); }} @click=${() => keep([...points.slice(0, at + 1), [mx, my], ...points.slice(at + 1)])}>
            <title>${t("Ecke einfügen")}</title><circle class="grip" r=${pixel * 10}></circle><circle class="handle" r=${pixel * 3}></circle></g>`);
        }
      });
      points.forEach(([px, py], at) => list.push(handle((px - 0.5) * width, py * height, at, "free", t("Ecke ziehen; ein Doppelklick entfernt sie"))));
    }
    return list;
  }

  render() {
    if (!this.owner) return nothing;
    const { outline, x0, y1, width, height, pixel } = this._view();
    const list = this._list;
    const chosen = list.find(({ index }) => index === this.chosen);
    const [left, right] = [outline[0][0], outline[1][0]];
    return html`<svg viewBox="${x0} ${-y1} ${width} ${height}" style="aspect-ratio: ${width} / ${height}" tabindex="0" role="group"
        aria-label=${t("Fassade von außen: Fenster anklicken und ziehen")} @keydown=${this._key} @pointermove=${this._move} @pointerup=${this._up} @pointercancel=${this._up}
        @pointerdown=${() => { if (this.chosen !== null) this._emit("choose", { index: null }); }}>
        <path class="wall" d=${path(outline)}></path>
        ${storeys(this.owner).map((_, floor) => {
          const y = floorBase(this.owner, floor);
          return svg`<line class="floor" x1=${left} x2=${right} y1=${-y} y2=${-y}></line>
            <text x=${left + pixel * 4} y=${-y - pixel * 4} font-size=${pixel * 10}>${floor === 0 ? t("EG") : t("{number}. OG", { number: floor })}</text>`;
        })}
        ${autoOpenings(this.owner, this.side, this.attached).map((opening) => this._renderOpening({ index: null, opening }))}
        ${list.filter((entry) => entry !== chosen).map((entry) => this._renderOpening(entry))}
        ${chosen ? this._renderOpening(chosen) : nothing}
        ${this._guides.map(([axis, at]) => (axis === "x" ? svg`<line class="guide" x1=${at} x2=${at} y1=${-y1} y2=${height - y1}></line>` : svg`<line class="guide" x1=${x0} x2=${x0 + width} y1=${-at} y2=${-at}></line>`))}
        ${chosen ? this._renderHandles(chosen, pixel) : nothing}
      </svg>
      ${chosen ? html`<button @click=${() => { this._near = !this._near; }}>${this._near ? t("Ganze Fassade") : t("Näher")}</button>` : nothing}`;
  }
}

customElements.define("sf-facade-editor", SunflowFacadeEditor);
