import { distance, nearest } from "./rooms.js";

/** What a measure catches at in a floor plan: the corners and the walls of the rooms and of the house, and the ends of openings. */
export function catches({ outline, rooms, openings }) {
  const rings = [outline, ...rooms];
  return {
    corners: [...rings.flat(), ...openings.flat()],
    walls: rings.flatMap((ring) => ring.map((point, index) => [point, ring[(index + 1) % ring.length]])),
  };
}

/** The point of some that is next to another, when it is near enough. */
export function caught(p, points, near) {
  const best = points.reduce((least, point) => (distance(p, point) < distance(p, least ?? point) + (least ? 0 : 1) ? point : least), null);
  return best && distance(p, best) <= near ? best : null;
}

/**
 * Where a measure's next point lands: on a corner near it, else straight across or along from the last point when that is
 * nearly so, and on a wall near it.
 */
export function measurePoint(p, { corners, walls }, near, from = null) {
  const corner = caught(p, corners, near);
  if (corner) return corner;
  const straight = from ? [0, 1].find((axis) => Math.abs(p[axis] - from[axis]) <= near) : undefined;
  const at = straight === undefined ? p : p.map((value, axis) => (axis === straight ? from[axis] : value));
  const onWalls = walls.map(([a, b]) => nearest(at, a, b)).filter(({ away }) => away <= near)
    // Led straight, only walls it meets count: one beside it would bend the measure
    .filter(({ place }) => straight === undefined || Math.abs(place[straight] - from[straight]) < 1e-6);
  return onWalls.reduce((best, entry) => (best && best.away <= entry.away ? best : entry), null)?.place ?? at;
}
