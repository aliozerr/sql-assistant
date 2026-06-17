import { describe, expect, it } from "vitest";

import { buildCsv, csvFilename } from "./csvExport";

describe("buildCsv", () => {
  it("writes a header row followed by one line per row", () => {
    const csv = buildCsv(
      ["name", "score"],
      [
        { name: "Ada", score: 1 },
        { name: "Grace", score: 2 },
      ],
    );

    expect(csv).toBe("name,score\r\nAda,1\r\nGrace,2");
  });

  it("quotes fields containing commas, quotes, or newlines", () => {
    const csv = buildCsv(["a"], [{ a: 'x, "y"\nz' }]);

    expect(csv).toBe('a\r\n"x, ""y""\nz"');
  });

  it("renders null, undefined, and missing keys as empty fields", () => {
    const csv = buildCsv(["a", "b", "c"], [{ a: null, b: undefined }]);

    expect(csv).toBe("a,b,c\r\n,,");
  });

  it("serializes object cells as JSON", () => {
    const csv = buildCsv(["meta"], [{ meta: { id: 1 } }]);

    expect(csv).toBe('meta\r\n"{""id"":1}"');
  });
});

describe("csvFilename", () => {
  it("keeps a filesystem-safe stem and appends .csv", () => {
    expect(csvFilename("Top customers / 2026")).toBe("Top-customers-2026.csv");
  });

  it("falls back to report for empty or unsafe names", () => {
    expect(csvFilename("***")).toBe("report.csv");
    expect(csvFilename("")).toBe("report.csv");
  });
});
