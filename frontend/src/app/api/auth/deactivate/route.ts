import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend("/api/auth/deactivate", request, { csrf: true });
}
