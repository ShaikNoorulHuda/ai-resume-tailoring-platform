import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search; // includes leading "?a=...&b=..."
  return proxyToBackend(`/api/resume-versions/compare${query}`, request);
}
