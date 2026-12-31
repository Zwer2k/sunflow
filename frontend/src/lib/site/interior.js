/**
 * One floor of a building seen from inside, as three.js meshes in the building's frame: the rooms'
 * floors, outer walls with their windows, walls between rooms with doors. Walls towards the viewer are
 * cut low like in a doll's house, only to the eye: they shade as high as they are, and so does what is
 * above the floor, so the sun falls in as it would.
 */
import * as THREE from "../../../vendor/three/three.module.js";
import { crossings, floorBase, openingBottom, openingOutline, storeys, wingOwner } from "./openings.js";
import { along, area, clearOutline, distance, doorWall, heading, innerWalls, labelPlace, middle, nearest, partOutlines, planOf, planOpenings, roomHue, shellOf, tidy } from "./rooms.js";

// Height the walls are cut at, over the floor
const CUT = 1.05;
const SLAB = 0.2;
const FRAME = 0.06;
const SUNK = 0.08;
// What a wall keeps between two openings and at its ends: too narrow to be seen, yet no two holes meet
const POST = 0.02;
// Openings with less than this left of them are none
const LEAST = 0.1;
// Rooms give back a little light of their own, so they can be told apart in the shade and at night
const GLOW = 0.2;
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const minus = (a, b) => [a[0] - b[0], a[1] - b[1]];

/** Draws nothing and still casts its shadow; the second one that of thin bars. */
export const SHADOW_ONLY = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false, side: THREE.DoubleSide });
export const SHADOW_WIRE = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false, side: THREE.DoubleSide, wireframe: true });

/** A flat piece over an outline of [x, z], from a height up by its thickness. */
function slab(outline, y, thick, material) {
  // Drawn in x and -z, so it faces up once laid down
  const shape = new THREE.Shape(outline.map(([x, z]) => new THREE.Vector2(x, -z)));
  const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth: thick, bevelEnabled: false }), material);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = y;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/** What of an outline lies at least so far in a direction. */
function beyond(outline, way, from) {
  return outline.flatMap((a, index) => {
    const b = outline[(index + 1) % outline.length];
    const [p, q] = [dot(a, way) - from, dot(b, way) - from];
    return [...(p >= 0 ? [a] : []), ...(p * q < 0 ? [along(a, minus(b, a), p / (p - q))] : [])];
  });
}

/** What of an outline can be open beside another one: all of it past the line between them that leaves the most. */
function beside(outline, other) {
  const ways = [outline, other].flatMap((ring) => ring.map((a, index) => heading(a, ring[(index + 1) % ring.length]))).flatMap(([x, y]) => [[y, -x], [-y, x]]);
  return ways.map((way) => beyond(outline, way, Math.max(...other.map((p) => dot(p, way))) + POST))
    .reduce((best, part) => (Math.abs(area(part)) > Math.abs(area(best)) ? part : best));
}

/** The openings as holes a wall can have: cut back where they reach past it or into a larger one. */
function fitting(gaps, long, high) {
  const edges = [[[1, 0], POST], [[-1, 0], POST - long], [[0, 1], 0], [[0, -1], 0.03 - high]];
  const within = gaps.map((gap) => ({ ...gap, outline: edges.reduce((left, [way, from]) => beyond(left, way, from), gap.outline) }));
  const reach = (outline, axis) => Math.max(...outline.map((p) => p[axis])) - Math.min(...outline.map((p) => p[axis]));
  const kept = [];
  for (const gap of within.sort((a, b) => Math.abs(area(b.outline)) - Math.abs(area(a.outline)))) {
    const outline = tidy(kept.reduce((left, other) => beside(left, other.outline), gap.outline));
    if (outline.length >= 3 && reach(outline, 0) >= LEAST && reach(outline, 1) >= LEAST) kept.push({ ...gap, outline });
  }
  return kept;
}

/** A wall seen from its side with its openings as holes; it reaches a little into the floor, so no light creeps in under it. */
function wallShape(long, high, gaps) {
  const shape = new THREE.Shape([[0, -SUNK], [long, -SUNK], [long, high], [0, high]].map(([x, y]) => new THREE.Vector2(x, y)));
  // Each a hair off the others' height: corners in one line would leave pin holes in the wall
  shape.holes = gaps.map(({ outline }, index) => new THREE.Path(outline.map(([x, y]) => new THREE.Vector2(x, (y < 0.02 ? -0.005 : y) + index * 1e-4))));
  return shape;
}

/**
 * The inside of a floor. userData: turn(toViewer) shows the walls for a direction [x, z] in the
 * building's frame from it to the viewer (null: from above), level(y) tells the height in the world the
 * building stands at, outline and base are the floor's outside and its height over the ground, labels the
 * rooms' names with their places, dispose() frees what is its own.
 */
export function buildInterior(object, floor) {
  const group = new THREE.Group();
  const { outline, outer, inner } = shellOf(object, floor);
  const plan = planOf(object, floor);
  const base = floorBase(object, floor);
  const high = storeys(object)[floor] ?? 2.8;
  const plane = new THREE.Plane(new THREE.Vector3(0, -1, 0), base + CUT);
  const made = [];
  const paint = (color, options = {}) => {
    const material = new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: GLOW, roughness: 0.9, metalness: 0, shadowSide: THREE.DoubleSide, ...options });
    made.push(material);
    return material;
  };
  /** A colour whole and cut at the height of the plane. */
  const both = (color, options = {}) => [paint(color, options), paint(color, { ...options, clippingPlanes: [plane] })];
  const wall = both("#f3f0ea");
  const frame = both("#fbfaf7");
  const wood = both("#a8794f");
  const glass = both("#bcd7e6", { transparent: true, opacity: 0.3, side: THREE.DoubleSide, depthWrite: false });
  const section = paint("#4a4e55");
  const turned = [];

  /** One wall from a to b (its thickness from there to its left), its openings with what is in them. */
  const raise = (a, b, thick, shift, gaps, normal) => {
    const long = distance(a, b);
    const way = heading(a, b);
    const kept = fitting(gaps, long, high);
    const part = new THREE.Group();
    // x along the wall, y up, z to the left of its direction
    part.applyMatrix4(new THREE.Matrix4().makeBasis(new THREE.Vector3(way[0], 0, way[1]), new THREE.Vector3(0, 1, 0), new THREE.Vector3(-way[1], 0, way[0])));
    part.position.set(a[0], base, a[1]);
    const pieces = [];
    const add = (geometry, looks, { cast = true, z = 0 } = {}) => {
      const mesh = new THREE.Mesh(geometry, looks[1]);
      mesh.position.z = z;
      mesh.castShadow = cast;
      mesh.receiveShadow = cast;
      part.add(mesh);
      pieces.push([mesh, looks]);
    };
    add(new THREE.ExtrudeGeometry(wallShape(long, high, kept), { depth: thick, bevelEnabled: false }), wall, { z: shift });
    for (const { outline: gap, fill, deep } of kept) {
      const shape = new THREE.Shape(gap.map(([x, y]) => new THREE.Vector2(x, y)));
      if (fill === "leaf") add(new THREE.ExtrudeGeometry(shape, { depth: 0.045, bevelEnabled: false }), wood, { z: shift + deep });
      else if (fill === "glass") {
        add(new THREE.ShapeGeometry(shape), glass, { cast: false, z: shift + deep + FRAME / 2 });
        const middle_ = [gap.reduce((sum, [x]) => sum + x, 0) / gap.length, gap.reduce((sum, [, y]) => sum + y, 0) / gap.length];
        const ring = new THREE.Shape(gap.map(([x, y]) => new THREE.Vector2(x, y)));
        // The frame's inner edge: a little towards the middle
        const [w, h] = [Math.max(...gap.map(([x]) => Math.abs(x - middle_[0]))), Math.max(...gap.map(([, y]) => Math.abs(y - middle_[1])))];
        const [sx, sy] = [Math.max(1 - FRAME / w, 0.2), Math.max(1 - FRAME / h, 0.2)];
        ring.holes = [new THREE.Path(gap.map(([x, y]) => new THREE.Vector2(middle_[0] + (x - middle_[0]) * sx, middle_[1] + (y - middle_[1]) * sy)))];
        add(new THREE.ExtrudeGeometry(ring, { depth: FRAME, bevelEnabled: false }), frame, { cast: false, z: shift + deep });
      }
    }
    // What the cut shows: the wall from above, without its openings
    const caps = new THREE.Group();
    let from = 0;
    const spans = kept.flatMap(({ outline: gap }) => crossings(gap, 1, CUT)).sort((p, q) => p[0] - q[0]);
    for (const [start, end] of [...spans, [long, long]]) {
      if (start - from > 0.01) {
        const cap = new THREE.Mesh(new THREE.BoxGeometry(start - from, 0.012, thick), section);
        cap.position.set((from + start) / 2, CUT, shift + thick / 2);
        caps.add(cap);
      }
      from = Math.max(from, end);
    }
    part.add(caps);
    group.add(part);
    turned.push({ normal, show: (cut) => {
      caps.visible = cut;
      for (const [mesh, looks] of pieces) mesh.material = looks[cut ? 1 : 0];
    } });
  };

  const openings = planOpenings(object, floor);
  outline.forEach((a, index) => {
    const b = outline[(index + 1) % outline.length];
    const way = heading(a, b);
    const gaps = openings.filter((entry) => {
      const at = minus(middle(entry.a, entry.b), a);
      // A wing may stand a little back from the line of the wall it continues
      return Math.abs(at[0] * way[1] - at[1] * way[0]) < 0.025 && dot(at, way) > 0 && dot(at, way) < distance(a, b);
    }).map(({ opening, wing, a: p, b: q }) => {
      const at = dot(minus(middle(p, q), a), way);
      const foot = openingBottom(wing === null ? object : wingOwner(object, object.wings[wing]), opening) - base;
      const door = opening.type === "door" || opening.type === "garage_door";
      // Seen from outside its right is this wall's way back
      return { outline: openingOutline(opening).map(([x, y]) => [at - x, y + foot]), fill: door ? "leaf" : "glass", deep: opening.reveal ?? 0.15 };
    });
    raise(a, b, outer, 0, gaps, [way[1], -way[0]]);
  });

  const walls = innerWalls(plan, outline);
  // How far a wall goes on at its end: to the middle of the one it meets, so corners close; but only just into the house's own, where a window may be
  const past = (end) => {
    if (outline.some((corner) => distance(corner, end) < 0.03)) return -POST;
    return outline.some((p, index) => nearest(end, p, outline[(index + 1) % outline.length]).away < 0.03) ? POST - outer : inner / 2;
  };
  for (const piece of walls) {
    const way = heading(piece.a, piece.b);
    const [a, b] = [along(piece.a, way, -past(piece.a)), along(piece.b, way, past(piece.b))];
    const gaps = plan.doors.filter((door) => doorWall(walls, door) === piece).map((door) => {
      const at = dot(minus(door.at, a), way);
      const [w, h] = [door.width / 2, Math.min(door.height ?? 2.05, high - 0.05)];
      return { outline: [[at - w, 0], [at + w, 0], [at + w, h], [at - w, h]], fill: { door: "leaf", glass: "glass" }[door.type ?? "door"], deep: inner / 2 - 0.02 };
    });
    raise(a, b, inner, -inner / 2, gaps, null);
  }

  // The floors, each room's a little of its colour in the plan, and the house below as a block
  group.add(slab(outline, base - SLAB, SLAB, paint("#cfc6b8")));
  const labels = plan.rooms.map((room, index) => {
    const clear = clearOutline(room.points, outline, outer, inner);
    const color = new THREE.Color("#d8cdbb").lerp(new THREE.Color(roomHue(room)), 0.2);
    const cover = slab(clear, base, 0.006, paint(color));
    cover.castShadow = false;
    group.add(cover);
    const [x, z] = labelPlace(clear);
    return { index, name: room.name, at: new THREE.Vector3(x, base + 0.05, z) };
  });
  if (floor > 0) group.add(slab(outline, object.plinth ?? 0.3, base - SLAB - (object.plinth ?? 0.3), paint(object.wall_color ?? "#b48c64", { emissiveIntensity: 0 })));
  // What is above, for its shadow alone: the ceiling, and on it the house and each wing as high as its own walls stand
  group.add(slab(outline, base + high - 0.04, SLAB, SHADOW_ONLY));
  for (const { owner, outline: part } of partOutlines(object, floor)) {
    const above = floorBase(owner, storeys(owner).length) - base - high;
    if (above > 0.01) group.add(slab(part, base + high, above, SHADOW_ONLY));
  }

  group.userData = {
    outline, base, labels,
    level: (y) => { plane.constant = y + base + CUT; },
    turn: (viewer) => { for (const { normal, show } of turned) show(!normal || !viewer || dot(normal, viewer) > 0.08); },
    dispose: () => {
      group.traverse((child) => child.geometry?.dispose());
      for (const material of made) material.dispose();
    },
  };
  return group;
}
