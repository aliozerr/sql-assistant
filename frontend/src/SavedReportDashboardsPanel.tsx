import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ArrowLeft, LayoutDashboard, Plus, RefreshCw, Trash2 } from "lucide-react";

import { canRenderVisualization, getVisualizationPlanPreview } from "./ChatSessionShell";
import { ResultExportActions } from "./ResultExportActions";
import type { WithAuthenticatedSession } from "./app/deps";
import {
  createDashboard,
  deleteDashboard,
  listDashboards,
  listSavedReports,
  runSavedReport,
} from "./lib/api";
import { resolveChartLocale } from "./lib/chartFormat";
import type { ChartLocale } from "./lib/chartFormat";
import { createConcurrencyLimiter } from "./lib/concurrency";
import type { ConcurrencyLimiter } from "./lib/concurrency";
import type { Dashboard, ResponseLanguage, SavedReport, SavedReportRunResult } from "./types";

// Cap how many saved-report runs a single dashboard fires at the customer's
// database at once; the rest queue and start as slots free up. Opening a
// dashboard with dozens of reports must not launch dozens of simultaneous
// queries.
const DASHBOARD_RUN_CONCURRENCY = 5;

const LazyVisualizationChart = lazy(() =>
  import("./ChatVisualizationChart").then((module) => ({ default: module.VisualizationChart })),
);

type DashboardsPanelProps = {
  isCurrentWorkspace: (workspaceId: string) => boolean;
  responseLanguage?: ResponseLanguage;
  withAuthenticatedSession: WithAuthenticatedSession;
  workspaceId: string;
};

// Adapt a saved-report run into the shape the chat chart helpers expect, so a
// dashboard card can reuse the exact same (tested) visualization logic.
function toResultPreview(result: SavedReportRunResult) {
  return {
    columns: result.columns,
    rows: result.rows,
    rowCount: result.row_count,
    durationMs: result.duration_ms,
    rowLimit: null,
  };
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

function DashboardReportCard({
  chartLocale,
  isWorkspaceCurrent,
  limiter,
  report,
  runReport,
}: {
  chartLocale: ChartLocale;
  isWorkspaceCurrent: () => boolean;
  limiter: ConcurrencyLimiter;
  report: SavedReport;
  runReport: (reportId: string) => Promise<SavedReportRunResult>;
}): ReactNode {
  const [result, setResult] = useState<SavedReportRunResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [showChart, setShowChart] = useState(true);
  const aliveRef = useRef(true);

  const run = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      // Queue the run through the shared limiter so a large dashboard caps how
      // many queries hit the database at once. The card still renders the moment
      // its own run resolves, keeping the grid incremental.
      const runResult = await limiter.run(() => {
        // Skip the database hit entirely if this card was unmounted (dashboard
        // closed or switched) or the workspace changed while it waited in the
        // queue — the dashboard must not keep hammering a database the user has
        // navigated away from.
        if (!aliveRef.current || !isWorkspaceCurrent()) {
          return Promise.resolve(null);
        }
        return runReport(report.id);
      });
      if (!aliveRef.current || runResult === null) {
        return;
      }
      setResult(runResult);
    } catch (caught) {
      if (!aliveRef.current) {
        return;
      }
      setError(errorMessage(caught));
      setResult(null);
    } finally {
      if (aliveRef.current) {
        setIsLoading(false);
      }
    }
  }, [isWorkspaceCurrent, limiter, report.id, runReport]);

  useEffect(() => {
    aliveRef.current = true;
    void run();
    return () => {
      aliveRef.current = false;
    };
  }, [run]);

  const preview = result ? toResultPreview(result) : null;
  const plan = report.visualization
    ? getVisualizationPlanPreview({ visualization: report.visualization })
    : null;
  const canChart = plan !== null && preview !== null && canRenderVisualization(plan, preview);

  return (
    <article className="dashboard-card">
      <header className="dashboard-card-header">
        <strong title={report.question}>{report.name}</strong>
        <div className="dashboard-card-actions">
          {canChart ? (
            <div className="chat-result-toggle" aria-label="Card view">
              <button
                type="button"
                aria-pressed={showChart}
                className={showChart ? "active" : ""}
                onClick={() => setShowChart(true)}
              >
                Chart
              </button>
              <button
                type="button"
                aria-pressed={!showChart}
                className={!showChart ? "active" : ""}
                onClick={() => setShowChart(false)}
              >
                Table
              </button>
            </div>
          ) : null}
          <button
            type="button"
            className="ghost-button compact"
            onClick={() => void run()}
            disabled={isLoading}
            aria-label={`Refresh ${report.name}`}
          >
            <RefreshCw size={14} />
          </button>
        </div>
      </header>
      {isLoading ? (
        <p className="dashboard-card-status">Running…</p>
      ) : error ? (
        <p className="dashboard-card-status error">{error}</p>
      ) : result && preview ? (
        <div className="dashboard-card-body">
          {canChart && showChart && plan ? (
            <Suspense fallback={<div className="dashboard-card-status">Loading chart…</div>}>
              <LazyVisualizationChart locale={chartLocale} result={preview} visualization={plan} />
            </Suspense>
          ) : (
            <DashboardResultTable result={result} />
          )}
          <div className="dashboard-card-footer">
            <small>{result.row_count} rows</small>
            <ResultExportActions
              name={report.name}
              columns={result.columns}
              rows={result.rows}
            />
          </div>
        </div>
      ) : null}
    </article>
  );
}

function DashboardResultTable({ result }: { result: SavedReportRunResult }): ReactNode {
  if (result.columns.length === 0) {
    return <p className="dashboard-card-status">No columns returned.</p>;
  }
  const previewRows = result.rows.slice(0, 20);
  return (
    <div className="dashboard-table-scroll">
      <table className="saved-report-table">
        <thead>
          <tr>
            {result.columns.map((column) => (
              <th key={column}>{column}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {previewRows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {result.columns.map((column) => (
                <td key={column}>{formatCell(row[column])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function formatCell(value: unknown): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

export function SavedReportDashboardsPanel({
  isCurrentWorkspace,
  responseLanguage,
  withAuthenticatedSession,
  workspaceId,
}: DashboardsPanelProps): ReactNode {
  const chartLocale = resolveChartLocale(
    responseLanguage,
    typeof navigator !== "undefined" ? navigator.language : null,
  );
  // withAuthenticatedSession and isCurrentWorkspace are fresh closures every
  // render; hold them in refs so the memoized callbacks below stay stable (no
  // effect re-runs) while always reaching through the latest values. The wrapper
  // refreshes the access token on a 401, so a dashboard opened with an expired
  // token now recovers instead of failing; the workspace check lets a slow
  // response from a workspace the user has left be discarded.
  const withAuthenticatedSessionRef = useRef(withAuthenticatedSession);
  withAuthenticatedSessionRef.current = withAuthenticatedSession;
  const isCurrentWorkspaceRef = useRef(isCurrentWorkspace);
  isCurrentWorkspaceRef.current = isCurrentWorkspace;

  const [dashboards, setDashboards] = useState<Dashboard[]>([]);
  const [savedReports, setSavedReports] = useState<SavedReport[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [selectedReportIds, setSelectedReportIds] = useState<string[]>([]);
  const [isSaving, setIsSaving] = useState(false);
  const [deletingIds, setDeletingIds] = useState<string[]>([]);

  // A single authenticated report run, wrapped so a card can queue it. Both the
  // batch below (two idempotent reads) and this run go through
  // withAuthenticatedSession, so every dashboard request refreshes on a 401.
  const runReport = useCallback(
    (reportId: string): Promise<SavedReportRunResult> =>
      withAuthenticatedSessionRef.current((token) => runSavedReport(token, workspaceId, reportId)),
    [workspaceId],
  );

  // Stable per-workspace check the cards use to abandon a queued run when the
  // workspace has moved on.
  const isWorkspaceCurrent = useCallback(() => isCurrentWorkspaceRef.current(workspaceId), [
    workspaceId,
  ]);

  // One limiter per opened dashboard: opening a different dashboard (or workspace)
  // starts with a fresh, empty queue rather than inheriting the previous one.
  const reportRunLimiter = useMemo(
    () => createConcurrencyLimiter(DASHBOARD_RUN_CONCURRENCY),
    [selectedId, workspaceId],
  );

  const load = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [loadedDashboards, loadedReports] = await withAuthenticatedSessionRef.current((token) =>
        Promise.all([listDashboards(token, workspaceId), listSavedReports(token, workspaceId)]),
      );
      // The panel stays mounted across a workspace switch (only its prop
      // changes), so a slow load from the previous workspace could otherwise
      // overwrite the newly selected workspace's dashboards and reports.
      if (!isCurrentWorkspaceRef.current(workspaceId)) {
        return;
      }
      setDashboards(loadedDashboards);
      setSavedReports(loadedReports);
    } catch (caught) {
      if (!isCurrentWorkspaceRef.current(workspaceId)) {
        return;
      }
      setError(errorMessage(caught));
    } finally {
      if (isCurrentWorkspaceRef.current(workspaceId)) {
        setIsLoading(false);
      }
    }
  }, [workspaceId]);

  useEffect(() => {
    setSelectedId(null);
    void load();
  }, [load]);

  const reportsById = new Map(savedReports.map((report) => [report.id, report]));

  const toggleReport = (reportId: string) => {
    setSelectedReportIds((current) =>
      current.includes(reportId)
        ? current.filter((id) => id !== reportId)
        : [...current, reportId],
    );
  };

  const handleCreate = async () => {
    if (newName.trim().length === 0) {
      return;
    }
    setIsSaving(true);
    setError(null);
    try {
      await withAuthenticatedSessionRef.current((token) =>
        createDashboard(token, workspaceId, {
          name: newName.trim(),
          saved_report_ids: selectedReportIds,
        }),
      );
      if (!isCurrentWorkspaceRef.current(workspaceId)) {
        return;
      }
      setShowCreate(false);
      setNewName("");
      setSelectedReportIds([]);
      await load();
    } catch (caught) {
      if (!isCurrentWorkspaceRef.current(workspaceId)) {
        return;
      }
      setError(errorMessage(caught));
    } finally {
      if (isCurrentWorkspaceRef.current(workspaceId)) {
        setIsSaving(false);
      }
    }
  };

  const handleDelete = async (dashboard: Dashboard) => {
    setDeletingIds((current) => [...current, dashboard.id]);
    setError(null);
    try {
      await withAuthenticatedSessionRef.current((token) =>
        deleteDashboard(token, workspaceId, dashboard.id),
      );
      if (!isCurrentWorkspaceRef.current(workspaceId)) {
        return;
      }
      if (selectedId === dashboard.id) {
        setSelectedId(null);
      }
      await load();
    } catch (caught) {
      if (!isCurrentWorkspaceRef.current(workspaceId)) {
        return;
      }
      setError(errorMessage(caught));
    } finally {
      setDeletingIds((current) => current.filter((id) => id !== dashboard.id));
    }
  };

  const selected = dashboards.find((dashboard) => dashboard.id === selectedId) ?? null;

  if (selected) {
    const memberReports = selected.items
      .map((item) => reportsById.get(item.saved_report_id))
      .filter((report): report is SavedReport => report !== undefined);
    return (
      <section className="dashboards-panel">
        <div className="dashboards-detail-header">
          <button type="button" className="ghost-button compact" onClick={() => setSelectedId(null)}>
            <ArrowLeft size={14} />
            Back
          </button>
          <h3>{selected.name}</h3>
          <small>{memberReports.length} reports</small>
        </div>
        {memberReports.length === 0 ? (
          <p className="empty-state">This dashboard has no reports yet.</p>
        ) : (
          <div className="dashboards-grid">
            {memberReports.map((report) => (
              <DashboardReportCard
                key={report.id}
                chartLocale={chartLocale}
                isWorkspaceCurrent={isWorkspaceCurrent}
                limiter={reportRunLimiter}
                report={report}
                runReport={runReport}
              />
            ))}
          </div>
        )}
      </section>
    );
  }

  return (
    <section className="dashboards-panel">
      <div className="dashboards-list-header">
        <div>
          <h3>Dashboards</h3>
          <small>Group saved reports into a single live view.</small>
        </div>
        <button
          type="button"
          className="primary-button compact"
          onClick={() => setShowCreate((value) => !value)}
        >
          <Plus size={14} />
          New dashboard
        </button>
      </div>

      {error ? <p className="form-error">{error}</p> : null}

      {showCreate ? (
        <div className="dashboard-create-form">
          <label className="field-label" htmlFor="dashboard-name">
            Dashboard name
          </label>
          <input
            id="dashboard-name"
            className="text-input"
            value={newName}
            onChange={(event) => setNewName(event.target.value)}
            placeholder="e.g. Weekly overview"
            maxLength={120}
          />
          <p className="field-label">Reports</p>
          {savedReports.length === 0 ? (
            <p className="empty-state">No saved reports yet. Save a report first.</p>
          ) : (
            <ul className="dashboard-report-picker">
              {savedReports.map((report) => {
                const order = selectedReportIds.indexOf(report.id);
                return (
                  <li key={report.id}>
                    <label>
                      <input
                        type="checkbox"
                        checked={order !== -1}
                        onChange={() => toggleReport(report.id)}
                      />
                      <span>{report.name}</span>
                      {order !== -1 ? <span className="picker-order">{order + 1}</span> : null}
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
          <div className="dashboard-create-actions">
            <button
              type="button"
              className="primary-button compact"
              onClick={() => void handleCreate()}
              disabled={isSaving || newName.trim().length === 0}
            >
              {isSaving ? "Creating…" : "Create dashboard"}
            </button>
            <button
              type="button"
              className="ghost-button compact"
              onClick={() => setShowCreate(false)}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : null}

      {isLoading ? (
        <p className="dashboard-card-status">Loading…</p>
      ) : dashboards.length === 0 ? (
        <p className="empty-state">No dashboards yet. Create one to get started.</p>
      ) : (
        <ul className="dashboards-list">
          {dashboards.map((dashboard) => (
            <li key={dashboard.id} className="dashboards-list-item">
              <button
                type="button"
                className="dashboards-open-button"
                onClick={() => setSelectedId(dashboard.id)}
              >
                <LayoutDashboard size={16} />
                <span>{dashboard.name}</span>
                <small>{dashboard.items.length} reports</small>
              </button>
              <button
                type="button"
                className="ghost-button compact danger"
                onClick={() => void handleDelete(dashboard)}
                disabled={deletingIds.includes(dashboard.id)}
                aria-label={`Delete ${dashboard.name}`}
              >
                <Trash2 size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
