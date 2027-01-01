/**
 * A scene built as the page builds it, without a page: for tests of the light in it. three.js is loaded by those that ask for it only.
 */
const nothing = new Proxy(function none() {}, { get: (_, key) => (key === Symbol.toPrimitive ? () => 0 : nothing), apply: () => nothing, set: () => true });

/** The objects with everything around them, as lib/site/room-light.js and window-light.js take it. */
async function built(objects, more) {
  // Patterns are painted on canvases, which node does not have
  globalThis.document = { createElement: () => ({ width: 0, height: 0, getContext: () => nothing }) };
  const THREE = await import("../../frontend/vendor/three/three.module.js");
  const { buildGround, buildObject } = await import("../../frontend/src/lib/site/build.js");
  const look = { season: "summer", snow: false, snowPlanes: null, glass: new THREE.MeshBasicMaterial() };
  const rolled = (extension) => objects.filter((object) => object.kind === "awning").map((object) => {
    const group = buildObject({ ...object, extension }, look, site);
    group.userData.object = object;
    return group;
  });
  const site = { id: "main", north: 0, width: 30, depth: 24, ground: "lawn", objects, borders: {}, horizon: [], terrain: null, ...more };
  const groups = new Map(objects.map((object) => {
    const group = buildObject(object, look, site);
    group.userData.object = object;
    group.updateMatrixWorld(true);
    return [object.id, group];
  }));
  return { site, groups, ground: buildGround(site, look), location: { latitude: 50.1, longitude: 8.7 }, id: "h", awnings: { in: rolled(0), out: rolled(1) } };
}

export const roomLight = async (objects, more = {}) => (await import("../../frontend/src/lib/site/room-light.js")).roomLight({ ...await built(objects, more), shutters: more.shutters });
export const roomSun = async (objects, room, more = {}) => (await import("../../frontend/src/lib/site/room-light.js")).roomSun({ ...await built(objects, more), shutters: more.shutters }, 0, room);
export const windowLight = async (objects, more = {}) => (await import("../../frontend/src/lib/site/window-light.js")).windowLight(await built(objects, more));
/** Which parts of the ground have a hole at a place, and what a floor looked into needs open: {shafts, open}. */
export async function groundUnder(object, floor, [x, z]) {
  const { site } = await built([object], {});
  const THREE = await import("../../frontend/vendor/three/three.module.js");
  const { buildGround } = await import("../../frontend/src/lib/site/build.js");
  const { buildInterior } = await import("../../frontend/src/lib/site/interior.js");
  const { shafts } = buildInterior(object, floor).userData;
  const ground = buildGround(site, { season: "summer", snow: false }, shafts.map(([x0, z0, x1, z1]) => [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]));
  ground.updateMatrixWorld(true);
  return { shafts, open: !new THREE.Raycaster(new THREE.Vector3(x, 50, z), new THREE.Vector3(0, -1, 0)).intersectObject(ground, true).length };
}
/** How high the drawn roof is over places of a building, in metres above the ground. */
export async function roofOver(object, places) {
  const { groups } = await built([object], {});
  const THREE = await import("../../frontend/vendor/three/three.module.js");
  return places.map(([x, z]) => 50 - new THREE.Raycaster(new THREE.Vector3(x, 50, z), new THREE.Vector3(0, -1, 0)).intersectObject(groups.get(object.id), true)[0].distance);
}
/** Whether something on a ray so long from a place outside casts a shadow. */
export async function shadeOn(object, from, way, long) {
  const { groups } = await built([object], {});
  const THREE = await import("../../frontend/vendor/three/three.module.js");
  return new THREE.Raycaster(new THREE.Vector3(...from), new THREE.Vector3(...way), 0, long).intersectObject(groups.get(object.id), true).some(({ object: mesh }) => mesh.castShadow);
}
/** Whether what one looks into lets a ray through at a place, from so far outside the building inwards: the walls of an attic end under its roof. */
export async function wallAt(object, floor, from, way) {
  const THREE = await import("../../frontend/vendor/three/three.module.js");
  await built([object], {});
  const { buildInterior } = await import("../../frontend/src/lib/site/interior.js");
  const inner = buildInterior(object, floor);
  inner.updateMatrixWorld(true);
  return new THREE.Raycaster(new THREE.Vector3(...from), new THREE.Vector3(...way), 0, 1).intersectObject(inner, true).some(({ object: mesh }) => mesh.castShadow);
}
export const times = () => import("../../frontend/src/lib/site/room-light.js");
export const windows = () => import("../../frontend/src/lib/site/window-light.js");
export const wells = () => import("../../frontend/src/lib/site/well-light.js");
/** What of an object a click meets on rays at it: each {at: {type, wing, index…} or null, marked: how many meshes are marked for it, listed: whether its settings are found}. */
export async function partsOn(object, rays) {
  const { groups } = await built([object], {});
  const THREE = await import("../../frontend/vendor/three/three.module.js");
  const { partAt, partList, partMeshes } = await import("../../frontend/src/lib/site/parts.js");
  const group = groups.get(object.id);
  return rays.map(([from, way]) => {
    const at = partAt(new THREE.Raycaster(new THREE.Vector3(...from), new THREE.Vector3(...way).normalize()).intersectObject(group, true)[0]);
    return { at, marked: at ? partMeshes(group, at).length : 0, listed: Boolean(at && partList(object, at)[at.index]) };
  });
}
/** A floor looked into from the front: how many of its pieces are cut low from a side, with full walls and from above, and the rooms' sizes. */
export async function insideViews(object, floor) {
  await built([object], {});
  const { buildInterior } = await import("../../frontend/src/lib/site/interior.js");
  const inner = buildInterior(object, floor);
  const cut = (...how) => {
    inner.userData.turn(...how);
    let count = 0;
    inner.traverse((mesh) => { if (mesh.material?.clippingPlanes?.length) count++; });
    return count;
  };
  return { low: cut([0, 1]), full: cut([0, 1], true), above: cut(null), aboveFull: cut(null, true), sizes: inner.userData.labels.map(({ size }) => size) };
}
