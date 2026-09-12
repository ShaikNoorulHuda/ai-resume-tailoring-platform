import { AdminNav } from "@/components/admin/AdminNav";
import { AdminAuditLogFilters } from "@/components/admin/AdminAuditLogFilters";
import { AdminAuditLogTable } from "@/components/admin/AdminAuditLogTable";
import { auditLogFiltersToQueryString, parseAuditLogFilters } from "@/lib/auditLogFilters";
import { serverGet } from "@/lib/api";
import type { AuditLogResponse } from "@/lib/types";

export default async function AdminAuditLogPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filters = parseAuditLogFilters(sp);
  const qs = auditLogFiltersToQueryString(filters);

  const { body } = await serverGet<AuditLogResponse>(`/api/admin/audit-log${qs ? `?${qs}` : ""}`);

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Audit logs</h1>
      <p className="mb-8 text-sm text-muted-foreground">
        A record of admin and account actions across the system.
      </p>
      <AdminNav />
      <AdminAuditLogFilters key={qs} initialFilters={filters} />
      {body.data ? (
        <AdminAuditLogTable key={qs} data={body.data} basePath="/admin/audit-log" qs={qs} />
      ) : (
        <p className="text-sm text-muted-foreground">Couldn&apos;t load the audit log.</p>
      )}
    </main>
  );
}
