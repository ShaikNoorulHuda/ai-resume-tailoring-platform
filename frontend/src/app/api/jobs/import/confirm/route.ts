import { cookies, headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/**
 * Hand-written rather than reusing proxyToBackend/backendFetch: this
 * route forwards a multipart/form-data body, and fetch() must set that
 * Content-Type header itself (it includes a boundary token computed
 * from the FormData instance) — proxyToBackend always JSON-encodes and
 * sets Content-Type: application/json, which would corrupt the upload.
 *
 * The backend's /api/jobs/import/confirm route is CSRF-protected
 * (Depends(require_csrf_header) in app/api/job_imports.py), so this
 * sends the same X-Requested-With header backendFetch uses for its
 * `csrf: true` path (see lib/api.ts).
 */
export async function POST(request: NextRequest) {
  const formData = await request.formData();

  const cookieStore = await cookies();
  const cookieHeader = cookieStore
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");

  // Mirrors backendFetch's own X-Forwarded-For relay (lib/api.ts) — the
  // browser never reaches the backend directly, so without this every
  // upload appears to originate from the Next.js server's own IP,
  // defeating the backend's per-IP rate limiting if/when this endpoint
  // is ever rate-limited (slowapi get_ipaddr).
  const incomingHeaders = await headers();
  const forwardedFor = incomingHeaders.get("x-forwarded-for") ?? incomingHeaders.get("x-real-ip");

  const backendRes = await fetch(`${BACKEND_URL}/api/jobs/import/confirm`, {
    method: "POST",
    headers: {
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
      ...(forwardedFor ? { "X-Forwarded-For": forwardedFor } : {}),
      "X-Requested-With": "career-intel-frontend",
    },
    body: formData,
  });

  const responseBody = await backendRes.text();
  const nextRes = new NextResponse(responseBody, { status: backendRes.status });
  nextRes.headers.set("Content-Type", "application/json");
  for (const setCookie of backendRes.headers.getSetCookie()) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }
  return nextRes;
}
