/**
 * Three.js meshes for the objects of the property scene, built from their few parameters:
 * a building from its size, floors and roof, PV modules filling the roof sides bound to planes.
 * Every object is a Group in its own frame: origin at its centre on the ground, x along its
 * width, z along its depth (+z its front), y up; the scene turns and places the group.
 */
import * as THREE from "../../../vendor/three/three.module.js";

export const FLOOR = 2.8;
const OVERHANG = 0.35;
const RAD = Math.PI / 180;
const MODULE = { w: 1.13, h: 1.76, gap: 0.04, margin: 0.3 };

const COLORS = {
  wall: "#b48c64",
  garage: "#9a7a5c",
  roof: "#5f646c",
  frame: "#3b3f46",
  glass: "#28313f",
  door: "#4a3426",
  grass: { winter: "#5d6a55", spring: "#5f8a48", summer: "#5a8a3f", autumn: "#76784a" },
  path: "#8d8f93",
  plinth: "#2d333c",
  hedge: "#2f5a35",
  snow: "#eef2f6",
};

const materials = new Map();
/** One material per look, shared by all meshes using it. */
export function material(color, options = {}) {
  const key = `${color}|${JSON.stringify(options)}`;
  if (!materials.has(key)) {
    materials.set(key, new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0.02, flatShading: true, ...options }));
  }
  return materials.get(key);
}

function mesh(geometry, mat, { cast = true, receive = true } = {}) {
  const m = new THREE.Mesh(geometry, mat);
  m.castShadow = cast;
  m.receiveShadow = receive;
  return m;
}

function box(w, h, d, mat, x = 0, y = 0, z = 0, options) {
  const m = mesh(new THREE.BoxGeometry(w, h, d), mat, options);
  m.position.set(x, y + h / 2, z);
  return m;
}

/** A mesh from quads and triangles given as lists of corners. */
function polygons(faces, mat) {
  const positions = [];
  for (const face of faces) {
    for (let i = 1; i < face.length - 1; i++) positions.push(...face[0], ...face[i], ...face[i + 1]);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.computeVertexNormals();
  return mesh(geometry, mat);
}

let moduleTexture = null;
/** The cells of a module, for its colour and its glow alike. */
function moduleMap() {
  if (moduleTexture) return moduleTexture;
  const canvas = document.createElement("canvas");
  canvas.width = 64;
  canvas.height = 96;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#c8d4ea";
  ctx.fillRect(0, 0, 64, 96);
  ctx.fillStyle = "#1b2a4c";
  for (let col = 0; col < 4; col++) {
    for (let row = 0; row < 6; row++) ctx.fillRect(2 + col * 15.5, 2 + row * 15.6, 14, 14.2);
  }
  moduleTexture = new THREE.CanvasTexture(canvas);
  moduleTexture.colorSpace = THREE.SRGBColorSpace;
  return moduleTexture;
}

/**
 * PV modules on a roof side: corners p0 (eave left), p1 (eave right), p3 (top left) span it; inset
 * narrows the top on each side (hip roofs). Returns an InstancedMesh, or null if none fit.
 */
function modulesOn(p0, p1, p3, normal, inset = 0) {
  const u = new THREE.Vector3().subVectors(p1, p0);
  const v = new THREE.Vector3().subVectors(p3, p0);
  const width = u.length();
  const height = v.length();
  u.normalize();
  v.normalize();
  const rows = Math.floor((height - 2 * MODULE.margin + MODULE.gap) / (MODULE.h + MODULE.gap));
  const placed = [];
  for (let row = 0; row < rows; row++) {
    const top = MODULE.margin + (row + 1) * (MODULE.h + MODULE.gap);
    // Width left at the top of the row on a hip roof's side
    const free = width - 2 * MODULE.margin - 2 * inset * (top / height);
    const cols = Math.floor((free + MODULE.gap) / (MODULE.w + MODULE.gap));
    const used = cols * (MODULE.w + MODULE.gap) - MODULE.gap;
    for (let col = 0; col < cols; col++) {
      placed.push([(width - used) / 2 + col * (MODULE.w + MODULE.gap) + MODULE.w / 2, MODULE.margin + row * (MODULE.h + MODULE.gap) + MODULE.h / 2]);
    }
  }
  if (!placed.length) return null;
  const mat = new THREE.MeshStandardMaterial({
    map: moduleMap(), emissiveMap: moduleMap(), emissive: new THREE.Color("#5b8cff"), emissiveIntensity: 0,
    roughness: 0.35, metalness: 0.25,
  });
  const panels = new THREE.InstancedMesh(new THREE.BoxGeometry(MODULE.w, 0.04, MODULE.h), mat, placed.length);
  panels.castShadow = true;
  panels.receiveShadow = true;
  const basis = new THREE.Matrix4().makeBasis(u, normal, v);
  const matrix = new THREE.Matrix4();
  placed.forEach(([x, y], index) => {
    const at = p0.clone().addScaledVector(u, x).addScaledVector(v, y).addScaledVector(normal, 0.06);
    matrix.copy(basis).setPosition(at);
    panels.setMatrixAt(index, matrix);
  });
  panels.userData.modules = placed.length;
  return panels;
}

const normalOf = (a, b, c) => new THREE.Vector3().subVectors(b, a).cross(new THREE.Vector3().subVectors(c, a)).normalize();

/**
 * A roof over walls of height h: returns the group and its sides {a, b, c, d} as
 * {p0, p1, p3, normal, inset} for PV. Gable and hip ridges run along x; shed rises to the back.
 */
function roof(kind, w, d, h, props, roofMat, wallMat) {
  const group = new THREE.Group();
  const W = w / 2 + OVERHANG;
  const D = d / 2 + OVERHANG;
  const sides = {};
  const v = (x, y, z) => new THREE.Vector3(x, y, z);
  const eave = h - OVERHANG * 0.2;
  if (kind === "gable") {
    const ta = Math.tan((props.pitch_a ?? 35) * RAD);
    const tb = Math.tan((props.pitch_b ?? props.pitch_a ?? 35) * RAD);
    // Both slopes meet in one ridge: the flatter side runs further
    const runA = (2 * D * tb) / (ta + tb || 1);
    const ridgeZ = D - runA;
    const top = eave + runA * ta;
    const a = [v(-W, eave, D), v(W, eave, D), v(W, top, ridgeZ), v(-W, top, ridgeZ)];
    const b = [v(W, eave, -D), v(-W, eave, -D), v(-W, top, ridgeZ), v(W, top, ridgeZ)];
    group.add(polygons([a, b], roofMat));
    // Gable walls up to the roof
    const wallTop = (z) => eave + (z >= ridgeZ ? (D - z) * ta : (z + D) * tb);
    for (const x of [-w / 2, w / 2]) {
      group.add(polygons([[v(x, h, d / 2), v(x, wallTop(d / 2), d / 2), v(x, top - OVERHANG * 0.05, ridgeZ), v(x, wallTop(-d / 2), -d / 2), v(x, h, -d / 2)]], wallMat));
    }
    sides.a = { p0: a[0], p1: a[1], p3: a[3], normal: normalOf(a[0], a[1], a[3]) };
    sides.b = { p0: b[0], p1: b[1], p3: b[3], normal: normalOf(b[0], b[1], b[3]) };
  } else if (kind === "hip") {
    const tp = Math.tan((props.pitch_a ?? 30) * RAD);
    const half = Math.min(W, D);
    const top = eave + half * tp;
    const rx = Math.max(W - half, 0);
    const rz = Math.max(D - half, 0);
    const [e1, e2, e3, e4] = [v(-W, eave, D), v(W, eave, D), v(W, eave, -D), v(-W, eave, -D)];
    const front = W >= D ? [e1, e2, v(rx, top, 0), v(-rx, top, 0)] : [e1, e2, v(0, top, rz)];
    const back = W >= D ? [e3, e4, v(-rx, top, 0), v(rx, top, 0)] : [e3, e4, v(0, top, -rz)];
    const left = W >= D ? [e4, e1, v(-rx, top, 0)] : [e4, e1, v(0, top, rz), v(0, top, -rz)];
    const right = W >= D ? [e2, e3, v(rx, top, 0)] : [e2, e3, v(0, top, -rz), v(0, top, rz)];
    group.add(polygons([front, back, left, right], roofMat));
    if (W >= D) {
      sides.a = { p0: e1, p1: e2, p3: v(-W, top, 0), normal: normalOf(e1, e2, front[3]), inset: half };
      sides.b = { p0: e3, p1: e4, p3: v(W, top, 0), normal: normalOf(e3, e4, back[3]), inset: half };
    }
  } else if (kind === "shed") {
    const tp = Math.tan((props.pitch_a ?? 20) * RAD);
    const top = eave + 2 * D * tp;
    const a = [v(-W, eave, D), v(W, eave, D), v(W, top, -D), v(-W, top, -D)];
    group.add(polygons([a], roofMat));
    const wallAt = (z) => eave + (D - z) * tp;
    for (const x of [-w / 2, w / 2]) {
      group.add(polygons([[v(x, h, d / 2), v(x, wallAt(d / 2), d / 2), v(x, wallAt(-d / 2), -d / 2), v(x, h, -d / 2)]], wallMat));
    }
    group.add(polygons([[v(w / 2, h, -d / 2), v(-w / 2, h, -d / 2), v(-w / 2, wallAt(-d / 2), -d / 2), v(w / 2, wallAt(-d / 2), -d / 2)]], wallMat));
    sides.a = { p0: a[0], p1: a[1], p3: a[3], normal: normalOf(a[0], a[1], a[3]) };
  } else {
    group.add(box(w + 0.3, 0.25, d + 0.3, roofMat, 0, h));
    for (const [x, z, bw, bd] of [[0, d / 2 + 0.1, w + 0.3, 0.1], [0, -d / 2 - 0.1, w + 0.3, 0.1], [w / 2 + 0.1, 0, 0.1, d + 0.3], [-w / 2 - 0.1, 0, 0.1, d + 0.3]]) {
      group.add(box(bw, 0.35, bd, roofMat, x, h + 0.25, z));
    }
    const y = h + 0.3;
    sides.a = { p0: v(-w / 2, y, d / 2), p1: v(w / 2, y, d / 2), p3: v(-w / 2, y, -d / 2), normal: v(0, 1, 0) };
  }
  return { group, sides };
}

/** Windows (glowing at night) along a wall from x0 to x1 at depth z facing outwards, per floor. */
function windows(group, length, floors, place, glassMat, skip = null) {
  const count = Math.max(1, Math.floor(length / 2.6));
  for (let floor = 0; floor < floors; floor++) {
    for (let i = 0; i < count; i++) {
      const along = -length / 2 + (length / count) * (i + 0.5);
      if (skip !== null && floor === 0 && Math.abs(along - skip) < 1.2) continue;
      const pane = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.3, 0.08), glassMat);
      place(pane, along, floor * FLOOR + 1.0 + 0.65);
      pane.userData.window = true;
      group.add(pane);
    }
  }
}

/** Faces of the walls: front (+z), back, left, right, with how to put a pane on them. */
function facades(group, w, d, floors, glassMat, door = true) {
  const front = (pane, along, y) => pane.position.set(along, y, d / 2 + 0.02);
  const back = (pane, along, y) => pane.position.set(along, y, -d / 2 - 0.02);
  const left = (pane, along, y) => { pane.position.set(-w / 2 - 0.02, y, along); pane.rotation.y = Math.PI / 2; };
  const right = (pane, along, y) => { pane.position.set(w / 2 + 0.02, y, along); pane.rotation.y = Math.PI / 2; };
  windows(group, w, floors, front, glassMat, door ? 0 : null);
  windows(group, w, floors, back, glassMat);
  windows(group, d, floors, left, glassMat);
  windows(group, d, floors, right, glassMat);
  if (door) group.add(box(1.1, 2.15, 0.1, material(COLORS.door), 0, 0, d / 2 + 0.03));
}

/** Everything a scene object needs to show its state: meshes to light up, the label's anchor. */
function result(group, anchorY, extra = {}) {
  group.userData.anchor = new THREE.Vector3(0, anchorY, 0);
  Object.assign(group.userData, extra);
  return group;
}

function building(object, look) {
  const group = new THREE.Group();
  const { width: w, depth: d, props } = object;
  const floors = Math.max(1, Math.round(props.floors ?? 2));
  const h = floors * FLOOR + 0.3;
  const wallMat = material(props.wall ?? COLORS.wall);
  group.add(box(w, h, d, wallMat));
  facades(group, w, d, floors, look.glass);
  const { group: top, sides } = roof(props.roof ?? "gable", w, d, h, props, look.snow ? material(COLORS.snow) : material(props.roofColor ?? COLORS.roof, { side: THREE.DoubleSide }), wallMat);
  group.add(top);
  if (props.chimney !== false && (props.roof ?? "gable") !== "flat") {
    group.add(box(0.6, 1.6, 0.6, material("#6d5d50"), w * 0.22, h + 0.8, -d * 0.1));
  }
  const panels = pvOn(group, sides, object.bind?.planes ?? {});
  return result(group, h + 2.5, { panels });
}

/** Modules on the bound roof sides: {side: InstancedMesh} with the plane key on each. */
function pvOn(group, sides, planes) {
  const panels = {};
  for (const [side, key] of Object.entries(planes)) {
    if (!key || !sides[side]) continue;
    const { p0, p1, p3, normal, inset = 0 } = sides[side];
    const modules = modulesOn(p0, p1, p3, normal, inset);
    if (!modules) continue;
    modules.userData.plane = key;
    group.add(modules);
    panels[side] = modules;
  }
  return panels;
}

function garage(object, look) {
  const group = new THREE.Group();
  const { width: w, depth: d, props } = object;
  const h = FLOOR + 0.1;
  const wallMat = material(props.wall ?? COLORS.garage);
  group.add(box(w, h, d, wallMat));
  const doors = Math.max(1, Math.min(3, Math.round(props.doors ?? 1)));
  const doorWidth = Math.min(2.6, (w - 0.6 * (doors + 1)) / doors);
  const doorMeshes = [];
  for (let i = 0; i < doors; i++) {
    const x = -w / 2 + (w / doors) * (i + 0.5);
    // The dark inside behind the door
    group.add(box(doorWidth, 2.2, 0.05, material("#14171c"), x, 0, d / 2 + 0.005, { cast: false }));
    const door = box(doorWidth, 2.2, 0.08, material("#3d434b"), x, 0, d / 2 + 0.04);
    door.userData.closedY = door.position.y;
    doorMeshes.push(door);
    group.add(door);
  }
  windows(group, d, 1, (pane, along, y) => { pane.position.set(w / 2 + 0.02, y, along); pane.rotation.y = Math.PI / 2; }, look.glass);
  const { group: top, sides } = roof(props.roof ?? "flat", w, d, h, props, look.snow ? material(COLORS.snow) : material(props.roofColor ?? COLORS.roof, { side: THREE.DoubleSide }), wallMat);
  group.add(top);
  const panels = pvOn(group, sides, object.bind?.planes ?? {});
  return result(group, h + 2, { panels, doors: doorMeshes });
}

function carport(object, look) {
  const group = new THREE.Group();
  const { width: w, depth: d, props } = object;
  const h = props.height ?? 2.6;
  const wood = material(props.wall ?? "#6b5440");
  for (const x of [-w / 2 + 0.15, w / 2 - 0.15]) {
    for (const z of [-d / 2 + 0.15, d / 2 - 0.15]) group.add(box(0.14, h, 0.14, wood, x, 0, z));
  }
  const tp = Math.tan((props.pitch_a ?? 5) * RAD);
  const W = w / 2 + 0.2;
  const D = d / 2 + 0.2;
  const v = (x, y, z) => new THREE.Vector3(x, y, z);
  const a = [v(-W, h, D), v(W, h, D), v(W, h + 2 * D * tp, -D), v(-W, h + 2 * D * tp, -D)];
  group.add(polygons([a], look.snow ? material(COLORS.snow) : material(props.roofColor ?? "#55595f", { side: THREE.DoubleSide })));
  // The roof's edge
  group.add(box(w + 0.4, 0.18, 0.12, wood, 0, h - 0.18, D - 0.05));
  const sides = { a: { p0: a[0], p1: a[1], p3: a[3], normal: normalOf(a[0], a[1], a[3]) } };
  const panels = pvOn(group, sides, object.bind?.planes ?? {});
  return result(group, h + 2, { panels });
}

/** A small car under or in front of a wallbox, shown while plugged in. */
function car(color) {
  const group = new THREE.Group();
  const paint = material(color, { roughness: 0.4, metalness: 0.3 });
  group.add(box(1.75, 0.62, 4.1, paint, 0, 0.32, 0));
  group.add(box(1.5, 0.52, 2.2, paint, 0, 0.94, -0.25));
  group.add(box(1.46, 0.42, 2.0, material("#202832", { roughness: 0.2 }), 0, 0.99, -0.25, { cast: false }));
  const wheel = new THREE.CylinderGeometry(0.33, 0.33, 0.24, 14);
  for (const x of [-0.82, 0.82]) {
    for (const z of [-1.3, 1.35]) {
      const tyre = mesh(wheel, material("#15171a"));
      tyre.rotation.z = Math.PI / 2;
      tyre.position.set(x, 0.33, z);
      group.add(tyre);
    }
  }
  return group;
}

function wallbox(object) {
  const group = new THREE.Group();
  group.add(box(0.12, 1.1, 0.12, material("#50555c"), 0, 0, 0));
  group.add(box(0.42, 0.58, 0.2, material("#e8eaee"), 0, 1.0, 0.08));
  const led = mesh(new THREE.SphereGeometry(0.06, 10, 8), new THREE.MeshStandardMaterial({ color: "#9aa0a8", emissive: new THREE.Color("#000000") }), { cast: false });
  led.position.set(0, 1.42, 0.19);
  group.add(led);
  const vehicle = car(object.props.carColor ?? "#8a96a8");
  // Parked in front of the box, nose towards it
  vehicle.position.set(0, 0, 2.6);
  vehicle.visible = false;
  group.add(vehicle);
  return result(group, 2.2, { led, vehicle });
}

function battery(object) {
  const group = new THREE.Group();
  group.add(box(object.width, 1.6, object.depth, material("#d9dde3", { roughness: 0.5 })));
  const segments = [];
  for (let i = 0; i < 10; i++) {
    const segment = box(object.width * 0.5, 0.09, 0.02, new THREE.MeshStandardMaterial({ color: "#1d2a24", emissive: new THREE.Color("#2fe08c"), emissiveIntensity: 0 }), 0, 0.25 + i * 0.12, object.depth / 2 + 0.01, { cast: false });
    segments.push(segment);
    group.add(segment);
  }
  return result(group, 2.4, { segments });
}

function grid(object) {
  const group = new THREE.Group();
  group.add(box(object.width, 1.3, object.depth, material("#9aa1aa")));
  group.add(box(object.width * 0.6, 0.3, 0.02, material("#1c2128"), 0, 0.85, object.depth / 2 + 0.01, { cast: false }));
  return result(group, 2.2);
}

const FOLIAGE = { spring: ["#f2c6d8", "#9cc77a"], summer: ["#4f8f3c", "#3f7a33"], autumn: ["#d9822b", "#b8551f"], winter: null };

function tree(object, look) {
  const group = new THREE.Group();
  const size = Math.max(object.width, object.depth) / 3;
  const bark = material("#5a4332");
  if (object.props.type === "conifer") {
    group.add(box(0.25 * size, 0.8 * size, 0.25 * size, bark));
    const green = material(look.snow ? "#d8e2e6" : "#2f5d3a");
    [[1.6, 1.3], [1.25, 1.1], [0.85, 0.95]].forEach(([radius, height], i) => {
      const cone = mesh(new THREE.ConeGeometry(radius * size, height * 1.6 * size, 7), green);
      cone.position.y = (0.8 + 0.9 * i + height * 0.8) * size;
      group.add(cone);
    });
    return result(group, 4.8 * size);
  }
  group.add(box(0.28 * size, 2.2 * size, 0.28 * size, bark));
  const colors = FOLIAGE[look.season];
  if (!colors) {
    // Bare in winter: a few branches
    for (const [rx, rz, len] of [[0.6, 0, 1.4], [-0.5, 0.4, 1.2], [0, -0.7, 1.3], [0.3, 0.6, 1.0]]) {
      const branch = mesh(new THREE.CylinderGeometry(0.04 * size, 0.08 * size, len * size, 5), bark);
      branch.position.set(rx * 0.5 * size, (2.0 + len * 0.4) * size, rz * 0.5 * size);
      branch.rotation.set(rz * 0.6, 0, -rx * 0.6);
      group.add(branch);
    }
    return result(group, 3.6 * size);
  }
  colors.forEach((color, i) => {
    const crown = mesh(new THREE.IcosahedronGeometry((1.3 - i * 0.35) * size, 0), material(color));
    crown.position.set(i * 0.5 * size, (2.9 + i * 0.6) * size, -i * 0.3 * size);
    group.add(crown);
  });
  return result(group, 4.6 * size);
}

function path(object, look) {
  const group = new THREE.Group();
  group.add(box(object.width, 0.04, object.depth, material(look.snow ? "#d7dde3" : COLORS.path), 0, 0, 0, { cast: false }));
  return result(group, 0.5);
}

const FIGURES = { tank: "#cfd5dc", box: "#7b8794" };

function consumer(object) {
  const group = new THREE.Group();
  if (object.props.figure === "tank") {
    const tank = mesh(new THREE.CylinderGeometry(0.35, 0.35, 1.6, 14), material(FIGURES.tank, { roughness: 0.5 }));
    tank.position.y = 0.8;
    group.add(tank);
  } else {
    group.add(box(object.width * 0.8, 0.7, object.depth * 0.8, material(FIGURES.box)));
  }
  return result(group, 2);
}

const BUILDERS = { building, garage, carport, wallbox, battery, grid, tree, path, consumer };

/** The group of an object, placed and turned in the scene. */
export function buildObject(object, look) {
  const group = (BUILDERS[object.kind] ?? consumer)(object, look);
  group.position.set(object.x, 0, object.z);
  group.rotation.y = -(object.rotation ?? 0) * RAD;
  group.userData.id = object.id;
  group.traverse((child) => { child.userData.objectId = object.id; });
  return group;
}

/** The plot: grass with a hedge on three sides, on a dark plinth. */
export function buildGround(site, look) {
  const group = new THREE.Group();
  const { width: w, depth: d } = site;
  group.add(box(w + 3, 0.5, d + 3, material(COLORS.plinth), 0, -0.85, 0, { cast: false }));
  group.add(box(w, 0.35, d, material(look.snow ? COLORS.snow : COLORS.grass[look.season]), 0, -0.35, 0, { cast: false }));
  const hedge = material(look.snow ? "#c9d4d6" : COLORS.hedge);
  group.add(box(w, 0.8, 0.5, hedge, 0, 0, -d / 2 + 0.25));
  group.add(box(0.5, 0.8, d, hedge, -w / 2 + 0.25, 0, 0));
  group.add(box(0.5, 0.8, d, hedge, w / 2 - 0.25, 0, 0));
  return group;
}
