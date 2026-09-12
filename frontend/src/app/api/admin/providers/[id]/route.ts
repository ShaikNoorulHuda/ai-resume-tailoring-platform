import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function PATCH(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/admin/providers/${id}`, request, { csrf: true });
}
