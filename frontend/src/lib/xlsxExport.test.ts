import { describe, expect, it } from "vitest";

import { buildXlsxRows, xlsxFilename } from "./xlsxExport";

describe("buildXlsxRows", () => {
  it("writes a header row followed by one row per record", () => {
    const sheet = buildXlsxRows(
      ["name", "score"],
      [
        { name: "Ada", score: 1 },
        { name: "Grace", score: 2 },
      ],
    );

    expect(sheet).toEqual([
      ["name", "score"],
      ["Ada", 1],
      ["Grace", 2],
    ]);
  });

  it("keeps a column numeric when every non-empty value is a finite number", () => {
    const sheet = buildXlsxRows(["amount"], [{ amount: 12.5 }, { amount: null }, { amount: 7 }]);

    expect(sheet).toEqual([["amount"], [12.5], [null], [7]]);
  });

  it("falls the whole column back to strings once any value is non-numeric", () => {
    const sheet = buildXlsxRows(
      ["amount"],
      [{ amount: 12.5 }, { amount: null }, { amount: "n/a" }],
    );

    expect(sheet).toEqual([["amount"], ["12.5"], [null], ["n/a"]]);
  });

  it("treats non-finite numbers as text so the column falls back to strings", () => {
    const sheet = buildXlsxRows(["value"], [{ value: 1 }, { value: Number.NaN }]);

    expect(sheet).toEqual([["value"], ["1"], ["NaN"]]);
  });

  it("renders null, undefined, and missing keys as blank cells", () => {
    const sheet = buildXlsxRows(["a", "b", "c"], [{ a: null, b: undefined }]);

    expect(sheet).toEqual([
      ["a", "b", "c"],
      [null, null, null],
    ]);
  });

  it("serializes object cells as JSON strings", () => {
    const sheet = buildXlsxRows(["meta"], [{ meta: { id: 1 } }]);

    expect(sheet).toEqual([["meta"], ['{"id":1}']]);
  });

  it("keeps date-like strings as text rather than coercing them", () => {
    const sheet = buildXlsxRows(["created_at"], [{ created_at: "2026-07-04" }]);

    expect(sheet).toEqual([["created_at"], ["2026-07-04"]]);
  });
});

describe("xlsxFilename", () => {
  it("keeps a filesystem-safe stem and appends .xlsx", () => {
    expect(xlsxFilename("Top customers / 2026")).toBe("Top-customers-2026.xlsx");
  });

  it("falls back to report for empty or unsafe names", () => {
    expect(xlsxFilename("***")).toBe("report.xlsx");
    expect(xlsxFilename("")).toBe("report.xlsx");
  });
});
