import { redirect } from "next/navigation";

import { MobileTopBar, Sidebar } from "@/components/layout/Sidebar";
import { serverGet } from "@/lib/api";
import type { User } from "@/lib/types";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const { status, body } = await serverGet<User>("/api/auth/me");

  if (status !== 200 || !body.data) {
    redirect("/login");
  }

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <Sidebar user={body.data} />
      <MobileTopBar user={body.data} />
      {/* min-w-0 lets this column's content (long text, tables' own
          overflow-x-auto wrappers) shrink below its children's intrinsic
          width instead of forcing the whole page to scroll horizontally --
          a flex item's default min-width is auto/content-based, not 0. */}
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
