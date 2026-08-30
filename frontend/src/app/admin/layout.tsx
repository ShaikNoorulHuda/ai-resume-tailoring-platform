import { redirect } from "next/navigation";

import { serverGet } from "@/lib/api";
import type { User } from "@/lib/types";

export default async function AdminLayout({ children }: { children: React.ReactNode }) {
  const { status, body } = await serverGet<User>("/api/auth/me");

  if (status !== 200 || !body.data || body.data.role !== "ADMIN") {
    redirect("/dashboard");
  }

  return <div className="min-h-screen">{children}</div>;
}
