import { describe, expect, it } from "vitest";

import { authHeaders, buildApiUrl, extractApiErrorMessage } from "./api";

describe("buildApiUrl", () => {
  it("joins base urls and paths with one slash", () => {
    expect(buildApiUrl("/auth/login", "http://localhost:8000/")).toBe(
      "http://localhost:8000/auth/login",
    );
    expect(buildApiUrl("auth/login", "http://localhost:8000")).toBe(
      "http://localhost:8000/auth/login",
    );
  });
});

describe("extractApiErrorMessage", () => {
  it("returns FastAPI detail messages when available", () => {
    expect(extractApiErrorMessage({ detail: "Invalid credentials." })).toBe(
      "Invalid credentials.",
    );
  });

  it("falls back to a generic message for unknown bodies", () => {
    expect(extractApiErrorMessage({ message: "ignored" })).toBe(
      "Request failed. Please try again.",
    );
  });
});

describe("authHeaders", () => {
  it("builds bearer authorization headers", () => {
    expect(authHeaders("token-123")).toEqual({
      Authorization: "Bearer token-123",
    });
  });
});
