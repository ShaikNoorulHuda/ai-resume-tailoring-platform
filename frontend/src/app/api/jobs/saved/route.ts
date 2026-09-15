import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search; // includes leading "?filter=applied" when present
  return proxyToBackend(`/api/jobs/saved${query}`, request);
}
