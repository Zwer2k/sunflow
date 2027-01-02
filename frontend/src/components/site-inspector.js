import { LitElement, html, css, keyed, nothing } from "../../vendor/lit-all.min.js";
import "./device-search.js";
import { doorGlassCard } from "./door-glass.js";
import { wellCard } from "./well-card.js";
import { floorShort, keepInWall, meant, openingThumb } from "./facade-editor.js";
import "./picker.js";
import { uiSheet } from "../lib/ui.js";
import { buildingHeights, groundAt, heightAt, plotCorners } from "../lib/site/build.js";
import { icon, objectIcon } from "../lib/site/icons.js";
import { metres, sizeNote, typed } from "../lib/site/lengths.js";
import { BASEMENT, RISING, autoOpenings, cellarWindow, cornerGaps, facadeLength, facing, floorsOf, freePlace, hasRoom, inBasement, isLeaf, offsetFrom, openingBottom, openingOutline, openingSize, placeOn, sticksOut, storeys, wingOwner } from "../lib/site/openings.js";
import { OPENINGS, STYLES, SWATCHES, applyStyle, basementOpenings, slopesOf } from "../lib/site/palette.js";
import { partList, samePart } from "../lib/site/parts.js";
import { clearOutline, digBasement, firstPlanned, fitAttic, isPlanned, planOf, shellOf } from "../lib/site/rooms.js";
import { freeArea, takenOn } from "../lib/site/stairs.js";
import { arrayFor } from "../lib/site/propose.js";
import { usualYield } from "../lib/site/shading.js";
import { sunPosition, sunTimes } from "../lib/site/sun.js";
import { locale, t } from "../lib/i18n.js";

export const KINDS = {
  building: t("Gebäude"),
  garage: t("Garage"),
  carport: t("Carport"),
  balcony: t("Balkon"),
  awning: t("Markise"),
  fence: t("Zaun"),
  battery: t("Speicher"),
  inverter: t("Wechselrichter"),
  wallbox: t("Wallbox"),
  grid: t("Netzanschluss"),
  consumer: t("Verbraucher"),
  tree: t("Baum"),
  obstacle: t("Hindernis/Nachbarhaus"),
  path: t("Weg/Fläche"),
  street: t("Straße"),
  stairs: t("Treppe/Rampe"),
};
// Names of the settings in the editor (the schema's descriptions explain them in the JSON view and to an assistant)
const FIELDS = {
  name: t("Name"),
  // Across the plot and along its depth; the height is a third axis of its own
  x: t("links ↔ rechts"),
  z: t("hinten ↔ vorn (Straße)"),
  rotation: t("Drehung"),
  width: t("Breite"),
  depth: t("Tiefe"),
  height: t("Höhe"),
  mount: t("Montagehöhe"),
  floors: t("Geschosse"),
  wall_color: t("Wände"),
  wall_material: t("Wandoberfläche"),
  hub: t("Energie läuft hier zusammen (Hausanschluss)"),
  shape: t("Form"),
  ridge: t("First entlang"),
  pitch_front: t("Neigung vorn/links"),
  pitch_back: t("Neigung hinten/rechts"),
  pitch: t("Neigung"),
  color: t("Farbe"),
  doors: t("Tore"),
  type: t("Art"),
  crown_diameter: t("Krone"),
  wall_height: t("Wandhöhe bis zur Traufe"),
  floor_height: t("Höhe einer Etage"),
  parapet: t("Attika (über dem Dach)"),
  parapet_thickness: t("Stärke der Attika"),
  support: t("Halt"),
  railing: t("Geländer"),
  railing_height: t("Höhe des Geländers"),
  thickness: t("Stärke der Platte"),
  tilt: t("Neigung"),
  facing: t("Ausrichtung der Gestelle"),
  row_spacing: t("Reihenabstand (Mitte zu Mitte)"),
  column_gap: t("Modulabstand in der Reihe"),
  stack: t("Module übereinander je Gestell"),
  ac_power_kw: t("Höchste AC-Leistung"),
  installed: t("Eingebaut im Jahr"),
  extension: t("Ausgefahren"),
  stands: t("Steht schon"),
  stripes: t("Gestreift"),
  crown_base: t("Kronenansatz"),
  crown_shape: t("Kronenform"),
  branches: t("Äste"),
  branch_spread: t("Spreizung der Äste"),
  style: t("Art"),
  device: t("Gerät"),
  entity: t("Entität aus Home Assistant"),
  car_color: t("Farbe des Autos"),
  figure: t("Form"),
  material: t("Belag"),
  north: t("Norden: Richtung der Rückseite"),
  night_brightness: t("Nacht"),
  day_brightness: t("Tag"),
  quality: t("Qualität"),
  surface: t("Fläche"),
  plane: t("Prognosefläche"),
  count: t("Anzahl Module"),
  orientation: t("Ausrichtung der Module"),
  show: t("Schild zeigen"),
  roof: t("Dachform"),
  offset: t("Versatz"),
  offset_up: t("Abstand von der Traufe"),
  rising: t("steigt vom Zaun weg an (sonst fällt es nach außen ab)"),
  facade: t("Fassade"),
  side: t("Seite"),
  floor: t("Geschoss (0 = Erdgeschoss)"),
  window: t("mit Fenster"),
  shutter: t("mit Rollladen"),
  sidewalks: t("Gehwege"),
  markings: t("Mittellinie"),
  slope: t("Gefälle"),
  direction: t("Fällt nach"),
  ground: t("Boden"),
  edge: t("Kante"),
  form: t("Art"),
  rows: t("Reihen"),
  columns: t("Module je Reihe"),
  power_wp: t("Leistung"),
  current_a: t("Strom im Arbeitspunkt (Impp)"),
  temp_coefficient: t("Temperaturkoeffizient (Pmax)"),
  noct: t("Betriebstemperatur (NOCT)"),
  first_year_loss: t("Alterung im ersten Jahr"),
  yearly_loss: t("Alterung je weiteres Jahr"),
  bifacial: t("bifazial (beide Seiten nehmen Licht auf)"),
  bifaciality: t("Rückseite gegenüber der Vorderseite"),
  half_cut: t("Halbzellen"),
  planned: t("geplant (noch nicht installiert)"),
  foreign: t("fremde Anlage (wirft nur Schatten)"),
  specific_yield: t("Ertrag einer optimalen Anlage hier"),
  rise: t("Höhenunterschied"),
  railing: t("Geländer"),
};
// What covers the ground: of the plot and of paths and areas
const COVERS = {
  lawn: t("Rasen"), meadow: t("Wiese"), soil: t("Erde"), bed: t("Beet"), bark: t("Rindenmulch"), gravel: t("Kies"), sand: t("Sand"),
  paving: t("Pflaster"), stone: t("Steinplatten"), concrete: t("Beton"), asphalt: t("Asphalt"), wood: t("Holzdeck"), water: t("Wasser"),
};
const UNITS = {
  x: "m", z: "m", width: "m", depth: "m", height: "m", mount: "m", crown_diameter: "m", wall_height: "m", floor_height: "m", parapet: "m", parapet_thickness: "m", crown_base: "m", branch_spread: "°", offset: "m", offset_up: "m", rise: "m", power_wp: "Wp", current_a: "A", temp_coefficient: "%/K", noct: "°C", first_year_loss: "%", yearly_loss: "%",
  rotation: "°", pitch_front: "°", pitch_back: "°", pitch: "°", north: "°", direction: "°", slope: "%", tilt: "°", facing: "°", row_spacing: "m", column_gap: "m", ac_power_kw: "kW",
  thickness: "m", railing_height: "m", sill: "m", reveal: "m", wind_max_kmh: "km/h", out_position: "%",
};
// Finer steps than a tenth
const STEPS = { temp_coefficient: 0.01, first_year_loss: 0.05, yearly_loss: 0.05 };
// More of a module's data sheet, folded away below its sizes
const SHEET = ["temp_coefficient", "noct", "first_year_loss", "yearly_loss", "half_cut", "bifacial", "bifaciality"];
// Angles get a slider beside their number: [from, to, step]
const ANGLES = { tilt: [0, 60, 1], facing: [0, 345, 15], rotation: [0, 345, 15], north: [0, 359, 1], direction: [0, 345, 15], pitch_front: [0, 75, 1], pitch_back: [0, 75, 1], pitch: [0, 45, 1] };
export const OPTIONS = {
  shape: {
    gable: t("Satteldach"), hip: t("Walmdach"), shed: t("Pultdach"), flat: t("Flachdach"), box: t("Quader"), cylinder: t("Zylinder"),
    house: t("Haus"), rectangle: t("Rechteck"), ellipse: t("Oval"), polygon: t("Vieleck"), line: t("Linie"),
  },
  ridge: { width: t("der Breite"), depth: t("der Tiefe") },
  orientation: { portrait: t("hochkant"), landscape: t("quer") },
  mode: { off: t("aus"), dry_run: t("Probelauf"), on: t("an") },
  surface: {
    roof_front: t("Dach vorn"), roof_back: t("Dach hinten"), roof_left: t("Dach links"), roof_right: t("Dach rechts"), roof_top: t("Flachdach"),
    facade_front: t("Fassade/Seite vorn"), facade_back: t("Fassade/Seite hinten"), facade_left: t("Fassade links"), facade_right: t("Fassade rechts"),
    asphalt: t("Asphalt"), paving: t("Pflaster"), gravel: t("Kies"),
  },
  type: {
    deciduous: t("Laubbaum"), conifer: t("Nadelbaum"), dormer: t("Gaube"), skylight: t("Dachfenster"), chimney: t("Schornstein"),
    window: t("Fenster"), door: t("Tür"), french_door: t("Terrassentür"), garage_door: t("Tor"),
  },
  style: {
    wood: t("Holz"), picket: t("Lattenzaun"), metal: t("Stabmatten"), chain_link: t("Maschendraht"), wall: t("Mauer"),
    gabion: t("Gabionen"), hedge: t("Hecke"), planted: t("Bepflanzt"), pv: t("PV-Zaun"), none: t("keiner"),
  },
  figure: { box: t("Kasten"), tank: t("Speicher/Kessel"), heat_pump: t("Wärmepumpe (Außeneinheit)") },
  support: { cantilever: t("auskragend"), posts: t("auf Stützen") },
  railing: { bars: t("Stäbe"), glass: t("Glas"), perforated: t("Lochblech"), wall: t("Brüstung"), none: t("keins") },
  crown_shape: { oval: t("oval"), round: t("rund"), cone: t("kegelförmig"), column: t("säulenförmig") },
  material: {
    ...COVERS, tiles: t("Ziegel"), slate: t("Schiefer"), metal: t("Blech (Stehfalz)"), bitumen: t("Bitumen"), green: t("Gründach"),
  },
  edge: {
    none: t("keine (einfache Stufe)"), embankment: t("Böschung"), stone: t("Natursteinmauer"), concrete: t("Betonmauer"), gabion: t("Gabionen"), wood: t("Holzpalisade"),
  },
  wall_material: { plaster: t("Putz"), brick: t("Klinker"), wood: t("Holz"), concrete: t("Beton") },
  roof: { shed: t("Schleppdach"), gable: t("Satteldach"), flat: t("Flachdach") },
  facade: { front: t("vorn"), back: t("hinten"), left: t("links"), right: t("rechts") },
  side: { front: t("vorn"), back: t("hinten"), left: t("links"), right: t("rechts") },
  quality: { high: t("hoch"), medium: t("mittel"), low: t("niedrig (schwache Geräte)") },
  sidewalks: { none: t("keine"), back: t("hinten (zum Grundstück)"), front: t("vorn"), both: t("beidseitig") },
  markings: { none: t("keine"), dashed: t("gestrichelt"), solid: t("durchgezogen") },
  ground: COVERS,
  form: { steps: t("Stufen"), ramp: t("Rampe") },
  stands: { auto: t("automatisch (geplant, wenn alle Module darauf geplant sind)"), yes: t("ja"), no: t("nein, auch geplant") },
  railing: { none: t("keins"), left: t("links"), right: t("rechts"), both: t("beidseitig") },
};
// Choices shown as buttons with a drawing instead of a list
const DRAWN = {
  shape: {
    gable: "roofGable", hip: "roofHip", shed: "roofShed", flat: "roofFlat", rectangle: "rectangle", ellipse: "ellipse", polygon: "outline", line: "path",
    box: "obstacle", cylinder: "ellipse", house: "neighbour",
  },
  ridge: { width: "ridgeWidth", depth: "ridgeDepth" },
  orientation: { portrait: "portrait", landscape: "landscape" },
  form: { steps: "stairs", ramp: "ramp" },
};
// The outlines of windows and doors, drawn as an example of each
const OPENING_SHAPES = {
  rectangle: t("Rechteck"), arch: t("Bogen"), round: t("rund"), gable: t("Spitz oder Dreieck"), slant_left: t("Schräge links"), slant_right: t("Schräge rechts"), polygon: t("Eigene Form"),
};
const OWN_OUTLINE = OPENINGS.find((entry) => entry.key === "own").opening.points;
const DRAWN_TYPES = { deciduous: "tree", conifer: "conifer" };
// Where an object's own settings are shown; everything else is its look
const PLACE = new Set(["x", "z", "rotation", "width", "depth", "height", "mount", "floors", "floor_height", "wall_height", "doors", "crown_diameter", "pitch", "rise"]);
const GENERAL = new Set(["device", "hub", "entity", "ac_power_kw"]);
// An area's own height and slope have their section
const GROUND = new Set(["height", "slope", "direction", "edge"]);
// The roof's edges modules can stick out past
// What an optimizer planned but not yet installed is called in the scene, numbered by its module
const PLANNED_OPTIMIZER = "geplant-";
const ROOF_EDGES = { ridge: t("First"), eave: t("Traufe"), left: t("Ortgang links"), right: t("Ortgang rechts") };
const WINDS = [t("N"), t("NO"), t("O"), t("SO"), t("S"), t("SW"), t("W"), t("NW")];
const clock = (moment) => moment.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
const SKIP = new Set(["id", "kind", "version", "name", "pv", "objects", "wings", "roof_parts", "openings", "blank", "plans"]);
// Parts of a building edited as lists: the definition of an item, its symbol and title, and a new one
const PARTS = {
  wings: { def: "Wing", icon: "wing", title: t("Anbauten"), item: t("Anbau {number}"), add: t("Anbau hinzufügen"), create: () => ({ side: "right" }) },
  roof_parts: {
    def: "RoofPart", icon: "dormer", title: t("Gauben, Dachfenster, Schornsteine"), item: t("Dachaufbau {number}"), add: t("Dachaufbau hinzufügen"),
    create: (object) => ({ type: "dormer", surface: slopesOf(object.roof).at(-1) }),
  },
};
// Common module sizes to start from: short side, long side (m), power (Wp)
const MODULES = [
  [t("54 Zellen, 425 Wp (1,13 × 1,72 m)"), 1.134, 1.722, 425],
  [t("54 Zellen, 450 Wp (1,13 × 1,76 m)"), 1.134, 1.762, 450],
  [t("72 Zellen, 580 Wp (1,13 × 2,28 m)"), 1.134, 2.278, 580],
  [t("Großformat, 700 Wp (1,30 × 2,38 m)"), 1.303, 2.384, 700],
  [t("Älteres Modul, 300 Wp (0,99 × 1,65 m)"), 0.992, 1.65, 300],
];
const BORDERS = ["none", "hedge", "wood", "picket", "metal", "chain_link", "wall", "gabion", "planted"];
// The rectangle's sides by the corner they start at, as plotCorners (lib/site/build.js) orders them
const EDGES = { back: 0, right: 1, front: 2, left: 3 };
const SIDES = [["front", t("vorn (Straße)")], ["back", t("hinten")], ["left", t("links")], ["right", t("rechts")]];
/** A wing's sides by where they look, as the building's are called and in their order; its back stands against the building. */
const wingSides = (wing) => SIDES.flatMap(([look, label]) => ["front", "left", "right"].filter((side) => facing(wing, side) === look).map((side) => [side, label]));
/** The same for the surfaces modules lie on. */
export const wingSurfaces = (wing) => ({
  ...OPTIONS.surface,
  ...Object.fromEntries(["roof", "facade"].flatMap((part) => Object.keys(EDGES).map((side) => [`${part}_${side}`, OPTIONS.surface[`${part}_${facing(wing, side)}`]]))),
});
/** And for the slopes of its roof: with the ridge along its depth the front one is its left one (roofFor in lib/site/build.js). */
function wingPitches(wing) {
  const { shape, ridge } = wing.roof ?? { ridge: "depth" };
  const across = ridge === "depth" && shape !== "shed";
  const label = (side) => t("Neigung {side}", { side: OPTIONS.side[facing(wing, side)] });
  return { pitch_front: label(across ? "left" : "front"), pitch_back: label(across ? "right" : "back") };
}
// The settings of a window that can lead it out of its wall
const PLACED = /^(?:wings\.(\d+)\.)?openings\.\d+\.(type|floor|offset|width|height|sill)$/;

/** The schema's own definition behind a property ($ref, or one of anyOf with null). */
function resolve(schema, prop) {
  const ref = prop.$ref ?? prop.anyOf?.find((p) => p.$ref)?.$ref;
  return ref ? schema.$defs[ref.split("/").at(-1)] : null;
}
const nullable = (prop) => Boolean(prop.anyOf?.some((p) => p.type === "null"));
const base = (prop) => prop.anyOf?.find((p) => p.type !== "null") ?? prop;

/**
 * The settings of what is selected in the property editor: an object, or the plot itself. Sections fold;
 * the important settings are controls built from the schema, everything is reachable as JSON.
 * The owner keeps the scene: changes go out as events.
 *
 * Events: "edit" {mutate(site)}, "slide" {mutate(site)} and "slide-end" (while a slider moves),
 * "select" {id}, "duplicate" {id}, "remove" {id}, "plot-edit" {on}, "terrain-edit" {on}, "sun" (open the sun's day and time),
 * "json" {id|null, value, taken(), refused(text)}, "propose", "delete-scene", "climate-fetch" (ask PVGIS, after the owner made sure the user allows it),
 * "climate-consent" {allowed}, "export" (the scene as a file), "import" {text} (a scene from a file).
 *
 * home and zones: Home Assistant's own place and its zones, to take a property's location from.
 */
/** What the check found wrong and where, in words. */
export function errorText(site, { loc, message }) {
  const object = loc[0] === "objects" && typeof loc[1] === "number" ? site?.objects[loc[1]] : null;
  const where = object ? [object.name ?? KINDS[object.kind] ?? loc[1], ...loc.slice(3)] : loc;
  return `${where.join(" › ") || t("Szene")}: ${message}`;
}

/** Length of a line through points [x, z], in metres. */
function lineLength(points) {
  return points.slice(1).reduce((sum, [x, z], index) => sum + Math.hypot(x - points[index][0], z - points[index][1]), 0);
}

export class SfSiteInspector extends LitElement {
  static properties = {
    site: { attribute: false },
    // How many modules of each array of the selected object the scene placed: {id, drawn: {"own-0": 8, …}}
    fit: { attribute: false },
    // Home Assistant's entities to bind to objects: entity_id and name
    entityList: { attribute: false },
    // What Sunflow decided last for each awning it moves or watches
    awnings: { attribute: false },
    // The height point chosen in the scene or the list, by its index
    activeHeight: { attribute: false },
    // The plot border clicked in the scene, by its first corner (rectangle: back, right, front, left)
    activeBorder: { attribute: false },
    schema: { attribute: false },
    selected: {},
    // What of the selected object is chosen on its own (see lib/site/parts.js), or null
    part: { attribute: false },
    planes: { attribute: false },
    live: { attribute: false },
    orientations: { attribute: false },
    errors: { attribute: false },
    plotEdit: { type: Boolean },
    terrainEdit: { type: Boolean },
    // The day and time the scene shows instead of now; null: now
    moment: { attribute: false },
    // More than one property: this one may be deleted
    several: { type: Boolean },
    home: { attribute: false },
    zones: { attribute: false },
    // Climate data of the place from PVGIS, whether the user allowed asking for it, and whether a request runs
    climate: { attribute: false },
    pvgis: { type: Boolean },
    fetching: { type: Boolean },
    horizonNote: { attribute: false },
    _geoError: { state: true },
    _open: { state: true },
    // Per building (and wing) the facade shown and the opening chosen in it
    _facade: { state: true },
    _json: { state: true },
    _jsonError: { state: true },
  };

  static styles = [
    uiSheet,
    css`
      :host { display: flex; flex-direction: column; gap: 8px; font-size: 13px; color: var(--sf-text); }
      .icon { flex-shrink: 0; }
      .head { display: flex; gap: 8px; align-items: center; padding: 2px 2px 6px; }
      .head .kind { width: 42px; height: 42px; border-radius: 12px; display: grid; place-items: center; flex-shrink: 0;
        background: var(--sf-primary-bg); color: var(--sf-primary-text); }
      .head .title { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
      .head .name { font-size: 15px; font-weight: 600; border: 1px solid transparent; border-radius: 6px; padding: 3px 5px; margin-left: -5px;
        background: none; color: inherit; width: 100%; box-sizing: border-box; }
      .head .name:hover, .head .name:focus { border-color: var(--sf-border-strong); background: var(--sf-surface); }
      .head .sub { font-size: 11px; color: var(--sf-muted); }
      .icon-button { width: 34px; height: 34px; padding: 0; border-radius: 8px; border: 1px solid var(--sf-border); background: var(--sf-surface);
        color: var(--sf-text); display: grid; place-items: center; cursor: pointer; flex-shrink: 0; }
      .icon-button:hover { background: var(--sf-subtle); }
      .icon-button.danger { color: var(--sf-error-text); }
      .icon-button.small { width: 26px; height: 26px; border-radius: 6px; }
      details.section { border: 1px solid var(--sf-border); border-radius: 10px; background: var(--sf-surface); }
      details.section > summary { list-style: none; display: flex; align-items: center; gap: 8px; padding: 9px 10px; font-weight: 600;
        border-radius: 10px; user-select: none; }
      details.section > summary::-webkit-details-marker { display: none; }
      details.section > summary .icon:first-child { color: var(--sf-primary); }
      details.section > summary .icon:last-child { color: var(--sf-muted); transition: transform var(--sf-fast); }
      details.section[open] > summary .icon:last-child { transform: rotate(180deg); }
      details.section > summary:hover { background: var(--sf-subtle); }
      .grow { flex: 1; min-width: 0; }
      .badge { font-size: 11px; font-weight: 600; padding: 1px 7px; border-radius: 999px; background: var(--sf-neutral-bg); color: var(--sf-neutral-text); }
      .body { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 10px; padding: 4px 10px 12px; }
      .body > * { grid-column: 1 / -1; min-width: 0; }
      .body > .half { grid-column: auto; }
      .field { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--sf-muted); }
      .field > span:first-child { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      input[type="number"], input[type="text"], select, textarea { width: 100%; box-sizing: border-box; min-height: 32px; padding: 4px 8px;
        border: 1px solid var(--sf-border-strong); border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); font: inherit; }
      .num { position: relative; display: block; }
      .num input { padding-right: 26px; }
      .num.wide-unit input { padding-right: 70px; }
      .part.horizon { grid-template-columns: 1fr 1fr 26px; }
      .num .unit { position: absolute; right: 8px; top: 50%; transform: translateY(-50%); color: var(--sf-muted); font-size: 12px; pointer-events: none; }
      .angle { display: grid; grid-template-columns: 1fr 86px; gap: 8px; align-items: center; }
      input[type="range"] { width: 100%; margin: 0; }
      .check { display: flex; gap: 8px; align-items: center; font-size: 13px; color: var(--sf-text); cursor: pointer; }
      .check input { width: 16px; height: 16px; margin: 0; }
      .seg { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 4px; padding: 3px; border-radius: 10px; background: var(--sf-subtle); }
      .seg button { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 6px 2px; border: 0; border-radius: 8px; background: none;
        color: var(--sf-muted); font-size: 11px; cursor: pointer; min-width: 0; }
      .seg button span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .seg button[aria-pressed="true"] { background: var(--sf-surface); color: var(--sf-primary-text); box-shadow: var(--sf-shadow-sm); font-weight: 600; }
      .seg.text button { padding: 7px 4px; font-size: 12px; }
      .swatches { display: flex; flex-wrap: wrap; gap: 6px; }
      .swatch { width: 26px; height: 26px; padding: 0; border-radius: 50%; border: 2px solid var(--sf-surface); box-shadow: 0 0 0 1px var(--sf-border-strong);
        cursor: pointer; display: grid; place-items: center; position: relative; overflow: hidden; }
      .swatch[aria-pressed="true"] { box-shadow: 0 0 0 2px var(--sf-primary); }
      .swatch.custom { color: #ffffff; }
      .swatch.custom .icon { filter: drop-shadow(0 0 1px rgba(0, 0, 0, 0.9)); }
      .swatch.custom input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; padding: 0; border: 0; }
      .chips { display: flex; flex-wrap: wrap; gap: 6px; }
      .chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px 4px 5px; border-radius: 999px; border: 1px solid var(--sf-border);
        background: var(--sf-surface); color: var(--sf-text); font-size: 12px; cursor: pointer; }
      .chip:hover { background: var(--sf-subtle); }
      .chips.glazing { grid-column: 1 / -1; align-items: center; font-size: 12px; color: var(--sf-muted); }
      .cut { padding: 4px 10px; border-radius: 999px; border: 1px solid var(--sf-border); background: var(--sf-surface); color: var(--sf-text); font: inherit; cursor: pointer; }
      .cut:hover { background: var(--sf-subtle); }
      .cut[aria-pressed="true"] { background: var(--sf-primary-bg); border-color: var(--sf-primary); color: var(--sf-primary-text); }
      .chip i { width: 18px; height: 18px; border-radius: 50%; display: block; box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.15); }
      .floor { display: flex; gap: 8px; align-items: baseline; width: 100%; padding: 6px 8px; border: 0; border-radius: 8px; background: var(--sf-subtle); color: inherit; font: inherit; font-size: 12px; text-align: left; cursor: pointer; }
      .thumbs { display: flex; flex-wrap: wrap; gap: 4px; }
      .thumbs button { width: 42px; height: 42px; padding: 3px; display: grid; place-items: center; border-radius: 8px; border: 1px solid var(--sf-border); background: var(--sf-surface); cursor: pointer; }
      .thumbs button:hover { background: var(--sf-subtle); }
      .thumbs button[aria-pressed="true"] { border-color: var(--sf-primary); box-shadow: 0 0 0 1px var(--sf-primary); }
      .thumb path { fill: #9cc3e6; stroke: var(--sf-text); stroke-width: 1.5; vector-effect: non-scaling-stroke; }
      .thumb.door path { fill: #8a6a4e; }
      .thumb.door path.glass { fill: #9cc3e6; stroke-width: 1; }
      .thumb line { stroke: var(--sf-text); stroke-width: 1; vector-effect: non-scaling-stroke; }
      .card { border: 1px solid var(--sf-border); border-radius: 10px; padding: 8px; display: grid; grid-template-columns: 1fr 1fr; gap: 8px 10px; background: var(--sf-subtle); }
      .card.chosen { border-color: #ffb300; box-shadow: 0 0 0 1px #ffb300; }
      .card { scroll-margin-top: 8px; }
      .card > * { grid-column: 1 / -1; min-width: 0; }
      .card > .half { grid-column: auto; }
      .sheet > * + * { margin-top: 8px; }
      .sheet > summary { cursor: pointer; }
      .card .card-head { display: flex; align-items: center; gap: 6px; font-weight: 600; color: var(--sf-text); }
      .part { display: grid; grid-template-columns: 1fr 76px 26px; gap: 6px; align-items: end; }
      details.optimizers { margin: 8px 0; }
      details.optimizers > summary { cursor: pointer; font-weight: 600; }
      details.optimizers .row { display: flex; gap: 6px; margin: 6px 0; }
      details.optimizers sf-picker { display: block; margin: 4px 0; }
      .corner { display: grid; grid-template-columns: 20px 1fr 1fr 1.4fr 26px; gap: 5px; align-items: center; }
      .corner.line { grid-template-columns: 20px 2fr 1.4fr 26px; }
      .corner.head { font-size: 11px; color: var(--sf-muted); }
      .corner.active, .field.active { background: #fff4cc; outline: 2px solid #ffd34d; border-radius: 6px; }
      .corner .n { width: 20px; height: 20px; border-radius: 50%; background: var(--sf-primary-bg); color: var(--sf-primary-text); font-size: 11px;
        font-weight: 600; display: grid; place-items: center; }
      .orientation { font-size: 12px; padding: 6px 8px; border-radius: 8px; background: var(--sf-surface); color: var(--sf-text); }
      .orientation.warn { background: var(--sf-warn-bg); color: var(--sf-warn-text); }
      .pair { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
      .wide { display: flex; align-items: center; justify-content: center; gap: 6px; min-height: 34px; padding: 0 12px; font-size: 12px; }
      p { margin: 0; font-size: 12px; color: var(--sf-muted); }
      h4 { margin: 2px 0 0; font-size: 12px; color: var(--sf-muted); font-weight: 600; }
      .errors { position: sticky; top: 0; z-index: 2; font-size: 12px; margin: 0; padding: 8px 10px 8px 26px; border-radius: 10px; background: var(--sf-error-bg); color: var(--sf-error-text); }
      .objects { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
      .objects button { width: 100%; display: flex; align-items: center; gap: 8px; padding: 6px 8px; border: 0; border-radius: 8px; background: none;
        color: var(--sf-text); font: inherit; text-align: left; cursor: pointer; }
      .objects button:hover { background: var(--sf-subtle); }
      .objects .icon { color: var(--sf-primary); }
      .compass { display: grid; grid-template-columns: 64px 1fr; gap: 10px; align-items: center; }
      .compass svg { width: 64px; height: 64px; }
      textarea { min-height: 240px; font: 12px/1.4 ui-monospace, monospace; }
    `,
  ];

  constructor() {
    super();
    this.site = null;
    this.schema = null;
    this.selected = null;
    this.planes = [];
    this.live = null;
    this.orientations = [];
    this.errors = [];
    this.plotEdit = false;
    this.terrainEdit = false;
    this.moment = null;
    this.several = false;
    this.home = null;
    this.zones = [];
    this.climate = null;
    this.pvgis = false;
    this.fetching = false;
    this._geoError = null;
    this._open = {};
    this._facade = {};
    this._json = null;
    this._jsonError = null;
  }

  updated(changed) {
    if (changed.has("activeBorder") && this.activeBorder !== null && this.activeBorder !== undefined) {
      const field = this.renderRoot.querySelector(`[data-edge="${this.activeBorder}"]`);
      field?.scrollIntoView({ block: "nearest" });
      field?.querySelector("select")?.focus({ preventScroll: true });
    }
    // A point chosen in the scene shows in the list
    if (changed.has("activeHeight") && this.activeHeight !== null && this.activeHeight !== undefined) {
      this.renderRoot.querySelector(`[data-height="${this.activeHeight}"]`)?.scrollIntoView({ block: "nearest" });
    }
  }

  willUpdate(changed) {
    if (changed.has("selected")) {
      this._json = null;
      this._jsonError = null;
    }
  }

  _emit(name, detail = {}) {
    this.dispatchEvent(new CustomEvent(name, { detail }));
  }

  _edit(mutate) {
    this._emit("edit", { mutate });
  }

  /** What a path ("roof.pitch_front", "pv.0.count") is set on: the selected object, or the scene without one. */
  _target(site) {
    return this.selected ? site.objects.find((object) => object.id === this.selected) : site;
  }

  _assign(site, path, value) {
    let target = this._target(site);
    const keys = path.split(".");
    for (const key of keys.slice(0, -1)) {
      target[key] ??= {};
      target = target[key];
    }
    target[keys.at(-1)] = value;
    const [placed, wing, setting] = path.match(PLACED) ?? [];
    if (placed) keepInWall(wing === undefined ? this._target(site) : wingOwner(this._target(site), this._target(site).wings[wing]), target, setting);
    // A polygon or a line needs its points: they start from the rectangle it was
    if (path === "shape" && target.kind === "path") {
      const w = (target.width ?? 2) / 2;
      const d = (target.depth ?? 6) / 2;
      if (value === "polygon" && (target.points?.length ?? 0) < 3) target.points = [[-w, -d], [w, -d], [w, d], [-w, d]];
      if (value === "line" && (target.points?.length ?? 0) < 2) target.points = [[0, -d], [0, d]];
    }
    // One building is where the lines meet
    if (path === "hub" && value) {
      for (const other of site.objects) if (other.kind === "building" && other.id !== this.selected) other.hub = false;
    }
    return target[keys.at(-1)];
  }

  /** Sets a path and tells what it became. */
  _set(path, value) {
    let taken;
    this._edit((site) => { taken = this._assign(site, path, value); });
    return taken;
  }

  render() {
    if (!this.site || !this.schema) return nothing;
    const object = this.site.objects.find((entry) => entry.id === this.selected);
    return html`
      ${this.errors?.length
        ? html`<ul class="errors" role="alert">${this.errors.map((error) => html`<li>${errorText(this.site, error)}</li>`)}</ul>`
        : nothing}
      ${object ? keyed(object.id, this._renderObject(object)) : this._renderPlot()}
    `;
  }

  /** Where an error is: the object's name instead of its index. */
  /** A folding section with its symbol; it stays as the user left it, also for the next object. */
  _section(key, symbol, title, content, { badge, open = false, force = false, keys } = {}) {
    return html`<details class="section" data-keys=${keys ?? nothing} ?open=${force || (this._open[key] ?? open)} @toggle=${(event) => { this._open = { ...this._open, [key]: event.target.open }; }}>
      <summary>${icon(symbol, 18)}<span class="grow">${title}</span>${badge !== undefined ? html`<span class="badge">${badge}</span>` : nothing}${icon("chevron", 16)}</summary>
      <div class="body">${content}</div>
    </details>`;
  }

  /** The definition of an object's kind in the schema. */
  _definition(kind) {
    return Object.values(this.schema?.$defs ?? {}).find((definition) => definition.properties?.kind?.const === kind);
  }

  /** The basic settings of a definition as controls, in schema order; nested objects are left to their own sections. options: other names for the choices of a setting. */
  _fields(definition, value, path = "", filter = () => true, labels = {}, options = {}) {
    return Object.entries(definition?.properties ?? {})
      .filter(([key, prop]) => !SKIP.has(key) && prop.level === "basic" && !resolve(this.schema, prop)?.properties && base(prop).type !== "array" && filter(key))
      .map(([key, prop]) => this._control(key, prop, value?.[key], `${path}${key}`, labels[key], options[key]));
  }

  /** One control by the setting's type and hint (colour, slider, plane, device). */
  _control(key, prop, value, path, label = FIELDS[key] ?? key, names = OPTIONS[key]) {
    const type = base(prop);
    const ui = prop.ui ?? "";
    if (ui === "color") return this._color(key, label, value ?? prop.default, path);
    if (ui === "slider") {
      const shown = value ?? prop.default;
      return html`<label class="field"><span>${label}: ${Math.round(shown * 100)} %</span>
        <input type="range" min=${type.minimum ?? 0} max=${type.maximum ?? 1} step="0.05" .value=${String(shown)}
          @input=${(event) => this._slide(path, Number(event.target.value))} @change=${() => this._emit("slide-end")} /></label>`;
    }
    if (ui === "plane") {
      return html`<sf-picker label=${label} hide-values empty-label=${t("keine")} .options=${this._planeOptions()} .value=${value ?? ""}
        @change=${(event) => this._set(path, event.detail.value || null)}></sf-picker>`;
    }
    if (ui === "entity" || ui.startsWith("entity:")) {
      const domain = ui.split(":")[1];
      const options = (this.entityList ?? []).filter((entry) => !domain || entry.entity_id.startsWith(`${domain}.`))
        .map((entry) => ({ value: entry.entity_id, label: entry.name }));
      // A bound entity stays choosable while the list is still loading
      if (value && !options.some((option) => option.value === value)) options.unshift({ value, label: value });
      return html`<div class="field"><span>${label}</span><sf-picker label=${label} empty-label=${t("keine")} .options=${options} .value=${value ?? ""}
        @focusin=${() => this._emit("entities-wanted")} @change=${(event) => this._set(path, event.detail.value || null)}></sf-picker></div>`;
    }
    if (ui.startsWith("device:")) {
      return html`<sf-picker label=${label} hide-values empty-label=${t("keins")} .options=${this._deviceOptions(ui.slice(7))} .value=${value ?? ""}
        @change=${(event) => this._set(path, event.detail.value || null)}></sf-picker>`;
    }
    const values = type.enum ?? (type.anyOf ? type.anyOf.flatMap((p) => p.enum ?? (p.const !== undefined ? [p.const] : [])) : null);
    if (values?.length) {
      const current = value ?? prop.default;
      const drawn = DRAWN[key] ?? (key === "type" && values.includes("conifer") ? DRAWN_TYPES : null);
      if (drawn && values.length <= 4) {
        return html`<div class="field"><span>${label}</span><div class="seg">
          ${values.map((option) => html`<button aria-pressed=${option === current} title=${names?.[option] ?? option} @click=${() => this._set(path, option)}>
            ${icon(drawn[option], 22)}<span>${names?.[option] ?? option}</span></button>`)}
        </div></div>`;
      }
      return html`<label class="field ${values.length <= 6 ? "half" : ""}"><span>${label}</span>
        <select @change=${(event) => this._set(path, event.target.value)}>
          ${values.map((option) => html`<option value=${option} .selected=${option === current}>${names?.[option] ?? option}</option>`)}
        </select></label>`;
    }
    if (type.type === "boolean") {
      return html`<label class="check"><input type="checkbox" .checked=${Boolean(value ?? prop.default)} @change=${(event) => this._set(path, event.target.checked)} /> ${label}</label>`;
    }
    if (type.type === "number" || type.type === "integer") {
      const whole = type.type === "integer" || UNITS[key] === "°";
      const input = html`<span class="num"><input type="number" step=${whole ? 1 : STEPS[key] ?? 0.1} min=${type.minimum ?? type.exclusiveMinimum ?? ""} max=${type.maximum ?? ""}
        placeholder=${nullable(prop) ? t("automatisch") : ""} .value=${value === null || value === undefined ? "" : String(value)} aria-label=${label}
        @change=${(event) => { event.target.value = this._set(path, this._number(event.target.value, prop, type, path)) ?? ""; }} />${UNITS[key] ? html`<span class="unit">${UNITS[key]}</span>` : nothing}</span>`;
      const angle = ANGLES[key];
      if (angle) {
        return html`<div class="field"><span>${label}</span><div class="angle">
          <input type="range" min=${angle[0]} max=${angle[1]} step=${angle[2]} .value=${String(value ?? prop.default ?? 0)} aria-label=${label}
            @input=${(event) => this._slide(path, Number(event.target.value))} @change=${() => this._emit("slide-end")} />${input}</div></div>`;
      }
      return html`<label class="field half"><span>${label}</span>${input}</label>`;
    }
    return html`<label class="field"><span>${label}</span><input type="text" .value=${value ?? ""} @change=${(event) => this._set(path, event.target.value || null)} /></label>`;
  }

  /** The number typed, or the nearest the model takes, instead of a scene that cannot be saved. */
  _number(text, prop, type, path) {
    if (text === "") return nullable(prop) ? null : prop.default;
    const whole = type.type === "integer";
    const number = whole ? Math.round(Number(text)) : Number(text);
    const least = type.minimum ?? (type.exclusiveMinimum ?? -Infinity) + (whole ? 1 : 0.01);
    const most = type.maximum ?? Infinity;
    // A window's place and size are kept by its wall (keepInWall)
    if (PLACED.test(path) && !whole) return number;
    return Math.min(Math.max(path.includes("openings.") ? meant(number, most) : number, least), most);
  }

  /** A slider changes the scene while it moves; the owner remembers the state before once and checks at the end. */
  _slide(path, value) {
    this._emit("slide", { mutate: (site) => this._assign(site, path, value) });
  }

  /** A colour: a few fitting ones to pick, and any other from the system's picker. */
  _color(key, label, value, path) {
    const roofing = key === "roof_color" || (key === "color" && path.includes("roof."));
    const cells = path.endsWith("module.color");
    const presets = roofing ? SWATCHES.roof : cells ? SWATCHES.cells : SWATCHES[key] ?? SWATCHES.color;
    const current = (value ?? "").toLowerCase();
    return html`<div class="field"><span>${cells ? t("Farbe der Zellen") : label}</span><div class="swatches">
      ${presets.map((color) => html`<button class="swatch" style="background: ${color}" aria-pressed=${color === current} title=${color} aria-label=${color}
        @click=${() => this._set(path, color)}></button>`)}
      <label class="swatch custom" style="background: ${value ?? "#888888"}" aria-pressed=${!presets.includes(current)} title=${t("Eigene Farbe")}>
        ${icon("pencil", 13)}<input type="color" .value=${value ?? "#888888"} aria-label=${t("Eigene Farbe")} @change=${(event) => this._set(path, event.target.value)} /></label>
    </div></div>`;
  }

  _planeOptions() {
    return this.planes.map((plane) => ({
      value: plane.key, label: plane.name,
      detail: plane.azimuth !== undefined ? t("{azimuth}° · Neigung {tilt}°", { azimuth: Math.round(plane.azimuth), tilt: Math.round(plane.tilt ?? 0) }) : undefined,
    }));
  }

  _deviceOptions(kind) {
    if (kind === "battery") return (this.live?.batteries ?? []).map((battery) => ({ value: battery.device_id, label: battery.name }));
    if (kind === "inverter") return (this.live?.pv ?? []).map((plant) => ({ value: plant.device_id, label: plant.name }));
    const consumers = this.live?.consumers ?? [];
    return consumers.filter((consumer) => (kind === "vehicle") === (consumer.kind === "vehicle")).map((consumer) => ({ value: consumer.device_id, label: consumer.name }));
  }

  _stringOptions() {
    return [...new Set(this.planes.flatMap((plane) => plane.strings ?? []))].map((key) => {
      const plane = this.planes.find((entry) => entry.strings?.includes(key));
      return { value: key, label: `${plane?.name ?? ""} · ${key.endsWith(":0") ? t("Gesamte PV") : t("String {index}", { index: key.split(":").at(-1) })}` };
    });
  }

  _renderObject(object) {
    const definition = this._definition(object.kind);
    const props = definition?.properties ?? {};
    const general = this._fields(definition, object, "", (key) => GENERAL.has(key));
    // An area's height belongs to its ground, a line has none; its size comes from its points where it has them
    const area = object.kind === "path";
    const ground = area && object.shape !== "line" ? this._fields(definition, object, "", (key) => GROUND.has(key)) : [];
    const sized = (key) => !(area && ((object.shape === "polygon" && (key === "width" || key === "depth")) || (object.shape === "line" && key === "depth")));
    const placeable = (key) => PLACE.has(key) && !(area && GROUND.has(key)) && sized(key);
    const look = this._fields(definition, object, "", (key) => !PLACE.has(key) && !GENERAL.has(key) && !(area && GROUND.has(key)));
    const arrays = [...(object.pv ?? []), ...(object.wings ?? []).flatMap((wing) => wing.pv ?? [])].length;
    return html`
      <div class="head">
        <span class="kind">${icon(objectIcon(object), 26)}</span>
        <div class="title">
          <input class="name" type="text" placeholder=${t("Name")} aria-label=${t("Name")} .value=${object.name ?? ""}
            @change=${(event) => this._set("name", event.target.value || null)} />
          <span class="sub">${KINDS[object.kind] ?? object.kind}</span>
        </div>
        <button class="icon-button" title=${t("Duplizieren (Strg+D)")} aria-label=${t("Duplizieren (Strg+D)")} @click=${() => this._emit("duplicate", { id: object.id })}>${icon("duplicate")}</button>
        <button class="icon-button danger" title=${t("Entfernen (Entf)")} aria-label=${t("Entfernen (Entf)")} @click=${() => this._emit("remove", { id: object.id })}>${icon("trash")}</button>
        <button class="icon-button" title=${t("Auswahl aufheben (Esc)")} aria-label=${t("Auswahl aufheben (Esc)")} @click=${() => this._emit("select", { id: null })}>${icon("close")}</button>
      </div>
      ${general.length ? this._section("general", "bolt", t("Gerät und Energie"), general, { open: true }) : nothing}
      ${this._section("place", "move", t("Lage und Größe"), html`${this._fields(definition, object, "", placeable)}
        ${object.kind === "building" ? this._renderBuildingHeights(object) : nothing}
        ${area && (object.shape === "polygon" || object.shape === "line")
          ? html`<p>${t("In der Szene: Punkte ziehen, das Plus dazwischen fügt einen ein, ein Doppelklick entfernt ihn.")}</p>`
          : nothing}`, { open: true })}
      ${ground.length
        ? this._section("ground", "levels", t("Höhe und Gefälle"), html`${ground}
            <p>${t("Die Höhe gilt über dem Boden ringsum, in der Mitte der Fläche gemessen; negativ wird es eine Senke. Ohne eigenes Gefälle liegt die Fläche wie der Boden darunter. Was auf ihr steht, steht auf ihrer Höhe.")}</p>`,
          { open: Boolean(object.height) || (object.slope ?? null) !== null })
        : nothing}
      ${look.length || props.wall_material
        ? this._section("look", "style", t("Aussehen"), html`
            ${props.wall_material
              ? html`<div class="field"><span>${t("Stil übernehmen")}</span><div class="chips">
                  ${STYLES.map((style) => html`<button class="chip" title=${t("Wände und Dach in diesem Stil")} @click=${() => this._edit((site) => applyStyle(this._target(site), style.key))}>
                    <i style="background: linear-gradient(135deg, ${style.roof[0]} 50%, ${style.wall[0]} 50%)"></i>${style.label}</button>`)}
                </div></div>`
              : nothing}
            ${look}`)
        : nothing}
      ${props.roof ? this._section("roof", "roof", t("Dach"), this._fields(resolve(this.schema, props.roof), object.roof ?? {}, "roof.",
        // The parapet belongs to a flat roof
        (key) => !key.startsWith("parapet") || (object.roof?.shape ?? "gable") === "flat")) : nothing}
      ${props.control ? this._section("control", "bolt", t("Steuerung durch Sunflow"), this._renderAwningControl(object, props.control),
        { open: (object.control?.mode ?? "off") !== "off" }) : nothing}
      ${props.pv ? this._section("pv", "pv", t("PV-Felder"), this._renderArrays(object), { badge: arrays }) : nothing}
      ${props.plans ? this._section("plans", "rooms", t("Räume"), this._renderRooms(object), { open: true }) : nothing}
      ${props.openings ? this._section("openings", "window", t("Fenster und Türen"), this._renderOpenings(object), { badge: (object.openings ?? []).length || undefined, keys: "own" }) : nothing}
      ${Object.keys(PARTS).filter((key) => props[key]).map((key) => this._renderParts(object, key))}
      ${this._section("label", "tag", t("Schild"), this._fields(resolve(this.schema, props.labels), object.labels ?? {}, "labels."))}
      ${this._section("json", "code", t("Erweitert (alle Einstellungen)"), this._renderJson(object))}
    `;
  }

  /** Settings of the selected object that are lists of parts (wings, roof parts, openings), each with its basic settings. */
  _renderParts(object, key) {
    const part = PARTS[key];
    const definition = this.schema?.$defs?.[part.def];
    const items = object[key] ?? [];
    return this._section(key, part.icon, part.title, html`
      ${items.map((item, index) => [item, index, this._card(key === "wings" ? "wing" : "roof", null, index)]).map(([item, index, card]) => html`<div class=${card.look} @click=${card.choose} data-keys=${key === "wings" ? "own" : nothing}>
        <div class="card-head">${icon(part.icon, 16)}<span class="grow">${item.name || t(part.item, { number: index + 1 })}</span>
          <button class="icon-button small danger" title=${t("Entfernen")} aria-label=${t("Entfernen")}
            @click=${() => { this._emit("part", null); this._edit((site) => this._target(site)[key].splice(index, 1)); }}>${icon("trash", 15)}</button></div>
        ${this._fields(definition, item, `${key}.${index}.`, (name) => name !== "shutter" || item.type === "skylight" || (item.type !== "chimney" && item.window !== false))}
        ${key === "wings" ? html`<h4>${t("Dach")}</h4>${this._fields(resolve(this.schema, definition.properties.roof), item.roof ?? {}, `${key}.${index}.roof.`, undefined, wingPitches(item))}
          <h4>${t("Fenster und Türen")}</h4>${this._renderOpenings(object, index)}
          <h4>${t("PV-Felder")}</h4>${this._renderArrays(object, index)}` : nothing}
      </div>`)}
      <button class="secondary wide" @click=${() => this._edit((site) => {
        const target = this._target(site);
        target[key] = [...(target[key] ?? []), part.create(target)];
      })}>${icon("plus", 16)}${part.add}</button>`, { badge: items.length });
  }

  /**
   * Windows and doors of a building or one of its wings: a facade seen from outside to drag them in,
   * ready ones to add, and the settings of the chosen one. The keys pressed here are the windows'
   * (data-keys="own" on what is round it): the page then neither moves nor removes the building.
   */
  _renderOpenings(object, wing = null) {
    const owner = wing === null ? object : wingOwner(object, object.wings[wing]);
    const key = `${object.id}/${wing ?? ""}`;
    const sides = wing === null ? SIDES : wingSides(object.wings[wing]);
    const { side = sides[0][0], chosen: at = null } = this._facade[key] ?? {};
    const list = owner.openings ?? [];
    const chosen = (list[at]?.facade ?? "front") === side ? list[at] : undefined;
    const ground = groundAt(this.site, object, wing, side);
    const show = (values) => {
      this._facade = { ...this._facade, [key]: { side, chosen: at, ...values } };
      if ("chosen" in values) this._emit("part", values.chosen === null ? null : { type: "opening", wing, index: values.chosen });
    };
    const change = (mutate) => this._edit((site) => {
      const target = wing === null ? this._target(site) : this._target(site).wings[wing];
      target.openings ??= [];
      mutate(target);
    });
    // A step by a button that may be gone afterwards: the facade gets the keys
    const step = (mutate, values = {}) => {
      change(mutate);
      show(values);
      this._toFacade(wing);
    };
    const auto = autoOpenings(owner, side, wing !== null);
    const blank = (owner.blank ?? []).includes(side);
    // The windows Sunflow placed by itself become the user's own before the first change, so none disappears
    const adopted = [...list, ...auto];
    const add = ({ opening, basement }) => {
      const all = { ...owner, openings: adopted };
      // On the chosen one's floor, else on one with room
      const places = (basement ? [BASEMENT] : [chosen?.floor ?? 0, ...storeys(owner).keys()]).map((floor) => freePlace(all, { ...structuredClone(opening), facade: side, floor }));
      const placed = places.find((place) => hasRoom(all, place)) ?? places[0];
      keepInWall(all, placed);
      // One in the basement leaves those Sunflow spread above it as they are
      const before = inBasement(placed) ? list : adopted;
      step((target) => {
        target.openings = [...structuredClone(before), placed];
        if (!inBasement(placed)) target.blank = (target.blank ?? []).filter((entry) => entry !== side);
      }, { chosen: before.length });
    };
    const remove = (index) => step((target) => {
      const [gone] = target.openings.splice(index, 1);
      if (inBasement(gone)) return;
      // The last one gone: the wall stays empty instead of getting windows by itself again
      if (!target.openings.some((entry) => !inBasement(entry) && (entry.facade ?? "front") === side)) target.blank = [...new Set([...(target.blank ?? []), side])];
    }, { chosen: null });
    const adopt = ({ near: [x, y] }) => {
      const index = adopted.findIndex((entry, place) => place >= list.length && Math.abs(entry.offset - x) < 0.01 && Math.abs(openingBottom(owner, entry) - y) < 0.01);
      step((target) => { target.openings = structuredClone(adopted); }, { chosen: index < 0 ? null : index });
    };
    return html`
      <div class="seg text">${sides.map(([value, label]) => html`<button aria-pressed=${value === side} @click=${() => show({ side: value, chosen: null })}>${label}</button>`)}</div>
      <sf-facade-editor data-wing=${wing ?? ""} .owner=${owner} .side=${side} .chosen=${chosen ? at : null} ?attached=${wing !== null} .ground=${ground}
        @choose=${(event) => show({ chosen: event.detail.index })} @adopt=${(event) => adopt(event.detail)} @remove=${(event) => remove(event.detail.index)}
        @change=${(event) => change((target) => Object.assign(target.openings[event.detail.index], event.detail.values))}></sf-facade-editor>
      ${auto.length
        ? html`<p>${t("Diese Fenster hat Sunflow verteilt. Ein Klick darauf macht sie bearbeitbar.")}</p>
            <button class="secondary wide" @click=${() => step((target) => { target.blank = [...new Set([...(target.blank ?? []), side])]; })}>${t("Wand ohne Fenster")}</button>`
        : blank && !list.some((entry) => !inBasement(entry) && (entry.facade ?? "front") === side)
          ? html`<p>${t("Diese Wand bleibt ohne Fenster.")}</p>
              <button class="secondary wide" @click=${() => step((target) => { target.blank = target.blank.filter((entry) => entry !== side); })}>${t("Fenster von Sunflow verteilen lassen")}</button>`
          : nothing}
      <div class="field"><span>${t("Hinzufügen")}</span><div class="thumbs">
        ${OPENINGS.map((entry) => html`<button title=${entry.label} aria-label=${entry.label} ?disabled=${adopted.length >= 300} @click=${() => add(entry)}>${openingThumb(entry.opening)}</button>`)}</div></div>
      ${owner.basement ? html`<div class="chips glazing"><span>${t("Im Keller")}</span>${basementOpenings(owner).map((entry) => html`<button class="cut" ?disabled=${list.length >= 300} @click=${() => add(entry)}>${entry.label}</button>`)}</div>` : nothing}
      ${chosen
        // Fields of its own for each window: nothing typed for one stays when another is chosen
        ? keyed(`${key}/${at}`, this._renderOpening(owner, chosen, at, `${wing === null ? "" : `wings.${wing}.`}openings.${at}.`, change, step, remove, ground))
        : nothing}`;
  }

  /** Gives the keys to the facade of the building (wing null) or of a wing, on its chosen window. */
  async _toFacade(wing) {
    await this.updateComplete;
    const editor = this.renderRoot.querySelector(`sf-facade-editor[data-wing="${wing ?? ""}"]`);
    await editor?.updateComplete;
    editor?.focusOn();
    return editor;
  }

  /** Shows the settings of a part of a building chosen in the scene. */
  async showPart(id, part, scroll = true) {
    if (part.type === "opening") {
      // One Sunflow placed has no settings yet: its facade tells how it gets them
      const side = part.side ?? partList(this.site.objects.find((object) => object.id === id), part)[part.index]?.facade ?? "front";
      await this.showOpening(id, part.wing, side, part.index ?? null, scroll);
      return;
    }
    this._open = { ...this._open, [part.wing !== null || part.type === "wing" ? "wings" : { roof: "roof_parts", array: "pv" }[part.type]]: true };
    await this.updateComplete;
    if (scroll) this.renderRoot.querySelector(".card.chosen")?.scrollIntoView({ block: "start" });
  }

  /** Removes the window chosen in the scene, as its facade does; one Sunflow placed by itself stays. */
  removeOpening({ wing, index }) {
    if (index === undefined) return;
    this.renderRoot.querySelector(`sf-facade-editor[data-wing="${wing ?? ""}"]`)?.dispatchEvent(new CustomEvent("remove", { detail: { index } }));
  }

  /** A card of a part: marked while it is chosen, and a press in it chooses it. */
  _card(type, wing, index) {
    const part = { type, wing, index };
    return {
      look: `card ${samePart(part, this.part) ? "chosen" : ""}`,
      choose: (event) => {
        // A wing's card holds those of its own modules and windows
        if (event.defaultPrevented || event.target.closest(".danger, sf-facade-editor")) return;
        if (event.composedPath().find((node) => node.classList?.contains("card")) !== event.currentTarget) return;
        if (!samePart(part, this.part)) this._emit("part", part);
      },
    };
  }

  /** Shows a window's settings in its facade (asked for from the floor plan). */
  async showOpening(id, wing, side, index, scroll = true) {
    this._facade = { ...this._facade, [`${id}/${wing ?? ""}`]: { side, chosen: index } };
    this._open = { ...this._open, [wing === null ? "openings" : "wings"]: true };
    if (scroll) (await this._toFacade(wing))?.scrollIntoView({ block: "center" });
  }

  /** The way into the floor plan, and what each floor has so far. */
  _renderRooms(object) {
    const planned = floorsOf(object).filter((floor) => isPlanned(object, floor));
    return html`<button class="primary wide" @click=${() => this._emit("plan", { id: object.id, floor: firstPlanned(object) ?? 0 })}>${icon("rooms", 18)}${planned.length ? t("Grundriss bearbeiten") : t("Grundriss zeichnen")}</button>
      ${planned.length
        ? planned.map((floor) => {
          const { outline, outer, inner } = shellOf(object, floor);
          const { rooms } = planOf(object, floor);
          const size = rooms.filter((room) => !room.undug).reduce((sum, room) => sum + freeArea(clearOutline(room.points, outline, outer, inner), takenOn(object, floor)), 0);
          return html`<button class="floor" @click=${() => this._emit("plan", { id: object.id, floor })}><b>${floorShort(floor, object)}</b><span class="grow">${rooms.flatMap((room, index) => (room.undug ? [] : [room.name || t("Raum {number}", { number: index + 1 })])).join(", ")}</span>${size.toLocaleString(locale(), { maximumFractionDigits: 0 })} m²</button>`;
        })
        : html`<p>${t("Die Etage beginnt als ein Raum, Wände teilen ihn. Fenster und Türen der Fassaden sind schon da.")}</p>`}
      ${object.basement ? nothing : html`<button class="secondary wide" @click=${() => {
        this._edit((site) => digBasement(this._target(site)));
        this._emit("plan", { id: object.id, floor: BASEMENT });
      }}>${icon("plus", 16)}${t("Keller anlegen")}</button>`}
      ${object.attic || (object.roof?.shape ?? "gable") === "flat" ? nothing : html`<button class="secondary wide" @click=${() => {
        this._edit((site) => fitAttic(this._target(site)));
        this._emit("plan", { id: object.id, floor: storeys(object).length });
      }}>${icon("plus", 16)}${t("Dachgeschoss anlegen")}</button>`}`;
  }

  /** The settings of one window or door, and what copies or removes it. */
  _renderOpening(owner, opening, index, path, change, step, remove, ground) {
    const definition = this.schema?.$defs?.Opening;
    const shape = opening.shape ?? "rectangle";
    const place = opening.offset ?? 0;
    const strays = Math.abs(placeOn(owner, opening.facade ?? "front", opening.floor ?? 0, openingSize(opening).width, place) - place) > 0.02;
    const example = { type: "window", width: 1, height: 1.2, points: OWN_OUTLINE };
    // The same window on the other floors, where there is room for it
    const others = (inBasement(opening) ? [] : [...storeys(owner).keys()]).map((floor) => ({ ...structuredClone(opening), floor })).filter((copy) => copy.floor !== (opening.floor ?? 0) && hasRoom(owner, copy));
    const number = (label, value, take, { min, max }) => html`<label class="field"><span>${label}</span><span class="num"><input type="text" inputmode="decimal" autocomplete="off" .value=${metres(value)}
      @change=${(event) => {
        const next = typed(event.target.value, "m", min, max);
        event.target.value = metres(value);
        if (!Number.isNaN(next)) take(Math.min(Math.max(next, min), max));
      }} /><span class="unit">m</span></span></label>`;
    // By mouse or finger the facade gets the keys; by keyboard (no presses counted) the next shape can be tried right away
    const pick = (value, presses) => (presses ? step : change)((target) => {
      const own = target.openings[index];
      // An own form starts from the outline it had, unless it was one before
      if (value === "polygon" && !(own.points ?? []).length) {
        const { width, height } = openingSize(own);
        const outline = openingOutline(own);
        own.points = outline.length <= 8 ? outline.map(([x, y]) => [Math.round((x / width + 0.5) * 1000) / 1000, Math.round((y / height) * 1000) / 1000]) : structuredClone(OWN_OUTLINE);
      }
      own.shape = value;
    });
    return html`<div class="card">
      <div class="card-head">${icon("window", 16)}<input class="grow" type="text" maxlength="60" placeholder=${t("{type}: Name (z. B. Küche)", { type: OPTIONS.type[opening.type ?? "window"] })} aria-label=${t("Name")} .value=${opening.name ?? ""}
          @change=${(event) => change((target) => { target.openings[index].name = event.target.value || null; })} />
        <button class="icon-button small" title=${t("Daneben noch eins")} aria-label=${t("Daneben noch eins")} ?disabled=${(owner.openings ?? []).length >= 300} @click=${() => {
          const { width } = openingSize(opening);
          const copy = freePlace(owner, { ...structuredClone(opening), facade: opening.facade ?? "front", offset: Math.round((place + width + 0.4) * 100) / 100 });
          keepInWall(owner, copy);
          step((target) => target.openings.push(copy), { chosen: owner.openings.length });
        }}>${icon("duplicate", 15)}</button>
        <button class="icon-button small danger" title=${t("Entfernen")} aria-label=${t("Entfernen")} @click=${() => remove(index)}>${icon("trash", 15)}</button></div>
      ${sticksOut(owner, opening) ? html`<div class="orientation warn">${t("Ragt über die Wand hinaus.")}</div>`
        : strays ? html`<div class="orientation warn">${t("Liegt ganz oder zum Teil hinter einem Anbau.")}</div>` : nothing}
      <div class="field"><span>${t("Form")}</span><div class="thumbs">
        ${Object.entries(OPENING_SHAPES).map(([value, label]) => html`<button title=${label} aria-label=${label} aria-pressed=${value === shape} @click=${(event) => pick(value, event.detail)}>${openingThumb({ ...example, shape: value })}</button>`)}</div></div>
      ${this._fields(definition, opening, path, (key) => !["facade", "shape"].includes(key) && (key !== "rise" || RISING.has(shape)) && (key !== "shutter" || !isLeaf(opening)),
        { offset: t("Abstand von der Mitte"), sill: t("Brüstungshöhe"), reveal: t("Tiefe der Laibung"), rise: t("Höhe der Form oben"), columns: t("Flügel nebeneinander"), rows: t("Felder übereinander") })}
      <div class="pair">${[t("links"), t("rechts")].map((side, end) => {
        const most = Math.max(facadeLength(owner, opening.facade ?? "front") - openingSize(opening).width, 0);
        const shown = Math.max(Math.round(cornerGaps(owner, opening)[end] * 1000) / 1000, 0);
        return html`<label class="field"><span>${t("Bis Ecke {side}", { side })}</span><span class="num"><input type="number" step="0.05" min="0" max=${most} .value=${String(shown)}
          @change=${(event) => {
            const typed = event.target.value === "" ? NaN : Math.min(Math.max(meant(Number(event.target.value), most), 0), most);
            // Shows the place it got: a wing may be in the way
            event.target.value = String(shown);
            if (Number.isNaN(typed)) return;
            change((target) => {
              const own = target.openings[index];
              own.offset = offsetFrom(owner, own, end, typed);
              keepInWall(owner, own);
              event.target.value = String(Math.round(cornerGaps(owner, own)[end] * 1000) / 1000);
            });
          }} /><span class="unit">m</span></span></label>`;
      })}</div>
      <p>${t("Bis Ecke: von der Öffnung bis zur Außenecke der Wand.")}</p>
      <p>${sizeNote(opening)}</p>
      <p>${t("Abstand von der Mitte: von der Mitte der Wand bis zur Mitte der Öffnung, von außen gesehen. Nach rechts positiv, nach links negativ.")}</p>
      ${isLeaf(opening) ? doorGlassCard({
        glass: opening.glass, ...openingSize(opening), inside: false, change: (glass) => change((target) => { target.openings[index].glass = glass; }), number,
      }) : nothing}
      ${wellCard({ owner, opening, index, ground, number, change: (well) => change((target) => { target.openings[index].well = well; }) })}
      ${shape === "polygon" ? html`<p>${t("Oben in der Fassade: Ecken ziehen, die kleinen Punkte dazwischen fügen eine ein, ein Doppelklick entfernt sie.")}</p>` : nothing}
      ${others.length
        ? html`<button class="secondary wide" @click=${() => step((target) => target.openings.push(...others))}>${t("Auf die anderen Etagen übernehmen ({count})", { count: others.length })}</button>`
        : nothing}
    </div>`;
  }

  /** The object's (or one of its wings') PV arrays: surface, plane, number of modules, strings, and their direction against the forecast's. */
  /** Notes when not all modules of an array find room on its surface (the scene drops the others), and when they stick out past the roof. */
  _renderFit(object, array, index, wing) {
    if (this.fit?.id !== object.id) return nothing;
    const key = `${wing ?? "own"}-${index}`;
    const drawn = this.fit.drawn[key] ?? 0;
    if (!drawn) {
      return html`<div class="orientation warn">${t("Kein Modul dieses Felds passt auf die Fläche, darum ist es nicht zu sehen. Reihen, Spalten, Ausrichtung der Module oder den Abstand von der Traufe ändern.")}</div>`;
    }
    const count = array.count ?? (array.rows && array.columns ? array.rows * array.columns : 0);
    const over = this.fit.over?.[key] ?? [];
    return html`${drawn < count
      ? html`<div class="orientation warn">${t("Nur {drawn} von {count} Modulen passen auf die Fläche. Reihen, Spalten, Ausrichtung der Module oder den Abstand von der Traufe ändern.", { drawn, count })}</div>`
      : nothing}${over.length
      ? html`<div class="orientation warn">${t("Die Module ragen über das Dach hinaus: {edges}.", {
        edges: over.map(([edge, metres]) => `${ROOF_EDGES[edge]} ${metres.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m`).join(", "),
      })}</div>`
      : nothing}`;
  }

  _renderArrays(object, wing = null) {
    const arrayDef = this.schema?.$defs?.PvArray;
    const moduleDef = this.schema?.$defs?.Module;
    const owner = wing === null ? object : object.wings[wing];
    const prefix = wing === null ? "" : `wings.${wing}.`;
    const ownerIn = (site) => (wing === null ? this._target(site) : this._target(site).wings[wing]);
    const options = wing === null ? {} : { surface: wingSurfaces(owner) };
    return html`
      ${(owner.pv ?? []).map((array, index) => [array, index, this._card("array", wing, index)]).map(([array, index, card]) => html`<div class=${card.look} @click=${card.choose}>
        <div class="card-head">${icon("pv", 16)}<span class="grow">${t("Feld {number}", { number: index + 1 })}</span>
          <button class="icon-button small danger" title=${t("Entfernen")} aria-label=${t("Entfernen")}
            @click=${() => { this._emit("part", null); this._edit((site) => ownerIn(site).pv.splice(index, 1)); }}>${icon("trash", 15)}</button></div>
        ${this._renderFit(object, array, index, wing)}
        ${this._fields(arrayDef, array, `${prefix}pv.${index}.`,
          // Direction and spacing of racks only matter with racks, which stand on roofs only; on a fence or a facade the tilt makes a canopy
          (key) => {
            const roof = array.surface?.startsWith("roof_") ?? true;
            if (["facing", "stack"].includes(key)) return roof && array.tilt > 0;
            if (key === "rising") return !roof && array.tilt > 0;
            return key !== "strings";
          }, object.kind === "fence"
            ? { tilt: t("Vordach: Neigung (0: flach am Zaun)"), ...(array.tilt > 0 && { offset_up: t("Befestigung am Zaun über dessen Unterkante") }) }
            : array.surface?.startsWith("facade_")
              ? { tilt: t("Vordach: Neigung (0: flach an der Wand)"), ...(array.tilt > 0 && { offset_up: t("Befestigung über der Unterkante der Fassade (leer: an der Dachkante)"), rising: t("steigt von der Wand weg an (sonst fällt es nach außen ab)") }) }
              : {}, options)}
        ${this._renderModuleType(array, (site) => ownerIn(site).pv[index])}
        ${this._fields(moduleDef, array.module ?? {}, `${prefix}pv.${index}.module.`)}
        ${this._renderSheet(moduleDef, array.module ?? {}, `${prefix}pv.${index}.module.`)}
        ${this._renderStrings(array, `${prefix}pv.${index}`, (site) => ownerIn(site).pv[index])}
        ${this._renderOptimizers(object, array, index, wing, (site) => ownerIn(site).pv[index])}
        ${this._renderOrientation(object, index, wing)}
        ${array.plane
          ? html`<button class="secondary wide" @click=${() => this._fromConfig(array, (site) => ownerIn(site).pv[index])}>${t("Anzahl und Strings aus der Konfiguration")}</button>`
          : nothing}
      </div>`)}
      <button class="secondary wide" @click=${() => this._addArray(object, wing)}>${icon("plus", 16)}${t("PV-Feld hinzufügen")}</button>`;
  }

  /** The module's size and power from a list of common ones; its own values stay free in the fields below. */
  _renderModuleType(array, target) {
    const module = array.module ?? {};
    const current = MODULES.findIndex(([, width, height, power]) => width === (module.width ?? 1.134) && height === (module.height ?? 1.722) && power === (module.power_wp ?? 425));
    return html`<label class="field"><span>${t("Modul")}</span>
      <select @change=${(event) => {
        const preset = MODULES[Number(event.target.value)];
        if (preset) this._edit((site) => { target(site).module = { ...(target(site).module ?? {}), width: preset[1], height: preset[2], power_wp: preset[3], current_a: null, temp_coefficient: null, noct: null, first_year_loss: null, yearly_loss: null, ref: null }; });
      }}>
        ${current < 0 ? html`<option value="" selected>${t("eigene Maße")}</option>` : nothing}
        ${MODULES.map(([label], at) => html`<option value=${at} .selected=${at === current}>${label}</option>`)}
      </select></label>
      <sf-device-search kind="module" .device=${module.ref ?? null}
        @device-pick=${(event) => this._edit((site) => {
          const { orientation, color } = target(site).module ?? {};
          // Nothing of the module before stays but how it lies and, where the data sheet names none, its colour
          target(site).module = { ...(orientation && { orientation }), ...(color && { color }), ...event.detail.values, ref: event.detail.ref };
        })}
        @device-clear=${() => this._edit((site) => { target(site).module = { ...target(site).module, ref: null }; })}></sf-device-search>`;
  }

  /** What else the data sheet tells and the yield estimate uses. */
  _renderSheet(definition, module, path) {
    if (!definition) return nothing;
    return html`<details class="sheet"><summary>${t("Weitere Datenblattwerte (für den Ertrag)")}</summary>
      ${SHEET.filter((key) => key !== "bifaciality" || module.bifacial).map((key) => this._control(key, definition.properties[key], module[key], `${path}${key}`))}
      <p>${t("Leere Felder rechnen mit üblichen Werten. Die Alterung zählt ab dem Jahr des Einbaus; Datenblätter nennen den garantierten Höchstwert, meist altern Module langsamer.")}</p></details>`;
  }

  _renderStrings(array, path, target) {
    const parts = array.strings ?? [];
    return html`
      <h4>${t("Strings")}</h4>
      ${parts.map((part, at) => html`<div class="part">
        <sf-picker label=${t("String")} hide-values .options=${this._stringOptions()} .value=${part.string}
          @change=${(event) => this._set(`${path}.strings.${at}.string`, event.detail.value)}></sf-picker>
        <label class="field"><span>${t("Module")}</span>
          <input type="number" min="1" step="1" placeholder=${t("Rest")} .value=${part.count ? String(part.count) : ""}
            @change=${(event) => this._set(`${path}.strings.${at}.count`, event.target.value ? Math.round(Number(event.target.value)) : null)} /></label>
        <button class="icon-button small" aria-label=${t("Entfernen")} title=${t("Entfernen")} @click=${() => this._edit((site) => target(site).strings.splice(at, 1))}>${icon("close", 14)}</button>
      </div>`)}
      <button class="secondary wide" @click=${() => this._edit((site) => {
        target(site).strings = [...(target(site).strings ?? []), { string: this._stringOptions()[0]?.value ?? "" }];
      })}>${icon("plus", 16)}${t("String-Abschnitt hinzufügen")}</button>
      <p>${t("Die Module werden reihenweise von unten links gezählt; ein Abschnitt ohne Anzahl nimmt den Rest. Ohne Abschnitte gelten die Strings der Prognosefläche.")}</p>`;
  }

  /**
   * Which module carries an optimizer: per module (counted row by row from the lower left) one of the
   * plane's optimizers, a planned one not yet installed, or none; with all at once.
   */
  _renderOptimizers(object, array, index, wing, target) {
    const drawn = this.fit?.id === object.id ? this.fit.drawn[`${wing ?? "own"}-${index}`] : undefined;
    const keys = Object.keys(array.optimizers ?? {}).map(Number);
    const modules = drawn ?? array.count ?? (array.rows && array.columns ? array.rows * array.columns : Math.max(0, ...keys.map((key) => key + 1)));
    if (!modules) return nothing;
    const plane = this.planes.find((entry) => entry.key === array.plane);
    const names = plane?.optimizer_names ?? {};
    const assigned = array.optimizers ?? {};
    const planned = (at) => `${PLANNED_OPTIMIZER}${at + 1}`;
    // Devices Home Assistant does not tell about now stay as they are, by their id
    const unknown = [...new Set(Object.values(assigned).filter((id) => !id.startsWith(PLANNED_OPTIMIZER) && !(id in names)))];
    const options = [
      { value: "", label: t("kein Optimierer") },
      { value: PLANNED_OPTIMIZER, label: t("geplant (noch nicht verbaut)") },
      ...Object.entries(names).map(([id, name]) => ({ value: id, label: name })),
      ...unknown.map((id) => ({ value: id, label: id })),
    ];
    const valueOf = (at) => {
      const id = assigned[at];
      return id === undefined ? "" : id.startsWith(PLANNED_OPTIMIZER) ? PLANNED_OPTIMIZER : id;
    };
    const set = (at, value) => this._edit((site) => {
      const optimizers = { ...(target(site).optimizers ?? {}) };
      if (value) optimizers[at] = value === PLANNED_OPTIMIZER ? planned(at) : value;
      else delete optimizers[at];
      target(site).optimizers = optimizers;
    });
    const all = (fill) => this._edit((site) => {
      target(site).optimizers = fill ? Object.fromEntries(Array.from({ length: modules }, (_, at) => [at, assigned[at] ?? planned(at)])) : {};
    });
    const count = Array.from({ length: modules }, (_, at) => at).filter((at) => assigned[at] !== undefined).length;
    return html`<details class="optimizers">
      <summary>${t("Optimierer: {count} von {modules} Modulen", { count, modules })}</summary>
      <div class="row">
        <button class="secondary" ?disabled=${count === modules} @click=${() => all(true)}>${t("An allen Modulen")}</button>
        <button class="secondary" ?disabled=${!count} @click=${() => all(false)}>${t("Keine")}</button>
      </div>
      ${Array.from({ length: modules }, (_, at) => html`<sf-picker label=${t("Modul {number}", { number: at + 1 })} hide-values
        .options=${options} .value=${valueOf(at)} @change=${(event) => set(at, event.detail.value)}></sf-picker>`)}
      <p>${t("Die Module werden reihenweise von unten links gezählt. Ein String mit Optimierern verliert durch Schatten weniger; „geplant“ rechnet so, bis die Geräte verbaut sind.")}</p>
    </details>`;
  }

  _renderOrientation(object, index, wing = null) {
    const entry = this.orientations.find((o) => o.object === object.id && (o.wing ?? null) === wing && o.index === index);
    if (!entry) return nothing;
    const plane = this.planes.find((p) => p.key === entry.plane);
    const differs = (other) => other.deviation && (other.deviation.azimuth > 15 || other.deviation.tilt > 5);
    // Another array of the plane lies as the forecast says: this one hangs on the same strings at an angle of its own
    const second = differs(entry) && this.orientations.some((other) => other !== entry && other.plane === entry.plane && other.deviation && !differs(other));
    const off = differs(entry) && !second;
    const model = entry.azimuth === null
      ? t("flach, Neigung {tilt}°", { tilt: entry.tilt })
      : t("{azimuth}°, Neigung {tilt}°", { azimuth: Math.round(entry.azimuth), tilt: entry.tilt });
    return html`<div class="orientation ${off ? "warn" : ""}">
      ${t("Im Modell: {model}", { model })}
      ${plane?.azimuth !== undefined
        ? html`<br />${t("Laut Prognose: {azimuth}°, Neigung {tilt}°", { azimuth: Math.round(plane.azimuth), tilt: plane.tilt ?? "–" })}${off
          ? html`<br />${t("Weicht ab: Nordrichtung, Drehung oder Dachneigung prüfen – oder die Angaben bei der Prognose.")}`
          : second ? html`<br />${t("Eigene Ausrichtung neben den übrigen Feldern dieser Fläche: Verschattung und Ertrag hier rechnen mit der Ausrichtung im Modell, die Prognose mit ihrer. Für eine genauere Prognose eine eigene Fläche dafür anlegen.")}`
          : nothing}`
        : nothing}
    </div>`;
  }

  _addArray(object, wing = null) {
    const owner = wing === null ? object : object.wings[wing];
    const used = new Set((owner.pv ?? []).map((array) => array.surface));
    const candidates = object.kind === "fence" ? ["facade_front", "facade_back"]
      : object.kind === "carport" ? ["roof_front"]
      : slopesOf(owner.roof ?? (wing === null ? undefined : { ridge: "depth" }));
    const surface = candidates.find((candidate) => !used.has(candidate)) ?? candidates[0];
    this._edit((site) => {
      const target = wing === null ? this._target(site) : this._target(site).wings[wing];
      target.pv = [...(target.pv ?? []), { surface }];
    });
  }

  /** Number of modules, strings and optimizers of the array from its plane (optimizers on its strings, else its capacity). */
  _fromConfig(array, target) {
    const plane = this.planes.find((entry) => entry.key === array.plane);
    if (!plane) return;
    const proposed = arrayFor(plane, array.surface);
    this._edit((site) => Object.assign(target(site), { count: proposed.count, strings: proposed.strings, optimizers: proposed.optimizers }));
  }

  _renderPlot() {
    const site = this.site;
    const props = this.schema.properties;
    const only = (...keys) => this._fields(this.schema, site, "", (key) => keys.includes(key));
    const free = (site.outline?.length ?? 0) >= 3;
    // A border clicked in the scene shows its field, also when the section was closed
    const border = this.activeBorder !== null && this.activeBorder !== undefined;
    return html`
      <div class="head">
        <span class="kind">${icon("outline", 26)}</span>
        <div class="title">
          <input class="name" type="text" placeholder=${t("Name des Grundstücks")} aria-label=${t("Name des Grundstücks")} .value=${site.name ?? ""}
            @change=${(event) => this._set("name", event.target.value || null)} />
          <span class="sub">${t("Grundstück")}</span>
        </div>
      </div>
      ${this._section("north", "compass", t("Himmelsrichtung"), html`
        <div class="compass">${this._compass(site.north ?? 0)}
          <p>${t("Die Rückseite des Grundstücks (in der Draufsicht oben) zeigt in diese Richtung: 0 Nord, 90 Ost, 180 Süd, 270 West. Sonne und Schatten richten sich danach.")}</p></div>
        ${only("north")}`, { open: true })}
      ${this._section("location", "pin", t("Standort (GPS)"), this._renderLocation(site), { open: !this._place(site) })}
      ${this._section("shape", "outline", t("Form und Größe"), html`
        <div class="seg text">
          <button aria-pressed=${!free} @click=${() => this._rectangle()}>${t("Rechteck")}</button>
          <button aria-pressed=${free} @click=${() => this._freeForm()}>${t("Freie Form")}</button>
        </div>
        ${free ? this._renderCorners(site) : html`${only("width", "depth")}${this._renderBorders(site)}`}`, { open: true, force: border })}
      ${this._section("terrain", "terrain", t("Gelände"), html`
        ${only("ground")}
        ${this._fields(resolve(this.schema, props.terrain), site.terrain ?? {}, "terrain.")}
        <p>${t("0° fällt zur Straße (vorn), 90° nach links von der Straße gesehen, 180° nach hinten, 270° nach rechts. Gebäude stehen waagerecht auf einem Sockel.")}</p>
        ${this._renderHeights(site)}`, { badge: site.terrain?.points?.length || undefined })}
      ${this._section("light", "sun", t("Licht und Darstellung"), html`
        ${only("night_brightness", "day_brightness")}
        <button class="secondary wide" @click=${() => this._emit("sun")}>${icon("sun", 16)}${t("Sonnenstand: Tag und Uhrzeit wählen")}</button>
        ${only("quality")}
        ${Object.entries({ stars: t("Sterne und Mond"), sun_path: t("Sonnenbahn des Tages mit den vollen Stunden"), seasons: t("Jahreszeiten an Bäumen und Rasen"), snow: t("Schnee, wenn Sunflow Schnee auf den Modulen erkennt") }).map(([key, label]) => html`
          <label class="check"><input type="checkbox" .checked=${site.effects?.[key] !== false} @change=${(event) => this._set(`effects.${key}`, event.target.checked)} /> ${label}</label>`)}
        <div class="field"><span>${t("Bewegung der Energie")}</span><div class="seg text">
          ${[["smooth", t("flüssig")], ["calm", t("sparsam")], ["off", t("aus")]].map(([value, label]) => html`<button aria-pressed=${(site.effects?.flow ?? "smooth") === value}
            @click=${() => this._set("effects.flow", value)}>${label}</button>`)}
        </div></div>
        <p>${t("Flüssig zeichnet die Szene 30-mal pro Sekunde, sparsam 12-mal; aus zeigt die Linien in der Farbe der Energie ohne Bewegung und belastet Rechner und Tablet nicht.")}</p>`)}
      ${this._section("objects", "layers", t("Objekte"), html`
        <ul class="objects">${site.objects.map((object) => html`<li><button @click=${() => this._emit("select", { id: object.id })}>
          ${icon(objectIcon(object), 18)}<span class="grow">${object.name ?? KINDS[object.kind] ?? object.kind}</span>
          ${(object.pv ?? []).length ? html`<span class="badge">PV</span>` : nothing}</button></li>`)}</ul>`, { badge: site.objects.length })}
      ${this._section("json", "code", t("Erweitert (alle Einstellungen)"), this._renderJson(null))}
      <button class="secondary wide" @click=${() => this._emit("propose")}>${icon("templates", 16)}${t("Neu vorschlagen aus der Konfiguration")}</button>
      <div class="pair">
        <button class="secondary wide" @click=${() => this._emit("export")}>${icon("save", 16)}${t("Als Datei sichern")}</button>
        <button class="secondary wide" @click=${() => this.renderRoot.querySelector("#scene-file").click()}>${icon("layers", 16)}${t("Aus Datei laden …")}</button>
        <input id="scene-file" type="file" hidden accept="application/json,.json" @change=${(event) => this._import(event)} />
      </div>
      <p>${t("Die Datei enthält dieses Grundstück mit allen Objekten, auch den Standort, wenn er eingetragen ist. Geladen ersetzt sie die Szene dieses Grundstücks; gespeichert wird erst mit „Speichern“.")}</p>
      ${this.several ? html`<button class="secondary wide danger" @click=${() => this._emit("delete-scene")}>${icon("trash", 16)}${t("Dieses Grundstück löschen …")}</button>` : nothing}
    `;
  }

  /** Where the property is for the sun: its own coordinates, else Home Assistant's; null when neither is known. */
  _place(site) {
    if ((site.latitude ?? null) !== null && (site.longitude ?? null) !== null) return { latitude: site.latitude, longitude: site.longitude };
    return this.home ?? null;
  }

  _moveTo({ latitude, longitude, elevation }) {
    this._edit((site) => {
      site.latitude = Math.round(latitude * 1e6) / 1e6;
      site.longitude = Math.round(longitude * 1e6) / 1e6;
      if ((elevation ?? null) !== null) site.altitude = Math.round(elevation);
    });
  }

  /** The place of the device the page is open on (a phone on the plot), where the browser tells it. */
  _locate() {
    navigator.geolocation.getCurrentPosition(
      (position) => {
        this._geoError = null;
        this._moveTo({ latitude: position.coords.latitude, longitude: position.coords.longitude, elevation: position.coords.altitude });
      },
      (error) => {
        this._geoError = t("Der Standort dieses Geräts ist nicht verfügbar: {error}", { error: error.message });
      },
      { enableHighAccuracy: true, timeout: 15000 },
    );
  }

  /** The property's place on earth: Home Assistant's, or its own coordinates (typed, from a zone, or of this device). */
  _renderLocation(site) {
    const own = (site.latitude ?? null) !== null && (site.longitude ?? null) !== null;
    const place = this._place(site);
    const coordinate = (key, label, unit, step) => html`<label class="field half"><span>${label}</span>
      <span class="num"><input type="number" step=${step} .value=${(site[key] ?? null) === null ? "" : String(site[key])} aria-label=${label}
        @change=${(event) => this._set(key, event.target.value === "" ? null : Number(event.target.value))} /><span class="unit">${unit}</span></span></label>`;
    return html`
      <div class="seg text">
        <button aria-pressed=${!own} @click=${() => this._edit((scene) => Object.assign(scene, { latitude: null, longitude: null, altitude: null }))}>${t("Wie Home Assistant")}</button>
        <button aria-pressed=${own} @click=${() => own || this._moveTo(this.home ?? { latitude: 50, longitude: 10 })}>${t("Eigener Standort")}</button>
      </div>
      ${own
        ? html`
            ${coordinate("latitude", t("Breitengrad"), "°", 0.000001)}
            ${coordinate("longitude", t("Längengrad"), "°", 0.000001)}
            ${coordinate("altitude", t("Höhe über dem Meer"), "m", 1)}
            ${this.zones?.length
              ? html`<label class="field half"><span>${t("Aus einer Zone")}</span>
                  <select @change=${(event) => { const zone = this.zones[Number(event.target.value)]; if (zone) this._moveTo(zone); event.target.value = ""; }}>
                    <option value="">${t("Zone wählen …")}</option>
                    ${this.zones.map((zone, index) => html`<option value=${index}>${zone.name}</option>`)}
                  </select></label>`
              : nothing}
            ${navigator.geolocation && window.isSecureContext
              ? html`<button class="secondary wide" @click=${() => this._locate()}>${icon("pin", 16)}${t("Standort dieses Geräts übernehmen")}</button>`
              : nothing}
            ${this._geoError ? html`<div class="orientation warn">${this._geoError}</div>` : nothing}
            <p>${t("Koordinaten in Grad mit Dezimalstellen (Nord und Ost positiv), wie sie Karten-Apps anzeigen, z. B. 50,110922 und 8,682127.")}</p>`
        : html`<p>${this.home
            ? t("Home Assistant steht bei {latitude}°, {longitude}°. Liegt dieses Grundstück woanders, trage seinen eigenen Standort ein.", {
              latitude: this.home.latitude.toFixed(4), longitude: this.home.longitude.toFixed(4),
            })
            : t("Home Assistant nennt keinen Standort.")}</p>`}
      ${place
        ? this._renderSun(place)
        : html`<div class="orientation warn">${t("Kein Standort bekannt: Der Sonnenstand ist nur geschätzt. Trage die Koordinaten des Grundstücks ein.")}</div>`}
      <label class="field"><span>${FIELDS.specific_yield}</span>
        <span class="num wide-unit"><input type="number" step="10" min="300" max="2500" placeholder=${this._usualYield(place)}
          .value=${(site.specific_yield ?? null) === null ? "" : String(site.specific_yield)} aria-label=${FIELDS.specific_yield}
          @change=${(event) => this._set("specific_yield", event.target.value === "" ? null : Number(event.target.value))} /><span class="unit">kWh/kWp</span></span></label>
      <p>${t("Was eine unverschattete, nach Süden optimal geneigte Anlage hier im Jahr je kWp liefert – aus einer Ertragskarte oder vom Installateur. Leer rechnet Sunflow mit den Klimadaten des Standorts, wenn du sie abgerufen hast, sonst mit einem groben Wert nach dem Breitengrad.")}</p>
      <label class="field"><span>${t("Alterung der Module")}</span>
        <span class="num wide-unit"><input type="number" step="0.1" min="0" max="3" .value=${String(site.degradation ?? 0.5)} aria-label=${t("Alterung der Module")}
          @change=${(event) => this._set("degradation", event.target.value === "" ? 0.5 : Number(event.target.value))} /><span class="unit">${t("% im Jahr")}</span></span></label>
      <p>${t("Wie viel Leistung Module im Jahr verlieren, üblich sind 0,3 bis 0,7 %. Zählt für PV-Felder mit Einbaujahr.")}</p>
      ${this._renderClimate(site, place)}
      ${this._renderHorizon(site)}`;
  }

  /** What Sunflow reckons with where the scene names no yield per kWp: the climate data fetched for this place, else a rough value by the latitude. */
  /** How high a building reaches as set: its eaves and the top of its roof. */
  /** How Sunflow moves an awning by sun, wind and rain, and what it decided last. */
  _renderAwningControl(object, prop) {
    const control = object.control ?? {};
    const labels = {
      mode: t("Steuerung"), weather: t("Wetter-Entität"), wind_sensor: t("Windsensor"), rain_sensor: t("Regensensor"),
      wind_max_kmh: t("Einfahren ab Wind"), out_position: t("Ausfahren bis"),
    };
    const status = (this.awnings ?? []).find((entry) => entry.object === object.id);
    const reasons = {
      rain: t("Regen"), wind: t("Wind"), wind_calm: t("nach Wind noch abwarten"), manual: t("von Hand bewegt, Sunflow wartet"),
      sun: t("Sonne auf der Markise"), sun_wait: t("Sonne, noch abwarten"), no_sun: t("keine Sonne auf der Markise"),
      no_sun_wait: t("Sonne weg, noch abwarten"), unavailable: t("Markise nicht erreichbar"), no_wind: t("kein Windwert, deshalb nicht draußen"),
    };
    const reason = status ? reasons[status.reason] ?? status.reason : "";
    const fields = this._fields(resolve(this.schema, prop), control, "control.", (key) => key === "mode" || (control.mode ?? "off") !== "off", labels);
    return html`${fields}
      ${!object.entity ? html`<p class="warn-text">${t("Zuerst unter „Gerät und Energie“ die cover-Entität der Markise wählen.")}</p>` : nothing}
      ${status
        ? html`<p class="note">${status.target === null
            ? t("Zuletzt: bleibt bei {position} % – {reason}.", { position: status.position ?? "–", reason })
            : status.live
              ? t("Zuletzt: fährt auf {target} % – {reason}.", { target: status.target, reason })
              : t("Probelauf: würde auf {target} % fahren – {reason}.", { target: status.target, reason })}
            ${status.wind_kmh !== null ? t("Wind {kmh} km/h.", { kmh: status.wind_kmh }) : nothing}</p>`
        : nothing}
      <p>${t("Wind und Regen fahren die Markise immer ein, auch nach einem Handgriff. Nach der Sonne fährt sie aus, wenn die Sonne hoch genug vor ihr steht und scheint, und wieder ein, wenn sie weg ist – jeweils erst nach einigen Minuten. Im Probelauf sagt Sunflow nur, was es täte; bewegt wird sie nur mit „an“ und wenn Sunflow überhaupt steuert.")}</p>`;
  }

  _renderBuildingHeights(object) {
    const { eave, ridge } = buildingHeights(object);
    const shown = (value) => `${(Math.round(value * 100) / 100).toLocaleString(locale())} m`;
    return html`<p class="note">${(object.roof?.shape ?? "gable") === "flat"
      ? t("Dach in {eave}, Oberkante der Attika in {ridge} Höhe", { eave: shown(eave + 0.3), ridge: shown(ridge) })
      : t("Traufe in {eave}, First in {ridge} Höhe", { eave: shown(eave), ridge: shown(ridge) })}</p>`;
  }

  _usualYield(place) {
    if (!place) return "";
    const climate = this.climate;
    const here = climate && Math.abs(climate.latitude - place.latitude) < 0.02 && Math.abs(climate.longitude - place.longitude) < 0.02;
    // A grey hint, not a value: from the climate data, else roughly by the latitude
    return here
      ? t("{value} aus den Klimadaten", { value: Math.round(climate.optimal.yield) })
      : t("≈ {value} geschätzt", { value: usualYield(place.latitude) });
  }

  /** Climate data of the place from PVGIS: asked only when the user allows it, with what is sent told before. */
  _renderClimate(site, place) {
    const climate = this.climate;
    const when = climate ? new Date(climate.fetched).toLocaleDateString(locale(), { dateStyle: "medium" }) : null;
    // Fetched for another place (the property moved): the data no longer counts
    const moved = climate && place && (Math.abs(climate.latitude - place.latitude) >= 0.02 || Math.abs(climate.longitude - place.longitude) >= 0.02);
    return html`
      <h4>${t("Klimadaten des Standorts (PVGIS)")}</h4>
      ${climate
        ? html`<div class="orientation ${moved ? "warn" : ""}">
            ${t("Abgerufen am {date}: eine optimale Anlage ({tilt}° geneigt, Richtung {azimuth}°) liefert hier {yield} kWh je kWp im Jahr.", {
              date: when, tilt: Math.round(climate.optimal.tilt), azimuth: Math.round(climate.optimal.azimuth), yield: Math.round(climate.optimal.yield).toLocaleString(locale()),
            })}
            ${moved ? html`<br />${t("Der Standort wurde seither geändert – neu abrufen.")}` : nothing}
          </div>`
        : nothing}
      ${this.pvgis
        ? html`
            <button class="secondary wide" ?disabled=${this.fetching || !place} @click=${() => this._emit("climate-fetch")}>
              ${icon("sun", 16)}${this.fetching ? t("Rufe ab …") : climate ? t("Klimadaten neu abrufen") : t("Klimadaten abrufen")}</button>
            ${climate?.horizon?.length
              ? html`<button class="secondary wide" @click=${() => this._edit((scene) => { scene.horizon = climate.horizon.map(([direction, height]) => [direction, height]); })}>
                  ${icon("terrain", 16)}${t("Horizont aus den Klimadaten übernehmen")}</button>`
              : nothing}
            <button class="secondary wide" @click=${() => this._emit("climate-consent", { allowed: false })}>${t("Freigabe zurückziehen")}</button>`
        : html`<button class="secondary wide" ?disabled=${this.fetching || !place} @click=${() => this._emit("climate-fetch")}>
            ${icon("sun", 16)}${t("Freigeben und Klimadaten abrufen …")}</button>`}
      <p>${t("Statt des groben Werts nach dem Breitengrad: der Ertrag je kWp für jede deiner PV-Flächen aus langjährigen Satellitendaten, und der Horizont aus dem Geländemodell. Dafür fragt Sunflow den Dienst PVGIS der Europäischen Kommission – nur wenn du es freigibst, und nur auf deinen Klick. Gesendet werden der Standort, auf etwa einen Kilometer gerundet, sowie Neigung und Richtung jeder PV-Fläche.")}</p>
      ${climate ? html`<p>${t("Daten und Berechnungen auf Basis von PVGIS – © Europäische Union, Joint Research Centre.")}
        <a href=${climate.link} target="_blank" rel="noopener noreferrer">pvgis</a></p>` : nothing}`;
  }

  /** The far horizon: how high hills, woods or houses beyond the plot stand in each direction; below it the sun does not reach the modules. */
  _renderHorizon(site) {
    const points = site.horizon ?? [];
    const change = (mutate) => this._edit((scene) => {
      const list = (scene.horizon ?? []).map(([direction, height]) => [direction, height]);
      mutate(list);
      scene.horizon = list.sort((a, b) => a[0] - b[0]);
    });
    return html`
      <h4>${t("Horizont in der Ferne")}</h4>
      ${points.map(([direction, height], index) => html`<div class="part horizon">
        <label class="field"><span>${t("Richtung")}</span><span class="num"><input type="number" min="0" max="359" step="5" .value=${String(direction)}
          @change=${(event) => change((list) => { list[index][0] = Number(event.target.value); })} /><span class="unit">°</span></span></label>
        <label class="field"><span>${t("Höhe")}</span><span class="num"><input type="number" min="0" max="60" step="1" .value=${String(height)}
          @change=${(event) => change((list) => { list[index][1] = Number(event.target.value); })} /><span class="unit">°</span></span></label>
        <button class="icon-button small" aria-label=${t("Entfernen")} title=${t("Entfernen")} @click=${() => change((list) => list.splice(index, 1))}>${icon("close", 14)}</button>
      </div>`)}
      <button class="secondary wide" @click=${() => change((list) => list.push([180, 5]))}>${icon("plus", 16)}${t("Richtung hinzufügen")}</button>
      ${(this.planes ?? []).length
        ? html`<button class="secondary wide" @click=${() => this._emit("horizon-learn")}>${icon("terrain", 16)}${t("Horizont aus den Messwerten vorschlagen")}</button>
            ${this.horizonNote ? html`<p role="status">${this.horizonNote}</p>` : nothing}`
        : nothing}
      <p>${t("Berge, Wald oder Häuser außerhalb der Szene: je Himmelsrichtung (0 Nord, 90 Ost, 180 Süd), wie viele Grad sie über den Horizont ragen. Dazwischen wird gemittelt; steht die Sonne tiefer, zählt sie in der Verschattung als verdeckt.")}</p>`;
  }

  /** Where the sun stands there now (or at the moment chosen for the scene) and when it rises and sets that day: to check the place by eye. */
  _renderSun(place) {
    const moment = this.moment ?? new Date();
    const sun = sunPosition(moment, place.latitude, place.longitude);
    const { rise, set } = sunTimes(moment, place.latitude, place.longitude);
    return html`<div class="orientation">
      ${sun.elevation > 0
        ? t("Sonne um {time}: Richtung {azimuth}° ({wind}), {elevation}° über dem Horizont", {
          time: clock(moment), azimuth: Math.round(sun.azimuth), wind: WINDS[Math.round(sun.azimuth / 45) % 8], elevation: Math.round(sun.elevation),
        })
        : t("Sonne um {time}: unter dem Horizont", { time: clock(moment) })}
      ${rise && set ? html`<br />${t("Aufgang {rise} · Untergang {set}", { rise: clock(rise), set: clock(set) })}` : nothing}
    </div>`;
  }

  /** A scene from a file the user picked: its text goes to the owner, who checks it before anything changes. */
  async _import(event) {
    const [file] = event.target.files ?? [];
    event.target.value = "";
    if (file) this._emit("import", { text: await file.text() });
  }

  /** The plot seen from above with where north is: its back at the top faces the given compass direction. */
  _compass(north) {
    return html`<svg viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r="30" fill="var(--sf-subtle)" stroke="var(--sf-border-strong)" />
      <rect x="21" y="23" width="22" height="18" rx="2" fill="var(--sf-ok-bg)" stroke="var(--sf-ok)" />
      <g transform="rotate(${-north} 32 32)">
        <path d="M32 4 L37 15 L32 12.5 L27 15 Z" fill="var(--sf-error-text)" />
        <text x="32" y="22" text-anchor="middle" font-size="9" font-weight="700" fill="var(--sf-text)" transform="rotate(${north} 32 19)">N</text>
      </g>
    </svg>`;
  }

  _renderBorders(site) {
    return html`<h4>${t("Ränder (Hecke, Zaun, Mauer)")}</h4>
      ${SIDES.map(([side, label]) => html`<label class="field half ${EDGES[side] === this.activeBorder ? "active" : ""}" data-edge=${EDGES[side]}><span>${label}</span>
        <select @change=${(event) => this._set(`borders.${side}.style`, event.target.value)}>
          ${BORDERS.map((style) => html`<option value=${style} .selected=${style === (site.borders?.[side]?.style ?? (side === "front" ? "none" : "hedge"))}>${OPTIONS.style[style]}</option>`)}
        </select></label>`)}`;
  }

  _renderCorners(site) {
    return html`
      <label class="check"><input type="checkbox" .checked=${this.plotEdit} @change=${(event) => this._emit("plot-edit", { on: event.target.checked })} /> ${t("Ecken in der Szene ziehen")}</label>
      <h4>${t("Ecken (x, z in Metern) und der Rand bis zur nächsten Ecke")}</h4>
      ${site.outline.map((corner, index) => html`<div class="corner ${index === this.activeBorder ? "active" : ""}" data-edge=${index}>
        <span class="n">${index + 1}</span>
        <input type="number" step="0.25" aria-label=${t("x von Ecke {number}", { number: index + 1 })} .value=${String(corner.x)} @change=${(event) => this._set(`outline.${index}.x`, Number(event.target.value))} />
        <input type="number" step="0.25" aria-label=${t("z von Ecke {number}", { number: index + 1 })} .value=${String(corner.z)} @change=${(event) => this._set(`outline.${index}.z`, Number(event.target.value))} />
        <select aria-label=${t("Rand ab Ecke {number}", { number: index + 1 })} @change=${(event) => this._set(`outline.${index}.border`, event.target.value)}>
          ${BORDERS.map((style) => html`<option value=${style} .selected=${style === (corner.border ?? "hedge")}>${OPTIONS.style[style]}</option>`)}
        </select>
        <button class="icon-button small" ?disabled=${site.outline.length <= 3} title=${t("Ecke entfernen")} aria-label=${t("Ecke entfernen")}
          @click=${() => this._edit((scene) => scene.outline.splice(index, 1))}>${icon("close", 14)}</button>
      </div>`)}
      <p>${t("In der Szene: Ecken ziehen, das Plus auf einer Kante fügt eine Ecke ein, ein Doppelklick entfernt sie.")}</p>`;
  }

  /** Free terrain: the places where the ground's height is known, set in the scene or typed here. */
  _renderHeights(site) {
    const points = site.terrain?.points ?? [];
    const set = (index, key, value) => this._set(`terrain.points.${index}.${key}`, Number(value));
    return html`
      <h4>${t("Freies Gelände: Höhenpunkte")}</h4>
      <label class="check"><input type="checkbox" .checked=${this.terrainEdit} @change=${(event) => this._emit("terrain-edit", { on: event.target.checked })} /> ${t("Höhenpunkte in der Szene setzen")}</label>
      ${points.length
        ? html`<div class="corner head"><span></span><span>${t("links ↔ rechts")}</span><span>${t("hinten ↔ vorn")}</span><span>${t("Höhe (m)")}</span><span></span></div>`
        : nothing}
      ${points.map((point, index) => html`<div class="corner ${index === this.activeHeight ? "active" : ""}" data-height=${index}
        @click=${() => this._emit("height-active", { index })} @focusin=${() => this._emit("height-active", { index })}>
        <span class="n">${index + 1}</span>
        <input type="number" step="0.25" aria-label=${t("links ↔ rechts von Punkt {number}", { number: index + 1 })} .value=${String(point.x)} @change=${(event) => set(index, "x", event.target.value)} />
        <input type="number" step="0.25" aria-label=${t("hinten ↔ vorn von Punkt {number}", { number: index + 1 })} .value=${String(point.z)} @change=${(event) => set(index, "z", event.target.value)} />
        <input type="number" step="0.05" aria-label=${t("Höhe von Punkt {number}", { number: index + 1 })} .value=${String(point.height ?? 0)} @change=${(event) => set(index, "height", event.target.value)} />
        <button class="icon-button small" title=${t("Höhenpunkt entfernen")} aria-label=${t("Höhenpunkt entfernen")}
          @click=${(event) => { event.stopPropagation(); this._emit("height-active", { index: null }); this._edit((scene) => scene.terrain.points.splice(index, 1)); }}>${icon("close", 14)}</button>
      </div>`)}
      <button class="secondary wide" @click=${() => this._cornerHeights()}>${icon("outline", 16)}${t("Ecken des Grundstücks als Höhenpunkte")}</button>
      ${points.length
        ? html`<button class="secondary wide" @click=${() => this._edit((scene) => { scene.terrain.points = []; })}>${icon("trash", 16)}${t("Alle Höhenpunkte entfernen")}</button>`
        : nothing}
      <p>${t("Höhenpunkte sind Stellen, an denen du die Höhe des Bodens kennst (über dem Nullpunkt des Grundstücks). Der Boden geht durch alle Punkte und verläuft dazwischen weich. Ein oder zwei Punkte verschieben das gleichmäßige Gefälle, drei ergeben eine Ebene, mehr formen Kuppen und Mulden.")}</p>
      ${this._renderLines(site)}`;
  }

  /** Height lines and how the ground runs between what is known. */
  _renderLines(site) {
    const lines = site.terrain?.lines ?? [];
    const linear = lines.length > 0 || site.terrain?.form === "linear";
    return html`
      <h4>${t("Höhenlinien")}</h4>
      ${lines.map((line, index) => html`<div class="corner line">
        <span class="n">${index + 1}</span>
        <span class="note">${t("{count} Punkte", { count: line.points.length })} · ${(Math.round(lineLength(line.points) * 10) / 10).toLocaleString(locale())} m</span>
        <input type="number" step="0.05" aria-label=${t("Höhe von Linie {number}", { number: index + 1 })} .value=${String(line.height ?? 0)}
          @change=${(event) => this._set(`terrain.lines.${index}.height`, Number(event.target.value))} />
        <button class="icon-button small" title=${t("Höhenlinie entfernen")} aria-label=${t("Höhenlinie entfernen")}
          @click=${() => this._edit((scene) => scene.terrain.lines.splice(index, 1))}>${icon("close", 14)}</button>
      </div>`)}
      <p>${t("Höhenlinien zeichnest du in der Szene: oben „Linien“ wählen, dann Punkt für Punkt klicken. Entlang einer Linie hat der Boden ihre Höhe. Zwei Linien einen Meter auseinander mit verschiedener Höhe ergeben eine Rampe, drei (unten, oben, unten) einen Wall.")}</p>
      <label class="field">${t("Verlauf zwischen Punkten und Linien")}
        <select .value=${linear ? "linear" : "smooth"} ?disabled=${lines.length > 0} @change=${(event) => this._set("terrain.form", event.target.value)}>
          <option value="smooth">${t("weich (biegt sich weit um jeden Punkt)")}</option>
          <option value="linear">${t("geradlinig (gerade zwischen Nachbarn)")}</option>
        </select></label>
      ${lines.length ? html`<p class="note">${t("Mit Höhenlinien verläuft der Boden immer geradlinig.")}</p>` : nothing}`;
  }

  /** A height point at each corner of the plot that has none yet, at the ground's height there now. */
  _cornerHeights() {
    const taken = this.site.terrain?.points ?? [];
    const fresh = plotCorners(this.site)
      .filter((corner) => !taken.some((point) => Math.hypot(point.x - corner.x, point.z - corner.z) < 0.5))
      .map((corner) => ({ x: corner.x, z: corner.z, height: Math.round(heightAt(this.site, corner.x, corner.z) * 20) / 20 }));
    if (!fresh.length) return;
    this._edit((scene) => {
      scene.terrain = { ...(scene.terrain ?? {}), points: [...(scene.terrain?.points ?? []), ...fresh] };
    });
    this._emit("terrain-edit", { on: true });
  }

  /** From the rectangle to a free outline: its four corners with the borders of its sides, ready to drag. */
  _freeForm() {
    if ((this.site.outline?.length ?? 0) >= 3) return;
    this._edit((site) => {
      site.outline = plotCorners(site).map(({ x, z, border, border_height }) => ({ x, z, border, border_height }));
    });
    this._emit("plot-edit", { on: true });
  }

  /** Back to a rectangle: as wide and deep as the outline reaches. */
  _rectangle() {
    if ((this.site.outline?.length ?? 0) < 3) return;
    this._edit((site) => {
      const xs = site.outline.map((corner) => corner.x);
      const zs = site.outline.map((corner) => corner.z);
      site.width = Math.max(Math.round((Math.max(...xs) - Math.min(...xs)) * 4) / 4, 3);
      site.depth = Math.max(Math.round((Math.max(...zs) - Math.min(...zs)) * 4) / 4, 3);
      site.outline = [];
    });
    this._emit("plot-edit", { on: false });
  }

  /** All settings of the selected object (or of the scene) as JSON; the owner checks and applies them. */
  _renderJson(object) {
    const text = this._json ?? JSON.stringify(object ?? this._withoutObjects(), null, 2);
    return html`
      <textarea spellcheck="false" aria-label=${t("Erweitert (alle Einstellungen)")} .value=${text} @input=${(event) => { this._json = event.target.value; }}></textarea>
      ${this._jsonError ? html`<div class="orientation warn" role="alert" style="white-space: pre-line">${this._jsonError}</div>` : nothing}
      <button class="primary wide" ?disabled=${this._json === null} @click=${() => this._applyJson(object)}>${icon("check", 16)}${t("Übernehmen")}</button>
      <p>${t("Alle Einstellungen mit ihren Werten; was jede bedeutet, steht in der Beschreibung des Schemas (auch für einen Assistenten). Fehler zeigt Sunflow mit ihrer Stelle.")}</p>`;
  }

  _withoutObjects() {
    return Object.fromEntries(Object.entries(this.site ?? {}).filter(([key]) => key !== "objects"));
  }

  _applyJson(object) {
    let value;
    try {
      value = JSON.parse(this._json);
    } catch (err) {
      this._jsonError = t("Kein gültiges JSON: {error}", { error: err.message });
      return;
    }
    this._jsonError = null;
    // What was typed stays to be corrected until it is taken
    this._emit("json", { id: object?.id ?? null, value, taken: () => { this._json = null; }, refused: (error) => { this._jsonError = error; } });
  }
}

customElements.define("sf-site-inspector", SfSiteInspector);
