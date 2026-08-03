import {
  BookmarkPlus,
  CheckCircle2,
  Copy,
  CornerDownRight,
  HelpCircle,
  MessageSquareText,
  MinusCircle,
  Pencil,
  Play,
  Plus,
  Send,
  ShieldAlert,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { FormError } from "./FormError";
import { MorphingLoader } from "./MorphingLoader";
import { ResultExportActions } from "./ResultExportActions";
import { ScrollableRegion } from "./ScrollableRegion";
import { resolveChartLocale } from "./lib/chartFormat";
import type { ChartLocale } from "./lib/chartFormat";
import {
  CHAT_WINDOW_SIZE,
  CHAT_WINDOW_STEP,
  windowRecent,
} from "./lib/messageWindow";
import {
  buildChartOverrideSignal,
  buildFollowupChipClickSignal,
} from "./lib/productSignal";
import type { ProductSignalRequestBody } from "./lib/productSignal";
import { formatSqlForDisplay } from "./lib/sqlFormat";
import type {
  ChatMessage,
  ChatMessageFeedbackRating,
  ChatSession,
  DatabaseConnection,
  LlmProviderConnection,
  ResponseLanguage,
} from "./types";

type PipelineBadgeTone = "neutral" | "success" | "warning" | "danger";

type PipelineBadge = {
  label: string;
  detail?: string;
  notes?: string[];
  tone: PipelineBadgeTone;
  value: string;
};

const MAX_DECIMAL_DISPLAY_DIGITS = 4;

// Labels for the real pipeline phases streamed from the backend (see the
// /ask/stream endpoint). The indicator shows the actual current stage.
const ASSISTANT_PHASE_LABELS: Record<string, string> = {
  schema: "Reading schema",
  memory: "Recalling similar queries",
  sql_generation: "Writing SQL",
  clarification: "Asking a clarifying question",
  executing: "Running the query",
  answer: "Writing the answer",
  visualization: "Designing the chart",
  followup_suggestions: "Suggesting follow-ups",
};

// Upper bound mirrored from the backend follow-up suggestion contract.
const MAX_FOLLOWUP_SUGGESTIONS = 3;

const LazyVisualizationChart = lazy(() =>
  import("./ChatVisualizationChart").then((module) => ({
    default: module.VisualizationChart,
  })),
);

// Raw generated SQL carried by an assistant message's metadata; this is the
// text that gets edited and re-run through the backend's read-only gate.
export function getEditableGeneratedSql(metadata: Record<string, unknown>): string | null {
  const sqlGeneration = objectMetadata(metadata, "sql_generation");
  return sqlGeneration ? stringMetadata(sqlGeneration, "sql") : null;
}

// A clarifying question the pipeline returned instead of SQL: it stopped before
// execution and is asking the user to disambiguate. Present only on assistant
// messages whose pipeline status is "needs_clarification"; the user answers by
// typing a normal next message. Also serves as the message classifier — a
// non-null result means "render this as a clarification, not a normal answer".
export function getClarification(
  metadata: Record<string, unknown>,
): ClarificationRequest | null {
  if (stringMetadata(metadata, "query_pipeline_status") !== "needs_clarification") {
    return null;
  }
  const clarification = objectMetadata(metadata, "clarification");
  const question = clarification ? stringMetadata(clarification, "question") : null;
  if (question === null) {
    return null;
  }
  return { question, reason: clarification ? stringMetadata(clarification, "reason") : null };
}

// A data-access-policy denial: the pipeline generated SQL but refused to run
// it because a workspace deny rule (or an unresolvable reference while rules
// exist) blocked the statement. Present only on assistant messages whose
// pipeline status is "policy_denied"; the message content already carries the
// human-readable explanation, and the metadata lists every violation. A
// non-null result means "render this as a blocked state, not a normal answer".
export function getPolicyDenial(
  metadata: Record<string, unknown>,
): PolicyDenial | null {
  if (stringMetadata(metadata, "query_pipeline_status") !== "policy_denied") {
    return null;
  }
  const policy = objectMetadata(metadata, "data_access_policy");
  return { violations: policy ? stringArrayMetadata(policy, "violations") : [] };
}

// Backend-validated follow-up questions carried by an assistant message's
// metadata; only successful ("ok") suggestion stages produce clickable chips.
export function getFollowupSuggestions(metadata: Record<string, unknown>): string[] {
  const followup = objectMetadata(metadata, "followup_suggestions");
  if (!followup || stringMetadata(followup, "status") !== "ok") {
    return [];
  }
  return stringArrayMetadata(followup, "suggestions")
    .map((suggestion) => suggestion.trim())
    .filter((suggestion) => suggestion.length > 0)
    .slice(0, MAX_FOLLOWUP_SUGGESTIONS);
}

function hasGeneratedSql(message: ChatMessage): boolean {
  return getEditableGeneratedSql(message.metadata) !== null;
}

type ClarificationRequest = {
  question: string;
  reason: string | null;
};

type PolicyDenial = {
  violations: string[];
};

type QueryResultPreview = {
  columns: string[];
  durationMs: number | null;
  rowCount: number | null;
  rowLimit: number | null;
  rows: Record<string, unknown>[];
};

type ChartViewMode = "chart" | "table";

type VisualizationEncodingField = {
  field: string;
  type: string;
};

type VisualizationSort = {
  direction: "ascending" | "descending";
  field: string;
};

type VisualizationPlanPreview = {
  chartType: string;
  confidence: number;
  encoding: Record<string, VisualizationEncodingField>;
  limits: Record<string, number>;
  reason: string;
  sort: VisualizationSort | null;
  title: string;
};

type ChatSetupRequirement = {
  isComplete: boolean;
  label: string;
  detail: string;
};

type ChatSessionShellProps = {
  canCreateSession: boolean;
  chatSessionTitle: string;
  chatSessions: ChatSession[];
  chatMessageDraft: string;
  chatMessages: ChatMessage[];
  chatSetupRequirements: ChatSetupRequirement[];
  databaseConnections: DatabaseConnection[];
  deletingChatSessionIds: string[];
  feedbackingChatMessageIds: string[];
  isChatReady: boolean;
  isCreatingChatSession: boolean;
  chatThinkingPhase: string | null;
  isCreatingChatMessage: boolean;
  isLoadingChatMessages: boolean;
  isLoadingChatSessions: boolean;
  isClearingChatMessages: boolean;
  llmConnections: LlmProviderConnection[];
  messageError: string | null;
  onChatMessageDraftChange: (message: string) => void;
  onChatMessageFeedback: (message: ChatMessage, rating: ChatMessageFeedbackRating) => void;
  // Fire-and-forget product-signal ingest for follow-up chips and chart→table
  // overrides. Optional so the shell stays testable without the parent wiring.
  onProductSignal?: (body: ProductSignalRequestBody) => void;
  // Resolves to null on success or to an error message the editor shows inline.
  onRerunSql: (message: ChatMessage, sql: string) => Promise<string | null>;
  onSaveReport: (message: ChatMessage) => void;
  onClearChatMessages: () => void;
  onChatSessionTitleChange: (title: string) => void;
  onCreateChatMessage: (event: FormEvent<HTMLFormElement>) => void;
  onCreateChatSession: (event: FormEvent<HTMLFormElement>) => void;
  onDeleteChatSession: (session: ChatSession) => void;
  onSelectChatDatabaseConnection: (connectionId: string) => void;
  onSelectChatLlmConnection: (connectionId: string) => void;
  onSelectChatSession: (session: ChatSession) => void;
  selectedChatDatabaseConnectionId: string;
  selectedChatLlmConnectionId: string;
  selectedChatSession: ChatSession | null;
  workspaceResponseLanguage?: ResponseLanguage;
};

export function ChatSessionShell({
  canCreateSession,
  chatMessageDraft,
  chatMessages,
  chatSessionTitle,
  chatThinkingPhase,
  chatSessions,
  chatSetupRequirements,
  databaseConnections,
  deletingChatSessionIds,
  feedbackingChatMessageIds,
  isChatReady,
  isClearingChatMessages,
  isCreatingChatMessage,
  isCreatingChatSession,
  isLoadingChatMessages,
  isLoadingChatSessions,
  llmConnections,
  messageError,
  onChatMessageDraftChange,
  onChatMessageFeedback,
  onProductSignal,
  onRerunSql,
  onSaveReport,
  onClearChatMessages,
  onCreateChatMessage,
  onChatSessionTitleChange,
  onCreateChatSession,
  onDeleteChatSession,
  onSelectChatDatabaseConnection,
  onSelectChatLlmConnection,
  onSelectChatSession,
  selectedChatDatabaseConnectionId,
  selectedChatLlmConnectionId,
  selectedChatSession,
  workspaceResponseLanguage,
}: ChatSessionShellProps) {
  const messageListRef = useRef<HTMLDivElement | null>(null);
  const previousMessageCountRef = useRef(0);
  const chatMessageFormRef = useRef<HTMLFormElement | null>(null);
  const [pendingFollowupSuggestion, setPendingFollowupSuggestion] = useState<string | null>(null);
  // Only the most recent messages are mounted; older ones stay collapsed behind
  // a "load earlier" control so a long session does not render all at once.
  const [visibleMessageCount, setVisibleMessageCount] = useState(CHAT_WINDOW_SIZE);
  const { visible: windowedMessages, hiddenCount: hiddenMessageCount } = windowRecent(
    chatMessages,
    visibleMessageCount,
  );
  const chartLocale = resolveChartLocale(
    workspaceResponseLanguage,
    typeof navigator !== "undefined" ? navigator.language : null,
  );

  useEffect(() => {
    const shouldScroll =
      chatMessages.length > previousMessageCountRef.current || isCreatingChatMessage;
    previousMessageCountRef.current = chatMessages.length;
    if (!shouldScroll) {
      return;
    }

    const messageList = messageListRef.current;
    if (messageList === null) {
      return;
    }
    messageList.scrollTop = messageList.scrollHeight;
  }, [chatMessages.length, isCreatingChatMessage]);

  // Start a freshly selected session at the most-recent window rather than
  // inheriting a previous session's expanded history.
  useEffect(() => {
    setVisibleMessageCount(CHAT_WINDOW_SIZE);
  }, [selectedChatSession?.id]);

  // A clicked follow-up chip goes through the exact same submit path as the
  // input box: put the suggestion into the shared draft, then request-submit
  // the message form once the draft prop reflects it.
  useEffect(() => {
    if (
      pendingFollowupSuggestion === null ||
      chatMessageDraft !== pendingFollowupSuggestion
    ) {
      return;
    }
    setPendingFollowupSuggestion(null);
    chatMessageFormRef.current?.requestSubmit();
  }, [chatMessageDraft, pendingFollowupSuggestion]);

  function handleFollowupSuggestionSelect(
    message: ChatMessage,
    suggestion: string,
    suggestionIndex: number,
  ): void {
    if (isCreatingChatMessage) {
      return;
    }
    onChatMessageDraftChange(suggestion);
    setPendingFollowupSuggestion(suggestion);
    if (onProductSignal) {
      onProductSignal(
        buildFollowupChipClickSignal(message.id, suggestion, suggestionIndex),
      );
    }
  }

  function handleChartViewChange(
    message: ChatMessage,
    plannedChartType: string,
    chosenView: "chart" | "table",
  ): void {
    if (onProductSignal) {
      onProductSignal(
        buildChartOverrideSignal(message.id, plannedChartType, chosenView),
      );
    }
  }

  return (
    <section className="chat-section" id="chat" aria-label="Chat sessions">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Chat</p>
          <h3>Prepare analysis sessions</h3>
        </div>
        {isLoadingChatSessions ? <span>Loading</span> : <span>{chatSessions.length} sessions</span>}
      </div>

      <div className="chat-shell">
        <aside className="chat-session-panel" aria-label="Chat session list">
          <div className="chat-session-panel-header">
            <div>
              <p className="eyebrow">Sessions</p>
              <h4>Analysis chats</h4>
            </div>
            <span>{chatSessions.length}</span>
          </div>
          <form className="chat-session-form" onSubmit={onCreateChatSession}>
            <input
              aria-label="Chat session title"
              onChange={(event) => onChatSessionTitleChange(event.target.value)}
              placeholder="Revenue analysis"
              value={chatSessionTitle}
            />
            <button
              className="primary-button compact"
              disabled={!canCreateSession || isCreatingChatSession}
              type="submit"
            >
              <Plus size={17} />
              {isCreatingChatSession ? "Creating" : "New"}
            </button>
          </form>

          <div className="chat-session-list">
            {isLoadingChatSessions && chatSessions.length === 0 ? (
              <p className="empty-state">Loading sessions...</p>
            ) : null}
            {!isLoadingChatSessions && chatSessions.length === 0 ? (
              <p className="empty-state">Create a session to start the chat workspace.</p>
            ) : null}
            {chatSessions.map((session) => (
              <article
                className={selectedChatSession?.id === session.id ? "active" : ""}
                key={session.id}
              >
                <button onClick={() => onSelectChatSession(session)} type="button">
                  <strong>{session.title}</strong>
                  <span>{new Date(session.updated_at).toLocaleString()}</span>
                </button>
                <button
                  aria-label={`Delete ${session.title}`}
                  className="chat-session-delete-button"
                  disabled={deletingChatSessionIds.includes(session.id)}
                  onClick={() => onDeleteChatSession(session)}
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
              <div className="chat-preview-header">
                <MessageSquareText size={22} />
                <div>
                  <h3>{selectedChatSession.title}</h3>
                  <p>
                    {isChatReady
                      ? "This session is ready."
                      : "Complete the workspace setup before starting analysis."}
                  </p>
                </div>
                <span className={isChatReady ? "chat-ready-badge ready" : "chat-ready-badge"}>
                  {isChatReady ? "Ready" : "Setup"}
                </span>
                {isChatReady ? (
                  <button
                    className="ghost-button compact danger"
                    disabled={
                      chatMessages.length === 0 ||
                      isClearingChatMessages ||
                      isCreatingChatMessage ||
                      isLoadingChatMessages
                    }
                    onClick={onClearChatMessages}
                    type="button"
                  >
                    <Trash2 size={15} />
                    {isClearingChatMessages ? "Clearing" : "Clear"}
                  </button>
                ) : null}
              </div>
              {isChatReady ? (
                <>
                  {messageError ? <FormError>{messageError}</FormError> : null}
                  <div className="chat-routing-bar" aria-label="Chat routing">
                    <label>
                      LLM
                      <select
                        onChange={(event) => onSelectChatLlmConnection(event.target.value)}
                        value={selectedChatLlmConnectionId}
                      >
                        {llmConnections.map((connection) => (
                          <option key={connection.id} value={connection.id}>
                            {connection.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Database
                      <select
                        onChange={(event) => onSelectChatDatabaseConnection(event.target.value)}
                        value={selectedChatDatabaseConnectionId}
                      >
                        {databaseConnections.map((connection) => (
                          <option key={connection.id} value={connection.id}>
                            {connection.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <div className="chat-message-list" aria-live="polite" ref={messageListRef}>
                    {isLoadingChatMessages ? (
                      <p className="empty-state">Loading messages...</p>
                    ) : null}
                    {!isLoadingChatMessages && chatMessages.length === 0 ? (
                      <p className="empty-state">No messages yet.</p>
                    ) : null}
                    {hiddenMessageCount > 0 ? (
                      <button
                        className="chat-load-earlier"
                        onClick={() =>
                          setVisibleMessageCount((count) => count + CHAT_WINDOW_STEP)
                        }
                        type="button"
                      >
                        Load earlier messages ({hiddenMessageCount})
                      </button>
                    ) : null}
                    {windowedMessages.map((message) => (
                      <article className={`chat-message ${message.role}`} key={message.id}>
                        <span>{message.role}</span>
                        <PipelineStatusBadges message={message} />
                        <div className="chat-message-content">
                          <ChatMessageBody
                            chartLocale={chartLocale}
                            message={message}
                            onChartViewChange={handleChartViewChange}
                          />
                        </div>
                        {message.role === "assistant" ? (
                          <FollowupSuggestionChips
                            disabled={isCreatingChatMessage}
                            metadata={message.metadata}
                            onSelect={(suggestion, suggestionIndex) =>
                              handleFollowupSuggestionSelect(
                                message,
                                suggestion,
                                suggestionIndex,
                              )
                            }
                          />
                        ) : null}
                        <QueryTrace message={message} onRerunSql={onRerunSql} />
                        <div className="chat-message-toolbar">
                          <ChatMessageFeedbackControls
                            isSaving={feedbackingChatMessageIds.includes(message.id)}
                            message={message}
                            onFeedback={onChatMessageFeedback}
                          />
                          {message.role === "assistant" && hasGeneratedSql(message) ? (
                            <button
                              className="chat-save-report"
                              onClick={() => onSaveReport(message)}
                              type="button"
                            >
                              <BookmarkPlus size={14} />
                              Save report
                            </button>
                          ) : null}
                        </div>
                        <small>{new Date(message.created_at).toLocaleString()}</small>
                      </article>
                    ))}
                    {isCreatingChatMessage ? (
                      <AssistantThinkingIndicator phase={chatThinkingPhase} />
                    ) : null}
                  </div>
                  <form
                    className="chat-message-form"
                    onSubmit={onCreateChatMessage}
                    ref={chatMessageFormRef}
                  >
                    <textarea
                      aria-label="Chat message"
                      onChange={(event) => onChatMessageDraftChange(event.target.value)}
                      onKeyDown={(event) => {
                        if (
                          event.key === "Enter" &&
                          !event.shiftKey &&
                          !event.nativeEvent.isComposing
                        ) {
                          event.preventDefault();
                          event.currentTarget.form?.requestSubmit();
                        }
                      }}
                      placeholder="Ask a question about your connected database"
                      rows={1}
                      value={chatMessageDraft}
                    />
                    <button
                      className="primary-button compact"
                      disabled={
                        !chatMessageDraft.trim() ||
                        !selectedChatLlmConnectionId ||
                        !selectedChatDatabaseConnectionId ||
                        isCreatingChatMessage
                      }
                      type="submit"
                    >
                      <Send size={17} />
                      {isCreatingChatMessage ? "Sending" : "Send"}
                    </button>
                  </form>
                </>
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
  );
}

function usePrefersReducedMotion(): boolean {
  const [prefersReducedMotion, setPrefersReducedMotion] = useState(false);

  useEffect(() => {
    const mediaQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    setPrefersReducedMotion(mediaQuery.matches);
    const handleChange = (event: MediaQueryListEvent): void => {
      setPrefersReducedMotion(event.matches);
    };
    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, []);

  return prefersReducedMotion;
}

// Real phases stream at the pipeline's own pace, so the quick stages
// (schema/memory/executing) can flash by faster than they can be read. We replay
// the *sequence* at a minimum readable cadence without ever delaying the answer:
// long phases (writing SQL) still linger for their real duration, while a burst
// of fast phases each gets a brief turn. When the request finishes the indicator
// simply unmounts, so any still-queued phases are dropped — never stalled.
const MIN_PHASE_DISPLAY_MS = 700;

function usePacedPhase(phase: string | null): string | null {
  const [seenPhases, setSeenPhases] = useState<string[]>([]);
  const [displayIndex, setDisplayIndex] = useState(0);

  useEffect(() => {
    if (phase === null) {
      return;
    }
    setSeenPhases((current) =>
      current[current.length - 1] === phase ? current : [...current, phase],
    );
  }, [phase]);

  useEffect(() => {
    if (displayIndex >= seenPhases.length - 1) {
      return;
    }
    const timer = window.setTimeout(() => {
      setDisplayIndex((index) => Math.min(index + 1, seenPhases.length - 1));
    }, MIN_PHASE_DISPLAY_MS);
    return () => window.clearTimeout(timer);
  }, [displayIndex, seenPhases]);

  if (seenPhases.length === 0) {
    return phase;
  }
  return seenPhases[Math.min(displayIndex, seenPhases.length - 1)] ?? phase;
}

function AssistantThinkingIndicator({ phase }: { phase: string | null }): ReactNode {
  const prefersReducedMotion = usePrefersReducedMotion();
  const displayedPhase = usePacedPhase(phase);
  const label =
    displayedPhase !== null ? (ASSISTANT_PHASE_LABELS[displayedPhase] ?? "Working") : "Working";

  return (
    <div className="chat-thinking" aria-label="Assistant is working">
      <MorphingLoader animate={!prefersReducedMotion} size={36} />
      <span aria-hidden className="chat-thinking-word" key={label}>
        {label}
        <span className="chat-thinking-ellipsis">…</span>
      </span>
    </div>
  );
}

function FollowupSuggestionChips({
  disabled,
  metadata,
  onSelect,
}: {
  disabled: boolean;
  metadata: Record<string, unknown>;
  onSelect: (suggestion: string, suggestionIndex: number) => void;
}): ReactNode {
  const suggestions = getFollowupSuggestions(metadata);
  if (suggestions.length === 0) {
    return null;
  }

  return (
    <div className="chat-followup-suggestions" aria-label="Follow-up question suggestions">
      {suggestions.map((suggestion, index) => (
        <button
          className="chat-followup-chip"
          disabled={disabled}
          key={suggestion}
          onClick={() => onSelect(suggestion, index)}
          type="button"
        >
          <CornerDownRight size={14} />
          {suggestion}
        </button>
      ))}
    </div>
  );
}

function PipelineStatusBadges({ message }: { message: ChatMessage }): ReactNode {
  const badges = getPipelineStatusBadges(message);
  if (badges.length === 0) {
    return null;
  }

  return (
    <div className="chat-pipeline-badges" aria-label="Query pipeline status">
      {badges.map((badge) => (
        <span className={`chat-pipeline-badge ${badge.tone}`} key={badge.label}>
          <strong>{badge.label}</strong>
          {badge.value}
        </span>
      ))}
    </div>
  );
}

function getPipelineStatusBadges(message: ChatMessage): PipelineBadge[] {
  if (message.role !== "assistant") {
    return [];
  }

  const metadata = message.metadata;
  const pipelineStatus = stringMetadata(metadata, "query_pipeline_status");
  if (!pipelineStatus) {
    return [];
  }

  const badges: PipelineBadge[] = [
    {
      label: "Pipeline",
      tone: statusTone(pipelineStatus),
      value: formatStatusValue(pipelineStatus),
    },
  ];

  const schemaSource = stringMetadata(metadata, "schema_source");
  if (schemaSource) {
    badges.push({
      label: "Schema",
      tone: schemaSource === "snapshot" ? "success" : "neutral",
      value: formatStatusValue(schemaSource),
    });
  } else {
    const schemaStatus = stringMetadata(metadata, "schema_discovery_status");
    if (schemaStatus) {
      badges.push({
        label: "Schema",
        tone: statusTone(schemaStatus),
        value: formatStatusValue(schemaStatus),
      });
    }
  }

  const validationStatus = booleanNestedMetadata(metadata, "sql_validation", "is_valid");
  if (validationStatus !== null) {
    badges.push({
      label: "Validation",
      tone: validationStatus ? "success" : "danger",
      value: validationStatus ? "Passed" : "Failed",
    });
  }

  const executionStatus = stringMetadata(metadata, "sql_execution_status");
  if (executionStatus && executionStatus !== "not_started") {
    badges.push({
      label: "Execution",
      tone: statusTone(executionStatus),
      value: formatStatusValue(executionStatus),
    });
  }

  const answerSynthesisStatus = stringMetadata(metadata, "answer_synthesis_status");
  if (answerSynthesisStatus) {
    badges.push({
      label: "Answer",
      tone: statusTone(answerSynthesisStatus),
      value: formatStatusValue(answerSynthesisStatus),
    });
  }

  return badges;
}

function stringMetadata(metadata: Record<string, unknown>, key: string): string | null {
  const value = metadata[key];
  return typeof value === "string" && value ? value : null;
}

function booleanNestedMetadata(
  metadata: Record<string, unknown>,
  parentKey: string,
  childKey: string,
): boolean | null {
  const parent = metadata[parentKey];
  if (typeof parent !== "object" || parent === null || !(childKey in parent)) {
    return null;
  }

  const value = (parent as Record<string, unknown>)[childKey];
  return typeof value === "boolean" ? value : null;
}

function statusTone(status: string): PipelineBadgeTone {
  if (
    status === "answered" ||
    status === "succeeded" ||
    status === "loaded" ||
    status === "passed" ||
    status === "used"
  ) {
    return "success";
  }
  if (
    status === "no_sql" ||
    status === "pending" ||
    status === "live" ||
    status === "warning" ||
    status === "skipped"
  ) {
    return "warning";
  }
  if (status.endsWith("_failed") || status === "failed") {
    return "danger";
  }
  return "neutral";
}

function formatStatusValue(status: string): string {
  return status
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function QueryTrace({
  message,
  onRerunSql,
}: {
  message: ChatMessage;
  onRerunSql: (message: ChatMessage, sql: string) => Promise<string | null>;
}): ReactNode {
  const [didCopySql, setDidCopySql] = useState(false);
  const [isEditingSql, setIsEditingSql] = useState(false);
  const [sqlDraft, setSqlDraft] = useState("");
  const [isRunningSql, setIsRunningSql] = useState(false);
  const [sqlEditError, setSqlEditError] = useState<string | null>(null);

  if (message.role !== "assistant") {
    return null;
  }

  // A clarification turn carries the pipeline's schema/memory/history metadata but
  // never ran SQL. The SQL trace would otherwise surface those advisory insights,
  // so absent the whole trace and let the clarification callout stand alone.
  if (getClarification(message.metadata) !== null) {
    return null;
  }

  const sqlGeneration = objectMetadata(message.metadata, "sql_generation");
  const generatedSql = getEditableGeneratedSql(message.metadata);
  // Pretty-print so the trace always reads as formatted SQL, regardless of
  // whether the model returned it on one line or already indented.
  const formattedSql = generatedSql ? formatSqlForDisplay(generatedSql) : null;
  const sqlHash = sqlGeneration ? stringMetadata(sqlGeneration, "sql_hash") : null;
  const confidence = sqlGeneration ? numberMetadata(sqlGeneration, "confidence") : null;
  const sqlExplanation = sqlGeneration ? stringMetadata(sqlGeneration, "explanation") : null;
  const hasSqlSummary = sqlHash !== null || confidence !== null || sqlExplanation !== null;
  const validation = objectMetadata(message.metadata, "sql_validation");
  const validationErrors = validation ? stringArrayMetadata(validation, "errors") : [];
  const pipelineErrors = getPipelineErrors(message.metadata);
  const execution = getQueryResultPreview(message.metadata);
  const traceInsights = getPhaseFourTraceInsights(message.metadata);
  // Total end-to-end response time (LLM generation + execution + answer), which
  // is what the user actually waited for — distinct from the SQL query's own
  // execution time below.
  const totalLatencyMs = numberMetadata(message.metadata, "pipeline_latency_ms");

  function copyGeneratedSql(): void {
    if (!formattedSql || !navigator.clipboard) {
      return;
    }
    void navigator.clipboard.writeText(formattedSql).then(() => {
      setDidCopySql(true);
      window.setTimeout(() => setDidCopySql(false), 1600);
    });
  }

  function startEditingSql(): void {
    setSqlDraft(formattedSql ?? generatedSql ?? "");
    setSqlEditError(null);
    setIsEditingSql(true);
  }

  function cancelEditingSql(): void {
    setIsEditingSql(false);
    setSqlEditError(null);
  }

  async function runEditedSql(): Promise<void> {
    const editedSql = sqlDraft.trim();
    if (!editedSql || isRunningSql) {
      return;
    }
    setIsRunningSql(true);
    setSqlEditError(null);
    const errorMessage = await onRerunSql(message, editedSql);
    setIsRunningSql(false);
    if (errorMessage === null) {
      setIsEditingSql(false);
    } else {
      setSqlEditError(errorMessage);
    }
  }

  if (
    !generatedSql &&
    !hasSqlSummary &&
    validationErrors.length === 0 &&
    pipelineErrors.length === 0 &&
    execution === null &&
    traceInsights.length === 0
  ) {
    return null;
  }

  return (
    <details className="chat-query-trace">
      <summary>
        <span>SQL trace</span>
        {execution ? (
          <small>
            {execution.rowCount ?? execution.rows.length} rows
            {totalLatencyMs !== null ? ` · ${formatLatency(totalLatencyMs)}` : ""}
          </small>
        ) : null}
      </summary>
      <div className="chat-query-trace-body">
        {execution && (execution.durationMs !== null || totalLatencyMs !== null) ? (
          <p className="chat-query-trace-timing">
            {totalLatencyMs !== null ? `Total response ${formatLatency(totalLatencyMs)}` : null}
            {totalLatencyMs !== null && execution.durationMs !== null ? " · " : ""}
            {execution.durationMs !== null ? `SQL executed in ${execution.durationMs} ms` : null}
          </p>
        ) : null}
        {generatedSql || hasSqlSummary ? (
          <section>
            <div className="chat-query-trace-heading">
              <strong>{generatedSql ? "Generated SQL" : "SQL summary"}</strong>
              <div>
                {sqlHash ? <small>{sqlHash.slice(0, 12)}</small> : null}
                {confidence !== null ? (
                  <small>{Math.round(confidence * 100)}% confidence</small>
                ) : null}
                {generatedSql && !isEditingSql ? (
                  <>
                    <button onClick={copyGeneratedSql} type="button">
                      <Copy size={14} />
                      {didCopySql ? "Copied" : "Copy"}
                    </button>
                    <button onClick={startEditingSql} type="button">
                      <Pencil size={14} />
                      Edit SQL
                    </button>
                  </>
                ) : null}
              </div>
            </div>
            {isEditingSql ? (
              <div className="chat-sql-editor">
                <textarea
                  aria-label="Edit generated SQL"
                  disabled={isRunningSql}
                  onChange={(event) => setSqlDraft(event.target.value)}
                  spellCheck={false}
                  value={sqlDraft}
                />
                {sqlEditError ? <FormError>{sqlEditError}</FormError> : null}
                <div className="chat-sql-editor-actions">
                  <button
                    className="primary-button compact"
                    disabled={!sqlDraft.trim() || isRunningSql}
                    onClick={() => void runEditedSql()}
                    type="button"
                  >
                    <Play size={15} />
                    {isRunningSql ? "Running" : "Run"}
                  </button>
                  <button
                    className="ghost-button compact"
                    disabled={isRunningSql}
                    onClick={cancelEditingSql}
                    type="button"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            ) : (
              <>{formattedSql ? <pre>{formattedSql}</pre> : null}</>
            )}
            {!generatedSql && sqlExplanation ? <p>{sqlExplanation}</p> : null}
          </section>
        ) : null}
        {pipelineErrors.length > 0 ? (
          <section>
            <div className="chat-query-trace-heading">
              <strong>Pipeline errors</strong>
            </div>
            <ul>
              {pipelineErrors.map((error) => (
                <li key={`${error.label}-${error.value}`}>
                  <strong>{error.label}:</strong> {error.value}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        {validationErrors.length > 0 ? (
          <section>
            <div className="chat-query-trace-heading">
              <strong>Validation errors</strong>
            </div>
            <ul>
              {validationErrors.map((error) => (
                <li key={error}>{error}</li>
              ))}
            </ul>
          </section>
        ) : null}
        {traceInsights.length > 0 ? (
          <section>
            <div className="chat-query-trace-heading">
              <strong>Pipeline context</strong>
            </div>
            <div className="chat-trace-insights">
              {traceInsights.map((insight) => (
                <div className={`chat-trace-insight ${insight.tone}`} key={insight.label}>
                  <strong>{insight.label}</strong>
                  <span>{insight.value}</span>
                  {insight.detail ? <small>{insight.detail}</small> : null}
                  {insight.notes && insight.notes.length > 0 ? (
                    <ul>
                      {insight.notes.map((note) => (
                        <li key={note}>{note}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ))}
            </div>
          </section>
        ) : null}
      </div>
    </details>
  );
}

function ChatMessageFeedbackControls({
  isSaving,
  message,
  onFeedback,
}: {
  isSaving: boolean;
  message: ChatMessage;
  onFeedback: (message: ChatMessage, rating: ChatMessageFeedbackRating) => void;
}): ReactNode {
  if (message.role !== "assistant") {
    return null;
  }

  const selectedRating = getCurrentUserFeedbackRating(message.metadata);
  return (
    <div className="chat-feedback-actions" aria-label="Answer feedback">
      <button
        aria-pressed={selectedRating === "positive"}
        className={selectedRating === "positive" ? "active" : ""}
        disabled={isSaving}
        onClick={() => onFeedback(message, "positive")}
        type="button"
      >
        <ThumbsUp size={14} />
        Useful
      </button>
      <button
        aria-pressed={selectedRating === "neutral"}
        className={selectedRating === "neutral" ? "active neutral" : "neutral"}
        disabled={isSaving}
        onClick={() => onFeedback(message, "neutral")}
        type="button"
      >
        <MinusCircle size={14} />
        Neutral
      </button>
      <button
        aria-pressed={selectedRating === "negative"}
        className={selectedRating === "negative" ? "active danger" : "danger"}
        disabled={isSaving}
        onClick={() => onFeedback(message, "negative")}
        type="button"
      >
        <ThumbsDown size={14} />
        Not useful
      </button>
      {isSaving ? <small>Saving</small> : null}
    </div>
  );
}

function getCurrentUserFeedbackRating(
  metadata: Record<string, unknown>,
): ChatMessageFeedbackRating | null {
  const feedback = objectMetadata(metadata, "user_feedback");
  const rating = feedback ? stringMetadata(feedback, "rating") : null;
  return rating === "positive" || rating === "negative" || rating === "neutral"
    ? rating
    : null;
}

export function getPhaseFourTraceInsights(metadata: Record<string, unknown>): PipelineBadge[] {
  const insights: PipelineBadge[] = [];
  const memoryRetrieval = objectMetadata(metadata, "memory_retrieval");
  if (memoryRetrieval) {
    const status = stringMetadata(memoryRetrieval, "status");
    const backend = stringMetadata(memoryRetrieval, "backend");
    const matchedMemoryIds = stringArrayMetadata(memoryRetrieval, "matched_memory_ids");
    const fallbackReason = stringMetadata(memoryRetrieval, "fallback_reason");
    const matches = rowArrayMetadata(memoryRetrieval, "matches");
    const topScore = matches.length > 0 ? numberMetadata(matches[0], "score") : null;
    if (status) {
      insights.push({
        label: "Memory",
        tone: status === "used" ? "success" : statusTone(status),
        value:
          status === "used"
            ? `${matchedMemoryIds.length} approved example${matchedMemoryIds.length === 1 ? "" : "s"}`
            : formatStatusValue(status),
        detail: formatMemoryRetrievalDetail(backend, topScore, fallbackReason),
      });
    }
  }

  const conversationContext = objectMetadata(metadata, "conversation_context");
  if (conversationContext) {
    const status = stringMetadata(conversationContext, "status");
    const messageCount = numberMetadata(conversationContext, "message_count");
    const maxMessages = numberMetadata(conversationContext, "max_messages");
    if (status) {
      insights.push({
        label: "History",
        tone: status === "used" ? "success" : "neutral",
        value:
          status === "used" && messageCount !== null
            ? `${messageCount} recent message${messageCount === 1 ? "" : "s"}`
            : formatStatusValue(status),
        detail: maxMessages !== null ? `Limit ${maxMessages}` : undefined,
      });
    }
  }

  const querySafety = objectMetadata(metadata, "query_safety");
  if (querySafety) {
    const status = stringMetadata(querySafety, "status");
    const warnings = stringArrayMetadata(querySafety, "warnings");
    if (status) {
      insights.push({
        label: "Safety",
        tone: status === "passed" ? "success" : statusTone(status),
        value: formatStatusValue(status),
        detail:
          warnings.length > 0
            ? `${warnings.length} warning${warnings.length === 1 ? "" : "s"}`
            : undefined,
        notes: warnings,
      });
    }
  }

  const dataAccessPolicy = objectMetadata(metadata, "data_access_policy");
  if (dataAccessPolicy) {
    const status = stringMetadata(dataAccessPolicy, "status");
    const ruleCount = numberMetadata(dataAccessPolicy, "rule_count");
    const violations = stringArrayMetadata(dataAccessPolicy, "violations");
    const bypassReason = stringMetadata(dataAccessPolicy, "bypass_reason");
    if (status) {
      const detailParts: string[] = [];
      if (ruleCount !== null) {
        detailParts.push(`${ruleCount} rule${ruleCount === 1 ? "" : "s"}`);
      }
      if (bypassReason) {
        detailParts.push(`Bypass: ${formatStatusValue(bypassReason)}`);
      }
      insights.push({
        label: "Policy",
        tone:
          status === "denied"
            ? "danger"
            : status === "allowed"
              ? "success"
              : "neutral",
        value: formatStatusValue(status),
        detail: detailParts.length > 0 ? detailParts.join(" · ") : undefined,
        notes: violations,
      });
    }
  }

  const qualityJudge = objectMetadata(metadata, "quality_judge");
  if (qualityJudge) {
    const status = stringMetadata(qualityJudge, "status");
    const mode = stringMetadata(qualityJudge, "mode");
    const score = numberMetadata(qualityJudge, "score");
    const warnings = stringArrayMetadata(qualityJudge, "warnings");
    if (status) {
      insights.push({
        label: "Quality",
        tone: status === "passed" ? "success" : statusTone(status),
        value:
          score !== null
            ? `${Math.round(score * 100)}% ${formatStatusValue(status)}`
            : formatStatusValue(status),
        detail:
          warnings.length > 0
            ? `${formatStatusValue(mode ?? "deterministic")} · ${warnings.length} warning${
                warnings.length === 1 ? "" : "s"
              }`
            : formatStatusValue(mode ?? "deterministic"),
        notes: warnings,
      });
    }
  }

  const resultCoverage = objectMetadata(metadata, "result_coverage");
  if (resultCoverage) {
    const status = stringMetadata(resultCoverage, "status");
    const warnings = stringArrayMetadata(resultCoverage, "warnings");
    if (status && status !== "not_run") {
      insights.push({
        label: "Coverage",
        tone: status === "passed" ? "success" : statusTone(status),
        value: formatStatusValue(status),
        detail:
          warnings.length > 0
            ? `${warnings.length} warning${warnings.length === 1 ? "" : "s"}`
            : undefined,
        notes: warnings,
      });
    }
  }

  const llmJudge = objectMetadata(metadata, "llm_judge");
  if (llmJudge) {
    const status = stringMetadata(llmJudge, "status");
    const score = numberMetadata(llmJudge, "score");
    const recommendedAction = stringMetadata(llmJudge, "recommended_action");
    const summary = stringMetadata(llmJudge, "summary");
    const issues = stringArrayMetadata(llmJudge, "issues");
    if (status && status !== "not_run") {
      insights.push({
        label: "Judge",
        tone:
          status === "passed"
            ? "success"
            : status === "failed" || status === "error"
              ? "danger"
              : statusTone(status),
        value:
          score !== null
            ? `${Math.round(score * 100)}% ${formatStatusValue(status)}`
            : formatStatusValue(status),
        detail: recommendedAction ? formatStatusValue(recommendedAction) : undefined,
        notes: [...(summary ? [summary] : []), ...issues],
      });
    }
  }

  const visualization = objectMetadata(metadata, "visualization");
  if (visualization) {
    const status = stringMetadata(visualization, "status");
    const chartType = stringMetadata(visualization, "chart_type");
    const confidence = numberMetadata(visualization, "confidence");
    const fallbackReason = stringMetadata(visualization, "fallback_reason");
    const warnings = stringArrayMetadata(visualization, "validation_warnings").filter(
      (warning) => warning !== fallbackReason,
    );
    if (status) {
      insights.push({
        label: "Visualization",
        tone: status === "chart" ? "success" : status === "error" ? "danger" : "neutral",
        value:
          status === "chart" && chartType
            ? `${formatStatusValue(chartType)}${
                confidence !== null ? ` · ${Math.round(confidence * 100)}%` : ""
              }`
            : formatStatusValue(status),
        detail: fallbackReason ? formatStatusValue(fallbackReason) : undefined,
        notes: warnings,
      });
    }
  }

  return insights;
}

function formatMemoryRetrievalDetail(
  backend: string | null,
  topScore: number | null,
  fallbackReason: string | null,
): string | undefined {
  const parts: string[] = [];
  if (backend) {
    parts.push(formatStatusValue(backend));
  }
  if (topScore !== null) {
    parts.push(`${Math.round(topScore * 100)}% top match`);
  }
  if (fallbackReason) {
    parts.push(formatStatusValue(fallbackReason));
  }
  return parts.length > 0 ? parts.join(" · ") : undefined;
}

function getPipelineErrors(metadata: Record<string, unknown>): PipelineBadge[] {
  const errorKeys = [
    [
      "LLM",
      "llm_error",
      "llm_error_detail",
      "The assistant provider could not complete the request.",
    ],
    ["Parse", "parse_error", null, "The assistant response could not be processed."],
    ["Execution", "sql_execution_error", null, "The generated query could not be executed."],
    [
      "Answer",
      "answer_synthesis_error",
      "answer_synthesis_error_detail",
      "The final answer could not be generated.",
    ],
  ] as const;

  return errorKeys.flatMap(([label, key, detailKey, publicMessage]) => {
    const value = stringMetadata(metadata, key);
    const detail = detailKey ? stringMetadata(metadata, detailKey) : null;
    return value ? [{ label, tone: "danger" as const, value: detail || publicMessage }] : [];
  });
}

function QueryResultDisplay({
  chartLocale = "en-US",
  onViewChange,
  result,
  visualization,
}: {
  chartLocale?: ChartLocale;
  onViewChange?: (plannedChartType: string, chosenView: "chart" | "table") => void;
  result: QueryResultPreview;
  visualization: VisualizationPlanPreview | null;
}): ReactNode {
  const canRenderChart = visualization !== null && canRenderVisualization(visualization, result);
  const [activeView, setActiveView] = useState<ChartViewMode>("table");
  const selectedView = canRenderChart ? activeView : "table";

  function handleSelectView(nextView: ChartViewMode): void {
    if (nextView === activeView) {
      return;
    }
    setActiveView(nextView);
    if (visualization !== null && onViewChange !== undefined) {
      onViewChange(visualization.chartType, nextView);
    }
  }

  return (
    <section className="chat-result-panel">
      <div className="chat-result-toolbar">
        <div>
          <strong>{canRenderChart ? visualization.title : "Result preview"}</strong>
          <small>
            {result.rowCount ?? result.rows.length} rows
            {canRenderChart ? ` · ${Math.round(visualization.confidence * 100)}% chart` : ""}
          </small>
        </div>
        <div className="chat-result-actions">
          {canRenderChart ? (
            <div className="chat-result-toggle" aria-label="Result view">
              <button
                aria-pressed={selectedView === "chart"}
                className={selectedView === "chart" ? "active" : ""}
                onClick={() => handleSelectView("chart")}
                type="button"
              >
                Chart
              </button>
              <button
                aria-pressed={selectedView === "table"}
                className={selectedView === "table" ? "active" : ""}
                onClick={() => handleSelectView("table")}
                type="button"
              >
                Table
              </button>
            </div>
          ) : null}
          <ResultExportActions
            name={visualization?.title ?? "query-result"}
            columns={result.columns}
            rows={result.rows}
          />
        </div>
      </div>
      {selectedView === "chart" && visualization !== null ? (
        <Suspense fallback={<div className="chat-chart-frame loading">Loading chart...</div>}>
          <LazyVisualizationChart
            locale={chartLocale}
            result={result}
            visualization={visualization}
          />
        </Suspense>
      ) : (
        <QueryResultTable result={result} />
      )}
    </section>
  );
}

function QueryResultTable({ result }: { result: QueryResultPreview }): ReactNode {
  if (result.columns.length === 0) {
    return null;
  }

  if (result.rows.length === 1 && result.columns.length > 4) {
    return (
      <ScrollableRegion className="chat-table-scroll" label="Query result (column and value)">
        <table className="chat-result-table">
          <thead>
            <tr>
              <th>Column</th>
              <th>Value</th>
            </tr>
          </thead>
          <tbody>
            {result.columns.map((column) => (
              <tr key={column}>
                <td>{column}</td>
                <td>{formatCellValue(result.rows[0][column])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollableRegion>
    );
  }

  return (
    <ScrollableRegion className="chat-table-scroll" label="Query result table">
      <table className="chat-result-table">
        <thead>
          <tr>
            {result.columns.map((column) => (
              <th key={column}>{column}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {result.rows.length === 0 ? (
            <tr>
              <td colSpan={result.columns.length}>No rows returned.</td>
            </tr>
          ) : (
            result.rows.map((row, rowIndex) => (
              <tr key={`query-result-row-${rowIndex}`}>
                {result.columns.map((column) => (
                  <td key={`${rowIndex}-${column}`}>{formatCellValue(row[column])}</td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </ScrollableRegion>
  );
}

const RENDERABLE_CHART_TYPES = [
  "metric",
  "bar",
  "line",
  "pie",
  "donut",
  "histogram",
  "area",
  "stacked_bar",
  "grouped_bar",
  "scatter",
  "combo",
];

export function canRenderVisualization(
  visualization: VisualizationPlanPreview,
  result: QueryResultPreview,
): boolean {
  if (!RENDERABLE_CHART_TYPES.includes(visualization.chartType)) {
    return false;
  }
  if (visualization.chartType === "metric") {
    return (
      result.rows.length === 1 &&
      getMetricFields(visualization, result).some(
        (field) => numericValue(result.rows[0]?.[field]) !== null,
      )
    );
  }

  const categoryField =
    visualization.encoding.x?.field ?? visualization.encoding.category?.field ?? null;
  const valueField =
    visualization.encoding.y?.field ?? visualization.encoding.value?.field ?? null;
  if (valueField === null || !result.columns.includes(valueField)) {
    return false;
  }
  if (visualization.chartType === "histogram") {
    return result.rows.some((row) => numericValue(row[valueField]) !== null);
  }
  if (categoryField === null || !result.columns.includes(categoryField)) {
    return false;
  }
  if (visualization.chartType === "scatter") {
    return result.rows.some(
      (row) =>
        numericValue(row[categoryField]) !== null && numericValue(row[valueField]) !== null,
    );
  }
  if (
    visualization.chartType === "stacked_bar" ||
    visualization.chartType === "grouped_bar"
  ) {
    const seriesField = visualization.encoding.series?.field ?? null;
    if (seriesField === null || !result.columns.includes(seriesField)) {
      return false;
    }
  }
  if (visualization.chartType === "combo") {
    const secondMeasure = visualization.encoding.y2?.field ?? null;
    if (secondMeasure === null || !result.columns.includes(secondMeasure)) {
      return false;
    }
  }
  return result.rows.some((row) => numericValue(row[valueField]) !== null);
}

export function numericValue(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim()) {
    const parsedValue = Number(value);
    return Number.isFinite(parsedValue) ? parsedValue : null;
  }
  return null;
}

// Render a latency in whole milliseconds under a second, switching to seconds
// (e.g. "9.2 s") once the wait is long enough that "9200 ms" reads awkwardly.
function formatLatency(ms: number): string {
  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }
  const seconds = ms / 1000;
  return `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`;
}

function getQueryResultPreview(metadata: Record<string, unknown>): QueryResultPreview | null {
  const execution = objectMetadata(metadata, "sql_execution");
  if (!execution) {
    return null;
  }

  const columns = stringArrayMetadata(execution, "columns");
  const rows = rowArrayMetadata(execution, "rows");
  if (columns.length === 0) {
    return null;
  }

  return {
    columns,
    durationMs: numberMetadata(execution, "duration_ms"),
    rowCount: numberMetadata(execution, "row_count"),
    rowLimit: numberMetadata(execution, "row_limit"),
    rows,
  };
}

export function getVisualizationPlanPreview(
  metadata: Record<string, unknown>,
): VisualizationPlanPreview | null {
  const visualization = objectMetadata(metadata, "visualization");
  if (!visualization || stringMetadata(visualization, "status") !== "chart") {
    return null;
  }

  const chartType = stringMetadata(visualization, "chart_type");
  const title = stringMetadata(visualization, "title");
  const reason = stringMetadata(visualization, "reason");
  const confidence = numberMetadata(visualization, "confidence");
  const encoding = objectMetadata(visualization, "encoding");
  if (
    chartType === null ||
    title === null ||
    reason === null ||
    confidence === null ||
    encoding === null
  ) {
    return null;
  }

  const parsedEncoding: Record<string, VisualizationEncodingField> = {};
  Object.entries(encoding).forEach(([key, value]) => {
    if (typeof value !== "object" || value === null || Array.isArray(value)) {
      return;
    }
    const field = stringMetadata(value as Record<string, unknown>, "field");
    const fieldType = stringMetadata(value as Record<string, unknown>, "type");
    if (field !== null && fieldType !== null) {
      parsedEncoding[key] = { field, type: fieldType };
    }
  });

  const parsedSort = parseVisualizationSort(visualization);
  const limits = objectMetadata(visualization, "limits") ?? {};
  const parsedLimits: Record<string, number> = {};
  Object.entries(limits).forEach(([key, value]) => {
    if (typeof value === "number" && Number.isFinite(value)) {
      parsedLimits[key] = value;
    }
  });

  return {
    chartType,
    confidence,
    encoding: parsedEncoding,
    limits: parsedLimits,
    reason,
    sort: parsedSort,
    title,
  };
}

function getMetricFields(
  visualization: VisualizationPlanPreview,
  result: QueryResultPreview,
): string[] {
  const encodedFields = Object.values(visualization.encoding)
    .map((field) => field.field)
    .filter((field, index, fields) => result.columns.includes(field) && fields.indexOf(field) === index);
  if (encodedFields.length > 0) {
    return encodedFields;
  }
  return result.columns.filter((column) => numericValue(result.rows[0]?.[column]) !== null);
}

function parseVisualizationSort(
  visualization: Record<string, unknown>,
): VisualizationSort | null {
  const sort = objectMetadata(visualization, "sort");
  if (sort === null) {
    return null;
  }
  const field = stringMetadata(sort, "field");
  const direction = stringMetadata(sort, "direction");
  if (field === null || (direction !== "ascending" && direction !== "descending")) {
    return null;
  }
  return { direction, field };
}

function objectMetadata(
  metadata: Record<string, unknown>,
  key: string,
): Record<string, unknown> | null {
  const value = metadata[key];
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function numberMetadata(metadata: Record<string, unknown>, key: string): number | null {
  const value = metadata[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function stringArrayMetadata(metadata: Record<string, unknown>, key: string): string[] {
  const value = metadata[key];
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === "string");
}

function rowArrayMetadata(metadata: Record<string, unknown>, key: string): Record<string, unknown>[] {
  const value = metadata[key];
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter(
    (item): item is Record<string, unknown> =>
      typeof item === "object" && item !== null && !Array.isArray(item),
  );
}

export function formatCellValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "NULL";
  }
  if (typeof value === "number") {
    return truncateDecimalDisplay(String(value));
  }
  if (typeof value === "string") {
    return truncateDecimalDisplay(value);
  }
  if (typeof value === "boolean") {
    return String(value);
  }
  return "Structured value";
}

function truncateDecimalDisplay(value: string): string {
  const trimmedValue = value.trim();
  const match = trimmedValue.match(/^(-?\d+)\.(\d+)$/);
  if (match === null || match[2].length <= MAX_DECIMAL_DISPLAY_DIGITS) {
    return value;
  }

  const truncatedFraction = match[2]
    .slice(0, MAX_DECIMAL_DISPLAY_DIGITS)
    .replace(/0+$/, "");
  return truncatedFraction ? `${match[1]}.${truncatedFraction}` : match[1];
}

// A clarification message renders as a distinct callout, and a policy-denied
// message renders as a blocked-state callout, instead of the normal answer
// body; every other message renders through the shared content renderer.
function ChatMessageBody({
  chartLocale,
  message,
  onChartViewChange,
}: {
  chartLocale: ChartLocale;
  message: ChatMessage;
  onChartViewChange?: (
    message: ChatMessage,
    plannedChartType: string,
    chosenView: "chart" | "table",
  ) => void;
}): ReactNode {
  const clarification =
    message.role === "assistant" ? getClarification(message.metadata) : null;
  if (clarification !== null) {
    return <ClarificationCallout clarification={clarification} />;
  }
  const policyDenial =
    message.role === "assistant" ? getPolicyDenial(message.metadata) : null;
  if (policyDenial !== null) {
    return <PolicyDeniedCallout content={message.content} />;
  }
  return <>{renderChatMessageContent(message, chartLocale, onChartViewChange)}</>;
}

function ClarificationCallout({
  clarification,
}: {
  clarification: ClarificationRequest;
}): ReactNode {
  return (
    <div className="chat-clarification" role="note" aria-label="Clarification needed">
      <span className="chat-clarification-label">
        <HelpCircle size={14} />
        Clarification needed
      </span>
      <p className="chat-clarification-question">{clarification.question}</p>
      {clarification.reason ? (
        <p className="chat-clarification-reason">{clarification.reason}</p>
      ) : null}
    </div>
  );
}

// The message content already carries the full denial explanation (including
// the first violation); the trace's Policy card lists every violation.
function PolicyDeniedCallout({ content }: { content: string }): ReactNode {
  return (
    <div className="chat-policy-denied" role="note" aria-label="Query blocked by policy">
      <span className="chat-policy-denied-label">
        <ShieldAlert size={14} />
        Blocked by data access policy
      </span>
      <p className="chat-policy-denied-message">{content}</p>
    </div>
  );
}

function renderChatMessageContent(
  message: ChatMessage,
  chartLocale: ChartLocale = "en-US",
  onChartViewChange?: (
    message: ChatMessage,
    plannedChartType: string,
    chosenView: "chart" | "table",
  ) => void,
): ReactNode[] {
  const execution = getQueryResultPreview(message.metadata);
  if (message.role === "assistant" && execution !== null) {
    const visualization = getVisualizationPlanPreview(message.metadata);
    const nodes: ReactNode[] = [];
    const narrative = extractAssistantAnswerNarrative(message.content);
    narrative.before.forEach((paragraph, index) => {
      nodes.push(<p key={`answer-before-${index}`}>{paragraph}</p>);
    });
    nodes.push(
      <QueryResultDisplay
        chartLocale={chartLocale}
        key="answer-result"
        onViewChange={
          onChartViewChange !== undefined
            ? (plannedChartType, chosenView) =>
                onChartViewChange(message, plannedChartType, chosenView)
            : undefined
        }
        result={execution}
        visualization={visualization}
      />,
    );
    narrative.after.forEach((paragraph, index) => {
      nodes.push(<p key={`answer-after-${index}`}>{paragraph}</p>);
    });
    return nodes;
  }

  const content = message.content;
  const lines = content.split(/\r?\n/);
  const nodes: ReactNode[] = [];
  let paragraphLines: string[] = [];
  let index = 0;

  function flushParagraph(): void {
    const text = normalizeAssistantMarkdown(paragraphLines.join("\n").trim());
    if (text) {
      nodes.push(<p key={`p-${nodes.length}`}>{text}</p>);
    }
    paragraphLines = [];
  }

  while (index < lines.length) {
    if (isMarkdownTableStart(lines, index)) {
      flushParagraph();
      const tableLines = [lines[index], lines[index + 1]];
      index += 2;
      while (index < lines.length && isMarkdownTableRow(lines[index])) {
        tableLines.push(lines[index]);
        index += 1;
      }
      nodes.push(renderMarkdownTable(tableLines, `table-${nodes.length}`));
      continue;
    }

    paragraphLines.push(lines[index]);
    index += 1;
  }

  flushParagraph();
  return nodes.length > 0 ? nodes : [<p key="empty">{content}</p>];
}

function extractAssistantAnswerNarrative(content: string): {
  after: string[];
  before: string[];
} {
  const lines = content.split(/\r?\n/);
  const before: string[] = [];
  const after: string[] = [];
  let paragraphLines: string[] = [];
  let skippedStructuredResult = false;

  function flushParagraph(): void {
    const text = normalizeAssistantMarkdown(paragraphLines.join("\n").trim());
    if (text) {
      const target = skippedStructuredResult ? after : before;
      target.push(text);
    }
    paragraphLines = [];
  }

  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (isMarkdownTableStart(lines, index)) {
      flushParagraph();
      skippedStructuredResult = true;
      index += 2;
      while (index < lines.length && isMarkdownTableRow(lines[index])) {
        index += 1;
      }
      continue;
    }

    if (isMarkdownListItem(line)) {
      flushParagraph();
      skippedStructuredResult = true;
      index += 1;
      while (index < lines.length) {
        const currentLine = lines[index];
        if (!currentLine.trim()) {
          index += 1;
          break;
        }
        if (isMarkdownListItem(currentLine) || /^\s{2,}\S/.test(currentLine)) {
          index += 1;
          continue;
        }
        break;
      }
      continue;
    }

    paragraphLines.push(line);
    index += 1;
  }

  flushParagraph();
  return { after, before };
}

function normalizeAssistantMarkdown(content: string): string {
  return content
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .trim();
}

function isMarkdownListItem(line: string): boolean {
  return /^\s*(?:[-*]\s+|\d+\.\s+)/.test(line);
}

function isMarkdownTableStart(lines: string[], index: number): boolean {
  return (
    index + 1 < lines.length &&
    isMarkdownTableRow(lines[index]) &&
    /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(lines[index + 1])
  );
}

function isMarkdownTableRow(line: string): boolean {
  return line.trim().startsWith("|") && line.trim().endsWith("|");
}

function parseMarkdownTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

function renderMarkdownTable(lines: string[], key: string): ReactNode {
  const headers = parseMarkdownTableRow(lines[0]);
  const rows = lines.slice(2).map(parseMarkdownTableRow);

  return (
    <ScrollableRegion className="chat-table-scroll" label="Result table" key={key}>
      <table className="chat-result-table">
        <thead>
          <tr>
            {headers.map((header, index) => (
              <th key={`${header}-${index}`}>{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={`row-${rowIndex}`}>
              {headers.map((_, columnIndex) => (
                <td key={`cell-${rowIndex}-${columnIndex}`}>{row[columnIndex] ?? ""}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollableRegion>
  );
}
