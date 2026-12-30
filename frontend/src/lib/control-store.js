/**
 * What the control cards share: the control data (api.control), whether Sunflow controls (api.takeover),
 * a change being made and the last error. Loaded while at least one card listens, every REFRESH_MS; after a
 * change more often, until it is planned and carried out. One load serves every card on a page.
 */
import { api } from "./api.js";
import { poll } from "./poll.js";
import { t } from "./i18n.js";

const REFRESH_MS = 30 * 1000;
const PENDING_MS = 1500;

let state = { data: null, takeover: null, error: null, busy: false };
const listeners = new Set();
let stopPolling = null;
let pendingTimer = null;

function set(changes) {
  state = { ...state, ...changes };
  for (const listener of listeners) listener(state);
}

/** Listen to the shared state (called at once and on every change); returns the function that stops it. */
export function subscribe(listener) {
  listeners.add(listener);
  listener(state);
  if (listeners.size === 1) {
    load();
    stopPolling = poll(load, REFRESH_MS);
  }
  return () => {
    listeners.delete(listener);
    if (!listeners.size) {
      stopPolling?.();
      stopPolling = null;
      clearTimeout(pendingTimer);
    }
  };
}

export async function load() {
  try {
    const [data, takeover] = await Promise.all([api.control(), api.takeover()]);
    // Once more when it is done: the two answers are not from the same moment
    const again = data.pending || state.data?.pending;
    set({ data, takeover, error: null });
    clearTimeout(pendingTimer);
    if (again && listeners.size) pendingTimer = setTimeout(load, PENDING_MS);
  } catch (err) {
    set({ error: t("Steuerung nicht verfügbar: {error}", { error: err.message }) });
  }
}

/** Make a change (an API call) and show what comes of it; returns whether it was made. */
export async function apply(action) {
  set({ busy: true });
  try {
    await action();
    set({ error: null });
    await load();
    return true;
  } catch (err) {
    set({ error: t("Änderung fehlgeschlagen: {error}", { error: err.message }) });
    return false;
  } finally {
    set({ busy: false });
  }
}
