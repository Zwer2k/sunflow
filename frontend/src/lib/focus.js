/** The element with the focus, inside the components as well; null when the page as a whole has it. */
function focused() {
  let element = document.activeElement;
  while (element?.shadowRoot?.activeElement) element = element.shadowRoot.activeElement;
  return element === document.body ? null : element;
}

/**
 * Make a change that locks its controls until it is through. A locked control loses the focus, and keyboard and
 * screen reader would start elsewhere on the page: the one used gets it back.
 */
export async function keepFocus(change) {
  const used = focused();
  try {
    return await change();
  } finally {
    // The components draw it unlocked first
    await new Promise((drawn) => setTimeout(drawn));
    // Not a field to type in: a phone would open its keyboard again
    if (used?.isConnected && !focused() && used.matches("button, select, [type=checkbox]")) used.focus({ preventScroll: true });
  }
}
