import { NextRequest, NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

/**
 * Proxies a browser request to the FastAPI backend and relays the
 * response back unchanged, including any Set-Cookie headers — this is
 * how httpOnly auth cookies issued by FastAPI reach the browser, since
 * the browser never calls the backend directly.
 */
export async function proxyToBackend(
  backendPath: string,
  request: NextRequest,
  options: { csrf?: boolean } = {}
): Promise<NextResponse> {
  const contentLength = request.headers.get("content-length");
  const body = contentLength && contentLength !== "0" ? await request.json() : undefined;

  const backendRes = await backendFetch(backendPath, {
    method: request.method,
    body,
    csrf: options.csrf,
  });

  const responseBody = await backendRes.text();
  const nextRes = new NextResponse(responseBody, { status: backendRes.status });
  nextRes.headers.set("Content-Type", "application/json");

  for (const setCookie of backendRes.headers.getSetCookie()) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }

  return nextRes;
}
