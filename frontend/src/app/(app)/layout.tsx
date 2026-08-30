import { redirect } from "next/navigation";

import { Sidebar } from "@/components/layout/Sidebar";
import { serverGet } from "@/lib/api";
import type { User } from "@/lib/types";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const { status, body } = await serverGet<User>("/api/auth/me");

  if (status !== 200 || !body.data) {
    redirect("/login");
  }

  return (
    <div className="flex min-h-screen">
      <Sidebar user={body.data} />
      <div className="flex-1">{children}</div>
    </div>
  );
}
