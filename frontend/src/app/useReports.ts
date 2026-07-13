import { useEffect, useState } from "react";

import {
  ApiError,
  createReportSchedule,
  createSavedReport,
  deleteReportSchedule,
  deleteSavedReport,
  listReportSchedules,
  listSavedReports,
  runSavedReport,
  updateReportSchedule,
} from "../lib/api";
import type { ScheduleFormValues } from "../SavedReportsPanel";
import type { DashboardSectionId } from "../dashboardConfig";
import type {
  ChatMessage,
  DatabaseConnection,
  ReportSchedule,
  SavedReport,
  SavedReportRunResult,
  Workspace,
} from "../types";
import type { ConfirmFn, PromptFn, WithAuthenticatedSession } from "./deps";

type UseReportsOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  activeSection: string;
  // Only ever navigates to a workspace section ("reports"); a plain setter keeps
  // it compatible with App's wider section union (which also includes platform).
  setActiveSection: (section: DashboardSectionId) => void;
  confirm: ConfirmFn;
  promptDialog: PromptFn;
  // "Save as report" is launched from a chat answer, so it reads the chat's
  // current database connection and message list, and surfaces its errors in
  // the chat message error slot — exactly like the pre-refactor handler.
  chatMessages: ChatMessage[];
  selectedChatDatabaseConnection: DatabaseConnection | null;
  setChatMessageError: (error: string | null) => void;
};

export function useReports(options: UseReportsOptions) {
  const {
    withAuthenticatedSession,
    selectedWorkspace,
    activeSection,
    setActiveSection,
    confirm,
    promptDialog,
    chatMessages,
    selectedChatDatabaseConnection,
    setChatMessageError,
  } = options;

  const [savedReports, setSavedReports] = useState<SavedReport[]>([]);
  const [isLoadingReports, setIsLoadingReports] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);
  const [reportRun, setReportRun] = useState<{ id: string; result: SavedReportRunResult } | null>(
    null,
  );
  const [runningReportId, setRunningReportId] = useState<string | null>(null);
  const [deletingReportIds, setDeletingReportIds] = useState<string[]>([]);
  const [reportSchedules, setReportSchedules] = useState<ReportSchedule[]>([]);
  const [savingScheduleReportId, setSavingScheduleReportId] = useState<string | null>(null);
  const [busyScheduleIds, setBusyScheduleIds] = useState<string[]>([]);

  useEffect(() => {
    if (activeSection !== "reports" || selectedWorkspace === null) {
      return;
    }
    let isMounted = true;
    setIsLoadingReports(true);
    setReportError(null);
    void (async () => {
      try {
        const data = await withAuthenticatedSession(async (token) => {
          const [reports, schedules] = await Promise.all([
            listSavedReports(token, selectedWorkspace.id),
            listReportSchedules(token, selectedWorkspace.id),
          ]);
          return { reports, schedules };
        });
        if (isMounted) {
          setSavedReports(data.reports);
          setReportSchedules(data.schedules);
        }
      } catch (error) {
        if (isMounted) {
          setReportError(error instanceof ApiError ? error.message : "Could not load reports.");
        }
      } finally {
        if (isMounted) {
          setIsLoadingReports(false);
        }
      }
    })();
    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSection, selectedWorkspace]);

  function resetForWorkspaceChange(): void {
    setSavedReports([]);
    setIsLoadingReports(false);
    setReportError(null);
    setReportRun(null);
    setRunningReportId(null);
    setDeletingReportIds([]);
    setReportSchedules([]);
    setSavingScheduleReportId(null);
    setBusyScheduleIds([]);
  }

  async function handleRunReport(report: SavedReport): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }
    setRunningReportId(report.id);
    setReportError(null);
    try {
      const result = await withAuthenticatedSession((token) =>
        runSavedReport(token, selectedWorkspace.id, report.id),
      );
      setReportRun({ id: report.id, result });
    } catch (error) {
      setReportError(error instanceof ApiError ? error.message : "Could not run the report.");
    } finally {
      setRunningReportId(null);
    }
  }

  async function handleDeleteReport(report: SavedReport): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }
    const confirmed = await confirm({
      title: "Delete report",
      message: `Delete report “${report.name}”? This can't be undone.`,
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    setDeletingReportIds((ids) => [...ids, report.id]);
    setReportError(null);
    try {
      await withAuthenticatedSession((token) =>
        deleteSavedReport(token, selectedWorkspace.id, report.id),
      );
      setSavedReports((reports) => reports.filter((item) => item.id !== report.id));
      setReportRun((run) => (run && run.id === report.id ? null : run));
    } catch (error) {
      setReportError(error instanceof ApiError ? error.message : "Could not delete the report.");
    } finally {
      setDeletingReportIds((ids) => ids.filter((id) => id !== report.id));
    }
  }

  async function handleSaveReport(message: ChatMessage): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }
    const connectionId = selectedChatDatabaseConnection?.id ?? "";
    if (!connectionId) {
      setChatMessageError("Select a database connection before saving a report.");
      return;
    }
    const sqlGeneration =
      typeof message.metadata.sql_generation === "object" &&
      message.metadata.sql_generation !== null
        ? (message.metadata.sql_generation as { sql?: unknown; sql_hash?: unknown })
        : null;
    const generatedSql = typeof sqlGeneration?.sql === "string" ? sqlGeneration.sql : null;
    if (generatedSql === null) {
      setChatMessageError("This answer has no SQL to save.");
      return;
    }
    const sqlHash = typeof sqlGeneration?.sql_hash === "string" ? sqlGeneration.sql_hash : null;
    const visualization =
      typeof message.metadata.visualization === "object" &&
      message.metadata.visualization !== null
        ? (message.metadata.visualization as Record<string, unknown>)
        : null;
    const messageIndex = chatMessages.findIndex((item) => item.id === message.id);
    const question =
      chatMessages
        .slice(0, messageIndex)
        .reverse()
        .find((item) => item.role === "user")?.content ?? "";
    const name = await promptDialog({
      title: "Save report",
      label: "Report name",
      defaultValue: question.slice(0, 60) || "Saved report",
      confirmLabel: "Save",
    });
    if (name === null) {
      return;
    }
    try {
      await withAuthenticatedSession((token) =>
        createSavedReport(token, selectedWorkspace.id, {
          name,
          question,
          database_connection_id: connectionId,
          generated_sql: generatedSql,
          sql_hash: sqlHash,
          visualization,
        }),
      );
      setActiveSection("reports");
    } catch (error) {
      setChatMessageError(
        error instanceof ApiError ? error.message : "Could not save the report.",
      );
    }
  }

  async function handleCreateSchedule(
    report: SavedReport,
    values: ScheduleFormValues,
  ): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }
    setSavingScheduleReportId(report.id);
    setReportError(null);
    try {
      const schedule = await withAuthenticatedSession((token) =>
        createReportSchedule(token, selectedWorkspace.id, {
          saved_report_id: report.id,
          frequency: values.frequency,
          hour_utc: values.hour_utc,
          minute_utc: values.minute_utc,
          day_of_week: values.day_of_week,
          day_of_month: values.day_of_month,
          recipients: values.recipients,
        }),
      );
      setReportSchedules((schedules) => [schedule, ...schedules]);
    } catch (error) {
      setReportError(
        error instanceof ApiError ? error.message : "Could not create the schedule.",
      );
    } finally {
      setSavingScheduleReportId(null);
    }
  }

  async function handleToggleSchedule(schedule: ReportSchedule): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }
    setBusyScheduleIds((ids) => [...ids, schedule.id]);
    setReportError(null);
    try {
      const updated = await withAuthenticatedSession((token) =>
        updateReportSchedule(token, selectedWorkspace.id, schedule.id, !schedule.is_active),
      );
      setReportSchedules((schedules) =>
        schedules.map((item) => (item.id === updated.id ? updated : item)),
      );
    } catch (error) {
      setReportError(
        error instanceof ApiError ? error.message : "Could not update the schedule.",
      );
    } finally {
      setBusyScheduleIds((ids) => ids.filter((id) => id !== schedule.id));
    }
  }

  async function handleDeleteSchedule(schedule: ReportSchedule): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }
    const confirmed = await confirm({
      title: "Delete schedule",
      message: "Delete this email schedule? This can't be undone.",
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    setBusyScheduleIds((ids) => [...ids, schedule.id]);
    setReportError(null);
    try {
      await withAuthenticatedSession((token) =>
        deleteReportSchedule(token, selectedWorkspace.id, schedule.id),
      );
      setReportSchedules((schedules) => schedules.filter((item) => item.id !== schedule.id));
    } catch (error) {
      setReportError(
        error instanceof ApiError ? error.message : "Could not delete the schedule.",
      );
    } finally {
      setBusyScheduleIds((ids) => ids.filter((id) => id !== schedule.id));
    }
  }

  return {
    savedReports,
    isLoadingReports,
    reportError,
    reportRun,
    runningReportId,
    deletingReportIds,
    reportSchedules,
    savingScheduleReportId,
    busyScheduleIds,
    handleRunReport,
    handleDeleteReport,
    handleSaveReport,
    handleCreateSchedule,
    handleToggleSchedule,
    handleDeleteSchedule,
    resetForWorkspaceChange,
  };
}

export type ReportsModel = ReturnType<typeof useReports>;
