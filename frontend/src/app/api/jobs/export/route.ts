import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

/**
 * Not proxyToBackend — that helper always sets Content-Type:
 * application/json on the relayed response, which would corrupt the
 * binary .xlsx bytes. This forwards the JSON request body (via
 * backendFetch's own body-serialization) but relays the response as raw
 * bytes, mirroring resume-versions/[id]/pdf/route.ts's existing pattern.
 */
export async function POST(request: NextRequest) {
  const body = await request.json();
  const backendRes = await backendFetch("/api/jobs/export", { method: "POST", body, csrf: true });

  if (!backendRes.ok) {
    const errorBody = await backendRes.text();
    return new NextResponse(errorBody, {
      status: backendRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  const arrayBuffer = await backendRes.arrayBuffer();
  const nextRes = new NextResponse(arrayBuffer, { status: backendRes.status });
  const contentType = backendRes.headers.get("content-type");
  const contentDisposition = backendRes.headers.get("content-disposition");
  if (contentType) nextRes.headers.set("Content-Type", contentType);
  if (contentDisposition) nextRes.headers.set("Content-Disposition", contentDisposition);
  return nextRes;
}
