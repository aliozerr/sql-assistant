import {
  BarChart3,
  BookOpen,
  Brain,
  Cable,
  Database,
  FileText,
  Layers,
  LayoutDashboard,
  LayoutGrid,
  LogOut,
  MessageSquare,
  Moon,
  ScrollText,
  ShieldCheck,
  Sun,
  Users,
} from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState, type ComponentType } from "react";

import { AuthScreen } from "./AuthScreen";
import {
  dashboardSections,
  getInitialAppSection,
  platformNavSection,
  type AppSectionId,
  type DashboardSectionId,
} from "./dashboardConfig";
import { AuditLogList } from "./AuditLogList";
import { ChatSessionShell } from "./ChatSessionShell";
import { FormError } from "./FormError";
import { DocsSection } from "./DocsSection";
import { MemoryReviewPanel } from "./MemoryReviewPanel";
import { OperationalStatusPanel } from "./OperationalStatusPanel";
import { SavedReportDashboardsPanel } from "./SavedReportDashboardsPanel";
import { SavedReportsPanel } from "./SavedReportsPanel";
import { WorkspaceAccessPanel } from "./WorkspaceAccessPanel";
import { canManageWorkspace, getWorkspaceInitials } from "./lib/workspace";
import { canAccessPlatformConsole } from "./lib/platformAdmin";
import { normalizeEmail } from "./lib/invitationLinks";
import { useConfirm, usePrompt } from "./ConfirmDialog";
import type {
  AuthSession,
  DatabaseRoutinesMetadata,
  DatabaseSchemaMetadata,
  Workspace,
} from "./types";
import { AccessNotice } from "./app/AccessNotice";
import { ConnectionsSection } from "./app/ConnectionsSection";
import { InvitationAccountMismatch, InvitationErrorScreen } from "./app/InvitationScreens";
import { MetadataSection } from "./app/MetadataSection";
import { OverviewSection } from "./app/OverviewSection";
import type { ThemeMode } from "./app/deps";
import { useAuditLogs } from "./app/useAuditLogs";
import { useAuthSession } from "./app/useAuthSession";
import { useChatWiring } from "./app/useChatWiring";
import { useConnectionsAdmin } from "./app/useConnectionsAdmin";
import { useDashboardSession } from "./app/useDashboardSession";
import { useMetadata } from "./app/useMetadata";
import { useMetrics } from "./app/useMetrics";
import { useQueryMemory } from "./app/useQueryMemory";
import { useReports } from "./app/useReports";
import { useWorkspaceAccess } from "./app/useWorkspaceAccess";
import { useWorkspaces } from "./app/useWorkspaces";

// Lazy-loaded so the platform console (Recharts + its panels) stays out of the
// main bundle; only platform admins/auditors ever fetch this chunk.
const PlatformSection = lazy(() =>
  import("./app/PlatformSection").then((module) => ({ default: module.PlatformSection })),
);

// Lazy-loaded for the same reason: MetricsDashboard is the only main-bundle
// importer of Recharts, so deferring it moves the chart library out of the
// initial bundle and into its own chunk that only workspace admins fetch when
// they open the metrics section.
const MetricsDashboard = lazy(() =>
  import("./MetricsDashboard").then((module) => ({ default: module.MetricsDashboard })),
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

function App() {
  const {
    authState,
    sessionExpired,
    invitation,
    invitationToken,
    invitationError,
    acceptedWorkspaceId,
    themeMode,
    toggleThemeMode,
    handleAuthenticated,
    handleLogout,
    handleDismissInvitationError,
    handleAuthSessionRefreshed,
  } = useAuthSession();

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
  const selectedWorkspaceIdRef = useRef<string | null>(null);
  const confirm = useConfirm();
  const promptDialog = usePrompt();
  const hasPlatformAccess = canAccessPlatformConsole(authState.user.platform_role);

  const { withAuthenticatedSession } = useDashboardSession({
    authState,
    onAuthSessionRefreshed,
    onLogout,
  });

  const workspacesModel = useWorkspaces({
    withAuthenticatedSession,
    acceptedWorkspaceId,
    accessToken: authState.accessToken,
    confirm,
    onWorkspaceDeleted: handleWorkspaceDeleted,
  });
  const { selectedWorkspace } = workspacesModel;
  const selectedWorkspaceId = selectedWorkspace?.id ?? null;
  const canManageSelectedWorkspace = canManageWorkspace(selectedWorkspace);

  // Database-inspection state is shared between the connections admin domain
  // (which seeds/clears it as connections change and feeds the policy editor's
  // name suggestions) and the metadata domain (which loads and renders it), so
  // it lives here at the composition root.
  const [metadataConnectionId, setMetadataConnectionId] = useState("");
  const [databaseSchema, setDatabaseSchema] = useState<DatabaseSchemaMetadata | null>(null);
  const [databaseRoutines, setDatabaseRoutines] = useState<DatabaseRoutinesMetadata | null>(null);
  const [activeSection, setActiveSection] = useState<AppSectionId>(() => {
    const initialSection = getInitialAppSection();
    // A viewer without platform access must never land on the platform console,
    // even via a #platform deep link.
    if (initialSection === platformNavSection.id && !hasPlatformAccess) {
      return "overview";
    }
    return initialSection;
  });

  function isCurrentWorkspace(workspaceId: string): boolean {
    return selectedWorkspaceIdRef.current === workspaceId;
  }

  // Reset every workspace-scoped domain when the selected workspace changes.
  // Declared before the domain hooks so it runs before their loader effects in
  // the same commit — a loader's fresh "loading" flag must survive the reset.
  useEffect(() => {
    if (selectedWorkspaceIdRef.current === selectedWorkspaceId) {
      return;
    }

    selectedWorkspaceIdRef.current = selectedWorkspaceId;
    clearWorkspaceScopedState();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedWorkspaceId]);

  const auditLogsModel = useAuditLogs({
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken: authState.accessToken,
    isCurrentWorkspace,
  });
  const { auditLogs, auditLogError, isLoadingAuditLogs, refreshAuditLogs } = auditLogsModel;

  const connectionsAdmin = useConnectionsAdmin({
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken: authState.accessToken,
    refreshAuditLogs,
    confirm,
    metadataConnectionId,
    databaseSchema,
    setMetadataConnectionId,
    setDatabaseSchema,
    setDatabaseRoutines,
    resetQueryMemorySelection,
  });
  const { llmConnections, databaseConnections } = connectionsAdmin;

  const metadata = useMetadata({
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken: authState.accessToken,
    activeSection,
    refreshAuditLogs,
    databaseConnections,
    capabilities: connectionsAdmin.capabilities,
    metadataConnectionId,
    databaseSchema,
    databaseRoutines,
    setMetadataConnectionId,
    setDatabaseSchema,
    setDatabaseRoutines,
  });

  const chat = useChatWiring({
    withAuthenticatedSession,
    selectedWorkspace,
    accessToken: authState.accessToken,
    activeSection,
    refreshAuditLogs,
    refreshQueryMemoryCandidates,
    isCurrentWorkspace,
    confirm,
    llmConnections,
    databaseConnections,
  });

  const queryMemory = useQueryMemory({
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken: authState.accessToken,
    activeSection,
    refreshAuditLogs,
    isCurrentWorkspace,
    databaseConnections,
  });

  const reports = useReports({
    withAuthenticatedSession,
    selectedWorkspace,
    activeSection,
    setActiveSection,
    confirm,
    promptDialog,
    chatMessages: chat.chatMessages,
    selectedChatDatabaseConnection: chat.selectedChatDatabaseConnection,
    setChatMessageError: chat.setChatMessageError,
  });

  const workspaceAccess = useWorkspaceAccess({
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken: authState.accessToken,
    activeSection,
    refreshAuditLogs,
    isCurrentWorkspace,
    confirm,
  });

  const metrics = useMetrics({
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken: authState.accessToken,
    activeSection,
    isCurrentWorkspace,
  });

  // Hoisted bridges: these run only after render (inside effects or async
  // handlers), when every hook above has been initialized, so a hook declared
  // earlier can safely reach one declared later through them.
  function handleWorkspaceDeleted(): void {
    auditLogsModel.clearAuditLogs();
  }

  function resetQueryMemorySelection(): void {
    queryMemory.resetSelectionForNoWorkspace();
  }

  function refreshQueryMemoryCandidates(workspace?: Workspace | null): Promise<void> {
    return queryMemory.refreshQueryMemoryCandidates(workspace);
  }

  function clearWorkspaceScopedState(): void {
    connectionsAdmin.resetForWorkspaceChange();
    metadata.resetForWorkspaceChange();
    auditLogsModel.resetForWorkspaceChange();
    metrics.resetForWorkspaceChange();
    queryMemory.resetForWorkspaceChange();
    workspaceAccess.resetForWorkspaceChange();
    chat.resetForWorkspaceChange();
    reports.resetForWorkspaceChange();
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
          {hasPlatformAccess ? (
            <a
              className={`platform-nav-entry ${
                activeSection === platformNavSection.id ? "active" : ""
              }`}
              href={`#${platformNavSection.id}`}
              onClick={() => setActiveSection(platformNavSection.id)}
            >
              <ShieldCheck size={17} />
              <span>{platformNavSection.label}</span>
              <small>PA</small>
            </a>
          ) : null}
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
          <OverviewSection
            workspacesModel={workspacesModel}
            llmConnections={llmConnections}
            databaseConnections={databaseConnections}
            chatSessions={chat.chatSessions}
          />
        ) : null}

        {activeSection === "connections" ? (
          <ConnectionsSection
            model={connectionsAdmin}
            selectedWorkspace={selectedWorkspace}
            canManageSelectedWorkspace={canManageSelectedWorkspace}
          />
        ) : null}

        {activeSection === "metadata" ? (
          <MetadataSection
            model={metadata}
            databaseConnections={databaseConnections}
            canManageSelectedWorkspace={canManageSelectedWorkspace}
          />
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
              {auditLogError ? <FormError>{auditLogError}</FormError> : null}

              <AuditLogList isLoading={isLoadingAuditLogs} logs={auditLogs} />
            </>
          )}
          </section>
        ) : null}

        {activeSection === "metrics" ? (
          !canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to review workspace metrics." />
          ) : (
            <Suspense fallback={<p className="empty-state">Loading metrics dashboard…</p>}>
              <MetricsDashboard
                error={metrics.metricsError}
                isLoading={metrics.isLoadingMetrics}
                isResetting={metrics.isResettingMetrics}
                onReset={metrics.handleResetMetrics}
                summary={metrics.metricsSummary}
              />
              <OperationalStatusPanel
                error={metrics.operationalStatusError}
                isLoading={metrics.isLoadingOperationalStatus}
                status={metrics.operationalStatus}
              />
            </Suspense>
          )
        ) : null}

        {activeSection === "reports" ? (
          <SavedReportsPanel
            busyScheduleIds={reports.busyScheduleIds}
            databaseConnections={databaseConnections}
            deletingReportIds={reports.deletingReportIds}
            error={reports.reportError}
            isLoading={reports.isLoadingReports}
            onCreateSchedule={(report, values) =>
              void reports.handleCreateSchedule(report, values)
            }
            onDelete={(report) => void reports.handleDeleteReport(report)}
            onDeleteSchedule={(schedule) => void reports.handleDeleteSchedule(schedule)}
            onRun={(report) => void reports.handleRunReport(report)}
            onToggleSchedule={(schedule) => void reports.handleToggleSchedule(schedule)}
            reportRun={reports.reportRun}
            reports={reports.savedReports}
            runningReportId={reports.runningReportId}
            savingScheduleReportId={reports.savingScheduleReportId}
            schedules={reports.reportSchedules}
          />
        ) : null}

        {activeSection === "dashboards" && selectedWorkspace ? (
          <SavedReportDashboardsPanel
            isCurrentWorkspace={isCurrentWorkspace}
            responseLanguage={selectedWorkspace.response_language}
            withAuthenticatedSession={withAuthenticatedSession}
            workspaceId={selectedWorkspace.id}
          />
        ) : null}

        {activeSection === "docs" ? <DocsSection onNavigate={setActiveSection} /> : null}

        {activeSection === "chat" ? (
          <>
            {chat.chatSessionError ? <FormError>{chat.chatSessionError}</FormError> : null}
            <ChatSessionShell
              canCreateSession={selectedWorkspace !== null}
              chatMessageDraft={chat.chatMessageDraft}
              chatMessages={chat.chatMessages}
              chatSessionTitle={chat.chatSessionTitle}
              chatSessions={chat.chatSessions}
              chatSetupRequirements={chat.chatSetupRequirements}
              databaseConnections={databaseConnections}
              deletingChatSessionIds={chat.deletingChatSessionIds}
              feedbackingChatMessageIds={chat.feedbackingChatMessageIds}
              isChatReady={chat.isChatReady}
              isClearingChatMessages={chat.isClearingChatMessages}
              isCreatingChatMessage={chat.isCreatingChatMessage}
              chatThinkingPhase={chat.chatThinkingPhase}
              isCreatingChatSession={chat.isCreatingChatSession}
              isLoadingChatMessages={chat.isLoadingChatMessages}
              isLoadingChatSessions={chat.isLoadingChatSessions}
              llmConnections={llmConnections}
              messageError={chat.chatMessageError}
              onChatMessageDraftChange={chat.setChatMessageDraft}
              onChatMessageFeedback={(message, rating) =>
                void chat.handleChatMessageFeedback(message, rating)
              }
              onProductSignal={chat.handleRecordProductSignal}
              onRerunSql={chat.handleRerunChatMessageSql}
              onSaveReport={(message) => void reports.handleSaveReport(message)}
              onClearChatMessages={() => void chat.handleClearChatMessages()}
              onCreateChatMessage={chat.handleCreateChatMessage}
              onChatSessionTitleChange={chat.setChatSessionTitle}
              onCreateChatSession={chat.handleCreateChatSession}
              onDeleteChatSession={(session) => void chat.handleDeleteChatSession(session)}
              onSelectChatDatabaseConnection={(connectionId) =>
                chat.updateCurrentChatConnectionSelection({ databaseConnectionId: connectionId })
              }
              onSelectChatLlmConnection={(connectionId) =>
                chat.updateCurrentChatConnectionSelection({ llmConnectionId: connectionId })
              }
              onSelectChatSession={chat.setSelectedChatSession}
              selectedChatDatabaseConnectionId={chat.selectedChatDatabaseConnection?.id ?? ""}
              selectedChatLlmConnectionId={chat.selectedChatLlmConnection?.id ?? ""}
              selectedChatSession={chat.selectedChatSession}
              workspaceResponseLanguage={selectedWorkspace?.response_language}
            />
          </>
        ) : null}

        {activeSection === "memory" ? (
          !canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to review query memories." />
          ) : (
            <MemoryReviewPanel
              candidates={queryMemory.queryMemoryCandidates}
              databaseConnections={databaseConnections}
              error={queryMemory.queryMemoryError}
              isLoading={queryMemory.isLoadingQueryMemory}
              onDatabaseConnectionChange={queryMemory.setQueryMemoryDatabaseConnectionId}
              onReviewFilterChange={queryMemory.setQueryMemoryReviewFilter}
              onReviewCandidate={(candidate, status) =>
                void queryMemory.handleReviewQueryMemoryCandidate(candidate, status)
              }
              onStatusChange={queryMemory.setQueryMemoryStatus}
              reviewingCandidateIds={queryMemory.reviewingQueryMemoryCandidateIds}
              selectedDatabaseConnectionId={queryMemory.queryMemoryDatabaseConnectionId}
              selectedReviewFilter={queryMemory.queryMemoryReviewFilter}
              selectedStatus={queryMemory.queryMemoryStatus}
            />
          )
        ) : null}

        {activeSection === "workspace" ? (
          !canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to manage workspace invitations." />
          ) : (
            <WorkspaceAccessPanel
              error={workspaceAccess.workspaceInvitationError}
              invitations={workspaceAccess.workspaceInvitations}
              inviteEmail={workspaceAccess.workspaceInvitationEmail}
              inviteRole={workspaceAccess.workspaceInvitationRole}
              isCreating={workspaceAccess.isCreatingWorkspaceInvitation}
              isLoading={workspaceAccess.isLoadingWorkspaceInvitations}
              isLoadingMembers={workspaceAccess.isLoadingWorkspaceMembers}
              latestInvitationToken={workspaceAccess.latestWorkspaceInvitationToken}
              members={workspaceAccess.workspaceMembers}
              onCopyInvitationLink={() =>
                void workspaceAccess.handleCopyLatestWorkspaceInvitation()
              }
              onCreateInvitation={(event) =>
                void workspaceAccess.handleCreateWorkspaceInvitation(event)
              }
              onInviteEmailChange={workspaceAccess.setWorkspaceInvitationEmail}
              onInviteRoleChange={workspaceAccess.setWorkspaceInvitationRole}
              onMemberRoleChange={(member, role) =>
                void workspaceAccess.handleWorkspaceMemberRoleChange(member, role)
              }
              onRemoveMember={(member) => void workspaceAccess.handleRemoveWorkspaceMember(member)}
              onRevokeInvitation={(invitation) =>
                void workspaceAccess.handleRevokeWorkspaceInvitation(invitation)
              }
              removingMemberIds={workspaceAccess.removingWorkspaceMemberIds}
              revokingInvitationIds={workspaceAccess.revokingWorkspaceInvitationIds}
              updatingMemberIds={workspaceAccess.updatingWorkspaceMemberIds}
              workspace={selectedWorkspace}
            />
          )
        ) : null}

        {activeSection === platformNavSection.id && hasPlatformAccess ? (
          <Suspense fallback={<p className="empty-state">Loading platform console…</p>}>
            <PlatformSection
              accessToken={authState.accessToken}
              activeSection={activeSection}
              confirm={confirm}
              currentUserId={authState.user.id}
              hasPlatformAccess={hasPlatformAccess}
              platformRole={authState.user.platform_role}
              withAuthenticatedSession={withAuthenticatedSession}
            />
          </Suspense>
        ) : null}
      </section>
    </main>
  );
}

export default App;
