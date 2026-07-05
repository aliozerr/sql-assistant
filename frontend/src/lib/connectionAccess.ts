import type { DatabaseConnectionAccessGrant, WorkspaceMember } from "../types";

/**
 * Members eligible for a new access grant on a restricted connection.
 *
 * Owners and admins always have implicit access, so only plain members are
 * offered, and members who already hold a grant are excluded.
 */
export function availableMembersForGrant(
  members: WorkspaceMember[],
  grants: DatabaseConnectionAccessGrant[],
): WorkspaceMember[] {
  const grantedUserIds = new Set(grants.map((grant) => grant.user_id));
  return members.filter(
    (member) => member.role === "member" && !grantedUserIds.has(member.user_id),
  );
}

/** Human-readable label for an access grant row. */
export function grantDisplayName(grant: DatabaseConnectionAccessGrant): string {
  return grant.full_name?.trim() ? grant.full_name : grant.email;
}

/** Short summary of a connection's access state for list rows. */
export function describeAccessState(
  accessRestricted: boolean,
  grantCount: number,
): string {
  if (!accessRestricted) {
    return "All members";
  }
  if (grantCount === 0) {
    return "Admins only";
  }
  return grantCount === 1 ? "Admins + 1 member" : `Admins + ${grantCount} members`;
}
