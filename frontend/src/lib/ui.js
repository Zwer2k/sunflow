/**
 * What every page shares: buttons, alerts and how controls answer to pointer and keyboard.
 * Every component adopts `uiSheet` before its own styles, so a component's own rule still wins.
 * Colours, radii and shadows are custom properties in base.css.
 */
export const uiSheet = new CSSStyleSheet();

uiSheet.replaceSync(`
  .primary, .secondary, button.ok {
    min-height: 44px; padding: 0 20px; border-radius: var(--sf-radius-sm); cursor: pointer; font-weight: 600;
  }
  .primary { border: 0; background: var(--sf-primary); color: var(--sf-on-primary); }
  button.ok { border: 0; background: var(--sf-ok); color: var(--sf-on-ok); }
  .secondary { border: 1px solid var(--sf-border-strong); background: var(--sf-surface); font-weight: 500; }
  .danger { color: var(--sf-error-text); }
  button:disabled { cursor: not-allowed; opacity: .6; }

  .alert { padding: 10px 14px; border-radius: var(--sf-radius-sm); font-size: 14px; }
  .alert.ok { background: var(--sf-ok-bg); color: var(--sf-ok-text); }
  .alert.warn { background: var(--sf-warn-bg); color: var(--sf-warn-text); }
  .alert.error { background: var(--sf-error-bg); color: var(--sf-error-text); }
  .alert.neutral { background: var(--sf-neutral-bg); color: var(--sf-neutral-text); }
  .alert.info { background: var(--sf-primary-bg); color: var(--sf-primary-text); }

  /* :where() keeps these below every rule of a component */
  :where(button, select, input, textarea, summary, a) {
    transition: background-color var(--sf-fast), border-color var(--sf-fast), box-shadow var(--sf-fast), color var(--sf-fast), filter var(--sf-fast);
  }
  :where(button, select, input, textarea, summary, a, [tabindex]):focus-visible {
    outline: 2px solid var(--sf-primary); outline-offset: 2px;
  }
  :where(input:not([type="checkbox"], [type="radio"], [type="range"]), select, textarea):hover:not(:disabled) {
    border-color: var(--sf-muted);
  }
  :where(input[type="checkbox"], input[type="radio"], input[type="range"]) { accent-color: var(--sf-primary); }
  @media (hover: hover) {
    .primary:hover:not(:disabled), button.ok:hover:not(:disabled) { filter: brightness(1.08); box-shadow: var(--sf-shadow-sm); }
    .secondary:hover:not(:disabled) { background: var(--sf-subtle); border-color: var(--sf-muted); }
  }
  :is(.primary, .secondary, button.ok):active:not(:disabled) { transform: translateY(1px); }
  :where(summary) { cursor: pointer; }
  /* The wheel at the end of a dialog's list stays there instead of moving on to what lies behind */
  :where(dialog, dialog *, [role="listbox"]) { overscroll-behavior: contain; }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition-duration: 0.01ms !important; }
  }
`);
