import { api } from "./api.js";

let state = null;

/** Whether the device catalog is switched on, may be asked and where it is: {enabled, allowed, url, default_url, available}; loaded once per page. */
export function catalogState() {
  state ??= api.deviceCatalog().catch((err) => {
    state = null;
    throw err;
  });
  return state;
}

/** Change the hidden switch, the permission or the address; everything asking for the state later gets the new one. */
export async function changeCatalog(changes) {
  const { enabled, allowed, url } = await catalogState();
  const changed = await api.setDeviceCatalog({ enabled, allowed, url, ...changes });
  state = Promise.resolve(changed);
  return changed;
}
