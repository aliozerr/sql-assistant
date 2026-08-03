import { Check, Lock, Plus, Server, Shield, Sparkles, Trash2 } from "lucide-react";

import { ConnectionList } from "../ConnectionList";
import { FormError } from "../FormError";
import { describeAccessState, grantDisplayName } from "../lib/connectionAccess";
import {
  describePolicyRuleCount,
  formatPolicyRuleTarget,
  policyColumnSuggestions,
  policyRuleTypeLabel,
  policyTableSuggestions,
} from "../lib/dataAccessPolicy";
import type { DatabaseProviderType, LlmProviderType, Workspace } from "../types";
import { AccessNotice } from "./AccessNotice";
import type { ConnectionsAdminModel } from "./useConnectionsAdmin";

export function ConnectionsSection({
  model,
  selectedWorkspace,
  canManageSelectedWorkspace,
}: {
  model: ConnectionsAdminModel;
  selectedWorkspace: Workspace | null;
  canManageSelectedWorkspace: boolean;
}) {
  const {
    capabilities,
    llmConnections,
    databaseConnections,
    connectionError,
    connectionTestResults,
    testingConnectionIds,
    deletingConnectionIds,
    isLoadingConnections,
    isSavingLlmConnection,
    isSavingDatabaseConnection,
    editingLlmConnectionId,
    editingDatabaseConnectionId,
    accessEditorConnectionId,
    connectionAccess,
    connectionAccessError,
    isLoadingConnectionAccess,
    isUpdatingConnectionAccess,
    grantMemberUserId,
    setGrantMemberUserId,
    policyEditorConnectionId,
    policyRules,
    policyRulesError,
    isLoadingPolicyRules,
    isUpdatingPolicyRules,
    policyRuleType,
    setPolicyRuleType,
    policyRuleTableName,
    setPolicyRuleTableName,
    policyRuleColumnName,
    setPolicyRuleColumnName,
    llmForm,
    setLlmForm,
    databaseForm,
    setDatabaseForm,
    selectedLlmCapability,
    selectedDatabaseCapability,
    shouldShowLlmBaseUrl,
    llmApiKeyRequired,
    isSqliteDatabase,
    accessEditorConnection,
    availableGrantMembers,
    policyEditorConnection,
    policyEditorSchema,
    policyRuleDraftError,
    resetLlmConnectionForm,
    resetDatabaseConnectionForm,
    startEditingLlmConnection,
    startEditingDatabaseConnection,
    handleSaveLlmConnection,
    handleSaveDatabaseConnection,
    closeConnectionAccessEditor,
    openConnectionAccessEditor,
    handleToggleConnectionAccessRestricted,
    handleGrantConnectionAccess,
    handleRevokeConnectionAccess,
    closeConnectionPolicyEditor,
    openConnectionPolicyEditor,
    handleCreatePolicyRule,
    handleDeletePolicyRule,
    handleTestConnection,
    handleDeleteConnection,
  } = model;

  return (
    <section className="connection-setup" id="connections" aria-label="Connection setup">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Connections</p>
          <h3>Connect providers for {selectedWorkspace?.name ?? "a workspace"}</h3>
        </div>
        {isLoadingConnections ? <span>Loading</span> : null}
      </div>

      {connectionError ? <FormError>{connectionError}</FormError> : null}

      {!canManageSelectedWorkspace ? (
        <AccessNotice message="Workspace admin access is required to manage provider and database connections." />
      ) : (
        <div className="connection-grid">
          <form className="connection-card" onSubmit={handleSaveLlmConnection}>
            <div className="connection-card-header">
              <span>
                <Sparkles size={18} />
              </span>
              <div>
                <h3>LLM provider</h3>
                <p>
                  {editingLlmConnectionId
                    ? "Editing connection"
                    : `${llmConnections.length} connected`}
                </p>
              </div>
            </div>

            <label>
              Name
              <input
                onChange={(event) => setLlmForm({ ...llmForm, name: event.target.value })}
                placeholder="OpenAI production"
                required
                value={llmForm.name}
              />
            </label>

            <label>
              Provider
              <select
                onChange={(event) => {
                  const providerType = event.target.value as LlmProviderType;
                  const providerCapability = capabilities?.llm_providers.find(
                    (provider) => provider.provider_type === providerType,
                  );
                  setLlmForm({
                    ...llmForm,
                    providerType,
                    baseUrl: providerCapability?.default_base_url ?? "",
                    defaultModel: providerCapability?.default_model ?? "",
                  });
                }}
                value={llmForm.providerType}
              >
                {(capabilities?.llm_providers ?? []).map((provider) => (
                  <option key={provider.provider_type} value={provider.provider_type}>
                    {provider.label}
                  </option>
                ))}
              </select>
            </label>

            <label>
              {llmApiKeyRequired ? "API key" : "API key (optional)"}
              <input
                onChange={(event) =>
                  setLlmForm({ ...llmForm, apiKey: event.target.value })
                }
                placeholder={
                  editingLlmConnectionId
                    ? "Leave blank to keep current key"
                    : llmApiKeyRequired
                      ? "Stored encrypted"
                      : "Not required for local models"
                }
                required={editingLlmConnectionId === null && llmApiKeyRequired}
                type="password"
                value={llmForm.apiKey}
              />
            </label>

            <div className={shouldShowLlmBaseUrl ? "field-row" : undefined}>
              {shouldShowLlmBaseUrl ? (
                <label>
                  Base URL
                  <input
                    disabled={selectedLlmCapability?.supports_custom_base_url === false}
                    onChange={(event) =>
                      setLlmForm({ ...llmForm, baseUrl: event.target.value })
                    }
                    placeholder={
                      selectedLlmCapability?.default_base_url ??
                      (selectedLlmCapability?.supports_custom_base_url
                        ? "Optional"
                        : "Managed")
                    }
                    value={llmForm.baseUrl}
                  />
                </label>
              ) : null}
              <label>
                Model
                <input
                  onChange={(event) =>
                    setLlmForm({ ...llmForm, defaultModel: event.target.value })
                  }
                  placeholder="Required"
                  value={llmForm.defaultModel}
                />
              </label>
            </div>

            <div className="connection-form-actions">
              <button
                className="primary-button compact"
                disabled={
                  selectedWorkspace === null ||
                  isSavingLlmConnection ||
                  !llmForm.name.trim() ||
                  !llmForm.defaultModel.trim() ||
                  (editingLlmConnectionId === null && llmApiKeyRequired && !llmForm.apiKey)
                }
                type="submit"
              >
                {editingLlmConnectionId ? <Check size={17} /> : <Plus size={17} />}
                {isSavingLlmConnection
                  ? "Saving"
                  : editingLlmConnectionId
                    ? "Update and test"
                    : "Save and test"}
              </button>
              {editingLlmConnectionId ? (
                <button
                  className="ghost-button compact"
                  onClick={resetLlmConnectionForm}
                  type="button"
                >
                  Cancel
                </button>
              ) : null}
            </div>

            <ConnectionList
              emptyText="No LLM providers yet."
              items={llmConnections.map((connection) => ({
                id: connection.id,
                label: connection.name,
                meta: connection.provider_type,
                result: connectionTestResults[connection.id],
                isTesting: testingConnectionIds.includes(connection.id),
                isDeleting: deletingConnectionIds.includes(connection.id),
              }))}
              onTest={(connectionId) => void handleTestConnection("llm", connectionId)}
              onEdit={startEditingLlmConnection}
              onDelete={(connectionId, connectionName) =>
                void handleDeleteConnection("llm", connectionId, connectionName)
              }
            />
          </form>

          <form className="connection-card" onSubmit={handleSaveDatabaseConnection}>
            <div className="connection-card-header">
              <span>
                <Server size={18} />
              </span>
              <div>
                <h3>Database</h3>
                <p>
                  {editingDatabaseConnectionId
                    ? "Editing connection"
                    : `${databaseConnections.length} connected`}
                </p>
              </div>
            </div>

            <label>
              Name
              <input
                onChange={(event) =>
                  setDatabaseForm({ ...databaseForm, name: event.target.value })
                }
                placeholder="Production analytics"
                required
                value={databaseForm.name}
              />
            </label>

            <div className="field-row">
              <label>
                Provider
                <select
                  onChange={(event) => {
                    const providerType = event.target.value as DatabaseProviderType;
                    const providerCapability = capabilities?.database_providers.find(
                      (provider) => provider.provider_type === providerType,
                    );
                    setDatabaseForm({
                      ...databaseForm,
                      providerType,
                      host: providerType === "sqlite" ? "" : databaseForm.host,
                      port: providerCapability?.default_port?.toString() ?? "",
                      username:
                        providerType === "sqlite" ? "" : databaseForm.username,
                      password:
                        providerType === "sqlite" ? "" : databaseForm.password,
                    });
                  }}
                  value={databaseForm.providerType}
                >
                  {(capabilities?.database_providers ?? []).map((provider) => (
                    <option key={provider.provider_type} value={provider.provider_type}>
                      {provider.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Database
                <input
                  onChange={(event) =>
                    setDatabaseForm({
                      ...databaseForm,
                      databaseName: event.target.value,
                    })
                  }
                  placeholder={isSqliteDatabase ? "/tmp/analytics.db" : "analytics"}
                  required
                  value={databaseForm.databaseName}
                />
              </label>
            </div>

            {isSqliteDatabase ? (
              <p className="form-hint">
                SQLite uses only the database file path. Network credentials are not
                needed.
              </p>
            ) : (
              <>
                <div className="field-row">
                  <label>
                    Host
                    <input
                      onChange={(event) =>
                        setDatabaseForm({ ...databaseForm, host: event.target.value })
                      }
                      placeholder="localhost"
                      required
                      value={databaseForm.host}
                    />
                  </label>
                  <label>
                    Port
                    <input
                      inputMode="numeric"
                      onChange={(event) =>
                        setDatabaseForm({ ...databaseForm, port: event.target.value })
                      }
                      placeholder={
                        selectedDatabaseCapability?.default_port?.toString() ?? ""
                      }
                      value={databaseForm.port}
                    />
                  </label>
                </div>

                <div className="field-row">
                  <label>
                    Username
                    <input
                      onChange={(event) =>
                        setDatabaseForm({
                          ...databaseForm,
                          username: event.target.value,
                        })
                      }
                      placeholder="Optional"
                      value={databaseForm.username}
                    />
                  </label>
                  <label>
                    Password
                    <input
                      onChange={(event) =>
                        setDatabaseForm({
                          ...databaseForm,
                          password: event.target.value,
                        })
                      }
                      placeholder={
                        editingDatabaseConnectionId
                          ? "Leave blank to keep current password"
                          : "Stored encrypted"
                      }
                      type="password"
                      value={databaseForm.password}
                    />
                  </label>
                </div>
              </>
            )}

            <div className="connection-form-actions">
              <button
                className="primary-button compact"
                disabled={
                  selectedWorkspace === null ||
                  isSavingDatabaseConnection ||
                  !databaseForm.name.trim() ||
                  !databaseForm.databaseName.trim()
                }
                type="submit"
              >
                {editingDatabaseConnectionId ? <Check size={17} /> : <Plus size={17} />}
                {isSavingDatabaseConnection
                  ? "Saving"
                  : editingDatabaseConnectionId
                    ? "Update and test"
                    : "Save and test"}
              </button>
              {editingDatabaseConnectionId ? (
                <button
                  className="ghost-button compact"
                  onClick={resetDatabaseConnectionForm}
                  type="button"
                >
                  Cancel
                </button>
              ) : null}
            </div>

            <ConnectionList
              emptyText="No databases yet."
              items={databaseConnections.map((connection) => ({
                id: connection.id,
                label: connection.name,
                meta: connection.provider_type,
                result: connectionTestResults[connection.id],
                isTesting: testingConnectionIds.includes(connection.id),
                isDeleting: deletingConnectionIds.includes(connection.id),
                isRestricted: connection.access_restricted === true,
              }))}
              onTest={(connectionId) => void handleTestConnection("database", connectionId)}
              onEdit={startEditingDatabaseConnection}
              onDelete={(connectionId, connectionName) =>
                void handleDeleteConnection("database", connectionId, connectionName)
              }
              onManageAccess={(connectionId) =>
                void openConnectionAccessEditor(connectionId)
              }
              onManagePolicy={(connectionId) =>
                void openConnectionPolicyEditor(connectionId)
              }
            />
          </form>

          {accessEditorConnectionId !== null ? (
            <div className="connection-card" aria-label="Connection access">
              <div className="connection-card-header">
                <span>
                  <Lock size={18} />
                </span>
                <div>
                  <h3>Connection access</h3>
                  <p>
                    {accessEditorConnection?.name ?? "Connection"}
                    {connectionAccess
                      ? ` · ${describeAccessState(
                          connectionAccess.access_restricted,
                          connectionAccess.grants.length,
                        )}`
                      : ""}
                  </p>
                </div>
              </div>

              {connectionAccessError ? (
                <FormError>{connectionAccessError}</FormError>
              ) : null}
              {isLoadingConnectionAccess ? (
                <p className="empty-state">Loading access...</p>
              ) : null}

              {connectionAccess ? (
                <>
                  <label className="connection-access-toggle">
                    <input
                      checked={connectionAccess.access_restricted}
                      disabled={isUpdatingConnectionAccess}
                      onChange={(event) =>
                        void handleToggleConnectionAccessRestricted(event.target.checked)
                      }
                      type="checkbox"
                    />
                    Restrict access to selected members
                  </label>
                  <p className="form-hint">
                    Owners and admins always keep access. When restricted, other
                    members can only see and query this connection if they are
                    granted below.
                  </p>

                  {connectionAccess.access_restricted ? (
                    <>
                      <div className="field-row">
                        <label>
                          Grant member
                          <select
                            disabled={
                              isUpdatingConnectionAccess ||
                              availableGrantMembers.length === 0
                            }
                            onChange={(event) =>
                              setGrantMemberUserId(event.target.value)
                            }
                            value={grantMemberUserId}
                          >
                            <option value="">
                              {availableGrantMembers.length === 0
                                ? "No members to grant"
                                : "Select member"}
                            </option>
                            {availableGrantMembers.map((member) => (
                              <option key={member.user_id} value={member.user_id}>
                                {member.full_name ?? member.email}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                      <button
                        className="primary-button compact"
                        disabled={isUpdatingConnectionAccess || !grantMemberUserId}
                        onClick={() => void handleGrantConnectionAccess()}
                        type="button"
                      >
                        <Plus size={17} />
                        Grant access
                      </button>

                      {connectionAccess.grants.length === 0 ? (
                        <p className="empty-state">
                          No members granted yet. Only owners and admins can use
                          this connection.
                        </p>
                      ) : (
                        <div className="connection-list-compact">
                          {connectionAccess.grants.map((grant) => (
                            <article key={grant.user_id}>
                              <div className="connection-list-row">
                                <div>
                                  <strong>{grantDisplayName(grant)}</strong>
                                  <span>{grant.email}</span>
                                </div>
                                <div className="connection-row-actions">
                                  <button
                                    aria-label={`Revoke access for ${grant.email}`}
                                    className="connection-icon-button danger"
                                    disabled={isUpdatingConnectionAccess}
                                    onClick={() =>
                                      void handleRevokeConnectionAccess(grant.user_id)
                                    }
                                    type="button"
                                  >
                                    <Trash2 size={15} />
                                  </button>
                                </div>
                              </div>
                            </article>
                          ))}
                        </div>
                      )}
                    </>
                  ) : null}
                </>
              ) : null}

              <div className="connection-form-actions">
                <button
                  className="ghost-button compact"
                  onClick={closeConnectionAccessEditor}
                  type="button"
                >
                  Close
                </button>
              </div>
            </div>
          ) : null}

          {policyEditorConnectionId !== null ? (
            <div className="connection-card" aria-label="Data access policy">
              <div className="connection-card-header">
                <span>
                  <Shield size={18} />
                </span>
                <div>
                  <h3>Data access policy</h3>
                  <p>
                    {policyEditorConnection?.name ?? "Connection"}
                    {policyRules
                      ? ` · ${describePolicyRuleCount(policyRules.rules.length)}`
                      : ""}
                  </p>
                </div>
              </div>

              {policyRulesError ? (
                <FormError>{policyRulesError}</FormError>
              ) : null}
              {isLoadingPolicyRules ? (
                <p className="empty-state">Loading policy rules...</p>
              ) : null}

              {policyRules ? (
                <>
                  <p className="form-hint">
                    Deny rules block members from querying the named table or
                    column. Owners and admins always bypass them, and queries
                    that cannot be fully resolved are blocked whenever rules
                    exist.
                  </p>

                  <div className="field-row">
                    <label>
                      Rule type
                      <select
                        disabled={isUpdatingPolicyRules}
                        onChange={(event) =>
                          setPolicyRuleType(
                            event.target.value === "deny_column"
                              ? "deny_column"
                              : "deny_table",
                          )
                        }
                        value={policyRuleType}
                      >
                        <option value="deny_table">Deny table</option>
                        <option value="deny_column">Deny column</option>
                      </select>
                    </label>
                    <label>
                      Table
                      <input
                        disabled={isUpdatingPolicyRules}
                        list="policy-rule-table-suggestions"
                        onChange={(event) =>
                          setPolicyRuleTableName(event.target.value)
                        }
                        placeholder="orders"
                        value={policyRuleTableName}
                      />
                    </label>
                    {policyRuleType === "deny_column" ? (
                      <label>
                        Column
                        <input
                          disabled={isUpdatingPolicyRules}
                          list="policy-rule-column-suggestions"
                          onChange={(event) =>
                            setPolicyRuleColumnName(event.target.value)
                          }
                          placeholder="salary"
                          value={policyRuleColumnName}
                        />
                      </label>
                    ) : null}
                  </div>
                  <datalist id="policy-rule-table-suggestions">
                    {policyTableSuggestions(policyEditorSchema).map((tableName) => (
                      <option key={tableName} value={tableName} />
                    ))}
                  </datalist>
                  <datalist id="policy-rule-column-suggestions">
                    {policyColumnSuggestions(
                      policyEditorSchema,
                      policyRuleTableName,
                    ).map((columnName) => (
                      <option key={columnName} value={columnName} />
                    ))}
                  </datalist>
                  <button
                    className="primary-button compact"
                    disabled={isUpdatingPolicyRules || policyRuleDraftError !== null}
                    onClick={() => void handleCreatePolicyRule()}
                    type="button"
                  >
                    <Plus size={17} />
                    Add rule
                  </button>

                  {policyRules.rules.length === 0 ? (
                    <p className="empty-state">
                      No rules yet. Members can query everything this connection
                      exposes.
                    </p>
                  ) : (
                    <div className="connection-list-compact">
                      {policyRules.rules.map((rule) => (
                        <article key={rule.id}>
                          <div className="connection-list-row">
                            <div>
                              <strong>
                                {formatPolicyRuleTarget(rule)}
                                <span
                                  className="connection-policy-rule-badge"
                                  title={rule.rule_type}
                                >
                                  {policyRuleTypeLabel(rule.rule_type)}
                                </span>
                              </strong>
                              <span>
                                {rule.rule_type === "deny_table"
                                  ? "Members cannot read this table"
                                  : "Members cannot read this column"}
                              </span>
                            </div>
                            <div className="connection-row-actions">
                              <button
                                aria-label={`Delete rule for ${formatPolicyRuleTarget(rule)}`}
                                className="connection-icon-button danger"
                                disabled={isUpdatingPolicyRules}
                                onClick={() => void handleDeletePolicyRule(rule.id)}
                                type="button"
                              >
                                <Trash2 size={15} />
                              </button>
                            </div>
                          </div>
                        </article>
                      ))}
                    </div>
                  )}
                </>
              ) : null}

              <div className="connection-form-actions">
                <button
                  className="ghost-button compact"
                  onClick={closeConnectionPolicyEditor}
                  type="button"
                >
                  Close
                </button>
              </div>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
