import { useEffect, useState } from "react";

import { ApiError, listWorkspaceAuditLogs } from "../lib/api";
import { canManageWorkspace } from "../lib/workspace";
import type { AuditLog, Workspace } from "../types";
import type { RefreshAuditLogs, WithAuthenticatedSession } from "./deps";

type UseAuditLogsOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  canManageSelectedWorkspace: boolean;
  accessToken: string;
  isCurrentWorkspace: (workspaceId: string) => boolean;
};

export type AuditLogsModel = {
  auditLogs: AuditLog[];
  auditLogError: string | null;
  isLoadingAuditLogs: boolean;
  refreshAuditLogs: RefreshAuditLogs;
  clearAuditLogs: () => void;
  resetForWorkspaceChange: () => void;
};

/**
 * Workspace audit log: the section list plus the shared `refreshAuditLogs`
 * helper every mutating action calls to reflect its entry immediately.
 */
export function useAuditLogs({
  withAuthenticatedSession,
  selectedWorkspace,
  canManageSelectedWorkspace,
  accessToken,
  isCurrentWorkspace,
}: UseAuditLogsOptions): AuditLogsModel {
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditLogError, setAuditLogError] = useState<string | null>(null);
  const [isLoadingAuditLogs, setIsLoadingAuditLogs] = useState(false);

  async function refreshAuditLogs(
    workspace: Workspace | null = selectedWorkspace,
  ): Promise<void> {
    if (workspace === null || !canManageWorkspace(workspace)) {
      setAuditLogs([]);
      setAuditLogError(null);
      return;
    }
    const workspaceId = workspace.id;

    try {
      const logs = await withAuthenticatedSession((token) =>
        listWorkspaceAuditLogs(token, workspaceId),
      );
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setAuditLogs(logs);
      setAuditLogError(null);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setAuditLogError(
        error instanceof ApiError ? error.message : "Could not refresh audit logs.",
      );
    }
  }

  useEffect(() => {
    let isMounted = true;

    async function loadAuditLogs(workspace: Workspace) {
      setAuditLogError(null);
      setIsLoadingAuditLogs(true);

      try {
        const logs = await withAuthenticatedSession((token) =>
          listWorkspaceAuditLogs(token, workspace.id),
        );
        if (!isMounted) {
          return;
        }
        setAuditLogs(logs);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setAuditLogError(
          error instanceof ApiError ? error.message : "Could not load audit logs.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingAuditLogs(false);
        }
      }
    }

    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      setAuditLogs([]);
      setAuditLogError(null);
      return () => {
        isMounted = false;
      };
    }

    void loadAuditLogs(selectedWorkspace);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  function clearAuditLogs(): void {
    setAuditLogs([]);
  }

  function resetForWorkspaceChange(): void {
    setAuditLogs([]);
    setAuditLogError(null);
    setIsLoadingAuditLogs(false);
  }

  return {
    auditLogs,
    auditLogError,
    isLoadingAuditLogs,
    refreshAuditLogs,
    clearAuditLogs,
    resetForWorkspaceChange,
  };
}
