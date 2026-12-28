/**
 * The outline around the main menu and the row of areas below it, as the "d" of an SVG path: one frame that
 * changes from the width of the menu to that of the row in round steps.
 *
 * upper, lower: {left, right, top, bottom}, one directly below the other. Where a side of both ends nearly at the
 * same place there is no room for a round step: that side goes straight down at the outer one.
 */
const FILLET = 12;
const MAX_RADIUS = 21;

export function framePath(upper, lower) {
  const radius = (box) => Math.min(MAX_RADIUS, (box.bottom - box.top) / 2);
  const [a, b, f] = [radius(upper), radius(lower), FILLET];
  const [top, middle, bottom] = [upper.top, lower.top, lower.bottom];
  const arc = (r, sweep, x, y) => `A${r} ${r} 0 0 ${sweep} ${x} ${y}`;

  // Clockwise: down the right side, back up the left one; "out" points away from the menu's middle
  const step = (x1, x2, out) => {
    const inset = (x1 - x2) * out;
    if (inset >= a + f) return "in";
    return -inset >= b + f ? "out" : "straight";
  };
  const right = () => {
    const [x1, x2] = [upper.right, lower.right];
    const kind = step(x1, x2, 1);
    const x = Math.max(x1, x2);
    if (kind === "straight") return [`H${x - a}`, arc(a, 1, x, top + a), `V${bottom - b}`, arc(b, 1, x - b, bottom)];
    const head = [`H${x1 - a}`, arc(a, 1, x1, top + a)];
    const foot = [`V${bottom - b}`, arc(b, 1, x2 - b, bottom)];
    return kind === "in"
      ? [...head, `V${middle - a}`, arc(a, 1, x1 - a, middle), `H${x2 + f}`, arc(f, 0, x2, middle + f), ...foot]
      : [...head, `V${middle - f}`, arc(f, 0, x1 + f, middle), `H${x2 - b}`, arc(b, 1, x2, middle + b), ...foot];
  };
  const left = () => {
    const [x1, x2] = [upper.left, lower.left];
    const kind = step(x1, x2, -1);
    const x = Math.min(x1, x2);
    if (kind === "straight") return [`H${x + b}`, arc(b, 1, x, bottom - b), `V${top + a}`, arc(a, 1, x + a, top)];
    const foot = [`H${x2 + b}`, arc(b, 1, x2, bottom - b)];
    const head = [`V${top + a}`, arc(a, 1, x1 + a, top)];
    return kind === "in"
      ? [...foot, `V${middle + f}`, arc(f, 0, x2 - f, middle), `H${x1 + a}`, arc(a, 1, x1, middle - a), ...head]
      : [...foot, `V${middle + b}`, arc(b, 1, x2 + b, middle), `H${x1 - f}`, arc(f, 0, x1, middle - f), ...head];
  };
  return [`M${(upper.left + upper.right) / 2} ${top}`, ...right(), ...left(), "Z"].join(" ");
}
