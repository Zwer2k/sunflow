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

export const roomLight = async (objects, more = {}) => (await import("../../frontend/src/lib/site/room-light.js")).roomLight(await built(objects, more));
export const roomSun = async (objects, room, more = {}) => (await import("../../frontend/src/lib/site/room-light.js")).roomSun(await built(objects, more), 0, room);
export const windowLight = async (objects, more = {}) => (await import("../../frontend/src/lib/site/window-light.js")).windowLight(await built(objects, more));
export const times = () => import("../../frontend/src/lib/site/room-light.js");
export const windows = () => import("../../frontend/src/lib/site/window-light.js");
