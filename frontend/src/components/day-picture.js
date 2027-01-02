import { LitElement, css, html, nothing, svg } from "../../vendor/lit-all.min.js";
import { formatValue } from "../lib/format.js";
import { locale, t } from "../lib/i18n.js";
import { DAY_SLOTS, consumerRuns, moments, nightTimes, runs, spread } from "../lib/plan-story.js";
import { uiSheet } from "../lib/ui.js";

const QUARTER = 15 * 60 * 1000;
const HOUR = 4 * QUARTER;
// From this width on the labels stand beside their rows
const WIDE = 720;
const GUTTER = 220;
const MARK = 11;
// Colours of a consumer by its kind; its label says which one it is
const KINDS = { vehicle: ["car", "var(--sf-series-6)"], heater: ["water", "var(--sf-series-4)"], load: ["plug", "var(--sf-series-5)"] };

const time = new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" });
const dayTime = new Intl.DateTimeFormat(locale(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
const weekday = new Intl.DateTimeFormat(locale(), { weekday: "short" });
const ct = (euro) => formatValue(euro * 100, "ct");
const r = (value) => Math.round(value * 10) / 10;

// Outlines on a grid of 24
const ICONS = {
  sun: svg`<circle cx="12" cy="12" r="4"/><path d="M12 2.500V5M12 19v2.500M2.5 12H5M19 12h2.500M5.3 5.300l1.8 1.800M16.9 16.900l1.8 1.800M5.3 18.700l1.8-1.800M16.9 7.100l1.8-1.8"/>`,
  price: svg`<circle cx="12" cy="12" r="8.5"/><path d="M15.5 8.600a4.6 4.6 0 1 0 0 6.800M6.8 10.800h6M6.8 13.200h6"/>`,
  house: svg`<path d="M4 11.5 12 4.500l8 7V20H4z"/><path d="M10 20v-5.500h4V20"/>`,
  battery: svg`<rect x="6" y="6" width="12" height="14.5" rx="2"/><path d="M10 3.500h4M12.7 9.5 10 13.500h4l-2.7 4"/>`,
  car: svg`<path d="M3.5 16.500v-4l2-1 1.8-4.200h9.400l1.8 4.2 2 1v4z"/><path d="M5.5 11.500h13"/><circle cx="7.5" cy="16.8" r="1.9"/><circle cx="16.5" cy="16.8" r="1.9"/>`,
  water: svg`<path d="M12 3.500c3.6 4.4 5.8 7.2 5.8 10.400a5.8 5.8 0 0 1-11.6 0C6.2 10.7 8.4 7.9 12 3.500z"/><path d="M9.3 14.300a2.8 2.8 0 0 0 2.7 2.7"/>`,
  plug: svg`<path d="M7.5 9.500h9v3a4.5 4.5 0 0 1-9 0zM10 9.500v-5M14 9.500v-5M12 17v4"/>`,
  grid: svg`<path d="M9 21 12 4l3 17"/><path d="M6.5 8.500h11M8 13h8M9.7 17h4.600M6.5 8.500v2M17.5 8.500v2"/>`,
};

/** The coming 24 hours of a plan in one picture: what Sunflow sees coming and what it makes of it. */
class SunflowDayPicture extends LitElement {
  static properties = {
    plan: { attribute: false },
    _first: { state: true },
    _at: { state: true },
    _width: { state: true },
  };

  static styles = [uiSheet, css`
    :host { display: block; margin: 16px 0; }
    .head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
    h2 { margin: 0; font-size: 18px; }
    .tag { padding: 2px 8px; border-radius: 999px; background: var(--sf-neutral-bg); color: var(--sf-neutral-text); font-size: 12px; }
    .range { margin-left: auto; display: flex; align-items: center; gap: 4px; color: var(--sf-muted); font-size: 14px; }
    .range button { width: 44px; height: 44px; border: 0; border-radius: var(--sf-radius-sm); background: none; color: var(--sf-text); font-size: 20px; cursor: pointer; }
    .range button:hover:not(:disabled) { background: var(--sf-subtle); }
    .picture { position: relative; }
    svg { display: block; }
    svg.chart { touch-action: pan-y; cursor: crosshair; border-radius: var(--sf-radius-sm); }
    svg.chart:focus:not(:focus-visible) { outline: none; }
    .night { stop-color: var(--sf-sky-night); }
    .dusk { stop-color: var(--sf-sky-dusk); }
    .day { stop-color: var(--sf-sky-day); }
    svg text { font-size: 12px; fill: var(--sf-text); }
    svg .axis { fill: var(--sf-muted); }
    svg .strong { font-weight: 600; paint-order: stroke; stroke: var(--sf-surface); stroke-width: 4px; stroke-linejoin: round; }
    .label { position: absolute; left: 0; display: flex; align-items: center; gap: 8px; pointer-events: none; }
    .label svg { flex: none; }
    .label span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .label .name { font-size: 14px; font-weight: 600; }
    .label .more { color: var(--sf-muted); font-size: 12px; }
    .wide .label > div { min-width: 0; display: flex; flex-direction: column; }
    .narrow .label > div { min-width: 0; display: flex; align-items: baseline; gap: 8px; }
    .values {
      position: absolute; top: 4px; z-index: 1; box-sizing: border-box; width: 190px; padding: 8px 10px; pointer-events: none; font-size: 13px;
      border: 1px solid var(--sf-border); border-radius: var(--sf-radius-sm); background: var(--sf-surface); box-shadow: var(--sf-shadow-md);
    }
    .values dl { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 10px; margin: 4px 0 0; }
    .values dt { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--sf-muted); }
    .values dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; }
    ol { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr)); gap: 10px; margin: 12px 0 0; padding: 0; list-style: none; }
    li { display: flex; gap: 10px; padding: 10px 12px; border: 1px solid var(--sf-border); border-radius: var(--sf-radius-sm); background: var(--sf-subtle); font-size: 14px; }
    li strong { display: block; }
    li span { color: var(--sf-muted); font-size: 13px; }
    li b { flex: none; width: 22px; height: 22px; border-radius: 50%; background: var(--sf-text); color: var(--sf-surface); font-size: 13px; line-height: 22px; text-align: center; }
  `];

  constructor() {
    super();
    this._first = 0;
    this._at = null;
    this._width = 0;
  }

  connectedCallback() {
    super.connectedCallback();
    this._watch = new ResizeObserver(([entry]) => {
      this._width = Math.floor(entry.contentRect.width);
    });
    this._watch.observe(this);
    this._away = (event) => {
      if (!event.composedPath().includes(this)) this._at = null;
    };
    window.addEventListener("pointerdown", this._away);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._watch.disconnect();
    window.removeEventListener("pointerdown", this._away);
  }

  willUpdate(changed) {
    // A new plan may be shorter and starts later
    if (changed.has("plan")) this._move(0);
  }

  get _last() {
    return Math.max((this.plan?.slots.length ?? 0) - DAY_SLOTS, 0);
  }

  _move(slots) {
    const first = Math.min(Math.max(this._first + slots, 0), this._last);
    if (first !== this._first) this._at = null;
    this._first = first;
  }

  /** The rows there are, top to bottom; every consumer has its own. */
  _rows(slots) {
    const { plan } = this;
    const controlled = plan.controlled ?? [];
    const onlyPlanned = (id) => controlled.length > 0 && Boolean(id) && !controlled.includes(id);
    return [
      (plan.pv_planes || plan.slots.some((s) => s.pv_w > 0)) && { key: "sun", height: 110, name: t("Sonne"), more: t("Prognose"), color: "var(--sf-series-2)", draw: this._sky, value: (s) => formatValue(s.pv_w, "W") },
      { key: "price", height: 62, name: t("Strompreis"), more: slots.some((s) => s.price_estimated) ? t("teils geschätzt") : t("je Viertelstunde"), color: "var(--sf-series-1)", draw: this._prices, value: (s) => `${s.price_estimated ? "≈ " : ""}${ct(s.price)}` },
      { key: "house", height: 40, name: t("Haushalt"), more: t("erwartet"), color: "var(--sf-series-neutral)", draw: this._house, value: (s) => formatValue(s.load_w, "W") },
      plan.battery && { key: "battery", height: 76, name: t("Speicher"), more: onlyPlanned(plan.battery_device) ? t("nur Plan") : t("Ladestand"), color: "var(--sf-series-3)", draw: this._battery, value: (s) => formatValue((s.soc_wh / plan.battery.capacity_wh) * 100, "%") },
      ...(plan.flex ?? []).map((f) => {
        const [key, color] = KINDS[f.kind] ?? KINDS.load;
        const more = onlyPlanned(f.device_id) ? t("nur Plan") : f.deadline ? t("fertig bis {time}", { time: dayTime.format(new Date(f.deadline)) }) : "";
        return { key, height: 32, name: f.name, more, color, draw: this._consumer, value: (s) => formatValue(s.flex_w?.[f.name] ?? 0, "W") };
      }),
      { key: "grid", height: 38, name: t("Netzbezug"), more: t("was übrig bleibt"), color: "var(--sf-series-1)", draw: this._grid, value: (s) => formatValue(s.import_w, "W") },
    ].filter(Boolean);
  }

  render() {
    const all = this.plan?.slots ?? [];
    const slots = all.slice(this._first, this._first + DAY_SLOTS);
    if (!slots.length) return nothing;
    const told = moments(this.plan, this._first);
    return html`
      <div class="head">
        <h2>${this._first ? t("24 Stunden im Plan") : t("Die nächsten 24 Stunden")}</h2>
        ${this.plan.controlled?.length ? nothing : html`<span class="tag">${t("Vorschau")}</span>`}
        <div class="range">
          ${this._last ? html`<button ?disabled=${!this._first} aria-label=${t("Früher")} @click=${() => this._move(-DAY_SLOTS)}>‹</button>` : nothing}
          <span>${dayTime.format(new Date(slots[0].start))} – ${dayTime.format(new Date(slots.at(-1).end))}</span>
          ${this._last ? html`<button ?disabled=${this._first >= this._last} aria-label=${t("Später")} @click=${() => this._move(DAY_SLOTS)}>›</button>` : nothing}
        </div>
      </div>
      ${this._width ? this._picture(slots, told) : nothing}
      ${told.length ? html`<ol>${told.map((moment, i) => html`<li><b>${i + 1}</b><div><strong>${moment.title}</strong><span>${moment.text}</span></div></li>`)}</ol>` : nothing}
    `;
  }

  _picture(slots, told) {
    const wide = this._width >= WIDE;
    const left = wide ? GUTTER : 0;
    const right = this._width;
    const start = Date.parse(slots[0].start);
    const end = Date.parse(slots.at(-1).end);
    const x = (moment) => left + ((right - left) * (moment - start)) / (end - start);
    let y = wide ? MARK + 3 : MARK;
    const rows = this._rows(slots).map((row, i) => {
      // Above its row a label leaves room for the marks on the first one
      const top = wide ? y : y + (i ? 26 : 24);
      y = top + row.height + 10;
      return { ...row, top };
    });
    const bottom = y - 10;
    const frame = { slots, left, right, start, end, x, step: (right - left) / slots.length };
    const marks = spread(
      told.map(({ from, to }) => x((Math.max(Date.parse(this.plan.slots[from].start), start) + Math.min(Date.parse(this.plan.slots[to - 1].end), end)) / 2)),
      2 * MARK + 3, left + MARK + 2, right - MARK - 2,
    );
    const at = this._at === null ? null : Math.min(this._at, slots.length - 1);
    const values = at === null ? [] : rows.map((row) => [row.name, row.value(slots[at])]);
    const cursor = at === null ? 0 : left + (at + 0.5) * frame.step;
    // Labels between the rows stay free of lines
    const line = (place) => (wide ? `M${r(place)} ${rows[0].top}V${bottom}` : rows.map(({ top, height }) => `M${r(place)} ${top}v${height}`).join(""));
    return html`<div class="picture ${wide ? "wide" : "narrow"}">
      ${rows.map((row) => html`<div class="label" style="top:${wide ? row.top : row.top - (row === rows[0] ? 24 + MARK : 25)}px;height:${wide ? row.height : 24}px;width:${wide ? GUTTER - 14 : right}px">
        <svg width=${wide ? 26 : 20} height=${wide ? 26 : 20} viewBox="0 0 24 24" fill="none" stroke=${row.color} stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[row.key]}</svg>
        <div><span class="name" title=${row.name}>${row.name}</span>${row.more ? html`<span class="more">${row.more}</span>` : nothing}</div>
      </div>`)}
      <svg class="chart" width=${right} height=${bottom + 22} tabindex="0" role="slider" aria-label=${t("Werte je Viertelstunde")}
        aria-valuemin="0" aria-valuemax=${slots.length - 1} aria-valuenow=${at ?? 0}
        aria-valuetext=${at === null ? dayTime.format(new Date(start)) : [dayTime.format(new Date(slots[at].start)), ...values.map((pair) => pair.join(" "))].join(", ")}
        @pointermove=${(e) => this._point(e, frame)} @pointerdown=${(e) => this._point(e, frame)}
        @pointerleave=${(e) => { if (e.pointerType === "mouse") this._at = null; }} @keydown=${(e) => this._key(e, slots.length)}>
        ${rows.map((row) => row.draw.call(this, row, frame))}
        ${this._axis(frame, bottom + 16)}
        ${marks.map((mark) => svg`<path d=${line(mark)} stroke="var(--sf-text)" stroke-width="1.5" stroke-dasharray="1 5" stroke-linecap="round" opacity=".5"/>`)}
        ${at === null ? nothing : svg`<path d=${line(cursor)} stroke="var(--sf-text)" stroke-width="1.5"/>`}
        ${marks.map((mark, i) => svg`<circle cx=${r(mark)} cy=${rows[0].top} r=${MARK} fill="var(--sf-text)" stroke="var(--sf-surface)" stroke-width="2"/>
          <text x=${r(mark)} y=${rows[0].top + 4.5} text-anchor="middle" style="fill:var(--sf-surface);font-weight:700">${i + 1}</text>`)}
      </svg>
      ${at === null ? nothing : html`<div class="values" style="left:${Math.max(cursor + 202 > right ? cursor - 202 : cursor + 12, 0)}px">
        <strong>${dayTime.format(new Date(slots[at].start))} – ${time.format(new Date(slots[at].end))}</strong>
        <dl>${values.map(([name, value]) => html`<dt>${name}</dt><dd>${value}</dd>`)}</dl>
      </div>`}
    </div>`;
  }

  _point(event, { left, step, slots }) {
    const place = event.clientX - event.currentTarget.getBoundingClientRect().left - left;
    this._at = place < 0 ? null : Math.min(Math.floor(place / step), slots.length - 1);
  }

  _key(event, count) {
    const moves = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -4, PageUp: 4, Home: -count, End: count };
    if (event.key === "Escape") this._at = null;
    if (!(event.key in moves)) return;
    event.preventDefault();
    this._at = Math.min(Math.max((this._at ?? -1) + moves[event.key], 0), count - 1);
  }

  /** The outline of a value over the slots, from edge to edge. */
  _line({ slots, left, right, step }, value, top, height, peak) {
    const level = (slot) => r(top + height - height * Math.min(Math.max(value(slot) / peak, 0), 1));
    return `M${left} ${level(slots[0])}${slots.map((slot, i) => `L${r(left + (i + 0.5) * step)} ${level(slot)}`).join("")}L${right} ${level(slots.at(-1))}`;
  }

  _area(frame, value, top, height, peak) {
    return `${this._line(frame, value, top, height, peak)}V${top + height}H${frame.left}Z`;
  }

  _sky({ top, height }, frame) {
    const { slots, left, right, start, end, x } = frame;
    const nights = nightTimes(this.plan).filter(([from, to]) => to > start && from < end);
    const planEnd = Date.parse(this.plan.slots.at(-1).end);
    const planStart = Date.parse(this.plan.slots[0].start);
    const tone = (moment, name) => svg`<stop offset=${Math.min(Math.max((moment - start) / (end - start), 0), 1)} class=${name}/>`;
    const isDark = (moment) => nights.some(([from, to]) => from <= moment && moment < to);
    // A night cut by an edge of the plan has neither dusk nor dawn there
    const stops = nights.flatMap(([from, to]) => [
      ...(from > planStart ? [tone(from - 1.5 * HOUR, "day"), tone(from, "dusk"), tone(from + HOUR, "night")] : []),
      ...(to < planEnd ? [tone(to - HOUR, "night"), tone(to, "dusk"), tone(to + 1.5 * HOUR, "day")] : []),
    ]);
    const days = [start, ...nights.flat(), end].reduce((found, moment, i, edges) => (i % 2 ? [...found, [edges[i - 1], moment]] : found), []);
    const [dawn, sunset] = days.sort((a, b) => b[1] - b[0] - (a[1] - a[0]))[0];
    const noon = x((dawn + sunset) / 2);
    const stars = Array.from({ length: 24 }, (_, i) => ({ moment: start + ((i + 0.5) * (end - start)) / 24, y: top + 14 + ((i * 37) % 64), size: 0.8 + (i % 3) * 0.3 }))
      .filter(({ moment }) => isDark(moment - 0.75 * HOUR) && isDark(moment + 0.75 * HOUR));
    // The hill stays below the sun; a dull day is a small one against the best day of the plan
    const peak = Math.max(...this.plan.slots.map((slot) => slot.pv_w), 500) * 1.7;
    const most = slots.reduce((a, b) => (b.pv_w > a.pv_w ? b : a));
    const pv = (slot) => slot.pv_w;
    return svg`<defs>
        <linearGradient id="sky">${stops.length ? stops : tone(start, isDark(start) ? "night" : "day")}</linearGradient>
        <linearGradient id="hill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f6a821" stop-opacity=".95"/><stop offset="1" stop-color="var(--sf-series-2)" stop-opacity=".75"/></linearGradient>
        <clipPath id="sky-edge"><rect x=${left} y=${top} width=${right - left} height=${height} rx="10"/></clipPath>
      </defs>
      <g clip-path="url(#sky-edge)">
        <rect x=${left} y=${top} width=${right - left} height=${height} fill="url(#sky)"/>
        ${stars.map((star) => svg`<circle cx=${r(x(star.moment))} cy=${star.y} r=${star.size} fill="#fff" opacity=".75"/>`)}
        ${sunset - dawn > 3 * HOUR ? svg`<g stroke="#f59e0b" stroke-width="2" stroke-linecap="round">${[0, 45, 90, 135, 180, 225, 270, 315].map((turn) => svg`<path d="M${r(noon)} ${top + 14}v-4" transform="rotate(${turn} ${r(noon)} ${top + 27})"/>`)}</g><circle cx=${r(noon)} cy=${top + 27} r="8.5" fill="#f59e0b"/>` : nothing}
        <path d=${this._area(frame, pv, top, height, peak)} fill="url(#hill)"/>
        ${most.pv_w > 0 ? svg`<text class="strong" style="stroke:rgb(0 0 0 / .45);stroke-width:3px;fill:#fff" x=${r(this._inside(x(Date.parse(most.start)), 30, frame))} y=${top + height - 8} text-anchor="middle">${formatValue(most.pv_w, "W")}</text>` : nothing}
      </g>`;
  }

  /** A place for a text of about this half width within the edges. */
  _inside(place, half, { left, right }) {
    return Math.min(Math.max(place, left + half), right - half);
  }

  /** The middle of the longest stretch of slots at the highest (sign 1) or lowest (-1) value. */
  _extreme(slots, value, sign, tolerance) {
    const edge = Math.max(...slots.map((slot) => sign * value(slot)));
    const [from, to] = runs(slots, (slot) => (sign * value(slot) >= edge - tolerance ? 1000 : 0)).sort((a, b) => b[1] - b[0] - (a[1] - a[0]))[0];
    return Math.floor((from + to - 1) / 2);
  }

  _prices({ top, height, color }, frame) {
    const { slots, left, step } = frame;
    const low = slots[this._extreme(slots, (slot) => slot.price, -1, 0.0005)];
    const high = slots[this._extreme(slots, (slot) => slot.price, 1, 0.0005)];
    const range = Math.max(high.price - low.price, 0);
    const share = (slot) => (range > 0 ? (slot.price - low.price) / range : 0.5);
    const bar = (slot) => 8 + (height - 26) * share(slot);
    const gap = Math.min(step * 0.12, 0.8);
    return svg`${slots.map((slot, i) => svg`<rect x=${r(left + i * step + gap)} y=${r(top + height - bar(slot))} width=${r(step - 2 * gap)} height=${r(bar(slot))} fill=${color} opacity=${(0.28 + 0.72 * share(slot)).toFixed(2)}/>`)}
      ${(range > 0 ? [low, high] : [low]).map((slot) => svg`<text class="strong" x=${r(this._inside(left + (slots.indexOf(slot) + 0.5) * step, 24, frame))} y=${r(top + height - bar(slot) - 5)} text-anchor="middle">${ct(slot.price)}</text>`)}`;
  }

  _house({ top, height, color }, frame) {
    const load = (slot) => slot.load_w;
    const peak = Math.max(...this.plan.slots.map(load), 1) * 1.05;
    return svg`<path d=${this._area(frame, load, top, height, peak)} fill=${color} opacity=".25"/><path d=${this._line(frame, load, top, height, peak)} fill="none" stroke=${color} stroke-width="2"/>`;
  }

  _battery({ top, height, color }, frame) {
    const { slots, left, right, step } = frame;
    const soc = (slot) => slot.soc_wh / this.plan.battery.capacity_wh;
    const full = 1.05;
    const level = (i) => top + height - (height * Math.min(soc(slots[i]), 1)) / full;
    const high = this._extreme(slots, soc, 1, 0.005);
    const low = this._extreme(slots, soc, -1, 0.005);
    // Level texts that would stand on each other are left out
    const told = [high, low, slots.length - 1].filter((i, n, list) => list.slice(0, n).every((other) => Math.abs(other - i) * step > 48));
    return svg`<rect x=${left} y=${top} width=${right - left} height=${height} rx="8" fill=${color} opacity=".1"/>
      <path d=${this._area(frame, soc, top, height, full)} fill=${color} opacity=".4"/><path d=${this._line(frame, soc, top, height, full)} fill="none" stroke=${color} stroke-width="2.5"/>
      ${told.map((i) => svg`<text class="strong" x=${r(this._inside(left + (i + 0.5) * step, 20, frame))} y=${r(level(i) < top + 22 ? level(i) + 18 : level(i) - 7)} text-anchor="middle">${formatValue(soc(slots[i]) * 100, "%")}</text>`)}`;
  }

  _consumer({ top, height, color, name }, frame) {
    const { left, right, step } = frame;
    const first = this._first;
    const blocks = consumerRuns(this.plan.slots, name)
      .map((run) => ({ ...run, a: left + Math.max(run.from - first, 0) * step, b: left + Math.min(run.to - first, frame.slots.length) * step }))
      .filter((run) => run.b > run.a);
    const text = (run) => `${formatValue(run.wh, "Wh")}${run.solar ? `, ${t("nur Sonne")}` : ""}`;
    // A text needs room up to the next block, else before its own one, else it is left out
    const labels = blocks.flatMap((run, i) => {
      const needs = text(run).length * 6.8 + 14;
      if ((blocks[i + 1]?.a ?? right) - run.b >= needs) return [{ x: run.b + 8, anchor: "start", text: text(run) }];
      const before = i ? blocks[i - 1].b + (blocks[i].a - blocks[i - 1].b) / 2 : left;
      return run.a - before >= needs ? [{ x: run.a - 8, anchor: "end", text: text(run) }] : [];
    });
    return svg`<rect x=${left} y=${top} width=${right - left} height=${height} rx="8" fill="var(--sf-subtle)"/>
      ${blocks.map((run) => svg`<rect x=${r(run.a)} y=${top + 4} width=${r(Math.max(run.b - run.a, 2))} height=${height - 8} rx=${Math.min(6, (run.b - run.a) / 2)} fill=${color}/>`)}
      ${blocks.length ? nothing : svg`<text class="axis" x=${left + 12} y=${top + height / 2 + 4}>${t("nichts geplant")}</text>`}
      ${labels.map((label) => svg`<text class="strong" style="stroke:var(--sf-subtle)" x=${r(label.x)} y=${top + height / 2 + 4} text-anchor=${label.anchor}>${label.text}</text>`)}`;
  }

  _grid({ top, height, color }, frame) {
    const { slots, left, right, step } = frame;
    const most = Math.max(...this.plan.slots.map((slot) => slot.import_w), 500);
    const free = runs(slots, (slot) => (slot.import_w < 50 ? 1000 : 0)).sort((a, b) => b[1] - b[0] - (a[1] - a[0]))[0];
    const note = t("nichts aus dem Netz");
    return svg`<rect x=${left} y=${top} width=${right - left} height=${height} rx="8" fill=${color} opacity=".08"/>
      ${slots.map((slot, i) => (slot.import_w < 20 ? nothing : svg`<rect x=${r(left + i * step)} y=${r(top + height - (height - 4) * (slot.import_w / most) ** 0.6)} width=${r(step + 0.4)} height=${r((height - 4) * (slot.import_w / most) ** 0.6)} fill=${color}/>`))}
      ${free && (free[1] - free[0]) * step > note.length * 6.8 + 16 ? svg`<text class="axis" x=${r(left + ((free[0] + free[1]) / 2) * step)} y=${top + height / 2 + 4} text-anchor="middle">${note}</text>` : nothing}`;
  }

  _axis({ slots, left, right, step }, y) {
    return slots.map((slot, i) => {
      const start = new Date(slot.start);
      const place = left + i * step;
      if (start.getMinutes() || start.getHours() % 3 || place < left + 10 || place > right - 14) return nothing;
      return svg`<text class="axis" x=${r(place)} y=${y} text-anchor="middle">${start.getHours() ? start.getHours() : weekday.format(start)}</text>`;
    });
  }
}

customElements.define("sf-day-picture", SunflowDayPicture);
