import type { Workspace } from "../types";

export function getInitialWorkspace(workspaces: Workspace[]): Workspace | null {
  return workspaces[0] ?? null;
}

export function canManageWorkspace(workspace: Workspace | null): boolean {
  return workspace?.role === "owner" || workspace?.role === "admin";
}

export function getWorkspaceInitials(name: string): string {
  const words = name
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2);

  if (words.length === 0) {
    return "W";
  }

  return words.map((word) => word[0].toUpperCase()).join("");
}
