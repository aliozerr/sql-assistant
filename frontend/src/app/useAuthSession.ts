import { useEffect, useRef, useState } from "react";

import { ApiError, acceptWorkspaceInvitation, getWorkspaceInvitation, logout } from "../lib/api";
import { clearRememberedAuth, loadRememberedAuth, saveRememberedAuth } from "../lib/authStorage";
import { normalizeEmail, parseInvitationTokenFromHash } from "../lib/invitationLinks";
import type { AuthSession, WorkspaceInvitationPublic } from "../types";
import type { ThemeMode } from "./deps";

function getInvitationTokenFromHash(): string | null {
  return parseInvitationTokenFromHash(window.location.hash);
}

export type AuthSessionModel = {
  authState: AuthSession | null;
  sessionExpired: boolean;
  invitation: WorkspaceInvitationPublic | null;
  invitationToken: string | null;
  invitationError: string | null;
  acceptedWorkspaceId: string | null;
  themeMode: ThemeMode;
  toggleThemeMode: () => void;
  handleAuthenticated: (authSession: AuthSession) => void;
  handleLogout: (options?: { expired?: boolean }) => void;
  handleDismissInvitationError: () => void;
  handleAuthSessionRefreshed: (authSession: AuthSession) => void;
};

/**
 * Top-level auth/session shell state: remembered auth, the invitation deep-link
 * lifecycle (load, account-match guard, single accept), theme persistence, and
 * the login/logout/refresh handlers the app routes on.
 */
export function useAuthSession(): AuthSessionModel {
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

  return {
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
  };
}
