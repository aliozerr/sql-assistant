// WCAG 2.x relative-luminance and contrast-ratio math. Pure functions so the
// design-token contrast choices in styles.css can be asserted in unit tests
// (repo convention: no DOM, test the helpers).

export type Rgb = { r: number; g: number; b: number };

/** WCAG AA minimum contrast ratios. */
export const AA_NORMAL_TEXT = 4.5;
export const AA_LARGE_TEXT = 3;
export const AA_UI = 3;

/**
 * Parse a `#rgb` or `#rrggbb` hex string into 0-255 channels. Throws on any
 * other shape so a typo in a token value fails loudly rather than silently
 * scoring 0.
 */
export function parseHex(hex: string): Rgb {
  const cleaned = hex.trim().replace(/^#/, "");
  const expanded =
    cleaned.length === 3
      ? cleaned
          .split("")
          .map((char) => char + char)
          .join("")
      : cleaned;
  if (!/^[0-9a-fA-F]{6}$/.test(expanded)) {
    throw new Error(`Invalid hex color: ${hex}`);
  }
  return {
    r: parseInt(expanded.slice(0, 2), 16),
    g: parseInt(expanded.slice(2, 4), 16),
    b: parseInt(expanded.slice(4, 6), 16),
  };
}

function channelLuminance(value: number): number {
  const srgb = value / 255;
  return srgb <= 0.03928 ? srgb / 12.92 : Math.pow((srgb + 0.055) / 1.055, 2.4);
}

/** WCAG relative luminance of an sRGB color (0 = black, 1 = white). */
export function relativeLuminance(color: Rgb): number {
  return (
    0.2126 * channelLuminance(color.r) +
    0.7152 * channelLuminance(color.g) +
    0.0722 * channelLuminance(color.b)
  );
}

/** WCAG contrast ratio between two hex colors, from 1:1 to 21:1. */
export function contrastRatio(foreground: string, background: string): number {
  const lighter = relativeLuminance(parseHex(foreground));
  const darker = relativeLuminance(parseHex(background));
  const [hi, lo] = lighter >= darker ? [lighter, darker] : [darker, lighter];
  return (hi + 0.05) / (lo + 0.05);
}

/** Whether `foreground` on `background` meets the given minimum ratio. */
export function meetsContrast(
  foreground: string,
  background: string,
  minimum: number = AA_NORMAL_TEXT,
): boolean {
  return contrastRatio(foreground, background) >= minimum;
}
