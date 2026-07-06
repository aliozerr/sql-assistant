import { describe, expect, it } from "vitest";

import { normalizeEmail, parseInvitationTokenFromHash } from "./invitationLinks";

describe("parseInvitationTokenFromHash", () => {
  it("returns null when the hash is not an invitation", () => {
    expect(parseInvitationTokenFromHash("")).toBeNull();
    expect(parseInvitationTokenFromHash("#overview")).toBeNull();
    expect(parseInvitationTokenFromHash("#invit/abc")).toBeNull();
  });

  it("extracts and decodes the token from an invitation hash", () => {
    expect(parseInvitationTokenFromHash("#invite/token-123")).toBe("token-123");
    expect(parseInvitationTokenFromHash("invite/token-123")).toBe("token-123");
    expect(parseInvitationTokenFromHash("#invite/a%20b")).toBe("a b");
  });

  it("returns null when the token is blank after trimming", () => {
    expect(parseInvitationTokenFromHash("#invite/")).toBeNull();
    expect(parseInvitationTokenFromHash("#invite/%20")).toBeNull();
  });
});

describe("normalizeEmail", () => {
  it("trims and lowercases the email", () => {
    expect(normalizeEmail("  User@Example.COM ")).toBe("user@example.com");
  });
});
