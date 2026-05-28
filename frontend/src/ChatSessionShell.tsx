import { CheckCircle2, MessageSquareText, Plus, Send, Trash2 } from "lucide-react";
import type { FormEvent } from "react";

import type { ChatMessage, ChatSession } from "./types";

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
  deletingChatSessionIds: string[];
  isChatReady: boolean;
  isCreatingChatSession: boolean;
  isCreatingChatMessage: boolean;
  isLoadingChatMessages: boolean;
  isLoadingChatSessions: boolean;
  messageError: string | null;
  onChatMessageDraftChange: (message: string) => void;
  onChatSessionTitleChange: (title: string) => void;
  onCreateChatMessage: (event: FormEvent<HTMLFormElement>) => void;
  onCreateChatSession: (event: FormEvent<HTMLFormElement>) => void;
  onDeleteChatSession: (session: ChatSession) => void;
  onSelectChatSession: (session: ChatSession) => void;
  selectedChatSession: ChatSession | null;
};

export function ChatSessionShell({
  canCreateSession,
  chatMessageDraft,
  chatMessages,
  chatSessionTitle,
  chatSessions,
  chatSetupRequirements,
  deletingChatSessionIds,
  isChatReady,
  isCreatingChatMessage,
  isCreatingChatSession,
  isLoadingChatMessages,
  isLoadingChatSessions,
  messageError,
  onChatMessageDraftChange,
  onCreateChatMessage,
  onChatSessionTitleChange,
  onCreateChatSession,
  onDeleteChatSession,
  onSelectChatSession,
  selectedChatSession,
}: ChatSessionShellProps) {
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
                  <div className="chat-message-list" aria-live="polite">
                    {isLoadingChatMessages ? (
                      <p className="empty-state">Loading messages...</p>
                    ) : null}
                    {!isLoadingChatMessages && chatMessages.length === 0 ? (
                      <p className="empty-state">No messages yet.</p>
                    ) : null}
                    {chatMessages.map((message) => (
                      <article className={`chat-message ${message.role}`} key={message.id}>
                        <span>{message.role}</span>
                        <p>{message.content}</p>
                        <small>{new Date(message.created_at).toLocaleString()}</small>
                      </article>
                    ))}
                  </div>
                  <form className="chat-message-form" onSubmit={onCreateChatMessage}>
                    <textarea
                      aria-label="Chat message"
                      onChange={(event) => onChatMessageDraftChange(event.target.value)}
                      placeholder="Ask a question about your connected database"
                      rows={3}
                      value={chatMessageDraft}
                    />
                    <button
                      className="primary-button compact"
                      disabled={!chatMessageDraft.trim() || isCreatingChatMessage}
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
