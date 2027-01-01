/**
 * How bright the rooms of a building are on a grey day, and when the sun comes in, as it stands and with what is planned.
 * Light straight from the windows is summed place by place (daylight.js); what floor, walls and ceiling throw back is one value
 * per room, shared between rooms through passages and glass doors and between storeys through the openings of stairs; near one a
 * place gets that of the room behind it. What falls straight on an opening from the windows above lights the room below evenly from
 * there: the steps scatter it. Rays ask what stands outside.
 *
 * For a time of the year and the day the same shares are taken of the light outside at that time: of the grey sky, or of a clear
 * one, evenly blue, with the sun. The sun's patches are found place by place, what they throw back is one value per room.
 *
 * Windows in the ground look into their light well first (well-light.js).
 *
 * In an attic the windows of its slopes and dormers count like those of its walls, each in a frame of its own, and only places at
 * least as high as living space begins.
 *
 * Windows marked with a shutter lose the glass behind it, from the top down, as far as it is lowered.
 *
 * What it leaves out: furniture and curtains. The numbers serve to
 * compare, not to prove a room's daylight.
 */
import * as THREE from "../../../vendor/three/three.module.js";
import { HEIGHTS, ROOF, ceilingOf, partsOfRoof, seesUnder } from "./attic.js";
import { BARE, COMPARED, TABLE, READING, angled, brightness, ceilingSeen, clearOutside, doorLight, glassParts, greyOutside, greySky, median, paneSeen, solved, throughWalls, throughWindow } from "./daylight.js";
import { beyond, boundsUnder, fitting, gapsIn } from "./interior.js";
import { atticOf, crossings, floorBase, floorHeight, floorsOf, isSpread, lightOutline, wingOwner } from "./openings.js";
import { along, area, clearOutline, distance, doorPane, doorWall, facadePlace, heading, innerAt, innerWalls, inside, isOpen, isPlanned, joined, middle, nearest, outerWalls, planOf, planOpenings, shellOf, thickAt } from "./rooms.js";
import { groundAround, horizonAt, light, skyRays, sunCells, usualYear } from "./shading.js";
import { openingsIn, stairsOn } from "./stairs.js";
import { sceneDirection, sunPosition } from "./sun.js";
import { wellLights } from "./well-light.js";
import { AWNING, PLANNED, caseIn, pointsIn, surroundings, throughReveal } from "./window-light.js";

const RAD = Math.PI / 180;
const PAUSE_MS = 40;
// Rays start this far in front of the wall
const CLEAR = 0.06;
// The ceiling's thickness, and up to where walls count as low
const CEILING = 0.3;
const HALFWAY = 1.5;
// Steeper than any slope it is the cheek of a dormer
const STEEPEST = 3;
const BACK = { floor: 0.2, wall: 0.5, ceiling: 0.7, window: 0.12 };
// Light coming up from the ground outside: what the glass takes of it by its angles, and how much of the ground is in the light
const FROM_BELOW = 0.367;
const GROUND = 0.85;
// Places in a room are this far apart; its number is taken away from the walls by this much (metres)
const STEP = 0.25;
const BAND = 0.3;
// As window-light.js numbers them: bit 1 with the planned modules, bit 2 with the awnings out
const CASES = [0, PLANNED, AWNING, PLANNED | AWNING];
// The calendar's half hours, from when to when, and the direct light from which the sun counts (W/m²)
export const FROM_HOUR = 5;
export const SLOTS = 34;
const SUN_FROM = 120;
const ELEVATION = 2.5;
const AZIMUTH = 5;
const SHARE = 0.25;
// Where in a cell of a room's places the sun is looked for (shares of the cell), and how far in front of a window the ground is (metres)
const WITHIN = [-0.25, 0.25];
const FRONT = [0.7, 2, 4.5];
// How thick the front wall of a dormer is round its window, and how far into it a room is looked for behind it (metres)
const DORMER_WALL = 0.12;
const BEHIND = [0.05, 0.5, 1, 1.5];
// What the steps in it leave of the light through the opening of stairs, and how many places are looked at across one
const STEPS = 0.5;
const OVER_STAIRS = 4;
// A window in a flat roof has a shaft, so high at most (metres). What of the light that meets its white walls still gets down, by the shaft's height and
// width: fitted to rays followed through shafts of 0.6 to 2 m
const SHAFT = 1.2;
const scattered = (height, wide, deep) => 0.42 * Math.exp((-0.48 * height * (wide + deep)) / (2 * wide * deep));
const PANES = [-0.375, -0.125, 0.125, 0.375];
// With less of its height free a shutter is down (metres)
const SLIT = 0.05;
// A door is looked at in so many upright parts
const PARTS = 4;
// The rays of a window's half of the sky (x to its right, y up, z out), and those of them above level
const HALF = skyRays(new THREE.Vector3(0, 0, 1), new THREE.Vector3(1, 0, 0), new THREE.Vector3(0, 1, 0));
const OVER = HALF.filter((ray) => ray.y > 0);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** A place [x, height over the floor, z] in a window's frame: [across, up, how deep behind the outside of its wall or roof]. */
function seenFrom({ mid, foot, right, axes }, [x, height, z]) {
  const off = [x - mid[0], height - foot, z - mid[1]];
  return [off[0] * right[0] + off[2] * right[1], dot(off, axes.up), -dot(off, axes.out)];
}
/** The way back: a place of its frame as [x, height over the floor, z]. */
const placeAt = ({ mid, foot, right, axes: { up, out } }, x, y, deep) => [
  mid[0] + right[0] * x + up[0] * y - out[0] * deep, foot + up[1] * y - out[1] * deep, mid[1] + right[1] * x + up[2] * y - out[2] * deep,
];

/** How far the shutters before a room's windows are down, from 0 (up) to 1, by which room is behind each of their points: one number for the building, or by "floor/room" ({} or null: all up). */
const loweredOn = (shutters, floor, plan) => (behind) => (typeof shutters === "number" ? shutters : shutters?.[`${floor}/${plan.rooms[behind.find((room) => room >= 0)]?.id}`] ?? 0);

/** The windows of a floor as they are in its walls, those that overlap counted once, each in a frame of its own (see daylight.js); in a light well with well: {across, up: its place in the well's frame, light, hidden: the share of what it sees above level that is the well}. */
function windowsOf(object, floor, group, plan, shell, high, wells, lowered) {
  const turn = (x, y, z) => new THREE.Vector3(x, y, z).transformDirection(group.matrixWorld);
  return outerWalls(shell).flatMap(({ a, b, by: outer }) => {
    const way = heading(a, b);
    const into = [-way[1], way[0]];
    const bounds = floor === atticOf(object) ? boundsUnder(object, a, way) : [];
    return fitting(gapsIn(object, floor, a, b), distance(a, b), high, bounds).flatMap((entry) => {
      const { opening, fill, outline: opened } = entry;
      const whole = fill === "glass" ? opened : entry.glass;
      if (!whole) return [];
      const roomsAt = (points) => points.map((p) => plan.rooms.findIndex((room) => inside(room.points, along(along(a, way, p[0]), into, outer + 0.05))));
      const down = fill === "glass" && opening.shutter ? lowered(roomsAt(pointsIn(whole))) : 0;
      const [foot, head] = entry.reach;
      const edge = head - down * (head - foot);
      // A window may reach up from the floor below: here its shutter is down before it is there
      if (down && edge - Math.max(foot, Math.min(...whole.map(([, y]) => y))) < SLIT) return [{ shut: true, behind: roomsAt(pointsIn(whole)) }];
      const [gap, free] = [whole, opened].map((outline) => (down ? beyond(outline, [0, -1], -edge) : outline));
      const xs = gap.map(([x]) => x);
      const ys = gap.map(([, y]) => y);
      const middle = (Math.min(...xs) + Math.max(...xs)) / 2;
      // Seen from outside its right is this wall's way back
      const own = gap.map(([x, y]) => [middle - x, y]);
      const hole = free.map(([x, y]) => [middle - x, y]);
      const span = (axis) => [Math.min(...hole.map((p) => p[axis])), Math.max(...hole.map((p) => p[axis]))];
      const [[left, right_], [low, top]] = [span(0), span(1)];
      const right = [-way[0], -way[1]];
      const mid = along(a, way, middle);
      const [x1, y0, y1] = [Math.max(...xs) - middle, Math.min(...ys), Math.max(...ys)];
      const points = pointsIn(own);
      const light = wells(entry.wing, entry.index, opening);
      const place = facadePlace(object, entry.wing, opening.facade ?? "front");
      const from = place(0, 0);
      const well = light && { light, across: (mid[0] - from[0]) * right[0] + (mid[1] - from[1]) * right[1], up: floorBase(object, floor) };
      if (well) well.hidden = OVER.filter(({ x, y, z }) => !well.light.out([well.across, well.up + (y0 + y1) / 2, CLEAR], [x, y, z])).length / OVER.length;
      return [{
        outline: own, x0: -x1, x1, y0, y1, hole: { outline: hole, x0: left, x1: right_, y0: low, y1: top }, reveal: Math.min(opening.reveal ?? 0.15, outer - 0.02), outer, well, mid, into, right, points, foot: 0, past: 0, rise: [1, 0], rays: OVER, axes: { up: [0, 1, 0], out: [-into[0], 0, -into[1]] }, area: Math.abs(area(own)),
        through: fill === "glass" ? throughWindow({ width: 2 * x1, height: y1 - y0, columns: opening.columns, rows: opening.rows }) : BARE,
        across: turn(right[0], 0, right[1]), up: turn(0, 1, 0), out: turn(-into[0], 0, -into[1]),
        // Which room is behind each of its points: a wall may end at a window
        behind: points.map(([x]) => plan.rooms.findIndex((room) => inside(room.points, along(along(mid, right, x), into, outer + 0.05)))),
      }];
    });
  });
}

/** The windows in the slopes and dormers of an attic in the same terms, rise: how much height their frame's up and out gain, past: how far behind the facade they are. */
function roofWindowsOf(object, floor, group, plan, lowered) {
  const base = floorBase(object, floor);
  const back = group.matrixWorld.clone().invert();
  const turn = ([x, y, z]) => new THREE.Vector3(x, y, z).transformDirection(group.matrixWorld);
  const flat = object.attic.ceiling ?? Infinity;
  const found = [];
  group.traverse((child) => {
    const { pane } = child.userData;
    if (!pane?.part || (pane.wing ?? null) !== null) return;
    const place = back.clone().multiply(child.matrixWorld);
    const column = (at) => new THREE.Vector3().setFromMatrixColumn(place, at).normalize();
    const [up, out] = pane.lying ? [column(2).negate(), column(1)] : [column(1), column(2)];
    const across = column(0);
    const { reveal } = pane;
    const outer = pane.lying ? ROOF : DORMER_WALL;
    const centre = new THREE.Vector3().setFromMatrixPosition(place).addScaledVector(out, -pane.lift);
    const [[x0], [x1], [, tall]] = pane.outline;
    // A dormer's is told over the floor like one in a wall; of one in a slope what is above a level ceiling lights nobody
    const foot = pane.lying ? centre.y - base : 0;
    const shift = pane.lying ? 0 : centre.y - base;
    const [y0, y1] = [shift - tall / 2, Math.min(shift + tall / 2, (flat - foot + outer * out.y) / up.y)];
    if (y1 - y0 < 0.1) return;
    const outline = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
    const level = Math.hypot(out.x, out.z);
    const into = [-out.x / level, -out.z / level];
    const rise = [up.y, out.y];
    const window = {
      outline, x0, x1, y0, y1, hole: { outline, x0, x1, y0, y1 }, reveal, outer, well: null, roofed: true, mid: [centre.x, centre.z], foot, into, right: [across.x, across.z], axes: { up: [...up], out: [...out] },
      points: pointsIn(outline), area: (x1 - x0) * (y1 - y0), through: throughWindow({ width: x1 - x0, height: y1 - y0 }), rise, rays: pane.lying ? HALF.filter(({ y, z }) => y * rise[0] + z * rise[1] > 0) : OVER,
      past: Math.max(0, (Math.abs(into[0]) > 0.5 ? object.width : object.depth) / 2 + centre.x * into[0] + centre.z * into[1]), across: turn([...across]), up: turn([...up]), out: turn([...out]),
    };
    const roomsAt = () => window.points.map(([x, y]) => {
      const rooms = BEHIND.map((more) => placeAt(window, x, y, outer + more)).map(([px, , pz]) => plan.rooms.findIndex((room) => inside(room.points, [px, pz])));
      return rooms.find((room) => room >= 0) ?? -1;
    });
    window.behind = roomsAt();
    if (!window.behind.some((room) => room >= 0)) return;
    const down = pane.part.shutter ? lowered(window.behind) : 0;
    const edge = Math.min(y1, shift + tall / 2 - down * tall);
    if (edge - y0 < SLIT) found.push({ shut: true, behind: window.behind });
    else {
      if (edge < y1) {
        const free = [[x0, y0], [x1, y0], [x1, edge], [x0, edge]];
        Object.assign(window, { outline: free, y1: edge, hole: { ...window.hole, outline: free, y1: edge }, points: pointsIn(free), area: (x1 - x0) * (edge - y0) });
        window.behind = roomsAt();
      }
      found.push(window);
    }
  });
  return found;
}

/**
 * The windows in a flat roof over a floor, each in a frame of its own (x and z of the house, and up): {roof, box, area, low: the ceiling's height over
 * the floor, top: the glass's, y: the glass's in the house, scattered: what its shaft's walls let down, through, points on it, behind: which room is below each}.
 */
function skylightsOf(object, floor, group, plan, lowered) {
  const [base, high] = [floorBase(object, floor), floorHeight(object, floor)];
  const back = group.matrixWorld.clone().invert();
  const turn = (x, y, z) => new THREE.Vector3(x, y, z).transformDirection(group.matrixWorld);
  const found = [];
  group.traverse((child) => {
    const { pane } = child.userData;
    if (!pane?.lying) return;
    const place = back.clone().multiply(child.matrixWorld);
    const { x: cx, y, z: cz } = new THREE.Vector3().setFromMatrixPosition(place);
    const top = y - base;
    if (Math.abs(new THREE.Vector3().setFromMatrixColumn(place, 1).normalize().y) < 0.999 || top < high || top > high + SHAFT) return;
    const [[left], [right], [, height]] = pane.outline;
    // On a wing it may lie turned
    const across = new THREE.Vector3().setFromMatrixColumn(place, 0);
    const [wide, deep] = Math.abs(across.x) > Math.abs(across.z) ? [right - left, height] : [height, right - left];
    const points = PANES.flatMap((a) => PANES.map((b) => [cx + a * wide, cz + b * deep]));
    const behind = points.map((p) => plan.rooms.findIndex((room) => inside(room.points, p)));
    const open = 1 - (pane.part?.shutter ? lowered(behind) : 0);
    if (open * height < SLIT) {
      found.push({ shut: true, behind });
      return;
    }
    // Deep in its shaft it hardly matters which part of the glass is free
    found.push({
      roof: true, box: [cx - wide / 2, cz - deep / 2, cx + wide / 2, cz + deep / 2], area: wide * deep, low: high - CEILING, top, y, scattered: scattered(top - high + CEILING, wide, deep), through: open * throughWindow({ width: wide, height: deep }),
      points, behind, across: turn(1, 0, 0), up: turn(0, 0, 1), out: turn(0, 1, 0),
    });
  });
  return found.filter(({ behind }) => behind.some((room) => room >= 0));
}

/** Where a ray through a window in the roof is at a height over the floor: from a point on its glass against a direction [x, z, up]. */
const belowGlass = ({ top }, [x, z], [dx, dz, up], height) => [x - (dx * (top - height)) / up, z - (dz * (top - height)) / up];
const inBox = ([x, z]) => ([x0, z0, x1, z1]) => x > x0 && x < x1 && z > z0 && z < z1;
/** Whether light from a direction gets past the shaft of a window in the roof from a point on its glass. */
const getsDown = (skylight, point, direction) => inBox(belowGlass(skylight, point, direction, skylight.low))(skylight.box);

/** Everything about a floor its light needs, worked out from the scene as it stands. */
function floorOf(object, floor, group, wells, shutters = null) {
  const shell = shellOf(object, floor);
  const whole = planOf(object, floor);
  // Where there is no basement there is no room
  const dug = whole.rooms.flatMap((room, index) => (room.undug ? [] : [index]));
  const plan = { ...whole, rooms: dug.map((index) => whole.rooms[index]) };
  const now = (index) => (dug.includes(index) ? dug.indexOf(index) : null);
  const pieces = innerWalls(whole, shell.outline).map((wall) => ({ ...wall, rooms: wall.rooms.map(now) }));
  const height = floorHeight(object, floor);
  const ceiling = floor === atticOf(object) ? ceilingOf(object) : null;
  const lowered = loweredOn(shutters, floor, plan);
  const windows = [...windowsOf(object, floor, group, plan, shell, height, wells, lowered), ...(ceiling ? roofWindowsOf(object, floor, group, plan, lowered) : [])];
  const skylights = ceiling ? [] : skylightsOf(object, floor, group, plan, lowered);
  const isFree = ({ shut }) => !shut;
  /** A door as high as the slope over it leaves it. */
  const under = (door, { a, b }) => {
    const way = heading(a, b);
    const over = Math.min(...[-1, -0.5, 0, 0.5, 1].map((side) => ceiling(along(door.at, way, (side * door.width) / 2))));
    return { ...door, height: Math.max(Math.min(door.height ?? 2.05, over - 0.05), 0.1) };
  };
  return {
    floor, plan, shell, base: floorBase(object, floor), high: height - (ceiling ? 0 : CEILING), ceiling,
    // Between two places under slopes alone there is no roof; where a dormer is there may be
    hidden: ceiling && partsOfRoof(object).some((part) => part.height) ? (p, q) => !seesUnder(ceiling, p, q) : null,
    // Where no wall is, a passage as long and as high as it would be
    walls: pieces.map((wall) => (isOpen(shell.inner, wall.a, wall.b)
      ? { ...wall, thick: 0, open: true, doors: [{ at: middle(wall.a, wall.b), type: "open", width: distance(wall.a, wall.b), height: height - CEILING }] }
      : { ...wall, thick: innerAt(shell.inner, wall.a, wall.b), doors: plan.doors.filter((door) => doorWall(pieces, door) === wall).map((door) => (ceiling ? under(door, wall) : door)) })),
    windows: windows.filter(isFree), skylights: skylights.filter(isFree), shut: [...windows, ...skylights].filter(({ shut }) => shut),
  };
}

/** Asks what arrives at a place outside from a direction in the scene: [free with leaves, without, modules, awning]; null where nothing does. */
const arriving = ({ now, later, out }) => (place, direction) => {
  const free = light(place, direction, now);
  if (!free.on && !free.off) return null;
  return [free.on, free.off, later ? light(place, direction, later).on : 1, out ? light(place, direction, out).on : 1];
};

/** The same at a window's outside from a direction in its frame; from one in a light well with a fifth: how bright the well is where the direction meets it. */
function asker({ site }, group, base, outside) {
  const direction = new THREE.Vector3();
  const place = new THREE.Vector3();
  const arrives = arriving(outside);
  /** From so far along the ray: where one from a light well leaves the ground. */
  const beyond = (window, x, y, [across, up, away], far) => {
    direction.set(0, 0, 0).addScaledVector(window.across, across).addScaledVector(window.up, up).addScaledVector(window.out, away);
    const azimuth = ((site.north ?? 0) + Math.atan2(direction.x, -direction.z) / RAD + 720) % 360;
    if (Math.asin(Math.min(direction.y, 1)) / RAD < horizonAt(site, azimuth)) return null;
    if (window.roof) place.set(x, window.y + CLEAR, y);
    else {
      const [px, height, pz] = placeAt(window, x, y, -CLEAR);
      place.set(px, base + height, pz);
    }
    place.applyMatrix4(group.matrixWorld).addScaledVector(direction, far);
    return arrives(place, direction);
  };
  return (window, [x, y], way) => {
    if (!window.well) return beyond(window, x, y, way, 0);
    const { across, up, light: { out, wall } } = window.well;
    const left = out([across + x, up + y, CLEAR], way);
    // The bars of a grating are as bright as the walls
    const found = left?.share ? beyond(window, x, y, way, left.far) : null;
    if (left?.share === 1) return found;
    return found ? [found[0] * left.share, found[1] * left.share, found[2], found[3], wall] : [0, 0, 1, 1, wall];
  };
}

/** A pause now and then, so the page stays usable; false where nobody waits for the result any more. */
function breather(progress, alive) {
  let last = performance.now();
  return async (done) => {
    if (performance.now() - last < PAUSE_MS) return true;
    progress(done);
    await new Promise((resolve) => setTimeout(resolve));
    last = performance.now();
    return alive();
  };
}

/** The rooms of a floor that no wall parts, as lists of their numbers: light is thrown about in them as in one. */
function spacesOf({ plan, walls }) {
  const spaces = plan.rooms.map((_, index) => [index]);
  for (const { open, rooms } of walls) {
    const [one, other] = rooms.map((room) => spaces.findIndex((space) => space.includes(room)));
    if (open && one >= 0 && other >= 0 && one !== other) spaces[one].push(...spaces.splice(other, 1, [])[0]);
  }
  return spaces.filter((space) => space.length);
}

/** Outlines side by side as few as they can be: one, unless they lie round another. */
function merged(rings) {
  for (const [at, ring] of rings.entries()) {
    for (let other = at + 1; other < rings.length; other++) {
      const both = joined(ring, rings[other]);
      if (both) return merged([both, ...rings.filter((_, index) => index !== at && index !== other)]);
    }
  }
  return rings;
}

/** The openings of stairs between the floors worked out: {above, below: [which floor of them, which room], box, open: as large as light finds it, places over it}. */
function shaftsIn(object, views) {
  return views.flatMap((view, above) => {
    const below = views.findIndex(({ floor }) => floor === view.floor - 1);
    if (below < 0) return [];
    return openingsIn(object, view.floor).flatMap(({ boxes }) => boxes).flatMap((box) => {
      const [x0, z0, x1, z1] = box;
      const roomIn = (which) => views[which].plan.rooms.findIndex((room) => inside(room.points, [(x0 + x1) / 2, (z0 + z1) / 2]));
      const [upper, lower] = [roomIn(above), roomIn(below)];
      if (upper < 0 || lower < 0) return [];
      const at = Array.from({ length: OVER_STAIRS }, (_, index) => (index + 0.5) / OVER_STAIRS);
      return [{ above: [above, upper], below: [below, lower], box, open: STEPS * (x1 - x0) * (z1 - z0), places: at.flatMap((a) => at.map((b) => [x0 + a * (x1 - x0), z0 + b * (z1 - z0)])) }];
    });
  });
}

/** What comes into a floor's rooms by the windows, as shares of the light outside, a value per room: grey and blue (of the sky alone, per case), lift (from the ground); glass: how much of it there is. */
function broughtIn({ site }, group, view, seen) {
  const { plan, base, windows, skylights } = view;
  const down = plan.rooms.map(() => CASES.map(() => 0));
  const blue = plan.rooms.map(() => CASES.map(() => 0));
  const lift = plan.rooms.map(() => 0);
  const glass = plan.rooms.map(() => 0);
  for (const window of windows) {
    const got = CASES.map(() => 0);
    const clearly = CASES.map(() => 0);
    for (const ray of window.rays) {
      const own = [ray.x, ray.y, ray.z];
      for (const point of window.points) {
        const at = throughReveal(window.hole.outline, point, own, window.reveal);
        if (at) seen(window, at, own, angled(ray.z) * greySky(ray.y * window.rise[0] + ray.z * window.rise[1]), angled(ray.z), got, clearly);
      }
    }
    const foot = group.localToWorld(new THREE.Vector3(window.mid[0], base, window.mid[1]));
    const up = window.through * window.area * FROM_BELOW * (1 - window.rise[1]) * (window.well ? window.well.light.floor : GROUND * groundAround(site, [foot]));
    const inner = window.behind.filter((room) => room >= 0);
    window.fromGround = up;
    for (const room of inner) {
      const part = (window.through * window.area) / (HALF.length * window.points.length) / inner.length;
      for (const which of CASES) {
        down[room][which] += part * got[which];
        blue[room][which] += part * clearly[which];
      }
      lift[room] += up / inner.length;
      glass[room] += window.area / inner.length;
    }
  }
  for (const skylight of skylights) {
    // What gets down past the shaft at once, and what its walls scatter
    const [free, walls] = [0, 1].map(() => [0, 1].map(() => CASES.map(() => 0)));
    let past = 0;
    for (const { x, y, z } of HALF) {
      const own = [x, y, z];
      for (const point of skylight.points) {
        const direct = getsDown(skylight, point, own);
        const into = direct ? free : walls;
        past += direct ? 1 : 0;
        seen(skylight, point, own, angled(z) * greySky(z), angled(z), into[0], into[1]);
      }
    }
    const each = skylight.through / (HALF.length * skylight.points.length);
    // How bright the opening in the ceiling is by what is scattered, under a grey sky and a blue one; and how much brighter its walls alone are, as through the rest one sees the glass
    skylight.glow = walls.map((got) => got.map((value) => value * each * skylight.scattered));
    skylight.brighter = 1 / Math.max(1 - past / (HALF.length * skylight.points.length), 0.05);
    for (const room of skylight.behind) {
      if (room < 0) continue;
      const part = skylight.area / skylight.points.length;
      for (const which of CASES) {
        down[room][which] += part * (free[0][which] * each + skylight.glow[0][which]);
        blue[room][which] += part * (free[1][which] * each + skylight.glow[1][which]);
      }
    }
  }
  const cases = (rooms) => CASES.map((which) => rooms.map((room) => room[which]));
  return { grey: cases(down), blue: cases(blue), lift, glass };
}

/**
 * How light that comes into the rooms of all floors is thrown about in them: a function of what falls down and up in each (a list per
 * floor of a value per room), the same list back. Rooms without a wall between them have the same, or the light would change at a
 * line where nothing stands.
 */
function thrownAbout(floors, shafts) {
  const sizes = floors.map(({ view, clears, glass }) => spacesIn(view, clears, glass));
  const starts = sizes.map((_, floor) => sizes.slice(0, floor).reduce((sum, { sized }) => sum + sized.length, 0));
  const all = sizes.flatMap(({ sized }) => sized);
  const matrix = all.map((space, a) => all.map((_, b) => (a === b ? space.kept : 0)));
  const exchange = (one, other, open) => {
    matrix[one][other] -= open;
    matrix[other][one] -= open;
  };
  sizes.forEach(({ doors }, floor) => doors.forEach(([one, other, open]) => exchange(starts[floor] + one, starts[floor] + other, open)));
  for (const { above, below, open } of shafts) {
    const [one, other] = [above, below].map(([floor, room]) => starts[floor] + sizes[floor].spaceOf[room]);
    exchange(one, other, open);
    // Where it is there is no floor and no ceiling
    matrix[one][one] += open * BACK.floor;
    matrix[other][other] += open * BACK.ceiling;
  }
  return (down, up) => {
    const right = sizes.flatMap(({ spaces, sized }, floor) => {
      const sum = (values, space) => space.reduce((total, index) => total + values[floor][index], 0);
      return sized.map(({ low, high }, at) => sum(down, spaces[at]) * low + sum(up, spaces[at]) * high);
    });
    const found = solved(matrix, right);
    return sizes.map(({ spaceOf }, floor) => spaceOf.map((space) => found[starts[floor] + space]));
  };
}

/** What a space under slopes keeps of the light thrown about in it, as spacesIn tells it: its walls and its ceiling as large as the roof leaves them. */
function underSlopes(outlines, sides, lit, ceiling, floor, panes) {
  const wallOf = ([p, q]) => {
    const long = distance(p, q);
    const count = Math.max(1, Math.round(long / STEP));
    const heights = Array.from({ length: count }, (_, at) => Math.max(ceiling(along(p, heading(p, q), ((at + 0.5) * long) / count)), 0));
    return [heights.reduce((sum, height) => sum + Math.min(height, HALFWAY), 0), heights.reduce((sum, height) => sum + Math.max(height - HALFWAY, 0), 0)].map((sum) => (sum * long) / count);
  };
  const sum = (list, part) => list.reduce((total, side) => total + wallOf(side)[part], 0);
  const [lower, upper] = [0, 1].map((part) => sum(sides, part));
  const brightest = lit.map((side) => [wallOf(side)[0], wallOf(side)[1]]).sort((a, b) => b[0] + b[1] - a[0] - a[1])[0] ?? [0, 0];
  // The roof over a square metre of floor: by how much it rises over a hand's breadth
  const slants = outlines.flatMap((ring) => {
    const { x0, z0, nx, nz, dx, dz } = gridOver(ring);
    return Array.from({ length: nx * nz }, (_, at) => [x0 + ((at % nx) + 0.5) * dx, z0 + (Math.floor(at / nx) + 0.5) * dz]).filter((p) => inside(ring, p))
      .map(([x, z]) => Math.hypot(1, ...[[0.05, 0], [0, 0.05]].map(([a, b]) => (ceiling([x + a, z + b]) - ceiling([x - a, z - b])) / 0.1))).map((slant) => Math.min(slant, STEEPEST));
  });
  const top = floor * (slants.length ? slants.reduce((total, slant) => total + slant, 0) / slants.length : 1);
  const mean = (size, back, wall) => (size * back + wall * BACK.wall) / (size + wall);
  const kept = floor + top + lower + upper - floor * BACK.floor - top * BACK.ceiling - Math.max(lower + upper - panes, 0) * BACK.wall - panes * BACK.window;
  return { kept, low: mean(floor, BACK.floor, lower - brightest[0]), high: mean(top, BACK.ceiling, upper - brightest[1]) };
}

/** The spaces of a floor as light is thrown about in them: {spaces, spaceOf each room, sized: what each keeps of it, doors: [one, other, how large] between them}. */
function spacesIn(view, clears, glass) {
  const { plan, shell, high, windows, walls, ceiling } = view;
  const spaces = spacesOf(view);
  const spaceOf = plan.rooms.map((_, index) => spaces.findIndex((space) => space.includes(index)));
  const sized = spaces.map((space) => {
    const outlines = space.length === 1 ? [clears[space[0]]]
      : merged(space.map((index) => plan.rooms[index].points)).map((ring) => clearOutline(ring, shell.outline, shell.outer, shell.inner));
    const floor = outlines.reduce((sum, ring) => sum + area(ring), 0);
    const sides = outlines.flatMap((ring) => ring.map((p, at) => [p, ring[(at + 1) % ring.length]]));
    const panes = space.reduce((sum, index) => sum + glass[index], 0);
    const rim = sides.reduce((sum, [p, q]) => sum + distance(p, q), 0);
    // The wall the light comes in by gets none of it
    const lit = sides.filter(([p, q]) => windows.some((window) => !window.roofed && window.behind.some((room) => space.includes(room)) && nearest(along(window.mid, window.into, window.outer), p, q).away < 0.05));
    if (ceiling) return underSlopes(outlines, sides, lit, ceiling, floor, panes);
    const side = rim - Math.max(0, ...lit.map(([p, q]) => distance(p, q)));
    const mean = (own, tall) => (floor * own + side * tall * BACK.wall) / (floor + side * tall);
    const whole = 2 * floor + rim * high;
    const kept = whole - floor * (BACK.floor + BACK.ceiling) - Math.max(rim * high - panes, 0) * BACK.wall - panes * BACK.window;
    return { kept, low: mean(BACK.floor, HALFWAY), high: mean(BACK.ceiling, Math.max(high - HALFWAY, 0.5)) };
  });
  const passages = walls.flatMap(({ a, b, rooms: between, doors }) => {
    const [one, other] = between.map((room) => spaceOf[room]);
    if (one === undefined || other === undefined || one === other) return [];
    return doors.map((door) => {
      const [x0, y0, x1, y1] = doorPane(door, heading(a, b)) ?? [0, 0, 0, 0];
      return [one, other, (x1 - x0) * (y1 - y0) * doorLight(door)];
    });
  });
  return { spaces, spaceOf, sized, doors: passages };
}

/** What falls down into the rooms of all floors with what comes to them by the openings of stairs (falls: a value per opening). */
const withFalls = (down, shafts, falls) => down.map((rooms, floor) => rooms.map((value, room) => shafts.reduce((sum, { below, open }, index) => (
  below[0] === floor && below[1] === room ? sum + open * falls[index] : sum), value)));

/** The doors and passages of a room light comes through: {other: the room behind, a, way: from where and where to the wall runs, panes: its parts [x0, y0, x1, y1] along it, share}. */
const lookingOut = ({ walls }, index) => walls.filter(({ rooms, open }) => !open && rooms.includes(index) && rooms.every((room) => room !== null)).flatMap(({ a, b, rooms, doors }) => {
  const way = heading(a, b);
  return doors.filter((door) => doorLight(door) && doorPane(door, way)).map((door) => {
    const [x0, y0, x1, y1] = doorPane(door, way);
    const middle = (door.at[0] - a[0]) * way[0] + (door.at[1] - a[1]) * way[1];
    const wide = (x1 - x0) / PARTS;
    return { other: rooms.find((room) => room !== index), a, way, share: doorLight(door), panes: Array.from({ length: PARTS }, (_, at) => [middle + x0 + at * wide, y0, middle + x0 + (at + 1) * wide, y1]) };
  });
});

/** What of the light thrown about a place gets from elsewhere: {rooms: [[floor, room, share]] behind its room's doors and above the openings of stairs, shafts: [[opening, share]]}. */
function seenElsewhere(doors, shafts, clear, p, floor, high) {
  const over = shafts.map(({ index, above, box: [x0, z0, x1, z1] }) => {
    const share = inside(clear, middle(p, [(x0 + x1) / 2, (z0 + z1) / 2])) ? STEPS * ceilingSeen(high, x0 - p[0], x1 - p[0], z0 - p[1], z1 - p[1]) : 0;
    return { index, above, share };
  }).filter(({ share }) => share > 0);
  return { rooms: [...seenBehind(doors, clear, p).map((entry) => [floor, ...entry]), ...over.map(({ above, share }) => [...above, share])], shafts: over.map(({ index, share }) => [index, share]) };
}

/** What of it comes from the rooms behind its room's doors: [[room, share]]. */
function seenBehind(doors, clear, p) {
  return doors.map(({ other, a, way, share, panes }) => {
    const [at, away] = [(p[0] - a[0]) * way[0] + (p[1] - a[1]) * way[1], (p[1] - a[1]) * way[0] - (p[0] - a[0]) * way[1]];
    const whole = panes.reduce((sum, [x0, y0, x1, y1]) => {
      // Round a corner of the room the door is out of sight
      const half = middle(p, along(a, way, (x0 + x1) / 2));
      return sum + (inside(clear, half) ? paneSeen(away, x0 - at, x1 - at, y0 - TABLE, y1 - TABLE) : 0);
    }, 0);
    return [other, whole * share];
  }).filter(([, share]) => share > 0);
}

const NOTHING = { rooms: [], shafts: [] };
/** The light thrown about at a place in a room, of a value per floor and room and one per opening of stairs: its own room's, and as far as it sees them that of others. */
function mixed(values, falls, [floor, room], elsewhere = NOTHING) {
  const own = values[floor][room];
  return elsewhere.shafts.reduce((sum, [index, share]) => sum + share * falls[index], elsewhere.rooms.reduce((sum, [at, other, share]) => sum + share * (values[at][other] - own), own));
}

/** Places over a room, STEP apart: {x0, z0, dx, dz, nx, nz}. */
function gridOver(ring) {
  const [xs, zs] = [ring.map(([x]) => x), ring.map(([, z]) => z)];
  const [x0, z0] = [Math.min(...xs), Math.min(...zs)];
  const [width, depth] = [Math.max(...xs) - x0, Math.max(...zs) - z0];
  const [nx, nz] = [width, depth].map((size) => Math.max(1, Math.round(size / STEP)));
  return { x0, z0, nx, nz, dx: width / nx, dz: depth / nz };
}

/** The sun at a moment: {direction in the scene, sine of its height, leaves: whether the trees carry them}. */
function sunAt({ site, location }, moment) {
  const { elevation, azimuth } = sunPosition(moment, location.latitude, location.longitude);
  const season = (moment.getMonth() + (location.latitude < 0 ? 6 : 0)) % 12;
  const flat = sceneDirection(azimuth, site.north ?? 0);
  return { direction: new THREE.Vector3(flat.x, Math.tan(elevation * RAD), flat.z).normalize(), sine: Math.sin(elevation * RAD), leaves: season >= 4 && season <= 9 };
}

/** Where a ray that meets a window's glass at a point leaves its wall or roof inside. */
const beside = ([x, y], [across, up, out], { outer, reveal }) => [x - (across * (outer + 0.02 - reveal)) / out, y - (up * (outer + 0.02 - reveal)) / out];

/** A place told in the frame of a window's light well, in the house's. */
function inHouse(window, [across, up, away]) {
  const [x, z] = along(along(window.mid, window.right, across - window.well.across), window.into, -away);
  return new THREE.Vector3(x, up, z);
}

/**
 * What the sun brings into a floor's rooms, as shares of its light on a face turned to it: low and up (per case a value per room, what
 * falls on its floor and what comes up from the lit ground), falls (per case what falls on each opening of stairs in the floor) and, where asked for,
 * patches (per case and room a value per place).
 */
function sunIn(view, { ask, arrives, group, clears, grids, holes }, { direction, sine, leaves }, patches = true) {
  const { walls, windows, skylights, hidden } = view;
  const none = () => CASES.map(() => clears.map(() => 0));
  const [low, up] = [none(), none()];
  const falls = CASES.map(() => holes.map(() => 0));
  const found = patches ? CASES.map(() => grids.map(({ nx, nz }) => new Float32Array(nx * nz))) : null;
  const shares = (got) => CASES.map((which) => (got ? got[leaves ? 0 : 1] * (which & PLANNED ? got[2] : 1) * (which & AWNING ? got[3] : 1) : 0));
  /** Adds what lights places (lit: what of the sun a window lets to one at a height) to the openings of stairs, and to those at the height of a table. */
  const fallsOn = (lit) => holes.forEach((places, hole) => {
    for (const p of places) lit(p, 0)?.forEach((got, which) => { falls[which][hole] += got / places.length; });
  });
  const shinesOn = (lit) => {
    clears.forEach((clear, room) => {
      const { x0, z0, nx, nz, dx, dz } = grids[room];
      for (let place = 0; place < nx * nz; place++) {
        for (const right of WITHIN) {
          for (const front of WITHIN) {
            const p = [x0 + ((place % nx) + 0.5 + right) * dx, z0 + (Math.floor(place / nx) + 0.5 + front) * dz];
            if (!inside(clear, p)) continue;
            lit(p, TABLE)?.forEach((got, which) => { found[which][room][place] += got / WITHIN.length ** 2; });
          }
        }
      }
    });
  };
  for (const window of windows) {
    const rooms = window.behind.filter((room) => room >= 0);
    // The light well it is in, all of it lit by what sun falls in: from below, and from its walls above level
    if (window.well) {
      const { light: well, hidden } = window.well;
      const falling = well.through([direction.dot(window.across), direction.y, direction.dot(window.out)]);
      const got = shares(falling ? arrives(group.localToWorld(inHouse(window, well.top)), direction) : null);
      for (const room of rooms) {
        for (const which of CASES) {
          const bright = (window.through * window.area * FROM_BELOW * well.sun * falling * sine * got[which]) / rooms.length;
          up[which][room] += bright;
          low[which][room] += bright * hidden;
        }
      }
    }
    // The ground in front of it, as far as the sun gets there
    for (const away of window.well ? [] : FRONT) {
      const [x, z] = along(window.mid, window.into, -away - window.past);
      const got = shares(arrives(group.localToWorld(new THREE.Vector3(x, 0.05, z)), direction));
      for (const room of rooms) for (const which of CASES) up[which][room] += (window.fromGround * sine * got[which]) / FRONT.length / rooms.length;
    }
    const own = [direction.dot(window.across), direction.dot(window.up), direction.dot(window.out)];
    if (own[2] < 0.01) continue;
    const inwards = [-own[0], -own[1], own[2]];
    const bright = window.through * angled(own[2]);
    const reaching = (point) => {
      const at = throughReveal(window.hole.outline, point, own, window.reveal);
      return at && throughReveal(window.hole.outline, point, inwards, window.outer - window.reveal) ? at : null;
    };
    window.points.forEach((point, index) => {
      const at = window.behind[index] >= 0 && reaching(point);
      if (!at) return;
      const got = shares(ask(window, at, own));
      for (const which of CASES) low[which][window.behind[index]] += (bright * own[2] * window.area * got[which]) / window.points.length;
    });
    /** What of the sun gets by this window to a place at a height over the floor. */
    const lit = (p, height) => {
      const from = seenFrom(window, [p[0], height, p[1]]);
      const long = (from[2] - window.reveal) / own[2];
      const point = [from[0] + own[0] * long, from[1] + own[1] * long];
      if (long <= 0 || point[0] < window.x0 || point[0] > window.x1 || point[1] < window.y0 || point[1] > window.y1) return null;
      if (!crossings(window.outline, 1, point[1]).some(([from, to]) => point[0] >= from && point[0] <= to)) return null;
      const at = reaching(point);
      if (!at) return null;
      if (hidden?.([p[0], height, p[1]], placeAt(window, ...beside(point, own, window), window.outer + 0.02))) return null;
      const share = throughWalls(walls, [p[0], height, p[1]], placeAt(window, point[0], point[1], window.reveal));
      return share ? shares(ask(window, at, own)).map((got) => bright * sine * share * got) : null;
    };
    fallsOn(lit);
    if (patches) shinesOn(lit);
  }
  for (const skylight of sine > 0.01 ? skylights : []) {
    const own = [direction.dot(skylight.across), direction.dot(skylight.up), direction.dot(skylight.out)];
    const bright = skylight.through * angled(sine) * sine;
    skylight.points.forEach((point, index) => {
      const room = skylight.behind[index];
      if (room < 0) return;
      const part = (bright * skylight.area * (getsDown(skylight, point, own) ? 1 : skylight.scattered)) / skylight.points.length;
      shares(ask(skylight, point, own)).forEach((got, which) => { low[which][room] += part * got; });
    });
    /** What of the sun gets by it to a place at a height over the floor. */
    const lit = (p, height) => {
      const point = [p[0] + (own[0] * (skylight.top - height)) / own[2], p[1] + (own[1] * (skylight.top - height)) / own[2]];
      if (!inBox(point)(skylight.box) || !getsDown(skylight, point, own)) return null;
      const [x, z] = belowGlass(skylight, point, own, skylight.low);
      const share = throughWalls(walls, [p[0], height, p[1]], [x, skylight.low, z]);
      return share ? shares(ask(skylight, point, own)).map((got) => bright * share * got) : null;
    };
    fallsOn(lit);
    if (patches) shinesOn(lit);
  }
  return { low, up, falls, patches: found };
}

/** The same for all floors told (those left out: none), thrown about between them: {back: per case a value per floor and room, falls: per case one per opening of stairs, patches: per floor}. */
function sunOver(parts, shafts, spread, sun, { patches = true, only = null } = {}) {
  const found = parts.map(({ view, tools }, floor) => (!only || only.has(floor) ? sunIn(view, tools, sun, patches) : null));
  const each = (key, which) => parts.map(({ view }, floor) => found[floor]?.[key][which] ?? view.plan.rooms.map(() => 0));
  const falls = CASES.map((which) => shafts.map(({ above: [floor] }, index) => found[floor]?.falls[which][parts[floor].shafts.indexOf(index)] ?? 0));
  return { back: CASES.map((which) => spread(withFalls(each("low", which), shafts, falls[which]), each("up", which))), falls, patches: found.map((floor) => floor?.patches) };
}

/**
 * The brightness of every divided floor of a building: {planned, assumed, alone, floors: [{floor, footprints, windows, openings,
 * rooms}]}, a room as {id, name, clear, grid, values, median, read, windows, assumed, frontDoor, stairs}. values, median and read
 * (the area bright enough to read, m²) are told for the cases of window-light.js: bit 1 with what is planned, bit 2 with the awnings out. Null when nobody waits for it any more.
 *
 * With a place on earth also at(moment, clear, alive), the floors as they are at a time under a grey or a clear sky ({outside: lux there,
 * floors}; values as before, a hundredth of the lux), and calendar(floor, clear, alive), each room's median by id: [case][month][half
 * hour from FROM_HOUR]. Medians are without the sun's patches.
 */
export async function roomLight(scene, progress = () => {}, alive = () => true) {
  const { site, groups, id } = scene;
  const group = groups.get(id);
  group.updateMatrixWorld(true);
  const { object } = group.userData;
  const outside = surroundings(scene);
  const wells = wellLights(site, object);
  const floors = floorsOf(object).filter((floor) => isPlanned(object, floor)).map((floor) => floorOf(object, floor, group, wells, scene.shutters));
  const footprints = outside.footprints(group);
  const breathe = breather(progress, alive);
  const total = floors.reduce((sum, { plan }) => sum + plan.rooms.length, 0);
  let done = 0;
  const result = [];
  const shafts = shaftsIn(object, floors);
  const parts = floors.map((view, number) => {
    const { plan, shell, base, walls, windows, skylights, hidden } = view;
    const ask = asker(scene, group, base, outside);
    /** Adds what a direction brings to all cases, under a grey sky and an evenly blue one. */
    const seen = (window, at, direction, bright, all, into, clearly, times = 1) => {
      const found = ask(window, at, direction);
      // Of a year's grey days half are with leaves on the trees
      const [free, modules, awning] = [found ? (found[0] + found[1]) / 2 : 0, found ? found[2] : 1, found ? found[3] : 1];
      const standing = found?.[4];
      const [grey, blue] = [brightness(bright, all, free, modules, awning, standing), brightness(all, all, free, modules, awning, standing)];
      for (const which of CASES) {
        into[which] += grey[which] * times;
        clearly[which] += blue[which] * times;
      }
    };
    const clears = plan.rooms.map((room) => clearOutline(room.points, shell.outline, shell.outer, shell.inner));
    /** Adds the light that comes straight from the windows to a place at a height over the floor. */
    const straight = (p, height, got, clearly) => {
      for (const window of windows) {
        const place = [p[0], height, p[1]];
        const [px, py, deep] = seenFrom(window, place);
        const isSeen = hidden && ((x, y) => !hidden(place, placeAt(window, ...beside([x, y], [x - px, y - py, deep - window.reveal], window), window.outer + 0.02)));
        for (const part of glassParts(window, window.outer, px, py, deep, isSeen)) {
          const share = throughWalls(walls, place, placeAt(window, part.x, part.y, window.reveal));
          if (share) seen(window, part.at, part.dir, part.sky, part.all, got, clearly, window.through * share);
        }
      }
      for (const skylight of skylights) {
        const { box: [x0, z0, x1, z1], top, low, glow, brighter } = skylight;
        const centre = [(x0 + x1) / 2, (z0 + z1) / 2];
        // The part of the opening one sees the glass through, from here
        const nearer = (low - height) / (top - height);
        const [a0, a1] = [Math.max(x0 - p[0], (x0 - p[0]) * nearer), Math.min(x1 - p[0], (x1 - p[0]) * nearer)];
        const [b0, b1] = [Math.max(z0 - p[1], (z0 - p[1]) * nearer), Math.min(z1 - p[1], (z1 - p[1]) * nearer)];
        const sides = ceilingSeen(low - height, x0 - p[0], x1 - p[0], z0 - p[1], z1 - p[1]) - (a1 > a0 && b1 > b0 ? ceilingSeen(low - height, a0, a1, b0, b1) : 0);
        const share = throughWalls(walls, [p[0], height, p[1]], [centre[0], low, centre[1]]) * sides * brighter;
        for (const which of CASES) {
          got[which] += glow[0][which] * share;
          clearly[which] += glow[1][which] * share;
        }
        // and the part of the glass one sees through it
        const farther = 1 / nearer;
        const [g0, g1] = [Math.max(x0, p[0] + (x0 - p[0]) * farther), Math.min(x1, p[0] + (x1 - p[0]) * farther)];
        const [h0, h1] = [Math.max(z0, p[1] + (z0 - p[1]) * farther), Math.min(z1, p[1] + (z1 - p[1]) * farther)];
        const size = Math.max(g1 - g0, 0) * Math.max(h1 - h0, 0);
        for (const point of size ? PANES.flatMap((a) => PANES.map((b) => [(g0 + g1) / 2 + a * (g1 - g0), (h0 + h1) / 2 + b * (h1 - h0)])) : []) {
          const long = Math.hypot(point[0] - p[0], point[1] - p[1], top - height);
          const own = [(point[0] - p[0]) / long, (point[1] - p[1]) / long, (top - height) / long];
          const [x, z] = belowGlass(skylight, point, own, low);
          const open = throughWalls(walls, [p[0], height, p[1]], [x, low, z]);
          const bright = (own[2] ** 2 * angled(own[2]) * size) / PANES.length ** 2 / long ** 2 / Math.PI;
          if (open) seen(skylight, point, own, bright * greySky(own[2]), bright, got, clearly, skylight.through * open);
        }
      }
    };
    const own = [...shafts.keys()].filter((index) => shafts[index].above[0] === number);
    const tools = { ask, arrives: arriving(outside), group, clears, grids: clears.map(gridOver), holes: own.map((index) => shafts[index].places) };
    return { view, clears, straight, shafts: own, tools, ...broughtIn(scene, group, view, seen) };
  });
  const spread = thrownAbout(parts, shafts);
  // What falls straight on the openings of stairs, on average over each
  const falls = shafts.map(({ above: [floor], places }) => {
    const [grey, blue] = [0, 1].map(() => CASES.map(() => 0));
    for (const p of places) parts[floor].straight(p, 0, grey, blue);
    return [grey, blue].map((got) => got.map((value) => value / places.length));
  });
  const fallen = [0, 1].map((sky) => CASES.map((which) => falls.map((found) => found[sky][which])));
  const none = parts.map(({ lift }) => lift.map(() => 0));
  const lifts = parts.map(({ lift }) => lift);
  const each = (key, which) => parts.map((part) => part[key][which]);
  const back = {
    grey: CASES.map((which) => spread(withFalls(each("grey", which), shafts, fallen[0][which]), lifts)), blue: CASES.map((which) => spread(withFalls(each("blue", which), shafts, fallen[1][which]), none)),
    ground: spread(none, lifts),
  };
  for (const [number, { view, clears, straight, tools }] of parts.entries()) {
    const { floor, plan, shell, windows, skylights, shut, ceiling } = view;
    const openings = planOpenings(object, floor);
    const holes = openingsIn(object, floor).flatMap(({ boxes }) => boxes);
    /** What of a room's outer walls something is in: the entries whose middle it is behind. */
    const behind = (index) => openings.filter(({ a, b }) => {
      const way = heading(a, b);
      const middle = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      return [1, -1].some((sign) => inside(plan.rooms[index].points, along(middle, [-way[1] * sign, way[0] * sign], thickAt(shell.outer, middle) + 0.05)));
    });
    const rooms = [];
    for (const [index, room] of plan.rooms.entries()) {
      const clear = clears[index];
      const grid = tools.grids[index];
      const upstairs = shafts.map((shaft, at) => ({ ...shaft, index: at })).filter(({ below }) => below[0] === number && below[1] === index);
      const doors = lookingOut(view, index);
      const others = [];
      const [values, blue] = [0, 1].map(() => CASES.map(() => new Float32Array(grid.nx * grid.nz).fill(NaN)));
      const band = Math.min(BAND, (grid.nx * grid.dx) / 4, (grid.nz * grid.dz) / 4);
      const counted = [];
      const every = [];
      for (let row = 0; row < grid.nz; row++) {
        for (let column = 0; column < grid.nx; column++) {
          const p = [grid.x0 + (column + 0.5) * grid.dx, grid.z0 + (row + 0.5) * grid.dz];
          if (!inside(clear, p) || (ceiling && ceiling(p) < HEIGHTS[0])) continue;
          const at = row * grid.nx + column;
          others[at] = seenElsewhere(doors, upstairs, clear, p, number, floorHeight(object, floor) - TABLE);
          const got = CASES.map((which) => mixed(back.grey[which], fallen[0][which], [number, index], others[at]));
          const clearly = CASES.map((which) => mixed(back.blue[which], fallen[1][which], [number, index], others[at]));
          straight(p, TABLE, got, clearly);
          for (const which of CASES) {
            values[which][at] = 100 * got[which];
            blue[which][at] = 100 * clearly[which];
          }
          if (holes.some(inBox(p))) continue;
          every.push(at);
          if (clear.every((a, edge) => nearest(p, a, clear[(edge + 1) % clear.length]).away >= band - 1e-6)) counted.push(at);
        }
        if (!await breathe((done + row / grid.nz) / total)) return null;
      }
      done += 1;
      const chosen = counted.length ? counted : every;
      const own = behind(index);
      const steps = [...stairsOn(object, floor).map(({ corners }) => corners.flat()), ...(floor > 0 ? holes : [])].some(([x0, z0, x1, z1]) => inside(clear, [(x0 + x1) / 2, (z0 + z1) / 2]));
      const glass = own.filter(({ opening }) => lightOutline(opening));
      const owner = (wing) => (wing === null ? object : wingOwner(object, object.wings[wing]));
      rooms.push({
        id: room.id, name: room.name, clear, grid, values, blue, every, others, medianBlue: CASES.map((which) => over(chosen, blue[which])),
        median: CASES.map((which) => over(chosen, values[which])), read: readable(every, values, grid),
        windows: [...windows, ...skylights, ...shut].filter((window) => window.behind.includes(index)).length, shut: shut.filter((window) => window.behind.includes(index)).length,
        assumed: glass.some(({ index: at, opening, wing }) => at === null || isSpread(owner(wing), opening, wing !== null)),
        frontDoor: own.some(({ opening }) => opening.type === "door" && !lightOutline(opening)),
        stairs: steps, linked: shafts.some(({ above, below }) => [above, below].some(([at, which]) => at === number && which === index)),
      });
    }
    result.push({ floor, footprints, holes, isAttic: Boolean(ceiling), skylights: ceiling ? partsOfRoof(object).filter(({ part }) => part.window !== false).map(({ box }) => box) : skylights.map(({ box }) => box), windows: openings.map(({ a, b, opening }) => ({ a, b, glass: Boolean(lightOutline(opening)) })), rooms });
  }
  progress(1);
  const others = site.objects.some((other) => other.id !== id && ["building", "obstacle", "tree", "garage"].includes(other.kind)) || (site.horizon ?? []).length > 0;
  const times = scene.location ? timed(scene, result, { parts, shafts, spread, ground: back.ground }) : {};
  return { planned: Boolean(outside.later), assumed: outside.assumed, alone: !others, floors: result, ...times };
}

const over = (places, values) => (places.length ? median(places.map((at) => values[at])) : 0);
/** The area bright enough to read, per case (m²). */
const readable = (places, values, { dx, dz }) => values.map((own) => places.filter((at) => own[at] >= READING).length * dx * dz);

/** The brightness of floors worked out for comparison at a time of the year and the day: see roomLight. */
function timed(scene, floors, { parts, shafts, spread, ground }) {
  const unlit = shafts.map(() => 0);
  /** Per case a room's light in hundreds of lux: of its share of the grey sky, or of the blue sky, the ground and the sun. */
  const lit = (sun, clear, room, inSun) => {
    if (!clear) return (which, grey) => (grey * greyOutside(sun.sine)) / COMPARED;
    const outside = clearOutside(sun.sine);
    return (which, _, blue, elsewhere) => (blue * outside.sky) / COMPARED + (mixed(ground, unlit, room, elsewhere) * outside.sky + mixed(inSun.back[which], inSun.falls[which], room, elsewhere) * outside.sun) / 100;
  };
  return {
    async at(moment, clear, alive = () => true) {
      const sun = sunAt(scene, moment);
      const breathe = breather(() => {}, alive);
      const found = [];
      const inSun = clear && sun.sine > 0 ? sunOver(parts, shafts, spread, sun) : null;
      for (const [number, floor] of floors.entries()) {
        if (!await breathe(0)) return null;
        found.push({ ...floor, rooms: floor.rooms.map((room, index) => {
          const share = sun.sine > 0 ? lit(sun, clear, [number, index], inSun) : () => 0;
          const beam = inSun ? clearOutside(sun.sine).sun / 100 : 0;
          const real = CASES.map((which) => caseIn(which, moment.getMonth(), scene.location.latitude));
          const values = real.map((which) => room.values[which].map((grey, at) => share(which, grey, room.blue[which][at], room.others[at]) + (beam && beam * inSun.patches[number][which][index][at])));
          return { ...room, values, median: real.map((which) => share(which, room.median[which], room.medianBlue[which])), read: readable(room.every, values, room.grid) };
        }) });
      }
      const outside = clearOutside(sun.sine);
      return { outside: clear ? outside.sky + outside.sun * Math.max(sun.sine, 0) : greyOutside(sun.sine), floors: found };
    },
    async calendar(number, clear, alive = () => true) {
      const at = floors.findIndex(({ floor }) => floor === number);
      // Light from other floors counts as far as stairs lead
      const only = new Set([at]);
      for (let size = 0; size < only.size;) {
        size = only.size;
        for (const { above: [one], below: [other] } of shafts) if (only.has(one) || only.has(other)) only.add(one).add(other);
      }
      const { rooms } = floors[at];
      const breathe = breather(() => {}, alive);
      const found = rooms.map(() => CASES.map(() => Array.from({ length: 12 }, () => new Array(SLOTS).fill(0))));
      for (let month = 0; month < 12; month++) {
        for (let slot = 0; slot < SLOTS; slot++) {
          const sun = sunAt(scene, momentAt(month, slot));
          if (sun.sine <= 0) continue;
          const inSun = clear ? sunOver(parts, shafts, spread, sun, { patches: false, only }) : null;
          rooms.forEach((room, index) => {
            const share = lit(sun, clear, [at, index], inSun);
            for (const which of CASES) {
              const real = caseIn(which, month, scene.location.latitude);
              found[index][which][month][slot] = share(real, room.median[real], room.medianBlue[real]);
            }
          });
          if (!await breathe(0)) return null;
        }
      }
      return Object.fromEntries(rooms.map(({ id }, index) => [id, found[index]]));
    },
  };
}

/** The moment a half hour of the calendar stands for: on the 15th of its month, by the clock of this place. */
export const MINUTE = 10;
export const momentAt = (month, slot) => new Date(new Date().getFullYear(), month, 15, FROM_HOUR, slot * 30 + MINUTE);

/** What of the light of a clear year comes into a room by a window at an hour: a moment is strong with a quarter of the glass lit, weak with less. */
const strength = (lit, glass) => (lit <= 0 ? 0 : lit >= SHARE * glass ? 2 : 1);

/**
 * When the sun comes into a room under a clear sky, for the cases of window-light.js (bit 1 planned, bit 2 awnings out):
 * {slots: [case][month][half hour from FROM_HOUR] 0 none, 1 weak, 2 strong, hours: [case][month] hours a day,
 * glass: [case][month] lit glass times hours a day (m² h), windows}. Null when nobody waits for it any more.
 */
export async function roomSun(scene, floor, roomId, progress = () => {}, alive = () => true) {
  const { site, groups, id, location } = scene;
  const group = groups.get(id);
  group.updateMatrixWorld(true);
  const { object } = group.userData;
  const outside = surroundings(scene);
  const { plan, shell, base, windows: upright, skylights } = floorOf(object, floor, group, wellLights(site, object), scene.shutters);
  const index = plan.rooms.findIndex((room) => room.id === roomId);
  const windows = [...upright, ...skylights].map((window) => ({ ...window, points: window.points.filter((_, at) => window.behind[at] === index), whole: window.points.length })).filter(({ points }) => points.length);
  const glass = windows.reduce((sum, window) => sum + (window.area * window.points.length) / window.whole, 0);
  const ask = asker(scene, group, base, outside);
  const breathe = breather(progress, alive);
  const moments = usualYear(site, location, sunCells(location.latitude, location.longitude), false);
  const days = Array.from({ length: 12 }, () => new Set());
  for (const moment of moments) days[moment.month].add(moment.day);
  const counts = CASES.map(() => Array.from({ length: 12 }, () => Array.from({ length: SLOTS }, () => [0, 0])));
  const [hours, lit] = [0, 1].map(() => CASES.map(() => new Array(12).fill(0)));
  const known = new Map();
  for (const [at, moment] of moments.entries()) {
    if (moment.direct < SUN_FROM) continue;
    const cell = `${Math.floor(Math.asin(moment.sun.y) / RAD / ELEVATION)}|${Math.floor((Math.atan2(moment.sun.x, -moment.sun.z) / RAD + 360) / AZIMUTH)}`;
    let shares = known.get(cell);
    if (!shares) {
      // Per window the lit share of the glass before this room: with leaves and without, for each case
      shares = windows.map((window) => {
        const own = [moment.sun.dot(window.across), moment.sun.dot(window.up), moment.sun.dot(window.out)];
        const found = new Float64Array(8);
        if (own[2] < 0.01) return found;
        for (const point of window.points) {
          const leaves = window.roof ? getsDown(window, point, own) && point : throughReveal(window.hole.outline, point, own, window.reveal);
          if (!leaves || (!window.roof && !throughReveal(window.hole.outline, point, [-own[0], -own[1], own[2]], window.outer - window.reveal))) continue;
          const got = ask(window, leaves, own);
          if (!got) continue;
          for (const which of CASES) {
            const share = ((which & PLANNED ? got[2] : 1) * (which & AWNING ? got[3] : 1)) / window.points.length;
            found[which * 2] += got[0] * share;
            found[which * 2 + 1] += got[1] * share;
          }
        }
        return found;
      });
      known.set(cell, shares);
      if (!await breathe(at / moments.length)) return null;
    }
    const slot = Math.floor(moment.minute / 30) - FROM_HOUR * 2;
    for (const which of CASES) {
      const share = (window) => shares[window][caseIn(which, moment.month, location.latitude) * 2 + (moment.leaves ? 0 : 1)];
      if (!windows.some((_, window) => share(window) >= SHARE)) continue;
      const amount = windows.reduce((sum, window, of) => sum + ((window.area * window.points.length) / window.whole) * share(of), 0);
      hours[which][moment.month] += 1 / 6 / days[moment.month].size;
      lit[which][moment.month] += amount / 6 / days[moment.month].size;
      const count = counts[which][moment.month][slot];
      if (!count) continue;
      count[0] += 1;
      if (strength(amount, glass) === 2) count[1] += 1;
    }
  }
  progress(1);
  const slots = counts.map((months) => months.map((month, at) => month.map(([some, strong]) => {
    // Three moments in a half hour on each of the month's days
    const half = (days[at].size * 3) / 2;
    return strong >= half ? 2 : some >= half ? 1 : 0;
  })));
  return { slots, hours, glass: lit, windows: windows.length };
}

