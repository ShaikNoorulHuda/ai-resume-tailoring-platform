import { NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

export async function GET() {
  const backendRes = await backendFetch("/api/resume/download");

  // Relay Set-Cookie unconditionally, on the error path too — same as
  // every other backend-proxying route (proxyToBackend, upload/route.ts).
  // This endpoint doesn't rotate the session cookie today, but a route
  // that only relays it on 2xx would be a latent bug the moment one does.
  const setCookies = backendRes.headers.getSetCookie();

  if (!backendRes.ok) {
    const errorBody = await backendRes.text();
    const errorRes = new NextResponse(errorBody, {
      status: backendRes.status,
      headers: { "Content-Type": "application/json" },
    });
    errorRes.headers.set("Cache-Control", "no-store");
    for (const setCookie of setCookies) {
      errorRes.headers.append("Set-Cookie", setCookie);
    }
    return errorRes;
  }

  const buffer = await backendRes.arrayBuffer();
  const nextRes = new NextResponse(buffer, { status: backendRes.status });
  const contentType = backendRes.headers.get("content-type");
  const contentDisposition = backendRes.headers.get("content-disposition");
  if (contentType) nextRes.headers.set("Content-Type", contentType);
  if (contentDisposition) nextRes.headers.set("Content-Disposition", contentDisposition);
  nextRes.headers.set("Cache-Control", "no-store");
  for (const setCookie of setCookies) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }
  return nextRes;
}
