/**
 * Windows and doors of a building's facades as plain geometry (metres, no three.js): their outlines,
 * where the frame divides them, the facades they are in, and the windows a facade has on its own.
 * Used alike by the scene's meshes and by the facade view of the editor.
 *
 * A facade is seen from outside: x to the right from its middle, y up from the ground.
 */

const RAD = Math.PI / 180;
const SIZE = { window: [1.2, 1.3, 0.9], door: [1.0, 2.1, 0], french_door: [1.8, 2.1, 0], garage_door: [2.5, 2.2, 0] };
// Straight pieces a round outline is drawn with
const ROUND_STEPS = 32;
const ARCH_STEPS = 18;
// Windows a facade gets without any set by hand: one every so many metres
const AUTO_EVERY = 2.6;
// Room the front door takes at each side of the middle
const DOOR_ROOM = 1.2;

// What a door keeps of itself round its glass
export const STILE = 0.05;

/** Shapes with a top of their own, whose height "rise" sets. */
export const RISING = new Set(["arch", "gable", "slant_left", "slant_right"]);

/** Width, height and sill of an opening, those not set by its type. */
export function openingSize(opening) {
  const [width, height, sill] = SIZE[opening.type ?? "window"] ?? SIZE.window;
  return { width: opening.width ?? width, height: opening.height ?? height, sill: opening.sill ?? sill };
}

/** How much of its height the shaped top of an opening takes. */
export function openingRise(opening) {
  const { width, height } = openingSize(opening);
  return Math.min(opening.rise ?? (opening.shape === "arch" ? width / 2 : height / 3), height);
}

/** The outline of an opening, counterclockwise from its lower left: [x from its middle, y from its lower edge]. */
export function openingOutline(opening) {
  const { width, height } = openingSize(opening);
  const half = width / 2;
  const shape = opening.shape ?? "rectangle";
  const rise = openingRise(opening);
  const low = height - rise;
  if (shape === "round") {
    return Array.from({ length: ROUND_STEPS }, (_, step) => {
      const angle = (step / ROUND_STEPS) * 2 * Math.PI;
      return [half * Math.cos(angle), height / 2 + (height / 2) * Math.sin(angle)];
    });
  }
  if (shape === "polygon" && (opening.points ?? []).length >= 3) return opening.points.map(([x, y]) => [(x - 0.5) * width, y * height]);
  if (shape === "arch") {
    // Part of a circle up to a half one, above that an oval
    const radius = (half * half + rise * rise) / (2 * rise);
    const top = (x) => (rise <= half ? height - radius + Math.sqrt(Math.max(radius * radius - x * x, 0)) : low + rise * Math.sqrt(Math.max(1 - (x / half) ** 2, 0)));
    const arc = Array.from({ length: ARCH_STEPS + 1 }, (_, step) => half * Math.cos((step / ARCH_STEPS) * Math.PI)).map((x) => [x, top(x)]);
    return tidy([[-half, 0], [half, 0], ...arc]);
  }
  if (shape === "gable") return tidy([[-half, 0], [half, 0], [half, low], [0, height], [-half, low]]);
  if (shape === "slant_left") return tidy([[-half, 0], [half, 0], [half, height], [-half, low]]);
  if (shape === "slant_right") return tidy([[-half, 0], [half, 0], [half, low], [-half, height]]);
  return [[-half, 0], [half, 0], [half, height], [-half, height]];
}

/** Whether an opening is closed by a door's leaf or a gate. */
export const isLeaf = (opening) => opening.type === "door" || opening.type === "garage_door";

/** The glass in a door so wide and high, as far as it is inside the door's frame: [x0, y0, x1, y1] from the middle of its lower edge, or null. */
export function glassIn(glass, width, height) {
  const [x, y] = [glass.offset ?? 0, glass.bottom ?? STILE];
  const [x0, x1] = [Math.max(x - glass.width / 2, STILE - width / 2), Math.min(x + glass.width / 2, width / 2 - STILE)];
  const [y0, y1] = [Math.max(y, STILE), Math.min(y + glass.height, height - STILE)];
  return x1 - x0 > 0.01 && y1 - y0 > 0.01 ? [x0, y0, x1, y1] : null;
}

/** What of an outline is on one side of a line across an axis. */
const past = (outline, axis, at, side) => outline.flatMap((a, index) => {
  const b = outline[(index + 1) % outline.length];
  const [p, q] = [side * (a[axis] - at), side * (b[axis] - at)];
  const share = p / (p - q);
  return [...(p >= 0 ? [a] : []), ...(p * q < 0 ? [[a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share]] : [])];
});

/** Where an opening lets light in, as openingOutline: a window all over, a door by its glass; null where it does not. */
export function lightOutline(opening) {
  if (!isLeaf(opening)) return openingOutline(opening);
  const { width, height } = openingSize(opening);
  const glass = opening.glass ? glassIn(opening.glass, width, height) : null;
  if (!glass) return null;
  // The door may be round at the top: the glass keeps to its form, a little smaller for the frame
  const inner = openingOutline(opening).map(([x, y]) => [x * (1 - (2 * STILE) / width), STILE + y * (1 - (2 * STILE) / height)]);
  const [x0, y0, x1, y1] = glass;
  const cut = tidy([[0, x0, 1], [0, x1, -1], [1, y0, 1], [1, y1, -1]].reduce((left, [axis, at, side]) => past(left, axis, at, side), inner));
  return cut.length >= 3 ? cut : null;
}

/** Without corners that fall together (a triangle's sides without height). */
function tidy(points) {
  return points.filter(([x, y], index) => {
    const [px, py] = points[(index + points.length - 1) % points.length];
    return Math.hypot(x - px, y - py) > 0.001;
  });
}

/** Where a line across an outline runs inside it: along x at a height (axis 1), or along y at a place across (axis 0). */
export function crossings(outline, axis, at) {
  const found = [];
  outline.forEach((a, index) => {
    const b = outline[(index + 1) % outline.length];
    if ((a[axis] <= at) === (b[axis] <= at)) return;
    found.push(a[1 - axis] + ((at - a[axis]) / (b[axis] - a[axis])) * (b[1 - axis] - a[1 - axis]));
  });
  found.sort((a, b) => a - b);
  return Array.from({ length: Math.floor(found.length / 2) }, (_, index) => [found[2 * index], found[2 * index + 1]]);
}

/** The bars dividing an opening into its columns and rows, each clipped to the outline: [x0, y0, x1, y1]. */
export function openingBars(opening) {
  const outline = openingOutline(opening);
  const { width, height } = openingSize(opening);
  const [columns, rows] = [opening.columns ?? 1, opening.rows ?? 1];
  const upright = Array.from({ length: columns - 1 }, (_, index) => -width / 2 + (width * (index + 1)) / columns)
    .flatMap((x) => crossings(outline, 0, x).map(([from, to]) => [x, from, x, to]));
  const level = Array.from({ length: rows - 1 }, (_, index) => (height * (index + 1)) / rows)
    .flatMap((y) => crossings(outline, 1, y).map(([from, to]) => [from, y, to, y]));
  return [...upright, ...level];
}

/** How far the outer walls go on above the attic's floor before the roof begins. */
export const kneeOf = (owner) => ((owner.roof?.shape ?? "gable") === "flat" ? 0 : owner.attic?.knee ?? 0);

/** Height of each full floor of a building, from the bottom. */
export function storeys(owner) {
  const floors = Math.max(1, owner.floors ?? 2);
  if ((owner.floor_heights ?? []).length === floors) return [...owner.floor_heights];
  if (owner.wall_height) return Array(floors).fill((owner.wall_height - (owner.plinth ?? 0.3) - kneeOf(owner)) / floors);
  return Array(floors).fill(owner.floor_height ?? 2.8);
}

/** The floor under the ground floor, where a building has a basement. */
export const BASEMENT = -1;
const BASEMENT_HEIGHT = 2.5;

/** The number of a building's attic where it has one to live in: the one after the last full floor; else null. */
export const atticOf = (owner) => (owner.attic && (owner.roof?.shape ?? "gable") !== "flat" ? storeys(owner).length : null);

/** The floors a building has, from the bottom: its basement, the full ones from the ground floor (0), its attic. */
export const floorsOf = (owner) => [...(owner.basement ? [BASEMENT] : []), ...storeys(owner).keys(), ...(atticOf(owner) === null ? [] : [atticOf(owner)])];

/** Whether a building has a floor. */
export const hasFloor = (owner, floor) => floorsOf(owner).includes(floor);

/** How far it is from a floor up to the next one, in the attic to the ridge; undefined above that. */
export const floorHeight = (owner, floor) => (floor === BASEMENT ? owner.basement?.height ?? BASEMENT_HEIGHT : floor === atticOf(owner) ? ridgeOf(owner) - floorBase(owner, floor) : storeys(owner)[floor]);

/** Height of the eaves above the ground: where the outer walls end and the roof begins. */
export const eavesOf = (owner) => floorBase(owner, storeys(owner).length) + kneeOf(owner);

/**
 * The slopes of a building's roof, none for a flat one, as lib/site/build.js (roofOf) draws them: way out and down [x, z],
 * edge: the height of their lower edge, reach: how far that lies from the building's middle, tan: how steep.
 */
export function roofPlanes(owner) {
  const roof = owner.roof ?? {};
  const shape = roof.shape ?? "gable";
  if (shape === "flat") return [];
  const tan = (pitch) => Math.tan(pitch * RAD);
  const overhang = roof.overhang ?? 0.35;
  const front = roof.pitch_front ?? { shed: 20, hip: 30 }[shape] ?? 35;
  const back = shape === "gable" ? roof.pitch_back ?? front : front;
  const edge = eavesOf(owner) - overhang * Math.min(0.2, 0.9 * tan(Math.min(roof.pitch_front ?? (shape === "shed" ? 20 : 35), back)));
  const plane = (way, pitch) => ({ way, edge, reach: (way[0] ? owner.width : owner.depth) / 2 + overhang, tan: tan(pitch) });
  if (shape === "shed") return [plane([0, 1], front)];
  if (shape === "hip") return [[0, 1], [0, -1], [-1, 0], [1, 0]].map((way) => plane(way, front));
  return (roof.ridge ?? "width") === "depth" ? [plane([-1, 0], front), plane([1, 0], back)] : [plane([0, 1], front), plane([0, -1], back)];
}

/** Height of a pitched roof's highest edge above the ground. */
function ridgeOf(owner) {
  const planes = roofPlanes(owner);
  if (planes.length === 1) return planes[0].edge + 2 * planes[0].reach * planes[0].tan;
  // Two slopes that face each other meet over the whole house, of a hip roof those of the shorter side
  return Math.min(...[0, 2].filter((at) => planes[at]).map((at) => {
    const [a, b] = [planes[at], planes[at + 1]];
    return a.edge + (2 * a.reach * a.tan * b.tan) / (a.tan + b.tan || 1);
  }));
}

/** Height of a floor above the ground, less than 0 below it; above the last full floor (in the gable) it goes on with that one's height. */
export function floorBase(owner, floor) {
  if (floor === BASEMENT) return (owner.plinth ?? 0.3) - floorHeight(owner, floor);
  const heights = storeys(owner);
  const full = heights.slice(0, Math.min(floor, heights.length)).reduce((sum, height) => sum + height, 0);
  return (owner.plinth ?? 0.3) + full + Math.max(0, floor - heights.length) * heights.at(-1);
}

/** The height a building's walls begin at: the ground, or the basement's floor. */
export const lowest = (owner) => (owner.basement ? Math.min(floorBase(owner, BASEMENT), 0) : 0);

/** A window as basements have them: small and high under the ceiling. */
export const cellarWindow = (owner) => ({ type: "window", floor: BASEMENT, width: 0.8, height: 0.5, sill: Math.round(Math.max(Math.min(1.4, floorHeight(owner, BASEMENT) - 1), 0) * 100) / 100 });

/** Whether an opening is in the basement. */
export const inBasement = (opening) => (opening.floor ?? 0) === BASEMENT;

/** Height of an opening's lower edge above the ground. */
export function openingBottom(owner, opening) {
  return floorBase(owner, opening.floor ?? 0) + openingSize(opening).sill;
}

/** The floor and sill that put an opening's lower edge at a height above the ground. */
export function floorAndSill(owner, bottom) {
  const floors = storeys(owner).length;
  if (owner.basement && bottom < floorBase(owner, 0) - 0.001) return { floor: BASEMENT, sill: Math.max(0, Math.round((bottom - floorBase(owner, BASEMENT)) * 100) / 100) };
  let floor = 0;
  while (floor < floors && floorBase(owner, floor + 1) <= bottom + 0.001) floor += 1;
  return { floor, sill: Math.max(0, Math.round((bottom - floorBase(owner, floor)) * 100) / 100) };
}

/** A wing as a building of its own, with what it takes over from the main one. */
export function wingOwner(object, wing) {
  const heights = storeys(object);
  const floors = wing.floors ?? heights.length;
  return {
    width: wing.width ?? 5, depth: wing.depth ?? 4, floors, floor_height: heights[0], plinth: object.plinth ?? 0.3,
    // A wing as high as the main house keeps its floors' heights
    floor_heights: floors === heights.length ? heights : [],
    roof: wing.roof ?? { ridge: "depth" }, pv: wing.pv ?? [], openings: wing.openings ?? [], attic: floors === heights.length ? object.attic : null, blank: wing.blank ?? [], windows: object.windows, outer_walls: wing.outer_walls ?? {}, basement: object.basement,
  };
}

/** How long a facade is. */
export function facadeLength(owner, side) {
  return side === "left" || side === "right" ? owner.depth : owner.width;
}

/** The stretches of a facade a building's wings stand against on a floor: [from, to] along it. */
export function covered(owner, side, floor) {
  return (owner.wings ?? []).map((wing) => ({ wing, own: wingOwner(owner, wing) }))
    .filter(({ wing, own }) => (wing.side ?? "right") === side && storeys(own).length > floor)
    .map(({ wing, own }) => [(wing.offset ?? 0) - own.width / 2, (wing.offset ?? 0) + own.width / 2]);
}

/** How far an opening is from the ends of its facade, seen from outside: [left, right]. */
export function cornerGaps(owner, opening) {
  const free = (facadeLength(owner, opening.facade ?? "front") - openingSize(opening).width) / 2;
  return [free + (opening.offset ?? 0), free - (opening.offset ?? 0)];
}

/** The offset that puts an opening so far from the left (0) or right (1) end of its facade, to the millimetre. */
export function offsetFrom(owner, opening, end, gap) {
  const free = (facadeLength(owner, opening.facade ?? "front") - openingSize(opening).width) / 2;
  return Math.round((end ? free - gap : gap - free) * 1000) / 1000 || 0;
}

/** The stretches of a facade on a floor no wing stands against, from left to right: [from, to] along it. */
export function stretches(owner, side, floor) {
  const half = facadeLength(owner, side) / 2;
  const free = [];
  let from = -half;
  for (const [start, end] of covered(owner, side, floor).sort((a, b) => a[0] - b[0])) {
    if (start - from > 0.01) free.push([from, start]);
    from = Math.max(from, end);
  }
  if (half - from > 0.01) free.push([from, half]);
  return free;
}

/** The offset nearest to a wished one where something so wide stands within a facade and not behind a wing; in the middle of what is too short for it. */
export function placeOn(owner, side, floor, width, wished) {
  const half = facadeLength(owner, side) / 2;
  const free = stretches(owner, side, floor);
  const long = free.filter(([from, to]) => to - from > width - 0.001);
  const spots = (long.length ? long : free.length ? free : [[-half, half]])
    .map(([from, to]) => (to - from < width ? (from + to) / 2 : Math.min(Math.max(wished, from + width / 2), to - width / 2)));
  return spots.reduce((best, spot) => (Math.abs(spot - wished) < Math.abs(best - wished) ? spot : best));
}

const AROUND = ["front", "right", "back", "left"];
/** The side of the building a wing's facade looks to: the front of a wing on the right looks to the right. */
export function facing(wing, side) {
  return AROUND[(AROUND.indexOf(side) + AROUND.indexOf(wing.side ?? "right")) % 4];
}

/** Whether an opening lies behind a wing, in whole or in part. */
function isCovered(owner, opening) {
  const [x, half] = [opening.offset ?? 0, openingSize(opening).width / 2];
  return covered(owner, opening.facade ?? "front", opening.floor ?? 0).some(([from, to]) => x + half > from + 0.01 && x - half < to - 0.01);
}

/** The wall of a facade from the ground or the basement's floor up to the roof, gable or slanted top included: its corners from the lower left. */
export function facadeOutline(owner, side) {
  const half = facadeLength(owner, side) / 2;
  const top = eavesOf(owner);
  const low = lowest(owner);
  const roof = owner.roof ?? {};
  const shape = roof.shape ?? "gable";
  const plain = [[-half, low], [half, low], [half, top], [-half, top]];
  const tan = (pitch) => Math.tan(pitch * RAD);
  const across = shape !== "shed" && (roof.ridge ?? "width") === "depth";
  // The slopes run from the roof's edge out on the overhang, as the scene builds them (roofOf in build.js)
  const overhang = roof.overhang ?? 0.35;
  const front = roof.pitch_front ?? (shape === "shed" ? 20 : 35);
  const back = shape === "gable" ? roof.pitch_back ?? front : front;
  const edge = top - overhang * Math.min(0.2, 0.9 * tan(Math.min(front, back)));
  const reach = (across ? owner.width : owner.depth) / 2 + overhang;
  if (shape === "shed") {
    const wall = (z) => edge + (reach - z) * tan(front);
    if (side === "back") return [[-half, low], [half, low], [half, wall(-owner.depth / 2)], [-half, wall(-owner.depth / 2)]];
    if (side === "left") return [[-half, low], [half, low], [half, wall(half)], [-half, wall(-half)]];
    if (side === "right") return [[-half, low], [half, low], [half, wall(-half)], [-half, wall(half)]];
    return plain;
  }
  const gable = across ? side === "front" || side === "back" : side === "left" || side === "right";
  if (shape !== "gable" || !gable) return plain;
  const [a, b] = [tan(front), tan(back)];
  const run = (2 * reach * b) / (a + b || 1);
  const ridge = reach - run;
  // The front slope (with the ridge along the depth the left one) lies at the right end seen from the left and the back
  const sign = side === "left" || side === "back" ? 1 : -1;
  const ends = { [sign]: edge + overhang * a, [-sign]: edge + overhang * b };
  return [[-half, low], [half, low], [half, ends[1]], [sign * ridge, edge + run * a], [-half, ends[-1]]];
}

/** Whether a point lies inside an outline. */
function inside(outline, x, y) {
  return crossings(outline, 1, y).some(([from, to]) => x >= from - 0.01 && x <= to + 0.01);
}

/** Whether an opening reaches past the wall it is in. */
export function sticksOut(owner, opening) {
  const wall = facadeOutline(owner, opening.facade ?? "front");
  const bottom = openingBottom(owner, opening);
  return openingOutline(opening).some(([x, y]) => !inside(wall, x + (opening.offset ?? 0), Math.max(bottom + y - 0.005, lowest(owner) + 0.005)));
}

/** The facades that get windows and a door on their own: without PV lying on them and without openings set by hand above the basement. */
export function autoFacades(owner, attached = false) {
  const taken = new Set([
    ...(owner.blank ?? []),
    // Modules standing out from a wall are a canopy over its windows
    ...(owner.pv ?? []).filter((array) => !(array.tilt > 0)).map((array) => array.surface.replace("facade_", "")), ...(owner.openings ?? []).filter((opening) => !inBasement(opening)).map((opening) => opening.facade ?? "front"),
  ]);
  return ["front", "back", "left", "right"].filter((side) => !taken.has(side) && !(attached && side === "back"));
}

/** The openings a facade shows on its own: evenly spread windows on each floor, and the door at the front. */
export function autoOpenings(owner, side, attached = false) {
  if (!autoFacades(owner, attached).includes(side)) return [];
  const length = facadeLength(owner, side);
  const door = side === "front" && !attached;
  const count = Math.max(1, Math.floor(length / AUTO_EVERY));
  const list = door ? [{ facade: side, type: "door", floor: 0, offset: 0, width: 1.1, height: 2.15 }] : [];
  const seen = () => list.filter((opening) => !isCovered(owner, opening));
  if ((owner.windows ?? "auto") !== "auto") return seen();
  for (let floor = 0; floor < storeys(owner).length; floor++) {
    for (let index = 0; index < count; index++) {
      const offset = Math.round((-length / 2 + (length / count) * (index + 0.5)) * 100) / 100;
      if (door && floor === 0 && Math.abs(offset) < DOOR_ROOM) continue;
      list.push({ facade: side, type: "window", floor, offset, width: 1.1, height: 1.3, sill: 0.9 });
    }
  }
  return seen();
}

/** Whether a window is one Sunflow spread over its facade, also when it was taken over with others there: nobody has said it is where it is. */
export function isSpread(owner, opening, attached = false) {
  const side = opening.facade ?? "front";
  const same = (one, other) => ["type", "floor", "offset"].every((key) => (one[key] ?? 0) === (other[key] ?? 0))
    && Object.entries(openingSize(one)).every(([key, value]) => value === openingSize(other)[key]);
  return opening.type === "window" && !opening.name && (opening.shape ?? "rectangle") === "rectangle"
    && autoOpenings({ ...owner, openings: [], blank: [], pv: [] }, side, attached).some((guess) => same(guess, opening));
}

/** Whether two openings of one facade overlap (by their width and height). */
function overlap(owner, a, b) {
  const box = (opening) => {
    const { width, height } = openingSize(opening);
    const [x, y] = [opening.offset ?? 0, openingBottom(owner, opening)];
    return [x - width / 2, y, x + width / 2, y + height];
  };
  const [p, q] = [box(a), box(b)];
  return p[0] < q[2] - 0.01 && q[0] < p[2] - 0.01 && p[1] < q[3] - 0.01 && q[1] < p[3] - 0.01;
}

/** Whether an opening finds room: inside its wall, not behind a wing and clear of the others there. */
export function hasRoom(owner, opening) {
  return !sticksOut(owner, opening) && !isCovered(owner, opening) && !(owner.openings ?? []).some((other) => (other.facade ?? "front") === opening.facade && overlap(owner, other, opening));
}

/** The free place nearest to where an opening should go on its floor; where it should go when there is none. */
export function freePlace(owner, opening) {
  const wanted = opening.offset ?? 0;
  const half = facadeLength(owner, opening.facade) / 2;
  for (let away = 0; away <= 2 * half; away += 0.1) {
    for (const offset of [wanted + away, wanted - away]) {
      const placed = { ...opening, offset: Math.round(offset * 100) / 100 };
      if (Math.abs(offset) <= half && hasRoom(owner, placed)) return placed;
    }
  }
  return opening;
}
