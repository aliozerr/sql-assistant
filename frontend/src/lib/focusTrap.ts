// Focus-trap helpers for modal dialogs. The DOM-touching parts live in the
// dialog components; the wrap-around index math is factored out here so it can
// be unit-tested without a DOM (repo convention: pure-function vitest only).

// Elements that can receive keyboard focus inside a dialog. Disabled controls
// and anything explicitly removed from the tab order are excluded.
const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[tabindex]:not([tabindex="-1"])',
].join(",");

/**
 * The currently tabbable descendants of `container`, in DOM order. Hidden
 * elements (no layout box) are dropped so focus never lands on something the
 * user cannot see.
 */
export function getFocusableElements(container: HTMLElement): HTMLElement[] {
  return Array.from(
    container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
  ).filter((element) => element.offsetParent !== null || element === document.activeElement);
}

/**
 * Where focus should jump to keep Tab/Shift+Tab cycling inside a trapped
 * container, or `null` when the browser's default move stays within the trap.
 *
 * - Forward Tab off the last element wraps to the first.
 * - Shift+Tab off the first element wraps to the last.
 * - When focus is not on any tabbable element (index -1, e.g. the dialog shell
 *   itself has focus), Tab enters at the first and Shift+Tab at the last.
 *
 * @param currentIndex index of the focused element within the focusable list,
 *   or -1 when focus is elsewhere in the container.
 * @param count number of focusable elements.
 * @param backward true for Shift+Tab.
 */
export function trapFocusTarget(
  currentIndex: number,
  count: number,
  backward: boolean,
): number | null {
  if (count <= 0) {
    return null;
  }
  if (currentIndex === -1) {
    return backward ? count - 1 : 0;
  }
  if (!backward && currentIndex >= count - 1) {
    return 0;
  }
  if (backward && currentIndex <= 0) {
    return count - 1;
  }
  return null;
}
