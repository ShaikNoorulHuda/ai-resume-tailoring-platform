import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const inline = request.nextUrl.searchParams.get("inline") === "1";
  const backendRes = await backendFetch(`/api/resume-versions/${id}/pdf${inline ? "?inline=1" : ""}`, { method: "GET" });

  if (!backendRes.ok) {
    const body = await backendRes.text();
    return new NextResponse(body, {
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
  // Only these two headers are copied on purpose: the backend's X-Frame-Options: DENY must not reach the browser, or the in-app preview iframe is blocked.
  return nextRes;
}
