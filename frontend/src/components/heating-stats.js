import { LitElement, html, svg, css, nothing } from "../../vendor/lit-all.min.js";
import { uiSheet } from "../lib/ui.js";
import { api } from "../lib/api.js";
import { formatValue } from "../lib/format.js";
import { decimal, locale, t } from "../lib/i18n.js";
import { toggleSheet } from "../lib/display-toggles.js";

// Heat per activity (the defrost takes heat back: shown in the tiles, not as a bar)
const HEAT = () => [
  ["heating", t("Raumheizung"), "var(--hp-hot, var(--sf-series-1))"],
  ["hot_water", t("Warmwasser"), "var(--hp-dhw, var(--sf-series-6))"],
];
// Origin of the electricity
const ORIGINS = () => [
  ["pv_wh", t("Sonne"), "var(--sf-series-4)"],
  ["battery_wh", t("Hausspeicher"), "var(--sf-series-3)"],
  ["grid_wh", t("Netz"), "var(--sf-series-1)"],
];
// More days than this are too thin as bars: months instead
const MAX_DAYS = 100;
const whole = new Intl.NumberFormat(locale(), { maximumFractionDigits: 0 });
const kwh = (wh) => (wh == null ? "–" : Math.abs(wh) >= 100_000 ? `${whole.format(wh / 1000)} kWh` : formatValue(wh, "Wh"));
const pct = (share) => (share == null ? "–" : `${decimal(Math.round(share * 100))} %`);
const euro = (value) => (value == null ? "–" : new Intl.NumberFormat(locale(), { style: "currency", currency: "EUR" }).format(value));
const cop = (value) => (value == null ? "–" : decimal(value.toFixed(1)));
const dayLabel = new Intl.DateTimeFormat(locale(), { day: "numeric", month: "numeric" });
const monthLabel = new Intl.DateTimeFormat(locale(), { month: "short", year: "2-digit" });

function niceStep(raw) {
  const power = 10 ** Math.floor(Math.log10(raw || 1));
  return [1, 2, 2.5, 5, 10].map((f) => f * power).find((s) => s >= raw) ?? 10 * power;
}

/** Statistics "Heizen" (design/heat_pump.md 16): per heat pump heat and electricity per day or month, the
 * coefficient of performance, where the electricity came from and what it cost. period: the one of the page. */
class SunflowHeatingStats extends LitElement {
  static properties = {
    period: { type: String },
    _pumps: { state: true },
    _data: { state: true },
    _metric: { state: true },
    _step: { state: true },
  };

  constructor() {
    super();
    this.period = "365d";
    this._pumps = null;
    this._data = {};
    this._metric = "heat";
    this._step = "month";
  }

  connectedCallback() {
    super.connectedCallback();
    this._load();
  }

  updated(changed) {
    if (changed.has("period") && changed.get("period") !== undefined) this._load();
  }

  async _load() {
    try {
      const status = await api.heatPumpStatus();
      this._pumps = (status.devices ?? []).map((d) => ({ id: d.id, name: d.name }));
    } catch {
      this._pumps = [];
    }
    const data = {};
    for (const pump of this._pumps) {
      try {
        data[pump.id] = await api.heatingStats(pump.id, this.period);
      } catch (err) {
        data[pump.id] = { error: err.message };
      }
    }
    this._data = data;
  }

  render() {
    if (!this._pumps?.length) return nothing;
    return html`${this._pumps.map((pump) => this._renderPump(pump, this._data[pump.id]))}`;
  }

  _renderPump(pump, data) {
    const head = html`<div class="section-head"><h2>${this._pumps.length > 1 ? t("Heizen: {name}", { name: pump.name }) : t("Heizen")}</h2></div>`;
    if (!data) return html`<section>${head}<p class="muted">${t("Lade …")}</p></section>`;
    if (data.error) return html`<section>${head}<div class="alert error">${t("Statistik nicht verfügbar: {error}", { error: data.error })}</div></section>`;
    const s = data.total;
    if (!data.days.length) {
      return html`<section>${head}<p class="muted">${t("Keine Aufzeichnung der Wärmepumpe in diesem Zeitraum.")}</p></section>`;
    }
    const tile = (label, value, hint = null, highlight = false) => html`<div class="tile ${highlight ? "now" : ""}">
      <div class="small muted">${label}</div><div class="value">${value}</div>
      ${hint ? html`<div class="small muted">${hint}</div>` : nothing}</div>`;
    const heat = s.heat_by_activity ?? {};
    const electric = data.electric ?? {};
    const known = s.electric_wh != null;
    return html`<section>
      ${head}
      <p class="small muted help">${t("Wärme aus der Wärmemessung der Wärmepumpe, Strom aus der Leistung, die Sunflow für sie aufzeichnet. Die Arbeitszahl ist Wärme ÷ Strom über alles, Abtauen und Starts eingeschlossen. Herkunft und Kosten wie bei den Ladevorgängen: Die Wärmepumpe bekommt ihren Anteil am PV-Überschuss nach ihrer Leistung.")}</p>
      ${this._renderSource(electric, s)}
      <div class="tiles">
        ${tile(t("Wärme"), kwh(s.heat_wh), [
          heat.heating != null ? t("Heizung {energy}", { energy: kwh(heat.heating) }) : null,
          heat.hot_water != null ? t("Warmwasser {energy}", { energy: kwh(heat.hot_water) }) : null,
          heat.defrost != null ? t("Abtauen {energy}", { energy: kwh(heat.defrost) }) : null,
        ].filter(Boolean).join(" · "), true)}
        ${known ? tile(t("Strom"), kwh(s.electric_wh), s.electric_share < 0.99 ? t("für {share} der Zeit aufgezeichnet", { share: pct(s.electric_share) }) : null, true) : nothing}
        ${known ? tile(t("Arbeitszahl"), cop(s.cop), [
          s.cop_by_activity?.heating != null ? t("Heizung {value}", { value: cop(s.cop_by_activity.heating) }) : null,
          s.cop_by_activity?.hot_water != null ? t("Warmwasser {value}", { value: cop(s.cop_by_activity.hot_water) }) : null,
        ].filter(Boolean).join(" · "), true) : nothing}
        ${known ? tile(t("Sonnenanteil"), pct(s.solar_share)) : nothing}
        ${known ? tile(t("Kosten"), euro(s.cost_eur), t("Netz und entgangene Einspeisung")) : nothing}
        ${known ? tile(t("Gespart"), euro(s.saved_eur), t("gegenüber allem aus dem Netz")) : nothing}
        ${tile(t("Kompressorstarts"), whole.format(s.starts), t("{hours} h gelaufen", { hours: whole.format(s.compressor_h) }))}
        ${tile(t("Schreibvorgänge"), whole.format(s.writes), t("an die Wärmepumpe, bei „Lernen + Regeln“"))}
      </div>
      ${this._renderChart(data)}
      ${this._renderMonths(data.months, known)}
    </section>`;
  }

  /** Where the electricity comes from, and since when it is recorded. */
  _renderSource(electric, s) {
    const since = electric.since ? new Date(electric.since).toLocaleDateString(locale()) : null;
    if (!electric.source) {
      return html`<p class="small warn-text">${t("Ohne Stromzähler der Wärmepumpe: nur Wärme, Starts und Schreibvorgänge. Eine Leistung wählst du in der Einrichtung der Wärmepumpe unter „Erweitert“ bei „Stromaufnahme“.")}</p>`;
    }
    const what = electric.source === "entity"
      ? t("Strom aus {entity}.", { entity: electric.entity_id })
      : t("Strom geschätzt aus dem Strom des Inverters (wie die Arbeitszahl der Integration): ohne Lüfter, Pumpe und Regelung, also etwas zu niedrig. Eine eigene Messung wählst du in der Einrichtung der Wärmepumpe unter „Erweitert“ bei „Stromaufnahme“.");
    return html`<p class="small muted">${what} ${since
      ? t("Aufgezeichnet seit {date}.", { date: since })
      : t("Noch nicht aufgezeichnet.")}${s.electric_share != null && s.electric_share < 0.99 && since
      ? ` ${t("Arbeitszahl, Herkunft und Kosten nur für diese Zeit.")}`
      : ""}</p>`;
  }

  _renderChart(data) {
    const daily = data.days.length <= MAX_DAYS;
    const step = this._step === "day" && daily ? "day" : "month";
    const rows = [...(step === "day" ? data.days : data.months)].reverse();
    const label = (row) => (step === "day"
      ? dayLabel.format(new Date(`${row.day}T12:00:00`))
      : monthLabel.format(new Date(`${row.month}-15T12:00:00`)));
    let stacks;
    let format;
    if (this._metric === "heat") {
      stacks = HEAT().map(([key, name, color]) => ({ name, color, values: rows.map((r) => Math.max(r.heat_by_activity?.[key] ?? 0, 0)) }));
      format = { axis: (v) => `${decimal(Math.round(v / 100) / 10)} kWh`, value: kwh };
    } else if (this._metric === "electric") {
      stacks = ORIGINS().map(([key, name, color]) => ({ name, color, values: rows.map((r) => (r.electric_wh == null ? null : r[key])) }));
      format = { axis: (v) => `${decimal(Math.round(v / 100) / 10)} kWh`, value: kwh };
    } else {
      stacks = [{ name: t("Arbeitszahl"), color: "var(--sf-series-2)", values: rows.map((r) => r.cop) }];
      format = { axis: (v) => decimal(v), value: cop };
    }
    const seg = (current, options, set) => html`<div class="range" role="group">
      ${options.map(([v, text]) => html`<button class=${current === v ? "active" : ""} aria-pressed=${current === v} @click=${() => set(v)}>${text}</button>`)}
    </div>`;
    return html`
      <div class="section-head">
        <h3>${step === "day" ? t("Je Tag") : t("Je Monat")}</h3>
        <div class="chart-controls">
          ${seg(this._metric, [["heat", t("Wärme")], ["electric", t("Strom")], ["cop", t("Arbeitszahl")]], (v) => (this._metric = v))}
          ${seg(step, [...(daily ? [["day", t("Tag")]] : []), ["month", t("Monat")]], (v) => (this._step = v))}
        </div>
      </div>
      ${this._bars(rows.map(label), stacks, format)}
      ${stacks.length > 1
        ? html`<div class="legend small">${stacks.map((s) => html`<span class="legend-item"><span class="swatch" style="background:${s.color}"></span>${s.name}</span>`)}</div>`
        : nothing}`;
  }

  _bars(labels, stacks, { axis, value }) {
    const W = Math.min(Math.max((this.getBoundingClientRect().width || 720) - 2, 300), 1200);
    const H = 200;
    const pad = { left: 62, right: 8, top: 12, bottom: 26 };
    const sums = labels.map((_, i) => stacks.reduce((sum, s) => sum + (s.values[i] ?? 0), 0));
    const tickStep = niceStep(Math.max(...sums, 1e-9) / 4);
    const top = Math.max(Math.ceil(Math.max(...sums, 1e-9) / tickStep) * tickStep, tickStep);
    const ticks = Array.from({ length: Math.round(top / tickStep) + 1 }, (_, i) => i * tickStep);
    const width = (W - pad.left - pad.right) / Math.max(labels.length, 1);
    const y = (v) => H - pad.bottom - (v / top) * (H - pad.top - pad.bottom);
    const every = Math.max(1, Math.ceil(labels.length / Math.floor((W - pad.left) / 48)));
    return html`<svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label=${stacks.map((s) => s.name).join(", ")}>
      ${ticks.map((v) => svg`<line x1=${pad.left} x2=${W - pad.right} y1=${y(v)} y2=${y(v)} class="grid"></line>
        <text x=${pad.left - 6} y=${y(v) + 4} class="axis" text-anchor="end">${axis(v)}</text>`)}
      ${labels.map((text, i) => {
        const x = pad.left + i * width + width * 0.15;
        let base = 0;
        return svg`<g>
          ${stacks.map((s) => {
            const v = s.values[i];
            if (v == null || v <= 0) return nothing;
            const y0 = y(base);
            base += v;
            return svg`<rect x=${x} y=${y(base)} width=${width * 0.7} height=${Math.max(y0 - y(base), 0.5)} rx="2" style="fill: ${s.color}"></rect>`;
          })}
          <rect x=${pad.left + i * width} y=${pad.top} width=${width} height=${H - pad.top - pad.bottom} class="hit">
            <title>${text}: ${stacks.filter((s) => s.values[i]).map((s) => `${stacks.length > 1 ? `${s.name} ` : ""}${value(s.values[i])}`).join(" · ") || "–"}</title>
          </rect>
          ${i % every === 0 ? svg`<text x=${pad.left + (i + 0.5) * width} y=${H - 8} class="axis" text-anchor="middle">${text}</text>` : nothing}
        </g>`;
      })}
    </svg>`;
  }

  _renderMonths(months, known) {
    if (!months.length) return nothing;
    return html`
      <h3>${t("Monate")}</h3>
      <div class="table-wrap"><table>
        <thead><tr>
          <th>${t("Monat")}</th><th>${t("Außen")}</th><th>${t("Wärme")}</th>
          ${known ? html`<th>${t("Strom")}</th><th>${t("Arbeitszahl")}</th><th>${t("Sonne")}</th><th>${t("Kosten")}</th>` : nothing}
          <th>${t("Starts")}</th>
        </tr></thead>
        <tbody>${months.map((m) => html`<tr>
          <td>${monthLabel.format(new Date(`${m.month}-15T12:00:00`))}</td>
          <td>${m.outside_c == null ? "–" : `${decimal(m.outside_c.toFixed(1))} °C`}</td>
          <td>${kwh(m.heat_wh)}</td>
          ${known ? html`<td>${kwh(m.electric_wh)}</td><td>${cop(m.cop)}</td><td>${pct(m.solar_share)}</td><td>${euro(m.cost_eur)}</td>` : nothing}
          <td>${whole.format(m.starts)}</td>
        </tr>`)}</tbody>
      </table></div>`;
  }

  static styles = [uiSheet, toggleSheet, css`
    :host { display: block; }
    section { display: flex; flex-direction: column; gap: 10px; }
    h2 { margin: 0; font-size: 17px; }
    h3 { margin: 6px 0 0; font-size: 14px; font-weight: 600; }
    .section-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
    .chart-controls { display: flex; flex-wrap: wrap; gap: 8px; }
    .range { display: flex; flex-wrap: wrap; gap: 2px; background: var(--sf-subtle); padding: 3px; border-radius: 10px; }
    .range button { min-height: 30px; padding: 0 10px; border: 0; border-radius: 8px; background: transparent; color: var(--sf-muted); cursor: pointer; font-size: 12px; }
    .range button.active { background: var(--sf-surface); color: var(--sf-text); font-weight: 600; box-shadow: 0 1px 2px rgb(0 0 0 / 0.1); }
    @media (pointer: coarse) { .range button { min-height: 40px; } }
    .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; }
    .tile { background: var(--sf-subtle); border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 2px; }
    .tile.now { background: var(--sf-primary-bg); }
    .tile .value { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
    svg.chart { width: 100%; height: auto; display: block; }
    .grid { stroke: var(--sf-border); stroke-width: 1; }
    .axis { fill: var(--sf-muted); font-size: 11px; }
    .hit { fill: transparent; }
    .legend { display: flex; flex-wrap: wrap; gap: 12px; }
    .legend-item { display: inline-flex; align-items: center; gap: 4px; }
    .swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
    .table-wrap { overflow-x: auto; }
    table { border-collapse: collapse; width: 100%; font-size: 13px; }
    th, td { text-align: right; padding: 4px 8px; border-bottom: 1px solid var(--sf-border); white-space: nowrap; }
    th:first-child, td:first-child { text-align: left; }
  `];
}

customElements.define("sf-heating-stats", SunflowHeatingStats);
