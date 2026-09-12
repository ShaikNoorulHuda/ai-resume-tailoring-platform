"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { auditLogFiltersToQueryString, type AuditLogFilterState } from "@/lib/auditLogFilters";
import type { AdminUserRow } from "@/lib/types";

const KNOWN_ACTIONS = [
  "login",
  "register",
  "password_change",
  "account_deactivated",
  "admin_user_update",
  "admin_user_delete",
  "admin_provider_update",
];

export function AdminAuditLogFilters({
  initialFilters,
  actors,
}: {
  initialFilters: AuditLogFilterState;
  actors: AdminUserRow[];
}) {
  const router = useRouter();
  const [filters, setFilters] = useState(initialFilters);

  function apply(next: AuditLogFilterState) {
    setFilters(next);
    // Any filter change resets to page 1 — a stale page number from the
    // previous filter set could point past the end of the new result set.
    const qs = auditLogFiltersToQueryString({ ...next, page: "" });
    router.push(`/admin/audit-log${qs ? `?${qs}` : ""}`);
  }

  return (
    <div className="mb-6 flex flex-wrap items-center gap-3">
      <select
        value={filters.actor}
        onChange={(e) => apply({ ...filters, actor: e.target.value })}
        aria-label="Actor"
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      >
        <option value="">All actors</option>
        {actors.map((a) => (
          <option key={a.id} value={a.id}>
            {a.email}
          </option>
        ))}
      </select>
      <select
        value={filters.action}
        onChange={(e) => apply({ ...filters, action: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      >
        <option value="">All actions</option>
        {KNOWN_ACTIONS.map((a) => (
          <option key={a} value={a}>
            {a}
          </option>
        ))}
      </select>
      <input
        type="date"
        value={filters.from_}
        onChange={(e) => apply({ ...filters, from_: e.target.value })}
        aria-label="From date"
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      />
      <input
        type="date"
        value={filters.to}
        onChange={(e) => apply({ ...filters, to: e.target.value })}
        aria-label="To date"
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      />
    </div>
  );
}
