import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/jobs/imports/${id}/analyze`, request, { csrf: true });
}
