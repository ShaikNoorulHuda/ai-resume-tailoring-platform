import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/**
 * Hand-written rather than reusing proxyToBackend/backendFetch: this
 * route forwards a multipart/form-data body, and fetch() must set that
 * Content-Type header itself (it includes a boundary token computed
 * from the FormData instance) — proxyToBackend always JSON-encodes and
 * sets Content-Type: application/json, which would corrupt the upload.
 */
export async function POST(request: NextRequest) {
  const formData = await request.formData();

  const cookieStore = await cookies();
  const cookieHeader = cookieStore
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");

  const backendRes = await fetch(`${BACKEND_URL}/api/resume/upload`, {
    method: "POST",
    headers: {
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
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
