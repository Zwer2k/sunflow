import { LitElement, html, svg, css, keyed, nothing } from "../../vendor/lit-all.min.js";
import { confirmDialog } from "./dialog.js";
import "./picker.js";
import { doorGlassCard } from "./door-glass.js";
import { wellCard } from "./well-card.js";
import { wellsOn } from "../lib/site/wells.js";
import { PlanPictures } from "./plan-picture.js";
import { floorShort } from "./facade-editor.js";
import { HEIGHTS, ceilingOf, heightLines, livingArea, partsOfRoof, slopesIn } from "../lib/site/attic.js";
import { drawOpeningFor, drawStairs, floorName, stairsBelowTitle, stairsCard, stairsTitle, stairsWord, stepsText } from "./plan-stairs.js";
import { fitting, pictureIn } from "../lib/plan-photo.js";
import { enlarged, homography, inSight, matrix3d, taken } from "../lib/site/homography.js";
import { icon } from "../lib/site/icons.js";
import { metres, sizeNote, typed } from "../lib/site/lengths.js";
import { BASEMENT, atticOf, autoOpenings, cellarWindow, cornerGaps, facadeLength, facing, floorHeight, floorsOf, freePlace, hasFloor, inBasement, isLeaf, isSpread, offsetFrom, openingSize, placeOn, sticksOut, storeys, stretches, wingOwner } from "../lib/site/openings.js";
import {
  DOOR_LEAST, OUTER_WALL, along, clearAttic, clearOutline, digBasement, distance, divide, doorIn, doorWall, facadeAt, facadePlace, fillBasement, fitAttic, forth, heading, houseCorners, innerAt, innerMet, innerWalls, inside, isOpen, isPlanned, join, labelPlace, leansOn,
  middle, giveWay, moveWall, nearest, openWall, outerFacades, planOf, planOpenings, planOutline, reach, refitPlans, roomHue, roomSpan, shellFor, shellOf, takenAt, thickAt, thickenWall, usualInner, wallFaces, wholeWall,
} from "../lib/site/rooms.js";
import { entityValue, matching, roomStates, roomWords } from "../lib/site/room-states.js";
import { LEAST_STAIRS, drawnStairs, freeArea, openingsIn, proposeStairs, stairGeometry, stairHeight, standsOver } from "../lib/site/stairs.js";
import { uiSheet } from "../lib/ui.js";
import { t } from "../lib/i18n.js";

// Clear distances step by this (metres), with Alt finer; a wall catches at others in line within CATCH pixels
const STEP = 0.05;
const FINE = 0.01;
const CATCH = 10;
// Over a picture of the plan its lines count, not walls further off than this (metres); stairs nearly always stand at one
const CATCH_TRACED = 0.08;
const CATCH_STAIRS_TRACED = 0.2;
// How near a press must be to a wall, door or window, in pixels: with the mouse, with a finger
const GRIP = { mouse: 7, touch: 18 };
// On stairs a wall, door or window beside them only so near, and the rings that size the stairs (mouse only)
const GRIP_ON_STAIRS = 3;
const GRIP_RING = 8;
// Drawn shorter than this stairs are put as with a click (metres)
const LEAST_DRAWN = 0.6;
// What stays free at a door for people to pass (metres)
const DOORWAY = 0.8;
const SLOP = 5;
// Pixels a drawn wall is led before its direction is taken from them, and how far to the side it then turns round a corner
const LEAD = 24;
const TURN = 40;
const DOOR = 0.9;
// Below this width of its place the plan takes the whole screen (pixels)
const NARROW = 720;
// The narrowest a room, window or door is typed (metres), and what walls may measure (centimetres), as the scene's model takes them
const LEAST = 0.2;
const LEAST_OPENING = 0.3;
const OUTER_CM = [5, 120];
const BASEMENT_M = [1.8, 6];
const KNEE_MOST = 3;
// As many as the scene's model takes
const MOST_ENTITIES = 20;
const CEILING_M = [1.8, 6];
const CEILING_USUAL = 2.5;
const INNER_CM = [3, 60];
// How large a house may be, and how far round it dimension chains stand on a building plan (metres)
const HOUSE = [2, 100];
const CHAINS = 2.5;
const NAMES = [t("Wohnzimmer"), t("Küche"), t("Bad"), t("WC"), t("Flur"), t("Schlafzimmer"), t("Kinderzimmer"), t("Arbeitszimmer"), t("Abstellraum"), t("Technik")];
const DOOR_TYPES = { door: t("Tür"), glass: t("Glastür"), open: t("Durchgang") };
const OPENING_TYPES = { window: t("Fenster"), french_door: t("Terrassentür"), door: t("Haustür"), garage_door: t("Tor") };
const SIDES = { front: t("vorn"), back: t("hinten"), left: t("links"), right: t("rechts") };
const round = (value, step = FINE) => Math.round(Math.round(value / step) * step * 100) / 100;
/** A length in metres told in centimetres. */
const centimetres = (value) => metres(value * 100, Math.abs(value * 100 - Math.round(value * 100)) < 0.05 ? 0 : 1);
const drawn = (ring) => `M${ring.map(([x, z]) => `${x.toFixed(3)} ${z.toFixed(3)}`).join("L")}Z`;
const minus = (a, b) => [a[0] - b[0], a[1] - b[1]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const left = ([x, z]) => [-z, x];

// The sides of stairs with the axis they lie across and which end of the rectangle they are
const EDGES = { left: [0, 0], right: [0, 1], back: [1, 0], front: [1, 1] };

export { floorName };

/**
 * The floor plan of a building, filling the place it is put in: rooms made by dividing the floor with
 * walls. With the wall tool a click in a room puts a wall straight across it, from the wall nearest to
 * the pointer; dragging draws one along the way of the pointer, round a corner where it turns. What is
 * there is dragged with the other tools, with the wall tool only the wall chosen or just put. The panel
 * beside it names rooms and takes exact measures.
 *
 * Events: "edit" {mutate(object)}, "floor" {floor}, "close", "undo", "redo", "save", "inside" {floor} to look at it in 3D, "facade" {wing, side, index} to shape a window.
 */
export class SunflowFloorPlan extends LitElement {
  static properties = {
    // Id of the property, the building and the floor of it shown
    site: {},
    object: { attribute: false },
    // The ground's height before a facade: groundOf(wing, side) as groundAt in lib/site/build.js
    groundOf: { attribute: false },
    floor: { type: Number },
    // The tool it opens with; null: what the floor asks for
    startTool: { attribute: false },
    // Compass direction the plot's back faces
    north: { type: Number },
    // Whether something can be taken back or done again
    steps: { attribute: false },
    // What the scene's check refuses, as texts
    errors: { attribute: false },
    // Something is not saved yet, and whether it cannot be now
    unsaved: { type: Boolean },
    blocked: { type: Boolean },
    // PV modules that find room on the building; null: not known
    modules: { type: Number },
    // Home Assistant's areas, all of its entities to choose from (both loaded when asked for) and the states of those the rooms have
    areas: { attribute: false },
    entityList: { attribute: false },
    states: { attribute: false },
    _tool: { state: true },
    _chosen: { state: true },
    _ghost: { state: true },
    _draft: { state: true },
    _view: { state: true },
    _size: { state: true },
    // Why something just asked for was not done
    _note: { state: true },
    // The size of the chosen room that was last in hand, 0 across or 1 deep, and the sides told to give way for it
    _axis: { state: true },
    _sides: { state: true },
    // The room (its id) at which alone a wall moves; null: all of it
    _part: { state: true },
    // The step a picture of the building plan is being laid under it with, or null
    _picturing: { state: true },
    // A picture is held over the page
    _dropping: { state: true },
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
    /* A picture of a plan is white paper, in the dark theme too: here the light one's colours hold (base.css) */
    .board.paper { --sf-bg: #ffffff; --sf-surface: #ffffff; --sf-text: #1b1f24; --sf-muted: #59636e; --sf-border: #d8dee4; --sf-subtle: #f5f7fa;
      --sf-primary: #0b5cad; --sf-primary-text: #08427d; --sf-primary-bg: #eaf3fc; color: var(--sf-text); }
    /* What is drawn lets its lines through */
    .paper .outer { fill: var(--sf-primary); opacity: 0.32; }
    .paper .walls { opacity: 0.6; }
    .paper .inner { stroke: var(--sf-primary); }
    .paper .inner.warm { stroke: #d9480f; }
    .paper .gap { fill-opacity: 0.6; }
    .paper .auto .gap { fill: none; }
    .paper .auto .thin { stroke: var(--sf-primary); stroke-dasharray: 3 3; }
    .drop { position: absolute; inset: 10px; z-index: 6; display: grid; place-items: center; border: 2px dashed var(--sf-primary); border-radius: 12px; background: color-mix(in srgb, var(--sf-primary-bg) 85%, transparent); color: var(--sf-primary-text); font-weight: 600; pointer-events: none; }
    .card { display: flex; flex-direction: column; gap: 8px; padding: 10px; border: 1px solid var(--sf-border); border-radius: 10px; background: var(--sf-subtle); }
    .check { display: flex; gap: 8px; align-items: center; cursor: pointer; }
    .card h4 { margin: 0; font-size: 13px; }
    .board { position: relative; min-width: 0; min-height: 0; background: var(--sf-bg); overflow: hidden; }
    svg.plan { position: absolute; inset: 0; width: 100%; height: 100%; touch-action: none; user-select: none; -webkit-user-select: none; cursor: default; }
    svg.plan.wall, svg.plan.door, svg.plan.window, svg.plan.stairs { cursor: crosshair; }
    svg.plan.panning { cursor: grabbing; }
    svg.plan:focus { outline: none; }
    .room { stroke: none; }
    .earth { stroke: var(--sf-muted); opacity: 0.45; }
    .room.chosen { stroke: var(--sf-primary); stroke-width: 3px; vector-effect: non-scaling-stroke; }
    .outer { fill: var(--sf-text); fill-rule: evenodd; }
    .inner { stroke: var(--sf-text); }
    .inner.warm { stroke: var(--sf-primary); }
    .high { fill: none; stroke: var(--sf-primary); stroke-width: 1.2px; stroke-dasharray: 7 4; vector-effect: non-scaling-stroke; opacity: 0.75; }
    .high.low { stroke-dasharray: 2 4; }
    text.high { fill: var(--sf-primary); stroke: none; opacity: 1; }
    .dormer { fill: none; stroke: var(--sf-muted); stroke-width: 1.5px; vector-effect: non-scaling-stroke; }
    .skylight { fill: #6fb3d9; fill-opacity: 0.18; stroke: #6fb3d9; stroke-width: 1.5px; vector-effect: non-scaling-stroke; }
    .below { stroke: var(--sf-muted); stroke-width: 1px; stroke-dasharray: 4 4; vector-effect: non-scaling-stroke; opacity: 0.7; }
    .gap { fill: var(--sf-surface); }
    .thin { fill: none; stroke: var(--sf-text); stroke-width: 1.3px; vector-effect: non-scaling-stroke; }
    .glass { stroke: #3d8bd0; stroke-width: 2px; }
    .auto .thin { opacity: 0.5; }
    .open { stroke-dasharray: 5 4; }
    .well { fill: color-mix(in srgb, var(--sf-text) 8%, transparent); }
    .halo { fill: none; stroke: var(--sf-primary); stroke-width: 2.5px; vector-effect: non-scaling-stroke; }
    .step { fill: var(--sf-surface); stroke: var(--sf-text); stroke-width: 1px; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
    .walk { fill: none; stroke: var(--sf-primary); stroke-width: 1.5px; stroke-linecap: round; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
    circle.walk { fill: var(--sf-surface); }
    .hole { fill: color-mix(in srgb, var(--sf-text) 18%, transparent); }
    .hole.chosen { stroke: var(--sf-primary); stroke-width: 5px; }
    .hole.chosen rect { vector-effect: non-scaling-stroke; }
    .from-below .step { fill: var(--sf-subtle); stroke: var(--sf-muted); fill-opacity: 0.75; }
    .drawn .step { stroke: var(--sf-primary); }
    .paper .step { fill: none; stroke: var(--sf-primary); }
    .word rect { fill: var(--sf-surface); stroke: var(--sf-border); stroke-width: 1px; vector-effect: non-scaling-stroke; }
    .ring { fill: var(--sf-surface); stroke: var(--sf-primary); stroke-width: 2px; vector-effect: non-scaling-stroke; }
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
    .zoom button[aria-pressed="true"] { background: var(--sf-primary-bg); color: var(--sf-primary-text); border-color: var(--sf-primary); }
    .zoom button { width: 34px; height: 34px; padding: 0; display: grid; place-items: center; border-radius: 9px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); cursor: pointer; }
    aside { border-left: 1px solid var(--sf-border); padding: 12px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; min-height: 0; }
    aside h3 { margin: 0; font-size: 14px; display: flex; align-items: center; gap: 8px; }
    aside h3 span { flex: 1; }
    aside p { margin: 0; font-size: 12px; color: var(--sf-muted); }
    aside .alert { padding: 8px 10px; font-size: 12.5px; }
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
    .sized { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
    .sides { display: grid; grid-template-columns: 1fr 1fr; border: 1px solid var(--sf-border); border-radius: 8px; overflow: hidden; }
    .sides button { min-height: 28px; padding: 0 4px; border: 0; background: var(--sf-surface); color: var(--sf-muted); font: inherit; font-size: 12px; cursor: pointer; }
    .sides button:hover { background: var(--sf-subtle); }
    .sides button[aria-pressed="true"] { background: var(--sf-primary-bg); color: var(--sf-primary-text); font-weight: 600; }
    @media (any-pointer: coarse) { .sides button { min-height: 36px; } }
    .chips { display: flex; flex-wrap: wrap; gap: 5px; }
    .chips button { padding: 4px 10px; border-radius: 999px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); font: inherit; font-size: 12px; cursor: pointer; }
    .chips button:hover { background: var(--sf-subtle); }
    .chips button[aria-pressed="true"] { background: var(--sf-primary-bg); border-color: var(--sf-primary); color: var(--sf-primary-text); }
    .chips span { align-self: center; font-size: 12px; color: var(--sf-muted); }
    .tie { display: grid; gap: 8px; }
    .tie ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 2px; }
    .tie li { display: flex; align-items: center; gap: 6px; min-height: 32px; }
    .tie li span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .tie li button { width: 32px; height: 32px; padding: 0; display: grid; place-items: center; border: 0; border-radius: 8px; background: none; color: var(--sf-muted); cursor: pointer; }
    .tie li button:hover { background: var(--sf-subtle); }
    .chips .icon { vertical-align: -3px; margin-right: 4px; }
    .forms { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 5px; }
    .forms button { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 6px 2px 5px; border: 1px solid var(--sf-border); border-radius: 9px; background: var(--sf-surface); color: var(--sf-text); font: inherit; font-size: 11.5px; cursor: pointer; }
    .forms button:hover { background: var(--sf-subtle); }
    .forms button[aria-pressed="true"] { background: var(--sf-primary-bg); border-color: var(--sf-primary); color: var(--sf-primary-text); font-weight: 600; }
    .printed { display: flex; align-items: center; gap: 6px; font-size: 14px; color: var(--sf-text); }
    .field .printed input { width: 58px; text-align: center; }
    .steps { display: none; }
    @media (any-pointer: coarse) { .steps { display: grid; } }
    .wide { display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 36px; width: 100%; }
    .danger { color: var(--sf-error-text); }
    /* The page's own ones are hidden only behind the plan on a phone */
    header .square { width: 36px; height: 36px; padding: 0; display: none; place-items: center; }
    :host([narrow]) header .square { display: grid; flex: none; }
    /* On a phone the plan takes the whole screen, what is chosen opens below it */
    :host([narrow]) { position: fixed !important; inset: 0 !important; z-index: 60 !important; border: 0; border-radius: 0; grid-template: auto minmax(0, 1fr) auto / minmax(0, 1fr); }
    :host([narrow]) aside { border-left: 0; border-top: 1px solid var(--sf-border); height: 34vh; box-sizing: border-box; }
    :host([narrow]) .tools { bottom: 8px; padding: 4px; }
    :host([narrow]) .tools button { min-width: 54px; padding: 6px 3px 5px; }
    :host([narrow]) .zoom button:not(.sheet), :host([narrow]) header .title, :host([narrow]) header .done span { display: none; }
    :host([narrow]) .zoom { bottom: 78px; }
    :host([narrow]) .zoom button { width: 42px; height: 42px; border-radius: 50%; box-shadow: var(--sf-shadow-md); }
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
    this._note = null;
    this._axis = null;
    this._sides = [null, null];
    this._part = null;
    // Sizes typed in, by building, floor, room and direction: {order, clear}; the one typed longest ago gives way first
    this._typed = new Map();
    this._told = null;
    this._drag = null;
    // The place of the wall put last, and a number that changes with every choice
    this._fresh = null;
    this._choice = 0;
    // The modules there were before the house got another size
    this._carried = null;
    this._fingers = new Map();
    // What is to be chosen once another floor is shown
    this._meant = null;
    this._picturing = null;
    this._dropping = false;
    this._pictures = new PlanPictures(this);
    this._keys = (event) => this._key(event);
    this._pasted = (event) => {
      const file = pictureIn(event.clipboardData);
      // Spreadsheets give a picture of their cells along with the text meant for a field
      const typing = event.composedPath()[0]?.tagName === "INPUT" && event.clipboardData.types.includes("text/plain");
      if (!file || typing) return;
      event.preventDefault();
      this._underlay(file);
    };
    // Anywhere on the page: a file dropped beside the plan would else be opened in place of it
    this._dragged = (event) => {
      if (![...(event.dataTransfer?.types ?? [])].includes("Files")) return;
      event.preventDefault();
      this._dropping = event.type === "dragover";
      const file = event.type === "drop" ? pictureIn(event.dataTransfer) : null;
      if (file) this._underlay(file);
    };
    this._dragging = ["dragover", "dragleave", "drop"];
  }

  connectedCallback() {
    super.connectedCallback();
    // Before the page's own keys: while the plan is open they are the plan's
    window.addEventListener("keydown", this._keys, true);
    window.addEventListener("paste", this._pasted);
    for (const type of this._dragging) window.addEventListener(type, this._dragged);
    this._watch = new ResizeObserver(() => this._measure());
    this._watch.observe(this);
    if (this.parentElement) this._watch.observe(this.parentElement);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    window.removeEventListener("keydown", this._keys, true);
    window.removeEventListener("paste", this._pasted);
    for (const type of this._dragging) window.removeEventListener(type, this._dragged);
    this._watch.disconnect();
  }

  _measure() {
    // By the place it is put in: its own width changes with the layout
    this.toggleAttribute("narrow", (this.parentElement?.clientWidth || this.clientWidth) < NARROW);
    const board = this.renderRoot.querySelector(".board");
    if (board?.clientWidth) this._size = { width: board.clientWidth, height: board.clientHeight };
  }

  willUpdate(changed) {
    if (changed.has("floor") || (changed.has("object") && changed.get("object")?.id !== this.object?.id)) {
      this._chosen = this._meant;
      this._meant = null;
      this._ghost = null;
      this._view = null;
      this._note = null;
      this._fresh = null;
      this._axis = null;
      this._sides = [null, null];
      this._part = null;
      // A floor without rooms starts with what makes them
      this._tool = this.startTool ?? (isPlanned(this.object, this.floor) ? "pick" : "wall");
      this._picturing = null;
    }
    this._pictures.show(this.site, this.object.id, this.floor);
    if (changed.has("object") && !this._drag) this._draft = null;
    this._derive();
    if (this._told) {
      const index = this._plan.rooms.findIndex(({ id }) => id === this._told.id);
      if (index >= 0) this._remember(index, this._told.axis);
      this._told = null;
    }
    // What is chosen may be gone (taken back, or its wall removed)
    if (this._chosen?.type === "wall" && !this._chosenWall()) this._chosen = null;
    if (this._chosen?.type === "facade" && !this._chosenFacade()) this._chosen = null;
    if (this._chosen?.type === "room" && !this._plan.rooms.some((room) => room.id === this._chosen.id)) this._chosen = null;
    if (this._chosen?.type === "door" && !this._plan.doors[this._chosen.index]) this._chosen = null;
    if (this._chosen?.type === "stairs" && !this._stairs[this._chosen.index]) this._chosen = null;
    if (this._chosen?.type === "opening" && !this._fromBelow[this._chosen.index]) this._chosen = null;
    if (this._chosen?.type === "window" && !this._openings.some((entry) => this._isChosen(entry))) this._chosen = null;
  }

  firstUpdated() {
    this._measure();
  }

  /** What is drawn and pressed on, worked out from the building. */
  _derive() {
    const object = this.object;
    this._plan = this._draft ?? planOf(object, this.floor);
    this._shell = shellFor(this._plan, shellOf(object, this.floor));
    this._outline = this._shell.outline;
    this._outer = this._shell.outer;
    this._inner = usualInner(this._shell.inner);
    this._walls = innerWalls(this._plan, this._outline);
    this._openings = this._drag?.openings ?? planOpenings(object, this.floor);
    this._clear = this._plan.rooms.map((room) => this._faces(room));
    this._height = stairHeight(object, this.floor);
    this._stairs = this._plan.stairs.map((stairs) => ({ stairs, ...stairGeometry(stairs, this._height) }));
    this._fromBelow = openingsIn(object, this.floor).map((entry) => ({ ...entry, ...stairGeometry(entry.stairs, stairHeight(object, this.floor - 1)) }));
    // What of the floor is none to stand on
    this._taken = [...this._stairs.flatMap(({ flights }) => flights), ...this._fromBelow.flatMap(({ boxes }) => boxes)];
    this._deriveAttic();
  }

  get _inAttic() {
    return this.floor === atticOf(this.object);
  }

  /** What the roof makes of an attic: the living space of its rooms, the lines of its heights, and what is on the slopes. */
  _deriveAttic() {
    if (!this._inAttic) {
      this._living = null;
      return;
    }
    if (this._tool === "stairs") this._tool = "pick";
    const free = ([x, z]) => !this._taken.some(([x0, z0, x1, z1]) => x > x0 && x < x1 && z > z0 && z < z1);
    this._living = this._clear.map((ring) => livingArea(this.object, ring, free));
    const { width, depth, floors, attic, roof, roof_parts: parts } = this.object;
    const key = JSON.stringify([width, depth, floors, attic, roof, parts]);
    if (this._roof?.key === key) return;
    const high = ceilingOf(this.object);
    // Written on each line near its end
    const named = (at) => slopesIn(this.object).flatMap(({ way, steep, high: over }) => {
      const [out, aside] = [(over - at) / steep, 0.9 - (way[0] ? depth : width) / 2];
      const place = [way[0] * out + way[1] * aside, way[1] * out - way[0] * aside];
      return Math.abs(high(place) - at) < 0.05 && inside(this._outline, place) ? [place] : [];
    });
    this._roof = { key, parts: partsOfRoof(this.object), lines: HEIGHTS.map((at) => ({ at, names: named(at), d: heightLines(this.object, at).map(([a, b]) => `M${a[0].toFixed(3)} ${a[1].toFixed(3)}L${b[0].toFixed(3)} ${b[1].toFixed(3)}`).join("") })) };
  }

  /** The lines where the attic is one and two metres high, its dormers and roof windows. */
  _drawRoof(pixel) {
    if (!this._inAttic) return nothing;
    const { parts, lines } = this._roof;
    return svg`<g clip-path="url(#outside)">${parts.map(({ part, box: [x0, z0, x1, z1] }) => svg`<rect class=${part.type === "skylight" ? "skylight" : "dormer"} x=${x0} y=${z0} width=${x1 - x0} height=${z1 - z0}></rect>`)}
      ${lines.map(({ at, d, names }) => svg`<path class="high ${at === HEIGHTS[0] ? "low" : ""}" d=${d}></path>${names.map(([x, z]) => svg`<text class="high" x=${x} y=${z - 4 * pixel} font-size=${10 * pixel}>${at} m</text>`)}`)}</g>`;
  }

  /** A room's area between its walls without stairs and openings, in square metres. */
  _area(index) {
    return this._living ? this._living[index] : freeArea(this._clear[index], this._taken);
  }

  _faces(room, { inner } = this._shell) {
    return clearOutline(room.points, this._outline, this._outer, inner);
  }

  /** Whether two rooms have no wall between them at a stretch. */
  _isOpen({ a, b }) {
    return isOpen(this._shell.inner, a, b);
  }

  /** How thick a wall between rooms is, 0 where there is none. */
  _across({ a, b }, { inner } = this._shell) {
    return innerAt(inner, a, b);
  }

  _emit(name, detail) {
    this.dispatchEvent(new CustomEvent(name, { detail }));
  }

  /** A change to the building, here at once: the same press that ended typing may already build on it. */
  _edit(mutate) {
    const object = structuredClone(this.object);
    mutate(object);
    this._emit("edit", { mutate });
    this.object = object;
    this._draft = null;
    this._note = null;
    this._derive();
  }

  _keep(plan) {
    const { floor } = this;
    this._edit((object) => {
      object.plans = [...(object.plans ?? []).filter((entry) => entry.floor !== floor), structuredClone(plan)].sort((a, b) => a.floor - b.floor);
    });
  }

  _name(index) {
    if (this._plan.rooms[index]?.undug) return t("Nicht unterkellert");
    return this._plan.rooms[index]?.name || t("Raum {number}", { number: index + 1 });
  }

  _floorLines() {
    // A basement is drawn after the floor on it
    const other = this.floor === BASEMENT ? 0 : this.floor - 1;
    return other >= 0 && isPlanned(this.object, other) ? innerWalls(planOf(this.object, other), planOutline(this.object, other)) : [];
  }

  // The picture of the building's plan under it

  /** The picture as it lies under the plan; null without one, while it does not lie yet, or while it is hidden. */
  get _traced() {
    const { shown, hidden } = this._pictures;
    return shown?.fit && !hidden ? shown : null;
  }

  /** Opens the steps that lay a picture under the plan. */
  async _layPicture(step) {
    // The camera needs room: phones close a page meanwhile, and what was not saved is gone
    if (step === "choose" && this.unsaved && matchMedia("(pointer: coarse)").matches && await confirmDialog({
      title: t("Zuerst speichern?"),
      text: t("Während die Kamera offen ist, kann das Handy diese Seite schließen. Was nicht gespeichert ist, wäre dann weg. Und nur bei einem gespeicherten Haus findet dein PC das Bild."),
      confirm: t("Speichern und weiter"), cancel: t("Ohne Speichern"),
    })) this._emit("save");
    this._take(null);
    this._picturing = step;
  }

  /** A picture chosen, dropped or pasted: from here on the steps go by themselves. */
  _underlay(file) {
    if (this._pictures.working) return;
    this._take(null);
    this._picturing = "choose";
    this._pictures.put(file);
  }

  /** The house made as large as its plan says. Rooms and windows drawn go along in proportion: they were as wrong as it was. */
  _resize(size) {
    const before = this.object;
    this._carried ??= this.modules;
    const [wide, deep] = [size.width / before.width, size.depth / before.depth];
    this._edit((object) => {
      Object.assign(object, size);
      for (const opening of object.openings ?? []) opening.offset = round((opening.offset ?? 0) * (["left", "right"].includes(opening.facade) ? deep : wide));
      for (const wing of object.wings ?? []) {
        const [was, is] = ["left", "right"].includes(wing.side ?? "right") ? [before.depth, size.depth] : [before.width, size.width];
        const offset = wing.offset ?? 0;
        // One flush with the house's corner stays so
        const flush = Math.abs(Math.abs(offset) - (was - wing.width) / 2) < 0.03;
        wing.offset = round(flush ? (Math.sign(offset) * (is - wing.width)) / 2 : (offset * is) / was);
      }
      if (object.plans?.length) object.plans = refitPlans(before, object, { stretch: true });
    });
  }

  /** What the new size of the house costs, in words; null for nothing. */
  _crowded() {
    return this._carried > (this.modules ?? Infinity)
      ? t("Auf dem Haus haben jetzt nur noch {after} von {before} Modulen Platz. Stimmen die Maße?", { after: this.modules, before: this._carried }) : null;
  }

  _renderPicture() {
    const picture = this._traced;
    if (!picture) return nothing;
    const { x, z, pixel } = this._shown();
    const { width, height, fit } = picture;
    const seen = fit.points.map(([u, v]) => [u * width, v * height]);
    const corners = houseCorners(this.object);
    const matrix = homography(seen, corners.map(([px, pz]) => [(px - x) / pixel, (pz - z) / pixel]));
    const back = homography(corners, seen);
    if (!matrix || !back) return nothing;
    // A photo taken from low down would reach up to its horizon and over everything
    const centre = taken(back, [0, 0]);
    const part = inSight(matrix, [width, height], centre).map(([u, v]) => `${u.toFixed(1)}px ${v.toFixed(1)}px`).join(",");
    return html`<img class="picture" src=${fitting(picture, enlarged(matrix, centre))} alt="" draggable="false" style="width: ${width}px; height: ${height}px; clip-path: polygon(${part}); transform: ${matrix3d(matrix)}" />`;
  }

  _renderPicturing() {
    const pictures = this._pictures;
    const heading = t("Bauplan: {floor}", { floor: floorName(this.floor, this.object) });
    return this._picturing ? html`<sf-plan-picture .heading=${heading} .object=${this.object} .floor=${this.floor} .picture=${pictures.shown} .step=${this._picturing}
      .others=${pictures.others.map((floor) => ({ floor, name: floorName(floor, this.object) }))} ?sized=${pictures.kept.some(({ fit }) => fit)} ?busy=${pictures.working} .error=${pictures.error} .crowded=${this._crowded()}
      @file=${(event) => pictures.put(event.detail.file)} @copy=${(event) => pictures.copy(event.detail.floor)} @size=${(event) => this._resize(event.detail)}
      @fit=${async (event) => {
        if (!(await pictures.fit(event.detail.points))) return;
        this._picturing = null;
        this._view = null;
      }}
      @close=${() => { this._picturing = null; }}></sf-plan-picture>` : nothing;
  }

  /** The picture in the panel: an offer while there is nothing to trace yet, later only what can be done with it. */
  _renderPictureCard() {
    const { shown, working, error } = this._pictures;
    const button = (step, symbol, label, looks = "secondary") => html`<button class="${looks} wide" ?disabled=${working} @click=${() => this._layPicture(step)}>${icon(symbol, 18)}${label}</button>`;
    const trouble = error ? html`<div class="alert warn" role="alert">${error}</div>` : nothing;
    if (!shown) {
      return this._plan.rooms.length > 1 ? html`${trouble}${button("choose", "picture", t("Bauplan unterlegen"))}`
        : html`<div class="card">${trouble}<h4>${t("Bauplan nachzeichnen")}</h4>
            <p>${t("Leg ein Foto, einen Scan oder das Bild aus dem Exposé unter den Grundriss und fahr die Wände nach.")}</p>${button("choose", "picture", t("Bild unterlegen"))}</div>`;
    }
    const lies = Boolean(shown.fit);
    const size = (label, key) => this._number(label, this.object[key], (value) => this._resize({ width: this.object.width, depth: this.object.depth, [key]: Math.round(value * 1000) / 1000 }), { min: HOUSE[0], max: HOUSE[1] });
    return html`<div class="card">${trouble}<h4>${t("Bauplan")}</h4>
      <p>${lies ? t("Das Bild zeigt, wo die Wände stehen. Genaue Maße tippst du aus dem Plan ein: Die Zahl gilt, auch wenn die Wand dann neben der Linie liegt.")
        : t("Noch nicht ausgerichtet: Zeig Sunflow die Hausecken im Bild.")}</p>
      ${button(lies ? "corners" : "front", "fit", t("Ausrichten"), lies ? "secondary" : "primary")}
      <div class="pair">${button("look", "eye", t("Ansehen"))}${button("choose", "picture", t("Anderes"))}</div>
      ${lies ? html`<div class="pair">${size(t("Hausbreite"), "width")}${size(t("Haustiefe"), "depth")}</div>` : nothing}
      <button class="secondary wide danger" ?disabled=${working} @click=${async () => {
        if (await confirmDialog({ title: t("Bauplan dieser Etage entfernen?"), text: t("Die gezeichneten Räume bleiben."), confirm: t("Entfernen"), danger: true })) this._pictures.remove();
      }}>${icon("trash", 16)}${t("Bild entfernen")}</button></div>`;
  }

  // The view: metres shown, and how many of them a pixel is

  _shown() {
    const size = this._size ?? { width: 800, height: 600 };
    if (this._view) return { ...this._view, width: size.width * this._view.pixel, height: size.height * this._view.pixel };
    const [xs, zs] = [this._outline.map(([x]) => x), this._outline.map(([, z]) => z)];
    const [w, h] = [Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs)];
    // Room for the hint above and the tools below, and for the measures round a plan traced
    const narrow = this.hasAttribute("narrow");
    const around = this._traced && !narrow ? 2 * CHAINS : 0;
    const pixel = Math.max((w + around) / Math.max(size.width - (narrow ? 24 : 70), 80), (h + around) / Math.max(size.height - (narrow ? 164 : around ? 90 : 178), 80));
    return {
      pixel, width: size.width * pixel, height: size.height * pixel,
      x: (Math.max(...xs) + Math.min(...xs)) / 2 - (size.width * pixel) / 2,
      z: around ? (Math.max(...zs) + Math.min(...zs)) / 2 - (size.height * pixel) / 2 : Math.min(...zs) - (narrow ? 70 : 66) * pixel,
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
    const ring = grip === GRIP.mouse ? this._rings().find(({ at }) => distance(at, p) <= GRIP_RING * pixel) : null;
    if (ring) return { type: "ring", index: this._chosen.index, side: ring.side };
    const own = this._stairs.findLastIndex(({ outline }) => inside(outline, p));
    const room = this._plan.rooms.findIndex((entry) => inside(entry.points, p));
    // Stairs are drawn right beside walls and doors: neither is meant then
    if (this._tool === "stairs") return own >= 0 ? { type: "stairs", index: own } : room >= 0 ? { type: "room", index: room } : null;
    const below = this._fromBelow.find(({ boxes }) => boxes.some(([x0, z0, x1, z1]) => p[0] > x0 && p[0] < x1 && p[1] > z0 && p[1] < z1));
    const stairs = this._tool !== "pick" ? null : own >= 0 ? { type: "stairs", index: own } : below ? { type: "opening", index: below.index } : null;
    const near = (stairs ? GRIP_ON_STAIRS : grip) * pixel;
    const door = this._plan.doors.findIndex((entry) => {
      const wall = doorWall(this._walls, entry);
      if (!wall) return false;
      const off = minus(p, entry.at);
      const way = heading(wall.a, wall.b);
      return Math.abs(dot(off, way)) <= entry.width / 2 && Math.abs(dot(off, left(way))) <= this._across(wall) / 2 + near;
    });
    if (door >= 0) return { type: "door", index: door };
    const opening = this._openings.find(({ a, b }) => {
      const way = heading(a, b);
      const deep = this._deep({ a, b });
      const [on, into] = [dot(minus(p, a), way), dot(minus(p, a), deep)];
      return on >= -near / 2 && on <= dot(minus(b, a), way) + near / 2 && into >= -near && into <= this._thick(middle(a, b)) + near / 2;
    });
    if (opening) return { type: "window", opening };
    let best = null;
    for (const wall of this._walls) {
      const { away } = nearest(p, wall.a, wall.b);
      if (away <= this._across(wall) / 2 + near && (!best || away < best.away)) best = { away, wall };
    }
    if (best) return { type: "wall", wall: best.wall };
    if (this._tool === "pick" && !stairs && this.floor !== BASEMENT) {
      const outside = facadeAt(this.object, this.floor, p);
      // Outside only right beside it: that is where the view is moved
      if (outside && outside.away <= (room >= 0 ? this._thick(outside.place) : near / 2)) return { type: "facade", wing: outside.wing, side: outside.side };
    }
    return stairs ?? (room >= 0 ? { type: "room", index: room } : null);
  }

  /** How thick the outer wall is at a place on the outside. */
  _thick(p) {
    return thickAt(this._outer, p);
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

  _chosenFacade() {
    const { wing, side } = this._chosen;
    return outerFacades(this.object, this.floor).find((facade) => facade.wing === wing && facade.side === side) ?? null;
  }

  _chosenWall() {
    const { at } = this._chosen;
    return this._walls.find(({ a, b }) => nearest(at, a, b).away < 0.02) ?? null;
  }

  _choose(hit) {
    this._note = null;
    this._choice += 1;
    this._chosen = !hit ? null
      : hit.type === "room" ? { type: "room", id: this._plan.rooms[hit.index].id }
      : hit.type === "wall" ? { type: "wall", at: middle(hit.wall.a, hit.wall.b) }
      : hit.type === "facade" ? { type: "facade", wing: hit.wing, side: hit.side }
      : ["door", "stairs", "opening"].includes(hit.type) ? { type: hit.type, index: hit.index }
      : { type: "window", wing: hit.opening.wing, index: hit.opening.index, side: hit.opening.side, offset: hit.opening.opening.offset };
  }

  // Putting walls, doors and windows

  /** A way along a direction, caught by corners in line with it, else in steps of the clear distance to the wall behind. */
  _caught(from, direction, way, behind, points, fine, thick = this._inner) {
    if (!fine) {
      const near = Math.min(CATCH * this._shown().pixel, this._traced ? CATCH_TRACED : Infinity);
      let best = null;
      for (const corner of points) {
        const at = dot(minus(corner, from), direction);
        if (Math.abs(at - way) <= near && (!best || Math.abs(at - way) < Math.abs(best.at - way))) best = { at, corner };
      }
      if (best) return { way: best.at, corner: best.corner };
    }
    const step = fine ? FINE : STEP;
    const clear = behind + way - thick / 2;
    return { way: Math.round(clear / step) * step + thick / 2 - behind, corner: null };
  }

  /** Where the middle of a wall runs that stands with its face to stairs, those from below included. */
  _besideStairs(plan = this._plan, thick = this._inner) {
    const half = thick / 2;
    return [...plan.stairs, ...this._fromBelow.map(({ stairs }) => stairs)].flatMap(({ corners: [low, high] }) => [
      [low[0] - half, low[1] - half], [high[0] + half, low[1] - half], [high[0] + half, high[1] + half], [low[0] - half, high[1] + half],
    ]);
  }

  /** The wall a pointer would put into a room: straight across from the wall nearest to it, or as it is drawn. */
  _wallGhost(p, fine) {
    const drag = this._drag;
    if (!drag?.moved) return this._wallAcross(p, fine);
    const way = minus(p, drag.from);
    // Its first stretch tells which way a wall runs, whatever the hand does further on
    if (!drag.way && Math.hypot(...way) >= LEAD * this._shown().pixel) {
      const room = [p, drag.from].map((at) => this._plan.rooms.find((entry) => inside(entry.points, at))).find(Boolean);
      const ways = (room?.points ?? []).flatMap((a, at, ring) => { const u = heading(a, ring[(at + 1) % ring.length]); return [u, [-u[0], -u[1]]]; });
      drag.way = ways.length ? ways.reduce((best, u) => (dot(u, way) > dot(best, way) ? u : best)) : null;
    }
    if (!drag.way) return drag.hit ? null : this._wallAcross(drag.from, fine);
    const aside = left(drag.way);
    // Drawn slanted off a wall it cannot run beside that one: then across
    return this._wallAlong(p, drag.way, fine) ?? this._wallAlong(p, dot(aside, way) < 0 ? [-aside[0], -aside[1]] : aside, fine);
  }

  _wallAcross(p, fine) {
    const index = this._plan.rooms.findIndex((room) => inside(room.points, p));
    if (index < 0) return null;
    const ring = this._plan.rooms[index].points;
    const side = ring.map((a, at) => ({ a, b: ring[(at + 1) % ring.length] })).map((entry) => ({ ...entry, ...nearest(p, entry.a, entry.b) }))
      .reduce((best, entry) => (entry.away < best.away ? entry : best));
    const n = left(heading(side.a, side.b));
    // From inside the wall's face on
    return this._wallThrough(index, along(side.place, n, Math.max(side.away, this._thick(side.place) + 0.02)), n, null, fine);
  }

  /** The wall drawn from where the pointer went down along a direction. It goes a little to the side with the hand; led further it turns round a corner. */
  _wallAlong(p, n, fine) {
    const { from } = this._drag;
    // Begun on a wall, it belongs to the room the hand goes to
    const start = along(from, n, Math.max(this._inner, ...this._walls.map((wall) => this._across(wall))) / 2 + 0.03);
    const index = this._plan.rooms.findIndex((room) => inside(room.points, start));
    if (index < 0) return null;
    const over = dot(minus(p, from), left(n));
    const turns = Math.abs(over) > TURN * this._shown().pixel;
    const on = turns ? start : along(start, left(n), over);
    const behind = reach(this._plan.rooms[index].points, on, n);
    if (!behind) return null;
    const base = along(on, n, this._thick(along(on, n, -behind[0])) + 0.02 - behind[0]);
    return this._wallThrough(index, inside(this._clear[index], base) ? base : on, n, turns ? p : null, fine);
  }

  /** A wall in a room through a place, along a direction: from the wall behind to the next one, or at the depth of `turn` round a corner to its side. */
  _wallThrough(index, base, n, turn, fine) {
    const plan = this._plan;
    const ring = plan.rooms[index].points;
    const clear = this._clear[index];
    const u = left(n);
    const room = reach(clear, base, u);
    if (!room) return null;
    const others = [...plan.rooms.flatMap((entry) => entry.points), ...this._floorLines().flatMap(({ a, b }) => [a, b]), ...this._besideStairs()];
    const inRoom = (q) => { const at = dot(minus(q, base), u); return at > -room[0] + 0.3 && at < room[1] - 0.3; };
    const over = turn ? dot(minus(turn, base), u) : 0;
    // Round measures for the part cut off, else for the narrower one
    const ahead = turn ? over > 0 : room[1] < room[0];
    const caught = this._caught(base, ahead ? [-u[0], -u[1]] : u, 0, room[ahead ? 1 : 0], others.filter(inRoom), fine);
    const foot = along(base, u, ahead ? -caught.way : caught.way);
    const across = reach(ring, foot, n);
    if (!across) return null;
    const a = along(foot, n, -across[0]);
    const lines = caught.corner ? [[caught.corner, foot]] : [];
    let path = [a, along(foot, n, across[1])];
    const deep = turn ? dot(minus(turn, a), n) : 0;
    if (deep > 0.3 && deep < across[0] + across[1] - 0.3) {
      const into = reach(clear, foot, n);
      const depth = this._caught(foot, n, deep - across[0], into?.[0] ?? across[0], others.filter((q) => dot(minus(q, a), n) > 0.3), fine);
      const corner = along(foot, n, depth.way);
      const way = [u[0] * Math.sign(over), u[1] * Math.sign(over)];
      const end = reach(ring, corner, way);
      if (end) path = [a, corner, along(corner, way, end[1])];
      if (depth.corner) lines.push([depth.corner, corner]);
    }
    const next = divide(plan, this._shell, index, path);
    return next && { type: "wall", path, lines, plan: next, parts: [next.rooms[index], next.rooms.at(-1)] };
  }

  /** A door goes into the wall nearest to the pointer, between two rooms or to the outside. */
  _doorGhost(p) {
    const most = Math.max(0.7, 30 * this._shown().pixel);
    const inner = this._walls.filter((wall) => wall.rooms[1] !== null && !this._isOpen(wall)).map((wall) => ({ wall, ...nearest(p, wall.a, wall.b) }))
      .reduce((best, entry) => (!best || entry.away < best.away ? entry : best), null);
    const facade = facadeAt(this.object, this.floor, p);
    const [toInner, toOuter] = [inner ? Math.max(inner.away - this._across(inner.wall) / 2, 0) : Infinity, facade ? Math.max(facade.away - (inside(this._outline, p) ? this._thick(facade.place) : 0), 0) : Infinity];
    if (toOuter < toInner) return this._openingGhost(p, "door");
    return toInner <= most ? this._doorAt(inner.wall, inner.place, DOOR) : null;
  }

  /** A door at a place in a wall, caught by its middle, else in steps of the distance to its end. */
  _doorAt(wall, place, width, fine = false) {
    const way = heading(wall.a, wall.b);
    const long = distance(wall.a, wall.b);
    const at = dot(minus(place, wall.a), way);
    const edge = width / 2 + takenAt(wall.a, this._shell, wall);
    const caught = !fine && Math.abs(at - long / 2) < CATCH * this._shown().pixel ? long / 2 : round(at - edge, fine ? FINE : STEP) + edge;
    const found = doorIn(wall, along(wall.a, way, caught), width, this._shell);
    return found && { type: "door", ...found, wall };
  }

  /** A window or door an outer wall would get: in reach of the pointer, clear of the walls at its ends and of what is there. */
  _openingGhost(p, type) {
    const found = facadeAt(this.object, this.floor, p);
    if (!found || found.away > Math.max(0.9, 34 * this._shown().pixel)) return null;
    const { wing, side, from, to } = found;
    // In the basement a door leads to stairs up to the ground, a window is small and high under the ceiling
    const start = this.floor !== BASEMENT ? { type } : type === "window" ? cellarWindow(this.object) : { type, well: { stairs: { to: "right" } } };
    const usual = openingSize(start).width;
    const width = Math.min(usual, Math.floor((to - from - 0.1) * 100) / 100);
    if (width < LEAST_OPENING) return null;
    const [centre, edge] = [(from + to) / 2, Math.max((to - from - width) / 2 - Math.max(this._thick(found.a), this._thick(found.b)), 0)];
    const offset = round(Math.min(Math.max(round(found.offset, STEP), centre - edge), centre + edge));
    const opening = freePlace({ ...this._owner(wing), openings: this._adopted(wing, side) }, { ...start, facade: side, floor: this.floor, offset, ...(width < usual && { width }) });
    // The eaves are too low for most windows
    if (this._inAttic && sticksOut(this._owner(wing), opening)) return null;
    const way = heading(found.a, found.b);
    const at = along(found.a, way, opening.offset - from);
    return { type: "window", wing, side, opening, a: along(at, way, -width / 2), b: along(at, way, width / 2) };
  }

  /** The places people need at doors, on both sides of the wall: [x0, z0, x1, z1]. */
  _doorways() {
    const between = this._plan.doors.map((door) => ({ door, wall: doorWall(this._walls, door) })).filter(({ wall }) => wall)
      .map(({ door, wall }) => [door.at, door.width ?? 0.9, this._across(wall) / 2, wall]);
    const outer = this._openings.filter(({ opening }) => openingSize(opening).sill === 0).map((entry) => [middle(entry.a, entry.b), distance(entry.a, entry.b), this._thick(middle(entry.a, entry.b)), entry]);
    return [...between, ...outer].map(([at, width, thick, { a, b }]) => {
      const way = heading(a, b);
      const half = [0, 1].map((axis) => (Math.abs(way[axis]) * width) / 2 + Math.abs(way[1 - axis]) * (thick + Math.min(width, DOORWAY)));
      return [at[0] - half[0], at[1] - half[1], at[0] + half[0], at[1] + half[1]];
    });
  }

  /** Stairs a pointer would put: as they are drawn from their lowest step on, or the ones that fit along the nearest wall. */
  _stairsGhost(p, fine) {
    const { from, moved, touch } = this._drag ?? { from: p };
    const index = this._plan.rooms.findIndex((room) => inside(room.points, from));
    if (!moved || Math.max(...minus(p, from).map(Math.abs)) < LEAST_DRAWN) {
      // Stairs mostly go on where the ones from below arrive
      const below = this._fromBelow.find(({ outline }) => inside(outline, from));
      if (below) return { type: "stairs", stairs: { ...below.stairs, risers: null }, tight: false };
      const found = index < 0 ? null : proposeStairs(this._clear[index], from, this._height, { doors: this._doorways(), taken: this._taken });
      return found && { type: "stairs", ...found };
    }
    const faces = wallFaces(this._plan, this._shell);
    const spans = [0, 1].map((axis) => [Math.min(from[axis], p[axis]), Math.max(from[axis], p[axis])]);
    // Which end of the rectangle the lowest step's corner is
    const ends = [0, 1].map((axis) => (p[axis] < from[axis] ? 1 : 0));
    const step = fine ? FINE : STEP;
    const side = (axis, end, value) => (fine ? null : this._sideCaught(faces, axis, end, value, spans[1 - axis], touch));
    const first = from.map((value, axis) => side(axis, ends[axis], value) ?? round(value, step));
    const last = p.map((value, axis) => side(axis, 1 - ends[axis], value) ?? first[axis] + round(value - first[axis], step));
    const corners = [[Math.min(first[0], last[0]), Math.min(first[1], last[1])], [Math.max(first[0], last[0]), Math.max(first[1], last[1])]];
    return { type: "stairs", stairs: drawnStairs(first, last, this._height, leansOn(corners, faces), this._clear[index]), tight: false };
  }

  /** Where a side of stairs (end 0 the left or back one) is caught: by a wall's face it would lean on, or in line with stairs from below. */
  _sideCaught(faces, axis, end, value, [from, to], touch) {
    const near = Math.min((touch ? GRIP.touch : CATCH) * this._shown().pixel, this._traced ? CATCH_STAIRS_TRACED : Infinity);
    const leans = faces.filter((face) => face.axis === axis && face.into === (end ? -1 : 1) && Math.min(face.to, to) - Math.max(face.from, from) >= Math.min(0.1, to - from) - 1e-6);
    return [...leans.map((face) => face.at), ...this._fromBelow.map(({ stairs }) => stairs.corners[end][axis])]
      .reduce((best, at) => (Math.abs(at - value) <= near && (best === null || Math.abs(at - value) < Math.abs(best - value)) ? at : best), null);
  }

  _changeStairs(plan, index, stairs) {
    return { ...plan, stairs: plan.stairs.map((entry, at) => (at === index ? stairs : entry)) };
  }

  _moveStairs({ plan, index, from, faces, touch }, p, fine) {
    const stairs = plan.stairs[index];
    const corners = stairs.corners.map((corner) => corner.map((value, axis) => value + p[axis] - from[axis]));
    for (const axis of [0, 1]) {
      const [low, high] = [corners[0][axis], corners[1][axis]];
      const across = [corners[0][1 - axis], corners[1][1 - axis]];
      const ways = fine ? [] : [low, high].flatMap((value, end) => { const at = this._sideCaught(faces, axis, end, value, across, touch); return at === null ? [] : [at - value]; });
      // Else in steps of the clear distance to the wall on its left or behind it
      const wall = Math.max(...faces.filter((face) => face.axis === axis && face.into === 1 && face.at <= low && face.from < across[1] && face.to > across[0]).map((face) => face.at), -Infinity);
      const base = Number.isFinite(wall) ? wall : 0;
      const by = ways.length ? ways.reduce((best, way) => (Math.abs(way) < Math.abs(best) ? way : best)) : base + round(low - base, fine ? FINE : STEP) - low;
      for (const corner of corners) corner[axis] = Math.round((corner[axis] + by) * 1000) / 1000;
    }
    this._draft = this._changeStairs(plan, index, { ...stairs, corners });
  }

  /** Pulls one side of stairs. */
  _pullStairs({ plan, index, from, faces, side }, p, fine) {
    const stairs = plan.stairs[index];
    const [axis, end] = EDGES[side];
    const other = stairs.corners[1 - end][axis];
    const value = stairs.corners[end][axis] + p[axis] - from[axis];
    const caught = fine ? null : this._sideCaught(faces, axis, end, value, stairs.corners.map((corner) => corner[1 - axis]));
    const size = Math.max(end ? (caught ?? value) - other : other - (caught ?? value), LEAST_STAIRS);
    const at = other + (end ? 1 : -1) * (caught === null ? round(size, fine ? FINE : STEP) : size);
    this._draft = this._changeStairs(plan, index, { ...stairs, corners: stairs.corners.map((corner, one) => corner.map((old, which) => (one === end && which === axis ? Math.round(at * 1000) / 1000 : old))) });
  }

  /** The rings that size the chosen stairs: one on each side that lies on no wall. */
  _rings() {
    const stairs = this._chosen?.type === "stairs" ? this._plan.stairs[this._chosen.index] : null;
    if (!stairs || this._tool !== "pick") return [];
    const walls = leansOn(stairs.corners, wallFaces(this._plan, this._shell));
    const centre = middle(...stairs.corners);
    return Object.entries(EDGES).filter(([side]) => !walls[side]).map(([side, [axis, end]]) => ({ side, at: centre.map((value, which) => (which === axis ? stairs.corners[end][axis] : value)) }));
  }

  _aim(p, fine = false) {
    this._ghost = this._tool === "wall" ? this._wallGhost(p, fine) : this._tool === "door" ? this._doorGhost(p) : this._tool === "window" ? this._openingGhost(p, "window")
      : this._tool === "stairs" ? this._stairsGhost(p, fine) : null;
  }

  /** What is chosen from now on; its panel is made anew. */
  _take(chosen) {
    this._chosen = chosen;
    this._choice += 1;
    this._note = null;
    this._axis = null;
    this._sides = [null, null];
    this._part = null;
    this._carried = null;
  }

  _put() {
    const ghost = this._ghost;
    this._ghost = null;
    if (ghost?.type === "wall") {
      this._keep(ghost.plan);
      // The new part to name first; the tool stays for the next wall, and this one can still be pulled
      this._fresh = middle(ghost.path[0], ghost.path[1]);
      this._take({ type: "room", id: ghost.plan.rooms.at(-1).id });
      if (this._endsInOpening([ghost.path[0], ghost.path.at(-1)])) this._note = t("Die neue Wand trifft auf ein Fenster oder eine Haustür.");
    } else if (ghost?.type === "door") {
      const plan = this._plan;
      this._keep({ ...plan, doors: [...plan.doors, { at: ghost.at, type: "door", width: ghost.width, height: 2.05, swing: 0 }] });
      this._take({ type: "door", index: plan.doors.length });
    } else if (ghost?.type === "stairs") {
      const plan = this._plan;
      this._keep({ ...plan, stairs: [...plan.stairs, ghost.stairs] });
      // One is enough: a further click would put another beside it
      this._tool = "pick";
      this._take({ type: "stairs", index: plan.stairs.length });
      if (ghost.tight) this._note = t("Für {height} m Höhe ist hier wenig Platz.", { height: metres(this._height) });
    } else if (ghost) {
      const { wing, side, opening } = ghost;
      const index = this._adopted(wing, side).length;
      this._windows(wing, side, (openings) => { openings.push(opening); });
      this._take({ type: "window", wing, side, index, offset: opening.offset });
    }
  }

  _owner(wing) {
    return wing === null ? this.object : wingOwner(this.object, this.object.wings[wing]);
  }

  /** The openings of a building's part with those Sunflow spread over a facade, which become the user's own with the first change there. */
  _adopted(wing, side) {
    const owner = this._owner(wing);
    // Those Sunflow spread are above the basement: they stay as they are
    if (this.floor === BASEMENT) return [...(owner.openings ?? [])];
    return [...(owner.openings ?? []), ...autoOpenings(owner, side, wing !== null)];
  }

  _windows(wing, side, change) {
    const list = this._adopted(wing, side);
    this._edit((object) => {
      const target = wing === null ? object : object.wings[wing];
      target.openings = structuredClone(list);
      change(target.openings);
      this._blanked(target, side);
    });
  }

  /** A side without windows of its own stays so: Sunflow spreads none there. */
  _blanked(target, side) {
    if (this.floor === BASEMENT) return;
    const kept = target.openings.some((entry) => !inBasement(entry) && (entry.facade ?? "front") === side);
    target.blank = kept ? (target.blank ?? []).filter((entry) => entry !== side) : [...new Set([...(target.blank ?? []), side])];
  }

  /** The windows of this floor nobody has placed: {wing, side} of each facade with some. */
  _spread() {
    const sides = this._openings.filter(({ opening, wing }) => isSpread(this._owner(wing), opening, wing !== null)).map(({ wing, side }) => JSON.stringify({ wing, side }));
    return [...new Set(sides)].map((entry) => JSON.parse(entry));
  }

  /** Takes them all away, in one step. Those of other floors stay. */
  _clearSpread() {
    const facades = this._spread();
    this._edit((object) => {
      for (const { wing, side } of facades) {
        const target = wing === null ? object : object.wings[wing];
        const owner = wing === null ? object : wingOwner(object, target);
        const list = [...(target.openings ?? []), ...autoOpenings(owner, side, wing !== null)];
        target.openings = list.filter((opening) => !((opening.facade ?? "front") === side && (opening.floor ?? 0) === this.floor && isSpread(owner, opening, wing !== null)));
        this._blanked(target, side);
      }
    });
  }

  /** The place of a window among its facade's own ones, also of one Sunflow spread. */
  _ownIndex({ wing, side, index, opening }) {
    if (index !== null) return index;
    return this._adopted(wing, side).findIndex((entry, at) => at >= (this._owner(wing).openings ?? []).length && entry.offset === opening.offset && (entry.floor ?? 0) === this.floor && entry.type === opening.type);
  }

  /** Changes a window's settings; it stays within its wall and clear of wings. */
  _changeWindow(entry, values) {
    const { wing, side, opening } = entry;
    const index = this._ownIndex(entry);
    const next = { ...opening, ...values };
    const offset = Math.round(placeOn(this._owner(wing), side, opening.floor ?? 0, openingSize(next).width, next.offset ?? 0) * 1000) / 1000;
    this._windows(wing, side, (openings) => Object.assign(openings[index], values, { offset }));
    this._chosen = { type: "window", wing, side, index, offset };
  }

  /** Whether any window of the building, also of its wings and those Sunflow spread, is without a shutter. */
  get _unshuttered() {
    return this._everyWindow().some(({ openings }) => openings.some((opening) => !isLeaf(opening) && !opening.shutter));
  }

  /** The openings of the building and its wings, with those Sunflow spread over facades. */
  _everyWindow() {
    return [null, ...(this.object.wings ?? []).keys()].map((wing) => {
      const owner = this._owner(wing);
      const spread = Object.keys(SIDES).map((side) => autoOpenings(owner, side, wing !== null)).filter((openings) => openings.some((opening) => !isLeaf(opening)));
      return { wing, openings: [...(owner.openings ?? []), ...spread.flat()] };
    });
  }

  _shutterAll() {
    const all = this._everyWindow();
    this._edit((object) => all.forEach(({ wing, openings }) => {
      (wing === null ? object : object.wings[wing]).openings = structuredClone(openings).map((opening) => (isLeaf(opening) ? opening : { ...opening, shutter: true }));
    }));
  }

  // Moving a wall

  /** The room (its index) at which alone a wall moves, or null. */
  get _only() {
    const index = this._plan.rooms.findIndex(({ id }) => id === this._part);
    return index < 0 ? null : index;
  }

  /** What can be moved of a wall: all of it, or only its part at a room beside it: [{room, pieces}]. */
  _parts(wall) {
    const all = wholeWall(this._walls, wall).pieces;
    const parts = wall.rooms.filter((room) => room !== null).map((room) => ({ room, pieces: wholeWall(this._walls, wall, room).pieces }));
    return [{ room: null, pieces: all }, ...parts.filter(({ pieces }, index) => pieces.length < all.length && !(index && pieces.length === parts[0].pieces.length && pieces.every((piece) => parts[0].pieces.includes(piece))))];
  }

  /** Where on a wall its distances are told: a quarter along it from the back or left, clear of the names in the rooms' middle. */
  _quarter({ a, b }) {
    const [from, to] = a[0] + a[1] < b[0] + b[1] ? [a, b] : [b, a];
    return along(from, heading(from, to), distance(from, to) / 4);
  }

  /** The clear distance from a wall to the next one on each side, at a place on it: left of its direction and right. */
  _gaps(wall, at = this._quarter(wall), plan = this._plan) {
    const n = left(heading(wall.a, wall.b));
    const shell = shellFor(plan, this._shell);
    const half = this._across(wall, shell) / 2;
    return [1, -1].map((sign) => {
      const way = [n[0] * sign, n[1] * sign];
      const p = along(at, way, half + 0.01);
      const index = plan.rooms.findIndex((room) => inside(room.points, p));
      const found = index < 0 ? null : reach(this._faces(plan.rooms[index], shell), p, way);
      return found ? { index, clear: found[1] + 0.01 } : null;
    });
  }

  _moveWall(drag, p, fine) {
    const { wall, plan, gaps, from } = drag;
    const n = left(heading(wall.a, wall.b));
    const way = dot(minus(p, from), n);
    const line = wholeWall(innerWalls(plan, this._outline), wall);
    const thick = this._across(wall, shellFor(plan, this._shell));
    const others = [...plan.rooms.flatMap((room) => room.points), ...this._floorLines().flatMap(({ a, b }) => [a, b]), ...this._besideStairs(plan, thick)]
      .filter((q) => Math.abs(dot(minus(q, line.a), n)) > 0.02);
    // Round measures on the narrower side
    const side = gaps[0] && (!gaps[1] || gaps[0].clear < gaps[1].clear) ? 0 : 1;
    let caught = { way: round(way, fine ? FINE : STEP), corner: null };
    if (gaps[side]) {
      caught = this._caught(wall.a, side ? n : [-n[0], -n[1]], side ? way : -way, gaps[side].clear + thick / 2, others, fine, thick);
      if (!side) caught.way = -caught.way;
    }
    let next = moveWall(plan, this._shell, wall, caught.way, this._only);
    if (!next) {
      const most = this._farthest(plan, wall, caught.way);
      next = most.plan;
      caught = { way: most.by, corner: null };
    }
    this._draft = next;
    const at = along(from, n, caught.way);
    // A line to what caught it
    drag.lines = caught.corner ? [[caught.corner, along(caught.corner, heading(wall.a, wall.b), dot(minus(at, caught.corner), heading(wall.a, wall.b)))]] : [];
    drag.at = at;
    this._chosen = { type: "wall", at: along(middle(wall.a, wall.b), n, caught.way) };
  }

  /** A wall moved as far one way as the rooms beside it allow: {by, plan}. */
  _farthest(plan, wall, by) {
    let found = { by: 0, plan };
    let [can, not] = [0, Math.ceil(Math.abs(by) / FINE)];
    while (not - can > 1) {
      const half = Math.floor((can + not) / 2);
      const way = Math.sign(by) * half * FINE;
      const next = moveWall(plan, this._shell, wall, way, this._only);
      if (next) {
        can = half;
        found = { by: way, plan: next };
      } else not = half;
    }
    return found;
  }

  /** Makes the clear distance on one side of a wall as long as told by moving the wall; how far it went, or 0 with the reason shown. */
  _stretch(wall, side, clear, wanted, index) {
    const name = this._name(index);
    const sign = side === 0 ? -1 : 1;
    const by = sign * (wanted - clear);
    const axis = Math.abs(heading(wall.a, wall.b)[0]) > 0.7 ? 1 : 0;
    // Less than the corners are kept to
    if (Math.abs(by) < 0.0025) {
      this._remember(index, axis);
      return 0;
    }
    const next = moveWall(this._plan, this._shell, wall, by, this._only);
    if (next) {
      // Its size is known once the plan is worked out anew
      this._told = { id: this._plan.rooms[index].id, axis };
      this._keep(next);
      return by;
    }
    const end = clear + sign * this._farthest(this._plan, wall, by).by;
    this._note = wanted > clear
      ? t("Das passt hier nicht: Für „{name}“ sind höchstens {most} m möglich.", { name, most: metres(Math.floor(end * 100 + 1e-6) / 100) })
      : t("Das passt hier nicht: Für „{name}“ sind mindestens {least} m möglich.", { name, least: metres(Math.ceil(end * 100 - 1e-6) / 100) });
    return 0;
  }

  _remember(index, axis) {
    const span = this._span(index, axis);
    this._order = (this._order ?? 0) + 1;
    if (span) this._typed.set(`${this.object.id}/${this.floor}/${this._plan.rooms[index].id}/${axis}`, { order: this._order, clear: span.clear });
  }

  /** When a room's size was typed in, as a rising number; 0 when it never was or has changed since. */
  _typedAt(index, axis, clear) {
    const typed = this._typed.get(`${this.object.id}/${this.floor}/${this._plan.rooms[index].id}/${axis}`);
    return typed && Math.abs(typed.clear - clear) < 0.006 ? typed.order : 0;
  }

  /** The wall that moves for a new size of a room: the side told, else the one whose own sizes were typed in longest ago. */
  _giving(index, axis) {
    const spans = this._plan.rooms.map((_, other) => this._span(other, axis));
    if (!spans[index]) return null;
    const ends = giveWay(spans, this._walls, index, (other) => this._typedAt(other, axis, spans[other].clear), this._only === index);
    return { clear: spans[index].clear, ends, end: ends.find(({ sign }) => sign === this._sides[axis]) ?? ends[0] ?? null };
  }

  _span(index, axis) {
    return roomSpan(this._clear[index], this._walls, axis, (wall) => this._across(wall));
  }

  _remove() {
    const chosen = this._chosen;
    if (chosen?.type === "wall") {
      const [one, other] = this._chosenWall().rooms;
      const next = other === null ? null : join(this._plan, one, other, this._shell);
      if (!next) {
        this._note = other === null ? t("Hinter dieser Wand liegt kein Raum.") : t("Diese Wand kann nicht weg: Der Raum läge dann ganz um einen anderen herum.");
        return;
      }
      this._keep(next);
    } else if (chosen?.type === "door") {
      const plan = this._plan;
      this._keep({ ...plan, doors: plan.doors.filter((_, index) => index !== chosen.index) });
    } else if (chosen?.type === "stairs") {
      const plan = this._plan;
      this._keep({ ...plan, stairs: plan.stairs.filter((_, index) => index !== chosen.index) });
    } else if (chosen?.type === "window") {
      const entry = this._openings.find((opening) => this._isChosen(opening));
      const index = this._ownIndex(entry);
      this._windows(entry.wing, entry.side, (openings) => openings.splice(index, 1));
    } else return;
    this._take(null);
  }

  // Pointer and keys

  /** Whether a wall is pulled by the wall tool, too: the one chosen, or put last. Over a picture the next line drawn often begins at the last one. */
  _isMine(wall) {
    const chosen = this._chosen?.type === "wall" ? this._chosenWall() : null;
    const fresh = this._fresh && !this._traced && this._walls.find(({ a, b }) => nearest(this._fresh, a, b).away < 0.02);
    return [chosen, fresh].some((mine) => mine && wholeWall(this._walls, mine).pieces.includes(wall));
  }

  _down(event) {
    const drawing = this.renderRoot.querySelector("svg.plan");
    // Ends typing beside it first: what was typed counts for this press
    drawing.focus({ preventScroll: true });
    if (event.button > 1) return;
    drawing.setPointerCapture(event.pointerId);
    this._fingers.set(event.pointerId, [event.clientX, event.clientY]);
    if (this._fingers.size > 1) {
      // A second finger: what the first began is dropped, both move the view
      this._cancel();
      this._pinch = null;
      return;
    }
    const p = this._at(event);
    const hit = event.button === 1 ? null : this._hit(p, GRIP[event.pointerType] ?? GRIP.touch);
    const base = { from: p, screen: [event.clientX, event.clientY], moved: false, touch: event.pointerType === "touch" };
    const puts = this._tool !== "pick" && event.button === 0;
    const thing = hit && hit.type !== "room" ? hit : null;
    if (puts && this._tool === "wall" && thing && !(thing.type === "wall" && this._isMine(thing.wall))) this._drag = { ...base, type: "put", hit: thing };
    else if (thing?.type === "stairs" || thing?.type === "ring") this._drag = { ...base, type: thing.type, index: thing.index, side: thing.side, plan: this._plan, faces: wallFaces(this._plan, this._shell) };
    else if (thing?.type === "door") this._drag = { ...base, type: "door", index: thing.index, plan: this._plan };
    else if (thing?.type === "window") this._drag = { ...base, type: "window", entry: thing.opening };
    else if (thing?.type === "wall" && this._tool !== "door") this._drag = { ...base, type: "wall", wall: thing.wall, plan: this._plan, gaps: this._gaps(thing.wall, nearest(p, thing.wall.a, thing.wall.b).place) };
    else if (puts && (hit || (["door", "window"].includes(this._tool) && this._openingGhost(p, "window")))) {
      this._drag = { ...base, type: "put" };
      this._aim(p, event.altKey);
    } else this._drag = { ...base, type: "pan", view: this._shown(), hit };
    if (["door", "window", "wall", "stairs"].includes(this._drag.type)) {
      this._ghost = null;
      // Pulled where it is chosen, the same part of a wall goes on moving
      const again = thing.type === "wall" && this._chosen?.type === "wall" && wholeWall(this._walls, this._chosenWall(), this._only).pieces.includes(thing.wall) ? this._part : null;
      this._choose(thing);
      this._part = again;
    }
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
      if (event.pointerType !== "touch") this._hover(p, event);
      return;
    }
    if (!drag.moved && Math.hypot(event.clientX - drag.screen[0], event.clientY - drag.screen[1]) < SLOP) return;
    drag.moved = true;
    if (drag.type === "pan") {
      const { pixel, x, z } = drag.view;
      this._view = { pixel, x: x - (event.clientX - drag.screen[0]) * pixel, z: z - (event.clientY - drag.screen[1]) * pixel };
    } else if (drag.type === "put") this._aim(p, event.altKey);
    else if (drag.type === "wall") this._moveWall(drag, p, event.altKey);
    else if (drag.type === "stairs") this._moveStairs(drag, p, event.altKey);
    else if (drag.type === "ring") this._pullStairs(drag, p, event.altKey);
    else if (drag.type === "door") {
      const door = drag.plan.doors[drag.index];
      const walls = this._walls.filter((wall) => wall.rooms[1] !== null).map((wall) => ({ wall, ...nearest(p, wall.a, wall.b) }));
      const found = walls.length ? walls.reduce((best, entry) => (entry.away < best.away ? entry : best)) : null;
      const next = found && this._doorAt(found.wall, found.place, door.width, event.altKey);
      if (next) this._draft = { ...drag.plan, doors: drag.plan.doors.map((entry, index) => (index === drag.index ? { ...door, at: next.at, width: next.width } : entry)) };
    } else if (drag.type === "window") {
      const { opening, wing, side, a, b } = drag.entry;
      const way = heading(a, b);
      const wished = round((opening.offset ?? 0) + dot(minus(p, drag.from), way), event.altKey ? FINE : STEP);
      drag.offset = round(placeOn(this._owner(wing), side, opening.floor ?? 0, distance(a, b), wished));
      const by = drag.offset - (opening.offset ?? 0);
      drag.openings = planOpenings(this.object, this.floor).map((other) => (this._isChosen(other) ? { ...other, a: along(other.a, way, by), b: along(other.b, way, by) } : other));
      this.requestUpdate();
    }
  }

  /** The mouse over the plan: what a press would put there, or a pointer that tells what it takes hold of. */
  _hover(p, event) {
    const hit = this._hit(p, GRIP.mouse);
    const thing = hit && hit.type !== "room" && !(hit.type === "wall" && this._tool === "door") ? hit : null;
    if (thing) this._ghost = null;
    else this._aim(p, event.altKey);
    const pulls = thing && !["opening", "facade"].includes(thing.type) && (this._tool !== "wall" || (thing.type === "wall" && this._isMine(thing.wall)));
    const upright = thing?.type === "ring" ? EDGES[thing.side][0] === 1 : thing?.type === "wall" ? Math.abs(heading(thing.wall.a, thing.wall.b)[0]) > 0.7 : null;
    event.currentTarget.style.cursor = !thing ? "" : !pulls ? "pointer" : upright === null ? "grab" : upright ? "ns-resize" : "ew-resize";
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
    // Pressed on something there without drawing: that is chosen
    if (drag.type === "put" && drag.hit && !drag.way) {
      this._ghost = null;
      this._choose(drag.hit);
    } else if (drag.type === "put") this._put();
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
    const field = event.composedPath()[0];
    const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(field?.tagName);
    // Taking back and saving stay the page's
    if (this._picturing) {
      // Nothing behind the picture is meant
      const back = (event.ctrlKey || event.metaKey) && ["z", "y"].includes(event.key.toLowerCase());
      const steps = this.renderRoot.querySelector("sf-plan-picture");
      if (event.key === "Escape") steps.back();
      else if (!back || typing) return;
      else if (event.key.toLowerCase() === "z" && !event.shiftKey) steps.undo();
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (event.ctrlKey || event.metaKey) return;
    if (event.key === "Escape") {
      if (field?.tagName === "INPUT" && field.value !== field.defaultValue) field.value = field.defaultValue;
      else if (this._drag) this._cancel();
      else if (this._chosen) this._take(null);
      else if (this._tool !== "pick") {
        this._tool = "pick";
        this._ghost = null;
      } else this._emit("close");
    } else if (typing) return;
    else if ((event.key === "Delete" || event.key === "Backspace") && this._chosen) {
      // Held down it does not go on to the next one
      if (!event.repeat) this._remove();
    } else if (event.key.startsWith("Arrow") && this._chosen) this._nudge(event.key, event.altKey ? FINE : STEP);
    else return;
    event.preventDefault();
    event.stopPropagation();
  }

  _nudge(key, step) {
    const way = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[key];
    if (!way) return;
    if (this._chosen.type === "wall") {
      const wall = this._chosenWall();
      const n = left(heading(wall.a, wall.b));
      const by = dot(way, n);
      const next = Math.abs(by) > 0.001 ? moveWall(this._plan, this._shell, wall, by, this._only) : null;
      if (!next) return;
      this._chosen = { type: "wall", at: along(this._chosen.at, n, by) };
      this._keep(next);
    } else if (this._chosen.type === "door") {
      const plan = this._plan;
      const door = plan.doors[this._chosen.index];
      const next = this._doorAt(doorWall(this._walls, door), along(door.at, way, 1), door.width, true);
      if (next) this._keep({ ...plan, doors: plan.doors.map((entry) => (entry === door ? { ...door, at: next.at } : entry)) });
    } else if (this._chosen.type === "stairs") {
      const { index } = this._chosen;
      const stairs = this._plan.stairs[index];
      this._keep(this._changeStairs(this._plan, index, { ...stairs, corners: stairs.corners.map((corner) => corner.map((value, axis) => Math.round((value + way[axis]) * 1000) / 1000)) }));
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

  _drawOpening(entry, ghost = false) {
    const { a, b, opening, index } = entry;
    const into = this._deep(entry);
    const thick = this._thick(middle(a, b));
    const [c, d] = [along(b, into, thick), along(a, into, thick)];
    const chosen = this._chosen?.type === "window" && this._isChosen(entry);
    const door = opening.type === "door" || opening.type === "garage_door";
    const [g0, g1] = [along(a, into, thick / 2), along(b, into, thick / 2)];
    const width = dot(minus(b, a), heading(a, b));
    const leaf = along(d, into, width);
    return svg`<g class=${index === null ? "auto" : ""}>
      <path class="gap" d=${drawn([a, b, c, d])}></path>
      <path class="thin" d=${drawn([a, b, c, d])}></path>
      ${door
        ? opening.type === "door" ? svg`<path class="thin" d="M${d.join(" ")}L${leaf.join(" ")}A${width} ${width} 0 0 ${this._sweep(d, leaf, c)} ${c.join(" ")}"></path>` : svg`<path class="thin open" d="M${g0.join(" ")}L${g1.join(" ")}"></path>`
        : svg`<path class="thin glass" d="M${g0.join(" ")}L${g1.join(" ")}"></path>`}
      ${chosen || ghost ? svg`<path class="halo" d=${drawn([a, b, c, d])}></path>` : nothing}</g>`;
  }

  /** What lies before the basement's windows and doors: light wells, courtyards and outside stairs, dragged ones where they are now. */
  _drawWells() {
    if (this.floor !== BASEMENT || !this.groundOf) return nothing;
    return [null, ...(this.object.wings ?? []).keys()].flatMap((wing) => {
      const openings = (this._owner(wing).openings ?? []).map((opening, index) => {
        const drag = this._drag?.type === "window" && this._drag.offset !== undefined ? this._drag : null;
        return drag && drag.entry.wing === wing && drag.entry.index === index ? { ...opening, offset: drag.offset } : opening;
      });
      return Object.keys(SIDES).flatMap((side) => {
        const place = facadePlace(this.object, wing, side);
        return wellsOn({ ...this._owner(wing), openings }, side, this.groundOf(wing, side)).map(({ bottom, top, steps }) => {
          const ring = (points) => drawn(points.map((point) => place(...point)));
          return svg`<path class="thin well" d=${ring(top)}></path><path class="thin" d=${ring(bottom)}></path>${steps.map((step) => svg`<path class="thin" d=${ring(step.ring)}></path>`)}`;
        });
      });
    });
  }

  /** Which way round an arc goes from one place to another about a hinge. */
  _sweep(hinge, from, to) {
    const [p, q] = [minus(from, hinge), minus(to, hinge)];
    return p[0] * q[1] - p[1] * q[0] > 0 ? 1 : 0;
  }

  /** A wall between rooms, at its ends as far into the ones it meets as closes the corners. */
  _drawWall(wall, look = "") {
    if (this._isOpen(wall)) return svg`<line class=${look ? "line open" : "thin open"} x1=${wall.a[0]} y1=${wall.a[1]} x2=${wall.b[0]} y2=${wall.b[1]}></line>`;
    const way = heading(wall.a, wall.b);
    const [a, b] = [along(wall.a, way, -innerMet(this._shell.inner, wall.a, wall) / 2), along(wall.b, way, innerMet(this._shell.inner, wall.b, wall) / 2)];
    return svg`<line class="inner ${look}" stroke-width=${this._across(wall)} x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`;
  }

  _drawDoor(door, chosen, ghost = false) {
    const wall = door.wall ?? doorWall(this._walls, door);
    if (!wall) return nothing;
    // 0 and 1 open to the front, or to the left where the wall runs along the depth; even ones hang at the left or back end
    const way = forth(heading(wall.a, wall.b));
    const n = left(way);
    const half = this._across(wall) / 2 + 0.005;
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
    const at = labelPlace(clear, this._taken);
    const wide = reach(clear, at, [1, 0]);
    const room_ = Math.min((wide?.[0] ?? 1), (wide?.[1] ?? 1)) * 2;
    const name = this._name(index);
    // Smaller in a narrow room, and gone where it could not be read
    const size = Math.min(14, (room_ / pixel / Math.max(name.length, 6)) * 1.5);
    if (size < 7) return nothing;
    return svg`<text x=${at[0]} y=${at[1]} font-size=${size * pixel} font-weight="600" opacity=${room.name ? 1 : 0.6}>${name}</text>
      <text class="small" x=${at[0]} y=${at[1] + size * 1.25 * pixel} font-size=${size * 0.85 * pixel}>${room.undug ? nothing : `${metres(this._area(index), 1)} m²`}</text>`;
  }

  /** The stairs being put or changed with the pointer held down. */
  get _shaped() {
    if (!this._drag?.moved) return null;
    return ["stairs", "ring"].includes(this._drag.type) ? this._plan.stairs[this._drag.index] : this._ghost?.type === "stairs" ? this._ghost.stairs : null;
  }

  /** How far it is from stairs to the next walls. */
  _drawAround(stairs, pixel) {
    const [low, high] = stairs.corners;
    const centre = middle(low, high);
    return svg`${Object.values(EDGES).map(([axis, end]) => {
      const from = centre.map((value, which) => (which === axis ? [low, high][end][axis] : value));
      const way = axis ? [0, end ? 1 : -1] : [end ? 1 : -1, 0];
      const on = along(from, way, 0.01);
      const clear = this._clear.find((ring) => inside(ring, on));
      const far = clear ? reach(clear, on, way)[1] + 0.01 : 0;
      if (far < 0.03) return nothing;
      const to = along(from, way, far);
      return svg`<line class="line" x1=${from[0]} y1=${from[1]} x2=${to[0]} y2=${to[1]}></line>${this._pill(middle(from, to), `${metres(far)} m`, pixel)}`;
    })}`;
  }

  /** The clear distances from the chosen wall to both sides, while it is dragged where it is held. */
  /** Whether distances stand where the word at the front does. */
  _measuresFront() {
    const entry = this._chosen?.type === "window" && this._openings.find((opening) => this._isChosen(opening));
    return Boolean(entry) && this._deep(entry)[1] < -0.7;
  }

  /** How far the chosen window is from the corners of its wall, on the outside. */
  _drawCorners(pixel) {
    const entry = this._openings.find((opening) => this._isChosen(opening));
    if (!entry) return nothing;
    const out = this._deep(entry).map((value) => -value);
    // Numbers are wider than high
    const away = (Math.abs(out[0]) > 0.7 ? 34 : 15) * pixel;
    return this._corners(entry).map(({ gap, from, to }) => {
      if (gap < 0.05) return nothing;
      const [p, q] = [along(from, out, away), along(to, out, away)];
      return svg`<line class="line" x1=${p[0]} y1=${p[1]} x2=${q[0]} y2=${q[1]}></line>${this._pill(middle(p, q), `${metres(gap)} m`, pixel)}`;
    });
  }

  /** The stretches from a window to the ends of its wall, the left or back one first as the plan shows them: {end, side, gap, from, to}. */
  _corners({ a, b, wing, opening }) {
    const way = heading(a, b);
    const flat = Math.abs(way[0]) > 0.7;
    return cornerGaps(this._owner(wing), opening).map((gap, end) => {
      const [from, to] = end ? [b, along(b, way, gap)] : [a, along(a, way, -gap)];
      const on = (flat ? way[0] : way[1]) * (end ? 1 : -1) > 0;
      return { end, gap, from, to, on, side: flat ? (on ? "right" : "left") : on ? "front" : "back" };
    }).sort((one, other) => one.on - other.on);
  }

  _drawGaps(pixel) {
    if (this._chosen?.type === "window") return this._drawCorners(pixel);
    if (this._chosen?.type !== "wall") return nothing;
    const wall = this._chosenWall();
    const at = this._drag?.at ? nearest(this._drag.at, wall.a, wall.b).place : this._quarter(wall);
    const n = left(heading(wall.a, wall.b));
    const half = this._across(wall) / 2;
    return this._gaps(wall, at).map((gap, side) => {
      if (!gap) return nothing;
      const way = side ? [-n[0], -n[1]] : n;
      const [from, to] = [along(at, way, half), along(at, way, half + gap.clear)];
      return svg`<line class="line" x1=${from[0]} y1=${from[1]} x2=${to[0]} y2=${to[1]}></line>${this._pill(middle(from, to), `${metres(gap.clear)} m`, pixel)}`;
    });
  }

  _drawGhost(pixel) {
    const ghost = this._ghost;
    if (!ghost) return nothing;
    if (ghost.type === "door") return this._drawDoor({ ...ghost, type: "door", swing: 0 }, false, true);
    if (ghost.type === "window") return this._drawOpening({ ...ghost, index: 0 }, true);
    if (ghost.type === "stairs") {
      const geometry = stairGeometry(ghost.stairs, this._height);
      return svg`${drawStairs(geometry, pixel, { ghost: true })}${stairsWord(geometry, pixel)}`;
    }
    const small = ghost.parts[1];
    return svg`<path class="cut" d=${drawn(small.points)}></path>
      ${ghost.lines.map(([a, b]) => svg`<line class="line" stroke-dasharray="4 4" x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`)}
      <path class="ghost" clip-path="url(#outside)" stroke-width=${this._inner} d="M${ghost.path.map((p) => p.join(" ")).join("L")}"></path>
      ${ghost.parts.map((room) => {
        const clear = this._faces(room, shellFor(ghost.plan, this._shell));
        const at = labelPlace(clear);
        const [w, d] = [reach(clear, at, [1, 0]), reach(clear, at, [0, 1])];
        return w && d ? this._pill(at, `${metres(w[0] + w[1])} × ${metres(d[0] + d[1])}`, pixel) : nothing;
      })}`;
  }

  _renderDrawing() {
    const { x, z, width, height, pixel } = this._shown();
    const plan = this._plan;
    const chosenRoom = this._chosen?.type === "room" ? this._chosen.id : null;
    const line = this._chosen?.type === "wall" ? wholeWall(this._walls, this._chosenWall(), this._only)
      : chosenRoom && this._axis !== null ? this._giving(plan.rooms.findIndex((room) => room.id === chosenRoom), this._axis)?.end : null;
    const zs = this._outline.map(([, at]) => at);
    const xs = this._outline.map(([at]) => at);
    const traced = Boolean(this._traced);
    // Over a picture rooms only tint its paper
    const [ground, tint] = traced ? ["transparent", 13] : ["var(--sf-surface)", 17];
    return html`<svg class="plan ${this._tool} ${this._drag?.type === "pan" && this._drag.moved ? "panning" : ""}" viewBox="${x} ${z} ${width} ${height}" tabindex="0" role="group"
        aria-label=${t("Grundriss: {floor}", { floor: floorName(this.floor, this.object) })}
        @pointerdown=${this._down} @pointermove=${this._move} @pointerup=${this._up} @pointercancel=${this._up}
        @pointerleave=${() => { if (!this._drag) this._ghost = null; }}
        @wheel=${(event) => { event.preventDefault(); this._zoom(Math.exp(-event.deltaY * 0.0012), this._at(event)); }}>
      ${plan.rooms.map((room) => svg`<path class="room" fill="color-mix(in srgb, ${roomHue(room)} ${room.id === chosenRoom ? 2 * tint : tint}%, ${ground})" d=${drawn(room.points)}></path>`)}
      <pattern id="earth" width=${8 * pixel} height=${8 * pixel} patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line class="earth" y2=${8 * pixel} stroke-width=${2 * pixel}></line></pattern>
      ${plan.rooms.filter((room) => room.undug).map((room) => svg`<path class="room" fill="url(#earth)" d=${drawn(room.points)}></path>`)}
      ${this._floorLines().map(({ a, b }) => svg`<line class="below" x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`)}
      ${this._fromBelow.map((entry) => drawOpeningFor(entry, entry.boxes, pixel, { id: `open-${entry.index}`, chosen: this._chosen?.type === "opening" && this._chosen.index === entry.index }))}
      ${this._stairs.map((entry, index) => drawStairs(entry, pixel, { chosen: this._chosen?.type === "stairs" && this._chosen.index === index }))}
      <clipPath id="outside"><path d=${drawn(this._outline)}></path></clipPath>
      <g class="walls" clip-path="url(#outside)">${this._walls.filter((wall) => !line?.pieces.includes(wall)).map((wall) => this._drawWall(wall))}${(line?.pieces ?? []).map((wall) => this._drawWall(wall, "warm"))}</g>
      <path class="outer" d="${drawn(this._outline)}${drawn(clearOutline(this._outline, this._outline, this._outer))}"></path>
      ${this._drawRoof(pixel)}
      ${this._drawWells()}
      ${this._openings.map((entry) => this._drawOpening(entry))}
      ${this._chosen?.type === "facade" ? this._chosenFacade().pieces.map(({ a, b }) => {
        const [into, thick] = [this._deep({ a, b }), this._thick(middle(a, b))];
        return svg`<path class="halo" d=${drawn([a, b, along(b, into, thick), along(a, into, thick)])}></path>`;
      }) : nothing}
      ${plan.doors.map((door, index) => this._drawDoor(door, this._chosen?.type === "door" && this._chosen.index === index))}
      ${chosenRoom ? svg`<path class="room chosen" fill="none" d=${drawn(this._clear[plan.rooms.findIndex((room) => room.id === chosenRoom)])}></path>` : nothing}
      ${this._ghost?.type === "wall" || traced ? nothing : plan.rooms.map((room, index) => this._drawLabel(room, index, pixel))}
      ${(this._drag?.lines ?? []).map(([a, b]) => svg`<line class="line" stroke-dasharray="4 4" x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`)}
      ${this._drawGaps(pixel)}
      ${this._fromBelow.map((entry) => stairsWord(entry, pixel, true))}
      ${this._stairs.map((entry) => stairsWord(entry, pixel))}
      ${!this._shaped && matchMedia("(any-pointer: fine)").matches ? this._rings().map(({ at }) => svg`<circle class="ring" cx=${at[0]} cy=${at[1]} r=${5 * pixel}></circle>`) : nothing}
      ${this._drawGhost(pixel)}
      ${this._shaped ? this._drawAround(this._shaped, pixel) : nothing}
      ${this._measuresFront() ? nothing : svg`<text class="small" x=${(Math.min(...xs) + Math.max(...xs)) / 2} y=${Math.max(...zs) + 20 * pixel} font-size=${12 * pixel}>${t("vorn")}</text>`}
      <g transform="translate(${x + 30 * pixel} ${z + height - 34 * pixel}) scale(${pixel}) rotate(${-((this.north ?? 0) + (this.object.rotation ?? 0))})">
        <path d="M0 -16L6 8L0 4L-6 8Z" fill="var(--sf-muted)"></path><text class="small" y="-19" font-size="11">N</text></g>
    </svg>`;
  }

  _hint() {
    if (this._shaped) {
      const [low, high] = this._shaped.corners;
      const size = `${stepsText(stairGeometry(this._shaped, this._height))} · ${metres(high[0] - low[0])} × ${metres(high[1] - low[1])} m`;
      return this._drag.touch ? size : `${size} · ${t("Alt: auf den Zentimeter genau")}`;
    }
    if (this._drag?.moved && this._drag.type !== "pan") return this._drag.touch ? null : t("Alt: auf den Zentimeter genau");
    if (this._tool === "wall" && this._traced) {
      return matchMedia("(pointer: coarse)").matches ? t("Fahr die Wände im Bauplan mit dem Finger nach, die langen zuerst. Zwei Finger verschieben das Bild.") : t("Zieh die Wände im Bauplan nach, die langen zuerst.");
    }
    if (this._tool === "wall" && this.hasAttribute("narrow")) return t("In einen Raum tippen: Eine Wand teilt ihn. Oder die Wand ziehen, wie sie laufen soll, auch um die Ecke.");
    if (this._tool === "wall") return t("In einen Raum klicken: eine Wand teilt ihn. Oder die Wand ziehen, wie sie laufen soll; um die Ecke gezogen trennt sie eine Ecke ab.");
    if (this._tool === "door" && this.floor === BASEMENT) return t("Auf eine Wand klicken, dort kommt eine Tür hin. In einer Außenwand bekommt sie eine Außentreppe.");
    if (this._tool === "door") {
      return this._walls.length ? t("Auf eine Wand klicken, dort kommt eine Tür hin. In einer Außenwand wird es eine Haustür.")
        : t("Auf eine Außenwand klicken: dort kommt eine Haustür hin. Für Türen zwischen Räumen zuerst den Raum mit einer Wand teilen.");
    }
    if (this._tool === "window" && this.floor === BASEMENT) return t("Auf eine Außenwand klicken, dort kommt ein Kellerfenster hin, wo nötig mit Lichtschacht.");
    if (this._tool === "window" && this._inAttic) return t("Auf eine Giebelwand klicken, dort kommt ein Fenster hin. Dachfenster und Gauben setzt du beim Haus unter „Gauben, Dachfenster, Schornsteine“.");
    if (this._tool === "window") return t("Auf eine Außenwand klicken, dort kommt ein Fenster hin.");
    if (this._tool === "stairs") return t("Von der untersten Stufe aus über die Treppe ziehen. Ein Klick in den Raum setzt eine, die passt.");
    return this._chosen ? null : t("Raum, Wand, Tür, Fenster oder Treppe anklicken. Alles außer Räumen und Außenwänden lässt sich ziehen.");
  }

  /** A field for a length as building plans give it. What cannot be is given back with the reason, unless the change itself explains it. */
  _number(label, value, change, options = {}) {
    return html`<label class="field">${label} (${options.unit ?? "m"})${this._input(value, change, options)}</label>`;
  }

  /** Only what is typed into; without a unit a whole number. */
  _input(value, change, { unit = "m", min = LEAST, max = 100, disabled = false, explains = false, label = null } = {}) {
    const shown = (at) => (unit === "m" ? metres(at) : metres(at, Math.abs(at - Math.round(at)) < 0.05 ? 0 : 1));
    const take = (field, by = 0) => {
      const next = (unit ? typed(field.value, unit, min, max) : Math.round(Number.parseFloat(field.value))) + by;
      field.value = field.defaultValue;
      this._note = null;
      if (Number.isNaN(next)) return;
      if (explains || (next >= min - 1e-6 && next <= max + 1e-6)) change(next);
      else this._note = unit ? t("Möglich sind {min} bis {max} {unit}.", { min: shown(min), max: shown(max), unit }) : t("Möglich sind {min} bis {max}.", { min, max });
    };
    return html`<input type="text" inputmode="decimal" autocomplete="off" aria-label=${label ?? nothing} ?disabled=${disabled} value=${shown(value)} .value=${shown(value)}
        @focus=${(event) => event.target.select()} @change=${(event) => take(event.target)}
        @keydown=${(event) => {
          if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
          event.preventDefault();
          take(event.target, (event.key === "ArrowUp" ? 1 : -1) * ({ m: FINE, cm: 0.5 }[unit] ?? 1));
        }} />`;
  }

  _panelHead(title) {
    return html`<h3><span>${title}</span><button class="x" title=${t("Auswahl aufheben (Esc)")} aria-label=${t("Auswahl aufheben (Esc)")} @click=${() => this._take(null)}>${icon("close", 16)}</button></h3>`;
  }

  /** A centimetre either way along a direction for what is chosen: fingers have no arrow keys. */
  _renderSteps(way) {
    const step = (key, turn, label) => html`<button class="secondary wide" title=${label} aria-label=${label} @click=${() => this._nudge(key, FINE)}>
      <span style="display: grid; transform: rotate(${turn}deg)">${icon("chevron", 16)}</span>1 cm</button>`;
    return html`<div class="pair steps">${Math.abs(way[0]) > Math.abs(way[1])
      ? html`${step("ArrowLeft", 90, t("1 cm nach links"))}${step("ArrowRight", -90, t("1 cm nach rechts"))}`
      : html`${step("ArrowUp", 180, t("1 cm nach hinten"))}${step("ArrowDown", 0, t("1 cm nach vorn"))}`}</div>`;
  }

  /** The room behind a window or door in an outer wall. */
  _roomBehind(entry) {
    const p = along(middle(entry.a, entry.b), this._deep(entry), this._thick(middle(entry.a, entry.b)) + 0.05);
    return this._plan.rooms.findIndex((room) => inside(room.points, p));
  }

  /** What stands around a room, each with what it is called and what choosing it takes. */
  _around(index) {
    const ring = this._plan.rooms[index].points;
    // Where it lies as seen from the room
    const side = (wall) => {
      const n = left(heading(wall.a, wall.b));
      const [x, z] = inside(ring, along(middle(wall.a, wall.b), n, 0.05)) ? [-n[0], -n[1]] : n;
      return Math.abs(x) > Math.abs(z) ? SIDES[x > 0 ? "right" : "left"] : SIDES[z > 0 ? "front" : "back"];
    };
    const to = (wall) => { const other = wall.rooms.find((room) => room !== index); return (other ?? null) === null ? "" : ` · ${this._name(other)}`; };
    const mine = (wall) => wall?.rooms.includes(index);
    return [
      ...this._plan.doors.map((door, at) => ({ door, at, wall: doorWall(this._walls, door) })).filter(({ wall }) => mine(wall))
        .map(({ door, at, wall }) => ({ label: `${DOOR_TYPES[door.type ?? "door"]} ${side(wall)}${to(wall)}`, hit: { type: "door", index: at } })),
      ...this._openings.filter((entry) => this._roomBehind(entry) === index).map((entry) => ({ label: this._openingName(entry), hit: { type: "window", opening: entry } })),
      ...this._walls.filter(mine).map((wall) => ({ label: `${t("Wand")} ${side(wall)}${to(wall)}`, hit: { type: "wall", wall } })),
    ];
  }

  _openingName({ opening, wing, side }) {
    if (opening.name) return opening.name;
    const own = wing === null ? null : this.object.wings[wing];
    const name = `${OPENING_TYPES[opening.type ?? "window"]} ${SIDES[own ? facing(own, side) : side]}`;
    return own ? `${name} (${own.name || t("Anbau {number}", { number: wing + 1 })})` : name;
  }

  /** Puts a wall through the middle of a room: along its depth (1) or its width (0). */
  _halve(index, axis) {
    const { points } = this._plan.rooms[index];
    const [way, across] = axis ? [[0, 1], [1, 0]] : [[1, 0], [0, 1]];
    const at = labelPlace(this._clear[index]);
    const wide = reach(this._clear[index], at, across);
    const centre = wide && along(at, across, (wide[1] - wide[0]) / 2);
    const line = centre && reach(points, centre, way);
    const next = line && divide(this._plan, this._shell, index, [along(centre, way, -line[0]), along(centre, way, line[1])]);
    if (!next) {
      this._note = t("Zum Teilen ist der Raum hier zu schmal.");
      return;
    }
    this._keep(next);
    this._tool = "pick";
    this._take({ type: "room", id: next.rooms.at(-1).id });
  }

  _renderRoom(index) {
    const room = this._plan.rooms[index];
    const rename = (name) => this._keep({ ...this._plan, rooms: this._plan.rooms.map((entry) => (entry === room ? { ...room, name: name.trim() || null } : entry)) });
    const words = [{ "-1": t("links"), 1: t("rechts") }, { "-1": t("hinten"), 1: t("vorn") }];
    const size = (label, axis) => {
      const giving = this._giving(index, axis);
      if (!giving) return nothing;
      const { clear, ends, end } = giving;
      const at = this._outline.map((p) => p[axis]);
      const choose = (sign) => {
        this._axis = axis;
        this._sides = this._sides.map((side, other) => (other === axis ? sign : side));
      };
      // A press on a side must not take the focus: a number typed before it would already move the other wall
      return html`<div class="sized" @focusin=${(event) => { if (event.target.tagName === "INPUT") this._axis = axis; }}>
        ${this._number(label, clear, (value) => this._stretch(end.wall, end.side, clear, value, index), { max: Math.max(...at) - Math.min(...at), disabled: !end, explains: true })}
        ${ends.length > 1 ? html`<div class="sides" role="group" aria-label=${t("{size}: Welche Wand rückt", { size: label })}>${[-1, 1].map((sign) => html`<button aria-pressed=${end.sign === sign}
          @mousedown=${(event) => event.preventDefault()} @click=${() => choose(sign)}>${words[axis][sign]}</button>`)}</div>` : nothing}</div>`;
    };
    const giving = this._axis === null ? null : this._giving(index, this._axis);
    const longer = giving?.end && this._parts(giving.end.wall).some((part) => part.room === index);
    const moves = () => {
      const { ends, end } = giving;
      const names = [...new Set(end.others.map((other) => `„${this._name(other)}“`))].join(", ");
      const kept = ends.find((other) => other !== end && other.typed > end.typed);
      return html`${t("Die Wand {side} rückt (im Plan markiert).", { side: words[this._axis][end.sign] })} ${names ? t("Das ändert auch {names}.", { names }) : nothing}
        ${kept && this._sides[this._axis] === null ? t("Das Maß auf der anderen Seite ist neuer, es bleibt.") : nothing}`;
    };
    const around = this._around(index);
    const dig = (undug) => this._keep({ ...this._plan, rooms: this._plan.rooms.map((entry) => (entry === room ? { ...room, undug } : entry)) });
    return html`${this._panelHead(this._name(index))}
      ${this.floor === BASEMENT ? html`<label class="check"><input type="checkbox" .checked=${Boolean(room.undug)} @change=${(event) => dig(event.target.checked)} /> ${t("Nicht unterkellert (hier ist Erde)")}</label>` : nothing}
      ${room.undug ? nothing : html`
      <label class="field">${t("Name")}<input type="text" maxlength="60" placeholder=${t("Raum {number}", { number: index + 1 })} value=${room.name ?? ""} .value=${room.name ?? ""} @change=${(event) => rename(event.target.value)} /></label>
      <div class="chips">${NAMES.map((name) => html`<button aria-pressed=${room.name === name} @click=${() => rename(name)}>${name}</button>`)}</div>`}
      <div class="pair">${size(t("Breite"), 0)}${size(t("Tiefe"), 1)}</div>
      <p>${this._areaText(index)} ${giving?.end ? moves() : t("Eine neue Breite oder Tiefe verschiebt die Wand zum Nachbarraum.")}</p>
      ${longer ? html`<label class="check"><input type="checkbox" .checked=${this._part === room.id} @change=${(event) => { this._part = event.target.checked ? room.id : null; }} /> ${t("Nur an diesem Raum, der Rest der Wand bleibt")}</label>` : nothing}
      <div class="pair"><button class="secondary wide" @click=${() => this._halve(index, 1)}>${icon("splitX", 18)}${t("Teilen")}</button>
        <button class="secondary wide" @click=${() => this._halve(index, 0)}>${icon("splitY", 18)}${t("Teilen")}</button></div>
      ${around.length ? html`<p>${t("Türen, Fenster und Wände dieses Raums")}</p>
        <div class="chips">${around.map(({ label, hit }) => html`<button @click=${() => {
          this._choose(hit);
          // Arrow keys and Delete are for what is chosen from now on
          this.renderRoot.querySelector("svg.plan").focus({ preventScroll: true });
        }}>${label}</button>`)}</div>` : nothing}
      ${room.undug ? nothing : this._renderTie(room)}`;
  }

  /** What Home Assistant tells of a room: its area and entities of its own. */
  _renderTie(room) {
    const change = (told) => this._keep({ ...this._plan, rooms: this._plan.rooms.map((entry) => (entry === room ? { ...room, ...told } : entry)) });
    const connect = (id) => {
      const area = this.areas?.find((entry) => entry.area_id === id);
      change({ area: id || null, ...(room.name || !area ? {} : { name: area.name.slice(0, 60) }) });
    };
    const entities = room.entities ?? [];
    const [match] = matching([room], this.areas, this.object);
    const shown = roomStates(room, this.areas, this.states);
    const words = roomWords(shown).map(({ text }) => text);
    const tied = room.area || entities.length;
    const names = new Map((this.entityList ?? []).map(({ entity_id: id, name }) => [id, name]));
    return html`<div class="tie"><h3>${t("Aus Home Assistant")}</h3>
      ${match ? html`<button class="secondary wide" @click=${() => connect(match[1].area_id)}>${t("Mit Bereich „{area}“ verbinden", { area: match[1].name })}</button>` : nothing}
      <div class="field"><span>${t("Bereich")}</span><sf-picker label=${t("Bereich")} hide-values empty-label=${t("keiner")} .value=${room.area ?? ""}
        .options=${[...(this.areas ?? []).map((area) => ({ value: area.area_id, label: area.name })), ...(room.area && !this.areas?.some((area) => area.area_id === room.area) ? [{ value: room.area, label: room.area }] : [])]}
        @change=${(event) => connect(event.detail.value)}></sf-picker></div>
      ${entities.length ? html`<ul>${entities.map((id) => html`<li><span>${this.states?.[id] ? `${this.states[id].name}: ${entityValue(this.states[id])}` : names.get(id) ?? id}</span>
        <button title=${t("Entfernen")} aria-label=${t("{name} entfernen", { name: names.get(id) ?? this.states?.[id]?.name ?? id })} @click=${() => change({ entities: entities.filter((entry) => entry !== id) })}>${icon("trash", 15)}</button></li>`)}</ul>` : nothing}
      <div class="field"><span>${t("Entität hinzufügen")}</span><sf-picker label=${t("Entität hinzufügen")} empty-label=${t("keine")} .value=${""} .options=${(this.entityList ?? []).filter(({ entity_id: id }) => !entities.includes(id)).map(({ entity_id: id, name }) => ({ value: id, label: name }))}
        @focusin=${() => this._emit("entities-wanted")} @change=${(event) => {
          const { value } = event.detail;
          // Empty again for the next one
          event.target.value = "";
          if (value && entities.length < MOST_ENTITIES) change({ entities: [...entities, value] });
        }}></sf-picker></div>
      ${shown.unsure ? html`<p>${t("Der Bereich hat mehrere Thermometer. Füge das richtige hier als Entität hinzu oder leg es in Home Assistant beim Bereich fest.")}</p>` : nothing}
      <p>${tied ? words.length ? t("Im 3D-Blick steht: {words}.", { words: words.join(", ") }) : t("Gerade gibt es hier nichts zu zeigen.")
        : t("Der 3D-Blick zeigt dann Temperatur, Licht, Rollläden und offene Fenster dieses Raums. Geschaltet wird nichts.")}</p></div>`;
  }

  /** What a room measures, and what of it stairs or their opening take. */
  _areaText(index) {
    const area = metres(this._area(index), 1);
    if (this._living) return t("{area} m² Wohnfläche: bis 1 m Höhe zählt nichts, bis 2 m die Hälfte. Der Boden hat {floor} m².", { area, floor: metres(freeArea(this._clear[index], this._taken), 1) });
    const part = (boxes) => freeArea(this._clear[index], []) - freeArea(this._clear[index], boxes);
    const [stairs, open] = [part(this._stairs.flatMap(({ flights }) => flights)), part(this._fromBelow.flatMap(({ boxes }) => boxes))];
    if (stairs > 0.05) return t("{area} m² zwischen den Wänden, ohne die Treppe ({stairs} m²).", { area, stairs: metres(stairs, 1) });
    return open > 0.05 ? t("{area} m² zwischen den Wänden, ohne die Treppenöffnung ({stairs} m²).", { area, stairs: metres(open, 1) }) : t("{area} m² zwischen den Wänden.", { area });
  }

  _renderStairs() {
    const { index } = this._chosen;
    const { stairs } = this._stairs[index];
    return html`${this._panelHead(stairsTitle(this.object, this.floor))}
      ${stairsCard({
        object: this.object, floor: this.floor, stairs, height: this._height, walls: leansOn(stairs.corners, wallFaces(this._plan, this._shell)),
        input: (...rest) => this._input(...rest), number: (...rest) => this._number(...rest),
        change: (next) => this._keep(this._changeStairs(this._plan, index, next)), remove: () => this._remove(),
      })}${this._renderSteps([1, 0])}${this._renderSteps([0, 1])}`;
  }

  /** Stairs from below are changed where they begin. */
  _renderOpeningFor() {
    const { index } = this._chosen;
    return html`${this._panelHead(stairsBelowTitle(this.floor))}
      <p>${t("Sie beginnt im {floor} und wird dort geändert.", { floor: floorName(this.floor - 1, this.object) })}</p>
      <button class="secondary wide" @click=${() => {
        this._meant = { type: "stairs", index };
        this._emit("floor", { floor: this.floor - 1 });
      }}>${icon("pencil", 16)}${t("Dort bearbeiten")}</button>`;
  }

  _renderWall() {
    const wall = this._chosenWall();
    const gaps = this._gaps(wall);
    // Named by the room on that side, the left or upper one first
    const flat = Math.abs(heading(wall.a, wall.b)[0]) > 0.7;
    const n = left(heading(wall.a, wall.b));
    const order = (flat ? n[1] : n[0]) < 0 ? [0, 1] : [1, 0];
    const line = wholeWall(this._walls, wall);
    const most = Math.max(...[0, 1].map((axis) => { const at = this._outline.map((p) => p[axis]); return Math.max(...at) - Math.min(...at); }));
    const own = this._plan.walls?.length ? this._shell.inner.walls.find(({ pieces }) => pieces.some(({ a, b }) => distance(a, wall.a) + distance(b, wall.b) < 0.001))?.own : false;
    const thicken = (thickness) => {
      const next = thickenWall(this._plan, this._shell, wall, thickness);
      if (next) this._keep(next);
      else this._note = t("So dick kann diese Wand nicht werden: Ein Raum daneben wäre dann zu schmal.");
    };
    const open = this._isOpen(wall);
    const parts = this._parts(wall);
    const part = parts.some(({ room }) => room !== null && room === this._only) ? this._part : null;
    const between = wall.rooms[1] === null ? null : { one: this._name(wall.rooms[0]), other: this._name(wall.rooms[1]) };
    const setOpen = (next) => {
      const plan = openWall(this._plan, this._shell, wall, next);
      if (plan) this._keep(plan);
      else this._note = t("Hier ist kein Platz für eine Wand: Ein Raum daneben wäre dann zu schmal.");
    };
    return html`${this._panelHead(open ? t("Offen, ohne Wand") : t("Wand"))}
      ${open ? html`<p>${t("„{one}“ und „{other}“ gehen hier ineinander über. Jeder Raum behält Namen und Fläche.", between)}</p>` : nothing}
      ${!open && this._endsInOpening([line.a, line.b], this._across(wall)) ? html`<div class="alert warn">${t("Diese Wand trifft auf ein Fenster oder eine Haustür.")}</div>` : nothing}
      ${!open && standsOver(line, this._fromBelow.flatMap(({ boxes }) => boxes), this._across(wall)) ? html`<div class="alert warn">${t("Diese Wand steht über der Treppenöffnung.")}</div>` : nothing}
      ${parts.length > 1 ? html`<div class="chips" role="group" aria-label=${t("Was rückt")}><span>${t("Es rückt:")}</span>${parts.map(({ room }) => {
        const id = room === null ? null : this._plan.rooms[room].id;
        return html`<button aria-pressed=${part === id} @click=${() => { this._part = id; }}>${room === null ? t("die ganze Wand") : t("nur an „{name}“", { name: this._name(room) })}</button>`;
      })}</div>` : nothing}
      ${open ? nothing : html`<p>${t("Lichter Abstand zur nächsten Wand. Eine Zahl eintippen rückt die Wand genau dorthin.")}</p>`}
      ${order.map((side) => (gaps[side] ? this._number(this._name(gaps[side].index), gaps[side].clear, (value) => {
        const by = this._stretch(wall, side, gaps[side].clear, value, gaps[side].index);
        if (by) this._chosen = { type: "wall", at: along(this._chosen.at, n, by) };
      }, { max: most, explains: true }) : nothing))}
      ${this._renderSteps(n)}
      ${open ? nothing : this._number(t("Dicke"), this._across(wall) * 100, (next) => thicken(Math.round(next * 10) / 1000), { unit: "cm", min: INNER_CM[0], max: INNER_CM[1] })}
      ${own && !open ? html`<button class="secondary wide" @click=${() => thicken(null)}>${icon("undo", 16)}${t("Wie die anderen Innenwände ({size} cm)", { size: centimetres(this._inner) })}</button>` : nothing}
      ${between ? html`<button class="secondary wide" title=${open ? nothing : t("Etwa für eine offene Küche: keine Wand, aber weiter zwei Räume")} @click=${() => setOpen(!open)}>
        ${icon(open ? "splitX" : "unwalled", 16)}${open ? t("Wand einsetzen") : t("Öffnen: keine Wand, zwei Räume")}</button>` : nothing}
      <button class="secondary wide danger" ?disabled=${wall.rooms[1] === null} @click=${() => this._remove()}>${icon("trash", 16)}${t("Verbinden: ein einziger Raum")}</button>`;
  }

  /** Whether a wall with these ends runs into a window or door of the outer walls. */
  _endsInOpening(ends, thick = this._inner) {
    return this._openings.some(({ a, b }) => ends.some((end) => nearest(end, a, b).away < thick / 2));
  }

  /** The two rooms at a door: the one it opens into with a swing of 0 or 1, then the one with 2 or 3. */
  _doorRooms(door, wall) {
    const n = left(forth(heading(wall.a, wall.b)));
    const ahead = along(door.at, n, this._across(wall) / 2 + 0.05);
    return inside(this._plan.rooms[wall.rooms[0]].points, ahead) ? wall.rooms : [wall.rooms[1], wall.rooms[0]];
  }

  _renderDoor() {
    const plan = this._plan;
    const door = plan.doors[this._chosen.index];
    const wall = doorWall(this._walls, door);
    const change = (values) => this._keep({ ...plan, doors: plan.doors.map((entry) => (entry === door ? { ...door, ...values } : entry)) });
    const swing = door.swing ?? 0;
    const flat = Math.abs(heading(wall.a, wall.b)[0]) > 0.7;
    const most = doorIn(wall, door.at, distance(wall.a, wall.b), this._shell)?.width ?? door.width;
    return html`${this._panelHead(DOOR_TYPES[door.type ?? "door"])}
      <div class="chips">${Object.entries(DOOR_TYPES).map(([type, label]) => html`<button aria-pressed=${(door.type ?? "door") === type} @click=${() => change({ type })}>${label}</button>`)}</div>
      ${this._number(t("Breite"), door.width, (width) => change(doorIn(wall, door.at, width, this._shell)), { min: DOOR_LEAST, max: most })}
      ${door.type === "open" ? nothing : html`<div class="chips"><span>${t("Öffnet in:")}</span>${this._doorRooms(door, wall).map((index, side) => html`<button aria-pressed=${swing >> 1 === side}
          @click=${() => change({ swing: side * 2 + (swing % 2) })}>${this._name(index)}</button>`)}</div>
        <button class="secondary wide" @click=${() => change({ swing: swing ^ 1 })}>${icon("swap", 16)}${flat ? t("Anschlag links/rechts tauschen") : t("Anschlag vorn/hinten tauschen")}</button>`}
      ${door.type === "glass" ? doorGlassCard({
        glass: door.glass, width: door.width ?? 0.9, height: door.height ?? 2.05, inside: true, change: (glass) => change({ glass }),
        number: (label, value, take, options) => this._number(label, value, take, options),
      }) : nothing}
      ${this._renderSteps(heading(wall.a, wall.b))}
      <button class="secondary wide danger" @click=${() => this._remove()}>${icon("trash", 16)}${t("Entfernen")}</button>`;
  }

  _renderWindow() {
    const entry = this._openings.find((opening) => this._isChosen(opening));
    const { opening, side, wing } = entry;
    const owner = this._owner(wing);
    const size = openingSize(opening);
    const type = opening.type ?? "window";
    const floor = opening.floor ?? 0;
    const at = opening.offset ?? 0;
    const [from, to] = stretches(owner, side, floor).find((stretch) => at >= stretch[0] && at <= stretch[1]) ?? [-size.width / 2, size.width / 2];
    const most = Math.floor((to - from) * 100) / 100;
    // A height or sill that takes it out of its wall is not taken; one already out may come back
    const upright = (values) => {
      if (sticksOut(owner, { ...opening, ...values }) && !sticksOut(owner, opening)) this._note = t("So hoch reicht die Wand an dieser Stelle nicht.");
      else this._changeWindow(entry, values);
    };
    return html`${this._panelHead(this._openingName(entry))}
      <div class="chips">${Object.entries(OPENING_TYPES).map(([key, label]) => html`<button aria-pressed=${type === key} @click=${() => {
        // Another kind has its own height and sill
        const values = { type: key, height: null, sill: null };
        const { width } = openingSize({ ...opening, ...values });
        this._changeWindow(entry, width > most ? { ...values, width: most } : values);
      }}>${label}</button>`)}</div>
      ${floor < this.floor
        ? html`${this._number(t("Breite"), size.width, (width) => this._changeWindow(entry, { width: round(width) }), { min: LEAST_OPENING, max: Math.max(most, size.width) })}
            <p>${t("Reicht aus dem {floor} herauf. Höhe und Brüstungshöhe stehen dort.", { floor: floorName(floor, this.object) })}</p>`
        : html`<div class="pair">
            ${this._number(t("Breite"), size.width, (width) => this._changeWindow(entry, { width: round(width) }), { min: LEAST_OPENING, max: Math.max(most, size.width) })}
            ${this._number(t("Höhe"), size.height, (height) => upright({ height: round(height), ...(opening.rise > height && { rise: round(height) }) }), { min: LEAST_OPENING, max: 10 })}
            ${type === "window" ? this._number(t("Brüstungshöhe"), size.sill, (sill) => upright({ sill: round(sill) }), { min: 0, max: 8 }) : nothing}</div>
            <p>${sizeNote(opening)}</p>
            ${isLeaf(opening) ? nothing : html`<label class="check"><input type="checkbox" .checked=${Boolean(opening.shutter)} @change=${(event) => this._changeWindow(entry, { shutter: event.target.checked })} /> ${t("mit Rollladen")}</label>
              ${opening.shutter && this._unshuttered ? html`<button class="secondary wide" @click=${() => this._shutterAll()}>${t("Alle Fenster haben Rollläden")}</button>` : nothing}`}
            ${isLeaf(opening) ? doorGlassCard({
              glass: opening.glass, ...size, inside: false, change: (glass) => this._changeWindow(entry, { glass }),
              number: (label, value, take, options) => this._number(label, value, take, options),
            }) : nothing}
            ${entry.index === null || !this.groundOf ? nothing : wellCard({
              owner, opening, index: entry.index, ground: this.groundOf(wing, side), change: (well) => this._changeWindow(entry, { well }),
              number: (label, value, take, options) => this._number(label, value, take, options),
            })}`}
      <div class="pair">${this._corners(entry).map(({ end, side: towards, gap }) => this._number(t("Bis Ecke {side}", { side: SIDES[towards] }), Math.max(gap, 0),
        (value) => this._changeWindow(entry, { offset: offsetFrom(owner, opening, end, value) }), { min: 0, max: Math.max(facadeLength(owner, side) - size.width, 0) }))}</div>
      <p>${t("Bis Ecke: von der Öffnung bis zur Außenecke der Wand.")}</p>
      ${this._renderSteps(heading(entry.a, entry.b))}
      <button class="secondary wide" @click=${() => {
        const index = this._ownIndex(entry);
        if (entry.index === null) this._changeWindow(entry, {});
        this._emit("facade", { wing, side, index });
      }}>${icon("window", 16)}${t("Form und Höhe in der Fassade")}</button>
      <button class="secondary wide danger" @click=${() => this._remove()}>${icon("trash", 16)}${t("Entfernen")}</button>`;
  }

  _facadeName({ wing, side }) {
    const own = wing === null ? null : this.object.wings[wing];
    return own ? `${SIDES[facing(own, side)]} (${own.name || t("Anbau {number}", { number: wing + 1 })})` : SIDES[side];
  }

  /** How thick one facade's wall is: its own thickness, or that of all outer walls. */
  _facadeThick({ wing, side }) {
    return (wing === null ? this.object : this.object.wings[wing]).outer_walls?.[side] ?? this.object.outer_wall ?? OUTER_WALL;
  }

  _renderFacade() {
    const { wing, side } = this._chosen;
    const usual = this.object.outer_wall ?? OUTER_WALL;
    const own = (wing === null ? this.object : this.object.wings[wing]).outer_walls?.[side];
    const change = (thick) => this._edit((object) => {
      const target = wing === null ? object : object.wings[wing];
      const { [side]: _, ...others } = target.outer_walls ?? {};
      target.outer_walls = thick === null ? others : { ...others, [side]: thick };
    });
    return html`${this._panelHead(`${t("Außenwand")} ${this._facadeName(this._chosen)}`)}
      ${this._number(t("Dicke"), this._facadeThick(this._chosen) * 100, (next) => change(Math.round(next * 10) / 1000), { unit: "cm", min: OUTER_CM[0], max: OUTER_CM[1] })}
      <p>${t("Steht hier ein anderes Haus direkt an, hat die Wand meist keine Dämmung und ist dünner. Die Außenmaße bleiben, nur die Räume dahinter werden größer oder kleiner. Gilt für alle Etagen.")}</p>
      ${own === undefined ? nothing : html`<button class="secondary wide" @click=${() => change(null)}>${icon("undo", 16)}${t("Wie die anderen Außenwände ({size} cm)", { size: centimetres(usual) })}</button>`}`;
  }

  _renderFloor() {
    const plan = this._plan;
    const planned = isPlanned(this.object, this.floor);
    const sources = floorsOf(this.object).filter((floor) => floor !== this.floor && isPlanned(this.object, floor) && planOf(this.object, floor).rooms.length > 1);
    const sameShape = (floor) => JSON.stringify(planOutline(this.object, floor)) === JSON.stringify(this._outline);
    // Where stairs begin or arrive: a step before the lowest one, a step on from the highest
    const landings = [...this._stairs.map(({ start, outline }) => [start, outline]), ...this._fromBelow.map(({ end, outline }) => [end, outline])].map(([[a, b], outline]) => {
      const aside = left(heading(a, b));
      const at = middle(a, b);
      return along(at, aside, inside(outline, along(at, aside, 0.05)) ? -0.3 : 0.3);
    });
    const reachable = (index) => plan.doors.some((door) => doorWall(this._walls, door)?.rooms.includes(index))
      || this._walls.some((wall) => wall.rooms.includes(index) && this._isOpen(wall))
      || this._openings.some((entry) => ["door", "garage_door"].includes(entry.opening.type) && this._roomBehind(entry) === index)
      || landings.some((at) => inside(plan.rooms[index].points, at));
    const thick = (label, key, value, [min, max]) => this._number(label, value * 100, (next) => this._edit((object) => { object[key] = Math.round(next * 10) / 1000; }), { unit: "cm", min, max });
    const picture = this._renderPictureCard();
    const basement = this.floor === BASEMENT && this.object.basement;
    const dug = (key, scale) => (next) => this._edit((object) => { object.basement[key] = Math.round((next / scale) * 1000) / 1000; });
    // What helps to begin stands above
    const first = plan.rooms.length === 1 || this._pictures.shown;
    const spread = this._tool === "window" && this._spread().length > 0;
    const ties = matching(plan.rooms, this.areas, this.object);
    return html`${spread ? html`<div class="card"><p>${t("Die Fenster dieser Etage hat Sunflow nur verteilt. Nimm sie weg und setz sie dahin, wo sie wirklich sind.")}</p>
        <button class="secondary wide" @click=${() => this._clearSpread()}>${icon("trash", 16)}${t("Alle wegnehmen")}</button></div>` : nothing}
      ${first ? picture : nothing}
      <h3><span>${floorName(this.floor, this.object)}</span><span class="num" style="flex: none">${metres(plan.rooms.reduce((sum, _, index) => sum + (plan.rooms[index].undug ? 0 : this._area(index)), 0), 1)} m²</span></h3>
      <ul class="list">${plan.rooms.map((room, index) => html`<li><button @click=${() => { this._choose({ type: "room", index }); }}>
        <span class="dot" style="background: ${roomHue(room)}"></span><span class="name">${this._name(index)}${plan.rooms.length > 1 && !plan.rooms[index].undug && !reachable(index) ? html`<small>${t("noch ohne Tür")}</small>` : nothing}</span>
        <span class="num">${metres(this._area(index), 1)} m²</span></button></li>`)}
        ${this._stairs.map((entry, index) => html`<li><button @click=${() => this._choose({ type: "stairs", index })}>${icon("stairs", 15)}<span class="name">${stairsTitle(this.object, this.floor)}</span><span class="num">${stepsText(entry)}</span></button></li>`)}
        ${this._fromBelow.map(({ index }) => html`<li><button @click=${() => this._choose({ type: "opening", index })}>${icon("stairs", 15)}<span class="name">${stairsBelowTitle(this.floor)}</span></button></li>`)}
        ${planned && !this._stairs.length && hasFloor(this.object, this.floor + 1) ? html`<li><button @click=${() => this._use("stairs")}>${icon("stairs", 15)}<span class="name"><small>${t("Noch ohne Treppe nach oben")}</small></span></button></li>` : nothing}</ul>
      ${plan.rooms.length === 1
        ? sources.filter(sameShape).map((floor) => html`<button class="secondary wide" @click=${() => {
          // The walls, not what the rooms down there are used for
          const from = structuredClone(planOf(this.object, floor));
          this._keep({ ...from, floor: this.floor, rooms: from.rooms.map(({ undug: _, area: _area, entities: _entities, ...room }) => ({ ...room, name: null })), stairs: this._plan.stairs });
          this._tool = "pick";
        }}>${icon("duplicate", 16)}${t("Wände von „{floor}“ übernehmen", { floor: floorName(floor, this.object) })}</button>`)
        : nothing}
      ${ties.length ? html`<div class="card"><p>${t("Diese Räume heißen wie Bereiche in Home Assistant: {rooms}. Verbunden zeigt der 3D-Blick ihre Temperatur, Licht und offene Fenster.", { rooms: ties.map(([room]) => room.name).join(", ") })}</p>
        <button class="secondary wide" @click=${() => {
          const of = new Map(ties.map(([room, area]) => [room.id, area.area_id]));
          this._keep({ ...plan, rooms: plan.rooms.map((room) => (of.has(room.id) ? { ...room, area: of.get(room.id) } : room)) });
        }}>${t("Räume verbinden")}</button></div>` : nothing}
      ${this._inAttic ? this._renderUnderRoof() : nothing}
      ${basement ? this._number(t("Höhe bis zum Erdgeschoss"), floorHeight(this.object, BASEMENT), dug("height", 1), { min: BASEMENT_M[0], max: BASEMENT_M[1] }) : nothing}
      ${basement ? html`<p>${t("Von Fußboden zu Fußboden: Raumhöhe und Decke zusammen.")}</p>` : nothing}
      <div class="pair">${basement
        ? this._number(t("Außenwand"), (basement.outer_wall ?? this.object.outer_wall ?? OUTER_WALL) * 100, dug("outer_wall", 100), { unit: "cm", min: OUTER_CM[0], max: OUTER_CM[1] })
        : thick(t("Außenwand"), "outer_wall", this.object.outer_wall ?? OUTER_WALL, OUTER_CM)}${thick(t("Innenwand"), "inner_wall", this._inner, INNER_CM)}</div>
      ${basement ? nothing : html`<div class="field"><span>${t("Außenwände einzeln (cm)")}</span><div class="chips">${outerFacades(this.object, this.floor).map((facade) => html`<button
        @click=${() => { this._tool = "pick"; this._choose({ type: "facade", ...facade }); }}>${this._facadeName(facade)} · ${centimetres(this._facadeThick(facade))}</button>`)}</div></div>`}
      ${first ? nothing : picture}
      ${planned ? html`<button class="secondary wide danger" @click=${() => {
        this._tool = "wall";
        // The stairs were not asked about
        this._edit((object) => { object.plans = object.plans.flatMap((entry) => (entry.floor !== this.floor ? [entry] : entry.stairs?.length ? [{ floor: entry.floor, rooms: [], doors: [], stairs: entry.stairs }] : [])); });
        this._take(null);
      }}>${icon("trash", 16)}${t("Räume dieser Etage löschen")}</button>` : nothing}
      ${basement ? html`<button class="secondary wide danger" @click=${() => {
        this._edit(fillBasement);
        this._emit("floor", { floor: 0 });
      }}>${icon("trash", 16)}${t("Keller entfernen")}</button>` : nothing}
      ${this._inAttic ? html`<button class="secondary wide danger" @click=${() => {
        this._edit(clearAttic);
        this._emit("floor", { floor: storeys(this.object).length - 1 });
      }}>${icon("trash", 16)}${t("Dachgeschoss entfernen")}</button>` : nothing}`;
  }

  /** What makes an attic high: the walls its roof stands on, and a level ceiling. */
  _renderUnderRoof() {
    const { knee = 0, ceiling = null } = this.object.attic;
    const set = (key) => (next) => this._edit((object) => { object.attic[key] = next === null ? null : Math.round(next * 1000) / 1000; });
    return html`<p>${t("Fläche als Wohnfläche: bis 1 m Höhe zählt nichts, bis 2 m die Hälfte. Die Linien zeigen, wo es 1 m und 2 m hoch ist.")}</p>
      ${this._number(t("Kniestock"), knee, set("knee"), { min: 0, max: KNEE_MOST })}
      <p>${t("So hoch steht die Außenwand über dem Boden, bevor die Schräge beginnt. Ist beim Haus keine Wandhöhe eingetragen, wird es damit höher.")}</p>
      <label class="check"><input type="checkbox" .checked=${ceiling !== null} @change=${(event) => set("ceiling")(event.target.checked ? CEILING_USUAL : null)} /> ${t("Oben eine waagerechte Decke")}</label>
      ${ceiling === null ? nothing : this._number(t("Raumhöhe bis zur Decke"), ceiling, set("ceiling"), { min: CEILING_M[0], max: CEILING_M[1] })}`;
  }

  _use(tool) {
    this._tool = tool;
    this._ghost = null;
    this._take(null);
  }

  render() {
    if (!this.object) return nothing;
    const chosen = this._chosen;
    const tool = (key, symbol, label) => html`<button aria-pressed=${this._tool === key} @click=${() => this._use(key)}>${icon(symbol, 22)}<span>${label}</span></button>`;
    const hint = this._hint();
    const trouble = this._note ?? this._crowded() ?? this.errors?.[0];
    return html`
      <header>
        <span class="title">${this.object.name || t("Gebäude")}</span>
        <div class="tabs" role="tablist" aria-label=${t("Etage")}>${this.object.basement ? nothing : html`<button title=${t("Keller anlegen")} aria-label=${t("Keller anlegen")} @click=${() => {
          this._edit(digBasement);
          this._emit("floor", { floor: BASEMENT });
        }}>+ ${floorShort(BASEMENT, this.object)}</button>`}${floorsOf(this.object).map((floor) => html`<button role="tab" aria-selected=${floor === this.floor} @click=${() => this._emit("floor", { floor })}>${floorName(floor, this.object)}</button>`)}${this.object.attic || (this.object.roof?.shape ?? "gable") === "flat" ? nothing : html`<button title=${t("Dachgeschoss anlegen")} aria-label=${t("Dachgeschoss anlegen")} @click=${() => {
          this._edit(fitAttic);
          this._emit("floor", { floor: storeys(this.object).length });
        }}>+ ${t("DG")}</button>`}</div>
        <span class="grow"></span>
        <button class="secondary square" ?disabled=${!this.steps?.undo} title=${t("Rückgängig (Strg+Z)")} aria-label=${t("Rückgängig (Strg+Z)")} @click=${() => this._emit("undo")}>${icon("undo", 18)}</button>
        <button class="secondary square" ?disabled=${!this.steps?.redo} title=${t("Wiederholen (Strg+Y)")} aria-label=${t("Wiederholen (Strg+Y)")} @click=${() => this._emit("redo")}>${icon("redo", 18)}</button>
        ${this.unsaved ? html`<button class="secondary square" ?disabled=${this.blocked} title=${t("Speichern")} aria-label=${t("Speichern")} @click=${() => this._emit("save")}>${icon("save", 18)}</button>` : nothing}
        ${isPlanned(this.object, this.floor) ? html`<button class="secondary done" title=${t("Etage räumlich ansehen")} aria-label=${t("Etage räumlich ansehen")} @click=${() => this._emit("inside", { floor: this.floor })}>${icon("cube", 18)}<span>3D</span></button>` : nothing}
        <button class="primary done" aria-label=${t("Zurück zum Haus")} @click=${() => this._emit("close")}>${icon("check", 18)}<span>${t("Zurück zum Haus")}</span></button>
      </header>
      <div class="board ${this._traced ? "paper" : ""}">
        ${this._size ? html`${this._renderPicture()}${this._renderDrawing()}` : nothing}
        ${hint ? html`<div class="hint" role="status">${hint}</div>` : nothing}
        <div class="tools" role="toolbar" aria-label=${t("Werkzeuge")}>
          ${tool("pick", "pointer", t("Auswählen"))}${tool("wall", "wallTool", t("Wand"))}${tool("door", "doorTool", t("Tür"))}${tool("window", "window", t("Fenster"))}${this._inAttic ? nothing : tool("stairs", "stairs", t("Treppe"))}</div>
        <div class="zoom">${this._pictures.shown?.fit ? html`<button class="sheet" aria-pressed=${!this._pictures.hidden} title=${t("Bauplan aus- und einblenden")} aria-label=${t("Bauplan aus- und einblenden")}
            @click=${() => this._pictures.look(!this._pictures.hidden)}>${icon("picture", 20)}</button>` : nothing}
          <button title=${t("Vergrößern")} aria-label=${t("Vergrößern")} @click=${() => this._zoom(1.3)}>${icon("zoomIn", 18)}</button>
          <button title=${t("Verkleinern")} aria-label=${t("Verkleinern")} @click=${() => this._zoom(1 / 1.3)}>${icon("zoomOut", 18)}</button>
          <button title=${t("Alles zeigen")} aria-label=${t("Alles zeigen")} @click=${() => { this._view = null; }}>${icon("fit", 18)}</button></div>
      </div>
      <aside>
        ${trouble ? html`<div class="alert warn" role="alert">${trouble}</div>` : nothing}
        ${keyed(this._choice, chosen?.type === "room" ? this._renderRoom(this._plan.rooms.findIndex((room) => room.id === chosen.id))
          : chosen?.type === "wall" ? this._renderWall()
          : chosen?.type === "facade" ? this._renderFacade()
          : chosen?.type === "door" ? this._renderDoor()
          : chosen?.type === "window" ? this._renderWindow()
          : chosen?.type === "stairs" ? this._renderStairs()
          : chosen?.type === "opening" ? this._renderOpeningFor()
          : this._renderFloor())}</aside>
      ${this._renderPicturing()}
      ${this._dropping ? html`<div class="drop">${t("Bauplan hier ablegen")}</div>` : nothing}`;
  }
}

customElements.define("sf-floor-plan", SunflowFloorPlan);
