export const dashboardSections = [
  { id: "overview", label: "Overview", navIndex: "01" },
  { id: "connections", label: "Connections", navIndex: "02" },
  { id: "metadata", label: "Metadata", navIndex: "03" },
  { id: "audit", label: "Audit logs", navIndex: "04" },
  { id: "chat", label: "Chat", navIndex: "05" },
  { id: "reports", label: "Reports", navIndex: "06" },
  { id: "dashboards", label: "Dashboards", navIndex: "07" },
  { id: "memory", label: "Memory", navIndex: "08" },
  { id: "workspace", label: "Workspace", navIndex: "09" },
  { id: "metrics", label: "Metrics", navIndex: "10" },
  { id: "docs", label: "Docs", navIndex: "11" },
] as const;

export type DashboardSectionId = (typeof dashboardSections)[number]["id"];

/**
 * The platform-admin console nav entry. It is not part of `dashboardSections`
 * (which are workspace-scoped and shown to everyone); it renders only for users
 * whose platform role grants console access.
 */
export const platformNavSection = { id: "platform", label: "Platform" } as const;

/** A dashboard section id, plus the role-gated platform console. */
export type AppSectionId = DashboardSectionId | typeof platformNavSection.id;

/** Return the dashboard section from the current URL hash when it is known. */
export function getInitialDashboardSection(): DashboardSectionId {
  const hash = globalThis.location?.hash.replace("#", "");
  const matchedSection = dashboardSections.find((section) => section.id === hash);
  return matchedSection?.id ?? "overview";
}

/**
 * Resolve the initial section including the platform console. Access is not
 * checked here (the hash is role-agnostic); the caller must fall back when the
 * viewer lacks platform access.
 */
export function getInitialAppSection(): AppSectionId {
  const hash = globalThis.location?.hash.replace("#", "");
  if (hash === platformNavSection.id) {
    return platformNavSection.id;
  }
  return getInitialDashboardSection();
}
