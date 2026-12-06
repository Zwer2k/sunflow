/**
 * Light or dark as Home Assistant shows it: its theme can differ from the system setting (a dark
 * theme on a light system, or switching with the sun), and the App in its panel must not clash.
 * A browser may choose its own instead ("light" or "dark"); "auto" follows Home Assistant.
 */

const CHECK_MS = 5000;
const KEY = "sunflow.theme";
const CHOICES = ["auto", "light", "dark"];

/** The scheme chosen in this browser: "auto", "light" or "dark". */
export function themeChoice() {
  try {
    const stored = localStorage.getItem(KEY);
    return CHOICES.includes(stored) ? stored : "auto";
  } catch {
    return "auto";
  }
}

function hostDark() {
  try {
    // The panel page is same-origin under ingress; opened on its own there is no parent to ask
    return window.parent !== window ? window.parent.document.querySelector("home-assistant")?.hass?.themes?.darkMode : undefined;
  } catch {
    return undefined;
  }
}

function apply() {
  const choice = themeChoice();
  const dark = choice === "auto" ? hostDark() : choice === "dark";
  const root = document.documentElement;
  if (dark === undefined || dark === null) delete root.dataset.theme;
  else root.dataset.theme = dark ? "dark" : "light";
}

export function setThemeChoice(choice) {
  try {
    if (choice === "auto") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, choice);
  } catch {
    // Not remembered: the scheme keeps following Home Assistant
  }
  apply();
  window.dispatchEvent(new CustomEvent("sf-theme", { detail: { choice: themeChoice() } }));
}

export function followHostTheme() {
  apply();
  setInterval(apply, CHECK_MS);
}
