// Pure chart formatting helpers shared by the lazy chart chunk and its tests.
// Everything here is DOM-free so it can be unit tested without jsdom.

export type ChartLocale = "tr-TR" | "en-US";

export type ChartKind =
  | "metric"
  | "histogram"
  | "pie"
  | "trend"
  | "bar"
  | "scatter"
  | "combo";

const CHART_KIND_BY_TYPE: Record<string, ChartKind> = {
  metric: "metric",
  histogram: "histogram",
  pie: "pie",
  donut: "pie",
  line: "trend",
  area: "trend",
  bar: "bar",
  stacked_bar: "bar",
  grouped_bar: "bar",
  scatter: "scatter",
  combo: "combo",
};

export const DEFAULT_CHART_LABEL_LENGTH = 18;

// Resolve the workspace response language into a concrete formatting locale.
// "auto" mirrors the viewer's browser language so charts match the answer text.
export function resolveChartLocale(
  responseLanguage: string | null | undefined,
  browserLanguage?: string | null,
): ChartLocale {
  if (responseLanguage === "tr") {
    return "tr-TR";
  }
  if (responseLanguage === "en") {
    return "en-US";
  }
  if ((browserLanguage ?? "").toLowerCase().startsWith("tr")) {
    return "tr-TR";
  }
  return "en-US";
}

// Map a backend chart_type (old or new) onto the renderer family that draws it.
// Unknown types return null so stored specs from future versions degrade safely.
export function chartKindForType(chartType: string): ChartKind | null {
  return CHART_KIND_BY_TYPE[chartType] ?? null;
}

export function numericValue(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim()) {
    const parsedValue = Number(value);
    return Number.isFinite(parsedValue) ? parsedValue : null;
  }
  return null;
}

// Format a measure for tooltips and metric tiles: locale-aware grouping and
// decimal separators (tr: 1.234,56 — en: 1,234.56), at most two decimals.
export function formatChartNumber(value: number, locale: ChartLocale): string {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(value);
}

// Format a measure for axis ticks: compact notation once the values get long,
// so the tick band stays narrow (tr: 12,5 Mn — en: 12.5M).
export function formatChartTick(value: number, locale: ChartLocale): string {
  if (Math.abs(value) >= 10_000) {
    return new Intl.NumberFormat(locale, {
      notation: "compact",
      maximumFractionDigits: 1,
    }).format(value);
  }
  return formatChartNumber(value, locale);
}

const ISO_DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/;

export function isIsoDateLike(value: string): boolean {
  return ISO_DATE_PATTERN.test(value.trim());
}

// Format an ISO date string without going through Date, so no timezone shifts:
// tr: DD.MM.YYYY — en: MM/DD/YYYY (plus HH:MM when the value carries a time).
export function formatChartDate(value: string, locale: ChartLocale): string {
  const match = value.trim().match(ISO_DATE_PATTERN);
  if (match === null) {
    return value;
  }
  const [, year, month, day, hours, minutes] = match;
  const datePart =
    locale === "tr-TR" ? `${day}.${month}.${year}` : `${month}/${day}/${year}`;
  if (hours !== undefined && minutes !== undefined && `${hours}:${minutes}` !== "00:00") {
    return `${datePart} ${hours}:${minutes}`;
  }
  return datePart;
}

// Format any cell for display in tooltips and metric tiles.
export function formatChartValue(value: unknown, locale: ChartLocale): string {
  if (value === null || value === undefined) {
    return "NULL";
  }
  if (typeof value === "number") {
    return formatChartNumber(value, locale);
  }
  if (typeof value === "boolean") {
    return String(value);
  }
  if (typeof value === "string") {
    if (isIsoDateLike(value)) {
      return formatChartDate(value, locale);
    }
    const numeric = numericValue(value);
    if (numeric !== null) {
      return formatChartNumber(numeric, locale);
    }
    return value;
  }
  return "Structured value";
}

// Format a category label: dates are localized, but numeric identities (years,
// codes) keep their plain digits — a year must never render as "2,026".
export function formatCategoryLabel(value: unknown, locale: ChartLocale): string {
  if (value === null || value === undefined) {
    return "NULL";
  }
  if (typeof value === "string" && isIsoDateLike(value)) {
    return formatChartDate(value, locale);
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (typeof value === "string") {
    return value;
  }
  return "Structured value";
}

// Truncate a long category label for axis ticks; the tooltip carries the full
// value, so nothing is lost.
export function truncateChartLabel(
  label: string,
  maxLength: number = DEFAULT_CHART_LABEL_LENGTH,
): string {
  if (label.length <= maxLength) {
    return label;
  }
  return `${label.slice(0, Math.max(maxLength - 1, 1)).trimEnd()}…`;
}

// Humanize an encoding field name for axis titles ("total_revenue" -> "Total Revenue").
export function axisTitleForField(fieldName: string): string {
  return fieldName
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

// Build a safe PNG file name from a chart title.
export function chartFileName(title: string): string {
  const slug = title
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return `${slug || "chart"}.png`;
}
