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
  return nextRes;
}
