import { ArrowRight, LogOut, Moon, Sun } from "lucide-react";

import { FormError } from "../FormError";
import type { WorkspaceInvitationPublic } from "../types";
import type { ThemeMode } from "./deps";

export function InvitationErrorScreen({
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
        <FormError>{invitationError}</FormError>
        <button className="primary-button" onClick={onDismiss} type="button">
          Continue to dashboard
          <ArrowRight size={18} />
        </button>
      </section>
      <footer className="auth-footer">SQL_Assistant · v1.0</footer>
    </main>
  );
}

export function InvitationAccountMismatch({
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
        <FormError>
          {invitationError ??
            `This invitation is for ${invitation.email}, but you are signed in as ${currentEmail}.`}
        </FormError>
        <button className="primary-button" onClick={onLogout} type="button">
          Sign out and continue
          <LogOut size={18} />
        </button>
      </section>
      <footer className="auth-footer">SQL_Assistant · v1.0</footer>
    </main>
  );
}
