/**
 * One floor of a building seen from inside, as three.js meshes in the building's frame: the rooms'
 * floors, outer walls with their windows, walls between rooms with doors, stairs. Walls towards the viewer are
 * cut low like in a doll's house, only to the eye: they shade as high as they are, and so does what is
 * above the floor, so the sun falls in as it would.
 */
import * as THREE from "../../../vendor/three/three.module.js";
import { ceilingOf, livingArea, partsOfRoof, slopesIn } from "./attic.js";
import { BASEMENT, atticOf, crossings, eavesOf, floorBase, floorHeight, hasFloor, isLeaf, lightOutline, openingBottom, openingOutline, openingSize, wingOwner } from "./openings.js";
import { along, area, clearOutline, distance, doorPane, doorWall, heading, innerAt, innerMet, innerWalls, inside, isOpen, labelPlace, middle, nearest, outerWalls, partOutlines, planOf, planOpenings, roomHue, shellOf, thickAt, tidy, without } from "./rooms.js";
import { freeArea, openingsIn, stairGeometry, stairHeight, stairsOn, takenOn } from "./stairs.js";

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
// The floor of a room with a light on
const LAMP = "#ffb84d";
const LAMP_GLOW = 0.8;
// The ground a basement lies in shows as a plate this wide round it
const EARTH_AROUND = 1.5;
const EARTH = "#8a7560";
// Steps overlap by this, so no light comes through between them
const LAP = 0.03;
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

/** Flat pieces over an outline with rectangles left open. */
function sheets(ring, boxes, y, material) {
  return without(ring, boxes).map((piece) => {
    const mesh = new THREE.Mesh(new THREE.ShapeGeometry(new THREE.Shape(piece.map(([x, z]) => new THREE.Vector2(x, -z)))), material);
    mesh.rotation.x = -Math.PI / 2;
    mesh.position.y = y;
    mesh.receiveShadow = true;
    return mesh;
  });
}

const edgesOf = (ring) => ring.map((a, index) => [a, ring[(index + 1) % ring.length]]);

/** The edges round rectangles open in a floor, each with the floor to its right; none where they meet each other. */
function rims(ring, boxes) {
  return boxes.flatMap(([x0, z0, x1, z1]) => edgesOf([[x0, z0], [x1, z0], [x1, z1], [x0, z1]]).flatMap(([a, b]) => {
    const way = heading(a, b);
    const cuts = [...boxes.flatMap(([p, q, r, s]) => [[p, q], [r, s]]), ...ring].map((p) => dot(minus(p, a), way)).filter((at) => at > 0 && at < distance(a, b));
    return [0, ...cuts.sort((p, q) => p - q), distance(a, b)].flatMap((to, index, all) => {
      if (!index || to - all[index - 1] < 0.001) return [];
      const beside = along(along(a, way, (all[index - 1] + to) / 2), [way[1], -way[0]], 0.01);
      const open = !inside(ring, beside) || boxes.some(([p, q, r, s]) => beside[0] > p && beside[0] < r && beside[1] > q && beside[1] < s);
      return open ? [] : [[along(a, way, to), along(a, way, all[index - 1])]];
    });
  }));
}

/** Upright faces along edges [a, b], seen from their right. A storey is made of them alone: faces inside it would show as fine lines where they end. */
function upright(edges, y0, y1, material) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(edges.flatMap(([[ax, az], [bx, bz]]) => [bx, y0, bz, ax, y0, az, ax, y1, az, bx, y0, bz, ax, y1, az, bx, y1, bz]), 3));
  geometry.computeVertexNormals();
  const mesh = new THREE.Mesh(geometry, material);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/** What of an outline lies at least so far in a direction. */
export function beyond(outline, way, from) {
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

/** The openings as holes a wall can have: cut back where they reach past it, into a larger one or over what else bounds them, as [way, from] (see beyond). */
export function fitting(gaps, long, high, bounds = []) {
  const edges = [...bounds, [[1, 0], POST], [[-1, 0], POST - long], [[0, 1], 0], [[0, -1], 0.03 - high]];
  const within = gaps.map((gap) => ({ ...gap, outline: edges.reduce((left, [way, from]) => beyond(left, way, from), gap.outline) }));
  const reach = (outline, axis) => Math.max(...outline.map((p) => p[axis])) - Math.min(...outline.map((p) => p[axis]));
  const kept = [];
  for (const gap of within.sort((a, b) => Math.abs(area(b.outline)) - Math.abs(area(a.outline)))) {
    const outline = tidy(kept.reduce((left, other) => beside(left, other.outline), gap.outline));
    // The glass in a door that is cut back is left out where it no longer fits
    const glass = gap.glass?.every((p) => inside(outline, p)) ? gap.glass : null;
    if (outline.length >= 3 && reach(outline, 0) >= LEAST && reach(outline, 1) >= LEAST) kept.push({ ...gap, outline, glass });
  }
  return kept;
}

/** What bounds the openings of an attic's wall from a in a direction: its slopes and its level ceiling (see fitting). */
export const boundsUnder = (object, a, way) => [
  ...slopesIn(object).map(({ way: out, steep, high }) => [[-steep * dot(way, out), -1], POST - high + steep * dot(a, out)]), [[0, -1], POST - (object.attic.ceiling ?? floorHeight(object, atticOf(object)))],
];

/** The openings in one stretch of a floor's outer walls, from a to b on their outside: {opening, wing, index, outline, fill, glass, deep}, x along it and y over the floor; wing and index as planOpenings tells them, glass: the outline of that in a door. */
export function gapsIn(object, floor, a, b) {
  const way = heading(a, b);
  return planOpenings(object, floor).filter((entry) => {
    const at = minus(middle(entry.a, entry.b), a);
    // A wing may stand a little back from the line of the wall it continues
    return Math.abs(at[0] * way[1] - at[1] * way[0]) < 0.025 && dot(at, way) > 0 && dot(at, way) < distance(a, b);
  }).map(({ opening, wing, index, a: p, b: q }) => {
    const at = dot(minus(middle(p, q), a), way);
    const foot = openingBottom(wing === null ? object : wingOwner(object, object.wings[wing]), opening) - floorBase(object, floor);
    const door = isLeaf(opening);
    // Seen from outside its right is this wall's way back
    const placed = (outline) => outline?.map(([x, y]) => [at - x, y + foot]);
    return { opening, wing, index, outline: placed(openingOutline(opening)), fill: door ? "leaf" : "glass", glass: door ? placed(lightOutline(opening)) : null, deep: opening.reveal ?? 0.15, reach: [foot, foot + openingSize(opening).height] };
  });
}

/** The upper edge of a wall under a ceiling that is not level, from a along it: [x, height] where it bends. */
function under(ceiling, a, way, long) {
  const count = Math.max(1, Math.round(long / 0.05));
  const points = Array.from({ length: count + 1 }, (_, index) => (index / count) * long).map((x) => [x, Math.max(ceiling(along(a, way, x)), LEAST)]);
  const bends = (index) => {
    const [p, q, r] = [points[index - 1], points[index], points[index + 1]];
    return !p || !r || Math.abs(q[1] - (p[1] + r[1]) / 2) > 0.002;
  };
  return points.filter((_, index) => bends(index));
}

/** A wall seen from its side under its upper edge with its openings as holes; it reaches a little into the floor, so no light creeps in under it. */
function wallShape(long, top, gaps) {
  const shape = new THREE.Shape([[0, -SUNK], [long, -SUNK], ...[...top].reverse()].map(([x, y]) => new THREE.Vector2(x, y)));
  // Each a hair off the others' height: corners in one line would leave pin holes in the wall
  shape.holes = gaps.map(({ outline }, index) => new THREE.Path(outline.map(([x, y]) => new THREE.Vector2(x, (y < 0.02 ? -0.005 : y) + index * 1e-4))));
  return shape;
}

/**
 * The inside of a floor. userData: turn(toViewer) shows the walls for a direction [x, z] in the
 * building's frame from it to the viewer (null: from above), with `tall` none of them cut low, level(y) tells the height in the world the
 * building stands at, outline and base are the floor's outside and its height over the ground, high that of its walls, labels the
 * rooms with their names, places and sizes in m², lamps switches the light in each by its number, shafts what of the ground below stairs lead down through as [x0, z0, x1, z1], dispose() frees what is its own. `shell` leaves out what is below the floor.
 */
export function buildInterior(object, floor, shell = false) {
  const group = new THREE.Group();
  const { outline, outer, inner } = shellOf(object, floor);
  const plan = planOf(object, floor);
  const base = floorBase(object, floor);
  const high = floorHeight(object, floor) ?? 2.8;
  const attic = floor === atticOf(object);
  const ceiling = attic ? ceilingOf(object) : null;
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
    const top = ceiling ? under(ceiling, a, way, long) : [[0, high], [long, high]];
    // A window in the gable ends under the slopes
    const kept = fitting(gaps, long, high, ceiling ? boundsUnder(object, a, way) : []);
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
    add(new THREE.ExtrudeGeometry(wallShape(long, top, kept), { depth: thick, bevelEnabled: false }), wall, { z: shift });
    for (const { outline: gap, fill, deep, glass: pane } of kept) {
      const shape = new THREE.Shape(gap.map(([x, y]) => new THREE.Vector2(x, y)));
      if (fill === "leaf") {
        if (pane) {
          const cut = pane.map(([x, y]) => new THREE.Vector2(x, y));
          shape.holes = [new THREE.Path(cut)];
          add(new THREE.ShapeGeometry(new THREE.Shape(cut)), glass, { cast: false, z: shift + deep + 0.0225 });
        }
        add(new THREE.ExtrudeGeometry(shape, { depth: 0.045, bevelEnabled: false }), wood, { z: shift + deep });
      } else if (fill === "glass") {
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
    // Under a slope a wall may end below the cut
    const whole = crossings([[0, -SUNK], [long, -SUNK], ...[...top].reverse()], 1, CUT);
    const low = [0, ...whole.flat(), long].reduce((pairs, at, index, all) => (index % 2 ? [...pairs, [all[index - 1], at]] : pairs), []);
    const spans = [...low, ...kept.flatMap(({ outline: gap }) => crossings(gap, 1, CUT))].sort((p, q) => p[0] - q[0]);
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

  outerWalls({ outline, outer }).forEach(({ a, b, by }) => {
    const way = heading(a, b);
    raise(a, b, by, 0, gapsIn(object, floor, a, b), [way[1], -way[0]]);
  });

  const walls = innerWalls(plan, outline);
  // How far a wall goes on at its end: to the middle of the one it meets, so corners close; but only just into the house's own, where a window may be
  const past = (end, wall) => {
    if (outline.some((corner) => distance(corner, end) < 0.03)) return -POST;
    return outline.some((p, index) => nearest(end, p, outline[(index + 1) % outline.length]).away < 0.03) ? POST - thickAt(outer, end) : innerMet(inner, end, wall) / 2;
  };
  for (const piece of walls.filter(({ a, b }) => !isOpen(inner, a, b))) {
    const way = heading(piece.a, piece.b);
    const thick = innerAt(inner, piece.a, piece.b);
    const [a, b] = [along(piece.a, way, -past(piece.a, piece)), along(piece.b, way, past(piece.b, piece))];
    const gaps = plan.doors.filter((door) => doorWall(walls, door) === piece).map((door) => {
      const at = dot(minus(door.at, a), way);
      const w = door.width / 2;
      const over = ceiling ? Math.min(...[-1, -0.5, 0, 0.5, 1].map((side) => ceiling(along(door.at, way, side * w)))) : high;
      const h = Math.max(Math.min(door.height ?? 2.05, over - 0.05), LEAST);
      const [x0, y0, x1, y1] = (door.type === "glass" && door.glass && doorPane({ ...door, height: h }, way)) || [];
      const pane = x1 === undefined ? null : [[at + x0, y0], [at + x1, y0], [at + x1, y1], [at + x0, y1]];
      return {
        outline: [[at - w, 0], [at + w, 0], [at + w, h], [at - w, h]], glass: pane, deep: thick / 2 - 0.02,
        fill: { door: "leaf", glass: door.glass ? "leaf" : "glass" }[door.type ?? "door"],
      };
    });
    raise(a, b, thick, -thick / 2, gaps, null);
  }

  const treads = ["#c79c6c", "#b98d5e"].map((color) => paint(color));
  /** Stairs as people walk on them, from the height of the floor they start on. */
  const climb = (stairs, from, height) => {
    const { steps, rise } = stairGeometry(stairs, height);
    steps.forEach(({ ring, top }, index) => {
      const thick = Math.min(rise + LAP, top);
      group.add(slab(ring, from + top - thick, thick, treads[index % 2]));
    });
  };
  for (const stairs of stairsOn(object, floor)) climb(stairs, base, stairHeight(object, floor));

  // The floors, each room's a little of its colour in the plan, all of them open where stairs come up, and the house below as a block
  const below = openingsIn(object, floor);
  const open = below.flatMap(({ boxes }) => boxes);
  const ground = paint("#cfc6b8");
  const [round, shaft] = [edgesOf(outline), rims(outline, open)];
  const top = sheets(outline, open, base, ground);
  for (const piece of top) piece.castShadow = true;
  group.add(...top, upright([...round, ...shaft], base - SLAB, base, ground));
  const taken = takenOn(object, floor);
  const lamps = new Map();
  const labels = plan.rooms.flatMap((room, index) => {
    const clear = clearOutline(room.points, outline, outer, inner);
    // No room at all but ground, as high as the walls in front of it are cut
    if (room.undug) {
      group.add(slab(clear, base, CUT, paint(EARTH)));
      return [];
    }
    const color = new THREE.Color("#d8cdbb").lerp(new THREE.Color(roomHue(room)), 0.2);
    const floorPaint = paint(color);
    lamps.set(index, (on) => {
      floorPaint.emissive.set(on ? LAMP : color);
      floorPaint.emissiveIntensity = on ? LAMP_GLOW : GLOW;
    });
    group.add(...sheets(clear, open, base + 0.006, floorPaint));
    const [x, z] = labelPlace(clear, taken);
    const isFree = ([px, pz]) => !taken.some(([x0, z0, x1, z1]) => px > x0 && px < x1 && pz > z0 && pz < z1);
    return [{ index, name: room.name, room, size: attic ? livingArea(object, clear, isFree) : freeArea(clear, taken), at: new THREE.Vector3(x, base + 0.05, z) }];
  });
  if (floor === BASEMENT && !shell) {
    const earth = paint(EARTH, { emissiveIntensity: 0.1 });
    for (const { outline: part } of partOutlines(object, floor)) {
      const [xs, zs] = [0, 1].map((axis) => part.map((p) => p[axis]));
      const [x0, z0, x1, z1] = [Math.min(...xs) - EARTH_AROUND, Math.min(...zs) - EARTH_AROUND, Math.max(...xs) + EARTH_AROUND, Math.max(...zs) + EARTH_AROUND];
      group.add(slab([[x0, z0], [x1, z0], [x1, z1], [x0, z1]], base - 2 * SLAB, SLAB, earth));
    }
  }
  if ((floor > 0 || below.length) && !shell) {
    const block = paint(object.wall_color ?? "#b48c64", { emissiveIntensity: 0 });
    const plinth = object.plinth ?? 0.3;
    if (base - SLAB - plinth > 0.01) group.add(upright(round, plinth, base - SLAB, block));
    if (below.length) {
      // The stairs stand in a shaft through the storey below, with a floor of its own
      const foot = floorBase(object, floor - 1);
      // Where the ground lies lower than the floor the basement's walls hide what is in it
      if (floor === 0) group.add(upright(round, foot, base - SLAB, block));
      group.add(upright(shaft, foot, base - SLAB, block), ...open.map(([x0, z0, x1, z1]) => slab([[x0, z0], [x1, z0], [x1, z1], [x0, z1]], foot - 0.02, 0.025, paint("#8d857a"))));
      for (const { stairs } of below) climb(stairs, foot, stairHeight(object, floor - 1));
    }
  }
  // Where the roof comes down below the cut it shows, with the floor under it
  if (attic && !shell) {
    const slopes = slopesIn(object);
    const skin = paint(object.roof?.color ?? "#5f646c", { transparent: true, opacity: 0.45, side: THREE.DoubleSide, depthWrite: false });
    const dormers = partsOfRoof(object).filter(({ height }) => height).map(({ box }) => box);
    for (const { way, steep, high: over } of slopes) {
      const lower = beyond(outline, way, (over - CUT) / Math.max(steep, 1e-6));
      const own = slopes.reduce((ring, other) => (other.way === way ? ring : beyond(ring, [0, 1].map((axis) => steep * way[axis] - other.steep * other.way[axis]), over - other.high)), lower);
      if (own.length < 3) continue;
      for (const piece of sheets(own, dormers, 0, skin)) {
        const places = piece.geometry.attributes.position;
        // Laid down x stays and y becomes -z: what was flat is lifted to the slope
        for (let index = 0; index < places.count; index++) places.setZ(index, base + over - steep * dot([places.getX(index), -places.getY(index)], way));
        piece.receiveShadow = false;
        group.add(piece);
      }
    }
  }
  // What is above, for its shadow alone; over the attic that is the roof itself: the ceiling, and on it the house and each wing as high as its own walls stand
  const wells = hasFloor(object, floor + 1) ? openingsIn(object, floor + 1).flatMap(({ boxes }) => boxes) : [];
  for (const piece of attic ? [] : without(outline, wells)) group.add(slab(piece, base + high - 0.04, SLAB, SHADOW_ONLY));
  // Light comes down open stairs: there the next floor stands with its windows, not as a block
  const upper = wells.length ? buildInterior(object, floor + 1, true) : null;
  upper?.traverse((mesh) => {
    if (!mesh.isMesh) return;
    if (mesh.castShadow) mesh.material = SHADOW_ONLY;
    else mesh.visible = false;
  });
  if (upper) group.add(upper);
  for (const { owner, outline: part } of upper || attic ? [] : partOutlines(object, floor)) {
    const above = eavesOf(owner) - base - high;
    if (above > 0.01) group.add(slab(part, base + high, above, SHADOW_ONLY));
  }

  group.userData = {
    outline, base, high, labels, lamps,
    shafts: floor === 0 && !shell ? below.map(({ boxes }) => [0, 1, 2, 3].map((side) => (side < 2 ? Math.min : Math.max)(...boxes.map((box) => box[side])))) : [],
    level: (y) => { plane.constant = y + base + CUT; },
    turn: (viewer, tall = false) => { for (const { normal, show } of turned) show(!viewer || (!tall && (!normal || dot(normal, viewer) > 0.08))); },
    dispose: () => {
      upper?.userData.dispose();
      group.traverse((child) => child.geometry?.dispose());
      for (const material of made) material.dispose();
    },
  };
  return group;
}
