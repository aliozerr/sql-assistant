/**
 * Parse a workspace invitation token from a URL hash (e.g. "#invite/<token>").
 * Returns the decoded, trimmed token, or null when the hash does not carry an
 * invitation.
 */
export function parseInvitationTokenFromHash(hash: string): string | null {
  const normalized = hash.replace(/^#/, "");
  if (!normalized.startsWith("invite/")) {
    return null;
  }
  return decodeURIComponent(normalized.replace(/^invite\//, "")).trim() || null;
}

/** Normalize an email for case-insensitive comparison. */
export function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}
