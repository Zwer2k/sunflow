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

/**
 * The scene proposed for the planes of the forecast and the devices of the live view; for a further
 * property only what the others (used) do not show yet.
 */
export function proposeSite(allPlanes, allLive, used = { planes: new Set(), devices: new Set() }) {
  const planes = allPlanes.filter((plane) => !used.planes.has(plane.key));
  const live = {
    batteries: (allLive?.batteries ?? []).filter((battery) => !used.devices.has(battery.device_id)),
    consumers: (allLive?.consumers ?? []).filter((consumer) => !used.devices.has(consumer.device_id)),
  };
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

/** A new object from the settings it starts with, at a place; everything else takes the model's defaults. */
export function newObject(settings, x = 0, z = 0) {
  return { ...structuredClone(settings), id: id(settings.kind), x, z };
}

/** A copy of an object beside it, with its own id. */
export function duplicate(object) {
  const copy = { ...structuredClone(object), id: id(object.kind), x: (object.x ?? 0) + 1.5, z: (object.z ?? 0) + 1.5 };
  // Only one building is where the lines meet
  if (copy.hub) copy.hub = false;
  return copy;
}

/** An id for a further property from its name, unlike the ones there are. */
export function sceneId(name, taken) {
  const base = name.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 30) || "plot";
  let candidate = base;
  for (let count = 2; taken.includes(candidate); count++) candidate = `${base}-${count}`;
  return candidate;
}
