import { describe, expect, it } from "vitest";

import { getPasswordRequirements, isPasswordPolicySatisfied } from "./passwordPolicy";

describe("isPasswordPolicySatisfied", () => {
  it("accepts passwords with length, uppercase, number, and special character", () => {
    expect(isPasswordPolicySatisfied("Correct-password1!")).toBe(true);
  });

  it("rejects passwords missing one or more requirements", () => {
    expect(isPasswordPolicySatisfied("correct-password1!")).toBe(false);
    expect(isPasswordPolicySatisfied("Correct-password!")).toBe(false);
    expect(isPasswordPolicySatisfied("Correctpassword1")).toBe(false);
    expect(isPasswordPolicySatisfied("Cor1!")).toBe(false);
  });
});

describe("getPasswordRequirements", () => {
  it("returns requirement states for checklist UI", () => {
    expect(getPasswordRequirements("Correct-password1!")).toEqual([
      { key: "length", label: "At least 8 characters", isMet: true },
      { key: "uppercase", label: "One uppercase letter", isMet: true },
      { key: "number", label: "One number", isMet: true },
      { key: "special", label: "One special character", isMet: true },
    ]);
  });
});
