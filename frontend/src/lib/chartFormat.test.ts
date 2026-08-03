import { describe, expect, it } from "vitest";

import {
  axisTitleForField,
  chartFileName,
  chartKindForType,
  formatCategoryLabel,
  formatChartDate,
  formatChartNumber,
  formatChartTick,
  formatChartValue,
  isIsoDateLike,
  numericValue,
  rawCategoryKey,
  resolveChartLocale,
  truncateChartLabel,
} from "./chartFormat";

describe("resolveChartLocale", () => {
  it("maps explicit workspace languages to concrete locales", () => {
    expect(resolveChartLocale("tr")).toBe("tr-TR");
    expect(resolveChartLocale("en")).toBe("en-US");
    expect(resolveChartLocale("en", "tr-TR")).toBe("en-US");
  });

  it("mirrors the browser language when the workspace is on auto", () => {
    expect(resolveChartLocale("auto", "tr-TR")).toBe("tr-TR");
    expect(resolveChartLocale("auto", "tr")).toBe("tr-TR");
    expect(resolveChartLocale("auto", "en-GB")).toBe("en-US");
    expect(resolveChartLocale("auto", null)).toBe("en-US");
    expect(resolveChartLocale(null)).toBe("en-US");
    expect(resolveChartLocale(undefined, undefined)).toBe("en-US");
  });
});

describe("formatChartNumber", () => {
  it("formats Turkish numbers with dot grouping and comma decimals", () => {
    expect(formatChartNumber(1234.56, "tr-TR")).toBe("1.234,56");
    expect(formatChartNumber(1000000, "tr-TR")).toBe("1.000.000");
  });

  it("formats English numbers with comma grouping and dot decimals", () => {
    expect(formatChartNumber(1234.56, "en-US")).toBe("1,234.56");
    expect(formatChartNumber(1000000, "en-US")).toBe("1,000,000");
  });

  it("caps fraction digits at two", () => {
    expect(formatChartNumber(26985.532073, "en-US")).toBe("26,985.53");
    expect(formatChartNumber(26985.532073, "tr-TR")).toBe("26.985,53");
  });
});

describe("formatChartTick", () => {
  it("keeps small values in full precision", () => {
    expect(formatChartTick(1234, "en-US")).toBe("1,234");
    expect(formatChartTick(1234, "tr-TR")).toBe("1.234");
  });

  it("compacts large axis values", () => {
    expect(formatChartTick(1250000, "en-US")).toBe("1.3M");
    expect(formatChartTick(12500, "en-US")).toBe("12.5K");
  });
});

describe("date formatting", () => {
  it("detects ISO-like date strings", () => {
    expect(isIsoDateLike("2026-06-01")).toBe(true);
    expect(isIsoDateLike("2026-06-01T14:30:00")).toBe(true);
    expect(isIsoDateLike("Beverages")).toBe(false);
    expect(isIsoDateLike("123.45")).toBe(false);
  });

  it("formats Turkish dates as DD.MM.YYYY without timezone shifts", () => {
    expect(formatChartDate("2026-06-01", "tr-TR")).toBe("01.06.2026");
    expect(formatChartDate("2026-12-31T00:00:00", "tr-TR")).toBe("31.12.2026");
  });

  it("formats English dates as MM/DD/YYYY", () => {
    expect(formatChartDate("2026-06-01", "en-US")).toBe("06/01/2026");
  });

  it("keeps a meaningful time component", () => {
    expect(formatChartDate("2026-06-01T14:30:00", "tr-TR")).toBe("01.06.2026 14:30");
    expect(formatChartDate("2026-06-01T14:30:00", "en-US")).toBe("06/01/2026 14:30");
  });
});

describe("formatChartValue", () => {
  it("localizes numbers, numeric strings, and dates", () => {
    expect(formatChartValue(1234.5, "tr-TR")).toBe("1.234,5");
    expect(formatChartValue("1234.5", "en-US")).toBe("1,234.5");
    expect(formatChartValue("2026-06-01", "tr-TR")).toBe("01.06.2026");
  });

  it("passes through plain strings and marks NULLs", () => {
    expect(formatChartValue("Beverages", "tr-TR")).toBe("Beverages");
    expect(formatChartValue(null, "en-US")).toBe("NULL");
    expect(formatChartValue(undefined, "en-US")).toBe("NULL");
    expect(formatChartValue({ nested: true }, "en-US")).toBe("Structured value");
  });
});

describe("formatCategoryLabel", () => {
  it("localizes date categories but keeps numeric identities plain", () => {
    expect(formatCategoryLabel("2026-06-01", "tr-TR")).toBe("01.06.2026");
    expect(formatCategoryLabel(2026, "en-US")).toBe("2026");
    expect(formatCategoryLabel("Q1", "en-US")).toBe("Q1");
  });
});

describe("truncateChartLabel", () => {
  it("keeps short labels intact", () => {
    expect(truncateChartLabel("Beverages")).toBe("Beverages");
  });

  it("truncates long labels with an ellipsis", () => {
    expect(truncateChartLabel("A very long category label indeed")).toBe(
      "A very long categ…",
    );
    expect(truncateChartLabel("A very long category label indeed").length).toBe(18);
  });

  it("honours a custom maximum length", () => {
    expect(truncateChartLabel("Beverages", 6)).toBe("Bever…");
  });
});

describe("chartKindForType", () => {
  it("maps every legacy chart type onto a renderer family", () => {
    expect(chartKindForType("metric")).toBe("metric");
    expect(chartKindForType("bar")).toBe("bar");
    expect(chartKindForType("line")).toBe("trend");
    expect(chartKindForType("pie")).toBe("pie");
    expect(chartKindForType("donut")).toBe("pie");
    expect(chartKindForType("histogram")).toBe("histogram");
  });

  it("maps the new chart types onto renderer families", () => {
    expect(chartKindForType("area")).toBe("trend");
    expect(chartKindForType("stacked_bar")).toBe("bar");
    expect(chartKindForType("grouped_bar")).toBe("bar");
    expect(chartKindForType("scatter")).toBe("scatter");
    expect(chartKindForType("combo")).toBe("combo");
  });

  it("returns null for unknown stored types so they degrade to the table", () => {
    expect(chartKindForType("table")).toBeNull();
    expect(chartKindForType("treemap")).toBeNull();
    expect(chartKindForType("")).toBeNull();
  });
});

describe("axisTitleForField", () => {
  it("humanizes snake_case and kebab-case field names", () => {
    expect(axisTitleForField("total_revenue")).toBe("Total Revenue");
    expect(axisTitleForField("order-count")).toBe("Order Count");
    expect(axisTitleForField("month")).toBe("Month");
  });
});

describe("chartFileName", () => {
  it("slugs chart titles into safe png names", () => {
    expect(chartFileName("Revenue by Country")).toBe("revenue-by-country.png");
    expect(chartFileName("Çiroya Göre Aylar")).toBe("ciroya-gore-aylar.png");
  });

  it("falls back to chart.png for empty titles", () => {
    expect(chartFileName("!!!")).toBe("chart.png");
  });
});

describe("rawCategoryKey", () => {
  it("keeps timestamps in the same minute distinct even though they format alike", () => {
    // Both localize to "01.06.2026 14:30" (minute granularity), so a label-based
    // key would collapse them; the raw key must not.
    expect(rawCategoryKey("2026-06-01T14:30:15")).not.toBe(rawCategoryKey("2026-06-01T14:30:45"));
  });

  it("separates values that share a display string but differ in type", () => {
    expect(rawCategoryKey(1)).not.toBe(rawCategoryKey("1"));
    expect(rawCategoryKey(true)).not.toBe(rawCategoryKey("true"));
  });

  it("gives identical raw values the same key", () => {
    expect(rawCategoryKey("Beverages")).toBe(rawCategoryKey("Beverages"));
    expect(rawCategoryKey(2026)).toBe(rawCategoryKey(2026));
    expect(rawCategoryKey(null)).toBe(rawCategoryKey(undefined));
  });
});

describe("numericValue", () => {
  it("parses finite numeric values only", () => {
    expect(numericValue(42)).toBe(42);
    expect(numericValue("42.5")).toBe(42.5);
    expect(numericValue("not a number")).toBeNull();
    expect(numericValue(Number.NaN)).toBeNull();
    expect(numericValue("")).toBeNull();
  });
});
