import { useEffect, useState } from "react";

import {
  ApiError,
  getWorkspaceMetricsSummary,
  getWorkspaceOperationalStatus,
  resetWorkspaceMetrics,
} from "../lib/api";
import { canManageWorkspace } from "../lib/workspace";
import type { Workspace, WorkspaceMetricsSummary, WorkspaceOperationalStatus } from "../types";
import type { WithAuthenticatedSession } from "./deps";

type UseMetricsOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  canManageSelectedWorkspace: boolean;
  accessToken: string;
  activeSection: string;
  isCurrentWorkspace: (workspaceId: string) => boolean;
};

export function useMetrics(options: UseMetricsOptions) {
  const {
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken,
    activeSection,
    isCurrentWorkspace,
  } = options;

  const [metricsSummary, setMetricsSummary] = useState<WorkspaceMetricsSummary | null>(null);
  const [metricsError, setMetricsError] = useState<string | null>(null);
  const [isLoadingMetrics, setIsLoadingMetrics] = useState(false);
  const [isResettingMetrics, setIsResettingMetrics] = useState(false);
  const [operationalStatus, setOperationalStatus] = useState<WorkspaceOperationalStatus | null>(
    null,
  );
  const [operationalStatusError, setOperationalStatusError] = useState<string | null>(null);
  const [isLoadingOperationalStatus, setIsLoadingOperationalStatus] = useState(false);

  async function refreshMetrics(
    workspace: Workspace | null = selectedWorkspace,
  ): Promise<void> {
    if (workspace === null || !canManageWorkspace(workspace)) {
      setMetricsSummary(null);
      setMetricsError(null);
      return;
    }
    const workspaceId = workspace.id;
    setIsLoadingMetrics(true);

    try {
      const summary = await withAuthenticatedSession((token) =>
        getWorkspaceMetricsSummary(token, workspaceId),
      );
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setMetricsSummary(summary);
      setMetricsError(null);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      setMetricsError(error instanceof ApiError ? error.message : "Could not refresh metrics.");
    } finally {
      if (isCurrentWorkspace(workspaceId)) {
        setIsLoadingMetrics(false);
      }
    }
  }

  async function handleResetMetrics(): Promise<void> {
    if (selectedWorkspace === null || !canManageWorkspace(selectedWorkspace)) {
      return;
    }
    const workspace = selectedWorkspace;
    const workspaceId = workspace.id;
    setIsResettingMetrics(true);

    try {
      await withAuthenticatedSession((token) => resetWorkspaceMetrics(token, workspaceId));
      if (!isCurrentWorkspace(workspaceId)) {
        return;
      }
      await refreshMetrics(workspace);
      const status = await withAuthenticatedSession((token) =>
        getWorkspaceOperationalStatus(token, workspaceId),
      );
      if (isCurrentWorkspace(workspaceId)) {
        setOperationalStatus(status);
        setOperationalStatusError(null);
      }
    } catch (error) {
      if (isCurrentWorkspace(workspaceId)) {
        setMetricsError(error instanceof ApiError ? error.message : "Could not reset metrics.");
      }
    } finally {
      if (isCurrentWorkspace(workspaceId)) {
        setIsResettingMetrics(false);
      }
    }
  }

  useEffect(() => {
    let isMounted = true;

    async function loadMetrics(workspace: Workspace) {
      setMetricsError(null);
      setIsLoadingMetrics(true);

      try {
        const summary = await withAuthenticatedSession((token) =>
          getWorkspaceMetricsSummary(token, workspace.id),
        );
        if (!isMounted) {
          return;
        }
        setMetricsSummary(summary);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setMetricsSummary(null);
        setMetricsError(error instanceof ApiError ? error.message : "Could not load metrics.");
      } finally {
        if (isMounted) {
          setIsLoadingMetrics(false);
        }
      }
    }

    if (activeSection !== "metrics" || selectedWorkspace === null || !canManageSelectedWorkspace) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setMetricsSummary(null);
        setMetricsError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadMetrics(selectedWorkspace);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSection, accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  useEffect(() => {
    let isMounted = true;

    async function loadOperationalStatus(workspace: Workspace): Promise<void> {
      setOperationalStatusError(null);
      setIsLoadingOperationalStatus(true);

      try {
        const status = await withAuthenticatedSession((token) =>
          getWorkspaceOperationalStatus(token, workspace.id),
        );
        if (!isMounted) {
          return;
        }
        setOperationalStatus(status);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setOperationalStatus(null);
        setOperationalStatusError(
          error instanceof ApiError ? error.message : "Could not load operational status.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingOperationalStatus(false);
        }
      }
    }

    if (activeSection !== "metrics" || selectedWorkspace === null || !canManageSelectedWorkspace) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setOperationalStatus(null);
        setOperationalStatusError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadOperationalStatus(selectedWorkspace);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSection, accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  function resetForWorkspaceChange(): void {
    setMetricsSummary(null);
    setMetricsError(null);
    setIsLoadingMetrics(false);
    setIsResettingMetrics(false);
    setOperationalStatus(null);
    setOperationalStatusError(null);
    setIsLoadingOperationalStatus(false);
  }

  return {
    metricsSummary,
    metricsError,
    isLoadingMetrics,
    isResettingMetrics,
    operationalStatus,
    operationalStatusError,
    isLoadingOperationalStatus,
    handleResetMetrics,
    resetForWorkspaceChange,
  };
}

export type MetricsModel = ReturnType<typeof useMetrics>;
