import { describe, expect, it } from "vitest";

import {
  HTTP_PRODUCT_SIGNAL_TYPES,
  buildChartOverrideSignal,
  buildFollowupChipClickSignal,
} from "./productSignal";

describe("buildFollowupChipClickSignal", () => {
  it("captures the source message id and suggestion length only", () => {
    const body = buildFollowupChipClickSignal("msg-1", "Show me revenue by month", 2);
    expect(body).toEqual({
      signal_type: "followup_chip_click",
      context: {
        source_message_id: "msg-1",
        suggestion_index: 2,
        suggestion_length: "Show me revenue by month".length,
      },
    });
  });

  it("never sends the suggestion text itself", () => {
    const body = buildFollowupChipClickSignal("msg-2", "confidential prompt", 0);
    const serialized = JSON.stringify(body);
    expect(serialized).not.toContain("confidential prompt");
  });

  it("normalizes a negative index to zero", () => {
    const body = buildFollowupChipClickSignal("msg-1", "abc", -3);
    if (body.signal_type !== "followup_chip_click") {
      throw new Error("Expected followup_chip_click signal");
    }
    expect(body.context.suggestion_index).toBe(0);
  });

  it("truncates fractional indices", () => {
    const body = buildFollowupChipClickSignal("msg-1", "abc", 1.7);
    if (body.signal_type !== "followup_chip_click") {
      throw new Error("Expected followup_chip_click signal");
    }
    expect(body.context.suggestion_index).toBe(1);
  });
});

describe("buildChartOverrideSignal", () => {
  it("captures the planner-suggested type and chosen view", () => {
    const body = buildChartOverrideSignal("msg-1", "bar", "table");
    expect(body).toEqual({
      signal_type: "chart_override",
      context: {
        source_message_id: "msg-1",
        planned_chart_type: "bar",
        chosen_view: "table",
      },
    });
  });

  it("accepts the chart choice too so returning to the chart records evenly", () => {
    const body = buildChartOverrideSignal("msg-1", "bar", "chart");
    if (body.signal_type !== "chart_override") {
      throw new Error("Expected chart_override signal");
    }
    expect(body.context.chosen_view).toBe("chart");
  });
});

describe("HTTP_PRODUCT_SIGNAL_TYPES", () => {
  it("lists exactly the two frontend-safe types", () => {
    expect([...HTTP_PRODUCT_SIGNAL_TYPES]).toEqual([
      "followup_chip_click",
      "chart_override",
    ]);
  });
});
