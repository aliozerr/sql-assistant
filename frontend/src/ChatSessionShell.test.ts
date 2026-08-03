import { describe, expect, it } from "vitest";
import { Area, Bar, Line, Scatter } from "recharts";
import { isValidElement } from "react";
import type { ReactElement, ReactNode } from "react";

import {
  canRenderVisualization,
  formatCellValue,
  getClarification,
  getEditableGeneratedSql,
  getFollowupSuggestions,
  getPhaseFourTraceInsights,
  getPolicyDenial,
  getVisualizationPlanPreview,
  numericValue,
} from "./ChatSessionShell";
import {
  VisualizationChart,
  chartRows,
  chartSeriesKeys,
  formatPieSliceCalloutLabel,
} from "./ChatVisualizationChart";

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

describe("getEditableGeneratedSql", () => {
  it("returns the generated SQL carried by assistant metadata", () => {
    expect(
      getEditableGeneratedSql({
        sql_generation: {
          sql: "SELECT country, SUM(revenue) FROM orders GROUP BY country",
          sql_hash: "sql-hash-123",
        },
      }),
    ).toBe("SELECT country, SUM(revenue) FROM orders GROUP BY country");
  });

  it("returns null when the message carries no SQL", () => {
    expect(getEditableGeneratedSql({})).toBeNull();
    expect(getEditableGeneratedSql({ sql_generation: {} })).toBeNull();
    expect(getEditableGeneratedSql({ sql_generation: { sql: null } })).toBeNull();
    expect(getEditableGeneratedSql({ sql_generation: { sql: "" } })).toBeNull();
    expect(getEditableGeneratedSql({ sql_generation: "not-an-object" })).toBeNull();
  });
});

describe("getFollowupSuggestions", () => {
  it("returns suggestions when the stage succeeded", () => {
    expect(
      getFollowupSuggestions({
        followup_suggestions: {
          status: "ok",
          suggestions: ["Break this down by month", "Show the top 10 only"],
        },
      }),
    ).toEqual(["Break this down by month", "Show the top 10 only"]);
  });

  it("returns nothing when the stage was skipped or failed", () => {
    expect(getFollowupSuggestions({})).toEqual([]);
    expect(
      getFollowupSuggestions({ followup_suggestions: { status: "skipped", suggestions: [] } }),
    ).toEqual([]);
    expect(
      getFollowupSuggestions({
        followup_suggestions: { status: "error", suggestions: ["stale"] },
      }),
    ).toEqual([]);
    expect(getFollowupSuggestions({ followup_suggestions: "not-an-object" })).toEqual([]);
    expect(getFollowupSuggestions({ followup_suggestions: { status: "ok" } })).toEqual([]);
  });

  it("drops non-string and blank entries defensively", () => {
    expect(
      getFollowupSuggestions({
        followup_suggestions: {
          status: "ok",
          suggestions: ["  Break this down by month  ", 42, "", "   ", null],
        },
      }),
    ).toEqual(["Break this down by month"]);
  });

  it("caps the rendered chips at three suggestions", () => {
    expect(
      getFollowupSuggestions({
        followup_suggestions: {
          status: "ok",
          suggestions: ["one", "two", "three", "four"],
        },
      }),
    ).toEqual(["one", "two", "three"]);
  });
});

describe("getClarification", () => {
  it("returns the clarifying question and reason for a clarification message", () => {
    expect(
      getClarification({
        query_pipeline_status: "needs_clarification",
        clarification: {
          question: "Which date column should I use for last month's sales?",
          reason: "The orders table has both order_date and ship_date.",
        },
      }),
    ).toEqual({
      question: "Which date column should I use for last month's sales?",
      reason: "The orders table has both order_date and ship_date.",
    });
  });

  it("returns a null reason when none was provided", () => {
    expect(
      getClarification({
        query_pipeline_status: "needs_clarification",
        clarification: { question: "Which metric did you mean?" },
      }),
    ).toEqual({ question: "Which metric did you mean?", reason: null });
  });

  it("returns null for non-clarification and malformed messages", () => {
    expect(getClarification({})).toBeNull();
    expect(
      getClarification({
        query_pipeline_status: "answered",
        clarification: { question: "ignored on answered turns" },
      }),
    ).toBeNull();
    expect(getClarification({ query_pipeline_status: "needs_clarification" })).toBeNull();
    expect(
      getClarification({
        query_pipeline_status: "needs_clarification",
        clarification: { question: "" },
      }),
    ).toBeNull();
    expect(
      getClarification({
        query_pipeline_status: "needs_clarification",
        clarification: "not-an-object",
      }),
    ).toBeNull();
  });

  it("keeps the SQL-trace and follow-up helpers empty on a clarification message", () => {
    const metadata = {
      query_pipeline_status: "needs_clarification",
      clarification: { question: "Which region?", reason: null },
      // Clarification turns still carry advisory schema/memory metadata; the
      // answer-only helpers must not treat it as an answered query.
      memory_retrieval: { status: "no_match", backend: "none" },
    };
    expect(getFollowupSuggestions(metadata)).toEqual([]);
    expect(getEditableGeneratedSql(metadata)).toBeNull();
  });
});

describe("getPolicyDenial", () => {
  it("returns the policy violations for a denied message", () => {
    expect(
      getPolicyDenial({
        query_pipeline_status: "policy_denied",
        data_access_policy: {
          status: "denied",
          violations: ["Access to column 'orders.country' is denied by policy."],
          rule_count: 1,
        },
      }),
    ).toEqual({
      violations: ["Access to column 'orders.country' is denied by policy."],
    });
  });

  it("classifies a denied message even without policy metadata", () => {
    expect(getPolicyDenial({ query_pipeline_status: "policy_denied" })).toEqual({
      violations: [],
    });
  });

  it("returns null for every other pipeline status", () => {
    expect(getPolicyDenial({})).toBeNull();
    expect(
      getPolicyDenial({
        query_pipeline_status: "answered",
        data_access_policy: { status: "allowed", violations: [], rule_count: 1 },
      }),
    ).toBeNull();
  });

  it("keeps the follow-up chips empty on a denied message", () => {
    const metadata = {
      query_pipeline_status: "policy_denied",
      data_access_policy: { status: "denied", violations: [], rule_count: 1 },
      // Denied turns stop before execution, so no follow-up stage ever ran.
    };
    expect(getFollowupSuggestions(metadata)).toEqual([]);
  });
});

describe("policy trace insights", () => {
  it("shows a denied policy decision with its violations", () => {
    const insights = getPhaseFourTraceInsights({
      data_access_policy: {
        status: "denied",
        violations: ["Access to table 'salaries' is denied by policy."],
        rule_count: 2,
      },
    });

    expect(insights).toContainEqual({
      label: "Policy",
      tone: "danger",
      value: "Denied",
      detail: "2 rules",
      notes: ["Access to table 'salaries' is denied by policy."],
    });
  });

  it("shows an owner bypass on an allowed decision", () => {
    const insights = getPhaseFourTraceInsights({
      data_access_policy: {
        status: "allowed",
        violations: [],
        rule_count: 1,
        bypass_reason: "workspace_manager",
      },
    });

    expect(insights).toContainEqual({
      label: "Policy",
      tone: "success",
      value: "Allowed",
      detail: "1 rule · Bypass: Workspace Manager",
      notes: [],
    });
  });

  it("shows not applicable as neutral without details", () => {
    const insights = getPhaseFourTraceInsights({
      data_access_policy: { status: "not_applicable", violations: [], rule_count: 0 },
    });

    expect(insights).toContainEqual({
      label: "Policy",
      tone: "neutral",
      value: "Not Applicable",
      detail: "0 rules",
      notes: [],
    });
  });

  it("omits the policy card when the gate never ran", () => {
    const insights = getPhaseFourTraceInsights({
      query_safety: { status: "passed", warnings: [] },
    });

    expect(insights.map((insight) => insight.label)).not.toContain("Policy");
  });
});

describe("visualization metadata helpers", () => {
  const result = {
    columns: ["country", "revenue"],
    durationMs: 12,
    rowCount: 2,
    rowLimit: 100,
    rows: [
      { country: "TR", revenue: 120 },
      { country: "US", revenue: "90" },
    ],
  };

  it("extracts backend-validated chart metadata", () => {
    const visualization = getVisualizationPlanPreview({
      visualization: {
        status: "chart",
        chart_type: "bar",
        confidence: 0.86,
        title: "Revenue by country",
        reason: "The result compares revenue by country.",
        encoding: {
          x: { field: "country", type: "nominal" },
          y: { field: "revenue", type: "quantitative" },
        },
        sort: { field: "revenue", direction: "descending" },
        limits: { max_categories: 10 },
      },
    });

    expect(visualization).toEqual({
      chartType: "bar",
      confidence: 0.86,
      encoding: {
        x: { field: "country", type: "nominal" },
        y: { field: "revenue", type: "quantitative" },
      },
      limits: { max_categories: 10 },
      reason: "The result compares revenue by country.",
      sort: { field: "revenue", direction: "descending" },
      title: "Revenue by country",
    });
    expect(visualization && canRenderVisualization(visualization, result)).toBe(true);
  });

  it("ignores table fallback visualization metadata", () => {
    expect(
      getVisualizationPlanPreview({
        visualization: {
          status: "table_only",
          chart_type: "table",
          confidence: 0,
          title: "Result table",
          reason: "Fallback.",
          encoding: {},
        },
      }),
    ).toBeNull();
  });

  it("does not render charts that reference missing fields", () => {
    const visualization = getVisualizationPlanPreview({
      visualization: {
        status: "chart",
        chart_type: "bar",
        confidence: 0.86,
        title: "Revenue by country",
        reason: "The result compares revenue by country.",
        encoding: {
          x: { field: "country", type: "nominal" },
          y: { field: "profit", type: "quantitative" },
        },
      },
    });

    expect(visualization).not.toBeNull();
    expect(visualization && canRenderVisualization(visualization, result)).toBe(false);
  });

  it("does not render table chart metadata as a chart", () => {
    const visualization = getVisualizationPlanPreview({
      visualization: {
        status: "chart",
        chart_type: "table",
        confidence: 0.4,
        title: "Result table",
        reason: "The planner requested a table chart.",
        encoding: {},
      },
    });

    expect(visualization).not.toBeNull();
    expect(visualization && canRenderVisualization(visualization, result)).toBe(false);
  });

  it("requires a single numeric row before rendering metric charts", () => {
    const visualization = getVisualizationPlanPreview({
      visualization: {
        status: "chart",
        chart_type: "metric",
        confidence: 0.9,
        title: "Revenue",
        reason: "The result is a KPI.",
        encoding: {
          value: { field: "revenue", type: "quantitative" },
        },
      },
    });

    expect(visualization).not.toBeNull();
    expect(visualization && canRenderVisualization(visualization, result)).toBe(false);
    expect(
      visualization &&
        canRenderVisualization(visualization, {
          ...result,
          rowCount: 1,
          rows: [{ country: "TR", revenue: 120 }],
        }),
    ).toBe(true);
  });

  it("loads the lazy chart module path", async () => {
    const module = await import("./ChatVisualizationChart");

    expect(module.VisualizationChart).toBeTypeOf("function");
  });

  it("sorts, limits, and groups series chart rows", () => {
    const rows = chartRows(
      {
        columns: ["quarter", "region", "revenue"],
        durationMs: 12,
        rowCount: 4,
        rowLimit: 100,
        rows: [
          { quarter: "Q1", region: "TR", revenue: 120 },
          { quarter: "Q1", region: "US", revenue: 90 },
          { quarter: "Q2", region: "TR", revenue: 140 },
          { quarter: "Q2", region: "US", revenue: 110 },
        ],
      },
      {
        chartType: "bar",
        confidence: 0.86,
        encoding: {
          x: { field: "quarter", type: "nominal" },
          y: { field: "revenue", type: "quantitative" },
          series: { field: "region", type: "nominal" },
        },
        limits: { max_categories: 1 },
        reason: "The result compares revenue by quarter and region.",
        sort: { field: "quarter", direction: "descending" },
        title: "Revenue by quarter",
      },
      ["quarter", "revenue"],
      "region",
    );

    expect(rows).toEqual([{ quarter: "Q2", TR: 140, US: 110 }]);
    expect(chartSeriesKeys(rows, "quarter")).toEqual(["TR", "US"]);
  });

  it("sums duplicate categories instead of dropping them (pie)", () => {
    // Two "Beverages" rows must combine to 30, not silently keep the last (20).
    const rows = chartRows(
      {
        columns: ["category", "revenue"],
        durationMs: 4,
        rowCount: 3,
        rowLimit: 100,
        rows: [
          { category: "Beverages", revenue: 10 },
          { category: "Produce", revenue: 5 },
          { category: "Beverages", revenue: 20 },
        ],
      },
      {
        chartType: "pie",
        confidence: 0.8,
        encoding: {
          category: { field: "category", type: "nominal" },
          value: { field: "revenue", type: "quantitative" },
        },
        limits: {},
        reason: "Share of revenue by category.",
        sort: null,
        title: "Revenue share",
      },
      ["category", "revenue"],
      null,
    );

    expect(rows).toEqual([
      { category: "Beverages", revenue: 30 },
      { category: "Produce", revenue: 5 },
    ]);
  });

  it("keeps timestamps in the same minute as distinct points", () => {
    // 14:30:15 and 14:30:45 both render as "06/01/2026 14:30" (minute
    // granularity); keying by the raw value keeps them as two points instead of
    // merging into one.
    const rows = chartRows(
      {
        columns: ["ts", "hits", "channel"],
        durationMs: 4,
        rowCount: 2,
        rowLimit: 100,
        rows: [
          { ts: "2026-06-01T14:30:15", hits: 1, channel: "web" },
          { ts: "2026-06-01T14:30:45", hits: 2, channel: "web" },
        ],
      },
      {
        chartType: "bar",
        confidence: 0.8,
        encoding: {
          x: { field: "ts", type: "temporal" },
          y: { field: "hits", type: "quantitative" },
          series: { field: "channel", type: "nominal" },
        },
        limits: {},
        reason: "Hits over time by channel.",
        sort: null,
        title: "Hits per minute",
      },
      ["ts", "hits"],
      "channel",
    );

    expect(rows).toEqual([
      { ts: "06/01/2026 14:30", web: 1 },
      { ts: "06/01/2026 14:30", web: 2 },
    ]);
  });

  it("sums a repeated category+series pair in a pivoted chart", () => {
    const rows = chartRows(
      {
        columns: ["quarter", "region", "revenue"],
        durationMs: 4,
        rowCount: 3,
        rowLimit: 100,
        rows: [
          { quarter: "Q1", region: "TR", revenue: 10 },
          { quarter: "Q1", region: "TR", revenue: 5 },
          { quarter: "Q1", region: "US", revenue: 20 },
        ],
      },
      {
        chartType: "bar",
        confidence: 0.8,
        encoding: {
          x: { field: "quarter", type: "nominal" },
          y: { field: "revenue", type: "quantitative" },
          series: { field: "region", type: "nominal" },
        },
        limits: {},
        reason: "Revenue by quarter and region.",
        sort: null,
        title: "Revenue by quarter",
      },
      ["quarter", "revenue"],
      "region",
    );

    expect(rows).toEqual([{ quarter: "Q1", TR: 15, US: 20 }]);
  });

  // Walk a chart element tree without executing hook-carrying components: only
  // hook-free function components (the per-family renderers) are invoked, and
  // everything else is inspected through props.children.
  function collectMarkTypes(node: ReactNode, depth = 0): unknown[] {
    if (depth > 12 || node === null || node === undefined) {
      return [];
    }
    if (Array.isArray(node)) {
      return node.flatMap((child) => collectMarkTypes(child, depth + 1));
    }
    if (!isValidElement(node)) {
      return [];
    }
    const element = node as ReactElement<{ children?: ReactNode }>;
    const marks: unknown[] = [element.type];
    return marks.concat(collectMarkTypes(element.props.children, depth + 1));
  }

  function chartMarkTypes(visualization: {
    chartType: string;
    confidence: number;
    encoding: Record<string, { field: string; type: string }>;
    limits: Record<string, number>;
    reason: string;
    sort: null;
    title: string;
  }): unknown[] {
    const rendered = VisualizationChart({
      result: {
        columns: ["quarter", "region", "revenue", "order_count"],
        durationMs: 12,
        rowCount: 4,
        rowLimit: 100,
        rows: [
          { quarter: "Q1", region: "TR", revenue: 120, order_count: 12 },
          { quarter: "Q1", region: "US", revenue: 90, order_count: 8 },
          { quarter: "Q2", region: "TR", revenue: 140, order_count: 15 },
          { quarter: "Q2", region: "US", revenue: 110, order_count: 9 },
        ],
      },
      visualization,
    });
    if (!isValidElement(rendered) || typeof rendered.type !== "function") {
      return [];
    }
    // The family renderer is hook-free by design; execute it to obtain the
    // ChartFrame element, then inspect the tree without further execution.
    const familyRenderer = rendered.type as (props: unknown) => ReactNode;
    return collectMarkTypes(familyRenderer(rendered.props));
  }

  it("draws the right marks for every new chart type", () => {
    const base = {
      confidence: 0.8,
      limits: {},
      reason: "test",
      sort: null,
      title: "Test chart",
    };
    const breakdownEncoding = {
      x: { field: "quarter", type: "nominal" },
      y: { field: "revenue", type: "quantitative" },
      series: { field: "region", type: "nominal" },
    };

    const stackedMarks = chartMarkTypes({
      ...base,
      chartType: "stacked_bar",
      encoding: breakdownEncoding,
    });
    expect(stackedMarks.filter((mark) => mark === Bar)).toHaveLength(2);

    const groupedMarks = chartMarkTypes({
      ...base,
      chartType: "grouped_bar",
      encoding: breakdownEncoding,
    });
    expect(groupedMarks.filter((mark) => mark === Bar)).toHaveLength(2);

    const areaMarks = chartMarkTypes({
      ...base,
      chartType: "area",
      encoding: {
        x: { field: "quarter", type: "nominal" },
        y: { field: "revenue", type: "quantitative" },
      },
    });
    expect(areaMarks).toContain(Area);

    const scatterMarks = chartMarkTypes({
      ...base,
      chartType: "scatter",
      encoding: {
        x: { field: "revenue", type: "quantitative" },
        y: { field: "order_count", type: "quantitative" },
      },
    });
    expect(scatterMarks).toContain(Scatter);

    const comboMarks = chartMarkTypes({
      ...base,
      chartType: "combo",
      encoding: {
        x: { field: "quarter", type: "nominal" },
        y: { field: "revenue", type: "quantitative" },
        y2: { field: "order_count", type: "quantitative" },
      },
    });
    expect(comboMarks).toContain(Bar);
    expect(comboMarks).toContain(Line);
  });

  it("gates the new chart types on their required encodings", () => {
    const breakdownResult = {
      columns: ["quarter", "region", "revenue"],
      durationMs: 12,
      rowCount: 4,
      rowLimit: 100,
      rows: [
        { quarter: "Q1", region: "TR", revenue: 120 },
        { quarter: "Q1", region: "US", revenue: 90 },
      ],
    };
    const base = {
      confidence: 0.8,
      limits: {},
      reason: "Two dimensions and a measure.",
      sort: null,
      title: "Revenue by quarter and region",
    };

    const stacked = {
      ...base,
      chartType: "stacked_bar",
      encoding: {
        x: { field: "quarter", type: "nominal" },
        y: { field: "revenue", type: "quantitative" },
        series: { field: "region", type: "nominal" },
      },
    };
    expect(canRenderVisualization(stacked, breakdownResult)).toBe(true);
    expect(
      canRenderVisualization(
        { ...stacked, encoding: { x: stacked.encoding.x, y: stacked.encoding.y } },
        breakdownResult,
      ),
    ).toBe(false);

    const scatter = {
      ...base,
      chartType: "scatter",
      encoding: {
        x: { field: "revenue", type: "quantitative" },
        y: { field: "revenue", type: "quantitative" },
      },
    };
    expect(canRenderVisualization(scatter, breakdownResult)).toBe(true);
    expect(
      canRenderVisualization(
        {
          ...scatter,
          encoding: {
            x: { field: "quarter", type: "quantitative" },
            y: { field: "revenue", type: "quantitative" },
          },
        },
        breakdownResult,
      ),
    ).toBe(false);

    const combo = {
      ...base,
      chartType: "combo",
      encoding: {
        x: { field: "quarter", type: "nominal" },
        y: { field: "revenue", type: "quantitative" },
        y2: { field: "missing_measure", type: "quantitative" },
      },
    };
    expect(canRenderVisualization(combo, breakdownResult)).toBe(false);

    const area = {
      ...base,
      chartType: "area",
      encoding: {
        x: { field: "quarter", type: "nominal" },
        y: { field: "revenue", type: "quantitative" },
      },
    };
    expect(canRenderVisualization(area, breakdownResult)).toBe(true);

    expect(
      canRenderVisualization({ ...area, chartType: "treemap" }, breakdownResult),
    ).toBe(false);
  });

  it("renders histogram charts without a category encoding", () => {
    const chart = VisualizationChart({
      result: {
        columns: ["OrderID", "OrderTotal"],
        durationMs: 12,
        rowCount: 3,
        rowLimit: 100,
        rows: [
          { OrderID: 1, OrderTotal: 12.5 },
          { OrderID: 2, OrderTotal: 80 },
          { OrderID: 3, OrderTotal: 156 },
        ],
      },
      visualization: {
        chartType: "histogram",
        confidence: 0.8,
        encoding: {
          value: { field: "OrderTotal", type: "quantitative" },
        },
        limits: {},
        reason: "Shows the distribution of order totals.",
        sort: null,
        title: "Order Total Distribution",
      },
    });

    expect(chart).not.toBeNull();
  });

  it("formats pie and donut slice callout labels per locale", () => {
    expect(
      formatPieSliceCalloutLabel({
        name: "Beverages",
        percent: 0.2055,
        value: 92163184.18,
      }),
    ).toBe("Beverages: 92,163,184.18 · 21%");
    expect(
      formatPieSliceCalloutLabel(
        {
          name: "Beverages",
          percent: 0.2055,
          value: 92163184.18,
        },
        "tr-TR",
      ),
    ).toBe("Beverages: 92.163.184,18 · 21%");
  });

  it("parses finite numeric values only", () => {
    expect(numericValue(42)).toBe(42);
    expect(numericValue("42.5")).toBe(42.5);
    expect(numericValue("not a number")).toBeNull();
    expect(numericValue(Number.NaN)).toBeNull();
  });

  it("shows visualization status in trace insights", () => {
    const insights = getPhaseFourTraceInsights({
      visualization: {
        status: "chart",
        chart_type: "bar",
        confidence: 0.86,
        fallback_reason: null,
        validation_warnings: [],
      },
    });

    expect(insights).toContainEqual({
      label: "Visualization",
      tone: "success",
      value: "Bar · 86%",
      detail: undefined,
      notes: [],
    });
  });

  it("shows result coverage warnings in trace insights", () => {
    const insights = getPhaseFourTraceInsights({
      result_coverage: {
        status: "warning",
        warnings: [
          "Result may not cover every staff row; staff has 3 rows but the query returned 2 rows.",
        ],
      },
    });

    expect(insights).toContainEqual({
      label: "Coverage",
      tone: "warning",
      value: "Warning",
      detail: "1 warning",
      notes: [
        "Result may not cover every staff row; staff has 3 rows but the query returned 2 rows.",
      ],
    });
  });

  it("shows visualization fallback reasons in trace insights", () => {
    const insights = getPhaseFourTraceInsights({
      visualization: {
        status: "table_only",
        chart_type: "table",
        confidence: 0,
        fallback_reason: "Visualization planner is disabled.",
        validation_warnings: ["Visualization planner is disabled."],
      },
    });

    expect(insights).toContainEqual({
      label: "Visualization",
      tone: "neutral",
      value: "Table Only",
      detail: "Visualization planner is disabled.",
      notes: [],
    });
  });
});
