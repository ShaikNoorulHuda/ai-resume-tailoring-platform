import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function PUT(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/${id}/application`, request, { csrf: true });
}
