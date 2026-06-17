import { afterEach, describe, expect, it, vi } from "vitest";

import { createDashboard, deleteDashboard, listDashboards, updateDashboard } from "./api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("dashboard api", () => {
  it("lists dashboards for a workspace", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse([]));
    vi.stubGlobal("fetch", fetchMock);

    await listDashboards("tok", "ws1");

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/workspaces/ws1/dashboards");
    expect(options.headers).toMatchObject({ Authorization: "Bearer tok" });
  });

  it("creates a dashboard preserving the submitted report order", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: "d1" }, 201));
    vi.stubGlobal("fetch", fetchMock);

    await createDashboard("tok", "ws1", {
      name: "Overview",
      saved_report_ids: ["r2", "r1"],
    });

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/workspaces/ws1/dashboards");
    expect(options.method).toBe("POST");
    expect(JSON.parse(options.body as string)).toEqual({
      name: "Overview",
      saved_report_ids: ["r2", "r1"],
    });
  });

  it("patches a dashboard name", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: "d1" }));
    vi.stubGlobal("fetch", fetchMock);

    await updateDashboard("tok", "ws1", "d1", { name: "Renamed" });

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/workspaces/ws1/dashboards/d1");
    expect(options.method).toBe("PATCH");
    expect(JSON.parse(options.body as string)).toEqual({ name: "Renamed" });
  });

  it("deletes a dashboard", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await deleteDashboard("tok", "ws1", "d1");

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/workspaces/ws1/dashboards/d1");
    expect(options.method).toBe("DELETE");
  });
});
