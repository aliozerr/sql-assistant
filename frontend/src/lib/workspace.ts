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

  // Use the first Unicode code point (not the first UTF-16 unit) so multi-byte
  // names (emoji, surrogate pairs) don't render a broken half-character.
  return words.map((word) => ([...word][0] ?? "").toUpperCase()).join("");
}
