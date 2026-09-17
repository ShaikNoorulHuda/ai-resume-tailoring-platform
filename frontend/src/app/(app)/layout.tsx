import { redirect } from "next/navigation";

import { DemoModeBanner } from "@/components/layout/DemoModeBanner";
import { MobileTopBar, Sidebar } from "@/components/layout/Sidebar";
import { backendFetch, serverGet } from "@/lib/api";
import type { DemoStatus, User } from "@/lib/types";

const FALLBACK_DEMO_STATUS: DemoStatus = { demo_mode: false, ai_provider: "real", job_provider: "real" };

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const { status, body } = await serverGet<User>("/api/auth/me");

  if (status !== 200 || !body.data) {
    redirect("/login");
  }

  // Unauthenticated, cheap, never fails the page if the call itself
  // errors (falls back to demo_mode: false, same as a real deployment
  // where the banner never renders at all). NOT serverGet -- unlike every
  // other endpoint, /api/demo-status returns its fields directly rather
  // than wrapped in the {data, error} envelope (matches /health's shape,
  // tested that way in backend/tests/test_app_wiring.py), so unwrapping
  // `.data` here would always be undefined and silently disable the
  // banner regardless of the real provider state.
  let demoStatus: DemoStatus = FALLBACK_DEMO_STATUS;
  try {
    const res = await backendFetch("/api/demo-status");
    if (res.ok) demoStatus = (await res.json()) as DemoStatus;
  } catch {
    // Falls back to FALLBACK_DEMO_STATUS, same as a real deployment where
    // the banner never renders at all.
  }

  return (
    <div className="flex min-h-screen flex-col">
      <DemoModeBanner status={demoStatus} />
      <div className="flex flex-1 flex-col md:flex-row">
        <Sidebar user={body.data} />
        <MobileTopBar user={body.data} />
        {/* min-w-0 lets this column's content (long text, tables' own
            overflow-x-auto wrappers) shrink below its children's intrinsic
            width instead of forcing the whole page to scroll horizontally --
            a flex item's default min-width is auto/content-based, not 0. */}
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </div>
  );
}
