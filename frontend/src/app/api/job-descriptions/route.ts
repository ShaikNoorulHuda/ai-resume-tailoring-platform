import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/job-descriptions", request, { csrf: true });
}

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/job-descriptions", request);
}
