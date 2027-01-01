import { css, html, nothing, svg } from "../../vendor/lit-all.min.js";
import { metres } from "../lib/site/lengths.js";
import { catches, caught, measurePoint } from "../lib/site/plan-measure.js";
import { along, area, distance, doorWall, forth, heading, labelPlace, middle, reach } from "../lib/site/rooms.js";
import { t } from "../lib/i18n.js";
import { SunflowFloorPlan } from "./floor-plan.js";

// What stands over the drawing at its top and bottom, and the room for the house's own measures round it (pixels)
const BARS = [58, 76];
const AROUND = 44;
// How far from the house its measures are (pixels)
const AWAY = 20;
const LEAST_TEXT = 9;
// From a room's name to the wall below it with the measures between (pixels)
const BELOW = 46;
// How near a measure's point must come to a corner or wall to catch there (pixels): with the mouse, with a finger
const NEAR = { mouse: 9, touch: 20 };
// How far an opening's width stands from its wall (pixels)
const BESIDE = 9;
// From this width on the hint stands in the corner, beside the floors' bar (pixels)
const WIDE = 860;

/**
 * The floor plan to look at only: what the editor draws with the measures of the house, on demand also those of rooms,
 * windows and doors, moved by dragging and zoomed by the wheel or two fingers. Lengths and areas are measured in it by
 * clicks. Nothing in it is chosen or changed, and the keys stay the page's.
 */
class SunflowPlanView extends SunflowFloorPlan {
  static properties = {
    details: { type: Boolean },
    // What clicks measure: "length", "area" or nothing
    measuring: { type: String },
    // Measures taken, the points of the one begun, and where its next would land
    _done: { state: true },
    _points: { state: true },
    _next: { state: true },
  };

  static styles = [SunflowFloorPlan.styles, css`
    :host { position: absolute; inset: 0; display: block; }
    .board { height: 100%; }
    svg.plan { cursor: grab; }
    :host([measuring]) svg.plan { cursor: crosshair; }
    .told { position: absolute; left: 10px; right: 10px; top: 56px; width: fit-content; margin: 0 auto; padding: 5px 12px; border-radius: 999px; background: var(--sf-surface);
      border: 1px solid var(--sf-border); font-size: 12px; text-align: center; pointer-events: none; }
    .told.corner { left: 12px; right: auto; top: 14px; }
    .mark { stroke: var(--sf-warning, #b45309); stroke-width: 2px; vector-effect: non-scaling-stroke; fill: none; }
    .mark.field { fill: color-mix(in srgb, var(--sf-warning, #b45309) 16%, transparent); }
    circle.mark { fill: var(--sf-surface); }
  `];

  constructor() {
    super();
    this.startTool = "pick";
    this._drop();
    this._done = [];
    this._keys = this._pasted = this._dragged = () => {};
    // The photo or scan it was drawn from is not part of it
    this.removeController(this._pictures);
    this._pictures = { show: () => {}, shown: null, hidden: false };
  }

  zoom(factor) {
    this._zoom(factor);
  }

  fit() {
    this._view = null;
  }

  _measure() {
    const { clientWidth: width, clientHeight: height } = this;
    if (width) this._size = { width, height };
  }

  willUpdate(changed) {
    super.willUpdate(changed);
    if (["floor", "measuring"].some((name) => changed.has(name)) || changed.get("object")) {
      this._done = [];
      this._drop();
    }
  }

  /** Give up the measure begun; whether there was one. */
  _drop() {
    const begun = this._points?.length > 0;
    this._points = [];
    this._next = null;
    return begun;
  }

  /** Esc: first the measure begun, then those taken; false when there was nothing to give up. */
  back() {
    if (this._drop()) return true;
    const had = this._done.length > 0;
    this._done = [];
    return had;
  }

  _caughtAt(event) {
    const p = this._at(event);
    const { pixel } = this._shown();
    const near = (NEAR[event.pointerType] ?? NEAR.touch) * pixel;
    // The first corner closes an area, whatever else is near it
    if (this.measuring === "area" && this._points.length > 2 && caught(p, [this._points[0]], near)) return this._points[0];
    if (event.altKey) return p;
    const ends = this._openings.flatMap((entry) => {
      const [into, thick] = [this._deep(entry), this._thick(middle(entry.a, entry.b))];
      return [[entry.a, entry.b], [along(entry.a, into, thick), along(entry.b, into, thick)]];
    });
    return measurePoint(p, catches({ outline: this._outline, rooms: this._clear, openings: ends }), near, this._points.at(-1));
  }

  _hover(_, event) {
    if (this.measuring) this._next = this._caughtAt(event);
  }

  _up(event) {
    const pressed = event.type === "pointerup" && event.button === 0 && this._drag && !this._drag.moved;
    super._up(event);
    if (pressed && this.measuring) this._mark(this._caughtAt(event));
  }

  _mark(point) {
    const points = [...this._points, point];
    const closed = this.measuring === "area" && points.length > 3 && point === points[0];
    if (closed || (this.measuring === "length" && points.length === 2)) {
      if (distance(points[0], points[1]) > 0.005) this._done = [...this._done, { points: closed ? points.slice(0, -1) : points, closed }];
      this._drop();
    } else if (!this._points.length || distance(point, this._points.at(-1)) > 0.005) this._points = points;
  }

  _drawMark({ points, closed }, pixel) {
    const sides = points.slice(closed ? 0 : 1).map((point, index) => (closed ? [point, points[(index + 1) % points.length]] : [points[index], point]));
    const size = Math.abs(area(points));
    return svg`<path class="mark ${closed ? "field" : ""}" d="M${points.map((point) => point.join(" ")).join("L")}${closed ? "Z" : ""}"></path>
      ${points.map(([x, z]) => svg`<circle class="mark" cx=${x} cy=${z} r=${4 * pixel}></circle>`)}
      ${sides.filter(([a, b]) => distance(a, b) > 0.005).map(([a, b]) => this._pill(middle(a, b), `${metres(distance(a, b))} m`, pixel))}
      ${closed ? this._pill(labelPlace(points), `${metres(size)} m²`, pixel) : nothing}`;
  }

  /** Drawn over all else: what was measured, and the measure begun up to the pointer. */
  _drawGhost(pixel) {
    const begun = this._next && this.measuring ? [...this._points, this._next] : this._points;
    return svg`${this._done.map((mark) => this._drawMark(mark, pixel))}${begun.length ? this._drawMark({ points: begun, closed: false }, pixel) : nothing}`;
  }

  /** The front's own word makes way for the widths of its windows. */
  _measuresFront() {
    return Boolean(this.details);
  }

  /** A width beside its opening, along the wall. */
  _besideWall(at, way, width, pixel) {
    const words = metres(width);
    if (width / pixel < words.length * 5.5) return nothing;
    return svg`<text class="small" x=${at[0]} y=${at[1]} dy=${3.5 * pixel} font-size=${10 * pixel} transform="rotate(${Math.abs(way[1]) > Math.abs(way[0]) ? -90 : 0} ${at[0]} ${at[1]})">${words}</text>`;
  }

  _drawWidths(pixel) {
    return svg`${this._openings.map((entry) => this._besideWall(along(middle(entry.a, entry.b), this._deep(entry), -BESIDE * pixel), heading(entry.a, entry.b), distance(entry.a, entry.b), pixel))}
      ${this._plan.doors.map((door) => {
        const wall = doorWall(this._walls, door);
        if (!wall) return nothing;
        const way = forth(heading(wall.a, wall.b));
        // On the side its leaf does not open to
        const side = (door.swing ?? 0) < 2 ? -1 : 1;
        return this._besideWall(along(door.at, [-way[1], way[0]], side * (this._across(wall) / 2 + BESIDE * pixel)), way, door.width, pixel);
      })}`;
  }

  _hit() {
    return null;
  }

  _choose() {}

  _aim() {}

  _rings() {
    return [];
  }

  /** The house's sides: [least, most] across and deep. */
  get _reach() {
    return [0, 1].map((axis) => this._outline.map((p) => p[axis])).map((values) => [Math.min(...values), Math.max(...values)]);
  }

  _shown() {
    if (this._view) return super._shown();
    const { width, height } = this._size;
    const [[x0, x1], [z0, z1]] = this._reach;
    const free = [width - 2 * AROUND, height - BARS[0] - BARS[1] - 2 * AROUND].map((pixels) => Math.max(pixels, 80));
    const pixel = Math.max((x1 - x0) / free[0], (z1 - z0) / free[1]);
    return {
      pixel, width: width * pixel, height: height * pixel,
      x: (x0 + x1 - width * pixel) / 2, z: (z0 + z1 - (height + BARS[0] - BARS[1]) * pixel) / 2,
    };
  }

  /** The measures of the house, behind and at its left as building plans have them. */
  _drawGaps(pixel) {
    const [[x0, x1], [z0, z1]] = this._reach;
    const [x, z] = [x0 - AWAY * pixel, z0 - AWAY * pixel];
    const middle = (z0 + z1) / 2;
    return svg`${this.details ? this._drawWidths(pixel) : nothing}<line class="line" x1=${x0} y1=${z} x2=${x1} y2=${z}></line>${this._pill([(x0 + x1) / 2, z], `${metres(x1 - x0)} m`, pixel)}
      <line class="line" x1=${x} y1=${z0} x2=${x} y2=${z1}></line><g transform="rotate(-90 ${x} ${middle})">${this._pill([x, middle], `${metres(z1 - z0)} m`, pixel)}</g>`;
  }

  /** A room's name and size, and on demand how wide and deep it is where it is a rectangle and there is room to tell. */
  _drawLabel(room, index, pixel) {
    if (!this.details) return super._drawLabel(room, index, pixel);
    const clear = this._clear[index];
    const [[x0, x1], [z0, z1]] = [0, 1].map((axis) => clear.map((p) => p[axis])).map((values) => [Math.min(...values), Math.max(...values)]);
    const at = labelPlace(clear, this._taken);
    const sides = reach(clear, at, [1, 0]) ?? [1, 1];
    const deep = Math.min(...(reach(clear, at, [0, 1]) ?? [0])) / pixel;
    // Filling the rectangle round it, whatever points its outline has on the way
    const square = Math.abs(area(clear)) > (x1 - x0) * (z1 - z0) * 0.99;
    const sized = square && !room.undug && deep >= BELOW ? `${metres(x1 - x0)} × ${metres(z1 - z0)} m` : "";
    // The text is as long as twice the nearer side lets it be
    const size = Math.min(12, (Math.min(...sides) * 2) / pixel / (Math.max(sized.length, 1) * 0.6));
    return svg`${super._drawLabel(room, index, pixel)}${sized && size >= LEAST_TEXT
      ? svg`<text class="small" x=${at[0]} y=${at[1] + 34 * pixel} font-size=${size * pixel}>${sized}</text>` : nothing}`;
  }

  render() {
    return this.object && this._size ? html`<div class="board">${this._renderDrawing()}</div>
      ${this.measuring ? html`<div class="told ${this._size.width < WIDE ? "" : "corner"}" role="status">${this.measuring === "area" ? t("Ecken der Fläche anklicken, zuletzt wieder die erste") : t("Zwei Punkte anklicken; Ecken und Wände fangen")}</div>` : nothing}` : nothing;
  }
}

customElements.define("sf-plan-view", SunflowPlanView);
