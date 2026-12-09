/**
 * A first property scene from what Sunflow knows: the roof planes (direction and tilt from the
 * forecast) by inverter, the batteries, the wallboxes and the consumers. A starting point to edit.
 */
import { t } from "../i18n.js";

const angle = (a, b) => Math.abs(((a - b + 540) % 360) - 180);
let counter = 0;
const id = (kind) => `${kind}-${Date.now().toString(36)}-${(counter++).toString(36)}`;

/** Roof planes on one inverter: the gable's front (a) facing nearest to south, the back (b) the opposite one. */
function houseRoof(planes) {
  const sorted = [...planes].sort((p, q) => angle(p.azimuth ?? 180, 180) - angle(q.azimuth ?? 180, 180));
  const front = sorted[0];
  const back = sorted.slice(1).find((p) => p.azimuth !== undefined && front.azimuth !== undefined && angle(p.azimuth, front.azimuth) > 120);
  if (front && back) {
    return { north: (front.azimuth ?? 180) - 180, roof: "gable", props: { pitch_a: front.tilt ?? 30, pitch_b: back.tilt ?? 30 }, planes: { a: front.key, b: back.key } };
  }
  if (front) {
    return { north: (front.azimuth ?? 180) - 180, roof: "shed", props: { pitch_a: front.tilt ?? 25 }, planes: { a: front.key } };
  }
  return { north: 0, roof: "gable", props: { pitch_a: 35, pitch_b: 35 }, planes: {} };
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
  const roof = houseRoof(houseGroup?.[1] ?? []);
  const objects = [
    {
      id: id("house"), kind: "building", name: t("Haus"), x: -5, z: -1, width: 11, depth: 9, rotation: 0,
      props: { floors: 2, roof: roof.roof, ...roof.props, hub: true },
      bind: { planes: roof.planes },
    },
  ];
  // Further inverters: a carport each, its roof facing as its plane does
  others.forEach(([, group], index) => {
    const plane = group[0];
    const facing = ((plane.azimuth ?? 180) - roof.north + 360) % 360;
    objects.push({
      id: id("carport"), kind: "carport", name: plane.name, x: 7.5, z: 1 + index * 7, width: 6, depth: 5.5,
      // The low side of the roof towards where the plane faces, in quarter turns
      rotation: Math.round((facing - 180) / 90) * 90,
      props: { height: 2.6, pitch_a: plane.tilt ?? 5 },
      bind: { planes: { a: plane.key } },
    });
  });
  const shelter = objects.find((o) => o.kind === "carport");
  const vehicles = (live?.consumers ?? []).filter((c) => c.kind === "vehicle");
  if (vehicles.length && !shelter) {
    objects.push({
      id: id("garage"), kind: "garage", name: t("Garage"), x: 7.5, z: 1, width: 6.5, depth: 6.5, rotation: 0,
      props: { doors: Math.min(vehicles.length, 2), roof: "flat" }, bind: {},
    });
  }
  const parking = shelter ?? objects.at(-1);
  vehicles.forEach((consumer, index) => {
    objects.push({
      id: id("wallbox"), kind: "wallbox", name: consumer.name,
      x: parking.x - parking.width / 2 + 0.6 + index * 3, z: parking.z - parking.depth / 2 + 0.4, width: 0.5, depth: 0.3, rotation: 0,
      props: {}, bind: { device: consumer.device_id },
    });
  });
  (live?.batteries ?? []).forEach((battery, index) => {
    objects.push({
      id: id("battery"), kind: "battery", name: battery.name, x: 1.2, z: -3 + index * 1.2, width: 0.8, depth: 0.5, rotation: 0,
      props: {}, bind: { device: battery.device_id },
    });
  });
  objects.push({ id: id("grid"), kind: "grid", name: t("Netz"), x: 12, z: 10.2, width: 0.5, depth: 0.35, rotation: 0, props: {}, bind: { grid: true } });
  (live?.consumers ?? []).filter((c) => c.kind !== "vehicle").forEach((consumer, index) => {
    objects.push({
      id: id("consumer"), kind: "consumer", name: consumer.name, x: -9 + index * 2.2, z: 5, width: 0.8, depth: 0.8, rotation: 0,
      props: { figure: consumer.kind === "heater" ? "tank" : "box" }, bind: { device: consumer.device_id },
    });
  });
  objects.push(
    { id: id("path"), kind: "path", name: null, x: -5, z: 7.4, width: 1.6, depth: 7.8, rotation: 0, props: {}, bind: {} },
    { id: id("path"), kind: "path", name: null, x: 7.5, z: 8.8, width: 5, depth: 5, rotation: 0, props: {}, bind: {} },
    { id: id("tree"), kind: "tree", name: null, x: -12.5, z: -8.5, width: 3, depth: 3, rotation: 0, props: { type: "deciduous" }, bind: {} },
    { id: id("tree"), kind: "tree", name: null, x: 12.5, z: -8.5, width: 3, depth: 3, rotation: 0, props: { type: "conifer" }, bind: {} },
    { id: id("tree"), kind: "tree", name: null, x: 1.5, z: 8.5, width: 2.5, depth: 2.5, rotation: 0, props: { type: "deciduous" }, bind: {} },
  );
  return { north: ((roof.north % 360) + 360) % 360, width: 30, depth: 24, objects };
}

/** A new object of a kind, at a place, with sizes that suit it. */
export function newObject(kind, x = 0, z = 0) {
  const base = { id: id(kind), kind, name: null, x, z, rotation: 0, props: {}, bind: {} };
  const sizes = {
    building: { width: 10, depth: 8, props: { floors: 2, roof: "gable", pitch_a: 35, pitch_b: 35 } },
    garage: { width: 6.5, depth: 6.5, props: { doors: 2, roof: "flat" } },
    carport: { width: 6, depth: 5.5, props: { height: 2.6, pitch_a: 5 } },
    battery: { width: 0.8, depth: 0.5 },
    grid: { width: 0.5, depth: 0.35, bind: { grid: true } },
    wallbox: { width: 0.5, depth: 0.3 },
    tree: { width: 3, depth: 3, props: { type: "deciduous" } },
    path: { width: 2, depth: 6 },
    consumer: { width: 0.8, depth: 0.8, props: { figure: "box" } },
  }[kind];
  return { ...base, width: sizes.width, depth: sizes.depth, props: sizes.props ?? {}, bind: sizes.bind ?? {} };
}
