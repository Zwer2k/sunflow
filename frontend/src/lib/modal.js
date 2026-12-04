/**
 * Modal dialogs that keep the page behind them still: a modal <dialog> blocks clicks but not the
 * mouse wheel, so the page would scroll under it. While one is open the page does not scroll; its
 * scrollbar's room stays, so nothing shifts sideways.
 */
const OPEN = new Set();
// A dialog whose component leaves the page sends no "close": checked while any is open
const CHECK_MS = 500;
let timer = null;

function refresh() {
  for (const dialog of OPEN) if (!dialog.isConnected || !dialog.open) OPEN.delete(dialog);
  const root = document.documentElement;
  if (OPEN.size) {
    if (root.style.overflow !== "hidden") {
      const scrollbar = window.innerWidth - root.clientWidth;
      root.style.overflow = "hidden";
      if (scrollbar > 0) root.style.paddingRight = `${scrollbar}px`;
    }
    timer ??= setInterval(refresh, CHECK_MS);
  } else {
    root.style.overflow = "";
    root.style.paddingRight = "";
    clearInterval(timer);
    timer = null;
  }
}

/** Open the dialog modally; the page stays where it is until it closes. */
export function showModal(dialog) {
  if (!dialog.open) dialog.showModal();
  OPEN.add(dialog);
  // The same function is added only once, however often the dialog opens
  dialog.addEventListener("close", refresh);
  refresh();
}
