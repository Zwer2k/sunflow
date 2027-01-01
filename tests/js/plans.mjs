/**
 * Floor plans for tests: what a user does in one as steps, and what has to hold afterwards. That is worked out here from
 * the corners of the rooms and the sizes of the building, another way than in the modules under test.
 */
import * as R from "../../frontend/src/lib/site/rooms.js";

// Corners are kept to 5 mm: nearer than this they are one, and one this near a wall is on it
const NEAR = 0.0045;
// Parts of a building that miss each other by less stand in one line
const MEET = 0.02;

const sum = (values) => values.reduce((total, value) => total + value, 0);
const minus = (a, b) => [a[0] - b[0], a[1] - b[1]];
const cross = (a, b) => a[0] * b[1] - a[1] * b[0];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const apart = (a, b) => Math.hypot(...minus(a, b));
const between = (a, b, share) => [a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share];
const edges = (ring) => ring.map((a, index) => [a, ring[(index + 1) % ring.length]]);
const area = (ring) => sum(edges(ring).map(([a, b]) => cross(a, b))) / 2;
/** How far a place is from a stretch. */
const away = (p, [a, b]) => apart(p, between(a, b, Math.min(Math.max(dot(minus(p, a), minus(b, a)) / apart(a, b) ** 2, 0), 1)));
/** Whether an outline runs round a place. */
const round = (ring, [x, z]) => edges(ring).filter(([a, b]) => a[1] > z !== b[1] > z && x < between(a, b, (z - a[1]) / (b[1] - a[1]))[0]).length % 2 === 1;
/** A place just outside an outline, beside the middle of one of its edges. */
function beyond([a, b]) {
  const [[x, z], [across, deep]] = [between(a, b, 0.5), minus(b, a)];
  return [x + (deep * NEAR) / apart(a, b), z - (across * NEAR) / apart(a, b)];
}

/** Whether an outline neither crosses nor touches itself, nor goes out and back the same way. */
function simple(ring) {
  const side = (p, [a, b]) => Math.sign(cross(minus(b, a), minus(p, a)));
  return ring.length > 2 && edges(ring).every((one, index, all) => all.slice(index + 1).every((other) => {
    const [mine, its] = [one.filter((p) => !other.includes(p)), other.filter((p) => !one.includes(p))];
    const crossing = mine.length + its.length === 4 && side(one[0], other) !== side(one[1], other) && side(other[0], one) !== side(other[1], one);
    return !crossing && [...mine.map((p) => away(p, other)), ...its.map((p) => away(p, one))].every((gap) => gap > NEAR);
  }));
}

/**
 * The rectangles a floor is made of: the house, and at its sides the wings that reach up to it, shifted to the right
 * seen from outside. A wing that stands apart from the rest is none of it.
 */
export function parts({ width, depth, floors, wings = [] }, floor) {
  const [w, d] = [width / 2, depth / 2];
  const box = (x0, z0, x1, z1) => [[x0, z0], [x1, z0], [x1, z1], [x0, z1]];
  const at = {
    front: (from, to, out) => box(from, d, to, d + out), back: (from, to, out) => box(-to, -d - out, -from, -d),
    left: (from, to, out) => box(-w - out, from, -w, to), right: (from, to, out) => box(w, -to, w + out, -from),
  };
  const touch = (one, other) => {
    const shared = [0, 1].map((axis) => Math.min(one[2][axis], other[2][axis]) - Math.max(one[0][axis], other[0][axis]));
    return Math.min(...shared) > -NEAR && Math.max(...shared) > NEAR;
  };
  const found = [box(-w, -d, w, d)];
  let left = wings.filter((wing) => (wing.floors ?? floors) > floor).map((wing) => at[wing.side](wing.offset - wing.width / 2, wing.offset + wing.width / 2, wing.depth));
  for (const part of found) {
    found.push(...left.filter((wing) => touch(part, wing)));
    left = left.filter((wing) => !touch(part, wing));
  }
  return found;
}

/** The fields between all the lines corners lie on, with how many of the outlines run round each. */
export function fields(rings, others = []) {
  const [xs, zs] = [0, 1].map((axis) => [...new Set([...rings, ...others].flat().map((p) => p[axis]))].sort((a, b) => a - b));
  return xs.slice(1).flatMap((x, i) => zs.slice(1).map((z, j) => {
    const at = [(xs[i] + x) / 2, (zs[j] + z) / 2];
    return { at, narrow: Math.min(x - xs[i], z - zs[j]), count: rings.filter((ring) => round(ring, at)).length, others: others.filter((ring) => round(ring, at)).length };
  }));
}

/** An outline's edges cut where corners lie on them. */
const pieces = (ring, corners) => edges(ring).flatMap(([a, b]) => {
  const on = [a, b, ...corners.filter((p) => away(p, [a, b]) < NEAR)].sort((p, q) => apart(p, a) - apart(q, a));
  return edges(on.filter((p, index) => !index || apart(p, on[index - 1]) > NEAR)).slice(0, -1);
});

const AROUND = ["front", "right", "back", "left"];
/** How thick the outer wall at a place is: that of the rectangles it is on the edge of, the thicker one at a corner. */
function thickness(house, floor, at) {
  const usual = house.outer_wall ?? 0.36;
  // The edges of a rectangle in the order parts() gives them, by the building's sides
  const looks = ["back", "right", "front", "left"];
  const standing = [house, ...(house.wings ?? []).filter((wing) => (wing.floors ?? house.floors) > floor)];
  const boxes = standing.map((part, index) => (index ? parts({ ...house, wings: [part] }, floor)[1] : parts({ ...house, wings: [] }, floor)[0]));
  const found = boxes.flatMap((box, index) => (box ? edges(box) : []).flatMap((edge, number) => {
    if (away(at, edge) >= MEET) return [];
    const turned = index ? AROUND[(AROUND.indexOf(looks[number]) - AROUND.indexOf(standing[index].side) + 4) % 4] : looks[number];
    return index && turned === "back" ? [] : [standing[index].outer_walls?.[turned] ?? usual];
  }));
  return found.length ? Math.max(...found) : usual;
}

/** How thick the wall between rooms at a place is: 0 where a place without a wall is on the same stretch, else that of a wall told for a place it goes straight on to, without a gap. */
function across(plan, walls, usual, [a, b]) {
  const [way, mid] = [minus(b, a).map((value) => value / apart(a, b)), between(a, b, 0.5)];
  if ((plan.unwalled ?? []).some((bare) => walls.some((wall) => away(bare, [wall.a, wall.b]) < NEAR && away(mid, [wall.a, wall.b]) < NEAR))) return 0;
  const at = (p) => dot(minus(p, mid), way);
  const line = walls.filter((wall) => [wall.a, wall.b].every((p) => Math.abs(cross(minus(p, mid), way)) < NEAR));
  const found = (plan.walls ?? []).filter((told) => {
    const [from, to] = [Math.min(at(told.at), 0), Math.max(at(told.at), 0)];
    const covered = sum(line.map((wall) => Math.max(Math.min(Math.max(at(wall.a), at(wall.b)), to) - Math.max(Math.min(at(wall.a), at(wall.b)), from), 0)));
    return Math.abs(cross(minus(told.at, mid), way)) < NEAR && covered > to - from - NEAR;
  });
  return found[0]?.thickness ?? usual;
}

/** The area between the faces of an upright room's walls: without the strip each takes, what two share in a corner counted once. */
function clearArea(ring, outline, house, floor, inner, corners) {
  const boxes = (house.wings ?? []).flatMap((wing) => parts({ ...house, wings: [wing] }, floor)).flat();
  const walls = pieces(ring, [...outline, ...boxes, ...corners]).map(([a, b]) => {
    const outside = edges(outline).some((edge) => away(between(a, b, 0.5), edge) < NEAR);
    return { way: minus(b, a).map((value) => value / apart(a, b)), long: apart(a, b), thick: outside ? thickness(house, floor, between(a, b, 0.5)) : inner([a, b]) / 2 };
  });
  const shared = walls.map(({ way, thick }, index) => cross(walls.at(index - 1).way, way) * walls.at(index - 1).thick * thick);
  return area(ring) - sum(walls.map(({ long, thick }) => long * thick)) + sum(shared);
}

/** What does not hold in a plan, in words. Rooms fill their floor once, walls and doors are between two of them, and the faces of its walls inside each. */
export function problems(house, floor, plan, { faces = true } = {}) {
  const { outline, outer, inner } = R.shellFor(plan, R.shellOf(house, floor));
  const rings = plan.rooms.map((room) => room.points);
  const names = plan.rooms.map((room) => room.name ?? room.id);
  const found = [];
  const holds = (good, ...words) => good || found.push(words.map((word) => (typeof word === "string" ? word : JSON.stringify(word))).join(" "));

  holds(new Set(plan.rooms.map(({ id }) => id)).size === rings.length, "two rooms with one id");
  rings.forEach((ring, index) => {
    holds(ring.flat().every((value) => Math.abs(value * 200 - Math.round(value * 200)) < 1e-6), names[index], "has corners between the 5 mm:", ring);
    holds(simple(ring) && area(ring) > 0, names[index], "is no simple outline:", ring);
  });
  const wrong = fields(rings, parts(house, floor)).filter(({ narrow, count, others }) => narrow > MEET + 0.005 && count !== Math.min(others, 1));
  holds(!wrong.length, "not in one room each:", wrong.map(({ at }) => at));
  holds(Math.abs(sum(rings.map(area)) - area(outline)) < 0.01, `the rooms have ${sum(rings.map(area))} of ${area(outline)} m²`);

  const corners = [...rings.flat(), ...outline];
  const walls = R.innerWalls(plan, outline);
  const key = (rooms, ends) => JSON.stringify([rooms, ends.map(String).sort()]);
  const shared = rings.flatMap((ring, index) => pieces(ring, corners).map((ends) => [[index, rings.findIndex((other) => round(other, beyond(ends)))], ends])).filter(([[one, other]]) => other > one);
  holds(shared.map(([rooms, ends]) => key(rooms, ends)).sort().join() === walls.map(({ a, b, rooms }) => key(rooms, [a, b])).sort().join(), "walls between other rooms:", walls);
  const thick = (ends) => across(plan, walls, house.inner_wall ?? 0.12, ends);
  (plan.walls ?? []).forEach(({ at, thickness: told }, index) => {
    const on = walls.filter(({ a, b }) => away(at, [a, b]) < NEAR);
    holds(on.length === 1 && [told, 0].includes(thick([on[0].a, on[0].b])), "a thickness for no wall, or one that has two:", plan.walls[index]);
  });

  holds((plan.unwalled ?? []).every((at) => walls.filter(({ a, b }) => away(at, [a, b]) < NEAR).length === 1), "open where no two rooms meet:", plan.unwalled);

  (plan.doors ?? []).forEach(({ at, width = 0.9 }) => {
    const wall = walls.find(({ a, b }) => away(at, [a, b]) < NEAR);
    const met = (end) => walls.filter(({ a, b }) => away(end, [a, b]) < NEAR && Math.abs(cross(minus(b, a), minus(wall.b, wall.a))) > 0.05 * apart(a, b) * apart(wall.a, wall.b));
    const taken = (end) => (edges(outline).some((edge) => away(end, edge) < NEAR) ? thickness(house, floor, end) : Math.max(...met(end).map(({ a, b }) => thick([a, b]))) / 2);
    holds(wall && thick([wall.a, wall.b]) && [wall.a, wall.b].every((end) => apart(at, end) > taken(end) + width / 2 - 0.005), "a door in no wall, or in the one at its end:", at, width, wall ?? "");
  });

  rings.filter(() => faces).forEach((ring, index) => {
    const clear = R.clearOutline(ring, outline, outer, inner);
    const upright = edges(ring).every(([a, b]) => a[0] === b[0] || a[1] === b[1]);
    holds(simple(clear) && clear.every((p) => round(ring, p) || edges(ring).some((edge) => away(p, edge) < NEAR)), names[index], "has faces outside itself:", clear, "of", ring);
    holds(!upright || Math.abs(area(clear) - clearArea(ring, outline, house, floor, thick, corners)) < 0.001, names[index], `has ${area(clear)} m² between its walls:`, clear, "of", ring);
  });
  return found;
}

const WAYS = { x: [1, 0], z: [0, 1], left: [-1, 0], right: [1, 0], back: [0, -1], front: [0, 1] };
const roomAt = (plan, at) => plan.rooms.findIndex((room) => round(room.points, at));
const wallAt = (plan, { outline }, at) => R.innerWalls(plan, outline).sort((one, other) => away(at, [one.a, one.b]) - away(at, [other.a, other.b]))[0];

/** What a user does in a plan at a place in it; null where there is nothing to do, or it is refused. */
const STEPS = {
  /** A wall through the place along x or z, from wall to wall. */
  wall(plan, shell, at, axis) {
    const [behind, ahead] = R.reach(plan.rooms[roomAt(plan, at)].points, at, WAYS[axis]);
    return R.divide(plan, shell, roomAt(plan, at), [R.along(at, WAYS[axis], -behind), R.along(at, WAYS[axis], ahead)]);
  },
  /** A wall with a corner at the place, from there on to the walls at two sides. */
  corner(plan, shell, at, one, other) {
    const end = (side) => R.along(at, WAYS[side], R.reach(plan.rooms[roomAt(plan, at)].points, at, WAYS[side])[1]);
    return R.divide(plan, shell, roomAt(plan, at), [end(one), at, end(other)]);
  },
  /** The wall nearest to the place moved to the right or to the front. */
  move(plan, shell, at, by) {
    const wall = wallAt(plan, shell, at);
    const [across, deep] = wall ? minus(wall.b, wall.a) : [];
    return wall ? R.moveWall(plan, shell, wall, across > deep ? by : -by) : null;
  },
  /** Only the part of the wall nearest to the place that is at the room of another place. */
  part(plan, shell, at, by, room) {
    const wall = wallAt(plan, shell, at);
    const index = roomAt(plan, room);
    const [across, deep] = wall ? minus(wall.b, wall.a) : [];
    return wall?.rooms.includes(index) ? R.moveWall(plan, shell, wall, across > deep ? by : -by, index) : null;
  },
  remove(plan, shell, at) {
    const wall = wallAt(plan, shell, at);
    return wall ? R.join(plan, ...wall.rooms, shell) : null;
  },
  door(plan, shell, at, width = 0.9) {
    const wall = wallAt(plan, shell, at);
    const place = wall && !R.isOpen(shell.inner, wall.a, wall.b) ? R.doorIn(wall, at, width, shell) : null;
    return place && { ...plan, doors: [...plan.doors, { type: "door", ...place }] };
  },
  thick(plan, shell, at, by) {
    const wall = wallAt(plan, shell, at);
    return wall ? R.thickenWall(plan, shell, wall, by) : null;
  },
  open(plan, shell, at, open = true) {
    const wall = wallAt(plan, shell, at);
    return wall && wall.rooms[1] !== null ? R.openWall(plan, shell, wall, open) : null;
  },
  name: (plan, shell, at, name) => ({ ...plan, rooms: plan.rooms.map((room, index) => (index === roomAt(plan, at) ? { ...room, name } : room)) }),
};

/** A plan after a step [what, where, ...]; null where that changes nothing. */
export const step = (house, floor, plan, [what, at, ...more]) => STEPS[what](plan, R.shellFor(plan, R.shellOf(house, floor)), at, ...more);

/** A floor's plan after a user's steps. */
export const edited = (house, steps, floor = 0) => steps.reduce((plan, next) => step(house, floor, plan, next) ?? plan, R.planOf(house, floor));

/** An outline as tests read it: from its leftmost corner on, to the millimetre. */
export function shown(ring) {
  const rounded = ring.map((p) => p.map((value) => Math.round(value * 1000) / 1000));
  const start = rounded.indexOf([...rounded].sort((p, q) => p[0] - q[0] || p[1] - q[1])[0]);
  return [...rounded.slice(start), ...rounded.slice(0, start)];
}

/** A plan as tests read it: its rooms by name, a rectangle as [x from, z from, x to, z to]; its doors as [x, z, width]; what does not hold in it. */
export function told(house, plan, options) {
  const room = (ring) => {
    const [xs, zs] = [0, 1].map((axis) => [...new Set(ring.map((p) => p[axis]))].sort((a, b) => a - b));
    return ring.length === 4 && xs.length === 2 && zs.length === 2 ? [xs[0], zs[0], xs[1], zs[1]] : shown(ring);
  };
  return {
    rooms: Object.fromEntries(plan.rooms.map(({ id, name, points }) => [name ?? id, room(points)])),
    doors: (plan.doors ?? []).map(({ at, width = 0.9 }) => [...at, width]), problems: problems(house, plan.floor, plan, options),
  };
}
