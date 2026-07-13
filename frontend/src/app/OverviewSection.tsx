import { Plus, Trash2 } from "lucide-react";

import { getWorkspaceInitials } from "../lib/workspace";
import type {
  ChatSession,
  DatabaseConnection,
  LlmProviderConnection,
  ResponseLanguage,
  Workspace,
} from "../types";
import type { WorkspacesModel } from "./useWorkspaces";

const RESPONSE_LANGUAGE_OPTIONS: { value: ResponseLanguage; label: string }[] = [
  { value: "auto", label: "Auto (match the question)" },
  { value: "tr", label: "Türkçe" },
  { value: "en", label: "English" },
];

export function OverviewSection({
  workspacesModel,
  llmConnections,
  databaseConnections,
  chatSessions,
}: {
  workspacesModel: WorkspacesModel;
  llmConnections: LlmProviderConnection[];
  databaseConnections: DatabaseConnection[];
  chatSessions: ChatSession[];
}) {
  const {
    workspaces,
    selectedWorkspace,
    setSelectedWorkspace,
    workspaceName,
    setWorkspaceName,
    isLoadingWorkspaces,
    isCreatingWorkspace,
    deletingWorkspaceIds,
    isUpdatingResponseLanguage,
    isUpdatingImprovementTelemetry,
    workspaceError,
    handleCreateWorkspace,
    handleDeleteWorkspace,
    handleUpdateResponseLanguage,
    handleUpdateImprovementTelemetryEnabled,
  } = workspacesModel;

  return (
    <section className="workspace-layout" id="overview" aria-label="Workspace setup">
      <section className="workspace-panel" aria-label="Workspace selection">
        <div className="panel-header">
          <div>
            <p className="eyebrow">Workspace</p>
            <h3>Select or create a workspace</h3>
          </div>
          <span>{workspaces.length}</span>
        </div>

        {workspaceError ? <p className="form-error">{workspaceError}</p> : null}

        <form className="workspace-form" onSubmit={handleCreateWorkspace}>
          <input
            aria-label="Workspace name"
            onChange={(event) => setWorkspaceName(event.target.value)}
            placeholder="Acme analytics"
            value={workspaceName}
          />
          <button
            className="primary-button compact"
            disabled={isCreatingWorkspace || !workspaceName.trim()}
            type="submit"
          >
            <Plus size={17} />
            {isCreatingWorkspace ? "Creating" : "Create"}
          </button>
        </form>

        <div className="workspace-list">
          {isLoadingWorkspaces ? <p className="empty-state">Loading workspaces...</p> : null}
          {!isLoadingWorkspaces && workspaces.length === 0 ? (
            <p className="empty-state">Create your first workspace to continue setup.</p>
          ) : null}
          {workspaces.map((workspace: Workspace) => (
            <article
              className={selectedWorkspace?.id === workspace.id ? "active" : ""}
              key={workspace.id}
            >
              <button onClick={() => setSelectedWorkspace(workspace)} type="button">
                <span>{getWorkspaceInitials(workspace.name)}</span>
                <div>
                  <strong>{workspace.name}</strong>
                  <small>{workspace.role}</small>
                </div>
              </button>
              <button
                aria-label={`Delete ${workspace.name}`}
                className="workspace-delete-button"
                disabled={
                  workspace.role !== "owner" || deletingWorkspaceIds.includes(workspace.id)
                }
                onClick={() => void handleDeleteWorkspace(workspace)}
                type="button"
              >
                <Trash2 size={16} />
              </button>
            </article>
          ))}
        </div>
      </section>

      <section className="workspace-summary" aria-label="Selected workspace summary">
        <p className="eyebrow">Selected workspace</p>
        {selectedWorkspace ? (
          <>
            <div className="workspace-hero">
              <span>{getWorkspaceInitials(selectedWorkspace.name)}</span>
              <div>
                <h2>{selectedWorkspace.name}</h2>
                <p>{selectedWorkspace.slug}</p>
              </div>
            </div>
            <div className="workspace-settings" aria-label="Workspace settings">
              <label htmlFor="workspace-response-language">
                Answer language
                <select
                  disabled={selectedWorkspace.role !== "owner" || isUpdatingResponseLanguage}
                  id="workspace-response-language"
                  onChange={(event) =>
                    void handleUpdateResponseLanguage(
                      selectedWorkspace,
                      event.target.value as ResponseLanguage,
                    )
                  }
                  value={selectedWorkspace.response_language}
                >
                  {RESPONSE_LANGUAGE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <small>
                {selectedWorkspace.role === "owner"
                  ? "Language the assistant answers in for this workspace."
                  : "Only the workspace owner can change the answer language."}
              </small>
              <label
                className="workspace-toggle"
                htmlFor="workspace-improvement-telemetry"
              >
                <input
                  checked={selectedWorkspace.improvement_telemetry_enabled}
                  disabled={
                    selectedWorkspace.role !== "owner" || isUpdatingImprovementTelemetry
                  }
                  id="workspace-improvement-telemetry"
                  onChange={(event) =>
                    void handleUpdateImprovementTelemetryEnabled(
                      selectedWorkspace,
                      event.target.checked,
                    )
                  }
                  type="checkbox"
                />
                <span>Share improvement telemetry</span>
              </label>
              <small>
                {selectedWorkspace.role === "owner"
                  ? "Metadata-only signals (edited-SQL diffs, chip clicks, chart overrides, repair pairs). No result rows are ever captured."
                  : "Only the workspace owner can change the improvement telemetry setting."}
              </small>
            </div>
            <div className="workspace-summary-details">
              <div>
                <strong>{llmConnections.length}</strong>
                <span>LLM providers</span>
              </div>
              <div>
                <strong>{databaseConnections.length}</strong>
                <span>Databases</span>
              </div>
              <div>
                <strong>{chatSessions.length}</strong>
                <span>Chat sessions</span>
              </div>
            </div>
            <div className="workspace-activity-list" aria-label="Workspace readiness">
              <p className="eyebrow">Setup signals</p>
              <div>
                <span className={llmConnections.length > 0 ? "ready" : ""} />
                <strong>LLM provider</strong>
                <small>
                  {llmConnections.length > 0
                    ? `${llmConnections.length} connected`
                    : "Connect a provider"}
                </small>
              </div>
              <div>
                <span className={databaseConnections.length > 0 ? "ready" : ""} />
                <strong>Database</strong>
                <small>
                  {databaseConnections.length > 0
                    ? `${databaseConnections.length} connected`
                    : "Connect a database"}
                </small>
              </div>
              <div>
                <span className={chatSessions.length > 0 ? "ready" : ""} />
                <strong>Chat sessions</strong>
                <small>
                  {chatSessions.length > 0
                    ? `${chatSessions.length} active`
                    : "Create a session"}
                </small>
              </div>
            </div>
          </>
        ) : (
          <p className="empty-state">No workspace selected yet.</p>
        )}
      </section>
    </section>
  );
}
