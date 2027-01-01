import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import * as THREE from "../../vendor/three/three.module.js";
import {
  buildGround, buildObject, evenGround, footprint, groundNormal, heightAt, placeObject, plotCorners, pointed, shapesGround, siteBounds,
} from "../lib/site/build.js";
import { computeShading } from "../lib/site/shading.js";
import { SHADOW_ONLY, SHADOW_WIRE, buildInterior } from "../lib/site/interior.js";
import { metres } from "../lib/site/lengths.js";
import { atticOf } from "../lib/site/openings.js";
import { partAt, partMeshes } from "../lib/site/parts.js";
import { inside as insideRoom } from "../lib/site/rooms.js";
import { roomLight, roomSun } from "../lib/site/room-light.js";
import { entityValue, isLit, roomStates, roomWords } from "../lib/site/room-states.js";
import { windowLight } from "../lib/site/window-light.js";
import { lightColor, shadeColor } from "../lib/site/palette.js";
import { daylight, moonPosition, season, sceneDirection, sunPosition } from "../lib/site/sun.js";
import { formatPower } from "../lib/format.js";
import { t } from "../lib/i18n.js";

const RAD = Math.PI / 180;
const SNAP = 0.25;
const ROTATE_SNAP = 15;
// The camera's direction (° in the scene, 225 = from the front left) and height over the ground per metre away
const VIEW_AZIMUTH = 225;
// Close enough to place points to a few centimetres
const paneTints = new Map();
/** The glass of a window tinted by its light, one per colour. */
function paneTint(share) {
  const color = lightColor(Math.round(share * 20) / 20);
  if (!paneTints.has(color)) paneTints.set(color, new THREE.MeshBasicMaterial({ color, toneMapped: false }));
  return paneTints.get(color);
}

// The place of a gap's length, filled frame by frame: Lit renders the span and never what is in it
const GAP_TEXT = html`<span class="gap-text"></span>`;

// Objects lying on the ground: no gap is measured to or from them
const COVERING = new Set(["path", "street", "stairs"]);

// What of a site none of its meshes is built from: its brightness, and what only shows inside a house
const NOT_BUILT = new Set(["night_brightness", "day_brightness", "plans", "outer_wall", "outer_walls", "inner_wall"]);

// Narrower than this the signs in rooms say only what matters first (pixels)
const NARROW_INSIDE = 600;

// With only live values changing, shadows follow the sun this often
const SHADOWS_EVERY_MS = 60 * 1000;

// Glass materials the windows are spread over: the finest step of how many are lit
const GLASSES = 12;

/** A small stable hash of a text. */
function paneHash(text) {
  let hash = 2166136261;
  for (let i = 0; i < text.length; i++) hash = Math.imul(hash ^ text.charCodeAt(i), 16777619);
  return hash >>> 0;
}

/** Share of windows lit at a local time, once it is dark: many in the evening, few late at night, some in the early morning. */
function litShare(date) {
  const hour = date.getHours() + date.getMinutes() / 60;
  const between = (from, to, a, b) => a + ((b - a) * (hour - from)) / (to - from);
  if (hour >= 17 && hour < 22) return 0.5;
  if (hour >= 22 && hour < 23.5) return between(22, 23.5, 0.5, 0.08);
  if (hour >= 23.5 || hour < 5) return 0.08;
  if (hour < 7) return between(5, 7, 0.08, 0.35);
  return 0.35;
}

// Pointer travel in px up to which a press counts as a click
// How long the view must rest before the dots are placed again
const VIEW_REST_MS = 180;
/** Zoom per pixel the wheel turns: a usual notch (100) zooms by about 6 %. */
const WHEEL_ZOOM = 0.0006;
const CLICK_SLOP = 5;
// What is chosen of an object
const MARK_TINT = new THREE.MeshBasicMaterial({ color: "#ffd34d", transparent: true, opacity: 0.38, depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
const MARK_LINE = new THREE.LineBasicMaterial({ color: "#ffb300", depthTest: false, transparent: true });
/** A snapping step, a tenth of it while Ctrl (Cmd) is held. */
const fineStep = (event, step) => (event.ctrlKey || event.metaKey ? step / 10 : step);

// How near in px a click must come to an object's corner for a measure to start or end there
const MEASURE_SNAP = 10;
// How near in px the pointer must come to a thin object's outline to pick it over the area below
const PICK_SLOP = 6;
// How deep a thing may be, in metres, to count as one a ray easily misses
const SLIM = 1;
// How many times larger than a small device an area on the ground must look for a click beside the device to mean it
const MUCH_LARGER = 20;
/** How far, in pixels, a plus between two points keeps from them to show. */
const ADD_CLEARANCE = 24;

/** Distance on screen from (x, y) to the piece from p to q. */
function segmentDistance(p, q, x, y) {
  const dx = q.x - p.x;
  const dy = q.y - p.y;
  const t = Math.max(0, Math.min(1, ((x - p.x) * dx + (y - p.y) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(p.x + t * dx - x, p.y + t * dy - y);
}

/** Whether a ray's hit lies on something drawn: not hidden, not there for its shadow alone, not cut away. */
function isSeen({ object, point }) {
  for (let node = object; node; node = node.parent) if (!node.visible) return false;
  const { material } = object;
  return material !== SHADOW_ONLY && material !== SHADOW_WIRE && !(material.clippingPlanes ?? []).some((plane) => plane.distanceToPoint(point) < 0);
}

/** The convex hull of points on screen (monotone chain). */
function hull(points) {
  const sorted = [...points].sort((p, q) => p.x - q.x || p.y - q.y);
  const cross = (o, p, q) => (p.x - o.x) * (q.y - o.y) - (p.y - o.y) * (q.x - o.x);
  const half = (list) => {
    const out = [];
    for (const point of list) {
      while (out.length >= 2 && cross(out[out.length - 2], out[out.length - 1], point) <= 0) out.pop();
      out.push(point);
    }
    out.pop();
    return out;
  };
  return [...half(sorted), ...half([...sorted].reverse())];
}

/** How far a point lies from a convex outline in px: 0 inside. */
function outlineDistance(outline, x, y) {
  if (outline.length < 3) return Infinity;
  let sign = 0;
  let inside = true;
  let nearest = Infinity;
  outline.forEach((p, index) => {
    const q = outline[(index + 1) % outline.length];
    const dx = q.x - p.x;
    const dy = q.y - p.y;
    const side = Math.sign(dx * (y - p.y) - dy * (x - p.x));
    if (side && sign && side !== sign) inside = false;
    if (side) sign = side;
    const t = Math.max(0, Math.min(1, ((x - p.x) * dx + (y - p.y) * dy) / (dx * dx + dy * dy || 1)));
    nearest = Math.min(nearest, Math.hypot(x - p.x - t * dx, y - p.y - t * dy));
  });
  return inside ? 0 : nearest;
}
const MAX_ZOOM = 30;
// Touch: pixels before two fingers decide between tilting and the rest; radians before they turn the view
const TOUCH_DECIDE = 12;
const TOUCH_TURN = 0.17;
const VIEW_TILT = { start: 0.82, inside: 1.5, min: 0.3, max: 2.2, top: 40 };
// Objects whose size is dragged at their edges; a fence only along its length
const RESIZABLE = new Set(["building", "garage", "carport", "balcony", "awning", "obstacle", "path", "street", "fence"]);
const MIN_SIZE = { building: 2, garage: 2, carport: 2, balcony: 0.5, awning: 0.5, obstacle: 0.2, path: 0.3, street: 2, fence: 0.5 };
const length = (value) => `${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m`;
const signed = (value) => `${value > 0 ? "+" : ""}${length(value)}`;
// Colours of the energy by where it comes from or goes
const FLOW = { pv: "#f5c542", battery: "#2ed3c6", import: "#ff5a5a", export: "#3ddc84", vehicle: "#a78bfa", load: "#ff9f43" };
const ACTIVE_W = 20;
// The sky's dome is drawn this much lower than it is wide
const SKY_HEIGHT = 0.6;
// From this width the labels stand in columns at both sides, the scene between them
const COLUMNS_FROM = 640;
const GAP = 6;
// Pixels the floors' bar at the top and the tools at the bottom (two rows on a phone) take from the picture inside
const INSIDE_BARS = [98, 100];
// Moving energy dots are drawn at the site's rate; a still scene only when something changes
const ANIMATION_MS = { smooth: 1000 / 30, calm: 1000 / 12 };

/** Stars as one shadow list: scattered once, the same on every page. */
const STARS = (() => {
  let seed = 7;
  const random = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  return Array.from({ length: 90 }, () => `${Math.round(random() * 2400)}px ${Math.round(random() * 900)}px 0 ${random() < 0.15 ? 1 : 0}px rgba(255,255,255,${(0.4 + random() * 0.6).toFixed(2)})`).join(",");
})();

/** A soft disc for the sun: a bright core and a glow fading out. */
function sunTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const context = canvas.getContext("2d");
  const glow = context.createRadialGradient(64, 64, 0, 64, 64, 64);
  glow.addColorStop(0, "rgba(255, 252, 235, 1)");
  glow.addColorStop(0.22, "rgba(255, 240, 190, 1)");
  glow.addColorStop(0.3, "rgba(255, 214, 120, 0.55)");
  glow.addColorStop(1, "rgba(255, 190, 90, 0)");
  context.fillStyle = glow;
  context.fillRect(0, 0, 128, 128);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

/** The sky's things: the sun's path with a dot each full hour, the sun and the moon; none of them in the way of a click. */
function skyGroup() {
  const group = new THREE.Group();
  const path = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: "#ffd27a", transparent: true, depthWrite: false }));
  const hours = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({ color: "#ffe2a0", size: 4, sizeAttenuation: false, transparent: true, depthWrite: false }));
  const sunDisc = new THREE.Sprite(new THREE.SpriteMaterial({ map: sunTexture(), transparent: true, depthWrite: false, toneMapped: false }));
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const moonMap = new THREE.CanvasTexture(canvas);
  moonMap.colorSpace = THREE.SRGBColorSpace;
  const moonDisc = new THREE.Sprite(new THREE.SpriteMaterial({ map: moonMap, transparent: true, depthWrite: false, toneMapped: false }));
  for (const thing of [path, hours, sunDisc, moonDisc]) thing.raycast = () => {};
  group.add(path, hours, sunDisc, moonDisc);
  return { group, path, hours, sunDisc, moonDisc, moonCanvas: canvas, moonMap, phase: null };
}

/** The moon's disc with its lit part (as seen from the northern half of the earth: waxing lit on the right). */
function paintMoon(sky, moon) {
  const phase = `${Math.round(moon.lit * 40)}|${moon.waxing}`;
  if (sky.phase === phase) return;
  sky.phase = phase;
  const context = sky.moonCanvas.getContext("2d");
  const [size, r] = [64, 26];
  context.clearRect(0, 0, size, size);
  // The dark part faintly, by the earth's light
  context.fillStyle = "rgba(200, 205, 220, 0.18)";
  context.beginPath();
  context.arc(size / 2, size / 2, r, 0, 2 * Math.PI);
  context.fill();
  context.fillStyle = "#f4efd8";
  for (let row = -r; row <= r; row++) {
    const half = Math.sqrt(r * r - row * row);
    // Where the lit part begins on this row: from the edge (new) over the middle (half) to the other edge (full)
    const edge = half * (1 - 2 * moon.lit);
    const [from, to] = moon.waxing ? [edge, half] : [-half, -edge];
    if (to > from) context.fillRect(size / 2 + from, size / 2 + row, to - from, 1);
  }
  sky.moonMap.needsUpdate = true;
}

/**
 * The property as a 3D scene with the live values: buildings, PV on their roofs, battery, grid,
 * wallboxes and consumers, energy flowing between them, light and sky by the sun's position.
 * In editing mode objects are picked and dragged; changes go out as events, the owner keeps the site.
 *
 * Events: "select" {id|null}, "part" {id, part|null} (a click on the selected object: what of it was met, see lib/site/parts.js), "move" {id, x, z}, "rotate" {id, rotation}, "resize" {id, width, depth, x, z},
 * "place" {x, z} (while placing), "corner-move" {index, x, z}, "corner-add" {index, x, z}, "corner-remove" {index} for the
 * plot's outline, and "point-move" {id, index, x, z}, "point-add", "point-remove" for the points of a polygon or line
 * (in the object's own frame), "array-move" {id, wing, index, offset, offset_up} for a block of modules dragged on its
 * surface. While the terrain is edited: "height-add" {x, z, height} (a click on the ground),
 * "height-move" {index, x, z}, "height-set" {index, height} (Shift+drag), "height-remove" {index}; for height lines
 * "hline-move" {line, index, x, z}, "hline-set" {line, height} (Shift+drag), "hline-add" {line, index, x, z}, "hline-remove" {line, index}.
 *
 * Mouse: drag moves (objects while editing, else the view), Shift+drag turns an object, the right
 * button turns and tilts the view, the wheel zooms; two fingers zoom and move the view. A selected
 * object shows handles: its edges to size it, one in front of it to turn it. Alt drags without the grid.
 */

export class SfSiteScene extends LitElement {
  static properties = {
    site: { attribute: false },
    live: { attribute: false },
    planes: { attribute: false },
    location: { attribute: false },
    snow: { type: Boolean },
    // With snow: the forecast planes it lies on (their keys); null: on everything
    snowPlanes: { attribute: false },
    editing: { type: Boolean },
    // A floor of a building looked into: {id, floor}; null: everything from outside
    inside: { attribute: false },
    // Inside: the walls towards the viewer and those between rooms as high as they are, not cut low
    tallWalls: { type: Boolean },
    // Windows in the colour of their light: {id, values: Map of "wing/key" to a share from 0 to 1}; null: their glass
    windowTint: { attribute: false },
    selected: { type: String },
    // The labels with their values left out (while editing, unless asked for)
    hideLabels: { type: Boolean },
    // States of the Home Assistant entities bound to objects, by entity id
    entities: { attribute: false },
    // Home Assistant's areas, as the rooms of a building are connected to them
    areas: { attribute: false },
    // What of the selected object is chosen on its own (see lib/site/parts.js), or null
    part: { attribute: false },
    // Objects chosen besides the selected one: dragged along with it and outlined too
    also: { attribute: false },
    // For trying the light: a moment other than now
    moment: { attribute: false },
    // While editing: the footprint {width, depth} of an object to place with the next click
    placing: { attribute: false },
    // While editing: the plot's corners are dragged instead of objects
    plotEdit: { type: Boolean },
    // While editing: the height points of free terrain are set and dragged
    terrainEdit: { type: Boolean },
    // Two clicks measure between two points (corners of objects snap); nothing is changed
    measuring: { type: Boolean, reflect: true },
    // Grid in metres that moving and sizing snap to; 0 free
    snap: { type: Number },
    grid: { type: Boolean },
    // Trees left out of the picture while editing; what is worked out takes them in all the same
    hideTrees: { type: Boolean },
    // The dashed lines from the labels to their objects
    leaders: { type: Boolean },
    // Climate data of the place (yields per kWp of faces), for the yield estimates of the shading
    climate: { attribute: false },
    // Shade to show on the modules: {arrays: [{object, wing, index, modules, values}]}, a value per module from 0 (none) to 1 (full), null unknown
    shading: { attribute: false },
    _labels: { state: true },
    _handles: { state: true },
  };

  static styles = css`
    :host { display: block; position: relative; overflow: hidden; border-radius: 12px; min-height: 320px; container-type: inline-size;
      background: linear-gradient(var(--sky-top, #0b1020), var(--sky-horizon, #1d2a4a)); touch-action: none; }
    .stars { position: absolute; left: 0; top: 0; width: 1px; height: 1px; border-radius: 50%; pointer-events: none; }
    canvas { display: block; width: 100%; height: 100%; position: absolute; inset: 0; }
    canvas.dots { width: auto; height: auto; inset: auto; left: 0; top: 0; pointer-events: none; }
    .labels { position: absolute; inset: 0; pointer-events: none; }
    .labels[hidden] { display: none; }
    .labels .label { pointer-events: auto; cursor: pointer; user-select: none; }
    .leaders { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
    .leaders line { stroke: rgba(220, 230, 245, 0.55); stroke-width: 1; stroke-dasharray: 3 3; }
    .leaders circle { fill: rgba(235, 242, 255, 0.9); }
    .leaders g.hidden, .leaders[hidden] { display: none; }
    .label { position: absolute; left: 0; top: 0; min-width: 120px; max-width: 200px; padding: 7px 10px 8px;
      border-radius: 10px; background: rgba(15, 22, 38, 0.88); border: 1px solid rgba(255, 255, 255, 0.12);
      color: #e9eef6; font: 12px/1.3 system-ui, sans-serif; will-change: transform;
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.3); }
    .label .title { color: #aab4c4; font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .label .value { font-size: 19px; font-weight: 600; letter-spacing: -0.01em; font-variant-numeric: tabular-nums; }
    .label .sub { display: flex; justify-content: space-between; gap: 8px; color: #aab4c4; font-size: 11px; font-variant-numeric: tabular-nums; }
    .label .bar { height: 4px; border-radius: 2px; background: rgba(255, 255, 255, 0.12); margin: 4px 0 3px; overflow: hidden; }
    .label .bar > span { display: block; height: 100%; border-radius: 2px; }
    .label.hidden { display: none; }
    .label.compact { min-width: 0; padding: 3px 8px; border-radius: 999px; display: flex; gap: 6px; align-items: baseline; }
    .label.compact .value { font-size: 12px; font-weight: 600; }
    .handles { position: absolute; inset: 0; pointer-events: none; }
    .handle { position: absolute; left: 0; top: 0; width: 22px; height: 22px; margin: -11px 0 0 -11px; padding: 0; border-radius: 50%;
      border: 2px solid #1b2330; background: #ffd34d; color: #1b2330; pointer-events: auto; cursor: grab; touch-action: none;
      display: grid; place-items: center; box-shadow: 0 2px 6px rgba(0, 0, 0, 0.35); will-change: transform; }
    .handle:active { cursor: grabbing; }
    .handle svg { width: 14px; height: 14px; }
    .handle.rotate { background: #ffffff; }
    .handle.corner { background: #ffffff; border-color: #0b5cad; width: 18px; height: 18px; margin: -9px 0 0 -9px; }
    .handle.remove { background: #c62828; border-color: #ffffff; color: #ffffff; width: 24px; height: 24px; margin: -12px 0 0 -12px; }
    .handle.active { box-shadow: 0 0 0 3px #ffd34d; }
    .handle.port { background: #2e9e4f; border-color: #ffffff; width: 16px; height: 16px; margin: -8px 0 0 -8px; border-radius: 4px; z-index: 2; }
    .handle.add { background: #0b5cad; border-color: #ffffff; color: #ffffff; width: 18px; height: 18px; margin: -9px 0 0 -9px; opacity: 0.85; cursor: copy; }
    .handle.array { background: #4c9be8; border-color: #ffffff; color: #ffffff; border-radius: 6px; cursor: move; }
    .handle.dim { width: auto; height: 18px; margin: 0; padding: 0 6px; border-radius: 999px; border: 0; background: rgba(15, 22, 38, 0.78); color: #ffffff;
      font: 600 11px/1 system-ui, sans-serif; font-variant-numeric: tabular-nums; white-space: nowrap; pointer-events: none; box-shadow: none; }
    .handle.dim.room { display: grid; gap: 3px; height: auto; padding: 5px 9px; border-radius: 9px; justify-items: center; }
    .handle.dim.room.hidden { display: none; }
    .handle.dim.room span { font-weight: 500; font-size: 10.5px; color: #d5deeb; }
    .handle.dim.room .warn { color: #ffcf70; }
    .handle.height { width: auto; height: 24px; margin: 0; padding: 0 9px; border-radius: 999px; background: #ffffff; border-color: #1a7f37;
      font: 600 12px/1 system-ui, sans-serif; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .handle.height.active { background: #ffd34d; border-color: #7a4f00; color: #1a1a1a; z-index: 2; box-shadow: 0 0 0 4px rgba(255, 211, 77, 0.45), 0 2px 8px rgba(0, 0, 0, 0.4); }
    .handle.hidden { display: none; }
    :host([terrain-edit]) canvas { cursor: crosshair; }
    .outline { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
    .outline polygon { fill: rgba(11, 92, 173, 0.08); stroke: #ffffff; stroke-width: 2; stroke-dasharray: 6 4; }
    .outline line.gap { stroke: #ffd34d; stroke-width: 1.5; stroke-dasharray: 4 3; }
    .handle.gap { background: rgba(70, 52, 0, 0.85); color: #ffe9a6; }
    .outline polyline { fill: none; stroke: #1a7f37; stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; filter: drop-shadow(0 0 2px #ffffff); }
    .outline polyline.active { stroke: #e0a800; }
    .handle.lineheight { width: auto; height: 22px; margin: 0; padding: 0 8px; border-radius: 999px; background: #e9f6ec; border: 2px dashed #1a7f37; color: #14532d;
      font: 600 12px/1 system-ui, sans-serif; font-variant-numeric: tabular-nums; white-space: nowrap; pointer-events: none; }
    .readout { position: absolute; left: 0; top: 0; padding: 3px 8px; border-radius: 999px; background: rgba(15, 22, 38, 0.9); color: #ffffff;
      font: 600 12px/1.3 system-ui, sans-serif; font-variant-numeric: tabular-nums; pointer-events: none; white-space: nowrap; }
    .readout.hidden { display: none; }
    :host([placing]) canvas { cursor: copy; }
    :host([measuring]) canvas { cursor: crosshair; }
    .measure { position: absolute; left: 0; top: 0; padding: 4px 9px; border-radius: 8px; background: rgba(15, 22, 38, 0.92); color: #ffffff;
      border: 1px solid #ffd000; font: 600 13px/1.3 system-ui, sans-serif; font-variant-numeric: tabular-nums; pointer-events: none; white-space: nowrap;
      transform: translate(-50%, -130%); }
    .measure .sub { display: block; font-weight: 400; font-size: 11px; opacity: 0.85; }
    .measure.hidden { display: none; }
    /* Narrow scenes (phones): every label one small line */
    @container (max-width: 560px) {
      .label { min-width: 0; padding: 3px 7px; border-radius: 8px; }
      .label .title { font-size: 10px; }
      .label .value { font-size: 13px; }
      .label .bar, .label .sub { display: none; }
    }
  `;

  constructor() {
    super();
    this.site = null;
    this.live = null;
    this.planes = [];
    this.location = null;
    this.snow = false;
    this.snowPlanes = null;
    this.editing = false;
    this.selected = null;
    this.part = null;
    this.entities = {};
    this.areas = [];
    this._builtOut = {};
    this.also = [];
    this.moment = null;
    this.placing = null;
    this.plotEdit = false;
    this.terrainEdit = false;
    this.snap = SNAP;
    this.grid = false;
    this.leaders = true;
    this.shading = null;
    this.climate = null;
    this._handles = [];
    this._pointers = new Map();
    this._labels = [];
    this._azimuth = VIEW_AZIMUTH;
    this._tilt = VIEW_TILT.start;
    this._zoom = 1;
    this._target = new THREE.Vector3();
    this._objects = new Map();
    this._flows = [];
    this._lookKey = null;
  }

  render() {
    return html`
      <div class="stars" style="box-shadow: ${STARS}"></div>
      <svg class="leaders" ?hidden=${!this.leaders || this.hideLabels || this.inside}>${this._labels.map((label) => svg`<g data-id=${label.id}><line></line><circle r="3"></circle></g>`)}</svg>
      <div class="labels" ?hidden=${this.hideLabels || this.inside}>
        ${this._labels.map((label) => label.compact
          ? html`<div class="label compact" data-id=${label.id} data-side=${label.side ?? "auto"} title=${t("Klicken klappt die Beschriftung auf")}
              @click=${() => this._fold(label.id, false)}><span class="title">${label.title}</span>
              <span class="value" style=${label.color ? `color: ${label.color}` : ""}>${label.value}</span></div>`
          : html`<div class="label" data-id=${label.id} data-side=${label.side ?? "auto"} title=${t("Klicken klappt die Beschriftung ein")}
              @click=${() => this._fold(label.id, true)}>
          <div class="title">${label.title}</div>
          <div class="value" style=${label.color ? `color: ${label.color}` : ""}>${label.value}</div>
          ${label.bar !== undefined && label.bar !== null
            ? html`<div class="bar"><span style="width: ${Math.round(Math.min(Math.max(label.bar, 0), 1) * 100)}%; background: ${label.barColor}"></span></div>`
            : nothing}
          ${label.sub ? html`<div class="sub"><span>${label.sub[0]}</span><span>${label.sub[1] ?? ""}</span></div>` : nothing}
        </div>`)}
      </div>
      ${this.plotEdit && this.editing ? html`<svg class="outline"><polygon></polygon></svg>` : nothing}
      ${this._handles.some((handle) => handle.gap)
        ? html`<svg class="outline">${this._handles.filter((handle) => handle.gap).map((handle) => svg`<line class="gap" data-gap=${handle.gap}></line>`)}</svg>`
        : nothing}
      ${this.terrainEdit && this.editing
        ? html`<svg class="outline">${(this.site?.terrain?.lines ?? []).map((_, index) => svg`<polyline data-line=${index}
            class=${this._activePoint?.startsWith(`hline-${index}-`) ? "active" : ""}></polyline>`)}</svg>`
        : nothing}
      <div class="handles">
        ${this._handles.map((handle) => html`<button class="handle ${handle.type} ${handle.port ? "port" : ""} ${handle.key === this._activePoint ? "active" : ""}" data-key=${handle.key} title=${handle.title} aria-label=${handle.title}
          @pointerdown=${(event) => this._handleDown(event, handle)} @dblclick=${() => this._handleDouble(handle)}>${handle.gap ? GAP_TEXT : handle.text ?? HANDLE_ICONS[handle.icon] ?? nothing}</button>`)}
      </div>
      <div class="readout hidden"></div>
      <div class="measure hidden"></div>
    `;
  }

  firstUpdated() {
    this._renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this._renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this._renderer.shadowMap.enabled = true;
    // Walls cut open to look inside
    this._renderer.localClippingEnabled = true;
    this._renderer.shadowMap.type = THREE.PCFShadowMap;
    // Shadows only change with the scene, the sun or a dragged object, not with the view or the dots
    this._renderer.shadowMap.autoUpdate = false;
    this._renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this._renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderRoot.prepend(this._renderer.domElement);
    this._scene = new THREE.Scene();
    this._camera = new THREE.OrthographicCamera(-10, 10, 10, -10, 0.1, 500);
    this._hemi = new THREE.HemisphereLight("#cfe3ff", "#3a3f2e", 1);
    this._sun = new THREE.DirectionalLight("#fff1d6", 2.4);
    this._sun.castShadow = true;
    this._sun.shadow.mapSize.set(2048, 2048);
    this._sun.shadow.bias = -0.0006;
    this._sun.shadow.normalBias = 0.03;
    this._moon = new THREE.DirectionalLight("#9db4ff", 0.3);
    this._moon.position.set(-30, 40, 20);
    this._scene.add(this._hemi, this._sun, this._sun.target, this._moon);
    this._sky = skyGroup();
    this._scene.add(this._sky.group);
    // Windows share a few glass materials, each lit from its own share of the evening on, so only some glow
    this._glasses = Array.from({ length: GLASSES }, () => new THREE.MeshStandardMaterial({ color: "#28313f", emissive: new THREE.Color("#ffbf66"),
      emissiveIntensity: 0, roughness: 0.25, metalness: 0.1 }));
    this._glass = this._glasses[0];
    // The moving energy dots are drawn on a small canvas of their own over the scene, which stays as it is
    this._dotCanvas = document.createElement("canvas");
    this._dotCanvas.className = "dots";
    this._renderer.domElement.after(this._dotCanvas);
    this._raycaster = new THREE.Raycaster();
    // A new size (the editor's panels, a turned phone) keeps the scale: metres per pixel stay as they were
    this._resize = new ResizeObserver(() => {
      // A house looked into fills the picture whatever its size
      if (this._inner) this._fit();
      else this._around(this._moved ? this._pivot() : { ground: null, unit: this._unit });
    });
    this._resize.observe(this);
    // Out of sight (scrolled away, another tab of the App) nothing is drawn
    this._seen = new IntersectionObserver(([entry]) => {
      this._visible = entry.isIntersecting;
      if (this._visible) this._invalidate(true);
    });
    this._seen.observe(this);
    this._bindPointer();
    this._rebuild();
    this._loop();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    cancelAnimationFrame(this._frame);
    this._resize?.disconnect();
    this._seen?.disconnect();
    this._renderer?.dispose();
  }

  connectedCallback() {
    super.connectedCallback();
    if (this._renderer) this._loop();
  }

  updated(changed) {
    if (!this._renderer) return;
    // A chosen point belongs to what is being edited
    if (changed.has("selected") || changed.has("editing") || changed.has("plotEdit") || changed.has("terrainEdit")) this._setActive(null);
    if (changed.has("measuring")) this._setMeasure([]);
    // Another property opens in its own view, from outside: the house looked into stands on the last one
    const another = changed.has("site") && this.site && this.site.id !== this._viewOf;
    if (another) {
      this._viewOf = this.site.id;
      this._comeOut();
      // The sun's path of the last one is no measure for it, nor is the scale until it is built
      this._sky.path.visible = false;
      this._homeView();
      this._unit = null;
    }
    const reshaped = changed.has("site") && this._siteKey !== this._shapeKey();
    const replanned = changed.has("site") && !reshaped && Boolean(this._inner);
    // The meshes stay, but the light in the rooms is worked out from the rooms and walls as they are now
    if (changed.has("site") && !reshaped) for (const object of this.site?.objects ?? []) this._objects.get(object.id).userData.object = object;
    // Shadows and what hides the energy dots are worked out again only when shapes or the sun can have moved:
    // a new scene, another moment, snow; live values only once a minute, for the sun's slow path
    const shaping = reshaped || replanned || ["inside", "snow", "snowPlanes", "planes", "moment", "entities", "editing", "plotEdit", "terrainEdit", "hideTrees"].some((key) => changed.has(key));
    const sunMoved = changed.has("live") && performance.now() - (this._shadowsAt ?? -Infinity) > SHADOWS_EVERY_MS;
    if (shaping || sunMoved) this._shadowsAt = performance.now();
    this._invalidate(shaping || sunMoved);
    // An awning moved by its cover is drawn anew
    // (also the first time: the states come only after the scene was first built)
    const moved = changed.has("entities") && (this.site?.objects ?? []).some((object) => object.kind === "awning" && this._builtOut[object.id] !== this._out(object));
    if (another || changed.has("inside")) this._enter(another ? null : changed.get("inside"));
    if (moved || reshaped || changed.has("snow") || changed.has("planes") || this._lookKey !== this._currentLookKey()) this._rebuild();
    else if (replanned || changed.has("inside")) this._show();
    else if (changed.has("live") || changed.has("site") || changed.has("moment") || changed.has("shading") || changed.has("windowTint") || changed.has("entities") || changed.has("areas")) this._apply();
    if (changed.has("tallWalls") && this._inner) {
      this._fit();
      this._highlight();
    }
    if (changed.has("hideTrees") || changed.has("editing")) this._showTrees();
    if (this._inner && (changed.has("entities") || changed.has("areas"))) this._highlight();
    if (changed.has("selected") || changed.has("part") || (changed.has("also") && JSON.stringify(changed.get("also") ?? []) !== JSON.stringify(this.also ?? [])) || changed.has("editing") || changed.has("plotEdit") || changed.has("terrainEdit") || changed.has("site")) this._highlight();
    if (changed.has("terrainEdit")) this.toggleAttribute("terrain-edit", this.terrainEdit);
    if (changed.has("placing")) {
      this.toggleAttribute("placing", Boolean(this.placing));
      this._ghost();
    }
    if (changed.has("grid") || changed.has("editing") || changed.has("terrainEdit")) this._gridLines();
  }

  /** The view from above (a plan, the plot's back at the top) or back to the slanted one. */
  view(mode) {
    const pivot = this._moved ? this._pivot() : null;
    if (mode === "top") {
      this._azimuth = 180;
      this._tilt = VIEW_TILT.top;
    } else {
      this._azimuth = this.site?.view?.azimuth ?? VIEW_AZIMUTH;
      this._tilt = this._inner ? VIEW_TILT.inside : this.site?.view?.tilt ?? VIEW_TILT.start;
    }
    if (pivot) this._around(pivot);
    else this._fit();
  }

  /** The view as it is now, to keep as the scene's own (SceneView in config/site.py). */
  currentView() {
    const round = (value, step) => Number((Math.round(value / step) * step).toFixed(2));
    // Moved or nearer than the whole plot: what is in the middle of the view belongs to it
    const middle = this._moved ? this._pivot().ground : null;
    return {
      azimuth: ((round(this._azimuth, 1) % 360) + 360) % 360,
      tilt: Math.min(Math.max(round(this._tilt, 0.01), VIEW_TILT.min), VIEW_TILT.max),
      zoom: Math.min(Math.max(round(this._zoom, 0.01), 0.3), MAX_ZOOM),
      ...(middle ? { x: round(middle.x, 0.1), z: round(middle.z, 0.1) } : {}),
    };
  }

  /** Whether the view shows a part of the plot rather than all of it as it opens. */
  get _moved() {
    return this._target.lengthSq() > 0.01 || this._zoom > 1.05;
  }

  /** What stays in place while the view turns, tilts or zooms: the ground, inside the floor, under a point of the screen (none: the middle). */
  _pivot(event = null) {
    this._camera.updateMatrixWorld();
    const { ray, ground } = this._groundAt(event);
    if (!this._inner) return { ground, unit: this._unit };
    const level = this._inner.position.y + this._inner.userData.base;
    return { ground: ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -level), new THREE.Vector3()), unit: this._unit };
  }

  /** Take over a new direction, tilt or scale (times the pivot's) with the pivot under the point of the screen (none: the middle). */
  _around({ ground, unit }, event = null, scale = 1) {
    this._fit();
    if (unit && this._unit) {
      // The fitted frame changes with the direction; the metres per pixel do not
      this._zoom = Math.min(Math.max((this._zoom * this._unit) / (unit * scale), 0.4), MAX_ZOOM);
      this._fit();
    }
    if (!ground) return;
    this._camera.updateMatrixWorld();
    const now = this._groundAt(event).ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -ground.y), new THREE.Vector3());
    if (!now) return;
    this._target.add(new THREE.Vector3(ground.x - now.x, 0, ground.z - now.z));
    this._fit();
  }

  /** The view for going into a house or out of it: the one from outside is kept for coming back. */
  _enter(before) {
    if (!before && this.inside) {
      this._outside = { azimuth: this._azimuth, tilt: this._tilt, zoom: this._zoom, target: this._target.clone(), unit: this._unit };
      this._tilt = VIEW_TILT.inside;
      this._zoom = 1;
      this._target.set(0, 0, 0);
    } else if (before && !this.inside && this._outside) {
      const { azimuth, tilt, zoom, target, unit } = this._outside;
      Object.assign(this, { _azimuth: azimuth, _tilt: tilt, _zoom: zoom });
      this._target.copy(target);
      this._comeOut();
      // The editor's panels may have made the picture wider or narrower since: its scale stays, not its zoom
      this._around({ ground: null, unit });
    }
  }

  /** The house looked into, or everything from outside, as it is now. */
  _show() {
    this._goIn();
    this._showTrees();
    this._fit();
    this._apply();
    this._highlight();
  }

  /** Back to the scene's own view (or the usual one): its direction, tilt, nearness and place, else the plot in the middle. */
  _homeView() {
    const { x, z } = this.site?.view ?? {};
    this._azimuth = this.site?.view?.azimuth ?? VIEW_AZIMUTH;
    this._tilt = this.site?.view?.tilt ?? VIEW_TILT.start;
    this._target.set(0, 0, 0);
    this._zoom = this.site?.view?.zoom ?? 1;
    if (!this.site || !Number.isFinite(x) || !Number.isFinite(z)) return;
    this._bounds = siteBounds(this.site);
    this._around({ ground: this._onGround(x, z, 0), unit: null });
  }

  get topView() {
    return this._tilt > VIEW_TILT.max;
  }

  /** Turn the view a quarter (+1 clockwise, -1 back) or reset it. */
  turn(step) {
    if (step === 0) {
      this._homeView();
      if (this._inner) {
        this._tilt = VIEW_TILT.inside;
        this._zoom = 1;
        this._target.set(0, 0, 0);
      }
    } else {
      const pivot = this._moved ? this._pivot() : null;
      this._azimuth = Math.round((this._azimuth + step * 90) / 45) * 45;
      if (pivot) {
        this._around(pivot);
        return;
      }
    }
    this._fit();
  }

  /**
   * Which way an arrow key moves an object, as it looks on the screen: per scene axis -1, 0 or 1.
   * Near a diagonal view both axes move, so a step stays on the grid.
   */
  arrowStep(key) {
    const angle = this._azimuth * RAD;
    // Away from the viewer along the ground, and to the right of it
    const up = [-Math.sin(angle), Math.cos(angle)];
    const right = [-Math.cos(angle), -Math.sin(angle)];
    const direction = { ArrowUp: up, ArrowDown: up.map((v) => -v), ArrowRight: right, ArrowLeft: right.map((v) => -v) }[key];
    // Sine of 22.5 degrees: within it of an axis the other one does not move
    return direction.map((v) => (Math.abs(v) < 0.38 ? 0 : Math.sign(v)));
  }

  zoom(factor, event = null) {
    // Around the pointer: the ground under it stays there
    const ground = event && this._pivot(event).ground;
    this._zoom = Math.min(Math.max(this._zoom * factor, 0.4), MAX_ZOOM);
    this._around({ ground, unit: null }, event);
  }

  _now() {
    return this.moment ?? new Date();
  }

  /** What the meshes are built from. */
  _shapeKey() {
    return JSON.stringify(this.site ?? {}, (key, value) => (NOT_BUILT.has(key) ? undefined : value));
  }

  _currentLookKey() {
    const look = this._look();
    return `${look.season}|${look.snow}|${[...(look.snowPlanes ?? [])].join(",")}|${this.site?.quality ?? "high"}`;
  }

  _look() {
    const effects = this.site?.effects ?? {};
    return {
      season: effects.seasons === false ? "summer" : season(this._now(), this.location?.latitude ?? 50),
      snow: effects.snow !== false && this.snow,
      snowPlanes: this.snowPlanes ? new Set(this.snowPlanes) : null,
      glass: this._glass,
    };
  }

  /** Weak devices go without shadows, but not inside: where the sun falls is what one looks there for. */
  get _shadows() {
    return Boolean(this._inner) || (this.site?.quality ?? "high") !== "low";
  }

  /** Shadows and edges by the scene's quality (lower for weak tablets). */
  _quality() {
    const quality = this.site?.quality ?? "high";
    const ratio = Math.min(window.devicePixelRatio, quality === "high" ? 2 : 1);
    // As with the size: setting it empties the picture, also the same one
    if (this._renderer.getPixelRatio() !== ratio) this._renderer.setPixelRatio(ratio);
    this._renderer.shadowMap.enabled = this._shadows;
    const size = quality === "high" ? 2048 : 1024;
    if (this._sun.shadow.mapSize.x !== size) {
      this._sun.shadow.mapSize.set(size, size);
      this._sun.shadow.map?.dispose();
      this._sun.shadow.map = null;
    }
  }

  /** Everything built anew: after a change of the site, the season or snow. */
  _rebuild() {
    this._comeOut();
    for (const child of [...this._scene.children]) {
      if (!child.userData.siteContent) continue;
      this._scene.remove(child);
      // The renderer holds on to what it has drawn until it is told; the materials are kept for the next ones
      child.traverse((part) => { part.geometry?.dispose(); part.dispose?.(); });
    }
    this._objects.clear();
    for (const flow of this._flows) flow.trackMat.dispose();
    this._flows = [];
    this._dotsKey = null;
    this._lookKey = this._currentLookKey();
    this._siteKey = this._shapeKey();
    const site = this.site;
    if (!site) return;
    const look = this._look();
    const ground = buildGround(site, look);
    ground.userData.siteContent = true;
    this._ground = ground;
    this._scene.add(ground);
    this._bounds = siteBounds(site);
    this._gridLines();
    for (const object of site.objects) {
      // An awning out as far as its cover says
      const out = this._out(object);
      this._builtOut[object.id] = out;
      const group = buildObject(out === undefined ? object : { ...object, extension: out }, look, site);
      // Each pane gets a glass by its object and place, so the same windows light up every evening
      let pane = 0;
      group.traverse((child) => {
        if (child.isMesh && child.material === this._glass) child.material = this._glasses[paneHash(`${object.id}#${pane++}`) % GLASSES];
      });
      group.userData.siteContent = true;
      group.userData.object = object;
      this._objects.set(object.id, group);
      this._scene.add(group);
    }
    this._buildFlows();
    this._show();
  }

  /** Everything from outside again: the inside taken away, each thing with its own look. */
  _comeOut() {
    if (this._inner) {
      this._scene.remove(this._inner);
      this._inner.userData.dispose();
      this._inner = null;
    }
    if (this._opened) {
      this._scene.remove(this._opened);
      this._opened.traverse((part) => part.geometry?.dispose());
      this._opened = null;
    }
    if (this._ground) this._ground.visible = true;
    for (const mesh of this._unshaded ?? []) mesh.receiveShadow = true;
    this._unshaded = [];
    for (const [mesh, material, visible] of this._put ?? []) Object.assign(mesh, { material, visible });
    this._put = [];
    this._wells = [];
    this._sky.group.visible = Boolean(this.location);
  }

  /** Shows the floor of `inside`, or everything from outside where none is looked into. */
  _goIn() {
    this._comeOut();
    // The house as it is now: a change of its rooms builds nothing else anew
    const house = this.inside && this.site?.objects.find((object) => object.id === this.inside.id);
    if (house && this._objects.has(house.id)) this._open(house);
    this._quality();
  }

  /** A building opened at the floor of `inside`, everything else reduced to its shadow. */
  _open(house) {
    const group = this._objects.get(house.id);
    this._inner = buildInterior(house, this.inside.floor);
    const { outline, level, shafts } = this._inner.userData;
    // Its path is no part of the picture inside, also for the view fitted next
    this._sky.group.visible = false;
    // What stands in the house itself (a battery in the hall) stays to be seen on the ground floor
    const within = (object) => {
      if (this.inside.floor !== 0 || object.kind === "building") return false;
      const at = group.worldToLocal(new THREE.Vector3(object.x ?? 0, group.position.y, object.z ?? 0));
      return insideRoom(outline, [at.x, at.z]);
    };
    group.updateMatrixWorld(true);
    for (const child of this._scene.children) {
      if (!child.userData.siteContent || child === this._ground || (child.userData.object && child !== group && within(child.userData.object))) continue;
      child.traverse((mesh) => {
        if (!mesh.isMesh && !mesh.isLine && !mesh.isSprite) return;
        // Light wells belong to the ground: where that is seen, so are they
        if (mesh.userData.well && this.inside.floor >= 0) return;
        if (mesh.userData.well && child === group) this._wells.push([mesh, mesh.material]);
        this._put.push([mesh, mesh.material, mesh.visible]);
        // The walls of the house looked into are those of its inside now
        const walls = mesh.userData.body || (mesh.userData.gable && this.inside.floor === atticOf(house));
        if (mesh.isMesh && mesh.castShadow && !(child === group && walls)) mesh.material = mesh.material.wireframe ? SHADOW_WIRE : SHADOW_ONLY;
        else mesh.visible = false;
      });
    }
    this._inner.applyMatrix4(group.matrixWorld);
    level(this._inner.position.y);
    this._scene.add(this._inner);
    // Which walls are towards the viewer is asked before the first picture
    this._inner.updateMatrixWorld(true);
    // Down in the basement the ground would hide what is in it; stairs down need a hole in it
    this._ground.visible = this.inside.floor >= 0 && !shafts.length;
    if (!shafts.length) {
      this._unshade(this._ground);
      return;
    }
    const open = shafts.map(([x0, z0, x1, z1]) => [[x0, z0], [x1, z0], [x1, z1], [x0, z1]].map(([x, z]) => this._inner.localToWorld(new THREE.Vector3(x, 0, z))).map((p) => [p.x, p.z]));
    this._opened = buildGround(this.site, this._look(), open);
    this._scene.add(this._opened);
    this._unshade(this._opened);
  }

  /** Ground around a house looked into, without the shadows of things that are not in the picture; in the rooms they stay. */
  _unshade(ground) {
    ground.traverse((mesh) => {
      if (!mesh.receiveShadow) return;
      mesh.receiveShadow = false;
      this._unshaded.push(mesh);
    });
  }

  /** Seen from the basement its light wells stand before their windows; those towards the viewer would hide the rooms. */
  _turnWells() {
    const eye = this._camera.position;
    for (const [mesh, material] of this._wells ?? []) {
      const place = mesh.parent.getWorldPosition(new THREE.Vector3());
      const out = new THREE.Vector3(0, 0, 1).transformDirection(mesh.parent.matrixWorld);
      const towards = !this.topView && out.dot(eye.clone().sub(place)) > 0;
      Object.assign(mesh, mesh.userData.well.plate || towards ? { material: SHADOW_ONLY, visible: mesh.castShadow } : { material, visible: true });
    }
  }

  /** What the view and the sun's shadows are fitted to: the plot, or the house looked into. */
  _shownBounds() {
    if (!this._inner) return this._bounds ?? siteBounds(this.site);
    const corners = this._inner.userData.outline.map(([x, z]) => this._inner.localToWorld(new THREE.Vector3(x, 0, z)));
    const [xs, zs] = [corners.map(({ x }) => x), corners.map(({ z }) => z)];
    return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs) };
  }

  _hub() {
    const objects = this.site?.objects ?? [];
    return objects.find((o) => o.kind === "building" && o.hub) ?? objects.find((o) => o.kind === "building") ?? null;
  }

  /** Where a line leaves an object: the middle of its side towards the hub, at the ground. */
  _port(object, toward) {
    if (object.port) {
      const group = this._objects.get(object.id);
      const [x, z] = this._portDrag?.id === object.id && !this._portDrag.entry ? [this._portDrag.x, this._portDrag.z] : object.port;
      if (group) {
        const at = group.localToWorld(new THREE.Vector3(x, 0, z));
        return this._onGround(at.x, at.z);
      }
    }
    const { width, depth } = footprint(object);
    const dx = toward.x - object.x;
    const dz = toward.z - object.z;
    if (Math.abs(dx) * depth > Math.abs(dz) * width) return this._onGround(object.x + Math.sign(dx) * (width / 2 + 0.3), object.z);
    return this._onGround(object.x, object.z + Math.sign(dz) * (depth / 2 + 0.3));
  }

  /** A point of an object's own frame, on the ground. */
  _inFrame(object, [x, z]) {
    const group = this._objects.get(object.id);
    if (!group) return null;
    const at = group.localToWorld(new THREE.Vector3(x, 0, z));
    return this._onGround(at.x, at.z);
  }

  /** A point just over the ground at a place. */
  _onGround(x, z, lift = 0.07) {
    return new THREE.Vector3(x, heightAt(this.site, x, z) + lift, z);
  }

  /**
   * A line along the ground from an object to where its energy goes: through the points of its
   * route when it has them, else first along x, then along z. The points it is drawn through, and
   * the nodes it is edited by (the two ends and the route's points).
   */
  _route(object, target) {
    const drag = this._lineDrag?.id === object.id ? this._lineDrag : null;
    const via = (object.route ?? []).map(([x, z], index) => (drag?.index === index ? this._onGround(drag.x, drag.z) : this._onGround(x, z)));
    const from = this._port(object, via[0] ?? target);
    const entry = this._portDrag?.entry && this._portDrag.id === object.id ? [this._portDrag.x, this._portDrag.z] : object.entry;
    const to = (entry && this._inFrame(target, entry)) ?? this._port(target, via.at(-1) ?? object);
    const nodes = [from, ...via, to];
    const corners = via.length ? nodes : [from, this._onGround(to.x, from.z), to];
    const points = corners.filter((p, i, all) => i === 0 || p.distanceTo(all[i - 1]) > 0.05);
    if (!this.site.objects.some(shapesGround)) return { nodes, points };
    // Over raised or sunken areas the line follows the ground metre by metre
    return {
      nodes,
      points: points.flatMap((point, index) => {
        const next = points[index + 1];
        if (!next) return [point];
        const steps = Math.max(1, Math.ceil(Math.hypot(next.x - point.x, next.z - point.z)));
        return Array.from({ length: steps }, (_, step) => this._onGround(point.x + ((next.x - point.x) * step) / steps, point.z + ((next.z - point.z) * step) / steps));
      }),
    };
  }

  /**
   * The energy lines: from each object with energy to where it goes. PV arrays and a battery go to
   * the inverter of their device when the scene shows one, everything else to the house connection.
   */
  _buildFlows() {
    const hub = this._hub();
    if (!hub) return;
    const inverters = new Map(this.site.objects.filter((o) => o.kind === "inverter" && o.device).map((o) => [o.device, o]));
    const planeDevice = new Map(this.planes.map((plane) => [plane.key, plane.device_id]));
    for (const object of this.site.objects) {
      const kind = (object.pv ?? []).some((array) => array.plane && !array.planned && !array.foreign) ? "pv"
        : object.kind === "battery" ? "battery"
        : object.kind === "inverter" ? "inverter"
        : object.kind === "grid" ? "grid"
        : object.kind === "wallbox" ? "vehicle"
        : object.kind === "consumer" ? "load" : null;
      if (!kind) continue;
      const device = kind === "pv" ? planeDevice.get(object.pv.find((array) => array.plane && !array.planned && !array.foreign).plane) : kind === "battery" ? object.device : null;
      const target = (device && inverters.get(device)) || hub;
      // The house's own PV only has a way to go when an inverter of its device stands elsewhere
      if (target.id === object.id || object.id === hub.id && target === hub) continue;
      const { nodes, points } = this._route(object, target);
      const lengths = points.slice(1).map((p, i) => p.distanceTo(points[i]));
      const total = lengths.reduce((s, l) => s + l, 0);
      const group = new THREE.Group();
      group.userData.siteContent = true;
      group.userData.track = true;
      const trackMat = new THREE.MeshBasicMaterial({ color: "#7d8796", transparent: true, opacity: 0.35 });
      points.slice(1).forEach((p, i) => {
        const a = points[i];
        const len = lengths[i];
        const track = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.02, len + 0.12), trackMat);
        track.position.copy(a).add(p).multiplyScalar(0.5);
        track.lookAt(p);
        group.add(track);
      });
      this._scene.add(group);
      const color = FLOW[kind === "grid" ? "import" : kind === "inverter" ? "pv" : kind];
      this._flows.push({ object, kind, target, nodes, points, lengths, total, trackMat, color, count: 0, power: 0, out: true, phase: Math.random() });
    }
  }

  /** Measured power per plane key: from the strings assigned to planes, else the plant split evenly over its planes. */
  _planePower() {
    const power = {};
    const byName = new Map(this.planes.map((p) => [p.name, p.key]));
    for (const plant of this.live?.pv ?? []) {
      const own = this.planes.filter((p) => p.device_id === plant.device_id);
      const named = (plant.strings ?? []).filter((s) => s.plane && byName.has(s.plane));
      if (named.length) {
        for (const string of named) power[byName.get(string.plane)] = (power[byName.get(string.plane)] ?? 0) + Math.max(string.power_w ?? 0, 0);
      } else if (own.length) {
        for (const plane of own) power[plane.key] = Math.max(plant.power_w ?? 0, 0) / own.length;
      }
    }
    return power;
  }

  /** The live values on the meshes and in the labels. */
  _apply() {
    const live = this.live;
    const site = this.site;
    if (!site) return;
    const sun = this.location ? sunPosition(this._now(), this.location.latitude, this.location.longitude) : { elevation: 35, azimuth: 180 };
    const light = daylight(sun);
    this._light(sun, light);
    // A room with a light on in Home Assistant is lit
    for (const { index, room } of this._inner?.userData.labels ?? []) this._inner.userData.lamps.get(index)(isLit(roomStates(room, this.areas, this.entities)));
    const planePower = this._planePower();
    // A plane's power spread over its arrays by their modules
    const planeModules = {};
    for (const group of this._objects.values()) {
      for (const modules of group.userData.arrays ?? []) {
        // Planned modules are not there yet: the measured power belongs to the others
        if (modules.userData.plane && !modules.userData.planned && !modules.userData.foreign) planeModules[modules.userData.plane] = (planeModules[modules.userData.plane] ?? 0) + modules.userData.modules;
      }
    }
    const arrayPower = (modules) => (modules.userData.planned || modules.userData.foreign ? 0
      : (planePower[modules.userData.plane] ?? 0) * (modules.userData.modules / (planeModules[modules.userData.plane] || 1)));
    const consumers = new Map((live?.consumers ?? []).map((c) => [c.device_id, c]));
    const batteries = new Map((live?.batteries ?? []).map((b) => [b.device_id, b]));
    const load = live?.load_w ?? 0;
    const glow = light.windows * (0.35 + 0.9 * Math.min(Math.max(load, 0) / 3000, 1));
    const share = litShare(this._now());
    this._glasses.forEach((glass, index) => { glass.emissiveIntensity = (index + 0.5) / GLASSES < share ? glow : 0; });
    const labels = [];
    const hub = this._hub();
    for (const [id, group] of this._objects) {
      const object = group.userData.object;
      // Someone else's modules only cast shade: no power, no label
      const arrays = (group.userData.arrays ?? []).filter((modules) => !modules.userData.foreign);
      const show = object.labels?.show !== false;
      const side = object.labels?.side ?? "auto";
      let pv = 0;
      for (const modules of arrays) {
        const watts = arrayPower(modules);
        pv += watts;
        // Glowing by the share of the modules' rated power
        modules.userData.material.emissiveIntensity = this._look().snow ? 0 : 1.1 * Math.min(watts / (modules.userData.modules * modules.userData.wp), 1);
      }
      const standing = arrays.filter((modules) => !modules.userData.planned);
      if (standing.length && show) {
        labels.push({ id, side, title: `${object.name ?? ""} · PV`.replace(/^ · /, ""), value: formatPower(pv), color: "#f5c542" });
      } else if (arrays.length && show) {
        // Only planned so far: what is to come instead of a power
        const kwp = arrays.reduce((sum, modules) => sum + modules.userData.modules * modules.userData.wp, 0) / 1000;
        labels.push({ id, side, title: `${object.name ?? ""} · ${t("PV geplant")}`.replace(/^ · /, ""), value: `${kwp.toLocaleString(undefined, { maximumFractionDigits: 2 })} kWp`, color: "#9fb4d8" });
      }
      if (object.kind === "battery") {
        const battery = batteries.get(object.device) ?? live?.batteries?.[0];
        const soc = battery?.soc_pct;
        (group.userData.segments ?? []).forEach((segment, i) => {
          segment.material.emissiveIntensity = soc !== null && soc !== undefined && i < Math.round(soc / 10) ? 1.3 : 0;
        });
        if (show) {
          labels.push({
            id, side, title: object.name ?? t("Speicher"), value: soc === null || soc === undefined ? "–" : `${Math.round(soc)} %`,
            bar: soc === null || soc === undefined ? null : soc / 100, barColor: FLOW.battery,
            sub: battery ? [battery.power_w > ACTIVE_W ? t("lädt") : battery.power_w < -ACTIVE_W ? t("entlädt") : t("ruht"), formatPower(Math.abs(battery.power_w ?? 0), battery.display)] : null,
          });
        }
      }
      if (object.kind === "grid" && show) {
        const watts = live?.grid_w;
        labels.push({
          id, side, title: object.name ?? t("Netz"), value: formatPower(watts, live?.displays?.grid),
          color: watts === null || watts === undefined ? null : watts < -ACTIVE_W ? FLOW.export : watts > ACTIVE_W ? FLOW.import : null,
          sub: [watts > ACTIVE_W ? t("Bezug") : watts < -ACTIVE_W ? t("Einspeisung") : t("ausgeglichen")],
        });
      }
      if (object.kind === "wallbox") {
        const consumer = consumers.get(object.device);
        const charging = (consumer?.power_w ?? 0) > ACTIVE_W;
        const plugged = Boolean(consumer?.connected) || charging;
        if (group.userData.vehicle) group.userData.vehicle.visible = plugged;
        if (group.userData.led) group.userData.led.material.emissive.set(charging ? "#36e07f" : plugged ? "#ff9a2e" : "#000000");
        const level = consumer?.level;
        const percent = level !== null && level !== undefined && consumer?.level_unit === "%";
        if (show) {
          labels.push({
            id, side, title: consumer?.vehicle ?? object.name ?? t("Wallbox"),
            value: percent ? `${Math.round(level)} %` : formatPower(consumer?.power_w ?? 0, consumer?.display),
            bar: percent ? level / 100 : null, barColor: FLOW.vehicle,
            sub: [object.name ?? consumer?.name ?? "", formatPower(consumer?.power_w ?? 0, consumer?.display)],
          });
        }
      }
      if (object.kind === "inverter") {
        const plant = (live?.pv ?? []).find((entry) => entry.device_id === object.device);
        const battery = batteries.get(object.device);
        const watts = plant ? (plant.power_w ?? 0) - (battery?.power_w ?? 0) : null;
        if (group.userData.led) group.userData.led.material.emissiveIntensity = Math.abs(watts ?? 0) > ACTIVE_W ? 1.4 : 0;
        if (show) {
          labels.push({
            id, side, title: object.name ?? plant?.name ?? t("Wechselrichter"), value: watts === null ? "–" : formatPower(Math.abs(watts)), color: FLOW.pv,
            sub: plant ? ["PV", formatPower(Math.max(plant.power_w ?? 0, 0))] : null,
          });
        }
      }
      if (object.kind === "consumer" && show) {
        const consumer = consumers.get(object.device);
        labels.push({ id, side, compact: true, title: object.name ?? consumer?.name ?? "", value: formatPower(consumer?.power_w ?? 0, consumer?.display) });
      }
    }
    // The states of bound Home Assistant entities
    for (const [id, group] of this._objects) {
      const object = group.userData.object;
      const state = object.entity && this.entities?.[object.entity];
      if (!state || object.labels?.show === false) continue;
      labels.push({ id: `${id}#entity`, anchorOf: id, side: object.labels?.side ?? "auto", title: object.name ?? state.name, value: entityValue(state) });
    }
    if (hub && live) {
      labels.push({ id: `${hub.id}#home`, anchorOf: hub.id, offset: -1, title: t("Verbrauch Haus"), value: formatPower(load, live.displays?.load), color: "#8fc1ff" });
    }
    // Folded by a click in this browser, else as the object's label is set
    const folded = this._foldedLabels();
    for (const label of labels) {
      const object = this._objects.get(label.anchorOf ?? label.id.split("#")[0])?.userData.object;
      label.compact = folded[label.id] ?? (object?.labels?.compact || label.compact || false);
    }
    this._labels = labels;
    this._updateFlows(arrayPower, live, batteries, consumers);
    this._tint();
    this._tintWindows();
  }

  /** The trees in the picture or, while editing and asked for, not. */
  _showTrees(shown = !(this.hideTrees && this.editing)) {
    for (const group of this._objects.values()) if (group.userData.object.kind === "tree") group.visible = shown;
  }

  /** Works something out on the closed house, also while one looks inside: it takes in what stands there at once, the rays come later. */
  _closed(compute) {
    const inside = this._inner;
    if (inside) this._comeOut();
    this._showTrees(true);
    const result = compute();
    this._showTrees();
    if (inside) this._show();
    return result;
  }

  /**
   * The shading of every module of the scene as it stands, by rays to the sun for each cell of its
   * path (lib/site/shading.js); progress is called with the share done. Null without a place on earth.
   */
  async computeShading(progress) {
    if (!this.site || !this.location) return null;
    this._scene.updateMatrixWorld(true);
    return this._closed(() => computeShading({ site: this.site, groups: this._objects, ground: this._ground, location: this.location, planes: this.planes, climate: this.climate }, progress));
  }

  /** The light on the windows of a building (lib/site/window-light.js), with its awnings rolled in and out; null without a place on earth. */
  async computeWindowLight(id, progress) {
    if (!this.site || !this.location || !this._objects.has(id)) return null;
    return this._closed(() => windowLight(this._lightScene(id), progress));
  }

  /** The brightness of a building's rooms on a grey day (lib/site/room-light.js), its shutters as far down as told there; null once alive says nobody waits for it. */
  async computeRoomLight(id, shutters, progress, alive) {
    if (!this.site || !this._objects.has(id)) return null;
    return this._closed(() => roomLight({ ...this._lightScene(id), shutters }, progress, alive));
  }

  /** When the sun comes into a room; null without a place on earth, or once nobody waits for it. */
  async computeRoomSun(id, shutters, floor, room, progress, alive) {
    if (!this.site || !this.location || !this._objects.has(id)) return null;
    return this._closed(() => roomSun({ ...this._lightScene(id), shutters }, floor, room, progress, alive));
  }

  /** The scene as light is worked out in it, for a building's windows and rooms. */
  _lightScene(id) {
    this._scene.updateMatrixWorld(true);
    const rolled = (extension) => this.site.objects.filter((object) => object.kind === "awning").map((object) => {
      const group = buildObject({ ...object, extension }, this._look(), this.site);
      group.userData.object = object;
      return group;
    });
    return { site: this.site, groups: this._objects, ground: this._ground, location: this.location, id, awnings: { in: rolled(0), out: rolled(1) } };
  }

  /** The windows in the colour of their light where it is asked for, else their glass. */
  _tintWindows() {
    for (const [id, group] of this._objects) {
      group.traverse((child) => {
        const pane = child.userData.pane;
        if (!pane) return;
        const share = this.windowTint?.id === id ? this.windowTint.values.get(`${pane.wing ?? ""}/${pane.key}`) : undefined;
        pane.glass ??= child.material;
        child.material = share === undefined ? pane.glass : paneTint(share);
      });
    }
  }

  /** With shade to show: every module in the colour of its value, light for none to dark for full, grey where nothing is known. */
  _tint() {
    const color = new THREE.Color();
    for (const [id, group] of this._objects) {
      for (const modules of group.userData.arrays ?? []) {
        const found = this.shading?.arrays.find((array) => array.object === id && (array.wing ?? null) === (modules.userData.wing ?? null)
          && array.index === modules.userData.array && array.modules === modules.count);
        // Their own one: while looking inside they wear their shadow's
        const { material } = modules.userData;
        if (found) {
          // The cells' own colour, grid and glow would hide the tint
          modules.userData.shown ??= { color: material.color.clone(), map: material.map };
          material.color.set("#ffffff");
          material.map = null;
          material.emissiveIntensity = 0;
          for (let index = 0; index < modules.count; index++) {
            const value = found.values[index];
            modules.setColorAt(index, value === null ? color.set(SHADE_UNKNOWN) : color.set(shadeColor(value)));
          }
          modules.instanceColor.needsUpdate = true;
          material.needsUpdate = true;
        } else if (modules.userData.shown) {
          material.color.copy(modules.userData.shown.color);
          material.map = modules.userData.shown.map;
          material.needsUpdate = true;
          modules.userData.shown = null;
          for (let index = 0; index < modules.count; index++) modules.setColorAt(index, color.set("#ffffff"));
          modules.instanceColor.needsUpdate = true;
        }
      }
    }
    this._invalidate();
  }

  _updateFlows(arrayPower, live, batteries, consumers) {
    for (const flow of this._flows) {
      const object = flow.object;
      let power = 0;
      let out = true;
      let color = FLOW[flow.kind];
      if (flow.kind === "pv") {
        power = (this._objects.get(object.id)?.userData.arrays ?? []).reduce((sum, modules) => sum + arrayPower(modules), 0);
      } else if (flow.kind === "battery") {
        const battery = batteries.get(object.device) ?? live?.batteries?.[0];
        power = Math.abs(battery?.power_w ?? 0);
        // Charging flows from the house to the battery
        out = (battery?.power_w ?? 0) < 0;
      } else if (flow.kind === "inverter") {
        // What leaves the inverter on its AC side: the PV of its device less what its battery takes
        const plant = (live?.pv ?? []).find((entry) => entry.device_id === object.device);
        const battery = batteries.get(object.device);
        const watts = (plant?.power_w ?? 0) - (battery?.power_w ?? 0);
        power = Math.abs(watts);
        out = watts > 0;
      } else if (flow.kind === "grid") {
        const watts = live?.grid_w ?? 0;
        power = Math.abs(watts);
        out = watts > 0;
        color = watts > 0 ? FLOW.import : FLOW.export;
      } else {
        power = Math.max(consumers.get(object.device)?.power_w ?? 0, 0);
        out = false;
      }
      flow.power = power > ACTIVE_W ? power : 0;
      flow.out = out;
      flow.color = color;
      // Without motion the line itself tells where energy flows
      const still = (this.site?.effects?.flow ?? "smooth") === "off";
      flow.trackMat.color.set(flow.power ? color : "#7d8796");
      flow.trackMat.opacity = flow.power ? (still ? 0.85 : 0.45) : 0.25;
      flow.count = flow.power && !still ? Math.min(2 + Math.round(flow.power / 800), 8) : 0;
    }
  }

  /** Sun, moon and sky for the sun's position. */
  _light(sun, light) {
    this.style.setProperty("--sky-top", light.sky.top);
    this.style.setProperty("--sky-horizon", light.sky.horizon);
    const stars = this.renderRoot.querySelector(".stars");
    const starry = this.site?.effects?.stars === false ? 0 : light.stars;
    if (stars) stars.style.opacity = String(starry);
    const direction = sceneDirection(sun.azimuth, this.site?.north ?? 0);
    const up = Math.tan(Math.max(sun.elevation, 2) * RAD);
    const bounds = this._shownBounds();
    const centre = this._onGround((bounds.minX + bounds.maxX) / 2, (bounds.minZ + bounds.maxZ) / 2, 0);
    this._sun.position.set(centre.x + direction.x * 60, centre.y + up * 60, centre.z + direction.z * 60);
    this._sun.target.position.copy(centre);
    this._sun.intensity = 2.6 * light.day;
    this._sun.color.set(light.glow > 0.3 ? "#ffd0a0" : "#fff1d6");
    this._sun.castShadow = light.day > 0.05 && this._shadows;
    // The owner's brightness: night 0..1 (0.5 by default), day 0.4..1.3 (1 as computed)
    const night = this.site?.night_brightness ?? 0.5;
    const dayBrightness = this.site?.day_brightness ?? 1;
    this._hemi.intensity = (0.5 + 1.6 * night) * (1 - light.day) + 1.6 * light.day;
    this._hemi.color.set(light.day > 0.5 ? "#d6e8ff" : "#8a9ad0");
    this._moon.intensity = (0.5 + 1.8 * night) * light.stars;
    this._renderer.toneMappingExposure = (0.8 + 1.2 * night) * (1 - light.day) + dayBrightness * light.day;
    const span = Math.hypot(bounds.maxX - bounds.minX, bounds.maxZ - bounds.minZ) / 2 + 6;
    const cam = this._sun.shadow.camera;
    cam.left = -span;
    cam.right = span;
    cam.top = span;
    cam.bottom = -span;
    cam.far = 60 * Math.hypot(1, up) + span + 20;
    cam.updateProjectionMatrix();
    this._showSky(sun, light, centre, span, starry);
  }

  /** The sun's path of the day over the plot with its hours, the sun on it and the moon: directions at a glance. */
  _showSky(sun, light, centre, span, starry) {
    const { group, path, hours, sunDisc, moonDisc } = this._sky;
    const location = this.location;
    group.visible = Boolean(location) && !this._inner;
    if (!group.visible) return;
    const north = this.site?.north ?? 0;
    const radius = span;
    const place = (target, { azimuth, elevation }) => {
      const direction = sceneDirection(azimuth, north);
      const flat = Math.cos(elevation * RAD) * radius;
      // Lower than a true dome, so the summer's high path stays in the picture
      return target.set(centre.x + direction.x * flat, centre.y + Math.sin(elevation * RAD) * radius * SKY_HEIGHT, centre.z + direction.z * flat);
    };
    const showPath = this.site?.effects?.sun_path !== false;
    path.visible = showPath;
    hours.visible = showPath;
    // The path is built once a day, place and size
    const moment = this._now();
    const day = new Date(moment);
    day.setHours(0, 0, 0, 0);
    const key = `${day.getTime()}|${location.latitude}|${location.longitude}|${north}|${radius.toFixed(1)}|${centre.y.toFixed(1)}|${showPath}`;
    if (this._skyKey !== key) {
      this._skyKey = key;
      const points = [];
      const marks = [];
      for (let minute = 0; minute <= 1440; minute += 5) {
        const position = sunPosition(new Date(day.getTime() + minute * 60_000), location.latitude, location.longitude);
        if (position.elevation < 0) continue;
        points.push(place(new THREE.Vector3(), position));
        if (minute % 60 === 0) marks.push(points.at(-1).clone());
      }
      path.geometry.dispose();
      path.geometry = new THREE.BufferGeometry().setFromPoints(points);
      hours.geometry.dispose();
      hours.geometry = new THREE.BufferGeometry().setFromPoints(marks);
      // The frame takes the new path in
      if (showPath) this._fit();
    }
    path.material.opacity = 0.25 + 0.4 * light.day;
    hours.material.opacity = 0.35 + 0.5 * light.day;
    sunDisc.visible = sun.elevation > -1;
    place(sunDisc.position, { azimuth: sun.azimuth, elevation: Math.max(sun.elevation, 0) });
    sunDisc.scale.setScalar(radius * 0.14);
    const moon = moonPosition(moment, location.latitude, location.longitude);
    // With the stars: at night, and paler by day
    moonDisc.visible = moon.elevation > -1 && this.site?.effects?.stars !== false;
    if (moonDisc.visible) {
      place(moonDisc.position, { azimuth: moon.azimuth, elevation: Math.max(moon.elevation, 0) });
      moonDisc.scale.setScalar(radius * 0.08);
      moonDisc.material.opacity = 0.45 + 0.55 * Math.max(starry, 1 - light.day);
      paintMoon(this._sky, moon);
      this._moon.position.copy(moonDisc.position);
    }
  }

  /** What belongs in the picture, as places in the world: the plot with room for roofs and labels and the sun's path, or the house looked into. */
  _framed({ minX, maxX, minZ, maxZ }) {
    if (this._inner) {
      const { outline, base } = this._inner.userData;
      return outline.flatMap(([x, z]) => [base, base + 2.5].map((y) => this._inner.localToWorld(new THREE.Vector3(x, y, z))));
    }
    const corners = [minX - 1.5, maxX + 1.5].flatMap((x) => [minZ - 1.5, maxZ + 1.5].flatMap((z) => [-1, 9].map((y) => new THREE.Vector3(x, heightAt(this.site, x, z) + y, z))));
    const { path, group } = this._sky;
    const points = path.visible && group.visible ? path.geometry.attributes.position : null;
    for (let at = 0; points && at < points.count; at += 6) corners.push(new THREE.Vector3().fromBufferAttribute(points, at));
    return corners;
  }

  /** Camera from the front left (turned by quarter turns), the plot and what stands around it in view. */
  _fit() {
    if (!this._renderer) return;
    const width = this.clientWidth || 600;
    const height = this.clientHeight || 400;
    // Setting the size empties the picture, also the same one
    const size = this._renderer.getSize(new THREE.Vector2());
    if (size.x !== width || size.y !== height) this._renderer.setSize(width, height, false);
    const angle = this._azimuth * RAD;
    const offset = new THREE.Vector3(Math.sin(angle), this._tilt, -Math.cos(angle)).normalize().multiplyScalar(160);
    const bounds = this._shownBounds();
    const centre = this._onGround((bounds.minX + bounds.maxX) / 2, (bounds.minZ + bounds.maxZ) / 2, 0);
    // Everything in view, in the camera's frame
    const camera = this._camera;
    camera.position.copy(centre).add(offset);
    camera.lookAt(centre);
    camera.updateMatrixWorld();
    const frame = new THREE.Box3();
    for (const place of this._framed(bounds)) frame.expandByPoint(place.applyMatrix4(camera.matrixWorldInverse));
    // Walls towards the viewer are cut low
    this._inner?.userData.turn(this.topView ? null : this._viewerIn(), this.tallWalls);
    if (this.topView !== this._toldTop) {
      this._toldTop = this.topView;
      if (this._inner) this._highlight();
      this.dispatchEvent(new CustomEvent("top", { detail: this.topView }));
    }
    this._turnWells();
    // Room for the label columns at both sides; inside there are none, but bars over the picture
    const side = width >= COLUMNS_FROM && !this._inner ? Math.min(210, width * 0.2) : 0;
    const [above, below] = this._inner ? INSIDE_BARS.map((pixels) => Math.min(pixels, height / 4)) : [0, 0];
    const free = height - above - below;
    const aspect = (width - 2 * side) / free;
    // A little room around it; the frame centred on the middle height, and on the plot's middle or that of the house as it is seen
    const across = this._inner ? (frame.min.x + frame.max.x) / 2 : 0;
    const middle = (frame.min.y + frame.max.y) / 2;
    let halfX = Math.max(frame.max.x - across, across - frame.min.x) * 1.06;
    let halfY = ((frame.max.y - frame.min.y) / 2) * 1.06;
    if (halfX / halfY > aspect) halfY = halfX / aspect;
    else halfX = halfY * aspect;
    halfX *= width / (width - 2 * side);
    const pixel = (2 * halfY) / free;
    camera.position.copy(centre).add(this._target).add(offset);
    camera.lookAt(centre.clone().add(this._target));
    this._camera.left = across - halfX;
    this._camera.right = across + halfX;
    // Narrow: the labels take the top in rows, the plot moves down below them
    this._camera.top = middle + halfY * (side || this._inner ? 1 : 1.45) + above * pixel;
    this._camera.bottom = middle - halfY - below * pixel;
    this._camera.far = 700;
    this._camera.zoom = this._zoom;
    this._camera.updateProjectionMatrix();
    this._unit = this.clientHeight ? (this._camera.top - this._camera.bottom) / this._zoom / this.clientHeight : null;
    this._viewChanged = performance.now();
    this._invalidate();
  }

  /** The direction from the house looked into to the viewer, in the house's own frame as [x, z]. */
  _viewerIn() {
    const angle = this._azimuth * RAD;
    const way = new THREE.Vector3(Math.sin(angle), 0, -Math.cos(angle)).transformDirection(this._inner.matrixWorld.clone().invert());
    return [way.x, way.z];
  }

  /** Something changed: draw the next frame; with shadows when objects or the sun moved. */
  _invalidate(shadows = false) {
    this._stale = true;
    if (shadows) this._shadowsStale = true;
  }

  /**
   * Draw only what is needed: the scene once after a change, nothing while it is hidden or out of
   * sight. While energy flows only the dots move, at a modest rate, on their own small canvas: the
   * scene's canvas is not drawn again for them. Labels and handles follow only after a change.
   */
  _loop() {
    cancelAnimationFrame(this._frame);
    this._stale = true;
    this._shadowsStale = true;
    let last = 0;
    const tick = (time) => {
      this._frame = requestAnimationFrame(tick);
      if (document.hidden || this._visible === false || !this._renderer) return;
      const rate = ANIMATION_MS[this.site?.effects?.flow ?? "smooth"];
      const moving = Boolean(rate) && !this._inner && this._flows.some((flow) => flow.count > 0);
      // A little early is still in time: the screen's frames do not fall on the rate exactly
      const due = moving && time - last >= rate - 4;
      if (this._stale) {
        if (this._shadowsStale) {
          this._renderer.shadowMap.needsUpdate = true;
          this._dotsKey = null;
        }
        this._renderer.render(this._scene, this._camera);
        this._placeLabels();
        this._placeHandles();
        this._placeMeasure();
        this._stale = false;
        this._shadowsStale = false;
      } else if (!due) {
        if (!moving && this._dotsShown) this._clearDots();
        return;
      }
      last = time;
      // While the view moves (a drag, the wheel) the dots wait: where they are hidden is worked out once it rests
      const resting = !this._drag && time - (this._viewChanged ?? 0) > VIEW_REST_MS;
      if (moving && resting) this._drawDots(time / 1000);
      else if (this._dotsShown) this._clearDots();
    };
    this._frame = requestAnimationFrame(tick);
  }

  /**
   * Where the dots can be on the screen: points along each line every half metre, each with whether
   * something stands in front of it. Worked out again only when the view or the scene changed.
   */
  _dotTracks() {
    const camera = this._camera;
    const width = this.clientWidth;
    const height = this.clientHeight;
    const key = [width, height, ...camera.matrixWorld.elements, ...camera.projectionMatrix.elements].join(",");
    if (key === this._dotsKey) return;
    this._dotsKey = key;
    // What can hide a dot: everything but the ground it lies on and the lines themselves
    const occluders = [];
    const collect = (object) => {
      if (!object.visible || object === this._ground || object.userData.track || object === this._ghostMesh) return;
      if (object.isMesh && !(object.material.transparent && object.material.opacity < 0.5)) {
        if (!object.geometry.boundingBox) object.geometry.computeBoundingBox();
        occluders.push({ mesh: object, box: object.geometry.boundingBox.clone().applyMatrix4(object.matrixWorld) });
      }
      for (const child of object.children) collect(child);
    };
    for (const child of this._scene.children) if (child.userData.siteContent) collect(child);
    const raycaster = this._raycaster;
    const point = new THREE.Vector3();
    const projected = new THREE.Vector3();
    const ndc = new THREE.Vector2();
    const hits = [];
    const corner = new THREE.Vector3();
    let [minX, minY, maxX, maxY] = [Infinity, Infinity, -Infinity, -Infinity];
    for (const flow of this._flows) {
      flow.track = [];
      const steps = Math.max(1, Math.ceil(flow.total / 0.5));
      for (let step = 0; step <= steps; step++) {
        const distance = (flow.total * step) / steps;
        this._pointAt(flow, distance, point);
        point.y += 0.08;
        projected.copy(point).project(camera);
        ndc.set(projected.x, projected.y);
        raycaster.setFromCamera(ndc, camera);
        raycaster.far = Math.max(raycaster.ray.origin.distanceTo(point) - 0.15, 0);
        hits.length = 0;
        // A cheap test of the box in the world first: most meshes are far off the ray
        const ray = raycaster.ray;
        for (const { mesh, box } of occluders) {
          if (!ray.intersectBox(box, corner) || corner.distanceToSquared(ray.origin) > raycaster.far * raycaster.far) continue;
          mesh.raycast(raycaster, hits);
          if (hits.length) break;
        }
        const x = ((projected.x + 1) / 2) * width;
        const y = ((1 - projected.y) / 2) * height;
        flow.track.push({ distance, x, y, seen: hits.length === 0 });
        minX = Math.min(minX, x);
        maxX = Math.max(maxX, x);
        minY = Math.min(minY, y);
        maxY = Math.max(maxY, y);
      }
    }
    // The dots' canvas covers only where the lines are
    this._dotRadius = Math.max((0.13 * height * camera.zoom) / (camera.top - camera.bottom), 1.5);
    const margin = this._dotRadius + 2;
    const box = {
      x: Math.floor(Math.max(minX - margin, 0)), y: Math.floor(Math.max(minY - margin, 0)),
      right: Math.ceil(Math.min(maxX + margin, width)), bottom: Math.ceil(Math.min(maxY + margin, height)),
    };
    const ratio = this._renderer.getPixelRatio();
    const canvas = this._dotCanvas;
    const [w, h] = [Math.max(box.right - box.x, 1), Math.max(box.bottom - box.y, 1)];
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
    canvas.style.width = `${w}px`;
    canvas.style.height = `${h}px`;
    canvas.style.transform = `translate(${box.x}px, ${box.y}px)`;
    this._dotBox = { ...box, ratio };
  }

  /** Dots travel along the lines, faster and more of them with more power; hidden where something stands in front. */
  _drawDots(seconds) {
    this._dotTracks();
    const box = this._dotBox;
    const context = this._dotCanvas.getContext("2d");
    context.setTransform(box.ratio, 0, 0, box.ratio, -box.x * box.ratio, -box.y * box.ratio);
    context.clearRect(box.x, box.y, box.right - box.x, box.bottom - box.y);
    for (const flow of this._flows) {
      if (!flow.count || !flow.track?.length) continue;
      context.fillStyle = flow.color;
      context.beginPath();
      const speed = 1.2 + 2.8 * Math.min(flow.power / 5000, 1);
      for (let i = 0; i < flow.count; i++) {
        let along = ((seconds * speed) / flow.total + flow.phase + i / flow.count) % 1;
        // From the object to the hub when out, else back
        if (!flow.out) along = 1 - along;
        const at = along * (flow.track.length - 1);
        const index = Math.min(Math.floor(at), flow.track.length - 2);
        const [a, b] = [flow.track[Math.max(index, 0)], flow.track[Math.max(index, 0) + 1] ?? flow.track[Math.max(index, 0)]];
        if (!(at - index < 0.5 ? a : b).seen) continue;
        const x = a.x + (b.x - a.x) * (at - index);
        const y = a.y + (b.y - a.y) * (at - index);
        context.moveTo(x + this._dotRadius, y);
        context.arc(x, y, this._dotRadius, 0, 2 * Math.PI);
      }
      context.fill();
    }
    this._dotsShown = true;
  }

  _clearDots() {
    const context = this._dotCanvas.getContext("2d");
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.clearRect(0, 0, this._dotCanvas.width, this._dotCanvas.height);
    this._dotsShown = false;
  }

  _pointAt(flow, distance, target) {
    let left = distance;
    for (let i = 0; i < flow.lengths.length; i++) {
      if (left <= flow.lengths[i] || i === flow.lengths.length - 1) {
        return target.lerpVectors(flow.points[i], flow.points[i + 1], Math.min(left / (flow.lengths[i] || 1), 1));
      }
      left -= flow.lengths[i];
    }
    return target.copy(flow.points[0]);
  }

  /** Labels follow their objects on the screen. */
  _placeLabels() {
    const width = this.clientWidth;
    const height = this.clientHeight;
    const columns = width >= COLUMNS_FROM;
    const point = new THREE.Vector3();
    const items = [];
    for (const element of this.renderRoot.querySelectorAll(".label")) {
      const [id, extra] = element.dataset.id.split("#");
      const group = this._objects.get(id);
      const leader = this.renderRoot.querySelector(`.leaders g[data-id="${element.dataset.id}"]`);
      if (!group?.visible) {
        element.classList.add("hidden");
        leader?.classList.add("hidden");
        continue;
      }
      // The line ends on the object: on top of it, the house's own consumption on its wall
      point.copy(group.userData.anchor ?? new THREE.Vector3(0, 2, 0));
      point.y = extra === "home" ? 2 : Math.max(point.y - 2, 0.8);
      group.localToWorld(point);
      point.project(this._camera);
      // A hidden label measures nothing: its last size keeps its place, so the others do not slide onto it
      if (element.offsetWidth) element._size = [element.offsetWidth, element.offsetHeight];
      const [w, h] = element._size ?? [element.offsetWidth, element.offsetHeight];
      items.push({
        element, leader, hidden: point.z > 1, side: element.dataset.side ?? "auto",
        ax: ((point.x + 1) / 2) * width, ay: ((1 - point.y) / 2) * height, w, h,
      });
    }
    if (columns) {
      // Left and right column by where the object is; in each, top to bottom as the objects are
      for (const left of [true, false]) {
        const column = items.filter((item) => (item.side === "auto" ? item.ax < width / 2 : item.side === "left") === left).sort((a, b) => a.ay - b.ay);
        let y = GAP;
        for (const item of column) {
          item.y = Math.max(item.ay - item.h / 2, y);
          y = item.y + item.h + GAP;
        }
        // Past the bottom: push back up as far as needed
        let bottom = height - GAP;
        for (const item of [...column].reverse()) {
          item.y = Math.min(item.y, bottom - item.h);
          bottom = item.y - GAP;
        }
        for (const item of column) item.x = left ? GAP + 4 : width - item.w - GAP - 4;
      }
    } else {
      // Narrow: in rows along the top, in a fixed order, so they stay put while the view moves
      let x = GAP;
      let y = GAP;
      let row = 0;
      for (const item of items.filter((entry) => !entry.hidden)) {
        if (x + item.w > width - GAP && x > GAP) {
          x = GAP;
          y += row + GAP;
          row = 0;
        }
        item.x = x;
        item.y = y;
        x += item.w + GAP;
        row = Math.max(row, item.h);
      }
    }
    for (const item of items) {
      item.element.classList.toggle("hidden", item.hidden);
      item.element.style.transform = `translate(${Math.round(item.x)}px, ${Math.round(item.y)}px)`;
      if (!item.leader) continue;
      item.leader.classList.toggle("hidden", item.hidden);
      // From the label's side facing the object to the object
      const fromX = item.ax < item.x ? item.x : item.ax > item.x + item.w ? item.x + item.w : item.ax;
      const fromY = columns ? item.y + item.h / 2 : item.y + item.h;
      const [line, dot] = item.leader.children;
      line.setAttribute("x1", fromX);
      line.setAttribute("y1", fromY);
      line.setAttribute("x2", item.ax);
      line.setAttribute("y2", item.ay);
      dot.setAttribute("cx", item.ax);
      dot.setAttribute("cy", item.ay);
    }
  }

  _highlight() {
    for (const outline of [this._box, ...(this._alsoBoxes ?? [])]) {
      if (outline) this._scene.remove(outline);
      outline?.dispose();
    }
    for (const mark of this._marks ?? []) {
      mark.removeFromParent();
      if (mark.isLine) mark.geometry.dispose();
    }
    this._marks = [];
    this._box = null;
    this._alsoBoxes = [];
    const group = this.editing && !this.plotEdit && !this.terrainEdit && this.selected ? this._objects.get(this.selected) : null;
    if (group) {
      this._box = new THREE.BoxHelper(group, "#ffd34d");
      this._box.userData.siteContent = true;
      this._scene.add(this._box);
      for (const id of this.also ?? []) {
        const other = this._objects.get(id);
        if (!other) continue;
        const outline = new THREE.BoxHelper(other, "#8fc1ff");
        outline.userData.siteContent = true;
        this._scene.add(outline);
        this._alsoBoxes.push(outline);
      }
      if (this.part && !this.inside) this._mark(partMeshes(group, this.part));
    }
    this._handles = this._handleList(group);
    // How many modules of each array of the selected object found room and how far they stick out, for the editor to tell
    if (group) {
      const drawn = {};
      const over = {};
      for (const { userData } of group.userData.arrays ?? []) {
        const key = `${userData.wing ?? "own"}-${userData.array}`;
        drawn[key] = userData.modules;
        over[key] = Object.entries(userData.over ?? {}).filter(([, metres]) => metres >= 0.005).map(([edge, metres]) => [edge, Math.round(metres * 100) / 100]);
      }
      // Told only when it changes: the page answers with an update
      const fit = JSON.stringify({ id: this.selected, drawn, over });
      if (fit !== this._fitTold) {
        this._fitTold = fit;
        this.dispatchEvent(new CustomEvent("fit", { detail: JSON.parse(fit) }));
      }
    }
  }

  /** Marks what is chosen of an object: tinted, its edges drawn. The marks hang on its meshes, so they move and go with them. */
  _mark(meshes) {
    for (const mesh of meshes) {
      const tint = mesh.isInstancedMesh ? new THREE.InstancedMesh(mesh.geometry, MARK_TINT, mesh.count) : new THREE.Mesh(mesh.geometry, MARK_TINT);
      if (mesh.isInstancedMesh) tint.instanceMatrix = mesh.instanceMatrix;
      const edges = new THREE.EdgesGeometry(mesh.geometry, 30);
      const lines = mesh.isInstancedMesh ? Array.from({ length: mesh.count }, (_, index) => {
        const line = new THREE.LineSegments(edges.clone(), MARK_LINE);
        const matrix = new THREE.Matrix4();
        mesh.getMatrixAt(index, matrix);
        line.geometry.applyMatrix4(matrix);
        return line;
      }) : [new THREE.LineSegments(edges, MARK_LINE)];
      if (mesh.isInstancedMesh) edges.dispose();
      for (const mark of [tint, ...lines]) {
        // A press meets the mesh itself
        mark.raycast = () => {};
        mesh.add(mark);
        this._marks.push(mark);
      }
    }
  }

  /** The handles shown, and beside the point last touched a button that removes it (a double click needs a mouse). */
  _handleList(group) {
    const list = this._baseHandles(group);
    const of = this._activePoint && list.find((handle) => handle.key === this._activePoint);
    return of ? [...list, { key: "remove-point", type: "remove", of, icon: "trash", title: t("Punkt entfernen (Entf)") }] : list;
  }

  /** The handles of the selected object (its edges to size it, one to turn it), or the plot's corners while its outline is edited. */
  _baseHandles(group) {
    if (this._inner) {
      return this._inner.userData.labels.map(({ index, name, at, room, size }) => {
        const shown = roomWords(roomStates(room, this.areas, this.entities));
        const told = name || t("Raum {number}", { number: index + 1 });
        // On a phone the signs of small rooms would cover each other
        const states = this.clientWidth < NARROW_INSIDE ? shown.filter(({ first }) => first) : shown;
        // From above it is a plan, with the rooms' sizes
        const short = this.topView ? [{ text: `${metres(size, 1)} m²` }, ...states] : states;
        // High walls would stand before the floor of a small room: its name is at their top
        const place = at.clone();
        if (this.tallWalls && !this.topView) place.y += this._inner.userData.high;
        return {
          key: `room-${index}`, type: short.length ? "dim room" : "dim", title: [told, ...shown.map(({ text }) => text)].join(", "), room: this._inner.localToWorld(place),
          text: short.length ? html`${told}${short.map(({ text, warn }) => html`<span class=${warn ? "warn" : ""}>${text}</span>`)}` : told,
        };
      });
    }
    if (!this.editing || !this.site) return [];
    if (this.terrainEdit) {
      // Each height point shows its height; dragging moves it, with Shift up and down
      const drag = this._heightDrag;
      const handles = (this.site.terrain?.points ?? []).map((point, index) => ({
        key: `height-${index}`, type: "height", index, text: signed(drag?.index === index ? drag.height : point.height ?? 0),
        title: t("Höhenpunkt: ziehen verschiebt, Umschalt+Ziehen hebt und senkt, ein Doppelklick entfernt ihn"),
      }));
      // A height line: its points dragged (with Shift the whole line up and down), a new one on the plus between two, its height in the middle
      (this.site.terrain?.lines ?? []).forEach((line, index) => {
        const lineDrag = this._hlineDrag?.line === index ? this._hlineDrag : null;
        (line.points ?? []).forEach((_, at) => {
          handles.push({ key: `hline-${index}-${at}`, type: "corner", hline: index, index: at,
            title: t("Punkt der Höhenlinie: ziehen verschiebt, Umschalt+Ziehen hebt und senkt die Linie, ein Doppelklick entfernt ihn") });
          if (at < line.points.length - 1) handles.push({ key: `hline-add-${index}-${at}`, type: "add", hline: index, index: at, icon: "plus", title: t("Punkt einfügen") });
        });
        if ((line.points ?? []).length) {
          handles.push({ key: `hline-height-${index}`, type: "lineheight", hline: index, text: signed(lineDrag?.set ? lineDrag.height : line.height ?? 0), title: "" });
        }
      });
      return handles;
    }
    if (this.plotEdit) {
      const corners = plotCorners(this.site);
      return corners.flatMap((corner, index) => {
        const next = corners[(index + 1) % corners.length];
        return [
          { key: `corner-${index}`, type: "corner", index, title: t("Ecke ziehen; ein Doppelklick entfernt sie") },
          { key: `add-${index}`, type: "add", index, icon: "plus", title: t("Ecke einfügen") },
          // How long the edge is, a third along it
          { key: `edge-${index}`, type: "dim", index, text: length(Math.hypot(next.x - corner.x, next.z - corner.z)), title: "" },
        ];
      });
    }
    if (!group) return [];
    const object = group.userData.object;
    const handles = [{ key: "rotate", type: "rotate", icon: "rotate", title: t("Drehen") }];
    // Every block of modules lying flush on a surface is dragged along it
    for (const mesh of group.userData.arrays ?? []) {
      if (mesh.userData.block) {
        handles.push({ key: `array-${mesh.userData.wing ?? "own"}-${mesh.userData.array}`, type: "array", icon: "move", mesh, title: t("Module auf der Fläche verschieben") });
      }
    }
    // Where its energy lines leave or enter it
    if (this._flows.some((entry) => entry.object.id === object.id || entry.target.id === object.id)) {
      handles.push({ key: "port", type: "corner", port: true, title: t("Anschlusspunkt der Leitungen ziehen; ein Doppelklick setzt ihn zurück") });
    }
    // The points of its energy line: dragged, added on the plus between two, removed like the others
    const flow = this._flows.find((entry) => entry.object.id === object.id);
    if (flow) {
      handles.push({ key: "entry", type: "corner", port: true, entry: true, title: t("Ende der Leitung am Ziel ziehen; ein Doppelklick setzt es zurück") });
      const route = object.route ?? [];
      route.forEach((point, index) => handles.push({ key: `line-${index}`, type: "corner", line: true, index, title: t("Leitungspunkt ziehen; ein Doppelklick entfernt ihn") }));
      for (let index = 0; index <= route.length; index++) {
        // On pieces long enough to tell the plus from the points at their ends
        const [a, b] = [flow.nodes[index], flow.nodes[index + 1]];
        if (a && b && Math.hypot(b.x - a.x, b.z - a.z) >= 1.5) {
          handles.push({ key: `line-add-${index}`, type: "add", line: true, index, icon: "plus", title: t("Leitungspunkt einfügen") });
        }
      }
    }
    if (pointed(object)) {
      // A polygon's corners or a line's points are dragged; a new one goes in on the plus between two
      const points = object.points ?? [];
      const closed = object.shape === "polygon";
      points.forEach((point, index) => {
        handles.push({ key: `point-${index}`, type: "corner", own: true, index, title: t("Punkt ziehen; ein Doppelklick entfernt ihn") });
        if (closed || index < points.length - 1) handles.push({ key: `between-${index}`, type: "add", own: true, index, icon: "plus", title: t("Punkt einfügen") });
      });
      return handles;
    }
    if (RESIZABLE.has(object.kind) && !(object.points?.length >= 2)) {
      for (const sign of [1, -1]) handles.push({ key: `x${sign}`, type: "size", axis: "x", sign, title: t("Breite ziehen") });
      if (object.kind !== "fence") for (const sign of [1, -1]) handles.push({ key: `z${sign}`, type: "size", axis: "z", sign, title: t("Tiefe ziehen") });
      // Its sizes, beside the handles
      const { width, depth } = footprint(object);
      handles.push({ key: "dim-x", type: "dim", axis: "x", text: length(width), title: "" });
      if (object.kind !== "fence") handles.push({ key: "dim-z", type: "dim", axis: "z", text: length(depth), title: "" });
    }
    // How far to the next object or the plot's edge, in the four directions
    if (!COVERING.has(object.kind)) {
      this._gapOthers = [...this._objects.values()]
        .filter((other) => other !== group && !COVERING.has(other.userData.object.kind))
        .map((other) => new THREE.Box3().setFromObject(other));
      for (const gap of ["+x", "-x", "+z", "-z"]) handles.push({ key: `gap${gap}`, type: "dim", gap, text: "", title: "" });
    }
    return handles;
  }

  /** How far an awning is out by its cover (0 to 1); undefined for others or without a state. */
  _out(object) {
    if (object.kind !== "awning" || !object.entity) return undefined;
    const state = this.entities?.[object.entity];
    if (!state) return undefined;
    if (state.position !== null && state.position !== undefined) return Math.min(Math.max(Number(state.position) / 100, 0), 1);
    return state.state === "open" || state.state === "opening" ? 1 : state.state === "closed" || state.state === "closing" ? 0 : undefined;
  }

  /**
   * The gaps from the selected object, as it stands now, to the next object or else the plot's edge in
   * each direction of the plot: from where, to where, how long. Objects lying on the ground do not count.
   */
  _gaps() {
    const group = this._objects.get(this.selected);
    if (!group) return null;
    const own = new THREE.Box3().setFromObject(group);
    const corners = plotCorners(this.site);
    const y = own.min.y + 0.1;
    const gaps = {};
    for (const [key, axis, sign] of [["+x", "x", 1], ["-x", "x", -1], ["+z", "z", 1], ["-z", "z", -1]]) {
      const across = axis === "x" ? "z" : "x";
      const face = sign > 0 ? own.max[axis] : own.min[axis];
      const middle = (own.min[across] + own.max[across]) / 2;
      let best = Infinity;
      for (const other of this._gapOthers ?? []) {
        if (other.max[across] <= own.min[across] || other.min[across] >= own.max[across]) continue;
        const distance = sign > 0 ? other.min[axis] - face : face - other.max[axis];
        if (distance >= -0.001 && distance < best) best = distance;
      }
      // The plot's edge straight ahead of the face's middle
      corners.forEach((a, index) => {
        const b = corners[(index + 1) % corners.length];
        const [a0, a1, b0, b1] = axis === "x" ? [a.x, a.z, b.x, b.z] : [a.z, a.x, b.z, b.x];
        if ((a1 - middle) * (b1 - middle) > 0 || a1 === b1) return;
        const at = a0 + ((b0 - a0) * (middle - a1)) / (b1 - a1);
        const distance = (at - face) * sign;
        if (distance >= -0.001 && distance < best) best = distance;
      });
      if (!Number.isFinite(best) || best < 0.01 || best > 60) continue;
      const point = (value) => (axis === "x" ? new THREE.Vector3(value, y, middle) : new THREE.Vector3(middle, y, value));
      gaps[key] = { from: point(face), to: point(face + sign * best), length: best };
    }
    return gaps;
  }

  /** Labels folded or unfolded by a click, per scene, as this browser remembers them. */
  _foldedLabels() {
    try {
      return JSON.parse(localStorage.getItem(`sunflow.site.labels.${this.site?.id ?? "main"}`) ?? "{}") ?? {};
    } catch {
      return {};
    }
  }

  /** Fold a label to one small line, or unfold it. */
  _fold(id, compact) {
    const folded = { ...this._foldedLabels(), [id]: compact };
    try {
      localStorage.setItem(`sunflow.site.labels.${this.site?.id ?? "main"}`, JSON.stringify(folded));
    } catch {
      // Without storage the fold lasts until the page reloads
    }
    this._labels = this._labels.map((label) => (label.id === id ? { ...label, compact } : label));
  }

  /** The points [x, z] of a height line, the one being dragged at its new place. */
  _hlinePoints(line) {
    const points = this.site?.terrain?.lines?.[line]?.points ?? [];
    const drag = this._hlineDrag;
    return drag && drag.line === line && !drag.set ? points.map((point, index) => (index === drag.index ? [drag.x, drag.z] : point)) : points;
  }

  /** The plot's corners, the one being dragged at its new place. */
  _cornerPoints() {
    const corners = plotCorners(this.site);
    const drag = this._cornerDrag;
    return drag ? corners.map((corner, index) => (index === drag.index ? { ...corner, x: drag.x, z: drag.z } : corner)) : corners;
  }

  /** Where a handle is in the scene. */
  _handlePoint(handle) {
    if (handle.room) return handle.room;
    if (handle.type === "remove") return this._handlePoint(handle.of);
    if (handle.entry) {
      const flow = this._flows.find((entry) => entry.object.id === this.selected);
      if (!flow) return null;
      const end = this._route(flow.object, flow.target).nodes.at(-1);
      return end.setY(end.y + 0.1);
    }
    if (handle.port) {
      const object = this._objects.get(this.selected)?.userData.object;
      const flow = object && this._flows.find((entry) => entry.object.id === object.id || entry.target.id === object.id);
      if (!flow) return null;
      const toward = flow.object.id === object.id ? flow.nodes[1] : flow.nodes.at(-2);
      return this._port(object, toward).setY(this._port(object, toward).y + 0.1);
    }
    if (handle.line) {
      const flow = this._flows.find((entry) => entry.object.id === this.selected);
      if (!flow) return null;
      const drag = this._lineDrag;
      const nodes = flow.nodes.map((node, index) => (drag && index === drag.index + 1 ? this._onGround(drag.x, drag.z) : node));
      if (handle.type === "corner") return nodes[handle.index + 1]?.clone().setY(nodes[handle.index + 1].y + 0.1) ?? null;
      const [a, b] = [nodes[handle.index], nodes[handle.index + 1]];
      return a && b ? this._onGround((a.x + b.x) / 2, (a.z + b.z) / 2, 0.1) : null;
    }
    if (handle.gap) {
      const gap = this._gapsNow?.[handle.gap];
      return gap ? gap.from.clone().lerp(gap.to, 0.5) : null;
    }
    if (handle.type === "dim" && handle.index !== undefined) {
      const corners = this._cornerPoints();
      const a = corners[handle.index];
      const b = corners[(handle.index + 1) % corners.length];
      return a && b ? this._onGround(a.x + (b.x - a.x) / 3, a.z + (b.z - a.z) / 3, 0.1) : null;
    }
    if (handle.type === "dim") {
      const group = this._objects.get(this.selected);
      if (!group) return null;
      const { width, depth } = footprint(group.userData.object);
      // Beside the edge that faces the viewer, off the handle in its middle
      const beside = (side) => group.localToWorld(handle.axis === "x" ? new THREE.Vector3(width / 4, 0.1, side * (depth / 2 + 0.6)) : new THREE.Vector3(side * (width / 2 + 0.6), 0.1, depth / 4));
      const [near, far] = [beside(1), beside(-1)];
      return near.clone().project(this._camera).y <= far.clone().project(this._camera).y ? near : far;
    }
    if (handle.type === "array") {
      const { origin, across, up, normal, centre } = handle.mesh.userData.block;
      return handle.mesh.localToWorld(origin.clone().addScaledVector(across, centre[0]).addScaledVector(up, centre[1]).addScaledVector(normal, 0.2));
    }
    if (handle.hline !== undefined) {
      const points = this._hlinePoints(handle.hline);
      if (!points.length) return null;
      if (handle.type === "lineheight") {
        // Beside the middle of the line
        const middle = Math.floor((points.length - 1) / 2);
        const [a, b] = [points[middle], points[Math.min(middle + 1, points.length - 1)]];
        return this._onGround((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0.6);
      }
      const a = points[handle.index];
      const b = handle.type === "add" ? points[handle.index + 1] : a;
      return a && b ? this._onGround((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0.1) : null;
    }
    if (handle.type === "height") {
      const drag = this._heightDrag;
      const point = drag?.index === handle.index ? drag : this.site.terrain?.points?.[handle.index];
      return point ? new THREE.Vector3(point.x, (drag?.index === handle.index ? drag.height : heightAt(this.site, point.x, point.z)) + 0.1, point.z) : null;
    }
    if (handle.own) {
      const group = this._objects.get(this.selected);
      const points = group?.userData.object.points ?? [];
      const drag = this._pointDrag;
      const at = (index) => (drag?.index === index ? [drag.x, drag.z] : points[index]);
      const a = at(handle.index);
      if (!a) return null;
      const b = handle.type === "add" ? at((handle.index + 1) % points.length) : a;
      return group.localToWorld(new THREE.Vector3((a[0] + b[0]) / 2, 0.15, (a[1] + b[1]) / 2));
    }
    if (handle.type === "corner" || handle.type === "add") {
      const corners = this._cornerPoints();
      const a = corners[handle.index];
      if (!a) return null;
      if (handle.type === "corner") return this._onGround(a.x, a.z, 0.1);
      const b = corners[(handle.index + 1) % corners.length];
      return this._onGround((a.x + b.x) / 2, (a.z + b.z) / 2, 0.1);
    }
    const group = this._objects.get(this.selected);
    if (!group) return null;
    const { width, depth } = footprint(group.userData.object);
    const local = handle.type === "rotate" ? new THREE.Vector3(0, 0.1, depth / 2 + 1.4)
      : handle.axis === "x" ? new THREE.Vector3((handle.sign * width) / 2, 0.1, 0)
      : new THREE.Vector3(0, 0.1, (handle.sign * depth) / 2);
    return group.localToWorld(local);
  }

  /** Handles and the outline being edited follow the scene on the screen. */
  _placeHandles() {
    if (!this._handles.length) return;
    const width = this.clientWidth;
    const height = this.clientHeight;
    const project = (point) => {
      const projected = point.clone().project(this._camera);
      return [((projected.x + 1) / 2) * width, ((1 - projected.y) / 2) * height];
    };
    this._gapsNow = this._handles.some((handle) => handle.gap) ? this._gaps() : null;
    for (const line of this.renderRoot.querySelectorAll(".outline line.gap")) {
      const gap = this._gapsNow?.[line.dataset.gap];
      line.style.display = gap ? "" : "none";
      if (!gap) continue;
      const [[x1, y1], [x2, y2]] = [project(gap.from), project(gap.to)];
      line.setAttribute("x1", Math.round(x1));
      line.setAttribute("y1", Math.round(y1));
      line.setAttribute("x2", Math.round(x2));
      line.setAttribute("y2", Math.round(y2));
    }
    const points = this._handles.filter((handle) => handle.type === "corner" || handle.type === "height")
      .map((handle) => this._handlePoint(handle)).filter(Boolean).map(project);
    for (const element of this.renderRoot.querySelectorAll(".handle")) {
      const handle = this._handles.find((entry) => entry.key === element.dataset.key);
      if (handle?.gap) {
        // The gap changes with every frame of a drag: its text goes into a span of its own, which Lit leaves alone
        const text = element.querySelector(".gap-text");
        if (text) text.textContent = this._gapsNow?.[handle.gap] ? length(this._gapsNow[handle.gap].length) : "";
        element.classList.add("gap");
      }
      const point = handle ? this._handlePoint(handle) : null;
      const [x, y] = point ? project(point) : [0, 0];
      // A plus too close to a point on screen would catch the clicks meant for the point
      const crowded = point && handle.type === "add" && points.some(([px, py]) => Math.hypot(px - x, py - y) < ADD_CLEARANCE);
      element.classList.toggle("hidden", !point || crowded);
      if (!point) continue;
      // A height point's label is centred on its place whatever its width
      element.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)${handle.type === "height" || handle.room || handle.type === "dim" || handle.type === "lineheight" ? " translate(-50%, -50%)" : handle.type === "remove" ? " translate(18px, -26px)" : ""}`;
    }
    for (const element of this.renderRoot.querySelectorAll(".outline polyline")) {
      // Along the ground, every half metre, so the line lies on it over hills
      const points = this._hlinePoints(Number(element.dataset.line));
      const along = points.flatMap(([x, z], index) => {
        const next = points[index + 1];
        if (!next) return [[x, z]];
        const parts = Math.max(1, Math.ceil(Math.hypot(next[0] - x, next[1] - z) / 0.5));
        return Array.from({ length: parts }, (_, k) => [x + ((next[0] - x) * k) / parts, z + ((next[1] - z) * k) / parts]);
      });
      element.setAttribute("points", along.map(([x, z]) => project(this._onGround(x, z, 0.05)).map(Math.round).join(",")).join(" "));
    }
    const polygon = this.renderRoot.querySelector(".outline polygon");
    if (polygon) {
      polygon.setAttribute("points", this._cornerPoints().map((corner) => project(this._onGround(corner.x, corner.z, 0.05)).map(Math.round).join(",")).join(" "));
    }
  }

  _round(value, event, step = this.snap) {
    if (!step || event.altKey) return Math.round(value * 100) / 100;
    const fine = fineStep(event, step);
    return Math.round(Math.round(value / fine) * fine * 1000) / 1000;
  }

  _readout(event, text) {
    const element = this.renderRoot.querySelector(".readout");
    if (!element) return;
    const rect = this.getBoundingClientRect();
    element.textContent = text;
    element.classList.remove("hidden");
    element.style.transform = `translate(${Math.round(event.clientX - rect.left + 16)}px, ${Math.round(event.clientY - rect.top + 16)}px)`;
  }

  _hideReadout() {
    this.renderRoot.querySelector(".readout")?.classList.add("hidden");
  }

  _handleDown(event, handle) {
    event.preventDefault();
    event.stopPropagation();
    if (handle.type === "remove") {
      this._removePoint(handle.of);
      return;
    }
    if (handle.type === "height" || handle.type === "corner") {
      this._setActive(handle.key);
      this._refreshHandles();
    }
    if (handle.type === "add") {
      const point = this._handlePoint(handle);
      if (handle.hline !== undefined) {
        this.dispatchEvent(new CustomEvent("hline-add", { detail: { line: handle.hline, index: handle.index + 1, x: this._round(point.x, event), z: this._round(point.z, event) } }));
        return;
      }
      if (handle.line) {
        this.dispatchEvent(new CustomEvent("route-add", { detail: { id: this.selected, index: handle.index, x: this._round(point.x, event), z: this._round(point.z, event) } }));
        return;
      }
      if (handle.own) {
        const local = this._objects.get(this.selected).worldToLocal(point);
        this.dispatchEvent(new CustomEvent("point-add", { detail: { id: this.selected, index: handle.index, x: this._round(local.x, event), z: this._round(local.z, event) } }));
      } else {
        this.dispatchEvent(new CustomEvent("corner-add", { detail: { index: handle.index, x: this._round(point.x, event), z: this._round(point.z, event) } }));
      }
      return;
    }
    const element = event.currentTarget;
    element.setPointerCapture(event.pointerId);
    const group = this._objects.get(this.selected);
    const drag = { handle, group, moved: false };
    if (handle.type === "height") {
      const point = this.site.terrain.points[handle.index];
      drag.start = { y: event.clientY, x: point.x, z: point.z, height: point.height ?? 0 };
    }
    if (handle.hline !== undefined) drag.start = { y: event.clientY, height: this.site.terrain.lines[handle.hline].height ?? 0 };
    if (handle.type === "array") {
      // The block moves in the plane of its surface: where the pointer's ray meets it, in the frame the block had at the start
      const mesh = handle.mesh;
      mesh.updateMatrixWorld(true);
      drag.inverse = mesh.matrixWorld.clone().invert();
      const { normal } = mesh.userData.block;
      drag.plane = new THREE.Plane().setFromNormalAndCoplanarPoint(normal.clone().transformDirection(mesh.matrixWorld), this._handlePoint(handle));
      drag.at = (moved) => this._groundAt(moved).ray.ray.intersectPlane(drag.plane, new THREE.Vector3())?.applyMatrix4(drag.inverse) ?? null;
      drag.from = drag.at(event);
    }
    if (handle.type === "size") {
      group.updateMatrixWorld(true);
      drag.matrix = group.matrixWorld.clone();
      drag.inverse = drag.matrix.clone().invert();
      drag.size = footprint(group.userData.object);
    }
    const move = (moved) => this._handleMove(moved, drag);
    const end = () => {
      element.removeEventListener("pointermove", move);
      element.removeEventListener("pointerup", end);
      element.removeEventListener("pointercancel", end);
      this._handleEnd(drag);
    };
    element.addEventListener("pointermove", move);
    element.addEventListener("pointerup", end);
    element.addEventListener("pointercancel", end);
  }

  _handleMove(event, drag) {
    this._invalidate(true);
    if (drag.handle.type === "array") {
      const here = drag.at(event);
      if (!here || !drag.from) return;
      const { across, up, offset, bottom, highest, lowest = 0, room = Infinity } = drag.handle.mesh.userData.block;
      const moved = here.sub(drag.from);
      const step = event.altKey ? 0.01 : fineStep(event, 0.05);
      // No further down, up or sideways than the layout takes it, where rows would drop off and the block with its handle vanish
      const dx = Math.min(Math.max(Math.round(moved.dot(across) / step) * step, -room - offset), room - offset);
      const dy = Math.min(Math.max(Math.round(moved.dot(up) / step) * step, lowest - bottom), Math.max((highest ?? Infinity) - bottom, 0));
      drag.handle.mesh.position.copy(across).multiplyScalar(dx).addScaledVector(up, dy);
      drag.value = { offset: Math.round((offset + dx) * 100) / 100, offset_up: Math.round((bottom + dy) * 100) / 100 };
      drag.moved = true;
      this._readout(event, `${length(drag.value.offset)} · ${length(drag.value.offset_up)}`);
      return;
    }
    if (drag.handle.type === "height") {
      const { start } = drag;
      if (event.shiftKey) {
        // Up and down: two centimetres a pixel, in steps of five
        const height = Math.round((start.height - (event.clientY - start.y) * 0.02) * 20) / 20;
        this._heightDrag = { index: drag.handle.index, x: start.x, z: start.z, height, set: true };
      } else {
        const { ground } = this._groundAt(event);
        if (!ground) return;
        this._heightDrag = { index: drag.handle.index, x: this._round(ground.x, event), z: this._round(ground.z, event), height: start.height };
      }
      drag.moved = true;
      this._readout(event, this._heightDrag.set ? signed(this._heightDrag.height) : `${length(this._heightDrag.x)} · ${length(this._heightDrag.z)}`);
      this._handles = this._handleList(null);
      return;
    }
    if (drag.handle.hline !== undefined) {
      const { handle, start } = drag;
      if (event.shiftKey) {
        const height = Math.round((start.height - (event.clientY - start.y) * 0.02) * 20) / 20;
        this._hlineDrag = { line: handle.hline, height, set: true };
      } else {
        const { ground } = this._groundAt(event);
        if (!ground) return;
        this._hlineDrag = { line: handle.hline, index: handle.index, x: this._round(ground.x, event), z: this._round(ground.z, event) };
      }
      drag.moved = true;
      this._readout(event, this._hlineDrag.set ? signed(this._hlineDrag.height) : `${length(this._hlineDrag.x)} · ${length(this._hlineDrag.z)}`);
      this._handles = this._handleList(null);
      return;
    }
    const { ground } = this._groundAt(event);
    if (!ground) return;
    const handle = drag.handle;
    if (handle.type === "size") {
      const object = drag.group.userData.object;
      const axis = handle.axis;
      const before = axis === "x" ? drag.size.width : drag.size.depth;
      const local = ground.clone().applyMatrix4(drag.inverse);
      // The opposite edge stays where it is: the size grows from it, the centre moves half as far
      const size = Math.max(this._round(handle.sign * local[axis] + before / 2, event), MIN_SIZE[object.kind] ?? 0.5);
      const shift = new THREE.Vector3();
      shift[axis] = (handle.sign * (size - before)) / 2;
      const centre = shift.applyMatrix4(drag.matrix);
      drag.group.scale[axis] = size / before;
      drag.group.position.copy(centre);
      drag.value = {
        width: axis === "x" ? size : drag.size.width, depth: axis === "z" ? size : drag.size.depth,
        x: Math.round(centre.x * 100) / 100, z: Math.round(centre.z * 100) / 100,
      };
      this._readout(event, `${length(drag.value.width)} × ${length(drag.value.depth)}`);
    } else if (handle.type === "rotate") {
      const at = drag.group.position;
      const angle = Math.atan2(-(ground.x - at.x), ground.z - at.z) / RAD;
      const step = event.altKey ? 1 : fineStep(event, ROTATE_SNAP);
      const rotation = ((Math.round(angle / step) * step) % 360 + 360) % 360;
      placeObject(drag.group, drag.group.userData.object, this.site, { rotation });
      drag.value = rotation;
      this._readout(event, `${rotation}°`);
    } else if (handle.entry) {
      const target = this._flows.find((entry) => entry.object.id === this.selected)?.target;
      const frame = target && this._objects.get(target.id);
      if (!frame) return;
      const local = frame.worldToLocal(ground.clone());
      this._portDrag = { id: this.selected, entry: true, x: this._round(local.x, event), z: this._round(local.z, event) };
      this._readout(event, `${length(this._portDrag.x)} · ${length(this._portDrag.z)}`);
    } else if (handle.port) {
      const local = drag.group.worldToLocal(ground.clone());
      this._portDrag = { id: this.selected, x: this._round(local.x, event), z: this._round(local.z, event) };
      this._readout(event, `${length(this._portDrag.x)} · ${length(this._portDrag.z)}`);
    } else if (handle.line) {
      this._lineDrag = { id: this.selected, index: handle.index, x: this._round(ground.x, event), z: this._round(ground.z, event) };
      this._readout(event, `${length(this._lineDrag.x)} · ${length(this._lineDrag.z)}`);
    } else if (handle.own) {
      const local = drag.group.worldToLocal(ground.clone());
      this._pointDrag = { index: handle.index, x: this._round(local.x, event), z: this._round(local.z, event) };
      this._readout(event, `${length(this._pointDrag.x)} · ${length(this._pointDrag.z)}`);
    } else {
      this._cornerDrag = { index: handle.index, x: this._round(ground.x, event), z: this._round(ground.z, event) };
      this._readout(event, `${length(this._cornerDrag.x)} · ${length(this._cornerDrag.z)}`);
    }
    drag.moved = true;
    this._box?.update();
  }

  _handleEnd(drag) {
    this._hideReadout();
    const handle = drag.handle;
    if (handle.type === "array") {
      handle.mesh.position.set(0, 0, 0);
      const { wing = null, array: index, part } = handle.mesh.userData;
      if (drag.moved) this.dispatchEvent(new CustomEvent("array-move", { detail: { id: this.selected, wing, index, ...drag.value } }));
      else this.dispatchEvent(new CustomEvent("part", { detail: { id: this.selected, part } }));
      return;
    }
    if (handle.type === "height") {
      const moved = this._heightDrag;
      this._heightDrag = null;
      if (drag.moved && moved) {
        const detail = moved.set ? { index: moved.index, height: moved.height } : { index: moved.index, x: moved.x, z: moved.z };
        this.dispatchEvent(new CustomEvent(moved.set ? "height-set" : "height-move", { detail }));
      }
      return;
    }
    if (handle.hline !== undefined) {
      const moved = this._hlineDrag;
      this._hlineDrag = null;
      if (drag.moved && moved) this.dispatchEvent(new CustomEvent(moved.set ? "hline-set" : "hline-move", { detail: moved }));
      return;
    }
    if (handle.port) {
      const moved = this._portDrag;
      this._portDrag = null;
      if (drag.moved && moved) this.dispatchEvent(new CustomEvent(moved.entry ? "entry-move" : "port-move", { detail: { id: moved.id, x: moved.x, z: moved.z } }));
      return;
    }
    if (handle.line) {
      const moved = this._lineDrag;
      this._lineDrag = null;
      if (drag.moved && moved) this.dispatchEvent(new CustomEvent("route-move", { detail: moved }));
      return;
    }
    if (handle.own) {
      const moved = this._pointDrag;
      this._pointDrag = null;
      if (drag.moved && moved) this.dispatchEvent(new CustomEvent("point-move", { detail: { id: this.selected, ...moved } }));
      return;
    }
    if (handle.type === "corner") {
      const moved = this._cornerDrag;
      this._cornerDrag = null;
      if (drag.moved && moved) this.dispatchEvent(new CustomEvent("corner-move", { detail: moved }));
      return;
    }
    if (!drag.moved) return;
    if (handle.type === "size") {
      drag.group.scale.set(1, 1, 1);
      placeObject(drag.group, drag.group.userData.object, this.site);
      this.dispatchEvent(new CustomEvent("resize", { detail: { id: this.selected, ...drag.value } }));
    } else {
      this.dispatchEvent(new CustomEvent("rotate", { detail: { id: this.selected, rotation: drag.value } }));
    }
  }

  _handleDouble(handle) {
    this._removePoint(handle);
  }

  /** Choose a point from outside, by its handle key (e.g. "height-2"), or none. */
  activate(key) {
    this._activePoint = key;
    this._refreshHandles();
  }

  /** The chosen point, told to the page (so a list can show it too). */
  _setActive(key) {
    if (this._activePoint === key) return;
    this._activePoint = key;
    this.dispatchEvent(new CustomEvent("point-active", { detail: { key } }));
  }

  /** Remove a point: a height point, a point of the selected area or path, or a corner of the plot. */
  _removePoint(handle) {
    this._setActive(null);
    if (handle.type === "height") this.dispatchEvent(new CustomEvent("height-remove", { detail: { index: handle.index } }));
    else if (handle.hline !== undefined) this.dispatchEvent(new CustomEvent("hline-remove", { detail: { line: handle.hline, index: handle.index } }));
    else if (handle.port) this.dispatchEvent(new CustomEvent(handle.entry ? "entry-remove" : "port-remove", { detail: { id: this.selected } }));
    else if (handle.line) this.dispatchEvent(new CustomEvent("route-remove", { detail: { id: this.selected, index: handle.index } }));
    else if (handle.own && handle.type === "corner") this.dispatchEvent(new CustomEvent("point-remove", { detail: { id: this.selected, index: handle.index } }));
    else if (handle.type === "corner") this.dispatchEvent(new CustomEvent("corner-remove", { detail: { index: handle.index } }));
    this._refreshHandles();
  }

  /** The point last touched is removed (the Delete key); false when no point is chosen. */
  removeActivePoint() {
    const handle = this._activePoint && this._handles.find((entry) => entry.key === this._activePoint);
    if (!handle) return false;
    this._removePoint(handle);
    return true;
  }

  _refreshHandles() {
    const group = this.editing && !this.plotEdit && !this.terrainEdit && this.selected ? this._objects.get(this.selected) : null;
    this._handles = this._handleList(group);
  }

  /** The footprint of the object about to be placed, following the pointer. */
  _ghost() {
    if (this._ghostMesh) {
      this._scene?.remove(this._ghostMesh);
      this._ghostMesh.geometry.dispose();
      this._ghostMesh = null;
    }
    if (!this.placing || !this._scene) return;
    const { width = 1, depth = 1 } = this.placing;
    const ghost = new THREE.Mesh(
      new THREE.BoxGeometry(Math.max(width, 0.6), 0.08, Math.max(depth, 0.6)),
      new THREE.MeshBasicMaterial({ color: "#ffd34d", transparent: true, opacity: 0.5, depthTest: false }),
    );
    ghost.visible = false;
    ghost.renderOrder = 5;
    this._ghostMesh = ghost;
    this._scene.add(ghost);
  }

  /** Lines every metre on the ground while editing. */
  _gridLines() {
    if (this._gridMesh) {
      this._scene?.remove(this._gridMesh);
      this._gridMesh.geometry.dispose();
      this._gridMesh = null;
    }
    if (!this.editing || !(this.grid || this.terrainEdit) || !this.site || !this._scene) return;
    const bounds = this._bounds ?? siteBounds(this.site);
    let lines;
    if (evenGround(this.site)) {
      const size = 2 * Math.ceil(Math.max(bounds.maxX - bounds.minX, bounds.maxZ - bounds.minZ) / 2 + 2);
      lines = new THREE.GridHelper(size, size, "#ffffff", "#ffffff");
      lines.position.copy(this._onGround(Math.round((bounds.minX + bounds.maxX) / 2), Math.round((bounds.minZ + bounds.maxZ) / 2), 0.05));
      lines.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), groundNormal(this.site));
    } else {
      // Ground that is not even: the lines lie on it metre by metre and show its form
      const positions = [];
      const [x0, x1, z0, z1] = [Math.floor(bounds.minX) - 1, Math.ceil(bounds.maxX) + 1, Math.floor(bounds.minZ) - 1, Math.ceil(bounds.maxZ) + 1];
      const at = (x, z) => [x, heightAt(this.site, x, z) + 0.06, z];
      for (let x = x0; x <= x1; x++) for (let z = z0; z < z1; z++) positions.push(...at(x, z), ...at(x, z + 1));
      for (let z = z0; z <= z1; z++) for (let x = x0; x < x1; x++) positions.push(...at(x, z), ...at(x + 1, z));
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
      lines = new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({ color: "#ffffff" }));
    }
    lines.material.transparent = true;
    lines.material.opacity = this.terrainEdit ? 0.3 : 0.16;
    lines.material.depthWrite = false;
    this._gridMesh = lines;
    this._scene.add(lines);
  }

  /** The ray under the pointer and where it meets the ground (the sloped plane through the plot's centre). */
  /**
   * The object or plot border under the pointer: {id} or {edge} (the border's first corner), else empty.
   * The ray decides first; thin things it misses (a fence from above, a picket fence between its boards, a small
   * device) win over the area below when their outline on screen lies within a few pixels of the pointer. What is not
   * thin was missed for good: the outline of a tree or a house takes in much of the ground before and behind it.
   */
  _pickAt(event, ray) {
    const ground = (group) => ["path", "street"].includes(group?.userData.object?.kind);
    const borders = this._ground ? this._ground.children.filter((part) => part.userData.edge !== undefined) : [];
    const [hit] = ray.intersectObjects([...[...this._objects.values()].filter((group) => group.visible), ...borders], true);
    let edge;
    for (let node = hit?.object; node && edge === undefined; node = node.parent) edge = node.userData.edge;
    if (edge !== undefined) return { edge };
    const id = hit?.object.userData.objectId ?? null;
    if (id && !ground(this._objects.get(id))) return { id, part: partAt(hit) };
    const rect = this.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    let best = null;
    const areaOf = (outline) => Math.abs(outline.reduce((sum, p, i) => sum + p.x * outline[(i + 1) % outline.length].y - outline[(i + 1) % outline.length].x * p.y, 0)) / 2;
    const below = id && this._screenOutline(this._objects.get(id), rect);
    const room = below ? areaOf(below) / MUCH_LARGER : Infinity;
    const thin = (group) => {
      const box = this._localBox(group);
      return Math.min(box.max.x - box.min.x, box.max.z - box.min.z) <= SLIM;
    };
    // The slimmest outline wins
    const near = (group, found) => {
      const outline = this._screenOutline(group, rect);
      if (!outline || outlineDistance(outline, px, py) > PICK_SLOP) return;
      const area = areaOf(outline);
      if (group.userData.object && group.userData.object.kind !== "fence" && area > room) return;
      if (!best || area < best.area) best = { found, area };
    };
    for (const [other, group] of this._objects) if (group.visible && !ground(group) && thin(group)) near(group, { id: other });
    for (const part of borders) near(part, { edge: part.userData.edge });
    // The nearest energy line chooses the object it comes from, even over a lawn or path
    let line = PICK_SLOP;
    for (const flow of this._flows) {
      const screen = flow.points.map((point) => {
        const projected = point.clone().project(this._camera);
        return { x: ((projected.x + 1) / 2) * rect.width, y: ((1 - projected.y) / 2) * rect.height };
      });
      const distance = Math.min(...screen.slice(1).map((q, i) => segmentDistance(screen[i], q, px, py)));
      if (distance <= line) {
        line = distance;
        // The piece between two of its nodes (ends and route points) a new point goes into
        const nodes = flow.nodes.map((node) => {
          const projected = node.clone().project(this._camera);
          return { x: ((projected.x + 1) / 2) * rect.width, y: ((1 - projected.y) / 2) * rect.height };
        });
        const pieces = nodes.slice(1).map((q, i) => segmentDistance(nodes[i], q, px, py));
        best = { found: { id: flow.object.id, piece: pieces.indexOf(Math.min(...pieces)) }, area: 0 };
      }
    }
    return best?.found ?? (id ? { id } : {});
  }

  /** An object's box in its own frame (a rotated fence stays slim), kept until the object is built again. */
  _localBox(group) {
    group.updateMatrixWorld();
    let box = group.userData.localBox;
    if (!box) {
      box = new THREE.Box3();
      const inverse = group.matrixWorld.clone().invert();
      group.traverse((child) => {
        if (!child.isMesh || !child.geometry) return;
        child.geometry.computeBoundingBox();
        box.union(child.geometry.boundingBox.clone().applyMatrix4(new THREE.Matrix4().multiplyMatrices(inverse, child.matrixWorld)));
      });
      group.userData.localBox = box;
    }
    return box;
  }

  /** The outline on screen, in pixels, of an object's box in its own frame (a rotated fence stays slim). */
  _screenOutline(group, rect) {
    const box = this._localBox(group);
    if (box.isEmpty()) return null;
    const points = [];
    for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) {
      const point = new THREE.Vector3(x, y, z).applyMatrix4(group.matrixWorld).project(this._camera);
      if (point.z > 1) return null;
      points.push({ x: ((point.x + 1) / 2) * rect.width, y: ((1 - point.y) / 2) * rect.height });
    }
    return hull(points);
  }

  /**
   * The point to measure from or to under the pointer: a corner of an object near it (within a few
   * pixels on screen), else where the pointer meets an object or the ground.
   */
  _measurePoint(event) {
    const rect = this.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    let best = null;
    // Inside only what is still to be seen
    const hidden = new Set((this._put ?? []).map(([mesh]) => mesh.userData.objectId));
    for (const [id, group] of this._objects) {
      if (!group.visible || hidden.has(id)) continue;
      for (const corner of this._corners(group)) {
        const screen = corner.clone().project(this._camera);
        if (screen.z > 1) continue;
        const distance = Math.hypot(((screen.x + 1) / 2) * rect.width - px, ((1 - screen.y) / 2) * rect.height - py);
        if (distance <= MEASURE_SNAP && (!best || distance < best.distance)) best = { point: corner, distance };
      }
    }
    if (best) return best.point;
    const { ray, ground } = this._groundAt(event);
    const hit = ray.intersectObjects([...this._objects.values(), ...(this._inner ? [this._inner] : [])], true).find(isSeen);
    return hit?.point.clone() ?? ground;
  }

  /**
   * Where a measure snaps on an object: the corners of its footprint (its points for an area or a line,
   * else its width and depth, without roof overhangs) at its foot and at its top.
   */
  _corners(group) {
    const box = this._localBox(group);
    if (box.isEmpty()) return [];
    const object = group.userData.object ?? {};
    const points = (object.points ?? []).length
      ? object.points
      : object.width && object.depth
        ? [-1, 1].flatMap((sx) => [-1, 1].map((sz) => [(sx * object.width) / 2, (sz * object.depth) / 2]))
        : [[box.min.x, box.min.z], [box.min.x, box.max.z], [box.max.x, box.min.z], [box.max.x, box.max.z]];
    const levels = object.kind === "path" || object.kind === "street" ? [box.max.y] : [box.min.y, box.max.y];
    return points.flatMap(([x, z]) => levels.map((y) => new THREE.Vector3(x, y, z).applyMatrix4(group.matrixWorld)));
  }

  /** The measured points (none, a start, or start and end) and where the pointer is while the end is open. */
  _setMeasure(points, hover = null) {
    this._measure = points;
    if (!this._measureLine) {
      const material = new THREE.LineBasicMaterial({ color: "#ffd000", depthTest: false, transparent: true });
      this._measureLine = new THREE.Line(new THREE.BufferGeometry(), material);
      this._measureLine.renderOrder = 1000;
      const dot = new THREE.MeshBasicMaterial({ color: "#ffd000", depthTest: false, transparent: true });
      this._measureDots = [0, 1].map(() => {
        const mesh = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), dot);
        mesh.renderOrder = 1001;
        return mesh;
      });
      this._scene.add(this._measureLine, ...this._measureDots);
    }
    const ends = hover && points.length === 1 ? [points[0], hover] : points;
    this._measureLine.visible = ends.length === 2;
    if (ends.length === 2) this._measureLine.geometry.setFromPoints(ends);
    this._measureDots.forEach((mesh, index) => {
      mesh.visible = Boolean(points[index]);
      if (points[index]) mesh.position.copy(points[index]);
    });
    this._measureEnds = ends;
    this._invalidate();
  }

  /** The measure's text at the middle of its line: the length, and apart the run, the rise and the direction. */
  _placeMeasure() {
    const element = this.renderRoot.querySelector(".measure");
    if (!element) return;
    const ends = this.measuring ? this._measureEnds ?? [] : [];
    const scale = (this._camera.top - this._camera.bottom) / this._zoom / Math.max(this.clientHeight, 1);
    for (const mesh of this._measureDots ?? []) mesh.scale.setScalar(Math.max(scale * 5, 0.02));
    if (ends.length !== 2) {
      element.classList.add("hidden");
      return;
    }
    const [a, b] = ends;
    const run = Math.hypot(b.x - a.x, b.z - a.z);
    const rise = b.y - a.y;
    // Compass direction from the first point to the second: the scene's -z is north rotated by the plot's north
    const bearing = ((Math.atan2(b.x - a.x, -(b.z - a.z)) / RAD + (this.site?.north ?? 0)) % 360 + 360) % 360;
    const middle = a.clone().add(b).multiplyScalar(0.5).project(this._camera);
    const rect = this.getBoundingClientRect();
    const signed = `${rise >= 0 ? "+" : "−"}${length(Math.abs(rise))}`;
    element.innerHTML = "";
    element.append(length(a.distanceTo(b)));
    const sub = document.createElement("span");
    sub.className = "sub";
    sub.textContent = `${t("waagrecht")} ${length(run)} · ${t("Höhe")} ${signed} · ${Math.round(bearing)}°`;
    element.append(sub);
    element.classList.remove("hidden");
    element.style.left = `${Math.round(((middle.x + 1) / 2) * rect.width)}px`;
    element.style.top = `${Math.round(((1 - middle.y) / 2) * rect.height)}px`;
  }

  /** The ground under a point of the screen, without one under its middle. */
  _groundAt(event) {
    const rect = this.getBoundingClientRect();
    const pointer = event
      ? new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1)
      : new THREE.Vector2(0, 0);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(pointer, this._camera);
    let ground = ray.ray.intersectPlane(new THREE.Plane(groundNormal(this.site), 0), new THREE.Vector3());
    for (let attempt = 0; attempt < 5 && ground; attempt++) {
      const height = heightAt(this.site, ground.x, ground.z);
      if (Math.abs(height - ground.y) < 0.02) break;
      // An area lies higher or lower here: meet the level at its height instead
      ground = ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -height), new THREE.Vector3()) ?? ground;
    }
    return { ray, ground };
  }

  _bindPointer() {
    const canvas = this._renderer.domElement;
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      // By how far the wheel turned: a notch zooms a little, a touchpad's many small steps add up smoothly
      const pixels = event.deltaY * (event.deltaMode === 1 ? 33 : event.deltaMode === 2 ? 400 : 1);
      this.zoom(Math.exp(-Math.min(Math.max(pixels, -120), 120) * WHEEL_ZOOM), event);
    }, { passive: false });
    canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    canvas.addEventListener("pointerleave", () => {
      if (this._ghostMesh) this._ghostMesh.visible = false;
      this._invalidate();
    });
    canvas.addEventListener("pointerdown", (event) => {
      canvas.setPointerCapture(event.pointerId);
      this._pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (this._pointers.size === 2) {
        // Two fingers: zoom by their distance, move the view by their middle
        const [a, b] = [...this._pointers.values()];
        this._drag = {
          pinch: true, distance: Math.hypot(a.x - b.x, a.y - b.y) || 1, angle: Math.atan2(b.y - a.y, b.x - a.x),
          azimuth: this._azimuth, tilt: Math.min(this._tilt, VIEW_TILT.max),
          x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, mode: null,
          pivot: this._pivot({ clientX: (a.x + b.x) / 2, clientY: (a.y + b.y) / 2 }),
        };
        return;
      }
      if (event.button === 2) {
        this._drag = { orbit: true, x: event.clientX, y: event.clientY, azimuth: this._azimuth, tilt: Math.min(this._tilt, VIEW_TILT.max), pivot: this._moved ? this._pivot() : null };
        return;
      }
      const pan = { pan: true, x: event.clientX, y: event.clientY, target: this._target.clone() };
      if (this.measuring) {
        this._drag = { ...pan, pan: false, measure: true };
        return;
      }
      if (this.editing && (this.placing || this.terrainEdit)) {
        this._drag = { ...pan, pan: false, place: true };
        return;
      }
      const picking = this.editing && !this.plotEdit;
      const { ray, ground } = this._groundAt(event);
      const { id = null, edge = null, piece = null, part = null } = picking ? this._pickAt(event, ray) : {};
      // Only chosen objects are dragged; on anything else a drag moves the view and a click selects.
      // With Ctrl or Cmd a click adds an object to the choice or takes it out
      const toggle = event.ctrlKey || event.metaKey;
      const chosen = id === this.selected || (this.also ?? []).includes(id);
      // A chosen object with Ctrl held: a click takes it out of the choice, a drag moves it on the fine grid
      if (picking && (!chosen || edge !== null)) {
        this._drag = { ...pan, pick: id, edge, toggle };
        return;
      }
      // Dragging the line of the selected object lays a new point of it there
      if (picking && piece !== null && id === this.selected) {
        this._drag = { x: event.clientX, y: event.clientY, lineInsert: true, id, index: piece };
        return;
      }
      if (id && ground && event.shiftKey) {
        const group = this._objects.get(id);
        const start = Math.atan2(ground.x - group.position.x, ground.z - group.position.z) / RAD;
        this._drag = { rotate: true, id, group, start, rotation: group.userData.object.rotation ?? 0, moved: false };
      } else if (id && ground) {
        const group = this._objects.get(id);
        // The other chosen objects move along, each from where it stood
        const others = [this.selected, ...(this.also ?? [])].filter((other) => other && other !== id).map((other) => this._objects.get(other)).filter(Boolean)
          .map((other) => ({ group: other, x: other.userData.object.x ?? 0, z: other.userData.object.z ?? 0 }));
        this._drag = { id, group, part, px: event.clientX, py: event.clientY, dx: group.position.x - ground.x, dz: group.position.z - ground.z, moved: false,
          from: { x: group.userData.object.x ?? 0, z: group.userData.object.z ?? 0 }, others, toggle };
      } else {
        this._drag = pan;
      }
    });
    canvas.addEventListener("pointermove", (event) => {
      if (this._pointers.has(event.pointerId)) this._pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      const drag = this._drag;
      // A dragged object moves its shadow; the view or the placing preview only the picture
      if (drag || this.placing) this._invalidate(Boolean(drag && !drag.lineInsert && (drag.id || drag.rotate)));
      if (!drag) {
        if (this.measuring && this._measure?.length === 1) {
          const point = this._measurePoint(event);
          if (point) this._setMeasure([this._measure[0]], point);
        }
        if (this.placing && this._ghostMesh) {
          const { ground } = this._groundAt(event);
          this._ghostMesh.visible = Boolean(ground);
          if (ground) {
            const x = this._round(ground.x, event);
            const z = this._round(ground.z, event);
            this._ghostMesh.position.copy(this._onGround(x, z, 0.1));
            this._ghostMesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), groundNormal(this.site, x, z));
          }
        }
        return;
      }
      const scale = (this._camera.top - this._camera.bottom) / this._zoom / this.clientHeight;
      const panBy = (dx, dy) => {
        const right = new THREE.Vector3().setFromMatrixColumn(this._camera.matrixWorld, 0);
        const up = new THREE.Vector3().setFromMatrixColumn(this._camera.matrixWorld, 1).setY(0);
        // Seen at a slant the ground is foreshortened up the screen: the view moves farther there so
        // the ground stays under the pointer
        const forward = up.length();
        up.divideScalar(Math.max(forward, 0.2) ** 2);
        const move = right.multiplyScalar(-dx * scale).add(up.multiplyScalar(dy * scale));
        this._target.copy(drag.target).add(new THREE.Vector3(move.x, 0, move.z));
      };
      if (drag.pinch) {
        const [a, b] = [...this._pointers.values()];
        if (!a || !b) return;
        const [dx, dy] = [(a.x + b.x) / 2 - drag.x, (a.y + b.y) / 2 - drag.y];
        const spread = Math.hypot(a.x - b.x, a.y - b.y) - drag.distance;
        let turn = Math.atan2(b.y - a.y, b.x - a.x) - drag.angle;
        turn = Math.atan2(Math.sin(turn), Math.cos(turn));
        // Two fingers moved up or down together tilt; anything else zooms, turns and moves
        const fingers = { clientX: (a.x + b.x) / 2, clientY: (a.y + b.y) / 2 };
        if (!drag.mode && (Math.hypot(dx, dy, spread) > TOUCH_DECIDE || Math.abs(turn) > TOUCH_TURN)) {
          drag.mode = Math.abs(dy) > 2 * Math.abs(dx) && Math.abs(spread) < TOUCH_DECIDE && Math.abs(turn) < TOUCH_TURN ? "tilt" : "free";
        }
        if (drag.mode === "tilt") {
          this._tilt = Math.min(Math.max(drag.tilt + dy * 0.006, VIEW_TILT.min), VIEW_TILT.max);
          this._around(drag.pivot, { clientX: drag.x, clientY: drag.y });
          return;
        }
        if (!drag.mode) return;
        // A turn starts only past a small angle, so zooming does not twist the view
        if (!drag.turning && Math.abs(turn) > TOUCH_TURN) drag.turning = Math.sign(turn) * TOUCH_TURN;
        if (drag.turning) this._azimuth = drag.azimuth - ((turn - drag.turning) * 180) / Math.PI;
        // The ground between the fingers stays between them
        this._around(drag.pivot, fingers, drag.distance / Math.max(Math.hypot(a.x - b.x, a.y - b.y), 1));
        return;
      }
      if (drag.orbit) {
        this._azimuth = drag.azimuth - (event.clientX - drag.x) * 0.4;
        this._tilt = Math.min(Math.max(drag.tilt + (event.clientY - drag.y) * 0.006, VIEW_TILT.min), VIEW_TILT.max);
        if (drag.pivot) this._around(drag.pivot);
        else this._fit();
        return;
      }
      if (drag.lineInsert) {
        if (!drag.started && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < CLICK_SLOP) return;
        const { ground } = this._groundAt(event);
        if (!ground) return;
        const [x, z] = [this._round(ground.x, event), this._round(ground.z, event)];
        if (!drag.started) {
          drag.started = true;
          this.dispatchEvent(new CustomEvent("route-add", { detail: { id: drag.id, index: drag.index, x, z } }));
        }
        this._lineDrag = { id: drag.id, index: drag.index, x, z };
        this._readout(event, `${length(x)} · ${length(z)}`);
        return;
      }
      if (drag.measure) {
        // A click sets a point; dragging moves the view instead
        if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < CLICK_SLOP) return;
        drag.measure = false;
        drag.pan = true;
      }
      if (drag.place) {
        // A click places; dragging further moves the view instead
        if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 6) return;
        drag.place = false;
        drag.pan = true;
      }
      if (drag.rotate) {
        const { ground } = this._groundAt(event);
        if (!ground) return;
        const angle = Math.atan2(ground.x - drag.group.position.x, ground.z - drag.group.position.z) / RAD;
        // Clockwise seen from above, in steps
        const step = event.altKey ? 1 : fineStep(event, ROTATE_SNAP);
        const rotation = Math.round(((Math.round((drag.rotation - (angle - drag.start)) / step) * step % 360 + 360) % 360) * 10) / 10;
        placeObject(drag.group, drag.group.userData.object, this.site, { rotation });
        drag.value = rotation;
        drag.moved = true;
        this._readout(event, `${rotation}°`);
        this._box?.update();
        return;
      }
      if (drag.pan) {
        panBy(event.clientX - drag.x, event.clientY - drag.y);
        this._fit();
        return;
      }
      // A hand trembles on a click
      if (!drag.moved && Math.hypot(event.clientX - drag.px, event.clientY - drag.py) < CLICK_SLOP) return;
      const { ground } = this._groundAt(event);
      if (!ground) return;
      const x = this._round(ground.x + drag.dx, event);
      const z = this._round(ground.z + drag.dz, event);
      placeObject(drag.group, drag.group.userData.object, this.site, { x, z });
      for (const other of drag.others ?? []) {
        other.to = { x: Math.round((other.x + x - drag.from.x) * 100) / 100, z: Math.round((other.z + z - drag.from.z) * 100) / 100 };
        placeObject(other.group, other.group.userData.object, this.site, other.to);
      }
      drag.moved = true;
      drag.x = x;
      drag.z = z;
      this._readout(event, `${length(x)} · ${length(z)}`);
      this._box?.update();
      for (const outline of this._alsoBoxes ?? []) outline.update();
    });
    const end = (event) => {
      this._pointers.delete(event.pointerId);
      const drag = this._drag;
      this._drag = null;
      this._hideReadout();
      if (drag?.lineInsert) {
        const moved = this._lineDrag;
        this._lineDrag = null;
        if (drag.started && moved) this.dispatchEvent(new CustomEvent("route-move", { detail: moved }));
        this._refreshHandles();
      } else if (drag?.measure && event.type === "pointerup") {
        const point = this._measurePoint(event);
        if (point) this._setMeasure(this._measure?.length === 1 ? [this._measure[0], point] : [point]);
      } else if (drag?.place && event.type === "pointerup") {
        const { ground } = this._groundAt(event);
        if (!ground) return;
        const [x, z] = [this._round(ground.x, event), this._round(ground.z, event)];
        // On the terrain a click sets a height point at the ground's height there; else it places the object picked
        if (this.terrainEdit) this.dispatchEvent(new CustomEvent("height-add", { detail: { x, z, height: Math.round(heightAt(this.site, x, z) * 20) / 20 } }));
        else this.dispatchEvent(new CustomEvent("place", { detail: { x, z } }));
      } else if (drag?.edge !== null && drag?.edge !== undefined && event.type === "pointerup" && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < CLICK_SLOP) {
        this.dispatchEvent(new CustomEvent("border-select", { detail: { index: drag.edge } }));
      } else if (drag && "pick" in drag && event.type === "pointerup" && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < CLICK_SLOP) {
        this.dispatchEvent(new CustomEvent("select", { detail: { id: drag.pick, toggle: drag.toggle } }));
      } else if (drag?.id && !drag.moved && !drag.rotate && event.type === "pointerup" && drag.toggle) {
        this.dispatchEvent(new CustomEvent("select", { detail: { id: drag.id, toggle: true } }));
      } else if (drag?.id && !drag.moved && !drag.rotate && event.type === "pointerup" && (this.also ?? []).length) {
        // A plain click on one of several chosen objects chooses it alone
        this.dispatchEvent(new CustomEvent("select", { detail: { id: drag.id } }));
      } else if (drag?.id && !drag.moved && !drag.rotate && event.type === "pointerup") {
        this.dispatchEvent(new CustomEvent("part", { detail: { id: drag.id, part: drag.part } }));
      } else if (drag?.moved && drag.rotate) {
        this.dispatchEvent(new CustomEvent("rotate", { detail: { id: drag.id, rotation: drag.value } }));
      } else if (drag?.moved) {
        const also = (drag.others ?? []).filter((other) => other.to).map((other) => ({ id: other.group.userData.object.id, ...other.to }));
        this.dispatchEvent(new CustomEvent("move", { detail: { id: drag.id, x: drag.x, z: drag.z, also } }));
      }
    };
    canvas.addEventListener("pointerup", end);
    canvas.addEventListener("pointercancel", end);
  }
}

/** Dots of the energy flows: hidden where the still picture's depth is nearer than they are. */
const SHADE_UNKNOWN = "#8d96a0";

const HANDLE_ICONS = {
  move: html`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/></svg>`,
  plus: html`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>`,
  trash: html`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>`,
  rotate: html`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 3.5v5h-5"/></svg>`,
};

customElements.define("sf-site-scene", SfSiteScene);
