import {
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Database,
  KeyRound,
  LockKeyhole,
  LogOut,
  MailCheck,
  MessageSquareText,
  Plus,
  RefreshCw,
  Server,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { FormEvent, useEffect, useRef, useState } from "react";

import {
  ApiError,
  createChatSession,
  createDatabaseConnection,
  createLlmProviderConnection,
  createWorkspace,
  deleteChatSession,
  deleteDatabaseConnection,
  deleteLlmProviderConnection,
  deleteWorkspace,
  discoverDatabaseRoutines,
  discoverDatabaseSchema,
  getProviderCapabilities,
  listChatSessions,
  listDatabaseConnections,
  listLlmProviderConnections,
  listWorkspaceAuditLogs,
  listWorkspaces,
  login,
  register,
  resendEmailVerification,
  refreshAuth,
  testDatabaseConnection,
  testLlmProviderConnection,
  verifyEmail,
} from "./lib/api";
import { clearRememberedAuth, loadRememberedAuth, saveRememberedAuth } from "./lib/authStorage";
import { getPasswordRequirements, isPasswordPolicySatisfied } from "./lib/passwordPolicy";
import { canManageWorkspace, getInitialWorkspace, getWorkspaceInitials } from "./lib/workspace";
import type {
  AuthMode,
  AuthSession,
  AuditLog,
  ChatSession,
  ConnectionTestResponse,
  DatabaseConnection,
  DatabaseProviderType,
  DatabaseRoutinesMetadata,
  DatabaseSchemaMetadata,
  LlmProviderConnection,
  LlmProviderType,
  ProviderCapabilities,
  Workspace,
} from "./types";

const authModeLabels: Record<AuthMode, string> = {
  login: "Sign in",
  register: "Create account",
};

const dashboardSections = [
  { id: "overview", label: "Overview" },
  { id: "connections", label: "Connections" },
  { id: "metadata", label: "Metadata" },
  { id: "audit", label: "Audit logs" },
  { id: "chat", label: "Chat" },
] as const;

type DashboardSectionId = (typeof dashboardSections)[number]["id"];

type PendingEmailVerification = {
  email: string;
  localCode: string | null;
};

/** Return the dashboard section from the current URL hash when it is known. */
function getInitialDashboardSection(): DashboardSectionId {
  const hash = globalThis.location?.hash.replace("#", "");
  const matchedSection = dashboardSections.find((section) => section.id === hash);
  return matchedSection?.id ?? "overview";
}

function App() {
  const [authState, setAuthState] = useState<AuthSession | null>(() => loadRememberedAuth());
  const [shouldPersistAuth, setShouldPersistAuth] = useState(() => authState !== null);

  function handleAuthenticated(authSession: AuthSession, shouldRemember: boolean): void {
    setAuthState(authSession);
    setShouldPersistAuth(shouldRemember);
    if (shouldRemember) {
      saveRememberedAuth(authSession);
      return;
    }
    clearRememberedAuth();
  }

  function handleLogout(): void {
    clearRememberedAuth();
    setShouldPersistAuth(false);
    setAuthState(null);
  }

  function handleAuthSessionRefreshed(authSession: AuthSession): void {
    setAuthState(authSession);
    if (shouldPersistAuth) {
      saveRememberedAuth(authSession);
    }
  }

  if (authState) {
    return (
      <Dashboard
        authState={authState}
        onAuthSessionRefreshed={handleAuthSessionRefreshed}
        onLogout={handleLogout}
      />
    );
  }

  return <AuthScreen onAuthenticated={handleAuthenticated} />;
}

function AuthScreen({
  onAuthenticated,
}: {
  onAuthenticated: (authSession: AuthSession, shouldRemember: boolean) => void;
}) {
  const [mode, setMode] = useState<AuthMode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [pendingVerification, setPendingVerification] =
    useState<PendingEmailVerification | null>(null);
  const [verificationCode, setVerificationCode] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isResendingCode, setIsResendingCode] = useState(false);
  const passwordRequirements = getPasswordRequirements(password);
  const canSubmit =
    mode === "login" || (password.length > 0 && isPasswordPolicySatisfied(password));

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setIsSubmitting(true);

    try {
      const response =
        mode === "login"
          ? await login(email, password)
          : await register(email, password, fullName.trim() || null);

      if (response.email_verification_required) {
        setPendingVerification({
          email,
          localCode: response.email_verification_code,
        });
        setVerificationCode("");
        return;
      }

      onAuthenticated(
        {
          accessToken: response.access_token,
          refreshToken: response.refresh_token,
          user: response.user,
        },
        mode === "login" && rememberMe,
      );
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Authentication failed. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleVerifyEmail(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingVerification === null) {
      return;
    }

    setErrorMessage(null);
    setIsSubmitting(true);

    try {
      const response = await verifyEmail(pendingVerification.email, verificationCode);
      onAuthenticated(
        {
          accessToken: response.access_token,
          refreshToken: response.refresh_token,
          user: response.user,
        },
        false,
      );
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Could not verify email. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleResendVerificationCode() {
    if (pendingVerification === null) {
      return;
    }

    setErrorMessage(null);
    setIsResendingCode(true);

    try {
      const response = await resendEmailVerification(pendingVerification.email);
      setPendingVerification({
        email: pendingVerification.email,
        localCode: response.email_verification_code,
      });
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Could not resend verification code.",
      );
    } finally {
      setIsResendingCode(false);
    }
  }

  function returnToAuthForm(): void {
    setPendingVerification(null);
    setVerificationCode("");
    setErrorMessage(null);
  }

  return (
    <main className="auth-page">
      <section className="auth-visual" aria-label="Product overview">
        <div className="auth-visual-top">
          <div className="brand-mark">
            <Database size={24} strokeWidth={2.2} />
          </div>
          <div className="release-pill">
            <Sparkles size={15} />
            Secure workspace console
          </div>
        </div>

        <div className="auth-copy">
          <p className="eyebrow">Provider-agnostic data assistant</p>
          <h1>SQL Assistant</h1>
          <p>
            Connect workspaces, LLM providers, and databases from one secure control surface.
          </p>
        </div>

        <div className="connection-panel" aria-label="Workspace setup summary">
          <div className="connection-panel-header">
            <div>
              <p className="eyebrow">Workspace setup</p>
              <h3>Start with a private environment</h3>
            </div>
            <span>Local</span>
          </div>
          <div className="connection-list">
            <SignalRow icon={<ShieldCheck size={18} />} label="Workspace isolation" value="On" />
            <SignalRow icon={<KeyRound size={18} />} label="Encrypted credentials" value="On" />
            <SignalRow icon={<MessageSquareText size={18} />} label="Session history" value="On" />
          </div>
        </div>
      </section>

      <section className="auth-card" aria-label={authModeLabels[mode]}>
        {pendingVerification ? (
          <EmailVerificationForm
            email={pendingVerification.email}
            errorMessage={errorMessage}
            isResendingCode={isResendingCode}
            isSubmitting={isSubmitting}
            localCode={pendingVerification.localCode}
            onBack={returnToAuthForm}
            onResend={handleResendVerificationCode}
            onSubmit={handleVerifyEmail}
            onVerificationCodeChange={setVerificationCode}
            verificationCode={verificationCode}
          />
        ) : (
          <>
            <div className="auth-card-header">
              <div>
                <p className="eyebrow">Account access</p>
                <h2>{authModeLabels[mode]}</h2>
              </div>
              <LockKeyhole size={22} />
            </div>

            <div className="segmented-control" aria-label="Authentication mode">
              {(["login", "register"] as const).map((authMode) => (
                <button
                  className={mode === authMode ? "active" : ""}
                  key={authMode}
                  onClick={() => {
                    setMode(authMode);
                    setErrorMessage(null);
                  }}
                  type="button"
                >
                  {authModeLabels[authMode]}
                </button>
              ))}
            </div>

            <form className="auth-form" onSubmit={handleSubmit}>
              {mode === "register" ? (
                <label>
                  Full name
                  <input
                    autoComplete="name"
                    onChange={(event) => setFullName(event.target.value)}
                    placeholder="Ada Lovelace"
                    type="text"
                    value={fullName}
                  />
                </label>
              ) : null}

              <label>
                Email
                <input
                  autoComplete="email"
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@company.com"
                  required
                  type="email"
                  value={email}
                />
              </label>

              <label>
                Password
                <input
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  minLength={8}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  required
                  type="password"
                  value={password}
                />
              </label>

              {mode === "register" ? (
                <div className="password-checklist" aria-label="Password requirements">
                  {passwordRequirements.map((requirement) => (
                    <div className={requirement.isMet ? "met" : ""} key={requirement.key}>
                      <CheckCircle2 size={15} />
                      {requirement.label}
                    </div>
                  ))}
                </div>
              ) : null}

              {mode === "login" ? (
                <label className="remember-row">
                  <input
                    checked={rememberMe}
                    onChange={(event) => setRememberMe(event.target.checked)}
                    type="checkbox"
                  />
                  Keep me signed in
                </label>
              ) : null}

              {errorMessage ? <p className="form-error">{errorMessage}</p> : null}

              <button className="primary-button" disabled={isSubmitting || !canSubmit} type="submit">
                {isSubmitting ? "Working..." : authModeLabels[mode]}
                <ArrowRight size={18} />
              </button>
            </form>

            <div className="auth-assurance" aria-label="Security notes">
              <BadgeCheck size={17} />
              <span>Credentials stay encrypted and scoped to your workspace.</span>
            </div>
          </>
        )}
      </section>
    </main>
  );
}

function EmailVerificationForm({
  email,
  errorMessage,
  isResendingCode,
  isSubmitting,
  localCode,
  onBack,
  onResend,
  onSubmit,
  onVerificationCodeChange,
  verificationCode,
}: {
  email: string;
  errorMessage: string | null;
  isResendingCode: boolean;
  isSubmitting: boolean;
  localCode: string | null;
  onBack: () => void;
  onResend: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onVerificationCodeChange: (code: string) => void;
  verificationCode: string;
}) {
  return (
    <>
      <div className="auth-card-header">
        <div>
          <p className="eyebrow">Email verification</p>
          <h2>Enter your code</h2>
        </div>
        <MailCheck size={22} />
      </div>

      <div className="verification-summary">
        <p>We sent a 6-digit code to</p>
        <strong>{email}</strong>
        {localCode ? (
          <div className="local-code">
            Local verification code
            <span>{localCode}</span>
          </div>
        ) : null}
      </div>

      <form className="auth-form" onSubmit={onSubmit}>
        <label>
          Verification code
          <input
            autoComplete="one-time-code"
            inputMode="numeric"
            maxLength={6}
            minLength={6}
            onChange={(event) => onVerificationCodeChange(event.target.value)}
            placeholder="123456"
            required
            type="text"
            value={verificationCode}
          />
        </label>

        {errorMessage ? <p className="form-error">{errorMessage}</p> : null}

        <button
          className="primary-button"
          disabled={isSubmitting || verificationCode.length !== 6}
          type="submit"
        >
          {isSubmitting ? "Verifying..." : "Verify email"}
          <ArrowRight size={18} />
        </button>
      </form>

      <div className="verification-actions">
        <button disabled={isResendingCode} onClick={onResend} type="button">
          <RefreshCw size={16} />
          {isResendingCode ? "Sending..." : "Resend code"}
        </button>
        <button onClick={onBack} type="button">
          Use another email
        </button>
      </div>
    </>
  );
}

function SignalRow({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="signal-row">
      <span>{icon}</span>
      <p>{label}</p>
      <strong>{value}</strong>
    </div>
  );
}

function Dashboard({
  authState,
  onAuthSessionRefreshed,
  onLogout,
}: {
  authState: AuthSession;
  onAuthSessionRefreshed: (authSession: AuthSession) => void;
  onLogout: () => void;
}) {
  const refreshPromiseRef = useRef<Promise<AuthSession> | null>(null);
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
  const [metadataConnectionId, setMetadataConnectionId] = useState("");
  const [metadataError, setMetadataError] = useState<string | null>(null);
  const [isDiscoveringMetadata, setIsDiscoveringMetadata] = useState(false);
  const [databaseSchema, setDatabaseSchema] = useState<DatabaseSchemaMetadata | null>(null);
  const [databaseRoutines, setDatabaseRoutines] = useState<DatabaseRoutinesMetadata | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditLogError, setAuditLogError] = useState<string | null>(null);
  const [isLoadingAuditLogs, setIsLoadingAuditLogs] = useState(false);
  const [chatSessions, setChatSessions] = useState<ChatSession[]>([]);
  const [selectedChatSession, setSelectedChatSession] = useState<ChatSession | null>(null);
  const [chatSessionTitle, setChatSessionTitle] = useState("");
  const [chatSessionError, setChatSessionError] = useState<string | null>(null);
  const [isLoadingChatSessions, setIsLoadingChatSessions] = useState(false);
  const [isCreatingChatSession, setIsCreatingChatSession] = useState(false);
  const [deletingChatSessionIds, setDeletingChatSessionIds] = useState<string[]>([]);
  const [activeSection, setActiveSection] = useState<DashboardSectionId>(
    getInitialDashboardSection,
  );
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
  const isSqliteDatabase = databaseForm.providerType === "sqlite";
  const canManageSelectedWorkspace = canManageWorkspace(selectedWorkspace);

  async function refreshDashboardAuth(): Promise<AuthSession> {
    if (refreshPromiseRef.current === null) {
      refreshPromiseRef.current = refreshAuth(authState.refreshToken)
        .then((response) => ({
          accessToken: response.access_token,
          refreshToken: response.refresh_token,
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

  async function withAuthenticatedSession<TResponse>(
    operation: (accessToken: string) => Promise<TResponse>,
  ): Promise<TResponse> {
    try {
      return await operation(authState.accessToken);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) {
        throw error;
      }

      try {
        const refreshedAuthSession = await refreshDashboardAuth();
        return await operation(refreshedAuthSession.accessToken);
      } catch (refreshError) {
        onLogout();
        throw refreshError;
      }
    }
  }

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
  }, [authState.accessToken]);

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

    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      setLlmConnections([]);
      setDatabaseConnections([]);
      setMetadataConnectionId("");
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
  }, [authState.accessToken, canManageSelectedWorkspace, selectedWorkspace]);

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
      return () => {
        isMounted = false;
      };
    }

    void loadChatSessions(selectedWorkspace);

    return () => {
      isMounted = false;
    };
  }, [authState.accessToken, selectedWorkspace]);

  async function refreshAuditLogs(workspace: Workspace | null = selectedWorkspace): Promise<void> {
    if (workspace === null || !canManageWorkspace(workspace)) {
      setAuditLogs([]);
      setAuditLogError(null);
      return;
    }

    try {
      const logs = await withAuthenticatedSession((accessToken) =>
        listWorkspaceAuditLogs(accessToken, workspace.id),
      );
      setAuditLogs(logs);
      setAuditLogError(null);
    } catch (error) {
      setAuditLogError(
        error instanceof ApiError ? error.message : "Could not refresh audit logs.",
      );
    }
  }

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
    const confirmed = window.confirm(`Delete workspace "${workspace.name}"?`);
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

  async function handleCreateLlmConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setConnectionError(null);
    setIsSavingLlmConnection(true);

    try {
      const connection = await withAuthenticatedSession((accessToken) =>
        createLlmProviderConnection(accessToken, selectedWorkspace.id, {
          name: llmForm.name.trim(),
          provider_type: llmForm.providerType,
          api_key: llmForm.apiKey,
          base_url: selectedLlmCapability?.supports_custom_base_url
            ? llmForm.baseUrl.trim() || null
            : null,
          default_model: llmForm.defaultModel.trim() || null,
        }),
      );
      setLlmConnections((currentConnections) => [...currentConnections, connection]);
      await refreshAuditLogs();
      await handleTestConnection("llm", connection.id);
      setLlmForm((currentForm) => ({
        ...currentForm,
        name: "",
        apiKey: "",
        baseUrl: "",
        defaultModel: "",
      }));
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not save LLM provider.",
      );
    } finally {
      setIsSavingLlmConnection(false);
    }
  }

  async function handleCreateDatabaseConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setConnectionError(null);
    setIsSavingDatabaseConnection(true);

    try {
      const connection = await withAuthenticatedSession((accessToken) =>
        createDatabaseConnection(accessToken, selectedWorkspace.id, {
          name: databaseForm.name.trim(),
          provider_type: databaseForm.providerType,
          database_name: databaseForm.databaseName.trim(),
          host: isSqliteDatabase ? null : databaseForm.host.trim() || null,
          port: isSqliteDatabase ? null : databaseForm.port ? Number(databaseForm.port) : null,
          username: isSqliteDatabase ? null : databaseForm.username.trim() || null,
          password: isSqliteDatabase ? null : databaseForm.password || null,
          ssl_mode: isSqliteDatabase ? null : databaseForm.sslMode.trim() || null,
        }),
      );
      setDatabaseConnections((currentConnections) => [...currentConnections, connection]);
      setMetadataConnectionId((currentConnectionId) => currentConnectionId || connection.id);
      await refreshAuditLogs();
      await handleTestConnection("database", connection.id);
      setDatabaseForm((currentForm) => ({
        ...currentForm,
        name: "",
        databaseName: "",
        host: "",
        port: "",
        username: "",
        password: "",
        sslMode: "",
      }));
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not save database connection.",
      );
    } finally {
      setIsSavingDatabaseConnection(false);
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

    const confirmed = window.confirm(`Delete connection "${connectionName}"?`);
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

    setMetadataError(null);
    setIsDiscoveringMetadata(true);

    try {
      const [schema, routines] = await Promise.all([
        withAuthenticatedSession((accessToken) =>
          discoverDatabaseSchema(accessToken, selectedWorkspace.id, metadataConnectionId),
        ),
        withAuthenticatedSession((accessToken) =>
          discoverDatabaseRoutines(accessToken, selectedWorkspace.id, metadataConnectionId),
        ),
      ]);
      setDatabaseSchema(schema);
      setDatabaseRoutines(routines);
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

    const confirmed = window.confirm(`Delete chat "${chatSession.title}"?`);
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

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="brand-mark small">
            <Database size={20} />
          </div>
          <div>
            <strong>SQL Assistant</strong>
            <span>Workspace console</span>
          </div>
        </div>
        <nav aria-label="Main navigation">
          {dashboardSections.map((section) => (
            <a
              className={activeSection === section.id ? "active" : ""}
              href={`#${section.id}`}
              key={section.id}
              onClick={() => setActiveSection(section.id)}
            >
              {section.label}
            </a>
          ))}
        </nav>
      </aside>

      <section className="workspace-view">
        <header className="topbar">
          <div>
            <p className="eyebrow">Signed in as</p>
            <h2>{authState.user.full_name || authState.user.email}</h2>
          </div>
          <button className="ghost-button" onClick={onLogout} type="button">
            <LogOut size={18} />
            Logout
          </button>
        </header>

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
              <form className="connection-card" onSubmit={handleCreateLlmConnection}>
                <div className="connection-card-header">
                  <span>
                    <Sparkles size={18} />
                  </span>
                  <div>
                    <h3>LLM provider</h3>
                    <p>{llmConnections.length} connected</p>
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
                  API key
                  <input
                    onChange={(event) => setLlmForm({ ...llmForm, apiKey: event.target.value })}
                    placeholder="Stored encrypted"
                    required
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
                          (selectedLlmCapability?.supports_custom_base_url ? "Optional" : "Managed")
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
                      placeholder="Optional"
                      value={llmForm.defaultModel}
                    />
                  </label>
                </div>

              <button
                className="primary-button compact"
                disabled={
                  selectedWorkspace === null ||
                  isSavingLlmConnection ||
                  !llmForm.name.trim() ||
                  !llmForm.apiKey
                }
                type="submit"
              >
                <Plus size={17} />
                {isSavingLlmConnection ? "Saving" : "Save and test"}
              </button>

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
                onDelete={(connectionId, connectionName) =>
                  void handleDeleteConnection("llm", connectionId, connectionName)
                }
              />
            </form>

            <form className="connection-card" onSubmit={handleCreateDatabaseConnection}>
              <div className="connection-card-header">
                <span>
                  <Server size={18} />
                </span>
                <div>
                  <h3>Database</h3>
                  <p>{databaseConnections.length} connected</p>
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
                        username: providerType === "sqlite" ? "" : databaseForm.username,
                        password: providerType === "sqlite" ? "" : databaseForm.password,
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
                      setDatabaseForm({ ...databaseForm, databaseName: event.target.value })
                    }
                    placeholder={isSqliteDatabase ? "/tmp/analytics.db" : "analytics"}
                    required
                    value={databaseForm.databaseName}
                  />
                </label>
              </div>

              {isSqliteDatabase ? (
                <p className="form-hint">
                  SQLite uses only the database file path. Network credentials are not needed.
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
                        placeholder={selectedDatabaseCapability?.default_port?.toString() ?? ""}
                        value={databaseForm.port}
                      />
                    </label>
                  </div>

                  <div className="field-row">
                    <label>
                      Username
                      <input
                        onChange={(event) =>
                          setDatabaseForm({ ...databaseForm, username: event.target.value })
                        }
                        placeholder="Optional"
                        value={databaseForm.username}
                      />
                    </label>
                    <label>
                      Password
                      <input
                        onChange={(event) =>
                          setDatabaseForm({ ...databaseForm, password: event.target.value })
                        }
                        placeholder="Stored encrypted"
                        type="password"
                        value={databaseForm.password}
                      />
                    </label>
                  </div>
                </>
              )}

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
                <Plus size={17} />
                {isSavingDatabaseConnection ? "Saving" : "Save and test"}
              </button>

              <ConnectionList
                emptyText="No databases yet."
                items={databaseConnections.map((connection) => ({
                  id: connection.id,
                  label: connection.name,
                  meta: connection.provider_type,
                  result: connectionTestResults[connection.id],
                  isTesting: testingConnectionIds.includes(connection.id),
                  isDeleting: deletingConnectionIds.includes(connection.id),
                }))}
                onTest={(connectionId) => void handleTestConnection("database", connectionId)}
                onDelete={(connectionId, connectionName) =>
                  void handleDeleteConnection("database", connectionId, connectionName)
                }
              />
            </form>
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
              disabled={!metadataConnectionId || isDiscoveringMetadata}
              onClick={() => void handleDiscoverMetadata()}
              type="button"
                >
                  <Database size={17} />
                  {isDiscoveringMetadata ? "Discovering" : "Discover metadata"}
                </button>
              </div>

              {metadataError ? <p className="form-error">{metadataError}</p> : null}

              <div className="metadata-grid">
                <SchemaPanel schema={databaseSchema} />
                <RoutinesPanel routines={databaseRoutines} />
              </div>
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
            {isLoadingAuditLogs ? <span>Loading</span> : <span>{auditLogs.length} events</span>}
          </div>

          {!canManageSelectedWorkspace ? (
            <AccessNotice message="Workspace admin access is required to review audit logs." />
          ) : (
            <>
              {auditLogError ? <p className="form-error">{auditLogError}</p> : null}

              <AuditLogList logs={auditLogs} />
            </>
          )}
          </section>
        ) : null}

        {activeSection === "chat" ? (
          <section className="chat-section" id="chat" aria-label="Chat sessions">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Chat</p>
              <h3>Prepare analysis sessions</h3>
            </div>
            {isLoadingChatSessions ? (
              <span>Loading</span>
            ) : (
              <span>{chatSessions.length} sessions</span>
            )}
          </div>

          {chatSessionError ? <p className="form-error">{chatSessionError}</p> : null}

          <div className="chat-shell">
            <aside className="chat-session-panel" aria-label="Chat session list">
              <form className="chat-session-form" onSubmit={handleCreateChatSession}>
                <input
                  aria-label="Chat session title"
                  onChange={(event) => setChatSessionTitle(event.target.value)}
                  placeholder="Revenue analysis"
                  value={chatSessionTitle}
                />
                <button
                  className="primary-button compact"
                  disabled={selectedWorkspace === null || isCreatingChatSession}
                  type="submit"
                >
                  <Plus size={17} />
                  {isCreatingChatSession ? "Creating" : "New"}
                </button>
              </form>

              <div className="chat-session-list">
                {chatSessions.length === 0 ? (
                  <p className="empty-state">Create a session to start the chat workspace.</p>
                ) : null}
                {chatSessions.map((session) => (
                  <article
                    className={selectedChatSession?.id === session.id ? "active" : ""}
                    key={session.id}
                  >
                    <button onClick={() => setSelectedChatSession(session)} type="button">
                      <strong>{session.title}</strong>
                      <span>{new Date(session.updated_at).toLocaleString()}</span>
                    </button>
                    <button
                      aria-label={`Delete ${session.title}`}
                      className="chat-session-delete-button"
                      disabled={deletingChatSessionIds.includes(session.id)}
                      onClick={() => void handleDeleteChatSession(session)}
                      type="button"
                    >
                      <Trash2 size={15} />
                    </button>
                  </article>
                ))}
              </div>
            </aside>

            <article className="chat-preview" aria-label="Selected chat session">
              {selectedChatSession ? (
                <>
                  <div>
                    <MessageSquareText size={22} />
                    <div>
                      <h3>{selectedChatSession.title}</h3>
                      <p>
                        {isChatReady
                          ? "This session is ready."
                          : "Complete the workspace setup before starting analysis."}
                      </p>
                    </div>
                  </div>
                  {isChatReady ? (
                    <div className="chat-empty-surface">
                      <p className="empty-state">No messages yet.</p>
                    </div>
                  ) : (
                    <div className="chat-requirements" aria-label="Chat setup requirements">
                      {chatSetupRequirements.map((requirement) => (
                        <div
                          className={requirement.isComplete ? "complete" : ""}
                          key={requirement.label}
                        >
                          <CheckCircle2 size={17} />
                          <div>
                            <strong>{requirement.label}</strong>
                            <span>{requirement.detail}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="empty-state">No chat session selected.</p>
              )}
            </article>
          </div>
          </section>
        ) : null}
      </section>
    </main>
  );
}

function SchemaPanel({ schema }: { schema: DatabaseSchemaMetadata | null }) {
  if (schema === null) {
    return (
      <article className="metadata-card">
        <h3>Schema</h3>
        <p className="empty-state">Run discovery to inspect tables and columns.</p>
      </article>
    );
  }

  if (schema.tables.length === 0) {
    return (
      <article className="metadata-card">
        <h3>Schema</h3>
        <p className="empty-state">No tables were discovered.</p>
      </article>
    );
  }

  return (
    <article className="metadata-card">
      <h3>Schema</h3>
      <div className="schema-list">
        {schema.tables.map((table) => (
          <details key={table.name} open={schema.tables.length === 1}>
            <summary>
              <strong>{table.name}</strong>
              <span>{table.columns.length} columns</span>
            </summary>
            <div className="column-list">
              {table.columns.map((column) => (
                <div key={column.name}>
                  <strong>{column.name}</strong>
                  <span>
                    {column.data_type}
                    {column.is_nullable ? "" : " not null"}
                  </span>
                </div>
              ))}
            </div>
          </details>
        ))}
      </div>
    </article>
  );
}

function RoutinesPanel({ routines }: { routines: DatabaseRoutinesMetadata | null }) {
  if (routines === null) {
    return (
      <article className="metadata-card">
        <h3>Stored routines</h3>
        <p className="empty-state">Run discovery to inspect procedures and functions.</p>
      </article>
    );
  }

  if (routines.routines.length === 0) {
    return (
      <article className="metadata-card">
        <h3>Stored routines</h3>
        <p className="empty-state">No routines were discovered.</p>
      </article>
    );
  }

  return (
    <article className="metadata-card">
      <h3>Stored routines</h3>
      <div className="routine-list">
        {routines.routines.map((routine) => (
          <div key={`${routine.schema_name ?? "default"}.${routine.name}`}>
            <strong>{routine.name}</strong>
            <span>
              {routine.routine_type}
              {routine.parameters.length > 0 ? ` · ${routine.parameters.length} params` : ""}
            </span>
          </div>
        ))}
      </div>
    </article>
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

function formatAuditMetadataValue(value: unknown): string {
  if (value === null) {
    return "null";
  }
  if (typeof value === "boolean") {
    return value ? "yes" : "no";
  }
  if (typeof value === "string" || typeof value === "number") {
    return String(value);
  }
  return JSON.stringify(value);
}

function AuditLogList({ logs }: { logs: AuditLog[] }) {
  if (logs.length === 0) {
    return (
      <article className="audit-card">
        <p className="empty-state">No workspace events yet.</p>
      </article>
    );
  }

  return (
    <div className="audit-list">
      {logs.map((log) => (
        <article key={log.id}>
          <div>
            <strong>{log.event_type}</strong>
            <span>{new Date(log.created_at).toLocaleString()}</span>
          </div>
          <div className="audit-metadata">
            {Object.entries(log.metadata).length === 0 ? (
              <span className="audit-metadata-empty">No metadata</span>
            ) : (
              Object.entries(log.metadata).map(([key, value]) => (
                <div key={key}>
                  <span>{key}</span>
                  <strong>{formatAuditMetadataValue(value)}</strong>
                </div>
              ))
            )}
          </div>
        </article>
      ))}
    </div>
  );
}

function ConnectionList({
  emptyText,
  items,
  onDelete,
  onTest,
}: {
  emptyText: string;
  items: Array<{
    id: string;
    label: string;
    meta: string;
    result?: ConnectionTestResponse;
    isDeleting: boolean;
    isTesting: boolean;
  }>;
  onDelete: (connectionId: string, connectionName: string) => void;
  onTest: (connectionId: string) => void;
}) {
  if (items.length === 0) {
    return <p className="empty-state">{emptyText}</p>;
  }

  return (
    <div className="connection-list-compact">
      {items.map((item) => (
        <article key={item.id}>
          <div className="connection-list-row">
            <div>
              <strong>{item.label}</strong>
              <span>{item.meta}</span>
            </div>
            <div className="connection-row-actions">
              <button
                className="connection-test-button"
                disabled={item.isTesting || item.isDeleting}
                onClick={() => onTest(item.id)}
                type="button"
              >
                {item.isTesting ? "Testing" : "Test"}
              </button>
              <button
                aria-label={`Delete ${item.label}`}
                className="connection-delete-button"
                disabled={item.isDeleting}
                onClick={() => onDelete(item.id, item.label)}
                type="button"
              >
                <Trash2 size={15} />
              </button>
            </div>
          </div>
          {item.result ? (
            <p
              className={
                item.result.is_successful
                  ? "connection-test-result success"
                  : "connection-test-result failure"
              }
            >
              {item.result.message}
            </p>
          ) : null}
        </article>
      ))}
    </div>
  );
}

export default App;
