import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import { floorShort, toldApart } from "./facade-editor.js";
import { UNLIT, litBuildings } from "./window-light.js";
import { LEVELS, level } from "../lib/site/daylight.js";
import { icon } from "../lib/site/icons.js";
import { BASEMENT, floorsOf } from "../lib/site/openings.js";
import { BRIGHTNESS_SCALE, brightnessColor } from "../lib/site/palette.js";
import { FROM_HOUR, MINUTE, SLOTS, momentAt } from "../lib/site/room-light.js";
import { innerAt, innerWalls, isOpen, isPlanned, planOf, shellOf } from "../lib/site/rooms.js";
import { shuttersNow } from "../lib/site/room-states.js";
import { AWNING, PLANNED, awningsIn, caseIn } from "../lib/site/window-light.js";
import { uiSheet } from "../lib/ui.js";
import { locale, t } from "../lib/i18n.js";

const WORDS = [t("dunkel"), t("gedämpft"), t("hell"), t("sehr hell")];
const MEANING = [
  t("An trüben Tagen brauchst du hier auch mittags Licht. Für Flur, Bad oder Abstellraum ist das normal."),
  t("Zum Schlafen und Durchgehen reicht es. Zum Lesen und Arbeiten brauchst du an trüben Tagen Licht, außer direkt am Fenster."),
  t("Tagsüber geht es meist ohne Lampe. Zum Lesen ist der Platz am Fenster richtig."),
  t("Auch an trüben Tagen reicht das Licht fast überall im Raum. Zum Lesen sitzt du auch ein Stück vom Fenster weg noch gut."),
];
// How much of its light a room keeps, from the most to the least: from here on it is this much darker
const LESS = [
  { from: 0.9, text: null },
  { from: 0.8, text: (rooms) => t("Mit den geplanten Modulen kaum merklich dunkler: {rooms}", { rooms }) },
  { from: 0.6, text: (rooms) => t("Mit den geplanten Modulen merklich dunkler: {rooms}", { rooms }) },
  { from: 0.35, text: (rooms) => t("Mit den geplanten Modulen deutlich dunkler: {rooms}", { rooms }) },
  { from: -1, text: (rooms) => t("Mit den geplanten Modulen viel dunkler: {rooms}", { rooms }) },
];
// What is inside and how the walls are counts here, unlike for the windows alone
const COUNTS = new Set(["plans", "inner_wall", "outer_wall", "outer_walls", "openings", "windows", "blank"]);
const WAIT_MS = 300;
// The bar's scale (percent of the light outside), the plan's pixels (metres), and the most names in a sentence
const [LOW, HIGH] = [0.1, 5];
const PIXEL = 0.05;
const NAMES = 3;
// The colours between the darkest and the lightest, close enough that no step shows, and where each step of LEVELS lies among them
const [DARKEST, SPAN] = [BRIGHTNESS_SCALE[0], Math.log(BRIGHTNESS_SCALE[1] / BRIGHTNESS_SCALE[0])];
const TONES = Array.from({ length: 256 }, (_, at) => brightnessColor(DARKEST * Math.exp((at / 255) * SPAN)));
const placed = (value) => Math.min(Math.max(Math.log(value / DARKEST) / SPAN, 0), 1);
const tone = (value) => TONES[Math.round(placed(value) * 255)];
const RAMP = `linear-gradient(90deg, ${TONES.filter((_, at) => at % 15 === 0).join(", ")})`;
const ENDS = [0, ...LEVELS.map(placed), 1];
const number = (value, digits = 0) => value.toLocaleString(locale(), { maximumFractionDigits: digits });
const along = (value) => (Math.log(Math.min(Math.max(value, LOW), HIGH) / LOW) / Math.log(HIGH / LOW)) * 100;
const kept = ({ median: [before, after] }) => (before >= LEVELS[0] ? after / before : 1);
const less = (share) => Math.max(10, Math.round((1 - share) * 10) * 10);
const classOf = (share) => LESS.findIndex(({ from }) => share >= from);
/** Whether a room of the basement has no light of its own. */
const isDark = ({ floor, room }) => floor.floor === BASEMENT && !room.windows && room.median[0] < LEVELS[0];
const ringPath = (ring) => `M${ring.map(([x, z]) => `${x.toFixed(3)} ${z.toFixed(3)}`).join("L")}Z`;
const listed = (names) => (names.length > NAMES ? `${names.slice(0, NAMES).join(", ")} ${t("und {count} weitere", { count: names.length - NAMES })}` : names.join(", "));
const monthName = (month, style = "long") => new Date(2026, month, 15).toLocaleString(locale(), { month: style });
// The skies there are for a time; without one the rooms are shown as they are compared
const SKIES = { grey: t("trüb"), clear: t("sonnig") };
/** A floor's rooms without and with the planned modules, the awnings rolled in or out. */
const casesOf = (values, out) => [values[out], values[out | PLANNED]];
const pairsOf = (floor, out) => ({ ...floor, rooms: floor.rooms.map((room) => ({ ...room, values: casesOf(room.values, out), median: casesOf(room.median, out), read: casesOf(room.read, out) })) });
const pairsIn = (found, out) => ({ ...found, floors: found.floors.map((floor) => pairsOf(floor, out)) });
const SAID = { grey: t("Trüb"), clear: t("Sonnig") };
// A place this bright (hundreds of lux) has the sun on it
const SUNLIT = 20;
const PATCH = "#fffbe6";
const PICTURES = 40;
/** The month and half hour it is, or the nearest there is. */
const slotNow = () => {
  const now = new Date();
  return { month: now.getMonth(), at: Math.min(Math.max((now.getHours() - FROM_HOUR) * 2 + Math.floor(now.getMinutes() / 30), 0), SLOTS - 1) };
};
const clock = (slot) => `${FROM_HOUR + Math.floor(slot / 2)}:${slot % 2 ? "30" : "00"}`;

/** Whether a building has a window with a shutter, also in its roof. */
const hasShutters = (object) => [object, ...(object.wings ?? [])].some(({ openings, roof_parts: parts }) => [...(openings ?? []), ...(parts ?? [])].some(({ shutter }) => shutter));
/** How far up the shutters are, in words. */
const openWord = (down) => (down <= 0 ? t("offen") : down >= 1 ? t("zu") : t("{share} % offen", { share: Math.round((1 - down) * 100) }));

/** What brightness depends on: a change of it makes the numbers old. Names, colours and wiring do not; which windows have shutters only counts with some of them down (see loweredOn in room-light.js). */
export function roomLightKey(site, location, shutters = null) {
  const { objects, terrain, north, borders, horizon, ground, width, depth, outline, diffuse_share } = site;
  return JSON.stringify([objects, terrain, north, borders, horizon, ground, width, depth, outline, diffuse_share, location, shutters],
    // The colour of a light well counts: a white one is brighter
    (key, value) => (key === "well" && value ? JSON.stringify(value) : (UNLIT.has(key) && !COUNTS.has(key) && !(key === "shutter" && shutters !== null)) || key.endsWith("color") ? undefined : value));
}

/** A room's brightness as a picture: canvas pixels of PIXEL metres, coloured by its light, with a line where it was very bright before. */
function paintRoom(context, room, which, line, [left, top], sunny) {
  const { x0, z0, nx, nz, dx, dz } = room.grid;
  // Places outside the room get the value of a neighbour, so the picture reaches up to its walls
  const filled = room.values.map((values) => {
    let all = Float32Array.from(values, (value) => Math.log(Math.max(value, 0.01)));
    for (let turn = 0; turn < nx + nz && all.some(Number.isNaN); turn++) {
      const before = all;
      all = all.map((value, at) => {
        if (!Number.isNaN(value)) return value;
        const near = [at % nx ? at - 1 : -1, at % nx < nx - 1 ? at + 1 : -1, at - nx, at + nx].filter((other) => other >= 0 && other < nx * nz && !Number.isNaN(before[other]));
        return near.length ? before[near[0]] : NaN;
      });
    }
    return all;
  });
  const at = (values, x, z) => {
    const [u, v] = [Math.min(Math.max((x - x0) / dx - 0.5, 0), nx - 1), Math.min(Math.max((z - z0) / dz - 0.5, 0), nz - 1)];
    const [i, j] = [Math.min(Math.floor(u), Math.max(nx - 2, 0)), Math.min(Math.floor(v), Math.max(nz - 2, 0))];
    const [p, q] = [u - i, v - j];
    const value = (a, b) => values[Math.min(b, nz - 1) * nx + Math.min(a, nx - 1)];
    return Math.exp((value(i, j) * (1 - p) + value(i + 1, j) * p) * (1 - q) + (value(i, j + 1) * (1 - p) + value(i + 1, j + 1) * p) * q);
  };
  const [columns, rows] = [Math.ceil((nx * dx) / PIXEL), Math.ceil((nz * dz) / PIXEL)];
  const bright = (column, row) => at(filled[0], x0 + (column + 0.5) * PIXEL, z0 + (row + 0.5) * PIXEL) >= LEVELS[2];
  context.save();
  context.beginPath();
  room.clear.forEach(([x, z], index) => context[index ? "lineTo" : "moveTo"]((x - left) / PIXEL, (z - top) / PIXEL));
  context.clip();
  for (let row = 0; row < rows; row++) {
    for (let column = 0; column < columns; column++) {
      const here = [x0 + (column + 0.5) * PIXEL, z0 + (row + 0.5) * PIXEL];
      const edge = line && bright(column, row) !== bright(column + 1, row) || line && bright(column, row) !== bright(column, row + 1);
      const value = at(filled[which], ...here);
      context.fillStyle = edge ? "#1b1f24" : sunny && value >= SUNLIT ? PATCH : tone(value);
      context.fillRect(Math.round((x0 - left) / PIXEL) + column, Math.round((z0 - top) / PIXEL) + row, 1, 1);
    }
  }
  context.restore();
}

/**
 * How bright the rooms of a building are on a grey day and when the sun comes in, as it stands and with the planned modules.
 * Works itself out when shown and after changes; nothing is stored.
 *
 * kept: an object of the page's own in which the result and what is open outlive this element.
 * Events: "look" {id, floor}, "plan" {id, floor, tool}, "moment" {month, minute}.
 */
class SunflowRoomLight extends LitElement {
  static properties = {
    site: { attribute: false },
    // The scene as drawn (sf-site-scene), which works the light out
    scene: { attribute: false },
    location: { attribute: false },
    kept: { attribute: false },
    // What Home Assistant knows of the rooms: its areas, and the states by entity
    areas: { attribute: false },
    states: { attribute: false },
    _progress: { state: true },
    _error: { state: true },
    _pointed: { state: true },
  };

  static styles = [uiSheet, css`
    :host { display: flex; flex-direction: column; gap: 8px; font-size: 12px; }
    p { margin: 0; color: var(--sf-muted); }
    p.finding { padding: 7px 9px; border-radius: 8px; background: var(--sf-subtle); color: var(--sf-text); font-size: 13px; }
    p.finding b { display: block; }
    select { width: 100%; min-height: 32px; border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); font: inherit; padding: 4px 8px; }
    .wide { display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 36px; }
    progress { width: 100%; height: 6px; accent-color: var(--sf-primary); }
    .seg { display: flex; gap: 2px; padding: 2px; border-radius: 8px; background: var(--sf-subtle); }
    .seg button { flex: 1; border: 0; background: none; border-radius: 6px; padding: 4px 8px; color: var(--sf-text); font: inherit; cursor: pointer; }
    .seg button[aria-pressed="true"] { background: var(--sf-surface); color: var(--sf-primary-text); box-shadow: var(--sf-shadow); }
    .old { opacity: 0.45; }
    .plans { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
    .plans.one { grid-template-columns: 1fr; }
    .plan { display: flex; flex-direction: column; gap: 2px; padding: 4px; border: 1px solid var(--sf-border); border-radius: 8px; background: none; color: var(--sf-text); font: inherit; cursor: pointer; }
    .plan svg { width: 100%; max-height: 190px; display: block; }
    .plans.one .plan svg { max-height: 260px; }
    .wall { fill: none; stroke: var(--sf-text); }
    .outer { fill: var(--sf-text); fill-rule: evenodd; }
    .pane { stroke: #6fb3d9; }
    .leaf { stroke: var(--sf-surface); }
    .hole { fill: var(--sf-subtle); stroke: var(--sf-muted); vector-effect: non-scaling-stroke; }
    .skylight { fill: none; stroke: #6fb3d9; stroke-width: 2px; vector-effect: non-scaling-stroke; }
    .modules { fill: none; stroke: var(--sf-primary); stroke-width: 1.5px; stroke-dasharray: 4 3; vector-effect: non-scaling-stroke; }
    .legend { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: center; font-size: 11px; color: var(--sf-muted); }
    .legend span { display: inline-flex; align-items: center; gap: 4px; }
    .legend i { width: 11px; height: 11px; border-radius: 2px; display: inline-block; box-shadow: inset 0 0 0 1px var(--sf-border); }
    .legend .ramp { position: relative; flex: 1 0 100%; height: 28px; }
    .legend .ramp i { display: block; position: relative; width: 100%; height: 10px; }
    .legend .ramp b { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--sf-surface); }
    .legend .ramp span { position: absolute; top: 13px; transform: translateX(-50%); white-space: nowrap; }
    .rooms { display: flex; flex-direction: column; }
    .room { border-top: 1px solid var(--sf-border); }
    .room > button { width: 100%; min-height: 44px; display: grid; grid-template-columns: 1fr auto; gap: 3px 8px; align-items: center; padding: 6px 2px; border: 0; background: none; color: var(--sf-text); font: inherit; text-align: left; cursor: pointer; }
    .room .word { font-weight: 600; }
    .room small { grid-column: 1 / -1; color: var(--sf-muted); }
    .bar { grid-column: 1 / -1; position: relative; height: 7px; border-radius: 4px; background: var(--sf-subtle); overflow: hidden; }
    .bar i { position: absolute; top: 0; bottom: 0; left: 0; }
    .bar i.tick { width: 1px; background: var(--sf-surface); }
    .bar i.lost { background: repeating-linear-gradient(135deg, #9fb4d8 0 3px, transparent 3px 5px); }
    .open { display: flex; flex-direction: column; gap: 8px; padding: 2px 2px 12px; }
    .open h5 { margin: 4px 0 0; font-size: 12px; }
    .open ul { margin: 0; padding: 0; list-style: none; }
    .buttons { display: flex; flex-wrap: wrap; gap: 6px; }
    .buttons button { flex: 1; min-height: 36px; }
    .check { display: flex; gap: 8px; align-items: center; cursor: pointer; }
    .when { display: grid; grid-template-columns: auto 1fr auto; gap: 4px 8px; align-items: center; }
    .when input { width: 100%; min-width: 0; accent-color: var(--sf-primary); }
    .when output { min-width: 64px; text-align: right; font-weight: 600; }
    .when button { grid-column: 1 / -1; min-height: 32px; }
    svg.sun { width: 100%; height: auto; display: block; cursor: pointer; touch-action: manipulation; }
    svg.sun text { font-size: 9px; fill: var(--sf-muted); }
    .none { fill: var(--sf-subtle); background: var(--sf-subtle); }
    .some { fill: #f3dc9a; background: #f3dc9a; }
    .full { fill: #e0a100; background: #e0a100; }
    .taken { fill: #9fb4d8; background: #9fb4d8; }
    .picked { fill: none; stroke: var(--sf-text); stroke-width: 1.5; }
    details p { margin-top: 6px; }
    summary { cursor: pointer; }
  `];

  constructor() {
    super();
    this.kept = {};
    this._progress = null;
    this._error = null;
    this._pointed = null;
    this._run = 0;
    this._pictures = new Map();
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    clearTimeout(this._timer);
    // Ends what is still being worked out
    this._run += 1;
    this._running = null;
    this._progress = null;
  }

  connectedCallback() {
    super.connectedCallback();
    this.requestUpdate("site");
  }

  get _buildings() {
    return litBuildings(this.site);
  }

  get _building() {
    const divided = (object) => (object.plans ?? []).some((plan) => plan.rooms.length);
    return this._buildings.find((object) => object.id === this.kept.id) ?? this._buildings.find(divided) ?? this._buildings[0];
  }

  /** The result where it is of the building shown; old while the scene has changed since. */
  get _result() {
    return this.kept.result?.id === this._building?.id ? this.kept.result : null;
  }

  /** How far down the shutters are in what is worked out: one number, or by room; null with all up. */
  get _shutters() {
    const { shutters } = this.kept;
    return shutters && this._building && hasShutters(this._building) ? shutters : null;
  }

  /** The result with the shutters up, where the scene is still the same. */
  get _unshaded() {
    const { base } = this.kept;
    return base && base.result.id === this._building?.id && base.result.key === roomLightKey(this.site, this.location) ? base : null;
  }

  _lower(shutters, read = null) {
    this._again = true;
    this._keep({ shutters: shutters || null, read });
  }

  _keep(changes) {
    Object.assign(this.kept, changes);
    this.requestUpdate();
  }

  willUpdate(changed) {
    if (!this.site || !(changed.has("site") || changed.has("location") || changed.has("scene") || this._again)) return;
    this._again = false;
    const building = this._building;
    if (!building || !floorsOf(building).some((floor) => isPlanned(building, floor))) return;
    const shutters = this._shutters;
    const key = roomLightKey(this.site, this.location, shutters);
    if (this._running === key) return;
    clearTimeout(this._timer);
    this._run += 1;
    this._running = null;
    this._progress = null;
    // A change taken back leaves the result as good as it was
    if (this._result?.key === key) return;
    const base = shutters ? null : this._unshaded;
    if (base) {
      this._pictures.clear();
      Object.assign(this.kept, base, { lit: null });
      return;
    }
    this._running = key;
    this._timer = setTimeout(() => this._compute(building.id, key, shutters), WAIT_MS);
  }

  async _compute(id, key, shutters) {
    const run = this._run;
    const alive = () => run === this._run;
    const started = performance.now();
    this._error = null;
    try {
      // The scene draws a change first
      await this.scene.updateComplete;
      const result = await this.scene.computeRoomLight(id, shutters, (share) => { if (alive() && performance.now() - started > WAIT_MS) this._progress = share; }, alive);
      if (!alive()) return;
      if (result) {
        this._pictures.clear();
        const found = { result: { ...result, id, key, shutters }, suns: new Map(), years: new Map() };
        this._keep({ ...found, lit: null, ...(!shutters && { base: found }) });
      }
    } catch (err) {
      if (alive()) this._error = err.message;
    } finally {
      if (alive()) {
        this._running = null;
        this._progress = null;
      }
    }
  }

  /** The sun of the open room, worked out once for a result. */
  async _askSun(floor, room) {
    const { suns, result } = this.kept;
    const key = `${floor}/${room}`;
    if (!this.location || !suns || suns.has(key)) return;
    suns.set(key, null);
    try {
      const found = await this.scene.computeRoomSun(result.id, result.shutters, floor, room, undefined, () => this.isConnected && this.kept.suns === suns);
      if (found) suns.set(key, found);
      else suns.delete(key);
    } catch (err) {
      this._error = err.message;
    }
    this.requestUpdate();
  }

  updated() {
    const open = this._open();
    if (this._stale) return;
    if (open) {
      this._askSun(open.floor.floor, open.room.id);
      this._askYear(open.floor.floor);
    }
    this._askTime();
  }

  /** The sky the rooms are shown under; null for the comparison, also without a place on earth. */
  get _sky() {
    return this.location && this._result?.at ? this.kept.sky ?? null : null;
  }

  get _slot() {
    return this.kept.slot ?? (this._now ??= slotNow());
  }

  /** The rooms at the chosen time; until they are worked out those of the time before stay. */
  async _askTime() {
    const { result, lit } = this.kept;
    const sky = this._sky;
    if (!sky) return;
    const { month, at } = this._slot;
    const key = `${sky}/${month}/${at}`;
    if (lit?.key === key || this._asked === key) return;
    this._asked = key;
    try {
      const found = await result.at(momentAt(month, at), sky === "clear", () => this.isConnected && this._asked === key && this.kept.result === result);
      if (found) this._keep({ lit: { ...found, key, sky, month, at } });
    } catch (err) {
      this._error = err.message;
    } finally {
      if (this._asked === key) this._asked = null;
    }
  }

  /** The year of a floor's rooms under the chosen sky, worked out once for a result. */
  async _askYear(floor) {
    const { years, result } = this.kept;
    const sky = this._sky ?? "grey";
    const key = `${floor}/${sky}`;
    if (!this.location || !years || !result.calendar || years.has(key)) return;
    years.set(key, null);
    try {
      const found = await result.calendar(floor, sky === "clear", () => this.isConnected && this.kept.years === years);
      if (found) years.set(key, found);
      else years.delete(key);
    } catch (err) {
      this._error = err.message;
    }
    this.requestUpdate();
  }

  /** Chooses a time; the scene shows the sun of it. */
  _pick(month, at, more = {}) {
    this._keep({ slot: { month, at }, ...more });
    this._tell("moment", { month, minute: FROM_HOUR * 60 + at * 30 + MINUTE });
  }

  _tell(name, detail) {
    this.dispatchEvent(new CustomEvent(name, { detail }));
  }

  /** The room whose row is open: {floor, room} of the result. */
  _open() {
    const floor = this._result?.floors.find((entry) => entry.floor === this.kept.openFloor);
    const room = floor?.rooms.find((entry) => entry.id === this.kept.room);
    return room ? { floor, room } : null;
  }

  /** All rooms with the names they have by now, told apart: {floor, room, name}, those that lose most first, else the darkest; cellars without any window last. */
  _rooms(result) {
    const building = this._building;
    const several = result.floors.length > 1;
    const all = result.floors.flatMap((floor) => {
      const now = planOf(building, floor.floor).rooms;
      return floor.rooms.map((room, index) => {
        const name = (now.find((entry) => entry.id === room.id) ?? room).name || t("Raum {number}", { number: index + 1 });
        return { floor, room, name: several ? `${name} (${floorShort(floor.floor, this._building)})` : name };
      });
    });
    const names = toldApart(all.map(({ name }) => name), (at) => all[at].room.grid.x0);
    const loses = all.some(({ room }) => kept(room) < LESS[0].from);
    const order = ({ room }) => (loses ? kept(room) : room.median[0]);
    return all.map((entry, at) => ({ ...entry, name: names[at] })).sort((a, b) => isDark(a) - isDark(b) || order(a) - order(b));
  }

  _renderFinding(result, all) {
    // That a cellar without a window is the darkest goes without saying
    const rooms = all.some((entry) => !isDark(entry)) ? all.filter((entry) => !isDark(entry)) : all;
    if (!result.planned) {
      const [dark, bright] = [rooms[0], rooms.at(-1)].map(({ name }) => name);
      const pv = this.site.objects.some((object) => (object.pv ?? []).length);
      return html`${rooms.length > 1 ? html`<p class="finding">${t("Am hellsten: {bright}. Am dunkelsten: {dark}.", { bright, dark })}</p>` : nothing}
        ${pv ? html`<p>${t("Planst du Module über einem Fenster? Markiere das PV-Feld als „geplant“, dann siehst du hier, was es den Räumen nimmt.")}</p>` : nothing}`;
    }
    const classes = rooms.map(({ room }) => classOf(kept(room)));
    const worst = Math.max(...classes);
    if (!worst) return html`<p class="finding">${t("Die geplanten Module nehmen keinem Raum spürbar Licht.")}</p>`;
    const of = (test) => rooms.filter((_, at) => test(classes[at])).map(({ name }) => name);
    const [others, same] = [of((which) => which > 0 && which < worst), of((which) => which === 0)];
    const { name, room } = rooms[0];
    const [before, after] = room.read.map((area) => Math.round(area));
    const hit = { room: name, n: less(kept(room)), before, after };
    return html`<p class="finding"><b>${LESS[worst].text(listed(of((which) => which === worst)))}</b>
      ${before >= 1
        ? t("{room}: etwa {n} % weniger Tageslicht. Zum Lesen ohne Lampe reicht es an trüben Tagen auf rund {after} statt {before} m².", hit)
        : t("{room}: etwa {n} % weniger Tageslicht.", hit)}
      ${others.length ? t("Auch etwas dunkler: {rooms}.", { rooms: listed(others) }) : nothing}
      ${same.length ? t("Unverändert: {rooms}.", { rooms: listed(same) }) : nothing}</p>`;
  }

  /** The brightness of a floor's rooms as the address of a picture. */
  _picture(floor, which, line, [left, top, width, depth]) {
    const key = `${floor.floor}/${which}/${line}/${this._out}/${this._timed?.key ?? ""}`;
    if (!this._pictures.has(key)) {
      if (this._pictures.size >= PICTURES) this._pictures.clear();
      const canvas = document.createElement("canvas");
      [canvas.width, canvas.height] = [Math.ceil(width / PIXEL), Math.ceil(depth / PIXEL)];
      const context = canvas.getContext("2d");
      for (const room of floor.rooms) paintRoom(context, room, which, line, [left, top], this._timed?.sky === "clear");
      this._pictures.set(key, canvas.toDataURL());
    }
    return this._pictures.get(key);
  }

  _drawPlan(floor, which, line) {
    const building = this._building;
    const { outline, outer, inner } = shellOf(building, floor.floor);
    const [xs, zs] = [outline.map(([x]) => x), outline.map(([, z]) => z)];
    const [left, top, right, bottom] = [Math.min(...xs), Math.min(...zs), Math.max(...xs), Math.max(...zs)];
    // Planned modules right in front of the walls are part of the picture, a carport further off is not
    const reach = floor.footprints.filter(([x0, z0, x1, z1]) => x1 > left - 4 && x0 < right + 4 && z1 > top - 4 && z0 < bottom + 4);
    // Posts and beams lie within the roof they carry, modules on the roof within the house
    const within = (box, other) => box[0] > other[0] - 0.1 && box[1] > other[1] - 0.1 && box[2] < other[2] + 0.1 && box[3] < other[3] + 0.1;
    const near = which ? reach.filter((box, at) => !within(box, [left, top, right, bottom]) && !reach.some((other, index) => index !== at && within(box, other) && (index < at || !within(other, box)))) : [];
    const [x0, z0] = [Math.min(left, ...reach.map((box) => box[0])) - 0.3, Math.min(top, ...reach.map((box) => box[1])) - 0.3];
    const [x1, z1] = [Math.max(right, ...reach.map((box) => box[2])) + 0.3, Math.max(bottom, ...reach.map((box) => box[3])) + 0.3];
    const size = [left, top, right - left, bottom - top];
    const point = (event) => {
      const matrix = event.currentTarget.getScreenCTM().inverse();
      const { x, y } = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix);
      for (const { grid, values } of floor.rooms) {
        const [column, row] = [Math.floor((x - grid.x0) / grid.dx), Math.floor((y - grid.z0) / grid.dz)];
        const value = column >= 0 && row >= 0 && column < grid.nx && row < grid.nz ? values[which][row * grid.nx + column] : NaN;
        if (Number.isNaN(value)) continue;
        this._pointed = { which, text: t("etwa {lux} Lux · {word}", { lux: number(value < 1 ? Math.round(value * 10) * 10 : value < 20 ? Math.round(value * 2) * 50 : Math.round(value / 5) * 500), word: this._timed?.sky === "clear" && value >= SUNLIT ? t("Sonnenfleck") : WORDS[level(value)] }) };
        return;
      }
      this._pointed = null;
    };
    return html`<svg viewBox="${x0} ${z0} ${x1 - x0} ${z1 - z0}" aria-hidden="true" @pointermove=${point} @pointerleave=${() => { this._pointed = null; }}>
      <image href=${this._picture(floor, which, line, size)} x=${left} y=${top} width=${Math.ceil(size[2] / PIXEL) * PIXEL} height=${Math.ceil(size[3] / PIXEL) * PIXEL} preserveAspectRatio="none"></image>
      ${planOf(building, floor.floor).rooms.filter((room) => room.undug).map((room) => svg`<path class="hole" d=${ringPath(room.points)}></path>`)}
      ${floor.holes.map(([a, b, c, d]) => svg`<rect class="hole" x=${a} y=${b} width=${c - a} height=${d - b}></rect>`)}
      ${innerWalls(planOf(building, floor.floor), outline).filter(({ a, b }) => !isOpen(inner, a, b)).map(({ a, b }) => svg`<line class="wall" stroke-width=${innerAt(inner, a, b)} x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]}></line>`)}
      <clipPath id="within-${which}"><path d=${ringPath(outline)}></path></clipPath>
      <path class="wall" clip-path="url(#within-${which})" stroke-width=${2 * outer} d=${ringPath(outline)}></path>
      ${floor.windows.map(({ a, b, glass }) => {
        const long = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
        // Half the wall's depth in from its outside, on the side the house is
        const [x, z] = [((b[1] - a[1]) / long) * (outer / 2), (-(b[0] - a[0]) / long) * (outer / 2)];
        const sign = this._isIn(outline, [(a[0] + b[0]) / 2 + x, (a[1] + b[1]) / 2 + z]) ? 1 : -1;
        return svg`<line class=${glass ? "pane" : "leaf"} stroke-width=${outer * 0.6} x1=${a[0] + x * sign} y1=${a[1] + z * sign} x2=${b[0] + x * sign} y2=${b[1] + z * sign}></line>`;
      })}
      ${floor.skylights.map(([a, b, c, d]) => svg`<rect class="skylight" x=${a} y=${b} width=${c - a} height=${d - b}></rect>`)}
      ${near.map(([a, b, c, d]) => svg`<rect class="modules" x=${a} y=${b} width=${c - a} height=${d - b}></rect>`)}
    </svg>`;
  }

  _isIn(ring, [x, z]) {
    return ring.filter((a, index) => {
      const b = ring[(index + 1) % ring.length];
      return a[1] > z !== b[1] > z && x < a[0] + ((b[0] - a[0]) * (z - a[1])) / (b[1] - a[1]);
    }).length % 2 === 1;
  }

  /** What the rooms are shown for: compared, or under a sky at a time. */
  _renderWhen() {
    if (!this._result.at) return nothing;
    const sky = this._sky;
    const { month, at } = this._slot;
    const choose = (next) => {
      if (next) this._pick(month, at, { sky: next });
      else this._keep({ sky: null });
    };
    return html`<div class="seg" role="group" aria-label=${t("Licht für")}>${[[null, t("Vergleich")], ...Object.entries(SAID)].map(([key, label]) => html`<button aria-pressed=${String(sky === key)} @click=${() => choose(key)}>${label}</button>`)}</div>
      ${sky ? html`<div class="when">
        <label for="month">${t("Monat")}</label><input id="month" type="range" min="0" max="11" .value=${String(month)} aria-valuetext=${monthName(month)} @input=${(event) => this._pick(Number(event.target.value), this._slot.at)} /><output>${monthName(month)}</output>
        <label for="time">${t("Uhrzeit")}</label><input id="time" type="range" min="0" max=${SLOTS - 1} .value=${String(at)} aria-valuetext=${clock(at)} @input=${(event) => this._pick(this._slot.month, Number(event.target.value))} /><output>${clock(at)}</output>
        <button class="secondary" @click=${() => { const now = slotNow(); this._pick(now.month, now.at); }}>${t("Jetzt")}</button></div>` : nothing}`;
  }

  /** What the plans show, in words. */
  _renderShown(line) {
    const lit = this._timed;
    if (!lit) return html`<p>${t("An einem trüben Tag ohne Lampe.")} ${line ? t("Linie: So weit ist es ohne die Module sehr hell.") : nothing}</p>`;
    const values = { month: monthName(lit.month), time: clock(lit.at), sky: SKIES[lit.sky], lux: number(Math.round(lit.outside / (lit.outside < 10000 ? 100 : 1000)) * (lit.outside < 10000 ? 100 : 1000)) };
    return html`<p aria-live="polite">${lit.outside ? t("Mitte {month}, {time} Uhr, {sky}, ohne Lampe. Draußen sind es etwa {lux} Lux.", values) : t("Mitte {month}, {time} Uhr: Die Sonne ist nicht am Himmel.", values)}
      ${line ? t("Linie: So weit ist es ohne die Module sehr hell.") : nothing}</p>`;
  }

  /** Whether the awnings are out in all that is shown, and what they take of the rooms' light by themselves. */
  _renderAwning() {
    if (!this._awnings) return nothing;
    const lit = this._sky ? this.kept.lit?.sky === this._sky && this.kept.lit : this._result;
    const [from, to] = awningsIn(this.location?.latitude ?? 0).map((month) => monthName(month));
    const inside = this._sky && lit && !caseIn(AWNING, lit.month, this.location.latitude);
    const names = this._out && lit ? this._rooms({ ...this._result, floors: lit.floors }).flatMap(({ room: { median }, name }) => {
      const share = median[0] >= LEVELS[0] ? median[AWNING] / median[0] : 1;
      return share < LESS[0].from ? [t("{room} (etwa {n} % weniger)", { room: name, n: less(share) })] : [];
    }) : [];
    return html`<label class="check"><input type="checkbox" .checked=${Boolean(this._out)} @change=${(event) => this._keep({ awning: event.target.checked })} /> ${t("mit ausgefahrener Markise")}</label>
      ${this._out && lit ? html`<p>${inside ? nothing : names.length ? t("Die Markise nimmt Licht: {rooms}.", { rooms: listed(names) }) : t("Die Markise nimmt keinem Raum spürbar Licht.")}
        ${this.location ? t("Von {from} bis {to} gilt sie als eingefahren.", { from, to }) : nothing}</p>` : nothing}`;
  }

  /** How far down the shutters are in all that is shown, and what they take of the rooms' light. */
  _renderShutters() {
    const building = this._building;
    const told = shuttersNow(building, this.areas, this.states);
    if (!hasShutters(building)) {
      return Object.keys(told).length ? html`<p>${t("Home Assistant kennt hier Rollläden. Setz bei den Fenstern das Häkchen „mit Rollladen“, dann rechnet Sunflow damit.")}</p>
        <button class="secondary wide" @click=${() => this._tell("plan", { id: building.id, floor: this.kept.floor ?? 0, tool: "window" })}>${icon("window", 16)}${t("Rollläden eintragen")}</button>` : nothing;
    }
    const { _shutters: shutters, _unshaded: base } = this;
    const { read } = this.kept;
    const byRoom = shutters !== null && typeof shutters === "object";
    const down = byRoom ? 0 : shutters ?? 0;
    const compared = shutters && !this._stale && base;
    const names = compared ? this._rooms(pairsIn(this._result, this._out)).flatMap(({ floor, room, name }) => {
      const before = base.result.floors.find((entry) => entry.floor === floor.floor)?.rooms.find((entry) => entry.id === room.id)?.median[this._out] ?? 0;
      const share = before >= LEVELS[0] ? room.median[0] / before : 1;
      return share < LESS[0].from ? [room.shut && room.shut === room.windows ? name : t("{room} (etwa {n} % weniger)", { room: name, n: less(share) })] : [];
    }) : [];
    const rooms = byRoom ? building.plans.flatMap(({ floor, rooms: all }) => all.flatMap((room, index) => {
      const at = shutters[`${floor}/${room.id}`];
      return at === undefined ? [] : [`${room.name || t("Raum {number}", { number: index + 1 })} ${openWord(at)}`];
    })) : [];
    return html`<div class="when">
        <label for="shutters">${t("Rollläden")}</label><input id="shutters" type="range" min="0" max="100" step="10" .value=${String(Math.round((1 - down) * 100))} aria-valuetext=${byRoom ? t("wie in Home Assistant") : openWord(down)}
          @input=${(event) => this._lower(1 - Number(event.target.value) / 100)} /><output>${byRoom ? t("je Raum") : openWord(down)}</output>
        ${Object.keys(told).length ? html`<button class="secondary" @click=${() => this._lower(Object.values(told).some(Boolean) ? told : null, Date.now())}>${t("Rollläden wie jetzt")}</button>` : nothing}</div>
      ${read ? html`<p>${t("Stellung aus Home Assistant um {time} Uhr:", { time: new Date(read).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }) })} ${byRoom ? `${rooms.join(", ")}. ${t("Andere Räume gelten als offen.")}` : t("alle offen")}</p>` : nothing}
      ${compared ? html`<p>${names.length ? t("Die Rollläden nehmen Licht: {rooms}.", { rooms: listed(names) }) : t("Die Rollläden nehmen keinem Raum spürbar Licht.")}</p>` : nothing}`;
  }

  _renderPlans(result, first) {
    const building = this._building;
    const floors = this._timed?.floors ?? result.floors;
    const floor = floors.find((entry) => entry.floor === this.kept.floor) ?? (result.planned ? floors.find((entry) => entry.floor === first.floor) : floors.find((entry) => entry.floor !== BASEMENT) ?? floors[0]);
    const line = result.planned && floor.rooms.some((room) => kept(room) < 0.97);
    const [large, set] = [line ? this.kept.large ?? null : 0, (which) => this._keep({ large: this.kept.large === which ? null : which })];
    const shown = large === null ? [0, 1] : [large];
    const caption = (which) => (this._pointed?.which === which ? this._pointed.text : line ? [t("bisher"), t("mit Modulen")][which] : floorShort(floor.floor, this._building));
    return html`${this._renderWhen()}${this._renderAwning()}${this._renderShutters()}
      ${result.floors.length > 1 ? html`<div class="seg">${result.floors.map((entry) => html`<button aria-pressed=${String(entry.floor === floor.floor)} @click=${() => this._keep({ floor: entry.floor })}>${floorShort(entry.floor, this._building)}</button>`)}</div>` : nothing}
      <div class="plans ${shown.length === 1 ? "one" : ""} ${this._stale ? "old" : ""}">${shown.map((which) => html`<button class="plan" aria-pressed=${String(large === which)}
        title=${line ? (large === null ? t("Groß zeigen") : t("Beide zeigen")) : building.name ?? ""} @click=${() => { if (line) set(which); }}>${this._drawPlan(floor, which, line)}<span>${caption(which)}</span></button>`)}</div>
      <div class="legend"><div class="ramp"><i style="background: ${RAMP}">${ENDS.slice(1, -1).map((at) => html`<b style="left: ${at * 100}%"></b>`)}</i>
        ${WORDS.map((word, step) => html`<span style="left: ${(ENDS[step] + ENDS[step + 1]) * 50}%">${word}</span>`)}</div>${this._timed?.sky === "clear" ? html`<span><i style="background: ${PATCH}"></i>${t("Sonnenfleck")}</span>` : nothing}</div>
      ${this._renderShown(line)}`;
  }

  _renderBar({ median: [before, after] }) {
    const [a, b] = [along(before), along(after)];
    return html`<span class="bar"><i style="width: ${b}%; background: ${tone(after)}"></i>${a - b > 0.5 ? html`<i class="lost" style="left: ${b}%; width: ${a - b}%"></i>` : nothing}
      ${LEVELS.map((from) => html`<i class="tick" style="left: ${along(from)}%"></i>`)}</span>`;
  }

  _renderRoom({ floor, room: compared, name }) {
    const room = this._timed?.floors.find((entry) => entry.floor === floor.floor)?.rooms.find((entry) => entry.id === compared.id) ?? compared;
    const open = this.kept.room === room.id && this.kept.openFloor === floor.floor;
    const [before, after] = room.median.map(level);
    const share = kept(room);
    const notes = [
      share < LESS[0].from ? t("etwa {n} % weniger", { n: less(share) }) : null,
      room.windows ? null : t("ohne Fenster nach außen"),
      room.shut && room.shut === room.windows ? t("Rollläden zu") : null,
      room.assumed ? t("Fenster angenommen") : null,
      room.frontDoor && !after ? t("Haustür ohne Glas gerechnet") : null,
      room.stairs && !room.linked && !after ? t("Licht durch die Treppenöffnung zählt erst, wenn beide Etagen eingeteilt sind") : null,
    ].filter(Boolean);
    return html`<div class="room">
      <button aria-expanded=${String(open)} @click=${() => this._keep(open ? { room: null } : { room: room.id, openFloor: floor.floor, floor: floor.floor })}>
        <span>${name}</span><span class="word">${share < LESS[0].from && before !== after ? `${WORDS[before]} → ${WORDS[after]}` : WORDS[after]}</span>
        ${this._renderBar(room)}${notes.length ? html`<small>${notes.join(" · ")}</small>` : nothing}</button>
      ${open ? this._renderOpen(floor, compared, kept(compared), level(compared.median[1])) : nothing}</div>`;
  }

  _renderOpen(floor, room, share, step) {
    const { id } = this._building;
    return html`<div class="open">
      <p>${MEANING[step]}</p>
      ${classOf(share) >= 2 ? html`<p>${t("Was hilft: ein Spalt zur Wand, das Vordach höher oder kürzer, lichtdurchlässige Module.")}</p>` : nothing}
      ${this.location ? html`<h5>${t("Wann ist es hell genug?")}</h5>${this._renderYear(floor, room)}` : nothing}
      <h5>${t("Wann scheint die Sonne herein?")}</h5>
      ${this._renderSun(floor, room)}
      <div class="buttons">
        <button class="secondary" @click=${() => this._tell("look", { id, floor: floor.floor })}>${t("Im Haus ansehen")}</button>
        <button class="secondary" @click=${() => this._tell("plan", { id, floor: floor.floor, tool: "window" })}>${t("Fenster ausprobieren")}</button></div></div>`;
  }

  /** A year of a room as a field for each half hour of each month. look(month, slot): its class and its colour. */
  _renderCalendar(look, label, picked) {
    const [width, row, left] = [300, 11, 24];
    const cell = (width - left) / SLOTS;
    const { slot } = this.kept;
    const tapped = (event) => {
      const box = event.currentTarget.getBoundingClientRect();
      const [x, y] = [((event.clientX - box.left) / box.width) * width, ((event.clientY - box.top) / box.height) * (12 * row + 12)];
      picked(Math.min(Math.max(Math.floor(y / row), 0), 11), Math.min(Math.max(Math.floor((x - left) / cell), 0), SLOTS - 1));
    };
    const keys = (event) => {
      const way = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[event.key];
      if (!way) return;
      event.preventDefault();
      event.stopPropagation();
      const from = slot ?? { month: this.location.latitude < 0 ? 11 : 5, at: 14 };
      picked((from.month + way[0] + 12) % 12, Math.min(Math.max(from.at + way[1], 0), SLOTS - 1));
    };
    return html`<svg class="sun" viewBox="0 0 ${width} ${12 * row + 12}" tabindex="0" role="application" aria-label=${label} @click=${tapped} @keydown=${keys}>
        ${Array.from({ length: 12 }, (_, month) => svg`<text x="0" y=${month * row + 9}>${monthName(month, "short").slice(0, 3)}</text>
          ${Array.from({ length: SLOTS }, (_none, at) => {
            const [name, colour] = look(month, at);
            return svg`<rect class=${name} style=${colour ? `fill: ${colour}` : nothing} x=${left + at * cell} y=${month * row} width=${cell - 0.6} height=${row - 1}></rect>`;
          })}`)}
        ${[6, 9, 12, 15, 18, 21].map((hour) => svg`<text x=${left + (hour - FROM_HOUR) * 2 * cell} y=${12 * row + 9} text-anchor="middle">${hour}</text>`)}
        ${slot ? svg`<rect class="picked" x=${left + slot.at * cell - 0.5} y=${slot.month * row - 0.5} width=${cell + 0.4} height=${row}></rect>` : nothing}</svg>`;
  }

  /** How bright a room is over the year, and when it does without a lamp. */
  _renderYear(floor, room) {
    const sky = this._sky ?? "grey";
    const year = this.kept.years?.get(`${floor.floor}/${sky}`)?.[room.id];
    if (!year) return html`<progress aria-label=${t("Berechnung läuft")}></progress>`;
    const [now, then] = casesOf(year, this._out);
    const enough = (month) => this._times(month.map((value) => (level(value) >= 2 ? 2 : 0)));
    const said = (month) => {
      const [times, left] = [enough(now[month]), enough(then[month])];
      const values = { month: monthName(month), times, left };
      if (!times) return t("{month}: den ganzen Tag mit Lampe", values);
      if (!this._result.planned || times === left) return t("{month}: ohne Lampe {times} Uhr", values);
      return left ? t("{month}: ohne Lampe {times} Uhr, mit den Modulen {left} Uhr", values) : t("{month}: ohne Lampe {times} Uhr, mit den Modulen gar nicht", values);
    };
    const [summer, winter] = this.location.latitude < 0 ? [11, 5] : [5, 11];
    const { slot } = this.kept;
    const at = slot && then[slot.month][slot.at];
    return html`<p>${sky === "grey" ? t("An trüben Tagen:") : t("An sonnigen Tagen, neben dem Sonnenfleck:")}</p>
      <ul><li>${said(summer)}</li><li>${said(winter)}</li></ul>
      ${this._renderCalendar((month, half) => (then[month][half] > 0 ? ["", tone(then[month][half])] : ["none", null]), t("Helligkeit des Raums nach Monat und Uhrzeit"), (month, half) => this._pick(month, half, { sky }))}
      <p aria-live="polite">${slot ? `${t("{month}, {time} Uhr", { month: monthName(slot.month), time: clock(slot.at) })}: ${at > 0 ? WORDS[level(at)] : t("Nacht")}` : t("Farben wie im Plan. Tippe auf eine Stelle, dann zeigt der Plan diese Zeit.")}</p>`;
  }

  /** The times of a month the sun comes in: strong ones, or weak ones where there are no others. */
  _times(slots) {
    const least = slots.includes(2) ? 2 : 1;
    const runs = [];
    slots.forEach((value, slot) => {
      if (value < least) return;
      if (runs.at(-1)?.[1] === slot) runs.at(-1)[1] = slot + 1;
      else runs.push([slot, slot + 1]);
    });
    return runs.map(([from, to]) => `${clock(from)}–${clock(to)}`).join(` ${t("und")} `);
  }

  _renderSun(floor, room) {
    if (!this.location) return html`<p>${t("Ohne Standort weiß Sunflow nicht, wann die Sonne kommt: unter „Standort (GPS)“ eintragen.")}</p>`;
    const sun = this.kept.suns?.get(`${floor.floor}/${room.id}`);
    if (!sun) return html`<progress aria-label=${t("Berechnung läuft")}></progress>`;
    const out = this._out;
    const [now, then] = [sun.slots[out], sun.slots[out | (this._result.planned ? PLANNED : 0)]];
    if (now.every((month) => month.every((value) => !value))) {
      return html`<p>${room.stairs && !room.windows ? t("Durch die Treppenöffnung kann etwas Sonne kommen; das zählt hier noch nicht.") : t("Direkte Sonne kommt hier nicht herein.")}</p>`;
    }
    const said = (month) => {
      const [times, left] = [this._times(now[month]), this._times(then[month])];
      const values = { month: monthName(month), times, left };
      if (!times) return t("{month}: keine Sonne", values);
      if (!this._result.planned) return t("{month}: {times} Uhr", values);
      if (!left) return t("{month}: {times} Uhr, mit den Modulen keine Sonne", values);
      return times === left ? t("{month}: {times} Uhr, auch mit den Modulen", values) : t("{month}: {times} Uhr, mit den Modulen {left} Uhr", values);
    };
    const falls = (month) => {
      const [before, after] = [sun.glass[out][month], sun.glass[out | PLANNED][month]];
      return before > 0 ? 1 - after / before : 0;
    };
    const [summer, winter] = this.location.latitude < 0 ? [11, 5] : [5, 11];
    const helps = this._result.planned && falls(summer) >= 0.5 && sun.glass[out][winter] > 0 && falls(winter) < 0.2;
    const look = (month, slot) => (then[month][slot] === 2 ? "full" : then[month][slot] === 1 ? "some" : now[month][slot] ? "taken" : "none");
    const lost = then.some((month, at) => month.some((value, slot) => !value && now[at][slot]));
    const { slot } = this.kept;
    const words = { full: t("Sonne"), some: t("etwas Sonne"), taken: t("Die Module nehmen die Sonne weg."), none: t("keine Sonne") };
    return html`
      <ul><li>${said(summer)}</li><li>${said(winter)}</li></ul>
      ${helps ? html`<p>${t("Im Sommer halten die Module die hohe Sonne ab, im Winter kommt sie darunter herein.")}</p>` : nothing}
      ${this._renderCalendar((month, at) => [look(month, at), null], t("Sonne im Raum nach Monat und Uhrzeit"), (month, at) => this._pick(month, at))}
      <div class="legend"><span><i class="full"></i>${t("Sonne")}</span><span><i class="some"></i>${t("etwas Sonne")}</span>${lost ? html`<span><i class="taken"></i>${t("nehmen die Module")}</span>` : nothing}</div>
      <p aria-live="polite">${slot ? `${t("{month}, {time} Uhr", { month: monthName(slot.month), time: clock(slot.at) })}: ${words[look(slot.month, slot.at)]}` : t("Bei klarem Himmel. Tippe auf eine Stelle, um die Sonne dort im Haus zu sehen.")}</p>`;
  }

  render() {
    if (!this.site) return nothing;
    const building = this._building;
    if (!building) return html`<p>${t("Noch kein Gebäude in der Szene.")}</p>`;
    const choice = this._buildings.length > 1
      ? html`<select aria-label=${t("Gebäude")} @change=${(event) => { this._again = true; this._keep({ id: event.target.value, room: null, floor: null, shutters: null, read: null }); }}>
          ${this._buildings.map((object) => html`<option value=${object.id} .selected=${object === building}>${object.name || t("Gebäude")}</option>`)}</select>`
      : nothing;
    const floors = floorsOf(building);
    const undivided = floors.filter((floor) => !isPlanned(building, floor));
    if (undivided.length === floors.length) {
      return html`${choice}<p>${t("Zeichne zuerst die Räume ein, dann zeigt Sunflow, wie hell sie sind.")}</p>
        <button class="primary wide" @click=${() => this._tell("plan", { id: building.id, floor: 0 })}>${icon("plan", 16)}${t("Räume einzeichnen")}</button>`;
    }
    this._awnings = this.site.objects.some((object) => object.kind === "awning");
    this._out = this._awnings && this.kept.awning ? AWNING : 0;
    const shown = (found) => found && pairsIn(found, this._out);
    const result = shown(this._result);
    // Of the same result and sky; the time may be the one before while the next is worked out
    this._timed = shown(this._sky && this.kept.lit?.sky === this._sky ? this.kept.lit : null);
    this._stale = Boolean(result) && result.key !== roomLightKey(this.site, this.location, this._shutters);
    const rooms = result ? this._rooms(result) : [];
    // What the modules take is told for shutters that are up
    const open = this._shutters && this._unshaded ? shown(this._unshaded.result) : result;
    const guessed = result?.floors.find((floor) => floor.rooms.some((room) => room.assumed));
    return html`${choice}
      ${this._error ? html`<p role="alert">${t("Licht in den Räumen nicht berechnet: {error}", { error: this._error })}</p>` : nothing}
      ${this._progress !== null || !result ? html`<progress max="1" .value=${this._progress ?? 0} aria-label=${t("Berechnung läuft")}></progress>` : nothing}
      ${result
        ? html`
            ${this._renderFinding(open, open === result ? rooms : this._rooms(open))}
            ${result.assumed.length ? html`<p>${t("Als geplant gerechnet: {names}. Steht es schon, stell das beim Carport um.", { names: result.assumed.map((object) => object.name || t("Carport")).join(", ") })}</p>` : nothing}
            ${this._renderPlans(result, rooms[0].floor)}
            <div class="rooms ${this._stale ? "old" : ""}">${rooms.map((entry) => this._renderRoom(entry))}
              ${undivided.map((floor) => html`<div class="room"><button @click=${() => this._tell("plan", { id: building.id, floor })}><span>${floorShort(floor, building)}</span><span>${t("noch nicht eingeteilt")}</span></button></div>`)}</div>
            ${guessed ? html`<p>${t("Die Fenster dieser Etage hat Sunflow nur angenommen. Trag deine echten ein, dann stimmt das Bild.")}</p>
              <button class="secondary wide" @click=${() => this._tell("plan", { id: building.id, floor: guessed.floor, tool: "window" })}>${icon("window", 16)}${t("Fenster eintragen")}</button>` : nothing}
            <p>${t("Näherung ohne Möbel und Vorhänge: Ein Raum kann in Wirklichkeit eine Stufe heller oder dunkler sein. Der Unterschied zwischen beiden Plänen ist verlässlicher. Kein Nachweis für Bauantrag oder Gutachten.")}
              ${result.alone ? t("In deiner Szene stehen keine Nachbarhäuser und Bäume. Gibt es welche, ist es drinnen dunkler als hier gezeigt.") : nothing}
              ${result.floors.some(({ isAttic }) => isAttic) ? t("Im Dachgeschoss zählen nur Stellen, an denen es mindestens 1 m hoch ist.") : nothing}</p>
            <details><summary>${t("Was bedeuten die Stufen?")}</summary>
              <p>${t("Der Vergleich rechnet mit einem gleichmäßig grauen Tag mit 10 000 Lux draußen. Die Stufe eines Raums sagt, wie viel davon auf der Hälfte seiner Fläche mindestens ankommt, in Tischhöhe: dunkel unter 30 Lux, gedämpft bis 70, hell bis 150, sehr hell darüber. Zum Lesen braucht man etwa 300 Lux. Fachleute sagen Tageslichtquotient: 1 % sind hier 100 Lux. In Wohnräumen sind 0,4 bis 2 % üblich. Die Himmelsrichtung zählt dabei nicht.")}</p>
              ${result.at ? html`<p>${t("Zu einer Uhrzeit gelten dieselben Stufen in Lux, mit dem Licht, das draußen an diesem Tag üblich ist: an trüben Tagen gleichmäßig grau, an sonnigen mit Sonne aus der richtigen Richtung. Wie hell ein Raum heißt, sagt dann das Licht neben dem Sonnenfleck. Dämmerung und durchziehende Wolken zählen nicht.")}</p>` : nothing}</details>`
        : nothing}`;
  }
}

customElements.define("sf-room-light", SunflowRoomLight);
