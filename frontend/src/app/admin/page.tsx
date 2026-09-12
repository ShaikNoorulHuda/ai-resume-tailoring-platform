import { AdminNav } from "@/components/admin/AdminNav";
import { AdminUserFilters } from "@/components/admin/AdminUserFilters";
import { AdminUsersTable } from "@/components/admin/AdminUsersTable";
import { adminUserFiltersToQueryString, parseAdminUserFilters } from "@/lib/adminUserFilters";
import { serverGet } from "@/lib/api";
import type { AdminUserRow, User } from "@/lib/types";

export default async function AdminUsersPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filters = parseAdminUserFilters(sp);
  const qs = adminUserFiltersToQueryString(filters);

  const [{ body: usersBody }, { body: meBody }] = await Promise.all([
    serverGet<AdminUserRow[]>(`/api/admin/users${qs ? `?${qs}` : ""}`),
    serverGet<User>("/api/auth/me"),
  ]);
  const users = usersBody.data ?? [];
  const currentUserId = meBody.data?.id ?? "";

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Users</h1>
      <p className="mb-8 text-sm text-muted-foreground">
        Enable, disable, change roles, or delete accounts. Usage analytics ship in a later phase.
      </p>
      <AdminNav />
      <AdminUserFilters key={qs} initialFilters={filters} />
      <AdminUsersTable key={qs} initialUsers={users} currentUserId={currentUserId} />
    </main>
  );
}
