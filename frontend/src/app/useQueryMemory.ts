import { useEffect, useState } from "react";

import { ApiError, listQueryMemoryCandidates, reviewQueryMemoryCandidate } from "../lib/api";
import { canManageWorkspace } from "../lib/workspace";
import type {
  DatabaseConnection,
  QueryMemoryCandidate,
  QueryMemoryCandidateStatus,
  QueryMemoryReviewFilter,
  Workspace,
} from "../types";
import type {
  RefreshAuditLogs,
  RefreshQueryMemoryCandidates,
  WithAuthenticatedSession,
} from "./deps";

type UseQueryMemoryOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  canManageSelectedWorkspace: boolean;
  accessToken: string;
  activeSection: string;
  refreshAuditLogs: RefreshAuditLogs;
  isCurrentWorkspace: (workspaceId: string) => boolean;
  databaseConnections: DatabaseConnection[];
};

export function useQueryMemory(options: UseQueryMemoryOptions) {
  const {
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken,
    activeSection,
    refreshAuditLogs,
    isCurrentWorkspace,
    databaseConnections,
  } = options;

  const [queryMemoryCandidates, setQueryMemoryCandidates] = useState<QueryMemoryCandidate[]>([]);
  const [queryMemoryError, setQueryMemoryError] = useState<string | null>(null);
  const [isLoadingQueryMemory, setIsLoadingQueryMemory] = useState(false);
  const [reviewingQueryMemoryCandidateIds, setReviewingQueryMemoryCandidateIds] = useState<
    string[]
  >([]);
  const [queryMemoryDatabaseConnectionId, setQueryMemoryDatabaseConnectionId] = useState("");
  const [queryMemoryStatus, setQueryMemoryStatus] = useState<QueryMemoryCandidateStatus | "all">(
    "candidate",
  );
  const [queryMemoryReviewFilter, setQueryMemoryReviewFilter] =
    useState<QueryMemoryReviewFilter>("all");

  async function refreshQueryMemoryCandidates(
    workspace: Workspace | null = selectedWorkspace,
  ): Promise<void> {
    if (workspace === null || !canManageWorkspace(workspace)) {
      setQueryMemoryCandidates([]);
      setQueryMemoryError(null);
      return;
    }
    const workspaceId = workspace.id;

    try {
      const candidates = await withAuthenticatedSession((token) =>
        listQueryMemoryCandidates(token, workspaceId, {
          database_connection_id: queryMemoryDatabaseConnectionId || undefined,
          review_filter: queryMemoryReviewFilter,
          status: queryMemoryStatus === "all" ? undefined : queryMemoryStatus,
        }),
      );
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setQueryMemoryCandidates(candidates);
      setQueryMemoryError(null);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setQueryMemoryError(
        error instanceof ApiError ? error.message : "Could not refresh query memory.",
      );
    }
  }

  useEffect(() => {
    setQueryMemoryDatabaseConnectionId((currentId) => {
      if (!currentId || databaseConnections.some((connection) => connection.id === currentId)) {
        return currentId;
      }
      return "";
    });
  }, [databaseConnections]);

  useEffect(() => {
    let isMounted = true;

    async function loadQueryMemoryCandidates(workspace: Workspace) {
      setQueryMemoryError(null);
      setIsLoadingQueryMemory(true);

      try {
        const candidates = await withAuthenticatedSession((token) =>
          listQueryMemoryCandidates(token, workspace.id, {
            database_connection_id: queryMemoryDatabaseConnectionId || undefined,
            review_filter: queryMemoryReviewFilter,
            status: queryMemoryStatus === "all" ? undefined : queryMemoryStatus,
          }),
        );
        if (!isMounted) {
          return;
        }
        setQueryMemoryCandidates(candidates);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setQueryMemoryError(
          error instanceof ApiError ? error.message : "Could not load query memory.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingQueryMemory(false);
        }
      }
    }

    if (activeSection !== "memory" || selectedWorkspace === null || !canManageSelectedWorkspace) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setQueryMemoryCandidates([]);
        setQueryMemoryError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadQueryMemoryCandidates(selectedWorkspace);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    activeSection,
    accessToken,
    canManageSelectedWorkspace,
    queryMemoryDatabaseConnectionId,
    queryMemoryReviewFilter,
    queryMemoryStatus,
    selectedWorkspace,
  ]);

  async function handleReviewQueryMemoryCandidate(
    candidate: QueryMemoryCandidate,
    status: QueryMemoryCandidateStatus,
  ): Promise<void> {
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setQueryMemoryError(null);
    setReviewingQueryMemoryCandidateIds((currentIds) => [...currentIds, candidate.id]);

    try {
      const updatedCandidate = await withAuthenticatedSession((token) =>
        reviewQueryMemoryCandidate(token, workspaceAtSubmit.id, candidate.id, {
          status,
          review_note: `${status} from memory review UI`,
        }),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setQueryMemoryCandidates((currentCandidates) => {
        if (queryMemoryStatus !== "all" && updatedCandidate.status !== queryMemoryStatus) {
          return currentCandidates.filter(
            (currentCandidate) => currentCandidate.id !== updatedCandidate.id,
          );
        }
        return currentCandidates.map((currentCandidate) =>
          currentCandidate.id === updatedCandidate.id ? updatedCandidate : currentCandidate,
        );
      });
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setQueryMemoryError(
        error instanceof ApiError ? error.message : "Could not review query memory.",
      );
    } finally {
      setReviewingQueryMemoryCandidateIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== candidate.id),
      );
    }
  }

  // Clears only the connection/review-filter selection when the workspace loses
  // its database connections (mirrors the connections loader's null branch).
  function resetSelectionForNoWorkspace(): void {
    setQueryMemoryDatabaseConnectionId("");
    setQueryMemoryReviewFilter("all");
  }

  function resetForWorkspaceChange(): void {
    setQueryMemoryCandidates([]);
    setQueryMemoryError(null);
    setIsLoadingQueryMemory(false);
    setReviewingQueryMemoryCandidateIds([]);
    setQueryMemoryDatabaseConnectionId("");
    setQueryMemoryReviewFilter("all");
  }

  return {
    queryMemoryCandidates,
    queryMemoryError,
    isLoadingQueryMemory,
    reviewingQueryMemoryCandidateIds,
    queryMemoryDatabaseConnectionId,
    setQueryMemoryDatabaseConnectionId,
    queryMemoryStatus,
    setQueryMemoryStatus,
    queryMemoryReviewFilter,
    setQueryMemoryReviewFilter,
    refreshQueryMemoryCandidates: refreshQueryMemoryCandidates as RefreshQueryMemoryCandidates,
    handleReviewQueryMemoryCandidate,
    resetSelectionForNoWorkspace,
    resetForWorkspaceChange,
  };
}

export type QueryMemoryModel = ReturnType<typeof useQueryMemory>;
