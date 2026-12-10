/**
 * Shading of the PV modules by the property scene. From every module rays go to the sun for each
 * cell of its path over the year (5° of elevation by 10° of direction, the cells of the correction
 * Sunflow learns from measurements) and meet what the scene holds: buildings with dormers and
 * chimneys, fences, walls, other modules, the terrain, and trees, which let some light through,
 * more without leaves. The result per module: the share of direct light arriving from each cell,
 * and how much of a year's direct light under a clear sky is lost.
 */
import * as THREE from "../../../vendor/three/three.module.js";
import { evenGround, groundNormal, heightAt, siteBounds } from "./build.js";
import { sceneDirection, sunPosition } from "./sun.js";

export const ELEVATION_STEP = 5;
export const AZIMUTH_STEP = 10;
const RAD = Math.PI / 180;
const SOLAR_CONSTANT = 1361;
// Light passing through a fence by its kind, where the scene tells nothing else
const FENCE_LIGHT = { metal: 0.8, chain_link: 0.9, planted: 0.1 };
// Six points on each module: left and right of its middle, at a third, half and two thirds of its length
const SAMPLES = [-1 / 3, 0, 1 / 3].flatMap((along) => [[-0.25, along], [0.25, along]]);
const BLOCKED = { on: 0, off: 0 };

/**
 * The cells the sun passes over a year at a place, each with the direct light a clear sky brings
 * from it while the trees carry leaves (on, May to October in the north) and while they do not (off).
 */
export function sunCells(latitude, longitude) {
  const cells = new Map();
  const year = new Date().getUTCFullYear();
  for (let day = 0; day < 365; day += 4) {
    for (let minute = 0; minute < 1440; minute += 10) {
      const moment = new Date(Date.UTC(year, 0, 1 + day, 0, minute));
      const { elevation, azimuth } = sunPosition(moment, latitude, longitude);
      if (elevation < 1) continue;
      const key = Math.floor(elevation / ELEVATION_STEP) * 100 + Math.floor((azimuth % 360) / AZIMUTH_STEP);
      // Clear-sky direct light by the air it passes (Kasten and Young, Meinel)
      const air = 1 / (Math.sin(elevation * RAD) + 0.50572 * (elevation + 6.07995) ** -1.6364);
      const direct = SOLAR_CONSTANT * 0.7 ** (air ** 0.678);
      const month = (moment.getUTCMonth() + (latitude < 0 ? 6 : 0)) % 12;
      const cell = cells.get(key) ?? { on: 0, off: 0 };
      cell[month >= 4 && month <= 9 ? "on" : "off"] += direct;
      cells.set(key, cell);
    }
  }
  return [...cells.entries()].sort(([a], [b]) => a - b).map(([key, light]) => ({ elevation: Math.floor(key / 100), azimuth: key % 100, ...light }));
}

/** How high the far horizon stands in a direction (degrees), between the points the scene gives. */
function horizonAt(site, azimuth) {
  const points = [...(site.horizon ?? [])].sort((a, b) => a[0] - b[0]);
  if (!points.length) return 0;
  if (points.length === 1) return points[0][1];
  const after = points.findIndex(([direction]) => direction > azimuth);
  const [a, b] = after <= 0 ? [points.at(-1), points[0]] : [points[after - 1], points[after]];
  const span = (b[0] - a[0] + 360) % 360 || 360;
  return a[1] + ((b[1] - a[1]) * ((azimuth - a[0] + 360) % 360)) / span;
}

function hitsSphere(origin, direction, sphere) {
  const x = sphere.center.x - origin.x;
  const y = sphere.center.y - origin.y;
  const z = sphere.center.z - origin.z;
  const along = x * direction.x + y * direction.y + z * direction.z;
  const apart = x * x + y * y + z * z;
  const radius = sphere.radius * sphere.radius;
  // Behind the ray's start and not around it, or passed at a distance
  return !(along < 0 && apart > radius) && apart - along * along <= radius;
}

/** Whether a ray passes through a tree's crown: an ellipsoid of its width and height. */
function hitsCrown(origin, direction, tree) {
  const ox = (origin.x - tree.centre.x) / tree.radius;
  const oy = (origin.y - tree.centre.y) / tree.half;
  const oz = (origin.z - tree.centre.z) / tree.radius;
  const dx = direction.x / tree.radius;
  const dy = direction.y / tree.half;
  const dz = direction.z / tree.radius;
  const a = dx * dx + dy * dy + dz * dz;
  const b = 2 * (ox * dx + oy * dy + oz * dz);
  const root = b * b - 4 * a * (ox * ox + oy * oy + oz * oz - 1);
  return root >= 0 && -b + Math.sqrt(root) > 0;
}

/** What a ray can meet: the objects' meshes with spheres around them for a quick first look, the trees' crowns, the terrain. */
function occluders(site, groups, ground) {
  const solids = [];
  const trees = [];
  const sphereOf = (part) => new THREE.Box3().setFromObject(part).getBoundingSphere(new THREE.Sphere());
  const add = (root, light) => {
    const meshes = [];
    root.traverseVisible((child) => {
      if (child.isMesh && child.castShadow) meshes.push({ mesh: child, sphere: sphereOf(child) });
    });
    if (meshes.length) solids.push({ light, sphere: sphereOf(root), meshes });
  };
  for (const group of groups.values()) {
    const object = group.userData.object;
    if (object.shading?.casts === false) continue;
    group.updateMatrixWorld(true);
    const own = object.shading?.transmittance ?? null;
    if (object.kind === "tree") {
      // The crown whatever the season shows: a deciduous tree is asked for both
      const height = object.height ?? 8;
      const base = Math.min(object.crown_base ?? 2, height * 0.8);
      const on = own ?? object.transmittance_leaf_on ?? 0.15;
      trees.push({
        centre: new THREE.Vector3(group.position.x, group.position.y + (base + height) / 2, group.position.z),
        radius: (object.crown_diameter ?? 4) / 2, half: (height - base) / 2,
        on, off: own ?? (object.type === "conifer" ? on : object.transmittance_leaf_off ?? 0.6),
      });
    } else {
      add(group, own ?? (object.kind === "fence" ? FENCE_LIGHT[object.style] ?? 0 : 0));
    }
  }
  // The hedges, fences and walls along the plot's edges
  for (const part of ground?.children ?? []) {
    if (!part.userData.border) continue;
    part.updateMatrixWorld(true);
    add(part, FENCE_LIGHT[part.userData.border] ?? 0);
  }
  let top = null;
  if (!evenGround(site)) {
    // How high the ground reaches: above it a ray is free of it
    const bounds = siteBounds(site);
    top = -Infinity;
    for (let x = bounds.minX - 2; x <= bounds.maxX + 2; x += 2) {
      for (let z = bounds.minZ - 2; z <= bounds.maxZ + 2; z += 2) top = Math.max(top, heightAt(site, x, z));
    }
  }
  return { site, solids, trees, top, normal: groundNormal(site) };
}

const raycaster = new THREE.Raycaster();
raycaster.near = 0.02;
raycaster.far = 400;
const hits = [];

/** The direct light reaching a point from a direction: 1 free, 0 blocked, between through trees and open fences; with leaves on and off. */
function light(origin, direction, world) {
  let on = 1;
  let off = 1;
  for (const tree of world.trees) {
    if (!hitsCrown(origin, direction, tree)) continue;
    on *= tree.on;
    off *= tree.off;
  }
  raycaster.set(origin, direction);
  for (const solid of world.solids) {
    if (!hitsSphere(origin, direction, solid.sphere)) continue;
    for (const { mesh, sphere } of solid.meshes) {
      if (!hitsSphere(origin, direction, sphere)) continue;
      hits.length = 0;
      mesh.raycast(raycaster, hits);
      if (!hits.length) continue;
      if (!solid.light) return BLOCKED;
      // An open fence dims the light once, however many of its parts the ray meets
      on *= solid.light;
      off *= solid.light;
      break;
    }
  }
  if (world.top === null) return direction.dot(world.normal) <= 0 ? BLOCKED : { on, off };
  // Uneven ground: along the ray until it is above everything
  for (let reach = 0.75; reach < 200; reach += 0.75) {
    const y = origin.y + direction.y * reach;
    if (y > world.top) break;
    if (y < heightAt(world.site, origin.x + direction.x * reach, origin.z + direction.z * reach) - 0.05) return BLOCKED;
  }
  return { on, off };
}

/**
 * The shading of all PV arrays of a scene as it is built: {computed, cells, arrays}, in the form the
 * backend keeps (config/shading.py). groups: the objects' groups by id, each with its arrays'
 * meshes; ground: the ground's group with the borders. Works in slices and tells how far it is
 * (0 to 1), so the page stays alive.
 */
export async function computeShading({ site, groups, ground, location }, progress = () => {}) {
  const cells = sunCells(location.latitude, location.longitude);
  const suns = cells.map((cell) => {
    const elevation = (cell.elevation + 0.5) * ELEVATION_STEP;
    const azimuth = (cell.azimuth + 0.5) * AZIMUTH_STEP;
    const flat = sceneDirection(azimuth, site.north ?? 0);
    return { vector: new THREE.Vector3(flat.x, Math.tan(elevation * RAD), flat.z).normalize(), hidden: elevation < horizonAt(site, azimuth) };
  });
  const world = occluders(site, groups, ground);
  const meshes = [...groups.entries()].flatMap(([id, group]) => (group.userData.arrays ?? []).map((modules) => [id, modules]));
  const total = meshes.reduce((sum, [, modules]) => sum + modules.count, 0);
  const matrix = new THREE.Matrix4();
  const normal = new THREE.Vector3();
  const arrays = [];
  let done = 0;
  let last = performance.now();
  for (const [id, modules] of meshes) {
    modules.updateMatrixWorld(true);
    const { width, depth } = modules.geometry.parameters;
    const result = {
      object: id, wing: modules.userData.wing ?? null, index: modules.userData.array, plane: modules.userData.plane ?? null,
      modules: modules.count, leaf_on: [], leaf_off: [], lost: [],
    };
    for (let index = 0; index < modules.count; index++) {
      modules.getMatrixAt(index, matrix);
      matrix.premultiply(modules.matrixWorld);
      normal.setFromMatrixColumn(matrix, 1).normalize();
      // Just above the glass, so a module does not shade itself
      const points = SAMPLES.map(([across, along]) => new THREE.Vector3(across * width, 0.07, along * depth).applyMatrix4(matrix));
      const on = [];
      const off = [];
      let lost = 0;
      let all = 0;
      suns.forEach((sun, at) => {
        const facing = normal.dot(sun.vector);
        if (facing <= 0.02) {
          on.push(-1);
          off.push(-1);
          return;
        }
        let shareOn = 0;
        let shareOff = 0;
        if (!sun.hidden) {
          for (const point of points) {
            const reaching = light(point, sun.vector, world);
            shareOn += reaching.on / points.length;
            shareOff += reaching.off / points.length;
          }
        }
        on.push(Math.round(shareOn * 100));
        off.push(Math.round(shareOff * 100));
        // Weighed by what a clear sky brings from the cell onto the module's face
        all += facing * (cells[at].on + cells[at].off);
        lost += facing * (cells[at].on * (1 - shareOn) + cells[at].off * (1 - shareOff));
      });
      result.leaf_on.push(on);
      result.leaf_off.push(off);
      result.lost.push(all ? Math.round((lost / all) * 100) : 0);
      done += 1;
      if (performance.now() - last > 40) {
        progress(done / total);
        await new Promise((resolve) => setTimeout(resolve));
        last = performance.now();
      }
    }
    arrays.push(result);
  }
  progress(1);
  return { computed: new Date().toISOString(), cells: cells.map((cell) => [cell.elevation, cell.azimuth]), arrays };
}

/** The mean of an array's modules per cell: the share of direct light (0 to 1), null where the sun stands behind all of them. */
export function arrayLight(array, leaves) {
  const rows = leaves ? array.leaf_on : array.leaf_off;
  return rows[0].map((_, at) => {
    const values = rows.map((row) => row[at]);
    return values.every((value) => value < 0) ? null : values.reduce((sum, value) => sum + Math.max(value, 0), 0) / values.length / 100;
  });
}
