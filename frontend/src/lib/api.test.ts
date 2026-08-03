import { afterEach, describe, expect, it, vi } from "vitest";

import {
  askChatQuestion,
  acceptWorkspaceInvitation,
  authHeaders,
  buildApiUrl,
  clearChatMessages,
  createChatMessage,
  createChatSession,
  createDatabaseConnection,
  createLlmProviderConnection,
  createWorkspaceInvitation,
  deleteChatSession,
  deleteDatabaseConnection,
  deleteLlmProviderConnection,
  deleteWorkspace,
  discoverDatabaseRoutines,
  discoverDatabaseSchema,
  extractApiErrorMessage,
  getApiErrorMessage,
  getChatSession,
  getWorkspaceMetricsSummary,
  getWorkspaceOperationalStatus,
  getWorkspaceInvitation,
  listChatMessages,
  listChatSessions,
  listQueryMemoryCandidates,
  listWorkspaceAuditLogs,
  listWorkspaceInvitations,
  listWorkspaceMembers,
  refreshAuth,
  removeWorkspaceMember,
  reviewQueryMemoryCandidate,
  resendEmailVerification,
  listWorkspaces,
  revokeWorkspaceInvitation,
  testDatabaseConnection,
  testLlmProviderConnection,
  updateDatabaseConnection,
  updateLlmProviderConnection,
  updateWorkspaceMemberRole,
  updateWorkspaceLlmDataSharing,
  upsertChatMessageFeedback,
  verifyEmail,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("buildApiUrl", () => {
  it("joins base urls and paths with one slash", () => {
    expect(buildApiUrl("/auth/login", "http://localhost:8000/")).toBe(
      "http://localhost:8000/auth/login",
    );
    expect(buildApiUrl("auth/login", "http://localhost:8000")).toBe(
      "http://localhost:8000/auth/login",
    );
  });
});

describe("extractApiErrorMessage", () => {
  it("returns FastAPI detail messages when available", () => {
    expect(extractApiErrorMessage({ detail: "Invalid credentials." })).toBe(
      "Invalid credentials.",
    );
  });

  it("returns structured FastAPI validation messages when available", () => {
    expect(
      extractApiErrorMessage({
        detail: [
          {
            loc: ["body", "password"],
            msg: "String should have at least 1 character",
          },
        ],
      }),
    ).toBe("String should have at least 1 character");
  });

  it("falls back to a generic message for unknown bodies", () => {
    expect(extractApiErrorMessage({ message: "ignored" })).toBe(
      "Request failed. Please try again.",
    );
  });

  it("does not expose object details directly", () => {
    expect(extractApiErrorMessage({ detail: { error: "InternalError" } })).toBe(
      "Request failed. Please try again.",
    );
  });
});

describe("getApiErrorMessage", () => {
  it("uses explicit API details before server fallbacks", () => {
    expect(getApiErrorMessage(500, { detail: "Database unavailable." })).toBe(
      "Database unavailable.",
    );
  });

  it("uses a service hint for generic server errors", () => {
    expect(getApiErrorMessage(500, { message: "ignored" })).toBe(
      "Server error. Check the API and database services.",
    );
  });

  it("keeps the generic fallback for non-server errors", () => {
    expect(getApiErrorMessage(400, { message: "ignored" })).toBe(
      "Request failed. Please try again.",
    );
  });

  it("hides Pydantic 422 field detail behind a generic message", () => {
    const message = getApiErrorMessage(422, {
      detail: [{ loc: ["body", "password"], msg: "String should have at most 4 characters" }],
    });

    expect(message).toBe("Please check your input and try again.");
    expect(message).not.toContain("password");
  });
});

describe("authHeaders", () => {
  it("builds bearer authorization headers", () => {
    expect(authHeaders("token-123")).toEqual({
      Authorization: "Bearer token-123",
    });
  });
});

describe("auth requests", () => {
  it("refreshes auth sessions with a refresh token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ access_token: "new-token" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await refreshAuth();

    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:8000/auth/refresh", {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
      },
    });
  });

  it("verifies email codes", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ access_token: "new-token" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await verifyEmail("ada@example.com", "123456");

    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:8000/auth/verify-email", {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email: "ada@example.com", code: "123456" }),
    });
  });

  it("requests a fresh email verification code", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ sent: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await resendEmailVerification("ada@example.com");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/auth/verify-email/resend",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ email: "ada@example.com" }),
      },
    );
  });
});

describe("workspace and connection requests", () => {
  it("lists workspaces with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listWorkspaces("token-123");

    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:8000/workspaces", {
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer token-123",
      },
    });
  });

  it("updates all LLM data-sharing settings with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "workspace-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await updateWorkspaceLlmDataSharing("token-123", "workspace-1", {
      llm_schema_sample_sharing_enabled: true,
      llm_result_sharing_enabled: false,
      query_memory_embedding_sharing_enabled: true,
    });

    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:8000/workspaces/workspace-1", {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer token-123",
      },
      body: JSON.stringify({
        llm_schema_sample_sharing_enabled: true,
        llm_result_sharing_enabled: false,
        query_memory_embedding_sharing_enabled: true,
      }),
    });
  });

  it("lists workspace audit logs with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listWorkspaceAuditLogs("token-123", "workspace-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/audit-logs",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("gets workspace metrics summary with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ workspace_id: "workspace-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getWorkspaceMetricsSummary("token-123", "workspace-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/metrics/summary",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("gets workspace operational status with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ workspace_id: "workspace-1", maintenance_runs: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getWorkspaceOperationalStatus("token-123", "workspace-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/operations/status",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("lists workspace members with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listWorkspaceMembers("token-123", "workspace-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/members",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("updates workspace member roles with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "membership-1", role: "admin" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await updateWorkspaceMemberRole("token-123", "workspace-1", "membership-1", "admin");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/members/membership-1",
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({ role: "admin" }),
      },
    );
  });

  it("removes workspace members with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await removeWorkspaceMember("token-123", "workspace-1", "membership-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/members/membership-1",
      {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("lists workspace invitations with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listWorkspaceInvitations("token-123", "workspace-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/invitations",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("creates workspace invitations with selected roles", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "invitation-1" }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await createWorkspaceInvitation("token-123", "workspace-1", {
      email: "ada@example.com",
      role: "admin",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/invitations",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({ email: "ada@example.com", role: "admin" }),
      },
    );
  });

  it("revokes workspace invitations with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "invitation-1", status: "revoked" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await revokeWorkspaceInvitation("token-123", "workspace-1", "invitation-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/invitations/invitation-1",
      {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("loads public workspace invitation details", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ workspace_name: "Acme" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getWorkspaceInvitation("invite-token");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspace-invitations/invite-token",
      {
        headers: {
          "Content-Type": "application/json",
        },
      },
    );
  });

  it("accepts workspace invitations with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ workspace: { id: "workspace-1" } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await acceptWorkspaceInvitation("token-123", "invite-token");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspace-invitations/invite-token/accept",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("lists chat sessions with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listChatSessions("token-123", "workspace-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("creates chat sessions with nullable titles", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "session-1" }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await createChatSession("token-123", "workspace-1", null);

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({ title: null }),
      },
    );
  });

  it("gets one chat session with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "session-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getChatSession("token-123", "workspace-1", "session-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions/session-1",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("deletes chat sessions with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(null, {
        status: 204,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await deleteChatSession("token-123", "workspace-1", "session-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions/session-1",
      {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("lists chat messages with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listChatMessages("token-123", "workspace-1", "session-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions/session-1/messages",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("clears chat messages with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(null, {
        status: 204,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await clearChatMessages("token-123", "workspace-1", "session-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions/session-1/messages",
      {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("creates chat messages with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "message-1" }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await createChatMessage("token-123", "workspace-1", "session-1", "Show revenue");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions/session-1/messages",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({ content: "Show revenue" }),
      },
    );
  });

  it("asks chat questions with selected provider and database connections", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ user_message: {}, assistant_message: {} }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await askChatQuestion("token-123", "workspace-1", "session-1", {
      question: "Show revenue",
      llm_provider_connection_id: "llm-1",
      database_connection_id: "db-1",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions/session-1/ask",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({
          question: "Show revenue",
          llm_provider_connection_id: "llm-1",
          database_connection_id: "db-1",
        }),
      },
    );
  });

  it("upserts chat message feedback", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "feedback-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await upsertChatMessageFeedback("token-123", "workspace-1", "session-1", "message-1", {
      rating: "positive",
      reason: "correct",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/sessions/session-1/messages/message-1/feedback",
      {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({
          rating: "positive",
          reason: "correct",
          metadata: {},
        }),
      },
    );
  });

  it("lists query memory candidates with filters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listQueryMemoryCandidates("token-123", "workspace-1", {
      database_connection_id: "db-1",
      review_filter: "approval_candidate",
      status: "approved",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/query-memory/candidates?database_connection_id=db-1&status=approved&review_filter=approval_candidate",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("reviews query memory candidates", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "candidate-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await reviewQueryMemoryCandidate("token-123", "workspace-1", "candidate-1", {
      status: "rejected",
      review_note: "Not reusable.",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/query-memory/candidates/candidate-1",
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({
          status: "rejected",
          review_note: "Not reusable.",
        }),
      },
    );
  });

  it("deletes workspaces with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(null, {
        status: 204,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await deleteWorkspace("token-123", "workspace-1");

    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:8000/workspaces/workspace-1", {
      method: "DELETE",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer token-123",
      },
    });
  });

  it("creates LLM provider connections with secret payload fields", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "llm-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await createLlmProviderConnection("token-123", "workspace-1", {
      name: "OpenAI",
      provider_type: "openai",
      api_key: "secret",
      base_url: null,
      default_model: "gpt-4.1",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/llm-providers",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({
          name: "OpenAI",
          provider_type: "openai",
          api_key: "secret",
          base_url: null,
          default_model: "gpt-4.1",
        }),
      },
    );
  });

  it("updates LLM provider connections with optional secret fields", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "llm-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await updateLlmProviderConnection("token-123", "workspace-1", "llm-1", {
      name: "Groq",
      provider_type: "groq",
      api_key: null,
      base_url: null,
      default_model: "llama-3.1",
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/llm-providers/llm-1",
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({
          name: "Groq",
          provider_type: "groq",
          api_key: null,
          base_url: null,
          default_model: "llama-3.1",
        }),
      },
    );
  });

  it("creates database connections with empty connection options", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "db-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await createDatabaseConnection("token-123", "workspace-1", {
      name: "Postgres",
      provider_type: "postgresql",
      database_name: "analytics",
      host: "localhost",
      port: 5432,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/database-connections",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({
          name: "Postgres",
          provider_type: "postgresql",
          database_name: "analytics",
          host: "localhost",
          port: 5432,
          connection_options: {},
        }),
      },
    );
  });

  it("updates database connections with empty connection options", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "db-1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await updateDatabaseConnection("token-123", "workspace-1", "db-1", {
      name: "Northwind",
      provider_type: "sqlite",
      database_name: "docs/northwind.sqlite",
      password: null,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/database-connections/db-1",
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
        body: JSON.stringify({
          name: "Northwind",
          provider_type: "sqlite",
          database_name: "docs/northwind.sqlite",
          password: null,
          connection_options: {},
        }),
      },
    );
  });

  it("tests LLM provider connections with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ is_successful: true, message: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await testLlmProviderConnection("token-123", "workspace-1", "llm-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/llm-providers/llm-1/test",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("deletes LLM provider connections with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(null, {
        status: 204,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await deleteLlmProviderConnection("token-123", "workspace-1", "llm-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/llm-providers/llm-1",
      {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("tests database connections with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ is_successful: false, message: "failed" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await testDatabaseConnection("token-123", "workspace-1", "db-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/database-connections/db-1/test",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("deletes database connections with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(null, {
        status: 204,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await deleteDatabaseConnection("token-123", "workspace-1", "db-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/database-connections/db-1",
      {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("discovers database schema with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ tables: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await discoverDatabaseSchema("token-123", "workspace-1", "db-1");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/database-connections/db-1/schema",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("discovers database schema with cache options", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ tables: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await discoverDatabaseSchema("token-123", "workspace-1", "db-1", {
      refresh: true,
      cacheOnly: true,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/database-connections/db-1/schema?refresh=true&cache_only=true",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });

  it("discovers database routines with bearer auth", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ routines: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await discoverDatabaseRoutines("token-123", "workspace-1", "db-1", {
      refresh: true,
      cacheOnly: true,
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/workspaces/workspace-1/database-connections/db-1/routines?refresh=true&cache_only=true",
      {
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer token-123",
        },
      },
    );
  });
});
