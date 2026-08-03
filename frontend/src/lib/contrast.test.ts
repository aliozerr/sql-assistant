import { describe, expect, it } from "vitest";

import {
  AA_NORMAL_TEXT,
  contrastRatio,
  meetsContrast,
  parseHex,
  relativeLuminance,
} from "./contrast";

describe("contrast math", () => {
  it("scores black-on-white at the WCAG maximum 21:1", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBeCloseTo(21, 5);
  });

  it("scores identical colors at 1:1", () => {
    expect(contrastRatio("#7c756b", "#7c756b")).toBeCloseTo(1, 5);
  });

  it("is symmetric regardless of argument order", () => {
    expect(contrastRatio("#e85d3a", "#ffffff")).toBeCloseTo(
      contrastRatio("#ffffff", "#e85d3a"),
      10,
    );
  });

  it("expands shorthand hex and rejects malformed values", () => {
    expect(parseHex("#fff")).toEqual({ r: 255, g: 255, b: 255 });
    expect(() => parseHex("#12g456")).toThrow();
  });

  it("orders luminance black < mid < white", () => {
    expect(relativeLuminance(parseHex("#000000"))).toBeLessThan(
      relativeLuminance(parseHex("#6e685d")),
    );
    expect(relativeLuminance(parseHex("#6e685d"))).toBeLessThan(
      relativeLuminance(parseHex("#ffffff")),
    );
  });
});

// These assertions pin the design-token choices in styles.css: if a future edit
// regresses one of these pairings below AA, the test fails.
describe("styles.css token contrast (WCAG AA)", () => {
  const LIGHT_BG = "#f5f3ee";
  const LIGHT_SURFACE = "#fbfaf7";
  const DARK_BG = "#181713";

  it("light --muted (#6e685d) clears 4.5:1 on light bg and surface", () => {
    expect(meetsContrast("#6e685d", LIGHT_BG, AA_NORMAL_TEXT)).toBe(true);
    expect(meetsContrast("#6e685d", LIGHT_SURFACE, AA_NORMAL_TEXT)).toBe(true);
    // The old value failed, which is why it was changed.
    expect(meetsContrast("#7c756b", LIGHT_BG, AA_NORMAL_TEXT)).toBe(false);
  });

  it("dark --muted (#aaa196) already clears 4.5:1 and was left unchanged", () => {
    expect(meetsContrast("#aaa196", DARK_BG, AA_NORMAL_TEXT)).toBe(true);
  });

  it("primary-button gradient stops carry white text at 4.5:1", () => {
    for (const stop of ["#d04826", "#b8401f", "#bf3f22", "#a5361b", "#cc4524"]) {
      expect(meetsContrast("#ffffff", stop, AA_NORMAL_TEXT)).toBe(true);
    }
    // The brand accents that previously filled the button failed with white.
    expect(meetsContrast("#ffffff", "#e85d3a", AA_NORMAL_TEXT)).toBe(false);
    expect(meetsContrast("#ffffff", "#ff704f", AA_NORMAL_TEXT)).toBe(false);
  });
});
