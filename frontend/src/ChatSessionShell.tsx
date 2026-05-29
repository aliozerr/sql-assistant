import { CheckCircle2, MessageSquareText, Plus, Send, Trash2 } from "lucide-react";
import { useEffect, useRef } from "react";
import type { FormEvent, ReactNode } from "react";

import type { ChatMessage, ChatSession, DatabaseConnection, LlmProviderConnection } from "./types";

type PipelineBadgeTone = "neutral" | "success" | "warning" | "danger";

type PipelineBadge = {
  label: string;
  tone: PipelineBadgeTone;
  value: string;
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
  isChatReady: boolean;
  isCreatingChatSession: boolean;
  isCreatingChatMessage: boolean;
  isLoadingChatMessages: boolean;
  isLoadingChatSessions: boolean;
  llmConnections: LlmProviderConnection[];
  messageError: string | null;
  onChatMessageDraftChange: (message: string) => void;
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
};

export function ChatSessionShell({
  canCreateSession,
  chatMessageDraft,
  chatMessages,
  chatSessionTitle,
  chatSessions,
  chatSetupRequirements,
  databaseConnections,
  deletingChatSessionIds,
  isChatReady,
  isCreatingChatMessage,
  isCreatingChatSession,
  isLoadingChatMessages,
  isLoadingChatSessions,
  llmConnections,
  messageError,
  onChatMessageDraftChange,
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
}: ChatSessionShellProps) {
  const messageListRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const messageList = messageListRef.current;
    if (messageList === null) {
      return;
    }
    messageList.scrollTop = messageList.scrollHeight;
  }, [chatMessages, isCreatingChatMessage]);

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
            {chatSessions.length === 0 ? (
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
              <div>
                <MessageSquareText size={22} />
                <div>
                  <h3>{selectedChatSession.title}</h3>
                  <p>
                    {isChatReady
                      ? "This session is ready."
                      : "Complete the workspace setup before starting analysis."}
                  </p>
                </div>
              </div>
              {isChatReady ? (
                <>
                  {messageError ? <p className="form-error">{messageError}</p> : null}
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
                    {chatMessages.map((message) => (
                      <article className={`chat-message ${message.role}`} key={message.id}>
                        <span>{message.role}</span>
                        <PipelineStatusBadges message={message} />
                        <div className="chat-message-content">
                          {renderChatMessageContent(message.content)}
                        </div>
                        <small>{new Date(message.created_at).toLocaleString()}</small>
                      </article>
                    ))}
                  </div>
                  <form className="chat-message-form" onSubmit={onCreateChatMessage}>
                    <textarea
                      aria-label="Chat message"
                      onChange={(event) => onChatMessageDraftChange(event.target.value)}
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
  if (status === "answered" || status === "succeeded" || status === "loaded") {
    return "success";
  }
  if (status === "no_sql" || status === "pending" || status === "live") {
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

function renderChatMessageContent(content: string): ReactNode[] {
  const lines = content.split(/\r?\n/);
  const nodes: ReactNode[] = [];
  let paragraphLines: string[] = [];
  let index = 0;

  function flushParagraph(): void {
    const text = paragraphLines.join("\n").trim();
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
    <div className="chat-table-scroll" key={key}>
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
    </div>
  );
}
