import Link from "next/link";

import { serverGet } from "@/lib/api";
import { formatDateTime } from "@/lib/formatDate";
import { jobFiltersToQueryString, searchHistoryParamsToFilterState } from "@/lib/jobFilters";
import type { SearchHistoryEntry, SearchHistoryParams } from "@/lib/types";

const FILTER_COUNT_KEYS: (keyof SearchHistoryParams)[] = [
  "locations", "job_type", "remote_types", "experience_levels", "companies", "skills", "industries",
];

function summarize(params: SearchHistoryParams): string {
  const parts: string[] = [];
  parts.push(params.keywords.trim() || "All jobs");
  if (params.location.trim()) parts.push(params.location.trim());
  const extraFilterCount = FILTER_COUNT_KEYS.reduce((count, key) => count + (params[key] as string[]).length, 0);
  const activeExtra =
    extraFilterCount + (params.salary_min != null ? 1 : 0) + (params.salary_max != null ? 1 : 0) + (params.posted_within_days != null ? 1 : 0);
  if (activeExtra > 0) parts.push(`${activeExtra} filter${activeExtra === 1 ? "" : "s"}`);
  return parts.join(" — ");
}

export default async function SearchHistoryPage() {
  const { body } = await serverGet<SearchHistoryEntry[]>("/api/search-history");
  const entries = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Search History</h1>

      {entries.length === 0 ? (
        <p className="text-sm text-muted-foreground">Your job searches will show up here.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {entries.map((entry) => (
            <li
              key={entry.id}
              className="flex items-center justify-between gap-4 rounded-lg border border-border/60 px-4 py-3"
            >
              <div className="min-w-0">
                <p className="truncate font-medium">{summarize(entry.params)}</p>
                <p className="text-xs text-muted-foreground">
                  {formatDateTime(entry.created_at)}
                  {" — "}
                  {entry.success ? `${entry.result_count ?? 0} results` : `Search failed${entry.error ? `: ${entry.error}` : ""}`}
                </p>
              </div>
              <Link
                href={`/jobs?${jobFiltersToQueryString(searchHistoryParamsToFilterState(entry.params))}`}
                className="shrink-0 text-sm text-primary hover:underline"
              >
                Re-run
              </Link>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
