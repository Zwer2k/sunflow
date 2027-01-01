/** Stairs in the floor plan: how they are drawn, what they are called, and the card with their settings. */
import { html, svg, nothing } from "../../vendor/lit-all.min.js";
import { icon } from "../lib/site/icons.js";
import { metres } from "../lib/site/lengths.js";
import { atticOf, hasFloor } from "../lib/site/openings.js";
import { along, distance, heading, inside, middle } from "../lib/site/rooms.js";
import { LEAST_STAIRS, flightOf, formedStairs, mirrored, risersOf, sizedStairs, stairGeometry, stairTrouble, swapped, treadedStairs, turned } from "../lib/site/stairs.js";
import { t } from "../lib/i18n.js";

const FORMS = { straight: t("Gerade"), quarter: t("L-Form"), half: t("U-Form"), spiral: t("Rund") };
const BENDS = { winders: t("Schräge Stufen"), landing: t("Podest") };
// Width and depth the pictures of the forms are drawn with, for stairs leading to the back
const PICTURED = { straight: [1.1, 3], quarter: [2.5, 2.5], half: [2.2, 2.7], spiral: [2.4, 2.4] };
// What the model takes: flights, the rectangle's sides and the depth of steps (metres), the number of risers
const FLIGHTS = [0.5, 4];
const LONGEST = 20;
const TREADS = [0.1, 0.6];
const RISERS = [2, 60];

export const floorName = (floor, object) => (floor === atticOf(object) ? t("Dachgeschoss") : floor > 0 ? t("{number}. Obergeschoss", { number: floor }) : floor ? t("Untergeschoss") : t("Erdgeschoss"));
/** Centimetres as building plans have them: with a half where there is one. */
export const centimetres = (value) => metres(value * 100, Math.abs(value * 100 - Math.round(value * 100)) < 0.05 ? 0 : 1);
const ringPath = (ring) => `M${ring.map(([x, z]) => `${x.toFixed(3)} ${z.toFixed(3)}`).join("L")}Z`;

/** What stairs are called on the floor they start from. */
export function stairsTitle(object, floor) {
  if (floor < 0) return t("Treppe ins Erdgeschoss");
  if (floor + 1 === atticOf(object)) return t("Treppe ins Dachgeschoss");
  if (hasFloor(object, floor + 1)) return t("Treppe ins {number}. Obergeschoss", { number: floor + 1 });
  return object.roof?.shape === "flat" ? t("Treppe") : t("Treppe ins Dachgeschoss");
}

/** And on the floor they lead to. */
export const stairsBelowTitle = (floor) => (floor === 0 ? t("Treppe aus dem Untergeschoss") : floor === 1 ? t("Treppe aus dem Erdgeschoss") : t("Treppe aus dem {number}. Obergeschoss", { number: floor - 1 }));

/** Their steps as on a building plan: 16 Stg. 17,5/28. */
export const stepsText = ({ risers, rise, tread }) => t("{risers} Stg. {rise}/{tread}", { risers, rise: centimetres(rise), tread: centimetres(tread) });

/** A word just outside an edge of stairs, on the side they do not lie on. */
function word([a, b], outline, text, pixel) {
  const way = heading(a, b);
  const at = middle(a, b);
  const aside = [-way[1], way[0]];
  const out = inside(outline, along(at, aside, 0.02)) ? [way[1], -way[0]] : aside;
  const [wide, high] = [(text.length * 6.2 + 10) * pixel, 16 * pixel];
  // Too small to be read it would only cover what is there
  if (distance(a, b) < 16 * pixel) return nothing;
  const [x, z] = along(at, out, (Math.abs(out[0]) * wide + Math.abs(out[1]) * high) / 2 + 4 * pixel);
  return svg`<g class="word"><rect x=${x - wide / 2} y=${z - high / 2} width=${wide} height=${high} rx=${4 * pixel}></rect><text x=${x} y=${z + 3.7 * pixel} font-size=${11 * pixel}>${text}</text></g>`;
}

/** The line people walk, with a ring where it begins and a tip where it ends. */
function walkingLine(walk, pixel) {
  const tip = walk.at(-1);
  const way = heading(walk.at(-2), tip);
  const side = (turn) => along(along(tip, way, -9 * pixel), [-way[1], way[0]], turn * 4.5 * pixel);
  return svg`<path class="walk" d="M${walk.map((p) => p.map((v) => v.toFixed(3)).join(" ")).join("L")}M${side(1).join(" ")}L${tip.join(" ")}L${side(-1).join(" ")}"></path>
    <circle class="walk" cx=${walk[0][0]} cy=${walk[0][1]} r=${3 * pixel}></circle>`;
}

/** Where one goes up or comes down, in a word beside the stairs. */
export const stairsWord = (geometry, pixel, down = false) => word(down ? geometry.end : geometry.start, geometry.outline, down ? t("runter") : t("rauf"), pixel);

/** Stairs on the floor they start from. */
export function drawStairs(geometry, pixel, { chosen = false, ghost = false } = {}) {
  return svg`<g class="stairs ${ghost ? "drawn" : ""}">
    ${geometry.steps.map(({ ring }) => svg`<path class="step" d=${ringPath(ring)}></path>`)}
    ${walkingLine(geometry.walk, pixel)}
    ${chosen || ghost ? svg`<path class="halo" d=${ringPath(geometry.outline)}></path>` : nothing}</g>`;
}

/** Stairs from below: what of them shows through the opening they need. */
export function drawOpeningFor(geometry, boxes, pixel, { chosen = false, id } = {}) {
  const open = boxes.map(([x0, z0, x1, z1]) => svg`<rect x=${x0} y=${z0} width=${x1 - x0} height=${z1 - z0}></rect>`);
  return svg`<g class="stairs from-below">
    <clipPath id=${id}>${open}</clipPath><g class="hole ${chosen ? "chosen" : ""}">${open}</g>
    <g clip-path="url(#${id})">${geometry.steps.map(({ ring }) => svg`<path class="step" d=${ringPath(ring)}></path>`)}${walkingLine(geometry.walk, pixel)}</g></g>`;
}

/** A form as a small picture, lying as the stairs do. */
function formPicture(stairs, form) {
  const size = PICTURED[form];
  const across = stairs.up === "left" || stairs.up === "right" ? [...size].reverse() : size;
  const corners = [across.map((value) => -value / 2), across.map((value) => value / 2)];
  const { steps, walk } = stairGeometry({ ...stairs, form, corners, flight: 1, risers: form === "straight" ? 9 : 11 }, 2.8);
  return html`<svg viewBox="-1.7 -1.7 3.4 3.4" width="40" height="40" aria-hidden="true">${steps.map(({ ring }) => svg`<path d=${ringPath(ring)} fill="none" stroke="currentColor" stroke-width="0.07" stroke-linejoin="round"></path>`)}
    <path d="M${walk.map((p) => p.map((v) => v.toFixed(2)).join(" ")).join("L")}" fill="none" stroke="var(--sf-primary)" stroke-width="0.12"></path></svg>`;
}

/** What about the stairs does not add up, in words; null for nothing. */
function troubleText(object, floor, stairs) {
  const trouble = stairTrouble(object, floor, stairs);
  const size = trouble?.size && centimetres(trouble.size);
  return {
    outside: () => t("Die Treppe ragt aus dem Haus."),
    above: () => t("Darüber ist hier keine Etage."),
    before: () => (stairTrouble(object, floor, swapped(stairs))?.type === "before" ? t("Vor der untersten Stufe ist kein Platz.")
      : t("Vor der untersten Stufe ist kein Platz. Sind oben und unten vertauscht?")),
    shallow: () => t("Nur {tread} cm je Stufe: Stimmen Länge und Zahl der Steigungen?", { tread: size }),
    deep: () => t("{tread} cm je Stufe sind viel: Ist die Treppe kürzer?", { tread: size }),
    steep: () => t("Stufen von {rise} cm sind sehr steil: Stimmt die Zahl der Steigungen?", { rise: size }),
    wall: () => t("Im {floor} steht eine Wand über der Treppenöffnung.", { floor: floorName(floor + 1, object) }),
  }[trouble?.type]?.() ?? null;
}

/**
 * The settings of stairs. `walls` are the sides that lie on a wall, `input` and `number` make fields of the plan's kind,
 * `change` takes the stairs as they shall be.
 */
export function stairsCard({ object, floor, stairs, height, walls, input, number, change, remove }) {
  const { form = "straight", bend = "winders" } = stairs;
  const geometry = stairGeometry(stairs, height);
  const { risers, rise, tread } = geometry;
  const [wide, deep] = [0, 1].map((axis) => stairs.corners[1][axis] - stairs.corners[0][axis]);
  const cornered = form === "quarter" || form === "half";
  const last = !hasFloor(object, floor + 1);
  const trouble = troubleText(object, floor, stairs);
  const tool = (symbol, label, next) => html`<button @click=${() => change(next())}>${icon(symbol, 15)}${label}</button>`;
  const size = (label, value, axis) => number(label, value, (next) => change(sizedStairs(stairs, axis, next, walls)), { min: LEAST_STAIRS, max: LONGEST });
  return html`
    ${trouble ? html`<div class="alert warn">${trouble}</div>` : nothing}
    ${last ? html`<p>${t("Darüber ist keine volle Etage. In der Ansicht führt sie bis unter das Dach.")}</p>` : nothing}
    <div class="forms">${Object.entries(FORMS).map(([key, label]) => html`<button aria-pressed=${key === form} @click=${() => { if (key !== form) change(formedStairs(stairs, { form: key }, height, walls)); }}>${formPicture(stairs, key)}<span>${label}</span></button>`)}</div>
    ${cornered ? html`<div class="chips"><span>${t("In der Ecke:")}</span>${Object.entries(BENDS).map(([key, label]) => html`<button aria-pressed=${key === bend} @click=${() => { if (key !== bend) change(formedStairs(stairs, { bend: key }, height, walls)); }}>${label}</button>`)}</div>` : nothing}
    <div class="chips">${tool("turnRight", t("Drehen"), () => turned(stairs, walls))}${form === "quarter" ? tool("mirror", t("Spiegeln"), () => mirrored(stairs)) : nothing}${tool("swap", t("Oben und unten tauschen"), () => swapped(stairs))}</div>
    <div class="field"><span>${t("Wie im Bauplan")}</span>
      <div class="printed">${input(risers, (next) => change({ ...stairs, risers: next }), { unit: "", min: RISERS[0], max: RISERS[1], label: t("Zahl der Steigungen") })}<span>${t("Stg.")} ${centimetres(rise)} /</span>
        ${input(tread * 100, (next) => change(treadedStairs(stairs, next / 100, height, walls)), { unit: "cm", min: TREADS[0] * 100, max: TREADS[1] * 100, label: t("Tiefe einer Stufe (cm)") })}</div></div>
    <p>${t("{risers}-mal {rise} cm hoch, zusammen {height} m. Jede Stufe ist {tread} cm tief.", { risers, rise: centimetres(rise), height: metres(height), tread: centimetres(tread) })}</p>
    ${form === "spiral"
      ? number(t("Durchmesser"), Math.min(wide, deep), (next) => change(sizedStairs(sizedStairs(stairs, 0, next, walls), 1, next, walls)), { min: 2 * LEAST_STAIRS, max: LONGEST })
      : html`<div class="pair">${size(t("Breite"), wide, 0)}${size(t("Tiefe"), deep, 1)}</div>`}
    ${cornered ? number(t("Breite der Stufen"), flightOf(stairs), (next) => change({ ...stairs, flight: next }), { min: FLIGHTS[0], max: FLIGHTS[1] }) : nothing}
    <button class="secondary wide danger" @click=${remove}>${icon("trash", 16)}${t("Entfernen")}</button>`;
}

/** Whether the number of risers is one told, not what goes with the height. */
export const isTold = (stairs, height) => Boolean(stairs.risers) && stairs.risers !== risersOf({}, height);
