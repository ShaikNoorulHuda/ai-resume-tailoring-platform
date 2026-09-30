import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/proxy", () => ({
  proxyToBackend: vi.fn(async () => new Response("{}")),
}));

import { proxyToBackend } from "@/lib/proxy";
import * as route from "./route";

describe("/api/resume route", () => {
  // KeywordMatchCard loads the resume client-side with GET /api/resume before
  // saving an "I have this" confirmation; without GET it 405s.
  it("proxies GET to the backend without requiring CSRF", async () => {
    expect(typeof (route as Record<string, unknown>).GET).toBe("function");
    const request = new Request("http://localhost/api/resume");
    await (route as unknown as { GET: (r: Request) => Promise<Response> }).GET(request);
    expect(proxyToBackend).toHaveBeenCalledWith("/api/resume", request);
  });
});
