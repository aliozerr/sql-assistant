import { describe, expect, it } from "vitest";

import { trapFocusTarget } from "./focusTrap";

describe("trapFocusTarget", () => {
  it("returns null when there are no focusable elements", () => {
    expect(trapFocusTarget(-1, 0, false)).toBeNull();
    expect(trapFocusTarget(0, 0, true)).toBeNull();
  });

  it("lets the browser handle non-boundary forward tabs", () => {
    expect(trapFocusTarget(0, 3, false)).toBeNull();
    expect(trapFocusTarget(1, 3, false)).toBeNull();
  });

  it("wraps forward from the last element to the first", () => {
    expect(trapFocusTarget(2, 3, false)).toBe(0);
  });

  it("lets the browser handle non-boundary backward tabs", () => {
    expect(trapFocusTarget(2, 3, true)).toBeNull();
    expect(trapFocusTarget(1, 3, true)).toBeNull();
  });

  it("wraps backward from the first element to the last", () => {
    expect(trapFocusTarget(0, 3, true)).toBe(2);
  });

  it("enters at the edge when focus is outside the focusable list", () => {
    expect(trapFocusTarget(-1, 3, false)).toBe(0);
    expect(trapFocusTarget(-1, 3, true)).toBe(2);
  });

  it("wraps a single-element trap onto itself in both directions", () => {
    expect(trapFocusTarget(0, 1, false)).toBe(0);
    expect(trapFocusTarget(0, 1, true)).toBe(0);
  });
});
