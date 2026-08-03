import { describe, expect, it } from "vitest";

import type { Workspace } from "../types";
import { canManageWorkspace, getInitialWorkspace, getWorkspaceInitials } from "./workspace";

describe("getInitialWorkspace", () => {
  it("returns the first workspace when workspaces exist", () => {
    const workspaces: Workspace[] = [
      {
        id: "1",
        name: "Ada Analytics",
        slug: "ada-analytics",
        role: "owner",
        response_language: "auto",
        improvement_telemetry_enabled: true,
        llm_schema_sample_sharing_enabled: false,
        llm_result_sharing_enabled: false,
        query_memory_embedding_sharing_enabled: false,
      },
      {
        id: "2",
        name: "Grace Reporting",
        slug: "grace-reporting",
        role: "owner",
        response_language: "auto",
        improvement_telemetry_enabled: true,
        llm_schema_sample_sharing_enabled: false,
        llm_result_sharing_enabled: false,
        query_memory_embedding_sharing_enabled: false,
      },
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

describe("canManageWorkspace", () => {
  it("allows owners and admins to manage workspace settings", () => {
    expect(
      canManageWorkspace({
        id: "1",
        name: "Ada",
        slug: "ada",
        role: "owner",
        response_language: "auto",
        improvement_telemetry_enabled: true,
        llm_schema_sample_sharing_enabled: false,
        llm_result_sharing_enabled: false,
        query_memory_embedding_sharing_enabled: false,
      }),
    ).toBe(true);
    expect(
      canManageWorkspace({
        id: "2",
        name: "Grace",
        slug: "grace",
        role: "admin",
        response_language: "tr",
        improvement_telemetry_enabled: true,
        llm_schema_sample_sharing_enabled: false,
        llm_result_sharing_enabled: false,
        query_memory_embedding_sharing_enabled: false,
      }),
    ).toBe(true);
  });

  it("rejects members and missing workspaces", () => {
    expect(
      canManageWorkspace({
        id: "3",
        name: "Linus",
        slug: "linus",
        role: "member",
        response_language: "en",
        improvement_telemetry_enabled: true,
        llm_schema_sample_sharing_enabled: false,
        llm_result_sharing_enabled: false,
        query_memory_embedding_sharing_enabled: false,
      }),
    ).toBe(false);
    expect(canManageWorkspace(null)).toBe(false);
  });
});
