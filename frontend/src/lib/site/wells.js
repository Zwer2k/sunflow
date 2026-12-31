/**
 * Light wells, sunken courtyards and outside stairs before windows and doors that lie below the ground, as plain geometry (metres, no
 * three.js). Everything is told in the facade's frame: across from its middle to the right seen from outside, away
 * from the wall, up from the height the building stands at. `ground(across, away)` gives the ground's height there.
 */
import { BASEMENT, covered, facadeLength, openingBottom, openingSize } from "./openings.js";

/** How thick a well's walls are. */
export const WELL_WALL = 0.1;
/** The colours of its walls where none is chosen. */
export const WELL_COLORS = { concrete: "#b3b0a8", stone: "#8f8a80" };
// The ground is looked at this far before the wall
const BEFORE = 0.25;
// What is less than this under the ground lies free
const UNDER = 0.02;
const STEP_RISE = 0.18;
const STEP_TREAD = 0.27;
const ROUND = 16;
// Less than this left beside another well is none
const LEAST = 0.2;

/** The settings of a well with those that depend on its opening filled in. */
export function wellSettings(opening) {
  const window = (opening.type ?? "window") === "window";
  const own = opening.well ?? {};
  const { width } = openingSize(opening);
  const stairs = own.stairs ?? null;
  return {
    width: own.width ?? Math.round((width + (window ? 0.2 : 0.4)) * 100) / 100, depth: own.depth ?? (window ? 0.6 : 1.2), offset: own.offset ?? 0, below: own.below ?? (window ? 0.15 : 0),
    rim: own.rim ?? 0.05, shape: stairs ? "rectangle" : own.shape ?? "rectangle", splay: stairs ? 0 : own.splay ?? 0, splay_sides: stairs ? 0 : own.splay_sides ?? 0, walls: own.walls ?? "concrete", floor: own.floor ?? "concrete",
    cover: stairs ? "open" : own.cover ?? (window ? "grating" : "open"), railing: own.railing ?? (window ? 0 : 0.9), color: own.color ?? null,
    stairs: stairs && { to: stairs.to ?? "right", width: stairs.width ?? null, steps: stairs.steps ?? null, tread: stairs.tread ?? STEP_TREAD },
  };
}

/** How high the ground stands before an opening, at its highest. */
export function groundBefore(opening, ground) {
  const [x, half] = [opening.offset ?? 0, openingSize(opening).width / 2];
  return Math.max(...[-half, 0, half].map((aside) => ground(x + aside, BEFORE)));
}

/** Where a well lies and how deep, before it gets its form; null where its opening needs none. */
function wanted(owner, opening, index, ground) {
  const basement = (opening.floor ?? 0) === BASEMENT;
  if (basement ? !owner.basement : !opening.well) return null;
  const settings = wellSettings(opening);
  const edge = openingBottom(owner, opening);
  const foot = edge - settings.below;
  if ((opening.well ? foot : edge) > groundBefore(opening, ground) - UNDER) return null;
  const middle = (opening.offset ?? 0) + settings.offset;
  return { ...settings, own: Boolean(opening.well), openings: [index], foot, from: middle - settings.width / 2, to: middle + settings.width / 2 };
}

/** Corners [across, away] in order, the first two along the wall; each once. */
function cornersOf({ from, to, depth, shape }) {
  if (shape === "round") {
    const arc = Array.from({ length: ROUND - 1 }, (_, step) => ((step + 1) / ROUND) * Math.PI);
    return [[from, 0], [to, 0], ...arc.map((angle) => [(from + to) / 2 + ((to - from) / 2) * Math.cos(angle), depth * Math.sin(angle)])];
  }
  if (shape === "slanted") {
    const [aside, back] = [(to - from) / 4, depth * 0.4];
    return [[from, 0], [to, 0], [to, back], [to - aside, depth], [from + aside, depth], [from, back]];
  }
  return [[from, 0], [to, 0], [to, depth], [from, depth]];
}

/** Outside stairs from a landing up to the ground: the outline of both, its edge they end at, and the steps as {ring, top}. */
function climb({ from, to, depth, foot, stairs }, ground) {
  const out = stairs.to === "out";
  const wide = Math.min(stairs.width ?? Infinity, out ? to - from : depth);
  const middle = (from + to) / 2;
  // Along the run and across it, as places before the facade
  const place = {
    out: (along, across) => [middle - wide / 2 + across, depth + along],
    right: (along, across) => [to + along, across],
    left: (along, across) => [from - along, across],
  }[stairs.to];
  let [count, run] = [1, 0];
  let rise = 0;
  // How high the ground is where they end depends on how long they are
  for (let turn = 0; turn < 3; turn += 1) {
    const height = Math.max(ground(...place(run + 0.05, wide / 2)) - foot, 0.05);
    count = stairs.steps ?? Math.max(1, Math.round(height / STEP_RISE));
    rise = height / count;
    run = (count - 1) * stairs.tread;
  }
  const rect = (a, b) => [place(a, 0), place(b, 0), place(b, wide), place(a, wide)];
  const steps = Array.from({ length: count - 1 }, (_, step) => ({ ring: rect(step * stairs.tread, (step + 1) * stairs.tread), top: foot + (step + 1) * rise }));
  const [p, q] = [place(run, 0), place(run, wide)];
  const ring = {
    out: [[from, 0], [to, 0], [to, depth], place(0, wide), q, p, place(0, 0), [from, depth]],
    right: [[from, 0], p, q, place(0, wide), [to, depth], [from, depth]],
    left: [p, [to, 0], [to, depth], [from, depth], place(0, wide), q],
  }[stairs.to];
  const near = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-4;
  const corners = ring.filter((corner, at) => !near(corner, ring[(at + ring.length - 1) % ring.length]));
  const exit = corners.findIndex((a, at) => {
    const b = corners[(at + 1) % corners.length];
    return (near(a, p) && near(b, q)) || (near(a, q) && near(b, p));
  });
  return { corners, exit, steps, rise };
}

/** The well in its form: bottom and top (corners [across, away] in the same order), levels (its walls' height at each corner of the top), house (its edges along the building's wall, which reaches half as far to each side), exit (the edge stairs end at, or null) and steps. */
function formed(well, ground, half) {
  const climbed = well.stairs ? climb(well, ground) : null;
  const corners = climbed?.corners ?? cornersOf(well);
  const [middle, wide] = [(well.from + well.to) / 2, well.to - well.from];
  const lean = 1 + (2 * well.splay_sides) / wide;
  // Past the building's corners it has a wall of its own there, too
  const ends = [-half, half].map((end) => middle + (end - middle) / lean).filter((at) => at > corners[0][0] + 0.01 && at < corners[1][0] - 0.01);
  const bottom = [corners[0], ...ends.map((at) => [at, 0]), ...corners.slice(1)];
  const top = bottom.map(([across, away]) => [middle + (across - middle) * lean, away * (1 + well.splay / well.depth)]);
  const house = Array.from({ length: ends.length + 1 }, (_, at) => at).filter((at) => Math.abs(top[at][0] + top[at + 1][0]) / 2 < half);
  const levels = top.map(([across, away]) => Math.max(ground(across, away), well.foot) + well.rim);
  const xs = top.map(([across]) => across);
  return { ...well, bottom, top, levels, house, exit: climbed ? climbed.exit + (climbed.exit > 0 ? ends.length : 0) : null, steps: climbed?.steps ?? [], rise: climbed?.rise ?? null, span: [Math.min(...xs), Math.max(...xs)] };
}

/**
 * The wells before a facade. Each keeps clear of the ones before it: outside stairs come first, then wells set by
 * hand; windows standing in one need none, and plain wells that meet become one.
 */
export function wellsOn(owner, side, ground) {
  const wings = covered(owner, side, BASEMENT);
  const half = facadeLength(owner, side) / 2;
  const all = (owner.openings ?? []).map((opening, index) => ((opening.facade ?? "front") === side ? wanted(owner, opening, index, ground) : null)).filter(Boolean);
  const rank = (well) => (well.stairs ? 0 : well.own ? 1 : 2);
  const kept = [];
  for (const well of all.sort((a, b) => rank(a) - rank(b))) {
    const { offset = 0, ...opening } = owner.openings[well.openings[0]];
    const aside = openingSize(opening).width / 2;
    const home = rank(well) === 2 && kept.find((other) => offset - aside > other.from - 0.01 && offset + aside < other.to + 0.01 && other.foot <= well.foot + 0.16);
    if (home) {
      home.openings.push(...well.openings);
      continue;
    }
    const meets = rank(well) === 2 && kept.findIndex((other) => rank(other) === 2 && well.from < other.to + 2 * WELL_WALL && well.to > other.from - 2 * WELL_WALL);
    if (meets !== false && meets >= 0) {
      const other = kept[meets];
      kept[meets] = formed({
        ...other, openings: [...other.openings, ...well.openings], from: Math.min(well.from, other.from), to: Math.max(well.to, other.to),
        depth: Math.max(well.depth, other.depth), foot: Math.min(well.foot, other.foot),
      }, ground, half);
      continue;
    }
    let { from, to } = well;
    for (const [start, end] of [...wings, ...kept.map(({ span }) => [span[0] - 2 * WELL_WALL, span[1] + 2 * WELL_WALL])]) {
      if (start >= to || end <= from) continue;
      if (offset < (start + end) / 2) to = Math.min(to, start);
      else from = Math.max(from, end);
    }
    if (to - from >= LEAST) kept.push(formed({ ...well, from, to }, ground, half));
  }
  return kept;
}
