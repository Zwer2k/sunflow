/**
 * How a photo of a plan lies on the plan: places seen in the photo and where they belong settle its size,
 * its turn and the slant it was taken at, all in one matrix (a homography). Plain numbers, without a page.
 * A matrix is nine numbers, row by row; a point is [x, y].
 */

/** The matrix that takes four points to four others; null where they do not settle one (three in a line). */
export function homography(from, to) {
  // Two equations for each pair, eight unknowns; the ninth number is 1
  const rows = from.flatMap(([x, y], index) => {
    const [u, v] = to[index];
    return [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]];
  });
  for (let column = 0; column < 8; column++) {
    let best = column;
    for (let row = column + 1; row < 8; row++) if (Math.abs(rows[row][column]) > Math.abs(rows[best][column])) best = row;
    if (Math.abs(rows[best][column]) < 1e-9) return null;
    [rows[column], rows[best]] = [rows[best], rows[column]];
    for (let row = 0; row < 8; row++) {
      if (row === column) continue;
      const factor = rows[row][column] / rows[column][column];
      if (factor) for (let at = column; at < 9; at++) rows[row][at] -= factor * rows[column][at];
    }
  }
  return [...rows.map((row, index) => row[8] / row[index]), 1];
}

/** One matrix after another: what `second` does to what `first` gave. */
export const after = (first, second) => [0, 3, 6].flatMap((row) => [0, 1, 2].map((column) => second[row] * first[column] + second[row + 1] * first[column + 3] + second[row + 2] * first[column + 6]));

/** The matrix that takes back what one does; null for one that takes everything onto a line. */
export function inverse([a, b, c, d, e, f, g, h, i]) {
  const turned = [e * i - f * h, c * h - b * i, b * f - c * e, f * g - d * i, a * i - c * g, c * d - a * f, d * h - e * g, b * g - a * h, a * e - b * d];
  const all = a * turned[0] + b * turned[3] + c * turned[6];
  return Math.abs(all) < 1e-12 ? null : turned.map((value) => value / all);
}

/** Where a matrix takes a point; null for one behind the horizon of the photo. */
export function taken([a, b, c, d, e, f, g, h, i], [x, y]) {
  const w = g * x + h * y + i;
  return Math.abs(w) < 1e-12 ? null : [(a * x + b * y + c) / w, (d * x + e * y + f) / w];
}

/** How many times as large things near a place become. */
export function enlarged(matrix, [x, y]) {
  const [at, right, down] = [[x, y], [x + 1, y], [x, y + 1]].map((p) => taken(matrix, p));
  return Math.max(Math.hypot(right[0] - at[0], right[1] - at[1]), Math.hypot(down[0] - at[0], down[1] - at[1]));
}

/**
 * A matrix from a plan to its picture changed so that pinned places lie where they were seen, and no further than
 * they ask for: one place moves the plan as it is, two turn and size it, three shear it, four settle it all.
 * pins: [{from: place on the plan, to: place in the picture}]. Null where they settle nothing.
 */
export function pinned(base, pins) {
  const back = inverse(base);
  const to = back && pins.map((pin) => taken(back, pin.to));
  if (!to || to.includes(null)) return null;
  const from = pins.map((pin) => pin.from);
  // The places as if the picture lay on the plan already: what is left is how the plan has to change
  const [[x0, y0], [x1, y1]] = [from[0] ?? [0, 0], from[1] ?? [0, 0]];
  const [[u0, v0], [u1, v1]] = [to[0] ?? [0, 0], to[1] ?? [0, 0]];
  let change = [1, 0, u0 - x0, 0, 1, v0 - y0, 0, 0, 1];
  if (pins.length === 2) {
    const [dx, dy, du, dv] = [x1 - x0, y1 - y0, u1 - u0, v1 - v0];
    const long = dx * dx + dy * dy;
    const [c, s] = [(du * dx + dv * dy) / long, (dv * dx - du * dy) / long];
    if (!(Math.hypot(c, s) > 1e-6)) return null;
    change = [c, -s, u0 - c * x0 + s * y0, s, c, v0 - s * x0 - c * y0, 0, 0, 1];
  } else if (pins.length === 3) {
    // The fourth corner of the shape they span goes along
    const fourth = ([a, b, c]) => [a[0] + c[0] - b[0], a[1] + c[1] - b[1]];
    change = homography([...from, fourth(from)], [...to, fourth(to)]);
  } else if (pins.length === 4) change = homography(from, to);
  return change && after(change, base);
}

/** The matrix for an element with its transform-origin at its upper left corner. */
export function matrix3d([a, b, c, d, e, f, g, h, i]) {
  return `matrix3d(${[a, d, 0, g, b, e, 0, h, 0, 0, 1, 0, c, f, 0, i].join(",")})`;
}

/** The part of a picture that stays in front of whoever looks at it through a matrix: corners in the picture. `near`: a place in it to measure by. */
export function inSight([, , , , , , g, h, i], [width, height], near) {
  const deep = ([x, y]) => (g * x + h * y + i) / (g * near[0] + h * near[1] + i);
  // Four times as large as at that place is the end: beyond it everything grows without bounds
  const LEAST = 0.25;
  const corners = [[0, 0], [width, 0], [width, height], [0, height]];
  return corners.flatMap((p, index) => {
    const q = corners[(index + 1) % 4];
    const [one, other] = [deep(p), deep(q)];
    const kept = one >= LEAST ? [p] : [];
    if (one >= LEAST === other >= LEAST) return kept;
    const at = (LEAST - one) / (other - one);
    return [...kept, [p[0] + (q[0] - p[0]) * at, p[1] + (q[1] - p[1]) * at]];
  });
}

/** Whether four points in order go round a shape without dents or crossings: 1 clockwise on a screen, -1 the other way (mirrored), 0 not. */
export function roundabout(points, least = 0) {
  const turns = points.map((p, index) => {
    const [q, r] = [points[(index + 1) % 4], points[(index + 2) % 4]];
    return (q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0]);
  });
  if (turns.every((turn) => turn > least)) return 1;
  return turns.every((turn) => turn < -least) ? -1 : 0;
}

/** How many times as wide as deep a rectangle is whose corners were seen like this; null where it was seen slanted, so its sides do not tell. */
export function proportion([a, b, c, d]) {
  const long = (p, q) => Math.hypot(q[0] - p[0], q[1] - p[1]);
  const alike = (one, other) => Math.abs(one - other) < 0.015 * Math.max(one, other);
  const [top, right, bottom, left] = [long(a, b), long(b, c), long(d, c), long(a, d)];
  return alike(top, bottom) && alike(left, right) && alike(long(a, c), long(b, d)) ? (top + bottom) / (left + right) : null;
}
