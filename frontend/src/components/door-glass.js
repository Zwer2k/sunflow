import { html, nothing } from "../../vendor/lit-all.min.js";
import { STILE } from "../lib/site/openings.js";
import { t } from "../lib/i18n.js";

// The smallest pane that can be set (metres), and how much of itself a door with glass all over keeps
const LEAST = 0.05;
const RIM = 0.12;
const round = (value) => Math.round(value * 1000) / 1000;

/** Glass to start from in a door so wide and high. */
const CUTS = {
  strip: [t("Streifen"), (width, height) => ({ width: Math.min(0.25, width - 2 * RIM), height: height - 0.5, bottom: 0.25, offset: 0 })],
  upper: [t("Obere Hälfte"), (width, height) => ({ width: width - 2 * RIM, height: height / 2 - RIM, bottom: height / 2, offset: 0 })],
  whole: [t("Ganz"), (width, height) => ({ width: width - 2 * RIM, height: height - 2 * RIM, bottom: RIM, offset: 0 })],
};
const sized = (cut, width, height) => {
  const glass = CUTS[cut][1](width, height);
  return { ...Object.fromEntries(Object.entries(glass).map(([key, value]) => [key, round(value)])), width: Math.max(round(glass.width), LEAST), height: Math.max(round(glass.height), LEAST) };
};
const same = (a, b) => ["width", "height", "bottom", "offset"].every((key) => Math.abs((a[key] ?? 0) - (b[key] ?? 0)) < 0.002);

/**
 * How much of a door is glass: ready cuts, and its size and place to the centimetre. inside: a glass door between rooms, all glass
 * without a cut; else a door to the outside, closed without one. number(label, value, change, {min, max}) draws a field for a length.
 */
export function doorGlassCard({ glass = null, width, height, inside, change, number }) {
  const chips = Object.entries(CUTS).map(([cut, [label]]) => {
    const own = inside && cut === "whole" ? null : sized(cut, width, height);
    return { label, own, pressed: own && glass ? same(own, glass) : own === glass };
  });
  if (!inside) chips.unshift({ label: t("Ohne"), own: null, pressed: !glass });
  const pane = glass ?? (inside ? { width: width - 2 * STILE, height: height - 2 * STILE, bottom: STILE, offset: 0 } : null);
  const [across, up] = [width - 2 * STILE, height - STILE];
  // What is set stays, the others give way so the glass stays in the door
  const set = (values) => {
    const next = { bottom: STILE, offset: 0, ...pane, ...values };
    if ("width" in values) next.offset = Math.sign(next.offset) * Math.min(Math.abs(next.offset), (across - next.width) / 2);
    if ("offset" in values) next.width = Math.min(next.width, across - 2 * Math.abs(next.offset));
    if ("height" in values) next.bottom = Math.min(next.bottom, up - next.height);
    if ("bottom" in values) next.height = Math.min(next.height, up - next.bottom);
    change(Object.fromEntries(Object.entries(next).map(([key, value]) => [key, round(value)])));
  };
  const aside = (across - LEAST) / 2;
  return html`<div class="chips glazing"><span>${t("Glas:")}</span>${chips.map(({ label, own, pressed }) => html`<button class="cut" aria-pressed=${pressed} @click=${() => change(own)}>${label}</button>`)}</div>
    ${pane
      ? html`<div class="pair">
          ${number(t("Glas breit"), pane.width, (value) => set({ width: value }), { min: LEAST, max: across })}
          ${number(t("Glas hoch"), pane.height, (value) => set({ height: value }), { min: LEAST, max: up - STILE })}
          ${number(t("Glas ab unten"), pane.bottom ?? STILE, (value) => set({ bottom: value }), { min: STILE, max: up - LEAST })}
          ${number(t("Glas seitlich"), pane.offset ?? 0, (value) => set({ offset: value }), { min: -aside, max: aside })}</div>
        <p>${inside ? t("Seitlich: von der Türmitte zum Griff hin positiv, zum Anschlag hin negativ.") : t("Seitlich: von der Türmitte aus, von außen gesehen nach rechts positiv, nach links negativ.")}</p>`
      : nothing}`;
}
