export const dashboardSections = [
  { id: "overview", label: "Overview" },
  { id: "connections", label: "Connections" },
  { id: "metadata", label: "Metadata" },
  { id: "audit", label: "Audit logs" },
  { id: "chat", label: "Chat" },
  { id: "memory", label: "Memory" },
] as const;

export type DashboardSectionId = (typeof dashboardSections)[number]["id"];

/** Return the dashboard section from the current URL hash when it is known. */
export function getInitialDashboardSection(): DashboardSectionId {
  const hash = globalThis.location?.hash.replace("#", "");
  const matchedSection = dashboardSections.find((section) => section.id === hash);
  return matchedSection?.id ?? "overview";
}
