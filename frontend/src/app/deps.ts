import type { ConfirmOptions, PromptOptions } from "../ConfirmDialog";
import type { Workspace } from "../types";

/** Light/dark theme preference persisted to localStorage. */
export type ThemeMode = "light" | "dark";

/** A chat's remembered LLM/database choice, tracked per chat session. */
export type ChatConnectionSelection = {
  llmConnectionId: string;
  databaseConnectionId: string;
};

/**
 * Runs an authenticated API call, refreshing the access token once on a 401 and
 * replaying the call. See the implementation in {@link useDashboardSession}.
 */
export type WithAuthenticatedSession = <TResponse>(
  operation: (accessToken: string) => Promise<TResponse>,
) => Promise<TResponse>;

/** Reloads the workspace audit log, defaulting to the selected workspace. */
export type RefreshAuditLogs = (workspace?: Workspace | null) => Promise<void>;

/** Reloads the query-memory candidate list, defaulting to the selected workspace. */
export type RefreshQueryMemoryCandidates = (workspace?: Workspace | null) => Promise<void>;

export type ConfirmFn = (options: ConfirmOptions) => Promise<boolean>;
export type PromptFn = (options: PromptOptions) => Promise<string | null>;
