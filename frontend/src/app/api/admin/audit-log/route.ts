import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  const query = request.nextUrl.search;
  return proxyToBackend(`/api/admin/audit-log${query}`, request);
}
