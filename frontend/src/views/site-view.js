import { LitElement, html, svg, css, nothing, unsafeCSS } from "../../vendor/lit-all.min.js";
import "../components/site-scene.js";
import { KINDS, OPTIONS, errorText, wingSurfaces } from "../components/site-inspector.js";
import "../components/window-light.js";
import "../components/room-light.js";
import "../components/floor-plan.js";
import "../components/plan-view.js";
import { firstPlanned, isPlanned, moveAttic, refitPlans, roomsIn } from "../lib/site/rooms.js";
import { floorsOf, hasFloor, storeys } from "../lib/site/openings.js";
import { floorShort } from "../components/facade-editor.js";
import { uiSheet } from "../lib/ui.js";
import { api } from "../lib/api.js";
import { showModal } from "../lib/modal.js";
import { poll } from "../lib/poll.js";
import { footprint, groundAt, plotCorners } from "../lib/site/build.js";
import { icon } from "../lib/site/icons.js";
import { PALETTE, shadeColor } from "../lib/site/palette.js";
import { duplicate, newObject, proposeSite, sceneId } from "../lib/site/propose.js";
import { AZIMUTH_STEP, ELEVATION_STEP, arrayLight, selfUse, sunCell } from "../lib/site/shading.js";
import { partList } from "../lib/site/parts.js";
import { roomEntities } from "../lib/site/room-states.js";
import { sunPosition, sunTimes } from "../lib/site/sun.js";
import { locale, t } from "../lib/i18n.js";

const REFRESH_MS = 10 * 1000;
const number = (value, digits = 0) => value.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
const CHECK_DELAY_MS = 250;
// A check that did not get through is tried again after this
const CHECK_AGAIN_MS = 5 * 1000;
const SNAP = 0.25;
const SCENES_MAX = 12;
// How many states of rooms are remembered with the size they were drawn at, more than can be taken back
const ORIGINS_MAX = 200;
// The property shown last, so a reload stays on it
const REMEMBER = "sunflow.site";
// Whether the lines from the labels to their objects are shown, per browser
const LEADERS = "sunflow.site.leaders";
// What a further kWh of battery must save a year to be worth it: about 400 € per kWh over 15 years
const BATTERY_WORTH = 25;
// While editing: the labels shown, the palette and the settings hidden (each browser remembers)
const EDIT_LABELS = "sunflow.site.edit-labels";
const HIDE_PALETTE = "sunflow.site.hide-palette";
const TALL_WALLS = "sunflow.site.tall-walls";
const PLAN_DETAILS = "sunflow.site.plan-details";
const HIDE_TREES = "sunflow.site.hide-trees";
const HIDE_INSPECTOR = "sunflow.site.hide-inspector";
// Where the settings stand below the scene instead of beside it
const STACKED = "(max-width: 900px)";

/**
 * The properties as 3D scenes in full size, each on its tab, with their editor: objects are picked
 * from a palette of symbols and placed by a click, moved, sized and turned in the scene; the
 * inspector at the side holds the settings of what is selected (from the schema). Every change is
 * checked by the backend, which fills defaults and tells what is wrong where.
 */
/** Appended to a string's key among those left out: only its planned modules are left out. */
const PLANNED_PART = "#planned";
/** The same for its present modules. */
const PRESENT_PART = "#present";

/** How many arrays get a colour of their own in the yield per kWp; the palette has six. */
const MONTH_COLOURS = 6;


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
    _awnings: { state: true },
    // The windows coloured by their light while that is looked at
    _windowTint: { state: true },
    // The floor plan open over the scene: {id, floor}
    _plan: { state: true },
    // The floor of a building looked into: {id, floor}
    _inside: { state: true },
    _snowPlanes: { state: true },
    _editing: { state: true },
    // The page alone on the screen, or where a browser does not allow that, in all of the window
    _full: { state: true },
    // "Done" was chosen with changes not saved: the dialog asks what becomes of them
    _asking: { state: true },
    _selected: { state: true },
    _errors: { state: true },
    _hints: { state: true },
    _error: { state: true },
    _unchecked: { state: true },
    _lost: { state: true },
    _busy: { state: true },
    _preview: { state: true },
    _day: { state: true },
    _sun: { state: true },
    _playing: { state: true },
    _placing: { state: true },
    _variants: { state: true },
    _plotEdit: { state: true },
    _terrainEdit: { state: true },
    _grid: { state: true },
    _top: { state: true },
    _tallWalls: { state: true },
    // Inside: the floor plan as a drawing in place of the scene
    _flat: { state: true },
    // In it: also the measures of rooms, windows and doors, and what clicks measure (length, area, nothing)
    _details: { state: true },
    _flatTool: { state: true },
    _steps: { state: true },
    _help: { state: true },
    // Measuring: two clicks in the scene give a distance
    _measure: { state: true },
    _leaders: { state: true },
    _more: { state: true },
    _activeHeight: { state: true },
    // The plot border clicked in the scene, by its first corner: the settings show its field
    _activeBorder: { state: true },
    // Consumption and prices for the self-use estimate (null: not asked yet), and a battery size to try
    _usage: { state: true },
    _tryBattery: { state: true },
    // How many modules of the selected object's arrays found room on their surfaces
    _fit: { state: true },
    _editLabels: { state: true },
    _hidePalette: { state: true },
    _hideTrees: { state: true },
    _hideInspector: { state: true },
    // What is chosen of the selected object on its own: {id, part} (see lib/site/parts.js)
    _picked: { state: true },
    _entities: { state: true },
    _entityList: { state: true },
    _areas: { state: true },
    // Objects chosen besides the selected one (Ctrl or Cmd and a click)
    _also: { state: true },
    _terrainTool: { state: true },
    _drawing: { state: true },
    _shading: { state: true },
    _shadingKey: { state: true },
    _shade: { state: true },
    _learned: { state: true },
    _climate: { state: true },
    _pvgis: { state: true },
    _fetching: { state: true },
    _horizonNote: { state: true },
  };

  static styles = [
    uiSheet,
    css`
      :host { display: flex; flex-direction: column; gap: 10px; height: calc(100vh - 120px); min-height: 520px; }
      :host([full]) { position: fixed; inset: 0; box-sizing: border-box; width: 100%; height: 100dvh; max-width: none; max-height: none; min-height: 0; margin: 0;
        padding: 10px; border: 0; overflow: auto; background: var(--sf-bg); color: var(--sf-text); --menu-bottom: 10px; }
      :host([full]:not([editing])) { padding: 0; --menu-bottom: 0px; }
      .icon { flex-shrink: 0; }
      .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
      /* The settings beside the scene list all that is wrong; below the scene they are out of view */
      .alert.listed { display: none; }
      .bar h1 { margin: 0 6px 0 0; font-size: 22px; }
      .bar .grow { flex: 1; }
      .bar button { display: inline-flex; align-items: center; gap: 6px; min-height: 38px; padding: 0 14px; }
      .bar .square { width: 38px; padding: 0; justify-content: center; }
      dialog.leaving { padding: 0; border: 0; border-radius: 12px; width: min(440px, calc(100vw - 32px)); background: var(--sf-surface); color: var(--sf-text); box-shadow: 0 12px 40px rgb(0 0 0 / 0.25); }
      dialog.leaving::backdrop { background: rgb(0 0 0 / 0.4); }
      .leaving .box { display: flex; flex-direction: column; gap: 12px; padding: 18px 20px; }
      .leaving h2 { margin: 0; font-size: 18px; }
      .leaving p { margin: 0; }
      .leaving .choices { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
      .leaving .choices button { min-height: 44px; padding: 0 16px; }
      .tabs { display: flex; gap: 4px; padding: 3px; border-radius: 10px; background: var(--sf-subtle); max-width: 100%; overflow-x: auto; }
      .tabs button { border: 0; border-radius: 8px; background: none; color: var(--sf-muted); min-height: 32px; padding: 0 12px; cursor: pointer;
        font-weight: 500; white-space: nowrap; }
      .tabs button[aria-selected="true"] { background: var(--sf-surface); color: var(--sf-primary-text); box-shadow: var(--sf-shadow-sm); font-weight: 600; }
      .tabs .add { padding: 0 8px; color: var(--sf-primary); }
      .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--sf-primary); display: inline-block; }
      .stage { flex: 1; display: flex; gap: 10px; min-height: 0; position: relative; }
      .canvas { flex: 1; min-width: 0; position: relative; display: flex; container-type: inline-size; }
      sf-site-scene { flex: 1; min-width: 0; }
      sf-floor-plan { position: absolute; inset: 0; z-index: 4; }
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
      .viewbar { position: absolute; left: 50%; bottom: 12px; transform: translateX(-50%); display: flex; flex-wrap: wrap; justify-content: center; gap: 2px;
        width: max-content; max-width: calc(100% - 16px); padding: 4px; border-radius: 12px;
        background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-md); }
      .viewbar button { width: 36px; height: 36px; padding: 0; border: 0; border-radius: 8px; background: none; color: var(--sf-text); display: grid;
        place-items: center; cursor: pointer; }
      .viewbar button:hover { background: var(--sf-subtle); }
      .viewbar button[aria-pressed="true"] { background: var(--sf-primary-bg); color: var(--sf-primary-text); }
      .float { position: absolute; top: 12px; right: 12px; display: flex; gap: 6px; z-index: 2; }
      .float button { display: inline-flex; align-items: center; gap: 6px; min-height: 36px; padding: 0 12px; border-radius: 10px; box-shadow: var(--sf-shadow-md); }
      .float button.square { padding: 0 8px; }
      .viewbar .sep { width: 1px; margin: 6px 4px; background: var(--sf-border); }
      .viewbar .more, .viewbar .narrow-only { display: none; }
      /* Between the palette and the settings of a usual screen, and on a phone, the tools still fit in one row */
      @container (max-width: 760px) { .viewbar button { width: 33px; } }
      @container (max-width: 480px) {
        /* On a narrow scene the extra tools open above the bar as a second row */
        .viewbar .more { display: grid; order: 1; }
        .viewbar .narrow-only { display: grid; }
        /* On a narrow scene the labels stand in a row at its top: the edit button goes into the bar below */
        .float { display: none; }
        .viewbar .extra { display: none; order: -1; }
        .viewbar.more-open .extra { display: grid; }
        .viewbar.more-open::before { content: ""; order: 0; flex-basis: 100%; height: 0; }
      }
      .hint { position: absolute; left: 50%; top: 12px; transform: translateX(-50%); display: flex; align-items: center; gap: 8px; padding: 7px 14px;
        border-radius: 999px; background: rgba(15, 22, 38, 0.9); color: #ffffff; font-size: 13px; box-shadow: var(--sf-shadow-md); white-space: nowrap;
        max-width: calc(100% - 24px); overflow: hidden; text-overflow: ellipsis; }
      .hint button { border: 0; background: rgba(255, 255, 255, 0.16); color: inherit; border-radius: 999px; padding: 2px 10px; cursor: pointer; }
      .hint .name { overflow: hidden; text-overflow: ellipsis; }
      .hint .stacked { display: none; }
      .hint .tools { display: inline-flex; gap: 2px; padding: 2px; border-radius: 999px; background: rgba(255, 255, 255, 0.1); }
      .hint .tools button { background: none; }
      .hint .tools button[aria-pressed="true"] { background: #ffffff; color: #14202e; }
      .variants { position: absolute; left: 10px; top: 10px; z-index: 2; width: min(300px, calc(100% - 20px)); padding: 8px; border-radius: 12px;
        background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-lg); display: flex; flex-direction: column; gap: 2px; }
      .help { position: absolute; left: 50%; bottom: 62px; transform: translateX(-50%); width: min(460px, calc(100% - 24px)); padding: 12px 14px;
        border-radius: 12px; background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-lg); font-size: 13px; }
      .shade { box-sizing: border-box; position: absolute; right: 10px; top: 10px; z-index: 2; width: min(400px, calc(100% - 20px)); max-height: calc(100% - 80px); overflow-y: auto;
        padding: 12px 14px; border-radius: 12px; background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-lg);
        font-size: 13px; display: flex; flex-direction: column; gap: 8px; }
      .shade .losses { margin: 6px 0; padding-left: 18px; font-size: 12px; }
      .shade h4 { margin: 6px 0 0; font-size: 13px; }
      .shade table.selfuse td:not(:first-child), .shade table.selfuse th { text-align: right; white-space: nowrap; }
      .shade .selfuse-inputs { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 12px; }
      .shade .selfuse-inputs input { width: 80px; }
      .shade .months { margin: 8px 0; }
      .shade .months .picks { display: flex; flex-wrap: wrap; gap: 4px; margin: 4px 0; }
      .shade .months .picks button { padding: 3px 9px; border-radius: 999px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); font-size: 11px; cursor: pointer; }
      .shade .months .picks button[aria-pressed="true"] { background: var(--sf-primary-bg); border-color: var(--sf-primary); color: var(--sf-primary-text); }
      .shade .months figcaption { font-size: 12px; color: var(--sf-muted); margin-bottom: 2px; }
      .shade .months svg { width: 100%; height: auto; display: block; }
      .shade .months .plot { position: relative; padding-top: 24px; }
      .shade .months .tip { position: absolute; top: 0; padding: 3px 8px; border-radius: 6px; background: var(--sf-text); color: var(--sf-surface); font-size: 11px; white-space: nowrap; pointer-events: none; }
      .shade .months .hit { fill: transparent; }
      .shade .months figcaption { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
      .shade .months .switch { display: inline-flex; border: 1px solid var(--sf-border); border-radius: 999px; overflow: hidden; flex: none; }
      .shade .months .switch button { padding: 2px 8px; border: 0; background: var(--sf-surface); color: var(--sf-text); font-size: 11px; cursor: pointer; }
      .shade .months .switch button[aria-pressed="true"] { background: var(--sf-primary-bg); color: var(--sf-primary-text); }
      .shade .months .swatch { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 4px; vertical-align: middle; }
      .shade .months polyline.line { fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
      .shade .months circle.dot { stroke: var(--sf-surface); stroke-width: 2; }
      .shade .months .readout { margin: 4px 0 0; padding: 0; list-style: none; font-size: 11px; color: var(--sf-muted); }
      .shade .months ul.readout li { display: flex; align-items: center; color: var(--sf-text); }
      .shade .months ul.readout li span { margin-left: auto; font-variant-numeric: tabular-nums; }
      .shade .months g.now .hit { fill: var(--sf-text); fill-opacity: 0.07; }
      .shade .months .axis { stroke: var(--sf-border); stroke-width: 1; }
      .shade .months rect.present, .shade .months i.present { fill: #e0a100; background: #e0a100; }
      .shade .months rect.planned, .shade .months i.planned { fill: #9fb4d8; background: #9fb4d8; }
      .shade .months text { font-size: 9px; fill: var(--sf-muted); text-anchor: middle; }
      .shade .months .legend { display: flex; gap: 6px; align-items: center; font-size: 11px; color: var(--sf-muted); }
      .shade .months .legend i { width: 10px; height: 10px; border-radius: 2px; display: inline-block; margin-left: 6px; }
      .shade > * { flex-shrink: 0; }
      .shade .note { color: var(--sf-muted); font-size: 11px; }
      .shade .caveat { padding: 6px 9px; border-left: 3px solid var(--sf-warn-text); background: var(--sf-warn-bg); border-radius: 4px; color: var(--sf-warn-text); }
      .shade .link.under { color: var(--sf-primary-text); text-decoration: underline; }
      .shade svg.map rect.now { fill: none; stroke: var(--sf-text); stroke-width: 2; }
      .sunpanel { position: absolute; left: 50%; bottom: 62px; transform: translateX(-50%); z-index: 2; width: min(520px, calc(100% - 24px)); padding: 12px 14px;
        border-radius: 12px; background: var(--sf-surface); border: 1px solid var(--sf-border); box-shadow: var(--sf-shadow-lg); font-size: 13px;
        display: flex; flex-direction: column; gap: 10px; }
      .sunpanel h3 { margin: 0; font-size: 14px; display: flex; align-items: center; }
      .sunpanel h3 span { flex: 1; }
      .sunpanel .x { border: 0; background: none; color: var(--sf-muted); cursor: pointer; padding: 2px; display: grid; }
      .sunpanel .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: end; }
      .sunpanel .field { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--sf-muted); }
      .sunpanel input[type="range"] { width: 100%; margin: 0; }
      .sunpanel input[type="date"] { min-height: 32px; padding: 2px 8px; border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); font: inherit; }
      .sunpanel .chips { display: flex; flex-wrap: wrap; gap: 6px; }
      .sunpanel .chip { padding: 5px 10px; border-radius: 999px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); font-size: 12px; cursor: pointer; }
      .sunpanel .chip[aria-pressed="true"] { background: var(--sf-primary-bg); border-color: var(--sf-primary); color: var(--sf-primary-text); }
      .sunpanel .secondary { display: inline-flex; align-items: center; gap: 6px; min-height: 34px; padding: 0 12px; font-size: 12px; }
      .sunpanel p { margin: 0; font-size: 12px; color: var(--sf-muted); }
      .shade h3 { margin: 0; font-size: 14px; display: flex; align-items: center; }
      .shade h3 span { flex: 1; }
      .shade h4 { margin: 6px 0 0; font-size: 13px; }
      .shade h5 { margin: 4px 0 0; font-size: 12px; font-weight: 600; color: var(--sf-muted); }
      .shade p { margin: 0; font-size: 12px; color: var(--sf-muted); }
      .shade .x { border: 0; background: none; color: var(--sf-muted); cursor: pointer; padding: 2px; display: grid; }
      .shade .wide { display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 36px; }
      .shade progress { width: 100%; height: 10px; accent-color: var(--sf-primary); }
      .shade .check { display: flex; gap: 8px; align-items: center; cursor: pointer; }
      .shade table { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
      .shade th { text-align: left; font-weight: 600; color: var(--sf-muted); padding: 3px 4px; border-bottom: 1px solid var(--sf-border); }
      .shade td { padding: 4px; border-bottom: 1px solid var(--sf-border); vertical-align: top; }
      .shade td:not(:first-child) .note { white-space: nowrap; }
      @media (max-width: 480px) { .shade th, .shade td { padding-left: 2px; padding-right: 2px; } .shade th { font-size: 11px; } }
      .shade th:not(:first-child), .shade td:not(:first-child) { text-align: right; }
      .shade td:not(:first-child) { white-space: nowrap; }
      .shade tr.chosen td { background: var(--sf-primary-bg); }
      .shade tr.left-out td { opacity: 0.5; }
      .shade tfoot td { font-weight: 600; border-bottom: 0; }
      .shade tbody tr { cursor: pointer; }
      .shade .link { border: 0; background: none; padding: 0; color: var(--sf-text); font: inherit; text-align: left; cursor: pointer; }
      .shade .legend { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; font-size: 11px; color: var(--sf-muted); }
      .shade .legend i { width: 14px; height: 14px; border-radius: 3px; display: inline-block; box-shadow: inset 0 0 0 1px var(--sf-border); }
      .shade .legend i.behind { margin-left: 8px; background: repeating-linear-gradient(45deg, var(--sf-neutral-bg) 0 2px, var(--sf-border-strong) 2px 3.5px); }
      .shade .seg { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 4px; padding: 3px; border-radius: 10px; background: var(--sf-subtle); }
      .shade .seg button { padding: 6px 4px; border: 0; border-radius: 8px; background: none; color: var(--sf-muted); font-size: 12px; cursor: pointer; }
      .shade .seg button[aria-pressed="true"] { background: var(--sf-surface); color: var(--sf-primary-text); box-shadow: var(--sf-shadow-sm); font-weight: 600; }
      .shade svg.map { max-width: 100%; height: auto; }
      .shade svg.map text { font-size: 9px; fill: var(--sf-muted); }
      .help ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
      .variants h3 { margin: 2px 6px 4px; font-size: 13px; display: flex; align-items: center; }
      .variants h3 span { flex: 1; }
      .variants button.row { display: flex; align-items: center; gap: 10px; padding: 8px; border: 0; border-radius: 8px; background: none; color: var(--sf-text);
        font: inherit; text-align: left; cursor: pointer; }
      .variants button.row:hover { background: var(--sf-subtle); }
      .variants .row .icon { color: #c2570c; }
      .variants .x { border: 0; background: none; color: var(--sf-muted); cursor: pointer; padding: 2px; display: grid; }
      @media (max-width: 600px) {
        /* One row on phones: the buttons shrink to their symbols, the tabs scroll */
        .bar { flex-wrap: nowrap; gap: 6px; }
        .bar h1 { font-size: 18px; white-space: nowrap; }
        .bar.editing h1 { display: none; }
        .bar .tabs { min-width: 0; flex: 0 1 auto; }
        .bar .grow { flex: 1 0 0; }
        .bar > button { flex-shrink: 0; width: 38px; padding: 0; justify-content: center; }
        .bar .label { display: none; }
        .bar > button.full { display: none; }
        /* Leaving the editor keeps its word, so it is found */
        .bar > button.keep { width: auto; padding: 0 10px; }
        .bar > button.keep .label { display: inline; }
      }
      @media ${unsafeCSS(STACKED)} {
        .hint .stacked { display: block; }
        :host(:not([full])) { height: auto; }
        .alert.listed { display: block; }
        .stage { flex-direction: column; }
        .canvas { height: 62vh; flex: none; }
        /* Viewing on a small screen: the scene fills the screen below where it begins, above the menu at the bottom */
        .stage.viewing .canvas { height: calc(100dvh - var(--scene-top, 0px) - var(--menu-bottom, 12px)); min-height: 320px; }
      }
      @media (max-width: 700px) {
        /* The menu is a bar at the bottom there */
        :host(:not([full])) { --menu-bottom: calc(72px + env(safe-area-inset-bottom)); }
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
    this._snowPlanes = null;
    this._editing = false;
    this._full = false;
    this._asking = false;
    this._selected = null;
    this._also = [];
    this._errors = [];
    this._hints = [];
    this._error = null;
    this._busy = false;
    // The scene shows now, or another time of day (minutes) on another day ("YYYY-MM-DD")
    this._preview = null;
    this._day = null;
    this._sun = false;
    this._playing = false;
    this._placing = null;
    this._variants = null;
    this._plotEdit = false;
    this._terrainEdit = false;
    this._usage = null;
    this._tryBattery = null;
    this._openAsked = (event) => this._open(event.detail.id);
    this._resized = () => this.requestUpdate();
    // Left by the browser's own way (Esc, F11)
    this._fullChanged = () => { if (!this.matches(":fullscreen")) this._full = false; };
    this._entities = {};
    this._entityList = null;
    this._areas = [];
    this._terrainTool = "point";
    this._drawing = null;
    this._grid = true;
    this._top = false;
    // Steps that can be taken back and done again, counted for the buttons
    this._steps = { undo: 0, redo: 0 };
    this._help = false;
    this._leaders = this._stored(LEADERS) !== "off";
    this._editLabels = this._stored(EDIT_LABELS) === "on";
    this._hidePalette = this._stored(HIDE_PALETTE) === "on";
    this._flat = false;
    this._details = this._stored(PLAN_DETAILS) === "on";
    this._flatTool = null;
    this._tallWalls = this._stored(TALL_WALLS) === "on";
    this._hideTrees = this._stored(HIDE_TREES) === "on";
    this._hideInspector = this._stored(HIDE_INSPECTOR) === "on";
    // The modules' shading as last computed, the key of the scene as it is now, and what its panel shows
    this._shading = null;
    this._shadingKey = null;
    this._shade = { open: false, busy: false, progress: 0, of: "modules", tint: false, mode: "year", array: 0, leaves: true, off: [], month: null, per_kwp: false, hidden: [] };
    // What the rooms' light has worked out and what is open in it, kept while its panel is closed
    this._roomLight = {};
    this._learned = null;
    // Climate data of the place from PVGIS, and whether the user allowed asking for it
    this._climate = null;
    this._pvgis = false;
    this._fetching = false;
    this._sliding = false;
    this._history = [];
    this._future = [];
    // Why the last change is not checked yet, and the rooms a building's new size has no place for
    this._unchecked = null;
    this._lost = [];
    // Buildings as their rooms were last drawn, by id and what became of those rooms at another size
    this._origins = new Map();
    this._keys = (event) => this._onKey(event);
    this._online = () => { if (this._unchecked) this._checkNow(); };
  }

  connectedCallback() {
    super.connectedCallback();
    this._load(this._remembered());
    this._stopPolling = poll(() => this._refresh(), REFRESH_MS);
    window.addEventListener("keydown", this._keys);
    window.addEventListener("sf-site-open", this._openAsked);
    window.addEventListener("resize", this._resized);
    this.addEventListener("fullscreenchange", this._fullChanged);
    window.addEventListener("online", this._online);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._stopPolling?.();
    clearInterval(this._playTimer);
    clearTimeout(this._checkTimer);
    window.removeEventListener("keydown", this._keys);
    window.removeEventListener("sf-site-open", this._openAsked);
    window.removeEventListener("resize", this._resized);
    this.removeEventListener("fullscreenchange", this._fullChanged);
    this._full = false;
    this.popover = null;
    window.removeEventListener("online", this._online);
    // The menu's choice of properties belongs to this page
    window.dispatchEvent(new CustomEvent("sf-site-scenes", { detail: { scenes: [], current: null } }));
  }

  updated(changed) {
    this.toggleAttribute("editing", this._editing);
    this.toggleAttribute("full", this._full);
    if (changed.has("_asking") && this._asking) showModal(this.renderRoot.querySelector("dialog.leaving"));
    // A newly bound entity shows its state at once, not only at the next poll
    if (this._site && this._boundEntities().join(",") !== this._entityIds) this._refreshEntities();
    // Home Assistant's areas: once for rooms connected to them, and anew whenever a floor plan is opened
    const tied = (this._site?.objects ?? []).some((object) => object.plans?.some((plan) => plan.rooms.some((room) => room.area)));
    const opened = this._plan && changed.has("_plan") && !changed.get("_plan");
    if (opened || (tied && !this._areasAsked)) this._loadAreas();
    // How far down the scene begins, so on a small screen it fills the rest
    const stage = this.renderRoot.querySelector(".stage");
    if (stage) {
      const top = `${Math.round(stage.getBoundingClientRect().top + window.scrollY)}px`;
      if (this.style.getPropertyValue("--scene-top") !== top) this.style.setProperty("--scene-top", top);
    }
    // The menu offers the properties to switch between (the tab "Grundstück")
    const scenes = this._scenes.map((scene) => ({ id: scene.id, name: scene.id === this._site?.id ? this._site?.name ?? scene.name : scene.name }));
    const told = JSON.stringify({ scenes, current: this._site?.id ?? null });
    if (told !== this._told) {
      this._told = told;
      window.dispatchEvent(new CustomEvent("sf-site-scenes", { detail: JSON.parse(told) }));
    }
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

  /** The view as it is now becomes the scene's own: it opens with it and "show all" returns to it. */
  _keepView() {
    const view = this._scene?.currentView();
    if (!view) return;
    // A change like any other: kept with "Speichern"
    this._change((site) => { site.view = view; });
  }

  /** Trees out of the way while editing, or back; one that is chosen is let go with them. */
  _toggleTrees() {
    this._flip("_hideTrees", HIDE_TREES);
    const tree = (id) => this._site.objects.find((object) => object.id === id)?.kind === "tree";
    if (!this._hideTrees) return;
    this._also = this._also.filter((id) => !tree(id));
    if (tree(this._selected)) this._selected = this._also.shift() ?? null;
  }

  /** The page alone on the screen, or back. Where the browser or the frame around Sunflow does not allow it (iPhones), it fills the window. */
  async _toggleFull() {
    if (this._full) {
      this._leaveFull();
      return;
    }
    this._full = true;
    await this.updateComplete;
    try {
      await this.requestFullscreen();
      // Esc also lets go of what is chosen: where the browser allows it, a short press goes to the editor
      await navigator.keyboard?.lock?.(["Escape"]);
    } catch {
      if (!this._full || this.matches(":fullscreen")) return;
      // Above everything else of the page, whatever it stands in
      this.popover = "manual";
      this.showPopover?.();
    }
  }

  _leaveFull() {
    this._full = false;
    this.popover = null;
    if (this.matches(":fullscreen")) document.exitFullscreen();
  }

  /** Turn a remembered switch of the editor over. */
  _flip(name, key) {
    this[name] = !this[name];
    this._store(key, this[name] ? "on" : "off");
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
      this._shading = scene.shading ?? null;
      this._shadingKey = scene.shading_key ?? null;
      this._climate = scene.climate ?? null;
      this._pvgis = Boolean(scene.pvgis);
      // The house looked into, the plan open and what is wrong belong to the property before; this one opens with its own view
      this._inside = null;
      this._plan = null;
      this._top = false;
      this._errors = [];
      this._hints = scene.hints ?? [];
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
    this._asking = false;
    this._lost = [];
    this._origins.clear();
  }

  async _refresh() {
    try {
      this._live = await api.live();
    } catch {
      // The scene keeps the last values; the next poll tries again
    }
    await this._refreshEntities();
    await this._refreshAwnings();
  }

  /** What Sunflow decided last for the awnings it moves or watches; only with one under control. */
  async _refreshAwnings() {
    if (!(this._site?.objects ?? []).some((object) => object.kind === "awning" && (object.control?.mode ?? "off") !== "off")) {
      this._awnings = [];
      return;
    }
    try {
      this._awnings = await api.siteAwnings();
    } catch {
      // Shown again with the next poll
    }
  }

  /** The Home Assistant entities bound to objects of the scene and to rooms, in order. */
  _boundEntities() {
    return [...new Set([...(this._site?.objects ?? []).map((object) => object.entity).filter(Boolean), ...roomEntities(this._site, this._areas)])].sort();
  }

  /** The areas the rooms can be connected to. */
  async _loadAreas() {
    this._areasAsked = true;
    try {
      this._areas = await api.sceneAreas();
    } catch {
      // Rooms keep what they are connected to; asked again with the next poll
      this._areasAsked = false;
    }
  }

  /** Their states. */
  async _refreshEntities() {
    const ids = this._boundEntities();
    this._entityIds = ids.join(",");
    if (!ids.length) {
      // The same empty states: a new object would tell the scene something changed
      if (Object.keys(this._entities).length) this._entities = {};
      return;
    }
    try {
      const states = Object.fromEntries((await api.sceneEntities(ids)).map((state) => [state.entity_id, state]));
      if (JSON.stringify(states) !== JSON.stringify(this._entities)) this._entities = states;
    } catch {
      // The labels keep the last states
    }
  }

  /** All of Home Assistant's entities, to bind one to an object: loaded once, when the editor asks. */
  async _loadEntityList() {
    if (this._entityList) return;
    this._entityList = [];
    try {
      this._entityList = await api.sceneEntities();
    } catch {
      this._entityList = null;
    }
  }


  async _refreshSnow() {
    try {
      // The plan names the planes with snow on their modules: only their arrays turn white
      const names = (await api.plan())?.snow?.planes ?? [];
      this._snow = names.length > 0;
      this._snowPlanes = this._planes.filter((plane) => names.includes(plane.name)).map((plane) => plane.key);
    } catch {
      this._snow = false;
      this._snowPlanes = null;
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
    this._checkTimer = setTimeout(() => this._checkNow(), CHECK_DELAY_MS);
  }

  async _checkNow() {
    const sent = this._site;
    let result;
    try {
      result = await api.checkSiteScene(sent);
    } catch (err) {
      // Nothing is wrong with the scene for that: it is tried again, and saving checks anyway
      this._unchecked = err.message;
      clearTimeout(this._checkTimer);
      if (this.isConnected) this._checkTimer = setTimeout(() => this._checkNow(), CHECK_AGAIN_MS);
      return;
    }
    this._unchecked = null;
    // A height line being drawn has one point at first: no error yet
    const begun = (error) => this._drawing !== null && error.loc?.[0] === "terrain" && error.loc[1] === "lines" && error.loc[2] === this._drawing;
    this._errors = result.errors.filter((error) => !begun(error));
    // A newer change waits for its own check
    if (!result.errors.length && this._site === sent) {
      this._site = result.site;
      this._hints = result.hints ?? [];
      this._orientations = result.orientations;
      this._shadingKey = result.shading_key ?? this._shadingKey;
    }
  }

  _remembering() {
    this._history.push(structuredClone(this._site));
    if (this._history.length > 80) this._history.shift();
    this._future = [];
    this._steps = { undo: this._history.length, redo: 0 };
  }

  willUpdate(changed) {
    // Leaving the terrain or the editor ends a line being drawn
    if (this._drawing !== null && (!this._terrainEdit || !this._editing) && (changed.has("_terrainEdit") || changed.has("_editing"))) this._finishLine();
    // The floor looked into may be gone: its rooms taken back, or the house made lower
    if (this._inside && !this._insideNow()) this._leaveInside();
  }

  /** Change the site, remembering the state before for undo. */
  _change(mutate) {
    this._remembering();
    const site = structuredClone(this._site);
    mutate(site);
    this._refit(site);
    this._site = site;
    this._check();
  }

  /**
   * The rooms of buildings whose outside just changed follow it, always from where they were last drawn: so a size
   * corrected brings back what a mistyped one had no place for.
   */
  _refit(site) {
    const lost = [];
    for (const object of site.objects) {
      const before = this._site.objects.find((entry) => entry.id === object.id);
      if (before) moveAttic(before, object);
      if (!before || !(object.plans ?? []).length) continue;
      const now = roomsIn(before.plans);
      // Drawn in this very step, they fit already
      if (roomsIn(object.plans) !== now) continue;
      const drawn = this._origins.get(`${object.id} ${now}`);
      const from = drawn && (drawn.wings ?? []).length === (object.wings ?? []).length ? drawn : before;
      object.plans = refitPlans(from, { ...object, plans: from.plans });
      this._origins.set(`${object.id} ${roomsIn(object.plans)}`, from);
      // A wing taken away takes its rooms along
      if ((object.wings ?? []).length < (from.wings ?? []).length) continue;
      for (const { floor, rooms } of from.plans) {
        const there = new Set(object.plans.find((plan) => plan.floor === floor)?.rooms.map((room) => room.id));
        rooms.forEach((room, index) => { if (!there.has(room.id)) lost.push(room.name || t("Raum {number}", { number: index + 1 })); });
      }
    }
    this._lost = lost;
    // A slider leaves many behind
    for (const key of [...this._origins.keys()].slice(0, -ORIGINS_MAX)) this._origins.delete(key);
  }

  /** From the floor plan to a window's settings: back to the building, its facade with the window chosen. */
  async _shapeWindow(id, { wing, side, index }) {
    this._plan = null;
    this._selected = id;
    this._hideInspector = false;
    await this.updateComplete;
    this.renderRoot.querySelector("sf-site-inspector")?.showOpening(id, wing, side, index);
  }

  /** What is chosen of the selected object, while it is the only one chosen and the part is still there; else null. */
  get _part() {
    const { id, part } = this._picked ?? {};
    const object = id && id === this._selected && this._chosen().length === 1 ? this._site?.objects.find((entry) => entry.id === id) : null;
    return object && (part.near || partList(object, part)[part.index]) ? part : null;
  }

  /** A click on the selected object in the scene: the part met and its settings, or the object itself again. */
  async _showPart({ id, part }) {
    this._picked = part && { id, part };
    if (!part) return;
    // Below the scene the settings are one press away: jumping there would take the part out of sight
    await this._toPart(!matchMedia(STACKED).matches);
  }

  /** The settings of the chosen part, also scrolled to unless `scroll` is off. */
  async _toPart(scroll = true) {
    this._hideInspector = false;
    await this.updateComplete;
    this.renderRoot.querySelector("sf-site-inspector")?.showPart(this._picked.id, this._picked.part, scroll);
  }

  /** What a part is called: its name, else its kind. */
  _partName(part) {
    const own = partList(this._site.objects.find((object) => object.id === this._selected), part)[part.index] ?? {};
    const kinds = {
      opening: () => OPTIONS.type?.[own.type ?? "window"] ?? t("Fenster"), array: () => t("PV-Feld {number}", { number: part.index + 1 }),
      roof: () => OPTIONS.type?.[own.type ?? "dormer"] ?? t("Gaube"), wing: () => t("Anbau {number}", { number: part.index + 1 }),
    };
    return own.name || kinds[part.type]();
  }

  _removePart(part) {
    // A wall that loses its last window stays empty: the settings see to that
    if (part.type === "opening") {
      this.renderRoot.querySelector("sf-site-inspector")?.removeOpening(part);
      return;
    }
    this._picked = null;
    this._change((site) => partList(site.objects.find((object) => object.id === this._selected), part).splice(part.index, 1));
  }

  /** A slider changes the site while it moves: the state before is remembered once, the check runs at the end. */
  _slide(mutate) {
    if (!this._sliding) {
      this._remembering();
      this._sliding = true;
    }
    const site = structuredClone(this._site);
    mutate(site);
    this._refit(site);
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
    this._lost = [];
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
    // The keys belong to the question, not to the scene behind it
    if (this._asking) return;
    if (event.key === "Escape" && this._measure) {
      this._measure = false;
      return;
    }
    const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(event.composedPath()[0]?.tagName);
    if (event.key === "Escape" && !typing && this._insideNow() && this._flat && this._flatTool) {
      if (!this.renderRoot.querySelector("sf-plan-view")?.back()) this._flatTool = null;
      return;
    }
    if (event.key === "Escape" && !typing && this._insideNow()) {
      this._leaveInside();
      return;
    }
    if (event.key === "Escape" && !typing && !this._editing && this._full) {
      this._leaveFull();
      return;
    }
    if (!this._editing) return;
    const command = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    const back = command && ["z", "y"].includes(key);
    // The floor plan has keys of its own; only taking back is shared
    if (this.renderRoot.querySelector("sf-floor-plan") && !back) return;
    // The house looked into stays where it is
    if (this._insideNow() && !back) return;
    // The facades' windows have keys of their own, too: with none chosen there the house is not meant either
    if ((event.key.startsWith("Arrow") || ["Delete", "Backspace"].includes(event.key) || (command && key === "d")) && event.composedPath().some((element) => element.dataset?.keys === "own")) return;
    if (event.key === "Escape") {
      if (this._drawing !== null) {
        this._finishLine();
      } else if (this._placing || this._variants || this._terrainEdit || this._plotEdit) {
        this._placing = null;
        this._variants = null;
        this._terrainEdit = false;
        this._plotEdit = false;
      } else if (this._part) {
        this._picked = null;
      } else if (this._selected) {
        this._selected = null;
      } else if (this._full && !typing) {
        this._leaveFull();
      }
      return;
    }
    if (typing) return;
    // With a part chosen the keys are not the whole building's
    if (this._part && (event.key.startsWith("Arrow") || (command && key === "d"))) return;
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
    } else if ((event.key === "Delete" || event.key === "Backspace") && this._scene?.removeActivePoint()) {
      // A chosen point goes first, the object only when none is chosen
      event.preventDefault();
    } else if ((event.key === "Delete" || event.key === "Backspace") && this._part) {
      event.preventDefault();
      this._removePart(this._part);
    } else if ((event.key === "Delete" || event.key === "Backspace") && this._selected) {
      event.preventDefault();
      this._removeChosen();
    } else if (event.key.startsWith("Arrow") && this._selected) {
      // Nudge by the grid, a metre with Shift, in the direction the key points on the screen
      event.preventDefault();
      const step = event.shiftKey ? 1 : SNAP;
      const [ax, az] = this._scene?.arrowStep(event.key) ?? { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
      const [dx, dz] = [ax * step, az * step];
      const chosen = new Set(this._chosen());
      this._change((site) => {
        for (const object of site.objects.filter((entry) => chosen.has(entry.id))) {
          object.x = Math.round(((object.x ?? 0) + dx) * 100) / 100;
          object.z = Math.round(((object.z ?? 0) + dz) * 100) / 100;
        }
      });
    }
  }

  /** The objects chosen besides the selected one, the same list while they stay the same (the scene redraws for a new one). */
  _alsoList() {
    const also = this._chosen().slice(1);
    if (!this._alsoShown || this._alsoShown.join(",") !== also.join(",")) this._alsoShown = also;
    return this._alsoShown;
  }

  /** All objects chosen: the selected one first, then those added with Ctrl or Cmd. */
  _chosen() {
    // Those added count only while the object they were added to stays selected, and only while they are there
    const there = new Set((this._site?.objects ?? []).map((object) => object.id));
    const also = this._alsoOf === this._selected ? this._also : [];
    return this._selected ? [this._selected, ...also.filter((id) => id !== this._selected && there.has(id))] : [];
  }

  /** A click in the scene: chooses one object, or with Ctrl or Cmd adds it to the choice or takes it out. */
  /** A click on a plot border: the plot's settings, with the border's field marked. */
  _chooseBorder(index) {
    this._selected = null;
    this._also = [];
    this._activeBorder = index;
  }

  _choose({ id, toggle }) {
    this._activeBorder = null;
    if (!toggle || !id) {
      this._selected = id;
      this._also = [];
      return;
    }
    const also = this._chosen().slice(1);
    if (!this._selected) {
      this._selected = id;
      this._also = [];
    } else if (id === this._selected) {
      // The next one chosen becomes the one the settings show
      [this._selected = null, ...this._also] = also;
    } else {
      this._also = also.includes(id) ? also.filter((other) => other !== id) : [...also, id];
    }
    this._alsoOf = this._selected;
  }

  /** Remove all objects chosen. */
  _removeChosen() {
    const chosen = new Set(this._chosen());
    this._change((site) => {
      site.objects = site.objects.filter((object) => !chosen.has(object.id));
    });
    this._selected = null;
    this._also = [];
  }

  /** Objects moved together by a drag in the scene. */
  _moveMany(moves) {
    const by = new Map(moves.map((move) => [move.id, move]));
    this._change((site) => {
      for (const object of site.objects) {
        const move = by.get(object.id);
        if (move) Object.assign(object, { x: move.x, z: move.z });
      }
    });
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
    // One that is planted is to be seen
    if (this._placing?.object.kind === "tree" && this._hideTrees) this._toggleTrees();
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

  /** Choose a height point from the list: the scene shows the points and marks this one. */
  async _activateHeight(index) {
    this._activeHeight = index;
    if (index !== null && !this._terrainEdit) {
      this._terrainEdit = true;
      this._selected = null;
      this._plotEdit = false;
      this._placing = null;
      await this.updateComplete;
    }
    this._scene?.activate(index === null ? null : `height-${index}`);
  }

  /** A click on the ground while the terrain is edited: a height point, or the next point of the height line being drawn. */
  _terrainClick({ x, z, height }) {
    if (this._terrainTool !== "line") {
      this._heights((points) => [...points, { x, z, height }]);
      return;
    }
    if (this._drawing === null) {
      // A new line at the ground's height where it begins
      this._drawing = this._site?.terrain?.lines?.length ?? 0;
      this._lines((lines) => { lines.push({ points: [[x, z]], height }); });
    } else {
      this._lines((lines) => { lines[this._drawing]?.points.push([x, z]); });
    }
  }

  /** The height line being drawn is done; with a single point it is no line and goes. */
  _finishLine() {
    if (this._drawing === null) return;
    const index = this._drawing;
    this._drawing = null;
    if ((this._site?.terrain?.lines?.[index]?.points.length ?? 0) < 2) this._lines((lines) => { lines.splice(index, 1); });
  }

  /** The height lines of free terrain, changed in a copy. */
  _lines(change) {
    this._change((site) => {
      const lines = (site.terrain?.lines ?? []).map((line) => ({ ...line, points: line.points.map((point) => [...point]) }));
      change(lines);
      site.terrain = { ...(site.terrain ?? {}), lines };
    });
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

  /** The points an energy line passes, [x, z] on the plot; a new one goes in before the line's index-th node after the object. */
  _route(id, change) {
    this._change((site) => {
      const object = site.objects.find((entry) => entry.id === id);
      if (object) object.route = change(object.route ?? []);
    });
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

  /** The scene shown as a file to keep or to pass on. */
  _export() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(this._site, null, 2)], { type: "application/json" }));
    link.download = `sunflow-grundstueck-${this._site.id}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  /** A scene from a file replaces this property's scene, once the backend found it sound; it keeps this property's id and can be undone. */
  async _import(text) {
    let scene;
    try {
      scene = JSON.parse(text);
    } catch (err) {
      this._error = t("Die Datei ist kein gültiges JSON: {error}", { error: err.message });
      return;
    }
    if (typeof scene !== "object" || scene === null || !Array.isArray(scene.objects)) {
      this._error = t("Die Datei enthält keine Grundstücks-Szene.");
      return;
    }
    try {
      const result = await api.checkSiteScene({ ...scene, id: this._site.id });
      if (result.errors.length) {
        this._error = t("Die Szene aus der Datei passt nicht: {error}", { error: `${result.errors[0].loc.join(" › ")}: ${result.errors[0].message}` });
        return;
      }
      this._remembering();
      this._site = result.site;
      this._orientations = result.orientations;
      this._shadingKey = result.shading_key ?? this._shadingKey;
      this._errors = [];
      this._selected = null;
      this._error = null;
    } catch (err) {
      this._error = t("Die Szene aus der Datei konnte nicht geprüft werden: {error}", { error: err.message });
    }
  }

  async _applyJson({ id, value, taken, refused }) {
    const candidate = structuredClone(this._site);
    if (id) candidate.objects[candidate.objects.findIndex((object) => object.id === id)] = value;
    else Object.assign(candidate, value, { objects: candidate.objects, id: candidate.id });
    let result;
    try {
      result = await api.checkSiteScene(candidate);
    } catch (err) {
      refused(err.message);
      return;
    }
    if (result.errors.length) {
      refused(result.errors.map((error) => errorText(candidate, error)).join("\n"));
      return;
    }
    taken();
    this._remembering();
    // A size typed here moves the rooms as anywhere else
    this._refit(result.site);
    this._site = result.site;
    this._orientations = result.orientations;
    if (id) this._selected = value.id;
    this._check();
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

  /** "Done": closes the editor, but asks first about changes not saved. */
  _done() {
    // A line with a single point is no change
    this._finishLine();
    // An untouched proposal has nothing to lose: it is made anew each time
    if (this._saved ? this._dirty : this._steps.undo > 0) this._asking = true;
    else this._leaveEditor();
  }

  _leaveEditor() {
    this._editing = false;
    this._plan = null;
    this._reset();
  }

  async _saveAndLeave() {
    if (await this._save()) this._leaveEditor();
    // The reason stands above the scene, still being edited
    else this._asking = false;
  }

  _discardAndLeave() {
    this._discard();
    this._error = null;
    this._leaveEditor();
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
    const pictures = await api.sitePictures(this._site.id).catch(() => []);
    if (!confirm(pictures.length ? t("„{name}“ mit allen Objekten und den Bildern vom Bauplan löschen?", { name }) : t("„{name}“ mit allen Objekten löschen?", { name }))) return;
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

  /**
   * Fetch the climate data of the property's place from PVGIS. The first time the user is told what
   * leaves the house and asked; only their yes allows it, for this and later requests.
   */
  async _fetchClimate() {
    const place = this._location;
    if (!place) return;
    if (!this._pvgis) {
      const asked = t("Sunflow fragt dafür den Dienst PVGIS der Europäischen Kommission (Joint Research Centre) ab.\n\nGesendet werden:\n• der Standort dieses Grundstücks, auf etwa einen Kilometer gerundet ({latitude}, {longitude})\n• Neigung und Richtung jeder PV-Fläche\n\nDie Anfrage geht von der Internet-Adresse deines Home Assistant aus. Die Freigabe gilt, bis du sie zurückziehst (hier oder unter Einstellungen → Anzeige); abgefragt wird nur auf deinen Klick.\n\nFreigeben und jetzt abrufen?", {
        latitude: place.latitude.toFixed(2), longitude: place.longitude.toFixed(2),
      });
      if (!confirm(asked)) return;
    }
    this._fetching = true;
    try {
      if (!this._pvgis) this._pvgis = (await api.setClimateConsent(true)).pvgis;
      this._climate = await api.fetchSiteClimate(this._site);
      this._error = null;
      // The yields of a shading already there change with the data
      if (this._shading) await this._computeShading();
    } catch (err) {
      this._error = t("Klimadaten nicht abgerufen: {error}", { error: err.message });
    } finally {
      this._fetching = false;
    }
  }

  async _setClimateConsent(allowed) {
    try {
      this._pvgis = (await api.setClimateConsent(allowed)).pvgis;
    } catch (err) {
      this._error = t("Einstellung nicht gespeichert: {error}", { error: err.message });
    }
  }

  /**
   * The horizon as the measurements show it (planning/pv_horizon.py): up to where every forecast plane that
   * can tell stays dark under a clear sky. Taken into the scene as a proposal, to check and adjust.
   */
  async _learnHorizon() {
    this._horizonNote = t("Sunflow sieht in den Messwerten nach …");
    try {
      const sun = await api.pvSun();
      const points = sun.horizon ?? [];
      if (!points.length) {
        this._horizonNote = sun.computing
          ? t("Sunflow lernt gerade aus den Messwerten. Bitte in einigen Minuten noch einmal versuchen.")
          : t("Die Messwerte zeigen keinen Horizont über das hinaus, was die Szene schon verschattet: Die Sonne scheint auch tief stehend frei auf die Flächen, oder es gibt noch zu wenige klare Stunden mit tiefer Sonne.");
        return;
      }
      this._change((site) => { site.horizon = points.map(([direction, height]) => [direction, height]); });
      this._horizonNote = t("Übernommen: bis {height}° hoch. Was die berechnete Verschattung der Szene schon erklärt, ist ausgenommen. Bitte prüfen: Auch nahe Bäume oder Häuser, die alle Flächen zugleich verschatten und in der Szene fehlen, zählen hier mit.", {
        height: number(Math.max(...points.map(([, height]) => height)), Math.max(...points.map(([, height]) => height)) % 1 ? 1 : 0),
      });
    } catch (err) {
      this._horizonNote = t("Horizont nicht ermittelt: {error}", { error: err.message });
    }
  }

  /** Open or close the shading panel; what Sunflow learned from measurements is fetched once to lay beside the model. */
  _toggleShade() {
    // Inside it is about the rooms; the modules and windows are seen from outside
    const of = this._insideNow() ? "rooms" : this._shade.of;
    this._shade = { ...this._shade, open: !this._shade.open, of };
    if (this._shade.open && this._learned === null) {
      this._learned = [];
      api.pvSun().then((sun) => { this._learned = sun.planes ?? []; }).catch(() => { this._learned = []; });
    }
    if (this._shade.open && this._usage === null) {
      this._usage = {};
      api.sceneUsage().then((usage) => { this._usage = usage; }).catch(() => { this._usage = {}; });
    }
  }

  /** Cast the rays in the scene as it stands, show the result on the modules and keep it with the property. */
  async _computeShading() {
    this._shade = { ...this._shade, busy: true, progress: 0 };
    if (this._inside) {
      // An opened house lets light through where walls are
      this._leaveInside();
      await this.updateComplete;
      await this._scene.updateComplete;
    }
    try {
      const key = this._shadingKey ?? "unsaved";
      const result = await this._scene.computeShading((share) => { this._shade = { ...this._shade, progress: share }; });
      if (!result) throw new Error(t("ohne Standort ist der Lauf der Sonne unbekannt"));
      this._shading = { ...result, key };
      this._shade = { ...this._shade, tint: true, array: 0 };
      await api.setSiteShading(this._site.id, this._shading);
      this._error = null;
    } catch (err) {
      this._error = t("Verschattung nicht berechnet oder nicht gespeichert: {error}", { error: err.message });
    } finally {
      this._shade = { ...this._shade, busy: false };
    }
  }

  /** How a PV array of the shading is called: its object's name and the surface it lies on. */
  _arrayName(array) {
    const object = this._site?.objects.find((entry) => entry.id === array.object);
    const owner = array.wing === null || array.wing === undefined ? object : object?.wings?.[array.wing];
    const surface = (owner && owner !== object ? wingSurfaces(owner) : OPTIONS.surface)[owner?.pv?.[array.index]?.surface];
    const plane = this._planes.find((entry) => entry.key === array.plane)?.name;
    const name = object?.name ?? KINDS[object?.kind] ?? array.object;
    return [name, owner !== object ? owner?.name ?? t("Anbau {number}", { number: array.wing + 1 }) : null, surface, plane].filter(Boolean).join(" · ");
  }

  /** The arrays' names, numbered where two would read the same. */
  _arrayNames(arrays) {
    const names = arrays.map((array) => this._arrayName(array));
    const seen = new Map();
    return names.map((name) => {
      if (names.filter((other) => other === name).length < 2) return name;
      seen.set(name, (seen.get(name) ?? 0) + 1);
      return `${name} · ${t("Feld {number}", { number: seen.get(name) })}`;
    });
  }

  /** The moment the scene shows instead of now: the chosen day at the chosen time; null for now. The same object while nothing changes. */
  _previewMoment() {
    if (this._preview === null && this._day === null) return null;
    const key = `${this._day}|${this._preview}`;
    if (this._momentKey !== key) {
      const now = new Date();
      const moment = this._day ? new Date(`${this._day}T12:00:00`) : now;
      moment.setHours(0, this._preview ?? now.getHours() * 60 + now.getMinutes(), 0, 0);
      this._momentKey = key;
      this._moment = moment;
    }
    return this._moment;
  }

  /** Run through the chosen day from before sunrise to after sunset, again and again, until stopped. */
  _togglePlay() {
    clearInterval(this._playTimer);
    this._playing = !this._playing;
    if (!this._playing) return;
    const place = this._location;
    const { rise, set } = place ? sunTimes(this._previewMoment() ?? new Date(), place.latitude, place.longitude) : {};
    const minutes = (time, fallback) => (time ? time.getHours() * 60 + time.getMinutes() : fallback);
    const [from, to] = [Math.max(minutes(rise, 360) - 30, 0), Math.min(minutes(set, 1080) + 30, 1430)];
    this._playTimer = setInterval(() => {
      const next = (this._preview ?? from) + 10;
      this._preview = next > to || next < from ? from : next;
    }, 160);
  }

  /** What the modules are coloured by: each one's loss over the year (dark from 40 percent), or its shade at the moment shown. */
  _tintData() {
    const shading = this._shading;
    const state = this._shade;
    if (!state.tint || !shading) return null;
    const moment = this._previewMoment() ?? null;
    const place = this._location;
    const cell = state.mode === "moment" && place ? sunCell(moment ?? new Date(), place.latitude, place.longitude) : null;
    const key = `${shading.computed}|${state.mode}|${state.mode === "moment" ? `${cell?.elevation}|${cell?.azimuth}|${cell?.leaves}` : ""}`;
    if (this._tintKey !== key) {
      const at = cell ? shading.cells.findIndex(([elevation, azimuth]) => elevation === cell.elevation && azimuth === cell.azimuth) : -1;
      const values = (array) => (state.mode === "moment"
        ? (cell?.leaves ? array.leaf_on : array.leaf_off).map((row) => (at < 0 || row[at] < 0 ? null : 1 - row[at] / 100))
        : array.lost.map((lost) => lost / 40));
      this._tintKey = key;
      this._tint = { arrays: shading.arrays.map((array) => ({ object: array.object, wing: array.wing, index: array.index, modules: array.modules, values: values(array) })) };
    }
    return this._tint;
  }

  /** How a string of the shading is called: its plane's name and its number; modules bound to none by their plane, an array without a plane by its own name. */
  _stringName(string) {
    const plane = this._planes.find((entry) => entry.key === string.plane);
    if (string.string.startsWith("plane:")) return plane?.name ?? string.plane;
    if (string.string.startsWith("array:")) {
      const [object, wing, index] = string.string.slice("array:".length).split("/");
      const name = this._arrayName({ object, wing: wing === "" ? null : Number(wing), index: Number(index), plane: null });
      return t("{name} (ohne String)", { name });
    }
    return `${plane?.name ?? ""} · ${string.string.endsWith(":0") ? t("Gesamte PV") : t("String {index}", { index: string.string.split(":").at(-1) })}`.replace(/^ · /, "");
  }

  _toggleTop() {
    this._top = !this._top;
    this._scene?.view(this._top ? "top" : "iso");
  }

  render() {
    const several = this._scenes.length > 1;
    const plan = this._editing && this._plan ? this._site?.objects.find((object) => object.id === this._plan.id && object.kind === "building") : null;
    const inside = this._insideNow();
    // Viewing needs no bar: the edit button floats over the scene, the properties are chosen in the menu
    return html`
      ${this._editing ? html`<div class="bar editing">
        ${this._renderTabs()}
        <span class="grow"></span>
        ${this._editing
          ? html`
              <button class="secondary square" ?disabled=${!this._steps.undo} title=${t("Rückgängig (Strg+Z)")} aria-label=${t("Rückgängig (Strg+Z)")} @click=${() => this._undo()}>${icon("undo")}</button>
              <button class="secondary square" ?disabled=${!this._steps.redo} title=${t("Wiederholen (Strg+Y)")} aria-label=${t("Wiederholen (Strg+Y)")} @click=${() => this._redo()}>${icon("redo")}</button>
              ${this._earlier && !this._dirty
                ? html`<button class="secondary" ?disabled=${this._busy} title=${t("{count} frühere Fassungen gespeichert", { count: this._earlier })}
                    aria-label=${t("Frühere Fassung")} @click=${() => this._restore()}>${icon("history", 18)}<span class="label">${t("Frühere Fassung")}</span></button>`
                : nothing}
              <button class="secondary" ?disabled=${!this._dirty || this._busy} title=${t("Verwerfen")} aria-label=${t("Verwerfen")}
                @click=${() => this._discard()}>${icon("close", 18)}<span class="label">${t("Verwerfen")}</span></button>
              <button class="primary" ?disabled=${!this._dirty || this._busy || this._errors.length > 0} title=${t("Speichern")} aria-label=${t("Speichern")}
                @click=${() => this._save()}>${icon("save", 18)}<span class="label">${t("Speichern")}</span></button>
              ${this._fullButton("secondary square full")}
              <button class="secondary keep" title=${t("Bearbeiten beenden")} aria-label=${t("Bearbeiten beenden")}
                @click=${() => this._done()}>${icon("check", 18)}<span class="label">${t("Fertig")}</span></button>`
          : nothing}
      </div>` : nothing}
      ${this._asking ? this._renderAsking() : nothing}
      ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
      ${this._editing && !plan ? this._renderTrouble() : nothing}
      ${!this._saved && this._site && !this._error
        ? html`<div class="alert info" role="status">${t("Vorschlag aus deiner Konfiguration: Dachflächen, Speicher und Wallboxen. Unter „Bearbeiten“ passt du ihn an und speicherst ihn.")}</div>`
        : nothing}
      <div class="stage ${this._editing ? "" : "viewing"}">
        ${this._editing && !this._hidePalette && !plan && !inside ? this._renderPalette() : nothing}
        <div class="canvas">
          <sf-site-scene .site=${this._site} .live=${this._live} .planes=${this._planes} .location=${this._location}
            ?snow=${this._snow} .snowPlanes=${this._snowPlanes?.length ? this._snowPlanes : null} ?editing=${this._editing && !inside} .inside=${inside} ?tallWalls=${this._tallWalls} @top=${(event) => { this._top = event.detail; }} .selected=${this._selected} .moment=${this._previewMoment()}
            .shading=${inside || (this._shade.open && this._shade.of !== "modules") ? null : this._tintData()} .windowTint=${this._shade.open && this._shade.of === "windows" ? this._windowTint : null} .climate=${this._climate} .placing=${this._placing?.size ?? null} ?plotEdit=${this._plotEdit} ?terrainEdit=${this._terrainEdit} ?grid=${this._grid} ?measuring=${this._measure} .leaders=${this._leaders} ?hideTrees=${this._hideTrees} @fit=${(event) => { this._fit = event.detail; }} ?hideLabels=${this._editing && !this._editLabels} .entities=${this._entities} .areas=${this._areas} .snap=${this._grid ? SNAP : 0}
            .also=${this._alsoList()}
            .part=${this._part}
            @select=${(event) => this._choose(event.detail)}
            @part=${(event) => this._showPart(event.detail)}
            @border-select=${(event) => this._chooseBorder(event.detail.index)}
            @move=${(event) => this._moveMany([event.detail, ...(event.detail.also ?? [])])}
            @rotate=${(event) => this._change((site) => Object.assign(site.objects.find((object) => object.id === event.detail.id) ?? {}, { rotation: event.detail.rotation }))}
            @resize=${(event) => this._change((site) => {
              const { id, ...size } = event.detail;
              Object.assign(site.objects.find((object) => object.id === id) ?? {}, size);
            })}
            @place=${(event) => this._place(event.detail)}
            @corner-move=${(event) => this._cornerMove(event.detail)}
            @corner-add=${(event) => this._cornerAdd(event.detail)}
            @corner-remove=${(event) => this._cornerRemove(event.detail)}
            @array-move=${(event) => this._change((site) => {
              const { id, wing, index, offset, offset_up } = event.detail;
              const object = site.objects.find((entry) => entry.id === id);
              Object.assign((wing === null ? object : object?.wings?.[wing])?.pv?.[index] ?? {}, { offset, offset_up });
            })}
            @point-move=${(event) => this._pointMove(event.detail)}
            @point-add=${(event) => this._pointAdd(event.detail)}
            @point-remove=${(event) => this._pointRemove(event.detail)}
            @route-move=${(event) => this._route(event.detail.id, (route) => route.map((point, at) => (at === event.detail.index ? [event.detail.x, event.detail.z] : point)))}
            @route-add=${(event) => this._route(event.detail.id, (route) => [...route.slice(0, event.detail.index), [event.detail.x, event.detail.z], ...route.slice(event.detail.index)])}
            @route-remove=${(event) => this._route(event.detail.id, (route) => route.filter((_, at) => at !== event.detail.index))}
            @port-move=${(event) => this._change((site) => { const object = site.objects.find((entry) => entry.id === event.detail.id); if (object) object.port = [event.detail.x, event.detail.z]; })}
            @port-remove=${(event) => this._change((site) => { const object = site.objects.find((entry) => entry.id === event.detail.id); if (object) object.port = null; })}
            @entry-move=${(event) => this._change((site) => { const object = site.objects.find((entry) => entry.id === event.detail.id); if (object) object.entry = [event.detail.x, event.detail.z]; })}
            @entry-remove=${(event) => this._change((site) => { const object = site.objects.find((entry) => entry.id === event.detail.id); if (object) object.entry = null; })}
            @height-add=${(event) => this._terrainClick(event.detail)}
            @hline-move=${(event) => this._lines((lines) => { lines[event.detail.line].points[event.detail.index] = [event.detail.x, event.detail.z]; })}
            @hline-set=${(event) => this._lines((lines) => { lines[event.detail.line].height = event.detail.height; })}
            @hline-add=${(event) => this._lines((lines) => { lines[event.detail.line].points.splice(event.detail.index, 0, [event.detail.x, event.detail.z]); })}
            @hline-remove=${(event) => this._lines((lines) => {
              const line = lines[event.detail.line];
              line.points.splice(event.detail.index, 1);
              // A line needs two points: with one left it goes
              if (line.points.length < 2) lines.splice(event.detail.line, 1);
            })}
            @height-move=${(event) => this._heights((points) => points.map((point, index) => (index === event.detail.index ? { ...point, x: event.detail.x, z: event.detail.z } : point)))}
            @height-set=${(event) => this._heights((points) => points.map((point, index) => (index === event.detail.index ? { ...point, height: event.detail.height } : point)))}
            @height-remove=${(event) => this._heights((points) => points.filter((_, index) => index !== event.detail.index))}
            @point-active=${(event) => { const key = event.detail.key ?? ""; this._activeHeight = key.startsWith("height-") ? Number(key.slice(7)) : null; }}></sf-site-scene>
          ${this._variants ? this._renderVariants() : nothing}
          ${inside && this._flat ? html`<sf-plan-view ?details=${this._details} measuring=${this._flatTool ?? nothing} .site=${this._site.id} .object=${this._site.objects.find((object) => object.id === inside.id)} .floor=${inside.floor} .north=${this._site.north ?? 0}
            .groundOf=${(wing, side) => groundAt(this._site, this._site.objects.find((object) => object.id === inside.id), wing, side)}></sf-plan-view>` : nothing}
          ${inside ? this._renderFloors(inside) : this._editing ? this._renderHint() : nothing}
          ${this._help ? this._renderHelp() : nothing}
          ${this._shade.open ? this._renderShade() : nothing}
          ${this._sun ? this._renderSunPanel() : nothing}
          ${this._renderViewBar()}
          ${this._editing || this._shade.open ? nothing : html`<div class="float"><button class="secondary" title=${t("Bearbeiten")} aria-label=${t("Bearbeiten")}
            @click=${() => { this._editing = true; }}>${icon("pencil", 18)}<span>${t("Bearbeiten")}</span></button>
            ${this._fullButton("secondary square")}</div>`}
        </div>
        ${this._editing && !this._hideInspector && !plan
          ? html`<aside>
              <sf-site-inspector .awnings=${this._awnings} .fit=${this._fit} .site=${this._site} .schema=${this._schema} .entityList=${this._entityList} @entities-wanted=${() => this._loadEntityList()} .selected=${this._selected} .part=${this._part} @part=${(event) => { this._picked = event.detail && { id: this._selected, part: event.detail }; }} .planes=${this._planes} .live=${this._live}
                .orientations=${this._orientations} .errors=${this._errors} ?plotEdit=${this._plotEdit} ?terrainEdit=${this._terrainEdit} .activeHeight=${this._activeHeight} .activeBorder=${this._activeBorder}
                @height-active=${(event) => this._activateHeight(event.detail.index)} .moment=${this._previewMoment()} ?several=${several && Boolean(this._saved)}
                .home=${this._home} .zones=${this._zones} .climate=${this._climate} ?pvgis=${this._pvgis} ?fetching=${this._fetching} .horizonNote=${this._horizonNote}
                @horizon-learn=${() => this._learnHorizon()}
                @export=${() => this._export()}
                @import=${(event) => this._import(event.detail.text)}
                @climate-fetch=${() => this._fetchClimate()}
                @climate-consent=${(event) => this._setClimateConsent(event.detail.allowed)}
                @edit=${(event) => this._change(event.detail.mutate)}
                @slide=${(event) => this._slide(event.detail.mutate)}
                @slide-end=${() => this._slideEnd()}
                @select=${(event) => { this._selected = event.detail.id; }}
                @duplicate=${(event) => this._duplicate(event.detail.id)}
                @remove=${(event) => this._remove(event.detail.id)}
                @plot-edit=${(event) => { this._plotEdit = event.detail.on; this._placing = null; if (event.detail.on) { this._selected = null; this._terrainEdit = false; } }}
                @terrain-edit=${(event) => { this._terrainEdit = event.detail.on; this._placing = null; if (event.detail.on) { this._selected = null; this._plotEdit = false; } }}
                @sun=${() => { this._sun = true; this._help = false; }}
                @plan=${(event) => { this._plan = event.detail; this._shade = { ...this._shade, open: false }; this._sun = false; }}
                @json=${(event) => this._applyJson(event.detail)}
                @propose=${() => this._propose()}
                @delete-scene=${() => this._deleteScene()}></sf-site-inspector>
            </aside>`
          : nothing}
        ${plan
          ? html`<sf-floor-plan .areas=${this._areas} .entityList=${this._entityList} .states=${this._entities} @entities-wanted=${() => this._loadEntityList()} .startTool=${this._plan.tool ?? null} .site=${this._site.id} .groundOf=${(wing, side) => groundAt(this._site, plan, wing, side)} .object=${plan} .floor=${hasFloor(plan, this._plan.floor) ? this._plan.floor : this._plan.floor < 0 ? 0 : storeys(plan).length - 1} .north=${this._site.north ?? 0} .steps=${this._steps} .errors=${[...(this._error ? [this._error] : []), ...this._troubles()]}
              ?unsaved=${this._dirty || !this._saved} ?blocked=${this._busy || this._errors.length > 0} @save=${() => this._save()}
              .modules=${this._fit?.id === plan.id ? Object.values(this._fit.drawn).reduce((sum, count) => sum + count, 0) : null}
              @edit=${(event) => this._change((site) => event.detail.mutate(site.objects.find((object) => object.id === plan.id)))}
              @undo=${() => this._undo()} @redo=${() => this._redo()} @inside=${(event) => { this._plan = null; this._lookIn(plan.id, event.detail.floor); }}
              @floor=${(event) => { this._plan = { ...this._plan, floor: event.detail.floor }; }} @close=${() => { if (this._plan.lit) this._shade = { ...this._shade, open: true }; this._plan = null; }}
              @facade=${(event) => this._shapeWindow(plan.id, event.detail)}></sf-floor-plan>`
          : nothing}
      </div>
    `;
  }

  /** What becomes of the changes not saved; Esc or a click beside it goes on editing. */
  _renderAsking() {
    const [wrong] = this._errors;
    const stay = () => { if (!this._busy) this._asking = false; };
    return html`<dialog class="leaving" aria-labelledby="leaving-title" @cancel=${(event) => { event.preventDefault(); stay(); }}
      @click=${(event) => { if (event.target.tagName === "DIALOG") stay(); }}>
      <div class="box">
        <h2 id="leaving-title">${t("Änderungen speichern?")}</h2>
        <p>${t("Deine Änderungen am Grundstück sind noch nicht gespeichert.")}</p>
        ${wrong ? html`<div class="alert warn">${t("Speichern geht so noch nicht: {reason}", { reason: errorText(this._site, wrong) })}</div>` : nothing}
        <div class="choices">
          <button class="secondary" ?disabled=${this._busy} @click=${stay}>${t("Weiter bearbeiten")}</button>
          <button class="secondary" ?disabled=${this._busy} @click=${() => this._discardAndLeave()}>${t("Verwerfen")}</button>
          <button class="primary" ?autofocus=${!wrong} ?disabled=${this._busy || Boolean(wrong)} @click=${() => this._saveAndLeave()}>${t("Speichern")}</button>
        </div>
      </div>
    </dialog>`;
  }

  /** What keeps the scene from being saved, or a change from being checked, and rooms that do not fit their building, as texts. */
  _troubles() {
    return [
      ...this._errors.map((error) => errorText(this._site, error)),
      ...(this._unchecked ? [t("Sunflow konnte die letzte Änderung noch nicht prüfen ({error}) und versucht es gleich wieder. Speichern geht trotzdem.", { error: this._unchecked })] : []),
      // A plan for a floor the house lost waits for it to come back: nothing to do
      ...this._hints.filter(({ kind }) => kind !== "no_floor").map(({ loc, message }) => errorText(this._site, { loc: loc.slice(0, 3), message })),
    ];
  }

  /** Beside the buttons above: why the scene cannot be saved, where the settings with the full list are not in view, and rooms that went. */
  _renderTrouble() {
    const [first] = this._troubles();
    const listed = this._errors.length > 0 && !this._hideInspector;
    return html`
      ${first ? html`<div class="alert warn ${listed ? "listed" : ""}" role="alert">${first}</div>` : nothing}
      ${this._lost.length
        ? html`<div class="alert warn" role="alert">${t("Bei dieser Größe ist kein Platz mehr für: {rooms}. Mit der richtigen Größe oder „Rückgängig“ kommen die Räume wieder.", { rooms: this._lost.join(", ") })}</div>`
        : nothing}`;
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
      const tool = (name, label) => html`<button aria-pressed=${String(this._terrainTool === name)}
        @click=${() => { this._finishLine(); this._terrainTool = name; }}>${label}</button>`;
      const text = this._terrainTool === "line"
        ? this._drawing !== null
          ? t("Klicken setzt den nächsten Punkt")
          : t("Klicken beginnt eine Linie · Umschalt+Ziehen hebt und senkt sie")
        : t("Klicken setzt einen Höhenpunkt · ziehen verschiebt · Umschalt+Ziehen hebt und senkt · Doppelklick entfernt");
      return html`<div class="hint" role="status">
        <span class="tools">${tool("point", t("Punkte"))}${tool("line", t("Linien"))}</span>${text}
        ${this._drawing !== null ? html`<button @click=${() => this._finishLine()}>${t("Linie fertig (Esc)")}</button>` : nothing}
        <button @click=${() => { this._finishLine(); this._terrainEdit = false; }}>${t("Fertig")}</button></div>`;
    }
    if (this._plotEdit) {
      return html`<div class="hint" role="status">${t("Ecken ziehen · Plus fügt eine Ecke ein · Doppelklick entfernt sie")}
        <button @click=${() => { this._plotEdit = false; }}>${t("Fertig")}</button></div>`;
    }
    const chosen = this._selected && this._site?.objects?.find((object) => object.id === this._selected);
    if (chosen) {
      // Leaving an object by a button: a click on free space too easily hits another one
      const more = this._chosen().length - 1;
      const part = this._part;
      if (part) {
        return html`<div class="hint" role="status"><span class="name">${chosen.name ? `${chosen.name}: ` : ""}${this._partName(part)}</span>
          <button class="stacked" @click=${() => this._toPart()}>${t("Einstellungen")}</button>
          <button title=${t("Zurück zum ganzen Objekt")} @click=${() => { this._picked = null; }}>${t("Zurück (Esc)")}</button></div>`;
      }
      return html`<div class="hint" role="status">${chosen.name ? t("„{name}“ bearbeiten", { name: chosen.name }) : t("Objekt bearbeiten")}
        ${more > 0 ? html`<span>${t("und {count} weitere: ziehen und Pfeiltasten verschieben alle, Entf entfernt alle", { count: more })}</span>` : nothing}
        ${chosen.kind === "building" && !more
          ? html`<button @click=${() => { this._plan = { id: chosen.id, floor: firstPlanned(chosen) ?? 0 }; }}>${t("Räume")}</button>` : nothing}
        <button @click=${() => { this._selected = null; this._also = []; }}>${t("Fertig (Esc)")}</button></div>`;
    }
    return nothing;
  }

  /** The buildings with rooms to look into, the house the energy meets in first. */
  _open3d() {
    return (this._site?.objects ?? []).filter((object) => object.kind === "building" && firstPlanned(object) !== undefined)
      .sort((a, b) => Number(Boolean(b.hub)) - Number(Boolean(a.hub)));
  }

  /** The floor looked into, as long as it is there and has rooms. */
  _insideNow() {
    const object = this._inside && this._site?.objects.find((entry) => entry.id === this._inside.id);
    return object && hasFloor(object, this._inside.floor) && isPlanned(object, this._inside.floor) ? this._inside : null;
  }

  /** Back outside, to the view from before. */
  _leaveInside() {
    if (!this._inside) return;
    this._inside = null;
    this._flat = false;
    this._top = this._topOutside;
  }

  _lookIn(id = null, floor = null) {
    const object = this._open3d().find((entry) => entry.id === id) ?? this._open3d()[0];
    if (!object) return;
    if (!this._inside) {
      this._topOutside = this._top;
      this._top = false;
    }
    this._inside = { id: object.id, floor: floor ?? firstPlanned(object) };
    // The rooms' light stays beside the picture where there is room for both
    const wide = (this.renderRoot.querySelector(".canvas")?.clientWidth ?? 0) >= 900;
    this._shade = { ...this._shade, open: this._shade.open && this._shade.of === "rooms" && wide };
    this._measure = false;
    // Nothing is placed or drawn on the plot from in there
    this._placing = null;
    this._variants = null;
    this._plotEdit = false;
    this._terrainEdit = false;
  }

  /** Inside from the side again, with walls as high as they are or cut low. */
  _seeInside(tall) {
    this._tallWalls = tall;
    this._store(TALL_WALLS, tall ? "on" : "off");
    this._flat = false;
    if (this._top) this._toggleTop();
  }

  /** Inside the floor plan as a drawing; what belongs to the scene alone is put away. */
  _seeFlat() {
    this._flat = true;
    this._flatTool = null;
    this._sun = false;
    this._help = false;
    this._measure = false;
    this._shade = { ...this._shade, open: false };
  }

  /** Inside the floor from straight above. */
  _seeAbove() {
    this._flat = false;
    if (!this._top) this._toggleTop();
  }

  /** While looking inside: the floors, back outside, and from there to the plan. */
  _renderFloors({ id, floor }) {
    const object = this._site.objects.find((entry) => entry.id === id);
    const floors = floorsOf(object).filter((at) => isPlanned(object, at));
    return html`<div class="hint" role="group" aria-label=${t("Etage")}>
      <span class="tools"><button title=${t("Von außen (Esc)")} @click=${() => this._leaveInside()}>${t("Von außen")}</button>
        ${floors.map((at) => html`<button aria-pressed=${String(at === floor)} @click=${() => this._lookIn(id, at)}>${floorShort(at, object)}</button>`)}</span>
      ${this._editing ? html`<button @click=${() => { this._leaveInside(); this._plan = { id, floor }; }}>${t("Bearbeiten")}</button>` : nothing}</div>`;
  }

  /** The button to the full screen and back: beside "Bearbeiten" or in the editor's bar, on phones under "Mehr". */
  _fullButton(look) {
    const label = this._full ? t("Vollbild beenden") : t("Vollbild");
    return html`<button class=${look} title=${label} aria-label=${label} aria-pressed=${String(this._full)} @click=${() => this._toggleFull()}>${icon(this._full ? "shrink" : "expand")}</button>`;
  }

  /** The tools of the view, floating over the scene. */
  _renderViewBar() {
    const scene = () => this._scene;
    const flat = this._insideNow() && this._flat ? () => this.renderRoot.querySelector("sf-plan-view") : null;
    // Tools marked extra go behind "Mehr" on phones, where all of them do not fit in one row
    const tool = (symbol, label, action, pressed, extra = false) => html`<button class=${extra ? "extra" : ""} title=${label} aria-label=${label}
      aria-pressed=${pressed === undefined ? nothing : String(pressed)} @click=${action}>${icon(symbol)}</button>`;
    const inside = Boolean(this._insideNow());
    const views = inside ? html`
      ${tool("wallsLow", t("Halbe Wände: die vorderen Wände und die Innenwände niedrig geschnitten"), () => this._seeInside(false), !this._flat && !this._top && !this._tallWalls)}
      ${tool("wallsFull", t("Volle Wände: alle Wände in voller Höhe"), () => this._seeInside(true), !this._flat && !this._top && this._tallWalls)}
      ${tool("plan", t("Draufsicht (Plan)"), () => this._seeAbove(), !this._flat && this._top)}
      ${tool("floorPlan", t("Grundriss: Zeichnung mit Maßen, Türen und Fenstern"), () => this._seeFlat(), this._flat)}` : nothing;
    if (flat) {
      const measure = (kind) => () => { this._flatTool = this._flatTool === kind ? null : kind; };
      return html`<div class="viewbar ${this._more ? "more-open" : ""}" role="toolbar" aria-label=${t("Ansicht")}>
        ${this._editing ? nothing : html`<button class="narrow-only" title=${t("Bearbeiten")} aria-label=${t("Bearbeiten")} @click=${() => { this._editing = true; }}>${icon("pencil")}</button>`}
        ${tool("zoomIn", t("Vergrößern"), () => flat()?.zoom(1.25), undefined, true)}
        ${tool("zoomOut", t("Verkleinern"), () => flat()?.zoom(0.8), undefined, true)}
        ${tool("fit", t("Alles zeigen"), () => flat()?.fit(), undefined, true)}
        <span class="sep extra"></span>
        ${views}
        <span class="sep"></span>
        ${tool("measures", this._details ? t("Maße der Räume, Fenster und Türen ausblenden") : t("Maße der Räume, Fenster und Türen einblenden"), () => this._flip("_details", PLAN_DETAILS), this._details)}
        ${tool("ruler", t("Strecke messen"), measure("length"), this._flatTool === "length")}
        ${tool("areaRuler", t("Fläche messen"), measure("area"), this._flatTool === "area", true)}
        ${this._fullButton("narrow-only extra")}
        <button class="more" title=${t("Mehr")} aria-label=${t("Mehr")} aria-expanded=${String(Boolean(this._more))}
          @click=${() => { this._more = !this._more; }}>${icon("more")}</button></div>`;
    }
    return html`<div class="viewbar ${this._more ? "more-open" : ""}" role="toolbar" aria-label=${t("Ansicht")}>
      ${this._editing ? nothing : html`<button class="narrow-only" title=${t("Bearbeiten")} aria-label=${t("Bearbeiten")} @click=${() => { this._editing = true; }}>${icon("pencil")}</button>`}
      ${tool("turnLeft", t("Ansicht nach links drehen"), () => scene()?.turn(-1), undefined, inside)}
      ${tool("turnRight", t("Ansicht nach rechts drehen"), () => scene()?.turn(1), undefined, inside)}
      ${tool("zoomIn", t("Vergrößern"), () => scene()?.zoom(1.25), undefined, true)}
      ${tool("zoomOut", t("Verkleinern"), () => scene()?.zoom(0.8), undefined, true)}
      ${tool("fit", t("Alles zeigen"), () => scene()?.turn(0), undefined, inside)}
      <span class=${inside ? "sep extra" : "sep"}></span>
      ${inside ? html`${views}<span class="sep"></span>` : tool(this._top ? "cube" : "plan", this._top ? t("Räumliche Ansicht") : t("Draufsicht (Plan)"), () => this._toggleTop(), this._top)}
      ${!inside && this._open3d().length ? tool("rooms", t("Ins Haus sehen"), () => this._lookIn()) : nothing}
      ${tool("ruler", t("Messen: zwei Punkte anklicken, Esc beendet"), () => { this._measure = !this._measure; }, Boolean(this._measure), inside)}
      ${tool("leaders", this._leaders ? t("Linien zu den Infos ausblenden") : t("Linien zu den Infos einblenden"), () => this._toggleLeaders(), this._leaders, true)}
      ${this._editing ? tool("gridLines", t("Raster (25 cm); Strg beim Ziehen fein (2,5 cm), Alt frei"), () => { this._grid = !this._grid; }, this._grid, true) : nothing}
      ${this._editing
        ? html`<span class="sep extra"></span>
            ${this._insideNow() ? nothing : tool("templates", this._hidePalette ? t("Objekte (Palette) einblenden") : t("Objekte (Palette) ausblenden"), () => this._flip("_hidePalette", HIDE_PALETTE), !this._hidePalette, true)}
            ${tool("layers", this._hideInspector ? t("Eigenschaften einblenden") : t("Eigenschaften ausblenden"), () => this._flip("_hideInspector", HIDE_INSPECTOR), !this._hideInspector, true)}
            ${this._insideNow() || !this._site?.objects.some((object) => object.kind === "tree") ? nothing : tool("tree", this._hideTrees ? t("Bäume einblenden") : t("Bäume ausblenden"), () => this._toggleTrees(), !this._hideTrees, true)}
            ${tool("tag", this._editLabels ? t("Schilder ausblenden") : t("Schilder einblenden"), () => this._flip("_editLabels", EDIT_LABELS), this._editLabels, true)}
            ${this._insideNow() ? nothing : tool("pin", t("Diese Ansicht beim Öffnen zeigen"), () => this._keepView(), undefined, true)}
            <span class="sep extra"></span>`
        : nothing}
      ${tool("sun", t("Sonnenstand: Tag und Uhrzeit"), () => { this._sun = !this._sun; this._help = false; }, this._sun)}
      ${tool("shade", t("Verschattung und Licht"), () => this._toggleShade(), this._shade.open)}
      ${tool("info", t("Bedienung"), () => { this._help = !this._help; this._sun = false; }, this._help, true)}
      ${this._fullButton("narrow-only extra")}
      <button class="more" title=${t("Mehr")} aria-label=${t("Mehr")} aria-expanded=${String(Boolean(this._more))}
        @click=${() => { this._more = !this._more; }}>${icon("more")}</button>
    </div>`;
  }

  /** The shading panel: compute, colour the modules, the arrays with what they lose, and the map of the chosen one. */
  /** The strings' names, numbered where two would read the same. */
  _stringNames(strings) {
    const names = strings.map((string) => this._stringName(string));
    const seen = new Map();
    return names.map((name) => {
      if (names.filter((other) => other === name).length < 2) return name;
      seen.set(name, (seen.get(name) ?? 0) + 1);
      return `${name} (${seen.get(name)})`;
    });
  }

  /** The strings left out of the monthly yield, one more or one less; null takes all in again. */
  _pickString(key) {
    const off = this._shade.off;
    this._shade = { ...this._shade, off: key === null ? [] : off.includes(key) ? off.filter((other) => other !== key) : [...off, key] };
  }

  /** One part of a string left out or counted again; a whole string left out (from its table row) is taken apart first. */
  _pickPart(key, part) {
    const off = this._shade.off;
    if (off.includes(key)) {
      const other = part === PLANNED_PART ? PRESENT_PART : PLANNED_PART;
      this._shade = { ...this._shade, off: [...off.filter((entry) => entry !== key), `${key}${other}`] };
      return;
    }
    this._pickString(`${key}${part}`);
  }

  _renderShade() {
    const shading = this._shading;
    const state = this._shade;
    const stale = shading && this._shadingKey && shading.key !== this._shadingKey;
    const arrays = shading?.arrays ?? [];
    const chosen = arrays[Math.min(state.array, arrays.length - 1)];
    const names = this._arrayNames(arrays);
    const set = (changes) => { this._shade = { ...this._shade, ...changes }; };
    const windows = state.of === "windows";
    const show = (of) => { if (of !== "rooms") this._leaveInside(); set({ of }); };
    return html`<div class="shade" role="dialog" aria-label=${t("Verschattung und Licht")}>
      <h3><span>${t("Verschattung und Licht")}</span><button class="x" aria-label=${t("Schließen")} @click=${() => set({ open: false })}>${icon("close", 16)}</button></h3>
      <div class="seg text"><button aria-pressed=${String(state.of === "modules")} @click=${() => show("modules")}>${t("PV-Module")}</button>
        <button aria-pressed=${String(windows)} @click=${() => show("windows")}>${t("Fenster")}</button>
        <button aria-pressed=${String(state.of === "rooms")} @click=${() => show("rooms")}>${t("Räume")}</button></div>
      <sf-window-light ?hidden=${!windows} .site=${this._site} .scene=${this._scene} .location=${this._location} @tint=${(event) => { this._windowTint = event.detail; }}></sf-window-light>
      ${state.of === "rooms"
        ? html`<sf-room-light .site=${this._site} .scene=${this._scene} .location=${this._location} .kept=${this._roomLight} .areas=${this._areas} .states=${this._entities}
            @look=${(event) => this._lookIn(event.detail.id, event.detail.floor)}
            @moment=${(event) => { this._day = `${new Date().getFullYear()}-${String(event.detail.month + 1).padStart(2, "0")}-15`; this._preview = event.detail.minute; }}
            @plan=${(event) => { this._leaveInside(); this._editing = true; this._sun = false; this._plan = { ...event.detail, lit: true }; set({ open: false }); }}></sf-room-light>`
        : nothing}
      ${state.of !== "modules" ? nothing : this._renderModuleShade(shading, state, stale, arrays, chosen, names, set)}</div>`;
  }

  /** What shade costs the modules: the button to work it out, the arrays, their months, strings and self-use. */
  _renderModuleShade(shading, state, stale, arrays, chosen, names, set) {
    return html`
      <p>${!shading
        ? t("Noch nicht berechnet. Sunflow schickt von jedem Modul Strahlen zur Sonne, für jeden Stand, den sie im Jahr erreicht, und prüft, was dazwischen steht.")
        : stale
          ? t("Die Szene wurde seit der Berechnung am {date} geändert – neu berechnen.", { date: new Date(shading.computed).toLocaleString(locale(), { dateStyle: "short", timeStyle: "short" }) })
          : t("Berechnet am {date}.", { date: new Date(shading.computed).toLocaleString(locale(), { dateStyle: "short", timeStyle: "short" }) })}</p>
      ${state.busy
        ? html`<progress max="1" .value=${state.progress} aria-label=${t("Berechnung läuft")}></progress>`
        : html`<button class="${shading && !stale ? "secondary" : "primary"} wide" ?disabled=${!this._location} @click=${() => this._computeShading()}>
            ${icon("shade", 16)}${shading ? t("Neu berechnen") : t("Berechnen")}</button>`}
      ${arrays.length
        ? html`
            <label class="check"><input type="checkbox" .checked=${state.tint} @change=${(event) => set({ tint: event.target.checked })} /> ${t("Module einfärben")}</label>
            ${state.tint
              ? html`<div class="seg text">
                  <button aria-pressed=${state.mode !== "moment"} @click=${() => set({ mode: "year" })}>${t("Verlust im Jahr")}</button>
                  <button aria-pressed=${state.mode === "moment"} @click=${() => set({ mode: "moment" })}>${t("Schatten zum Zeitpunkt")}</button>
                </div>
                ${state.mode === "moment" ? this._renderMoment() : nothing}
                <div class="legend"><span>${state.mode === "moment" ? t("frei") : "0 %"}</span>${[0, 25, 50, 75, 100].map((share) => html`<i style="background: ${shadeColor(share / 100)}"></i>`)}
                  <span>${state.mode === "moment" ? t("im Schatten") : t("ab 40 % Verlust")}</span>${state.mode === "moment" ? html`<i style="background: #8d96a0; margin-left: 8px"></i><span>${t("kein direktes Licht")}</span>` : nothing}</div>`
              : nothing}
            <table>
              <thead><tr><th>${t("PV-Feld")}</th><th title=${t("geschätzter Jahresertrag")}>${t("kWh/Jahr")}</th>
                <th title=${t("Verlust an direktem Licht im Mittel der Module")}>${t("Schatten")}</th>
                <th title=${t("Licht vom Himmel (diffus), das Gebäude, Bäume und Gelände den Modulen nehmen, im Mittel")}>${t("Himmel")}</th></tr></thead>
              <tbody>${arrays.map((array, index) => html`<tr class=${array === chosen ? "chosen" : ""} @click=${() => set({ array: index })}>
                <td><button class="link" aria-pressed=${array === chosen}>${names[index]}</button><br />
                  <span class="note">${t("{count} Module", { count: array.modules })}${array.planned ? html` · <b>${t("geplant")}</b>` : nothing}${array.rear_lost
                    ? html` · <span title=${t("Licht der Rückseite (Sonne von hinten und Himmel), das Gebäude, Bäume und Gelände den Modulen nehmen, im Mittel")}>${t("Rückseite {pct} % verschattet", { pct: Math.round(array.rear_lost.reduce((sum, lost) => sum + lost, 0) / array.modules) })}</span>`
                    : nothing}</span></td>
                <td>${(array.yield_kwh ?? null) === null ? "–" : number(array.yield_kwh)}<br /><span class="note">${number(array.kwp ?? 0, 2)} kWp</span></td>
                <td>${Math.round(array.lost.reduce((sum, lost) => sum + lost, 0) / array.modules)} %<br /><span class="note" title=${t("das am stärksten verschattete Modul")}>${t("max. {pct} %", { pct: Math.max(...array.lost) })}</span></td>
                <td>${array.sky_lost ? `${Math.round(array.sky_lost.reduce((sum, lost) => sum + lost, 0) / array.modules)} %` : "–"}</td></tr>`)}</tbody>
              <tfoot>${[[t("vorhanden"), false], [t("geplant"), true]].map(([label, planned]) => {
                const part = arrays.filter((array) => Boolean(array.planned) === planned);
                return part.length && arrays.some((array) => array.planned)
                  ? html`<tr><td>${label}</td><td>${number(part.reduce((sum, array) => sum + (array.yield_kwh ?? 0), 0))}<br />
                      <span class="note">${number(part.reduce((sum, array) => sum + (array.kwp ?? 0), 0), 2)} kWp</span></td><td></td><td></td></tr>`
                  : nothing;
              })}
                <tr><td>${t("zusammen")}</td><td>${number(arrays.reduce((sum, array) => sum + (array.yield_kwh ?? 0), 0))}<br />
                  <span class="note">${number(arrays.reduce((sum, array) => sum + (array.kwp ?? 0), 0), 2)} kWp</span></td><td></td><td></td></tr></tfoot>
            </table>
            <p>${shading.yield_source === "pvgis"
              ? t("kWh/Jahr ist eine Schätzung aus den Klimadaten des Standorts: der Ertrag je kWp für Richtung und Neigung jedes Felds (eine optimale Anlage liefert hier {specific} kWh je kWp), abzüglich dessen, was der Schatten seine Strings kostet. Geplante Felder zählen mit, so lässt sich eine Anlage vor dem Kauf durchspielen.", { specific: number(shading.specific_yield ?? 0) })
              : t("kWh/Jahr ist eine grobe Schätzung: {specific} kWh je kWp für eine optimal ausgerichtete Anlage hier (unter „Standort“ änderbar), umgerechnet auf Richtung und Neigung jedes Felds, abzüglich dessen, was der Schatten seine Strings kostet. Geplante Felder zählen mit, so lässt sich eine Anlage vor dem Kauf durchspielen.", { specific: number(shading.specific_yield ?? 0) })}</p>
            <p class="caveat">${t("Alle Werte hier sind Näherungen aus einem vereinfachten Modell, keine zugesagten Erträge oder Einsparungen. Vor einem Kauf ersetzen sie weder ein Ertragsgutachten noch das Angebot eines Fachbetriebs.")}</p>
            ${this._renderMonths(arrays, shading.strings ?? [])}
            ${this._renderSelfUse(shading)}
            ${this._renderLosses(shading)}
            ${shading.yield_source === "pvgis" ? html`<p>${t("Daten und Berechnungen auf Basis von PVGIS – © Europäische Union, Joint Research Centre.")}</p>` : nothing}
            <p>${t("Schatten: der Anteil des direkten Sonnenlichts eines Jahres bei klarem Himmel, der die Module nicht erreicht (Laub von Mai bis Oktober).")}</p>
            ${shading.strings?.length ? this._renderStrings(shading.strings) : nothing}
            ${chosen ? this._renderShadeMaps(shading, chosen, state, set) : nothing}`
        : shading
          ? html`<p>${t("Die Szene hat keine PV-Felder.")}</p>`
          : nothing}
      ${this._location ? nothing : html`<div class="alert warn">${t("Ohne Standort ist der Lauf der Sonne unbekannt: unter „Standort (GPS)“ eintragen.")}</div>`}
    `;
  }

  /**
   * Self-use and what it saves a year, against the consumption measured over the last year: the present
   * arrays, and with the planned ones where there are any; a battery's size and the plant's cost to try.
   */
  _renderSelfUse(shading) {
    const usage = this._usage;
    if (!shading.profile || !usage?.load_kwh) return nothing;
    if (usage.load_kwh.some((month) => !month)) {
      return html`<p class="note">${t("Eigenverbrauch: Dafür braucht Sunflow den gemessenen Verbrauch aus jedem Monat des letzten Jahres; es fehlen noch Monate.")}</p>`;
    }
    const arrays = shading.arrays ?? [];
    const measuredKwh = (this._live?.batteries ?? []).reduce((sum, battery) => sum + (battery.capacity_wh ?? 0), 0) / 1000;
    const battery = this._tryBattery ?? Math.round(measuredKwh * 10) / 10;
    const present = selfUse(arrays.filter((array) => !array.planned), shading.profile, usage, battery);
    const planned = arrays.some((array) => array.planned) ? selfUse(arrays, shading.profile, usage, battery) : null;
    if (!present) return nothing;
    const columns = planned ? [[t("vorhanden"), present], [t("mit geplanten"), planned]] : [[t("im Jahr"), present]];
    const kwh = (value) => `${number(value)} kWh`;
    const rows = [
      [t("Erzeugung"), (r) => kwh(r.yield)],
      [t("selbst verbraucht"), (r) => `${kwh(r.self)} (${r.self_pct} %)`],
      [t("eingespeist"), (r) => kwh(r.export)],
      [t("aus dem Netz"), (r) => kwh(r.import)],
      [t("Autarkie"), (r) => `${r.autarky_pct} %`],
      [t("Ersparnis"), (r) => (r.saved_eur === null ? "–" : `${number(r.saved_eur)} €`)],
    ];
    const cost = this._site?.plant_cost_eur ?? null;
    // With planned arrays the cost is theirs, paid back by what they add; else the whole plant's
    const gain = planned && planned.saved_eur !== null && present.saved_eur !== null ? planned.saved_eur - present.saved_eur : present.saved_eur;
    const payback = cost && gain > 0 ? cost / gain : null;
    return html`<h4>${t("Eigenverbrauch und Ersparnis")}</h4>
      <table class="selfuse">
        <thead><tr><th></th>${columns.map(([label]) => html`<th>${label}</th>`)}</tr></thead>
        <tbody>${rows.map(([label, show]) => html`<tr><td>${label}</td>${columns.map(([, result]) => html`<td>${show(result)}</td>`)}</tr>`)}</tbody>
      </table>
      <div class="selfuse-inputs">
        <label>${t("Speicher")} <input type="number" min="0" max="100" step="0.5" .value=${String(battery)}
          @change=${(event) => { this._tryBattery = event.target.value === "" ? null : Math.max(Number(event.target.value), 0); this.requestUpdate(); }} /> kWh</label>
        <label>${planned ? t("Kosten der geplanten Felder") : t("Kosten der Anlage")} <input type="number" min="0" step="100" .value=${cost === null ? "" : String(cost)}
          @change=${(event) => this._change((site) => { site.plant_cost_eur = event.target.value === "" ? null : Number(event.target.value); })} /> €</label>
      </div>
      ${payback ? html`<p>${t("Rechnet sich nach etwa {years} Jahren – bei gleichbleibenden Preisen und gleichem Verbrauch, ohne Wartung, Zinsen und Alterung des Speichers.", { years: number(payback, 1) })}</p>` : nothing}
      ${this._renderBatterySize(arrays, shading, usage)}
      <p class="note">${t("Grob: ein mittlerer Tag je Monat, Stunde für Stunde gegen deinen gemessenen Verbrauch des letzten Jahres; ein Speicher nimmt den Überschuss bis zu 90 % seiner Größe auf. Preise: der mittlere Bezugspreis ({import}) und die Einspeisevergütung ({feed}).", {
        import: usage.import_eur === null || usage.import_eur === undefined ? "–" : `${number(usage.import_eur * 100, 1)} ct/kWh`,
        feed: usage.feed_in_eur === null || usage.feed_in_eur === undefined ? "–" : `${number(usage.feed_in_eur * 100, 1)} ct/kWh`,
      })}</p>`;
  }

  /**
   * How large a battery pays: the savings for sizes up to 20 kWh, and up to where each further kWh still saves
   * BATTERY_WORTH a year (a battery's price per kWh spread over its life, roughly).
   */
  _renderBatterySize(arrays, shading, usage) {
    if (usage.import_eur === null || usage.import_eur === undefined) return nothing;
    const saved = Array.from({ length: 21 }, (_, kwh) => selfUse(arrays, shading.profile, usage, kwh)?.saved_eur ?? 0);
    let worth = 0;
    while (worth < 20 && saved[worth + 1] - saved[worth] >= BATTERY_WORTH) worth += 1;
    return html`<p>${worth
      ? t("Speicher: Bis etwa {kwh} kWh spart jede weitere kWh mindestens {eur} € im Jahr (zusammen {total} € mehr als ohne); darüber weniger.", { kwh: worth, eur: BATTERY_WORTH, total: number(saved[worth] - saved[0]) })
      : t("Speicher: Schon die erste kWh spart weniger als {eur} € im Jahr.", { eur: BATTERY_WORTH })}</p>`;
  }

  /** The estimated yield of all arrays month by month, as bars (planned ones on top of the present ones). */
  _renderMonths(arrays, strings) {
    if (this._shade.per_kwp) return this._renderMonthsPerKwp(arrays);
    // A shading computed before the strings had their months only shows the sum
    const pickable = strings.length > 1 && strings.every((string) => string.monthly_kwh);
    // Strings left out by a click on their name; with none left out the arrays give the sum of all
    const off = this._shade.off;
    // A string with present and planned modules gets a chip for each part, either one shown alone
    const mixed = (string) => string.monthly_planned_kwh?.some((kwh, month) => kwh > 0 && string.monthly_kwh[month] > kwh);
    const counts = (string, part) => !off.includes(string.string) && !off.includes(`${string.string}${part}`);
    const [presentOf, plannedOf] = [(string) => (counts(string, PRESENT_PART) ? 1 : 0), (string) => (counts(string, PLANNED_PART) ? 1 : 0)];
    const left = pickable && off.length ? strings.filter((string) => presentOf(string) || plannedOf(string)) : null;
    const picked = left ?? [];
    const months = (value) => Array.from({ length: 12 }, (_, month) => value(month));
    const total = (items, value) => items.reduce((sum, item) => sum + value(item), 0);
    const ofArrays = (wanted) => months((month) => total(arrays.filter((array) => Boolean(array.planned) === wanted && array.monthly_kwh), (array) => array.monthly_kwh[month]));
    const plannedIn = (string, month) => string.monthly_planned_kwh?.[month] ?? 0;
    const planned = left ? months((month) => total(picked, (string) => plannedIn(string, month) * plannedOf(string))) : ofArrays(true);
    const present = left ? months((month) => total(picked, (string) => Math.max(string.monthly_kwh[month] - plannedIn(string, month), 0) * presentOf(string))) : ofArrays(false);
    const top = Math.max(...present.map((value, month) => value + planned[month]));
    if (!top && !left) return nothing;
    const stringNames = this._stringNames(strings);
    const names = Array.from({ length: 12 }, (_, month) => new Date(2026, month, 15).toLocaleString(locale(), { month: "short" }));
    const [width, height, bar] = [300, 90, 16];
    const y = (kwh) => (top ? (kwh / top) * (height - 14) : 0);
    const shown = this._shade.month;
    const show = (month) => { if (this._shade.month !== month) this._shade = { ...this._shade, month }; };
    const value = (month) => (planned[month]
      ? t("{month}: {kwh} kWh, davon {planned} kWh geplant", { month: names[month], kwh: number(present[month] + planned[month]), planned: number(planned[month]) })
      : `${names[month]}: ${number(present[month])} kWh`);
    // Shifted by the same share of its own width, the tip never reaches beyond the sides
    const along = ((shown ?? 0) + 0.5) / 0.12;
    return html`<figure class="months" aria-label=${t("Geschätzter Ertrag je Monat")}>
      <figcaption>${t("Geschätzter Ertrag je Monat (bis {top} kWh)", { top: number(top) })}${this._renderMonthsSwitch(arrays)}</figcaption>
      ${pickable
        ? html`<div class="picks" role="group" aria-label=${t("Strings auswählen")}>
            <button aria-pressed=${!left} @click=${() => this._pickString(null)}>${t("Alle")}</button>
            ${strings.map((string, index) => (mixed(string)
              ? html`<button aria-pressed=${counts(string, PRESENT_PART)} title=${t("Nur die vorhandenen Module weglassen oder wieder mitzählen")}
                  @click=${() => this._pickPart(string.string, PRESENT_PART)}>${t("{name} · vorhanden", { name: stringNames[index] })}</button>
                <button aria-pressed=${counts(string, PLANNED_PART)} title=${t("Nur die geplanten Module weglassen oder wieder mitzählen")}
                  @click=${() => this._pickPart(string.string, PLANNED_PART)}>${t("{name} · geplant", { name: stringNames[index] })}</button>`
              : html`<button aria-pressed=${!off.includes(string.string)} title=${t("Weglassen oder wieder mitzählen")}
                  @click=${() => this._pickString(string.string)}>${stringNames[index]}</button>`))}</div>
            <p>${left
              ? off.some((entry) => entry.endsWith(PRESENT_PART) || entry.endsWith(PLANNED_PART))
                ? t("Auswahl: zusammen {kwh} kWh im Jahr", { kwh: number(total([...present, ...planned], (value) => value)) })
                : t("{count} von {total} Strings: zusammen {kwh} kWh im Jahr", { count: picked.length, total: strings.length, kwh: number(total([...present, ...planned], (value) => value)) })
              : t("Alle Strings: zusammen {kwh} kWh im Jahr", { kwh: number(total([...present, ...planned], (value) => value)) })}</p>`
        : strings.length > 1 ? html`<p>${t("Für die Auswahl einzelner Strings einmal neu berechnen.")}</p>` : nothing}
      <div class="plot" @pointerleave=${() => show(null)}><svg viewBox="0 0 ${width} ${height + 14}" role="img">
        <line x1="0" x2=${width} y1=${height} y2=${height} class="axis"></line>
        ${names.map((name, month) => {
          const x = month * (width / 12) + (width / 12 - bar) / 2;
          const [a, b] = [y(present[month]), y(planned[month])];
          return svg`<g class=${month === shown ? "now" : ""} aria-label=${value(month)} @pointerenter=${() => show(month)} @click=${() => show(month)}>
            <rect class="hit" x=${month * (width / 12)} y="0" width=${width / 12} height=${height + 14}></rect>
            <rect class="present" x=${x} y=${height - a} width=${bar} height=${Math.max(a, 0)} rx="2"></rect>
            ${b ? svg`<rect class="planned" x=${x} y=${height - a - b - (a ? 2 : 0)} width=${bar} height=${b} rx="2"></rect>` : nothing}
            <text x=${x + bar / 2} y=${height + 11}>${name.slice(0, 1)}</text></g>`;
        })}
      </svg>
      ${shown === null ? nothing : html`<div class="tip" style="left: ${along}%; transform: translateX(-${along}%)">${value(shown)}</div>`}</div>
      ${planned.some(Boolean) ? html`<div class="legend"><i class="present"></i>${t("vorhanden")}<i class="planned"></i>${t("geplant")}</div>` : nothing}
    </figure>`;
  }

  /** The switch between the months' sum and their yield per kWp of each array; only with two arrays or more to compare. */
  _renderMonthsSwitch(arrays) {
    if (arrays.filter((array) => array.monthly_kwh && array.kwp).length < 2) return nothing;
    const per = this._shade.per_kwp;
    const set = (value) => { this._shade = { ...this._shade, per_kwp: value, month: null }; };
    return html`<span class="switch" role="group" aria-label=${t("Darstellung")}>
      <button aria-pressed=${!per} @click=${() => set(false)}>${t("Summe")}</button>
      <button aria-pressed=${per} @click=${() => set(true)}>${t("je kWp")}</button></span>`;
  }

  /** The yield of each array month by month per kWp, one line each: to compare tilts and directions. */
  _renderMonthsPerKwp(arrays) {
    const keyOf = (array) => `${array.object}/${array.wing ?? ""}/${array.index}`;
    const names = this._arrayNames(arrays);
    // Each array keeps its colour by its place in the list, whatever is shown; past the palette it stays grey
    const all = arrays.map((array, at) => ({ array, name: names[at], key: keyOf(array), colour: at < MONTH_COLOURS ? `var(--sf-series-${at + 1})` : "var(--sf-series-neutral)" }))
      .filter(({ array }) => array.monthly_kwh && array.kwp);
    const hidden = this._shade.hidden;
    const shown = all.filter(({ key }) => !hidden.includes(key));
    const per = ({ array }, month) => array.monthly_kwh[month] / array.kwp;
    const top = Math.max(...shown.flatMap((line) => Array.from({ length: 12 }, (_, month) => per(line, month))), 0);
    const months = Array.from({ length: 12 }, (_, month) => new Date(2026, month, 15).toLocaleString(locale(), { month: "short" }));
    const [width, height] = [300, 90];
    const x = (month) => month * (width / 12) + width / 24;
    const y = (value) => height - (top ? (value / top) * (height - 14) : 0);
    const month = this._shade.month;
    const show = (value) => { if (this._shade.month !== value) this._shade = { ...this._shade, month: value }; };
    const toggle = (key) => { this._shade = { ...this._shade, hidden: hidden.includes(key) ? hidden.filter((other) => other !== key) : [...hidden, key] }; };
    return html`<figure class="months" aria-label=${t("Geschätzter Ertrag je Monat und kWp")}>
      <figcaption>${t("Geschätzter Ertrag je Monat und kWp (bis {top} kWh/kWp)", { top: number(top) })}${this._renderMonthsSwitch(arrays)}</figcaption>
      <div class="picks" role="group" aria-label=${t("Felder auswählen")}>
        ${all.map(({ key, name, colour, array }) => html`<button aria-pressed=${!hidden.includes(key)} title=${t("Zeigen oder ausblenden")} @click=${() => toggle(key)}>
          <i class="swatch" style="background: ${colour}"></i>${name} · ${t("{kwh} kWh/kWp im Jahr", { kwh: number(array.yield_kwh / array.kwp) })}</button>`)}</div>
      <div class="plot" @pointerleave=${() => show(null)}><svg viewBox="0 0 ${width} ${height + 14}" role="img">
        <line x1="0" x2=${width} y1=${height} y2=${height} class="axis"></line>
        ${months.map((name, at) => svg`<g class=${at === month ? "now" : ""} @pointerenter=${() => show(at)} @click=${() => show(at)}>
          <rect class="hit" x=${at * (width / 12)} y="0" width=${width / 12} height=${height + 14}></rect>
          <text x=${x(at)} y=${height + 11}>${name.slice(0, 1)}</text></g>`)}
        ${shown.map((line) => svg`<polyline class="line" style="stroke: ${line.colour}"
          points=${months.map((_, at) => `${x(at)},${y(per(line, at))}`).join(" ")}></polyline>
          ${month === null ? nothing : svg`<circle class="dot" cx=${x(month)} cy=${y(per(line, month))} r="3" style="fill: ${line.colour}"></circle>`}`)}
      </svg>
      </div>
      ${!shown.length ? nothing : month === null
        ? html`<p class="readout">${t("Für die Werte auf einen Monat zeigen.")}</p>`
        : html`<ul class="readout"><li><b>${t("{month}, kWh/kWp", { month: months[month] })}</b></li>
          ${[...shown].sort((one, other) => per(other, month) - per(one, month)).map((line) => html`<li>
            <i class="swatch" style="background: ${line.colour}"></i>${line.name}<span>${number(per(line, month), 1)}</span></li>`)}</ul>`}
    </figure>`;
  }

  /** Other sizes of an inverter and what they would cut off, with the smallest that loses under one percent. */
  _renderSizes(inverter) {
    const sizes = inverter.sizes ?? [];
    if (!sizes.length) return nothing;
    const enough = sizes.find(([, pct]) => pct < 1);
    return html`<br /><span class="note">${t("Andere Größen: {sizes}.", { sizes: sizes.map(([kw, pct]) => `${number(kw, 1)} kW ${number(pct, 1)} %`).join(" · ") })}
      ${enough ? t("Unter 1 % Kappung ab etwa {kw} kW.", { kw: number(enough[0], 1) }) : nothing}</span>`;
  }

  /** What the inverters cut off at their AC limit and what the modules' age costs, already taken from kWh/Jahr. */
  _renderLosses(shading) {
    const aged = (shading.arrays ?? []).reduce((sum, array) => sum + (array.aged_kwh ?? 0), 0);
    const inverters = shading.inverters ?? [];
    if (!aged && !inverters.length) return nothing;
    const name = (inverter) => this._site?.objects?.find((object) => object.id === inverter.object)?.name ?? t("Wechselrichter");
    return html`<ul class="losses">
      ${inverters.map((inverter) => html`<li>${t("{name}: {dc} kWp an {ac} kW (Verhältnis {ratio}) – Kappung etwa {kwh} kWh im Jahr ({pct} %)", {
        name: name(inverter), dc: number(inverter.dc_kwp, 2), ac: number(inverter.ac_kw, 1), ratio: number(inverter.dc_kwp / inverter.ac_kw, 2),
        kwh: number(inverter.clipped_kwh), pct: number(inverter.clipped_pct, 1),
      })}${this._renderSizes(inverter)}</li>`)}
      ${aged ? html`<li>${t("Alterung der Module seit ihrem Einbau: etwa {kwh} kWh im Jahr weniger", { kwh: number(aged) })}</li>` : nothing}
    </ul>
    <p class="note">${t("Schon von kWh/Jahr abgezogen. Die Kappung ist grob geschätzt: über ein Jahr mit klarem Himmel, angerechnet nach dem Anteil direkten Lichts.")}</p>`;
  }

  /** The moment the modules' shade is shown for, with the way to choose another. */
  _renderMoment() {
    const moment = this._previewMoment() ?? new Date();
    const place = this._location;
    const sun = place ? sunPosition(moment, place.latitude, place.longitude) : null;
    const when = moment.toLocaleString(locale(), { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
    return html`<p>${!sun
      ? t("Ohne Standort ist der Sonnenstand unbekannt.")
      : sun.elevation > 0
        ? t("{when}: Sonne {elevation}° hoch in Richtung {azimuth}°.", { when, elevation: Math.round(sun.elevation), azimuth: Math.round(sun.azimuth) })
        : t("{when}: die Sonne steht unter dem Horizont.", { when })}
      <button class="link under" @click=${() => { this._sun = true; this._help = false; }}>${t("Tag und Uhrzeit wählen")}</button></p>`;
  }

  /** Per string what shade costs it over a clear year: by the light alone, as wired, without and with optimizers everywhere. */
  _renderStrings(strings) {
    const names = this._stringNames(strings);
    const pickable = strings.length > 1 && strings.every((string) => string.monthly_kwh);
    const picked = (string) => pickable && this._shade.off.includes(string.string);
    return html`
      <h4>${t("Strings: Ertrag und Verlust durch Schatten")}</h4>
      <table>
        <thead><tr><th>${t("String")}</th><th title=${t("geschätzter Jahresertrag")}>${t("kWh/Jahr")}</th>
          <th title=${t("wenn die Leistung nur dem Licht auf jedem Modul folgte")}>${t("Licht")}</th>
          <th title=${t("wie der String verschaltet ist")}>${t("so")}</th><th>${t("ohne Opt.")}</th><th>${t("mit Opt.")}</th></tr></thead>
        <tbody>${strings.map((string, index) => html`<tr class=${picked(string) ? "left-out" : ""} @click=${() => { if (pickable) this._pickString(string.string); }}>
          <td>${pickable
            ? html`<button class="link" aria-pressed=${!picked(string)} title=${t("Im Ertrag je Monat weglassen oder wieder mitzählen")}>${names[index]}</button>`
            : names[index]}<br /><span class="note">${string.optimizers
            ? t("{modules} Module, {optimizers} mit Optimierer", { modules: string.modules, optimizers: string.optimizers })
            : t("{modules} Module in Reihe", { modules: string.modules })}${string.lost_mismatch
              ? html`<br /><b>${t("verschiedene Modultypen: −{percent} %", { percent: number(string.lost_mismatch, 1) })}</b>` : nothing}</span></td>
          <td>${(string.yield_kwh ?? null) === null ? "–" : number(string.yield_kwh)}${(string.kwp ?? null) === null ? nothing : html`<br /><span class="note">${number(string.kwp, 2)} kWp</span>`}</td>
          <td>${string.lost_light} %</td><td><b>${string.lost_wired} %</b></td><td>${string.lost_series} %</td><td>${string.lost_optimized} %</td></tr>`)}</tbody>
      </table>
      <p>${t("kWh/Jahr: der Teil des Ertrags der Felder, den die Module des Strings liefern, so wie er verschaltet und verschattet ist; ein String kann über mehrere Felder gehen.")}</p>
      ${strings.some((string) => string.lost_mismatch)
        ? html`<p>${t("Verschiedene Modultypen: Ein String führt überall denselben Strom. Module, die mehr könnten, werden gebremst; schwächere überbrückt ihre Bypass-Diode, wenn das mehr bringt. Der Verlust gilt bei jedem Licht und ist in „so“ und in kWh/Jahr enthalten. Gerechnet mit dem Strom im Arbeitspunkt jedes Moduls (Impp), ohne Angabe geschätzt aus Leistung und Größe.")}</p>`
        : nothing}
      <p>${t("Verlust bei klarem Himmel über das Jahr. „Licht“: wenn die Leistung nur dem Licht auf jedem Modul folgte. „so“: wie der String verschaltet ist – in Reihe bremst das schwächste Zellfeld alle, bis seine Bypass-Diode es überbrückt; Module mit Optimierer sind davon frei. Daneben derselbe String ganz ohne Optimierer und mit einem an jedem Modul.")}</p>`;
  }

  /** The sun's day and time for the scene: any day of the year, the time of day, a run through the day. */
  _renderSunPanel() {
    const moment = this._previewMoment() ?? new Date();
    const place = this._location;
    const minutes = moment.getHours() * 60 + moment.getMinutes();
    const iso = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    const sun = place ? sunPosition(moment, place.latitude, place.longitude) : null;
    const { rise, set } = place ? sunTimes(moment, place.latitude, place.longitude) : {};
    const clock = (time) => time.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const days = [["03-20", t("20. März")], ["06-21", t("21. Juni")], ["09-23", t("23. September")], ["12-21", t("21. Dezember")]];
    const stop = () => { if (this._playing) this._togglePlay(); };
    return html`<div class="sunpanel" role="dialog" aria-label=${t("Sonnenstand")}>
      <h3><span>${t("Sonnenstand")}</span><button class="x" aria-label=${t("Schließen")} @click=${() => { this._sun = false; }}>${icon("close", 16)}</button></h3>
      <div class="row">
        <label class="field"><span>${t("Tag")}</span>
          <input type="date" .value=${iso(moment)} @change=${(event) => { this._day = event.target.value || null; }} /></label>
        <div class="chips">${days.map(([day, label]) => html`<button class="chip" aria-pressed=${this._day?.endsWith(day) ?? false}
          @click=${() => { this._day = `${moment.getFullYear()}-${day}`; }}>${label}</button>`)}</div>
      </div>
      <label class="field"><span>${t("Uhrzeit: {time}", { time: clock(moment) })}</span>
        <input type="range" min="0" max="1439" step="10" .value=${String(minutes)} @input=${(event) => { stop(); this._preview = Number(event.target.value); }} /></label>
      <div class="row">
        <button class="secondary" @click=${() => this._togglePlay()}>${icon(this._playing ? "pause" : "play", 16)}${this._playing ? t("Anhalten") : t("Tag abspielen")}</button>
        <button class="secondary" ?disabled=${this._preview === null && this._day === null} @click=${() => { stop(); this._preview = null; this._day = null; }}>${t("Zurück zu jetzt")}</button>
      </div>
      <p>${!sun
        ? t("Ohne Standort ist der Sonnenstand unbekannt.")
        : html`${sun.elevation > 0
          ? t("Sonne {elevation}° hoch in Richtung {azimuth}°.", { elevation: Math.round(sun.elevation), azimuth: Math.round(sun.azimuth) })
          : t("Die Sonne steht unter dem Horizont.")}
          ${rise && set ? t("Aufgang {rise} · Untergang {set}", { rise: clock(rise), set: clock(set) }) : nothing}`}
        <br />${t("Schatten, Licht und das Laub der Bäume folgen dem gewählten Tag; gespeichert wird er nicht.")}</p>
    </div>`;
  }

  /** The chosen array's light by the sun's place, from the model with and without leaves, and beside it what was learned for its plane. */
  _renderShadeMaps(shading, array, state, set) {
    const light = arrayLight(array, state.leaves);
    const model = shading.cells.map(([elevation, azimuth], at) => ({
      elevation: elevation * ELEVATION_STEP, azimuth: azimuth * AZIMUTH_STEP, shade: light[at] === null ? null : 1 - light[at],
      title: light[at] === null
        ? t("{elevation}° hoch, {azimuth}°: die Sonne steht hinter den Modulen", { elevation: elevation * ELEVATION_STEP, azimuth: azimuth * AZIMUTH_STEP })
        : t("{elevation}° hoch, {azimuth}°: {share} des direkten Lichts kommt an", { elevation: elevation * ELEVATION_STEP, azimuth: azimuth * AZIMUTH_STEP, share: `${Math.round(light[at] * 100)} %` }),
    }));
    const correction = this._learned?.find((plane) => plane.key === array.plane)?.correction;
    const usual = correction?.clear > 0 ? correction.clear : 1;
    // Learned: what the plane delivers of the forecast under a clear sky, against its usual share; half of it or less counts as full shade
    const learned = (correction?.cells ?? []).map((cell) => ({
      elevation: cell.elevation, azimuth: cell.azimuth, shade: Math.min(Math.max((1 - cell.factor / usual) / 0.5, 0), 1),
      title: t("{elevation}° hoch, {azimuth}°: {factor} der Prognose", { elevation: cell.elevation, azimuth: cell.azimuth, factor: `${Math.round(cell.factor * 100)} %` }),
    }));
    return html`
      <h4>${this._arrayName(array)}</h4>
      <div class="seg text">
        <button aria-pressed=${state.leaves} @click=${() => set({ leaves: true })}>${t("mit Laub")}</button>
        <button aria-pressed=${!state.leaves} @click=${() => set({ leaves: false })}>${t("ohne Laub")}</button>
      </div>
      <h5>${t("Modell: Schatten nach Sonnenstand")}</h5>
      ${this._cellMap(model, t("Schattenanteil der Module je Sonnenhöhe und -richtung, aus der Szene berechnet"), this._sunMarker())}
      <div class="legend"><span>${t("frei")}</span>${[0, 25, 50, 75, 100].map((shade) => html`<i title=${`${shade} %`} style="background: color-mix(in oklab, var(--sf-shade-low) ${shade}%, var(--sf-subtle))"></i>`)}
        <span>${t("im Schatten")}</span><i class="behind"></i><span>${t("Sonne hinter den Modulen")}</span></div>
      ${learned.length
        ? html`<h5>${t("Gelernt aus den Messwerten dieser Prognosefläche")}</h5>
            ${this._cellMap(learned, t("Minderertrag gegenüber der Prognose bei klarem Himmel je Sonnenhöhe und -richtung, aus Messwerten gelernt"))}
            <p>${t("Kräftig, wo die Fläche bei klarem Himmel deutlich weniger liefert als üblich. Liegen die kräftigen Felder dort, wo das Modell Schatten zeigt, passt die Szene; sonst fehlt ein Schattenwerfer oder er steht anders.")}</p>`
        : array.plane
          ? html`<p>${t("Für diese Prognosefläche hat Sunflow noch keine Korrektur nach Sonnenstand gelernt, mit der sich das Modell vergleichen ließe.")}</p>`
          : html`<p>${t("Das PV-Feld gehört zu keiner Prognosefläche; ein Vergleich mit Messwerten braucht die Zuordnung.")}</p>`}`;
  }

  /** The sun's cell at the moment the scene shows, as degrees of its lower edges; null below the horizon. */
  _sunMarker() {
    const place = this._location;
    const cell = place ? sunCell(this._previewMoment() ?? new Date(), place.latitude, place.longitude) : null;
    return cell ? { elevation: cell.elevation * ELEVATION_STEP, azimuth: cell.azimuth * AZIMUTH_STEP } : null;
  }

  /** A map over the sky: to the right the sun's direction, upwards its height; each cell as dark as its shade (null: hatched). */
  _cellMap(cells, label, marker = null) {
    if (!cells.length) return nothing;
    const size = 12;
    const left = 26;
    const minA = Math.min(...cells.map((cell) => cell.azimuth));
    const maxA = Math.max(...cells.map((cell) => cell.azimuth)) + AZIMUTH_STEP;
    const maxE = Math.max(...cells.map((cell) => cell.elevation)) + ELEVATION_STEP;
    const width = left + ((maxA - minA) / AZIMUTH_STEP) * size + 8;
    const height = (maxE / ELEVATION_STEP) * size + 16;
    const x = (azimuth) => left + ((azimuth - minA) / AZIMUTH_STEP) * size;
    const y = (elevation) => ((maxE - elevation - ELEVATION_STEP) / ELEVATION_STEP) * size;
    const winds = [[90, t("O")], [135, t("SO")], [180, t("S")], [225, t("SW")], [270, t("W")]].filter(([azimuth]) => azimuth >= minA && azimuth <= maxA);
    return html`<svg class="map" viewBox="0 0 ${width} ${height}" width=${width} height=${height} role="img" aria-label=${label}>
      <defs><pattern id="behind" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="4" height="4" fill="var(--sf-neutral-bg)"></rect><line x1="0" y1="0" x2="0" y2="4" stroke="var(--sf-border-strong)" stroke-width="1.5"></line></pattern></defs>
      ${cells.map((cell) => svg`<rect x=${x(cell.azimuth) + 1} y=${y(cell.elevation) + 1} width=${size - 2} height=${size - 2} rx="2"
        fill=${cell.shade === null ? "url(#behind)" : `color-mix(in oklab, var(--sf-shade-low) ${Math.round(cell.shade * 100)}%, var(--sf-subtle))`}><title>${cell.title}</title></rect>`)}
      ${marker && marker.azimuth >= minA && marker.azimuth < maxA && marker.elevation < maxE
        ? svg`<rect class="now" x=${x(marker.azimuth)} y=${y(marker.elevation)} width=${size} height=${size} rx="3"><title>${t("Sonnenstand zum gewählten Zeitpunkt")}</title></rect>`
        : nothing}
      ${[0, 20, 40, 60].filter((elevation) => elevation < maxE).map((elevation) => svg`<text x=${left - 4} y=${y(elevation) + size - 2} text-anchor="end">${elevation}°</text>`)}
      ${winds.map(([azimuth, wind]) => svg`<text x=${x(azimuth)} y=${height - 3} text-anchor="middle">${wind}</text>`)}
    </svg>`;
  }

  _renderHelp() {
    const view = [
      t("Ziehen auf leerer Fläche oder einem nicht ausgewählten Objekt verschiebt die Ansicht, die rechte Maustaste dreht und neigt sie, das Mausrad oder zwei Finger zoomen. Zwei Finger drehen die Ansicht, gemeinsam hoch oder runter geschoben neigen sie sie."),
    ];
    const editing = [
      t("Links ein Symbol wählen und in die Szene klicken: das Objekt steht dort."),
      t("Ein Objekt anklicken wählt es aus; ist es ausgewählt, verschiebt ziehen es. Die gelben Punkte an seinen Kanten ziehen die Größe, der weiße Punkt davor dreht es."),
      t("Ein zweiter Klick auf ein Fenster, eine Tür, ein PV-Feld, einen Dachaufbau oder einen Anbau wählt dieses Teil und zeigt seine Einstellungen; Esc führt zurück zum ganzen Haus."),
      t("Pfeiltasten schieben um 25 cm (mit Umschalt um 1 m), Strg+D dupliziert, Entf löscht."),
      t("Strg+Z nimmt zurück, Strg+Y wiederholt. Beim Ziehen rastet Strg auf ein Zehntel des Rasters, Alt setzt frei, Esc bricht ab."),
    ];
    return html`<div class="help" role="dialog" aria-label=${t("Bedienung")}>
      <ul>${[...(this._editing ? editing : []), ...view].map((line) => html`<li>${line}</li>`)}</ul>
    </div>`;
  }
}

customElements.define("sunflow-site", SunflowSite);
