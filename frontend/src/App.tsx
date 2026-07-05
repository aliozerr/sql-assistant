import {
  ArrowRight,
  BarChart3,
  BookOpen,
  Brain,
  Cable,
  Check,
  Database,
  FileText,
  Layers,
  LayoutDashboard,
  LayoutGrid,
  Lock,
  LogOut,
  MessageSquare,
  Moon,
  Network,
  Plus,
  ScrollText,
  Server,
  Shield,
  ShieldCheck,
  Sparkles,
  Sun,
  Table,
  Trash2,
  Users,
} from "lucide-react";
import {
  FormEvent,
  Suspense,
  lazy,
  useEffect,
  useRef,
  useState,
  type ComponentType,
} from "react";

import { AuthScreen } from "./AuthScreen";
import {
  dashboardSections,
  getInitialDashboardSection,
  type DashboardSectionId,
} from "./dashboardConfig";
import { AuditLogList } from "./AuditLogList";
import { ChatSessionShell } from "./ChatSessionShell";
import { ConnectionList } from "./ConnectionList";
import { DocsSection } from "./DocsSection";
import { MemoryReviewPanel } from "./MemoryReviewPanel";
import { MetricsDashboard } from "./MetricsDashboard";
import { OperationalStatusPanel } from "./OperationalStatusPanel";
import { RoutinesPanel, SchemaPanel } from "./MetadataPanels";
import { SavedReportDashboardsPanel } from "./SavedReportDashboardsPanel";
import { SavedReportsPanel, type ScheduleFormValues } from "./SavedReportsPanel";
import { WorkspaceAccessPanel } from "./WorkspaceAccessPanel";
import {
  ApiError,
  acceptWorkspaceInvitation,
  askChatQuestion,
  askChatQuestionStream,
  clearChatMessages,
  createChatSession,
  createDataAccessPolicyRule,
  createDatabaseConnection,
  createLlmProviderConnection,
  createWorkspace,
  createWorkspaceInvitation,
  deleteChatSession,
  deleteDataAccessPolicyRule,
  deleteDatabaseConnection,
  deleteLlmProviderConnection,
  deleteWorkspace,
  discoverDatabaseRoutines,
  discoverDatabaseSchema,
  getDatabaseConnectionAccess,
  getWorkspaceInvitation,
  getProviderCapabilities,
  getWorkspaceMetricsSummary,
  getWorkspaceOperationalStatus,
  grantDatabaseConnectionAccess,
  revokeDatabaseConnectionAccess,
  updateDatabaseConnectionAccess,
  resetWorkspaceMetrics,
  createSavedReport,
  deleteSavedReport,
  listSavedReports,
  runSavedReport,
  createReportSchedule,
  deleteReportSchedule,
  listReportSchedules,
  updateReportSchedule,
  listChatMessages,
  listChatSessions,
  listDataAccessPolicyRules,
  listDatabaseConnections,
  listLlmProviderConnections,
  listQueryMemoryCandidates,
  listWorkspaceAuditLogs,
  listWorkspaceInvitations,
  listWorkspaceMembers,
  listWorkspaces,
  logout,
  refreshAuth,
  removeWorkspaceMember,
  rerunChatMessageSql,
  reviewQueryMemoryCandidate,
  revokeWorkspaceInvitation,
  testDatabaseConnection,
  testLlmProviderConnection,
  updateDatabaseConnection,
  updateLlmProviderConnection,
  updateWorkspaceMemberRole,
  upsertChatMessageFeedback,
} from "./lib/api";
import { clearRememberedAuth, loadRememberedAuth, saveRememberedAuth } from "./lib/authStorage";
import {
  availableMembersForGrant,
  describeAccessState,
  grantDisplayName,
} from "./lib/connectionAccess";
import {
  describePolicyRuleCount,
  formatPolicyRuleTarget,
  policyColumnSuggestions,
  policyRuleTypeLabel,
  policyTableSuggestions,
  validatePolicyRuleDraft,
} from "./lib/dataAccessPolicy";
import { canManageWorkspace, getInitialWorkspace, getWorkspaceInitials } from "./lib/workspace";
import { useConfirm, usePrompt } from "./ConfirmDialog";
import type {
  AuthSession,
  AuditLog,
  ChatMessage,
  ChatMessageFeedbackRating,
  ChatSession,
  ConnectionTestResponse,
  DataAccessPolicyRules,
  DataAccessPolicyRuleType,
  DatabaseConnection,
  DatabaseConnectionAccess,
  DatabaseProviderType,
  DatabaseRoutinesMetadata,
  DatabaseSchemaMetadata,
  LlmProviderConnection,
  LlmProviderType,
  ProviderCapabilities,
  QueryMemoryCandidate,
  QueryMemoryReviewFilter,
  QueryMemoryCandidateStatus,
  Workspace,
  WorkspaceMember,
  ReportSchedule,
  SavedReport,
  SavedReportRunResult,
  WorkspaceMetricsSummary,
  WorkspaceOperationalStatus,
  WorkspaceInvitation,
  WorkspaceInvitationPublic,
  WorkspaceInvitationRole,
} from "./types";

// Lazy-loaded so React Flow (and its CSS) only ship when the ER diagram is opened.
const LazyErDiagram = lazy(() =>
  import("./ErDiagram").then((module) => ({ default: module.ErDiagram })),
);

const dashboardSectionIcons: Record<DashboardSectionId, ComponentType<{ size?: number }>> = {
  overview: LayoutDashboard,
  connections: Cable,
  metadata: Layers,
  audit: ScrollText,
  chat: MessageSquare,
  reports: FileText,
  dashboards: LayoutGrid,
  memory: Brain,
  workspace: Users,
  metrics: BarChart3,
  docs: BookOpen,
};

type ThemeMode = "light" | "dark";

// A chat's remembered LLM/database choice, tracked per chat session.
type ChatConnectionSelection = {
  llmConnectionId: string;
  databaseConnectionId: string;
};

function getInvitationTokenFromHash(): string | null {
  const hash = window.location.hash.replace(/^#/, "");
  if (!hash.startsWith("invite/")) {
    return null;
  }
  return decodeURIComponent(hash.replace(/^invite\//, "")).trim() || null;
}

function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}

function App() {
  const [authState, setAuthState] = useState<AuthSession | null>(() => loadRememberedAuth());
  const [sessionExpired, setSessionExpired] = useState(false);
  const [invitationToken, setInvitationToken] = useState<string | null>(() =>
    getInvitationTokenFromHash(),
  );
  const [invitation, setInvitation] = useState<WorkspaceInvitationPublic | null>(null);
  const [invitationError, setInvitationError] = useState<string | null>(null);
  const [acceptedWorkspaceId, setAcceptedWorkspaceId] = useState<string | null>(null);
  const acceptedInvitationTokenRef = useRef<string | null>(null);
  const [themeMode, setThemeMode] = useState<ThemeMode>(() =>
    window.localStorage.getItem("sql-assistant-theme") === "dark" ? "dark" : "light",
  );

  useEffect(() => {
    function handleHashChange(): void {
      setInvitationToken(getInvitationTokenFromHash());
    }

    window.addEventListener("hashchange", handleHashChange);
    return () => window.removeEventListener("hashchange", handleHashChange);
  }, []);

  useEffect(() => {
    let isMounted = true;

    async function loadInvitation(token: string): Promise<void> {
      setInvitationError(null);
      try {
        const publicInvitation = await getWorkspaceInvitation(token);
        if (!isMounted) {
          return;
        }
        setInvitation(publicInvitation);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setInvitation(null);
        setInvitationError(
          error instanceof ApiError ? error.message : "Could not load workspace invitation.",
        );
      }
    }

    if (invitationToken === null) {
      setInvitation(null);
      setInvitationError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadInvitation(invitationToken);

    return () => {
      isMounted = false;
    };
  }, [invitationToken]);

  useEffect(() => {
    let isMounted = true;

    async function acceptInvitation(authSession: AuthSession, token: string): Promise<void> {
      try {
        const response = await acceptWorkspaceInvitation(authSession.accessToken, token);
        if (!isMounted) {
          return;
        }
        setAcceptedWorkspaceId(response.workspace.id);
        setInvitationToken(null);
        setInvitation(null);
        setInvitationError(null);
        window.history.replaceState(null, "", `${window.location.pathname}#overview`);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setInvitationError(
          error instanceof ApiError ? error.message : "Could not accept workspace invitation.",
        );
      }
    }

    if (authState === null || invitationToken === null || invitation === null) {
      return () => {
        isMounted = false;
      };
    }

    if (normalizeEmail(authState.user.email) !== normalizeEmail(invitation.email)) {
      setInvitationError(
        `This invitation is for ${invitation.email}. Sign out and use that email to accept it.`,
      );
      return () => {
        isMounted = false;
      };
    }

    // Accept each invitation token at most once. Without this guard, a change to
    // the `authState` object identity (e.g. a concurrent token refresh) re-runs
    // this effect and fires a second accept POST for the same token before the
    // first resolves.
    if (acceptedInvitationTokenRef.current === invitationToken) {
      return () => {
        isMounted = false;
      };
    }
    acceptedInvitationTokenRef.current = invitationToken;

    void acceptInvitation(authState, invitationToken);

    return () => {
      isMounted = false;
    };
  }, [authState, invitation, invitationToken]);

  useEffect(() => {
    window.localStorage.setItem("sql-assistant-theme", themeMode);
    document.documentElement.dataset.theme = themeMode;
  }, [themeMode]);

  function toggleThemeMode(): void {
    setThemeMode((currentThemeMode) => (currentThemeMode === "dark" ? "light" : "dark"));
  }

  function handleAuthenticated(authSession: AuthSession): void {
    window.history.replaceState(null, "", `${window.location.pathname}#overview`);
    setSessionExpired(false);
    setAuthState(authSession);
    saveRememberedAuth(authSession);
  }

  function handleLogout(options?: { expired?: boolean }): void {
    // Best-effort server-side revocation + httpOnly cookie clear; never block
    // sign-out on the network call.
    void logout().catch(() => undefined);
    clearRememberedAuth();
    setAuthState(null);
    // Surface a gentle notice when the session expired, rather than dropping the
    // user to the landing page with no explanation.
    setSessionExpired(options?.expired === true);
  }

  function handleDismissInvitationError(): void {
    setInvitationToken(null);
    setInvitation(null);
    setInvitationError(null);
    window.history.replaceState(null, "", `${window.location.pathname}#overview`);
  }

  function handleAuthSessionRefreshed(authSession: AuthSession): void {
    setAuthState(authSession);
    saveRememberedAuth(authSession);
  }

  if (
    authState &&
    invitation &&
    normalizeEmail(authState.user.email) !== normalizeEmail(invitation.email)
  ) {
    return (
      <InvitationAccountMismatch
        currentEmail={authState.user.email}
        invitation={invitation}
        invitationError={invitationError}
        onLogout={handleLogout}
        onToggleTheme={toggleThemeMode}
        themeMode={themeMode}
      />
    );
  }

  if (authState && invitationToken !== null && invitationError !== null) {
    return (
      <InvitationErrorScreen
        invitation={invitation}
        invitationError={invitationError}
        onDismiss={handleDismissInvitationError}
        onToggleTheme={toggleThemeMode}
        themeMode={themeMode}
      />
    );
  }

  if (authState) {
    return (
      <Dashboard
        acceptedWorkspaceId={acceptedWorkspaceId}
        authState={authState}
        onToggleTheme={toggleThemeMode}
        onAuthSessionRefreshed={handleAuthSessionRefreshed}
        onLogout={handleLogout}
        themeMode={themeMode}
      />
    );
  }

  return (
    <AuthScreen
      invitation={invitation}
      invitationError={invitationError}
      onAuthenticated={handleAuthenticated}
      onToggleTheme={toggleThemeMode}
      sessionExpired={sessionExpired}
      themeMode={themeMode}
    />
  );
}

function InvitationErrorScreen({
  invitation,
  invitationError,
  onDismiss,
  onToggleTheme,
  themeMode,
}: {
  invitation: WorkspaceInvitationPublic | null;
  invitationError: string;
  onDismiss: () => void;
  onToggleTheme: () => void;
  themeMode: ThemeMode;
}) {
  return (
    <main className="auth-page auth-page-session">
      <button
        aria-label={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
        className="theme-toggle auth-theme-toggle"
        onClick={onToggleTheme}
        title={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
        type="button"
      >
        {themeMode === "dark" ? <Sun size={17} /> : <Moon size={17} />}
      </button>
      <section className="auth-card" aria-label="Invitation error">
        <div className="auth-card-header">
          <div>
            <p className="eyebrow">Workspace invitation</p>
            <h2>Invitation unavailable.</h2>
          </div>
        </div>
        {invitation ? (
          <div className="invitation-summary">
            <strong>{invitation.workspace_name}</strong>
            <span>
              Invited as {invitation.role} · expires{" "}
              {new Date(invitation.expires_at).toLocaleString()}
            </span>
          </div>
        ) : null}
        <p className="form-error">{invitationError}</p>
        <button className="primary-button" onClick={onDismiss} type="button">
          Continue to dashboard
          <ArrowRight size={18} />
        </button>
      </section>
      <footer className="auth-footer">SQL_Assistant · v1.0</footer>
    </main>
  );
}

function InvitationAccountMismatch({
  currentEmail,
  invitation,
  invitationError,
  onLogout,
  onToggleTheme,
  themeMode,
}: {
  currentEmail: string;
  invitation: WorkspaceInvitationPublic;
  invitationError: string | null;
  onLogout: () => void;
  onToggleTheme: () => void;
  themeMode: ThemeMode;
}) {
  return (
    <main className="auth-page auth-page-session">
      <button
        aria-label={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
        className="theme-toggle auth-theme-toggle"
        onClick={onToggleTheme}
        title={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
        type="button"
      >
        {themeMode === "dark" ? <Sun size={17} /> : <Moon size={17} />}
      </button>
      <section className="auth-card" aria-label="Invitation account mismatch">
        <div className="auth-card-header">
          <div>
            <p className="eyebrow">Workspace invitation</p>
            <h2>Use the invited account.</h2>
          </div>
        </div>
        <div className="invitation-summary">
          <strong>{invitation.workspace_name}</strong>
          <span>
            Invited as {invitation.role} · expires{" "}
            {new Date(invitation.expires_at).toLocaleString()}
          </span>
        </div>
        <p className="form-error">
          {invitationError ??
            `This invitation is for ${invitation.email}, but you are signed in as ${currentEmail}.`}
        </p>
        <button className="primary-button" onClick={onLogout} type="button">
          Sign out and continue
          <LogOut size={18} />
        </button>
      </section>
      <footer className="auth-footer">SQL_Assistant · v1.0</footer>
    </main>
  );
}

function Dashboard({
  acceptedWorkspaceId,
  authState,
  onToggleTheme,
  onAuthSessionRefreshed,
  onLogout,
  themeMode,
}: {
  acceptedWorkspaceId: string | null;
  authState: AuthSession;
  onToggleTheme: () => void;
  onAuthSessionRefreshed: (authSession: AuthSession) => void;
  onLogout: (options?: { expired?: boolean }) => void;
  themeMode: ThemeMode;
}) {
  const refreshPromiseRef = useRef<Promise<AuthSession> | null>(null);
  const lastProactiveRefreshRef = useRef(0);
  const selectedWorkspaceIdRef = useRef<string | null>(null);
  const selectedChatSessionIdRef = useRef<string | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [selectedWorkspace, setSelectedWorkspace] = useState<Workspace | null>(null);
  const [workspaceName, setWorkspaceName] = useState("");
  const [isLoadingWorkspaces, setIsLoadingWorkspaces] = useState(true);
  const [isCreatingWorkspace, setIsCreatingWorkspace] = useState(false);
  const [deletingWorkspaceIds, setDeletingWorkspaceIds] = useState<string[]>([]);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [capabilities, setCapabilities] = useState<ProviderCapabilities | null>(null);
  const [llmConnections, setLlmConnections] = useState<LlmProviderConnection[]>([]);
  const [databaseConnections, setDatabaseConnections] = useState<DatabaseConnection[]>([]);
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const [connectionTestResults, setConnectionTestResults] = useState<
    Record<string, ConnectionTestResponse>
  >({});
  const [testingConnectionIds, setTestingConnectionIds] = useState<string[]>([]);
  const [deletingConnectionIds, setDeletingConnectionIds] = useState<string[]>([]);
  const [isLoadingConnections, setIsLoadingConnections] = useState(false);
  const [isSavingLlmConnection, setIsSavingLlmConnection] = useState(false);
  const [isSavingDatabaseConnection, setIsSavingDatabaseConnection] = useState(false);
  const [editingLlmConnectionId, setEditingLlmConnectionId] = useState<string | null>(null);
  const [editingDatabaseConnectionId, setEditingDatabaseConnectionId] = useState<string | null>(
    null,
  );
  const [accessEditorConnectionId, setAccessEditorConnectionId] = useState<string | null>(null);
  const [connectionAccess, setConnectionAccess] = useState<DatabaseConnectionAccess | null>(null);
  const [connectionAccessMembers, setConnectionAccessMembers] = useState<WorkspaceMember[]>([]);
  const [connectionAccessError, setConnectionAccessError] = useState<string | null>(null);
  const [isLoadingConnectionAccess, setIsLoadingConnectionAccess] = useState(false);
  const [isUpdatingConnectionAccess, setIsUpdatingConnectionAccess] = useState(false);
  const [grantMemberUserId, setGrantMemberUserId] = useState("");
  const [policyEditorConnectionId, setPolicyEditorConnectionId] = useState<string | null>(null);
  const [policyRules, setPolicyRules] = useState<DataAccessPolicyRules | null>(null);
  const [policyRulesError, setPolicyRulesError] = useState<string | null>(null);
  const [isLoadingPolicyRules, setIsLoadingPolicyRules] = useState(false);
  const [isUpdatingPolicyRules, setIsUpdatingPolicyRules] = useState(false);
  const [policyRuleType, setPolicyRuleType] = useState<DataAccessPolicyRuleType>("deny_table");
  const [policyRuleTableName, setPolicyRuleTableName] = useState("");
  const [policyRuleColumnName, setPolicyRuleColumnName] = useState("");
  const [metadataConnectionId, setMetadataConnectionId] = useState("");
  const [metadataView, setMetadataView] = useState<"tables" | "diagram">("tables");
  const [metadataError, setMetadataError] = useState<string | null>(null);
  const [isDiscoveringMetadata, setIsDiscoveringMetadata] = useState(false);
  const [databaseSchema, setDatabaseSchema] = useState<DatabaseSchemaMetadata | null>(null);
  const [databaseRoutines, setDatabaseRoutines] = useState<DatabaseRoutinesMetadata | null>(null);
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
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditLogError, setAuditLogError] = useState<string | null>(null);
  const [isLoadingAuditLogs, setIsLoadingAuditLogs] = useState(false);
  const [metricsSummary, setMetricsSummary] = useState<WorkspaceMetricsSummary | null>(null);
  const [metricsError, setMetricsError] = useState<string | null>(null);
  const [isLoadingMetrics, setIsLoadingMetrics] = useState(false);
  const [isResettingMetrics, setIsResettingMetrics] = useState(false);
  const [operationalStatus, setOperationalStatus] =
    useState<WorkspaceOperationalStatus | null>(null);
  const [operationalStatusError, setOperationalStatusError] = useState<string | null>(null);
  const [isLoadingOperationalStatus, setIsLoadingOperationalStatus] = useState(false);
  const [queryMemoryCandidates, setQueryMemoryCandidates] = useState<QueryMemoryCandidate[]>([]);
  const [queryMemoryError, setQueryMemoryError] = useState<string | null>(null);
  const [isLoadingQueryMemory, setIsLoadingQueryMemory] = useState(false);
  const [reviewingQueryMemoryCandidateIds, setReviewingQueryMemoryCandidateIds] = useState<
    string[]
  >([]);
  const [queryMemoryDatabaseConnectionId, setQueryMemoryDatabaseConnectionId] = useState("");
  const [queryMemoryStatus, setQueryMemoryStatus] = useState<QueryMemoryCandidateStatus | "all">(
    "candidate",
  );
  const [queryMemoryReviewFilter, setQueryMemoryReviewFilter] =
    useState<QueryMemoryReviewFilter>("all");
  const [workspaceInvitations, setWorkspaceInvitations] = useState<WorkspaceInvitation[]>([]);
  const [workspaceMembers, setWorkspaceMembers] = useState<WorkspaceMember[]>([]);
  const [workspaceInvitationEmail, setWorkspaceInvitationEmail] = useState("");
  const [workspaceInvitationRole, setWorkspaceInvitationRole] =
    useState<WorkspaceInvitationRole>("member");
  const [workspaceInvitationError, setWorkspaceInvitationError] = useState<string | null>(null);
  const [isLoadingWorkspaceInvitations, setIsLoadingWorkspaceInvitations] = useState(false);
  const [isLoadingWorkspaceMembers, setIsLoadingWorkspaceMembers] = useState(false);
  const [isCreatingWorkspaceInvitation, setIsCreatingWorkspaceInvitation] = useState(false);
  const [updatingWorkspaceMemberIds, setUpdatingWorkspaceMemberIds] = useState<string[]>([]);
  const [removingWorkspaceMemberIds, setRemovingWorkspaceMemberIds] = useState<string[]>([]);
  const [revokingWorkspaceInvitationIds, setRevokingWorkspaceInvitationIds] = useState<string[]>(
    [],
  );
  const [latestWorkspaceInvitationToken, setLatestWorkspaceInvitationToken] = useState<
    string | null
  >(null);
  const [chatSessions, setChatSessions] = useState<ChatSession[]>([]);
  const [selectedChatSession, setSelectedChatSession] = useState<ChatSession | null>(null);
  const [chatSessionTitle, setChatSessionTitle] = useState("");
  const [chatSessionError, setChatSessionError] = useState<string | null>(null);
  const [isLoadingChatSessions, setIsLoadingChatSessions] = useState(false);
  const [isCreatingChatSession, setIsCreatingChatSession] = useState(false);
  const [deletingChatSessionIds, setDeletingChatSessionIds] = useState<string[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatMessageDraft, setChatMessageDraft] = useState("");
  const [chatMessageError, setChatMessageError] = useState<string | null>(null);
  const [isLoadingChatMessages, setIsLoadingChatMessages] = useState(false);
  // In-flight chat requests keyed by chat session id → current pipeline phase
  // (null until the first phase arrives). Tracking this per session lets the user
  // run questions in several chats at once without one request blocking — or
  // bleeding its "thinking" state into — the others.
  const [chatThinkingPhaseBySession, setChatThinkingPhaseBySession] = useState<
    Record<string, string | null>
  >({});
  const [isClearingChatMessages, setIsClearingChatMessages] = useState(false);
  const [feedbackingChatMessageIds, setFeedbackingChatMessageIds] = useState<string[]>([]);
  // Each chat keeps its own LLM/database choice so switching chats doesn't carry
  // (or overwrite) another chat's selection. Sessions without an entry fall back
  // to the first available connection.
  const [chatConnectionSelectionBySession, setChatConnectionSelectionBySession] = useState<
    Record<string, ChatConnectionSelection>
  >({});
  const [activeSection, setActiveSection] = useState<DashboardSectionId>(
    getInitialDashboardSection,
  );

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
  const chatSetupRequirements = [
    {
      isComplete: llmConnections.length > 0,
      label: "LLM provider",
      detail:
        llmConnections.length > 0
          ? `${llmConnections.length} provider connected`
          : "Connect an LLM provider before asking questions.",
    },
    {
      isComplete: databaseConnections.length > 0,
      label: "Database",
      detail:
        databaseConnections.length > 0
          ? `${databaseConnections.length} database connected`
          : "Connect a database before running analysis.",
    },
  ];
  const isChatReady = chatSetupRequirements.every((requirement) => requirement.isComplete);
  const currentChatConnectionSelection =
    selectedChatSession !== null
      ? chatConnectionSelectionBySession[selectedChatSession.id]
      : undefined;
  const selectedChatLlmConnection =
    llmConnections.find(
      (connection) => connection.id === currentChatConnectionSelection?.llmConnectionId,
    ) ??
    llmConnections[0] ??
    null;
  const selectedChatDatabaseConnection =
    databaseConnections.find(
      (connection) => connection.id === currentChatConnectionSelection?.databaseConnectionId,
    ) ??
    databaseConnections[0] ??
    null;

  function updateCurrentChatConnectionSelection(partial: Partial<ChatConnectionSelection>): void {
    const chatSessionId = selectedChatSession?.id;
    if (chatSessionId === undefined) {
      return;
    }
    setChatConnectionSelectionBySession((current) => {
      const existing = current[chatSessionId] ?? {
        llmConnectionId: selectedChatLlmConnection?.id ?? "",
        databaseConnectionId: selectedChatDatabaseConnection?.id ?? "",
      };
      return { ...current, [chatSessionId]: { ...existing, ...partial } };
    });
  }

  // Restore a chat's selection from the connections its messages last used, so an
  // existing chat shows its own model/database (e.g. after a reload) instead of
  // the default — unless the user already picked connections for it this session.
  function seedChatConnectionSelectionFromHistory(
    chatSessionId: string,
    messages: ChatMessage[],
  ): void {
    setChatConnectionSelectionBySession((current) => {
      if (chatSessionId in current) {
        return current;
      }
      const lastUsed = [...messages]
        .reverse()
        .find(
          (message) =>
            typeof message.metadata.llm_provider_connection_id === "string" ||
            typeof message.metadata.database_connection_id === "string",
        );
      if (lastUsed === undefined) {
        return current;
      }
      const llmId = lastUsed.metadata.llm_provider_connection_id;
      const databaseId = lastUsed.metadata.database_connection_id;
      return {
        ...current,
        [chatSessionId]: {
          llmConnectionId: typeof llmId === "string" ? llmId : "",
          databaseConnectionId: typeof databaseId === "string" ? databaseId : "",
        },
      };
    });
  }

  const selectedMetadataConnection =
    databaseConnections.find((connection) => connection.id === metadataConnectionId) ?? null;
  const selectedMetadataCapability = selectedMetadataConnection
    ? capabilities?.database_providers.find(
        (provider) => provider.provider_type === selectedMetadataConnection.provider_type,
      )
    : null;
  const canDiscoverSelectedMetadata =
    selectedMetadataCapability?.supports_schema_discovery === true ||
    selectedMetadataCapability?.supports_routine_discovery === true;
  const [llmForm, setLlmForm] = useState({
    name: "",
    providerType: "openai" as LlmProviderType,
    apiKey: "",
    baseUrl: "",
    defaultModel: "",
  });
  const [databaseForm, setDatabaseForm] = useState({
    name: "",
    providerType: "postgresql" as DatabaseProviderType,
    databaseName: "",
    host: "",
    port: "",
    username: "",
    password: "",
    sslMode: "",
  });
  const selectedLlmCapability = capabilities?.llm_providers.find(
    (provider) => provider.provider_type === llmForm.providerType,
  );
  const selectedDatabaseCapability = capabilities?.database_providers.find(
    (provider) => provider.provider_type === databaseForm.providerType,
  );
  const shouldShowLlmBaseUrl = selectedLlmCapability?.supports_custom_base_url === true;
  // Local model servers need no key; only require one when the provider does.
  const llmApiKeyRequired = selectedLlmCapability?.requires_api_key !== false;
  const isSqliteDatabase = databaseForm.providerType === "sqlite";
  const canManageSelectedWorkspace = canManageWorkspace(selectedWorkspace);
  const accessEditorConnection =
    databaseConnections.find((connection) => connection.id === accessEditorConnectionId) ?? null;
  const availableGrantMembers = connectionAccess
    ? availableMembersForGrant(connectionAccessMembers, connectionAccess.grants)
    : [];
  const policyEditorConnection =
    databaseConnections.find((connection) => connection.id === policyEditorConnectionId) ?? null;
  // Name suggestions come from the metadata section's schema snapshot, but only
  // when that snapshot belongs to the connection whose policy is being edited.
  const policyEditorSchema =
    policyEditorConnectionId !== null && metadataConnectionId === policyEditorConnectionId
      ? databaseSchema
      : null;
  const policyRuleDraftError = validatePolicyRuleDraft({
    ruleType: policyRuleType,
    tableName: policyRuleTableName,
    columnName: policyRuleColumnName,
  });
  const selectedWorkspaceId = selectedWorkspace?.id ?? null;
  const selectedChatSessionId = selectedChatSession?.id ?? null;
  // Derive the current chat's in-flight state from the per-session map so the
  // thinking indicator and the disabled "Sending" state only apply to the chat
  // actually being viewed.
  const isCreatingChatMessage =
    selectedChatSessionId !== null && selectedChatSessionId in chatThinkingPhaseBySession;
  const chatThinkingPhase =
    selectedChatSessionId !== null
      ? (chatThinkingPhaseBySession[selectedChatSessionId] ?? null)
      : null;
  const confirm = useConfirm();
  const promptDialog = usePrompt();

  function resetLlmConnectionForm(): void {
    const firstProvider = capabilities?.llm_providers[0];
    setEditingLlmConnectionId(null);
    setLlmForm({
      name: "",
      providerType: firstProvider?.provider_type ?? "openai",
      apiKey: "",
      baseUrl: firstProvider?.default_base_url ?? "",
      defaultModel: firstProvider?.default_model ?? "",
    });
  }

  function clearWorkspaceScopedState(): void {
    setLlmConnections([]);
    setDatabaseConnections([]);
    setConnectionError(null);
    setConnectionTestResults({});
    setTestingConnectionIds([]);
    setDeletingConnectionIds([]);
    setIsLoadingConnections(false);
    setEditingLlmConnectionId(null);
    setEditingDatabaseConnectionId(null);
    closeConnectionAccessEditor();
    closeConnectionPolicyEditor();
    setMetadataConnectionId("");
    setMetadataError(null);
    setIsDiscoveringMetadata(false);
    setDatabaseSchema(null);
    setDatabaseRoutines(null);
    setAuditLogs([]);
    setAuditLogError(null);
    setIsLoadingAuditLogs(false);
    setMetricsSummary(null);
    setMetricsError(null);
    setIsLoadingMetrics(false);
    setIsResettingMetrics(false);
    setOperationalStatus(null);
    setOperationalStatusError(null);
    setIsLoadingOperationalStatus(false);
    setQueryMemoryCandidates([]);
    setQueryMemoryError(null);
    setIsLoadingQueryMemory(false);
    setReviewingQueryMemoryCandidateIds([]);
    setQueryMemoryDatabaseConnectionId("");
    setQueryMemoryReviewFilter("all");
    setWorkspaceInvitations([]);
    setWorkspaceMembers([]);
    setWorkspaceInvitationEmail("");
    setWorkspaceInvitationRole("member");
    setWorkspaceInvitationError(null);
    setIsLoadingWorkspaceInvitations(false);
    setIsLoadingWorkspaceMembers(false);
    setIsCreatingWorkspaceInvitation(false);
    setUpdatingWorkspaceMemberIds([]);
    setRemovingWorkspaceMemberIds([]);
    setRevokingWorkspaceInvitationIds([]);
    setLatestWorkspaceInvitationToken(null);
    setChatSessions([]);
    setSelectedChatSession(null);
    setChatSessionTitle("");
    setChatSessionError(null);
    setIsLoadingChatSessions(false);
    setDeletingChatSessionIds([]);
    setChatMessages([]);
    setChatMessageDraft("");
    setChatMessageError(null);
    setIsLoadingChatMessages(false);
    setFeedbackingChatMessageIds([]);
    setChatConnectionSelectionBySession({});
    resetLlmConnectionForm();
    resetDatabaseConnectionForm();
  }

  function resetDatabaseConnectionForm(): void {
    const firstProvider = capabilities?.database_providers[0];
    setEditingDatabaseConnectionId(null);
    setDatabaseForm({
      name: "",
      providerType: firstProvider?.provider_type ?? "postgresql",
      databaseName: "",
      host: "",
      port: firstProvider?.default_port?.toString() ?? "",
      username: "",
      password: "",
      sslMode: "",
    });
  }

  function startEditingLlmConnection(connectionId: string): void {
    const connection = llmConnections.find(
      (currentConnection) => currentConnection.id === connectionId,
    );
    if (!connection) {
      return;
    }

    setConnectionError(null);
    setEditingLlmConnectionId(connection.id);
    setLlmForm({
      name: connection.name,
      providerType: connection.provider_type,
      apiKey: "",
      baseUrl: connection.base_url ?? "",
      defaultModel: connection.default_model ?? "",
    });
  }

  function startEditingDatabaseConnection(connectionId: string): void {
    const connection = databaseConnections.find(
      (currentConnection) => currentConnection.id === connectionId,
    );
    if (!connection) {
      return;
    }

    setConnectionError(null);
    setEditingDatabaseConnectionId(connection.id);
    setDatabaseForm({
      name: connection.name,
      providerType: connection.provider_type,
      databaseName: connection.database_name ?? "",
      host: connection.host ?? "",
      port: connection.port?.toString() ?? "",
      username: connection.username ?? "",
      password: "",
      sslMode: connection.ssl_mode ?? "",
    });
  }

  async function refreshDashboardAuth(): Promise<AuthSession> {
    if (refreshPromiseRef.current === null) {
      refreshPromiseRef.current = refreshAuth()
        .then((response) => ({
          accessToken: response.access_token,
          user: response.user,
        }))
        .then((nextAuthSession) => {
          onAuthSessionRefreshed(nextAuthSession);
          return nextAuthSession;
        })
        .finally(() => {
          refreshPromiseRef.current = null;
        });
    }

    return refreshPromiseRef.current;
  }

  // Retry contract: on a 401 the access token is refreshed and `operation` is
  // re-invoked exactly once. A 401 is returned by auth middleware before the
  // route handler runs, so a single rejected request is never processed and is
  // safe to replay. `operation` MUST therefore be a single request, or a batch
  // of idempotent reads — never a `Promise.all` that contains a mutation, as a
  // succeeded-then-401 sequence would re-run the succeeded mutation.
  async function withAuthenticatedSession<TResponse>(
    operation: (accessToken: string) => Promise<TResponse>,
  ): Promise<TResponse> {
    try {
      return await operation(authState.accessToken);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) {
        throw error;
      }

      // The access token expired. Refresh once; only a genuine auth failure —
      // the refresh itself failing, or the retry still returning 401 — should
      // sign the user out. A transient error on the retry (a network blip, a 500
      // from a reloading dev server) must not, or it kicks the user out for no
      // reason.
      let refreshedAuthSession: AuthSession;
      try {
        refreshedAuthSession = await refreshDashboardAuth();
      } catch (refreshError) {
        onLogout({ expired: true });
        throw refreshError;
      }

      try {
        return await operation(refreshedAuthSession.accessToken);
      } catch (retryError) {
        if (retryError instanceof ApiError && retryError.status === 401) {
          onLogout({ expired: true });
        }
        throw retryError;
      }
    }
  }

  // Proactively keep the session fresh: refresh the access token when the tab
  // regains focus (e.g. after the app sat in the background for a while) and on
  // a periodic timer, throttled so the rotating refresh token is not spun too
  // often. This keeps the access token from being expired when the user acts,
  // avoiding the 401 storm — and the forced logout — on resume. Genuine expiry
  // is still handled reactively by withAuthenticatedSession.
  useEffect(() => {
    function maybeRefresh(): void {
      if (document.visibilityState !== "visible") {
        return;
      }
      const now = Date.now();
      if (now - lastProactiveRefreshRef.current < 5 * 60 * 1000) {
        return;
      }
      lastProactiveRefreshRef.current = now;
      void refreshDashboardAuth().catch(() => undefined);
    }
    document.addEventListener("visibilitychange", maybeRefresh);
    window.addEventListener("focus", maybeRefresh);
    const interval = window.setInterval(maybeRefresh, 5 * 60 * 1000);
    return () => {
      document.removeEventListener("visibilitychange", maybeRefresh);
      window.removeEventListener("focus", maybeRefresh);
      window.clearInterval(interval);
    };
  }, []);

  useEffect(() => {
    let isMounted = true;

    async function loadWorkspaces() {
      setWorkspaceError(null);
      setIsLoadingWorkspaces(true);

      try {
        const workspaceList = await withAuthenticatedSession((accessToken) =>
          listWorkspaces(accessToken),
        );
        if (!isMounted) {
          return;
        }
        setWorkspaces(workspaceList);
        setSelectedWorkspace((currentWorkspace) => {
          if (acceptedWorkspaceId !== null) {
            return (
              workspaceList.find((workspace) => workspace.id === acceptedWorkspaceId) ??
              currentWorkspace ??
              getInitialWorkspace(workspaceList)
            );
          }
          if (currentWorkspace !== null) {
            return workspaceList.find((workspace) => workspace.id === currentWorkspace.id) ?? null;
          }
          return getInitialWorkspace(workspaceList);
        });
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setWorkspaceError(
          error instanceof ApiError ? error.message : "Could not load workspaces.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingWorkspaces(false);
        }
      }
    }

    void loadWorkspaces();

    return () => {
      isMounted = false;
    };
  }, [acceptedWorkspaceId, authState.accessToken]);

  useEffect(() => {
    let isMounted = true;

    async function loadCapabilities() {
      try {
        const providerCapabilities = await getProviderCapabilities();
        if (!isMounted) {
          return;
        }
        setCapabilities(providerCapabilities);
        setLlmForm((currentForm) => ({
          ...currentForm,
          providerType: providerCapabilities.llm_providers[0]?.provider_type ?? "openai",
          baseUrl: providerCapabilities.llm_providers[0]?.default_base_url ?? "",
          defaultModel: providerCapabilities.llm_providers[0]?.default_model ?? "",
        }));
        setDatabaseForm((currentForm) => ({
          ...currentForm,
          providerType: providerCapabilities.database_providers[0]?.provider_type ?? "postgresql",
          port: providerCapabilities.database_providers[0]?.default_port?.toString() ?? "",
        }));
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setConnectionError(
          error instanceof ApiError ? error.message : "Could not load provider options.",
        );
      }
    }

    void loadCapabilities();

    return () => {
      isMounted = false;
    };
  }, []);

  useEffect(() => {
    if (selectedWorkspaceIdRef.current === selectedWorkspaceId) {
      return;
    }

    selectedWorkspaceIdRef.current = selectedWorkspaceId;
    clearWorkspaceScopedState();
  }, [selectedWorkspaceId]);

  useEffect(() => {
    selectedChatSessionIdRef.current = selectedChatSessionId;
  }, [selectedChatSessionId]);

  useEffect(() => {
    let isMounted = true;

    async function loadConnections(workspace: Workspace) {
      setConnectionError(null);
      setIsLoadingConnections(true);

      try {
        const [llmConnectionList, databaseConnectionList] = await Promise.all([
          withAuthenticatedSession((accessToken) =>
            listLlmProviderConnections(accessToken, workspace.id),
          ),
          withAuthenticatedSession((accessToken) =>
            listDatabaseConnections(accessToken, workspace.id),
          ),
        ]);
        if (!isMounted) {
          return;
        }
        setLlmConnections(llmConnectionList);
        setDatabaseConnections(databaseConnectionList);
        setMetadataConnectionId((currentConnectionId) => {
          if (databaseConnectionList.some((connection) => connection.id === currentConnectionId)) {
            return currentConnectionId;
          }
          return databaseConnectionList[0]?.id ?? "";
        });
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setConnectionError(
          error instanceof ApiError ? error.message : "Could not load connections.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingConnections(false);
        }
      }
    }

    if (selectedWorkspace === null) {
      setLlmConnections([]);
      setDatabaseConnections([]);
      setMetadataConnectionId("");
      setQueryMemoryDatabaseConnectionId("");
      setQueryMemoryReviewFilter("all");
      setDatabaseSchema(null);
      setDatabaseRoutines(null);
      setConnectionError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadConnections(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [authState.accessToken, selectedWorkspace]);

  useEffect(() => {
    let isMounted = true;

    async function loadChatSessions(workspace: Workspace) {
      setChatSessionError(null);
      setIsLoadingChatSessions(true);

      try {
        const sessions = await withAuthenticatedSession((accessToken) =>
          listChatSessions(accessToken, workspace.id),
        );
        if (!isMounted) {
          return;
        }
        setChatSessions(sessions);
        setSelectedChatSession((currentSession) => {
          if (currentSession !== null) {
            return sessions.find((session) => session.id === currentSession.id) ?? null;
          }
          return sessions[0] ?? null;
        });
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setChatSessionError(
          error instanceof ApiError ? error.message : "Could not load chat sessions.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingChatSessions(false);
        }
      }
    }

    if (selectedWorkspace === null) {
      setChatSessions([]);
      setSelectedChatSession(null);
      setChatMessages([]);
      setChatMessageDraft("");
      setChatMessageError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadChatSessions(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [authState.accessToken, selectedWorkspace]);

  useEffect(() => {
    setQueryMemoryDatabaseConnectionId((currentId) => {
      if (!currentId || databaseConnections.some((connection) => connection.id === currentId)) {
        return currentId;
      }
      return "";
    });
  }, [databaseConnections]);

  useEffect(() => {
    let isMounted = true;

    async function loadChatMessages(workspace: Workspace, chatSession: ChatSession) {
      setChatMessageError(null);
      setChatMessages([]);
      setChatMessageDraft("");
      setIsLoadingChatMessages(true);

      try {
        const messages = await withAuthenticatedSession((accessToken) =>
          listChatMessages(accessToken, workspace.id, chatSession.id),
        );
        if (!isMounted) {
          return;
        }
        setChatMessages(messages);
        seedChatConnectionSelectionFromHistory(chatSession.id, messages);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setChatMessageError(
          error instanceof ApiError ? error.message : "Could not load chat messages.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingChatMessages(false);
        }
      }
    }

    if (selectedWorkspace === null || selectedChatSession === null) {
      setChatMessages([]);
      setChatMessageDraft("");
      setChatMessageError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadChatMessages(selectedWorkspace, selectedChatSession);

    return () => {
      isMounted = false;
    };
  }, [authState.accessToken, selectedChatSession, selectedWorkspace]);

  async function refreshAuditLogs(workspace: Workspace | null = selectedWorkspace): Promise<void> {
    if (workspace === null || !canManageWorkspace(workspace)) {
      setAuditLogs([]);
      setAuditLogError(null);
      return;
    }
    const workspaceId = workspace.id;

    try {
      const logs = await withAuthenticatedSession((accessToken) =>
        listWorkspaceAuditLogs(accessToken, workspaceId),
      );
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setAuditLogs(logs);
      setAuditLogError(null);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setAuditLogError(
        error instanceof ApiError ? error.message : "Could not refresh audit logs.",
      );
    }
  }

  async function refreshMetrics(workspace: Workspace | null = selectedWorkspace): Promise<void> {
    if (workspace === null || !canManageWorkspace(workspace)) {
      setMetricsSummary(null);
      setMetricsError(null);
      return;
    }
    const workspaceId = workspace.id;
    setIsLoadingMetrics(true);

    try {
      const summary = await withAuthenticatedSession((accessToken) =>
        getWorkspaceMetricsSummary(accessToken, workspaceId),
      );
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setMetricsSummary(summary);
      setMetricsError(null);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setMetricsError(
        error instanceof ApiError ? error.message : "Could not refresh metrics.",
      );
    } finally {
      if (isCurrentWorkspace(workspaceId)) {
        setIsLoadingMetrics(false);
      }
    }
  }

  async function handleResetMetrics(): Promise<void> {
    if (selectedWorkspace === null || !canManageWorkspace(selectedWorkspace)) {
      return;
    }
    const workspace = selectedWorkspace;
    const workspaceId = workspace.id;
    setIsResettingMetrics(true);

    try {
      await withAuthenticatedSession((accessToken) =>
        resetWorkspaceMetrics(accessToken, workspaceId),
      );
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      await refreshMetrics(workspace);
      const status = await withAuthenticatedSession((accessToken) =>
        getWorkspaceOperationalStatus(accessToken, workspaceId),
      );
      if (isCurrentWorkspace(workspaceId)) {
        setOperationalStatus(status);
        setOperationalStatusError(null);
      }
    } catch (error) {
      if (isCurrentWorkspace(workspaceId)) {
        setMetricsError(
          error instanceof ApiError ? error.message : "Could not reset metrics.",
        );
      }
    } finally {
      if (isCurrentWorkspace(workspaceId)) {
        setIsResettingMetrics(false);
      }
    }
  }

  async function refreshQueryMemoryCandidates(
    workspace: Workspace | null = selectedWorkspace,
  ): Promise<void> {
    if (workspace === null || !canManageWorkspace(workspace)) {
      setQueryMemoryCandidates([]);
      setQueryMemoryError(null);
      return;
    }
    const workspaceId = workspace.id;

    try {
      const candidates = await withAuthenticatedSession((accessToken) =>
        listQueryMemoryCandidates(accessToken, workspaceId, {
          database_connection_id: queryMemoryDatabaseConnectionId || undefined,
          review_filter: queryMemoryReviewFilter,
          status: queryMemoryStatus === "all" ? undefined : queryMemoryStatus,
        }),
      );
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setQueryMemoryCandidates(candidates);
      setQueryMemoryError(null);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setQueryMemoryError(
        error instanceof ApiError ? error.message : "Could not refresh query memory.",
      );
    }
  }

  function markChatSessionActive(chatSessionId: string, updatedAt: string): void {
    setChatSessions((currentSessions) =>
      currentSessions
        .map((chatSession) =>
          chatSession.id === chatSessionId
            ? { ...chatSession, updated_at: updatedAt }
            : chatSession,
        )
        .sort(
          (left, right) =>
            Date.parse(right.updated_at) - Date.parse(left.updated_at),
        ),
    );
    setSelectedChatSession((currentSession) =>
      currentSession?.id === chatSessionId
        ? { ...currentSession, updated_at: updatedAt }
        : currentSession,
    );
  }

  function isCurrentWorkspace(workspaceId: string): boolean {
    return selectedWorkspaceIdRef.current === workspaceId;
  }

  function isCurrentChatSession(workspaceId: string, chatSessionId: string): boolean {
    return (
      selectedWorkspaceIdRef.current === workspaceId &&
      selectedChatSessionIdRef.current === chatSessionId
    );
  }

  useEffect(() => {
    let isMounted = true;

    async function loadCachedMetadata(workspace: Workspace, connectionId: string) {
      const [schemaResult, routinesResult] = await Promise.allSettled([
        withAuthenticatedSession((accessToken) =>
          discoverDatabaseSchema(accessToken, workspace.id, connectionId, {
            cacheOnly: true,
          }),
        ),
        withAuthenticatedSession((accessToken) =>
          discoverDatabaseRoutines(accessToken, workspace.id, connectionId, {
            cacheOnly: true,
          }),
        ),
      ]);
      if (!isMounted) {
        return;
      }
      if (schemaResult.status === "fulfilled") {
        setDatabaseSchema(schemaResult.value);
      } else if (!(schemaResult.reason instanceof ApiError && schemaResult.reason.status === 404)) {
        setMetadataError(
          schemaResult.reason instanceof ApiError
            ? schemaResult.reason.message
            : "Could not load cached schema metadata.",
        );
        return;
      }
      if (routinesResult.status === "fulfilled") {
        setDatabaseRoutines(routinesResult.value);
      } else if (
        !(routinesResult.reason instanceof ApiError && routinesResult.reason.status === 404)
      ) {
        setMetadataError(
          routinesResult.reason instanceof ApiError
            ? routinesResult.reason.message
            : "Could not load cached routine metadata.",
        );
        return;
      }
      if (schemaResult.status === "fulfilled" || routinesResult.status === "fulfilled") {
        setMetadataError(null);
      }
    }

    if (
      activeSection !== "metadata" ||
      selectedWorkspace === null ||
      !canManageSelectedWorkspace ||
      !metadataConnectionId
    ) {
      return () => {
        isMounted = false;
      };
    }

    void loadCachedMetadata(selectedWorkspace, metadataConnectionId);

    return () => {
      isMounted = false;
    };
  }, [
    activeSection,
    authState.accessToken,
    canManageSelectedWorkspace,
    metadataConnectionId,
    selectedWorkspace,
  ]);

  useEffect(() => {
    let isMounted = true;

    async function loadWorkspaceAccess(workspace: Workspace): Promise<void> {
      setWorkspaceInvitationError(null);
      setIsLoadingWorkspaceInvitations(true);
      setIsLoadingWorkspaceMembers(true);

      try {
        const [members, invitations] = await withAuthenticatedSession((accessToken) =>
          Promise.all([
            listWorkspaceMembers(accessToken, workspace.id),
            listWorkspaceInvitations(accessToken, workspace.id),
          ]),
        );
        if (!isMounted) {
          return;
        }
        setWorkspaceMembers(members);
        setWorkspaceInvitations(invitations);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setWorkspaceMembers([]);
        setWorkspaceInvitations([]);
        setWorkspaceInvitationError(
          error instanceof ApiError ? error.message : "Could not load workspace access.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingWorkspaceInvitations(false);
          setIsLoadingWorkspaceMembers(false);
        }
      }
    }

    if (
      activeSection !== "workspace" ||
      selectedWorkspace === null ||
      !canManageSelectedWorkspace
    ) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setWorkspaceMembers([]);
        setWorkspaceInvitations([]);
        setWorkspaceInvitationError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadWorkspaceAccess(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [activeSection, authState.accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  useEffect(() => {
    let isMounted = true;

    async function loadAuditLogs(workspace: Workspace) {
      setAuditLogError(null);
      setIsLoadingAuditLogs(true);

      try {
        const logs = await withAuthenticatedSession((accessToken) =>
          listWorkspaceAuditLogs(accessToken, workspace.id),
        );
        if (!isMounted) {
          return;
        }
        setAuditLogs(logs);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setAuditLogError(
          error instanceof ApiError ? error.message : "Could not load audit logs.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingAuditLogs(false);
        }
      }
    }

    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      setAuditLogs([]);
      setAuditLogError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadAuditLogs(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [authState.accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  useEffect(() => {
    let isMounted = true;

    async function loadMetrics(workspace: Workspace) {
      setMetricsError(null);
      setIsLoadingMetrics(true);

      try {
        const summary = await withAuthenticatedSession((accessToken) =>
          getWorkspaceMetricsSummary(accessToken, workspace.id),
        );
        if (!isMounted) {
          return;
        }
        setMetricsSummary(summary);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setMetricsSummary(null);
        setMetricsError(error instanceof ApiError ? error.message : "Could not load metrics.");
      } finally {
        if (isMounted) {
          setIsLoadingMetrics(false);
        }
      }
    }

    if (
      activeSection !== "metrics" ||
      selectedWorkspace === null ||
      !canManageSelectedWorkspace
    ) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setMetricsSummary(null);
        setMetricsError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadMetrics(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [activeSection, authState.accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  useEffect(() => {
    let isMounted = true;

    async function loadOperationalStatus(workspace: Workspace): Promise<void> {
      setOperationalStatusError(null);
      setIsLoadingOperationalStatus(true);

      try {
        const status = await withAuthenticatedSession((accessToken) =>
          getWorkspaceOperationalStatus(accessToken, workspace.id),
        );
        if (!isMounted) {
          return;
        }
        setOperationalStatus(status);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setOperationalStatus(null);
        setOperationalStatusError(
          error instanceof ApiError ? error.message : "Could not load operational status.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingOperationalStatus(false);
        }
      }
    }

    if (
      activeSection !== "metrics" ||
      selectedWorkspace === null ||
      !canManageSelectedWorkspace
    ) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setOperationalStatus(null);
        setOperationalStatusError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadOperationalStatus(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [activeSection, authState.accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  useEffect(() => {
    let isMounted = true;

    async function loadQueryMemoryCandidates(workspace: Workspace) {
      setQueryMemoryError(null);
      setIsLoadingQueryMemory(true);

      try {
        const candidates = await withAuthenticatedSession((accessToken) =>
          listQueryMemoryCandidates(accessToken, workspace.id, {
            database_connection_id: queryMemoryDatabaseConnectionId || undefined,
            review_filter: queryMemoryReviewFilter,
            status: queryMemoryStatus === "all" ? undefined : queryMemoryStatus,
          }),
        );
        if (!isMounted) {
          return;
        }
        setQueryMemoryCandidates(candidates);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setQueryMemoryError(
          error instanceof ApiError ? error.message : "Could not load query memory.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingQueryMemory(false);
        }
      }
    }

    if (
      activeSection !== "memory" ||
      selectedWorkspace === null ||
      !canManageSelectedWorkspace
    ) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setQueryMemoryCandidates([]);
        setQueryMemoryError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadQueryMemoryCandidates(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [
    activeSection,
    authState.accessToken,
    canManageSelectedWorkspace,
    queryMemoryDatabaseConnectionId,
    queryMemoryReviewFilter,
    queryMemoryStatus,
    selectedWorkspace,
  ]);

  async function handleCreateWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = workspaceName.trim();

    if (!trimmedName) {
      return;
    }

    setWorkspaceError(null);
    setIsCreatingWorkspace(true);

    try {
      const workspace = await withAuthenticatedSession((accessToken) =>
        createWorkspace(accessToken, trimmedName),
      );
      setWorkspaces((currentWorkspaces) => [...currentWorkspaces, workspace]);
      setSelectedWorkspace(workspace);
      setWorkspaceName("");
    } catch (error) {
      setWorkspaceError(
        error instanceof ApiError ? error.message : "Could not create workspace.",
      );
    } finally {
      setIsCreatingWorkspace(false);
    }
  }

  async function handleDeleteWorkspace(workspace: Workspace): Promise<void> {
    const confirmed = await confirm({
      title: "Delete workspace",
      message: `Delete workspace "${workspace.name}"? This permanently removes the workspace and its data.`,
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }

    setWorkspaceError(null);
    setDeletingWorkspaceIds((currentIds) => [...currentIds, workspace.id]);

    try {
      await withAuthenticatedSession((accessToken) => deleteWorkspace(accessToken, workspace.id));
      setWorkspaces((currentWorkspaces) => {
        const nextWorkspaces = currentWorkspaces.filter(
          (currentWorkspace) => currentWorkspace.id !== workspace.id,
        );
        setSelectedWorkspace((currentWorkspace) =>
          currentWorkspace?.id === workspace.id
            ? getInitialWorkspace(nextWorkspaces)
            : currentWorkspace,
        );
        return nextWorkspaces;
      });
      setAuditLogs([]);
    } catch (error) {
      setWorkspaceError(
        error instanceof ApiError ? error.message : "Could not delete workspace.",
      );
    } finally {
      setDeletingWorkspaceIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== workspace.id),
      );
    }
  }

  async function handleCreateWorkspaceInvitation(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    const email = workspaceInvitationEmail.trim().toLowerCase();
    if (!email) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setIsCreatingWorkspaceInvitation(true);

    try {
      const invitation = await withAuthenticatedSession((accessToken) =>
        createWorkspaceInvitation(accessToken, workspaceAtSubmit.id, {
          email,
          role: workspaceInvitationRole,
        }),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitations((currentInvitations) => [invitation, ...currentInvitations]);
      setLatestWorkspaceInvitationToken(invitation.invitation_token);
      setWorkspaceInvitationEmail("");
      setWorkspaceInvitationRole("member");
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not create workspace invitation.",
      );
    } finally {
      setIsCreatingWorkspaceInvitation(false);
    }
  }

  async function handleCopyLatestWorkspaceInvitation(): Promise<void> {
    if (latestWorkspaceInvitationToken === null) {
      return;
    }
    const invitationUrl = `${window.location.origin}${window.location.pathname}#invite/${latestWorkspaceInvitationToken}`;
    try {
      await navigator.clipboard.writeText(invitationUrl);
      setWorkspaceInvitationError(null);
    } catch {
      setWorkspaceInvitationError("Could not copy invitation link.");
    }
  }

  async function handleWorkspaceMemberRoleChange(
    member: WorkspaceMember,
    role: WorkspaceInvitationRole,
  ): Promise<void> {
    if (selectedWorkspace === null || selectedWorkspace.role !== "owner" || member.role === role) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setUpdatingWorkspaceMemberIds((currentIds) => [...currentIds, member.id]);

    try {
      const updatedMember = await withAuthenticatedSession((accessToken) =>
        updateWorkspaceMemberRole(accessToken, workspaceAtSubmit.id, member.id, role),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceMembers((currentMembers) =>
        currentMembers.map((currentMember) =>
          currentMember.id === updatedMember.id ? updatedMember : currentMember,
        ),
      );
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not update workspace member.",
      );
    } finally {
      setUpdatingWorkspaceMemberIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== member.id),
      );
    }
  }

  async function handleRemoveWorkspaceMember(member: WorkspaceMember): Promise<void> {
    if (selectedWorkspace === null || selectedWorkspace.role !== "owner" || member.role === "owner") {
      return;
    }
    const confirmed = await confirm({
      title: "Remove member",
      message: `Remove ${member.email} from this workspace?`,
      confirmLabel: "Remove",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setRemovingWorkspaceMemberIds((currentIds) => [...currentIds, member.id]);

    try {
      await withAuthenticatedSession((accessToken) =>
        removeWorkspaceMember(accessToken, workspaceAtSubmit.id, member.id),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceMembers((currentMembers) =>
        currentMembers.filter((currentMember) => currentMember.id !== member.id),
      );
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not remove workspace member.",
      );
    } finally {
      setRemovingWorkspaceMemberIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== member.id),
      );
    }
  }

  async function handleRevokeWorkspaceInvitation(
    invitation: WorkspaceInvitation,
  ): Promise<void> {
    if (
      selectedWorkspace === null ||
      !canManageSelectedWorkspace ||
      invitation.status !== "pending"
    ) {
      return;
    }
    const confirmed = await confirm({
      title: "Revoke invitation",
      message: `Revoke the invitation for ${invitation.email}?`,
      confirmLabel: "Revoke",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setRevokingWorkspaceInvitationIds((currentIds) => [...currentIds, invitation.id]);

    try {
      const revokedInvitation = await withAuthenticatedSession((accessToken) =>
        revokeWorkspaceInvitation(accessToken, workspaceAtSubmit.id, invitation.id),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitations((currentInvitations) =>
        currentInvitations.filter(
          (currentInvitation) => currentInvitation.id !== revokedInvitation.id,
        ),
      );
      setLatestWorkspaceInvitationToken(null);
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not revoke workspace invitation.",
      );
    } finally {
      setRevokingWorkspaceInvitationIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== invitation.id),
      );
    }
  }

  async function handleSaveLlmConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setConnectionError(null);
    setIsSavingLlmConnection(true);

    try {
      const payload = {
        name: llmForm.name.trim(),
        provider_type: llmForm.providerType,
        api_key: llmForm.apiKey || null,
        base_url: selectedLlmCapability?.supports_custom_base_url
          ? llmForm.baseUrl.trim() || null
          : null,
        default_model: llmForm.defaultModel.trim(),
      };
      const connection = await withAuthenticatedSession((accessToken) =>
        editingLlmConnectionId
          ? updateLlmProviderConnection(
              accessToken,
              selectedWorkspace.id,
              editingLlmConnectionId,
              payload,
            )
          : createLlmProviderConnection(accessToken, selectedWorkspace.id, {
              ...payload,
              api_key: llmForm.apiKey,
            }),
      );
      setLlmConnections((currentConnections) =>
        editingLlmConnectionId
          ? currentConnections.map((currentConnection) =>
              currentConnection.id === connection.id ? connection : currentConnection,
            )
          : [...currentConnections, connection],
      );
      await refreshAuditLogs();
      await handleTestConnection("llm", connection.id);
      resetLlmConnectionForm();
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not save LLM provider.",
      );
    } finally {
      setIsSavingLlmConnection(false);
    }
  }

  async function handleSaveDatabaseConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setConnectionError(null);
    setIsSavingDatabaseConnection(true);

    try {
      const payload = {
        name: databaseForm.name.trim(),
        provider_type: databaseForm.providerType,
        database_name: databaseForm.databaseName.trim(),
        host: isSqliteDatabase ? null : databaseForm.host.trim() || null,
        port: isSqliteDatabase ? null : databaseForm.port ? Number(databaseForm.port) : null,
        username: isSqliteDatabase ? null : databaseForm.username.trim() || null,
        password: isSqliteDatabase ? null : databaseForm.password || null,
        ssl_mode: isSqliteDatabase ? null : databaseForm.sslMode.trim() || null,
      };
      const connection = await withAuthenticatedSession((accessToken) =>
        editingDatabaseConnectionId
          ? updateDatabaseConnection(
              accessToken,
              selectedWorkspace.id,
              editingDatabaseConnectionId,
              payload,
            )
          : createDatabaseConnection(accessToken, selectedWorkspace.id, payload),
      );
      setDatabaseConnections((currentConnections) =>
        editingDatabaseConnectionId
          ? currentConnections.map((currentConnection) =>
              currentConnection.id === connection.id ? connection : currentConnection,
            )
          : [...currentConnections, connection],
      );
      setMetadataConnectionId((currentConnectionId) => currentConnectionId || connection.id);
      await refreshAuditLogs();
      await handleTestConnection("database", connection.id);
      resetDatabaseConnectionForm();
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not save database connection.",
      );
    } finally {
      setIsSavingDatabaseConnection(false);
    }
  }

  function closeConnectionAccessEditor(): void {
    setAccessEditorConnectionId(null);
    setConnectionAccess(null);
    setConnectionAccessMembers([]);
    setConnectionAccessError(null);
    setIsLoadingConnectionAccess(false);
    setIsUpdatingConnectionAccess(false);
    setGrantMemberUserId("");
  }

  async function openConnectionAccessEditor(connectionId: string): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }
    if (accessEditorConnectionId === connectionId) {
      closeConnectionAccessEditor();
      return;
    }

    setAccessEditorConnectionId(connectionId);
    setConnectionAccess(null);
    setConnectionAccessMembers([]);
    setConnectionAccessError(null);
    setGrantMemberUserId("");
    setIsLoadingConnectionAccess(true);
    try {
      const [access, members] = await withAuthenticatedSession((accessToken) =>
        Promise.all([
          getDatabaseConnectionAccess(accessToken, selectedWorkspace.id, connectionId),
          listWorkspaceMembers(accessToken, selectedWorkspace.id),
        ]),
      );
      setConnectionAccess(access);
      setConnectionAccessMembers(members);
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not load connection access.",
      );
    } finally {
      setIsLoadingConnectionAccess(false);
    }
  }

  function applyConnectionAccess(access: DatabaseConnectionAccess): void {
    setConnectionAccess(access);
    setDatabaseConnections((currentConnections) =>
      currentConnections.map((connection) =>
        connection.id === access.database_connection_id
          ? { ...connection, access_restricted: access.access_restricted }
          : connection,
      ),
    );
  }

  async function handleToggleConnectionAccessRestricted(
    accessRestricted: boolean,
  ): Promise<void> {
    if (selectedWorkspace === null || accessEditorConnectionId === null) {
      return;
    }

    setIsUpdatingConnectionAccess(true);
    setConnectionAccessError(null);
    try {
      const access = await withAuthenticatedSession((accessToken) =>
        updateDatabaseConnectionAccess(
          accessToken,
          selectedWorkspace.id,
          accessEditorConnectionId,
          accessRestricted,
        ),
      );
      applyConnectionAccess(access);
      await refreshAuditLogs();
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not update connection access.",
      );
    } finally {
      setIsUpdatingConnectionAccess(false);
    }
  }

  async function handleGrantConnectionAccess(): Promise<void> {
    if (
      selectedWorkspace === null ||
      accessEditorConnectionId === null ||
      !grantMemberUserId
    ) {
      return;
    }

    setIsUpdatingConnectionAccess(true);
    setConnectionAccessError(null);
    try {
      const access = await withAuthenticatedSession((accessToken) =>
        grantDatabaseConnectionAccess(
          accessToken,
          selectedWorkspace.id,
          accessEditorConnectionId,
          grantMemberUserId,
        ),
      );
      applyConnectionAccess(access);
      setGrantMemberUserId("");
      await refreshAuditLogs();
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not grant connection access.",
      );
    } finally {
      setIsUpdatingConnectionAccess(false);
    }
  }

  async function handleRevokeConnectionAccess(userId: string): Promise<void> {
    if (selectedWorkspace === null || accessEditorConnectionId === null) {
      return;
    }

    setIsUpdatingConnectionAccess(true);
    setConnectionAccessError(null);
    try {
      const access = await withAuthenticatedSession((accessToken) =>
        revokeDatabaseConnectionAccess(
          accessToken,
          selectedWorkspace.id,
          accessEditorConnectionId,
          userId,
        ),
      );
      applyConnectionAccess(access);
      await refreshAuditLogs();
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not revoke connection access.",
      );
    } finally {
      setIsUpdatingConnectionAccess(false);
    }
  }

  function closeConnectionPolicyEditor(): void {
    setPolicyEditorConnectionId(null);
    setPolicyRules(null);
    setPolicyRulesError(null);
    setIsLoadingPolicyRules(false);
    setIsUpdatingPolicyRules(false);
    setPolicyRuleType("deny_table");
    setPolicyRuleTableName("");
    setPolicyRuleColumnName("");
  }

  async function openConnectionPolicyEditor(connectionId: string): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }
    if (policyEditorConnectionId === connectionId) {
      closeConnectionPolicyEditor();
      return;
    }

    closeConnectionPolicyEditor();
    setPolicyEditorConnectionId(connectionId);
    setIsLoadingPolicyRules(true);
    try {
      const rules = await withAuthenticatedSession((accessToken) =>
        listDataAccessPolicyRules(accessToken, selectedWorkspace.id, connectionId),
      );
      setPolicyRules(rules);
    } catch (error) {
      setPolicyRulesError(
        error instanceof ApiError ? error.message : "Could not load the data access policy.",
      );
    } finally {
      setIsLoadingPolicyRules(false);
    }
  }

  async function handleCreatePolicyRule(): Promise<void> {
    if (
      selectedWorkspace === null ||
      policyEditorConnectionId === null ||
      policyRuleDraftError !== null
    ) {
      return;
    }

    setIsUpdatingPolicyRules(true);
    setPolicyRulesError(null);
    try {
      const rules = await withAuthenticatedSession((accessToken) =>
        createDataAccessPolicyRule(accessToken, selectedWorkspace.id, policyEditorConnectionId, {
          rule_type: policyRuleType,
          table_name: policyRuleTableName,
          ...(policyRuleType === "deny_column"
            ? { column_name: policyRuleColumnName }
            : {}),
        }),
      );
      setPolicyRules(rules);
      setPolicyRuleTableName("");
      setPolicyRuleColumnName("");
      await refreshAuditLogs();
    } catch (error) {
      setPolicyRulesError(
        error instanceof ApiError ? error.message : "Could not add the policy rule.",
      );
    } finally {
      setIsUpdatingPolicyRules(false);
    }
  }

  async function handleDeletePolicyRule(ruleId: string): Promise<void> {
    if (selectedWorkspace === null || policyEditorConnectionId === null) {
      return;
    }

    setIsUpdatingPolicyRules(true);
    setPolicyRulesError(null);
    try {
      const rules = await withAuthenticatedSession((accessToken) =>
        deleteDataAccessPolicyRule(
          accessToken,
          selectedWorkspace.id,
          policyEditorConnectionId,
          ruleId,
        ),
      );
      setPolicyRules(rules);
      await refreshAuditLogs();
    } catch (error) {
      setPolicyRulesError(
        error instanceof ApiError ? error.message : "Could not delete the policy rule.",
      );
    } finally {
      setIsUpdatingPolicyRules(false);
    }
  }

  async function handleTestConnection(
    connectionType: "llm" | "database",
    connectionId: string,
  ) {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setTestingConnectionIds((currentIds) => [...currentIds, connectionId]);
    setConnectionTestResults((currentResults) => {
      const nextResults = { ...currentResults };
      delete nextResults[connectionId];
      return nextResults;
    });

    try {
      const result =
        connectionType === "llm"
          ? await withAuthenticatedSession((accessToken) =>
              testLlmProviderConnection(accessToken, selectedWorkspace.id, connectionId),
            )
          : await withAuthenticatedSession((accessToken) =>
              testDatabaseConnection(accessToken, selectedWorkspace.id, connectionId),
            );
      setConnectionTestResults((currentResults) => ({
        ...currentResults,
        [connectionId]: result,
      }));
      await refreshAuditLogs();
    } catch (error) {
      setConnectionTestResults((currentResults) => ({
        ...currentResults,
        [connectionId]: {
          is_successful: false,
          message: error instanceof ApiError ? error.message : "Connection test failed.",
        },
      }));
    } finally {
      setTestingConnectionIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== connectionId),
      );
    }
  }

  async function handleDeleteConnection(
    connectionType: "llm" | "database",
    connectionId: string,
    connectionName: string,
  ): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    const confirmed = await confirm({
      title: "Delete connection",
      message: `Delete connection "${connectionName}"?`,
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }

    setConnectionError(null);
    setDeletingConnectionIds((currentIds) => [...currentIds, connectionId]);

    try {
      if (connectionType === "llm") {
        await withAuthenticatedSession((accessToken) =>
          deleteLlmProviderConnection(accessToken, selectedWorkspace.id, connectionId),
        );
        setLlmConnections((currentConnections) =>
          currentConnections.filter((connection) => connection.id !== connectionId),
        );
      } else {
        await withAuthenticatedSession((accessToken) =>
          deleteDatabaseConnection(accessToken, selectedWorkspace.id, connectionId),
        );
        setDatabaseConnections((currentConnections) =>
          currentConnections.filter((connection) => connection.id !== connectionId),
        );
        setMetadataConnectionId((currentConnectionId) =>
          currentConnectionId === connectionId ? "" : currentConnectionId,
        );
        setDatabaseSchema(null);
        setDatabaseRoutines(null);
        if (accessEditorConnectionId === connectionId) {
          closeConnectionAccessEditor();
        }
        if (policyEditorConnectionId === connectionId) {
          closeConnectionPolicyEditor();
        }
      }
      setConnectionTestResults((currentResults) => {
        const nextResults = { ...currentResults };
        delete nextResults[connectionId];
        return nextResults;
      });
      await refreshAuditLogs();
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not delete connection.",
      );
    } finally {
      setDeletingConnectionIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== connectionId),
      );
    }
  }

  async function handleDiscoverMetadata(): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace || !metadataConnectionId) {
      return;
    }
    const shouldDiscoverSchema = selectedMetadataCapability?.supports_schema_discovery === true;
    const shouldDiscoverRoutines = selectedMetadataCapability?.supports_routine_discovery === true;
    if (!shouldDiscoverSchema && !shouldDiscoverRoutines) {
      setMetadataError("Metadata discovery is not supported for this database provider.");
      return;
    }

    setMetadataError(null);
    setIsDiscoveringMetadata(true);

    try {
      const [schemaResult, routinesResult] = await Promise.allSettled([
        shouldDiscoverSchema
          ? withAuthenticatedSession((accessToken) =>
              discoverDatabaseSchema(accessToken, selectedWorkspace.id, metadataConnectionId, {
                refresh: true,
              }),
            )
          : Promise.resolve(null),
        shouldDiscoverRoutines
          ? withAuthenticatedSession((accessToken) =>
              discoverDatabaseRoutines(accessToken, selectedWorkspace.id, metadataConnectionId, {
                refresh: true,
              }),
            )
          : Promise.resolve(null),
      ]);
      if (schemaResult.status === "fulfilled" && schemaResult.value !== null) {
        setDatabaseSchema(schemaResult.value);
      }
      if (routinesResult.status === "fulfilled" && routinesResult.value !== null) {
        setDatabaseRoutines(routinesResult.value);
      }
      if (schemaResult.status === "rejected") {
        setMetadataError(
          schemaResult.reason instanceof ApiError
            ? schemaResult.reason.message
            : "Could not discover database metadata.",
        );
        return;
      }
      if (routinesResult.status === "rejected") {
        setMetadataError(
          routinesResult.reason instanceof ApiError
            ? routinesResult.reason.message
            : "Could not discover database metadata.",
        );
        return;
      }
      await refreshAuditLogs(selectedWorkspace);
    } catch (error) {
      setMetadataError(
        error instanceof ApiError ? error.message : "Could not discover database metadata.",
      );
    } finally {
      setIsDiscoveringMetadata(false);
    }
  }

  async function handleCreateChatSession(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (selectedWorkspace === null) {
      return;
    }

    setChatSessionError(null);
    setIsCreatingChatSession(true);

    try {
      const session = await withAuthenticatedSession((accessToken) =>
        createChatSession(
          accessToken,
          selectedWorkspace.id,
          chatSessionTitle.trim() || null,
        ),
      );
      setChatSessions((currentSessions) => [session, ...currentSessions]);
      setSelectedChatSession(session);
      setChatMessages([]);
      setChatSessionTitle("");
      await refreshAuditLogs(selectedWorkspace);
    } catch (error) {
      setChatSessionError(
        error instanceof ApiError ? error.message : "Could not create chat session.",
      );
    } finally {
      setIsCreatingChatSession(false);
    }
  }

  async function handleDeleteChatSession(chatSession: ChatSession): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }

    const confirmed = await confirm({
      title: "Delete chat",
      message: `Delete chat "${chatSession.title}"? This cannot be undone.`,
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }

    setChatSessionError(null);
    setDeletingChatSessionIds((currentIds) => [...currentIds, chatSession.id]);

    try {
      await withAuthenticatedSession((accessToken) =>
        deleteChatSession(accessToken, selectedWorkspace.id, chatSession.id),
      );
      setChatSessions((currentSessions) => {
        const nextSessions = currentSessions.filter((session) => session.id !== chatSession.id);
        setSelectedChatSession((currentSession) =>
          currentSession?.id === chatSession.id ? nextSessions[0] ?? null : currentSession,
        );
        return nextSessions;
      });
      setChatMessages([]);
      // Drop this chat's per-session state so the maps don't grow unbounded.
      setChatConnectionSelectionBySession((current) => {
        if (!(chatSession.id in current)) {
          return current;
        }
        const next = { ...current };
        delete next[chatSession.id];
        return next;
      });
      setChatThinkingPhaseBySession((current) => {
        if (!(chatSession.id in current)) {
          return current;
        }
        const next = { ...current };
        delete next[chatSession.id];
        return next;
      });
      await refreshAuditLogs(selectedWorkspace);
    } catch (error) {
      setChatSessionError(
        error instanceof ApiError ? error.message : "Could not delete chat session.",
      );
    } finally {
      setDeletingChatSessionIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== chatSession.id),
      );
    }
  }

  async function handleClearChatMessages(): Promise<void> {
    if (selectedWorkspace === null || selectedChatSession === null || chatMessages.length === 0) {
      return;
    }

    const confirmed = await confirm({
      title: "Clear messages",
      message: `Clear all messages in "${selectedChatSession.title}"?`,
      confirmLabel: "Clear",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }

    setChatMessageError(null);
    setIsClearingChatMessages(true);

    try {
      await withAuthenticatedSession((accessToken) =>
        clearChatMessages(accessToken, selectedWorkspace.id, selectedChatSession.id),
      );
      setChatMessages([]);
      setChatMessageDraft("");
      await refreshAuditLogs(selectedWorkspace);
    } catch (error) {
      setChatMessageError(
        error instanceof ApiError ? error.message : "Could not clear chat messages.",
      );
    } finally {
      setIsClearingChatMessages(false);
    }
  }

  async function handleCreateChatMessage(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (
      selectedWorkspace === null ||
      selectedChatSession === null ||
      selectedChatLlmConnection === null ||
      selectedChatDatabaseConnection === null ||
      !isChatReady
    ) {
      return;
    }

    const content = chatMessageDraft.trim();
    if (!content) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;
    const chatSessionAtSubmit = selectedChatSession;
    const chatSessionIdAtSubmit = chatSessionAtSubmit.id;

    setChatMessageError(null);
    // Register this chat as in-flight (phase null until the first event). Other
    // chats keep their own state, so concurrent questions don't block each other.
    setChatThinkingPhaseBySession((current) => ({
      ...current,
      [chatSessionIdAtSubmit]: null,
    }));

    try {
      const response = await withAuthenticatedSession((accessToken) =>
        askChatQuestionStream(
          accessToken,
          workspaceAtSubmit.id,
          chatSessionAtSubmit.id,
          {
            question: content,
            llm_provider_connection_id: selectedChatLlmConnection.id,
            database_connection_id: selectedChatDatabaseConnection.id,
          },
          (phase) => {
            setChatThinkingPhaseBySession((current) =>
              chatSessionIdAtSubmit in current
                ? { ...current, [chatSessionIdAtSubmit]: phase }
                : current,
            );
          },
        ),
      );
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessages((currentMessages) => [
        ...currentMessages,
        response.user_message,
        response.assistant_message,
      ]);
      markChatSessionActive(chatSessionAtSubmit.id, response.assistant_message.updated_at);
      setChatMessageDraft("");
      await refreshAuditLogs(workspaceAtSubmit);
      if (activeSection === "memory") {
        await refreshQueryMemoryCandidates(workspaceAtSubmit);
      }
    } catch (error) {
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessageError(
        error instanceof ApiError ? error.message : "Could not ask the assistant.",
      );
    } finally {
      setChatThinkingPhaseBySession((current) => {
        if (!(chatSessionIdAtSubmit in current)) {
          return current;
        }
        const next = { ...current };
        delete next[chatSessionIdAtSubmit];
        return next;
      });
    }
  }

  async function handleChatMessageFeedback(
    message: ChatMessage,
    rating: ChatMessageFeedbackRating,
  ): Promise<void> {
    if (
      selectedWorkspace === null ||
      selectedChatSession === null ||
      message.role !== "assistant"
    ) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;
    const chatSessionAtSubmit = selectedChatSession;

    setChatMessageError(null);
    setFeedbackingChatMessageIds((currentIds) => [...currentIds, message.id]);

    try {
      const feedback = await withAuthenticatedSession((accessToken) =>
        upsertChatMessageFeedback(
          accessToken,
          selectedWorkspace.id,
          selectedChatSession.id,
          message.id,
          {
            rating,
            reason: getChatFeedbackReason(rating),
          },
        ),
      );
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessages((currentMessages) =>
        currentMessages.map((currentMessage) =>
          currentMessage.id === message.id
            ? {
                ...currentMessage,
                metadata: {
                  ...currentMessage.metadata,
                  user_feedback: {
                    feedback_id: feedback.id,
                    rating: feedback.rating,
                    reason: feedback.reason,
                  },
                },
              }
            : currentMessage,
        ),
      );
      markChatSessionActive(chatSessionAtSubmit.id, feedback.updated_at);
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessageError(
        error instanceof ApiError ? error.message : "Could not record feedback.",
      );
    } finally {
      setFeedbackingChatMessageIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== message.id),
      );
    }
  }

  function getChatFeedbackReason(rating: ChatMessageFeedbackRating): string {
    if (rating === "positive") {
      return "correct";
    }
    if (rating === "negative") {
      return "not_useful";
    }
    return "unclear";
  }

  // Returns null on success or the error text the inline SQL editor should show
  // (validation and safety rejections come back from the API as 400 details).
  async function handleRerunChatMessageSql(
    message: ChatMessage,
    sql: string,
  ): Promise<string | null> {
    if (
      selectedWorkspace === null ||
      selectedChatSession === null ||
      message.role !== "assistant"
    ) {
      return "Select a chat session before running edited SQL.";
    }
    const workspaceAtSubmit = selectedWorkspace;
    const chatSessionAtSubmit = selectedChatSession;

    try {
      const response = await withAuthenticatedSession((accessToken) =>
        rerunChatMessageSql(
          accessToken,
          workspaceAtSubmit.id,
          chatSessionAtSubmit.id,
          message.id,
          { sql },
        ),
      );
      if (isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        setChatMessages((currentMessages) => [
          ...currentMessages,
          response.assistant_message,
        ]);
        markChatSessionActive(
          chatSessionAtSubmit.id,
          response.assistant_message.updated_at,
        );
        await refreshAuditLogs(workspaceAtSubmit);
      }
      return null;
    } catch (error) {
      return error instanceof ApiError ? error.message : "Could not run the edited SQL.";
    }
  }

  async function handleReviewQueryMemoryCandidate(
    candidate: QueryMemoryCandidate,
    status: QueryMemoryCandidateStatus,
  ): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setQueryMemoryError(null);
    setReviewingQueryMemoryCandidateIds((currentIds) => [...currentIds, candidate.id]);

    try {
      const updatedCandidate = await withAuthenticatedSession((accessToken) =>
        reviewQueryMemoryCandidate(accessToken, workspaceAtSubmit.id, candidate.id, {
          status,
          review_note: `${status} from memory review UI`,
        }),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setQueryMemoryCandidates((currentCandidates) => {
        if (queryMemoryStatus !== "all" && updatedCandidate.status !== queryMemoryStatus) {
          return currentCandidates.filter(
            (currentCandidate) => currentCandidate.id !== updatedCandidate.id,
          );
        }
        return currentCandidates.map((currentCandidate) =>
          currentCandidate.id === updatedCandidate.id ? updatedCandidate : currentCandidate,
        );
      });
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setQueryMemoryError(
        error instanceof ApiError ? error.message : "Could not review query memory.",
      );
    } finally {
      setReviewingQueryMemoryCandidateIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== candidate.id),
      );
    }
  }

  return (
    <main className={`app-shell theme-${themeMode}`}>
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="brand-mark small sidebar-brand-mark">
            <Database size={20} />
          </div>
          <div>
            <strong>SQL Assistant</strong>
            <span>Workspace console</span>
          </div>
        </div>
        <nav aria-label="Main navigation">
          {dashboardSections.map((section) => {
            const SectionIcon = dashboardSectionIcons[section.id];
            return (
              <a
                className={activeSection === section.id ? "active" : ""}
                href={`#${section.id}`}
                key={section.id}
                onClick={() => setActiveSection(section.id)}
              >
                <SectionIcon size={17} />
                <span>{section.label}</span>
                <small>{section.navIndex}</small>
              </a>
            );
          })}
        </nav>
        <div className="sidebar-account">
          <div className="sidebar-account-tools">
            <p>Signed in as</p>
            <button
              aria-label={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
              className="theme-toggle"
              onClick={onToggleTheme}
              title={`Switch to ${themeMode === "dark" ? "light" : "dark"} theme`}
              type="button"
            >
              {themeMode === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>
          <div className="sidebar-account-card">
            <span>{getWorkspaceInitials(authState.user.full_name || authState.user.email)}</span>
            <div>
              <strong>{authState.user.full_name || authState.user.email}</strong>
              <small>{authState.user.email}</small>
            </div>
            <button aria-label="Logout" onClick={() => onLogout()} type="button">
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </aside>

      <section className="workspace-view">
        {activeSection === "overview" ? (
          <section className="workspace-layout" id="overview" aria-label="Workspace setup">
            <section className="workspace-panel" aria-label="Workspace selection">
              <div className="panel-header">
                <div>
                  <p className="eyebrow">Workspace</p>
                  <h3>Select or create a workspace</h3>
                </div>
                <span>{workspaces.length}</span>
              </div>

              {workspaceError ? <p className="form-error">{workspaceError}</p> : null}

              <form className="workspace-form" onSubmit={handleCreateWorkspace}>
                <input
                  aria-label="Workspace name"
                  onChange={(event) => setWorkspaceName(event.target.value)}
                  placeholder="Acme analytics"
                  value={workspaceName}
                />
                <button
                  className="primary-button compact"
                  disabled={isCreatingWorkspace || !workspaceName.trim()}
                  type="submit"
                >
                  <Plus size={17} />
                  {isCreatingWorkspace ? "Creating" : "Create"}
                </button>
              </form>

              <div className="workspace-list">
                {isLoadingWorkspaces ? <p className="empty-state">Loading workspaces...</p> : null}
                {!isLoadingWorkspaces && workspaces.length === 0 ? (
                  <p className="empty-state">Create your first workspace to continue setup.</p>
                ) : null}
                {workspaces.map((workspace) => (
                  <article
                    className={selectedWorkspace?.id === workspace.id ? "active" : ""}
                    key={workspace.id}
                  >
                    <button onClick={() => setSelectedWorkspace(workspace)} type="button">
                      <span>{getWorkspaceInitials(workspace.name)}</span>
                      <div>
                        <strong>{workspace.name}</strong>
                        <small>{workspace.role}</small>
                      </div>
                    </button>
                    <button
                      aria-label={`Delete ${workspace.name}`}
                      className="workspace-delete-button"
                      disabled={
                        workspace.role !== "owner" || deletingWorkspaceIds.includes(workspace.id)
                      }
                      onClick={() => void handleDeleteWorkspace(workspace)}
                      type="button"
                    >
                      <Trash2 size={16} />
                    </button>
                  </article>
                ))}
              </div>
            </section>

            <section className="workspace-summary" aria-label="Selected workspace summary">
              <p className="eyebrow">Selected workspace</p>
              {selectedWorkspace ? (
                <>
                  <div className="workspace-hero">
                    <span>{getWorkspaceInitials(selectedWorkspace.name)}</span>
                    <div>
                      <h2>{selectedWorkspace.name}</h2>
                      <p>{selectedWorkspace.slug}</p>
                    </div>
                  </div>
                  <div className="workspace-summary-details">
                    <div>
                      <strong>{llmConnections.length}</strong>
                      <span>LLM providers</span>
                    </div>
                    <div>
                      <strong>{databaseConnections.length}</strong>
                      <span>Databases</span>
                    </div>
                    <div>
                      <strong>{chatSessions.length}</strong>
                      <span>Chat sessions</span>
                    </div>
                  </div>
                  <div className="workspace-activity-list" aria-label="Workspace readiness">
                    <p className="eyebrow">Setup signals</p>
                    <div>
                      <span className={llmConnections.length > 0 ? "ready" : ""} />
                      <strong>LLM provider</strong>
                      <small>
                        {llmConnections.length > 0
                          ? `${llmConnections.length} connected`
                          : "Connect a provider"}
                      </small>
                    </div>
                    <div>
                      <span className={databaseConnections.length > 0 ? "ready" : ""} />
                      <strong>Database</strong>
                      <small>
                        {databaseConnections.length > 0
                          ? `${databaseConnections.length} connected`
                          : "Connect a database"}
                      </small>
                    </div>
                    <div>
                      <span className={chatSessions.length > 0 ? "ready" : ""} />
                      <strong>Chat sessions</strong>
                      <small>
                        {chatSessions.length > 0
                          ? `${chatSessions.length} active`
                          : "Create a session"}
                      </small>
                    </div>
                  </div>
                </>
              ) : (
                <p className="empty-state">No workspace selected yet.</p>
              )}
            </section>
          </section>
        ) : null}

        {activeSection === "connections" ? (
          <section className="connection-setup" id="connections" aria-label="Connection setup">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Connections</p>
                <h3>Connect providers for {selectedWorkspace?.name ?? "a workspace"}</h3>
              </div>
              {isLoadingConnections ? <span>Loading</span> : null}
            </div>

            {connectionError ? <p className="form-error">{connectionError}</p> : null}

            {!canManageSelectedWorkspace ? (
              <AccessNotice message="Workspace admin access is required to manage provider and database connections." />
            ) : (
              <div className="connection-grid">
                <form className="connection-card" onSubmit={handleSaveLlmConnection}>
                  <div className="connection-card-header">
                    <span>
                      <Sparkles size={18} />
                    </span>
                    <div>
                      <h3>LLM provider</h3>
                      <p>
                        {editingLlmConnectionId
                          ? "Editing connection"
                          : `${llmConnections.length} connected`}
                      </p>
                    </div>
                  </div>

                  <label>
                    Name
                    <input
                      onChange={(event) => setLlmForm({ ...llmForm, name: event.target.value })}
                      placeholder="OpenAI production"
                      required
                      value={llmForm.name}
                    />
                  </label>

                  <label>
                    Provider
                    <select
                      onChange={(event) => {
                        const providerType = event.target.value as LlmProviderType;
                        const providerCapability = capabilities?.llm_providers.find(
                          (provider) => provider.provider_type === providerType,
                        );
                        setLlmForm({
                          ...llmForm,
                          providerType,
                          baseUrl: providerCapability?.default_base_url ?? "",
                          defaultModel: providerCapability?.default_model ?? "",
                        });
                      }}
                      value={llmForm.providerType}
                    >
                      {(capabilities?.llm_providers ?? []).map((provider) => (
                        <option key={provider.provider_type} value={provider.provider_type}>
                          {provider.label}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label>
                    {llmApiKeyRequired ? "API key" : "API key (optional)"}
                    <input
                      onChange={(event) =>
                        setLlmForm({ ...llmForm, apiKey: event.target.value })
                      }
                      placeholder={
                        editingLlmConnectionId
                          ? "Leave blank to keep current key"
                          : llmApiKeyRequired
                            ? "Stored encrypted"
                            : "Not required for local models"
                      }
                      required={editingLlmConnectionId === null && llmApiKeyRequired}
                      type="password"
                      value={llmForm.apiKey}
                    />
                  </label>

                  <div className={shouldShowLlmBaseUrl ? "field-row" : undefined}>
                    {shouldShowLlmBaseUrl ? (
                      <label>
                        Base URL
                        <input
                          disabled={selectedLlmCapability?.supports_custom_base_url === false}
                          onChange={(event) =>
                            setLlmForm({ ...llmForm, baseUrl: event.target.value })
                          }
                          placeholder={
                            selectedLlmCapability?.default_base_url ??
                            (selectedLlmCapability?.supports_custom_base_url
                              ? "Optional"
                              : "Managed")
                          }
                          value={llmForm.baseUrl}
                        />
                      </label>
                    ) : null}
                    <label>
                      Model
                      <input
                        onChange={(event) =>
                          setLlmForm({ ...llmForm, defaultModel: event.target.value })
                        }
                        placeholder="Required"
                        value={llmForm.defaultModel}
                      />
                    </label>
                  </div>

                  <div className="connection-form-actions">
                    <button
                      className="primary-button compact"
                      disabled={
                        selectedWorkspace === null ||
                        isSavingLlmConnection ||
                        !llmForm.name.trim() ||
                        !llmForm.defaultModel.trim() ||
                        (editingLlmConnectionId === null && llmApiKeyRequired && !llmForm.apiKey)
                      }
                      type="submit"
                    >
                      {editingLlmConnectionId ? <Check size={17} /> : <Plus size={17} />}
                      {isSavingLlmConnection
                        ? "Saving"
                        : editingLlmConnectionId
                          ? "Update and test"
                          : "Save and test"}
                    </button>
                    {editingLlmConnectionId ? (
                      <button
                        className="ghost-button compact"
                        onClick={resetLlmConnectionForm}
                        type="button"
                      >
                        Cancel
                      </button>
                    ) : null}
                  </div>

                  <ConnectionList
                    emptyText="No LLM providers yet."
                    items={llmConnections.map((connection) => ({
                      id: connection.id,
                      label: connection.name,
                      meta: connection.provider_type,
                      result: connectionTestResults[connection.id],
                      isTesting: testingConnectionIds.includes(connection.id),
                      isDeleting: deletingConnectionIds.includes(connection.id),
                    }))}
                    onTest={(connectionId) => void handleTestConnection("llm", connectionId)}
                    onEdit={startEditingLlmConnection}
                    onDelete={(connectionId, connectionName) =>
                      void handleDeleteConnection("llm", connectionId, connectionName)
                    }
                  />
                </form>

                <form className="connection-card" onSubmit={handleSaveDatabaseConnection}>
                  <div className="connection-card-header">
                    <span>
                      <Server size={18} />
                    </span>
                    <div>
                      <h3>Database</h3>
                      <p>
                        {editingDatabaseConnectionId
                          ? "Editing connection"
                          : `${databaseConnections.length} connected`}
                      </p>
                    </div>
                  </div>

                  <label>
                    Name
                    <input
                      onChange={(event) =>
                        setDatabaseForm({ ...databaseForm, name: event.target.value })
                      }
                      placeholder="Production analytics"
                      required
                      value={databaseForm.name}
                    />
                  </label>

                  <div className="field-row">
                    <label>
                      Provider
                      <select
                        onChange={(event) => {
                          const providerType = event.target.value as DatabaseProviderType;
                          const providerCapability = capabilities?.database_providers.find(
                            (provider) => provider.provider_type === providerType,
                          );
                          setDatabaseForm({
                            ...databaseForm,
                            providerType,
                            host: providerType === "sqlite" ? "" : databaseForm.host,
                            port: providerCapability?.default_port?.toString() ?? "",
                            username:
                              providerType === "sqlite" ? "" : databaseForm.username,
                            password:
                              providerType === "sqlite" ? "" : databaseForm.password,
                          });
                        }}
                        value={databaseForm.providerType}
                      >
                        {(capabilities?.database_providers ?? []).map((provider) => (
                          <option key={provider.provider_type} value={provider.provider_type}>
                            {provider.label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Database
                      <input
                        onChange={(event) =>
                          setDatabaseForm({
                            ...databaseForm,
                            databaseName: event.target.value,
                          })
                        }
                        placeholder={isSqliteDatabase ? "/tmp/analytics.db" : "analytics"}
                        required
                        value={databaseForm.databaseName}
                      />
                    </label>
                  </div>

                  {isSqliteDatabase ? (
                    <p className="form-hint">
                      SQLite uses only the database file path. Network credentials are not
                      needed.
                    </p>
                  ) : (
                    <>
                      <div className="field-row">
                        <label>
                          Host
                          <input
                            onChange={(event) =>
                              setDatabaseForm({ ...databaseForm, host: event.target.value })
                            }
                            placeholder="localhost"
                            required
                            value={databaseForm.host}
                          />
                        </label>
                        <label>
                          Port
                          <input
                            inputMode="numeric"
                            onChange={(event) =>
                              setDatabaseForm({ ...databaseForm, port: event.target.value })
                            }
                            placeholder={
                              selectedDatabaseCapability?.default_port?.toString() ?? ""
                            }
                            value={databaseForm.port}
                          />
                        </label>
                      </div>

                      <div className="field-row">
                        <label>
                          Username
                          <input
                            onChange={(event) =>
                              setDatabaseForm({
                                ...databaseForm,
                                username: event.target.value,
                              })
                            }
                            placeholder="Optional"
                            value={databaseForm.username}
                          />
                        </label>
                        <label>
                          Password
                          <input
                            onChange={(event) =>
                              setDatabaseForm({
                                ...databaseForm,
                                password: event.target.value,
                              })
                            }
                            placeholder={
                              editingDatabaseConnectionId
                                ? "Leave blank to keep current password"
                                : "Stored encrypted"
                            }
                            type="password"
                            value={databaseForm.password}
                          />
                        </label>
                      </div>
                    </>
                  )}

                  <div className="connection-form-actions">
                    <button
                      className="primary-button compact"
                      disabled={
                        selectedWorkspace === null ||
                        isSavingDatabaseConnection ||
                        !databaseForm.name.trim() ||
                        !databaseForm.databaseName.trim()
                      }
                      type="submit"
                    >
                      {editingDatabaseConnectionId ? <Check size={17} /> : <Plus size={17} />}
                      {isSavingDatabaseConnection
                        ? "Saving"
                        : editingDatabaseConnectionId
                          ? "Update and test"
                          : "Save and test"}
                    </button>
                    {editingDatabaseConnectionId ? (
                      <button
                        className="ghost-button compact"
                        onClick={resetDatabaseConnectionForm}
                        type="button"
                      >
                        Cancel
                      </button>
                    ) : null}
                  </div>

                  <ConnectionList
                    emptyText="No databases yet."
                    items={databaseConnections.map((connection) => ({
                      id: connection.id,
                      label: connection.name,
                      meta: connection.provider_type,
                      result: connectionTestResults[connection.id],
                      isTesting: testingConnectionIds.includes(connection.id),
                      isDeleting: deletingConnectionIds.includes(connection.id),
                      isRestricted: connection.access_restricted === true,
                    }))}
                    onTest={(connectionId) => void handleTestConnection("database", connectionId)}
                    onEdit={startEditingDatabaseConnection}
                    onDelete={(connectionId, connectionName) =>
                      void handleDeleteConnection("database", connectionId, connectionName)
                    }
                    onManageAccess={(connectionId) =>
                      void openConnectionAccessEditor(connectionId)
                    }
                    onManagePolicy={(connectionId) =>
                      void openConnectionPolicyEditor(connectionId)
                    }
                  />
                </form>

                {accessEditorConnectionId !== null ? (
                  <div className="connection-card" aria-label="Connection access">
                    <div className="connection-card-header">
                      <span>
                        <Lock size={18} />
                      </span>
                      <div>
                        <h3>Connection access</h3>
                        <p>
                          {accessEditorConnection?.name ?? "Connection"}
                          {connectionAccess
                            ? ` · ${describeAccessState(
                                connectionAccess.access_restricted,
                                connectionAccess.grants.length,
                              )}`
                            : ""}
                        </p>
                      </div>
                    </div>

                    {connectionAccessError ? (
                      <p className="form-error">{connectionAccessError}</p>
                    ) : null}
                    {isLoadingConnectionAccess ? (
                      <p className="empty-state">Loading access...</p>
                    ) : null}

                    {connectionAccess ? (
                      <>
                        <label className="connection-access-toggle">
                          <input
                            checked={connectionAccess.access_restricted}
                            disabled={isUpdatingConnectionAccess}
                            onChange={(event) =>
                              void handleToggleConnectionAccessRestricted(event.target.checked)
                            }
                            type="checkbox"
                          />
                          Restrict access to selected members
                        </label>
                        <p className="form-hint">
                          Owners and admins always keep access. When restricted, other
                          members can only see and query this connection if they are
                          granted below.
                        </p>

                        {connectionAccess.access_restricted ? (
                          <>
                            <div className="field-row">
                              <label>
                                Grant member
                                <select
                                  disabled={
                                    isUpdatingConnectionAccess ||
                                    availableGrantMembers.length === 0
                                  }
                                  onChange={(event) =>
                                    setGrantMemberUserId(event.target.value)
                                  }
                                  value={grantMemberUserId}
                                >
                                  <option value="">
                                    {availableGrantMembers.length === 0
                                      ? "No members to grant"
                                      : "Select member"}
                                  </option>
                                  {availableGrantMembers.map((member) => (
                                    <option key={member.user_id} value={member.user_id}>
                                      {member.full_name ?? member.email}
                                    </option>
                                  ))}
                                </select>
                              </label>
                            </div>
                            <button
                              className="primary-button compact"
                              disabled={isUpdatingConnectionAccess || !grantMemberUserId}
                              onClick={() => void handleGrantConnectionAccess()}
                              type="button"
                            >
                              <Plus size={17} />
                              Grant access
                            </button>

                            {connectionAccess.grants.length === 0 ? (
                              <p className="empty-state">
                                No members granted yet. Only owners and admins can use
                                this connection.
                              </p>
                            ) : (
                              <div className="connection-list-compact">
                                {connectionAccess.grants.map((grant) => (
                                  <article key={grant.user_id}>
                                    <div className="connection-list-row">
                                      <div>
                                        <strong>{grantDisplayName(grant)}</strong>
                                        <span>{grant.email}</span>
                                      </div>
                                      <div className="connection-row-actions">
                                        <button
                                          aria-label={`Revoke access for ${grant.email}`}
                                          className="connection-icon-button danger"
                                          disabled={isUpdatingConnectionAccess}
                                          onClick={() =>
                                            void handleRevokeConnectionAccess(grant.user_id)
                                          }
                                          type="button"
                                        >
                                          <Trash2 size={15} />
                                        </button>
                                      </div>
                                    </div>
                                  </article>
                                ))}
                              </div>
                            )}
                          </>
                        ) : null}
                      </>
                    ) : null}

                    <div className="connection-form-actions">
                      <button
                        className="ghost-button compact"
                        onClick={closeConnectionAccessEditor}
                        type="button"
                      >
                        Close
                      </button>
                    </div>
                  </div>
                ) : null}

                {policyEditorConnectionId !== null ? (
                  <div className="connection-card" aria-label="Data access policy">
                    <div className="connection-card-header">
                      <span>
                        <Shield size={18} />
                      </span>
                      <div>
                        <h3>Data access policy</h3>
                        <p>
                          {policyEditorConnection?.name ?? "Connection"}
                          {policyRules
                            ? ` · ${describePolicyRuleCount(policyRules.rules.length)}`
                            : ""}
                        </p>
                      </div>
                    </div>

                    {policyRulesError ? (
                      <p className="form-error">{policyRulesError}</p>
                    ) : null}
                    {isLoadingPolicyRules ? (
                      <p className="empty-state">Loading policy rules...</p>
                    ) : null}

                    {policyRules ? (
                      <>
                        <p className="form-hint">
                          Deny rules block members from querying the named table or
                          column. Owners and admins always bypass them, and queries
                          that cannot be fully resolved are blocked whenever rules
                          exist.
                        </p>

                        <div className="field-row">
                          <label>
                            Rule type
                            <select
                              disabled={isUpdatingPolicyRules}
                              onChange={(event) =>
                                setPolicyRuleType(
                                  event.target.value === "deny_column"
                                    ? "deny_column"
                                    : "deny_table",
                                )
                              }
                              value={policyRuleType}
                            >
                              <option value="deny_table">Deny table</option>
                              <option value="deny_column">Deny column</option>
                            </select>
                          </label>
                          <label>
                            Table
                            <input
                              disabled={isUpdatingPolicyRules}
                              list="policy-rule-table-suggestions"
                              onChange={(event) =>
                                setPolicyRuleTableName(event.target.value)
                              }
                              placeholder="orders"
                              value={policyRuleTableName}
                            />
                          </label>
                          {policyRuleType === "deny_column" ? (
                            <label>
                              Column
                              <input
                                disabled={isUpdatingPolicyRules}
                                list="policy-rule-column-suggestions"
                                onChange={(event) =>
                                  setPolicyRuleColumnName(event.target.value)
                                }
                                placeholder="salary"
                                value={policyRuleColumnName}
                              />
                            </label>
                          ) : null}
                        </div>
                        <datalist id="policy-rule-table-suggestions">
                          {policyTableSuggestions(policyEditorSchema).map((tableName) => (
                            <option key={tableName} value={tableName} />
                          ))}
                        </datalist>
                        <datalist id="policy-rule-column-suggestions">
                          {policyColumnSuggestions(
                            policyEditorSchema,
                            policyRuleTableName,
                          ).map((columnName) => (
                            <option key={columnName} value={columnName} />
                          ))}
                        </datalist>
                        <button
                          className="primary-button compact"
                          disabled={isUpdatingPolicyRules || policyRuleDraftError !== null}
                          onClick={() => void handleCreatePolicyRule()}
                          type="button"
                        >
                          <Plus size={17} />
                          Add rule
                        </button>

                        {policyRules.rules.length === 0 ? (
                          <p className="empty-state">
                            No rules yet. Members can query everything this connection
                            exposes.
                          </p>
                        ) : (
                          <div className="connection-list-compact">
                            {policyRules.rules.map((rule) => (
                              <article key={rule.id}>
                                <div className="connection-list-row">
                                  <div>
                                    <strong>
                                      {formatPolicyRuleTarget(rule)}
                                      <span
                                        className="connection-policy-rule-badge"
                                        title={rule.rule_type}
                                      >
                                        {policyRuleTypeLabel(rule.rule_type)}
                                      </span>
                                    </strong>
                                    <span>
                                      {rule.rule_type === "deny_table"
                                        ? "Members cannot read this table"
                                        : "Members cannot read this column"}
                                    </span>
                                  </div>
                                  <div className="connection-row-actions">
                                    <button
                                      aria-label={`Delete rule for ${formatPolicyRuleTarget(rule)}`}
                                      className="connection-icon-button danger"
                                      disabled={isUpdatingPolicyRules}
                                      onClick={() => void handleDeletePolicyRule(rule.id)}
                                      type="button"
                                    >
                                      <Trash2 size={15} />
                                    </button>
                                  </div>
                                </div>
                              </article>
                            ))}
                          </div>
                        )}
                      </>
                    ) : null}

                    <div className="connection-form-actions">
                      <button
                        className="ghost-button compact"
                        onClick={closeConnectionPolicyEditor}
                        type="button"
                      >
                        Close
                      </button>
                    </div>
                  </div>
                ) : null}
              </div>
            )}
          </section>
        ) : null}

        {activeSection === "metadata" ? (
          <section className="metadata-section" id="metadata" aria-label="Database metadata">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Metadata</p>
              <h3>Inspect connected database structure</h3>
            </div>
            {databaseSchema ? <span>{databaseSchema.tables.length} tables</span> : null}
          </div>

          {!canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to inspect database metadata." />
          ) : (
            <>
              <div className="metadata-toolbar">
                <label>
                  Database connection
                  <select
                    disabled={databaseConnections.length === 0}
                    onChange={(event) => {
                      setMetadataConnectionId(event.target.value);
                      setDatabaseSchema(null);
                      setDatabaseRoutines(null);
                      setMetadataError(null);
                      setMetadataView("tables");
                    }}
                    value={metadataConnectionId}
                  >
                    {databaseConnections.length === 0 ? (
                      <option value="">No database connections</option>
                    ) : null}
                    {databaseConnections.map((connection) => (
                      <option key={connection.id} value={connection.id}>
                        {connection.name}
                      </option>
                    ))}
                  </select>
                </label>
            <button
              className="primary-button compact metadata-discover-button"
              disabled={
                !metadataConnectionId || !canDiscoverSelectedMetadata || isDiscoveringMetadata
              }
              onClick={() => void handleDiscoverMetadata()}
              type="button"
                >
                  <Database size={17} />
                  {isDiscoveringMetadata ? "Discovering" : "Discover metadata"}
                </button>
                <div
                  className="metadata-view-toggle"
                  role="group"
                  aria-label="Metadata view"
                >
                  <button
                    type="button"
                    className={metadataView === "tables" ? "active" : ""}
                    aria-pressed={metadataView === "tables"}
                    onClick={() => setMetadataView("tables")}
                  >
                    <Table size={15} />
                    Tables
                  </button>
                  <button
                    type="button"
                    className={metadataView === "diagram" ? "active" : ""}
                    aria-pressed={metadataView === "diagram"}
                    onClick={() => setMetadataView("diagram")}
                  >
                    <Network size={15} />
                    Diagram
                  </button>
                </div>
              </div>

              {selectedMetadataConnection && !canDiscoverSelectedMetadata ? (
                <p className="form-error">
                  Metadata discovery is not supported for this database provider.
                </p>
              ) : null}
              {metadataError ? <p className="form-error">{metadataError}</p> : null}

              {metadataView === "diagram" ? (
                databaseSchema && databaseSchema.tables.length > 0 ? (
                  <div className="er-canvas">
                    <Suspense
                      fallback={<p className="empty-state">Loading diagram…</p>}
                    >
                      <LazyErDiagram
                        key={databaseSchema.schema_hash ?? "er"}
                        schema={databaseSchema}
                      />
                    </Suspense>
                  </div>
                ) : (
                  <article className="metadata-card">
                    <p className="empty-state">
                      Discover metadata to view the entity-relationship diagram.
                    </p>
                  </article>
                )
              ) : (
                <div className="metadata-grid">
                  <SchemaPanel schema={databaseSchema} />
                  <RoutinesPanel routines={databaseRoutines} />
                </div>
              )}
            </>
          )}
          </section>
        ) : null}

        {activeSection === "audit" ? (
          <section className="audit-section" id="audit" aria-label="Workspace audit logs">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Audit logs</p>
              <h3>Review workspace activity</h3>
            </div>
            <span>{isLoadingAuditLogs ? "Loading" : `${auditLogs.length} events`}</span>
          </div>

          {!canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to review audit logs." />
          ) : (
            <>
              {auditLogError ? <p className="form-error">{auditLogError}</p> : null}

              <AuditLogList isLoading={isLoadingAuditLogs} logs={auditLogs} />
            </>
          )}
          </section>
        ) : null}

        {activeSection === "metrics" ? (
          !canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to review workspace metrics." />
          ) : (
            <>
              <MetricsDashboard
                error={metricsError}
                isLoading={isLoadingMetrics}
                isResetting={isResettingMetrics}
                onReset={handleResetMetrics}
                summary={metricsSummary}
              />
              <OperationalStatusPanel
                error={operationalStatusError}
                isLoading={isLoadingOperationalStatus}
                status={operationalStatus}
              />
            </>
          )
        ) : null}

        {activeSection === "reports" ? (
          <SavedReportsPanel
            busyScheduleIds={busyScheduleIds}
            databaseConnections={databaseConnections}
            deletingReportIds={deletingReportIds}
            error={reportError}
            isLoading={isLoadingReports}
            onCreateSchedule={(report, values) => void handleCreateSchedule(report, values)}
            onDelete={(report) => void handleDeleteReport(report)}
            onDeleteSchedule={(schedule) => void handleDeleteSchedule(schedule)}
            onRun={(report) => void handleRunReport(report)}
            onToggleSchedule={(schedule) => void handleToggleSchedule(schedule)}
            reportRun={reportRun}
            reports={savedReports}
            runningReportId={runningReportId}
            savingScheduleReportId={savingScheduleReportId}
            schedules={reportSchedules}
          />
        ) : null}

        {activeSection === "dashboards" && selectedWorkspace ? (
          <SavedReportDashboardsPanel
            accessToken={authState.accessToken}
            workspaceId={selectedWorkspace.id}
          />
        ) : null}

        {activeSection === "docs" ? <DocsSection onNavigate={setActiveSection} /> : null}

        {activeSection === "chat" ? (
          <>
            {chatSessionError ? <p className="form-error">{chatSessionError}</p> : null}
            <ChatSessionShell
              canCreateSession={selectedWorkspace !== null}
              chatMessageDraft={chatMessageDraft}
              chatMessages={chatMessages}
              chatSessionTitle={chatSessionTitle}
              chatSessions={chatSessions}
              chatSetupRequirements={chatSetupRequirements}
              databaseConnections={databaseConnections}
              deletingChatSessionIds={deletingChatSessionIds}
              feedbackingChatMessageIds={feedbackingChatMessageIds}
              isChatReady={isChatReady}
              isClearingChatMessages={isClearingChatMessages}
              isCreatingChatMessage={isCreatingChatMessage}
              chatThinkingPhase={chatThinkingPhase}
              isCreatingChatSession={isCreatingChatSession}
              isLoadingChatMessages={isLoadingChatMessages}
              isLoadingChatSessions={isLoadingChatSessions}
              llmConnections={llmConnections}
              messageError={chatMessageError}
              onChatMessageDraftChange={setChatMessageDraft}
              onChatMessageFeedback={(message, rating) =>
                void handleChatMessageFeedback(message, rating)
              }
              onRerunSql={handleRerunChatMessageSql}
              onSaveReport={(message) => void handleSaveReport(message)}
              onClearChatMessages={() => void handleClearChatMessages()}
              onCreateChatMessage={handleCreateChatMessage}
              onChatSessionTitleChange={setChatSessionTitle}
              onCreateChatSession={handleCreateChatSession}
              onDeleteChatSession={(session) => void handleDeleteChatSession(session)}
              onSelectChatDatabaseConnection={(connectionId) =>
                updateCurrentChatConnectionSelection({ databaseConnectionId: connectionId })
              }
              onSelectChatLlmConnection={(connectionId) =>
                updateCurrentChatConnectionSelection({ llmConnectionId: connectionId })
              }
              onSelectChatSession={setSelectedChatSession}
              selectedChatDatabaseConnectionId={selectedChatDatabaseConnection?.id ?? ""}
              selectedChatLlmConnectionId={selectedChatLlmConnection?.id ?? ""}
              selectedChatSession={selectedChatSession}
            />
          </>
        ) : null}

        {activeSection === "memory" ? (
          !canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to review query memories." />
          ) : (
            <MemoryReviewPanel
              candidates={queryMemoryCandidates}
              databaseConnections={databaseConnections}
              error={queryMemoryError}
              isLoading={isLoadingQueryMemory}
              onDatabaseConnectionChange={setQueryMemoryDatabaseConnectionId}
              onReviewFilterChange={setQueryMemoryReviewFilter}
              onReviewCandidate={(candidate, status) =>
                void handleReviewQueryMemoryCandidate(candidate, status)
              }
              onStatusChange={setQueryMemoryStatus}
              reviewingCandidateIds={reviewingQueryMemoryCandidateIds}
              selectedDatabaseConnectionId={queryMemoryDatabaseConnectionId}
              selectedReviewFilter={queryMemoryReviewFilter}
              selectedStatus={queryMemoryStatus}
            />
          )
        ) : null}

        {activeSection === "workspace" ? (
          !canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to manage workspace invitations." />
          ) : (
            <WorkspaceAccessPanel
              error={workspaceInvitationError}
              invitations={workspaceInvitations}
              inviteEmail={workspaceInvitationEmail}
              inviteRole={workspaceInvitationRole}
              isCreating={isCreatingWorkspaceInvitation}
              isLoading={isLoadingWorkspaceInvitations}
              isLoadingMembers={isLoadingWorkspaceMembers}
              latestInvitationToken={latestWorkspaceInvitationToken}
              members={workspaceMembers}
              onCopyInvitationLink={() => void handleCopyLatestWorkspaceInvitation()}
              onCreateInvitation={(event) => void handleCreateWorkspaceInvitation(event)}
              onInviteEmailChange={setWorkspaceInvitationEmail}
              onInviteRoleChange={setWorkspaceInvitationRole}
              onMemberRoleChange={(member, role) =>
                void handleWorkspaceMemberRoleChange(member, role)
              }
              onRemoveMember={(member) => void handleRemoveWorkspaceMember(member)}
              onRevokeInvitation={(invitation) => void handleRevokeWorkspaceInvitation(invitation)}
              removingMemberIds={removingWorkspaceMemberIds}
              revokingInvitationIds={revokingWorkspaceInvitationIds}
              updatingMemberIds={updatingWorkspaceMemberIds}
              workspace={selectedWorkspace}
            />
          )
        ) : null}
      </section>
    </main>
  );
}

function AccessNotice({ message }: { message: string }) {
  return (
    <article className="access-notice">
      <ShieldCheck size={18} />
      <p>{message}</p>
    </article>
  );
}

export default App;
