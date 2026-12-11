import { svg, nothing } from "../../vendor/lit-all.min.js";
import { decimal, lang, locale, t } from "../lib/i18n.js";

// Validated categorical slots (light/dark) are CSS variables in base.css; SVG presentation
// attributes do not resolve var(), so colors are applied through style
export const SERIES_COLORS = [1, 2, 3, 4, 5, 6].map((i) => `var(--sf-series-${i})`);
export const UNASSIGNED_COLOR = "var(--sf-series-neutral)";

// Chart size in SVG units follows the screen, so 11px text stays about 11px on phones
let W = 960;
let H = 220;

function fit() {
  const width = typeof window === "undefined" ? 960 : window.innerWidth - 32;
  W = Math.round(Math.min(960, Math.max(320, width)));
  // Phones: relatively taller, the plot would otherwise be a thin strip
  H = W < 640 ? 240 : 220;
}

// Hours between time labels: the smallest step that leaves room for a label
const HOUR_STEPS = [1, 2, 3, 6, 12, 24, 48, 168, 336, 720];
const dateFormat = new Intl.DateTimeFormat(locale(), { day: "2-digit", month: "2-digit" });
const MIN_LABEL_SPACING = 56;
const PAD = { top: 18, right: 8, bottom: 28 };
// Value labels sit on their grid lines inside the plot, so no left margin is needed and
// charts below each other share the same time axis
const LEFT = 2;
// Keeps value labels readable where a line passes behind them
const LABEL_HALO = "paint-order: stroke; stroke: var(--sf-surface); stroke-width: 3px; stroke-linejoin: round";
const timeFormat = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });
const dayFormat = new Intl.DateTimeFormat(locale(), { weekday: "short" });

/**
 * Round axis: the smallest step of 1, 2 or 5 x 10^n that needs at most six intervals,
 * so tick labels are round ("0, 5, 10, 15, 20, 25 kWh").
 */
function niceScale(value, from = 0) {
  if (!(value > from)) return { min: from, max: from + 1, ticks: [from, from + 0.5, from + 1] };
  const span = value - from;
  const magnitude = 10 ** Math.floor(Math.log10(span / 6));
  const step = [1, 2, 5, 10].map((m) => m * magnitude).find((candidate) => Math.ceil(span / candidate) <= 6);
  const min = Math.floor(from / step + 1e-9) * step;
  const max = Math.ceil(value / step - 1e-9) * step;
  const ticks = [];
  for (let tick = min; tick <= max + step / 2; tick += step) ticks.push(Math.round(tick / step) * step);
  return { min, max, ticks };
}

/** Axis label: no decimals from 10 on ("18 kWh", not "18,3 kWh"); small values keep them. */
function axisLabel(value, formatY) {
  const text = String(formatY(value));
  const match = text.match(lang() === "de" ? /^(−?-?\d+)(?:,(\d+))?(.*)$/ : /^(−?-?\d+)(?:\.(\d+))?(.*)$/);
  if (!match) return text;
  const number = Number(`${match[1].replace("−", "-")}.${match[2] ?? 0}`);
  if (number === 0) return "0";
  // Whole numbers and values from 10 on without decimals: "5 kWh", "18 kWh"; keep "0,5 kW"
  if (Math.abs(number) >= 10 || Number.isInteger(number)) return `${Math.round(number)}${match[3]}`.replace("-", "−");
  return text;
}

function timeScale(start, end, left) {
  const t0 = start.getTime();
  const span = end.getTime() - t0 || 1;
  return (date) => left + ((date.getTime() - t0) / span) * (W - left - PAD.right);
}

/**
 * onScale(value) makes the value labels clickable: the chart is scaled to that value (values
 * above are cut off at the top edge); while scaled, any label calls onScale(null) to reset.
 */
function frame(start, end, scale, formatY, { onScale = null, zoomed = false } = {}) {
  const { min: yMin = 0, max: yMax, ticks } = scale;
  // Left margin fits the widest y label so it is never cut off
  const left = LEFT;
  const x = timeScale(start, end, left);
  const y = (v) => H - PAD.bottom - ((v - yMin) / (yMax - yMin)) * (H - PAD.top - PAD.bottom);
  const pxPerHour = (W - left - PAD.right) / Math.max((end - start) / 3600_000, 1);
  const every = HOUR_STEPS.find((h) => h * pxPerHour >= MIN_LABEL_SPACING) ?? 720;
  // Whole days since a fixed Monday, so weekly labels fall on Mondays
  const dayNumber = (tick) => Math.round((new Date(tick.getFullYear(), tick.getMonth(), tick.getDate()) - new Date(2024, 0, 1)) / 86_400_000);
  const hours = [];
  const first = new Date(start);
  first.setMinutes(0, 0, 0);
  for (let tick = new Date(first); tick <= end; tick = new Date(tick.getTime() + 3600_000)) {
    if (tick < start) continue;
    // Steps of a day or more label midnights only (every second one for 48 h)
    const due = every < 24 ? tick.getHours() % every === 0 : tick.getHours() === 0 && dayNumber(tick) % (every / 24) === 0;
    // Labels centred on the tick must not be cut off at the edges
    if (due && x(tick) > 18 && x(tick) < W - PAD.right - 18) hours.push(tick);
  }
  const labels = svg`
    ${ticks.map((v) => v === 0
      ? nothing
      : svg`<text x=${left + 2} y=${y(v) - 4} text-anchor="start" class=${onScale ? "axis scalable" : "axis"}
          style=${LABEL_HALO} @click=${onScale ? () => onScale(zoomed ? null : v) : null}>${onScale
            ? svg`<title>${zoomed ? t("Ganze Höhe zeigen") : t("Bis {value} skalieren", { value: axisLabel(v, formatY) })}</title>`
            : nothing}${axisLabel(v, formatY)}</text>`)}
    ${onScale && zoomed
      ? svg`<text x=${W - PAD.right - 2} y=${PAD.top - 5} text-anchor="end" class="axis scalable" style=${LABEL_HALO}
          @click=${() => onScale(null)}>↺ ${t("ganze Höhe")}</text>`
      : nothing}
  `;
  return {
    x,
    y,
    left,
    // Clickable labels have to be drawn above the chart's hover targets
    values: onScale ? labels : nothing,
    axes: svg`
      ${ticks.map((v) => svg`<line x1=${left} x2=${W - PAD.right} y1=${y(v)} y2=${y(v)} class="grid"></line>`)}
      ${onScale ? nothing : labels}
      ${hours.map(
        (tick) => svg`
          <line x1=${x(tick)} x2=${x(tick)} y1=${H - PAD.bottom} y2=${H - PAD.bottom + 4} class="grid"></line>
          <text x=${x(tick)} y=${H - 8} text-anchor="middle" class="axis">
            ${tick.getHours() !== 0 ? timeFormat.format(tick) : every >= 168 ? dateFormat.format(tick) : dayFormat.format(tick)}
          </text>
        `,
      )}
    `,
  };
}

/**
 * Step lines of prices; points: [{start, end, price, estimated?}] in €/kWh, shown in ct/kWh.
 * `series` ([{name, color, points}]) adds further prices on the same axes (e.g. the exchange price);
 * `range` ({start, end}) sets the time axis of the other charts, cutting off what lies outside;
 * `now` draws a marker. Estimated prices (not published yet) are dashed.
 */
export function priceChart(points, label, { range = null, now = null, series = [] } = {}) {
  fit();
  const parse = (list) => list
    .map((p) => ({ start: new Date(p.start), end: new Date(p.end), ct: p.price * 100, estimated: Boolean(p.estimated) }))
    .filter((p) => !range || (p.end > range.start && p.start < range.end))
    .map((p) => (range ? { ...p, start: new Date(Math.max(p.start, range.start)), end: new Date(Math.min(p.end, range.end)) } : p));
  const lines = [{ name: label, color: SERIES_COLORS[0], points: parse(points) }, ...series.map((s) => ({ ...s, points: parse(s.points) }))]
    .filter((line) => line.points.length);
  if (!lines.length) return nothing;
  const all = lines.flatMap((line) => line.points);
  const start = range?.start ?? new Date(Math.min(...all.map((p) => p.start)));
  const end = range?.end ?? new Date(Math.max(...all.map((p) => p.end)));
  const low = Math.min(0, ...all.map((p) => p.ct));
  const { x, y, axes, left } = frame(
    start, end, niceScale(Math.max(...all.map((p) => p.ct)) * 1.05, low < 0 ? low * 1.05 : 0), (v) => `${Math.round(v)} ct`,
  );
  const nowX = now ? x(now) : null;
  // Steps only between adjoining intervals, a gap (e.g. no recording) stays empty instead of a slope across it
  const pathOf = (parsed, estimated) => parsed
    .map((p, i) => {
      if (p.estimated !== estimated) return "";
      const adjoins = i > 0 && Math.abs(parsed[i - 1].end - p.start) < 1000 && parsed[i - 1].estimated === estimated;
      return `${adjoins ? "L" : "M"}${x(p.start)},${y(p.ct)} L${x(p.end)},${y(p.ct)}`;
    })
    .join(" ");
  const firstEstimate = lines[0].points.find((p) => p.estimated) ?? all.find((p) => p.estimated);
  const at = (line, moment) => line.points.find((p) => p.start <= moment && moment < p.end);
  const tip = (p) => lines
    .map((line) => [line, at(line, p.start)])
    .filter(([, point]) => point)
    .map(([line, point]) => `${lines.length > 1 ? `${line.name}: ` : ""}${decimal(point.ct.toFixed(1))} ct/kWh${point.estimated ? ` (${t("geschätzt")})` : ""}`)
    .join("\n");
  // Hover areas per interval of the first line, else of the longest
  const slots = lines.reduce((a, line) => (line.points.length > a.length ? line.points : a), lines[0].points);
  return svg`
    <svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label=${label}>
      ${axes}
      ${nowX !== null && nowX > left && nowX < W - PAD.right
        ? svg`<line x1=${nowX} x2=${nowX} y1=${PAD.top} y2=${H - PAD.bottom} class="now"></line>`
        : nothing}
      ${lines.map((line) => svg`
        <path d=${pathOf(line.points, false)} fill="none" style="stroke: ${line.color}" stroke-width="2" stroke-linejoin="round"></path>
        <path d=${pathOf(line.points, true)} fill="none" style="stroke: ${line.color}" stroke-width="2" stroke-dasharray="5 4"
          stroke-linejoin="round"></path>`)}
      ${firstEstimate
        ? svg`<text x=${x(firstEstimate.start) + 4} y=${PAD.top + 10} text-anchor="start" class="axis">${t("geschätzt")}</text>`
        : nothing}
      ${slots.map(
        (p) => svg`<rect x=${x(p.start)} y=${PAD.top} width=${Math.max(x(p.end) - x(p.start), 1)}
          height=${H - PAD.top - PAD.bottom} class="hit">
          <title>${timeFormat.format(p.start)}–${timeFormat.format(p.end)}${lines.length > 1 ? "\n" : ": "}${tip(p)}</title>
        </rect>`,
      )}
    </svg>
  `;
}

/** Values without a neighbor: a path draws nothing for them, so they get a dot. */
function isolated(points) {
  const has = (p) => p && p.value !== null && p.value !== undefined;
  return points.filter((p, i) => has(p) && !has(points[i - 1]) && !has(points[i + 1]));
}

/**
 * Lines over time; series: [{name, color, dashed?, dim?, points: [{start, end, value}]}].
 * Dimmed series recede behind the others (legend highlighting).
 * Points with value null leave a gap. `now` draws a marker separating measured
 * values (left) from forecasts (right). `limits` ([{value, label}]) draws labeled
 * horizontal reference lines.
 */
let clipCount = 0;

export function lineChart(
  series,
  { label, formatY, yMax: fixedMax, yMin = 0, now = null, limits = [], scaleMax = null, onScale = null, range = null, bands = [] },
) {
  fit();
  if (range) {
    // A chosen time window (scrolling through days): only what lies in it, the axis exactly it
    const inside = (p) => new Date(p.end) > range.start && new Date(p.start) < range.end;
    series = series.map((s) => ({ ...s, points: s.points.filter(inside) }));
    bands = bands.map((b) => ({ ...b, points: b.points.filter(inside) }));
  }
  // Bands (a range around a line, e.g. p10 to p90): [{name, color, points: [{start, end, low, high}]}]
  bands = bands.map((b) => ({ ...b, points: b.points.filter((p) => p.low !== null && p.low !== undefined && p.high !== null && p.high !== undefined) }));
  const all = [
    ...series.flatMap((s) => s.points).filter((p) => p.value !== null && p.value !== undefined),
    ...bands.flatMap((b) => b.points.map((p) => ({ ...p, value: p.high }))),
  ];
  if (!all.length) return nothing;
  const start = range?.start ?? new Date(Math.min(...series.flatMap((s) => s.points.map((p) => new Date(p.start)))));
  const end = range?.end ?? new Date(Math.max(...series.flatMap((s) => s.points.map((p) => new Date(p.end)))));
  const zoomed = scaleMax !== null && scaleMax > yMin;
  // A chosen maximum keeps its value as top line, above it the lines are cut off
  const scale = niceScale(zoomed ? scaleMax : (fixedMax ?? Math.max(...all.map((p) => p.value)) * 1.05), yMin);
  const { x, y, axes, values, left } = frame(start, end, scale, formatY, { onScale, zoomed });
  // Lines are drawn in full and cut at the plot's top edge: a peak above a chosen maximum
  // rises to the edge and leaves it, nothing is drawn above
  const clip = `plot-${++clipCount}`;
  const pathOf = (points) => {
    let pen = "M";
    return points
      .map((p) => {
        if (p.value === null || p.value === undefined) {
          pen = "M";
          return "";
        }
        const segment = `${pen}${(x(new Date(p.start)) + x(new Date(p.end))) / 2},${y(p.value)}`;
        pen = "L";
        return segment;
      })
      .join(" ");
  };
  // One hover target per distinct interval, listing every series that has a value there
  const slots = new Map();
  for (const s of series) {
    for (const p of s.points) {
      if (p.value === null || p.value === undefined) continue;
      const slot = slots.get(p.start) ?? { start: new Date(p.start), end: new Date(p.end), values: [] };
      slot.values.push(`${s.name} ${formatY(p.value)}`);
      slots.set(p.start, slot);
    }
  }
  for (const b of bands) {
    for (const p of b.points) {
      const slot = slots.get(p.start) ?? { start: new Date(p.start), end: new Date(p.end), values: [] };
      slot.values.push(`${b.name} ${formatY(p.low)} – ${formatY(p.high)}`);
      slots.set(p.start, slot);
    }
  }
  const bandPath = (points) => {
    const mid = (p) => (x(new Date(p.start)) + x(new Date(p.end))) / 2;
    const top = points.map((p) => `${mid(p)},${y(p.high)}`);
    const bottom = [...points].reverse().map((p) => `${mid(p)},${y(Math.max(p.low, scale.min ?? yMin))}`);
    return points.length > 1 ? `M${top.join(" L")} L${bottom.join(" L")} Z` : "";
  };
  const nowX = now ? x(now) : null;
  return svg`
    <svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label=${label}>
      <defs><clipPath id=${clip}><rect x="0" y=${PAD.top} width=${W} height=${H - PAD.top}></rect></clipPath></defs>
      ${axes}
      ${nowX !== null && nowX > left && nowX < W - PAD.right
        ? svg`
            <line x1=${nowX} x2=${nowX} y1=${PAD.top} y2=${H - PAD.bottom} class="now"></line>
            <text x=${nowX - 4} y=${PAD.top + 10} text-anchor="end" class="axis">${t("gemessen")}</text>
            <text x=${nowX + 4} y=${PAD.top + 10} text-anchor="start" class="axis">${t("Prognose")}</text>
          `
        : nothing}
      ${limits.map(
        (l) => svg`
          <line x1=${left} x2=${W - PAD.right} y1=${y(l.value)} y2=${y(l.value)} class="limit"></line>
          <text x=${W - PAD.right - 4} y=${y(l.value) - 4} text-anchor="end" class="axis limit-label">${l.label}</text>
        `,
      )}
      <g clip-path=${zoomed ? `url(#${clip})` : nothing}>
      ${bands.map((b) => svg`<path d=${bandPath(b.points)} style="fill: ${b.color}" fill-opacity="0.12" stroke="none"></path>`)}
      ${series.flatMap((s) => isolated(s.points).map(
        (p) => svg`<circle cx=${(x(new Date(p.start)) + x(new Date(p.end))) / 2} cy=${y(p.value)} r="4"
          style="fill: ${s.color}" fill-opacity=${s.dim ? 0.15 : 1}></circle>`,
      ))}
      ${[...series.filter((s) => s.dim), ...series.filter((s) => !s.dim)].map(
        (s) => svg`<path d=${pathOf(s.points)} fill="none" style="stroke: ${s.color}" stroke-width=${s.thin ? 1 : s.dim === false ? 3 : 2}
          stroke-opacity=${s.dim ? 0.15 : 1}
          stroke-dasharray=${s.dashed ? "5 4" : "none"} stroke-linejoin="round" stroke-linecap="round"></path>`,
      )}
      </g>
      ${[...slots.values()].map(
        (slot) => svg`<rect x=${x(slot.start)} y=${PAD.top}
          width=${Math.max(x(slot.end) - x(slot.start), 1)} height=${H - PAD.top - PAD.bottom} class="hit">
          <title>${dayFormat.format(slot.start)} ${timeFormat.format(slot.start)}: ${slot.values.join(", ")}</title>
        </rect>`,
      )}
      ${values}
    </svg>
  `;
}

/** Stacked bars of PV forecasts; series: [{name, color, points: [{start, end, power}]}] in W. */
export function forecastChart(series, label) {
  fit();
  const all = series.flatMap((s) => s.points.map((p) => ({ ...p, series: s })));
  if (!all.length) return nothing;
  const slots = new Map();
  for (const p of all) {
    const key = p.start;
    if (!slots.has(key)) slots.set(key, { start: new Date(p.start), end: new Date(p.end), parts: [] });
    slots.get(key).parts.push({ name: p.series.name, color: p.series.color, power: p.power });
  }
  const bars = [...slots.values()].sort((a, b) => a.start - b.start);
  const start = bars[0].start;
  const end = bars.at(-1).end;
  const scale = niceScale(Math.max(...bars.map((b) => b.parts.reduce((s, p) => s + p.power, 0))) * 1.05);
  const kw = (v) => `${decimal((v / 1000).toFixed(v >= 10000 || v === 0 ? 0 : 1))} kW`;
  const { x, y, axes } = frame(start, end, scale, kw);
  return svg`
    <svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label=${label}>
      ${axes}
      ${bars.map((b) => {
        let base = 0;
        const x0 = x(b.start) + 0.5;
        const width = Math.max(x(b.end) - x(b.start) - 1, 1);
        const total = b.parts.reduce((s, p) => s + p.power, 0);
        return svg`
          <g>
            ${b.parts.map((p) => {
              const top = y(base + p.power);
              const height = y(base) - top;
              base += p.power;
              return height > 0.5
                ? svg`<rect x=${x0} y=${top} width=${width} height=${Math.max(height - 1, 0.5)} style="fill: ${p.color}"></rect>`
                : nothing;
            })}
            <rect x=${x0} y=${PAD.top} width=${width} height=${H - PAD.top - PAD.bottom} class="hit">
              <title>${timeFormat.format(b.start)}: ${b.parts.map((p) => `${p.name} ${kw(p.power)}`).join(", ")} – ${t("gesamt {power}", { power: kw(total) })}</title>
            </rect>
          </g>
        `;
      })}
    </svg>
  `;
}
