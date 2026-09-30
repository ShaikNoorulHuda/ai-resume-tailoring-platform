import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/proxy", () => ({ proxyToBackend: vi.fn(async () => new Response("{}")) }));

import { proxyToBackend } from "@/lib/proxy";
import { PUT } from "./route";
import { POST } from "./reset/route";

const params = { params: Promise.resolve({ id: "v1" }) };

describe("resume-version proxy routes", () => {
  it("PUT proxies to the backend with CSRF", async () => {
    const request = new Request("http://localhost/api/resume-versions/v1", { method: "PUT" });
    await PUT(request as never, params);
    expect(proxyToBackend).toHaveBeenCalledWith("/api/resume-versions/v1", request, { csrf: true });
  });

  it("reset POST proxies with CSRF", async () => {
    const request = new Request("http://localhost/api/resume-versions/v1/reset", { method: "POST" });
    await POST(request as never, params);
    expect(proxyToBackend).toHaveBeenCalledWith("/api/resume-versions/v1/reset", request, { csrf: true });
  });
});
