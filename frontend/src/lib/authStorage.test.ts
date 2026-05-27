import { afterEach, describe, expect, it, vi } from "vitest";

import { clearRememberedAuth, loadRememberedAuth, saveRememberedAuth } from "./authStorage";

const authSession = {
  accessToken: "access-token",
  refreshToken: "refresh-token",
  user: {
    id: "user-1",
    email: "ada@example.com",
    full_name: "Ada Lovelace",
    platform_role: "user" as const,
    is_active: true,
    email_verified_at: null,
  },
};

/** Create a minimal localStorage-compatible test double. */
function createStorageStub(): Storage {
  const values = new Map<string, string>();

  return {
    get length() {
      return values.size;
    },
    clear: vi.fn(() => values.clear()),
    getItem: vi.fn((key: string) => values.get(key) ?? null),
    key: vi.fn((index: number) => Array.from(values.keys())[index] ?? null),
    removeItem: vi.fn((key: string) => values.delete(key)),
    setItem: vi.fn((key: string, value: string) => values.set(key, value)),
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("auth storage", () => {
  it("saves and loads remembered auth sessions", () => {
    const storage = createStorageStub();
    vi.stubGlobal("localStorage", storage);

    saveRememberedAuth(authSession);

    expect(loadRememberedAuth()).toEqual(authSession);
  });

  it("clears remembered auth sessions", () => {
    const storage = createStorageStub();
    vi.stubGlobal("localStorage", storage);

    saveRememberedAuth(authSession);
    clearRememberedAuth();

    expect(loadRememberedAuth()).toBeNull();
  });

  it("ignores invalid remembered auth payloads", () => {
    const storage = createStorageStub();
    vi.stubGlobal("localStorage", storage);
    storage.setItem("sql_assistant_auth_session", JSON.stringify({ accessToken: "missing-user" }));

    expect(loadRememberedAuth()).toBeNull();
  });
});
