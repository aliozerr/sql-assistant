// Client-side windowing for the chat transcript. The chat API returns a whole
// session's messages in one array (there is no message-pagination endpoint), so
// rendering a long session mounts every message at once. This selector keeps
// only the most recent `visibleCount` messages on screen with a "load earlier"
// affordance; it is a pure function so the windowing math is unit-testable.

// How many messages to show initially and how many more each "load earlier"
// click reveals.
export const CHAT_WINDOW_SIZE = 30;
export const CHAT_WINDOW_STEP = 30;

/**
 * The trailing `visibleCount` items of `items`, plus how many older items are
 * hidden ahead of them. Order is preserved, so the visible slice still ends
 * with the newest message. A count at or above the length shows everything
 * (hiddenCount 0); a non-positive count hides all but is clamped to an empty
 * visible slice.
 */
export function windowRecent<T>(
  items: T[],
  visibleCount: number,
): { visible: T[]; hiddenCount: number } {
  const safeCount = Math.max(0, Math.floor(visibleCount));
  const start = Math.max(0, items.length - safeCount);
  return { visible: items.slice(start), hiddenCount: start };
}
