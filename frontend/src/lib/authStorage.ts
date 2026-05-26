import type { AuthSession } from "../types";

const AUTH_SESSION_STORAGE_KEY = "sql_assistant_auth_session";

/** Return browser local storage when it is available. */
function getBrowserStorage(): Storage | null {
  return typeof globalThis.localStorage === "undefined" ? null : globalThis.localStorage;
}

/** Return whether a parsed storage value has the auth session shape. */
function isAuthSession(value: unknown): value is AuthSession {
  if (typeof value !== "object" || value === null) {
    return false;
  }

  return (
    "accessToken" in value &&
    typeof value.accessToken === "string" &&
    "refreshToken" in value &&
    typeof value.refreshToken === "string" &&
    "user" in value &&
    typeof value.user === "object" &&
    value.user !== null
  );
}

/** Load a remembered auth session from browser storage. */
export function loadRememberedAuth(): AuthSession | null {
  const storage = getBrowserStorage();
  if (storage === null) {
    return null;
  }

  try {
    const rawSession = storage.getItem(AUTH_SESSION_STORAGE_KEY);
    if (rawSession === null) {
      return null;
    }

    const parsedSession: unknown = JSON.parse(rawSession);
    return isAuthSession(parsedSession) ? parsedSession : null;
  } catch {
    return null;
  }
}

/** Persist an auth session in browser storage. */
export function saveRememberedAuth(authSession: AuthSession): void {
  const storage = getBrowserStorage();
  if (storage === null) {
    return;
  }

  storage.setItem(AUTH_SESSION_STORAGE_KEY, JSON.stringify(authSession));
}

/** Remove a remembered auth session from browser storage. */
export function clearRememberedAuth(): void {
  const storage = getBrowserStorage();
  if (storage === null) {
    return;
  }

  storage.removeItem(AUTH_SESSION_STORAGE_KEY);
}
