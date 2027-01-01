/** Random houses and what users do with their plans, the same on every run: what does not hold after any step. */
import * as R from "../../frontend/src/lib/site/rooms.js";
import { parts, problems, step } from "./plans.mjs";

const SIDES = ["front", "right", "back", "left"];

/** Random numbers from 0 to 1 (mulberry32). */
function numbers(seed) {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state);
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 2 ** 32;
  };
}

/** Random houses, steps in their plans and changes of their outside; lengths in steps of 5 cm, or of a metre through so many. */
export function chance(seed, fine = 20) {
  const next = numbers(seed);
  const length = (from, to) => Math.round((from + next() * (to - from)) * fine) / fine;
  const one = (list) => list[Math.floor(next() * list.length)];
  // Drawn apart, so the houses stay the ones they were
  const own = numbers(seed + 1e6);
  const apart = numbers(seed + 2e6);
  const thick = (sides) => Object.fromEntries(sides.filter(() => own() < 0.3).map((side) => [side, [0.175, 0.24, 0.5][Math.floor(own() * 3)]]));
  const wing = (house, side) => {
    const long = side === "left" || side === "right" ? house.depth : house.width;
    const width = length(1.5, long * 1.1);
    // Room for a door between it and the house; one in four is flush with a corner
    const most = (long + width) / 2 - 1.4;
    return { side, width, depth: length(1.5, 6), floors: one([1, 2]), offset: next() < 0.25 ? (long - width) / 2 : length(-most, most), outer_walls: thick(["front", "left", "right"]) };
  };
  return {
    one,
    house() {
      const walls = { width: length(5, 14), depth: length(5, 12), floors: 2, outer_wall: one([0.24, 0.36, 0.425]), inner_wall: one([0.1, 0.115, 0.24]), outer_walls: thick(SIDES) };
      return { ...walls, wings: SIDES.filter(() => next() < 0.4).map((side) => wing(walls, side)) };
    },
    step(house, floor) {
      const [[x0, z0], , [x1, z1]] = one(parts(house, floor));
      const at = [length(x0 + 0.1, x1 - 0.1), length(z0 + 0.1, z1 - 0.1)];
      const [sideways, deep] = [one(["left", "right"]), one(["front", "back"])];
      return one([
        ["wall", at, "x"], ["wall", at, "z"], ["wall", at, "x"], ["wall", at, "z"], ["corner", at, sideways, deep], ["corner", at, deep, sideways],
        ["move", at, length(-2.5, 2.5)], ["move", at, length(-0.5, 0.5)], ["door", at], ["door", at], ["remove", at],
      ]);
    },
    /** Now and then a wall of another thickness or as the others again, or none between two rooms. */
    thick(house, floor) {
      const [[x0, z0], , [x1, z1]] = parts(house, floor)[0];
      const at = [x0 + own() * (x1 - x0), z0 + own() * (z1 - z0)];
      if (own() < 0.15) return ["open", at, own() < 0.8];
      return own() < 0.35 ? ["thick", at, [0.07, 0.175, 0.24, 0.3, null][Math.floor(own() * 5)]] : null;
    },
    /** Now and then only the part of a wall at one room moved. */
    part(house, floor) {
      const [[x0, z0], , [x1, z1]] = parts(house, floor)[0];
      const at = [x0 + apart() * (x1 - x0), z0 + apart() * (z1 - z0)];
      const by = Math.round((apart() - 0.5) * 2 * fine) / fine;
      return apart() < 0.5 ? ["part", at, by, at] : null;
    },
    change(house) {
      const which = Math.floor(next() * house.wings.length);
      const changed = (what) => ({ wings: house.wings.map((entry, index) => (index === which ? { ...entry, ...what(entry) } : entry)) });
      return one([
        () => ({ width: Math.max(house.width + length(-1.5, 1.5), 4) }), () => ({ depth: Math.max(house.depth + length(-1.5, 1.5), 4) }),
        () => changed((entry) => ({ width: Math.max(entry.width + length(-1, 1), 1.5) })), () => changed((entry) => ({ depth: Math.max(entry.depth + length(-1, 2), 1.5) })),
        () => changed((entry) => ({ offset: entry.offset + length(-1, 1) })), () => changed(() => ({ side: one(SIDES) })),
        () => ({ wings: house.wings.filter((_, index) => index !== which) }), () => ({ wings: [...house.wings, wing(house, one(SIDES))] }),
      ])();
    },
  };
}

/**
 * Steps in the plans of random houses, then changes of their outside, each checked: how many did something (done), what
 * did not hold with all it takes to see it again (found), and the houses as they are in the end.
 */
export function run(first, count, { steps = 14, changes = 4, fine } = {}) {
  const [found, houses] = [[], []];
  let done = 0;
  for (let seed = first; seed < first + count; seed++) {
    const luck = chance(seed, fine);
    const floor = luck.one([0, 0, 1]);
    let house = luck.house();
    let plan = R.planOf(house, floor);
    let bad = problems(house, floor, plan);
    for (let index = 0; index < steps && !bad.length; index++) {
      const what = luck.step(house, floor);
      const now = step(house, floor, plan, what);
      if (!now) continue;
      done += 1;
      bad = problems(house, floor, now);
      if (bad.length) found.push({ seed, house, plan, what, bad });
      plan = now;
      for (const other of [luck.thick(house, floor), luck.part(house, floor)]) {
        const then = other && !bad.length ? step(house, floor, plan, other) : null;
        if (!then) continue;
        bad = problems(house, floor, then);
        if (bad.length) found.push({ seed, house, plan, what: other, bad });
        plan = then;
      }
    }
    for (let index = 0; index < changes && !bad.length; index++) {
      const what = luck.change(house);
      const after = { ...house, ...what };
      const [now] = R.refitPlans({ ...house, plans: [plan] }, { ...after, plans: [plan] });
      done += 1;
      // A room may get too narrow for its walls: the user sees that, and chose the size
      bad = problems(after, floor, now, { faces: false });
      if (bad.length) found.push({ seed, house, plan, what, bad });
      [house, plan] = [after, now];
    }
    houses.push({ ...house, plans: [plan] });
  }
  return { done, found, houses };
}
