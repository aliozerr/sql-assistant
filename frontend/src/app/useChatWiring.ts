import { FormEvent, useEffect, useRef, useState } from "react";

import {
  ApiError,
  askChatQuestionStream,
  clearChatMessages,
  createChatSession,
  deleteChatSession,
  listChatMessages,
  listChatSessions,
  rerunChatMessageSql,
  sendProductSignal,
  upsertChatMessageFeedback,
} from "../lib/api";
import { getChatFeedbackReason } from "../lib/chatFeedback";
import type { ProductSignalRequestBody } from "../lib/productSignal";
import type {
  ChatMessage,
  ChatMessageFeedbackRating,
  ChatSession,
  DatabaseConnection,
  LlmProviderConnection,
  Workspace,
} from "../types";
import type {
  ChatConnectionSelection,
  ConfirmFn,
  RefreshAuditLogs,
  RefreshQueryMemoryCandidates,
  WithAuthenticatedSession,
} from "./deps";

type UseChatWiringOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  accessToken: string;
  activeSection: string;
  refreshAuditLogs: RefreshAuditLogs;
  refreshQueryMemoryCandidates: RefreshQueryMemoryCandidates;
  isCurrentWorkspace: (workspaceId: string) => boolean;
  confirm: ConfirmFn;
  llmConnections: LlmProviderConnection[];
  databaseConnections: DatabaseConnection[];
};

export function useChatWiring(options: UseChatWiringOptions) {
  const {
    withAuthenticatedSession,
    selectedWorkspace,
    accessToken,
    activeSection,
    refreshAuditLogs,
    refreshQueryMemoryCandidates,
    isCurrentWorkspace,
    confirm,
    llmConnections,
    databaseConnections,
  } = options;

  const selectedChatSessionIdRef = useRef<string | null>(null);
  // Abort controllers for in-flight chat streams, keyed by chat session id, so a
  // workspace switch, a delete of the streaming session, or logout can tear the
  // request down instead of leaving it running and writing into state.
  const abortControllersRef = useRef<Map<string, AbortController>>(new Map());
  const [chatSessions, setChatSessions] = useState<ChatSession[]>([]);
  const [selectedChatSession, setSelectedChatSession] = useState<ChatSession | null>(null);
  const [chatSessionTitle, setChatSessionTitle] = useState("");
  const [chatSessionError, setChatSessionError] = useState<string | null>(null);
  const [isLoadingChatSessions, setIsLoadingChatSessions] = useState(false);
  const [isCreatingChatSession, setIsCreatingChatSession] = useState(false);
  const [deletingChatSessionIds, setDeletingChatSessionIds] = useState<string[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatMessageDraft, setChatMessageDraft] = useState("");
  const [chatMessageError, setChatMessageError] = useState<string | null>(null);
  const [isLoadingChatMessages, setIsLoadingChatMessages] = useState(false);
  // In-flight chat requests keyed by chat session id → current pipeline phase
  // (null until the first phase arrives). Tracking this per session lets the user
  // run questions in several chats at once without one request blocking — or
  // bleeding its "thinking" state into — the others.
  const [chatThinkingPhaseBySession, setChatThinkingPhaseBySession] = useState<
    Record<string, string | null>
  >({});
  const [isClearingChatMessages, setIsClearingChatMessages] = useState(false);
  const [feedbackingChatMessageIds, setFeedbackingChatMessageIds] = useState<string[]>([]);
  // Each chat keeps its own LLM/database choice so switching chats doesn't carry
  // (or overwrite) another chat's selection. Sessions without an entry fall back
  // to the first available connection.
  const [chatConnectionSelectionBySession, setChatConnectionSelectionBySession] = useState<
    Record<string, ChatConnectionSelection>
  >({});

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
  const currentChatConnectionSelection =
    selectedChatSession !== null
      ? chatConnectionSelectionBySession[selectedChatSession.id]
      : undefined;
  const selectedChatLlmConnection =
    llmConnections.find(
      (connection) => connection.id === currentChatConnectionSelection?.llmConnectionId,
    ) ??
    llmConnections[0] ??
    null;
  const selectedChatDatabaseConnection =
    databaseConnections.find(
      (connection) => connection.id === currentChatConnectionSelection?.databaseConnectionId,
    ) ??
    databaseConnections[0] ??
    null;

  const selectedChatSessionId = selectedChatSession?.id ?? null;
  // Derive the current chat's in-flight state from the per-session map so the
  // thinking indicator and the disabled "Sending" state only apply to the chat
  // actually being viewed.
  const isCreatingChatMessage =
    selectedChatSessionId !== null && selectedChatSessionId in chatThinkingPhaseBySession;
  const chatThinkingPhase =
    selectedChatSessionId !== null
      ? (chatThinkingPhaseBySession[selectedChatSessionId] ?? null)
      : null;

  useEffect(() => {
    selectedChatSessionIdRef.current = selectedChatSessionId;
  }, [selectedChatSessionId]);

  function isCurrentChatSession(workspaceId: string, chatSessionId: string): boolean {
    return isCurrentWorkspace(workspaceId) && selectedChatSessionIdRef.current === chatSessionId;
  }

  // Abort the in-flight stream for one chat session (if any) and forget its
  // controller. Late chunks from the aborted request are ignored downstream.
  function abortChatStream(chatSessionId: string): void {
    const controller = abortControllersRef.current.get(chatSessionId);
    if (controller !== undefined) {
      controller.abort();
      abortControllersRef.current.delete(chatSessionId);
    }
  }

  // Abort every in-flight stream — used on a workspace switch and on unmount
  // (logout), where no session survives to keep streaming into.
  function abortAllChatStreams(): void {
    abortControllersRef.current.forEach((controller) => controller.abort());
    abortControllersRef.current.clear();
  }

  // Logout unmounts the dashboard; tear down any streams still running so they
  // stop writing into state after the user has signed out.
  useEffect(() => {
    return () => {
      abortAllChatStreams();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function updateCurrentChatConnectionSelection(partial: Partial<ChatConnectionSelection>): void {
    const chatSessionId = selectedChatSession?.id;
    if (chatSessionId === undefined) {
      return;
    }
    setChatConnectionSelectionBySession((current) => {
      const existing = current[chatSessionId] ?? {
        llmConnectionId: selectedChatLlmConnection?.id ?? "",
        databaseConnectionId: selectedChatDatabaseConnection?.id ?? "",
      };
      return { ...current, [chatSessionId]: { ...existing, ...partial } };
    });
  }

  // Restore a chat's selection from the connections its messages last used, so an
  // existing chat shows its own model/database (e.g. after a reload) instead of
  // the default — unless the user already picked connections for it this session.
  function seedChatConnectionSelectionFromHistory(
    chatSessionId: string,
    messages: ChatMessage[],
  ): void {
    setChatConnectionSelectionBySession((current) => {
      if (chatSessionId in current) {
        return current;
      }
      const lastUsed = [...messages]
        .reverse()
        .find(
          (message) =>
            typeof message.metadata.llm_provider_connection_id === "string" ||
            typeof message.metadata.database_connection_id === "string",
        );
      if (lastUsed === undefined) {
        return current;
      }
      const llmId = lastUsed.metadata.llm_provider_connection_id;
      const databaseId = lastUsed.metadata.database_connection_id;
      return {
        ...current,
        [chatSessionId]: {
          llmConnectionId: typeof llmId === "string" ? llmId : "",
          databaseConnectionId: typeof databaseId === "string" ? databaseId : "",
        },
      };
    });
  }

  function markChatSessionActive(chatSessionId: string, updatedAt: string): void {
    setChatSessions((currentSessions) =>
      currentSessions
        .map((chatSession) =>
          chatSession.id === chatSessionId
            ? { ...chatSession, updated_at: updatedAt }
            : chatSession,
        )
        .sort((left, right) => Date.parse(right.updated_at) - Date.parse(left.updated_at)),
    );
    setSelectedChatSession((currentSession) =>
      currentSession?.id === chatSessionId
        ? { ...currentSession, updated_at: updatedAt }
        : currentSession,
    );
  }

  useEffect(() => {
    let isMounted = true;

    async function loadChatSessions(workspace: Workspace) {
      setChatSessionError(null);
      setIsLoadingChatSessions(true);

      try {
        const sessions = await withAuthenticatedSession((token) =>
          listChatSessions(token, workspace.id),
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
      setChatMessages([]);
      setChatMessageDraft("");
      setChatMessageError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadChatSessions(selectedWorkspace);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accessToken, selectedWorkspace]);

  useEffect(() => {
    let isMounted = true;

    async function loadChatMessages(workspace: Workspace, chatSession: ChatSession) {
      setChatMessageError(null);
      setChatMessages([]);
      setChatMessageDraft("");
      setIsLoadingChatMessages(true);

      try {
        const messages = await withAuthenticatedSession((token) =>
          listChatMessages(token, workspace.id, chatSession.id),
        );
        if (!isMounted) {
          return;
        }
        setChatMessages(messages);
        seedChatConnectionSelectionFromHistory(chatSession.id, messages);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setChatMessageError(
          error instanceof ApiError ? error.message : "Could not load chat messages.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingChatMessages(false);
        }
      }
    }

    if (selectedWorkspace === null || selectedChatSession === null) {
      setChatMessages([]);
      setChatMessageDraft("");
      setChatMessageError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadChatMessages(selectedWorkspace, selectedChatSession);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accessToken, selectedChatSession, selectedWorkspace]);

  async function handleCreateChatSession(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (selectedWorkspace === null) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setChatSessionError(null);
    setIsCreatingChatSession(true);

    try {
      const session = await withAuthenticatedSession((token) =>
        createChatSession(token, workspaceAtSubmit.id, chatSessionTitle.trim() || null),
      );
      // A slow create from a workspace the user has since left must not seed its
      // session into (and select it within) the newly selected workspace.
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setChatSessions((currentSessions) => [session, ...currentSessions]);
      setSelectedChatSession(session);
      setChatMessages([]);
      setChatSessionTitle("");
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setChatSessionError(
        error instanceof ApiError ? error.message : "Could not create chat session.",
      );
    } finally {
      if (isCurrentWorkspace(workspaceAtSubmit.id)) {
        setIsCreatingChatSession(false);
      }
    }
  }

  async function handleDeleteChatSession(chatSession: ChatSession): Promise<void> {
    if (selectedWorkspace === null) {
      return;
    }

    const confirmed = await confirm({
      title: "Delete chat",
      message: `Delete chat "${chatSession.title}"? This cannot be undone.`,
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setChatSessionError(null);
    setDeletingChatSessionIds((currentIds) => [...currentIds, chatSession.id]);

    try {
      await withAuthenticatedSession((token) =>
        deleteChatSession(token, workspaceAtSubmit.id, chatSession.id),
      );
      // If the user switched workspace while the delete was in flight, applying
      // this session-list edit would corrupt the new workspace's list.
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      // The deleted session may still be streaming a reply; abort it so it stops
      // writing into state for a chat that no longer exists.
      abortChatStream(chatSession.id);
      setChatSessions((currentSessions) => {
        const nextSessions = currentSessions.filter((session) => session.id !== chatSession.id);
        setSelectedChatSession((currentSession) =>
          currentSession?.id === chatSession.id ? nextSessions[0] ?? null : currentSession,
        );
        return nextSessions;
      });
      setChatMessages([]);
      // Drop this chat's per-session state so the maps don't grow unbounded.
      setChatConnectionSelectionBySession((current) => {
        if (!(chatSession.id in current)) {
          return current;
        }
        const next = { ...current };
        delete next[chatSession.id];
        return next;
      });
      setChatThinkingPhaseBySession((current) => {
        if (!(chatSession.id in current)) {
          return current;
        }
        const next = { ...current };
        delete next[chatSession.id];
        return next;
      });
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setChatSessionError(
        error instanceof ApiError ? error.message : "Could not delete chat session.",
      );
    } finally {
      setDeletingChatSessionIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== chatSession.id),
      );
    }
  }

  async function handleClearChatMessages(): Promise<void> {
    if (selectedWorkspace === null || selectedChatSession === null || chatMessages.length === 0) {
      return;
    }

    const confirmed = await confirm({
      title: "Clear messages",
      message: `Clear all messages in "${selectedChatSession.title}"?`,
      confirmLabel: "Clear",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;
    const chatSessionAtSubmit = selectedChatSession;

    setChatMessageError(null);
    setIsClearingChatMessages(true);

    try {
      await withAuthenticatedSession((token) =>
        clearChatMessages(token, workspaceAtSubmit.id, chatSessionAtSubmit.id),
      );
      // Only clear the view if the same chat is still open; otherwise a slow
      // clear would wipe whatever chat the user has since switched to.
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessages([]);
      setChatMessageDraft("");
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessageError(
        error instanceof ApiError ? error.message : "Could not clear chat messages.",
      );
    } finally {
      if (isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        setIsClearingChatMessages(false);
      }
    }
  }

  async function handleCreateChatMessage(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (
      selectedWorkspace === null ||
      selectedChatSession === null ||
      selectedChatLlmConnection === null ||
      selectedChatDatabaseConnection === null ||
      !isChatReady
    ) {
      return;
    }

    const content = chatMessageDraft.trim();
    if (!content) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;
    const chatSessionAtSubmit = selectedChatSession;
    const chatSessionIdAtSubmit = chatSessionAtSubmit.id;
    // One controller per submit; registering it lets a workspace switch, a
    // delete of this session, or logout abort this specific stream.
    const abortController = new AbortController();
    abortChatStream(chatSessionIdAtSubmit);
    abortControllersRef.current.set(chatSessionIdAtSubmit, abortController);

    setChatMessageError(null);
    // Register this chat as in-flight (phase null until the first event). Other
    // chats keep their own state, so concurrent questions don't block each other.
    setChatThinkingPhaseBySession((current) => ({
      ...current,
      [chatSessionIdAtSubmit]: null,
    }));

    try {
      const response = await withAuthenticatedSession((token) =>
        askChatQuestionStream(
          token,
          workspaceAtSubmit.id,
          chatSessionAtSubmit.id,
          {
            question: content,
            llm_provider_connection_id: selectedChatLlmConnection.id,
            database_connection_id: selectedChatDatabaseConnection.id,
          },
          (phase) => {
            // A late phase from an aborted stream must never revive state.
            if (abortController.signal.aborted) {
              return;
            }
            setChatThinkingPhaseBySession((current) =>
              chatSessionIdAtSubmit in current
                ? { ...current, [chatSessionIdAtSubmit]: phase }
                : current,
            );
          },
          abortController.signal,
        ),
      );
      if (abortController.signal.aborted || !isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessages((currentMessages) => [
        ...currentMessages,
        response.user_message,
        response.assistant_message,
      ]);
      markChatSessionActive(chatSessionAtSubmit.id, response.assistant_message.updated_at);
      setChatMessageDraft("");
      await refreshAuditLogs(workspaceAtSubmit);
      if (activeSection === "memory") {
        await refreshQueryMemoryCandidates(workspaceAtSubmit);
      }
    } catch (error) {
      // An aborted stream (workspace switch, session delete, logout) is an
      // intentional teardown, not a failure — drop it without surfacing an error.
      if (abortController.signal.aborted || !isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessageError(
        error instanceof ApiError ? error.message : "Could not ask the assistant.",
      );
    } finally {
      // Drop the controller only if a newer submit for this session has not
      // already replaced it.
      if (abortControllersRef.current.get(chatSessionIdAtSubmit) === abortController) {
        abortControllersRef.current.delete(chatSessionIdAtSubmit);
      }
      setChatThinkingPhaseBySession((current) => {
        if (!(chatSessionIdAtSubmit in current)) {
          return current;
        }
        const next = { ...current };
        delete next[chatSessionIdAtSubmit];
        return next;
      });
    }
  }

  async function handleChatMessageFeedback(
    message: ChatMessage,
    rating: ChatMessageFeedbackRating,
  ): Promise<void> {
    if (selectedWorkspace === null || selectedChatSession === null || message.role !== "assistant") {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;
    const chatSessionAtSubmit = selectedChatSession;

    setChatMessageError(null);
    setFeedbackingChatMessageIds((currentIds) => [...currentIds, message.id]);

    try {
      const feedback = await withAuthenticatedSession((token) =>
        upsertChatMessageFeedback(
          token,
          selectedWorkspace.id,
          selectedChatSession.id,
          message.id,
          {
            rating,
            reason: getChatFeedbackReason(rating),
          },
        ),
      );
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessages((currentMessages) =>
        currentMessages.map((currentMessage) =>
          currentMessage.id === message.id
            ? {
                ...currentMessage,
                metadata: {
                  ...currentMessage.metadata,
                  user_feedback: {
                    feedback_id: feedback.id,
                    rating: feedback.rating,
                    reason: feedback.reason,
                  },
                },
              }
            : currentMessage,
        ),
      );
      markChatSessionActive(chatSessionAtSubmit.id, feedback.updated_at);
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        return;
      }
      setChatMessageError(
        error instanceof ApiError ? error.message : "Could not record feedback.",
      );
    } finally {
      setFeedbackingChatMessageIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== message.id),
      );
    }
  }

  // Returns null on success or the error text the inline SQL editor should show
  // (validation and safety rejections come back from the API as 400 details).
  async function handleRerunChatMessageSql(
    message: ChatMessage,
    sql: string,
  ): Promise<string | null> {
    if (selectedWorkspace === null || selectedChatSession === null || message.role !== "assistant") {
      return "Select a chat session before running edited SQL.";
    }
    const workspaceAtSubmit = selectedWorkspace;
    const chatSessionAtSubmit = selectedChatSession;

    try {
      const response = await withAuthenticatedSession((token) =>
        rerunChatMessageSql(token, workspaceAtSubmit.id, chatSessionAtSubmit.id, message.id, {
          sql,
        }),
      );
      if (isCurrentChatSession(workspaceAtSubmit.id, chatSessionAtSubmit.id)) {
        setChatMessages((currentMessages) => [...currentMessages, response.assistant_message]);
        markChatSessionActive(chatSessionAtSubmit.id, response.assistant_message.updated_at);
        await refreshAuditLogs(workspaceAtSubmit);
      }
      return null;
    } catch (error) {
      return error instanceof ApiError ? error.message : "Could not run the edited SQL.";
    }
  }

  // Fire-and-forget product-signal ingest wired to the frontend-safe types.
  // The call is intentionally silent on failure (network blip, workspace with
  // telemetry disabled, etc.) so a follow-up click or a chart toggle never
  // surfaces an error to the user or blocks the next chat turn.
  function handleRecordProductSignal(body: ProductSignalRequestBody): void {
    if (selectedWorkspace === null) {
      return;
    }
    const workspaceAtCall = selectedWorkspace;
    void withAuthenticatedSession((token) =>
      sendProductSignal(token, workspaceAtCall.id, body),
    ).catch(() => undefined);
  }

  function resetForWorkspaceChange(): void {
    // Tear down every in-flight stream first: they belong to the workspace being
    // left and must not write into the incoming workspace's state.
    abortAllChatStreams();
    setChatThinkingPhaseBySession({});
    setChatSessions([]);
    setSelectedChatSession(null);
    setChatSessionTitle("");
    setChatSessionError(null);
    setIsLoadingChatSessions(false);
    setIsCreatingChatSession(false);
    setDeletingChatSessionIds([]);
    setChatMessages([]);
    setChatMessageDraft("");
    setChatMessageError(null);
    setIsLoadingChatMessages(false);
    setIsClearingChatMessages(false);
    setFeedbackingChatMessageIds([]);
    setChatConnectionSelectionBySession({});
  }

  return {
    chatSessions,
    selectedChatSession,
    setSelectedChatSession,
    selectedChatSessionId,
    chatSessionTitle,
    setChatSessionTitle,
    chatSessionError,
    isLoadingChatSessions,
    isCreatingChatSession,
    deletingChatSessionIds,
    chatMessages,
    chatMessageDraft,
    setChatMessageDraft,
    chatMessageError,
    setChatMessageError,
    isLoadingChatMessages,
    isClearingChatMessages,
    feedbackingChatMessageIds,
    chatSetupRequirements,
    isChatReady,
    selectedChatLlmConnection,
    selectedChatDatabaseConnection,
    isCreatingChatMessage,
    chatThinkingPhase,
    updateCurrentChatConnectionSelection,
    handleCreateChatSession,
    handleDeleteChatSession,
    handleClearChatMessages,
    handleCreateChatMessage,
    handleChatMessageFeedback,
    handleRerunChatMessageSql,
    handleRecordProductSignal,
    resetForWorkspaceChange,
  };
}

export type ChatWiringModel = ReturnType<typeof useChatWiring>;
