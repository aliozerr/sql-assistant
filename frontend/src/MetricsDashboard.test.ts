import { describe, expect, it } from "vitest";

import { getMetricsDashboardViewState } from "./MetricsDashboard";
import type { WorkspaceMetricsSummary } from "./types";

const summary: WorkspaceMetricsSummary = {
  workspace_id: "workspace-1",
  totals: {
    event_count: 3,
    succeeded_count: 2,
    failed_count: 1,
    skipped_count: 0,
    success_rate: 0.66,
    average_duration_ms: 120,
    p50_duration_ms: 120,
    p95_duration_ms: 120,
    input_tokens: 100,
    output_tokens: 40,
    total_tokens: 140,
  },
  status_counts: [{ name: "succeeded", count: 2 }],
  operation_counts: [{ name: "sql_generation", count: 3 }],
  operation_summaries: [],
  model_summaries: [],
  daily_usage: [],
};

describe("getMetricsDashboardViewState", () => {
  it("prioritizes error state over stale summary data", () => {
    expect(
      getMetricsDashboardViewState({
        error: "Could not load metrics.",
        isLoading: false,
        summary,
      }),
    ).toBe("error");
  });

  it("uses empty state only when there is no error, loading, or summary", () => {
    expect(
      getMetricsDashboardViewState({
        error: null,
        isLoading: false,
        summary: null,
      }),
    ).toBe("empty");
  });

  it("shows ready state when a summary is available", () => {
    expect(
      getMetricsDashboardViewState({
        error: null,
        isLoading: false,
        summary,
      }),
    ).toBe("ready");
  });
});
