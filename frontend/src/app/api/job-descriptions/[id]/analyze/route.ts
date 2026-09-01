import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const force = request.nextUrl.searchParams.get("force") === "true";
  const path = `/api/job-descriptions/${id}/analyze${force ? "?force=true" : ""}`;
  return proxyToBackend(path, request, { csrf: true });
}
