/**
 * Daylight in a room on an evenly grey day (the CIE's overcast sky), as the share of the light outside that
 * arrives at the height of a table: the daylight factor in percent. Plain geometry without three.js; what
 * stands outside is asked by the caller, ray by ray (room-light.js).
 *
 * A window's frame: x to the right seen from outside, y up from the floor, both on the wall's outside, and out.
 */
import { crossings } from "./openings.js";
import { distance, doorPane, heading } from "./rooms.js";

// Height of a table (metres); everything about brightness is meant there
export const TABLE = 0.85;
// What the glass lets through, and what dirt leaves of it
const GLASS = 0.7;
const DIRT = 0.92;
// Frames: both sides of a window together, a post between panes, a bar between small ones (metres)
const RIM = 0.24;
const POST = 0.12;
const BAR = 0.03;
const PANE = 0.5;
// How bright what stands outside is against the sky's middle, and the dark underside of modules
const STANDS = 0.1;
const UNDERSIDE = 0.02;
// and that of an awning's cloth, which lets some light through
const CLOTH = 0.08;
// Glass cells for the light at one place are at most this large (metres), and share their rays in so many groups
const CELL = 0.1;
const ACROSS = 4;
const UP = 3;
const INNER_GLASS = 0.6;

/** From where on a room is dim, bright and very bright (percent of the light outside). */
export const LEVELS = [0.3, 0.7, 1.5];
/** Enough to read by without a lamp: 300 lux where there are 10 000 outside. */
export const READING = 3;

/** The step a value belongs to: 0 dark to 3 very bright. */
export const level = (value) => LEVELS.filter((from) => value >= from).length;

/** What glass lets through at an angle, against light falling on it straight (c: the cosine). */
export const angled = (c) => 1.018 * c * (1 + Math.max(1 - c * c, 0) ** 1.5);
/** How bright the grey sky is at a height (its sine), against a white surface outside. */
export const greySky = (sine) => (3 / 7) * (1 + 2 * sine);

/** The light on open ground under an evenly grey sky by the sun's height (its sine), in lux: the formula of DIN 5034. */
export const greyOutside = (sine) => (sine > 0 ? 300 + 21000 * sine : 0);
/** The same under a clear sky: from the blue sky alone, and from the sun on a face turned to it (formulas of the IES). */
export const clearOutside = (sine) => (sine > 0 ? { sky: 800 + 15500 * Math.sqrt(sine), sun: 127500 * Math.exp(-0.21 / sine) } : { sky: 0, sun: 0 });
/** Outside in the light the comparison of rooms is made for, in lux: a daylight factor of 1 % is a hundredth of it. */
export const COMPARED = 10000;

/** What a pane without a frame of its own lets through, as in a door. */
export const BARE = GLASS * DIRT;

/** The share of a window's light its frame and its glass leave. */
export function throughWindow({ width, height, columns = 1, rows = 1 }) {
  const clear = (size, count) => size - RIM - (count - 1) * (size / count >= PANE ? POST : BAR);
  return BARE * Math.max((clear(width, columns) * clear(height, rows)) / (width * height), 0.2);
}

/**
 * What a direction brings as it stands, with the planned modules, with the awnings out and with both. bright: its light if the sky were free,
 * all: the same with a sky of 1; free: the share of the sky left by what stands there, modules, awning: what the planned ones and the awnings leave of it;
 * standing: how bright what stands there is.
 */
export function brightness(bright, all, free, modules, awning = 1, standing = STANDS) {
  const stands = all * standing * (1 - free);
  const under = (above, cloth) => bright * free * above * cloth + stands + all * free * (UNDERSIDE * (1 - above) + CLOTH * above * (1 - cloth));
  return [under(1, 1), under(modules, 1), under(1, awning), under(modules, awning)];
}

/**
 * The parts of a window a place inside sees, each {sky, all, x, y, dir, at}: the light it brings with the grey sky and with one
 * of 1, its middle on the glass, the direction [across, up, out] there and where the ray leaves the wall [x, y].
 * px, py: the place in the window's frame, deep: its distance to the wall's outside. hole: the opening in the wall in the same
 * terms, where the glass is only a part of it. rise: how much height a way along the frame's up and out gains, as in a slope. isSeen: whether
 * the place sees a point [x, y] of the glass.
 */
export function glassParts(window, outer, px, py, deep, isSeen = null) {
  const { outline, x0, x1, y0, y1, reveal, hole = window, rise = [1, 0] } = window;
  if (deep <= outer) return [];
  const dz = deep - reveal;
  // The wall's inner and outer edge cut the glass, as seen from the place
  const [near, far] = [(outer - reveal) / dz, reveal / dz];
  const from = (edge, wall, p) => Math.max(edge, (wall - p * near) / (1 - near), (wall + p * far) / (1 + far));
  const to = (edge, wall, p) => Math.min(edge, (wall - p * near) / (1 - near), (wall + p * far) / (1 + far));
  const [ax, bx, ay, by] = [from(x0, hole.x0, px), to(x1, hole.x1, px), Math.max(from(y0, hole.y0, py), rise[1] ? -Infinity : py), to(y1, hole.y1, py)];
  if (bx - ax < 1e-4 || by - ay < 1e-4) return [];
  const on = (value, a, b) => Math.abs(value - a) < 1e-6 || Math.abs(value - b) < 1e-6;
  const within = (ring, [left, right, low, high]) => {
    const plain = ring.length === 4 && ring.every(([x, y]) => on(x, left, right) && on(y, low, high));
    return (x, y) => plain || crossings(ring, 1, y).some(([a, b]) => x >= a && x <= b);
  };
  const clear = within(outline, [x0, x1, y0, y1]);
  const open = within(hole.outline, [hole.x0, hole.x1, hole.y0, hole.y1]);
  const [columns, rows] = [Math.max(ACROSS, Math.ceil((bx - ax) / CELL)), Math.max(UP, Math.ceil((by - ay) / CELL))];
  const cell = ((bx - ax) * (by - ay)) / columns / rows;
  const sums = Array.from({ length: ACROSS * UP }, () => ({ sky: 0, all: 0 }));
  for (let row = 0; row < rows; row++) {
    for (let column = 0; column < columns; column++) {
      const [x, y] = [ax + ((bx - ax) * (column + 0.5)) / columns, ay + ((by - ay) * (row + 0.5)) / rows];
      const [dx, dy] = [x - px, y - py];
      if (!clear(x, y) || !open(x - dx * near, y - dy * near) || !open(x + dx * far, y + dy * far)) continue;
      const square = dx * dx + dy * dy + dz * dz;
      const long = Math.sqrt(square);
      const sine = (dy * rise[0] + dz * rise[1]) / long;
      if (sine <= 0 || (isSeen && !isSeen(x, y))) continue;
      const light = (sine * (dz / long) * cell * angled(dz / long)) / square / Math.PI;
      const sum = sums[Math.floor((row * UP) / rows) * ACROSS + Math.floor((column * ACROSS) / columns)];
      sum.sky += light * greySky(sine);
      sum.all += light;
    }
  }
  return sums.flatMap((sum, index) => {
    if (!sum.all) return [];
    const [column, row] = [index % ACROSS, Math.floor(index / ACROSS)];
    // Every ray at a height and a side of its own, so an edge outside does not fall on several at once
    const x = ax + ((bx - ax) * (column + (((2 * row) % UP) + 0.5) / UP)) / ACROSS;
    const y = ay + ((by - ay) * (row + (((3 * column) % ACROSS) + 0.5) / ACROSS)) / UP;
    const [dx, dy] = [x - px, y - py];
    const long = Math.hypot(dx, dy, dz);
    return [{ ...sum, x, y, dir: [dx / long, dy / long, dz / long], at: [x + dx * far, y + dy * far] }];
  });
}

/**
 * How much light gets from p to q ([x, height, z] in the building's frame) through a floor's inner walls: 1, less in a glass
 * door, 0 where a wall or a closed door is in the way. walls: as innerWalls gives them, each with its doors and how thick it is.
 */
export function throughWalls(walls, p, q) {
  let share = 1;
  for (const { a, b, doors, thick } of walls) {
    const way = heading(a, b);
    const off = ([x, , z]) => (z - a[1]) * way[0] - (x - a[0]) * way[1];
    const [from, to] = [off(p), off(q)];
    if ((from > 0) === (to > 0)) continue;
    const place = (side) => {
      const at = (from - side) / (from - to);
      return [(p[0] + (q[0] - p[0]) * at - a[0]) * way[0] + (p[2] + (q[2] - p[2]) * at - a[1]) * way[1], p[1] + (q[1] - p[1]) * at];
    };
    const [at] = place(0);
    if (at < 0 || at > distance(a, b)) continue;
    const faces = [place(thick / 2), place(-thick / 2)];
    const door = doors.find((entry) => {
      const middle = (entry.at[0] - a[0]) * way[0] + (entry.at[1] - a[1]) * way[1];
      const pane = doorPane(entry, way);
      return pane && faces.every(([x, y]) => x - middle > pane[0] && x - middle < pane[2] && y >= pane[1] && y < pane[3]);
    });
    if (!door) return 0;
    share *= doorLight(door);
  }
  return share;
}

/**
 * How much of what lights a table comes through an upright pane, if everything around it is equally bright: half where the
 * table touches the pane. away: the distance to its plane, x0, x1 its sides and y0, y1 its height, all from the table.
 */
export function paneSeen(away, x0, x1, y0, y1) {
  if (y1 <= 0) return 0;
  const deep = Math.max(Math.abs(away), 1e-6);
  const edge = (y) => {
    const far = Math.hypot(deep, y);
    return ((Math.atan(x1 / far) - Math.atan(x0 / far)) * deep) / far;
  };
  return (edge(Math.max(y0, 0)) - edge(y1)) / (2 * Math.PI);
}

/**
 * How much of what lights a table comes through an opening in the ceiling, if everything around it is equally bright.
 * high: how far it is above the table, x0, x1, z0, z1 its sides, all from the table.
 */
export function ceilingSeen(high, x0, x1, z0, z1) {
  const corner = (x, z) => {
    const [a, b] = [Math.hypot(high, x), Math.hypot(high, z)];
    return ((x / a) * Math.atan(z / a) + (z / b) * Math.atan(x / b)) / (2 * Math.PI);
  };
  return corner(x1, z1) - corner(x0, z1) - corner(x1, z0) + corner(x0, z0);
}

/** What a door inside lets through. */
export const doorLight = (door) => ({ door: 0, glass: INNER_GLASS, open: 1 })[door.type ?? "door"];

/** Solves linear equations (Gauss with pivots): matrix times x is right. */
export function solved(matrix, right) {
  const rows = matrix.map((row, index) => [...row, right[index]]);
  for (let column = 0; column < rows.length; column++) {
    const best = rows.slice(column).reduce((found, row, index) => (Math.abs(row[column]) > Math.abs(rows[found][column]) ? column + index : found), column);
    [rows[column], rows[best]] = [rows[best], rows[column]];
    rows.forEach((row, index) => {
      if (index === column) return;
      const times = row[column] / rows[column][column];
      for (let at = column; at < row.length; at++) row[at] -= times * rows[column][at];
    });
  }
  return rows.map((row, index) => row.at(-1) / row[index]);
}

export function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const half = sorted.length / 2;
  return sorted.length % 2 ? sorted[Math.floor(half)] : (sorted[half - 1] + sorted[half]) / 2;
}
