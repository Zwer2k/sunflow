/**
 * The light on the windows of a building: how many hours the sun reaches each one, how much of the
 * sky it sees, and how much light of a usual year arrives, month by month. Every ray is asked once for
 * what stands there now, and apart from that for the planned modules and for the awnings rolled out,
 * so all four cases (without and with each) come from one run.
 *
 * What it leaves out: light thrown back by neighbouring walls or the underside of a canopy, and what the
 * glass itself takes; in a light well only what its floor throws back counts, not its walls. The numbers serve to compare, not to prove a room's daylight.
 */
import * as THREE from "../../../vendor/three/three.module.js";
import { crossings, floorAndSill, openingBottom, wingOwner } from "./openings.js";
import { inside, planOutline } from "./rooms.js";
import { groundAround, horizonAt, light, occluders, skyRays, sunCells, usualLight, usualYear } from "./shading.js";
import { wellLights } from "./well-light.js";

const RAD = Math.PI / 180;
// Points on a window, across and up; the directions of the sun are told apart this finely (degrees)
const ACROSS = 4;
const UP = 3;
const ELEVATION = 2.5;
const AZIMUTH = 5;
// Rays start this far in front of the glass as drawn, clear of its frame
const CLEAR = 0.06;
// A wing stands against the wall where this far in front of the glass is inside the building
const AGAINST = 0.3;
const PAUSE_MS = 40;

/** The cases: bit 1 with the planned modules, bit 2 with the awnings out. */
export const PLANNED = 1;
export const AWNING = 2;
const CASES = [0, 1, 2, 3];
// The months awnings are out in where the year is worked out, April to September by the seasons of the north: in winter nobody rolls them out
const OUT = [3, 8];
/** The months awnings stay rolled in at a latitude, from and to (0 January). */
export const awningsIn = (latitude) => (latitude < 0 ? [OUT[0], OUT[1]] : [OUT[1] + 1, OUT[0] - 1]);
/** The case that holds in a month: without the awnings where they stay in. */
export function caseIn(which, month, latitude) {
  const season = (month + (latitude < 0 ? 6 : 0)) % 12;
  return season >= OUT[0] && season <= OUT[1] ? which : which & ~AWNING;
}

const solidOf = (mesh) => {
  const sphere = new THREE.Box3().setFromObject(mesh).getBoundingSphere(new THREE.Sphere());
  return { light: 0, sphere, meshes: [{ mesh, sphere }] };
};
const only = (meshes) => (meshes.length ? { solids: meshes.map(solidOf), trees: [], top: null, normal: new THREE.Vector3(0, 1, 0) } : null);

/** Points spread evenly over an outline, each as [across, up]. */
export function pointsIn(outline) {
  const xs = outline.map(([x]) => x);
  const ys = outline.map(([, y]) => y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const found = [];
  for (let row = 0; row < UP; row++) {
    const y = y0 + ((y1 - y0) * (row + 0.5)) / UP;
    const spans = crossings(outline, 1, y);
    const whole = spans.reduce((sum, [from, to]) => sum + to - from, 0);
    // As many points in a row as it is wide, so every one stands for the same area
    const count = Math.max(whole > 0 ? 1 : 0, Math.round((ACROSS * whole) / (x1 - x0)));
    for (let index = 0; index < count; index++) {
      let along = (whole * (index + 0.5)) / count;
      for (const [from, to] of spans) {
        if (along <= to - from) {
          found.push([from + along, y]);
          break;
        }
        along -= to - from;
      }
    }
  }
  return found;
}

/** Whether light in a direction (in the window's own frame: across, up, out) gets past the wall round glass that sits deep in it (outline: the hole in the wall); the place it leaves the wall at. */
export function throughReveal(outline, [x, y], [across, up, out], reveal) {
  if (out <= 0.001) return null;
  const at = [x + (across * reveal) / out, y + (up * reveal) / out];
  return crossings(outline, 1, at[1]).some(([from, to]) => at[0] >= from && at[0] <= to) ? at : null;
}

/** Whether a carport is not built yet: said so, or because all the modules on it are planned. */
export const isAhead = (object) => object.kind === "carport" && ((object.stands ?? "auto") === "auto"
  ? (object.pv ?? []).length > 0 && object.pv.every((array) => array.planned) : object.stands === "no");

/**
 * What stands around, apart for the light's cases: now, later (the planned modules, and carports only planned) and out (the awnings
 * rolled out), the last two null where there are none; assumed: the carports taken for planned, footprints(group): the outlines
 * of what is planned as rectangles [x0, z0, x1, z1] in a building's frame.
 * awnings: groups of the scene's awnings rolled in and out, {in, out}.
 */
export function surroundings({ site, groups, ground, awnings }) {
  const planned = new Set();
  const assumed = [];
  const kept = new Map([...groups].filter(([, group]) => group.userData.object.kind !== "awning"));
  for (const group of kept.values()) {
    const { object } = group.userData;
    if (object.shading?.casts === false) continue;
    const ahead = isAhead(object);
    if (ahead) assumed.push(object);
    group.traverseVisible((child) => { if (child.isMesh && child.castShadow && (ahead || child.userData.planned)) planned.add(child); });
  }
  awnings.in.forEach((group, index) => kept.set(`awning-${index}`, group));
  const now = occluders(site, kept, ground, (mesh) => planned.has(mesh));
  const cloth = [];
  for (const group of awnings.out) {
    group.updateMatrixWorld(true);
    group.traverseVisible((child) => { if (child.isMesh && child.castShadow) cloth.push(child); });
  }
  const footprints = (house) => {
    const back = house.matrixWorld.clone().invert();
    return [...planned].map((mesh) => {
      const holder = mesh.isInstancedMesh ? mesh : mesh.geometry;
      if (!holder.boundingBox) holder.computeBoundingBox();
      const { min, max } = holder.boundingBox.clone().applyMatrix4(back.clone().multiply(mesh.matrixWorld));
      return [min.x, min.z, max.x, max.z];
    });
  };
  return { now, later: only([...planned]), out: only(cloth), assumed, footprints };
}

/**
 * The light on every window of an object: a list of {key, wing, opening or part, area, sun, light, sky}. For each
 * case (index 0 to 3, see PLANNED and AWNING): sun, per month the hours a day the sun reaches the window
 * under a clear sky, counted by the lit share of the glass; light, per month the light of a usual year
 * (kWh/m²); sky, the share of the sky's light that arrives against the same window with nothing in front.
 * Left out are windows a wing stands in front of: they cannot be seen from outside.
 * scene: {site, groups, ground, location, id, awnings}, see surroundings.
 */
export async function windowLight(scene, progress = () => {}) {
  const { site, groups, location, id } = scene;
  const { now, later, out, assumed } = surroundings(scene);
  /** What arrives from a direction in each case, with leaves on the trees and without: [on, off] per case, of a ray that brings so much of its light so far (part). */
  const arriving = (point, direction, into, part) => {
    const free = light(point, direction, now);
    if (!free.on && !free.off) return;
    const modules = later ? light(point, direction, later).on : 1;
    const awning = out ? light(point, direction, out).on : 1;
    for (const which of CASES) {
      const share = part * (which & PLANNED ? modules : 1) * (which & AWNING ? awning : 1);
      into[which * 2] += free.on * share;
      into[which * 2 + 1] += free.off * share;
    }
  };
  const moments = usualYear(site, location, sunCells(location.latitude, location.longitude), false);
  const days = Array.from({ length: 12 }, () => new Set());
  for (const moment of moments) days[moment.month].add(moment.day);

  const group = groups.get(id);
  group.updateMatrixWorld(true);
  const { object } = group.userData;
  const wells = wellLights(site, object);
  const outlines = new Map();
  /** Whether a wing (or the house itself) stands right in front of a place on a facade's glass, on the floor it is on. */
  const against = (owner, height, place) => {
    const { floor } = floorAndSill(owner, height);
    if (!outlines.has(floor)) outlines.set(floor, planOutline(object, floor));
    const { x, z } = group.worldToLocal(place);
    return inside(outlines.get(floor), [x, z]);
  };
  const panes = [];
  group.traverseVisible((child) => { if (child.userData.pane) panes.push(child); });
  const result = [];
  let last = performance.now();
  for (const [index, mesh] of panes.entries()) {
    const { key, wing = null, opening = null, part = null, outline, hole = outline, lying = false, reveal } = mesh.userData.pane;
    // The window's own axes in the world: across, up along the glass, out
    const column = (at) => new THREE.Vector3().setFromMatrixColumn(mesh.matrixWorld, at).normalize();
    const across = column(0);
    const [up, normal] = lying ? [column(2).negate(), column(1)] : [column(1), column(2)];
    const tall = Math.max(...outline.map(([, y]) => y));
    // A facade's glass is drawn from its lower edge, a roof window's and a dormer's from the middle
    const foot = new THREE.Vector3().setFromMatrixPosition(mesh.matrixWorld).addScaledVector(up, part ? -tall / 2 : 0).addScaledVector(normal, CLEAR);
    const points = pointsIn(outline);
    const on = ([x, y], out = 0) => foot.clone().addScaledVector(across, x).addScaledVector(up, y).addScaledVector(normal, out);
    const owner = wing === null ? object : wingOwner(object, object.wings[wing]);
    const free = points.map((point) => !opening || !against(owner, openingBottom(owner, opening) + point[1], on(point, AGAINST)));
    if (!free.includes(true)) continue;
    // Those of Sunflow's own lie above the ground
    const well = opening && /^\d+$/.test(key) ? wells(wing, Number(key), opening) : null;
    const base = opening ? openingBottom(owner, opening) : 0;
    /** Sends light from a direction to the glass (seen: unless the horizon hides it); how many of its points the reveal lets it to. */
    const cast = (direction, into, seen = true) => {
      const own = [direction.dot(across), direction.dot(up), direction.dot(normal)];
      let through = 0;
      for (const [index, point] of points.entries()) {
        const at = throughReveal(hole, point, own, reveal);
        if (!at) continue;
        through += 1;
        if (!seen || !free[index]) continue;
        const left = well ? well.out([(opening.offset ?? 0) + at[0], base + at[1], CLEAR], own) : { far: 0, share: 1 };
        if (left?.share) arriving(on(at).addScaledVector(direction, left.far), direction, into, left.share);
      }
      return through;
    };
    const sky = new Float64Array(8);
    let [open, most] = [0, 0];
    for (const ray of skyRays(normal, across, up)) {
      if (ray.y <= 0) continue;
      open += points.length;
      const azimuth = ((site.north ?? 0) + Math.atan2(ray.x, -ray.z) / RAD + 720) % 360;
      most += cast(ray, sky, Math.asin(Math.min(ray.y, 1)) / RAD >= horizonAt(site, azimuth));
    }
    // Over the year, with leaves for one half and without for the other, against what the same window gets with nothing in front:
    // its own reveal is nothing in front
    const seen = CASES.map((which) => (most ? (sky[which * 2] + sky[which * 2 + 1]) / 2 / most : 1));
    for (let at = 0; at < 8; at++) sky[at] = open ? sky[at] / open : 1;
    const albedo = well ? well.floor : groundAround(site, [foot]);
    const suns = new Map();
    const sun = CASES.map(() => new Array(12).fill(0));
    const got = CASES.map(() => new Array(12).fill(0));
    for (const moment of moments) {
      let share = null;
      if (moment.sun.dot(normal) > 0.01) {
        const elevation = Math.asin(moment.sun.y) / RAD;
        const flat = Math.atan2(moment.sun.x, -moment.sun.z) / RAD;
        const cell = Math.floor(elevation / ELEVATION) * 1000 + Math.floor((flat + 360) / AZIMUTH);
        share = suns.get(cell);
        if (!share) {
          share = new Float64Array(8);
          if (elevation >= horizonAt(site, ((site.north ?? 0) + flat + 720) % 360)) cast(moment.sun, share);
          for (let at = 0; at < 8; at++) share[at] /= points.length;
          suns.set(cell, share);
          if (performance.now() - last > PAUSE_MS) {
            progress((index + 0.5) / panes.length);
            await new Promise((resolve) => setTimeout(resolve));
            last = performance.now();
          }
        }
      }
      const leaves = moment.leaves ? 0 : 1;
      for (const which of CASES) {
        const real = caseIn(which, moment.month, location.latitude);
        const reaching = share ? share[real * 2 + leaves] : 0;
        sun[which][moment.month] += reaching / 6 / days[moment.month].size;
        got[which][moment.month] += usualLight(normal, moment, albedo, reaching, sky[real * 2 + leaves]);
      }
    }
    const area = Math.abs(outline.reduce((sum, [x, y], at) => {
      const [nx, ny] = outline[(at + 1) % outline.length];
      return sum + x * ny - nx * y;
    }, 0)) / 2;
    result.push({ key, wing, opening, part, area, sun, light: got, sky: seen });
  }
  progress(1);
  return { windows: result, planned: Boolean(later), awnings: Boolean(out), assumed: assumed.map((object) => object.id) };
}
