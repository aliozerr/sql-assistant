export const dashboardSections = [
  { id: "overview", label: "Overview", navIndex: "01" },
  { id: "connections", label: "Connections", navIndex: "02" },
  { id: "metadata", label: "Metadata", navIndex: "03" },
  { id: "audit", label: "Audit logs", navIndex: "04" },
  { id: "chat", label: "Chat", navIndex: "05" },
  { id: "memory", label: "Memory", navIndex: "06" },
  { id: "workspace", label: "Workspace", navIndex: "07" },
  { id: "metrics", label: "Metrics", navIndex: "08" },
  { id: "docs", label: "Docs", navIndex: "09" },
] as const;

export type DashboardSectionId = (typeof dashboardSections)[number]["id"];

/** Return the dashboard section from the current URL hash when it is known. */
export function getInitialDashboardSection(): DashboardSectionId {
  const hash = globalThis.location?.hash.replace("#", "");
  const matchedSection = dashboardSections.find((section) => section.id === hash);
  return matchedSection?.id ?? "overview";
}
