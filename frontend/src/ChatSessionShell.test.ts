import { describe, expect, it } from "vitest";

import { formatCellValue } from "./ChatSessionShell";

describe("formatCellValue", () => {
  it("keeps integers unchanged", () => {
    expect(formatCellValue(1908)).toBe("1908");
  });

  it("rounds long decimal numbers for table readability", () => {
    expect(formatCellValue(26985.532073375263)).toBe("26985.53");
  });

  it("rounds numeric strings with noisy decimal tails", () => {
    expect(formatCellValue("25752311.857622016")).toBe("25752311.86");
  });

  it("keeps ordinary strings unchanged", () => {
    expect(formatCellValue("Margaret Peacock")).toBe("Margaret Peacock");
  });
});
