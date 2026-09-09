"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { JobFilterState } from "@/lib/jobFilters";

/**
 * Shared export trigger for both /jobs and /jobs/saved. `searchCriteria`
 * is omitted (not sent as null) when the caller has no active search —
 * the /jobs/saved page never passes it, so the backend never adds a
 * Search Criteria sheet for that export. `remote_type` is an optional
 * extra field on top of `JobFilterState` — it's client-side-only state
 * (JobDashboardResults' remote-type toggle isn't part of JobFilterState),
 * threaded in by the caller so the exported sheet reflects the filter
 * that actually produced the visible rows.
 */
export function ExportButton({
  jobIds,
  searchCriteria,
}: {
  jobIds: string[];
  searchCriteria?: JobFilterState & { remote_type?: string };
}) {
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleExport() {
    setExporting(true);
    setError(null);
    try {
      const res = await fetch("/api/jobs/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_ids: jobIds, search_criteria: searchCriteria ?? null }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't generate the export");
        return;
      }
      const blob = await res.blob();
      const disposition = res.headers.get("Content-Disposition");
      const match = disposition?.match(/filename="([^"]+)"/);
      const filename = match?.[1] ?? "jobs-export.xlsx";

      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="flex flex-col gap-1">
      <Button variant="outline" size="sm" onClick={handleExport} disabled={exporting || jobIds.length === 0}>
        {exporting ? "Exporting..." : "Export to Excel"}
      </Button>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
