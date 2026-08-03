import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  formatChartDate,
  formatChartNumber,
  formatChartTick,
  formatChartValue,
  resolveChartLocale,
  truncateChartLabel,
  type ChartLocale,
} from "../../lib/chartFormat";
import {
  summarizePlatformUsage,
  toPlatformUsageSeries,
} from "../../lib/platformAdmin";
import type { PlatformOverview } from "../../types";
import { FormError } from "../../FormError";

// Series identity is fixed by slot (never cycled): calls use series 1, and
// errors use series 6 (the red status slot) since a failure count is a status.
const CALLS_COLOR = "var(--chart-series-1)";
const ERRORS_COLOR = "var(--chart-series-6)";
const OPERATION_COLOR = "var(--chart-series-1)";

export function PlatformOverviewPanel({
  overview,
  isLoading,
  error,
}: {
  overview: PlatformOverview | null;
  isLoading: boolean;
  error: string | null;
}) {
  const locale: ChartLocale = resolveChartLocale(
    null,
    typeof navigator === "undefined" ? null : navigator.language,
  );
  const totals = overview?.totals;
  const usageSeries = toPlatformUsageSeries(overview?.daily_usage ?? []);
  const usageTotals = summarizePlatformUsage(overview?.daily_usage ?? []);
  const operationBreakdown = (overview?.operation_breakdown ?? []).map((item) => ({
    ...item,
    label: truncateChartLabel(item.operation_type, 22),
  }));

  return (
    <section className="platform-overview" aria-label="Platform overview">
      {error ? <FormError>{error}</FormError> : null}

      <div className="platform-stat-grid" aria-label="Platform totals">
        <StatTile label="Total users" value={formatCount(totals?.user_count, locale)} />
        <StatTile label="Active users" value={formatCount(totals?.active_user_count, locale)} />
        <StatTile label="Workspaces" value={formatCount(totals?.workspace_count, locale)} />
        <StatTile
          label="Database connections"
          value={formatCount(totals?.database_connection_count, locale)}
        />
        <StatTile
          label="LLM connections"
          value={formatCount(totals?.llm_connection_count, locale)}
        />
      </div>

      {overview === null && isLoading ? (
        <p className="empty-state">Loading platform overview…</p>
      ) : null}

      {overview !== null ? (
        <div className="platform-chart-grid">
          <article className="metrics-panel">
            <div className="metrics-panel-heading">
              <strong>Usage over time</strong>
              <small>{overview.usage_window_days} days</small>
            </div>
            <div className="metrics-chart-frame">
              <ResponsiveContainer height={250} width="100%">
                <LineChart data={usageSeries} margin={{ top: 8, right: 16, bottom: 4, left: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis
                    dataKey="date"
                    minTickGap={28}
                    tickFormatter={(value) => formatChartDate(String(value), locale)}
                    tickLine={false}
                  />
                  <YAxis
                    allowDecimals={false}
                    tickFormatter={(value) => formatChartTick(Number(value), locale)}
                    tickLine={false}
                    width={52}
                  />
                  <Tooltip
                    formatter={(value, name) => [formatChartValue(value, locale), name]}
                    labelFormatter={(label) => formatChartDate(String(label), locale)}
                  />
                  <Legend />
                  <Line
                    dataKey="calls"
                    dot={false}
                    name="API calls"
                    stroke={CALLS_COLOR}
                    strokeWidth={2}
                    type="monotone"
                  />
                  <Line
                    dataKey="errors"
                    dot={false}
                    name="Errors"
                    stroke={ERRORS_COLOR}
                    strokeWidth={2}
                    type="monotone"
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <p className="platform-chart-caption">
              {formatChartNumber(usageTotals.totalCalls, locale)} calls ·{" "}
              {formatChartNumber(usageTotals.totalErrors, locale)} errors ·{" "}
              {formatChartNumber(usageTotals.totalTokens, locale)} tokens in this window.
            </p>
          </article>

          <article className="metrics-panel">
            <div className="metrics-panel-heading">
              <strong>Operation breakdown</strong>
              <small>{overview.operation_window_days} days</small>
            </div>
            <div className="metrics-chart-frame">
              <ResponsiveContainer height={250} width="100%">
                <BarChart
                  data={operationBreakdown}
                  layout="vertical"
                  margin={{ top: 8, right: 16, bottom: 4, left: 4 }}
                >
                  <CartesianGrid horizontal={false} strokeDasharray="3 3" />
                  <XAxis
                    allowDecimals={false}
                    tickFormatter={(value) => formatChartTick(Number(value), locale)}
                    tickLine={false}
                    type="number"
                  />
                  <YAxis
                    dataKey="label"
                    tickLine={false}
                    type="category"
                    width={140}
                  />
                  <Tooltip
                    cursor={{ fill: "var(--chart-grid)" }}
                    formatter={(value) => [formatChartValue(value, locale), "Events"]}
                  />
                  <Bar dataKey="count" fill={OPERATION_COLOR} maxBarSize={22} radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            {operationBreakdown.length === 0 ? (
              <p className="empty-state">No operations recorded in this window.</p>
            ) : null}
          </article>
        </div>
      ) : null}
    </section>
  );
}

function StatTile({ label, value }: { label: string; value: string }) {
  return (
    <article className="metrics-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}

function formatCount(value: number | null | undefined, locale: ChartLocale): string {
  if (value === null || value === undefined) {
    return "—";
  }
  return formatChartNumber(value, locale);
}
