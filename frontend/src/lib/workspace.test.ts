import { describe, expect, it } from "vitest";

import type { Workspace } from "../types";
import { getInitialWorkspace, getWorkspaceInitials } from "./workspace";

describe("getInitialWorkspace", () => {
  it("returns the first workspace when workspaces exist", () => {
    const workspaces: Workspace[] = [
      { id: "1", name: "Ada Analytics", slug: "ada-analytics", role: "owner" },
      { id: "2", name: "Grace Reporting", slug: "grace-reporting", role: "owner" },
    ];

    expect(getInitialWorkspace(workspaces)).toEqual(workspaces[0]);
  });

  it("returns null when there are no workspaces", () => {
    expect(getInitialWorkspace([])).toBeNull();
  });
});

describe("getWorkspaceInitials", () => {
  it("builds initials from up to two words", () => {
    expect(getWorkspaceInitials("Ada Analytics Team")).toBe("AA");
    expect(getWorkspaceInitials("research")).toBe("R");
  });

  it("falls back when the name is blank", () => {
    expect(getWorkspaceInitials("   ")).toBe("W");
  });
});
