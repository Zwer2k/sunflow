/**
 * The open page in the address (#/plan, #/setup/devices, #/setup/devices/<device>): a reload stays where it was, the
 * browser's back button works and a page can be linked. Inside Home Assistant the hash belongs
 * to the App's own frame, so it does not touch Home Assistant's address.
 */

/** {view, step, item} of the address (item: e.g. one device in the settings' devices); null where missing. */
export function currentRoute() {
  const [view, step, item] = window.location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  return { view: view || null, step: step || null, item: item || null };
}

function hashOf({ view, step, item }) {
  return `#/${[view, step, step ? item : null].filter(Boolean).map(encodeURIComponent).join("/")}`;
}

/** Put the page into the address; replace: without a new entry for the back button. */
export function setRoute(route, { replace = false } = {}) {
  const hash = hashOf(route);
  if (hash === window.location.hash) return;
  try {
    if (replace) window.history.replaceState(window.history.state, "", hash);
    else window.history.pushState(window.history.state, "", hash);
  } catch {
    // Previews without a history: the App works, only the address stays
  }
}

/** Call fn with the route when the user goes back or forward or edits the address. Returns a function that stops it. */
export function onRoute(fn) {
  const handler = () => fn(currentRoute());
  // Fires for the back button as well as for a changed hash
  window.addEventListener("popstate", handler);
  return () => window.removeEventListener("popstate", handler);
}
