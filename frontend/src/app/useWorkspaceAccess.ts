import { FormEvent, useState } from "react";
import { useEffect } from "react";

import {
  ApiError,
  createWorkspaceInvitation,
  listWorkspaceInvitations,
  listWorkspaceMembers,
  removeWorkspaceMember,
  revokeWorkspaceInvitation,
  updateWorkspaceMemberRole,
} from "../lib/api";
import type {
  Workspace,
  WorkspaceInvitation,
  WorkspaceInvitationRole,
  WorkspaceMember,
} from "../types";
import type { ConfirmFn, RefreshAuditLogs, WithAuthenticatedSession } from "./deps";

type UseWorkspaceAccessOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  selectedWorkspace: Workspace | null;
  canManageSelectedWorkspace: boolean;
  accessToken: string;
  activeSection: string;
  refreshAuditLogs: RefreshAuditLogs;
  isCurrentWorkspace: (workspaceId: string) => boolean;
  confirm: ConfirmFn;
};

export function useWorkspaceAccess(options: UseWorkspaceAccessOptions) {
  const {
    withAuthenticatedSession,
    selectedWorkspace,
    canManageSelectedWorkspace,
    accessToken,
    activeSection,
    refreshAuditLogs,
    isCurrentWorkspace,
    confirm,
  } = options;

  const [workspaceInvitations, setWorkspaceInvitations] = useState<WorkspaceInvitation[]>([]);
  const [workspaceMembers, setWorkspaceMembers] = useState<WorkspaceMember[]>([]);
  const [workspaceInvitationEmail, setWorkspaceInvitationEmail] = useState("");
  const [workspaceInvitationRole, setWorkspaceInvitationRole] =
    useState<WorkspaceInvitationRole>("member");
  const [workspaceInvitationError, setWorkspaceInvitationError] = useState<string | null>(null);
  const [isLoadingWorkspaceInvitations, setIsLoadingWorkspaceInvitations] = useState(false);
  const [isLoadingWorkspaceMembers, setIsLoadingWorkspaceMembers] = useState(false);
  const [isCreatingWorkspaceInvitation, setIsCreatingWorkspaceInvitation] = useState(false);
  const [updatingWorkspaceMemberIds, setUpdatingWorkspaceMemberIds] = useState<string[]>([]);
  const [removingWorkspaceMemberIds, setRemovingWorkspaceMemberIds] = useState<string[]>([]);
  const [revokingWorkspaceInvitationIds, setRevokingWorkspaceInvitationIds] = useState<string[]>(
    [],
  );
  const [latestWorkspaceInvitationToken, setLatestWorkspaceInvitationToken] = useState<
    string | null
  >(null);

  useEffect(() => {
    let isMounted = true;

    async function loadWorkspaceAccess(workspace: Workspace): Promise<void> {
      setWorkspaceInvitationError(null);
      setIsLoadingWorkspaceInvitations(true);
      setIsLoadingWorkspaceMembers(true);

      try {
        const [members, invitations] = await withAuthenticatedSession((token) =>
          Promise.all([
            listWorkspaceMembers(token, workspace.id),
            listWorkspaceInvitations(token, workspace.id),
          ]),
        );
        if (!isMounted) {
          return;
        }
        setWorkspaceMembers(members);
        setWorkspaceInvitations(invitations);
      } catch (error) {
        if (!isMounted) {
          return;
        }
        setWorkspaceMembers([]);
        setWorkspaceInvitations([]);
        setWorkspaceInvitationError(
          error instanceof ApiError ? error.message : "Could not load workspace access.",
        );
      } finally {
        if (isMounted) {
          setIsLoadingWorkspaceInvitations(false);
          setIsLoadingWorkspaceMembers(false);
        }
      }
    }

    if (activeSection !== "workspace" || selectedWorkspace === null || !canManageSelectedWorkspace) {
      if (selectedWorkspace === null || !canManageSelectedWorkspace) {
        setWorkspaceMembers([]);
        setWorkspaceInvitations([]);
        setWorkspaceInvitationError(null);
      }
      return () => {
        isMounted = false;
      };
    }

    void loadWorkspaceAccess(selectedWorkspace);

    return () => {
      isMounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSection, accessToken, canManageSelectedWorkspace, selectedWorkspace]);

  async function handleCreateWorkspaceInvitation(
    event: FormEvent<HTMLFormElement>,
  ): Promise<void> {
    event.preventDefault();
    if (selectedWorkspace === null || !canManageSelectedWorkspace) {
      return;
    }

    const email = workspaceInvitationEmail.trim().toLowerCase();
    if (!email) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setIsCreatingWorkspaceInvitation(true);

    try {
      const invitation = await withAuthenticatedSession((token) =>
        createWorkspaceInvitation(token, workspaceAtSubmit.id, {
          email,
          role: workspaceInvitationRole,
        }),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitations((currentInvitations) => [invitation, ...currentInvitations]);
      setLatestWorkspaceInvitationToken(invitation.invitation_token);
      setWorkspaceInvitationEmail("");
      setWorkspaceInvitationRole("member");
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not create workspace invitation.",
      );
    } finally {
      setIsCreatingWorkspaceInvitation(false);
    }
  }

  async function handleCopyLatestWorkspaceInvitation(): Promise<void> {
    if (latestWorkspaceInvitationToken === null) {
      return;
    }
    const invitationUrl = `${window.location.origin}${window.location.pathname}#invite/${latestWorkspaceInvitationToken}`;
    try {
      await navigator.clipboard.writeText(invitationUrl);
      setWorkspaceInvitationError(null);
    } catch {
      setWorkspaceInvitationError("Could not copy invitation link.");
    }
  }

  async function handleWorkspaceMemberRoleChange(
    member: WorkspaceMember,
    role: WorkspaceInvitationRole,
  ): Promise<void> {
    if (selectedWorkspace === null || selectedWorkspace.role !== "owner" || member.role === role) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setUpdatingWorkspaceMemberIds((currentIds) => [...currentIds, member.id]);

    try {
      const updatedMember = await withAuthenticatedSession((token) =>
        updateWorkspaceMemberRole(token, workspaceAtSubmit.id, member.id, role),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceMembers((currentMembers) =>
        currentMembers.map((currentMember) =>
          currentMember.id === updatedMember.id ? updatedMember : currentMember,
        ),
      );
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not update workspace member.",
      );
    } finally {
      setUpdatingWorkspaceMemberIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== member.id),
      );
    }
  }

  async function handleRemoveWorkspaceMember(member: WorkspaceMember): Promise<void> {
    if (
      selectedWorkspace === null ||
      selectedWorkspace.role !== "owner" ||
      member.role === "owner"
    ) {
      return;
    }
    const confirmed = await confirm({
      title: "Remove member",
      message: `Remove ${member.email} from this workspace?`,
      confirmLabel: "Remove",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setRemovingWorkspaceMemberIds((currentIds) => [...currentIds, member.id]);

    try {
      await withAuthenticatedSession((token) =>
        removeWorkspaceMember(token, workspaceAtSubmit.id, member.id),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceMembers((currentMembers) =>
        currentMembers.filter((currentMember) => currentMember.id !== member.id),
      );
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not remove workspace member.",
      );
    } finally {
      setRemovingWorkspaceMemberIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== member.id),
      );
    }
  }

  async function handleRevokeWorkspaceInvitation(invitation: WorkspaceInvitation): Promise<void> {
    if (
      selectedWorkspace === null ||
      !canManageSelectedWorkspace ||
      invitation.status !== "pending"
    ) {
      return;
    }
    const confirmed = await confirm({
      title: "Revoke invitation",
      message: `Revoke the invitation for ${invitation.email}?`,
      confirmLabel: "Revoke",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    const workspaceAtSubmit = selectedWorkspace;

    setWorkspaceInvitationError(null);
    setRevokingWorkspaceInvitationIds((currentIds) => [...currentIds, invitation.id]);

    try {
      const revokedInvitation = await withAuthenticatedSession((token) =>
        revokeWorkspaceInvitation(token, workspaceAtSubmit.id, invitation.id),
      );
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitations((currentInvitations) =>
        currentInvitations.filter(
          (currentInvitation) => currentInvitation.id !== revokedInvitation.id,
        ),
      );
      setLatestWorkspaceInvitationToken(null);
      await refreshAuditLogs(workspaceAtSubmit);
    } catch (error) {
      if (!isCurrentWorkspace(workspaceAtSubmit.id)) {
        return;
      }
      setWorkspaceInvitationError(
        error instanceof ApiError ? error.message : "Could not revoke workspace invitation.",
      );
    } finally {
      setRevokingWorkspaceInvitationIds((currentIds) =>
        currentIds.filter((currentId) => currentId !== invitation.id),
      );
    }
  }

  function resetForWorkspaceChange(): void {
    setWorkspaceInvitations([]);
    setWorkspaceMembers([]);
    setWorkspaceInvitationEmail("");
    setWorkspaceInvitationRole("member");
    setWorkspaceInvitationError(null);
    setIsLoadingWorkspaceInvitations(false);
    setIsLoadingWorkspaceMembers(false);
    setIsCreatingWorkspaceInvitation(false);
    setUpdatingWorkspaceMemberIds([]);
    setRemovingWorkspaceMemberIds([]);
    setRevokingWorkspaceInvitationIds([]);
    setLatestWorkspaceInvitationToken(null);
  }

  return {
    workspaceInvitations,
    workspaceMembers,
    workspaceInvitationEmail,
    setWorkspaceInvitationEmail,
    workspaceInvitationRole,
    setWorkspaceInvitationRole,
    workspaceInvitationError,
    isLoadingWorkspaceInvitations,
    isLoadingWorkspaceMembers,
    isCreatingWorkspaceInvitation,
    updatingWorkspaceMemberIds,
    removingWorkspaceMemberIds,
    revokingWorkspaceInvitationIds,
    latestWorkspaceInvitationToken,
    handleCreateWorkspaceInvitation,
    handleCopyLatestWorkspaceInvitation,
    handleWorkspaceMemberRoleChange,
    handleRemoveWorkspaceMember,
    handleRevokeWorkspaceInvitation,
    resetForWorkspaceChange,
  };
}

export type WorkspaceAccessModel = ReturnType<typeof useWorkspaceAccess>;
