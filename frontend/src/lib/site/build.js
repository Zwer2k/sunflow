/**
 * Three.js meshes for the objects of the property scene, built from their settings (the backend's
 * models in config/site.py): real sizes in metres, roofs by shape and pitch, PV arrays as blocks of
 * modules on roof slopes, flat roofs (also on racks), facades and fences.
 * Every object is a Group in its own frame: origin at its centre on the ground, x along its width,
 * z along its depth (+z its front), y up; the scene places and turns the group.
 */
import * as THREE from "../../../vendor/three/three.module.js";
import { autoFacades, autoOpenings, crossings, eavesOf, isLeaf, lightOutline, openingBars, openingBottom, openingOutline, storeys, wingOwner } from "./openings.js";
import { belongs } from "./parts.js";
import { facadePlace } from "./rooms.js";
import { WELL_COLORS, WELL_WALL, wellsOn } from "./wells.js";

export { storeys };

const RAD = Math.PI / 180;

const GRASS = { winter: "#5d6a55", spring: "#5f8a48", summer: "#5a8a3f", autumn: "#76784a" };
const SNOW = "#eef2f6";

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
  const geometry = new THREE.BoxGeometry(w, h, d);
  // Texture coordinates in metres, so bricks and tiles keep their size on every wall
  const uv = geometry.getAttribute("uv");
  const faces = [[d, h], [d, h], [w, d], [w, d], [w, h], [w, h]];
  for (let i = 0; i < uv.count; i++) {
    const [fu, fv] = faces[Math.floor(i / 4)];
    uv.setXY(i, uv.getX(i) * fu, uv.getY(i) * fv);
  }
  const m = mesh(geometry, mat, options);
  m.position.set(x, y + h / 2, z);
  return m;
}

/** A mesh from polygons given as lists of corners (fanned from the first), textured in metres along each face's first edge. */
function polygons(faces, mat) {
  const positions = [];
  const uvs = [];
  for (const face of faces) {
    const origin = face[0];
    const across = new THREE.Vector3().subVectors(face[1], origin).normalize();
    const up = new THREE.Vector3().crossVectors(normalOf(face[0], face[1], face[2]), across);
    const uvOf = (point) => {
      const local = new THREE.Vector3().subVectors(point, origin);
      return [local.dot(across), local.dot(up)];
    };
    for (let i = 1; i < face.length - 1; i++) {
      positions.push(...face[0], ...face[i], ...face[i + 1]);
      uvs.push(...uvOf(face[0]), ...uvOf(face[i]), ...uvOf(face[i + 1]));
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.computeVertexNormals();
  return mesh(geometry, mat);
}

// Pieces beside a hole lie over each other, and the roof reaches into a dormer, by so much: light would come through where they only meet (metres)
const LAP = 0.004;
const EDGE = 0.02;

/** Cuts rectangles [a0, a1, s0, s1] out of what a mesh of polygons has in a plane: p0 in it and its directions u and v, all in the frame the mesh's matrix leads to. */
function cutOut(mesh, { p0, u, v }, rects) {
  const back = mesh.matrixWorld.clone().invert();
  const origin = p0.clone().applyMatrix4(back);
  const [across, up] = [u, v].map((way) => way.clone().transformDirection(back));
  const off = new THREE.Vector3().crossVectors(across, up);
  const { position, uv } = mesh.geometry.attributes;
  /** What of an outline of [a, s, ...] is on one side of a line across an axis, and what on the other. */
  const halves = (ring, axis, at) => [1, -1].map((side) => ring.flatMap((p, index) => {
    const q = ring[(index + 1) % ring.length];
    const [from, to] = [side * (at - p[axis]), side * (at - q[axis])];
    return [...(from >= 0 ? [p] : []), ...(from * to < 0 ? [p.map((value, key) => value + ((q[key] - value) * from) / (from - to))] : [])];
  }));
  const [places, patterns] = [[], []];
  for (let first = 0; first < position.count; first += 3) {
    const corners = [0, 1, 2].map((index) => new THREE.Vector3().fromBufferAttribute(position, first + index));
    const local = corners.map((corner) => corner.clone().sub(origin));
    const flat = local.every((corner) => Math.abs(corner.dot(off)) < 0.005);
    if (!flat) {
      corners.forEach((corner, index) => {
        places.push(...corner);
        patterns.push(uv.getX(first + index), uv.getY(first + index));
      });
      continue;
    }
    let pieces = [local.map((corner, index) => [corner.dot(across), corner.dot(up), uv.getX(first + index), uv.getY(first + index)])];
    for (const [a0, a1, s0, s1] of rects) {
      pieces = pieces.flatMap((piece) => {
        const left = halves(piece, 0, a0)[0];
        const right = halves(piece, 0, a1)[1];
        const middle = halves(halves(piece, 0, a0 - LAP)[1], 0, a1 + LAP)[0];
        const [below, upper] = halves(middle, 1, s0);
        return [left, right, below, halves(upper, 1, s1)[1]].filter((ring) => ring.length > 2);
      });
    }
    for (const ring of pieces) {
      for (let index = 1; index < ring.length - 1; index++) {
        for (const [a, s, x, y] of [ring[0], ring[index], ring[index + 1]]) {
          places.push(...origin.clone().addScaledVector(across, a).addScaledVector(up, s));
          patterns.push(x, y);
        }
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(places, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(patterns, 2));
  geometry.computeVertexNormals();
  mesh.geometry.dispose();
  mesh.geometry = geometry;
}

/**
 * Grey patterns of roofings and walls, tinted by the chosen colour: [metres one picture covers, painter].
 * Lines are darker than the surface, so a brick wall keeps its colour with its joints.
 */
const PATTERNS = {
  tiles: [1.4, (ctx, n) => {
    for (let row = 0; row < 4; row++) {
      ctx.fillStyle = "#b8b8b8";
      ctx.fillRect(0, row * n / 4 + n / 4 - 5, n, 5);
      for (let col = 0; col < 5; col++) ctx.fillRect(((col + (row % 2) * 0.5) * n) / 5, row * n / 4, 2, n / 4);
    }
  }],
  slate: [1.2, (ctx, n) => {
    for (let row = 0; row < 6; row++) {
      ctx.fillStyle = "#c4c4c4";
      ctx.fillRect(0, (row * n) / 6, n, 2);
      for (let col = 0; col < 4; col++) ctx.fillRect(((col + (row % 2) * 0.5) * n) / 4, (row * n) / 6, 2, n / 6);
    }
  }],
  metal: [1.0, (ctx, n) => {
    ctx.fillStyle = "#a8a8a8";
    ctx.fillRect(0, 0, 3, n);
    ctx.fillRect(n / 2, 0, 3, n);
  }],
  bitumen: [2.0, (ctx, n) => speckle(ctx, n, 900, "#cfcfcf")],
  green: [2.0, (ctx, n) => speckle(ctx, n, 500, "#b0b0b0", 4)],
  gravel: [1.0, (ctx, n) => speckle(ctx, n, 1400, "#c0c0c0", 2)],
  brick: [0.9, (ctx, n) => {
    const rows = 12;
    ctx.fillStyle = "#d4d4d4";
    for (let row = 0; row < rows; row++) {
      ctx.fillRect(0, (row * n) / rows, n, 2);
      for (let col = 0; col < 4; col++) ctx.fillRect(((col + (row % 2) * 0.5) * n) / 4, (row * n) / rows, 2, n / rows);
    }
  }],
  wood: [1.0, (ctx, n) => {
    ctx.fillStyle = "#9e9e9e";
    for (let col = 0; col < 5; col++) ctx.fillRect((col * n) / 5, 0, 2, n);
  }],
  concrete: [2.5, (ctx, n) => {
    speckle(ctx, n, 400, "#e4e4e4");
    ctx.fillStyle = "#c8c8c8";
    ctx.fillRect(0, n / 2, n, 1);
    ctx.fillRect(n / 2, 0, 1, n);
  }],
};

function speckle(ctx, n, count, color, size = 2) {
  ctx.fillStyle = color;
  // A fixed sequence, so the pattern looks the same after every rebuild
  let seed = 7;
  const next = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < count; i++) ctx.fillRect(next() * n, next() * n, size, size);
}

Object.assign(PATTERNS, {
  paving: [0.8, (ctx, n) => {
    ctx.fillStyle = "#c9c9c9";
    for (let row = 0; row < 4; row++) {
      ctx.fillRect(0, (row * n) / 4, n, 2);
      for (let col = 0; col < 4; col++) ctx.fillRect(((col + (row % 2) * 0.5) * n) / 4, (row * n) / 4, 2, n / 4);
    }
  }],
  slabs: [1.2, (ctx, n) => {
    ctx.fillStyle = "#bdbdbd";
    ctx.fillRect(0, 0, n, 2);
    ctx.fillRect(0, n / 2, n, 2);
    ctx.fillRect(0, 0, 2, n);
    ctx.fillRect(n / 2, 0, 2, n);
  }],
  meadow: [1.5, (ctx, n) => speckle(ctx, n, 500, "#dcdcdc", 2)],
  // Painted in its own colours (used with a white material): soil with plants and a few flowers
  bed: [2.0, (ctx, n) => {
    ctx.fillStyle = "#4a3b2e";
    ctx.fillRect(0, 0, n, n);
    speckle(ctx, n, 260, "#3f7a3a", 6);
    speckle(ctx, n, 140, "#5c9a48", 4);
    speckle(ctx, n, 26, "#e7c84a", 3);
    speckle(ctx, n, 22, "#d76a8a", 3);
  }],
});

const textures = new Map();
function pattern(kind) {
  if (!textures.has(kind)) {
    const [metres, paint] = PATTERNS[kind];
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 128;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, 128, 128);
    paint(ctx, 128);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
    texture.repeat.set(1 / metres, 1 / metres);
    textures.set(kind, texture);
  }
  return textures.get(kind);
}

/** The roofing drawn: tiles and slate do not lie on a flat roof, which shows bitumen then. */
function roofing(roof, fallback) {
  const kind = roof.material ?? fallback;
  return roof.shape === "flat" && (kind === "tiles" || kind === "slate") ? "bitumen" : kind;
}

/** A material of a roofing or wall surface: its colour with the pattern of its kind (plain for plaster). */
export function surfaceMaterial(color, kind, options = {}) {
  if (!PATTERNS[kind]) return material(color, options);
  const key = `${color}|${kind}|${JSON.stringify(options)}`;
  if (!materials.has(key)) {
    materials.set(key, new THREE.MeshStandardMaterial({ color, map: pattern(kind), roughness: kind === "metal" ? 0.5 : 0.9, metalness: kind === "metal" ? 0.3 : 0.02, flatShading: true, ...options }));
  }
  return materials.get(key);
}

const v3 = (x, y, z) => new THREE.Vector3(x, y, z);
const normalOf = (a, b, c) => new THREE.Vector3().subVectors(b, a).cross(new THREE.Vector3().subVectors(c, a)).normalize();
/** A surface for PV: eave left p0, eave right p1, top left p3, its outward normal; inset narrows the top (hip ends). */
const surface = (p0, p1, p3, inset = 0, normal = normalOf(p0, p1, p3)) => ({ p0, p1, p3, normal, inset });

let cellTexture = null;
/** The cells of a module, for its colour and its glow alike. */
function cells() {
  if (cellTexture) return cellTexture;
  const canvas = document.createElement("canvas");
  canvas.width = 64;
  canvas.height = 96;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#c8d4ea";
  ctx.fillRect(0, 0, 64, 96);
  ctx.fillStyle = "#ffffff";
  for (let col = 0; col < 4; col++) {
    for (let row = 0; row < 6; row++) ctx.fillRect(2 + col * 15.5, 2 + row * 15.6, 14, 14.2);
  }
  cellTexture = new THREE.CanvasTexture(canvas);
  cellTexture.colorSpace = THREE.SRGBColorSpace;
  return cellTexture;
}

// How far modules may stick out past a roof's verge, in metres
const VERGE = 0.3;

/**
 * Places of the modules of an array on a surface of width W and height H (along the slope):
 * [x, y] of each module's centre in the surface's frame, counted row by row from the lower left.
 * mw, mh: the module's size across and up the surface. beyond: a roof slope, whose modules may stick out
 * where asked for (rows, columns, offsets), or where not even one fits: past the eave and the ridge up to
 * their middle, a little past the verges. room: how far the block can shift to either side.
 */
export function layout(array, W, H, mw, mh, inset = 0, blocked = [], beyond = false) {
  const gap = Math.max(array.gap ?? 0.02, 0);
  const margin = array.margin ?? 0.3;
  // Row to row: the module and its gap, or more when a row spacing leaves room between the rows
  const pitch = Math.max(mh + gap, array.row_spacing || 0);
  // Module to module along a row: the module and the gap in the row
  const step = mw + Math.max(array.column_gap ?? gap, 0);
  let start = Math.max(array.offset_up ?? margin, beyond ? -mh / 2 : 0);
  let rows = Math.min(Math.floor((H - start - margin - mh) / pitch) + 1, array.rows ?? Infinity);
  if (beyond && rows < (array.rows ?? 1)) {
    const asked = array.rows ?? 1;
    // Too deep for the slope: with no distance from the eave set, it sticks out alike at both ends
    if (array.offset_up == null) start = Math.max((H - (Math.min(asked, Math.floor(H / pitch) + 1) - 1) * pitch - mh) / 2, -mh / 2);
    rows = Math.min(asked, Math.floor((H - start - mh / 2) / pitch + 1e-6) + 1);
  }
  const places = [];
  for (let row = 0; row < rows; row++) {
    const top = start + row * pitch + mh + gap;
    // A hip roof's end narrows towards the ridge
    const free = W - 2 * margin - 2 * inset * (top / H);
    const fit = Math.max(0, Math.floor((free - mw) / step) + 1);
    // A hip's slanted edges take no module past them
    const most = beyond && !inset ? Math.max(Math.floor((W + 2 * VERGE - mw) / step + 1e-6) + 1, 1) : fit;
    const cols = Math.max(0, Math.min(array.columns ? most : Math.max(fit, Math.min(most, 1)), array.columns ?? Infinity));
    const used = cols > 0 ? (cols - 1) * step + mw : 0;
    // Shifted sideways as asked, but not beyond the surface, or only a little past the verges
    const room = Math.max((W - used) / 2 + (beyond && !inset ? VERGE : -margin) - inset * (top / H), 0);
    if (!inset) places.room = room;
    const left = (W - used) / 2 + Math.min(Math.max(array.offset ?? 0, -room), room);
    for (let col = 0; col < cols; col++) {
      if (array.count && places.length >= array.count) return places;
      const x = left + col * step + mw / 2;
      const y = start + row * pitch + mh / 2;
      // Dormers, roof windows and chimneys keep their place free
      if (blocked.some(([x0, x1, y0, y1]) => x + mw / 2 > x0 && x - mw / 2 < x1 && y + mh / 2 > y0 && y - mh / 2 < y1)) continue;
      places.push([x, y]);
    }
  }
  return places;
}

function panels(count, array, look) {
  const module = array.module ?? {};
  const landscape = module.orientation === "landscape";
  // Not smaller than a hand while a size is being typed
  const [long, short] = [Math.max(module.height ?? 1.722, MIN_STEP), Math.max(module.width ?? 1.134, MIN_STEP)];
  const mw = landscape ? long : short;
  const mh = landscape ? short : long;
  // Snow lies where Sunflow found it: on the arrays of those planes, or on all when it tells no planes
  const snowy = look.snow && (!look.snowPlanes || !array.plane || look.snowPlanes.has(array.plane));
  const mat = new THREE.MeshStandardMaterial({
    color: snowy ? SNOW : module.color ?? "#1b2a4c", map: snowy ? null : cells(), emissiveMap: cells(),
    emissive: new THREE.Color("#5b8cff"), emissiveIntensity: 0, roughness: 0.5, metalness: 0.2,
    // Planned modules are not there yet: one sees through them
    ...(array.planned ? { transparent: true, opacity: 0.5 } : {}),
  });
  const instanced = new THREE.InstancedMesh(new THREE.BoxGeometry(mw, 0.04, mh), mat, count);
  instanced.castShadow = true;
  instanced.receiveShadow = true;
  // Theirs, whatever the scene has them wear
  instanced.userData.material = mat;
  return { instanced, mw, mh };
}

/** An array's modules on a flush surface (roof slope, facade, fence side). */
function flushArray(target, array, look) {
  const u = new THREE.Vector3().subVectors(target.p1, target.p0);
  const v = new THREE.Vector3().subVectors(target.p3, target.p0);
  const W = u.length();
  const H = v.length();
  u.normalize();
  v.normalize();
  const probe = panels(1, array, look);
  const beyond = array.surface.startsWith("roof_") && array.surface !== "roof_top";
  const places = layout(array, W, H, probe.mw, probe.mh, target.inset, target.blocked, beyond);
  if (!places.length) return null;
  const { instanced } = panels(places.length, array, look);
  // Always right-handed: a mirrored basis would turn the modules inside out
  const basis = new THREE.Matrix4().makeBasis(u, target.normal, new THREE.Vector3().crossVectors(u, target.normal));
  const matrix = new THREE.Matrix4();
  places.forEach(([x, y], index) => {
    const at = target.p0.clone().addScaledVector(u, x).addScaledVector(v, y).addScaledVector(target.normal, 0.06);
    instanced.setMatrixAt(index, matrix.copy(basis).setPosition(at));
  });
  // Where the block lies on its surface, for dragging it there: the surface's frame, the block's middle and its lower edge over the eave
  const xs = places.map(([x]) => x);
  const ys = places.map(([, y]) => y);
  const [left, right, low, high] = [Math.min(...xs) - probe.mw / 2, Math.max(...xs) + probe.mw / 2, Math.min(...ys) - probe.mh / 2, Math.max(...ys) + probe.mh / 2];
  // How far it sticks out past the roof's edges, for the editor to tell
  if (beyond) instanced.userData.over = { ridge: high - H, eave: -low, ...(target.inset ? {} : { left: -left, right: right - W }) };
  const { room = Infinity } = places;
  // Rows counted automatically would drop off past the ridge
  const top = beyond && (array.rows || high - low < probe.mh * 1.5) ? H + probe.mh / 2 : H - (array.margin ?? 0.3);
  instanced.userData.block = {
    origin: target.p0.clone(), across: u, up: v, normal: target.normal.clone(),
    centre: [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2],
    offset: Math.min(Math.max(array.offset ?? 0, -room), room), room, bottom: low, lowest: beyond ? -Math.floor(probe.mh * 50) / 100 : 0,
    // How high its lower edge may go: its rows still fit below the surface's top (in whole centimetres, as it is kept)
    highest: Math.max(Math.floor((top - (high - low)) * 100) / 100, 0),
  };
  return instanced;
}

// How deep a canopy on a fence or a facade gets at most where only the number of modules is given, in rows
const CANOPY_ROWS = 4;
// How far below a roof's edge a canopy hanging from it is fixed (the roof's own thickness)
const EDGE_HOLD = 0.08;

/**
 * An array sticking out from a fence side or a facade like a canopy: tilted from level, sloping down away
 * from it or rising away from it. Fixed at offset_up above the side's lower edge, else at its top (under
 * the eave); one row deep unless rows or the number of modules ask for more. Returns the modules and their brackets.
 */
function canopyArray(target, array, look) {
  const tilt = array.tilt * RAD;
  const [sin, cos] = [Math.sin(tilt), Math.cos(tilt)];
  const out = target.normal;
  const side = new THREE.Vector3().subVectors(target.p1, target.p0);
  const top = target.p3.y - target.p0.y;
  // On a facade under a roof's eave, without a height of its own, it hangs from the roof's edge out on the overhang
  const edge = (array.offset_up ?? null) === null ? target.edge : null;
  // Hung from the roof's edge, it may reach as far sideways as that edge
  const W = side.length() + 2 * (edge?.past ?? 0);
  const at = edge ? edge.y - EDGE_HOLD - target.p0.y : Math.min(Math.max(array.offset_up ?? top, 0), top);
  const margin = array.margin ?? 0.3;
  const up = out.clone().multiplyScalar(array.rising ? cos : -cos).setY(sin);
  const normal = out.clone().multiplyScalar(array.rising ? -sin : sin).setY(cos);
  // Left to right as seen looking at the modules' face
  const across = new THREE.Vector3().crossVectors(up, normal);
  const { mw, mh } = panels(1, array, look);
  // Sloping down, the rows end above the ground
  const room = array.rising ? Infinity : at / sin;
  const places = layout({ ...array, offset_up: 0, rows: array.rows ?? (array.count ? CANOPY_ROWS : 1) }, W, room, mw, mh);
  if (!places.length) return null;
  const xs = places.map(([x]) => x);
  const reach = Math.max(...places.map(([, y]) => y)) + mh / 2;
  // The end at the fence, clear of it by the modules' stand on their brackets
  const fixed = target.p0.clone().addScaledVector(side, 0.5).addScaledVector(out, (edge?.out ?? 0) + (array.rising ? 0.06 * sin : 0));
  fixed.y += at;
  const origin = fixed.clone().addScaledVector(across, -W / 2).addScaledVector(up, array.rising ? 0 : -reach);
  const { instanced } = panels(places.length, array, look);
  const basis = new THREE.Matrix4().makeBasis(across, normal, new THREE.Vector3().crossVectors(across, normal));
  const matrix = new THREE.Matrix4();
  places.forEach(([x, y], index) => instanced.setMatrixAt(index, matrix.copy(basis)
    .setPosition(origin.clone().addScaledVector(across, x).addScaledVector(up, y).addScaledVector(normal, 0.06))));
  const middle = (Math.min(...xs) + Math.max(...xs)) / 2;
  const centre = origin.clone().addScaledVector(across, middle).addScaledVector(up, reach / 2);
  // Dragged along the fence and up and down on it
  instanced.userData.block = {
    origin: centre, across, up: new THREE.Vector3(0, 1, 0), normal: out.clone(), centre: [0, 0],
    offset: array.offset ?? 0, bottom: at, highest: top, lowest: array.rising ? 0 : Math.min(Math.ceil((reach + margin) * sin * 100) / 100, at),
  };
  const outwards = up.clone().multiplyScalar(array.rising ? 1 : -1);
  const [first, last] = [Math.min(...xs) - mw / 2 + 0.1, Math.max(...xs) + mw / 2 - 0.1];
  const count = Math.max(Math.round((last - first) / 2), 1) + 1;
  const brackets = [];
  for (let index = 0; index < count; index++) {
    const start = fixed.clone().addScaledVector(across, first + ((last - first) * index) / (count - 1) - W / 2);
    const hold = start.clone().addScaledVector(outwards, reach * 0.7);
    const foot = start.clone().setY(Math.max(Math.min(start.y, hold.y) - reach * 0.35 * cos, 0.05));
    brackets.push(bar(start, start.clone().addScaledVector(outwards, reach)), bar(foot, hold));
  }
  return { modules: instanced, brackets };
}

/** A thin metal bar from one point to another. */
function bar(from, to) {
  const along = new THREE.Vector3().subVectors(to, from);
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(0.04, along.length(), 0.04), material("#8a8f96", { roughness: 0.5, metalness: 0.4 }));
  mesh.position.copy(from).addScaledVector(along, 0.5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), along.normalize());
  mesh.castShadow = true;
  return mesh;
}

/** An array on racks: rows tilted towards facing, spaced so they shade each other little; on a slope the racks stand on it. */
// The least distance from one row of racks, or one module, to the next: values being typed (0, a negative gap)
// would otherwise ask for endless rows and stop the page
const MIN_PITCH = 0.3;
const MIN_STEP = 0.2;

/** How many modules lie one above the other on each rack, and how long the rack is up its tilt. */
function rackStack(array, mh) {
  const stack = Math.min(Math.max(Math.round(array.stack ?? 1), 1), 4);
  return { stack, rack: stack * mh + (stack - 1) * Math.max(array.gap ?? 0.02, 0) };
}

/** The modules of racks: each place a rack, its modules one above the other along its tilt, as many as count allows. */
function stackedPanels(bases, array, look, across, normal, mh) {
  const { stack } = rackStack(array, mh);
  const total = Math.min(bases.length * stack, array.count ?? Infinity);
  const { instanced } = panels(total, array, look);
  const along = new THREE.Vector3().crossVectors(across, normal).normalize();
  const basis = new THREE.Matrix4().makeBasis(across, normal, along);
  const matrix = new THREE.Matrix4();
  let index = 0;
  for (const base of bases) {
    for (let k = 0; k < stack && index < total; k++) {
      const at = base.clone().addScaledVector(along, (k - (stack - 1) / 2) * (mh + Math.max(array.gap ?? 0.02, 0)));
      instanced.setMatrixAt(index++, matrix.copy(basis).setPosition(at));
    }
  }
  return instanced;
}

/** Distance from one row of racks to the next: as set, else the module's footprint plus room for its shadow at a low sun. */
function rowPitch(array, depth, mh, tilt) {
  return Math.max(array.row_spacing || depth + 1.6 * mh * Math.sin(tilt) + (array.gap ?? 0.02), MIN_PITCH);
}

// How far the lowest edge of a module on racks stands above a roof slope
const RACK_CLEARANCE = 0.1;

/**
 * Racks on a roof, sloped or flat: rows turned by facing, standing on it. The first row stands right at
 * offset_up (or the margin) above the eave, the next ones row_spacing further up; an even number of
 * modules in a row stands either side of its middle. The modules face their own way.
 */
/**
 * Racks on a flat roof, laid out in their own frame: the first row stands offset_up (or the margin) in
 * from the roof's edge the modules face, the next ones row_spacing further back; columns stand either
 * side of the roof's middle, moved by offset. Each module is set only where it fits.
 */
function flatRackArray(target, array, look) {
  const p0 = target.p0;
  const ax = new THREE.Vector3().subVectors(target.p1, p0);
  const W = ax.length();
  ax.normalize();
  const ay = new THREE.Vector3().subVectors(target.p3, p0);
  const D = ay.length();
  ay.normalize();
  const tilt = (array.tilt ?? 0) * RAD;
  const { mw, mh } = panels(1, array, look);
  const gap = array.gap ?? 0.02;
  const { stack, rack } = rackStack(array, mh);
  const depth = rack * Math.cos(tilt);
  const pitch = rowPitch(array, depth, rack, tilt);
  const step = Math.max(mw + Math.max(array.column_gap ?? gap, 0), MIN_STEP);
  const margin = array.margin ?? 0.3;
  const facing = (array.facing ?? 0) * RAD;
  // Clockwise seen from above, as the object's rotation: 90 turns the modules from its front to its left
  const across = new THREE.Vector3(Math.cos(facing), 0, Math.sin(facing));
  const back = new THREE.Vector3(Math.sin(facing), 0, -Math.cos(facing));
  const EPS = 1e-6;
  const inside = (point) => {
    const d = point.clone().sub(p0);
    const [x, y] = [d.dot(ax), d.dot(ay)];
    return x >= margin - EPS && x <= W - margin + EPS && y >= margin - EPS && y <= D - margin + EPS
      && !(target.blocked ?? []).some(([x0, x1, y0, y1]) => x > x0 && x < x1 && y > y0 && y < y1);
  };
  // The roof in the racks' frame: along the rows (u) and towards their back (v)
  const corners = [p0, target.p1, target.p1.clone().add(target.p3).sub(p0), target.p3];
  const us = corners.map((corner) => corner.clone().sub(p0).dot(across));
  const vs = corners.map((corner) => corner.clone().sub(p0).dot(back));
  const middle = (Math.min(...us) + Math.max(...us)) / 2 + (array.offset ?? 0);
  const front = Math.min(...vs) + Math.max(array.offset_up ?? margin, 0);
  const at = (u, v) => p0.clone().addScaledVector(across, u).addScaledVector(back, v).setY(p0.y);
  const count = array.columns ?? Math.floor((Math.max(...us) - Math.min(...us)) / step) + 1;
  const edges = [-1, 1].flatMap((sx) => [-1, 1].map((sy) => [sx, sy]));
  const places = [];
  const racks = Math.ceil((array.count ?? Infinity) / stack);
  for (let row = 0; row < (array.rows ?? Infinity) && places.length < racks; row++) {
    const v = front + row * pitch + depth / 2;
    if (v - depth / 2 > Math.max(...vs)) break;
    for (let col = 0; col < count && places.length < racks; col++) {
      const base = at(middle + (col - (count - 1) / 2) * step, v);
      const ends = edges.map(([sx, sy]) => base.clone().addScaledVector(across, (sx * mw) / 2).addScaledVector(back, (sy * depth) / 2));
      if (ends.every(inside)) places.push(base);
    }
  }
  if (!places.length) return null;
  const up = new THREE.Vector3(0, 1, 0);
  const normal = up.clone().multiplyScalar(Math.cos(tilt)).addScaledVector(back, -Math.sin(tilt));
  return stackedPanels(places.map((base) => base.clone().addScaledVector(up, RACK_CLEARANCE + (rack / 2) * Math.sin(tilt))), array, look, across, normal, mh);
}

function rackArray(target, array, look) {
  if (Math.abs(target.normal.y) >= 0.999) return flatRackArray(target, array, look);
  const p0 = target.p0;
  const ax = new THREE.Vector3().subVectors(target.p1, p0);
  const W = ax.length();
  ax.normalize();
  const ay = new THREE.Vector3().subVectors(target.p3, p0);
  const D = ay.length();
  ay.normalize();
  const n = target.normal.clone().normalize();
  const tilt = (array.tilt ?? 0) * RAD;
  const { mw, mh } = panels(1, array, look);
  const gap = array.gap ?? 0.02;
  // A rack holds stack modules one above the other: it is that long up its tilt
  const { stack, rack } = rackStack(array, mh);
  const depth = rack * Math.cos(tilt);
  const pitch = rowPitch(array, depth, rack, tilt);
  const step = Math.max(mw + Math.max(array.column_gap ?? gap, 0), MIN_STEP);
  const margin = array.margin ?? 0.3;
  const low = Math.max(array.offset_up ?? margin, 0);
  const offset = array.offset ?? 0;
  const facing = (array.facing ?? 0) * RAD;
  // Clockwise seen from above, as the object's rotation: 90 turns the modules from its front to its left
  const across = new THREE.Vector3(Math.cos(facing), 0, Math.sin(facing));
  const back = new THREE.Vector3(Math.sin(facing), 0, -Math.cos(facing));
  // Straight up or down onto the slope
  const onSlope = (point) => point.setY(p0.y - (n.x * (point.x - p0.x) + n.z * (point.z - p0.z)) / n.y);
  const local = (point) => {
    const d = point.clone().sub(p0);
    return [d.dot(ax), d.dot(ay)];
  };
  // A module that just touches a limit is inside
  const EPS = 1e-6;
  // widthOnly: only within the width (to find the rows before they are moved up the slope to their place)
  const inside = (point, widthOnly = false) => {
    const [x, y] = local(point);
    if (widthOnly) return x >= margin - EPS && x <= W - margin + EPS;
    return x >= margin - EPS && x <= W - margin + EPS && y >= low - EPS && y <= D - margin + EPS
      && !(target.blocked ?? []).some(([x0, x1, y0, y1]) => x > x0 && x < x1 && y > y0 && y < y1);
  };
  const centre = onSlope(p0.clone().addScaledVector(ax, W / 2).addScaledVector(ay, D / 2));
  const reach = Math.hypot(W, D);
  const rowsAround = Math.ceil(reach / pitch) + 1;
  const colsAround = Math.ceil(reach / step) + 1;
  const edges = [-1, 1].flatMap((sx) => [-1, 1].map((sy) => [sx, sy]));
  /** The rows of modules that fit, lowest first, on a lattice moved along its rows and up the slope. */
  const lattice = (shift, rise, widthOnly = false) => {
    const origin = centre.clone().addScaledVector(ay, rise);
    const rows = new Map();
    for (let row = -rowsAround; row <= rowsAround; row++) {
      for (let col = -colsAround; col <= colsAround; col++) {
        const along = col * step + shift;
        const base = onSlope(origin.clone().addScaledVector(across, along + offset).addScaledVector(back, row * pitch));
        const corners = edges.map(([sx, sy]) => onSlope(base.clone().addScaledVector(across, (sx * mw) / 2).addScaledVector(back, (sy * depth) / 2)));
        if (!corners.every((corner) => inside(corner, widthOnly))) continue;
        const place = { base, along, corners, up: local(base)[1], low: Math.min(...corners.map((corner) => local(corner)[1])) };
        rows.set(row, [...(rows.get(row) ?? []), place]);
      }
    }
    return [...rows.values()].sort((a, b) => a[0].up - b[0].up);
  };
  // An even number of modules stands either side of the row's middle, an odd one has a module on it
  const half = step / 2;
  const widest = (shift) => Math.max(0, ...lattice(shift, 0, true).map((row) => row.length));
  const shift = array.columns ? (array.columns % 2 ? 0 : half) : widest(half) > widest(0) ? half : 0;
  // The first row right at its place above the eave: the lattice moved so a row's lower edge lies there.
  // Found on the rows within the width alone, so a narrow strip above a high offset_up still holds its row
  const free = lattice(shift, 0, true).map((row) => Math.min(...row.map((place) => place.low)));
  const nearest = free.reduce((best, edge) => (Math.abs(edge - low) < Math.abs(best - low) ? edge : best), free[0] ?? low);
  const rows = free.length ? lattice(shift, low - nearest) : [];
  // From the lowest row up; in each row the modules nearest its middle
  const places = rows.slice(0, array.rows ?? Infinity)
    .flatMap((row) => [...row].sort((a, b) => Math.abs(a.along) - Math.abs(b.along) || a.along - b.along).slice(0, array.columns ?? Infinity)
      .sort((a, b) => a.along - b.along))
    .slice(0, Math.ceil((array.count ?? Infinity) / stack));
  if (!places.length) return null;
  const up = new THREE.Vector3(0, 1, 0);
  const normal = up.clone().multiplyScalar(Math.cos(tilt)).addScaledVector(back, -Math.sin(tilt));
  // Just high enough that the rack's lowest edge clears the slope: its edge towards the back lies higher by its tilt
  const [first] = places;
  const lift = RACK_CLEARANCE + Math.max(...first.corners.map((corner, index) => corner.y - first.base.y - (edges[index][1] * rack * Math.sin(tilt)) / 2));
  return stackedPanels(places.map(({ base }) => base.clone().addScaledVector(up, lift)), array, look, across, normal, mh);
}

/** The PV arrays of an object on its surfaces; each mesh knows its array and plane. */
function addArrays(group, object, surfaces, look) {
  const arrays = [];
  (object.pv ?? []).forEach((array, index) => {
    const target = surfaces[array.surface];
    if (!target) return;
    // Tilted on a fence or a facade the modules stick out like a canopy
    const sticksOut = (object.kind === "fence" || array.surface.startsWith("facade_")) && array.tilt > 0;
    const canopy = sticksOut ? canopyArray(target, array, look) : null;
    const modules = sticksOut ? canopy?.modules
      : array.surface.startsWith("roof_") && array.tilt > 0 ? rackArray(target, array, look) : flushArray(target, array, look);
    if (!modules) return;
    if (canopy) {
      for (const bracket of canopy.brackets) {
        bracket.userData.planned = Boolean(array.planned);
        belongs(bracket, { type: "array", wing: null, index });
      }
      group.add(...canopy.brackets);
    }
    belongs(modules, { type: "array", wing: null, index });
    modules.userData.array = index;
    modules.userData.plane = array.plane;
    modules.userData.modules = modules.count;
    modules.userData.wp = array.module?.power_wp ?? 425;
    modules.userData.planned = Boolean(array.planned);
    modules.userData.foreign = Boolean(array.foreign);
    group.add(modules);
    arrays.push(modules);
  });
  return arrays;
}

/**
 * Where a roof's eaves run along the facades: per facade how far its edge lies out from the wall (the
 * overhang) and how high. The facades under a gable end, and those of a flat roof, have none.
 */
function roofEdges(roof, d, h) {
  const shape = roof.shape ?? "gable";
  if (shape === "flat") return {};
  const o = roof.overhang ?? 0.35;
  const flattest = Math.min(roof.pitch_front ?? (shape === "shed" ? 20 : 35), shape === "gable" ? roof.pitch_back ?? Infinity : Infinity);
  const eave = h - o * Math.min(0.2, 0.9 * Math.tan(flattest * RAD));
  // A shed roof's back edge lies at its top; a ridge along the depth has its eaves left and right
  const back = shape === "shed" ? eave + (d + 2 * o) * Math.tan((roof.pitch_front ?? 20) * RAD) : eave;
  // The edge runs past the walls at both ends by the overhang too
  if (shape !== "shed" && (roof.ridge ?? "width") === "depth") return { facade_left: { out: o, y: eave, past: o }, facade_right: { out: o, y: eave, past: o } };
  return { facade_front: { out: o, y: eave, past: o }, facade_back: { out: o, y: back, past: o } };
}

/** Walls under a roof above the eaves: taken away like the body of the house where one looks into its attic. */
function gable(faces, mat) {
  const mesh = polygons(faces, mat);
  mesh.userData.gable = true;
  return mesh;
}

/** How high the back wall under a shed roof reaches: up to the roof's underside there. */
function shedBackWall(roof, d, h) {
  const o = roof.overhang ?? 0.35;
  const tp = Math.tan((roof.pitch_front ?? 20) * RAD);
  return h - o * Math.min(0.2, 0.9 * tp) + (d + o) * tp;
}

/**
 * A roof over walls of height h, for an outline w by d with the ridge along x: its group and its
 * slopes for PV as a (front, +z), b (back), c (left), d (right) or top.
 */
function roofOf(roof, w, d, h, roofMat, wallMat) {
  const group = new THREE.Group();
  const o = roof.overhang ?? 0.35;
  const W = w / 2 + o;
  const D = d / 2 + o;
  const slopes = {};
  const shape = roof.shape ?? "gable";
  // The roof's edge lies below the top of the walls by what the slope falls over the overhang, at most
  // a fifth of it: a flat slope must not dip under the walls' top
  const flattest = Math.min(roof.pitch_front ?? (shape === "shed" ? 20 : 35), shape === "gable" ? roof.pitch_back ?? Infinity : Infinity);
  const eave = h - o * Math.min(0.2, 0.9 * Math.tan(flattest * RAD));
  if (shape === "gable") {
    const ta = Math.tan((roof.pitch_front ?? 35) * RAD);
    const tb = Math.tan((roof.pitch_back ?? roof.pitch_front ?? 35) * RAD);
    // Both slopes meet in one ridge: the flatter side runs further
    const runA = (2 * D * tb) / (ta + tb || 1);
    const ridgeZ = D - runA;
    const top = eave + runA * ta;
    const a = [v3(-W, eave, D), v3(W, eave, D), v3(W, top, ridgeZ), v3(-W, top, ridgeZ)];
    const b = [v3(W, eave, -D), v3(-W, eave, -D), v3(-W, top, ridgeZ), v3(W, top, ridgeZ)];
    group.add(polygons([a, b], roofMat));
    const wallTop = (z) => eave + (z >= ridgeZ ? (D - z) * ta : (z + D) * tb);
    for (const x of [-w / 2, w / 2]) {
      const end = [v3(x, h, d / 2), v3(x, wallTop(d / 2), d / 2), v3(x, top - o * 0.05, ridgeZ), v3(x, wallTop(-d / 2), -d / 2), v3(x, h, -d / 2)];
      group.add(gable([x > 0 ? end.reverse() : end], wallMat));
    }
    slopes.a = surface(a[0], a[1], a[3]);
    slopes.b = surface(b[0], b[1], b[3]);
  } else if (shape === "hip") {
    const tp = Math.tan((roof.pitch_front ?? 30) * RAD);
    const half = Math.min(W, D);
    const top = eave + half * tp;
    const rx = Math.max(W - half, 0);
    const rz = Math.max(D - half, 0);
    const [e1, e2, e3, e4] = [v3(-W, eave, D), v3(W, eave, D), v3(W, eave, -D), v3(-W, eave, -D)];
    const r1 = W >= D ? v3(-rx, top, 0) : v3(0, top, rz);
    const r2 = W >= D ? v3(rx, top, 0) : v3(0, top, -rz);
    const front = W >= D ? [e1, e2, r2, r1] : [e1, e2, r1];
    const back = W >= D ? [e3, e4, r1, r2] : [e3, e4, r2];
    const left = W >= D ? [e4, e1, r1] : [e4, e1, r1, r2];
    const right = W >= D ? [e2, e3, r2] : [e2, e3, r2, r1];
    group.add(polygons([front, back, left, right], roofMat));
    // Every slope narrows towards the top by half the shorter side on each end
    slopes.a = surface(e1, e2, v3(-W, top, D - half), half);
    slopes.b = surface(e3, e4, v3(W, top, -D + half), half);
    slopes.c = surface(e4, e1, v3(-W + half, top, -D), half);
    slopes.d = surface(e2, e3, v3(W - half, top, D), half);
  } else if (shape === "shed") {
    const tp = Math.tan((roof.pitch_front ?? 20) * RAD);
    const top = eave + 2 * D * tp;
    const a = [v3(-W, eave, D), v3(W, eave, D), v3(W, top, -D), v3(-W, top, -D)];
    group.add(polygons([a], roofMat));
    const wallAt = (z) => eave + (D - z) * tp;
    for (const x of [-w / 2, w / 2]) {
      const end = [v3(x, h, d / 2), v3(x, wallAt(d / 2), d / 2), v3(x, wallAt(-d / 2), -d / 2), v3(x, h, -d / 2)];
      group.add(gable([x > 0 ? end.reverse() : end], wallMat));
    }
    group.add(gable([[v3(w / 2, h, -d / 2), v3(-w / 2, h, -d / 2), v3(-w / 2, wallAt(-d / 2), -d / 2), v3(w / 2, wallAt(-d / 2), -d / 2)]], wallMat));
    slopes.a = surface(a[0], a[1], a[3]);
  } else {
    group.add(box(w + 0.3, 0.25, d + 0.3, roofMat, 0, h));
    // The parapet (Attika) round the roof: its inner face where the low edge always stood, as thick and high as set
    const rise = roof.parapet ?? 0.3;
    const t = roof.parapet_thickness ?? 0.1;
    if (rise > 0) {
      const edge = (side) => side + 0.15 - t / 2;
      for (const [x, z, bw, bd] of [[0, edge(d / 2), w + 0.3, t], [0, -edge(d / 2), w + 0.3, t], [edge(w / 2), 0, t, d + 0.3], [-edge(w / 2), 0, t, d + 0.3]]) {
        group.add(box(bw, rise + 0.05, bd, wallMat ?? roofMat, x, h + 0.25, z));
      }
    }
    const y = h + 0.3;
    // A thick parapet takes room from the modules
    const inside = rise > 0 ? Math.max(0, t - 0.15) : 0;
    const [x0, z0] = [w / 2 - inside, d / 2 - inside];
    slopes.top = surface(v3(-x0, y, z0), v3(x0, y, z0), v3(-x0, y, -z0), 0, v3(0, 1, 0));
  }
  return { group, slopes };
}

/** The roof of a building or garage, its ridge along the width or the depth, and its slopes by surface name. */
function roofFor(roof, w, d, h, roofMat, wallMat) {
  if ((roof.ridge ?? "width") === "width" || roof.shape === "flat" || roof.shape === "shed") {
    const { group, slopes } = roofOf(roof, w, d, h, roofMat, wallMat);
    return { group, surfaces: { roof_front: slopes.a, roof_back: slopes.b, roof_left: slopes.c, roof_right: slopes.d, roof_top: slopes.top } };
  }
  // Ridge along the depth: the roof built along x and turned a quarter back; its front slope (pitch_front) faces left
  const { group, slopes } = roofOf(roof, d, w, h, roofMat, wallMat);
  group.rotation.y = -Math.PI / 2;
  group.updateMatrix();
  const turn = (s) => s && surface(s.p0.clone().applyMatrix4(group.matrix), s.p1.clone().applyMatrix4(group.matrix), s.p3.clone().applyMatrix4(group.matrix), s.inset);
  return { group, surfaces: { roof_left: turn(slopes.a), roof_right: turn(slopes.b), roof_back: turn(slopes.c), roof_front: turn(slopes.d) } };
}

/** The four facades of walls w by d from y0 to y1, as surfaces for PV (seen from outside, left to right); back: the back wall's top where it is higher (under a shed roof). */
function facades(w, d, y0, y1, back = y1) {
  const off = 0.02;
  return {
    facade_front: surface(v3(-w / 2, y0, d / 2 + off), v3(w / 2, y0, d / 2 + off), v3(-w / 2, y1, d / 2 + off), 0, v3(0, 0, 1)),
    facade_back: surface(v3(w / 2, y0, -d / 2 - off), v3(-w / 2, y0, -d / 2 - off), v3(w / 2, back, -d / 2 - off), 0, v3(0, 0, -1)),
    facade_left: surface(v3(-w / 2 - off, y0, -d / 2), v3(-w / 2 - off, y0, d / 2), v3(-w / 2 - off, y1, -d / 2), 0, v3(-1, 0, 0)),
    facade_right: surface(v3(w / 2 + off, y0, d / 2), v3(w / 2 + off, y0, -d / 2), v3(w / 2 + off, y1, d / 2), 0, v3(1, 0, 0)),
  };
}

// A facade's frame: outward, to the right seen from outside, and half the depth it stands off the centre
const FACADES = {
  front: { out: v3(0, 0, 1), along: v3(1, 0, 0), half: (w, d) => d / 2 },
  back: { out: v3(0, 0, -1), along: v3(-1, 0, 0), half: (w, d) => d / 2 },
  left: { out: v3(-1, 0, 0), along: v3(0, 0, 1), half: (w) => w / 2 },
  right: { out: v3(1, 0, 0), along: v3(0, 0, -1), half: (w) => w / 2 },
};
// How far the frame shows round a window, how wide the bars between its panes are, and what doors are made of
const FRAME = 0.06;
// How deep the glass sits in the wall where nothing is set, and in a roof (metres)
const REVEAL = 0.15;
const ROOF_REVEAL = 0.1;
const BAR = 0.05;
const LEAF = { door: "#4a3426", garage_door: "#3d434b" };

/** An outline moved outwards by a distance, its corners kept sharp. */
function widened(outline, by) {
  const unit = ([ax, ay], [bx, by_]) => {
    const long = Math.hypot(bx - ax, by_ - ay) || 1;
    return [(bx - ax) / long, (by_ - ay) / long];
  };
  const area = outline.reduce((sum, [x, y], index) => {
    const [nx, ny] = outline[(index + 1) % outline.length];
    return sum + x * ny - nx * y;
  }, 0);
  const turn = area >= 0 ? 1 : -1;
  return outline.map((corner, index) => {
    const before = unit(outline[(index + outline.length - 1) % outline.length], corner);
    const after = unit(corner, outline[(index + 1) % outline.length]);
    const [nx, ny] = [turn * (before[1] + after[1]), -turn * (before[0] + after[0])];
    const long = nx * nx + ny * ny;
    // A very sharp corner would shoot far out
    const reach = long > 0.01 ? Math.min((2 * by) / long, (3 * by) / Math.sqrt(long)) : 0;
    return [corner[0] + nx * reach, corner[1] + ny * reach];
  });
}

/** A flat piece with an outline, standing out by a depth, perhaps with a hole. */
function slab(outline, depth, hole = null) {
  const corners = (ring) => ring.map(([x, y]) => new THREE.Vector2(x, y));
  const shape = new THREE.Shape(corners(outline));
  if (hole) shape.holes = [new THREE.Path(corners(hole))];
  return new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false });
}

/** Windows and doors on the facades: each pane or leaf a mesh of its own (panes glow one by one), all frames and bars in one. */
function openings(group, owner, list, look, framed = true) {
  const frames = [];
  const parts = [];
  for (const [index, opening] of list.entries()) {
    const part = framed ? { type: "opening", wing: null, index }
      : { type: "opening", wing: null, side: opening.facade, near: [opening.offset, openingBottom(owner, opening)] };
    const facade = FACADES[opening.facade ?? "front"];
    const turn = Math.atan2(facade.out.x, facade.out.z);
    const at = facade.out.clone().multiplyScalar(facade.half(owner.width, owner.depth)).addScaledVector(facade.along, opening.offset ?? 0);
    const outline = openingOutline(opening);
    const lit = lightOutline(opening);
    const leaf = isLeaf(opening) ? mesh(slab(outline, 0.08, lit), material(LEAF[opening.type]), { cast: false }) : null;
    // In a door a little behind its face, but in front of the frame's
    const pane = lit ? mesh(slab(lit, leaf ? 0.07 : 0.08), look.glass, { cast: false }) : null;
    for (const piece of [leaf, pane].filter(Boolean)) {
      piece.position.set(at.x, openingBottom(owner, opening), at.z).addScaledVector(facade.out, -0.01);
      piece.rotation.y = turn;
      group.add(belongs(piece, part));
    }
    // For the light through it: which one it is, its outline and that of the hole in the wall in its own plane, from the opening's lower edge
    if (pane) pane.userData.pane = { key: `${framed ? "" : `${opening.facade}-`}${index}`, opening, outline: lit, hole: outline, reveal: opening.reveal ?? REVEAL };
    if (!framed) continue;
    const bars = openingBars(opening).map(([x0, y0, x1, y1]) => {
      const bar = new THREE.BoxGeometry(Math.max(x1 - x0, BAR), Math.max(y1 - y0, BAR), 0.03);
      return bar.translate((x0 + x1) / 2, (y0 + y1) / 2, 0.075);
    });
    const whole = leaf ?? pane;
    whole.updateMatrix();
    for (const piece of [slab(widened(outline, FRAME), FRAME), ...bars]) frames.push(piece.applyMatrix4(whole.matrix));
    parts.push({ part, end: frames.reduce((sum, { index: order, attributes }) => sum + (order ?? attributes.position).count, 0) });
  }
  if (!frames.length) return;
  const positions = frames.flatMap((part) => Array.from((part.index ? part.toNonIndexed() : part).getAttribute("position").array));
  for (const part of frames) part.dispose();
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.computeVertexNormals();
  const framing = mesh(geometry, material("#e8e6e1"), { cast: false });
  framing.userData.parts = parts;
  group.add(framing);
}

/**
 * Dormers, roof windows and chimneys on the roof's slopes. Each one also marks its place on the
 * slope (in the slope's frame) as blocked, so modules leave it free. Behind their glass roof and wall are open: seen from
 * the attic the sun falls in there.
 */
function roofParts(group, top, parts, surfaces, roofMat, wallMat, look) {
  const up = v3(0, 1, 0);
  const pane = (mesh, index, width, height, lying, lift) => {
    const outline = [[-width / 2, 0], [width / 2, 0], [width / 2, height], [-width / 2, height]];
    mesh.userData.pane = { key: `roof-${index}`, part: parts[index], outline, lying, lift, reveal: ROOF_REVEAL };
  };
  const holes = new Map();
  for (const [index, part] of parts.entries()) {
    const slope = surfaces[part.surface];
    if (!slope) continue;
    const before = group.children.length;
    const u = new THREE.Vector3().subVectors(slope.p1, slope.p0);
    const v = new THREE.Vector3().subVectors(slope.p3, slope.p0).normalize();
    const along = u.length() / 2 + (part.offset ?? 0);
    u.normalize();
    const width = part.width ?? 2.4;
    const height = part.height ?? 1.6;
    const s0 = part.offset_up ?? 1;
    const at = (a, s) => slope.p0.clone().addScaledVector(u, a).addScaledVector(v, s);
    // Horizontal direction into the roof and the slope's rise per metre of it
    const inward = v3(v.x, 0, v.z);
    const run = inward.length();
    const rise = run > 0.01 ? v.y / run : 0;
    if (run > 0.01) inward.normalize();
    const block = (s1, margin) => (slope.blocked ??= []).push([along - width / 2 - margin, along + width / 2 + margin, s0 - margin, s1 + margin]);
    const open = (s1, inset = 0) => holes.set(slope, [...(holes.get(slope) ?? []), [along - width / 2 + inset, along + width / 2 - inset, s0 + inset, s1 - inset]]);
    const type = part.type ?? "dormer";
    const ownWall = part.color ? material(part.color, { side: THREE.DoubleSide }) : wallMat;
    if (type === "skylight") {
      const glass = new THREE.Mesh(new THREE.BoxGeometry(width, 0.06, height), look.glass);
      pane(glass, index, width, height, true, 0.06);
      const frame = new THREE.Mesh(new THREE.BoxGeometry(width + 0.12, 0.05, height + 0.12), material("#3a3d42"));
      const basis = new THREE.Matrix4().makeBasis(u, slope.normal, new THREE.Vector3().crossVectors(u, slope.normal));
      for (const [m, lift] of [[frame, 0.03], [glass, 0.06]]) {
        m.applyMatrix4(basis);
        m.position.copy(at(along, s0 + height / 2)).addScaledVector(slope.normal, lift);
        group.add(m);
      }
      block(s0 + height, 0.15);
      open(s0 + height);
    } else if (type === "chimney") {
      const foot = at(along, s0 + width / 2);
      const sink = 0.4 + width * rise;
      group.add(box(width, height + sink, width, ownWall === wallMat ? material("#6d5d50") : ownWall, foot.x, foot.y - sink, foot.z));
      block(s0 + width, 0.3);
    } else if (rise > 0.05) {
      const pitch = Math.tan((part.pitch ?? 12) * RAD);
      const leftFoot = at(along - width / 2, s0);
      const rightFoot = at(along + width / 2, s0);
      const top = (point) => point.clone().addScaledVector(up, height);
      // Where a line rising from the dormer's top meets the main slope, measured horizontally; on a flat
      // roof that would be far beyond the ridge, so it ends where the slope does
      const reach = Math.max((slope.p3.distanceTo(slope.p0) - s0) * run - 0.2, 0.4);
      const meet = (extra, slopeOfLine) => Math.min((height + extra) / Math.max(rise - slopeOfLine, 0.05), reach);
      const onSlope = (point, t) => point.clone().addScaledVector(inward, t).addScaledVector(up, t * rise);
      const roof = part.roof ?? "shed";
      const dormerRoof = part.color ? material(part.color, { side: THREE.DoubleSide }) : roofMat;
      const glass = new THREE.Mesh(new THREE.BoxGeometry(width * 0.6, height * 0.55, 0.06), look.glass);
      pane(glass, index, width * 0.6, height * 0.55, false, 0.03);
      const walls = [];
      let depth;
      if (roof === "gable") {
        const ridgeRise = (width / 2) * pitch;
        const eave = meet(0, 0);
        const ridge = meet(ridgeRise, 0);
        const middle = leftFoot.clone().lerp(rightFoot, 0.5);
        const ridgeFront = top(middle).addScaledVector(up, ridgeRise);
        const ridgeBack = onSlope(middle, ridge);
        const backLeft = onSlope(leftFoot, eave);
        const backRight = onSlope(rightFoot, eave);
        open(s0 + eave * Math.hypot(1, rise), EDGE);
        walls.push([top(leftFoot), top(rightFoot), ridgeFront], [leftFoot, top(leftFoot), backLeft], [rightFoot, backRight, top(rightFoot)]);
        group.add(polygons([[top(leftFoot), ridgeFront, ridgeBack, backLeft], [ridgeFront, top(rightFoot), backRight, ridgeBack]], dormerRoof));
        depth = ridge;
      } else {
        const t = meet(0, roof === "flat" ? 0 : Math.min(pitch, rise * 0.8));
        const backLeft = onSlope(leftFoot, t);
        const backRight = onSlope(rightFoot, t);
        open(s0 + t * Math.hypot(1, rise), EDGE);
        walls.push([leftFoot, top(leftFoot), backLeft], [rightFoot, backRight, top(rightFoot)]);
        group.add(polygons([[top(leftFoot), top(rightFoot), backRight, backLeft]], dormerRoof));
        depth = t;
      }
      const shell = polygons([[leftFoot, rightFoot, top(rightFoot), top(leftFoot)], ...walls], ownWall);
      group.add(shell);
      if (part.window !== false) {
        cutOut(shell, { p0: leftFoot, u, v: up }, [[width * 0.2, width * 0.8, height * 0.225, height * 0.775]]);
        const centre = leftFoot.clone().lerp(rightFoot, 0.5).addScaledVector(up, height * 0.5).addScaledVector(inward, -0.03);
        glass.position.copy(centre);
        glass.lookAt(centre.clone().sub(inward));
        group.add(glass);
      }
      block(s0 + depth * Math.hypot(1, rise), 0.2);
    }
    for (const piece of group.children.slice(before)) belongs(piece, { type: "roof", wing: null, index });
  }
  if (!holes.size) return;
  top.updateMatrixWorld(true);
  // A flat roof is a block: what is in it has a shaft
  top.traverse((mesh) => {
    if (mesh.isMesh && !mesh.geometry.index) for (const [{ p0, p1, p3 }, rects] of holes) cutOut(mesh, { p0, u: new THREE.Vector3().subVectors(p1, p0).normalize(), v: new THREE.Vector3().subVectors(p3, p0).normalize() }, rects);
  });
}

/** What the scene needs of an object: its label's anchor and the meshes to light up. */
function result(group, anchorY, extra = {}) {
  group.userData.anchor = new THREE.Vector3(0, anchorY, 0);
  Object.assign(group.userData, extra);
  return group;
}

// A wing faces away from the side it is built onto
const WING_TURN = { front: 0, right: Math.PI / 2, back: Math.PI, left: -Math.PI / 2 };

/** How high a building reaches: its eaves (the walls' top) and its ridge (the roof's top, a flat roof's parapet). */
export function buildingHeights(object) {
  const eave = eavesOf(object);
  const roof = object.roof ?? {};
  const shape = roof.shape ?? "gable";
  const along = (roof.ridge ?? "width") === "width" || shape === "shed" ? object.depth : object.width;
  const across = (roof.ridge ?? "width") === "width" || shape === "shed" ? object.width : object.depth;
  const o = roof.overhang ?? 0.35;
  const tan = (pitch) => Math.tan((pitch * Math.PI) / 180);
  let rise = 0;
  if (shape === "gable") {
    const [ta, tb] = [tan(roof.pitch_front ?? 35), tan(roof.pitch_back ?? roof.pitch_front ?? 35)];
    rise = ((along + 2 * o) * ta * tb) / (ta + tb || 1);
  } else if (shape === "hip") rise = (Math.min(along, across) / 2 + o) * tan(roof.pitch_front ?? 30);
  else if (shape === "shed") rise = (along + 2 * o) * tan(roof.pitch_front ?? 20);
  else rise = 0.3 + (roof.parapet ?? 0.3);
  return { eave, ridge: eave + rise };
}

/** Faces [a, b, c, d] of places [x, y, z], each seen from the side its corners run round counterclockwise. */
function faces(quads, mat, options) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(quads.flatMap(([a, b, c, d]) => [a, b, c, a, c, d]).flat(), 3));
  // Patterns in metres, along the lower edge and up
  const apart = (p, q) => Math.hypot(...p.map((value, axis) => value - q[axis]));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(quads.flatMap(([a, b, , d]) => {
    const [long, tall] = [apart(a, b), apart(a, d)];
    return [0, 0, long, 0, long, tall, 0, 0, long, tall, 0, tall];
  }), 2));
  geometry.computeVertexNormals();
  return mesh(geometry, mat, options);
}

/** The outside of a well's walls at the ground; along the building and where stairs end nothing stands out. */
function wellRim({ top, exit, house }) {
  const along = new Set(house.flatMap((at) => [at, at + 1]));
  const outer = offsetOutline(top, WELL_WALL).map(([across, away], at) => (along.has(at) ? [across, 0] : [across, away]));
  if (exit === null) return outer;
  const [i, j] = [exit, (exit + 1) % top.length];
  const [dx, dz] = [top[j][0] - top[i][0], top[j][1] - top[i][1]];
  const long = Math.hypot(dx, dz) || 1;
  for (const at of [i, j]) {
    const back = ((outer[at][0] - top[at][0]) * dz - (outer[at][1] - top[at][1]) * dx) / long;
    outer[at] = [outer[at][0] - (back * dz) / long, outer[at][1] + (back * dx) / long];
  }
  return outer;
}

/** A light well or outside stairs in the frame of its facade (x along it, z out from it): seen from above and inside only, the ground hides the rest. */
function wellMesh(well, look) {
  const group = new THREE.Group();
  const { bottom, top, levels, foot, exit, steps, cover } = well;
  const outer = wellRim(well);
  const planted = well.walls === "planted" && !look.snow;
  const wall = planted ? areaMaterial("lawn", look) : well.walls === "stone" ? surfaceMaterial(well.color ?? WELL_COLORS.stone, WALLS.stone[1]) : material(well.color ?? WELL_COLORS.concrete);
  const next = (at) => (at + 1) % top.length;
  // Its edge along the building is the building's own wall
  const walls = top.map((_, at) => at).filter((at) => !well.house.includes(at) && at !== exit);
  const [low, high] = [([x, z]) => [x, foot, z], (at) => [top[at][0], levels[at], top[at][1]]];
  const rim = (at) => [outer[at][0], levels[at], outer[at][1]];
  const under = (at) => [outer[at][0], levels[at] - well.rim - 0.1, outer[at][1]];
  group.add(faces(walls.flatMap((at) => [
    [low(bottom[at]), low(bottom[next(at)]), high(next(at)), high(at)],
    [high(at), high(next(at)), rim(next(at)), rim(at)],
    [rim(at), rim(next(at)), under(next(at)), under(at)],
  ]), wall));
  group.add(sheet(bottom, () => foot, well.floor === "concrete" ? material("#8f8b83") : areaMaterial(well.floor, look), {}));
  const stairs = steps.flatMap(({ ring, top: height }, index) => {
    const before = index ? steps[index - 1].top : foot;
    const [a, b, c, d] = ring;
    const tread = [a, b, c, d].map(([x, z]) => [x, height, z]);
    const riser = [[d[0], before, d[1]], [a[0], before, a[1]], [a[0], height, a[1]], [d[0], height, d[1]]];
    // Seen from outside the ones to the left run the other way round than those to the right
    return well.stairs.to === "left" ? [tread, riser.toReversed()] : [tread.toReversed(), riser];
  });
  if (stairs.length) {
    // The last step is the ground itself
    const [p, q] = [top[exit], top[next(exit)]];
    group.add(faces([...stairs, [[q[0], steps.at(-1).top, q[1]], [p[0], steps.at(-1).top, p[1]], [p[0], levels[exit] - well.rim, p[1]], [q[0], levels[next(exit)] - well.rim, q[1]]]], material("#a5a199", { side: THREE.DoubleSide })));
  }
  // The basement's wall behind it, below what is drawn of the building
  const plate = foot < 0 ? faces(well.house.map((at) => [[bottom[at][0], foot, 0.002], [bottom[at + 1][0], foot, 0.002], [top[at + 1][0], 0, 0.002], [top[at][0], 0, 0.002]]), material("#6b6560")) : null;
  if (plate) group.add(plate);
  const height = Math.max(...levels);
  if (cover === "lid" || cover === "glass") {
    const look_ = cover === "lid" ? material("#6c7178") : material("#bcd7e6", { transparent: true, opacity: 0.45, depthWrite: false, side: THREE.DoubleSide });
    group.add(sheet(top, () => height + 0.01, look_, { cast: false }));
  } else if (cover === "grating") {
    const [from, to] = well.span;
    const bars = Array.from({ length: Math.max(Math.round((to - from) / 0.08), 2) - 1 }, (_, at, all = Math.max(Math.round((to - from) / 0.08), 2)) => from + ((to - from) * (at + 1)) / all)
      .flatMap((x) => crossings(top, 0, x).map(([a, b]) => [0.015, 0.03, b - a, x, height - 0.025, (a + b) / 2]));
    const deep = Math.max(...top.map(([, away]) => away));
    const ties = [0.05, 0.35, 0.65, 0.95].flatMap((share) => crossings(top, 1, deep * share).map(([a, b]) => [b - a, 0.02, 0.012, (a + b) / 2, height - 0.02, deep * share]));
    group.add(boxes([...bars, ...ties], material("#7b8188"), { cast: false }));
  }
  if (well.railing > 0.05) {
    const steel = material("#5b6168");
    const bar = (a, b, thick) => {
      const [from, to] = [v3(...a), v3(...b)];
      const part = box(thick, thick, from.distanceTo(to), steel, 0, 0, 0);
      part.position.copy(from).lerp(to, 0.5);
      part.lookAt(to);
      return part;
    };
    const post = (at, share) => [(top[at][0] + outer[at][0]) / 2, levels[at] + well.railing * share, (top[at][1] + outer[at][1]) / 2];
    for (const at of walls) for (const share of [0.5, 1]) group.add(bar(post(at, share), post(next(at), share), 0.035));
    for (const at of new Set(walls.flatMap((wall) => [wall, next(wall)]))) group.add(box(0.04, well.railing, 0.04, steel, post(at, 0)[0], levels[at], post(at, 0)[2]));
  }
  group.traverse((child) => { if (child.isMesh) child.userData.well = { plate: child === plate }; });
  return group;
}

/** The height of the ground before a facade of a building (wing: of that wing), over the height the building stands at: by the place along it and out from it. */
export function groundAt(site, object, wing, side) {
  const place = facadePlace(object, wing, side);
  const origin = heightAt(site, object.x ?? 0, object.z ?? 0) + (object.base ?? 0);
  return (across, away) => heightAt(site, ...toWorld(object, ...place(across, away))) - origin;
}

const FACADE_SIDES = ["front", "back", "left", "right"];
/** All wells of a building: {wing, side, well}. */
export const wellsOf = (site, object) => [null, ...(object.wings ?? []).keys()].flatMap((wing) => {
  const owner = wing === null ? object : wingOwner(object, object.wings[wing]);
  return (owner.openings ?? []).length ? FACADE_SIDES.flatMap((side) => wellsOn(owner, side, groundAt(site, object, wing, side)).map((well) => ({ wing, side, well }))) : [];
});

const pits = new WeakMap();
/** The wells of a site as holes in the ground: their outlines on the plot. */
function pitsOf(site) {
  if (!site) return [];
  if (!pits.has(site)) {
    pits.set(site, (site.objects ?? []).filter((object) => object.kind === "building").flatMap((object) => {
      const known = { width: 10, depth: 8, ...object };
      return wellsOf(site, known).map(({ wing, side, well }) => {
        const place = facadePlace(known, wing, side);
        // Up to the middle of its walls, which hide the cut
        const rim = wellRim(well);
        const edge = well.top.map(([across, away], at) => [(across + rim[at][0]) / 2, (away + rim[at][1]) / 2]);
        return edge.map((point) => toWorld(known, ...place(...point)));
      });
    }));
  }
  return pits.get(site);
}

/** The wells an area would cover, in its own frame. */
function wellsIn(site, object, outline) {
  const reach = (ring) => [0, 1].flatMap((axis) => [Math.min(...ring.map((p) => p[axis])), Math.max(...ring.map((p) => p[axis]))]);
  const own = reach(outline);
  return pitsOf(site).map((ring) => ring.map((point) => toLocal(object, ...point))).filter((ring) => {
    const other = reach(ring);
    return own[0] < other[1] && other[0] < own[1] && own[2] < other[3] && other[2] < own[3];
  });
}

function building(object, look, site = null, house = object, wing = null) {
  const group = new THREE.Group();
  const { width: w, depth: d } = object;
  const plinth = object.plinth ?? 0.3;
  const h = eavesOf(object);
  const wallKind = object.wall_material ?? "plaster";
  const wallMat = surfaceMaterial(object.wall_color ?? "#b48c64", wallKind);
  group.add(box(w, plinth, d, material("#6b6560")));
  // Taken away to look inside; everything else then only casts its shadow
  const body = box(w, h - plinth, d, wallMat, 0, plinth);
  body.userData.body = true;
  group.add(body);
  const roof = object.roof ?? {};
  const roofMat = look.snow ? material(SNOW, { side: THREE.DoubleSide }) : surfaceMaterial(roof.color ?? "#5f646c", roofing(roof, "tiles"), { side: THREE.DoubleSide });
  const { group: top, surfaces } = roofFor(roof, w, d, h, roofMat, wallMat);
  group.add(top);
  roofParts(group, top, object.roof_parts ?? [], surfaces, roofMat, surfaceMaterial(object.wall_color ?? "#b48c64", wallKind, { side: THREE.DoubleSide }), look);
  for (const side of autoFacades(object, object.attached)) openings(group, object, autoOpenings(object, side, object.attached), look, false);
  openings(group, object, object.openings ?? [], look);
  for (const side of (object.openings ?? []).length ? FACADE_SIDES : []) {
    const facade = FACADES[side];
    for (const well of wellsOn(object, side, groundAt(site, house, wing, side))) {
      const part = wellMesh(well, look);
      part.position.copy(facade.out).multiplyScalar(facade.half(w, d));
      part.rotation.y = Math.atan2(facade.out.x, facade.out.z);
      group.add(belongs(part, { type: "opening", wing: null, index: well.openings[0] }));
    }
  }
  if (object.chimney !== false && roof.shape !== "flat") group.add(box(0.6, 2.2, 0.6, material("#6d5d50"), w * 0.22, h, -d * 0.1));
  // Under a shed roof the back wall reaches up to the roof's high side (as roofOf builds it)
  const backTop = roof.shape === "shed" ? shedBackWall(roof, d, h) : h;
  const sides = facades(w, d, plinth + 0.3, h - 0.3, backTop - 0.3);
  for (const [name, edge] of Object.entries(roofEdges(roof, d, h))) sides[name].edge = edge;
  const arrays = addArrays(group, object, { ...surfaces, ...sides }, look);
  (object.wings ?? []).forEach((wing, index) => {
    const side = wing.side ?? "right";
    const facade = FACADES[side];
    const wd = wing.depth ?? 4;
    const part = building({
      ...wingOwner(object, wing), wall_color: wing.wall_color ?? object.wall_color, wall_material: wallKind, chimney: false, attached: true,
    }, look, site, house, index);
    // Slightly into the main wall, so no gap shows
    const at = facade.out.clone().multiplyScalar(facade.half(w, d) + wd / 2 - 0.05).addScaledVector(facade.along, wing.offset ?? 0);
    part.position.copy(at);
    part.rotation.y = WING_TURN[side];
    part.traverse((child) => {
      const { pane, part: own, parts } = child.userData;
      if (pane) pane.wing = index;
      if (own) child.userData.part = { ...own, wing: index };
      if (parts) child.userData.parts = parts.map((entry) => ({ ...entry, part: { ...entry.part, wing: index } }));
    });
    belongs(part, { type: "wing", wing: null, index });
    for (const modules of part.userData.arrays) {
      modules.userData.wing = index;
      arrays.push(modules);
    }
    group.add(part);
  });
  return result(group, h + 4, { arrays });
}

function garage(object, look) {
  const group = new THREE.Group();
  const { width: w, depth: d } = object;
  const h = object.height ?? 2.9;
  const wallMat = surfaceMaterial(object.wall_color ?? "#9a7a5c", object.wall_material ?? "plaster");
  group.add(box(w, h, d, wallMat));
  const doors = Math.max(1, Math.min(4, object.doors ?? 1));
  const doorWidth = Math.min(2.6, (w - 0.6 * (doors + 1)) / doors);
  const doorMeshes = [];
  for (let i = 0; i < doors; i++) {
    const x = -w / 2 + (w / doors) * (i + 0.5);
    group.add(box(doorWidth, 2.2, 0.05, material("#14171c"), x, 0, d / 2 + 0.005, { cast: false }));
    const door = box(doorWidth, 2.2, 0.08, material("#3d434b"), x, 0, d / 2 + 0.04);
    doorMeshes.push(door);
    group.add(door);
  }
  const roof = object.roof ?? { shape: "flat" };
  const roofMat = look.snow ? material(SNOW, { side: THREE.DoubleSide }) : surfaceMaterial(roof.color ?? "#5f646c", roofing(roof, "bitumen"), { side: THREE.DoubleSide });
  const { group: top, surfaces } = roofFor(roof, w, d, h, roofMat, wallMat);
  group.add(top);
  const sides = facades(w, d, 0.3, h - 0.3, (roof.shape === "shed" ? shedBackWall(roof, d, h) : h) - 0.3);
  for (const [name, edge] of Object.entries(roofEdges(roof, d, h))) sides[name].edge = edge;
  const arrays = addArrays(group, object, { ...surfaces, ...sides }, look);
  return result(group, h + 3, { arrays, doors: doorMeshes });
}

function carport(object, look) {
  const group = new THREE.Group();
  const { width: w, depth: d } = object;
  const h = object.height ?? 2.6;
  const wood = material(object.color ?? "#6b5440");
  const pitch = (object.pitch ?? 5) * RAD;
  const tp = Math.tan(pitch);
  const W = w / 2 + 0.2;
  const D = d / 2 + 0.2;
  // The roof rises to the back: how high it is over a place along the depth
  const roofAt = (z) => h + (D - z) * tp;
  for (const x of [-w / 2 + 0.15, w / 2 - 0.15]) {
    // Every post reaches up to the rafter over it, the rafter runs under the roof from front to back
    for (const z of [-d / 2 + 0.15, d / 2 - 0.15]) group.add(box(0.14, roofAt(z) - 0.12, 0.14, wood, x, 0, z));
    const rafter = box(0.1, 0.16, (2 * D) / Math.cos(pitch), wood, x, roofAt(0) - 0.19, 0);
    rafter.rotation.x = pitch;
    group.add(rafter);
  }
  const a = [v3(-W, h, D), v3(W, h, D), v3(W, h + 2 * D * tp, -D), v3(-W, h + 2 * D * tp, -D)];
  group.add(polygons([a], material(look.snow ? SNOW : object.roof_color ?? "#55595f", { side: THREE.DoubleSide })));
  group.add(box(w + 0.4, 0.18, 0.12, wood, 0, h - 0.18, D - 0.05));
  group.add(box(w + 0.4, 0.18, 0.12, wood, 0, roofAt(-D) - 0.18, -D + 0.05));
  const arrays = addArrays(group, object, { roof_front: surface(a[0], a[1], a[3]) }, look);
  return result(group, h + 3, { arrays });
}

/** Boxes [w, h, d, x, y, z] (y their foot) as one mesh: many thin parts (bars, rails) at the cost of one. */
function boxes(list, mat, options) {
  const positions = [];
  for (const [w, h, d, x, y, z] of list) {
    const part = new THREE.BoxGeometry(w, h, d).toNonIndexed();
    part.translate(x, y + h / 2, z);
    positions.push(...part.getAttribute("position").array);
    part.dispose();
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.computeVertexNormals();
  return mesh(geometry, mat, options);
}

/** A balcony: its back edge on the wall (-z), reaching out by its depth, with a railing on its three open sides. */
function balcony(object) {
  const group = new THREE.Group();
  const { width: w, depth: d } = object;
  const h = object.height ?? 2.8;
  const t = object.thickness ?? 0.2;
  const rh = object.railing_height ?? 1;
  const mat = material(object.color ?? "#d9d6d0");
  group.add(box(w, t, d, mat, 0, h - t, 0));
  if ((object.support ?? "cantilever") === "posts") {
    for (const x of [-w / 2 + 0.08, w / 2 - 0.08]) group.add(box(0.12, h - t, 0.12, mat, x, 0, d / 2 - 0.08));
  }
  const railing = object.railing ?? "bars";
  if (railing === "none") return result(group, h + rh);
  // The three open sides: front, left, right, each as [length, centre x, centre z, along x]
  const sides = [[w, 0, d / 2 - 0.03, true], [d, -w / 2 + 0.03, 0, false], [d, w / 2 - 0.03, 0, false]];
  const rails = [];
  for (const [length, x, z, alongX] of sides) {
    rails.push(alongX ? [length, 0.05, 0.06, x, h + rh - 0.05, z] : [0.06, 0.05, length, x, h + rh - 0.05, z]);
    if (railing === "bars") {
      const count = Math.max(2, Math.round(length / 0.12));
      for (let i = 0; i <= count; i++) {
        const along = -length / 2 + (length * i) / count;
        rails.push(alongX ? [0.025, rh - 0.05, 0.025, x + along, h, z] : [0.025, rh - 0.05, 0.025, x, h, z + along]);
      }
    } else {
      const panel = railing === "glass" ? material("#bcd7e6", { transparent: true, opacity: 0.35, side: THREE.DoubleSide })
        : railing === "perforated" ? material("#8d949b", { transparent: true, opacity: 0.8, side: THREE.DoubleSide })
        : mat;
      const thick = railing === "wall" ? 0.12 : 0.02;
      group.add(alongX ? box(length, rh - 0.05, thick, panel, x, h, z) : box(thick, rh - 0.05, length, panel, x, h, z));
    }
  }
  group.add(boxes(rails, material("#5d6268")));
  return result(group, h + rh);
}

/** A thin round bar from one place to another. */
function strut(from, to, radius, mat) {
  const along = to.clone().sub(from);
  const part = mesh(new THREE.CylinderGeometry(radius, radius, along.length(), 6), mat);
  part.position.copy(from).addScaledVector(along, 0.5);
  part.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), along.normalize());
  return part;
}

/** An awning: fixed on the wall at its height (-z), its fabric on two folding arms falling to the front, out as far as set. */
function awning(object) {
  const group = new THREE.Group();
  const { width: w, depth: d } = object;
  const h = object.height ?? 2.6;
  const tilt = ((object.tilt ?? 15) * Math.PI) / 180;
  const out = d * Math.min(Math.max(object.extension ?? 1, 0), 1);
  const back = -d / 2;
  const frame = material("#e6e6e2");
  // The cassette on the wall holds the rolled fabric
  group.add(box(w + 0.1, 0.18, 0.22, frame, 0, h - 0.18, back + 0.11));
  if (out < 0.05) return result(group, h + 0.5);
  const front = v3(0, h - 0.1 - out * Math.sin(tilt), back + 0.22 + out * Math.cos(tilt));
  const fabric = material(object.color ?? "#c8553d", { side: THREE.DoubleSide });
  const light = material("#f2efe8", { side: THREE.DoubleSide });
  // In stripes of about 30 cm, or plain
  const strips = object.stripes === false ? 1 : Math.max(1, Math.round(w / 0.3));
  for (let i = 0; i < strips; i++) {
    const [x0, x1] = [-w / 2 + (w * i) / strips, -w / 2 + (w * (i + 1)) / strips];
    const face = [v3(x0, h - 0.1, back + 0.22), v3(x1, h - 0.1, back + 0.22), v3(x1, front.y, front.z), v3(x0, front.y, front.z)];
    group.add(polygons([face], strips > 1 && i % 2 ? light : fabric));
  }
  // The front bar with its valance, and the two arms from the wall below the cassette to its ends
  group.add(box(w, 0.06, 0.06, frame, 0, front.y - 0.06, front.z));
  group.add(box(w, 0.2, 0.01, fabric, 0, front.y - 0.26, front.z + 0.035));
  for (const x of [-w / 2 + 0.15, w / 2 - 0.15]) group.add(strut(v3(x, h - 0.55, back + 0.05), v3(x, front.y - 0.03, front.z), 0.025, frame));
  return result(group, h + 0.5);
}

/** Fences of every kind; a PV fence carries its arrays on its sides. */
function fenceMeshes(group, style, length, height, depth, color, look) {
  const posts = Math.max(2, Math.round(length / 2.2) + 1);
  const post = (mat, size = 0.1) => {
    for (let i = 0; i < posts; i++) group.add(box(size, height, size, mat, -length / 2 + (length / (posts - 1)) * i, 0, 0));
  };
  const green = material(look.snow ? "#c9d4d6" : color, { roughness: 1 });
  switch (style) {
    case "wall":
      group.add(box(length, height, Math.max(depth, 0.2), material(color)));
      break;
    case "gabion":
      group.add(box(length, height, Math.max(depth, 0.3), material("#9a958c", { roughness: 1 })));
      group.add(box(length + 0.02, height + 0.02, Math.max(depth, 0.3) + 0.02, material("#6e737a", { wireframe: true }), 0, -0.01));
      break;
    case "hedge":
      group.add(box(length, height, Math.max(depth, 0.5), material(look.snow ? "#c9d4d6" : "#2f5a35", { roughness: 1 })));
      break;
    case "planted":
      post(material("#4a4f55"), 0.08);
      group.add(box(length, height * 0.95, Math.max(depth, 0.25), green));
      break;
    case "picket": {
      post(material(color));
      const slats = Math.floor(length / 0.14);
      for (let i = 0; i < slats; i++) group.add(box(0.08, height * 0.85, 0.02, material(color), -length / 2 + 0.07 + i * 0.14, 0.05, 0.06));
      break;
    }
    case "metal":
      post(material("#3a3f45"), 0.06);
      group.add(box(length, height * 0.9, 0.03, material("#3a3f45", { wireframe: true }), 0, 0.05));
      break;
    case "chain_link":
      post(material("#8a8f96"), 0.05);
      group.add(box(length, height * 0.9, 0.02, material("#9aa0a8", { transparent: true, opacity: 0.35 }), 0, 0.05));
      break;
    case "pv":
      post(material("#5a5f66"), 0.08);
      break;
    default:
      post(material(color));
      for (const y of [0.15, 0.45, 0.75]) group.add(box(length, height * 0.22, 0.03, material(color), 0, height * y, 0.05));
  }
}

function fence(object, look) {
  const group = new THREE.Group();
  const length = object.width ?? 6;
  const height = object.height ?? 1.6;
  const depth = object.depth ?? 0.1;
  fenceMeshes(group, object.style ?? "wood", length, height, depth, object.color ?? "#7a5c40", look);
  const sides = {
    facade_front: surface(v3(-length / 2, 0.1, depth / 2 + 0.02), v3(length / 2, 0.1, depth / 2 + 0.02), v3(-length / 2, height, depth / 2 + 0.02), 0, v3(0, 0, 1)),
    facade_back: surface(v3(length / 2, 0.1, -depth / 2 - 0.02), v3(-length / 2, 0.1, -depth / 2 - 0.02), v3(length / 2, height, -depth / 2 - 0.02), 0, v3(0, 0, -1)),
  };
  const arrays = addArrays(group, { ...object, pv: (object.pv ?? []).map((a) => ({ ...a, margin: a.margin ?? 0.05 })) }, sides, look);
  return result(group, height + 1.5, { arrays });
}

/** A small car, shown in front of its wallbox while plugged in. */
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
  group.add(box(0.12, 1.1, 0.12, material("#50555c")));
  group.add(box(0.42, 0.58, 0.2, material("#e8eaee"), 0, 1.0, 0.08));
  const led = mesh(new THREE.SphereGeometry(0.06, 10, 8), new THREE.MeshStandardMaterial({ color: "#9aa0a8", emissive: new THREE.Color("#000000") }), { cast: false });
  led.position.set(0, 1.42, 0.19);
  group.add(led);
  const vehicle = car(object.car_color ?? "#8a96a8");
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

/** An inverter: a case on the wall or a post at its mounting height, with a display. */
function inverter(object) {
  const group = new THREE.Group();
  const height = object.height ?? 0.6;
  const mount = object.mount ?? 1;
  group.add(box(object.width, height, object.depth, material("#eceef1", { roughness: 0.45 }), 0, mount));
  group.add(box(object.width * 0.5, height * 0.18, 0.01, material("#1c2a3a"), 0, mount + height * 0.62, object.depth / 2 + 0.005, { cast: false }));
  // A wall or post holds it when it hangs
  if (mount > 0.05) group.add(box(Math.min(object.width, 0.12), mount, 0.08, material("#9aa1aa"), 0, 0, -object.depth / 2 + 0.04));
  const led = box(0.03, 0.03, 0.01, new THREE.MeshStandardMaterial({ color: "#1d2a24", emissive: new THREE.Color("#2fe08c"), emissiveIntensity: 0 }), object.width * 0.32, mount + height * 0.62, object.depth / 2 + 0.006, { cast: false });
  group.add(led);
  return result(group, mount + height + 0.8, { led });
}

function grid(object) {
  const group = new THREE.Group();
  group.add(box(object.width, 1.3, object.depth, material("#9aa1aa")));
  group.add(box(object.width * 0.6, 0.3, 0.02, material("#1c2128"), 0, 0.85, object.depth / 2 + 0.01, { cast: false }));
  return result(group, 2.2);
}

const FOLIAGE = { spring: ["#f2c6d8", "#9cc77a"], summer: ["#4f8f3c", "#3f7a33"], autumn: ["#d9822b", "#b8551f"], winter: null };

/**
 * Where a tree's crown is, as a body for its shade (an ellipsoid): the height of its centre, its
 * half height and its radius, by the crown's shape. Shading counts the crown as this body.
 */
export function crownBody(object) {
  const height = object.height ?? 8;
  const radius = (object.crown_diameter ?? 4) / 2;
  const base = Math.min(object.crown_base ?? 2, height * 0.8);
  const crown = height - base;
  if (object.type !== "conifer" && object.crown_shape === "round") {
    const half = Math.min(crown / 2, radius * 1.15);
    return { centre: height - half, half, radius };
  }
  // A cone holds less than the ellipsoid around it
  const narrow = object.type !== "conifer" && object.crown_shape === "cone" ? 0.75 : 1;
  return { centre: base + crown / 2, half: crown / 2, radius: radius * narrow };
}

/** A small repeatable random source, so a tree looks the same every time it is drawn. */
function seeded(text) {
  let h = 2166136261;
  for (const c of String(text)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  };
}

/** Many geometries as one, so a tree costs one draw call for its wood and one for its leaves. */
function merged(parts) {
  const positions = [];
  const normals = [];
  const colors = [];
  const index = [];
  let offset = 0;
  for (const { geometry, color } of parts) {
    const pos = geometry.getAttribute("position");
    const nor = geometry.getAttribute("normal");
    for (let i = 0; i < pos.count; i++) {
      positions.push(pos.getX(i), pos.getY(i), pos.getZ(i));
      normals.push(nor.getX(i), nor.getY(i), nor.getZ(i));
      if (color) colors.push(...(Array.isArray(color) ? color[i] : color));
    }
    const idx = geometry.getIndex();
    if (idx) for (let i = 0; i < idx.count; i++) index.push(idx.getX(i) + offset);
    else for (let i = 0; i < pos.count; i++) index.push(i + offset);
    offset += pos.count;
    geometry.dispose();
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  if (colors.length) geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  geometry.setIndex(index);
  return geometry;
}

/** A limb from one place to another, thinning towards its end, as geometry in the tree's frame. */
function limb(from, to, thick, thin, sides = 6) {
  const along = to.clone().sub(from);
  const geometry = new THREE.CylinderGeometry(thin, thick, along.length(), sides, 1, true);
  geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), along.clone().normalize()));
  geometry.translate(from.x + along.x / 2, from.y + along.y / 2, from.z + along.z / 2);
  return { geometry };
}

/** How far the crown reaches from the trunk at a height (0 outside it). */
function crownReach(object, y) {
  const height = object.height ?? 8;
  const base = Math.min(object.crown_base ?? 2, height * 0.8);
  if (object.crown_shape === "cone") {
    const radius = (object.crown_diameter ?? 4) / 2;
    return y < base || y > height ? 0 : radius * (1 - (y - base) / (height - base));
  }
  const body = crownBody(object);
  const v = (y - body.centre) / body.half;
  return Math.abs(v) >= 1 ? 0 : body.radius * Math.sqrt(1 - v * v);
}

/**
 * The wood of a deciduous tree: the trunk, main branches from the crown base and three more
 * orders of ever finer branches that fill the crown out to its edge, as a bare tree does.
 */
function treeWood(object, random, fine) {
  const height = object.height ?? 8;
  const radius = (object.crown_diameter ?? 4) / 2;
  const base = Math.min(object.crown_base ?? 2, height * 0.8);
  const crown = height - base;
  const shape = object.crown_shape ?? "oval";
  const trunk = Math.max(0.12, Math.min(radius * 0.09, height * 0.03));
  const parts = [];
  const top = base + crown * (shape === "column" ? 0.8 : 0.5);
  parts.push(limb(new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, top, 0), trunk, trunk * 0.45, 8));
  // A point at the crown's edge, at a height and a direction around the trunk
  const edge = (y, turn, share = 0.92) => {
    const reach = crownReach(object, y) * share;
    return new THREE.Vector3(Math.cos(turn) * reach, y, Math.sin(turn) * reach);
  };
  const within = (y) => Math.min(height - 0.15, Math.max(base + 0.2, y));
  const spread = ((object.branch_spread ?? 40) * Math.PI) / 180;
  const count = Math.round(object.branches ?? 5);
  // Big crowns get more side branches, so the twigs stay about as dense at the edge
  const sides = Math.max(2, Math.min(5, Math.round(1.5 + radius / 3)));
  const grow = (from, to, thick, order, turn) => {
    const thin = Math.max(0.012, thick * 0.55);
    // A slight bend halfway, so a branch is not a straight rod
    const mid = from.clone().lerp(to, 0.5);
    const len = from.distanceTo(to);
    mid.x += (random() - 0.5) * len * 0.15;
    mid.y += random() * len * 0.08;
    mid.z += (random() - 0.5) * len * 0.15;
    const sidesOf = order >= 3 ? 3 : order === 2 ? 4 : 6;
    parts.push(limb(from, mid, thick, (thick + thin) / 2, sidesOf), limb(mid, to, (thick + thin) / 2, thin, sidesOf));
    if (order === 4 || (!fine && order >= 2)) return;
    const children = order === 3 ? 3 + Math.round(len / 1.2) : sides + (order === 1 ? 1 : 0);
    for (let i = 0; i < Math.min(children, 9); i++) {
      const at = 0.35 + (0.6 * (i + random() * 0.7)) / children;
      const start = at < 0.5 ? from.clone().lerp(mid, at * 2) : mid.clone().lerp(to, (at - 0.5) * 2);
      const way = turn + (random() - 0.5) * (order === 3 ? 1.6 : 1.3);
      let end;
      if (order === 3) {
        // The finest twigs: short, out and up from near the edge
        const short = Math.min(1.2, 0.25 + random() * 0.6 + radius * 0.03);
        end = start.clone().add(new THREE.Vector3(Math.cos(way) * short, short * (0.4 + random() * 0.6), Math.sin(way) * short));
        const reach = crownReach(object, within(end.y));
        const out = Math.hypot(end.x, end.z);
        if (out > reach) {
          end.x *= reach / out;
          end.z *= reach / out;
        }
        end.y = within(end.y);
      } else {
        end = edge(within(start.y + (top + crown * 0.5 - start.y) * (0.15 + random() * 0.6)), way, 0.82 + random() * 0.14);
      }
      grow(start, end, thin * (order === 3 ? 0.6 : 0.85), order + 1, way);
    }
  };
  for (let i = 0; i < count; i++) {
    const turn = i * 2.39996 + random() * 0.5;
    const start = new THREE.Vector3(0, base + (top - base) * (0.1 + (0.8 * i) / count), 0);
    // A main branch leans out by the spread and ends at the crown's edge
    const rise = Math.max(0.15, Math.cos(spread)) / Math.max(0.15, Math.sin(spread));
    const end = edge(within(start.y + crownReach(object, start.y) * 0.8 * rise), turn, 0.8);
    grow(start, end, trunk * 0.55, 1, turn);
  }
  return merged(parts);
}

/**
 * The leaves: many overlapping round clumps of different size spread evenly over the crown's
 * edge, on a closed body inside, lighter on top and in the sun, darker below.
 */
function treeLeaves(object, random, colors) {
  const height = object.height ?? 8;
  const base = Math.min(object.crown_base ?? 2, height * 0.8);
  const crown = height - base;
  const radius = (object.crown_diameter ?? 4) / 2;
  const body = crownBody(object);
  const cone = object.crown_shape === "cone";
  const column = object.crown_shape === "column";
  // Clumps of about one to two and a half metres, smaller in narrow crowns
  const clump = Math.max(0.45, Math.min(2.4, Math.min(radius, crown / 2) * (column ? 0.6 : 0.42)));
  const count = Math.max(18, Math.min(90, Math.round((2.2 * Math.PI * radius * crown) / (clump * clump * 2.2))));
  const [main, second] = colors;
  const tint = new THREE.Color();
  const parts = [];
  const ball = (cx, cy, cz, size, flat, mix) => {
    const geometry = new THREE.SphereGeometry(1, 14, 10);
    const pos = geometry.getAttribute("position");
    const color = [];
    const phase = random() * 6.28;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
      const bump = 1 + 0.07 * Math.sin(x * 4 + phase) * Math.sin(z * 3.6 + y * 2 + phase);
      const py = cy + y * size * flat * bump;
      pos.setXYZ(i, cx + x * size * bump, py, cz + z * size * bump);
      const up = Math.min(1, Math.max(0, (py - base) / Math.max(0.5, crown)));
      const light = 0.68 + 0.3 * up + 0.1 * y;
      tint.lerpColors(main, second, mix);
      color.push([tint.r * light, tint.g * light, tint.b * light]);
    }
    geometry.computeVertexNormals();
    parts.push({ geometry, color });
  };
  for (let i = 0; i < count; i++) {
    // The golden spiral from bottom to top spreads them evenly over the edge
    const share = (i + 0.5) / count;
    const y = cone ? base + crown * (0.04 + share * 0.9) : body.centre - body.half * 0.92 * Math.cos(Math.PI * share);
    const reach = crownReach(object, Math.min(height - 0.05, Math.max(base + 0.05, y)));
    const size = Math.max(0.3, Math.min(clump * (0.75 + random() * 0.45), reach * 0.9 + 0.25));
    const out = Math.max(0, reach - size * 0.7);
    const turn = i * 2.39996 + random() * 0.4;
    ball(Math.cos(turn) * out, y, Math.sin(turn) * out, size, 0.85, random());
  }
  // A closed body inside, so no light shows through gaps between the clumps
  for (const share of cone ? [0.2, 0.45, 0.7] : [0.3, 0.55, 0.8]) {
    const y = base + crown * share;
    const reach = crownReach(object, y);
    if (reach > 0.3) ball(0, y, 0, reach * 0.72, Math.min(1, (crown * 0.22) / reach + 0.3), 0.3);
  }
  return merged(parts);
}

function tree(object, look) {
  const group = new THREE.Group();
  const height = object.height ?? 8;
  const radius = (object.crown_diameter ?? 4) / 2;
  const crownBase = Math.min(object.crown_base ?? 2, height * 0.8);
  const crown = height - crownBase;
  const bark = material("#5a4332");
  const trunk = Math.max(0.12, radius * 0.08);
  if (object.type === "conifer") {
    group.add(box(trunk * 2, crownBase + crown * 0.2, trunk * 2, bark));
    const green = material(look.snow ? "#d8e2e6" : "#2f5d3a");
    [[1, 0.45], [0.75, 0.4], [0.48, 0.35]].forEach(([scale, share], i) => {
      const cone = mesh(new THREE.ConeGeometry(radius * scale, crown * share * 1.4, 8), green);
      cone.position.y = crownBase + crown * (0.2 + i * 0.27) + (crown * share * 1.4) / 2 - crown * 0.1;
      group.add(cone);
    });
    return result(group, height + 1);
  }
  const random = seeded(`${object.id}|${height}|${radius}|${object.branches}|${object.branch_spread}|${object.crown_shape}|${crownBase}`);
  const colors = look.season ? FOLIAGE[look.season] : FOLIAGE.summer;
  // With leaves only the trunk and main branches show; bare, every order of branches
  group.add(mesh(treeWood(object, random, !colors), material("#5a4332", { flatShading: false, side: THREE.DoubleSide })));
  if (!colors) return result(group, height + 1);
  group.add(mesh(treeLeaves(object, random, colors.map((color) => new THREE.Color(color))), material("#ffffff", { flatShading: false, roughness: 1, vertexColors: true })));
  return result(group, height + 1);
}

function obstacle(object) {
  const group = new THREE.Group();
  const mat = material(object.color ?? "#8a8f96");
  const { width: w, depth: d, height: h } = object;
  if (object.shape === "cylinder") {
    const m = mesh(new THREE.CylinderGeometry(w / 2, w / 2, h, 16), mat);
    m.position.y = h / 2;
    group.add(m);
  } else {
    group.add(box(w, h, d, mat));
    if (object.shape === "house") group.add(roofOf({ shape: "gable", pitch_front: 35, overhang: 0.3 }, w, d, h, material("#6b6f76", { side: THREE.DoubleSide }), mat).group);
  }
  return result(group, h + 2.5);
}

// Covers of the ground, of paths and areas: colour and pattern
const AREAS = {
  paving: ["#8d8f93", "paving"], gravel: ["#a49c8a", "gravel"], concrete: ["#b9bcbf", "concrete"], asphalt: ["#3d4147", "bitumen"],
  wood: ["#8a6a4a", "wood"], stone: ["#a8a39a", "slabs"], bed: ["#ffffff", "bed"], soil: ["#6b513c", "gravel"], sand: ["#d9c9a0", "gravel"],
  bark: ["#5a4030", "bitumen"], meadow: ["#6f8f45", "meadow"],
};
// Retaining walls by what they are built of; without one a step shows the soil
const WALLS = { none: ["#5a4a3a", null], stone: ["#8f8a80", "brick"], concrete: ["#b0b3b6", "concrete"], gabion: ["#9a958c", "gravel"], wood: ["#6b5440", "wood"] };

function areaMaterial(kind, look, options = {}) {
  if (look.snow) return material(kind === "water" ? "#cfe3ee" : "#d7dde3", options);
  if (kind === "water") return material("#2f7fb5", { roughness: 0.12, metalness: 0.15, transparent: true, opacity: 0.92, ...options });
  if (kind === "lawn") return material(GRASS[look.season ?? "summer"], { roughness: 1, ...options });
  const [color, pattern] = AREAS[kind] ?? AREAS.paving;
  return surfaceMaterial(color, pattern, options);
}

/** A flat disc of width by depth, textured in metres. */
function disc(w, d, h, mat, y = 0) {
  const geometry = new THREE.CylinderGeometry(0.5, 0.5, h, 40);
  const uv = geometry.getAttribute("uv");
  for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * w, uv.getY(i) * d);
  const m = mesh(geometry, mat, { cast: false });
  m.scale.set(w, 1, d);
  m.position.y = y + h / 2;
  return m;
}

/** The outline of an area in its own frame: the corners of its rectangle or polygon, an ellipse as many corners. */
function areaOutline(object) {
  const shape = object.shape ?? "rectangle";
  if (shape === "polygon") return (object.points ?? []).map(([x, z]) => [x, z]);
  const w = (object.width ?? 2) / 2;
  const d = (object.depth ?? 6) / 2;
  if (shape === "ellipse") return Array.from({ length: 40 }, (_, i) => [w * Math.cos((i / 20) * Math.PI), d * Math.sin((i / 20) * Math.PI)]);
  return [[-w, -d], [w, -d], [w, d], [-w, d]];
}

const signedArea = (outline) => outline.reduce((sum, [x, z], i) => sum + x * outline[(i + 1) % outline.length][1] - outline[(i + 1) % outline.length][0] * z, 0) / 2;

/** An outline moved outwards by a distance (a number, or one per corner). */
function offsetOutline(outline, distance) {
  const sign = Math.sign(signedArea(outline)) || 1;
  const count = outline.length;
  const outward = ([ax, az], [bx, bz]) => {
    const len = Math.hypot(bx - ax, bz - az) || 1;
    return [((bz - az) / len) * sign, (-(bx - ax) / len) * sign];
  };
  return outline.map((corner, index) => {
    const before = outward(outline[(index - 1 + count) % count], corner);
    const after = outward(corner, outline[(index + 1) % count]);
    let mx = before[0] + after[0];
    let mz = before[1] + after[1];
    const len = Math.hypot(mx, mz) || 1;
    mx /= len;
    mz /= len;
    // Sharp corners would reach far out: at most twice the distance
    const reach = (typeof distance === "function" ? distance(index) : distance) / Math.max(mx * before[0] + mz * before[1], 0.5);
    return [corner[0] + mx * reach, corner[1] + mz * reach];
  });
}

/** Corners added along an outline's edges so none is longer than a limit (0: as it is). */
/** How fine at a place: a fineness is a length, or a function giving one by place (finer near height lines). */
function limitAt(fine, x, z) {
  return typeof fine === "function" ? fine(x, z) : fine;
}

/** The finest a piece between places must be. */
function limitOver(fine, places) {
  if (typeof fine !== "function") return fine;
  const centre = [places.reduce((sum, p) => sum + p[0], 0) / places.length, places.reduce((sum, p) => sum + p[1], 0) / places.length];
  return Math.min(limitAt(fine, ...centre), ...places.map(([x, z]) => limitAt(fine, x, z)));
}

function densify(outline, limit) {
  if (!limit) return outline;
  return outline.flatMap((a, index) => {
    const b = outline[(index + 1) % outline.length];
    const parts = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / limitOver(limit, [a, b])));
    return Array.from({ length: parts }, (_, part) => [a[0] + ((b[0] - a[0]) * part) / parts, a[1] + ((b[1] - a[1]) * part) / parts]);
  });
}

/**
 * Triangles split at the middle of their longest edge until none is longer than a limit. An edge is
 * split by its length alone, so the triangles at both its sides split it alike and no gap opens.
 */
function refine(points, triangles, limit) {
  const vertices = points.map(([x, z]) => [x, z]);
  const middles = new Map();
  const middle = (a, b) => {
    const key = a < b ? `${a}|${b}` : `${b}|${a}`;
    if (!middles.has(key)) {
      vertices.push([(vertices[a][0] + vertices[b][0]) / 2, (vertices[a][1] + vertices[b][1]) / 2]);
      middles.set(key, vertices.length - 1);
    }
    return middles.get(key);
  };
  const square = (a, b) => (vertices[a][0] - vertices[b][0]) ** 2 + (vertices[a][1] - vertices[b][1]) ** 2;
  const done = [];
  const open = triangles.map((triangle) => [...triangle]);
  while (open.length) {
    const [a, b, c] = open.pop();
    const [ab, bc, ca] = [square(a, b), square(b, c), square(c, a)];
    const longest = Math.max(ab, bc, ca);
    const here = limitOver(limit, [vertices[a], vertices[b], vertices[c]]);
    if (longest <= here * here) {
      done.push([a, b, c]);
    } else if (longest === ab) {
      const m = middle(a, b);
      open.push([a, m, c], [m, b, c]);
    } else if (longest === bc) {
      const m = middle(b, c);
      open.push([a, b, m], [a, m, c]);
    } else {
      const m = middle(c, a);
      open.push([a, b, m], [m, b, c]);
    }
  }
  return { vertices, triangles: done };
}

/** Triangles over an outline of [x, z] points with holes, as fine as asked (0: as few as there can be): the corners, the triangles, and the outline as it was split. */
function triangulate(outline, holes, fine) {
  const contour = densify(outline, fine);
  const cut = holes.map((hole) => densify(hole, fine));
  const flat = (list) => list.map(([x, z]) => new THREE.Vector2(x, z));
  const triangles = THREE.ShapeUtils.triangulateShape(flat(contour), cut.map(flat));
  const vertices = [...contour, ...cut.flat()];
  return { ...(fine ? refine(vertices, triangles, fine) : { vertices, triangles }), contour };
}

/** Twice the signed area of a polygon of [x, z] points. */
function twiceArea(points) {
  return points.reduce((sum, [x, z], index) => {
    const [nx, nz] = points[(index + 1) % points.length];
    return sum + x * nz - nx * z;
  }, 0);
}

/** The part of a convex polygon on one side of the line from a to b (Sutherland–Hodgman). */
function clipSide(points, a, b, left) {
  const side = ([x, z]) => ((b[0] - a[0]) * (z - a[1]) - (b[1] - a[1]) * (x - a[0])) * (left ? 1 : -1);
  const out = [];
  points.forEach((p, index) => {
    const q = points[(index + 1) % points.length];
    const [sp, sq] = [side(p), side(q)];
    if (sp >= 0) out.push(p);
    if ((sp >= 0) !== (sq >= 0)) {
      const t = sp / (sp - sq);
      out.push([p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]);
    }
  });
  return out;
}

/** Whether a place [x, z] lies in one of some outlines. */
const inAny = (outlines, [x, z]) => outlines.some((outline) => inside(outline.map(([ox, oz]) => ({ x: ox, z: oz })), x, z));

/** Triangles of [x, z] points cut along the outlines given, so that no piece crosses one. */
function cutTriangles(triangles, cuts) {
  let pieces = triangles;
  for (const cut of cuts) {
    // A cut outline in convex pieces, each turning the same way as the sides are taken
    const convex = THREE.ShapeUtils.triangulateShape(cut.map(([x, z]) => new THREE.Vector2(x, z)), [])
      .map((corners) => corners.map((index) => cut[index]))
      .map((corners) => (twiceArea(corners) < 0 ? corners.reverse() : corners));
    for (const part of convex) {
      const next = [];
      for (const piece of pieces) {
        let rest = piece;
        part.forEach((a, index) => {
          const b = part[(index + 1) % part.length];
          const outside = clipSide(rest, a, b, false);
          if (Math.abs(twiceArea(outside)) > 1e-6) next.push(outside);
          rest = clipSide(rest, a, b, true);
        });
        if (Math.abs(twiceArea(rest)) > 1e-6) next.push(rest);
      }
      pieces = next;
    }
  }
  return pieces.flatMap((piece) => piece.slice(1, -1).map((point, index) => [piece[0], point, piece[index + 2]]));
}

/**
 * A surface over an outline of [x, z] points at the heights a function gives, facing up, textured in metres; fine for
 * ground that is not even. Cuts are outlines where the ground steps: the surface is split there, each piece at its side's height; gaps are outlines left open.
 */
function sheet(outline, heightOf, mat, options, fine = 0, cuts = [], gaps = []) {
  const { vertices, triangles } = triangulate(outline, [], fine);
  const corners = triangles.map((triangle) => triangle.map((index) => vertices[index]));
  const split = cuts.length || gaps.length ? cutTriangles(corners, [...cuts, ...gaps]) : corners;
  const pieces = split.filter((piece) => !inAny(gaps, [0, 1].map((axis) => (piece[0][axis] + piece[1][axis] + piece[2][axis]) / 3)));
  const positions = [];
  const uvs = [];
  for (const [p, q, r] of pieces) {
    const up = (q[1] - p[1]) * (r[0] - p[0]) - (q[0] - p[0]) * (r[1] - p[1]) >= 0;
    const centre = [(p[0] + q[0] + r[0]) / 3, (p[1] + q[1] + r[1]) / 3];
    for (const [x, z] of up ? [p, q, r] : [p, r, q]) {
      // A corner on a step takes the height of its piece's side
      const toward = cuts.length ? 0.01 / (Math.hypot(centre[0] - x, centre[1] - z) || 1) : 0;
      positions.push(x, heightOf([x + (centre[0] - x) * toward, z + (centre[1] - z) * toward]), z);
      uvs.push(x, z);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.computeVertexNormals();
  if (fine && !cuts.length) smoothNormals(geometry, positions.length / 3);
  return mesh(geometry, mat, options);
}

/** A band between two outlines with the same number of corners, each at its heights (walls, banks, rims); fine for ground that is not even; left out in gaps. */
function band(upperOutline, upperHeight, lowerOutline, lowerHeight, mat, options, fine = 0, gaps = []) {
  let upper = upperOutline;
  let lower = lowerOutline;
  if (fine) {
    // Both outlines split alike, so every piece of the upper one keeps its partner below
    upper = [];
    lower = [];
    upperOutline.forEach((point, index) => {
      const next = (index + 1) % upperOutline.length;
      const parts = Math.max(1, Math.ceil(Math.hypot(upperOutline[next][0] - point[0], upperOutline[next][1] - point[1]) / limitOver(fine, [point, upperOutline[next]])));
      for (let part = 0; part < parts; part++) {
        const share = part / parts;
        const between = (outline) => [outline[index][0] + (outline[next][0] - outline[index][0]) * share, outline[index][1] + (outline[next][1] - outline[index][1]) * share];
        upper.push(between(upperOutline));
        lower.push(between(lowerOutline));
      }
    });
  }
  const positions = [];
  const uvs = [];
  let along = 0;
  upper.forEach((a, index) => {
    const next = (index + 1) % upper.length;
    const b = upper[next];
    const c = lower[next];
    const d = lower[index];
    if (inAny(gaps, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2])) return;
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const corners = [
      [a, upperHeight(a), along], [b, upperHeight(b), along + length], [c, lowerHeight(c), along + length],
      [a, upperHeight(a), along], [c, lowerHeight(c), along + length], [d, lowerHeight(d), along],
    ];
    for (const [[x, z], y, u] of corners) {
      positions.push(x, y, z);
      uvs.push(u, y);
    }
    along += length;
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.computeVertexNormals();
  return mesh(geometry, mat, options);
}

/** How far a bank reaches out at each corner of an area's outline: one and a half times its height there. */
function bankReach(site, object, outline) {
  return (index) => {
    const [x, z] = toWorld(object, ...outline[index]);
    return Math.max(0.3, 1.5 * Math.abs(areaSurface(site, object, x, z) - groundBelow(site, object, x, z)));
  };
}

// Plants lie lowest, then what is laid or built on them, so a path shows over the lawn it crosses
const PLANTED = new Set(["lawn", "meadow", "soil", "bark"]);
function coverLift(kind) {
  return kind === "water" ? 0.11 : kind === "bed" ? 0.08 : PLANTED.has(kind) ? 0.03 : 0.05;
}

/** How far a flat area or path lies over others of the same cover: later ones in the list a little higher, below the next cover's height. */
function layerLift(site, object) {
  const flat = (site?.objects ?? []).filter((entry) => entry.kind === "path" && !shapesGround(entry));
  const rank = flat.findIndex((entry) => entry.id === object.id);
  return rank < 0 ? 0 : (0.015 * rank) / flat.length;
}

/**
 * An area of ground in its own frame: its cover draped over the ground below it, or, with a height
 * or slope of its own, its own surface held by a wall or a bank. Water gets a stone rim.
 */
function area(group, object, look, site) {
  const outline = areaOutline(object);
  if (outline.length < 3) return;
  const kind = object.material ?? "paving";
  const both = { side: THREE.DoubleSide };
  // What follows the ground is drawn fine enough to follow it: on free terrain, and where it crosses
  // an area of its own height (a raised level, a hollow); else a corner in a hollow would pull the
  // whole area down under the ground
  const terrain = terrainOf(site);
  const steps = shapesGround(object) ? [] : terrain.levels.map(({ area: other }) => other)
    .filter((other) => boxesMeet(worldBox(object), worldBox(other)) && overlap(worldOutline(object), worldOutline(other)));
  const fine = terrain.fineAt ? (x, z) => terrain.fineAt(...toWorld(object, x, z)) : terrain.fine || (steps.length ? 1.5 : 0);
  // Where the ground steps at such an area's edge, the cover is cut so it does not slant across the step
  const cuts = steps.map((other) => areaOutline(other).map((point) => toLocal(object, ...toWorld(other, ...point))));
  // The group stands at the ground's height at the area's centre
  const origin = heightAt(site, object.x ?? 0, object.z ?? 0) + (object.base ?? 0);
  const below = (point) => groundBelow(site, object, ...toWorld(object, ...point)) - origin;
  const wells = wellsIn(site, object, outline);
  if (shapesGround(object)) {
    const top = (point) => areaSurface(site, object, ...toWorld(object, ...point)) - origin + 0.02;
    group.add(sheet(outline, top, areaMaterial(kind, look), { cast: false }, (object.slope ?? null) === null ? fine : 0, [], wells));
    if ((object.edge ?? "none") === "embankment") {
      const outer = offsetOutline(outline, bankReach(site, object, outline));
      group.add(band(outline, top, outer, (point) => below(point) + 0.02, areaMaterial(site?.ground ?? "lawn", look, both), { cast: false }, fine));
    } else {
      const [color, pattern] = WALLS[object.edge ?? "none"] ?? WALLS.none;
      group.add(band(outline, top, outline, (point) => below(point) - 0.05, look.snow ? material("#b9c0c7", both) : surfaceMaterial(color, pattern, both), undefined, fine));
    }
    return;
  }
  const lift = coverLift(kind) + layerLift(site, object);
  const top = (point) => below(point) + lift;
  if (kind === "water") {
    const rim = offsetOutline(outline, 0.2);
    const stone = material(look.snow ? "#d7dde3" : "#a8a39a", both);
    group.add(sheet(rim, (point) => below(point) + 0.1, stone, { cast: false }, fine));
    group.add(band(rim, (point) => below(point) + 0.1, rim, (point) => below(point) - 0.02, stone, { cast: false }, fine));
  }
  group.add(sheet(outline, top, areaMaterial(kind, look, terrain.fine ? { flatShading: false } : {}), { cast: false }, fine, cuts, wells));
  // Its edge in short pieces where it runs across a well
  group.add(band(outline, top, outline, (point) => below(point) - 0.02, areaMaterial(kind, look, both), { cast: false }, wells.length ? 0.1 : fine, wells));
}

/** A path or area: a strip along its points as a line, laid on the ground metre by metre, else an area by its shape. */
function path(object, look, site) {
  const group = new THREE.Group();
  const points = object.points ?? [];
  const shape = object.shape ?? (points.length >= 2 ? "line" : "rectangle");
  if (shape !== "line") {
    area(group, { ...object, shape }, look, site);
    return result(group, 0.5);
  }
  const mat = areaMaterial(object.material ?? "paving", look);
  const width = object.width ?? 2;
  const thick = coverLift(object.material ?? "paving") + layerLift(site, object);
  const origin = heightAt(site, object.x ?? 0, object.z ?? 0) + (object.base ?? 0);
  const onGround = (x, z) => v3(x, heightAt(site, ...toWorld(object, x, z)) - origin, z);
  points.forEach(([x, z], index) => {
    group.add(disc(width, width, thick, mat, onGround(x, z).y).translateX(x).translateZ(z));
    const next = points[index + 1];
    if (!next) return;
    const parts = Math.max(1, Math.ceil(Math.hypot(next[0] - x, next[1] - z)));
    for (let part = 0; part < parts; part++) {
      const from = onGround(x + ((next[0] - x) * part) / parts, z + ((next[1] - z) * part) / parts);
      const to = onGround(x + ((next[0] - x) * (part + 1)) / parts, z + ((next[1] - z) * (part + 1)) / parts);
      const middle = from.clone().lerp(to, 0.5);
      // A little longer than its piece, so the pieces close where the ground bends
      const strip = box(width, thick, from.distanceTo(to) + 0.06, mat, middle.x, middle.y, middle.z, { cast: false });
      strip.lookAt(to.x, to.y + thick / 2, to.z);
      group.add(strip);
    }
  });
  return result(group, 0.5);
}

/** Steps or a ramp between the ground at its front end and at its back end (or as high as its rise says). */
function stairs(object, look, site) {
  const group = new THREE.Group();
  const w = object.width ?? 1.2;
  const d = object.depth ?? 2;
  const origin = heightAt(site, object.x ?? 0, object.z ?? 0) + (object.base ?? 0);
  const groundAt = (z) => heightAt(site, ...toWorld(object, 0, z)) - origin;
  // Just beyond its ends, where the levels it joins lie
  const front = groundAt(d / 2 + 0.05);
  const back = (object.rise ?? null) !== null ? front + object.rise : groundAt(-d / 2 - 0.05);
  const rise = back - front;
  const low = Math.min(front, back) - 0.3;
  const mat = areaMaterial(object.material ?? "stone", look, { side: THREE.DoubleSide });
  if ((object.form ?? "steps") === "ramp" || Math.abs(rise) < 0.08) {
    const corner = (x, y, z) => v3((x * w) / 2, y, (z * d) / 2);
    group.add(polygons([
      [corner(-1, front, 1), corner(1, front, 1), corner(1, back, -1), corner(-1, back, -1)],
      [corner(-1, low, 1), corner(-1, front, 1), corner(-1, back, -1), corner(-1, low, -1)],
      [corner(1, low, -1), corner(1, back, -1), corner(1, front, 1), corner(1, low, 1)],
      [corner(-1, low, -1), corner(-1, back, -1), corner(1, back, -1), corner(1, low, -1)],
      [corner(1, low, 1), corner(1, front, 1), corner(-1, front, 1), corner(-1, low, 1)],
    ], mat));
  } else {
    // Steps of about 17 cm, from the front end to the back end
    const count = Math.max(1, Math.round(Math.abs(rise) / 0.17));
    const tread = d / count;
    const step = rise / count;
    for (let index = 0; index < count; index++) {
      const top = front + step * (rise > 0 ? index + 1 : index);
      group.add(box(w, top - low, tread, mat, 0, low, d / 2 - (index + 0.5) * tread));
    }
  }
  const rails = { none: [], left: [-1], right: [1], both: [-1, 1] }[object.railing ?? "none"] ?? [];
  const metal = material("#3a3f45");
  for (const side of rails) {
    const x = (side * w) / 2 - side * 0.04;
    const rail = box(0.05, 0.05, Math.hypot(d, rise), metal, x, (front + back) / 2 + 0.9, 0);
    rail.rotation.x = Math.atan2(rise, d);
    group.add(rail, box(0.05, 0.95, 0.05, metal, x, front, d / 2 - 0.05), box(0.05, 0.95, 0.05, metal, x, back, -d / 2 + 0.05));
  }
  return result(group, Math.max(front, back) + 1.5);
}

/** A street: carriageway with its centre line, sidewalks with kerbs. */
function street(object, look) {
  const group = new THREE.Group();
  const length = object.width ?? 34;
  const w = object.depth ?? 6;
  const kind = object.surface ?? "asphalt";
  group.add(box(length, 0.05, w, areaMaterial(kind, look), 0, 0, 0, { cast: false }));
  const markings = object.markings ?? "dashed";
  if (markings !== "none" && !look.snow && kind !== "gravel") {
    const white = material("#e8e9ea");
    if (markings === "solid") {
      group.add(box(length - 0.4, 0.012, 0.12, white, 0, 0.05, 0, { cast: false }));
    } else {
      const count = Math.max(1, Math.floor(length / 9));
      for (let i = 0; i < count; i++) group.add(box(3, 0.012, 0.12, white, -length / 2 + (length / count) * (i + 0.5), 0.05, 0, { cast: false }));
    }
  }
  const sidewalk = object.sidewalk_width ?? 1.5;
  const sides = { none: [], back: [-1], front: [1], both: [-1, 1] }[object.sidewalks ?? "back"] ?? [];
  for (const side of sides) {
    group.add(box(length, 0.14, sidewalk, areaMaterial("stone", look), 0, 0, side * (w / 2 + sidewalk / 2), { cast: false }));
    group.add(box(length, 0.16, 0.14, material(look.snow ? "#d7dde3" : "#b5b8bc"), 0, 0, side * (w / 2 + 0.07), { cast: false }));
  }
  return result(group, 0.5);
}

function consumer(object) {
  const group = new THREE.Group();
  if (object.figure === "tank") {
    const tank = mesh(new THREE.CylinderGeometry(0.35, 0.35, 1.6, 14), material("#cfd5dc", { roughness: 0.5 }));
    tank.position.y = 0.8;
    group.add(tank);
  } else if (object.figure === "heat_pump") {
    // An outdoor unit on two feet: a light case, the fan's grille at its front
    const [w, d] = [object.width ?? 1, object.depth ?? 0.4];
    for (const x of [-w * 0.35, w * 0.35]) group.add(box(0.08, 0.12, d, material("#4a4f56"), x, 0, 0));
    group.add(box(w, 0.85, d, material("#e7e9ec", { roughness: 0.6 }), 0, 0.12, 0));
    const grille = mesh(new THREE.CircleGeometry(Math.min(w, 0.85) * 0.36, 24), material("#2b3036", { side: THREE.DoubleSide }), { cast: false });
    grille.position.set(-w * 0.12, 0.12 + 0.425, d / 2 + 0.005);
    group.add(grille);
    const hub = mesh(new THREE.CircleGeometry(0.05, 12), material("#9aa0a8"), { cast: false });
    hub.position.set(-w * 0.12, 0.12 + 0.425, d / 2 + 0.008);
    group.add(hub);
  } else {
    group.add(box(object.width * 0.8, 0.7, object.depth * 0.8, material("#7b8794")));
  }
  return result(group, 2);
}

const BUILDERS = { building, garage, carport, balcony, awning, fence, wallbox, battery, grid, inverter, tree, obstacle, path, street, stairs, consumer };
const UP = new THREE.Vector3(0, 1, 0);
// These lie on the ground and follow its slope; everything else stands upright
const LYING = new Set(["street", "fence"]);
// Upright objects that get a foundation down to the ground on a slope
const FOUNDED = new Set(["building", "garage", "carport", "obstacle"]);

/** Whether a path's shape comes from its points (a polygon or a line) instead of its width and depth. */
export function pointed(object) {
  return object.kind === "path" && (shapeOf(object) === "polygon" || isLine(object));
}

/** Footprint of an object for routing lines and labels: width and depth (a tree's crown, a winding path's extent). */
export function footprint(object) {
  if (object.kind === "tree") return { width: object.crown_diameter ?? 4, depth: object.crown_diameter ?? 4 };
  const [width, depth] = SIZES[object.kind] ?? [1, 1];
  const points = pointed(object) ? object.points ?? [] : [];
  if (points.length >= 2) {
    // A line is as wide as the path itself beyond its points
    const reach = (axis) => 2 * Math.max(...points.map((point) => Math.abs(point[axis]))) + (object.shape === "polygon" ? 0 : object.width ?? width);
    return { width: reach(0), depth: reach(1) };
  }
  return { width: object.width ?? width, depth: object.depth ?? depth };
}

// Sizes of an object the backend has not filled in yet (a proposal or a new object until its check)
const SIZES = {
  building: [10, 8], garage: [6.5, 6.5], carport: [6, 5.5], balcony: [3, 1.5], awning: [4, 3], fence: [6, 0.1], battery: [0.8, 0.5], wallbox: [0.5, 0.3],
  grid: [0.5, 0.35], inverter: [0.45, 0.2], consumer: [0.8, 0.8], obstacle: [4, 4], path: [2, 6], street: [34, 6], stairs: [1.2, 2],
};

/** A path's shape; before shapes were told a path with points was a line. */
const shapeOf = (object) => object.shape ?? ((object.points?.length ?? 0) >= 2 ? "line" : "rectangle");
const isLine = (object) => shapeOf(object) === "line";

/** How far a slope (percent, falling towards a direction) has fallen at a place from its origin. */
function fall(slope, direction, x, z) {
  const turn = direction * RAD;
  return (slope / 100) * (-Math.sin(turn) * x + Math.cos(turn) * z);
}

/** A place of the plot in an object's own frame, and back. */
function toLocal(object, x, z) {
  const turn = (object.rotation ?? 0) * RAD;
  const dx = x - (object.x ?? 0);
  const dz = z - (object.z ?? 0);
  return [dx * Math.cos(turn) + dz * Math.sin(turn), -dx * Math.sin(turn) + dz * Math.cos(turn)];
}

function worldOutline(object) {
  return areaOutline(object).map((point) => toWorld(object, ...point)).map(([x, z]) => ({ x, z }));
}

/** The box an object's outline covers on the plot: [minX, minZ, maxX, maxZ]. */
function worldBox(object) {
  const points = areaOutline(object).map(([x, z]) => toWorld(object, x, z));
  return [Math.min(...points.map((q) => q[0])), Math.min(...points.map((q) => q[1])), Math.max(...points.map((q) => q[0])), Math.max(...points.map((q) => q[1]))];
}

function boxesMeet(a, b) {
  return a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
}

function toWorld(object, x, z) {
  const turn = (object.rotation ?? 0) * RAD;
  return [(object.x ?? 0) + x * Math.cos(turn) - z * Math.sin(turn), (object.z ?? 0) + x * Math.sin(turn) + z * Math.cos(turn)];
}

/** Whether an area changes the ground's height or slope instead of only covering it (as Path.shapes_ground in config/site.py). */
export function shapesGround(object) {
  return object.kind === "path" && !isLine(object) && ((object.height ?? 0) !== 0 || (object.slope ?? null) !== null);
}

/** What covers the ground at a place: the topmost area there, else the plot's own cover (as Ground.cover in config/site.py). */
export function coverAt(site, x, z) {
  let cover = site?.ground ?? "lawn";
  for (const object of site?.objects ?? []) {
    if (object.kind === "path" && holds(object, x, z)) cover = object.material ?? "paving";
  }
  return cover;
}

/** Whether a place of the plot lies on an area (as Path.holds). */
function holds(object, x, z) {
  const shape = object.shape ?? "rectangle";
  const [lx, lz] = toLocal(object, x, z);
  if (shape === "rectangle") return Math.abs(lx) <= (object.width ?? 2) / 2 && Math.abs(lz) <= (object.depth ?? 6) / 2;
  if (shape === "ellipse") return ((2 * lx) / (object.width ?? 2)) ** 2 + ((2 * lz) / (object.depth ?? 6)) ** 2 <= 1;
  return shape === "polygon" && inside((object.points ?? []).map(([px, pz]) => ({ x: px, z: pz })), lx, lz);
}

/** The solution of a system of linear equations (Gauss with pivoting); null when it has none of its own. */
function solve(matrix, values) {
  const size = values.length;
  const rows = matrix.map((row, index) => [...row, values[index]]);
  for (let column = 0; column < size; column++) {
    let pivot = column;
    for (let row = column + 1; row < size; row++) if (Math.abs(rows[row][column]) > Math.abs(rows[pivot][column])) pivot = row;
    if (Math.abs(rows[pivot][column]) < 1e-9) return null;
    [rows[column], rows[pivot]] = [rows[pivot], rows[column]];
    for (let row = column + 1; row < size; row++) {
      const factor = rows[row][column] / rows[column][column];
      for (let at = column; at <= size; at++) rows[row][at] -= factor * rows[column][at];
    }
  }
  const solution = new Array(size).fill(0);
  for (let row = size - 1; row >= 0; row--) {
    let rest = rows[row][size];
    for (let at = row + 1; at < size; at++) rest -= rows[row][at] * solution[at];
    solution[row] = rest / rows[row][row];
  }
  return solution;
}

/** The thin plate's kernel: how a point bends the surface at a distance. */
const plate = (distance) => (distance > 1e-9 ? distance * distance * Math.log(distance) : 0);

/**
 * A smooth surface through points [x, z, value], the same as smooth_surface in config/site.py: one
 * point gives its value everywhere, two a slope along their line, three or more a thin-plate spline;
 * points in one line count by their nearness instead.
 */
function smoothSurface(points) {
  if (!points.length) return () => 0;
  if (points.length === 1) return () => points[0][2];
  if (points.length === 2) {
    const [[ax, az, a], [bx, bz, b]] = points;
    const span = (bx - ax) ** 2 + (bz - az) ** 2;
    return (x, z) => a + ((b - a) * ((x - ax) * (bx - ax) + (z - az) * (bz - az))) / span;
  }
  const matrix = [
    ...points.map(([px, pz]) => [...points.map(([qx, qz]) => plate(Math.hypot(px - qx, pz - qz))), 1, px, pz]),
    [...points.map(() => 1), 0, 0, 0],
    [...points.map(([px]) => px), 0, 0, 0],
    [...points.map(([, pz]) => pz), 0, 0, 0],
  ];
  const solution = solve(matrix, [...points.map(([, , value]) => value), 0, 0, 0]);
  if (!solution) {
    return (x, z) => {
      const weights = points.map(([px, pz]) => 1 / Math.max((x - px) ** 2 + (z - pz) ** 2, 1e-9));
      return weights.reduce((sum, weight, index) => sum + weight * points[index][2], 0) / weights.reduce((sum, weight) => sum + weight, 0);
    };
  }
  const [level, alongX, alongZ] = solution.slice(points.length);
  return (x, z) => points.reduce((sum, [px, pz], index) => sum + solution[index] * plate(Math.hypot(x - px, z - pz)), level + alongX * x + alongZ * z);
}

// Height lines are known every so many metres along them, at most this many places in all (as in config/site.py)
const LINE_STEP = 1;
// How small the pieces of the ground are drawn near height lines
const LINE_FINE = 0.4;
// How far from a height line its ground is drawn that fine, in metres
const LINE_REACH = 1.5;
const MAX_SAMPLES = 1500;

/** Places [x, z, height] of known height along the height lines, as _line_samples in config/site.py. */
function lineSamples(lines) {
  let length = 0;
  for (const line of lines) for (let i = 1; i < line.points.length; i++) length += Math.hypot(line.points[i][0] - line.points[i - 1][0], line.points[i][1] - line.points[i - 1][1]);
  const step = Math.max(LINE_STEP, length / MAX_SAMPLES);
  const samples = [];
  for (const line of lines) {
    const height = line.height ?? 0;
    for (let i = 1; i < line.points.length; i++) {
      const [[ax, az], [bx, bz]] = [line.points[i - 1], line.points[i]];
      const parts = Math.max(1, Math.ceil(Math.hypot(bx - ax, bz - az) / step));
      for (let k = 0; k < parts; k++) samples.push([ax + ((bx - ax) * k) / parts, az + ((bz - az) * k) / parts, height]);
    }
    const last = line.points[line.points.length - 1];
    samples.push([last[0], last[1], height]);
  }
  return samples;
}

/** Centre and squared radius of the circle through three places; null when they lie in one line. */
function circumcircle(a, b, c) {
  const d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]));
  if (Math.abs(d) < 1e-12) return null;
  const [sa, sb, sc] = [a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2];
  const x = (sa * (b[1] - c[1]) + sb * (c[1] - a[1]) + sc * (a[1] - b[1])) / d;
  const z = (sa * (c[0] - b[0]) + sb * (a[0] - c[0]) + sc * (b[0] - a[0])) / d;
  return [x, z, (a[0] - x) ** 2 + (a[1] - z) ** 2];
}

/** Triangles over places [x, z], none with another place inside its circle (Bowyer-Watson), as delaunay in config/site.py. */
export function delaunay(places) {
  if (places.length < 3) return [];
  const xs = places.map((p) => p[0]);
  const zs = places.map((p) => p[1]);
  const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs), 1) * 20;
  const [mx, mz] = [(Math.max(...xs) + Math.min(...xs)) / 2, (Math.max(...zs) + Math.min(...zs)) / 2];
  const every = [...places, [mx - span, mz - span], [mx + span, mz - span], [mx, mz + span]];
  const count = places.length;
  let triangles = [{ corners: [count, count + 1, count + 2], circle: circumcircle(every[count], every[count + 1], every[count + 2]) }];
  for (let index = 0; index < count; index++) {
    const [x, z] = every[index];
    const bad = new Set(triangles.filter((t) => t.circle && (x - t.circle[0]) ** 2 + (z - t.circle[1]) ** 2 < t.circle[2] - 1e-9));
    const edges = new Map();
    for (const { corners: [a, b, c] } of bad) {
      for (const [p, q] of [[a, b], [b, c], [c, a]]) {
        const key = p < q ? `${p}|${q}` : `${q}|${p}`;
        edges.set(key, (edges.get(key) ?? 0) + 1);
      }
    }
    triangles = triangles.filter((t) => !bad.has(t));
    for (const [key, seen] of edges) {
      if (seen !== 1) continue;
      const [a, b] = key.split("|").map(Number);
      triangles.push({ corners: [a, b, index], circle: circumcircle(every[a], every[b], every[index]) });
    }
  }
  return triangles.filter((t) => t.circle && Math.max(...t.corners) < count).map((t) => t.corners);
}

/**
 * A surface straight between points [x, z, value]: flat triangles between neighbours, the same as
 * linear_surface in config/site.py. Beyond the outermost points the value of the nearest edge.
 */
function linearSurface(points) {
  const unique = new Map();
  for (const [x, z, value] of points) {
    const key = `${Math.round(x * 1e6)}|${Math.round(z * 1e6)}`;
    if (!unique.has(key)) unique.set(key, [x, z, value]);
  }
  const list = [...unique.values()];
  const triangles = delaunay(list.map(([x, z]) => [x, z]));
  if (!triangles.length) return smoothSurface(list);
  const seen = new Map();
  for (const [a, b, c] of triangles) {
    for (const [p, q] of [[a, b], [b, c], [c, a]]) {
      const key = p < q ? `${p}|${q}` : `${q}|${p}`;
      seen.set(key, (seen.get(key) ?? 0) + 1);
    }
  }
  const hull = [...seen].filter(([, times]) => times === 1).map(([key]) => key.split("|").map(Number));
  // A grid of cells, each with the triangles reaching into it, so a place finds its triangle fast
  const minX = Math.min(...list.map((p) => p[0]));
  const minZ = Math.min(...list.map((p) => p[1]));
  const size = Math.max(Math.sqrt(((Math.max(...list.map((p) => p[0])) - minX) * (Math.max(...list.map((p) => p[1])) - minZ)) / triangles.length) * 2, 0.5);
  const cells = new Map();
  triangles.forEach(([a, b, c], index) => {
    const corners = [list[a], list[b], list[c]];
    const [x0, x1] = [Math.floor((Math.min(...corners.map((p) => p[0])) - minX) / size), Math.floor((Math.max(...corners.map((p) => p[0])) - minX) / size)];
    const [z0, z1] = [Math.floor((Math.min(...corners.map((p) => p[1])) - minZ) / size), Math.floor((Math.max(...corners.map((p) => p[1])) - minZ) / size)];
    for (let i = x0; i <= x1; i++) for (let k = z0; k <= z1; k++) {
      const key = `${i}|${k}`;
      if (!cells.has(key)) cells.set(key, []);
      cells.get(key).push(index);
    }
  });
  return (x, z) => {
    for (const index of cells.get(`${Math.floor((x - minX) / size)}|${Math.floor((z - minZ) / size)}`) ?? []) {
      const [a, b, c] = triangles[index];
      const [[ax, az, va], [bx, bz, vb], [cx, cz, vc]] = [list[a], list[b], list[c]];
      const det = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz);
      const u = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / det;
      const v = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / det;
      if (u >= -1e-9 && v >= -1e-9 && u + v <= 1 + 1e-9) return u * va + v * vb + (1 - u - v) * vc;
    }
    // Beyond the known places: the value at the nearest place of the outer edge
    let best = Infinity;
    let nearest = 0;
    for (const [a, b] of hull) {
      const [[ax, az, va], [bx, bz, vb]] = [list[a], list[b]];
      const length = (bx - ax) ** 2 + (bz - az) ** 2;
      const t = Math.min(Math.max(((x - ax) * (bx - ax) + (z - az) * (bz - az)) / length, 0), 1);
      const distance = (x - ax - t * (bx - ax)) ** 2 + (z - az - t * (bz - az)) ** 2;
      if (distance < best) [best, nearest] = [distance, va + t * (vb - va)];
    }
    return nearest;
  };
}

const terrains = new WeakMap();
/**
 * The ground of a site (as Ground in config/site.py): its even slope, its free form through the
 * height points, and the areas shaping it in order, each with the height its own is measured from.
 * fine: how small the pieces of the ground are drawn where it is not even (0: it is).
 */
function terrainOf(site) {
  if (!site) return { slope: 0, direction: 0, levels: [], free: null, fine: 0 };
  let terrain = terrains.get(site);
  if (!terrain) {
    terrain = { slope: site.terrain?.slope ?? 0, direction: site.terrain?.direction ?? 0, levels: [], free: null, fine: 0 };
    const points = site.terrain?.points ?? [];
    const lines = (site.terrain?.lines ?? []).filter((line) => (line.points ?? []).length >= 2);
    const known = [...points.map((point) => [point.x, point.z, point.height ?? 0]), ...lineSamples(lines)];
    if (known.length) {
      // The height points and lines bend the even slope: the surface runs through what each lies above or below it
      const lifted = known.map(([x, z, height]) => [x, z, height + fall(terrain.slope, terrain.direction, x, z)]);
      terrain.free = lines.length || site.terrain?.form === "linear" ? linearSurface(lifted) : smoothSurface(lifted);
    }
    if (known.length >= 3) {
      const bounds = siteBounds(site);
      terrain.fine = Math.min(Math.max(Math.sqrt(((bounds.maxX - bounds.minX) * (bounds.maxZ - bounds.minZ)) / 2500), 1), 3);
      if (lines.length) {
        // A bank of a metre or two needs finer pieces, but only near the lines
        const segments = lines.flatMap((line) => line.points.slice(1).map((point, index) => [line.points[index], point]));
        const coarse = terrain.fine;
        terrain.fineAt = (x, z) => (segments.some(([[ax, az], [bx, bz]]) => {
          const length = (bx - ax) ** 2 + (bz - az) ** 2 || 1e-9;
          const t = Math.min(Math.max(((x - ax) * (bx - ax) + (z - az) * (bz - az)) / length, 0), 1);
          return (x - ax - t * (bx - ax)) ** 2 + (z - az - t * (bz - az)) ** 2 < LINE_REACH ** 2;
        }) ? LINE_FINE : coarse);
      }
    }
    for (const object of site.objects ?? []) {
      if (shapesGround(object)) terrain.levels.push({ area: object, reference: heightWith(terrain, terrain.levels.length, object.x ?? 0, object.z ?? 0) });
    }
    terrains.set(site, terrain);
  }
  return terrain;
}

/** The ground's height from the general slope and the first areas of a terrain. */
function heightWith(terrain, count, x, z) {
  let height = (terrain.free ? terrain.free(x, z) : 0) - fall(terrain.slope, terrain.direction, x, z);
  for (let index = 0; index < count; index++) {
    const { area: level, reference } = terrain.levels[index];
    if (!holds(level, x, z)) continue;
    // Without a slope of its own it lies as the ground below it does, only higher or lower
    if ((level.slope ?? null) === null) height += level.height ?? 0;
    else height = reference + (level.height ?? 0) - fall(level.slope, level.direction ?? 0, x - (level.x ?? 0), z - (level.z ?? 0));
  }
  return height;
}

const levelOf = (terrain, object) => terrain.levels.findIndex((level) => level.area.id === object.id);

/** Height of the ground at a place over the plot's centre: the general slope, shaped by the areas (as ground_height in config/site.py). */
export function heightAt(site, x, z) {
  const terrain = terrainOf(site);
  return heightWith(terrain, terrain.levels.length, x, z);
}

/** Height of the ground an area lies on at a place: without the area itself and what lies on it. */
export function groundBelow(site, object, x, z) {
  const terrain = terrainOf(site);
  const index = levelOf(terrain, object);
  return heightWith(terrain, index < 0 ? terrain.levels.length : index, x, z);
}

/** Height of a shaping area's own surface at a place, also just beyond its edge. */
function areaSurface(site, object, x, z) {
  const terrain = terrainOf(site);
  const index = levelOf(terrain, object);
  if (index < 0) return heightAt(site, x, z);
  const { area: level, reference } = terrain.levels[index];
  if ((level.slope ?? null) === null) return heightWith(terrain, index, x, z) + (level.height ?? 0);
  return reference + (level.height ?? 0) - fall(level.slope, level.direction ?? 0, x - (level.x ?? 0), z - (level.z ?? 0));
}

/** Whether the ground is one even plane: no free form and no area with a height or slope of its own. */
export function evenGround(site) {
  const terrain = terrainOf(site);
  return !terrain.fine && !terrain.levels.length;
}

/** The ground's normal at a place (of the even slope without one): straight up on level ground. */
export function groundNormal(site, x = null, z = null) {
  const terrain = terrainOf(site);
  let { slope, direction } = terrain;
  if (x !== null) {
    // The topmost area there with a slope of its own decides
    let own = false;
    for (let index = terrain.levels.length - 1; index >= 0 && !own; index--) {
      const level = terrain.levels[index].area;
      if ((level.slope ?? null) !== null && holds(level, x, z)) {
        ({ slope, direction = 0 } = level);
        own = true;
      }
    }
    if (!own && terrain.free) {
      // Free terrain: how the smooth ground rises around the place
      const height = (px, pz) => heightWith(terrain, 0, px, pz);
      return new THREE.Vector3(height(x - 0.25, z) - height(x + 0.25, z), 0.5, height(x, z - 0.25) - height(x, z + 0.25)).normalize();
    }
  }
  const turn = direction * RAD;
  return new THREE.Vector3((-slope / 100) * Math.sin(turn), 1, (slope / 100) * Math.cos(turn)).normalize();
}

/** The plot's corners in order, each with the border along the edge to the next (as plot_outline in config/site.py). */
export function plotCorners(site) {
  if (site?.outline?.length >= 3) return site.outline.map((corner) => ({ border: "hedge", border_height: 0.8, ...corner }));
  const w = (site?.width ?? 30) / 2;
  const d = (site?.depth ?? 24) / 2;
  const sides = site?.borders ?? {};
  const side = (name, fallback) => ({ border: sides[name]?.style ?? fallback, border_height: sides[name]?.height ?? 0.8 });
  return [
    { x: -w, z: -d, ...side("back", "hedge") }, { x: w, z: -d, ...side("right", "hedge") },
    { x: w, z: d, ...side("front", "none") }, { x: -w, z: d, ...side("left", "hedge") },
  ];
}

/** The corners of an object's footprint on the ground, turned as the object is. */
export function footprintCorners(object, at = {}) {
  const { width, depth } = footprint(object);
  const angle = -(at.rotation ?? object.rotation ?? 0) * RAD;
  const cx = at.x ?? object.x ?? 0;
  const cz = at.z ?? object.z ?? 0;
  return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sz]) => {
    const x = (sx * width) / 2;
    const z = (sz * depth) / 2;
    return [cx + x * Math.cos(angle) + z * Math.sin(angle), cz - x * Math.sin(angle) + z * Math.cos(angle)];
  });
}

function inside(corners, x, z) {
  let within = false;
  for (let i = 0, j = corners.length - 1; i < corners.length; j = i++) {
    const a = corners[i];
    const b = corners[j];
    if ((a.z > z) !== (b.z > z) && x < ((b.x - a.x) * (z - a.z)) / (b.z - a.z) + a.x) within = !within;
  }
  return within;
}

/** What the scene spans: the plot and every object around it (street, neighbours), and whether any stands outside the plot. */
export function siteBounds(site) {
  const corners = plotCorners(site);
  const xs = corners.map((corner) => corner.x);
  const zs = corners.map((corner) => corner.z);
  let outside = false;
  for (const object of site?.objects ?? []) {
    if (inside(corners, object.x ?? 0, object.z ?? 0)) continue;
    outside = true;
    for (const [x, z] of footprintCorners(object)) {
      xs.push(x);
      zs.push(z);
    }
  }
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs), outside };
}

/** Put an object's group at its place: on the ground at its height, turned, lying objects tilted with the slope. */
export function placeObject(group, object, site, at = {}) {
  const x = at.x ?? object.x ?? 0;
  const z = at.z ?? object.z ?? 0;
  group.position.set(x, heightAt(site, x, z) + (object.base ?? 0), z);
  const yaw = new THREE.Quaternion().setFromAxisAngle(UP, -(at.rotation ?? object.rotation ?? 0) * RAD);
  // Areas, paths and stairs are laid on the ground piece by piece; streets and fences tilt as a whole
  if (LYING.has(object.kind)) group.quaternion.setFromUnitVectors(UP, groundNormal(site, x, z)).multiply(yaw);
  else group.quaternion.copy(yaw);
}

/** The group of an object, placed on the ground and turned in the scene. */
export function buildObject(raw, look, site) {
  const [width, depth] = SIZES[raw.kind] ?? [1, 1];
  const object = { width, depth, ...(raw.kind === "obstacle" ? { height: 3 } : {}), ...raw };
  const group = (BUILDERS[object.kind] ?? consumer)(object, look, site);
  if (FOUNDED.has(object.kind)) {
    // On a slope the object stands level at its centre's height: a foundation fills what the ground falls below it
    const centre = heightAt(site, object.x ?? 0, object.z ?? 0);
    const drop = Math.max(...footprintCorners(object).map(([x, z]) => centre - heightAt(site, x, z)));
    if (drop > 0.02) group.add(box(object.width, drop + 0.05, object.depth, material("#6b6560"), 0, -drop - 0.05, 0));
  }
  placeObject(group, object, site);
  group.userData.id = object.id;
  group.traverse((child) => { child.userData.objectId = object.id; });
  return group;
}

/** Whether an edge of one closed outline of {x, z} corners crosses an edge of another. */
function crosses(a, b) {
  const side = (p, q, r) => (q.x - p.x) * (r.z - p.z) - (q.z - p.z) * (r.x - p.x);
  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      const [p, q, r, t] = [a[i], a[(i + 1) % a.length], b[j], b[(j + 1) % b.length]];
      if (side(p, q, r) * side(p, q, t) < 0 && side(r, t, p) * side(r, t, q) < 0) return true;
    }
  }
  return false;
}

/** Whether two outlines touch: their edges cross, or one lies in the other. */
const overlap = (a, b) => crosses(a, b) || inside(b, a[0].x, a[0].z) || inside(a, b[0].x, b[0].z);

/**
 * Where the ground is cut out for an area with its own height: outlines on the plot's map. A hollow
 * needs it, and a raised area gets it too; areas across the plot's edge or across another one lie on the ground instead.
 */
function groundHoles(site, corners, more) {
  const holes = [];
  for (const object of site.objects ?? []) {
    if (!shapesGround(object)) continue;
    let outline = areaOutline(object);
    if (outline.length < 3) continue;
    if (object.edge === "embankment") outline = offsetOutline(outline, bankReach(site, object, outline));
    const points = outline.map((point) => toWorld(object, ...point)).map(([x, z]) => ({ x, z }));
    // In the plot as a whole, or outside it as a whole
    const within = points.every((point) => inside(corners, point.x, point.z)) && !crosses(points, corners) && !inside(points, corners[0].x, corners[0].z);
    if (!within && overlap(points, corners)) continue;
    if (holes.some((hole) => overlap(hole.points, points))) continue;
    holes.push({ points, within });
  }
  for (const outline of more) {
    const points = outline.map(([x, z]) => ({ x, z }));
    const within = points.every((point) => inside(corners, point.x, point.z));
    if (!within && overlap(points, corners)) continue;
    // In a hollow there is no ground left to cut
    if (!holes.some((hole) => overlap(hole.points, points))) holes.push({ points, within });
  }
  return holes;
}

/** A solid over an outline of [x, z] points, with holes cut out: its top and bottom at the heights the functions give. */
function prism(points, top, bottom, mat, options, holes = [], fine = 0) {
  const { vertices: all, triangles, contour } = triangulate(points, holes, fine);
  const positions = [];
  const at = ([x, z], height) => [x, height(x, z), z];
  for (const [a, b, c] of triangles) positions.push(...at(all[a], top), ...at(all[b], top), ...at(all[c], top));
  const surface = positions.length;
  contour.forEach((point, index) => {
    const next = contour[(index + 1) % contour.length];
    positions.push(...at(point, top), ...at(next, top), ...at(next, bottom), ...at(point, top), ...at(next, bottom), ...at(point, bottom));
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.computeVertexNormals();
  if (fine) smoothNormals(geometry, surface / 3);
  return mesh(geometry, mat, options);
}

/**
 * Normals shared by the triangles meeting at a place, for the first so many corners of a geometry
 * (a ground drawn in small pieces): its folds then shade softly instead of in the pieces' teeth.
 */
function smoothNormals(geometry, count) {
  const position = geometry.getAttribute("position");
  const normal = geometry.getAttribute("normal");
  const sums = new Map();
  const key = (i) => `${Math.round(position.getX(i) * 1000)}|${Math.round(position.getZ(i) * 1000)}`;
  for (let i = 0; i < count; i++) {
    const sum = sums.get(key(i)) ?? [0, 0, 0];
    sum[0] += normal.getX(i);
    sum[1] += normal.getY(i);
    sum[2] += normal.getZ(i);
    sums.set(key(i), sum);
  }
  for (let i = 0; i < count; i++) {
    const [x, y, z] = sums.get(key(i));
    const size = Math.hypot(x, y, z) || 1;
    normal.setXYZ(i, x / size, y / size, z / size);
  }
  normal.needsUpdate = true;
}

/**
 * The ground: the plot by its outline on a dark base, following the general slope, with the borders
 * along its edges. The base reaches under everything around the plot; with nothing there the plot
 * stands raised on it. Areas with a height of their own are cut out and draw themselves.
 */
export function buildGround(site, look, open = []) {
  const group = new THREE.Group();
  const corners = plotCorners(site);
  const terrain = terrainOf(site);
  const height = (x, z) => heightWith(terrain, 0, x, z);
  const bounds = siteBounds(site);
  const step = bounds.outside ? 0.03 : 0.35;
  const margin = 1.5;
  const base = [
    [bounds.minX - margin, bounds.minZ - margin], [bounds.maxX + margin, bounds.minZ - margin],
    [bounds.maxX + margin, bounds.maxZ + margin], [bounds.minX - margin, bounds.maxZ + margin],
  ];
  const { fine } = terrain;
  // The base's flat underside lies below the lowest ground: on free terrain that may be anywhere
  const probes = [...base];
  if (fine) {
    for (let x = base[0][0]; x <= base[1][0]; x += 2) for (let z = base[0][1]; z <= base[2][1]; z += 2) probes.push([x, z]);
  }
  const low = Math.min(...probes.map(([x, z]) => height(x, z))) - step - 0.5;
  const both = { side: THREE.DoubleSide };
  const holes = groundHoles(site, corners, [...pitsOf(site), ...open]);
  const cut = (list) => list.map((hole) => hole.points.map((point) => [point.x, point.z]));
  group.add(prism(base, (x, z) => height(x, z) - step, () => low, material(bounds.outside ? "#343b44" : "#2d333c", both), { cast: false }, cut(holes), terrain.fineAt ?? fine));
  // Free terrain shades softly over its folds
  const soft = fine ? { ...both, flatShading: false } : both;
  const ground = look.snow ? material(SNOW, soft) : areaMaterial(site.ground ?? "lawn", look, soft);
  group.add(prism(corners.map((corner) => [corner.x, corner.z]), height, (x, z) => height(x, z) - step, ground, { cast: false }, cut(holes.filter((hole) => hole.within)), terrain.fineAt ?? fine));
  // Borders stand a little inside their edge; which side is inside follows from the outline's sense of rotation
  const area = corners.reduce((sum, a, i) => sum + a.x * corners[(i + 1) % corners.length].z - corners[(i + 1) % corners.length].x * a.z, 0);
  corners.forEach((corner, index) => {
    if (!corner.border || corner.border === "none") return;
    const end = corners[(index + 1) % corners.length];
    // On free terrain a border follows the ground in pieces of a few metres
    const pieces = fine ? Math.max(1, Math.ceil(Math.hypot(end.x - corner.x, end.z - corner.z) / 3)) : 1;
    for (let piece = 0; piece < pieces; piece++) {
      const place = (share) => {
        const x = corner.x + (end.x - corner.x) * share;
        const z = corner.z + (end.z - corner.z) * share;
        return v3(x, height(x, z), z);
      };
      const from = place(piece / pieces);
      const along = place((piece + 1) / pieces).sub(from);
      const length = along.length();
      if (length < 0.3) continue;
      along.normalize();
      const upright = UP.clone().addScaledVector(along, -UP.dot(along)).normalize();
      const inward = v3(-along.z, 0, along.x).multiplyScalar(Math.sign(area) || 1);
      const part = new THREE.Group();
      // What kind of border it is, for the light it lets through (lib/site/shading.js)
      part.userData.border = corner.border;
      // Which edge, from its first corner: a click on it opens the border's setting
      part.userData.edge = index;
      fenceMeshes(part, corner.border, length, corner.border_height ?? 0.8, 0.5, corner.border === "planted" ? "#3f7a3a" : "#7a5c40", look);
      part.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(along, upright, new THREE.Vector3().crossVectors(along, upright)));
      part.position.copy(from).addScaledVector(along, length / 2).addScaledVector(inward, 0.25);
      group.add(part);
    }
  });
  return group;
}
