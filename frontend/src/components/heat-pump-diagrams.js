import { svg, css, nothing } from "../../vendor/lit-all.min.js";
import { decimal, locale, t, tc } from "../lib/i18n.js";

/**
 * Diagrams of the heat pump view: the control chain (how the set value comes about), the plant (where the
 * heat flows), the history of the last hours and the hold curve. Plain SVG; colours through CSS
 * variables in style attributes (SVG presentation attributes do not resolve var()).
 */

const one = (v) => (v == null || !Number.isFinite(Number(v)) ? "–" : decimal(Number(v).toFixed(1)));

// ---------- Control chain ----------

// Position and width of each block in the chain (viewBox 1000 × 340)
const CHAIN_LAYOUT = {
  ist: [20, 20, 150], soll: [20, 125, 150], heat: [20, 230, 150],
  corr: [230, 60, 170], ff: [230, 220, 170],
  target: [470, 140, 150], limits: [650, 140, 130], guard: [810, 140, 170],
  writer: [810, 250, 170], hp: [590, 250, 190],
};
const BLOCK_H = 74;

/**
 * The control chain: room temperature and room setpoint into the correction, room setpoint and outside into
 * the heating curve, both into the flow target, then limits, protection, writing and the heat pump. blocks:
 * per id { title, value, sub, state } (state "frozen", "acting", "warn" or null); a click selects a block.
 */
export function chainDiagram(blocks, { selected = null, onSelect = () => {}, live = false, corrFrozen = false } = {}) {
  const wire = (d, { frozen = false, on = false } = {}) => svg`<path class="wire ${frozen ? "frozen" : ""} ${on ? "live" : ""}" d=${d}
    marker-end=${on ? "url(#hp-arrow-on)" : "url(#hp-arrow)"}></path>`;
  const block = (id) => {
    const b = blocks[id];
    if (!b) return nothing;
    const [x, y, w] = CHAIN_LAYOUT[id];
    return svg`<g class="blk ${selected === id ? "sel" : ""} ${b.state ?? ""}" tabindex="0" role="button"
        aria-label=${`${b.title}: ${b.value}`} @click=${() => onSelect(id)}
        @keydown=${(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelect(id))}>
      <rect x=${x} y=${y} width=${w} height=${BLOCK_H} rx="10"></rect>
      <text x=${x + 12} y=${y + 20} class="t-muted" font-size="12">${b.title}</text>
      <text x=${x + 12} y=${y + 46} font-size="21" font-weight="700">${b.value}</text>
      <text x=${x + 12} y=${y + 65} class="t-muted" font-size="11">${clip(b.sub ?? "", w)}</text>
    </g>`;
  };
  return svg`<svg class="diagram-svg chain" viewBox="0 0 1000 340" role="img" aria-label=${t("Regelkette")}>
    <defs>
      <marker id="hp-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z" style="fill: var(--sf-muted)"></path></marker>
      <marker id="hp-arrow-on" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z" style="fill: var(--sf-primary)"></path></marker>
    </defs>
    ${wire("M170,57 H215 V82 H230", { frozen: corrFrozen })}
    <text x="219" y="76" font-size="13" font-weight="700" class="t-muted">−</text>
    ${wire("M170,162 H200 V112 H230", { frozen: corrFrozen })}
    ${wire("M200,162 V245 H230")}
    <circle cx="200" cy="162" r="3" style="fill: var(--sf-muted)"></circle>
    ${wire("M170,267 H230")}
    <circle cx="430" cy="177" r="14" class="sum"></circle>
    <text x="430" y="183" font-size="18" font-weight="700" text-anchor="middle">+</text>
    ${wire("M400,97 H430 V163", { frozen: corrFrozen })}
    ${wire("M400,257 H430 V191")}
    ${wire("M444,177 H470")}
    ${wire("M620,177 H650")}
    ${wire("M780,177 H810")}
    ${wire("M895,214 V250")}
    ${wire("M810,287 H780", { frozen: !live, on: live })}
    <path class="wire feedback" d="M590,300 H560 Q540,300 540,320 V330 H95 V304" marker-end="url(#hp-arrow)"></path>
    <text x="110" y="326" font-size="11" class="t-muted">${t("Rückwirkung: Vorlauf → Räume → Raum-Ist (Stunden)")}</text>
    ${Object.keys(CHAIN_LAYOUT).map(block)}
    <g class="key">
      <rect x="440" y="28" width="22" height="12" rx="3" class="key-frozen"></rect>
      <text x="468" y="38" font-size="11" class="t-muted">${t("angehalten")}</text>
      <rect x="560" y="28" width="22" height="12" rx="3" class="key-acting"></rect>
      <text x="588" y="38" font-size="11" class="t-muted">${t("greift gerade ein")}</text>
    </g>
  </svg>`;
}

/** Shorten a sub line to the block width (about 6 px per character at 11 px). */
function clip(text, width) {
  const max = Math.floor((width - 18) / 5.4);
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

// ---------- Plant ----------

/**
 * The plant: outdoor unit, indoor unit with flow and return, three-way valve to the hot water tank or the
 * heating, and the house with its rooms coloured by their difference to the setpoint. p: { outside,
 * compressor, heatKw, flow, ret, maxSetpoint, bypass, activity, rooms: [{ name, value, fast }], room,
 * setpoint, blocked }.
 */
export function plantDiagram(p) {
  const running = p.compressor === true;
  const hotWater = p.activity === "hot_water";
  const defrost = p.activity === "defrost";
  const heating = running && !hotWater && !defrost && !p.blocked;
  const rooms = p.rooms ?? [];
  const perRow = 3;
  const rows = Math.max(1, Math.ceil(rooms.length / perRow));
  const houseH = 40 + rows * 92;
  const height = Math.max(300, houseH + 60);
  const pipe = (d, kind, on, reverse = false) => svg`<path class="pipe ${kind} ${on ? "" : "off"}" d=${d}></path>${on
    ? svg`<path class="pipe-flow ${reverse ? "rev" : ""}" d=${d}></path>` : nothing}`;
  const roomBox = (r, i) => {
    const x = 640 + (i % perRow) * 112;
    const y = 60 + Math.floor(i / perRow) * 92;
    const diff = r.value == null || p.setpoint == null ? null : r.value - p.setpoint;
    const colour = diff == null ? "var(--sf-muted)" : Math.abs(diff) < 0.5 ? "var(--sf-ok-text)" : diff > 0 ? "var(--hp-hot)" : "var(--hp-cold)";
    return svg`<g>
      <rect x=${x} y=${y} width="104" height="80" rx="6" class="room ${r.fast ? "fast" : ""}"></rect>
      <text x=${x + 8} y=${y + 18} font-size="12" class="t-muted">${clip(r.name, 112)}</text>
      <text x=${x + 8} y=${y + 46} font-size="20" font-weight="700" style=${`fill: ${colour}`}>${one(r.value)}°</text>
      <text x=${x + 8} y=${y + 66} font-size="11" class="t-muted">${r.fast
        ? t("zählt gerade nicht")
        : diff == null ? "" : `${diff >= 0 ? "+" : "−"}${decimal(Math.abs(diff).toFixed(1))} K`}</text>
    </g>`;
  };
  return svg`<svg class="diagram-svg plant" viewBox=${`0 0 1000 ${height}`} role="img" aria-label=${t("Anlage")}>
    <rect x="20" y="70" width="130" height="130" rx="10" class="unit"></rect>
    <circle cx="85" cy="125" r="34" class="fan-ring"></circle>
    <g class="fan ${running ? "spin" : ""}">
      <path d="M85,95 Q95,120 85,125 Q75,120 85,95 M115,125 Q90,135 85,125 Q90,115 115,125 M85,155 Q75,130 85,125 Q95,130 85,155 M55,125 Q80,115 85,125 Q80,135 55,125"></path>
    </g>
    <text x="20" y="58" font-size="12" class="t-muted">${t("Außengerät · außen {temp} °C", { temp: one(p.outside) })}</text>
    <text x="30" y="188" font-size="12">${p.compressor == null ? t("Kompressor ?") : running ? t("Kompressor an") : t("Kompressor aus")}</text>
    <text x="20" y="222" font-size="12" class="t-muted">${defrost ? t("Abtauen") : p.heatKw != null ? t("{kw} kW Wärme", { kw: decimal(p.heatKw.toFixed(2)) }) : ""}</text>
    <rect x="220" y="40" width="150" height="220" rx="10" class="unit"></rect>
    <text x="232" y="62" font-size="12" class="t-muted">${t("Innengerät")}</text>
    <text x="232" y="90" font-size="12">${t("Vorlauf")}</text>
    <text x="232" y="112" font-size="20" font-weight="700" style="fill: var(--hp-hot)">${one(p.flow)}°</text>
    <text x="232" y="140" font-size="12">${t("Rücklauf")}</text>
    <text x="232" y="162" font-size="20" font-weight="700" style="fill: var(--hp-cold)">${one(p.ret)}°</text>
    <text x="232" y="196" font-size="11" class="t-muted">${t("Max T-Vorlauf")}</text>
    <text x="232" y="214" font-size="13" font-weight="600">${one(p.maxSetpoint)} °C</text>
    ${pipe("M150,110 H220", "vl", running)}${pipe("M220,160 H150", "rl", running)}
    ${pipe("M370,100 H400", "vl", running && !defrost)}
    <path d="M400,100 l16,-10 v20 z M432,100 l-16,-10 v20 z" class="valve"></path>
    <text x="424" y="132" font-size="11" class="t-muted">${p.bypass == null ? "" : t("Bypass {pct} %", { pct: Math.round(p.bypass) })}</text>
    ${pipe("M416,110 V200 H470", "vl", hotWater && running)}${pipe("M470,245 H370", "rl", hotWater && running)}
    <rect x="470" y="170" width="90" height="110" rx="40" class="tank ${hotWater ? "on" : ""}"></rect>
    <text x="515" y="218" font-size="12" text-anchor="middle">${tc("hot_water", "Speicher")}</text>
    <text x="515" y="236" font-size="12" text-anchor="middle" class="t-dhw">${hotWater ? tc("hot_water", "lädt") : ""}</text>
    ${pipe("M432,100 H600 V70 H630", "vl", heating)}${pipe("M630,140 H600 V150 H370", "rl", heating)}
    <text x="440" y="90" font-size="11" class="t-muted">${p.blocked ? t("Heizung gesperrt") : heating ? t("Heizung") : t("Heizung (gerade nicht)")}</text>
    <rect x="630" y="40" width="352" height=${houseH} rx="10" class="house"></rect>
    <text x="640" y="32" font-size="12" class="t-muted">${t("Haus · Raum-Ist {room} °C, Raum-Soll {setpoint} °C", { room: one(p.room), setpoint: one(p.setpoint) })}</text>
    ${rooms.map(roomBox)}
  </svg>`;
}

// ---------- History ----------

const HOUR = 3600e3;
const GAP_MS = 11 * 60e3;

/** Points split where samples are missing (more than gap apart), as polyline point lists. */
function segments(items, x, y, gap = GAP_MS) {
  const parts = [];
  let current = [];
  let last = null;
  for (const [time, value] of items) {
    if (value == null || !Number.isFinite(value)) continue;
    if (last != null && time - last > gap && current.length) {
      parts.push(current);
      current = [];
    }
    current.push(`${x(time).toFixed(1)},${y(value).toFixed(1)}`);
    last = time;
  }
  if (current.length) parts.push(current);
  return parts;
}

/** Steps of a value that holds until the next change: [[time, value], ...] to points. */
function stepPoints(changes, end) {
  const points = [];
  changes.forEach(([time, value], i) => {
    if (i) points.push([time, changes[i - 1][1]]);
    points.push([time, value]);
  });
  if (changes.length) points.push([end, changes[changes.length - 1][1]]);
  return points;
}

/** Runs of rows where test holds, as [from, to] times (a row covers 5 minutes). */
function runs(rows, test) {
  const result = [];
  let open = null;
  let last = null;
  for (const row of rows) {
    const time = Date.parse(row.start);
    const hit = test(row);
    if (hit && open != null && last != null && time - last > GAP_MS) {
      result.push([open, last + 5 * 60e3]);
      open = null;
    }
    if (hit && open == null) open = time;
    if (!hit && open != null) {
      result.push([open, time]);
      open = null;
    }
    last = time;
  }
  if (open != null) result.push([open, (last ?? open) + 5 * 60e3]);
  return result;
}

function range(values, pad, minSpan) {
  const known = values.filter((v) => v != null && Number.isFinite(v));
  if (!known.length) return null;
  let low = Math.min(...known) - pad;
  let high = Math.max(...known) + pad;
  if (high - low < minSpan) {
    const mid = (low + high) / 2;
    low = mid - minSpan / 2;
    high = mid + minSpan / 2;
  }
  return [Math.floor(low), Math.ceil(high)];
}

function ticks([low, high], count = 4) {
  const span = high - low;
  const step = [1, 2, 5, 10, 20].find((s) => span / s <= count) ?? 50;
  const result = [];
  for (let v = Math.ceil(low / step) * step; v <= high; v += step) result.push(v);
  return result;
}

/**
 * The last hours: above the room temperature, single rooms and the room setpoint (the question the page
 * answers first: is the room where it should be); below flow, return, flow target, the set value in the heat
 * pump (steps, a dot per write) and what Sunflow would have written (dashed). The flow's scale follows the
 * heating circuit: hot water and defrost leave it (clipped), their bands say why.
 * Bands: fast changes (above); hot water, defrost, block (below); a strip for the compressor.
 */
export function historyChart(history, { names = {}, setLabel = null } = {}) {
  const rows = history?.rows ?? [];
  if (!rows.length) return nothing;
  const W = 960;
  const L = 40;
  const R = 12;
  // Panel 2 (rooms) above, panel 1 (flow) below it, the compressor strip under the flow
  const top2 = 24;
  const h2 = 150;
  const top1 = top2 + h2 + 34;
  const h1 = 170;
  const strip = top1 + h1 + 6;
  const H = strip + 8 + 26;
  const since = Date.parse(history.since);
  const until = Date.parse(history.until);
  const x = (time) => L + ((time - since) / (until - since)) * (W - L - R);
  const mid = (row) => Date.parse(row.start) + 2.5 * 60e3;
  const events = history.events ?? [];
  // The set value (as Max T-Vorlauf or as the slope of the heat pump's own curve); not its room setpoint and
  // upper limit written with that curve
  const writes = events.filter((e) => e.kind === "write" && e.value_c != null && e.reason !== "curve_room" && e.reason !== "curve_limit");
  const real = writes.filter((e) => e.shadow === false);
  const virtual = writes.filter((e) => e.shadow !== false);
  // Compressor stops in heating (a cross at Tv)
  const stops = events.filter((e) => e.kind === "stop" && (e.activity == null || e.activity === "heating") && (e.tv_c != null || e.tv_max_c != null));
  // The scale of the flow: the heating circuit's own values (hot water and defrost go far beyond them)
  const circuit = rows.filter((r) => r.activity !== "hot_water" && r.activity !== "defrost");
  const flowRange = range(
    (circuit.length ? circuit : rows).flatMap((r) => [r.tv_c, r.tr_c]).concat(rows.flatMap((r) => [r.target_c, r.set_value_c]), writes.map((e) => e.value_c)), 1, 8,
  ) ?? [20, 40];
  // The scale of the rooms: the room temperature and its setpoint (a single room far off, e.g. while airing, is clipped)
  const roomRange = range(rows.flatMap((r) => [r.room_c, r.room_setpoint_c]), 0.5, 2) ?? [19, 23];
  const y1 = (v) => top1 + h1 - ((v - flowRange[0]) / (flowRange[1] - flowRange[0])) * h1;
  const y2 = (v) => top2 + h2 - ((v - roomRange[0]) / (roomRange[1] - roomRange[0])) * h2;
  const line = (items, y, cls) => segments(items, x, y).map((pts) => svg`<polyline class=${cls} points=${pts.join(" ")}></polyline>`);
  const band = (from, to, top, height, cls) => svg`<rect class=${cls} x=${x(Math.max(from, since))} y=${top}
    width=${Math.max(1, x(Math.min(to, until)) - x(Math.max(from, since)))} height=${height}></rect>`;
  // Time axis: every 3 hours on the full hour (local time), more often for short spans
  const stepH = (until - since) / HOUR > 30 ? 12 : (until - since) / HOUR > 12 ? 3 : 1;
  const first = new Date(since);
  first.setMinutes(0, 0, 0);
  const grid = [];
  for (let time = first.getTime() + HOUR; time < until; time += HOUR) {
    if (new Date(time).getHours() % stepH === 0) grid.push(time);
  }
  const clock = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });
  const roomIds = [...new Set(rows.flatMap((r) => Object.keys(r.rooms ?? {})))];
  const hits = rows.map((row) => {
    const parts = [
      clock.format(new Date(Date.parse(row.start))),
      row.tv_c != null ? `${t("Vorlauf")} ${one(row.tv_c)} °C` : null,
      row.tr_c != null ? `${t("Rücklauf")} ${one(row.tr_c)} °C` : null,
      row.target_c != null ? `${t("Vorlauf-Ziel")} ${one(row.target_c)} °C` : null,
      row.set_value_c != null ? `${row.curve ? t("Vorlauf-Soll der WP") : setLabel ?? t("Stellwert der Wärmepumpe")} ${one(row.set_value_c)} °C` : null,
      row.room_c != null ? `${t("Raum-Ist")} ${one(row.room_c)} °C` : null,
      row.room_setpoint_c != null ? `${t("Raum-Soll")} ${one(row.room_setpoint_c)} °C` : null,
      ...roomIds.filter((e) => row.rooms?.[e] != null).map((e) => `${names[e] ?? e} ${one(row.rooms[e])} °C`),
    ].filter(Boolean);
    const start = Date.parse(row.start);
    return svg`<rect class="hit" x=${x(start)} y=${top2} width=${Math.max(1, x(start + 5 * 60e3) - x(start))} height=${top1 + h1 - top2}><title>${parts.join("\n")}</title></rect>`;
  });
  return svg`<svg class="diagram-svg history" viewBox=${`0 0 ${W} ${H}`} role="img" aria-label=${t("Verlauf der Wärmepumpe")}>
    <defs><clipPath id="hp-history-flow"><rect x=${L} y=${top1} width=${W - L - R} height=${h1}></rect></clipPath>
      <clipPath id="hp-history-rooms"><rect x=${L} y=${top2} width=${W - L - R} height=${h2}></rect></clipPath></defs>
    ${runs(rows, (r) => r.activity === "hot_water").map(([a, b]) => band(a, b, top1, h1, "band dhw"))}
    ${runs(rows, (r) => r.activity === "defrost").map(([a, b]) => band(a, b, top1, h1, "band defrost"))}
    ${runs(rows, (r) => r.blocked).map(([a, b]) => band(a, b, top1, h1, "band block"))}
    ${runs(rows, (r) => (r.ventilation ?? []).length > 0).map(([a, b]) => band(a, b, top2, h2, "band fast"))}
    ${runs(rows, (r) => (r.compressor ?? 0) >= 0.5).map(([a, b]) => band(a, b, strip, 8, "band compressor"))}
    ${grid.map((time) => svg`<line class="grid" x1=${x(time)} x2=${x(time)} y1=${top2} y2=${top1 + h1}></line>
      <text class="axis" x=${x(time)} y=${H - 6} text-anchor="middle">${clock.format(new Date(time))}</text>`)}
    ${ticks(flowRange).map((v) => svg`<line class="grid dotted" x1=${L} x2=${W - R} y1=${y1(v)} y2=${y1(v)}></line>
      <text class="axis" x="4" y=${y1(v) + 4}>${v}°</text>`)}
    ${ticks(roomRange, 4).map((v) => svg`<line class="grid dotted" x1=${L} x2=${W - R} y1=${y2(v)} y2=${y2(v)}></line>
      <text class="axis" x="4" y=${y2(v) + 4}>${v}°</text>`)}
    <text class="axis strong" x=${L + 4} y=${top2 - 8}>${t("Räume")}</text>
    <text class="axis strong" x=${L + 4} y=${top1 - 8}>${t("Vorlauf")}</text>
    <g clip-path="url(#hp-history-flow)">
    ${line(rows.map((r) => [mid(r), r.tr_c]), y1, "ln ret")}
    ${line(rows.map((r) => [mid(r), r.tv_c]), y1, "ln flow")}
    ${line(rows.map((r) => [mid(r), r.target_c]), y1, "ln target")}
    ${virtual.length
      ? line(stepPoints(virtual.map((e) => [Date.parse(e.at), e.value_c]), until), y1, "ln virtual")
      : nothing}
    ${line(rows.map((r) => [mid(r), r.set_value_c]), y1, "ln setpoint")}
    </g>
    ${real.map((e) => svg`<circle class="dot" cx=${x(Date.parse(e.at))} cy=${y1(e.value_c)} r="3.5"><title>${clock.format(new Date(e.at))}: ${one(e.from_c)} → ${one(e.value_c)} °C</title></circle>`)}
    ${virtual.map((e) => svg`<circle class="dot hollow" cx=${x(Date.parse(e.at))} cy=${y1(e.value_c)} r="3.5"><title>${clock.format(new Date(e.at))}: ${t("würde schreiben")} ${one(e.value_c)} °C</title></circle>`)}
    ${stops.map((e) => {
      const at = Date.parse(e.at);
      const v = Math.max(...[e.tv_c, e.tv_max_c].filter((x) => x != null));
      const cx = x(at);
      const cy = y1(Math.min(flowRange[1], Math.max(flowRange[0], v)));
      return svg`<path class="stop-mark" d=${`M${cx - 4},${cy - 4} L${cx + 4},${cy + 4} M${cx - 4},${cy + 4} L${cx + 4},${cy - 4}`}><title>${clock.format(new Date(at))}: ${t("Kompressor aus bei {tv} °C (Soll {setpoint} °C)", { tv: one(v), setpoint: one(e.setpoint_c) })}</title></path>`;
    })}
    <g clip-path="url(#hp-history-rooms)">
    ${roomIds.map((e) => line(rows.map((r) => [mid(r), r.rooms?.[e]]), y2, "ln single"))}
    ${line(rows.map((r) => [mid(r), r.room_setpoint_c]), y2, "ln room-set")}
    ${line(rows.map((r) => [mid(r), r.room_c]), y2, "ln room")}
    </g>
    <line class="now" x1=${x(until)} x2=${x(until)} y1=${top2} y2=${top1 + h1}></line>
    ${hits}
  </svg>`;
}

// ---------- Hold curve ----------

/**
 * The hold curve (design 8): the flow that holds the room at its setpoint over the outside temperature. chart:
 * the answer of /heat_pump/<id>/curve. Dashed the start curve, solid the curve in use, small dots what held the
 * room in the observed hours, and per range of the outside temperature a handle to drag up or down (also with
 * the arrow keys). pending: { [outside_c]: flow_c } moved but not saved yet; onMove(outside_c, flow_c) while
 * dragging.
 */
export function holdCurveChart(chart, { pending = {}, onMove = null } = {}) {
  if (!chart?.curve?.length) return nothing;
  const W = 960;
  const H = 340;
  const L = 40;
  const R = 12;
  const B = 34;
  const top = 14;
  const plotH = H - B - top;
  const low = chart.curve[0].outside_c;
  const high = chart.curve[chart.curve.length - 1].outside_c;
  const minC = chart.limits?.min_c;
  const maxC = chart.limits?.max_c;
  const handles = chart.handles ?? [];
  const moved = (h) => pending[h.outside_c] ?? h.flow_c;
  const shown = [
    ...handles.map(moved), ...(chart.observations ?? []).map((o) => o.flow_c), ...(chart.start ?? []).map((p) => p.flow_c),
    minC, maxC, chart.setpoint_c,
  ];
  const yRange = range(shown, 1, 10) ?? [20, 45];
  const x = (a) => L + ((a - low) / (high - low)) * (W - L - R);
  const y = (v) => top + plotH - ((v - yRange[0]) / (yRange[1] - yRange[0])) * plotH;
  const pts = (items) => items.map((p) => `${x(p.outside_c).toFixed(1)},${y(p.flow_c).toFixed(1)}`).join(" ");
  const snap = (v) => Math.round(Math.min(Math.max(v, yRange[0]), yRange[1]) * 2) / 2;
  const flowAt = (e) => {
    const rect = e.currentTarget.ownerSVGElement.getBoundingClientRect();
    const py = ((e.clientY - rect.top) / rect.height) * H;
    return snap(yRange[0] + ((top + plotH - py) / plotH) * (yRange[1] - yRange[0]));
  };
  const key = (e, h) => {
    const step = { ArrowUp: 0.5, ArrowDown: -0.5, PageUp: 2, PageDown: -2 }[e.key];
    if (!step || !onMove) return;
    e.preventDefault();
    onMove(h.outside_c, snap(moved(h) + step));
  };
  const xTicks = [];
  for (let a = Math.ceil(low / 5) * 5; a <= high; a += 5) xTicks.push(a);
  const anyPending = Object.keys(pending).length > 0;
  const now = chart.now;
  return svg`<svg class="diagram-svg curve" viewBox=${`0 0 ${W} ${H}`} role="group" aria-label=${t("Heizkurve")}>
    <defs><clipPath id="hp-curve-plot"><rect x=${L} y=${top} width=${W - L - R} height=${plotH}></rect></clipPath></defs>
    ${minC != null && maxC != null
      ? svg`<rect class="limits" x=${L} y=${y(Math.min(maxC, yRange[1]))} width=${W - L - R}
          height=${Math.max(0, y(Math.max(minC, yRange[0])) - y(Math.min(maxC, yRange[1])))}></rect>
        <text class="axis" x=${W - R - 4} y=${y(Math.min(maxC, yRange[1])) + 13} text-anchor="end">${t("Grenzen {min}–{max} °C", { min: one(minC), max: one(maxC) })}</text>`
      : nothing}
    ${ticks(yRange).map((v) => svg`<line class="grid dotted" x1=${L} x2=${W - R} y1=${y(v)} y2=${y(v)}></line>
      <text class="axis" x="4" y=${y(v) + 4}>${v}°</text>`)}
    ${xTicks.map((a) => svg`<text class="axis" x=${x(a)} y=${H - 19} text-anchor="middle">${a}°</text>`)}
    <text class="axis" x=${(W + L) / 2} y=${H - 4} text-anchor="middle">${t("Außentemperatur")}</text>
    <g clip-path="url(#hp-curve-plot)">
      ${(chart.observations ?? []).map((o) => svg`<circle class="dot point" cx=${x(o.outside_c)} cy=${y(o.flow_c)} r="2"></circle>`)}
      <polyline class="ln curve unsure" points=${pts(chart.start ?? [])}></polyline>
      <polyline class="ln curve" points=${pts(chart.curve)}></polyline>
      ${anyPending
        ? svg`<polyline class="ln curve pending" points=${pts(handles.map((h) => ({ outside_c: h.outside_c, flow_c: moved(h) })))}></polyline>`
        : nothing}
    </g>
    ${now
      ? svg`<line class="now" x1=${x(now.outside_c)} x2=${x(now.outside_c)} y1=${top} y2=${top + plotH}></line>
        <text class="axis strong" x=${x(now.outside_c) + (now.outside_c > (low + high) / 2 ? -6 : 6)} y=${top + 12}
          text-anchor=${now.outside_c > (low + high) / 2 ? "end" : "start"}>${t("jetzt: außen {outside} °C → {flow} °C", { outside: one(now.outside_c), flow: one(now.flow_c) })}</text>`
      : nothing}
    ${handles.map((h) => {
      const value = moved(h);
      const cls = `handle ${h.user ? "user" : h.hours > 0 ? "learned" : ""} ${pending[h.outside_c] != null ? "pending" : ""}`;
      return svg`<circle class=${cls} cx=${x(h.outside_c)} cy=${y(value)} r="7" tabindex=${onMove ? 0 : -1} role="slider"
        aria-orientation="vertical" aria-valuemin=${yRange[0]} aria-valuemax=${yRange[1]} aria-valuenow=${value}
        aria-label=${t("Vorlauf bei außen {outside} °C: {flow} °C", { outside: one(h.outside_c), flow: one(value) })}
        @pointerdown=${(e) => { if (!onMove) return; e.currentTarget.setPointerCapture(e.pointerId); onMove(h.outside_c, flowAt(e)); }}
        @pointermove=${(e) => { if (onMove && e.currentTarget.hasPointerCapture(e.pointerId)) onMove(h.outside_c, flowAt(e)); }}
        @keydown=${(e) => key(e, h)}><title>${t("außen {outside} °C: {flow} °C", { outside: one(h.outside_c), flow: one(value) })}</title></circle>`;
    })}
  </svg>`;
}

// ---------- How far Sunflow lowers ----------

/**
 * The learned distances of the flow above the set value as one scale (design/heat_pump.md 11): the swing in
 * steady running, how far Sunflow lowers (allowed), what the heat pump survived and where it stopped. values:
 * guard.values; now_k: the flow above the effective setpoint now (null when not heating).
 */
export function marginGauge(values, nowK = null) {
  const swing = values?.steady_swing;
  const allowed = values?.allowed;
  const survived = values?.survived;
  const stopped = values?.stopped;
  const known = [swing, allowed, survived, stopped, nowK].filter((v) => v != null && Number.isFinite(v));
  if (!known.length) return nothing;
  const W = 960;
  const L = 16;
  const R = 16;
  const LANE = 18;
  const top = Math.max(2.5, Math.ceil((Math.max(...known) + 0.5) * 2) / 2);
  const x = (k) => L + (Math.min(Math.max(k, 0), top) / top) * (W - L - R);
  const k2 = (v) => decimal(v.toFixed(1));
  const marks = [
    swing != null ? { k: swing, text: t("Schwanken {k} K", { k: k2(swing) }) } : null,
    allowed != null ? { k: allowed, text: t("bis hier senkt Sunflow ab: {k} K", { k: k2(allowed) }), cls: "strong" } : null,
    survived != null ? { k: survived, text: t("lief schon ohne Abschalten: {k} K", { k: k2(survived) }) } : null,
    stopped != null ? { k: stopped, text: t("hier schaltet die WP ab: {k} K", { k: k2(stopped) }), cls: "stop" } : null,
    nowK != null ? { k: nowK, text: nowK < 0 ? t("jetzt {k} K (unter dem Stellwert)", { k: k2(nowK) }) : t("jetzt {k} K", { k: k2(nowK) }), cls: "now" } : null,
  ].filter(Boolean).sort((m, n) => m.k - n.k);
  // Each label takes the first lane (alternating above and below the bar) where it does not touch the one before
  const lanes = [];
  for (const m of marks) {
    const width = m.text.length * 6.6 + 12;
    const cx = x(m.k);
    const anchor = cx + width / 2 > W - R ? "end" : cx - width / 2 < L ? "start" : "middle";
    const left = anchor === "start" ? cx : anchor === "end" ? cx - width : cx - width / 2;
    let lane = lanes.findIndex((end) => end < left);
    if (lane < 0) { lanes.push(0); lane = lanes.length - 1; }
    lanes[lane] = left + width;
    Object.assign(m, { anchor, lane, below: lane % 2 === 1, depth: Math.floor(lane / 2) });
  }
  const above = Math.ceil(lanes.length / 2);
  const below = Math.floor(lanes.length / 2);
  const barH = 22;
  const barY = 14 + above * LANE;
  const H = barY + barH + 14 + below * LANE + 36;
  const zone = (from, to, cls) => (from == null || to == null || to <= from ? nothing
    : svg`<rect class=${`gz ${cls}`} x=${x(from)} y=${barY} width=${x(to) - x(from)} height=${barH}></rect>`);
  const ticksK = [];
  for (let k = 0; k <= top + 1e-9; k += 0.5) ticksK.push(k);
  const axisY = barY + barH + 14 + below * LANE + 14;
  return svg`<svg class="diagram-svg gauge" viewBox=${`0 0 ${W} ${H}`} role="img"
      aria-label=${t("Abstand des Vorlaufs über dem Stellwert: wie weit Sunflow absenkt und wo die Wärmepumpe abschaltet")}>
    ${zone(0, swing ?? allowed, "ok")}
    ${zone(swing, allowed, "use")}
    ${zone(allowed, stopped ?? top, "risk")}
    ${zone(stopped, top, "stop")}
    <rect class="gz frame" x=${L} y=${barY} width=${W - L - R} height=${barH}></rect>
    ${ticksK.map((k) => svg`<line class="grid" x1=${x(k)} x2=${x(k)} y1=${barY + barH} y2=${barY + barH + 4}></line>
      <text class="axis" x=${x(k)} y=${axisY} text-anchor="middle">${k2(k)}</text>`)}
    <text class="axis" x=${L} y=${H - 4}>${t("Vorlauf über dem Stellwert in K")}</text>
    ${marks.map((m) => {
      const textY = m.below ? barY + barH + 14 + m.depth * LANE + 12 : barY - 6 - m.depth * LANE;
      return svg`
        ${m.cls === "now"
          ? svg`<circle class="gnow" cx=${x(m.k)} cy=${barY + barH / 2} r="7"></circle>`
          : svg`<line class=${`gm ${m.cls ?? ""}`} x1=${x(m.k)} x2=${x(m.k)} y1=${barY} y2=${barY + barH}></line>`}
        <line class="gm lead" x1=${x(m.k)} x2=${x(m.k)} y1=${m.below ? barY + barH : textY + 3} y2=${m.below ? textY - 10 : barY}></line>
        <text class=${`axis ${m.cls ? "strong" : ""}`} x=${x(m.k)} y=${textY} text-anchor=${m.anchor}>${m.text}</text>`;
    })}
  </svg>`;
}

// ---------- The house from now: without heating and at the highest output so far ----------

/**
 * The room over the next hours from now (design/heat_pump.md 14.1): without heating and with the heat pump at the
 * highest output it delivered so far at this outside temperature (left out before one is learned), the outside
 * temperature held; the room setpoint as a line. trend: everyday.trend of /heat_pump/<id>/house_model.
 */
export function trendChart(trend) {
  if (!trend?.off?.length) return nothing;
  const W = 960;
  const H = 260;
  const L = 44;
  const R = 150;
  const top = 12;
  const B = 34;
  const plotH = H - top - B;
  const hours = trend.off.length;
  const full = trend.full ?? null;
  const all = [trend.room_c, trend.setpoint_c, ...trend.off, ...(full ?? [])];
  const yRange = range(all, 0.3, 2) ?? [18, 24];
  const x = (h) => L + (h / hours) * (W - L - R);
  const y = (v) => top + plotH - ((Math.min(Math.max(v, yRange[0]), yRange[1]) - yRange[0]) / (yRange[1] - yRange[0])) * plotH;
  const line = (values) => [trend.room_c, ...values].map((v, h) => `${x(h).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const end = (values, cls, label) => svg`<text class=${`axis ${cls}`} x=${x(hours) + 8} y=${y(values[values.length - 1]) + 4}>${label}</text>`;
  const xTicks = [];
  for (let h = 0; h <= hours; h += 6) xTicks.push(h);
  return svg`<svg class="diagram-svg trend" viewBox=${`0 0 ${W} ${H}`} role="img"
      aria-label=${full
        ? t("Raumtemperatur der nächsten {hours} Stunden ohne Heizung und mit der bisher höchsten Leistung", { hours })
        : t("Raumtemperatur der nächsten {hours} Stunden ohne Heizung", { hours })}>
    ${ticks(yRange).map((v) => svg`<line class="grid dotted" x1=${L} x2=${x(hours)} y1=${y(v)} y2=${y(v)}></line>
      <text class="axis" x="4" y=${y(v) + 4}>${decimal(v.toFixed(1))}°</text>`)}
    ${xTicks.map((h) => svg`<text class="axis" x=${x(h)} y=${H - 18} text-anchor="middle">${h ? `+${h} h` : t("jetzt")}</text>`)}
    <line class="ln room-set" x1=${L} x2=${x(hours)} y1=${y(trend.setpoint_c)} y2=${y(trend.setpoint_c)}></line>
    <text class="axis" x=${x(hours) + 8} y=${y(trend.setpoint_c) + 4}>${t("Raum-Soll")}</text>
    ${full ? svg`<polyline class="ln trend-full" points=${line(full)}></polyline>` : nothing}
    <polyline class="ln trend-off" points=${line(trend.off)}></polyline>
    ${full ? end(full, "t-hot", t("bisher höchste")) : nothing}
    ${end(trend.off, "t-cold", t("Heizung aus"))}
    <circle class="dot" cx=${x(0)} cy=${y(trend.room_c)} r="4"></circle>
    <text class="axis" x=${(W - R + L) / 2} y=${H - 2} text-anchor="middle">${t("bei außen {outside} °C wie jetzt", { outside: one(trend.outside_c) })}</text>
  </svg>`;
}

// ---------- Preview of the heating curve ----------

/**
 * Preview (design 16): above the room – measured and modelled over the last hours, then predicted with the
 * current curve and with the entered values, the room setpoint and when each reaches it; below the flow
 * both curves ask for. preview: the answer of /heat_pump/<id>/preview.
 */
export function previewChart(preview) {
  if (!preview || preview.state !== "ok") return nothing;
  const W = 960;
  const L = 40;
  const R = 12;
  const top1 = 24;
  const h1 = 200;
  const top2 = top1 + h1 + 34;
  const h2 = 90;
  const H = top2 + h2 + 26;
  const past = preview.past ?? [];
  const times = (preview.times ?? []).map((v) => Date.parse(v));
  const start = Date.parse(preview.start);
  const since = past.length ? Date.parse(past[0].at) : start;
  const until = times.length ? times[times.length - 1] : start;
  const x = (time) => L + ((time - since) / (until - since)) * (W - L - R);
  const setpoint = preview.setpoint_c;
  const room0 = preview.model?.room_c;
  const series = (key) => [[start, room0], ...times.map((time, i) => [time, preview[key].room_c[i]])];
  const roomRange = range([
    setpoint, room0, ...past.flatMap((p) => [p.room_c, p.model_c]), ...preview.current.room_c, ...preview.entered.room_c,
  ], 0.3, 2) ?? [20, 24];
  const flowRange = range([...preview.current.flow_c, ...preview.entered.flow_c], 1, 6) ?? [25, 35];
  const y1 = (v) => top1 + h1 - ((v - roomRange[0]) / (roomRange[1] - roomRange[0])) * h1;
  const y2 = (v) => top2 + h2 - ((v - flowRange[0]) / (flowRange[1] - flowRange[0])) * h2;
  const line = (items, y, cls) => segments(items, x, y, 2 * HOUR).map((pts) => svg`<polyline class=${cls} points=${pts.join(" ")}></polyline>`);
  const days = (until - since) / HOUR > 60;
  const dateFmt = new Intl.DateTimeFormat(locale(), days ? { weekday: "short", hour: "2-digit" } : { hour: "2-digit", minute: "2-digit" });
  const stepH = (until - since) / HOUR > 120 ? 24 : (until - since) / HOUR > 60 ? 12 : 6;
  const grid = [];
  const first = new Date(since);
  first.setMinutes(0, 0, 0);
  for (let time = first.getTime() + HOUR; time < until; time += HOUR) {
    if (new Date(time).getHours() % stepH === 0) grid.push(time);
  }
  const reach = (variant, cls) => {
    const at = preview[variant].reach_at;
    if (!at) return nothing;
    const cx = x(Date.parse(at));
    return svg`<line class=${`reach ${cls}`} x1=${cx} x2=${cx} y1=${top1} y2=${top1 + h1}></line>
      <circle class=${`dot ${cls}`} cx=${cx} cy=${y1(setpoint)} r="4.5"><title>${t("Soll erreicht {time}", { time: dateFmt.format(new Date(at)) })}</title></circle>`;
  };
  const hits = times.map((time, i) => {
    const parts = [
      dateFmt.format(new Date(time)),
      `${t("außen")} ${one(preview.outside_c[i])} °C`,
      `${t("aktuelle Kurve")}: ${t("Raum")} ${one(preview.current.room_c[i])} °C, ${t("Vorlauf")} ${one(preview.current.flow_c[i])} °C`,
      `${t("eingegeben")}: ${t("Raum")} ${one(preview.entered.room_c[i])} °C, ${t("Vorlauf")} ${one(preview.entered.flow_c[i])} °C`,
    ];
    const left = i ? times[i - 1] : start;
    return svg`<rect class="hit" x=${x(left)} y=${top1} width=${Math.max(1, x(time) - x(left))} height=${top2 + h2 - top1}><title>${parts.join("\n")}</title></rect>`;
  });
  return svg`<svg class="diagram-svg history" viewBox=${`0 0 ${W} ${H}`} role="img" aria-label=${t("Vorschau der Heizkurve")}>
    <rect class="band past" x=${L} y=${top1} width=${Math.max(0, x(start) - L)} height=${h1}></rect>
    ${grid.map((time) => svg`<line class="grid" x1=${x(time)} x2=${x(time)} y1=${top1} y2=${top2 + h2}></line>
      <text class="axis" x=${x(time)} y=${H - 6} text-anchor="middle">${dateFmt.format(new Date(time))}</text>`)}
    ${ticks(roomRange, 4).map((v) => svg`<line class="grid dotted" x1=${L} x2=${W - R} y1=${y1(v)} y2=${y1(v)}></line>
      <text class="axis" x="4" y=${y1(v) + 4}>${v}°</text>`)}
    ${ticks(flowRange, 3).map((v) => svg`<line class="grid dotted" x1=${L} x2=${W - R} y1=${y2(v)} y2=${y2(v)}></line>
      <text class="axis" x="4" y=${y2(v) + 4}>${v}°</text>`)}
    <text class="axis strong" x=${L + 4} y=${top1 - 8}>${t("Raum")}</text>
    <text class="axis strong" x=${L + 4} y=${top2 - 6}>${t("Vorlauf")}</text>
    <line class="ln room-set" x1=${L} x2=${W - R} y1=${y1(setpoint)} y2=${y1(setpoint)}></line>
    ${line(past.map((p) => [Date.parse(p.at), p.model_c]), y1, "ln model")}
    ${line(past.map((p) => [Date.parse(p.at), p.room_c]), y1, "ln room")}
    ${line(series("current"), y1, "ln pv-current")}
    ${line(series("entered"), y1, "ln pv-entered")}
    ${reach("current", "pv-current")}
    ${reach("entered", "pv-entered")}
    ${line(times.map((time, i) => [time, preview.current.flow_c[i]]), y2, "ln pv-current")}
    ${line(times.map((time, i) => [time, preview.entered.flow_c[i]]), y2, "ln pv-entered")}
    <line class="now" x1=${x(start)} x2=${x(start)} y1=${top1} y2=${top2 + h2}></line>
    ${hits}
  </svg>`;
}

export const diagramStyles = css`
  .diagram { width: 100%; overflow-x: auto; }
  .diagram-svg { display: block; width: 100%; height: auto; }
  .diagram-svg.chain, .diagram-svg.plant { min-width: 680px; }
  .diagram-svg.history { min-width: 560px; }
  .diagram-svg text { fill: var(--sf-text); font-family: inherit; }
  .diagram-svg .t-muted { fill: var(--sf-muted); }
  .diagram-svg .t-dhw { fill: var(--hp-dhw); }
  .blk { cursor: pointer; outline: none; }
  .blk rect { fill: var(--sf-subtle); stroke: var(--sf-border-strong); stroke-width: 1.5; }
  .blk:hover rect, .blk:focus-visible rect { stroke: var(--sf-primary); }
  .blk.sel rect { stroke: var(--sf-primary); stroke-width: 3; fill: var(--sf-primary-bg); }
  .blk.frozen rect { stroke-dasharray: 5 4; opacity: .75; }
  .blk.acting rect { stroke: var(--sf-warn-text); stroke-width: 2.5; fill: var(--sf-warn-bg); }
  .blk.warn rect { stroke: var(--sf-error-text); stroke-width: 2.5; }
  .key-frozen { fill: var(--sf-subtle); stroke: var(--sf-border-strong); stroke-dasharray: 4 3; }
  .key-acting { fill: var(--sf-warn-bg); stroke: var(--sf-warn-text); }
  .sum { fill: var(--sf-surface); stroke: var(--sf-muted); stroke-width: 2; }
  .wire { fill: none; stroke: var(--sf-muted); stroke-width: 2; }
  .wire.frozen { stroke-dasharray: 4 4; opacity: .6; }
  .wire.live { stroke: var(--sf-primary); stroke-width: 2.5; }
  .wire.feedback { stroke-dasharray: 2 5; }
  .unit, .room { fill: var(--sf-subtle); stroke: var(--sf-border-strong); }
  .room.fast { stroke: var(--hp-cold); stroke-dasharray: 4 3; stroke-width: 2; }
  .house { fill: none; stroke: var(--sf-border); stroke-dasharray: 4 4; }
  .tank { fill: var(--sf-subtle); stroke: var(--sf-border-strong); }
  .tank.on { stroke: var(--hp-dhw); stroke-width: 3; }
  .fan-ring { fill: none; stroke: var(--sf-border-strong); stroke-width: 2; }
  .fan path { fill: var(--sf-muted); }
  .fan.spin { transform-box: fill-box; transform-origin: center; animation: hp-spin 1.2s linear infinite; }
  .valve { fill: var(--sf-text); }
  .pipe { fill: none; stroke-width: 7; stroke-linecap: round; }
  .pipe.vl { stroke: var(--hp-hot); }
  .pipe.rl { stroke: var(--hp-cold); }
  .pipe.off { opacity: .18; }
  .pipe-flow { fill: none; stroke: var(--sf-surface); stroke-width: 2; stroke-dasharray: 3 14; animation: hp-flow 1s linear infinite; }
  .pipe-flow.rev { animation-direction: reverse; }
  @media (prefers-reduced-motion: reduce) { .fan.spin, .pipe-flow { animation: none; } }
  @keyframes hp-flow { to { stroke-dashoffset: -17; } }
  @keyframes hp-spin { to { transform: rotate(360deg); } }
  .grid { stroke: var(--sf-border); stroke-width: 1; }
  .grid.dotted { stroke-dasharray: 2 4; }
  .axis { fill: var(--sf-muted); font-size: 11px; }
  .axis.strong { fill: var(--sf-text); font-weight: 600; font-size: 12px; }
  .band.dhw { fill: var(--hp-dhw); opacity: .16; }
  .band.defrost { fill: var(--hp-cold); opacity: .14; }
  .band.block { fill: var(--sf-muted); opacity: .16; }
  .band.fast { fill: var(--hp-cold); opacity: .12; }
  .band.compressor { fill: var(--sf-ok); opacity: .7; }
  .ln { fill: none; stroke-width: 2; stroke-linejoin: round; }
  .ln.flow { stroke: var(--hp-hot); }
  .ln.ret { stroke: var(--hp-cold); opacity: .6; }
  .ln.target { stroke: var(--sf-series-3); stroke-width: 2.5; }
  .ln.setpoint { stroke: var(--sf-text); stroke-width: 2.5; }
  .ln.virtual { stroke: var(--sf-series-6); stroke-dasharray: 5 4; }
  .ln.room { stroke: var(--sf-series-1); stroke-width: 2.5; }
  .ln.single { stroke: var(--sf-series-1); stroke-width: 1; opacity: .25; }
  .ln.room-set { stroke: var(--sf-series-4); stroke-dasharray: 6 3; }
  .ln.curve { stroke: var(--sf-series-2); stroke-width: 2.5; }
  .ln.curve.unsure { stroke-dasharray: 6 3; }
  .ln.model { stroke: var(--sf-series-1); stroke-dasharray: 4 4; opacity: .7; }
  .ln.pv-current { stroke: var(--sf-muted); stroke-width: 2; }
  .ln.pv-entered { stroke: var(--sf-series-2); stroke-width: 2.5; }
  .dot.pv-current { fill: var(--sf-muted); }
  .dot.pv-entered { fill: var(--sf-series-2); }
  .reach { stroke-width: 1; stroke-dasharray: 3 3; }
  .reach.pv-current { stroke: var(--sf-muted); }
  .reach.pv-entered { stroke: var(--sf-series-2); }
  .band.past { fill: var(--sf-muted); opacity: .06; }
  .dot { fill: var(--sf-text); }
  .stop-mark { stroke: var(--sf-error-text); stroke-width: 2; fill: none; }
  .dot.hollow { fill: var(--sf-surface); stroke: var(--sf-series-6); stroke-width: 1.5; }
  .dot.point { fill: var(--sf-series-1); opacity: .45; }
  .dot.typical { fill: var(--sf-series-2); }
  .limits { fill: var(--sf-ok); opacity: .07; }
  .ln.curve.pending { stroke: var(--sf-primary); stroke-dasharray: 3 3; stroke-width: 2; }
  .handle { fill: var(--sf-surface); stroke: var(--sf-series-2); stroke-width: 2; cursor: ns-resize; touch-action: none; outline: none; }
  .handle.learned { fill: var(--sf-series-2); }
  .handle.user { fill: var(--sf-series-4); stroke: var(--sf-series-4); }
  .handle.pending { fill: var(--sf-primary); stroke: var(--sf-primary); }
  .gz.ok { fill: var(--sf-ok); opacity: .35; }
  .gz.use { fill: var(--sf-ok); opacity: .15; }
  .gz.risk { fill: var(--sf-warn-text); opacity: .18; }
  .gz.stop { fill: var(--sf-error-text); opacity: .3; }
  .gz.frame { fill: none; stroke: var(--sf-border-strong); }
  .gm { stroke: var(--sf-muted); stroke-width: 1.5; }
  .gm.strong { stroke: var(--sf-text); stroke-width: 2.5; }
  .gm.stop { stroke: var(--sf-error-text); stroke-width: 2.5; }
  .gm.lead { stroke: var(--sf-border-strong); stroke-width: 1; stroke-dasharray: 2 2; }
  .gnow { fill: var(--sf-primary); stroke: var(--sf-surface); stroke-width: 2; }
  .ln.trend-off { stroke: var(--hp-cold); stroke-width: 2.5; }
  .ln.trend-full { stroke: var(--hp-hot); stroke-width: 2.5; }
  .t-hot { fill: var(--hp-hot); }
  .t-cold { fill: var(--hp-cold); }
  .handle:hover, .handle:focus-visible { stroke: var(--sf-text); stroke-width: 3; }
  .legend i.knob { width: 10px; height: 10px; border-radius: 50%; }
  .legend i.knob.hollow { background: var(--sf-surface); border: 2px solid var(--sf-series-2); box-sizing: border-box; }
  .now { stroke: var(--sf-primary); stroke-width: 1.5; }
  .hit { fill: transparent; }
  .hit:hover { fill: var(--sf-text); fill-opacity: .06; }
  .legend { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 13px; color: var(--sf-muted); }
  .legend i { display: inline-block; width: 18px; height: 3px; vertical-align: middle; margin-right: 5px; border-radius: 2px; }
  .legend i.dash { height: 0; border-top: 2px dashed; border-radius: 0; }
  .legend i.box { height: 10px; opacity: .4; }
`;
