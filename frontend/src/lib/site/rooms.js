/**
 * The inside of a building as a floor plan: rooms as outlines that share their walls, doors in the
 * walls between them, and what an editor does with them (divide a room, join two, move a wall). Plain
 * geometry without three.js, in the building's own frame: [x, z] in metres from its middle, x to the
 * right and z to the front (the street), so a drawing with z downwards shows the front at the bottom.
 *
 * A room's outline runs along the middle of the walls between rooms and along the outside of the outer
 * walls. What is left between the walls' faces is worked out from it (clearOutline).
 */
import { autoOpenings, crossings, openingSize, storeys, wingOwner } from "./openings.js";

// Points nearer than this are one, and a point this near a wall is on it (metres)
const NEAR = 0.015;
export const OUTER_WALL = 0.36;
export const INNER_WALL = 0.12;
// The narrowest a room may get when a wall is moved, between the middles of its walls
const NARROWEST = 0.35;
const WING_TURN = { front: 0, right: Math.PI / 2, back: Math.PI, left: -Math.PI / 2 };

const cm = (value) => Math.round(value * 100) / 100;
const point = ([x, z]) => [cm(x), cm(z)];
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
const onRing = (p, ring) => edges(ring).some(([a, b]) => isOn(p, a, b));
/** Whether a stretch lies on one edge of an outline. */
const liesOn = (a, b, ring) => edges(ring).some(([c, d]) => isOn(a, c, d) && isOn(b, c, d));

export function inside(ring, p) {
  return crossings(ring, 1, p[1]).some(([from, to]) => p[0] >= from && p[0] <= to);
}

/** An outline without corners that are none: points falling together or lying straight between their neighbours. */
export function tidy(ring) {
  const apart = ring.filter((p, index) => !same(p, ring[(index + ring.length - 1) % ring.length]));
  const kept = apart.filter((p, index) => {
    const before = apart[(index + apart.length - 1) % apart.length];
    const after = apart[(index + 1) % apart.length];
    return Math.abs(cross(heading(before, p), heading(p, after))) > 0.002 || dot(heading(before, p), heading(p, after)) < 0;
  });
  return kept.length >= 3 ? kept : apart;
}

/** An outline with further points put in where they lie on its edges. */
function noded(ring, points) {
  return edges(ring).flatMap(([a, b]) => {
    const between = points.filter((p) => isOn(p, a, b) && !same(p, a) && !same(p, b));
    const sorted = between.map((p) => [nearest(p, a, b).at, p]).sort((p, q) => p[0] - q[0]).map(([, p]) => p);
    return [a, ...sorted.filter((p, index) => index === 0 || !same(p, sorted[index - 1]))];
  });
}

/** Whether an outline is one a room can have: not crossing itself, running the right way, not too narrow. */
function sound(ring) {
  if (ring.length < 3 || area(ring) < NARROWEST * NARROWEST) return false;
  const all = edges(ring);
  if (all.some(([a, b]) => distance(a, b) < NEAR)) return false;
  for (let i = 0; i < all.length; i++) {
    for (let j = i + 1; j < all.length; j++) {
      const [[a, b], [c, d]] = [all[i], all[j]];
      const next = j === i + 1 || (i === 0 && j === all.length - 1);
      if (next) continue;
      const side = (p, q, r) => cross(minus(q, p), minus(r, p));
      if (side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0) return false;
      // Edges running back beside each other leave a sliver between them
      const opposite = dot(heading(a, b), heading(c, d)) < -0.99;
      if (opposite) {
        const way = heading(a, b);
        const [from, to] = [Math.max(0, dot(minus(d, a), way)), Math.min(distance(a, b), dot(minus(c, a), way))];
        const apart = cross(way, minus(c, a));
        if (to - from > NEAR && apart < NARROWEST && apart > -NARROWEST && inside(ring, along(along(a, way, (from + to) / 2), [-way[1], way[0]], apart / 2))) return false;
      }
    }
  }
  return true;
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

/** Where a part of a building stands in the building's frame: turns its own [x, z] into the building's. */
function placeOf(object, wing) {
  if (wing === null) return (p) => p;
  const { side = "right", offset = 0 } = object.wings[wing];
  const deep = (object.wings[wing].depth ?? 4) / 2;
  const turn = WING_TURN[side];
  const [cos, sin] = [Math.cos(turn), Math.sin(turn)];
  const out = [sin, cos];
  // To the right seen from outside
  const right = [cos, -sin];
  const half = (side === "left" || side === "right" ? object.width : object.depth) / 2 + deep;
  const centre = [out[0] * half + right[0] * offset, out[1] * half + right[1] * offset];
  return ([x, z]) => [centre[0] + right[0] * x + out[0] * z, centre[1] + right[1] * x + out[1] * z];
}

/** The parts of a building that reach a floor: the building itself (wing null) and its wings. */
function partsAt(object, floor) {
  const wings = (object.wings ?? []).map((wing, index) => ({ wing: index, owner: wingOwner(object, wing) })).filter(({ owner }) => storeys(owner).length > floor);
  return [{ wing: null, owner: object }, ...wings];
}

/** The outside of a floor's walls: the building with the wings that reach up to it. */
export function planOutline(object, floor) {
  const rect = ({ wing, owner }) => {
    const [w, d] = [owner.width / 2, owner.depth / 2];
    return [[-w, -d], [w, -d], [w, d], [-w, d]].map(placeOf(object, wing)).map(point);
  };
  return partsAt(object, floor).map(rect).reduce((whole, part) => joined(whole, part) ?? whole);
}

const FACADES = {
  front: ([w, d], x) => [x, d], back: ([w, d], x) => [-x, -d], left: ([w], x) => [-w, x], right: ([w], x) => [w, -x],
};

/** The windows and doors in a floor's outer walls as stretches from a to b on their outside; index null: spread by Sunflow. */
export function planOpenings(object, floor) {
  const outline = planOutline(object, floor);
  return partsAt(object, floor).flatMap(({ wing, owner }) => {
    const place = placeOf(object, wing);
    const half = [owner.width / 2, owner.depth / 2];
    const auto = ["front", "back", "left", "right"].flatMap((side) => autoOpenings(owner, side, wing !== null)).map((opening) => ({ opening, index: null }));
    return [...(owner.openings ?? []).map((opening, index) => ({ opening, index })), ...auto]
      .filter(({ opening }) => (opening.floor ?? 0) === floor)
      .map(({ opening, index }) => {
        const side = opening.facade ?? "front";
        const { width } = openingSize(opening);
        const ends = [-1, 1].map((sign) => place(FACADES[side](half, (opening.offset ?? 0) + (sign * width) / 2)));
        return { wing, index, side, opening, a: ends[0], b: ends[1] };
      });
  }).filter(({ a, b }) => onRing(middle(a, b), outline));
}

/** The facade a place on a floor's outside belongs to: {wing, side, offset along it}; null where there is none. */
export function facadeAt(object, floor, p) {
  let best = null;
  for (const { wing, owner } of partsAt(object, floor)) {
    const place = placeOf(object, wing);
    const half = [owner.width / 2, owner.depth / 2];
    for (const side of ["front", "back", "left", "right"]) {
      if (wing !== null && side === "back") continue;
      const long = side === "left" || side === "right" ? owner.depth : owner.width;
      const [a, b] = [-long / 2, long / 2].map((x) => place(FACADES[side](half, x)));
      const found = nearest(p, a, b);
      if (!best || found.away < best.away) best = { wing, side, away: found.away, offset: cm((found.at - 0.5) * long), length: long, place: found.place, a, b };
    }
  }
  return best;
}

const CORNERS = { back_left: [-1, -1], back_right: [1, -1], front_right: [1, 1], front_left: [-1, 1] };

/** Where a corner of the building or of one of its wings is, by a name like "house:back_left" or "wing-0:front_right"; inner: between its outer walls. Null for one that is not there on a floor. */
export function cornerPlace(object, floor, key, inner = false) {
  const [part, corner] = key.split(":");
  const wing = part === "house" ? null : Number(part.slice(5));
  const found = partsAt(object, floor).find((entry) => entry.wing === wing);
  if (!found || !CORNERS[corner]) return null;
  const by = inner ? object.outer_wall ?? OUTER_WALL : 0;
  const [x, z] = CORNERS[corner];
  return placeOf(object, wing)([x * (found.owner.width / 2 - by), z * (found.owner.depth / 2 - by)]);
}

/**
 * Four corners of a floor's outside to find again in a picture of its plan, in order round the house from the
 * upper left: the building's own where all of them show, else those of it and its wings that lie furthest apart.
 */
export function planCorners(object, floor, inner = false) {
  const outline = planOutline(object, floor);
  // Only corners that stick out can be told in a picture
  const shows = (p) => outline.some((corner, index) => {
    const [before, after] = [outline[(index + outline.length - 1) % outline.length], outline[(index + 1) % outline.length]];
    return same(corner, p) && cross(minus(corner, before), minus(after, corner)) > 0;
  });
  const all = partsAt(object, floor).flatMap(({ wing }) => Object.keys(CORNERS).map((corner) => {
    const key = `${wing === null ? "house" : `wing-${wing}`}:${corner}`;
    return { key, outside: cornerPlace(object, floor, key), at: cornerPlace(object, floor, key, inner) };
  })).filter(({ outside }) => shows(outside));
  const house = all.filter(({ key }) => key.startsWith("house:"));
  const [xs, zs] = [outline.map(([x]) => x), outline.map(([, z]) => z)];
  const centre = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...zs) + Math.max(...zs)) / 2];
  const turn = ({ outside: [x, z] }) => Math.atan2(z - centre[1], x - centre[0]);
  // In order round the middle, beginning at the back on the left
  const ordered = (list) => {
    const sorted = [...list].sort((a, b) => turn(a) - turn(b));
    const first = sorted.reduce((best, entry, index) => (entry.outside[0] + entry.outside[1] < sorted[best].outside[0] + sorted[best].outside[1] ? index : best), 0);
    return [...sorted.slice(first), ...sorted.slice(0, first)];
  };
  let best = house.length === 4 ? ordered(house) : null;
  if (!best) {
    const round = ordered(all);
    let most = 0;
    for (let a = 0; a < round.length; a++) {
      for (let b = a + 1; b < round.length; b++) {
        for (let c = b + 1; c < round.length; c++) {
          for (let d = c + 1; d < round.length; d++) {
            const four = [round[a], round[b], round[c], round[d]];
            const size = area(four.map(({ outside }) => outside));
            if (size > most + 0.01) [best, most] = [four, size];
          }
        }
      }
    }
  }
  return (best ?? []).map(({ key, at, outside }) => ({ key, at, side: [outside[1] < centre[1] ? "back" : "front", outside[0] < centre[0] ? "left" : "right"] }));
}

/** The plan of a floor as kept with the building, or a new one: the whole floor as one room. */
export function planOf(object, floor) {
  const kept = (object.plans ?? []).find((plan) => plan.floor === floor && plan.rooms.length);
  return kept ?? { floor, rooms: [{ id: "room-1", name: null, points: planOutline(object, floor) }], doors: [] };
}

const HUES = ["#4a90d9", "#e0a100", "#3aa675", "#c56bb0", "#e07b4a", "#7a7ad6", "#4fb3bf", "#a3a33c"];
/** A room's colour, the same in the plan and inside. */
export function roomHue(room) {
  const number = Number(room.id.split("-").at(-1));
  return HUES[(Number.isFinite(number) && number > 0 ? number - 1 : room.id.length) % HUES.length];
}

/** Whether a floor has been divided into rooms (or named) at all. */
export const isPlanned = (object, floor) => (object.plans ?? []).some((plan) => plan.floor === floor && plan.rooms.length > 0);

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

/** All stretches that continue a wall straight on: what moves with it. */
export function wholeWall(walls, wall) {
  const way = heading(wall.a, wall.b);
  const line = walls.filter(({ a, b }) => Math.abs(cross(way, minus(a, wall.a))) < NEAR && Math.abs(cross(way, minus(b, wall.a))) < NEAR);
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

/** The plan with a wall moved sideways (to the left of its direction from a to b); null where that is not possible. */
export function moveWall(plan, outline, wall, by) {
  const line = wholeWall(innerWalls(plan, outline), wall);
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
      return [slid(p)];
    });
    return { ...room, points: tidy(points) };
  });
  if (rooms.some((room) => !sound(room.points) || !room.points.every((p) => onRing(p, outline) || inside(outline, p)))) return null;
  const doors = (plan.doors ?? []).map((door) => (isOn(door.at, line.a, line.b) ? { ...door, at: point(along(door.at, normal, by)) } : door));
  return { ...plan, rooms, doors };
}

const freeId = (rooms) => {
  let number = rooms.length + 1;
  while (rooms.some((room) => room.id === `room-${number}`)) number += 1;
  return `room-${number}`;
};

/** The plan with a room divided along a path from wall to wall; the larger part keeps its name. Null where the path is no wall. */
export function divide(plan, index, path) {
  const room = plan.rooms[index];
  const way = path.map(point);
  const [start, end] = [way[0], way.at(-1)];
  if (same(start, end)) return null;
  const ring = noded(room.points, [start, end]);
  const [from, to] = [ring.findIndex((p) => same(p, start)), ring.findIndex((p) => same(p, end))];
  if (from < 0 || to < 0 || from === to) return null;
  const round = (a, b) => Array.from({ length: ((b - a + ring.length) % ring.length) + 1 }, (_, step) => ring[(a + step) % ring.length]);
  const bends = way.slice(1, -1);
  const parts = [[...round(from, to), ...[...bends].reverse()], [...round(to, from), ...bends]].map(tidy);
  if (!parts.every(sound)) return null;
  parts.sort((a, b) => area(b) - area(a));
  const rooms = plan.rooms.map((entry, at) => (at === index ? { ...entry, points: parts[0] } : entry));
  return { ...plan, rooms: [...rooms, { id: freeId(rooms), name: null, points: parts[1] }] };
}

/** The plan with the wall between two rooms taken out; the named (else the larger) one stays. */
export function join(plan, one, other, outline) {
  const [a, b] = [plan.rooms[one], plan.rooms[other]];
  const points = joined(a.points, b.points);
  if (!points) return null;
  const keep = Boolean(a.name) === Boolean(b.name) ? (area(a.points) >= area(b.points) ? a : b) : a.name ? a : b;
  const rooms = plan.rooms.filter((room) => room !== a && room !== b);
  rooms.splice(Math.min(one, other), 0, { ...keep, points });
  return withoutLostDoors({ ...plan, rooms }, outline);
}

/** The stretch of wall a door is in, or null. */
export function doorWall(walls, door) {
  return walls.find(({ a, b }) => isOn(door.at, a, b)) ?? null;
}

/** The plan without doors whose wall is gone. */
export function withoutLostDoors(plan, outline) {
  const walls = innerWalls(plan, outline);
  return { ...plan, doors: (plan.doors ?? []).filter((door) => doorWall(walls, door)) };
}

/** The faces of a room's walls: its outline moved in by half an inner wall, or by a whole outer one. */
export function clearOutline(points, outline, outer = OUTER_WALL, inner = INNER_WALL) {
  const ring = noded(points, outline);
  const sides = edges(ring).map(([a, b]) => ({ a, b, by: liesOn(a, b, outline) ? outer : inner / 2 }));
  // Straight on with the same thickness is one side
  const merged = sides.filter((side, index) => {
    const before = sides[(index + sides.length - 1) % sides.length];
    return before.by !== side.by || Math.abs(cross(heading(before.a, before.b), heading(side.a, side.b))) > 0.002;
  });
  const line = ({ a, b, by }) => {
    const way = heading(a, b);
    return { at: along(a, [-way[1], way[0]], by), way };
  };
  return merged.flatMap((side, index) => {
    const [p, q] = [line(merged[(index + merged.length - 1) % merged.length]), line(side)];
    const turn = cross(p.way, q.way);
    // Two sides in one line with walls of different thickness: a step
    if (Math.abs(turn) < 0.002) return [along(p.at, p.way, dot(minus(side.a, p.at), p.way)), q.at];
    return [along(p.at, p.way, cross(minus(q.at, p.at), q.way) / turn)];
  });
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

/** A place well inside a room for its name: as far from all walls as possible. */
export function labelPlace(ring) {
  const [xs, zs] = [ring.map(([x]) => x), ring.map(([, z]) => z)];
  const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
  const all = edges(ring);
  let best = { away: -1, at: [(x0 + x1) / 2, (z0 + z1) / 2] };
  const STEPS = 16;
  for (let i = 1; i < STEPS; i++) {
    for (let j = 1; j < STEPS; j++) {
      const at = [x0 + ((x1 - x0) * i) / STEPS, z0 + ((z1 - z0) * j) / STEPS];
      if (!inside(ring, at)) continue;
      const away = Math.min(...all.map(([a, b]) => nearest(at, a, b).away));
      // Of places alike the one nearer the middle
      const off = distance(at, [(x0 + x1) / 2, (z0 + z1) / 2]) * 0.02;
      if (away - off > best.away) best = { away: away - off, at };
    }
  }
  return best.at;
}

/** A plan on an outside of another shape: rooms no longer there gone, new parts of the building as rooms of their own; empty where that leaves gaps. */
function reshaped(plan, object, outline) {
  const rooms = plan.rooms.filter((room) => inside(outline, labelPlace(room.points)));
  for (const { wing, owner } of partsAt(object, plan.floor)) {
    if (wing === null) continue;
    const [w, d] = [owner.width / 2, owner.depth / 2];
    const place = placeOf(object, wing);
    if (rooms.some((room) => inside(room.points, place([0, 0])))) continue;
    rooms.push({ id: freeId(rooms), name: object.wings[wing].name ?? null, points: [[-w, -d], [w, -d], [w, d], [-w, d]].map(place).map(point) });
  }
  const whole = area(outline);
  const covered = rooms.reduce((sum, room) => sum + area(room.points), 0);
  return Math.abs(covered - whole) < 0.01 * whole ? withoutLostDoors({ ...plan, rooms }, outline) : { ...plan, rooms: [], doors: [] };
}

/** Plans of a building whose outside changed: walls on the outside go with it, the others stay where they are as far as they can. */
export function refitPlans(before, after) {
  if (!(after.plans ?? []).length) return after.plans;
  return after.plans.map((plan) => {
    const [old, now] = [planOutline(before, plan.floor), planOutline(after, plan.floor)];
    if (old.length === now.length && old.every((p, index) => same(p, now[index]))) return plan;
    const lines = (ring, axis) => [...new Set(ring.map((p) => p[axis]))].sort((a, b) => a - b);
    const maps = [0, 1].map((axis) => [lines(old, axis), lines(now, axis)]);
    // A wing more or less: its area becomes a room or goes, the other rooms stay
    if (maps.some(([from, to]) => from.length !== to.length)) return reshaped(plan, after, now);
    const follow = (p, axis) => {
      const [from, to] = maps[axis];
      const at = from.findIndex((value) => Math.abs(value - p[axis]) < NEAR);
      if (at >= 0 && onRing(p, old)) return to[at];
      return Math.min(Math.max(p[axis], to[0]), to.at(-1));
    };
    const moved = (p) => point([follow(p, 0), follow(p, 1)]);
    const rooms = plan.rooms.map((room) => ({ ...room, points: tidy(room.points.map(moved)) }));
    if (rooms.some((room) => !sound(room.points))) return { ...plan, rooms: [], doors: [] };
    return withoutLostDoors({ ...plan, rooms, doors: (plan.doors ?? []).map((door) => ({ ...door, at: moved(door.at) })) }, now);
  });
}
