import { CheckCircle2, MessageSquareText, Plus, Trash2 } from "lucide-react";
import type { FormEvent } from "react";

import type { ChatSession } from "./types";

type ChatSetupRequirement = {
  isComplete: boolean;
  label: string;
  detail: string;
};

type ChatSessionShellProps = {
  canCreateSession: boolean;
  chatSessionTitle: string;
  chatSessions: ChatSession[];
  chatSetupRequirements: ChatSetupRequirement[];
  deletingChatSessionIds: string[];
  isChatReady: boolean;
  isCreatingChatSession: boolean;
  isLoadingChatSessions: boolean;
  onChatSessionTitleChange: (title: string) => void;
  onCreateChatSession: (event: FormEvent<HTMLFormElement>) => void;
  onDeleteChatSession: (session: ChatSession) => void;
  onSelectChatSession: (session: ChatSession) => void;
  selectedChatSession: ChatSession | null;
};

export function ChatSessionShell({
  canCreateSession,
  chatSessionTitle,
  chatSessions,
  chatSetupRequirements,
  deletingChatSessionIds,
  isChatReady,
  isCreatingChatSession,
  isLoadingChatSessions,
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
                <div className="chat-empty-surface">
                  <p className="empty-state">No messages yet.</p>
                </div>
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
