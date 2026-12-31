/**
 * Shading of the PV modules by the property scene. From every module rays go to the sun for each
 * cell of its path over the year (5° of elevation by 10° of direction, the cells of the correction
 * Sunflow learns from measurements) and meet what the scene holds: buildings with dormers and
 * chimneys, fences, walls, other modules, the terrain, and trees, which let some light through,
 * more without leaves. The result per module: the share of direct light arriving from each cell,
 * and how much of a year's direct light under a clear sky is lost. Rays over the module's half of the
 * sky tell how much of the sky's own light (diffuse) still reaches it.
 */
import * as THREE from "../../../vendor/three/three.module.js";
import { coverAt, crownBody, evenGround, groundNormal, heightAt, siteBounds } from "./build.js";
import { sceneDirection, sunPosition } from "./sun.js";

export const ELEVATION_STEP = 5;
export const AZIMUTH_STEP = 10;
const RAD = Math.PI / 180;
const SOLAR_CONSTANT = 1361;
// Light passing through a fence by its kind, where the scene tells nothing else
const FENCE_LIGHT = { metal: 0.8, chain_link: 0.9, planted: 0.1 };
// What of the light below racks reaches a bifacial module's rear side, against a free-standing one: the rows shade the ground
const RACK_REAR = 0.6;
// Light from the sky without the sun, against the direct light on a face turned to it (a clear day)
const DIFFUSE = 0.12;
// Rays a module sends over its half of the sky, in rings around its face's normal, spread by how much each part lights it
const SKY_RINGS = 8;
const SKY_SPOKES = 12;
// Share of the light the ground throws back, by its cover (as ALBEDO in config/site.py)
export const ALBEDO = {
  lawn: 0.23, meadow: 0.2, soil: 0.15, bed: 0.15, bark: 0.12, gravel: 0.25, sand: 0.35, paving: 0.25, stone: 0.3, concrete: 0.3, asphalt: 0.1, wood: 0.2, water: 0.07,
};

/** A rough yield per kWp of the best unshaded array at a latitude (kWh a year), where the scene gives none: about 1000 at 50 degrees. */
export function usualYield(latitude) {
  return Math.round(Math.min(Math.max(2600 - 32 * Math.abs(latitude), 600), 1900) / 10) * 10;
}

// The light of the months in central Europe, January first. How much of the light outside the atmosphere arrives on
// level ground, from the German weather service's mean of 1991 to 2020 over Germany (DWD, Climate Data Center, CC BY 4.0),
const CLEARNESS = [0.317, 0.382, 0.424, 0.478, 0.477, 0.479, 0.481, 0.487, 0.459, 0.405, 0.321, 0.288];
// and what share of it comes from the sky without direct sun, measured at ten of its stations since 1991: most of it in winter
const DIFFUSE_MONTHS = [0.7, 0.62, 0.53, 0.47, 0.46, 0.46, 0.46, 0.46, 0.48, 0.56, 0.69, 0.73];
// Air temperature by day (°C) and how much warmer than it the modules get in the light of the month (at a NOCT of 45 °C)
const AIR = [3.9, 4.5, 7.6, 12, 16.1, 19.4, 21.3, 21, 16.8, 12.4, 7.7, 4.8];
const WARMING = [8, 10, 13, 16, 17, 17, 17, 16, 14, 11, 8, 7];
// Temperature coefficient of the power (% per degree) and nominal operating temperature (°C) of usual modules
const USUAL = { coefficient: -0.35, noct: 45 };

/** The power of a module against its rated one at its usual temperature in a month (0 January, by the seasons of the north). */
function coolness(month, { temp_coefficient: coefficient, noct } = {}) {
  const warmth = AIR[month] + (WARMING[month] * ((noct ?? USUAL.noct) - 20)) / (USUAL.noct - 20);
  return 1 + ((coefficient ?? USUAL.coefficient) / 100) * (warmth - 25);
}

/**
 * A usual year of light at a place, not a clear one: the moments of clearYear, each with the direct
 * light, the sky's light and both on level ground, scaled to what the months bring (kWh/m²), cloudy
 * hours included, less what warm modules lose (without modules: the light alone). diffuse_share of the scene moves the share of the sky's light in every month.
 */
export function usualYear(site, location, cells, modules = true) {
  const moments = [];
  const outside = new Array(12).fill(0);
  const direct = new Array(12).fill(0);
  const days = Array.from({ length: 12 }, () => new Set());
  clearYear(site, location, cells, (moment) => {
    moments.push(moment);
    outside[moment.month] += moment.sun.y;
    days[moment.month].add(moment.day);
    direct[moment.month] += moment.direct * moment.sun.y;
  });
  const south = location.latitude < 0 ? 6 : 0;
  const more = (site.diffuse_share ?? 0.5) / 0.5;
  for (const moment of moments) {
    const month = (moment.month + south) % 12;
    // Ten minutes each, on some of the month's days, which stand for all of them
    const all = new Date(Date.UTC(2025, moment.month + 1, 0)).getUTCDate() / days[moment.month].size;
    const light = (outside[moment.month] * SOLAR_CONSTANT * CLEARNESS[month] * (modules ? coolness(month) : 1) * all) / 6 / 1000;
    const diffuse = Math.min(DIFFUSE_MONTHS[month] * more, 0.95);
    moment.beam = (light * (1 - diffuse) * moment.direct) / direct[moment.month];
    moment.sky = (light * diffuse * moment.sun.y) / outside[moment.month];
    moment.level = (light * moment.sun.y) / outside[moment.month];
  }
  return moments;
}

/** The sun's light a face takes, by its angle: the flatter it comes in, the more the glass throws back (ASHRAE's formula). */
function taken(normal, sun) {
  const facing = normal.dot(sun);
  return facing > 0 ? Math.max(facing - 0.05 * (1 - facing), 0) : 0;
}

/**
 * The light on a face at a moment of the usual year: the sun's as far as it reaches the modules, the sky's
 * by how much of it the face sees (sky: the share of that the scene leaves it), and the ground's.
 */
export const usualLight = (normal, moment, albedo, reaching = 1, sky = 1) => moment.beam * taken(normal, moment.sun) * reaching
  + (moment.sky * sky * (1 + normal.y)) / 2 + (moment.level * albedo * (1 - normal.y)) / 2;

/** The light of a usual year on a face: its total, by months, the direct part that shade can take, and the sky's part with and without leaves on the trees. */
function yearlyLight(normal, moments, albedo) {
  const months = new Array(12).fill(0);
  let direct = 0;
  const sky = { on: 0, off: 0 };
  for (const moment of moments) {
    months[moment.month] += usualLight(normal, moment, albedo);
    direct += moment.beam * taken(normal, moment.sun);
    sky[moment.leaves ? "on" : "off"] += (moment.sky * (1 + normal.y)) / 2;
  }
  return { direct, sky, months, total: months.reduce((sum, value) => sum + value, 0) };
}

/**
 * Directions over a face's half of the sky, as many from each part as it lights the face (cosine-weighed):
 * rings around the normal, the spokes of each ring turned by half a step against the last. across and
 * along: the face's own axes.
 */
export function skyRays(normal, across, along) {
  const rays = [];
  for (let ring = 0; ring < SKY_RINGS; ring++) {
    const r = Math.sqrt((ring + 0.5) / SKY_RINGS);
    const up = Math.sqrt(1 - r * r);
    for (let spoke = 0; spoke < SKY_SPOKES; spoke++) {
      const angle = ((spoke + (ring % 2) / 2) / SKY_SPOKES) * 2 * Math.PI;
      rays.push(new THREE.Vector3().addScaledVector(across, r * Math.cos(angle)).addScaledVector(along, r * Math.sin(angle)).addScaledVector(normal, up).normalize());
    }
  }
  return rays;
}

/**
 * The share of the sky's light that reaches a point on a face (0 to 1), with and without leaves: of the rays
 * over its half of the sky those above the horizon, as far as they get through. Those below look at the
 * ground, which the ground's light accounts for. 1 for a face that sees no sky.
 */
function skyShare(point, rays, site, world) {
  let open = 0;
  let on = 0;
  let off = 0;
  for (const ray of rays) {
    if (ray.y <= 0) continue;
    open += 1;
    const elevation = Math.asin(Math.min(ray.y, 1)) / RAD;
    const azimuth = ((site.north ?? 0) + Math.atan2(ray.x, -ray.z) / RAD + 720) % 360;
    if (elevation < horizonAt(site, azimuth)) continue;
    const reaching = light(point, ray, world);
    on += reaching.on;
    off += reaching.off;
  }
  return open ? { on: on / open, off: off / open } : { on: 1, off: 1 };
}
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
export function horizonAt(site, azimuth) {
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

/** What a ray can meet: the objects' meshes with spheres around them for a quick first look, the trees' crowns, the terrain. skip: meshes left out. Light wells are left out: a ray from one asks from where it leaves the ground (well-light.js). */
export function occluders(site, groups, ground, skip = () => false) {
  const solids = [];
  const trees = [];
  const sphereOf = (part) => new THREE.Box3().setFromObject(part).getBoundingSphere(new THREE.Sphere());
  const add = (root, light, without = []) => {
    const meshes = [];
    root.traverseVisible((child) => {
      if (child.isMesh && child.castShadow && !child.userData.well && !without.includes(child) && !skip(child)) meshes.push({ mesh: child, sphere: sphereOf(child) });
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
      const body = crownBody(object);
      const on = own ?? object.transmittance_leaf_on ?? 0.15;
      trees.push({
        centre: new THREE.Vector3(group.position.x, group.position.y + body.centre, group.position.z),
        radius: body.radius, half: body.half,
        on, off: own ?? (object.type === "conifer" ? on : object.transmittance_leaf_off ?? 0.6),
      });
    } else {
      // A fence lets light through by its kind, the modules on it do not
      const modules = object.kind === "fence" && own === null ? group.userData.arrays ?? [] : [];
      add(group, own ?? (object.kind === "fence" ? FENCE_LIGHT[object.style] ?? 0 : 0), modules);
      for (const mesh of modules) add(mesh, 0);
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

/** Whether the ray meets a mesh, from either side of its faces: a window may look into the back of a garage's wall, a door up to a thin roof. */
function meets(mesh) {
  const { material } = mesh;
  const { side } = material;
  material.side = THREE.DoubleSide;
  hits.length = 0;
  mesh.raycast(raycaster, hits);
  material.side = side;
  return hits.length > 0;
}

/** The direct light reaching a point from a direction: 1 free, 0 blocked, between through trees and open fences; with leaves on and off. */
export function light(origin, direction, world) {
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
      if (!hitsSphere(origin, direction, sphere) || !meets(mesh)) continue;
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

/** Six points on a module of width by depth: its three bypass groups (strips along its long side), each at its two halves. */
function samplePoints(width, depth) {
  const upright = depth >= width;
  return [-1 / 3, 0, 1 / 3].flatMap((group) => [-0.25, 0.25].map((half) => (upright ? [group * width, half * depth] : [half * width, group * depth])));
}

/**
 * The most power that groups of cells in series give, as a current times the number of groups
 * carrying it: every group has its bypass diode, so a weak group is either followed by all or passed by.
 */
function seriesPower(currents) {
  const sorted = [...currents].sort((a, b) => b - a);
  return sorted.reduce((best, current, index) => Math.max(best, current * (index + 1)), 0);
}

/**
 * The same for groups of different modules: each group [current, voltage]. The string runs at one
 * current; the groups that can carry it add their voltages, the others are passed by. Returns the
 * most power and the current it runs at.
 */
function mixedPower(groups) {
  const sorted = [...groups].sort((a, b) => b[0] - a[0]);
  let volts = 0;
  let best = { power: 0, current: 0 };
  for (const [current, voltage] of sorted) {
    volts += voltage;
    if (current * volts > best.power) best = { power: current * volts, current };
  }
  return best;
}

/**
 * A module's current at its working point (Impp, in A): from its data sheet, else guessed from its power
 * and size (about 31.5 V with up to 60 cells in a row, 41.5 V for the long ones with 72).
 */
export function moduleCurrent(module = {}) {
  if (module.current_a) return module.current_a;
  const long = Math.max(module.height ?? 1.722, module.width ?? 1.134);
  return (module.power_wp ?? 425) / (long < 1.9 ? 31.5 : 41.5);
}

/** What a module keeps of its power after some years: by its data sheet's guarantee, else losing the scene's percentage each year. */
function powerKept({ first_year_loss: first, yearly_loss: yearly } = {}, years, usual) {
  if (years < 1) return 1;
  if (yearly == null) return (1 - usual / 100) ** years;
  return Math.max(1 - ((first ?? yearly) + yearly * (years - 1)) / 100, 0);
}

/** The string a module of an array hangs on: by the array's parts in order, else the plane's one string, else a key of its own. */
function stringOf(spec, index, plane, fallback) {
  const parts = spec?.strings ?? [];
  let left = index;
  for (const part of parts) {
    if ((part.count ?? null) === null || left < part.count) return part.string;
    left -= part.count;
  }
  if (parts.length) return parts.at(-1).string;
  if (plane?.strings?.length === 1) return plane.strings[0];
  return spec?.plane ? `plane:${spec.plane}` : fallback;
}

/**
 * What shade costs each string electrically over a clear year, from its modules' groups of cells
 * per sun cell: as wired (in series, modules with an optimizer on their own), without any
 * optimizer, with one on every module, and if the power followed the light alone.
 */
function stringLosses(members, cells) {
  return [...members.entries()].map(([string, modules]) => {
    // Modules of different types: each one's power and current against the first's, its voltage from both.
    // Alike modules all get 1, and the string reckons as with currents alone
    const [first] = modules;
    const rated = modules.map((module) => {
      const power = module.power / first.power;
      const current = module.current / first.current;
      return { power, current, voltage: power / current };
    });
    // Unshaded and in the same light the string runs at one current: a module that cannot carry it is passed
    // by, one that could carry more is held back. What each keeps of its power (1 with an optimizer)
    const inSeries = (index) => !modules[index].optimizer;
    const matched = mixedPower(rated.flatMap(({ current, voltage }, index) => (inSeries(index) ? [[current, voltage], [current, voltage], [current, voltage]] : [])));
    modules.forEach((module, index) => {
      module.matched = !inSeries(index) ? 1 : rated[index].current >= matched.current ? matched.current / rated[index].current : 0;
    });
    const all = rated.reduce((sum, { power }) => sum + 3 * power, 0);
    const mismatch = 1 - rated.reduce((sum, { power }, index) => sum + 3 * power * modules[index].matched, 0) / all;
    const sums = { light: 0, wired: 0, series: 0, optimized: 0, free: 0 };
    const share = { on: [], off: [] };
    cells.forEach((cell, at) => {
      const free = modules.reduce((sum, module, index) => sum + 3 * rated[index].power * module.free[at], 0);
      for (const leaves of ["on", "off"]) {
        const groups = modules.map((module) => Array.from(module[leaves].subarray(at * 3, at * 3 + 3)));
        // A module on its own: its groups in series, at its own power
        const alone = groups.map((lights, index) => rated[index].power * seriesPower(lights));
        const serial = (use) => mixedPower(groups.flatMap((lights, index) => (use(index) ? lights.map((light) => [rated[index].current * light, rated[index].voltage]) : []))).power;
        const power = {
          light: groups.reduce((sum, lights, index) => sum + rated[index].power * lights.reduce((part, light) => part + light, 0), 0),
          series: serial(() => true),
          optimized: alone.reduce((sum, value) => sum + value, 0),
          wired: serial(inSeries) + alone.reduce((sum, value, index) => sum + (inSeries(index) ? 0 : value), 0),
        };
        for (const key of Object.keys(power)) sums[key] += cell[leaves] * power[key];
        sums.free += cell[leaves] * free;
        share[leaves].push(Math.round((power.wired / free) * 100));
      }
    });
    const lost = (key) => Math.min(Math.max(Math.round((1 - sums[key] / sums.free) * 100), 0), 100);
    // What shade costs beyond the mismatch of the module types, which takes its share in any light
    const shade = mismatch < 1 ? Math.min(Math.max(1 - (sums.wired / sums.free) / (1 - mismatch), 0), 1) : 0;
    for (const module of modules) module.shade = shade;
    return {
      string, plane: modules[0].plane, modules: modules.length, optimizers: modules.filter((module) => module.optimizer).length,
      lost_light: lost("light"), lost_wired: lost("wired"), lost_series: lost("series"), lost_optimized: lost("optimized"),
      lost_mismatch: Math.round(mismatch * 1000) / 10,
      leaf_on: share.on, leaf_off: share.off,
    };
  });
}

/**
 * The shading of all PV arrays of a scene as it is built: {computed, cells, arrays, strings}, in the
 * form the backend keeps (config/shading.py). groups: the objects' groups by id, each with its
 * arrays' meshes; ground: the ground's group with the borders; planes: the forecast planes with
 * their strings; climate: yields per kWp of the place's faces from PVGIS, where the user had them
 * fetched. Works in slices and tells how far it is (0 to 1), so the page stays alive.
 */
export async function computeShading({ site, groups, ground, location, planes = [], climate = null }, progress = () => {}) {
  const cells = sunCells(location.latitude, location.longitude);
  const suns = cells.map((cell) => {
    const elevation = (cell.elevation + 0.5) * ELEVATION_STEP;
    const azimuth = (cell.azimuth + 0.5) * AZIMUTH_STEP;
    const flat = sceneDirection(azimuth, site.north ?? 0);
    return { vector: new THREE.Vector3(flat.x, Math.tan(elevation * RAD), flat.z).normalize(), hidden: elevation < horizonAt(site, azimuth) };
  });
  const world = occluders(site, groups, ground);
  // Someone else's modules only cast shade: they get no yield and no strings
  const meshes = [...groups.entries()].flatMap(([id, group]) => (group.userData.arrays ?? [])
    .filter((modules) => !modules.userData.foreign).map((modules) => [id, group.userData.object, modules]));
  const total = meshes.reduce((sum, [, , modules]) => sum + modules.count, 0);
  const matrix = new THREE.Matrix4();
  const normal = new THREE.Vector3();
  const arrays = [];
  const yields = [];
  const members = new Map();
  let done = 0;
  let last = performance.now();
  for (const [id, object, modules] of meshes) {
    modules.updateMatrixWorld(true);
    const { width, depth } = modules.geometry.parameters;
    const wing = modules.userData.wing ?? null;
    const spec = (wing === null ? object : object.wings?.[wing])?.pv?.[modules.userData.array];
    const plane = planes.find((entry) => entry.key === spec?.plane);
    const halfCut = spec?.module?.half_cut !== false;
    const result = {
      object: id, wing, index: modules.userData.array, plane: modules.userData.plane ?? null, modules: modules.count, leaf_on: [], leaf_off: [], lost: [],
      planned: Boolean(spec?.planned), kwp: Math.round(modules.count * (spec?.module?.power_wp ?? 425)) / 1000,
    };
    // For the yield: which way the modules face, the strings they hang on, and whether their rear side is free (a fence of bifacial modules)
    // A bifacial module's rear side takes light where it is free: on a PV fence fully, on racks and canopies partly (they
    // shade the ground below them); flush on a roof or a facade it sees nothing
    const tilted = (spec?.tilt ?? 0) > 0 && (object.kind === "fence" || spec?.surface?.startsWith("roof_") || spec?.surface?.startsWith("facade_"));
    const free = tilted ? RACK_REAR : object.kind === "fence" ? 1 : 0;
    const facts = { strings: [], members: [], rear: spec?.module?.bifacial ? (spec.module.bifaciality ?? 0.7) * free : 0, spec };
    yields.push([result, facts]);
    for (let index = 0; index < modules.count; index++) {
      modules.getMatrixAt(index, matrix);
      matrix.premultiply(modules.matrixWorld);
      normal.setFromMatrixColumn(matrix, 1).normalize();
      facts.normal ??= normal.clone();
      const centre = new THREE.Vector3(0, 0.07, 0).applyMatrix4(matrix);
      const across = new THREE.Vector3().setFromMatrixColumn(matrix, 0).normalize();
      const along = new THREE.Vector3().setFromMatrixColumn(matrix, 2).normalize();
      const sky = skyShare(centre, skyRays(normal, across, along), site, world);
      // Where the array stands, for the ground it sees
      (facts.places ??= []).push(new THREE.Vector3().setFromMatrixPosition(matrix));
      // Just above the glass, so a module does not shade itself
      const points = samplePoints(width, depth).map(([x, z]) => new THREE.Vector3(x, 0.07, z).applyMatrix4(matrix));
      // A bifacial module's rear side: what of the sun behind it and of its half of the sky the scene hides
      const backPoints = facts.rear ? samplePoints(width, depth).map(([x, z]) => new THREE.Vector3(x, -0.07, z).applyMatrix4(matrix)) : null;
      const rearSky = facts.rear
        ? skyShare(new THREE.Vector3(0, -0.07, 0).applyMatrix4(matrix), skyRays(normal.clone().negate(), across, along), site, world)
        : null;
      let [rearAll, rearLost] = [0, 0];
      const on = [];
      const off = [];
      // For the strings: the light on each of its three groups of cells per sun cell, and what it would be unshaded
      const electric = { on: new Float32Array(cells.length * 3), off: new Float32Array(cells.length * 3), free: new Float32Array(cells.length) };
      let lost = 0;
      let all = 0;
      suns.forEach((sun, at) => {
        const facing = normal.dot(sun.vector);
        electric.free[at] = DIFFUSE + Math.max(facing, 0);
        if (backPoints && facing < -0.02) {
          const reaching = sun.hidden ? backPoints.map(() => BLOCKED) : backPoints.map((point) => light(point, sun.vector, world));
          const [shareOn, shareOff] = ["on", "off"].map((key) => reaching.reduce((sum, value) => sum + value[key], 0) / backPoints.length);
          rearAll += -facing * (cells[at].on + cells[at].off);
          rearLost += -facing * (cells[at].on * (1 - shareOn) + cells[at].off * (1 - shareOff));
        }
        if (facing <= 0.02) {
          // The sun behind the module: only the sky's light, on all groups alike
          on.push(-1);
          off.push(-1);
          electric.on.fill(DIFFUSE, at * 3, at * 3 + 3);
          electric.off.fill(DIFFUSE, at * 3, at * 3 + 3);
          return;
        }
        const reaching = sun.hidden ? points.map(() => BLOCKED) : points.map((point) => light(point, sun.vector, world));
        const shareOn = reaching.reduce((sum, value) => sum + value.on, 0) / points.length;
        const shareOff = reaching.reduce((sum, value) => sum + value.off, 0) / points.length;
        on.push(Math.round(shareOn * 100));
        off.push(Math.round(shareOff * 100));
        for (let group = 0; group < 3; group++) {
          const [a, b] = [reaching[group * 2], reaching[group * 2 + 1]];
          // Half-cut cells: the two halves of a group work side by side; full cells: its darker half holds the group back
          const lit = (key) => (halfCut ? (a[key] + b[key]) / 2 : Math.min(a[key], b[key]));
          electric.on[at * 3 + group] = DIFFUSE + facing * lit("on");
          electric.off[at * 3 + group] = DIFFUSE + facing * lit("off");
        }
        // Weighed by what a clear sky brings from the cell onto the module's face
        all += facing * (cells[at].on + cells[at].off);
        lost += facing * (cells[at].on * (1 - shareOn) + cells[at].off * (1 - shareOff));
      });
      result.leaf_on.push(on);
      result.leaf_off.push(off);
      result.lost.push(all ? Math.round((lost / all) * 100) : 0);
      const string = stringOf(spec, index, plane, `array:${id}/${wing ?? ""}/${modules.userData.array}`);
      facts.strings.push(string);
      if (!members.has(string)) members.set(string, []);
      const member = {
        ...electric, plane: spec?.plane ?? null, optimizer: Object.hasOwn(spec?.optimizers ?? {}, String(index)),
        power: spec?.module?.power_wp ?? 425, current: moduleCurrent(spec?.module), sky,
        rear: rearSky ? { direct: rearAll ? rearLost / rearAll : 0, sky: rearSky } : null,
      };
      members.get(string).push(member);
      facts.members.push(member);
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
  const strings = stringLosses(members, cells);
  // A year's yield of each array, roughly: the place's yield per kWp, scaled by how much light the array's face gets against the best
  // face there, less what shade costs its strings as wired, which only counts for the direct part of the light
  const moments = usualYear(site, location, cells);
  const albedo = ALBEDO[site.ground ?? "lawn"] ?? 0.2;
  // Climate data of this place, unless the scene names its own yield per kWp
  const here = climate && Math.abs(climate.latitude - location.latitude) < 0.02 && Math.abs(climate.longitude - location.longitude) < 0.02;
  const measured = here && (site.specific_yield ?? null) === null ? climate : null;
  const specific = site.specific_yield ?? (here ? climate.optimal.yield : usualYield(location.latitude));
  /** PVGIS's yield per kWp of the face a normal looks from, when it was fetched for that tilt and direction. */
  const fetched = (normal) => {
    if (!measured) return null;
    const tilt = Math.acos(Math.min(Math.max(normal.y, -1), 1)) / RAD;
    const azimuth = ((site.north ?? 0) + Math.atan2(normal.x, -normal.z) / RAD + 720) % 360;
    const apart = (a, b) => Math.abs(((a - b + 540) % 360) - 180);
    return measured.faces.find((face) => Math.abs(face.tilt - tilt) <= 1.5 && (tilt < 1.5 || apart(face.azimuth, azimuth) <= 2))?.yield ?? null;
  };
  const south = sceneDirection(location.latitude >= 0 ? 180 : 0, site.north ?? 0);
  // The best face at the place: towards the equator, at the tilt that gets the most light
  const candidates = Array.from({ length: 13 }, (_, step) => {
    const tilt = step * 5 * RAD;
    const normal = new THREE.Vector3(south.x * Math.sin(tilt), Math.cos(tilt), south.z * Math.sin(tilt));
    return { normal, total: yearlyLight(normal, moments, albedo).total };
  });
  const best = Math.max(...candidates.map((candidate) => candidate.total));
  for (const [result, facts] of yields) {
    if (!facts.normal) continue;
    // The ground an array sees is the ground around it: what covers it there throws back its share
    const albedo = groundAround(site, facts.places);
    const front = yearlyLight(facts.normal, moments, albedo);
    const behind = facts.normal.clone().negate();
    // Per kWp: the face's own yield from the climate data, else the place's yield scaled by the light the face gets
    // How its modules bear the months' warmth against usual ones, for which both yields are meant
    facts.warmth = front.months.map((_, month) => {
      const season = (month + (location.latitude < 0 ? 6 : 0)) % 12;
      return coolness(season, facts.spec?.module) / coolness(season);
    });
    const warmed = (light) => (light.total ? light.months.reduce((sum, value, month) => sum + value * facts.warmth[month], 0) / light.total : 1);
    const frontYield = (fetched(facts.normal) ?? (specific * front.total) / best) * warmed(front);
    // The rear side of a free-standing bifacial module adds its share, less what the scene hides of its sun and sky
    const back = facts.rear ? yearlyLight(behind, moments, albedo) : null;
    const rearYield = back ? facts.rear * (fetched(behind) ?? (specific * back.total) / best) * warmed(back) : 0;
    Object.assign(facts, { albedo, front, back, behind });
    // Per kWp of each module: shade takes from the direct part of the front's light as its string is wired, and
    // from the sky's part as far as the scene hides the sky from the module; a string of different module types
    // holds back those that could carry more current, in any light
    const skyLost = (member) => front.sky.on * (1 - member.sky.on) + front.sky.off * (1 - member.sky.off);
    const rearLost = (member) => (member.rear && back?.total
      ? ((back.direct * member.rear.direct) + back.sky.on * (1 - member.rear.sky.on) + back.sky.off * (1 - member.rear.sky.off)) / back.total
      : 0);
    const perKwp = facts.members.map((member) => (frontYield * (1 - (front.direct / front.total) * member.shade - skyLost(member) / front.total)
      + rearYield * (1 - rearLost(member))) * member.matched);
    if (back) result.rear_lost = facts.members.map((member) => Math.round(rearLost(member) * 100));
    const skyAll = front.sky.on + front.sky.off;
    result.sky_lost = facts.members.map((member) => (skyAll ? Math.round((skyLost(member) / skyAll) * 100) : 0));
    // Each string's part of the array: its modules, with what shade and mismatch cost that string
    facts.parts = new Map();
    facts.strings.forEach((string, index) => {
      const part = facts.parts.get(string) ?? { modules: 0, kwh: 0 };
      part.modules += 1;
      part.kwh += perKwp[index];
      facts.parts.set(string, part);
    });
    // What the module types cost the array, for the clipping
    facts.matched = facts.members.reduce((sum, member) => sum + member.matched, 0) / facts.members.length;
    result.unshaded_kwh = Math.round(result.kwp * (frontYield + rearYield));
    result.yield_kwh = Math.round((result.kwp * perKwp.reduce((sum, value) => sum + value, 0)) / perKwp.length);
    // Ageing: an installed array has lost its share for each year since
    const age = facts.spec?.installed && !result.planned ? Math.max(0, new Date().getFullYear() - facts.spec.installed) : 0;
    facts.kept = powerKept(facts.spec?.module, age, site.degradation ?? 0.5);
    result.aged_kwh = Math.round(result.yield_kwh * (1 - facts.kept));
    result.yield_kwh -= result.aged_kwh;
  }
  const inverters = clipping(site, location, planes, cells, yields);
  /** PVGIS's yield per kWp in each month for the face a normal looks from, where it was fetched. */
  const fetchedMonths = (normal) => {
    if (!measured) return null;
    const tilt = Math.acos(Math.min(Math.max(normal.y, -1), 1)) / RAD;
    const azimuth = ((site.north ?? 0) + Math.atan2(normal.x, -normal.z) / RAD + 720) % 360;
    const apart = (a, b) => Math.abs(((a - b + 540) % 360) - 180);
    return measured.faces.find((face) => Math.abs(face.tilt - tilt) <= 1.5 && (tilt < 1.5 || apart(face.azimuth, azimuth) <= 2))?.monthly ?? null;
  };
  const profile = months(moments, cells, yields, specific / best, fetchedMonths);
  // A string's yield: its parts of the arrays' yields after ageing and clipping, which may span several arrays
  for (const string of strings) {
    string.kwp = 0;
    string.yield_kwh = 0;
    if (profile) string.monthly_kwh = new Array(12).fill(0);
  }
  const byKey = new Map(strings.map((string) => [string.string, string]));
  for (const [result, facts] of yields) {
    const total = [...(facts.parts?.values() ?? [])].reduce((sum, part) => sum + part.kwh, 0);
    for (const [key, part] of facts.parts ?? []) {
      const string = byKey.get(key);
      string.kwp += (result.kwp * part.modules) / result.modules;
      const share = total ? part.kwh / total : 0;
      string.yield_kwh += (result.yield_kwh ?? 0) * share;
      if (!result.monthly_kwh) continue;
      if (result.planned) string.monthly_planned_kwh ??= new Array(12).fill(0);
      result.monthly_kwh.forEach((kwh, month) => {
        string.monthly_kwh[month] += kwh * share;
        if (result.planned) string.monthly_planned_kwh[month] += kwh * share;
      });
    }
  }
  for (const string of strings) {
    string.kwp = Math.round(string.kwp * 100) / 100;
    string.yield_kwh = Math.round(string.yield_kwh);
    for (const name of ["monthly_kwh", "monthly_planned_kwh"]) if (string[name]) string[name] = string[name].map((kwh) => Math.round(kwh * 10) / 10);
  }
  return {
    computed: new Date().toISOString(), cells: cells.map((cell) => [cell.elevation, cell.azimuth]), arrays, strings, inverters, profile,
    specific_yield: specific, yield_source: measured ? "pvgis" : "reference",
  };
}

/**
 * A clear year at a place every ten minutes, four days apart (as sunCells): for each moment with the
 * sun up, its month (0 January), hour and minute of the day on the clock, the index of its cell, the sun's direction in the scene, the direct
 * light of a clear sky (W/m²) and whether deciduous trees carry leaves.
 */
function clearYear(site, location, cells, visit) {
  const index = new Map(cells.map((cell, at) => [cell.elevation * 100 + cell.azimuth, at]));
  const year = new Date().getUTCFullYear();
  for (let day = 0; day < 365; day += 4) {
    for (let minute = 0; minute < 1440; minute += 10) {
      const moment = new Date(Date.UTC(year, 0, 1 + day, 0, minute));
      const { elevation, azimuth } = sunPosition(moment, location.latitude, location.longitude);
      if (elevation < 1) continue;
      const at = index.get(Math.floor(elevation / ELEVATION_STEP) * 100 + Math.floor((azimuth % 360) / AZIMUTH_STEP));
      const flat = sceneDirection(azimuth, site.north ?? 0);
      const sun = new THREE.Vector3(flat.x, Math.tan(elevation * RAD), flat.z).normalize();
      const air = 1 / (Math.sin(elevation * RAD) + 0.50572 * (elevation + 6.07995) ** -1.6364);
      const season = (moment.getUTCMonth() + (location.latitude < 0 ? 6 : 0)) % 12;
      visit({ day, month: moment.getUTCMonth(), hour: moment.getHours(), minute: moment.getHours() * 60 + moment.getMinutes(), at, sun, direct: SOLAR_CONSTANT * 0.7 ** (air ** 0.678), leaves: season >= 4 && season <= 9 });
    }
  }
}

/** Per array: its face, and per sun cell the share of the direct light reaching its modules, with and without leaves. */
function arrayFaces(cells, yields) {
  return yields.filter(([, facts]) => facts.normal).map(([array, facts]) => {
    const share = (rows) => cells.map((_, at) => rows.reduce((sum, row) => sum + Math.max(row[at], 0), 0) / (rows.length * 100));
    const sky = (leaves) => facts.members.reduce((sum, member) => sum + member.sky[leaves], 0) / facts.members.length;
    return { array, facts, normal: facts.normal, on: share(array.leaf_on), off: share(array.leaf_off), sky: { on: sky("on"), off: sky("off") } };
  });
}

/** The light on an array's face at a moment of a clear year (W/m²): the sun's as far as it reaches the modules, and the sky's. */
const faceLight = (face, moment) => {
  const reaching = moment.at === undefined ? 0 : (moment.leaves ? face.on : face.off)[moment.at];
  return moment.direct * Math.max(face.normal.dot(moment.sun), 0) * reaching + (SKY * face.sky[moment.leaves ? "on" : "off"] * (1 + face.normal.y)) / 2;
};

/**
 * A year's yield of each array spread over the months (kWh, January first, monthly_kwh): by the light of a
 * usual year its face gets in each month as shaded, or by PVGIS's months for its face where they were
 * fetched, less the scene's shade month by month. Shade takes from the direct light only, of which winter
 * has little. perLight: the place's yield per kWp for that light. Returns how each month falls on the hours.
 */
function months(moments, cells, yields, perLight, fetchedMonths) {
  const faces = arrayFaces(cells, yields);
  if (!faces.length) return null;
  const shaded = faces.map(() => new Array(12).fill(0));
  // How a month's power of all arrays falls on the hours of its days (local time), by their kWp
  const hours = Array.from({ length: 12 }, () => new Array(24).fill(0));
  for (const moment of moments) {
    faces.forEach((face, at) => {
      const light = usualLight(face.normal, moment, face.facts.albedo, moment.at === undefined ? 0 : (moment.leaves ? face.on : face.off)[moment.at], face.sky[moment.leaves ? "on" : "off"]);
      shaded[at][moment.month] += light;
      hours[moment.month][moment.hour] += light * face.array.kwp;
    });
  }
  faces.forEach((face, at) => {
    const { front, back, behind, rear } = face.facts;
    const pvgis = fetchedMonths(face.normal);
    const pvgisRear = back ? fetchedMonths(behind) : null;
    const weight = shaded[at].map((light, month) => face.facts.warmth[month] * ((pvgis ? (front.months[month] ? (pvgis[month] * light) / front.months[month] : 0) : light * perLight)
      + (back ? rear * (pvgisRear?.[month] ?? back.months[month] * perLight) : 0)));
    const total = weight.reduce((sum, value) => sum + value, 0);
    face.array.monthly_kwh = weight.map((value) => (total ? Math.round(((face.array.yield_kwh ?? 0) * value) / total) : 0));
  });
  return hours.map((month) => {
    const sum = month.reduce((total, value) => total + value, 0);
    return month.map((value) => (sum ? Math.round((value / sum) * 10000) / 10000 : 0));
  });
}

// What of a battery's capacity is used, and what comes back of what goes in
const BATTERY_USE = 0.9;
const BATTERY_EFFICIENCY = 0.9;

/**
 * Self-use of the estimated yield against the measured consumption, roughly: an average day of each
 * month, hour by hour (profile: share of a month's yield per hour; usage.load_kwh: kWh per hour).
 * A battery takes the day's surplus up to its usable capacity and gives it back in the hours short of
 * power. Arrays: those counted (with or without planned ones). Null where months lack consumption.
 */
export function selfUse(arrays, profile, usage, batteryKwh) {
  if (!profile || !usage?.load_kwh || usage.load_kwh.some((month) => !month)) return null;
  const year = new Date().getFullYear();
  const totals = { yield: 0, self: 0, export: 0, import: 0, load: 0 };
  for (let month = 0; month < 12; month++) {
    const days = new Date(year, month + 1, 0).getDate();
    const produced = arrays.reduce((sum, array) => sum + (array.monthly_kwh?.[month] ?? 0), 0) / days;
    let direct = 0;
    let surplus = 0;
    let short = 0;
    for (let hour = 0; hour < 24; hour++) {
      const made = produced * profile[month][hour];
      const used = usage.load_kwh[month][hour];
      direct += Math.min(made, used);
      surplus += Math.max(made - used, 0);
      short += Math.max(used - made, 0);
    }
    const stored = Math.min(surplus * BATTERY_EFFICIENCY, short, batteryKwh * BATTERY_USE);
    const load = usage.load_kwh[month].reduce((sum, value) => sum + value, 0);
    totals.yield += produced * days;
    totals.self += (direct + stored) * days;
    totals.export += (surplus - stored / BATTERY_EFFICIENCY) * days;
    totals.import += (short - stored) * days;
    totals.load += load * days;
  }
  const result = Object.fromEntries(Object.entries(totals).map(([key, value]) => [key, Math.round(value)]));
  result.self_pct = totals.yield ? Math.round((totals.self / totals.yield) * 100) : 0;
  result.autarky_pct = totals.load ? Math.round((totals.self / totals.load) * 100) : 0;
  // What it saves a year: the own power not bought, and what is fed in
  result.saved_eur = usage.import_eur === null || usage.import_eur === undefined ? null
    : Math.round(totals.self * usage.import_eur + totals.export * (usage.feed_in_eur ?? 0));
  return result;
}

// Light of a clear sky without the sun on a face turned up (W/m²), and what reaches the grid of the light's power on the modules
const SKY = 100;
const PERFORMANCE = 0.86;

/**
 * What inverters with an AC limit cut off (clipping), roughly: the arrays behind each (by the device of
 * their forecast plane) through a clear year every ten minutes, each module's share of the sun as shaded,
 * their power summed and cut at the limit. Clear days bring about the share of the year's light that is
 * not diffuse, so that much of the clear-sky clipping counts. Takes it from the arrays' yields.
 */
function clipping(site, location, planes, cells, yields) {
  const limited = (site.objects ?? []).filter((object) => object.kind === "inverter" && object.ac_power_kw && object.device);
  if (!limited.length) return [];
  const faces = arrayFaces(cells, yields);
  const clear = 1 - (site.diffuse_share ?? 0.5);
  const result = [];
  for (const inverter of limited) {
    const behind = faces.filter((face) => planes.find((plane) => plane.key === face.array.plane)?.device_id === inverter.device);
    if (!behind.length) continue;
    // The power at every moment, kept to tell the clipping of other sizes too
    const powers = [];
    clearYear(site, location, cells, (moment) => {
      powers.push(behind.reduce((sum, face) => sum + (face.array.kwp * face.facts.kept * face.facts.matched * faceLight(face, moment) * PERFORMANCE) / 1000, 0));
    });
    const all = powers.reduce((sum, power) => sum + power, 0);
    const clippedAt = (limit) => (all ? (powers.reduce((sum, power) => sum + Math.max(power - limit, 0), 0) / all) * clear : 0);
    const share = clippedAt(inverter.ac_power_kw);
    const dc = behind.reduce((sum, { array }) => sum + array.kwp, 0);
    // What other sizes would cut off: from half to the full kWp in steps of a tenth
    const sizes = Array.from({ length: 6 }, (_, step) => Math.round(dc * (0.5 + step * 0.1) * 10) / 10)
      .map((kw) => [kw, Math.round(clippedAt(kw) * 1000) / 10]);
    let clipped = 0;
    for (const { array } of behind) {
      array.clipped_kwh = Math.round(array.yield_kwh * share);
      array.yield_kwh -= array.clipped_kwh;
      clipped += array.clipped_kwh;
    }
    result.push({
      object: inverter.id, device: inverter.device, ac_kw: inverter.ac_power_kw,
      dc_kwp: Math.round(behind.reduce((sum, { array }) => sum + array.kwp, 0) * 100) / 100,
      clipped_kwh: clipped, clipped_pct: Math.round(share * 1000) / 10, sizes,
    });
  }
  return result;
}

// How far around an array the ground counts for the light it throws back, and how finely it is looked at (metres)
const GROUND_REACH = 6;
const GROUND_STEP = 1.5;

/** Share of the light the ground around some places throws back: the mean of the covers within GROUND_REACH of them. */
export function groundAround(site, places) {
  const centre = places.reduce((sum, place) => sum.add(place), new THREE.Vector3()).divideScalar(places.length);
  // As wide as the array itself plus the reach
  const spread = Math.max(...places.map((place) => Math.hypot(place.x - centre.x, place.z - centre.z))) + GROUND_REACH;
  let sum = 0;
  let count = 0;
  for (let x = -spread; x <= spread; x += GROUND_STEP) {
    for (let z = -spread; z <= spread; z += GROUND_STEP) {
      if (x * x + z * z > spread * spread) continue;
      sum += ALBEDO[coverAt(site, centre.x + x, centre.z + z)] ?? 0.2;
      count += 1;
    }
  }
  return count ? sum / count : ALBEDO[site.ground ?? "lawn"] ?? 0.2;
}

/** The cell of the sun's place in the sky at a moment, with whether the trees carry leaves then; null below the horizon. */
export function sunCell(moment, latitude, longitude) {
  const { elevation, azimuth } = sunPosition(moment, latitude, longitude);
  if (elevation <= 0) return null;
  const month = (moment.getMonth() + (latitude < 0 ? 6 : 0)) % 12;
  return { elevation: Math.floor(elevation / ELEVATION_STEP), azimuth: Math.floor((azimuth % 360) / AZIMUTH_STEP), leaves: month >= 4 && month <= 9 };
}

/** The mean of an array's modules per cell: the share of direct light (0 to 1), null where the sun stands behind all of them. */
export function arrayLight(array, leaves) {
  const rows = leaves ? array.leaf_on : array.leaf_off;
  return rows[0].map((_, at) => {
    const values = rows.map((row) => row[at]);
    return values.every((value) => value < 0) ? null : values.reduce((sum, value) => sum + Math.max(value, 0), 0) / values.length / 100;
  });
}
