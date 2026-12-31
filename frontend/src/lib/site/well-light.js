/**
 * What a light well, a courtyard or outside stairs leave of the light for the windows in them. A ray from the glass has to get out
 * past the walls and the steps and through the cover; what stands beyond is asked from where it leaves the ground. The rest of
 * what a window sees are the well's own walls and floor, lit by what falls into it.
 *
 * Everything in the frame wells.js tells wells in: [across, up, away].
 */
import { groundAt, wellsOf } from "./build.js";
import { angled } from "./daylight.js";
import { inBasement } from "./openings.js";
import { area, distance, inside } from "./rooms.js";
import { ALBEDO } from "./shading.js";
import { WELL_COLORS } from "./wells.js";

// What a cover lets through of light from all of the sky
const COVERS = { open: 1, grating: 0.5, glass: 0.55, lid: 0 };
// A usual grating from straight above, how deep its bars are against the gaps between them, and what gets through by their shine
const GRATING = 0.8;
const BARS = 0.67;
const SHINE = 0.1;
// Glass to walk on, seldom clean
const WALKED = 0.6;
// The light on the ground beside a house: about half of the sky, and what the wall throws back
const BESIDE = 0.55;
const PLANTS = 0.15;
const HOUSE = 0.35;
// Walls outside get dirty
const DIRT = 0.8;
// Most of what falls in lights the walls near the top, where more of it leaves again than a sphere's formula tells (against traced rays)
const STAYS = 0.8;
const RINGS = 6;
const SPOKES = 12;

/** What share of the light a painted wall throws back. */
function reflected(color) {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const value = parseInt(color.slice(at, at + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return DIRT * (0.2126 * r + 0.7152 * g + 0.0722 * b);
}

const minus = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Whether a ray meets a triangle (Möller and Trumbore). */
function meets(place, direction, [a, b, c]) {
  const [one, two] = [minus(b, a), minus(c, a)];
  const across = cross(direction, two);
  const size = dot(one, across);
  if (Math.abs(size) < 1e-9) return false;
  const from = minus(place, a);
  const u = dot(from, across) / size;
  const over = cross(from, one);
  const v = dot(direction, over) / size;
  return u >= 0 && v >= 0 && u + v <= 1 && dot(two, over) / size > 1e-6;
}

/** Whether a ray meets a step: a block over its ring, from the well's floor to its top. */
function meetsStep(place, direction, { ring, top }, foot) {
  const span = (axis) => [Math.min(...ring.map((p) => p[axis])), Math.max(...ring.map((p) => p[axis]))];
  let [near, far] = [0, Infinity];
  for (const [axis, [low, high]] of [span(0), [foot, top], span(1)].entries()) {
    if (Math.abs(direction[axis]) < 1e-9) {
      if (place[axis] < low || place[axis] > high) return false;
      continue;
    }
    const [a, b] = [(low - place[axis]) / direction[axis], (high - place[axis]) / direction[axis]];
    [near, far] = [Math.max(near, Math.min(a, b)), Math.min(far, Math.max(a, b))];
  }
  return far > near;
}

/** What a cover lets through from a direction. */
function through(cover, [across, up]) {
  if (cover === "grating") return GRATING * Math.max(1 - (BARS * Math.abs(across)) / up, SHINE);
  return cover === "glass" ? WALKED * angled(up) : COVERS[cover];
}

/**
 * The light in a well: out(place, direction) tells how far a ray goes until it is out of the ground, and the share of it the cover lets
 * through ({far, share}), or null where it does not get out; wall and floor are how bright those are under an evenly
 * bright sky of 1, sun how bright they are for the sun's light on level ground, top the middle of the ground's opening.
 */
export function wellLight(well) {
  const { bottom, top, levels, foot, steps, cover } = well;
  const next = (at) => (at + 1) % top.length;
  const edges = top.map((_, at) => at);
  const sides = edges.filter((at) => !well.house.includes(at) && at !== well.exit);
  const low = (at) => [bottom[at][0], foot, bottom[at][1]];
  const high = (at) => [top[at][0], levels[at], top[at][1]];
  const walls = sides.flatMap((at) => [[low(at), low(next(at)), high(next(at))], [low(at), high(next(at)), high(at)]]);
  // Stairs end at the ground, a step below it is left
  if (well.exit !== null) {
    const [i, j] = [well.exit, next(well.exit)];
    const [p, q] = [i, j].map((at) => [top[at][0], levels[at] - well.rim, top[at][1]]);
    walls.push([low(i), low(j), q], [low(i), q, p]);
  }
  const height = Math.max(...levels);
  const out = (place, direction) => {
    const [x, y, z] = place;
    if (y >= height) return { far: 0, share: 1 };
    if (y < foot || direction[1] <= 1e-6 || !inside(top, [x, z])) return null;
    if (walls.some((wall) => meets(place, direction, wall)) || steps.some((step) => meetsStep(place, direction, step, foot))) return null;
    const up = (height - y) / direction[1];
    // Where the ground falls away it may leave to the side before it is as high as the cover
    const aside = sides.concat(well.exit ?? []).reduce((least, at) => {
      const [[ax, az], [bx, bz]] = [top[at], top[next(at)]];
      const turn = direction[0] * (bz - az) - direction[2] * (bx - ax);
      if (Math.abs(turn) < 1e-9) return least;
      const far = ((ax - x) * (bz - az) - (az - z) * (bx - ax)) / turn;
      const along = ((ax - x) * direction[2] - (az - z) * direction[0]) / turn;
      return far > 0 && along >= 0 && along <= 1 ? Math.min(least, far) : least;
    }, Infinity);
    return aside < up ? { far: aside, share: 1 } : { far: up, share: through(cover, direction) };
  };

  const middle = [(well.from + well.to) / 2, well.depth / 2];
  let seen = 0;
  for (let ring = 0; ring < RINGS; ring += 1) {
    const flat = Math.sqrt((ring + 0.5) / RINGS);
    for (let spoke = 0; spoke < SPOKES; spoke += 1) {
      const angle = ((spoke + 0.5) / SPOKES) * 2 * Math.PI;
      // The house stands behind it
      if (Math.sin(angle) > 0) seen += out([middle[0], foot + 0.01, middle[1]], [flat * Math.cos(angle), Math.sqrt(1 - flat * flat), flat * Math.sin(angle)])?.share ?? 0;
    }
  }
  seen /= RINGS * SPOKES;
  const size = (at) => (distance(bottom[at], bottom[next(at)]) + distance(top[at], top[next(at)])) / 2 * (Math.max((levels[at] + levels[next(at)]) / 2 - foot, 0));
  const [own, beside, ground, open] = [sides.reduce((sum, at) => sum + size(at), 0), well.house.reduce((sum, at) => sum + size(at), 0), Math.abs(area(bottom)), Math.abs(area(top))];
  const back = well.walls === "planted" ? PLANTS : reflected(well.color ?? WELL_COLORS[well.walls]);
  const below = ALBEDO[well.floor] ?? 0.2;
  const whole = own + beside + ground;
  const mean = (own * back + beside * HOUSE + ground * below) / whole;
  /** What is thrown about in it of light that falls in, on every face alike (an integrating sphere's formula). */
  const about = (falls) => (STAYS * mean * falls) / (whole * (1 - mean) + open);
  const falls = open * COVERS[cover] * BESIDE;
  return {
    out, floor: below * (seen + about(falls)), wall: back * ((STAYS * Math.max(falls - ground * seen, 0)) / (own + beside) + about(falls)),
    sun: mean * ((STAYS * open) / whole + about(open)), top: [middle[0], height + 0.05, middle[1]], through: (direction) => (direction[1] > 0 ? through(cover, direction) : 0),
  };
}

/** What lies before a window in the ground without a well, as where two others leave no room for one: only what of it is above the ground sees out. */
const buried = (ground) => ({
  out: ([across, up, away]) => (up < ground(across, away) ? null : { far: 0, share: 1 }), floor: 0, wall: 0, sun: 0, top: [0, 0, 0], through: () => 0,
});

/** For a building: which light well an opening has before it (its wing or null, its facade, its number and itself), as wellLight tells it; null for none. */
export function wellLights(site, object) {
  const wells = wellsOf(site, object).map(({ wing, side, well }) => ({ wing, side, well, light: wellLight(well) }));
  return (wing, index, opening) => {
    if (index === null) return null;
    const side = opening.facade ?? "front";
    const found = wells.find((entry) => entry.wing === wing && entry.side === side && entry.well.openings.includes(index));
    if (found) return found.light;
    return inBasement(opening) ? buried(groundAt(site, object, wing, side)) : null;
  };
}
