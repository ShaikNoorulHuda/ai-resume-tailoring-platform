import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function GET(request: NextRequest) {
  return proxyToBackend("/api/resume", request);
}

export async function PUT(request: NextRequest) {
  return proxyToBackend("/api/resume", request, { csrf: true });
}

export async function DELETE(request: NextRequest) {
  return proxyToBackend("/api/resume", request, { csrf: true });
}
