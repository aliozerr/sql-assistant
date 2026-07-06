import { Dispatch, SetStateAction, useEffect, useState } from "react";

import { ApiError, discoverDatabaseRoutines, discoverDatabaseSchema } from "../lib/api";
import type {
  DatabaseConnection,
  DatabaseRoutinesMetadata,
  DatabaseSchemaMetadata,
  ProviderCapabilities,
  Workspace,
} from "../types";
import type { RefreshAuditLogs, WithAuthenticatedSession } from "./deps";

type UseMetadataOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  canManageSelectedWorkspace: boolean;
  accessToken: string;
  activeSection: string;
  refreshAuditLogs: RefreshAuditLogs;
  databaseConnections: DatabaseConnection[];
  capabilities: ProviderCapabilities | null;
  // Database-inspection state shared with the connections domain lives at the
  // composition root so both domains read/write a single source of truth.
  metadataConnectionId: string;
  databaseSchema: DatabaseSchemaMetadata | null;
  databaseRoutines: DatabaseRoutinesMetadata | null;
  setMetadataConnectionId: Dispatch<SetStateAction<string>>;
  setDatabaseSchema: Dispatch<SetStateAction<DatabaseSchemaMetadata | null>>;
  setDatabaseRoutines: Dispatch<SetStateAction<DatabaseRoutinesMetadata | null>>;
};

export function useMetadata(options: UseMetadataOptions) {
  const {
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken,
    activeSection,
    refreshAuditLogs,
    databaseConnections,
    capabilities,
    metadataConnectionId,
    databaseSchema,
    databaseRoutines,
    setMetadataConnectionId,
    setDatabaseSchema,
    setDatabaseRoutines,
  } = options;

  const [metadataView, setMetadataView] = useState<"tables" | "diagram">("tables");
  const [metadataError, setMetadataError] = useState<string | null>(null);
  const [isDiscoveringMetadata, setIsDiscoveringMetadata] = useState(false);

  const selectedMetadataConnection =
    databaseConnections.find((connection) => connection.id === metadataConnectionId) ?? null;
  const selectedMetadataCapability = selectedMetadataConnection
    ? capabilities?.database_providers.find(
        (provider) => provider.provider_type === selectedMetadataConnection.provider_type,
      )
    : null;
  const canDiscoverSelectedMetadata =
    selectedMetadataCapability?.supports_schema_discovery === true ||
    selectedMetadataCapability?.supports_routine_discovery === true;

  useEffect(() => {
    let isMounted = true;

    async function loadCachedMetadata(workspace: Workspace, connectionId: string) {
      const [schemaResult, routinesResult] = await Promise.allSettled([
        withAuthenticatedSession((token) =>
          discoverDatabaseSchema(token, workspace.id, connectionId, {
            cacheOnly: true,
          }),
        ),
        withAuthenticatedSession((token) =>
          discoverDatabaseRoutines(token, workspace.id, connectionId, {
            cacheOnly: true,
          }),
        ),
      ]);
      if (!isMounted) {
        return;
      }
      if (schemaResult.status === "fulfilled") {
        setDatabaseSchema(schemaResult.value);
      } else if (!(schemaResult.reason instanceof ApiError && schemaResult.reason.status === 404)) {
        setMetadataError(
          schemaResult.reason instanceof ApiError
            ? schemaResult.reason.message
            : "Could not load cached schema metadata.",
        );
        return;
      }
      if (routinesResult.status === "fulfilled") {
        setDatabaseRoutines(routinesResult.value);
      } else if (
        !(routinesResult.reason instanceof ApiError && routinesResult.reason.status === 404)
      ) {
        setMetadataError(
          routinesResult.reason instanceof ApiError
            ? routinesResult.reason.message
            : "Could not load cached routine metadata.",
        );
        return;
      }
      if (schemaResult.status === "fulfilled" || routinesResult.status === "fulfilled") {
        setMetadataError(null);
      }
    }

    if (
      activeSection !== "metadata" ||
      selectedWorkspace === null ||
      !canManageSelectedWorkspace ||
      !metadataConnectionId
    ) {
      return () => {
        isMounted = false;
      };
    }

    void loadCachedMetadata(selectedWorkspace, metadataConnectionId);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    activeSection,
    accessToken,
    canManageSelectedWorkspace,
    metadataConnectionId,
    selectedWorkspace,
  ]);

  async function handleDiscoverMetadata(): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace || !metadataConnectionId) {
      return;
    }
    const shouldDiscoverSchema = selectedMetadataCapability?.supports_schema_discovery === true;
    const shouldDiscoverRoutines = selectedMetadataCapability?.supports_routine_discovery === true;
    if (!shouldDiscoverSchema && !shouldDiscoverRoutines) {
      setMetadataError("Metadata discovery is not supported for this database provider.");
      return;
    }

    setMetadataError(null);
    setIsDiscoveringMetadata(true);

    try {
      const [schemaResult, routinesResult] = await Promise.allSettled([
        shouldDiscoverSchema
          ? withAuthenticatedSession((token) =>
              discoverDatabaseSchema(token, selectedWorkspace.id, metadataConnectionId, {
                refresh: true,
              }),
            )
          : Promise.resolve(null),
        shouldDiscoverRoutines
          ? withAuthenticatedSession((token) =>
              discoverDatabaseRoutines(token, selectedWorkspace.id, metadataConnectionId, {
                refresh: true,
              }),
            )
          : Promise.resolve(null),
      ]);
      if (schemaResult.status === "fulfilled" && schemaResult.value !== null) {
        setDatabaseSchema(schemaResult.value);
      }
      if (routinesResult.status === "fulfilled" && routinesResult.value !== null) {
        setDatabaseRoutines(routinesResult.value);
      }
      if (schemaResult.status === "rejected") {
        setMetadataError(
          schemaResult.reason instanceof ApiError
            ? schemaResult.reason.message
            : "Could not discover database metadata.",
        );
        return;
      }
      if (routinesResult.status === "rejected") {
        setMetadataError(
          routinesResult.reason instanceof ApiError
            ? routinesResult.reason.message
            : "Could not discover database metadata.",
        );
        return;
      }
      await refreshAuditLogs(selectedWorkspace);
    } catch (error) {
      setMetadataError(
        error instanceof ApiError ? error.message : "Could not discover database metadata.",
      );
    } finally {
      setIsDiscoveringMetadata(false);
    }
  }

  function resetForWorkspaceChange(): void {
    setMetadataConnectionId("");
    setMetadataError(null);
    setIsDiscoveringMetadata(false);
    setDatabaseSchema(null);
    setDatabaseRoutines(null);
  }

  return {
    metadataView,
    setMetadataView,
    metadataError,
    setMetadataError,
    isDiscoveringMetadata,
    databaseSchema,
    databaseRoutines,
    metadataConnectionId,
    setMetadataConnectionId,
    setDatabaseSchema,
    setDatabaseRoutines,
    selectedMetadataConnection,
    selectedMetadataCapability,
    canDiscoverSelectedMetadata,
    handleDiscoverMetadata,
    resetForWorkspaceChange,
  };
}

export type MetadataModel = ReturnType<typeof useMetadata>;
