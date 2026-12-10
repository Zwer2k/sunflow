/**
 * A first property scene from what Sunflow knows: the roof planes (direction, tilt and capacity from
 * the forecast, the optimizers on their strings) by inverter, the batteries, the wallboxes and the
 * consumers. A starting point to edit; the format is the backend's (config/site.py).
 */
import { t } from "../i18n.js";

const MODULE_WP = 425;
const angle = (a, b) => Math.abs(((a - b + 540) % 360) - 180);
let counter = 0;
const id = (kind) => `${kind}-${Date.now().toString(36)}-${(counter++).toString(36)}`;

/**
 * The array for a plane on a surface: as many modules as optimizers on its strings (each string's
 * share in order), else its capacity over a module's power, else as many as fit.
 */
export function arrayFor(plane, surface) {
  const optimizers = plane.optimizers ?? {};
  const strings = (plane.strings ?? []).map((string) => ({ string, count: optimizers[string]?.length ?? null }));
  const counted = strings.every((part) => part.count);
  const count = counted && strings.length ? strings.reduce((sum, part) => sum + part.count, 0)
    : plane.capacity_kw ? Math.round((plane.capacity_kw * 1000) / MODULE_WP) : null;
  const order = strings.flatMap((part) => optimizers[part.string] ?? []);
  return {
    surface, plane: plane.key, count,
    // The last string takes the rest: one string needs no count at all
    strings: strings.map((part, index) => (index === strings.length - 1 ? { string: part.string } : part)),
    optimizers: Object.fromEntries(order.map((optimizer, index) => [index, optimizer])),
  };
}

/** Roof and PV of the house from the planes on one inverter: the gable's front facing nearest to south. */
function houseRoof(planes) {
  const sorted = [...planes].sort((p, q) => angle(p.azimuth ?? 180, 180) - angle(q.azimuth ?? 180, 180));
  const front = sorted[0];
  const back = sorted.slice(1).find((p) => p.azimuth !== undefined && front?.azimuth !== undefined && angle(p.azimuth, front.azimuth) > 120);
  if (front && back) {
    return {
      north: (front.azimuth ?? 180) - 180,
      roof: { shape: "gable", pitch_front: front.tilt ?? 30, pitch_back: back.tilt ?? 30 },
      pv: [arrayFor(front, "roof_front"), arrayFor(back, "roof_back")],
    };
  }
  if (front) {
    return { north: (front.azimuth ?? 180) - 180, roof: { shape: "shed", pitch_front: front.tilt ?? 25 }, pv: [arrayFor(front, "roof_front")] };
  }
  return { north: 0, roof: { shape: "gable", pitch_front: 35 }, pv: [] };
}

/** The scene proposed for the planes of the forecast and the devices of the live view. */
export function proposeSite(planes, live) {
  const byDevice = new Map();
  for (const plane of planes) {
    if (!byDevice.has(plane.device_id)) byDevice.set(plane.device_id, []);
    byDevice.get(plane.device_id).push(plane);
  }
  // The house carries the inverter with the most planes; the batteries' inverter breaks a tie
  const batteryIds = new Set((live?.batteries ?? []).map((b) => b.device_id));
  const groups = [...byDevice.entries()].sort(
    ([a, p], [b, q]) => q.length - p.length || Number(batteryIds.has(b)) - Number(batteryIds.has(a)),
  );
  const [houseGroup, ...others] = groups;
  const house = houseRoof(houseGroup?.[1] ?? []);
  const north = ((house.north % 360) + 360) % 360;
  const objects = [
    { id: id("house"), kind: "building", name: t("Haus"), x: -5, z: -1, width: 11, depth: 9, floors: 2, roof: house.roof, pv: house.pv, hub: true },
  ];
  others.forEach(([, group], index) => {
    const plane = group[0];
    const facing = ((plane.azimuth ?? 180) - north + 360) % 360;
    objects.push({
      id: id("carport"), kind: "carport", name: plane.name, x: 7.5, z: 1 + index * 7, width: 6, depth: 5.5,
      // The low side of the roof towards where the plane faces, in quarter turns
      rotation: Math.round((facing - 180) / 90) * 90,
      height: 2.6, pitch: plane.tilt ?? 5, pv: [arrayFor(plane, "roof_front")],
    });
  });
  const shelter = objects.find((o) => o.kind === "carport");
  const vehicles = (live?.consumers ?? []).filter((c) => c.kind === "vehicle");
  if (vehicles.length && !shelter) {
    objects.push({ id: id("garage"), kind: "garage", name: t("Garage"), x: 7.5, z: 1, width: 6.5, depth: 6.5, doors: Math.min(vehicles.length, 2) });
  }
  const parking = shelter ?? objects.at(-1);
  vehicles.forEach((consumer, index) => {
    objects.push({
      id: id("wallbox"), kind: "wallbox", name: consumer.name,
      x: parking.x - parking.width / 2 + 0.6 + index * 3, z: parking.z - parking.depth / 2 + 0.4, device: consumer.device_id,
    });
  });
  (live?.batteries ?? []).forEach((battery, index) => {
    objects.push({ id: id("battery"), kind: "battery", name: battery.name, x: 1.2, z: -3 + index * 1.2, device: battery.device_id });
  });
  objects.push({ id: id("grid"), kind: "grid", name: t("Netz"), x: 12, z: 10.2 });
  (live?.consumers ?? []).filter((c) => c.kind !== "vehicle").forEach((consumer, index) => {
    objects.push({
      id: id("consumer"), kind: "consumer", name: consumer.name, x: -9 + index * 2.2, z: 5,
      figure: consumer.kind === "heater" ? "tank" : "box", device: consumer.device_id,
    });
  });
  objects.push(
    { id: id("path"), kind: "path", x: -5, z: 7.4, width: 1.6, depth: 7.8 },
    { id: id("path"), kind: "path", x: 7.5, z: 8.8, width: 5, depth: 5 },
    { id: id("tree"), kind: "tree", x: -12.5, z: -8.5, type: "deciduous", height: 8, crown_diameter: 5 },
    { id: id("tree"), kind: "tree", x: 12.5, z: -8.5, type: "conifer", height: 9, crown_diameter: 4 },
    { id: id("tree"), kind: "tree", x: 1.5, z: 8.5, type: "deciduous", height: 6, crown_diameter: 3.5 },
  );
  return { version: 2, north, width: 30, depth: 24, objects };
}

/** A new object of a kind at a place; everything else takes the model's defaults. */
export function newObject(kind, x = 0, z = 0) {
  const object = { id: id(kind), kind, x, z };
  if (kind === "fence") object.style = "wood";
  return object;
}

/** Ready-made objects to start from: common houses, a garage, a garden shed, a neighbour's house. */
export const TEMPLATES = [
  { key: "house_gable", label: t("Einfamilienhaus, Satteldach"), object: { kind: "building", width: 10, depth: 8.5, floors: 2, roof: { shape: "gable", pitch_front: 38 } } },
  {
    key: "house_dormers", label: t("Haus mit Gauben"),
    object: {
      kind: "building", width: 11, depth: 9, floors: 1, roof: { shape: "gable", pitch_front: 45 }, chimney: false,
      roof_parts: [
        { type: "dormer", surface: "roof_back", offset: -2.5, width: 2.6, height: 1.5 },
        { type: "dormer", surface: "roof_back", offset: 2.5, width: 2.6, height: 1.5 },
        { type: "chimney", surface: "roof_front", offset: 3, offset_up: 4, width: 0.6, height: 1 },
      ],
    },
  },
  { key: "villa", label: t("Stadtvilla, Walmdach"), object: { kind: "building", width: 11, depth: 11, floors: 2, roof: { shape: "hip", pitch_front: 22 } } },
  { key: "bungalow", label: t("Bungalow, Flachdach"), object: { kind: "building", width: 14, depth: 10, floors: 1, chimney: false, roof: { shape: "flat", pitch_front: 0, material: "gravel" } } },
  {
    key: "house_l", label: t("Winkelhaus (L-Form)"),
    object: {
      kind: "building", width: 10, depth: 8, floors: 1, roof: { shape: "gable", pitch_front: 40 },
      wings: [{ side: "right", offset: 1.5, width: 5, depth: 5, floors: 1, roof: { shape: "gable", ridge: "depth", pitch_front: 40 } }],
    },
  },
  { key: "garage_double", label: t("Doppelgarage"), object: { kind: "garage", width: 6.5, depth: 6, doors: 2 } },
  {
    key: "shed", label: t("Gartenhaus"),
    object: {
      kind: "building", name: t("Gartenhaus"), width: 3, depth: 2.5, floors: 1, floor_height: 2.2, plinth: 0.1, chimney: false, windows: "none",
      wall_material: "wood", wall_color: "#8a6a4a", roof: { shape: "shed", pitch_front: 10, material: "bitumen", color: "#3b3f45" },
      openings: [{ facade: "front", type: "door", width: 0.9, height: 1.9 }],
    },
  },
  { key: "neighbour", label: t("Nachbarhaus"), object: { kind: "obstacle", shape: "house", width: 10, depth: 9, height: 6 } },
];

/** A new object from a template, at a place. */
export function fromTemplate(key, x = 0, z = 0) {
  const template = TEMPLATES.find((entry) => entry.key === key);
  return { ...structuredClone(template.object), id: id(template.object.kind), x, z };
}

/** Looks of walls and roof applied in one go: colour and material. */
export const STYLES = [
  { key: "modern", label: t("Modern (weiß, Blechdach)"), wall: ["#eceae6", "plaster"], roof: ["#3b3f45", "metal"] },
  { key: "classic", label: t("Klassisch (Putz, rote Ziegel)"), wall: ["#e6d9c2", "plaster"], roof: ["#9c4a32", "tiles"] },
  { key: "brick", label: t("Klinker, Schiefer"), wall: ["#9b4f35", "brick"], roof: ["#3e4247", "slate"] },
  { key: "nordic", label: t("Schwedenhaus (rotes Holz)"), wall: ["#8e2f25", "wood"], roof: ["#2e3236", "metal"] },
  { key: "country", label: t("Landhaus (Holz, braune Ziegel)"), wall: ["#a07a52", "wood"], roof: ["#6b4a3a", "tiles"] },
  { key: "concrete", label: t("Sichtbeton, Gründach"), wall: ["#a9abab", "concrete"], roof: ["#5d7a45", "green"] },
];

/** Apply a style to a building or garage (and its wings); a flat roof keeps its roofing. */
export function applyStyle(object, key) {
  const style = STYLES.find((entry) => entry.key === key);
  [object.wall_color, object.wall_material] = style.wall;
  object.roof ??= {};
  object.roof.color = style.roof[0];
  if (object.roof.shape !== "flat" || style.roof[1] === "green") object.roof.material = style.roof[1];
  for (const wing of object.wings ?? []) {
    wing.wall_color = null;
    wing.roof ??= {};
    wing.roof.color = style.roof[0];
    if (wing.roof.shape !== "flat" || style.roof[1] === "green") wing.roof.material = style.roof[1];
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
