import { Copy, Mail, Trash2 } from "lucide-react";
import type { FormEvent } from "react";

import type {
  Workspace,
  WorkspaceInvitation,
  WorkspaceInvitationRole,
} from "./types";

type WorkspaceAccessPanelProps = {
  workspace: Workspace | null;
  invitations: WorkspaceInvitation[];
  error: string | null;
  isLoading: boolean;
  isCreating: boolean;
  inviteEmail: string;
  inviteRole: WorkspaceInvitationRole;
  latestInvitationToken: string | null;
  revokingInvitationIds: string[];
  onInviteEmailChange: (email: string) => void;
  onInviteRoleChange: (role: WorkspaceInvitationRole) => void;
  onCreateInvitation: (event: FormEvent<HTMLFormElement>) => void;
  onCopyInvitationLink: () => void;
  onRevokeInvitation: (invitation: WorkspaceInvitation) => void;
};

/** Render workspace invitation controls for workspace admins. */
export function WorkspaceAccessPanel({
  workspace,
  invitations,
  error,
  isLoading,
  isCreating,
  inviteEmail,
  inviteRole,
  latestInvitationToken,
  revokingInvitationIds,
  onInviteEmailChange,
  onInviteRoleChange,
  onCreateInvitation,
  onCopyInvitationLink,
  onRevokeInvitation,
}: WorkspaceAccessPanelProps) {
  const invitationUrl =
    latestInvitationToken === null
      ? null
      : `${window.location.origin}${window.location.pathname}#invite/${latestInvitationToken}`;

  return (
    <section className="workspace-access-section" id="workspace" aria-label="Workspace access">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Workspace</p>
          <h3>Manage workspace access</h3>
        </div>
        <span>{isLoading ? "Loading" : `${invitations.length} invites`}</span>
      </div>

      {error ? <p className="form-error">{error}</p> : null}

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

        <section className="workspace-invitation-list" aria-label="Workspace invitations">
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
                    {invitation.role} · expires {new Date(invitation.expires_at).toLocaleString()}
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
    </section>
  );
}
