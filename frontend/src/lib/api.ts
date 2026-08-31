import { cookies, headers } from "next/headers";

import type { ApiEnvelope } from "@/lib/types";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/**
 * Low-level proxy fetch: forwards the incoming request's cookies to the
 * FastAPI backend and returns the raw Response so callers can relay
 * status, body, and Set-Cookie headers back to the browser unchanged.
 * Works from both server components and route handlers — `next/headers`
 * `cookies()` reads the current request in either context.
 */
export async function backendFetch(
  path: string,
  init: { method?: string; body?: unknown; csrf?: boolean } = {}
): Promise<Response> {
  const cookieStore = await cookies();
  const cookieHeader = cookieStore
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");

  const requestHeaders: Record<string, string> = { "Content-Type": "application/json" };
  if (cookieHeader) requestHeaders["Cookie"] = cookieHeader;
  if (init.csrf) requestHeaders["X-Requested-With"] = "career-intel-frontend";

  // The browser never calls the backend directly — every request comes
  // through this proxy, so the TCP peer address the backend sees is
  // always this Next.js server's own address. Forward the real client
  // IP along so the backend's per-IP rate limiting (slowapi get_ipaddr)
  // has something to key on.
  const incomingHeaders = await headers();
  const forwardedFor = incomingHeaders.get("x-forwarded-for") ?? incomingHeaders.get("x-real-ip");
  if (forwardedFor) requestHeaders["X-Forwarded-For"] = forwardedFor;

  return fetch(`${BACKEND_URL}${path}`, {
    method: init.method ?? "GET",
    headers: requestHeaders,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    cache: "no-store",
  });
}

/**
 * Convenience for server components: GET + parse the envelope. Never
 * throws on a 4xx/5xx — callers render an empty/error state instead of
 * crashing the page, per the spec's empty-state requirements.
 */
export async function serverGet<T>(path: string): Promise<{ status: number; body: ApiEnvelope<T> }> {
  const res = await backendFetch(path);
  const body = (await res.json()) as ApiEnvelope<T>;
  return { status: res.status, body };
}
