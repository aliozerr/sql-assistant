import { describe, expect, it } from "vitest";

import { getAuditLogStatus } from "./AuditLogList";

describe("getAuditLogStatus", () => {
  it("marks failure events as failed, not succeeded", () => {
    for (const eventType of [
      "auth.login_failed",
      "auth.login_locked",
      "workspace_invitation.email_error",
      "auth.access_denied",
    ]) {
      const status = getAuditLogStatus(eventType);
      expect(status.label).toBe("Failed");
      expect(status.tone).toBe("failure");
    }
  });

  it("treats ordinary completed events as succeeded", () => {
    for (const eventType of ["auth.login", "auth.logout", "chat_query.completed"]) {
      const status = getAuditLogStatus(eventType);
      expect(status.label).toBe("Succeeded");
      expect(status.tone).toBe("success");
    }
  });
});
