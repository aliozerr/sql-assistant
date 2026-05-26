import {
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Database,
  KeyRound,
  LockKeyhole,
  LogOut,
  MessageSquareText,
  Plus,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { FormEvent, useEffect, useState } from "react";

import { ApiError, createWorkspace, listWorkspaces, login, register } from "./lib/api";
import { getPasswordRequirements, isPasswordPolicySatisfied } from "./lib/passwordPolicy";
import { getInitialWorkspace, getWorkspaceInitials } from "./lib/workspace";
import type { AuthMode, User, Workspace } from "./types";

type AuthState = {
  accessToken: string;
  refreshToken: string;
  user: User;
};

const authModeLabels: Record<AuthMode, string> = {
  login: "Sign in",
  register: "Create account",
};

function App() {
  const [authState, setAuthState] = useState<AuthState | null>(null);

  if (authState) {
    return <Dashboard authState={authState} onLogout={() => setAuthState(null)} />;
  }

  return <AuthScreen onAuthenticated={setAuthState} />;
}

function AuthScreen({
  onAuthenticated,
}: {
  onAuthenticated: (authState: AuthState) => void;
}) {
  const [mode, setMode] = useState<AuthMode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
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

      onAuthenticated({
        accessToken: response.access_token,
        refreshToken: response.refresh_token,
        user: response.user,
      });
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Authentication failed. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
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
            Phase 3 ready foundation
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
                <div
                  className={requirement.isMet ? "met" : ""}
                  key={requirement.key}
                >
                  <CheckCircle2 size={15} />
                  {requirement.label}
                </div>
              ))}
            </div>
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
      </section>
    </main>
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
  onLogout,
}: {
  authState: AuthState;
  onLogout: () => void;
}) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [selectedWorkspace, setSelectedWorkspace] = useState<Workspace | null>(null);
  const [workspaceName, setWorkspaceName] = useState("");
  const [isLoadingWorkspaces, setIsLoadingWorkspaces] = useState(true);
  const [isCreatingWorkspace, setIsCreatingWorkspace] = useState(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;

    async function loadWorkspaces() {
      setWorkspaceError(null);
      setIsLoadingWorkspaces(true);

      try {
        const workspaceList = await listWorkspaces(authState.accessToken);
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

  async function handleCreateWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = workspaceName.trim();

    if (!trimmedName) {
      return;
    }

    setWorkspaceError(null);
    setIsCreatingWorkspace(true);

    try {
      const workspace = await createWorkspace(authState.accessToken, trimmedName);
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
          <a className="active" href="#overview">
            Overview
          </a>
          <a href="#connections">Connections</a>
          <a href="#metadata">Metadata</a>
          <a href="#audit">Audit logs</a>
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

        <section className="workspace-layout" aria-label="Workspace setup">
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
                <button
                  className={selectedWorkspace?.id === workspace.id ? "active" : ""}
                  key={workspace.id}
                  onClick={() => setSelectedWorkspace(workspace)}
                  type="button"
                >
                  <span>{getWorkspaceInitials(workspace.name)}</span>
                  <div>
                    <strong>{workspace.name}</strong>
                    <small>{workspace.role}</small>
                  </div>
                </button>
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
                <div className="summary-steps">
                  <SetupCard
                    icon={<CheckCircle2 size={20} />}
                    label="Workspace ready"
                    text="Provider and database connections will be scoped here."
                  />
                  <SetupCard
                    icon={<Sparkles size={20} />}
                    label="Next step"
                    text="Connect an LLM provider and a database in the next slice."
                  />
                </div>
              </>
            ) : (
              <p className="empty-state">No workspace selected yet.</p>
            )}
          </section>
        </section>

        <section className="status-grid" aria-label="Setup status">
          <SetupCard
            icon={<CheckCircle2 size={20} />}
            label="Authentication"
            text="JWT access and refresh token flow is connected."
          />
          <SetupCard
            icon={<Sparkles size={20} />}
            label="Next step"
            text="Workspace and provider setup screens will land in the next slice."
          />
          <SetupCard
            icon={<Database size={20} />}
            label="Backend"
            text="Provider, database, metadata, and audit endpoints are ready."
          />
        </section>
      </section>
    </main>
  );
}

function SetupCard({
  icon,
  label,
  text,
}: {
  icon: React.ReactNode;
  label: string;
  text: string;
}) {
  return (
    <article className="setup-card">
      <span>{icon}</span>
      <h3>{label}</h3>
      <p>{text}</p>
    </article>
  );
}

export default App;
