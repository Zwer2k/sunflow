import { html, nothing } from "../../vendor/lit-all.min.js";
import { inBasement, openingBottom, openingSize } from "../lib/site/openings.js";
import { WELL_COLORS, groundBefore, wellSettings, wellsOn } from "../lib/site/wells.js";
import { metres } from "../lib/site/lengths.js";
import { t } from "../lib/i18n.js";

const SHAPES = { rectangle: t("Eckig"), round: t("Halbrund"), slanted: t("Schräge Ecken") };
const COVERS = { grating: t("Gitterrost"), glass: t("Glas"), lid: t("Deckel"), open: t("Offen") };
const STAIRS = { none: t("Ohne"), left: t("Nach links"), right: t("Nach rechts"), out: t("Vom Haus weg") };
const WALLS = { concrete: t("Beton"), stone: t("Naturstein"), planted: t("Bepflanzt") };
const FLOORS = { concrete: t("Beton"), paving: t("Pflaster"), stone: t("Steinplatten"), gravel: t("Kies"), lawn: t("Rasen"), bed: t("Beet"), wood: t("Holzdeck") };
const COLORS = { plain: null, white: "#f4f2ec" };
const round = (value) => Math.round(value * 1000) / 1000;

/** Ready ones to start from, their settings by the opening. */
const COURTYARD = { depth: 3, splay: 1.5, splay_sides: 1, walls: "planted", floor: "paving", railing: 0, cover: "open", stairs: null, shape: "rectangle" };
const READY = [
  { label: t("Lichtschacht"), well: () => ({}) },
  { label: t("Außentreppe"), well: () => ({ stairs: { to: "right" }, cover: "open" }) },
  { label: t("Lichthof"), well: (opening) => ({ ...COURTYARD, width: round(openingSize(opening).width + 3) }) },
];

const chips = (label, options, value, pick) => html`<div class="chips glazing"><span>${label}</span>${Object.entries(options).map(([key, name]) => html`<button class="cut" aria-pressed=${key === value} @click=${() => pick(key)}>${name}</button>`)}</div>`;

/**
 * What lies before a window or door below the ground: a light well, a sunken courtyard or outside stairs, all of it adjustable.
 * ground: the ground's height before its facade (groundAt in lib/site/build.js). number(label, value, change, {min, max}) draws a field for a length.
 */
export function wellCard({ owner, opening, index, ground, change, number }) {
  if (!inBasement(opening) && !opening.well) return nothing;
  const under = groundBefore(opening, ground) - openingBottom(owner, opening);
  const well = wellsOn(owner, opening.facade ?? "front", ground).find(({ openings }) => openings.includes(index));
  const now = wellSettings(opening);
  const own = opening.well ?? {};
  const set = (values) => change({ ...own, ...values });
  const climb = (values) => set({ stairs: { to: "right", ...own.stairs, ...values } });
  const count = (event) => {
    const steps = Math.round(Number.parseFloat(event.target.value));
    climb({ steps: Number.isNaN(steps) ? null : Math.min(Math.max(steps, 1), 60) });
  };
  if (!well && !opening.well) {
    return html`<h4>${t("Davor")}</h4><p>${under > 0 ? t("Für einen Lichtschacht ist hier kein Platz.") : t("Liegt frei: Das Gelände davor ist hier nicht höher als die Unterkante.")}</p>`;
  }
  const shared = well && well.openings[0] !== index;
  if (shared && !opening.well) {
    return html`<h4>${t("Davor")}</h4><p>${t("Liegt mit im Schacht oder Hof der Öffnung daneben. Dort stehen die Maße.")}</p>
      <button class="secondary wide" @click=${() => change({})}>${t("Eigener Schacht")}</button>`;
  }
  return html`<h4>${now.stairs ? t("Außentreppe") : t("Lichtschacht oder Lichthof")}</h4>
    <p>${under > 0 ? t("Die Unterkante liegt {depth} m unter dem Gelände.", { depth: metres(round(under)) }) : t("Die Unterkante liegt über dem Gelände.")}${well ? "" : ` ${t("Davor ist hier nichts nötig oder kein Platz.")}`}</p>
    <div class="chips glazing"><span>${t("Vorlage")}</span>${READY.map(({ label, well: make }) => html`<button class="cut" @click=${() => change(make(opening))}>${label}</button>`)}</div>
    <div class="pair">
      ${number(t("Breit"), now.width, (width) => set({ width: round(width) }), { min: 0.2, max: 40 })}
      ${number(t("Vom Haus weg"), now.depth, (depth) => set({ depth: round(depth) }), { min: 0.15, max: 20 })}
      ${number(t("Seitlich versetzt"), now.offset, (offset) => set({ offset: round(offset) }), { min: -20, max: 20 })}
      ${number(t("Boden unter der Unterkante"), now.below, (below) => set({ below: round(below) }), { min: 0, max: 5 })}
      ${number(t("Rand über dem Gelände"), now.rim, (rim) => set({ rim: round(rim) }), { min: 0, max: 2 })}
      ${number(t("Geländer hoch"), now.railing, (railing) => set({ railing: round(railing) }), { min: 0, max: 2 })}
    </div>
    ${chips(t("Treppe"), STAIRS, now.stairs?.to ?? "none", (to) => (to === "none" ? set({ stairs: null }) : climb({ to })))}
    ${now.stairs
      ? html`<div class="pair">
          ${number(t("Treppe breit"), Math.min(now.stairs.width ?? Infinity, now.stairs.to === "out" ? now.width : now.depth), (width) => climb({ width: round(width) }), { min: 0.4, max: 10 })}
          ${number(t("Auftritt"), now.stairs.tread, (tread) => climb({ tread: round(tread) }), { min: 0.1, max: 2 })}
          <label class="field"><span>${t("Stufen")}</span><input type="number" min="1" max="60" placeholder=${well ? well.steps.length + 1 : nothing} .value=${String(now.stairs.steps ?? "")} @change=${count} /></label></div>
        ${well ? html`<p>${t("{count} Steigungen zu {rise} cm.", { count: well.steps.length + 1, rise: metres(well.rise * 100, 1) })}</p>` : nothing}`
      : html`${chips(t("Form"), SHAPES, now.shape, (shape) => set({ shape }))}
        <div class="pair">
          ${number(t("Oben weiter vorn"), now.splay, (splay) => set({ splay: round(splay) }), { min: 0, max: 10 })}
          ${number(t("Oben weiter je Seite"), now.splay_sides, (aside) => set({ splay_sides: round(aside) }), { min: 0, max: 10 })}</div>
        <p>${t("Oben weiter: Die Wände lehnen nach außen, so kommt mehr Licht herein. Bepflanzt wird daraus eine Böschung.")}</p>
        ${chips(t("Abdeckung"), COVERS, now.cover, (cover) => set({ cover }))}`}
    ${chips(t("Wände"), WALLS, now.walls, (walls) => set({ walls }))}
    ${now.walls === "planted" ? nothing : html`<div class="pair">
        ${chips(t("Farbe der Wände"), { plain: t("Ohne Anstrich"), white: t("Weiß") }, Object.keys(COLORS).find((key) => COLORS[key] === now.color), (key) => set({ color: COLORS[key] }))}
        <label class="field"><span>${t("Eigene Farbe")}</span><input type="color" .value=${now.color ?? WELL_COLORS[now.walls]} @change=${(event) => set({ color: event.target.value })} /></label></div>
      <p>${t("Helle Wände werfen mehr Licht ins Fenster.")}</p>`}
    ${chips(t("Boden"), FLOORS, now.floor, (floor) => set({ floor }))}
    ${opening.well ? html`<button class="secondary wide" @click=${() => change(null)}>${t("Alles automatisch")}</button>` : nothing}`;
}
