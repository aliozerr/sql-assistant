import { RotateCcw } from "lucide-react";

import { FormError } from "./FormError";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { useConfirm } from "./ConfirmDialog";
import type { WorkspaceMetricsSummary } from "./types";

const METRIC_COLORS = ["#e85d3a", "#0f766e", "#2563eb", "#a16207", "#7c3aed", "#be123c"];

type MetricsDashboardProps = {
  error: string | null;
  isLoading: boolean;
  isResetting?: boolean;
  onReset?: () => void;
  summary: WorkspaceMetricsSummary | null;
};

type MetricsDashboardViewState = "empty" | "error" | "loading" | "ready";

export function MetricsDashboard({
  error,
  isLoading,
  isResetting = false,
  onReset,
  summary,
}: MetricsDashboardProps) {
  const confirm = useConfirm();
  const viewState = getMetricsDashboardViewState({ error, isLoading, summary });
  const totals = summary?.totals;
  const dailyUsage = summary?.daily_usage ?? [];
  const operationSummaries = summary?.operation_summaries ?? [];
  const modelSummaries = summary?.model_summaries ?? [];
  const statusCounts = summary?.status_counts ?? [];

  return (
    <section className="metrics-section" id="metrics" aria-label="Workspace metrics">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Metrics</p>
          <h3>Workspace usage and latency</h3>
        </div>
        <div className="metrics-heading-actions">
          <span>
            {viewState === "error"
              ? "Error"
              : isLoading
                ? "Loading"
                : `${totals?.event_count ?? 0} events`}
          </span>
          {onReset ? (
            <button
              className="ghost-button compact danger"
              disabled={isResetting || isLoading || (totals?.event_count ?? 0) === 0}
              onClick={() => {
                void (async () => {
                  const confirmed = await confirm({
                    title: "Reset usage metrics",
                    message:
                      "Reset all usage metrics for this workspace? This permanently " +
                      "deletes recorded usage events and cannot be undone.",
                    confirmLabel: "Reset metrics",
                    tone: "danger",
                  });
                  if (confirmed) {
                    onReset();
                  }
                })();
              }}
              type="button"
            >
              <RotateCcw size={15} />
              {isResetting ? "Resetting" : "Reset metrics"}
            </button>
          ) : null}
        </div>
      </div>

      {viewState === "error" ? <FormError>{error}</FormError> : null}

      {viewState === "error" ? null : (
        <>
          <div className="metrics-card-grid" aria-label="Metrics totals">
            <MetricCard label="Success rate" value={formatPercent(totals?.success_rate)} />
            <MetricCard label="Total tokens" value={formatInteger(totals?.total_tokens)} />
            <MetricCard
              label="Avg event latency"
              value={formatDuration(totals?.average_duration_ms)}
            />
            <MetricCard label="Failed events" value={formatInteger(totals?.failed_count)} />
          </div>

          {viewState === "empty" ? (
            <p className="empty-state">No metrics summary loaded yet.</p>
          ) : null}

          <div className="metrics-chart-grid">
            <article className="metrics-panel">
              <div className="metrics-panel-heading">
                <strong>Token usage over time</strong>
                <small>{dailyUsage.length} days</small>
              </div>
              <div className="metrics-chart-frame">
                <ResponsiveContainer height={250} width="100%">
                  <LineChart data={dailyUsage}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="date" tickLine={false} />
                    <YAxis tickLine={false} width={58} />
                    <Tooltip formatter={(value) => formatTooltipValue(value)} />
                    <Line
                      dataKey="total_tokens"
                      dot={{ r: 3 }}
                      stroke={METRIC_COLORS[2]}
                      strokeWidth={2.5}
                      type="monotone"
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </article>

            <article className="metrics-panel">
              <div className="metrics-panel-heading">
                <strong>Operation breakdown</strong>
                <small>{operationSummaries.length} operations</small>
              </div>
              <div className="metrics-chart-frame">
                <ResponsiveContainer height={250} width="100%">
                  <BarChart barCategoryGap="28%" data={operationSummaries}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="operation_type" tickLine={false} />
                    <YAxis allowDecimals={false} tickLine={false} width={58} />
                    <Tooltip formatter={(value) => formatTooltipValue(value)} />
                    <Bar
                      dataKey="event_count"
                      fill={METRIC_COLORS[0]}
                      maxBarSize={56}
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="metrics-model-list" aria-label="Operation latency percentiles">
                {operationSummaries.length === 0 ? (
                  <p className="empty-state">No operation usage yet.</p>
                ) : null}
                {operationSummaries.map((operationSummary) => (
                  <div
                    className="metrics-model-row metrics-operation-row"
                    key={operationSummary.operation_type}
                  >
                    <div>
                      <strong>{operationSummary.operation_type}</strong>
                      <small>{operationSummary.event_count} events</small>
                    </div>
                    <span>avg {formatDuration(operationSummary.average_duration_ms)}</span>
                    <span>p50 {formatDuration(operationSummary.p50_duration_ms)}</span>
                    <span>p95 {formatDuration(operationSummary.p95_duration_ms)}</span>
                  </div>
                ))}
              </div>
            </article>

            <article className="metrics-panel">
              <div className="metrics-panel-heading">
                <strong>Status split</strong>
                <small>{statusCounts.length} statuses</small>
              </div>
              <div className="metrics-chart-frame">
                <ResponsiveContainer height={250} width="100%">
                  <PieChart>
                    <Tooltip formatter={(value) => formatTooltipValue(value)} />
                    <Pie
                      cx="50%"
                      cy="50%"
                      data={statusCounts}
                      dataKey="count"
                      innerRadius={56}
                      label={({ name, percent }) =>
                        `${String(name)} ${formatPercent(Number(percent))}`
                      }
                      labelLine={{ stroke: "#b8aea3", strokeWidth: 1.3 }}
                      nameKey="name"
                      outerRadius={92}
                      paddingAngle={2}
                    >
                      {statusCounts.map((count, index) => (
                        <Cell
                          fill={METRIC_COLORS[index % METRIC_COLORS.length]}
                          key={`status-${count.name}`}
                        />
                      ))}
                    </Pie>
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </article>

            <article className="metrics-panel">
              <div className="metrics-panel-heading">
                <strong>Provider and model comparison</strong>
                <small>{modelSummaries.length} models</small>
              </div>
              <div className="metrics-model-list metrics-model-list-scroll">
                {modelSummaries.length === 0 ? (
                  <p className="empty-state">No model usage yet.</p>
                ) : null}
                {modelSummaries.map((modelSummary) => (
                  <div
                    className="metrics-model-row"
                    key={`${modelSummary.provider_type ?? "unknown"}-${modelSummary.model ?? "none"}`}
                  >
                    <div>
                      <strong>{modelSummary.model ?? "unknown model"}</strong>
                      <small>{modelSummary.provider_type ?? "unknown provider"}</small>
                    </div>
                    <span>{modelSummary.event_count}</span>
                    <span>{formatInteger(modelSummary.total_tokens)}</span>
                    <span>{formatDuration(modelSummary.average_duration_ms)}</span>
                  </div>
                ))}
              </div>
            </article>
          </div>
        </>
      )}
    </section>
  );
}

export function getMetricsDashboardViewState({
  error,
  isLoading,
  summary,
}: MetricsDashboardProps): MetricsDashboardViewState {
  if (error !== null) {
    return "error";
  }
  if (summary !== null) {
    return "ready";
  }
  if (isLoading) {
    return "loading";
  }
  return "empty";
}

function MetricCard({ label, value }: { label: string; value: string }) {
  return (
    <article className="metrics-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}

function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "n/a";
  }
  return `${Math.round(value * 1000) / 10}%`;
}

function formatInteger(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "n/a";
  }
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(value);
}

function formatDuration(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "n/a";
  }
  return `${formatInteger(value)} ms`;
}

function formatTooltipValue(value: unknown): string {
  if (typeof value === "number") {
    return formatInteger(value);
  }
  return String(value);
}
