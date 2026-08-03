import { FormError } from "./FormError";
import type { MaintenanceRunStatus, WorkspaceOperationalStatus } from "./types";

type OperationalStatusPanelProps = {
  error: string | null;
  isLoading: boolean;
  status: WorkspaceOperationalStatus | null;
};

export function OperationalStatusPanel({
  error,
  isLoading,
  status,
}: OperationalStatusPanelProps) {
  const maintenanceRuns = status?.maintenance_runs ?? [];

  return (
    <section className="operations-section" aria-label="Operational status">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Operations</p>
          <h3>Recent maintenance jobs</h3>
        </div>
        <span>{isLoading ? "Loading" : `${maintenanceRuns.length} runs`}</span>
      </div>

      {error ? <FormError>{error}</FormError> : null}
      {error === null && maintenanceRuns.length === 0 ? (
        <p className="empty-state">
          No workspace-scoped maintenance jobs recorded yet. Chat, LLM, and SQL
          execution events are tracked in usage metrics instead.
        </p>
      ) : null}

      {error === null && maintenanceRuns.length > 0 ? (
        <div className="operations-run-list">
          {maintenanceRuns.map((maintenanceRun) => (
            <article className="operations-run-card" key={maintenanceRun.id}>
              <div>
                <strong>{formatTaskName(maintenanceRun.task_name)}</strong>
                <small>
                  {formatTimestamp(maintenanceRun.started_at)} ·{" "}
                  {maintenanceRun.completed_at
                    ? formatTimestamp(maintenanceRun.completed_at)
                    : "in progress"}
                </small>
              </div>
              <span className={`operations-status-badge ${maintenanceRun.status}`}>
                {maintenanceRun.status}
              </span>
              <p>{formatMaintenanceRunSummary(maintenanceRun)}</p>
            </article>
          ))}
        </div>
      ) : null}
    </section>
  );
}

export function formatMaintenanceRunSummary(
  maintenanceRun: MaintenanceRunStatus,
): string {
  const summaryEntries = Object.entries(maintenanceRun.summary)
    .filter(([, value]) => typeof value === "number" || typeof value === "boolean")
    .slice(0, 4)
    .map(([key, value]) => `${formatTaskName(key)}: ${String(value)}`);
  if (maintenanceRun.error_code) {
    summaryEntries.push(`Error: ${maintenanceRun.error_code}`);
  }
  return summaryEntries.length > 0 ? summaryEntries.join(" · ") : "No summary details.";
}

function formatTaskName(value: string): string {
  return value
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function formatTimestamp(value: string): string {
  const timestamp = Date.parse(value);
  if (Number.isNaN(timestamp)) {
    return value;
  }
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(timestamp);
}
