import { describe, expect, it } from "vitest";

import {
  buildPlatformAuditParams,
  buildPlatformUserListParams,
  canAccessPlatformConsole,
  describePlatformRange,
  isPlatformAdmin,
  isPlatformAuditor,
  platformHasNextPage,
  platformHasPrevPage,
  platformNextOffset,
  platformPrevOffset,
  platformRoleLabel,
  platformRoleTone,
  summarizePlatformUsage,
  toPlatformUsageSeries,
} from "./platformAdmin";
import type { PlatformDailyUsage } from "../types";

function makeDay(overrides: Partial<PlatformDailyUsage>): PlatformDailyUsage {
  return {
    date: "2026-07-01",
    call_count: 0,
    input_tokens: 0,
    output_tokens: 0,
    error_count: 0,
    ...overrides,
  };
}

describe("platform role checks", () => {
  it("admits admin and auditor to the console", () => {
    expect(canAccessPlatformConsole("admin")).toBe(true);
    expect(canAccessPlatformConsole("platform_auditor")).toBe(true);
    expect(canAccessPlatformConsole("user")).toBe(false);
  });

  it("reserves mutation for the admin role only", () => {
    expect(isPlatformAdmin("admin")).toBe(true);
    expect(isPlatformAdmin("platform_auditor")).toBe(false);
    expect(isPlatformAdmin("user")).toBe(false);
  });

  it("recognizes the auditor role", () => {
    expect(isPlatformAuditor("platform_auditor")).toBe(true);
    expect(isPlatformAuditor("admin")).toBe(false);
  });

  it("labels and tones each role", () => {
    expect(platformRoleLabel("admin")).toBe("Admin");
    expect(platformRoleLabel("platform_auditor")).toBe("Auditor");
    expect(platformRoleLabel("user")).toBe("User");
    expect(platformRoleTone("admin")).toBe("admin");
    expect(platformRoleTone("platform_auditor")).toBe("auditor");
    expect(platformRoleTone("user")).toBe("user");
  });
});

describe("toPlatformUsageSeries", () => {
  it("renames fields and folds input+output tokens together, preserving order", () => {
    const series = toPlatformUsageSeries([
      makeDay({ date: "2026-07-01", call_count: 3, error_count: 1, input_tokens: 10, output_tokens: 5 }),
      makeDay({ date: "2026-07-02", call_count: 7, error_count: 0, input_tokens: 20, output_tokens: 2 }),
    ]);
    expect(series).toEqual([
      { date: "2026-07-01", calls: 3, errors: 1, tokens: 15 },
      { date: "2026-07-02", calls: 7, errors: 0, tokens: 22 },
    ]);
  });

  it("returns an empty series for no days", () => {
    expect(toPlatformUsageSeries([])).toEqual([]);
  });
});

describe("summarizePlatformUsage", () => {
  it("totals calls, errors, and combined tokens", () => {
    expect(
      summarizePlatformUsage([
        makeDay({ call_count: 3, error_count: 1, input_tokens: 10, output_tokens: 5 }),
        makeDay({ call_count: 7, error_count: 2, input_tokens: 20, output_tokens: 2 }),
      ]),
    ).toEqual({ totalCalls: 10, totalErrors: 3, totalTokens: 37 });
  });

  it("is zero for an empty window", () => {
    expect(summarizePlatformUsage([])).toEqual({
      totalCalls: 0,
      totalErrors: 0,
      totalTokens: 0,
    });
  });
});

describe("buildPlatformUserListParams", () => {
  it("omits blank text and unset state, always sending pagination", () => {
    expect(buildPlatformUserListParams({ email: "  ", limit: 50, offset: 0 })).toBe(
      "?limit=50&offset=0",
    );
  });

  it("includes a trimmed email filter", () => {
    expect(buildPlatformUserListParams({ email: "  ada@x.io ", limit: 25, offset: 25 })).toBe(
      "?email=ada%40x.io&limit=25&offset=25",
    );
  });

  it("sends is_active only when it is an explicit boolean", () => {
    expect(buildPlatformUserListParams({ is_active: false, limit: 50, offset: 0 })).toBe(
      "?is_active=false&limit=50&offset=0",
    );
    expect(buildPlatformUserListParams({ is_active: null, limit: 50, offset: 0 })).toBe(
      "?limit=50&offset=0",
    );
  });

  it("produces no query string for an empty filter set", () => {
    expect(buildPlatformUserListParams({})).toBe("");
  });
});

describe("buildPlatformAuditParams", () => {
  it("includes only the provided filters", () => {
    expect(
      buildPlatformAuditParams({
        event_type_prefix: " platform_admin. ",
        user_id: "u-1",
        limit: 50,
        offset: 0,
      }),
    ).toBe("?user_id=u-1&event_type_prefix=platform_admin.&limit=50&offset=0");
  });

  it("carries date-range bounds when set", () => {
    expect(
      buildPlatformAuditParams({
        start: "2026-07-01T00:00:00.000Z",
        end: "2026-07-08T00:00:00.000Z",
        limit: 50,
        offset: 0,
      }),
    ).toBe(
      "?start=2026-07-01T00%3A00%3A00.000Z&end=2026-07-08T00%3A00%3A00.000Z&limit=50&offset=0",
    );
  });
});

describe("pagination helpers", () => {
  it("detects next/previous availability", () => {
    expect(platformHasNextPage(120, 50, 0)).toBe(true);
    expect(platformHasNextPage(120, 50, 100)).toBe(false);
    expect(platformHasNextPage(40, 50, 0)).toBe(false);
    expect(platformHasPrevPage(0)).toBe(false);
    expect(platformHasPrevPage(50)).toBe(true);
  });

  it("clamps next/previous offsets to valid pages", () => {
    expect(platformNextOffset(120, 50, 0)).toBe(50);
    expect(platformNextOffset(120, 50, 100)).toBe(100);
    expect(platformPrevOffset(50, 100)).toBe(50);
    expect(platformPrevOffset(50, 0)).toBe(0);
  });

  it("describes the current window", () => {
    expect(describePlatformRange(120, 50, 0)).toBe("1–50 of 120");
    expect(describePlatformRange(120, 50, 100)).toBe("101–120 of 120");
    expect(describePlatformRange(0, 50, 0)).toBe("No results");
  });
});
