import { useEffect, useRef, useState } from "react";

import {
  ApiError,
  deactivatePlatformUser,
  getPlatformOverview,
  getPlatformUser,
  grantPlatformAuditor,
  listPlatformAuditEvents,
  listPlatformUsers,
  reactivatePlatformUser,
  removePlatformWorkspaceMember,
  revokePlatformAuditor,
} from "../lib/api";
import {
  buildPlatformAuditParams,
  buildPlatformUserListParams,
  isPlatformAdmin,
} from "../lib/platformAdmin";
import type {
  PlatformAuditEventList,
  PlatformOverview,
  PlatformRole,
  PlatformUserDetail,
  PlatformUserList,
  PlatformUserMembership,
  PlatformUserSummary,
} from "../types";
import type { ConfirmFn, WithAuthenticatedSession } from "./deps";

/** Which pane of the platform console is showing. */
export type PlatformView = "overview" | "users" | "audit";

/** Applied user-list filters (drafts live in the component until submitted). */
export type PlatformUserFilters = {
  email: string;
  isActive: boolean | null;
  offset: number;
};

/** Applied audit-explorer filters (drafts live in the component until submitted). */
export type PlatformAuditFilterState = {
  eventTypePrefix: string;
  userId: string;
  workspaceId: string;
  start: string;
  end: string;
  offset: number;
};

export const PLATFORM_USER_PAGE_LIMIT = 50;
export const PLATFORM_AUDIT_PAGE_LIMIT = 50;

const EMPTY_USER_FILTERS: PlatformUserFilters = { email: "", isActive: null, offset: 0 };
const EMPTY_AUDIT_FILTERS: PlatformAuditFilterState = {
  eventTypePrefix: "",
  userId: "",
  workspaceId: "",
  start: "",
  end: "",
  offset: 0,
};

type UsePlatformAdminOptions = {
  withAuthenticatedSession: WithAuthenticatedSession;
  accessToken: string;
  activeSection: string;
  platformRole: PlatformRole;
  hasPlatformAccess: boolean;
  confirm: ConfirmFn;
};

/**
 * State and actions for the platform-admin console: the overview dashboard, the
 * paginated/filtered user list with its detail drawer, and the audit explorer,
 * plus the admin-only mutations (deactivate/reactivate, grant/revoke auditor,
 * remove membership). Mutations are gated on `canMutate`; auditors never see the
 * buttons, mirroring the API's read-only guarantee.
 */
export function usePlatformAdmin(options: UsePlatformAdminOptions) {
  const {
    withAuthenticatedSession,
    accessToken,
    activeSection,
    platformRole,
    hasPlatformAccess,
    confirm,
  } = options;

  const isActive = activeSection === "platform" && hasPlatformAccess;
  const canMutate = isPlatformAdmin(platformRole);

  const [platformView, setPlatformView] = useState<PlatformView>("overview");

  const [overview, setOverview] = useState<PlatformOverview | null>(null);
  const [isLoadingOverview, setIsLoadingOverview] = useState(false);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  const [userFilters, setUserFilters] = useState<PlatformUserFilters>(EMPTY_USER_FILTERS);
  const [userList, setUserList] = useState<PlatformUserList | null>(null);
  const [isLoadingUsers, setIsLoadingUsers] = useState(false);
  const [userError, setUserError] = useState<string | null>(null);

  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<PlatformUserDetail | null>(null);
  const [isLoadingUserDetail, setIsLoadingUserDetail] = useState(false);
  const [userDetailError, setUserDetailError] = useState<string | null>(null);

  const [auditFilters, setAuditFilters] =
    useState<PlatformAuditFilterState>(EMPTY_AUDIT_FILTERS);
  const [auditList, setAuditList] = useState<PlatformAuditEventList | null>(null);
  const [isLoadingAudit, setIsLoadingAudit] = useState(false);
  const [auditError, setAuditError] = useState<string | null>(null);

  const [mutatingUserIds, setMutatingUserIds] = useState<string[]>([]);
  const [mutationError, setMutationError] = useState<string | null>(null);

  // Per-resource request tokens: a filter/selection change can fire a second
  // request before the first resolves, so only the newest request may apply its
  // result (otherwise a slow earlier response overwrites the fresh one).
  const overviewToken = useRef(0);
  const usersToken = useRef(0);
  const auditToken = useRef(0);
  const detailToken = useRef(0);

  async function loadOverview(): Promise<void> {
    const token = ++overviewToken.current;
    setIsLoadingOverview(true);
    setOverviewError(null);
    try {
      const data = await withAuthenticatedSession((session) => getPlatformOverview(session));
      if (token !== overviewToken.current) {
        return;
      }
      setOverview(data);
    } catch (error) {
      if (token !== overviewToken.current) {
        return;
      }
      setOverviewError(
        error instanceof ApiError ? error.message : "Could not load the platform overview.",
      );
    } finally {
      if (token === overviewToken.current) {
        setIsLoadingOverview(false);
      }
    }
  }

  async function loadUsers(filters: PlatformUserFilters): Promise<void> {
    const token = ++usersToken.current;
    setIsLoadingUsers(true);
    setUserError(null);
    try {
      const query = buildPlatformUserListParams({
        email: filters.email,
        is_active: filters.isActive,
        limit: PLATFORM_USER_PAGE_LIMIT,
        offset: filters.offset,
      });
      const data = await withAuthenticatedSession((session) => listPlatformUsers(session, query));
      if (token !== usersToken.current) {
        return;
      }
      setUserList(data);
    } catch (error) {
      if (token !== usersToken.current) {
        return;
      }
      setUserError(error instanceof ApiError ? error.message : "Could not load users.");
    } finally {
      if (token === usersToken.current) {
        setIsLoadingUsers(false);
      }
    }
  }

  async function loadAudit(filters: PlatformAuditFilterState): Promise<void> {
    const token = ++auditToken.current;
    setIsLoadingAudit(true);
    setAuditError(null);
    try {
      const query = buildPlatformAuditParams({
        event_type_prefix: filters.eventTypePrefix,
        user_id: filters.userId,
        workspace_id: filters.workspaceId,
        start: filters.start ? new Date(filters.start).toISOString() : undefined,
        end: filters.end ? new Date(filters.end).toISOString() : undefined,
        limit: PLATFORM_AUDIT_PAGE_LIMIT,
        offset: filters.offset,
      });
      const data = await withAuthenticatedSession((session) =>
        listPlatformAuditEvents(session, query),
      );
      if (token !== auditToken.current) {
        return;
      }
      setAuditList(data);
    } catch (error) {
      if (token !== auditToken.current) {
        return;
      }
      setAuditError(error instanceof ApiError ? error.message : "Could not load audit events.");
    } finally {
      if (token === auditToken.current) {
        setIsLoadingAudit(false);
      }
    }
  }

  async function loadUserDetail(userId: string): Promise<void> {
    const token = ++detailToken.current;
    setIsLoadingUserDetail(true);
    setUserDetailError(null);
    try {
      const data = await withAuthenticatedSession((session) => getPlatformUser(session, userId));
      if (token !== detailToken.current) {
        return;
      }
      setUserDetail(data);
    } catch (error) {
      if (token !== detailToken.current) {
        return;
      }
      setUserDetailError(
        error instanceof ApiError ? error.message : "Could not load user detail.",
      );
    } finally {
      if (token === detailToken.current) {
        setIsLoadingUserDetail(false);
      }
    }
  }

  // Overview loads whenever its pane is opened (or the access token rotates).
  useEffect(() => {
    if (!isActive || platformView !== "overview") {
      return;
    }
    void loadOverview();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive, platformView, accessToken]);

  // Users reload on every applied-filter change (email/state/page).
  useEffect(() => {
    if (!isActive || platformView !== "users") {
      return;
    }
    void loadUsers(userFilters);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive, platformView, accessToken, userFilters]);

  // Audit events reload on every applied-filter change (filters/page).
  useEffect(() => {
    if (!isActive || platformView !== "audit") {
      return;
    }
    void loadAudit(auditFilters);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive, platformView, accessToken, auditFilters]);

  // The detail drawer loads its target and clears when closed.
  useEffect(() => {
    if (selectedUserId === null) {
      setUserDetail(null);
      setUserDetailError(null);
      return;
    }
    void loadUserDetail(selectedUserId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedUserId, accessToken]);

  function applyUserFilters(partial: Partial<Omit<PlatformUserFilters, "offset">>): void {
    setUserFilters((current) => ({ ...current, ...partial, offset: 0 }));
  }

  function setUserOffset(offset: number): void {
    setUserFilters((current) => ({ ...current, offset }));
  }

  function applyAuditFilters(
    partial: Partial<Omit<PlatformAuditFilterState, "offset">>,
  ): void {
    setAuditFilters((current) => ({ ...current, ...partial, offset: 0 }));
  }

  function setAuditOffset(offset: number): void {
    setAuditFilters((current) => ({ ...current, offset }));
  }

  function openUserDetail(userId: string): void {
    setSelectedUserId(userId);
  }

  function closeUserDetail(): void {
    setSelectedUserId(null);
  }

  // Reflect a mutation result across the list, the open drawer, and the counts.
  async function refreshAfterMutation(userId: string): Promise<void> {
    await loadUsers(userFilters);
    if (selectedUserId === userId) {
      await loadUserDetail(userId);
    }
    await loadOverview();
  }

  async function runUserMutation(
    userId: string,
    mutation: (token: string) => Promise<unknown>,
  ): Promise<void> {
    if (!canMutate) {
      return;
    }
    setMutatingUserIds((current) => [...current, userId]);
    setMutationError(null);
    try {
      await withAuthenticatedSession((token) => mutation(token));
      await refreshAfterMutation(userId);
    } catch (error) {
      setMutationError(error instanceof ApiError ? error.message : "The action could not be completed.");
    } finally {
      setMutatingUserIds((current) => current.filter((id) => id !== userId));
    }
  }

  async function deactivateUser(user: PlatformUserSummary | PlatformUserDetail): Promise<void> {
    const confirmed = await confirm({
      title: "Deactivate user",
      message: `Deactivate ${user.email}? Their access tokens are rejected until they are reactivated.`,
      confirmLabel: "Deactivate",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    await runUserMutation(user.id, (token) => deactivatePlatformUser(token, user.id));
  }

  async function reactivateUser(user: PlatformUserSummary | PlatformUserDetail): Promise<void> {
    const confirmed = await confirm({
      title: "Reactivate user",
      message: `Reactivate ${user.email}? They will be able to sign in again.`,
      confirmLabel: "Reactivate",
    });
    if (!confirmed) {
      return;
    }
    await runUserMutation(user.id, (token) => reactivatePlatformUser(token, user.id));
  }

  async function grantAuditor(user: PlatformUserSummary | PlatformUserDetail): Promise<void> {
    const confirmed = await confirm({
      title: "Grant auditor role",
      message: `Grant the read-only platform auditor role to ${user.email}?`,
      confirmLabel: "Grant auditor",
    });
    if (!confirmed) {
      return;
    }
    await runUserMutation(user.id, (token) => grantPlatformAuditor(token, user.id));
  }

  async function revokeAuditor(user: PlatformUserSummary | PlatformUserDetail): Promise<void> {
    const confirmed = await confirm({
      title: "Revoke auditor role",
      message: `Revoke the platform auditor role from ${user.email}? They return to an ordinary user.`,
      confirmLabel: "Revoke auditor",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    await runUserMutation(user.id, (token) => revokePlatformAuditor(token, user.id));
  }

  async function removeMembership(
    user: PlatformUserDetail,
    membership: PlatformUserMembership,
  ): Promise<void> {
    const confirmed = await confirm({
      title: "Remove workspace membership",
      message: `Remove ${user.email} from ${membership.workspace_name}? A workspace's last owner cannot be removed.`,
      confirmLabel: "Remove membership",
      tone: "danger",
    });
    if (!confirmed) {
      return;
    }
    await runUserMutation(user.id, (token) =>
      removePlatformWorkspaceMember(token, membership.workspace_id, user.id),
    );
  }

  return {
    platformView,
    setPlatformView,
    canMutate,
    // overview
    overview,
    isLoadingOverview,
    overviewError,
    refreshOverview: loadOverview,
    // users
    userFilters,
    userList,
    isLoadingUsers,
    userError,
    applyUserFilters,
    setUserOffset,
    // detail drawer
    selectedUserId,
    userDetail,
    isLoadingUserDetail,
    userDetailError,
    openUserDetail,
    closeUserDetail,
    // audit
    auditFilters,
    auditList,
    isLoadingAudit,
    auditError,
    applyAuditFilters,
    setAuditOffset,
    // mutations
    mutatingUserIds,
    mutationError,
    deactivateUser,
    reactivateUser,
    grantAuditor,
    revokeAuditor,
    removeMembership,
  };
}

export type PlatformAdminModel = ReturnType<typeof usePlatformAdmin>;
