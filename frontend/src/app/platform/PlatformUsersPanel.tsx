import { useState } from "react";
import { ChevronLeft, ChevronRight, Search, X } from "lucide-react";

import { FormError } from "../../FormError";
import { ScrollableRegion } from "../../ScrollableRegion";
import {
  describePlatformRange,
  platformHasNextPage,
  platformHasPrevPage,
  platformNextOffset,
  platformPrevOffset,
  platformRoleLabel,
  platformRoleTone,
} from "../../lib/platformAdmin";
import type {
  PlatformRole,
  PlatformUserDetail,
  PlatformUserSummary,
} from "../../types";
import { PLATFORM_USER_PAGE_LIMIT, type PlatformAdminModel } from "../usePlatformAdmin";

type StateFilterValue = "all" | "active" | "inactive";

function stateFilterToValue(isActive: boolean | null): StateFilterValue {
  if (isActive === true) {
    return "active";
  }
  if (isActive === false) {
    return "inactive";
  }
  return "all";
}

function valueToStateFilter(value: StateFilterValue): boolean | null {
  if (value === "active") {
    return true;
  }
  if (value === "inactive") {
    return false;
  }
  return null;
}

export function PlatformRoleBadge({ role }: { role: PlatformRole }) {
  return (
    <span className={`platform-role-badge ${platformRoleTone(role)}`}>
      {platformRoleLabel(role)}
    </span>
  );
}

function formatTimestamp(value: string | null): string {
  if (value === null) {
    return "No activity";
  }
  return new Date(value).toLocaleString();
}

export function PlatformUsersPanel({
  model,
  currentUserId,
}: {
  model: PlatformAdminModel;
  currentUserId: string;
}) {
  const {
    userFilters,
    userList,
    isLoadingUsers,
    userError,
    applyUserFilters,
    setUserOffset,
    openUserDetail,
    selectedUserId,
  } = model;
  const [emailDraft, setEmailDraft] = useState(userFilters.email);

  const users = userList?.users ?? [];
  const total = userList?.total ?? 0;
  const offset = userFilters.offset;

  return (
    <section className="platform-users" aria-label="Platform users">
      <div className="platform-filter-bar">
        <form
          className="platform-search-form"
          onSubmit={(event) => {
            event.preventDefault();
            applyUserFilters({ email: emailDraft.trim() });
          }}
        >
          <div className="platform-search-input">
            <Search size={15} />
            <input
              aria-label="Search users by email"
              onChange={(event) => setEmailDraft(event.target.value)}
              placeholder="Filter by email"
              value={emailDraft}
            />
            {emailDraft ? (
              <button
                aria-label="Clear email filter"
                className="platform-search-clear"
                onClick={() => {
                  setEmailDraft("");
                  applyUserFilters({ email: "" });
                }}
                type="button"
              >
                <X size={14} />
              </button>
            ) : null}
          </div>
          <button className="ghost-button compact" type="submit">
            Search
          </button>
        </form>

        <label className="platform-state-filter">
          State
          <select
            onChange={(event) =>
              applyUserFilters({
                isActive: valueToStateFilter(event.target.value as StateFilterValue),
              })
            }
            value={stateFilterToValue(userFilters.isActive)}
          >
            <option value="all">All</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </label>
      </div>

      {userError ? <FormError>{userError}</FormError> : null}

      <ScrollableRegion className="platform-table-scroll" label="Platform users table">
        <table className="platform-user-table">
          <thead>
            <tr>
              <th scope="col">Email</th>
              <th scope="col">Role</th>
              <th scope="col">State</th>
              <th scope="col">Workspaces</th>
              <th scope="col">Last activity</th>
            </tr>
          </thead>
          <tbody>
            {users.map((user) => (
              <tr
                className={selectedUserId === user.id ? "selected" : ""}
                key={user.id}
              >
                <td>
                  <button
                    className="platform-user-email"
                    onClick={() => openUserDetail(user.id)}
                    type="button"
                  >
                    {user.email}
                  </button>
                </td>
                <td>
                  <PlatformRoleBadge role={user.platform_role} />
                </td>
                <td>
                  <StateBadge isActive={user.is_active} />
                </td>
                <td>{user.workspace_count}</td>
                <td className="platform-user-activity">{formatTimestamp(user.last_activity_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        {users.length === 0 ? (
          <p className="empty-state">
            {isLoadingUsers ? "Loading users…" : "No users match these filters."}
          </p>
        ) : null}
      </ScrollableRegion>

      <div className="platform-pagination">
        <span>{describePlatformRange(total, PLATFORM_USER_PAGE_LIMIT, offset)}</span>
        <div className="platform-pagination-buttons">
          <button
            className="ghost-button compact"
            disabled={!platformHasPrevPage(offset) || isLoadingUsers}
            onClick={() => setUserOffset(platformPrevOffset(PLATFORM_USER_PAGE_LIMIT, offset))}
            type="button"
          >
            <ChevronLeft size={15} />
            Previous
          </button>
          <button
            className="ghost-button compact"
            disabled={
              !platformHasNextPage(total, PLATFORM_USER_PAGE_LIMIT, offset) || isLoadingUsers
            }
            onClick={() =>
              setUserOffset(platformNextOffset(total, PLATFORM_USER_PAGE_LIMIT, offset))
            }
            type="button"
          >
            Next
            <ChevronRight size={15} />
          </button>
        </div>
      </div>

      {selectedUserId !== null ? (
        <PlatformUserDrawer currentUserId={currentUserId} model={model} />
      ) : null}
    </section>
  );
}

function StateBadge({ isActive }: { isActive: boolean }) {
  return (
    <span className={`platform-state-badge ${isActive ? "active" : "inactive"}`}>
      {isActive ? "Active" : "Suspended"}
    </span>
  );
}

function PlatformUserDrawer({
  model,
  currentUserId,
}: {
  model: PlatformAdminModel;
  currentUserId: string;
}) {
  const {
    userDetail,
    isLoadingUserDetail,
    userDetailError,
    closeUserDetail,
    canMutate,
    mutatingUserIds,
    mutationError,
    deactivateUser,
    reactivateUser,
    grantAuditor,
    revokeAuditor,
    removeMembership,
  } = model;

  const isBusy = userDetail !== null && mutatingUserIds.includes(userDetail.id);

  return (
    <div className="platform-drawer-overlay" onClick={closeUserDetail} role="presentation">
      <aside
        aria-label="User detail"
        aria-modal="true"
        className="platform-drawer"
        onClick={(event) => event.stopPropagation()}
        role="dialog"
      >
        <div className="platform-drawer-header">
          <div>
            <p className="eyebrow">User detail</p>
            <h3>{userDetail?.email ?? "Loading…"}</h3>
          </div>
          <button aria-label="Close" className="ghost-button compact" onClick={closeUserDetail} type="button">
            <X size={16} />
          </button>
        </div>

        {userDetailError ? <FormError>{userDetailError}</FormError> : null}
        {mutationError ? <FormError>{mutationError}</FormError> : null}

        {userDetail === null ? (
          <p className="empty-state">{isLoadingUserDetail ? "Loading user…" : "No user selected."}</p>
        ) : (
          <PlatformUserDrawerBody
            canMutate={canMutate}
            currentUserId={currentUserId}
            detail={userDetail}
            isBusy={isBusy}
            onDeactivate={() => void deactivateUser(userDetail)}
            onGrantAuditor={() => void grantAuditor(userDetail)}
            onReactivate={() => void reactivateUser(userDetail)}
            onRemoveMembership={(membership) => void removeMembership(userDetail, membership)}
            onRevokeAuditor={() => void revokeAuditor(userDetail)}
          />
        )}
      </aside>
    </div>
  );
}

function PlatformUserDrawerBody({
  detail,
  canMutate,
  currentUserId,
  isBusy,
  onDeactivate,
  onReactivate,
  onGrantAuditor,
  onRevokeAuditor,
  onRemoveMembership,
}: {
  detail: PlatformUserDetail;
  canMutate: boolean;
  currentUserId: string;
  isBusy: boolean;
  onDeactivate: () => void;
  onReactivate: () => void;
  onGrantAuditor: () => void;
  onRevokeAuditor: () => void;
  onRemoveMembership: (membership: PlatformUserDetail["memberships"][number]) => void;
}) {
  const isSelf = detail.id === currentUserId;

  return (
    <div className="platform-drawer-body">
      <div className="platform-drawer-meta">
        <PlatformRoleBadge role={detail.platform_role} />
        <StateBadge isActive={detail.is_active} />
        {detail.full_name ? <span className="platform-drawer-name">{detail.full_name}</span> : null}
      </div>

      <div className="platform-stat-grid platform-drawer-stats" aria-label="User counts">
        <MiniStat label="Workspaces" value={detail.workspace_count} />
        <MiniStat label="Chat sessions" value={detail.chat_session_count} />
        <MiniStat label="Databases used" value={detail.database_connections_used} />
        <MiniStat label={`Calls (${detail.usage.window_days}d)`} value={detail.usage.call_count} />
        <MiniStat label={`Errors (${detail.usage.window_days}d)`} value={detail.usage.error_count} />
      </div>

      <div className="platform-drawer-section">
        <p className="eyebrow">Memberships</p>
        {detail.memberships.length === 0 ? (
          <p className="empty-state">No workspace memberships.</p>
        ) : (
          <div className="platform-membership-list">
            {detail.memberships.map((membership) => (
              <article key={membership.workspace_id}>
                <div>
                  <strong>{membership.workspace_name}</strong>
                  <small>{membership.role}</small>
                </div>
                {canMutate ? (
                  <button
                    className="ghost-button compact danger"
                    disabled={isBusy}
                    onClick={() => onRemoveMembership(membership)}
                    type="button"
                  >
                    Remove
                  </button>
                ) : null}
              </article>
            ))}
          </div>
        )}
      </div>

      {canMutate ? (
        <div className="platform-drawer-actions">
          <p className="eyebrow">Actions</p>
          <div className="platform-drawer-action-buttons">
            {detail.is_active ? (
              <button
                className="ghost-button compact danger"
                disabled={isBusy || isSelf}
                onClick={onDeactivate}
                title={isSelf ? "You cannot deactivate your own account." : undefined}
                type="button"
              >
                Deactivate
              </button>
            ) : (
              <button
                className="primary-button compact"
                disabled={isBusy}
                onClick={onReactivate}
                type="button"
              >
                Reactivate
              </button>
            )}

            {detail.platform_role === "user" ? (
              <button
                className="ghost-button compact"
                disabled={isBusy}
                onClick={onGrantAuditor}
                type="button"
              >
                Grant auditor
              </button>
            ) : null}
            {detail.platform_role === "platform_auditor" ? (
              <button
                className="ghost-button compact"
                disabled={isBusy}
                onClick={onRevokeAuditor}
                type="button"
              >
                Revoke auditor
              </button>
            ) : null}
          </div>
          {isSelf ? (
            <small className="platform-drawer-hint">
              You cannot deactivate your own administrator account.
            </small>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function MiniStat({ label, value }: { label: string; value: number }) {
  return (
    <article className="metrics-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}
