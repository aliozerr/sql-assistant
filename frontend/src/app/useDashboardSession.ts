import { useEffect, useRef } from "react";

import { ApiError, refreshAuth } from "../lib/api";
import type { AuthSession } from "../types";
import type { WithAuthenticatedSession } from "./deps";

type UseDashboardSessionOptions = {
  authState: AuthSession;
  onAuthSessionRefreshed: (authSession: AuthSession) => void;
  onLogout: (options?: { expired?: boolean }) => void;
};

export type DashboardSession = {
  withAuthenticatedSession: WithAuthenticatedSession;
  refreshDashboardAuth: () => Promise<AuthSession>;
};

/**
 * Owns access-token refresh for the dashboard: a de-duplicated refresh, the
 * 401-retry wrapper used by every authenticated call, and the proactive
 * refresh timer that keeps the session fresh on focus/visibility/interval.
 */
export function useDashboardSession({
  authState,
  onAuthSessionRefreshed,
  onLogout,
}: UseDashboardSessionOptions): DashboardSession {
  const refreshPromiseRef = useRef<Promise<AuthSession> | null>(null);
  const lastProactiveRefreshRef = useRef(0);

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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return { withAuthenticatedSession, refreshDashboardAuth };
}
