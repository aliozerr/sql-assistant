import { FormEvent, useEffect, useState } from "react";

import {
  ApiError,
  createWorkspace,
  deleteWorkspace,
  listWorkspaces,
  updateWorkspaceImprovementTelemetryEnabled,
  updateWorkspaceLlmDataSharing,
  updateWorkspaceResponseLanguage,
} from "../lib/api";
import { getInitialWorkspace } from "../lib/workspace";
import type {
  ResponseLanguage,
  Workspace,
  WorkspaceLlmDataSharingSetting,
} from "../types";
import type { ConfirmFn, WithAuthenticatedSession } from "./deps";

type UseWorkspacesOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  acceptedWorkspaceId: string | null;
  accessToken: string;
  confirm: ConfirmFn;
  onWorkspaceDeleted: () => void;
};

export type WorkspacesModel = {
  workspaces: Workspace[];
  selectedWorkspace: Workspace | null;
  setSelectedWorkspace: (workspace: Workspace) => void;
  workspaceName: string;
  setWorkspaceName: (name: string) => void;
  isLoadingWorkspaces: boolean;
  isCreatingWorkspace: boolean;
  deletingWorkspaceIds: string[];
  isUpdatingResponseLanguage: boolean;
  isUpdatingImprovementTelemetry: boolean;
  isUpdatingLlmDataSharing: boolean;
  workspaceError: string | null;
  handleCreateWorkspace: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  handleDeleteWorkspace: (workspace: Workspace) => Promise<void>;
  handleUpdateResponseLanguage: (
    workspace: Workspace,
    responseLanguage: ResponseLanguage,
  ) => Promise<void>;
  handleUpdateImprovementTelemetryEnabled: (
    workspace: Workspace,
    improvementTelemetryEnabled: boolean,
  ) => Promise<void>;
  handleUpdateLlmDataSharing: (
    workspace: Workspace,
    setting: WorkspaceLlmDataSharingSetting,
    enabled: boolean,
  ) => Promise<void>;
};

/** Workspace list + selection and workspace create/delete. */
export function useWorkspaces({
  withAuthenticatedSession,
  acceptedWorkspaceId,
  accessToken,
  confirm,
  onWorkspaceDeleted,
}: UseWorkspacesOptions): WorkspacesModel {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [selectedWorkspace, setSelectedWorkspace] = useState<Workspace | null>(null);
  const [workspaceName, setWorkspaceName] = useState("");
  const [isLoadingWorkspaces, setIsLoadingWorkspaces] = useState(true);
  const [isCreatingWorkspace, setIsCreatingWorkspace] = useState(false);
  const [deletingWorkspaceIds, setDeletingWorkspaceIds] = useState<string[]>([]);
  const [isUpdatingResponseLanguage, setIsUpdatingResponseLanguage] = useState(false);
  const [isUpdatingImprovementTelemetry, setIsUpdatingImprovementTelemetry] = useState(false);
  const [isUpdatingLlmDataSharing, setIsUpdatingLlmDataSharing] = useState(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;

    async function loadWorkspaces() {
      setWorkspaceError(null);
      setIsLoadingWorkspaces(true);

      try {
        const workspaceList = await withAuthenticatedSession((token) => listWorkspaces(token));
        if (!isMounted) {
          return;
        }
        setWorkspaces(workspaceList);
        setSelectedWorkspace((currentWorkspace) => {
          if (acceptedWorkspaceId !== null) {
            return (
              workspaceList.find((workspace) => workspace.id === acceptedWorkspaceId) ??
              currentWorkspace ??
              getInitialWorkspace(workspaceList)
            );
          }
          if (currentWorkspace !== null) {
            return workspaceList.find((workspace) => workspace.id === currentWorkspace.id) ?? null;
          }
          return getInitialWorkspace(workspaceList);
        });
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setWorkspaceError(
          error instanceof ApiError ? error.message : "Could not load workspaces.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingWorkspaces(false);
        }
      }
    }

    void loadWorkspaces();

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [acceptedWorkspaceId, accessToken]);

  async function handleCreateWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = workspaceName.trim();

    if (!trimmedName) {
      return;
    }

    setWorkspaceError(null);
    setIsCreatingWorkspace(true);

    try {
      const workspace = await withAuthenticatedSession((token) =>
        createWorkspace(token, trimmedName),
      );
      setWorkspaces((currentWorkspaces) => [...currentWorkspaces, workspace]);
      setSelectedWorkspace(workspace);
      setWorkspaceName("");
    } catch (error) {
      setWorkspaceError(
        error instanceof ApiError ? error.message : "Could not create workspace.",
      );
    } finally {
      setIsCreatingWorkspace(false);
    }
  }

  async function handleDeleteWorkspace(workspace: Workspace): Promise<void> {
    const confirmed = await confirm({
      title: "Delete workspace",
      message: `Delete workspace "${workspace.name}"? This permanently removes the workspace and its data.`,
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }

    setWorkspaceError(null);
    setDeletingWorkspaceIds((currentIds) => [...currentIds, workspace.id]);

    try {
      await withAuthenticatedSession((token) => deleteWorkspace(token, workspace.id));
      setWorkspaces((currentWorkspaces) => {
        const nextWorkspaces = currentWorkspaces.filter(
          (currentWorkspace) => currentWorkspace.id !== workspace.id,
        );
        setSelectedWorkspace((currentWorkspace) =>
          currentWorkspace?.id === workspace.id
            ? getInitialWorkspace(nextWorkspaces)
            : currentWorkspace,
        );
        return nextWorkspaces;
      });
      onWorkspaceDeleted();
    } catch (error) {
      setWorkspaceError(
        error instanceof ApiError ? error.message : "Could not delete workspace.",
      );
    } finally {
      setDeletingWorkspaceIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== workspace.id),
      );
    }
  }

  async function handleUpdateResponseLanguage(
    workspace: Workspace,
    responseLanguage: ResponseLanguage,
  ): Promise<void> {
    if (workspace.response_language === responseLanguage) {
      return;
    }

    setWorkspaceError(null);
    setIsUpdatingResponseLanguage(true);

    try {
      const updatedWorkspace = await withAuthenticatedSession((token) =>
        updateWorkspaceResponseLanguage(token, workspace.id, responseLanguage),
      );
      setWorkspaces((currentWorkspaces) =>
        currentWorkspaces.map((currentWorkspace) =>
          currentWorkspace.id === updatedWorkspace.id ? updatedWorkspace : currentWorkspace,
        ),
      );
      setSelectedWorkspace((currentWorkspace) =>
        currentWorkspace?.id === updatedWorkspace.id ? updatedWorkspace : currentWorkspace,
      );
    } catch (error) {
      setWorkspaceError(
        error instanceof ApiError ? error.message : "Could not update the response language.",
      );
    } finally {
      setIsUpdatingResponseLanguage(false);
    }
  }

  async function handleUpdateImprovementTelemetryEnabled(
    workspace: Workspace,
    improvementTelemetryEnabled: boolean,
  ): Promise<void> {
    if (workspace.improvement_telemetry_enabled === improvementTelemetryEnabled) {
      return;
    }

    setWorkspaceError(null);
    setIsUpdatingImprovementTelemetry(true);

    try {
      const updatedWorkspace = await withAuthenticatedSession((token) =>
        updateWorkspaceImprovementTelemetryEnabled(
          token,
          workspace.id,
          improvementTelemetryEnabled,
        ),
      );
      setWorkspaces((currentWorkspaces) =>
        currentWorkspaces.map((currentWorkspace) =>
          currentWorkspace.id === updatedWorkspace.id ? updatedWorkspace : currentWorkspace,
        ),
      );
      setSelectedWorkspace((currentWorkspace) =>
        currentWorkspace?.id === updatedWorkspace.id ? updatedWorkspace : currentWorkspace,
      );
    } catch (error) {
      setWorkspaceError(
        error instanceof ApiError
          ? error.message
          : "Could not update the improvement telemetry setting.",
      );
    } finally {
      setIsUpdatingImprovementTelemetry(false);
    }
  }

  async function handleUpdateLlmDataSharing(
    workspace: Workspace,
    setting: WorkspaceLlmDataSharingSetting,
    enabled: boolean,
  ): Promise<void> {
    if (workspace.role !== "owner" || workspace[setting] === enabled) {
      return;
    }

    setWorkspaceError(null);
    setIsUpdatingLlmDataSharing(true);

    try {
      const updatedWorkspace = await withAuthenticatedSession((token) =>
        updateWorkspaceLlmDataSharing(token, workspace.id, {
          llm_schema_sample_sharing_enabled: workspace.llm_schema_sample_sharing_enabled,
          llm_result_sharing_enabled: workspace.llm_result_sharing_enabled,
          query_memory_embedding_sharing_enabled:
            workspace.query_memory_embedding_sharing_enabled,
          [setting]: enabled,
        }),
      );
      setWorkspaces((currentWorkspaces) =>
        currentWorkspaces.map((currentWorkspace) =>
          currentWorkspace.id === updatedWorkspace.id ? updatedWorkspace : currentWorkspace,
        ),
      );
      setSelectedWorkspace((currentWorkspace) =>
        currentWorkspace?.id === updatedWorkspace.id ? updatedWorkspace : currentWorkspace,
      );
    } catch (error) {
      setWorkspaceError(
        error instanceof ApiError
          ? error.message
          : "Could not update the LLM data-sharing setting.",
      );
    } finally {
      setIsUpdatingLlmDataSharing(false);
    }
  }

  return {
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
    isUpdatingLlmDataSharing,
    workspaceError,
    handleCreateWorkspace,
    handleDeleteWorkspace,
    handleUpdateResponseLanguage,
    handleUpdateImprovementTelemetryEnabled,
    handleUpdateLlmDataSharing,
  };
}
