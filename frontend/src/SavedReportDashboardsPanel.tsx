import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { ArrowLeft, LayoutDashboard, Plus, RefreshCw, Trash2 } from "lucide-react";

import { canRenderVisualization, getVisualizationPlanPreview } from "./ChatSessionShell";
import { ResultExportActions } from "./ResultExportActions";
import {
  createDashboard,
  deleteDashboard,
  listDashboards,
  listSavedReports,
  runSavedReport,
} from "./lib/api";
import { resolveChartLocale } from "./lib/chartFormat";
import type { ChartLocale } from "./lib/chartFormat";
import type { Dashboard, ResponseLanguage, SavedReport, SavedReportRunResult } from "./types";

const LazyVisualizationChart = lazy(() =>
  import("./ChatVisualizationChart").then((module) => ({ default: module.VisualizationChart })),
);

type DashboardsPanelProps = {
  accessToken: string;
  responseLanguage?: ResponseLanguage;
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
  accessToken,
  chartLocale,
  workspaceId,
  report,
}: {
  accessToken: string;
  chartLocale: ChartLocale;
  workspaceId: string;
  report: SavedReport;
}): ReactNode {
  const [result, setResult] = useState<SavedReportRunResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [showChart, setShowChart] = useState(true);

  const run = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setResult(await runSavedReport(accessToken, workspaceId, report.id));
    } catch (caught) {
      setError(errorMessage(caught));
      setResult(null);
    } finally {
      setIsLoading(false);
    }
  }, [accessToken, workspaceId, report.id]);

  useEffect(() => {
    void run();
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
  accessToken,
  responseLanguage,
  workspaceId,
}: DashboardsPanelProps): ReactNode {
  const chartLocale = resolveChartLocale(
    responseLanguage,
    typeof navigator !== "undefined" ? navigator.language : null,
  );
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

  const load = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [loadedDashboards, loadedReports] = await Promise.all([
        listDashboards(accessToken, workspaceId),
        listSavedReports(accessToken, workspaceId),
      ]);
      setDashboards(loadedDashboards);
      setSavedReports(loadedReports);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setIsLoading(false);
    }
  }, [accessToken, workspaceId]);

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
      await createDashboard(accessToken, workspaceId, {
        name: newName.trim(),
        saved_report_ids: selectedReportIds,
      });
      setShowCreate(false);
      setNewName("");
      setSelectedReportIds([]);
      await load();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setIsSaving(false);
    }
  };

  const handleDelete = async (dashboard: Dashboard) => {
    setDeletingIds((current) => [...current, dashboard.id]);
    setError(null);
    try {
      await deleteDashboard(accessToken, workspaceId, dashboard.id);
      if (selectedId === dashboard.id) {
        setSelectedId(null);
      }
      await load();
    } catch (caught) {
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
                accessToken={accessToken}
                chartLocale={chartLocale}
                workspaceId={workspaceId}
                report={report}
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
