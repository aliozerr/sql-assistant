import { Copy, Mail, Trash2 } from "lucide-react";

import { FormError } from "./FormError";
import type { FormEvent } from "react";

import type {
  Workspace,
  WorkspaceInvitation,
  WorkspaceInvitationRole,
  WorkspaceMember,
  WorkspaceRole,
} from "./types";

type WorkspaceAccessPanelProps = {
  workspace: Workspace | null;
  members: WorkspaceMember[];
  invitations: WorkspaceInvitation[];
  error: string | null;
  isLoading: boolean;
  isLoadingMembers: boolean;
  isCreating: boolean;
  inviteEmail: string;
  inviteRole: WorkspaceInvitationRole;
  latestInvitationToken: string | null;
  removingMemberIds: string[];
  revokingInvitationIds: string[];
  updatingMemberIds: string[];
  onInviteEmailChange: (email: string) => void;
  onInviteRoleChange: (role: WorkspaceInvitationRole) => void;
  onCreateInvitation: (event: FormEvent<HTMLFormElement>) => void;
  onCopyInvitationLink: () => void;
  onMemberRoleChange: (member: WorkspaceMember, role: WorkspaceInvitationRole) => void;
  onRemoveMember: (member: WorkspaceMember) => void;
  onRevokeInvitation: (invitation: WorkspaceInvitation) => void;
};

/** Render workspace invitation controls for workspace admins. */
export function WorkspaceAccessPanel({
  workspace,
  members,
  invitations,
  error,
  isLoading,
  isLoadingMembers,
  isCreating,
  inviteEmail,
  inviteRole,
  latestInvitationToken,
  removingMemberIds,
  revokingInvitationIds,
  updatingMemberIds,
  onInviteEmailChange,
  onInviteRoleChange,
  onCreateInvitation,
  onCopyInvitationLink,
  onMemberRoleChange,
  onRemoveMember,
  onRevokeInvitation,
}: WorkspaceAccessPanelProps) {
  const invitationUrl =
    latestInvitationToken === null
      ? null
      : `${window.location.origin}${window.location.pathname}#invite/${latestInvitationToken}`;
  const canMutateMembers = workspace?.role === "owner";

  return (
    <section className="workspace-access-section" id="workspace" aria-label="Workspace access">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Workspace</p>
          <h3>Manage workspace access</h3>
        </div>
        <span>
          {isLoading || isLoadingMembers
            ? "Loading"
            : `${members.length} members · ${invitations.length} invites`}
        </span>
      </div>

      {error ? <FormError>{error}</FormError> : null}

      <div className="workspace-access-grid">
        <form className="connection-card" onSubmit={onCreateInvitation}>
          <div className="connection-card-header">
            <span>
              <Mail size={18} />
            </span>
            <div>
              <h3>Invite user</h3>
              <p>{workspace ? workspace.name : "Select a workspace"}</p>
            </div>
          </div>

          <div className="field-row workspace-invite-fields">
            <label>
              Email
              <input
                onChange={(event) => onInviteEmailChange(event.target.value)}
                placeholder="teammate@example.com"
                required
                type="email"
                value={inviteEmail}
              />
            </label>
            <label>
              Role
              <select
                onChange={(event) =>
                  onInviteRoleChange(event.target.value as WorkspaceInvitationRole)
                }
                value={inviteRole}
              >
                <option value="member">Member</option>
                <option value="admin">Admin</option>
              </select>
            </label>
          </div>

          <p className="form-hint">
            Members can use workspace resources. Admins can manage connections,
            metadata, memory, audit logs, and invitations.
          </p>

          <button
            className="primary-button compact"
            disabled={workspace === null || isCreating || !inviteEmail.trim()}
            type="submit"
          >
            {isCreating ? "Creating" : "Create invite"}
          </button>

          {invitationUrl ? (
            <div className="workspace-invite-link">
              <label>
                Latest invite link
                <input readOnly value={invitationUrl} />
              </label>
              <button
                className="ghost-button compact"
                onClick={onCopyInvitationLink}
                type="button"
              >
                <Copy size={16} />
                Copy
              </button>
            </div>
          ) : null}
        </form>

        <div className="workspace-access-lists">
          <section className="workspace-member-list" aria-label="Workspace members">
            <div className="workspace-access-list-heading">
              <strong>Members</strong>
              <small>{members.length}</small>
            </div>
            {isLoadingMembers ? <p className="empty-state">Loading members...</p> : null}
            {!isLoadingMembers && members.length === 0 ? (
              <p className="empty-state">No members yet.</p>
            ) : null}
            {members.map((member) => {
              const canEditMember = canMutateMembers && member.role !== "owner";
              const isUpdating = updatingMemberIds.includes(member.id);
              const isRemoving = removingMemberIds.includes(member.id);
              return (
                <article data-role={member.role} key={member.id}>
                  <div>
                    <strong title={member.email}>{member.full_name ?? member.email}</strong>
                    <small>{member.email}</small>
                  </div>
                  <WorkspaceRoleControl
                    disabled={!canEditMember || isUpdating || isRemoving}
                    onChange={(role) => onMemberRoleChange(member, role)}
                    role={member.role}
                  />
                  {member.role !== "owner" ? (
                    <button
                      aria-label={`Remove ${member.email}`}
                      className="connection-icon-button danger"
                      disabled={!canEditMember || isRemoving || isUpdating}
                      onClick={() => onRemoveMember(member)}
                      type="button"
                    >
                      <Trash2 size={16} />
                    </button>
                  ) : null}
                </article>
              );
            })}
          </section>

          <section className="workspace-invitation-list" aria-label="Workspace invitations">
            <div className="workspace-access-list-heading">
              <strong>Invitations</strong>
              <small>{invitations.length}</small>
            </div>
            {isLoading ? <p className="empty-state">Loading invitations...</p> : null}
            {!isLoading && invitations.length === 0 ? (
              <p className="empty-state">No invitations yet.</p>
            ) : null}
            {invitations.map((invitation) => {
              const isPending = invitation.status === "pending";
              const isRevoking = revokingInvitationIds.includes(invitation.id);
              return (
                <article
                  className={isPending ? "workspace-invitation-actionable" : undefined}
                  data-status={invitation.status}
                  key={invitation.id}
                >
                  <div>
                    <strong title={invitation.email}>{invitation.email}</strong>
                    <small>
                      {invitation.role} · expires{" "}
                      {new Date(invitation.expires_at).toLocaleString()}
                    </small>
                  </div>
                  <span className={`workspace-invitation-status ${invitation.status}`}>
                    {invitation.status}
                  </span>
                  {isPending ? (
                    <button
                      aria-label={`Revoke invitation for ${invitation.email}`}
                      className="connection-icon-button danger"
                      disabled={isRevoking}
                      onClick={() => onRevokeInvitation(invitation)}
                      type="button"
                    >
                      <Trash2 size={16} />
                    </button>
                  ) : null}
                </article>
              );
            })}
          </section>
        </div>
      </div>
    </section>
  );
}

function WorkspaceRoleControl({
  disabled,
  onChange,
  role,
}: {
  disabled: boolean;
  onChange: (role: WorkspaceInvitationRole) => void;
  role: WorkspaceRole;
}) {
  if (role === "owner") {
    return <span className="workspace-invitation-status accepted">owner</span>;
  }

  return (
    <select
      aria-label="Workspace member role"
      className="workspace-member-role-select"
      disabled={disabled}
      onChange={(event) => onChange(event.target.value as WorkspaceInvitationRole)}
      value={role}
    >
      <option value="member">Member</option>
      <option value="admin">Admin</option>
    </select>
  );
}
