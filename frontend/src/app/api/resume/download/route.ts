import { NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

export async function GET() {
  const backendRes = await backendFetch("/api/resume/download");

  if (!backendRes.ok) {
    const errorBody = await backendRes.text();
    return new NextResponse(errorBody, {
      status: backendRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  const buffer = await backendRes.arrayBuffer();
  const nextRes = new NextResponse(buffer, { status: backendRes.status });
  const contentType = backendRes.headers.get("content-type");
  const contentDisposition = backendRes.headers.get("content-disposition");
  if (contentType) nextRes.headers.set("Content-Type", contentType);
  if (contentDisposition) nextRes.headers.set("Content-Disposition", contentDisposition);
  // Relay Set-Cookie too, same as every other backend-proxying route
  // (proxyToBackend, upload/route.ts) — this endpoint doesn't rotate the
  // session cookie today, but a GET route that silently drops it would
  // be a latent bug the moment one does.
  for (const setCookie of backendRes.headers.getSetCookie()) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }
  return nextRes;
}
