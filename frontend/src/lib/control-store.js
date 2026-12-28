/**
 * What the control cards share: the control data (api.control), whether Sunflow controls (api.takeover),
 * a change being made and the last error. Loaded while at least one card listens, every REFRESH_MS;
 * after a change once more when the background replan is done. One load serves every card on a page.
 */
import { api } from "./api.js";
import { poll } from "./poll.js";
import { t } from "./i18n.js";

const REFRESH_MS = 30 * 1000;
// The plan is recomputed in the background after a change
const REPLAN_DELAY_MS = 2500;

let state = { data: null, takeover: null, error: null, busy: false };
const listeners = new Set();
let stopPolling = null;
let replanTimer = null;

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
      clearTimeout(replanTimer);
    }
  };
}

export async function load() {
  try {
    const [data, takeover] = await Promise.all([api.control(), api.takeover()]);
    set({ data, takeover, error: null });
  } catch (err) {
    set({ error: t("Steuerung nicht verfügbar: {error}", { error: err.message }) });
  }
}

/** Make a change (an API call), then show its result and, a moment later, the windows of the new plan. */
export async function apply(action) {
  set({ busy: true });
  try {
    await action();
    set({ error: null });
    await load();
    clearTimeout(replanTimer);
    replanTimer = setTimeout(load, REPLAN_DELAY_MS);
  } catch (err) {
    set({ error: t("Änderung fehlgeschlagen: {error}", { error: err.message }) });
  } finally {
    set({ busy: false });
  }
}

/** The takeover as the API answered a change of it; busy while it is being switched. */
export function setTakeover(takeover) {
  set({ takeover });
}

export function setBusy(busy) {
  set({ busy });
}

export function setError(error) {
  set({ error });
}
