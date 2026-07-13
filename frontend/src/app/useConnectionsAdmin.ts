import { Dispatch, FormEvent, SetStateAction, useEffect, useState } from "react";

import {
  ApiError,
  createDataAccessPolicyRule,
  createDatabaseConnection,
  createLlmProviderConnection,
  deleteDataAccessPolicyRule,
  deleteDatabaseConnection,
  deleteLlmProviderConnection,
  getDatabaseConnectionAccess,
  getProviderCapabilities,
  grantDatabaseConnectionAccess,
  listDataAccessPolicyRules,
  listDatabaseConnections,
  listLlmProviderConnections,
  listWorkspaceMembers,
  revokeDatabaseConnectionAccess,
  testDatabaseConnection,
  testLlmProviderConnection,
  updateDatabaseConnection,
  updateDatabaseConnectionAccess,
  updateLlmProviderConnection,
} from "../lib/api";
import { availableMembersForGrant } from "../lib/connectionAccess";
import { validatePolicyRuleDraft } from "../lib/dataAccessPolicy";
import type {
  ConnectionTestResponse,
  DataAccessPolicyRuleType,
  DataAccessPolicyRules,
  DatabaseConnection,
  DatabaseConnectionAccess,
  DatabaseProviderType,
  DatabaseRoutinesMetadata,
  DatabaseSchemaMetadata,
  LlmProviderConnection,
  LlmProviderType,
  ProviderCapabilities,
  Workspace,
  WorkspaceMember,
} from "../types";
import type { ConfirmFn, RefreshAuditLogs, WithAuthenticatedSession } from "./deps";

type UseConnectionsAdminOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  canManageSelectedWorkspace: boolean;
  accessToken: string;
  refreshAuditLogs: RefreshAuditLogs;
  confirm: ConfirmFn;
  // Database-inspection state shared with the metadata domain lives at the
  // composition root; connections initializes/clears it as connections change.
  metadataConnectionId: string;
  databaseSchema: DatabaseSchemaMetadata | null;
  setMetadataConnectionId: Dispatch<SetStateAction<string>>;
  setDatabaseSchema: Dispatch<SetStateAction<DatabaseSchemaMetadata | null>>;
  setDatabaseRoutines: Dispatch<SetStateAction<DatabaseRoutinesMetadata | null>>;
  // Clears the query-memory selection when the workspace loses its connections.
  resetQueryMemorySelection: () => void;
};

export function useConnectionsAdmin(options: UseConnectionsAdminOptions) {
  const {
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken,
    refreshAuditLogs,
    confirm,
    metadataConnectionId,
    databaseSchema,
    setMetadataConnectionId,
    setDatabaseSchema,
    setDatabaseRoutines,
    resetQueryMemorySelection,
  } = options;

  const [capabilities, setCapabilities] = useState<ProviderCapabilities | null>(null);
  const [llmConnections, setLlmConnections] = useState<LlmProviderConnection[]>([]);
  const [databaseConnections, setDatabaseConnections] = useState<DatabaseConnection[]>([]);
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const [connectionTestResults, setConnectionTestResults] = useState<
    Record<string, ConnectionTestResponse>
  >({});
  const [testingConnectionIds, setTestingConnectionIds] = useState<string[]>([]);
  const [deletingConnectionIds, setDeletingConnectionIds] = useState<string[]>([]);
  const [isLoadingConnections, setIsLoadingConnections] = useState(false);
  const [isSavingLlmConnection, setIsSavingLlmConnection] = useState(false);
  const [isSavingDatabaseConnection, setIsSavingDatabaseConnection] = useState(false);
  const [editingLlmConnectionId, setEditingLlmConnectionId] = useState<string | null>(null);
  const [editingDatabaseConnectionId, setEditingDatabaseConnectionId] = useState<string | null>(
    null,
  );
  const [accessEditorConnectionId, setAccessEditorConnectionId] = useState<string | null>(null);
  const [connectionAccess, setConnectionAccess] = useState<DatabaseConnectionAccess | null>(null);
  const [connectionAccessMembers, setConnectionAccessMembers] = useState<WorkspaceMember[]>([]);
  const [connectionAccessError, setConnectionAccessError] = useState<string | null>(null);
  const [isLoadingConnectionAccess, setIsLoadingConnectionAccess] = useState(false);
  const [isUpdatingConnectionAccess, setIsUpdatingConnectionAccess] = useState(false);
  const [grantMemberUserId, setGrantMemberUserId] = useState("");
  const [policyEditorConnectionId, setPolicyEditorConnectionId] = useState<string | null>(null);
  const [policyRules, setPolicyRules] = useState<DataAccessPolicyRules | null>(null);
  const [policyRulesError, setPolicyRulesError] = useState<string | null>(null);
  const [isLoadingPolicyRules, setIsLoadingPolicyRules] = useState(false);
  const [isUpdatingPolicyRules, setIsUpdatingPolicyRules] = useState(false);
  const [policyRuleType, setPolicyRuleType] = useState<DataAccessPolicyRuleType>("deny_table");
  const [policyRuleTableName, setPolicyRuleTableName] = useState("");
  const [policyRuleColumnName, setPolicyRuleColumnName] = useState("");

  const [llmForm, setLlmForm] = useState({
    name: "",
    providerType: "openai" as LlmProviderType,
    apiKey: "",
    baseUrl: "",
    defaultModel: "",
  });
  const [databaseForm, setDatabaseForm] = useState({
    name: "",
    providerType: "postgresql" as DatabaseProviderType,
    databaseName: "",
    host: "",
    port: "",
    username: "",
    password: "",
    sslMode: "",
  });

  const selectedLlmCapability = capabilities?.llm_providers.find(
    (provider) => provider.provider_type === llmForm.providerType,
  );
  const selectedDatabaseCapability = capabilities?.database_providers.find(
    (provider) => provider.provider_type === databaseForm.providerType,
  );
  const shouldShowLlmBaseUrl = selectedLlmCapability?.supports_custom_base_url === true;
  // Local model servers need no key; only require one when the provider does.
  const llmApiKeyRequired = selectedLlmCapability?.requires_api_key !== false;
  const isSqliteDatabase = databaseForm.providerType === "sqlite";
  const accessEditorConnection =
    databaseConnections.find((connection) => connection.id === accessEditorConnectionId) ?? null;
  const availableGrantMembers = connectionAccess
    ? availableMembersForGrant(connectionAccessMembers, connectionAccess.grants)
    : [];
  const policyEditorConnection =
    databaseConnections.find((connection) => connection.id === policyEditorConnectionId) ?? null;
  // Name suggestions come from the metadata section's schema snapshot, but only
  // when that snapshot belongs to the connection whose policy is being edited.
  const policyEditorSchema =
    policyEditorConnectionId !== null && metadataConnectionId === policyEditorConnectionId
      ? databaseSchema
      : null;
  const policyRuleDraftError = validatePolicyRuleDraft({
    ruleType: policyRuleType,
    tableName: policyRuleTableName,
    columnName: policyRuleColumnName,
  });

  function resetLlmConnectionForm(): void {
    const firstProvider = capabilities?.llm_providers[0];
    setEditingLlmConnectionId(null);
    setLlmForm({
      name: "",
      providerType: firstProvider?.provider_type ?? "openai",
      apiKey: "",
      baseUrl: firstProvider?.default_base_url ?? "",
      defaultModel: firstProvider?.default_model ?? "",
    });
  }

  function resetDatabaseConnectionForm(): void {
    const firstProvider = capabilities?.database_providers[0];
    setEditingDatabaseConnectionId(null);
    setDatabaseForm({
      name: "",
      providerType: firstProvider?.provider_type ?? "postgresql",
      databaseName: "",
      host: "",
      port: firstProvider?.default_port?.toString() ?? "",
      username: "",
      password: "",
      sslMode: "",
    });
  }

  function startEditingLlmConnection(connectionId: string): void {
    const connection = llmConnections.find(
      (currentConnection) => currentConnection.id === connectionId,
    );
    if (!connection) {
      return;
    }

    setConnectionError(null);
    setEditingLlmConnectionId(connection.id);
    setLlmForm({
      name: connection.name,
      providerType: connection.provider_type,
      apiKey: "",
      baseUrl: connection.base_url ?? "",
      defaultModel: connection.default_model ?? "",
    });
  }

  function startEditingDatabaseConnection(connectionId: string): void {
    const connection = databaseConnections.find(
      (currentConnection) => currentConnection.id === connectionId,
    );
    if (!connection) {
      return;
    }

    setConnectionError(null);
    setEditingDatabaseConnectionId(connection.id);
    setDatabaseForm({
      name: connection.name,
      providerType: connection.provider_type,
      databaseName: connection.database_name ?? "",
      host: connection.host ?? "",
      port: connection.port?.toString() ?? "",
      username: connection.username ?? "",
      password: "",
      sslMode: connection.ssl_mode ?? "",
    });
  }

  useEffect(() => {
    let isMounted = true;

    async function loadCapabilities() {
      try {
        const providerCapabilities = await getProviderCapabilities();
        if (!isMounted) {
          return;
        }
        setCapabilities(providerCapabilities);
        setLlmForm((currentForm) => ({
          ...currentForm,
          providerType: providerCapabilities.llm_providers[0]?.provider_type ?? "openai",
          baseUrl: providerCapabilities.llm_providers[0]?.default_base_url ?? "",
          defaultModel: providerCapabilities.llm_providers[0]?.default_model ?? "",
        }));
        setDatabaseForm((currentForm) => ({
          ...currentForm,
          providerType: providerCapabilities.database_providers[0]?.provider_type ?? "postgresql",
          port: providerCapabilities.database_providers[0]?.default_port?.toString() ?? "",
        }));
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setConnectionError(
          error instanceof ApiError ? error.message : "Could not load provider options.",
        );
      }
    }

    void loadCapabilities();

    return () => {
      isMounted = false;
    };
  }, []);

  useEffect(() => {
    let isMounted = true;

    async function loadConnections(workspace: Workspace) {
      setConnectionError(null);
      setIsLoadingConnections(true);

      try {
        const [llmConnectionList, databaseConnectionList] = await Promise.all([
          withAuthenticatedSession((token) => listLlmProviderConnections(token, workspace.id)),
          withAuthenticatedSession((token) => listDatabaseConnections(token, workspace.id)),
        ]);
        if (!isMounted) {
          return;
        }
        setLlmConnections(llmConnectionList);
        setDatabaseConnections(databaseConnectionList);
        setMetadataConnectionId((currentConnectionId) => {
          if (databaseConnectionList.some((connection) => connection.id === currentConnectionId)) {
            return currentConnectionId;
          }
          return databaseConnectionList[0]?.id ?? "";
        });
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setConnectionError(
          error instanceof ApiError ? error.message : "Could not load connections.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingConnections(false);
        }
      }
    }

    if (selectedWorkspace === null) {
      setLlmConnections([]);
      setDatabaseConnections([]);
      setMetadataConnectionId("");
      resetQueryMemorySelection();
      setDatabaseSchema(null);
      setDatabaseRoutines(null);
      setConnectionError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadConnections(selectedWorkspace);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accessToken, selectedWorkspace]);

  async function handleSaveLlmConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setConnectionError(null);
    setIsSavingLlmConnection(true);

    try {
      const payload = {
        name: llmForm.name.trim(),
        provider_type: llmForm.providerType,
        api_key: llmForm.apiKey || null,
        base_url: selectedLlmCapability?.supports_custom_base_url
          ? llmForm.baseUrl.trim() || null
          : null,
        default_model: llmForm.defaultModel.trim(),
      };
      const connection = await withAuthenticatedSession((token) =>
        editingLlmConnectionId
          ? updateLlmProviderConnection(token, selectedWorkspace.id, editingLlmConnectionId, payload)
          : createLlmProviderConnection(token, selectedWorkspace.id, {
              ...payload,
              api_key: llmForm.apiKey,
            }),
      );
      setLlmConnections((currentConnections) =>
        editingLlmConnectionId
          ? currentConnections.map((currentConnection) =>
              currentConnection.id === connection.id ? connection : currentConnection,
            )
          : [...currentConnections, connection],
      );
      await refreshAuditLogs();
      await handleTestConnection("llm", connection.id);
      resetLlmConnectionForm();
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not save LLM provider.",
      );
    } finally {
      setIsSavingLlmConnection(false);
    }
  }

  async function handleSaveDatabaseConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setConnectionError(null);
    setIsSavingDatabaseConnection(true);

    try {
      const payload = {
        name: databaseForm.name.trim(),
        provider_type: databaseForm.providerType,
        database_name: databaseForm.databaseName.trim(),
        host: isSqliteDatabase ? null : databaseForm.host.trim() || null,
        port: isSqliteDatabase ? null : databaseForm.port ? Number(databaseForm.port) : null,
        username: isSqliteDatabase ? null : databaseForm.username.trim() || null,
        password: isSqliteDatabase ? null : databaseForm.password || null,
        ssl_mode: isSqliteDatabase ? null : databaseForm.sslMode.trim() || null,
      };
      const connection = await withAuthenticatedSession((token) =>
        editingDatabaseConnectionId
          ? updateDatabaseConnection(
              token,
              selectedWorkspace.id,
              editingDatabaseConnectionId,
              payload,
            )
          : createDatabaseConnection(token, selectedWorkspace.id, payload),
      );
      setDatabaseConnections((currentConnections) =>
        editingDatabaseConnectionId
          ? currentConnections.map((currentConnection) =>
              currentConnection.id === connection.id ? connection : currentConnection,
            )
          : [...currentConnections, connection],
      );
      setMetadataConnectionId((currentConnectionId) => currentConnectionId || connection.id);
      await refreshAuditLogs();
      await handleTestConnection("database", connection.id);
      resetDatabaseConnectionForm();
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not save database connection.",
      );
    } finally {
      setIsSavingDatabaseConnection(false);
    }
  }

  function closeConnectionAccessEditor(): void {
    setAccessEditorConnectionId(null);
    setConnectionAccess(null);
    setConnectionAccessMembers([]);
    setConnectionAccessError(null);
    setIsLoadingConnectionAccess(false);
    setIsUpdatingConnectionAccess(false);
    setGrantMemberUserId("");
  }

  async function openConnectionAccessEditor(connectionId: string): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }
    if (accessEditorConnectionId === connectionId) {
      closeConnectionAccessEditor();
      return;
    }

    setAccessEditorConnectionId(connectionId);
    setConnectionAccess(null);
    setConnectionAccessMembers([]);
    setConnectionAccessError(null);
    setGrantMemberUserId("");
    setIsLoadingConnectionAccess(true);
    try {
      const [access, members] = await withAuthenticatedSession((token) =>
        Promise.all([
          getDatabaseConnectionAccess(token, selectedWorkspace.id, connectionId),
          listWorkspaceMembers(token, selectedWorkspace.id),
        ]),
      );
      setConnectionAccess(access);
      setConnectionAccessMembers(members);
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not load connection access.",
      );
    } finally {
      setIsLoadingConnectionAccess(false);
    }
  }

  function applyConnectionAccess(access: DatabaseConnectionAccess): void {
    setConnectionAccess(access);
    setDatabaseConnections((currentConnections) =>
      currentConnections.map((connection) =>
        connection.id === access.database_connection_id
          ? { ...connection, access_restricted: access.access_restricted }
          : connection,
      ),
    );
  }

  async function handleToggleConnectionAccessRestricted(accessRestricted: boolean): Promise<void> {
    if (selectedWorkspace === null || accessEditorConnectionId === null) {
      return;
    }

    setIsUpdatingConnectionAccess(true);
    setConnectionAccessError(null);
    try {
      const access = await withAuthenticatedSession((token) =>
        updateDatabaseConnectionAccess(
          token,
          selectedWorkspace.id,
          accessEditorConnectionId,
          accessRestricted,
        ),
      );
      applyConnectionAccess(access);
      await refreshAuditLogs();
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not update connection access.",
      );
    } finally {
      setIsUpdatingConnectionAccess(false);
    }
  }

  async function handleGrantConnectionAccess(): Promise<void> {
    if (selectedWorkspace === null || accessEditorConnectionId === null || !grantMemberUserId) {
      return;
    }

    setIsUpdatingConnectionAccess(true);
    setConnectionAccessError(null);
    try {
      const access = await withAuthenticatedSession((token) =>
        grantDatabaseConnectionAccess(
          token,
          selectedWorkspace.id,
          accessEditorConnectionId,
          grantMemberUserId,
        ),
      );
      applyConnectionAccess(access);
      setGrantMemberUserId("");
      await refreshAuditLogs();
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not grant connection access.",
      );
    } finally {
      setIsUpdatingConnectionAccess(false);
    }
  }

  async function handleRevokeConnectionAccess(userId: string): Promise<void> {
    if (selectedWorkspace === null || accessEditorConnectionId === null) {
      return;
    }

    setIsUpdatingConnectionAccess(true);
    setConnectionAccessError(null);
    try {
      const access = await withAuthenticatedSession((token) =>
        revokeDatabaseConnectionAccess(
          token,
          selectedWorkspace.id,
          accessEditorConnectionId,
          userId,
        ),
      );
      applyConnectionAccess(access);
      await refreshAuditLogs();
    } catch (error) {
      setConnectionAccessError(
        error instanceof ApiError ? error.message : "Could not revoke connection access.",
      );
    } finally {
      setIsUpdatingConnectionAccess(false);
    }
  }

  function closeConnectionPolicyEditor(): void {
    setPolicyEditorConnectionId(null);
    setPolicyRules(null);
    setPolicyRulesError(null);
    setIsLoadingPolicyRules(false);
    setIsUpdatingPolicyRules(false);
    setPolicyRuleType("deny_table");
    setPolicyRuleTableName("");
    setPolicyRuleColumnName("");
  }

  async function openConnectionPolicyEditor(connectionId: string): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }
    if (policyEditorConnectionId === connectionId) {
      closeConnectionPolicyEditor();
      return;
    }

    closeConnectionPolicyEditor();
    setPolicyEditorConnectionId(connectionId);
    setIsLoadingPolicyRules(true);
    try {
      const rules = await withAuthenticatedSession((token) =>
        listDataAccessPolicyRules(token, selectedWorkspace.id, connectionId),
      );
      setPolicyRules(rules);
    } catch (error) {
      setPolicyRulesError(
        error instanceof ApiError ? error.message : "Could not load the data access policy.",
      );
    } finally {
      setIsLoadingPolicyRules(false);
    }
  }

  async function handleCreatePolicyRule(): Promise<void> {
    if (
      selectedWorkspace === null ||
      policyEditorConnectionId === null ||
      policyRuleDraftError !== null
    ) {
      return;
    }

    setIsUpdatingPolicyRules(true);
    setPolicyRulesError(null);
    try {
      const rules = await withAuthenticatedSession((token) =>
        createDataAccessPolicyRule(token, selectedWorkspace.id, policyEditorConnectionId, {
          rule_type: policyRuleType,
          table_name: policyRuleTableName,
          ...(policyRuleType === "deny_column" ? { column_name: policyRuleColumnName } : {}),
        }),
      );
      setPolicyRules(rules);
      setPolicyRuleTableName("");
      setPolicyRuleColumnName("");
      await refreshAuditLogs();
    } catch (error) {
      setPolicyRulesError(
        error instanceof ApiError ? error.message : "Could not add the policy rule.",
      );
    } finally {
      setIsUpdatingPolicyRules(false);
    }
  }

  async function handleDeletePolicyRule(ruleId: string): Promise<void> {
    if (selectedWorkspace === null || policyEditorConnectionId === null) {
      return;
    }

    setIsUpdatingPolicyRules(true);
    setPolicyRulesError(null);
    try {
      const rules = await withAuthenticatedSession((token) =>
        deleteDataAccessPolicyRule(token, selectedWorkspace.id, policyEditorConnectionId, ruleId),
      );
      setPolicyRules(rules);
      await refreshAuditLogs();
    } catch (error) {
      setPolicyRulesError(
        error instanceof ApiError ? error.message : "Could not delete the policy rule.",
      );
    } finally {
      setIsUpdatingPolicyRules(false);
    }
  }

  async function handleTestConnection(connectionType: "llm" | "database", connectionId: string) {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    setTestingConnectionIds((currentIds) => [...currentIds, connectionId]);
    setConnectionTestResults((currentResults) => {
      const nextResults = { ...currentResults };
      delete nextResults[connectionId];
      return nextResults;
    });

    try {
      const result =
        connectionType === "llm"
          ? await withAuthenticatedSession((token) =>
              testLlmProviderConnection(token, selectedWorkspace.id, connectionId),
            )
          : await withAuthenticatedSession((token) =>
              testDatabaseConnection(token, selectedWorkspace.id, connectionId),
            );
      setConnectionTestResults((currentResults) => ({
        ...currentResults,
        [connectionId]: result,
      }));
      await refreshAuditLogs();
    } catch (error) {
      setConnectionTestResults((currentResults) => ({
        ...currentResults,
        [connectionId]: {
          is_successful: false,
          message: error instanceof ApiError ? error.message : "Connection test failed.",
        },
      }));
    } finally {
      setTestingConnectionIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== connectionId),
      );
    }
  }

  async function handleDeleteConnection(
    connectionType: "llm" | "database",
    connectionId: string,
    connectionName: string,
  ): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    const confirmed = await confirm({
      title: "Delete connection",
      message: `Delete connection "${connectionName}"?`,
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }

    setConnectionError(null);
    setDeletingConnectionIds((currentIds) => [...currentIds, connectionId]);

    try {
      if (connectionType === "llm") {
        await withAuthenticatedSession((token) =>
          deleteLlmProviderConnection(token, selectedWorkspace.id, connectionId),
        );
        setLlmConnections((currentConnections) =>
          currentConnections.filter((connection) => connection.id !== connectionId),
        );
      } else {
        await withAuthenticatedSession((token) =>
          deleteDatabaseConnection(token, selectedWorkspace.id, connectionId),
        );
        setDatabaseConnections((currentConnections) =>
          currentConnections.filter((connection) => connection.id !== connectionId),
        );
        // Only clear the shared metadata snapshot when the deleted connection
        // is the one currently inspected — otherwise deleting an unrelated
        // connection would wipe another connection's metadata/ER view. Route
        // the check through setMetadataConnectionId's functional updater so we
        // read the current id from React's state, not a stale closure.
        setMetadataConnectionId((currentConnectionId) => {
          if (currentConnectionId === connectionId) {
            setDatabaseSchema(null);
            setDatabaseRoutines(null);
            return "";
          }
          return currentConnectionId;
        });
        if (accessEditorConnectionId === connectionId) {
          closeConnectionAccessEditor();
        }
        if (policyEditorConnectionId === connectionId) {
          closeConnectionPolicyEditor();
        }
      }
      setConnectionTestResults((currentResults) => {
        const nextResults = { ...currentResults };
        delete nextResults[connectionId];
        return nextResults;
      });
      await refreshAuditLogs();
    } catch (error) {
      setConnectionError(
        error instanceof ApiError ? error.message : "Could not delete connection.",
      );
    } finally {
      setDeletingConnectionIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== connectionId),
      );
    }
  }

  function resetForWorkspaceChange(): void {
    setLlmConnections([]);
    setDatabaseConnections([]);
    setConnectionError(null);
    setConnectionTestResults({});
    setTestingConnectionIds([]);
    setDeletingConnectionIds([]);
    setIsLoadingConnections(false);
    setEditingLlmConnectionId(null);
    setEditingDatabaseConnectionId(null);
    closeConnectionAccessEditor();
    closeConnectionPolicyEditor();
    resetLlmConnectionForm();
    resetDatabaseConnectionForm();
  }

  return {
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
    resetForWorkspaceChange,
  };
}

export type ConnectionsAdminModel = ReturnType<typeof useConnectionsAdmin>;
