/**
 * Where the menus stand on wider screens: the main menu ("menu") at the top or on the left, the menu of a
 * page's areas ("submenu") at the top or on the left. Both at the top: the areas open as a menu below the page's
 * entry in the bar ("top") stand as a second row in one frame with it ("row") or as a bar of their own above the page
 * ("tabs"; with the main menu on the left all three are this bar). Both on the left: they open below the page's entry in the column of the main
 * menu. A phone has the main menu at the bottom and the areas as a row at the top.
 *
 * The configuration holds the choice for every browser (config.display.menu, .submenu); a browser may keep
 * its own instead, which then wins. The column on the left can be narrowed to its icons ("collapsed"), per
 * browser. Changes are announced with the window event "sf-layout".
 */

const KEY = "sunflow.menu";
const COLLAPSED_KEY = "sunflow.menu.collapsed";
export const PLACES = ["top", "left"];
const SUBMENU_PLACES = ["top", "row", "tabs", "left"];
const DEFAULT = { menu: "top", submenu: "left" };

let configured = { ...DEFAULT };

function valid(choice) {
  if (!choice || typeof choice !== "object") return null;
  const menu = PLACES.includes(choice.menu) ? choice.menu : null;
  const submenu = SUBMENU_PLACES.includes(choice.submenu) ? choice.submenu : null;
  return menu && submenu ? { menu, submenu } : null;
}

function read(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Not remembered: the configured choice stays
  }
}

function announce() {
  window.dispatchEvent(new CustomEvent("sf-layout", { detail: { ...menuChoice(), own: ownMenu() !== null, collapsed: collapsed() } }));
}

/** The places this browser keeps for itself ({menu, submenu}), null when it follows the configuration. */
export function ownMenu() {
  try {
    return valid(JSON.parse(read(KEY)));
  } catch {
    return null;
  }
}

/** The places in force here: this browser's own, else the configured ones. */
export function menuChoice() {
  return ownMenu() ?? configured;
}

/** The places of the configuration (loaded with it, or just saved). */
export function setConfiguredMenu(display) {
  configured = valid({ menu: display?.menu, submenu: display?.submenu }) ?? { ...DEFAULT };
  announce();
}

/** Keep places for this browser only; null follows the configuration again. */
export function setOwnMenu(choice) {
  const own = valid(choice);
  write(KEY, own ? JSON.stringify(own) : null);
  announce();
}

/** Whether the column of the main menu shows its icons only (this browser). */
export function collapsed() {
  return read(COLLAPSED_KEY) === "1";
}

export function setCollapsed(on) {
  write(COLLAPSED_KEY, on ? "1" : null);
  announce();
}
