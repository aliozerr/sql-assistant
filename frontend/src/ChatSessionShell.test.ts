import { describe, expect, it } from "vitest";

import { formatCellValue } from "./ChatSessionShell";

describe("formatCellValue", () => {
  it("keeps integers unchanged", () => {
    expect(formatCellValue(1908)).toBe("1908");
  });

  it("truncates long decimal numbers for table readability", () => {
    expect(formatCellValue(26985.532073375263)).toBe("26985.532");
  });

  it("truncates numeric strings without coercing precision", () => {
    expect(formatCellValue("25752311.857622016")).toBe("25752311.8576");
  });

  it("truncates large numeric strings without changing the integer part", () => {
    expect(formatCellValue("12345678901234567890.1234")).toBe(
      "12345678901234567890.1234",
    );
  });

  it("keeps short decimal strings unchanged", () => {
    expect(formatCellValue("51488395.196")).toBe("51488395.196");
  });

  it("keeps ordinary strings unchanged", () => {
    expect(formatCellValue("Margaret Peacock")).toBe("Margaret Peacock");
  });
});
