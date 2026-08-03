import { useState } from "react";
import { CalendarClock, Pause, Play, Plus, Trash2 } from "lucide-react";

import { FormError } from "./FormError";
import { ResultExportActions } from "./ResultExportActions";
import { ScrollableRegion } from "./ScrollableRegion";

import type {
  DatabaseConnection,
  ReportSchedule,
  SavedReport,
  SavedReportRunResult,
  ScheduleFrequency,
} from "./types";

export type ScheduleFormValues = {
  frequency: ScheduleFrequency;
  hour_utc: number;
  minute_utc: number;
  day_of_week: number | null;
  day_of_month: number | null;
  recipients: string[];
};

type SavedReportsPanelProps = {
  reports: SavedReport[];
  schedules: ReportSchedule[];
  databaseConnections: DatabaseConnection[];
  isLoading: boolean;
  error: string | null;
  runningReportId: string | null;
  reportRun: { id: string; result: SavedReportRunResult } | null;
  deletingReportIds: string[];
  savingScheduleReportId: string | null;
  busyScheduleIds: string[];
  onRun: (report: SavedReport) => void;
  onDelete: (report: SavedReport) => void;
  onCreateSchedule: (report: SavedReport, values: ScheduleFormValues) => void;
  onToggleSchedule: (schedule: ReportSchedule) => void;
  onDeleteSchedule: (schedule: ReportSchedule) => void;
};

const DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MINUTE_OPTIONS = [0, 15, 30, 45];

function connectionName(connections: DatabaseConnection[], connectionId: string): string {
  return connections.find((connection) => connection.id === connectionId)?.name ?? "unknown";
}

function formatTime(hour: number, minute: number): string {
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")} UTC`;
}

function describeCadence(schedule: ReportSchedule): string {
  const time = formatTime(schedule.hour_utc, schedule.minute_utc);
  if (schedule.frequency === "weekly") {
    const label = DAY_LABELS[schedule.day_of_week ?? 0] ?? "?";
    return `Weekly · ${label} · ${time}`;
  }
  if (schedule.frequency === "monthly") {
    return `Monthly · day ${schedule.day_of_month ?? 1} · ${time}`;
  }
  return `Daily · ${time}`;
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

function ResultTable({ result, name }: { result: SavedReportRunResult; name: string }) {
  if (result.columns.length === 0) {
    return <p className="empty-state">No columns returned.</p>;
  }
  const previewRows = result.rows.slice(0, 50);
  return (
    <div className="saved-report-result">
      <div className="saved-report-result-header">
        <p className="saved-report-result-meta">
          {result.row_count} rows · {result.duration_ms} ms
          {result.rows.length > previewRows.length ? ` · showing first ${previewRows.length}` : ""}
        </p>
        <ResultExportActions name={name} columns={result.columns} rows={result.rows} />
      </div>
      <ScrollableRegion className="saved-report-table-scroll" label="Saved report result table">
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
      </ScrollableRegion>
    </div>
  );
}

function ScheduleForm({
  isSaving,
  onCancel,
  onSubmit,
}: {
  isSaving: boolean;
  onCancel: () => void;
  onSubmit: (values: ScheduleFormValues) => void;
}) {
  const [frequency, setFrequency] = useState<ScheduleFrequency>("daily");
  const [hour, setHour] = useState(9);
  const [minute, setMinute] = useState(0);
  const [dayOfWeek, setDayOfWeek] = useState(0);
  const [dayOfMonth, setDayOfMonth] = useState(1);
  const [recipients, setRecipients] = useState("");

  const emails = recipients
    .split(",")
    .map((entry) => entry.trim())
    .filter(Boolean);

  return (
    <form
      className="schedule-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (emails.length === 0) {
          return;
        }
        onSubmit({
          frequency,
          hour_utc: hour,
          minute_utc: minute,
          day_of_week: frequency === "weekly" ? dayOfWeek : null,
          day_of_month: frequency === "monthly" ? dayOfMonth : null,
          recipients: emails,
        });
      }}
    >
      <div className="schedule-form-row">
        <label className="schedule-field">
          Frequency
          <select
            value={frequency}
            onChange={(event) => setFrequency(event.target.value as ScheduleFrequency)}
          >
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
          </select>
        </label>
        <label className="schedule-field">
          Hour (UTC)
          <input
            max={23}
            min={0}
            onChange={(event) => setHour(Number(event.target.value))}
            type="number"
            value={hour}
          />
        </label>
        <label className="schedule-field">
          Minute
          <select value={minute} onChange={(event) => setMinute(Number(event.target.value))}>
            {MINUTE_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {String(option).padStart(2, "0")}
              </option>
            ))}
          </select>
        </label>
        {frequency === "weekly" ? (
          <label className="schedule-field">
            Day
            <select
              value={dayOfWeek}
              onChange={(event) => setDayOfWeek(Number(event.target.value))}
            >
              {DAY_LABELS.map((label, index) => (
                <option key={label} value={index}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {frequency === "monthly" ? (
          <label className="schedule-field">
            Day of month
            <input
              max={28}
              min={1}
              onChange={(event) => setDayOfMonth(Number(event.target.value))}
              type="number"
              value={dayOfMonth}
            />
          </label>
        ) : null}
      </div>
      <label className="schedule-field schedule-field-wide">
        Recipients (comma-separated)
        <input
          onChange={(event) => setRecipients(event.target.value)}
          placeholder="alice@example.com, bob@example.com"
          type="text"
          value={recipients}
        />
      </label>
      <div className="schedule-form-actions">
        <button className="ghost-button compact" onClick={onCancel} type="button">
          Cancel
        </button>
        <button
          className="primary-button compact"
          disabled={isSaving || emails.length === 0}
          type="submit"
        >
          {isSaving ? "Scheduling" : "Schedule"}
        </button>
      </div>
    </form>
  );
}

function ReportScheduleControls({
  report,
  schedules,
  isSaving,
  busyScheduleIds,
  onCreateSchedule,
  onToggleSchedule,
  onDeleteSchedule,
}: {
  report: SavedReport;
  schedules: ReportSchedule[];
  isSaving: boolean;
  busyScheduleIds: string[];
  onCreateSchedule: (report: SavedReport, values: ScheduleFormValues) => void;
  onToggleSchedule: (schedule: ReportSchedule) => void;
  onDeleteSchedule: (schedule: ReportSchedule) => void;
}) {
  const [showForm, setShowForm] = useState(false);

  return (
    <div className="schedule-block">
      <div className="schedule-block-header">
        <span className="schedule-block-title">
          <CalendarClock size={13} /> Email schedules
        </span>
        {!showForm ? (
          <button
            className="ghost-button compact"
            onClick={() => setShowForm(true)}
            type="button"
          >
            <Plus size={13} /> Add
          </button>
        ) : null}
      </div>

      {schedules.length === 0 && !showForm ? (
        <p className="schedule-empty">No schedules. Add one to email this report on a cadence.</p>
      ) : null}

      {schedules.length > 0 ? (
        <ul className="schedule-list">
          {schedules.map((schedule) => {
            const busy = busyScheduleIds.includes(schedule.id);
            return (
              <li className="schedule-item" key={schedule.id}>
                <div className="schedule-item-main">
                  <span className="schedule-cadence">{describeCadence(schedule)}</span>
                  <span className="schedule-recipients">{schedule.recipients.join(", ")}</span>
                  <span className="schedule-meta">
                    {schedule.is_active ? "Active" : "Paused"} · next{" "}
                    {new Date(schedule.next_run_at).toLocaleString()}
                    {schedule.last_status === "error" ? " · last run failed" : ""}
                  </span>
                </div>
                <div className="schedule-item-actions">
                  <button
                    className="ghost-button compact"
                    disabled={busy}
                    onClick={() => onToggleSchedule(schedule)}
                    title={schedule.is_active ? "Pause" : "Resume"}
                    type="button"
                  >
                    {schedule.is_active ? <Pause size={13} /> : <Play size={13} />}
                  </button>
                  <button
                    className="ghost-button compact danger"
                    disabled={busy}
                    onClick={() => onDeleteSchedule(schedule)}
                    title="Delete schedule"
                    type="button"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      {showForm ? (
        <ScheduleForm
          isSaving={isSaving}
          onCancel={() => setShowForm(false)}
          onSubmit={(values) => {
            onCreateSchedule(report, values);
            setShowForm(false);
          }}
        />
      ) : null}
    </div>
  );
}

export function SavedReportsPanel({
  reports,
  schedules,
  databaseConnections,
  isLoading,
  error,
  runningReportId,
  reportRun,
  deletingReportIds,
  savingScheduleReportId,
  busyScheduleIds,
  onRun,
  onDelete,
  onCreateSchedule,
  onToggleSchedule,
  onDeleteSchedule,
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

      {error ? <FormError>{error}</FormError> : null}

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
              <ResultTable result={reportRun.result} name={report.name} />
            ) : null}
            <ReportScheduleControls
              busyScheduleIds={busyScheduleIds}
              isSaving={savingScheduleReportId === report.id}
              onCreateSchedule={onCreateSchedule}
              onDeleteSchedule={onDeleteSchedule}
              onToggleSchedule={onToggleSchedule}
              report={report}
              schedules={schedules.filter((schedule) => schedule.saved_report_id === report.id)}
            />
          </article>
        ))}
      </div>
    </section>
  );
}
