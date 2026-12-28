/**
 * Switches in the menu bar: explanations (elements with class "help") and recommendations
 * (class "suggestion") shown or hidden in every view at once. Each browser remembers its own.
 * A hidden explanation leaves a small "?" that shows it on a tap: at its place, or with "column" in
 * the column of explanations at the right (window event "sf-help" with its title and texts). An
 * explanation with its own links, buttons or choices always opens at its place.
 *
 * Every component adopts `toggleSheet`; changing it reaches all shadow roots without a render.
 */

const KEYS = { help: "sunflow.display.help", suggestions: "sunflow.display.suggestions", column: "sunflow.display.helpColumn" };

export const toggleSheet = new CSSStyleSheet();

function stored(key, fallback = true) {
  try {
    const value = localStorage.getItem(KEYS[key]);
    return value === null ? fallback : value !== "off";
  } catch {
    return fallback;
  }
}

const state = { help: stored("help"), suggestions: stored("suggestions"), column: stored("column", false) };

// What counts as a heading: real headings, a settings card's title and a fieldset's legend
const HEADING = "h1, h2, h3, h4, .device-title, legend";
// A row holding a heading next to buttons (a page's title next to its switches)
const HEAD_ROW = ".section-head, .card-head, .title-row";
// A checkbox's label: its explanation is the paragraph right after it
const CHECK = 'label:has(> input[type="checkbox"])';
// Explanations of a card that belong to no input field
const CARD_HELP = ".help:not(.field .help)";

// The "?" placed after a heading, title or label
const MARK = `
    content: "?"; display: inline-flex; align-items: center; justify-content: center; box-sizing: border-box;
    width: 16px; height: 16px; margin-left: 8px; border: 1px solid currentColor; border-radius: 50%;
    font-size: 11px; line-height: 1; font-weight: 600; color: var(--sf-muted); vertical-align: middle; cursor: help;`;

// Hidden explanations shrink to a small "?" at their place; a click shows that one ("help-open")
const HELP_HIDDEN = `
  .help:not(.help-open) { font-size: 0 !important; line-height: 0 !important; cursor: help; }
  .help:not(.help-open) > * { display: none !important; }
  .help:not(.help-open)::before {
    content: "?"; display: inline-flex; align-items: center; justify-content: center; box-sizing: border-box;
    width: 16px; height: 16px; border: 1px solid currentColor; border-radius: 50%;
    font-size: 11px; line-height: 1; font-weight: 600; color: var(--sf-muted); vertical-align: middle;
  }
  .help.help-open { cursor: help; }
  /* A paragraph below a heading or card title (or below the heading's row): the "?" after the heading */
  :is(${HEADING}, ${HEAD_ROW}) + .help:not(.help-open) { display: none !important; }
  :is(:is(${HEADING}):has(+ .help), :is(${HEAD_ROW}):has(+ .help) > :is(${HEADING}))::after {${MARK}
  }
  :is(:is(${HEADING}):has(+ .help-open), :is(${HEAD_ROW}):has(+ .help-open) > :is(${HEADING}))::after {
    color: var(--sf-primary);
  }
  /* A settings card with a title, or a card marked "help-card": all its explanations behind the title */
  .device:has(> .device-title) > .help:not(.help-open) { display: none !important; }
  .device:has(> .device-title) > .fields > .help:not(.help-open) { display: none !important; }
  .device:has(> .help, > .fields > .help) > .device-title::after {${MARK}
  }
  .device:has(> .help-open, > .fields > .help-open) > .device-title::after { color: var(--sf-primary); }
  .help-card ${CARD_HELP}:not(.help-open) { display: none !important; }
  .help-card:has(${CARD_HELP}) > :is(${HEADING})::after {${MARK}
  }
  .help-card:has(${CARD_HELP}.help-open) > :is(${HEADING})::after { color: var(--sf-primary); }
  /* A titled block (a strategy, an input field): the "?" after its title or label, the text where it is */
  :is(.help-host, .field:has(> .field-label)) > .help:not(.help-open) { display: none !important; }
  :is(.help-host .help-title, .field:has(> .help) > .field-label)::after {${MARK}
  }
  :is(.help-host:has(> .help-open) .help-title, .field:has(> .help-open) > .field-label)::after { color: var(--sf-primary); }
  /* A checkbox: the "?" after its text, the explanation below it when opened */
  ${CHECK} + .help:not(.help-open) { display: none !important; }
  ${CHECK}:has(+ .help)::after {${MARK}
  }
  ${CHECK}:has(+ .help-open)::after { color: var(--sf-primary); }
`;

function apply() {
  toggleSheet.replaceSync(`${state.help ? "" : HELP_HIDDEN}${state.suggestions ? "" : ".suggestion { display: none !important; }"}`);
}
apply();

/** Show or hide one explanation; a collapsible one ("What does … do?") opens right away. */
function toggleHelp(help, force) {
  const open = help.classList.toggle("help-open", force);
  if (help.tagName === "DETAILS") help.open = open;
}

/** The explanations a strategy's title, a field's label or a checkbox's label stands for (all of the field's). */
function titledHelp(title) {
  if (title instanceof Element && title.matches(CHECK)) {
    const next = title.nextElementSibling;
    return next?.classList.contains("help") ? [next] : [];
  }
  const classes = title?.classList;
  const host = classes?.contains("help-title")
    ? title.closest(".help-host")
    : classes?.contains("field-label") && title.parentElement?.classList.contains("field")
      ? title.parentElement
      : null;
  return [...(host?.children ?? [])].filter((el) => el.classList.contains("help"));
}

/**
 * The explanations a heading stands for: the one right below it (or below its head row), and
 * for a card's title every explanation of the card that no field owns.
 */
function headingHelp(heading) {
  if (!(heading instanceof Element) || !heading.matches(HEADING)) return [];
  const parent = heading.parentElement;
  if (heading.classList.contains("device-title") && parent?.classList.contains("device")) {
    return [...parent.querySelectorAll(":scope > .help, :scope > .fields > .help")];
  }
  if (parent?.classList.contains("help-card")) return [...parent.querySelectorAll(CARD_HELP)];
  const head = parent?.matches(HEAD_ROW) ? parent : heading;
  const next = head.nextElementSibling;
  return next?.classList.contains("help") ? [next] : [];
}

const INTERACTIVE = new Set(["A", "BUTTON", "SUMMARY", "INPUT", "SELECT", "TEXTAREA", "LABEL"]);
const OWN_CONTROLS = "a, button, details, summary, input, select, textarea";

/** The title an explanation stands under: its heading, card title, field label or checkbox label. */
function titleOf(help, title) {
  if (title instanceof Element && title !== help) return title.textContent.trim();
  const field = help.closest(".field, .help-host, .device");
  const label = field?.querySelector(":scope > .field-label, .help-title, :scope > .device-title");
  if (label) return label.textContent.trim();
  const previous = help.previousElementSibling;
  return previous?.matches(HEADING) || previous?.matches(HEAD_ROW) ? previous.textContent.trim() : "";
}

/** Show explanations in the column (true), or false when one of them has controls of its own and opens at its place. */
function toColumn(helps, title) {
  if (!state.column || helps.some((help) => help.tagName === "DETAILS" || help.querySelector(OWN_CONTROLS))) return false;
  const texts = helps.map((help) => help.textContent.replace(/\s+/g, " ").trim()).filter(Boolean);
  window.dispatchEvent(new CustomEvent("sf-help", { detail: { title: titleOf(helps[0], title), texts } }));
  return true;
}

// Through shadow roots: the path of the click names the explanation that was tapped
document.addEventListener(
  "click",
  (e) => {
    if (state.help) return;
    const path = e.composedPath();
    // The "?" behind a heading or a title: right of its text
    const title = path[0];
    const below = headingHelp(title);
    const targets = below.length ? below : titledHelp(title);
    if (targets.length) {
      const text = document.createRange();
      text.selectNodeContents(title);
      if (e.clientX > text.getBoundingClientRect().right) {
        // Inside a label: no choice and no focus, only the text
        e.preventDefault();
        e.stopPropagation();
        if (toColumn(targets, title)) return;
        const open = !targets[0].classList.contains("help-open");
        targets.forEach((help) => toggleHelp(help, open));
      }
      return;
    }
    const index = path.findIndex((el) => el.classList?.contains("help"));
    if (index < 0) return;
    const help = path[index];
    // An opened text keeps its own links, buttons and "What does … do?"
    if (help.classList.contains("help-open") && path.slice(0, index).some((el) => INTERACTIVE.has(el.tagName))) return;
    // Inside a label or button the tap only opens or closes the text
    e.preventDefault();
    e.stopPropagation();
    if (!help.classList.contains("help-open") && toColumn([help], help)) return;
    toggleHelp(help);
  },
  true,
);

/** Whether explanations ("help") or recommendations ("suggestions") are shown, or hidden ones go to the column ("column"). */
export function shown(key) {
  return state[key];
}

export function setShown(key, value) {
  state[key] = value;
  try {
    localStorage.setItem(KEYS[key], value ? "on" : "off");
  } catch {
    // Not remembered, the switch still works for this visit
  }
  apply();
  window.dispatchEvent(new CustomEvent("sf-display-toggles", { detail: { ...state } }));
}
