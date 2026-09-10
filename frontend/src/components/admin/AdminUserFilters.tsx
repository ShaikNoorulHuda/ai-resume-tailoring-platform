"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { adminUserFiltersToQueryString, type AdminUserFilterState } from "@/lib/adminUserFilters";

export function AdminUserFilters({ initialFilters }: { initialFilters: AdminUserFilterState }) {
  const router = useRouter();
  const [filters, setFilters] = useState(initialFilters);

  function apply(next: AdminUserFilterState) {
    setFilters(next);
    const qs = adminUserFiltersToQueryString(next);
    router.push(`/admin${qs ? `?${qs}` : ""}`);
  }

  return (
    <div className="mb-6 flex flex-wrap items-center gap-3">
      <select
        value={filters.role}
        onChange={(e) => apply({ ...filters, role: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      >
        <option value="">All roles</option>
        <option value="USER">USER</option>
        <option value="ADMIN">ADMIN</option>
      </select>
      <select
        value={filters.is_active}
        onChange={(e) => apply({ ...filters, is_active: e.target.value })}
        className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
      >
        <option value="">All statuses</option>
        <option value="true">Active</option>
        <option value="false">Disabled</option>
      </select>
    </div>
  );
}
