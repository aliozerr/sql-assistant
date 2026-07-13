// Pure, DOM-free helpers for the platform-admin console: role checks, usage
// series shaping, filter query-string building, and pagination math. Kept out of
// the components so they are unit-testable without jsdom (repo convention).

import type {
  PlatformAuditFilters,
  PlatformDailyUsage,
  PlatformRole,
  PlatformUserListFilters,
} from "../types";

/** True when the role may open the platform console (read-only or full). */
export function canAccessPlatformConsole(role: PlatformRole): boolean {
  return role === "admin" || role === "platform_auditor";
}

/** True only for the full platform administrator (may mutate the console). */
export function isPlatformAdmin(role: PlatformRole): boolean {
  return role === "admin";
}

/** True for the read-only platform auditor role. */
export function isPlatformAuditor(role: PlatformRole): boolean {
  return role === "platform_auditor";
}

/** Human label for a platform role, used in badges and detail views. */
export function platformRoleLabel(role: PlatformRole): string {
  if (role === "admin") {
    return "Admin";
  }
  if (role === "platform_auditor") {
    return "Auditor";
  }
  return "User";
}

/**
 * Stable badge-tone key for a platform role, mapped to a CSS modifier class so
 * the three roles read distinctly (admin/auditor/user) without color alone.
 */
export function platformRoleTone(role: PlatformRole): "admin" | "auditor" | "user" {
  if (role === "admin") {
    return "admin";
  }
  if (role === "platform_auditor") {
    return "auditor";
  }
  return "user";
}

/** One point of the platform usage time series, shaped for the chart. */
export type PlatformUsagePoint = {
  date: string;
  calls: number;
  errors: number;
  tokens: number;
};

/**
 * Shape the dense daily usage rows into chart points: rename to display fields
 * and fold input+output tokens into a single token measure. The backend already
 * returns a zero-filled, chronologically ordered window, so this preserves order.
 */
export function toPlatformUsageSeries(daily: PlatformDailyUsage[]): PlatformUsagePoint[] {
  return daily.map((day) => ({
    date: day.date,
    calls: day.call_count,
    errors: day.error_count,
    tokens: day.input_tokens + day.output_tokens,
  }));
}

/** Window totals for the usage caption (calls, errors, and combined tokens). */
export function summarizePlatformUsage(daily: PlatformDailyUsage[]): {
  totalCalls: number;
  totalErrors: number;
  totalTokens: number;
} {
  return daily.reduce(
    (accumulator, day) => ({
      totalCalls: accumulator.totalCalls + day.call_count,
      totalErrors: accumulator.totalErrors + day.error_count,
      totalTokens: accumulator.totalTokens + day.input_tokens + day.output_tokens,
    }),
    { totalCalls: 0, totalErrors: 0, totalTokens: 0 },
  );
}

function withQueryPrefix(params: URLSearchParams): string {
  const queryString = params.toString();
  return queryString ? `?${queryString}` : "";
}

/**
 * Build the query string for `GET /platform/users`. Blank text filters are
 * omitted; `is_active` is only sent when it is an explicit boolean (null/undefined
 * means "any state"); limit/offset are always sent for stable pagination.
 */
export function buildPlatformUserListParams(filters: PlatformUserListFilters): string {
  const params = new URLSearchParams();
  const email = filters.email?.trim();
  if (email) {
    params.set("email", email);
  }
  if (filters.is_active === true || filters.is_active === false) {
    params.set("is_active", String(filters.is_active));
  }
  if (filters.limit !== undefined) {
    params.set("limit", String(filters.limit));
  }
  if (filters.offset !== undefined) {
    params.set("offset", String(filters.offset));
  }
  return withQueryPrefix(params);
}

/**
 * Build the query string for `GET /platform/audit-events`. Blank filters are
 * omitted; limit/offset are always sent for stable pagination.
 */
export function buildPlatformAuditParams(filters: PlatformAuditFilters): string {
  const params = new URLSearchParams();
  const userId = filters.user_id?.trim();
  if (userId) {
    params.set("user_id", userId);
  }
  const workspaceId = filters.workspace_id?.trim();
  if (workspaceId) {
    params.set("workspace_id", workspaceId);
  }
  const prefix = filters.event_type_prefix?.trim();
  if (prefix) {
    params.set("event_type_prefix", prefix);
  }
  if (filters.start) {
    params.set("start", filters.start);
  }
  if (filters.end) {
    params.set("end", filters.end);
  }
  if (filters.limit !== undefined) {
    params.set("limit", String(filters.limit));
  }
  if (filters.offset !== undefined) {
    params.set("offset", String(filters.offset));
  }
  return withQueryPrefix(params);
}

/** True when a further page exists after the current window. */
export function platformHasNextPage(total: number, limit: number, offset: number): boolean {
  return offset + limit < total;
}

/** True when there is a page before the current window. */
export function platformHasPrevPage(offset: number): boolean {
  return offset > 0;
}

/** Offset for the next page, clamped so it never runs past the last page. */
export function platformNextOffset(total: number, limit: number, offset: number): number {
  const nextOffset = offset + limit;
  return nextOffset >= total ? offset : nextOffset;
}

/** Offset for the previous page, clamped at zero. */
export function platformPrevOffset(limit: number, offset: number): number {
  return Math.max(0, offset - limit);
}

/**
 * Describe the current page window, e.g. "1–50 of 120". Returns a neutral
 * message when there are no rows so the caption never reads "1–0 of 0".
 */
export function describePlatformRange(total: number, limit: number, offset: number): string {
  if (total === 0) {
    return "No results";
  }
  const first = offset + 1;
  const last = Math.min(offset + limit, total);
  return `${first}–${last} of ${total}`;
}
