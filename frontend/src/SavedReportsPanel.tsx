import { Play, Trash2 } from "lucide-react";

import type { DatabaseConnection, SavedReport, SavedReportRunResult } from "./types";

type SavedReportsPanelProps = {
  reports: SavedReport[];
  databaseConnections: DatabaseConnection[];
  isLoading: boolean;
  error: string | null;
  runningReportId: string | null;
  reportRun: { id: string; result: SavedReportRunResult } | null;
  deletingReportIds: string[];
  onRun: (report: SavedReport) => void;
  onDelete: (report: SavedReport) => void;
};

function connectionName(connections: DatabaseConnection[], connectionId: string): string {
  return connections.find((connection) => connection.id === connectionId)?.name ?? "unknown";
}

function ResultTable({ result }: { result: SavedReportRunResult }) {
  if (result.columns.length === 0) {
    return <p className="empty-state">No columns returned.</p>;
  }
  const previewRows = result.rows.slice(0, 50);
  return (
    <div className="saved-report-result">
      <p className="saved-report-result-meta">
        {result.row_count} rows · {result.duration_ms} ms
        {result.rows.length > previewRows.length ? ` · showing first ${previewRows.length}` : ""}
      </p>
      <div className="saved-report-table-scroll">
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
    </div>
  );
}

function formatCell(value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

export function SavedReportsPanel({
  reports,
  databaseConnections,
  isLoading,
  error,
  runningReportId,
  reportRun,
  deletingReportIds,
  onRun,
  onDelete,
}: SavedReportsPanelProps) {
  return (
    <section className="saved-reports-section" id="reports" aria-label="Saved reports">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Reports</p>
          <h3>Saved questions you can re-run</h3>
        </div>
        {isLoading ? <span>Loading</span> : <span>{reports.length} reports</span>}
      </div>

      {error ? <p className="form-error">{error}</p> : null}

      {!isLoading && reports.length === 0 ? (
        <p className="empty-state">
          No saved reports yet. Answer a question in Chat, then use “Save report”.
        </p>
      ) : null}

      <div className="saved-report-list">
        {reports.map((report) => (
          <article className="saved-report-item" key={report.id}>
            <div className="saved-report-item-header">
              <div>
                <strong>{report.name}</strong>
                <p className="saved-report-question">{report.question}</p>
              </div>
              <div className="saved-report-actions">
                <button
                  className="ghost-button compact"
                  disabled={runningReportId === report.id}
                  onClick={() => onRun(report)}
                  type="button"
                >
                  <Play size={14} />
                  {runningReportId === report.id ? "Running" : "Run"}
                </button>
                <button
                  className="ghost-button compact danger"
                  disabled={deletingReportIds.includes(report.id)}
                  onClick={() => onDelete(report)}
                  type="button"
                >
                  <Trash2 size={14} />
                  Delete
                </button>
              </div>
            </div>
            <p className="saved-report-meta">
              {connectionName(databaseConnections, report.database_connection_id)} ·{" "}
              {new Date(report.created_at).toLocaleString()}
            </p>
            {reportRun && reportRun.id === report.id ? (
              <ResultTable result={reportRun.result} />
            ) : null}
          </article>
        ))}
      </div>
    </section>
  );
}
