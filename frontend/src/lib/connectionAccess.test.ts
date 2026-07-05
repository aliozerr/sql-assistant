import { describe, expect, it } from "vitest";

import {
  availableMembersForGrant,
  describeAccessState,
  grantDisplayName,
} from "./connectionAccess";
import type { DatabaseConnectionAccessGrant, WorkspaceMember } from "../types";

function makeMember(overrides: Partial<WorkspaceMember>): WorkspaceMember {
  return {
    id: "membership-1",
    workspace_id: "workspace-1",
    user_id: "user-1",
    email: "member@example.com",
    full_name: null,
    role: "member",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeGrant(
  overrides: Partial<DatabaseConnectionAccessGrant>,
): DatabaseConnectionAccessGrant {
  return {
    user_id: "user-1",
    email: "member@example.com",
    full_name: null,
    granted_at: "2026-01-02T00:00:00Z",
    ...overrides,
  };
}

describe("availableMembersForGrant", () => {
  it("excludes owners and admins because their access is implicit", () => {
    const members = [
      makeMember({ id: "m-1", user_id: "user-1", role: "owner" }),
      makeMember({ id: "m-2", user_id: "user-2", role: "admin" }),
      makeMember({ id: "m-3", user_id: "user-3", role: "member" }),
    ];

    const available = availableMembersForGrant(members, []);

    expect(available.map((member) => member.user_id)).toEqual(["user-3"]);
  });

  it("excludes members who already hold a grant", () => {
    const members = [
      makeMember({ id: "m-1", user_id: "user-1" }),
      makeMember({ id: "m-2", user_id: "user-2" }),
    ];
    const grants = [makeGrant({ user_id: "user-1" })];

    const available = availableMembersForGrant(members, grants);

    expect(available.map((member) => member.user_id)).toEqual(["user-2"]);
  });

  it("returns an empty list when every member is granted", () => {
    const members = [makeMember({ id: "m-1", user_id: "user-1" })];
    const grants = [makeGrant({ user_id: "user-1" })];

    expect(availableMembersForGrant(members, grants)).toEqual([]);
  });
});

describe("grantDisplayName", () => {
  it("prefers the full name when present", () => {
    expect(grantDisplayName(makeGrant({ full_name: "Ada Lovelace" }))).toBe("Ada Lovelace");
  });

  it("falls back to the email for blank names", () => {
    expect(grantDisplayName(makeGrant({ full_name: "  " }))).toBe("member@example.com");
    expect(grantDisplayName(makeGrant({ full_name: null }))).toBe("member@example.com");
  });
});

describe("describeAccessState", () => {
  it("describes unrestricted connections as open to all members", () => {
    expect(describeAccessState(false, 3)).toBe("All members");
  });

  it("describes restricted connections by grant count", () => {
    expect(describeAccessState(true, 0)).toBe("Admins only");
    expect(describeAccessState(true, 1)).toBe("Admins + 1 member");
    expect(describeAccessState(true, 4)).toBe("Admins + 4 members");
  });
});
