import { describe, expect, it } from "vitest";

import { CHAT_WINDOW_SIZE, windowRecent } from "./messageWindow";

describe("windowRecent", () => {
  const items = Array.from({ length: 100 }, (_, index) => index);

  it("returns the trailing slice and the hidden count", () => {
    const { visible, hiddenCount } = windowRecent(items, 30);
    expect(hiddenCount).toBe(70);
    expect(visible).toHaveLength(30);
    expect(visible[0]).toBe(70);
    expect(visible[visible.length - 1]).toBe(99);
  });

  it("shows everything when the window is at least the length", () => {
    const { visible, hiddenCount } = windowRecent(items, 100);
    expect(hiddenCount).toBe(0);
    expect(visible).toHaveLength(100);
  });

  it("never reports a negative hidden count for short lists", () => {
    const { visible, hiddenCount } = windowRecent([1, 2, 3], CHAT_WINDOW_SIZE);
    expect(hiddenCount).toBe(0);
    expect(visible).toEqual([1, 2, 3]);
  });

  it("clamps a non-positive window to an empty visible slice", () => {
    const { visible, hiddenCount } = windowRecent(items, 0);
    expect(visible).toEqual([]);
    expect(hiddenCount).toBe(100);
  });

  it("preserves order within the window", () => {
    const { visible } = windowRecent(items, 5);
    expect(visible).toEqual([95, 96, 97, 98, 99]);
  });
});
