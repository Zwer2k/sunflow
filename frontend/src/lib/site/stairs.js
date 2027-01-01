/**
 * Stairs inside a building: a rectangle in the plan of the floor they start from, with a form and the way
 * they lead up. Their steps, the line people walk and the opening above are worked out from it, alike for
 * the plan, the pictures of the forms and the scene. Plain geometry without three.js, in the building's
 * frame (see rooms.js).
 *
 * In their own frame the lowest step's edge is at the front, the first flight leads to the back, and
 * stairs that turn right turn to +x.
 */
import { floorHeight, hasFloor, storeys } from "./openings.js";
import { along, area, clearOutline, distance, heading, innerAt, innerWalls, inside, isOpen, middle, nearest, planOf, planOutline, reach, shellOf, without } from "./rooms.js";

// A riser where their number is not told, and what one step and two risers make together (metres)
const RISE = 0.175;
const STRIDE = 0.63;
// Where the attic is above, a higher storey has walls that go on up there
const STOREY = 2.8;
const FLIGHT = 1;
// Between the flights of a half turn at least, and usually
const GAP = 0.05;
const USUAL_GAP = 0.1;
// People walk in the middle of a flight, at most this far from its inside
const WALK = 0.5;
// The steps begin to turn this many before a corner, and end as many after it
const DRAWN_OUT = 2.5;
const POST = 0.08;
// How thick the ceiling is, and what stays clear below its edge
const CEILING = 0.3;
const HEADROOM = 2;
// Depth and height steps can have without a hint, and the room before the lowest one
const TREAD = [0.2, 0.37];
const STEEP = 0.21;
const BEFORE = 0.6;
const BEFORE_GOOD = 0.8;
// Flights and depths tried where a click puts stairs, from comfortable to tight (none: as it goes best with the riser)
const TRIED = [[1, null], [0.9, 0.27], [0.8, 0.25], [0.8, 0.23], [0.8, 0.21]];
const ROUND = 1.9;
/** The smallest side a staircase's rectangle can have. */
export const LEAST_STAIRS = 0.5;

const SIDES = ["back", "right", "front", "left"];
const minus = (a, b) => [a[0] - b[0], a[1] - b[1]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const cross = (a, b) => a[0] * b[1] - a[1] * b[0];
const mm = (value) => Math.round(value * 1000) / 1000 || 0;
// Up to the next centimetre, so no step gets less than asked for
const cm = (value) => Math.ceil(value * 100 - 1e-6) / 100;
const next = (side, steps) => SIDES[(SIDES.indexOf(side) + steps) % 4];
const opposite = (side) => next(side, 2);
const beside = (side, turns) => next(side, turns === "left" ? 3 : 1);
/** The axis a side is reached along: 0 to the left or right, 1 to the back or front. */
const axisOf = (side) => (side === "left" || side === "right" ? 0 : 1);
const boxOf = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
const cornersOf = (a, b) => { const [x0, z0, x1, z1] = boxOf(a, b).map(mm); return [[x0, z0], [x1, z1]]; };

/** Stairs with what is not told filled in. */
const whole = (stairs) => ({ form: "straight", up: "back", turns: "right", bend: "winders", flight: null, risers: null, ...stairs });

/** How high the stairs of a floor lead: to the next one, or up under the roof where nobody lives there. */
export function stairHeight(object, floor) {
  const heights = storeys(object);
  const high = floorHeight(object, floor) ?? heights.at(-1);
  return hasFloor(object, floor + 1) ? high : Math.min(high, STOREY);
}

/** The number of risers of stairs so high. */
export const risersOf = (stairs, height) => stairs.risers ?? Math.max(2, Math.round(height / RISE));

/** The size of a staircase's rectangle across its first flight and along it. */
function sizeOf({ corners: [low, high], up }) {
  const size = minus(high, low);
  return axisOf(up) ? size : size.reverse();
}

const TO = { back: ([x, z]) => [x, z], right: ([x, z]) => [-z, x], front: ([x, z]) => [-x, -z], left: ([x, z]) => [z, -x] };
/** The way from a staircase's own frame into the building's. */
function outOf({ corners, up, turns }) {
  const [x, z] = middle(...corners);
  return (p) => { const [a, b] = TO[up](turns === "left" ? [-p[0], p[1]] : p); return [x + a, z + b]; };
}

/** How wide a flight is, as far as the rectangle leaves room for it. */
function flightIn({ form, flight }, across, deep) {
  if (form === "straight") return across;
  return Math.min(flight ?? FLIGHT, form === "half" ? (across - GAP) / 2 : across, deep);
}
/** The width of a staircase's flights. */
export const flightOf = (stairs) => flightIn(whole(stairs), ...sizeOf(whole(stairs)));

const walkingRadius = (radius) => POST + Math.min((radius - POST) / 2, WALK);
/** The walking line's way round a corner. */
const cornerWalk = (flight) => (Math.PI / 2) * Math.min(flight / 2, WALK);

/** How deep the steps are where people walk. */
function treadIn({ form, bend }, across, deep, flight, risers) {
  if (form === "spiral") return (2 * Math.PI * walkingRadius(Math.min(across, deep) / 2)) / (risers - 1);
  if (form === "straight") return deep / (risers - 1);
  const [first, second] = [deep - flight, across - flight];
  if (bend === "landing") return form === "half" ? first / Math.max(Math.ceil((risers - 2) / 2), 1) : (first + second) / Math.max(risers - 2, 1);
  return (form === "half" ? 2 * first + across - 2 * flight + 2 * cornerWalk(flight) : first + second + cornerWalk(flight)) / (risers - 1);
}

const sums = (line) => line.reduce((all, p, index) => [...all, index ? all.at(-1) + distance(p, line[index - 1]) : 0], []);

/** The point at a length along a line. */
function pointAt(line, at) {
  const lengths = sums(line);
  const index = Math.max(lengths.findIndex((length) => length >= at - 1e-9), 1);
  const long = lengths[index] - lengths[index - 1];
  return along(line[index - 1], minus(line[index], line[index - 1]), long ? Math.min(Math.max((at - lengths[index - 1]) / long, 0), 1) : 0);
}

/** How far along a line it is met going from one point past another. */
function met(from, past, line) {
  const way = minus(past, from);
  const lengths = sums(line);
  let best = { at: Infinity, far: lengths.at(-1) };
  for (let index = 0; index + 1 < line.length; index++) {
    const leg = minus(line[index + 1], line[index]);
    const turn = cross(way, leg);
    if (Math.abs(turn) < 1e-9) continue;
    const off = minus(line[index], from);
    const [at, on] = [cross(off, leg) / turn, cross(off, way) / turn];
    if (at > 1 - 1e-6 && at < best.at && on > -1e-6 && on < 1 + 1e-6) best = { at, far: lengths[index] + on * distance(line[index], line[index + 1]) };
  }
  return best.far;
}

/** The line people walk beside the inside of flights: how long it is, and the point at a way along it. */
function walkBeside(inner, flight) {
  const off = Math.min(flight / 2, WALK);
  const round = cornerWalk(flight);
  const legs = inner.slice(1).map((p, index) => distance(p, inner[index]));
  // Each flight leads a quarter turn on from the one before
  const ways = [[0, -1], [1, 0], [0, 1]];
  const at = (far) => {
    let left = far;
    for (let index = 0; ; index++) {
      const way = ways[index];
      const out = [way[1], -way[0]];
      if (left <= legs[index] + 1e-9 || index + 1 === legs.length) return along(along(inner[index], way, Math.min(left, legs[index])), out, off);
      left -= legs[index];
      if (left <= round) return along(along(inner[index + 1], out, off * Math.cos(left / off)), way, off * Math.sin(left / off));
      left -= round;
    }
  };
  return { legs, round, at, long: legs.reduce((sum, leg) => sum + leg, 0) + round * (legs.length - 1) };
}

/** The edges between steps that turn with the corners: how far along the inside and the outside each of them ends. */
function turningEdges(inner, outer, flight, risers) {
  const walk = walkBeside(inner, flight);
  const tread = walk.long / (risers - 1);
  // Along the inside a corner has no length: the steps beside it give some of theirs
  const knots = [[0, 0]];
  let [far, inside_] = [0, 0];
  walk.legs.slice(0, -1).forEach((leg, index) => {
    const after = walk.legs[index + 1];
    const [gives, takes] = [index ? leg / 2 : leg, index + 2 < walk.legs.length ? after / 2 : after].map((free) => Math.min(free, DRAWN_OUT * tread));
    [far, inside_] = [far + leg, inside_ + leg];
    knots.push([far - gives, inside_ - gives]);
    far += walk.round;
    knots.push([far + takes, inside_ + takes]);
  });
  const [inEnd, outEnd] = [sums(inner).at(-1), sums(outer).at(-1)];
  knots.push([walk.long, inEnd]);
  return Array.from({ length: risers }, (_, index) => {
    if (index === 0) return [0, 0];
    if (index === risers - 1) return [inEnd, outEnd];
    const at = index * tread;
    const knot = Math.max(knots.findIndex(([end]) => at <= end + 1e-9), 1);
    const [[t0, u0], [t1, u1]] = [knots[knot - 1], knots[knot]];
    const u = t1 - t0 < 1e-9 ? u1 : u0 + ((u1 - u0) * (at - t0)) / (t1 - t0);
    return [u, met(pointAt(inner, u), walk.at(at), outer)];
  });
}

/** The same for straight flights with a landing in the corner; a flight too short for a step of its own belongs to it. */
function landingEdges(inner, outer, risers) {
  const [inEnd, outEnd] = [sums(inner).at(-1), sums(outer).at(-1)];
  const [first, last] = [distance(inner[0], inner[1]), distance(inner.at(-2), inner.at(-1))];
  const lower = Math.round(((risers - 2) * first) / (first + last || 1));
  const upper = risers - 2 - lower;
  return [
    ...Array.from({ length: lower + 1 }, (_, index) => Array(2).fill(lower ? (first * index) / lower : 0)),
    ...Array.from({ length: upper + 1 }, (_, index) => { const left = upper ? last * (1 - index / upper) : 0; return [inEnd - left, outEnd - left]; }),
  ];
}

/** Round stairs in their own frame: once round the post, beginning at the front. */
function roundSteps(radius, risers) {
  const angle = (step) => Math.PI / 2 + (2 * Math.PI * step) / (risers - 1);
  const at = (far, turn) => [far * Math.cos(turn), far * Math.sin(turn)];
  const parts = Math.max(2, Math.ceil(40 / (risers - 1)));
  const arc = (far, from, to) => Array.from({ length: parts + 1 }, (_, part) => at(far, angle(from + ((to - from) * part) / parts)));
  return {
    rings: Array.from({ length: risers - 1 }, (_, step) => [...arc(radius, step, step + 1), ...arc(POST, step + 1, step)]),
    walk: Array.from({ length: 49 }, (_, index) => at(walkingRadius(radius), angle(((risers - 1) * index) / 48))),
    ends: Array(2).fill([[0, POST], [0, radius]]),
  };
}

/** Stairs with flights in their own frame. */
function flightSteps({ form, bend }, across, deep, flight, risers) {
  const [x0, x1, z0, z1] = [-across / 2, across / 2, -deep / 2, deep / 2];
  const [xi, zi] = [x0 + flight, z0 + flight];
  const [outer, inner] = {
    straight: [[[x0, z1], [x0, z0]], [[x1, z1], [x1, z0]]],
    quarter: [[[x0, z1], [x0, z0], [x1, z0]], [[xi, z1], [xi, zi], [x1, zi]]],
    half: [[[x0, z1], [x0, z0], [x1, z0], [x1, z1]], [[xi, z1], [xi, zi], [x1 - flight, zi], [x1 - flight, z1]]],
  }[form];
  const edges = form === "straight" ? Array.from({ length: risers }, (_, index) => Array(2).fill((deep * index) / (risers - 1)))
    : bend === "landing" ? landingEdges(inner, outer, risers) : turningEdges(inner, outer, flight, risers);
  const between = (line, from, to) => { const lengths = sums(line); return line.filter((_, index) => lengths[index] > from + 1e-6 && lengths[index] < to - 1e-6); };
  const ends = ([u, o]) => [pointAt(inner, u), pointAt(outer, o)];
  const walk = walkBeside(inner, flight);
  return {
    rings: edges.slice(1).map((edge, index) => {
      const before = edges[index];
      const [[p, q], [r, s]] = [ends(before), ends(edge)];
      return [p, q, ...between(outer, before[1], edge[1]), s, r, ...between(inner, before[0], edge[0]).reverse()];
    }),
    walk: form === "straight" ? [[0, z1], [0, z0]] : Array.from({ length: 41 }, (_, index) => walk.at((walk.long * index) / 40)),
    ends: [edges[0], edges.at(-1)].map(ends),
  };
}

/**
 * Stairs worked out for a height: {risers, rise, tread, steps: [{ring, top}], outline, walk, flights, start, end}. The rings
 * run the way those of rooms do, top is a step's height over the floor; outline is what they stand on, flights the same as
 * rectangles [x0, z0, x1, z1]; walk is the line people go, start and end the edges of the lowest step and of the floor
 * above, [a, b].
 */
export function stairGeometry(told, height) {
  const stairs = whole(told);
  const { form } = stairs;
  const [across, deep] = sizeOf(stairs);
  const flight = flightIn(stairs, across, deep);
  const risers = risersOf(stairs, height);
  const out = outOf(stairs);
  const radius = Math.min(across, deep) / 2;
  const { rings, walk, ends } = form === "spiral" ? roundSteps(radius, risers) : flightSteps(stairs, across, deep, flight, risers);
  const [x0, x1, z0, z1] = [-across / 2, across / 2, -deep / 2, deep / 2];
  const [xi, zi] = [x0 + flight, z0 + flight];
  const [flights, outline] = form === "spiral" ? [[[-radius, -radius, radius, radius]], Array.from({ length: 40 }, (_, step) => [radius * Math.cos((step * Math.PI) / 20), radius * Math.sin((step * Math.PI) / 20)])]
    : form === "quarter" ? [[[x0, z0, xi, z1], [xi, z0, x1, zi]], [[x0, z0], [x1, z0], [x1, zi], [xi, zi], [xi, z1], [x0, z1]]]
    : [[[x0, z0, x1, z1]], [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]];
  // Mirrored ones run the other way round
  const ringOf = (points) => { const ring = points.map(out); return area(ring) < 0 ? ring.reverse() : ring; };
  return {
    risers, rise: height / risers, tread: treadIn(stairs, across, deep, flight, risers),
    steps: rings.map((ring, index) => ({ ring: ringOf(ring), top: ((index + 1) * height) / risers })), outline: ringOf(outline),
    walk: walk.map(out), flights: placed(flights, out), start: ends[0].map(out), end: ends[1].map(out),
  };
}

/** Rectangles of a staircase's own frame in the building's, without empty ones. */
const placed = (boxes, out) => boxes.filter(([x0, z0, x1, z1]) => x1 - x0 > 0.001 && z1 - z0 > 0.001).map(([x0, z0, x1, z1]) => boxOf(out([x0, z0]), out([x1, z1])));

/** What stairs leave open in the floor above, as rectangles: all but the first steps, which find room below it. */
export function stairOpening(told, height) {
  const stairs = whole(told);
  const { form } = stairs;
  const { rise, tread, flights } = stairGeometry(stairs, height);
  if (form === "spiral") return flights;
  const [across, deep] = sizeOf(stairs);
  const flight = flightIn(stairs, across, deep);
  const [x0, x1, z0, z1] = [-across / 2, across / 2, -deep / 2, deep / 2];
  const xi = x0 + flight;
  const covered = Math.max(0, Math.floor((height - CEILING - HEADROOM) / rise + 1e-6) - 1) * tread;
  const first = form === "straight" ? deep : deep - flight;
  const from = z1 - Math.min(covered, first);
  // Past the corner of an L steps of the second flight may still find room below
  const past = Math.max(covered - first - cornerWalk(flight), 0);
  return placed({
    straight: [[x0, z0, x1, from]],
    quarter: past ? [[Math.min(xi + past, x1), z0, x1, z0 + flight]] : [[x0, z0, xi, from], [xi, z0, x1, z0 + flight]],
    half: [[x0, z0, xi, from], [xi, z0, x1, z1]],
  }[form], outOf(stairs));
}

/** How deep steps are that go best with their risers. */
const comfortable = (height, risers) => STRIDE - (2 * height) / risers;

/** The kinds of stairs a rectangle can hold, with the first flight along its depth. */
function kindsIn(across, deep, risers) {
  const kinds = [];
  const add = (form, bend, flight) => kinds.push({ form, bend, flight, tread: treadIn({ form, bend }, across, deep, flight, risers) });
  // Two flights side by side, or one along a wall that turns at both its ends
  const half = across >= 1.5 && across <= 2.7 ? (across - USUAL_GAP) / 2 : deep >= 0.7 && deep <= 1.35 && across >= 2 * deep + 0.6 ? deep : 0;
  if (half >= 0.7 && deep > half - 0.001) {
    const flight = Math.floor(half * 100 + 1e-6) / 100;
    add("half", "winders", flight);
    if (deep > flight + 0.4 && across < 2 * flight + 0.5) add("half", "landing", flight);
  }
  const flight = [1, 0.9, 0.8].find((wide) => Math.min(across, deep) > wide + 0.15);
  if (flight) {
    add("quarter", "winders", flight);
    if (Math.min(across, deep) > flight + 0.4) add("quarter", "landing", flight);
  }
  return kinds;
}

/**
 * Stairs drawn from a corner at the lowest step to the opposite one: of the kinds the rectangle can hold the one that is
 * walked best. `walls` tells which of its sides lie on a wall: {back, right, front, left}; `clear` is the room around a mere line.
 */
export function drawnStairs(from, to, height, walls = {}, clear = null) {
  const size = minus(to, from).map(Math.abs);
  const ways = [to[0] < from[0] ? "left" : "right", to[1] < from[1] ? "back" : "front"];
  const longer = size[1] >= size[0] ? 1 : 0;
  const straight = { form: "straight", up: ways[longer] };
  if (Math.min(...size) < 0.4) {
    // Only a line: stairs of usual width on it, clear of the walls beside it
    const aside = longer ? [1, 0] : [0, 1];
    const end = longer ? [from[0], to[1]] : [to[0], from[1]];
    const room = (clear && reach(clear, middle(from, end), aside)) ?? [FLIGHT, FLIGHT];
    const wide = Math.max(Math.min(FLIGHT, room[0] + room[1]), LEAST_STAIRS);
    const before = Math.max(Math.min(wide / 2, room[0]), wide - room[1]);
    return { ...straight, corners: cornersOf(along(from, aside, -before), along(end, aside, wide - before)) };
  }
  const corners = cornersOf(from, to);
  const risers = risersOf({}, height);
  const kinds = Math.min(...size) < 1.25 && Math.max(...size) > 2 ? [] : [longer, 1 - longer].flatMap((axis) => {
    const [up, aside] = [ways[axis], ways[1 - axis]];
    return kindsIn(size[1 - axis], size[axis], risers).map((kind) => ({
      ...kind, up, turns: beside(up, "right") === aside ? "right" : "left",
      off: Math.abs(kind.tread - comfortable(height, risers)),
      // An L leans on the walls with its outside: beside its first flight, and where that ends
      leans: [opposite(aside), up].filter((side) => walls[side]).length,
    }));
  });
  if (!kinds.length) return { ...straight, corners };
  const { form, bend, flight, up, turns } = kinds.reduce((best, kind) => (kind.off < best.off - 0.001 || (kind.off < best.off + 0.001 && kind.leans > best.leans) ? kind : best));
  return { form, bend, flight, up, turns, corners };
}

/** The size stairs need across and along their first flight for steps of a depth. */
function needed({ form, bend, flight }, tread, risers) {
  if (form === "spiral") return [ROUND, ROUND];
  if (form === "straight") return [flight, (risers - 1) * tread];
  if (form === "half") {
    const leg = bend === "landing" ? Math.ceil((risers - 2) / 2) * tread : ((risers - 1) * tread - USUAL_GAP) / 2 - cornerWalk(flight);
    return [2 * flight + USUAL_GAP, flight + Math.max(leg, 0)];
  }
  const legs = bend === "landing" ? (risers - 2) * tread : (risers - 1) * tread - cornerWalk(flight);
  return Array(2).fill(flight + legs / 2);
}

/** Whether a rectangle lies in an outline. */
function holds(ring, [low, high]) {
  const left = without(ring, [[...low, ...high]]).reduce((sum, piece) => sum + area(piece), 0);
  return area(ring) - left > (high[0] - low[0]) * (high[1] - low[1]) - 0.01;
}

const overlap = (a, b) => Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > 0.01 && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 0.01;

/**
 * Stairs put with a click between the walls of a room: along the wall nearest to it, the lowest step where it was, up along
 * the wall's longer part, as comfortable as there is room for: {stairs, tight}; tight where none find room.
 * `doors` are the places people need at doors, `taken` those of other stairs, all [x0, z0, x1, z1]: left free where that is possible.
 */
export function proposeStairs(clear, place, height, { doors = [], taken = [] } = {}) {
  const risers = risersOf({}, height);
  const walls = clear.map((a, index) => ({ a, b: clear[(index + 1) % clear.length] }))
    .filter(({ a, b }) => distance(a, b) > LEAST_STAIRS && Math.min(...minus(a, b).map(Math.abs)) < 0.005)
    .map(({ a, b }) => ({ a, b, long: distance(a, b), ...nearest(place, a, b) })).sort((one, other) => one.away - other.away);
  const at = ({ a, b, long: whole, at: share }, form, [flight, tread], spare, squeezed = false) => {
    const long = whole - spare;
    const way = heading(a, b);
    const into = [-way[1], way[0]];
    const back = share > 0.5;
    const up = back ? [-way[0], -way[1]] : way;
    let [across, deep] = needed({ form, bend: "winders", flight }, tread ?? comfortable(height, risers), risers);
    // An L goes along the wall as far as it can
    if (form === "quarter") [across, deep] = [across + deep - Math.min(long, across + deep - flight - 0.3), Math.min(long, across + deep - flight - 0.3)];
    [across, deep] = [cm(across), form === "quarter" && deep === long ? long : cm(deep)];
    if (deep > long + 0.001 && !squeezed) return null;
    const free = Math.max(long - deep, 0);
    const before = Math.min(Math.max(whole * (back ? 1 - share : share) - spare, 0), free);
    // Those that turn do so in the room's corner where it is near
    const foot = along(back ? b : a, up, spare + (form !== "straight" && free - before < BEFORE ? free : before));
    const name = SIDES[Math.abs(up[0]) > Math.abs(up[1]) ? (up[0] > 0 ? 1 : 3) : up[1] > 0 ? 2 : 0];
    const turns = back ? "left" : "right";
    const stairs = { form, up: name, turns, bend: "winders", flight: form === "straight" ? null : flight, corners: cornersOf(foot, along(along(foot, up, deep), into, across)) };
    return { stairs, first: cornersOf(foot, along(along(foot, up, -spare), into, flight)) };
  };
  for (const [spare, avoided, beforeIt] of [[BEFORE_GOOD, [...doors, ...taken], taken], [BEFORE, taken, taken], [0, taken, []], [0, [], []]]) {
    for (const wall of walls) {
      for (const size of TRIED) {
        for (const form of ["straight", "quarter", "half"]) {
          const found = at(wall, form, size, spare);
          if (!found || !holds(clear, found.stairs.corners) || (spare && !holds(clear, found.first))) continue;
          if (beforeIt.some((box) => overlap(box, found.first.flat()))) continue;
          if (avoided.length && stairGeometry(found.stairs, height).flights.some((flight) => avoided.some((box) => overlap(box, flight)))) continue;
          return { stairs: found.stairs, tight: false };
        }
      }
    }
  }
  return walls.length ? { stairs: at(walls[0], "half", TRIED.at(-1), 0, true).stairs, tight: true } : null;
}

/** Stairs with bottom and top changed for each other. */
export function swapped(told) {
  const { form, up, turns } = whole(told);
  if (form === "straight") return { ...told, up: opposite(up) };
  return { ...told, up: form === "quarter" ? opposite(beside(up, turns)) : up, turns: turns === "right" ? "left" : "right" };
}

/** Stairs that turn the other way in the same rectangle. */
export const mirrored = (stairs) => ({ ...stairs, turns: whole(stairs).turns === "right" ? "left" : "right" });

/** Stairs a quarter turned clockwise about their middle; what lay on a wall goes back to it. */
export function turned(stairs, walls = {}) {
  const [low, high] = stairs.corners;
  const [wide, deep] = minus(high, low);
  // Rounded the same way there and back
  const by = (Math.sign(wide - deep) * Math.round(Math.abs(wide - deep) * 500)) / 1000;
  const x = walls.left ? low[0] : walls.right ? high[0] - deep : low[0] + by;
  const z = walls.back ? low[1] : walls.front ? high[1] - wide : low[1] - by;
  return { ...stairs, up: next(whole(stairs).up, 1), corners: cornersOf([x, z], [x + deep, z + wide]) };
}

/** Stairs with a rectangle of another width (axis 0) or depth (1): the side on a wall stays, else the lowest step and the first flight. */
export function sizedStairs(stairs, axis, size, walls = {}) {
  const { form, up, turns } = whole(stairs);
  const [low, high] = [0, 1].map((end) => stairs.corners[end][axis]);
  const [before, after] = axis ? ["back", "front"] : ["left", "right"];
  const between = walls[before] && walls[after];
  // Free ones without a turn stay about their middle
  const own = axisOf(up) === axis ? opposite(up) : !between && (form === "straight" || form === "spiral") ? null : opposite(beside(up, turns));
  const kept = between || !(walls[before] || walls[after]) ? own : walls[before] ? before : after;
  const grown = Math.max(size, LEAST_STAIRS) - (high - low);
  const from = kept === before ? low : kept === after ? low - grown : low - grown / 2;
  const ends = [mm(from), mm(from + high - low + grown)];
  return { ...stairs, corners: stairs.corners.map((corner, end) => corner.map((value, at) => (at === axis ? ends[end] : value))) };
}

const sizedBoth = (stairs, [across, deep], walls) => {
  const axis = axisOf(whole(stairs).up);
  return sizedStairs(sizedStairs(stairs, 1 - axis, across, walls), axis, deep, walls);
};

/** Whether flights so wide make sense in a rectangle, however deep the steps get. */
function suits({ form }, across, deep, flight) {
  if (form === "spiral") return Math.abs(across - deep) < 0.3;
  if (form === "straight") return across <= 1.5;
  const free = across - (form === "half" ? 2 : 1) * flight;
  return form === "half" ? free >= GAP - 0.001 && free <= 0.6 : free > 0.1 && deep - flight > 0.1;
}

/** Stairs with another form or corner: in the same place where that gives steps to walk on, else as large as they need, from the lowest step on. */
export function formedStairs(told, change, height, walls = {}) {
  const before = whole(told);
  const [across, deep] = sizeOf(before);
  const usual = before.form === "straight" ? Math.min(Math.max(across, 0.7), 1.3) : before.flight ?? FLIGHT;
  const stairs = { ...before, ...change };
  stairs.flight = stairs.form === "half" || stairs.form === "quarter" ? usual : null;
  const risers = risersOf(stairs, height);
  const tread = treadIn(stairs, across, deep, flightIn(stairs, across, deep), risers);
  if (suits(stairs, across, deep, usual) && tread >= TREAD[0] && tread <= TREAD[1]) return stairs;
  return sizedBoth(stairs, needed({ ...stairs, flight: usual }, comfortable(height, risers), risers).map(cm), walls);
}

/** Stairs with steps of another depth: they get longer or shorter, an L in its second flight. */
export function treadedStairs(told, tread, height, walls = {}) {
  const stairs = whole(told);
  const { form, bend } = stairs;
  const risers = risersOf(stairs, height);
  const [across, deep] = sizeOf(stairs);
  const flight = flightIn(stairs, across, deep);
  if (form === "straight") return sizedBoth(told, [across, (risers - 1) * tread], walls);
  if (form === "spiral") {
    const wide = 2 * Math.min(2 * (((risers - 1) * tread) / (2 * Math.PI)) - POST, POST + 2 * WALK);
    return sizedBoth(told, [wide, wide], walls);
  }
  const kept = { ...told, flight };
  if (form === "half") {
    const leg = bend === "landing" ? Math.max(Math.ceil((risers - 2) / 2), 1) * tread : ((risers - 1) * tread - across) / 2 + flight - cornerWalk(flight);
    return sizedBoth(kept, [across, flight + Math.max(leg, 0)], walls);
  }
  const legs = bend === "landing" ? Math.max(risers - 2, 1) * tread : (risers - 1) * tread - cornerWalk(flight);
  // The first flight gets shorter only where the second one is used up
  const first = Math.min(deep - flight, Math.max(legs, 0));
  return sizedBoth(kept, [flight + Math.max(legs - first, 0), flight + first], walls);
}

/** The stairs that start on a floor. */
export const stairsOn = (object, floor) => (object.plans ?? []).find((plan) => plan.floor === floor)?.stairs ?? [];

/** What the stairs from below leave open in a floor: [{stairs, index, boxes}]. */
export function openingsIn(object, floor) {
  if (!hasFloor(object, floor - 1)) return [];
  const height = stairHeight(object, floor - 1);
  return stairsOn(object, floor - 1).map((stairs, index) => ({ stairs, index, boxes: stairOpening(stairs, height) }));
}

/** What of a floor is no floor to stand on: the stairs that start there, and the openings of those from below. */
export const takenOn = (object, floor) => [
  ...stairsOn(object, floor).flatMap((stairs) => stairGeometry(stairs, stairHeight(object, floor)).flights), ...openingsIn(object, floor).flatMap(({ boxes }) => boxes),
];

/** The area between a room's walls that rectangles leave free. */
export const freeArea = (clear, boxes) => without(clear, boxes).reduce((sum, ring) => sum + Math.max(area(ring), 0), 0);

/** Whether a wall from a to b stands over one of some rectangles, by more than a trifle. */
export function standsOver({ a, b }, boxes, thick) {
  const way = heading(a, b);
  const aside = [(-way[1] * thick) / 2, (way[0] * thick) / 2];
  const strip = [minus(a, aside), minus(b, aside), along(b, aside, 1), along(a, aside, 1)];
  return boxes.some(([x0, z0, x1, z1]) => freeArea(strip, [[x0 + 0.03, z0 + 0.03, x1 - 0.03, z1 - 0.03]]) < area(strip) - 0.002);
}

/**
 * What about stairs does not add up, only the first of it: {type}, for steps with their {size}. They reach out of the house
 * ("outside"), there is no floor above them ("above") or no room before the lowest step ("before"), the steps are too
 * "shallow", "deep" or "steep", or a "wall" of the floor above stands over the opening.
 */
export function stairTrouble(object, floor, told) {
  const stairs = whole(told);
  const { outline, outer, inner } = shellOf(object, floor);
  if (!holds(outline, stairs.corners)) return { type: "outside" };
  const leads = hasFloor(object, floor + 1);
  if (leads && !inside(planOutline(object, floor + 1), middle(...stairs.corners))) return { type: "above" };
  const height = stairHeight(object, floor);
  const { rise, tread, start } = stairGeometry(stairs, height);
  if (stairs.form !== "spiral") {
    const back = TO[stairs.up]([0, 1]);
    const at = along(middle(...start), back, 0.02);
    const clear = planOf(object, floor).rooms.map((room) => clearOutline(room.points, outline, outer, inner)).find((ring) => inside(ring, at));
    if ((clear ? reach(clear, at, back)?.[1] ?? 0 : 0) < BEFORE - 0.03) return { type: "before" };
    if (tread < TREAD[0] - 0.0005) return { type: "shallow", size: tread };
    if (tread > TREAD[1] + 0.0005) return { type: "deep", size: tread };
  }
  if (rise > STEEP + 0.0005) return { type: "steep", size: rise };
  if (!leads) return null;
  const boxes = stairOpening(stairs, height);
  const above = shellOf(object, floor + 1);
  return innerWalls(planOf(object, floor + 1), above.outline).some((wall) => !isOpen(above.inner, wall.a, wall.b) && standsOver(wall, boxes, innerAt(above.inner, wall.a, wall.b))) ? { type: "wall" } : null;
}
