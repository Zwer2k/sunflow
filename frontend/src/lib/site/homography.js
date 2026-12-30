/**
 * How a photo of a plan lies on the plan: four points seen in the photo and where they belong settle
 * its size, its turn and the slant it was taken at, all in one (a homography). Plain numbers, for CSS.
 */

/** The matrix (nine numbers, row by row) that takes four points to four others; null where they do not settle one (three in a line). */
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

/** Where a matrix takes a point; null for one behind the horizon of the photo. */
export function taken([a, b, c, d, e, f, g, h, i], [x, y]) {
  const w = g * x + h * y + i;
  return Math.abs(w) < 1e-12 ? null : [(a * x + b * y + c) / w, (d * x + e * y + f) / w];
}

/** The same for an element with its transform-origin at its upper left corner. */
export function matrix3d([a, b, c, d, e, f, g, h, i]) {
  return `matrix3d(${[a, d, 0, g, b, e, 0, h, 0, 0, 1, 0, c, f, 0, i].join(",")})`;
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
