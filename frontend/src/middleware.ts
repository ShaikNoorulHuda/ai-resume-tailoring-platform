import { NextRequest, NextResponse } from "next/server";

const PROTECTED_PREFIXES = ["/dashboard", "/profile", "/settings", "/admin"];

/**
 * UX-only redirect based on cookie presence — NOT the security boundary.
 * Edge middleware can't verify the JWT signature without extra crypto
 * setup, so a present-but-expired cookie still passes here; the real
 * check is the `/api/auth/me` call in `(app)/layout.tsx` below (which
 * hits the backend's actual JWT verification), and ultimately every
 * individual backend endpoint's own `get_current_user`/`require_role`
 * dependency, per the design spec's ownership/RBAC rules.
 */
export function middleware(request: NextRequest) {
  const isProtected = PROTECTED_PREFIXES.some((prefix) => request.nextUrl.pathname.startsWith(prefix));
  if (!isProtected) {
    return NextResponse.next();
  }

  if (!request.cookies.has("access_token")) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("redirect", request.nextUrl.pathname);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/dashboard/:path*", "/profile/:path*", "/settings/:path*", "/admin/:path*"],
};
