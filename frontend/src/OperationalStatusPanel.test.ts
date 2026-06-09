import { describe, expect, it } from "vitest";

import { formatMaintenanceRunSummary } from "./OperationalStatusPanel";
import type { MaintenanceRunStatus } from "./types";

const maintenanceRun: MaintenanceRunStatus = {
  id: "run-1",
  task_name: "query_memory_embedding_backfill",
  status: "succeeded",
  started_at: "2026-06-09T10:00:00",
  completed_at: "2026-06-09T10:00:05",
  summary: {
    attempted: 4,
    embedded: 3,
    dry_run: false,
    note: "not rendered",
    retries: 1,
    skipped: 0,
  },
  error_code: null,
};

describe("formatMaintenanceRunSummary", () => {
  it("formats bounded numeric and boolean summary values", () => {
    expect(formatMaintenanceRunSummary(maintenanceRun)).toBe(
      "Attempted: 4 · Embedded: 3 · Dry Run: false · Retries: 1",
    );
  });

  it("includes a secretless error code when present", () => {
    expect(
      formatMaintenanceRunSummary({
        ...maintenanceRun,
        status: "failed",
        summary: {},
        error_code: "connection_failed",
      }),
    ).toBe("Error: connection_failed");
  });
});
