import { LitElement, html, svg, css, nothing, repeat } from "../../vendor/lit-all.min.js";
import { t } from "../lib/i18n.js";
import {
  BASEMENT, RISING, autoOpenings, crossings, eavesOf, facadeLength, facadeOutline, floorAndSill, floorBase, floorsOf, isLeaf, lightOutline, openingBars, openingBottom, openingOutline, openingRise, openingSize, placeOn, sticksOut, storeys, stretches, wingOwner,
} from "../lib/site/openings.js";
import { area } from "../lib/site/rooms.js";
import { wellsOn } from "../lib/site/wells.js";

// Steps of dragging (with Alt the fine one), how near an edge of another opening catches, and the smallest opening, in metres
const STEP = 0.05;
const FINE = 0.01;
const CATCH = 0.12;
const SMALLEST = 0.3;
// The largest the model takes, in metres
const WIDEST = 20;
const HIGHEST = 10;
const HIGHEST_SILL = 8;
// What the picture shows round the chosen opening when zoomed in
const NEAR = 6;
// A press that moves less than this many pixels only chooses
const SLOP = 4;
const DOUBLE_MS = 400;
// Radius of a handle and of the invisible grip round it, in pixels
const HANDLE = 5;
const GRIP = 13;
const round = (value, step = FINE) => Math.round(Math.round(value / step) * step * 100) / 100;
const path = (points) => `M${points.map(([x, y]) => `${x.toFixed(3)} ${(-y).toFixed(3)}`).join("L")}Z`;

/** A small drawing of an opening, for choosing one. */
export function openingThumb(opening, size = 34) {
  const { width, height } = openingSize(opening);
  const span = Math.max(width, height) * 1.15;
  const door = isLeaf(opening);
  const glass = door && lightOutline(opening);
  return html`<svg class="thumb ${door ? "door" : ""}" width=${size} height=${size} viewBox="${-span / 2} ${-height / 2 - span / 2} ${span} ${span}" aria-hidden="true">
    <path d=${path(openingOutline(opening))}></path>${glass ? svg`<path class="glass" d=${path(glass)}></path>` : nothing}
    ${openingBars(opening).map(([x0, y0, x1, y1]) => svg`<line x1=${x0} y1=${-y0} x2=${x1} y2=${-y1}></line>`)}</svg>`;
}

export const OPENING_NAMES = { window: t("Fenster"), door: t("Tür"), french_door: t("Terrassentür"), garage_door: t("Tor") };
/** A floor in a few letters; owner: the building it is in, above whose full floors is the attic. */
export const floorShort = (floor, owner) => (floor >= storeys(owner).length ? t("DG") : floor > 0 ? t("{number}. OG", { number: floor }) : floor ? t("UG") : t("EG"));

/** Names told apart where several read the same: counted from the left. place: how far along its facade the one at an index is. */
export function toldApart(names, place) {
  return names.map((name, at) => {
    const alike = [...names.keys()].filter((other) => names[other] === name).sort((a, b) => place(a) - place(b));
    return alike.length < 2 ? name : `${name} (${t("{number}. von links", { number: alike.indexOf(at) + 1 })})`;
  });
}

/** How high the wall of a facade reaches, at its highest between two places along it. */
function wallTop(owner, side, from, to) {
  const outline = facadeOutline(owner, side);
  const end = facadeLength(owner, side) / 2 - 0.01;
  const heights = [from, to].flatMap((x) => crossings(outline, 0, Math.min(Math.max(x, -end), end)).map(([, top]) => top));
  return Math.max(...heights, ...outline.filter(([x]) => x > from && x < to).map(([, y]) => y));
}

/** Where an opening wanted at a place can stand, [offset, lower edge]: in its wall, clear of wings, and no higher than the wall reaches there. */
function standing(owner, opening, x, y) {
  const side = opening.facade ?? "front";
  const { width, height } = openingSize(opening);
  let [offset, bottom] = [x, y];
  // Its floor tells which wings are in the way, its offset how high the wall is: each can change the other once
  for (let turn = 0; turn < 2; turn += 1) {
    offset = placeOn(owner, side, floorAndSill(owner, bottom).floor, width, x);
    bottom = Math.max(Math.min(y, wallTop(owner, side, offset - width / 2, offset + width / 2) - height), floorBase(owner, floorsOf(owner)[0]));
  }
  return [offset, bottom];
}

/** A length as typed, in metres: building plans give windows in centimetres or millimetres, so what is too large in metres was meant in those. */
export function meant(length, most) {
  const size = Math.abs(length);
  const units = size < 10 ? [1] : size < 1000 ? [1, 100, 1000] : [1000];
  return length / (units.find((unit) => size / unit <= most) ?? 1);
}

/** Keeps an opening in its wall after one of its settings was typed: that one takes the nearest value that can be, and its place follows. */
export function keepInWall(owner, opening, key) {
  const side = opening.facade ?? "front";
  const floors = storeys(owner).length;
  const half = facadeLength(owner, side) / 2;
  const within = (value, least, most) => round(Math.min(Math.max(value, least), Math.max(most, least)));
  if (key === "floor") opening.floor = Math.max(Math.min(opening.floor, floors), floorsOf(owner)[0]);
  const free = stretches(owner, side, opening.floor ?? 0).map(([from, to]) => to - from);
  const widest = Math.min(free.length ? Math.max(...free) : half * 2, WIDEST);
  const tallest = Math.min(wallTop(owner, side, -half, half), HIGHEST);
  const most = { offset: half, width: widest, height: tallest, sill: Math.min(tallest, HIGHEST_SILL) }[key];
  if (most && Number.isFinite(opening[key])) opening[key] = meant(opening[key], most);
  if (key === "width" && Number.isFinite(opening.width)) opening.width = within(opening.width, SMALLEST, widest);
  const { width, height } = openingSize(opening);
  const offset = placeOn(owner, side, opening.floor ?? 0, width, opening.offset ?? 0);
  if (Math.abs(offset - (opening.offset ?? 0)) > 0.005) opening.offset = round(offset);
  const top = wallTop(owner, side, offset - width / 2, offset + width / 2);
  // Above the last floor only a gable has room
  if (opening.floor === floors && floorBase(owner, floors) + height > top) opening.floor -= 1;
  const highest = Math.min(Math.max(top - height - floorBase(owner, opening.floor ?? 0), 0), HIGHEST_SILL);
  const { sill } = openingSize(opening);
  if (key === "height" && Number.isFinite(opening.height)) opening.height = within(opening.height, SMALLEST, Math.min(top - openingBottom(owner, opening), HIGHEST));
  else if (sill < 0 || sill > highest) opening.sill = within(sill, 0, highest);
}

/** Whether corners make an outline: none of its edges meets another one, and it encloses something. */
function isOutline(points) {
  const side = ([ax, ay], [bx, by], [cx, cy]) => Math.sign(Math.round(((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) * 1e6));
  const edges = points.map((a, index) => [a, points[(index + 1) % points.length]]);
  const reach = ([a, b], [c, d]) => [0, 1].every((axis) => Math.min(a[axis], b[axis]) <= Math.max(c[axis], d[axis]) && Math.min(c[axis], d[axis]) <= Math.max(a[axis], b[axis]));
  const meet = (one, other) => reach(one, other) && side(...one, other[0]) * side(...one, other[1]) <= 0 && side(...other, one[0]) * side(...other, one[1]) <= 0;
  const apart = edges.every((edge, index) => edges.every((other, at) => at < index + 2 || (!index && at === edges.length - 1) || !meet(edge, other)));
  return apart && Math.abs(area(points)) > 0.05;
}

/**
 * One facade of a building seen from outside, to place its windows and doors: a click chooses one,
 * dragging moves it, its edges size it, the round handle sets the height of a shaped top, and the
 * corners of an own outline can be dragged, added (plus) and removed (double click). By keyboard each
 * is a stop of its own: Enter chooses it, the arrow keys move it, Delete removes it.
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
    // The ground's height before the facade by the place along it and out from it, for a building with a basement
    ground: { attribute: false },
    _draft: { state: true },
    _guides: { state: true },
    _near: { state: true },
  };

  static styles = css`
    :host { display: block; position: relative; }
    svg { display: block; width: 100%; max-height: 300px; border-radius: 8px; background: var(--sf-surface); border: 1px solid var(--sf-border); touch-action: none; user-select: none; box-sizing: border-box; }
    svg:focus-visible { outline: 2px solid var(--sf-primary); outline-offset: 1px; }
    .opening:focus { outline: none; }
    path, line, circle, rect, polygon, polyline { vector-effect: non-scaling-stroke; }
    .wall { fill: var(--sf-subtle); stroke: var(--sf-border-strong); stroke-width: 1.5; }
    .earth { fill: #8a7560; fill-opacity: 0.45; pointer-events: none; }
    .turf { fill: none; stroke: #5a8a3f; stroke-width: 2; pointer-events: none; }
    .well { fill: var(--sf-surface); fill-opacity: 0.8; stroke: var(--sf-border-strong); stroke-width: 1.2; pointer-events: none; }
    .steps { fill: none; stroke: var(--sf-text); stroke-width: 1; pointer-events: none; }
    .floor { stroke: var(--sf-border-strong); stroke-width: 1; stroke-dasharray: 4 4; }
    .wing rect { fill: var(--sf-border); stroke: var(--sf-border-strong); stroke-width: 1; }
    .wing text { text-anchor: middle; }
    .opening { cursor: grab; }
    .opening path { fill: #9cc3e6; fill-opacity: 0.75; stroke: var(--sf-text); stroke-width: 1.2; }
    .opening line { stroke: var(--sf-text); stroke-width: 1; pointer-events: none; }
    .opening.door path { fill: #8a6a4e; }
    .opening.door path.glass { fill: #9cc3e6; fill-opacity: 1; stroke: var(--sf-text); stroke-width: 1; }
    .opening.auto { cursor: pointer; opacity: 0.45; }
    .opening.out path { stroke: var(--sf-error-text); stroke-width: 2; }
    .opening.chosen path { stroke: var(--sf-primary); stroke-width: 2.5; }
    .opening:focus-visible path { stroke: var(--sf-primary); stroke-width: 4.5; }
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

  /** The keys go to the chosen opening, or to the drawing when none is. */
  focusOn(index = this.chosen) {
    (this.renderRoot.querySelector(`[data-index="${index}"]`) ?? this.renderRoot.querySelector("svg"))?.focus({ preventScroll: true });
  }

  /** What the picture shows: the whole facade, or the part round the chosen opening. */
  _view() {
    const outline = facadeOutline(this.owner, this.side);
    const chosen = this._near && !this._drag ? this._list.find(({ index }) => index === this.chosen) : null;
    // While dragging the picture stands still
    if (this._drag) return this._shown;
    let [x0, x1, y1] = [Math.min(...outline.map(([x]) => x)), Math.max(...outline.map(([x]) => x)), Math.max(...outline.map(([, y]) => y))];
    let y0 = Math.min(...outline.map(([, y]) => y));
    for (const { span, levels } of this._wells()) {
      [x0, x1] = [Math.min(x0, span[0]), Math.max(x1, span[1])];
      y1 = Math.max(y1, ...levels);
    }
    const pad = Math.max(x1 - x0, y1 - y0) * 0.05;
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

  /** The light wells and outside stairs before the facade, that of a dragged window where it is now. */
  _wells() {
    if (!this.owner.basement || !this.ground) return [];
    const openings = this._drag && this._draft ? this.owner.openings.map((opening, index) => (index === this._drag.index ? this._draft : opening)) : this.owner.openings;
    return wellsOn({ ...this.owner, openings }, this.side, this.ground);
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
    this.renderRoot.querySelector("svg").setPointerCapture(event.pointerId);
    this.focusOn(index);
    this._drag = { index, part, pointer: event.pointerId, from: this._point(event), at: [event.clientX, event.clientY], opening: this.owner.openings[index], moved: false };
    if (this.chosen !== index) this._emit("choose", { index });
  }

  _move(event) {
    const drag = this._drag;
    if (!drag || drag.pointer !== event.pointerId) return;
    if (!drag.moved && Math.hypot(event.clientX - drag.at[0], event.clientY - drag.at[1]) < SLOP) return;
    // A value typed just before counts: its field gave it on when the press took the keys away
    if (!drag.moved) drag.opening = this.owner.openings[drag.index] ?? drag.opening;
    drag.moved = true;
    const [x, y] = this._point(event);
    this._guides = [];
    drag.values = this._dragged(drag, x - drag.from[0], y - drag.from[1], event.altKey) ?? drag.values;
    this._draft = { ...drag.opening, ...drag.values };
  }

  _letGo() {
    this._drag = null;
    this._draft = null;
    this._guides = [];
  }

  _up(event) {
    const drag = this._drag;
    if (!drag || drag.pointer !== event.pointerId) return;
    this._letGo();
    if (event.type !== "pointerup") return;
    if (drag.moved) {
      if (drag.values) this._emit("change", { index: drag.index, values: drag.values });
      return;
    }
    // A corner pressed twice goes (a double click never reaches it: the press is captured by the drawing)
    const { points = [] } = drag.opening;
    const again = this._pressed?.part === drag.part && this._pressed.index === drag.index && performance.now() - this._pressed.at < DOUBLE_MS;
    this._pressed = again ? null : { part: drag.part, index: drag.index, at: performance.now() };
    const rest = points.filter((_, at) => at !== drag.part);
    if (again && typeof drag.part === "number" && isOutline(rest)) this._emit("change", { index: drag.index, values: { points: rest } });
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

  /** No guide for an edge that the wall's end or a wing keeps away from it. */
  _unguided(axis) {
    this._guides = this._guides.filter(([other]) => other !== axis);
  }

  /** The settings an opening gets when a part of it was dragged by dx, dy; null where that is no outline. */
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
    const ys = [...others.flatMap((other) => other.y), ...floorsOf(this.owner).map((floor) => floorBase(this.owner, floor))];
    if (part === "move") {
      const x = this._snap(offset + dx, [-width / 2, 0, width / 2], xs, fine, "x");
      const y = this._snap(bottom + dy, [0, height], ys, fine, "y");
      const [at, low] = standing(this.owner, opening, x, y);
      if (at !== x) this._unguided("x");
      if (low !== y) this._unguided("y");
      return { offset: round(at), ...floorAndSill(this.owner, low) };
    }
    if (part === "left" || part === "right") {
      const sign = part === "right" ? 1 : -1;
      const fixed = offset - (sign * width) / 2;
      const half = facadeLength(this.owner, this.side) / 2;
      const [from, to] = stretches(this.owner, this.side, opening.floor ?? 0).find(([start, end]) => offset > start && offset < end) ?? [-half, half];
      const wanted = this._snap(offset + (sign * width) / 2 + dx, [0], xs, fine, "x");
      const edge = Math.min(Math.max(wanted, from), to);
      if (edge !== wanted) this._unguided("x");
      const size = Math.min(Math.max(sign * (edge - fixed), SMALLEST), WIDEST);
      return { width: round(size), offset: round(fixed + (sign * size) / 2) };
    }
    if (part === "top") {
      const wanted = this._snap(bottom + height + dy, [0], ys, fine, "y");
      const edge = Math.min(wanted, wallTop(this.owner, this.side, offset - width / 2, offset + width / 2));
      if (edge !== wanted) this._unguided("y");
      return this._sized(opening, edge - bottom);
    }
    if (part === "bottom") {
      const top = bottom + height;
      const low = Math.min(Math.max(this._snap(bottom + dy, [0], ys, fine, "y"), floorBase(this.owner, floorsOf(this.owner)[0])), top - SMALLEST);
      return { ...this._sized(opening, top - low), ...floorAndSill(this.owner, low) };
    }
    if (part === "rise") return { rise: Math.min(Math.max(round(openingRise(opening) - dy, fine ? FINE : STEP), 0.05), height) };
    // A corner of an own outline, kept within its size
    const points = opening.points.map((point) => [...point]);
    const share = (value) => Math.min(Math.max(Math.round(value * 1000) / 1000, 0), 1);
    const grid = (metres) => round(metres, fine ? FINE : STEP);
    points[part] = [share(grid(points[part][0] * width + dx) / width), share(grid(points[part][1] * height + dy) / height)];
    return isOutline(points) || !isOutline(opening.points) ? { points } : null;
  }

  _sized(opening, height) {
    const size = round(Math.min(Math.max(height, SMALLEST), HIGHEST));
    return { height: size, ...(opening.rise > size && { rise: size }) };
  }

  /** Where an opening goes by a step of the arrow keys: sideways it leaps over a wing in its way, down onto one it does not go. */
  _stepped(opening, [dx, dy]) {
    const [x, y] = [opening.offset ?? 0, openingBottom(this.owner, opening)];
    const next = standing(this.owner, opening, x + dx, y + dy);
    const strays = ([offset]) => Math.abs(offset - x) > 0.005;
    if (dy) return strays(next) && !strays(standing(this.owner, opening, x, y)) ? [x, y] : next;
    const onward = (spot) => (round(spot) - x) * Math.sign(dx) > 0.005;
    if (onward(next[0])) return next;
    const { width } = openingSize(opening);
    const beyond = stretches(this.owner, this.side, opening.floor ?? 0).filter(([from, to]) => to - from >= width)
      .map(([from, to]) => (dx > 0 ? from + width / 2 : to - width / 2)).filter(onward);
    return beyond.length ? standing(this.owner, opening, dx > 0 ? Math.min(...beyond) : Math.max(...beyond), y) : next;
  }

  /** The keys of the opening in focus, or of the chosen one; near: the place of one Sunflow put there. */
  _key(event, index, near = null) {
    if (event.key === "Escape" && (this._drag || this.chosen !== null)) {
      // One step back at a time: the pull, then the choice, only then the building's
      event.stopPropagation();
      if (this._drag) this._letGo();
      else this._emit("choose", { index: null });
      return;
    }
    const step = event.altKey ? FINE : STEP;
    const by = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }[event.key];
    const choose = event.key === "Enter" || event.key === " ";
    const remove = event.key === "Delete" || event.key === "Backspace";
    if (!by && !choose && !remove) return;
    // Never the building's, whether one is chosen or not
    event.preventDefault();
    event.stopPropagation();
    if (near && choose) this._emit("adopt", { near });
    const opening = this.owner.openings?.[index];
    if (near || !opening || (opening.facade ?? "front") !== this.side) return;
    // A key held down removes one, not one after the other
    if (remove && !event.repeat) this._emit("remove", { index });
    if (remove) return;
    if (index !== this.chosen) this._emit("choose", { index });
    if (!by) return;
    const [offset, bottom] = this._stepped(opening, by);
    const stays = Math.abs(round(offset) - (opening.offset ?? 0)) < 0.005 && Math.abs(bottom - openingBottom(this.owner, opening)) < 0.005;
    if (!stays) this._emit("change", { index, values: { offset: round(offset), ...floorAndSill(this.owner, bottom) } });
  }

  /** What the openings shown are called: their name, else what they are, and their floor. */
  _names(openings) {
    return toldApart(openings.map((opening) => `${opening.name || OPENING_NAMES[opening.type ?? "window"]}, ${floorShort(opening.floor ?? 0, this.owner)}`), (at) => openings[at].offset ?? 0);
  }

  _renderOpening({ index, opening }, name) {
    const auto = index === null;
    const door = isLeaf(opening);
    const glass = door && lightOutline(opening);
    const chosen = !auto && index === this.chosen;
    const classes = ["opening", auto && "auto", door && "door", chosen && "chosen", !auto && sticksOut(this.owner, opening) && "out"].filter(Boolean).join(" ");
    const near = [opening.offset ?? 0, openingBottom(this.owner, opening)];
    return svg`<g class=${classes} transform="translate(${near[0]} ${-near[1]})" tabindex="0" role="button" aria-label=${name}
      aria-pressed=${auto ? nothing : String(chosen)} data-index=${auto ? nothing : index} @keydown=${(event) => this._key(event, index, auto ? near : null)}
      @pointerdown=${(event) => { if (!auto) this._down(event, index, "move"); }} @click=${() => { if (auto) this._emit("adopt", { near }); }}>
      <path d=${path(openingOutline(opening))}></path>${glass ? svg`<path class="glass" d=${path(glass)}></path>` : nothing}
      ${openingBars(opening).map(([x0, y0, x1, y1]) => svg`<line x1=${x0} y1=${-y0} x2=${x1} y2=${-y1}></line>`)}</g>`;
  }

  /** The ground a basement lies in, with the wells dug into it. */
  _renderGround({ x0, y1, width, height }) {
    if (!this.owner.basement || !this.ground) return nothing;
    const line = Array.from({ length: 41 }, (_, step) => x0 + (width * step) / 40).map((x) => [x, this.ground(x, 0.25)]);
    const drawn = (points) => points.map(([x, y]) => `${x.toFixed(3)},${(-y).toFixed(3)}`).join(" ");
    const low = y1 - height;
    return svg`<polygon class="earth" points=${drawn([...line, [x0 + width, low], [x0, low]])}></polygon><polyline class="turf" points=${drawn(line)}></polyline>
      ${this._wells().map(({ bottom, top, levels, foot, steps, stairs, rise }) => {
        const ends = (ring) => [Math.min(...ring.map(([x]) => x)), Math.max(...ring.map(([x]) => x))];
        const [[a, b], [c, d], level] = [ends(bottom), ends(top), Math.max(...levels)];
        const flight = steps.flatMap(({ ring, top: height }) => {
          const [from, to] = stairs.to === "left" ? ends(ring).reverse() : ends(ring);
          return stairs.to === "out" ? [[from, height], [to, height], [from, height]] : [[from, height - rise], [from, height], [to, height]];
        });
        return svg`<polygon class="well" points=${drawn([[a, foot], [b, foot], [d, level], [c, level]])}></polygon>${flight.length ? svg`<polyline class="steps" points=${drawn(flight)}></polyline>` : nothing}`;
      })}`;
  }

  /** The wings standing against this facade, as they hide it from outside. */
  _renderWings(pixel) {
    return (this.owner.wings ?? []).map((wing, index) => {
      if ((wing.side ?? "right") !== this.side) return nothing;
      const own = wingOwner(this.owner, wing);
      const top = eavesOf(own);
      return svg`<g class="wing"><rect x=${(wing.offset ?? 0) - own.width / 2} y=${-top} width=${own.width} height=${top - (this.owner.basement ? floorBase(own, BASEMENT) : 0)}></rect>
        <text x=${wing.offset ?? 0} y=${pixel * 4 - top / 2} font-size=${pixel * 10}>${wing.name || t("Anbau {number}", { number: index + 1 })}</text></g>`;
    });
  }

  /**
   * The handles of the chosen opening, each with a larger invisible grip for fingers. On a small one they lie
   * further out: at most half the way from an edge to the middle is theirs, the rest moves the opening.
   */
  _renderHandles({ index, opening }, pixel) {
    const { width, height } = openingSize(opening);
    const [x, y] = [opening.offset ?? 0, openingBottom(this.owner, opening)];
    const spot = (hx, hy, radius, kind) => {
      const [dx, dy] = [hx, hy - height / 2];
      const away = Math.hypot(dx, dy);
      const out = away ? Math.max(0, pixel * radius - away / 2) / away : 0;
      return svg`<circle class=${kind} cx=${dx * out} cy=${-dy * out} r=${pixel * radius}></circle>`;
    };
    const handle = (hx, hy, part, kind, title) => svg`<g class=${kind} transform="translate(${x + hx} ${-(y + hy)})"
      @pointerdown=${(event) => this._down(event, index, part)}>
      <title>${title}</title>${spot(hx, hy, GRIP, "grip")}${spot(hx, hy, HANDLE, "handle")}</g>`;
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
        const [hx, hy] = [(mx - 0.5) * width, my * height];
        if (points.length < 16) {
          list.push(svg`<g class="add" transform="translate(${x + hx} ${-(y + hy)})"
            @pointerdown=${(event) => { event.stopPropagation(); }} @click=${() => keep([...points.slice(0, at + 1), [mx, my], ...points.slice(at + 1)])}>
            <title>${t("Ecke einfügen")}</title>${spot(hx, hy, 10, "grip")}${spot(hx, hy, 3, "handle")}</g>`);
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
    const names = this._names(list.map(({ opening }) => opening));
    const auto = autoOpenings(this.owner, this.side, this.attached);
    const autoNames = this._names(auto);
    const chosen = list.find(({ index }) => index === this.chosen);
    const [left, right] = [outline[0][0], outline[1][0]];
    return html`<svg viewBox="${x0} ${-y1} ${width} ${height}" style="aspect-ratio: ${width} / ${height}" tabindex="-1" role="group"
        aria-label=${t("Fassade von außen: Fenster wählen (Klick oder Eingabe) und verschieben (Ziehen oder Pfeiltasten)")} @keydown=${(event) => this._key(event, this.chosen)} @pointermove=${this._move} @pointerup=${this._up} @pointercancel=${this._up}
        @pointerdown=${() => { if (this.chosen !== null) this._emit("choose", { index: null }); }}>
        <path class="wall" d=${path(outline)}></path>
        ${this._renderGround({ x0, y1, width, height })}
        ${this._renderWings(pixel)}
        ${floorsOf(this.owner).map((floor) => {
          const y = floorBase(this.owner, floor);
          return svg`<line class="floor" x1=${left} x2=${right} y1=${-y} y2=${-y}></line>
            <text x=${left + pixel * 4} y=${-y - pixel * 4} font-size=${pixel * 10}>${floorShort(floor, this.owner)}</text>`;
        })}
        ${auto.map((opening, at) => this._renderOpening({ index: null, opening }, autoNames[at]))}
        ${repeat(list, ({ index }) => index, (entry, at) => this._renderOpening(entry, names[at]))}
        ${this._guides.map(([axis, at]) => (axis === "x" ? svg`<line class="guide" x1=${at} x2=${at} y1=${-y1} y2=${height - y1}></line>` : svg`<line class="guide" x1=${x0} x2=${x0 + width} y1=${-at} y2=${-at}></line>`))}
        ${chosen ? this._renderHandles(chosen, pixel) : nothing}
      </svg>
      ${chosen ? html`<button @click=${() => { this._near = !this._near; this.focusOn(); }}>${this._near ? t("Ganze Fassade") : t("Näher")}</button>` : nothing}`;
  }
}

customElements.define("sf-facade-editor", SunflowFacadeEditor);
