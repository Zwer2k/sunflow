/**
 * What the property editor offers to place: objects by group, each with its symbol and the
 * settings it starts with; some with variants (kinds of houses). And the styles of walls and roof.
 */
import { t } from "../i18n.js";
import { BASEMENT, cellarWindow } from "./openings.js";

const dormers = [
  { type: "dormer", surface: "roof_back", offset: -2.5, width: 2.6, height: 1.5 },
  { type: "dormer", surface: "roof_back", offset: 2.5, width: 2.6, height: 1.5 },
  { type: "chimney", surface: "roof_front", offset: 3, offset_up: 4, width: 0.6, height: 1 },
];

export const PALETTE = [
  {
    key: "buildings", label: t("Gebäude"),
    items: [
      {
        key: "house", icon: "building", label: t("Haus"),
        variants: [
          { key: "house_gable", icon: "roofGable", label: t("Einfamilienhaus, Satteldach"), object: { kind: "building", width: 10, depth: 8.5, floors: 2, roof: { shape: "gable", pitch_front: 38 } } },
          { key: "house_dormers", icon: "dormer", label: t("Haus mit Gauben"), object: { kind: "building", width: 11, depth: 9, floors: 1, roof: { shape: "gable", pitch_front: 45 }, chimney: false, roof_parts: dormers } },
          { key: "villa", icon: "roofHip", label: t("Stadtvilla, Walmdach"), object: { kind: "building", width: 11, depth: 11, floors: 2, roof: { shape: "hip", pitch_front: 22 } } },
          { key: "bungalow", icon: "roofFlat", label: t("Bungalow, Flachdach"), object: { kind: "building", width: 14, depth: 10, floors: 1, chimney: false, roof: { shape: "flat", pitch_front: 0, material: "gravel" } } },
          {
            key: "house_l", icon: "wing", label: t("Winkelhaus (L-Form)"),
            object: {
              kind: "building", width: 10, depth: 8, floors: 1, roof: { shape: "gable", pitch_front: 40 },
              wings: [{ side: "right", offset: 1.5, width: 5, depth: 5, floors: 1, roof: { shape: "gable", ridge: "depth", pitch_front: 40 } }],
            },
          },
          { key: "house_shed", icon: "roofShed", label: t("Haus mit Pultdach"), object: { kind: "building", width: 10, depth: 8, floors: 2, chimney: false, roof: { shape: "shed", pitch_front: 12, material: "metal", color: "#3b3f45" } } },
        ],
      },
      {
        key: "garage", icon: "garage", label: t("Garage"),
        variants: [
          { key: "garage_single", icon: "garage", label: t("Einzelgarage"), object: { kind: "garage", width: 3.5, depth: 6, doors: 1 } },
          { key: "garage_double", icon: "garage", label: t("Doppelgarage"), object: { kind: "garage", width: 6.5, depth: 6, doors: 2 } },
        ],
      },
      { key: "carport", icon: "carport", label: t("Carport"), object: { kind: "carport" } },
      { key: "balcony", icon: "balcony", label: t("Balkon"), object: { kind: "balcony" } },
      { key: "awning", icon: "awning", label: t("Markise"), object: { kind: "awning" } },
      {
        key: "shed", icon: "shed", label: t("Gartenhaus"),
        object: {
          kind: "building", name: t("Gartenhaus"), width: 3, depth: 2.5, floors: 1, floor_height: 2.2, plinth: 0.1, chimney: false, windows: "none",
          wall_material: "wood", wall_color: "#8a6a4a", roof: { shape: "shed", pitch_front: 10, material: "bitumen", color: "#3b3f45" },
          openings: [{ facade: "front", type: "door", width: 0.9, height: 1.9 }],
        },
      },
    ],
  },
  {
    key: "energy", label: t("Energie"),
    items: [
      { key: "battery", icon: "battery", label: t("Speicher"), object: { kind: "battery" } },
      { key: "inverter", icon: "inverter", label: t("Wechsel\u00adrichter"), object: { kind: "inverter" } },
      { key: "wallbox", icon: "wallbox", label: t("Wallbox"), object: { kind: "wallbox" } },
      { key: "grid", icon: "grid", label: t("Netz"), object: { kind: "grid" } },
      { key: "consumer", icon: "consumer", label: t("Verbraucher"), object: { kind: "consumer" } },
      { key: "heat_pump", icon: "heat_pump", label: t("Wärmepumpe"), object: { kind: "consumer", figure: "heat_pump", name: t("Wärmepumpe"), width: 1, depth: 0.4 } },
      { key: "pvfence", icon: "pvfence", label: t("PV-Zaun"), object: { kind: "fence", style: "pv", width: 8, height: 1.8, pv: [{ surface: "facade_front", module: { bifacial: true, orientation: "landscape" } }] } },
    ],
  },
  {
    key: "garden", label: t("Garten"),
    items: [
      { key: "tree", icon: "tree", label: t("Laubbaum"), repeat: true, object: { kind: "tree", type: "deciduous" } },
      { key: "conifer", icon: "conifer", label: t("Nadelbaum"), repeat: true, object: { kind: "tree", type: "conifer", height: 9, crown_diameter: 3.5 } },
      { key: "fence", icon: "fence", label: t("Zaun"), object: { kind: "fence", style: "wood" } },
      { key: "hedge", icon: "hedge", label: t("Hecke"), object: { kind: "fence", style: "hedge", depth: 0.6, height: 1.4, color: "#2f5a35" } },
      { key: "path", icon: "path", label: t("Weg"), object: { kind: "path", width: 1.5, depth: 6 } },
      { key: "terrace", icon: "terrace", label: t("Terrasse"), object: { kind: "path", name: t("Terrasse"), width: 5, depth: 3.5, material: "wood" } },
      { key: "pond", icon: "pond", label: t("Teich/Pool"), object: { kind: "path", width: 4, depth: 2.5, shape: "ellipse", material: "water" } },
      { key: "bed", icon: "bed", label: t("Beet"), object: { kind: "path", width: 3, depth: 1.2, material: "bed" } },
      { key: "level", icon: "levels", label: t("Geländestufe"), object: { kind: "path", width: 6, depth: 4, material: "lawn", height: 0.6, edge: "stone" } },
      { key: "stairs", icon: "stairs", label: t("Treppe"), object: { kind: "stairs" } },
      { key: "ramp", icon: "ramp", label: t("Rampe"), object: { kind: "stairs", form: "ramp", width: 1.5, depth: 4, material: "paving" } },
      { key: "bank", icon: "terrain", label: t("Hang"), object: { kind: "path", width: 6, depth: 4, material: "lawn", slope: 20, direction: 0, edge: "embankment" } },
    ],
  },
  {
    key: "around", label: t("Umgebung"),
    items: [
      { key: "street", icon: "street", label: t("Straße"), object: { kind: "street" } },
      { key: "neighbour", icon: "neighbour", label: t("Nachbarhaus"), object: { kind: "obstacle", shape: "house", width: 10, depth: 9, height: 6, color: "#c9c2b6" } },
      { key: "obstacle", icon: "obstacle", label: t("Hindernis"), object: { kind: "obstacle" } },
    ],
  },
];

/** Looks of walls and roof applied in one go: colour and material. */
export const STYLES = [
  { key: "modern", label: t("Modern"), wall: ["#eceae6", "plaster"], roof: ["#3b3f45", "metal"] },
  { key: "classic", label: t("Klassisch"), wall: ["#e6d9c2", "plaster"], roof: ["#9c4a32", "tiles"] },
  { key: "brick", label: t("Klinker"), wall: ["#9b4f35", "brick"], roof: ["#3e4247", "slate"] },
  { key: "nordic", label: t("Schwedenhaus"), wall: ["#8e2f25", "wood"], roof: ["#2e3236", "metal"] },
  { key: "country", label: t("Landhaus"), wall: ["#a07a52", "wood"], roof: ["#6b4a3a", "tiles"] },
  { key: "concrete", label: t("Sichtbeton"), wall: ["#a9abab", "concrete"], roof: ["#5d7a45", "green"] },
];

/** Apply a style to a building or garage (and its wings); a flat roof keeps its roofing. */
export function applyStyle(object, key) {
  const style = STYLES.find((entry) => entry.key === key);
  [object.wall_color, object.wall_material] = style.wall;
  const cover = (roof) => {
    roof.color = style.roof[0];
    if (roof.shape !== "flat" || style.roof[1] === "green") roof.material = style.roof[1];
  };
  object.roof ??= {};
  cover(object.roof);
  for (const wing of object.wings ?? []) {
    wing.wall_color = null;
    wing.roof ??= {};
    cover(wing.roof);
  }
}

/** The roof slopes a roof has, by shape and ridge. */
export function slopesOf(roof) {
  const shape = roof?.shape ?? "gable";
  if (shape === "flat") return ["roof_top"];
  if (shape === "shed") return ["roof_front"];
  if (shape === "hip") return ["roof_front", "roof_back", "roof_left", "roof_right"];
  return (roof?.ridge ?? "width") === "width" ? ["roof_front", "roof_back"] : ["roof_left", "roof_right"];
}

/** Colours offered beside the free choice, by what is coloured. */
export const SWATCHES = {
  // Black, dark blue and blue as the device catalog names them
  cells: ["#14161c", "#1b2a4c", "#24427c"],
  wall_color: ["#eceae6", "#e6d9c2", "#d9c3a0", "#b48c64", "#9b4f35", "#8e2f25", "#a9abab", "#6e7f8d"],
  roof: ["#9c4a32", "#6b4a3a", "#5f646c", "#3e4247", "#2e3236", "#5d7a45"],
  car_color: ["#e9ecef", "#8a96a8", "#2b2f36", "#b3261e", "#1f5fa8", "#2f6b3a"],
  color: ["#7a5c40", "#e8e4dc", "#3a3f45", "#8a8f96", "#2f5a35", "#c9c2b6"],
};

// Modules by the direct light they lose to shade, none to much: from light to dark, in colours no roofing has
const SHADES = [[253, 240, 150], [190, 105, 185], [66, 18, 122]];

/** The colour of a shade from 0 (none) to 1 (full), as "#rrggbb". */
export function shadeColor(share) {
  const at = Math.min(Math.max(share, 0), 1) * (SHADES.length - 1);
  const from = Math.min(Math.floor(at), SHADES.length - 2);
  return `#${SHADES[from].map((value, channel) => Math.round(value + (SHADES[from + 1][channel] - value) * (at - from)).toString(16).padStart(2, "0")).join("")}`;
}

// From little light to much
const LIGHTS = [[52, 60, 92], [122, 108, 120], [214, 160, 70], [255, 222, 120]];

/** The colour of a window by its light, 0 none to 1 all there could be. */
export function lightColor(share) {
  const at = Math.min(Math.max(share, 0), 1) * (LIGHTS.length - 1);
  const from = Math.min(Math.floor(at), LIGHTS.length - 2);
  return `#${LIGHTS[from].map((value, channel) => Math.round(value + (LIGHTS[from + 1][channel] - value) * (at - from)).toString(16).padStart(2, "0")).join("")}`;
}

// The light at a place in a room, percent of the light outside: each colour stands in the middle of a step of LEVELS
// (daylight.js), the last one only tells very bright from brighter still
const BRIGHTNESS = [[0.15, LIGHTS[0]], [0.46, LIGHTS[1]], [1.02, LIGHTS[2]], [3, LIGHTS[3]], [12, [255, 236, 170]]];
/** The scale brightness is shown on, from the darkest colour to the lightest. */
export const BRIGHTNESS_SCALE = [BRIGHTNESS[0][0], BRIGHTNESS.at(-1)[0]];

/** The colour of a brightness (percent of the light outside), without steps: the eye tells ratios, so it runs with the logarithm. */
export function brightnessColor(value) {
  const at = Math.min(Math.max(value, BRIGHTNESS_SCALE[0]), BRIGHTNESS_SCALE[1]);
  const next = Math.max(BRIGHTNESS.findIndex(([from]) => from >= at), 1);
  const [[low, dark], [high, light]] = [BRIGHTNESS[next - 1], BRIGHTNESS[next]];
  const share = Math.log(at / low) / Math.log(high / low);
  return `#${dark.map((channel, index) => Math.round(channel + (light[index] - channel) * share).toString(16).padStart(2, "0")).join("")}`;
}

/** Windows and doors to start from: a click places one, everything about it can be changed after. */
/** What only a building with a basement is offered: they go there. */
export const basementOpenings = (owner) => [
  { key: "cellar", label: t("Kellerfenster"), basement: true, opening: cellarWindow(owner) },
  { key: "cellar_door", label: t("Kellertür mit Außentreppe"), basement: true, opening: { type: "door", floor: BASEMENT, well: { stairs: { to: "right" } } } },
  { key: "courtyard", label: t("Lichthof mit Terrassentür"), basement: true, opening: { type: "french_door", floor: BASEMENT, columns: 2, well: { width: 5, depth: 3, splay: 1.5, splay_sides: 1, walls: "planted", floor: "paving", railing: 0 } } },
];

export const OPENINGS = [
  { key: "single", label: t("Fenster"), opening: { type: "window" } },
  { key: "double", label: t("Fenster, zweiflügelig"), opening: { type: "window", width: 1.6, columns: 2 } },
  { key: "tall", label: t("Bodentiefes Fenster"), opening: { type: "french_door", width: 1 } },
  { key: "terrace", label: t("Terrassentür"), opening: { type: "french_door", width: 2, columns: 2 } },
  { key: "band", label: t("Fensterband"), opening: { type: "window", width: 3, height: 0.7, sill: 1.6, columns: 3 } },
  { key: "bars", label: t("Sprossenfenster"), opening: { type: "window", columns: 2, rows: 3 } },
  { key: "arch", label: t("Rundbogenfenster"), opening: { type: "window", shape: "arch", height: 1.6 } },
  { key: "round", label: t("Rundes Fenster"), opening: { type: "window", shape: "round", width: 0.8, height: 0.8, sill: 1.2 } },
  { key: "triangle", label: t("Dreiecksfenster (Giebel)"), opening: { type: "window", shape: "gable", width: 2, height: 1.2, rise: 1.2 } },
  { key: "slant", label: t("Fenster an der Dachschräge"), opening: { type: "window", shape: "slant_left", width: 1.4, height: 1.6, rise: 0.8 } },
  { key: "own", label: t("Eigene Form"), opening: { type: "window", shape: "polygon", width: 1.6, height: 1.6, points: [[0, 0], [1, 0], [1, 0.6], [0.6, 1], [0, 0.8]] } },
  { key: "door", label: t("Haustür"), opening: { type: "door" } },
  { key: "glazed", label: t("Haustür mit Glas"), opening: { type: "door", glass: { width: 0.25, height: 1.6, bottom: 0.25, offset: 0 } } },
  { key: "garage", label: t("Garagentor"), opening: { type: "garage_door" } },
];
