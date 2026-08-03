import type { ProductSignalRequestBody } from "./productSignal";
import type {
  AuditLog,
  AuthResponse,
  ChatMessageFeedback,
  ChatMessageFeedbackRating,
  ChatMessage,
  ChatQuestionResponse,
  ChatSession,
  ChatSqlRerunResponse,
  ConnectionTestResponse,
  Dashboard,
  DashboardCreatePayload,
  DashboardUpdatePayload,
  DataAccessPolicyRules,
  DataAccessPolicyRuleType,
  PlatformAuditEventList,
  PlatformAuditFilters,
  PlatformMembershipRemoved,
  PlatformOverview,
  PlatformUserDetail,
  PlatformUserList,
  PlatformUserListFilters,
  PlatformUserSummary,
  DatabaseConnection,
  DatabaseConnectionAccess,
  DatabaseProviderType,
  DatabaseRoutinesMetadata,
  DatabaseSchemaMetadata,
  EmailVerificationResponse,
  LlmProviderConnection,
  LlmProviderType,
  ProviderCapabilities,
  QueryMemoryCandidate,
  QueryMemoryReviewFilter,
  QueryMemoryCandidateStatus,
  RegistrationResponse,
  ReportSchedule,
  ReportScheduleCreatePayload,
  ResponseLanguage,
  SavedReport,
  SavedReportCreatePayload,
  SavedReportRunResult,
  User,
  Workspace,
  WorkspaceLlmDataSharingSettings,
  WorkspaceMember,
  WorkspaceMetricsResetResponse,
  WorkspaceMetricsSummary,
  WorkspaceOperationalStatus,
  WorkspaceInvitation,
  WorkspaceInvitationAcceptResponse,
  WorkspaceInvitationPublic,
  WorkspaceInvitationRole,
} from "../types";

const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  return import.meta.env.VITE_API_BASE_URL ?? DEFAULT_API_BASE_URL;
}

export function buildApiUrl(path: string, baseUrl = getApiBaseUrl()): string {
  const normalizedBaseUrl = baseUrl.replace(/\/+$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${normalizedBaseUrl}${normalizedPath}`;
}

export function extractApiErrorMessage(body: unknown): string {
  if (typeof body !== "object" || body === null || !("detail" in body)) {
    return "Request failed. Please try again.";
  }

  const detail = body.detail;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") {
          return item;
        }
        if (
          typeof item === "object" &&
          item !== null &&
          "msg" in item &&
          typeof item.msg === "string"
        ) {
          return item.msg;
        }
        return null;
      })
      .filter((message): message is string => message !== null);
    if (messages.length > 0) {
      return messages.join(" ");
    }
  }
  return "Request failed. Please try again.";
}

export function getApiErrorMessage(status: number, body: unknown): string {
  if (status === 422) {
    // FastAPI/Pydantic 422 detail exposes internal field paths and constraint
    // text. Keep that out of the UI; log it to the console only in development.
    if (import.meta.env.DEV) {
      console.warn("Request validation failed", body);
    }
    return "Please check your input and try again.";
  }
  const extractedMessage = extractApiErrorMessage(body);
  if (extractedMessage !== "Request failed. Please try again.") {
    return extractedMessage;
  }
  if (status >= 500) {
    return "Server error. Check the API and database services.";
  }
  return extractedMessage;
}

async function request<TResponse>(
  path: string,
  options: RequestInit = {},
): Promise<TResponse> {
  const response = await fetch(buildApiUrl(path), {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });
  const body: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    throw new ApiError(response.status, getApiErrorMessage(response.status, body));
  }

  return body as TResponse;
}

export function authHeaders(accessToken: string): Record<string, string> {
  return {
    Authorization: `Bearer ${accessToken}`,
  };
}

export function login(email: string, password: string): Promise<AuthResponse> {
  return request<AuthResponse>("/auth/login", {
    method: "POST",
    // Needed so the browser stores the httpOnly refresh-token cookie.
    credentials: "include",
    body: JSON.stringify({ email, password }),
  });
}

export function register(
  email: string,
  password: string,
  fullName: string | null,
): Promise<RegistrationResponse> {
  return request<RegistrationResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify({
      email,
      password,
      full_name: fullName,
    }),
  });
}

export function refreshAuth(): Promise<AuthResponse> {
  // The refresh token travels in the httpOnly cookie, not the request body.
  return request<AuthResponse>("/auth/refresh", {
    method: "POST",
    credentials: "include",
  });
}

export function logout(): Promise<{ revoked: boolean }> {
  // Revokes the refresh token server-side and clears the httpOnly cookie.
  return request<{ revoked: boolean }>("/auth/logout", {
    method: "POST",
    credentials: "include",
  });
}

export function verifyEmail(email: string, code: string): Promise<AuthResponse> {
  return request<AuthResponse>("/auth/verify-email", {
    method: "POST",
    // Needed so the browser stores the httpOnly refresh-token cookie.
    credentials: "include",
    body: JSON.stringify({ email, code }),
  });
}

export function resendEmailVerification(email: string): Promise<EmailVerificationResponse> {
  return request<EmailVerificationResponse>("/auth/verify-email/resend", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function getCurrentUser(accessToken: string): Promise<User> {
  return request<User>("/auth/me", {
    headers: authHeaders(accessToken),
  });
}

export function listWorkspaces(accessToken: string): Promise<Workspace[]> {
  return request<Workspace[]>("/workspaces", {
    headers: authHeaders(accessToken),
  });
}

export function listWorkspaceAuditLogs(
  accessToken: string,
  workspaceId: string,
): Promise<AuditLog[]> {
  return request<AuditLog[]>(`/workspaces/${workspaceId}/audit-logs`, {
    headers: authHeaders(accessToken),
  });
}

export function getWorkspaceMetricsSummary(
  accessToken: string,
  workspaceId: string,
): Promise<WorkspaceMetricsSummary> {
  return request<WorkspaceMetricsSummary>(`/workspaces/${workspaceId}/metrics/summary`, {
    headers: authHeaders(accessToken),
  });
}

export function getWorkspaceOperationalStatus(
  accessToken: string,
  workspaceId: string,
): Promise<WorkspaceOperationalStatus> {
  return request<WorkspaceOperationalStatus>(`/workspaces/${workspaceId}/operations/status`, {
    headers: authHeaders(accessToken),
  });
}

export function resetWorkspaceMetrics(
  accessToken: string,
  workspaceId: string,
): Promise<WorkspaceMetricsResetResponse> {
  return request<WorkspaceMetricsResetResponse>(`/workspaces/${workspaceId}/metrics/reset`, {
    method: "POST",
    headers: authHeaders(accessToken),
  });
}

export function listChatSessions(
  accessToken: string,
  workspaceId: string,
): Promise<ChatSession[]> {
  return request<ChatSession[]>(`/workspaces/${workspaceId}/sessions`, {
    headers: authHeaders(accessToken),
  });
}

export function createChatSession(
  accessToken: string,
  workspaceId: string,
  title: string | null,
): Promise<ChatSession> {
  return request<ChatSession>(`/workspaces/${workspaceId}/sessions`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify({ title }),
  });
}

export function getChatSession(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
): Promise<ChatSession> {
  return request<ChatSession>(`/workspaces/${workspaceId}/sessions/${chatSessionId}`, {
    headers: authHeaders(accessToken),
  });
}

export function deleteChatSession(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/sessions/${chatSessionId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function listChatMessages(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
): Promise<ChatMessage[]> {
  return request<ChatMessage[]>(
    `/workspaces/${workspaceId}/sessions/${chatSessionId}/messages`,
    {
      headers: authHeaders(accessToken),
    },
  );
}

export function clearChatMessages(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/sessions/${chatSessionId}/messages`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function createChatMessage(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
  content: string,
): Promise<ChatMessage> {
  return request<ChatMessage>(
    `/workspaces/${workspaceId}/sessions/${chatSessionId}/messages`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
      body: JSON.stringify({ content }),
    },
  );
}

export function askChatQuestion(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
  payload: {
    question: string;
    llm_provider_connection_id: string;
    database_connection_id: string;
  },
): Promise<ChatQuestionResponse> {
  return request<ChatQuestionResponse>(
    `/workspaces/${workspaceId}/sessions/${chatSessionId}/ask`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
      body: JSON.stringify(payload),
    },
  );
}

export async function askChatQuestionStream(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
  payload: {
    question: string;
    llm_provider_connection_id: string;
    database_connection_id: string;
  },
  onPhase: (phase: string) => void,
  signal?: AbortSignal,
): Promise<ChatQuestionResponse> {
  const response = await fetch(
    buildApiUrl(`/workspaces/${workspaceId}/sessions/${chatSessionId}/ask/stream`),
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...authHeaders(accessToken),
      },
      body: JSON.stringify(payload),
      // When provided, aborting the signal tears down the request so a workspace
      // switch, session delete, or logout stops the stream instead of leaving it
      // running and writing into state.
      signal,
    },
  );
  if (!response.ok) {
    const errorBody: unknown = await response.json().catch(() => null);
    throw new ApiError(response.status, getApiErrorMessage(response.status, errorBody));
  }
  if (response.body === null) {
    throw new ApiError(response.status, "Streaming is not supported in this browser.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const state: { result: ChatQuestionResponse | null } = { result: null };
  let buffer = "";

  const processLine = (line: string): void => {
    const trimmed = line.trim();
    if (!trimmed) {
      return;
    }
    let event: Record<string, unknown>;
    try {
      const parsed: unknown = JSON.parse(trimmed);
      if (typeof parsed !== "object" || parsed === null) {
        return;
      }
      event = parsed as Record<string, unknown>;
    } catch {
      return;
    }
    if (event.type === "phase" && typeof event.phase === "string") {
      onPhase(event.phase);
    } else if (event.type === "done") {
      state.result = {
        user_message: event.user_message,
        assistant_message: event.assistant_message,
      } as ChatQuestionResponse;
    } else if (event.type === "error") {
      throw new ApiError(
        500,
        typeof event.message === "string"
          ? event.message
          : "The assistant could not complete the request.",
      );
    }
  };

  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      // Ignore any chunk that arrives after the caller aborted: the stream is
      // being torn down and its late phases/result must not reach state.
      if (signal?.aborted) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      let newlineIndex = buffer.indexOf("\n");
      while (newlineIndex !== -1) {
        processLine(buffer.slice(0, newlineIndex));
        buffer = buffer.slice(newlineIndex + 1);
        newlineIndex = buffer.indexOf("\n");
      }
    }
    if (buffer.trim()) {
      processLine(buffer);
    }
  } finally {
    // Release the stream on any exit (a thrown error event, early return, or
    // normal completion) so the underlying connection isn't left dangling.
    void reader.cancel().catch(() => {});
  }

  // An abort that lands between chunks breaks the loop above without rejecting;
  // surface it as an AbortError so the caller can drop it silently rather than
  // report a spurious "did not return a result".
  if (signal?.aborted) {
    throw new DOMException("The chat stream was aborted.", "AbortError");
  }
  if (state.result === null) {
    throw new ApiError(500, "The assistant did not return a result.");
  }
  return state.result;
}

export function rerunChatMessageSql(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
  messageId: string,
  payload: { sql: string },
): Promise<ChatSqlRerunResponse> {
  return request<ChatSqlRerunResponse>(
    `/workspaces/${workspaceId}/sessions/${chatSessionId}/messages/${messageId}/rerun-sql`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
      body: JSON.stringify(payload),
    },
  );
}

export function upsertChatMessageFeedback(
  accessToken: string,
  workspaceId: string,
  chatSessionId: string,
  messageId: string,
  payload: {
    rating: ChatMessageFeedbackRating;
    reason?: string | null;
    metadata?: Record<string, unknown>;
  },
): Promise<ChatMessageFeedback> {
  return request<ChatMessageFeedback>(
    `/workspaces/${workspaceId}/sessions/${chatSessionId}/messages/${messageId}/feedback`,
    {
      method: "PUT",
      headers: authHeaders(accessToken),
      body: JSON.stringify({
        rating: payload.rating,
        reason: payload.reason ?? null,
        metadata: payload.metadata ?? {},
      }),
    },
  );
}

export function listQueryMemoryCandidates(
  accessToken: string,
  workspaceId: string,
  filters: {
    database_connection_id?: string;
    review_filter?: QueryMemoryReviewFilter;
    status?: QueryMemoryCandidateStatus;
  } = {},
): Promise<QueryMemoryCandidate[]> {
  const params = new URLSearchParams();
  if (filters.database_connection_id) {
    params.set("database_connection_id", filters.database_connection_id);
  }
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.review_filter && filters.review_filter !== "all") {
    params.set("review_filter", filters.review_filter);
  }
  const queryString = params.toString();
  return request<QueryMemoryCandidate[]>(
    `/workspaces/${workspaceId}/query-memory/candidates${queryString ? `?${queryString}` : ""}`,
    {
      headers: authHeaders(accessToken),
    },
  );
}

export function reviewQueryMemoryCandidate(
  accessToken: string,
  workspaceId: string,
  candidateId: string,
  payload: {
    status: QueryMemoryCandidateStatus;
    review_note?: string | null;
  },
): Promise<QueryMemoryCandidate> {
  return request<QueryMemoryCandidate>(
    `/workspaces/${workspaceId}/query-memory/candidates/${candidateId}`,
    {
      method: "PATCH",
      headers: authHeaders(accessToken),
      body: JSON.stringify(payload),
    },
  );
}

export function createWorkspace(accessToken: string, name: string): Promise<Workspace> {
  return request<Workspace>("/workspaces", {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify({ name }),
  });
}

export function deleteWorkspace(accessToken: string, workspaceId: string): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function updateWorkspaceResponseLanguage(
  accessToken: string,
  workspaceId: string,
  responseLanguage: ResponseLanguage,
): Promise<Workspace> {
  return request<Workspace>(`/workspaces/${workspaceId}`, {
    method: "PATCH",
    headers: authHeaders(accessToken),
    body: JSON.stringify({ response_language: responseLanguage }),
  });
}

export function updateWorkspaceImprovementTelemetryEnabled(
  accessToken: string,
  workspaceId: string,
  improvementTelemetryEnabled: boolean,
): Promise<Workspace> {
  return request<Workspace>(`/workspaces/${workspaceId}`, {
    method: "PATCH",
    headers: authHeaders(accessToken),
    body: JSON.stringify({
      improvement_telemetry_enabled: improvementTelemetryEnabled,
    }),
  });
}

export function updateWorkspaceLlmDataSharing(
  accessToken: string,
  workspaceId: string,
  dataSharing: WorkspaceLlmDataSharingSettings,
): Promise<Workspace> {
  return request<Workspace>(`/workspaces/${workspaceId}`, {
    method: "PATCH",
    headers: authHeaders(accessToken),
    body: JSON.stringify(dataSharing),
  });
}

/**
 * Fire-and-forget product signal ingest.
 *
 * The endpoint returns 202 with a small ``{accepted}`` body; the frontend
 * discards it. A rejected request (401, 422, 429, 500…) is intentionally
 * silent — telemetry is best-effort and must never surface an error to the
 * user or block a subsequent chat turn.
 */
export function sendProductSignal(
  accessToken: string,
  workspaceId: string,
  body: ProductSignalRequestBody,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/product-signals`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(body),
  }).catch(() => undefined);
}

export function listWorkspaceMembers(
  accessToken: string,
  workspaceId: string,
): Promise<WorkspaceMember[]> {
  return request<WorkspaceMember[]>(`/workspaces/${workspaceId}/members`, {
    headers: authHeaders(accessToken),
  });
}

export function updateWorkspaceMemberRole(
  accessToken: string,
  workspaceId: string,
  membershipId: string,
  role: WorkspaceInvitationRole,
): Promise<WorkspaceMember> {
  return request<WorkspaceMember>(`/workspaces/${workspaceId}/members/${membershipId}`, {
    method: "PATCH",
    headers: authHeaders(accessToken),
    body: JSON.stringify({ role }),
  });
}

export function removeWorkspaceMember(
  accessToken: string,
  workspaceId: string,
  membershipId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/members/${membershipId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function listWorkspaceInvitations(
  accessToken: string,
  workspaceId: string,
): Promise<WorkspaceInvitation[]> {
  return request<WorkspaceInvitation[]>(`/workspaces/${workspaceId}/invitations`, {
    headers: authHeaders(accessToken),
  });
}

export function createWorkspaceInvitation(
  accessToken: string,
  workspaceId: string,
  payload: { email: string; role: WorkspaceInvitationRole },
): Promise<WorkspaceInvitation> {
  return request<WorkspaceInvitation>(`/workspaces/${workspaceId}/invitations`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export function revokeWorkspaceInvitation(
  accessToken: string,
  workspaceId: string,
  invitationId: string,
): Promise<WorkspaceInvitation> {
  return request<WorkspaceInvitation>(
    `/workspaces/${workspaceId}/invitations/${invitationId}`,
    {
      method: "DELETE",
      headers: authHeaders(accessToken),
    },
  );
}

export function getWorkspaceInvitation(
  invitationToken: string,
): Promise<WorkspaceInvitationPublic> {
  return request<WorkspaceInvitationPublic>(`/workspace-invitations/${invitationToken}`);
}

export function acceptWorkspaceInvitation(
  accessToken: string,
  invitationToken: string,
): Promise<WorkspaceInvitationAcceptResponse> {
  return request<WorkspaceInvitationAcceptResponse>(
    `/workspace-invitations/${invitationToken}/accept`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
    },
  );
}

export function getProviderCapabilities(): Promise<ProviderCapabilities> {
  return request<ProviderCapabilities>("/capabilities/providers");
}

export function listLlmProviderConnections(
  accessToken: string,
  workspaceId: string,
): Promise<LlmProviderConnection[]> {
  return request<LlmProviderConnection[]>(`/workspaces/${workspaceId}/llm-providers`, {
    headers: authHeaders(accessToken),
  });
}

export function createLlmProviderConnection(
  accessToken: string,
  workspaceId: string,
  payload: {
    name: string;
    provider_type: LlmProviderType;
    api_key: string;
    base_url?: string | null;
    default_model: string;
  },
): Promise<LlmProviderConnection> {
  return request<LlmProviderConnection>(`/workspaces/${workspaceId}/llm-providers`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export function updateLlmProviderConnection(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  payload: {
    name: string;
    provider_type: LlmProviderType;
    api_key?: string | null;
    base_url?: string | null;
    default_model: string;
  },
): Promise<LlmProviderConnection> {
  return request<LlmProviderConnection>(
    `/workspaces/${workspaceId}/llm-providers/${connectionId}`,
    {
      method: "PATCH",
      headers: authHeaders(accessToken),
      body: JSON.stringify(payload),
    },
  );
}

export function testLlmProviderConnection(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
): Promise<ConnectionTestResponse> {
  return request<ConnectionTestResponse>(
    `/workspaces/${workspaceId}/llm-providers/${connectionId}/test`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
    },
  );
}

export function deleteLlmProviderConnection(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/llm-providers/${connectionId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function listDatabaseConnections(
  accessToken: string,
  workspaceId: string,
): Promise<DatabaseConnection[]> {
  return request<DatabaseConnection[]>(`/workspaces/${workspaceId}/database-connections`, {
    headers: authHeaders(accessToken),
  });
}

export function createDatabaseConnection(
  accessToken: string,
  workspaceId: string,
  payload: {
    name: string;
    provider_type: DatabaseProviderType;
    database_name: string;
    host?: string | null;
    port?: number | null;
    username?: string | null;
    password?: string | null;
    ssl_mode?: string | null;
  },
): Promise<DatabaseConnection> {
  return request<DatabaseConnection>(`/workspaces/${workspaceId}/database-connections`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify({ ...payload, connection_options: {} }),
  });
}

export function updateDatabaseConnection(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  payload: {
    name: string;
    provider_type: DatabaseProviderType;
    database_name: string;
    host?: string | null;
    port?: number | null;
    username?: string | null;
    password?: string | null;
    ssl_mode?: string | null;
  },
): Promise<DatabaseConnection> {
  return request<DatabaseConnection>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}`,
    {
      method: "PATCH",
      headers: authHeaders(accessToken),
      body: JSON.stringify({ ...payload, connection_options: {} }),
    },
  );
}

export function testDatabaseConnection(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
): Promise<ConnectionTestResponse> {
  return request<ConnectionTestResponse>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/test`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
    },
  );
}

export function deleteDatabaseConnection(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/database-connections/${connectionId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function getDatabaseConnectionAccess(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
): Promise<DatabaseConnectionAccess> {
  return request<DatabaseConnectionAccess>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/access`,
    {
      headers: authHeaders(accessToken),
    },
  );
}

export function updateDatabaseConnectionAccess(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  accessRestricted: boolean,
): Promise<DatabaseConnectionAccess> {
  return request<DatabaseConnectionAccess>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/access`,
    {
      method: "PUT",
      headers: authHeaders(accessToken),
      body: JSON.stringify({ access_restricted: accessRestricted }),
    },
  );
}

export function grantDatabaseConnectionAccess(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  userId: string,
): Promise<DatabaseConnectionAccess> {
  return request<DatabaseConnectionAccess>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/access/grants`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
      body: JSON.stringify({ user_id: userId }),
    },
  );
}

export function revokeDatabaseConnectionAccess(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  userId: string,
): Promise<DatabaseConnectionAccess> {
  return request<DatabaseConnectionAccess>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/access/grants/${userId}`,
    {
      method: "DELETE",
      headers: authHeaders(accessToken),
    },
  );
}

export function listDataAccessPolicyRules(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
): Promise<DataAccessPolicyRules> {
  return request<DataAccessPolicyRules>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/policy-rules`,
    {
      headers: authHeaders(accessToken),
    },
  );
}

export function createDataAccessPolicyRule(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  payload: {
    rule_type: DataAccessPolicyRuleType;
    table_name: string;
    column_name?: string;
  },
): Promise<DataAccessPolicyRules> {
  return request<DataAccessPolicyRules>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/policy-rules`,
    {
      method: "POST",
      headers: authHeaders(accessToken),
      body: JSON.stringify(payload),
    },
  );
}

export function deleteDataAccessPolicyRule(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  ruleId: string,
): Promise<DataAccessPolicyRules> {
  return request<DataAccessPolicyRules>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/policy-rules/${ruleId}`,
    {
      method: "DELETE",
      headers: authHeaders(accessToken),
    },
  );
}

export function discoverDatabaseSchema(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  options: { refresh?: boolean; cacheOnly?: boolean } = {},
): Promise<DatabaseSchemaMetadata> {
  const params = new URLSearchParams();
  if (options.refresh) {
    params.set("refresh", "true");
  }
  if (options.cacheOnly) {
    params.set("cache_only", "true");
  }
  const queryString = params.toString();
  return request<DatabaseSchemaMetadata>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/schema${
      queryString ? `?${queryString}` : ""
    }`,
    {
      headers: authHeaders(accessToken),
    },
  );
}

export function discoverDatabaseRoutines(
  accessToken: string,
  workspaceId: string,
  connectionId: string,
  options: { refresh?: boolean; cacheOnly?: boolean } = {},
): Promise<DatabaseRoutinesMetadata> {
  const params = new URLSearchParams();
  if (options.refresh) {
    params.set("refresh", "true");
  }
  if (options.cacheOnly) {
    params.set("cache_only", "true");
  }
  const queryString = params.toString();
  return request<DatabaseRoutinesMetadata>(
    `/workspaces/${workspaceId}/database-connections/${connectionId}/routines${
      queryString ? `?${queryString}` : ""
    }`,
    {
      headers: authHeaders(accessToken),
    },
  );
}

export function listSavedReports(accessToken: string, workspaceId: string): Promise<SavedReport[]> {
  return request<SavedReport[]>(`/workspaces/${workspaceId}/saved-reports`, {
    headers: authHeaders(accessToken),
  });
}

export function createSavedReport(
  accessToken: string,
  workspaceId: string,
  payload: SavedReportCreatePayload,
): Promise<SavedReport> {
  return request<SavedReport>(`/workspaces/${workspaceId}/saved-reports`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export function runSavedReport(
  accessToken: string,
  workspaceId: string,
  reportId: string,
): Promise<SavedReportRunResult> {
  return request<SavedReportRunResult>(
    `/workspaces/${workspaceId}/saved-reports/${reportId}/run`,
    { method: "POST", headers: authHeaders(accessToken) },
  );
}

export function deleteSavedReport(
  accessToken: string,
  workspaceId: string,
  reportId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/saved-reports/${reportId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function listReportSchedules(
  accessToken: string,
  workspaceId: string,
): Promise<ReportSchedule[]> {
  return request<ReportSchedule[]>(`/workspaces/${workspaceId}/report-schedules`, {
    headers: authHeaders(accessToken),
  });
}

export function createReportSchedule(
  accessToken: string,
  workspaceId: string,
  payload: ReportScheduleCreatePayload,
): Promise<ReportSchedule> {
  return request<ReportSchedule>(`/workspaces/${workspaceId}/report-schedules`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export function updateReportSchedule(
  accessToken: string,
  workspaceId: string,
  scheduleId: string,
  isActive: boolean,
): Promise<ReportSchedule> {
  return request<ReportSchedule>(`/workspaces/${workspaceId}/report-schedules/${scheduleId}`, {
    method: "PATCH",
    headers: authHeaders(accessToken),
    body: JSON.stringify({ is_active: isActive }),
  });
}

export function deleteReportSchedule(
  accessToken: string,
  workspaceId: string,
  scheduleId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/report-schedules/${scheduleId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function listDashboards(accessToken: string, workspaceId: string): Promise<Dashboard[]> {
  return request<Dashboard[]>(`/workspaces/${workspaceId}/dashboards`, {
    headers: authHeaders(accessToken),
  });
}

export function createDashboard(
  accessToken: string,
  workspaceId: string,
  payload: DashboardCreatePayload,
): Promise<Dashboard> {
  return request<Dashboard>(`/workspaces/${workspaceId}/dashboards`, {
    method: "POST",
    headers: authHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export function updateDashboard(
  accessToken: string,
  workspaceId: string,
  dashboardId: string,
  payload: DashboardUpdatePayload,
): Promise<Dashboard> {
  return request<Dashboard>(`/workspaces/${workspaceId}/dashboards/${dashboardId}`, {
    method: "PATCH",
    headers: authHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export function deleteDashboard(
  accessToken: string,
  workspaceId: string,
  dashboardId: string,
): Promise<void> {
  return request<void>(`/workspaces/${workspaceId}/dashboards/${dashboardId}`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

// --- Platform admin console (all under /platform; read = admin|auditor,
// mutate = admin only). Query strings are built by lib/platformAdmin helpers. ---

export function getPlatformOverview(accessToken: string): Promise<PlatformOverview> {
  return request<PlatformOverview>("/platform/overview", {
    headers: authHeaders(accessToken),
  });
}

export function listPlatformUsers(
  accessToken: string,
  queryString = "",
): Promise<PlatformUserList> {
  return request<PlatformUserList>(`/platform/users${queryString}`, {
    headers: authHeaders(accessToken),
  });
}

export function getPlatformUser(
  accessToken: string,
  userId: string,
): Promise<PlatformUserDetail> {
  return request<PlatformUserDetail>(`/platform/users/${userId}`, {
    headers: authHeaders(accessToken),
  });
}

export function listPlatformAuditEvents(
  accessToken: string,
  queryString = "",
): Promise<PlatformAuditEventList> {
  return request<PlatformAuditEventList>(`/platform/audit-events${queryString}`, {
    headers: authHeaders(accessToken),
  });
}

export function deactivatePlatformUser(
  accessToken: string,
  userId: string,
): Promise<PlatformUserSummary> {
  return request<PlatformUserSummary>(`/platform/users/${userId}/deactivate`, {
    method: "POST",
    headers: authHeaders(accessToken),
  });
}

export function reactivatePlatformUser(
  accessToken: string,
  userId: string,
): Promise<PlatformUserSummary> {
  return request<PlatformUserSummary>(`/platform/users/${userId}/reactivate`, {
    method: "POST",
    headers: authHeaders(accessToken),
  });
}

export function grantPlatformAuditor(
  accessToken: string,
  userId: string,
): Promise<PlatformUserSummary> {
  return request<PlatformUserSummary>(`/platform/users/${userId}/auditor-role`, {
    method: "POST",
    headers: authHeaders(accessToken),
  });
}

export function revokePlatformAuditor(
  accessToken: string,
  userId: string,
): Promise<PlatformUserSummary> {
  return request<PlatformUserSummary>(`/platform/users/${userId}/auditor-role`, {
    method: "DELETE",
    headers: authHeaders(accessToken),
  });
}

export function removePlatformWorkspaceMember(
  accessToken: string,
  workspaceId: string,
  userId: string,
): Promise<PlatformMembershipRemoved> {
  return request<PlatformMembershipRemoved>(
    `/platform/workspaces/${workspaceId}/members/${userId}`,
    {
      method: "DELETE",
      headers: authHeaders(accessToken),
    },
  );
}
