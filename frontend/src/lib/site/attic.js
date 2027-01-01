/**
 * The attic of a building: how high it is at each place under its slopes and in its dormers, what of it counts as
 * living space, and where the lines of a height run in its plan. Without three.js; heights are metres over its floor.
 */
import { atticOf, floorBase, roofPlanes } from "./openings.js";

// What roof and lining take, straight through the slope, and the thinner roof and cheeks of a dormer
export const ROOF = 0.25;
const DORMER_ROOF = 0.2;
const CHEEK = 0.1;
// Living space counts in full from the second height on, by half from the first one
export const HEIGHTS = [1, 2];
const CELL = 0.05;
const GRID = 0.1;
// A step between two places of the grid no slope makes
const JUMP = 0.5;
// So many places are looked at along a line of sight
const SIGHT = 16;

const RAD = Math.PI / 180;
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const WAYS = { roof_front: [0, 1], roof_back: [0, -1], roof_left: [-1, 0], roof_right: [1, 0] };

/** The slopes over an attic as seen from inside: height(p) = high - steep * dot(p, way). */
export function slopesIn(owner) {
  const floor = floorBase(owner, atticOf(owner));
  return roofPlanes(owner).map(({ way, edge, reach, tan }) => ({ way, steep: tan, high: edge + reach * tan - ROOF * Math.hypot(1, tan) - floor }));
}

/** The dormers and roof windows on its slopes as [x0, z0, x1, z1] in the building's frame: {index, part, box, height(p) inside a dormer}. */
export function partsOfRoof(owner) {
  const floor = floorBase(owner, atticOf(owner));
  const planes = roofPlanes(owner);
  return (owner.roof_parts ?? []).flatMap((part, index) => {
    const way = WAYS[part.surface ?? "roof_front"];
    const plane = way && planes.find((entry) => dot(entry.way, way) > 0.99);
    const type = part.type ?? "dormer";
    if (!plane || type === "chimney" || (type === "dormer" && plane.tan <= 0.05)) return [];
    const { edge, reach, tan } = plane;
    const right = [way[1], -way[0]];
    const [width, tall, up, at] = [part.width ?? 2.4, part.height ?? 1.6, part.offset_up ?? 1, part.offset ?? 0];
    const flat = 1 / Math.hypot(1, tan);
    const front = reach - up * flat;
    const roof = part.roof ?? "shed";
    const pitch = Math.tan((part.pitch ?? 12) * RAD);
    const rising = roof === "shed" ? Math.min(pitch, tan * 0.8) : 0;
    const deep = type === "skylight" ? tall * flat : Math.min(tall / Math.max(tan - rising, 0.05), Math.max(2 * reach - up * flat - 0.2, 0.4));
    const corners = [[at - width / 2, front], [at + width / 2, front - deep]].map(([x, out]) => [x * right[0] + out * way[0], x * right[1] + out * way[1]]);
    const box = [0, 1, 2, 3].map((side) => (side < 2 ? Math.min : Math.max)(corners[0][side % 2], corners[1][side % 2]));
    const foot = edge + up * flat * tan - floor;
    const height = type === "skylight" ? null : (p) => {
      const [across, back] = [Math.abs(dot(p, right) - at), front - dot(p, way)];
      if (across > width / 2 - CHEEK || back < CHEEK || back > deep) return -Infinity;
      return foot + tall + back * rising + (roof === "gable" ? (width / 2 - across) * pitch : 0) - DORMER_ROOF;
    };
    return [{ index, part, box, height }];
  });
}

/** Whether nothing of the roof is between two places [x, height, z] of an attic, both under it. */
export function seesUnder(ceiling, p, q) {
  for (let step = 1; step <= SIGHT; step++) {
    const [x, height, z] = [0, 1, 2].map((axis) => p[axis] + ((q[axis] - p[axis]) * step) / SIGHT);
    if (height > ceiling([x, z])) return false;
  }
  return true;
}

/** How high an attic is at a place of the building's frame, up to its flat ceiling where it has one: a function of [x, z]. */
export function ceilingOf(owner) {
  const slopes = slopesIn(owner);
  const dormers = partsOfRoof(owner).filter(({ height }) => height);
  const flat = owner.attic?.ceiling ?? Infinity;
  return (p) => Math.min(flat, Math.max(Math.min(...slopes.map(({ way, steep, high }) => high - steep * dot(p, way))), ...dormers.map(({ height }) => height(p))));
}

/** The square metres of an outline that count as living space; isFree tells what is not taken by stairs. */
export function livingArea(owner, ring, isFree = () => true) {
  const height = ceilingOf(owner);
  const [xs, zs] = [0, 1].map((axis) => ring.map((p) => p[axis]));
  let sum = 0;
  for (let z = Math.min(...zs) + CELL / 2; z < Math.max(...zs); z += CELL) {
    const met = ring.flatMap((a, index) => {
      const b = ring[(index + 1) % ring.length];
      return (a[1] <= z) === (b[1] <= z) ? [] : [a[0] + ((z - a[1]) / (b[1] - a[1])) * (b[0] - a[0])];
    }).sort((a, b) => a - b);
    for (let pair = 0; pair + 1 < met.length; pair += 2) {
      const count = Math.max(1, Math.round((met[pair + 1] - met[pair]) / CELL));
      const wide = (met[pair + 1] - met[pair]) / count;
      for (let at = 0; at < count; at++) {
        const p = [met[pair] + (at + 0.5) * wide, z];
        const high = height(p);
        if (high >= HEIGHTS[0] - 0.001 && isFree(p)) sum += (high >= HEIGHTS[1] - 0.001 ? 1 : 0.5) * wide * CELL;
      }
    }
  }
  return sum;
}

/** Where the attic is exactly so high: short lines [a, b] over the building's rectangle. */
export function heightLines(owner, at) {
  const height = ceilingOf(owner);
  const [w, d] = [owner.width / 2, owner.depth / 2];
  const [nx, nz] = [w, d].map((half) => Math.max(1, Math.round((2 * half) / GRID)));
  const place = (x, z) => [-w + (2 * w * x) / nx, -d + (2 * d * z) / nz];
  const over = Array.from({ length: nz + 1 }, (_, z) => Array.from({ length: nx + 1 }, (_2, x) => height(place(x, z)) - at));
  const lines = [];
  for (let z = 0; z < nz; z++) {
    for (let x = 0; x < nx; x++) {
      const corners = [[x, z], [x + 1, z], [x + 1, z + 1], [x, z + 1]];
      const met = corners.flatMap(([cx, cz], index) => {
        const [ex, ez] = corners[(index + 1) % 4];
        const [p, q] = [over[cz][cx], over[ez][ex]];
        if ((p >= 0) === (q >= 0)) return [];
        // At the cheek of a dormer the height jumps
        const share = Math.abs(p - q) < JUMP ? p / (p - q) : 0.5;
        const [a, b] = [place(cx, cz), place(ex, ez)];
        return [[a[0] + share * (b[0] - a[0]), a[1] + share * (b[1] - a[1])]];
      });
      for (let pair = 0; pair + 1 < met.length; pair += 2) lines.push([met[pair], met[pair + 1]]);
    }
  }
  return lines;
}
