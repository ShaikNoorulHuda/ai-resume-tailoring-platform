"use client";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import type { AuditLogResponse } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * Plain paginated table for /admin/audit-log, matching AdminUsersTable's
 * markup conventions (rounded-xl bordered wrapper, muted thead, striped
 * rows). Unlike AdminUsersTable this table has no row-level mutations —
 * audit log entries are read-only — so its only interactive surface is
 * page navigation, which pushes a new URL (server component re-fetches).
 */
export function AdminAuditLogTable({
  data,
  basePath,
  qs,
}: {
  data: AuditLogResponse;
  basePath: string;
  qs: string;
}) {
  const router = useRouter();
  const totalPages = Math.max(1, Math.ceil(data.total / data.page_size));

  function goToPage(page: number) {
    const params = new URLSearchParams(qs);
    params.set("page", String(page));
    router.push(`${basePath}?${params.toString()}`);
  }

  return (
    <div>
      <div className="overflow-x-auto rounded-xl border border-border/60 shadow-sm">
        <table className="w-full text-sm">
          <thead className="bg-muted/60 text-left">
            <tr>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Time</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Actor</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Action</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Target</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Details</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-muted-foreground">
                  No audit log entries match these filters.
                </td>
              </tr>
            ) : (
              data.rows.map((row, i) => (
                <tr
                  key={row.id}
                  className={cn(
                    "border-t border-border/60 transition-colors hover:bg-accent/60",
                    i % 2 === 1 && "bg-muted/20"
                  )}
                >
                  <td className="px-4 py-2.5 text-muted-foreground">
                    {new Date(row.created_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-2.5">{row.email ?? "—"}</td>
                  <td className="px-4 py-2.5">{row.action}</td>
                  <td className="px-4 py-2.5 text-muted-foreground">
                    {row.target_type ? `${row.target_type}:${row.target_id}` : "—"}
                  </td>
                  <td
                    className="max-w-xs truncate px-4 py-2.5 text-muted-foreground"
                    title={row.meta ? JSON.stringify(row.meta) : undefined}
                  >
                    {row.meta ? JSON.stringify(row.meta) : "—"}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      <div className="mt-4 flex items-center justify-between text-sm">
        <span className="text-muted-foreground">
          Page {data.page} of {totalPages} ({data.total.toLocaleString()} total)
        </span>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={data.page <= 1}
            onClick={() => goToPage(data.page - 1)}
          >
            Previous
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={data.page >= totalPages}
            onClick={() => goToPage(data.page + 1)}
          >
            Next
          </Button>
        </div>
      </div>
    </div>
  );
}
