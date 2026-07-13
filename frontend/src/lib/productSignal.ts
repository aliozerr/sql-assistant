// Pure builders for the two frontend-originated product signal payloads.
// Extracted so they can be unit-tested without React or the fetch mock.

import type {
  ChartOverrideContext,
  FollowupChipClickContext,
  HttpProductSignalType,
} from "../types";

/**
 * Signal payload sent to ``POST /workspaces/{id}/product-signals`` — only the
 * two whitelisted types are constructible from the frontend.
 */
export type ProductSignalRequestBody =
  | {
      signal_type: "followup_chip_click";
      context: FollowupChipClickContext;
    }
  | {
      signal_type: "chart_override";
      context: ChartOverrideContext;
    };

/**
 * Build a follow-up-chip-click signal from the message that produced the chip
 * and the specific suggestion string that was clicked.
 *
 * The suggestion text itself is never sent — only its length and its
 * zero-based index in the message's suggestions list — so a compromised or
 * eavesdropped signal can never reveal what the user asked next.
 */
export function buildFollowupChipClickSignal(
  sourceMessageId: string,
  suggestion: string,
  suggestionIndex: number,
): ProductSignalRequestBody {
  return {
    signal_type: "followup_chip_click",
    context: {
      source_message_id: sourceMessageId,
      suggestion_index: Math.max(0, Math.trunc(suggestionIndex)),
      suggestion_length: suggestion.length,
    },
  };
}

/**
 * Build a chart-override signal for a chart→table (or table→chart) toggle.
 *
 * ``chosenView`` is the view the user just selected; ``plannedChartType`` is
 * the chart type the planner had proposed (recorded so a persistent
 * mismatch shows up as a bias in the console).
 */
export function buildChartOverrideSignal(
  sourceMessageId: string,
  plannedChartType: string,
  chosenView: "chart" | "table",
): ProductSignalRequestBody {
  return {
    signal_type: "chart_override",
    context: {
      source_message_id: sourceMessageId,
      planned_chart_type: plannedChartType,
      chosen_view: chosenView,
    },
  };
}

/** Convenience — the set of signal types the frontend may send. */
export const HTTP_PRODUCT_SIGNAL_TYPES: readonly HttpProductSignalType[] = [
  "followup_chip_click",
  "chart_override",
];
