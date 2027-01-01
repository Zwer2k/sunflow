/**
 * The inside of a building as a floor plan: rooms as outlines that share their walls, doors in the
 * walls between them, and what an editor does with them (divide a room, join two, move a wall). Plain
 * geometry without three.js, in the building's own frame: [x, z] in metres from its middle, x to the
 * right and z to the front (the street), so a drawing with z downwards shows the front at the bottom.
 *
 * A room's outline runs along the middle of the walls between rooms and along the outside of the outer
 * walls. What is left between the walls' faces is worked out from it (clearOutline).
 */
import { BASEMENT, STILE, atticOf, autoOpenings, crossings, floorBase, floorsOf, glassIn, hasFloor, inBasement, openingBottom, openingSize, storeys, stretches, wingOwner } from "./openings.js";

// Corners are kept to 5 mm, so walls of 11.5 or 17.5 cm leave the clear distance typed: nearer than
// this they are one, and one this near a wall is on it (metres)
const GRID = 0.005;
const NEAR = 0.0045;
// Edges of a building's parts that miss each other by less stand in one line ...
const MEET = 0.02;
// ... so what is on one of them may be this far from the edge itself
const BESIDE = MEET + NEAR;
export const OUTER_WALL = 0.36;
export const INNER_WALL = 0.12;
// The narrowest a room may get between the faces of its walls
const NARROWEST = 0.2;
// Walls of different thickness meet in a step where they turn by less (sine of the angle): their faces would cross far away
const FLAT = 0.2;
// What a door keeps clear of the walls at the ends of its own, and the narrowest one
const DOOR_CLEAR = 0.03;
export const DOOR_LEAST = 0.5;
// Stairs this near to a wall's face lean on it, with at least so much of their side
const LEANS = 0.03;
const LEANS_LEAST = 0.2;
// Between two walls they get wider or narrower with them, by no more than this and never so narrow
const STRETCHES = 0.5;
const NARROW_STAIRS = 0.6;
// Away from the house in a wing's own direction, in the building's frame
const SIDES = ["front", "back", "left", "right"];
const WING_AWAY = { front: [0, 1], right: [1, 0], back: [0, -1], left: [-1, 0] };

// The same half step always goes the same way, whatever was worked out with it
const snapped = (value) => Math.round(value / GRID + 1e-6) / Math.round(1 / GRID);
const point = ([x, z]) => [snapped(x), snapped(z)];
const same = (a, b) => Math.abs(a[0] - b[0]) < NEAR && Math.abs(a[1] - b[1]) < NEAR;
const minus = (a, b) => [a[0] - b[0], a[1] - b[1]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const cross = (a, b) => a[0] * b[1] - a[1] * b[0];
export const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
/** A point some way from another in a direction. */
export const along = (from, direction, by) => [from[0] + direction[0] * by, from[1] + direction[1] * by];
export const middle = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
export const heading = (a, b) => {
  const long = distance(a, b) || 1;
  return [(b[0] - a[0]) / long, (b[1] - a[1]) / long];
};
const edges = (ring) => ring.map((a, index) => [a, ring[(index + 1) % ring.length]]);

/** The way round an outline. */
const round = (ring) => edges(ring).reduce((sum, [a, b]) => sum + distance(a, b), 0);

/** Area of an outline, positive when it runs the way all of them do here. */
export function area(ring) {
  return edges(ring).reduce((sum, [a, b]) => sum + cross(a, b), 0) / 2;
}

/** Where on a wall from a to b the nearest place to a point is (0 to 1), and how far it is away. */
export function nearest(p, a, b) {
  const way = minus(b, a);
  const long = dot(way, way);
  const at = long ? Math.min(Math.max(dot(minus(p, a), way) / long, 0), 1) : 0;
  const place = [a[0] + way[0] * at, a[1] + way[1] * at];
  return { at, place, away: distance(p, place) };
}

const isOn = (p, a, b) => nearest(p, a, b).away < NEAR;
const onRing = (p, ring, near = NEAR) => edges(ring).some(([a, b]) => nearest(p, a, b).away < near);
/** Whether a stretch lies on one edge of an outline. */
const liesOn = (a, b, ring) => edges(ring).some(([c, d]) => isOn(a, c, d) && isOn(b, c, d));

export function inside(ring, p) {
  return crossings(ring, 1, p[1]).some(([from, to]) => p[0] >= from && p[0] <= to);
}

/** An outline without corners that are none: points falling together, lying straight between their neighbours, or at the tip of a way out and back. */
export function tidy(ring) {
  let kept = ring;
  for (let count = 0; kept.length >= 3 && kept.length !== count;) {
    count = kept.length;
    kept = kept.filter((p, index) => !same(p, kept[(index + kept.length - 1) % kept.length]));
    const all = kept;
    kept = all.filter((p, index) => {
      const [before, after] = [all[(index + all.length - 1) % all.length], all[(index + 1) % all.length]];
      return Math.abs(cross(heading(before, p), heading(p, after))) > 0.002;
    });
  }
  return kept.length >= 3 ? kept : ring;
}

/** An outline with further points put in where they lie on its edges. */
function noded(ring, points) {
  return edges(ring).flatMap(([a, b]) => {
    const between = points.filter((p) => isOn(p, a, b) && !same(p, a) && !same(p, b));
    const sorted = between.map((p) => [nearest(p, a, b).at, p]).sort((p, q) => p[0] - q[0]).map(([, p]) => p);
    return [a, ...sorted.filter((p, index) => index === 0 || !same(p, sorted[index - 1]))];
  });
}

/** Whether an outline is one a room can have: not crossing or touching itself, running the right way, nowhere narrower than told. */
function sound(ring, least = 0) {
  if (ring.length < 3 || area(ring) < Math.max(least * least, 0.001)) return false;
  const all = edges(ring);
  if (all.some(([a, b]) => distance(a, b) < NEAR)) return false;
  for (let i = 0; i < all.length; i++) {
    for (let j = i + 1; j < all.length; j++) {
      const [[a, b], [c, d]] = [all[i], all[j]];
      const next = j === i + 1 || (i === 0 && j === all.length - 1);
      if (next) continue;
      const side = (p, q, r) => cross(minus(q, p), minus(r, p));
      if (side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0) return false;
      if (isOn(c, a, b) || isOn(d, a, b) || isOn(a, c, d) || isOn(b, c, d)) return false;
      // Edges running back beside each other leave a sliver between them, or nothing at all
      const way = heading(a, b);
      if (dot(way, heading(c, d)) > -0.99) continue;
      const [from, to] = [Math.max(0, dot(minus(d, a), way)), Math.min(distance(a, b), dot(minus(c, a), way))];
      const apart = cross(way, minus(c, a));
      if (to - from < NEAR || Math.abs(apart) >= Math.max(least - 0.001, NEAR)) continue;
      if (Math.abs(apart) < NEAR || inside(ring, along(along(a, way, (from + to) / 2), [-way[1], way[0]], apart / 2))) return false;
    }
  }
  return true;
}

/**
 * How thick the outer walls of some parts of a building are: a number where all are alike, else the usual thickness with
 * the facades [{a, b, by}] each has one for. Read with thickAt. The walls of a basement may all have one of their own.
 */
function outersOf(object, parts, floor) {
  if (floor === BASEMENT && object.basement?.outer_wall) return object.basement.outer_wall;
  const usual = object.outer_wall ?? OUTER_WALL;
  if (!parts.some(({ owner }) => Object.keys(owner.outer_walls ?? {}).length)) return usual;
  const facades = parts.flatMap(({ wing, owner, half, out }) => SIDES.filter((side) => wing === null || side !== "back").map((side) => {
    const reaches = side === "left" || side === "right" ? half[1] : half[0];
    const [a, b] = [-reaches, reaches].map((x) => out(FACADES[side](half, x)));
    return { a, b, by: owner.outer_walls?.[side] ?? usual };
  }));
  return { usual, facades };
}

/** How thick the outer wall is at a place on a floor's outside; at a corner the thicker of the two. */
export function thickAt(outer, p) {
  if (typeof outer === "number") return outer;
  const here = outer.facades.filter(({ a, b }) => nearest(p, a, b).away < BESIDE).map(({ by }) => by);
  return here.length ? Math.max(...here) : outer.usual;
}

/** Where the thickness of the outer walls may change besides at corners: a wing can continue a facade straight on. */
const joints = (outer) => (typeof outer === "number" ? [] : outer.facades.flatMap(({ a, b }) => [a, b]));

/** The outer walls of a floor as stretches of one thickness, in order round it: [{a, b, by}]. */
export function outerWalls({ outline, outer }) {
  return edges(outline).flatMap(([from, to]) => {
    const places = [from, ...joints(outer).filter((p) => nearest(p, from, to).away < BESIDE).map((p) => nearest(p, from, to)).filter(({ place }) => !same(place, from) && !same(place, to))
      .sort((p, q) => p.at - q.at).map(({ place }) => place), to];
    return places.slice(1).map((b, index) => ({ a: places[index], b, by: thickAt(outer, middle(places[index], b)) })).filter(({ a, b }) => !same(a, b))
      .reduce((walls, wall) => (walls.at(-1)?.by === wall.by ? [...walls.slice(0, -1), { ...walls.at(-1), b: wall.b }] : [...walls, wall]), []);
  });
}

/**
 * How thick the walls between a plan's rooms are: a number where all are alike, else the usual thickness with every whole
 * wall {a, b, by, pieces, own} (own: it has one for itself) and the stretches where there is none (open). Read with innerAt.
 */
function innersOf(plan, outline, usual) {
  if (!plan.walls?.length && !plan.unwalled?.length) return usual;
  const pieces = innerWalls(plan, outline);
  const own = (plan.walls ?? []).map(({ at, thickness }) => ({ thickness, piece: nearestWall(pieces, at) }));
  const walls = [];
  for (const piece of pieces) {
    if (walls.some((wall) => wall.pieces.includes(piece))) continue;
    const whole = wholeWall(pieces, piece);
    const by = own.find((entry) => whole.pieces.includes(entry.piece))?.thickness;
    walls.push({ ...whole, by: by ?? usual, own: by !== undefined });
  }
  return { usual, walls, open: [...new Set((plan.unwalled ?? []).map((at) => nearestWall(pieces, at)).filter(Boolean))] };
}

/** Whether there is no wall along a stretch between two rooms: they only are two rooms. */
export function isOpen(inner, a, b) {
  if (typeof inner === "number" || !inner.open.length) return false;
  const [at, way] = [middle(a, b), heading(a, b)];
  return inner.open.some((piece) => Math.abs(cross(way, heading(piece.a, piece.b))) < 0.05 && nearest(at, piece.a, piece.b).away < BESIDE);
}

/** Where along one line a wall between rooms ends and none goes on. */
const breaks = (inner) => (typeof inner === "number" ? [] : inner.open.flatMap(({ a, b }) => [a, b]));

/** How thick the walls between rooms are that have no thickness of their own. */
export const usualInner = (inner) => (typeof inner === "number" ? inner : inner.usual);

/** The whole wall a stretch belongs to, where not all are alike. */
function innerOf(inner, a, b) {
  if (typeof inner === "number") return null;
  const [at, way] = [middle(a, b), heading(a, b)];
  return inner.walls.filter((wall) => Math.abs(cross(way, heading(wall.a, wall.b))) < 0.05).map((wall) => ({ wall, away: nearest(at, wall.a, wall.b).away }))
    .reduce((best, entry) => (entry.away < best.away ? entry : best), { wall: null, away: BESIDE }).wall;
}

/** How thick a wall between rooms is, told by a stretch of it; 0 where there is none. */
export const innerAt = (inner, a, b) => (isOpen(inner, a, b) ? 0 : innerOf(inner, a, b)?.by ?? usualInner(inner));

/** How thick the wall is that another one between rooms meets at its end; of several the thickest. */
export function innerMet(inner, end, { a, b }) {
  if (typeof inner === "number") return inner;
  const met = inner.walls.filter((wall) => isOn(end, wall.a, wall.b) && Math.abs(cross(heading(a, b), heading(wall.a, wall.b))) >= 0.05);
  const there = ({ by, pieces }) => (pieces.some((piece) => isOn(end, piece.a, piece.b) && !inner.open.includes(piece)) ? by : 0);
  return met.length ? Math.max(...met.map(there)) : inner.usual;
}

/** The outside of a floor: its outline and how thick the walls are (outer: see outersOf, inner: see innersOf). */
export function shellOf(object, floor) {
  const parts = partsAt(object, floor);
  const shell = { outline: outlineOf(parts), outer: outersOf(object, parts, floor), inner: object.inner_wall ?? INNER_WALL };
  return (object.plans ?? []).some((plan) => plan.floor === floor && (plan.walls?.length || plan.unwalled?.length)) ? shellFor(planOf(object, floor), shell) : shell;
}

/** The outside of a floor with the walls of another plan in it. */
export const shellFor = (plan, shell) => ({ ...shell, inner: innersOf(plan, shell.outline, usualInner(shell.inner)) });

/** Faces without the step between two that go on in one line: a wall set off by just what it is thicker or thinner than the next. */
const flush = (ring) => ring.filter((p, index) => {
  const [next, before, after] = [1, ring.length - 1, 2].map((by) => ring[(index + by) % ring.length]);
  return !(same(p, next) && !same(before, p) && !same(next, after) && dot(heading(before, p), heading(next, after)) > 0.99);
});

/** Whether an outline leaves a room between the faces of its walls. */
function fits(points, { outline, outer, inner }) {
  return sound(points) && sound(clearOutline(points, outline, outer, inner), NARROWEST);
}

/** Two outlines side by side as one; null when they share no wall, or one lies round the other. */
export function joined(one, other) {
  const [a, b] = [noded(one, other), noded(other, one)];
  const free = (ring, against) => edges(ring).filter(([p, q]) => !edges(against).some(([r, s]) => same(p, s) && same(q, r)));
  const rest = [...free(a, b), ...free(b, a)];
  if (rest.length === a.length + b.length) return null;
  const ring = [];
  let [start, end] = rest.shift();
  ring.push(start);
  while (!same(end, ring[0])) {
    const next = rest.findIndex(([p]) => same(p, end));
    if (next < 0) return null;
    ring.push(end);
    [start, end] = rest.splice(next, 1)[0];
  }
  return rest.length ? null : tidy(ring);
}

/** What of an outline lies on one side of a line, where p · way is at least so far: one outline or several. */
function sideOf(ring, way, from) {
  const off = ring.map((p) => dot(p, way) - from);
  if (off.every((value) => value >= 0)) return [ring];
  // Stretches on that side, each with the places where it comes over the line and goes back
  const parts = [];
  off.forEach((value, index) => {
    if (value < 0 || off[(index + ring.length - 1) % ring.length] >= 0) return;
    const over = (at) => { const [p, q] = [at % ring.length, (at + 1) % ring.length]; return along(ring[p], minus(ring[q], ring[p]), off[p] / (off[p] - off[q])); };
    const part = [over(index + ring.length - 1)];
    let at = index;
    for (; off[at % ring.length] >= 0; at++) part.push(ring[at % ring.length]);
    parts.push([...part, over(at - 1)]);
  });
  // Along the line an outline is inside from the first place to the second, from the third to the fourth ...
  const across = [-way[1], way[0]];
  const ends = parts.flatMap((part) => [{ part, first: true, at: dot(part[0], across) }, { part, first: false, at: dot(part.at(-1), across) }]).sort((a, b) => a.at - b.at);
  const after = new Map();
  for (let index = 0; index + 1 < ends.length; index += 2) {
    const [one, other] = [ends[index], ends[index + 1]];
    if (one.first !== other.first) after.set((one.first ? other : one).part, (one.first ? one : other).part);
  }
  const found = [];
  while (after.size) {
    const ring_ = [];
    for (let part = after.keys().next().value; after.has(part);) {
      ring_.push(...part);
      const following = after.get(part);
      after.delete(part);
      part = following;
    }
    found.push(ring_);
  }
  return found.filter((points) => area(points) > 1e-5);
}

/** An outline without some rectangles [x0, z0, x1, z1]: the pieces beside, behind and before each of them it is crossed by. */
export function without(ring, boxes) {
  // A hair beside the rectangles' sides, so none of an outline's corners lies right on a line
  const HAIR = 1e-6;
  return boxes.reduce((rings, [x0, z0, x1, z1]) => rings.flatMap((piece) => {
    const [left, right, back, front] = [[[-1, 0], HAIR - x0], [[1, 0], x1 + HAIR], [[0, -1], HAIR - z0], [[0, 1], z1 + HAIR]];
    const other = ([[x, z], from]) => [[-x, -z], -from];
    const cut = (sides) => sides.reduce((parts, [way, from]) => parts.flatMap((part) => sideOf(part, way, from)), [piece]);
    if (!cut([left, right, back, front].map(other)).length) return [piece];
    return [...cut([left]), ...cut([right]), ...cut([other(left), other(right), back]), ...cut([other(left), other(right), front])];
  }), [ring]);
}

/** Values in order, those nearer than told as one; the first of them counts. */
function lines(values, near = NEAR) {
  const kept = [];
  for (const value of values) if (!kept.some((other) => Math.abs(other - value) < near)) kept.push(value);
  return kept.sort((a, b) => a - b);
}

/** The outlines round those cells of a grid whose middle passes, the largest first; one round a hole runs the other way and is left out. */
function traced(xs, zs, passes) {
  const cells = xs.slice(1).map((x, i) => zs.slice(1).map((z, j) => passes([(xs[i] + x) / 2, (zs[j] + z) / 2])));
  const from = new Map();
  const edge = (a, b) => from.set(a.join(), [...(from.get(a.join()) ?? []), { a, b }]);
  cells.forEach((column, i) => column.forEach((full, j) => {
    if (!full) return;
    if (!column[j - 1]) edge([i, j], [i + 1, j]);
    if (!cells[i + 1]?.[j]) edge([i + 1, j], [i + 1, j + 1]);
    if (!column[j + 1]) edge([i + 1, j + 1], [i, j + 1]);
    if (!cells[i - 1]?.[j]) edge([i, j + 1], [i, j]);
  }));
  const rings = [];
  while (from.size) {
    let step = from.values().next().value[0];
    const ring = [];
    while (step) {
      const left = from.get(step.a.join()).filter((other) => other !== step);
      if (left.length) from.set(step.a.join(), left);
      else from.delete(step.a.join());
      ring.push([xs[step.a[0]], zs[step.a[1]]]);
      // Where two cells touch with a corner only, it goes on round its own
      const way = minus(step.b, step.a);
      step = (from.get(step.b.join()) ?? []).reduce((best, other) => (!best || cross(way, minus(other.b, other.a)) > cross(way, minus(best.b, best.a)) ? other : best), null);
    }
    rings.push(tidy(ring));
  }
  return rings.filter((ring) => area(ring) > 0.001).sort((a, b) => area(b) - area(a));
}

/**
 * A part of a building (wing null: the house itself) with half its size, and the ways between its own
 * frame and the building's. A wing's own frame has x to the right seen from outside and z away from the house.
 */
function partOf(object, wing) {
  if (wing === null) return { wing, name: null, owner: object, half: [object.width / 2, object.depth / 2], out: (p) => p, back: (p) => p };
  const { side = "right", offset = 0, name = null } = object.wings[wing];
  const owner = wingOwner(object, object.wings[wing]);
  const away = WING_AWAY[side];
  const right = [away[1], -away[0]];
  const far = ((side === "left" || side === "right" ? object.width : object.depth) + owner.depth) / 2;
  const centre = along(along([0, 0], away, far), right, offset);
  return {
    wing, name, owner, half: [owner.width / 2, owner.depth / 2],
    out: ([x, z]) => along(along(centre, right, x), away, z),
    back: (p) => [dot(minus(p, centre), right), dot(minus(p, centre), away)],
  };
}

const rectangle = ({ half: [w, d], out }) => [[-w, -d], [w, -d], [w, d], [-w, d]].map(out).map(point);

/** The parts of a building that reach a floor: the house itself and its wings; the attic is that of the house alone. */
function partsAt(object, floor) {
  const alone = floor === atticOf(object);
  return [null, ...(object.wings ?? []).keys()].map((wing) => partOf(object, wing)).filter(({ wing, owner }) => wing === null || (!alone && storeys(owner).length > floor));
}

/** The outlines of those parts: [{wing, owner, outline}]. */
export const partOutlines = (object, floor) => partsAt(object, floor).map((part) => ({ wing: part.wing, owner: part.owner, outline: rectangle(part) }));

/** The outside of a floor's walls: the building with the wings that reach up to it. */
export function planOutline(object, floor) {
  return outlineOf(partsAt(object, floor));
}

/** The lines the edges of a building's parts lie on, across and deep. */
const frameOf = (parts) => [0, 1].map((axis) => lines(parts.flatMap((part) => rectangle(part).map((p) => p[axis])), MEET));

function outlineOf(parts) {
  const rects = parts.map(rectangle);
  if (rects.length === 1) return rects[0];
  const rings = traced(...frameOf(parts), (p) => rects.some((rect) => inside(rect, p)));
  // A wing that does not touch the house is none of its rooms
  return rings.find((ring) => inside(ring, [0, 0])) ?? rects[0];
}

const FACADES = {
  front: ([w, d], x) => [x, d], back: ([w, d], x) => [-x, -d], left: ([w], x) => [-w, x], right: ([w], x) => [w, -x],
};

/** The places before a facade (of the house, or of a wing) in the house's frame: along it from its middle to the right seen from outside, and out from it. */
export function facadePlace(object, wing, side) {
  const { half: [w, d], out } = partOf(object, wing);
  return (across, away) => out(FACADES[side]([w + away, d + away], across));
}

/** Whether an opening belongs to a floor or reaches into it from the one below. */
function reaches(owner, opening, floor) {
  if ((opening.floor ?? 0) === floor) return true;
  const low = openingBottom(owner, opening);
  return low < floorBase(owner, floor + 1) - 0.1 && low + openingSize(opening).height > floorBase(owner, floor) + 0.1;
}

/** The windows and doors in a floor's outer walls as stretches from a to b on their outside; index null: spread by Sunflow. */
export function planOpenings(object, floor) {
  const outline = planOutline(object, floor);
  return partsAt(object, floor).flatMap(({ wing, owner, half, out }) => {
    const auto = ["front", "back", "left", "right"].flatMap((side) => autoOpenings(owner, side, wing !== null)).map((opening) => ({ opening, index: null }));
    return [...(owner.openings ?? []).map((opening, index) => ({ opening, index })), ...auto]
      .filter(({ opening }) => reaches(owner, opening, floor))
      .map(({ opening, index }) => {
        const side = opening.facade ?? "front";
        const { width } = openingSize(opening);
        const ends = [-1, 1].map((sign) => out(FACADES[side](half, (opening.offset ?? 0) + (sign * width) / 2)));
        return { wing, index, side, opening, a: ends[0], b: ends[1] };
      });
  }).filter(({ a, b }) => onRing(middle(a, b), outline, BESIDE));
}

/**
 * The facade a place on a floor's outside belongs to: {wing, side, offset along it, from, to}, the last two the ends
 * of its stretch there, where no wing stands against it. Null where there is none.
 */
export function facadeAt(object, floor, p) {
  let best = null;
  const outline = planOutline(object, floor);
  for (const { wing, owner, half, out } of partsAt(object, floor)) {
    for (const side of ["front", "back", "left", "right"]) {
      if (wing !== null && side === "back") continue;
      for (const [from, to] of stretches(owner, side, floor)) {
        const [a, b] = [from, to].map((x) => out(FACADES[side](half, x)));
        const found = nearest(p, a, b);
        // Another wing may stand against a wing's side
        if ((best && found.away >= best.away) || !onRing(found.place, outline, BESIDE)) continue;
        best = { wing, side, away: found.away, offset: from + found.at * (to - from), from, to, place: found.place, a, b };
      }
    }
  }
  return best;
}

/** The facades that show on a floor's outside, each {wing, side, pieces}: its stretches [{a, b}] no wing stands against. */
export function outerFacades(object, floor) {
  const outline = planOutline(object, floor);
  return partsAt(object, floor).flatMap(({ wing, owner, half, out }) => SIDES.filter((side) => wing === null || side !== "back").map((side) => ({
    wing, side,
    pieces: stretches(owner, side, floor).map((ends) => ends.map((x) => out(FACADES[side](half, x)))).map(([a, b]) => ({ a, b })).filter(({ a, b }) => onRing(middle(a, b), outline, BESIDE)),
  }))).filter(({ pieces }) => pieces.length);
}

/** The building's own four corners, in order round it from the back on the left: a picture of its plan is kept by where they are in it. */
export const houseCorners = (object) => rectangle(partOf(object, null));

/**
 * Four corners of a floor's outside to find again in a picture of its plan, in order round it from the back on the left:
 * the building's own where all of them show, else those lying furthest apart.
 */
export function planCorners(object, floor) {
  const outline = planOutline(object, floor);
  // Only what sticks out can be told in a picture
  const out = outline.filter((p, index) => cross(minus(p, outline[(index + outline.length - 1) % outline.length]), minus(outline[(index + 1) % outline.length], p)) > 0);
  let best = houseCorners(object).map((corner) => out.find((p) => distance(p, corner) < BESIDE));
  if (best.includes(undefined)) {
    let most = 0;
    for (let a = 0; a < out.length; a++) {
      for (let b = a + 1; b < out.length; b++) {
        for (let c = b + 1; c < out.length; c++) {
          for (let d = c + 1; d < out.length; d++) {
            const four = [out[a], out[b], out[c], out[d]];
            const size = area(four);
            if (size > most + 0.01) [best, most] = [four, size];
          }
        }
      }
    }
  }
  const first = best.reduce((found, [x, z], index) => (x + z < best[found][0] + best[found][1] ? index : found), 0);
  return [...best.slice(first), ...best.slice(0, first)];
}

/** The plan of a floor as kept with the building, or a new one: the whole floor as one room. */
export function planOf(object, floor) {
  const outline = planOutline(object, floor);
  const kept = (object.plans ?? []).find((plan) => plan.floor === floor);
  const stairs = kept?.stairs ?? [];
  if (!kept?.rooms.length) return { floor, rooms: [{ id: "room-1", name: null, points: outline }], doors: [], stairs };
  // A centimetre between a room and the outside is none: that was rounded another way once
  const rooms = kept.rooms.map((room) => ({ ...room, points: tidy(room.points.map((p) => settled(p, outline))) }));
  return { ...kept, doors: kept.doors ?? [], stairs, rooms };
}

/** All that is drawn in some plans, to compare them; what the check fills in where nothing is told makes no difference. */
export const roomsIn = (plans) => JSON.stringify((plans ?? []).map(({ floor, rooms, doors, stairs, walls, unwalled }) => [
  floor, rooms.map(({ id, name, points, undug, area: of, entities }) => [id, name ?? null, points, undug ?? false, of ?? null, entities ?? []]),
  (doors ?? []).map(({ at, type, width, height, swing, glass }) => [
    at, type ?? "door", width ?? 0.9, height ?? 2.05, swing ?? 0, glass ? [glass.width, glass.height, glass.bottom ?? STILE, glass.offset ?? 0] : null,
  ]),
  (stairs ?? []).map(({ corners, form, up, turns, bend, flight, risers }) => [corners, form ?? "straight", up ?? "back", turns ?? "right", bend ?? "winders", flight ?? null, risers ?? null]),
  (walls ?? []).map(({ at, thickness }) => [at, thickness]), unwalled ?? [],
]));

/** A point beside an outline put on it. */
function settled(p, outline) {
  const found = edges(outline).map(([a, b]) => nearest(p, a, b)).reduce((best, entry) => (entry.away < best.away ? entry : best));
  return found.away < MEET ? point(found.place) : p;
}

const HUES = ["#4a90d9", "#e0a100", "#3aa675", "#c56bb0", "#e07b4a", "#7a7ad6", "#4fb3bf", "#a3a33c"];
/** A room's colour, the same in the plan and inside. */
export function roomHue(room) {
  const number = Number(room.id.split("-").at(-1));
  return HUES[(Number.isFinite(number) && number > 0 ? number - 1 : room.id.length) % HUES.length];
}

/** The floor with rooms to begin with: the lowest one above the ground, else the basement; undefined without any. */
export const firstPlanned = (object) => [...floorsOf(object).filter((floor) => floor >= 0), BASEMENT].find((floor) => hasFloor(object, floor) && isPlanned(object, floor));

/** Gives a building a basement. */
export function digBasement(object) {
  object.basement ??= {};
}

/** Takes the basement of a building away, with its rooms, stairs, windows and doors. */
export function fillBasement(object) {
  object.basement = null;
  object.plans = (object.plans ?? []).filter((plan) => plan.floor !== BASEMENT);
  for (const part of [object, ...(object.wings ?? [])]) part.openings = (part.openings ?? []).filter((opening) => !inBasement(opening));
}

/** Makes the space under a building's roof a floor to live in. */
export function fitAttic(object) {
  object.attic ??= {};
}

/** Takes the attic of a building away, with its rooms; windows in the gables stay. */
export function clearAttic(object) {
  const floor = atticOf(object);
  object.attic = null;
  object.plans = (object.plans ?? []).filter((plan) => plan.floor !== floor);
}

/** Keeps rooms and windows of the attic in it when a building has more or fewer full floors than before; what was kept for the floor that is the attic now takes their number. */
export function moveAttic(before, after) {
  const [was, is] = [before, after].map(atticOf);
  if (was === null || is === null || was === is) return;
  const moved = (entry) => (entry.floor === was ? { ...entry, floor: is } : entry.floor === is ? { ...entry, floor: was } : entry);
  after.plans = (after.plans ?? []).map(moved);
  after.openings = (after.openings ?? []).map(moved);
}

/** Whether a floor has been divided into rooms (or named) at all. */
export const isPlanned = (object, floor) => (object.plans ?? []).some((plan) => plan.floor === floor && plan.rooms.length > 0);

/** A direction or the one back, whichever runs to the right, or to the front where a wall runs along the depth. */
export const forth = (way) => ((Math.abs(way[0]) > Math.abs(way[1]) ? way[0] : way[1]) < 0 ? [-way[0], -way[1]] : way);

/** Where light gets through a door inside, [x0, y0, x1, y1] from the middle of its lower edge along its wall's direction; null where it does not. */
export function doorPane(door, way) {
  const [width, height] = [door.width ?? 0.9, door.height ?? 2.05];
  if ((door.type ?? "door") === "door") return null;
  if (door.type === "open" || !door.glass) return [-width / 2, 0, width / 2, height];
  const pane = glassIn(door.glass, width, height);
  // Its offset is told towards the handle, across from the hinges
  const towards = ((door.swing ?? 0) % 2 ? -1 : 1) * (forth(way) === way ? 1 : -1);
  return pane && (towards > 0 ? pane : [-pane[2], pane[1], -pane[0], pane[3]]);
}

/** The stretches of wall between rooms, each {a, b, rooms: [index, index or null]}: from one junction to the next. */
export function innerWalls(plan, outline) {
  const corners = [...plan.rooms.flatMap((room) => room.points), ...outline];
  const rings = plan.rooms.map((room) => noded(room.points, corners));
  const found = [];
  rings.forEach((ring, index) => {
    for (const [a, b] of edges(ring)) {
      if (liesOn(a, b, outline)) continue;
      const other = rings.findIndex((against, at) => at !== index && edges(against).some(([p, q]) => same(a, q) && same(b, p)));
      // Told once, by the first of its two rooms
      if (other < 0 || other > index) found.push({ a, b, rooms: [index, other < 0 ? null : other] });
    }
  });
  return found;
}

/** The stretch of wall at a place, or null. */
function nearestWall(walls, p) {
  return walls.reduce((best, wall) => {
    const { away } = nearest(p, wall.a, wall.b);
    return away < best.away ? { wall, away } : best;
  }, { wall: null, away: BESIDE }).wall;
}

/** All stretches that continue a wall straight on: what moves with it, and is as thick. With a room (its index) only those at that room. */
export function wholeWall(walls, wall, room = null) {
  const way = heading(wall.a, wall.b);
  const line = walls.filter(({ a, b, rooms }) => (room === null || rooms.includes(room)) && Math.abs(cross(way, minus(a, wall.a))) < NEAR && Math.abs(cross(way, minus(b, wall.a))) < NEAR);
  const found = [wall];
  for (let grown = true; grown;) {
    grown = false;
    for (const piece of line) {
      if (found.includes(piece) || !found.some(({ a, b }) => [a, b].some((p) => same(p, piece.a) || same(p, piece.b)))) continue;
      found.push(piece);
      grown = true;
    }
  }
  const spots = found.flatMap(({ a, b }) => [a, b]).sort((p, q) => dot(minus(p, wall.a), way) - dot(minus(q, wall.a), way));
  return { a: spots[0], b: spots.at(-1), pieces: found };
}

/**
 * A room's clear size across (axis 0) or deep (1) through its middle, and the inner walls at its ends, the right or front
 * one (sign 1) first: {clear, ends: [{sign, wall, side}]}. across: a wall's thickness.
 */
export function roomSpan(clear, walls, axis, across) {
  const at = labelPlace(clear);
  const way = axis ? [0, 1] : [1, 0];
  const found = reach(clear, at, way);
  if (!found) return null;
  const ends = [1, -1].flatMap((sign) => {
    const middleOf = (wall) => along(at, way, sign * (found[sign > 0 ? 1 : 0] + across(wall) / 2));
    const wall = walls.find((entry) => nearest(middleOf(entry), entry.a, entry.b).away < 0.02 && Math.abs(dot(heading(entry.a, entry.b), way)) < 0.02);
    if (!wall) return [];
    const [x, z] = heading(wall.a, wall.b);
    return [{ sign, wall, side: dot([-z, x], way) * sign < 0 ? 0 : 1 }];
  });
  return { clear: found[0] + found[1], ends };
}

/**
 * The walls that can move for a new size of a room, the one to move first: {sign, wall, side, pieces, others, typed}. others are
 * the rooms whose size changes with it. typedAt tells when a room's size was typed in (0: never), the oldest gives way first.
 * alone: only the part of a wall at the room moves.
 */
export function giveWay(spans, walls, index, typedAt, alone = false) {
  const ends = spans[index].ends.map((end) => {
    const { pieces } = wholeWall(walls, end.wall, alone ? index : null);
    const others = [...new Set(pieces.flatMap(({ rooms }) => rooms))].filter((other) => other !== null && other !== index);
    const typed = others.filter((other) => spans[other]?.ends.some(({ wall }) => pieces.includes(wall))).map(typedAt);
    return { ...end, pieces, others, typed: Math.max(0, ...typed) };
  });
  return ends.sort((one, other) => one.typed - other.typed);
}

/** The plan with a wall moved sideways (to the left of its direction from a to b), all of it or only its part at a room (its index); null where that leaves no room beside it. */
export function moveWall(plan, floor, wall, by, only = null) {
  const shell = shellFor(plan, floor);
  const { outline } = shell;
  const line = wholeWall(innerWalls(plan, outline), wall, only);
  const way = heading(wall.a, wall.b);
  const normal = [-way[1], way[0]];
  const corners = [...plan.rooms.flatMap((room) => room.points), ...outline];
  const rings = plan.rooms.map((room) => noded(room.points, corners));
  const sides = [...edges(outline), ...rings.flatMap(edges)].filter(([a, b]) => Math.abs(cross(heading(a, b), way)) > 0.05);
  // Its ends and the junctions on it slide along the walls they meet
  const slid = (p) => {
    const places = sides.filter(([a, b]) => isOn(p, a, b)).map(([a, b]) => {
      const leg = heading(a, b);
      return { a, b, place: along(p, leg, by / dot(leg, normal)) };
    });
    return point((places.find(({ a, b, place }) => isOn(place, a, b)) ?? places[0])?.place ?? along(p, normal, by));
  };
  const rooms = plan.rooms.map((room, index) => {
    const ring = rings[index];
    const on = ring.map((p) => isOn(p, line.a, line.b));
    const points = ring.flatMap((p, at) => {
      if (!on[at]) return [p];
      const [before, after] = [(at + ring.length - 1) % ring.length, (at + 1) % ring.length];
      // Where the room's wall goes straight on without the moved part, it gets a step there
      const straight = (other) => !on[other] && Math.abs(cross(heading(p, ring[other]), way)) < 0.002;
      if (on[after] && straight(before)) return [p, slid(p)];
      if (on[before] && straight(after)) return [slid(p), p];
      // A room that only meets the end of a part that moves stays as it is
      if (only !== null && !on[before] && !on[after]) return [p];
      return [slid(p)];
    });
    return { ...room, points: tidy(points) };
  });
  const { own, open } = toldWalls(shell);
  const gone = (p) => (isOn(p, line.a, line.b) ? slid(p) : p);
  const moves = (piece) => line.pieces.some((other) => same(piece.a, other.a) && same(piece.b, other.b));
  const shifted = (entry) => ({ ...entry, a: along(entry.a, normal, by), b: along(entry.b, normal, by) });
  // What lies in the wall's line beside the part that moves stays
  const beside = ({ a, b }) => Math.abs(cross(heading(a, b), way)) < 0.05 && !(isOn(a, line.a, line.b) && isOn(b, line.a, line.b));
  const next = withWalls({ ...plan, rooms }, outline, {
    own: own.flatMap((entry) => {
      if (!entry.pieces.some(moves)) return [entry];
      return entry.pieces.every(moves) ? [shifted(entry)] : entry.pieces.map((piece) => ({ a: piece.a, b: piece.b, by: entry.by })).map((piece) => (moves(piece) ? shifted(piece) : piece));
    }),
    open: open.map((entry) => (beside(entry) ? entry : { a: gone(entry.a), b: gone(entry.b) })),
  });
  const after = shellFor(next, shell);
  if (!possible(plan, rooms, after, shell)) return null;
  const doors = (plan.doors ?? []).map((door) => (isOn(door.at, line.a, line.b) ? { ...door, at: point(along(door.at, normal, by)) } : door));
  const faces = wallFaces(plan, shell).map((face) => {
    const on = ends(face).every((p) => isOn(p, line.a, line.b));
    return { ...face, by: on ? normal[face.axis] * by : 0 };
  });
  return seated({ ...next, doors, ...(plan.stairs?.length && { stairs: plan.stairs.map((stairs) => following(stairs, faces)) }) }, after, plan);
}

/** What is told of single walls: those that have a thickness of their own, and the stretches without a wall. */
const toldWalls = ({ inner }) => (typeof inner === "number" ? { own: [], open: [] } : { own: inner.walls.filter(({ own }) => own), open: inner.open });

/**
 * The plan with these walls [{a, b, by}] as thick as told and none at these stretches [{a, b}]: each whole wall that is still
 * where one of them was, and each stretch that mostly is where one was open. All others are as usual.
 */
function withWalls(plan, outline, { own, open }) {
  const next = { ...plan, ...((own.length || plan.walls?.length) && { walls: [] }), ...((open.length || plan.unwalled?.length) && { unwalled: [] }) };
  if (!own.length && !open.length) return next;
  const pieces = innerWalls(plan, outline);
  const taken = new Set();
  const covers = (was, { a, b }) => {
    const share = (p) => nearest(p, a, b).at;
    return stillOf(was, was.a, [{ a, b }]).length > 0 && Math.abs(share(was.a) - share(was.b)) > 0.5;
  };
  if (open.length) next.unwalled = pieces.filter((piece) => piece.rooms[1] !== null && open.some((was) => covers(was, piece))).map(({ a, b }) => point(middle(a, b)));
  if (own.length) next.walls = own.flatMap((wall) => stillOf(wall, wall.a, pieces).flatMap((piece) => {
    if (taken.has(piece)) return [];
    for (const part of wholeWall(pieces, piece).pieces) taken.add(part);
    return [{ at: point(middle(piece.a, piece.b)), thickness: wall.by }];
  }));
  return next;
}

/** The plan with one stretch between two rooms without a wall, or with one again. Null where a room would get too narrow. */
export function openWall(plan, floor, wall, open) {
  const shell = shellFor(plan, floor);
  const told = toldWalls(shell);
  const others = told.open.filter(({ a, b }) => !(same(a, wall.a) && same(b, wall.b)));
  const next = withWalls(plan, shell.outline, { ...told, open: open ? [...others, wall] : others });
  const after = shellFor(next, shell);
  return plan.rooms.every(({ points }) => fits(points, after) || !fits(points, shell)) ? seated(next, after, plan) : null;
}

/** The plan with a whole wall as thick as told, or as usual (null); stairs that lean on it stay beside it. Null where a room would get too narrow. */
export function thickenWall(plan, floor, wall, thickness) {
  const shell = shellFor(plan, floor);
  const line = wholeWall(innerWalls(plan, shell.outline), wall);
  const { own, open } = toldWalls(shell);
  const others = own.filter(({ pieces }) => !pieces.some(({ a, b }) => same(a, wall.a) && same(b, wall.b)));
  const next = withWalls(plan, shell.outline, { own: thickness === null ? others : [{ ...line, by: thickness }, ...others], open });
  const after = shellFor(next, shell);
  if (!plan.rooms.every(({ points }) => fits(points, after) || !fits(points, shell))) return null;
  const faces = wallFaces(plan, shell).map((face) => {
    const [a, b] = ends(face);
    return { ...face, by: face.outside ? 0 : (face.into * (innerAt(after.inner, a, b) - innerAt(shell.inner, a, b))) / 2 };
  });
  return seated({ ...next, ...(plan.stairs?.length && { stairs: plan.stairs.map((stairs) => following(stairs, faces)) }) }, after, plan);
}

/** The two ends of a face's wall. */
const ends = ({ axis, wall, from, to }) => [from, to].map((at) => (axis ? [at, wall] : [wall, at]));

/** The faces of a plan's walls that run straight across or deep, each a line {axis, at, from, to} with its wall's own line and which way the room lies. */
export function wallFaces(plan, { outline, outer, inner }) {
  return plan.rooms.flatMap((room) => edges(noded(tidy(room.points), [...outline, ...joints(outer), ...plan.rooms.flatMap(({ points }) => points)])).flatMap(([a, b]) => {
    const axis = [0, 1].find((at) => Math.abs(a[at] - b[at]) < NEAR);
    if (axis === undefined) return [];
    const into = Math.sign(axis ? b[0] - a[0] : a[1] - b[1]);
    const outside = liesOn(a, b, outline);
    if (!outside && isOpen(inner, a, b)) return [];
    return [{ axis, wall: a[axis], into, outside, at: a[axis] + into * (outside ? thickAt(outer, middle(a, b)) : innerAt(inner, a, b) / 2), from: Math.min(a[1 - axis], b[1 - axis]), to: Math.max(a[1 - axis], b[1 - axis]) }];
  }));
}

/** The faces a rectangle's sides lean on: {back, right, front, left}, each a face or null. */
export function leansOn([low, high], faces) {
  const side = (axis, end) => {
    const value = [low, high][end][axis];
    // Only one the rectangle stands in front of
    const near = faces.filter((face) => face.axis === axis && face.into === (end ? -1 : 1) && Math.abs(face.at - value) <= LEANS)
      .map((face) => ({ face, beside: Math.min(face.to, high[1 - axis]) - Math.max(face.from, low[1 - axis]) }));
    // Another wall that meets it divides a wall, yet it is one
    const most = near.reduce((best, entry) => (entry.beside > (best?.beside ?? 0) ? entry : best), null);
    return near.reduce((sum, entry) => sum + Math.max(entry.beside, 0), 0) >= LEANS_LEAST - 1e-6 ? most.face : null;
  };
  return { back: side(1, 0), right: side(0, 1), front: side(1, 1), left: side(0, 0) };
}

/**
 * Stairs gone with the walls they lean on, each of which moved by as much as its face tells, or with both ends as told
 * where they lean on none: between two walls they get wider or narrower.
 */
function following(stairs, faces, [first, last] = [[0, 0], [0, 0]]) {
  const leans = leansOn(stairs.corners, faces);
  const corners = stairs.corners.map((corner) => [...corner]);
  [[leans.left, leans.right], [leans.back, leans.front]].forEach((sides, axis) => {
    const size = corners[1][axis] - corners[0][axis];
    let by = sides.map((face, end) => face?.by ?? sides[1 - end]?.by ?? [first, last][end][axis]);
    const grows = by[1] - by[0];
    // Else they keep their size, on the side that moved less
    if (sides.every(Boolean) && (Math.abs(grows) > STRETCHES + 1e-6 || (grows < 0 && size + grows < NARROW_STAIRS))) by = Array(2).fill(Math.abs(by[0]) <= Math.abs(by[1]) ? by[0] : by[1]);
    by.forEach((way, end) => { corners[end][axis] = Math.round((corners[end][axis] + way) * 1000) / 1000 || 0; });
  });
  return { ...stairs, corners };
}

/** Whether rooms can take the place of a plan's: those that changed within the outside, and none too narrow that was not. */
function possible(plan, rooms, shell, was) {
  return rooms.every((room, index) => {
    const before = plan.rooms[index].points;
    if (room.points.length === before.length && room.points.every((p, at) => same(p, before[at]))) return true;
    return sound(room.points) && room.points.every((p) => onRing(p, shell.outline) || inside(shell.outline, p)) && (fits(room.points, shell) || !fits(before, was));
  });
}

const freeId = (rooms) => {
  let number = rooms.length + 1;
  while (rooms.some((room) => room.id === `room-${number}`)) number += 1;
  return `room-${number}`;
};

/** The plan with a room divided along a path from wall to wall; the larger part keeps its name. Null where the path is no wall, or leaves no room beside it. */
export function divide(plan, floor, index, path) {
  const room = plan.rooms[index];
  const way = path.map(point);
  const [start, end] = [way[0], way.at(-1)];
  if (same(start, end)) return null;
  const ring = noded(room.points, [start, end]);
  const [from, to] = [ring.findIndex((p) => same(p, start)), ring.findIndex((p) => same(p, end))];
  if (from < 0 || to < 0 || from === to) return null;
  const part = (a, b) => Array.from({ length: ((b - a + ring.length) % ring.length) + 1 }, (_, step) => ring[(a + step) % ring.length]);
  const bends = way.slice(1, -1);
  const parts = [[...part(from, to), ...[...bends].reverse()], [...part(to, from), ...bends]].map(tidy);
  if (!parts.every((points) => sound(points))) return null;
  parts.sort((a, b) => area(b) - area(a));
  const rooms = plan.rooms.map((entry, at) => (at === index ? { ...entry, points: parts[0] } : entry));
  const next = withWalls({ ...plan, rooms: [...rooms, { id: freeId(rooms), name: null, points: parts[1] }] }, floor.outline, toldWalls(shellFor(plan, floor)));
  const shell = shellFor(next, floor);
  return parts.every((points) => fits(points, shell)) ? seated(next, shell, plan) : null;
}

/** The plan with the wall between two rooms taken out; the named (else the larger) one stays. Null where the room would run all round another one. */
export function join(plan, one, other, floor) {
  const [a, b] = [plan.rooms[one], plan.rooms[other]];
  const points = joined(a.points, b.points);
  if (!points) return null;
  const keep = Boolean(a.name) === Boolean(b.name) ? (area(a.points) >= area(b.points) ? a : b) : a.name ? a : b;
  const rooms = plan.rooms.filter((room) => room !== a && room !== b);
  rooms.splice(Math.min(one, other), 0, { ...keep, points });
  const next = withWalls({ ...plan, rooms }, floor.outline, toldWalls(shellFor(plan, floor)));
  return seated(next, shellFor(next, floor));
}

/** The stretch of wall a door is in, or null. */
export function doorWall(walls, door) {
  return walls.find(({ a, b }) => isOn(door.at, a, b)) ?? null;
}

/** How much of a wall another one takes at its end: an outer wall all of its thickness, one between rooms half of it. */
export const takenAt = (end, { outline, outer, inner }, wall) => (onRing(end, outline) ? thickAt(outer, end) : innerMet(inner, end, wall) / 2);

/** A door's place in a wall, clear of the walls at its ends and narrower where it has to be: {at, width}; null where none fits. */
export function doorIn({ a, b }, place, width, shell) {
  const way = heading(a, b);
  const long = distance(a, b);
  const [from, to] = [a, b].map((end) => takenAt(end, shell, { a, b }) + DOOR_CLEAR);
  const free = Math.min(width, long - from - to);
  if (free < DOOR_LEAST) return null;
  return { at: point(along(a, way, Math.min(Math.max(dot(minus(place, a), way), from + free / 2), long - to - free / 2))), width: Math.floor(free * 100 + 1e-6) / 100 };
}

const closest = (spots, place) => spots.reduce((best, spot) => (distance(spot.at, place) < distance(best.at, place) ? spot : best));

/** The stretches a door's wall consists of now: in its line, and beside what it was. */
function stillOf({ a, b }, at, walls) {
  const way = heading(a, b);
  const share = (p) => Math.min(Math.max(dot(minus(p, a), way), 0), distance(a, b));
  return walls.filter((wall) => [wall.a, wall.b].every((p) => Math.abs(cross(way, minus(p, at))) < NEAR) && Math.abs(share(wall.a) - share(wall.b)) > NEAR);
}

/** The plan with its doors where they can be: pushed along their wall where another one now stands or it got shorter, those whose wall is gone left out. */
function seated(plan, shell, before = plan) {
  const [all, were] = [plan, before].map((one) => innerWalls(one, shell.outline));
  const walls = all.filter(({ a, b }) => !isOpen(shell.inner, a, b));
  const doors = (plan.doors ?? []).flatMap((door, index) => {
    const width = door.width ?? 0.9;
    const clear = ({ a, b }) => isOn(door.at, a, b) && [a, b].every((end) => distance(door.at, end) - takenAt(end, shell, { a, b }) - width / 2 > -NEAR);
    if (walls.some(clear)) return [door];
    const was = doorWall(were, before.doors[index]);
    const spots = was ? stillOf(was, door.at, walls).map((wall) => doorIn(wall, door.at, width, shell)).filter(Boolean) : [];
    return spots.length ? [{ ...door, ...closest(spots, door.at) }] : [];
  });
  return { ...plan, doors };
}

/** The faces of a room's walls: its outline moved in by half an inner wall, or by a whole outer one (inner: see innersOf). */
export function clearOutline(points, outline, outer = OUTER_WALL, inner = INNER_WALL) {
  const ring = noded(tidy(points), [...outline, ...joints(outer), ...breaks(inner)]);
  const sides = edges(ring).map(([a, b]) => ({ a, b, by: liesOn(a, b, outline) ? thickAt(outer, middle(a, b)) : innerAt(inner, a, b) / 2 }));
  // Straight on with the same thickness is one side
  const merged = sides.filter((side, index) => {
    const before = sides[(index + sides.length - 1) % sides.length];
    return before.by !== side.by || Math.abs(cross(heading(before.a, before.b), heading(side.a, side.b))) > 0.002;
  });
  const line = ({ a, b, by }) => {
    const way = heading(a, b);
    return { at: along(a, [-way[1], way[0]], by), way, by };
  };
  return flush(merged.flatMap((side, index) => {
    const [p, q] = [line(merged[(index + merged.length - 1) % merged.length]), line(side)];
    const turn = cross(p.way, q.way);
    // (Almost) in one line with a wall of another thickness: a step
    if (Math.abs(turn) < (p.by === q.by ? 0.002 : FLAT) && dot(p.way, q.way) > 0) return [along(p.at, p.way, dot(minus(side.a, p.at), p.way)), q.at];
    return [along(p.at, p.way, cross(minus(q.at, p.at), q.way) / turn)];
  }));
}

/** Where a straight line through a point runs inside an outline: [behind, ahead], the distances to its walls; null outside it. */
export function reach(ring, p, direction) {
  let [behind, ahead] = [-Infinity, Infinity];
  for (const [a, b] of edges(ring)) {
    const way = minus(b, a);
    const turn = cross(direction, way);
    if (Math.abs(turn) < 1e-9) continue;
    const from = minus(a, p);
    const at = cross(from, way) / turn;
    const on = cross(from, direction) / turn;
    if (on < -1e-6 || on > 1 + 1e-6) continue;
    if (at >= 0 && at < ahead) ahead = at;
    if (at <= 0 && at > behind) behind = at;
  }
  return Number.isFinite(behind) && Number.isFinite(ahead) ? [-behind, ahead] : null;
}

/** A place well inside a room for its name: as far from all walls, and from some rectangles, as possible. */
export function labelPlace(ring, boxes = []) {
  const [xs, zs] = [ring.map(([x]) => x), ring.map(([, z]) => z)];
  const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
  const all = edges(ring);
  let best = { away: -1, at: [(x0 + x1) / 2, (z0 + z1) / 2] };
  const STEPS = 16;
  for (let i = 1; i < STEPS; i++) {
    for (let j = 1; j < STEPS; j++) {
      const at = [x0 + ((x1 - x0) * i) / STEPS, z0 + ((z1 - z0) * j) / STEPS];
      if (!inside(ring, at)) continue;
      const away = Math.min(...all.map(([a, b]) => nearest(at, a, b).away), ...boxes.map(([bx0, bz0, bx1, bz1]) => {
        const off = [Math.max(bx0 - at[0], at[0] - bx1), Math.max(bz0 - at[1], at[1] - bz1)];
        return Math.max(...off) <= 0 ? -1 : Math.hypot(Math.max(off[0], 0), Math.max(off[1], 0));
      }));
      // Of places alike the one nearer the middle
      const off = distance(at, [(x0 + x1) / 2, (z0 + z1) / 2]) * 0.02;
      if (away - off > best.away) best = { away: away - off, at };
    }
  }
  return best.at;
}

/** Which wing of a building is which of the changed one (-1: none): in order while there are as many, else those left as they were. */
function sameWings(old = [], now = []) {
  if (old.length === now.length) return old.map((_, index) => index);
  const free = [...now.keys()];
  return old.map((wing) => {
    const at = free.findIndex((index) => JSON.stringify(now[index]) === JSON.stringify(wing));
    return at < 0 ? -1 : free.splice(at, 1)[0];
  });
}

/**
 * Where a part's change takes a point in it: what is on its outside goes with it, the rest stays as far
 * as it can, in a wing as far from the house as it was; or, stretched, everything keeps its share.
 */
function moved(from, to, frame, stretch) {
  const onLine = (value, axis) => {
    const line = frame[axis].reduce((best, other) => (Math.abs(other - value) < Math.abs(best - value) ? other : best));
    return Math.abs(line - value) < BESIDE ? line : snapped(value);
  };
  return (p) => to.out(from.back(p).map((value, axis) => {
    const [old, now] = [from.half[axis], to.half[axis]];
    if (Math.abs(Math.abs(value) - old) < BESIDE) return Math.sign(value) * now;
    if (stretch) return (value * now) / old;
    return Math.min(Math.max(from.wing !== null && axis === 1 ? value + old - now : value, -now), now);
  })).map(onLine);
}

const upright = (ring) => edges(ring).every(([a, b]) => Math.min(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])) < NEAR);

/** Outlines with upright walls only as one, or as several where they do not meet. */
function together(rings) {
  const [xs, zs] = [0, 1].map((axis) => lines(rings.flatMap((ring) => ring.map((p) => p[axis]))));
  return traced(xs, zs, (p) => rings.some((ring) => inside(ring, p)));
}

/** A plan's rooms gone with the parts of the building they are in; several outlines where a room is no longer in one. */
function carried(plan, pairs, frame, stretch) {
  const takes = pairs.map(({ from, to }) => ({ from, ring: rectangle(from), take: to && moved(from, to, frame, stretch) }));
  // A place on the line between house and wing goes with the house, unless told otherwise
  const partAt = (p) => takes.find(({ ring }) => inside(ring, p)) ?? takes.find(({ ring }) => onRing(p, ring, BESIDE));
  const rooms = plan.rooms.map((room) => {
    if (!upright(room.points)) {
      const home = partAt(labelPlace(room.points));
      const with_ = (p) => (home && (inside(home.ring, p) || onRing(p, home.ring, BESIDE)) ? home : partAt(p) ?? home);
      return { room, rings: home?.take ? [tidy(room.points.map((p) => with_(p)?.take?.(p) ?? p))] : [] };
    }
    const [xs, zs] = [0, 1].map((axis) => lines([...takes.flatMap(({ ring }) => ring.map((p) => p[axis])), ...room.points.map((p) => p[axis])], MEET));
    const pieces = takes.flatMap((part, index) => (part.take
      ? traced(xs, zs, (p) => inside(part.ring, p) && !takes.slice(0, index).some(({ ring }) => inside(ring, p)) && inside(room.points, p)).map((ring) => tidy(ring.map(part.take)))
      : [])).filter((ring) => area(ring) > 0.001);
    return { room, rings: pieces.length > 1 ? together(pieces) : pieces };
  });
  const walls = innerWalls(plan, outlineOf(pairs.map(({ from }) => from)));
  // Between house and wing they go with the wing
  const ways = (at) => takes.filter(({ ring, take }) => take && (inside(ring, at) || onRing(at, ring, BESIDE))).reverse().map(({ take }) => take);
  const between = (wall) => wall?.rooms.map((index) => plan.rooms[index]?.id) ?? [];
  const doors = (plan.doors ?? []).map((door) => ({ door, between: between(doorWall(walls, door)), places: ways(door.at).map((take) => take(door.at)) }));
  const told = toldWalls(shellFor(plan, { outline: outlineOf(pairs.map(({ from }) => from)), inner: INNER_WALL }));
  const open = told.open.flatMap(({ a, b }) => ways(middle(a, b)).slice(0, 1).map((take) => ({ a: take(a), b: take(b) })));
  const own = told.own.flatMap(({ by, pieces }) => pieces.map(({ a, b, ...piece }) => ({ by, between: between(piece), places: ways(middle(a, b)).map((take) => ({ at: take(middle(a, b)), way: heading(take(a), take(b)) })) })));
  return { rooms, doors, own, open };
}

/** What of a floor no room covers: [outline]; nothing where walls run askew. */
function gaps(rooms, outline) {
  if (![outline, ...rooms.map((room) => room.points)].every(upright)) return [];
  const rings = rooms.map((room) => room.points);
  const [xs, zs] = [0, 1].map((axis) => lines([outline, ...rings].flatMap((ring) => ring.map((p) => p[axis]))));
  return traced(xs, zs, (p) => inside(outline, p) && !rings.some((ring) => inside(ring, p)));
}

/** Rooms that wings now standing in each other's way would put on top of each other: the larger one keeps the place. */
function apart(rooms) {
  const all = rooms.flatMap((entry) => entry.rings.map((ring, index) => ({ entry, ring, index })));
  if (!all.every(({ ring }) => upright(ring))) return rooms;
  // What was split off a room comes last
  all.sort((one, other) => (one.index > 0) - (other.index > 0) || area(other.ring) - area(one.ring));
  const placed = [];
  for (const piece of all) {
    const [xs, zs] = [0, 1].map((axis) => lines([...placed.flatMap(({ ring }) => ring), ...piece.ring].map((p) => p[axis])));
    const left = traced(xs, zs, (p) => inside(piece.ring, p) && !placed.some(({ ring }) => inside(ring, p)));
    placed.push(...left.map((ring) => ({ entry: piece.entry, ring })));
  }
  return rooms.map((entry) => ({ ...entry, rings: placed.filter((piece) => piece.entry === entry).map(({ ring }) => ring) }));
}

/** A plan on the changed parts of its building. */
function refitted(plan, pairs, added, frame, floor, stretch) {
  const { rooms: gone, doors, own, open: unwalled } = carried(plan, pairs, frame, stretch);
  const taken = plan.rooms.map(({ id }) => ({ id }));
  const rooms = apart(gone).flatMap(({ room, rings }) => rings.map((points, index) => {
    if (index === 0) return { ...room, points };
    const part = { id: freeId(taken), name: null, points };
    taken.push(part);
    return part;
  }));
  // A new wing is a room of its own, and so is what else lies open now; a strip too narrow for one goes to the room beside it
  const whole = gaps(plan.rooms, outlineOf(pairs.map(({ from }) => from))).length === 0;
  const open = whole ? gaps(rooms, floor.outline) : added.flatMap((part) => gaps(rooms, rectangle(part)));
  for (const points of open) {
    const wing = added.find((part) => inside(rectangle(part), labelPlace(points)));
    if (wing || fits(points, floor)) {
      const room = { id: freeId(taken), name: wing?.name ?? null, points };
      taken.push(room);
      rooms.push(room);
      continue;
    }
    // The one it has the longest wall with: joined, that wall is gone from both
    const beside = rooms.map((room) => ({ room, rings: together([room.points, points]) })).filter(({ rings }) => rings.length === 1)
      .map(({ room, rings: [ring] }) => ({ room, ring, shared: round(room.points) + round(points) - round(ring) }));
    if (beside.length) {
      const { room, ring } = beside.reduce((best, entry) => (entry.shared > best.shared ? entry : best));
      room.points = ring;
    }
  }
  const walls = innerWalls({ rooms }, floor.outline);
  const thick = own.flatMap(({ by, between, places }) => {
    const alike = ({ way }) => walls.filter((wall) => Math.abs(cross(way, heading(wall.a, wall.b))) < 0.05);
    // Its stretch may be gone, or run elsewhere now: then the nearest one the same way between the same two rooms
    const nearby = places.slice(0, 1).flatMap((place) => alike(place).filter((wall) => between.every((id) => wall.rooms.some((index) => rooms[index]?.id === id)))
      .map((wall) => ({ wall, away: nearest(place.at, wall.a, wall.b).away }))).sort((one, other) => one.away - other.away);
    const wall = places.map((place) => nearestWall(alike(place), place.at)).find(Boolean) ?? nearby[0]?.wall;
    return wall ? [{ a: wall.a, b: wall.b, by }] : [];
  });
  const next = withWalls({ ...plan, rooms }, floor.outline, { own: thick, open: unwalled });
  const shell = shellFor(next, floor);
  const kept = doors.flatMap(({ door, between, places }) => {
    const spot = (wall) => wall && !isOpen(shell.inner, wall.a, wall.b) && doorIn(wall, places[0], door.width ?? 0.9, shell);
    const at = places.find((place) => spot(doorWall(walls, { at: place })));
    if (at || !places.length) return at ? [{ ...door, at }] : [];
    // Its stretch of the wall is gone, or too short by now: the nearest place between the same two rooms
    const spots = walls.filter((wall) => between.every((id) => wall.rooms.some((index) => rooms[index]?.id === id))).map(spot).filter(Boolean);
    return spots.length ? [{ ...door, ...closest(spots, places[0]) }] : [];
  });
  return seated({ ...next, doors: kept }, shell);
}

/**
 * A plan's stairs in the changed building: with the walls they lean on, else with the part they are in (in proportion with
 * the house where its size was wrong: `scaled`), and never out of it. Those of a wing taken away are gone with it.
 */
function stairsGone(plan, pairs, frame, was, shell, stretch, scaled) {
  const takes = pairs.map(({ from, to }) => ({ from, to, ring: rectangle(from), take: to && moved(from, to, frame, stretch) }));
  const faces = wallFaces(plan.rooms.length ? plan : { rooms: [{ points: was.outline }] }, was);
  return plan.stairs.flatMap((stairs) => {
    const centre = middle(...stairs.corners);
    const home = takes.find(({ ring }) => inside(ring, centre));
    if (!home) return [stairs];
    if (!home.take) return [];
    const by = (p) => minus(home.take(p), point(p));
    const thicker = (face) => {
      const at = (face.from + face.to) / 2;
      const p = face.axis ? [at, face.wall] : [face.wall, at];
      if (face.outside) return face.into * (thickAt(shell.outer, home.take(p)) - thickAt(was.outer, p));
      // One with a thickness of its own keeps it
      return innerOf(was.inner, ...ends(face))?.own ? 0 : (face.into * (usualInner(shell.inner) - usualInner(was.inner))) / 2;
    };
    const gone = following(stairs, faces.map((face) => ({ ...face, by: by(face.axis ? [centre[0], face.wall] : [face.wall, centre[1]])[face.axis] + thicker(face) })),
      scaled ? stairs.corners.map(by) : [by(centre), by(centre)]);
    if (alike(home.from, home.to)) return [gone];
    // Back in from where the house does not reach any more
    const ring = rectangle(home.to);
    const inwards = [0, 1].map((axis) => {
      const [first, last] = [Math.min, Math.max].map((most) => most(...ring.map((p) => p[axis])));
      const [low, high] = [[first, 1], [last, -1]].map(([at, into]) => at + into * thickAt(shell.outer, middle(...ring.filter((p) => p[axis] === at))));
      const [from, to] = gone.corners.map((corner) => corner[axis]);
      return to - from > high - low ? 0 : from < low - LEANS ? low - from : to > high + LEANS ? high - to : 0;
    });
    return [{ ...gone, corners: gone.corners.map((corner) => corner.map((value, axis) => Math.round((value + inwards[axis]) * 1000) / 1000 || 0)) }];
  });
}

/** Whether a part of a building is where and as large as it was. */
const alike = (from, to) => to && rectangle(from).every((p, index) => same(p, rectangle(to)[index]));

/**
 * Plans of a building whose outside changed. Rooms go with the part of the building they are in: walls on its outside
 * with it, the others stay where they are, or all in proportion where they would not fit any more (or with `stretch`,
 * for a size that is corrected). Rooms go only with a wing taken away. Plans of floors the building no longer has stay.
 */
export function refitPlans(before, after, { stretch = false } = {}) {
  return (after.plans ?? []).map((plan) => {
    if (!(plan.rooms.length || plan.stairs?.length) || !hasFloor(after, plan.floor)) return plan;
    const shell = shellOf({ ...after, plans: [] }, plan.floor);
    const now = partsAt(after, plan.floor).filter(({ out }) => inside(shell.outline, out([0, 0])));
    const frame = frameOf(now);
    const wings = sameWings(before.wings, after.wings);
    let old = partsAt(before, plan.floor);
    // A floor that is back: as it was left, whatever the house looked like in between
    if (!hasFloor(before, plan.floor)) old = now;
    const pairs = old.map((from) => ({ from, to: now.find(({ wing }) => wing === (from.wing === null ? null : wings[from.wing])) ?? null }));
    const added = now.filter((part) => !pairs.some(({ to }) => to === part));
    const was = shellFor(plan, { outline: outlineOf(old), outer: outersOf(before, old, plan.floor), inner: before.inner_wall ?? INNER_WALL });
    const withStairs = (next, share) => (plan.stairs?.length ? { ...next, stairs: stairsGone(plan, pairs, frame, was, shell, share, stretch) } : next);
    if (!added.length && pairs.every(({ from, to }) => alike(from, to))) return JSON.stringify(was.outer) === JSON.stringify(shell.outer) && usualInner(was.inner) === shell.inner ? plan : withStairs(plan, false);
    if (!plan.rooms.length) return withStairs(plan, stretch);
    const first = refitted(plan, pairs, added, frame, shell, stretch);
    const held = plan.rooms.filter((room) => pairs.some(({ from, to }) => to && inside(rectangle(from), labelPlace(room.points))));
    const lost = held.some((room) => !first.rooms.some((entry) => entry.id === room.id)) || first.rooms.some((room) => !fits(room.points, shellFor(first, shell)));
    return lost && !stretch ? withStairs(refitted(plan, pairs, added, frame, shell, true), true) : withStairs(first, stretch);
  });
}
