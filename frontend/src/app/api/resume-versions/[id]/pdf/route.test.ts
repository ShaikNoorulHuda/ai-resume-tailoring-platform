import { describe, expect, it, vi } from "vitest";

// vi.mock is hoisted above plain consts, so the mock must be created in vi.hoisted.
const { backendFetch } = vi.hoisted(() => ({
  backendFetch: vi.fn(async () =>
    new Response("%PDF", {
      status: 200,
      headers: { "content-type": "application/pdf", "content-disposition": "inline; x", "x-frame-options": "DENY" },
    })
  ),
}));
vi.mock("@/lib/api", () => ({ backendFetch }));

import { NextRequest } from "next/server";
import { GET } from "./route";

describe("pdf proxy", () => {
  it("forwards inline=1 and never forwards X-Frame-Options", async () => {
    const res = await GET(new NextRequest("http://localhost/api/resume-versions/v1/pdf?inline=1&t=5"), {
      params: Promise.resolve({ id: "v1" }),
    });
    expect(backendFetch).toHaveBeenCalledWith("/api/resume-versions/v1/pdf?inline=1", { method: "GET" });
    expect(res.headers.get("content-disposition")).toBe("inline; x");
    expect(res.headers.get("x-frame-options")).toBeNull();
  });

  it("omits the query when not inline", async () => {
    await GET(new NextRequest("http://localhost/api/resume-versions/v1/pdf"), { params: Promise.resolve({ id: "v1" }) });
    expect(backendFetch).toHaveBeenLastCalledWith("/api/resume-versions/v1/pdf", { method: "GET" });
  });
});
